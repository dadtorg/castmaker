""""""
from __future__ import annotations

import copy
import hashlib
import json
import socket
import sys
from types import SimpleNamespace

import httpx
import pytest

from installer.managed import orchestrator as orch
from installer.managed.agent import Agent, AgentError
from installer.managed.models import manifest_digest
from installer.managed.planning import NoStock, PlanError, choose_plan
from installer.managed.provider import ProviderError
from installer.managed.store import ManagedStore, StoreError

KEY = "synthetic-account-key-never-print"
MANIFEST = {"schema": 1, "module": "rpg", "version": "test", "files": [{
    "group": "rpg", "path": "loras/sample.safetensors", "bytes": 10,
    "sha256": "b" * 64, "auth": "none",
    "url": "https://github.com/example/models/releases/download/v1/sample.safetensors"}]}
IMAGES = {"download": "castden/comfyui@sha256:" + "1" * 64,
          "renderer": "castden/comfyui@sha256:" + "2" * 64, "version": "fixture-release"}

@pytest.fixture(autouse=True)
def no_network_or_helper_processes(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("Orchestrator fixtures cannot open real connections or helper processes.")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", refuse)

class Clock:
    def __init__(self):
        self.now = 1000.0
        self.waits = []

    def __call__(self):
        return self.now

    def wait(self, seconds):
        self.waits.append(seconds)
        self.now += seconds

class Provider:
    def __init__(self):
        self.account_id, self.credit = "account1", 20.0
        self.pod_rows, self.volume_rows = {}, {}
        self.created, self.terminated = [], []
        self.create_error = None
        self.hidden = False

    def account(self):
        return {"id": self.account_id, "balance": self.credit}

    def balance(self):
        return self.credit

    def pods(self):
        return [] if self.hidden else copy.deepcopy(list(self.pod_rows.values()))

    def volumes(self):
        return copy.deepcopy(list(self.volume_rows.values()))

    def pod(self, identifier):
        if identifier not in self.pod_rows:
            raise ProviderError("not_found", "Synthetic pod absent.", status=404)
        return copy.deepcopy(self.pod_rows[identifier])

    def volume(self, identifier):
        if identifier not in self.volume_rows:
            raise ProviderError("not_found", "Synthetic volume absent.", status=404)
        return copy.deepcopy(self.volume_rows[identifier])

    def create_pod(self, body):
        identifier = "pod" + str(len(self.created) + 1)
        row = {**copy.deepcopy(body), "id": identifier, "cost": 0.2, "status": "RUNNING"}
        self.created.append(copy.deepcopy(row))
        self.pod_rows[identifier] = row
        if self.create_error:
            raise self.create_error
        return copy.deepcopy(row)

    def create_volume(self, *, name, size_gb, datacenter):
        row = {"id": "volume1", "name": name, "size": size_gb, "dataCenter": datacenter}
        self.volume_rows[row["id"]] = row
        return copy.deepcopy(row)

    def terminate_pod(self, identifier):
        self.terminated.append(identifier)
        self.pod_rows.pop(identifier, None)

    def availability(self, *_args):
        return [{"id": "gpu1", "availability": "HIGH"}]

def plan(clock):
    return {"schema": 1, "account_id": "account1", "balance": 20.0, "max_total": 8.0,
            "max_hourly": 2.0, "deadline_at": clock() + 1000, "data_center": "REGION-A",
            "volume_size_gb": 50, "volume_monthly_usd": 3.5, "volume_id": "",
            "download": {"type": "cpu", "id": "cpu1", "count": 2, "hourly": 0.05},
            "render": [{"type": "gpu", "id": "gpu1", "count": 1, "hourly": 0.5}],
            "images": copy.deepcopy(IMAGES), "manifest_digest": manifest_digest(MANIFEST)}

@pytest.fixture
def setup(tmp_path, monkeypatch):
    clock = Clock()
    store = ManagedStore.initialize(tmp_path / "data")
    store.write_settings({"runpod_api_key": KEY, "agent_token": "agent-fixture-" + "a" * 40,
                          "comfy_web_password": "web-fixture-" + "w" * 40})
    provider = Provider()
    installer = orch.Installer(store, provider, clock=clock, wait=clock.wait, emit=lambda *_: None,
                               guard_start=lambda *_: None)
    installer.plan = plan(clock)
    monkeypatch.setattr(orch, "load_manifest", lambda _group: copy.deepcopy(MANIFEST))
    return SimpleNamespace(clock=clock, store=store, provider=provider, installer=installer)

@pytest.fixture
def owned(setup):
    with setup.store.exclusive() as fence:
        setup.installer.fence = fence
        setup.installer.run_id = setup.store.start_run()["id"]
        yield setup

def target():
    return {"role": "download", "image": IMAGES["download"], "volume_id": "volume1",
            "data_center": "REGION-A", "instance_id": "instance1", "deadline_at": 2000,
            "compute": {"type": "cpu", "id": "cpu1", "count": 2, "hourly": 0.05}}

def create_body(name):
    return {"name": name, "image": IMAGES["download"],
            "mounts": {"network": [{"volumeId": "volume1", "path": "/workspace"}]}}

def bind_pod(owned):
    installer, provider = owned.installer, owned.provider
    intent = installer._create("pod", "download", target(), lambda name: provider.create_pod(create_body(name)))
    return {"id": intent["resource_id"], "instance_id": "instance1", "role": "download", "intent": intent}

def status():
    return {"product": "castden-agent", "protocol_version": 1, "instance_id": "instance1",
            "role": "download", "image_version": IMAGES["version"], "ready": True,
            "error": None, "storage": {"network_verified": True, "quota_bytes": 50_000_000_000}}

def task(identifier, state="succeeded", receipt_change=None):
    digest = manifest_digest(MANIFEST)
    files = [{k: row[k] for k in ("path", "bytes", "sha256")} for row in MANIFEST["files"]]
    receipt = {"manifest_sha256": digest, "files": files, "total_bytes": 10}
    receipt.update(receipt_change or {})
    return {"id": identifier, "digest": digest, "status": state, "receipt": receipt,
            "progress": {"phase": "verifying", "completed_bytes": 10}}

def test_changed_account_blocks_creation_before_claim(owned):
    owned.provider.account_id = "account2"
    with pytest.raises(orch.InstallationError, match="another account"):
        owned.installer._create("pod", "one", target(), lambda name: owned.provider.create_pod(create_body(name)))
    assert owned.provider.created == []
    assert owned.store.intents(owned.installer.run_id)[0]["status"] == "reserved"

def test_cleanup_refuses_a_different_account(owned):
    bind_pod(owned)
    owned.provider.account_id = "account2"
    with pytest.raises(orch.InstallationError, match="original account"):
        owned.installer.cleanup()
    assert owned.provider.terminated == []

@pytest.mark.parametrize("role", ["download", "renderer"])
def test_compute_creation_respects_role_disk_and_cuda_requirements(owned, role):
    pod = owned.installer._pod(role, "volume1")
    assert len(owned.provider.created) == 1
    request = owned.provider.created[0]
    assert request["id"] == pod["id"]
    assert request["image"] == IMAGES[role]
    assert request["mounts"] == {"network": [{"volumeId": "volume1", "path": "/workspace"}]}
    if role == "download":
        assert 0 < request["disk"] <= 20
        assert request["cpu"] == {"id": "cpu1", "vcpuCount": 2}
        assert "gpu" not in request and request["ports"] == ["19124/http"]
    else:
        assert request["disk"] == 40
        assert request["gpu"] == {"id": "gpu1", "count": 1, "minCudaVersion": "12.8", "minRamPerGpu": 48}
        assert "cpu" not in request and request["ports"] == ["19124/http", "8188/http"]
    again = owned.installer._pod(role, "volume1")
    assert again["id"] == pod["id"] and again["instance_id"] == pod["instance_id"]
    assert len(owned.provider.created) == 1

def test_expired_budget_does_not_leave_an_unsubmitted_request_claimed(owned):
    owned.clock.now = 3000
    with pytest.raises(orch.InstallationError, match="time limit"):
        owned.installer._create("pod", "one", target(), lambda name: owned.provider.create_pod(create_body(name)))
    assert owned.store.intents(owned.installer.run_id)[0]["status"] == "reserved"
    assert owned.provider.created == []

def test_ambiguous_create_is_never_repeated_and_cleanup_retains_unknown(owned):
    owned.provider.hidden = True
    owned.provider.create_error = ProviderError("lost_reply", "Synthetic response lost.", ambiguous=True)
    for _ in range(2):
        with pytest.raises(orch.InstallationError, match="unknown outcome"):
            owned.installer._create("pod", "one", target(), lambda name: owned.provider.create_pod(create_body(name)))
    assert len(owned.provider.created) == 1
    intent = owned.store.intents(owned.installer.run_id)[0]
    assert intent["status"] == "ambiguous" and not intent["resource_id"]
    with pytest.raises(orch.InstallationError, match="could not be confirmed"):
        owned.installer.cleanup()
    assert owned.provider.terminated == []
    owned.provider.hidden = False
    owned.installer.cleanup()
    assert owned.provider.terminated == [owned.provider.created[0]["id"]]
    assert len(owned.provider.created) == 1

def test_ambiguous_create_adoption_checks_the_entire_target(owned):
    owned.provider.hidden = True
    owned.provider.create_error = ProviderError("lost_reply", "Synthetic response lost.", ambiguous=True)
    with pytest.raises(orch.InstallationError):
        owned.installer._create("pod", "one", target(), lambda name: owned.provider.create_pod(create_body(name)))
    owned.provider.hidden = False
    owned.provider.pod_rows["pod1"]["image"] = "unrelated/image"
    with pytest.raises(orch.InstallationError, match="could not be confirmed"):
        owned.installer.cleanup()
    assert owned.provider.terminated == []

@pytest.mark.parametrize("mutation", ["image", "volume", "mount_path"])
def test_wrong_observed_image_or_mount_is_rejected(owned, mutation):
    pod = bind_pod(owned)
    row = owned.provider.pod_rows[pod["id"]]
    if mutation == "image":
        row["image"] = "unrelated/image"
    elif mutation == "volume":
        row["mounts"]["network"][0]["volumeId"] = "unrelated-volume"
    else:
        row["mounts"]["network"][0]["path"] = "/elsewhere"
    owned.installer.agent_factory = lambda *_args: SimpleNamespace(status=status)
    with pytest.raises(orch.InstallationError, match="image or mounted drive"):
        owned.installer._wait_agent(pod)

@pytest.mark.parametrize("field,bad", [("product", "other"), ("protocol_version", 2),
    ("instance_id", "another"), ("role", "renderer"), ("image_version", "old-release")])
def test_ready_service_must_match_protocol_instance_and_image(owned, field, bad):
    pod = bind_pod(owned)
    reply = status()
    reply[field] = bad
    owned.installer.agent_factory = lambda *_args: SimpleNamespace(status=lambda: reply)
    with pytest.raises(orch.InstallationError, match="does not match"):
        owned.installer._wait_agent(pod)

@pytest.mark.parametrize("reply", [{**status(), "ready": "yes"},
    {**status(), "storage": {"network_verified": False, "quota_bytes": 50_000_000_000}},
    {**status(), "storage": {"network_verified": True, "quota_bytes": 5_000_000_000}}])
def test_unverified_readiness_never_returns_success(owned, reply):
    pod = bind_pod(owned)
    owned.installer.plan["deadline_at"] = owned.clock() + 10
    owned.installer.agent_factory = lambda *_args: SimpleNamespace(status=lambda: reply)
    with pytest.raises(orch.InstallationError, match="startup limit"):
        owned.installer._wait_agent(pod)

def test_startup_error_stops_readiness_polling(owned):
    pod = bind_pod(owned)
    owned.installer.agent_factory = lambda *_args: SimpleNamespace(status=lambda: {**status(), "error": "Synthetic storage refusal."})
    with pytest.raises(orch.InstallationError, match="startup checks"):
        owned.installer._wait_agent(pod)
    assert owned.clock.waits == []

def test_verified_agent_is_returned_without_extra_wait(owned):
    pod = bind_pod(owned)
    remote = SimpleNamespace(status=status)
    owned.installer.agent_factory = lambda *_args: remote
    assert owned.installer._wait_agent(pod) is remote
    assert owned.clock.waits == []

@pytest.mark.parametrize("change", [{"manifest_sha256": "0" * 64}, {"files": []}, {"total_bytes": 11}])
def test_model_receipt_must_match_exact_requested_manifest(owned, change):
    remote = SimpleNamespace(task=lambda identifier, wait=None: task(identifier, receipt_change=change))
    with pytest.raises(orch.InstallationError, match="verifiable receipt"):
        owned.installer._install_models(remote, MANIFEST)

@pytest.mark.parametrize("field,bad", [("id", "another-task"), ("digest", "0" * 64)])
def test_model_task_identity_is_verified(owned, field, bad):
    remote = SimpleNamespace(task=lambda identifier, wait=None: {**task(identifier), field: bad})
    with pytest.raises(orch.InstallationError, match="does not match"):
        owned.installer._install_models(remote, MANIFEST)

def test_transient_task_reads_reconnect_without_resubmission(owned):
    reads, submissions, waits_seen = [], [], []
    states = [AgentError("Synthetic connection lost."), "running", AgentError("Synthetic connection lost."), "succeeded"]

    def read(identifier, wait=None):
        reads.append(identifier)
        waits_seen.append(wait)
        value = states.pop(0)
        if isinstance(value, Exception):
            raise value
        return task(identifier, state=value)

    remote = SimpleNamespace(task=read, install=lambda *args: submissions.append(args))
    assert owned.installer._install_models(remote, MANIFEST)["manifest_sha256"] == manifest_digest(MANIFEST)
    assert len(set(reads)) == 1 and submissions == []

    assert waits_seen == [orch.MODEL_TASK_POLL_WAIT_SECONDS] * 4
    assert owned.clock.waits == [5, 5]

def test_lost_task_submit_reply_reconciles_same_identifier(owned):
    saved, submissions = {}, []

    def read(identifier, wait=None):
        if identifier not in saved:
            raise AgentError("Synthetic absent task.", status=404)
        return task(identifier)

    def install(identifier, manifest):
        submissions.append(identifier)
        saved[identifier] = manifest
        raise AgentError("Synthetic accepted request lost its response.", uncertain=True)

    result = owned.installer._install_models(SimpleNamespace(task=read, install=install), MANIFEST)
    assert result["manifest_sha256"] == manifest_digest(MANIFEST)
    assert len(submissions) == 1

def test_failed_model_task_has_bounded_separate_repair_attempts(owned):
    reads = []

    def read(identifier, wait=None):
        reads.append(identifier)
        return task(identifier, state="failed")

    with pytest.raises(orch.InstallationError, match="needs attention"):
        owned.installer._install_models(SimpleNamespace(task=read), MANIFEST)
    assert len(reads) == len(set(reads)) == 3

def test_stop_requires_observed_absence(owned):
    pod = bind_pod(owned)
    owned.provider.terminate_pod = lambda identifier: owned.provider.terminated.append(identifier)
    with pytest.raises(orch.InstallationError, match="not yet confirmed"):
        owned.installer.stop(pod["id"])
    assert owned.provider.terminated == [pod["id"]]
    assert pod["id"] in owned.provider.pod_rows

def test_stop_refuses_a_resource_without_a_bound_intent(owned):
    owned.provider.pod_rows["unrelated"] = {"id": "unrelated", **create_body("unrelated-work")}
    with pytest.raises(orch.InstallationError, match="ownership|record|managed|bound"):
        owned.installer.stop("unrelated")
    assert owned.provider.terminated == []

def test_cleanup_does_not_follow_changed_resource_ownership(owned):
    pod = bind_pod(owned)
    owned.provider.pod_rows[pod["id"]]["name"] = "unrelated-work"
    with pytest.raises(orch.InstallationError):
        owned.installer.cleanup()
    assert owned.provider.terminated == []

def test_intents_and_events_do_not_contain_runtime_credentials(owned):
    owned.installer._pod("download", "volume1")
    recorded = json.dumps(owned.store.intents(owned.installer.run_id))
    assert KEY not in recorded and "CASTDEN_AGENT_TOKEN" not in recorded
    owned.store.event(owned.installer.run_id, "test", "credential " + KEY, {"env": {"API_KEY": KEY}})
    assert KEY not in json.dumps(owned.store.events(owned.installer.run_id))

    assert "RUNPOD_API_KEY" not in owned.provider.created[0]["env"]
    assert KEY not in json.dumps(owned.provider.created[0]["env"])

def catalog():
    gpus = [{"id": "gpu1", "manufacturer": "NVIDIA", "memory": 48, "price": {"secure": 0.6}}]
    cpus = [{"id": "cpu1", "vcpu": {"min": 2}, "price": {"securePerVcpu": 0.02}},
            {"id": "cpu-cheapest", "vcpu": {"min": 2}, "price": {"securePerVcpu": 0.001}}]
    centers = [
        {"id": "REGION-A", "networkVolumeTypes": ["STANDARD"],
         "gpuAvailability": [{"id": "gpu1", "availability": "HIGH"}],
         "cpuAvailability": [{"id": "cpu1", "availability": "HIGH"}]},
        {"id": "REGION-B", "networkVolumeTypes": ["STANDARD"], "gpuAvailability": [],
         "cpuAvailability": [{"id": "cpu-cheapest", "availability": "HIGH"}]}]
    return gpus, cpus, centers

def test_cheapest_download_machine_must_share_an_available_gpu_region():
    value = choose_plan({"id": "a", "balance": 20}, *catalog(), model_bytes=21_000_000_000)
    assert value["data_center"] == "REGION-A"
    assert value["download"]["type"] == "cpu"
    assert value["download"]["id"] == "cpu1" and value["download"]["hourly"] == 0.04
    assert value["render"][0]["id"] == "gpu1"

def test_existing_volume_prevents_silent_region_change():
    with pytest.raises(PlanError, match="No region"):
        choose_plan({"id": "a", "balance": 20}, *catalog(), model_bytes=21_000_000_000,
                    volume={"id": "kept", "dataCenter": "REGION-B", "size": 100})

def test_existing_volume_capacity_is_preserved_in_quote():
    value = choose_plan({"id": "a", "balance": 20}, *catalog(), model_bytes=21_000_000_000,
                        volume={"id": "kept", "dataCenter": "REGION-A", "size": 100})
    assert value["volume_size_gb"] == 100 and value["volume_id"] == "kept"

def test_a_saved_drive_smaller_than_the_models_is_enlarged_not_refused():
    value = choose_plan({"id": "a", "balance": 20}, *catalog(), model_bytes=60_000_000_000,
                        volume={"id": "kept", "dataCenter": "REGION-A", "size": 50})
    assert value["volume_id"] == "kept" and value["volume_grows_from"] == 50
    assert value["volume_size_gb"] == 100 and value["volume_monthly_usd"] == 7.0

def test_a_saved_drive_that_holds_the_models_is_never_marked_to_grow():
    value = choose_plan({"id": "a", "balance": 20}, *catalog(), model_bytes=21_000_000_000,
                        volume={"id": "kept", "dataCenter": "REGION-A", "size": 50})
    assert "volume_grows_from" not in value and value["volume_size_gb"] == 50

class GrowingDrive:
    def __init__(self, size, *, honours=True):
        self.size, self.honours, self.patches = size, honours, []

    def volume(self, identifier):
        return {"id": identifier, "size": self.size, "dataCenter": "REGION-A"}

    def grow_volume(self, identifier, size_gb):
        self.patches.append((identifier, size_gb))
        if self.honours:
            self.size = size_gb
        return {"id": identifier, "size": self.size}

def test_growing_a_drive_patches_once_and_confirms_the_new_size():
    drive = GrowingDrive(50)
    assert orch.grow_drive(drive, "kept", 60)["size"] == 60 and drive.patches == [("kept", 60)]
    assert orch.grow_drive(drive, "kept", 60)["size"] == 60 and drive.patches == [("kept", 60)]

def test_a_drive_runpod_did_not_enlarge_stops_before_anything_is_rented():
    with pytest.raises(orch.InstallationError, match="did not confirm the drive at 60 GB"):
        orch.grow_drive(GrowingDrive(50, honours=False), "kept", 60)

@pytest.mark.parametrize("code", [301, 307, 401, 403, 408, 500])
def test_agent_errors_do_not_leak_tokens_or_replay_mutations(code):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(code, text=KEY, headers={"Location": "https://foreign.invalid/" + KEY})

    remote = Agent("fixturepod", KEY, transport=httpx.MockTransport(respond))
    with pytest.raises(AgentError) as error:
        remote.install("install-one", MANIFEST)
    assert KEY not in str(error.value) and KEY not in repr(remote)
    assert len(requests) == 1

def test_agent_mutation_transport_failure_is_uncertain():
    calls = []

    def respond(request):
        calls.append(request)
        raise httpx.ReadTimeout(KEY, request=request)

    remote = Agent("fixturepod", KEY, transport=httpx.MockTransport(respond))
    with pytest.raises(AgentError) as error:
        remote.install("install-one", MANIFEST)
    assert error.value.uncertain and len(calls) == 1 and KEY not in str(error.value)

def test_agent_rejects_oversized_success_response():
    remote = Agent("fixturepod", KEY, transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"x" * 100)))
    with pytest.raises(AgentError, match="exceeded"):
        remote.request("GET", "/v1/status", limit=10)

@pytest.mark.parametrize("path", ["//foreign.invalid/", "https://foreign.invalid/", "/status\r\nX-Test: bad"])
def test_agent_refuses_unsafe_request_targets(path):
    remote = Agent("fixturepod", KEY, transport=httpx.MockTransport(lambda _: pytest.fail("Unsafe target was sent.")))
    with pytest.raises(AgentError, match="invalid"):
        remote.request("GET", path)

def test_agent_task_long_poll_sends_a_bounded_wait_query(monkeypatch):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"id": "one", "status": "running"})

    remote = Agent("fixturepod", KEY, transport=httpx.MockTransport(respond))
    result = remote.task("one", wait=25)
    assert result == {"id": "one", "status": "running"}
    assert str(requests[0].url).endswith("/v1/tasks/one?wait=25")
    
    remote.task("one")
    assert str(requests[1].url).endswith("/v1/tasks/one")
    for bad_wait in (31, -1, True, "25"):
        with pytest.raises(AgentError, match="poll interval"):
            remote.task("one", wait=bad_wait)
    assert len(requests) == 2

class ReachedStage(RuntimeError):
    pass

def saved_expired_run(setup, *, ambiguous=False, expired=True, refused=False):
    with setup.store.exclusive() as fence:
        run_id = setup.store.start_run()["id"]
        old_plan = plan(setup.clock)
        old_plan.update(deadline_at=setup.clock() - 1 if expired else setup.clock() + 500, epoch=2)
        orch.save_json(setup.store.directory / "runs" / run_id / "plan.json", old_plan)
        intent = setup.store.reserve_intent(run_id, "pod", target(), key=run_id + ":download-2-0-0")
        setup.store.claim_intent(intent["id"], fence)
        if refused:
            setup.store.finish_intent(intent["id"], "refused", fence=fence)
        elif ambiguous:
            setup.store.finish_intent(intent["id"], "ambiguous", fence=fence)
        else:
            row = setup.provider.create_pod(create_body(intent["resource_name"]))
            setup.store.finish_intent(intent["id"], "succeeded", resource_id=row["id"], fence=fence)
        setup.store.update_run(run_id, "needs_attention")
    return run_id, old_plan, intent

def test_expired_plan_gets_new_epoch_only_after_old_compute_is_confirmed_gone(setup, monkeypatch):
    run_id, old_plan, intent = saved_expired_run(setup)
    old_target = copy.deepcopy(intent["target"])

    def reached():
        assert setup.provider.terminated == ["pod1"]
        assert setup.provider.pod_rows == {}
        raise ReachedStage("New epoch reached storage after cleanup.")

    monkeypatch.setattr(setup.installer, "_volume", reached)
    with pytest.raises(ReachedStage):
        setup.installer.install(run_id=run_id)
    refreshed = orch.read_json(setup.store.directory / "runs" / run_id / "plan.json")
    assert refreshed["epoch"] == 3
    assert setup.clock() < refreshed["deadline_at"] <= setup.clock() + 7200
    assert setup.store.intent(intent["id"])["target"] == old_target
    assert len(setup.provider.created) == 1

def test_attention_resume_cleans_old_compute_before_new_epoch_without_resetting_live_budget(setup, monkeypatch):
    run_id, old_plan, intent = saved_expired_run(setup, expired=False)
    setup.provider.credit = 17
    original_target = copy.deepcopy(intent["target"])

    def reached():
        assert setup.provider.terminated == ["pod1"] and not setup.provider.pod_rows
        refreshed = orch.read_json(setup.store.directory / "runs" / run_id / "plan.json")
        assert refreshed == {**old_plan, "epoch": 3}
        raise ReachedStage("Old compute was released before reaching storage.")

    monkeypatch.setattr(setup.installer, "_volume", reached)
    with pytest.raises(ReachedStage):
        setup.installer.install(run_id=run_id)
    assert setup.store.intent(intent["id"])["target"] == original_target
    assert len(setup.provider.created) == 1

def test_attention_resume_after_refusal_uses_new_operation_without_extending_live_deadline(setup, monkeypatch):
    run_id, old_plan, intent = saved_expired_run(setup, expired=False, refused=True)
    created = []

    def reached():
        created.append(setup.installer._pod("download", "volume1"))
        raise ReachedStage("Fresh operation passed the saved refused request.")

    monkeypatch.setattr(setup.installer, "_volume", reached)
    with pytest.raises(ReachedStage):
        setup.installer.install(run_id=run_id)
    assert orch.read_json(setup.store.directory / "runs" / run_id / "plan.json") == {**old_plan, "epoch": 3}
    assert setup.store.intent(intent["id"])["status"] == "refused"
    assert len(created) == 1 and len(setup.provider.created) == 1
    assert created[0]["intent"]["operation_key"] == run_id + ":download-3-0-0"
    assert setup.provider.created[0]["disk"] == 20
    assert setup.provider.terminated == [created[0]["id"]]

@pytest.mark.parametrize("expired", [True, False])
def test_unresolved_old_creation_blocks_deadline_extension_and_new_epoch(setup, expired):
    run_id, old_plan, _intent = saved_expired_run(setup, ambiguous=True, expired=expired)
    with pytest.raises(orch.InstallationError, match="could not be confirmed"):
        setup.installer.install(run_id=run_id)
    assert orch.read_json(setup.store.directory / "runs" / run_id / "plan.json") == old_plan
    assert setup.provider.created == [] and setup.provider.terminated == []

def test_expired_plan_cannot_reset_its_original_spending_limit(setup):
    run_id, old_plan, _intent = saved_expired_run(setup)
    setup.provider.credit = 11
    with pytest.raises(orch.InstallationError, match="spending limit"):
        setup.installer.install(run_id=run_id)
    assert orch.read_json(setup.store.directory / "runs" / run_id / "plan.json")["deadline_at"] == old_plan["deadline_at"]
    assert setup.provider.terminated == ["pod1"]

def test_full_resume_checks_saved_account_before_cleanup_or_new_creation(setup):
    run_id, _old_plan, _intent = saved_expired_run(setup)
    setup.provider.account_id = "another-account"
    with pytest.raises(orch.InstallationError, match="different RunPod account"):
        setup.installer.install(run_id=run_id)
    assert setup.provider.terminated == [] and len(setup.provider.created) == 1
    assert "account_id" not in setup.store.read_settings()

@pytest.fixture
def full_flow(setup, monkeypatch):
    """"""
    value = SimpleNamespace(instance="renderer-instance-one", proofs=[], cleanups=[], stops=[], fail_proof=False)
    monkeypatch.setattr(setup.installer, "_volume", lambda: "volume1")
    monkeypatch.setattr(setup.installer, "_pod", lambda role, volume, **_: {
        "id": "downloadpod" if role == "download" else "rendererpod",
        "role": role, "instance_id": "download-instance" if role == "download" else value.instance})
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: SimpleNamespace(
        url=f"https://{pod['id']}-19124.proxy.runpod.net",
        renderer_credential=lambda: "synthetic-renderer-token"))
    monkeypatch.setattr(setup.installer, "_install_models", lambda *_args: task("install")["receipt"])
    monkeypatch.setattr(setup.installer, "_wait_comfy", lambda *_args: {"fixture": True})
    monkeypatch.setattr(setup.installer, "_ack_proofs", lambda *_args: None)
    monkeypatch.setattr(setup.installer, "stop", value.stops.append)
    monkeypatch.setattr(setup.installer, "cleanup", lambda: value.cleanups.append(value.instance))
    setup.installer.agent_factory = lambda pod_id, token, **_kwargs: SimpleNamespace(url=f"https://{pod_id}-8188.proxy.runpod.net")
    monkeypatch.setitem(sys.modules, "engine", SimpleNamespace(configure=lambda **_kwargs: None, runtime=lambda: None))
    monkeypatch.setattr(orch, "qualification_cases", lambda: [{"id": "portrait", "workflow": {"fixture": True}, "workflow_sha256": "c" * 64}])

    def qualify(_agent, _workflow, operation, _directory, **_kwargs):
        value.proofs.append((value.instance, operation))
        if value.fail_proof:
            raise ReachedStage("Synthetic interrupted qualification.")
        return {"status": "succeeded", "sha256": "d" * 64}

    monkeypatch.setitem(sys.modules, "installer.managed.proof", SimpleNamespace(
        qualify=qualify, _workflow=lambda workflow, operation: (workflow, "output", "fixture-hash")))
    monkeypatch.setitem(sys.modules, "engine.rendering.requirements", SimpleNamespace(readiness_problems=lambda *_args: []))
    from installer.local_comfy import contracts
    monkeypatch.setattr(contracts, "build_lock", lambda *_args: {"digest": "fixture-requirements"})
    monkeypatch.setitem(sys.modules, "server.studio_modules", SimpleNamespace(RPGModule=lambda *_args: SimpleNamespace(install=lambda: None)))
    return setup, value

def test_proof_operation_changes_when_resume_uses_a_replacement_instance(full_flow):
    setup, flow = full_flow
    flow.fail_proof = True
    with pytest.raises(ReachedStage):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    run_id = setup.installer.run_id
    assert setup.store.run(run_id)["status"] == "needs_attention"
    flow.instance = "renderer-instance-two"
    flow.fail_proof = False
    receipt = setup.installer.install(run_id=run_id)
    assert receipt["run_id"] == run_id
    assert len(flow.proofs) == 2
    assert flow.proofs[0][1] != flow.proofs[1][1]
    assert setup.store.run(run_id)["status"] == "succeeded"

def test_keep_running_does_not_skip_cleanup_if_final_receipt_write_fails(full_flow, monkeypatch):
    setup, flow = full_flow
    original = orch.save_json

    def save(path, value):
        if path.name == "complete.json":
            raise OSError("Synthetic final receipt write failure.")
        return original(path, value)

    monkeypatch.setattr(orch, "save_json", save)
    with pytest.raises(StoreError):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    assert flow.cleanups == [flow.instance]
    assert setup.store.run(setup.installer.run_id)["status"] == "needs_attention"

def test_a_start_left_unfinished_on_a_set_up_disk_is_retired_and_the_next_start_begins_fresh(full_flow, monkeypatch):
    setup, flow = full_flow
    setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    flow.fail_proof = True
    with pytest.raises(ReachedStage):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES, allow_reattach=False)
    stale = setup.installer.run_id
    assert setup.store.run(stale)["status"] == "needs_attention"
    flow.fail_proof = False
    released = len(flow.cleanups)
    looked = []
    monkeypatch.setattr(setup.installer, "_reattach_target", lambda manifest: looked.append(setup.installer.run_id))
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    assert setup.store.run(stale)["status"] == "cancelled"
    assert receipt["run_id"] != stale and setup.store.run(receipt["run_id"])["status"] == "succeeded"
    assert looked == [receipt["run_id"]], "the new start is a fresh plan, so it may reattach"
    assert len(flow.cleanups) > released, "the unfinished start's machine is released first"
    kinds = [event["kind"] for event in setup.store.events(stale, limit=200)["items"]]
    assert "start_retired" in kinds

def test_an_unfinished_first_setup_is_resumed_not_retired(full_flow):
    setup, flow = full_flow
    flow.fail_proof = True
    with pytest.raises(ReachedStage):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    first = setup.installer.run_id
    flow.fail_proof = False
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    assert receipt["run_id"] == first

def test_completed_run_returns_receipt_without_new_resource_or_proof_work(full_flow):
    setup, flow = full_flow
    first = setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    before = (list(flow.proofs), list(flow.stops), list(flow.cleanups))
    second = setup.installer.install(run_id=first["run_id"])
    assert first == second
    assert (flow.proofs, flow.stops, flow.cleanups) == before

def test_comfy_requires_cuda_and_validates_the_exact_node_contract(owned, monkeypatch):
    requests, checked = [], []
    info = {"FixtureNode": {"input": {"required": {"model": [["fixture.safetensors"]]}}}}

    def request(method, path, **kwargs):
        requests.append((method, path, kwargs))
        return {"devices": [{"type": "cuda"}]} if path == "/system_stats" else info

    monkeypatch.setitem(sys.modules, "engine.rendering.requirements", SimpleNamespace(
        rpg_problems=lambda received: checked.append(received) or []))
    assert owned.installer._wait_comfy(SimpleNamespace(request=request)) == info
    assert checked == [info]
    assert requests == [("GET", "/system_stats", {}), ("GET", "/object_info", {"limit": 16_000_000})]
    assert owned.clock.waits == []

@pytest.mark.parametrize("devices", [[], [{"type": "cpu"}], [None], None])
def test_comfy_refuses_missing_or_malformed_cuda_evidence(owned, monkeypatch, devices):
    monkeypatch.setitem(sys.modules, "engine.rendering.requirements", SimpleNamespace(
        rpg_problems=lambda *_args: pytest.fail("Invalid GPU evidence reached workflow validation.")))
    remote = SimpleNamespace(request=lambda method, path, **kwargs: {"devices": devices} if path == "/system_stats" else {})
    with pytest.raises(orch.InstallationError, match="CUDA|device|health"):
        owned.installer._wait_comfy(remote)

def test_comfy_missing_models_are_recorded_and_cannot_pass(owned, monkeypatch):
    problem = "Fixture recipe: required model is missing"
    monkeypatch.setitem(sys.modules, "engine.rendering.requirements", SimpleNamespace(rpg_problems=lambda _info: [problem]))
    remote = SimpleNamespace(request=lambda method, path, **kwargs: {"devices": [{"type": "cuda"}]} if path == "/system_stats" else {})
    with pytest.raises(orch.InstallationError, match="inventory"):
        owned.installer._wait_comfy(remote)
    events = owned.store.events(owned.installer.run_id)["items"]
    assert any(row["kind"] == "inventory_failed" and row["data"]["problems"] == [problem] for row in events)

def test_comfy_startup_connection_loss_is_retried_before_inventory(owned, monkeypatch):
    called = []

    def request(method, path, **kwargs):
        called.append(path)
        if len(called) == 1:
            raise AgentError("Synthetic startup connection loss.")
        return {"devices": [{"type": "cuda"}]} if path == "/system_stats" else {"FixtureNode": {}}

    monkeypatch.setitem(sys.modules, "engine.rendering.requirements", SimpleNamespace(rpg_problems=lambda _info: []))
    assert owned.installer._wait_comfy(SimpleNamespace(request=request)) == {"FixtureNode": {}}
    assert called == ["/system_stats", "/system_stats", "/object_info"]
    assert owned.clock.waits == [5]

def test_comfy_startup_renews_management_lease_before_each_health_attempt(owned, monkeypatch):
    calls = []
    polls = 0

    def lease(method, path, body):
        calls.append((method, path, body))
        return {"ok": True}

    def read(method, path, **kwargs):
        nonlocal polls
        calls.append((method, path, kwargs))
        if path == "/system_stats":
            polls += 1
            if polls == 1:
                raise AgentError("Synthetic interrupted startup.")
            return {"devices": [{"type": "cuda"}]}
        return {"FixtureNode": {}}

    monkeypatch.setitem(sys.modules, "engine.rendering.requirements", SimpleNamespace(rpg_problems=lambda _info: []))
    assert owned.installer._wait_comfy(SimpleNamespace(request=read), SimpleNamespace(request=lease)) == {"FixtureNode": {}}
    assert calls == [("POST", "/v1/lease", {"seconds": 900}), ("GET", "/system_stats", {}),
                     ("POST", "/v1/lease", {"seconds": 900}), ("GET", "/system_stats", {}),
                     ("GET", "/object_info", {"limit": 16_000_000})]
    assert owned.clock.waits == [5]

@pytest.mark.parametrize("code", [401, 403])
def test_comfy_auth_failure_is_not_retried(owned, code):
    def request(*_args, **_kwargs):
        raise AgentError("Synthetic auth refusal.", status=code)

    with pytest.raises(orch.InstallationError, match="credential"):
        owned.installer._wait_comfy(SimpleNamespace(request=request))
    assert owned.clock.waits == []

def test_comfy_unavailable_service_has_a_bounded_startup_wait(owned):
    owned.installer.plan["deadline_at"] = owned.clock() + 10

    def request(*_args, **_kwargs):
        raise AgentError("Synthetic unavailable service.", status=503)

    with pytest.raises(orch.InstallationError, match="startup limit"):
        owned.installer._wait_comfy(SimpleNamespace(request=request))
    assert owned.clock.waits == [5, 5]

def local_proof(tmp_path, operation="proof-one"):
    
    path = tmp_path / f"{operation}.png"
    data = b"synthetic qualification bytes"
    path.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    proof = {"operation_id": operation, "png": str(path), "sha256": digest}
    orch.save_json(path.with_suffix(".receipt.json"), {"schema": 1, **proof})
    return proof, path

def test_acknowledgement_selects_only_exact_operation_and_saved_hash(owned, tmp_path):
    proof, path = local_proof(tmp_path)
    matching = {"path": "output/castden-qualified/proof-one_00001_.png", "sha256": proof["sha256"]}
    requests = []

    def request(method, endpoint, body=None):
        requests.append((method, endpoint, body))
        assert path.exists() and path.with_suffix(".receipt.json").exists()
        return {"items": [matching,
            {"path": "output/castden-qualified/proof-one_00002_.png", "sha256": "0" * 64},
            {"path": "output/castden-qualified/unrelated_00001_.png", "sha256": proof["sha256"]},
            {"path": "input/proof-one_00001_.png", "sha256": proof["sha256"]}]}

    owned.installer._ack_proofs(SimpleNamespace(request=request), [proof, {"equivalent_to": "proof-one"}])
    assert requests == [("GET", "/v1/artifacts", None), ("POST", "/v1/artifacts/ack", {"items": [matching]})]
    assert path.exists()

@pytest.mark.parametrize("changed", ["local_file", "receipt_hash", "missing_receipt"])
def test_local_corruption_prevents_every_remote_ack_request(owned, tmp_path, changed):
    proof, path = local_proof(tmp_path)
    if changed == "local_file":
        path.write_bytes(b"changed synthetic bytes")
    elif changed == "receipt_hash":
        orch.save_json(path.with_suffix(".receipt.json"), {"sha256": "0" * 64})
    else:
        path.with_suffix(".receipt.json").unlink()
    remote = SimpleNamespace(request=lambda *_args: pytest.fail("Corrupt local proof reached the agent."))
    with pytest.raises(orch.InstallationError):
        owned.installer._ack_proofs(remote, [proof])

def test_unrelated_remote_artifacts_are_not_acknowledged(owned, tmp_path):
    proof, _path = local_proof(tmp_path)
    requests = []

    def request(method, endpoint, body=None):
        requests.append((method, endpoint))
        return {"items": [{"path": "output/unrelated.png", "sha256": proof["sha256"]}]}

    owned.installer._ack_proofs(SimpleNamespace(request=request), [proof])
    assert requests == [("GET", "/v1/artifacts")]

@pytest.mark.parametrize("failed_endpoint", ["/v1/artifacts", "/v1/artifacts/ack"])
def test_ack_connection_failure_keeps_local_proof_and_reports_uncertainty(owned, tmp_path, failed_endpoint):
    proof, path = local_proof(tmp_path)
    requests = []

    def request(method, endpoint, body=None):
        requests.append((method, endpoint))
        if endpoint == failed_endpoint:
            raise AgentError("Synthetic acknowledgement connection loss.", uncertain=method == "POST")
        return {"items": [{"path": "output/castden-qualified/proof-one_00001_.png", "sha256": proof["sha256"]}]}

    with pytest.raises(AgentError):
        owned.installer._ack_proofs(SimpleNamespace(request=request), [proof])
    assert path.exists() and path.with_suffix(".receipt.json").exists()
    assert len([method for method, _ in requests if method == "POST"]) <= 1

def test_renderer_credential_survives_provider_proxy_lag(setup, monkeypatch):
    """"""
    monkeypatch.setattr(setup.installer, "_budget", lambda: None)
    monkeypatch.setattr(setup.installer, "_say", lambda *_args, **_kwargs: None)
    attempts = []

    def credential():
        attempts.append(1)
        if len(attempts) < 3:
            raise AgentError("The managed service is not ready for this request (HTTP 404).", status=404)
        return "synthetic-renderer-token"

    agent = SimpleNamespace(renderer_credential=credential)
    assert setup.installer._renderer_credential(agent) == "synthetic-renderer-token"
    assert len(attempts) == 3

def test_renderer_credential_never_retries_a_rejected_credential(setup, monkeypatch):
    """"""
    monkeypatch.setattr(setup.installer, "_budget", lambda: None)
    monkeypatch.setattr(setup.installer, "_say", lambda *_args, **_kwargs: None)
    for status in (401, 403):
        attempts = []

        def credential():
            attempts.append(1)
            raise AgentError("Agent authentication failed.", status=status)

        with pytest.raises(AgentError):
            setup.installer._renderer_credential(SimpleNamespace(renderer_credential=credential))
        assert attempts == [1]

def test_renderer_credential_gives_up_inside_its_own_bound(setup, monkeypatch):
    """"""
    monkeypatch.setattr(setup.installer, "_budget", lambda: None)
    monkeypatch.setattr(setup.installer, "_say", lambda *_args, **_kwargs: None)
    attempts = []

    def credential():
        attempts.append(1)
        raise AgentError("The managed service is not ready for this request (HTTP 404).", status=404)

    with pytest.raises(AgentError):
        setup.installer._renderer_credential(SimpleNamespace(renderer_credential=credential))
    assert len(attempts) > 1

def test_stop_request_during_model_poll_is_durable_and_releases_owned_compute(owned):
    import threading
    owned.store.write_settings({"account_id": "account1"})
    pod = bind_pod(owned)
    orch.save_json(owned.store.directory / "runs" / owned.installer.run_id / "plan.json", owned.installer.plan)
    outcomes = []
    def poll(identifier, wait=None):
        def stop_from_other_client():
            other = orch.Installer(ManagedStore(owned.store.directory.parent), owned.provider, emit=lambda *_: None)
            outcomes.append(other.request_stop(owned.installer.run_id))
        worker = threading.Thread(target=stop_from_other_client)
        worker.start(); worker.join(timeout=2)
        assert not worker.is_alive(), "Stop must not wait for the operation lock"
        return task(identifier, state="running")
    with pytest.raises(orch.InstallationCancelled):
        owned.installer._install_models(SimpleNamespace(task=poll), MANIFEST)
    assert outcomes[0]["stopping"] and not outcomes[0]["stopped"]
    assert owned.store.cancellation_requested(owned.installer.run_id)
    owned.installer.finish_stop()
    assert pod["id"] not in owned.provider.pod_rows
    assert owned.store.run(owned.installer.run_id)["stage"] == "stopped"
    assert len(owned.provider.created) == 1

def test_cancellation_after_accepted_create_stops_before_next_resource(owned):
    original = owned.provider.create_pod
    def create(body):
        result = original(body)
        ManagedStore(owned.store.directory.parent).request_cancel(owned.installer.run_id)
        return result
    owned.provider.create_pod = create
    pod = bind_pod(owned)
    with pytest.raises(orch.InstallationCancelled):
        owned.installer._budget()
    owned.installer.cleanup()
    assert owned.provider.terminated == [pod["id"]]
    assert not owned.provider.pod_rows

def test_cancelled_install_runs_cleanup_and_explicit_resume_reuses_run(full_flow):
    setup, flow = full_flow
    original = setup.installer._install_models
    def stop_during_models(*args):
        setup.store.request_cancel(setup.installer.run_id)
        setup.installer._budget()
    setup.installer._install_models = stop_during_models
    with pytest.raises(orch.InstallationCancelled):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    run = setup.store.run(setup.installer.run_id)
    assert run["stage"] == "stopped" and run["status"] == "needs_attention"
    assert flow.cleanups and not flow.proofs
    setup.installer._install_models = original
    receipt = setup.installer.install(run_id=run["id"])
    assert receipt["run_id"] == run["id"]
    assert not setup.store.cancellation_requested(run["id"])

def test_stop_from_different_account_cannot_cancel_owner(setup):
    setup.store.write_settings({"account_id": "original-account"})
    run = setup.store.start_run()
    with pytest.raises(orch.InstallationError, match="owns"):
        setup.installer.request_stop(run["id"])
    assert not setup.store.cancellation_requested(run["id"])

def test_resuming_a_cancelled_remote_download_uses_a_new_task_and_same_manifest(owned):
    identifiers = []
    def read(identifier, wait=None):
        identifiers.append(identifier)
        return task(identifier, state="cancelled" if len(identifiers) == 1 else "succeeded")
    receipt = owned.installer._install_models(SimpleNamespace(task=read), MANIFEST)
    assert receipt["manifest_sha256"] == manifest_digest(MANIFEST)
    assert len(identifiers) == 2 and identifiers[0] != identifiers[1]

def test_finishing_downloads_on_retained_drive_does_not_require_gpu_capacity(full_flow):
    setup, flow = full_flow
    setup.provider.create_volume(name="castden-kept", size_gb=50, datacenter="REGION-A")
    setup.store.write_settings({"volume_id": "volume1"})
    def unavailable(*args):
        raise AssertionError("CPU-only resume must not require GPU availability")
    setup.provider.availability = unavailable
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES, stop_after="models")
    assert receipt["volume_id"] == "volume1" and receipt["stopped_after"] == "models"
    assert not flow.proofs

def test_attention_resume_adopts_the_current_release_name_for_the_same_images(setup, monkeypatch):
    run_id, old_plan, _intent = saved_expired_run(setup, expired=False)
    renamed = {**IMAGES, "version": "renamed-release"}
    monkeypatch.setattr(orch, "release_record", lambda *a, **k: renamed)

    def reached():
        saved = orch.read_json(setup.store.directory / "runs" / run_id / "plan.json")
        assert saved["images"] == renamed
        raise ReachedStage("The resumed plan names the current release.")

    monkeypatch.setattr(setup.installer, "_volume", reached)
    with pytest.raises(ReachedStage):
        setup.installer.install(run_id=run_id)

def test_attention_resume_keeps_saved_images_when_the_release_names_others(setup, monkeypatch):
    run_id, old_plan, _intent = saved_expired_run(setup, expired=False)
    other = {"download": "castden/comfyui@sha256:" + "9" * 64, "renderer": "castden/comfyui@sha256:" + "8" * 64, "version": "other"}
    monkeypatch.setattr(orch, "release_record", lambda *a, **k: other)

    def reached():
        saved = orch.read_json(setup.store.directory / "runs" / run_id / "plan.json")
        assert saved["images"] == old_plan["images"]
        raise ReachedStage("Different images are never swapped into a saved plan.")

    monkeypatch.setattr(setup.installer, "_volume", reached)
    with pytest.raises(ReachedStage):
        setup.installer.install(run_id=run_id)

def test_the_plan_ranks_render_cards_by_cost_per_frame():
    gpus = [{"id": "NVIDIA L4", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.59}},
            {"id": "NVIDIA RTX PRO 4000 Blackwell", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.57}},
            {"id": "NVIDIA GeForce RTX 4090", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.89}},
            {"id": "unmeasured", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.30}}]
    cpus = [{"id": "cpu1", "vcpu": {"min": 2}, "price": {"securePerVcpu": 0.02}}]
    centers = [{"id": "REGION-A", "networkVolumeTypes": ["STANDARD"],
                "gpuAvailability": [{"id": g["id"], "availability": "HIGH"} for g in gpus],
                "cpuAvailability": [{"id": "cpu1", "availability": "HIGH"}]}]
    value = choose_plan({"id": "a", "balance": 20}, gpus, cpus, centers, model_bytes=21_000_000_000, min_vram=24)
    assert [row["id"] for row in value["render"]] == [
        "NVIDIA GeForce RTX 4090", "NVIDIA RTX PRO 4000 Blackwell", "NVIDIA L4", "unmeasured"]

def test_the_plan_skips_mig_slices_and_picks_the_region_with_the_cheapest_frame():
    gpus = [{"id": "NVIDIA RTX PRO 6000 Blackwell Server Edition MIG 1g.24gb", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.30}},
            {"id": "NVIDIA GeForce RTX 4090", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.89}},
            {"id": "NVIDIA L4", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.39}}]
    cpus = [{"id": "cpu1", "vcpu": {"min": 2}, "price": {"securePerVcpu": 0.02}}]
    centers = [{"id": "SLICES", "networkVolumeTypes": ["STANDARD"],
                "gpuAvailability": [{"id": gpus[0]["id"], "availability": "HIGH"}, {"id": "NVIDIA L4", "availability": "HIGH"}],
                "cpuAvailability": [{"id": "cpu1", "availability": "HIGH"}]},
               {"id": "FAST", "networkVolumeTypes": ["STANDARD"],
                "gpuAvailability": [{"id": "NVIDIA GeForce RTX 4090", "availability": "MEDIUM"}],
                "cpuAvailability": [{"id": "cpu1", "availability": "HIGH"}]}]
    value = choose_plan({"id": "a", "balance": 20}, gpus, cpus, centers, model_bytes=21_000_000_000, min_vram=24)
    assert value["data_center"] == "FAST"
    assert [row["id"] for row in value["render"]] == ["NVIDIA GeForce RTX 4090"]
    assert "_best" not in value

def test_a_region_with_a_card_in_stock_beats_one_whose_cards_are_all_scarce():
    gpus = [{"id": "NVIDIA GeForce RTX 5090", "manufacturer": "NVIDIA", "memory": 32, "price": {"secure": 1.19}},
            {"id": "NVIDIA GeForce RTX 4090", "manufacturer": "NVIDIA", "memory": 24, "price": {"secure": 0.89}}]
    cpus = [{"id": "cpu1", "vcpu": {"min": 2}, "price": {"securePerVcpu": 0.02}}]
    centers = [{"id": "SCARCE", "networkVolumeTypes": ["STANDARD"],
                "gpuAvailability": [{"id": "NVIDIA GeForce RTX 5090", "availability": "LOW"}],
                "cpuAvailability": [{"id": "cpu1", "availability": "HIGH"}]},
               {"id": "STOCKED", "networkVolumeTypes": ["STANDARD"],
                "gpuAvailability": [{"id": "NVIDIA GeForce RTX 4090", "availability": "HIGH"}],
                "cpuAvailability": [{"id": "cpu1", "availability": "HIGH"}]}]
    value = choose_plan({"id": "a", "balance": 20}, gpus, cpus, centers, model_bytes=21_000_000_000, min_vram=24)
    assert value["data_center"] == "STOCKED"

def test_the_plan_keeps_cheaper_spares_for_filling_the_drive():
    value = choose_plan({"id": "a", "balance": 20}, *catalog(), model_bytes=21_000_000_000)
    assert [one["id"] for one in value["download_spares"]] == ["gpu1"]
    assert all(one["hourly"] <= value["max_hourly"] for one in value["download_spares"])

def test_a_taken_preparation_machine_moves_to_the_next_spare(owned, monkeypatch):
    
    from installer.managed.provider import ProviderError
    owned.installer.plan["download_spares"] = [{"type": "cpu", "id": "cpu2", "count": 2, "hourly": 0.07}]
    created = owned.provider.create_pod

    def create(body):
        if body.get("cpu", {}).get("id") == "cpu1":
            raise ProviderError("unavailable", "There are no instances currently available", status=409)
        return created(body)
    monkeypatch.setattr(owned.provider, "create_pod", create)
    pod = owned.installer._pod("download", "volume1")
    assert pod["role"] == "download"
    assert [row["cpu"]["id"] for row in owned.provider.created] == ["cpu2"]

def test_a_plan_saved_without_spares_still_stops_when_its_machine_is_taken(owned, monkeypatch):
    from installer.managed.provider import ProviderError
    owned.installer.plan.pop("download_spares", None)

    def create(body):
        raise ProviderError("unavailable", "There are no instances currently available", status=409)
    monkeypatch.setattr(owned.provider, "create_pod", create)
    with pytest.raises(orch.InstallationError, match="no longer available"):
        owned.installer._pod("download", "volume1")

def test_cards_go_by_stock_then_speed_then_price():
    from installer.managed.planning import render_rank
    cards = [{"id": "NVIDIA RTX PRO 4500 Blackwell", "hourly": 0.72, "availability": "LOW"},
             {"id": "NVIDIA GeForce RTX 4090", "hourly": 0.89, "availability": "LOW"},
             {"id": "NVIDIA GeForce RTX 5090", "hourly": 1.19, "availability": "LOW"},
             {"id": "NVIDIA L4", "hourly": 0.39, "availability": "HIGH"}]
    assert [c["id"] for c in sorted(cards, key=render_rank)] == [
        "NVIDIA GeForce RTX 5090", "NVIDIA GeForce RTX 4090", "NVIDIA RTX PRO 4500 Blackwell", "NVIDIA L4"]
    cards[1]["availability"] = "MEDIUM"
    assert sorted(cards, key=render_rank)[0]["id"] == "NVIDIA GeForce RTX 4090"

def _renderer_plan(owned):
    owned.installer.plan["render"] = [
        {"type": "gpu", "id": "NVIDIA GeForce RTX 5090", "count": 1, "hourly": 1.19},
        {"type": "gpu", "id": "NVIDIA RTX PRO 4500 Blackwell", "count": 1, "hourly": 0.72},
        {"type": "gpu", "id": "NVIDIA GeForce RTX 4090", "count": 1, "hourly": 0.89}]

def test_the_renderer_rereads_stock_and_drops_a_card_that_is_gone(owned, monkeypatch):
    
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [
        {"id": "NVIDIA RTX PRO 4500 Blackwell", "availability": "LOW"}, {"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}])
    assert owned.installer._live_render_order() == [2, 1]

def test_a_renderer_that_never_starts_is_released_and_the_next_card_tried(owned, monkeypatch):
    
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [
        {"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}, {"id": "NVIDIA RTX PRO 4500 Blackwell", "availability": "LOW"}])
    tried, stopped = [], []

    def pod(role, volume_id, order=None):
        index = order[0]
        tried.append(owned.installer.plan["render"][index]["id"])
        return {"id": f"pod{index}", "role": role, "instance_id": "i", "candidate": index, "option": owned.installer.plan["render"][index]}

    def wait(pod, limit=900):
        assert limit == orch.RENDERER_BOOT_LIMIT
        if pod["id"] == "pod2":
            raise orch.BootTimeout("The instance did not become ready within its startup limit.")
        return "agent"
    monkeypatch.setattr(owned.installer, "_pod", pod)
    monkeypatch.setattr(owned.installer, "_wait_agent", wait)
    monkeypatch.setattr(owned.installer, "stop", stopped.append)
    renderer, agent = owned.installer._start_renderer("volume1")
    assert tried == ["NVIDIA GeForce RTX 4090", "NVIDIA RTX PRO 4500 Blackwell"]
    assert stopped == ["pod2"] and renderer["id"] == "pod1" and agent == "agent"

def test_nothing_is_rented_when_no_card_is_in_stock(owned, monkeypatch):
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [])
    monkeypatch.setattr(owned.installer, "_pod", lambda *a, **k: pytest.fail("rented with nothing in stock"))
    with pytest.raises(orch.InstallationError, match="No GPU in REGION-A is in stock"):
        owned.installer._start_renderer("volume1")
    assert sum(owned.clock.waits) >= 1000 - orch.STOCK_POLL, "it waits as long as the plan allows before it gives up"

def _stocked(identifier, availability="LOW", price=0.99, memory=48, manufacturer="NVIDIA"):
    return {"id": identifier, "availability": availability, "price": {"secure": price},
            "memory": memory, "manufacturer": manufacturer}

def test_the_renderer_takes_a_card_that_came_into_stock_after_the_plan(owned, monkeypatch):
    _renderer_plan(owned)
    planned = copy.deepcopy(owned.installer.plan["render"])
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [
        _stocked("NVIDIA L40S"),
        _stocked("NVIDIA Too Dear", price=2.5),
        _stocked("NVIDIA Too Small", memory=16),
        _stocked("Other Maker Card", manufacturer="AMD"),
        _stocked("NVIDIA A100 MIG"),
        _stocked("NVIDIA Gone", availability="NONE")])
    assert owned.installer._live_render_order() == [3]
    render = owned.installer.plan["render"]
    assert render[:3] == planned, "the saved rental keys count on these positions"
    assert [one["id"] for one in render[3:]] == ["NVIDIA L40S"]
    saved = orch.read_json(owned.store.directory / "runs" / owned.installer.run_id / "plan.json")
    assert saved["render"] == render

def test_a_plan_keeps_its_own_memory_floor_for_a_new_card(owned, monkeypatch):
    _renderer_plan(owned)
    owned.installer.plan["min_vram"] = 64
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [_stocked("NVIDIA L40S", memory=48)])
    assert owned.installer._live_render_order() == []

def test_the_renderer_waits_and_rents_the_first_card_that_comes_free(owned, monkeypatch):
    _renderer_plan(owned)
    answers = iter([[], [], [{"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}]])
    monkeypatch.setattr(owned.provider, "availability", lambda *_: next(answers))
    told, rented = [], []
    owned.installer.on_stage = lambda stage, message, _data: told.append(message)
    def pod(role, volume_id, order=None):
        rented.append(order)
        return {"id": "pod1", "role": role, "instance_id": "i", "candidate": order[0],
                "option": owned.installer.plan["render"][order[0]]}
    monkeypatch.setattr(owned.installer, "_pod", pod)
    monkeypatch.setattr(owned.installer, "_wait_agent", lambda *_a, **_k: "agent")
    renderer, agent = owned.installer._start_renderer("volume1")
    assert owned.clock.waits == [orch.STOCK_POLL, orch.STOCK_POLL]
    assert rented == [[2]] and renderer["id"] == "pod1" and agent == "agent"
    assert all("No GPU is free in REGION-A" in one for one in told if "free" in one)
    assert owned.store.events(owned.installer.run_id)["items"][-1]["message"].count("at least") <= 1
    said = [row for row in owned.store.events(owned.installer.run_id)["items"] if "No GPU is free" in row["message"]]
    assert len(said) == 1, "one saved line is enough for one wait"

def test_a_card_refused_at_creation_is_asked_for_again_at_the_next_check(owned, monkeypatch):
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [{"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}])
    real = owned.provider.create_pod
    asked = []
    def create(body):
        asked.append(body["gpu"]["id"])
        if len(asked) == 1:
            raise ProviderError("unavailable", "There are no instances currently available", status=409)
        return real(body)
    monkeypatch.setattr(owned.provider, "create_pod", create)
    monkeypatch.setattr(owned.installer, "_wait_agent", lambda *_a, **_k: "agent")
    renderer, _agent = owned.installer._start_renderer("volume1")
    assert asked == ["NVIDIA GeForce RTX 4090", "NVIDIA GeForce RTX 4090"]
    assert owned.clock.waits == [orch.STOCK_POLL]
    assert renderer["option"]["id"] == "NVIDIA GeForce RTX 4090"

def test_stop_ends_the_wait_for_a_card(owned, monkeypatch):
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [])
    owned.installer.wait = lambda _seconds: owned.store.request_cancel(owned.installer.run_id)
    with pytest.raises(orch.InstallationCancelled):
        owned.installer._start_renderer("volume1")

def test_a_disk_already_made_is_not_stopped_by_empty_stock(full_flow, monkeypatch):
    setup, _flow = full_flow
    setup.provider.create_volume(name="castden-kept", size_gb=50, datacenter="REGION-A")
    setup.store.write_settings({"volume_id": "volume1"})
    gone = [{"id": "gpu1", "availability": "NONE"}]
    back = [{"id": "gpu1", "availability": "LOW"}]
    answers = iter([gone, gone, back])
    setup.provider.availability = lambda *_: next(answers, back)
    monkeypatch.setattr(setup.installer, "_choose_region_again", lambda: pytest.fail("a disk never leaves its region"))
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    assert receipt["volume_id"] == "volume1"
    assert orch.STOCK_POLL in setup.clock.waits

def test_a_region_that_ran_out_before_any_disk_exists_is_chosen_again(setup, monkeypatch):
    setup.provider.availability = lambda *_: [{"id": "gpu1", "availability": "NONE"}]
    planned = plan(setup.clock)
    fresh = {**planned, "observed_at": 5.0, "data_center": "REGION-B", "estimated_ceiling": 1.0, "max_total": 99.0,
             "render": [{"type": "gpu", "id": "gpu2", "count": 1, "hourly": 0.5}], "download_spares": []}
    monkeypatch.setattr(setup.installer, "quote", lambda **_limits: copy.deepcopy(fresh))
    regions = []
    def volume():
        regions.append(setup.installer.plan["data_center"])
        raise ReachedStage("stop here")
    monkeypatch.setattr(setup.installer, "_volume", volume)
    with pytest.raises(ReachedStage):
        setup.installer.install(plan=planned, images=IMAGES, stop_after="models")
    assert regions == ["REGION-B"]
    saved = orch.read_json(setup.store.directory / "runs" / setup.installer.run_id / "plan.json")
    assert saved["data_center"] == "REGION-B" and saved["render"][0]["id"] == "gpu2"
    assert saved["max_total"] == planned["max_total"], "the limits the person read do not move"

def test_setup_waits_when_no_region_has_a_card(owned, monkeypatch):
    answers = iter([NoStock("none"), NoStock("none"), {"data_center": "REGION-B"}])
    def quote(**_limits):
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(owned.installer, "quote", quote)
    assert owned.installer._quote_in_stock() == {"data_center": "REGION-B"}
    assert owned.clock.waits == [orch.STOCK_POLL, orch.STOCK_POLL]

def test_setup_stops_waiting_for_a_region_and_says_why(owned, monkeypatch):
    def quote(**_limits):
        raise NoStock("none")
    monkeypatch.setattr(owned.installer, "quote", quote)
    with pytest.raises(NoStock):
        owned.installer._quote_in_stock()
    assert sum(owned.clock.waits) >= orch.STOCK_WAIT

def test_only_empty_stock_is_worth_waiting_for():
    with pytest.raises(NoStock):
        choose_plan({"id": "a", "balance": 20}, [], [], [], model_bytes=1)
    with pytest.raises(PlanError) as refused:
        choose_plan({"id": "a", "balance": 1}, [], [], [], model_bytes=1)
    assert not isinstance(refused.value, NoStock)


def test_a_restart_never_rents_a_second_card_while_the_first_still_runs(owned, monkeypatch):
    _renderer_plan(owned)
    monkeypatch.setattr(owned.installer, "_wait_agent", lambda *_a, **_k: "agent")
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [
        {"id": "NVIDIA GeForce RTX 5090", "availability": "LOW"}, {"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}])
    first, _agent = owned.installer._start_renderer("volume1")
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [{"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}])
    again, _agent = owned.installer._start_renderer("volume1")
    assert again["id"] == first["id"] and len(owned.provider.created) == 1


def test_words_about_something_other_than_stock_stop_the_wait_and_reach_the_screen(owned, monkeypatch):
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [{"id": "NVIDIA GeForce RTX 4090", "availability": "HIGH"}])

    def create(_body):
        raise ProviderError("provider_refused", "RunPod could not complete the request (HTTP 400). RunPod said: This image is not allowed.",
                            status=400, said="This image is not allowed.")

    monkeypatch.setattr(owned.provider, "create_pod", create)
    with pytest.raises(orch.InstallationError, match="This image is not allowed"):
        owned.installer._start_renderer("volume1")
    assert owned.clock.waits == []


def test_words_about_stock_keep_waiting(owned, monkeypatch):
    _renderer_plan(owned)
    monkeypatch.setattr(owned.provider, "availability", lambda *_: [{"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}])
    real, asked = owned.provider.create_pod, []
    said = "There are no longer any instances available with the requested specifications."

    def create(body):
        asked.append(body["gpu"]["id"])
        if len(asked) == 1:
            raise ProviderError("provider_refused", "RunPod said: " + said, status=500, said=said)
        return real(body)

    monkeypatch.setattr(owned.provider, "create_pod", create)
    monkeypatch.setattr(owned.installer, "_wait_agent", lambda *_a, **_k: "agent")
    renderer, _agent = owned.installer._start_renderer("volume1")
    assert owned.clock.waits == [orch.STOCK_POLL] and renderer["option"]["id"] == "NVIDIA GeForce RTX 4090"


def _download_stock(provider, monkeypatch, cpu):
    monkeypatch.setattr(provider, "datacenters", lambda: [
        {"id": "REGION-A", "cpuAvailability": [{"id": cpu, "availability": "LOW"}], "gpuAvailability": []}], raising=False)
    monkeypatch.setattr(provider, "gpus", lambda: [], raising=False)
    monkeypatch.setattr(provider, "cpus", lambda: [
        {"id": cpu, "price": {"securePerVcpu": 0.02}, "vcpu": {"min": 2}}], raising=False)


def test_a_preparation_machine_gone_from_a_saved_plan_is_read_again_from_stock(owned, monkeypatch):
    _download_stock(owned.provider, monkeypatch, "cpu9")
    real, asked = owned.provider.create_pod, []

    def create(body):
        asked.append(body["cpu"]["id"])
        if body["cpu"]["id"] == "cpu1":
            raise ProviderError("unavailable", "There are no instances currently available", status=409)
        return real(body)

    monkeypatch.setattr(owned.provider, "create_pod", create)
    pod = owned.installer._start_download("volume1")
    assert pod["role"] == "download" and asked == ["cpu1", "cpu9"]
    assert owned.clock.waits == [orch.STOCK_POLL]
    assert orch.read_json(owned.installer._plan_file())["download"]["id"] == "cpu9"


def test_stop_ends_the_wait_for_a_preparation_machine(owned, monkeypatch):
    _download_stock(owned.provider, monkeypatch, "cpu1")

    def create(_body):
        raise ProviderError("unavailable", "There are no instances currently available", status=409)

    monkeypatch.setattr(owned.provider, "create_pod", create)
    owned.installer.wait = lambda _seconds: owned.store.request_cancel(owned.installer.run_id)
    with pytest.raises(orch.InstallationCancelled):
        owned.installer._start_download("volume1")


def test_a_disk_deleted_at_runpod_starts_a_new_installation(full_flow):
    setup, _flow = full_flow
    setup.provider.create_volume(name="castden-kept", size_gb=50, datacenter="REGION-A")
    setup.store.write_settings({"volume_id": "volume1"})
    first = setup.installer.install(plan=plan(setup.clock), images=IMAGES, stop_after="models")
    setup.provider.volume_rows.clear()
    second = setup.installer.install(plan=plan(setup.clock), images=IMAGES, stop_after="models")
    assert second["run_id"] != first["run_id"]
    assert setup.store.run(first["run_id"])["status"] == "cancelled"
    assert setup.store.read_settings()["volume_id"] == ""


def test_a_disk_runpod_cannot_answer_for_keeps_the_installation(full_flow, monkeypatch):
    setup, _flow = full_flow
    setup.provider.create_volume(name="castden-kept", size_gb=50, datacenter="REGION-A")
    setup.store.write_settings({"volume_id": "volume1"})
    setup.installer.install(plan=plan(setup.clock), images=IMAGES, stop_after="models")

    def unanswered(_identifier):
        raise ProviderError("provider_refused", "RunPod could not complete the request (HTTP 503).", status=503, retryable=True)

    monkeypatch.setattr(setup.provider, "volume", unanswered)
    with pytest.raises(ProviderError):
        setup.installer.install(images=IMAGES, stop_after="models")
    assert setup.store.read_settings()["volume_id"] == "volume1"


def test_stop_while_waiting_for_any_region_leaves_the_next_attempt_free(setup, monkeypatch):
    def no_stock(**_limits):
        raise orch.NoStock("No region has a GPU in stock within these limits right now.")

    monkeypatch.setattr(setup.installer, "quote", no_stock)
    setup.installer.wait = lambda _seconds: setup.store.request_cancel(setup.installer.run_id)
    with pytest.raises(orch.InstallationCancelled):
        setup.installer.install(images=IMAGES)
    run = setup.store.latest_run()
    assert run["stage"] == "stopped"
    assert not setup.store.cancellation_requested(run["id"])


def test_a_request_runpod_never_listed_stops_blocking_after_a_while(owned, monkeypatch):
    owned.provider.create_error = ProviderError("connection_lost", "No complete response.", ambiguous=True)
    owned.provider.hidden = True
    with pytest.raises(orch.InstallationError, match="unknown outcome"):
        owned.installer._pod("download", "volume1")
    owned.provider.pod_rows.clear()
    with pytest.raises(orch.InstallationError, match="could not be confirmed"):
        owned.installer.cleanup()
    now = orch.time.time()
    monkeypatch.setattr(orch.time, "time", lambda: now + orch.UNLISTED_AFTER + 1)
    owned.installer.cleanup()
    assert [row["status"] for row in owned.store.intents(owned.installer.run_id) if row["kind"] == "pod"] == ["refused"]


def test_each_wait_says_what_it_looks_for_and_when_it_checks_next(owned, monkeypatch):
    _renderer_plan(owned)
    owned.installer.plan["min_vram"] = 24
    answers = iter([[], [], [{"id": "NVIDIA GeForce RTX 4090", "availability": "LOW"}]])
    monkeypatch.setattr(owned.provider, "availability", lambda *_: next(answers))
    monkeypatch.setattr(owned.installer, "_wait_agent", lambda *_a, **_k: "agent")
    seen = []
    owned.installer.on_stage = lambda stage, message, data: seen.append((stage, message, data))
    owned.installer._start_renderer("volume1")
    waits = [row for row in seen if "waiting" in row[2]]
    assert [row[2]["waiting"]["checks"] for row in waits] == [1, 2]
    assert waits[0][2]["waiting"]["every"] == orch.STOCK_POLL and waits[0][2]["waiting"]["limit"] == orch.STOCK_WAIT
    assert "at least 24 GB" in waits[0][1] and "$2.00 an hour" in waits[0][1]


def test_a_disk_is_not_asked_for_under_the_five_dollar_minimum(owned):
    owned.provider.credit = 4.2
    asked = []
    owned.provider.create_volume = lambda **kwargs: asked.append(kwargs)
    with pytest.raises(orch.InstallationError, match=r"at least \$5 .* has \$4\.20\. Nothing was created"):
        owned.installer._volume()
    assert asked == []
    assert owned.store.intents(owned.installer.run_id) == [], "no request is saved, so nothing can be stuck"

def test_a_plan_for_a_new_disk_says_the_five_dollar_minimum():
    with pytest.raises(PlanError, match=r"at least \$5 in the account before it makes a disk"):
        choose_plan({"id": "a", "balance": 4.5}, *catalog(), model_bytes=21_000_000_000)
    kept = choose_plan({"id": "a", "balance": 4.5}, *catalog(), model_bytes=21_000_000_000,
                       volume={"id": "kept", "dataCenter": "REGION-A", "size": 100})
    assert kept["volume_id"] == "kept", "a disk that already exists needs no minimum"

def test_a_refused_disk_is_asked_again_once_the_account_can_pay(owned):
    real = owned.provider.create_volume
    said = "You must have at least $5 in your account to create a network volume"
    def refuse(**_kwargs):
        raise ProviderError("invalid_request", said, status=400, said=said)
    owned.provider.create_volume = refuse
    with pytest.raises(ProviderError):
        owned.installer._volume()
    [intent] = owned.store.intents(owned.installer.run_id)
    assert intent["status"] == "refused" and not intent["resource_id"]
    owned.provider.create_volume = real
    owned.installer._last_budget_check = -1e9
    assert owned.installer._volume() == "volume1"
    [intent] = owned.store.intents(owned.installer.run_id)
    assert intent["status"] == "succeeded" and intent["resource_id"] == "volume1"

def test_a_refused_request_that_appeared_after_all_is_adopted_not_doubled(owned):
    intent = owned.store.reserve_intent(owned.installer.run_id, "volume",
                                        {"data_center": "REGION-A", "size_gb": 50}, key=owned.installer.run_id + ":volume")
    owned.store.claim_intent(intent["id"], owned.installer.fence)
    owned.store.finish_intent(intent["id"], "refused", fence=owned.installer.fence)
    owned.provider.volume_rows["volume9"] = {"id": "volume9", "name": intent["resource_name"],
                                             "size": 50, "dataCenter": "REGION-A"}
    owned.provider.create_volume = lambda **_kwargs: pytest.fail("a second disk was asked for")
    assert owned.installer._volume() == "volume9"

def test_a_resumed_setup_after_a_refused_disk_reaches_a_new_request(setup, monkeypatch):
    said = "You must have at least $5 in your account to create a network volume"
    real = setup.provider.create_volume
    def refuse(**_kwargs):
        raise ProviderError("invalid_request", said, status=400, said=said)
    setup.provider.create_volume = refuse
    monkeypatch.setattr(setup.installer, "_start_renderer", lambda _volume: (_ for _ in ()).throw(ReachedStage("renderer")))
    with pytest.raises(ProviderError):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    run = setup.store.latest_run()
    assert run["status"] == "needs_attention"
    setup.provider.create_volume = real
    setup.installer._last_budget_check = -1e9
    with pytest.raises(ReachedStage):
        setup.installer.install()
    assert setup.store.latest_run()["id"] == run["id"]
    assert [i["status"] for i in setup.store.intents(run["id"]) if i["kind"] == "volume"] == ["succeeded"]

def test_starting_the_machine_keeps_the_studios_engine_configuration(tmp_path, monkeypatch):
    import engine
    monkeypatch.setattr(engine, "_runtime", None)
    installer = orch.Installer(ManagedStore.initialize(tmp_path / "data"), object(), emit=lambda *_: None)
    installer._use_engine()
    assert engine.runtime().data_dir == tmp_path / "data"
    studio = engine.configure(data_dir=tmp_path / "data" / "studio", packages_dir=orch.ROOT / "packages",
                              writer_model="writer", comfy_url="https://renderer")
    installer._use_engine()
    assert engine.runtime() is studio
    source = (orch.ROOT / "installer/managed/orchestrator.py").read_text()
    assert source.count("engine.configure(") == 1

def test_the_studio_sees_the_renderer_only_after_qualification_and_a_busy_ack_keeps_the_machine(full_flow, monkeypatch):
    setup, flow = full_flow
    proof_module = sys.modules["installer.managed.proof"]
    qualified = proof_module.qualify
    seen_while_proving = []

    def qualify(*args, **kwargs):
        seen_while_proving.append(setup.store.read_settings().get("comfy_url") or "")
        return qualified(*args, **kwargs)

    def busy(*_args):
        raise AgentError("The managed service is not ready for this request (HTTP 409). It said: Wait for renderer work "
                         "to finish before acknowledging artifacts.", status=409)

    monkeypatch.setattr(proof_module, "qualify", qualify)
    monkeypatch.setattr(setup.installer, "_ack_proofs", busy)
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    assert seen_while_proving == [""]
    assert setup.store.read_settings()["comfy_url"] == "https://rendererpod-8188.proxy.runpod.net"
    assert setup.store.run(setup.installer.run_id)["status"] == "succeeded"
    assert receipt["compute"] == "running" and flow.cleanups == [] and flow.stops == []
    deferred = [event for event in setup.store.events(setup.installer.run_id, limit=200)["items"] if event["kind"] == "ack_deferred"]
    assert deferred and "Wait for renderer work" in deferred[0]["data"]["error"]

def test_a_busy_renderer_delays_the_acknowledgement_instead_of_failing_it(owned, tmp_path):
    proof, _path = local_proof(tmp_path)
    answers = [409, 409, 200]
    posts = []

    def request(method, endpoint, body=None):
        if method == "GET":
            return {"items": [{"path": "output/castden-qualified/proof-one_00001_.png", "sha256": proof["sha256"]}]}
        posts.append(endpoint)
        if answers.pop(0) == 409:
            raise AgentError("busy", status=409)
        return {}

    owned.installer._ack_proofs(SimpleNamespace(request=request), [proof])
    assert answers == [] and len(posts) == 3 and owned.clock.waits[-2:] == [orch.ACK_PAUSE_SECONDS] * 2

def test_an_agent_refusal_carries_the_agents_own_reason():
    def respond(_request):
        return httpx.Response(409, json={"error": "Wait for renderer work to finish before acknowledging artifacts."})

    remote = Agent("fixturepod", KEY, transport=httpx.MockTransport(respond))
    with pytest.raises(AgentError) as raised:
        remote.request("POST", "/v1/artifacts/ack", {"items": []})
    assert raised.value.status == 409
    assert str(raised.value).endswith("It said: Wait for renderer work to finish before acknowledging artifacts.")
