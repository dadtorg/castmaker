""""""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator
import uuid
from installer.runtime import replace_file

SETTINGS_FIELDS = frozenset({"runpod_api_key", "deepinfra_api_key", "deepinfra_model", "comfy_token", "agent_token",
                             "comfy_url", "agent_url", "renderer_mode", "image", "template_id", "pod_id", "volume_id",
                             "data_center_id", "gpu_id", "account_id", "max_hourly_cost", "volume_size_gb", "lease_seconds",
                             "civitai_token", "comfy_web_password", "download_image", "renderer_image", "max_total_cost",
                             "deadline_at", "run_id", "manifest_digest"})
SECRET_FIELDS = frozenset({"runpod_api_key", "deepinfra_api_key", "comfy_token", "agent_token", "civitai_token", "comfy_web_password"})
TERMINAL_RUNS = {"succeeded", "cancelled"}
INTENT_STATES = {"reserved", "submitted", "ambiguous", "succeeded", "refused"}

class StoreError(RuntimeError):
    """"""

class Conflict(StoreError):
    """"""

def _installation_error(message: str) -> Exception:
    """"""
    from .orchestrator import InstallationError
    return InstallationError(message)

def _refuse_outside_windows_profile(data_root: Any) -> None:
    """"""
    if os.name != "nt":
        return
    message = ("On Windows, keep Castmaker's data inside your user profile so only your account "
               "can read its keys. Set FARM_DATA in the .env file to a folder under your user folder.")
    profile = os.environ.get("USERPROFILE", "").strip()
    if not profile:
        raise _installation_error(message)
    try:
        inside = Path(data_root).expanduser().resolve().is_relative_to(Path(profile).expanduser().resolve())
    except (OSError, ValueError):
        raise _installation_error(message) from None
    if not inside:
        raise _installation_error(message)

def _label(value: Any, limit: int = 200) -> str:
    if not isinstance(value, str) or not value or len(value) > limit or any(ord(c) < 32 for c in value):
        raise StoreError("Use a valid installer operation identifier.")
    return value

def _json(value: Any, limit: int = 32_768) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)
    except (ValueError, TypeError):
        raise StoreError("Installer state must contain ordinary JSON values.") from None
    if len(encoded.encode()) > limit:
        raise StoreError("This installer state entry is too large.")
    return encoded

class ManagedStore:

    SCHEMA_VERSION = 1

    _SCHEMA_DDL: tuple[str, ...] = (
        "CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        "CREATE TABLE runs (id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', message TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL)",
        "CREATE TABLE intents (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), operation_key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, target TEXT NOT NULL, resource_name TEXT NOT NULL UNIQUE, status TEXT NOT NULL, resource_id TEXT NOT NULL DEFAULT '', fence INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL)",
        "CREATE TABLE events (sequence INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id), kind TEXT NOT NULL, message TEXT NOT NULL, data TEXT NOT NULL, created_at REAL NOT NULL)",
        "CREATE INDEX event_run_sequence ON events(run_id,sequence)",
    )
    _SCHEMA_TABLES: tuple[str, ...] = ("metadata", "runs", "intents", "events")

    def __init__(self, data_root: Path) -> None:
        """"""
        self._configure(data_root)
        try:
            self._prepare_directory(create=False)
            if self.database.exists():
                with self._transaction() as conn:

                    if self._has_tables(conn):
                        self._verify_schema(conn, adopt=False)
                        self.workspace_id = self._read_workspace_id(conn)
        except (OSError, sqlite3.Error):
            raise StoreError("Installer state could not be opened safely. Keep the original folder and check its permissions or restore a backup.") from None

    @staticmethod
    def _has_tables(conn: sqlite3.Connection) -> bool:
        return bool(conn.execute("SELECT name FROM sqlite_master WHERE type='table' LIMIT 1").fetchone())

    @classmethod
    def initialize(cls, data_root: Path) -> "ManagedStore":
        """"""
        store = cls.__new__(cls)
        store._configure(data_root)
        try:
            store._prepare_directory(create=True)
            store._private_file(store.database, create=True)
            with store._transaction() as conn:
                store._verify_schema(conn, adopt=True)
                store.workspace_id = store._read_workspace_id(conn)
        except (OSError, sqlite3.Error):
            raise StoreError("Installer state could not be opened safely. Keep the original folder and check its permissions or restore a backup.") from None
        return store

    def _configure(self, data_root: Path) -> None:
        self.directory = Path(data_root).expanduser().resolve() / "managed"
        checkout = Path(__file__).resolve().parents[2]
        if self.directory.is_relative_to(checkout):
            raise StoreError("Choose installer storage outside the application folder.")
        _refuse_outside_windows_profile(data_root)
        self._guard = threading.RLock()
        self._fence: int | None = None
        self._owner_thread: int | None = None
        self._held = None
        self.database = self.directory / "installer.db"
        self.settings_file = self.directory / "settings.json"
        self.workspace_id = ""

    def _require_initialized(self) -> None:
        """"""
        if not self.database.exists():
            raise _installation_error(f"Castmaker has no managed installation in {self.directory.parent} yet.")

    def _prepare_directory(self, *, create: bool) -> None:
        if self.directory.is_symlink():
            raise StoreError("Installer storage must be a regular private directory.")
        if create:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            if os.name != "nt":
                os.chmod(self.directory, 0o700)
        elif not self.directory.exists():
            return
        if not self.directory.is_dir():
            raise StoreError("Installer storage must be a directory.")

    @classmethod
    def _expected_columns(cls) -> dict[str, list[tuple]]:
        reference = sqlite3.connect(":memory:")
        try:
            for statement in cls._SCHEMA_DDL:
                reference.execute(statement)
            return {table: [(row[1], row[2].upper(), row[3], row[5])
                            for row in reference.execute(f"PRAGMA table_info({table})")]
                    for table in cls._SCHEMA_TABLES}
        finally:
            reference.close()

    def _verify_schema(self, conn: sqlite3.Connection, *, adopt: bool) -> None:
        existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if not existing:
            if not adopt:
                raise StoreError(f"Installer state at {self.database} is empty or damaged. Preserve the file and restore a verified backup.")
            for statement in self._SCHEMA_DDL:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")
            conn.execute("INSERT OR IGNORE INTO metadata VALUES ('workspace_id',?)", (uuid.uuid4().hex,))
            conn.execute("INSERT OR IGNORE INTO metadata VALUES ('fence','0')")
            return
        if version > self.SCHEMA_VERSION:
            raise _installation_error(f"Installer state at {self.database} uses a schema newer than this Castmaker version understands. Update Castmaker before using this data folder.")
        if version not in (0, self.SCHEMA_VERSION):
            raise _installation_error(f"Installer state at {self.database} uses an unrecognized schema. Preserve the file and restore a verified backup.")
        expected = self._expected_columns()
        for table in self._SCHEMA_TABLES:
            if table not in existing:
                raise _installation_error(f"Installer state at {self.database} is missing data this Castmaker version expects. Preserve the file and repair the installation.")
            observed = [(row[1], row[2].upper(), row[3], row[5]) for row in conn.execute(f"PRAGMA table_info({table})")]
            if observed != expected[table]:
                raise _installation_error(f"Installer state at {self.database} does not match the schema this Castmaker version expects. Preserve the file and repair the installation.")
        if version == 0 and adopt:

            conn.execute(f"PRAGMA user_version={self.SCHEMA_VERSION}")

    def _read_workspace_id(self, conn: sqlite3.Connection) -> str:
        row = conn.execute("SELECT value FROM metadata WHERE key='workspace_id'").fetchone()
        value = row[0] if row else ""
        if not re.fullmatch(r"[a-f0-9]{32}", value):
            raise StoreError("Installer identity is damaged. Preserve this folder and restore a verified backup.")
        return value

    def _private_file(self, path: Path, *, create: bool = False) -> None:
        if create:
            try:
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
                os.close(fd)
            except FileExistsError:
                pass
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise StoreError("An installer state file is unsafe. Preserve it and restore a regular file.")
        if path.exists() and os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise StoreError("Installer state must be private to this user. Restore owner-only file permissions.")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._guard:
            self._private_file(self.database)
            try:

                conn = sqlite3.connect(self.database.resolve().as_uri() + "?mode=rw", uri=True, timeout=5, isolation_level=None)
            except sqlite3.OperationalError:
                raise StoreError("Installer state could not be opened safely. Keep the original folder and check its permissions or restore a backup.") from None
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA synchronous=FULL")
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.commit()
            except sqlite3.Error:
                conn.rollback()
                raise StoreError("Installer progress could not be saved or read. Keep the original data folder and check its permissions or restore a verified backup.") from None
            except BaseException:
                conn.rollback()
                raise
            finally:
                conn.close()

    @contextmanager
    def exclusive(self) -> Iterator[int]:
        """"""
        self._require_initialized()
        if self._fence is not None:
            raise Conflict("This installer already owns an active operation.")
        path = self.directory / ".operation.lock"
        self._private_file(path, create=True)
        try:
            fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
            held = os.fdopen(fd, "r+b")
            try:
                if os.name == "nt":
                    import msvcrt
                    if path.stat().st_size == 0:
                        held.write(b"\0")
                        held.flush()
                    held.seek(0)
                    msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                held.close()
                raise Conflict("Another installer is managing these resources. Reconnect to its saved progress.") from None
            self._held = held
            try:
                with self._transaction() as conn:
                    value = conn.execute("SELECT value FROM metadata WHERE key='fence'").fetchone()[0]
                    fence = int(value) + 1
                    conn.execute("UPDATE metadata SET value=? WHERE key='fence'", (str(fence),))
                self._fence = fence
                self._owner_thread = threading.get_ident()
                yield fence
            finally:
                self._fence = None
                self._owner_thread = None
                self._held = None
                held.close()
        except OSError:
            raise StoreError("Installer ownership could not be verified. Check the private data folder.") from None

    def _check_fence(self, conn: sqlite3.Connection, fence: int) -> None:
        if type(fence) is not int or self._fence != fence or self._owner_thread != threading.get_ident():
            raise Conflict("This installer no longer owns the operation. Reconnect before continuing.")
        row = conn.execute("SELECT value FROM metadata WHERE key='fence'").fetchone()
        if row is None or row[0] != str(fence):
            raise Conflict("Installer ownership changed. Reconnect before continuing.")

    def agent_credential(self) -> str:
        """"""
        import secrets

        held = str(self.read_settings().get("agent_token") or "")
        if held:
            return held
        made = secrets.token_urlsafe(48)
        self.write_settings({"agent_token": made})
        return made

    def read_settings(self) -> dict[str, Any]:
        saved = self._read_settings_file()
        from installer.connections import legacy_values
        try:
            shared = legacy_values(self.directory.parent)
        except RuntimeError:
            raise StoreError("Connection settings need repair before continuing installation.") from None
        aliases = {"RUNPOD_API_KEY": "runpod_api_key", "CIVITAI_TOKEN": "civitai_token",
                   "COMFY_URL": "comfy_url", "COMFY_TOKEN": "comfy_token",
                   "WRITER_API_KEY": "deepinfra_api_key", "WRITER_MODEL": "deepinfra_model"}
        saved.update({field: shared[key] for key, field in aliases.items() if key in shared})
        if "SETUP_RENDERER_MODE" in shared:
            saved["renderer_mode"] = {"rented": "runpod", "local": "local", "": ""}[shared["SETUP_RENDERER_MODE"]]
        return saved

    def _read_settings_file(self) -> dict[str, Any]:
        self._private_file(self.settings_file)
        if not self.settings_file.exists():
            return {"revision": 0}
        try:
            if self.settings_file.stat().st_size > 65_536:
                raise ValueError
            saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if not isinstance(saved, dict) or set(saved) - (SETTINGS_FIELDS | {"revision"}) or type(saved.get("revision")) is not int or saved["revision"] < 0:
                raise ValueError
            for key, value in saved.items():
                if key != "revision" and (type(value) not in {str, int, float} or (isinstance(value, float) and not math.isfinite(value))):
                    raise ValueError
                if key in SECRET_FIELDS and not isinstance(value, str):
                    raise ValueError
            return saved
        except (OSError, UnicodeError, ValueError):
            raise StoreError("Saved installer settings are damaged. Preserve the original file and restore a verified backup.") from None

    @contextmanager
    def _settings_lock(self) -> Iterator[None]:
        """"""
        with self._guard:
            self._prepare_directory(create=True)
            path = self.directory / ".settings.lock"
            self._private_file(path, create=True)
            fd = os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))
            try:
                if os.name == "nt":
                    import msvcrt
                    with os.fdopen(fd, "r+b", closefd=False) as handle:
                        if handle.seek(0, 2) == 0:
                            handle.write(b"\0")
                            handle.flush()
                        handle.seek(0)
                        msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
                        try:
                            yield
                        finally:
                            handle.seek(0)
                            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    try:
                        yield
                    finally:
                        fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    def write_settings(self, values: dict[str, Any], *, expected_revision: int | None = None) -> dict[str, Any]:
        if not isinstance(values, dict) or set(values) - SETTINGS_FIELDS:
            raise StoreError("An unsupported installer setting was supplied.")
        for key, value in values.items():
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise StoreError("Check the installer setting values.")
            if key in SECRET_FIELDS and not isinstance(value, str):
                raise StoreError("Credentials must be text values.")
        _json(values)
        with self._settings_lock():
            saved = self.read_settings()
            if expected_revision is not None and (type(expected_revision) is not int or saved["revision"] != expected_revision):
                raise Conflict("Installer settings changed. Reload them before saving.")
            saved.update(values)
            saved["revision"] += 1
            
            shared_fields = {"comfy_url", "comfy_token", "renderer_mode", "deepinfra_api_key", "deepinfra_model"}
            setup_fields = {"runpod_api_key": "RUNPOD_API_KEY", "civitai_token": "CIVITAI_TOKEN"}
            basis = values if (self.directory.parent / "readiness" / "config.json").exists() else saved
            shared = {key: basis[key] for key in shared_fields if key in basis}
            setup = {alias: basis[key] for key, alias in setup_fields.items() if key in basis}
            if shared or setup:
                from server.readiness import ReadinessService, ReadinessError
                from server.readiness_store import StorageError
                try:
                    ReadinessService(self.directory.parent).configure(shared, setup=setup)
                except (ReadinessError, StorageError):
                    raise StoreError("Connection settings could not be saved. Review them before continuing.") from None
            persisted = {key: value for key, value in saved.items() if key not in shared_fields and key not in setup_fields}
            content = _json(persisted, 65_536)
            fd, name = tempfile.mkstemp(prefix=".settings-", dir=self.directory)
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    os.chmod(name, 0o600)
                    stream.write(content + "\n")
                    stream.flush()
                    os.fsync(stream.fileno())
                replace_file(name, self.settings_file)
            finally:
                Path(name).unlink(missing_ok=True)
            return dict(saved)

    def _scrub(self, value: Any) -> Any:
        settings = self.read_settings()
        secrets = [settings.get(key) for key in SECRET_FIELDS if settings.get(key)]
        def clean(item: Any) -> Any:
            if isinstance(item, str):
                for secret in secrets:
                    item = item.replace(secret, "[redacted]")
                item = re.sub(r"(?i)(bearer\s+)[^\s\"']+", r"\1[redacted]", item)
                item = re.sub(r"(?i)((?:api[_-]?key|token|password|secret)\s*[=:]\s*)[^\s,;]+", r"\1[redacted]", item)
                item = re.sub(r"\brpa_[A-Za-z0-9_]+\b", "[redacted]", item)
                return "".join(c for c in item if ord(c) >= 32 or c in "\n\t")
            if isinstance(item, dict):
                return {str(k): "[redacted]" if re.search(r"(?i)secret|password|token|api.?key|authorization|^env$", str(k)) else clean(v) for k, v in item.items()}
            if isinstance(item, list):
                return [clean(x) for x in item]
            return item
        return clean(value)

    def start_run(self, kind: str = "setup", run_id: str | None = None) -> dict[str, Any]:
        self._require_initialized()
        kind = _label(kind)
        with self._transaction() as conn:
            if run_id is not None:
                row = conn.execute("SELECT * FROM runs WHERE id=?", (_label(run_id),)).fetchone()
                if row is None or row["kind"] != kind:
                    raise Conflict("This installer run does not match the requested operation.")
                return dict(row)
            row = conn.execute("SELECT * FROM runs WHERE kind=? AND status NOT IN ('succeeded','cancelled') ORDER BY created_at DESC LIMIT 1", (kind,)).fetchone()
            if row is not None:
                return dict(row)
            identifier = "run_" + uuid.uuid4().hex
            now = time.time()
            conn.execute("INSERT INTO runs (id,kind,status,created_at,updated_at) VALUES (?,?,'running',?,?)", (identifier, kind, now, now))
            return dict(conn.execute("SELECT * FROM runs WHERE id=?", (identifier,)).fetchone())

    def run(self, run_id: str) -> dict[str, Any]:
        _label(run_id)
        if not self.database.exists():
            raise StoreError("This installer run is not saved here.")
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise StoreError("This installer run is not saved here.")
            return dict(row)

    def latest_run(self, kind: str = "setup") -> dict[str, Any] | None:
        _label(kind)
        if not self.database.exists():
            return None
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM runs WHERE kind=? ORDER BY created_at DESC LIMIT 1", (kind,)).fetchone()
            return dict(row) if row is not None else None

    def latest_succeeded_run(self, kind: str = "setup") -> dict[str, Any] | None:
        """"""
        if not self.database.exists():
            return None
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM runs WHERE kind=? AND status='succeeded' ORDER BY created_at DESC LIMIT 1",
                               (_label(kind),)).fetchone()
            return dict(row) if row is not None else None

    def succeeded_runs(self, kind: str = "setup") -> list[dict[str, Any]]:
        """"""
        if not self.database.exists():
            return []
        with self._transaction() as conn:
            rows = conn.execute("SELECT * FROM runs WHERE kind=? AND status='succeeded' ORDER BY created_at DESC",
                                (_label(kind),)).fetchall()
            return [dict(row) for row in rows]

    def update_run(self, run_id: str, status: str, stage: str = "", message: str = "") -> dict[str, Any]:
        self._require_initialized()
        if status not in {"running", "needs_attention", "failed", "succeeded", "cancelled"}:
            raise StoreError("Unsupported installer run status.")
        safe = self._scrub({"stage": stage, "message": message})
        _json(safe, 4096)
        with self._transaction() as conn:
            row = conn.execute("SELECT status FROM runs WHERE id=?", (_label(run_id),)).fetchone()
            if row is None:
                raise StoreError("This installer run is not saved here.")
            if row[0] in TERMINAL_RUNS and row[0] != status:
                raise Conflict("This installer run is already complete.")
            conn.execute("UPDATE runs SET status=?,stage=?,message=?,updated_at=? WHERE id=?", (status, safe["stage"], safe["message"], time.time(), run_id))
            return dict(conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())

    def request_cancel(self, run_id: str) -> int:
        """"""
        self._require_initialized()
        with self._transaction() as conn:
            if conn.execute("SELECT id FROM runs WHERE id=?", (_label(run_id),)).fetchone() is None:
                raise StoreError("This installer run is not saved here.")
            key = "cancel:" + run_id
            row = conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
            generation = int(row[0]) + 1 if row else 1
            conn.execute("INSERT OR REPLACE INTO metadata(key,value) VALUES (?,?)", (key, str(generation)))
            return generation

    def cancellation_requested(self, run_id: str) -> int:
        _label(run_id)
        if not self.database.exists():
            return 0
        with self._transaction() as conn:
            row = conn.execute("SELECT value FROM metadata WHERE key=?", ("cancel:" + run_id,)).fetchone()
            return int(row[0]) if row else 0

    def acknowledge_cancel(self, run_id: str, generation: int, fence: int) -> None:
        """"""
        self._require_initialized()
        with self._transaction() as conn:
            self._check_fence(conn, fence)
            conn.execute("DELETE FROM metadata WHERE key=? AND value=?", ("cancel:" + _label(run_id), str(generation)))

    def reserve_intent(self, run_id: str, kind: str, target: dict[str, Any], *, key: str) -> dict[str, Any]:
        self._require_initialized()
        kind, key = _label(kind), _label(key)
        if not isinstance(target, dict) or self._scrub(target) != target:
            raise StoreError("Resource intents must not contain credentials or private environment values.")
        encoded = _json(target)
        with self._transaction() as conn:
            run = conn.execute("SELECT status FROM runs WHERE id=?", (_label(run_id),)).fetchone()
            if run is None or run[0] in TERMINAL_RUNS:
                raise Conflict("Choose an active installer run before reserving resources.")
            row = conn.execute("SELECT * FROM intents WHERE operation_key=?", (key,)).fetchone()
            if row is not None:
                if row["kind"] != kind or row["target"] != encoded:
                    raise Conflict("This operation already has a different immutable target. Reconcile it before planning another resource.")
                return self._intent_row(row)
            identifier = "op_" + uuid.uuid4().hex
            name = "castden-" + self.workspace_id[:8] + "-" + hashlib.sha256(key.encode()).hexdigest()[:12]
            now = time.time()
            conn.execute("INSERT INTO intents (id,run_id,operation_key,kind,target,resource_name,status,created_at,updated_at) VALUES (?,?,?,?,?,?,'reserved',?,?)",
                         (identifier, run_id, key, kind, encoded, name, now, now))
            return self._intent_row(conn.execute("SELECT * FROM intents WHERE id=?", (identifier,)).fetchone())

    @staticmethod
    def _intent_row(row: sqlite3.Row) -> dict[str, Any]:
        result = dict(row)
        result["target"] = json.loads(result["target"])
        return result

    def intents(self, run_id: str) -> list[dict[str, Any]]:
        _label(run_id)
        if not self.database.exists():
            return []
        with self._transaction() as conn:
            return [self._intent_row(row) for row in conn.execute("SELECT * FROM intents WHERE run_id=? ORDER BY created_at", (run_id,))]

    def intent(self, intent_id: str) -> dict[str, Any]:
        _label(intent_id)
        if not self.database.exists():
            raise StoreError("This resource intent is not saved here.")
        with self._transaction() as conn:
            row = conn.execute("SELECT * FROM intents WHERE id=?", (intent_id,)).fetchone()
            if row is None:
                raise StoreError("This resource intent is not saved here.")
            return self._intent_row(row)

    def resource_ids(self) -> set[str]:
        """"""
        if not self.database.exists():
            return set()
        with self._transaction() as conn:
            return {row["resource_id"] for row in conn.execute("SELECT DISTINCT resource_id FROM intents WHERE resource_id != ''")}

    def active_runs(self) -> list[dict[str, Any]]:
        """"""
        if not self.database.exists():
            return []
        from .orchestrator import read_json
        now = time.time()
        with self._transaction() as conn:
            rows = [dict(row) for row in conn.execute("SELECT * FROM runs ORDER BY created_at")]
        result = []
        for run in rows:
            if run["status"] not in TERMINAL_RUNS:
                result.append(run)
                continue
            if run["status"] != "succeeded":
                continue
            pods = [item for item in self.intents(run["id"]) if item["kind"] == "pod" and item["resource_id"]]
            if not pods:
                continue
            plan_path = self.directory / "runs" / run["id"] / "plan.json"
            if not plan_path.is_file():
                continue
            try:
                plan = read_json(plan_path)
            except Exception:
                continue
            deadline = plan.get("deadline_at")
            if isinstance(deadline, (int, float)) and not isinstance(deadline, bool) and deadline > now:
                result.append(run)
        return result

    def claim_intent(self, intent_id: str, fence: int) -> bool:
        """"""
        self._require_initialized()
        with self._transaction() as conn:
            self._check_fence(conn, fence)
            if conn.execute("SELECT id FROM intents WHERE id=?", (_label(intent_id),)).fetchone() is None:
                raise StoreError("This resource intent is not saved here.")
            changed = conn.execute("UPDATE intents SET status='submitted',fence=?,updated_at=? WHERE id=? AND status='reserved'", (fence, time.time(), intent_id))
            return bool(changed.rowcount)

    def reopen_refused_intent(self, intent_id: str, fence: int) -> bool:
        """"""
        self._require_initialized()
        with self._transaction() as conn:
            self._check_fence(conn, fence)
            if conn.execute("SELECT id FROM intents WHERE id=?", (_label(intent_id),)).fetchone() is None:
                raise StoreError("This resource intent is not saved here.")
            changed = conn.execute("UPDATE intents SET status='reserved',fence=?,updated_at=? "
                                   "WHERE id=? AND status='refused' AND resource_id=''", (fence, time.time(), intent_id))
            return bool(changed.rowcount)

    def finish_intent(self, intent_id: str, status: str, *, resource_id: str = "", message: str = "", fence: int) -> dict[str, Any]:
        self._require_initialized()
        if status not in {"ambiguous", "succeeded", "refused"}:
            raise StoreError("Unsupported resource outcome.")
        if resource_id:
            _label(resource_id)
        safe_message = self._scrub(message)
        _json(safe_message, 4096)
        with self._transaction() as conn:
            self._check_fence(conn, fence)
            row = conn.execute("SELECT * FROM intents WHERE id=?", (_label(intent_id),)).fetchone()
            if row is None:
                raise StoreError("This resource intent is not saved here.")
            if row["resource_id"] and row["resource_id"] != resource_id:
                raise Conflict("A resource is already bound to this operation. Its identity cannot change.")
            if row["status"] in {"succeeded", "refused"} and (row["status"] != status or row["resource_id"] != resource_id):
                raise Conflict("This resource operation already has a terminal outcome.")
            if row["status"] == "reserved":
                raise Conflict("Claim this operation before publishing its outcome.")
            conn.execute("UPDATE intents SET status=?,resource_id=?,message=?,fence=?,updated_at=? WHERE id=?", (status, resource_id, safe_message, fence, time.time(), intent_id))
            return self._intent_row(conn.execute("SELECT * FROM intents WHERE id=?", (intent_id,)).fetchone())

    def event(self, run_id: str, kind: str, message: str, data: dict[str, Any] | None = None) -> int:
        self._require_initialized()
        safe = self._scrub({"kind": _label(kind), "message": message, "data": data or {}})
        _json(safe, 8192)
        with self._transaction() as conn:
            cursor = conn.execute("INSERT INTO events(run_id,kind,message,data,created_at) VALUES (?,?,?,?,?)",
                                  (_label(run_id), safe["kind"], safe["message"], _json(safe["data"]), time.time()))
            return int(cursor.lastrowid)

    def events(self, run_id: str, *, after: int = 0, limit: int = 100, max_bytes: int = 32_768) -> dict[str, Any]:
        _label(run_id)
        if type(after) is not int or after < 0 or type(limit) is not int or not 1 <= limit <= 200 or type(max_bytes) is not int or not 10_000 <= max_bytes <= 262_144:
            raise StoreError("Choose a bounded installer event page.")
        if not self.database.exists():
            return {"items": [], "next": after, "has_more": False}
        with self._transaction() as conn:
            rows = conn.execute("SELECT * FROM events WHERE run_id=? AND sequence>? ORDER BY sequence LIMIT ?", (_label(run_id), after, limit + 1)).fetchall()
        items, used = [], 0
        for row in rows[:limit]:
            item = dict(row)
            item["data"] = json.loads(item["data"])
            size = len(_json(item).encode())
            if used + size > max_bytes:
                break
            items.append(item)
            used += size
        return {"items": items, "next": items[-1]["sequence"] if items else after, "has_more": len(rows) > len(items)}
