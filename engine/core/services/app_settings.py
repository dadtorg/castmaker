from __future__ import annotations
import json
import socket
import sqlite3
from typing import Any
from ..db import now_iso
_SECRET_SMELL = ('key', 'token', 'secret', 'password', 'credential', 'api')

class SecretRefused(ValueError):
    pass

def _check(key: str) -> str:
    name = (key or '').strip()
    if not name:
        raise ValueError('app_settings key is empty')
    lowered = name.split('@', 1)[0].lower()
    for smell in _SECRET_SMELL:
        if smell in lowered:
            raise SecretRefused(f'Refused to store {name!r}: keys containing {smell!r} read as credentials, and credentials belong in setup. Nothing in app_settings is ever a secret.')
    return name

def host() -> str:
    return socket.gethostname() or 'unknown-host'

def _host_key(key: str) -> str:
    return f'{key}@{host()}'

def get(conn: sqlite3.Connection, key: str, default: str='') -> str:
    row = conn.execute('SELECT value FROM app_settings WHERE key = ?', (_check(key),)).fetchone()
    return row['value'] if row is not None else default

def set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute('INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at', (_check(key), str(value), now_iso()))
    conn.commit()

def get_host(conn: sqlite3.Connection, key: str, default: str='') -> str:
    return get(conn, _host_key(key), default)

def set_host(conn: sqlite3.Connection, key: str, value: str) -> None:
    set(conn, _host_key(key), value)

def clear(conn: sqlite3.Connection, key: str) -> bool:
    cur = conn.execute('DELETE FROM app_settings WHERE key = ?', (_check(key),))
    conn.commit()
    return cur.rowcount > 0

def clear_host(conn: sqlite3.Connection, key: str) -> bool:
    return clear(conn, _host_key(key))

def get_json(conn: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    raw = get(conn, key)
    if not raw:
        return None
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return loaded if isinstance(loaded, dict) else None

def set_json(conn: sqlite3.Connection, key: str, value: dict[str, Any]) -> None:
    set(conn, key, json.dumps(value, separators=(',', ':')))

def get_json_host(conn: sqlite3.Connection, key: str) -> dict[str, Any] | None:
    return get_json(conn, _host_key(key))

def set_json_host(conn: sqlite3.Connection, key: str, value: dict[str, Any]) -> None:
    set_json(conn, _host_key(key), value)
