""""""
from __future__ import annotations

import socket
from typing import Literal

PREFIX = "castden"

Role = Literal["stock", "render"]

ROLES: tuple[str, ...] = ("stock", "render")

VOLUME = PREFIX

def hostslug(host: str = "") -> str:
    """"""
    raw = (host or socket.gethostname() or "").strip().lower()
    kept = "".join(one if one.isalnum() else "-" for one in raw)
    kept = "-".join(part for part in kept.split("-") if part)
    return kept[:30]

def pod_name(role: str, host: str = "") -> str:
    """"""
    if role not in ROLES:
        raise ValueError(
            f"{role!r} is not a role this product rents. It rents: "
            f"{', '.join(ROLES)}. A name outside that set would create a "
            f"machine nothing knows how to find again or end.")
    slug = hostslug(host)
    return f"{PREFIX}-{role}-{slug}" if slug else f"{PREFIX}-{role}"

def ours(name: str) -> bool:
    """"""
    said = (name or "").strip()
    if not said:

        return False
    return said == PREFIX or said.startswith(f"{PREFIX}-")

def mine(name: str, host: str = "") -> bool:
    """"""
    if not ours(name):
        return False
    slug = hostslug(host)
    return any(name == pod_name(role, host) for role in ROLES) or (

        name == f"{PREFIX}-{slug}" if slug else False)

def role_of(name: str, host: str = "") -> str:
    """"""
    for role in ROLES:
        if name == pod_name(role, host):
            return role
    return ""

def address_of(pod_id: str) -> str:
    """"""
    said = (pod_id or "").strip()
    if not said:
        return ""
    return f"https://{said}-8188.proxy.runpod.net"
