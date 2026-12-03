from __future__ import annotations
import contextlib
import hashlib
import json
import sqlite3
from ..db import now_iso, one
from . import prompt_overrides
SCHEMA_VERSION = 1
REFERENCE_KEY = 'writer_configuration_ref'
_CACHE_KEY = ('writer_configuration',)

def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)

def _digest(value) -> str:
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()

def validate(value: dict) -> dict:
    if not isinstance(value, dict) or set(value) != {'schema_version', 'overrides', 'digest'} or type(value.get('schema_version')) is not int or (value['schema_version'] != SCHEMA_VERSION):
        raise ValueError('Unsupported queued writer configuration schema')
    overrides = value.get('overrides')
    if not isinstance(overrides, dict) or any((not isinstance(kind, str) or not kind or (not isinstance(body, str)) or (not body.strip()) for kind, body in overrides.items())):
        raise ValueError('Invalid queued writer configuration overrides')
    body = {'schema_version': SCHEMA_VERSION, 'overrides': overrides}
    if value.get('digest') != _digest(body):
        raise ValueError('Queued writer configuration digest mismatch')
    return json.loads(canonical(value))

def snapshot(conn: sqlite3.Connection | None=None) -> dict:
    body = {'schema_version': SCHEMA_VERSION, 'overrides': prompt_overrides.snapshot(conn)}
    return validate({**body, 'digest': _digest(body)})

def reference(value: dict) -> dict:
    saved = validate(value)
    return {'schema_version': SCHEMA_VERSION, 'digest': saved['digest']}

def capture(conn: sqlite3.Connection, payload: dict, *, cache: dict | None=None) -> tuple[dict, dict]:
    out = dict(payload)
    if REFERENCE_KEY in out:
        return (out, load(conn, out))
    if cache is not None and _CACHE_KEY in cache:
        saved = validate(cache[_CACHE_KEY])
    else:
        saved = snapshot(conn)
        if cache is not None:
            cache[_CACHE_KEY] = saved
    conn.execute('INSERT OR IGNORE INTO writer_configurations(digest,snapshot_json,created_at) VALUES(?,?,?)', (saved['digest'], canonical(saved), now_iso()))
    out[REFERENCE_KEY] = reference(saved)
    loaded = load(conn, out)
    return (out, loaded)

def load(conn: sqlite3.Connection, payload: dict) -> dict | None:
    if REFERENCE_KEY not in payload:
        return None
    ref = payload[REFERENCE_KEY]
    if not isinstance(ref, dict) or set(ref) != {'schema_version', 'digest'} or type(ref.get('schema_version')) is not int or (ref['schema_version'] != SCHEMA_VERSION) or (not isinstance(ref.get('digest'), str)) or (len(ref['digest']) != 64):
        raise ValueError('Invalid queued writer configuration reference')
    row = one(conn, 'SELECT snapshot_json FROM writer_configurations WHERE digest=?', (ref['digest'],))
    if row is None:
        raise ValueError('Queued writer configuration is unavailable; restore it before retrying')
    try:
        saved = validate(json.loads(row['snapshot_json']))
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid stored writer configuration JSON') from exc
    if reference(saved) != ref:
        raise ValueError('Queued writer configuration reference disagrees with stored source')
    return saved

@contextlib.contextmanager
def using_snapshot(value: dict | None):
    if value is None:
        yield
        return
    saved = validate(value)
    with prompt_overrides.using_snapshot(saved['overrides']):
        yield
