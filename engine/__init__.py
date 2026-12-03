""""""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

@dataclass(frozen=True)
class Runtime:
    data_dir: Path
    packages_dir: Path
    additional_packages_dirs: tuple[Path, ...] = ()
    writer_url: str = ""
    writer_model: str = ""
    writer_key: str = field(default="", repr=False)
    comfy_url: str = ""
    comfy_token: str = field(default="", repr=False)
    comfy_endpoint: Callable[[], tuple[str, str]] | None = field(default=None, repr=False)
    writer_factory: Callable[[str, str], object] | None = field(default=None, repr=False)

_runtime: Runtime | None = None

def configure(*, data_dir: str | Path, packages_dir: str | Path,
              additional_packages_dirs: tuple[Path, ...] = (),
              writer_url: str = "", writer_model: str = "", writer_key: str = "",
              comfy_url: str = "", comfy_token: str = "",
              comfy_endpoint: Callable[[], tuple[str, str]] | None = None,
              writer_factory: Callable[[str, str], object] | None = None) -> Runtime:
    """"""
    global _runtime
    data_path, package_path = Path(data_dir), Path(packages_dir)
    if not data_path.is_absolute() or not package_path.is_absolute():
        raise ValueError("Engine data and package directories must be absolute paths")
    additional = tuple(Path(p) for p in additional_packages_dirs)
    if any(not p.is_absolute() for p in additional):
        raise ValueError("Additional package directories must be absolute")
    _runtime = Runtime(data_path, package_path, additional, writer_url, writer_model, writer_key,
                       comfy_url, comfy_token, comfy_endpoint, writer_factory)
    return _runtime

def runtime() -> Runtime:
    """"""
    if _runtime is None:
        raise RuntimeError("Configure the engine before loading catalogue services")
    return _runtime
