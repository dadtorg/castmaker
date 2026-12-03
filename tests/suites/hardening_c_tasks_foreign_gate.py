""""""
from __future__ import annotations

import time
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from farm.runpod import jobs, managed_preflight, managed_walk, preflight, simulate
from server.app import create_app

SETTINGS: dict[str, str] = {"RUNPOD_API_KEY": "rpa_" + "x" * 20}

@pytest.fixture
def env(monkeypatch):
    """"""
    held = dict(SETTINGS)
    monkeypatch.setattr("installer.environment.load", lambda: dict(held))
    monkeypatch.setattr("server.routes.environment.load", lambda: dict(held))
    return held

@pytest.fixture
def client(env):
    with TestClient(create_app()) as made:
        yield made

@pytest.fixture(autouse=True)
def _ready_preflight(monkeypatch):
    """"""
    monkeypatch.setattr(preflight, "run", lambda settings: preflight.Report(rows=[]))

@pytest.fixture(autouse=True)
def _no_job_left_running():
    yield
    for kind in ("provision", "stock"):
        for _ in range(200):
            held = jobs.read(kind)
            if held is None or held.state != jobs.RUNNING:
                break
            time.sleep(0.02)
        try:
            jobs.forget(kind)
        except jobs.JobError:
            pass

def settle(kind: str, *, limit: float = 10.0):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        held = jobs.read(kind)
        if held is not None and held.state != jobs.RUNNING:
            return held
        time.sleep(0.02)
    raise AssertionError(f"the {kind} job never finished")

FOREIGN = [
    {"kind": "volume", "id": "vol-a", "name": "castden-old", "monthly_usd": 3.5},
    {"kind": "volume", "id": "vol-b", "name": "castden-older", "monthly_usd": 2.0},
]

def _fake_plan(settings):
    return Mock(), Mock(), {"foreign": FOREIGN}

class TestForeignDiskGate:
    def test_refuses_without_an_acknowledgment(self, client, monkeypatch):
        monkeypatch.setattr(managed_preflight, "foreign_volume_ids",
                            lambda settings: ["vol-a", "vol-b"])
        monkeypatch.setattr(managed_preflight, "_plan", _fake_plan)

        def forbidden(*_a, **_k):
            raise AssertionError("the walk started although nothing was acknowledged")
        monkeypatch.setattr(managed_walk, "stock", forbidden)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "stock_drive", "confirm": "stock_drive"})
        assert answer.status_code == 409, answer.text
        body = answer.json()["error"]
        assert body["code"] == "conflict"
        assert "already has Castmaker disks" in body["message"]
        assert "monthly cost" in body["message"]
        detail = body["detail"]
        assert detail["kind"] == "stock_drive"
        assert detail["acknowledge"] == ["vol-a", "vol-b"]
        rows = {row["id"]: row for row in detail["foreign"]}
        assert rows["vol-a"] == {"kind": "volume", "id": "vol-a",
                                 "name": "castden-old", "monthly_usd": 3.5}
        assert rows["vol-b"]["monthly_usd"] == 2.0

    def test_a_partial_acknowledgment_still_refuses(self, client, monkeypatch):
        monkeypatch.setattr(managed_preflight, "foreign_volume_ids",
                            lambda settings: ["vol-a", "vol-b"])
        monkeypatch.setattr(managed_preflight, "_plan", _fake_plan)
        answer = client.post(
            "/api/setup/tasks",
            json={"kind": "stock_drive", "confirm": "stock_drive",
                  "acknowledge_foreign": ["vol-a"]})
        assert answer.status_code == 409

    def test_passes_the_acknowledgment_through_to_the_walk(self, client, monkeypatch):
        monkeypatch.setattr(managed_preflight, "foreign_volume_ids",
                            lambda settings: ["vol-a", "vol-b"])
        monkeypatch.setattr(managed_preflight, "_plan", _fake_plan)
        captured = {}

        def stock(settings, progress, *, acknowledge_foreign=None, **_kw):
            captured["acknowledge_foreign"] = acknowledge_foreign
            return {}
        monkeypatch.setattr(managed_walk, "stock", stock)

        answer = client.post(
            "/api/setup/tasks",
            json={"kind": "stock_drive", "confirm": "stock_drive",
                  "acknowledge_foreign": ["vol-b", "vol-a"]})
        assert answer.status_code == 200, answer.text
        ended = settle("stock")
        assert ended.state == jobs.DONE
        assert sorted(captured["acknowledge_foreign"]) == ["vol-a", "vol-b"]

    def test_never_asked_once_a_disk_is_already_recorded(self, client, monkeypatch):
        """"""
        monkeypatch.setattr(managed_preflight, "foreign_volume_ids",
                            lambda settings: [])

        def forbidden(*_a, **_k):
            raise AssertionError("_plan was asked with nothing foreign to report")
        monkeypatch.setattr(managed_preflight, "_plan", forbidden)

        def run(settings, progress, *, acknowledge_foreign=None, **_kw):
            return {}
        monkeypatch.setattr(managed_walk, "run", run)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code == 200, answer.text
        settle("provision")

    def test_acknowledge_foreign_must_be_a_list_of_strings(self, client):
        answer = client.post(
            "/api/setup/tasks",
            json={"kind": "stock_drive", "confirm": "stock_drive",
                  "acknowledge_foreign": "vol-a"})
        assert answer.status_code >= 400
        assert "acknowledge_foreign" in answer.json()["error"]["message"]

    def test_an_error_asking_about_foreign_disks_never_refuses_the_route(
            self, client, monkeypatch):
        """"""
        def broken(settings):
            raise RuntimeError("synthetic provider hiccup")
        monkeypatch.setattr(managed_preflight, "foreign_volume_ids", broken)

        def run(settings, progress, *, acknowledge_foreign=None, **_kw):
            return {}
        monkeypatch.setattr(managed_walk, "run", run)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code == 200, answer.text
        settle("provision")

class TestForeignResourceErrorInsideTheJob:
    def test_becomes_a_failed_job_carrying_its_message(self, client, monkeypatch):
        from installer.managed.orchestrator import ForeignResourceError

        monkeypatch.setattr(managed_preflight, "foreign_volume_ids",
                            lambda settings: [])

        def run(settings, progress, *, acknowledge_foreign=None, **_kw):
            raise ForeignResourceError(
                "This RunPod account already has Castmaker disks.", foreign=[])
        monkeypatch.setattr(managed_walk, "run", run)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code == 200, answer.text
        ended = settle("provision")
        assert ended.state == jobs.FAILED
        assert "already has Castmaker disks" in ended.error

class TestRehearsalRefusesForReal:
    @pytest.fixture(autouse=True)
    def _rehearsing(self, env):
        env["CASTDEN_SIMULATE_PROVISION"] = "1"

    def test_a_fail_row_from_local_refusals_refuses_the_route(
            self, client, monkeypatch):
        monkeypatch.setattr(
            preflight, "local_refusals",
            lambda settings: [preflight.Row(
                "downloads", "Model downloads", preflight.FAIL,
                "Some model files need an account: a Civitai token is "
                "required and none is set.")])

        def forbidden(*_a, **_k):
            raise AssertionError("a rehearsal ran past a refusal")
        monkeypatch.setattr(simulate, "provision_pod", forbidden)
        monkeypatch.setattr(simulate, "stock", forbidden)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code == 409, answer.text
        body = answer.json()["error"]
        assert "Renting was refused before anything started:" in body["message"]
        assert body["detail"]["blocking"] == ["downloads"]

    def test_a_qualified_release_and_a_key_let_the_rehearsal_proceed(
            self, client, monkeypatch):
        monkeypatch.setattr(
            preflight, "local_refusals",
            lambda settings: [preflight.Row(
                "release", "Renderer release", preflight.PASS,
                "Rented renderer release 1 is qualified.")])
        monkeypatch.setattr(simulate, "_sleep", lambda *_a: None)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code == 200, answer.text
        ended = settle("provision")
        assert ended.state == jobs.DONE
        assert ended.result.get("simulated") is True

    def test_the_foreign_disk_gate_is_never_asked_while_rehearsing(
            self, client, monkeypatch):
        monkeypatch.setattr(preflight, "local_refusals", lambda settings: [])
        monkeypatch.setattr(simulate, "_sleep", lambda *_a: None)

        def forbidden(*_a, **_k):
            raise AssertionError("a rehearsal asked the provider about "
                                 "foreign disks")
        monkeypatch.setattr(managed_preflight, "foreign_volume_ids", forbidden)

        answer = client.post("/api/setup/tasks",
                             json={"kind": "stock_drive", "confirm": "stock_drive"})
        assert answer.status_code == 200, answer.text
        settle("stock")
