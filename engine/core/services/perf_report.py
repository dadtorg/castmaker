from __future__ import annotations
import json
import sqlite3
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
STEP_ORDER = ('card_write', 'card_prompt', 'card_looks', 'outfit_write', 'outfit_prompt', 'scene_plan', 'scene_direction', 'image_write', 'image_render', 'portrait_render', 'outfit_render')

def _pct(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100
    lo, hi = (int(k), min(int(k) + 1, len(ordered) - 1))
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)

def _when(stamp: str | None) -> datetime | None:
    if not stamp:
        return None
    try:
        parsed = datetime.fromisoformat(stamp.replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)

def _since(hours: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(hours=hours)

def steps(conn: sqlite3.Connection, hours: int=24, category: str | None=None) -> dict:
    cutoff = _since(hours).isoformat(timespec='milliseconds')
    sql = 'SELECT j.kind, j.lane, j.state, j.created_at, j.started_at, j.finished_at FROM jobs j WHERE j.created_at >= ?'
    params: tuple = (cutoff,)
    if category:
        sql += " AND COALESCE(  (SELECT c.category FROM cards c WHERE j.target_type = 'card' AND c.id = j.target_id),  (SELECT c.category FROM outfits o JOIN cards c ON c.id = o.card_id    WHERE j.target_type = 'outfit' AND o.id = j.target_id),  (SELECT s.category FROM scenes s WHERE j.target_type = 'scene' AND s.id = j.target_id),  (SELECT s.category FROM images i JOIN scenes s ON s.id = i.scene_id    WHERE j.target_type = 'image' AND i.id = j.target_id)) = ?"
        params += (category,)
    found = conn.execute(sql, params).fetchall()
    groups: dict[str, dict] = defaultdict(lambda: {'waits': [], 'runs': [], 'done': 0, 'error': 0, 'open': 0, 'lane': ''})
    for kind, lane, state, created, started, finished in found:
        g = groups[kind]
        g['lane'] = lane
        if state == 'done':
            g['done'] += 1
        elif state == 'error':
            g['error'] += 1
        else:
            g['open'] += 1
        c, s, f = (_when(created), _when(started), _when(finished))
        if c and s:
            g['waits'].append((s - c).total_seconds() * 1000)
        if s and f and (state == 'done'):
            g['runs'].append((f - s).total_seconds() * 1000)
    out = []
    for kind, g in groups.items():
        out.append({'kind': kind, 'lane': g['lane'], 'jobs': g['done'] + g['error'] + g['open'], 'done': g['done'], 'failed': g['error'], 'open': g['open'], 'wait_p50_ms': round(_pct(g['waits'], 50)), 'run_p50_ms': round(_pct(g['runs'], 50)), 'run_p95_ms': round(_pct(g['runs'], 95)), 'run_max_ms': round(max(g['runs'], default=0))})
    order = list(STEP_ORDER)
    out.sort(key=lambda r: (order.index(r['kind']) if r['kind'] in order else len(order), r['kind']))
    return {'hours': hours, 'category': category or '', 'steps': out}

def _lines_backwards(path: Path, chunk: int=1 << 16):
    with path.open('rb') as handle:
        handle.seek(0, 2)
        position = handle.tell()
        tail = b''
        while position > 0:
            step = min(chunk, position)
            position -= step
            handle.seek(position)
            block = handle.read(step) + tail
            lines = block.split(b'\n')
            tail = lines[0]
            for line in reversed(lines[1:]):
                if line.strip():
                    yield line
        if tail.strip():
            yield tail

def writer(hours: int=24) -> dict:
    from ..providers import writer_ledger
    path = writer_ledger.ledger_path()
    cutoff = _since(hours)
    groups: dict[tuple, dict] = defaultdict(lambda: {'ms': [], 'calls': 0, 'failed': 0, 'prompt': 0, 'completion': 0, 'cached': 0})
    read = 0
    if path.is_file():
        for raw in _lines_backwards(path):
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            at = _when(entry.get('at'))
            if at is None:
                continue
            if at < cutoff:
                break
            read += 1
            g = groups[entry.get('provider') or '', entry.get('model') or '']
            g['calls'] += 1
            if not entry.get('ok'):
                g['failed'] += 1
            if entry.get('duration_ms') is not None:
                g['ms'].append(float(entry['duration_ms']))
            g['prompt'] += int(entry.get('prompt_tokens') or 0)
            g['completion'] += int(entry.get('completion_tokens') or 0)
            g['cached'] += int(entry.get('cached_tokens') or 0)
    models = []
    for (provider, model), g in groups.items():
        calls = g['calls'] or 1
        models.append({'provider': provider, 'model': model, 'calls': g['calls'], 'failed': g['failed'], 'p50_ms': round(_pct(g['ms'], 50)), 'p95_ms': round(_pct(g['ms'], 95)), 'max_ms': round(max(g['ms'], default=0)), 'prompt_tokens_avg': round(g['prompt'] / calls), 'completion_tokens_avg': round(g['completion'] / calls), 'cached_share': round(g['cached'] / g['prompt'], 3) if g['prompt'] else 0})
    models.sort(key=lambda m: -m['calls'])
    return {'hours': hours, 'calls': read, 'models': models, 'ledger': str(path)}
