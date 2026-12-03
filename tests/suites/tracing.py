""""""
from __future__ import annotations

import importlib
import json
import time

import pytest
from fastapi.testclient import TestClient

from farm.runpod import jobs
from server import trace
from server.app import create_app

@pytest.fixture
def written(tmp_path, monkeypatch):
    """"""
    target = tmp_path / "trace.ndjson"
    monkeypatch.setattr(trace, "_ON", True)
    monkeypatch.setattr(trace, "_path_cache", target)

    monkeypatch.setattr(trace, "_sequence", 0)

    def lines():
        if not target.exists():
            return []
        return [json.loads(one)
                for one in target.read_text(encoding="utf-8").splitlines()
                if one.strip()]

    return lines

@pytest.fixture
def client():
    with TestClient(create_app()) as made:
        yield made

class TestNothingIsWrittenUntilItIsAskedFor:
    """"""

    def test_off_by_default(self, monkeypatch) -> None:
        monkeypatch.delenv("CASTDEN_TRACE", raising=False)
        again = importlib.reload(trace)
        try:
            assert again.on() is False
        finally:
            importlib.reload(trace)

    def test_writing_while_off_touches_no_file(self, tmp_path, monkeypatch) -> None:
        target = tmp_path / "trace.ndjson"
        monkeypatch.setattr(trace, "_ON", False)
        monkeypatch.setattr(trace, "_path_cache", target)
        trace.write("http.request", path="/api/setup/ladder")
        assert not target.exists()

    def test_the_path_is_answerable_even_when_off(self) -> None:
        """"""
        assert str(trace.path()).endswith(".ndjson")

class TestNothingItWritesCarriesACredential:
    """"""

    def test_a_key_by_its_shape_is_removed(self, written) -> None:
        trace.write("job.failed", error="RunPod refused rpa_ABCDEFGHIJKLMNOPQR")
        held = written()
        assert "rpa_ABCDEFGHIJKLMNOPQR" not in json.dumps(held)
        assert "<redacted>" in json.dumps(held)

    def test_a_key_with_no_shape_is_removed_by_its_value(self, written,
                                                         monkeypatch) -> None:
        """"""

        secret = "NotARealToken_" + "A" * 18
        assert len(secret) == 32
        monkeypatch.setattr(trace, "_secrets", (secret,))
        trace.write("job.done", result={"COMFY_TOKEN": secret})
        assert secret not in json.dumps(written())

    def test_a_bearer_header_never_survives(self, written) -> None:
        trace.write("runpod.call", detail="Authorization: Bearer sk-not-a-real-key")
        assert "sk-not-a-real-key" not in json.dumps(written())

    def test_the_operators_own_name_goes_too(self, written) -> None:
        """"""
        from pathlib import Path

        trace.write("job.step", step=f"reading {Path.home()}/keys/runpod")
        assert str(Path.home()) not in json.dumps(written())

class TestTheTraceIsUsableByAPersonAndAProgram:
    def test_every_line_is_one_json_object(self, written) -> None:
        for one in range(5):
            trace.write("http.request", path=f"/api/{one}")
        held = written()
        assert len(held) == 5
        assert [row["kind"] for row in held] == ["http.request"] * 5

    def test_events_are_numbered_and_ordered(self, written) -> None:
        for one in range(4):
            trace.write("job.step", step=str(one))
        assert [row["n"] for row in written()] == [1, 2, 3, 4]

    def test_a_field_called_kind_does_not_collide_with_the_event(
            self, written) -> None:
        """"""
        trace.write("job.start", kind="provision", steps=11)
        held = written()[0]
        assert held["kind"] == "job.start", (
            "a caller's `kind` field overwrote the event name, so every "
            "job.start was filed under the job's own kind and a grep for the "
            "event that begins a job found nothing"
        )
        assert held["kind_"] == "provision", "the caller's value is kept, renamed"
        assert held["steps"] == 11

    def test_a_traceback_is_kept_where_the_response_will_not_carry_one(
            self, written) -> None:
        """"""
        try:
            raise RuntimeError("the network volume was not attached")
        except RuntimeError as exc:
            trace.failure("api.unhandled", exc, path="/api/setup/tasks")
        held = written()[0]
        assert "RuntimeError" in held["error"]
        assert "network volume" in held["error"]
        assert "Traceback" in held["traceback"]
        assert held["path"] == "/api/setup/tasks"

class TestBothHalvesLandInOneFile:
    """"""

    def test_the_browser_can_write_into_the_servers_file(self, client,
                                                         written) -> None:
        answer = client.post("/api/trace", json={"events": [
            {"kind": "fetch", "path": "/api/setup/ladder", "status": 200},
            {"kind": "render_crash", "message": "boom"},
        ]})
        assert answer.status_code == 200
        assert answer.json()["written"] == 2
        kinds = [row["kind"] for row in written()]
        assert "browser.fetch" in kinds
        assert "browser.render_crash" in kinds

    def test_a_browser_event_cannot_impersonate_the_server(self, client,
                                                           written) -> None:
        """"""
        client.post("/api/trace", json={"events": [
            {"kind": "api.unhandled", "error": "invented"},
        ]})

        said = [row["kind"] for row in written()
                if row["kind"].startswith("browser.")]
        assert said == ["browser.api.unhandled"]

    def test_a_browser_secret_is_scrubbed_on_the_way_in(self, client,
                                                        written) -> None:
        client.post("/api/trace", json={"events": [
            {"kind": "fetch", "said": "rpa_ZZZZZZZZZZZZZZZZ refused"},
        ]})
        assert "rpa_ZZZZZZZZZZZZZZZZ" not in json.dumps(written())

    def test_a_body_that_is_not_a_batch_is_refused_in_the_envelope(
            self, client, written) -> None:
        answer = client.post("/api/trace", json={"nope": 1})
        assert answer.status_code == 422
        assert answer.json()["error"]["code"] == "invalid"

    def test_a_browser_event_keeps_the_time_it_actually_happened(
            self, client, written) -> None:
        """"""
        client.post("/api/trace", json={"events": [
            {"kind": "fetch", "at": "2020-01-01T00:00:00.000Z", "path": "/a"},
            {"kind": "fetch", "at": "2020-01-01T00:00:01.500Z", "path": "/b"},
        ]})
        held = [row for row in written() if row["kind"] == "browser.fetch"]
        assert [row["at"] for row in held] == [
            "2020-01-01T00:00:00.000Z", "2020-01-01T00:00:01.500Z"]

        assert all(row.get("got") for row in held)

    def test_an_event_with_no_stamp_of_its_own_is_stamped_here(
            self, client, written) -> None:
        client.post("/api/trace", json={"events": [{"kind": "fetch"}]})
        held = [row for row in written() if row["kind"] == "browser.fetch"][0]
        assert held["at"] != ""
        assert "got" not in held, "there is nothing to distinguish it from"

    def test_the_browser_is_told_where_the_file_is(self, client) -> None:
        answer = client.get("/api/trace").json()
        assert answer["path"].endswith(".ndjson")
        assert isinstance(answer["on"], bool)

class TestTheLadderDocumentRecordsItsOwnShape:
    def test_a_build_names_every_stages_state_and_emptiness(self, client,
                                                            written) -> None:
        """"""
        client.get("/api/setup/ladder")
        built = [row for row in written() if row["kind"] == "ladder.build"]
        assert built, "a ladder was served and nothing recorded its shape"
        stages = built[-1]["stages"]
        assert {"id", "state", "headline", "checks"} <= set(stages[0])

class TestAJobLeavesEvidenceAndNoCredential:
    @pytest.fixture(autouse=True)
    def _clean(self, tmp_path, monkeypatch):
        """"""
        monkeypatch.setattr(jobs, "_file", lambda: tmp_path / "jobs-test.json")
        jobs._jobs.clear()
        yield
        jobs._jobs.clear()

    def _settle(self, kind: str) -> jobs.Job:
        for _ in range(200):
            held = jobs.read(kind)
            if held is not None and held.state in (jobs.DONE, jobs.FAILED):
                return held
            time.sleep(0.02)
        raise AssertionError(f"the {kind} never settled")

    def test_a_token_in_an_exception_never_reaches_the_stored_error(self) -> None:
        """"""
        def broken(progress):
            raise RuntimeError(
                "the download refused: https://civitai.com/api/x?token=deadbeef"
                "deadbeefdeadbeefdeadbeefdeadbeef")

        jobs.start("download", broken)
        held = self._settle("download")
        assert held.state == jobs.FAILED
        assert "deadbeefdeadbeefdeadbeefdeadbeefdeadbeef" not in held.error
        assert "<redacted>" in held.error

    def test_a_thread_cannot_die_without_saying_so(self) -> None:
        """"""
        def hopeless(progress):
            raise MemoryError("out of memory")

        jobs.start("stock", hopeless)
        held = self._settle("stock")
        assert held.state == jobs.FAILED
        assert held.error != ""

    def test_a_result_that_cannot_be_recorded_fails_rather_than_vanishing(
            self) -> None:
        """"""
        class Awkward:
            def keys(self):
                raise ValueError("this dictionary refuses to be one")

        def odd(progress):
            return Awkward()

        jobs.start("download", odd)
        held = self._settle("download")
        assert held.state == jobs.FAILED
        assert "could not be recorded" in held.error
