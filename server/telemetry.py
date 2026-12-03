""""""
from __future__ import annotations

import asyncio
import re
import threading
import time
from collections import defaultdict, deque
from typing import Iterable

from engine.core import db_timing

MAX_EVENTS = 4000
SLOW_MS = 400.0
BURST_WINDOW_S = 10.0
BURST_MIN = 40
LOOP_LAG_INTERVAL_S = 0.25

_lock = threading.Lock()
_events: deque[dict] = deque(maxlen=MAX_EVENTS)
_loop_samples: deque[dict] = deque(maxlen=MAX_EVENTS)

_ID = re.compile(r"/[A-Za-z]+_[0-9a-f]{6,}")
_BARE_HEX = re.compile(r"/[0-9a-f]{12,}")

def route_of(path: str) -> str:
    return _BARE_HEX.sub("/{id}", _ID.sub("/{id}", path))

def record(*, source: str, route: str, method: str, status: int, ms: float, at: float | None = None) -> None:
    with _lock:
        _events.append({
            "source": source, "route": route, "method": method,
            "status": int(status), "ms": round(float(ms), 1),
            "at": at if at is not None else time.time(),
        })

def record_many(events: Iterable[dict], *, source: str) -> int:
    kept = 0
    for raw in events:
        if not isinstance(raw, dict):
            continue
        try:
            ms = float(raw.get("ms") or 0)
            status = int(raw.get("status") or 0)
        except (TypeError, ValueError):
            continue
        route = route_of(str(raw.get("route") or "")[:200])
        if not route:
            continue
        at = raw.get("at")
        record(source=source, route=route, method=str(raw.get("method") or "GET")[:10],
               status=status, ms=max(0.0, min(ms, 600_000.0)),
               at=float(at) / 1000.0 if isinstance(at, (int, float)) else None)
        kept += 1
    return kept

def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(pct / 100.0 * len(ordered) + 0.5)) - 1)
    return ordered[max(0, index)]

def loop_lag(window_s: float | None = None) -> dict:
    with _lock:
        samples = list(_loop_samples)
    if window_s:
        cutoff = time.time() - window_s
        samples = [sample for sample in samples if sample["at"] >= cutoff]
    times = [sample["ms"] for sample in samples]
    return {"samples": len(times), "p95_ms": round(_percentile(times, 95), 1) if times else 0,
            "max_ms": max(times, default=0), "recent": samples[-40:]}

def report(window_s: float | None = None) -> dict:
    with _lock:
        events = list(_events)
    if window_s:
        cutoff = time.time() - window_s
        events = [e for e in events if e["at"] >= cutoff]
    if not events:
        return {"loop_lag": loop_lag(window_s), "events": 0, "since": None, "routes": [],
                "slow": [], "errors": [], "bursts": [],
                "thresholds": {"slow_ms": SLOW_MS, "burst": [BURST_MIN, BURST_WINDOW_S]}}
    by_route: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for e in events:
        by_route[(e["source"], e["route"])].append(e)
    routes = []
    for (source, route), group in by_route.items():
        times = [e["ms"] for e in group]
        routes.append({"source": source, "route": route, "calls": len(group),
            "p50_ms": round(_percentile(times, 50), 1), "p95_ms": round(_percentile(times, 95), 1),
            "max_ms": round(max(times), 1), "total_ms": round(sum(times), 1),
            "errors": sum(1 for e in group if e["status"] >= 400 or e["status"] == 0)})
    routes.sort(key=lambda r: r["total_ms"], reverse=True)
    slow = sorted((e for e in events if e["ms"] >= SLOW_MS), key=lambda e: e["ms"], reverse=True)[:25]
    errors = [e for e in events if e["status"] >= 400 or e["status"] == 0][-25:]
    bursts = []
    for (source, route), group in by_route.items():
        stamps = sorted(e["at"] for e in group)
        start = 0
        peak = 0
        peak_at = 0.0
        for end in range(len(stamps)):
            while stamps[end] - stamps[start] > BURST_WINDOW_S:
                start += 1
            if end - start + 1 > peak:
                peak = end - start + 1
                peak_at = stamps[end]
        if peak >= BURST_MIN:
            bursts.append({"source": source, "route": route, "peak": peak, "window_s": BURST_WINDOW_S, "at": peak_at})
    bursts.sort(key=lambda b: b["peak"], reverse=True)
    return {"loop_lag": loop_lag(window_s), "events": len(events), "since": min(e["at"] for e in events),
            "routes": routes[:40], "slow": slow, "errors": errors, "bursts": bursts,
            "thresholds": {"slow_ms": SLOW_MS, "burst": [BURST_MIN, BURST_WINDOW_S]}}

def reset() -> None:
    with _lock:
        _events.clear()
        _loop_samples.clear()

class LoopLagSampler:
    """"""

    def __init__(self, interval: float = LOOP_LAG_INTERVAL_S) -> None:
        self.interval = interval
        self._task: asyncio.Task | None = None

    async def _run(self) -> None:
        while True:
            began = time.monotonic()
            await asyncio.sleep(self.interval)
            lag_ms = max(0.0, (time.monotonic() - began - self.interval) * 1000)
            with _lock:
                _loop_samples.append({"at": time.time(), "ms": round(lag_ms, 1)})

    def ensure_running(self) -> None:
        loop = asyncio.get_running_loop()
        if self._task is None or self._task.done() or self._task.get_loop() is not loop:
            self._task = loop.create_task(self._run())

    async def start(self) -> None:
        self.ensure_running()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None

async def middleware(request, call_next):
    began = time.monotonic()
    route = route_of(request.url.path)
    origin = db_timing.origin.set(f"{request.method} {route}")
    try:
        response = await call_next(request)
    except Exception:
        record(source="server", route=route, method=request.method, status=0, ms=(time.monotonic() - began) * 1000)
        raise
    finally:
        db_timing.origin.reset(origin)
    record(source="server", route=route, method=request.method, status=response.status_code,
           ms=(time.monotonic() - began) * 1000)
    return response
