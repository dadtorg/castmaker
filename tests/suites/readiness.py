""""""
from __future__ import annotations

import asyncio
import json
import os
import stat
import threading
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server import readiness, readiness_routes
from server.app import ApiError, envelope
from server.readiness import ACCOUNT_URL, MODEL_URL, ConfigurationConflict, ReadinessError, ReadinessService

CONFIG = {"renderer_mode": "local", "comfy_url": "http://renderer.test:8188",
          "comfy_token": "comfy-secret-fixture", "deepinfra_api_key": "writer-secret-fixture",
          "deepinfra_model": "deepseek/deepseek-v4.1-flash-1017"}

ROUTE_MODELS = ["deepseek/deepseek-v4.1-flash-1017", "openai/gpt-6-luna"]

def component(snapshot, identifier):
    return next(entry for entry in snapshot["components"] if entry["id"] == identifier)

def response(request):
    if str(request.url) == ACCOUNT_URL:
        return httpx.Response(200, json={"data": {"limit_remaining": None, "usage": 0}})
    if str(request.url) == MODEL_URL:
        return httpx.Response(200, json={"data": [{"id": name, "architecture": {"output_modalities": ["text"]}}
                                                  for name in ("studio/OtherModel", *ROUTE_MODELS)]})
    if request.url.path == "/system_stats":
        return httpx.Response(200, json={"system": {"os": "test"}, "devices": []})
    if request.url.path == "/object_info":
        return httpx.Response(200, json={"KSampler": {"input": {"required": {}}}})
    raise AssertionError(f"Unexpected request: {request.method} {request.url}")

@pytest.fixture
def service(tmp_path):
    return ReadinessService(tmp_path / "data", transport=httpx.MockTransport(response))

def test_get_is_disk_only_and_does_not_create_storage(service):
    def no_network(request):
        raise AssertionError("GET must never probe")
    service.transport = httpx.MockTransport(no_network)
    snapshot = service.snapshot()
    assert snapshot["stage"] == "setup"
    assert len(snapshot["components"]) == 3
    assert snapshot["renderer_mode"] == ""
    assert not service.store.data_root.exists()

def test_checks_only_call_bounded_read_endpoints_and_keep_rpg_separate(service):
    calls = []
    def record(request):
        calls.append(request)
        return response(request)
    service.transport = httpx.MockTransport(record)
    service.configure(CONFIG)
    snapshot = service.check()
    assert all(entry["status"] == "ready" for entry in snapshot["components"])
    assert snapshot["stage"] == "rpg"
    assert snapshot["module"]["status"] == "unavailable"
    assert snapshot["available_models"] == ROUTE_MODELS
    assert {str(call.url) for call in calls} == {
        "http://renderer.test:8188/system_stats", "http://renderer.test:8188/object_info", ACCOUNT_URL, MODEL_URL}
    assert all(call.method == "GET" for call in calls)
    assert all(call.extensions["timeout"]["read"] == 5 for call in calls)
    assert "Generation has not been tested" in component(snapshot, "writer")["message"]

def test_secret_storage_and_responses_are_private(service):
    snapshot = service.configure(CONFIG)
    snapshot = service.check()
    assert snapshot["configuration"]["comfy_token_set"] is True
    assert snapshot["configuration"]["deepinfra_api_key_set"] is True
    state = (service.store.directory / "state.json").read_text()
    for secret in (CONFIG["comfy_token"], CONFIG["deepinfra_api_key"]):
        assert secret not in json.dumps(snapshot)
        assert secret not in state
        assert secret in (service.store.directory / "config.json").read_text()
    if os.name != "nt":
        assert stat.S_IMODE((service.store.directory / "config.json").stat().st_mode) == 0o600
        assert stat.S_IMODE(service.store.directory.stat().st_mode) == 0o700

def test_reopen_keeps_settings_and_expires_previous_verification(service):
    service.configure(CONFIG)
    original = service.check()
    reopened = ReadinessService(service.store.data_root)
    snapshot = reopened.snapshot()
    assert snapshot["configuration"]["comfy_url"] == CONFIG["comfy_url"]
    assert component(snapshot, "renderer")["status"] == "needs_attention"
    assert component(snapshot, "renderer")["last_success_at"] == component(original, "renderer")["last_success_at"]
    assert snapshot["stage"] == "setup"

def test_expiry_is_derived_without_writing_on_read(service):
    tick = [1_800_000_000.0]
    service.clock = lambda: tick[0]
    service.configure(CONFIG)
    service.check()
    before = (service.store.directory / "state.json").read_bytes()
    tick[0] += readiness.VERIFY_SECONDS + 1
    assert component(service.snapshot(), "renderer")["code"] == "verification_expired"
    assert (service.store.directory / "state.json").read_bytes() == before

def test_a_recent_success_stays_good_only_through_the_grace(service):
    tick = [1_800_000_000.0]
    service.clock = lambda: tick[0]
    service.configure(CONFIG)
    assert not service.recently_verified(("renderer",))
    service.check()
    tick[0] += readiness.VERIFY_SECONDS + 1
    assert service.recently_verified(("renderer", "writer"))
    tick[0] += readiness.RECHECK_GRACE_SECONDS
    assert not service.recently_verified(("renderer",))

def test_a_failed_recheck_ends_the_grace_at_once(service):
    tick = [1_800_000_000.0]
    service.clock = lambda: tick[0]
    service.configure(CONFIG)
    service.check()
    tick[0] += readiness.VERIFY_SECONDS + 1
    def down(request):
        raise httpx.ConnectError("down")
    service.transport = httpx.MockTransport(down)
    service.check("renderer")
    assert not service.recently_verified(("renderer",))

def test_changed_settings_end_the_grace(service):
    tick = [1_800_000_000.0]
    service.clock = lambda: tick[0]
    service.configure(CONFIG)
    service.check()
    service.configure({**CONFIG, "comfy_url": "http://other.test:8188"})
    assert not service.recently_verified(("renderer",))

def test_disconnect_preserves_last_success_and_reconnect_recovers(service):
    service.configure(CONFIG)
    before = service.check()
    def disconnected(request):
        raise httpx.ConnectError("Network error with secret fixture", request=request)
    service.transport = httpx.MockTransport(disconnected)
    snapshot = service.check("renderer")
    failed = component(snapshot, "renderer")
    assert failed["status"] == "unavailable"
    assert failed["last_success_at"] == component(before, "renderer")["last_success_at"]
    assert failed["action"] == "reconnect"
    assert component(snapshot, "writer")["status"] == "ready"
    service.transport = httpx.MockTransport(response)
    assert component(service.check("renderer"), "renderer")["status"] == "ready"

@pytest.mark.parametrize("code,expected", [(401, "needs_attention"), (403, "needs_attention"),
                                           (429, "unavailable"), (503, "unavailable"), (404, "needs_attention")])
def test_http_failures_are_recoverable_and_do_not_echo_response(service, code, expected):
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(lambda request: httpx.Response(code, text=CONFIG["deepinfra_api_key"]))
    snapshot = service.check("writer")
    assert component(snapshot, "writer")["status"] == expected
    assert CONFIG["deepinfra_api_key"] not in json.dumps(snapshot)

def test_public_catalog_cannot_validate_rejected_credentials(service):
    calls = []
    def account_refused(request):
        calls.append(str(request.url))
        return httpx.Response(401) if str(request.url) == ACCOUNT_URL else response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(account_refused)
    assert component(service.check("writer"), "writer")["code"] == "credentials_rejected"
    assert calls == [ACCOUNT_URL]

def test_account_without_request_capacity_needs_attention(service):
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"data": {"limit_remaining": 0, "usage": 5}}))
    assert component(service.check("writer"), "writer")["code"] == "writer_account_limited"

def test_credentials_cannot_be_saved_in_public_fields(service):
    with pytest.raises(ReadinessError):
        service.configure({**CONFIG, "deepinfra_model": CONFIG["deepinfra_api_key"]})

def test_catalog_cannot_echo_credentials_into_observation_storage(service):
    def echo_catalog(request):
        if str(request.url) == MODEL_URL:
            return httpx.Response(200, json={"data": [{"id": CONFIG["deepinfra_api_key"], "architecture": {"output_modalities": ["text"]}}]})
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(echo_catalog)
    snapshot = service.check("writer")
    assert not snapshot["available_models"]
    assert CONFIG["deepinfra_api_key"] not in (service.store.directory / "state.json").read_text()

def test_the_writing_models_are_built_in_and_checked_without_generation(service):
    service.configure({**CONFIG, "deepinfra_model": ""})
    snapshot = service.check("writer")
    assert snapshot["available_models"] == ROUTE_MODELS
    assert component(snapshot, "writer")["code"] == "writer_connected"
    service.configure({"deepinfra_model": "studio/OtherModel"})
    snapshot = service.check("writer")
    assert component(snapshot, "writer")["code"] == "writer_model_not_routed"
    assert "deepseek/deepseek-v4.1-flash-1017 and openai/gpt-6-luna" in component(snapshot, "writer")["message"]

@pytest.mark.parametrize("missing", ROUTE_MODELS)
def test_both_writing_models_must_be_listed(service, missing):
    def without(request):
        if str(request.url) == MODEL_URL:
            return httpx.Response(200, json={"data": [{"id": name, "architecture": {"output_modalities": ["text"]}}
                                                      for name in ROUTE_MODELS if name != missing]})
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(without)
    snapshot = service.check("writer")
    assert component(snapshot, "writer")["code"] == "writer_model_unavailable"
    assert missing in component(snapshot, "writer")["message"]
    assert snapshot["available_models"] == [name for name in ROUTE_MODELS if name != missing]

def test_prompt_options_only_include_the_route_models_that_write_text(service):
    catalog = [{"id": "studio/ImageModel", "architecture": {"output_modalities": ["image"]}},
               {"id": "studio/PromptModel", "architecture": {"output_modalities": ["text"]}},
               {"id": "deepseek/deepseek-v4.1-flash-1017", "architecture": {"output_modalities": ["text"]}},
               {"id": "openai/gpt-6-luna", "architecture": {"output_modalities": ["text"]}}]
    def mixed(request):
        return httpx.Response(200, json={"data": catalog}) if str(request.url) == MODEL_URL else response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(mixed)
    snapshot = service.check("writer")
    assert snapshot["available_models"] == ROUTE_MODELS
    assert component(snapshot, "writer")["status"] == "ready"
    for outputs in (["image"], ["embeddings"], None):
        catalog[-1] = {"id": "openai/gpt-6-luna", **({"architecture": {"output_modalities": outputs}} if outputs else {})}
        snapshot = service.check("writer")
        assert component(snapshot, "writer")["code"] == "writer_model_unavailable"
        assert snapshot["available_models"] == ["deepseek/deepseek-v4.1-flash-1017"]

@pytest.mark.parametrize("metadata", [None, [], "text", {}, {"output_modalities": "text"},
                                       {"output_modalities": {"text": True}}, {"output_modalities": ["text", None]},
                                       {"output_modalities": ["Text"]}, {"output_modalities": []}])
def test_unknown_or_malformed_model_capabilities_are_not_prompt_ready(service, metadata):
    def unknown(request):
        if str(request.url) == MODEL_URL:
            return httpx.Response(200, json={"data": [{"id": CONFIG["deepinfra_model"], "architecture": metadata}]})
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(unknown)
    snapshot = service.check("writer")
    assert snapshot["available_models"] == []
    assert component(snapshot, "writer")["code"] == "writer_model_unavailable"

def test_unconfigured_services_make_no_network_calls(service):
    def unexpected(request):
        raise AssertionError("No settings must mean no provider calls")
    service.transport = httpx.MockTransport(unexpected)
    snapshot = service.check()
    assert component(snapshot, "renderer")["status"] == "unconfigured"
    assert component(snapshot, "writer")["status"] == "unconfigured"
    assert component(snapshot, "runtime")["status"] == "ready"

def test_saved_progress_resumes_rpg_when_writer_is_unconfigured(service):
    service.configure({"renderer_mode": "local", "comfy_url": CONFIG["comfy_url"]})
    service.check()
    snapshot = service.snapshot()
    assert component(snapshot, "runtime")["status"] == "ready"
    assert component(snapshot, "renderer")["status"] == "ready"
    assert component(snapshot, "writer")["status"] == "unconfigured"
    assert snapshot["stage"] == "rpg"

def test_saved_progress_resumes_rpg_when_writer_is_unavailable(service):
    def writer_offline(request):
        if str(request.url) == ACCOUNT_URL:
            raise httpx.ConnectError("temporarily offline", request=request)
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(writer_offline)
    service.check()
    snapshot = service.snapshot()
    assert component(snapshot, "writer")["status"] == "unavailable"
    assert snapshot["stage"] == "rpg"

def test_expired_prerequisites_return_to_earliest_unverified_stage(service):
    tick = [1_800_000_000.0]
    service.clock = lambda: tick[0]
    service.configure(CONFIG)
    service.module_probe = lambda: {"status": "ready", "code": "rpg_verified", "message": "RPG is installed."}
    assert service.check()["stage"] == "studio"
    tick[0] += readiness.VERIFY_SECONDS + 1
    assert service.snapshot()["stage"] == "setup"
    assert service.check("runtime")["stage"] == "rendering"
    assert service.check("renderer")["stage"] == "rpg"
    assert service.check("writer")["stage"] == "studio"

def test_runpod_does_not_provision_or_report_ready_without_instance(service):
    service.configure({"renderer_mode": "runpod"})
    entry = component(service.check("renderer"), "renderer")
    assert entry["code"] == "renderer_address_required"
    assert "Managed installation is not available yet" in entry["message"]

@pytest.mark.parametrize("payload", [
    {"renderer_mode": "other"}, {"deepinfra_url": "https://elsewhere.test"},
    {"runpod_api_key": "unsupported"}, {"comfy_url": "file:///etc/passwd"},
    {"comfy_url": "https://name:secret@render.test"}, {"comfy_url": "http://render.test?token=secret"},
    {"comfy_url": "https://render.test/#secret"}, {"comfy_token": "secret\r\nInjected: true"},
    {"comfy_url": "https://render.test:invalid"}, {"comfy_token": 42},
    {"renderer_mode": "runpod", "comfy_url": "http://remote.test"}, {},
])
def test_invalid_configuration_is_rejected_without_saving(service, payload):
    with pytest.raises(ReadinessError):
        service.configure(payload)
    assert not (service.store.directory / "config.json").exists()

def test_redirects_are_never_followed_with_credentials(service):
    calls = []
    def redirected(request):
        calls.append(str(request.url))
        return httpx.Response(302, headers={"Location": "https://elsewhere.test/collect"})
    service.transport = httpx.MockTransport(redirected)
    service.configure(CONFIG)
    assert component(service.check("writer"), "writer")["status"] == "needs_attention"
    assert calls == [ACCOUNT_URL]

def test_total_network_timeout_is_bounded(service, monkeypatch):
    async def slow(request):
        await asyncio.sleep(1)
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(slow)
    monkeypatch.setattr(readiness, "CHECK_TIMEOUT", 0.01)
    assert component(service.check("renderer"), "renderer")["code"] == "connection_timeout"

def test_damaged_state_is_preserved_and_repaired_on_explicit_check(service):
    service.configure(CONFIG)
    path = service.store.directory / "state.json"
    path.write_text("broken state")
    snapshot = service.snapshot()
    assert snapshot["issues"][0]["code"] == "progress_damaged_file"
    assert path.read_text() == "broken state"
    assert not list(path.parent.glob("*.damaged-*"))
    snapshot = service.check()
    assert not snapshot["issues"]
    backups = list(path.parent.glob("state.json.damaged-*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "broken state"

def test_damaged_config_requires_reentry_and_original_is_preserved(service):
    service.configure(CONFIG)
    path = service.store.directory / "config.json"
    path.write_text("broken settings")
    snapshot = service.check()
    assert snapshot["issues"][0]["code"] == "settings_damaged_file"
    assert path.read_text() == "broken settings"
    snapshot = service.configure(CONFIG)
    assert snapshot["issues"] == []
    backups = list(path.parent.glob("config.json.damaged-*"))
    assert len(backups) == 1
    assert backups[0].read_text() == "broken settings"
    if os.name != "nt":
        assert stat.S_IMODE(backups[0].stat().st_mode) == 0o600

def test_malformed_valid_json_is_repairable(service):
    service.configure(CONFIG)
    path = service.store.directory / "state.json"
    path.write_text(json.dumps({"schema": 1, "revision": 5, "components": {}}))
    assert service.snapshot()["issues"]
    assert service.check()["issues"] == []

def test_new_configuration_cannot_be_overwritten_by_an_old_check(service):
    started, release = threading.Event(), threading.Event()
    def pending(request):
        started.set()
        assert release.wait(3)
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(pending)
    answers = []
    thread = threading.Thread(target=lambda: answers.append(service.check("renderer")))
    thread.start()
    assert started.wait(3)
    assert component(service.snapshot(), "renderer")["status"] == "checking"
    saved = service.configure({"comfy_url": "http://new-renderer.test:8188"})
    release.set()
    thread.join(3)
    assert not thread.is_alive()
    latest = service.snapshot()
    assert latest["configuration"]["comfy_url"] == "http://new-renderer.test:8188"
    assert component(latest, "renderer")["status"] == "needs_attention"
    assert latest["revision"] == saved["revision"]

def test_interrupted_check_resumes_without_losing_settings(service):
    service.configure(CONFIG)
    path = service.store.directory / "state.json"
    saved = json.loads(path.read_text())
    saved["components"]["renderer"].update(status="checking", operation="stopped-process")
    path.write_text(json.dumps(saved))
    assert component(service.snapshot(), "renderer")["code"] == "check_interrupted"
    assert component(service.check("renderer"), "renderer")["status"] == "ready"

def test_configure_preserves_unspecified_credentials_and_other_services(service):
    service.configure(CONFIG)
    service.check()
    snapshot = service.configure({"deepinfra_model": "studio/SecondModel"})
    assert snapshot["configuration"]["comfy_token_set"] is True
    assert snapshot["configuration"]["deepinfra_api_key_set"] is True
    assert component(snapshot, "renderer")["status"] == "ready"
    assert component(snapshot, "writer")["code"] == "configuration_changed"

@pytest.mark.parametrize("new_url", ["http://another.test:8188", "https://renderer.test:8188", "http://renderer.test:8190", ""])
def test_changed_renderer_origin_clears_old_token_without_sending_it(service, new_url):
    service.configure(CONFIG)
    snapshot = service.configure({"comfy_url": new_url})
    assert snapshot["configuration"]["comfy_token_set"] is False
    assert "previous connection token was cleared" in component(snapshot, "renderer")["message"]
    calls = []
    def record(request):
        calls.append(request)
        return response(request)
    service.transport = httpx.MockTransport(record)
    service.check("renderer")
    assert all("authorization" not in request.headers for request in calls)

def test_explicitly_supplied_token_can_be_used_for_a_new_renderer_origin(service):
    service.configure(CONFIG)
    snapshot = service.configure({"comfy_url": "http://new.test:8188", "comfy_token": "new-connection-token"})
    assert snapshot["configuration"]["comfy_token_set"] is True
    assert "new-connection-token" in (service.store.directory / "config.json").read_text()
    assert CONFIG["comfy_token"] not in (service.store.directory / "config.json").read_text()

def test_same_renderer_origin_retains_token_for_path_changes(service):
    service.configure(CONFIG)
    snapshot = service.configure({"comfy_url": "http://renderer.test:8188/comfy"})
    assert snapshot["configuration"]["comfy_token_set"] is True

def test_configuration_revision_is_independent_of_observation_checks(service):
    assert service.snapshot()["configuration_revision"] == 0
    saved = service.configure({**CONFIG, "expected_revision": 0})
    checked = service.check()
    assert saved["configuration_revision"] == checked["configuration_revision"] == 1
    assert saved["revision"] < checked["revision"]
    updated = service.configure({"deepinfra_model": "studio/SecondModel", "expected_revision": 1})
    assert updated["configuration_revision"] == 2

def test_stale_edit_cannot_overwrite_settings_or_send_a_draft_token_to_a_new_origin(service):
    first = service.configure(CONFIG)
    service.configure({"comfy_url": "http://different-renderer.test:8188",
                       "expected_revision": first["configuration_revision"]})
    files_before = {path.name: path.read_bytes() for path in service.store.directory.glob("*.json")}
    with pytest.raises(ConfigurationConflict) as caught:
        service.configure({"comfy_url": CONFIG["comfy_url"], "comfy_token": "unsaved-draft-token",
                           "expected_revision": first["configuration_revision"]})
    assert caught.value.revision == 2
    files_after = {path.name: path.read_bytes() for path in service.store.directory.glob("*.json")}
    assert files_before == files_after
    assert "unsaved-draft-token" not in json.dumps(service.snapshot())

@pytest.mark.parametrize("revision", [None, True, -1, 1.1, "1"])
def test_invalid_expected_revision_is_rejected(service, revision):
    with pytest.raises(ReadinessError):
        service.configure({**CONFIG, "expected_revision": revision})
    assert not (service.store.directory / "config.json").exists()

def test_runtime_missing_dependency_has_a_repair_action(service, monkeypatch):
    def missing(name):
        raise ImportError("dependency unavailable")
    monkeypatch.setattr(readiness.importlib, "import_module", missing)
    entry = component(service.check("runtime"), "runtime")
    assert entry["code"] == "dependency_missing"
    assert entry["action"] == "run_setup"

def test_broken_dependency_import_is_recoverable(service, monkeypatch):
    def broken(name):
        raise RuntimeError("incompatible binary dependency")
    monkeypatch.setattr(readiness.importlib, "import_module", broken)
    assert component(service.check("runtime"), "runtime")["code"] == "dependency_missing"

def test_module_is_required_for_studio_and_probe_failure_is_gentle(service):
    service.configure(CONFIG)
    service.module_probe = lambda: {"status": "ready", "code": "rpg_verified", "message": "RPG is installed."}
    assert service.check()["stage"] == "studio"
    service.module_probe = lambda: {"status": "unavailable", "code": "asset_missing", "message": "RPG needs repair."}
    assert service.snapshot()["stage"] == "rpg"
    def broken():
        raise ValueError("corrupt manifest")
    service.module_probe = broken
    assert service.snapshot()["module"]["code"] == "module_check_failed"

def test_api_rejects_unexpected_fields_and_returns_connection_failures_as_state(service, monkeypatch):
    app = FastAPI()
    app.include_router(readiness_routes.router, prefix="/api")
    @app.exception_handler(ApiError)
    async def error(request, exc):
        from fastapi.responses import JSONResponse
        return JSONResponse(envelope(exc.code, exc.message, exc.detail), status_code=exc.status)
    monkeypatch.setattr(readiness_routes, "get_service", lambda: service)
    client = TestClient(app)
    assert client.get("/api/readiness").status_code == 200
    assert client.post("/api/readiness/configure", json=CONFIG).status_code == 200
    assert client.post("/api/readiness/check", json={"component": "all"}).json()["stage"] == "rpg"
    assert client.post("/api/readiness/check", json={"component": "all", "install": True}).status_code == 422
    assert client.post("/api/readiness/check", json={"component": "other"}).status_code == 422
    assert client.post("/api/readiness/configure", json={"deepinfra_url": "https://elsewhere.test"}).status_code == 422
    assert client.post("/api/readiness/reconnect", json={"component": "renderer"}).status_code == 200
    conflicting = client.post("/api/readiness/configure", json={"comfy_token": "unsaved-secret", "expected_revision": 0})
    assert conflicting.status_code == 409
    assert conflicting.json()["error"]["code"] == "conflict"
    assert conflicting.json()["error"]["detail"] == {"configuration_revision": 1}
    assert "unsaved-secret" not in conflicting.text

class _Chunks(httpx.AsyncByteStream):
    def __init__(self, data: bytes) -> None:
        self.data = data

    async def __aiter__(self):
        for start in range(0, len(self.data), 65536):
            yield self.data[start:start + 65536]

def _catalog(megabytes: float) -> bytes:
    names = ["x" * 98] * int(megabytes * 10_000)
    return json.dumps({"KSampler": {"input": {"required": {}}},
                       "LoraLoader": {"input": {"required": {"lora_name": [names]}}}}).encode()

def test_a_node_catalog_of_many_custom_nodes_is_read(service):
    catalog = _catalog(9.4)
    assert len(catalog) > 9_000_000
    def reply(request):
        if request.url.path == "/object_info":
            return httpx.Response(200, content=catalog, headers={"content-type": "application/json"})
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(reply)
    assert component(service.check("renderer"), "renderer")["status"] == "ready"

@pytest.mark.parametrize("declared", [True, False])
def test_a_node_catalog_past_the_bound_says_so(service, monkeypatch, declared):
    monkeypatch.setattr(readiness, "MAX_RESPONSE_BYTES", 1_000_000)
    catalog = _catalog(2.5)
    def reply(request):
        if request.url.path == "/object_info":
            return httpx.Response(200, content=catalog) if declared else httpx.Response(200, stream=_Chunks(catalog))
        return response(request)
    service.configure(CONFIG)
    service.transport = httpx.MockTransport(reply)
    renderer = component(service.check("renderer"), "renderer")
    assert (renderer["status"], renderer["code"], renderer["action"]) == ("needs_attention", "response_too_large", "reconnect")
    assert renderer["message"].startswith("ComfyUI's node list is 3 MB." if declared else "ComfyUI's node list is larger than 1 MB")
    assert "custom node packs" in renderer["message"]
    assert service.settled["renderer"] == {key: renderer[key] for key in ("status", "code", "message")}
