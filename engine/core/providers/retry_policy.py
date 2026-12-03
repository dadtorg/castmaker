from __future__ import annotations
import re
import email.utils
import random
import time
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504, 529})
RATE_LIMIT_STATUS = frozenset({429, 529})
_MODEL_OVERLOAD = re.compile('engine_overloaded|model (?:is )?busy|model_overloaded|no capacity|rate-limited upstream', re.I)

def is_model_overload(body: str | None) -> bool:
    return bool(body) and bool(_MODEL_OVERLOAD.search(body))
DEFAULT_BASE = 2.0
DEFAULT_CAP = 20.0
RATE_LIMIT_CAP = 60.0
RATE_LIMIT_BASE = 8.0
MIN_ATTEMPTS = 2
DEFAULT_ATTEMPTS = 3

def attempts_from(raw: str | None, *, name: str, log=None) -> int:
    text = (raw or '').strip()
    if not text:
        return DEFAULT_ATTEMPTS
    try:
        value = int(text)
    except ValueError:
        if log is not None:
            log.warning('%s=%r is not an integer; using %d attempts.', name, text, DEFAULT_ATTEMPTS)
        return DEFAULT_ATTEMPTS
    if value < MIN_ATTEMPTS:
        if log is not None:
            log.warning('%s=%d asks for fewer than %d attempts; using %d. One attempt is one dead job every time the endpoint wedges, and it wedged 53 times in 4,328 calls on 2026-08-07.', name, value, MIN_ATTEMPTS, MIN_ATTEMPTS)
        return MIN_ATTEMPTS
    return value

def is_retryable_status(status: int) -> bool:
    return status in RETRYABLE_STATUS

def parse_retry_after(value: str | None) -> float | None:
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        pass
    try:
        when = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return None
    if when is None:
        return None
    return max(0.0, when.timestamp() - time.time())

def backoff_seconds(attempt_no: int, *, base: float=DEFAULT_BASE, cap: float=DEFAULT_CAP, retry_after: str | None=None) -> float | None:
    asked = parse_retry_after(retry_after)
    if asked is not None:
        return None if asked > cap else asked
    ceiling = min(cap, base * 2 ** max(0, attempt_no))
    half = ceiling / 2.0
    return half + random.uniform(0.0, half)

class Cooldown:

    def __init__(self, *, base: float=RATE_LIMIT_BASE, cap: float=RATE_LIMIT_CAP) -> None:
        self.base = base
        self.cap = cap
        self._until = 0.0
        self._strikes = 0

    def wait_seconds(self) -> float:
        return max(0.0, self._until - time.monotonic())

    def arm(self, *, retry_after: str | None=None) -> float | None:
        self._strikes += 1
        asked = parse_retry_after(retry_after)
        if asked is not None:
            hold = min(asked, self.cap)
        else:
            ceiling = min(self.cap, self.base * 2 ** (self._strikes - 1))
            half = ceiling / 2.0
            hold = half + random.uniform(0.0, half)
        self._until = max(self._until, time.monotonic() + hold)
        if asked is not None and asked > self.cap:
            return None
        return self.wait_seconds()

    def clear(self) -> None:
        self._strikes = 0
        self._until = 0.0

    @property
    def strikes(self) -> int:
        return self._strikes
