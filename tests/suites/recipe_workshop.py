""""""
from __future__ import annotations

import asyncio
import io
import json
import shutil
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
STAMP = '2026-01-01T00:00:00Z'
ADDED = 'added_test.safetensors'
ALIEN = 'zz_other_only.safetensors'

class _Change:
    def __getattr__(self, name):
        from engine.rendering import recipe_change
        return getattr(recipe_change, name)

rc = _Change()

@pytest.fixture(autouse=True)
def _engine_is_configured(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path / 'studio', packages_dir=ROOT / 'packages')

def png() -> bytes:
    from PIL import Image
    buffer = io.BytesIO()
    Image.new('RGB', (4, 4), (20, 40, 60)).save(buffer, 'PNG')
    return buffer.getvalue()

def clone_theme(themes_root: Path) -> None:
    dest = themes_root / 'zzother'
    shutil.copytree(ROOT / 'packages' / 'rpg', dest)
    genre = json.loads((dest / 'genre.json').read_text(encoding='utf-8'))
    genre['id'] = 'zzother'
    render = genre['render']
    render['weights'] = [{'source': 'huggingface', 'file': ALIEN, 'sha256': '0' * 64}]
    render['recipe_defs'] = {'alt': {'label': 'Alt', 'enabled': True, 'loras': [[ALIEN, 0.5]]}}
    render['recipes'] = ['zzother/alt']
    render['default_recipe_by_kind'] = {kind: 'zzother/alt' for kind in ('portrait', 'outfit', 'scene')}
    render.pop('reference_prompts', None)
    (dest / 'recipes.json').unlink()  
    (dest / 'genre.json').write_text(json.dumps(genre), encoding='utf-8')

def loras(workflow: dict) -> list[tuple[str, float]]:
    return [(n['inputs']['lora_name'], n['inputs']['strength_model']) for _, n in sorted(workflow.items())
            if n.get('class_type') == 'LoraLoaderModelOnly']

def steps(workflow: dict) -> set:
    return {n['inputs']['steps'] for n in workflow.values() if 'steps' in (n.get('inputs') or {})}

class FakePools:
    def __init__(self):
        self.specs: list[dict] = []

    def enqueue_many(self, conn, specs):
        for spec in specs:
            number = len(self.specs)
            conn.execute(
                "INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, payload, engine, priority, created_at) "
                "VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, '', ?, ?)",
                (f'job_{number}', spec['lane'], spec['kind'], spec['label'], spec['target_type'],
                 spec['target_id'], json.dumps(spec['payload']), spec['priority'], STAMP))
            self.specs.append(spec)
        conn.commit()
        return specs

class World:
    def __init__(self, client, conn, pools, root: Path):
        self.client, self.conn, self.pools, self.root = client, conn, pools, root
        self.lab = FakePools()
        self.card_id = ''
        self.scene_id = ''
        self.specs: dict[str, dict] = {}
        self.image_ids: list[str] = []

    def report(self, loras=(ADDED,), models=(), samplers=(), schedulers=()):
        from engine.core.services import app_settings, workshop_files
        app_settings.set_json(self.conn, workshop_files.INVENTORY_SETTING,
                              {'loras': list(loras), 'models': list(models), 'samplers': list(samplers),
                               'schedulers': list(schedulers), 'reported_at': STAMP, 'source': 'renderer'})

    def replace_spec(self, image_id, spec):
        self.conn.execute('UPDATE renders SET recipe = ? WHERE subject_id = ?',
                          (json.dumps({**spec['render_recipe'], 'execution': {'spec': spec}}), image_id))
        self.conn.commit()

def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()

@pytest.fixture
def world(tmp_path):
    import engine
    from server.studio_schema import install

    themes = tmp_path / 'themes'
    themes.mkdir()
    clone_theme(themes)
    studio = tmp_path / 'studio'
    engine.configure(data_dir=studio, packages_dir=ROOT / 'packages', additional_packages_dirs=(themes,),
                     comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError('No provider calls in tests')))
    from engine.core import db, genres
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.jobs import JobPools

    genres.load()
    assert not genres.quarantined(), genres.quarantined()
    install(studio / 'catalog.db')

    class InertWriter:
        name = 'synthetic'

        async def write(self, *_):
            raise AssertionError('No writer in this suite')

    pools = JobPools(InertWriter(), ComfyRenderer())
    app = FastAPI()
    app.state.pools = pools
    import importlib
    for name in ('cards', 'scenes', 'images', 'workshop'):
        app.include_router(importlib.import_module(f'engine.core.routes.{name}').router, prefix='/api')
    conn = db.connect()
    with TestClient(app) as client:
        w = World(client, conn, pools, studio)
        card = ok(client.post('/api/cards', json={'category': 'rpg', 'name': 'Synthetic Knight', 'age': 32}), 201)
        scene = ok(client.post('/api/scenes', json={'category': 'rpg', 'title': 'Blue Hour Test'}), 201)
        scene = ok(client.put(f"/api/scenes/{scene['id']}/cast",
                              json={'base_rev': scene['rev'], 'cast': [{'card_id': card['id']}]}))
        w.card_id, w.scene_id = card['id'], scene['id']
        for i in range(3):
            image = ok(client.post(f"/api/scenes/{scene['id']}/images", json={'beat': f'Beat {i}.'}), 201)
            conn.execute('UPDATE images SET prompt = ? WHERE id = ?', (f'A frame of the set, shot {i}.', image['id']))
            conn.commit()
            frozen = json.loads(pools.enqueue(conn, 'render', 'image_render', 'Synthetic', 'image', image['id'],
                                              {'seed': 100 + i})['payload'])['render_spec']
            conn.execute('DELETE FROM jobs')
            conn.execute(
                "INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, recipe, "
                "seed, width, height, file_path, created_at) VALUES (?, 'image', ?, 1, ?, 'comfy', ?, ?, ?, ?, ?, ?)",
                (f'r{i}', image['id'], frozen['stored_prompt'],
                 json.dumps({**frozen['render_recipe'],
                             'execution': {'spec': frozen, 'receipt': {'provider_elapsed_seconds': 12.5 + i}}}),
                 frozen['seed'], frozen['width'], frozen['height'], f'renders/r{i}.png', STAMP))
            conn.commit()
            w.specs[image['id']] = frozen
            w.image_ids.append(image['id'])
        yield w
    conn.close()

def column(key='c2', label='', change=None):
    return {'key': key, 'label': label, 'change': change or {}}

def base_loras(world):
    return world.specs[world.image_ids[0]]['resolved_recipe']['loras']

STACK = {'id': 'x', 'steps': 12, 'cfg': 1.0, 'loras': [['a.safetensors', 0.5], ['b.safetensors', 0.7]],
         'detailer': {'loras': [['face.safetensors', 1.0]]}}

def test_an_empty_change_is_the_stack_unchanged_and_a_copy():
    out = rc.apply(STACK, {})
    assert out == STACK and out is not STACK and out['loras'] is not STACK['loras']
    assert rc.is_empty({}) and rc.is_empty(None)

def test_set_reweights_in_place_and_appends_what_the_stack_lacks():
    out = rc.apply(STACK, {'loras': {'set': [['c.safetensors', 0.3], ['a.safetensors', 0.9]]}})
    assert out['loras'] == [['a.safetensors', 0.9], ['b.safetensors', 0.7], ['c.safetensors', 0.3]]

def test_remove_drops_and_a_file_the_arm_lacks_is_no_fault():
    out = rc.apply(STACK, {'loras': {'remove': ['b.safetensors', 'absent.safetensors']}})
    assert out['loras'] == [['a.safetensors', 0.5]]

def test_only_the_stacks_own_line_is_touched():
    out = rc.apply(STACK, {'loras': {'remove': ['face.safetensors']}})
    assert out['detailer'] == STACK['detailer']

def test_scalars_replace():
    out = rc.apply(STACK, {'steps': 20, 'cfg': 1.5, 'model': 'm.safetensors'})
    assert (out['steps'], out['cfg'], out['model']) == (20, 1.5, 'm.safetensors')

def test_normalise_is_canonical():
    a = rc.normalise({'loras': {'remove': ['z', 'a'], 'set': [['c', 0.1], ['c', 0.2]]}, 'steps': 20.0})
    assert a == {'steps': 20, 'loras': {'remove': ['a', 'z'], 'set': [['c', 0.2]]}}

@pytest.mark.parametrize('change, why', [
    ({'shft': 3}, 'does not take'),
    ({'steps': 0}, 'between'),
    ({'steps': 12.5}, 'whole number'),
    ({'cfg': float('nan')}, 'between'),
    ({'loras': {'remove': ['a'], 'set': [['a', 1]]}}, 'both removed and set'),
    ({'loras': {'set': [['../x.safetensors', 1]]}}, 'not a file'),
    ({'loras': {'set': [['/abs.safetensors', 1]]}}, 'not a file'),
    ({'loras': {'set': [['a', 9]]}}, 'between'),
    ({'model': '..\\a.safetensors'}, 'not a file'),
    ({'model': 'Krea\\..\\..\\a.safetensors'}, 'not a file'),
    ({'model': '\\abs.safetensors'}, 'not a file'),
    ({'model': '\\\\server\\share\\a.safetensors'}, 'not a file'),
    ({'model': 'C:\\models\\a.safetensors'}, 'not a file'),
    ({'model': 'C:a.safetensors'}, 'not a file'),
])
def test_a_bad_change_is_refused_by_name(change, why):
    with pytest.raises(rc.ChangeRefused, match=why):
        rc.normalise(change)

def test_a_windows_subfolder_is_kept_as_comfyui_lists_it():
    change = rc.normalise({'model': 'Krea\\base.safetensors',
                           'loras': {'set': [['Krea\\Slider-KREA2.safetensors', 0.8]], 'remove': ['old\\x.safetensors']}})
    assert change == {'model': 'Krea\\base.safetensors',
                      'loras': {'remove': ['old\\x.safetensors'], 'set': [['Krea\\Slider-KREA2.safetensors', 0.8]]}}

@pytest.mark.parametrize('first, second', [
    ({'loras': {'set': [['c', 0.3]]}}, {'loras': {'remove': ['c']}}),
    ({'loras': {'remove': ['a']}}, {'loras': {'set': [['a', 0.2]]}}),
    ({'steps': 18, 'loras': {'set': [['b', 1.0]]}}, {'steps': 22, 'loras': {'set': [['d', 0.4]]}}),
])
def test_merge_does_what_the_two_do_in_turn(first, second):
    in_turn = rc.apply(rc.apply(STACK, first), second)
    merged = rc.apply(STACK, rc.merge(first, second))
    assert sorted(tuple(line) for line in merged['loras']) == sorted(tuple(line) for line in in_turn['loras'])
    assert merged.get('steps') == in_turn.get('steps')

def test_added_files_names_what_a_change_brings_in():
    assert rc.added_files({'model': 'm', 'loras': {'set': [['c', 1]], 'remove': ['a']}}) == {'loras': ['c'], 'models': ['m']}

def test_a_minted_id_is_recognised_by_its_prefix_alone():
    assert rc.is_minted_id('mint-warm-cabin-3f2a1b')
    assert not rc.is_minted_id('plain') and not rc.is_minted_id('styles/mint-x') and not rc.is_minted_id(None)

def test_sampler_and_scheduler_replace_on_a_one_pass_stack():
    out = rc.apply(STACK, {'sampler': 'dpmpp_2m', 'scheduler': 'karras'})
    assert (out['sampler'], out['scheduler']) == ('dpmpp_2m', 'karras')

def test_a_stack_that_samples_in_passes_refuses_a_sampler_change():
    with pytest.raises(rc.ChangeRefused, match='per pass'):
        rc.apply({**STACK, 'engine': 'multipass'}, {'sampler': 'euler'})

@pytest.mark.parametrize('name', ['Euler A', '', 'x' * 60, '../euler'])
def test_a_sampler_name_is_a_plain_identifier(name):
    if not name:
        assert rc.normalise({'sampler': name}) == {}
        return
    with pytest.raises(rc.ChangeRefused, match='not a sampler name'):
        rc.normalise({'sampler': name})

def test_respec_refuses_a_frame_record_that_does_not_verify(world):
    from engine.rendering.respec import respec
    spec = world.specs[world.image_ids[0]]
    with pytest.raises(ValueError, match='digest'):
        respec({**spec, 'seed': spec['seed'] + 1}, 'grid-x-c2', {'steps': 20})
    with pytest.raises(ValueError, match='no frozen'):
        respec({}, 'grid-x-c2', {})
    with pytest.raises(ValueError, match='own recipe id'):
        respec(spec, '  ', {})

def test_respec_changes_the_stack_and_keeps_every_other_input(world):
    from engine.core.services.render_specs import validate_request
    from engine.rendering.respec import respec
    spec = world.specs[world.image_ids[0]]
    first = spec['resolved_recipe']['loras'][0][0]
    frozen = respec(spec, 'grid-x-c2', {'steps': 22, 'loras': {'remove': [first], 'set': [[ADDED, 0.6]]}})
    assert validate_request(frozen)['digest'] == frozen['digest']
    request = frozen
    assert validate_request(request, 'comfy')['workflow_sha256'] == request['workflow_sha256']
    names = [n for n, _ in loras(request['workflow'])]
    assert ADDED in names and first not in names
    assert steps(request['workflow']) == {22}
    for key in ('prompt', 'negative', 'stored_prompt', 'seed', 'width', 'height'):
        assert frozen[key] == spec[key]
        assert request.get(key, frozen[key]) == frozen[key]
    assert frozen['recipe_id'] == 'grid-x-c2' and request['recipe_id'] == 'grid-x-c2'
    assert frozen['render_recipe']['declared_recipe_id'] == spec['recipe_id']
    assert frozen['changed_from'] == {'recipe_id': spec['recipe_id'], 'digest': spec['digest']}
    assert frozen['recipe_change'] == rc.normalise({'steps': 22, 'loras': {'remove': [first], 'set': [[ADDED, 0.6]]}})
    assert frozen['test_purpose'] == 'recipe_lab'

def test_respec_of_nothing_is_the_frames_own_workflow(world):
    from engine.rendering.respec import respec
    spec = world.specs[world.image_ids[0]]
    frozen = respec(spec, 'grid-x-c2', {})
    assert frozen['workflow'] == spec['workflow']
    assert frozen['composed_prompt'] == spec['composed_prompt']

def test_no_file_is_offered_before_the_renderer_lists_any(world):
    from engine.core.services import workshop
    out = workshop.files(world.conn, 'rpg')
    assert out['reported'] is False and out['loras'] == [] and out['models'] == []

def test_the_list_is_the_report_less_another_themes_files_with_hide_flags(world):
    from engine.core.services import workshop
    assert ALIEN in workshop.foreign_files('rpg') and ALIEN not in workshop.foreign_files('zzother')
    world.report(loras=[ADDED, ALIEN])
    assert [r['file'] for r in workshop.files(world.conn, 'rpg')['loras']] == [ADDED]
    assert {r['file'] for r in workshop.files(world.conn, 'zzother')['loras']} == {ADDED, ALIEN}
    workshop.set_hidden(world.conn, 'rpg', ADDED, True)
    assert workshop.files(world.conn, 'rpg')['loras'] == [{'file': ADDED, 'hidden': True}]
    assert workshop.hidden(world.conn, 'zzother') == []
    workshop.set_hidden(world.conn, 'rpg', ADDED, False)
    assert workshop.files(world.conn, 'rpg')['loras'][0]['hidden'] is False

def test_files_hide_and_show_in_bulk_per_theme(world):
    from engine.core.services import workshop
    world.report(loras=['a.safetensors', 'b.safetensors', 'c.safetensors'])
    workshop.set_hidden(world.conn, 'rpg', ['a.safetensors', 'b.safetensors'], True)
    shown = {r['file']: r['hidden'] for r in workshop.files(world.conn, 'rpg')['loras']}
    assert shown == {'a.safetensors': True, 'b.safetensors': True, 'c.safetensors': False}
    workshop.set_hidden(world.conn, 'rpg', ['a.safetensors'], False)
    assert workshop.hidden(world.conn, 'rpg') == ['b.safetensors']
    assert workshop.hidden(world.conn, 'zzother') == []
    with pytest.raises(workshop.WorkshopError, match='Name the file'):
        workshop.set_hidden(world.conn, 'rpg', ['  '], True)
    with pytest.raises(workshop.WorkshopError, match='Unknown setting'):
        workshop.set_hidden(world.conn, 'nowhere', ['a.safetensors'], True)

def test_the_themes_wall_is_built_from_the_files_each_themes_styles_load(world):
    from engine.core.services import workshop, workshop_files
    table, unresolved, _fault = workshop_files._required_for(['rpg', 'zzother'])
    assert table[ALIEN]['genres'] == ['zzother'] and not unresolved
    assert all('rpg' in table[n]['genres'] for n, _ in base_loras(world))
    assert ALIEN in workshop.foreign_files('rpg') and ALIEN not in workshop.foreign_files('zzother')

@pytest.mark.parametrize('combo', [False, True])
def test_the_loader_lists_are_read_in_either_combo_shape(combo):
    from engine.core.services import workshop_files
    declaration = ['COMBO', {'options': ['b.safetensors', 'a.safetensors']}] if combo else [['b.safetensors', 'a.safetensors']]
    info = {'LoraLoaderModelOnly': {'input': {'required': {'lora_name': declaration}}}}
    assert workshop_files.parse('LoraLoaderModelOnly', 'lora_name', info) == ['a.safetensors', 'b.safetensors']
    assert workshop_files.parse('LoraLoaderModelOnly', 'lora_name', {}) == []

def renderer_answers(url, token, timeout, asked=None):
    if asked is not None:
        asked.append(url)
    cls = url.rsplit('/', 1)[1]
    if cls == 'KSampler':
        return {cls: {'input': {'required': {'sampler_name': [['euler', 'dpmpp_2m']], 'scheduler': [['simple']]}}}}
    field = {'LoraLoaderModelOnly': 'lora_name', 'UNETLoader': 'unet_name'}[cls]
    return {cls: {'input': {'required': {field: [[f'{cls}.safetensors']]}}}}

def test_the_renderer_is_asked_two_small_classes_and_never_the_whole_schema():
    from engine.core.services import workshop_files
    asked = []
    out = workshop_files.fetch('https://renderer.invalid/', 'tok',
                               get_json=lambda url, token, timeout: renderer_answers(url, token, timeout, asked))
    assert out['loras'] == ['LoraLoaderModelOnly.safetensors'] and out['models'] == ['UNETLoader.safetensors']
    assert out['samplers'] == ['dpmpp_2m', 'euler'] and out['schedulers'] == ['simple']
    assert asked == ['https://renderer.invalid/object_info/LoraLoaderModelOnly',
                     'https://renderer.invalid/object_info/UNETLoader',
                     'https://renderer.invalid/object_info/KSampler']

def test_a_good_report_is_stored_and_an_empty_one_never_replaces_it(world, monkeypatch):
    from engine.core import config
    from engine.core.services import workshop, workshop_files
    monkeypatch.setattr(config, 'comfy_endpoint', lambda: ('https://renderer.invalid', ''))
    assert workshop_files.refresh(world.conn, get_json=renderer_answers) is True
    assert [r['file'] for r in workshop.files(world.conn, 'rpg')['loras']] == ['LoraLoaderModelOnly.safetensors']
    empty = lambda url, token, timeout: {}
    assert workshop_files.refresh(world.conn, get_json=empty) is False

    def down(url, token, timeout):
        raise ConnectionError('refused')

    assert workshop_files.refresh(world.conn, get_json=down) is False
    assert [r['file'] for r in workshop.files(world.conn, 'rpg')['loras']] == ['LoraLoaderModelOnly.safetensors']

    def unconfigured():
        raise RuntimeError('not configured')

    monkeypatch.setattr(config, 'comfy_endpoint', unconfigured)
    assert workshop_files.refresh(world.conn, get_json=renderer_answers) is False

def managed_record(tmp_path, receipts, volume='vol1'):
    managed = tmp_path / 'managed'
    (managed / 'runs').mkdir(parents=True)
    (managed / 'settings.json').write_text(json.dumps({'volume_id': volume}))
    for number, receipt in enumerate(receipts):
        run = managed / 'runs' / f'run_{number}'
        run.mkdir()
        (run / 'complete.json').write_text(json.dumps(receipt))

def test_the_install_record_lists_what_landed_on_this_drive_only(world, tmp_path):
    from engine.core.services import workshop, workshop_files
    managed_record(tmp_path, [
        {'volume_id': 'vol1', 'completed_at': 1767225600.0, 'files': [{'path': 'loras/a.safetensors'}]},
        {'volume_id': 'other', 'completed_at': 1767312000.0, 'files': [{'path': 'loras/elsewhere.safetensors'}]}])
    record = workshop_files.install_record()
    assert 'a.safetensors' in record['loras'] and 'elsewhere.safetensors' not in record['loras']
    assert record['source'] == 'install_record' and record['reported_at'].startswith('2026-01-01')
    assert {'rpg-v7.safetensors'} <= set(record['loras'])
    out = workshop.files(world.conn, 'rpg')
    assert out['reported'] is True and out['sources'] == ['install_record']

def test_an_unreadable_or_foreign_record_is_no_record(world, tmp_path):
    from engine.core.services import workshop_files
    assert workshop_files.install_record() is None
    managed_record(tmp_path, [{'volume_id': 'other', 'files': []}])
    assert workshop_files.install_record() is None

def test_a_report_from_an_earlier_drive_is_left_out(world, tmp_path):
    from engine.core.services import app_settings, workshop, workshop_files
    managed_record(tmp_path, [{'volume_id': 'new', 'completed_at': 1767225600.0, 'files': [{'path': 'loras/new.safetensors'}]}],
                   volume='new')
    app_settings.set_json(world.conn, workshop_files.INVENTORY_SETTING,
                          {'loras': ['old_drive.safetensors'], 'models': [], 'volume_id': 'old',
                           'reported_at': STAMP, 'source': 'renderer'})
    out = workshop.files(world.conn, 'rpg')
    assert out['sources'] == ['install_record']
    assert 'old_drive.safetensors' not in [r['file'] for r in out['loras']]

def test_a_grid_holds_the_sets_frames_and_the_frames_stack(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    assert [r['image_id'] for r in grid['rows']] == world.image_ids
    spec = world.specs[world.image_ids[0]]
    assert grid['base']['base_recipe_id'] == (spec['render_recipe'].get('declared_recipe_id') or spec['recipe_id'])
    assert grid['base']['loras'] == [[n, float(w)] for n, w in spec['resolved_recipe']['loras']]
    assert all(r['frozen'] and r['current'] for r in grid['rows'])
    assert grid['rows'][0]['timing'] == {'execute_seconds': 12.5}

def test_a_grid_belongs_to_its_sets_theme(world):
    from engine.core.services import workshop
    with pytest.raises(workshop.WorkshopError, match='another setting'):
        workshop.create(world.conn, 'zzother', world.scene_id)
    with pytest.raises(sqlite3.IntegrityError, match='category wall'):
        world.conn.execute("INSERT INTO workshop_grids (id, genre, scene_id, created_at, updated_at) "
                           "VALUES ('g', 'zzother', ?, ?, ?)", (world.scene_id, STAMP, STAMP))
    with pytest.raises(workshop.WorkshopError, match='No such set'):
        workshop.create(world.conn, 'rpg', 'scn_none')

def test_a_set_without_a_rendered_frame_makes_no_grid(world):
    from engine.core.services import workshop
    world.conn.execute('DELETE FROM renders')
    world.conn.commit()
    with pytest.raises(workshop.WorkshopError, match='no rendered frame'):
        workshop.create(world.conn, 'rpg', world.scene_id)

def test_a_file_the_renderer_never_listed_is_refused(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    change = {'loras': {'set': [[ADDED, 0.6]]}}
    with pytest.raises(workshop.WorkshopError, match='no file list yet'):
        workshop.update(world.conn, grid['id'], column_defs=[column(change=change)])
    world.report(loras=['something_else.safetensors'])
    with pytest.raises(workshop.WorkshopError, match="not among the renderer's files"):
        workshop.update(world.conn, grid['id'], column_defs=[column(change=change)])
    loaded = base_loras(world)[0][0]
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'loras': {'set': [[loaded, 0.3]]}})])

def test_a_file_only_another_theme_loads_is_refused(world):
    from engine.core.services import workshop
    world.report(loras=[ALIEN])
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    with pytest.raises(workshop.WorkshopError, match="another setting's recipes"):
        workshop.update(world.conn, grid['id'], column_defs=[column(change={'loras': {'set': [[ALIEN, 0.5]]}})])

def test_a_column_that_changes_nothing_renders_each_frames_own_graph(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column()])
    out = workshop.render(world.conn, world.lab, grid['id'])
    assert out['queued'] == 3 and out['refused'] == []
    for spec in world.lab.specs:
        frozen = spec['payload']['render_spec']
        image_id = world.conn.execute('SELECT image_id FROM workshop_cells WHERE lab_render_id = ?',
                                      (spec['target_id'],)).fetchone()[0]
        source = world.specs[image_id]
        assert frozen['workflow'] == source['workflow']
        assert frozen['recipe_id'] == f"grid-{grid['id'].split('_', 1)[1]}-c2"
        assert frozen['changed_from']['digest'] == source['digest']
        for key in ('prompt', 'negative', 'seed', 'width', 'height'):
            assert frozen[key] == source[key]

def test_a_changed_column_changes_only_the_stack_and_never_reaches_renders(world):
    from engine.core.services import workshop
    world.report()
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    first = base_loras(world)[0][0]
    change = {'steps': 22, 'loras': {'remove': [first], 'set': [[ADDED, 0.6]]}}
    workshop.update(world.conn, grid['id'], column_defs=[column(change=change)])
    before = world.conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0]
    workshop.render(world.conn, world.lab, grid['id'])
    for spec in world.lab.specs:
        assert spec['kind'] == 'lab_render' and spec['lane'] == 'lab' and spec['dedupe'] is False
        workflow = spec['payload']['render_spec']['workflow']
        names = [n for n, _ in loras(workflow)]
        assert ADDED in names and first not in names
        assert steps(workflow) == {22}
    assert world.conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0] == before
    assert workshop.render(world.conn, world.lab, grid['id'])['queued'] == 0

def test_cells_queue_column_by_column(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c2', change={'steps': 18}), column('c3', change={'steps': 20})])
    workshop.render(world.conn, world.lab, grid['id'])
    assert [s['payload']['render_spec']['recipe_id'][-2:] for s in world.lab.specs] == ['c2', 'c2', 'c2', 'c3', 'c3', 'c3']

def test_every_row_passes_the_cast_age_gate_before_anything_queues(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    world.conn.execute('UPDATE cards SET age = NULL WHERE id = ?', (world.card_id,))
    world.conn.commit()
    out = workshop.render(world.conn, world.lab, grid['id'])
    assert out['queued'] == 0 and world.lab.specs == []
    assert sorted(r['image_id'] for r in out['refused']) == sorted(world.image_ids)
    assert all('age' in r['reason'].lower() for r in out['refused'])
    assert world.conn.execute('SELECT COUNT(*) FROM lab_renders').fetchone()[0] == 0

def test_one_row_that_fails_the_gate_leaves_the_others_queued(world, monkeypatch):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    asked = []

    def gate(conn, image):
        asked.append(image['id'])
        return (image['id'] != world.image_ids[1], 'age gate: refused for the test')

    monkeypatch.setattr(workshop.age_gate, 'check_image_cast', gate)
    out = workshop.render(world.conn, world.lab, grid['id'])
    assert sorted(asked) == sorted(world.image_ids)
    assert out['queued'] == 2 and [r['image_id'] for r in out['refused']] == [world.image_ids[1]]

def finish(world):
    for spec in world.lab.specs:
        world.conn.execute("UPDATE lab_renders SET state = 'done', file_path = 'renders/lab/f.png', execution = ? WHERE id = ?",
                           (json.dumps({'spec': spec['payload']['render_spec']}), spec['target_id']))
    world.conn.execute('DELETE FROM jobs')
    world.conn.commit()
    world.lab.specs.clear()

def test_a_column_edited_in_place_marks_its_frames_obsolete_and_renders_them_again(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    finish(world)
    workshop.mark(world.conn, grid['id'], world.image_ids[0], 'c2', starred=True)
    fresh = workshop.get(world.conn, grid['id'])
    assert all(not c['obsolete'] for c in fresh['cells'] if c['column_key'] == 'c2')
    edited = workshop.update(world.conn, grid['id'], column_defs=[column(label='Thirty', change={'steps': 30})])
    cells = [c for c in edited['cells'] if c['column_key'] == 'c2']
    assert len(cells) == 3 and all(c['obsolete'] and c['state'] == 'done' for c in cells)
    out = workshop.render(world.conn, world.lab, grid['id'])
    assert out['queued'] == 3
    assert {steps(s['payload']['render_spec']['workflow']).pop() for s in world.lab.specs} == {30}
    again = {c['image_id']: c for c in out['grid']['cells'] if c['column_key'] == 'c2'}
    assert not again[world.image_ids[0]]['starred'] and not any(c['obsolete'] for c in again.values())

def test_an_obsolete_frame_names_its_change_and_the_column_goes_back_to_it(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    finish(world)
    fresh = workshop.get(world.conn, grid['id'])
    assert all(c['rendered_change'] is None for c in fresh['cells'] if c['column_key'] == 'c2')
    edited = workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 30})])
    cells = [c for c in edited['cells'] if c['column_key'] == 'c2']
    assert len(cells) == 3 and all(c['rendered_change'] == {'steps': 18} for c in cells)
    back = workshop.update(world.conn, grid['id'], column_defs=[column(change=cells[0]['rendered_change'])])
    again = [c for c in back['cells'] if c['column_key'] == 'c2']
    assert all(c['state'] == 'done' and not c['obsolete'] and c['rendered_change'] is None for c in again)
    assert workshop.render(world.conn, world.lab, grid['id'])['queued'] == 0

def test_a_frame_still_queued_when_its_column_changes_leaves_the_queue(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    assert world.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'lab_render'").fetchone()[0] == 3
    edited = workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 24})])
    assert world.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'lab_render'").fetchone()[0] == 0
    assert all(c['state'] == 'error' for c in edited['cells'] if c['column_key'] == 'c2')
    assert workshop.render(world.conn, world.lab, grid['id'])['queued'] == 3

def test_star_and_discard_and_the_cover_is_a_starred_frame(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    cell = workshop.mark(world.conn, grid['id'], world.image_ids[2], workshop.SITE, starred=True)
    assert cell['starred'] is True
    listed = workshop.list_grids(world.conn, 'rpg')
    assert listed[0]['cover'] == 'renders/r2.png' and listed[0]['counts']['starred'] == 1
    assert workshop.mark(world.conn, grid['id'], world.image_ids[2], workshop.SITE, discarded=True)['discarded'] is True
    with pytest.raises(workshop.WorkshopError, match='No such column'):
        workshop.mark(world.conn, grid['id'], world.image_ids[2], 'c9', starred=True)

def test_rows_drop_and_come_back(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    first, second, third = world.image_ids
    dropped = workshop.update(world.conn, grid['id'], row_ids=[first, third])
    assert [r['image_id'] for r in dropped['rows']] == [first, third]
    assert [r['image_id'] for r in dropped['removed_rows']] == [second]
    with pytest.raises(workshop.WorkshopError, match='at least one row'):
        workshop.update(world.conn, grid['id'], row_ids=[])
    with pytest.raises(workshop.WorkshopError, match='twice'):
        workshop.update(world.conn, grid['id'], row_ids=[first, first])

def test_a_removed_columns_key_is_never_handed_out_again(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c2', change={'steps': 18}), column('c3', change={'steps': 20})])
    workshop.render(world.conn, world.lab, grid['id'])
    after = workshop.update(world.conn, grid['id'], column_defs=[column('c3', change={'steps': 20})])
    assert after['next_key'] == 'c4'
    with pytest.raises(workshop.WorkshopError, match='removed column'):
        workshop.update(world.conn, grid['id'], column_defs=[column('c3', change={'steps': 20}), column('c2', change={'steps': 30})])
    workshop.update(world.conn, grid['id'], column_defs=[column('c3', change={'steps': 20}), column('c4', change={'steps': 30})])
    assert workshop.render(world.conn, world.lab, grid['id'])['queued'] == 3

def test_removing_a_column_stops_its_queue(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c2', change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    assert world.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'lab_render'").fetchone()[0] == 3
    workshop.update(world.conn, grid['id'], column_defs=[])
    assert world.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'lab_render'").fetchone()[0] == 0

def test_deleting_a_grid_stops_its_queue_and_keeps_its_finished_frames(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c2', change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    finish(world)
    workshop.update(world.conn, grid['id'], column_defs=[column('c2', change={'steps': 18}), column('c3', change={'steps': 24})])
    workshop.render(world.conn, world.lab, grid['id'])
    assert world.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'lab_render'").fetchone()[0] == 3
    other = workshop.create(world.conn, 'rpg', world.scene_id, title='Kept')
    workshop.archive(world.conn, grid['id'])
    assert world.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = 'lab_render'").fetchone()[0] == 0
    assert [g['id'] for g in workshop.list_grids(world.conn, 'rpg')] == [other['id']]
    states = {c['column_key']: c['state'] for c in workshop.get(world.conn, grid['id'])['cells']}
    assert states == {'c2': 'done', 'c3': 'error'}
    with pytest.raises(workshop.WorkshopError, match='archived'):
        workshop.render(world.conn, world.lab, grid['id'])

def test_a_grid_holds_a_bounded_number_of_columns(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    too_many = [column(f'c{n}', change={'steps': 10 + n}) for n in range(2, workshop.MAX_COLUMNS + 3)]
    with pytest.raises(workshop.WorkshopError, match='at most'):
        workshop.update(world.conn, grid['id'], column_defs=too_many)

def test_a_rewritten_shot_takes_no_column(world):
    from engine.core.services import workshop
    world.conn.execute("UPDATE images SET prompt = 'A different frame now.' WHERE id = ?", (world.image_ids[1],))
    world.conn.commit()
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    assert [r['current'] for r in grid['rows']] == [True, False, True]
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    out = workshop.render(world.conn, world.lab, grid['id'])
    assert out['queued'] == 2 and [r['image_id'] for r in out['refused']] == [world.image_ids[1]]

def test_every_person_a_frozen_reference_names_passes_the_gate(world):
    from engine.core.services import workshop
    world.conn.execute("INSERT INTO cards (id, category, name, age, prompt, created_at, updated_at) "
                       "VALUES ('c_other', 'rpg', 'Not Cast', 30, 'x', ?, ?)", (STAMP, STAMP))
    world.conn.commit()
    first, second, third = world.image_ids
    world.replace_spec(first, {**world.specs[first], 'reference': {'card_id': 'c_gone'}})
    world.replace_spec(second, {**world.specs[second], 'reference': {'card_id': 'c_other'}})
    world.replace_spec(third, {**world.specs[third], 'reference': {'card_id': world.card_id, 'source_card_id': 'c_gone'}})
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    out = workshop.render(world.conn, world.lab, grid['id'])
    assert out['queued'] == 0
    reasons = {r['image_id']: r['reason'] for r in out['refused']}
    assert set(reasons) == set(world.image_ids)
    assert 'no longer casts' in reasons[second]

def test_a_sampler_and_scheduler_column_reaches_the_graph(world):
    from engine.core.services import workshop
    world.report(samplers=['dpmpp_2m'])
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    options = workshop.files(world.conn, 'rpg')
    assert {'euler', 'dpmpp_2m'} <= set(options['samplers']) and 'simple' in options['schedulers']
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'sampler': 'dpmpp_2m'})])
    workshop.render(world.conn, world.lab, grid['id'])
    workflow = world.lab.specs[0]['payload']['render_spec']['workflow']
    assert {n['inputs']['sampler_name'] for n in workflow.values() if 'sampler_name' in n.get('inputs', {})} == {'dpmpp_2m'}
    with pytest.raises(workshop.WorkshopError, match='not a sampler this renderer lists'):
        workshop.update(world.conn, grid['id'], column_defs=[column(change={'sampler': 'dpmpp_2m'}),
                                                              column('c3', change={'sampler': 'made_up'})])

def test_a_frames_time_comes_from_its_receipt(world):
    from engine.core.services import workshop
    assert workshop.timing({'receipt': {'provider_elapsed_seconds': 12.5}}) == {'execute_seconds': 12.5}
    measured = {'receipt': {'timing': {'render_seconds': 26.4, 'phases': {'execute': 33.0}},
                            'backend': {'rate': {'cost_per_hr': 0.69, 'gpu_type': 'Test GPU'}}}}
    assert workshop.timing(measured) == {'render_seconds': 26.4, 'gpu': 'Test GPU', 'cost': round(26.4 * 0.69 / 3600, 5)}
    assert workshop.timing({'receipt': {'timing': {'phases': {'execute': 33.0}}}}) == {'execute_seconds': 33.0}
    assert workshop.timing('not json') == {} and workshop.timing(None) == {}
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    lab_render = world.lab.specs[0]['target_id']
    world.conn.execute("UPDATE lab_renders SET state = 'done', file_path = 'renders/lab/x.png', execution = ? WHERE id = ?",
                       (json.dumps(measured), lab_render))
    world.conn.commit()
    cell = next(c for c in workshop.get(world.conn, grid['id'])['cells'] if c['lab_render_id'] == lab_render)
    assert cell['timing']['render_seconds'] == 26.4

class Renderer:
    name = 'comfy'

    def __init__(self, world=None, mid_render=None, fail=None):
        self.calls = []
        self.mid_render = mid_render
        self.fail = fail

    async def render(self, prompt, negative, recipe, seed):
        from engine.core.providers.base import RenderResult
        self.calls.append((prompt, negative, dict(recipe), seed))
        if self.mid_render:
            self.mid_render()
        if self.fail:
            raise self.fail
        return RenderResult(png(), 4, 4, f"comfy:{recipe['_render_spec']['recipe_id']}", seed)

def queued_cell(world, change=None):
    from engine.core.services import workshop
    from engine.core.services.jobs import claim_next
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change=change or {'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    job = claim_next(world.conn, 'lab')
    return grid, job, json.loads(job['payload'])

def run_lane(world, renderer, job, payload):
    from engine.core.services import engines
    from engine.core.services.jobs import JobPools

    async def go():
        pools = SimpleNamespace(renderer=renderer, engines=engines.EngineLimiter())
        await JobPools._lab_render(pools, world.conn, job, payload)

    asyncio.run(go())

def test_the_lab_lane_renders_a_cell_into_the_lab_tables_only(world):
    from engine.core.services import workshop
    grid, job, payload = queued_cell(world)
    renderer = Renderer()
    renders_before = world.conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0]
    run_lane(world, renderer, job, payload)
    frozen = payload['render_spec']
    prompt, negative, knobs, seed = renderer.calls[0]
    assert (prompt, negative, seed) == (frozen['prompt'], frozen['negative'], frozen['seed'])
    assert knobs['_render_spec']['workflow'] == frozen['workflow']
    row = dict(world.conn.execute('SELECT * FROM lab_renders WHERE id = ?', (job['target_id'],)).fetchone())
    assert row['state'] == 'done' and row['file_path'].startswith('renders/lab/') and row['error'] is None
    assert (world.root / row['file_path']).is_file()
    assert (row['width'], row['height']) == (4, 4) and row['provider'].startswith('comfy:grid-')
    execution = json.loads(row['execution'])
    assert execution['spec']['recipe_change'] == {'steps': 18} and execution['display_artifact']['role'] == 'display'
    assert world.conn.execute("SELECT state FROM jobs WHERE id = ?", (job['id'],)).fetchone()[0] == 'done'
    assert world.conn.execute('SELECT COUNT(*) FROM renders').fetchone()[0] == renders_before
    cell = next(c for c in workshop.get(world.conn, grid['id'])['cells'] if c['lab_render_id'] == job['target_id'])
    assert cell['state'] == 'done' and cell['file_path'] == row['file_path'] and not cell['obsolete']

def test_a_cancelled_job_cannot_publish_a_late_lab_frame(world):
    grid, job, payload = queued_cell(world)
    renderer = Renderer(mid_render=lambda: (world.conn.execute('DELETE FROM jobs WHERE id = ?', (job['id'],)),
                                            world.conn.commit()))
    run_lane(world, renderer, job, payload)
    row = world.conn.execute('SELECT state, file_path FROM lab_renders WHERE id = ?', (job['target_id'],)).fetchone()
    assert row['state'] == 'running' and row['file_path'] is None
    assert [p for p in (world.root / 'renders').rglob('*') if p.is_file()] == []

def test_a_failed_render_is_recorded_on_the_cell_and_can_be_pressed_again(world):
    from engine.core.services import workshop
    grid, job, payload = queued_cell(world)
    with pytest.raises(RuntimeError, match='renderer is down'):
        run_lane(world, Renderer(fail=RuntimeError('renderer is down')), job, payload)
    row = world.conn.execute('SELECT state, error FROM lab_renders WHERE id = ?', (job['target_id'],)).fetchone()
    assert row['state'] == 'error' and 'renderer is down' in row['error']
    world.conn.execute("UPDATE jobs SET state = 'error' WHERE id = ?", (job['id'],))
    world.conn.commit()
    again = workshop.render(world.conn, world.lab, grid['id'])
    assert again['queued'] == 1 and again['refused'] == []

def test_the_lab_lane_checks_the_age_gate_again_when_it_runs(world):
    from engine.core.services.jobs import JobRefused
    grid, job, payload = queued_cell(world)
    world.conn.execute('UPDATE cards SET age = NULL WHERE id = ?', (world.card_id,))
    world.conn.commit()
    renderer = Renderer()
    with pytest.raises(JobRefused, match='Held'):
        run_lane(world, renderer, job, payload)
    assert renderer.calls == []
    row = world.conn.execute('SELECT state, error FROM lab_renders WHERE id = ?', (job['target_id'],)).fetchone()
    assert row['state'] == 'error' and row['error'].startswith('Held')

def queued_prompt_cell(world, typed='A ranger, 30 years old, at a stone gate at dawn.'):
    from engine.core.services import workshop
    from engine.core.services.jobs import claim_next
    grid = workshop.create_prompt_grid(world.conn, 'rpg', typed)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    workshop.render(world.conn, world.lab, grid['id'])
    job = claim_next(world.conn, 'lab')
    return grid, job, json.loads(job['payload'])

def test_a_typed_prompt_row_renders_through_the_lab_lane(world):
    grid, job, payload = queued_prompt_cell(world)
    renderer = Renderer()
    run_lane(world, renderer, job, payload)
    assert len(renderer.calls) == 1
    row = world.conn.execute('SELECT state, error FROM lab_renders WHERE id = ?', (job['target_id'],)).fetchone()
    assert row['state'] == 'done' and row['error'] is None

def test_a_typed_prompt_row_is_held_when_it_states_an_age_under_the_floor(world):
    from engine.core.services.jobs import JobRefused
    grid, job, payload = queued_prompt_cell(world)
    world.conn.execute("UPDATE workshop_prompts SET prompt = 'A ranger, 17 years old, at a stone gate.' WHERE grid_id = ?", (grid['id'],))
    world.conn.commit()
    renderer = Renderer()
    with pytest.raises(JobRefused, match='Held'):
        run_lane(world, renderer, job, payload)
    assert renderer.calls == []

def test_a_tampered_request_is_refused_before_any_provider_work(world):
    grid, job, payload = queued_cell(world)
    payload['render_spec']['seed'] += 1
    renderer = Renderer()
    with pytest.raises(ValueError, match='digest mismatch'):
        run_lane(world, renderer, job, payload)
    assert renderer.calls == []

def minted(world, change=None, label='Warm cabin'):
    from engine.core.services import workshop
    world.report()
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change=change or {'loras': {'set': [[ADDED, 0.6]]}})])
    return workshop.mint_column(world.conn, grid['id'], 'c2', label)

def declared_base(world):
    spec = world.specs[world.image_ids[0]]
    return spec['render_recipe'].get('declared_recipe_id') or spec['recipe_id']

def test_a_minted_recipe_is_one_change_over_the_sets_base(world):
    from engine.core.services import minted_recipes
    recipe = minted(world)
    assert minted_recipes.is_minted(recipe['id'])
    assert recipe['genre'] == 'rpg' and recipe['base_recipe_id'] == declared_base(world)
    assert recipe['change'] == {'loras': {'set': [[ADDED, 0.6]]}}
    assert recipe['source']['column_key'] == 'c2' and recipe['archived'] is False

def test_an_empty_column_mints_nothing(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column()])
    with pytest.raises(workshop.WorkshopError, match='changes nothing'):
        workshop.mint_column(world.conn, grid['id'], 'c2', 'Copy')

def test_a_minted_recipe_needs_a_name_and_a_column(world):
    from engine.core.services import workshop
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    with pytest.raises(workshop.WorkshopError, match='needs a name'):
        workshop.mint_column(world.conn, grid['id'], 'c2', '   ')
    with pytest.raises(workshop.WorkshopError, match='No such column'):
        workshop.mint_column(world.conn, grid['id'], 'c9', 'Name')

def test_a_minted_recipe_is_offered_by_its_own_theme_only(world):
    from engine.core import recipe_bank
    from engine.core.services import minted_recipes, render_default
    recipe = minted(world)
    assert minted_recipes.offered_ids(world.conn, 'rpg') == [recipe['id']]
    assert minted_recipes.offered_ids(world.conn, 'zzother') == []
    assert minted_recipes.owned_by(world.conn, 'rpg', recipe['id']) and not minted_recipes.owned_by(world.conn, 'zzother', recipe['id'])
    assert recipe['id'] in render_default.choices('rpg', world.conn)
    assert recipe['id'] not in render_default.choices('zzother', world.conn)
    assert recipe_bank.validate_for_pack('rpg', recipe['id'], world.conn) == recipe['id']
    with pytest.raises(recipe_bank.RecipeBankError):
        recipe_bank.validate_for_pack('zzother', recipe['id'], world.conn)
    with pytest.raises(recipe_bank.RecipeBankError):
        recipe_bank.validate_for_pack('rpg', recipe['id'])
    assert [row['id'] for row in minted_recipes.picker_items(world.conn)] == [recipe['id']]

def test_a_new_column_can_start_from_each_official_recipe(world):
    from engine.core import genres, recipe_bank
    from engine.core.services import workshop
    found = workshop.official(world.conn, 'rpg')
    assert [r['id'] for r in found] == [str(r) for r in genres.pack('rpg')['recipes']]
    for entry in found:
        recipe = recipe_bank.get_recipe(entry['id'])
        stack = entry['stack']
        assert entry['label'] == entry['id'] and entry['minted'] is False
        assert stack['base_recipe_id'] == entry['id']
        assert stack['loras'] == [[str(n), float(w)] for n, w in recipe.get('loras') or []]
        assert (stack['steps'], stack['cfg']) == (recipe['steps'], recipe['cfg'])
    with pytest.raises(workshop.WorkshopError, match='Unknown setting'):
        workshop.official(world.conn, 'nowhere')

def test_every_minted_recipe_of_the_setting_is_offered_too(world):
    from engine.core import recipe_bank
    from engine.core.services import minted_recipes, workshop
    older = minted(world, {'steps': 20}, label='Twenty steps')
    newer = minted(world, {'loras': {'set': [[ADDED, 0.6]]}}, label='Warm cabin')
    found = workshop.official(world.conn, 'rpg')
    made = [r for r in found if r['minted']]
    assert [r['id'] for r in made] == [newer['id'], older['id']]
    assert [r['label'] for r in made] == ['Warm cabin', 'Twenty steps']
    assert found.index(made[0]) == len(found) - 2, 'shipped recipes first, then the minted ones'
    base = recipe_bank.get_recipe(newer['base_recipe_id'])
    assert made[0]['stack']['loras'] == [*[[str(n), float(w)] for n, w in base.get('loras') or []], [ADDED, 0.6]]
    assert made[1]['stack']['steps'] == 20
    minted_recipes.archive(world.conn, older['id'])
    assert [r['id'] for r in workshop.official(world.conn, 'rpg') if r['minted']] == [newer['id']]

def test_an_archived_recipe_leaves_the_pickers_and_keeps_its_record(world):
    from engine.core import recipe_bank
    from engine.core.services import minted_recipes, render_default
    recipe = minted(world)
    render_default.set_choice(world.conn, 'rpg', recipe['id'])
    assert render_default.chosen(world.conn, 'rpg') == recipe['id']
    assert minted_recipes.archive(world.conn, recipe['id'])['archived'] is True
    assert render_default.chosen(world.conn, 'rpg') == ''
    assert recipe['id'] not in render_default.choices('rpg', world.conn)
    assert minted_recipes.listing(world.conn, 'rpg') == []
    assert [r['id'] for r in minted_recipes.listing(world.conn, 'rpg', archived=True)] == [recipe['id']]
    assert minted_recipes.get(world.conn, recipe['id'])['label'] == 'Warm cabin'
    with pytest.raises(recipe_bank.RecipeBankError):
        recipe_bank.validate_for_pack('rpg', recipe['id'], world.conn)
    with pytest.raises(minted_recipes.MintRefused):
        minted_recipes.archive(world.conn, 'mint-nothing-000000')

def test_a_minted_recipe_never_names_another_and_chains_flatten(world):
    from engine.core.services import minted_recipes
    first = minted(world)
    base, change = minted_recipes.flatten(world.conn, 'rpg', first['id'], {'steps': 20})
    assert base == first['base_recipe_id'] and change == {'steps': 20, 'loras': {'set': [[ADDED, 0.6]]}}
    with pytest.raises(minted_recipes.MintRefused, match='another setting'):
        minted_recipes.flatten(world.conn, 'zzother', first['id'], {})
    with pytest.raises(sqlite3.IntegrityError):
        world.conn.execute("INSERT INTO minted_recipes (id, genre, label, base_recipe_id, created_at) "
                           "VALUES ('mint-x-1', 'rpg', 'x', ?, ?)", (first['id'], STAMP))

def test_an_edited_column_leaves_its_minted_link_and_a_minted_one_is_never_minted_twice(world):
    from engine.core.services import workshop
    recipe = minted(world)
    grid_id = recipe['source']['grid_id']
    with pytest.raises(workshop.WorkshopError, match='already minted'):
        workshop.mint_column(world.conn, grid_id, 'c2', 'Again')
    assert workshop.get(world.conn, grid_id)['columns'][0]['minted']['id'] == recipe['id']
    edited = workshop.update(world.conn, grid_id, column_defs=[column(change={'steps': 30})])
    assert edited['columns'][0].get('minted_id') is None

def test_a_grid_whose_frames_sit_on_two_styles_has_no_base_to_mint_over(world):
    from engine.core.services import workshop
    first = world.image_ids[0]
    other = {**world.specs[first], 'recipe_id': 'another-style',
             'render_recipe': {**world.specs[first]['render_recipe'], 'declared_recipe_id': 'another-style'}}
    world.replace_spec(first, other)
    world.report()
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    with pytest.raises(workshop.WorkshopError, match='more than one recipe'):
        workshop.mint_column(world.conn, grid['id'], 'c2', 'Name')

def test_the_routes_drive_a_grid_from_set_to_mint(world, monkeypatch):
    from engine.core import config
    from engine.core.services import workshop_files
    client = world.client
    assert ok(client.get('/api/workshop/files', params={'genre': 'rpg'}))['reported'] is False
    monkeypatch.setattr(config, 'comfy_endpoint', lambda: ('https://renderer.invalid', ''))
    monkeypatch.setattr(workshop_files, '_get_json', renderer_answers)
    assert workshop_files.refresh(world.conn) is True
    assert ok(client.get('/api/workshop/files', params={'genre': 'rpg'}))['reported'] is True
    assert ok(client.get('/api/workshop/grids', params={'genre': 'rpg'})) == {'grids': []}
    sets = ok(client.get('/api/workshop/sets', params={'genre': 'rpg'}))['sets']
    assert [s['id'] for s in sets] == [world.scene_id] and len(sets[0]['strip']) == 3
    assert ok(client.get('/api/workshop/sets', params={'genre': 'rpg', 'q': 'nothing like it'}))['sets'] == []
    assert client.get('/api/workshop/sets', params={'genre': 'nowhere'}).status_code == 422
    made = ok(client.post('/api/workshop/grids', json={'genre': 'rpg', 'scene_id': world.scene_id}), 201)
    grid_id = made['id']
    assert client.get('/api/workshop/grids/wsg_none').status_code == 404
    official = client.get('/api/workshop/official', params={'genre': 'rpg'})
    assert official.status_code == 200 and official.json()['recipes']
    assert client.get('/api/workshop/official', params={'genre': 'nowhere'}).status_code == 422
    assert client.post('/api/workshop/grids', json={'genre': 'rpg', 'scene_id': 'scn_none'}).status_code == 404
    assert client.post('/api/workshop/grids', json={'genre': 'rpg', 'scene_id': world.scene_id, 'extra': 1}).status_code == 422
    patched = ok(client.patch(f'/api/workshop/grids/{grid_id}', json={
        'title': 'Steps', 'column_defs': [{'key': 'c2', 'label': 'Eighteen', 'change': {'steps': 18}}]}))
    assert patched['title'] == 'Steps' and patched['columns'][0]['change'] == {'steps': 18}
    assert client.patch(f'/api/workshop/grids/{grid_id}', json={'column_defs': [{'key': 'bad', 'change': {}}]}).status_code == 422
    cell = ok(client.put(f'/api/workshop/grids/{grid_id}/cells',
                         json={'image_id': world.image_ids[0], 'column_key': 'site', 'starred': True}))
    assert cell['starred'] is True and cell['state'] == 'site'
    minted_out = ok(client.post(f'/api/workshop/grids/{grid_id}/columns/c2/mint', json={'label': 'Eighteen steps'}), 201)
    assert minted_out['grid']['columns'][0]['minted']['id'] == minted_out['recipe']['id']
    listed = ok(client.get('/api/workshop/recipes', params={'genre': 'rpg'}))['recipes']
    assert [r['id'] for r in listed] == [minted_out['recipe']['id']]
    hidden = ok(client.put('/api/workshop/files/hidden', json={'genre': 'rpg', 'file': 'LoraLoaderModelOnly.safetensors', 'hidden': True}))
    assert hidden['loras'] == [{'file': 'LoraLoaderModelOnly.safetensors', 'hidden': True}]
    assert ok(client.post(f"/api/workshop/recipes/{minted_out['recipe']['id']}/archive"))['archived'] is True
    assert client.post('/api/workshop/recipes/mint-none-000000/archive').status_code == 404
    assert ok(client.get('/api/workshop/recipes', params={'genre': 'rpg'}))['recipes'] == []
    assert ok(client.post(f'/api/workshop/grids/{grid_id}/archive')) == {'archived': True}
    assert ok(client.get('/api/workshop/grids', params={'genre': 'rpg'})) == {'grids': []}
    refused = client.post(f'/api/workshop/grids/{grid_id}/render')
    assert refused.status_code == 422 and 'archived' in refused.text

def test_the_render_route_queues_through_the_pools_and_names_what_it_refused(world):
    pools = FakePools()
    world.client.app.state.pools = pools
    made = ok(world.client.post('/api/workshop/grids', json={'genre': 'rpg', 'scene_id': world.scene_id}), 201)
    empty = world.client.post(f"/api/workshop/grids/{made['id']}/render")
    assert empty.status_code == 422 and 'Add a column' in empty.text
    ok(world.client.patch(f"/api/workshop/grids/{made['id']}", json={
        'column_defs': [{'key': 'c2', 'label': '', 'change': {'steps': 18}}]}))
    out = ok(world.client.post(f"/api/workshop/grids/{made['id']}/render"), 202)
    assert out['queued'] == 3 and out['refused'] == [] and len(pools.specs) == 3
    assert {c['state'] for c in out['grid']['cells'] if c['column_key'] == 'c2'} == {'queued'}

def test_local_workshop_actions_pass_the_offline_host_boundary_and_rendering_does_not():
    from server.app import create_app
    app = create_app()
    host = app.state.studio
    host.module.install()
    with TestClient(app) as client:
        base = '/api/studio'
        setting = ok(client.post(base + '/scenes', json={'category': 'rpg', 'title': 'Offline set'}), 201)
        image = ok(client.post(f"{base}/scenes/{setting['id']}/images", json={'beat': 'A stone arch.', 'and_write': False}), 201)
        with sqlite3.connect(host.module.catalog) as direct:
            direct.execute(
                "INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, width, height, "
                "file_path, created_at) VALUES ('r_off', 'image', ?, 1, 'p', 'synthetic', 1, 4, 4, 'renders/r_off.png', ?)",
                (image['id'], STAMP))
        grid = ok(client.post(base + '/workshop/grids', json={'genre': 'rpg', 'scene_id': setting['id']}), 201)
        ok(client.patch(f"{base}/workshop/grids/{grid['id']}", json={
            'column_defs': [{'key': 'c2', 'label': '', 'change': {'steps': 18}}]}))
        assert client.post(f"{base}/workshop/grids/{grid['id']}/columns/c2/mint", json={'label': 'Name'}).status_code == 422
        assert client.post(f"{base}/workshop/recipes/mint-none-000000/archive").status_code == 404
        assert client.post(f"{base}/workshop/grids/{grid['id']}/render").status_code == 409
        assert ok(client.get(f"{base}/workshop/files", params={'genre': 'rpg'}))['reported'] is False
        assert ok(client.post(f"{base}/workshop/grids/{grid['id']}/archive")) == {'archived': True}

def test_a_minted_recipe_renders_its_base_arm_with_the_change_and_stays_in_its_theme(tmp_path):
    import json
    import engine
    from pathlib import Path
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import db, genres
    genres.load()
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    from engine.farm import execution, website as resolver
    from engine.rendering.recipes import get_recipe
    conn = db.connect()
    stamp = db.now_iso()
    conn.execute("INSERT INTO minted_recipes (id, genre, label, base_recipe_id, change, created_at) VALUES ('mint-rpg-test', 'rpg', 'Twenty steps', 'rpgv7.3', ?, ?)", (json.dumps({'steps': 20}), stamp))
    conn.execute("INSERT INTO minted_recipes (id, genre, label, base_recipe_id, change, created_at) VALUES ('mint-other-test', 'elsewhere', 'Other', 'rpgv7.3', '{}', ?)", (stamp,))
    conn.execute("INSERT INTO cards (id, category, name, age, prompt, recipe_id, created_at, updated_at) VALUES ('card_m', 'rpg', 'Ana Vell', 30, 'Ana Vell, an adult woman of Human descent.', 'mint-rpg-test', ?, ?)", (stamp, stamp))
    conn.commit()
    resolved = resolver._resolve_job(conn, {'id': 'job_m', 'kind': 'portrait_render', 'target_id': 'card_m', 'payload': '{}'})
    assert resolved['recipe_id'] == 'mint-rpg-test'
    assert resolved['recipe']['minted_base_recipe_id'] == 'rpgv7.3'
    arm = resolved['recipe']['arm_recipe_id']
    assert resolved['recipe_definition']['steps'] == 20
    assert {k: v for k, v in resolved['recipe_definition'].items() if k != 'steps'} == {k: v for k, v in get_recipe(None, arm).items() if k != 'steps'}
    conn.execute("UPDATE cards SET recipe_id = 'mint-other-test' WHERE id = 'card_m'")
    conn.commit()
    assert resolver._resolve_job(conn, {'id': 'job_o', 'kind': 'portrait_render', 'target_id': 'card_m', 'payload': '{}'}) is None
    conn.close()

class _Late:
    def __init__(self, name):
        self.name = name

    def __getattr__(self, attribute):
        import importlib
        return getattr(importlib.import_module(f'engine.core.services.{self.name}'), attribute)

workshop = _Late('workshop')
minted_recipes = _Late('minted_recipes')

def _history(world, gid='rpg'):
    from engine.core.services import column_history
    return column_history.listing(world.conn, gid)

def test_a_saved_column_is_remembered_and_reaches_no_picker(world):
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c1', 'Tuned', {'steps': 20})])
    found = _history(world)
    assert [(h['label'], h['change']) for h in found] == [('Tuned', {'steps': 20})]
    assert found[0]['base_recipe_id']
    assert minted_recipes.offered(world.conn, 'rpg') == []

def test_an_empty_column_is_not_remembered_and_the_same_settings_are_one_row(world):
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c1', 'Empty')])
    assert _history(world) == []
    workshop.update(world.conn, grid['id'], column_defs=[column('c1', 'First', {'steps': 20}), column('c2', 'Second', {'steps': 20.0})])
    assert [h['label'] for h in _history(world)] == ['Second']

def test_a_remembered_column_outlives_its_set_and_holds_no_words_of_it(world):
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c1', 'Tuned', {'cfg': 1.5})])
    world.conn.execute('PRAGMA foreign_keys = ON')
    world.conn.execute('DELETE FROM scenes WHERE id = ?', (world.scene_id,))
    world.conn.commit()
    assert world.conn.execute('SELECT COUNT(*) FROM workshop_grids').fetchone()[0] == 0
    entry = _history(world)[0]
    assert entry['change'] == {'cfg': 1.5}
    assert 'Blue Hour' not in json.dumps(entry) and 'A frame of the set' not in json.dumps(entry)

def test_history_belongs_to_its_setting_and_can_be_searched_and_forgotten(world):
    from engine.core.services import column_history
    column_history.remember(world.conn, 'rpg', {'steps': 9}, label='Soft')
    column_history.remember(world.conn, 'rpg', {'model': 'other.safetensors'}, label='Hard')
    world.conn.commit()
    assert column_history.listing(world.conn, 'zzother') == []
    assert [h['label'] for h in column_history.listing(world.conn, 'rpg', 'other.safe')] == ['Hard']
    assert [h['label'] for h in column_history.listing(world.conn, 'rpg', 'soft')] == ['Soft']
    assert column_history.listing(world.conn, 'rpg', '%') == []
    target = column_history.listing(world.conn, 'rpg', 'soft')[0]['id']
    assert column_history.forget(world.conn, target) is True
    assert column_history.forget(world.conn, target) is False

def test_history_reaches_the_routes(world):
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    workshop.update(world.conn, grid['id'], column_defs=[column('c1', 'Tuned', {'steps': 20})])
    listed = ok(world.client.get('/api/workshop/history', params={'genre': 'rpg'}))['history']
    assert [h['label'] for h in listed] == ['Tuned']
    assert ok(world.client.delete(f"/api/workshop/history/{listed[0]['id']}")) == {'forgotten': True}
    assert world.client.delete(f"/api/workshop/history/{listed[0]['id']}").status_code == 404

def test_a_reloaded_column_goes_through_the_same_file_check(world):
    grid = workshop.create(world.conn, 'rpg', world.scene_id)
    with pytest.raises(workshop.WorkshopError):
        workshop.update(world.conn, grid['id'], column_defs=[column('c1', '', {'model': 'not_on_the_drive.safetensors'})])
    assert _history(world) == []

def _store_frame(world, subject, row_id, kind, seed=500):
    conn = world.conn
    frozen = json.loads(world.pools.enqueue(conn, 'render', kind, 'Synthetic', subject, row_id, {'seed': seed})['payload'])['render_spec']
    conn.execute('DELETE FROM jobs')
    conn.execute("INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, recipe, "
                 "seed, width, height, file_path, created_at) VALUES (?, ?, ?, 1, ?, 'comfy', ?, ?, ?, ?, ?, ?)",
                 (f'r_{row_id}', subject, row_id, frozen['stored_prompt'],
                  json.dumps({**frozen['render_recipe'], 'execution': {'spec': frozen}}),
                  frozen['seed'], frozen['width'], frozen['height'], f'renders/r_{row_id}.png', STAMP))
    conn.commit()

def _written_card(world, name, age):
    from engine.core.services import prompt_rules
    made = ok(world.client.post('/api/cards', json={'category': 'rpg', 'name': name, 'age': age}), 201)
    conn = world.conn
    conn.execute('UPDATE cards SET prompt = ? WHERE id = ?', (f'A portrait of {name}.', made['id']))
    card = dict(conn.execute('SELECT * FROM cards WHERE id = ?', (made['id'],)).fetchone())
    conn.execute('UPDATE cards SET prompt_hash = ?, prompt_fields_hash = ? WHERE id = ?',
                 (prompt_rules.card_hash(card), prompt_rules.card_fields_hash(card), made['id']))
    conn.commit()
    return made['id']

@pytest.fixture
def people(world):
    from engine.core.services import prompt_rules
    conn = world.conn
    world.first = _written_card(world, 'First Person', 30)
    world.second = _written_card(world, 'Second Person', 31)
    world.third = _written_card(world, 'Third Person', 33)
    _store_frame(world, 'card', world.first, 'portrait_render')
    _store_frame(world, 'card', world.second, 'portrait_render')
    made = ok(world.client.post(f'/api/cards/{world.first}/outfits', json={'name': 'Look', 'brief': 'a kit'}), 201)
    world.outfit = made['id']
    conn.execute('UPDATE outfits SET prompt = ? WHERE id = ?', ('A wardrobe plate.', world.outfit))
    outfit = dict(conn.execute('SELECT * FROM outfits WHERE id = ?', (world.outfit,)).fetchone())
    card = dict(conn.execute('SELECT * FROM cards WHERE id = ?', (world.first,)).fetchone())
    conn.execute('UPDATE outfits SET prompt_hash = ? WHERE id = ?', (prompt_rules.outfit_hash(outfit, card), world.outfit))
    conn.commit()
    _store_frame(world, 'outfit', world.outfit, 'outfit_render')
    return world

def test_only_a_card_with_a_frame_that_can_render_again_is_offered(people):
    assert {s['id'] for s in workshop.subjects(people.conn, 'rpg', 'card')} == {people.first, people.second}
    assert [s['id'] for s in workshop.subjects(people.conn, 'rpg', 'outfit')] == [people.outfit]
    assert workshop.subjects(people.conn, 'zzother', 'card') == []
    people.conn.execute("UPDATE cards SET prompt = 'Rewritten.' WHERE id = ?", (people.second,))
    assert {s['id'] for s in workshop.subjects(people.conn, 'rpg', 'card')} == {people.first}
    with pytest.raises(workshop.WorkshopError, match='Unknown grid kind'):
        workshop.subjects(people.conn, 'rpg', 'image')

def test_a_card_grid_holds_named_rows_and_refuses_what_is_not_offered(people):
    grid = workshop.create_from(people.conn, 'rpg', 'card', [people.second, people.first], 'Two')
    assert grid['kind'] == 'card' and grid['scene_id'] is None
    assert [r['image_id'] for r in grid['rows']] == [people.second, people.first]
    assert [r['label'] for r in grid['rows']] == ['Second Person', 'First Person']
    assert grid['base']
    for bad, why in (([people.third], 'not available'), ([people.first, people.first], 'twice'), ([], 'at least one')):
        with pytest.raises(workshop.WorkshopError, match=why):
            workshop.create_from(people.conn, 'rpg', 'card', bad)
    with pytest.raises(workshop.WorkshopError, match='not available'):
        workshop.create_from(people.conn, 'zzother', 'card', [people.first])

def test_a_dropped_row_comes_back_from_the_pool(people):
    grid = workshop.create_from(people.conn, 'rpg', 'card', [people.first, people.second])
    grid = workshop.update(people.conn, grid['id'], row_ids=[people.second])
    assert [r['image_id'] for r in grid['rows']] == [people.second]
    assert [r['image_id'] for r in grid['removed_rows']] == [people.first]
    with pytest.raises(workshop.WorkshopError):
        workshop.update(people.conn, grid['id'], row_ids=[people.third])

def test_a_grid_of_cards_is_made_through_the_routes(people):
    listed = ok(people.client.get('/api/workshop/subjects', params={'genre': 'rpg', 'kind': 'card'}))['subjects']
    assert {s['id'] for s in listed} == {people.first, people.second}
    made = ok(people.client.post('/api/workshop/grids', json={'genre': 'rpg', 'kind': 'card', 'row_ids': [people.first], 'title': 'One'}), 201)
    assert made['kind'] == 'card' and [r['label'] for r in made['rows']] == ['First Person']
    assert ok(people.client.get('/api/workshop/grids', params={'genre': 'rpg'}))['grids'][0]['kind'] == 'card'

def test_the_age_gate_refuses_a_row_at_render(people):
    people.report()
    grid = workshop.create_from(people.conn, 'rpg', 'outfit', [people.outfit])
    workshop.update(people.conn, grid['id'], column_defs=[column('c2', '', {'steps': 17})])
    people.conn.execute('PRAGMA ignore_check_constraints = ON')
    people.conn.execute('UPDATE cards SET age = NULL WHERE id = ?', (people.first,))
    people.conn.commit()
    out = workshop.render(people.conn, people.lab, grid['id'])
    assert out['queued'] == 0 and [r['image_id'] for r in out['refused']] == [people.outfit]
    assert workshop.subjects(people.conn, 'rpg', 'outfit') == []

def test_an_archived_or_deleted_row_leaves_the_grid(people):
    grid = workshop.create_from(people.conn, 'rpg', 'card', [people.first, people.second])
    workshop.mark(people.conn, grid['id'], people.second, workshop.SITE, starred=True)
    people.conn.execute('UPDATE cards SET archived = 1 WHERE id = ?', (people.first,))
    assert [r['image_id'] for r in workshop.get(people.conn, grid['id'])['rows']] == [people.second]
    people.conn.execute('DELETE FROM cards WHERE id = ?', (people.second,))
    assert people.conn.execute('SELECT COUNT(*) FROM workshop_cells WHERE grid_id = ?', (grid['id'],)).fetchone()[0] == 0

def test_a_cell_cannot_cross_the_setting_wall(people):
    import sqlite3
    grid = workshop.create_from(people.conn, 'rpg', 'card', [people.first])
    other = ok(people.client.post('/api/cards', json={'category': 'zzother', 'name': 'Other', 'age': 30}), 201)['id']
    for row_id in (other, people.image_ids[0], 'nobody'):
        with pytest.raises(sqlite3.IntegrityError, match='workshop wall'):
            people.conn.execute('INSERT INTO workshop_cells (id, grid_id, image_id, column_key, created_at) VALUES (?, ?, ?, ?, ?)',
                                ('x', grid['id'], row_id, 'site', STAMP))

def test_a_set_grid_needs_its_set_and_a_card_grid_has_none(people):
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError):
        people.conn.execute("INSERT INTO workshop_grids (id, genre, kind, created_at, updated_at) VALUES ('g1', 'rpg', 'set', ?, ?)", (STAMP, STAMP))
    with pytest.raises(sqlite3.IntegrityError):
        people.conn.execute("INSERT INTO workshop_grids (id, genre, kind, scene_id, created_at, updated_at) VALUES ('g2', 'rpg', 'card', ?, ?, ?)",
                            (people.scene_id, STAMP, STAMP))

def test_an_older_library_keeps_every_grid_row_for_row(tmp_path):
    import sqlite3
    from server import studio_schema as schema
    path = tmp_path / 'catalog.db'
    with sqlite3.connect(path) as db:
        db.executescript(schema.SCHEMA.read_text(encoding='utf-8'))
        for number in range(2, 8):
            for statement in schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute('PRAGMA user_version = 7')
        db.execute("INSERT INTO scenes (id, category, title, created_at, updated_at) VALUES ('s', 'rpg', 'S', ?, ?)", (STAMP, STAMP))
        db.execute("INSERT INTO images (id, scene_id, position, prompt, negative_prompt, created_at, updated_at) VALUES ('i', 's', 0, 'p', '', ?, ?)", (STAMP, STAMP))
        db.execute("INSERT INTO workshop_grids (id, genre, scene_id, title, row_ids, column_defs, created_at, updated_at) "
                   "VALUES ('g', 'rpg', 's', 'T', '[\"i\"]', '[{\"key\":\"c2\"}]', ?, ?)", (STAMP, STAMP))
        db.execute("INSERT INTO workshop_cells (id, grid_id, image_id, column_key, starred, created_at) VALUES ('w', 'g', 'i', 'site', 1, ?)", (STAMP,))
    db.close()
    schema.install(path)
    assert len(list(tmp_path.glob('catalog.db.v7-backup-*.sqlite3'))) == 1
    schema.verify(path)
    db = sqlite3.connect(path)
    db.execute('PRAGMA foreign_keys = ON')
    assert db.execute('SELECT kind, scene_id, title, row_ids, column_defs, pool_ids FROM workshop_grids').fetchall() \
        == [('set', 's', 'T', '["i"]', '[{"key":"c2"}]', '[]')]
    assert db.execute('SELECT image_id, column_key, starred FROM workshop_cells').fetchall() == [('i', 'site', 1)]
    assert db.execute("SELECT head_off FROM images").fetchall() == [(0,)]
    assert db.execute('SELECT COUNT(*) FROM workshop_column_history').fetchone()[0] == 0
    db.execute("DELETE FROM images WHERE id = 'i'")
    assert db.execute('SELECT COUNT(*) FROM workshop_cells').fetchone()[0] == 0
    db.execute("DELETE FROM scenes WHERE id = 's'")
    assert db.execute('SELECT COUNT(*) FROM workshop_grids').fetchone()[0] == 0
    db.close()

def _card_or_outfit_job(people, kind):
    from engine.core.services.jobs import claim_next
    row_id = people.first if kind == 'card' else people.outfit
    grid = workshop.create_from(people.conn, 'rpg', kind, [row_id])
    workshop.update(people.conn, grid['id'], column_defs=[column(change={'steps': 18})])
    assert workshop.render(people.conn, people.lab, grid['id'])['queued'] == 1
    job = claim_next(people.conn, 'lab')
    return job, json.loads(job['payload'])

@pytest.mark.parametrize('kind', ['card', 'outfit'])
def test_a_card_or_outfit_column_renders_from_its_own_source(people, kind):
    job, payload = _card_or_outfit_job(people, kind)
    renderer = Renderer()
    run_lane(people, renderer, job, payload)
    assert len(renderer.calls) == 1
    state, error = people.conn.execute('SELECT state, error FROM lab_renders WHERE id = ?', (job['target_id'],)).fetchone()
    assert (state, error) == ('done', None)

@pytest.mark.parametrize('kind', ['card', 'outfit'])
def test_a_card_or_outfit_column_is_held_when_its_source_is_gone(people, kind):
    from engine.core.services.jobs import JobRefused
    job, payload = _card_or_outfit_job(people, kind)
    table, row_id = ('cards', people.first) if kind == 'card' else ('outfits', people.outfit)
    people.conn.execute(f'UPDATE {table} SET archived = 1 WHERE id = ?', (row_id,))
    people.conn.commit()
    renderer = Renderer()
    with pytest.raises(JobRefused, match=f'This {kind} is gone'):
        run_lane(people, renderer, job, payload)
    assert renderer.calls == []

def test_a_card_column_still_passes_the_card_gate(people):
    from engine.core.services.jobs import JobRefused
    job, payload = _card_or_outfit_job(people, 'card')
    people.conn.execute('UPDATE cards SET age = NULL WHERE id = ?', (people.first,))
    people.conn.commit()
    renderer = Renderer()
    with pytest.raises(JobRefused, match='Held'):
        run_lane(people, renderer, job, payload)
    assert renderer.calls == []
