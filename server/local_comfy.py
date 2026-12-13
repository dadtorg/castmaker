"""Setup's side of using a ComfyUI the operator already runs (installer/local_comfy/adopt.py).

`assess` reads the running ComfyUI and says what it lacks; setup draws that
as rows on the Stocked stage. `fix` is the job behind "Fix it for me": it adds
the missing model files, node packs and packages, then waits for the operator
to restart ComfyUI.
"""
from __future__ import annotations

import json
import shutil
import time
import urllib.parse
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from installer import environment, runtime

_CACHE_SECONDS = 5.0
_cache: dict[tuple, tuple[float, dict]] = {}


def _address(settings: dict[str, str]) -> tuple[str, str]:
    from installer import checks
    url = environment.value(settings, "COMFY_URL", default=checks.DEFAULT_COMFY_URL).rstrip("/")
    return url, environment.value(settings, "COMFY_TOKEN")


def data_root(settings: dict[str, str]) -> Path:
    return Path(runtime.data_directory(settings))


def credentials(settings: dict[str, str]) -> dict[str, str]:
    return {"civitai": environment.value(settings, "CIVITAI_TOKEN"),
            "huggingface": environment.value(settings, "HUGGINGFACE_TOKEN")}


def _use_engine(settings: dict[str, str]) -> None:
    """The requirements check imports the engine, which a process outside the server has not configured yet."""
    import engine
    try:
        engine.runtime()
        return
    except RuntimeError:
        pass
    root = data_root(settings)
    try:
        from installer.themes import package_roots
        themes = package_roots(root)
    except Exception:  # noqa: BLE001 -- no theme registry yet means only the release theme
        themes = ()
    engine.configure(data_dir=root / "studio", packages_dir=runtime.ROOT / "packages", additional_packages_dirs=themes)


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
        _use_engine(settings)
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
    files = [{"name": Path(s["path"]).name, "folder": _folder(assessed["plan"], s["path"]),
              "bytes": s["bytes"], "path": s["path"], "done": 0}
             for s in assessed["plan"]["steps"] if s["kind"] == "model" and s["state"] == "download"]
    total = sum(f["bytes"] for f in files)
    held = {"phase": "download", "rate": 0.0, "connections": 0, "moment": "waiting"}

    def publish() -> None:
        done = sum(f["done"] for f in files)
        progress.detail(phase=held["phase"], gb_done=round(done / 1e9, 2), gb_total=round(total / 1e9, 2),
                        mbps=round(held["rate"] / 1e6, 1), connections=held["connections"],
                        moment=held["moment"], install=_install_kind(assessed["survey"]),
                        files=json.dumps([{k: f[k] for k in ("name", "folder", "bytes", "done")} for f in files]))

    def events(event: dict) -> None:
        if event.get("phase") == "restart":
            held["phase"], held["moment"] = "restart", str(event.get("moment") or "waiting")
            publish()
            return
        path = event.get("path")
        one = next((f for f in files if f["path"] == path), None)
        if one is None:
            return
        if event.get("phase") in ("verified", "verifying", "installing"):
            one["done"] = one["bytes"]
        elif "completed_bytes" in event:
            one["done"] = int(event["completed_bytes"])
        held["rate"] = float(event.get("bytes_per_second") or held["rate"] if event.get("phase") == "downloading" else 0.0)
        held["connections"] = int(event.get("connections") or 0)
        publish()

    def say(text: str) -> None:
        # A new step clears the job's detail (farm/runpod/jobs.py Progress.say): put the files back,
        # or the download screen loses its list while packages install and ComfyUI restarts.
        progress.say(text)
        publish()

    publish()
    try:
        receipt = adopt.apply(assessed["survey"], assessed["evaluation"], assessed["plan"],
                              data_root=data_root(settings), credentials=credentials(settings),
                              say=say, token=token, events=events)
    finally:
        forget()
    return {"models": len(receipt["models"]), "nodes": len(receipt["nodes"]),
            "packages": receipt["packages"]}


# ------------------------------------------------------------------ setup screens

PORTS = (8188, 8000, 8189, 8190, 8001)
KREA2_MEMORY_GB = 22.0   # what Krea 2 needs at full quality, in the GB ComfyUI reports (an L4 reports 24.1)
_FOUND_SECONDS = 5.0
_found: tuple[float, tuple, list[dict]] | None = None
_PACKAGES_SECONDS = 600.0
_packages: dict[tuple, tuple[float, dict | None]] = {}


def _install_kind(found: dict) -> str:
    """How this ComfyUI was installed, read from how it was started."""
    argv = " ".join(found.get("argv") or [])
    if any(mark in argv for mark in ("Comfy Desktop", "comfyui-electron", "ComfyUI.app", "@comfyorg")):
        return "desktop"
    if found.get("embedded_python"):
        return "portable"
    return "manual"


def discover(settings: dict[str, str]) -> list[dict]:
    """Every ComfyUI answering on this computer: the configured address first, then the usual ports."""
    global _found
    from installer.local_comfy import adopt

    configured = str(settings.get("COMFY_URL") or "").strip().rstrip("/")
    token = environment.value(settings, "COMFY_TOKEN")
    key = (configured, token)
    if _found is not None and _found[1] == key and time.monotonic() - _found[0] < _FOUND_SECONDS:
        return _found[2]
    candidates = [configured] if configured else []
    candidates += [f"http://127.0.0.1:{port}" for port in PORTS]
    out: list[dict] = []
    seen: set[str] = set()
    for url in candidates:
        if url in seen:
            continue
        seen.add(url)
        try:
            stats = adopt._request(url, "/system_stats", token if url == configured else "", 1.5)
        except adopt.AdoptError:
            continue
        system = stats.get("system") or {} if isinstance(stats, dict) else {}
        if not system.get("comfyui_version") and not stats.get("devices"):
            continue
        try:
            folders = adopt._request(url, "/internal/folder_paths", token if url == configured else "", 2.0)
        except adopt.AdoptError:
            folders = None
        devices = [d for d in stats.get("devices") or [] if isinstance(d, dict)]
        card = next((d for d in devices if str(d.get("type", "")) not in ("cpu", "")), None)
        found = {"argv": system.get("argv") or [], "embedded_python": bool(system.get("embedded_python"))}
        models = nodes = ""
        if isinstance(folders, dict):
            for name in ("checkpoints", "loras", "vae"):
                paths = folders.get(name) or []
                if not paths:
                    continue
                # ComfyUI's own paths: a Windows ComfyUI answers with backslashes whatever reads them.
                kind = PureWindowsPath if "\\" in paths[0] else PurePosixPath
                if kind(paths[0]).name == name:
                    models = str(kind(paths[0]).parent)
                    break
            nodes = str((folders.get("custom_nodes") or [""])[0])
        out.append({
            "url": url,
            "address": urllib.parse.urlsplit(url).netloc,
            "version": str(system.get("comfyui_version") or ""),
            "install": _install_kind(found),
            "python": str(system.get("python_version") or "").split(" ")[0],
            "card": _short_card(str(card.get("name", ""))) if card else "",
            "card_type": str(card.get("type", "")) if card else "cpu",
            "memory_gb": round(float(card.get("vram_total") or 0) / 1e9, 1) if card else 0.0,
            "models": models,
            "nodes": nodes,
            "local": adopt.is_local(url),
            "chosen": url == configured,
        })
    _found = (time.monotonic(), key, out)
    return out


def _short_card(name: str) -> str:
    """A device name as people say it: 'cuda:0 NVIDIA GeForce RTX 4090 : cudaMallocAsync' is 'NVIDIA GeForce RTX 4090'."""
    import re
    text = re.sub(r"^(?:cuda|mps|xpu|npu):\d+\s*", "", name).split(" : ")[0].strip()
    return "Apple graphics" if text in ("", "mps") else text


def card(assessed: dict, *, need_bytes: int) -> dict:
    """Can this ComfyUI's card run Krea 2, and is there room for the files."""
    found = assessed["survey"]
    gpu = next((d for d in found["devices"] if d["type"] not in ("cpu", "")), None)
    kind = "none" if gpu is None else "apple" if gpu["type"] == "mps" else "nvidia" if gpu["type"] == "cuda" else "other"
    memory = float(gpu["vram_gb"]) if gpu else 0.0
    free = 0.0
    root = assessed["plan"].get("models_root") or ""
    if root and found["local"]:
        probe = Path(root)
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        try:
            free = shutil.disk_usage(probe).free / 1e9
        except OSError:
            free = 0.0
    fits = kind == "apple" or memory >= KREA2_MEMORY_GB
    verdict = ("ready" if kind in ("nvidia", "other") and fits else "apple" if kind == "apple"
               else "none" if kind == "none" else "small")
    return {"name": _short_card(gpu["name"]) if gpu else "No graphics card", "kind": kind,
            "memory_gb": round(memory, 1), "need_gb": KREA2_MEMORY_GB, "verdict": verdict,
            "disk_free_gb": round(free, 1), "disk_need_gb": round(need_bytes / 1e9, 2),
            "disk_ok": free == 0.0 or free * 1e9 >= need_bytes}


def _folder(the_plan: dict, path: str) -> str:
    """The folder a file lands in, as ComfyUI's own models folder plus its subfolder."""
    root = the_plan.get("models_root") or ""
    sep = "\\" if "\\" in root else "/"
    return "models" + sep + path.split("/", 1)[0]


def _requirements(pack: dict) -> list[str] | None:
    """A node pack's requirements at its pinned commit, read without installing it."""
    from installer.local_comfy import adopt

    parts = urllib.parse.urlsplit(pack.get("repo", ""))
    if parts.netloc != "github.com":
        return None
    owner_repo = parts.path.strip("/")
    try:
        body = adopt._download(f"https://raw.githubusercontent.com/{owner_repo}/{pack['commit']}/requirements.txt", timeout=10)
    except Exception:  # noqa: BLE001 -- a pack with no list, or no network: the screen says less
        return None
    return [line.split("#", 1)[0].strip() for line in body.decode("utf-8", "replace").splitlines()
            if line.split("#", 1)[0].strip()]


def packages(assessed: dict) -> dict | None:
    """Python packages the missing node packs add, and the ones already there that stay as they are."""
    from installer.local_comfy import adopt

    missing = [s["name"] for s in assessed["plan"]["steps"] if s["kind"] == "node" and s["state"] == "install"]
    if not missing or not assessed["survey"]["local"]:
        return None
    key = (assessed["survey"]["url"], tuple(missing))
    held = _packages.get(key)
    if held is not None and time.monotonic() - held[0] < _PACKAGES_SECONDS:
        return held[1]
    result: dict | None = None
    try:
        packs = {p["name"]: p for p in adopt.node_packs()}
        wanted: list[str] = []
        for name in missing:
            pack = packs.get(name)
            if pack is None or pack["kind"] != "archive":
                continue
            listed = _requirements(pack)
            if listed is None:
                raise adopt.AdoptError("no list")
            wanted += listed
        python = adopt.listening_python(assessed["survey"]["url"])
        if python is not None:
            have = adopt._freeze(adopt.installer_for(python))
            added, kept = [], []
            for line in wanted:
                name = adopt._requirement_name(line)
                pin = have.get(name) or next((have[a] for a in adopt.SAME_MODULE.get(name, ()) if a in have), None)
                (kept if pin else added).append(pin.replace("==", " ") if pin else name)
            result = {"added": sorted(set(added)), "kept": sorted(set(kept))}
    except Exception:  # noqa: BLE001 -- the approval says packages come with the pack instead
        result = None
    _packages[key] = (time.monotonic(), result)
    return result


TOKEN_FOR = {"civitai": "CIVITAI_TOKEN", "huggingface": "HUGGINGFACE_TOKEN"}


def _auth_by_path(settings: dict[str, str]) -> dict[str, str]:
    """Which download service each model file needs a token for ("none" when it needs none)."""
    from installer.local_comfy import adopt
    try:
        lock = adopt.cached_lock(data_root(settings))
    except Exception:  # noqa: BLE001 -- no lock: the job itself names the missing token
        return {}
    return {row["path"]: str(row.get("auth") or "none") for _gid, _wf, rows in adopt._theme_rows(lock) for row in rows}


def approval(assessed: dict, settings: dict[str, str] | None = None) -> dict:
    """What Fix it for me will put in this ComfyUI, for the person to approve first."""
    the_plan, evaluation = assessed["plan"], assessed["evaluation"]
    auth = _auth_by_path(settings) if settings is not None else {}
    held = credentials(settings) if settings is not None else {}
    downloading = [s for s in the_plan["steps"] if s["kind"] == "model" and s["state"] == "download"]
    needs = sorted({auth.get(s["path"], "none") for s in downloading} - {"none"})
    needs = [service for service in needs if not held.get(service)]
    files = [{"name": Path(s["path"]).name, "folder": _folder(the_plan, s["path"]), "bytes": s["bytes"]}
             for s in the_plan["steps"] if s["kind"] == "model" and s["state"] == "download"]
    packs = [{"name": s["name"], "folder": "custom_nodes"}
             for s in the_plan["steps"] if s["kind"] == "node" and s["state"] == "install"]
    present = [s for s in the_plan["steps"] if s["kind"] == "model" and s["state"] == "present"]
    return {"files": files, "packs": packs, "packages": packages(assessed),
            "needs": [TOKEN_FOR.get(service, service) for service in needs],
            "kept": len(present), "bytes": sum(f["bytes"] for f in files),
            "restart": bool(packs) or any(s["kind"] == "node" and s["state"] == "present" for s in the_plan["steps"]),
            "refused": list(the_plan["refused"]), "ready": bool(evaluation["ready"])}


def view(settings: dict[str, str]) -> dict:
    """Everything the local setup screens draw: what answers, the card, and what Fix it for me will add."""
    found = discover(settings)
    configured = str(settings.get("COMFY_URL") or "").strip()
    out: dict[str, Any] = {"found": found, "configured": configured, "card": None, "approve": None,
                           "can_fix": "", "error": ""}
    if not configured:
        return out
    assessed = assess(settings)
    if assessed.get("error"):
        out["error"] = assessed["error"]
        return out
    out["approve"] = approval(assessed, settings)
    out["card"] = card(assessed, need_bytes=out["approve"]["bytes"])
    out["install"] = _install_kind(assessed["survey"])
    out["can_fix"] = can_fix(assessed)
    return out
