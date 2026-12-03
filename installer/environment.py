""""""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT / ".env"
ENV_TEMPLATE = ROOT / ".env.example"

COLLECTED_IN_APP: dict[str, str] = {
    "WRITER_API_KEY": "the writer stage asks for it",
}

REQUIRED = tuple(COLLECTED_IN_APP)

class ConfigError(RuntimeError):
    """"""

def _parse(text: str) -> dict[str, str]:
    """"""
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue

        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        name, sep, value = line.partition("=")
        if not sep:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name.strip()] = value
    return values

_LOST = "\ufffd"

def _read(path: Path) -> tuple[str, str]:
    """"""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        return "", (
            f"{path} could not be read: {exc.strerror or exc}. "
            f"Check its permissions -- `chmod 600 {path}` restores the usual "
            f"ones."
        )
    try:
        return raw.decode("utf-8"), ""
    except UnicodeDecodeError as exc:
        return raw.decode("utf-8", "replace"), (
            f"{path} is not valid UTF-8 (byte {exc.object[exc.start]:#04x} at "
            f"position {exc.start}). Any line holding one is ignored rather "
            f"than guessed at. Re-save the file as UTF-8."
        )

def trouble(*, env_file: Path | None = None) -> str:
    """"""
    path = ENV_FILE if env_file is None else env_file
    if not path.exists():
        return ""
    return _read(path)[1]

def load(*, env_file: Path | None = None) -> dict[str, str]:
    """"""
    path = ENV_FILE if env_file is None else env_file
    values: dict[str, str] = {}
    if path.exists():
        text, _ = _read(path)

        values.update({name: held for name, held in _parse(text).items()
                       if _LOST not in held and _LOST not in name})
    values.update(os.environ)
    if env_file is None:
        from installer.connections import legacy_values, CONNECTION_KEYS, SETUP_KEYS
        from installer.runtime import data_directory
        from server.readiness_store import StorageError
        try:
            values.update(legacy_values(data_directory(values)))
        except StorageError:
            
            values.update({key: "" for key in set(CONNECTION_KEYS) | SETUP_KEYS | {"WRITER_URL", "SETUP_RENDERER_MODE"}})
            values["CASTDEN_CONNECTIONS_NEED_REPAIR"] = "1"
    return values

def shadowed_detail(*, env_file: Path | None = None) -> dict[str, list[str]]:
    """"""
    path = ENV_FILE if env_file is None else env_file
    on_file = _parse(_read(path)[0]) if path.exists() else {}
    resolved = load(env_file=env_file)
    result: dict[str, list[str]] = {}
    for name in sorted(set(on_file) | set(os.environ)):
        used = resolved.get(name, "")
        layers = []
        if name in os.environ and os.environ[name] != used:
            layers.append("environment")
        if name in on_file and on_file[name] != used:
            layers.append(".env")
        if layers:
            result[name] = layers
    return result

def shadowed(*, env_file: Path | None = None) -> list[str]:
    """"""
    return sorted(shadowed_detail(env_file=env_file))

def value(settings: dict[str, str], name: str, *, default: str = "") -> str:
    """"""

    held = settings.get(name, "")
    found = ("" if held is None else str(held)).strip()
    return found or default

def require(settings: dict[str, str], name: str) -> str:
    """"""
    found = settings.get(name, "").strip()
    if not found:
        raise ConfigError(refusal([name]))
    return found

def missing(settings: dict[str, str], names: tuple[str, ...] = REQUIRED) -> list[str]:
    """"""
    return [name for name in names if not settings.get(name, "").strip()]

def refusal(names: list[str]) -> str:
    """"""
    lines = [
        "",
        f"  REFUSED TO START -- {len(names)} required setting(s) are unset.",
        "",
    ]
    lines += [f"      {name}" for name in names]
    lines += [
        "",
        "  Set them in this file, or export them in the shell that starts the",
        "  process -- an exported value always wins over the file:",
        f"      {ENV_FILE}",
    ]
    if not ENV_FILE.exists():
        lines += [
            "",
            f"  There is no {ENV_FILE.name} yet. Copy the template and edit it:",
            f"      cp {ENV_TEMPLATE.name} {ENV_FILE.name}",
        ]
    lines += [
        "",
        "  These are not checks that can pass later. Nothing runs without them,",
        "  and there is no development mode that relaxes them.",
        "",
    ]
    return "\n".join(lines)
