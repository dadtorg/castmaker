""""""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePath
import subprocess
import sys

RUNTIME = {
    "comfyui_revision": "v0.33.1",
    "torch": "2.10.0+cu128", "torchvision": "0.25.0+cu128", "torchaudio": "2.10.0+cu128",
    "nodes": [
        {"directory": "ComfyUI-Login", "repository": "https://github.com/liusida/ComfyUI-Login.git", "revision": "5fce3036f440bddfa2a00a6cba4855766fafb644"},
        {"directory": "ComfyUI-Krea2-Ostris-Edit", "repository": "https://github.com/ostris/ComfyUI-Krea2-Ostris-Edit.git", "revision": "7756566160c4a1b24bb1bd9f0ff3ced1a83d7547"},
        {"directory": "ComfyUI-KJNodes", "repository": "https://github.com/kijai/ComfyUI-KJNodes.git", "revision": "3f20054214fec9f9234fd3841ae6f1e4287948f6"},
    ],
    "profiles": ["linux-nvidia-manual", "windows-nvidia-manual", "windows-nvidia-portable-models-only"],
}

def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()

def downloader():
    try:
        from . import _model_install
        return _model_install
    except ImportError:
        source = Path(__file__).resolve().parents[2] / "infra/runpod/image/model_install.py"
        spec = importlib.util.spec_from_file_location("castden_local_model_install", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

def validate_lock(lock: dict) -> dict:
    if not isinstance(lock, dict) or set(lock) != {"schema", "theme", "models", "workflows", "runtime", "digest"} or lock["schema"] != 1:
        raise ValueError("Unsupported requirements lock")
    if lock["digest"] != digest({k: v for k, v in lock.items() if k != "digest"}):
        raise ValueError("Requirements lock digest differs; obtain a fresh helper")
    if lock["runtime"] != RUNTIME:
        raise ValueError("Runtime revisions differ from this helper's reviewed runtime")
    downloader().validate_manifest(lock["models"])
    if not isinstance(lock["workflows"], list) or not lock["workflows"]:
        raise ValueError("Every release requires compiled workflows")
    if any(not isinstance(row, dict) or set(row) != {"id", "graph"} or not row["graph"] for row in lock["workflows"]):
        raise ValueError("Malformed release workflow")
    return lock

def _compile_workflows(package_root: Path) -> list:
    """"""
    root = Path(__file__).resolve().parents[2]
    script = '''import json, pathlib, sys, types
import engine
root, package = map(pathlib.Path, sys.argv[1:])
engine.configure(data_dir=root / ".unused-compile-data", packages_dir=root / "packages")
m = types.ModuleType("engine.rendering"); m.__path__=[str(root / "engine/rendering")]
sys.modules["engine.rendering"] = m
from engine.rendering.graph import build_workflow
from engine.rendering.durable import recovery_workflow
recipes=json.loads((package / "recipes.json").read_text(encoding="utf-8"))["recipes"]
print(json.dumps([{"id":r["id"],"graph":recovery_workflow(build_workflow("A knight carries a shield.", recipe=r, seed=1, width=1024, height=1024), "release-validation")[0]} for r in recipes if r.get("enabled", True)]))
'''
    result = subprocess.run([sys.executable, "-c", script, str(root), str(package_root)], cwd=root,
                            capture_output=True, text=True, timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    if result.returncode:
        raise ValueError("Release workflows cannot compile; run the engine recipe checks")
    return json.loads(result.stdout)

NEVER_RENDERED = frozenset({"decks/_brief_lines.json"})

def theme_file_name(path: PurePath, package_root: PurePath) -> str:
    """"""
    return path.relative_to(package_root).as_posix()

def _locked_files(package_root: Path) -> dict[str, str]:
    """"""
    return {theme_file_name(p, package_root): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(package_root.rglob("*.json"))
            if p.is_file() and not p.is_symlink() and theme_file_name(p, package_root) not in NEVER_RENDERED}

def build_lock(package_root: Path) -> dict:
    """"""
    root = Path(__file__).resolve().parents[2]
    package_root = Path(package_root).resolve()
    files = _locked_files(package_root)
    genre = json.loads((package_root / "genre.json").read_text(encoding="utf-8"))
    manifest = downloader().validate_manifest(json.loads((package_root / "install.json").read_text(encoding="utf-8")))

    script = '''import json, pathlib, sys, types
import engine
root, package = map(pathlib.Path, sys.argv[1:])
engine.configure(data_dir=root / ".unused-compile-data", packages_dir=root / "packages")
m = types.ModuleType("engine.rendering"); m.__path__=[str(root / "engine/rendering")]
sys.modules["engine.rendering"] = m
from engine.rendering.graph import build_workflow
from engine.rendering.durable import recovery_workflow
recipes=json.loads((package / "recipes.json").read_text(encoding="utf-8"))["recipes"]
print(json.dumps([{"id":r["id"],"graph":recovery_workflow(build_workflow("A knight carries a shield.", recipe=r, seed=1, width=1024, height=1024), "release-validation")[0]} for r in recipes if r.get("enabled", True)]))
'''
    result = subprocess.run([sys.executable, "-c", script, str(root), str(package_root)], cwd=root,
                            capture_output=True, text=True, timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    if result.returncode:
        raise ValueError("Release workflows cannot compile; run the engine recipe checks")
    after = _locked_files(package_root)
    if after != files:
        raise ValueError("Theme files changed during workflow compilation; retry with stable release inputs")
    lock = {"schema": 1, "theme": {"id": genre["id"], "version": manifest["version"], "digest": digest(files)},
            "models": manifest, "workflows": json.loads(result.stdout), "runtime": json.loads(json.dumps(RUNTIME))}
    lock["digest"] = digest(lock)
    return validate_lock(lock)

def build_local_lock(base: dict, themes: list[dict]) -> dict:
    """"""
    validate_lock(base)
    rows = []
    for theme in sorted(themes, key=lambda row: row["id"]):
        root = Path(theme["root"]).resolve()
        manifest = downloader().validate_manifest(json.loads((root / "install.json").read_text(encoding="utf-8")))
        declared = downloader().declared_origin_hosts(manifest)
        accepted = sorted(set(theme.get("hosts") or ()))
        if not declared <= set(accepted):
            raise ValueError(f"The {theme['id']} theme downloads from a host its operator has not accepted")
        rows.append({"id": theme["id"], "models": manifest, "hosts": accepted, "workflows": _compile_workflows(root)})
    lock = {"schema": 2, "base": base, "themes": rows}
    lock["digest"] = digest(lock)
    return validate_local_lock(lock)

def validate_local_lock(lock: dict) -> dict:
    if not isinstance(lock, dict) or set(lock) != {"schema", "base", "themes", "digest"} or lock["schema"] != 2:
        raise ValueError("Unsupported local requirements lock")
    if lock["digest"] != digest({k: v for k, v in lock.items() if k != "digest"}):
        raise ValueError("Local requirements lock digest differs; build it again")
    validate_lock(lock["base"])
    for row in lock["themes"]:
        if set(row) != {"id", "models", "hosts", "workflows"}:
            raise ValueError("Malformed theme entry in the local lock")
        downloader().validate_manifest(row["models"])
    return lock

def validate_any(lock: dict) -> dict:
    """"""
    return validate_local_lock(lock) if isinstance(lock, dict) and lock.get("schema") == 2 else validate_lock(lock)

def manifests(lock: dict) -> list[tuple[dict, tuple[str, ...]]]:
    """"""
    if lock.get("schema") == 2:
        return [(lock["base"]["models"], ())] + [(row["models"], tuple(row["hosts"])) for row in lock["themes"]]
    return [(lock["models"], ())]

def model_files(lock: dict) -> list[dict]:
    """"""
    seen, out = set(), []
    for manifest, _hosts in manifests(lock):
        for entry in manifest["files"]:
            if entry["path"] not in seen:
                seen.add(entry["path"])
                out.append(entry)
    return out

def workflows(lock: dict) -> list[dict]:
    if lock.get("schema") == 2:
        return lock["base"]["workflows"] + [dict(row_wf, id=f"{row['id']}/{row_wf['id']}")
                                            for row in lock["themes"] for row_wf in row["workflows"]]
    return lock["workflows"]
