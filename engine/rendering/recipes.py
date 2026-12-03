from __future__ import annotations
import json
from pathlib import Path
from typing import Any
from .config import PipelineError, RecipeNotFound
import functools
from collections.abc import Mapping
from engine import runtime
_PACKAGE_ROOT = runtime().packages_dir / 'rpg'
DEFAULT_RECIPES_PATH = _PACKAGE_ROOT / 'recipes.json'
DEFAULT_PROMPTS_PATH = _PACKAGE_ROOT / 'prompts.example.json'
MULTIPASS_DEFAULTS: dict[str, dict[str, Any]] = {'pass1': {'sampler': 'exponential/res_2s', 'scheduler': 'beta', 'steps': 8, 'denoise': 1.0}, 'pass2': {'sampler': 'multistep/deis_3m', 'scheduler': 'bong_tangent', 'steps': 6, 'denoise': 0.35}, 'detailer': {'bbox': 'bbox/face_yolov8m.pt', 'sampler': 'res_2s', 'scheduler': 'beta', 'steps': 16, 'denoise': 0.3, 'guide_size': 768, 'max_size': 1280, 'crop_factor': 3.0, 'feather': 6, 'threshold': 0.5, 'dilation': 10, 'drop_size': 10, 'cycle': 1, 'noise_mask_feather': 20, 'force_inpaint': True, 'prompt': 'natural skin texture, visible pores, fine vellus hair, realistic eyes with catchlights, sharp individual eyelashes, subtle skin imperfections, soft natural light on the face, no plastic skin, photorealistic'}, 'upscale': {'model': '4x-UltraSharp.pth', 'by': 1.5, 'sampler': 'res_2s', 'scheduler': 'beta', 'steps': 18, 'denoise': 0.2, 'mode': 'Linear', 'tile': 1024, 'mask_blur': 12, 'padding': 48, 'seam_fix': 'Half Tile', 'seam_fix_denoise': 0.25, 'seam_fix_width': 64, 'seam_fix_mask_blur': 8, 'seam_fix_padding': 32, 'tiled_decode': True}, 'grain': {'intensity': 0.025, 'saturation_mix': 0.4}}
PROMPT_WEIGHT_DEFAULTS: dict[str, Any] = {'strength': 1.0, 'suppress_weight': -1.0, 'suppress': [], 'emphasize': {}}
_LIST_KEYS = ('recipes', 'prompts', 'items')

def _load_list(path: str | Path, what: str) -> list[dict[str, Any]]:
    file = Path(path)
    try:
        raw = file.read_text(encoding='utf-8')
    except OSError as exc:
        raise PipelineError(f'cannot read {what} file {file}: {exc}') from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PipelineError(f'{file} is not valid JSON: {exc}') from exc
    items: Any = None
    if isinstance(data, list):
        items = data
    elif isinstance(data, dict):
        for key in _LIST_KEYS:
            if isinstance(data.get(key), list):
                items = data[key]
                break
        if items is None:
            items = next((v for v in data.values() if isinstance(v, list)), None)
    if items is None:
        raise PipelineError(f'{file} contains no {what} list')
    malformed = [i for i in items if not isinstance(i, dict) or not i.get('id')]
    if malformed:
        raise PipelineError(f"{file}: every {what} must be an object with an 'id' ({len(malformed)} of {len(items)} are not)")
    return list(items)

def bank_paths() -> tuple[Path, ...]:
    """"""
    paths = [DEFAULT_RECIPES_PATH]
    for root in runtime().additional_packages_dirs:
        for child in sorted(Path(root).iterdir()):
            if (child / 'recipes.json').is_file():
                paths.append(child / 'recipes.json')
    return tuple(paths)

@functools.lru_cache(maxsize=16)
def _bank_file(path: str, mtime_ns: int, size: int) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding='utf-8'))

def _bank_document(path: Path) -> dict[str, Any]:
    stamp = path.stat()
    return _bank_file(str(path), stamp.st_mtime_ns, stamp.st_size)

def load_recipes(path: str | Path | None=None) -> list[dict[str, Any]]:
    if path:
        return _load_list(path, 'recipe')
    rows: list[dict[str, Any]] = []
    owner: dict[str, Path] = {}
    for bank in bank_paths():
        for recipe in _load_list(bank, 'recipe'):
            if recipe['id'] in owner:
                raise PipelineError(f"recipe {recipe['id']!r} is defined by two themes ({owner[recipe['id']].parent.name} and {bank.parent.name}); remove one of them")
            owner[recipe['id']] = bank
            rows.append(recipe)
    return rows

def bank_owner(recipe_id: str) -> str:
    """"""
    for bank in bank_paths():
        if any(isinstance(r, dict) and r.get('id') == recipe_id for r in _bank_document(bank).get('recipes') or []):
            return bank.parent.name
    return ''

class _BankRoutes(Mapping):
    """"""

    def __init__(self, key: str) -> None:
        self._key = key

    def _table(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for bank in bank_paths():
            out.update(_bank_document(bank).get(self._key) or {})
        return out

    def __getitem__(self, recipe_id: str) -> str:
        return self._table()[recipe_id]

    def __iter__(self):
        return iter(self._table())

    def __len__(self) -> int:
        return len(self._table())

def load_prompts(path: str | Path | None=None) -> list[dict[str, Any]]:
    return _load_list(path or DEFAULT_PROMPTS_PATH, 'prompt')
RECIPE_NAMESPACE_SEP = '/'

def get_recipe(recipes: list[dict[str, Any]] | None, recipe_id: str) -> dict[str, Any]:
    items = load_recipes() if recipes is None else recipes
    if recipe_id:
        for recipe in items:
            if recipe.get('id') == recipe_id:
                return recipe
    if RECIPE_NAMESPACE_SEP in str(recipe_id or ''):
        raise RecipeNotFound(f'{recipe_id!r} is a PACK-NAMESPACED recipe id and this bank holds only the recipes shipped in {DEFAULT_RECIPES_PATH.name}. Resolve it through the theme that defines it.')
    known = ', '.join(sorted((str(r.get('id')) for r in items)))
    raise RecipeNotFound(f'no recipe {recipe_id!r} — available: {known}')

def enabled_recipes(recipes: list[dict[str, Any]] | None=None) -> list[dict[str, Any]]:
    items = load_recipes() if recipes is None else recipes
    return [r for r in items if r.get('enabled')]
ARCHIVED_KEY = '_archived'

def is_archived(recipe: dict[str, Any] | None) -> bool:
    return isinstance(recipe, dict) and ARCHIVED_KEY in recipe

def archived_ids(recipes: list[dict[str, Any]] | None=None) -> set[str]:
    items = load_recipes() if recipes is None else recipes
    return {str(r.get('id')) for r in items if is_archived(r)}
REFERENCE_SOURCES = frozenset({'cast_face', 'set_anchor', 'cast_donor'})

def reference_source(recipe: dict[str, Any] | None) -> str:
    if not isinstance(recipe, dict):
        return ''
    ref = recipe.get('reference')
    if not isinstance(ref, dict):
        return ''
    return str(ref.get('source') or '').strip()

def declares_face_edit(recipe: dict[str, Any] | None) -> bool:
    return isinstance(recipe, dict) and isinstance(recipe.get('face_edit'), dict)

def carries_no_suppression(recipe: dict[str, Any] | None) -> bool:
    if not isinstance(recipe, dict) or recipe.get('cfg') is None:
        return False
    return float(recipe['cfg']) > 1.0

def compose_prompt(recipe: dict[str, Any], body: str) -> str:
    parts = [str(recipe.get('prompt_prefix') or ''), body or '', str(recipe.get('prompt_suffix') or ''), str(recipe.get('trigger') or '')]
    return ', '.join((p for p in (part.strip().strip(',').strip() for part in parts) if p))

def resolve_stage(recipe: dict[str, Any], key: str, default_on: bool=True) -> dict[str, Any] | None:
    base = dict(MULTIPASS_DEFAULTS.get(key, {}))
    value = recipe.get(key)
    if value is False:
        return None
    if value is None:
        return base if default_on else None
    if value is True:
        return base
    if isinstance(value, dict):
        if value.get('enabled') is False:
            return None
        base.update({k: v for k, v in value.items() if k != 'enabled'})
        return base
    return None
COMPOSE_AT_DEFAULTS: dict[str, object] = {'megapixels': 1.0, 'fraction': 0.35, 'upscale_method': 'bicubic', 'floor': 0.9}

def resolve_compose_at(recipe: dict[str, Any], width: int, height: int, steps: int) -> dict[str, Any] | None:
    value = recipe.get('compose_at')
    if value is None or value is False:
        return None
    base = dict(COMPOSE_AT_DEFAULTS)
    if isinstance(value, dict):
        if value.get('enabled') is False:
            return None
        base.update({k: v for k, v in value.items() if k != 'enabled'})
    elif value is not True:
        return None
    try:
        w, h, n = (int(width), int(height), int(steps))
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0 or n < 2:
        return None
    target = float(base['megapixels']) * 1000000.0
    if target <= 0 or w * h <= target:
        return None
    scale = (target / float(w * h)) ** 0.5
    if scale > float(base.get('floor', 0.9)):
        return None

    def snap(px: int) -> int:
        return max(256, int(round(px * scale / 16.0)) * 16)
    switch_at = base.get('switch_at')
    if switch_at is None:
        switch_at = max(1, int(round(n * float(base['fraction']))))
    switch_at = int(switch_at)
    if not 0 < switch_at < n:
        raise PipelineError(f"recipe {recipe.get('id')!r}: compose_at.switch_at must be between 1 and steps-1 ({n - 1}), got {switch_at}. At 0 or {n} one half of the split never runs and the recipe is a plain render at the wrong size under a misleading name.")
    return {'width': snap(w), 'height': snap(h), 'switch_at': switch_at, 'upscale_method': str(base['upscale_method'])}

def resolve_prompt_weight(recipe: dict[str, Any], negative: str='') -> dict[str, Any] | None:
    value = recipe.get('prompt_weight')
    if value is None or value is False:
        return None
    base = dict(PROMPT_WEIGHT_DEFAULTS)
    if isinstance(value, dict):
        if value.get('enabled') is False:
            return None
        base.update({k: v for k, v in value.items() if k != 'enabled'})
    elif value is not True:
        return None
    suppress = [str(t).strip() for t in base.get('suppress') or [] if str(t).strip()]
    if not suppress:
        suppress = [t.strip() for t in str(negative or '').split(',') if t.strip()]
    base['suppress'] = suppress
    emphasize = base.get('emphasize') or {}
    base['emphasize'] = {str(k).strip(): float(v) for k, v in (emphasize.items() if isinstance(emphasize, dict) else []) if str(k).strip()}
    return base

def weighted_prompt_text(body: str, config: dict[str, Any]) -> str:
    parts = [body or '']
    weight = float(config.get('suppress_weight', -1.0))
    parts += [f'({term}:{weight:g})' for term in config.get('suppress') or []]
    parts += [f'({term}:{value:g})' for term, value in (config.get('emphasize') or {}).items()]
    return ', '.join((p for p in (part.strip().strip(',').strip() for part in parts) if p))

WIDE_RECIPE: Mapping[str, str] = _BankRoutes('wide_recipe')
THUMB_RECIPE: Mapping[str, str] = _BankRoutes('thumb_recipe')

def thumb_recipe(recipe_id: str, thumb: bool) -> str:
    if not thumb:
        return recipe_id
    return THUMB_RECIPE.get(recipe_id, recipe_id)

def routes_thumb(recipe_id: str) -> bool:
    return recipe_id in THUMB_RECIPE

def resolve_recipe(recipe_id: str, width: int, height: int, *, thumb: bool=False) -> str:
    return thumb_recipe(wide_recipe(recipe_id, width, height), thumb)

def wide_recipe(recipe_id: str, width: int, height: int) -> str:
    try:
        w, h = (int(width or 0), int(height or 0))
    except (TypeError, ValueError):
        return recipe_id
    if w <= h:
        return recipe_id
    return WIDE_RECIPE.get(recipe_id, recipe_id)
