from __future__ import annotations
import json
import os
from pathlib import Path
ENV_COMFY_URL = 'COMFYUI_URL'
ENV_COMFY_TOKEN = 'COMFYUI_TOKEN'
ENV_RENDER_PROVIDER = 'RENDER_PROVIDER'
ENV_RECIPE_DEFAULT = 'CASTDEN_RECIPE_DEFAULT'
USER_AGENT = 'castden-pipeline/0.3'

def _default_recipe_from_bank() -> str:
    from engine import runtime
    path = runtime().packages_dir / 'rpg' / 'recipes.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        shortlist = data['catalog_shortlist']
        recipe_id = str(shortlist[0]).strip()
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f'{path} must define a non-empty catalog_shortlist') from exc
    if not recipe_id:
        raise RuntimeError(f'{path} catalog_shortlist[0] is empty')
    return recipe_id
DEFAULT_RECIPE_ID = _default_recipe_from_bank()
DEFAULT_WIDTH = 1024
DEFAULT_HEIGHT = 1360
DEFAULT_SEED = 1
DEFAULT_TIMEOUT = 1800

class PipelineError(RuntimeError):
    pass

class ComfyNotConfigured(PipelineError):
    pass

class RecipeNotFound(PipelineError):
    pass

class RenderFailed(PipelineError):
    pass

def resolve_comfy_url(explicit: str | None=None) -> str:
    url = (explicit or __import__('engine').runtime().comfy_url or '').strip().rstrip('/')
    if not url:
        raise ComfyNotConfigured(f'no ComfyUI URL — pass one explicitly or set {ENV_COMFY_URL}; complete setup')
    if not url.startswith(('http://', 'https://')):
        raise ComfyNotConfigured('ComfyUI needs an HTTP or HTTPS address. Reconnect in setup.')
    return url

def resolve_comfy_token(explicit: str | None=None) -> str | None:
    return (explicit or __import__('engine').runtime().comfy_token or '').strip() or None

def http_headers(token: str | None=None) -> dict[str, str]:
    headers = {'User-Agent': USER_AGENT}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    return headers

def ws_headers(token: str | None=None) -> list[str]:
    return [f'{key}: {value}' for key, value in http_headers(token).items()]

def resolve_recipe_id(explicit: str | None=None) -> str:
    return (explicit or '').strip() or _default_recipe_from_bank()
