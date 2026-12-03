""""""
from __future__ import annotations

import json
import os
import stat
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from installer import runtime
from installer.runtime import replace_file

class StorageError(RuntimeError):
    """"""

class ReadinessStore:
    def __init__(self, data_root: Path) -> None:
        self.data_root = data_root.expanduser().resolve()
        self.directory = self.data_root / "readiness"
        self.lock = threading.RLock()

    def _location(self) -> None:
        if runtime.is_inside_checkout(self.directory):
            raise StorageError("Choose a data directory outside the application folder and run setup again.")
        if self.directory.is_symlink():
            raise StorageError("The setup storage folder must be a regular directory. Restore it and retry.")

    def read(self, name: str) -> tuple[dict[str, Any] | None, str | None]:
        """"""
        self._location()
        path = self.directory / name
        if not path.exists() and not path.is_symlink():
            return None, None
        try:
            if path.is_symlink() or not path.is_file():
                return None, "unsafe_file"
            if path.stat().st_size > 2_000_000:
                return None, "damaged_file"
            if os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
                return None, "private_permissions"
            value = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(value, dict):
                return None, "damaged_file"
            return value, None
        except (OSError, UnicodeError, ValueError):
            return None, "damaged_file"

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """"""
        with self.lock:
            self._location()
            try:
                self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.chmod(self.directory, 0o700)
                flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
                fd = os.open(self.directory / ".lock", flags, 0o600)
                with os.fdopen(fd, "r+b") as held:
                    if os.name == "nt":
                        import msvcrt
                        held.seek(0)
                        held.write(b"\0")
                        held.flush()
                        held.seek(0)
                        msvcrt.locking(held.fileno(), msvcrt.LK_LOCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
                    try:
                        yield
                    finally:
                        if os.name == "nt":
                            held.seek(0)
                            msvcrt.locking(held.fileno(), msvcrt.LK_UNLCK, 1)
                        else:
                            fcntl.flock(held.fileno(), fcntl.LOCK_UN)
            except OSError:
                raise StorageError("Setup could not save progress. Check the data folder's permissions and free space, then retry.") from None

    def write(self, name: str, value: dict[str, Any], *, preserve: bool = False) -> None:
        """"""
        self._location()
        target = self.directory / name
        if target.is_symlink():
            raise StorageError("A setup file is a symbolic link. Restore a regular file before retrying.")
        if preserve and target.exists():
            backup = target.with_name(f"{target.name}.damaged-{uuid.uuid4().hex}")
            target.rename(backup)
            os.chmod(backup, 0o600)
        temporary: str | None = None
        try:
            fd, temporary = tempfile.mkstemp(prefix=f".{name}.", dir=self.directory)
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                os.chmod(temporary, 0o600)
                json.dump(value, stream, ensure_ascii=True, sort_keys=True)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            replace_file(temporary, target)
            temporary = None
        finally:
            if temporary is not None:
                Path(temporary).unlink(missing_ok=True)
