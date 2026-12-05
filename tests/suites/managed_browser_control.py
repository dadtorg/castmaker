""""""
import subprocess
from unittest.mock import Mock

import pytest

from farm.runpod import managed_control as subject
from installer.managed.store import ManagedStore
from installer.managed.provider import ProviderError

@pytest.fixture(autouse=True)
def no_helper_processes(monkeypatch):

    def refuse(*_args, **_kwargs):
        raise AssertionError("A browser-control test tried to start a helper process")
    monkeypatch.setattr(subprocess, "Popen", refuse)

def fixture(tmp_path, monkeypatch):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"account_id": "account", "runpod_api_key": "test-key",
                          "comfy_url": "https://owned-pod-8188.proxy.runpod.net", "comfy_token": "private-render-token"})
    target = {"image": "repo@sha256:" + "a" * 64, "volume_id": "owned-volume",
              "role": "renderer", "compute": {"id": "Test GPU", "hourly": 1.09}}
    with store.exclusive() as fence:
        run = store.start_run()
        intent = store.reserve_intent(run["id"], "pod", target, key="renderer")
        store.claim_intent(intent["id"], fence)
        store.finish_intent(intent["id"], "succeeded", resource_id="owned-pod", fence=fence)
    provider = Mock()
    provider.account.return_value = {"id": "account"}
    provider.pod.return_value = {"id": "owned-pod", "name": intent["resource_name"],
        "image": target["image"], "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]},
        "status": "RUNNING"}

    provider.pods.return_value = []
    monkeypatch.setattr(subject, "RunPod", lambda key: provider)
    return store, provider, {"FARM_DATA": str(tmp_path), "RUNPOD_API_KEY": "test-key"}

def test_owned_pod_is_visible_without_clearing_credentials(tmp_path, monkeypatch):
    store, provider, settings = fixture(tmp_path, monkeypatch)
    before = store.read_settings()
    result = subject.state(settings)
    assert result["asked"] and result["pod_id"] == "owned-pod"
    assert result["hourly"] == 1.09 and result["anomaly"] == ""
    assert result["foreign"] == []
    assert store.read_settings() == before
    provider.pod.assert_called_once_with("owned-pod")

def test_changed_resource_identity_is_not_claimed(tmp_path, monkeypatch):
    store, provider, settings = fixture(tmp_path, monkeypatch)
    provider.pod.return_value["name"] = "somebody-elses-machine"
    result = subject.state(settings)
    assert not result["asked"] and result["pod_id"] == ""
    assert store.read_settings()["comfy_token"] == "private-render-token"

def test_provider_failure_preserves_the_saved_connection(tmp_path, monkeypatch):
    store, provider, settings = fixture(tmp_path, monkeypatch)
    provider.pod.side_effect = ProviderError("connection_lost", "private-response")
    result = subject.state(settings)
    assert not result["asked"]
    assert "private-response" not in str(result)
    assert store.read_settings()["comfy_url"]

def test_missing_pod_is_observed_as_absent(tmp_path, monkeypatch):
    _, provider, settings = fixture(tmp_path, monkeypatch)
    provider.pod.side_effect = ProviderError("not_found", "absent", status=404)
    result = subject.state(settings)
    assert result["asked"] and result["pod_id"] == ""

    assert result["released"] and result["released_pod_id"] == "owned-pod"
    assert "released" in result["released_said"].lower()

def test_a_stopped_machine_after_a_finished_setup_reads_off_not_stopping(tmp_path, monkeypatch):
    store, provider, settings = fixture(tmp_path, monkeypatch)
    run = store.latest_run()
    store.update_run(run["id"], "succeeded", "complete", "The renderer is ready.")
    store.request_cancel(run["id"])
    assert subject.state(settings)["stopping"]
    provider.pod.return_value["status"] = "EXITED"
    gone = subject.state(settings)
    assert gone["asked"] and not gone["stopping"] and gone["pod_id"] == ""
    provider.pod.side_effect = ProviderError("not_found", "absent", status=404)
    assert not subject.state(settings)["stopping"]
