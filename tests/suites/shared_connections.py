""""""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from installer import environment
from installer.managed.store import ManagedStore
from server import readiness
from server.app import create_app
from server.readiness import ReadinessService

def test_setup_migrates_once_and_both_readers_follow_edits(tmp_path, monkeypatch):
    monkeypatch.setenv('FARM_DATA', str(tmp_path))
    service = ReadinessService(tmp_path)
    service.configure_setup({'COMFY_URL': 'http://renderer.test:8188'}, initial={'WRITER_MODEL': 'writer/model', 'WRITER_URL': readiness.DEFAULT_WRITER_URL, 'WRITER_API_KEY': 'writer-fixture'})
    managed = ManagedStore(tmp_path)
    assert managed.read_settings()['comfy_url'] == 'http://renderer.test:8188'
    service.configure({'comfy_url': 'http://replacement.test:8188'})
    assert environment.load()['COMFY_URL'] == 'http://replacement.test:8188'
    managed.write_settings({'comfy_url': 'https://fixture-8188.proxy.runpod.net', 'comfy_token': 'renderer-fixture', 'renderer_mode': 'runpod'})
    saved, issue = service._config()
    assert not issue and saved['comfy_url'] == environment.load()['COMFY_URL']
    assert saved['deepinfra_model'] == 'writer/model'
    private = json.loads(managed.settings_file.read_text())
    assert not {'comfy_url', 'comfy_token', 'deepinfra_api_key'} & private.keys()

def test_managed_operational_edits_do_not_replace_new_studio_connections(tmp_path):
    managed = ManagedStore(tmp_path)
    managed.write_settings({'comfy_url': 'http://first.test', 'comfy_token': 'fixture-old'})
    service = ReadinessService(tmp_path)
    service.configure({'comfy_url': 'http://second.test', 'comfy_token': 'fixture-new'})
    managed.write_settings({'pod_id': 'fixture-pod'})
    assert managed.read_settings()['comfy_url'] == 'http://second.test'
    assert managed.read_settings()['comfy_token'] == 'fixture-new'

def test_custom_writer_uses_selected_endpoint_and_clears_cross_origin_key(tmp_path):
    calls = []
    def respond(request):
        calls.append(request)
        return httpx.Response(200, json={'data': [{'id': 'custom/model'}]})
    service = ReadinessService(tmp_path, transport=httpx.MockTransport(respond))
    service.configure({'deepinfra_api_key': 'previous-fixture', 'deepinfra_model': 'custom/model'})
    service.configure_setup({'WRITER_URL': 'http://writer.test/v1'})
    assert service._config()[0]['deepinfra_api_key'] == ''
    snapshot = service.check('writer')
    assert next(c for c in snapshot['components'] if c['id'] == 'writer')['status'] == 'ready'
    assert str(calls[0].url) == 'http://writer.test/v1/models'
    assert 'previous-fixture' not in str(calls[0].headers)
    assert snapshot['configuration']['deepinfra_url'] == 'http://writer.test/v1'

def test_damaged_settings_keep_repair_available_without_legacy_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv('FARM_DATA', str(tmp_path))
    monkeypatch.setenv('COMFY_TOKEN', 'old-fixture')
    service = ReadinessService(tmp_path)
    service.configure({'comfy_url': 'http://renderer.test'})
    original = service.store.directory / 'config.json'
    original.write_text('{broken')
    settings = environment.load()
    assert settings['COMFY_TOKEN'] == ''
    assert settings['CASTDEN_CONNECTIONS_NEED_REPAIR'] == '1'
    assert readiness.get_service().snapshot()['issues']
    readiness.get_service().configure({'comfy_url': 'http://repaired.test'})
    assert environment.load()['COMFY_URL'] == 'http://repaired.test'
    assert any(p.read_text() == '{broken' for p in original.parent.glob('config.json.*'))

def test_setup_can_open_offline_studio_without_provider_checks(monkeypatch):
    app = create_app()
    host = app.state.studio
    def forbidden(*args, **kwargs):
        raise AssertionError('Opening a library must not contact providers')
    monkeypatch.setattr(host.readiness, 'check', forbidden)
    with TestClient(app) as client:
        first = client.post('/api/setup/studio', json={})
        assert first.status_code == 200, first.text
        assert first.json() == {'installed': True, 'running': True}
        assert client.post('/api/setup/studio', json={}).status_code == 200
        assert client.get('/api/studio/cards?category=rpg').status_code == 200

def test_canonical_record_blanks_absent_owned_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv('FARM_DATA', str(tmp_path))
    monkeypatch.setenv('RUNPOD_API_KEY', 'old-runpod-fixture')
    monkeypatch.setenv('CIVITAI_TOKEN', 'old-download-fixture')
    ReadinessService(tmp_path).configure({'comfy_url': 'http://renderer.test'})
    assert environment.load()['RUNPOD_API_KEY'] == ''
    assert environment.load()['CIVITAI_TOKEN'] == ''
    assert ManagedStore(tmp_path).read_settings()['runpod_api_key'] == ''

def test_invalid_canonical_revision_cannot_feed_legacy_connections(tmp_path, monkeypatch):
    monkeypatch.setenv('FARM_DATA', str(tmp_path))
    service = ReadinessService(tmp_path)
    service.configure({'deepinfra_api_key': 'fixture-held'})
    config, _ = service._config()
    config['revision'] = -1
    service.store.write('config.json', config)
    assert service.snapshot()['issues']
    assert environment.load()['WRITER_API_KEY'] == ''

def test_empty_writer_override_resolves_consistently(tmp_path, monkeypatch):
    monkeypatch.setenv('FARM_DATA', str(tmp_path))
    service = ReadinessService(tmp_path)
    service.configure_setup({'WRITER_URL': '', 'WRITER_MODEL': 'fixture/model'})
    assert environment.load()['WRITER_URL'] == service.snapshot()['configuration']['deepinfra_url']

def test_saving_only_the_openrouter_key_writes_with_the_default_model(tmp_path, monkeypatch):
    monkeypatch.setenv('FARM_DATA', str(tmp_path))
    from installer.connections import WRITER_MODEL_DEFAULT
    service = ReadinessService(tmp_path)
    service.configure_setup({'WRITER_API_KEY': 'writer-fixture'})
    assert service._config()[0]['deepinfra_model'] == WRITER_MODEL_DEFAULT
    service.configure_setup({'WRITER_MODEL': 'chosen/model'})
    service.configure_setup({'WRITER_API_KEY': 'writer-fixture-2'})
    assert service._config()[0]['deepinfra_model'] == 'chosen/model'
