""""""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from installer import checks, environment
from harness.broken import Broken

EMPTY_PHRASES = (
    "something went wrong",
    "an error occurred",
    "try again",
    "please try again",
    "unknown error",
    "failed",
    "check your settings",
    "contact support",
)

NAMES_A_THING = (
    re.compile(r"\b(npm|python3?|pip|git|chmod|rm|export|wrangler|ssh)\b"),
    re.compile(r"[/\\][\w.\-]+"),                 
    re.compile(r"https?://\S+"),                  
    re.compile(r"\b[A-Z][A-Z0-9_]{4,}\b"),        
)

SAYS_WHAT_TO_DO = re.compile(
    r"\b(wait|try (?:it )?(?:once more|again)|retry|replace it|restart|"
    r"run it again|start again|stop|free|re-?save|install|upgrade|"
    r"press|choose|leave it)\b", re.I)

def names_a_remedy(text: str) -> bool:
    """"""
    if not text or not text.strip():
        return False
    said = text.strip()
    lowered = said.lower().strip(".")
    if any(lowered == phrase for phrase in EMPTY_PHRASES):
        return False
    if any(pattern.search(said) for pattern in NAMES_A_THING):
        return True

    return bool(SAYS_WHAT_TO_DO.search(said)) and len(said) >= 45

def refusal_of(result: checks.Result) -> str:
    """"""
    return "\n".join((result.summary, *result.remedy, result.detail))

def assert_actionable(result: checks.Result, why: str) -> None:
    """"""
    assert result.summary.strip() != "", (
        f"{why}: the check reported {result.status} with an empty summary, "
        f"which is a screen with nothing on it")

    if result.status != checks.FAIL:
        return
    said = refusal_of(result)
    assert names_a_remedy(said), (
        f"{why}: reported {result.status} and said {said!r}, which names no "
        f"command, no path, no address and no setting -- there is nothing for "
        f"an operator to do with it")

@pytest.fixture
def broken(tmp_path, monkeypatch):
    """"""
    root = tmp_path / "checkout"
    root.mkdir()
    data = tmp_path / "runtime"
    made = Broken(root, data, monkeypatch)
    monkeypatch.setattr(environment, "ENV_FILE", root / ".env")
    monkeypatch.setattr(environment, "ENV_TEMPLATE", root / ".env.example")
    monkeypatch.setattr(environment, "ROOT", root)
    monkeypatch.setattr(checks, "WEB", root / "web")
    return made

class TestTheSettingsFile:
    """"""

    def test_no_settings_file_at_all_is_not_an_error(self, broken):
        """"""
        broken.no_env()
        held = environment.load()
        assert isinstance(held, dict)
        assert environment.trouble() == "", (
            "a file that is not there is not a file that could not be read")
        assert held.get("CIVITAI_TOKEN", "") == ""

    def test_a_file_that_is_not_utf8_does_not_raise(self, broken):
        """"""
        broken.env_not_utf8()
        held = environment.load()
        assert isinstance(held, dict), (
            "a settings file this cannot decode has to read as settings it "
            "could not read, never as a crash before the report exists")

    def test_a_key_with_no_value_does_not_raise(self, broken):
        broken.env_key_without_value()
        held = environment.load()
        assert isinstance(held, dict)
        assert held.get("CIVITAI_TOKEN", "") == ""

    def test_a_file_that_cannot_be_read_does_not_raise(self, broken):
        broken.env_unreadable()
        try:
            held = environment.load()
        except PermissionError:
            pytest.fail(
                "an unreadable .env raised out of the first call the installer "
                "makes, which is a traceback where a remedy belongs")
        assert isinstance(held, dict)

class TestNoCheckEverRaises:
    """"""

    def test_every_check_answers_on_a_machine_with_nothing_configured(
            self, broken):
        results = checks.run({})
        assert len(results) >= 7
        for one in results:
            assert_actionable(one, f"check {one.name!r} on a bare machine")

    def test_every_check_answers_with_a_renderer_that_refuses(self, broken):
        """"""
        results = checks.run({"COMFY_URL": "http://127.0.0.1:9"})
        for one in results:
            assert_actionable(one, f"check {one.name!r} against a dead address")

    def test_every_check_answers_with_a_nonsense_address(self, broken):
        for address in ("not-a-url", "http://", "://x", "http://[::1", " "):
            results = checks.run({"COMFY_URL": address})
            for one in results:
                assert_actionable(
                    one, f"check {one.name!r} against address {address!r}")

    def test_a_settings_dict_of_the_wrong_shape_does_not_raise(self, broken):
        """"""
        for odd in ({"COMFY_URL": None}, {"COMFY_URL": 5}, {"COMFY_URL": []}):
            try:
                results = checks.run(dict(odd))  # type: ignore[arg-type]
            except Exception as exc:  # noqa: BLE001 -- that is the finding
                pytest.fail(
                    f"checks.run raised {type(exc).__name__} on {odd!r}; a "
                    f"malformed setting has to become a FAIL row with a "
                    f"remedy, not a traceback")
            for one in results:
                assert one.summary.strip() != ""

    def test_a_failing_check_never_reports_a_remedy_of_nothing(self, broken):
        """"""
        for one in checks.run({}):
            if one.status == checks.FAIL:
                assert one.remedy, (
                    f"{one.name} failed and named no remedy, which is the "
                    f"'description of the problem and a shrug' the README "
                    f"promises never to print")

class TestTheRuntimeDirectory:
    def test_a_missing_one_is_reported_or_made(self, broken):
        broken.runtime_directory_missing()
        one = checks.check_runtime_directory({"FARM_DATA": str(broken.data)})
        assert_actionable(one, "a runtime directory that is not there")

    def test_an_unwritable_one_is_reported_with_the_path(self, broken):
        broken.runtime_directory_unwritable()
        one = checks.check_runtime_directory({"FARM_DATA": str(broken.data)})
        assert one.status != checks.PASS, (
            "a directory that cannot be written to was reported as usable")
        assert str(broken.data) in refusal_of(one), (
            "the refusal has to name the directory, or there is nothing to fix")

    def test_one_inside_the_checkout_is_refused(self, broken):
        """"""
        broken.runtime_directory_inside_the_checkout()
        from installer import runtime
        from server import app

        broken.monkeypatch.setattr(runtime, "ROOT", broken.root)
        said = app.startup_refusal({"FARM_DATA": str(broken.root / "runtime")})
        assert said != "", (
            "a runtime directory inside the checkout has to stop the server; "
            "a live SQLite file in a file-sync folder corrupts")
        assert names_a_remedy(said), (
            f"the refusal names nothing actionable: {said!r}")

class TestARecordFromADeadProcess:
    """"""

    @pytest.fixture(autouse=True)
    def _isolate(self, broken, monkeypatch):
        from farm.runpod import jobs

        monkeypatch.setattr(jobs, "_file", lambda: broken.data / "jobs-test.json")
        jobs._jobs.clear()
        yield
        jobs._jobs.clear()

    def test_a_running_record_becomes_a_failure_that_says_why(self, broken):
        from farm.runpod import jobs

        broken.job_record("stock", "running", step="Waiting for a login")
        jobs._load()
        held = jobs.read("stock")
        assert held is not None
        assert held.state == jobs.FAILED, (
            "a record from a dead process still reading `running` shows a "
            "spinner that never ends")
        assert names_a_remedy(held.error), (
            f"the interrupted-run message names nothing actionable: "
            f"{held.error!r}")

    def test_it_points_at_the_machine_that_may_still_be_billing(self, broken):
        """"""
        from farm.runpod import jobs

        broken.job_record("provision", "running")
        jobs._load()
        held = jobs.read("provision")
        assert held is not None
        assert "runpod.io" in held.error.lower(), (
            "an interrupted provision has to point at the provider's console; "
            "a machine may be billing and nothing else will say so")

    def test_a_corrupt_record_file_does_not_stop_the_server(self, broken):
        from farm.runpod import jobs

        broken.job_file_corrupt()
        jobs._load()          
        assert jobs.read("stock") is None

    def test_a_kind_this_build_does_not_know_is_ignored_not_fatal(self, broken):
        """"""
        from farm.runpod import jobs

        broken.job_record_of_an_unknown_kind()
        jobs._load()          
        assert jobs.read("teleport") is not None

class TestTheProviderRefusing:
    """"""

    def test_no_key_is_refused_before_anything_is_asked(self, broken):
        from farm.runpod import client

        with pytest.raises(client.RentedError) as raised:
            client.Rented("")
        assert names_a_remedy(str(raised.value)), (
            "the no-key refusal has to name where a key is made")

    def test_a_blank_key_is_refused_the_same_way(self, broken):
        from farm.runpod import client

        for empty in ("", "   ", "\t", "\n"):
            with pytest.raises(client.RentedError):
                client.Rented(empty)

    @pytest.mark.parametrize("status,word", [(401, "key"), (429, "wait")])
    def test_a_refusal_is_translated_into_something_actionable(
            self, broken, status, word):
        broken.provider(status=status)
        from farm.runpod import client

        stub = client.Rented("rpa_" + "x" * 20)
        with pytest.raises(client.RentedError) as raised:
            stub.pods()
        assert names_a_remedy(str(raised.value))
        assert word in str(raised.value).lower()

    def test_an_unreachable_provider_says_it_is_the_network(self, broken):
        """"""
        broken.provider(reachable=False)
        from farm.runpod import client

        stub = client.Rented("rpa_" + "x" * 20)
        with pytest.raises(client.RentedError) as raised:
            stub.pods()
        assert "network" in str(raised.value).lower()

class TestTheDiskCardLooksAtTheAccount:
    """"""

    def _stub(self, broken, volumes):
        from farm.runpod import fleet

        class Account:
            def volumes(self):
                return list(volumes)

        broken.monkeypatch.setattr(fleet, "_provider", lambda *a, **k: Account())

    def _rows(self):
        from farm.runpod import preflight

        return {one.id: one for one in preflight.disk_check({}).rows}

    def test_a_disk_that_exists_is_said_to_exist(self, broken):
        self._stub(broken, [{"name": "castden", "size": 50,
                             "dataCenterId": "EU-RO-1"}])
        held = self._rows()["disk.now"]
        said = held.said if hasattr(held, "said") else held.summary
        assert "50" in said and "EU-RO-1" in said, (
            "the row has to name the disk it found, or it is a reassurance "
            "rather than a reading")
        assert "already" in said.lower()

    def test_no_disk_says_so_rather_than_staying_silent(self, broken):
        self._stub(broken, [])
        held = self._rows()["disk.now"]
        said = held.said if hasattr(held, "said") else held.summary
        assert said.strip() != ""
        assert "50 GB in" not in said, (
            "a card with no disk must not describe one")

    def test_somebody_elses_volume_is_not_read_as_ours(self, broken):
        """"""
        self._stub(broken, [{"name": "someone-elses", "size": 500,
                             "dataCenterId": "US-MD-1"}])
        held = self._rows()["disk.now"]
        said = held.said if hasattr(held, "said") else held.summary
        assert "500" not in said and "US-MD-1" not in said

    def test_a_provider_that_cannot_be_asked_says_that(self, broken):
        """"""
        from farm.runpod import fleet

        def refuse(*a, **k):
            raise fleet.ProvisionError("the network is down")

        broken.monkeypatch.setattr(fleet, "_provider", refuse)
        held = self._rows()["disk.now"]
        said = held.said if hasattr(held, "said") else held.summary
        assert "could not ask" in said.lower()
        assert "none yet" not in said.lower()

    def test_the_measured_row_comes_first(self, broken):
        """"""
        self._stub(broken, [{"name": "castden", "size": 50,
                             "dataCenterId": "EU-RO-1"}])
        from farm.runpod import preflight

        assert preflight.disk_check({}).rows[0].id == "disk.now"

    def test_the_button_never_claims_the_disk_is_unfinished(self):
        """"""
        import re

        source = Path("server/ladder.py").read_text(encoding="utf-8")

        found = re.search(r"label = \(([^)]*)\)\n", source)
        assert found is not None, "the label moved; this test must follow it"
        label = found.group(1)
        assert "Finish setting up the disk" not in label, (
            "the label asserted incompleteness about a disk that had just been "
            "filled, and the operator pressed it and rented a second machine")
        assert "Top up the disk" in label
        for overclaim in ("Disk ready", "Disk is ready", "Ready", "Done"):
            assert overclaim not in label, (
                f"{overclaim!r} claims a state nobody measured -- opening a "
                f"disk needs a machine")

class TestNoScreenRendersEmpty:
    """"""

    BRANCHES = (
        {},
        {"SETUP_RENDERER_MODE": "rented"},
        {"SETUP_RENDERER_MODE": "local"},
        {"SETUP_RENDERER_MODE": "rented", "COMFY_URL": "http://127.0.0.1:9"},
        {"SETUP_RENDERER_MODE": "local", "COMFY_URL": "http://127.0.0.1:9"},
        {"SETUP_RENDERER_MODE": "rented", "RUNPOD_API_KEY": "rpa_" + "x" * 20},
        {"COMFY_URL": "not-a-url"},
    )

    def test_every_stage_in_every_branch_says_something(self, broken):
        from server import ladder

        for settings in self.BRANCHES:
            built = ladder.build(dict(settings), this_host="test")
            stages: list[dict[str, Any]] = built["stages"]  # type: ignore[assignment]
            for stage in stages:
                said = (stage["headline"] or "") + "".join(
                    str(one) for one in stage["checks"])
                controls = list(stage["actions"]) + list(stage["modes"])
                assert said.strip() != "" or controls, (
                    f"stage {stage['id']!r} under {settings!r} carries no "
                    f"headline, no checks, no actions and no choices")

    def test_the_stage_the_operator_is_on_always_carries_something(self, broken):
        from server import ladder

        for settings in self.BRANCHES:
            built = ladder.build(dict(settings), this_host="test")
            stages: list[dict[str, Any]] = built["stages"]  # type: ignore[assignment]
            current = [one for one in stages if one["state"] == "current"]
            for stage in current:
                assert (stage["headline"].strip() != ""
                        or stage["checks"]
                        or stage["actions"]
                        or stage["modes"]), (
                    f"the CURRENT stage {stage['id']!r} under {settings!r} is "
                    f"blank -- this is incident #1, exactly")

    def test_building_it_never_raises_whatever_the_settings(self, broken):
        from server import ladder

        odd = (
            {"SETUP_RENDERER_MODE": "teleport"},
            {"SETUP_RENDERER_MODE": ""},
            {"COMFY_URL": "://"},
            {"FARM_DATA": "/does/not/exist/anywhere"},
        )
        for settings in odd:
            try:
                ladder.build(dict(settings), this_host="test")
            except Exception as exc:  # noqa: BLE001 -- that is the finding
                pytest.fail(
                    f"ladder.build raised {type(exc).__name__} on {settings!r}; "
                    f"this is the whole install screen, and it answers on a "
                    f"machine where nothing is configured or it answers nowhere")
