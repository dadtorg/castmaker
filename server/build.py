""""""
from __future__ import annotations

import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

UNKNOWN = "unknown"

_SHORT = 7

def _git(*args: str) -> str | None:
    """"""
    try:
        done = subprocess.run(
            ("git", *args),
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=5.0,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip()

def _read() -> str:
    head = _git("rev-parse", f"--short={_SHORT}", "HEAD")
    if not head:
        return UNKNOWN

    dirty = _git("status", "--porcelain")
    return f"{head}+" if dirty else head

_VERSION = _read()

BOOTED_AT = time.time()

def version() -> str:
    """"""
    return _VERSION
