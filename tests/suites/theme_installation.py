""""""
import copy
import hashlib
import json
from pathlib import Path
import shutil

import pytest

from installer import themes
from harness.themes import clone_rpg

ROOT = Path(__file__).resolve().parents[2]

def save(path, value):
    path.write_bytes(themes.canonical(value))

def seal(source):
    raw = themes.canonical(themes.create_manifest(source))
    (source / 'theme.json').write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()

@pytest.fixture
def bundle(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    source = tmp_path / 'example'
    clone_rpg(source, 'example')
    yield source, tmp_path / 'data'
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    from engine.core import genres
    genres.load()

def test_verified_install_repeat_and_registry_preserves_rpg(bundle):
    source, data = bundle
    digest = seal(source)
    first = themes.install_bundle(source, data, digest)
    assert themes.install_bundle(source, data, digest) == first
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import genres
    assert set(genres.load()) == {'rpg', 'example'}
    assert not (data / 'studio' / 'catalog.db').exists()
    from engine.rendering.recipes import resolve_recipe
    assert resolve_recipe('example-rpgv7.3', 2112, 1184) == 'example-rpgv7.3-wide'

def test_hash_mismatch_and_extra_executable_are_rejected(bundle):
    source, data = bundle
    digest = seal(source)
    with pytest.raises(themes.ThemeError, match='trusted'):
        themes.install_bundle(source, data, '0' * 64)
    (source / 'postinstall.py').write_text('raise AssertionError()')
    with pytest.raises(themes.ThemeError, match='Unsupported theme file'):
        themes.install_bundle(source, data, digest)
    assert not themes.installed(data)['themes']

def test_a_dataset_figure_installs_and_anything_else_in_text_is_refused(bundle):
    source, data = bundle
    genre = json.loads((source / 'genre.json').read_text())
    assert genre.get('dataset'), 'the RPG pack declares a DATASET page'
    genre['dataset']['figure'] = 'dataset_figure.txt'
    save(source / 'genre.json', genre)
    (source / 'dataset_figure.txt').write_text('not a picture')
    with pytest.raises(themes.ThemeError, match='data URL'):
        themes.install_bundle(source, data, seal(source))
    (source / 'dataset_figure.txt').write_text('data:image/png;base64,iVBORw0KGgo=\n')
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import genres
    genres.load()
    assert genres.dataset('example')['figure'] == 'data:image/png;base64,iVBORw0KGgo='

def test_link_and_changed_registered_release_are_rejected(bundle, tmp_path):
    source, data = bundle
    digest = seal(source)
    themes.install_bundle(source, data, digest)
    path = themes.package_roots(data)[0] / 'example' / 'genre.json'
    path.write_text('{}')
    with pytest.raises(themes.ThemeError):
        themes.package_roots(data)
    (source / 'recipes.json').unlink()
    (source / 'recipes.json').symlink_to(ROOT / 'packages' / 'rpg' / 'recipes.json')
    with pytest.raises(themes.ThemeError, match='links'):
        themes.install_bundle(source, data, digest)

def test_failed_upgrade_keeps_selected_release_and_old_content(bundle):
    source, data = bundle
    old = seal(source)
    themes.install_bundle(source, data, old)
    original = themes.installed(data)
    save(source / 'compiler.json', {'schema_version': 1, 'id': 'legacy-v1', 'writer': {'NO_SUCH_LAW': 'text'}})
    new = seal(source)
    with pytest.raises(ValueError, match='Compiler fields'):
        themes.install_bundle(source, data, new)
    assert themes.installed(data) == original
    kept = themes.package_roots(data)[0] / 'example'
    assert (kept / 'genre.json').is_file() and not (kept / 'compiler.json').exists()

def test_a_theme_overlay_changes_the_engine_profile_for_every_theme(bundle):
    source, data = bundle
    save(source / 'compiler.json', {'schema_version': 1, 'id': 'legacy-v1', 'engine_overlay': True,
                                    'writer': {'MOTION_FORM_LAW': 'EXAMPLE OVERLAY LAW'}})
    themes.install_bundle(source, data, seal(source))
    import engine
    from engine.core.services import content_defaults
    assert content_defaults.writer_text('MOTION_FORM_LAW') == ''
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    assert content_defaults.writer_text('MOTION_FORM_LAW') == 'EXAMPLE OVERLAY LAW'
    with content_defaults.using_theme('rpg'):
        assert content_defaults.writer_text('MOTION_FORM_LAW') == 'EXAMPLE OVERLAY LAW'
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages')
    assert content_defaults.writer_text('MOTION_FORM_LAW') == ''

def test_an_overlay_installed_after_startup_asks_for_a_restart(bundle, monkeypatch):
    source, data = bundle
    save(source / 'compiler.json', {'schema_version': 1, 'id': 'legacy-v1', 'engine_overlay': True,
                                    'writer': {'MOTION_FORM_LAW': 'EXAMPLE OVERLAY LAW'}})
    import engine
    from engine.core.services import content_defaults
    monkeypatch.setattr(content_defaults, '_LOADED', ())
    assert not content_defaults.restart_needed()
    themes.install_bundle(source, data, seal(source))
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    assert content_defaults.restart_needed()
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages')
    assert not content_defaults.restart_needed()

def test_rpg_armor_and_unknown_theme_do_not_get_hardware_repair(bundle):
    from engine.core import genres
    genres.load()
    from engine.core.services.prompt_repair import repair_face_accessory
    text = 'A knight raises steel bracers beside his mouth.'
    assert repair_face_accessory(text, 'rpg') == (text, [])
    assert repair_face_accessory(text) == (text, [])

def test_version_one_migration_keeps_rows_and_verifies_backup(tmp_path):
    import sqlite3
    from server import studio_schema
    path = tmp_path / 'catalog.db'
    with sqlite3.connect(path) as conn:
        conn.executescript(studio_schema.SCHEMA.read_text())
        conn.execute('PRAGMA user_version = 1')
        conn.execute("INSERT INTO app_settings VALUES ('saved','retained','now')")
    studio_schema.install(path)
    studio_schema.verify(path)
    backups = list(tmp_path.glob('catalog.db.v1-backup-*.sqlite3'))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as conn:
        assert conn.execute('PRAGMA user_version').fetchone() == (1,)
        assert conn.execute('SELECT value FROM app_settings').fetchone() == ('retained',)
        assert 'wearing' not in [r[1] for r in conn.execute('PRAGMA table_info(images)')]
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT value FROM app_settings').fetchone() == ('retained',)
        assert 'wearing' in [r[1] for r in conn.execute('PRAGMA table_info(images)')]
        assert 'emotional_reach' in [r[1] for r in conn.execute('PRAGMA table_info(scenes)')]
    studio_schema.install(path)
    assert list(tmp_path.glob('catalog.db.v1-backup-*.sqlite3')) == backups

def test_explicit_emotion_reach_and_wardrobe_state(bundle):
    source, data = bundle
    genre = json.loads((source / 'genre.json').read_text())
    genre['capabilities'].update(emotion=True, wardrobe_state=True)
    genre['render']['condition_grammar'] = 'garment'
    keys = [r['key'] for r in genre['composure']['rungs']]
    genre['composure']['ceiling'] = keys[1]
    genre['composure']['rungs'][2]['earned'] = 'event'
    genre['composure']['rungs'][3]['earned'] = 'affect'
    genre['composure']['rungs'][4]['earned'] = 'after'
    save(source / 'genre.json', genre)
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import genres
    genres.load()
    from engine.core.services import jobs, assembly
    beats = [{'composure': keys[2]}, {'composure': keys[4]}]
    assert jobs._earned_composures(beats, 'example', 4, reach='') == [keys[1], keys[1]]
    assert jobs._earned_composures(beats, 'example', 4, reach='event') == [keys[2], keys[4]]
    assert jobs._directed_reach('example', 'event', 'crying', 'quiet reading') == ''
    assert jobs._directed_reach('example', 'event', 'crying', 'crying beside the window') == 'event'
    outfit = {'pieces': '[{"type":"Shirt","color":"White"}]', 'otype':'Shirt', 'color':'White', 'material':'Cotton', 'pattern':'Solid', 'details':'', 'fit':'', 'length':'', 'legwear':'', 'footwear':''}
    assert assembly.declared_wearing({'wearing':'{"pieces": [0]}'}, outfit, 'example') is None
    outfit['pieces'] = '[]'
    outfit['garments'] = 'a cotton shirt, wool trousers'
    pieces = assembly.outfit_pieces(outfit, 'example')
    assert len(pieces) == 2
    wearing, faults = jobs._declared_wearing((outfit, 'example'), [{'beat':'Standing', 'wearing':[1]}], [], 0)
    assert not faults
    assert assembly.declared_wearing({'wearing':wearing[0], 'beat':'Standing'}, outfit, 'example') == [1]
    assert assembly.declared_wearing({'wearing':wearing[0], 'beat':'Changed'}, outfit, 'example') is None
    text = assembly.worn_outfit_text(outfit, 'example', [1])
    assert 'trousers' in text and 'shirt' not in text

def test_scene_plan_persists_new_declarations_without_provider(bundle):
    import asyncio
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import db, genres
    from engine.core.services.jobs import JobPools
    from engine.core.routes.scenes import create_scene
    from engine.core.schemas import SceneCreate
    from server.studio_schema import install
    genres.load()
    install(data / 'studio' / 'catalog.db')
    with db.connect() as conn:
        scene = create_scene(SceneCreate(category='example', title='Test scene', brief='Quiet reading', target_count=1), conn)
        class Writer:
            name = 'fixture'
            async def write(self, kind, context):
                assert kind == 'scene_beats'
                return {'beats':[{'beat':'Standing beside a stone arch', 'camera':'wide front', 'rung':1}]}
        pools = JobPools(Writer(), object())
        job = {'id':'fixture-job','target_id':scene['id']}
        conn.execute("INSERT INTO jobs(id,lane,kind,label,state,target_type,target_id,payload,created_at) VALUES(?,?,?,?,?,?,?,?,?)", ('fixture-job','writer','scene_plan','Plan','running','scene',scene['id'],'{}','now'))
        conn.commit()
        asyncio.run(pools._scene_plan(conn, job, {}))
        row = conn.execute('SELECT wearing, composure FROM images WHERE scene_id=?', (scene['id'],)).fetchone()
        assert row is not None
        assert row['wearing'] == ''

def test_host_preview_is_available_offline_and_never_creates_jobs():
    import sqlite3
    from fastapi.testclient import TestClient
    from server.app import create_app
    app = create_app()
    host = app.state.studio
    host.module.install()
    with TestClient(app) as client:
        response = client.post('/api/studio/scenes', json={'category':'rpg','title':'Preview','brief':'A quiet courtyard'})
        assert response.status_code == 201, response.text
        scene = response.json()
        preview = client.post(f"/api/studio/scenes/{scene['id']}/draft-preview", json={'base_rev':scene['rev']})

        assert preview.status_code == 422, preview.text
        with sqlite3.connect(host.module.catalog) as conn:
            assert conn.execute('SELECT count(*) FROM jobs').fetchone()[0] == 0
            assert conn.execute('SELECT rev FROM scenes WHERE id=?',(scene['id'],)).fetchone()[0] == scene['rev']

def test_scene_direction_earns_only_quoted_emotion(bundle):
    import asyncio
    source, data = bundle
    genre = json.loads((source / 'genre.json').read_text())
    genre['capabilities']['emotion'] = True
    keys = [r['key'] for r in genre['composure']['rungs']]
    genre['composure']['ceiling'] = keys[1]
    genre['composure']['rungs'][2]['earned'] = 'event'
    (genre.get('flow') or {}).pop('brief_expand', None)
    genre.pop('set_variants', None)
    genre.pop('dataset', None)
    save(source / 'genre.json', genre)
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import db, genres
    from engine.core.services.jobs import JobPools
    from engine.core.routes.scenes import create_scene
    from engine.core.schemas import SceneCreate
    from server.studio_schema import install
    genres.load()
    install(data / 'studio' / 'catalog.db')
    with db.connect() as conn:
        scene = create_scene(SceneCreate(category='example', title='Test', brief='Quiet reading'), conn)
        class Writer:
            name = 'fixture'
            async def write(self, kind, context):
                assert kind == 'scene_direction'
                return {'title':'Test','direction':'Quiet reading','progression':'Read','emotion':'crying','emotion_reach':'event'}
        pools = JobPools(Writer(), object())
        asyncio.run(pools._scene_direction(conn, {'id':'fixture','target_id':scene['id']}, {}))
        row = conn.execute('SELECT emotional_register, emotional_reach FROM scenes WHERE id=?',(scene['id'],)).fetchone()
        assert tuple(row) == ('crying', '')

def test_missing_models_and_conflicts_never_activate(bundle):
    source, data = bundle
    manifest = json.loads((source / 'install.json').read_text())
    manifest['files'][0]['sha256'] = '1' * 64
    save(source / 'install.json', manifest)
    with pytest.raises(themes.ThemeError, match='conflicts'):
        themes.install_bundle(source, data, seal(source))
    assert themes.installed(data)['themes'] == {}

def test_install_refuses_a_data_root_inside_the_application_checkout(bundle, tmp_path):
    source, _data = bundle
    digest = seal(source)
    inside = ROOT / 'private' / 'this-does-not-exist' / 'nested'
    with pytest.raises(themes.ThemeError, match='outside the application folder'):
        themes.install_bundle(source, inside, digest)
    assert not inside.exists()
    with pytest.raises(themes.ThemeError, match='outside the application folder'):
        themes.installed(inside)
    with pytest.raises(themes.ThemeError, match='outside the application folder'):
        themes.package_roots(inside)
    link = tmp_path / 'link-into-checkout'
    link.symlink_to(ROOT)
    with pytest.raises(themes.ThemeError, match='outside the application folder'):
        themes.install_bundle(source, link / 'data', digest)

def test_local_preview_compiles_without_provider_or_catalog(bundle):
    config = json.loads((ROOT / 'engine/core/legacy-authoring-v1.json').read_text())['local_draft']
    from engine.core.services.draft_preview import build_plan
    result = build_plan({'target_count':2,'intensity':2,'style':'Natural'}, [{'card':{'age':31},'outfit':None}], config)
    assert len(result['shots']) == 2
    assert all(isinstance(shot['prompt'], str) for shot in result['shots'])
    assert all(len(shot['checks']) == 8 for shot in result['shots'])

def _own_host_files():
    import json as _json
    document = {"schema": 1, "module": "landscapes", "version": "1",
                "origins": [{"name": "own", "base": "https://cdn.example.org/models/"}],
                "files": [{"group": "styles", "path": "loras/landscape.safetensors", "bytes": 1000, "sha256": "c" * 64,
                           "url": "https://cdn.example.org/models/landscape.safetensors", "auth": "none"}]}
    return {"install.json": _json.dumps(document).encode()}

def test_a_theme_whose_host_is_not_accepted_installs_nothing():
    from installer import themes
    with pytest.raises(themes.ThemeError, match="cdn.example.org"):
        themes._consent(_own_host_files(), [], None)

def test_accepting_a_host_the_theme_never_declares_is_refused():
    from installer import themes
    with pytest.raises(themes.ThemeError, match="Only hosts"):
        themes._consent(_own_host_files(), ["cdn.example.org", "elsewhere.example.net"], None)

@pytest.mark.parametrize("budget", [0, -1, 51, True, "5"])
def test_a_model_budget_must_be_a_bounded_amount(budget):
    from installer import themes
    with pytest.raises(themes.ThemeError, match="budget"):
        themes._consent(_own_host_files(), ["cdn.example.org"], budget)

def test_consent_records_the_accepted_hosts_and_budget():
    from installer import themes
    assert themes._consent(_own_host_files(), ["cdn.example.org"], 3) == {"hosts": ["cdn.example.org"], "model_budget": 3.0}

def test_a_theme_cannot_replace_another_themes_file_with_different_bytes(tmp_path, monkeypatch):
    import json as _json
    row = {"group": "a", "path": "loras/shared.safetensors", "bytes": 1000, "sha256": "c" * 64,
           "url": "https://civitai.com/api/download/models/1?fileId=2", "auth": "civitai"}
    first = tmp_path / "first"
    first.mkdir()
    (first / "install.json").write_text(_json.dumps({"schema": 1, "module": "first", "version": "1", "files": [row]}))
    monkeypatch.setattr(themes, "package_roots_for", lambda _root, _gid, _digest: first)
    registry = {"schema": 1, "themes": {"first": {"id": "first", "digest": "e" * 64}}}
    same = {"install.json": _json.dumps({"files": [row]}).encode()}
    themes._refuse_collisions(tmp_path, registry, "second", same)
    different = {"install.json": _json.dumps({"files": [{**row, "sha256": "d" * 64}]}).encode()}
    with pytest.raises(themes.ThemeError, match="first theme"):
        themes._refuse_collisions(tmp_path, registry, "second", different)

def test_a_theme_carries_its_deck_files_and_nothing_else_in_that_folder(bundle):
    source, data = bundle
    (source / 'decks').mkdir(exist_ok=True)
    (source / 'decks' / 'face.json').write_text('{"deck": "face", "cards": []}')
    (source / 'decks' / '_facets.json').write_text('{"facets": {}}')
    digest = seal(source)
    themes.install_bundle(source, data, digest)
    installed = themes.package_roots(data)
    assert any((root / 'example' / 'decks' / 'face.json').is_file() for root in installed)
    (source / 'decks' / 'notes.md').write_text('not a deck')
    with pytest.raises(themes.ThemeError, match='Unsupported theme file'):
        themes.create_manifest(source)
    (source / 'decks' / 'notes.md').unlink()
    (source / 'decks' / 'nested').mkdir()
    with pytest.raises(themes.ThemeError, match='Unexpected theme directory'):
        themes.create_manifest(source)

def test_an_installed_theme_speaks_its_own_labels(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import genres, i18n
    genres.load()
    i18n.load()
    shown = i18n.localise_pack(genres.pack('example'), 'example')
    assert shown['label'] and not shown['label'].startswith('identity.')

def test_an_installed_theme_reads_its_decks_from_where_it_was_installed(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.core import genres
    genres.load()
    folder = genres.pack_dir('example')
    assert (folder / 'genre.json').is_file()
    assert any(folder.is_relative_to(root) for root in themes.package_roots(data))
    assert genres.pack_dir('rpg') == ROOT / 'packages' / 'rpg'

def test_a_theme_may_declare_the_test_frame_studio_renders_after_it_installs(bundle):
    source, data = bundle
    genre = json.loads((source / 'genre.json').read_text())
    genre['render']['proof_prompt'] = 'A quiet reading room at dusk, one lamp lit.'
    save(source / 'genre.json', genre)
    receipt = themes.install_bundle(source, data, seal(source))
    assert receipt['id'] == 'example'

def test_a_render_resolves_an_installed_themes_own_recipe(bundle):
    source, data = bundle
    themes.install_bundle(source, data, seal(source))
    import engine
    engine.configure(data_dir=data / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data))
    from engine.farm.recipe_source import _recipe_for_ticket
    own = json.loads((source / 'recipes.json').read_text())['recipes'][0]['id']
    assert _recipe_for_ticket(own)['id'] == own
    assert _recipe_for_ticket('rpgv7.3')['id'] == 'rpgv7.3'
