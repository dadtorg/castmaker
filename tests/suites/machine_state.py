""""""
from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from server import machine_state, routes
from server.studio_host import MACHINE_LOOK_SECONDS, _held_by_the_machine

NOW = 1_800_000_000.0

def said(**over):
    fields = dict(pod={"asked": True}, job=None, up=False, set_up=True, has_key=True, local=False, work={}, now=NOW)
    fields.update(over)
    return machine_state.describe(**fields)

def machine(**over):
    return {"asked": True, "pod_id": "pod1", "status": "RUNNING", "gpu": "RTX 5090", "hourly": 1.2,
            "address": "https://pod1-8188.proxy.runpod.net", "keep_alive": True, **over}

def test_no_machine_is_off_and_offers_the_start():
    state = said()
    assert state["state"] == machine_state.OFF
    assert state["can_start"] and not state["open_setup"] and not state["can_stop"]

def test_a_person_who_never_set_up_is_sent_to_setup_and_never_offered_a_start():
    state = said(set_up=False)
    assert state["state"] == machine_state.OFF
    assert state["open_setup"] and not state["can_start"]

def test_a_running_setup_is_starting_with_its_step_counted_from_one():
    state = said(job={"running": True, "step": "Starting the machine on your disk.", "steps_done": 2, "steps_total": 6})
    assert (state["state"], state["step"], state["steps"]) == (machine_state.STARTING, 3, 6)
    assert state["said"] == "Starting the machine on your disk."
    assert state["setup_running"] and not state["can_start"]

def test_the_step_never_runs_past_the_total():
    state = said(job={"running": True, "steps_done": 6, "steps_total": 6})
    assert state["step"] == 6

def test_a_machine_up_with_its_renderer_silent_is_still_starting():
    state = said(pod=machine(), up=False)
    assert state["state"] == machine_state.STARTING
    assert state["can_stop"]

def test_ready_means_the_renderer_answers():
    state = said(pod=machine(), up=True)
    assert state["state"] == machine_state.READY
    assert state["gpu"] == "RTX 5090" and state["hourly"] == 1.2

def test_rendering_carries_the_rate_and_the_queue():
    state = said(pod=machine(), up=True, work={"rendering": 2, "waiting": 5, "writing": 1, "per_minute": 12.0})
    assert state["state"] == machine_state.RENDERING
    assert (state["rendering"], state["waiting"], state["writing"], state["per_minute"]) == (2, 5, 1, 12.0)

def test_stopping_outranks_everything():
    state = said(pod=machine(stopping=True), up=True, job={"running": True})
    assert state["state"] == machine_state.STOPPING
    assert not state["can_stop"]

def test_a_stale_release_never_reaches_the_state_while_a_machine_is_up():
    state = said(pod=machine(released=True, released_said="The machine is released."), up=True)
    assert state["state"] == machine_state.READY

def test_a_failed_setup_needs_you_and_can_be_tried_again():
    state = said(job={"running": False, "failed": True, "error": "RunPod refused to start the machine."})
    assert state["state"] == machine_state.TROUBLE
    assert state["said"] == "RunPod refused to start the machine."
    assert state["can_start"]

def test_a_failure_kept_from_an_older_version_is_not_trouble():
    state = said(job={"running": False, "failed": False, "error": "From before the update."})
    assert state["state"] == machine_state.OFF

def test_an_anomaly_is_said_as_it_came():
    state = said(pod=machine(anomaly="Managed compute could not be verified."), up=True)
    assert state["state"] == machine_state.TROUBLE and state["said"].startswith("Managed compute")

def test_a_download_machine_left_running_is_named_and_can_be_stopped():
    state = said(pod=machine(address="", keep_alive=False), up=False)
    assert state["state"] == machine_state.TROUBLE
    assert state["can_stop"] and not state["can_start"]

def test_a_provider_that_did_not_answer_never_claims_the_machine_is_off():
    state = said(pod={"asked": False})
    assert state["state"] == machine_state.TROUBLE
    assert "unknown" in state["said"]

def test_no_key_yet_is_simply_off():
    assert said(pod={"asked": False}, has_key=False, set_up=False)["state"] == machine_state.OFF

def test_spent_counts_from_when_the_machine_was_created():
    assert said(pod=machine(started_at=NOW - 1800), up=True)["spent"] == 0.6
    assert said(pod=machine(), up=True)["spent"] is None

def test_keep_it_running_shows_only_when_the_idle_stop_is_close():
    near = NOW + machine_state.KEEP_RUNNING_SHOWS_SECONDS - 1
    far = NOW + machine_state.KEEP_RUNNING_SHOWS_SECONDS + 1
    assert said(pod=machine(idle_release_at=near), up=True)["keep_soon"] is True
    assert said(pod=machine(idle_release_at=far), up=True)["keep_soon"] is False

def test_a_local_renderer_is_never_offered_a_rental():
    state = said(local=True, up=False)
    assert state["state"] == machine_state.OFF
    assert state["open_setup"] and not state["can_start"]
    assert said(local=True, up=True)["state"] == machine_state.READY

def _jobs():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE jobs (lane TEXT, state TEXT)")
    return connection

class _Pools:
    def _claim(self, conn, lane):
        return {"lane": lane}

def test_a_waiting_render_is_held_until_the_machine_answers():
    connection = _jobs()
    connection.execute("INSERT INTO jobs VALUES ('render', 'queued')")
    answers = [False]
    pools = _held_by_the_machine(_Pools, SimpleNamespace(machine_answers=lambda: answers[0]))()
    assert pools._claim(connection, "render") is None
    answers[0] = True
    assert pools._claim(connection, "render") == {"lane": "render"}

def test_the_writer_lane_never_waits_for_the_machine():
    connection = _jobs()
    connection.execute("INSERT INTO jobs VALUES ('writer', 'queued')")
    def asked():
        raise AssertionError("writing has nothing to ask the machine")
    pools = _held_by_the_machine(_Pools, SimpleNamespace(machine_answers=asked))()
    assert pools._claim(connection, "writer") == {"lane": "writer"}

def test_an_empty_queue_never_asks_the_machine():
    def asked():
        raise AssertionError("nothing is waiting, so nothing is asked")
    pools = _held_by_the_machine(_Pools, SimpleNamespace(machine_answers=asked))()
    assert pools._claim(_jobs(), "render") is None

@pytest.fixture
def host(tmp_path, monkeypatch):
    import engine
    from server.app import create_app

    monkeypatch.setattr(engine, "_runtime", engine._runtime)
    app = create_app()
    studio = app.state.studio
    studio.module.install()
    studio.pools = object()
    app.state.pools = studio.pools
    routes._MACHINE_SEEN.update(at=0.0, answered=0.0, pod=None, set_up=False)
    studio.client = TestClient(app)
    yield studio
    studio.client.close()

def test_a_silent_machine_is_asked_once_in_the_background(host, monkeypatch):
    released = threading.Event()
    calls = []
    def check(component):
        calls.append(component)
        released.wait(timeout=5)
    monkeypatch.setattr(host.readiness, "machine_seen", lambda: {"address": True, "answered": False, "current": False})
    monkeypatch.setattr(host.readiness, "check", check)
    host.machine_looked = -MACHINE_LOOK_SECONDS
    assert host.machine_answers() is False
    host.machine_looked = -MACHINE_LOOK_SECONDS
    assert host.machine_answers() is False
    released.set()
    assert calls == ["renderer"]

def test_with_no_address_there_is_nothing_to_ask(host, monkeypatch):
    monkeypatch.setattr(host.readiness, "machine_seen", lambda: {"address": False, "answered": False, "current": False})
    monkeypatch.setattr(host.readiness, "check", lambda _c: pytest.fail("no address, no request"))
    host.machine_looked = -MACHINE_LOOK_SECONDS
    assert host.machine_answers() is False

def test_the_answer_is_remembered_between_looks(host, monkeypatch):
    seen = []
    def machine_seen():
        seen.append(1)
        return {"address": True, "answered": True, "current": True}
    monkeypatch.setattr(host.readiness, "machine_seen", machine_seen)
    host.machine_looked = -MACHINE_LOOK_SECONDS
    assert host.machine_answers() is True
    assert host.machine_answers() is True
    assert len(seen) == 1

def test_work_is_counted_from_the_jobs_themselves(host):
    now = datetime.now(timezone.utc)
    rows = [
        ("j1", "render", "running", None), ("j2", "render", "queued", None), ("j3", "lab", "queued", None),
        ("j4", "writer", "running", None), ("j5", "writer", "queued", None),
        ("j6", "render", "done", now - timedelta(minutes=2)), ("j7", "render", "done", now - timedelta(minutes=1)),
        ("j8", "render", "done", now - timedelta(minutes=30)), ("j9", "writer", "done", now - timedelta(minutes=1)),
    ]
    with sqlite3.connect(host.module.catalog) as connection:
        connection.executemany(
            "INSERT INTO jobs (id, lane, kind, state, target_type, target_id, created_at, finished_at) VALUES (?, ?, 'k', ?, 't', 't', '2026', ?)",
            [(i, lane, state, at.isoformat(timespec="milliseconds") if at else None) for i, lane, state, at in rows])
    work = host.work_counts()
    assert (work["rendering"], work["waiting"], work["writing"]) == (1, 2, 2)
    assert work["per_minute"] == 1.0

def test_with_studio_closed_there_is_no_work_to_count(host):
    host.pools = None
    assert host.work_counts() == {"writing": 0, "rendering": 0, "waiting": 0, "per_minute": 0.0, "last_finished_at": ""}

def test_before_the_library_exists_the_machine_still_answers(host, monkeypatch):
    from engine.core import db
    monkeypatch.setattr(db, "db_path", lambda: host.module.catalog.parent / "not-created-yet.db")
    assert host.work_counts() == {"writing": 0, "rendering": 0, "waiting": 0, "per_minute": 0.0, "last_finished_at": ""}
    answer = host.client.get("/api/setup/machine")
    assert answer.status_code == 200, answer.text

def test_the_route_answers_for_a_new_install_without_asking_a_provider(host, monkeypatch):
    from server import ladder
    monkeypatch.setattr(ladder, "renting_automated", lambda: False)
    answer = host.client.get("/api/setup/machine").json()
    assert answer["state"] == machine_state.OFF
    assert answer["can_start"] is False and answer["open_setup"] is True

def test_the_provider_is_asked_once_within_its_window(host, monkeypatch):
    from server import ladder
    from farm.runpod import managed_walk
    calls = []
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    monkeypatch.setattr(managed_walk, "already_set_up", lambda _s: True)
    monkeypatch.setattr(routes, "read_pod", lambda: calls.append(1) or {"asked": True})
    host.client.get("/api/setup/machine")
    host.client.get("/api/setup/machine")
    assert len(calls) == 1
    host.client.get("/api/setup/machine?fresh=1")
    assert len(calls) == 2

def test_a_momentary_silence_keeps_the_last_answer(host, monkeypatch):
    from server import ladder
    from farm.runpod import managed_walk
    answers = [machine(), {"asked": False}]
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    monkeypatch.setattr(managed_walk, "already_set_up", lambda _s: True)
    monkeypatch.setattr(routes, "read_pod", lambda: answers.pop(0))
    assert host.client.get("/api/setup/machine?fresh=1").json()["gpu"] == "RTX 5090"
    assert host.client.get("/api/setup/machine?fresh=1").json()["gpu"] == "RTX 5090"

def test_a_quote_is_only_worked_out_when_a_start_is_on_offer(host, monkeypatch):
    from server import ladder
    from farm.runpod import managed_preflight, managed_walk
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    monkeypatch.setattr(managed_walk, "already_set_up", lambda _s: True)
    monkeypatch.setattr(routes, "read_pod", lambda: {"asked": True})
    monkeypatch.setattr(managed_preflight, "start_quote", lambda _s: {"gpu": "RTX 5090", "hourly": 1.19})
    assert "quote" not in host.client.get("/api/setup/machine").json()
    assert host.client.get("/api/setup/machine?quote=1").json()["quote"]["gpu"] == "RTX 5090"

def test_open_setup_names_the_missing_setup_record(host, monkeypatch):
    from server import ladder
    from farm.runpod import managed_walk
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    monkeypatch.setattr(managed_walk, "setup_gaps", lambda _s: ["models"])
    monkeypatch.setattr(routes, "read_pod", lambda: {"asked": True})
    answer = host.client.get("/api/setup/machine?fresh=1").json()
    assert answer["open_setup"] is True and answer["can_start"] is False
    assert answer["set_up_missing"] == [managed_walk.SETUP_GAPS["models"]]
    monkeypatch.setattr(managed_walk, "setup_gaps", lambda _s: [])
    answer = host.client.get("/api/setup/machine?fresh=1").json()
    assert answer["can_start"] is True and "set_up_missing" not in answer


def test_a_start_names_its_step_counts_its_model_files_and_says_when_it_began():
    from server import machine_state
    job = {"running": True, "step": "Checking the 7 model files on the disk.", "steps_done": 4, "steps_total": 6,
           "step_name": "Checking the model files", "began_at": 1000.0, "files_done": 3, "files_total": 7}
    said = machine_state.describe(pod={"asked": True}, job=job, up=False, set_up=True, has_key=True, local=False,
                                  work={"last_finished_at": "2026-12-05T21:00:00.000+00:00"}, now=1100.0)
    assert (said["state"], said["step"], said["steps"], said["step_name"]) == ("starting", 5, 6, "Checking the model files")
    assert (said["began_at"], said["files_done"], said["files_total"]) == (1000.0, 3, 7)
    assert said["idle_stop_at"] is None and said["stop_for_good_at"] is None
    assert said["last_finished_at"] == "2026-12-05T21:00:00.000+00:00"

def test_model_files_count_as_done_only_once_verified():
    from farm.runpod.managed_walk import telemetry
    assert telemetry({"phase": "downloading", "file_index": 3, "file_count": 7}) == {"files_done": 2, "files_total": 7}
    assert telemetry({"phase": "verified", "file_index": 3, "file_count": 7}) == {"files_done": 3, "files_total": 7}
    assert telemetry({"phase": "complete", "file_count": 7}) == {"files_done": 7, "files_total": 7}
    assert telemetry({"phase": "checking", "file_index": 0, "file_count": 7}) == {"files_done": 0, "files_total": 7}
    assert telemetry({"phase": "downloading", "file_index": 3}) == {}

def test_a_render_queued_before_the_machine_was_up_counts_its_wait_from_the_start():
    from datetime import datetime, timezone
    from server import report
    up = datetime(2026, 12, 5, 21, 10, tzinfo=timezone.utc).timestamp()
    queued = "2026-12-03T19:46:00.000+00:00"
    started = "2026-12-05T21:10:30.000+00:00"
    waited, before = report._machine_wait("render", queued, started, [up - 86400 * 3, up])
    assert waited == 30.0
    assert round(before / 3600, 1) == 49.4
    assert report._machine_wait("writer", queued, started, [up]) == (report._seconds_between(queued, started), 0.0)
    assert report._machine_wait("render", "2026-12-05T21:11:00.000+00:00", "2026-12-05T21:11:05.000+00:00", [up]) == (5.0, 0.0)

def test_a_price_runpod_does_not_give_is_left_out_and_never_sent_as_null(monkeypatch):
    from farm.runpod import managed_control, managed_preflight
    store = SimpleNamespace(resource_ids=lambda: set())
    provider = SimpleNamespace(pods=lambda: [{"id": "a", "name": "castden-a", "costPerHr": None},
                                             {"id": "b", "name": "castden-b", "costPerHr": 0.42},
                                             {"id": "c", "name": "castden-c", "costPerHr": float("nan")}])
    found = managed_control._foreign_pods(store, provider)
    assert found == [{"id": "a", "name": "castden-a"}, {"id": "b", "name": "castden-b", "hourly": 0.42},
                     {"id": "c", "name": "castden-c"}]
    monkeypatch.setattr(managed_preflight, "_plan", lambda _s: (None, None, None))
    monkeypatch.setattr(managed_preflight, "_cards_in_stock", lambda *_a: [{"id": "RTX 5090", "hourly": None}])
    assert managed_preflight.start_quote({}) == {"gpu": "RTX 5090"}
    monkeypatch.setattr(managed_preflight, "_cards_in_stock", lambda *_a: [{"id": "RTX 5090", "hourly": 1.19}])
    assert managed_preflight.start_quote({}) == {"gpu": "RTX 5090", "hourly": 1.19}


def test_a_pod_runpod_says_is_gone_is_asked_once_and_never_again():
    from installer.managed import provider as managed
    asked = []

    class Gone:
        def pod(self, pod_id):
            asked.append(pod_id)
            raise managed.ProviderError("not_found", "gone", status=404)

    old = {"updated_at": NOW - managed.SETTLED_SECONDS - 1}
    young = {"updated_at": NOW - 10}
    assert managed.settled(old, NOW) and not managed.settled(young, NOW) and not managed.settled({}, NOW)
    for _ in range(3):
        assert managed.look(Gone(), "pod_gone_settled", settled=managed.settled(old, NOW)) is None
    assert asked == ["pod_gone_settled"]
    for _ in range(3):
        assert managed.look(Gone(), "pod_gone_young", settled=managed.settled(young, NOW)) is None
    assert asked == ["pod_gone_settled"] + ["pod_gone_young"] * 3

def test_a_local_renderer_that_needs_attention_says_why_and_opens_setup():
    reason = "ComfyUI's node list is 70 MB. Castmaker reads at most 64 MB."
    state = said(local=True, up=False, trouble=reason)
    assert (state["state"], state["said"]) == (machine_state.TROUBLE, reason)
    assert state["open_setup"] and not state["can_start"] and not state["can_stop"]
    assert said(local=True, up=True, trouble=reason)["state"] == machine_state.READY
    assert said(local=False, up=False, trouble=reason)["said"] == ""

def test_a_renderer_that_needs_attention_is_not_asked_again_back_to_back(host, monkeypatch):
    import time
    calls = []
    seen = {"address": True, "answered": False, "current": False}
    def check(component):
        calls.append(component)
        host.readiness.settled["renderer"] = {"status": "needs_attention", "code": "response_too_large", "message": "Too big."}
    monkeypatch.setattr(host.readiness, "machine_seen", lambda: dict(seen))
    monkeypatch.setattr(host.readiness, "check", check)
    host.machine_looked = -MACHINE_LOOK_SECONDS
    assert host.machine_answers() is False
    deadline = time.monotonic() + 5
    while (host.machine_asking or not calls) and time.monotonic() < deadline:
        time.sleep(0.01)
    for _ in range(5):
        host.machine_looked = -MACHINE_LOOK_SECONDS
        assert host.machine_answers() is False
    assert calls == ["renderer"]
    assert host.renderer_trouble() == "Too big."
    seen.update(answered=True, current=True)
    host.machine_looked = -MACHINE_LOOK_SECONDS
    assert host.machine_answers() is True
