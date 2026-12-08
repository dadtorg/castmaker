"""Setup's side of using a ComfyUI the operator already runs (installer/local_comfy/adopt.py).

`assess` reads the running ComfyUI and says what it lacks; setup draws that
as rows on the Stocked stage. `fix` is the job behind "Fix it for me": it adds
the missing model files, node packs and packages, then waits for the operator
to restart ComfyUI.

The whole path sits behind a lab switch until it has rendered a real frame:
CASTDEN_LOCAL_COMFY=1 in the environment or the settings file.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from installer import environment, runtime

SWITCH = "CASTDEN_LOCAL_COMFY"
_CACHE_SECONDS = 5.0
_cache: dict[tuple, tuple[float, dict]] = {}


def enabled(settings: dict[str, str]) -> bool:
    value = os.environ.get(SWITCH) or settings.get(SWITCH, "")
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _address(settings: dict[str, str]) -> tuple[str, str]:
    from installer import checks
    url = environment.value(settings, "COMFY_URL", default=checks.DEFAULT_COMFY_URL).rstrip("/")
    return url, environment.value(settings, "COMFY_TOKEN")


def data_root(settings: dict[str, str]) -> Path:
    return Path(runtime.data_directory(settings))


def credentials(settings: dict[str, str]) -> dict[str, str]:
    return {"civitai": environment.value(settings, "CIVITAI_TOKEN"),
            "huggingface": environment.value(settings, "HUGGINGFACE_TOKEN")}


def forget() -> None:
    _cache.clear()


def assess(settings: dict[str, str]) -> dict[str, Any]:
    """{survey, evaluation, plan} for the configured ComfyUI, or {error}."""
    from installer.local_comfy import adopt

    url, token = _address(settings)
    override = settings.get("COMFY_MODELS_DIR", "")
    key = (url, token, override)
    held = _cache.get(key)
    if held is not None and time.monotonic() - held[0] < _CACHE_SECONDS:
        return held[1]
    try:
        root = data_root(settings)
        found = adopt.survey(url, token)
        evaluation = adopt.evaluate(found, adopt.cached_lock(root))
        the_plan = adopt.plan(found, evaluation, models_override=override)
        result = {"survey": found, "evaluation": evaluation, "plan": the_plan, "error": ""}
    except adopt.AdoptError as exc:
        result = {"error": str(exc), "unreachable": isinstance(exc, adopt.Unreachable)}
    except Exception as exc:  # noqa: BLE001 -- a check that cannot run says so on the screen
        result = {"error": f"Castmaker could not check this ComfyUI: {exc.__class__.__name__}: {exc}"}
    _cache[key] = (time.monotonic(), result)
    return result


def _gb(size: int) -> str:
    return f"{size / 1e9:.1f} GB"


def summary(assessed: dict[str, Any]) -> tuple[bool, str, tuple[str, ...]]:
    """(ready, one-line summary, remedy) for the Stocked stage's own check."""
    if assessed.get("error"):
        return False, assessed["error"], ()
    evaluation, the_plan = assessed["evaluation"], assessed["plan"]
    if evaluation["ready"]:
        return True, "Your ComfyUI has every node and model file the installed themes need.", ()
    if evaluation["blockers"]:
        return False, evaluation["blockers"][0], ()
    parts = []
    if evaluation["missing_files"]:
        parts.append(f"{len(evaluation['missing_files'])} model file(s), {_gb(evaluation['missing_bytes'])}")
    if evaluation["missing_packs"]:
        parts.append("the " + ", ".join(evaluation["missing_packs"]) + " nodes")
    lacking = " and ".join(parts) or "some of what the themes need"
    if the_plan["refused"]:
        return False, f"Your ComfyUI lacks {lacking}.", tuple(the_plan["refused"])
    return False, f"Your ComfyUI lacks {lacking}. Fix it for me adds them.", ()


def rows(assessed: dict[str, Any]) -> list[dict[str, object]]:
    """The detail rows under the Stocked stage in local mode."""
    from installer.local_comfy import adopt

    if assessed.get("error"):
        return []
    found, evaluation, the_plan = assessed["survey"], assessed["evaluation"], assessed["plan"]
    out: list[dict[str, object]] = []

    card = next((d for d in found["devices"] if d["type"] not in ("cpu", "")), None)
    machine = f"ComfyUI {found['version'] or 'of an unknown version'}"
    machine += f" on {card['name']}" if card else " on the processor"
    out.append(_row("local.machine", "Your ComfyUI", "ok" if not evaluation["blockers"] else "fail", machine))
    for index, text in enumerate(evaluation["warnings"]):
        out.append(_row(f"local.warning.{index}", "Note", "warn", text))
    for theme in evaluation["themes"]:
        if theme["ready"]:
            said = f"Ready: all {theme['workflows']} styles pass ComfyUI's own check."
        else:
            said = f"{theme['failed']} of {theme['workflows']} styles cannot run yet."
        out.append(_row(f"local.theme.{theme['id']}", theme["id"].upper(), "ok" if theme["ready"] else "fail", said))
    downloads = [s for s in the_plan["steps"] if s["kind"] == "model" and s["state"] == "download"]
    if downloads:
        size = sum(s["bytes"] for s in downloads)
        out.append(_row("local.models", "Model files", "warn",
                        f"Castmaker will download {len(downloads)} file(s), {_gb(size)}, into {the_plan['models_root']}.",
                        "\n".join(Path(s["target"]).name for s in downloads)))
    nodes = [s for s in the_plan["steps"] if s["kind"] == "node" and s["state"] == "install"]
    if nodes:
        out.append(_row("local.nodes", "Nodes", "warn",
                        "Castmaker will add " + ", ".join(s["name"] for s in nodes)
                        + " to ComfyUI's custom_nodes folder and their packages to ComfyUI's Python, "
                          "without changing any package already there. ComfyUI then needs a restart."))
    present = [s for s in the_plan["steps"] if s["kind"] == "node" and s["state"] == "present"]
    if present:
        out.append(_row("local.restart", "Restart", "warn",
                        "The " + ", ".join(s["name"] for s in present)
                        + " nodes are in ComfyUI's folder but not loaded. Restart ComfyUI, then check again. "
                          "If they still do not load, ComfyUI's console names the error."))
    for index, text in enumerate(the_plan["refused"]):
        out.append(_row(f"local.refused.{index}", "Cannot do", "fail", text))
    if not found["local"] and not evaluation["ready"]:
        out.append(_row("local.manual", "On that computer", "warn", "Do these steps on the computer that runs ComfyUI.",
                        "\n".join(adopt.manual_steps(evaluation))))
    return out


def _row(row_id: str, label: str, severity: str, value: str, fix: str = "") -> dict[str, object]:
    return {"id": row_id, "label": label, "severity": severity, "value": value, "fix": fix, "detail": ""}


def can_fix(assessed: dict[str, Any]) -> str:
    """Empty when Fix it for me can run, else the reason it cannot."""
    if assessed.get("error"):
        return assessed["error"]
    if assessed["evaluation"]["ready"]:
        return "Nothing is missing."
    if assessed["plan"]["refused"]:
        return assessed["plan"]["refused"][0]
    if not any(s["state"] in ("download", "install") for s in assessed["plan"]["steps"]):
        return "Nothing left to add. Restart ComfyUI, then check again."
    return ""


def fix(settings: dict[str, str], progress: Any) -> dict[str, Any]:
    """The job behind Fix it for me."""
    from installer.local_comfy import adopt

    forget()
    assessed = assess(settings)
    reason = can_fix(assessed)
    if reason:
        raise adopt.AdoptError(reason)
    url, token = _address(settings)
    progress.allow(adopt.RESTART_WAIT_SECONDS + 3600)
    try:
        receipt = adopt.apply(assessed["survey"], assessed["evaluation"], assessed["plan"],
                              data_root=data_root(settings), credentials=credentials(settings),
                              say=progress.say, token=token)
    finally:
        forget()
    return {"models": len(receipt["models"]), "nodes": len(receipt["nodes"]),
            "packages": receipt["packages"]}
