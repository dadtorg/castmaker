""""""
from __future__ import annotations

import json
import time
from typing import Any

import httpx

from installer.managed.agent import Agent
from installer.managed.orchestrator import Installer, InstallationError, ensure_guards
from installer.managed.provider import RunPod, ProviderError
from installer.managed.store import ManagedStore, TERMINAL_RUNS
from installer.runtime import data_directory
from .preflight import STORAGE_PER_GB_MONTH

MAX_LEASE_RESPONSE_BYTES = 4_000_000

class LeaseError(ValueError):
    """"""

LIVE_FOR_SECONDS = 120.0

_lease_accepted_at: float | None = None

def machine_answers(settings: dict[str, str], *, transport: httpx.BaseTransport | None = None,
                    fresh: bool = False) -> bool:
    """"""
    if not fresh and _lease_accepted_at is not None and time.monotonic() - _lease_accepted_at < LIVE_FOR_SECONDS:
        return True
    try:
        saved = ManagedStore(data_directory(settings)).read_settings()
    except Exception:  # noqa: BLE001 -- no readable record is no recorded machine
        return False
    agent_url = str(saved.get("agent_url") or "").strip()
    token = str(saved.get("agent_token") or "").strip()
    if not agent_url or not token:
        return False
    try:
        with httpx.Client(timeout=4, follow_redirects=False, trust_env=False, transport=transport) as client:
            response = client.get(agent_url + "/v1/status",
                                  headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
            return response.status_code == 200
    except httpx.HTTPError:
        return False

def _foreign_pods(store: ManagedStore, provider: RunPod) -> list[dict[str, Any]]:
    """"""
    owned = store.resource_ids()
    found = []
    for pod in provider.pods():
        name = str(pod.get("name") or "")
        if not (name == "castden" or name.startswith("castden-")) or pod.get("id") in owned:
            continue
        hourly = pod.get("costPerHr")
        found.append({"id": pod.get("id"), "name": pod.get("name"),
                      "hourly": hourly if isinstance(hourly, (int, float)) and not isinstance(hourly, bool) else None})
    return found

def _theme_compute(store: ManagedStore, provider: RunPod) -> list[dict[str, Any]]:
    """"""
    found = []
    for run in store.active_runs():
        if not run["kind"].startswith("module:"):
            continue
        for intent in store.intents(run["id"]):
            if intent["kind"] != "pod" or not intent["resource_id"]:
                continue
            try:
                observed = provider.pod(intent["resource_id"])
            except ProviderError as error:
                if error.status == 404:
                    continue
                raise
            if observed.get("status") in {"EXITED", "STOPPED", "TERMINATED"}:
                continue
            hourly = intent["target"].get("compute", {}).get("hourly")
            found.append({"theme": run["kind"].split(":", 1)[1], "run_id": run["id"], "pod_id": observed.get("id"),
                          "status": observed.get("status", "UNKNOWN"),
                          "hourly": hourly if isinstance(hourly, (int, float)) and not isinstance(hourly, bool) else None})
    return found

def state(settings: dict[str, str]) -> dict | None:
    try:
        store = ManagedStore(data_directory(settings))
    except InstallationError as error:
        return {"asked": False, "pod_id": "", "status": "", "gpu": "", "hourly": 0.0, "address": "",
                "anomaly": str(error), "watching": False, "stopping": False, "released": False,
                "released_said": "", "released_pod_id": "", "keep_alive": False, "idle_release_at": None,
                "deadline_at": None, "volume": None, "foreign": [], "theme_compute": []}
    run = store.latest_run()
    if not run:
        return None

    ensure_guards(store)
    result = {"asked": False, "pod_id": "", "status": "", "gpu": "",
              "hourly": 0.0, "address": "", "anomaly": "", "watching": False,
              "stopping": bool(store.cancellation_requested(run["id"])) and run["stage"] != "stopped",
              "released": False, "released_said": "", "released_pod_id": "",
              "keep_alive": False, "idle_release_at": None, "deadline_at": None,
              "volume": None, "foreign": [], "theme_compute": []}
    try:
        provider = RunPod(settings.get("RUNPOD_API_KEY", ""))
        saved = store.read_settings()
        if provider.account()["id"] != saved.get("account_id"):
            raise ValueError("Account mismatch")
        installer = Installer(store, provider)

        volume_id = saved.get("volume_id")
        if volume_id:
            try:
                volume = provider.volume(volume_id)
            except ProviderError as error:
                if error.status != 404:
                    raise
                volume = None
            if volume is not None:
                size = volume.get("size")
                monthly = (round(size * STORAGE_PER_GB_MONTH, 2)
                          if isinstance(size, (int, float)) and not isinstance(size, bool) else None)
                result["volume"] = {"id": volume_id, "size_gb": size,
                                    "data_center": volume.get("dataCenter"), "monthly_usd": monthly}
        result["foreign"] = _foreign_pods(store, provider)
        result["theme_compute"] = _theme_compute(store, provider)
        active = []
        renderer_intent = None
        for intent in store.intents(run["id"]):
            if intent["kind"] != "pod":
                continue
            if intent["target"].get("role") == "renderer" and intent["resource_id"]:

                renderer_intent = intent
            if not intent["resource_id"]:
                if intent["status"] in {"submitted", "ambiguous"}:
                    raise ValueError("Resource creation requires reconciliation")
                continue
            try:
                observed = provider.pod(intent["resource_id"])
            except ProviderError as error:
                if error.status == 404:
                    if intent is renderer_intent:
                        result.update(released=True, released_pod_id=intent["resource_id"])
                    continue
                raise
            installer._verify_resource(intent, observed)
            if observed.get("status") in {"EXITED", "STOPPED", "TERMINATED"}:
                if intent is renderer_intent:
                    result.update(released=True, released_pod_id=intent["resource_id"])
                continue
            active.append((intent, observed))
        if result["released"] and (_machine_on_its_way() or any(pair[0]["target"].get("role") == "renderer" for pair in active)):
            result.update(released=False, released_pod_id="")
        result["asked"] = True
        deadline = saved.get("deadline_at")
        if isinstance(deadline, (int, float)) and not isinstance(deadline, bool):
            result["deadline_at"] = deadline
        if result["released"]:
            _size, monthly = installer._retained_disk(run["id"])
            if monthly is not None:
                result["released_said"] = f"The machine is released. Your disk and models are kept at about ${monthly:.2f} a month."
            else:
                result["released_said"] = "The machine is released. Your disk and models are kept, and the disk still bills."
        if not active and run["status"] in TERMINAL_RUNS:
            result["stopping"] = False
        if not active:
            return result
        intent, pod = next((pair for pair in active if pair[0]["target"]["role"] == "renderer"), active[0])
        compute = intent["target"]["compute"]
        result.update(pod_id=pod["id"], status=pod.get("status", "UNKNOWN"), started_at=intent.get("updated_at"),
                      gpu=compute["id"], hourly=sum(pair[0]["target"]["compute"]["hourly"] for pair in active),
                      address=f"https://{pod['id']}-8188.proxy.runpod.net" if intent["target"]["role"] == "renderer" else "",
                      watching=saved.get("deadline_at", 0) > time.time(),
                      keep_alive=intent["target"]["role"] == "renderer")
        if result["keep_alive"]:
            _refresh_lease_snapshot(result, saved, pod["id"])
        return result
    except Exception:
        result.update(asked=False, released=False, released_pod_id="", released_said="",
                      keep_alive=False, idle_release_at=None,
                      anomaly="Managed compute could not be verified. Saved credentials and resource records are retained; reconnect before changing resources.")
        return result

def _machine_on_its_way() -> bool:
    """"""
    from . import jobs
    held = jobs.read("provision")
    return held is not None and held.state == jobs.RUNNING

def _refresh_lease_snapshot(result: dict, saved: dict, pod_id: str) -> None:
    """"""
    token = saved.get("agent_token")
    if not token:
        return
    try:
        status = Agent(pod_id, token).request("GET", "/v1/status", timeout=3)
    except Exception:
        return
    lease = status.get("lease") if isinstance(status, dict) else None
    if not isinstance(lease, dict):
        return
    idle = lease.get("idle_deadline_at")
    if isinstance(idle, (int, float)) and not isinstance(idle, bool):
        result["idle_release_at"] = idle
    hard = lease.get("deadline_at")
    if isinstance(hard, (int, float)) and not isinstance(hard, bool):
        result["deadline_at"] = hard

def renew_lease(settings: dict[str, str], *, transport: httpx.BaseTransport | None = None) -> dict:
    """"""
    store = ManagedStore(data_directory(settings))
    saved = store.read_settings()
    agent_url = str(saved.get("agent_url") or "").strip()
    token = str(saved.get("agent_token") or "").strip()
    if not agent_url or not token:
        raise LeaseError("No rented renderer is recorded to keep running.")
    live = state(settings)
    if not live or not live.get("keep_alive"):
        raise LeaseError("No rented renderer is currently running to keep alive.")
    seconds = saved.get("lease_seconds")
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds <= 0:
        seconds = 900
    try:
        with httpx.Client(timeout=10, follow_redirects=False, trust_env=False, transport=transport) as client:
            with client.stream("POST", agent_url + "/v1/lease", json={"seconds": seconds},
                               headers={"Authorization": "Bearer " + token, "Accept": "application/json"}) as response:
                if response.status_code != 200:
                    raise LeaseError("The rented machine refused to extend its lease.")
                body = bytearray()
                for chunk in response.iter_bytes():
                    if len(body) + len(chunk) > MAX_LEASE_RESPONSE_BYTES:
                        raise LeaseError("The rented machine returned an unreadable lease response.")
                    body.extend(chunk)
    except httpx.HTTPError as error:
        raise LeaseError("The keep-alive request could not reach the rented machine.") from error
    try:
        payload = json.loads(body) if body else None
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        raise LeaseError("The rented machine returned an unreadable lease response.")
    global _lease_accepted_at
    _lease_accepted_at = time.monotonic()
    return {"renewed": True, "idle_release_at": payload.get("idle_deadline_at"),
            "deadline_at": payload.get("deadline_at")}

def released_address(settings: dict[str, str], state: dict | None) -> bool:
    """"""
    if not state or not state.get("released") or not state.get("released_pod_id"):
        return False
    url = str(settings.get("COMFY_URL") or "").strip().rstrip("/")
    if not url:
        return False
    expected = f"https://{state['released_pod_id']}-8188.proxy.runpod.net"
    return url == expected

def rearm(settings: dict[str, str]) -> int:
    """"""
    store = ManagedStore(data_directory(settings))
    try:
        runs = store.active_runs()
    except Exception:
        return 0
    ensure_guards(store)
    return len(runs)

def stop(settings: dict[str, str]) -> dict | None:
    store = ManagedStore(data_directory(settings))
    run = store.latest_run()
    if not run:
        return None
    provider = RunPod(settings.get("RUNPOD_API_KEY", ""))
    installer = Installer(store, provider)

    for other in store.active_runs():
        if other["kind"].startswith("module:"):
            installer.request_stop(other["id"])
    return installer.request_stop(run["id"])
