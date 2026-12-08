from __future__ import annotations
import logging
import os
import secrets
import sqlite3
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from . import db_timing
from engine import runtime
logger = logging.getLogger(__name__)
RENDER_DIR_NAME = 'renders'

def db_path() -> Path:
    return runtime().data_dir / 'catalog.db'

def render_dir() -> Path:
    return db_path().parent / RENDER_DIR_NAME
BUSY_TIMEOUT_REQUEST_MS = 10000
BUSY_TIMEOUT_WORKER_MS = 500
BUSY_TIMEOUT_JOB_MS = 30000
LONG_WRITE_TRANSACTION_S = 1.0

def _watch_write_transactions(conn: sqlite3.Connection) -> None:
    state: dict = {'began': None, 'where': ''}

    def trace(statement: str) -> None:
        head = statement.lstrip()[:9].upper()
        if head.startswith('BEGIN'):
            state['began'] = time.monotonic()
            state['where'] = ''
        elif state['began'] is not None and (not state['where']) and (head[:6] in ('UPDATE', 'INSERT', 'DELETE', 'REPLAC')):
            stack = [f for f in traceback.extract_stack(limit=14)[:-2] if not f.filename.endswith('/core/db.py')]
            frames = [f for f in stack if '/engine/' in f.filename] or stack
            state['where'] = ' <- '.join((f'{Path(f.filename).name}:{f.lineno} {f.name}' for f in reversed(frames[-4:])))
        elif state['began'] is not None and head.startswith(('COMMIT', 'ROLLBACK', 'END')):
            held = time.monotonic() - state['began']
            if held >= LONG_WRITE_TRANSACTION_S and state['where']:
                logger.warning('catalog write lock held %.1fs by %s (thread %s)', held, state['where'], threading.current_thread().name)
            state['began'] = None
    conn.set_trace_callback(trace)

class _TimedCursor(sqlite3.Cursor):
    _sample: dict | None = None

    def fetchone(self):
        started = time.perf_counter()
        try:
            return super().fetchone()
        finally:
            db_timing.add_fetch(self._sample, started)

    def fetchall(self):
        started = time.perf_counter()
        try:
            return super().fetchall()
        finally:
            db_timing.add_fetch(self._sample, started)

    def fetchmany(self, *args, **kwargs):
        started = time.perf_counter()
        try:
            return super().fetchmany(*args, **kwargs)
        finally:
            db_timing.add_fetch(self._sample, started)

class _TimedConnection(sqlite3.Connection):

    def execute(self, sql, parameters=(), /):
        cursor = self.cursor(_TimedCursor)
        started = time.perf_counter()
        try:
            cursor.execute(sql, parameters)
        except BaseException:
            db_timing.record(sql, started, error=True)
            raise
        cursor._sample = db_timing.record(sql, started)
        return cursor

    def executemany(self, sql, parameters, /):
        cursor = self.cursor(_TimedCursor)
        started = time.perf_counter()
        try:
            cursor.executemany(sql, parameters)
        except BaseException:
            db_timing.record(sql, started, error=True)
            raise
        cursor._sample = db_timing.record(sql, started)
        return cursor

def connect_read() -> sqlite3.Connection:
    path = db_path().resolve()
    if not path.exists():
        raise sqlite3.OperationalError(f'The library is not created yet at {path}. Finish setup first.')
    try:
        conn = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=0.25, check_same_thread=False, factory=_TimedConnection)
        conn.execute('SELECT 1 FROM sqlite_master LIMIT 1')
    except sqlite3.OperationalError as exc:
        if 'unable to open' not in str(exc).lower():
            raise
        conn = sqlite3.connect(path, timeout=0.25, check_same_thread=False, factory=_TimedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA query_only = ON')
    conn.execute('PRAGMA cache_size = -8192')
    conn.execute('PRAGMA mmap_size = 268435456')
    conn.execute('PRAGMA temp_store = MEMORY')
    return conn

def connect(busy_timeout_ms: int=BUSY_TIMEOUT_REQUEST_MS) -> sqlite3.Connection:
    path = db_path()
    if not path.exists():
        raise RuntimeError(f'Database not found at {path}. Run migrations first: Complete the RPG installation in setup')
    conn = sqlite3.connect(path, timeout=busy_timeout_ms / 1000, check_same_thread=False, factory=_TimedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    conn.execute('PRAGMA journal_mode = WAL')
    conn.execute(f'PRAGMA busy_timeout = {int(busy_timeout_ms)}')
    conn.execute('PRAGMA synchronous = NORMAL')
    conn.execute('PRAGMA cache_size = -65536')
    conn.execute('PRAGMA mmap_size = 268435456')
    conn.execute('PRAGMA temp_store = MEMORY')
    _watch_write_transactions(conn)
    return conn

def verify_schema(conn: sqlite3.Connection) -> None:
    required = {'cards', 'outfits', 'scenes', 'locations', 'scene_cast', 'images', 'prompt_history', 'renders', 'jobs', 'labels', 'package_versions', 'writer_configurations', 'minted_recipes', 'workshop_grids', 'workshop_cells', 'render_tags'}
    have = {r['name'] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    missing = required - have
    if missing:
        raise RuntimeError(f'Schema incomplete — missing tables: {sorted(missing)}. Run: Complete the RPG installation in setup')

def new_id(prefix: str) -> str:
    return f'{prefix}_{secrets.token_hex(6)}'

def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds')

def rows(conn: sqlite3.Connection, sql: str, params: tuple=()) -> list[dict]:
    return [dict(r) for r in conn.execute(sql, params).fetchall()]

def one(conn: sqlite3.Connection, sql: str, params: tuple=()) -> dict | None:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r is not None else None
