""""""
from __future__ import annotations

import os
import socket
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from farm.state import names
from farm.state.facts import ALL, Verdict, ids

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

class Provider(Protocol):
    """"""

    def volumes(self) -> list[dict[str, Any]]: ...
    def machines(self) -> list[dict[str, Any]]: ...
    def balance(self) -> float: ...

@dataclass
class Observation:
    """"""

    at: float = field(default_factory=time.time)
    host: str = ""
    verdicts: dict[str, Verdict] = field(default_factory=dict)
    said: dict[str, str] = field(default_factory=dict)

    pod_id: str = ""
    pod_name: str = ""
    pod_role: str = ""
    pod_hourly: float = 0.0
    pod_gpu: str = ""
    volume_id: str = ""
    volume_gb: int = 0
    datacenter: str = ""

    elsewhere: list[dict[str, Any]] = field(default_factory=list)

    asked_provider: bool = False
    trouble: str = ""

    live: bool = True

    def verdict(self, fact_id: str) -> Verdict:
        return self.verdicts.get(fact_id, UNKNOWN)

    def evidence(self, fact_id: str) -> str:
        return self.said.get(fact_id, "")

    def note(self, fact_id: str, verdict: Verdict, said: str = "") -> None:
        self.verdicts[fact_id] = verdict
        if said:
            self.said[fact_id] = said

    def unknown_ids(self) -> tuple[str, ...]:
        return tuple(one for one in ids() if self.verdict(one) is UNKNOWN)

    def unmet(self) -> tuple[str, ...]:
        return tuple(one for one in ids() if self.verdict(one) is not TRUE)

    def complete(self) -> bool:
        """"""
        return all(self.verdict(one) is TRUE for one in ids())

def _blank(host: str) -> Observation:
    seen = Observation(host=host or socket.gethostname())
    for one in ALL:
        seen.verdicts[one.id] = UNKNOWN
    return seen

def sweep(settings: dict[str, str], *, provider: Provider | None = None,
          host: str = "", deep: bool = True) -> Observation:
    """"""
    seen = _blank(host)
    
    seen.live = provider is None
    _tier_interpreter(seen)
    _tier_filesystem(seen, settings)
    _tier_config(seen, settings)
    _tier_provider(seen, settings, provider)
    if deep and seen.verdict("M1") is TRUE:
        _tier_machine(seen, settings)
        _tier_renderer(seen, settings)
    return seen

def _verdict_of(held) -> Verdict:
    """"""
    from installer import checks

    if held.status == checks.PASS:
        return TRUE
    if held.status == checks.FAIL:
        return FALSE

    return UNKNOWN

def _tier_interpreter(seen: Observation) -> None:
    found = ".".join(str(part) for part in sys.version_info[:3])
    if sys.version_info >= (3, 11):
        seen.note("C1", TRUE, f"python {found} at {sys.executable}")
    else:
        seen.note("C1", FALSE, f"python {found} is older than 3.11")
        return

    try:
        from installer import checks

        held = checks.check_dependencies()
        seen.note("C2", _verdict_of(held), held.summary)
    except Exception as exc:  # noqa: BLE001 -- a sweep never raises
        seen.note("C2", UNKNOWN, f"the dependency check could not run: {exc}")

def _tier_filesystem(seen: Observation, settings: dict[str, str]) -> None:
    from installer import checks

    def ask(fact_id: str, fn, *args) -> None:
        try:
            held = fn(*args)
        except Exception as exc:  # noqa: BLE001
            seen.note(fact_id, UNKNOWN, f"could not be measured: {exc}")
            return
        seen.note(fact_id, _verdict_of(held), held.summary)

    _tier_node(seen)

    ask("C5", checks.check_runtime_directory, settings)
    ask("C6", checks.check_database, settings)
    ask("C7", checks.check_settings_file)

    try:
        from farm import config

        frames = Path(config.data_dir()) / "frames"
        if not frames.is_dir():
            seen.note("P1", FALSE, f"no frames directory at {frames}")
            seen.note("P2", FALSE, "no frames directory, so no frames")
        elif not os.access(frames, os.W_OK):
            seen.note("P1", FALSE, f"{frames} is not writable")
            seen.note("P2", UNKNOWN, "the directory could not be read")
        else:
            seen.note("P1", TRUE, f"writable at {frames}")

            from farm.state import receipts as _receipts
            made = [one for one in frames.iterdir()
                    if one.is_file() and not one.name.endswith(_receipts.SUFFIX)]
            seen.note("P2", TRUE if made else FALSE,
                      f"{len(made)} frame(s) in {frames}")
            _tier_frames(seen, made)
    except Exception as exc:  # noqa: BLE001
        seen.note("P1", UNKNOWN, f"the frames directory could not be read: {exc}")
        seen.note("P2", UNKNOWN, "the frames directory could not be read")

def _tier_node(seen: Observation) -> None:
    """"""
    import shutil
    import subprocess

    found = shutil.which("node")
    if not found:
        seen.note("C3", FALSE, "node is not on PATH")
        seen.note("C4", FALSE, "there is no node to build a toolchain with")
        return
    try:
        said = subprocess.run([found, "--version"], capture_output=True,
                              text=True, timeout=10).stdout.strip()
    except Exception as exc:  # noqa: BLE001
        seen.note("C3", UNKNOWN, f"node would not answer: {exc}")
        seen.note("C4", UNKNOWN, "node would not answer")
        return
    major = 0
    for part in said.lstrip("v").split("."):
        major = int(part) if part.isdigit() else 0
        break
    if major and (major in (18, 20) or major >= 22):
        seen.note("C3", TRUE, f"node {said} at {found}")
    else:
        seen.note("C3", FALSE,
                  f"node {said or 'of an unreadable version'} is outside "
                  f"18, 20 or 22 and newer")
        seen.note("C4", FALSE, "the toolchain would be built by a node this "
                               "build does not support")
        return

    from installer import checks

    web = Path(getattr(checks, "WEB", Path("web")))
    modules = web / "node_modules"
    if not modules.is_dir():
        seen.note("C4", FALSE, f"{modules} is not there")
        return

    import sys as _sys

    want = f"{_sys.platform}-{'arm64' if os.uname().machine in ('arm64', 'aarch64') else 'x64'}"
    for scope in ("@esbuild", "@rollup"):
        here = modules / scope
        if not here.is_dir():
            continue
        held = [one.name for one in here.iterdir() if not one.name.startswith(".")]
        if held and not any(want in one for one in held):
            seen.note("C4", FALSE,
                      f"{scope} holds {', '.join(held)}, which is not built "
                      f"for this computer ({want})")
            return
    vite = modules / ".bin" / "vite"
    if vite.exists() and not os.access(vite, os.X_OK):
        seen.note("C4", FALSE,
                  "the toolchain is present but not runnable -- a file-sync "
                  "client removed the executable bit")
        return
    seen.note("C4", TRUE, f"present and runnable at {modules}")

def _tier_frames(seen: Observation, made: list[Path]) -> None:
    """"""
    if not made:
        seen.note("P3", FALSE, "there is no frame to describe")
        seen.note("P4", FALSE, "there is no frame to open")
        return
    newest = max(made, key=lambda one: one.stat().st_mtime)
    from farm.state import receipts

    said = receipts.read(newest)
    if said:
        seen.note("P3", TRUE, _records(newest, said))
    else:
        _undescribed(seen, newest, receipts)
    kind, width, height = _picture(newest)
    if kind:
        seen.note("P4", TRUE, f"{newest.name} is a {kind} {width}x{height}")
    else:
        seen.note("P4", FALSE,
                  f"{newest.name} does not open as a picture -- a file of the "
                  f"right name and the wrong contents")

RECORDED = ("recipe", "prompt", "seed", "size", "pod", "image", "gpu",
            "address", "seconds")

def _records(newest: Path, said: dict) -> str:
    """"""

    named = [one for one in RECORDED
             if said.get(one) is not None and str(said[one]).strip()]
    if not named:
        return f"{newest.name} records how it was made"
    return f"{newest.name} records how it was made: {', '.join(named)}"

def _undescribed(seen: Observation, newest: Path, receipts) -> None:
    """"""
    since = receipts.recording_since(newest.parent)
    try:
        landed = newest.stat().st_mtime
    except OSError:
        landed = 0.0
    if since and landed and since <= landed:
        seen.note("P3", FALSE,
                  f"{newest.name} has no record of the recipe, prompt or "
                  f"machine that produced it, and this installation was "
                  f"already writing those records down when it was made")
        return
    seen.note("P3", UNKNOWN,
              f"{newest.name} was made before anything on this computer wrote "
              f"down how a frame was made, so there is no record beside it and "
              f"none left to recover. Nothing here can answer it and nothing "
              f"needs fixing; the next frame this build renders records its "
              f"own recipe, prompt, seed and machine")

def _picture(path: Path) -> tuple[str, int, int]:
    """"""
    try:
        raw = path.read_bytes()[:32]
    except OSError:
        return "", 0, 0
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and raw[12:16] == b"IHDR":
        return ("PNG",
                int.from_bytes(raw[16:20], "big"),
                int.from_bytes(raw[20:24], "big"))
    return "", 0, 0

def _tier_config(seen: Observation, settings: dict[str, str]) -> None:
    from installer import environment

    try:
        shadowed = environment.shadowed()
    except Exception as exc:  # noqa: BLE001
        seen.note("C8", UNKNOWN, f"the shell could not be compared: {exc}")
        shadowed = []
    else:
        if shadowed:
            seen.note("C8", FALSE,
                      f"{', '.join(shadowed)} set in the shell, which "
                      f"silently outranks the file")
        else:
            seen.note("C8", TRUE, "nothing in the shell shadows a setting")

    owner = str(settings.get("SETUP_CONFIG_HOST") or "").strip()
    if not owner or owner == seen.host:
        seen.note("C9", TRUE,
                  "this computer owns the configuration" if owner
                  else "no computer has claimed the configuration yet")
    else:
        seen.note("C9", FALSE,
                  f"{owner} owns this configuration, not {seen.host}")

    for fact_id, key in (("A1", "RUNPOD_API_KEY"), ("A5", "CIVITAI_TOKEN")):
        held = str(settings.get(key) or "").strip()
        seen.note(fact_id, TRUE if held else FALSE,
                  f"{key} is set ({len(held)} characters)" if held
                  else f"{key} is not set")

def _tier_provider(seen: Observation, settings: dict[str, str],
                   provider: Provider | None) -> None:
    if seen.verdict("A1") is not TRUE:

        for one in ("A2", "A3", "A6", "D1", "D2", "M1"):
            seen.note(one, UNKNOWN, "there is no key, so nothing was asked")
        return

    account = provider
    if account is None:
        try:
            from farm.runpod import fleet

            account = fleet._provider(settings)  # type: ignore[assignment]
        except Exception as exc:  # noqa: BLE001
            seen.trouble = str(exc)
            for one in ("A2", "A3", "A6", "D1", "D2", "M1"):
                seen.note(one, UNKNOWN, f"the provider could not be asked: {exc}")
            return

    pods = _read(seen, account, "machines",
                 ("A2", "A6", "M1"), "the machine list")
    volumes = _read(seen, account, "volumes", ("D1", "D2"), "the disk list")
    balance = _read(seen, account, "balance", ("A3",), "the balance")

    seen.asked_provider = pods is not None or volumes is not None

    if pods is not None and volumes is not None:
        seen.note("A2", TRUE, "the key reads both machines and disks")
    elif pods is None and volumes is None:
        seen.note("A2", UNKNOWN, "neither list could be read")
    else:
        seen.note("A2", FALSE,
                  "the key reads one of machines and disks but not the other, "
                  "which means it is scope-limited and will fail at the moment "
                  "it is asked to rent")

    if balance is not None:
        seen.note("A3", TRUE if balance >= 2.0 else FALSE,
                  f"${balance:.2f} on the account")

    if volumes is not None:
        _volume(seen, volumes)

    if pods is not None:
        _pods(seen, pods)

def _read(seen: Observation, account: Any, call: str,
          affects: tuple[str, ...], what: str):
    try:
        return getattr(account, call)()
    except Exception as exc:  # noqa: BLE001
        for one in affects:
            seen.note(one, UNKNOWN, f"{what} could not be read: {exc}")
        return None

def _key_body(line: str) -> str:
    parts = (line or "").strip().split()
    return parts[1] if len(parts) >= 2 else ""

def _volume(seen: Observation, volumes: list[dict[str, Any]]) -> None:
    ours = [one for one in volumes
            if str(one.get("name") or "") == names.VOLUME]
    if not ours:
        seen.note("D1", FALSE, "no disk named castden on this account")
        seen.note("D2", FALSE, "there is no disk, so no datacenter")
        return
    if len(ours) > 1:
        where = ", ".join(sorted(str(one.get("id") or "?") for one in ours))
        seen.note("D1", FALSE,
                  f"this account has more than one disk called "
                  f"{names.VOLUME} ({where}), and choosing wrong would send "
                  f"twenty gigabytes to the one nobody is using")
        seen.note("D2", UNKNOWN, "which disk is meant is not decided")
        return
    one = ours[0]
    seen.volume_id = str(one.get("id") or "")
    seen.volume_gb = int(one.get("size") or 0)
    seen.datacenter = str(one.get("dataCenterId") or one.get("dataCenter") or "")
    seen.note("D1", TRUE,
              f"{seen.volume_id}, {seen.volume_gb} GB")
    seen.note("D2", TRUE if seen.datacenter else FALSE,
              f"in {seen.datacenter}" if seen.datacenter
              else "its datacenter could not be read, which reads as "
                   "'no constraint' to the machine search and rents a card "
                   "that cannot see the disk")

def _pods(seen: Observation, pods: list[dict[str, Any]]) -> None:
    mine, elsewhere = [], []
    for one in pods:
        name = str(one.get("name") or "")
        if not names.ours(name):
            continue                      
        (mine if names.mine(name, seen.host) else elsewhere).append(one)

    seen.elsewhere = elsewhere
    seen.note("A6", TRUE if not elsewhere else FALSE,
              "no machine of ours belongs to another computer" if not elsewhere
              else "; ".join(
                  f"{one.get('name')} belongs to another of your computers "
                  f"(${one.get('costPerHr') or 0}/hr)" for one in elsewhere))

    render = [one for one in mine
              if str(one.get("name") or "") == names.pod_name("render",
                                                              seen.host)]
    if not render:
        seen.note("M1", FALSE, "no machine of ours is running")
        return
    if len(render) > 1:
        seen.note("M1", FALSE,
                  f"{len(render)} machines share our name, which is a "
                  f"reconciliation task rather than a state to render on")
        return
    one = render[0]
    seen.pod_id = str(one.get("id") or "")
    seen.pod_name = str(one.get("name") or "")
    seen.pod_role = "render"
    seen.pod_hourly = float(one.get("costPerHr") or 0.0)
    seen.pod_gpu = str((one.get("machine") or {}).get("gpuTypeId")
                       or one.get("gpuTypeId") or "")
    status = str(one.get("desiredStatus") or one.get("status") or "")
    seen.note("M1", TRUE if status.upper() == "RUNNING" else FALSE,
              f"{seen.pod_name} is {status or 'in an unreadable state'} "
              f"(${seen.pod_hourly}/hr)")
    _mount(seen, one)
    _image(seen, one)

def _mount(seen: Observation, pod: dict[str, Any]) -> None:
    """"""
    attached = ""
    for held in (pod.get("mounts") or {}).get("network") or []:
        if isinstance(held, dict) and held.get("volumeId"):
            attached = str(held["volumeId"])
            break
    if not attached:
        attached = str(pod.get("networkVolumeId") or "")
    if not attached:
        seen.note("M2", FALSE,
                  "the machine reports no disk attached; everything done on it "
                  "would be lost when it ends")
        return
    if seen.volume_id and attached != seen.volume_id:
        seen.note("M2", FALSE,
                  f"the machine has {attached} attached, not {seen.volume_id}")
        return
    seen.note("M2", TRUE, f"{attached} is attached")

def _image(seen: Observation, pod: dict[str, Any]) -> None:
    from farm.state import image

    running = str(pod.get("imageName") or "")
    if not running:
        seen.note("M3", UNKNOWN, "the machine did not say which image it runs")
    else:
        seen.note("M3", TRUE if image.matches(running) else FALSE,
                  f"running {running}" if image.matches(running)
                  else f"running {running}, not the image this build pins")
    disk = int(pod.get("containerDiskInGb") or 0)
    if not disk:
        seen.note("M8", UNKNOWN, "the machine did not say its container disk")
    else:
        seen.note("M8", TRUE if disk >= 50 else FALSE,
                  f"{disk} GB of container disk")
    gpu = seen.pod_gpu
    hourly = seen.pod_hourly
    sane = 0.0 < hourly <= 1.50
    seen.note("M4", TRUE if sane else FALSE,
              f"{gpu or 'an unnamed card'} at ${hourly}/hr" if sane
              else f"${hourly}/hr is outside what this product will pay")

def _tier_machine(seen: Observation, settings: dict[str, str]) -> None:
    """"""
    _delegate(seen, settings, "machine",
              ("D3", "D4", "D5", "D6", "M5", "M6", "M7"),
              "answered on the machine")

def _tier_renderer(seen: Observation, settings: dict[str, str]) -> None:
    _delegate(seen, settings, "renderer",
              ("R1", "R2", "R3", "R3c", "R4", "R5", "R6", "R7"),
              "answered by the renderer")

def _delegate(seen: Observation, settings: dict[str, str], module: str,
              covers: tuple[str, ...], what: str) -> None:
    """"""
    for one in covers:
        seen.note(one, UNKNOWN, f"{what}; not reached in this sweep")
    try:
        import importlib

        tier = importlib.import_module(f"farm.state.{module}")
    except Exception as exc:  # noqa: BLE001 -- a sweep never raises
        for one in covers:
            seen.note(one, UNKNOWN,
                      f"the {module} tier could not be loaded: {exc}")
        return
    reader = getattr(tier, "read", None)
    if reader is None:
        return
    if not seen.live:

        for one in covers:
            seen.note(one, UNKNOWN,
                      f"{what}; this sweep is driven by a stand-in provider "
                      f"and may not reach a real machine")
        return
    try:
        reader(seen, settings)
    except Exception as exc:  # noqa: BLE001 -- see the docstring

        seen.trouble = seen.trouble or f"the {module} tier stopped: {exc}"
