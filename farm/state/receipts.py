""""""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any
from installer.runtime import replace_file

SUFFIX = ".made.json"

def _sidecar(frame: Path) -> Path:
    return frame.with_name(frame.name + SUFFIX)

def write(frame: Path, **made: Any) -> None:
    """"""
    try:
        held = {"at": time.time(), **made}
        target = _sidecar(frame)
        temporary = target.with_name(target.name + f".{os.getpid()}.new")
        temporary.write_text(json.dumps(held, indent=1, default=str),
                             encoding="utf-8")
        replace_file(temporary, target)
    except Exception:  # noqa: BLE001 -- a receipt never fails the work
        pass

def _held(sidecar: Path) -> dict[str, Any]:
    """"""
    try:
        held = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return held if isinstance(held, dict) else {}

def read(frame: Path) -> dict[str, Any]:
    """"""
    return _held(_sidecar(frame))

def recording_since(directory: Path) -> float:
    """"""
    oldest = 0.0
    try:
        entries = sorted(directory.iterdir())
    except OSError:
        return 0.0
    for one in entries:
        if not one.name.endswith(SUFFIX) or not _held(one):
            continue
        try:
            at = one.stat().st_mtime
        except OSError:
            continue
        if oldest == 0.0 or at < oldest:
            oldest = at
    return oldest

DESCRIBED = ("recipe", "prompt")

def describes(frame: Path) -> bool:
    """"""
    held = read(frame)
    return all(held.get(one) is not None and str(held[one]).strip()
               for one in DESCRIBED)

def _token_file(volume_id: str) -> Path:
    from farm import config

    return Path(config.data_dir()) / "secrets" / f"comfy-token.{volume_id}"

def remember_token(volume_id: str, token: str) -> None:
    """"""
    if not volume_id or not token:
        return
    try:
        target = _token_file(volume_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + f".{os.getpid()}.new")
        temporary.write_text(token, encoding="utf-8")
        os.chmod(temporary, 0o600)
        replace_file(temporary, target)
    except Exception:  # noqa: BLE001
        pass

def recall_token(volume_id: str) -> str:
    """"""
    if not volume_id:
        return ""
    try:
        return _token_file(volume_id).read_text(encoding="utf-8").strip()
    except OSError:
        return ""

def forget_token(volume_id: str) -> None:
    """"""
    try:
        _token_file(volume_id).unlink(missing_ok=True)
    except OSError:
        pass
