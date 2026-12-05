""""""
from __future__ import annotations

import json
import math
import re
import secrets
import time
from typing import Callable

from . import models
from .orchestrator import Installer, InstallationError, grow_drive, launch_guard, read_json, save_json
from .planning import PlanError, drive_size_for
from .provider import RunPod
from .store import ManagedStore

def _manifest(value: dict) -> tuple[dict, dict]:
    validator = models._installer()
    try:
        document = validator.validate_manifest(value)
    except validator.InstallError as error:
        raise models.ModelManifestError(str(error)) from None
    if document["module"].casefold() == "rpg":
        raise models.ModelManifestError("Use the RPG installer to change the base package.")
    return document, models.module_inventory(document)

def _files(manifest: dict) -> list[dict]:
    return sorted([{key: row[key] for key in ("path", "bytes", "sha256")}
                   for row in manifest["files"]], key=lambda row: row["path"])

def _model_receipt(receipt: dict, manifest: dict) -> None:
    expected = _files(manifest)
    if (receipt.get("manifest_sha256") != models.manifest_digest(manifest)
            or receipt.get("files") != expected
            or receipt.get("total_bytes") != sum(row["bytes"] for row in expected)):
        raise InstallationError("The saved model verification does not match its pinned manifest. Preserve the installation records.")

def qualifying_run(store: ManagedStore) -> dict | None:
    """"""
    for run in store.succeeded_runs("setup"):
        directory = store.directory / "runs" / run["id"]
        if not (directory / "models.json").is_file():
            continue
        try:
            if read_json(directory / "complete.json").get("reattach_of"):
                continue
        except InstallationError:
            continue
        return run
    return None

def _basis(store: ManagedStore, manifest: dict, inventory: dict) -> dict:
    run = qualifying_run(store)
    if not run:
        raise InstallationError("Complete and qualify the RPG installation before adding model modules.")
    directory = store.directory / "runs" / run["id"]
    complete, plan = read_json(directory / "complete.json"), read_json(directory / "plan.json")
    base = models.load_manifest("rpg")
    digest = models.manifest_digest(base)
    if (complete.get("run_id") != run["id"] or complete.get("manifest_digest") != digest
            or plan.get("manifest_digest") != digest or not complete.get("volume_id")
            or complete.get("data_center") != plan.get("data_center")):
        raise InstallationError("The qualified RPG receipt differs from the current base package. Repair RPG before adding models.")
    _model_receipt(read_json(directory / "models.json"), base)
    images = complete.get("images")
    if (not isinstance(images, dict) or images != plan.get("images")
            or not isinstance(images.get("version"), str) or not images["version"]
            or any(not isinstance(images.get(role), str) or not re.fullmatch(r"castden/comfyui@sha256:[a-f0-9]{64}", images[role])
                   for role in ("download", "renderer"))):
        raise InstallationError("The qualified image identities are missing. Repair the RPG installation record.")
    settings = store.read_settings()
    if (settings.get("account_id") != plan.get("account_id")
            or settings.get("volume_id") != complete["volume_id"]
            or settings.get("data_center_id") != complete["data_center"]):
        raise InstallationError("The configured account or drive differs from the qualified RPG installation.")
    protected = {row["path"].casefold(): row for row in base["files"]}
    approved_seeds = {(row["seed"], row["bytes"], row["sha256"]) for row in base["files"] if "seed" in row}
    added = []
    for row in manifest["files"]:
        previous = protected.get(row["path"].casefold())
        if previous and (row["sha256"] != previous["sha256"] or row["bytes"] != previous["bytes"]):
            raise models.ModelManifestError("A module model conflicts with a pinned RPG file. Use a different model filename.")
        if "seed" in row and (row["seed"], row["bytes"], row["sha256"]) not in approved_seeds:
            raise models.ModelManifestError("This module needs a seed that is not included in the qualified image.")
        if not previous:
            added.append(row)
    providers = inventory["credential_providers"]
    if "huggingface" in providers:
        raise models.ModelAccessError("Authenticated Hugging Face module downloads are not configured by this installer.")
    if "civitai" in providers and not settings.get("civitai_token"):
        raise models.ModelAccessError("Connect model-download access before installing this module.")
    
    required = sum(row["bytes"] for row in base["files"]) + sum(row["bytes"] for row in added)
    required += max((row["bytes"] for row in added), default=0) + 1024**3
    return {"run_id": run["id"], "manifest_digest": digest, "volume_id": complete["volume_id"],
            "data_center": complete["data_center"], "account_id": plan["account_id"], "images": images,
            "required_bytes": required, "settings": settings}

ORIGIN_IMAGE_VERSION = "2026.10.11.1"

def _origins(document: dict, accepted_origins, basis: dict) -> tuple[str, ...]:
    """"""
    declared = models._installer().declared_origin_hosts(document)
    if not declared:
        return ()
    accepted = set(accepted_origins or ())
    unconfirmed = sorted(declared - accepted)
    if unconfirmed:
        raise models.ModelAccessError("This module downloads from " + ", ".join(unconfirmed)
                                      + ", a host its own pack declares. Confirm that host before installing it.")
    if str(basis["images"].get("version", "")) < ORIGIN_IMAGE_VERSION:
        raise InstallationError("This module needs the current Castmaker image. Repair the drive to update it, then install the module again.")
    return tuple(sorted(declared))

def _limits(max_total: float, max_hourly: float) -> None:
    if any(type(value) not in {int, float} or not math.isfinite(value) or value <= 0 for value in (max_total, max_hourly)):
        raise PlanError("Choose positive installation and hourly spending limits.")

def _observe(store: ManagedStore, provider: RunPod, basis: dict) -> tuple[dict, dict]:
    account = provider.account()
    if account.get("id") != basis["account_id"] or store.read_settings().get("account_id") != account.get("id"):
        raise InstallationError("Reconnect the account that owns the qualified RPG drive.")
    balance = account.get("balance")
    if type(balance) not in {int, float} or not math.isfinite(balance) or balance < 2:
        raise PlanError("Add at least $2 of RunPod credit before installing a model module.")
    volume = provider.volume(basis["volume_id"])
    size = volume.get("size")
    if (volume.get("id") != basis["volume_id"] or volume.get("dataCenter") != basis["data_center"]
            or type(size) not in {int, float} or not math.isfinite(size) or size <= 0):
        raise InstallationError("The qualified drive is missing or has changed region. No replacement drive was created.")
    return account, volume

def _target_size(volume: dict, basis: dict) -> int:
    """The drive's size once this module is on it: as it is, or enlarged to hold the module's files."""
    if volume["size"] * 1e9 >= basis["required_bytes"]:
        return int(volume["size"])
    return drive_size_for(basis["required_bytes"])

class DriveGrown(InstallationError):
    """The drive was enlarged for a theme while a machine was already running on it."""

def _download(provider: RunPod, region: str, ceiling: float) -> dict:
    choices = []
    for item in provider.cpu_availability(region):
        price = item.get("price", {}).get("securePerVcpu")
        minimum = item.get("vcpu", {}).get("min", 2)
        maximum = item.get("vcpu", {}).get("max", 1024)
        if type(minimum) is not int or type(maximum) is not int or minimum < 1 or maximum < 2:
            continue
        count = 2 ** math.ceil(math.log2(max(2, minimum)))
        if count > min(maximum, 1024):
            continue
        if (item.get("availability") in {"HIGH", "MEDIUM", "LOW"} and type(price) in {int, float}
                and math.isfinite(price) and price > 0 and price * count <= ceiling):
            choices.append({"type": "cpu", "id": item["id"], "count": count, "hourly": price * count,
                            "availability": item["availability"]})
    for item in provider.availability(region):
        price = item.get("price", {}).get("secure")
        if (item.get("availability") in {"HIGH", "MEDIUM", "LOW"} and type(price) in {int, float}
                and math.isfinite(price) and 0 < price <= ceiling):
            choices.append({"type": "gpu", "id": item["id"], "count": 1, "hourly": float(price),
                            "availability": item["availability"]})
    if not choices:
        raise PlanError("No download compute is available in the qualified drive's region within these limits.")
    return min(choices, key=lambda item: (item["hourly"], item["type"] != "cpu", item["id"]))

def _matching_plan(plan: dict, manifest: dict, basis: dict) -> None:
    if (plan.get("schema") != 1 or plan.get("mode") != "model-only" or plan.get("module") != manifest["module"]
            or plan.get("manifest_digest") != models.manifest_digest(manifest)
            or plan.get("base_run_id") != basis["run_id"] or plan.get("base_manifest_digest") != basis["manifest_digest"]
            or plan.get("account_id") != basis["account_id"] or plan.get("volume_id") != basis["volume_id"]
            or plan.get("data_center") != basis["data_center"] or plan.get("images") != basis["images"]):
        raise InstallationError("The module plan differs from its manifest or qualified drive. Preserve the saved run and recheck the plan.")
    _limits(plan.get("max_total"), plan.get("max_hourly"))
    download = plan.get("download", {})
    if (download.get("type") not in {"cpu", "gpu"} or not isinstance(download.get("id"), str)
            or type(download.get("count")) is not int or download["count"] < 1
            or type(download.get("hourly")) not in {int, float} or not math.isfinite(download["hourly"])
            or not 0 < download["hourly"] <= plan["max_hourly"]
            or type(plan.get("volume_size_gb")) is not int or plan["volume_size_gb"] * 1e9 < basis["required_bytes"]
            or type(plan.get("balance")) not in {int, float} or not math.isfinite(plan["balance"])):
        raise InstallationError("The saved module compute or spending plan is invalid.")

def _finish(installer: Installer, document: dict, basis: dict, volume: dict, receipt: dict) -> dict:
    _model_receipt(receipt, document)
    installer.cleanup()
    complete = {"schema": 1, "mode": "model-only", "module": document["module"], "version": document["version"],
                "run_id": installer.run_id, "completed_at": installer.clock(), "manifest_digest": models.manifest_digest(document),
                "base_run_id": basis["run_id"], "volume_id": volume["id"], "data_center": basis["data_center"],
                "images": installer.plan["images"], "compute": "released", "catalog_activated": False,
                "render_qualified": False, "files": receipt["files"]}
    installer._check_cancel()
    save_json(installer.store.directory / "runs" / installer.run_id / "complete.json", complete)
    installer.store.update_run(installer.run_id, "succeeded", "complete", "Module model files are verified. Compute is released.")
    return complete

def module_plan(store: ManagedStore, provider: RunPod, manifest: dict, *,
                max_total: float = 8, max_hourly: float = 2, accepted_origins=()) -> dict:
    """"""
    _limits(max_total, max_hourly)
    document, inventory = _manifest(manifest)
    basis = _basis(store, document, inventory)
    hosts = _origins(document, accepted_origins, basis)
    latest = store.latest_run("module:" + document["module"])
    if latest and latest["status"] == "succeeded":
        directory = store.directory / "runs" / latest["id"]
        if models.manifest_digest(read_json(directory / "manifest.json")) == inventory["manifest_sha256"]:
            saved = read_json(directory / "plan.json")
            _matching_plan(saved, document, basis)
            return saved
    account, volume = _observe(store, provider, basis)
    if latest and latest["status"] not in {"succeeded", "cancelled"}:
        directory = store.directory / "runs" / latest["id"]
        saved = read_json(directory / "plan.json")
        if models.manifest_digest(read_json(directory / "manifest.json")) != inventory["manifest_sha256"]:
            raise InstallationError("An unfinished module run has different requirements. Preserve its manifest and reconcile it before an update.")
        _matching_plan(saved, document, basis)
        if saved["max_total"] > max_total or saved["max_hourly"] > max_hourly:
            raise InstallationError("The requested limits conflict with the saved module plan. Resume with its original limits.")
        return saved
    budget = min(float(max_total), account["balance"] - 1)
    download = _download(provider, basis["data_center"], max_hourly)
    size = _target_size(volume, basis)
    grown = {"volume_grows_from": int(volume["size"])} if size > volume["size"] else {}
    if download["hourly"] > budget:
        raise PlanError("The available download compute exceeds the module installation budget.")
    return {"schema": 1, "mode": "model-only", "module": document["module"], "version": document["version"],
            "observed_at": time.time(), "manifest_digest": inventory["manifest_sha256"], "inventory": inventory,
            "base_run_id": basis["run_id"], "base_manifest_digest": basis["manifest_digest"],
            "account_id": account["id"], "balance": account["balance"], "max_total": budget, "max_hourly": max_hourly,
            "volume_id": volume["id"], "volume_size_gb": size, "data_center": basis["data_center"],
            "volume_monthly_usd": round(size * .07, 2), "images": basis["images"], **grown,
            "download": download, "render": [], "model_bytes": inventory["bytes"], "hosts": list(hosts),
            "capacity_note": "Model files only; no new drive, rendering, custom nodes or catalog activation."}

def module_install(store: ManagedStore, provider: RunPod, manifest: dict, plan: dict,
                   emit: Callable = print, *, guard_start: Callable = launch_guard,
                   on_stage: Callable | None = None, accepted_origins=()) -> dict:
    """"""
    document, inventory = _manifest(manifest)
    seams = {"on_stage": on_stage} if on_stage is not None else {}
    installer = Installer(store, provider, emit=emit, guard_start=guard_start, **seams)
    with store.exclusive() as installer.fence:
        basis = _basis(store, document, inventory)
        hosts = _origins(document, accepted_origins, basis)
        latest = store.latest_run("module:" + document["module"])
        saved_directory = store.directory / "runs" / latest["id"] if latest else None
        if latest and latest["status"] == "succeeded":
            previous = read_json(saved_directory / "manifest.json")
            if models.manifest_digest(previous) == inventory["manifest_sha256"]:
                _model_receipt(read_json(saved_directory / "models.json"), document)
                receipt = read_json(saved_directory / "complete.json")
                if receipt.get("manifest_digest") != inventory["manifest_sha256"] or receipt.get("compute") != "released" or receipt.get("volume_id") != basis["volume_id"]:
                    raise InstallationError("The saved module completion needs reconciliation.")
                return receipt
        account, volume = _observe(store, provider, basis)
        _matching_plan(plan, document, basis)
        grows = plan.get("volume_grows_from") == volume["size"] and plan["volume_size_gb"] > volume["size"]
        if plan["volume_size_gb"] != volume["size"] and not grows:
            raise InstallationError("The drive's capacity changed after planning. Recheck the module plan before starting compute.")
        if latest and latest["status"] not in {"succeeded", "cancelled"}:
            saved = read_json(saved_directory / "plan.json")
            if (models.manifest_digest(read_json(saved_directory / "manifest.json")) != inventory["manifest_sha256"]
                    or plan["max_total"] < saved["max_total"] or plan["max_hourly"] < saved["max_hourly"]):
                raise InstallationError("The unfinished module run has different requirements or limits. Its saved plan must be preserved.")
            _matching_plan(saved, document, basis)
            installer.plan = saved
        else:
            installer.plan = json.loads(json.dumps(plan, allow_nan=False))
            installer.plan["deadline_at"] = installer.clock() + min(7200, plan["max_total"] / plan["max_hourly"] * 3600)
        saved_models = saved_directory / "models.json" if saved_directory else None
        if not (latest and latest["status"] not in {"succeeded", "cancelled"} and saved_models.exists()):
            
            models.preflight_access(document, {"civitai": basis["settings"].get("civitai_token", "")},
                                    accepted_origins=hosts)
        run = store.start_run("module:" + document["module"])
        installer.run_id = run["id"]
        directory = store.directory / "runs" / run["id"]
        if not (directory / "plan.json").exists():
            save_json(directory / "manifest.json", document)
            save_json(directory / "plan.json", installer.plan)
        if run["stage"] == "stopped":
            pending = store.cancellation_requested(run["id"])
            installer.cleanup()
            store.acknowledge_cancel(run["id"], pending, installer.fence)
        if store.cancellation_requested(run["id"]):
            installer.finish_stop()
            installer._check_cancel()
        if (directory / "models.json").exists():
            
            return _finish(installer, document, basis, volume, read_json(directory / "models.json"))
        if installer.plan["deadline_at"] <= installer.clock():
            installer.cleanup()
            spent = max(0, installer.plan["balance"] - account["balance"])
            if spent >= installer.plan["max_total"]:
                raise InstallationError("The saved module spending limit has been reached. No fresh budget was started.")
            installer.plan["epoch"] = installer.plan.get("epoch", 0) + 1
            installer.plan["deadline_at"] = installer.clock() + min(7200, (installer.plan["max_total"] - spent) / installer.plan["max_hourly"] * 3600)
            save_json(directory / "plan.json", installer.plan)
        store.write_settings({"agent_token": basis["settings"].get("agent_token") or secrets.token_urlsafe(48)})
        try:
            installer.guard_start(store, run["id"])
            installer._budget()
            if grows:
                installer._say("storage", f"Enlarging the drive from {int(volume['size'])} GB to {plan['volume_size_gb']} GB for this module.")
                volume = grow_drive(provider, volume["id"], plan["volume_size_gb"])
                store.write_settings({"volume_size_gb": plan["volume_size_gb"]})
            installer._say("download", "Starting the model-only preparation service on the qualified drive.")
            download = installer._pod("download", volume["id"])
            agent = installer._wait_agent(download)
            receipt = installer._install_models(agent, document, accepted_origins=hosts, label=f"the {document['module']} theme")
            _model_receipt(receipt, document)
            save_json(directory / "models.json", receipt)
            installer.stop(download["id"])
            
            return _finish(installer, document, basis, volume, receipt)
        except BaseException:
            store.update_run(run["id"], "needs_attention", "recovery", "Module progress is saved. Reconcile its compute before continuing.")
            if store.cancellation_requested(run["id"]):
                installer.finish_stop()
            else:
                installer.cleanup()
            raise
        finally:
            settings = store.read_settings()
            own_ids = {intent["resource_id"] for intent in store.intents(run["id"]) if intent["kind"] == "pod"}
            if settings.get("pod_id") and settings["pod_id"] in own_ids:
                store.write_settings({"pod_id": basis["settings"].get("pod_id", "")})

def pending_themes(store: ManagedStore) -> list[dict]:
    """"""
    from installer import themes
    data_root = store.directory.parent
    volume_id = store.read_settings().get("volume_id")
    if not volume_id:
        return []
    rows = []
    for gid, receipt in themes.installed(data_root)["themes"].items():
        root = themes.package_roots_for(data_root, gid, receipt["digest"])
        document, inventory = _manifest(models.load_module_manifest(root / "install.json"))
        base = {row["path"].casefold() for row in models.load_manifest("rpg")["files"]}
        if all(row["path"].casefold() in base for row in document["files"]):
            continue
        done = False
        for run in store.succeeded_runs("module:" + document["module"]):
            directory = store.directory / "runs" / run["id"]
            try:
                complete = read_json(directory / "complete.json")
            except InstallationError:
                continue
            if complete.get("manifest_digest") == inventory["manifest_sha256"] and complete.get("volume_id") == volume_id:
                done = True
                break
        if done:
            continue
        consent = receipt.get("consent") or {}
        rows.append({"id": gid, "module": document["module"], "manifest": document, "bytes": inventory["bytes"],
                     "hosts": list(consent.get("hosts") or []), "model_budget": consent.get("model_budget")})
    return rows

def live_renderer(store: ManagedStore, provider: RunPod) -> dict | None:
    """"""
    settings = store.read_settings()
    pod_id, token = settings.get("pod_id"), settings.get("agent_token")
    if not pod_id or not token or settings.get("renderer_mode") != "runpod":
        return None
    try:
        observed = provider.pod(pod_id)
    except Exception:  # noqa: BLE001 -- unreachable or absent is "no live renderer"
        return None
    if observed.get("status") != "RUNNING" or observed.get("env", {}).get("CASTDEN_ROLE", "renderer") != "renderer":
        return None
    return {"pod_id": pod_id, "token": token}

def install_on_renderer(store: ManagedStore, installer: Installer, agent, renderer: dict, manifest: dict,
                        accepted_origins=()) -> dict:
    """"""
    document, inventory = _manifest(manifest)
    basis = _basis(store, document, inventory)
    hosts = _origins(document, accepted_origins, basis)
    models.preflight_access(document, {"civitai": basis["settings"].get("civitai_token", "")}, accepted_origins=hosts)
    volume = installer.provider.volume(basis["volume_id"])
    size = _target_size(volume, basis)
    if size > volume["size"]:
        # The running machine measured the drive when it started, so it cannot use the new space.
        # The drive grows now; the files go on at the next start, which measures it again.
        grow_drive(installer.provider, basis["volume_id"], size)
        store.write_settings({"volume_size_gb": size})
        raise DriveGrown(f"The drive grew from {int(volume['size'])} GB to {size} GB to hold this theme "
                         f"(about ${size * .07:.2f} a month). Its model files go on the drive the next time the machine starts.")
    run = store.start_run("module:" + document["module"])
    installer.run_id = run["id"]
    directory = store.directory / "runs" / run["id"]
    save_json(directory / "manifest.json", document)
    save_json(directory / "plan.json", {"schema": 1, "mode": "on-renderer", "module": document["module"],
                                         "manifest_digest": inventory["manifest_sha256"], "base_run_id": basis["run_id"],
                                         "volume_id": basis["volume_id"], "images": basis["images"],
                                         "renderer": renderer["pod_id"], "hosts": list(hosts)})
    try:
        receipt = installer._install_models(agent, document, accepted_origins=hosts, label=f"the {document['module']} theme")
        _model_receipt(receipt, document)
        save_json(directory / "models.json", receipt)
        complete = {"schema": 1, "mode": "on-renderer", "module": document["module"], "version": document["version"],
                    "run_id": run["id"], "completed_at": installer.clock(), "manifest_digest": inventory["manifest_sha256"],
                    "base_run_id": basis["run_id"], "volume_id": basis["volume_id"], "data_center": basis["data_center"],
                    "images": basis["images"], "compute": "renderer", "renderer": renderer["pod_id"],
                    "catalog_activated": False, "render_qualified": False, "files": receipt["files"]}
        save_json(directory / "complete.json", complete)
        store.update_run(run["id"], "succeeded", "complete", "Theme model files are verified on the drive.")
        return complete
    except BaseException:
        store.update_run(run["id"], "needs_attention", "recovery",
                         "Theme files were not all verified. Verified and partial files stay on the drive.")
        raise

def prepare_themes(store: ManagedStore, provider: RunPod, *, installer: Installer | None = None,
                   explicit: bool = False) -> list[dict]:
    """"""
    pending = pending_themes(store)
    if not pending:
        return []
    renderer = live_renderer(store, provider)
    if renderer is None:
        return [{"id": theme["id"], "status": "waiting",
                 "message": "Its model files go on the drive the next time the renderer is rented."}
                for theme in pending]
    if installer is None:
        installer = Installer(store, provider)
    if not getattr(installer, "plan", None):
        run = store.latest_run("setup")
        installer.plan = read_json(store.directory / "runs" / run["id"] / "plan.json") if run else {}
    agent = installer.agent_factory(renderer["pod_id"], renderer["token"])
    results = []
    grown = ""
    for theme in pending:
        if grown:
            results.append({"id": theme["id"], "status": "waiting", "message": grown})
            continue
        if theme["model_budget"] is None and not explicit:
            results.append({"id": theme["id"], "status": "waiting",
                            "message": "This theme's model files wait for you to prepare them."})
            continue
        try:
            complete = install_on_renderer(store, installer, agent, renderer, theme["manifest"],
                                           accepted_origins=theme["hosts"])
            results.append({"id": theme["id"], "status": "ready", "run_id": complete["run_id"],
                            "message": "Model files are verified on the drive."})
        except DriveGrown as error:
            grown = str(error)
            results.append({"id": theme["id"], "status": "waiting", "message": grown})
        except (InstallationError, PlanError, models.ModelManifestError, models.ModelAccessError) as error:
            results.append({"id": theme["id"], "status": "needs_attention", "message": str(error)})
    return results
