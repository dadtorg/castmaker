""""""
from __future__ import annotations

import math
from pathlib import Path

from installer.managed import models
from installer.managed.orchestrator import DEFAULT_MIN_VRAM, RENDERER_BOOT_LIMIT, STOCK_POLL, Installer, InstallationError, read_json
from installer.managed.planning import NoStock, in_stock_order, with_live_cards
from installer.managed.provider import ProviderError, RunPod
from installer.managed.store import ManagedStore
from installer.runtime import data_directory
from .preflight import Row, Report, PASS, FAIL, NOTE

CONSOLE_STORAGE = "https://console.runpod.io/user/storage"

def files(settings: dict[str, str]) -> list[Row]:
    manifest = models.load_manifest("rpg")
    credentials = {"civitai": settings.get("CIVITAI_TOKEN", ""),
                   "huggingface": settings.get("HUGGINGFACE_TOKEN", "")}
    try:
        models.preflight_access(manifest, credentials)
    except models.ModelAccessError as error:
        return [Row("downloads", "Model downloads", FAIL, str(error))]
    return [Row("file." + Path(entry["path"]).name, Path(entry["path"]).name,
                NOTE if "seed" in entry else PASS,
                "Bundled with the runtime image; its checksum is verified during installation."
                if "seed" in entry else "") for entry in manifest["files"]]

def downloads(settings: dict[str, str]) -> Row:
    rows = files(settings)
    failed = [row.summary for row in rows if row.status == FAIL]
    return Row("downloads", "Model downloads", FAIL if failed else PASS,
               " ".join(failed) if failed else
               f"Download access checked for the {len(rows)} declared model files; bundled files are verified during installation.")

def _recorded_disk(store: ManagedStore, provider: RunPod) -> dict | None:
    held = store.read_settings().get("volume_id")
    if not held:
        return None
    try:
        return provider.volume(held)
    except ProviderError as error:
        if error.status == 404:
            return None
        raise


def _plan(settings: dict[str, str]):
    store = ManagedStore(data_directory(settings))
    provider = RunPod(settings.get("RUNPOD_API_KEY", ""))
    run = store.latest_run()
    saved = store.directory / "runs" / run["id"] / "plan.json" if run else None
    if saved and saved.is_file() and _recorded_disk(store, provider):
        plan = read_json(saved)
        if provider.account()["id"] != plan["account_id"]:
            raise ValueError("The saved installation belongs to another RunPod account.")
    else:
        plan = Installer(store, provider).quote()
    return store, provider, plan

def _cards_in_stock(store: ManagedStore, provider: RunPod, plan: dict) -> list[dict]:
    if not store.read_settings().get("volume_id"):
        return plan["render"]
    rows = provider.availability(plan["data_center"])
    render = with_live_cards(plan["render"], rows, min_vram=plan.get("min_vram", DEFAULT_MIN_VRAM),
                             max_hourly=plan["max_hourly"])
    return [render[index] for index in in_stock_order(render, rows)]


def _models_recorded(store: ManagedStore, manifest: dict) -> bool:
    run = store.latest_run()
    if not run:
        return False
    location = store.directory / "runs" / run["id"]
    path = location / "models.json"
    if not path.is_file() and (location / "plan.json").is_file():
        before = read_json(location / "plan.json").get("reattach_of")
        if before:
            path = store.directory / "runs" / before / "models.json"
    if not path.is_file():
        for prior in store.succeeded_runs("setup"):
            candidate = store.directory / "runs" / prior["id"] / "models.json"
            if candidate.is_file():
                path = candidate
                break
        else:
            return False
    receipt = read_json(path)
    expected = sorted([{key: row[key] for key in ("path", "bytes", "sha256")}
                       for row in manifest["files"]], key=lambda row: row["path"])
    return (receipt.get("manifest_sha256") == models.manifest_digest(manifest)
            and receipt.get("files") == expected
            and receipt.get("total_bytes") == sum(row["bytes"] for row in expected))

def _foreign_row(plan: dict) -> Row | None:
    """"""
    foreign = plan.get("foreign") or []
    if not foreign:
        return None
    parts = []
    for item in foreign:
        if item.get("kind") == "volume":
            cost = f"${item['monthly_usd']:.2f}/month" if item.get("monthly_usd") is not None else "an unknown monthly cost"
            parts.append(f"disk {item.get('id')} ({cost})")
        else:
            cost = f"${item['hourly']:.2f}/hour" if item.get("hourly") is not None else "an unknown hourly cost"
            parts.append(f"machine {item.get('id')} ({cost})")
    return Row(
        "disk.foreign", "Existing Castmaker resources", NOTE,
        "This RunPod account already has Castmaker resources this computer "
        "did not create: " + ", ".join(parts) + f". See {CONSOLE_STORAGE}.",
        "Confirm to create a separate disk, or remove the old ones in the "
        "console first.",
    )

def foreign_volume_ids(settings: dict[str, str]) -> list[str]:
    """"""
    store, _, plan = _plan(settings)
    if store.read_settings().get("volume_id"):
        return []
    return sorted(item["id"] for item in plan.get("foreign", []) if item.get("kind") == "volume")

def disk_check(settings: dict[str, str]) -> Report:
    try:
        manifest = models.load_manifest("rpg")
        store, provider, plan = _plan(settings)
        recorded = store.read_settings().get("volume_id")
        volume = _recorded_disk(store, provider)
        held = bool(volume)
        if held:
            now = Row("disk.now", "The disk", PASS,
                      f"Your {volume['size']} GB disk is ready.")
        elif recorded:
            now = Row("disk.now", "The disk", NOTE, "The recorded disk no longer exists at RunPod. Setup creates a new one and downloads the models onto it.")
        else:
            now = Row("disk.now", "The disk", NOTE, "None recorded for this installation. Setup creates a separate disk.")
        download = plan["download"]
        role = "CPU" if download["type"] == "cpu" else "GPU"
        total = sum(row["bytes"] for row in manifest["files"])
        rows = [now,
            Row("disk.what", "What goes on it", PASS,
                f"The {len(manifest['files'])} RPG model files, about {total / 1e9:.1f} GB on a {plan['volume_size_gb']} GB disk. ComfyUI runs from the renderer image."),
            Row("disk.how", "Preparation", PASS,
                f"{role} preparation at ${download['hourly']:.2f}/hour, released after verification."),
            Row("disk.after", "Retained storage", PASS,
                f"Storage is estimated at ${plan['volume_monthly_usd']:.2f}/month while retained."),
            Row("disk.stop", "If interrupted", PASS,
                "Verified files and partial downloads are kept, and setup carries on from them.")]
        foreign_row = _foreign_row(plan)
        if foreign_row is not None:
            rows.append(foreign_row)
        return Report(completed=bool(held) and _models_recorded(store, manifest), rows=rows)
    except NoStock:
        return Report(rows=[Row("disk.now", "The disk", NOTE, "None recorded for this installation. Setup creates a separate disk in a region with a GPU free.")])
    except (InstallationError, ProviderError) as error:
        return Report(rows=[Row("disk.now", "The disk", FAIL, str(error))])
    except Exception:
        return Report(rows=[Row("disk.now", "The disk", FAIL,
                                "The managed storage plan could not be verified. Recheck the RunPod connection and capacity before installation.")])

def start_quote(settings: dict[str, str]) -> dict | None:
    """"""
    try:
        store, provider, plan = _plan(settings)
        cards = _cards_in_stock(store, provider, plan)
    except Exception:  # noqa: BLE001 -- pressing start runs the full check and says why
        return None
    if not cards:
        return {"gpu": "", "hourly": 0.0}
    hourly = cards[0].get("hourly")
    quote = {"gpu": str(cards[0]["id"])}
    if isinstance(hourly, (int, float)) and not isinstance(hourly, bool) and math.isfinite(hourly):
        quote["hourly"] = float(hourly)
    return quote

def machine_check(settings: dict[str, str]) -> Report:
    try:
        store, provider, plan = _plan(settings)
        from . import managed_control
        state = managed_control.state(settings)
        completed = bool(state and state["asked"] and state["address"]
                         and _models_recorded(store, models.load_manifest("rpg")))
        running = bool(state and state.get("address") and state.get("gpu"))
        cards = [] if running else _cards_in_stock(store, provider, plan)
        card = cards[0] if cards else {}
        machine = (f"{state['gpu']} is running at ${float(state.get('hourly') or 0):.2f}/hour in {plan['data_center']}."
                   if running else
                   f"No GPU is free in {plan['data_center']} right now. Setup checks every {STOCK_POLL} seconds and rents the first one that comes free. Only the disk bills while it waits."
                   if not cards else
                   f"{card['id']}, {card['memory_gb']} GB, ${card['hourly']:.2f}/hour in {plan['data_center']}."
                   + (" Another card is tried if this one is gone." if len(cards) > 1 else ""))
        return Report(completed=completed, rows=[
            Row("machine.card", "The machine", PASS if running or cards else NOTE, machine),
            Row("machine.bills", "Spending limit", PASS,
                f"Limit for this rental: ${plan['max_total']:.2f}."),
            Row("machine.watch", "Automatic shutdown", PASS,
                "It stops itself when idle and at a fixed deadline. Closing a browser tab does not stop it right away.")])
    except NoStock:
        return Report(rows=[Row("machine.card", "The machine", NOTE,
                                f"No region has a GPU free right now. Setup checks every {STOCK_POLL} seconds and carries on when one comes free. Nothing is rented while it waits.")])
    except (InstallationError, ProviderError) as error:
        return Report(rows=[Row("machine.card", "The machine", FAIL, str(error))])
    except Exception:
        return Report(rows=[Row("machine.card", "The machine", FAIL,
                                "The rendering plan could not be verified. Recheck RunPod access and capacity.")])
