""""""
from __future__ import annotations

import hashlib
import http.client
import importlib.util
import json
import os
import socket
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

if os.name == "nt":
    pytest.skip("the image agent runs on the Linux pod only", allow_module_level=True)

IMAGE = Path(__file__).resolve().parents[2] / "infra" / "runpod" / "image"
SPEC = importlib.util.spec_from_file_location("castden_image_test_agent", IMAGE / "podagent.py")
agent = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = agent
SPEC.loader.exec_module(agent)

class InstallError(Exception):
    pass

class InstallCancelled(InstallError):
    pass

class Installer:
    InstallError, InstallCancelled = InstallError, InstallCancelled

    @staticmethod
    def validate_manifest(value):
        if not isinstance(value, dict) or not value.get("id"):
            raise ValueError("Invalid fixture manifest.")
        return json.loads(json.dumps(value))

    @staticmethod
    def manifest_digest(value):
        value = Installer.validate_manifest(value)
        return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()

    @staticmethod
    def declared_origin_hosts(value):
        return set(value.get("hosts", []))

    accepted_seen: list = []

    @staticmethod
    def run_manifest(manifest, progress, cancelled, *, models_dir, accepted_origins=(), **_kwargs):
        Installer.accepted_seen.append(tuple(accepted_origins))
        progress({"phase": "verify", "completed_bytes": 12, "total_bytes": 12})
        if cancelled():
            raise InstallCancelled()
        return {"id": manifest["id"], "verified": True}

class Provider:
    def __init__(self):
        self.observed, self.calls = "running", 0

    def state(self):
        return self.observed

    def release(self):
        self.calls += 1
        return "terminate_requested"

@pytest.fixture(autouse=True)
def container_local_scratch(tmp_path, monkeypatch):
    """"""
    monkeypatch.setenv("CASTDEN_SCRATCH", str(tmp_path / "scratch"))

@pytest.fixture
def config(tmp_path):
    return agent.Config(tmp_path / "workspace", "instance-one", "download", "a" * 40, "", "", 2000, lease_seconds=100)

@pytest.fixture
def clock():
    tick = [1000.0]
    return tick, lambda: tick[0]

@pytest.fixture
def runtime(config, clock):
    value = agent.Runtime(config, Installer, provider=Provider(), clock=clock[1])
    yield value
    value.stop()

def test_deadlines_survive_restart_and_cannot_be_extended(config, clock):
    tick, now = clock
    lease = agent.Lease(config, clock=now)
    tick[0] = 1050
    renewed = lease.renew(999999)
    assert renewed["idle_deadline_at"] == 2000
    reopened = agent.Lease(replace(config, deadline_at=9999), clock=now)
    assert reopened.snapshot()["deadline_at"] == 2000
    tick[0] = 2001
    assert reopened.expired()
    with pytest.raises(ValueError):
        reopened.renew()

def test_idle_deadline_is_not_reset_on_restart(config, clock):
    agent.Lease(config, clock=clock[1])
    clock[0][0] = 1099
    reopened = agent.Lease(config, clock=clock[1])
    assert reopened.snapshot()["idle_deadline_at"] == 1100

def test_corrupt_lease_does_not_create_a_fresh_budget(config, clock):
    path = config.state_dir / "lease.json"
    agent.atomic_json(path, {"instance_id": "wrong"})
    with pytest.raises(ValueError):
        agent.Lease(config, clock=clock[1])

def test_owner_lock_excludes_another_agent(config):
    first = agent.OwnerLock(config.state_dir / "owner.lock")
    try:
        with pytest.raises(RuntimeError):
            agent.OwnerLock(config.state_dir / "owner.lock")
    finally:
        first.close()

def test_queue_acceptance_is_durable_and_idempotent(runtime):
    body = {"id": "task-one", "kind": "install", "manifest": {"id": "rpg-v1"}}
    first = runtime.submit(body)
    assert runtime.submit(body) == first
    assert agent.read_json(runtime.tasks.root / "task-one.json")["status"] == "queued"
    with pytest.raises(agent.Conflict):
        runtime.submit({**body, "manifest": {"id": "another"}})
    with pytest.raises(agent.Conflict):
        runtime.submit({**body, "id": "task-two"})
    assert runtime.tasks.run_next(runtime.config.mount / "ComfyUI" / "models")
    result = runtime.tasks.get("task-one")
    assert result["status"] == "succeeded" and result["receipt"]["verified"] is True
    assert "manifest" not in result

def test_a_task_carries_only_hosts_its_manifest_declares(runtime):
    body = {"id": "task-one", "kind": "install", "manifest": {"id": "pack", "hosts": ["cdn.example.org"]}}
    with pytest.raises(ValueError, match="declares"):
        runtime.submit({**body, "accepted_origins": ["elsewhere.example.net"]})
    with pytest.raises(ValueError, match="accepted_origins"):
        runtime.submit({**body, "extra": True})
    first = runtime.submit({**body, "accepted_origins": ["cdn.example.org"]})
    with pytest.raises(agent.Conflict):
        runtime.submit(body)
    assert runtime.submit({**body, "accepted_origins": ["cdn.example.org"]}) == first
    Installer.accepted_seen.clear()
    assert runtime.tasks.run_next(runtime.config.mount / "ComfyUI" / "models")
    assert Installer.accepted_seen == [("cdn.example.org",)]

def test_a_task_without_hosts_keeps_the_original_body(runtime):
    Installer.accepted_seen.clear()
    runtime.submit({"id": "task-one", "kind": "install", "manifest": {"id": "rpg-v1"}})
    assert runtime.tasks.run_next(runtime.config.mount / "ComfyUI" / "models")
    assert Installer.accepted_seen == [()]

def test_no_arbitrary_shell_kind_or_path(runtime):
    for task_id, kind in (("../escape", "install"), ("one", "shell"), ("one", "restart")):
        with pytest.raises(ValueError):
            runtime.submit({"id": task_id, "kind": kind, "manifest": {"id": "m"}})

def test_failed_persistence_never_accepts_a_task(runtime, monkeypatch):
    def fail(*_args):
        raise OSError("Synthetic disk full.")
    monkeypatch.setattr(agent, "atomic_json", fail)
    with pytest.raises(OSError):
        runtime.submit({"id": "one", "kind": "install", "manifest": {"id": "m"}})
    assert runtime.tasks.rows == {}

def test_running_task_recovers_by_same_identity(runtime):
    runtime.tasks.submit("one", "install", {"id": "m"})
    row = runtime.tasks.rows["one"]
    row["status"] = "running"
    runtime.tasks._save(row)
    recovered = agent.TaskStore(runtime.tasks.root, Installer, clock=runtime.clock)
    assert recovered.get("one")["status"] == "queued"
    assert recovered.get("one")["progress"]["phase"] == "resuming"
    recovered.run_next(runtime.config.mount / "ComfyUI" / "models")
    assert recovered.get("one")["status"] == "succeeded"

def test_cancel_request_waits_for_remote_worker_ack(runtime):
    entered, finish = threading.Event(), threading.Event()

    def install(_manifest, progress, cancelled, **_kwargs):
        entered.set()
        assert finish.wait(3)
        assert cancelled()
        raise InstallCancelled()

    runtime.tasks.installer = SimpleNamespace(validate_manifest=Installer.validate_manifest,
        manifest_digest=Installer.manifest_digest, run_manifest=install,
        InstallError=InstallError, InstallCancelled=InstallCancelled)
    runtime.tasks.submit("one", "install", {"id": "m"})
    worker = threading.Thread(target=runtime.tasks.run_next, args=(runtime.config.mount / "models",))
    worker.start()
    assert entered.wait(3)
    assert runtime.tasks.cancel("one")["status"] == "cancellation_requested"
    with pytest.raises(agent.Conflict):
        runtime.tasks.submit("two", "install", {"id": "m"})
    finish.set()
    worker.join(3)
    assert not worker.is_alive()
    assert runtime.tasks.get("one")["status"] == "cancelled"

def test_cancelled_task_is_not_restarted(runtime):
    runtime.tasks.submit("one", "install", {"id": "m"})
    runtime.tasks.rows["one"]["status"] = "cancellation_requested"
    runtime.tasks._save(runtime.tasks.rows["one"])
    recovered = agent.TaskStore(runtime.tasks.root, Installer)
    assert recovered.get("one")["status"] == "cancelled"
    assert not recovered.run_next(runtime.config.mount / "models")

def test_restart_interruption_remains_resumable(runtime):
    runtime.tasks.submit("one", "install", {"id": "m"})
    runtime.tasks.run_next(runtime.config.mount / "models", stopping=lambda: True)
    assert runtime.tasks.get("one")["status"] == "unknown"
    assert agent.TaskStore(runtime.tasks.root, Installer).get("one")["status"] == "queued"

def test_idle_install_is_cancelled_and_does_not_renew_forever(runtime, clock):
    runtime.config = replace(runtime.config, task_idle_seconds=30)
    runtime.tasks.submit("one", "install", {"id": "m"})
    runtime.tasks.rows["one"]["status"] = "running"
    clock[0][0] += 31
    runtime.guard_tick()
    assert runtime.tasks.get("one")["status"] == "cancellation_requested"
    assert runtime.lease.snapshot()["idle_deadline_at"] == 1100

def test_repeated_progress_does_not_move_inactivity_clock(runtime, clock):
    runtime.tasks.submit("one", "install", {"id": "m"})
    runtime.tasks.update_progress("one", {"phase": "download", "completed_bytes": 1})
    clock[0][0] += 25
    runtime.tasks.update_progress("one", {"phase": "download", "completed_bytes": 1})
    assert runtime.tasks.get("one")["last_progress_at"] == 1000

def test_release_request_is_not_reported_as_compute_released(runtime, clock):
    clock[0][0] = 2100
    runtime.guard_tick()
    assert runtime.provider.calls == 1
    assert runtime.status()["lease"]["compute_released"] is None
    assert runtime.status()["lease"]["release"] == "terminate_requested"
    runtime.provider.observed = "absent"
    runtime.guard_tick()
    assert runtime.status()["lease"]["compute_released"] is True

def test_provider_desired_stop_is_not_actual_stop(config):
    c = replace(config, pod_id="pod-one", pod_key="test-key")
    provider = agent.Provider(c, request=lambda *_args: (200, {"id": "pod-one", "desiredStatus": "EXITED"}))
    assert provider.state() == "unknown"
    provider.request = lambda *_args: (200, {"id": "pod-one", "status": "STOPPED"})
    assert provider.state() == "stopped"

def test_busy_probe_uses_comfy_credential_not_agent(runtime, monkeypatch):
    runtime.config = replace(runtime.config, role="renderer", comfy_token="comfy-secret")
    seen = []
    monkeypatch.setattr(agent, "request_json", lambda url, token: (seen.append(token) or 200, {"exec_info": {"queue_remaining": 1}}))
    assert runtime.busy()
    assert seen == ["comfy-secret"]

def test_renderer_boot_writes_precomputed_bearer_without_printing(config, tmp_path, capsys):
    token = "$2b$12$" + "A" * 53
    comfy = tmp_path / "comfy"
    comfy.mkdir()
    config = replace(config, role="renderer", comfy_dir=comfy, comfy_token=token)
    artifacts = agent.Artifacts(config.state_dir / "artifacts")
    argv = agent.prepare_renderer(config, artifacts)
    password = config.state_dir / "login" / "PASSWORD"
    assert password.read_text().strip() == token
    assert password.stat().st_mode & 0o777 == 0o600
    assert (comfy / "login").resolve() == password.parent.resolve()
    assert str(artifacts.root / "output") in argv
    assert str(artifacts.root / "temp") in argv and str(artifacts.root / "input") in argv
    assert "websocket_image_save.py" in argv and "ComfyUI-KJNodes" in argv
    assert token not in capsys.readouterr().out

def test_renderer_refuses_same_agent_and_renderer_bearer(config, tmp_path):
    token = "$2b$12$" + "A" * 53
    config = replace(config, role="renderer", comfy_token=token, agent_token=token)
    with pytest.raises(ValueError, match="different"):
        agent.prepare_renderer(config, agent.Artifacts(config.state_dir / "artifacts"))

def test_volume_mount_must_be_network_storage(config, monkeypatch):
    config = replace(config, require_volume=True, volume_bytes=100_000_000_000)
    monkeypatch.setattr(agent.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(stdout="Filesystem Type Blocks\nroot overlay 123\n"))
    with pytest.raises(ValueError, match="not mounted"):
        agent.verify_volume(config)
    monkeypatch.setattr(agent.subprocess, "run", lambda *_args, **_kwargs: SimpleNamespace(stdout="Filesystem Type Blocks\nvolume fuse.mfs 123\n"))
    agent.verify_volume(config)

def test_renderer_failure_keeps_guard_active(runtime, monkeypatch):
    runtime.config = replace(runtime.config, role="renderer")
    observed = threading.Event()
    monkeypatch.setattr(runtime, "guard_tick", observed.set)
    monkeypatch.setattr(agent, "renderer_credentials", lambda _config: (_ for _ in ()).throw(ValueError("invalid")))
    runtime.start()
    assert observed.wait(2)
    assert runtime.status()["ready"] is False
    assert runtime.supervisor is None

def test_download_role_never_starts_comfy(runtime, monkeypatch):
    monkeypatch.setattr(agent, "Supervisor", lambda *_args: pytest.fail("Download mode started a renderer."))
    runtime.start()
    assert runtime.status()["role"] == "download"
    assert runtime.status()["renderer"] is None

def test_boot_phases_seed_present_before_start_never_fabricates_the_rest(runtime):
    phases = runtime.boot_phases()
    assert phases["container_start"] == 0.0
    assert isinstance(phases["container_start_epoch"], float) and phases["container_start_epoch"] > 0
    assert "agent_import" in phases and "config_valid" in phases
    for name in ("volume_mounted", "http_listening", "comfy_spawned", "comfy_ready"):
        assert name not in phases

def test_boot_phases_renderer_reaches_comfy_marks_in_order(runtime, tmp_path, monkeypatch):
    token = "$2b$12$" + "A" * 53
    comfy = tmp_path / "comfy"
    comfy.mkdir()
    runtime.config = replace(runtime.config, role="renderer", comfy_dir=comfy, comfy_token=token)
    spawned = threading.Event()

    class FakeSupervisor:
        def __init__(self, _config, _argv, *, on_spawn=None):
            if on_spawn:
                on_spawn()
            spawned.set()

        def start(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(agent, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(agent, "request_json", lambda url, token: (200, {"devices": [{"type": "cuda"}]}))
    runtime.start()
    try:
        assert spawned.wait(2), "comfy_spawned callback never fired"
        deadline = time.monotonic() + 2
        while "comfy_ready" not in runtime.boot_phases() and time.monotonic() < deadline:
            time.sleep(0.01)
        phases = runtime.boot_phases()
    finally:
        runtime.stop()
    for name in ("container_start", "agent_import", "config_valid", "volume_mounted", "comfy_spawned", "comfy_ready"):
        assert name in phases, f"{name} missing from {phases}"
    assert phases["comfy_spawned"] <= phases["comfy_ready"]

def test_comfy_ready_requires_an_actual_cuda_device(runtime, monkeypatch):
    runtime.config = replace(runtime.config, role="renderer", comfy_token="comfy-secret")

    def not_ready_then_stop(_url, _token):

        runtime.stopping.set()
        return 200, {"devices": [{"type": "cpu"}]}

    monkeypatch.setattr(agent, "request_json", not_ready_then_stop)
    runtime._watch_comfy_ready()
    assert "comfy_ready" not in runtime.boot_phases()

def test_supervisor_on_spawn_fires_once_not_on_every_restart(config, tmp_path):
    config = replace(config, role="renderer", comfy_dir=tmp_path)
    calls = []
    supervisor = agent.Supervisor(config, [sys.executable, "-c", "pass"], on_spawn=lambda: calls.append(time.monotonic()))
    supervisor.start()
    try:
        deadline = time.monotonic() + 2
        while not calls and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        supervisor.stop()

    assert len(calls) == 1

def test_artifacts_survive_age_restart_and_require_matching_hash(runtime):
    path = runtime.artifacts.root / "output" / "result.txt"
    path.write_bytes(b"durable synthetic output")
    os.utime(path, (1, 1))
    artifacts = agent.Artifacts(runtime.artifacts.root)
    item = artifacts.listing()["items"][0]
    assert path.exists()
    with pytest.raises(agent.Conflict):
        artifacts.acknowledge([{**item, "sha256": "0" * 64}])
    assert path.exists()
    assert artifacts.acknowledge([item])["acknowledged"] == ["output/result.txt"]
    assert not path.exists()
    assert artifacts.acknowledge([item])["acknowledged"] == ["output/result.txt"]

def test_artifact_traversal_and_symlinks_are_refused(runtime, tmp_path):
    outside = tmp_path / "keep.txt"
    outside.write_text("keep")
    (runtime.artifacts.root / "output" / "link").symlink_to(outside)
    for path in ("../keep.txt", "/absolute/file", "output/link"):
        with pytest.raises(ValueError):
            runtime.artifacts.acknowledge([{"path": path, "sha256": "0" * 64}])
    assert outside.read_text() == "keep"

def test_state_symlink_is_not_followed(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    linked = tmp_path / "linked"
    linked.symlink_to(outside)
    with pytest.raises(ValueError):
        agent.atomic_json(linked / "data.json", {"test": True})
    assert list(outside.iterdir()) == []

def test_safe_progress_and_error_never_echo_secret(runtime, monkeypatch):
    monkeypatch.setenv("CIVITAI_TOKEN", "civitai-secret")
    runtime.tasks.submit("one", "install", {"id": "m"})
    runtime.tasks.update_progress("one", {"token": "civitai-secret", "detail": "failed https://example.test/?token=civitai-secret"})
    data = json.dumps(runtime.tasks.get("one"))
    assert "civitai-secret" not in data and "https://" not in data

@pytest.fixture
def http_server(runtime):
    server = agent.HTTPServer(("127.0.0.1", 0), runtime)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    yield server, runtime
    server.shutdown()
    server.server_close()
    worker.join(2)

def call(server, runtime, path="/v1/status", method="GET", body=None, *, auth=True, headers=None):
    payload = json.dumps(body).encode() if body is not None else None
    values = {"Content-Type": "application/json"}
    if auth:
        values["Authorization"] = f"Bearer {runtime.config.agent_token}"
    values.update(headers or {})
    client = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        client.request(method, path, payload, values)
        response = client.getresponse()
        return response.status, json.loads(response.read())
    finally:
        client.close()

def test_http_auth_and_origin_boundary(http_server):
    server, runtime = http_server
    assert call(server, runtime, auth=False)[0] == 401
    assert call(server, runtime, headers={"Origin": "https://foreign.test"})[0] == 403
    code, value = call(server, runtime)
    assert code == 200 and value["product"] == "castden-agent"
    assert runtime.config.agent_token not in json.dumps(value)

def test_http_tasks_resume_cancel_and_reject_payload(http_server):
    server, runtime = http_server
    body = {"id": "one", "kind": "install", "manifest": {"id": "m"}}
    assert call(server, runtime, "/v1/tasks", "POST", body)[0] == 202
    assert call(server, runtime, "/v1/tasks", "POST", body)[1]["id"] == "one"
    assert call(server, runtime, "/v1/tasks/one")[1]["status"] == "queued"
    assert call(server, runtime, "/v1/tasks/one/cancel", "POST", {})[1]["status"] == "cancelled"
    assert call(server, runtime, "/v1/tasks", "POST", {**body, "command": "forbidden"})[0] == 400
    assert call(server, runtime, "/v1/tasks/missing")[0] == 404

def test_http_oversized_request_refused_before_read(http_server):
    server, runtime = http_server
    code, _ = call(server, runtime, "/v1/tasks", "POST", {}, headers={"Content-Length": str(agent.MAX_BODY + 1)})
    assert code == 413

def test_credential_endpoint_is_separate_from_status(http_server):
    server, runtime = http_server
    runtime.config = replace(runtime.config, role="renderer", comfy_token="comfy-bearer")
    code, result = call(server, runtime, "/v1/renderer/credentials", "POST", {})
    assert code == 200 and result["comfy_api_token"] == "comfy-bearer"
    assert "comfy-bearer" not in json.dumps(call(server, runtime)[1])

def test_unauthenticated_status_never_leaks_boot_phases(http_server):
    server, runtime = http_server
    code, value = call(server, runtime, auth=False)
    assert code == 401
    assert "boot_phases" not in value
    assert "container_start" not in json.dumps(value)

def test_boot_phases_shape_on_a_freshly_bound_download_role_agent(http_server):
    server, runtime = http_server
    code, value = call(server, runtime)
    assert code == 200
    phases = value["boot_phases"]
    assert phases["container_start"] == 0.0

    assert phases["agent_import"] <= phases["config_valid"] <= phases["http_listening"]
    assert "comfy_spawned" not in phases and "comfy_ready" not in phases
    assert all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in phases.values())
    assert runtime.config.agent_token not in json.dumps(value)

def test_redirect_cannot_forward_authorization(http_server):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    server, runtime = http_server
    seen = []

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{server.server_port}/v1/status")
            self.end_headers()

        def log_message(self, *_args):
            pass

    redirect = HTTPServer(("127.0.0.1", 0), Redirect)
    thread = threading.Thread(target=redirect.serve_forever, daemon=True)
    thread.start()
    try:
        code, result = agent.request_json(f"http://127.0.0.1:{redirect.server_port}/", "test-redirect-secret")
        assert code == 302 and result == {}
        assert seen == ["Bearer test-redirect-secret"]
    finally:
        redirect.shutdown()
        redirect.server_close()
        thread.join(2)

def test_build_context_targets_keep_seed_out_of_renderer():
    text = (IMAGE / "Dockerfile").read_text()
    assert "FROM agent-base AS download" in text
    assert "FROM agent-base AS renderer" in text
    assert "COPY seeds/ /opt/castden/seeds/" in text
    assert "--from=download" not in text
    ignore = (IMAGE / ".dockerignore").read_text()
    assert ignore.startswith("*\n") and "!model_install.py" in ignore

def test_environment_requires_stable_deadline_and_identity(monkeypatch):
    monkeypatch.setenv("RUNPOD_POD_ID", "pod-test")
    monkeypatch.setenv("RUNPOD_POD_KEY", "synthetic-provider-key")
    monkeypatch.setenv("CASTDEN_AGENT_TOKEN", "x" * 40)
    monkeypatch.setenv("CASTDEN_INSTANCE_ID", "safe-instance")
    monkeypatch.setenv("CASTDEN_ROLE", "download")
    monkeypatch.delenv("CASTDEN_DEADLINE_AT", raising=False)
    with pytest.raises(ValueError):
        agent.Config.environment()
    monkeypatch.setenv("CASTDEN_DEADLINE_AT", "2000000000")
    assert agent.Config.environment().instance_id == "safe-instance"
    monkeypatch.setenv("CASTDEN_INSTANCE_ID", "../../outside")
    with pytest.raises(ValueError):
        agent.Config.environment()

def test_real_installer_verifies_existing_model_without_network(runtime, tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("castden_image_test_installer", IMAGE / "model_install.py")
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    data = b"synthetic verified model file"
    root = tmp_path / "models"
    (root / "loras").mkdir(parents=True)
    (root / "loras" / "sample.safetensors").write_bytes(data)
    manifest = {"schema": 1, "module": "rpg", "version": "test", "files": [{
        "group": "rpg", "path": "loras/sample.safetensors", "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(), "auth": "none",
        "url": "https://github.com/example/models/releases/download/v1/sample.safetensors"}]}
    monkeypatch.setattr(socket, "create_connection", lambda *_args, **_kwargs: pytest.fail("Verified model opened a network connection."))
    store = agent.TaskStore(tmp_path / "tasks", installer)
    store.submit("verified", "install", manifest)
    store.run_next(root, quota_bytes=10 * 1024**3, volume_root=tmp_path)
    result = store.get("verified")
    assert result["status"] == "succeeded", result
    assert result["receipt"]["manifest_sha256"] == installer.manifest_digest(manifest)

def test_task_store_get_wait_blocks_until_progress_changes(runtime):
    runtime.tasks.submit("one", "install", {"id": "m"})

    def bump():

        time.sleep(0.1)
        runtime.tasks.update_progress("one", {"phase": "downloading", "completed_bytes": 1})

    threading.Thread(target=bump, daemon=True).start()
    started = time.monotonic()
    result = runtime.tasks.get("one", wait=5)
    elapsed = time.monotonic() - started
    assert result["progress"]["completed_bytes"] == 1
    assert elapsed < 5  

def test_task_store_get_wait_returns_after_timeout_when_unchanged(runtime):
    runtime.tasks.submit("one", "install", {"id": "m"})
    started = time.monotonic()
    result = runtime.tasks.get("one", wait=0.2)
    elapsed = time.monotonic() - started
    assert result["status"] == "queued"
    assert elapsed >= 0.2

def test_task_store_get_wait_zero_is_non_blocking(runtime):
    runtime.tasks.submit("one", "install", {"id": "m"})
    started = time.monotonic()
    runtime.tasks.get("one", wait=0)
    assert time.monotonic() - started < 0.2

def test_task_store_get_wait_wakes_on_cancel_too(runtime):
    """"""
    runtime.tasks.submit("one", "install", {"id": "m"})
    runtime.tasks.rows["one"]["status"] = "running"
    runtime.tasks._save(runtime.tasks.rows["one"])

    def bump():
        time.sleep(0.1)
        runtime.tasks.cancel("one")

    threading.Thread(target=bump, daemon=True).start()
    started = time.monotonic()
    result = runtime.tasks.get("one", wait=5)
    elapsed = time.monotonic() - started
    assert result["status"] == "cancellation_requested"
    assert elapsed < 5

def test_long_poll_requires_auth_even_with_a_valid_wait(http_server):
    server, runtime = http_server
    runtime.tasks.submit("one", "install", {"id": "m"})
    assert call(server, runtime, "/v1/tasks/one?wait=1", auth=False)[0] == 401

def test_long_poll_query_allowlist_is_strict(http_server):
    server, runtime = http_server
    runtime.tasks.submit("one", "install", {"id": "m"})
    
    assert call(server, runtime, "/v1/status?wait=1")[0] == 400
    assert call(server, runtime, "/v1/artifacts?wait=1")[0] == 400
    
    assert call(server, runtime, "/v1/tasks/one?wait=99")[0] == 400
    assert call(server, runtime, "/v1/tasks/one?wait=abc")[0] == 400
    assert call(server, runtime, "/v1/tasks/one?wait=-1")[0] == 400
    
    assert call(server, runtime, "/v1/tasks?wait=1", "POST", {"id": "two", "kind": "install", "manifest": {"id": "m"}})[0] == 400
    assert call(server, runtime, "/v1/tasks/one/cancel?wait=1", "POST", {})[0] == 400
    
    code, value = call(server, runtime, "/v1/tasks/one?wait=0")
    assert code == 200 and value["id"] == "one"

def test_long_poll_over_http_returns_promptly_on_change(http_server):
    server, runtime = http_server
    runtime.tasks.submit("one", "install", {"id": "m"})

    def bump():
        time.sleep(0.1)
        runtime.tasks.update_progress("one", {"phase": "downloading", "completed_bytes": 7})

    thread = threading.Thread(target=bump)
    thread.start()
    started = time.monotonic()
    code, value = call(server, runtime, "/v1/tasks/one?wait=20")
    elapsed = time.monotonic() - started
    thread.join(3)
    assert code == 200
    assert value["progress"] == {"phase": "downloading", "completed_bytes": 7}
    assert elapsed < 5  

def test_renderer_artifacts_live_on_the_pods_own_disk(runtime, config, tmp_path):
    root = runtime.artifacts.root
    assert root == (tmp_path / "scratch" / "artifacts").absolute()
    assert not root.is_relative_to(config.mount)
    assert {p.name for p in root.iterdir()} == {"output", "input", "temp"}
    assert runtime.status()["artifacts"]["retention"] == "until_acknowledged_or_pod_end"

def _aged(path, data, age, now=10_000.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.utime(path, (now - age, now - age))
    return path

def test_disk_pressure_evicts_oldest_temp_first_and_stops_at_target(tmp_path):
    artifacts = agent.Artifacts(tmp_path / "artifacts")
    old_frame = _aged(artifacts.root / "output" / "old.png", b"f" * 10, 7200)
    old_temp = _aged(artifacts.root / "temp" / "latent.bin", b"t" * 10, 600)
    fresh = _aged(artifacts.root / "temp" / "writing.bin", b"w" * 10, 5)
    free = [agent.PRESSURE_FLOOR_BYTES - 1]
    def measure():
        return free[0]
    real_unlink = Path.unlink
    def counting_unlink(self, *args, **kwargs):
        real_unlink(self, *args, **kwargs)
        free[0] = agent.PRESSURE_TARGET_BYTES
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "unlink", counting_unlink)
        result = artifacts.relieve_pressure(free=measure, clock=lambda: 10_000.0)
    assert result == {"evicted": 1, "bytes": 10}
    assert not old_temp.exists() and old_frame.exists() and fresh.exists()

def test_disk_pressure_does_nothing_above_the_floor_and_never_follows_links(tmp_path):
    artifacts = agent.Artifacts(tmp_path / "artifacts")
    frame = _aged(artifacts.root / "output" / "frame.png", b"f", 7200)
    outside = tmp_path / "outside"
    _aged(outside / "keep.png", b"k", 7200)
    (artifacts.root / "input" / "link").symlink_to(outside, target_is_directory=True)
    assert artifacts.relieve_pressure(free=lambda: agent.PRESSURE_FLOOR_BYTES, clock=lambda: 10_000.0) == {"evicted": 0, "bytes": 0}
    assert frame.exists()
    result = artifacts.relieve_pressure(free=lambda: 0, clock=lambda: 10_000.0)
    assert result["evicted"] == 1 and not frame.exists()
    assert (outside / "keep.png").exists()

def test_legacy_purge_spares_live_owners_recent_files_and_everything_outside_artifacts(tmp_path):
    import fcntl
    mount = tmp_path / "workspace"
    instances = mount / ".castden" / "instances"
    now = 10_000_000.0
    day = 86400
    dead = instances / "dead"
    (dead / "owner.lock").parent.mkdir(parents=True)
    (dead / "owner.lock").write_bytes(b"")
    dead_old = _aged(dead / "artifacts" / "output" / "castden-recovery" / "a.png", b"x" * 7, 7200, now)
    dead_new = _aged(dead / "artifacts" / "output" / "b.png", b"x", 60, now)
    dead_task = _aged(dead / "tasks" / "t.json", b"{}", 30 * day, now)
    live = instances / "live"
    live.mkdir(parents=True)
    (live / "owner.lock").write_bytes(b"")
    live_old = _aged(live / "artifacts" / "output" / "c.png", b"x", 30 * day, now)
    held = os.open(live / "owner.lock", os.O_RDWR)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    unlocked = instances / "unlocked"
    week_old = _aged(unlocked / "artifacts" / "input" / "d.png", b"x" * 3, 8 * day, now)
    two_days = _aged(unlocked / "artifacts" / "input" / "e.png", b"x", 2 * day, now)
    future = _aged(unlocked / "artifacts" / "temp" / "f.bin", b"x", -day, now)
    own = instances / "own"
    own_old = _aged(own / "artifacts" / "output" / "g.png", b"x", 30 * day, now)
    outside = tmp_path / "outside"
    target = _aged(outside / "keep.png", b"k", 30 * day, now)
    (dead / "artifacts" / "input").mkdir(parents=True)
    (dead / "artifacts" / "input" / "link").symlink_to(outside, target_is_directory=True)
    linked = instances / "linked"
    linked.mkdir()
    (linked / "artifacts").symlink_to(outside, target_is_directory=True)
    try:
        result = agent.purge_legacy_artifacts(mount, "own", clock=lambda: now)
    finally:
        os.close(held)
    assert not dead_old.exists() and dead_new.exists() and dead_task.exists()
    assert live_old.exists() and result["skipped_live"] == 1
    assert not week_old.exists() and two_days.exists() and future.exists()
    assert own_old.exists() and target.exists()
    assert result["files"] == 2 and result["bytes"] == 10

def test_legacy_purge_refuses_a_symlinked_instances_folder(tmp_path):
    mount = tmp_path / "workspace"
    elsewhere = tmp_path / "elsewhere"
    keep = _aged(elsewhere / "x" / "artifacts" / "output" / "k.png", b"k", 30 * 86400, 10_000_000.0)
    (mount / ".castden").mkdir(parents=True)
    (mount / ".castden" / "instances").symlink_to(elsewhere, target_is_directory=True)
    assert agent.purge_legacy_artifacts(mount, "own", clock=lambda: 10_000_000.0)["files"] == 0
    assert keep.exists()

