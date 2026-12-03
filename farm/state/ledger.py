""""""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_lock = threading.Lock()

MAX_BYTES = 32 * 1024 * 1024

def path() -> Path:
    """"""
    from farm import config
    from farm.runpod import jobs

    here = jobs._file().stem.replace("jobs-", "")
    return Path(config.data_dir()) / f"ledger-{here}.ndjson"

def _write(kind: str, **fields: Any) -> None:
    """"""
    try:
        from server import trace

        record: dict[str, Any] = {
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "t": round(time.time(), 3),
            "kind": kind,
            "pid": os.getpid(),
        }
        for key, value in fields.items():
            record[key] = value

        line = trace.scrub(json.dumps(record, ensure_ascii=True, default=str))
        with _lock:
            target = path()
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                if target.exists() and target.stat().st_size > MAX_BYTES:
                    target.replace(target.with_suffix(".ndjson.1"))
            except OSError:
                pass
            with target.open("a", encoding="utf-8") as sink:
                sink.write(line + "\n")
    except Exception:  # noqa: BLE001 -- see the docstring
        pass

def observed(seen: Any) -> None:
    """"""
    provider_answered = bool(getattr(seen, "asked_provider", False))
    _write(
        "observed",
        api_ok=provider_answered,

        pods=(1 if getattr(seen, "pod_id", "") else 0) if provider_answered
        else None,
        elsewhere=(len(getattr(seen, "elsewhere", []) or [])
                   if provider_answered else None),
        pod_id=getattr(seen, "pod_id", "") or None,
        pod_name=getattr(seen, "pod_name", "") or None,
        hourly=getattr(seen, "pod_hourly", 0.0) or None,
        volume=getattr(seen, "volume_id", "") or None,
        datacenter=getattr(seen, "datacenter", "") or None,
        unknown=len(seen.unknown_ids()) if hasattr(seen, "unknown_ids") else None,
        unmet=len(seen.unmet()) if hasattr(seen, "unmet") else None,
        trouble=getattr(seen, "trouble", "") or None,
    )

def attempted(action: str, *, fact: str = "", why: str = "") -> None:
    """"""
    _write("attempted", action=action, fact=fact, why=why)

def outcome(action: str, *, ok: bool, said: str = "", fact: str = "") -> None:
    _write("outcome", action=action, fact=fact, ok=bool(ok), said=said)

def spent(*, pod_id: str, pod_name: str, hourly: float = 0.0,
          gpu: str = "", image: str = "", ours: bool = True) -> None:
    """"""
    _write("spent", pod_id=pod_id, pod_name=pod_name, hourly=hourly or None,
           gpu=gpu or None, image=image or None, ours=ours)

def refused(action: str, *, why: str, fact: str = "") -> None:
    """"""
    _write("refused", action=action, fact=fact, why=why)

def tail(lines: int = 200) -> list[str]:
    try:
        return path().read_text(
            encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError:
        return []

def machines_seen() -> list[dict[str, Any]]:
    """"""
    held: dict[str, dict[str, Any]] = {}
    for line in tail(5000):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if row.get("kind") not in ("observed", "spent"):
            continue
        pod = row.get("pod_id")
        if not pod:
            continue
        held[pod] = {"pod_id": pod, "name": row.get("pod_name"),
                     "hourly": row.get("hourly"), "last_seen": row.get("at")}
    return list(reversed(list(held.values())))
