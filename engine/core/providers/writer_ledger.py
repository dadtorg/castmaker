from __future__ import annotations
import json
import os
import threading
import time
from pathlib import Path
from typing import Any
_LOCK = threading.Lock()

def _local_ledger() -> Path:
    from engine import runtime
    return runtime().data_dir / 'writer_calls.jsonl'

def ledger_path() -> Path:
    named = os.environ.get('CASTDEN_WRITER_LEDGER')
    if named:
        return Path(named)
    return _local_ledger()

def record(*, provider: str, model: str, kind: str, ok: bool, duration_ms: int | float | None=None, usage: dict[str, Any] | None=None, request_id: str='', error: str='', attempts: int=1, lab: bool=False, host: str='') -> None:
    try:
        usage = usage or {}
        completion_detail = usage.get('completion_tokens_details') or {}
        prompt_detail = usage.get('prompt_tokens_details') or {}
        row = {'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'provider': provider, 'model': model, 'kind': kind, 'ok': bool(ok), 'duration_ms': int(duration_ms) if duration_ms is not None else None, 'prompt_tokens': usage.get('prompt_tokens'), 'completion_tokens': usage.get('completion_tokens'), 'reasoning_tokens': completion_detail.get('reasoning_tokens'), 'cached_tokens': prompt_detail.get('cached_tokens'), 'request_id': request_id or ''}
        if error:
            row['error'] = error[:300]
        if attempts > 1:
            row['attempts'] = int(attempts)
        if lab:
            row['lab'] = True
        if host:
            row['host'] = str(host)[:80]
        path = ledger_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + '\n')
    except Exception:
        pass
