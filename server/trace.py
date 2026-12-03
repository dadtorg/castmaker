""""""
from __future__ import annotations

import json
import os
import threading
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_FLAG = "CASTDEN_TRACE"
_ON = str(os.environ.get(_FLAG, "")).strip().lower() not in ("", "0", "false", "no")

_MAX_BYTES = 64 * 1024 * 1024

RESERVED = frozenset({"at", "t", "kind", "pid", "thread", "n"})

_lock = threading.Lock()
_started = time.monotonic()
_sequence = 0
_secrets: tuple[str, ...] = ()
_path_cache: Path | None = None

def on() -> bool:
    """"""
    return _ON

def path() -> Path:
    """"""
    global _path_cache
    if _path_cache is not None:
        return _path_cache
    from farm import config
    from farm.runpod import jobs

    here = jobs._file().stem.replace("jobs-", "")
    _path_cache = config.data_dir() / "trace" / f"trace-{here}.ndjson"
    return _path_cache

def _known_secrets() -> tuple[str, ...]:
    """"""
    global _secrets
    if _secrets:
        return _secrets
    try:
        from installer import environment
        from server import ladder

        settings = environment.load()
        held = []
        for one in ladder.SETTINGS:
            if not one.secret:
                continue
            value = str(settings.get(one.key, "")).strip()

            if len(value) >= 8:
                held.append(value)
        
        _secrets = tuple(sorted(set(held), key=len, reverse=True))
    except Exception:  # noqa: BLE001 -- a diagnostic must not be able to fail
        _secrets = ()
    return _secrets

def scrub(text: str) -> str:
    """"""
    try:
        from server.report import redact

        text = redact(text)
    except Exception:  # noqa: BLE001 -- see the module header
        pass
    for secret in _known_secrets():
        if secret and secret in text:
            text = text.replace(secret, "<redacted>")
    return text

def _clean(value: Any, depth: int = 0) -> Any:
    """"""
    if depth > 6:
        return "<deep>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        cleaned = scrub(value)
        return cleaned if len(cleaned) <= 4000 else cleaned[:4000] + "...<cut>"
    if isinstance(value, dict):
        return {str(k)[:200]: _clean(v, depth + 1)
                for k, v in list(value.items())[:80]}
    if isinstance(value, (list, tuple)):
        return [_clean(v, depth + 1) for v in list(value)[:80]]
    return _clean(repr(value), depth + 1)

def write(event: str, /, **fields: Any) -> None:
    """"""
    if not _ON:
        return
    global _sequence
    try:
        record: dict[str, Any] = {
            "at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "t": round(time.monotonic() - _started, 4),
            "kind": event,
            "pid": os.getpid(),
            "thread": threading.current_thread().name,
        }

        for key, value in fields.items():
            record[f"{key}_" if key in RESERVED else key] = _clean(value)

        said = record.pop("at_", None)
        if isinstance(said, str) and said != "":
            record["got"] = record["at"]
            record["at"] = said
        with _lock:
            _sequence += 1
            record["n"] = _sequence
            line = json.dumps(record, ensure_ascii=True, default=str)
            target = path()
            target.parent.mkdir(parents=True, exist_ok=True)

            try:
                if target.exists() and target.stat().st_size > _MAX_BYTES:
                    target.replace(target.with_suffix(".ndjson.1"))
            except OSError:
                pass
            with target.open("a", encoding="utf-8") as sink:
                sink.write(line + "\n")
    except Exception:  # noqa: BLE001 -- see the module header

        pass

def failure(event: str, exc: BaseException, /, **fields: Any) -> None:
    """"""
    write(
        event,
        error=f"{type(exc).__name__}: {exc}",
        traceback="".join(traceback.format_exception(
            type(exc), exc, exc.__traceback__))[-8000:],
        **fields,
    )

def announce() -> None:
    """"""
    if not _ON:
        return
    target = path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    from server.build import version as running_version

    write("trace.open", version=running_version(), cwd=str(Path.cwd()))
    print(f"\n  trace on -- {target}\n", flush=True)

def tail(lines: int = 200) -> list[str]:
    """"""
    try:
        held = path().read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return held[-lines:]
