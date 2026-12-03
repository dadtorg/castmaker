""""""
from __future__ import annotations

import copy
import socket

import pytest

from installer.managed import watchdog
from installer.managed.orchestrator import save_json
from installer.managed.provider import ProviderError
from installer.managed.store import ManagedStore

class StopWatching(BaseException):
    pass

def bounded_wait(_seconds):
    raise StopWatching

class Provider:
    def __init__(self, pods=(), account_id="account1", balance=18.64):
        self.inventory = {row["id"]: copy.deepcopy(row) for row in pods}
        self.identity, self.balance = account_id, balance
        self.calls, self.terminated = [], []

    def account(self):
        self.calls.append("account")
        return {"id": self.identity, "balance": self.balance}

    def pods(self):
        self.calls.append("pods")
        return list(copy.deepcopy(self.inventory).values())

    def pod(self, identifier):
        self.calls.append("pod:" + identifier)
        if identifier not in self.inventory:
            raise ProviderError("not_found", "The resource is absent.", status=404)
        return copy.deepcopy(self.inventory[identifier])

    def terminate_pod(self, identifier):
        self.calls.append("terminate:" + identifier)
        self.terminated.append(identifier)
        self.inventory.pop(identifier, None)

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("Watchdog fixtures cannot open network connections")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)

def setup_run(tmp_path, *, bound=True):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": "fixture-private-key", "account_id": "account1"})
    run = store.start_run()
    target = {"image": "castden/fixture@sha256:abc", "volume_id": "volume1", "data_center": "US-TEST-1", "instance_id": "fixture-instance", "role": "renderer"}
    intent = store.reserve_intent(run["id"], "pod", target, key="renderer")
    with store.exclusive() as fence:
        store.claim_intent(intent["id"], fence)
        intent = store.finish_intent(intent["id"], "succeeded" if bound else "ambiguous", resource_id="pod1" if bound else "", fence=fence)
    plan = {"account_id": "account1", "deadline_at": 100, "balance": 18.64, "max_total": 8}
    location = store.directory / "runs" / run["id"]
    save_json(location / "plan.json", plan)
    pod = {"id": "pod1", "name": intent["resource_name"], "image": target["image"], "dataCenterId": target["data_center"],
           "mounts": {"network": [{"volumeId": "volume1", "path": "/workspace"}]},
           "env": {"CASTDEN_INSTANCE_ID": "fixture-instance", "CASTDEN_ROLE": "renderer"}}
    return store, run, intent, plan, location, pod

def wire(monkeypatch, provider):
    def construct(key):
        assert key == "fixture-private-key"
        return provider
    monkeypatch.setattr(watchdog, "RunPod", construct)

def test_watchdog_releases_only_owned_compute_after_deadline(tmp_path, monkeypatch):
    store, run, _, _, _, pod = setup_run(tmp_path)
    unrelated = {**copy.deepcopy(pod), "id": "another-pod", "name": "another-workspace"}
    provider = Provider([pod, unrelated])
    wire(monkeypatch, provider)
    watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert provider.terminated == ["pod1"]
    assert "another-pod" in provider.inventory
    assert store.events(run["id"])["items"][-1]["kind"] == "deadline_release"

def test_watchdog_never_acts_on_another_account(tmp_path, monkeypatch):
    _, run, _, _, _, pod = setup_run(tmp_path)
    provider = Provider([pod], account_id="other-account")
    wire(monkeypatch, provider)
    with pytest.raises(StopWatching):
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert provider.calls == ["account"] and not provider.terminated

def test_watchdog_before_deadline_and_budget_does_not_query_or_touch_pods(tmp_path, monkeypatch):
    _, run, _, _, _, pod = setup_run(tmp_path)
    provider = Provider([pod])
    wire(monkeypatch, provider)
    with pytest.raises(StopWatching):
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 50)
    assert provider.calls == ["account"]

def test_watchdog_budget_limit_releases_owned_compute_before_deadline(tmp_path, monkeypatch):
    _, run, _, _, _, pod = setup_run(tmp_path)
    provider = Provider([pod], balance=10)
    wire(monkeypatch, provider)
    watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 50)
    assert provider.terminated == ["pod1"]

def test_watchdog_completed_released_receipt_does_not_open_provider(tmp_path, monkeypatch):
    _, run, _, _, location, _ = setup_run(tmp_path)
    save_json(location / "complete.json", {"compute": "released"})
    monkeypatch.setattr(watchdog, "RunPod", lambda _key: pytest.fail("Released run opened provider"))
    watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)

@pytest.mark.parametrize("bound", [True, False])
@pytest.mark.parametrize("changed", ["name", "image", "volume"])
def test_watchdog_rejects_resource_whose_saved_target_does_not_match(tmp_path, monkeypatch, bound, changed):
    _, run, _, _, _, pod = setup_run(tmp_path, bound=bound)
    if changed == "volume":
        pod["mounts"]["network"][0]["volumeId"] = "different-volume"
    else:
        pod[changed] = "different-" + changed
    provider = Provider([pod])
    wire(monkeypatch, provider)
    with pytest.raises(StopWatching):
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert not provider.terminated

def test_ambiguous_unknown_creation_remains_pending_without_inventing_ownership(tmp_path, monkeypatch):
    store, run, intent, _, _, _ = setup_run(tmp_path, bound=False)
    provider = Provider([])
    wire(monkeypatch, provider)
    with pytest.raises(StopWatching):
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert not provider.terminated
    assert store.intent(intent["id"])["status"] == "ambiguous"
    assert not store.events(run["id"])["items"]

def test_duplicate_unbound_resource_names_remain_ambiguous(tmp_path, monkeypatch):
    _, run, _, _, _, pod = setup_run(tmp_path, bound=False)
    duplicate = {**copy.deepcopy(pod), "id": "pod2"}
    provider = Provider([pod, duplicate])
    wire(monkeypatch, provider)
    with pytest.raises(StopWatching):
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert not provider.terminated

def test_bound_resource_absence_from_list_requires_direct_confirmation(tmp_path, monkeypatch):
    _, run, _, _, _, pod = setup_run(tmp_path)
    provider = Provider([pod])
    provider.pods = lambda: []
    wire(monkeypatch, provider)
    watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert "pod:pod1" in provider.calls, "A list omission was incorrectly treated as proof that bound compute is absent"
    assert provider.terminated == ["pod1"]

def test_watchdog_finishes_persisted_stop_after_controller_exit(tmp_path, monkeypatch):
    store, run, _, _, _, pod = setup_run(tmp_path)
    provider = Provider([pod])
    wire(monkeypatch, provider)
    store.request_cancel(run["id"])
    watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 50)
    assert provider.terminated == ["pod1"]
    assert ManagedStore(tmp_path).run(run["id"])["stage"] == "stopped"

def test_stop_request_does_not_disable_deadline_guard_while_owner_holds_lock(tmp_path, monkeypatch):
    store, run, _, _, _, pod = setup_run(tmp_path)
    provider = Provider([pod])
    wire(monkeypatch, provider)
    with store.exclusive():
        store.request_cancel(run["id"])
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert provider.terminated == ["pod1"]


def test_a_finished_guard_is_not_started_again_on_every_poll(tmp_path, monkeypatch):
    from installer.managed.orchestrator import ensure_guard
    store, run, _, _, _, pod = setup_run(tmp_path)
    wire(monkeypatch, Provider([pod]))
    starts = []

    def start(_store, run_id):
        starts.append(run_id)
        watchdog.watch(tmp_path, run_id, wait=bounded_wait, clock=lambda: 101)

    for _ in range(10):
        ensure_guard(store, run["id"], guard_start=start)
    assert starts == [run["id"]]
    kinds = [row["kind"] for row in store.events(run["id"])["items"]]
    assert kinds.count("deadline_release") == 1


def test_a_new_deadline_or_a_new_machine_arms_the_guard_again(tmp_path, monkeypatch):
    from installer.managed.orchestrator import ensure_guard
    store, run, _, plan, location, pod = setup_run(tmp_path)
    wire(monkeypatch, Provider([pod]))
    watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    starts = []
    ensure_guard(store, run["id"], guard_start=lambda _store, run_id: starts.append(run_id))
    assert starts == []
    save_json(location / "plan.json", {**plan, "deadline_at": 500})
    ensure_guard(store, run["id"], guard_start=lambda _store, run_id: starts.append(run_id))
    assert starts == [run["id"]]
    save_json(location / "plan.json", plan)
    store.reserve_intent(run["id"], "pod", {"role": "renderer"}, key="renderer-again")
    ensure_guard(store, run["id"], guard_start=lambda _store, run_id: starts.append(run_id))
    assert starts == [run["id"], run["id"]]


def test_a_machine_rented_after_the_deadline_moved_is_left_running(tmp_path, monkeypatch):
    _, run, _, plan, location, pod = setup_run(tmp_path)
    provider = Provider([pod])
    wire(monkeypatch, provider)
    answered = provider.account

    def installer_moves_the_deadline_during_this_call():
        save_json(location / "plan.json", {**plan, "deadline_at": 1000})
        return answered()

    provider.account = installer_moves_the_deadline_during_this_call
    with pytest.raises(StopWatching):
        watchdog.watch(tmp_path, run["id"], wait=bounded_wait, clock=lambda: 101)
    assert provider.terminated == []


def test_a_run_with_no_plan_and_no_machine_ends_its_guard(tmp_path, monkeypatch):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": "fixture-private-key", "account_id": "account1"})
    run = store.start_run()
    wire(monkeypatch, Provider())
    watchdog.watch(tmp_path, run["id"], wait=lambda _seconds: pytest.fail("this guard has nothing to wait for"), clock=lambda: 101)


def test_a_second_guard_leaves_quietly_while_the_first_holds_the_lock(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path
    store, run, _, _, location, _ = setup_run(tmp_path)
    fd = os.open(location / "watchdog.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            os.write(fd, b"0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = subprocess.run([sys.executable, "-m", "installer.managed.watchdog", "--data-dir", str(tmp_path), "--run-id", run["id"]],
                              cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=120, check=False)
    finally:
        if os.name == "nt":
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        os.close(fd)
    assert done.returncode == 0 and done.stderr == ""

