""""""
from __future__ import annotations

import http.client
import json
import time
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "castden-installer/1"

class ProbeError(RuntimeError):
    """"""

def redact(url: str) -> str:
    """"""
    scheme, separator, rest = url.partition("://")
    if not separator or "@" not in rest:
        return url
    userinfo, _, host = rest.partition("@")

    return f"{scheme}://{'*' * min(len(userinfo), 8)}@{host}"

def get_json(url: str, *, timeout: float = 10.0, token: str = "") -> tuple[Any, float]:
    """"""
    if not url.startswith(("http://", "https://")):
        raise ProbeError(
            f"{redact(url)!r} is not an http or https address. A host name on "
            f"its own is not enough -- the scheme decides the port and whether "
            f"the connection is encrypted."
        )

    try:
        request = urllib.request.Request(url)
    except ValueError as exc:
        raise ProbeError(
            f"{redact(url)!r} is not an address this can parse: {exc}. Check "
            f"it for a missing bracket or a stray character -- an IPv6 host "
            f"needs the form http://[::1]:8188."
        ) from exc
    request.add_header("User-Agent", USER_AGENT)
    if token:
        request.add_header("Authorization", f"Bearer {token}")

    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        raise ProbeError(f"{redact(url)} answered HTTP {exc.code} {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise ProbeError(f"{redact(url)} is unreachable: {exc.reason}") from exc

    except (TimeoutError, OSError, http.client.HTTPException, ValueError) as exc:
        raise ProbeError(f"{redact(url)} is unreachable: {exc}") from exc
    elapsed = time.monotonic() - started

    try:
        return json.loads(body), elapsed
    except json.JSONDecodeError as exc:
        raise ProbeError(
            f"{redact(url)} answered, but not with JSON. Something is listening on "
            f"that address and it is not the service this expects."
        ) from exc

def status_code(error: ProbeError) -> int:
    """"""
    cause = error.__cause__
    if isinstance(cause, urllib.error.HTTPError):
        return cause.code
    return 0
