#!/usr/bin/env python3
""""""
from __future__ import annotations

import time

_BOOT_MONOTONIC = time.monotonic()
_BOOT_EPOCH = time.time()

import argparse
import copy
import fcntl
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import signal
import socket
import stat
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from dataclasses import dataclass, replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

PROTOCOL = 1
MAX_BODY = 256 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
HTTP_TIMEOUT = 10
TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$")

PRESSURE_FLOOR_BYTES = 4 * 1024**3
PRESSURE_TARGET_BYTES = 8 * 1024**3
QUIET_SECONDS = 60
EVICTION_ORDER = ("temp", "input", "output")

LEGACY_RELEASED_AGE = 3600
LEGACY_UNLOCKED_AGE = 7 * 86400
TOKEN_HASH = re.compile(r"^\$2[aby]\$[0-9]{2}\$[./A-Za-z0-9]{53}$")

TASK_WAIT_QUERY = re.compile(r"^wait=([0-9]{1,2})$")
MAX_TASK_WAIT_SECONDS = 30

MAX_SURVEY_PATHS = 64
ACTIVE = {"queued", "running", "cancellation_requested"}
RESTART_BACKOFF = (5, 10, 20, 40, 60)
NODE_WHITELIST = ["ComfyUI-Login", "ComfyUI-Krea2-Ostris-Edit", "ComfyUI-KJNodes", "websocket_image_save.py"]

BOOT_PHASE_ORDER = ("container_start", "agent_import", "config_valid", "volume_mounted",
                     "http_listening", "comfy_spawned", "comfy_ready")

def safe_text(value: Any) -> str:
    text = str(value)[:4096]
    for key, secret in os.environ.items():
        if any(word in key.upper() for word in ("TOKEN", "PASSWORD", "API_KEY", "POD_KEY")) and len(secret) >= 4:
            text = text.replace(secret, "[redacted]")
    text = re.sub(r"https?://[^\s\"<>]+", "[remote address]", text)
    text = re.sub(r"(?i)(bearer\s+|(?:token|password|authorization)\s*[=:]\s*)\S+", r"\1[redacted]", text)
    return text

def safe_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): safe_value(v) for k, v in value.items()
                if not re.search(r"(?i)(token|password|authorization|secret|signed_url)", str(k))}
    if isinstance(value, list):
        return [safe_value(v) for v in value[:1024]]
    return safe_text(value) if isinstance(value, str) else value

def log(message: str) -> None:
    print(f"castden-agent: {safe_text(message)}", flush=True)

def number(value: Any, default: float, low: float, high: float) -> float:
    try:
        result = float(value)
        return min(high, max(low, result)) if math.isfinite(result) else default
    except (TypeError, ValueError):
        return default

def directory(path: Path) -> Path:
    """"""
    path = path.absolute()
    for part in reversed((path, *path.parents)):
        if part.is_symlink():
            raise ValueError("A managed storage directory is a symbolic link.")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.is_dir():
        raise ValueError("Managed storage is not a directory.")
    os.chmod(path, 0o700)
    return path

def scratch_root() -> Path:
    """"""
    return Path(os.environ.get("CASTDEN_SCRATCH", "/castden-scratch"))

def _regular_files(base: Path):
    """"""
    if base.is_symlink() or not base.is_dir():
        return
    for folder, _dirs, files in os.walk(base, followlinks=False):
        for name in files:
            path = Path(folder) / name
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield path, info

def _remove_empty_folders(base: Path) -> None:
    if base.is_symlink() or not base.is_dir():
        return
    for folder, _dirs, _files in os.walk(base, topdown=False, followlinks=False):
        try:
            os.rmdir(folder)
        except OSError:
            continue

def purge_legacy_artifacts(mount: Path, own_instance: str, *, clock: Callable = time.time) -> dict:
    """"""
    result = {"instances": 0, "files": 0, "bytes": 0, "skipped_live": 0}
    try:
        base = mount / ".castden" / "instances"
        if base.is_symlink() or not base.is_dir() or not base.resolve().is_relative_to(mount.resolve()):
            return result
        entries = sorted(os.scandir(base), key=lambda entry: entry.name)
    except OSError:
        return result
    now = clock()
    for entry in entries:
        if entry.name == own_instance or not entry.is_dir(follow_symlinks=False):
            continue
        instance = Path(entry.path)
        artifacts = instance / "artifacts"
        lock = instance / "owner.lock"
        fd = None
        try:
            if artifacts.is_symlink() or not artifacts.is_dir() or lock.is_symlink():
                continue
            if lock.exists():
                fd = os.open(lock, os.O_RDWR | os.O_NOFOLLOW)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    result["skipped_live"] += 1
                    continue
                minimum_age = LEGACY_RELEASED_AGE
            else:
                minimum_age = LEGACY_UNLOCKED_AGE
            removed = 0
            for kind in ("output", "input", "temp"):
                for path, info in list(_regular_files(artifacts / kind)):
                    if now - info.st_mtime < minimum_age:
                        continue
                    try:
                        path.unlink()
                    except OSError:
                        continue
                    removed += 1
                    result["files"] += 1
                    result["bytes"] += info.st_size
                _remove_empty_folders(artifacts / kind)
            try:
                os.rmdir(artifacts)
            except OSError:
                pass
            if removed:
                result["instances"] += 1
        except OSError:
            continue
        finally:
            if fd is not None:
                os.close(fd)
    return result

def atomic_json(path: Path, value: dict) -> None:
    directory(path.parent)
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if path.is_symlink():
            raise ValueError("Managed state cannot be a symbolic link.")
        os.replace(tmp, path)
        parent = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        tmp.unlink(missing_ok=True)

def read_json(path: Path, limit: int = MAX_RESPONSE) -> dict:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Managed state exceeds its size limit.")
    value = json.loads(data)
    if not isinstance(value, dict):
        raise ValueError("Managed state must be an object.")
    return value

class OwnerLock:
    def __init__(self, path: Path):
        directory(path.parent)
        self.fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            os.close(self.fd)
            raise RuntimeError("Another agent owns this instance.") from None

    def close(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

@dataclass(frozen=True)
class Config:
    mount: Path
    instance_id: str
    role: str
    agent_token: str
    comfy_token: str
    web_password: str
    deadline_at: float
    lease_seconds: float = 1800
    task_idle_seconds: float = 900
    comfy_dir: Path = Path("/ComfyUI")
    port: int = 19124
    comfy_port: int = 8188
    pod_id: str = ""
    pod_key: str = ""
    provider_base: str = "https://api.runpod.io/v2"
    volume_bytes: int | None = None
    require_volume: bool = False

    @property
    def state_dir(self) -> Path:
        return self.mount / ".castden" / "instances" / self.instance_id

    @classmethod
    def environment(cls) -> "Config":
        env = os.environ
        pod = env.get("RUNPOD_POD_ID", "").strip()
        instance = env.get("CASTDEN_INSTANCE_ID", pod).strip()
        if not TASK_ID.fullmatch(instance):
            raise ValueError("CASTDEN_INSTANCE_ID must be a stable alphanumeric instance identifier.")
        pod_key = env.get("RUNPOD_POD_KEY", "") or env.get("RUNPOD_API_KEY", "")

        if not TASK_ID.fullmatch(pod) or any(c.isspace() for c in pod_key):
            raise ValueError("The instance requires its provider identifier.")
        role = env.get("CASTDEN_ROLE", "renderer")
        if role not in {"renderer", "download"}:
            raise ValueError("CASTDEN_ROLE must be renderer or download.")
        deadline = number(env.get("CASTDEN_DEADLINE_AT"), 0, 0, 1e12)
        if not deadline:
            raise ValueError("CASTDEN_DEADLINE_AT must contain the absolute instance deadline.")
        token = env.get("CASTDEN_AGENT_TOKEN", "")
        if len(token) < 32 or len(token) > 512 or any(c.isspace() for c in token):
            raise ValueError("CASTDEN_AGENT_TOKEN must contain at least 32 characters without whitespace.")
        base = env.get("CASTDEN_RUNPOD_API_V2", "https://api.runpod.io/v2").rstrip("/")
        if base != "https://api.runpod.io/v2":
            raise ValueError("The managed image requires the qualified RunPod API endpoint.")
        return cls(Path(env.get("CASTDEN_MOUNT", "/workspace")), instance, role, token,
                   env.get("COMFY_API_TOKEN", ""), env.get("COMFY_WEB_PASSWORD", ""), deadline,
                   number(env.get("CASTDEN_LEASE_SECONDS"), 1800, 30, 21600),
                   number(env.get("CASTDEN_TASK_IDLE_SECONDS"), 900, 30, 7200),
                   Path(env.get("CASTDEN_COMFY_DIR", "/ComfyUI")),
                   int(number(env.get("CASTDEN_AGENT_PORT"), 19124, 1, 65535)),
                   int(number(env.get("CASTDEN_COMFY_PORT"), 8188, 1, 65535)), pod,
                   pod_key, base,
                   int(number(env.get("CASTDEN_VOLUME_BYTES"), 0, 0, 1e16)) or None, True)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def request_json(url: str, token: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    """"""
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=payload, method=method,
                                 headers={"Authorization": f"Bearer {token}",
                                          "User-Agent": "castden-agent/1", "Content-Type": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    try:
        with opener.open(req, timeout=HTTP_TIMEOUT) as response:
            data = response.read(MAX_RESPONSE + 1)
            if len(data) > MAX_RESPONSE:
                return 502, {}
            if not data:
                return response.status, {}
            try:
                value = json.loads(data)
                return response.status, value if isinstance(value, dict) else {}
            except ValueError:
                return 502, {}
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code, {}
    except (OSError, ValueError, urllib.error.URLError):
        return 503, {}

class Provider:
    def __init__(self, config: Config, request: Callable = request_json):
        self.config, self.request = config, request

    def state(self) -> str:
        c = self.config
        if not c.pod_key or not TASK_ID.fullmatch(c.pod_id):
            return "unknown"
        code, value = self.request(f"{c.provider_base}/pods/{c.pod_id}", c.pod_key)
        if code == 404:
            return "absent"
        if code != 200:
            return "unknown"
        row = value.get("pod", value.get("data", value))
        if not isinstance(row, dict) or row.get("id") != c.pod_id:
            return "unknown"
        state = str(row.get("desiredStatus") or row.get("status") or "").upper()
        
        observed = str(row.get("status") or row.get("runtimeStatus") or "").upper()
        if observed in {"STOPPED", "EXITED", "TERMINATED"}:
            return "stopped"
        return "running" if state in {"RUNNING", "STARTING"} else "unknown"

    def release(self) -> str:
        c = self.config
        if not c.pod_key or not TASK_ID.fullmatch(c.pod_id):
            return "refused"
        for action in ("terminate", "stop"):
            code, _ = self.request(f"{c.provider_base}/pods/{c.pod_id}/action", c.pod_key,
                                   "POST", {"action": action})
            if 200 <= code < 300:
                return f"{action}_requested"
        return "refused"

class Lease:
    """"""
    def __init__(self, config: Config, *, clock: Callable = time.time, path: Path | None = None):
        self.config, self.clock = config, clock
        self.path = path or config.state_dir / "lease.json"
        self.lock = threading.RLock()
        now = clock()
        try:
            value = read_json(self.path)
            if value.get("instance_id") != config.instance_id:
                raise ValueError("The saved lease belongs to a different instance.")
            hard = float(value["deadline_at"])
            idle = float(value["idle_deadline_at"])
            if not math.isfinite(hard) or not math.isfinite(idle):
                raise ValueError("The saved lease is invalid.")
            self.value = value
            self.value["deadline_at"] = min(hard, config.deadline_at)
            self.value["idle_deadline_at"] = min(idle, self.value["deadline_at"])
        except FileNotFoundError:
            self.value = {"instance_id": config.instance_id, "created_at": now,
                          "deadline_at": config.deadline_at,
                          "idle_deadline_at": min(now + config.lease_seconds, config.deadline_at),
                          "release": "pending", "compute_released": None}
        atomic_json(self.path, self.value)

    def renew(self, seconds: Any = None) -> dict:
        with self.lock:
            if self.expired() or self.value["release"] != "pending":
                raise ValueError("The instance lease expired; reconnect using a new instance.")
            ttl = number(seconds, self.config.lease_seconds, 0, 21600)
            self.value["idle_deadline_at"] = min(self.clock() + ttl, self.value["deadline_at"])
            atomic_json(self.path, self.value)
            return self.snapshot()

    def expired(self) -> bool:
        with self.lock:
            return self.clock() >= min(self.value["deadline_at"], self.value["idle_deadline_at"])

    def record_release(self, outcome: str, confirmed: bool | None = None) -> None:
        with self.lock:
            self.value.update(release=outcome, compute_released=confirmed)
            atomic_json(self.path, self.value)

    def snapshot(self) -> dict:
        with self.lock:
            return copy.deepcopy(self.value)

class TaskStore:
    """"""
    def __init__(self, root: Path, installer: Any, *, clock: Callable = time.time):
        self.root = directory(root)
        self.installer, self.clock = installer, clock
        self.lock = threading.RLock()

        self.cond = threading.Condition(self.lock)
        self.rows: dict[str, dict] = {}

        self._revisions: dict[str, int] = {}
        with self.lock:
            for path in sorted(root.glob("*.json")):
                row = read_json(path)
                if not TASK_ID.fullmatch(str(row.get("id", ""))) or path.stem != row["id"]:
                    raise ValueError("The saved installation journal is invalid.")
                if row.get("kind") != "install" or row.get("digest") != installer.manifest_digest(row.get("manifest")):
                    raise ValueError("The saved installation manifest is invalid.")
                if row["status"] in {"running", "unknown"}:
                    row.update(status="queued", error=None, progress={"phase": "resuming"})
                elif row["status"] == "cancellation_requested":
                    row.update(status="cancelled", error=None)
                self.rows[row["id"]] = row
                self._save(row)

    def _save(self, row: dict) -> None:

        with self.cond:
            atomic_json(self.root / f"{row['id']}.json", row)
            self._revisions[row["id"]] = self._revisions.get(row["id"], 0) + 1
            self.cond.notify_all()

    def _public(self, row: dict) -> dict:
        return safe_value({key: copy.deepcopy(value) for key, value in row.items() if key != "manifest"})

    def submit(self, task_id: str, kind: str, manifest: Any, accepted_origins: Any = ()) -> dict:
        if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id) or kind != "install":
            raise ValueError("Use a valid task identifier and the install task kind.")
        canonical = self.installer.validate_manifest(manifest)
        digest = self.installer.manifest_digest(canonical)

        if (not isinstance(accepted_origins, (list, tuple)) or len(accepted_origins) > 4
                or not all(isinstance(host, str) for host in accepted_origins)):
            raise ValueError("Accepted origins must be a short list of host names.")
        origins = sorted(set(accepted_origins))
        if origins and not set(origins) <= self.installer.declared_origin_hosts(canonical):
            raise ValueError("Accepted origins may name only hosts the manifest declares.")
        with self.lock:
            if task_id in self.rows:
                existing = self.rows[task_id]
                if existing["digest"] != digest or existing.get("accepted_origins", []) != origins:
                    raise Conflict("This task identifier already belongs to another manifest.")
                return self._public(existing)
            if len(self.rows) >= 1000:
                raise Conflict("This instance has reached its installation journal limit.")
            if any(row["status"] in ACTIVE for row in self.rows.values()):
                raise Conflict("Another installation is active; wait for its final status.")
            now = self.clock()
            row = {"id": task_id, "kind": kind, "digest": digest, "manifest": canonical,
                   "accepted_origins": origins, "status": "queued", "progress": {"phase": "queued"}, "error": None,
                   "receipt": None, "created_at": now, "updated_at": now, "last_progress_at": now}
            self._save(row)
            self.rows[task_id] = row
            return self._public(row)

    def get(self, task_id: str, *, wait: float | None = None) -> dict:
        """"""
        with self.cond:
            if task_id not in self.rows:
                raise KeyError(task_id)
            if wait:
                seen = self._revisions.get(task_id, 0)
                deadline = time.monotonic() + wait
                while task_id in self.rows and self._revisions.get(task_id, 0) == seen:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self.cond.wait(remaining)
            if task_id not in self.rows:
                raise KeyError(task_id)
            return self._public(self.rows[task_id])

    def cancel(self, task_id: str) -> dict:
        with self.lock:
            row = self.rows.get(task_id)
            if row is None:
                raise KeyError(task_id)
            if row["status"] in ACTIVE:
                row["status"] = "cancelled" if row["status"] == "queued" else "cancellation_requested"
                row["updated_at"] = self.clock()
                self._save(row)
            return self._public(row)

    def cancelled(self, task_id: str) -> bool:
        with self.lock:
            return self.rows[task_id]["status"] in {"cancelled", "cancellation_requested"}

    def update_progress(self, task_id: str, progress: dict) -> None:
        
        clean = safe_value(progress)
        encoded = json.dumps(clean, allow_nan=False)
        if not isinstance(clean, dict) or len(encoded) > 16384:
            raise ValueError("Installation progress exceeds its size limit.")
        with self.lock:
            row = self.rows[task_id]
            if row["progress"] != clean:
                row["last_progress_at"] = self.clock()
            row.update(progress=clean, updated_at=self.clock())
            self._save(row)

    def active(self) -> list[dict]:
        with self.lock:
            return [self._public(row) for row in self.rows.values() if row["status"] in ACTIVE]

    def run_next(self, models_dir: Path, stopping: Callable = lambda: False, *,
                 credentials: dict | None = None, quota_bytes: int | None = None,
                 volume_root: Path | None = None) -> bool:
        with self.lock:
            row = next((r for r in self.rows.values() if r["status"] == "queued"), None)
            if row is None:
                return False
            row.update(status="running", updated_at=self.clock())
            self._save(row)
            task_id, manifest = row["id"], copy.deepcopy(row["manifest"])
            accepted = tuple(row.get("accepted_origins") or ())
        try:
            receipt = self.installer.run_manifest(manifest,
                lambda progress: self.update_progress(task_id, progress),
                lambda: stopping() or self.cancelled(task_id), models_dir=models_dir,
                credentials=credentials or {}, quota_bytes=quota_bytes, volume_root=volume_root,
                accepted_origins=accepted)
            with self.lock:
                row = self.rows[task_id]
                if self.cancelled(task_id):
                    row.update(status="cancelled", error=None, receipt=None)
                elif stopping():
                    row.update(status="unknown", error="Agent restart interrupted installation; resume will verify existing files.", receipt=None)
                else:
                    row.update(status="succeeded", error=None, receipt=safe_value(receipt))
                row["updated_at"] = self.clock()
                self._save(row)
        except Exception as exc:
            with self.lock:
                row = self.rows[task_id]
                if self.cancelled(task_id):
                    row.update(status="cancelled", error=None, receipt=None)
                elif stopping():
                    row.update(status="unknown", error="Agent restart interrupted installation; resume will verify existing files.", receipt=None)
                elif isinstance(exc, self.installer.InstallCancelled):
                    row.update(status="cancelled", error=None, receipt=None)
                else:
                    detail = safe_text(exc) if isinstance(exc, self.installer.InstallError) else "Installation failed. Retry after checking storage and connectivity."
                    row.update(status="failed", error=detail, receipt=None)
                row["updated_at"] = self.clock()
                self._save(row)
        return True

class Conflict(ValueError):
    pass

class Artifacts:
    """"""
    def __init__(self, root: Path):
        self.root = directory(root)
        for kind in ("output", "input", "temp"):
            directory(root / kind)
        self.lock = threading.Lock()

    def _file(self, relative: str) -> Path:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts or len(path.parts) < 2 or path.parts[0] not in {"input", "output", "temp"}:
            raise ValueError("Invalid artifact path.")
        candidate = self.root / path
        for parent in (candidate, *candidate.parents):
            if parent == self.root.parent:
                break
            if parent.is_symlink():
                raise ValueError("Artifact paths cannot contain symbolic links.")
        return candidate

    def _inspect(self, relative: str) -> tuple[dict, os.stat_result]:
        path = self._file(relative)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            before = os.fstat(handle.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > 512 * 1024 * 1024:
                raise ValueError("Artifact size or type is not supported.")
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
            after = os.fstat(handle.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise Conflict("The artifact is still being written.")
        return {"path": relative, "bytes": after.st_size, "sha256": digest}, after

    def listing(self) -> dict:
        items = []
        with self.lock:
            for path in self.root.rglob("*"):
                if len(items) >= 512:
                    return {"items": items, "truncated": True}
                if path.is_file() and not path.is_symlink():
                    try:
                        items.append(self._inspect(path.relative_to(self.root).as_posix())[0])
                    except (ValueError, OSError):
                        continue
        return {"items": items, "truncated": False}

    def relieve_pressure(self, *, free: Callable[[], int] | None = None, clock: Callable = time.time) -> dict:
        """"""
        measure = free or (lambda: shutil.disk_usage(self.root).free)
        if measure() >= PRESSURE_FLOOR_BYTES:
            return {"evicted": 0, "bytes": 0}
        evicted = freed = 0
        with self.lock:
            now = clock()
            for kind in EVICTION_ORDER:
                candidates = sorted(((info.st_mtime, path, info.st_size) for path, info in _regular_files(self.root / kind)
                                     if now - info.st_mtime >= QUIET_SECONDS), key=lambda item: item[0])
                for _mtime, path, size in candidates:
                    if measure() >= PRESSURE_TARGET_BYTES:
                        return {"evicted": evicted, "bytes": freed}
                    try:
                        path.unlink()
                    except OSError:
                        continue
                    evicted += 1
                    freed += size
        return {"evicted": evicted, "bytes": freed}

    def acknowledge(self, items: Any) -> dict:
        if not isinstance(items, list) or len(items) > 128:
            raise ValueError("Acknowledge at most 128 artifact digests per request.")
        deleted = []
        with self.lock:
            for item in items:
                if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("sha256", ""))):
                    raise ValueError("Each acknowledgement requires an artifact path and SHA256.")
                path = self._file(item["path"])
                if not path.exists():
                    deleted.append(item["path"])
                    continue
                actual, inspected = self._inspect(item["path"])
                current = path.lstat()
                if actual["sha256"] != item["sha256"] or (current.st_ino, current.st_size, current.st_mtime_ns) != (inspected.st_ino, inspected.st_size, inspected.st_mtime_ns):
                    raise Conflict("The artifact changed; retrieve and verify its current bytes before acknowledgement.")
                path.unlink()
                deleted.append(item["path"])
        return {"acknowledged": deleted}

def renderer_credentials(config: Config) -> Config:
    """"""
    if config.comfy_token:
        return config
    if len(config.web_password) < 24:
        raise ValueError("Supply a random COMFY_WEB_PASSWORD with at least 24 characters.")
    import bcrypt
    path = config.state_dir / "login" / "PASSWORD"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as handle:
            existing = handle.read(128).strip()
        if TOKEN_HASH.fullmatch(existing) and bcrypt.checkpw(config.web_password.encode(), existing.encode()):
            return replace(config, comfy_token=existing)
        raise ValueError("The saved renderer credentials do not match this instance.")
    except FileNotFoundError:
        token = bcrypt.hashpw(config.web_password.encode(), bcrypt.gensalt()).decode()
        return replace(config, comfy_token=token)

def prepare_renderer(config: Config, artifacts: Artifacts) -> list[str]:
    if not TOKEN_HASH.fullmatch(config.comfy_token):
        raise ValueError("COMFY_API_TOKEN must be the bcrypt bearer used by renderer authentication.")
    if hmac.compare_digest(config.comfy_token, config.agent_token):
        raise ValueError("Renderer and agent credentials must be different.")
    if config.web_password:
        import bcrypt
        if not bcrypt.checkpw(config.web_password.encode(), config.comfy_token.encode()):
            raise ValueError("The renderer web password does not match its API bearer.")
    login = directory(config.state_dir / "login")
    
    if (login / "GUEST_MODE").exists():
        raise ValueError("Guest mode is not supported by the managed renderer.")
    target = config.comfy_dir / "login"
    if target.is_symlink():
        if target.resolve() != login.resolve():
            raise ValueError("The renderer login path points to another instance.")
    elif target.exists():
        if not target.is_dir() or any(target.iterdir()):
            raise ValueError("The renderer login path is not empty.")
        target.rmdir()
        target.symlink_to(login, target_is_directory=True)
    else:
        target.symlink_to(login, target_is_directory=True)
    password = login / "PASSWORD"
    fd = os.open(password, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(config.comfy_token + "\n")
        handle.flush()
        os.fsync(handle.fileno())
        os.fchmod(handle.fileno(), 0o600)

    return [sys.executable, "main.py", "--listen", "--port", str(config.comfy_port),
            "--disable-all-custom-nodes", "--output-directory", str(artifacts.root / "output"),
            "--input-directory", str(artifacts.root / "input"), "--temp-directory", str(artifacts.root / "temp"),
            "--whitelist-custom-nodes", *NODE_WHITELIST]

def verify_volume(config: Config) -> None:
    if not config.require_volume:
        return
    if not config.volume_bytes:
        raise ValueError("The network-volume quota was not provided.")
    try:
        result = subprocess.run(["df", "-PT", str(config.mount)], capture_output=True, text=True, timeout=5, check=True)
        rows = result.stdout.strip().splitlines()
        filesystem = rows[1].split()[1].lower() if len(rows) > 1 else ""
    except (OSError, subprocess.SubprocessError):
        raise ValueError("The managed network volume could not be verified.") from None
    if not (filesystem.startswith(("fuse", "nfs", "mfs", "ceph")) or "moose" in filesystem):
        raise ValueError("The managed network volume is not mounted.")

class Supervisor:
    """"""
    def __init__(self, config: Config, argv: list[str], *, on_spawn: Callable[[], None] | None = None):
        self.config, self.argv = config, argv
        self.on_spawn = on_spawn
        self.proc = None
        self.restarts, self.last_exit = 0, None
        self.lines = deque(maxlen=100)
        self.stopping = threading.Event()
        self.lock = threading.Lock()
        self.thread = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self._run, name="renderer", daemon=True)
        self.thread.start()

    def _pump(self, process: subprocess.Popen) -> None:
        try:
            while raw := process.stdout.readline(8192):
                line = safe_text(raw.rstrip())
                for secret in (self.config.comfy_token, self.config.agent_token, self.config.web_password, self.config.pod_key):
                    if secret:
                        line = line.replace(secret, "[redacted]")
                with self.lock:
                    self.lines.append(line)
                log(line)
        except (OSError, ValueError):
            pass

    def _run(self) -> None:
        attempt = 0
        while not self.stopping.is_set():
            env = dict(os.environ)
            for key in list(env):
                if key == "PYTHONPATH" or key.startswith("RUNPOD_") or any(part in key for part in ("AGENT_TOKEN", "COMFY_API_TOKEN", "COMFY_WEB_PASSWORD", "CIVITAI", "HF_TOKEN")):
                    env.pop(key, None)
            try:
                with self.lock:
                    if self.stopping.is_set():
                        return
                    process = subprocess.Popen(self.argv, cwd=self.config.comfy_dir, env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
                    self.proc = process
                if self.on_spawn:

                    self.on_spawn()
                threading.Thread(target=self._pump, args=(process,), daemon=True).start()
                started = time.monotonic()
                self.last_exit = process.wait()
                if self.stopping.is_set():
                    return
                self.restarts += 1
                attempt = 0 if time.monotonic() - started > 120 else attempt + 1
            except OSError:
                log("Renderer launch failed; retrying within the instance deadline.")
                attempt += 1
            self.stopping.wait(RESTART_BACKOFF[min(attempt, len(RESTART_BACKOFF) - 1)])

    def stop(self) -> None:
        self.stopping.set()
        with self.lock:
            process = self.proc
        if process and process.poll() is None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait(timeout=5)
            except ProcessLookupError:
                pass
        if self.thread:
            self.thread.join(timeout=2)

    def snapshot(self) -> dict:
        with self.lock:
            return {"alive": bool(self.proc and self.proc.poll() is None), "restarts": self.restarts,
                    "last_exit_code": self.last_exit, "log_tail": list(self.lines)[-15:]}

class Runtime:
    def __init__(self, config: Config, installer: Any, *, provider: Any = None, clock: Callable = time.time):
        self.config, self.installer, self.clock = config, installer, clock
        self.provider = provider or Provider(config)
        self.owner = OwnerLock(config.state_dir / "owner.lock")
        self.lease = Lease(config, clock=clock)
        self.tasks = TaskStore(config.state_dir / "tasks", installer, clock=clock)
        self.artifacts = Artifacts(scratch_root() / "artifacts")
        self.supervisor = None
        self.stopping = threading.Event()
        self.startup_error = None
        self.guard_thread = None
        self.worker_thread = None
        self.comfy_ready_thread = None
        self.last_provider_state = "unknown"
        self.storage_verified = False

        self._boot_marks: dict[str, float] = {
            "container_start": _BOOT_MONOTONIC,
            "agent_import": _BOOT_AGENT_IMPORT,
            "config_valid": time.monotonic(),
        }

    def mark_boot(self, name: str) -> None:
        """"""
        self._boot_marks.setdefault(name, time.monotonic())

    def boot_phases(self) -> dict:
        """"""
        base = self._boot_marks["container_start"]
        phases: dict[str, float] = {"container_start_epoch": round(_BOOT_EPOCH, 3)}
        for name in BOOT_PHASE_ORDER:
            value = self._boot_marks.get(name)
            if value is not None:
                phases[name] = round(value - base, 3)
        return phases

    def start(self) -> None:
        
        self.guard_thread = threading.Thread(target=self._guard, name="lease", daemon=True)
        self.guard_thread.start()
        try:
            verify_volume(self.config)
            self.storage_verified = self.config.require_volume
            self.mark_boot("volume_mounted")
            threading.Thread(target=self._purge_legacy, name="legacy-purge", daemon=True).start()
            self._relieve_pressure()
            if self.config.role == "renderer":
                self.config = renderer_credentials(self.config)
                argv = prepare_renderer(self.config, self.artifacts)
                if not self.lease.expired():
                    self.supervisor = Supervisor(self.config, argv, on_spawn=lambda: self.mark_boot("comfy_spawned"))
                    self.supervisor.start()
                    self.comfy_ready_thread = threading.Thread(target=self._watch_comfy_ready, name="comfy-ready", daemon=True)
                    self.comfy_ready_thread.start()
            self.worker_thread = threading.Thread(target=self._worker, name="install", daemon=True)
            self.worker_thread.start()
        except ValueError as exc:
            self.startup_error = safe_text(exc)
            log(self.startup_error)
        except Exception:
            self.startup_error = "Runtime preparation failed. Check storage, the image and renderer credentials."
            log(self.startup_error)

    def _watch_comfy_ready(self) -> None:
        """"""
        while not self.stopping.is_set() and not self.lease.expired():
            code, value = request_json(f"http://127.0.0.1:{self.config.comfy_port}/system_stats", self.config.comfy_token)
            devices = value.get("devices")
            if code == 200 and isinstance(devices, list) and any(isinstance(d, dict) and d.get("type") == "cuda" for d in devices):
                self.mark_boot("comfy_ready")
                return
            self.stopping.wait(2)

    def busy(self) -> bool:
        if self.config.role != "renderer" or not self.config.comfy_token:
            return False
        code, value = request_json(f"http://127.0.0.1:{self.config.comfy_port}/prompt", self.config.comfy_token)
        info = value.get("exec_info")
        return code == 200 and isinstance(info, dict) and isinstance(info.get("queue_remaining"), int) and info["queue_remaining"] > 0

    def _worker(self) -> None:
        while not self.stopping.is_set():
            if not self.lease.expired() and not self.startup_error:
                try:
                    self.tasks.run_next(self.config.mount / "ComfyUI" / "models",
                        lambda: self.stopping.is_set() or self.lease.expired(),
                        credentials={"civitai": os.environ.get("CIVITAI_API_KEY", "")},
                        quota_bytes=self.config.volume_bytes, volume_root=self.config.mount)
                except Exception:
                    self.startup_error = "Installation state could not be saved. Reconnect to inspect the operation."
            self.stopping.wait(0.25)

    def guard_tick(self) -> None:
        if not self.lease.expired():
            progressing = False
            for task in self.tasks.active():
                if self.clock() - task["last_progress_at"] >= self.config.task_idle_seconds:
                    self.tasks.cancel(task["id"])
                elif task["status"] == "running":
                    progressing = True
            if progressing or self.busy():
                self.lease.renew()
            return
        for task in self.tasks.active():
            self.tasks.cancel(task["id"])
        if self.supervisor:
            self.supervisor.stop()
        self.last_provider_state = self.provider.state()
        if self.last_provider_state in {"absent", "stopped"}:
            self.lease.record_release("confirmed", True)
            return
        outcome = self.provider.release()
        self.lease.record_release(outcome, None)

    def _purge_legacy(self) -> None:
        try:
            result = purge_legacy_artifacts(self.config.mount, self.config.instance_id, clock=self.clock)
        except Exception:
            log("The legacy artifact sweep stopped early; nothing it did not remove is at risk.")
            return
        if result["files"] or result["skipped_live"]:
            log(f"Removed {result['files']} legacy generated file(s), {result['bytes']} bytes, from "
                f"{result['instances']} earlier instance folder(s); {result['skipped_live']} live instance(s) left alone.")

    def _relieve_pressure(self) -> None:
        try:
            result = self.artifacts.relieve_pressure(clock=self.clock)
        except Exception:
            log("The disk-pressure check could not complete; it retries on the next pass.")
            return
        if result["evicted"]:
            log(f"Disk nearly full: evicted {result['evicted']} oldest artifact(s), {result['bytes']} bytes.")

    def _guard(self) -> None:
        while not self.stopping.is_set():
            try:
                self.guard_tick()
            except Exception:
                log("Lifecycle reconciliation needs retry; no release is claimed.")
            self._relieve_pressure()
            self.stopping.wait(10)

    def status(self) -> dict:
        return {"product": "castden-agent", "protocol_version": PROTOCOL,
                "instance_id": self.config.instance_id, "role": self.config.role,
                "image_version": os.environ.get("CASTDEN_IMAGE_VERSION", "unknown"),
                "components": {key: os.environ.get(env, "unknown") for key, env in (
                    ("comfyui", "CASTDEN_COMFYUI_VERSION"), ("torch", "CASTDEN_TORCH_VERSION"),
                    ("login", "CASTDEN_LOGIN_NODE_SHA"), ("krea2_edit", "CASTDEN_KREA2_EDIT_SHA"),
                    ("kjnodes", "CASTDEN_KJNODES_SHA"))} if self.config.role == "renderer" else {},
                "capabilities": ["install", "cancel", "lease", "artifact_ack", "survey"],
                "ready": self.startup_error is None and not self.lease.expired(),
                "error": self.startup_error, "lease": self.lease.snapshot(),
                "tasks": self.tasks.active(), "renderer": self.supervisor.snapshot() if self.supervisor else None,
                "artifacts": {"retention": "until_acknowledged_or_pod_end", "durable": False, "location": "container"},
                "storage": {"network_verified": self.storage_verified, "quota_bytes": self.config.volume_bytes},

                "release_credential": bool(self.config.pod_key),
                "provider_state": self.last_provider_state,
                "boot_phases": self.boot_phases()}

    def survey(self, value: dict) -> dict:
        """"""
        wanted = value.get("paths") if isinstance(value, dict) else None
        if not isinstance(wanted, list) or len(wanted) > MAX_SURVEY_PATHS:
            raise ValueError(
                f"A survey asks about a list of at most {MAX_SURVEY_PATHS} paths.")
        root = self.config.mount.resolve()
        mounted = root.is_dir()
        out: dict[str, Any] = {"mount": str(root), "mounted": mounted,
                               "quota_bytes": self.config.volume_bytes,
                               "used_bytes": None, "files": []}
        if not mounted:
            return out
        try:
            done = subprocess.run(["du", "-sk", str(root)], capture_output=True,
                                  text=True, timeout=120, check=True)
            out["used_bytes"] = int(done.stdout.split()[0]) * 1024
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):

            out["used_bytes"] = None
        for entry in wanted:
            if not isinstance(entry, str) or not entry:
                raise ValueError("Every surveyed path is a non-empty string.")
            row: dict[str, Any] = {"path": entry}
            try:
                target = (root / entry).resolve()
                if not target.is_relative_to(root):
                    raise ValueError("outside the mount")
                found = target.stat()
                row["bytes"] = found.st_size if stat.S_ISREG(found.st_mode) else None
                row["present"] = stat.S_ISREG(found.st_mode)
            except ValueError:
                raise ValueError("A surveyed path must be inside the volume.") from None
            except OSError:

                row["bytes"] = None
                row["present"] = False
            out["files"].append(row)
        return out

    def submit(self, value: dict) -> dict:
        if self.startup_error or self.lease.expired():
            raise Conflict("This instance is not accepting installation tasks.")
        if not {"id", "kind", "manifest"} <= set(value) <= {"id", "kind", "manifest", "accepted_origins"}:
            raise ValueError("Tasks require id, kind and manifest, and may name accepted_origins.")
        return self.tasks.submit(value["id"], value["kind"], value["manifest"], value.get("accepted_origins", ()))

    def stop(self) -> None:
        self.stopping.set()
        if self.supervisor:
            self.supervisor.stop()
        if self.worker_thread:
            self.worker_thread.join(timeout=15)
        if self.comfy_ready_thread:
            self.comfy_ready_thread.join(timeout=5)
        if self.guard_thread:
            self.guard_thread.join(timeout=HTTP_TIMEOUT * 3 + 2)
        
        if not self.worker_thread or not self.worker_thread.is_alive():
            self.owner.close()

class HTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 16

    def __init__(self, address, runtime: Runtime):
        self.runtime = runtime
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(address, Handler)

        runtime.mark_boot("http_listening")

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        log("Agent request could not be completed.")

class Handler(BaseHTTPRequestHandler):
    server_version = "CastdenAgent/1"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(HTTP_TIMEOUT)

    def log_message(self, *_args):
        pass

    def _reply(self, code: int, value: dict) -> None:
        body = json.dumps(value, separators=(",", ":"), allow_nan=False).encode()
        if len(body) > MAX_RESPONSE:
            code, body = 500, b'{"error":"Response exceeded its size limit."}'
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.wfile.write(body)

    def _authenticated(self) -> bool:
        expected = f"Bearer {self.server.runtime.config.agent_token}"
        actual = self.headers.get("Authorization", "")
        if len(actual) > 1024 or not hmac.compare_digest(actual.encode(), expected.encode()):
            self._reply(401, {"error": "Agent authentication failed."})
            return False
        if self.headers.get("Origin"):
            self._reply(403, {"error": "Use the local controller for managed operations."})
            return False
        if len(self.path) > 256:
            self._reply(400, {"error": "Invalid agent request path."})
            return False
        if "?" in self.path:

            query = self.path.partition("?")[2]
            match = TASK_WAIT_QUERY.fullmatch(query)
            if self.command != "GET" or not match or not 0 <= int(match[1]) <= MAX_TASK_WAIT_SECONDS:
                self._reply(400, {"error": "Invalid agent request path."})
                return False
        return True

    def _body(self) -> dict:
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,8}", lengths[0]):
            raise ValueError("A bounded Content-Length is required.")
        size = int(lengths[0])
        if size > MAX_BODY:
            raise OverflowError()
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Send an application/json request body.")
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError("The request body was incomplete.")
        value = json.loads(data, parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if not isinstance(value, dict):
            raise ValueError("The request body must be an object.")
        return value

    def do_GET(self):
        self._dispatch(False)

    def do_POST(self):
        self._dispatch(True)

    def _dispatch(self, mutation: bool):
        if not self._authenticated():
            return
        runtime = self.server.runtime
        try:
            body = self._body() if mutation else {}
            path, _, query = self.path.partition("?")

            wait = int(query[len("wait="):]) if query else None
            if not mutation and path in {"/v1/status", "/status", "/agent/status"}:
                if wait is not None:
                    raise ValueError("This endpoint does not accept a wait parameter.")
                return self._reply(200, runtime.status())
            if mutation and path in {"/v1/lease", "/lease", "/agent/lease"}:
                return self._reply(200, runtime.lease.renew(body.get("seconds", body.get("ttl_seconds"))))
            if mutation and path == "/v1/tasks":
                return self._reply(202, runtime.submit(body))
            if mutation and path == "/v1/survey":

                return self._reply(200, runtime.survey(body))
            if mutation and path == "/v1/renderer/credentials":
                if body or runtime.config.role != "renderer" or runtime.startup_error or not runtime.config.comfy_token:
                    raise Conflict("Renderer credentials are unavailable until renderer preparation succeeds.")
                return self._reply(200, {"comfy_api_token": runtime.config.comfy_token})
            if not mutation and path == "/v1/artifacts":
                if wait is not None:
                    raise ValueError("This endpoint does not accept a wait parameter.")
                return self._reply(200, runtime.artifacts.listing())
            if mutation and path == "/v1/artifacts/ack":
                if runtime.busy():
                    raise Conflict("Wait for renderer work to finish before acknowledging artifacts.")
                return self._reply(200, runtime.artifacts.acknowledge(body.get("items")))
            match = re.fullmatch(r"/v1/tasks/([A-Za-z0-9][A-Za-z0-9_-]{0,95})(/cancel)?", path)
            if match and mutation == bool(match[2]):
                value = runtime.tasks.cancel(match[1]) if mutation else runtime.tasks.get(match[1], wait=wait)
                return self._reply(200, value)
            if wait is not None:
                raise ValueError("Invalid agent request path.")
            self._reply(404, {"error": "Agent endpoint not found."})
        except KeyError:
            self._reply(404, {"error": "Installation task not found."})
        except Conflict as exc:
            self._reply(409, {"error": safe_text(exc)})
        except runtime.installer.InstallError as exc:
            self._reply(400, {"error": safe_text(exc)})
        except OverflowError:
            self._reply(413, {"error": "Request exceeds the size limit."})
        except (ValueError, TypeError):
            self._reply(400, {"error": "Invalid request. Check the task identifier, manifest and request fields."})
        except (TimeoutError, socket.timeout):
            self._reply(408, {"error": "Request timed out."})
        except Exception:
            self._reply(503, {"error": "Agent state is unavailable. Reconnect to inspect the operation."})

def emergency_guard() -> None:
    """"""
    env = os.environ
    deadline = number(env.get("CASTDEN_DEADLINE_AT"), time.time(), 0, 1e12)
    config = Config(Path("/workspace"), "startup", "download", "", "", "", deadline,
                    pod_id=env.get("RUNPOD_POD_ID", ""),
                    pod_key=env.get("RUNPOD_POD_KEY", "") or env.get("RUNPOD_API_KEY", ""))
    provider = Provider(config)
    while True:
        if time.time() >= deadline:
            if provider.state() in {"absent", "stopped"}:
                return
            provider.release()
        time.sleep(10)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate environment without starting services.")
    args = parser.parse_args()
    runtime = None
    server = None
    try:
        config = Config.environment()
        if args.check:
            print("Managed runtime configuration is valid.")
            return 0
        
        threading.Thread(target=emergency_guard, name="absolute-deadline", daemon=True).start()
        import model_install
        runtime = Runtime(config, model_install)
        server = HTTPServer(("0.0.0.0", config.port), runtime)
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
        signal.signal(signal.SIGINT, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
        runtime.start()
        log("Agent ready; installation state and lifecycle are available.")
        server.serve_forever(poll_interval=0.5)
        return 0
    except Exception:
        log("Managed runtime startup failed. The absolute compute deadline remains active.")
        if args.check:
            return 1
        emergency_guard()
        return 1
    finally:
        if server:
            server.server_close()
        if runtime:
            runtime.stop()

_BOOT_AGENT_IMPORT = time.monotonic()

if __name__ == "__main__":
    raise SystemExit(main())
