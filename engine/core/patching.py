from __future__ import annotations
import sqlite3
from typing import Callable
from .db import now_iso, one
from .errors import conflict

def apply_patch(conn: sqlite3.Connection, table: str, row: dict, base_rev: int, changes: dict, serialize: Callable[[sqlite3.Connection, dict], dict]) -> dict:
    if base_rev != row['rev']:
        raise conflict('A newer version was saved elsewhere — your open copy is stale. Nothing has been overwritten.', server=serialize(conn, row))
    if not changes:
        return serialize(conn, row)
    sets = ', '.join((f'{k} = ?' for k in changes))
    cur = conn.execute(f'UPDATE {table} SET {sets}, rev = rev + 1, updated_at = ? WHERE id = ? AND rev = ?', (*changes.values(), now_iso(), row['id'], base_rev))
    if cur.rowcount != 1:
        conn.rollback()
        fresh = one(conn, f'SELECT * FROM {table} WHERE id = ?', (row['id'],))
        raise conflict('A newer version was saved while you were editing — nothing overwritten.', server=serialize(conn, fresh) if fresh else None)
    conn.commit()
    fresh = one(conn, f'SELECT * FROM {table} WHERE id = ?', (row['id'],))
    assert fresh is not None
    return serialize(conn, fresh)
