""""""
from __future__ import annotations

import hashlib
import json
import mimetypes
from pathlib import Path

from fastapi import APIRouter, Request
from starlette.responses import RedirectResponse, Response

DOCS_ROOT = Path(__file__).resolve().parent / "static" / "docs"
router = APIRouter()

def _safe_name(name: str) -> bool:
    return bool(name) and "\\" not in name and all(
        part and not part.startswith(".") for part in name.split("/")
    )

def _file(root: Path, name: str) -> Path:
    """"""
    if not _safe_name(name) or root.is_symlink():
        raise ValueError("Invalid documentation path")
    target = root
    for part in name.split("/"):
        target = target / part
        if target.is_symlink():
            raise ValueError("Documentation symlinks are not served")
    if not target.resolve().is_relative_to(root.resolve()):
        raise ValueError("Documentation path escaped its root")
    return target

def _response(request: Request, data: bytes, *, status: int = 200,
              media_type: str = "text/html", headers: dict[str, str] | None = None) -> Response:
    return Response(
        b"" if request.method == "HEAD" else data,
        status_code=status, media_type=media_type,
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff",
                 "Content-Length": str(len(data)), **(headers or {})},
    )

def _missing(request: Request) -> Response:
    return _response(request, b"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Documentation unavailable - Castmaker</title>
<main><h1>This documentation page is unavailable</h1>
<p>Return to the <a href="/docs/">documentation home</a> or
<a href="/">Castmaker</a>. If documentation has not been built for this checkout,
run <code>npm run docs:build</code> from the Castmaker project folder, then reload.</p></main></html>""", status=404)

@router.api_route("/docs", methods=["GET", "HEAD"], include_in_schema=False)
def documentation_slash() -> RedirectResponse:
    return RedirectResponse("/docs/", status_code=308)

@router.api_route("/docs/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
def documentation(request: Request, path: str) -> Response:

    try:
        root = DOCS_ROOT
        manifest = json.loads(_file(root, "manifest.json").read_bytes())
        if (not isinstance(manifest, dict) or manifest.get("schema") != 1
                or manifest.get("base") != "/docs/"
                or not isinstance(manifest.get("files"), dict)):
            raise ValueError("Invalid documentation manifest")
        files = manifest["files"]
        name = path + "index.html" if not path or path.endswith("/") else path
        if name not in files and _safe_name(path) and path + "/index.html" in files:

            return RedirectResponse(request.url.path + "/", status_code=308)
        entry = files.get(name)
        if not isinstance(entry, dict):
            raise ValueError("Undeclared documentation file")
        data = _file(root, name).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if entry.get("sha256") != digest or entry.get("bytes") != len(data):
            raise ValueError("Documentation build integrity mismatch")
    except (OSError, ValueError, TypeError, RecursionError):
        return _missing(request)

    etag = f'"{digest}"'
    matches = [value.strip().removeprefix("W/")
               for value in request.headers.get("if-none-match", "").split(",")]
    if etag in matches or "*" in matches:
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "no-cache"})
    media_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    return _response(request, data, media_type=media_type, headers={"ETag": etag})
