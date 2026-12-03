""""""
from __future__ import annotations

from typing import Any

REPOSITORY = "castden/comfyui"
TAG = "2026.09.27.2-renderer"
NAME = f"{REPOSITORY}:{TAG}"

DIGEST = "sha256:ae4113392b95e9064a9193b3da4916abbef52c95b59c9f3066f9b71a2b1201ea"

TEMPLATE_ID = "f5i9ubwj1e"

CONTAINER_DISK_GB = 50

PORTS: tuple[str, ...] = ("8188/http", "19124/http")

LEASE_TTL_SECONDS = 1800

def pinned() -> str:
    """"""
    return f"{REPOSITORY}@{DIGEST}" if DIGEST else NAME

def matches(running: str) -> bool:
    """"""
    said = (running or "").strip()
    if not said:
        return False
    if DIGEST:
        return said in (f"{REPOSITORY}@{DIGEST}", DIGEST)

    return said in (NAME, f"{REPOSITORY}:latest")

def create_body(*, name: str, gpu_type: str, volume_id: str, datacenter: str,
                renderer_password: str,
                lease_seconds: int = LEASE_TTL_SECONDS,
                agent_token: str = "") -> dict[str, Any]:
    """"""
    if not volume_id:
        raise ValueError(
            "a machine is rented onto a disk; renting one with no disk "
            "produces a pod that looks healthy and loses everything done on it")
    if not renderer_password:
        raise ValueError(
            "the renderer refuses to open its port without a password, and an "
            "unconfigured login is not a locked renderer, it is an open one")
    return {
        "name": name,
        "imageName": pinned(),
        "templateId": TEMPLATE_ID,
        "gpuTypeIds": [gpu_type],
        "gpuCount": 1,
        "cloudType": "SECURE",
        "containerDiskInGb": CONTAINER_DISK_GB,
        "networkVolumeId": volume_id,
        "dataCenterIds": [datacenter],
        "ports": list(PORTS),

        "env": {
            "PYTHONPATH": "/workspace/pydeps",
            "COMFYUI_LOGIN_PASSWORD": renderer_password,
            "CASTDEN_LEASE_TTL_SECONDS": str(int(lease_seconds)),

            "CASTDEN_AGENT_TOKEN": agent_token or renderer_password,
        },
    }

def read_back(pod: dict[str, Any]) -> tuple[bool, str]:
    """"""
    running = str(pod.get("imageName") or "")
    if not running:
        return False, "the machine did not say which image it runs"
    if not matches(running):
        return False, f"running {running}, not {pinned()}"
    template = str(pod.get("templateId") or "")
    if not template:
        return True, (f"running {running}, but with no template recorded -- "
                      f"its spend is not attributed")
    return True, f"running {running}"
