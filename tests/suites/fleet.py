""""""
from __future__ import annotations

import ast
import base64
import dataclasses
import hashlib
import json
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from farm import comfy_setup, recipes
from farm.runpod import fetch, jobs, fleet
from farm.runpod.client import RentedError

KEY = "rpa_a_key_that_must_never_reach_a_message"
POD_LOGIN_WORD = "a-made-up-login-word-for-a-test-only"

PUBLIC_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIfakebodyforatest castden"

CIVITAI_STUB = "a-civitai-value-for-a-test-only"

class FakeProvider(fleet.Provider):
    """"""

    def __init__(self, *, secure: float = 0.74, community: float = 0.34,
                 memory_gb: int = 24, volume_gb: int = 50) -> None:
        super().__init__(KEY)
        self.created: list[dict[str, Any]] = []
        self.terminated: list[str] = []
        self.stopped: list[str] = []
        self.started: list[str] = []
        self.made_volumes: list[dict[str, Any]] = []
        self._pods: dict[str, dict[str, Any]] = {}
        self._volumes: list[dict[str, Any]] = []
        self._secure = secure
        self._community = community
        self._memory = memory_gb
        self._volume_gb = volume_gb
        self.keys = [PUBLIC_KEY]

    def balance(self) -> float:
        return 25.0

    def ssh_keys(self) -> list[str]:
        return list(self.keys)

    def cpus(self) -> list[dict[str, Any]]:
        return [{"id": one, "name": one,
                 "price": {"securePerVcpu": 0.03}}
                for one in fleet.STOCK_FLAVOURS]

    def datacenters(self) -> list[dict[str, Any]]:
        return [{"id": "EU-RO-1", "name": "EU-RO-1",
                 "gpuAvailability": [{"id": "NVIDIA GeForce RTX 4090",
                                      "availability": "HIGH"}]}]

    def catalogue(self) -> list[dict[str, Any]]:
        return [{"id": "NVIDIA GeForce RTX 4090", "name": "RTX 4090",
                 "memory": self._memory, "availability": "HIGH",
                 "price": {"secure": self._secure,
                           "community": self._community}}]

    def volumes(self) -> list[dict[str, Any]]:
        return list(self._volumes)

    def machines(self) -> list[dict[str, Any]]:
        return list(self._pods.values())

    def machine(self, pod_id: str) -> dict[str, Any]:
        return self._pods.get(pod_id, {})

    def pod(self, pod_id: str) -> dict[str, Any]:
        return self._pods.get(pod_id, {})

    def create_volume(self, *, name: str, size_gb: int,
                      datacenter: str) -> dict[str, Any]:
        made = {"id": f"vol{len(self._volumes) + 1}", "name": name,
                "size": size_gb, "dataCenterId": datacenter}
        self._volumes.append(made)
        self.made_volumes.append(made)
        return made

    def hold_volume(self, *, size_gb: int = 0, where: str = "EU-RO-1") -> str:
        made = {"id": "vol-held", "name": fleet.NAME,
                "size": size_gb or self._volume_gb, "dataCenterId": where}
        self._volumes.append(made)
        return str(made["id"])

    def create_pod(self, request: dict[str, Any]) -> dict[str, Any]:
        self.created.append(request)
        pod_id = f"pod{len(self.created)}"
        made = {
            "id": pod_id, "name": fleet.pod_name({}), "status": "RUNNING",
            "desiredStatus": "RUNNING",
            "dataCenterId": "EU-RO-1",
            "gpu": {"id": "NVIDIA GeForce RTX 4090"},
            "costPerHr": self._secure,
            "ssh": {"direct": {"host": "renderer.invalid", "port": 22022,
                               "username": "root"}},
        }
        self._pods[pod_id] = made
        return made

    def hold_pod(self, *, status: str = "RUNNING") -> str:
        pod_id = f"held{len(self._pods) + 1}"
        self._pods[pod_id] = {
            "id": pod_id, "name": fleet.pod_name({}), "status": status,
            "dataCenterId": "EU-RO-1",
            "gpu": {"id": "NVIDIA GeForce RTX 4090"},
            "costPerHr": self._secure,
            "ssh": {"direct": {"host": "renderer.invalid", "port": 22022,
                               "username": "root"}},
        }
        return pod_id

    def start_pod(self, pod_id: str) -> dict[str, Any]:
        self.started.append(pod_id)
        held = self._pods.get(pod_id, {})
        held["status"] = "RUNNING"
        return held

    def stop_pod(self, pod_id: str) -> dict[str, Any]:
        self.stopped.append(pod_id)
        held = self._pods.get(pod_id, {})
        held["status"] = "EXITED"
        return held

    def terminate_pod(self, pod_id: str) -> dict[str, Any]:
        self.terminated.append(pod_id)
        return self._pods.pop(pod_id, {})

def _decided() -> fetch.Plan:
    return fleet._decide({}, quota_bytes=fleet._quota_of(50))

def _every_file() -> tuple[str, ...]:
    """"""
    return tuple(one.filename for one in _decided().moving)

def _offer(present: tuple[str, ...]) -> dict[str, Any]:
    """"""
    held = set(present)
    offer: dict[str, Any] = {}
    for want in comfy_setup.wants(recipes.load()):
        node = offer.setdefault(want.node, {"input": {"required": {}}})
        if not want.field:
            continue
        slot = node["input"]["required"].setdefault(want.field, [[]])
        if want.kind == comfy_setup.FILE and want.value not in held:
            continue
        if want.value not in slot[0]:
            slot[0].append(want.value)
    return offer

class Watching(jobs.Progress):
    """"""

    def __init__(self) -> None:
        super().__init__(fleet.KIND, fleet.steps())
        self.said: list[str] = []
        self.marks = 0

    def say(self, step: str) -> None:
        self.said.append(step)

    def finished_step(self) -> None:
        self.marks += 1
        super().finished_step()

@pytest.fixture
def settings():
    return {"RUNPOD_API_KEY": KEY, "SETUP_RENDERER_MODE": "rented"}

@pytest.fixture(autouse=True)
def _leave_nothing_armed():
    yield
    fleet.disarm()
    fleet._cancelled.clear()

def walk(settings: dict[str, str], account: FakeProvider, pod: FakePod,
         *, progress: Watching | None = None) -> dict[str, Any]:
    """"""
    return fleet.provision(
        settings, progress or Watching(),
        provider=account,
        make_shell=lambda _endpoint, _identity: pod,
        ask=pod.ask,
        sleep=lambda _seconds: None,
    )

class TestTheBrowserPollsTheWordThisAnswersTo:
    """"""

    def test_the_kind_is_the_one_the_routes_map_to(self) -> None:
        from server import routes

        assert fleet.KIND == "provision"
        assert routes.JOB_FOR["rent_pod"] == fleet.KIND

class TestThisModuleKeepsNoSecondList:
    """"""

    @staticmethod
    def _code_strings() -> list[str]:
        tree = ast.parse(Path(fleet.__file__).read_text(encoding="utf-8"))
        prose: set[int] = set()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.Module, ast.FunctionDef,
                                     ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr)
                    and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                prose.add(id(first.value))
        return [node.value for node in ast.walk(tree)
                if isinstance(node, ast.Constant)
                and isinstance(node.value, str) and id(node) not in prose]

    def test_no_model_filename_is_written_down_here(self) -> None:
        for text in self._code_strings():
            assert ".safetensors" not in text, text
        for name in _every_file():
            assert name not in "".join(self._code_strings())

    def test_no_loader_node_is_written_down_here(self) -> None:
        """"""
        for node in ("UNETLoader", "CLIPLoader", "VAELoader", "LoraLoader",
                     "LoraLoaderModelOnly", "CheckpointLoaderSimple",
                     "unet_name", "ckpt_name", "clip_name", "vae_name"):
            for text in self._code_strings():
                assert node not in text, f"{node} is written down in code"

class TestNothingOnThisSideReasonsAboutThePodsDisk:
    """"""

    def test_the_plan_says_it_is_for_another_machine(self) -> None:
        decided = _decided()
        assert decided.on_this_machine is False
        assert decided.models_dir == fleet.MODELS
        assert decided.ready is False, (
            "a plan for a disk nobody looked at may never call itself stocked"
        )

    def test_deciding_creates_nothing_here(self) -> None:
        before = Path(fleet.MOUNT).exists()
        fleet._decide({}, quota_bytes=fleet._quota_of(50))
        assert Path(fleet.MOUNT).exists() is before

    def test_the_volume_size_travels_so_the_pod_can_test_its_own_room(self) -> None:
        document = fetch.plan_document(_decided())
        assert document["quota_bytes"] == fleet._quota_of(50)

    def test_the_plan_carries_no_credential(self) -> None:
        """"""
        held = {"CIVITAI_TOKEN": "a-civitai-token-that-must-not-travel",
                "HUGGINGFACE_TOKEN": "a-huggingface-token-that-must-not-travel"}
        document = json.dumps(fetch.plan_document(
            fleet._decide(held, quota_bytes=fleet._quota_of(50))))
        for value in held.values():
            assert value not in document

class TestNothingBillsBeforeEveryQuestionIsAnswered:
    def test_no_key_is_a_refusal_and_not_a_network_error(self) -> None:
        """"""
        with pytest.raises(fleet.ProvisionError) as caught:
            fleet.plan({})
        assert "no runpod api key" in str(caught.value).lower()
        assert "console.runpod.io" in str(caught.value)

    def test_a_read_that_cannot_be_answered_names_the_one_missing_thing(
            self, settings) -> None:
        account = FakeProvider()
        account.datacenters = lambda: []
        answer = fleet.plan(settings, provider=account)
        assert not answer.ready
        assert "24GB" in answer.refusal and "1.50" in answer.refusal
        assert account.created == []

    def test_a_plan_is_a_read_and_creates_nothing(self, settings) -> None:
        account = FakeProvider()
        answer = fleet.plan(settings, provider=account)
        assert answer.ready
        assert account.created == [] and account.made_volumes == []
        assert answer.files and answer.bytes_to_move > 0
        assert "an hour while it runs" in answer.cost_sentence

class TestTheRendererIsNeverLeftOpen:
    """"""

    def test_the_guard_refuses_to_watch_without_the_password(
            self, settings) -> None:
        """"""
        with pytest.raises(fleet.ProvisionError) as caught:
            fleet.guard(settings, provider=FakeProvider(), token="",
                            begin=False)
        assert "never end an idle machine" in str(caught.value)

def _unreachable_ask(_address, _path, *, token="") -> dict[str, Any]:
    raise fleet.ProvisionError("the renderer did not answer")

class TestTheGuardEndsAMachinePermanentlyUnreachable:
    """"""

    def test_a_dead_pod_is_ended_once_past_the_threshold(
            self, settings) -> None:
        account = FakeProvider()
        held = account.hold_pod()
        clock = {"t": 1_000.0}
        watch = fleet.guard(
            settings, provider=account, ask=_unreachable_ask, token="tok",
            unreachable_seconds=100.0, clock=lambda: clock["t"], begin=False)
        assert watch.look() == "unreachable"        
        clock["t"] = 1_050.0
        assert watch.look() == "unreachable"         
        assert watch.ended == "" and account.terminated == []
        clock["t"] = 1_101.0                         
        assert watch.look() == "ended"
        assert watch.ended
        assert account.terminated == [held], "the ladder never tried terminate"
        assert held not in [row["id"] for row in account.machines()], (
            "the pod was reported ended without the relist confirming gone")

    def test_a_brief_blip_during_active_work_is_not_ended(
            self, settings) -> None:
        account = FakeProvider()
        account.hold_pod()
        clock = {"t": 1_000.0}
        watch = fleet.guard(
            settings, provider=account, ask=_unreachable_ask, token="tok",
            unreachable_seconds=1_500.0, clock=lambda: clock["t"],
            begin=False)
        assert watch.look() == "unreachable"
        clock["t"] = 1_030.0                         
        assert watch.look() == "unreachable"
        assert watch.ended == "", (
            "a thirty-second network hiccup ended a machine mid-render")
        assert account.terminated == []

    def test_an_answer_resets_the_unreachable_clock(self, settings) -> None:
        account = FakeProvider()
        account.hold_pod()
        clock = {"t": 1_000.0}
        state = {"fails": True}

        def ask(_address, _path, *, token="") -> dict[str, Any]:
            if state["fails"]:
                raise fleet.ProvisionError("the renderer did not answer")
            return {"exec_info": {"queue_remaining": 1}}

        watch = fleet.guard(
            settings, provider=account, ask=ask, token="tok",
            unreachable_seconds=100.0, clock=lambda: clock["t"], begin=False)
        assert watch.look() == "unreachable"
        clock["t"] = 1_050.0
        state["fails"] = False
        assert watch.look() == "busy"                
        state["fails"] = True
        clock["t"] = 1_051.0
        assert watch.look() == "unreachable"          
        clock["t"] = 1_120.0                          
        assert watch.look() == "unreachable"
        assert watch.ended == "", (
            "unreachable time from before the reset counted toward the limit")
        assert account.terminated == []

    def test_unreachable_never_counts_as_idle(self, settings) -> None:
        """"""
        account = FakeProvider()
        account.hold_pod()
        clock = {"t": 1_000.0}
        watch = fleet.guard(
            settings, provider=account, ask=_unreachable_ask, token="tok",
            idle_minutes=1.0, unreachable_seconds=0.0,
            clock=lambda: clock["t"], begin=False)
        assert watch.look() == "unreachable"
        clock["t"] = 1_000_000.0
        assert watch.look() == "unreachable", (
            "an unreachable renderer must never read as idle")
        assert watch.ended == "" and account.terminated == []

class TestTheGuardsAutomaticEndingUsesTheSameLadderAsAPersonPressingTheButton:
    """"""

    def test_a_refused_terminate_falls_back_to_stop_and_is_confirmed(
            self, settings) -> None:
        account = FakeProvider()
        held = account.hold_pod()

        def refuse_terminate(pod_id: str) -> dict[str, Any]:
            raise RentedError("RunPod refused to terminate that pod.")

        def stop_and_remove(pod_id: str) -> dict[str, Any]:
            account.stopped.append(pod_id)
            account._pods.pop(pod_id, None)
            return {}

        account.terminate_pod = refuse_terminate
        account.stop_pod = stop_and_remove
        clock = {"t": 1_000.0}
        watch = fleet.guard(
            settings, provider=account, ask=_unreachable_ask, token="tok",
            unreachable_seconds=10.0, clock=lambda: clock["t"], begin=False)
        assert watch.look() == "unreachable"
        clock["t"] = 1_011.0
        assert watch.look() == "ended"
        assert watch.ended and watch.trouble == ""
        assert account.stopped == [held], "the fallback to stop was never tried"
        assert held not in [row["id"] for row in account.machines()], (
            "ended was reported without the relist confirming the pod was "
            "actually gone")

    def test_a_fully_failed_ending_is_reported_and_retried_next_poll(
            self, settings) -> None:
        account = FakeProvider()
        account.hold_pod()

        def refuse(pod_id: str) -> dict[str, Any]:
            raise RentedError("RunPod refused that request.")

        account.terminate_pod = refuse
        account.stop_pod = refuse
        clock = {"t": 1_000.0}
        watch = fleet.guard(
            settings, provider=account, ask=_unreachable_ask, token="tok",
            unreachable_seconds=10.0, clock=lambda: clock["t"], begin=False)
        assert watch.look() == "unreachable"
        clock["t"] = 1_011.0
        assert watch.look() == "unreachable", (
            "a fully failed ending must never be reported as ended")
        assert watch.ended == "", "a machine still billing was claimed ended"
        assert watch.trouble, "a failed ending was silently forgotten"

        clock["t"] = 1_012.0
        assert watch.look() == "unreachable"
        assert watch.trouble, "the retry stopped reporting the trouble"

class TestTheDiskHasToHaveRoom:
    """"""

    def test_room_is_stated_in_bytes_a_person_reads(self) -> None:
        assert fleet._size(13_000_000_000) == "13.0 GB"
        assert fleet._size(243_000_000) == "243 MB"

class TestStoppingIsSafeAtAnyMoment:

    def test_destroying_is_the_safe_ending_and_says_what_survives(
            self, settings) -> None:
        account = FakeProvider()
        account.hold_pod()
        ended = fleet.terminate(settings, provider=account,
                                    sleep=lambda _s: None)
        assert ended.did == "terminated"
        assert ended.now_hourly == 0.0
        assert "disk and everything on it are untouched" in ended.said

    def test_stopping_is_offered_and_carries_the_tradeoff_it_costs(
            self, settings) -> None:
        """"""
        account = FakeProvider()
        held = account.hold_pod()
        ended = fleet.stop(settings, provider=account, sleep=lambda _s: None)
        assert account.stopped == [held]
        assert "cannot be started again" in ended.said
        assert "destroying it is safer" in ended.said

    def test_ending_a_machine_that_is_not_there_is_not_an_error(
            self, settings) -> None:
        account = FakeProvider()
        assert fleet.terminate(settings, provider=account).did == "nothing"
        assert fleet.stop(settings, provider=account).did == "nothing"

    def test_a_destroy_the_provider_will_not_confirm_is_not_called_done(
            self, settings) -> None:
        """"""
        account = FakeProvider()
        held = account.hold_pod()

        def accept(pod_id: str) -> dict[str, Any]:
            
            account.terminated.append(pod_id)
            return {}

        account.terminate_pod = accept
        ended = fleet.terminate(settings, provider=account,
                                    sleep=lambda _s: None)
        assert account.terminated == [held], "the request was still sent"
        assert ended.did != "terminated"
        assert "not yet agreed" in ended.said
        assert "console.runpod.io" in ended.said
        assert ended.now_hourly == pytest.approx(0.74), (
            "what it is still charging is the number the operator needs"
        )

    def test_a_destroy_nobody_could_confirm_says_the_provider_went_quiet(
            self, settings) -> None:
        """"""
        account = FakeProvider()
        account.hold_pod()
        answering = account.machines
        asked = {"n": 0}

        def quiet() -> list[dict[str, Any]]:
            asked["n"] += 1
            if asked["n"] > 1:
                raise RentedError("RunPod is rate-limiting this account.")
            return answering()

        account.machines = quiet
        ended = fleet.terminate(settings, provider=account,
                                    sleep=lambda _s: None)
        assert ended.did != "terminated"
        assert "rate-limiting" in ended.said
        assert "console.runpod.io" in ended.said

    def test_a_stop_the_provider_will_not_confirm_is_not_called_stopped(
            self, settings) -> None:
        """"""
        account = FakeProvider()
        held = account.hold_pod()

        def accept(pod_id: str) -> dict[str, Any]:
            account.stopped.append(pod_id)
            return {}

        account.stop_pod = accept
        ended = fleet.stop(settings, provider=account,
                               sleep=lambda _s: None)
        assert account.stopped == [held]
        assert ended.did != "stopped"
        assert "not yet agreed" in ended.said
        assert "no longer charging" not in ended.said

class TestWhatIsRunningIsAskedAndNeverRemembered:
    """"""

    def test_a_question_that_could_not_be_asked_is_not_an_answer(self) -> None:
        """"""
        machine = fleet.state({})
        assert machine.asked is False
        assert machine.pod_id == ""
        assert machine.anomaly == ""

    def test_a_provider_that_will_not_answer_is_also_not_an_answer(
            self, settings) -> None:
        account = FakeProvider()

        def refuse() -> list[dict[str, Any]]:
            raise RentedError("RunPod is rate-limiting this account.")

        account.machines = refuse
        machine = fleet.state(settings, provider=account)
        assert machine.asked is False
        assert "rate-limiting" in machine.anomaly

    def test_a_running_machine_is_reported_with_what_it_costs(
            self, settings) -> None:
        account = FakeProvider()
        account.hold_volume()
        held = account.hold_pod()
        machine = fleet.state(settings, provider=account)
        assert machine.asked and machine.running and machine.billing
        assert machine.pod_id == held
        assert machine.hourly == pytest.approx(0.74)
        assert machine.address == fleet.address_of(held)
        assert machine.volume_id == "vol-held"

    def test_a_stopped_machine_never_hides_a_running_one(
            self, settings) -> None:
        account = FakeProvider()
        account.hold_pod(status="EXITED")
        live = account.hold_pod(status="RUNNING")
        machine = fleet.state(settings, provider=account)
        assert machine.pod_id == live
        assert "2 machines" in machine.anomaly

    def test_nothing_rented_is_a_real_answer(self, settings) -> None:
        machine = fleet.state(settings, provider=FakeProvider())
        assert machine.asked is True
        assert machine.pod_id == "" and machine.billing is False

    def test_the_ladder_headline_reads_this_shape(self, settings) -> None:
        """"""
        from server import ladder

        account = FakeProvider()
        account.hold_pod()
        machine = fleet.state(settings, provider=account)
        for field in ("asked", "anomaly", "pod_id", "status"):
            assert hasattr(machine, field)
        assert ladder.renting_automated() is True

class TestThePriceQuotedIsThePriceBilled:
    """"""

    def test_the_candidate_quotes_the_cloud_it_would_rent_in(
            self, settings) -> None:
        account = FakeProvider(secure=0.74, community=0.34)
        best = fleet.cheapest(settings, provider=account)
        assert best is not None
        assert best.cloud == "SECURE"
        assert best.hourly == pytest.approx(0.74), (
            "the community price is for a machine that cannot mount the disk"
        )

    def test_a_card_too_small_to_render_is_never_quoted(self, settings) -> None:
        """"""
        account = FakeProvider(memory_gb=16)
        assert fleet.cheapest(settings, provider=account) is None

    def test_a_card_over_the_ceiling_is_never_quoted(self, settings) -> None:
        account = FakeProvider(secure=4.20)
        assert fleet.cheapest(settings, provider=account) is None

    def test_a_cloud_that_does_not_offer_a_card_is_not_a_price_of_zero(
            self, settings) -> None:
        account = FakeProvider(secure=0.0, community=0.34)
        assert fleet.cheapest(settings, provider=account) is None

class TestNothingAPersonReadsCarriesACredential:
    """"""

    def test_every_field_the_ladder_hides_is_one_this_would_take_out(
            self) -> None:
        """"""
        from server import ladder

        for row in ladder.SETTINGS:
            if not row.secret:
                continue
            assert fleet._credentials({row.key: "a-value-long-enough"}), (
                f"{row.key} is hidden on the setup screen and would be quoted "
                "back verbatim in a failure"
            )

_served: HTTPServer | None = None

def _stub_host(blob: bytes) -> str:
    """"""
    global _served

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("content-length", str(len(blob)))
            self.end_headers()
            self.wfile.write(blob)

    _served = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=_served.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{_served.server_address[1]}/probe.safetensors"

def _stub_port() -> int:
    """"""
    global _served

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            pass

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("content-length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

    _served = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=_served.serve_forever, daemon=True).start()
    return int(_served.server_address[1])

def _a_closed_port() -> int:
    """"""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])

def _stub_stop() -> None:
    global _served
    if _served is not None:
        _served.shutdown()
        _served.server_close()
        _served = None

def _forever() -> subprocess.Popen:
    """"""
    return subprocess.Popen([sys.executable, "-c",
                             "import time; time.sleep(30)"])

class TestTwoComputersOnOneAccountDoNotFightOverAMachine:
    """"""

    def test_the_disk_is_not_named_per_computer(self) -> None:
        """"""
        assert fleet.NAME == "castden"

    def test_the_machine_is(self) -> None:
        mine = fleet.pod_name({})
        assert mine.startswith("castden-")
        assert fleet.pod_name({"SETUP_CONFIG_HOST": "Studio's PC"}) \
            == "castden-studio-s-pc"

    def test_a_name_a_provider_would_refuse_is_reduced_to_one_it_takes(
            self) -> None:
        made = fleet.pod_name({"SETUP_CONFIG_HOST": "  Ma Chine!! (2) "})
        assert all(one.isalnum() or one == "-" for one in made)
        assert "--" not in made and not made.endswith("-")

    def test_but_it_is_reported_because_it_is_still_a_bill(
            self, settings) -> None:
        account = FakeProvider()
        account._pods["pod-theirs"] = {
            "id": "pod-theirs", "name": "castden-someone-else",
            "desiredStatus": "RUNNING", "costPerHr": 0.74}
        machine = fleet.state(settings, provider=account)
        assert machine.pod_id == "", "not ours to drive"
        assert "Another computer" in machine.anomaly
        assert "castden-someone-else" in machine.anomaly

    def test_a_pod_belonging_to_nobody_here_is_left_entirely_alone(
            self, settings) -> None:
        account = FakeProvider()
        account._pods["pod-stranger"] = {
            "id": "pod-stranger", "name": "somebody-elses-work",
            "desiredStatus": "RUNNING", "costPerHr": 2.50}
        machine = fleet.state(settings, provider=account)
        assert machine.pod_id == ""
        assert "somebody-elses-work" not in machine.anomaly, (
            "a person's other machines are not this product's business"
        )

class TestACreateIsNeverRetriedWithoutAskingFirst:
    """"""

class TestAFailureOnTheMachineCarriesWhatTheMachineSaid:
    """"""

class TestWhatKindOfMachineIsAFactAboutTheMachine:
    """"""

    def test_a_cpu_flavour_says_so(self) -> None:
        source = Path("farm/runpod/fleet.py").read_text(encoding="utf-8")
        maker = source[source.index("def _cpu_candidates("):]
        maker = maker[:maker.index("\ndef _stock_candidates(")]
        assert "is_cpu=True" in maker

    def test_a_card_is_never_described_as_a_cpu_flavour(self) -> None:
        card = fleet.Candidate(
            datacenter="EU-RO-1", gpu="NVIDIA L4", label="L4", memory_gb=24,
            hourly=0.49, cloud="SECURE", availability="HIGH")
        assert card.is_cpu is False

class TestStockingHasSomewhereToGoWhenTheDatacentreHasNoCpu:
    """"""

    def test_cards_are_offered_after_every_cpu_flavour(self) -> None:
        account = FakeProvider()
        offered = fleet._stock_candidates(account, "EU-RO-1")
        kinds = [one.is_cpu for one in offered]
        assert any(kinds) and not all(kinds), "both, or the fallback is not one"
        assert kinds == sorted(kinds, reverse=True), (
            "the cheap thing is tried first and the dear one only when every "
            "cheap thing has refused"
        )

    def test_every_flavour_the_provider_offers_is_tried(self) -> None:
        """"""
        assert len(fleet.STOCK_FLAVOURS) == 6

