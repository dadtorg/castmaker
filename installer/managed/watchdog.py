""""""
from __future__ import annotations

import argparse
import time
from pathlib import Path

from .provider import ProviderError, RunPod
from .store import ManagedStore, Conflict
from .orchestrator import read_json, save_json, Installer, InstallationError, released_mark

def watch(data_root: Path, run_id: str, *, wait=time.sleep, clock=time.time) -> None:
    store = ManagedStore(data_root)
    directory = store.directory / "runs" / run_id
    while True:
        try:
            if not (directory / "plan.json").exists() and not any(item["kind"] == "pod" for item in store.intents(run_id)):
                return
            plan = read_json(directory / "plan.json")
            complete = directory / "complete.json"
            if complete.exists() and read_json(complete).get("compute") == "released":
                return
            settings = store.read_settings()
            api = RunPod(settings["runpod_api_key"])
            account = api.account()
            if account["id"] != plan["account_id"]:
                wait(30)
                continue
            expired = clock() >= plan["deadline_at"] or account["balance"] < 1
            spent = plan["balance"] - account["balance"] >= plan["max_total"]
            if store.cancellation_requested(run_id):
                verifier = Installer(store, api)
                verifier.run_id = run_id
                try:
                    with store.exclusive() as verifier.fence:
                        verifier.finish_stop()
                    return
                except Conflict:
                    if not (expired or spent):
                        wait(2)
                        continue
            if not (expired or spent):
                wait(30)
                continue
            intents = store.intents(run_id)
            plan = read_json(directory / "plan.json")
            if clock() < plan["deadline_at"] and account["balance"] >= 1 and plan["balance"] - account["balance"] < plan["max_total"]:
                wait(30)
                continue
            pods = None
            verifier = Installer(store, api)
            pending = False
            for intent in intents:
                if intent["kind"] != "pod" or intent["status"] not in {"submitted", "ambiguous", "succeeded"}:
                    continue
                if intent["resource_id"]:
                    try:
                        matches = [api.pod(intent["resource_id"])]
                    except ProviderError as error:
                        if error.status != 404:
                            pending = True
                        continue
                else:
                    if pods is None:
                        pods = api.pods()
                    matches = [pod for pod in pods if pod.get("name") == intent["resource_name"]]
                    if len(matches) != 1:
                        pending = True
                        continue
                for pod in matches:
                    try:
                        observed = api.pod(pod["id"])
                        verifier._verify_resource(intent, observed)
                    except (ProviderError, InstallationError):
                        pending = True
                        continue
                    try:
                        api.terminate_pod(pod["id"])
                    except ProviderError as error:
                        if error.status != 404:
                            pending = True
                            continue
                    try:
                        api.pod(pod["id"])
                        pending = True
                    except ProviderError as error:
                        if error.status != 404:
                            pending = True
            if not pending:
                store.event(run_id, "deadline_release", "The independent deadline check confirms managed compute is absent.")
                save_json(directory / "released.json", released_mark(plan, intents))
                return
        except Exception:
            
            print("Compute protection is reconnecting to verify saved resources.", flush=True)
        wait(15)

def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor an existing installer run deadline.")
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    
    import os
    location = ManagedStore(args.data_dir).directory / "runs" / args.run_id
    fd = os.open(location / "watchdog.lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.seek(0, 2) == 0:
                lock.write(b"\0")
                lock.flush()
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return
        else:
            import fcntl
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return
        watch(args.data_dir, args.run_id)

if __name__ == "__main__":
    main()
