from __future__ import annotations
import sqlite3
from ..db import new_id, now_iso, one

def _fold(name: str) -> str:
    return ' '.join(str(name or '').split()).casefold()

def find(conn: sqlite3.Connection, category: str, name: str) -> str | None:
    wanted = _fold(name)
    if not wanted:
        return None
    for row in conn.execute('SELECT id, name FROM labels WHERE category = ? ORDER BY rank, created_at', (category,)):
        if _fold(row['name']) == wanted:
            return row['id']
    return None

def append(conn: sqlite3.Connection, category: str, name: str) -> str:
    last = one(conn, 'SELECT MAX(rank) AS r FROM labels WHERE category = ?', (category,))['r']
    label_id = new_id('lbl')
    conn.execute('INSERT INTO labels (id, category, name, rank, created_at) VALUES (?, ?, ?, ?, ?)', (label_id, category, name.strip(), 0 if last is None else last + 1, now_iso()))
    return label_id
