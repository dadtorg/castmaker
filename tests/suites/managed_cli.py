""""""
from __future__ import annotations

import json
from pathlib import Path
import socket

import pytest

from installer.managed import cli, orchestrator
from installer.managed.provider import ProviderError
from installer.managed.store import ManagedStore

KEY = "fixture-runpod-key-private"
MODEL_KEY = "fixture-model-key-private"

class Account:
    def __init__(self, identity="account1"):
        self.identity = identity
        self.calls = []

    def account(self):
        self.calls.append("account")
        return {"id": self.identity, "balance": 18.64}

    def gpus(self):
        self.calls.append("gpus")
        return [{"id": "Fixture GPU", "manufacturer": "NVIDIA", "memory": 48, "price": {"secure": 0.50}}]

    def cpus(self):
        self.calls.append("cpus")
        return [{"id": "fixture-cpu", "vcpu": {"min": 2, "max": 32}, "price": {"securePerVcpu": 0.02}}]

    def datacenters(self):
        self.calls.append("datacenters")
        return [{"id": "US-TEST-1", "networkVolumeTypes": ["STANDARD"],
                 "gpuAvailability": [{"id": "Fixture GPU", "availability": "HIGH"}],
                 "cpuAvailability": [{"id": "fixture-cpu", "availability": "HIGH"}]}]

    def volume(self, identifier):
        self.calls.append("volume:" + identifier)
        return {"id": identifier, "name": "saved-volume", "dataCenter": "US-TEST-1", "size": 50}

    def volumes(self):
        self.calls.append("volumes")
        return []

    def pods(self):
        self.calls.append("pods")
        return []

    def create_pod(self, *_args, **_kwargs):
        pytest.fail("This CLI fixture must not create provider resources")

    create_volume = create_pod
    terminate_pod = create_pod
    stop_pod = create_pod

@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    for name in ("RUNPOD_API_KEY", "CIVITAI_API_KEY", "CIVITAI_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(orchestrator, "load_manifest", lambda _name: {"schema": 1, "files": [{"bytes": 1000}]})
    monkeypatch.setattr(orchestrator, "manifest_digest", lambda _value: "manifest-fixture")
    def no_network(*_args, **_kwargs):
        raise AssertionError("CLI tests cannot open network connections")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", no_network)

def wire(monkeypatch, account):
    keys = []
    def provider(key):
        keys.append(key)
        return account
    monkeypatch.setattr(cli, "RunPod", provider)
    return keys

def test_status_never_constructs_provider_or_starts_run(tmp_path, monkeypatch, capsys):
    store = ManagedStore(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "civitai_token": MODEL_KEY})
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("Status opened a provider client"))
    assert cli.main(["status", "--data-dir", str(tmp_path)]) == 0
    output = capsys.readouterr()
    report = json.loads(output.out)
    assert report["run"] is None
    assert report["configured"] == {"runpod": True, "model_download": True}
    assert store.latest_run() is None
    assert KEY not in output.out + output.err and MODEL_KEY not in output.out + output.err

def test_plan_uses_live_read_catalogs_without_resource_creation(tmp_path, monkeypatch, capsys):
    account = Account()
    keys = wire(monkeypatch, account)
    monkeypatch.setenv("RUNPOD_API_KEY", KEY)
    assert cli.main(["plan", "--data-dir", str(tmp_path), "--json"]) == 0
    output = capsys.readouterr()
    plan = json.loads(output.out)
    assert plan["data_center"] == "US-TEST-1"
    assert plan["download"]["type"] == "cpu"
    assert set(account.calls) == {"account", "gpus", "cpus", "datacenters", "volumes", "pods"}
    assert keys == [KEY]
    assert ManagedStore(tmp_path).latest_run() is None
    assert KEY not in output.out + output.err

def test_private_file_credentials_override_environment_and_saved_values(tmp_path, monkeypatch, capsys):
    store = ManagedStore(tmp_path / "data")
    store.write_settings({"runpod_api_key": "old-key", "civitai_token": "old-model-key"})
    key_file = tmp_path / "provider.txt"
    key_file.write_text(KEY + "\n")
    key_file.chmod(0o600)
    model_file = tmp_path / "model.txt"
    model_file.write_text(MODEL_KEY)
    model_file.chmod(0o600)
    monkeypatch.setenv("RUNPOD_API_KEY", "ignored-environment-key")
    monkeypatch.setenv("CIVITAI_API_KEY", "ignored-model-environment-key")
    keys = wire(monkeypatch, Account())
    assert cli.main(["plan", "--data-dir", str(tmp_path / "data"), "--key-file", str(key_file), "--model-key-file", str(model_file)]) == 0
    assert keys == [KEY]
    settings = store.read_settings()
    assert settings["runpod_api_key"] == KEY and settings["civitai_token"] == MODEL_KEY
    output = capsys.readouterr()
    assert KEY not in output.out + output.err and MODEL_KEY not in output.out + output.err

def test_hidden_prompt_routes_key_without_echo(tmp_path, monkeypatch, capsys):
    keys = wire(monkeypatch, Account())
    prompts = []
    class Terminal:
        def isatty(self):
            return True
    terminal = Terminal()
    monkeypatch.setattr(cli.sys, "stdin", terminal)
    monkeypatch.setattr(cli.sys, "__stdin__", terminal)
    def hidden(prompt):
        prompts.append(prompt)
        return KEY
    monkeypatch.setattr(cli.getpass, "getpass", hidden)
    assert cli.main(["plan", "--data-dir", str(tmp_path)]) == 0
    assert keys == [KEY] and len(prompts) == 1
    output = capsys.readouterr()
    assert KEY not in output.out + output.err

def test_wrong_account_never_replaces_stored_key(tmp_path, monkeypatch, capsys):
    store = ManagedStore(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "account_id": "original-account"})
    before = store.settings_file.read_bytes()
    account = Account("other-account")
    wire(monkeypatch, account)
    monkeypatch.setenv("RUNPOD_API_KEY", "different-secret-key")
    assert cli.main(["plan", "--data-dir", str(tmp_path)]) == 1
    assert store.settings_file.read_bytes() == before
    assert account.calls == ["account"]
    output = capsys.readouterr()
    assert "different-secret-key" not in output.out + output.err

def test_rejected_account_key_is_not_saved(tmp_path, monkeypatch, capsys):
    store = ManagedStore(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "account_id": "account1"})
    before = store.settings_file.read_bytes()
    account = Account()
    def refused():
        raise ProviderError("unauthorized", "RunPod did not accept this API key.", status=401)
    account.account = refused
    wire(monkeypatch, account)
    monkeypatch.setenv("RUNPOD_API_KEY", "bad-key")
    assert cli.main(["plan", "--data-dir", str(tmp_path)]) == 1
    assert store.settings_file.read_bytes() == before
    assert "bad-key" not in capsys.readouterr().err

@pytest.mark.parametrize("command", ["install", "resume"])
def test_completed_install_never_requotes_or_creates_resources(tmp_path, monkeypatch, capsys, command):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "account_id": "account1"})
    run = store.start_run()
    receipt = {"run_id": run["id"], "volume_id": "volume1", "compute": "released"}
    orchestrator.save_json(store.directory / "runs" / run["id"] / "complete.json", receipt)
    store.update_run(run["id"], "succeeded")
    account = Account()
    wire(monkeypatch, account)
    monkeypatch.setattr(cli.Installer, "install", lambda *_args, **_kwargs: pytest.fail("Completed install was re-executed"))
    assert cli.main([command, "--data-dir", str(tmp_path), "--yes", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == receipt
    assert account.calls == ["account", "volume:volume1"]

def test_missing_noninteractive_key_exits_without_provider(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("Missing key opened a provider client"))
    assert cli.main(["plan", "--data-dir", str(tmp_path)]) == 1
    assert "hidden prompt" in capsys.readouterr().err

def test_unknown_create_remains_unresolved_across_resume_without_second_dispatch(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "account_id": "account1"})
    run = store.start_run()
    account = Account()
    submissions = []
    target = {"image": "image@sha256:fixture", "volume_id": "volume1", "data_center": "US-TEST-1"}
    def lost(name):
        submissions.append(name)
        raise ProviderError("connection_lost", "The provider response was lost.", ambiguous=True)
    for _ in range(2):
        installer = orchestrator.Installer(ManagedStore(tmp_path), account, emit=lambda _message: None, clock=lambda: 50, wait=lambda _seconds: None)
        installer.run_id = run["id"]
        installer.plan = {"deadline_at": 100, "account_id": "account1", "balance": 18.64, "max_total": 8}
        with installer.store.exclusive() as installer.fence:
            with pytest.raises(orchestrator.InstallationError, match="unknown outcome"):
                installer._create("pod", "download", target, lost)
    assert len(submissions) == 1
    intent = store.intents(run["id"])[0]
    assert intent["status"] == "ambiguous" and not intent["resource_id"]

@pytest.mark.parametrize("role", ["download", "renderer"])
def test_credentials_are_runtime_environment_only_and_scoped_to_service(tmp_path, role):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "account_id": "account1", "civitai_token": MODEL_KEY,
                          "agent_token": "fixture-agent-private", "comfy_web_password": "fixture-web-private"})
    account = Account()
    bodies = []
    def create(body):
        bodies.append(body)
        return {"id": "pod1", **body}
    account.create_pod = create
    account.pod = lambda _identifier: {"id": "pod1", **bodies[-1]}
    installer = orchestrator.Installer(store, account, emit=lambda _message: None, clock=lambda: 50, wait=lambda _seconds: None)
    installer.run_id = store.start_run()["id"]
    installer.plan = {"deadline_at": 100, "account_id": "account1", "balance": 18.64, "max_total": 8,
                      "max_hourly": 2, "volume_size_gb": 50, "data_center": "US-TEST-1",
                      "images": {"download": "castden/comfyui@sha256:" + "a" * 64, "renderer": "castden/comfyui@sha256:" + "b" * 64},
                      "download": {"type": "cpu", "id": "fixture-cpu", "count": 2, "hourly": 0.04},
                      "render": [{"type": "gpu", "id": "Fixture GPU", "count": 1, "hourly": 0.5}]}
    with store.exclusive() as installer.fence:
        installer._pod(role, "volume1")
    assert len(bodies) == 1
    body = bodies[0]

    assert "RUNPOD_API_KEY" not in body["env"]
    assert KEY not in json.dumps(body["env"])
    assert body["env"]["CASTDEN_AGENT_TOKEN"] == "fixture-agent-private"

    assert body["env"]["CIVITAI_API_KEY"] == MODEL_KEY
    assert ("COMFY_WEB_PASSWORD" in body["env"]) is (role == "renderer")
    persisted = json.dumps(store.intents(installer.run_id))
    assert all(secret not in persisted + body["image"] for secret in [KEY, MODEL_KEY, "fixture-agent-private", "fixture-web-private"])

def test_resume_cannot_silently_apply_a_saved_budget_above_requested_limit(tmp_path, monkeypatch, capsys):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": KEY, "account_id": "account1"})
    run = store.start_run()
    store.update_run(run["id"], "needs_attention")
    saved_plan = {"account_id": "account1", "balance": 18.64, "max_total": 8, "max_hourly": 2, "deadline_at": 1000,
                  "data_center": "US-TEST-1", "volume_size_gb": 50, "volume_monthly_usd": 3.5,
                  "download": {"hourly": 0.04}, "render": [{"id": "Fixture GPU", "hourly": 0.5}]}
    plan_path = store.directory / "runs" / run["id"] / "plan.json"
    orchestrator.save_json(plan_path, saved_plan)
    wire(monkeypatch, Account())
    monkeypatch.setattr(cli, "release_images", lambda **_kwargs: {"download": "image", "renderer": "image"})
    monkeypatch.setattr(cli, "load_manifest", lambda _name: {"files": []})
    monkeypatch.setattr(cli, "preflight_access", lambda *_args: None)
    started = []
    def install(_self, **kwargs):
        started.append(kwargs)
        return {"compute": "released"}
    monkeypatch.setattr(cli.Installer, "install", install)
    result = cli.main(["resume", "--data-dir", str(tmp_path), "--max-cost", "3", "--yes"])
    if result == 0:
        assert started and orchestrator.read_json(plan_path)["max_total"] <= 3, "CLI approved $3 while the durable install still applies its saved $8 budget"
    else:
        assert result == 1 and not started
    capsys.readouterr()

@pytest.mark.parametrize("command", ["install", "resume", "repair"])
def test_model_download_access_is_mandatory_before_any_paid_command(tmp_path, monkeypatch, capsys, command):
    """"""
    store = ManagedStore(tmp_path)
    store.write_settings({"runpod_api_key": KEY})
    account = Account()
    wire(monkeypatch, account)
    monkeypatch.delenv("CIVITAI_API_KEY", raising=False)
    monkeypatch.delenv("CIVITAI_TOKEN", raising=False)
    assert cli.main([command, "--data-dir", str(tmp_path), "--yes"]) == 1
    assert "model-download access" in capsys.readouterr().err
    assert "create_pod" not in account.calls and "create_volume" not in account.calls

def test_read_only_plan_still_runs_without_model_download_access(tmp_path, monkeypatch, capsys):
    """"""
    store = ManagedStore(tmp_path)
    store.write_settings({"runpod_api_key": KEY})
    wire(monkeypatch, Account())
    monkeypatch.delenv("CIVITAI_API_KEY", raising=False)
    monkeypatch.delenv("CIVITAI_TOKEN", raising=False)
    assert cli.main(["plan", "--data-dir", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["data_center"] == "US-TEST-1"

def test_the_cli_reads_civitai_token_first_and_still_accepts_the_older_name(monkeypatch):
    """"""
    monkeypatch.setenv("CIVITAI_TOKEN", "token-name")
    monkeypatch.setenv("CIVITAI_API_KEY", "older-name")
    assert cli.credential(None, cli.civitai_variable(), "", "", interactive=False) == "token-name"
    monkeypatch.delenv("CIVITAI_TOKEN")
    assert cli.credential(None, cli.civitai_variable(), "", "", interactive=False) == "older-name"
