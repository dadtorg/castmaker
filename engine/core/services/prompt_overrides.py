from __future__ import annotations
import sqlite3
import contextlib
import contextvars
from datetime import datetime, timezone
from ..db import one, rows

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')
_CACHE: dict[str, str] = {}
_QUEUED_OVERRIDES: contextvars.ContextVar[dict[str, str] | None] = contextvars.ContextVar('queued_writer_overrides', default=None)

def snapshot(conn: sqlite3.Connection | None=None) -> dict[str, str]:
    inherited = _QUEUED_OVERRIDES.get()
    if inherited is not None:
        return dict(inherited)
    if conn is None:
        return dict(_CACHE)
    return {r['kind']: r['body'] for r in rows(conn, 'SELECT kind,body FROM prompt_overrides') if isinstance(r['body'], str) and r['body'].strip()}

@contextlib.contextmanager
def using_snapshot(overrides: dict[str, str]):
    if not isinstance(overrides, dict) or any((not isinstance(kind, str) or not kind or (not isinstance(body, str)) or (not body.strip()) for kind, body in overrides.items())):
        raise ValueError('Writer overrides must map instruction names to nonempty text')
    previous = _QUEUED_OVERRIDES.set(dict(overrides))
    try:
        yield
    finally:
        _QUEUED_OVERRIDES.reset(previous)

def refresh(conn: sqlite3.Connection) -> int:
    global _CACHE
    refreshed = {}
    try:
        for row in rows(conn, 'SELECT kind, body FROM prompt_overrides'):
            if (row['body'] or '').strip():
                refreshed[row['kind']] = row['body']
    except sqlite3.Error:
        pass
    _CACHE = refreshed
    return len(_CACHE)

def default_body(kind: str, genre: str='') -> str:
    from . import writer_prompts
    if kind not in writer_prompts.SYSTEMS:
        raise KeyError(f'no writer instruction named {kind!r}')
    if genre:
        from .. import genres
        return genres.prompt_body(genre, kind) or ''
    return ''

_NO_LANE = frozenset({'motion_prompt', 'motion_revise'})

def kinds() -> list[str]:
    from . import writer_prompts
    return [k for k in writer_prompts.kinds_in_order() if k not in _NO_LANE]

def groups() -> list[dict]:
    from . import writer_prompts
    return [dict(g, kinds=[k for k in g['kinds'] if k not in _NO_LANE]) for g in writer_prompts.GROUPS if any((k not in _NO_LANE for k in g['kinds']))]

def body_for(conn: sqlite3.Connection | None, kind: str) -> str:
    if conn is None:
        queued = _QUEUED_OVERRIDES.get()
        cached = (queued if queued is not None else _CACHE).get(kind)
        return cached if cached else default_body(kind)
    try:
        row = one(conn, 'SELECT body FROM prompt_overrides WHERE kind = ?', (kind,))
    except sqlite3.Error:
        return default_body(kind)
    if row is None or not (row['body'] or '').strip():
        return default_body(kind)
    return row['body']

def _require_genre(genre: str) -> str:
    from .. import genres
    gid = (genre or '').strip()
    if not gid:
        raise ValueError('a compiled prompt preview needs the genre it is compiled for; there is no default and no cross-genre compilation')
    if not genres.exists(gid):
        raise ValueError(f"unknown genre {gid!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return gid

def listing(conn: sqlite3.Connection, genre: str) -> list[dict]:
    from . import writer_prompts
    gid = _require_genre(genre)
    overridden = {r['kind']: r for r in rows(conn, 'SELECT * FROM prompt_overrides')}
    out = []
    for kind in kinds():
        default = default_body(kind, gid)
        row = overridden.get(kind)
        body = row['body'] if row else default
        out.append({'kind': kind, 'chars': len(body), 'default_chars': len(default), 'overridden': row is not None, 'superseded_by_pack': writer_prompts.body_is_pack_authored(gid, kind), 'updated_at': row['updated_at'] if row else None, 'note': row['note'] if row else '', **_compiled_size(kind, conn, gid), **writer_prompts.group_of(kind)})
    return out

def _compiled_size(kind: str, conn: sqlite3.Connection | None, genre: str) -> dict:
    from . import writer_prompts
    try:
        return {'compiled_chars': len(writer_prompts.system_for(kind, {'genre': genre}, conn=conn))}
    except Exception:
        return {'compiled_chars': 0}

def detail(conn: sqlite3.Connection, kind: str, genre: str) -> dict:
    from . import writer_prompts
    gid = _require_genre(genre)
    default = default_body(kind, gid)
    row = one(conn, 'SELECT * FROM prompt_overrides WHERE kind = ?', (kind,))
    body = row['body'] if row else default
    try:
        resolved = writer_prompts.system_for(kind, {'genre': gid}, conn=conn)
        resolved_error = ''
    except Exception as exc:
        resolved, resolved_error = ('', f'{type(exc).__name__}: {exc}')
    try:
        blocks = writer_prompts.segments(kind, {'genre': gid}, conn=conn)
    except Exception:
        blocks = []
    sample = one(conn, 'SELECT * FROM prompt_samples WHERE kind = ?', (kind,))
    return {'kind': kind, 'genre': gid, 'body': body, 'default_body': default, 'overridden': row is not None, 'superseded_by_pack': writer_prompts.body_is_pack_authored(gid, kind), 'note': row['note'] if row else '', 'updated_at': row['updated_at'] if row else None, 'resolved': resolved, 'resolved_error': resolved_error, 'blocks': blocks, 'appended_chars': max(0, len(resolved) - len(body)) if resolved else 0, 'sample': {'system': sample['system_text'], 'user': sample['user_text'], 'captured_at': sample['captured_at']} if sample else None, 'history': [dict(r) for r in rows(conn, "SELECT id, action, note, created_at, LENGTH(COALESCE(body,'')) AS chars FROM prompt_override_history WHERE kind = ? ORDER BY created_at DESC LIMIT 50", (kind,))]}

def save(conn: sqlite3.Connection, kind: str, body: str, note: str='') -> None:
    default_body(kind)
    if not (body or '').strip():
        restore(conn, kind, note or 'cleared')
        return
    now = _now()
    conn.execute('INSERT INTO prompt_overrides (kind, body, note, updated_at) VALUES (?,?,?,?) ON CONFLICT(kind) DO UPDATE SET body=excluded.body, note=excluded.note, updated_at=excluded.updated_at', (kind, body, note, now))
    conn.execute("INSERT INTO prompt_override_history (kind, body, note, action, created_at) VALUES (?,?,?,'save',?)", (kind, body, note, now))
    conn.commit()
    _CACHE[kind] = body

def restore(conn: sqlite3.Connection, kind: str, note: str='') -> None:
    default_body(kind)
    previous = one(conn, 'SELECT body FROM prompt_overrides WHERE kind = ?', (kind,))
    conn.execute('DELETE FROM prompt_overrides WHERE kind = ?', (kind,))
    conn.execute("INSERT INTO prompt_override_history (kind, body, note, action, created_at) VALUES (?,?,?,'restore',?)", (kind, previous['body'] if previous else None, note, _now()))
    conn.commit()
    _CACHE.pop(kind, None)

def restore_all(conn: sqlite3.Connection, note: str='') -> int:
    edited = [r['kind'] for r in rows(conn, 'SELECT kind FROM prompt_overrides')]
    for kind in edited:
        restore(conn, kind, note or 'restore all')
    return len(edited)

def capture(conn: sqlite3.Connection | None, kind: str, system: str, user: str) -> None:
    own = None
    try:
        if conn is None:
            from ..db import connect
            own = conn = connect()
        conn.execute('INSERT INTO prompt_samples (kind, system_text, user_text, captured_at) VALUES (?,?,?,?) ON CONFLICT(kind) DO UPDATE SET system_text=excluded.system_text, user_text=excluded.user_text, captured_at=excluded.captured_at', (kind, system, user, _now()))
        conn.commit()
    except Exception:
        pass
    finally:
        if own is not None:
            own.close()
