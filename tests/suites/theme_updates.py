"""Theme updates: a theme names its feed, Castmaker offers a newer release and installs it only when it is proven."""
import hashlib
import io
import json
from pathlib import Path
import zipfile

import pytest

from installer import themes
from installer.themes import updates
from harness.themes import clone_rpg

ROOT = Path(__file__).resolve().parents[2]
FEED = 'https://themes.example/castmaker/themes/example/latest.json'
PUBLISHER = 'https://raw.example/publisher.json'


def seal(source):
    raw = themes.canonical(themes.create_manifest(source))
    (source / 'theme.json').write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def zipped(folder):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for path in sorted(p for p in folder.rglob('*') if p.is_file()):
            archive.writestr(f'example/{path.relative_to(folder).as_posix()}', path.read_bytes())
    return buffer.getvalue()


@pytest.fixture
def world(tmp_path, monkeypatch):
    import engine
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    installed = tmp_path / 'installed'
    clone_rpg(installed, 'example')
    (installed / 'updates.json').write_text(json.dumps({'schema': 1, 'feed': FEED}))
    old = seal(installed)
    data = tmp_path / 'data'
    themes.install_bundle(installed, data, old)

    offered = tmp_path / 'offered'
    clone_rpg(offered, 'example')
    (offered / 'updates.json').write_text(json.dumps({'schema': 1, 'feed': FEED}))
    genre = json.loads((offered / 'genre.json').read_text())
    genre['package']['version'] = '1.1.0'
    (offered / 'genre.json').write_bytes(themes.canonical(genre))
    new = seal(offered)
    archive = zipped(offered)
    feed = {'schema': 1, 'id': 'example', 'version': '1.1.0', 'label': 'Example two', 'theme_sha256': new,
            'zip_sha256': hashlib.sha256(archive).hexdigest(), 'bytes': len(archive),
            'download': 'https://themes.example/castmaker/themes/example/download'}
    served = {FEED: lambda: json.dumps(feed).encode(), feed['download']: lambda: archive,
              PUBLISHER: lambda: json.dumps({'theme_json_sha256': listed}).encode()}
    listed = [new]

    def get(url, limit):
        if url not in served:
            raise themes.ThemeError('unreachable')
        return served[url]()[: limit + 1]
    monkeypatch.setattr(updates, '_get', get)
    monkeypatch.setattr(updates, 'publisher_url', lambda: PUBLISHER)
    monkeypatch.setattr(updates, '_checked', {})
    monkeypatch.setattr(updates, '_remote', (0.0, frozenset()))
    yield {'data': data, 'old': old, 'new': new, 'feed': feed, 'listed': listed, 'served': served, 'tmp': tmp_path}
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    from engine.core import genres
    genres.load()


def test_a_newer_release_is_offered_downloaded_and_installed(world):
    data = world['data']
    found = updates.check(data)
    assert found['example']['available'] and found['example']['trusted']
    assert found['example']['version'] == '1.1.0' and found['example']['label'] == 'Example two'
    folder, digest = updates.download(data, 'example', world['tmp'] / 'upload')
    assert digest == world['new'] and updates.trusted(digest)
    receipt = themes.install_bundle(folder, data, digest)
    assert receipt['version'] == '1.1.0' and receipt['previous_digest'] == world['old']
    assert updates.check(data, fresh=True)['example']['available'] is False


def test_a_theme_without_an_update_address_is_left_alone(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    source = tmp_path / 'plain'
    clone_rpg(source, 'example')
    themes.install_bundle(source, tmp_path / 'data', seal(source))
    assert updates.check(tmp_path / 'data') == {}


def test_a_release_the_publisher_does_not_list_is_refused(world):
    world['listed'].clear()
    found = updates.check(world['data'])
    assert found['example']['available'] and not found['example']['trusted']
    with pytest.raises(themes.ThemeError, match='publisher list'):
        updates.download(world['data'], 'example', world['tmp'] / 'upload')


def test_a_download_that_differs_from_its_fingerprint_installs_nothing(world):
    world['feed']['zip_sha256'] = '0' * 64
    with pytest.raises(themes.ThemeError, match='fingerprint'):
        updates.download(world['data'], 'example', world['tmp'] / 'upload')
    assert themes.installed(world['data'])['themes']['example']['digest'] == world['old']


def test_a_feed_that_sends_the_download_elsewhere_is_refused(world):
    world['feed']['download'] = 'https://elsewhere.example/theme.zip'
    found = updates.check(world['data'])
    assert not found['example']['available'] and 'another site' in found['example']['error']


def test_a_feed_for_another_theme_or_over_plain_http_is_refused(world):
    world['feed']['id'] = 'other'
    assert 'another theme' in updates.check(world['data'])['example']['error']
    with pytest.raises(themes.ThemeError, match='https'):
        updates._https('http://themes.example/latest.json')


def test_an_update_address_file_holds_only_its_address(tmp_path):
    (tmp_path / 'updates.json').write_text(json.dumps({'schema': 1, 'feed': FEED, 'run': 'x'}))
    with pytest.raises(themes.ThemeError, match='exactly'):
        updates.feed_address(tmp_path)


def test_the_routes_offer_fetch_and_install_an_update_like_an_upload(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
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
    monkeypatch.setattr(host, 'prepare_theme_files', lambda: False)
    data = host.readiness.store.data_root
    installed = tmp_path / 'installed'
    clone_rpg(installed, 'example')
    (installed / 'updates.json').write_text(json.dumps({'schema': 1, 'feed': FEED}))
    old = seal(installed)
    offered = tmp_path / 'offered'
    clone_rpg(offered, 'example')
    (offered / 'updates.json').write_text(json.dumps({'schema': 1, 'feed': FEED}))
    genre = json.loads((offered / 'genre.json').read_text())
    genre['package']['version'] = '1.1.0'
    (offered / 'genre.json').write_bytes(themes.canonical(genre))
    new = seal(offered)
    archive = zipped(offered)
    feed = {'schema': 1, 'id': 'example', 'version': '1.1.0', 'theme_sha256': new,
            'zip_sha256': hashlib.sha256(archive).hexdigest(), 'bytes': len(archive),
            'download': 'https://themes.example/castmaker/themes/example/download'}
    served = {FEED: json.dumps(feed).encode(), feed['download']: archive,
              PUBLISHER: json.dumps({'theme_json_sha256': [new]}).encode()}
    monkeypatch.setattr(updates, '_get', lambda url, limit: served[url])
    monkeypatch.setattr(updates, 'publisher_url', lambda: PUBLISHER)
    monkeypatch.setattr(updates, '_checked', {})
    monkeypatch.setattr(updates, '_remote', (0.0, frozenset()))
    with TestClient(app) as client:
        seen = client.post('/api/studio/themes/inspect', json={'path': str(installed)}).json()
        done = client.post('/api/studio/themes/install', json={'path': str(installed), 'sha256': old, 'accept_hosts': seen['hosts']})
        assert done.status_code == 200, done.text
        offer = client.get('/api/studio/themes/updates').json()['themes']['example']
        assert offer['available'] and offer['trusted'] and offer['version'] == '1.1.0'
        fetched = client.post('/api/studio/themes/update', json={'id': 'example'})
        assert fetched.status_code == 200, fetched.text
        update = fetched.json()
        assert update['known'] and update['digest'] == new and update['installed']['digest'] == old
        done = client.post('/api/studio/themes/install', json={'path': update['path'], 'sha256': '', 'accept_hosts': update['hosts']})
        assert done.status_code == 200, done.text
        assert themes.installed(data)['themes']['example']['version'] == '1.1.0'
        assert client.post('/api/studio/themes/update', json={'id': 'example'}).status_code == 422


def test_the_publisher_list_follows_the_checkouts_github_origin(tmp_path, monkeypatch):
    git = tmp_path / '.git'
    git.mkdir()
    monkeypatch.setattr(updates, 'CHECKOUT', tmp_path)
    for origin, expected in (('https://github.com/someone/castmaker.git', 'someone/castmaker'),
                             ('https://github.com/someone/castmaker', 'someone/castmaker'),
                             ('ssh://github.com/someone/castmaker.git', 'someone/castmaker')):
        (git / 'config').write_text(f'[core]\n\tbare = false\n[remote "origin"]\n\turl = {origin}\n')
        assert updates.publisher_url() == f'https://raw.githubusercontent.com/{expected}/main/installer/themes/publisher.json'
    (git / 'config').write_text('[remote "origin"]\n\turl = https://gitlab.example/someone/castmaker.git\n')
    assert updates.publisher_url() is None and updates.remote_publisher(fresh=True) == frozenset()
