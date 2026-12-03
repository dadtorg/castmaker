""""""
from __future__ import annotations
import argparse
import ast
import importlib.resources
import json
import os
from pathlib import Path
import sys
import zipfile

from .contracts import build_local_lock, build_lock, validate_lock
from .host import SetupError, apply_plan, atomic_json, discover, make_plan, verify

def build_bundle(destination: Path, lock: dict) -> Path:
    """"""
    validate_lock(lock)
    root = Path(__file__).resolve().parents[2]
    module = root / "installer/local_comfy"
    validator = ast.parse((root / "engine/rendering/validate.py").read_text(encoding="utf-8"))
    functions = [n for n in validator.body if isinstance(n, ast.FunctionDef) and n.name in
                 {"workflow_problems", "_node_order", "_numeric_bounds", "_allowed_values"}]
    source = "from __future__ import annotations\nfrom typing import Any\n" + "\n".join(ast.unparse(n) for n in functions)
    destination = Path(destination)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        files = {"__main__.py": b"import sys\nsys.dont_write_bytecode = True\nfrom installer.local_comfy.cli import main\nraise SystemExit(main())\n",
                 "installer/__init__.py": b"", "installer/local_comfy/requirements.lock.json": json.dumps(lock, sort_keys=True).encode(),
                 "installer/local_comfy/_model_install.py": (root / "infra/runpod/image/model_install.py").read_bytes(),
                 "installer/local_comfy/_workflow_validate.py": source.encode()}
        for path in module.glob("*.py"):
            files["installer/local_comfy/" + path.name] = path.read_bytes()
        for name, content in sorted(files.items()):
            item = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            item.compress_type = zipfile.ZIP_DEFLATED
            item.external_attr = 0o644 << 16
            archive.writestr(item, content)
    return destination

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Prepare the computer running ComfyUI. Audit is read-only; apply requires an exact saved plan digest.")
    parser.add_argument("command", nargs="?", choices=("audit", "plan", "apply", "verify", "bundle"), default="audit")
    parser.add_argument("--root", type=Path, help="ComfyUI directory containing main.py")
    parser.add_argument("--python", type=Path, help="Exact ComfyUI Python interpreter")
    parser.add_argument("--bootstrap-python", type=Path, help="Full Python used only to create the isolated runtime venv; keeps the ComfyUI interpreter for GPU discovery")
    parser.add_argument("--workspace", type=Path, help="Separate managed directory outside the existing ComfyUI")
    parser.add_argument("--requirements", type=Path)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--seeds", type=Path)
    parser.add_argument("--model-path", type=Path, action="append", default=[])
    parser.add_argument("--prepare-runtime", action="store_true", help="Prepare an isolated pinned ComfyUI plus venv, preserving the existing installation")
    parser.add_argument("--plan-file", type=Path)
    parser.add_argument("--approve", help="Exact digest printed by plan")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8188")
    parser.add_argument("--data-root", type=Path, help="Castmaker data folder: also prepare every theme installed there, with the hosts its operator accepted")
    args = parser.parse_args(argv)
    try:
        if args.requirements:
            lock = validate_lock(json.loads(args.requirements.read_text(encoding="utf-8")))
        else:
            embedded = importlib.resources.files("installer.local_comfy").joinpath("requirements.lock.json")
            if embedded.is_file():
                lock = validate_lock(json.loads(embedded.read_text(encoding="utf-8")))
            else:
                root = Path(__file__).resolve().parents[2]
                lock = build_lock(args.package or root / "packages/rpg")
        if args.data_root:
            if args.command == "bundle":
                parser.error("bundle packages the release lock only; omit --data-root")
            from installer import themes
            rows = []
            for gid, receipt in themes.installed(args.data_root)["themes"].items():
                rows.append({"id": gid, "root": themes.package_roots_for(args.data_root, gid, receipt["digest"]),
                             "hosts": (receipt.get("consent") or {}).get("hosts") or []})
            lock = build_local_lock(lock, rows)
        if args.command == "bundle":
            if not args.output:
                parser.error("bundle requires --output")
            build_bundle(args.output, lock)
            print(json.dumps({"bundled": True, "requirements_digest": lock["digest"]}))
            return 0
        if args.command == "apply":
            if not args.plan_file or not args.approve:
                parser.error("apply requires --plan-file and --approve")
            plan = json.loads(args.plan_file.read_text(encoding="utf-8"))
            result = apply_plan(lock, plan, approved_digest=args.approve, credentials={
                "civitai": os.environ.get("CIVITAI_TOKEN", ""), "huggingface": os.environ.get("HF_TOKEN", "")})
        else:
            if not args.root or not args.workspace:
                parser.error("audit, plan and verify require --root and --workspace")
            host = discover(args.root, args.python)
            if args.command == "verify":
                result = verify(lock, host, args.workspace, args.url, os.environ.get("COMFY_TOKEN", ""), additional=args.model_path)
            else:
                result = make_plan(lock, host, args.workspace, seeds=args.seeds, additional=args.model_path, runtime=args.prepare_runtime, bootstrap_python=args.bootstrap_python)

        if args.output:
            atomic_json(args.output, result)
        print(json.dumps(result, indent=2))
        if args.command == "verify":
            return 0 if result["ready"] else 2
        return 2 if result.get("blockers") else 0
    except (SetupError, ValueError, OSError) as error:
        
        message = str(error) if isinstance(error, SetupError) else "The input or release files could not be read or validated"
        print(json.dumps({"ready": False, "error": message}), file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
