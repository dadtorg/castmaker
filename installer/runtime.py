""""""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

APPLICATION = "castden"

LIBRARY_DB = "library.db"
FRAMES = "frames"

class RuntimeLocationError(RuntimeError):
    """"""

def default_directory(settings: dict[str, str]) -> Path:
    """"""
    home = Path.home()
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / APPLICATION
    if os.name == "nt":
        local = settings.get("LOCALAPPDATA", "").strip()
        if not local:

            raise RuntimeLocationError(
                "LOCALAPPDATA is unset, so the per-platform data directory "
                "cannot be resolved. Set FARM_DATA to the directory the library "
                "database and frames should live in."
            )
        return Path(local) / APPLICATION
    xdg = settings.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg) if xdg else home / ".local" / "share"
    return base / APPLICATION

def data_directory(settings: dict[str, str]) -> Path:
    """"""
    override = settings.get("FARM_DATA", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    return default_directory(settings).resolve()

def is_inside_checkout(path: Path) -> bool:
    """"""
    try:
        path.resolve().relative_to(ROOT)
    except ValueError:
        return False
    return True

def writable(directory: Path) -> str:
    """"""
    probe = directory / ".castden-write-probe"
    try:
        probe.write_text("", encoding="utf-8")
    except OSError as exc:
        return f"{type(exc).__name__}: {exc}"
    finally:
        try:
            probe.unlink()
        except OSError:

            pass
    return ""


REPLACE_TRIES = 20


def replace_file(source, target, *, windows: bool = os.name == "nt", wait=time.sleep) -> None:
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if not windows or attempt == REPLACE_TRIES - 1:
                raise
            wait(0.05 * (attempt + 1))
