""""""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from installer.runtime import replace_file

TIERS = {
    "tiny": (160, "JPEG", 84),
    "preview": (1440, "JPEG", 84),
    "wall": (400, "JPEG", 88),
    "tile": (600, "JPEG", 90),
    "grid": (1400, "JPEG", 90),
    "plate": (None, "WEBP", 90),
}

IMMUTABLE_RENDER = re.compile(r"^[A-Za-z]+_[A-Za-z0-9_]+_r\d+_\d+\.(?:png|jpe?g|webp)$", re.I)
IMMUTABLE_DIGEST_RENDER = re.compile(r"^[A-Za-z0-9_-]+__[0-9a-f]{16}\.(?:png|jpe?g|webp)$", re.I)
IMMUTABLE = "public, max-age=31536000, immutable"
REVALIDATE = "public, max-age=0, must-revalidate"

def matches_etag(header: str | None, etag: str) -> bool:
    return bool(header) and any(
        part.strip().removeprefix("W/").removeprefix("w/") in ("*", etag)
        for part in header.split(","))

def cache_headers(source: Path, root: Path, tier: str | None) -> dict[str, str]:
    info = source.stat()
    prefix = f"{tier}-" if tier is not None else ""
    immutable = bool(IMMUTABLE_DIGEST_RENDER.match(source.name)) or (
        source.parent == root and bool(IMMUTABLE_RENDER.match(source.name)))
    return {"ETag": f'"{prefix}{info.st_mtime_ns:x}-{info.st_size:x}"',
            "Cache-Control": IMMUTABLE if immutable else REVALIDATE,
            "X-Content-Type-Options": "nosniff"}

def preview(source: Path, cache: Path, tier: str) -> Path:
    if tier not in TIERS:
        raise ValueError("Unknown image preview size")
    if cache.is_symlink():
        raise ValueError("Image preview storage needs repair")
    info = source.stat()
    edge, encoding, quality = TIERS[tier]
    identity = f"{source}\0{info.st_size}\0{info.st_mtime_ns}\0{tier}\0{edge}-{encoding}-{quality}\0v2"
    suffix = ".webp" if encoding == "WEBP" else ".jpg"
    target = cache / (hashlib.sha256(identity.encode()).hexdigest() + suffix)
    if target.is_file() and not target.is_symlink():
        return target
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary: str | None = None
    try:
        with Image.open(source) as original:
            if original.width * original.height > 40_000_000:
                raise ValueError("Image is too large for a preview")
            reduced = ImageOps.exif_transpose(original)
            if edge is not None:
                reduced.thumbnail((edge, edge), Image.Resampling.LANCZOS)
            reduced = reduced.convert("RGB")
            reduced.info.clear()
            fd, temporary = tempfile.mkstemp(prefix=".preview-", dir=cache)
            with os.fdopen(fd, "wb") as stream:
                if encoding == "WEBP":
                    reduced.save(stream, format=encoding, quality=quality, method=4)
                else:
                    reduced.save(stream, format=encoding, quality=quality, optimize=True, progressive=True)
        current = source.stat()
        if (current.st_size, current.st_mtime_ns) != (info.st_size, info.st_mtime_ns):
            raise ValueError("The image changed while its preview was being prepared. Please retry.")
        replace_file(temporary, target)
        temporary = None
        return target
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        raise ValueError("This image could not be previewed. The original file is kept.") from None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)

def _worker_count() -> int:
    try:
        return max(1, min(8, int(os.environ.get("CASTDEN_THUMB_WORKERS", "3"))))
    except ValueError:
        return 3

def _capacity() -> int:
    try:
        return max(1, min(512, int(os.environ.get("CASTDEN_THUMB_CAPACITY", "64"))))
    except ValueError:
        return 64

_THUMB_TIMEOUT_S = 30
_pool_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None
_pending: dict[tuple[str, str, str], Future] = {}
_pending_lock = threading.Lock()

def _executor() -> ThreadPoolExecutor:
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=_worker_count(), thread_name_prefix="studio-thumb")
        return _pool

def bounded_preview(source: Path, cache: Path, tier: str) -> Path:
    """"""
    key = (str(source), str(cache), tier)
    fresh = False
    with _pending_lock:
        future = _pending.get(key)
        if future is None:
            if len(_pending) >= _capacity():
                raise ValueError("The preview service is busy. Please retry shortly.")
            future = _executor().submit(preview, source, cache, tier)
            _pending[key] = future
            fresh = True
    if fresh:

        def _done(done: Future, key=key) -> None:
            with _pending_lock:
                if _pending.get(key) is done:
                    del _pending[key]
        future.add_done_callback(_done)
    try:
        return future.result(timeout=_THUMB_TIMEOUT_S)
    except TimeoutError:
        raise ValueError("This preview is taking too long to prepare. Please retry shortly.") from None
