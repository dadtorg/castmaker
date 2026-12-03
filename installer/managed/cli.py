""""""
from __future__ import annotations

import argparse
import getpass
import json
import os
from pathlib import Path
import sys

from installer.runtime import data_directory
from .models import load_manifest, load_module_manifest, preflight_access, ModelAccessError, ModelManifestError
from .orchestrator import Installer, InstallationError, read_json, release_images
from .planning import PlanError
from .provider import ProviderError, RunPod
from .agent import AgentError
from .proof import ProofError
from .store import ManagedStore, StoreError

PAID_COMMANDS = frozenset({"install", "resume", "repair", "module-install"})

def parser() -> argparse.ArgumentParser:
    value = argparse.ArgumentParser(prog="npm run setup -- runpod", description="Install and qualify a managed RPG renderer.")

    value.add_argument("command", choices=["plan", "install", "resume", "repair", "status", "stop", "adopt", "module-plan", "module-install", "module-status", "module-stop"])
    value.add_argument("--manifest", type=Path, help="Compatible model manifest for a module command")
    value.add_argument("--volume", help="adopt: the id of an existing Castmaker disk on this account")
    value.add_argument("--accept-host", action="append", default=[],
                       help="module commands: a download host the module declares, accepted (repeat per host)")
    value.add_argument("--data-dir", type=Path, default=None, help="Private application data folder outside the checkout")
    value.add_argument("--key-file", type=Path, help="Read the RunPod key from a private file")
    value.add_argument("--model-key-file", type=Path, help="Read model-download access from a private file")
    value.add_argument("--max-cost", type=float, default=8, help="Maximum installation spend in USD (default: 8)")
    value.add_argument("--max-hourly", type=float, default=2, help="Maximum GPU hourly rate (default: 2)")
    value.add_argument("--region", help="Use an explicitly selected compatible data center")
    value.add_argument("--min-vram", type=int, default=24, help="Minimum renderer VRAM in GB (default: 24)")
    value.add_argument("--yes", action="store_true", help="Start the displayed plan within the supplied limits")
    value.add_argument("--qualify-candidate", action="store_true", help="Explicitly test unqualified candidate images within the displayed spend limits")
    value.add_argument("--json", action="store_true", help="Print structured, credential-free results")
    value.add_argument("--keep-running", action="store_true", help="Keep the renderer until its bounded idle/deadline protection releases it")
    value.add_argument("--acknowledge-existing", action="store_true",
                       help="Confirm creating a separate disk when this RunPod account already has Castmaker disks this computer did not create")
    return value

def civitai_variable() -> str:
    """"""
    return "CIVITAI_TOKEN" if os.environ.get("CIVITAI_TOKEN", "").strip() else "CIVITAI_API_KEY"

def credential(path: Path | None, environment_name: str, saved: str, prompt: str, *, interactive: bool) -> str:
    if path is not None:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
            raise InstallationError("Credential input must be a small regular private file.")
        if os.name != "nt" and path.stat().st_mode & 0o077:
            raise InstallationError("Credential files must be readable only by their owner.")
        return path.read_text(encoding="utf-8").strip()
    value = os.environ.get(environment_name, "").strip() or saved
    if not value and interactive:
        if os.name == "nt" and sys.stdin is not sys.__stdin__:

            raise InstallationError(
                f"A hidden prompt is not available here. Set {environment_name}, or pass "
                "--key-file/--model-key-file with a private file holding the key.")
        value = getpass.getpass(prompt).strip()
    return value

def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        root = args.data_dir or data_directory(dict(os.environ))

        if args.command in {"status", "module-status"}:
            store = ManagedStore(root)
        else:
            store = ManagedStore.initialize(root)
        module = None
        if args.command.startswith("module-"):
            if not args.manifest:
                raise InstallationError("Choose a model manifest with --manifest for this module command.")
            module = load_module_manifest(args.manifest)
        elif args.manifest:
            raise InstallationError("Use a module command when selecting a model manifest.")
        latest = store.latest_run("module:" + module["module"] if module else "setup")
        settings = store.read_settings()
        if args.command in {"status", "module-status"}:
            report = {"workspace_id": store.workspace_id, "run": latest,
                      "configured": {"runpod": bool(settings.get("runpod_api_key")), "model_download": bool(settings.get("civitai_token"))}}
            if latest:
                report["events"] = store.events(latest["id"], limit=30)
            print(json.dumps(report, indent=2))
            return 0
        key = credential(args.key_file, "RUNPOD_API_KEY", settings.get("runpod_api_key", ""),
                         "RunPod API key (hidden): ", interactive=sys.stdin.isatty())
        if not key:
            raise InstallationError("Supply a RunPod key through the hidden prompt, RUNPOD_API_KEY or --key-file.")
        api = RunPod(key)
        account = api.account()
        if settings.get("account_id") not in (None, "", account["id"]):
            raise InstallationError("Use a separate data folder for this different RunPod account.")
        
        store.write_settings({"runpod_api_key": key, "account_id": account["id"]})
        output = (lambda message: print(message, file=sys.stderr, flush=True)) if args.json else (lambda message: print(message, flush=True))
        installer = Installer(store, api, emit=output)
        if args.command == "adopt":

            if not args.volume:
                raise InstallationError("Name the disk to adopt with --volume <id>.")
            if settings.get("volume_id") and settings["volume_id"] != args.volume:
                raise InstallationError("This installation already records a different disk. Use a separate data folder to adopt another.")
            volume = api.volume(args.volume)
            name = str(volume.get("name") or "")
            if volume.get("id") != args.volume or not name.startswith("castden-") or not volume.get("dataCenter"):
                raise InstallationError("That disk is not a Castmaker disk on this account. Nothing was changed.")
            store.write_settings({"volume_id": volume["id"], "data_center_id": volume["dataCenter"]})
            print(json.dumps({"adopted": volume["id"], "data_center": volume["dataCenter"], "size_gb": volume.get("size")}, indent=2)
                  if args.json else
                  f"Adopted disk {volume['id']} ({volume.get('size')} GB, {volume['dataCenter']}). Nothing was rented. "
                  "Run install to verify its files and qualify the renderer on it.")
            return 0
        if args.command in {"stop", "module-stop"}:
            if not latest:
                print("No managed installation resources are recorded here.")
                return 0
            result = installer.request_stop(latest["id"])
            print(json.dumps(result, indent=2) if args.json else result["said"])
            return 0
        if args.command in {"install", "resume"} and latest and latest["status"] == "succeeded":
            receipt = read_json(store.directory / "runs" / latest["id"] / "complete.json")
            api.volume(receipt["volume_id"])
            print(json.dumps(receipt, indent=2) if args.json else "RPG installation is already qualified. Use repair for an explicit fresh verification.")
            return 0
        model_key = credential(args.model_key_file, civitai_variable(), settings.get("civitai_token", ""),
                               "Model-download API key (hidden): ", interactive=sys.stdin.isatty() and args.command not in {"plan", "module-plan"})
        if model_key:
            store.write_settings({"civitai_token": model_key})

        if args.command in PAID_COMMANDS and not model_key:
            raise InstallationError(
                "Connect model-download access before installing. Pass --model-key-file with a "
                "private file holding the key, or set CIVITAI_TOKEN. No resources were created.")
        if module is not None:
            from .modules import module_plan, module_install
            plan = module_plan(store, api, module, max_total=args.max_cost, max_hourly=args.max_hourly,
                               accepted_origins=args.accept_host)
            if args.command == "module-plan":
                print(json.dumps(plan, indent=2))
                return 0
            output("Checking module model access before creating paid compute.")
            preflight_access(module, {"civitai": model_key}, accepted_origins=args.accept_host)
            output(f"Model installation limit: ${plan['max_total']:.2f}. Existing drive: {plan['data_center']}.")
            output(f"Download compute: ${plan['download']['hourly']:.2f}/hour. Rendering configuration is handled by the module package.")
            if not args.yes and (not sys.stdin.isatty() or input("Install these model files? [y/N] ").strip().lower() not in {"y", "yes"}):
                output("No resources were created.")
                return 0
            result = module_install(store, api, module, plan, output, accepted_origins=args.accept_host)
            print(json.dumps(result, indent=2) if args.json else "Module model files are verified on the drive. Download compute is released.")
            return 0
        resume_id = latest["id"] if latest and latest["status"] not in {"succeeded", "cancelled"} else None
        saved_plan = store.directory / "runs" / resume_id / "plan.json" if resume_id else None
        if args.command != "plan" and saved_plan and saved_plan.exists():
            plan = read_json(saved_plan)
            if (plan["max_total"] > args.max_cost or plan["max_hourly"] > args.max_hourly
                    or (args.region and plan["data_center"] != args.region)):
                raise InstallationError("The saved plan conflicts with the requested limits or region. Run status and resume with the saved limits; no new resources were requested.")
            output("Resuming the saved plan and its original spending limit.")
        else:
            plan = installer.quote(max_total=args.max_cost, max_hourly=args.max_hourly, data_center=args.region, min_vram=args.min_vram)
        if args.command == "plan":
            print(json.dumps(plan, indent=2))
            return 0
        images = plan.get("images") or release_images(allow_candidate=args.qualify_candidate)
        output("Checking model access before creating any paid resources.")
        preflight_access(load_manifest("rpg"), {"civitai": model_key})
        output(f"Available credit: ${plan['balance']:.2f}. Limit for this rental: ${plan['max_total']:.2f}.")
        output(f"Drive: {plan['volume_size_gb']} GB in {plan['data_center']} (${plan['volume_monthly_usd']:.2f}/month retained storage).")
        output(f"Download compute: ${plan['download']['hourly']:.2f}/hour. Rendering: {plan['render'][0]['id']} at ${plan['render'][0]['hourly']:.2f}/hour.")
        foreign_volumes = [item for item in plan.get("foreign", []) if item.get("kind") == "volume"]
        acknowledge_foreign = None
        if foreign_volumes:
            ids = sorted(item["id"] for item in foreign_volumes)
            output("This RunPod account already has Castmaker disks that this computer did not create: " + ", ".join(ids) + ".")
            if args.acknowledge_existing:
                acknowledge_foreign = ids
            else:
                output("Add --acknowledge-existing to confirm creating a separate disk, or delete the old ones at "
                       "https://console.runpod.io/user/storage and plan again.")
        if not args.yes:
            if not sys.stdin.isatty() or input("Start this installation? [y/N] ").strip().lower() not in {"y", "yes"}:
                output("No resources were created. Use --yes to execute within these limits.")
                return 0

        result = installer.install(plan=plan, images=images, run_id=resume_id, keep_running=args.keep_running,
                                   acknowledge_foreign=acknowledge_foreign, allow_reattach=args.command != "repair")
        if args.json:
            print(json.dumps(result, indent=2))
        elif result.get("reattach_of"):
            print("The rendering machine is running again on the existing, already-qualified drive. "
                  "No new frames were rendered this run. Compute is released unless explicitly retained.")
        else:
            print("RPG installation qualified. Test frames are verified and saved; compute is released unless explicitly retained.")
        return 0
    except (InstallationError, ProviderError, StoreError, PlanError, ModelAccessError, ModelManifestError, AgentError, ProofError) as error:
        print(f"Castmaker: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Installation interrupted. Progress and model files are retained; run resume to continue.", file=sys.stderr)
        return 130

if __name__ == "__main__":
    raise SystemExit(main())
