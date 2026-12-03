from __future__ import annotations
import json
import sqlite3
from typing import Any
from ..db import new_id, now_iso, one, rows
from . import minted_recipes

def canonical(change: Any) -> str:
    normal = minted_recipes._change_module().normalise(change)
    return json.dumps(normal, separators=(',', ':'), sort_keys=True)

def _out(row: dict) -> dict:
    return {**row, 'change': json.loads(row['change'])}

def remember(conn: sqlite3.Connection, gid: str, change: Any, *, label: str='', base_recipe_id: str='') -> str | None:
    body = canonical(change)
    if body == '{}':
        return None
    stamp = now_iso()
    conn.execute("INSERT INTO workshop_column_history (id, genre, change, label, base_recipe_id, created_at, last_used_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (genre, change) DO UPDATE SET last_used_at = excluded.last_used_at, label = CASE WHEN excluded.label <> '' THEN excluded.label ELSE label END, base_recipe_id = CASE WHEN base_recipe_id = '' THEN excluded.base_recipe_id ELSE base_recipe_id END", (new_id('wch'), gid, body, ' '.join(str(label or '').split()), base_recipe_id or '', stamp, stamp))
    found = one(conn, 'SELECT id FROM workshop_column_history WHERE genre = ? AND change = ?', (gid, body))
    return found['id'] if found else None

def holds(conn: sqlite3.Connection, gid: str, change: Any) -> bool:
    body = canonical(change)
    if body == '{}':
        return True
    return one(conn, 'SELECT 1 AS ok FROM workshop_column_history WHERE genre = ? AND change = ?', (gid, body)) is not None

def listing(conn: sqlite3.Connection, gid: str, q: str='', limit: int=200) -> list[dict]:
    clause, params = ('', [gid])
    needle = ' '.join(str(q or '').split())
    if needle:
        escaped = needle.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
        clause = " AND (label LIKE ? ESCAPE '\\' OR change LIKE ? ESCAPE '\\')"
        params += [f'%{escaped}%', f'%{escaped}%']
    found = rows(conn, 'SELECT * FROM workshop_column_history WHERE genre = ?' + clause + ' ORDER BY last_used_at DESC, id LIMIT ?', (*params, max(1, min(int(limit), 500))))
    return [_out(r) for r in found]

def forget(conn: sqlite3.Connection, entry_id: str) -> bool:
    gone = conn.execute('DELETE FROM workshop_column_history WHERE id = ?', (entry_id,)).rowcount
    conn.commit()
    return bool(gone)
