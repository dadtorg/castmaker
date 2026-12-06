""""""
from __future__ import annotations

import os
import platform
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from installer import environment
from server.build import BOOTED_AT, version as running_version

SCRUB: tuple[tuple[re.Pattern[str], str], ...] = (

    (re.compile(r"\brpa_[A-Za-z0-9_]{8,}"), "rpa_<redacted>"),
    
    (re.compile(r"\bhf_[A-Za-z0-9_]{8,}"), "hf_<redacted>"),
    
    (re.compile(r"(?i)\bBearer\s+\S+"), "Bearer <redacted>"),
    
    (re.compile(r"(?i)([?&](?:token|api_key|apikey|key)=)[^&\s\"']+"),
     r"\1<redacted>"),
    
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----",
                re.DOTALL), "<private key redacted>"),

    (re.compile(r"\b[0-9a-f]{32,}\b"), "<redacted>"),
)

def redact(text: str) -> str:
    """"""
    for pattern, replacement in SCRUB:
        text = pattern.sub(replacement, text)
    home = str(Path.home())
    if home and home != "/":
        text = text.replace(home, "~")
    return text

def _machine() -> list[str]:
    where = Path(environment.ROOT)
    try:
        usage = shutil.disk_usage(where)
        disk = (f"{usage.free // (1024 ** 3)} GB free of "
                f"{usage.total // (1024 ** 3)} GB")
    except OSError:
        disk = "unreadable"
    return [
        f"platform     {platform.system()} {platform.release()} "
        f"({platform.machine()})",
        f"python       {sys.version.split()[0]}",
        f"cpus         {os.cpu_count() or '?'}",
        f"disk         {disk}  at {where}",
    ]

def _settings(settings: dict[str, str]) -> list[str]:
    """"""
    from server import ladder

    lines: list[str] = []
    for name, layers in environment.shadowed_detail().items():
        where = " and ".join("the shell" if layer == "environment" else layer for layer in layers)
        lines.append(f"{name:<20} set in {where}, but the value saved in setup is used instead")
    if lines:
        lines.append("")
    for one in ladder.SETTINGS:
        held = settings.get(one.key, "").strip()
        if one.secret:
            state = f"set ({len(held)} characters)" if held else "not set"
        else:
            state = held or "not set"
        lines.append(f"{one.key:<20} {state}")
    return lines

def _stages(document: dict[str, Any]) -> list[str]:
    lines = []
    for stage in document.get("stages", []):
        lines.append(f"{str(stage.get('id')):<10} {str(stage.get('state')):<9} "
                     f"{str(stage.get('headline'))[:80]}")
    return lines

def _when(stamp: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(stamp)) if stamp else "a time not recorded"


def _jobs() -> list[str]:
    from farm.runpod import jobs

    lines: list[str] = []
    for kind in ("stock", "provision", "download"):
        held = jobs.read(kind)
        if held is None:
            continue
        lines.append(f"{kind:<10} {held.state:<8} step: {held.step}")
        lines.append(f"{'':<10} {held.steps_done}/{held.steps_total} rungs, "
                     f"{held.seconds:.0f}s")
        lines.append(f"{'':<10} ran at {_when(held.began_at)}, version {held.version or 'not recorded'}"
                     + (", in an earlier server process" if held.earlier else ", in this server process"))
        if held.error:
            lines.append(f"{'':<10} ERROR: {held.error}")
    return lines or ["no job is on record"]

def _calls() -> list[str]:
    """"""
    from farm.runpod import client
    from installer.managed import provider

    calls = client.RECENT + provider.RECENT
    if not calls:
        return ["nothing has been asked of RunPod in this server process"]
    return [f"{one['method']:<6} {one['path']:<38} {one['answer']:<22} "
            f"{one['ms']}ms" for one in calls]

def _pod(settings: dict[str, str]) -> list[str]:
    from server import ladder

    if not ladder.renting_automated():
        return ["renting is not available in this build"]
    from farm.runpod import fleet, managed_control
    try:
        managed = managed_control.state(settings)
        if managed is not None:
            disk = managed.get("volume") or {}
            return [
                f"pod          {managed.get('pod_id') or '(none)'} {managed.get('status') or ''}",
                f"hourly       ${managed.get('hourly') or 0.0}",
                f"volume       {disk.get('id') or '(none)'} "
                f"{disk.get('size_gb') or 0} GB in {disk.get('data_center') or '(nowhere)'}",
                f"anomaly      {managed.get('anomaly') or '(none)'}",
            ]
        machine = fleet.state(settings)
    except Exception as exc:  # noqa: BLE001 -- a report never raises
        return [f"could not be read: {exc}"]
    return [
        f"pod          {machine.pod_id or '(none)'} {machine.status}",
        f"hourly       ${machine.hourly}",
        f"volume       {machine.volume_id or '(none)'} "
        f"{machine.volume_gb} GB in {machine.datacenter or '(nowhere)'}",
        f"anomaly      {machine.anomaly or '(none)'}",
    ]

def _access(settings: dict[str, str]) -> list[str]:
    """"""
    import os

    try:
        from installer.managed.store import ManagedStore
        from installer.runtime import data_directory

        held = ManagedStore(data_directory(dict(os.environ))).read_settings()
    except Exception as exc:  # noqa: BLE001 -- a report never raises
        return [f"agent token  (could not be read: {type(exc).__name__})"]
    return [
        f"agent token  {'set' if held.get('agent_token') else 'not made yet'}",
        f"account      {held.get('account_id') or '(none)'}",
    ]

def _installation(settings: dict[str, str]) -> list[str]:
    import os

    try:
        from installer.managed.orchestrator import read_json
        from installer.managed.store import ManagedStore
        from installer.runtime import data_directory

        from farm.runpod import managed_walk

        store = ManagedStore(data_directory(dict(os.environ)))
        run = store.latest_run()
        if run is None:
            return ["no installation has started"]
        gaps = managed_walk.setup_gaps(environment.load())
        lines = [f"run          {run['status']} at {run['stage']}",
                 f"set up       {'yes' if not gaps else 'no: ' + ' '.join(managed_walk.SETUP_GAPS[gap] for gap in gaps)}"]
        if run.get("message"):
            lines.append(f"said         {str(run['message'])[:160]}")
        saved = store.directory / "runs" / run["id"] / "plan.json"
        if saved.is_file():
            plan = read_json(saved)
            cards = ", ".join(str(one.get("id")) for one in plan.get("render", []))
            lines.append(f"plan         {plan.get('data_center')}: {cards}")
        refused = [one for one in store.intents(run["id"]) if one["status"] in {"refused", "ambiguous"} and one.get("message")]
        lines.extend(f"{one['status']:<12} {one['kind']}: {str(one['message'])[:200]}" for one in refused[-6:])
        tail: list[dict[str, Any]] = []
        after = 0
        while True:
            page = store.events(run["id"], after=after, limit=200)
            for one in page["items"]:
                if tail and (tail[-1]["kind"], tail[-1]["message"]) == (one["kind"], one["message"]):
                    tail[-1] = {**one, "times": tail[-1]["times"] + 1}
                else:
                    tail.append({**one, "times": 1})
            tail = tail[-12:]
            if not page["has_more"] or not page["items"]:
                break
            after = page["next"]
        lines.extend(f"{one['kind']:<12} {str(one['message'])[:110]}"
                     + (f" (x{one['times']})" if one["times"] > 1 else "") for one in tail)
        return lines
    except Exception as exc:  # noqa: BLE001 -- a report never raises
        return [f"could not be read: {type(exc).__name__}"]

def _seconds_between(first: Any, second: Any) -> float | None:
    from datetime import datetime

    try:
        return (datetime.fromisoformat(str(second)) - datetime.fromisoformat(str(first))).total_seconds()
    except (TypeError, ValueError):
        return None


def _machine_ready_times(settings: dict[str, str]) -> list[float]:
    """"""
    try:
        from installer.managed.store import ManagedStore
        from installer.runtime import data_directory
        store = ManagedStore(data_directory(settings))
        return sorted(float(run["updated_at"]) for run in store.succeeded_runs("setup"))
    except Exception:  # noqa: BLE001 -- without the record, a wait is counted from the queue
        return []


def _machine_wait(lane: str, created: Any, started: Any, ready: list[float]) -> tuple[float | None, float]:
    """"""
    from datetime import datetime

    waited = _seconds_between(created, started)
    if waited is None or lane not in ("render", "lab") or not ready:
        return waited, 0.0
    try:
        queued_at = datetime.fromisoformat(str(created)).timestamp()
        started_at = datetime.fromisoformat(str(started)).timestamp()
    except (TypeError, ValueError):
        return waited, 0.0
    up = max((moment for moment in ready if moment <= started_at), default=None)
    if up is None or up <= queued_at:
        return waited, 0.0
    return max(0.0, started_at - up), up - queued_at


def _work(settings: dict[str, str], limit: int = 14) -> list[str]:
    import sqlite3

    from installer.runtime import data_directory

    path = data_directory(settings) / "studio" / "catalog.db"
    if not path.is_file():
        return ["nothing has been written or rendered yet"]
    try:
        connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=1)
        try:
            rows = connection.execute(
                "SELECT lane, kind, state, created_at, started_at, finished_at, error FROM jobs "
                "WHERE started_at IS NOT NULL ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        finally:
            connection.close()
    except sqlite3.Error as exc:
        return [f"could not be read: {type(exc).__name__}"]
    if not rows:
        return ["nothing has been written or rendered yet"]
    ready = _machine_ready_times(settings)
    lines = []
    for lane, kind, state, created, started, finished, error in rows:
        waited, before = _machine_wait(lane, created, started, ready)
        ran = _seconds_between(started, finished) if finished else None
        line = (f"{lane:<7} {kind:<18} {state:<8} waited "
                f"{'?' if waited is None else f'{waited:.0f}s':<6} ran {'...' if ran is None else f'{ran:.0f}s'}")
        if before:
            line += f" (queued {before / 3600:.1f} h before the machine was up)"
        lines.append(line)
        if error:
            lines.append(f"{'':<8}ERROR: {str(error)[:300]}")
    return lines


_ROUTINE = re.compile(r'^INFO:\s+\S+ - "[A-Z]+ \S+ HTTP/[\d.]+" [23]\d\d\b')


def _library_frame(line: str) -> bool:
    path = line.strip().replace("\\", "/").lower()
    return "site-packages/" in path or "/lib/python" in path or "/lib/contextlib" in path or "pythoncore-" in path


def _short_tracebacks(lines: list[str]) -> list[str]:
    """"""
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.strip() != "Traceback (most recent call last):":
            out.append(line)
            index += 1
            continue
        out.append("Traceback (library frames left out):")
        index += 1
        while index < len(lines) and (lines[index][:1] in (" ", "\t") or not lines[index].strip()):
            frame = lines[index]
            if frame.lstrip().startswith("File ") and not _library_frame(frame):
                out.append(frame)
                if index + 1 < len(lines) and not lines[index + 1].lstrip().startswith("File "):
                    code = lines[index + 1]
                    if code.strip() and set(code.strip()) - set("^~ "):
                        out.append(code)
            index += 1
    return out


def server_output(lines: int = 40) -> list[str]:
    held = os.environ.get("CASTDEN_SERVER_LOG", "").strip()
    if not held:
        return ["this server was not started by npm, so its output is only in its terminal"]
    current = Path(held)
    found: list[str] = []
    for label, path in (("the server run before this one", current.with_name("server.previous.log")),
                        ("this server run", current)):
        try:
            text = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        kept = _short_tracebacks([line for line in text if not _ROUTINE.match(line)])
        if kept:
            found += [f"--- {label}, without routine successful requests", *kept[-lines:]]
    return found or ["the server has printed nothing yet"]


def blocks(document: dict[str, Any] | None = None, *, standalone: bool = False) -> list[tuple[str, list[str]]]:
    """"""
    settings = environment.load()
    if document is None:
        from server import ladder
        from server.routes import _this_host

        document = ladder.build(settings, this_host=_this_host())

    return [
        ("CASTDEN", [f"version      {running_version()}",
                     f"host         {document.get('this_host', '?')}",
                     f"written      {_when(time.time())}",
                     ("running since (this report ran outside the server)" if standalone
                      else f"running since {_when(BOOTED_AT)}")]),
        ("THIS COMPUTER", _machine()),
        ("SETTINGS", _settings(settings)),
        ("WHERE THE SETUP GOT TO", _stages(document)),
        ("BACKGROUND WORK", _jobs()),
        ("LAST CALLS TO RUNPOD", _calls()),
        ("WHAT IS RENTED", _pod(settings)),
        ("WHAT THE INSTALLATION DID", _installation(settings)),
        ("HOW WE REACH A MACHINE", _access(settings)),
        ("WRITING AND RENDERING, NEWEST FIRST", _work(settings)),
        ("WHAT THE SERVER PRINTED LAST", server_output()),
    ]


def build(document: dict[str, Any] | None = None, *, standalone: bool = False) -> str:
    """"""
    text = "\n\n".join(
        f"{title}\n" + "\n".join(f"  {line}" for line in lines)
        for title, lines in blocks(document, standalone=standalone))

    return redact(text) + "\n"
