from __future__ import annotations
import hashlib
import json
import os
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from ..db import render_dir
from .data_report import _COUNT_TABLES

BACKUP_DIR = 'backups'
RENDER_SUFFIXES = frozenset({'.png', '.jpg', '.jpeg', '.webp'})
_BUSY = threading.RLock()

def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')

def _backups_root(data_root: Path) -> Path:
    return data_root / BACKUP_DIR

def assert_outside_checkout(data_root: Path) -> None:
    from installer.runtime import is_inside_checkout
    if is_inside_checkout(data_root):
        raise RuntimeError('The data folder is inside the application checkout. Backups refuse to run until this is fixed in setup.')

def _entry(data_root: Path, name: str) -> Path:
    if not name or not isinstance(name, str) or any((c in name for c in '/\\:')) or name in ('.', '..') or Path(name).name != name:
        raise RuntimeError('Invalid backup name.')
    root = _backups_root(data_root).resolve()
    entry = (root / name).resolve()
    if entry.parent != root:
        raise RuntimeError('Invalid backup name.')
    return entry

def _table_counts(conn: sqlite3.Connection) -> dict[str, int]:
    out: dict[str, int] = {}
    for name in _COUNT_TABLES:
        try:
            out[name] = conn.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0]
        except sqlite3.Error:
            continue
    return out

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()

def _copy_renders(source: Path, target: Path) -> tuple[int, int]:
    count = 0
    total = 0
    target.mkdir(parents=True, exist_ok=True)
    if not source.is_dir():
        return (0, 0)
    for path in source.rglob('*'):
        if path.is_symlink() or not path.is_file() or path.suffix.lower() not in RENDER_SUFFIXES:
            continue
        dest = target / path.relative_to(source)
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(path, dest)
        except OSError:
            shutil.copy2(path, dest)
        count += 1
        total += dest.stat().st_size
    return (count, total)

def create(data_root: Path) -> dict:
    if not _BUSY.acquire(blocking=False):
        raise RuntimeError('A backup or restore is already running. Try again when it finishes.')
    try:
        return _create(data_root)
    finally:
        _BUSY.release()

def _create(data_root: Path) -> dict:
    assert_outside_checkout(data_root)
    source_db = data_root / 'catalog.db'
    if not source_db.is_file():
        raise RuntimeError('There is no catalog to back up yet.')
    root = _backups_root(data_root)
    root.mkdir(parents=True, exist_ok=True)
    name = _timestamp()
    target = root / name
    while target.exists():
        name = _timestamp() + '-' + os.urandom(3).hex()
        target = root / name
    target.mkdir(parents=True)
    target_db = target / 'catalog.db'
    with sqlite3.connect(source_db.resolve().as_uri() + '?mode=ro', uri=True, timeout=10) as source:
        with sqlite3.connect(target_db) as dest:
            source.backup(dest)
    render_count, render_bytes = _copy_renders(render_dir(), target / 'renders')
    with sqlite3.connect(target_db.resolve().as_uri() + '?mode=ro', uri=True, timeout=10) as check:
        counts = _table_counts(check)
    manifest = {'name': name, 'created_at': datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
        'db_sha256': _sha256(target_db), 'db_bytes': target_db.stat().st_size, 'tables': counts,
        'render_files': render_count, 'render_bytes': render_bytes}
    (target / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    return manifest

def _manifest(data_root: Path, name: str) -> dict:
    path = _entry(data_root, name) / 'manifest.json'
    if not path.is_file():
        raise RuntimeError('This backup could not be found.')
    return json.loads(path.read_text(encoding='utf-8'))

def verify(data_root: Path, name: str) -> dict:
    entry = _entry(data_root, name)
    manifest = _manifest(data_root, name)
    db_file = entry / 'catalog.db'
    if not db_file.is_file():
        return {'ok': False, 'reason': 'The backup database file is missing.'}
    if _sha256(db_file) != manifest.get('db_sha256'):
        return {'ok': False, 'reason': 'The backup database no longer matches its recorded checksum.'}
    try:
        with sqlite3.connect(db_file.resolve().as_uri() + '?mode=ro', uri=True, timeout=10) as check:
            integrity = check.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity != 'ok':
                return {'ok': False, 'reason': f'The backup database failed its integrity check: {integrity}'}
            counts = _table_counts(check)
    except sqlite3.Error as exc:
        return {'ok': False, 'reason': f'The backup database could not be opened: {exc}'}
    if counts != manifest.get('tables'):
        return {'ok': False, 'reason': 'The backup row counts no longer match its manifest.'}
    return {'ok': True, 'reason': ''}

def list_backups(data_root: Path) -> list[dict]:
    root = _backups_root(data_root)
    if not root.is_dir():
        return []
    out = []
    for entry in sorted(root.iterdir(), reverse=True):
        manifest_path = entry / 'manifest.json'
        if entry.is_dir() and manifest_path.is_file():
            try:
                out.append(json.loads(manifest_path.read_text(encoding='utf-8')))
            except (OSError, ValueError):
                continue
    return out

_MARKER = '.restore-in-progress.json'

def _link_or_copy(source, target):
    try:
        os.link(source, target)
    except OSError:
        shutil.copy2(source, target)

def _count_files(root: Path) -> int:
    if not root.is_dir():
        return 0
    return sum((1 for path in root.rglob('*') if path.is_file() and (not path.is_symlink()) and path.suffix.lower() in RENDER_SUFFIXES))

def _write_marker(data_root: Path, state: dict) -> None:
    staged = data_root / (_MARKER + '.tmp')
    with staged.open('w', encoding='utf-8') as stream:
        stream.write(json.dumps(state))
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(staged, data_root / _MARKER)

def _discard_staging(data_root: Path) -> None:
    (data_root / '.catalog.db.restoring').unlink(missing_ok=True)
    shutil.rmtree(data_root / '.renders.restoring', ignore_errors=True)

def _finish_renders(data_root: Path) -> None:
    live = render_dir()
    staged = data_root / '.renders.restoring'
    previous = data_root / '.renders.pre-restore'
    if staged.exists():
        if live.exists():
            if previous.exists():
                shutil.rmtree(previous)
            os.rename(live, previous)
        os.rename(staged, live)
    if previous.exists():
        shutil.rmtree(previous, ignore_errors=True)

def swap(data_root: Path, name: str, *, rollback_to: str | None=None) -> None:
    entry = _entry(data_root, name)
    source_db = entry / 'catalog.db'
    if not source_db.is_file():
        raise RuntimeError('This backup has no database to restore.')
    _discard_staging(data_root)
    staged_db = data_root / '.catalog.db.restoring'
    shutil.copy2(source_db, staged_db)
    staged_renders = data_root / '.renders.restoring'
    backup_renders = entry / 'renders'
    if backup_renders.is_dir():
        shutil.copytree(backup_renders, staged_renders, copy_function=_link_or_copy)
    else:
        staged_renders.mkdir(parents=True, exist_ok=True)
    state = {'backup': name, 'rollback_to': rollback_to, 'phase': 'staged'}
    _write_marker(data_root, state)
    live_db = data_root / 'catalog.db'
    os.replace(staged_db, live_db)
    for suffix in ('-wal', '-shm'):
        Path(str(live_db) + suffix).unlink(missing_ok=True)
    _write_marker(data_root, {**state, 'phase': 'db-swapped'})
    _finish_renders(data_root)
    (data_root / _MARKER).unlink(missing_ok=True)

def verify_live(data_root: Path, name: str) -> dict:
    manifest = _manifest(data_root, name)
    live_db = data_root / 'catalog.db'
    if not live_db.is_file():
        return {'ok': False, 'reason': 'The live catalog database is missing.'}
    if _sha256(live_db) != manifest.get('db_sha256'):
        return {'ok': False, 'reason': 'The restored catalog does not match the backup it came from.'}
    try:
        with sqlite3.connect(live_db.resolve().as_uri() + '?mode=ro', uri=True, timeout=10) as check:
            integrity = check.execute('PRAGMA integrity_check').fetchone()[0]
            if integrity != 'ok':
                return {'ok': False, 'reason': f'The restored catalog failed its integrity check: {integrity}'}
            counts = _table_counts(check)
    except sqlite3.Error as exc:
        return {'ok': False, 'reason': f'The restored catalog could not be opened: {exc}'}
    if counts != manifest.get('tables'):
        return {'ok': False, 'reason': 'The restored catalog row counts do not match the backup.'}
    if _count_files(render_dir()) != manifest.get('render_files'):
        return {'ok': False, 'reason': 'The restored render files do not match the backup.'}
    return {'ok': True, 'reason': ''}

def recover(data_root: Path) -> dict | None:
    marker = data_root / _MARKER
    if not marker.is_file():
        return None
    try:
        state = json.loads(marker.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'ok': False, 'recovered': 'unreadable', 'reason': 'An interrupted restore left a record that cannot be read.'}
    if state.get('phase') == 'unverified':
        return {'ok': False, 'recovered': 'failed', 'backup': state.get('backup'), 'reason': state.get('reason') or 'An earlier restore could not be verified.'}
    if state.get('phase') == 'staged':
        _discard_staging(data_root)
        marker.unlink(missing_ok=True)
        return {'ok': True, 'recovered': 'discarded', 'backup': state.get('backup')}
    try:
        _finish_renders(data_root)
        outcome = verify_live(data_root, state['backup'])
    except Exception as exc:
        outcome = {'ok': False, 'reason': f'The interrupted restore could not be finished: {type(exc).__name__}.'}
    if outcome['ok']:
        marker.unlink(missing_ok=True)
        return {'ok': True, 'recovered': 'completed', 'backup': state['backup'], 'verify': outcome}
    back = None
    if state.get('rollback_to'):
        try:
            swap(data_root, state['rollback_to'])
            back = verify_live(data_root, state['rollback_to'])
        except Exception as exc:
            back = {'ok': False, 'reason': f'The rollback could not complete: {type(exc).__name__}.'}
        if back['ok']:
            return {'ok': True, 'recovered': 'rolled_back', 'backup': state['backup'], 'verify': outcome, 'rollback_verify': back}
    _write_marker(data_root, {'backup': state.get('backup'), 'rollback_to': None, 'phase': 'unverified', 'reason': (back or outcome).get('reason', '')})
    return {'ok': False, 'recovered': 'failed', 'backup': state['backup'], 'verify': outcome, 'rollback_verify': back}

async def restore(data_root: Path, *, name: str, confirm_name: str, conn: sqlite3.Connection, stop, start) -> dict:
    if confirm_name != name:
        return {'ok': False, 'refused': 'Confirm the exact backup name before restoring.', 'rolled_back': False}
    entry = _entry(data_root, name)
    if not entry.is_dir():
        return {'ok': False, 'refused': 'This backup could not be found.', 'rolled_back': False}
    active = conn.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]
    if active:
        return {'ok': False, 'refused': f'{active} job(s) are queued or running. Wait for them to finish before restoring.', 'rolled_back': False}
    if not _BUSY.acquire(blocking=False):
        return {'ok': False, 'refused': 'A backup or restore is already running. Try again when it finishes.', 'rolled_back': False}
    try:
        return await _restore(data_root, name, stop, start)
    finally:
        _BUSY.release()

async def _restore(data_root: Path, name: str, stop, start) -> dict:
    pre_restore = _create(data_root)
    await stop()
    result = None
    try:
        try:
            swap(data_root, name, rollback_to=pre_restore['name'])
            outcome = verify_live(data_root, name)
        except Exception as exc:
            outcome = {'ok': False, 'reason': f'The restore could not complete: {type(exc).__name__}.'}
        if outcome['ok']:
            result = {'ok': True, 'refused': '', 'rolled_back': False, 'pre_restore_backup': pre_restore['name'], 'verify': outcome}
        else:
            try:
                swap(data_root, pre_restore['name'])
                rollback_outcome = verify_live(data_root, pre_restore['name'])
            except Exception as exc:
                rollback_outcome = {'ok': False, 'reason': f'The rollback could not complete: {type(exc).__name__}.'}
            if not rollback_outcome['ok']:
                _write_marker(data_root, {'backup': pre_restore['name'], 'rollback_to': None, 'phase': 'unverified', 'reason': rollback_outcome.get('reason', '')})
            result = {'ok': False, 'refused': '', 'rolled_back': rollback_outcome['ok'], 'pre_restore_backup': pre_restore['name'],
                'verify': outcome, 'rollback_verify': rollback_outcome}
    finally:
        try:
            await start()
        except Exception as exc:
            if result is None:
                raise
            result['restart_error'] = str(exc)
    return result
