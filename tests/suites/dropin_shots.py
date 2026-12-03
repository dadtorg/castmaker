""""""
from __future__ import annotations

import asyncio
import importlib
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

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

def character(client, name='Synthetic Knight', age=32, category='rpg'):
    return ok(client.post('/api/cards', json={'category': category, 'name': name, 'age': age}), 201)

def _source_set(client, conn, *, second_person=False):
    """"""
    card = character(client, name='Mara Vale', age=24)
    outfit = ok(client.post(f"/api/cards/{card['id']}/outfits", json={'name': 'travelling cloak', 'otype': 'Cloak'}), 201)
    scene = ok(client.post('/api/scenes', json={'category': 'rpg', 'title': 'Gate Watch'}), 201)
    members = [{'card_id': card['id'], 'outfit_id': outfit['id']}]
    other = None
    if second_person:
        other = character(client, name='Ines Doré', age=27)
        members.append({'card_id': other['id']})
    cast = client.put(f"/api/scenes/{scene['id']}/cast", json={'base_rev': scene['rev'], 'cast': members})
    assert cast.status_code == 200, cast.text
    ok(client.post(f"/api/scenes/{scene['id']}/locations", json={'name': 'gatehouse', 'description': 'a stone gatehouse at dusk'}), 201)
    terrace = ok(client.post(f"/api/scenes/{scene['id']}/locations", json={'name': 'rampart', 'description': 'a windswept rampart'}), 201)
    ok(client.put(f"/api/scenes/{scene['id']}/beats", json={'beats': [{'name': 'the arrival', 'intent': 'she holds the gate', 'composure': 'composed', 'continuity': {'cloak': 'travel-worn'}}]}))
    label = ok(client.post('/api/labels', json={'category': 'rpg', 'name': 'Intro'}), 201)
    beat = conn.execute('SELECT id FROM story_beats WHERE scene_id = ?', (scene['id'],)).fetchone()

    images = [ok(client.post(f"/api/scenes/{scene['id']}/images", json={'beat': f'beat {n}', 'camera': 'full length'}), 201) for n in range(3)]
    for n, image in enumerate(images):
        conn.execute("UPDATE images SET prompt = ?, prompt_hash = ?, rung = ?, archetype = 'lean', composure = 'composed', actions = '[\"thumb\"]', story_beat_id = ?, label_id = ?, location_id = ? WHERE id = ?",
                     (f'A photograph. A 24-year-old woman on the rampart, shot {n}.', f'hash-{n}', n + 1, beat['id'], label['id'], terrace['id'], image['id']))
    conn.commit()
    return scene, card, outfit, other

def _export(client, scene, card, outfit):
    return ok(client.post('/api/dropins/export', json={'card_id': card['id'], 'outfit_ids': [outfit['id']], 'scene_id': scene['id']}))

def _read(client, doc, **extra):
    return ok(client.post('/api/dropins/read', json={'text': json.dumps(doc), 'category': 'rpg', **extra}))

def _apply(client, doc, **extra):
    return client.post('/api/dropins/apply', json={'text': json.dumps(doc), 'category': 'rpg', **extra})

class TestTheShotListTravels:
    def test_a_scene_carries_every_shot_word_for_word(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']['scene']
        assert len(doc['shots']) == 3
        first = doc['shots'][0]
        assert first['prompt'] == 'A photograph. A 24-year-old woman on the rampart, shot 0.'
        assert first['prompt_hash'] == 'hash-0'
        assert (first['rung'], first['archetype'], first['composure']) == (1, 'lean', 'composed')
        assert first['actions'] == ['thumb']
        assert first['label'] == 'Intro'
        room = [r for r in doc['locations'] if r['key'] == first['location']][0]
        assert room['name'] == 'rampart', 'a shot names its room by key, never by position'
        assert first['story_beat'] == doc['story_beats'][0]['key']
        assert doc['cast'] == [{'name': 'Mara Vale', 'carried': True, 'cloth': 0}]

    def test_a_set_with_no_shots_carries_no_shot_list(self, catalog):
        client, conn, pools, _ = catalog
        scene = ok(client.post('/api/scenes', json={'category': 'rpg', 'title': 'Rooftop', 'brief': 'a rooftop at dusk', 'direction': 'quiet frames'}), 201)
        exported = ok(client.post('/api/dropins/export', json={'scene_id': scene['id']}))
        assert 'shots' not in exported['doc']['scene']
        assert exported['doc']['scene']['direction'] == 'quiet frames'

class TestTheImportLandsTheSet:
    def test_the_import_writes_the_set_and_plans_nothing(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']

        preview = _read(client, doc)
        assert preview['ready'] and preview['next'] == 'duplicate'
        assert preview['render']['code'] == 'duplicate_next'
        assert preview['calls_writer'] is False
        assert preview['creates']['scene']['shots'] == 3

        response = _apply(client, doc)
        assert response.status_code == 201, response.text
        result = response.json()
        assert result['next'] == 'duplicate'
        new_id = result['created']['scene_id']

        shots = conn.execute('SELECT * FROM images WHERE scene_id = ? ORDER BY position', (new_id,)).fetchall()
        cast = conn.execute('SELECT * FROM scene_cast WHERE scene_id = ?', (new_id,)).fetchall()
        room = conn.execute('SELECT name FROM locations WHERE id = ?', (shots[0]['location_id'],)).fetchone()
        beat = conn.execute('SELECT scene_id FROM story_beats WHERE id = ?', (shots[0]['story_beat_id'],)).fetchone()
        planned_jobs = conn.execute("SELECT id FROM jobs WHERE kind = 'scene_plan' AND target_id = ?", (new_id,)).fetchall()
        assert [s['prompt'] for s in shots] == [s['prompt'] for s in doc['scene']['shots']]
        assert shots[0]['prompt_hash'] == 'hash-0'
        assert room['name'] == 'rampart'
        assert beat['scene_id'] == new_id, "the beat is the new set's own row"
        assert [c['card_id'] for c in cast] == [result['created']['card_id']]
        assert cast[0]['outfit_id'] == result['created']['outfit_ids'][0]
        assert planned_jobs == [], 'the carried beats are the set; nothing plans new ones'

    def test_then_the_ordinary_duplicate_renders_every_shot(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        new_id = _apply(client, doc).json()['created']['scene_id']
        copy = client.post(f'/api/scenes/{new_id}/duplicate', json={'mode': 'shots'})
        assert copy.status_code == 201, copy.text
        assert copy.json()['copied'] == 3

    def test_a_reference_survives_a_dropped_room(self, catalog):
        """"""
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        doc['scene']['locations'].insert(0, {'key': 'Lempty', 'name': '', 'description': ''})
        new_id = _apply(client, doc).json()['created']['scene_id']
        shot = conn.execute('SELECT location_id FROM images WHERE scene_id = ? ORDER BY position', (new_id,)).fetchone()
        room = conn.execute('SELECT name FROM locations WHERE id = ?', (shot['location_id'],)).fetchone()
        assert room['name'] == 'rampart'

    def test_a_label_this_catalogue_lacks_is_created_once_and_named_first(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        for shot in doc['scene']['shots']:
            shot['label'] = 'Self Care'
        assert _read(client, doc)['creates']['scene']['labels_created'] == ['Self Care']
        new_id = _apply(client, doc).json()['created']['scene_id']
        made = conn.execute("SELECT id FROM labels WHERE category = 'rpg' AND name = 'Self Care'").fetchall()
        used = {r['label_id'] for r in conn.execute('SELECT label_id FROM images WHERE scene_id = ?', (new_id,)).fetchall()}
        assert len(made) == 1 and used == {made[0]['id']}

    def test_a_stated_age_that_disagrees_with_the_card_is_corrected(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        doc['scene']['shots'][0]['prompt'] = 'A photograph. A 33-year-old woman.'
        new_id = _apply(client, doc).json()['created']['scene_id']
        first = conn.execute('SELECT prompt FROM images WHERE scene_id = ? ORDER BY position', (new_id,)).fetchone()
        assert '24-year-old' in first['prompt'] and '33' not in first['prompt']

class TestEveryWayTheShotsStayBehind:
    def test_a_shot_list_never_crosses_a_genre(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        doc.pop('category')
        preview = _read(client, doc)
        assert preview['next'] is None and preview['creates']['scene']['shots'] == 0
        assert any(r['where'] == 'scene.shots' for r in preview['repairs'])

    def test_a_set_with_nobody_in_it_brings_no_shots(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        doc['scene']['cast'] = []
        preview = _read(client, doc)
        assert preview['next'] is None
        new_id = _apply(client, doc).json()['created']['scene_id']
        assert conn.execute('SELECT id FROM images WHERE scene_id = ?', (new_id,)).fetchall() == []

    def test_a_carried_model_without_an_age_brings_no_shots(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn)
        doc = _export(client, scene, card, outfit)['doc']
        doc['model'].pop('age')
        preview = _read(client, doc)
        assert preview['next'] is None
        assert any(r['where'] == 'scene.shots' for r in preview['repairs'])

    def test_leaving_the_shots_behind_keeps_the_set(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, _ = _source_set(client, conn, second_person=True)
        doc = _export(client, scene, card, outfit)['doc']
        preview = _read(client, doc, bring_shots=False)
        assert preview['ready'] is True and preview['next'] is None
        assert preview['calls_writer'] is True, 'the brief path plans new beats, as before'

class TestASecondPersonIsAQuestion:
    def test_a_second_person_blocks_until_somebody_plays_them(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, other = _source_set(client, conn, second_person=True)
        doc = _export(client, scene, card, outfit)['doc']
        assert [m['carried'] for m in doc['scene']['cast']] == [True, False]

        blocked = _read(client, doc)
        assert blocked['ready'] is False and 'Ines Dor' in blocked['blocked']
        assert other['id'] in {p['id'] for p in blocked['players']}

        picks = {'cast_picks': {'1': other['id']}}
        assert _read(client, doc, **picks)['ready'] is True
        result = _apply(client, doc, **picks).json()
        cast = conn.execute('SELECT card_id FROM scene_cast WHERE scene_id = ? ORDER BY position', (result['created']['scene_id'],)).fetchall()
        assert [c['card_id'] for c in cast] == [result['created']['card_id'], other['id']]

    def test_a_player_from_the_other_genre_is_refused(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, other = _source_set(client, conn, second_person=True)
        doc = _export(client, scene, card, outfit)['doc']
        stranger = character(client, category='rpg', name='Sere Oak', age=30)
        conn.execute("UPDATE cards SET archived = 1 WHERE id = ?", (stranger['id'],))
        conn.commit()
        preview = _read(client, doc, cast_picks={'1': stranger['id']})
        assert preview['ready'] is False and 'cannot play' in preview['blocked']

    def test_a_gate_that_closes_between_preview_and_press_writes_nothing(self, catalog):
        from engine.core.services import dropin, dropin_map
        client, conn, pools, _ = catalog
        scene, card, outfit, other = _source_set(client, conn, second_person=True)
        doc = _export(client, scene, card, outfit)['doc']
        planned = dropin_map.plan(conn, dropin.read(json.dumps(doc)), 'rpg', cast_picks={'1': other['id']})
        assert planned.shots_arrive
        before = conn.execute('SELECT COUNT(*) AS n FROM scenes').fetchone()['n']
        conn.execute('UPDATE cards SET archived = 1 WHERE id = ?', (other['id'],))
        conn.commit()
        with pytest.raises(dropin_map.ImportRefused):
            dropin_map.apply(conn, pools, planned)
        assert conn.execute('SELECT COUNT(*) AS n FROM scenes').fetchone()['n'] == before
        assert conn.execute("SELECT COUNT(*) AS n FROM cards WHERE name = 'Mara Vale'").fetchone()['n'] == 1

    def test_the_route_turns_import_refused_into_a_422_not_a_500(self, catalog):
        client, conn, pools, _ = catalog
        scene, card, outfit, other = _source_set(client, conn, second_person=True)
        doc = _export(client, scene, card, outfit)['doc']
        picks = {'cast_picks': {'1': other['id']}}
        assert _read(client, doc, **picks)['ready'] is True
        conn.execute('UPDATE cards SET archived = 1 WHERE id = ?', (other['id'],))
        conn.commit()
        response = _apply(client, doc, **picks)
        assert response.status_code == 422, response.text
