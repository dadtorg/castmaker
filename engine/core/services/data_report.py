from __future__ import annotations
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from . import provenance_store
_COUNT_TABLES = ('cards', 'outfits', 'scenes', 'locations', 'scene_cast', 'images', 'renders', 'jobs', 'prompt_history', 'plate_prompt_history', 'lab_runs', 'lab_renders', 'prompt_overrides', 'labels', 'story_beats', 'package_versions')

def _table_counts(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for name in _COUNT_TABLES:
        try:
            n = conn.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]
        except sqlite3.Error:
            continue
        out.append({'table': name, 'rows': n})
    return sorted(out, key=lambda r: -r['rows'])

def _bytes(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0

def _database(conn: sqlite3.Connection) -> dict:
    from .. import db
    main = db.db_path()
    wal = Path(str(main) + '-wal')
    shm = Path(str(main) + '-shm')
    try:
        applied = conn.execute('SELECT name FROM schema_migrations ORDER BY name DESC LIMIT 1').fetchone()
        last = applied[0] if applied else ''
    except sqlite3.Error:
        last = ''
    return {'path': str(main), 'bytes': _bytes(main), 'wal_bytes': _bytes(wal), 'shm_bytes': _bytes(shm), 'last_migration': last, 'tables': _table_counts(conn)}

def _frames(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT file_path FROM renders WHERE COALESCE(file_path,'') <> ''").fetchall()
    from .. import db as _db
    in_tree = _db.render_dir()
    total = present = missing = 0
    size = 0
    for rel, in rows:
        total += 1
        name = Path(rel).name
        path = in_tree / name
        if path and Path(path).exists():
            present += 1
            size += _bytes(Path(path))
        else:
            missing += 1
    return {'rows': total, 'present': present, 'missing_on_this_machine': missing, 'bytes': size}
_ORPHAN_WHERE = "(r.subject_type = 'image'  AND NOT EXISTS (SELECT 1 FROM images  i WHERE i.id = r.subject_id)) OR (r.subject_type = 'card'   AND NOT EXISTS (SELECT 1 FROM cards   c WHERE c.id = r.subject_id)) OR (r.subject_type = 'outfit' AND NOT EXISTS (SELECT 1 FROM outfits o WHERE o.id = r.subject_id))"
_KEEP_STARRED = ' AND COALESCE(r.starred, 0) = 0'

def orphan_rows(conn: sqlite3.Connection) -> list[dict]:
    try:
        return [{'id': r[0], 'file_path': r[1]} for r in conn.execute(f"SELECT r.id, COALESCE(r.file_path,'') FROM renders r WHERE ({_ORPHAN_WHERE}){_KEEP_STARRED}").fetchall()]
    except sqlite3.Error:
        return []

def _frame_path(name: str):
    from .. import db as _db
    if not name:
        return None
    leaf = Path(name).name
    in_tree = _db.render_dir()
    candidate = in_tree / leaf
    return candidate if candidate.exists() else None

def prune_orphans(conn: sqlite3.Connection, *, delete_files: bool, confirm_count: int) -> dict:
    rows_ = orphan_rows(conn)
    if confirm_count != len(rows_):
        return {'removed_rows': 0, 'removed_files': 0, 'bytes_freed': 0, 'refused': f'The plan said {confirm_count} and there are now {len(rows_)}. Nothing was removed — reload and try again.'}
    removed_files = freed = 0
    if delete_files:
        for row in rows_:
            path = _frame_path(row['file_path'])
            if path is None:
                continue
            try:
                size = path.stat().st_size
                path.unlink()
                removed_files += 1
                freed += size
            except OSError:
                continue
    conn.executemany('DELETE FROM renders WHERE id = ?', [(r['id'],) for r in rows_])
    conn.commit()
    return {'removed_rows': len(rows_), 'removed_files': removed_files, 'bytes_freed': freed, 'refused': ''}

def job_cutoff(keep_days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=keep_days)).isoformat(timespec='milliseconds')
RETIRABLE_JOBS = "state IN ('done', 'cancelled') AND COALESCE(finished_at, created_at) < ?"

def retirable_jobs(conn: sqlite3.Connection, keep_days: int) -> list[dict]:
    return [dict(r) for r in conn.execute(f'SELECT * FROM jobs WHERE {RETIRABLE_JOBS} ORDER BY created_at', (job_cutoff(keep_days),)).fetchall()]

def prune_plan(conn: sqlite3.Connection, keep_days: int=30) -> dict:
    try:
        jobs = conn.execute(f'SELECT COUNT(*) FROM jobs WHERE {RETIRABLE_JOBS}', (job_cutoff(keep_days),)).fetchone()[0]
    except sqlite3.Error:
        jobs = 0
    try:
        orphans = conn.execute("SELECT COUNT(*) FROM renders r WHERE (r.subject_type = 'image'  AND NOT EXISTS (SELECT 1 FROM images  i WHERE i.id = r.subject_id)) OR (r.subject_type = 'card'   AND NOT EXISTS (SELECT 1 FROM cards   c WHERE c.id = r.subject_id)) OR (r.subject_type = 'outfit' AND NOT EXISTS (SELECT 1 FROM outfits o WHERE o.id = r.subject_id))").fetchone()[0]
    except sqlite3.Error:
        orphans = 0
    removable = orphan_rows(conn)
    orphan_bytes = 0
    for row in removable:
        path = _frame_path(row['file_path'])
        if path is not None:
            try:
                orphan_bytes += path.stat().st_size
            except OSError:
                pass
    starred_kept = max(0, orphans - len(removable))
    return {'keep_days': int(keep_days), 'orphan_removable': len(removable), 'orphan_bytes': orphan_bytes, 'orphan_starred_kept': starred_kept, 'categories': [{'id': 'jobs', 'label': 'Finished job rows', 'count': jobs, 'detail': f"Finished more than {keep_days} days ago. Failed jobs stay, because a shot's error badge reads them. Text only."}, {'id': 'orphan_renders', 'label': 'Orphaned render rows', 'count': orphans, 'detail': 'The subject was archived. Removes the row, never the file — the pixels stay exactly where they are.'}], 'never_removed': 'No frame is ever deleted here, rated or not. A frame nobody has judged is work in progress.'}

def _store_bytes() -> int:
    from .. import db
    main = db.db_path()
    return sum((_bytes(Path(str(main) + suffix)) for suffix in ('', '-wal', '-shm')))

def health(conn: sqlite3.Connection) -> dict:
    from .. import db
    started = time.perf_counter()
    check = [r[0] for r in conn.execute('PRAGMA quick_check(20)').fetchall()]
    broken_links = [dict(table=r[0], rowid=r[1], parent=r[2]) for r in conn.execute('PRAGMA foreign_key_check').fetchall()[:50]]
    page_size = conn.execute('PRAGMA page_size').fetchone()[0]
    free_pages = conn.execute('PRAGMA freelist_count').fetchone()[0]
    base = db.render_dir()
    referenced = {Path(r[0]).name for r in conn.execute("SELECT file_path FROM renders WHERE COALESCE(file_path, '') <> ''").fetchall()}
    try:
        referenced |= {Path(r[0]).name for r in conn.execute("SELECT file_path FROM lab_renders WHERE COALESCE(file_path, '') <> ''").fetchall()}
    except sqlite3.Error:
        pass
    untracked = untracked_bytes = 0
    if base.is_dir():
        for entry in os.scandir(base):
            if entry.is_file(follow_symlinks=False) and entry.name not in referenced:
                untracked += 1
                untracked_bytes += entry.stat(follow_symlinks=False).st_size
    frames = _frames(conn)
    return {'ok': check == ['ok'] and (not broken_links), 'integrity': check, 'broken_links': broken_links, 'free_bytes': free_pages * page_size, 'wal_bytes': _bytes(Path(str(db.db_path()) + '-wal')), 'frames_missing': frames['missing_on_this_machine'], 'files_without_row': untracked, 'files_without_row_bytes': untracked_bytes, 'ms': round((time.perf_counter() - started) * 1000)}

def compact_refusal(conn: sqlite3.Connection) -> str:
    import shutil
    from .. import db
    running = conn.execute("SELECT COUNT(*) FROM jobs WHERE state = 'running'").fetchone()[0]
    if running:
        return f'{running} job(s) are running. Compact when nothing is running, so no write waits behind it.'
    free = shutil.disk_usage(db.db_path().parent).free
    if free < 2 * _store_bytes():
        return 'There is not enough free disk for a second copy of the file.'
    return ''

def compact(conn: sqlite3.Connection) -> dict:
    from ..errors import conflict
    refusal = compact_refusal(conn)
    if refusal:
        raise conflict(refusal)
    started = time.perf_counter()
    before = _store_bytes()
    conn.commit()
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
    conn.execute('VACUUM')
    conn.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchall()
    conn.execute('PRAGMA optimize')
    conn.commit()
    after = _store_bytes()
    return {'bytes_before': before, 'bytes_after': after, 'bytes_freed': max(0, before - after), 'ms': round((time.perf_counter() - started) * 1000)}

def run(conn: sqlite3.Connection) -> dict:
    return {'database': _database(conn), 'frames': _frames(conn), 'prune': prune_plan(conn), 'shrink': provenance_store.plan(conn)}
