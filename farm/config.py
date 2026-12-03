""""""
from __future__ import annotations

import hmac
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT / ".env"

GATES = frozenset({"FARM_TOKEN"})

class ConfigError(RuntimeError):
    """"""

def _load_env_file(path: Path = ENV_PATH) -> None:
    """"""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()

        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)

_load_env_file()

def _raw(name: str) -> str:
    """"""
    return (os.environ.get(name) or "").strip()

def _refuse_gate(name: str) -> None:
    if name in GATES:
        raise ConfigError(
            f"{name} gates this process; it is checked, never read. Use "
            f"config.authorise({name!r}, presented) to test a value and "
            f"config.present({name!r}) to ask whether one is configured. "
            f"Holding it as a string is how `presented == token` ends up "
            f"authenticating an empty bearer against an unset variable."
        )

def present(name: str) -> bool:
    """"""
    return bool(_raw(name))

def authorise(name: str, presented: str) -> bool:
    """"""
    configured = _raw(name)
    if not configured:
        return False
    supplied = (presented or "").strip()
    if not supplied:
        return False
    return hmac.compare_digest(configured, supplied)

def require(name: str, *, hint: str = "") -> str:
    """"""
    _refuse_gate(name)
    value = _raw(name)
    if not value:
        suffix = f" {hint}" if hint else ""
        raise ConfigError(
            f"{name} is not set. Add it to {ENV_PATH} or export it.{suffix}"
        )
    return value

def optional(name: str, default: str = "") -> str:
    """"""
    _refuse_gate(name)
    return _raw(name) or default

def flag(name: str, default: bool = False) -> bool:
    """"""
    raw = _raw(name).lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise ConfigError(
        f"{name}={raw!r} is not a boolean. Use one of: 1/0, true/false, "
        f"yes/no, on/off."
    )

def integer(name: str, default: int, *, minimum: int | None = None,
            maximum: int | None = None) -> int:
    """"""
    raw = _raw(name)
    if not raw:
        value = default
    else:
        try:
            value = int(raw)
        except ValueError as exc:
            raise ConfigError(f"{name}={raw!r} is not an integer.") from exc
    if minimum is not None and value < minimum:
        raise ConfigError(f"{name}={value} is below the minimum of {minimum}.")
    if maximum is not None and value > maximum:
        raise ConfigError(f"{name}={value} is above the maximum of {maximum}.")
    return value

def path(name: str, default: Path) -> Path:
    """"""
    raw = _raw(name)
    if not raw:
        return default
    p = Path(raw).expanduser()
    return p if p.is_absolute() else (ROOT / p)

def data_dir() -> Path:
    """"""
    override = _raw("FARM_DATA")
    if override:
        return Path(override).expanduser()

    platform = str(sys.platform)
    if platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    elif platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA")
                    or (Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME")
                    or (Path.home() / ".local" / "share"))
    return base / "castden"

def db_path() -> Path:
    """"""
    return path("FARM_DB", data_dir() / "farm.db")

def frames_dir() -> Path:
    """"""
    return path("FARM_FRAMES", data_dir() / "frames")

def lease_seconds() -> int:
    """"""
    return integer("FARM_LEASE_SECONDS", 300, minimum=10)

def max_attempts() -> int:
    """"""
    return integer("FARM_MAX_ATTEMPTS", 5, minimum=1, maximum=100)

def buffer_depth() -> int:
    """"""
    return integer("FARM_BUFFER", 2, minimum=1, maximum=8)

def comfy_url() -> str:
    """"""
    return optional("COMFY_URL", "http://127.0.0.1:8188")

def comfy_token() -> str:
    """"""
    return optional("COMFY_TOKEN")
