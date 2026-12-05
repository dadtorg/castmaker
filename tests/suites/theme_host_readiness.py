""""""
import asyncio
from types import SimpleNamespace
import pytest
from server.readiness import ReadinessService, _stamp
from server.studio_host import StudioHost, LiveRenderer
from server.studio_modules import ModuleError

@pytest.fixture
def host(tmp_path, monkeypatch):
    from server import theme_readiness
    service = ReadinessService(tmp_path)
    service.configure({'comfy_url': 'http://renderer.test'})
    config, _ = service._config()
    state = service._empty_state(config)
    entry = state['components']['renderer']
    entry.update(status='ready', checked_at=_stamp(service.clock()), last_success_at=_stamp(service.clock()),
                 session_id=service.session_id, expires_at=service.clock()+300,
                 rpg={'status': 'ready', 'themes': {'addon': {'digest': 'current', 'status': 'ready', 'message': 'Verified'}}})
    service.store.write('state.json', state)
    monkeypatch.setattr(theme_readiness, 'current_identities', lambda root: {'addon': 'current'})
    value = object.__new__(StudioHost)
    value.readiness = service
    return value

def test_theme_status_reads_current_evidence_without_contacting_provider(host, monkeypatch):
    monkeypatch.setattr(host.readiness, 'check', lambda *_args: pytest.fail('Read must not probe'))
    assert host.theme_status()['themes']['addon']['status'] == 'ready'

def test_updated_theme_cannot_reuse_old_inventory(host, monkeypatch):
    from server import theme_readiness
    monkeypatch.setattr(theme_readiness, 'current_identities', lambda root: {'addon': 'replacement'})
    assert host.theme_status()['themes']['addon']['status'] == 'needs_attention'
    checked = []
    monkeypatch.setattr(host.readiness, 'check', lambda component: checked.append(component) or host.readiness.snapshot())
    with pytest.raises(ModuleError, match='theme'):
        host.verify_theme('addon', 1)
    assert checked == ['renderer']
    host.verify_theme('rpg', 1)
    assert checked == ['renderer']

def test_expired_connection_cannot_certify_optional_theme(host):
    config, _ = host.readiness._config()
    state, _ = host.readiness._state(config)
    state['components']['renderer']['expires_at'] = 0
    host.readiness.store.write('state.json', state)
    assert host.theme_status()['themes']['addon']['status'] == 'needs_attention'

def test_connection_change_refuses_the_previously_captured_endpoint(host):
    with pytest.raises(ModuleError):
        host.verify_theme('addon', 0)

def test_unprepared_optional_theme_never_reaches_renderer_submit(monkeypatch):
    from engine.core.providers import comfy
    submitted = []
    class Provider:
        def __init__(self, **kwargs): pass
        async def render(self, *args):
            submitted.append(args)
            return 'fixture-result'
    monkeypatch.setattr(comfy, 'ComfyRenderer', Provider)
    def refuse(*args): raise ModuleError('Theme needs preparation')

    fake = SimpleNamespace(verified_configuration=lambda: {'comfy_url': 'http://renderer.test', 'comfy_token': '', 'revision': 1},
                          verify_theme=refuse, record_renderer_files=lambda: None, readiness=SimpleNamespace(snapshot=lambda: {'module': {'unavailable_recipes': {}}}))
    renderer = LiveRenderer(fake)
    with pytest.raises(ModuleError):
        asyncio.run(renderer.render('fixture', '', {'comfy_recipe_id': 'addon/portrait'}, 1))
    assert not submitted
    assert asyncio.run(renderer.render('fixture', '', {'comfy_recipe_id': 'rpg-portrait'}, 1)) == 'fixture-result'


def test_a_check_already_running_is_waited_for_not_read_as_a_refusal(host, monkeypatch):
    """A render starts a recheck behind itself once the last check is five minutes old; a theme frame
    that asks for its own check meanwhile waits for that one to finish."""
    import threading, time
    config, _ = host.readiness._config()
    state, _ = host.readiness._state(config)
    fresh = dict(state['components']['renderer'])
    state['components']['renderer'].update(status='checking', code='checking', expires_at=0, operation='behind')
    host.readiness.active.add('behind')
    host.readiness.store.write('state.json', state)
    assert host.theme_status()['themes']['addon']['status'] == 'needs_attention'
    def finish():
        time.sleep(0.3)
        done, _ = host.readiness._state(config)
        done['components']['renderer'] = {**fresh, 'expires_at': host.readiness.clock() + 300}
        host.readiness.store.write('state.json', done)
        host.readiness.active.discard('behind')
    def already_running(component):
        threading.Thread(target=finish, daemon=True).start()
        return host.readiness.snapshot()
    monkeypatch.setattr(host.readiness, 'check', already_running)
    host.verify_theme('addon', config['revision'])
    assert host.theme_status()['themes']['addon']['status'] == 'ready'
