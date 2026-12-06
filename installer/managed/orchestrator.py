""""""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable

from .agent import Agent, AgentError
from .models import load_manifest, manifest_digest, qualification_cases
from .planning import (choose_plan, download_options, in_stock_order, with_live_cards, NoStock, PlanError,
                       VOLUME_MINIMUM, volume_minimum_said)
from .provider import ProviderError, RunPod
from .store import ManagedStore, Conflict
from installer.runtime import replace_file

ROOT = Path(__file__).resolve().parents[2]

MODEL_TASK_POLL_WAIT_SECONDS = 25

REATTACH_LOOKBACK = 20

class InstallationError(RuntimeError):
    pass

class NoCapacity(InstallationError):
    def __init__(self, message: str, *, refusals: tuple[ProviderError, ...] = ()) -> None:
        super().__init__(message)
        self.refusals = refusals

class BootTimeout(InstallationError):
    """"""

class InstallationCancelled(InstallationError):
    pass

class ForeignResourceError(InstallationError):
    """"""

    def __init__(self, message: str, *, foreign: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.detail = {"foreign": foreign}

def save_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise InstallationError("An installation receipt must be a regular file.")
    fd, temporary = tempfile.mkstemp(prefix=".receipt-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            os.chmod(temporary, 0o600)
            json.dump(value, stream, sort_keys=True, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        replace_file(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)

def read_json(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise InstallationError("The saved installation receipt needs repair. Preserve the data folder.")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError
        return value
    except (ValueError, OSError):
        raise InstallationError("The saved installation receipt could not be verified. Preserve the data folder.") from None

ACK_BUSY_SECONDS = 180
ACK_PAUSE_SECONDS = 5

def release_images(path: Path = ROOT / "infra/runpod/release.json", *, allow_candidate: bool = False) -> dict[str, str]:
    if not path.exists():
        raise InstallationError("The renderer release has not been published and qualified yet.")
    data = read_json(path)
    if data.get("schema") != 1 or data.get("status") not in ({"qualified", "candidate"} if allow_candidate else {"qualified"}):
        raise InstallationError("This renderer image is awaiting release qualification. Use the explicit candidate qualification command to test it before public installation.")
    import re
    for role in ("download", "renderer"):
        if not isinstance(data.get(role), str) or not re.fullmatch(r"castden/comfyui@sha256:[0-9a-f]{64}", data[role]):
            raise InstallationError("The image release requires immutable published digests.")
    if data.get("status") == "qualified":
        from installer.local_comfy.contracts import build_lock
        if data.get("requirements_digest") != build_lock(ROOT / "packages/rpg")["digest"]:
            raise InstallationError("The theme or workflows changed after renderer qualification. Qualify this exact release before public installation.")
    return {"download": data["download"], "renderer": data["renderer"], "version": str(data.get("version", ""))}

def release_record(path: Path = ROOT / "infra/runpod/release.json") -> dict[str, str]:
    """"""
    try:
        data = read_json(path)
    except InstallationError:
        return {}
    if not all(isinstance(data.get(key), str) and data[key] for key in ("download", "renderer", "version")):
        return {}
    return {"download": data["download"], "renderer": data["renderer"], "version": data["version"]}

DEFAULT_MIN_VRAM = 24

RENDERER_BOOT_LIMIT = 420

STOCK_WAIT = 1800

STOCK_POLL = 15

UNLISTED_AFTER = 300


def detached_from_terminal(name: str = os.name) -> dict[str, Any]:
    if name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)}
    return {"start_new_session": True}


def released_mark(plan: dict[str, Any], intents: list[dict[str, Any]]) -> dict[str, Any]:
    return {"deadline_at": plan.get("deadline_at"), "pods": sum(1 for item in intents if item["kind"] == "pod")}

def launch_guard(store: ManagedStore, run_id: str) -> None:
    location = store.directory / "runs" / run_id
    descriptor = location / "watchdog.json"

    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(location / "watchdog.log", flags, 0o600)
    with os.fdopen(fd, "ab") as log:
        child = subprocess.Popen([sys.executable, "-m", "installer.managed.watchdog", "--data-dir",
                                  str(store.directory.parent), "--run-id", run_id], cwd=ROOT,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                 close_fds=True, **detached_from_terminal())
    save_json(descriptor, {"pid": child.pid, "started_at": time.time()})

def _guard_lock_free(location: Path) -> bool:
    """"""
    location.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = location / "watchdog.lock"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            with os.fdopen(fd, "r+b", closefd=False) as handle:
                if handle.seek(0, 2) == 0:
                    handle.write(b"\0")
                    handle.flush()
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    return False
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                return True
        import fcntl
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    finally:
        os.close(fd)

def _nothing_to_guard(store: ManagedStore, run_id: str) -> bool:
    try:
        location = store.directory / "runs" / run_id
        intents = store.intents(run_id)
        if not (location / "plan.json").exists():
            return not any(item["kind"] == "pod" for item in intents)
        mark = location / "released.json"
        return mark.exists() and read_json(mark) == released_mark(read_json(location / "plan.json"), intents)
    except Exception:
        return False


def ensure_guard(store: ManagedStore, run_id: str, *, guard_start: Callable = launch_guard) -> None:
    """"""
    try:
        run = store.run(run_id)
    except Exception:
        return
    if run.get("status") == "cancelled" or _nothing_to_guard(store, run_id):
        return
    try:
        if _guard_lock_free(store.directory / "runs" / run_id):
            guard_start(store, run_id)
    except Exception:
        pass

def grow_drive(provider: RunPod, volume_id: str, size_gb: int) -> dict[str, Any]:
    """"""
    observed = provider.volume(volume_id)
    if float(observed.get("size", 0)) >= size_gb:
        return observed
    provider.grow_volume(volume_id, size_gb)
    observed = provider.volume(volume_id)
    if float(observed.get("size", 0)) < size_gb:
        raise InstallationError(f"RunPod did not confirm the drive at {size_gb} GB. Nothing was rented. "
                                "Check the drive on the RunPod tab, then try again.")
    return observed

def ensure_guards(store: ManagedStore, *, guard_start: Callable = launch_guard) -> None:
    """"""
    try:
        runs = store.active_runs()
    except Exception:
        return
    for run in runs:
        ensure_guard(store, run["id"], guard_start=guard_start)

class Installer:
    def __init__(self, store: ManagedStore, provider: RunPod, *, emit: Callable = print,
                 clock: Callable = time.time, wait: Callable = time.sleep,
                 agent_factory: Callable = Agent, guard_start: Callable = launch_guard,
                 on_stage: Callable | None = None) -> None:
        self.store, self.provider = store, provider
        self.emit, self.clock, self.wait, self.agent_factory = emit, clock, wait, agent_factory

        self.min_vram = DEFAULT_MIN_VRAM
        self.guard_start = guard_start

        self.on_stage = on_stage
        self.run_id = ""
        self.fence = 0
        self.plan: dict[str, Any] = {}
        self._last_budget_check = 0.0

    def quote(self, *, max_total: float = 8, max_hourly: float = 2,
              data_center: str | None = None, min_vram: int | None = None) -> dict:
        settings = self.store.read_settings()
        account = self.provider.account()
        if settings.get("account_id") not in (None, "", account["id"]):
            raise InstallationError("This data folder belongs to another RunPod account. Choose a separate installer data folder.")
        manifest = load_manifest("rpg")
        volume = self.provider.volume(settings["volume_id"]) if settings.get("volume_id") else None
        plan = choose_plan(account, self.provider.gpus(), self.provider.cpus(), self.provider.datacenters(),
                           model_bytes=sum(row["bytes"] for row in manifest["files"]), max_total=max_total,
                           max_hourly=max_hourly, data_center=data_center,
                           min_vram=min_vram if min_vram is not None else self.min_vram, volume=volume)
        plan["manifest_digest"] = manifest_digest(manifest)
        plan["foreign"] = self._foreign_resources()
        plan["min_vram"] = min_vram if min_vram is not None else self.min_vram
        return plan

    def _quote_in_stock(self, **limits: Any) -> dict:
        end = self.clock() + STOCK_WAIT
        checks = 0
        while True:
            try:
                return self.quote(**limits)
            except NoStock:
                if self.clock() >= end:
                    raise
            checks += 1
            self._waiting("plan", "No region has a GPU free right now. Setup carries on when one comes free. "
                                  "Nothing is rented while it waits.", checks)
            self._check_cancel()
            self.wait(STOCK_POLL)

    def _waiting(self, stage: str, message: str, checks: int) -> None:
        if checks == 1:
            self._say(stage, message)
        if self.on_stage is not None:
            self.on_stage(stage, message, {"waiting": {"checks": checks, "every": STOCK_POLL, "limit": STOCK_WAIT}})

    def _forget_a_deleted_disk(self, run: dict) -> dict:
        recorded = self.store.read_settings().get("volume_id")
        if not recorded:
            return run
        try:
            self.provider.volume(recorded)
            return run
        except ProviderError as error:
            if error.status != 404:
                raise
        plan_file = self._plan_file()
        planned = plan_file.exists()
        if planned:
            self.plan = read_json(plan_file)
            self.cleanup()
        self.store.write_settings({"volume_id": "", "pod_id": ""})
        self.store.event(run["id"], "disk_deleted", "The disk this installation recorded no longer exists at RunPod. Setup makes a new one.")
        if not planned:
            return run
        self.store.update_run(run["id"], "cancelled", "disk_deleted", "The disk this installation made was deleted at RunPod.")
        fresh = self.store.start_run()
        self.run_id = fresh["id"]
        return fresh

    def _retire_a_stale_start(self, run: dict) -> dict:
        """"""
        if run["status"] == "succeeded" or not self._plan_file().exists():
            return run
        if self.store.latest_succeeded_run("setup") is None:
            return run
        self.plan = read_json(self._plan_file())
        if "reattach_of" in self.plan:
            return run
        self.cleanup()
        self.store.event(run["id"], "start_retired",
                         "An earlier start on this disk never finished. Its machine is released and a new start begins.")
        self.store.update_run(run["id"], "cancelled", "retired", "A later start replaced this one. Its machine was released.")
        fresh = self.store.start_run()
        self.run_id = fresh["id"]
        return fresh

    def _plan_file(self) -> Path:
        return self.store.directory / "runs" / self.run_id / "plan.json"

    def _choose_region_again(self) -> None:
        fresh = self._quote_in_stock(max_total=self.plan["max_total"], max_hourly=self.plan["max_hourly"],
                                     min_vram=self.plan.get("min_vram"))
        for name in ("observed_at", "data_center", "download", "download_spares", "render", "estimated_ceiling"):
            self.plan[name] = fresh[name]
        save_json(self._plan_file(), self.plan)

    def _foreign_resources(self) -> list[dict[str, Any]]:
        """"""
        owned = self.store.resource_ids()

        def matches(row: dict[str, Any]) -> bool:
            name = str(row.get("name") or "")
            return (name == "castden" or name.startswith("castden-")) and row.get("id") not in owned

        found: list[dict[str, Any]] = []
        for volume in self.provider.volumes():
            if not matches(volume):
                continue
            size = volume.get("size")
            monthly = round(size * 0.07, 2) if isinstance(size, (int, float)) and not isinstance(size, bool) else None
            found.append({"kind": "volume", "id": volume.get("id"), "name": volume.get("name"), "monthly_usd": monthly})
        for pod in self.provider.pods():
            if not matches(pod):
                continue
            hourly = pod.get("costPerHr")
            found.append({"kind": "pod", "id": pod.get("id"), "name": pod.get("name"),
                          "hourly": hourly if isinstance(hourly, (int, float)) and not isinstance(hourly, bool) else None})
        return found

    def _say(self, stage: str, message: str, **data) -> None:
        self.store.update_run(self.run_id, "running", stage, message)
        self.store.event(self.run_id, stage, message, data)
        self.emit(message)
        if self.on_stage is not None:
            self.on_stage(stage, message, data)

    def _check_cancel(self) -> None:
        if self.run_id and self.store.cancellation_requested(self.run_id):
            raise InstallationCancelled("Stop requested. Saved files are kept while managed compute is released.")

    def _budget(self) -> None:
        self._check_cancel()
        if self.clock() >= self.plan["deadline_at"]:
            raise InstallationError("The installation time limit was reached. Saved files are kept; resume after checking the plan.")
        if self.clock() - self._last_budget_check < 30:
            return
        account = self.provider.account()
        if account["id"] != self.plan["account_id"]:
            raise InstallationError("The current credential belongs to another account. Reconnect the original account before continuing.")
        current = account["balance"]
        if self.plan["balance"] - current >= self.plan["max_total"] or current < 1:
            raise InstallationError("The installation spending limit was reached. Saved files are kept.")
        self._last_budget_check = self.clock()

    def _verify_resource(self, intent: dict, value: dict) -> None:
        target = intent["target"]
        if value.get("name") != intent["resource_name"]:
            raise InstallationError("The provider resource name differs from the saved ownership record.")
        if intent["kind"] == "volume":
            if value.get("dataCenter") != target["data_center"] or value.get("size") != target["size_gb"]:
                raise InstallationError("The observed drive differs from its saved creation request.")
        else:
            mounts = value.get("mounts", {}).get("network", [])
            if value.get("image") != target["image"] or not any(
                    item.get("volumeId") == target["volume_id"] and item.get("path") == "/workspace"
                    for item in mounts if isinstance(item, dict)):
                raise InstallationError("The observed image or mounted drive differs from its saved creation request.")

    def _find_created(self, intent: dict) -> dict | None:
        rows = self.provider.volumes() if intent["kind"] == "volume" else self.provider.pods()
        matches = [row for row in rows if row.get("name") == intent["resource_name"]]
        if len(matches) > 1:
            raise InstallationError("More than one resource matches a saved operation. Keep the records and reconcile ownership.")
        if matches:
            reader = self.provider.volume if intent["kind"] == "volume" else self.provider.pod
            matches[0] = reader(matches[0]["id"])
            self._verify_resource(intent, matches[0])
        return matches[0] if matches else None

    def _create(self, kind: str, key: str, target: dict, create: Callable) -> dict:
        intent = self.store.reserve_intent(self.run_id, kind, target, key=self.run_id + ":" + key)
        if intent["resource_id"]:
            return intent
        if intent["status"] == "refused":
            # A refusal created nothing, and what RunPod refused (low credit, no stock) can change.
            # Adopt a resource that appeared under the saved name, otherwise ask again.
            if not self.store.reopen_refused_intent(intent["id"], self.fence):
                raise ProviderError("previous_refusal", "The saved resource request was refused.", status=409)
            found = self._find_created(intent)
            if found:
                self.store.claim_intent(intent["id"], self.fence)
                return self.store.finish_intent(intent["id"], "succeeded", resource_id=found["id"], fence=self.fence)
            intent = self.store.intent(intent["id"])
        self._budget()
        if self.store.claim_intent(intent["id"], self.fence):
            try:
                result = create(intent["resource_name"])
            except ProviderError as error:
                status = "ambiguous" if error.ambiguous else "refused"
                self.store.finish_intent(intent["id"], status, message=str(error), fence=self.fence)
                if not error.ambiguous:
                    raise
            else:
                return self.store.finish_intent(intent["id"], "succeeded", resource_id=result["id"], fence=self.fence)
        
        for _ in range(12):
            found = self._find_created(intent)
            if found:
                return self.store.finish_intent(intent["id"], "succeeded", resource_id=found["id"], fence=self.fence)
            self.wait(5)
        raise InstallationError("A resource request has an unknown outcome. Its saved identity will be reconciled on resume; no duplicate was requested.")

    def _grow_planned(self, volume_id: str) -> None:
        """"""
        if self.plan.get("volume_grows_from") is None:
            return
        size = self.plan["volume_size_gb"]
        self._say("storage", f"Enlarging the drive from {self.plan['volume_grows_from']} GB to {size} GB for the new model files.")
        grow_drive(self.provider, volume_id, size)
        self.store.write_settings({"volume_size_gb": size})

    def _volume(self) -> str:
        if self.plan.get("volume_id"):
            self._grow_planned(self.plan["volume_id"])
            value = self.provider.volume(self.plan["volume_id"])
        else:
            balance = self.provider.account()["balance"]
            if balance < VOLUME_MINIMUM:
                raise InstallationError(volume_minimum_said(balance))
            target = {"data_center": self.plan["data_center"], "size_gb": self.plan["volume_size_gb"]}
            operation = self._create("volume", "volume", target, lambda name: self.provider.create_volume(
                name=name, size_gb=target["size_gb"], datacenter=target["data_center"]))
            value = self.provider.volume(operation["resource_id"])
        if value.get("dataCenter") != self.plan["data_center"] or float(value.get("size", 0)) < self.plan["volume_size_gb"]:
            raise InstallationError("The provider did not verify the planned storage region and capacity.")
        self.store.write_settings({"volume_id": value["id"], "data_center_id": self.plan["data_center"],
                                   "volume_size_gb": self.plan["volume_size_gb"]})
        return value["id"]

    def _pod(self, role: str, volume_id: str, order: list[int] | None = None) -> dict:
        
        options = ([self.plan["download"]] + list(self.plan.get("download_spares") or [])
                   if role == "download" else self.plan["render"])
        settings = self.store.read_settings()
        refusals: list[ProviderError] = []
        for candidate in (order if order is not None else range(len(options))):
            option = options[candidate]
            for generation in range(3):
                key = f"{role}-{self.plan.get('epoch', 0)}-{candidate}-{generation}"
                instance = hashlib.sha256((self.run_id + key).encode()).hexdigest()[:24]
                target = {"role": role, "image": self.plan["images"][role], "compute": option,
                          "volume_id": volume_id, "instance_id": instance,
                          "deadline_at": self.plan["deadline_at"], "data_center": self.plan["data_center"]}
                env = {"CASTDEN_ROLE": role, "CASTDEN_INSTANCE_ID": instance,
                       "CASTDEN_AGENT_TOKEN": settings["agent_token"],
                       "CASTDEN_DEADLINE_AT": str(int(self.plan["deadline_at"])),
                       "CASTDEN_LEASE_SECONDS": "900", "CASTDEN_VOLUME_BYTES": str(self.plan["volume_size_gb"] * 1_000_000_000)}

                if settings.get("civitai_token"):
                    env["CIVITAI_API_KEY"] = settings["civitai_token"]
                if role == "renderer":
                    env["COMFY_WEB_PASSWORD"] = settings["comfy_web_password"]
                body = {"image": target["image"], "cloud": "SECURE", "disk": 20 if role == "download" else 40,
                        "dataCenterIds": [target["data_center"]], "env": env,
                        "mounts": {"network": [{"volumeId": volume_id, "path": "/workspace"}]},
                        "ports": ["19124/http"] + (["8188/http"] if role == "renderer" else [])}
                if option["type"] == "cpu":
                    body["cpu"] = {"id": option["id"], "vcpuCount": option["count"]}
                else:
                    body["gpu"] = {"id": option["id"], "count": 1}
                    if role == "renderer":
                        body["gpu"].update(minCudaVersion="12.8", minRamPerGpu=48)
                try:
                    intent = self._create("pod", key, target, lambda name: self.provider.create_pod({**body, "name": name}))
                    observed = self.provider.pod(intent["resource_id"])
                except ProviderError as error:
                    if error.status == 404:
                        
                        prior = [i for i in self.store.intents(self.run_id) if i["operation_key"] == self.run_id + ":" + key]
                        if prior and prior[0]["resource_id"]:
                            continue
                    if error.capacity or (error.status in {400, 409, 422} and not error.ambiguous):
                        refusals.append(error)
                        break
                    raise
                self.store.write_settings({"pod_id": observed["id"]})
                self._verify_resource(intent, observed)

                return {"id": observed["id"], "instance_id": instance, "role": role,
                        "intent": intent, "requested_at": time.time(), "candidate": candidate, "option": option}
        raise NoCapacity("The planned compute is no longer available. The drive and downloaded files are retained.",
                         refusals=tuple(refusals))

    def _stop_if_refused_for_good(self, error: NoCapacity) -> None:
        if error.refusals and all(one.said and not one.capacity for one in error.refusals):
            raise InstallationError(f"RunPod refused to start the machine. It said: {error.refusals[-1].said} "
                                    "Nothing was rented. The disk and its files are kept.") from None

    def _refresh_download_options(self) -> None:
        try:
            center = next((one for one in self.provider.datacenters() if one["id"] == self.plan["data_center"]), None)
            options = download_options(center or {}, self.provider.gpus(), self.provider.cpus())
        except ProviderError:
            return
        if options:
            self.plan["download"] = options[0]
            self.plan["download_spares"] = [one for one in options[1:] if one["hourly"] <= self.plan["max_hourly"]][:3]

    def _start_download(self, volume_id: str) -> dict:
        end = min(self.clock() + STOCK_WAIT, self.plan["deadline_at"])
        checks = 0
        while True:
            try:
                return self._pod("download", volume_id)
            except NoCapacity as error:
                self._stop_if_refused_for_good(error)
            self.plan["epoch"] = self.plan.get("epoch", 0) + 1
            self._refresh_download_options()
            save_json(self._plan_file(), self.plan)
            if self.clock() >= end:
                raise InstallationError(f"No machine in {self.plan['data_center']} can prepare the disk right now. Nothing was rented; "
                                        "the disk is kept, and setting up again carries on from here.")
            checks += 1
            self._waiting("download", f"No machine is free in {self.plan['data_center']} right now. Setup rents the first one "
                                      "that comes free. Only the disk bills while it waits.", checks)
            self._budget()
            self.wait(STOCK_POLL)

    def _adopt_release_name(self, images: dict | None) -> None:
        """"""
        current = images or release_record()
        if not current:
            return
        saved = self.plan.get("images") or {}
        if all(saved.get(role) == current.get(role) for role in ("download", "renderer")) \
                and saved.get("version") != current.get("version"):
            self.plan["images"] = {**saved, "version": current["version"]}
            self.store.event(self.run_id, "release_name_adopted",
                             f"The saved plan now names release {current['version']} for the same images.")

    def _wait_agent(self, pod: dict, limit: float = 900) -> Agent:
        agent = self.agent_factory(pod["id"], self.store.read_settings()["agent_token"])
        end = min(self.clock() + limit, self.plan["deadline_at"])
        last_notice = 0
        while self.clock() < end:
            self._budget()
            observed = self.provider.pod(pod["id"])
            self._verify_resource(pod["intent"], observed)
            if isinstance(observed.get("cost"), (float, int)) and observed["cost"] > self.plan["max_hourly"]:
                raise InstallationError("The provider's observed hourly rate exceeds the allowed price.")
            try:
                status = agent.status()
                if (status.get("product") != "castden-agent" or status.get("protocol_version") != 1
                        or status.get("instance_id") != pod["instance_id"] or status.get("role") != pod["role"]
                        or status.get("image_version") != self.plan["images"]["version"]):
                    raise InstallationError("The running service does not match this installation's instance.")
                if status.get("error"):
                    raise InstallationError("The instance could not pass its startup checks. Its compute will be released.")
                storage = status.get("storage", {})
                if (status.get("ready") is True and storage.get("network_verified") is True
                        and storage.get("quota_bytes") == self.plan["volume_size_gb"] * 1_000_000_000):
                    self._record_boot(pod, status)
                    return agent
            except AgentError as error:
                if error.status in {401, 403}:
                    raise InstallationError("The instance rejected its private management credential.") from None
            if self.clock() - last_notice >= 20:
                self._say("boot", f"Preparing the {pod['role']} service; waiting for verified startup.", pod_id=pod["id"])
                last_notice = self.clock()
            self.wait(5)
        raise BootTimeout("The instance did not become ready within its startup limit.")

    def _cards_already_asked_for(self) -> list[int]:
        prefix = f"{self.run_id}:renderer-{self.plan.get('epoch', 0)}-"
        found: list[int] = []
        for intent in self.store.intents(self.run_id):
            if (intent["kind"] == "pod" and intent["status"] in {"submitted", "ambiguous", "succeeded"}
                    and intent["operation_key"].startswith(prefix)):
                candidate = int(intent["operation_key"][len(prefix):].split("-")[0])
                if candidate not in found:
                    found.append(candidate)
        return found

    def _live_render_order(self) -> list[int]:
        """"""
        held = self._cards_already_asked_for()
        try:
            rows = self.provider.availability(self.plan["data_center"])
        except ProviderError:
            return held + [one for one in range(len(self.plan["render"])) if one not in held]
        render = with_live_cards(self.plan["render"], rows, min_vram=self.plan.get("min_vram", self.min_vram),
                                 max_hourly=self.plan["max_hourly"])
        if len(render) != len(self.plan["render"]):
            self.plan["render"] = render
            save_json(self._plan_file(), self.plan)
        return held + [one for one in in_stock_order(render, rows) if one not in held]

    def _start_renderer(self, volume_id: str) -> tuple[dict, Agent]:
        """"""
        end = min(self.clock() + STOCK_WAIT, self.plan["deadline_at"])
        checks = 0
        while True:
            order = self._live_render_order()
            while order:
                try:
                    pod = self._pod("renderer", volume_id, order=order)
                except NoCapacity as error:
                    self._stop_if_refused_for_good(error)
                    self.plan["epoch"] = self.plan.get("epoch", 0) + 1
                    save_json(self._plan_file(), self.plan)
                    break
                option = pod.get("option") or self.plan["render"][order[0]]
                candidate = pod.get("candidate", order[0])
                name = option["id"]
                self._say("renderer", f"Starting the {name} at ${option['hourly']:.2f}/hour.", pod_id=pod["id"])
                try:
                    return pod, self._wait_agent(pod, limit=RENDERER_BOOT_LIMIT)
                except BootTimeout:
                    self.stop(pod["id"])
                    order = order[order.index(candidate) + 1:]
                    if not order:
                        raise
                    self._say("renderer", f"The {name} did not start within {RENDERER_BOOT_LIMIT // 60} minutes. "
                              "It was released, and the next card in stock is being tried.", pod_id=pod["id"])
            if self.clock() >= end:
                raise InstallationError(f"No GPU in {self.plan['data_center']} is in stock right now. Nothing was rented; "
                                        "the disk and its files are kept, and setting up again carries on from here.")
            checks += 1
            self._waiting("renderer", f"No GPU is free in {self.plan['data_center']} right now. Setup is looking for an NVIDIA card "
                                      f"with at least {self.plan.get('min_vram', self.min_vram)} GB of memory at up to "
                                      f"${self.plan['max_hourly']:.2f} an hour, and rents the first one that comes free. "
                                      "Only the disk bills while it waits.", checks)
            self._budget()
            self.wait(STOCK_POLL)

    def _record_boot(self, pod: dict, status: dict) -> None:
        """"""
        phases = status.get("boot_phases")
        if not isinstance(phases, dict):
            return
        detail = {"pod_id": pod["id"], "role": pod["role"],
                  "phases": {k: v for k, v in phases.items() if isinstance(v, (int, float))}}
        started = phases.get("container_start_epoch")
        requested = pod.get("requested_at")
        if isinstance(started, (int, float)) and isinstance(requested, (int, float)):
            detail["provider_seconds"] = round(max(0.0, started - requested), 3)
        self._say("boot_phases", f"The {pod['role']} instance reported its startup breakdown.", **detail)

    def _renderer_credential(self, agent: Agent) -> str:
        """"""
        end = min(self.clock() + 180, self.plan["deadline_at"])
        notified = False
        while True:
            try:
                return agent.renderer_credential()
            except AgentError as error:
                if error.status in {401, 403} or self.clock() >= end:
                    raise
                if not notified:
                    self._say("renderer", "The rendering service is publishing its private connection.")
                    notified = True
                self._budget()
                self.wait(5)

    def _install_models(self, agent: Agent, manifest: dict, *,
                        accepted_origins: tuple[str, ...] = (), label: str = "RPG") -> dict:
        digest = manifest_digest(manifest)
        attempt = 0
        last_progress = None
        disconnected_at = None
        while True:
            self._budget()
            identifier = "install-" + digest[:32] + "-" + str(attempt)
            try:
                try:
                    task = agent.task(identifier, wait=MODEL_TASK_POLL_WAIT_SECONDS)
                except AgentError as error:
                    if error.status != 404:
                        raise
                    
                    task = (agent.install(identifier, manifest, accepted_origins) if accepted_origins
                            else agent.install(identifier, manifest))
                disconnected_at = None
            except AgentError as error:
                if error.status in {400, 401, 403, 409, 422}:
                    raise
                disconnected_at = self.clock() if disconnected_at is None else disconnected_at
                if self.clock() - disconnected_at > 90:
                    raise InstallationError("The model service could not reconnect within its limit. Saved files are retained.") from None
                self.wait(5)
                continue
            if task.get("id") != identifier or task.get("digest") != digest:
                raise InstallationError("The model task does not match the requested installation.")
            state = task.get("status")
            if state == "succeeded":
                receipt = task.get("receipt")
                expected = sorted([{k: row[k] for k in ("path", "bytes", "sha256")} for row in manifest["files"]], key=lambda x: x["path"])
                if (not isinstance(receipt, dict) or receipt.get("manifest_sha256") != digest
                        or receipt.get("files") != expected or receipt.get("total_bytes") != sum(row["bytes"] for row in expected)):
                    raise InstallationError("Model installation completed without a verifiable receipt.")
                return receipt

            task_error = task.get("error")
            task_error = task_error.strip() if isinstance(task_error, str) and task_error.strip() else ""
            if state in {"failed", "cancelled"} and attempt < 2:
                attempt += 1
                self._say("repair", "Repairing the model installation from verified and partial files.", error=task_error)
                continue
            if state in {"failed", "cancelled", "cancellation_requested"}:
                message = "Model installation needs attention. Verified and partial files remain on the drive for repair."
                if task_error:
                    message += " " + task_error
                raise InstallationError(message)
            if state not in {"queued", "running", "unknown"}:
                raise InstallationError("The model service returned an unsupported task state.")
            progress = task.get("progress", {})
            printable = json.dumps(progress, sort_keys=True)
            if printable != last_progress:
                done, total = progress.get("completed_bytes"), progress.get("total_bytes")
                message = f"Checking the {label} model files on the disk and downloading any that are missing."
                if type(done) in {int, float} and type(total) in {int, float} and total > 0:
                    message += f" {done / 1e9:.2f} / {total / 1e9:.2f} GB."
                self._say("models", message, progress=progress)
                last_progress = printable

    def _wait_comfy(self, comfy: Agent, management: Agent | None = None) -> dict:
        end = min(self.clock() + 600, self.plan["deadline_at"])
        while self.clock() < end:
            self._budget()
            try:
                if management is not None:
                    management.request("POST", "/v1/lease", {"seconds": 900})
                system = comfy.request("GET", "/system_stats")
                info = comfy.request("GET", "/object_info", limit=16_000_000)
            except AgentError as error:
                if error.status in {401, 403}:
                    raise InstallationError("The renderer rejected its private connection credential.") from None
                self.emit("The rendering service is starting; reconnecting to its health check.")
                self.wait(5)
                continue
            devices = system.get("devices")
            if not isinstance(devices, list) or not any(device.get("type") == "cuda" for device in devices if isinstance(device, dict)):
                raise InstallationError("The renderer did not report a working CUDA device.")
            from engine.rendering.requirements import rpg_problems
            problems = rpg_problems(info)
            if problems:
                self.store.event(self.run_id, "inventory_failed", "The renderer is missing RPG requirements.", {"problems": problems[:30]})
                raise InstallationError("The renderer's model or node inventory does not match RPG. Its saved health report identifies the missing requirements.")
            self._say("inventory", "GPU, workflow nodes and every RPG model are available.")
            return info
        raise InstallationError("The rendering service did not pass its health check before the startup limit.")

    def _ack_proofs(self, agent: Agent, proofs: list[dict]) -> None:
        
        wanted = {}
        for proof in proofs:
            if not proof.get("operation_id"):
                continue
            path = Path(proof["png"])
            saved = read_json(path.with_suffix(".receipt.json"))
            with path.open("rb") as stream:
                actual = hashlib.file_digest(stream, "sha256").hexdigest()
            if actual != proof["sha256"] or saved.get("sha256") != actual:
                raise InstallationError("A saved frame changed before its remote copy could be acknowledged.")
            wanted[proof["operation_id"]] = actual
        listing = agent.request("GET", "/v1/artifacts")
        items = []
        for item in listing.get("items", []):
            for operation, digest in wanted.items():
                if (item.get("path", "").startswith("output/castden-qualified/" + operation + "_")
                        and item.get("sha256") == digest):
                    items.append({"path": item["path"], "sha256": digest})
        if not items:
            return
        waited = 0.0
        while True:
            try:
                agent.request("POST", "/v1/artifacts/ack", {"items": items})
                return
            except AgentError as error:
                if error.status != 409 or waited >= ACK_BUSY_SECONDS:
                    raise
            self.wait(ACK_PAUSE_SECONDS)
            waited += ACK_PAUSE_SECONDS

    def _publish_renderer(self, url: str, token: str) -> None:
        """"""
        self.store.write_settings({"comfy_token": token, "comfy_url": url, "renderer_mode": "runpod"})

    def _reattach_target(self, manifest: dict) -> dict | None:
        """"""
        current = self.store.read_settings().get("volume_id") or ""
        refused: list[dict] = []
        found = None
        for prior in self.store.succeeded_runs("setup")[:REATTACH_LOOKBACK]:
            if prior["id"] == self.run_id:
                continue
            reason = ""
            receipt: dict = {}
            receipt_path = self.store.directory / "runs" / prior["id"] / "complete.json"
            try:
                receipt = read_json(receipt_path) if receipt_path.is_file() else {}
            except InstallationError:
                receipt = {}
            if not receipt.get("volume_id"):
                reason = "its record is incomplete"
            elif current and receipt["volume_id"] != current:
                reason = "it was on another disk"
            elif receipt.get("images") != self.plan.get("images"):
                reason = "the renderer version changed"
            elif receipt.get("manifest_digest") != manifest_digest(manifest):
                reason = "the model list changed"
            if not reason:
                try:
                    volume = self.provider.volume(receipt["volume_id"])
                except ProviderError as error:
                    if error.status != 404:
                        raise
                    reason = "its disk is gone"
            if reason:
                refused.append({"run_id": prior["id"], "volume_id": receipt.get("volume_id", ""), "reason": reason})
                continue
            data_center = volume.get("dataCenter")
            if isinstance(data_center, str) and data_center:
                receipt = {**receipt, "data_center": data_center}
            found = (prior, receipt)
            break
        if found is None:
            on_this_disk = [one for one in refused if current and one["volume_id"] == current]
            self.qualify_reason = ("First start on this disk" if not on_this_disk
                                   else on_this_disk[0]["reason"][0].upper() + on_this_disk[0]["reason"][1:])
            if refused and self.run_id:
                self.store.event(self.run_id, "reattach_refused",
                                 f"{self.qualify_reason}, so this start checks the renderer with test frames.",
                                 {"refused": refused})
            return None
        prior, receipt = found
        for intent in self.store.intents(prior["id"]):
            if intent["kind"] != "pod" or intent["target"].get("role") != "renderer" or not intent["resource_id"]:
                continue
            try:
                observed = self.provider.pod(intent["resource_id"])
            except ProviderError as error:
                if error.status == 404:
                    continue
                raise
            if observed.get("status") not in {"EXITED", "STOPPED", "TERMINATED"}:
                raise InstallationError(
                    "The machine from your last start is still running, so nothing new was rented. "
                    "Castmaker keeps using it. Stop it on the RunPod tab first if you want a fresh one.")
        return receipt

    def _use_engine(self) -> None:
        """"""
        import engine
        try:
            engine.runtime()
        except RuntimeError:
            engine.configure(data_dir=self.store.directory.parent, packages_dir=ROOT / "packages")

    def _reattach(self, manifest: dict, *, keep_running: bool) -> dict:
        """"""
        volume_id = self.plan["volume_id"]
        location = self.store.directory / "runs" / self.run_id
        self._grow_planned(volume_id)
        self._say("renderer", "Starting the machine on your disk.")
        renderer, renderer_agent = self._start_renderer(volume_id)
        token = self._renderer_credential(renderer_agent)
        comfy = self.agent_factory(renderer["id"], token, port=8188)

        self._use_engine()
        self._wait_comfy(comfy, renderer_agent)

        paths = ["ComfyUI/models/" + row["path"] for row in manifest["files"]]
        expected_bytes = {"ComfyUI/models/" + row["path"]: row["bytes"] for row in manifest["files"]}
        self._say("models", f"Checking the {len(paths)} model files on the disk.",
                  progress={"phase": "checking", "file_index": 0, "file_count": len(paths)})
        try:
            survey = renderer_agent.survey(paths)
        except AgentError as error:
            survey = None
            self.store.event(self.run_id, "survey_unavailable",
                             f"The machine did not list its file sizes: {error} Its renderer already lists every RPG model, so it stays up.")
        if survey is not None:
            observed = {row.get("path"): row for row in survey.get("files", []) if isinstance(row, dict)}
            broken = [path for path in paths if not observed.get(path, {}).get("present")
                      or observed[path].get("bytes") != expected_bytes[path]]
            if broken:
                self.stop(renderer["id"])
                raise InstallationError("Some model files on the disk need repair. Use Set up the disk to verify and repair them, then rent again.")
        said = (f"All {len(paths)} model files are on the disk." if survey is not None
                else f"The renderer lists all {len(paths)} model files.")
        self._say("models", said, progress={"phase": "complete", "file_index": len(paths), "file_count": len(paths)})
        self.store.write_settings({"agent_url": renderer_agent.url})
        self._publish_renderer(comfy.url, token)
        models_before = self.store.directory / "runs" / self.plan["reattach_of"] / "models.json"
        if models_before.is_file():
            save_json(location / "models.json", read_json(models_before))
        if not keep_running:
            self.stop(renderer["id"])
        receipt = {"schema": 1, "run_id": self.run_id, "completed_at": self.clock(),
                   "reattach_of": self.plan["reattach_of"], "renderer": renderer["id"],
                   "volume_id": volume_id, "data_center": self.plan["data_center"],
                   "images": self.plan["images"], "manifest_digest": manifest_digest(manifest),
                   "compute": "running" if keep_running else "released",
                   "storage_monthly_usd": self.plan.get("volume_monthly_usd", 0.0),
                   "account_balance_after": self.provider.balance()}
        self._check_cancel()
        save_json(location / "complete.json", receipt)
        return receipt

    def stop(self, pod_id: str) -> None:
        intents = [item for item in self.store.intents(self.run_id)
                   if item["kind"] == "pod" and item["resource_id"] == pod_id]
        if len(intents) != 1:
            raise InstallationError("Compute release requires a resource bound to this installation.")
        try:
            observed = self.provider.pod(pod_id)
        except ProviderError as error:
            if error.status == 404:
                return
            raise
        self._verify_resource(intents[0], observed)
        self.emit("Releasing compute and verifying the provider's result.")
        try:
            self.provider.terminate_pod(pod_id)
        except ProviderError as error:
            if error.status != 404 and not error.ambiguous:
                raise
        for _ in range(60):
            try:
                self.provider.pod(pod_id)
            except ProviderError as error:
                if error.status == 404:
                    self.store.event(self.run_id, "compute_released", "The provider confirms this instance is absent.", {"pod_id": pod_id})
                    return
                if not error.retryable:
                    raise
            self.wait(2)
        raise InstallationError("Compute release is not yet confirmed. The resource remains recorded and its remote deadline remains active.")

    def cleanup(self) -> None:
        account = self.provider.account()
        if account["id"] != self.plan["account_id"]:
            raise InstallationError("Reconnect the original account before reconciling its resources.")
        unresolved = []
        for intent in self.store.intents(self.run_id):
            if intent["kind"] != "pod":
                continue
            try:
                if not intent["resource_id"]:
                    if intent["status"] not in {"submitted", "ambiguous"}:
                        continue
                    found = self._find_created(intent)
                    if not found:
                        if time.time() - intent["updated_at"] >= UNLISTED_AFTER:
                            self.store.finish_intent(intent["id"], "refused", fence=self.fence,
                                                     message="RunPod never listed this request, so no machine was created.")
                        else:
                            unresolved.append(intent["id"])
                        continue
                    intent = self.store.finish_intent(intent["id"], "succeeded", resource_id=found["id"], fence=self.fence)
                self.stop(intent["resource_id"])
            except (ProviderError, InstallationError):
                unresolved.append(intent["resource_id"])
        if unresolved:
            raise InstallationError("Some managed compute could not be confirmed released. Run stop to reconcile the recorded resources.")

    def finish_stop(self) -> None:
        """"""
        location = self.store.directory / "runs" / self.run_id / "plan.json"
        if location.exists():
            self.plan = read_json(location)
            self.cleanup()
        elif self.store.intents(self.run_id):
            raise InstallationError("Saved resource ownership needs reconciliation before stopping.")
        run = self.store.run(self.run_id)
        if run["status"] not in {"succeeded", "cancelled"}:
            self.store.update_run(self.run_id, "needs_attention", "stopped",
                                  "Compute release is confirmed. Resume to continue from saved files.")
        self.store.event(self.run_id, "stop_confirmed", "Managed compute release is confirmed; storage is retained.")

    def _retained_disk(self, run_id: str) -> tuple[float | None, float | None]:
        """"""
        try:
            plan = read_json(self.store.directory / "runs" / run_id / "plan.json")
        except InstallationError:
            return None, None
        size, monthly = plan.get("volume_size_gb"), plan.get("volume_monthly_usd")
        if (isinstance(size, (int, float)) and not isinstance(size, bool)
                and isinstance(monthly, (int, float)) and not isinstance(monthly, bool)):
            return float(size), float(monthly)
        return None, None

    def request_stop(self, run_id: str) -> dict:
        saved = self.store.read_settings()
        if self.provider.account()["id"] != saved.get("account_id"):
            raise InstallationError("Reconnect the account that owns this installation before stopping it.")
        self.store.request_cancel(run_id)
        self.run_id = run_id
        try:
            with self.store.exclusive() as self.fence:
                self.finish_stop()
        except Conflict:
            return {"stopped": False, "stopping": True, "pod_id": "",
                    "said": "Stop requested. The installer will release compute after its current bounded request. Model storage is retained."}
        size, monthly = self._retained_disk(run_id)
        if size is not None:
            said = (f"Compute is released. The {size:g} GB disk is kept and bills about ${monthly:.2f} a month. "
                    "Delete it at https://console.runpod.io/user/storage when you no longer need it.")
        else:
            said = ("Compute is released. The disk is kept and continues to bill. "
                    "Delete it at https://console.runpod.io/user/storage when you no longer need it.")
        result = {"stopped": True, "stopping": False, "pod_id": "", "said": said, "was_running": False}
        if size is not None:
            result.update(volume_size_gb=size, volume_monthly_usd=monthly)
        return result

    def install(self, *, plan: dict | None = None, images: dict | None = None,
                run_id: str | None = None, keep_running: bool = False,
                stop_after: str = "", acknowledge_foreign: list[str] | None = None,
                allow_reattach: bool = True) -> dict:
        """"""
        if stop_after not in ("", "models"):
            raise InstallationError("An installation can only be stopped after its model download.")
        with self.store.exclusive() as self.fence:
            run = self.store.start_run(run_id=run_id)
            self.run_id = run["id"]
            if run_id is None:
                run = self._forget_a_deleted_disk(run)
                run = self._retire_a_stale_start(run)
            location = self.store.directory / "runs" / self.run_id
            plan_file = location / "plan.json"
            receipt_file = location / "complete.json"
            if run["status"] == "succeeded":
                return read_json(receipt_file)
            fresh_plan = not plan_file.exists()
            if plan_file.exists():
                self.plan = read_json(plan_file)
            else:
                try:
                    self.plan = dict(plan or self._quote_in_stock())
                except InstallationCancelled:
                    self.finish_stop()
                    self.store.acknowledge_cancel(self.run_id, self.store.cancellation_requested(self.run_id), self.fence)
                    raise
                lifetime = min(7200, self.plan["max_total"] / self.plan["max_hourly"] * 3600)
                self.plan.update(images=images or release_images(), deadline_at=self.clock() + lifetime)
                save_json(plan_file, self.plan)
            account = self.provider.account()
            if account["id"] != self.plan["account_id"]:
                raise InstallationError("The saved installation belongs to a different RunPod account.")
            if self.plan["deadline_at"] <= self.clock() or run["status"] == "needs_attention":
                self.cleanup()
                spent = max(0, self.plan["balance"] - account["balance"])
                if spent >= self.plan["max_total"]:
                    raise InstallationError("The saved spending limit has been reached. Review the completed work before planning more compute.")
                self.plan["epoch"] = self.plan.get("epoch", 0) + 1
                self._adopt_release_name(images)
                if self.plan["deadline_at"] <= self.clock():
                    self.plan["deadline_at"] = self.clock() + min(7200, (self.plan["max_total"] - spent) / self.plan["max_hourly"] * 3600)
                save_json(plan_file, self.plan)
            manifest = load_manifest("rpg")
            if self.plan["manifest_digest"] != manifest_digest(manifest):
                raise InstallationError("RPG requirements changed during this installation. Keep the run and plan an explicit update.")
            settings = self.store.read_settings()
            if not settings.get("civitai_token") and any(row.get("auth") == "civitai" for row in manifest["files"]):
                raise InstallationError("RPG requires a model-download credential. Add it before starting paid compute.")
            self.store.write_settings({"account_id": self.plan["account_id"], "run_id": self.run_id,
                "agent_token": settings.get("agent_token") or secrets.token_urlsafe(48),
                "comfy_web_password": settings.get("comfy_web_password") or secrets.token_urlsafe(32),
                "deadline_at": self.plan["deadline_at"], "max_total_cost": self.plan["max_total"]})

            if allow_reattach and fresh_plan and stop_after != "models" and "reattach_of" not in self.plan:
                reattached = self._reattach_target(manifest)
                if reattached is None and getattr(self, "qualify_reason", ""):
                    self.plan["qualify_reason"] = self.qualify_reason
                    save_json(plan_file, self.plan)
                if reattached is not None:
                    self.plan["reattach_of"] = reattached["run_id"]
                    self.plan["volume_id"] = reattached["volume_id"]
                    if reattached.get("data_center"):
                        self.plan["data_center"] = reattached["data_center"]
                    save_json(plan_file, self.plan)

            no_recorded_volume = (not settings.get("volume_id")
                                  and not any(item["kind"] == "volume" for item in self.store.intents(self.run_id)))
            if no_recorded_volume:
                foreign_volumes = [item for item in self.plan.get("foreign", []) if item.get("kind") == "volume"]
                if foreign_volumes:
                    ids = sorted(item["id"] for item in foreign_volumes)
                    if sorted(acknowledge_foreign or []) != ids:

                        monthly = float(self.plan.get("volume_monthly_usd") or 0)
                        raise ForeignResourceError(
                            "This RunPod account already has Castmaker disks that this computer did not create: "
                            + ", ".join(ids) + f". Another disk adds about ${monthly:.2f} a month. Confirm to "
                            "create a separate disk, or delete the old ones at https://console.runpod.io/user/storage and check again.",
                            foreign=foreign_volumes)
            completed = False
            try:
                if run["stage"] == "stopped":
                    pending = self.store.cancellation_requested(self.run_id)
                    self.cleanup()
                    self.store.acknowledge_cancel(self.run_id, pending, self.fence)
                self._check_cancel()
                self.guard_start(self.store, self.run_id)
                if self.plan.get("reattach_of"):
                    receipt = self._reattach(manifest, keep_running=keep_running)
                    self.store.update_run(self.run_id, "succeeded", "complete",
                                          "The rendering machine is running again on the existing, already-qualified drive.")
                    completed = True
                    return receipt
                self._say("storage", "Verifying regional storage and available capacity.")
                self._budget()

                if no_recorded_volume and not self.plan.get("volume_id"):
                    available = self.provider.availability(self.plan["data_center"])
                    allowed = {item["id"] for item in self.plan["render"]}
                    if not any(item["id"] in allowed and item["availability"] != "NONE" for item in available):
                        self._choose_region_again()
                volume_id = self._volume()
                if stop_after == "models":

                    self._say("download", "Starting the low-cost model preparation service.")
                    download = self._start_download(volume_id)
                    download_agent = self._wait_agent(download)
                    models = self._install_models(download_agent, manifest)
                    save_json(location / "models.json", models)
                    self.stop(download["id"])

                    self.store.update_run(
                        self.run_id, "running", "stocked",
                        "The disk holds every model file. The renderer has not "
                        "been rented or qualified yet.")
                    return {"schema": 1, "run_id": self.run_id, "stopped_after": "models",
                            "volume_id": volume_id, "data_center": self.plan["data_center"],
                            "manifest_digest": manifest_digest(manifest),
                            "compute": "released"}

                self._say("renderer", "Starting the rendering machine on the drive.")
                renderer, renderer_agent = self._start_renderer(volume_id)
                models = self._install_models(renderer_agent, manifest)
                save_json(location / "models.json", models)
                token = self._renderer_credential(renderer_agent)
                comfy = self.agent_factory(renderer["id"], token, port=8188)
                self.store.write_settings({"agent_url": renderer_agent.url})
                self._use_engine()
                info = self._wait_comfy(comfy, renderer_agent)
                from .proof import qualify, _workflow
                from engine.rendering.requirements import readiness_problems
                from installer.local_comfy.contracts import build_lock
                qualification_lock = build_lock(ROOT / "packages/rpg")
                proofs = []
                seen = {}
                cases = qualification_cases()
                distinct = len({case["workflow_sha256"] for case in cases})
                why = self.plan.get("qualify_reason") or "First start on this disk"
                for case in cases:
                    self._budget()
                    if case["workflow_sha256"] in seen:
                        proofs.append({"case": case["id"], "equivalent_to": seen[case["workflow_sha256"]]})
                        continue
                    self._say("proof", f"{why}: test frame {len(seen) + 1} of {distinct}.")
                    operation = hashlib.sha256((self.run_id + renderer["instance_id"] + case["id"]).encode()).hexdigest()[:32]
                    converted, _, _ = _workflow(case["workflow"], operation)
                    if readiness_problems(converted, info):
                        raise InstallationError("The qualification workflow does not match the running renderer.")
                    proof = qualify(comfy, case["workflow"], operation, location / "proofs", timeout=900,
                                    progress=lambda message: self.emit(message), check=self._budget)
                    proofs.append({"case": case["id"], **proof})
                    seen[case["workflow_sha256"]] = case["id"]
                self._check_cancel()
                self._say("proof", "Clearing the qualification frames from the machine.")
                try:
                    self._ack_proofs(renderer_agent, proofs)
                except AgentError as error:
                    self.store.event(self.run_id, "ack_deferred",
                                     "The machine keeps its qualification frames until it stops. The frames are proven and saved here.",
                                     {"error": str(error)[:300]})
                from server.readiness import ReadinessService
                from server.studio_modules import RPGModule
                readiness = ReadinessService(self.store.directory.parent)
                module = RPGModule(readiness, ROOT / "packages/rpg", lambda: load_manifest("rpg"))
                module.install()
                if not keep_running:
                    self.stop(renderer["id"])
                from installer.local_comfy.contracts import build_lock
                requirements_digest = build_lock(ROOT / "packages/rpg")["digest"]
                if requirements_digest != qualification_lock["digest"]:
                    raise InstallationError("Theme requirements changed during qualification. Keep these results for review and qualify the current release again.")
                receipt = {"schema": 1, "run_id": self.run_id, "completed_at": self.clock(),
                           "requirements_digest": requirements_digest,
                           "volume_id": volume_id, "data_center": self.plan["data_center"],
                           "images": self.plan["images"], "manifest_digest": manifest_digest(manifest),
                           "proofs": proofs, "compute": "running" if keep_running else "released",
                           "storage_monthly_usd": self.plan["volume_monthly_usd"],
                           "account_balance_after": self.provider.balance()}
                self._check_cancel()
                save_json(receipt_file, receipt)
                if keep_running:
                    self._publish_renderer(comfy.url, token)
                else:
                    self.store.write_settings({"renderer_mode": "runpod"})
                self.store.update_run(self.run_id, "succeeded", "complete", "RPG rendering installation is qualified.")
                completed = True
                return receipt
            except BaseException:
                self.store.update_run(self.run_id, "needs_attention", "recovery", "Installation progress is saved. Reconcile compute before continuing.")
                raise
            finally:
                if self.store.cancellation_requested(self.run_id):
                    self.finish_stop()
                elif not (completed and keep_running):
                    self.cleanup()
