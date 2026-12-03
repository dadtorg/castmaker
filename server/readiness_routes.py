""""""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body

from server.app import ApiError
from server.readiness import ConfigurationConflict, ReadinessError, get_service
from server.readiness_store import StorageError

router = APIRouter()

def _call(method: str, *args: Any) -> dict[str, Any]:
    try:
        return getattr(get_service(), method)(*args)
    except ConfigurationConflict as exc:
        raise ApiError("conflict", str(exc), detail={"configuration_revision": exc.revision}) from None
    except ReadinessError as exc:
        raise ApiError("invalid", str(exc)) from None
    except StorageError as exc:
        raise ApiError("conflict", str(exc), detail={"action": "run_setup"}) from None

@router.get("/readiness")
def read_readiness() -> dict[str, Any]:
    return _call("snapshot")

@router.post("/readiness/configure")
def configure_readiness(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    return _call("configure", payload)

def _check(payload: dict[str, Any]) -> dict[str, Any]:
    if set(payload) - {"component"} or not isinstance(payload.get("component", "all"), str):
        raise ApiError("invalid", "Provide only the component to reconnect.")
    return _call("check", payload.get("component", "all"))

@router.post("/readiness/check")
def check_readiness(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    return _check(payload)

@router.post("/readiness/reconnect")
def reconnect_readiness(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    return _check(payload)

@router.get("/setup/comfy-helper")
def comfy_helper():
    import tempfile
    from pathlib import Path
    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask
    from installer.local_comfy.contracts import build_lock
    from installer.local_comfy.cli import build_bundle
    import shutil
    directory = Path(tempfile.mkdtemp(prefix="castden-helper-"))
    try:
        lock = build_lock(Path(__file__).resolve().parents[1] / "packages/rpg")
        path = build_bundle(directory / "castden-comfy-setup.pyz", lock)
        return FileResponse(path, filename=path.name, media_type="application/zip",
                            background=BackgroundTask(shutil.rmtree, directory),
                            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
    except Exception:
        shutil.rmtree(directory)
        raise ApiError("conflict", "The helper could not be packaged. Repair the application files and retry.") from None

@router.post("/setup/comfy-report")
def comfy_report(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from pathlib import Path
    from installer.local_comfy.contracts import build_lock
    report = payload.get("report")
    if set(payload) != {"report"} or not isinstance(report, dict) or type(report.get("schema")) is not int or report.get("schema") != 1:
        raise ApiError("invalid", "Choose a verification report from the Castmaker helper.")
    lock = build_lock(Path(__file__).resolve().parents[1] / "packages/rpg")
    if report.get("requirements_digest") != lock["digest"]:
        raise ApiError("conflict", "This report belongs to different theme requirements. Download the current helper and verify again.")
    from installer.local_comfy.host import downloader
    if report.get("manifest_sha256") != downloader().manifest_digest(lock["models"]):
        raise ApiError("conflict", "This report uses a different model manifest. Run the current helper again.")
    checks = report.get("checks")
    expected = {row["id"] for row in lock["workflows"]}
    if not isinstance(checks, list) or len(checks) != len(expected) or any(not isinstance(c, dict) or set(c) != {"id", "passed"} or type(c["passed"]) is not bool or not isinstance(c["id"], str) for c in checks) or {c["id"] for c in checks} != expected:
        raise ApiError("invalid", "This report does not contain the expected workflow checks.")
    ready = all(c["passed"] for c in checks) and all(report.get(k) is True for k in ("ready", "models_verified", "nvidia_available", "runtime_version_matches", "installation_bound"))

    return {"accepted": True, "prepared": ready, "render_qualified": False,
            "message": "Preparation checks passed. Continue to the connection address for live verification." if ready else "The helper reports unfinished preparation. Review its checks, repair, and verify again before connecting."}
