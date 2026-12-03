""""""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from farm.state import image

AGENT_PORT = 19124

RENEW_PATH = "/agent/lease"
STATUS_PATH = "/agent/status"

MAX_TTL_SECONDS = image.LEASE_TTL_SECONDS

TIMEOUT = 15.0

_released = threading.Event()

@dataclass
class Held:
    """"""

    answered: bool
    remaining: float = 0.0

    credential_accepted: bool = False

    terminate_proven: bool | None = None
    restarts: int = 0
    degraded: tuple[str, ...] = ()
    said: str = ""

    @property
    def armed(self) -> bool:
        return self.answered and self.remaining > 0

def agent_url(address: str) -> str:
    """"""
    return (address or "").replace("-8188.", f"-{AGENT_PORT}.")

def read(address: str, token: str) -> Held:
    """"""
    if not address:
        return Held(answered=False, said="there is no machine to ask")
    try:
        request = urllib.request.Request(f"{agent_url(address)}{STATUS_PATH}")
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("User-Agent", "castden/state")
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            held = json.loads(answer.read())
    except urllib.error.HTTPError as exc:
        return Held(answered=False,
                    said=f"the machine's agent refused (HTTP {exc.code})")
    except Exception as exc:  # noqa: BLE001
        return Held(answered=False, said=f"the machine's agent did not answer: {exc}")
    return _shape(held)

def _shape(held: dict[str, Any]) -> Held:
    held = held if isinstance(held, dict) else {}
    lease = held.get("lease") or {}
    comfy = held.get("comfyui") or {}
    prewarm = held.get("prewarm") or {}
    return Held(
        answered=True,
        remaining=float(lease.get("remaining_seconds") or 0.0),
        credential_accepted=bool(lease.get("credential_accepted")),

        terminate_proven=lease.get("terminate_proven"),
        restarts=int(comfy.get("restarts") or 0),
        degraded=tuple(prewarm.get("degraded") or ()),
        said="",
    )

def renew(address: str, token: str, *, seconds: int = MAX_TTL_SECONDS) -> Held:
    """"""
    if _released.is_set():
        return Held(answered=False,
                    said="this process has released its machines")
    if not address:
        return Held(answered=False, said="there is no machine to renew")

    wanted = max(60, min(int(seconds), MAX_TTL_SECONDS))

    body = json.dumps({"ttl": wanted}).encode()
    try:
        request = urllib.request.Request(
            f"{agent_url(address)}{RENEW_PATH}", data=body,
            method="POST")
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("Content-Type", "application/json")
        request.add_header("User-Agent", "castden/state")
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            return _shape(json.loads(answer.read()))
    except Exception as exc:  # noqa: BLE001

        return Held(answered=False, said=f"not renewed: {exc}")

def stop_renewing() -> None:
    """"""
    _released.set()

def resume_renewing() -> None:
    """"""
    _released.clear()

def released() -> bool:
    return _released.is_set()
