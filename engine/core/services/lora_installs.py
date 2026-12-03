""""""
from __future__ import annotations
import os
import sqlite3
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any
from engine import runtime
from . import app_settings
TASKS: dict[str, dict[str, str]] = {'lora_install': {'confirm': 'INSTALL'}}
REPOSITORY = Path(__file__).resolve().parents[3]
UNFINISHED_AFTER_SECONDS = 3 * 3600
_SETTING = 'pod_loras.tasks'
_LIVE: dict[str, subprocess.Popen] = {}

class TaskRefused(ValueError):
    """"""

def data_root() -> Path:
    return runtime().data_dir.parent

def log_dir() -> Path:
    folder = data_root() / 'managed' / 'lora-installs'
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder

def _rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return list((app_settings.get_json(conn, _SETTING) or {}).get('tasks') or [])

def _recorded_state(row: dict[str, Any]) -> str:
    from installer.managed.orchestrator import InstallationError
    from installer.managed.store import ManagedStore, StoreError
    try:
        run = ManagedStore(data_root()).latest_run(f"module:{row['module']}")
    except (InstallationError, StoreError, OSError):
        return 'failed'
    if run and run.get('status') == 'succeeded':
        return 'done'
    if run and run.get('status') == 'running' and time.time() - float(row.get('started_at') or 0) < UNFINISHED_AFTER_SECONDS:
        return 'running'
    return 'failed'

def _state(row: dict[str, Any]) -> str:
    process = _LIVE.get(row['id'])
    if process is None:
        return _recorded_state(row)
    code = process.poll()
    if code is None:
        return 'running'
    return 'done' if code == 0 else 'failed'

def list_for_host(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [{**row, 'state': _state(row)} for row in _rows(conn)]

def running(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [row for row in list_for_host(conn) if row['state'] == 'running']

def start(conn: sqlite3.Connection, kind: str, confirm: str='', *, manifest: Path | None=None) -> dict[str, Any]:
    spec = TASKS.get(kind)
    if spec is None:
        raise TaskRefused(f'{kind} is not a task here.')
    if confirm != spec['confirm']:
        raise TaskRefused(f"This spends money. Type {spec['confirm']} to confirm.")
    if manifest is None:
        raise TaskRefused('Add a LoRA from Settings > RunPod: this task needs its file.')
    if running(conn):
        raise TaskRefused('Another LoRA is still installing. Add this one when it finishes.')
    from . import pod_loras
    argv, cwd, env = pod_loras.command('module-install', manifest)
    task_id = 'lit_' + uuid.uuid4().hex[:16]
    path = log_dir() / f'{task_id}.log'
    detached = ({'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0x08000000) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0x00000200)}
                if os.name == 'nt' else {'start_new_session': True})
    with path.open('ab') as log:
        process = subprocess.Popen([*argv, '--yes'], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, close_fds=True, **detached)
    _LIVE[task_id] = process
    row = {'id': task_id, 'module': Path(manifest).name.split('.manifest.json')[0], 'log_path': str(path), 'error': '', 'started_at': time.time()}
    app_settings.set_json(conn, _SETTING, {'tasks': [*_rows(conn), row][-50:]})
    return {**row, 'state': 'running'}
