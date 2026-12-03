""""""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from farm.runpod import jobs
from server.app import create_app

@pytest.fixture
def client():
    with TestClient(create_app()) as made:
        yield made

@pytest.fixture(autouse=True)
def _clean():
    """"""
    yield
    for kind in ("provision", "download", "demo"):
        for _ in range(200):
            held = jobs.read(kind)
            if held is None or held.state != jobs.RUNNING:
                break
            time.sleep(0.02)
        try:
            jobs.forget(kind)
        except jobs.JobError:
            pass

class TestNothingLongIsStartedByReadingIt:
    def test_the_job_endpoint_is_a_get_only(self, client) -> None:
        """"""
        assert client.post("/api/setup/job/provision").status_code == 405

    def test_reading_an_unstarted_job_starts_nothing(self, client) -> None:
        answer = client.get("/api/setup/job/provision").json()
        assert answer["state"] == "none"
        assert jobs.read("provision") is None

class TestNeverStartedIsNotFinished:
    def test_they_are_different_words(self, client) -> None:
        never = client.get("/api/setup/job/provision").json()
        jobs.start("provision", lambda p: {"pod": "abc"})
        for _ in range(50):
            if jobs.read("provision").state != jobs.RUNNING:
                break
            time.sleep(0.02)
        finished = client.get("/api/setup/job/provision").json()
        assert never["state"] == "none" and never["running"] is False
        assert finished["state"] == "done" and finished["running"] is False
        assert never["state"] != finished["state"], (
            "a browser that read these as one would report a provision that "
            "never began as a provision that succeeded"
        )

class TestOnlyOneOfAKindRuns:
    def test_a_second_provision_is_refused_while_the_first_runs(self) -> None:
        """"""
        def slow(progress):
            time.sleep(0.4)
            return {}
        jobs.start("provision", slow)
        with pytest.raises(jobs.JobError) as caught:
            jobs.start("provision", slow)
        assert "already running" in str(caught.value)

    def test_a_running_job_cannot_be_forgotten(self) -> None:
        """"""
        jobs.start("provision", lambda p: time.sleep(0.4))
        with pytest.raises(jobs.JobError):
            jobs.forget("provision")

class TestTheReasonSurvives:
    def test_a_failure_keeps_its_sentence_and_not_a_traceback(self, client) -> None:
        def broken(progress):
            raise RuntimeError("the network volume was not attached")
        jobs.start("provision", broken)
        for _ in range(80):
            held = jobs.read("provision")
            if held is not None and held.state == jobs.FAILED:
                break
            time.sleep(0.02)
        answer = client.get("/api/setup/job/provision").json()
        assert answer["state"] == "failed"
        assert answer["error"] == "the network volume was not attached"
        assert "Traceback" not in answer["error"], (
            "a traceback on a setup screen is a failure with no remedy"
        )

    def test_progress_is_a_sentence_the_work_composed(self, client) -> None:
        def stepped(progress):
            progress.say("Waiting for the machine to answer")
            time.sleep(0.25)
            return {}
        jobs.start("provision", stepped, steps=3)
        time.sleep(0.08)
        answer = client.get("/api/setup/job/provision").json()
        assert answer["running"] is True
        assert answer["step"] == "Waiting for the machine to answer"
        assert answer["steps_total"] == 3
