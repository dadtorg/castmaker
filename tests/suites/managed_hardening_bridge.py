""""""
from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import Mock

import httpx
import pytest

from farm.runpod import managed_control, managed_preflight, managed_walk, preflight, simulate
from installer.managed import models
from installer.managed.orchestrator import InstallationError
from installer.managed.provider import ProviderError
from installer.managed.store import ManagedStore

@pytest.fixture(autouse=True)
def no_helper_processes(monkeypatch):
    """"""
    def refuse(*_args, **_kwargs):
        raise AssertionError("A bridge hardening test tried to start a helper process")
    monkeypatch.setattr(subprocess, "Popen", refuse)

def _qualified(monkeypatch, version="fixture-release"):
    from installer.managed import orchestrator
    monkeypatch.setattr(orchestrator, "release_images",
                        lambda **_kwargs: {"download": "x", "renderer": "y", "version": version})

def _candidate(monkeypatch):
    from installer.managed import orchestrator

    def refuse(**_kwargs):
        raise InstallationError("This renderer image is awaiting release qualification.")
    monkeypatch.setattr(orchestrator, "release_images", refuse)

class TestTheReleaseGate:
    def test_a_qualified_release_passes_and_names_its_version(self, monkeypatch):
        _qualified(monkeypatch, version="2026.09.07.1")
        row = preflight.release_row()
        assert row.status == preflight.PASS
        assert "2026.09.07.1" in row.summary

    def test_a_candidate_release_fails_and_says_what_the_check_reported(self, monkeypatch):
        _candidate(monkeypatch)
        row = preflight.release_row()
        assert row.status == preflight.FAIL
        assert "switched off" in row.summary
        assert "awaiting release qualification" in row.summary
        assert "git pull" in row.fix and "Castmaker Doctor" in row.fix
        assert "ComfyUI" not in row.fix, "renting on RunPod is the only renderer this version offers"

    def test_it_is_first_in_account_with_no_key(self, monkeypatch):
        _qualified(monkeypatch)
        report = preflight.account({})
        assert report.rows[0].id == "release"
        assert report.rows[0].status == preflight.PASS

    def test_it_is_first_in_account_with_a_key(self, monkeypatch):
        _qualified(monkeypatch)
        monkeypatch.setattr(preflight, "Rented", lambda key: Mock(
            balance=lambda: 25.0, gpus=lambda: [], pods=lambda: []))
        report = preflight.account({"RUNPOD_API_KEY": "test-key"})
        assert report.rows[0].id == "release"

    def test_a_candidate_release_blocks_readiness_even_with_a_valid_key(self, monkeypatch):
        _candidate(monkeypatch)
        monkeypatch.setattr(preflight, "Rented", lambda key: Mock(
            balance=lambda: 25.0, gpus=lambda: [], pods=lambda: []))
        report = preflight.account({"RUNPOD_API_KEY": "test-key"})
        assert not report.ready
        assert report.blocking[0].id == "release"

    def test_it_is_first_in_run_with_no_key(self, monkeypatch):
        _candidate(monkeypatch)
        report = preflight.run({})
        assert [row.id for row in report.rows][0] == "release"
        assert report.blocking[0].id == "release"

class TestLocalRefusals:
    def _manifest(self, *, needs_civitai: bool):
        return {"files": [{"path": "x.safetensors", "auth": "civitai" if needs_civitai else "none"}]}

    def test_release_and_no_key_are_both_named_with_no_network(self, monkeypatch):
        _candidate(monkeypatch)
        monkeypatch.setattr(models, "load_manifest", lambda _g: self._manifest(needs_civitai=False))
        rows = preflight.local_refusals({})
        assert [row.id for row in rows] == ["release", "credit", "rights"]
        assert all(row.status == preflight.FAIL for row in rows)

    def test_a_qualified_release_and_a_present_key_leave_nothing_to_refuse(self, monkeypatch):
        _qualified(monkeypatch)
        monkeypatch.setattr(models, "load_manifest", lambda _g: self._manifest(needs_civitai=False))
        rows = preflight.local_refusals({"RUNPOD_API_KEY": "test-key"})
        assert rows == [preflight.release_row()]

    def test_a_civitai_only_manifest_refuses_without_a_token(self, monkeypatch):
        _qualified(monkeypatch)
        monkeypatch.setattr(models, "load_manifest", lambda _g: self._manifest(needs_civitai=True))
        rows = preflight.local_refusals({"RUNPOD_API_KEY": "test-key"})
        assert [row.id for row in rows] == ["release", "downloads"]
        assert rows[1].status == preflight.FAIL

    def test_a_civitai_only_manifest_with_a_token_asks_nothing(self, monkeypatch):
        _qualified(monkeypatch)
        monkeypatch.setattr(models, "load_manifest", lambda _g: self._manifest(needs_civitai=True))
        rows = preflight.local_refusals({"RUNPOD_API_KEY": "test-key", "CIVITAI_TOKEN": "a-token"})
        assert rows == [preflight.release_row()]

    def test_it_never_reaches_a_provider(self, monkeypatch):
        """"""
        _qualified(monkeypatch)
        monkeypatch.setattr(models, "load_manifest", lambda _g: self._manifest(needs_civitai=False))

        def forbidden(*_a, **_k):
            raise AssertionError("local_refusals reached a provider")
        monkeypatch.setattr(preflight, "Rented", forbidden)
        preflight.local_refusals({"RUNPOD_API_KEY": "test-key"})

def _target(role="renderer"):

    return {"image": "repo@sha256:" + "c" * 64, "volume_id": "owned-volume",
            "role": role, "compute": {"id": "Test GPU", "hourly": 1.09}}

def _seed(store: ManagedStore, *, role="renderer", resource_id="owned-pod"):
    with store.exclusive() as fence:
        run = store.start_run()
        intent = store.reserve_intent(run["id"], "pod", _target(role), key=role)
        store.claim_intent(intent["id"], fence)
        store.finish_intent(intent["id"], "succeeded", resource_id=resource_id, fence=fence)
    return run, intent

def _control(tmp_path, monkeypatch, *, settings_extra=None):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"account_id": "account", "runpod_api_key": "test-key", **(settings_extra or {})})
    provider = Mock()
    provider.account.return_value = {"id": "account"}
    provider.pods.return_value = []
    monkeypatch.setattr(managed_control, "RunPod", lambda key: provider)
    return store, provider, {"FARM_DATA": str(tmp_path), "RUNPOD_API_KEY": "test-key"}

class TestReleasedDetection:
    def test_an_absent_pod_is_released_and_said_plainly(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        provider.pod.side_effect = ProviderError("not_found", "gone", status=404)
        result = managed_control.state(settings)
        assert result["asked"]
        assert result["released"] and result["released_pod_id"] == "owned-pod"
        assert "released" in result["released_said"].lower()

    def test_a_new_machine_clears_the_release_of_the_one_before_it(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        run, first = _seed(store, resource_id="old-pod")
        with store.exclusive() as fence:
            second = store.reserve_intent(run["id"], "pod", {**_target(), "instance_id": "second"}, key="renderer-1-0-0")
            store.claim_intent(second["id"], fence)
            store.finish_intent(second["id"], "succeeded", resource_id="new-pod", fence=fence)

        def pod(pod_id):
            if pod_id == "old-pod":
                raise ProviderError("not_found", "gone", status=404)
            return {"id": pod_id, "name": second["resource_name"], "status": "STARTING", "image": _target()["image"],
                    "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}

        provider.pod.side_effect = pod
        result = managed_control.state(settings)
        assert result["pod_id"] == "new-pod" and result["anomaly"] == ""
        assert result["released"] is False and result["released_said"] == "" and result["released_pod_id"] == ""
        assert result["started_at"] == store.intent(second["id"])["updated_at"]

    def test_starting_again_is_not_a_release_while_the_new_machine_is_on_its_way(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        provider.pod.side_effect = ProviderError("not_found", "gone", status=404)
        monkeypatch.setattr(managed_control, "_machine_on_its_way", lambda: True)
        result = managed_control.state(settings)
        assert result["released"] is False and result["released_said"] == ""

    def test_a_terminated_pod_is_released_too(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        provider.pod.return_value = {"id": "owned-pod", "name": "x", "status": "TERMINATED",
                                     "image": _target()["image"],
                                     "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}

        intent = store.intents(store.latest_run()["id"])[0]
        provider.pod.return_value["name"] = intent["resource_name"]
        result = managed_control.state(settings)
        assert result["released"]

    def test_a_live_pod_is_not_released_and_offers_keep_alive(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        intent = store.intents(store.latest_run()["id"])[0]
        provider.pod.return_value = {"id": "owned-pod", "name": intent["resource_name"], "status": "RUNNING",
                                     "image": _target()["image"],
                                     "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}
        result = managed_control.state(settings)
        assert not result["released"]
        assert result["keep_alive"]

    def test_an_unanswered_read_never_says_released(self, tmp_path, monkeypatch):
        """"""
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        provider.pod.side_effect = ProviderError("connection_lost", "boom", status=500)
        result = managed_control.state(settings)
        assert not result["asked"]
        assert not result["released"]
        assert result["released_pod_id"] == "" and result["released_said"] == ""

    def test_an_unanswerable_account_read_never_says_released(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        provider.account.side_effect = ProviderError("connection_lost", "boom")
        result = managed_control.state(settings)
        assert not result["asked"] and not result["released"]

class TestReleasedAddress:
    def test_true_only_for_the_released_pods_own_address(self):
        live = {"released": True, "released_pod_id": "gone-pod"}
        assert managed_control.released_address(
            {"COMFY_URL": "https://gone-pod-8188.proxy.runpod.net"}, live)

    def test_false_for_a_different_pods_address(self):
        live = {"released": True, "released_pod_id": "gone-pod"}
        assert not managed_control.released_address(
            {"COMFY_URL": "https://some-other-pod-8188.proxy.runpod.net"}, live)

    def test_false_when_nothing_was_released(self):
        assert not managed_control.released_address(
            {"COMFY_URL": "https://gone-pod-8188.proxy.runpod.net"},
            {"released": False, "released_pod_id": "gone-pod"})

    def test_false_for_an_absent_or_unanswered_state(self):
        assert not managed_control.released_address({"COMFY_URL": "https://x-8188.proxy.runpod.net"}, None)
        assert not managed_control.released_address({"COMFY_URL": "https://x-8188.proxy.runpod.net"}, {})

    def test_false_with_no_comfy_url_recorded(self):
        assert not managed_control.released_address(
            {}, {"released": True, "released_pod_id": "gone-pod"})

class TestRenewLease:
    def test_no_agent_url_or_token_refuses_before_any_request(self, tmp_path, monkeypatch):
        store, _provider, settings = _control(tmp_path, monkeypatch)

        def forbidden(_request):
            raise AssertionError("renew_lease made an HTTP request with no recorded agent")
        with pytest.raises(managed_control.LeaseError, match="recorded"):
            managed_control.renew_lease(settings, transport=httpx.MockTransport(forbidden))

    def test_no_live_renderer_refuses_before_the_lease_endpoint_is_hit(self, tmp_path, monkeypatch):
        store, provider, settings = _control(
            tmp_path, monkeypatch,
            settings_extra={"agent_url": "https://owned-pod-19124.proxy.runpod.net", "agent_token": "a" * 40})
        
        calls = []

        def spy(request):
            calls.append(request)
            return httpx.Response(200, json={})
        with pytest.raises(managed_control.LeaseError, match="running"):
            managed_control.renew_lease(settings, transport=httpx.MockTransport(spy))
        assert calls == [], "no HTTP request when there is nothing to keep alive"

    def _live(self, tmp_path, monkeypatch):
        store, provider, settings = _control(
            tmp_path, monkeypatch,
            settings_extra={"agent_url": "https://owned-pod-19124.proxy.runpod.net",
                            "agent_token": "a" * 40, "lease_seconds": 900})
        _seed(store)
        intent = store.intents(store.latest_run()["id"])[0]
        provider.pod.return_value = {"id": "owned-pod", "name": intent["resource_name"], "status": "RUNNING",
                                     "image": _target()["image"],
                                     "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}
        return store, provider, settings

    def test_a_non_200_response_is_raised(self, tmp_path, monkeypatch):
        _store, _provider, settings = self._live(tmp_path, monkeypatch)
        transport = httpx.MockTransport(lambda request: httpx.Response(409, json={"error": "busy"}))
        with pytest.raises(managed_control.LeaseError, match="refused"):
            managed_control.renew_lease(settings, transport=transport)

    def test_a_successful_renewal_reads_the_agents_own_snapshot(self, tmp_path, monkeypatch):
        _store, _provider, settings = self._live(tmp_path, monkeypatch)
        seen = {}

        def handler(request):
            seen["auth"] = request.headers.get("authorization")
            seen["url"] = str(request.url)
            seen["body"] = request.content
            return httpx.Response(200, json={"idle_deadline_at": 1999.0, "deadline_at": 2999.0})
        result = managed_control.renew_lease(settings, transport=httpx.MockTransport(handler))
        assert result == {"renewed": True, "idle_release_at": 1999.0, "deadline_at": 2999.0}
        assert seen["auth"] == "Bearer " + "a" * 40
        assert seen["url"] == "https://owned-pod-19124.proxy.runpod.net/v1/lease"
        assert b'"seconds": 900' in seen["body"] or b'"seconds":900' in seen["body"]

    def test_an_accepted_lease_means_the_machine_answers_without_asking_again(self, tmp_path, monkeypatch):
        _store, _provider, settings = self._live(tmp_path, monkeypatch)
        monkeypatch.setattr(managed_control, "_lease_accepted_at", None)
        transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"deadline_at": 2999.0}))
        managed_control.renew_lease(settings, transport=transport)

        def forbidden(_request):
            raise AssertionError("asked the machine again right after it accepted its lease")
        assert managed_control.machine_answers(settings, transport=httpx.MockTransport(forbidden)) is True

    def test_an_oversized_lease_response_is_refused_not_loaded_whole(self, tmp_path, monkeypatch):
        """"""
        _store, _provider, settings = self._live(tmp_path, monkeypatch)
        huge = (b'{"idle_deadline_at": 1, "padding": "'
                + b"x" * (managed_control.MAX_LEASE_RESPONSE_BYTES + 10) + b'"}')
        transport = httpx.MockTransport(lambda request: httpx.Response(
            200, content=huge, headers={"Content-Type": "application/json"}))
        with pytest.raises(managed_control.LeaseError, match="unreadable"):
            managed_control.renew_lease(settings, transport=transport)

class TestForeignResourcesInPreflight:
    def _plan(self, *, foreign=None):
        return {"download": {"type": "cpu", "hourly": 0.05}, "render": [{"id": "g", "memory_gb": 48, "hourly": 0.5}],
                "data_center": "REGION-A", "volume_size_gb": 50, "volume_monthly_usd": 3.5,
                "max_total": 8, "foreign": foreign or []}

    def test_no_row_when_nothing_foreign_exists(self, monkeypatch):
        monkeypatch.setattr(managed_preflight, "_models_recorded", lambda *a: True)
        store, provider = Mock(), Mock()
        store.read_settings.return_value = {}
        provider.volume.return_value = {"id": "v", "size": 50}
        monkeypatch.setattr(managed_preflight, "_plan", lambda s: (store, provider, self._plan()))
        report = managed_preflight.disk_check({})
        assert "disk.foreign" not in {row.id for row in report.rows}

    def test_a_foreign_row_names_the_resources_cost_and_console_link_and_is_never_pass(self, monkeypatch):
        monkeypatch.setattr(managed_preflight, "_models_recorded", lambda *a: True)
        store, provider = Mock(), Mock()
        store.read_settings.return_value = {}
        provider.volume.return_value = {"id": "v", "size": 50}
        foreign = [{"kind": "volume", "id": "foreign-vol", "name": "castden-old", "monthly_usd": 3.5},
                  {"kind": "pod", "id": "foreign-pod", "name": "castden-lingering", "hourly": 0.4}]
        monkeypatch.setattr(managed_preflight, "_plan", lambda s: (store, provider, self._plan(foreign=foreign)))
        report = managed_preflight.disk_check({})
        row = next(r for r in report.rows if r.id == "disk.foreign")
        assert row.status != preflight.PASS
        assert "foreign-vol" in row.summary and "$3.50/month" in row.summary
        assert "foreign-pod" in row.summary and "$0.40/hour" in row.summary
        assert "console.runpod.io" in row.summary

    def test_foreign_volume_ids_empty_once_a_disk_is_recorded(self, monkeypatch):
        store, provider = Mock(), Mock()
        store.read_settings.return_value = {"volume_id": "mine"}
        monkeypatch.setattr(managed_preflight, "_plan",
                            lambda s: (store, provider, self._plan(foreign=[{"kind": "volume", "id": "v1"}])))
        assert managed_preflight.foreign_volume_ids({}) == []

    def test_foreign_volume_ids_lists_them_before_any_disk_exists(self, monkeypatch):
        store, provider = Mock(), Mock()
        store.read_settings.return_value = {}
        foreign = [{"kind": "volume", "id": "v2"}, {"kind": "volume", "id": "v1"}, {"kind": "pod", "id": "p1"}]
        monkeypatch.setattr(managed_preflight, "_plan", lambda s: (store, provider, self._plan(foreign=foreign)))
        assert managed_preflight.foreign_volume_ids({}) == ["v1", "v2"]

class TestForeignPodsInState:
    def test_a_castden_named_pod_this_store_never_recorded_is_listed(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        intent = store.intents(store.latest_run()["id"])[0]
        provider.pod.return_value = {"id": "owned-pod", "name": intent["resource_name"], "status": "RUNNING",
                                     "image": _target()["image"],
                                     "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}
        provider.pods.return_value = [{"id": "foreign-pod", "name": "castden-lingering", "costPerHr": 0.4},
                                      {"id": "unrelated", "name": "other-app", "costPerHr": 0.1}]
        result = managed_control.state(settings)
        assert result["foreign"] == [{"id": "foreign-pod", "name": "castden-lingering", "hourly": 0.4}]

    def test_a_pod_this_store_created_is_never_called_foreign(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch)
        _seed(store)
        intent = store.intents(store.latest_run()["id"])[0]
        provider.pod.return_value = {"id": "owned-pod", "name": intent["resource_name"], "status": "RUNNING",
                                     "image": _target()["image"],
                                     "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}
        provider.pods.return_value = [{"id": "owned-pod", "name": intent["resource_name"], "costPerHr": 1.09}]
        result = managed_control.state(settings)
        assert result["foreign"] == []

class TestVolumeFieldInState:
    def test_the_disk_is_reported_with_no_compute_at_all(self, tmp_path, monkeypatch):
        store, provider, settings = _control(tmp_path, monkeypatch, settings_extra={"volume_id": "vol1"})
        provider.volume.return_value = {"id": "vol1", "size": 50, "dataCenter": "REGION-A"}

        store.start_run()
        result = managed_control.state(settings)
        assert result["volume"] == {"id": "vol1", "size_gb": 50, "data_center": "REGION-A", "monthly_usd": 3.5}

    def test_no_volume_recorded_reports_none(self, tmp_path, monkeypatch):
        store, _provider, settings = _control(tmp_path, monkeypatch)
        store.start_run()
        result = managed_control.state(settings)
        assert result["volume"] is None

class TestKeepAliveSnapshotInState:
    def _live_renderer(self, tmp_path, monkeypatch, *, agent_token=None):
        store, provider, settings = _control(
            tmp_path, monkeypatch, settings_extra=({"agent_token": agent_token} if agent_token else {}))
        _seed(store)
        intent = store.intents(store.latest_run()["id"])[0]
        provider.pod.return_value = {"id": "owned-pod", "name": intent["resource_name"], "status": "RUNNING",
                                     "image": _target()["image"],
                                     "mounts": {"network": [{"volumeId": "owned-volume", "path": "/workspace"}]}}
        return store, provider, settings

    def test_no_agent_token_never_attempts_a_request(self, tmp_path, monkeypatch):
        _store, _provider, settings = self._live_renderer(tmp_path, monkeypatch)

        class Forbidden:
            def __init__(self, *_a, **_k):
                raise AssertionError("state() reached the agent with no recorded token")
        monkeypatch.setattr(managed_control, "Agent", Forbidden)
        result = managed_control.state(settings)
        assert result["asked"] and result["idle_release_at"] is None

    def test_a_reachable_agent_supplies_the_idle_deadline(self, tmp_path, monkeypatch):
        _store, _provider, settings = self._live_renderer(tmp_path, monkeypatch, agent_token="a" * 40)

        class FakeAgent:
            def __init__(self, pod_id, token, **_kwargs):
                assert pod_id == "owned-pod" and token == "a" * 40
            def request(self, method, path, *_a, **_k):
                assert (method, path) == ("GET", "/v1/status")
                return {"lease": {"idle_deadline_at": 4242.0, "deadline_at": 5555.0}}
        monkeypatch.setattr(managed_control, "Agent", FakeAgent)
        result = managed_control.state(settings)
        assert result["idle_release_at"] == 4242.0
        assert result["deadline_at"] == 5555.0

    def test_an_unreachable_agent_leaves_the_read_otherwise_intact(self, tmp_path, monkeypatch):
        _store, _provider, settings = self._live_renderer(tmp_path, monkeypatch, agent_token="a" * 40)

        class BrokenAgent:
            def __init__(self, *_a, **_k): ...
            def request(self, *_a, **_k):
                raise TimeoutError("synthetic timeout")
        monkeypatch.setattr(managed_control, "Agent", BrokenAgent)
        result = managed_control.state(settings)
        assert result["asked"] and result["pod_id"] == "owned-pod"
        assert result["idle_release_at"] is None

class TestErrorTextSurfacing:
    def test_disk_check_surfaces_an_installation_error_verbatim(self, monkeypatch):
        def fail(_settings):
            raise InstallationError("This data folder belongs to another RunPod account.")
        monkeypatch.setattr(managed_preflight, "_plan", fail)
        report = managed_preflight.disk_check({})
        assert report.rows[0].summary == "This data folder belongs to another RunPod account."

    def test_disk_check_surfaces_a_provider_error_verbatim(self, monkeypatch):
        def fail(_settings):
            raise ProviderError("forbidden", "This RunPod key does not have access to that operation.", status=403)
        monkeypatch.setattr(managed_preflight, "_plan", fail)
        report = managed_preflight.disk_check({})
        assert "does not have access" in report.rows[0].summary

    def test_machine_check_surfaces_an_installation_error_verbatim(self, monkeypatch):
        def fail(_settings):
            raise InstallationError("The saved installation belongs to a different RunPod account.")
        monkeypatch.setattr(managed_preflight, "_plan", fail)
        report = managed_preflight.machine_check({})
        assert "different RunPod account" in report.rows[0].summary

    def test_an_unexpected_exception_still_keeps_the_generic_sentence(self, monkeypatch):
        def fail(_settings):
            raise KeyError("private-internal-detail")
        monkeypatch.setattr(managed_preflight, "_plan", fail)
        for report in (managed_preflight.disk_check({}), managed_preflight.machine_check({})):
            assert "private-internal-detail" not in str(report)
            assert "could not be verified" in report.rows[0].summary.lower()

class TestRearm:
    def test_an_uninitialized_store_reports_zero_and_never_raises(self, tmp_path):
        assert managed_control.rearm({"FARM_DATA": str(tmp_path)}) == 0

    def test_it_counts_and_re_arms_every_active_run(self, tmp_path):
        store = ManagedStore.initialize(tmp_path)
        store.start_run(kind="setup")
        store.start_run(kind="module:extra")
        assert managed_control.rearm({"FARM_DATA": str(tmp_path)}) == 2

class TestManagedWalkBuildsItsStoreFromSettings:
    def test_data_directory_is_read_from_settings_not_the_process_environment(self, tmp_path, monkeypatch):
        from installer import runtime

        calls = []
        real = runtime.data_directory

        def spy(settings):
            calls.append(dict(settings))
            return real(settings)
        monkeypatch.setattr(runtime, "data_directory", spy)
        monkeypatch.setenv("FARM_DATA", str(tmp_path / "wrong-env-directory"))
        settings = {"FARM_DATA": str(tmp_path / "right-settings-directory"), "RUNPOD_API_KEY": "test-key"}
        provider = Mock()
        provider.account.return_value = {"id": "account1"}
        installer, _publish = managed_walk._installer(settings, Mock(), limit=3, provider=provider)
        assert calls == [settings]
        assert installer.store.directory.parent == Path(settings["FARM_DATA"]).resolve()

class TestAcknowledgeForeignThreading:
    def _seams(self, monkeypatch, captured):
        from installer.managed.orchestrator import Installer

        def fake_install(self, **kwargs):
            captured.update(kwargs)
            return {"COMFY_URL": "", "COMFY_TOKEN": "", "volume_id": ""}
        monkeypatch.setattr(Installer, "install", fake_install)
        provider = Mock()
        provider.account.return_value = {"id": "account1"}
        store = Mock()
        store.read_settings.return_value = {"account_id": "account1"}
        return provider, store

    def test_run_forwards_it(self, monkeypatch):
        captured = {}
        provider, store = self._seams(monkeypatch, captured)

        class Held:
            def say(self, *_a): ...
            def finished_step(self): ...
        managed_walk.run({"RUNPOD_API_KEY": "test-key"}, Held(),
                         provider=provider, store=store, acknowledge_foreign=["foreign-vol"])
        assert captured["acknowledge_foreign"] == ["foreign-vol"]
        assert captured["keep_running"] is True

    def test_stock_forwards_it(self, monkeypatch):
        captured = {}
        provider, store = self._seams(monkeypatch, captured)

        class Held:
            def say(self, *_a): ...
            def finished_step(self): ...
        managed_walk.stock({"RUNPOD_API_KEY": "test-key"}, Held(),
                           provider=provider, store=store, acknowledge_foreign=["foreign-vol"])
        assert captured["acknowledge_foreign"] == ["foreign-vol"]
        assert captured["stop_after"] == "models"

class TestAFullDiskIsNotFilledAgain:
    def _stock(self, monkeypatch, *, recorded, volume_id):
        from farm.runpod import managed_preflight
        from installer.managed.orchestrator import Installer
        rented = []
        monkeypatch.setattr(Installer, "install", lambda self, **kwargs: rented.append(kwargs))
        monkeypatch.setattr(managed_preflight, "_models_recorded", lambda *a: recorded)
        provider = Mock()
        provider.account.return_value = {"id": "account1"}
        store = Mock()
        store.read_settings.return_value = {"account_id": "account1", "volume_id": volume_id}

        class Held:
            def say(self, *_a): ...
            def finished_step(self): ...
        assert managed_walk.stock({"RUNPOD_API_KEY": "test-key"}, Held(), provider=provider, store=store) == {}
        return rented

    def test_a_disk_with_its_files_rents_no_download_machine(self, monkeypatch):
        assert self._stock(monkeypatch, recorded=True, volume_id="vol1") == []

    def test_a_disk_without_its_files_is_filled(self, monkeypatch):
        assert self._stock(monkeypatch, recorded=False, volume_id="vol1")[0]["stop_after"] == "models"

    def test_no_disk_is_filled(self, monkeypatch):
        assert self._stock(monkeypatch, recorded=True, volume_id="")[0]["stop_after"] == "models"

class TestSimulateStockCarriesTheSimulatedFlag:
    def test_stock_reports_simulated_true(self, monkeypatch):
        class Held:
            def say(self, *_a): ...
            def allow(self, *_a): ...
            def detail(self, **_k): ...
            def finished_step(self): ...
        monkeypatch.setattr(simulate, "_sleep", lambda *_a: None)
        result = simulate.stock({"CASTDEN_SIMULATE_SPEED": "60"}, Held())
        assert result == {"simulated": True}


class TestMachineAnswers:
    """A stopped machine and a machine whose renderer is still loading are told apart by asking its agent."""

    @pytest.fixture(autouse=True)
    def no_recent_lease(self, monkeypatch):
        monkeypatch.setattr(managed_control, "_lease_accepted_at", None)

    def test_no_recorded_machine_answers_no_without_a_request(self, tmp_path, monkeypatch):
        _store, _provider, settings = _control(tmp_path, monkeypatch)

        def forbidden(_request):
            raise AssertionError("asked a machine that is not recorded")
        assert managed_control.machine_answers(settings, transport=httpx.MockTransport(forbidden)) is False

    @pytest.mark.parametrize("code, answers", [(200, True), (502, False), (404, False)])
    def test_the_recorded_agent_is_asked(self, tmp_path, monkeypatch, code, answers):
        _store, _provider, settings = _control(
            tmp_path, monkeypatch,
            settings_extra={"agent_url": "https://owned-pod-19124.proxy.runpod.net", "agent_token": "a" * 40})
        seen = []

        def handler(request):
            seen.append((str(request.url), request.headers.get("authorization")))
            return httpx.Response(code, json={})
        assert managed_control.machine_answers(settings, transport=httpx.MockTransport(handler)) is answers
        assert seen == [("https://owned-pod-19124.proxy.runpod.net/v1/status", "Bearer " + "a" * 40)]

    def test_an_unreachable_agent_is_a_stopped_machine(self, tmp_path, monkeypatch):
        _store, _provider, settings = _control(
            tmp_path, monkeypatch,
            settings_extra={"agent_url": "https://owned-pod-19124.proxy.runpod.net", "agent_token": "a" * 40})

        def unreachable(request):
            raise httpx.ConnectError("gone", request=request)
        assert managed_control.machine_answers(settings, transport=httpx.MockTransport(unreachable)) is False
