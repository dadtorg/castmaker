""""""
import asyncio
import importlib
import io
import json
from pathlib import Path
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

@pytest.fixture
def catalog(tmp_path):
    import engine
    from server.studio_schema import install

    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages',
                     comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError('No external providers')))
    from engine.core import db, genres
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.jobs import JobPools
    from engine.core.services import export_tasks
    genres.load()
    install(tmp_path / 'catalog.db')

    class Writer:
        name = 'synthetic'
        async def write(self, *_):
            raise AssertionError('No external providers')

    pools = JobPools(Writer(), ComfyRenderer())
    app = FastAPI()
    app.state.pools = pools
    for name in ('cards', 'scenes', 'images', 'jobs', 'meta', 'labels', 'wardrobe', 'dropins', 'keywords'):
        app.include_router(importlib.import_module(f'engine.core.routes.{name}').router, prefix='/api')
    conn = db.connect()
    with TestClient(app) as client:
        yield client, conn, pools, tmp_path
    asyncio.run(export_tasks.shutdown())
    conn.close()

def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()

def character(client, name='Synthetic Knight'):
    return ok(client.post('/api/cards', json={'category': 'rpg', 'name': name, 'age': 32}), 201)

def scene(client, card=None, title='Synthetic Journey'):
    row = ok(client.post('/api/scenes', json={'category': 'rpg', 'title': title}), 201)
    if card:
        row = ok(client.put(f"/api/scenes/{row['id']}/cast", json={'base_rev': row['rev'], 'cast': [{'card_id': card['id']}]}))
    return row

def shot(client, scene, **fields):
    return ok(client.post(f"/api/scenes/{scene['id']}/images", json={'beat': 'The knight enters a stone hall.', **fields}), 201)

def render(conn, root, owner, *, kind='image', revision=1, stored=None):
    from engine.core.db import new_id, now_iso
    rid = new_id('rnd')
    stored = stored or f'renders/{rid}.png'
    if stored.startswith('renders/') and '..' not in stored:
        target = root / stored
        target.parent.mkdir(parents=True, exist_ok=True)
        buffer = io.BytesIO()
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text('prompt', 'synthetic private workflow data')
        Image.new('RGB', (4, 4), (20, 40, 60)).save(buffer, 'PNG', pnginfo=metadata)
        target.write_bytes(buffer.getvalue())
    conn.execute('INSERT INTO renders(id,subject_type,subject_id,revision,prompt_snapshot,provider,seed,width,height,file_path,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                 (rid, kind, owner['id'], revision, 'Synthetic knight.', 'synthetic', 42, 4, 4, stored, now_iso()))
    conn.commit()
    return rid, stored

def test_routes_preserve_expected_actions(catalog):
    client, *_ = catalog
    declared = {(method.upper(), path) for path, operations in client.app.openapi()['paths'].items()
                for method in operations if method in {'get', 'post', 'put', 'patch', 'delete'}}
    expected = {('GET', '/api/wardrobe'), ('GET', '/api/labels'), ('POST', '/api/dropins/read'),
                ('POST', '/api/dropins/apply'), ('POST', '/api/dropins/export'),
                ('POST', '/api/cards/export'), ('GET', '/api/exports/{token}'),
                ('POST', '/api/scenes/{scene_id}/duplicate'), ('POST', '/api/scenes/{scene_id}/merge'),
                ('POST', '/api/scenes/{scene_id}/regenerate'), ('POST', '/api/images/{image_id}/restore/{history_id}')}
    assert expected <= declared
    assert all(not any(word in path.split('/') for word in ('maintenance', 'lab', 'clips', 'runpod')) for _, path in declared)

def test_wardrobe_and_archives_preserve_rows_cast_and_artifacts(catalog):
    client, conn, _, root = catalog
    card = character(client)
    outfit = ok(client.post(f"/api/cards/{card['id']}/outfits", json={'name': 'Travel Armor'}), 201)
    setting = scene(client, card)
    ok(client.put(f"/api/scenes/{setting['id']}/cast", json={'base_rev': setting['rev'], 'cast': [{'card_id': card['id'], 'outfit_id': outfit['id']}]}))
    rid, stored = render(conn, root, card, kind='card')
    assert len(ok(client.get('/api/wardrobe?category=rpg'))['outfits']) == 1
    assert ok(client.delete(f"/api/outfits/{outfit['id']}"))['archived']
    assert ok(client.delete(f"/api/cards/{card['id']}"))['archived']
    assert (root / stored).exists()
    assert conn.execute('SELECT COUNT(*) FROM scene_cast').fetchone()[0] == 1
    assert ok(client.get('/api/wardrobe?category=rpg'))['outfits'] == []
    result = ok(client.post(f"/api/scenes/{setting['id']}/prune-cast"))
    assert result['pruned'] >= 1
    assert conn.execute('SELECT COUNT(*) FROM scene_cast').fetchone()[0] == 0

def test_labels_assign_reorder_delete_keep_images(catalog):
    client, conn, _, root = catalog
    setting = scene(client)
    first, second = shot(client, setting), shot(client, setting)
    render(conn, root, first)
    a = ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'Arrival'}), 201)['id']
    b = ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'Departure'}), 201)['id']
    assert ok(client.post('/api/labels/assign', json={'label_id': a, 'image_ids': [first['id'], second['id'], first['id']]}))['tagged'] == 2
    ordered = ok(client.put('/api/labels', json={'category': 'rpg', 'labels': [{'id': b, 'name': 'Finish'}, {'id': a, 'name': 'Start'}]}))['labels']
    assert [row['id'] for row in ordered] == [b, a]
    assert ordered[1]['n'] == 1
    ok(client.delete(f'/api/labels/{a}'))
    assert conn.execute('SELECT COUNT(*) FROM images WHERE label_id IS NULL').fetchone()[0] == 2
    assert conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0] == 1

def test_scene_merge_keeps_order_history_and_original_files(catalog):
    client, conn, _, root = catalog
    master, source = scene(client, title='Master'), scene(client, title='Source')
    a, b = shot(client, master), shot(client, source)
    loc = ok(client.post(f"/api/scenes/{source['id']}/locations", json={'name': 'Hall'}), 201)
    conn.execute('UPDATE images SET location_id=?, prompt=?, prompt_hash=? WHERE id=?', (loc['id'], 'Retained prompt', 'old-hash', b['id']))
    conn.commit()
    _, stored = render(conn, root, b)
    answer = ok(client.post(f"/api/scenes/{master['id']}/merge", json={'source_ids': [source['id'], source['id']]}))
    assert answer['image_count'] == 2
    moved = conn.execute('SELECT scene_id,position,location_id,prompt,prompt_hash FROM images WHERE id=?', (b['id'],)).fetchone()
    assert tuple(moved) == (master['id'], 1, None, 'Retained prompt', 'old-hash')
    assert conn.execute('SELECT archived FROM scenes WHERE id=?', (source['id'],)).fetchone()[0] == 1
    assert (root / stored).exists()

def test_duplicate_preserves_beats_locations_package_and_no_unasked_queue(catalog):
    client, conn, _, _ = catalog
    card = character(client)
    setting = scene(client, card)
    loc = ok(client.post(f"/api/scenes/{setting['id']}/locations", json={'name': 'Stone Hall', 'description': 'A stone hall.'}), 201)
    from engine.core.db import now_iso
    conn.execute('INSERT INTO story_beats(id,scene_id,position,name,intent,composure,continuity,created_at) VALUES(?,?,?,?,?,?,?,?)',
                 ('beat_test', setting['id'], 0, 'Arrival', 'Enter', 'composed', '{"prop":"shield"}', now_iso()))
    conn.commit()
    image = shot(client, setting, location_id=loc['id'])
    conn.execute('UPDATE images SET story_beat_id=?, prompt=? WHERE id=?', ('beat_test', 'A knight carries a shield.', image['id']))
    conn.commit()
    result = ok(client.post(f"/api/scenes/{setting['id']}/duplicate", json={'mode': 'shots', 'render': False}), 201)
    assert result['copied'] == 1 and result['queued'] == 0
    assert result['package_provenance'] == setting['package_provenance']
    copied = conn.execute('SELECT location_id,story_beat_id,prompt FROM images WHERE scene_id=?', (result['id'],)).fetchone()
    assert copied['location_id'] != loc['id'] and copied['story_beat_id'] != 'beat_test'
    assert copied['prompt'] == 'A knight carries a shield.'
    assert conn.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 0

def test_scene_star_and_bulk_archive_are_independent_of_draft_revision(catalog):
    client, conn, _, root = catalog
    setting = scene(client)
    image = shot(client, setting)
    _, stored = render(conn, root, image)
    starred = ok(client.put(f"/api/scenes/{setting['id']}/star", json={'starred': True}))
    assert starred['rev'] == setting['rev'] and starred['starred'] == 1
    archived = ok(client.post('/api/scenes/bulk-archive', json={'ids': [setting['id'], 'missing']}))
    assert archived['archived'] == 1 and archived['skipped'] == 1
    assert (root / stored).exists()

def test_location_delete_clears_only_location_reference(catalog):
    client, conn, *_ = catalog
    setting = scene(client)
    loc = ok(client.post(f"/api/scenes/{setting['id']}/locations", json={'name': 'Hall'}), 201)
    image = shot(client, setting, location_id=loc['id'])
    ok(client.delete(f"/api/locations/{loc['id']}"))
    assert conn.execute('SELECT location_id FROM images WHERE id=?', (image['id'],)).fetchone()[0] is None

def test_history_restore_retains_outgoing_prompt_and_actions(catalog):
    client, conn, *_ = catalog
    setting = scene(client)
    image = shot(client, setting)
    from engine.core.db import now_iso
    conn.execute('UPDATE images SET prompt=?, actions=? WHERE id=?', ('New prompt', '[]', image['id']))
    conn.execute('INSERT INTO prompt_history(id,image_id,prompt,negative_prompt,source,created_at,actions) VALUES(?,?,?,?,?,?,?)',
                 ('history_test', image['id'], 'Previous prompt', 'Previous negative', 'manual', now_iso(), '[]'))
    conn.commit()
    restored = ok(client.post(f"/api/images/{image['id']}/restore/history_test"))
    assert restored['prompt'] == 'Previous prompt' and restored['negative_prompt'] == 'Previous negative'
    assert any(row['prompt'] == 'New prompt' for row in restored['history'])

@pytest.mark.parametrize('collection', ['cards', 'outfits', 'scenes'])
def test_package_adoption_checks_revision_and_records_previous_identity(catalog, collection):
    client, conn, *_ = catalog
    card = character(client)
    row = card if collection == 'cards' else (scene(client) if collection == 'scenes' else
          ok(client.post(f"/api/cards/{card['id']}/outfits", json={'name': 'Armor'}), 201))
    assert client.post(f"/api/{collection}/{row['id']}/adopt-package", json={'base_rev': row['rev'] + 1}).status_code == 409
    updated = ok(client.post(f"/api/{collection}/{row['id']}/adopt-package", json={'base_rev': row['rev']}))
    assert updated['rev'] == row['rev'] + 1
    history = json.loads(conn.execute(f'SELECT package_history FROM {collection} WHERE id=?', (row['id'],)).fetchone()[0])
    assert len(history) == 1 and history[0]['rev'] == row['rev']

def test_dropin_preview_apply_and_export_preserve_offline_roster(catalog):
    client, conn, *_ = catalog
    document = json.dumps({'kind': 'dropin', 'format': 1, 'model': {'name': 'Imported Knight', 'age': 32}})
    body = {'category': 'rpg', 'text': document, 'and_render': False, 'render_plates': False}
    ok(client.post('/api/dropins/read', json=body))
    assert conn.execute('SELECT COUNT(*) FROM cards').fetchone()[0] == 0
    applied = ok(client.post('/api/dropins/apply', json=body), 201)
    card_id = conn.execute('SELECT id FROM cards').fetchone()[0]
    exported = ok(client.post('/api/dropins/export', json={'card_id': card_id}))
    assert exported['filename'].endswith('.dropin.json')
    assert 'Imported Knight' in json.dumps(exported)
    assert conn.execute('SELECT COUNT(*) FROM jobs').fetchone()[0] == 0

def test_job_dismissal_refuses_active_and_clears_only_terminal_reports(catalog):
    client, conn, pools, _ = catalog
    card = character(client)
    queued = pools.enqueue(conn, 'writer', 'card_write', 'Synthetic', 'card', card['id'], {'mode': 'fill_empty'})
    assert client.delete(f"/api/jobs/{queued['id']}").status_code == 422
    conn.execute("UPDATE jobs SET state='error' WHERE id=?", (queued['id'],))
    conn.commit()
    assert ok(client.post('/api/jobs/clear-errors'))['dismissed'] == 1
    assert conn.execute('SELECT COUNT(*) FROM cards').fetchone()[0] == 1

def test_bulk_shot_delete_closes_positions_preserves_originals(catalog):
    client, conn, _, root = catalog
    setting = scene(client)
    first, second, third = [shot(client, setting) for _ in range(3)]
    first_render, first_file = render(conn, root, first)
    second_render, second_file = render(conn, root, second)
    original = root / 'sources' / 'original.png'
    original.parent.mkdir()
    original.write_bytes(b'original')
    result = ok(client.post('/api/renders/bulk-delete', json={'ids': [first_render, second_render], 'cascade': 'shot'}))
    assert result['shots_removed'] == 2 and result['deleted'] == 2
    assert conn.execute('SELECT position FROM images WHERE id=?', (third['id'],)).fetchone()[0] == 0
    assert not (root / first_file).exists() and not (root / second_file).exists()
    assert original.read_bytes() == b'original'

@pytest.mark.parametrize('stored', ['../outside.png', '/tmp/outside.png', 'sources/original.png', 'renders/../../outside.png'])
def test_render_deletion_cannot_unlink_unapproved_paths(catalog, stored):
    client, conn, _, root = catalog
    image = shot(client, scene(client))
    outside = root.parent / 'outside.png'
    outside.write_bytes(b'outside')
    rid, _ = render(conn, root, image, stored=stored)
    assert not ok(client.delete(f'/api/renders/{rid}'))['file_removed']
    assert outside.read_bytes() == b'outside'

def test_render_symlinks_and_replaced_root_are_refused(catalog):
    client, conn, _, root = catalog
    from engine.core.services.media_paths import rendered_file
    outside = root / 'outside.png'
    outside.write_bytes(b'outside')
    (root / 'renders').mkdir()
    (root / 'renders/link.png').symlink_to(outside)
    assert rendered_file('renders/link.png') is None
    (root / 'renders/link.png').unlink()
    (root / 'renders').rmdir()
    (root / 'renders').symlink_to(root)
    assert rendered_file('renders/outside.png') is None

def test_scene_export_download_is_contained_metadata_free_and_single_use(catalog):
    client, conn, _, root = catalog
    setting = scene(client)
    image = shot(client, setting)
    _, stored = render(conn, root, image)
    ready = ok(client.post(f"/api/scenes/{setting['id']}/export", json={}))
    assert ready['count'] == 1 and ready['bytes'] > 0
    response = client.get(f"/api/exports/{ready['token']}")
    assert response.status_code == 200 and response.headers['content-type'] == 'application/zip'
    from engine.core.exports import has_metadata
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert len(archive.namelist()) == 2
        assert all(not has_metadata(archive.read(name)) for name in archive.namelist())
    assert client.get(f"/api/exports/{ready['token']}").status_code == 404
    assert (root / stored).exists()

def test_card_export_keeps_print_and_wall_contract(catalog):
    client, *_ = catalog
    card = character(client)
    ready = ok(client.post('/api/cards/export', json={'category': 'rpg', 'ids': [card['id']]}))
    assert ready['count'] == 1
    response = client.get(f"/api/exports/{ready['token']}")
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert len(archive.namelist()) == 2
        assert any(name.endswith('_wall.jpg') for name in archive.namelist())

def test_keyword_facets_use_public_package_vocabulary_and_matching(catalog):
    client, conn, _, root = catalog
    setting = scene(client)
    image = shot(client, setting)
    conn.execute('UPDATE images SET prompt=? WHERE id=?', ('A knight in leather armor has black hair.', image['id']))
    conn.commit()
    render(conn, root, image)
    cloud = ok(client.get('/api/keywords/cloud?category=rpg'))
    assert cloud['total'] == 1 and cloud['image_ids'] is None
    assert 'activity' in cloud['categories'] and cloud['categories']['hair_color']
    from engine.core.services.keywords import _facet, _in
    assert 'jet black' in _in('jet-black hair')
    found = {'red': {'a'}, 'blue': {'b'}, 'armor': {'b', 'c'}}
    assert _facet(found, {'red': 'hair', 'blue': 'hair', 'armor': 'cloth'}, ['red', 'blue', 'armor']) == {'b'}

def test_catalogue_actions_pass_real_offline_host_boundary():
    from server.app import create_app
    app = create_app()
    host = app.state.studio
    host.module.install()
    with TestClient(app) as client:
        base = '/api/studio'
        setting = ok(client.post(base + '/scenes', json={'category': 'rpg', 'title': 'Offline draft'}), 201)
        copied = ok(client.post(f"{base}/scenes/{setting['id']}/duplicate", json={}), 201)
        assert copied['queued'] == 0
        image = ok(client.post(f"{base}/scenes/{setting['id']}/images", json={'beat': 'A stone arch.', 'and_write': False}), 201)
        label = ok(client.post(base + '/labels', json={'category': 'rpg', 'name': 'Arrival'}), 201)['id']
        ok(client.post(base + '/labels/assign', json={'label_id': label, 'image_ids': [image['id']]}))
        assert client.get(base + '/wardrobe?category=rpg').status_code == 200
        assert client.get(base + '/keywords/cloud?category=rpg').status_code == 200
        assert client.post(f"{base}/scenes/{setting['id']}/regenerate", json={}).status_code == 409
        ok(client.post(base + '/jobs/clear-errors', json={}))
        ok(client.post(base + '/scenes/bulk-archive', json={'ids': [copied['id']]}))
    assert host.pools is None

def test_a_recipe_less_set_inherits_its_lead_cast_members_recipe(catalog):
    client, conn, _, _ = catalog
    card = character(client)
    ok(client.put(f"/api/cards/{card['id']}/recipe", json={'recipe_id': 'rpgv7.3'}))
    setting = scene(client, card)
    assert setting['recipe_id'] == ''
    from engine.core.services import assembly
    frame = shot(client, setting)
    assert assembly.cast_recipe_id(conn, frame['id']) == 'rpgv7.3'
    cast = ok(client.get(f"/api/scenes/{setting['id']}"))['cast']
    assert cast[0]['card_recipe_id'] == 'rpgv7.3'

def test_cast_recipe_id_is_empty_with_no_cast_or_no_card_recipe(catalog):
    client, conn, _, _ = catalog
    setting = scene(client)
    frame = shot(client, setting)
    from engine.core.services import assembly
    assert assembly.cast_recipe_id(conn, frame['id']) == ''
    card = character(client)
    setting2 = scene(client, card)
    frame2 = shot(client, setting2)
    assert assembly.cast_recipe_id(conn, frame2['id']) == ''
