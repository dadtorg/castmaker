from __future__ import annotations
import json
import re
import secrets
import sqlite3
from typing import Any
from .. import genres
from ..db import now_iso, one, rows
_SLUG = re.compile('[^a-z0-9]+')

class MintRefused(ValueError):
    pass

def _change_module():
    import sys
    from .. import config
    from engine.rendering import recipe_change
    return recipe_change

def is_minted(recipe_id: Any) -> bool:
    return _change_module().is_minted_id(recipe_id)

def _out(row: dict) -> dict:
    out = dict(row)
    out['change'] = json.loads(row.get('change') or '{}')
    out['source'] = json.loads(row.get('source') or '{}')
    out['archived'] = bool(row.get('archived_at'))
    return out

def get(conn: sqlite3.Connection, recipe_id: str) -> dict | None:
    if not is_minted(recipe_id):
        return None
    row = one(conn, 'SELECT * FROM minted_recipes WHERE id = ?', (recipe_id,))
    return _out(row) if row else None

def offered(conn: sqlite3.Connection, gid: str) -> list[dict]:
    found = rows(conn, 'SELECT * FROM minted_recipes WHERE genre = ? AND archived_at IS NULL ORDER BY created_at DESC', (gid,))
    return [_out(r) for r in found]

def listing(conn: sqlite3.Connection, gid: str, *, archived: bool=False) -> list[dict]:
    clause = '' if archived else ' AND archived_at IS NULL'
    found = rows(conn, f'SELECT * FROM minted_recipes WHERE genre = ?{clause} ORDER BY created_at DESC', (gid,))
    return [_out(r) for r in found]

def owned_by(conn: sqlite3.Connection, gid: str, recipe_id: str) -> bool:
    found = get(conn, recipe_id)
    return bool(found and found['genre'] == gid and (not found['archived']))

def offered_ids(conn: sqlite3.Connection, gid: str) -> list[str]:
    return [r['id'] for r in offered(conn, gid)]

def base_definition(recipe_id: str) -> dict:
    from .. import recipe_bank
    return recipe_bank.get_recipe(recipe_id)

def flatten(conn: sqlite3.Connection, gid: str, recipe_id: str, change: Any) -> tuple[str, dict]:
    rc = _change_module()
    minted = get(conn, recipe_id)
    if minted is not None:
        if minted['genre'] != gid:
            raise MintRefused(f'{recipe_id!r} belongs to another setting')
        return (minted['base_recipe_id'], rc.merge(minted['change'], change))
    return (recipe_id, rc.normalise(change))

def _new_id(label: str) -> str:
    slug = _SLUG.sub('-', label.lower()).strip('-')[:28].strip('-') or 'recipe'
    return f'{_change_module().MINTED_PREFIX}{slug}-{secrets.token_hex(3)}'

def mint(conn: sqlite3.Connection, gid: str, label: str, base_recipe_id: str, change: Any, *, source: dict | None=None) -> dict:
    rc = _change_module()
    if gid not in genres.ids():
        raise MintRefused(f'Unknown setting {gid!r}.')
    name = ' '.join(str(label or '').split())
    if not name:
        raise MintRefused('A minted recipe needs a name.')
    if len(name) > 80:
        raise MintRefused('A recipe name is at most 80 characters.')
    try:
        base, canonical = flatten(conn, gid, str(base_recipe_id or '').strip(), change)
    except rc.ChangeRefused as exc:
        raise MintRefused(str(exc)) from exc
    if not base or not genres.owns_recipe(gid, base):
        raise MintRefused(f'{base!r} is not a recipe the {gid!r} setting offers, so nothing can be minted over it.')
    if not canonical:
        raise MintRefused(f'This column changes nothing, so it would mint a copy of {base!r}. Pick {base!r} itself instead.')
    try:
        base_definition(base)
    except Exception as exc:
        raise MintRefused(f'{base!r} does not resolve: {exc}') from exc
    rid = _new_id(name)
    conn.execute('INSERT INTO minted_recipes (id, genre, label, base_recipe_id, change, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)', (rid, gid, name, base, json.dumps(canonical, separators=(',', ':')), json.dumps(source or {}, separators=(',', ':')), now_iso()))
    conn.commit()
    return get(conn, rid)

def archive(conn: sqlite3.Connection, recipe_id: str) -> dict:
    found = get(conn, recipe_id)
    if found is None:
        raise MintRefused(f'No minted recipe {recipe_id!r}.')
    if not found['archived']:
        conn.execute('UPDATE minted_recipes SET archived_at = ? WHERE id = ?', (now_iso(), recipe_id))
        conn.commit()
    return get(conn, recipe_id)

def picker_items(conn: sqlite3.Connection) -> list[dict]:
    found = rows(conn, 'SELECT * FROM minted_recipes WHERE archived_at IS NULL ORDER BY created_at DESC')
    return [{'id': r['id'], 'label': r['label'], 'enabled': True, 'provider': 'comfy', 'genre': r['genre'], 'minted': True, 'base_recipe_id': r['base_recipe_id']} for r in found]
