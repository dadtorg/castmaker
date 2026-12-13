""""""
from __future__ import annotations

from typing import Any

OFF = "off"
STARTING = "starting"
READY = "ready"
RENDERING = "rendering"
STOPPING = "stopping"
TROUBLE = "trouble"

KEEP_RUNNING_SHOWS_SECONDS = 300
TROUBLE_SAID_LIMIT = 300

def _spent(pod: dict[str, Any], now: float) -> float | None:
    """"""
    started = pod.get("started_at")
    hourly = pod.get("hourly")
    if not isinstance(started, (int, float)) or not isinstance(hourly, (int, float)) or not hourly:
        return None
    return round(hourly * max(0.0, now - started) / 3600, 2)

def describe(*, pod: dict[str, Any], job: dict[str, Any] | None, up: bool, set_up: bool, has_key: bool,
             local: bool, work: dict[str, Any], now: float, trouble: str = "") -> dict[str, Any]:
    """"""
    pod_id = str(pod.get("pod_id") or "")
    running_job = job if job is not None and job.get("running") else None
    failed = str(job.get("error") or "") if job is not None and not job.get("running") and job.get("failed") else ""
    renderer = bool(pod.get("address"))
    said = step_name = ""
    step = steps = 0
    began_at = files_done = files_total = None
    if pod.get("stopping"):
        state = STOPPING
    elif running_job is not None:
        state = STARTING
        said = str(running_job.get("step") or "")
        steps = int(running_job.get("steps_total") or 0)
        step = min(int(running_job.get("steps_done") or 0) + 1, steps) if steps else 0
        step_name = str(running_job.get("step_name") or "")
        began_at = running_job.get("began_at")
        files_done, files_total = running_job.get("files_done"), running_job.get("files_total")
    elif pod.get("anomaly"):
        state, said = TROUBLE, str(pod["anomaly"])
    elif pod_id and not renderer:
        state, said = TROUBLE, "A setup machine is still running and billing. Stop it, or open setup to carry on."
    elif pod_id:
        state = (RENDERING if work.get("rendering") else READY) if up else STARTING
    elif local and up:
        state = RENDERING if work.get("rendering") else READY
    elif local:
        state, said = (TROUBLE, trouble) if trouble else (OFF, "")
    elif failed:
        state, said = TROUBLE, failed
    elif has_key and not pod.get("asked"):
        state, said = TROUBLE, "RunPod did not answer, so the machine's state is unknown."
    else:
        state = OFF
    idle = pod.get("idle_release_at")
    volume = pod.get("volume") if isinstance(pod.get("volume"), dict) else None
    unknown = has_key and not pod.get("asked")
    startable = state in {OFF, TROUBLE} and not pod_id and not local and not up and not unknown
    return {
        "state": state,
        "said": said[:TROUBLE_SAID_LIMIT],
        "step": step,
        "steps": steps,
        "step_name": step_name,
        "began_at": began_at if isinstance(began_at, (int, float)) and not isinstance(began_at, bool) else None,
        "last_start_seconds": None,
        "files_done": files_done if type(files_done) is int else None,
        "files_total": files_total if type(files_total) is int else None,
        "last_finished_at": str(work.get("last_finished_at") or ""),
        "gpu": str(pod.get("gpu") or "") if pod_id else "",
        "hourly": float(pod.get("hourly") or 0.0) if pod_id else 0.0,
        "spent": _spent(pod, now) if pod_id else None,
        "idle_stop_at": idle if pod_id else None,
        "stop_for_good_at": pod.get("deadline_at") if pod_id else None,
        "keep_soon": bool(pod_id and pod.get("keep_alive") and isinstance(idle, (int, float))
                          and idle - now <= KEEP_RUNNING_SHOWS_SECONDS),
        "can_start": startable and set_up,
        "open_setup": (startable and not set_up) or (local and state in {OFF, TROUBLE}),
        "can_stop": bool(pod_id) and state != STOPPING,
        "setup_running": running_job is not None,
        "disk": {"size_gb": volume.get("size_gb"), "monthly_usd": volume.get("monthly_usd")} if volume else None,
        "foreign": list(pod.get("foreign") or []),
        "writing": int(work.get("writing") or 0),
        "rendering": int(work.get("rendering") or 0),
        "waiting": int(work.get("waiting") or 0),
        "per_minute": float(work.get("per_minute") or 0.0),
        "images": 0,
        "per_image": None,
        "run_per_image": None,
        "today": None,
        "frames": [],
        "last_run": None,
    }
