from __future__ import annotations
import json
import os
import re
import sqlite3
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from .. import genres
from ..db import now_iso
from . import app_settings, lora_installs as setup_tasks, workshop, workshop_files as weights_plan
ADDED_SETTING = 'pod_loras.added'
CONFIRM_WORD = setup_tasks.TASKS['lora_install']['confirm']
MAX_COST = 2.0
MAX_HOURLY = 2.0
_PLAN_TIMEOUT = 90
_API = 'https://civitai.com/api/v1'
_UNSAFE = re.compile('[^A-Za-z0-9_.-]')
_NAME = re.compile('^[A-Za-z0-9][A-Za-z0-9_.-]{0,180}$')
_DIGEST = re.compile('^[0-9a-f]{64}$')
COMPATIBLE_BASES = frozenset({'Krea 2', 'Krea 2 Turbo'})

class PodLoraError(ValueError):
    pass

def _fetch(url: str) -> dict:
    request = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise PodLoraError('CivitAI has no such model or version.') from None
        raise PodLoraError(f'CivitAI answered {exc.code}. Nothing was started.') from None
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        raise PodLoraError(f'CivitAI could not be read: {type(exc).__name__}. Nothing was started.') from None

def parse_link(link: str) -> tuple[int | None, int | None]:
    try:
        parts = urllib.parse.urlsplit(str(link or '').strip())
    except ValueError:
        parts = None
    host = (parts.hostname or '').lower() if parts else ''
    if not parts or parts.scheme != 'https' or (not (host == 'civitai.com' or host.endswith('.civitai.com'))):
        raise PodLoraError('Paste a civitai.com link to the LoRA.')
    query = urllib.parse.parse_qs(parts.query)
    version = (query.get('modelVersionId') or [''])[0]
    if version.isdigit():
        version_id: int | None = int(version)
    else:
        found = re.search('/(?:api/download/models|model-versions)/(\\d+)', parts.path)
        version_id = int(found.group(1)) if found else None
    found = re.search('/models/(\\d+)', parts.path)
    model_id = int(found.group(1)) if found and '/api/download/' not in parts.path else None
    if model_id is None and version_id is None:
        raise PodLoraError('That link does not name a CivitAI model.')
    return (model_id, version_id)

def describe(link: str) -> dict[str, Any]:
    model_id, version_id = parse_link(link)
    if version_id is None:
        listed = _fetch(f'{_API}/models/{model_id}').get('modelVersions') or []
        if not listed:
            raise PodLoraError('That model lists no version.')
        ours = [v for v in listed if str(v.get('baseModel') or '').strip() in COMPATIBLE_BASES and v.get('id')]
        if not ours:
            raise PodLoraError(f"Refused: none of this model's {len(listed)} versions is built for {' or '.join(sorted(COMPATIBLE_BASES))}.")
        version_id = int(ours[0]['id'])
    version = _fetch(f'{_API}/model-versions/{version_id}')
    model = _fetch(f"{_API}/models/{version.get('modelId') or model_id}")
    if model.get('type') != 'LORA':
        raise PodLoraError(f"That is a {model.get('type') or 'file of unknown type'}, not a LoRA.")
    if model.get('poi') is not False:
        raise PodLoraError("Refused: the publisher does not confirm this LoRA is free of a real person's likeness.")
    if not _fetch(f"{_API}/models?ids={version.get('modelId') or model_id}").get('items'):
        raise PodLoraError('Refused: CivitAI does not list this LoRA publicly.')
    rows = [f for f in version.get('files') or [] if str(f.get('name') or '').endswith('.safetensors')]
    rows = [f for f in rows if f.get('primary')] or rows
    if len(rows) != 1:
        raise PodLoraError('That version does not list exactly one .safetensors file.')
    row = rows[0]
    digest = str((row.get('hashes') or {}).get('SHA256') or '').lower()
    size = (row.get('sizeKB') or 0) * 1024
    if not _DIGEST.fullmatch(digest) or size <= 0 or size != int(size):
        raise PodLoraError("The publisher's metadata lacks an exact hash or size, so the file cannot be verified.")
    name = _UNSAFE.sub('_', str(row['name'])).lstrip('._-')
    if not _NAME.fullmatch(name):
        raise PodLoraError("That file's name cannot be stored on the drive.")
    base_model = str(version.get('baseModel') or '').strip()
    if base_model not in COMPATIBLE_BASES:
        raise PodLoraError(f"Refused: this LoRA is built for {base_model or 'an unnamed base model'}. Renders here use Krea 2 Turbo, which loads LoRAs for {' or '.join(sorted(COMPATIBLE_BASES))} only.")
    return {'file': name, 'bytes': int(size), 'sha256': digest, 'version_id': version_id, 'model_name': str(model.get('name') or name), 'base_model': base_model, 'url': f"https://civitai.com/api/download/models/{version_id}?fileId={row['id']}"}

def command(verb: str, manifest: Path) -> tuple[list[str], Path, dict[str, str]]:
    data = setup_tasks.data_root()
    if not (data / 'managed' / 'settings.json').is_file():
        raise PodLoraError('Finish setup first: there is no drive to install onto yet.')
    argv = [sys.executable, '-m', 'installer.managed.cli', verb, '--manifest', str(manifest), '--data-dir', str(data), '--max-cost', str(MAX_COST), '--max-hourly', str(MAX_HOURLY)]
    env = {k: v for k, v in os.environ.items() if not k.startswith('PYTHON')}
    return (argv, setup_tasks.REPOSITORY, {**env, 'PYTHONUNBUFFERED': '1'})

def module_id(found: dict[str, Any]) -> str:
    return f"lora-{found['version_id']}"

def write_manifest(found: dict[str, Any]) -> Path:
    module = module_id(found)
    document = {'schema': 1, 'module': module, 'version': '1', 'files': [{'group': module, 'path': f"loras/{found['file']}", 'bytes': found['bytes'], 'sha256': found['sha256'], 'url': found['url'], 'auth': 'civitai'}]}
    path = setup_tasks.log_dir() / f'{module}.manifest.json'
    path.write_text(json.dumps(document, indent=1), encoding='utf-8')
    return path

def _reason(stderr: str) -> str:
    lines = [line.strip() for line in (stderr or '').splitlines() if line.strip()]
    return lines[-1][:300] if lines else 'The installer gave no reason.'

def _plan(manifest: Path) -> dict[str, Any]:
    argv, cwd, env = command('module-plan', manifest)
    try:
        done = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True, timeout=_PLAN_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        raise PodLoraError(f'The installer could not be asked for a quote: {type(exc).__name__}.') from None
    if done.returncode:
        raise PodLoraError(_reason(done.stderr))
    try:
        plan = json.loads(done.stdout)
        return {'hourly': float(plan['download']['hourly']), 'cap': float(plan['max_total'])}
    except (ValueError, KeyError, TypeError):
        raise PodLoraError("The installer's quote could not be read. Nothing was started.") from None

def _checked(conn: sqlite3.Connection, link: str) -> dict[str, Any]:
    found = describe(link)
    report = workshop.available(conn)
    on_drive = found['file'] in set((report or {}).get('loras') or [])
    if found['file'] in official():
        raise PodLoraError(f"{found['file']} is an official LoRA of this installation.")
    if on_drive and found['file'] not in workshop.removed_files(conn):
        raise PodLoraError(f"{found['file']} is already on the drive.")
    return found

def lookup(conn: sqlite3.Connection, link: str) -> dict[str, Any]:
    found = _checked(conn, link)
    return {**found, 'cost': _plan(write_manifest(found))}

def official() -> dict[str, list[str]]:
    table, _unresolved, fault = weights_plan._required_for(list(genres.ids()))
    if fault:
        raise PodLoraError(fault)
    if not table:
        raise PodLoraError("The packs' recipes could not be read, so official LoRAs cannot be told from yours.")
    return {workshop._basename(name): list(row['genres']) for name, row in table.items() if row.get('genres')}

def _added(conn: sqlite3.Connection) -> dict[str, dict[str, Any]]:
    return dict((app_settings.get_json(conn, ADDED_SETTING) or {}).get('files') or {})

def _save_added(conn: sqlite3.Connection, added: dict[str, dict[str, Any]]) -> None:
    app_settings.set_json(conn, ADDED_SETTING, {'files': added})

def _log_tail(row: dict[str, Any]) -> str:
    try:
        return Path(row['log_path']).read_text(encoding='utf-8', errors='replace')[-600:].strip()
    except (OSError, KeyError, TypeError):
        return ''

def listing(conn: sqlite3.Connection) -> dict[str, Any]:
    report = workshop.available(conn)
    drive = set((report or {}).get('loras') or [])
    packs = official()
    gone = workshop.removed_files(conn)
    added = _added(conn)
    tasks = {row['id']: row for row in setup_tasks.list_for_host(conn)}
    rows: list[dict[str, Any]] = []
    for name in sorted(drive | set(added)):
        used_by = packs.get(workshop._basename(name))
        if used_by is None and name in gone:
            continue
        entry = added.get(name) or {}
        task = tasks.get(entry.get('task_id', ''))
        progress = ''
        if name in drive:
            state, error = ('on_drive', '')
        elif task and task['state'] in ('queued', 'running'):
            state, error = ('installing', '')
            progress = next((line for line in reversed(_log_tail(task).splitlines()) if line.strip()), '')
        else:
            state = 'failed'
            error = _log_tail(task) or task['error'] if task else 'The install did not finish.'
        rows.append({'file': name, 'source': 'official' if used_by is not None else 'yours', 'used_by': used_by or [], 'state': state, 'error': error, 'progress': progress, 'model_name': entry.get('model_name', ''), 'bytes': entry.get('bytes')})
    return {'reported': report is not None, 'reported_at': (report or {}).get('reported_at', ''), 'loras': rows, 'confirm_word': CONFIRM_WORD, 'settings': {gid: str(genres.registry().get(gid, {}).get('label') or gid) for gid in genres.ids()}}

def add(conn: sqlite3.Connection, link: str, confirm: str) -> dict[str, Any]:
    found = _checked(conn, link)
    try:
        task = setup_tasks.start(conn, 'lora_install', confirm, manifest=write_manifest(found))
    except setup_tasks.TaskRefused as exc:
        raise PodLoraError(str(exc)) from exc
    added = _added(conn)
    added[found['file']] = {'model_name': found['model_name'], 'bytes': found['bytes'], 'version_id': found['version_id'], 'base_model': found['base_model'], 'task_id': task.get('id', ''), 'added_at': now_iso()}
    _save_added(conn, added)
    workshop.set_removed(conn, found['file'], False)
    return listing(conn)

def remove(conn: sqlite3.Connection, file: str) -> dict[str, Any]:
    name = str(file or '').strip()
    if not name:
        raise PodLoraError('Name the LoRA to remove.')
    if workshop._basename(name) in official():
        raise PodLoraError(f"{name} is official: a setting's recipes load it, so it stays.")
    added = _added(conn)
    entry = added.get(name)
    if entry:
        running = {row['id'] for row in setup_tasks.running(conn)}
        if entry.get('task_id') in running:
            raise PodLoraError(f'{name} is still installing.')
        del added[name]
        _save_added(conn, added)
    workshop.set_removed(conn, name, True)
    return listing(conn)
