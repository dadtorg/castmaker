""""""
from __future__ import annotations

import ast
import inspect

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server import app as app_module
from installer import checks
from server import ladder, routes

@pytest.fixture()
def client() -> TestClient:
    return TestClient(app_module.create_app())

class TestItListensWhereItSaysItDoes:
    """"""

    def test_the_host_is_loopback_and_is_a_constant(self) -> None:
        assert app_module.HOST == "127.0.0.1"

    def test_no_source_file_names_the_every_interface_address(self) -> None:
        every_interface = ".".join(["0", "0", "0", "0"])
        for source in Path("server").rglob("*.py"):
            assert every_interface not in source.read_text(encoding="utf-8"), (
                f"{source} names the every-interface address. With no password "
                f"configured, binding it publishes the whole library to the "
                f"network."
            )

class TestItNeverSaysACredential:
    """"""

    def test_a_secret_field_carries_state_and_never_a_value(self) -> None:
        settings = {s.key: "a-value-a-person-would-recognise"
                    for s in ladder.SETTINGS}
        built = ladder.build(settings, this_host="test-host")
        secrets = [field
                   for stage in built["stages"]
                   for field in stage["fields"]
                   if field["secret"]]
        assert secrets, "no secret fields at all: this test would pass vacuously"
        for field in secrets:
            assert field["value"] == ""
            assert field["state"] in {"set", "not set"}

    def test_no_secret_value_reaches_the_ladder_payload_anywhere(self) -> None:
        """"""
        marker = "a-value-a-person-would-recognise"
        secret_keys = [s.key for s in ladder.SETTINGS if s.secret]
        assert secret_keys, "no secret settings: this test would pass vacuously"

        settings = {s.key: (marker if s.secret else "") for s in ladder.SETTINGS}
        built = ladder.build(settings, this_host="test-host")
        assert marker not in repr(built), (
            "a secret's value appears somewhere in the ladder payload"
        )

class TestEveryFailureLeavesAsTheDocumentedEnvelope:
    """"""

    def test_an_unknown_path_answers_the_envelope(self, client: TestClient) -> None:
        answer = client.get("/api/there-is-no-such-route")
        assert answer.status_code == 404
        body = answer.json()
        assert set(body) == {"error"}
        assert set(body["error"]) == {"code", "message", "detail"}
        assert body["error"]["code"] == "not_found"

    def test_a_message_is_a_sentence_rather_than_a_symbol(
            self, client: TestClient) -> None:
        message = client.get("/api/there-is-no-such-route").json()["error"]["message"]
        assert message.strip(), "an empty message tells the screen nothing"
        assert message != message.upper(), (
            "the message looks like a code rather than something to read"
        )

class TestOneSlowRequestCannotStopTheOthers:
    """"""

    def test_every_route_handler_is_synchronous(self) -> None:
        source = inspect.getsource(routes)
        offenders = [
            line.strip()
            for line in source.splitlines()
            if line.startswith("async def ")
        ]
        assert offenders == [], (
            "these handlers run on the event loop, so each one blocks every "
            "other request for as long as it takes: " + "; ".join(offenders)
        )

    def test_nothing_in_the_module_awaits(self) -> None:
        """"""
        tree = ast.parse(inspect.getsource(routes))
        awaited = [
            node.lineno for node in ast.walk(tree)
            if isinstance(node, (ast.Await, ast.AsyncFor, ast.AsyncWith))
        ]
        assert awaited == [], f"await appears at line(s) {awaited}"

class TestConfigurationCannotBeSmuggled:
    """"""

    def test_a_key_that_is_not_a_setting_is_refused(self) -> None:
        assert ladder.setting("PATH") is None
        assert ladder.setting("LD_PRELOAD") is None

    @pytest.mark.parametrize("boundary", [
        "\n", "\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", " ", " ",
    ])
    def test_no_line_boundary_can_ride_inside_a_value(self, boundary: str) -> None:
        """"""
        smuggled = f"http://127.0.0.1:8188{boundary}FARM_TOKEN=never-asked-for"
        with pytest.raises(app_module.ApiError) as refusal:
            routes._written("COMFY_URL", smuggled)
        assert refusal.value.code == "invalid"

    def test_an_ordinary_value_still_writes(self) -> None:
        written = routes._written("COMFY_URL", "http://127.0.0.1:8188")
        assert "127.0.0.1:8188" in written

class TestSavingSurvivesAFileSyncClient:
    """"""

    def test_a_reader_that_lets_go_does_not_lose_the_save(self) -> None:
        import threading
        import time

        directory = Path(tempfile.mkdtemp())
        target = directory / ".env"
        target.write_text("BEFORE=1\n", encoding="utf-8")

        holder = open(target, "r", encoding="utf-8")
        threading.Timer(0.10, holder.close).start()
        try:
            routes._replace_file(target, "AFTER=1\n")
        finally:
            holder.close()

        assert target.read_text(encoding="utf-8") == "AFTER=1\n"
        assert not list(directory.glob("*.tmp")), (
            "a temp file survived the write, so a failed save leaves litter "
            "beside the file it was meant to replace"
        )

    def test_a_save_that_cannot_land_says_so_in_words(self) -> None:
        """"""
        directory = Path(tempfile.mkdtemp())
        target = directory / ".env"
        target.write_text("BEFORE=1\n", encoding="utf-8")

        holder = open(target, "r", encoding="utf-8")
        try:
            routes._replace_file(target, "AFTER=1\n")
        except app_module.ApiError as refusal:
            assert refusal.code == "conflict"
            assert target.name in str(refusal)
            assert target.read_text(encoding="utf-8") == "BEFORE=1\n", (
                "the refusal reported nothing was written, and something was"
            )
        else:

            assert target.read_text(encoding="utf-8") == "AFTER=1\n"
        finally:
            holder.close()
        assert not list(directory.glob("*.tmp"))

class TestTheLadderIsOrderedAndAnswersFromTheChecks:
    """"""

    def test_the_stages_are_the_five_the_screens_expect(self) -> None:
        assert [spec.id for spec in ladder.STAGES] == [
            "machine", "renderer", "stocked", "writer", "first",
        ]

    def test_every_stage_is_numbered_in_rail_order(self) -> None:
        assert [spec.n for spec in ladder.STAGES] == list(
            range(1, len(ladder.STAGES) + 1)
        )

    def test_the_renderer_offers_only_things_that_render(self) -> None:
        """"""
        assert {mode["id"] for mode in ladder.RENDERER_MODES} == {"local", "rented"}

    def test_the_branch_that_works_is_the_one_offered_first(self) -> None:
        """"""
        assert [mode["id"] for mode in ladder.RENDERER_MODES][0] == "rented"

    def test_a_mode_left_in_env_by_an_older_build_lands_closed(self) -> None:
        """"""
        assert ladder.renderer_mode({ladder.MODE_KEY: "simulator"}) == ""
        assert ladder.DEFAULT_MODE == ""
        drawn = ladder.fields_for(
            next(spec for spec in ladder.STAGES if spec.id == "renderer"),
            {}, ladder.DEFAULT_MODE,
        )

        assert [row["name"] for row in drawn if not row["optional"]] == []

    def test_the_rented_branch_answers_about_renting(self) -> None:
        """"""
        document = ladder.build({ladder.MODE_KEY: "rented"}, this_host="x")
        stage = next(one for one in document["stages"]
                     if one["id"] == "renderer")

        assert "127.0.0.1:8188" not in stage["headline"]
        assert "comfyui" not in stage["headline"].lower()

        shown = [str(row["id"]) for row in stage["checks"]]
        assert "adapters" not in shown and "renderer" not in shown
        assert all("8188" not in str(row["value"]) for row in stage["checks"]), (
            "a finding about ComfyUI cannot be this branch's answer"
        )

        assert shown == [], (
            "this branch's questions are asked when their card is on screen"
        )

        assert not any(one["id"] == "probe_renderer" for one in stage["actions"]), (
            "the probe tests ComfyUI, which is how 'start ComfyUI, then check "
            "again' came to be printed under a box for a RunPod key"
        )
        rent = next(one for one in stage["actions"] if one["id"] == "rent_pod")
        assert rent["danger"] is True, (
            "it spends, so it confirms -- and the route asks the questions "
            "before money again before it starts anything"
        )

    def test_nothing_a_first_run_cannot_answer_is_required(self) -> None:
        """"""
        required = {row.key for row in ladder.SETTINGS
                    if row.stage in ("machine", "stocked") and not row.optional}
        assert required == set(), (
            f"{sorted(required)} would be asked before a first frame exists"
        )

    def test_settlement_reads_checks_and_never_a_stored_preference(self) -> None:
        """"""
        source = inspect.getsource(ladder._settlement)
        assert "mode ==" not in source, (
            "settlement is branching on a stored mode again, which is a UI "
            "preference overruling a measurement"
        )

    def test_a_state_is_one_of_the_five_the_client_declares(self) -> None:
        built = ladder.build({}, this_host="test-host")
        allowed = {"done", "current", "todo", "blocked", "degraded"}
        for stage in built["stages"]:
            assert stage["state"] in allowed

    def test_an_unconfigured_machine_is_not_reported_complete(self) -> None:
        built = ladder.build({}, this_host="test-host")
        assert built["complete"] is False
        assert built["current"], "no current stage, so the screen has nowhere to send anyone"

    def test_a_blocked_stage_names_what_blocks_it(self) -> None:
        built = ladder.build({}, this_host="test-host")
        for stage in built["stages"]:
            if stage["state"] == "blocked":
                assert stage["blocked_by"], (
                    f"stage {stage['id']} is blocked and names nothing, which "
                    f"is a dead end on the screen"
                )

class TestAStageThatPassesReadsAsPassing:
    """"""

    def test_no_failure_means_the_line_reports_no_failure(self) -> None:
        results = [
            checks.Result("a", checks.PASS, "fine"),
            checks.Result("b", checks.PASS, "fine"),
            checks.Result("c", checks.NOTE, "off on purpose"),
        ]
        line = ladder._headline(results, blocker=None, frames=0)
        assert line == "All 3 checks on this stage pass."
        for alarming in ("switched off", "did not pass", "warning"):
            assert alarming not in line.lower()

    def test_a_real_failure_is_still_counted(self) -> None:
        """"""
        results = [
            checks.Result("a", checks.PASS, "fine"),
            checks.Result("b", checks.FAIL, "broken", ("fix it",)),
        ]
        line = ladder._headline(results, blocker=None, frames=0)
        assert "1 of 2" in line and "failed" in line
