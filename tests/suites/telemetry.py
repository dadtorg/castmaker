""""""
import pytest
from fastapi.testclient import TestClient

from server import telemetry
from server.app import create_app

@pytest.fixture(autouse=True)
def _clean_ring():
    telemetry.reset()
    yield
    telemetry.reset()

def test_route_of_masks_ids_so_routes_group_together():
    assert telemetry.route_of("/api/studio/cards/card_1a2b3c4d5e6f") == "/api/studio/cards/{id}"
    assert telemetry.route_of("/api/studio/media/renders/0123456789ab.jpg") == "/api/studio/media/renders/{id}.jpg"

def test_record_many_clamps_and_ignores_malformed_rows():
    kept = telemetry.record_many([
        {"route": "/api/studio/cards", "method": "GET", "status": 200, "ms": 12.34},
        {"route": "", "method": "GET", "status": 200, "ms": 1},  
        "not-a-dict",  
        {"route": "/api/studio/cards", "method": "GET", "status": 200, "ms": 99_999_999},  
    ], source="browser")
    assert kept == 2
    report = telemetry.report()
    assert report["events"] == 2
    slow = [row for row in report["routes"] if row["route"] == "/api/studio/cards"]
    assert slow and slow[0]["max_ms"] == 600_000.0

def test_report_computes_p50_p95_and_errors_per_route():
    for status, ms in [(200, 10), (200, 20), (200, 30), (500, 999)]:
        telemetry.record(source="server", route="/api/studio/scenes/{id}", method="GET", status=status, ms=ms)
    report = telemetry.report()
    row = next(r for r in report["routes"] if r["route"] == "/api/studio/scenes/{id}")
    assert row["calls"] == 4
    assert row["errors"] == 1
    assert row["p50_ms"] > 0
    assert len(report["slow"]) == 1  

def test_report_detects_a_burst_on_one_route():
    for i in range(telemetry.BURST_MIN):
        telemetry.record(source="server", route="/api/studio/jobs", method="GET", status=200,
                          ms=1, at=1000.0 + i * 0.1)
    report = telemetry.report()
    assert any(b["route"] == "/api/studio/jobs" for b in report["bursts"])

def test_reset_clears_the_ring():
    telemetry.record(source="server", route="/x", method="GET", status=200, ms=1)
    assert telemetry.report()["events"] == 1
    telemetry.reset()
    assert telemetry.report()["events"] == 0

def test_server_middleware_records_every_request():
    app = create_app()
    host = app.state.studio
    host.module.install()
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
    report = telemetry.report()
    assert any(row["source"] == "server" for row in report["routes"])

def test_client_route_ingests_browser_batches_and_report_reads_them_back():
    app = create_app()
    app.state.studio.module.install()
    with TestClient(app) as client:
        posted = client.post("/api/studio/ops/telemetry/client", json={"events": [
            {"route": "/api/studio/cards", "method": "GET", "status": 200, "ms": 5, "at": 0},
        ]})
        assert posted.status_code == 200, posted.text
        assert posted.json()["kept"] == 1
        report = client.get("/api/studio/ops/telemetry/report").json()
        assert report["events"] >= 1
        assert client.post("/api/studio/ops/telemetry/reset").json() == {"ok": True}

        after = client.get("/api/studio/ops/telemetry/report").json()["events"]
        assert after <= 2
