""""""
from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

class InstallError(RuntimeError):
    """"""

class InstallCancelled(InstallError):
    """"""

class _TransferInterrupted(InstallError):
    """"""

class _StreamTooSlow(_TransferInterrupted):
    """"""

CHUNK = 1024 * 1024
TIMEOUT = 30
RESERVE_BYTES = 1024 * 1024 * 1024

MAX_CONCURRENT_FILES = 4

SEGMENT_THRESHOLD_BYTES = 1024 * 1024 * 1024

TARGET_SEGMENT_BYTES = 2 * 1024 * 1024 * 1024
MAX_SEGMENTS = 8

MIN_STEAL_BYTES = 32 * 1024 * 1024

MAX_RANGE_FAILURES = 12

MIN_STREAM_BYTES_PER_SECOND = 2 * 1024 * 1024

STREAM_GRACE_SECONDS = 20

MIN_SEGMENT_BYTES = 64 * 1024 * 1024

CHECKPOINT_SECONDS = 5.0

_REFUSALS = (401, 403, 404, 410)
_FOLDERS = {"diffusion_models", "text_encoders", "vae", "loras", "checkpoints", "upscale_models"}
_HEX = re.compile(r"^[0-9a-f]{64}$")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,180}$")

_ORIGIN_NAME = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
_ORIGIN_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_ORIGIN_PATH = re.compile(r"^/(?:[A-Za-z0-9][A-Za-z0-9._-]*/)+$")
_ORIGIN_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*\.safetensors$")
_BUILTIN_FAMILIES = {"huggingface", "civitai", "github"}
_BUILTIN_DOMAINS = ("huggingface.co", "hf.co", "civitai.com", "github.com", "githubusercontent.com")
_BUILTIN_HOSTS = {"civitai-delivery-worker-prod.cloudflare.workers.dev",
                  "civitai-delivery-worker-prod.5ac0637cfd0766c97916cefa3764fbdf.r2.cloudflarestorage.com"}
_LOCAL_SUFFIXES = (".local", ".internal", ".localhost", ".arpa", ".invalid", ".test")

def _validate_origins(value: object) -> list[dict]:
    """"""
    if not isinstance(value, list) or len(value) != 1:
        raise InstallError("A pack may declare exactly one download origin of its own.")
    origin = value[0]
    if not isinstance(origin, dict) or set(origin) != {"name", "base"} or not all(isinstance(origin[k], str) for k in origin):
        raise InstallError("A pack's download origin needs exactly a name and a base URL.")
    name, base = origin["name"], origin["base"]
    if not _ORIGIN_NAME.fullmatch(name) or name in _BUILTIN_FAMILIES:
        raise InstallError("A pack's download origin needs its own short lowercase name.")
    host = ""
    try:
        parsed = urllib.parse.urlsplit(base)
        host = parsed.hostname or ""
        well_formed = (parsed.scheme == "https" and parsed.netloc == host and not parsed.query and not parsed.fragment
                       and not any(c in base for c in "?#%\\") and _ORIGIN_HOST.fullmatch(host) is not None
                       and _ORIGIN_PATH.fullmatch(parsed.path) is not None)
    except ValueError:
        well_formed = False
    if not well_formed or host.endswith(_LOCAL_SUFFIXES):
        raise InstallError("A pack's download origin must be one public HTTPS folder ending in '/', with no port, query or credentials.")
    if host in _BUILTIN_HOSTS or any(host == d or host.endswith("." + d) for d in _BUILTIN_DOMAINS):
        raise InstallError("A pack's download origin cannot be a host that already has its own download rules.")
    return [{"name": name, "base": base}]

def _origin_host(family: str, url: str) -> str | None:
    """"""
    return urllib.parse.urlsplit(url).hostname if family.startswith("origin:") else None

def _url_family(url: str, origins: list | tuple = ()) -> str:
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443) or parsed.fragment:
            raise ValueError
        path = urllib.parse.unquote(parsed.path)
        if any(p in (".", "..") for p in path.split("/")) or "\\" in path:
            raise ValueError
        if parsed.hostname == "huggingface.co" and not parsed.query and re.fullmatch(
                r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/resolve/[0-9a-f]{40}/[A-Za-z0-9_./-]+", path):
            return "huggingface"
        if parsed.hostname == "civitai.com" and re.fullmatch(r"/api/download/models/[1-9][0-9]*", path):
            query = urllib.parse.parse_qs(parsed.query, strict_parsing=True)
            if set(query) == {"fileId"} and len(query["fileId"]) == 1 and re.fullmatch(r"[1-9][0-9]*", query["fileId"][0]):
                return "civitai"
        if parsed.hostname == "github.com" and not parsed.query and re.fullmatch(
                r"/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/releases/download/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", path):
            return "github"

        for origin in origins:
            base = urllib.parse.urlsplit(origin["base"])
            rest = parsed.path[len(base.path):]
            if (parsed.netloc == base.netloc and not parsed.query and "%" not in parsed.path
                    and parsed.path.startswith(base.path) and _ORIGIN_FILE.fullmatch(rest)):
                return "origin:" + origin["name"]
    except (ValueError, TypeError):
        pass
    raise InstallError("Model sources must use an approved HTTPS origin and a pinned artifact identity.")

def validate_manifest(manifest: object) -> dict:
    """"""
    required_keys = {"schema", "module", "version", "files"}
    if (not isinstance(manifest, dict) or set(manifest) not in (required_keys, required_keys | {"origins"})
            or type(manifest["schema"]) is not int or manifest["schema"] != 1):
        raise InstallError("Unsupported model manifest. Install a compatible module package.")
    origins = _validate_origins(manifest["origins"]) if "origins" in manifest else []
    if not all(isinstance(manifest[k], str) and _NAME.fullmatch(manifest[k]) for k in ("module", "version")):
        raise InstallError("The module identity is invalid.")
    files = manifest["files"]
    if not isinstance(files, list) or not 1 <= len(files) <= 256:
        raise InstallError("A model manifest must declare between 1 and 256 files.")
    names, normalized = set(), []
    for entry in files:
        required = {"group", "path", "bytes", "sha256", "url", "auth"}
        if not isinstance(entry, dict) or not required.issubset(entry) or set(entry) - required - {"seed", "mirrors"}:
            raise InstallError("A model entry has missing or unsupported fields.")
        path = entry["path"]
        if not isinstance(path, str):
            raise InstallError("A model destination is invalid.")
        parts = path.split("/")
        if len(parts) != 2 or parts[0] not in _FOLDERS or not _NAME.fullmatch(parts[1]) or not parts[1].endswith(".safetensors") or path.casefold() in names:
            raise InstallError("Model destinations must be unique safe filenames in supported model folders.")
        names.add(path.casefold())
        if not isinstance(entry["group"], str) or not _NAME.fullmatch(entry["group"]):
            raise InstallError("A model group is invalid.")
        if type(entry["bytes"]) is not int or not 1 <= entry["bytes"] <= 512 * 1024**3 or not isinstance(entry["sha256"], str) or not _HEX.fullmatch(entry["sha256"]):
            raise InstallError("Every model requires an exact byte count and SHA-256 digest.")
        if entry["auth"] not in ("none", "civitai", "huggingface"):
            raise InstallError("The model authentication provider is unsupported.")
        if "seed" in entry:
            if entry["url"] is not None or entry["auth"] != "none" or entry["seed"] != parts[1]:
                raise InstallError("Bundled model sources must name the destination filename only.")
            if entry.get("mirrors"):
                raise InstallError("A bundled model ships inside the image and cannot declare mirrors.")
        else:
            if not isinstance(entry["url"], str):
                raise InstallError("A required model does not have a download source.")
            family = _url_family(entry["url"], origins)
            if entry["auth"] not in ("none", family) or (family.startswith("origin:") and entry["auth"] != "none"):
                raise InstallError("A credential can only be used with its declared origin.")

        mirrors = entry.get("mirrors", [])
        if not isinstance(mirrors, list) or len(mirrors) > 4:
            raise InstallError("Model mirrors must be a short list of alternative sources.")
        for mirror in mirrors:
            if not isinstance(mirror, dict) or set(mirror) != {"url", "auth"} or not isinstance(mirror["url"], str):
                raise InstallError("Each model mirror requires exactly a url and an auth provider.")
            if mirror["auth"] not in ("none", "civitai", "huggingface"):
                raise InstallError("The model authentication provider is unsupported.")
            mirror_family = _url_family(mirror["url"], origins)
            if mirror["auth"] not in ("none", mirror_family) or (mirror_family.startswith("origin:") and mirror["auth"] != "none"):
                raise InstallError("A credential can only be used with its declared origin.")
        normalized.append(dict(entry))
    document = {"schema": 1, "module": manifest["module"], "version": manifest["version"], "files": sorted(normalized, key=lambda item: item["path"])}

    if origins:
        document["origins"] = origins
    return document

def declared_origin_hosts(document: dict) -> set[str]:
    """"""
    return {urllib.parse.urlsplit(origin["base"]).hostname for origin in document.get("origins", [])}

def manifest_digest(manifest: object) -> str:
    return hashlib.sha256(json.dumps(validate_manifest(manifest), sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def _safe_location(path: Path, *, directory: bool = False) -> None:
    if not path.is_absolute():
        raise InstallError("Model storage must use an absolute path.")
    for parent in [*reversed(path.parents), path]:
        try:
            mode = parent.lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode):
            raise InstallError("Model storage contains a symbolic link. Choose a regular storage folder.")
        if parent != path or directory:
            if not stat.S_ISDIR(mode):
                raise InstallError("Model storage is not a regular directory.")
        elif not stat.S_ISREG(mode):
            raise InstallError("A model destination is not a regular file.")

def _cancelled(cancelled) -> None:
    if cancelled():
        raise InstallCancelled("Installation cancelled. Completed models and partial downloads are kept for resume.")

def _emit(progress, **event) -> None:
    progress(event)

def _hash(path: Path, cancelled) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(CHUNK):
            _cancelled(cancelled)
            digest.update(chunk)
    return digest.hexdigest()

@contextmanager
def _locked(root: Path):
    import fcntl
    _safe_location(root, directory=True)
    root.mkdir(parents=True, exist_ok=True)
    lock = root / ".castden-model-install.lock"
    _safe_location(lock)
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "a+b") as stream:
        try:
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise InstallError("Another installer is using this model volume. Wait for it to finish, then retry.") from None
        try:
            yield
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

def _atomic_json(path: Path, value: dict) -> None:
    _safe_location(path)
    fd, temporary = tempfile.mkstemp(prefix=".receipt-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True, separators=(",", ":"))
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _sync_directory(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)

def _sync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def _used_bytes(root: Path, cancelled) -> int:
    total = 0
    for directory, dirs, files in os.walk(root, followlinks=False):
        _cancelled(cancelled)
        dirs[:] = [name for name in dirs if not (Path(directory) / name).is_symlink()]
        for name in files:
            info = (Path(directory) / name).lstat()
            if stat.S_ISREG(info.st_mode):
                total += info.st_size
    return total

def _space(root: Path, needed: int, cancelled, quota_bytes: int | None, volume_root: Path | None) -> None:
    free = shutil.disk_usage(root).free
    if quota_bytes is not None:
        if type(quota_bytes) is not int or quota_bytes <= 0 or volume_root is None:
            raise InstallError("The volume capacity must be paired with its mounted storage root.")
        _safe_location(volume_root, directory=True)
        if not root.is_relative_to(volume_root):
            raise InstallError("Model storage must belong to the measured volume.")
        free = min(free, quota_bytes - _used_bytes(volume_root, cancelled))
    if free < needed + RESERVE_BYTES:
        raise InstallError("The model volume does not have enough free space. Increase its capacity and retry; partial downloads are kept.")

def _redirect_allowed(family: str, url: str, origin_host: str | None = None) -> bool:
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port not in (None, 443) or parsed.fragment:
            return False
        host = parsed.hostname or ""
        if family.startswith("origin:"):
            return origin_host is not None and parsed.netloc == origin_host
        if family == "huggingface":
            return host == "huggingface.co" or host in {"cdn-lfs.huggingface.co", "cdn-lfs-us-1.hf.co", "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co", "us.aws.cdn.hf.co"}
        if family == "civitai":
            return host in {"civitai.com", "b2.civitai.com", "civitai-delivery-worker-prod.cloudflare.workers.dev",
                            "civitai-delivery-worker-prod.5ac0637cfd0766c97916cefa3764fbdf.r2.cloudflarestorage.com"}
        return family == "github" and host in {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
    except ValueError:
        return False

class _Redirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, family, origin_host=None):
        self.family = family
        self.origin_host = origin_host

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _redirect_allowed(self.family, newurl, self.origin_host):
            raise InstallError("The model origin redirected to an unapproved destination.")
        result = super().redirect_request(req, fp, code, msg, headers, newurl)
        if result is not None and urllib.parse.urlsplit(req.full_url).netloc != urllib.parse.urlsplit(newurl).netloc:
            for collection in (result.headers, result.unredirected_hdrs):
                for key in list(collection):
                    if key.lower() in {"authorization", "cookie", "proxy-authorization"}:
                        del collection[key]
        return result

def _open(entry: dict, offset: int, credentials: dict):

    family = _url_family(entry["url"], entry.get("origins", ()))
    headers = {"User-Agent": "castden-model-installer/1", "Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    if entry["auth"] != "none":
        if family.startswith("origin:"):
            raise InstallError("A credential can only be used with its declared origin.")
        headers["Authorization"] = "Bearer " + credentials[entry["auth"]]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(family, _origin_host(family, entry["url"])))
    return opener.open(urllib.request.Request(entry["url"], headers=headers), timeout=TIMEOUT)

def _sources(entry: dict, origins: list | tuple = (), credentials: dict | None = None) -> list[dict]:
    """The primary source, then each mirror. Given the credentials, a mirror whose key is absent is left out:
    it can only fail, and every failure counts against the transfer."""
    held = tuple(origins)
    sources = [{"url": entry["url"], "auth": entry["auth"], "origins": held}]
    for mirror in entry.get("mirrors", []):
        if credentials is not None and mirror["auth"] != "none" and not credentials.get(mirror["auth"]):
            continue
        sources.append({"url": mirror["url"], "auth": mirror["auth"], "origins": held})
    return sources

def _open_range(source: dict, start: int, end: int, credentials: dict):
    """"""
    family = _url_family(source["url"], source.get("origins", ()))
    headers = {"User-Agent": "castden-model-installer/1", "Accept-Encoding": "identity",
               "Range": f"bytes={start}-{end}"}
    if source["auth"] != "none":
        if family.startswith("origin:"):
            raise InstallError("A credential can only be used with its declared origin.")
        headers["Authorization"] = "Bearer " + credentials[source["auth"]]
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Redirects(family, _origin_host(family, source["url"])))
    return opener.open(urllib.request.Request(source["url"], headers=headers), timeout=TIMEOUT)

class _Rate:
    """"""

    def __init__(self, alpha: float = 0.3):
        self._alpha = alpha
        self._value: float | None = None
        self._at: float | None = None
        self._bytes: int | None = None

    def sample(self, completed_bytes: int) -> float | None:
        now = time.monotonic()
        if self._at is not None and self._bytes is not None and now > self._at:
            instantaneous = (completed_bytes - self._bytes) / (now - self._at)
            self._value = instantaneous if self._value is None else self._alpha * instantaneous + (1 - self._alpha) * self._value
        self._at, self._bytes = now, completed_bytes
        return self._value

class _Overall:
    """"""

    def __init__(self, total_bytes: int):
        self._lock = threading.Lock()
        self._live: dict[str, int] = {}
        self._total = total_bytes

    def update(self, path: str, completed_bytes: int) -> None:
        with self._lock:
            self._live[path] = completed_bytes

    def fields(self) -> dict:
        with self._lock:
            return {"overall_completed_bytes": sum(self._live.values()), "overall_total_bytes": self._total}

def _ranges_record(part: Path) -> Path:
    """Beside a segmented partial: the byte ranges it still lacks. Without it the partial counts for nothing."""
    return part.with_name(part.name + ".ranges")

def _read_missing(part: Path, size: int) -> list[tuple[int, int]] | None:
    """The ranges a kept segmented partial still lacks, or None when there is no trustworthy record."""
    record = _ranges_record(part)
    try:
        if record.is_symlink() or part.is_symlink() or not part.is_file():
            return None
        data = json.loads(record.read_text(encoding="utf-8"))
        if data.get("schema") != 1 or data.get("size") != size or os.stat(part).st_size > size:
            return None
        missing, previous = [], -1
        for span in data["missing"]:
            start, end = span
            if type(start) is not int or type(end) is not int or not previous < start <= end < size:
                return None
            missing.append((start, end))
            previous = end
        return missing
    except (OSError, ValueError, KeyError, TypeError):
        return None

def _write_missing(part: Path, size: int, missing: list[tuple[int, int]]) -> None:
    _atomic_json(_ranges_record(part), {"schema": 1, "size": size, "missing": [[s, e] for s, e in missing]})

def _forget_ranges(part: Path) -> None:
    try:
        os.unlink(_ranges_record(part))
    except FileNotFoundError:
        pass

def _partial_bytes(part: Path, size: int) -> int:
    """Bytes a partial already holds: a segmented one by its record, a streamed one by its length."""
    missing = _read_missing(part, size)
    if missing is not None:
        return size - sum(e - s + 1 for s, e in missing)
    if _ranges_record(part).exists():
        return 0
    return part.stat().st_size if part.exists() else 0

def _transfer(entry, part, credentials, progress, cancelled, *, seed_dir: Path,
             file_index: int = 1, file_count: int = 1, attempt: int = 1,
             overall: _Overall | None = None, origins: list | tuple = ()) -> str | None:
    """"""
    if _ranges_record(part).exists():
        # A segmented partial has holes, so its length says nothing about what it holds: start over.
        _safe_location(part)
        if part.exists():
            os.truncate(part, 0)
        _forget_ranges(part)
    have = part.stat().st_size if part.exists() else 0
    size = entry["bytes"]
    if have > size:
        raise InstallError("A partial model is larger than its declared artifact. Move the partial aside and retry.")
    if have == size:
        return _hash(part, cancelled)
    _cancelled(cancelled)
    if "seed" in entry:
        source = seed_dir / entry["seed"]
        _safe_location(source)
        if not source.is_file() or source.stat().st_size != size:
            raise InstallError("The image is missing a required bundled model. Use the matching published image.")
        response = source.open("rb")
        response.seek(have)
        resumed = have > 0
    else:
        response = _open({**entry, "origins": tuple(origins)}, have, credentials)
        kind = response.headers.get("Content-Type", "").lower()
        if "text/" in kind or "json" in kind or response.headers.get("Content-Encoding", "identity") not in ("identity", ""):
            response.close()
            raise InstallError("The model origin returned a web page or encoded response instead of model bytes.")
        status = getattr(response, "status", 200)
        resumed = status == 206
        if resumed:
            match = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", response.headers.get("Content-Range", ""))
            if not match or int(match[1]) != have or int(match[3]) != size or not have <= int(match[2]) < size:
                response.close()
                raise InstallError("The model origin returned an invalid resume range. The partial download was kept.")
        elif status == 200:
            have = 0
        else:
            response.close()
            raise InstallError("The model origin did not return a downloadable file.")
        length = response.headers.get("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) > size - have):
            response.close()
            raise InstallError("The model download length does not match its declared artifact.")
    digest = hashlib.sha256()
    if resumed and have:
        with part.open("rb") as existing:
            while prefix := existing.read(CHUNK):
                _cancelled(cancelled)
                digest.update(prefix)
    _safe_location(part)
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | (os.O_APPEND if resumed else os.O_TRUNC)
    last_event = 0.0
    rate = _Rate()
    with response, os.fdopen(os.open(part, flags, 0o600), "ab" if resumed else "wb") as stream:
        try:
            while True:
                _cancelled(cancelled)
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                if have + len(chunk) > size:
                    raise InstallError("The model origin sent more bytes than declared. The partial download was kept.")
                stream.write(chunk)
                digest.update(chunk)
                have += len(chunk)
                if overall is not None:
                    overall.update(entry["path"], have)
                if time.monotonic() - last_event > 0.5 or have == size:
                    sampled = rate.sample(have)
                    extra = {}
                    if sampled and sampled > 0:
                        extra["bytes_per_second"] = sampled
                        extra["eta_seconds"] = max(0.0, (size - have) / sampled)
                    _emit(progress, phase="copying" if "seed" in entry else "downloading", path=entry["path"],
                          completed_bytes=have, total_bytes=size, file_index=file_index, file_count=file_count,
                          attempt=attempt, connections=1, **extra, **(overall.fields() if overall is not None else {}))
                    last_event = time.monotonic()
        finally:
            stream.flush()
            os.fsync(stream.fileno())
    if have != size:
        raise _TransferInterrupted("The model download ended early. Retry to resume the saved partial download.")
    return digest.hexdigest()

def _segment_count(size: int) -> int:
    """"""
    count = max(2, -(-size // TARGET_SEGMENT_BYTES))
    return max(1, min(MAX_SEGMENTS, count, size // MIN_SEGMENT_BYTES))

class _Range:
    """"""

    __slots__ = ("start", "end", "cursor")

    def __init__(self, start: int, end: int):
        self.start, self.end, self.cursor = start, end, start

    @property
    def remaining(self) -> int:
        return self.end - self.cursor + 1

class _RangeQueue:
    """"""

    def __init__(self, size: int, count: int, missing: list[tuple[int, int]] | None = None):
        self._lock = threading.Lock()
        self._pending: list[_Range] = []
        self._inflight: list[_Range] = []
        if missing is not None:
            # A resumed file: only the bytes its record lists as missing, each run split so every
            # connection has work from the start.
            share = max(MIN_SEGMENT_BYTES, -(-sum(e - s + 1 for s, e in missing) // max(1, count)))
            for start, end in missing:
                while start <= end:
                    stop = min(end, start + share - 1)
                    self._pending.append(_Range(start, stop))
                    start = stop + 1
            return
        base = size // count
        start = 0
        for index in range(count):
            end = size - 1 if index == count - 1 else start + base - 1
            self._pending.append(_Range(start, end))
            start = end + 1

    def missing(self) -> list[tuple[int, int]]:
        """Every byte range not yet written, in order. Bytes before a range's cursor were written."""
        with self._lock:
            spans = sorted((r.cursor, r.end) for r in [*self._pending, *self._inflight] if r.cursor <= r.end)
        merged: list[tuple[int, int]] = []
        for start, end in spans:
            if merged and start <= merged[-1][1] + 1:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        return merged

    def take(self) -> _Range | None:
        """"""
        with self._lock:
            if self._pending:
                claimed = self._pending.pop(0)
                self._inflight.append(claimed)
                return claimed
            victim = max(self._inflight, key=lambda r: r.remaining, default=None)
            if victim is None:
                return None

            boundary = victim.cursor + max(CHUNK, victim.remaining // 2)

            if boundary > victim.end or victim.end - boundary + 1 < MIN_STEAL_BYTES:
                return None
            stolen = _Range(boundary, victim.end)
            victim.end = boundary - 1
            self._inflight.append(stolen)
            return stolen

    def window(self, claimed: _Range) -> int:
        """"""
        with self._lock:
            return min(CHUNK, claimed.end - claimed.cursor + 1)

    def advance(self, claimed: _Range, written: int) -> None:
        with self._lock:
            claimed.cursor += written

    def retire(self, claimed: _Range) -> None:
        with self._lock:
            if claimed in self._inflight:
                self._inflight.remove(claimed)

    def release(self, claimed: _Range) -> None:
        """"""
        with self._lock:
            if claimed in self._inflight:
                self._inflight.remove(claimed)
            if claimed.cursor <= claimed.end:
                self._pending.insert(0, _Range(claimed.cursor, claimed.end))

class _SegmentProgress:
    """"""

    def __init__(self, entry: dict, progress, overall: _Overall | None, *,
                file_index: int, file_count: int, attempt: int):
        self._lock = threading.Lock()

        self._completed = 0
        self._active = 0
        self._last_event = 0.0
        self._rate = _Rate()
        self.entry, self.progress, self.overall = entry, progress, overall
        self.file_index, self.file_count, self.attempt = file_index, file_count, attempt

    def segment_started(self) -> None:
        with self._lock:
            self._active += 1

    def segment_finished(self) -> None:
        with self._lock:
            self._active -= 1

    def report(self, written: int) -> None:
        size = self.entry["bytes"]
        with self._lock:
            self._completed += written
            completed = self._completed
            if self.overall is not None:
                self.overall.update(self.entry["path"], completed)
            now = time.monotonic()
            if now - self._last_event <= 0.5 and completed != size:
                return
            self._last_event = now
            active = self._active
            rate = self._rate.sample(completed)
        extra = {}
        if rate and rate > 0:
            extra["bytes_per_second"] = rate
            extra["eta_seconds"] = max(0.0, (size - completed) / rate)
        _emit(self.progress, phase="downloading", path=self.entry["path"], completed_bytes=completed,
              total_bytes=size, file_index=self.file_index, file_count=self.file_count, attempt=self.attempt,
              connections=active, **extra, **(self.overall.fields() if self.overall is not None else {}))

def _fetch_range(source: dict, entry, fd, claimed: _Range, queue: _RangeQueue,
                 credentials, cancelled, tracker: _SegmentProgress, *, watch_rate: bool = True) -> None:
    """"""
    start, end = claimed.cursor, claimed.end
    tracker.segment_started()
    try:
        _cancelled(cancelled)
        response = _open_range(source, start, end, credentials)
        opened_at = time.monotonic()
        try:
            kind = response.headers.get("Content-Type", "").lower()
            if "text/" in kind or "json" in kind or response.headers.get("Content-Encoding", "identity") not in ("identity", ""):
                raise InstallError("The model origin returned a web page or encoded response instead of model bytes.")
            status = getattr(response, "status", 200)
            if status != 206:
                raise InstallError("The model origin did not honor the requested segment range. The partial download was kept.")
            size = entry["bytes"]
            match = re.fullmatch(r"bytes ([0-9]+)-([0-9]+)/([0-9]+)", response.headers.get("Content-Range", ""))
            if not match or int(match[1]) != start or int(match[2]) != end or int(match[3]) != size:
                raise InstallError("The model origin returned an invalid segment range. The partial download was kept.")
            length = response.headers.get("Content-Length")
            if length is not None and (not length.isdecimal() or int(length) != end - start + 1):
                raise InstallError("The model segment length does not match its declared range.")
            have = start

            while True:
                _cancelled(cancelled)
                window = queue.window(claimed)
                if window <= 0:
                    break
                chunk = response.read(window)
                if not chunk:
                    raise _TransferInterrupted("The model download ended early. Retry to resume the saved partial download.")
                if have + len(chunk) - 1 > end:
                    raise InstallError("The model origin sent more bytes than declared. The partial download was kept.")

                offset, remaining = have, chunk
                while remaining:
                    written = os.pwrite(fd, remaining, offset)
                    offset += written
                    remaining = remaining[written:]
                have += len(chunk)
                queue.advance(claimed, len(chunk))
                tracker.report(len(chunk))

                elapsed = time.monotonic() - opened_at
                if watch_rate and elapsed > STREAM_GRACE_SECONDS and (have - start) / elapsed < MIN_STREAM_BYTES_PER_SECOND:
                    raise _StreamTooSlow(
                        f"A model source sustained under {MIN_STREAM_BYTES_PER_SECOND // (1024 * 1024)} MB/s; "
                        "the remaining bytes were handed to another connection.")
        finally:
            response.close()
    finally:
        tracker.segment_finished()

def _transfer_segmented(entry, part, credentials, progress, cancelled, *,
                        file_index: int = 1, file_count: int = 1, attempt: int = 1,
                        overall: _Overall | None = None, origins: list | tuple = ()) -> None:
    """"""
    size = entry["bytes"]
    _cancelled(cancelled)
    _safe_location(part)
    missing = _read_missing(part, size)
    resumed = missing is not None
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | (0 if resumed else os.O_TRUNC), 0o600)
    count = _segment_count(size)
    queue = _RangeQueue(size, count, missing)

    def checkpoint() -> None:
        # Only bytes already on disk leave the record, so a crash between the two keeps the record honest.
        os.fsync(fd)
        _write_missing(part, size, queue.missing())

    try:
        checkpoint()
        tracker_done = size - sum(e - s + 1 for s, e in missing) if missing is not None else 0
        sources = _sources(entry, origins, credentials)
        tracker = _SegmentProgress(entry, progress, overall, file_index=file_index, file_count=file_count, attempt=attempt)
        if tracker_done:
            tracker.report(tracker_done)
        errors: list[BaseException] = []
        lock = threading.Lock()

        attempts = [0]
        refused: set[int] = set()

        def run(worker: int) -> None:

            choice = worker
            stalls = 0
            while True:
                with lock:
                    live = [i for i in range(len(sources)) if i not in refused]
                if not live:
                    return
                claimed = queue.take()
                if claimed is None:
                    return
                index = live[choice % len(live)]
                try:

                    _fetch_range(sources[index], entry, fd, claimed,
                                 queue, credentials, cancelled, tracker,
                                 watch_rate=stalls < len(live))
                    queue.retire(claimed)
                except InstallCancelled as exc:
                    queue.release(claimed)  # its unwritten tail stays in the record
                    with lock:
                        errors.append(exc)
                    return
                except _StreamTooSlow:

                    queue.release(claimed)
                    choice += 1
                    stalls += 1
                except urllib.error.HTTPError as exc:
                    queue.release(claimed)
                    choice += 1
                    if exc.code in _REFUSALS:
                        # A refusal is that source's verdict, not a dropped connection: stop asking it, and
                        # fail only once every source has refused.
                        with lock:
                            refused.add(index)
                            if len(refused) == len(sources):
                                errors.append(exc)
                        continue
                    with lock:
                        attempts[0] += 1
                        exhausted = attempts[0] > MAX_RANGE_FAILURES
                        if exhausted:
                            errors.append(exc)
                    if exhausted:
                        return
                except BaseException as exc:  # noqa: BLE001 - a dropped connection, not a verdict

                    queue.release(claimed)
                    choice += 1
                    with lock:
                        attempts[0] += 1
                        exhausted = attempts[0] > MAX_RANGE_FAILURES
                        if exhausted:
                            errors.append(exc)
                    if exhausted:
                        return

        workers = [threading.Thread(target=run, args=(i,), name=f"castden-segment-{i}", daemon=True)
                   for i in range(count)]
        for worker in workers:
            worker.start()
        while any(worker.is_alive() for worker in workers):
            for worker in workers:
                worker.join(CHECKPOINT_SECONDS / len(workers))
            checkpoint()
        checkpoint()
        if errors:
            cancellations = [exc for exc in errors if isinstance(exc, InstallCancelled)]
            raise cancellations[0] if cancellations else errors[0]
        if queue.missing() or os.fstat(fd).st_size != size:
            raise _TransferInterrupted("The model download ended early. Retry to resume the saved partial download.")
    finally:
        try:
            checkpoint()
        except OSError:
            pass
        os.close(fd)

def _stale_sibling_pattern(name: str) -> re.Pattern:
    """"""
    return re.compile(re.escape(name) + r"(?:\.part-[0-9a-f]{16})?\.(?:rejected|replaced)-[0-9]+$")

def _cleanup_stale_siblings(target: Path, root: Path) -> int:
    """"""
    pattern = _stale_sibling_pattern(target.name)
    freed = 0
    try:
        with os.scandir(target.parent) as entries:
            candidates = [entry for entry in entries if pattern.fullmatch(entry.name)]
    except OSError:
        return 0
    for entry in candidates:
        try:
            info = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(info.st_mode):
                continue
            resolved = Path(entry.path).resolve()
            if not resolved.is_relative_to(root):
                continue
            os.unlink(entry.path)
            freed += info.st_size
        except OSError:
            continue
    return freed

def _install_one(entry, target, part, index, file_count, secrets, seeds, progress, cancelled, overall: _Overall,
                 origins: list | tuple = ()) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    _safe_location(target.parent, directory=True)
    _emit(progress, phase="installing", path=entry["path"], file_index=index, file_count=file_count,
          total_bytes=entry["bytes"], **overall.fields())
    segmented = "seed" not in entry and entry["bytes"] > SEGMENT_THRESHOLD_BYTES
    digest = None
    attempt = 0
    for attempt in range(3):
        try:
            if segmented:
                _transfer_segmented(entry, part, secrets, progress, cancelled, file_index=index,
                                    file_count=file_count, attempt=attempt + 1, overall=overall, origins=origins)
                digest = None
            else:
                digest = _transfer(entry, part, secrets, progress, cancelled, seed_dir=seeds, file_index=index,
                                   file_count=file_count, attempt=attempt + 1, overall=overall, origins=origins)
            break
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, _TransferInterrupted) as exc:
            status = getattr(exc, "code", 0)
            if status in (401, 403):
                raise InstallError("The model origin refused download access. Check the download credential and model access, then retry.") from None
            if status and status not in (408, 429, 500, 502, 503, 504):
                raise InstallError(f"The model origin refused the file (HTTP {status}). Check its published availability.") from None
            if attempt == 2:
                raise InstallError("The model origin could not complete the transfer. Retry to resume the saved partial download.") from None
            until = time.monotonic() + (attempt + 1)
            while time.monotonic() < until:
                _cancelled(cancelled)
                time.sleep(0.1)
    _cancelled(cancelled)
    overall.update(entry["path"], entry["bytes"])
    _emit(progress, phase="verifying", path=entry["path"], completed_bytes=entry["bytes"], total_bytes=entry["bytes"],
          attempt=attempt + 1, **overall.fields())
    final_digest = digest if digest is not None else _hash(part, cancelled)
    if part.stat().st_size != entry["bytes"] or final_digest != entry["sha256"]:
        
        rejected = part.with_name(part.name + f".rejected-{time.time_ns()}")
        os.replace(part, rejected)
        _forget_ranges(part)
        raise InstallError("The downloaded model failed SHA-256 verification. Its bytes were set aside; retry to download a fresh copy.")
    _safe_location(target)
    if target.exists():
        os.replace(target, target.with_name(target.name + f".replaced-{time.time_ns()}"))
    os.replace(part, target)
    _forget_ranges(part)
    _sync_directory(target.parent)
    _emit(progress, phase="verified", path=entry["path"], completed_bytes=entry["bytes"], total_bytes=entry["bytes"],
          **overall.fields())
    return {k: entry[k] for k in ("path", "bytes", "sha256")}

def run_manifest(manifest, progress, cancelled, *, models_dir=None, credentials=None,
                 seed_dir=None, quota_bytes=None, volume_root=None, accepted_origins=()) -> dict:
    """"""
    document = validate_manifest(manifest)
    unconfirmed = declared_origin_hosts(document) - set(accepted_origins)
    if unconfirmed:
        raise InstallError("This module downloads from " + ", ".join(sorted(unconfirmed))
                           + ", a host its own pack declares. Confirm that host before installing the module.")
    origins = document.get("origins", [])
    identity = manifest_digest(document)
    root = Path(models_dir or os.environ.get("CASTDEN_MODELS_DIR", "/workspace/ComfyUI/models")).absolute()
    seeds = Path(seed_dir or "/opt/castden/seeds").absolute()
    secrets = dict(credentials or {})
    overall = _Overall(sum(entry["bytes"] for entry in document["files"]))
    _cancelled(cancelled)
    try:
        with _locked(root):
            todo, accepted, verified_targets = [], [], []
            for entry in document["files"]:
                _cancelled(cancelled)
                target = root / entry["path"]
                part = target.with_name(target.name + ".part-" + entry["sha256"][:16])
                _safe_location(target)
                _safe_location(part)
                _emit(progress, phase="checking", path=entry["path"], completed_bytes=0, total_bytes=entry["bytes"],
                      **overall.fields())
                if target.exists() and target.stat().st_size == entry["bytes"] and _hash(target, cancelled) == entry["sha256"]:
                    accepted.append({k: entry[k] for k in ("path", "bytes", "sha256")})
                    verified_targets.append(target)
                    overall.update(entry["path"], entry["bytes"])
                    _emit(progress, phase="verified", path=entry["path"], completed_bytes=entry["bytes"],
                          total_bytes=entry["bytes"], **overall.fields())
                    continue
                if entry["auth"] != "none" and not secrets.get(entry["auth"]):
                    raise InstallError(f"Connect {entry['auth']} model download access before installing the requested module.")
                if any(not isinstance(v, str) or "\n" in v or "\r" in v for v in secrets.values()):
                    raise InstallError("A model download credential is invalid.")
                if "seed" in entry:
                    source = seeds / entry["seed"]
                    _safe_location(source)
                    if not source.is_file() or source.stat().st_size != entry["bytes"]:
                        raise InstallError("The image does not contain the required bundled model. Use the matching published image.")
                have = _partial_bytes(part, entry["bytes"])
                todo.append((entry, target, part, have))
            needed = sum(max(0, e["bytes"] - have) for e, _, _, have in todo)
            if todo:
                _space(root, needed, cancelled, quota_bytes, Path(volume_root).absolute() if volume_root else None)
            results: dict[int, dict] = {}
            failures: list[BaseException] = []
            results_lock = threading.Lock()

            def worker(position, work_entry, work_target, work_part):
                try:
                    row = _install_one(work_entry, work_target, work_part, position, len(todo),
                                       secrets, seeds, progress, cancelled, overall, origins=origins)
                    with results_lock:
                        results[position] = row
                except BaseException as exc:  # noqa: BLE001 - collected and re-raised below
                    with results_lock:
                        failures.append(exc)

            concurrency = min(MAX_CONCURRENT_FILES, len(todo))
            if concurrency:
                with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="castden-model-install") as pool:
                    for position, (entry, target, part, _have) in enumerate(todo, 1):
                        pool.submit(worker, position, entry, target, part)
            if failures:

                cancellations = [exc for exc in failures if isinstance(exc, InstallCancelled)]
                raise cancellations[0] if cancellations else failures[0]
            for position in sorted(results):
                accepted.append(results[position])
                verified_targets.append(todo[position - 1][1])
            _cancelled(cancelled)
            receipt = {"schema": 1, "module": document["module"], "version": document["version"],
                       "manifest_sha256": identity, "files": sorted(accepted, key=lambda row: row["path"]),
                       "total_bytes": sum(row["bytes"] for row in accepted), "completed_at": int(time.time())}
            receipts = root / ".castden-receipts"
            _safe_location(receipts, directory=True)
            receipts.mkdir(exist_ok=True)
            _atomic_json(receipts / f"{identity}.json", receipt)

            freed = sum(_cleanup_stale_siblings(target, root) for target in verified_targets)
            _emit(progress, phase="complete", manifest_sha256=identity, completed_bytes=receipt["total_bytes"],
                  total_bytes=receipt["total_bytes"], cleanup_bytes_freed=freed, **overall.fields())
            return receipt
    except InstallError:
        raise
    except OSError:
        raise InstallError("Model storage could not complete the installation. Check available capacity and storage access, then resume.") from None
