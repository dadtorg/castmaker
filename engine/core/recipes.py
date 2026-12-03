from __future__ import annotations
import json
import threading
from pathlib import Path
from typing import Any
from .config import SERVER_DIR, ConfigError
RECIPES_PATH = SERVER_DIR / 'recipes.json'
_lock = threading.Lock()
_cache: dict[str, Any] | None = None
_cache_mtime: float | None = None

class RecipeError(ConfigError):
    pass

def _validate(bank: dict[str, Any], path: Path) -> dict[str, Any]:
    recipes = bank.get('recipes')
    if not isinstance(recipes, list) or not recipes:
        raise RecipeError(f'{path}: `recipes` must be a non-empty list.')
    by_id: dict[str, dict[str, Any]] = {}
    for entry in recipes:
        rid = str(entry.get('id') or '').strip()
        if not rid:
            raise RecipeError(f'{path}: every recipe needs a non-empty `id`.')
        if rid in by_id:
            raise RecipeError(f'{path}: duplicate recipe id {rid!r}.')
        lora = entry.get('custom_lora') or {}
        weights = lora.get('extra_lora_weights') or []
        scales = lora.get('extra_lora_scale') or []
        if len(weights) != len(scales):
            raise RecipeError(f'{path}: recipe {rid!r} has {len(weights)} extra_lora_weights but {len(scales)} extra_lora_scale — they must pair up.')
        if lora.get('lora_weights') and lora.get('lora_scale') is None:
            raise RecipeError(f'{path}: recipe {rid!r} has a primary LoRA with no scale.')
        by_id[rid] = entry
    default_id = str(bank.get('default_recipe_id') or '').strip()
    if not default_id:
        raise RecipeError(f'{path}: `default_recipe_id` is required.')
    if default_id not in by_id:
        raise RecipeError(f'{path}: default_recipe_id {default_id!r} is not one of {sorted(by_id)}.')
    enforced = bank.get('enforced') or {}
    if not isinstance(enforced, dict):
        raise RecipeError(f'{path}: `enforced` must be an object.')
    return {'by_id': by_id, 'default_id': default_id, 'enforced': enforced}

def load(path: Path=RECIPES_PATH) -> dict[str, Any]:
    global _cache, _cache_mtime
    if not path.is_file():
        raise RecipeError(f'{path} not found — the Replicate provider needs a recipe bank.')
    mtime = path.stat().st_mtime
    with _lock:
        if _cache is None or _cache_mtime != mtime:
            try:
                raw = json.loads(path.read_text(encoding='utf-8'))
            except json.JSONDecodeError as exc:
                raise RecipeError(f'{path} is not valid JSON: {exc}') from exc
            _cache = _validate(raw, path)
            _cache_mtime = mtime
        return _cache

def default_recipe_id() -> str:
    return load()['default_id']

def get(recipe_id: str | None=None) -> dict[str, Any]:
    bank = load()
    rid = (recipe_id or '').strip() or bank['default_id']
    recipe = bank['by_id'].get(rid)
    if recipe is None:
        raise RecipeError(f"Unknown recipe id {rid!r} — recipes.json has {sorted(bank['by_id'])}.")
    return recipe

def listing() -> list[dict[str, str]]:
    bank = load()
    return [{'id': rid, 'label': str(entry.get('label') or rid), 'enabled': bool(entry.get('enabled', True))} for rid, entry in bank['by_id'].items()]

def compose_prompt(recipe: dict[str, Any], body: str) -> str:
    parts = [str(recipe.get('prompt_prefix') or ''), body or '', str(recipe.get('prompt_suffix') or '')]
    return ' '.join((p.strip() for p in parts if p.strip())).replace('\n', ' ')

def build_input(recipe: dict[str, Any], prompt: str, negative: str, aspect_ratio: str, seed: int) -> dict[str, Any]:
    bank = load()
    params = {k: v for k, v in (recipe.get('params') or {}).items() if v is not None}
    payload: dict[str, Any] = {'prompt': compose_prompt(recipe, prompt), **params, 'aspect_ratio': aspect_ratio, **bank['enforced'], 'seed': seed}
    if recipe.get('send_negative_prompt', True) and negative.strip():
        payload['negative_prompt'] = negative.strip()
    lora = recipe.get('custom_lora') or {}
    if lora.get('lora_weights'):
        payload['lora_weights'] = lora['lora_weights']
        payload['lora_scale'] = lora.get('lora_scale', 1.0)
    extras = lora.get('extra_lora_weights') or []
    if extras:
        payload['extra_lora_weights'] = list(extras)
        payload['extra_lora_scale'] = list(lora.get('extra_lora_scale') or [])
    return payload
