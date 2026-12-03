""""""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

class LinkError(RuntimeError):
    pass

def renderer_link(data_root: Path) -> dict[str, Any]:
    from .orchestrator import InstallationError, release_images
    from .store import ManagedStore
    from .modules import qualifying_run

    store = ManagedStore(Path(data_root))
    if not store.database.exists():
        raise LinkError("This data folder holds no managed installation.")
    if qualifying_run(store) is None:
        raise LinkError("This installation has no qualified drive yet. Run the RunPod installation first.")
    settings = store.read_settings()
    try:
        images = release_images()
    except InstallationError as error:
        raise LinkError(str(error)) from None
    wanted = {"volume_id": settings.get("volume_id"), "data_center": settings.get("data_center_id"),
              "volume_gb": settings.get("volume_size_gb"), "agent_token": settings.get("agent_token"),
              "comfy_web_password": settings.get("comfy_web_password"), "comfy_token": settings.get("comfy_token"),
              "account_id": settings.get("account_id")}
    missing = sorted(key for key, value in wanted.items() if value in (None, ""))
    if missing:
        raise LinkError("The installation record lacks: " + ", ".join(missing))
    if wanted["comfy_token"] == wanted["agent_token"]:
        raise LinkError("The renderer token and the agent token must differ.")
    return {"schema": 1, "image": images["renderer"], "image_version": images["version"], **wanted}

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print this installation's renderer link as JSON (contains secrets).")
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(renderer_link(args.data_dir)))
        return 0
    except Exception as error:  # noqa: BLE001 -- one sentence, never a traceback carrying values
        print(json.dumps({"error": str(error) if isinstance(error, LinkError) else "The installation record could not be read."}),
              file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
