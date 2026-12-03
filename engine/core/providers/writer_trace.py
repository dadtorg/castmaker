from __future__ import annotations
import hashlib
import json
import os
import pathlib
import threading
import time
from typing import Any
_LOCK = threading.Lock()
_REPO = pathlib.Path(__file__).resolve().parents[3]
_told: set[str] = set()

def _say(message: str) -> None:
    if message in _told:
        return
    _told.add(message)
    try:
        import logging
        logging.getLogger('app.writer_trace').warning('%s', message)
    except Exception:
        pass

def path() -> pathlib.Path | None:
    raw = (os.environ.get('CASTDEN_WRITER_TRACE') or '').strip()
    if not raw:
        return None
    target = pathlib.Path(raw).expanduser()
    try:
        resolved = target.resolve()
    except OSError:
        _say(f'writer trace path cannot be resolved, tracing off: {raw!r}')
        return None
    if resolved == _REPO or resolved.is_relative_to(_REPO):
        _say(f'writer trace REFUSED: {resolved} is inside the repository at {_REPO}. The trace carries full prompt text; the tree is in Dropbox and records_check.py stages untracked files for commit. Point CASTDEN_WRITER_TRACE outside the tree.')
        return None
    return resolved

def enabled() -> bool:
    return path() is not None

def _append(row: dict[str, Any]) -> None:
    try:
        target = path()
        if target is None:
            return
        row['at'] = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
        row['run'] = (os.environ.get('CASTDEN_WRITER_TRACE_RUN') or '').strip()
        line = json.dumps(row, ensure_ascii=False)
        with _LOCK:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('a', encoding='utf-8') as fh:
                fh.write(line + '\n')
    except Exception:
        pass

def _digest(text: str) -> str:
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()[:12]

def call(*, kind: str, provider: str, model: str, system: str, user: str, raw: str, attempt: int=1, usage: dict[str, Any] | None=None) -> None:
    if not enabled():
        return
    usage = usage or {}
    _append({'ev': 'call', 'kind': kind, 'provider': provider, 'model': model, 'attempt': int(attempt), 'system_chars': len(system or ''), 'system_sha': _digest(system), 'system': system or '', 'user_chars': len(user or ''), 'user': user or '', 'raw_chars': len(raw or ''), 'raw': raw or '', 'prompt_tokens': usage.get('prompt_tokens'), 'completion_tokens': usage.get('completion_tokens')})

def result(*, kind: str, provider: str, model: str, genre: str, out: dict[str, Any] | None) -> None:
    if not enabled():
        return
    body = dict(out or {})
    body.pop('_meta', None)
    _append({'ev': 'result', 'kind': kind, 'provider': provider, 'model': model, 'genre': genre or '', 'final': body})
