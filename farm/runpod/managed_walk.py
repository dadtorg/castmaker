""""""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

@dataclass(frozen=True)
class Step:
    """"""

    id: str
    saying: str
    spends: bool = False
    expect: str = ""

STEPS: tuple[Step, ...] = (
    Step("plan", "Choosing where to rent, and what it will cost", expect="Usually a few seconds."),
    Step("storage", "Making a disk that outlives the machine", expect="Usually a few seconds."),
    Step("renderer", "Starting the renderer on the disk", spends=True,
         expect="Usually a few seconds once a card is free."),
    Step("boot", "Waiting for the machine to answer", spends=True,
         expect="Usually one to three minutes. After 7 minutes setup releases the machine and tries the next card."),
    Step("models", "Checking the model files", spends=True,
         expect="Usually under two minutes. The files are already on the disk, so setup checks them and no download speed appears."),
    Step("proof", "Rendering a frame to prove it works", spends=True, expect="Usually one to three minutes."),
)

STOCK_STEPS: tuple[Step, ...] = (
    Step("plan", "Choosing where to rent, and what it will cost", expect="Usually a few seconds."),
    Step("storage", "Making a disk that outlives the machine", expect="Usually a few seconds."),
    Step("download", "Starting the machine that fills the disk", spends=True,
         expect="Usually a few seconds once a machine is free."),
    Step("boot", "Waiting for the machine to answer", spends=True, expect="Usually under two minutes."),
    Step("models", "Fetching the model files", spends=True,
         expect="Usually one to four minutes, depending on RunPod's network."),
)

BELONGS_TO: dict[str, str] = {
    "boot_phases": "boot",
    "inventory": "models",
    "repair": "models",
}

_ORDER = {step.id: index for index, step in enumerate(STEPS)}
_STOCK_ORDER = {step.id: index for index, step in enumerate(STOCK_STEPS)}
_EXPECT = {step.id: step.expect for step in STEPS}
_STOCK_EXPECT = {step.id: step.expect for step in STOCK_STEPS}

REMEMBER = ("COMFY_URL", "COMFY_TOKEN")

def remembered(report: Any) -> dict[str, str]:
    """"""
    if not isinstance(report, dict):
        return {}
    out: dict[str, str] = {}
    for key in REMEMBER:
        value = str(report.get(key) or "").strip()
        if value:
            out[key] = value
    return out

def steps() -> int:
    """"""
    return len(STEPS)

def stock_steps() -> int:
    """"""
    return len(STOCK_STEPS)

def _gigabytes(value: Any) -> float | None:
    """"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(value / 1e9, 2)

def telemetry(progress_fields: Any) -> dict[str, Any]:
    """"""

    if not isinstance(progress_fields, dict):
        return {}
    held: dict[str, Any] = _files(progress_fields)
    done = _gigabytes(progress_fields.get("overall_completed_bytes"))
    total = _gigabytes(progress_fields.get("overall_total_bytes"))
    if done is None or total is None:
        done = _gigabytes(progress_fields.get("completed_bytes"))
        total = _gigabytes(progress_fields.get("total_bytes"))
    if done is None or total is None or total <= 0:
        return held
    held.update(gb_done=done, gb_total=total)
    rate = progress_fields.get("bytes_per_second")
    if isinstance(rate, (int, float)) and not isinstance(rate, bool):
        held["mbps"] = round(rate / 1e6, 1)
    links = progress_fields.get("connections")
    if isinstance(links, int) and not isinstance(links, bool):
        held["connections"] = links
    return held

FILE_DONE_PHASES = ("verified", "checked")

def _files(progress_fields: dict[str, Any]) -> dict[str, Any]:
    """"""
    index, count = progress_fields.get("file_index"), progress_fields.get("file_count")
    if type(count) is not int or count <= 0:
        return {}
    if progress_fields.get("phase") == "complete":
        return {"files_done": count, "files_total": count}
    if type(index) is not int or index < 0:
        return {}
    done = index if progress_fields.get("phase") in FILE_DONE_PHASES else index - 1
    return {"files_done": max(0, min(done, count)), "files_total": count}

def start_estimate(settings: dict[str, str]) -> float | None:
    """"""
    from installer.managed.store import ManagedStore
    from installer.runtime import data_directory
    from installer.managed.orchestrator import read_json
    try:
        store = ManagedStore(data_directory(settings))
        seconds = []
        for run in store.succeeded_runs("setup")[:ESTIMATE_RUNS * 3]:
            receipt = store.directory / "runs" / run["id"] / "complete.json"
            if not receipt.is_file() or "reattach_of" not in read_json(receipt):
                continue
            took = float(run["updated_at"]) - float(run["created_at"])
            if 0 < took < ESTIMATE_LONGEST:
                seconds.append(took)
            if len(seconds) == ESTIMATE_RUNS:
                break
    except Exception:  # noqa: BLE001 -- no estimate is better than a wrong one
        return None
    return round(sum(seconds) / len(seconds)) if seconds else None

ESTIMATE_RUNS = 5
ESTIMATE_LONGEST = 3600

class _Publisher:
    """"""

    def __init__(self, progress: Any, *, limit: int, order: dict[str, int] | None = None) -> None:
        self._progress = progress
        self._limit = limit
        self._order = order if order is not None else _ORDER
        self._expect = _STOCK_EXPECT if order is _STOCK_ORDER else _EXPECT
        self._at = -1

    def __call__(self, stage: str, message: str, data: dict[str, Any]) -> None:
        rung = BELONGS_TO.get(stage, stage)
        index = self._order.get(rung)
        if index is None:

            self._progress.say(message)
            return
        self.reach(index, message)
        extra: dict[str, Any] = {}
        if index <= self._limit - 1 and self._expect.get(rung):
            extra["expect"] = self._expect[rung]
        if rung == "models":
            extra.update(telemetry(data.get("progress", {})))
        waiting = data.get("waiting")
        if isinstance(waiting, dict):
            extra.update(checks=waiting["checks"], check_every=waiting["every"], waits_up_to=waiting["limit"])
        if extra:
            self._progress.detail(**extra)

    def reach(self, index: int, message: str) -> None:
        """"""
        if index > self._limit - 1:
            return
        self._progress.say(message)
        while self._at < index:
            self._at += 1
            if self._at > 0:
                self._progress.finished_step()

    def close(self) -> None:
        """"""
        while self._at < self._limit - 1:
            self._at += 1
            self._progress.finished_step()

def _installer(settings: dict[str, str], progress: Any, *, limit: int,
               provider: Any = None, store: Any = None, order: dict[str, int] | None = None, **seams: Any):
    """"""
    from installer.managed.orchestrator import Installer, InstallationError
    from installer.managed.provider import RunPod
    from installer.managed.store import ManagedStore
    from installer.runtime import data_directory

    if provider is None:
        key = (settings.get("RUNPOD_API_KEY") or "").strip()
        if not key:

            raise InstallationError(
                "Connect a RunPod account before starting paid compute.")
        provider = RunPod(key)
    else:
        key = (settings.get("RUNPOD_API_KEY") or "").strip()
    if store is None:

        store = ManagedStore.initialize(data_directory(settings))
    account = provider.account()
    held = store.read_settings().get("account_id")
    if held not in (None, "", account["id"]):
        raise InstallationError(
            "This installation belongs to a different RunPod account.")
    remember: dict[str, Any] = {"account_id": account["id"]}
    if key:
        remember["runpod_api_key"] = key
    token = (settings.get("CIVITAI_TOKEN") or "").strip()
    if token:
        remember["civitai_token"] = token
    store.write_settings(remember)
    publish = _Publisher(progress, limit=limit, order=order)
    installer = Installer(store, provider, emit=lambda _sentence: None,
                          on_stage=publish, **seams)
    floor = (settings.get("CASTDEN_MIN_VRAM") or "").strip()
    if floor:
        if not floor.isdigit() or not 8 <= int(floor) <= 192:
            raise InstallationError("CASTDEN_MIN_VRAM must be a whole number of gigabytes between 8 and 192.")
        installer.min_vram = int(floor)
    return installer, publish

def theme_telemetry(progress_fields: Any) -> dict[str, Any]:
    """"""
    held = telemetry(progress_fields)
    if not isinstance(progress_fields, dict):
        return held
    path = progress_fields.get("path")
    if isinstance(path, str) and path:
        held["file"] = path.rsplit("/", 1)[-1]
    for name in ("file_index", "file_count"):
        value = progress_fields.get(name)
        if isinstance(value, int) and not isinstance(value, bool):
            held[name] = value
    phase = progress_fields.get("phase")
    if isinstance(phase, str) and phase:
        held["phase"] = phase
    return held

def theme_room(store: Any) -> str:
    """"""
    from installer.managed import models
    from installer.managed.modules import pending_themes

    base = {row["path"].casefold(): row["bytes"] for row in models.load_manifest("rpg")["files"]}
    held = sum(base.values())
    needed = 0
    for theme in pending_themes(store):
        for row in theme["manifest"]["files"]:
            if row["path"].casefold() not in base:
                needed += row["bytes"]
    size = store.read_settings().get("volume_size_gb")
    of = f" of the {size} GB drive" if isinstance(size, (int, float)) and not isinstance(size, bool) else ""
    return (f"Checking room on the drive: RPG holds {held / 1e9:.1f} GB{of}, "
            f"the new theme adds {needed / 1e9:.1f} GB of files it does not share with RPG.")

THEME_STEPS = 4

def _themes(installer: Any, progress: Any, *, explicit: bool = False) -> list[dict[str, Any]]:
    """"""
    from installer.managed.modules import prepare_themes

    def staged(_stage: str, message: str, data: dict[str, Any]) -> None:
        progress.say(message)
        held = theme_telemetry(data.get("progress", {}))
        if held:
            progress.detail(**held)

    installer.on_stage = staged
    results = prepare_themes(installer.store, installer.provider, installer=installer, explicit=explicit)
    for row in results:
        progress.say(f"Theme {row['id']}: {row['message']}")
    return results

def run(settings: dict[str, str], progress: Any, *,
        acknowledge_foreign: list[str] | None = None, **seams: Any) -> dict[str, Any]:
    """"""
    installer, publish = _installer(settings, progress, limit=len(STEPS),
                                    **seams)
    publish.reach(_ORDER["plan"], STEPS[0].saying)
    receipt = installer.install(keep_running=True, acknowledge_foreign=acknowledge_foreign)
    publish.close()
    themes = _themes(installer, progress)
    return {"COMFY_URL": installer.store.read_settings().get("comfy_url", ""),
            "COMFY_TOKEN": installer.store.read_settings().get("comfy_token", ""),
            "volume_id": receipt.get("volume_id", ""), "themes": themes}

def prepare(settings: dict[str, str], progress: Any, **seams: Any) -> dict[str, Any]:
    """"""
    installer, publish = _installer(settings, progress, limit=1, **seams)
    themes = _themes(installer, progress, explicit=True)
    publish.close()
    return {"themes": themes}

def _disk_is_full(installer: Any) -> bool:
    from installer.managed import models
    from .managed_preflight import _models_recorded, _recorded_disk
    store = installer.store
    return bool(_recorded_disk(store, installer.provider)) and _models_recorded(store, models.load_manifest("rpg"))


SETUP_GAPS = {
    "disk": "This computer has no record of its disk.",
    "qualified": "No setup has finished on this computer yet.",
    "models": "The disk's model files are not recorded as complete.",
    "unreadable": "The setup record could not be read.",
}

def setup_gaps(settings: dict[str, str]) -> list[str]:
    """"""
    from installer.managed import models
    from installer.managed.store import ManagedStore
    from installer.runtime import data_directory
    from .managed_preflight import _models_recorded
    try:
        store = ManagedStore(data_directory(settings))
        gaps = []
        if not store.read_settings().get("volume_id"):
            gaps.append("disk")
        if store.latest_succeeded_run("setup") is None:
            gaps.append("qualified")
        if not _models_recorded(store, models.load_manifest("rpg")):
            gaps.append("models")
        return gaps
    except Exception:  # noqa: BLE001 -- unknowable takes the whole path, which handles every case
        return ["unreadable"]

def already_set_up(settings: dict[str, str]) -> bool:
    """"""
    return not setup_gaps(settings)

def stock(settings: dict[str, str], progress: Any, *,
          acknowledge_foreign: list[str] | None = None, **seams: Any) -> dict[str, Any]:
    """"""
    installer, publish = _installer(settings, progress, limit=stock_steps(),
                                    order=_STOCK_ORDER, **seams)
    publish.reach(_STOCK_ORDER["plan"], STOCK_STEPS[0].saying)
    if _disk_is_full(installer):
        publish.close()
        return {}
    installer.install(keep_running=False, stop_after="models", acknowledge_foreign=acknowledge_foreign)
    publish.close()
    return {}

def start_auto_prepare(settings: dict[str, str], after: Any = None, proof: Any = None) -> bool:
    """"""
    try:
        if not (settings.get("RUNPOD_API_KEY") or "").strip():
            return False
        from installer.managed.modules import live_renderer, pending_themes, qualifying_run
        from installer.managed.provider import RunPod
        from installer.managed.store import ManagedStore
        from installer.runtime import data_directory
        from farm.runpod import jobs

        store = ManagedStore(data_directory(settings))
        if qualifying_run(store) is None:
            return False
        if not any(row["model_budget"] is not None for row in pending_themes(store)):
            return False
        if live_renderer(store, RunPod(settings["RUNPOD_API_KEY"].strip())) is None:
            return False

        def work(progress: Any) -> dict[str, Any]:
            installer, _publish = _installer(settings, progress, limit=1)
            progress.say(theme_room(installer.store))
            progress.finished_step()
            progress.say("Checking the files already on the disk and downloading any that are missing.")
            themes = _themes(installer, progress)
            progress.finished_step()
            failed = [row for row in themes if row.get("status") != "ready"]
            if failed:
                raise RuntimeError("; ".join(f"{row['id']}: {row['message']}" for row in failed))
            progress.say("The renderer is checking it can load every file.")
            loaded = after() if after is not None else {}
            progress.finished_step()
            progress.say("Rendering the theme's test frame.")
            frames = proof([row["id"] for row in themes]) if proof is not None else {}
            progress.finished_step()
            return {"themes": themes, "loaded": loaded, "frames": frames}

        jobs.start("themes", work, steps=THEME_STEPS)
        return True
    except Exception:  # noqa: BLE001 -- see docstring: never the reason a caller fails
        return False
