from __future__ import annotations
import contextvars
import re
import threading
import time
from collections import defaultdict, deque
_RING: deque = deque(maxlen=50000)
_LOCK = threading.Lock()
_STARTED = time.time()
origin: contextvars.ContextVar[str] = contextvars.ContextVar('db_origin', default='')
SLOW_MS = 250.0
_LONG_SQL = 300

def record(sql: str, started: float, *, error: bool=False) -> dict:
    sample = {'sql': shape(sql) if len(sql) > _LONG_SQL else sql, 'ms': (time.perf_counter() - started) * 1000, 'at': time.time(), 'origin': origin.get() or f'background · {threading.current_thread().name}', 'error': error}
    with _LOCK:
        _RING.append(sample)
    return sample

def add_fetch(sample: dict | None, started: float) -> None:
    if sample is not None:
        sample['ms'] += (time.perf_counter() - started) * 1000
_SPACE = re.compile('\\s+')
_PLACEHOLDERS = re.compile('\\(\\s*\\?(?:\\s*,\\s*\\?)+\\s*\\)')
_NUMBER = re.compile('\\b\\d+\\b')

def shape(sql: str) -> str:
    text = _SPACE.sub(' ', sql).strip()
    text = _PLACEHOLDERS.sub('(?…)', text)
    text = _NUMBER.sub('N', text)
    return text[:220]

def _pct(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct / 100
    lo, hi = (int(k), min(int(k) + 1, len(ordered) - 1))
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)

def report(window_s: float | None=None, *, limit: int=40) -> dict:
    with _LOCK:
        events = list(_RING)
    if window_s:
        cutoff = time.time() - window_s
        events = [e for e in events if e['at'] >= cutoff]
    by_shape: dict[str, list[dict]] = defaultdict(list)
    by_origin: dict[str, list[float]] = defaultdict(list)
    for e in events:
        by_shape[shape(e['sql'])].append(e)
        by_origin[e['origin']].append(e['ms'])
    shapes = []
    for sql, group in by_shape.items():
        times = [e['ms'] for e in group]
        shapes.append({'sql': sql, 'calls': len(group), 'p50_ms': round(_pct(times, 50), 2), 'p95_ms': round(_pct(times, 95), 2), 'max_ms': round(max(times), 2), 'total_ms': round(sum(times), 1), 'errors': sum((1 for e in group if e['error']))})
    shapes.sort(key=lambda s: -s['total_ms'])
    origins = [{'origin': name, 'calls': len(times), 'total_ms': round(sum(times), 1), 'p95_ms': round(_pct(times, 95), 2), 'max_ms': round(max(times), 2)} for name, times in by_origin.items()]
    origins.sort(key=lambda o: -o['total_ms'])
    slowest = sorted(events, key=lambda e: -e['ms'])[:20]
    all_ms = [e['ms'] for e in events]
    return {'since': min((e['at'] for e in events), default=None), 'process_started': _STARTED, 'statements': len(events), 'p50_ms': round(_pct(all_ms, 50), 2), 'p95_ms': round(_pct(all_ms, 95), 2), 'slow': sum((1 for ms in all_ms if ms >= SLOW_MS)), 'slow_ms': SLOW_MS, 'shapes': shapes[:limit], 'origins': origins[:limit], 'slowest': [{'sql': shape(e['sql']), 'ms': round(e['ms'], 1), 'origin': e['origin'], 'at': e['at']} for e in slowest]}

def reset() -> None:
    with _LOCK:
        _RING.clear()
