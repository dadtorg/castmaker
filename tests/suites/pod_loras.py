from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ALIEN = 'zz_other_only.safetensors'
OWN = 'my_own_style.safetensors'
SHA = 'a' * 64
LINK = 'https://civitai.com/models/11/my-style?modelVersionId=22'

def _clone_theme(themes_root: Path) -> None:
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

def _civitai(model=None, version=None, listed=None):
    model = {'type': 'LORA', 'poi': False, 'name': 'My Style', **(model or {})}
    version = {'modelId': 11, 'baseModel': 'Krea 2', 'files': [
        {'id': 33, 'name': OWN, 'primary': True, 'sizeKB': 1024.0, 'hashes': {'SHA256': SHA.upper()}}],
        **(version or {})}

    def fetch(url: str) -> dict:
        if url.endswith('/models?ids=11'):
            return {'items': [model]} if listed is None else listed
        assert '?' not in url
        return version if '/model-versions/' in url else model
    return fetch

@pytest.fixture
def conn(tmp_path, monkeypatch):
    import engine
    global app_settings, genres, pod_loras, tasks, workshop
    themes = tmp_path / 'themes'
    themes.mkdir()
    _clone_theme(themes)
    studio = tmp_path / 'data' / 'studio'
    engine.configure(data_dir=studio, packages_dir=ROOT / 'packages', additional_packages_dirs=(themes,))
    from engine.core import db, genres
    from engine.core.services import app_settings, lora_installs as tasks, pod_loras, workshop
    from server.studio_schema import install
    genres.load()
    assert not genres.quarantined(), genres.quarantined()
    install(studio / 'catalog.db')
    tasks._LIVE.clear()
    monkeypatch.setattr(workshop, '_install_record', lambda: None)
    monkeypatch.setattr(pod_loras, '_fetch', _civitai())
    monkeypatch.setattr(pod_loras, '_plan', lambda manifest: {'hourly': 0.2, 'cap': 2.0})
    connection = db.connect()
    yield connection
    connection.close()

def _report(conn, *names):
    app_settings.set_json(conn, workshop.INVENTORY_SETTING,
                          {'loras': list(names), 'models': [], 'pod': 'p1', 'reported_at': '2026-11-01T00:00:00Z', 'source': 'renderer'})

def test_a_theme_file_is_official_and_a_stray_file_is_yours(conn):
    _report(conn, ALIEN, OWN)
    rows = {r['file']: r for r in pod_loras.listing(conn)['loras']}
    assert rows[ALIEN]['source'] == 'official' and rows[ALIEN]['used_by'] == ['zzother']
    assert rows[OWN]['source'] == 'yours' and rows[OWN]['used_by'] == []

def test_the_wall_stays_for_official_files_and_yours_show_everywhere(conn):
    _report(conn, ALIEN, OWN)
    offered = {r['file'] for r in workshop.files(conn, 'rpg')['loras']}
    assert OWN in offered and ALIEN not in offered
    for gid in genres.ids():
        assert OWN in {r['file'] for r in workshop.files(conn, gid)['loras']}

def test_an_official_file_cannot_be_removed(conn):
    _report(conn, ALIEN)
    with pytest.raises(pod_loras.PodLoraError, match='official'):
        pod_loras.remove(conn, ALIEN)

def test_removing_yours_takes_it_off_every_list_and_the_column_check(conn):
    _report(conn, OWN)
    listing = pod_loras.remove(conn, OWN)
    assert OWN not in {r['file'] for r in listing['loras']}
    for gid in genres.ids():
        assert OWN not in {r['file'] for r in workshop.files(conn, gid)['loras']}
    with pytest.raises(workshop.WorkshopError):
        workshop.check_files(conn, 'rpg', {'loras': {'set': [[OWN, 0.5]]}}, set())

@pytest.mark.parametrize('listed', [{'items': []}, {}, {'items': None}])
def test_a_model_the_public_list_leaves_out_is_refused(conn, monkeypatch, listed):
    monkeypatch.setattr(pod_loras, '_fetch', _civitai(listed=listed))
    with pytest.raises(pod_loras.PodLoraError, match='does not list this LoRA publicly'):
        pod_loras.describe(LINK)

@pytest.mark.parametrize('link', ['', 'not a link', 'http://civitai.com/models/1',
                                  'https://civitai.com.evil.example/models/1', 'https://civitai.com/articles/5'])
def test_only_a_civitai_model_link_is_read(conn, link):
    with pytest.raises(pod_loras.PodLoraError):
        pod_loras.parse_link(link)

def test_the_link_forms_name_the_version(conn):
    assert pod_loras.parse_link(LINK) == (11, 22)
    assert pod_loras.parse_link('https://civitai.com/models/11/slug') == (11, None)
    assert pod_loras.parse_link('https://civitai.com/api/download/models/22?type=Model') == (None, 22)

def test_the_file_is_pinned_from_the_publisher(conn):
    found = pod_loras.lookup(conn, LINK)
    assert (found['file'], found['bytes'], found['sha256']) == (OWN, 1024 * 1024, SHA)
    assert found['cost'] == {'hourly': 0.2, 'cap': 2.0}
    assert found['url'] == 'https://civitai.com/api/download/models/22?fileId=33'

@pytest.mark.parametrize('model', [{'poi': True}, {'poi': None}, {'type': 'Checkpoint'}])
def test_a_likeness_or_another_kind_of_file_is_refused(conn, monkeypatch, model):
    monkeypatch.setattr(pod_loras, '_fetch', _civitai(model=model))
    with pytest.raises(pod_loras.PodLoraError):
        pod_loras.lookup(conn, LINK)

def test_a_file_without_an_exact_hash_is_refused(conn, monkeypatch):
    monkeypatch.setattr(pod_loras, '_fetch', _civitai(version={'files': [
        {'id': 33, 'name': OWN, 'primary': True, 'sizeKB': 1024.0, 'hashes': {}}]}))
    with pytest.raises(pod_loras.PodLoraError, match='hash'):
        pod_loras.lookup(conn, LINK)

def test_a_name_the_drive_refuses_is_made_to_fit(conn, monkeypatch):
    monkeypatch.setattr(pod_loras, '_fetch', _civitai(version={'files': [
        {'id': 33, 'name': 'My Style (v2).safetensors', 'primary': True, 'sizeKB': 1024.0, 'hashes': {'SHA256': SHA}}]}))
    assert pod_loras.lookup(conn, LINK)['file'] == 'My_Style__v2_.safetensors'

@pytest.mark.parametrize('base', ['SDXL 1.0', 'Flux.1 Krea', 'Flux.1 D', '', 'krea 2 turbo extra'])
def test_a_lora_for_another_base_is_refused(conn, monkeypatch, base):
    monkeypatch.setattr(pod_loras, '_fetch', _civitai(version={'baseModel': base}))
    with pytest.raises(pod_loras.PodLoraError, match='Refused'):
        pod_loras.lookup(conn, LINK)

def test_a_page_link_picks_the_newest_version_for_our_base(conn, monkeypatch):
    calls = []
    versions = [{'id': 90, 'baseModel': 'MOSS Image'}, {'id': 22, 'baseModel': 'Krea 2'}, {'id': 5, 'baseModel': 'Krea 2'}]
    fetch = _civitai(model={'modelVersions': versions})

    def spy(url):
        calls.append(url)
        return fetch(url)
    monkeypatch.setattr(pod_loras, '_fetch', spy)
    assert pod_loras.lookup(conn, 'https://civitai.com/models/11/my-style')['version_id'] == 22
    assert any('/model-versions/22' in url for url in calls)

def test_a_page_link_with_no_version_for_our_base_is_refused(conn, monkeypatch):
    monkeypatch.setattr(pod_loras, '_fetch', _civitai(model={'modelVersions': [{'id': 90, 'baseModel': 'Qwen'}]}))
    with pytest.raises(pod_loras.PodLoraError, match='none of this model'):
        pod_loras.lookup(conn, 'https://civitai.com/models/11/my-style')

def test_a_lora_for_krea_2_or_krea_2_turbo_is_accepted(conn, monkeypatch):
    for base in ('Krea 2', 'Krea 2 Turbo'):
        monkeypatch.setattr(pod_loras, '_fetch', _civitai(version={'baseModel': base}))
        assert pod_loras.lookup(conn, LINK)['base_model'] == base

def test_an_official_or_present_file_is_not_added_again(conn, monkeypatch):
    _report(conn, OWN)
    with pytest.raises(pod_loras.PodLoraError, match='already'):
        pod_loras.lookup(conn, LINK)
    monkeypatch.setattr(pod_loras, 'official', lambda: {OWN: ['some-setting']})
    with pytest.raises(pod_loras.PodLoraError, match='official'):
        pod_loras.lookup(conn, LINK)

def test_recipes_that_read_as_empty_never_make_every_file_yours(conn, monkeypatch):
    monkeypatch.setattr(pod_loras.weights_plan, '_required_for', lambda gids: ({}, [], ''))
    with pytest.raises(pod_loras.PodLoraError, match='recipes'):
        pod_loras.official()

def test_the_manifest_is_one_file_and_one_module_and_the_installer_accepts_it(conn):
    from installer.managed.models import load_module_manifest
    path = pod_loras.write_manifest(pod_loras.describe(LINK))
    document = json.loads(path.read_text())
    assert document['module'] == 'lora-22' and len(document['files']) == 1
    row = document['files'][0]
    assert row['path'] == f'loras/{OWN}' and row['auth'] == 'civitai' and row['group'] == 'lora-22'
    assert load_module_manifest(path)['module'] == 'lora-22'

def test_the_install_needs_the_word_and_a_manifest(conn):
    with pytest.raises(pod_loras.PodLoraError, match='INSTALL'):
        pod_loras.add(conn, LINK, '')
    with pytest.raises(tasks.TaskRefused, match='needs its file'):
        tasks.start(conn, 'lora_install', 'INSTALL')
    assert pod_loras.listing(conn)['loras'] == []

def _wait_done(conn):
    for _ in range(200):
        if tasks.list_for_host(conn)[0]['state'] != 'running':
            return tasks.list_for_host(conn)[0]
        time.sleep(0.05)
    raise AssertionError('the fake install never finished')

def test_the_install_runs_as_a_task_and_lands_on_the_list(conn, monkeypatch, tmp_path):
    seen: list[str] = []

    def fake_command(verb, manifest):
        seen.extend([verb, str(manifest)])
        return [sys.executable, '-c', "print('installed')"], tmp_path, {'PATH': ''}
    monkeypatch.setattr(pod_loras, 'command', fake_command)

    def no_second_quote(manifest):
        raise AssertionError('INSTALL must answer without asking the installer for a quote again')
    monkeypatch.setattr(pod_loras, '_plan', no_second_quote)
    _report(conn)
    rows = pod_loras.add(conn, LINK, 'INSTALL')['loras']
    assert seen[0] == 'module-install' and rows[0]['file'] == OWN and rows[0]['source'] == 'yours'
    assert _wait_done(conn)['state'] == 'done'
    _report(conn, OWN)
    assert pod_loras.listing(conn)['loras'][0]['state'] == 'on_drive'
    assert OWN in {r['file'] for r in workshop.files(conn, 'rpg')['loras']}

def test_a_failed_install_says_why_and_can_be_tried_again(conn, monkeypatch, tmp_path):
    monkeypatch.setattr(pod_loras, 'command', lambda verb, manifest: (
        [sys.executable, '-c', "import sys; print('RunPod refused the machine'); sys.exit(3)"], tmp_path, {'PATH': ''}))
    _report(conn)
    pod_loras.add(conn, LINK, 'INSTALL')
    assert _wait_done(conn)['state'] == 'failed'
    row = pod_loras.listing(conn)['loras'][0]
    assert row['state'] == 'failed' and 'RunPod refused the machine' in row['error']
    pod_loras.add(conn, LINK, 'INSTALL')
    assert len(tasks.list_for_host(conn)) == 2

def test_one_install_at_a_time(conn, monkeypatch, tmp_path):
    monkeypatch.setattr(pod_loras, 'command', lambda verb, manifest: (
        [sys.executable, '-c', 'import time; time.sleep(30)'], tmp_path, {'PATH': ''}))
    _report(conn)
    pod_loras.add(conn, LINK, 'INSTALL')
    try:
        assert pod_loras.listing(conn)['loras'][0]['state'] == 'installing'
        with pytest.raises(pod_loras.PodLoraError, match='still installing'):
            pod_loras.add(conn, LINK, 'INSTALL')
        with pytest.raises(pod_loras.PodLoraError, match='still installing'):
            pod_loras.remove(conn, OWN)
    finally:
        for process in tasks._LIVE.values():
            process.kill()
            process.wait()

def test_after_a_restart_the_install_record_decides(conn, monkeypatch):
    from installer.managed.store import ManagedStore
    row = {'id': 'lit_1', 'module': 'lora-22', 'log_path': '', 'error': '', 'started_at': time.time()}
    app_settings.set_json(conn, tasks._SETTING, {'tasks': [row]})
    assert tasks.list_for_host(conn)[0]['state'] == 'failed'
    store = ManagedStore.initialize(tasks.data_root())
    run = store.start_run('module:lora-22')
    assert tasks.list_for_host(conn)[0]['state'] == 'running'
    store.update_run(run['id'], 'succeeded', 'complete', 'done')
    assert tasks.list_for_host(conn)[0]['state'] == 'done'

def test_the_installer_gets_no_key_and_the_limit(conn):
    (tasks.data_root() / 'managed').mkdir(parents=True, exist_ok=True)
    (tasks.data_root() / 'managed' / 'settings.json').write_text('{}')
    argv, cwd, env = pod_loras.command('module-install', Path('m.json'))
    assert cwd == ROOT and argv[0] == sys.executable
    assert '--key-file' not in argv and '--model-key-file' not in argv
    assert argv[argv.index('--max-cost') + 1] == str(pod_loras.MAX_COST)
    assert not any(name.startswith('PYTHON') and name != 'PYTHONUNBUFFERED' for name in env)

def test_without_a_finished_setup_nothing_installs(conn):
    with pytest.raises(pod_loras.PodLoraError, match='Finish setup'):
        pod_loras.command('module-plan', Path('m.json'))

def test_no_theme_is_named_in_the_service():
    for name in ('pod_loras', 'lora_installs'):
        source = (ROOT / 'engine' / 'core' / 'services' / f'{name}.py').read_text(encoding='utf-8')
        assert "'rpg'" not in source and '"rpg"' not in source
