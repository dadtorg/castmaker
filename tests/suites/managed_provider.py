""""""
from __future__ import annotations

import json
import socket

import httpx
import pytest

from installer.managed.provider import MAX_RESPONSE_BYTES, ProviderError, RunPod

KEY = "fixture-provider-key-never-print"
GPU = "NVIDIA Fixture GPU"

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("Provider fixtures must not use the network")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)

def client(handler):
    requests = []
    def respond(request):
        requests.append(request)
        return handler(request)
    return RunPod(KEY, transport=httpx.MockTransport(respond)), requests

def test_account_is_a_minimal_authenticated_read():
    provider, requests = client(lambda _: httpx.Response(200, json={"data": {"myself": {"id": "account1", "clientBalance": 18.64}}}))
    assert provider.account() == {"id": "account1", "balance": 18.64}
    assert len(requests) == 1
    assert requests[0].url == "https://api.runpod.io/graphql"
    assert requests[0].headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(requests[0].content) == {"query": "query { myself { id clientBalance } }"}
    assert KEY not in repr(provider)

@pytest.mark.parametrize("answer", [{}, {"errors": [{"message": KEY}]}, {"data": {"myself": {"id": "account", "clientBalance": None}}}, {"data": {"myself": {"id": "account", "clientBalance": True}}}])
def test_missing_balance_never_becomes_zero(answer):
    provider, _ = client(lambda _: httpx.Response(200, json=answer))
    with pytest.raises(ProviderError) as error:
        provider.balance()
    assert not error.value.ambiguous
    assert KEY not in str(error.value)

@pytest.mark.parametrize("status", [301, 307, 400, 401, 403, 404, 408, 409, 422, 429, 500, 503])
def test_mutation_errors_are_redacted_and_never_retried(status):
    provider, requests = client(lambda _: httpx.Response(status, text=KEY, headers={"Location": f"https://elsewhere.invalid/{KEY}"}))
    with pytest.raises(ProviderError) as error:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert len(requests) == 1
    assert KEY not in str(error.value)
    assert error.value.status == status
    assert error.value.ambiguous is (status >= 500 or status == 408 or 300 <= status < 400)

def test_transport_loss_after_dispatch_has_unknown_outcome():
    def answer(request):
        raise httpx.ReadTimeout(KEY, request=request)
    provider, requests = client(answer)
    with pytest.raises(ProviderError) as error:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert error.value.ambiguous
    assert not error.value.retryable
    assert len(requests) == 1 and KEY not in str(error.value)

@pytest.mark.parametrize("answer", [{}, {"items": []}, {"pods": None}, {"pods": [None]}, {"pods": [{"name": "hidden"}]}])
def test_unknown_list_shapes_never_mean_empty_account(answer):
    provider, _ = client(lambda _: httpx.Response(200, json=answer))
    with pytest.raises(ProviderError):
        provider.pods()

@pytest.mark.parametrize("payload", [b"not-json", b'{"balance":NaN}', b"x" * (MAX_RESPONSE_BYTES + 1)],
                         ids=["not-json", "not-a-number", "oversized"])
def test_malformed_successful_creation_remains_ambiguous(payload):
    provider, requests = client(lambda _: httpx.Response(201, content=payload))
    with pytest.raises(ProviderError) as error:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert error.value.ambiguous and len(requests) == 1

def test_region_availability_uses_datacenter_inventory_without_gpu_datacenters():
    def answer(request):
        if request.url.path.endswith("/gpus"):
            assert request.url.params["product"] == "POD"
            assert request.url.params["cloud"] == "SECURE"
            return httpx.Response(200, json={"gpus": [{"id": GPU, "memory": 24, "manufacturer": "NVIDIA", "price": {"secure": 0.31}}]})
        assert request.url.params["include"] == "GPU_AVAILABILITY,CPU_AVAILABILITY"
        return httpx.Response(200, json={"dataCenters": [{"id": "US-TEST-1", "gpuAvailability": [{"id": GPU, "availability": "HIGH"}]}]})
    provider, requests = client(answer)
    assert provider.availability("US-TEST-1", GPU) == [{"id": GPU, "dataCenterId": "US-TEST-1", "availability": "HIGH", "memory": 24, "manufacturer": "NVIDIA", "price": {"secure": 0.31}}]
    assert len(requests) == 2

def test_cpu_availability_preserves_per_vcpu_price():
    def answer(request):
        if request.url.path.endswith("/cpus"):
            return httpx.Response(200, json={"cpus": [{"id": "cpu5c", "price": {"securePerVcpu": 0.02}, "vcpu": {"min": 2, "max": 32}}]})
        return httpx.Response(200, json={"dataCenters": [{"id": "US-TEST-1", "cpuAvailability": [{"id": "cpu5c", "availability": "LOW"}]}]})
    provider, _ = client(answer)
    assert provider.cpu_availability("US-TEST-1")[0]["price"]["securePerVcpu"] == 0.02

def test_v2_volume_and_pod_creation_preserve_reviewed_body():
    body = {"name": "castden-test", "templateId": "template123", "image": "castden/renderer@sha256:" + "a" * 64,
            "cloud": "SECURE", "gpu": {"id": GPU, "count": 1}, "disk": 30,
            "dataCenterIds": ["US-TEST-1"], "mounts": {"network": [{"volumeId": "volume1", "path": "/workspace"}]},
            "env": {"CASTDEN_AGENT_TOKEN": KEY}, "ports": ["8188/http", "8888/http"]}
    provider, requests = client(lambda _: httpx.Response(201, json={"id": "pod1", "name": "castden-test"}))
    assert provider.create_pod(body)["id"] == "pod1"
    assert requests[0].url == "https://api.runpod.io/v2/pods"
    assert json.loads(requests[0].content) == body

def test_growing_a_drive_patches_only_its_size():
    provider, requests = client(lambda _: httpx.Response(200, json={"id": "volume1", "size": 60}))
    assert provider.grow_volume("volume1", 60)["size"] == 60
    assert [(r.method, r.url.path) for r in requests] == [("PATCH", "/v2/network-volumes/volume1")]
    assert json.loads(requests[0].content) == {"size": 60}

@pytest.mark.parametrize("size", [9, 4097, 60.0, "60", True])
def test_an_invalid_drive_size_never_reaches_the_provider(size):
    provider, requests = client(lambda _: httpx.Response(200, json={"id": "volume1"}))
    with pytest.raises(ProviderError):
        provider.grow_volume("volume1", size)
    assert requests == []

def test_stop_and_terminate_target_only_the_explicit_id():
    def answer(request):
        return httpx.Response(204) if request.method == "DELETE" else httpx.Response(200, json={"id": "pod1", "status": "EXITED"})
    provider, requests = client(answer)
    assert provider.stop_pod("pod1")["status"] == "EXITED"
    assert provider.terminate_pod("pod1") is None
    assert [(r.method, r.url.path) for r in requests] == [("POST", "/v2/pods/pod1/action"), ("DELETE", "/v2/pods/pod1")]
    assert json.loads(requests[0].content) == {"action": "stop"}

@pytest.mark.parametrize("identifier", ["../other", "pod?key=value", "pod/other", "pod\nother", ""])
def test_resource_id_cannot_change_request_target(identifier):
    provider, requests = client(lambda _: pytest.fail("Invalid ID reached transport"))
    with pytest.raises(ProviderError):
        provider.terminate_pod(identifier)
    assert not requests

def test_reading_a_different_resource_is_not_accepted():
    provider, _ = client(lambda _: httpx.Response(200, json={"id": "other"}))
    with pytest.raises(ProviderError):
        provider.pod("pod1")

@pytest.mark.parametrize("body", [
    {"name": "test", "imageName": "old-v1-image", "gpuCount": 1},
    {"name": "test", "image": "image", "gpu": {"id": GPU}, "cpu": {"id": "cpu5c", "vcpuCount": 2}},
    {"name": "test", "image": "image", "cpu": {"id": "cpu5c", "vcpuCount": 3}},
    {"name": "test", "image": "image", "gpu": {"id": GPU}, "ports": ["99999/http"]},
    {"name": "test", "image": "image", "gpu": {"id": GPU}, "env": {"TOKEN": object()}},
])
def test_invalid_create_body_never_reaches_provider(body):
    provider, requests = client(lambda _: pytest.fail("Invalid create reached transport"))
    with pytest.raises(ProviderError):
        provider.create_pod(body)
    assert not requests


def test_a_server_error_about_stock_is_a_refusal_not_an_unknown_outcome():
    provider, _requests = client(lambda _req: httpx.Response(500, json={"error": "There are no instances currently available"}))
    with pytest.raises(ProviderError) as info:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert info.value.capacity and not info.value.ambiguous
    assert info.value.said == "There are no instances currently available"


def test_any_other_server_error_at_creation_stays_unknown():
    provider, _requests = client(lambda _req: httpx.Response(500, json={"error": "Something went wrong"}))
    with pytest.raises(ProviderError) as info:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert info.value.ambiguous and not info.value.capacity


def test_runpods_words_under_detail_are_read():
    body = {"detail": "There are no longer any instances available with the requested specifications.", "status": 400}
    provider, _requests = client(lambda _req: httpx.Response(400, json=body))
    with pytest.raises(ProviderError) as info:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert info.value.capacity and not info.value.ambiguous


@pytest.mark.parametrize("body", [{"error": "There are no instances currently available"},
                                  [{"error": "There are no instances currently available"}]])
def test_a_refusal_inside_a_success_answer_is_still_a_refusal(body):
    provider, _requests = client(lambda _req: httpx.Response(200, json=body))
    with pytest.raises(ProviderError) as info:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    assert info.value.capacity and not info.value.ambiguous


def test_each_call_to_runpod_is_remembered_for_the_report():
    from installer.managed import provider as module
    module.RECENT.clear()
    client(lambda _req: httpx.Response(200, json={"id": "volume1"}))[0].volume("volume1")
    assert module.RECENT[-1]["path"] == "/network-volumes/volume1" and module.RECENT[-1]["answer"] == "ok"

