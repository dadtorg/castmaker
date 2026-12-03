from __future__ import annotations
import os
from typing import Any
from .config import ConfigError
def _catalog_shortlist() -> tuple[str, ...]:
    from engine.rendering.recipes import _bank_document, bank_paths
    return tuple(dict.fromkeys((str(rid) for bank in bank_paths() for rid in _bank_document(bank).get('catalog_shortlist') or [])))

class RecipeBankError(ConfigError):
    pass

def active_provider() -> str:
    return 'comfy'

def uses_comfy_bank(provider: str | None=None) -> bool:
    return (provider or active_provider()) == 'comfy'

def is_routing(provider: str | None=None) -> bool:
    return (provider or active_provider()) == 'auto'

def owner_of(recipe_id: str) -> str | None:
    rid = (recipe_id or '').strip()
    if not rid:
        return None
    from . import recipes
    try:
        recipes.get(rid)
        return 'replicate'
    except Exception:
        pass
    try:
        _require_comfy_id(rid)
        return 'comfy'
    except Exception:
        return None

def _merged_listing() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    errors: list[str] = []
    default_id = ''
    try:
        rep = _replicate_listing(bank_label='replicate')
        default_id = rep['default_id']
        items += [{**r, 'provider': 'replicate'} for r in rep['items']]
    except Exception as exc:
        errors.append(f'replicate: {exc}')
    try:
        comfy = _comfy_listing()
        seen = {r['id'] for r in items}
        for r in comfy['items']:
            if r['id'] in seen:
                errors.append(f"duplicate recipe id {r['id']!r} — using the Replicate one")
                continue
            items.append({**r, 'provider': 'comfy'})
        if not default_id:
            default_id = comfy['default_id']
    except Exception as exc:
        errors.append(f'comfy: {exc}')
    engines, engines_missing = _engine_flags()
    out: dict[str, Any] = {'default_id': default_id, 'items': items, 'bank': 'auto', 'shortlist_only': True, 'engines': engines, 'engines_missing': engines_missing}
    if errors:
        out['error'] = '; '.join(errors)[:300]
    if not engines.get('comfy') and any((i.get('provider') == 'comfy' for i in items)):
        hint = "Comfy recipes listed but COMFYUI_URL is empty — connect a renderer in setup. Until then the UI shows 'not configured'."
        out['error'] = f"{out['error']}; {hint}" if out.get('error') else hint
    return out

def _engine_flags() -> tuple[dict[str, bool], dict[str, list[str]]]:
    rep_ok = bool(os.environ.get('REPLICATE_API_TOKEN', '').strip())
    url_ok = bool(os.environ.get('COMFYUI_URL', '').strip())
    engines = {'replicate': rep_ok, 'comfy': url_ok}
    missing: dict[str, list[str]] = {}
    if not rep_ok:
        missing['replicate'] = ['REPLICATE_API_TOKEN']
    if not url_ok:
        missing['comfy'] = ['COMFYUI_URL']
    return (engines, missing)

def listing() -> dict[str, Any]:
    provider = active_provider()
    try:
        if is_routing(provider):
            return _merged_listing()
        if uses_comfy_bank(provider):
            return _comfy_listing()
        return _replicate_listing(bank_label='replicate' if provider == 'replicate' else 'stub')
    except Exception as exc:
        return {'default_id': '', 'items': [], 'bank': 'comfy' if uses_comfy_bank(provider) else 'replicate', 'error': str(exc)[:200]}

def validate_id(recipe_id: str) -> str:
    rid = (recipe_id or '').strip()
    if not rid:
        raise RecipeBankError('recipe_id is empty')
    if is_routing():
        if owner_of(rid) is None:
            raise RecipeBankError(f'Unknown recipe id {rid!r} — not in the Replicate or the Comfy bank.')
        return rid
    if uses_comfy_bank():
        _require_comfy_id(rid)
        return rid
    from . import recipes
    try:
        recipes.get(rid)
    except recipes.RecipeError as exc:
        raise RecipeBankError(str(exc)) from exc
    return rid

def is_reference_recipe(recipe_id: str, conn=None) -> bool:
    rid = str(recipe_id or '').strip()
    if not rid:
        return False
    if conn is not None:
        from .services import minted_recipes
        minted = minted_recipes.get(conn, rid)
        if minted is not None:
            rid = minted['base_recipe_id']
    try:
        recipe = get_recipe(rid)
        from engine.rendering.recipes import reference_source
    except Exception:
        return False
    return bool(reference_source(recipe))

def _pack_wall_applies() -> bool:
    return uses_comfy_bank() or is_routing()

def _minted_for_pack(conn, gid: str, recipe_id: str) -> bool:
    from .services import minted_recipes
    if not minted_recipes.is_minted(recipe_id):
        return False
    if conn is None:
        raise RecipeBankError(f'Recipe {recipe_id!r} is a minted recipe, and this check was not given the catalogue to look it up in.')
    found = minted_recipes.get(conn, recipe_id)
    if found is None:
        raise RecipeBankError(f'Unknown recipe id {recipe_id!r}: no recipe was minted under it.')
    if found['genre'] != gid:
        raise RecipeBankError(f"Recipe {recipe_id!r} was minted in the {found['genre']!r} setting and is not offered by the {gid!r} setting.")
    if found['archived']:
        raise RecipeBankError(f"Recipe {recipe_id!r} ({found['label']}) is archived; pick another recipe.")
    return True

def validate_for_pack(gid: str, recipe_id: str, conn=None) -> str:
    rid = (recipe_id or '').strip()
    if _minted_for_pack(conn, gid, rid):
        return rid
    rid = validate_id(recipe_id)
    from . import genres
    if _pack_wall_applies() and (not genres.owns_recipe(gid, rid)):
        offered = ', '.join(sorted(genres.offered_recipes(gid))) or 'none'
        raise RecipeBankError(f'Recipe {rid!r} is not offered by the {gid!r} setting. Its records render only on its own recipes: {offered}.')
    return rid

def validate_pins_for_pack(gid: str, *pins: str | None, conn=None) -> None:
    from . import genres
    if not _pack_wall_applies():
        return
    for pin in pins:
        rid = str(pin or '').strip()
        if rid and _minted_for_pack(conn, gid, rid):
            continue
        if rid and (not genres.owns_recipe(gid, rid)):
            offered = ', '.join(sorted(genres.offered_recipes(gid))) or 'none'
            raise RecipeBankError(f'Recipe {rid!r} is not offered by the {gid!r} setting. Its records render only on its own recipes: {offered}.')

def _replicate_listing(*, bank_label: str) -> dict[str, Any]:
    from . import recipes
    return {'default_id': recipes.default_recipe_id(), 'items': [r for r in recipes.listing() if r['enabled']], 'bank': bank_label}

def _pack_recipe_ids() -> frozenset[str]:
    try:
        from . import genres
        out: set[str] = set()
        for gid in genres.ids():
            render = genres.pack(gid)
            out.update((str(r) for r in render.get('recipes') or []))
            out.update((str(v) for v in (render.get('default_recipe_by_kind') or {}).values()))
        return frozenset((i for i in out if i.strip()))
    except Exception:
        return frozenset()

def _pack_defined() -> dict[str, dict]:
    try:
        from . import genres
        return genres.all_recipe_defs()
    except Exception:
        return {}

def get_recipe(recipe_id: str) -> dict[str, Any]:
    from . import genres
    rid = str(recipe_id or '').strip()
    if not rid:
        raise RecipeBankError('recipe_id is empty')
    owner, _local = genres.split_recipe_id(rid)
    if owner is not None:
        found = _pack_defined().get(rid)
        if found is None:
            raise RecipeBankError(f"Unknown recipe id {rid!r} — {owner!r} defines no such recipe. A namespaced id resolves only against that pack's own render.recipe_defs; nothing falls back to the shipped bank.")
        return found
    pipeline = _load_pipeline()
    try:
        return pipeline.get_recipe(None, rid)
    except Exception as exc:
        raise RecipeBankError(str(exc)) from exc

def _comfy_listing() -> dict[str, Any]:
    pipeline = _load_pipeline()
    default_id = pipeline.resolve_recipe_id()
    by_id: dict[str, dict[str, Any]] = {}
    for entry in pipeline.load_recipes():
        rid = str(entry.get('id') or '').strip()
        if not rid:
            continue
        if rid not in _catalog_shortlist() and rid not in _pack_recipe_ids():
            continue
        if not bool(entry.get('enabled', True)):
            continue
        label = str(entry.get('label') or entry.get('name') or rid)
        if label.startswith('recipe:'):
            label = label[len('recipe:'):]
        by_id[rid] = {'id': rid, 'label': label, 'enabled': True, 'unmeasured': False}
    items: list[dict[str, Any]] = []
    for rid in _catalog_shortlist():
        if rid in by_id:
            items.append(by_id.pop(rid))
    items.extend(by_id.values())
    for rid, definition in sorted(_pack_defined().items()):
        if rid in {i['id'] for i in items}:
            continue
        label = str(definition.get('label') or definition.get('name') or rid)
        if label.startswith('recipe:'):
            label = label[len('recipe:'):]
        items.append({'id': rid, 'label': f'UNMEASURED · {label}', 'enabled': True, 'unmeasured': True})
    if not items:
        raise RecipeBankError('Comfy catalog shortlist is empty — mark recipes with "catalog": true in the theme recipe bank')
    if default_id not in {r['id'] for r in items}:
        default_id = items[0]['id']
    get_recipe(default_id)
    return {'default_id': default_id, 'items': items, 'bank': 'comfy', 'shortlist_only': True}

def _require_comfy_id(recipe_id: str) -> None:
    get_recipe(recipe_id)

def _load_pipeline():
    from engine import rendering as pipeline
    if not hasattr(pipeline, 'get_recipe'):
        raise RecipeBankError('The render library is incomplete. Run setup to repair it.')
    return pipeline
