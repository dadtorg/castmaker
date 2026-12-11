"""Use a ComfyUI the operator already runs, the way Castmaker runs a rented one.

Castmaker reads the running ComfyUI over its own API (`/system_stats`,
`/object_info`, `/internal/folder_paths`), says what it lacks for every
installed theme, and adds what it lacks:

- model files go into the folders that ComfyUI itself reports, under the same
  names a rented renderer uses, so every graph is byte-identical. A file that
  already exists under that name with other bytes is never touched: it is
  reported as a conflict.
- node packs go into its `custom_nodes` folder at the exact revisions the
  rented image pins (infra/runpod/renderer-spec.json).
- their pip requirements go into the Python that runs that ComfyUI, with every
  package already installed there pinned at its current version, so nothing
  the operator has is upgraded or removed.

New model files need no restart: ComfyUI rereads a model folder when its
modification time changes. New nodes need one. Castmaker cannot restart a
ComfyUI it did not start, so it asks the operator and watches the API until
the nodes appear.

Files are written only when ComfyUI runs on this computer. For a ComfyUI on
another computer, `manual_steps` lists the same work as commands.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "infra" / "runpod" / "renderer-spec.json"

MIN_VERSION = (0, 26, 0)
MIN_VERSION_TEXT = "v0.26.0"
LOOPBACK = {"127.0.0.1", "localhost", "::1", "[::1]"}
RECEIPT_NAME = "local-comfy-receipt.json"
RESTART_WAIT_SECONDS = 30 * 60
VRAM_TIGHT_GB = 24

# Which loader input lists the files of each model folder.
LOADER_FOR = {
    "diffusion_models": ("UNETLoader", "unet_name"),
    "text_encoders": ("CLIPLoader", "clip_name"),
    "vae": ("VAELoader", "vae_name"),
    "loras": ("LoraLoaderModelOnly", "lora_name"),
}
# Older names ComfyUI keeps for the same folders.
FOLDER_ALIASES = {"diffusion_models": ("diffusion_models", "unet"),
                  "text_encoders": ("text_encoders", "clip")}

# A requirement already met by another distribution that installs the same module.
SAME_MODULE = {
    "opencv-python-headless": ("opencv-python", "opencv-contrib-python",
                               "opencv-contrib-python-headless", "opencv-python-headless"),
}

WEBSOCKET_FILE = "websocket_image_save.py"
WEBSOCKET_SHA256 = "3727e903705dba69924c390775a0d6aedfeb717400800e08793fcb77a8c331da"


class AdoptError(RuntimeError):
    """A step that could not run. The message is written for the operator."""


class Unreachable(AdoptError):
    """ComfyUI did not answer at the address."""


# --------------------------------------------------------------------------- API

def _request(url: str, path: str, token: str, timeout: float) -> Any:
    request = urllib.request.Request(url.rstrip("/") + path, headers={"User-Agent": "castmaker-local/1"})
    if token:
        request.add_header("Authorization", "Bearer " + token)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise AdoptError("ComfyUI refused the request. Check the token in the renderer settings.") from None
        raise AdoptError(f"ComfyUI answered {path} with HTTP {exc.code}.") from None
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise Unreachable(f"ComfyUI does not answer at {url}. Start it, or check the address.") from exc
    except ValueError:
        raise AdoptError(f"ComfyUI answered {path} with something that is not JSON.") from None


def is_local(url: str) -> bool:
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host in LOOPBACK


def parse_version(text: str) -> tuple[int, ...] | None:
    found = re.match(r"v?(\d+)\.(\d+)\.(\d+)", str(text or "").strip())
    return tuple(int(part) for part in found.groups()) if found else None


def survey(url: str, token: str = "", *, timeout: float = 8.0) -> dict:
    """What the running ComfyUI says about itself. Raises Unreachable."""
    stats = _request(url, "/system_stats", token, timeout)
    info = _request(url, "/object_info", token, max(timeout, 30.0))
    try:
        folders = _request(url, "/internal/folder_paths", token, timeout)
        if not isinstance(folders, dict):
            folders = None
    except AdoptError:
        folders = None   # an internal route: absent on some versions
    system = stats.get("system") or {}
    devices = [{"name": str(d.get("name", "")), "type": str(d.get("type", "")),
                "vram_gb": round(float(d.get("vram_total") or 0) / 1e9, 1)}
               for d in stats.get("devices") or [] if isinstance(d, dict)]
    return {
        "url": url.rstrip("/"),
        "local": is_local(url),
        "version": str(system.get("comfyui_version") or ""),
        "os": str(system.get("os") or ""),
        "python_version": str(system.get("python_version") or ""),
        "embedded_python": bool(system.get("embedded_python")),
        "argv": [str(a) for a in system.get("argv") or []],
        "devices": devices,
        "info": info if isinstance(info, dict) else {},
        "folders": folders,
    }


# ------------------------------------------------------------------ requirements

def node_packs() -> list[dict]:
    """The node packs the rented image installs, with the classes each provides."""
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    packs = []
    for row in spec["custom_nodes"]:
        provides = list(row.get("provides") or [])
        if not provides:
            continue   # ComfyUI-Login only guards a rented machine
        if row["name"] == WEBSOCKET_FILE:
            commit = spec["comfyui"]["commit"]
            packs.append({"name": WEBSOCKET_FILE, "provides": provides, "kind": "file",
                          "url": f"https://raw.githubusercontent.com/comfyanonymous/ComfyUI/{commit}/custom_nodes/{WEBSOCKET_FILE}",
                          "sha256": WEBSOCKET_SHA256})
        else:
            repo = row["repo"].rstrip("/").removesuffix(".git")
            packs.append({"name": row["name"], "provides": provides, "kind": "archive",
                          "commit": row["commit"], "repo": repo,
                          "url": f"{repo}/archive/{row['commit']}.tar.gz"})
    return packs


def load_lock(data_root: Path | None) -> dict:
    """The release lock plus every installed theme, as the preparation helper builds it."""
    from .contracts import build_local_lock, build_lock
    base = build_lock(ROOT / "packages" / "rpg")
    rows = []
    if data_root is not None:
        try:
            from installer import themes
            for gid, receipt in themes.installed(data_root)["themes"].items():
                rows.append({"id": gid, "root": themes.package_roots_for(data_root, gid, receipt["digest"]),
                             "hosts": (receipt.get("consent") or {}).get("hosts") or []})
        except Exception:  # noqa: BLE001 -- no theme registry yet means only the release theme
            rows = []
    return build_local_lock(base, rows) if rows else base


_LOCK_CACHE: dict[str, tuple[float, dict]] = {}


def cached_lock(data_root: Path | None, *, seconds: float = 120.0) -> dict:
    key = str(data_root)
    held = _LOCK_CACHE.get(key)
    if held is not None and time.monotonic() - held[0] < seconds:
        return held[1]
    lock = load_lock(data_root)
    _LOCK_CACHE[key] = (time.monotonic(), lock)
    return lock


def _theme_rows(lock: dict) -> list[tuple[str, list[dict], list[dict]]]:
    """(theme id, its workflows, its model files) for every theme in a lock."""
    if lock.get("schema") == 2:
        base = lock["base"]
        out = [(base["theme"]["id"], base["workflows"], base["models"]["files"])]
        out += [(row["id"], row["workflows"], row["models"]["files"]) for row in lock["themes"]]
        return out
    return [(lock["theme"]["id"], lock["workflows"], lock["models"]["files"])]


def _listed(info: dict, node: str, field: str) -> set[str]:
    try:
        spec = info[node]["input"]
        value = (spec.get("required") or {}).get(field) or (spec.get("optional") or {}).get(field)
        names = value[0]
        if isinstance(names, list):
            return {str(n) for n in names}
        if isinstance(value, list) and len(value) > 1 and isinstance(value[1], dict):
            return {str(n) for n in value[1].get("options") or []}   # COMBO spelled as a type
    except (KeyError, IndexError, TypeError, AttributeError):
        pass
    return set()


def _all_listed(info: dict) -> set[str]:
    names: set[str] = set()
    for node, field in LOADER_FOR.values():
        names |= _listed(info, node, field)
    return names


# -------------------------------------------------------------------- evaluation

def evaluate(found: dict, lock: dict) -> dict:
    """Say, per theme, whether this ComfyUI can render it, and what it lacks."""
    from engine.rendering.requirements import readiness_problems

    info = found["info"]
    present = set(info)
    packs = node_packs()
    blockers: list[str] = []
    warnings: list[str] = []

    version = parse_version(found["version"])
    if version is None:
        warnings.append("ComfyUI did not report its version, so Castmaker cannot tell whether it is recent enough.")
    elif version < MIN_VERSION:
        blockers.append(f"This ComfyUI is {found['version']}. Krea 2 needs {MIN_VERSION_TEXT} or later. Update ComfyUI, then check again.")

    gpu = [d for d in found["devices"] if d["type"] not in ("cpu", "")]
    if not gpu:
        warnings.append("No graphics card is in use. ComfyUI renders on the processor, which takes many minutes a frame.")
    else:
        card = gpu[0]
        if card["type"] == "mps":
            warnings.append("This is an Apple graphics chip. Frames render slowly, and they will not match a rented machine's pixel for pixel.")
        elif card["vram_gb"] and card["vram_gb"] < VRAM_TIGHT_GB:
            warnings.append(f"{card['name']} has {card['vram_gb']:g} GB of memory. Krea 2 is tested on 24 GB; with less, ComfyUI moves weights in and out, which is slower and may run out of memory.")

    themes = []
    missing_classes: set[str] = set()
    missing_files: dict[str, dict] = {}
    skipped: list[str] = []
    for gid, workflows, files in _theme_rows(lock):
        failed = 0
        for row in workflows:
            graph = row["graph"]
            missing_classes |= {node.get("class_type") for node in graph.values()
                                if node.get("class_type") not in present}
            if readiness_problems(graph, info):
                failed += 1
        theme_missing = []
        for entry in files:
            folder, name = entry["path"].split("/", 1)
            node_field = LOADER_FOR.get(folder)
            listed = _listed(info, *node_field) if node_field else _all_listed(info)
            if name in listed:
                continue
            if entry.get("seed") and not entry.get("url") and not entry.get("mirrors"):
                skipped.append(entry["path"])
                continue
            theme_missing.append(entry["path"])
            missing_files.setdefault(entry["path"], entry)
        themes.append({"id": gid, "workflows": len(workflows), "failed": failed,
                       "ready": failed == 0, "missing_files": theme_missing})

    missing_classes.discard(None)
    by_class = {cls: pack for pack in packs for cls in pack["provides"]}
    missing_packs = sorted({by_class[c]["name"] for c in missing_classes if c in by_class})
    unknown = sorted(c for c in missing_classes if c not in by_class)
    if unknown:
        blockers.append("These nodes are missing and Castmaker does not know which pack provides them: "
                        + ", ".join(unknown) + ". Update ComfyUI, then check again.")

    return {
        "ready": not blockers and all(t["ready"] for t in themes),
        "version": found["version"],
        "devices": found["devices"],
        "local": found["local"],
        "themes": themes,
        "missing_packs": missing_packs,
        "missing_files": [{k: e[k] for k in ("path", "bytes", "sha256")} for e in missing_files.values()],
        "missing_bytes": sum(e["bytes"] for e in missing_files.values()),
        "skipped": skipped,
        "blockers": blockers,
        "warnings": warnings,
    }


# --------------------------------------------------------------------- folders

def models_root(found: dict, override: str = "") -> Path:
    """The models folder ComfyUI reads by default, from its own answer."""
    if override.strip():
        return Path(override.strip()).expanduser()
    folders = found.get("folders") or {}
    for key in ("checkpoints", "loras", "vae"):
        paths = folders.get(key) or []
        if paths:
            first = Path(paths[0])
            if first.name == key:
                return first.parent
    raise AdoptError("ComfyUI did not say where its model folders are. Type the models folder in Models directory, then check again.")


def custom_nodes_dir(found: dict, models: Path) -> Path:
    folders = found.get("folders") or {}
    paths = folders.get("custom_nodes") or []
    if paths:
        return Path(paths[0])
    candidate = models.parent / "custom_nodes"
    if candidate.is_dir():
        return candidate
    raise AdoptError("ComfyUI did not say where its custom_nodes folder is.")


def _check_folder(found: dict, root: Path, folder: str) -> None:
    """Refuse a target ComfyUI would not read from."""
    folders = found.get("folders")
    if not folders:
        return
    target = (root / folder).resolve()
    for alias in FOLDER_ALIASES.get(folder, (folder,)):
        if any(Path(p).resolve() == target for p in folders.get(alias) or []):
            return
    raise AdoptError(f"ComfyUI does not read {folder} files from {root / folder}. Set Models directory to the folder it does read.")


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------- python

def _run(argv: list[str], *, timeout: float = 900, cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items()
           if not any(t in k.upper() for t in ("TOKEN", "API_KEY", "PASSWORD", "SECRET")) and not k.startswith("PIP_")}
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AdoptError(f"{Path(argv[0]).name} could not run: {exc.__class__.__name__}.") from None


_SITE = re.compile(r"^(.*?)[\\/](?:lib[\\/]python\d+\.\d+|Lib)[\\/]site-packages[\\/]torch[\\/]", re.IGNORECASE)


def _loaded_files(port: int) -> list[str]:
    """Paths of the files the process listening on the port has loaded."""
    system = platform.system()
    if system in ("Darwin", "Linux") and shutil.which("lsof"):
        pids = _run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"], timeout=10).stdout.split()
        if not pids:
            return []
        if system == "Linux" and Path(f"/proc/{pids[0]}/maps").exists():
            return [line.split()[-1] for line in Path(f"/proc/{pids[0]}/maps").read_text().splitlines()
                    if len(line.split()) >= 6]
        listed = _run(["lsof", "-nP", "-p", pids[0], "-Fn"], timeout=20).stdout.splitlines()
        return [line[1:] for line in listed if line.startswith("n")]
    if system == "Windows":
        query = ("$p=(Get-NetTCPConnection -State Listen -LocalPort " + str(port)
                 + " -ErrorAction Stop | Select-Object -First 1).OwningProcess; "
                   "(Get-Process -Id $p).Modules | ForEach-Object { $_.FileName }")
        return _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query], timeout=30).stdout.splitlines()
    return []


def environment_prefix(url: str) -> Path | None:
    """The Python environment ComfyUI runs in: the folder its loaded torch sits under.

    The executable a process reports is no guide: a virtual environment's
    python is a link to, or on Windows a launcher for, the base interpreter,
    so the listening process shows the base one. The torch libraries it has
    loaded live in the environment's own site-packages.
    """
    port = urllib.parse.urlsplit(url).port or 8188
    try:
        for path in _loaded_files(port):
            found = _SITE.match(path.strip())
            if found:
                return Path(found.group(1))
    except (AdoptError, OSError):
        return None
    return None


def listening_python(url: str) -> Path | None:
    """The interpreter of ComfyUI's own environment, confirmed by its sys.prefix."""
    prefix = environment_prefix(url)
    if prefix is None:
        return None
    for candidate in (prefix / "bin" / "python", prefix / "bin" / "python3",
                      prefix / "Scripts" / "python.exe", prefix / "python.exe"):
        if not candidate.is_file():
            continue
        said = _run([str(candidate), "-c", "import sys; print(sys.prefix)"], timeout=60)
        if said.returncode == 0 and Path(said.stdout.strip()).resolve() == prefix.resolve():
            return candidate
    return None


def installer_for(python: Path) -> list[str]:
    """The command prefix that installs into this Python: its pip, or uv when it has none."""
    if _run([str(python), "-m", "pip", "--version"], timeout=60).returncode == 0:
        return [str(python), "-m", "pip"]
    candidates = [shutil.which("uv") or "",
                  "/Applications/ComfyUI.app/Contents/Resources/uv/macos/uv",
                  str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/@comfyorgcomfyui-electron/resources/uv/win/uv.exe")]
    for uv in candidates:
        if uv and Path(uv).is_file():
            return [uv, "pip", "--python", str(python)]   # marker: uv form
    raise AdoptError("The Python that runs ComfyUI has no pip, and uv was not found.")


def _pip(prefix: list[str], *args: str) -> list[str]:
    if prefix[1:2] == ["pip"] and "--python" in prefix:   # uv pip <cmd> --python X
        return [prefix[0], "pip", args[0], "--python", prefix[3], *args[1:]]
    return [*prefix, *args]


def _freeze(prefix: list[str]) -> dict[str, str]:
    """name -> name==version for every package in the environment.

    `pip list --format=freeze`, never `pip freeze`: Windows Portable installs its packages
    from wheel files, and `pip freeze` prints those as `torch @ file:///...`, which has no
    `==` (seen on ComfyUI Portable v0.48.0, 2026-12-11). Read that way, the Python that
    runs ComfyUI looked like one without torch and every Fix it for me stopped.
    """
    result = _run(_pip(prefix, "list", "--format=freeze"), timeout=120)
    if result.returncode:
        raise AdoptError("Castmaker could not list the packages in ComfyUI's Python.")
    pins = {}
    for line in result.stdout.splitlines():
        name, sep, _version = line.strip().partition("==")
        if sep:
            pins[name.lower().replace("_", "-")] = line.strip()
    return pins


def _requirement_name(line: str) -> str:
    return re.split(r"[<>=!~\[; ]", line.strip(), maxsplit=1)[0].lower().replace("_", "-")


# ----------------------------------------------------------------------- plan

def plan(found: dict, evaluation: dict, *, models_override: str = "") -> dict:
    """The exact work `apply` will do, or the reason it cannot."""
    steps: list[dict] = []
    refused: list[str] = list(evaluation["blockers"])
    if not found["local"]:
        refused.append("ComfyUI runs on another computer, so Castmaker cannot add files to it. Do the steps below on that computer.")
        return {"steps": steps, "refused": refused, "restart": bool(evaluation["missing_packs"])}
    try:
        models = models_root(found, models_override)
    except AdoptError as exc:
        refused.append(str(exc))
        models = None
    for entry in evaluation["missing_files"]:
        if models is None:
            break
        folder = entry["path"].split("/", 1)[0]
        try:
            _check_folder(found, models, folder)
        except AdoptError as exc:
            refused.append(str(exc))
            continue
        target = models / entry["path"]
        state = "download"
        if target.exists():
            same = target.stat().st_size == entry["bytes"] and file_sha256(target) == entry["sha256"]
            state = "present" if same else "conflict"
        steps.append({"kind": "model", "path": entry["path"], "bytes": entry["bytes"],
                      "target": str(target), "state": state})
    conflicts = [s for s in steps if s.get("state") == "conflict"]
    for step in conflicts:
        refused.append(f"{step['target']} already exists with other contents. Castmaker never replaces your files: "
                       "rename or move it, then check again.")
    if evaluation["missing_packs"]:
        try:
            nodes = custom_nodes_dir(found, models or Path("."))
        except AdoptError as exc:
            refused.append(str(exc))
            nodes = None
        packs = {p["name"]: p for p in node_packs()}
        for name in evaluation["missing_packs"]:
            if nodes is None:
                break
            pack = packs[name]
            target = nodes / name
            if target.exists():
                steps.append({"kind": "node", "name": name, "target": str(target), "state": "present"})
            else:
                steps.append({"kind": "node", "name": name, "target": str(target), "state": "install",
                              "url": pack["url"]})
    return {"steps": steps, "refused": refused, "restart": bool(evaluation["missing_packs"]),
            "models_root": str(models) if models else ""}


def manual_steps(evaluation: dict) -> list[str]:
    """The same work as commands, for a ComfyUI on another computer."""
    lines = []
    packs = {p["name"]: p for p in node_packs()}
    for name in evaluation["missing_packs"]:
        pack = packs[name]
        if pack["kind"] == "file":
            lines.append(f"Save {pack['url']} into ComfyUI/custom_nodes/")
        else:
            lines.append(f"cd ComfyUI/custom_nodes && git clone {pack['repo']} {name} && git -C {name} checkout {pack['commit']}")
            lines.append(f"python -m pip install -r ComfyUI/custom_nodes/{name}/requirements.txt  (with the Python that runs ComfyUI)")
    for entry in evaluation["missing_files"]:
        lines.append(f"Put {entry['path'].split('/')[-1]} in ComfyUI/models/{entry['path'].split('/')[0]}/ (sha256 {entry['sha256']})")
    if evaluation["missing_packs"]:
        lines.append("Restart ComfyUI.")
    return lines


# ---------------------------------------------------------------------- apply

def _download(url: str, timeout: float = 120) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "castmaker-local/1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise AdoptError(f"Could not download {url}: {exc}") from None


def _install_pack(pack: dict, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    if pack["kind"] == "file":
        body = _download(pack["url"])
        if hashlib.sha256(body).hexdigest() != pack["sha256"]:
            raise AdoptError(f"{pack['name']} did not match its recorded SHA-256, so it was not installed.")
        temporary = target.with_name(target.name + ".castmaker-new")
        temporary.write_bytes(body)
        os.replace(temporary, target)
        return
    body = _download(pack["url"], timeout=300)
    staging = Path(tempfile.mkdtemp(prefix=".castmaker-", dir=target.parent))
    try:
        with tarfile.open(fileobj=io.BytesIO(body), mode="r:gz") as archive:
            members = archive.getmembers()
            top = members[0].name.split("/")[0]
            for member in members:
                parts = Path(member.name).parts
                if member.issym() or member.islnk() or ".." in parts or Path(member.name).is_absolute():
                    raise AdoptError(f"{pack['name']}'s archive holds a link or a path outside itself; not installed.")
            archive.extractall(staging, filter="data") if sys.version_info >= (3, 12) else archive.extractall(staging)
        os.replace(staging / top, target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _pip_install(python: Path, requirements: Path, say: Callable[[str], None]) -> dict:
    """Install a pack's requirements without changing anything already installed."""
    prefix = installer_for(python)
    before = _freeze(prefix)
    if "torch" not in before:
        raise AdoptError(f"{python} has no torch, so it is not the Python that runs ComfyUI. Nothing was installed.")
    wanted = []
    for line in requirements.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        name = _requirement_name(line)
        if name in before or any(alt in before for alt in SAME_MODULE.get(name, ())):
            continue   # already there: kept exactly as it is
        wanted.append(line)
    if not wanted:
        return {"added": []}
    with tempfile.TemporaryDirectory(prefix="castmaker-pip-") as scratch:
        constraints = Path(scratch) / "keep.txt"
        constraints.write_text("\n".join(before.values()) + "\n", encoding="utf-8")
        listed = Path(scratch) / "wanted.txt"
        listed.write_text("\n".join(wanted) + "\n", encoding="utf-8")
        say("Adding " + ", ".join(_requirement_name(w) for w in wanted) + " to ComfyUI's Python")
        result = _run(_pip(prefix, "install", "-c", str(constraints), "-r", str(listed)), timeout=1800)
    if result.returncode:
        tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
        raise AdoptError("These packages could not be added without changing ones you already have: "
                         + ", ".join(wanted) + ". pip said: " + " / ".join(tail))
    after = _freeze(prefix)
    changed = [name for name, pin in before.items() if after.get(name) != pin]
    if changed:
        raise AdoptError("Installing changed packages that were already there: " + ", ".join(changed)
                         + ". Castmaker stopped; check ComfyUI still starts.")
    return {"added": sorted(set(after) - set(before))}


def apply(found: dict, evaluation: dict, the_plan: dict, *, data_root: Path,
          credentials: dict[str, str], say: Callable[[str], None] = lambda s: None,
          wait: bool = True, token: str = "", sleep: Callable[[float], None] = time.sleep,
          python: Path | None = None, events: Callable[[dict], None] | None = None) -> dict:
    """Do the plan. Writes a receipt of every file, folder and package it added."""
    if the_plan["refused"]:
        raise AdoptError(the_plan["refused"][0])
    from .host import portable_downloader
    from .contracts import manifests
    receipt: dict[str, Any] = {"schema": 1, "url": found["url"], "started": time.time(),
                               "models": [], "nodes": [], "packages": []}
    receipt_path = Path(data_root) / RECEIPT_NAME

    downloads = [s for s in the_plan["steps"] if s["kind"] == "model" and s["state"] == "download"]
    if downloads:
        wanted = {s["path"] for s in downloads}
        module = portable_downloader()
        root = Path(the_plan["models_root"])
        lock = cached_lock(data_root)
        done = set()
        for source, hosts in manifests(lock):
            files = [e for e in source["files"] if e["path"] in wanted and e["path"] not in done]
            if not files:
                continue
            manifest = {**source, "files": files}

            def progress(event: dict) -> None:
                if event.get("phase") in ("installing", "verifying"):
                    say(f"Downloading {event.get('path', '')}")
                if events is not None:
                    events(event)

            module.run_manifest(manifest, progress, lambda: False, models_dir=root,
                                credentials=credentials, accepted_origins=hosts)
            for entry in files:
                done.add(entry["path"])
                receipt["models"].append({"path": str(root / entry["path"]), "sha256": entry["sha256"]})
            _write(receipt_path, receipt)

    packs = {p["name"]: p for p in node_packs()}
    installed = []
    for step in the_plan["steps"]:
        if step["kind"] != "node" or step["state"] != "install":
            continue
        say(f"Adding the {step['name']} nodes")
        _install_pack(packs[step["name"]], Path(step["target"]))
        receipt["nodes"].append(step["target"])
        installed.append(Path(step["target"]))
        _write(receipt_path, receipt)

    needs_pip = [p / "requirements.txt" for p in installed if (p / "requirements.txt").is_file()]
    if needs_pip:
        python = python or listening_python(found["url"])
        if python is None:
            raise AdoptError("Castmaker could not find the Python that runs ComfyUI, so the new nodes' packages "
                             "are not installed. Run: python -m pip install -r " + str(needs_pip[0]))
        for requirements in needs_pip:
            receipt["packages"] += _pip_install(python, requirements, say)["added"]
            _write(receipt_path, receipt)

    receipt["restart_needed"] = bool(evaluation["missing_packs"])
    _write(receipt_path, receipt)
    if receipt["restart_needed"] and wait:
        wait_for_nodes(found["url"], token, _classes_for(evaluation["missing_packs"]), say=say, sleep=sleep,
                       moment=(lambda name: events({"phase": "restart", "moment": name})) if events else None)
        receipt["restart_needed"] = False
        _write(receipt_path, receipt)
    return receipt


def _classes_for(pack_names: list[str]) -> set[str]:
    return {cls for pack in node_packs() if pack["name"] in pack_names for cls in pack["provides"]}


def wait_for_nodes(url: str, token: str, classes: set[str], *, say: Callable[[str], None],
                   sleep: Callable[[float], None] = time.sleep, limit: float = RESTART_WAIT_SECONDS,
                   moment: Callable[[str], None] | None = None) -> None:
    """Wait for the operator to restart ComfyUI, until the new nodes answer.

    `moment` hears where the restart stands: waiting, stopped, back, failed, loaded.
    """
    tell = moment or (lambda name: None)
    deadline = time.monotonic() + limit
    went_down = False
    while time.monotonic() < deadline:
        try:
            info = _request(url, "/object_info", token, 30.0)
            if classes <= set(info):
                tell("loaded")
                say("ComfyUI is back with the new nodes")
                return
            tell("waiting" if not went_down else "failed")
            say("Restart ComfyUI now. Castmaker carries on when it is back."
                if not went_down else "ComfyUI is back, but the new nodes did not load. Check its console for an error.")
        except Unreachable:
            went_down = True
            tell("stopped")
            say("ComfyUI is stopped. Start it again.")
        except AdoptError:
            pass
        sleep(3.0)
    raise AdoptError("ComfyUI was not restarted within 30 minutes. Restart it, then check again.")


def _write(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".new")
    temporary.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(temporary, path)
