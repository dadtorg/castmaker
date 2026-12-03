""""""
from __future__ import annotations

from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse

HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

def validate(request: Request) -> JSONResponse | None:
    """"""
    try:
        target = urlsplit(str(request.url))
        trusted = target.hostname in HOSTS
        origin = request.headers.get("origin")
        if origin:
            source = urlsplit(origin)
            trusted = trusted and (
                source.scheme in ("http", "https")
                and source.scheme == target.scheme
                and source.hostname == target.hostname
                and (source.port or (443 if source.scheme == "https" else 80))
                == (target.port or (443 if target.scheme == "https" else 80))
                and not source.username and not source.password
            )
        if request.headers.get("sec-fetch-site") == "cross-site":
            trusted = False
    except ValueError:
        trusted = False
    if trusted:
        return None
    return JSONResponse(status_code=403, content={"error": {
        "code": "forbidden", "message": "Open Castmaker using its local setup address.",
        "detail": {},
    }})
