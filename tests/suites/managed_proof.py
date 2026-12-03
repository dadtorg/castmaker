""""""
from __future__ import annotations

import copy
import io
import json
from pathlib import Path
import socket

from PIL import Image
import pytest

from installer.managed.agent import AgentError
from installer.managed import proof

WORKFLOW = {"1": {"class_type": "FixtureSource", "inputs": {"seed": 42, "text": "fixture"}},
            "9": {"class_type": "SaveImageWebsocket", "inputs": {"images": ["1", 0]}, "_meta": {"title": "Final output"}}}

def png(width=8, height=12):
    stream = io.BytesIO()
    Image.new("RGB", (width, height), "black").save(stream, format="PNG")
    return stream.getvalue()

@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("Qualification fixtures must not contact a provider")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)

class Renderer:
    url = "https://fixturepod-8188.proxy.runpod.net"

    def __init__(self, directory, operation="core", mode="success"):
        self.directory = directory
        self.operation = operation
        self.mode = mode
        self.calls = []
        self.body = None
        self.data = png()

    def prompt(self, identifier="prompt-1"):
        return [0, identifier, self.body["prompt"], copy.deepcopy(self.body["extra_data"]), ["9"]]

    def history(self, identifier="prompt-1"):
        return {"prompt": self.prompt(identifier), "status": {"status_str": "error" if self.mode == "error" else "success", "completed": True},
                "outputs": {"9": {"images": [{"filename": self.operation + "_00001_.png", "subfolder": "castden-qualified", "type": "output"}]}}}

    def request(self, method, path, body=None, **kwargs):
        self.calls.append((method, path, copy.deepcopy(body), kwargs))
        if method == "POST":
            assert path == "/prompt"
            intent = json.loads((self.directory / f"{self.operation}.intent.json").read_text())
            assert intent["status"] == "submitted" and intent["prompt_id"] is None
            assert intent["client_id"] == body["client_id"]
            assert intent["extra_data"] == body["extra_data"]
            self.body = copy.deepcopy(body)
            if self.mode == "refused":
                raise AgentError("fixture-secret-must-not-echo", status=400)
            if self.mode in {"lost", "unknown", "duplicate"}:
                raise AgentError("fixture-secret-must-not-echo", uncertain=True)
            return {"prompt_id": "prompt-1", "node_errors": {}}
        if path == "/queue":
            return {"queue_running": [] if self.mode == "unknown" else [self.prompt()], "queue_pending": []}
        if path == "/history?max_items=200":
            if self.mode == "unknown":
                return {}
            if self.mode == "duplicate":
                return {"prompt-1": self.history(), "prompt-2": self.history("prompt-2")}
            return {"prompt-1": self.history()}
        if path == "/history/prompt-1":
            return {} if self.mode == "pending" else {"prompt-1": self.history()}
        assert path.startswith("/view?") and method == "GET"
        assert kwargs["binary"] is True and kwargs["limit"] == proof.MAX_PNG_BYTES
        return self.data

def test_one_submission_has_durable_intent_and_changes_only_final_output(tmp_path):
    renderer = Renderer(tmp_path)
    original = copy.deepcopy(WORKFLOW)
    updates = []
    result = proof.qualify(renderer, WORKFLOW, "core", tmp_path, progress=updates.append)
    assert WORKFLOW == original
    expected = copy.deepcopy(WORKFLOW)
    expected["9"]["class_type"] = "SaveImage"
    expected["9"]["inputs"]["filename_prefix"] = "castden-qualified/core"
    assert renderer.body["prompt"] == expected
    assert result["status"] == "succeeded" and (result["width"], result["height"]) == (8, 12)
    assert result["bytes"] == len(renderer.data)
    assert result["target_url"] == renderer.url
    assert Path(result["png"]).read_bytes() == renderer.data
    assert result["prompt_id"] == "prompt-1"
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1
    assert updates

def test_completed_rerun_verifies_file_without_any_network(tmp_path):
    renderer = Renderer(tmp_path)
    result = proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    before = len(renderer.calls)
    assert proof.qualify(renderer, WORKFLOW, "core", tmp_path) == result
    assert len(renderer.calls) == before

def test_lost_reply_reconciles_queue_and_history_without_replay(tmp_path):
    renderer = Renderer(tmp_path, mode="lost")
    result = proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert result["prompt_id"] == "prompt-1"
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1
    assert [call[1] for call in renderer.calls][1:3] == ["/queue", "/history?max_items=200"]

@pytest.fixture
def clock(monkeypatch):
    class Clock:
        now = 100.0
        sleeps = []

        def sleep(self, seconds):
            assert 0 < seconds <= 3
            self.sleeps.append(seconds)
            self.now += seconds

    value = Clock()
    monkeypatch.setattr(proof.time, "monotonic", lambda: value.now)
    monkeypatch.setattr(proof.time, "sleep", value.sleep)
    return value

READ_PATHS = ["/queue", "/history?max_items=200", "/history/prompt-1", "/view?"]

def interrupted_read(renderer, path, status, *, once=False):
    original = renderer.request
    attempted = []

    def request(method, target, body=None, **options):
        if method == "GET" and (target == path or path == "/view?" and target.startswith(path)):
            attempted.append((target, copy.deepcopy(options)))
            if not once or len(attempted) == 1:
                raise AgentError("fixture-secret-must-not-echo", status=status)
        return original(method, target, body, **options)

    renderer.request = request
    return original, attempted

@pytest.mark.parametrize("path", READ_PATHS)
@pytest.mark.parametrize("status", [None, 503, 429])
def test_interrupted_reads_retry_within_original_deadline_without_replaying_post(tmp_path, clock, path, status):
    renderer = Renderer(tmp_path, mode="lost" if path in READ_PATHS[:2] else "success")
    _original, attempted = interrupted_read(renderer, path, status, once=True)
    updates = []
    result = proof.qualify(renderer, WORKFLOW, "core", tmp_path, timeout=7, progress=updates.append)
    assert result["status"] == "succeeded"
    assert len(attempted) == 2 and clock.sleeps == [3]
    assert attempted[0][0] == attempted[1][0]
    assert attempted[0][1]["timeout"] == 7 and attempted[1][1]["timeout"] == 4
    if path == "/view?":
        assert all(options["binary"] is True and options["limit"] == proof.MAX_PNG_BYTES for _, options in attempted)
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1
    assert not any("fixture-secret" in update for update in updates)

@pytest.mark.parametrize("path", READ_PATHS)
@pytest.mark.parametrize("status", [401, 403])
def test_authentication_failure_stops_immediately_and_saved_work_resumes_with_gets(tmp_path, clock, path, status):
    renderer = Renderer(tmp_path, mode="lost" if path in READ_PATHS[:2] else "success")
    original, attempted = interrupted_read(renderer, path, status)
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path, timeout=900)
    assert error.value.code == "authentication_failed" and error.value.ambiguous
    assert "fixture-secret" not in str(error.value)
    assert len(attempted) == 1 and not clock.sleeps
    assert not (tmp_path / "core.receipt.json").exists()
    saved = json.loads((tmp_path / "core.intent.json").read_text())
    assert saved["status"] == ("submitted" if path in READ_PATHS[:2] else "accepted")
    renderer.request = original
    assert proof.qualify(renderer, WORKFLOW, "core", tmp_path)["status"] == "succeeded"
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1

@pytest.mark.parametrize("path", READ_PATHS)
def test_repeated_read_interruptions_expire_without_extending_deadline_or_losing_intent(tmp_path, clock, path):
    renderer = Renderer(tmp_path, mode="lost" if path in READ_PATHS[:2] else "success")
    original, attempted = interrupted_read(renderer, path, None)
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path, timeout=7)
    assert error.value.code == "timeout" and error.value.ambiguous
    assert clock.now == 107 and clock.sleeps == [3, 3, 1]
    assert [options["timeout"] for _, options in attempted] == [7, 4, 1]
    assert not (tmp_path / "core.receipt.json").exists()
    before = (tmp_path / "core.intent.json").read_bytes()
    renderer.request = original
    assert proof.qualify(renderer, WORKFLOW, "core", tmp_path)["status"] == "succeeded"
    assert json.loads(before)["client_id"] == renderer.body["client_id"]
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1

@pytest.mark.parametrize("status", [307, 400, 404])
def test_permanent_read_refusals_do_not_retry_or_echo_provider_text(tmp_path, clock, status):
    renderer = Renderer(tmp_path)
    _original, attempted = interrupted_read(renderer, "/view?", status)
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert error.value.code == "read_refused" and error.value.ambiguous
    assert str(status) in str(error.value) and "fixture-secret" not in str(error.value)
    assert len(attempted) == 1 and not clock.sleeps
    assert not (tmp_path / "core.receipt.json").exists()

@pytest.mark.parametrize("mode", ["unknown", "duplicate"])
def test_ambiguous_or_duplicate_reconciliation_never_resubmits(tmp_path, mode):
    renderer = Renderer(tmp_path, mode=mode)
    for _ in range(2):
        with pytest.raises(proof.ProofError) as error:
            proof.qualify(renderer, WORKFLOW, "core", tmp_path)
        assert error.value.ambiguous and error.value.code == "unknown_submission"
        assert "fixture-secret" not in str(error.value)
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1

def test_crash_after_prompt_reply_before_recording_id_reconciles(tmp_path, monkeypatch):
    renderer = Renderer(tmp_path)
    original = proof._atomic
    def fail_accepted(path, data):
        if path.name.endswith("intent.json") and json.loads(data).get("status") == "accepted":
            raise OSError("fixture disk interruption")
        return original(path, data)
    monkeypatch.setattr(proof, "_atomic", fail_accepted)
    with pytest.raises(proof.ProofError, match="saved safely"):
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert json.loads((tmp_path / "core.intent.json").read_text())["prompt_id"] is None
    monkeypatch.setattr(proof, "_atomic", original)
    result = proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert result["status"] == "succeeded"
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1

def test_deadline_preserves_known_prompt_for_get_only_resume(tmp_path):
    renderer = Renderer(tmp_path, mode="pending")
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path, timeout=0.02)
    assert error.value.code == "timeout"
    assert json.loads((tmp_path / "core.intent.json").read_text())["prompt_id"] == "prompt-1"
    renderer.mode = "success"
    assert proof.qualify(renderer, WORKFLOW, "core", tmp_path)["status"] == "succeeded"
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1

@pytest.mark.parametrize("mode", ["refused", "error"])
def test_recorded_failure_never_queues_replacement(tmp_path, mode):
    renderer = Renderer(tmp_path, mode=mode)
    for _ in range(2):
        with pytest.raises(proof.ProofError) as error:
            proof.qualify(renderer, WORKFLOW, "core", tmp_path)
        assert "fixture-secret" not in str(error.value)
    assert len([call for call in renderer.calls if call[0] == "POST"]) == 1
    assert not (tmp_path / "core.receipt.json").exists()

def test_target_and_workflow_changes_refuse_before_network(tmp_path):
    renderer = Renderer(tmp_path)
    proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    before = len(renderer.calls)
    modified = copy.deepcopy(WORKFLOW)
    modified["1"]["inputs"]["seed"] = 43
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, modified, "core", tmp_path)
    assert error.value.code == "identity_mismatch"
    renderer.url = "https://otherpod-8188.proxy.runpod.net"
    with pytest.raises(proof.ProofError):
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert len(renderer.calls) == before

def test_damaged_completed_png_is_not_regenerated(tmp_path):
    renderer = Renderer(tmp_path)
    result = proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    Path(result["png"]).write_bytes(png(9, 9))
    before = len(renderer.calls)
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert error.value.code == "damaged_receipt"
    assert len(renderer.calls) == before

@pytest.mark.parametrize("data", [b"not png", b"\x89PNG\r\n\x1a\ntruncated", png()[:-10]])
def test_invalid_png_never_receives_success_receipt(tmp_path, data):
    renderer = Renderer(tmp_path)
    renderer.data = data
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert error.value.code == "invalid_png"
    assert not (tmp_path / "core.receipt.json").exists()

def test_other_output_or_modified_history_is_not_accepted(tmp_path):
    renderer = Renderer(tmp_path)
    original = renderer.history
    def changed_history(identifier="prompt-1"):
        result = original(identifier)
        result["prompt"][3]["client_id"] = "another-client"
        return result
    renderer.history = changed_history
    with pytest.raises(proof.ProofError) as error:
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert error.value.code == "identity_mismatch"

def test_overlapping_qualification_cannot_submit_twice(tmp_path):
    renderer = Renderer(tmp_path)
    with proof._lock(tmp_path, "core"):
        with pytest.raises(proof.ProofError) as error:
            proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert error.value.code == "already_running"
    assert not renderer.calls

def test_damaged_intent_is_preserved_without_submission(tmp_path):
    intent = tmp_path / "core.intent.json"
    intent.write_text("invalid")
    intent.chmod(0o600)
    renderer = Renderer(tmp_path)
    with pytest.raises(proof.ProofError):
        proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert intent.read_text() == "invalid" and not renderer.calls

def test_only_one_terminal_websocket_output_is_convertible(tmp_path):
    renderer = Renderer(tmp_path)
    altered = copy.deepcopy(WORKFLOW)
    altered["10"] = copy.deepcopy(altered["9"])
    with pytest.raises(proof.ProofError):
        proof.qualify(renderer, altered, "core", tmp_path)
    assert not renderer.calls

def test_stop_during_proof_preserves_accepted_intent_for_get_only_recovery(tmp_path):
    from installer.managed.orchestrator import InstallationCancelled
    renderer = Renderer(tmp_path)
    def checkpoint():
        if renderer.body is not None:
            raise InstallationCancelled("Stop requested")
    with pytest.raises(InstallationCancelled):
        proof.qualify(renderer, WORKFLOW, "core", tmp_path, check=checkpoint)
    saved = json.loads((tmp_path / "core.intent.json").read_text())
    assert saved["prompt_id"] == "prompt-1"
    assert len(renderer.calls) == 1
    receipt = proof.qualify(renderer, WORKFLOW, "core", tmp_path)
    assert receipt["status"] == "succeeded"
    assert sum(call[0] == "POST" for call in renderer.calls) == 1

def test_hard_process_exit_after_remote_acceptance_recovers_without_second_post(tmp_path):
    import os
    import subprocess
    import sys
    script = r'''
import json, os, runpy, socket, sys
from pathlib import Path
socket.socket.connect = lambda *a, **k: (_ for _ in ()).throw(AssertionError("Network forbidden"))
namespace = runpy.run_path(sys.argv[1])
Renderer, workflow, proof = namespace["Renderer"], namespace["WORKFLOW"], namespace["proof"]
root = Path(sys.argv[2])
accepted = root / "remote-accepted.json"
class Remote(Renderer):
    def request(self, method, path, body=None, **kwargs):
        if method == "POST":
            if accepted.exists():
                raise AssertionError("Accepted render must never be submitted twice")
            super().request(method, path, body, **kwargs)
            with accepted.open("w") as stream:
                json.dump(self.body, stream); stream.flush(); os.fsync(stream.fileno())
            os._exit(77)
        self.body = json.loads(accepted.read_text())
        return super().request(method, path, body, **kwargs)
renderer = Remote(root)
receipt = proof.qualify(renderer, workflow, "core", root)
assert receipt["status"] == "succeeded"
assert all(call[0] == "GET" for call in renderer.calls)
print(json.dumps({"status":receipt["status"], "calls":[[c[0],c[1]] for c in renderer.calls]}))
'''
    args = [sys.executable, "-c", script, str(Path(__file__).resolve()), str(tmp_path)]
    first = subprocess.run(args, capture_output=True, text=True, timeout=20)
    assert first.returncode == 77, first.stderr
    intent = json.loads((tmp_path / "core.intent.json").read_text())
    assert intent["status"] == "submitted" and intent["prompt_id"] is None
    second = subprocess.run(args, capture_output=True, text=True, timeout=20)
    assert second.returncode == 0, second.stderr
    result = json.loads(second.stdout)
    assert result["status"] == "succeeded"
    assert all(method == "GET" for method, _ in result["calls"])
