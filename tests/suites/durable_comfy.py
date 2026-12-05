""""""
from __future__ import annotations
import asyncio
import copy
import hashlib
import io
import json
from pathlib import Path
import socket
from types import SimpleNamespace
import urllib.error

import pytest
from PIL import Image

WORKFLOW = {"1": {"class_type": "FixtureSource", "inputs": {"seed": 42}},
            "9": {"class_type": "SaveImageWebsocket", "inputs": {"images": ["1", 0]}}}

@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    import engine
    monkeypatch.setattr(engine, "_runtime", engine._runtime)
    engine.configure(data_dir=tmp_path / "data", packages_dir=Path(__file__).resolve().parents[2] / "packages",
                     comfy_url="http://renderer.invalid", comfy_token="fixture-secret")
    def blocked(*a, **kw):
        raise AssertionError("Durable fixtures must not contact providers")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)

def png():
    stream = io.BytesIO(); Image.new("RGB", (8, 12)).save(stream, format="PNG")
    return stream.getvalue()

class Renderer:
    def __init__(self, directory, mode="success"):
        self.directory, self.mode, self.calls = directory, mode, []
        self.body = None
        self.data = png()
    def prompt(self, identifier="prompt-1"):
        return [0, identifier, copy.deepcopy(self.body["prompt"]), copy.deepcopy(self.body["extra_data"]), ["9", "10"]]
    def history(self, identifier="prompt-1"):
        operation = self.body["extra_data"]["castden_operation_id"]
        return {"prompt": self.prompt(identifier), "status": {"status_str": "error" if self.mode == "error" else "success", "completed": True},
                "outputs": {"10": {"images": [{"filename": "artifact-1_00001_.png", "subfolder": "castden-recovery/" + hashlib.sha256(operation.encode()).hexdigest(), "type": "output"}]}}}
    def request(self, base, path, token, remaining, *, body=None, binary=False):
        remaining()
        self.calls.append((path, copy.deepcopy(body)))
        if body is not None:
            assert path == "/prompt"
            saved = list(self.directory.rglob("intent.json"))
            assert len(saved) == 1 and json.loads(saved[0].read_text())["prompt_id"] is None
            self.body = copy.deepcopy(body)
            if self.mode == "refused":
                raise urllib.error.HTTPError("private-url", 400, "private-body", {}, None)
            if self.mode in {"lost", "unknown", "duplicate"}:
                raise OSError("private-url-and-secret")
            return {"prompt_id": "prompt-1"}
        if path == "/queue":
            return {"queue_running": [] if self.mode == "unknown" else [self.prompt()], "queue_pending": []}
        if path == "/history?max_items=200":
            if self.mode == "unknown": return {}
            if self.mode == "duplicate": return {"prompt-1": self.history(), "prompt-2": self.history("prompt-2")}
            return {"prompt-1": self.history()}
        if path == "/history/prompt-1":
            return {} if self.mode == "pending" else {"prompt-1": self.history()}
        assert path.startswith("/view?") and binary
        return self.data

def run(renderer, monkeypatch, *, operation="job-one", workflow=WORKFLOW, url="http://renderer.invalid", timeout=1, receipt=None):
    from engine.rendering import durable
    monkeypatch.setattr(durable, "request", renderer.request)
    return durable.submit_durable(url, workflow, operation_id=operation, directory=renderer.directory,
                                  timeout=timeout, token="fixture-secret", receipt=receipt)

def test_submission_has_durable_intent_output_sibling_and_prompt_receipt(tmp_path, monkeypatch):
    renderer = Renderer(tmp_path); receipt = {}
    images, elapsed = run(renderer, monkeypatch, receipt=receipt)
    assert images == [renderer.data] and elapsed >= 0
    assert receipt["prompt_id"] == "prompt-1" and receipt["operation_id"] == "job-one"
    assert renderer.body["prompt"]["9"] == WORKFLOW["9"]
    assert renderer.body["prompt"]["10"]["class_type"] == "SaveImage"
    assert "10" not in WORKFLOW
    text = "".join(p.read_text() for p in tmp_path.rglob("*.json"))
    assert "fixture-secret" not in text and "renderer.invalid" not in text

def test_completed_retry_uses_verified_artifact_without_network(tmp_path, monkeypatch):
    renderer = Renderer(tmp_path)
    images, _ = run(renderer, monkeypatch)
    count = len(renderer.calls)
    assert run(renderer, monkeypatch)[0] == images
    assert len(renderer.calls) == count

def test_lost_post_reply_reconciles_without_second_submission(tmp_path, monkeypatch):
    renderer = Renderer(tmp_path, "lost")
    assert run(renderer, monkeypatch)[0] == [renderer.data]
    assert len([body for path,body in renderer.calls if path == "/prompt"]) == 1

@pytest.mark.parametrize("mode", ["unknown", "duplicate", "refused", "error"])
def test_uncertain_or_failed_operation_never_blindly_replays(tmp_path, monkeypatch, mode):
    from engine.rendering.config import RenderFailed
    renderer = Renderer(tmp_path, mode)
    for _ in range(2):
        with pytest.raises(RenderFailed) as error:
            run(renderer, monkeypatch)
        assert "private-url" not in str(error.value)
    assert len([body for path,body in renderer.calls if path == "/prompt"]) == 1

def test_retry_after_timeout_recovers_original_prompt(tmp_path, monkeypatch):
    from engine.rendering.durable import DurableRenderUnresolved
    renderer = Renderer(tmp_path, "pending")
    with pytest.raises(DurableRenderUnresolved, match="deadline"):
        run(renderer, monkeypatch, timeout=0.02)
    renderer.mode = "success"
    assert run(renderer, monkeypatch)[0] == [renderer.data]
    assert len([body for path,body in renderer.calls if path == "/prompt"]) == 1

@pytest.mark.parametrize("change", ["workflow", "endpoint"])
def test_same_operation_cannot_change_identity(tmp_path, monkeypatch, change):
    from engine.rendering.durable import DurableRenderUnresolved
    renderer = Renderer(tmp_path)
    run(renderer, monkeypatch)
    changed = copy.deepcopy(WORKFLOW); changed["1"]["inputs"]["seed"] = 43
    with pytest.raises(DurableRenderUnresolved, match="different workflow or renderer"):
        run(renderer, monkeypatch, workflow=changed if change == "workflow" else WORKFLOW,
            url="http://other.invalid" if change == "endpoint" else "http://renderer.invalid")
    assert len([body for path,body in renderer.calls if path == "/prompt"]) == 1

def test_changed_artifact_is_not_returned_or_replaced(tmp_path, monkeypatch):
    from engine.rendering.durable import DurableRenderUnresolved
    renderer = Renderer(tmp_path); run(renderer, monkeypatch)
    image = next(tmp_path.rglob("output-0.png")); image.write_bytes(b"changed")
    with pytest.raises(DurableRenderUnresolved): run(renderer, monkeypatch)
    assert image.read_bytes() == b"changed"
    assert len([body for path,body in renderer.calls if path == "/prompt"]) == 1

def test_provider_passes_operation_and_records_actual_prompt_id(tmp_path, monkeypatch):
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.render_specs import fingerprint, seal_request
    from engine.rendering import durable
    import engine
    renderer = Renderer(engine.runtime().data_dir / "render-operations")
    monkeypatch.setattr(durable, "request", renderer.request)
    provider = ComfyRenderer()
    request = seal_request({"schema_version":1,"provider":"comfy","prompt":"A tower","negative":"","seed":42,
                           "recipe_id":provider.default_recipe_id,"width":8,"height":12,"resolved_recipe":{},
                           "composed_prompt":"A tower","workflow":WORKFLOW,"workflow_sha256":fingerprint(WORKFLOW)})
    result = asyncio.run(provider.render("", "", {"_render_spec":request,"_render_operation_id":"job-one"},42))
    assert result.execution_receipt["prompt_id"] == "prompt-1"
    assert result.execution_receipt["operation_id"] == "job-one"
    assert result.execution_receipt["model_weight_hashes"] is None
    assert result.execution_receipt["workflow"] == WORKFLOW
    assert result.execution_receipt["submitted_workflow"]["10"]["class_type"] == "SaveImage"

def test_a_recipe_finish_runs_where_the_frame_arrives_and_the_receipt_keeps_the_source(tmp_path, monkeypatch):
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.render_specs import fingerprint, seal_request
    from engine.rendering import durable, finish
    import engine
    renderer = Renderer(engine.runtime().data_dir / "render-operations")
    monkeypatch.setattr(durable, "request", renderer.request)
    provider = ComfyRenderer()
    request = seal_request({"schema_version":1,"provider":"comfy","prompt":"A tower","negative":"","seed":42,
                           "recipe_id":provider.default_recipe_id,"width":8,"height":12,"resolved_recipe":{"finish":"finc-v1"},
                           "composed_prompt":"A tower","workflow":WORKFLOW,"workflow_sha256":fingerprint(WORKFLOW)})
    result = asyncio.run(provider.render("", "", {"_render_spec":request,"_render_operation_id":"job-finish"},42))
    record = result.execution_receipt["finish"]
    assert record["name"] == "finc-v1" and record["source_sha256"] == hashlib.sha256(renderer.data).hexdigest()
    assert result.image_bytes == finish.apply(renderer.data, "finc-v1", 42)
    assert (result.width, result.height) == (8, 12)
    assert result.execution_receipt["artifact"]["sha256"] == hashlib.sha256(result.image_bytes).hexdigest()

def test_a_recipe_without_a_finish_returns_the_frame_untouched(tmp_path, monkeypatch):
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.render_specs import fingerprint, seal_request
    from engine.rendering import durable
    import engine
    renderer = Renderer(engine.runtime().data_dir / "render-operations")
    monkeypatch.setattr(durable, "request", renderer.request)
    provider = ComfyRenderer()
    request = seal_request({"schema_version":1,"provider":"comfy","prompt":"A tower","negative":"","seed":42,
                           "recipe_id":provider.default_recipe_id,"width":8,"height":12,"resolved_recipe":{},
                           "composed_prompt":"A tower","workflow":WORKFLOW,"workflow_sha256":fingerprint(WORKFLOW)})
    result = asyncio.run(provider.render("", "", {"_render_spec":request,"_render_operation_id":"job-plain"},42))
    assert result.execution_receipt["finish"] is None and result.image_bytes == renderer.data

def test_legacy_websocket_receive_has_bounded_deadline(monkeypatch):
    import websocket
    from engine.rendering import client
    from engine.rendering.config import RenderFailed
    clock = [0.0]; bounds = []; closed = []
    def receive():
        clock[0] += 0.4
        return json.dumps({"type":"progress","data":{"prompt_id":"prompt-one"}})
    ws = SimpleNamespace(status=101,recv=receive,settimeout=bounds.append,close=lambda:closed.append(True))
    monkeypatch.setattr(websocket,"create_connection",lambda *a,**kw:ws)
    monkeypatch.setattr(client,"_queue",lambda *a,**kw:"prompt-one")
    monkeypatch.setattr(client.time,"monotonic",lambda:clock[0])
    with pytest.raises(RenderFailed,match="deadline"):
        client.submit_workflow("http://renderer.invalid", WORKFLOW, timeout=1)
    assert bounds and max(bounds) <= 1 and closed == [True]

def test_windows_output_subfolder_is_normalized_without_accepting_traversal(tmp_path, monkeypatch):
    renderer = Renderer(tmp_path)
    original = renderer.history
    def windows_history(identifier="prompt-1"):
        row = original(identifier)
        item = row["outputs"]["10"]["images"][0]
        item["subfolder"] = item["subfolder"].replace("/", "\\")
        return row
    renderer.history = windows_history
    assert run(renderer, monkeypatch)[0] == [renderer.data]
