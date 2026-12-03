""""""
from __future__ import annotations

import asyncio
import io
import json
import socket
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from urllib.response import addinfourl

import httpx
import pytest

SENTINEL = "fixture-secret-never-display"

@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    import engine

    monkeypatch.setattr(engine, "_runtime", engine._runtime)
    engine.configure(data_dir=tmp_path / "data", packages_dir=Path(__file__).resolve().parents[2] / "packages",
                     comfy_url="http://renderer.invalid", comfy_token=SENTINEL)

    def refused(*_args, **_kwargs):
        raise AssertionError("This suite must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(socket.socket, "connect_ex", refused)
    monkeypatch.delenv("CASTDEN_WRITER_TRACE", raising=False)

def writer_transport(monkeypatch, responses):
    from engine.core.providers import local

    requests = []
    original = httpx.AsyncClient

    def respond(request):
        requests.append(request)
        return responses[len(requests) - 1]

    transport = httpx.MockTransport(respond)
    monkeypatch.setattr(local.httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))
    writer = local.LocalWriter(model="fixture-model", base_url="https://writer.invalid", api_key=SENTINEL)
    writer.attempts = 1
    local.reset_cooldowns()
    writer.rate_limit.clear()
    writer.model_limit.clear()
    return writer, requests

@pytest.mark.parametrize("status", [400, 401, 403, 429, 500])
def test_writer_error_and_ledger_never_include_upstream_echo(monkeypatch, status):
    from engine.core.providers import writer_ledger
    from engine.core.providers.writer_errors import WriterRefused

    writer, requests = writer_transport(monkeypatch, [httpx.Response(status, text=SENTINEL)])
    with pytest.raises(WriterRefused, match=f"HTTP {status}") as error:
        asyncio.run(writer._chat("card_fields", "system", "user", attempt=1))
    assert len(requests) == 1
    assert requests[0].headers["Authorization"] == f"Bearer {SENTINEL}"
    assert SENTINEL not in str(error.value)
    assert "writer.invalid" not in str(error.value)
    ledger = writer_ledger.ledger_path().read_text()
    assert SENTINEL not in ledger
    assert f"HTTP {status}" in ledger

def test_writer_response_format_negotiation_is_preserved(monkeypatch):
    writer, requests = writer_transport(monkeypatch, [
        httpx.Response(400, text="response_format unsupported " + SENTINEL),
        httpx.Response(200, json={"choices": [{"message": {"content": '{"name":"Knight"}'}}]})
    ])
    output = asyncio.run(writer._chat("card_fields", "system", "user", attempt=1))
    assert json.loads(output)["name"] == "Knight"
    assert [json.loads(request.content)["response_format"]["type"] for request in requests] == ["json_object", "text"]

@pytest.mark.parametrize("response", [
    httpx.Response(200, text=SENTINEL), httpx.Response(200, json=[SENTINEL]),
    httpx.Response(200, json={"choices": [SENTINEL]}),
    httpx.Response(200, json={"choices": [{"message": {"content": {"echo": SENTINEL}}}]}),
])
def test_invalid_writer_envelopes_have_safe_errors(monkeypatch, response):
    from engine.core.providers import writer_ledger
    from engine.core.providers.writer_errors import WriterRefused

    writer, _ = writer_transport(monkeypatch, [response])
    with pytest.raises(WriterRefused) as error:
        asyncio.run(writer._chat("card_fields", "system", "user", attempt=1))
    assert SENTINEL not in str(error.value)
    assert SENTINEL not in writer_ledger.ledger_path().read_text()

def test_provider_usage_cannot_echo_into_accounting(monkeypatch):
    from engine.core.providers import writer_ledger

    writer, _ = writer_transport(monkeypatch, [httpx.Response(200, json={
        "choices": [{"message": {"content": "{}"}}],
        "usage": {"prompt_tokens": SENTINEL, "completion_tokens": 7,
                  "prompt_tokens_details": {"cached_tokens": SENTINEL}}
    })])
    sink = {}
    assert asyncio.run(writer._chat("card_fields", "system", "user", attempt=1, sink=sink)) == "{}"
    assert sink["completion_tokens"] == 7
    assert "prompt_tokens" not in sink
    assert SENTINEL not in writer_ledger.ledger_path().read_text()

@pytest.mark.parametrize("raw", [SENTINEL, '{"name":' + SENTINEL + '}'])
def test_invalid_writer_content_is_not_embedded_in_error(raw):
    from engine.core.providers.writer_errors import WriterRefused, extract_json

    with pytest.raises(WriterRefused) as error:
        extract_json(raw)
    assert SENTINEL not in str(error.value)

def http_fixture(monkeypatch, *, status, location=None):
    from engine.rendering import transport

    requests = []
    original = urllib.request.build_opener

    class ResponseFixture(urllib.request.HTTPHandler):
        def http_open(self, request):
            requests.append(request)
            headers = Message()
            if location:
                headers["Location"] = location
            response = addinfourl(io.BytesIO(SENTINEL.encode()), headers, request.full_url, status)
            response.msg = SENTINEL
            return response

    monkeypatch.setattr(transport.urllib.request, "build_opener", lambda *handlers: original(*handlers, ResponseFixture()))
    return requests

@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("location", ["http://renderer.invalid/other", "http://elsewhere.invalid/collect"])
def test_http_redirects_do_not_forward_credentials(monkeypatch, status, location):
    from engine.rendering.transport import open_request

    requests = http_fixture(monkeypatch, status=status, location=location)
    request = urllib.request.Request("http://renderer.invalid/prompt", data=b"{}", headers={"Authorization": f"Bearer {SENTINEL}"})
    with pytest.raises(urllib.error.HTTPError) as error:
        open_request(request, timeout=1)
    assert error.value.code == status
    assert len(requests) == 1
    assert requests[0].full_url == "http://renderer.invalid/prompt"

@pytest.mark.parametrize("operation", ["queue", "upload", "inventory"])
@pytest.mark.parametrize("status", [302, 401, 500])
def test_renderer_status_errors_strip_body_reason_and_address(monkeypatch, operation, status):
    from engine.rendering import client, validate
    from engine.rendering.config import PipelineError

    requests = http_fixture(monkeypatch, status=status, location="http://elsewhere.invalid/" + SENTINEL)
    with pytest.raises(PipelineError, match=f"HTTP {status}") as error:
        if operation == "queue":
            client._queue("http://renderer.invalid", {}, "fixture", SENTINEL)
        elif operation == "upload":
            client.upload_image(b"synthetic-bytes", "fixture.png")
        else:
            validate.fetch_object_info("http://renderer.invalid", SENTINEL)
    assert len(requests) == 1
    assert SENTINEL not in str(error.value)
    assert ".invalid" not in str(error.value)
    assert error.value.status_code == status

def test_websocket_redirect_is_not_followed_and_never_queues(monkeypatch):
    from websocket import _core
    from engine.rendering import client
    from engine.rendering.config import RenderFailed

    connections = []
    closed = []
    sock = SimpleNamespace(close=lambda: closed.append(True))

    def connect(url, *_args, **_kwargs):
        connections.append(url)
        return sock, ("renderer.invalid", 80, "/ws")

    monkeypatch.setattr(_core, "connect", connect)
    monkeypatch.setattr(_core, "handshake", lambda *_args, **_kwargs: SimpleNamespace(status=302, headers={"location": "ws://elsewhere.invalid/" + SENTINEL}))
    monkeypatch.setattr(_core.WebSocket, "close", lambda self: self.sock.close())
    monkeypatch.setattr(client, "_queue", lambda *_args, **_kwargs: pytest.fail("Redirected websocket must not queue a job"))
    with pytest.raises(RenderFailed, match="Redirects are refused") as error:
        client.submit_workflow("http://renderer.invalid", {}, token=SENTINEL)
    assert len(connections) == 1
    assert len(closed) == 1
    assert SENTINEL not in str(error.value)

def test_comfy_adapter_sanitizes_transport_exception(monkeypatch):
    from engine.core.providers.comfy import ComfyRenderer, ComfyRenderUnreachable
    from engine.core.services.render_specs import seal_request, fingerprint
    import engine.rendering

    def fail(**_kwargs):
        raise RuntimeError("http://renderer.invalid/ " + SENTINEL)

    monkeypatch.setattr(engine.rendering, "submit_workflow", fail)
    renderer = ComfyRenderer()
    request = seal_request({"schema_version": 1, "provider": "comfy", "prompt": "A tower", "negative": "", "seed": 7,
                            "recipe_id": renderer.default_recipe_id, "width": 1024, "height": 1024,
                            "resolved_recipe": {}, "composed_prompt": "A tower", "workflow": {}, "workflow_sha256": fingerprint({})})
    with pytest.raises(ComfyRenderUnreachable) as error:
        asyncio.run(renderer.render("", "", {"_render_spec": request}, 7))
    assert SENTINEL not in str(error.value)
    assert ".invalid" not in str(error.value)

def test_rpg_locale_preserves_operative_outfit_noun():
    from engine.core import i18n

    i18n.load()
    assert i18n.resolve("identity.outfit_noun", genre="rpg") == "armor"
