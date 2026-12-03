from __future__ import annotations
import asyncio
import os
DEFAULTS = {'comfy': 1, 'replicate': 4}
ENV_KEYS = {'comfy': 'CASTDEN_COMFY_CONCURRENCY', 'replicate': 'CASTDEN_REPLICATE_CONCURRENCY'}
UNBOUND = ''

def capacity(engine: str) -> int:
    raw = (os.environ.get(ENV_KEYS.get(engine, ''), '') or '').strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value
        except ValueError:
            pass
    return DEFAULTS.get(engine, 1)

class EngineLimiter:

    def __init__(self) -> None:
        self._in_flight: dict[str, int] = {}
        self._caps: dict[str, int] = {e: capacity(e) for e in DEFAULTS}
        self._lock = asyncio.Lock()
        self._freed = asyncio.Event()

    def cap(self, engine: str) -> int:
        if engine == UNBOUND:
            return 1000000
        if engine not in self._caps:
            self._caps[engine] = capacity(engine)
        return self._caps[engine]

    def available(self) -> set[str]:
        return {engine for engine in self._caps if self._in_flight.get(engine, 0) < self.cap(engine)}

    def snapshot(self) -> dict[str, dict[str, int]]:
        return {engine: {'in_flight': self._in_flight.get(engine, 0), 'capacity': self.cap(engine)} for engine in self._caps}

    async def acquire(self, engine: str) -> None:
        if engine == UNBOUND:
            return
        while True:
            async with self._lock:
                if self._in_flight.get(engine, 0) < self.cap(engine):
                    self._in_flight[engine] = self._in_flight.get(engine, 0) + 1
                    return
                self._freed.clear()
            try:
                await asyncio.wait_for(self._freed.wait(), timeout=2.0)
            except asyncio.TimeoutError:
                pass

    async def release(self, engine: str) -> None:
        if engine == UNBOUND:
            return
        async with self._lock:
            self._in_flight[engine] = max(0, self._in_flight.get(engine, 0) - 1)
            self._freed.set()

class engine_slot:

    def __init__(self, limiter: EngineLimiter, engine: str):
        self.limiter = limiter
        self.engine = engine

    async def __aenter__(self) -> None:
        await self.limiter.acquire(self.engine)

    async def __aexit__(self, *exc: object) -> None:
        await self.limiter.release(self.engine)

def engine_for_recipe(recipe_id: str | None) -> str:
    rid = (recipe_id or '').strip()
    try:
        from .. import recipe_bank
        if not rid:
            rid = str(recipe_bank.listing().get('default_id') or '').strip()
        if not rid:
            return UNBOUND
        return recipe_bank.owner_of(rid) or UNBOUND
    except Exception:
        return UNBOUND
