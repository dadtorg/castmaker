""""""
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

ROUTER = 'https://openrouter.ai/api/v1'
KEY = 'synthetic-route-key'
PACKAGES = Path(__file__).resolve().parents[2] / 'packages'

PRODUCTION = {'model': 'deepseek/deepseek-v4.1-flash-1017', 'wire': 'deepseek/deepseek-v4.1-flash-1017',
              'hosts': ['krea', 'nebius', 'coreweave'], 'zdr': True, 'rpm': 0, 'timeout': 60.0, 'lab': False}
CARD = {'model': 'openai/gpt-6-luna', 'wire': 'openai/gpt-6-luna',
        'hosts': ['openai'], 'zdr': False, 'rpm': 15, 'timeout': 240.0, 'lab': False}

KINDS = {
    'brief_parts': ('scene_direction', PRODUCTION, 0.65),
    'scene_brief': ('scene_direction', PRODUCTION, 0.65),
    'scene_direction': ('scene_direction', PRODUCTION, 0.65),
    'scene_beats': ('scene_plan', PRODUCTION, 0.65),
    'key_art_frame': ('image_write', PRODUCTION, 0.25),
    'card_fields': ('card_write', CARD, 0.65),
    'card_person': ('card_write', CARD, 0.65),
    'card_styling': ('card_write', CARD, 0.65),
    'card_prompt': ('card_prompt', CARD, 0.25),
    'look_design': ('card_looks', CARD, 0.65),
    'outfit_fields': ('outfit_write', CARD, 0.65),
    'outfit_key_art': ('outfit_write', CARD, 0.65),
    'outfit_prompt': ('outfit_prompt', CARD, 0.25),
}

def configure(tmp_path, url=ROUTER, model='deepseek/deepseek-v4.1-flash-1017', key=KEY, **more):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=PACKAGES, writer_url=url, writer_model=model,
                     writer_key=key, **more)
    from engine.core.providers import factory, local
    local.reset_cooldowns()
    
    factory._LAB_WRITERS.clear()
    return local

@pytest.fixture
def local(tmp_path):
    return configure(tmp_path)

def facts(local, writer):
    return {'model': writer.model, 'wire': writer.wire_model, 'hosts': writer.route_hosts,
            'zdr': writer.route_zdr, 'rpm': local._pace_budget(writer.model),
            'timeout': writer.timeout, 'lab': writer.lab}

class Stop(Exception):
    pass

def sent(local, writer, kind, monkeypatch):
    seen = {}

    class Client:
        def __init__(self, *a, **k):
            seen['timeout'] = k.get('timeout')

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen.update(url=url, headers=headers, json=json)
            raise Stop()

    monkeypatch.setattr(local.httpx, 'AsyncClient', Client)
    with pytest.raises(Stop):
        asyncio.run(writer._post(kind, 'SYSTEM', 'USER', {'type': 'json_object'}))
    return seen

def job_writer(local, job):
    from engine.core.providers import factory
    from engine.core.services import lab_writers
    if job in lab_writers.CARD_CHAIN_KINDS:
        named = lab_writers.card_default()
        return factory.writer_for(*named.split(':', 1), lab=False)
    return local.LocalWriter()

@pytest.mark.parametrize('kind', sorted(KINDS))
def test_every_writer_kind_takes_the_reference_route(local, kind, monkeypatch):
    job, expected, temperature = KINDS[kind]
    writer = job_writer(local, job)
    assert facts(local, writer) == expected
    request = sent(local, writer, kind, monkeypatch)
    assert request['url'] == f'{ROUTER}/chat/completions'
    assert request['headers']['Authorization'] == f'Bearer {KEY}'
    assert request['timeout'] == expected['timeout']
    payload = request['json']
    assert payload['model'] == expected['wire']
    assert payload['temperature'] == temperature
    assert payload['max_completion_tokens'] == 16384
    provider = {'order': expected['hosts'], 'only': expected['hosts'], 'allow_fallbacks': False,
                'data_collection': 'deny'}
    if expected['zdr']:
        provider['zdr'] = True
    assert payload['provider'] == provider
    if expected['wire'] == PRODUCTION['wire']:
        assert payload['reasoning'] == {'enabled': False}
    else:
        assert 'reasoning' not in payload

def test_the_correction_pass_has_its_own_cap_and_a_runaway_answer_says_what_it_spent(local, monkeypatch):
    writer = job_writer(local, 'image_write')
    seen = {}

    class Client:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            seen.update(json=json)
            raise Stop()

    monkeypatch.setattr(local.httpx, 'AsyncClient', Client)
    with pytest.raises(Stop):
        asyncio.run(writer._post('key_art_frame', 'SYSTEM', 'USER', {'type': 'json_object'}, None, local.CORRECTION_TOKENS))
    assert seen['json']['max_completion_tokens'] == local.CORRECTION_TOKENS == 4096
    assert seen['json']['reasoning'] == {'enabled': False}

    async def runaway(kind, system, user, fmt, timing=None, cap=None):
        usage = {'completion_tokens': writer._cap(cap), 'completion_tokens_details': {'reasoning_tokens': 0}}
        return {'choices': [{'finish_reason': 'length', 'message': {'content': '{'}}], 'usage': usage}, 10, 1
    monkeypatch.setattr(writer, '_post', runaway)
    with pytest.raises(local.WriterRefused) as refused:
        asyncio.run(writer._chat('key_art_frame', 'SYSTEM', 'USER', attempt=2, cap=local.CORRECTION_TOKENS))
    said = str(refused.value)
    assert 'cap of 4096 tokens' in said and '4096 tokens written, 0 of them reasoning' in said
    assert 'ran on without closing' in said and 'reasoning off' not in said
    reasoned = local._length_said('key_art_frame', 16384, {'completion_tokens': 16384, 'completion_tokens_details': {'reasoning_tokens': 15000}})
    assert 'switch reasoning off' in reasoned

def test_the_recorded_kinds_are_the_table(local):
    from engine.core.services import lab_writers
    assert lab_writers.card_default() == 'local:openai/gpt-6-luna'
    assert {c['id'] for c in lab_writers.candidates()} == {'local:deepseek/deepseek-v4.1-flash-1017', 'local:openai/gpt-6-luna'}
    for kind, (job, expected, _) in KINDS.items():
        assert (job in lab_writers.CARD_CHAIN_KINDS) == (expected is CARD), kind

def test_a_set_that_names_a_writer_keeps_the_lab_clock_and_its_route(local):
    from engine.core.providers import factory
    for name, route in (('openai/gpt-6-luna', CARD), ('deepseek/deepseek-v4.1-flash-1017', PRODUCTION)):
        writer = factory.writer_for('local', name)
        assert facts(local, writer) == {**route, 'timeout': 240.0, 'lab': True}
        assert factory.writer_for('local', name) is writer
    with pytest.raises(RuntimeError, match='cannot run provider'):
        factory.writer_for('deepinfra', 'openai/gpt-6-luna')

def test_the_process_environment_cannot_move_the_route(tmp_path, monkeypatch):
    for name, value in {'WRITER_ROUTE_HOSTS': 'anyhost', 'WRITER_ROUTE_MODEL_HOSTS': 'openai/gpt-6-luna=anyhost',
                        'WRITER_ROUTE_RETAINING': 'deepseek/deepseek-v4.1-flash-1017', 'WRITER_ROUTE_RPM': '',
                        'CARD_WRITER_MODEL': 'none', 'LAB_WRITER_MODELS': '', 'WRITER_ROUTE_URL': 'https://elsewhere.test',
                        'WRITER_ROUTE_KEY': 'other', 'LOCAL_WRITER_URL': 'https://elsewhere.test', 'LOCAL_WRITER_MODEL': 'x/y',
                        'WRITER_PROVIDER': 'stub'}.items():
        monkeypatch.setenv(name, value)
    local = configure(tmp_path)
    assert facts(local, job_writer(local, 'scene_plan')) == PRODUCTION
    assert facts(local, job_writer(local, 'card_write')) == CARD
    assert local.LocalWriter().api_key == KEY

def test_a_missing_key_refuses_every_routed_writer(tmp_path):
    local = configure(tmp_path, key='')
    from engine.core.providers import factory
    with pytest.raises(local.WriterRefused, match='WRITER_ROUTE_KEY is not set'):
        local.LocalWriter()
    with pytest.raises(local.WriterRefused, match='WRITER_ROUTE_KEY is not set'):
        factory.writer_for('local', 'openai/gpt-6-luna', lab=False)

def test_a_model_off_the_route_carries_no_credentials(local):
    stray = local.LocalWriter(model='vendor/other-model')
    assert (stray.api_key, stray.route_hosts, stray.wire_model) == ('', [], 'vendor/other-model')

def test_a_writer_address_of_your_own_writes_everything_with_its_model(tmp_path):
    local = configure(tmp_path, url='http://127.0.0.1:1234/v1', model='own/model', key='own-key')
    from engine.core.services import lab_writers
    writer = local.LocalWriter()
    assert (writer.base_url, writer.model, writer.api_key, writer.route_hosts) == (
        'http://127.0.0.1:1234/v1', 'own/model', 'own-key', [])
    assert lab_writers.card_default() == ''

def test_no_writer_address_refuses(tmp_path):
    local = configure(tmp_path, url='', model='', key='')
    from engine.core.config import ConfigError
    with pytest.raises(ConfigError, match='LOCAL_WRITER_URL'):
        local.LocalWriter()

def test_the_card_writer_is_paced_at_fifteen_a_minute(local):
    assert local._pace_budget('openai/gpt-6-luna') == 15
    assert local._pace_budget('deepseek/deepseek-v4.1-flash-1017') == 0

def answering(calls, served=None, status=200):
    def reply(request):
        body = json.loads(request.content)
        calls.append((str(request.url), request.headers.get('Authorization'), body))
        host = (served or {}).get(body['model'], {'deepseek/deepseek-v4.1-flash-1017': 'Krea', 'openai/gpt-6-luna': 'OpenAI'}[body['model']])
        if status != 200:
            return httpx.Response(status, json={'error': {'message': f'refused {KEY}'}})
        return httpx.Response(200, json={'provider': host, 'choices': [{'message': {'content': 'ready'}}]})
    return httpx.MockTransport(reply)

def test_the_setup_check_asks_both_models_through_their_own_hosts(local, monkeypatch):
    from server.readiness import writer_answers
    calls = []
    rows = writer_answers(ROUTER, 'deepseek/deepseek-v4.1-flash-1017', KEY, transport=answering(calls))
    assert [(row['wire'], row['ok'], row['host'], row['zdr']) for row in rows] == [
        ('deepseek/deepseek-v4.1-flash-1017', True, 'Krea', True), ('openai/gpt-6-luna', True, 'OpenAI', False)]
    assert [call[0] for call in calls] == [f'{ROUTER}/chat/completions'] * 2
    assert {call[1] for call in calls} == {f'Bearer {KEY}'}
    for (_, _, body), (job, kind) in zip(calls, (('scene_plan', 'scene_beats'), ('card_write', 'card_fields'))):
        engine_payload = sent(local, job_writer(local, job), kind, monkeypatch)['json']
        assert body['model'] == engine_payload['model']
        assert body['provider'] == engine_payload['provider']

def test_the_setup_check_reads_the_settings_it_tests_not_the_runtime(tmp_path):
    configure(tmp_path, key='')
    from server.readiness import writer_answers
    calls = []
    assert all(row['ok'] for row in writer_answers(ROUTER, '', KEY, transport=answering(calls)))
    assert len(calls) == 2

def test_the_setup_check_without_a_key_sends_nothing(local):
    from server.readiness import writer_answers
    calls = []
    rows = writer_answers(ROUTER, 'deepseek/deepseek-v4.1-flash-1017', '', transport=answering(calls))
    assert calls == [] and not any(row['ok'] for row in rows)
    assert all('WRITER_ROUTE_KEY is not set' in row['error'] for row in rows)

def test_the_setup_check_fails_a_refusal_without_echoing_the_key(local):
    from server.readiness import writer_answers
    rows = writer_answers(ROUTER, 'deepseek/deepseek-v4.1-flash-1017', KEY, transport=answering([], status=402))
    assert not any(row['ok'] for row in rows)
    assert all('HTTP 402' in row['error'] and KEY not in row['error'] for row in rows)

def test_the_setup_check_fails_a_host_outside_the_route(local):
    from server.readiness import writer_answers
    rows = writer_answers(ROUTER, 'deepseek/deepseek-v4.1-flash-1017', KEY,
                          transport=answering([], served={'deepseek/deepseek-v4.1-flash-1017': 'SomeOtherHost'}))
    assert [row['ok'] for row in rows] == [False, True]
    assert 'outside its hosts' in rows[0]['error']

def test_the_setup_check_on_your_own_address_asks_its_one_model(local):
    from server.readiness import writer_answers
    calls = []

    def reply(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': 'ready'}}]})
    rows = writer_answers('http://127.0.0.1:1234/v1', 'own/model', '', transport=httpx.MockTransport(reply))
    assert [(row['wire'], row['ok']) for row in rows] == [('own/model', True)]
    assert 'provider' not in calls[0]

def test_test_the_writer_passes_only_when_both_models_answer(local, monkeypatch):
    from installer import checks
    from server import readiness, routes
    settings = {'WRITER_URL': ROUTER, 'WRITER_MODEL': 'deepseek/deepseek-v4.1-flash-1017', 'WRITER_API_KEY': KEY}
    listing = {'data': [{'id': 'deepseek/deepseek-v4.1-flash-1017'}, {'id': 'openai/gpt-6-luna'}]}
    monkeypatch.setattr(routes.environment, 'load', lambda: dict(settings))
    monkeypatch.setattr(routes, 'get_json', lambda url, timeout, token: (listing, 0.1))
    monkeypatch.setattr(checks, 'get_json', lambda url, timeout, token: (listing, 0.1))
    calls = []
    real = readiness.writer_answers
    monkeypatch.setattr(readiness, 'writer_answers', lambda url, model, key: real(url, model, key, transport=answering(calls)))
    result = routes.probe_writer({})
    assert result['ok'] is True and result['error'] == ''
    assert [(row['wire'], row['host']) for row in result['answers']] == [
        ('deepseek/deepseek-v4.1-flash-1017', 'Krea'), ('openai/gpt-6-luna', 'OpenAI')]
    assert KEY not in json.dumps(result)
    listing['data'].pop()
    calls.clear()
    result = routes.probe_writer({})
    assert result['ok'] is False and 'openai/gpt-6-luna' in result['error'] and calls == []
    listing['data'].append({'id': 'openai/gpt-6-luna'})
    settings['WRITER_MODEL'] = 'vendor/other-model'
    listing['data'].append({'id': 'vendor/other-model'})
    result = routes.probe_writer({})
    assert result['ok'] is False and 'Clear the writer model' in result['error'] and calls == []

def studio_host(local, monkeypatch, *, model='deepseek/deepseek-v4.1-flash-1017', key=KEY, url=ROUTER,
                available=('deepseek/deepseek-v4.1-flash-1017', 'openai/gpt-6-luna')):
    import engine
    from server.studio_host import StudioHost
    built = []

    class Recorded:
        def __init__(self, **options):
            from engine.core import config
            self.options = options
            built.append((options, config.optional('WRITER_ROUTE_KEY'), config.optional('LOCAL_WRITER_MODEL')))

        async def write(self, kind, context):
            return {'options': self.options}

    monkeypatch.setattr(local, 'LocalWriter', Recorded)
    config = {'deepinfra_model': model, 'deepinfra_api_key': key, 'setup': {} if url == ROUTER else {'WRITER_URL': url}}
    host = SimpleNamespace(writing_configuration=lambda: config,
                           readiness=SimpleNamespace(snapshot=lambda: {'available_models': list(available)}))
    host.configure_writer = lambda u, m, k: StudioHost.configure_writer(host, u, m, k)
    held = engine.runtime()
    engine.configure(data_dir=held.data_dir, packages_dir=held.packages_dir, writer_url=ROUTER,
                     writer_model='', writer_key='')
    return host, config, built

def test_studio_writers_are_built_without_an_endpoint_so_the_route_decides(local, monkeypatch):
    from server.studio_host import LiveWriter
    host, config, built = studio_host(local, monkeypatch)
    asyncio.run(LiveWriter(host).write('scene_beats', {}))
    asyncio.run(LiveWriter(host, 'openai/gpt-6-luna', lab=False, timeout=240.0).write('card_fields', {}))
    asyncio.run(LiveWriter(host, 'deepseek/deepseek-v4.1-flash-1017', lab=True, timeout=240.0).write('scene_beats', {}))
    assert built == [({}, KEY, 'deepseek/deepseek-v4.1-flash-1017'),
                     ({'model': 'openai/gpt-6-luna', 'timeout': 240.0}, KEY, 'deepseek/deepseek-v4.1-flash-1017'),
                     ({'model': 'deepseek/deepseek-v4.1-flash-1017', 'timeout': 240.0, 'lab': True}, KEY, 'deepseek/deepseek-v4.1-flash-1017')]

def test_studio_refuses_a_writer_the_route_does_not_carry(local, monkeypatch):
    from server.studio_host import LiveWriter
    host, config, built = studio_host(local, monkeypatch, available=('vendor/other-model',))
    with pytest.raises(RuntimeError, match='does not carry'):
        asyncio.run(LiveWriter(host, 'vendor/other-model').write('scene_beats', {}))
    config['deepinfra_model'] = 'vendor/other-model'
    with pytest.raises(RuntimeError, match='Clear the writer model'):
        asyncio.run(LiveWriter(host).write('scene_beats', {}))
    config.update(deepinfra_model='deepseek/deepseek-v4.1-flash-1017', deepinfra_api_key='')
    with pytest.raises(RuntimeError, match='Reconnect'):
        asyncio.run(LiveWriter(host).write('scene_beats', {}))
    assert built == []

def test_studio_hands_the_engine_a_new_key_for_future_writers_only(local, monkeypatch):
    from server.studio_host import LiveWriter
    host, config, built = studio_host(local, monkeypatch)
    writer = LiveWriter(host)
    asyncio.run(writer.write('scene_beats', {}))
    config['deepinfra_api_key'] = 'synthetic-second-key'
    asyncio.run(writer.write('scene_beats', {}))
    asyncio.run(writer.write('scene_beats', {}))
    assert [row[1] for row in built] == [KEY, 'synthetic-second-key']

def test_studio_on_your_own_address_uses_its_model_and_key(local, monkeypatch):
    from server.studio_host import LiveWriter
    host, config, built = studio_host(local, monkeypatch, model='own/model', key='own-key',
                                      url='http://127.0.0.1:1234/v1', available=('own/model',))
    asyncio.run(LiveWriter(host).write('scene_beats', {}))
    from engine.core import config as engine_config
    assert built == [({}, '', 'own/model')]
    assert engine_config.optional('LOCAL_WRITER_KEY') == 'own-key'
    assert engine_config.optional('CARD_WRITER_MODEL') == ''


def test_the_set_writer_turns_thinking_off_and_the_card_writer_sends_no_switch(local):
    from engine.core.providers.local import _route_for
    assert _route_for(PRODUCTION['model'])['reasoning'] == {'enabled': False}
    assert _route_for('openai/gpt-6-luna')['reasoning'] is None

def test_a_malformed_thinking_entry_is_refused(local, monkeypatch):
    from engine.core import config
    from engine.core.providers.local import WriterRefused, _route_for
    monkeypatch.setitem(config.ROUTE, 'WRITER_ROUTE_REASONING', f"{PRODUCTION['model']}=maybe")
    with pytest.raises(WriterRefused, match='WRITER_ROUTE_REASONING'):
        _route_for(PRODUCTION['model'])

def test_a_writer_model_saved_by_an_older_release_follows_todays_default_on_openrouter():
    from server.readiness import validate_saved_configuration, _defaults
    saved = {**_defaults(), 'schema': 1, 'revision': 3, 'deepinfra_api_key': KEY,
             'deepinfra_model': 'deepseek/deepseek-v4-flash', 'setup': {}}
    assert validate_saved_configuration(saved)['deepinfra_model'] == 'deepseek/deepseek-v4.1-flash-1017'
    saved['setup'] = {'WRITER_URL': 'https://openrouter.ai/api/v1/'}
    assert validate_saved_configuration(saved)['deepinfra_model'] == 'deepseek/deepseek-v4.1-flash-1017'
    saved['deepinfra_model'] = ''
    assert validate_saved_configuration(saved)['deepinfra_model'] == ''
    saved.update(deepinfra_model='my-model', setup={'WRITER_URL': 'https://writer.example/v1'})
    assert validate_saved_configuration(saved)['deepinfra_model'] == 'my-model'
    saved.update(deepinfra_model='studio/OtherModel', setup={})
    assert validate_saved_configuration(saved)['deepinfra_model'] == 'studio/OtherModel'
    saved.update(deepinfra_model='deepseek/deepseek-v4-flash', setup={'WRITER_URL': 'https://writer.example/v1'})
    assert validate_saved_configuration(saved)['deepinfra_model'] == 'deepseek/deepseek-v4-flash'
