from __future__ import annotations
import hashlib
import json
import os
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date
from ..db import db_path, now_iso, one, rows
from ..errors import conflict, invalid, not_found
SCOPES = ('bin', 'card', 'before', 'rerolls', 'pack')
SET_NO_FLOOR_KEY = 'scenes.set_no_floor'
SET_NO_MIGRATION = '072_set_no_floor.sql'
_CHUNK = 400

def _chunks(ids):
    ids = sorted(ids)
    for start in range(0, len(ids), _CHUNK):
        yield ids[start:start + _CHUNK]

def _marks(chunk) -> str:
    return ','.join('?' * len(chunk))

def _ids(conn: sqlite3.Connection, sql: str, params: tuple=()) -> set[str]:
    return {r[0] for r in conn.execute(sql, params).fetchall()}

def _ids_in(conn: sqlite3.Connection, sql: str, ids, extra: tuple=()) -> set[str]:
    out: set[str] = set()
    for chunk in _chunks(ids):
        out |= _ids(conn, sql.format(**{'in': _marks(chunk)}), extra + tuple(chunk))
    return out

def _rows_in(conn: sqlite3.Connection, sql: str, ids, extra: tuple=()) -> list[dict]:
    out: list[dict] = []
    for chunk in _chunks(ids):
        out += rows(conn, sql.format(**{'in': _marks(chunk)}), extra + tuple(chunk))
    return out

def _day(before: str | None) -> str | None:
    if not before:
        return None
    try:
        return date.fromisoformat(before.strip()[:10]).isoformat()
    except ValueError:
        raise invalid('The date must read YYYY-MM-DD.')

@dataclass
class _Target:
    scenes: set[str] = field(default_factory=set)
    cards: set[str] = field(default_factory=set)
    outfits: set[str] = field(default_factory=set)
    images: set[str] = field(default_factory=set)
    renders: list[dict] = field(default_factory=list)
    clips: list[dict] = field(default_factory=list)
    held: list[dict] = field(default_factory=list)
    shared: list[dict] = field(default_factory=list)

def _set_numbers(conn, scene_ids, limit: int=3) -> list[int]:
    found = _rows_in(conn, 'SELECT set_no FROM scenes WHERE id IN ({in})', scene_ids)
    return sorted((r['set_no'] for r in found if r['set_no'] is not None))[:limit]

def _in_kept_sets(conn, column: str, entity_id: str, removed: set[str]) -> set[str]:
    through_cast = _ids(conn, f'SELECT scene_id FROM scene_cast WHERE {column} = ?', (entity_id,))
    through_shots = _ids(conn, f"SELECT DISTINCT i.scene_id FROM images i, json_each(  CASE WHEN json_valid(i.cast_override) THEN i.cast_override ELSE '[]' END) j WHERE i.cast_override IS NOT NULL AND json_extract(j.value, '$.{column}') = ?", (entity_id,))
    return (through_cast | through_shots) - removed

def _house_models(conn, category: str) -> set[str]:
    return _ids(conn, 'SELECT value FROM app_settings WHERE key = ?', (f'designer.house.{category}',))

def _hold(conn, t: _Target, kind: str, table: str, ids: set[str], column: str, house: set[str]=frozenset()) -> set[str]:
    kept: set[str] = set()
    for entity_id in sorted(ids & house):
        name = (one(conn, f'SELECT name FROM {table} WHERE id = ?', (entity_id,)) or {}).get('name', '')
        t.held.append({'kind': kind, 'id': entity_id, 'name': name, 'why': 'house', 'sets': [], 'more': 0})
        kept.add(entity_id)
    for entity_id in sorted(ids - kept):
        users = _in_kept_sets(conn, column, entity_id, t.scenes)
        if users:
            name = (one(conn, f'SELECT name FROM {table} WHERE id = ?', (entity_id,)) or {}).get('name', '')
            numbers = _set_numbers(conn, users)
            t.held.append({'kind': kind, 'id': entity_id, 'name': name, 'why': 'in_use', 'sets': numbers, 'more': max(0, len(users) - len(numbers))})
            kept.add(entity_id)
    return ids - kept

def _working_sets(conn, category: str) -> set[str]:
    return _ids(conn, "SELECT j.target_id FROM jobs j JOIN scenes s ON s.id = j.target_id WHERE j.state IN ('queued', 'running') AND j.target_type = 'scene' AND s.category = ?", (category,)) | _ids(conn, "SELECT i.scene_id FROM jobs j JOIN images i ON i.id = j.target_id JOIN scenes s ON s.id = i.scene_id WHERE j.state IN ('queued', 'running') AND j.target_type = 'image' AND s.category = ?", (category,))

def _shots_naming(conn, card_id: str) -> set[str]:
    return _ids(conn, "SELECT DISTINCT i.scene_id FROM images i, json_each(  CASE WHEN json_valid(i.cast_override) THEN i.cast_override ELSE '[]' END) j WHERE i.cast_override IS NOT NULL AND json_extract(j.value, '$.card_id') = ?", (card_id,))

def _people_in(conn, scene_id: str) -> set[str]:
    return (_ids(conn, 'SELECT card_id FROM scene_cast WHERE scene_id = ?', (scene_id,)) | _ids(conn, "SELECT json_extract(j.value, '$.card_id') FROM images i, json_each(  CASE WHEN json_valid(i.cast_override) THEN i.cast_override ELSE '[]' END) j WHERE i.scene_id = ? AND i.cast_override IS NOT NULL", (scene_id,))) - {None}

def _gather(conn, category: str, scope: str, *, card_id: str | None, before: str | None, with_cards: bool) -> _Target:
    t = _Target()
    if scope == 'rerolls':
        working = _working_sets(conn, category)
        found = rows(conn, "SELECT r.id, r.file_path, r.starred, i.scene_id FROM renders r JOIN images i ON r.subject_type = 'image' AND i.id = r.subject_id JOIN scenes s ON s.id = i.scene_id WHERE s.category = ? AND i.pending_pick = 0 AND i.pending_note = '' AND COALESCE(r.starred, 0) = 0 AND r.id <> i.pending_note_render AND r.revision < (SELECT MAX(r2.revision) FROM renders r2                   WHERE r2.subject_type = 'image' AND r2.subject_id = r.subject_id)", (category,))
        t.renders = [r for r in found if r['scene_id'] not in working]
        skipped = {r['scene_id'] for r in found if r['scene_id'] in working}
        for number in _set_numbers(conn, skipped, limit=12):
            t.held.append({'kind': 'scene', 'id': str(number), 'name': f'#{number}', 'why': 'working', 'sets': [number], 'more': 0})
        return t
    cards: set[str] = set()
    outfits: set[str] = set()
    if scope == 'bin':
        day_clause = ' AND updated_at < ?' if before else ''
        day = (before,) if before else ()
        t.scenes = _ids(conn, 'SELECT id FROM scenes WHERE category = ? AND archived = 1' + day_clause, (category, *day))
        cards = _ids(conn, 'SELECT id FROM cards WHERE category = ? AND archived = 1' + day_clause, (category, *day))
        outfits = _ids(conn, 'SELECT o.id FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND o.archived = 1' + day_clause.replace('updated_at', 'o.updated_at'), (category, *day))
    elif scope == 'card':
        card = one(conn, 'SELECT id, category FROM cards WHERE id = ?', (card_id or '',))
        if card is None:
            raise not_found('Card')
        if card['category'] != category:
            raise invalid('That card belongs to another pack.')
        cards = {card['id']}
        hers = _ids(conn, 'SELECT scene_id FROM scene_cast WHERE card_id = ?', (card['id'],)) | _shots_naming(conn, card['id'])
        shared = {s for s in hers if _people_in(conn, s) - cards}
        t.scenes = hers - shared
        t.shared = _rows_in(conn, 'SELECT id, set_no, title FROM scenes WHERE id IN ({in}) ORDER BY set_no', shared)
    elif scope == 'before':
        if not before:
            raise invalid('Pick the day: everything made before it goes.')
        t.scenes = _ids(conn, 'SELECT id FROM scenes WHERE category = ? AND created_at < ?', (category, before))
        if with_cards:
            cards = _ids(conn, 'SELECT id FROM cards WHERE category = ? AND created_at < ?', (category, before))
            outfits = _ids(conn, 'SELECT o.id FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND o.created_at < ?', (category, before))
    elif scope == 'pack':
        t.scenes = _ids(conn, 'SELECT id FROM scenes WHERE category = ?', (category,))
        cards = _ids(conn, 'SELECT id FROM cards WHERE category = ?', (category,))
    if scope in ('bin', 'before'):
        cards = _hold(conn, t, 'card', 'cards', cards, 'card_id', _house_models(conn, category))
    t.cards = cards
    own = _ids_in(conn, 'SELECT id FROM outfits WHERE card_id IN ({in})', t.cards)
    t.outfits = own | _hold(conn, t, 'outfit', 'outfits', outfits - own, 'outfit_id')
    t.images = _ids_in(conn, 'SELECT id FROM images WHERE scene_id IN ({in})', t.scenes)
    t.renders = _rows_in(conn, "SELECT id, file_path, starred FROM renders WHERE subject_type = 'image' AND subject_id IN ({in})", t.images) + _rows_in(conn, "SELECT id, file_path, starred FROM renders WHERE subject_type = 'card' AND subject_id IN ({in})", t.cards) + _rows_in(conn, "SELECT id, file_path, starred FROM renders WHERE subject_type = 'outfit' AND subject_id IN ({in})", t.outfits)
    return t

def _clips_of(conn, t: _Target) -> list[dict]:
    return []

def _lab_rows(conn, t: _Target) -> list[dict]:
    found: dict[str, dict] = {}
    for source_type, ids in (('image', t.images), ('card', t.cards), ('outfit', t.outfits)):
        for row in _rows_in(conn, "SELECT l.id, l.run_id, l.file_path FROM lab_renders l JOIN lab_runs r ON r.id = l.run_id WHERE r.source_type = ? AND r.source_id IN ({in})", ids, (source_type,)):
            found[row['id']] = row
    return list(found.values())

def _lab_runs(conn, t: _Target) -> set[str]:
    runs: set[str] = set()
    for source_type, ids in (('image', t.images), ('card', t.cards), ('outfit', t.outfits)):
        runs |= _ids_in(conn, 'SELECT id FROM lab_runs WHERE source_type = ? AND source_id IN ({in})', ids, (source_type,))
    return runs

def _busy(conn, t: _Target) -> int:
    n = 0
    for chunk in _chunks({r['id'] for r in _lab_rows(conn, t)}):
        n += conn.execute(f"SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running') AND target_type = 'lab_render' AND target_id IN ({_marks(chunk)})", tuple(chunk)).fetchone()[0]
    for target_type, ids in (('scene', t.scenes), ('card', t.cards), ('outfit', t.outfits), ('image', t.images)):
        for chunk in _chunks(ids):
            n += conn.execute(f"SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running') AND target_type = ? AND target_id IN ({_marks(chunk)})", (target_type, *chunk)).fetchone()[0]
    for chunk in _chunks(t.cards):
        n += conn.execute(f"SELECT COUNT(*) FROM jobs WHERE state IN ('queued', 'running') AND card_id IN ({_marks(chunk)}) AND NOT (target_type = 'card' AND target_id IN ({_marks(chunk)}))", (*chunk, *chunk)).fetchone()[0]
    n += sum((1 for c in t.clips if c['state'] in ('writing', 'queued', 'rendering')))
    return n

def _finished_jobs(conn, t: _Target) -> list[dict]:
    found: dict[str, dict] = {}
    for target_type, ids in (('scene', t.scenes), ('card', t.cards), ('outfit', t.outfits), ('image', t.images)):
        for row in _rows_in(conn, "SELECT * FROM jobs WHERE state IN ('done', 'error') AND target_type = ? AND target_id IN ({in})", ids, (target_type,)):
            found[row['id']] = row
    for row in _rows_in(conn, "SELECT * FROM jobs WHERE state IN ('done', 'error') AND target_type = 'lab_render' AND target_id IN ({in})", {r['id'] for r in _lab_rows(conn, t)}):
        found[row['id']] = row
    return sorted(found.values(), key=lambda r: r['created_at'])

def _frame_file(file_path: str):
    from ..db import render_dir
    if not file_path:
        return None
    target = (db_path().parent / file_path).resolve()
    try:
        target.relative_to(render_dir().resolve())
    except ValueError:
        return None
    return target

def _bytes(file_path: str) -> int:
    target = _frame_file(file_path)
    if target is None:
        return 0
    try:
        return target.stat().st_size
    except OSError:
        return 0

def _migrated(conn) -> bool:
    try:
        return one(conn, "SELECT 1 AS ok FROM sqlite_master WHERE type = 'trigger' AND name = 'trg_scenes_set_no_ins' AND sql LIKE ?", (f'%{SET_NO_FLOOR_KEY}%',)) is not None
    except sqlite3.Error:
        return False

def _token(category: str, scope: str, t: _Target) -> str:
    body = json.dumps({'category': category, 'scope': scope, 'scenes': sorted(t.scenes), 'cards': sorted(t.cards), 'outfits': sorted(t.outfits), 'images': sorted(t.images), 'shared': sorted((s['id'] for s in t.shared)), 'held': sorted((h['id'] for h in t.held)), 'renders': sorted((r['id'] for r in t.renders)), 'clips': sorted((c['id'] for c in t.clips))}, separators=(',', ':'))
    return hashlib.sha256(body.encode()).hexdigest()[:24]
_REASONS = {'migration': 'The catalogue needs migration 072 first, so scene numbers are never reused: cd server && .venv/bin/python -m app.migrate', 'busy': 'Jobs are still working on something in this purge.', 'starred': 'Starred work is inside this purge; send include_starred to remove it too.', 'shared': 'The card shares scenes with other cards; deal with those scenes first.', 'house': 'The designer dresses this card; pick another one first.'}

def _build(conn, *, category: str, scope: str, card_id: str | None=None, before: str | None=None, with_cards: bool=False, include_starred: bool=False) -> tuple[dict, _Target]:
    if scope not in SCOPES:
        raise invalid(f"Unknown purge {scope!r}; one of {', '.join(SCOPES)}.")
    if not category:
        raise invalid('A purge works inside one pack; name it.')
    day = _day(before)
    t = _gather(conn, category, scope, card_id=card_id, before=day, with_cards=with_cards)
    t.clips = _clips_of(conn, t)
    starred = {'frames': sum((1 for r in t.renders if r.get('starred'))), 'scenes': len(_ids_in(conn, 'SELECT id FROM scenes WHERE starred = 1 AND id IN ({in})', t.scenes)), 'videos': sum((1 for c in t.clips if c.get('starred')))}
    busy = _busy(conn, t)
    blocked: list[dict] = []
    if not _migrated(conn):
        blocked.append({'code': 'migration'})
    if busy:
        blocked.append({'code': 'busy', 'n': busy})
    if scope == 'card' and t.shared:
        blocked.append({'code': 'shared', 'n': len(t.shared), 'sets': [s['set_no'] for s in t.shared[:8]]})
    if scope == 'card' and t.cards & _house_models(conn, category):
        blocked.append({'code': 'house'})
    if any(starred.values()) and (not include_starred):
        blocked.append({'code': 'starred'})
    plan = {'scope': scope, 'category': category, 'before': day, 'with_cards': bool(with_cards), 'include_starred': bool(include_starred), 'counts': {'scenes': len(t.scenes), 'cards': len(t.cards), 'outfits': len(t.outfits), 'images': len(t.images), 'frames': len(t.renders), 'videos': len(t.clips)}, 'frame_bytes': sum((_bytes(r['file_path']) for r in t.renders)), 'starred': starred, 'held': t.held, 'shared_sets': t.shared, 'busy': busy, 'blocked': blocked, 'empty': not (t.scenes or t.cards or t.outfits or t.renders), 'covers_pack': bool(t.scenes) and len(t.scenes) == conn.execute('SELECT COUNT(*) FROM scenes WHERE category = ?', (category,)).fetchone()[0], 'token': _token(category, scope, t)}
    return (plan, t)

def plan(conn: sqlite3.Connection, **kwargs) -> dict:
    return _build(conn, **kwargs)[0]

def _raise_set_no_floor(conn) -> None:
    high = conn.execute('SELECT COALESCE(MAX(set_no), 0) FROM scenes').fetchone()[0]
    current = one(conn, 'SELECT value FROM app_settings WHERE key = ?', (SET_NO_FLOOR_KEY,))
    floor = max(int(high), int((current or {}).get('value') or 0))
    conn.execute('INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at', (SET_NO_FLOOR_KEY, str(floor), now_iso()))

def _archive_jobs(conn, jobs: list[dict]) -> None:
    if not jobs:
        return
    archive = db_path().parent / 'jobs-archive.jsonl'
    with archive.open('a', encoding='utf-8') as handle:
        for job in jobs:
            handle.write(json.dumps(job, ensure_ascii=False) + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    for chunk in _chunks({j['id'] for j in jobs}):
        conn.execute(f'DELETE FROM jobs WHERE id IN ({_marks(chunk)})', tuple(chunk))

def run(conn: sqlite3.Connection, *, token: str, **kwargs) -> dict:
    started = time.perf_counter()
    conn.commit()
    conn.execute('BEGIN IMMEDIATE')
    try:
        plan_, t = _build(conn, **kwargs)
        if token != plan_['token']:
            raise conflict('The catalogue changed since this preview. Nothing was removed; look at the new preview and confirm again.', plan_)
        if plan_['blocked']:
            raise conflict(' '.join((_REASONS[b['code']] for b in plan_['blocked'])), plan_)
        if plan_['empty']:
            conn.rollback()
            return {**plan_, 'removed': plan_['counts'], 'files_removed': 0, 'bytes_freed': 0, 'file_errors': 0, 'ms': 0}
        _raise_set_no_floor(conn)
        lab = _lab_rows(conn, t)
        retired = _finished_jobs(conn, t)
        _archive_jobs(conn, retired)
        if plan_['scope'] == 'pack':
            conn.execute('DELETE FROM app_settings WHERE key = ?', (f"designer.house.{plan_['category']}",))
        for chunk in _chunks({r['id'] for r in t.renders}):
            conn.execute(f'DELETE FROM renders WHERE id IN ({_marks(chunk)})', tuple(chunk))
        for chunk in _chunks(_lab_runs(conn, t)):
            conn.execute(f'DELETE FROM lab_runs WHERE id IN ({_marks(chunk)})', tuple(chunk))
        for chunk in _chunks(t.scenes):
            conn.execute(f'DELETE FROM scenes WHERE id IN ({_marks(chunk)})', tuple(chunk))
        for chunk in _chunks(t.cards):
            conn.execute(f'DELETE FROM cards WHERE id IN ({_marks(chunk)})', tuple(chunk))
            conn.execute(f"DELETE FROM plate_prompt_history WHERE subject_type = 'card' AND subject_id IN ({_marks(chunk)})", tuple(chunk))
        for chunk in _chunks(t.outfits):
            conn.execute(f'DELETE FROM outfits WHERE id IN ({_marks(chunk)})', tuple(chunk))
            conn.execute(f"DELETE FROM plate_prompt_history WHERE subject_type = 'outfit' AND subject_id IN ({_marks(chunk)})", tuple(chunk))
        conn.commit()
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise
    files = freed = errors = 0
    for render in [*t.renders, *[r for r in lab if r.get('file_path')]]:
        target = _frame_file(render['file_path'])
        if target is None:
            continue
        try:
            size = target.stat().st_size
            target.unlink()
            files += 1
            freed += size
        except FileNotFoundError:
            continue
        except OSError:
            errors += 1
    return {**plan_, 'removed': plan_['counts'], 'jobs_archived': len(retired), 'files_removed': files, 'bytes_freed': freed, 'file_errors': errors, 'ms': round((time.perf_counter() - started) * 1000)}

def cards(conn: sqlite3.Connection, category: str) -> list[dict]:
    return rows(conn, 'SELECT c.id, c.name, c.archived, c.created_at,   (SELECT COUNT(*) FROM scene_cast x WHERE x.card_id = c.id) AS scenes,   (SELECT COUNT(*) FROM outfits o WHERE o.card_id = c.id) AS outfits FROM cards c WHERE c.category = ? ORDER BY c.archived, c.name COLLATE NOCASE', (category,))
