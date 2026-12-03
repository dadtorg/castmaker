from __future__ import annotations
import json
import sqlite3
import threading
import time
from .. import genres
from ..db import connect, connect_read, db_path, now_iso, one
from ..errors import invalid
TABLES = ('cards', 'outfits', 'scenes')
_FULL = 'instr(package_provenance, \'"config"\') > 0'
_CACHE: dict[tuple[str, str], str] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 64

def _stored_text(database: str, digest: str) -> str | None:
    with _CACHE_LOCK:
        hit = _CACHE.get((database, digest))
    if hit is not None:
        return hit
    try:
        conn = connect_read()
    except sqlite3.Error:
        conn = connect()
    try:
        row = conn.execute('SELECT snapshot_json FROM package_versions WHERE digest = ?', (digest,)).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    with _CACHE_LOCK:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[database, digest] = row[0]
    return row[0]

def hydrate(pinned: dict) -> dict:
    if not pinned or 'config' in pinned:
        return pinned
    identity = pinned.get('identity') or {}
    digest = identity.get('digest')
    if not digest:
        return pinned
    text = _stored_text(str(db_path()), digest)
    if text is None:
        raise invalid(f"The pack copy for version {identity.get('version') or digest} is missing from package_versions; restore it before editing this record.")
    snapshot = json.loads(text)
    if snapshot.get('identity') != identity:
        raise invalid("The stored pack copy does not match this record's pack identity.")
    return snapshot

def plan(conn: sqlite3.Connection) -> dict:
    tables = []
    for table in TABLES:
        found = one(conn, f'SELECT COUNT(*) AS n, COALESCE(SUM(length(CAST(package_provenance AS BLOB))), 0) AS b FROM {table} WHERE {_FULL}')
        tables.append({'table': table, 'rows': found['n'], 'bytes': found['b']})
    return {'rows': sum((t['rows'] for t in tables)), 'bytes': sum((t['bytes'] for t in tables)), 'tables': tables, 'versions_stored': one(conn, 'SELECT COUNT(*) AS n FROM package_versions')['n']}

def _store(conn: sqlite3.Connection, pinned: dict, stored: dict[str, dict | None]) -> dict | None:
    digest = pinned['identity']['digest']
    if digest not in stored:
        row = one(conn, 'SELECT snapshot_json FROM package_versions WHERE digest = ?', (digest,))
        stored[digest] = json.loads(row['snapshot_json']) if row else None
    if stored[digest] is None:
        try:
            genres.verified_snapshot(pinned)
        except Exception:
            return None
        conn.execute('INSERT OR IGNORE INTO package_versions (digest, package_id, snapshot_json, created_at) VALUES (?, ?, ?, ?)', (digest, pinned['identity'].get('id', ''), json.dumps(pinned, ensure_ascii=False), now_iso()))
        stored[digest] = pinned
    return stored[digest]

def shrink(conn: sqlite3.Connection, *, batch: int=200) -> dict:
    started = time.perf_counter()
    stored: dict[str, dict | None] = {}
    done = kept = 0
    for table in TABLES:
        ids = [r[0] for r in conn.execute(f'SELECT id FROM {table} WHERE {_FULL}').fetchall()]
        for start in range(0, len(ids), batch):
            for row_id in ids[start:start + batch]:
                row = one(conn, f'SELECT package_provenance FROM {table} WHERE id = ?', (row_id,))
                if row is None:
                    continue
                text = row['package_provenance']
                try:
                    pinned = json.loads(text)
                except ValueError:
                    kept += 1
                    continue
                identity = pinned.get('identity') or {}
                if not identity.get('digest') or 'config' not in pinned:
                    kept += 1
                    continue
                copy = _store(conn, pinned, stored)
                if copy is None or copy.get('identity') != identity or copy.get('config') != pinned['config']:
                    kept += 1
                    continue
                changed = conn.execute(f'UPDATE {table} SET package_provenance = ? WHERE id = ? AND package_provenance = ?', (json.dumps({'identity': identity}, ensure_ascii=False), row_id, text)).rowcount
                done += changed
                kept += 1 - changed
            conn.commit()
    return {'compacted': done, 'kept_full': kept, 'ms': round((time.perf_counter() - started) * 1000)}
