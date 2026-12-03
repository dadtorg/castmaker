""""""
import copy
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
import pytest
from installer.local_comfy.contracts import build_lock, downloader
from server import readiness_routes
from server.app import ApiError, envelope

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(readiness_routes.router, prefix="/api")
    @app.exception_handler(ApiError)
    async def error(request, exc):
        return JSONResponse(envelope(exc.code, exc.message, exc.detail), status_code=exc.status)
    def forbidden():
        raise AssertionError("Host reports must never access or mutate readiness state")
    monkeypatch.setattr(readiness_routes, "get_service", forbidden)
    return TestClient(app, base_url="http://127.0.0.1")

@pytest.fixture
def report():
    lock = build_lock(ROOT / "packages/rpg")
    return {"schema": 1, "requirements_digest": lock["digest"],
            "manifest_sha256": downloader().manifest_digest(lock["models"]),
            "checks": [{"id": row["id"], "passed": True} for row in lock["workflows"]],
            "ready": True, "models_verified": True, "nvidia_available": True,
            "runtime_version_matches": True, "installation_bound": True,
            "queue_idle": True, "render_qualified": False, "verified_at": 1}

def test_download_is_actual_standalone_zipapp(client, tmp_path):
    response = client.get("/api/setup/comfy-helper")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "castden-comfy-setup.pyz" in response.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        lock = json.loads(archive.read("installer/local_comfy/requirements.lock.json"))
        assert lock == build_lock(ROOT / "packages/rpg")
        assert archive.read("installer/local_comfy/_model_install.py") == (ROOT / "infra/runpod/image/model_install.py").read_bytes()
    artifact = tmp_path / "helper.pyz"; artifact.write_bytes(response.content)
    result = subprocess.run([sys.executable, "-I", str(artifact), "--help"], cwd=tmp_path, text=True, capture_output=True)
    assert result.returncode == 0 and "--approve" in result.stdout
    audit = subprocess.run([sys.executable, "-I", str(artifact), "audit", "--root", str(tmp_path / "missing-comfy"), "--workspace", str(tmp_path / "managed")], cwd=tmp_path, text=True, capture_output=True)
    assert audit.returncode == 2
    assert "source directory" in json.loads(audit.stderr)["error"]
    assert not (tmp_path / "managed").exists()

def test_valid_evidence_never_changes_readiness_or_claims_render(client, report):
    response = client.post("/api/setup/comfy-report", json={"report": report})
    assert response.status_code == 200
    assert response.json()["accepted"] and response.json()["prepared"]
    assert response.json()["render_qualified"] is False
    assert "ready" not in response.json()

@pytest.mark.parametrize("mutation,status", [
    (lambda r: r.update(requirements_digest="0" * 64), 409),
    (lambda r: r.update(manifest_sha256="0" * 64), 409),
    (lambda r: r.update(schema=True), 422),
    (lambda r: r.update(checks=r["checks"][:-1]), 422),
    (lambda r: r["checks"][0].update(passed="true"), 422),
    (lambda r: r["checks"][0].update(id="foreign-recipe"), 422),
    (lambda r: r["checks"][0].update(host="private-local-file"), 422),
    (lambda r: r["checks"].append(copy.deepcopy(r["checks"][0])), 422),
])
def test_mismatched_and_tampered_workflow_evidence_rejected(client, report, mutation, status):
    mutation(report)
    response = client.post("/api/setup/comfy-report", json={"report": report})
    assert response.status_code == status

@pytest.mark.parametrize("field", ["ready", "models_verified", "nvidia_available", "runtime_version_matches", "installation_bound"])
def test_missing_host_check_does_not_pass_preparation(client, report, field):
    report.pop(field)
    response = client.post("/api/setup/comfy-report", json={"report": report})
    assert response.status_code == 200 and not response.json()["prepared"]

def test_untrusted_extra_private_report_data_never_echoed(client, report):
    report["private"] = {"path": "/private/user/example", "credential": "fixture-credential"}
    response = client.post("/api/setup/comfy-report", json={"report": report})
    assert "fixture-credential" not in response.text and "/private" not in response.text
