""""""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

from .contracts import RUNTIME, digest, downloader, manifests, model_files, validate_any, workflows

MAC_TORCH = {"torch": "2.10.0", "torchvision": "0.25.0", "torchaudio": "2.10.0"}

def torch_pins(system: str) -> tuple[dict, list[str]]:
    """"""
    if system == "Darwin":
        return dict(MAC_TORCH), []
    return {key: RUNTIME[key] for key in ("torch", "torchvision", "torchaudio")}, ["--index-url", "https://download.pytorch.org/whl/cu128"]

SEED_ONLY_NOTE = ("This file has no public download. It ships only inside "
                   "Castmaker's rented renderer image, so the styles that use "
                   "it are available there.")

class SetupError(RuntimeError):
    pass

def file_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def safe_path(path: Path) -> Path:
    path = path.absolute()
    for part in [*path.parents, path]:
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise SetupError("Choose regular storage without symbolic links or junctions")

        try:
            attributes = os.lstat(part).st_file_attributes
        except (OSError, AttributeError):
            attributes = 0
        if attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise SetupError("Choose regular storage without symbolic links or junctions")
    return path

def run(argv: list[str], *, cwd: Path | None = None, timeout=60) -> str:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PIP_DISABLE_PIP_VERSION_CHECK="1")

    for key in list(env):
        if any(term in key.upper() for term in ("TOKEN", "API_KEY", "PASSWORD", "SECRET")) or key.startswith("PIP_"):
            env.pop(key, None)
    env["PIP_CONFIG_FILE"] = os.devnull
    try:
        result = subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    except (OSError, subprocess.TimeoutExpired):
        raise SetupError("A preparation command could not complete; verify the selected Python and Git installations") from None
    if result.returncode:
        raise SetupError("A preparation command failed. Existing ComfyUI is unchanged; the isolated workspace is retained for diagnosis")
    return result.stdout

def discover(root: Path, python: Path | None = None) -> dict:
    root = safe_path(root)

    required = ("main.py", "folder_paths.py", "requirements.txt", "comfy/cli_args.py")
    if not all((root / f).is_file() and not (root / f).is_symlink() for f in required):
        raise SetupError("Select the ComfyUI source directory containing main.py, folder_paths.py, requirements.txt and comfy/cli_args.py")
    portable = root.parent / "python_embeded/python.exe"
    candidates = [portable] if portable.is_file() else [root / ".venv/bin/python", root / "venv/bin/python", root / ".venv/Scripts/python.exe", root / "venv/Scripts/python.exe"]
    found = [p for p in candidates if p.is_file()]
    if python is None:
        if len(found) != 1:
            raise SetupError("Select the exact Python executable used by ComfyUI with --python; discovery is ambiguous")
        python = found[0]
    python = python.absolute()
    if not python.is_file():
        raise SetupError("The selected Python executable does not exist")
    probe = '''import json,sys,platform
try:
 import torch
 mps=getattr(getattr(torch,"backends",None),"mps",None)
 gpu={"torch":torch.__version__,"cuda":bool(torch.cuda.is_available()),"cuda_version":torch.version.cuda,"mps":bool(mps and mps.is_available())}
except ImportError:
 gpu={"torch":None,"cuda":False,"cuda_version":None,"mps":False}
print(json.dumps({"executable":sys.executable,"version":list(sys.version_info[:3]),"system":platform.system(),"machine":platform.machine(),"gpu":gpu}))'''
    info = json.loads(run([str(python), "-B", "-c", probe], cwd=root))
    kind = "windows-portable" if portable.is_file() and python.resolve() == portable.resolve() else "manual"
    if any(term in str(root).lower() for term in (".app/", "comfyui-electron", "resources/comfyui")):
        kind = "desktop-audit-only"
    if Path("/.dockerenv").exists() or Path("/run/.containerenv").exists():
        kind = "container-audit-only"
    info.update(root=str(root), python=str(python), kind=kind,
                fingerprint=digest({f: file_hash(root / f) for f in required}))
    return info

def model_roots(host: dict, additional: list[Path]) -> tuple[list[Path], list[list[str]]]:
    """"""
    root = Path(host["root"])
    paths = [root / "models", *additional]
    yaml = root / "extra_model_paths.yaml"
    if yaml.is_file():
        probe = '''import json,pathlib,sys,yaml
p=pathlib.Path(sys.argv[1]); cfg=yaml.safe_load(p.read_text(encoding="utf-8")) or {}; result=[]
for section in cfg.values():
 if not isinstance(section,dict): continue
 base=pathlib.Path(section.get("base_path",p.parent)); base=base if base.is_absolute() else p.parent/base
 for group,value in section.items():
  if group in ("base_path","is_default") or not isinstance(value,str): continue
  for line in value.splitlines():
   item=pathlib.Path(line.strip()); result.append([group,str(item if item.is_absolute() else base/item)])
print(json.dumps(result))'''
        mappings = json.loads(run([host["python"], "-B", "-c", probe, str(yaml)], cwd=root))
    else:
        mappings = []

    return paths, mappings

def _seed_only(entry: dict) -> bool:
    """"""
    return bool(entry.get("seed")) and not entry.get("url") and not entry.get("mirrors")

def inventory(lock: dict, host: dict, cache: Path, additional: list[Path]) -> list[dict]:
    roots, mappings = model_roots(host, additional)
    roots = [cache, *roots]
    aliases = {"diffusion_models": {"diffusion_models", "unet"}, "text_encoders": {"text_encoders", "clip"}}
    results = []
    for entry in model_files(lock):
        group, name = entry["path"].split("/")
        candidates = [p / entry["path"] for p in roots]
        candidates += [Path(p) / name for category, p in mappings if category in aliases.get(group, {group})]
        matching = [p for p in candidates if p.is_file() and p.stat().st_size == entry["bytes"] and file_hash(p) == entry["sha256"]]
        results.append({"path": entry["path"], "sha256": entry["sha256"], "bytes": entry["bytes"],
                        "state": "verified" if matching else "missing", "source": str(matching[0]) if matching else None})
    return results

def bootstrap_probe(python: Path) -> dict:
    if not python.is_file():
        raise SetupError("The bootstrap Python executable does not exist")
    code = "import importlib.util,json,sys,platform; print(json.dumps({'version':list(sys.version_info[:3]),'system':platform.system(),'venv':bool(importlib.util.find_spec('venv')) and bool(importlib.util.find_spec('ensurepip'))}))"
    result = json.loads(run([str(python), "-B", "-c", code]))
    if result["version"][:2] not in ([3, 11], [3, 12]) or not result["venv"]:
        raise SetupError("Bootstrap Python needs version 3.11/3.12 with venv and ensurepip; install the full Python distribution")
    return result

def make_plan(lock: dict, host: dict, workspace: Path, *, seeds: Path | None = None,
              additional: list[Path] | None = None, runtime: bool = False, bootstrap_python: Path | None = None) -> dict:
    validate_any(lock)
    workspace = safe_path(workspace)
    root = Path(host["root"])
    if workspace == root or workspace.is_relative_to(root) or root.is_relative_to(workspace):
        raise SetupError("Choose a separate managed workspace outside the existing ComfyUI installation")
    rows = inventory(lock, host, workspace / "models", additional or [])
    blockers = []
    mac = host["system"] == "Darwin"
    if host["kind"] in {"desktop-audit-only", "container-audit-only"} or host["system"] not in {"Linux", "Windows", "Darwin"}:
        blockers.append("This host supports audit only; use a manual ComfyUI installation on Linux, Windows or an Apple silicon Mac")
    if mac:

        if host.get("machine") != "arm64":
            blockers.append("On a Mac, automatic preparation needs Apple silicon")
        if not runtime:
            blockers.append("On a Mac, use --prepare-runtime: it installs the pinned ComfyUI with Metal support in its own environment")
    elif not host["gpu"]["cuda"]:
        blockers.append("The selected ComfyUI interpreter must report an available NVIDIA CUDA GPU")
    if host["version"][:2] not in ([3, 11], [3, 12]):
        blockers.append("Automatic preparation requires Python 3.11 or 3.12")
    bootstrap = None
    if bootstrap_python is not None:
        if not runtime:
            raise SetupError("Use --bootstrap-python with --prepare-runtime")
        bootstrap_python = bootstrap_python.absolute()
        bootstrap = bootstrap_probe(bootstrap_python)
        if bootstrap["system"] != host["system"]:
            blockers.append("Bootstrap Python must run on the same operating system as ComfyUI")
    if runtime and host["kind"] == "windows-portable" and bootstrap_python is None:
        blockers.append("Portable Python cannot create a managed venv; provide --bootstrap-python pointing to full Python 3.11/3.12")
    if runtime and not shutil.which("git"):
        blockers.append("Install Git before preparing the isolated runtime")
    skipped: list[dict] = []
    for row, entry in zip(rows, model_files(lock)):
        if row["state"] == "missing" and "seed" in entry:
            source = seeds / entry["seed"] if seeds else None
            if source is not None and source.is_file() and source.stat().st_size == entry["bytes"] and file_hash(source) == entry["sha256"]:
                continue
            if seeds is None and _seed_only(entry):

                skipped.append({"path": entry["path"], "note": SEED_ONLY_NOTE})
                continue
            blockers.append("Supply the matching bundled model in --seeds: " + entry["seed"])
    needed = sum(r["bytes"] for r in rows if r["source"] != str(workspace / "models" / r["path"])) + 1024**3
    if runtime:
        needed += 15 * 1024**3
    probe = workspace
    while not probe.exists():
        probe = probe.parent
    if shutil.disk_usage(probe).free < needed:
        blockers.append("The managed workspace needs more free disk space")
    plan = {"schema": 1, "requirements_digest": lock["digest"], "host": host, "workspace": str(workspace),
            "seeds": str(seeds.absolute()) if seeds else None, "additional": [str(p.absolute()) for p in additional or []],
            "runtime": runtime, "bootstrap_python": str(bootstrap_python) if bootstrap_python else None, "bootstrap": bootstrap, "models": rows, "required_bytes": needed, "blockers": blockers, "skipped": skipped,
            "actions": ["Copy verified existing models into the separate managed cache; download only missing files",
                        "Write a separate model-path configuration and launch instructions"] +
                       (["Clone pinned ComfyUI and nodes into the managed workspace; install dependencies in its own venv"] if runtime else []),
            "restore": "Stop the managed renderer, then use the original ComfyUI launcher. Original files and environment are unchanged."}
    plan["digest"] = digest(plan)
    return plan

@contextmanager
def volume_lock(root: Path):
    safe_path(root).mkdir(parents=True, exist_ok=True)
    path = safe_path(root / ".castden-model-install.lock")
    with path.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0); stream.write(b"\0"); stream.flush(); stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SetupError("Another helper is using this managed workspace") from None
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

def atomic_json(path: Path, value: dict):
    safe_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".castden-")
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            os.chmod(temporary, 0o600)
            json.dump(value, stream, indent=2); stream.write("\n")
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)

def clone_pinned(url: str, revision: str, target: Path):
    safe_path(target)
    if not target.exists():
        target.mkdir(parents=True)
        run(["git", "init", str(target)])
        run(["git", "-C", str(target), "remote", "add", "origin", url])
    origin = run(["git", "-C", str(target), "remote", "get-url", "origin"]).strip()
    if origin != url:
        raise SetupError("The managed source directory has an unexpected Git origin; preserve it and select a fresh workspace")
    if run(["git", "-C", str(target), "status", "--porcelain"]).strip():
        raise SetupError("Managed runtime source has local changes; preserve it and use a fresh workspace")
    run(["git", "-C", str(target), "fetch", "--depth", "1", "origin", revision], timeout=600)
    run(["git", "-C", str(target), "checkout", "--detach", "FETCH_HEAD"])
    actual = run(["git", "-C", str(target), "rev-parse", "HEAD"]).strip()
    if len(revision) == 40 and actual != revision:
        raise SetupError("The installed custom-node revision differs from the release lock")

def prepare_runtime(lock: dict, host: dict, workspace: Path, bootstrap_python: str | None = None) -> tuple[Path, Path]:
    release = workspace / "runtimes" / lock["digest"]
    comfy = release / "ComfyUI"
    clone_pinned("https://github.com/comfyanonymous/ComfyUI.git", RUNTIME["comfyui_revision"], comfy)
    for node in RUNTIME["nodes"]:
        clone_pinned(node["repository"], node["revision"], comfy / "custom_nodes" / node["directory"])
    venv = release / "venv"
    if not venv.exists():
        run([bootstrap_python or host["python"], "-m", "venv", str(venv)], timeout=300)
    python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    constraints = release / "constraints.txt"
    pins, index = torch_pins(host["system"])
    constraints.write_text("".join(f"{key}=={value}\n" for key, value in pins.items()), encoding="utf-8")
    run([str(python), "-m", "pip", "install", *index, *[f"{key}=={value}" for key, value in pins.items()]], timeout=3600)
    requirements = [comfy / "requirements.txt"] + [comfy / "custom_nodes" / n["directory"] / "requirements.txt" for n in RUNTIME["nodes"]]
    for path in requirements:
        if path.is_file():
            run([str(python), "-m", "pip", "install", "-c", str(constraints), "-r", str(path)], timeout=3600)
    run([str(python), "-m", "pip", "check"], timeout=120)
    atomic_json(release / "prepared.json", {"requirements_digest": lock["digest"], "dependencies_consistent": True})
    return comfy, python

def apply_plan(lock: dict, plan: dict, *, approved_digest: str, credentials: dict | None = None) -> dict:
    validate_any(lock)
    if approved_digest != plan.get("digest") or approved_digest != digest({k: v for k, v in plan.items() if k != "digest"}):
        raise SetupError("Approve the exact saved plan digest before applying changes")
    if plan["requirements_digest"] != lock["digest"]:
        raise SetupError("The release changed; generate a new plan")
    host = discover(Path(plan["host"]["root"]), Path(plan["host"]["python"]))
    if host != plan["host"]:
        raise SetupError("The selected installation changed; generate a new plan")
    workspace = safe_path(Path(plan["workspace"]))
    seeds = Path(plan["seeds"]) if plan["seeds"] else None
    current = make_plan(lock, host, workspace, seeds=seeds, additional=[Path(p) for p in plan["additional"]], runtime=plan["runtime"], bootstrap_python=Path(plan["bootstrap_python"]) if plan.get("bootstrap_python") else None)
    if current["bootstrap"] != plan.get("bootstrap"):
        raise SetupError("The bootstrap Python changed; generate a new plan")
    if current["blockers"]:
        raise SetupError("; ".join(current["blockers"]))
    for row, entry in zip(current["models"], model_files(lock)):
        if row["state"] == "missing" and entry["auth"] != "none" and not (credentials or {}).get(entry["auth"]):
            raise SetupError("Connect " + entry["auth"] + " download access before applying this plan")
    
    with volume_lock(workspace):
        cache = workspace / "models"
        cache.mkdir(exist_ok=True)
        for row in current["models"]:
            target = safe_path(cache / row["path"])
            if row["source"] and Path(row["source"]) != target:
                source = Path(row["source"])
                if source.stat().st_size != row["bytes"] or file_hash(source) != row["sha256"]:
                    raise SetupError("A reusable model changed; audit again")
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = safe_path(target.with_suffix(".castden-copy"))
                shutil.copyfile(source, temporary)
                if file_hash(temporary) != row["sha256"]:
                    raise SetupError("A reusable model changed during copying; original files are preserved")
                os.replace(temporary, target)

        skipped_paths = {row["path"] for row in current["skipped"]}
        module = portable_downloader()
        receipts = []
        
        for index, (source_manifest, hosts) in enumerate(manifests(lock)):
            manifest = {**source_manifest, "files": [entry for entry in source_manifest["files"]
                                                     if entry["path"] not in skipped_paths]}
            if manifest["files"]:
                receipts.append(module.run_manifest(manifest, lambda event: None, lambda: False, models_dir=cache,
                                                    seed_dir=seeds, credentials=credentials or {}, accepted_origins=hosts))
            elif index == 0:

                receipts.append({"manifest_sha256": module.manifest_digest(source_manifest)})
        receipt = receipts[0]
        comfy, python = (Path(host["root"]), Path(host["python"]))
        if plan["runtime"]:
            comfy, python = prepare_runtime(lock, host, workspace, plan.get("bootstrap_python"))
        config = workspace / "castden-model-paths.yaml"
        content = "castden:\n  base_path: " + json.dumps(str(cache)) + "\n  is_default: true\n"
        content += "".join("  " + folder + ": " + folder + "\n" for folder in sorted({e["path"].split("/")[0] for e in model_files(lock)}))
        safe_path(config).write_text(content, encoding="utf-8")
        launch = [str(python), str(comfy / "main.py"), "--extra-model-paths-config", str(config), "--listen", "127.0.0.1", "--port", "8188"]
        if plan["runtime"]:
            launch += ["--disable-all-custom-nodes", "--whitelist-custom-nodes", *[n["directory"] for n in RUNTIME["nodes"]], "websocket_image_save.py"]
        atomic_json(workspace / "launch.json", {"argv": launch, "cwd": str(comfy), "restore": plan["restore"]})
        launcher = safe_path(workspace / "launch.py")
        launcher.write_text("import subprocess\nraise SystemExit(subprocess.call(" + repr(launch) + ", cwd=" + repr(str(comfy)) + "))\n", encoding="utf-8")
        result = {"schema": 1, "ready": False, "prepared": True, "requirements_digest": lock["digest"],
                  "manifest_sha256": receipt["manifest_sha256"], "render_qualified": False,
                  "theme_manifests": [r["manifest_sha256"] for r in receipts[1:]],
                  "skipped": current["skipped"],
                  "next": "Run the managed workspace launch.py after stopping competing GPU work, then run verify"}
        atomic_json(workspace / "prepared.json", result)
        return result

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise SetupError("Renderer redirects are not allowed; use its direct local address")

def api_json(url: str, path: str, token: str = "") -> dict:
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}):
        raise SetupError("Run the helper on the ComfyUI computer and use a direct loopback URL without embedded credentials")
    if "\n" in token or "\r" in token:
        raise SetupError("Invalid renderer credential")
    headers = {"Authorization": "Bearer " + token} if token else {}
    request = urllib.request.Request(url.rstrip("/") + path, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({})).open(request, timeout=30) as response:
            data = response.read(16_000_001)
        if len(data) > 16_000_000:
            raise ValueError
        result = json.loads(data)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except SetupError:
        raise
    except Exception:
        raise SetupError("The local renderer could not be verified; check its address, access token and running status") from None

def node_revisions_match(host: dict) -> bool:
    for node in RUNTIME["nodes"]:
        directory = Path(host["root"]) / "custom_nodes" / node["directory"]
        if not (directory / ".git").is_dir():
            return False
        try:
            if run(["git", "-C", str(directory), "rev-parse", "HEAD"]).strip() != node["revision"]:
                return False
            if run(["git", "-C", str(directory), "status", "--porcelain", "--untracked-files=no"]).strip():
                return False
        except SetupError:
            return False
    return True

def verify(lock: dict, host: dict, workspace: Path, url: str, token: str = "", *, additional=None) -> dict:
    validate_any(lock)
    try:
        from ._workflow_validate import workflow_problems
    except ImportError:
        import ast
        source = Path(__file__).resolve().parents[2] / "engine/rendering/validate.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in {"workflow_problems", "_node_order", "_numeric_bounds", "_allowed_values"}]
        namespace = {}
        exec("from __future__ import annotations\nfrom typing import Any\n" + "\n".join(ast.unparse(n) for n in functions), namespace)
        workflow_problems = namespace["workflow_problems"]
    info = api_json(url, "/object_info", token)
    stats = api_json(url, "/system_stats", token)
    queue = api_json(url, "/queue", token)
    rows = inventory(lock, host, workspace / "models", additional or [])

    checks = [{"id": row["id"], "passed": not workflow_problems(row["graph"], info)} for row in workflows(lock)]
    devices = stats.get("devices", [])
    cuda = any(d.get("type") == "cuda" for d in devices if isinstance(d, dict))
    mac = host["system"] == "Darwin"
    metal = mac and any(d.get("type") == "mps" for d in devices if isinstance(d, dict))
    version = str(stats.get("system", {}).get("comfyui_version", ""))
    version_ok = version.lstrip("v") == RUNTIME["comfyui_revision"].lstrip("v")

    files = model_files(lock)
    skipped = [{"path": entry["path"], "note": SEED_ONLY_NOTE} for row, entry in zip(rows, files)
               if row["state"] != "verified" and _seed_only(entry)]
    models_ok = all(row["state"] == "verified" or _seed_only(entry) for row, entry in zip(rows, files))
    installation_bound = installation_owns_port(host, url)
    nodes_match = node_revisions_match(host)
    torch_matches = host["gpu"].get("torch") == torch_pins(host["system"])[0]["torch"]
    accelerated = cuda or metal
    result = {"schema": 1, "requirements_digest": lock["digest"], "manifest_sha256": downloader().manifest_digest(manifests(lock)[0][0]),
              "ready": all(c["passed"] for c in checks) and accelerated and models_ok and version_ok and installation_bound and nodes_match and torch_matches,

              "render_parity": cuda, "accelerator": "cuda" if cuda else "mps" if metal else None,
              "checks": checks, "models_verified": models_ok, "nvidia_available": cuda, "runtime_version_matches": version_ok,
              "installation_bound": installation_bound, "pinned_nodes_match": nodes_match, "torch_version_matches": torch_matches, "queue_idle": not queue.get("queue_running") and not queue.get("queue_pending"), "render_qualified": False,
              "skipped": skipped, "verified_at": int(time.time())}
    return result

def installation_owns_port(host: dict, url: str) -> bool:
    """"""
    try:
        port = urllib.parse.urlsplit(url).port or (443 if url.startswith("https:") else 80)
        root, python = Path(host["root"]).resolve(), Path(host["python"]).resolve()
        if platform.system() == "Linux":
            inodes = set()
            for table in (Path("/proc/net/tcp"), Path("/proc/net/tcp6")):
                if not table.exists():
                    continue
                for line in table.read_text(encoding="utf-8").splitlines()[1:]:
                    fields = line.split()
                    if fields[3] == "0A" and int(fields[1].rsplit(":", 1)[1], 16) == port:
                        inodes.add(fields[9])
            for process in Path("/proc").iterdir():
                if not process.name.isdigit():
                    continue
                try:
                    if not any(os.readlink(fd) in {"socket:[" + i + "]" for i in inodes} for fd in (process / "fd").iterdir()):
                        continue
                    args = (process / "cmdline").read_bytes().decode().strip("\0").split("\0")
                    cwd = (process / "cwd").resolve()
                    executable = (process / "exe").resolve()
                    script = next((a for a in args[1:] if not a.startswith("-")), "")
                    selected = Path(script) if Path(script).is_absolute() else cwd / script
                    if executable == python and selected.resolve() == root / "main.py":
                        return True
                except (OSError, ValueError):
                    continue
        elif platform.system() == "Darwin":
            
            pid = run(["lsof", "-nP", "-iTCP:" + str(port), "-sTCP:LISTEN", "-t"]).split()[0]
            fields = run(["lsof", "-nP", "-a", "-p", pid, "-d", "txt,cwd", "-Fdn"]).splitlines()
            found, kind = {}, None
            for line in fields:
                if line.startswith("f"):
                    kind = line[1:]
                elif line.startswith("n") and kind in {"txt", "cwd"} and kind not in found:
                    found[kind] = Path(line[1:])
            args = run(["ps", "-p", pid, "-o", "command="]).strip().split()
            script = next((a for a in args[1:] if a.endswith("main.py")), "")
            selected = Path(script) if Path(script).is_absolute() else found.get("cwd", Path("/")) / script
            return (found.get("txt", Path()).resolve() == python.resolve() or Path(args[0]).resolve() == python.resolve()) \
                and selected.resolve() == root / "main.py"
        elif platform.system() == "Windows":

            query = "$p=(Get-NetTCPConnection -State Listen -LocalPort " + str(port) + " -ErrorAction Stop | Select-Object -First 1).OwningProcess; Get-CimInstance Win32_Process -Filter ('ProcessId='+$p) | Select-Object ExecutablePath,CommandLine | ConvertTo-Json -Compress"
            process = json.loads(run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", query]))
            import ctypes
            argc = ctypes.c_int()
            split = ctypes.windll.shell32.CommandLineToArgvW
            split.restype = ctypes.POINTER(ctypes.c_wchar_p)
            split.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
            ptr = split(process["CommandLine"], ctypes.byref(argc))
            try:
                args = [ptr[i] for i in range(argc.value)]
            finally:
                ctypes.windll.kernel32.LocalFree(ptr)
            script = next((a for a in args[1:] if not a.startswith("-")), "")
            return Path(process["ExecutablePath"]).resolve() == python and Path(script).is_absolute() and Path(script).resolve() == root / "main.py"
    except (OSError, ValueError, SetupError, KeyError):
        pass
    return False

def portable_downloader(*, windows: bool | None = None):
    """"""
    module = downloader()
    module._locked = volume_lock
    if windows if windows is not None else os.name == "nt":
        module._sync_directory = lambda path: None

        module.SEGMENT_THRESHOLD_BYTES = 1 << 60
        class BinaryOS:
            def __getattr__(self, name):
                return getattr(os, name)
            def open(self, path, flags, *args, **kwargs):
                return os.open(path, flags | getattr(os, "O_BINARY", 0), *args, **kwargs)
        module.os = BinaryOS()
    return module
