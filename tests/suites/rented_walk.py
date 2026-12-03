""""""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from farm.runpod import fleet, jobs, managed_walk, preflight
from installer.managed.orchestrator import InstallationError
from farm.runpod.client import Gpu
from server.app import create_app

KEY = "rpa_a_key_that_never_reaches_a_message"

class FakeProvider(fleet.Provider):
    """"""

    def __init__(self, *, balance: float = 25.0) -> None:

        super().__init__(KEY)
        self._balance = balance
        self.created: list[dict[str, Any]] = []
        self.terminated: list[str] = []
        self.stopped: list[str] = []
        self._pods: dict[str, dict[str, Any]] = {}
        self._volumes: list[dict[str, Any]] = []

    def balance(self) -> float:
        return self._balance

    def gpus(self) -> list[Gpu]:
        return [Gpu("NVIDIA GeForce RTX 4090", "RTX 4090", 24, 0.74, 0.34, "HIGH")]

    def pods(self) -> list[dict[str, Any]]:
        return list(self._pods.values())

    def pod(self, pod_id: str) -> dict[str, Any]:
        return self._pods.get(pod_id, {})

    public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIfakebodyforatest test"

    def ssh_keys(self) -> str:
        return self.public_key

    def create_pod(self, request: dict[str, Any]) -> dict[str, Any]:
        self.created.append(request)
        pod_id = f"pod{len(self.created)}"
        made = {
            "id": pod_id, "desiredStatus": "RUNNING", "status": "RUNNING",
            "publicIp": "203.0.113.10",
            "portMappings": {"22": 40000, "8188": 40001},
            "ports": [{"privatePort": 22, "publicPort": 40000},
                      {"privatePort": 8188, "publicPort": 40001}],
            "machine": {"gpuTypeId": "NVIDIA GeForce RTX 4090"},
            "costPerHr": 0.34,
        }
        self._pods[pod_id] = made
        return made

    def stop_pod(self, pod_id: str) -> dict[str, Any]:
        self.stopped.append(pod_id)
        held = self._pods.get(pod_id, {})
        held["desiredStatus"] = "EXITED"
        return held

    def terminate_pod(self, pod_id: str) -> dict[str, Any]:
        self.terminated.append(pod_id)
        return self._pods.pop(pod_id, {})

    def datacenters(self) -> list[dict[str, Any]]:
        return [{"id": "EU-RO-1", "name": "EU-RO-1",
                 "storageSupport": True, "networkVolumeSupport": True,
                 "gpuAvailability": [{"id": "NVIDIA GeForce RTX 4090",
                                      "availability": "HIGH"}]}]

    def catalogue(self) -> list[dict[str, Any]]:
        return [{"id": "NVIDIA GeForce RTX 4090", "name": "RTX 4090",
                 "memory": 24, "availability": "HIGH",
                 "price": {"secure": 0.74, "community": 0.34}}]

    def volumes(self) -> list[dict[str, Any]]:
        return list(self._volumes)

    def create_volume(self, *, name: str, size_gb: int,
                      datacenter: str) -> dict[str, Any]:
        made = {"id": f"vol{len(self._volumes) + 1}", "name": name,
                "size": size_gb, "dataCenterId": datacenter}
        self._volumes.append(made)
        return made

    def machines(self) -> list[dict[str, Any]]:
        return list(self._pods.values())

    def machine(self, pod_id: str) -> dict[str, Any]:
        return self._pods.get(pod_id, {})

def fake_ask(base_url: str, path: str, **_: Any) -> dict[str, Any]:
    """"""
    return _offer_of(one.name for one in fleet.wanted())

_NODE_FOR = {
    "text_encoders": ("CLIPLoader", "clip_name"),
    "vae": ("VAELoader", "vae_name"),
    "diffusion_models": ("UNETLoader", "unet_name"),
    "loras": ("LoraLoader", "lora_name"),
    "checkpoints": ("CheckpointLoaderSimple", "ckpt_name"),
}

def _offer_of(present: Any) -> dict[str, Any]:
    """"""
    held = set(present)
    offer: dict[str, Any] = {}
    for want in fleet.wanted():
        node, field_name = _NODE_FOR.get(want.folder, ("", ""))
        if not node:
            continue
        slot = offer.setdefault(node, {"input": {"required": {field_name: [[]]}}})
        if want.name in held:
            slot["input"]["required"][field_name][0].append(want.name)
    return offer

def refusing_ask(base_url: str, path: str, **_: Any) -> dict[str, Any]:
    """"""
    return {"CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [[]]}}}}

@pytest.fixture
def identity(tmp_path, monkeypatch):
    """"""
    private = tmp_path / "id_test"
    private.write_text("not a real private key\n", encoding="utf-8")
    (tmp_path / "id_test.pub").write_text(
        FakeProvider.public_key + "\n", encoding="utf-8")
    return str(private)

@pytest.fixture
def bare_env(monkeypatch):
    """"""
    monkeypatch.setattr("installer.environment.load", lambda: {})
    monkeypatch.setattr("server.routes.environment.load", lambda: {})

@pytest.fixture
def client(bare_env):
    with TestClient(create_app()) as made:
        yield made

@pytest.fixture(autouse=True)
def _no_job_left_running():
    yield
    for kind in ("provision", "download"):
        for _ in range(200):
            held = jobs.read(kind)
            if held is None or held.state != jobs.RUNNING:
                break
            time.sleep(0.02)
        try:
            jobs.forget(kind)
        except jobs.JobError:
            pass

def settle(kind: str, *, limit: float = 20.0):
    """"""
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        held = jobs.read(kind)
        if held is not None and held.state != jobs.RUNNING:
            return held
        time.sleep(0.02)
    raise AssertionError(f"the {kind} job never finished")

class TestNothingBillsUntilEveryQuestionIsAnswered:
    def test_renting_is_refused_with_no_key_and_nothing_is_created(
            self, client, monkeypatch) -> None:
        """"""
        made = FakeProvider()
        monkeypatch.setattr(fleet, "_provider", lambda *a, **k: made)
        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code >= 400
        assert "refused before anything started" in answer.json()["error"]["message"]
        assert made.created == [], "nothing may be created by a refused request"

    def test_a_missing_confirm_is_refused_before_the_preflight_runs(
            self, client) -> None:
        """"""
        for body in ({"kind": "rent_pod"},
                     {"kind": "rent_pod", "confirm": ""},
                     {"kind": "rent_pod", "confirm": "yes"}):
            answer = client.post("/api/setup/tasks", json=body)
            assert answer.status_code >= 400
            assert "confirm" in answer.json()["error"]["message"]

class TestTheOperatorWatchesItThroughTheApi:
    """"""

    def test_pressing_it_returns_at_once_and_the_work_is_readable(
            self, client, monkeypatch) -> None:
        started = threading.Event()
        release = threading.Event()

        def slow(settings, progress, **_):
            progress.say("Waiting for the machine to accept a login")
            started.set()
            release.wait(timeout=10)
            return {"address": "https://pod1-8188.proxy.runpod.net"}

        monkeypatch.setattr(managed_walk, "run", slow)
        monkeypatch.setattr(
            "farm.runpod.preflight.run",
            lambda settings: preflight.Report(rows=[
                preflight.Row("credit", "Credit", preflight.PASS, "$25.00")]),
        )

        answer = client.post("/api/setup/tasks",
                             json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert answer.status_code == 200, answer.text
        assert answer.json()["job"] == "provision"
        assert started.wait(timeout=5), "the work never began"

        live = client.get("/api/setup/job/provision").json()
        assert live["running"] is True
        assert live["step"] == "Waiting for the machine to accept a login"
        assert "Traceback" not in live["step"] and not live["step"].startswith("$")

        again = client.post("/api/setup/tasks",
                            json={"kind": "rent_pod", "confirm": "rent_pod"})
        assert again.status_code >= 400, "a second provision is a second bill"
        assert "already running" in again.json()["error"]["message"]

        release.set()
        ended = settle("provision")
        assert ended.state == jobs.DONE
        assert client.get("/api/setup/job/provision").json()["running"] is False

    def test_a_failure_arrives_as_a_sentence_not_a_stack(
            self, client, monkeypatch) -> None:
        def refuse(settings, progress, **_):
            raise InstallationError(
                "No location has a card with at least 24GB free right now.")

        monkeypatch.setattr(managed_walk, "run", refuse)
        monkeypatch.setattr(
            "farm.runpod.preflight.run",
            lambda settings: preflight.Report(rows=[
                preflight.Row("credit", "Credit", preflight.PASS, "$25.00")]),
        )
        assert client.post("/api/setup/tasks",
                           json={"kind": "rent_pod",
                                 "confirm": "rent_pod"}).status_code == 200
        settle("provision")
        answer = client.get("/api/setup/job/provision").json()
        assert answer["state"] == "failed"
        assert answer["error"].startswith("No location has a card")
        assert "Traceback" not in answer["error"]

class TestAMachineIsWatchedFromEveryScreen:
    """"""

    def test_the_watch_is_a_get_and_asks_the_provider(self, client) -> None:
        answer = client.get("/api/setup/pod")
        assert answer.status_code == 200
        body = answer.json()
        for key in ("asked", "pod_id", "status", "hourly", "anomaly"):
            assert key in body

    def test_unreachable_is_not_reported_as_nothing_rented(self, monkeypatch, client) -> None:
        """"""
        monkeypatch.setattr(
            "farm.runpod.fleet.state",
            lambda settings, **_: fleet.Machine(
                asked=False, anomaly="RunPod could not be reached."),
        )
        body = client.get("/api/setup/pod").json()
        assert body["asked"] is False
        assert body["anomaly"] != ""

    def test_stopping_needs_the_word(self, client) -> None:
        """"""
        for body in ({}, {"confirm": ""}, {"confirm": "yes"}):
            answer = client.post("/api/setup/pod/stop", json=body)
            assert answer.status_code >= 400

    def test_stopping_cancels_the_run_and_keeps_the_disk(self, monkeypatch, client) -> None:
        """"""
        asked: list[str] = []
        monkeypatch.setattr("farm.runpod.fleet.cancel",
                            lambda: asked.append("cancel"))
        monkeypatch.setattr(
            "farm.runpod.fleet.stop",
            lambda settings, **_: asked.append("stop") or fleet.Ended(
                did="stopped", pod_id="pod1", now_hourly=0.0,
                said="The machine is stopping. The disk is kept."),
        )
        answer = client.post("/api/setup/pod/stop", json={"confirm": "stop_pod"})
        assert answer.status_code == 200, answer.text
        assert asked == ["cancel", "stop"], (
            "the run is asked to stop at its next safe point AND the machine "
            "is stopped; cancelling alone leaves it billing"
        )
        assert "kept" in answer.json()["said"].lower()

class TestTheWorkIsNamedInTheRequest:
    """"""

    def test_a_body_without_a_kind_is_refused(self, client) -> None:
        answer = client.post("/api/setup/tasks", json={"confirm": "stock_drive"})
        assert answer.status_code >= 400
        assert "`kind` is required" in answer.json()["error"]["message"]

    def test_the_browser_sends_it(self) -> None:
        """"""
        wire = Path("web/src/onboard/wire.ts").read_text(encoding="utf-8")
        body = wire[wire.index("const run = useCallback"):]
        body = body[:body.index("\n\n  return {")]
        assert "kind: action.id" in body, (
            "the route names the work in the body; the caller has to put it there"
        )

class TestTheScreenReadsOneShapeWhicheverBackendIsRunning:
    """"""

    FROM_THE_MACHINE = {
        "phase": "downloading",
        "path": "models/unet/krea2_turbo_fp8_scaled.safetensors",
        "completed_bytes": 4_610_000_000,
        "total_bytes": 13_140_000_000,
        "file_index": 1,
        "file_count": 7,
        "attempt": 1,
        "connections": 7,
        "bytes_per_second": 464_100_000,
        "overall_completed_bytes": 4_610_000_000,
        "overall_total_bytes": 21_340_000_000,
    }

    def _rehearsed(self) -> dict:
        """"""
        from farm.runpod import simulate

        seen: dict[str, dict] = {}

        class Held:
            def say(self, line: str) -> None: ...
            def detail(self, **fields) -> None:
                seen["last"] = dict(fields)

        simulate._transfer(Held(), rate=simulate.MAX_SPEED)
        return seen["last"]

    def test_each_step_publishes_how_long_it_usually_takes(self) -> None:
        details: list[dict] = []

        class Held:
            def say(self, line: str) -> None: ...
            def detail(self, **fields) -> None: details.append(fields)
            def finished_step(self) -> None: ...

        publish = managed_walk._Publisher(Held(), limit=len(managed_walk.STEPS))
        publish("boot", "Waiting.", {})
        assert details[-1]["expect"] == managed_walk._EXPECT["boot"]
        publish("models", "Checking.", {"progress": {"completed_bytes": 2e9, "total_bytes": 4e9}})
        assert details[-1]["gb_done"] == 2.0 and "expect" in details[-1], "a download keeps both"
        publish("renderer", "No GPU is free.", {"waiting": {"checks": 3, "every": 15, "limit": 1800}})
        assert details[-1]["checks"] == 3 and details[-1]["check_every"] == 15 and details[-1]["waits_up_to"] == 1800
        assert all(step.expect for step in (*managed_walk.STEPS, *managed_walk.STOCK_STEPS))

    def test_both_paths_publish_the_same_field_names(self) -> None:
        real = managed_walk.telemetry(self.FROM_THE_MACHINE)
        rehearsed = self._rehearsed()
        assert set(real) <= set(rehearsed), (
            "the real walk publishes a field the rehearsal never shows, so "
            f"that part of the screen is untested: {set(real) - set(rehearsed)}")
        for name in ("gb_done", "gb_total", "mbps", "connections"):
            assert name in real, f"the real walk stopped publishing {name}"
            assert name in rehearsed, f"the rehearsal stopped publishing {name}"

    def test_both_paths_publish_the_same_types(self) -> None:
        """"""
        real = managed_walk.telemetry(self.FROM_THE_MACHINE)
        rehearsed = self._rehearsed()
        for name, value in real.items():
            assert type(value) is type(rehearsed[name]), (
                f"{name}: real {type(value).__name__} vs rehearsed "
                f"{type(rehearsed[name]).__name__}")

    def test_the_real_numbers_are_the_machines_own_and_not_recomputed(self) -> None:
        """"""
        real = managed_walk.telemetry(self.FROM_THE_MACHINE)
        assert real["gb_done"] == 4.61
        assert real["gb_total"] == 21.34, "the per-file total was used"
        assert real["mbps"] == 464.1
        assert real["connections"] == 7

    def test_a_machine_that_has_not_started_a_file_claims_nothing(self) -> None:
        """"""
        assert managed_walk.telemetry({"phase": "downloading"}) == {}
        assert managed_walk.telemetry({"overall_total_bytes": 0}) == {}
        assert managed_walk.telemetry(None) == {}
        assert managed_walk.telemetry([1, 2, 3]) == {}

    def test_a_partial_report_publishes_what_it_has(self) -> None:
        """"""
        held = managed_walk.telemetry(
            {"overall_completed_bytes": 340_000_000,
             "overall_total_bytes": 21_340_000_000})
        assert held == {"gb_done": 0.34, "gb_total": 21.34}

class TestFillingTheDiskNeverRentsACard:
    """"""

    def test_the_disk_walk_stops_after_the_models(self) -> None:
        import inspect

        from farm.runpod import managed_walk

        body = inspect.getsource(managed_walk.stock)
        assert 'stop_after="models"' in body, (
            "filling the disk must stop at the files; anything after that "
            "rung needs a graphics card the operator was told they would "
            "not be renting")

    def test_the_full_walk_does_not_stop_early(self) -> None:
        import inspect

        from farm.runpod import managed_walk

        body = inspect.getsource(managed_walk.run)
        assert "stop_after" not in body, (
            "the renting walk is the one that DOES rent a card and prove it "
            "renders; stopping it early would leave a machine nobody qualified")

    def test_the_installer_refuses_a_stop_it_does_not_implement(self) -> None:
        """"""
        from installer.managed.orchestrator import Installer, InstallationError

        with pytest.raises(InstallationError):
            Installer.install(object(), stop_after="renderer")

    def test_stopping_early_never_marks_the_setup_succeeded(self) -> None:
        """"""
        import inspect

        from installer.managed.orchestrator import Installer

        body = inspect.getsource(Installer.install)
        early = body[body.index('if stop_after == "models"'):]
        early = early[:early.index("self._say(\"renderer\"")]
        assert '"succeeded"' not in early, (
            "a disk that is merely full is not a qualified installation")
        assert '"running"' in early, "the run has to stay resumable"

class TestTheRehearsalClimbsWhatTheRealWalkClimbs:
    """"""

    def test_filling_the_disk_stops_at_the_same_rung_in_both(self, monkeypatch) -> None:
        from farm.runpod import managed_walk, simulate

        said: list[str] = []

        class Held:
            def say(self, line: str) -> None: said.append(line)
            def allow(self, seconds: float) -> None: ...
            def detail(self, **fields) -> None: ...
            def finished_step(self) -> None: ...

        monkeypatch.setattr(simulate, "_sleep", lambda *_args: None)
        simulate.stock({"CASTDEN_SIMULATE_SPEED": "60"}, Held())

        walked: list[str] = []
        for one in said:
            if not walked or walked[-1] != one:
                walked.append(one)
        wanted = [s.saying for s in managed_walk.STOCK_STEPS]
        assert walked == wanted
        beyond = ({s.saying for s in managed_walk.STEPS}
                  - {s.saying for s in managed_walk.STOCK_STEPS})
        assert not (set(said) & beyond), (
            "the rehearsal climbed a rung the real disk walk does not: "
            f"{set(said) & beyond}")

    def test_every_rung_has_a_failure_sentence(self) -> None:
        """"""
        from farm.runpod import managed_walk, simulate

        for step in (*managed_walk.STEPS, *managed_walk.STOCK_STEPS):
            assert step.id in simulate.SAYINGS, (
                f"{step.id} can fail and the rehearsal has no sentence for it")

    def test_a_named_rung_actually_fails(self, monkeypatch) -> None:
        from farm.runpod import simulate

        class Held:
            def say(self, line: str) -> None: ...
            def allow(self, seconds: float) -> None: ...
            def detail(self, **fields) -> None: ...
            def finished_step(self) -> None: ...

        monkeypatch.setattr(simulate, "_sleep", lambda *_args: None)
        with pytest.raises(simulate.Refused) as caught:
            simulate.stock({"CASTDEN_SIMULATE_SPEED": "60",
                            "CASTDEN_SIMULATE_FAIL": "boot"}, Held())
        assert "never answered its agent" in str(caught.value)

    def test_it_fails_only_when_asked(self) -> None:
        from farm.runpod import simulate

        assert simulate.fails_at({}) == ""
        assert simulate.fails_at({"CASTDEN_SIMULATE_FAIL": "  "}) == ""
