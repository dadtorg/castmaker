""""""
import io
import json
import shutil
import stat
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from installer import themes
from harness.themes import clone_rpg

ROOT = Path(__file__).resolve().parents[2]

def sealed_copy(tmp_path):
    source = tmp_path / 'example'
    clone_rpg(source, 'example')
    raw = themes.canonical(themes.create_manifest(source))
    (source / 'theme.json').write_bytes(raw)
    import hashlib
    return source, hashlib.sha256(raw).hexdigest()

@pytest.fixture
def studio(tmp_path, monkeypatch):
    import engine
    from server.app import create_app
    monkeypatch.setattr(engine, '_runtime', engine._runtime)
    app = create_app()
    host = app.state.studio
    host.module.install()

    async def nothing():
        return None
    monkeypatch.setattr(host, 'stop', nothing)
    monkeypatch.setattr(host, 'start', nothing)
    client = TestClient(app)
    yield client, host
    client.close()

def test_a_folder_that_is_not_a_theme_is_refused(studio, tmp_path):
    client, _ = studio
    assert client.post('/api/studio/themes/inspect', json={'path': str(tmp_path)}).status_code == 422
    assert client.post('/api/studio/themes/inspect', json={'path': 'relative/folder'}).status_code == 422

def test_inspect_reads_the_digest_and_install_needs_it(studio, tmp_path):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    seen = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()
    assert (seen['id'], seen['digest']) == ('example', digest)
    # The drop box: each file it adds or reuses, and the card's need (ThemeDrop.tsx).
    assert {'renderer', 'files', 'need_gb', 'card', 'adds_gigabytes'} <= set(seen)
    assert all({'name', 'folder', 'bytes', 'have'} <= set(one) for one in seen['files'])
    assert seen['need_gb'] > 0
    wrong = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': '0' * 64})
    assert wrong.status_code == 422
    done = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': digest, 'accept_hosts': seen['hosts']})
    assert done.status_code == 200, done.text
    assert done.json()['theme']['id'] == 'example'
    assert 'example' in themes.installed(host.readiness.store.data_root)['themes']

def test_install_starts_the_files_on_a_running_renderer(studio, tmp_path, monkeypatch):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    hosts = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()['hosts']
    asked = []
    monkeypatch.setattr(host, 'theme_models', lambda: {'example': {'pending': True, 'gigabytes': 2.0}})
    monkeypatch.setattr(host, 'prepare_theme_files', lambda: asked.append(1) or True)
    done = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': digest, 'accept_hosts': hosts})
    assert done.status_code == 200, done.text
    assert done.json()['started'] is True and asked == [1]

def test_install_with_nothing_to_download_starts_nothing(studio, tmp_path, monkeypatch):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    hosts = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()['hosts']
    monkeypatch.setattr(host, 'theme_models', lambda: {})
    monkeypatch.setattr(host, 'prepare_theme_files', lambda: pytest.fail('nothing to download'))
    done = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': digest, 'accept_hosts': hosts})
    assert done.json()['started'] is False

def test_prepare_says_stopped_when_no_renderer_runs(studio, monkeypatch):
    client, host = studio
    from farm.runpod import jobs
    monkeypatch.setattr(jobs, 'read', lambda kind: None)
    monkeypatch.setattr(host, 'theme_models', lambda: {})
    assert client.post('/api/studio/themes/prepare').json() == {'started': False, 'reason': 'ready'}
    monkeypatch.setattr(host, 'theme_models', lambda: {'example': {'pending': True, 'gigabytes': 2.0}})
    monkeypatch.setattr(host, 'prepare_theme_files', lambda: False)
    assert client.post('/api/studio/themes/prepare').json() == {'started': False, 'reason': 'stopped'}

def test_files_carries_the_steps_and_the_file_moving(studio, monkeypatch):
    client, _ = studio
    from farm.runpod import jobs
    held = jobs.Job(kind='themes', state=jobs.RUNNING, step='Downloading and verifying the files.', steps_done=1,
                    steps_total=3, started=0.0, detail={'file': 'a.safetensors', 'file_index': 2, 'file_count': 7})
    monkeypatch.setattr(jobs, 'read', lambda kind: held)
    job = client.get('/api/studio/themes/files').json()['job']
    assert (job['steps_done'], job['steps_total']) == (1, 3)
    assert job['detail'] == {'file': 'a.safetensors', 'file_index': 2, 'file_count': 7}

def test_theme_telemetry_names_the_file_by_its_base_name():
    from farm.runpod.managed_walk import theme_telemetry
    held = theme_telemetry({'phase': 'downloading', 'path': 'loras/x.safetensors', 'file_index': 1, 'file_count': 4,
                            'overall_completed_bytes': 5e8, 'overall_total_bytes': 2e9, 'bytes_per_second': 9e7, 'connections': 8})
    assert held == {'gb_done': 0.5, 'gb_total': 2.0, 'mbps': 90.0, 'connections': 8, 'files_done': 0, 'files_total': 4,
                    'file': 'x.safetensors', 'file_index': 1, 'file_count': 4, 'phase': 'downloading'}
    assert theme_telemetry([]) == {}

class _Progress:
    def __init__(self):
        self.said, self.done = [], 0

    def say(self, step):
        self.said.append(step)

    def finished_step(self):
        self.done += 1

    def detail(self, **fields):
        pass

def _auto_prepare(monkeypatch, themes_result, after, proof=None):
    from farm.runpod import jobs, managed_walk
    from installer.managed import modules, provider, store
    captured = {}
    monkeypatch.setattr(modules, 'qualifying_run', lambda s: {'id': 'run'})
    monkeypatch.setattr(modules, 'pending_themes', lambda s: [{'model_budget': 3.0}])
    monkeypatch.setattr(modules, 'live_renderer', lambda s, p: {'pod_id': 'p', 'token': 't'})
    monkeypatch.setattr(provider, 'RunPod', lambda key: object())
    monkeypatch.setattr(store, 'ManagedStore', lambda root: object())

    class Installer:
        store = object()
    monkeypatch.setattr(managed_walk, '_installer', lambda settings, progress, limit: (Installer(), None))
    monkeypatch.setattr(managed_walk, 'theme_room', lambda s: 'Checking room on the drive.')
    monkeypatch.setattr(managed_walk, '_themes', lambda installer, progress: themes_result)
    monkeypatch.setattr(jobs, 'start', lambda kind, work, steps: captured.update(kind=kind, work=work, steps=steps))
    assert managed_walk.start_auto_prepare({'RUNPOD_API_KEY': 'k', 'FARM_DATA': '/tmp/x'}, after=after, proof=proof) is True
    return captured

def test_the_theme_job_walks_four_steps_and_ends_on_the_test_frame(monkeypatch):
    asked = []
    captured = _auto_prepare(monkeypatch, [{'id': 'example', 'status': 'ready', 'message': 'ok'}], lambda: {'example': 'ready'},
                             proof=lambda ids: asked.append(ids) or {'example': {'ok': True, 'media_path': 'proof-theme-example.png'}})
    assert (captured['kind'], captured['steps']) == ('themes', 4)
    progress = _Progress()
    result = captured['work'](progress)
    assert progress.done == 4 and result['loaded'] == {'example': 'ready'} and asked == [['example']]
    assert result['frames']['example']['media_path'] == 'proof-theme-example.png'
    assert progress.said[0] == 'Checking room on the drive.' and progress.said[-1] == "Rendering the theme's test frame."

def test_a_theme_that_did_not_land_fails_the_job_before_the_renderer_check(monkeypatch):
    captured = _auto_prepare(monkeypatch, [{'id': 'example', 'status': 'needs_attention', 'message': 'host refused'}],
                             lambda: pytest.fail('no renderer check on missing files'))
    with pytest.raises(RuntimeError, match='host refused'):
        captured['work'](_Progress())

def test_a_theme_without_a_test_prompt_is_skipped_not_failed(studio, tmp_path, monkeypatch):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    hosts = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()['hosts']
    monkeypatch.setattr(host, 'prepare_theme_files', lambda: False)
    assert client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': digest, 'accept_hosts': hosts}).status_code == 200
    from installer import environment
    from server import theme_proof
    frame = theme_proof.render({**environment.load(), 'FARM_DATA': str(host.readiness.store.data_root)}, 'example')
    assert frame['ok'] is False and frame['skipped'] is True

def test_a_failed_test_frame_fails_the_install(studio, monkeypatch):
    _, host = studio
    from server import theme_proof
    monkeypatch.setattr(theme_proof, 'render', lambda settings, gid: {'ok': False, 'skipped': False, 'error': 'renderer busy'})
    with pytest.raises(RuntimeError, match='renderer busy'):
        host.theme_proofs(['example'])

def test_the_files_route_names_the_test_frame(studio, monkeypatch):
    client, _ = studio
    from farm.runpod import jobs
    held = jobs.Job(kind='themes', state=jobs.DONE, step='finished', steps_done=4, steps_total=4, started=0.0, finished=1.0,
                    result={'frames': {'example': {'ok': True, 'media_path': 'proof-theme-example.png', 'seconds': 21.4}}})
    monkeypatch.setattr(jobs, 'read', lambda kind: held)
    job = client.get('/api/studio/themes/files').json()['job']
    assert job['frames'] == {'example': {'media_path': 'proof-theme-example.png', 'skipped': False, 'seconds': 21.4}}

def zipped(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, data in entries:
            if isinstance(data, zipfile.ZipInfo):
                archive.writestr(data, name)
            else:
                archive.writestr(name, data)
    return buffer.getvalue()


def zip_folder(source, prefix):
    return zipped([(f'{prefix}/{path.relative_to(source).as_posix()}', path.read_bytes())
                   for path in sorted(source.rglob('*')) if path.is_file()])


@pytest.mark.parametrize('name', ['../evil.txt', '/abs/evil.txt', 'theme/../../evil.txt', 'C:/evil.txt'])
def test_a_zip_naming_a_file_outside_its_folder_is_refused(tmp_path, name):
    raw = zipped([('theme/theme.json', b'{}'), (name, b'x')])
    with pytest.raises(themes.ThemeError):
        themes.unpack_zip(raw, tmp_path / 'in')
    assert not (tmp_path / 'evil.txt').exists()


def test_a_symlink_in_a_zip_is_refused(tmp_path):
    link = zipfile.ZipInfo('theme/link')
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    raw = zipped([('theme/theme.json', b'{}'), ('/etc/passwd', link)])
    with pytest.raises(themes.ThemeError):
        themes.unpack_zip(raw, tmp_path / 'in')


def test_a_zip_too_large_or_with_too_many_files_is_refused(tmp_path):
    with pytest.raises(themes.ThemeError):
        themes.unpack_zip(b'0' * (themes.MAX_ZIP + 1), tmp_path / 'a')
    many = zipped([(f'theme/f{i}', b'') for i in range(themes.MAX_ZIP_ENTRIES + 1)])
    with pytest.raises(themes.ThemeError):
        themes.unpack_zip(many, tmp_path / 'b')
    with pytest.raises(themes.ThemeError):
        themes.unpack_zip(b'not a zip', tmp_path / 'c')


def test_the_folder_holding_theme_json_is_found_inside_the_zip(tmp_path):
    raw = zipped([('__MACOSX/models/theme/._theme.json', b'junk'), ('models/theme/theme.json', b'{}'),
                  ('models/theme/content/a.txt', b'a')])
    found = themes.unpack_zip(raw, tmp_path / 'in')
    assert found == (tmp_path / 'in' / 'models' / 'theme').resolve()
    assert not (tmp_path / 'in' / '__MACOSX').exists()


def test_a_zip_with_no_theme_or_two_themes_is_refused(tmp_path):
    with pytest.raises(themes.ThemeError, match='no theme.json'):
        themes.unpack_zip(zipped([('a.txt', b'a')]), tmp_path / 'a')
    with pytest.raises(themes.ThemeError, match='more than one'):
        themes.unpack_zip(zipped([('one/theme.json', b'{}'), ('two/theme.json', b'{}')]), tmp_path / 'b')


def test_castmakers_own_digests_are_listed():
    found = themes.publisher_digests()
    assert '0268b66937913007ff8aed13943de6d16cda6ef58b264f6dc38f06228a8a29a7' in found
    assert all(len(one) == 64 for one in found)


def test_upload_unpacks_and_checks_the_theme(studio, tmp_path):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    answer = client.post('/api/studio/themes/upload', content=zip_folder(source, 'models/example'),
                         headers={'Content-Type': 'application/zip'})
    assert answer.status_code == 200, answer.text
    seen = answer.json()
    assert (seen['id'], seen['digest'], seen['known']) == ('example', digest, False)
    assert str(host.readiness.store.data_root / 'theme-uploads') in seen['path']
    bad = client.post('/api/studio/themes/upload', content=zipped([('../x', b'x')]))
    assert bad.status_code == 422


def test_a_castmaker_theme_installs_with_no_digest(studio, tmp_path, monkeypatch):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    monkeypatch.setattr(themes, 'publisher_digests', lambda: frozenset({digest}))
    seen = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()
    assert seen['known'] is True
    done = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': '', 'accept_hosts': seen['hosts']})
    assert done.status_code == 200, done.text
    assert 'example' in themes.installed(host.readiness.store.data_root)['themes']


def test_another_publishers_theme_still_needs_its_digest(studio, tmp_path, monkeypatch):
    client, _ = studio
    source, _digest = sealed_copy(tmp_path)
    monkeypatch.setattr(themes, 'publisher_digests', lambda: frozenset())
    hosts = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()['hosts']
    refused = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': '', 'accept_hosts': hosts})
    assert refused.status_code == 422


def test_an_install_that_needs_a_restart_says_so_and_leaves_the_studio_alone(studio, tmp_path, monkeypatch):
    client, host = studio
    source, digest = sealed_copy(tmp_path)
    from engine.core.services import content_defaults
    monkeypatch.setattr(content_defaults, 'restart_needed', lambda: True)

    async def refused():
        pytest.fail('the Studio starts only after the restart')
    monkeypatch.setattr(host, 'start', refused)
    monkeypatch.setattr(host, 'theme_models', lambda: {'example': {'pending': True, 'gigabytes': 2.0}})
    monkeypatch.setattr(host, 'prepare_theme_files', lambda: pytest.fail('no files before the restart'))
    hosts = client.post('/api/studio/themes/inspect', json={'path': str(source)}).json()['hosts']
    done = client.post('/api/studio/themes/install', json={'path': str(source), 'sha256': digest, 'accept_hosts': hosts})
    assert done.status_code == 200, done.text
    assert done.json()['restart_required'] is True and done.json()['started'] is False


def test_restart_needs_its_confirmation_and_stops_the_server(studio, monkeypatch):
    client, _ = studio
    from server import app as served
    assert client.post('/api/studio/restart', json={}).status_code == 422
    monkeypatch.setattr(served, '_SERVER', None)
    assert client.post('/api/studio/restart', json={'confirm': 'restart'}).json() == {'restarting': False}

    class Running:
        should_exit = False
    running = Running()
    monkeypatch.setattr(served, '_SERVER', running)
    monkeypatch.setattr(served, '_RESTART', served.threading.Event())
    assert client.post('/api/studio/restart', json={'confirm': 'restart'}).json() == {'restarting': True}
    assert served._RESTART.is_set()
    import time
    time.sleep(0.6)
    assert running.should_exit is True
    assert served.RESTART_CODE == 75
