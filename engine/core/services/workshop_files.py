from __future__ import annotations
import json
import sqlite3
import urllib.request
from pathlib import Path
from typing import Any, Callable
from engine import runtime
from engine.rendering import recipes as bank_recipes
from engine.rendering.config import http_headers
from engine.rendering.graph import DEFAULTS
from engine.rendering.transport import open_request
from .. import genres
from ..db import now_iso
from . import app_settings, pack_weights
INVENTORY_SETTING = 'workshop.inventory'
FETCH_TIMEOUT = 5
MAX_ANSWER = 4000000
LOADERS: tuple[tuple[str, str, str], ...] = (('loras', 'LoraLoaderModelOnly', 'lora_name'), ('models', 'UNETLoader', 'unet_name'), ('samplers', 'KSampler', 'sampler_name'), ('schedulers', 'KSampler', 'scheduler'))
LISTS = ('loras', 'models', 'samplers', 'schedulers')
_DRIVE_FOLDERS = {'loras': ('loras/',), 'models': ('diffusion_models/', 'unet/')}

def basename(name: str) -> str:
    return str(name or '').rsplit('/', 1)[-1]

def _options(declaration: Any) -> list:
    if not isinstance(declaration, (list, tuple)) or not declaration:
        return []
    head = declaration[0]
    if isinstance(head, list):
        return head
    if head == 'COMBO':
        extra = declaration[1] if len(declaration) > 1 else None
        options = extra.get('options') if isinstance(extra, dict) else None
        return options if isinstance(options, list) else []
    return []

def parse(node_class: str, field: str, info: Any) -> list[str]:
    node = (info or {}).get(node_class) if isinstance(info, dict) else None
    spec = (node or {}).get('input') or {}
    declaration = (spec.get('required') or {}).get(field) or (spec.get('optional') or {}).get(field)
    return sorted({str(name) for name in _options(declaration) if str(name).strip()})

def _get_json(url: str, token: str | None, timeout: float) -> dict:
    request = urllib.request.Request(url, headers=http_headers(token or None))
    with open_request(request, timeout=timeout) as response:
        loaded = json.loads(response.read(MAX_ANSWER))
    return loaded if isinstance(loaded, dict) else {}

def fetch(base_url: str, token: str | None, *, timeout: float=FETCH_TIMEOUT, get_json: Callable[[str, str | None, float], dict] | None=None) -> dict[str, list[str]]:
    read = get_json or _get_json
    base = base_url.rstrip('/')
    answers: dict[str, Any] = {}
    out: dict[str, list[str]] = {}
    for key, node_class, field in LOADERS:
        if node_class not in answers:
            answers[node_class] = read(f'{base}/object_info/{node_class}', token, timeout)
        out[key] = parse(node_class, field, answers[node_class])
    return out

def _managed_dir() -> Path:
    return runtime().data_dir.parent / 'managed'

def volume_id() -> str:
    try:
        return str(json.loads((_managed_dir() / 'settings.json').read_text(encoding='utf-8')).get('volume_id') or '')
    except (OSError, ValueError, AttributeError):
        return ''

def _drive_names(paths: list[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {key: set() for key in _DRIVE_FOLDERS}
    for path in paths:
        for key, folders in _DRIVE_FOLDERS.items():
            for folder in folders:
                if path.startswith(folder) and len(path) > len(folder):
                    out[key].add(path[len(folder):])
    return out

def install_record() -> dict[str, Any] | None:
    volume = volume_id()
    if not volume:
        return None
    try:
        base = json.loads((bank_recipes.DEFAULT_RECIPES_PATH.parent / 'install.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    paths = [str(row.get('path') or '') for row in base.get('files') or [] if isinstance(row, dict)]
    newest = 0.0
    found = False
    for receipt in sorted(_managed_dir().glob('runs/*/complete.json')):
        try:
            complete = json.loads(receipt.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(complete, dict) or complete.get('volume_id') != volume:
            continue
        found = True
        paths += [str(row.get('path') or '') for row in complete.get('files') or [] if isinstance(row, dict)]
        try:
            newest = max(newest, float(complete.get('completed_at') or 0))
        except (TypeError, ValueError):
            pass
    if not found:
        return None
    from datetime import datetime, timezone
    names = _drive_names(paths)
    when = datetime.fromtimestamp(newest, timezone.utc).isoformat(timespec='seconds') if newest else ''
    return {'loras': sorted(names['loras']), 'models': sorted(names['models']), 'volume_id': volume, 'reported_at': when, 'source': 'install_record'}

def refresh(conn: sqlite3.Connection, *, get_json: Callable[[str, str | None, float], dict] | None=None) -> bool:
    from ..config import comfy_endpoint
    try:
        url, token = comfy_endpoint()
        lists = fetch(url, token, get_json=get_json)
    except Exception:
        return False
    if not lists['loras'] and (not lists['models']):
        return False
    app_settings.set_json(conn, INVENTORY_SETTING, {**lists, 'volume_id': volume_id(), 'reported_at': now_iso(), 'source': 'renderer'})
    return True

_CANVASES: tuple[tuple[int, int], ...] = ((1184, 2112), (2112, 1184))

def base_slots() -> dict[str, str]:
    return {key: value for key, value in DEFAULTS.items() if isinstance(value, str) and value.lower().endswith(pack_weights.WEIGHT_SUFFIX)}

def _canvas_arms(rid: str) -> set[str]:
    out = {rid}
    for width, height in _CANVASES:
        for thumb in (False, True):
            try:
                out.add(bank_recipes.resolve_recipe(rid, width, height, thumb=thumb))
            except Exception:
                continue
    return {i for i in out if i}

def _recipe_ids(gid: str) -> list[str]:
    try:
        flat = genres.pack(gid)
    except genres.GenreError:
        return []
    out = {str(r).strip() for r in flat.get('recipes') or []}
    out |= {str(r).strip() for r in flat.get('unlisted_recipes') or []}
    out |= {str(v).strip() for v in (flat.get('default_recipe_by_kind') or {}).values()}
    out |= set(genres.recipe_defs(gid))
    named = {i for i in out if i}
    return sorted(set().union(*(_canvas_arms(i) for i in named)) if named else set())

def _required_for(gids: list[str]) -> tuple[dict[str, dict], list[str], str]:
    from .. import recipe_bank
    slots = base_slots()
    rows: dict[str, dict] = {}
    unresolved: list[str] = []

    def _note(name: str, is_base: bool, rid: str, gid: str) -> None:
        row = rows.setdefault(name, {'file': name, 'base': is_base, 'needed_by': [], 'genres': []})
        row['base'] = row['base'] or is_base
        if rid not in row['needed_by']:
            row['needed_by'].append(rid)
        if gid not in row['genres']:
            row['genres'].append(gid)
    for gid in gids:
        for rid in _recipe_ids(gid):
            try:
                definition = recipe_bank.get_recipe(rid)
            except Exception:
                if rid not in unresolved:
                    unresolved.append(rid)
                continue
            resolved = {**slots, **definition}
            base_here = {pack_weights.basename(resolved[slot]) for slot in slots if isinstance(resolved.get(slot), str)}
            for name in pack_weights.safetensors_named(resolved):
                _note(name, name in base_here, rid, gid)
    for row in rows.values():
        row['needed_by'].sort()
        row['genres'].sort()
    return (rows, unresolved, '')
