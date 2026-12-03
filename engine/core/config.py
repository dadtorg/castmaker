""""""
import contextvars
import os
from contextlib import contextmanager
from pathlib import Path
from engine import runtime
REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / 'server'

ROUTER_URL = 'https://openrouter.ai/api/v1'
PRODUCTION_MODEL = 'deepseek/deepseek-v4.1-flash-1017'
PRODUCTION_WIRE = 'deepseek/deepseek-v4.1-flash-1017'
CARD_MODEL = 'openai/gpt-6-luna'

ROUTE = {
    'WRITER_PROVIDER': 'local',
    'LOCAL_WRITER_MODEL': PRODUCTION_MODEL,
    'WRITER_ROUTE_MODELS': f'{PRODUCTION_MODEL}={PRODUCTION_WIRE},{CARD_MODEL}={CARD_MODEL}',
    'WRITER_ROUTE_HOSTS': 'krea,nebius,coreweave',
    'WRITER_ROUTE_MODEL_HOSTS': f'{CARD_MODEL}=openai',
    'WRITER_ROUTE_RETAINING': CARD_MODEL,
    'WRITER_ROUTE_RPM': f'{CARD_MODEL}=15',
    'WRITER_ROUTE_REASONING': f'{PRODUCTION_MODEL}=off',
    'CARD_WRITER_MODEL': f'local:{CARD_MODEL}',
    'LAB_WRITER_MODELS': f'local:{CARD_MODEL}',
}

ROUTE_DEFAULTS = {
    'LOCAL_WRITER_TIMEOUT': '60',
    'LOCAL_WRITER_RETRIES': '3',
    'LOCAL_WRITER_MAX_TOKENS': '16384',
}

WRITER_NAMES = frozenset(ROUTE) | {
    'LOCAL_WRITER_URL', 'LOCAL_WRITER_KEY', 'WRITER_ROUTE_URL', 'WRITER_ROUTE_KEY'}

_CONNECTION: contextvars.ContextVar = contextvars.ContextVar('castmaker_writer_connection', default=None)

class ConfigError(RuntimeError):
    pass

def on_router(url: str) -> bool:
    """"""
    return (url or '').strip().rstrip('/') == ROUTER_URL

def route_models() -> dict[str, str]:
    """"""
    pairs = (item.partition('=') for item in ROUTE['WRITER_ROUTE_MODELS'].split(','))
    return {name: wire for name, _, wire in pairs}

def route_name(model: str) -> str:
    """"""
    for name, wire in route_models().items():
        if model in (name, wire):
            return name
    return ''

def writer_names(url: str, model: str, key: str) -> dict[str, str]:
    """"""
    url = (url or '').strip().rstrip('/')
    if not url:
        return {name: '' for name in WRITER_NAMES}
    if on_router(url):
        return {**ROUTE, 'LOCAL_WRITER_URL': ROUTER_URL, 'LOCAL_WRITER_KEY': '',
                'WRITER_ROUTE_URL': ROUTER_URL, 'WRITER_ROUTE_KEY': key or ''}
    names = {name: '' for name in WRITER_NAMES}
    names.update({'WRITER_PROVIDER': 'local', 'LOCAL_WRITER_URL': url,
                  'LOCAL_WRITER_MODEL': model or '', 'LOCAL_WRITER_KEY': key or ''})
    return names

@contextmanager
def writer_connection(url: str, model: str, key: str):
    """"""
    token = _CONNECTION.set((writer_names(url, model, key), on_router(url)))
    try:
        yield
    finally:
        _CONNECTION.reset(token)

def optional(name, default=''):
    settings = runtime()
    held = _CONNECTION.get()
    if held is None:
        held = (writer_names(settings.writer_url, settings.writer_model, settings.writer_key),
                on_router(settings.writer_url))
    names, routed = held
    if name in names:
        return names[name] or default
    if routed and name in ROUTE_DEFAULTS:
        return (os.environ.get(name) or '').strip() or ROUTE_DEFAULTS[name]
    explicit = {'COMFYUI_URL': settings.comfy_url, 'COMFYUI_TOKEN': settings.comfy_token, 'RENDER_PROVIDER': 'comfy'}
    if name in explicit:
        return explicit[name] or default
    return (os.environ.get(name) or '').strip() or default

def require(name, *, hint=''):
    value = optional(name)
    if not value:
        raise ConfigError(f'{name} is not configured. Complete setup. {hint}'.strip())
    return value

def flag(name, default=False):
    value = optional(name)
    return value.lower() in ('1', 'true', 'yes', 'on') if value else default

def comfy_endpoint():
    settings = runtime()
    return settings.comfy_endpoint() if settings.comfy_endpoint else (settings.comfy_url, settings.comfy_token)
