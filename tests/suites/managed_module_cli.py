""""""
from __future__ import annotations

import copy
import json
import socket

import pytest

from installer.managed import cli, models, modules
from installer.managed.orchestrator import save_json
from installer.managed.store import ManagedStore

KEY = "fixture-runpod-key-private"
IMAGE = {"download": "castden/comfyui@sha256:" + "a" * 64,
         "renderer": "castden/comfyui@sha256:" + "b" * 64, "version": "2026.1"}

def manifest(*, name="landscapes", filename="landscape.safetensors"):
    row = {"group": "styles", "path": "loras/" + filename, "bytes": 1000, "sha256": "c" * 64,
           "url": "https://civitai.com/api/download/models/123?fileId=456", "auth": "none"}
    return {"schema": 1, "module": name, "version": "1", "files": [row]}

def model_receipt(document):
    entries = modules._files(document)
    return {"manifest_sha256": models.manifest_digest(document), "files": entries,
            "total_bytes": sum(item["bytes"] for item in entries)}

class Provider:
    """"""

    def __init__(self, *, balance=18.0, capacity=True):
        self.identity, self.credit, self.capacity = "account1", balance, capacity
        self.calls = []

    def account(self):
        self.calls.append("account")
        return {"id": self.identity, "balance": self.credit}

    def volume(self, identifier):
        self.calls.append("volume")
        return {"id": identifier, "size": 50, "dataCenter": "US-TEST-1"}

    def cpu_availability(self, _region):
        self.calls.append("cpu-capacity")
        return [{"id": "cpu1", "availability": "HIGH", "vcpu": {"min": 2, "max": 32},
                 "price": {"securePerVcpu": .02}}] if self.capacity else []

    def availability(self, _region):
        self.calls.append("gpu-capacity")
        return [{"id": "gpu1", "availability": "HIGH", "price": {"secure": .5}}] if self.capacity else []

    def create_pod(self, _body):
        pytest.fail("This module CLI fixture must not create provider resources")

    def pod(self, _identifier):
        pytest.fail("This module CLI fixture must not poll a pod")

    def pods(self):
        return []

    def terminate_pod(self, _identifier):
        pytest.fail("This module CLI fixture must not terminate a pod")

@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    for name in ("RUNPOD_API_KEY", "CIVITAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)

    monkeypatch.setattr(cli, "preflight_access", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(models, "preflight_access", lambda *_args, **_kwargs: None)
    def no_network(*_args, **_kwargs):
        raise AssertionError("Module CLI tests cannot open network connections")
    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", no_network)

def wire(monkeypatch, provider):
    monkeypatch.setattr(cli, "RunPod", lambda _key: provider)
    return provider

def qualified_rpg(tmp_path, monkeypatch):
    """"""
    base = manifest(name="rpg", filename="base.safetensors")
    base["files"][0]["group"] = "rpg"
    monkeypatch.setattr(models, "load_manifest", lambda _group: copy.deepcopy(base))
    store = ManagedStore.initialize(tmp_path)

    store.write_settings({"account_id": "account1", "runpod_api_key": KEY,
                          "civitai_token": "fixture-model-download-access",
                          "volume_id": "volume1", "data_center_id": "US-TEST-1"})
    setup = store.start_run()
    root = store.directory / "runs" / setup["id"]
    digest = models.manifest_digest(base)
    save_json(root / "plan.json", {"manifest_digest": digest, "account_id": "account1",
                                   "data_center": "US-TEST-1", "images": IMAGE})
    save_json(root / "models.json", model_receipt(base))
    save_json(root / "complete.json", {"run_id": setup["id"], "manifest_digest": digest,
                                       "volume_id": "volume1", "data_center": "US-TEST-1", "images": IMAGE})
    store.update_run(setup["id"], "succeeded")
    return store

def seed_module_run(store, document, *, max_total=3.0, max_hourly=1.0, complete=False):
    """"""
    doc, inventory = modules._manifest(document)
    basis = modules._basis(store, doc, inventory)
    run = store.start_run("module:" + doc["module"])
    root = store.directory / "runs" / run["id"]
    plan = {"schema": 1, "mode": "model-only", "module": doc["module"], "version": doc["version"],
            "manifest_digest": inventory["manifest_sha256"], "base_run_id": basis["run_id"],
            "base_manifest_digest": basis["manifest_digest"], "account_id": basis["account_id"],
            "volume_id": basis["volume_id"], "data_center": basis["data_center"], "images": basis["images"],
            "max_total": max_total, "max_hourly": max_hourly, "volume_size_gb": 50, "volume_monthly_usd": 3.5,
            "balance": 18.0, "download": {"type": "cpu", "id": "cpu1", "count": 2, "hourly": 0.04},
            "render": [], "model_bytes": inventory["bytes"],
            "capacity_note": "Model files only; no new drive, rendering, custom nodes or catalog activation."}
    save_json(root / "manifest.json", doc)
    save_json(root / "plan.json", plan)
    if complete:
        save_json(root / "models.json", model_receipt(doc))
        receipt = {"schema": 1, "mode": "model-only", "module": doc["module"], "version": doc["version"],
                  "run_id": run["id"], "completed_at": 100.0, "manifest_digest": inventory["manifest_sha256"],
                  "base_run_id": basis["run_id"], "volume_id": basis["volume_id"], "data_center": basis["data_center"],
                  "images": basis["images"], "compute": "released", "catalog_activated": False,
                  "render_qualified": False, "files": model_receipt(doc)["files"]}
        save_json(root / "complete.json", receipt)
        store.update_run(run["id"], "succeeded")
    return run, plan

def write_manifest(tmp_path, document, name="module.json"):
    path = tmp_path / name
    path.write_text(json.dumps(document))
    return path

def test_module_status_reports_nothing_recorded_without_opening_a_provider(tmp_path, monkeypatch, capsys):
    qualified_rpg(tmp_path, monkeypatch)
    path = write_manifest(tmp_path, manifest())
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("module-status opened a provider client"))
    assert cli.main(["module-status", "--manifest", str(path), "--data-dir", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["run"] is None
    assert "events" not in report

def test_module_status_reports_a_saved_run_without_opening_a_provider(tmp_path, monkeypatch, capsys):
    store = qualified_rpg(tmp_path, monkeypatch)
    document = manifest()
    seed_module_run(store, document)
    path = write_manifest(tmp_path, document)
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("module-status opened a provider client"))
    assert cli.main(["module-status", "--manifest", str(path), "--data-dir", str(tmp_path)]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["run"]["status"] == "running"
    assert "events" in report

def test_module_status_without_a_manifest_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("a missing manifest opened a provider client"))
    assert cli.main(["module-status", "--data-dir", str(tmp_path)]) == 1
    assert "manifest" in capsys.readouterr().err

def test_manifest_flag_without_a_module_command_is_refused(tmp_path, monkeypatch, capsys):
    path = write_manifest(tmp_path, manifest())
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("wrong command usage opened a provider client"))
    assert cli.main(["status", "--manifest", str(path), "--data-dir", str(tmp_path)]) == 1
    assert "module command" in capsys.readouterr().err

def test_schema_invalid_manifest_is_refused_before_any_provider_call(tmp_path, monkeypatch, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema": 1, "module": "landscapes", "version": "1", "files": []}))
    monkeypatch.setattr(cli, "RunPod", lambda _key: pytest.fail("an invalid manifest opened a provider client"))
    assert cli.main(["module-plan", "--manifest", str(bad), "--data-dir", str(tmp_path)]) == 1
    assert "Castmaker:" in capsys.readouterr().err

def test_manifest_conflicting_with_pinned_rpg_file_is_refused_after_only_the_account_probe(tmp_path, monkeypatch, capsys):
    qualified_rpg(tmp_path, monkeypatch)
    document = manifest(filename="base.safetensors")
    document["files"][0]["sha256"] = "d" * 64
    path = write_manifest(tmp_path, document)
    provider = wire(monkeypatch, Provider())
    assert cli.main(["module-plan", "--manifest", str(path), "--data-dir", str(tmp_path)]) == 1
    assert "conflicts" in capsys.readouterr().err
    assert provider.calls == ["account"]

def test_resumed_module_plan_displays_the_saved_budget_not_a_fresh_one(tmp_path, monkeypatch, capsys):
    store = qualified_rpg(tmp_path, monkeypatch)
    document = manifest()
    seed_module_run(store, document, max_total=3.0, max_hourly=1.0)
    path = write_manifest(tmp_path, document)
    provider = wire(monkeypatch, Provider())
    assert cli.main(["module-plan", "--manifest", str(path), "--data-dir", str(tmp_path),
                     "--max-cost", "8", "--max-hourly", "5", "--json"]) == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan["max_total"] == 3.0 and plan["max_hourly"] == 1.0
    assert "cpu-capacity" not in provider.calls and "gpu-capacity" not in provider.calls

def test_completed_module_install_performs_no_create_under_low_balance_or_capacity(tmp_path, monkeypatch, capsys):
    store = qualified_rpg(tmp_path, monkeypatch)
    document = manifest()
    seed_module_run(store, document, max_total=3.0, max_hourly=1.0, complete=True)
    path = write_manifest(tmp_path, document)
    provider = wire(monkeypatch, Provider(balance=1.0, capacity=False))
    assert cli.main(["module-install", "--manifest", str(path), "--data-dir", str(tmp_path), "--yes", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["compute"] == "released" and result["module"] == "landscapes"
    assert provider.calls == ["account"]

def test_module_stop_releases_recorded_compute_for_the_named_module(tmp_path, monkeypatch, capsys):
    store = qualified_rpg(tmp_path, monkeypatch)
    document = manifest()
    seed_module_run(store, document)
    path = write_manifest(tmp_path, document)
    provider = wire(monkeypatch, Provider())
    assert cli.main(["module-stop", "--manifest", str(path), "--data-dir", str(tmp_path)]) == 0
    assert "Compute is released" in capsys.readouterr().out
    assert provider.calls == ["account", "account", "account"]
