""""""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import subprocess

from farm.runpod import client, preflight, fleet
from server import report
from farm.runpod.client import Rented, RentedError
from server import ladder

KEY = "rpa_a_key_that_must_never_appear_in_a_message"

# The app reads its settings over the process environment, so its data folder is always
# known (Windows has no default without LOCALAPPDATA). Hand-built settings carry the same.
def _as_the_app_reads(settings: dict[str, str]) -> dict[str, str]:
    return {"FARM_DATA": os.environ["FARM_DATA"], **settings}

class _Provider(BaseHTTPRequestHandler):
    balance = 25.0
    mode = "full"

    keys: list[str] = []

    def log_message(self, *a):  # noqa: ANN002, ANN003
        pass

    def _send(self, code, body):
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _ok(self):
        return (self.headers.get("Authorization", "").startswith("Bearer ")
                and _Provider.mode != "badkey")

    def do_GET(self):  # noqa: N802
        if not self._ok():
            return self._send(401, {"error": "unauthorized"})
        if self.path == "/v2/catalog/gpus":
            return self._send(200, {"items": [{
                "id": "NVIDIA GeForce RTX 4090", "name": "RTX 4090",
                "memory": 24, "availability": "MEDIUM",
                "price": {"secure": 0.74, "community": 0.34}}]})
        if self.path == "/v2/account/ssh-keys":
            if _Provider.mode == "readonly":
                return self._send(403, {"error": "scoped to read"})
            return self._send(200, {"keys": list(_Provider.keys)})
        if self.path == "/v2/pods":
            if _Provider.mode == "readonly":
                return self._send(403, {"error": "scoped to read"})
            return self._send(200, {"items": []})
        return self._send(404, {"error": "no"})

    def do_PUT(self):  # noqa: N802
        """"""
        if not self._ok():
            return self._send(401, {"error": "unauthorized"})
        length = int(self.headers.get("content-length") or 0)
        try:
            sent = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return self._send(400, {"error": "not json"})
        if self.path != "/v2/account/ssh-keys":
            return self._send(404, {"error": "no"})
        if set(sent) != {"keys"} or not isinstance(sent["keys"], list):
            return self._send(422, {"error": "keys must be an array"})
        if not all(isinstance(one, str) and one.split()[0].startswith(
                ("ssh-", "ecdsa-", "sk-")) for one in sent["keys"]):
            return self._send(422, {"error": "not an authorized_keys line"})
        _Provider.keys = list(sent["keys"])
        return self._send(200, {"keys": list(_Provider.keys)})

    def do_POST(self):  # noqa: N802
        if not self._ok():
            return self._send(401, {"error": "unauthorized"})
        length = int(self.headers.get("content-length") or 0)
        self.rfile.read(length)
        return self._send(200, {"data": {"myself": {
            "clientBalance": _Provider.balance}}})

@pytest.fixture(autouse=True)
def no_real_sources(monkeypatch):
    """"""
    monkeypatch.setattr("farm.runpod.fetch.reachable",
                        lambda source, token="", **_: "")

@pytest.fixture(autouse=True)
def _qualified_release(monkeypatch):
    """"""
    monkeypatch.setattr(preflight, "release_row", lambda: preflight.Row(
        "release", "Renderer release", preflight.PASS,
        "Rented renderer release test-fixture is qualified."))

@pytest.fixture
def refused_source(monkeypatch):
    """"""
    def answer(source, token="", **_):
        from farm.runpod import fetch

        return (fetch.Reach("the CIVITAI_TOKEN was refused", certain=True)
                if source.gated else fetch.Reach())
    monkeypatch.setattr("farm.runpod.fetch.reach", answer)

@pytest.fixture
def every_source_serves(monkeypatch):
    """"""
    def answer(source, token="", **_):
        from farm.runpod import fetch

        return fetch.Reach()
    monkeypatch.setattr("farm.runpod.fetch.reach", answer)

@pytest.fixture
def one_source_unwell(monkeypatch):
    """"""
    def answer(source, token="", **_):
        from farm.runpod import fetch

        return (fetch.Reach("the source answered HTTP 503")
                if source.gated else fetch.Reach())
    monkeypatch.setattr("farm.runpod.fetch.reach", answer)

@pytest.fixture
def api(monkeypatch):
    """"""
    from fastapi.testclient import TestClient

    from server.app import create_app

    monkeypatch.setattr("installer.environment.load", lambda: _as_the_app_reads({}))
    monkeypatch.setattr("server.routes.environment.load", lambda: _as_the_app_reads({}))
    with TestClient(create_app()) as made:
        yield made

@pytest.fixture
def with_disk(monkeypatch):
    """"""
    monkeypatch.setattr("farm.runpod.fleet.stocked", lambda s, **k: True)

@pytest.fixture
def provider(monkeypatch):
    server = HTTPServer(("127.0.0.1", 0), _Provider)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    monkeypatch.setattr(client, "REST", f"http://127.0.0.1:{port}/v2")
    monkeypatch.setattr(client, "GRAPHQL", f"http://127.0.0.1:{port}/graphql")
    _Provider.balance, _Provider.mode, _Provider.keys = 25.0, "full", []
    yield _Provider
    server.shutdown()
    server.server_close()

class TestNothingIsAskedOfAProviderWithoutAKey:
    def test_an_empty_key_is_refused_before_a_request_is_made(self) -> None:
        """"""
        with pytest.raises(RentedError) as caught:
            Rented("   ")
        assert "no runpod api key" in str(caught.value).lower()

    def test_both_key_questions_say_so_rather_than_inventing_a_failure(self) -> None:
        report = preflight.run({})
        credit = next(r for r in report.rows if r.id == "credit")
        rights = next(r for r in report.rows if r.id == "rights")
        for row in (credit, rights):
            assert row.status == preflight.FAIL
            assert "no runpod api key" in row.summary.lower()
            assert "console.runpod.io" in row.fix

class TestTheKeyNeverReachesAMessage:
    def test_a_refusal_does_not_carry_it(self, provider) -> None:
        """"""
        provider.mode = "badkey"
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        for row in report.rows:
            assert KEY not in row.summary
            assert KEY not in row.fix

    def test_the_client_does_not_repr_it(self, provider) -> None:
        assert KEY not in repr(Rented(KEY))

class TestEveryQuestionIsAskedIndependently:
    def test_no_credit_does_not_stop_the_key_being_classified(self, provider) -> None:
        """"""
        provider.balance = 0.40
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        assert not report.ready
        assert next(r for r in report.rows if r.id == "credit").status == preflight.FAIL
        assert next(r for r in report.rows if r.id == "rights").status == preflight.PASS

    def test_a_read_only_key_passes_credit_and_fails_rights(self, provider) -> None:
        provider.mode = "readonly"
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        assert next(r for r in report.rows if r.id == "credit").status == preflight.PASS
        rights = next(r for r in report.rows if r.id == "rights")
        assert rights.status == preflight.FAIL
        assert "cannot rent" in rights.fix

    def test_the_download_tokens_are_not_reported_here(self, provider) -> None:
        """"""
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        assert [row.id for row in report.rows] == [
            "release", "credit", "rights", "downloads", "checked"]

        row = next(r for r in report.rows if r.id == "downloads")
        assert "civitai" in (row.summary + row.fix).lower()

    def test_they_are_asked_where_their_boxes_are(self) -> None:
        stocked = [row.key for row in ladder.SETTINGS if row.stage == "stocked"]
        assert "CIVITAI_TOKEN" in stocked and "HUGGINGFACE_TOKEN" in stocked

class TestThePriceIsStatedBeforeAnythingCanBePressed:
    def test_the_cheapest_usable_card_and_its_hourly_rate(self, provider) -> None:
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        assert report.cheapest is not None
        assert report.cheapest.cheapest == pytest.approx(0.34)

    def test_a_cloud_that_does_not_offer_a_card_is_not_a_price_of_zero(self) -> None:
        """"""
        card = client.Gpu("x", "x", 80, secure_price=1.89, community_price=0.0,
                          availability="LOW")
        assert card.cheapest == pytest.approx(1.89)

    def test_the_ladder_prints_it_on_the_rented_branch(self, provider, with_disk) -> None:

        rows = ladder._preflight_rows(
            {"RUNPOD_API_KEY": KEY, "CIVITAI_TOKEN": "civitai-token",
             "RUNPOD_VOLUME_ID": "vol1"})
        price = next(r for r in rows if r["id"] == "renderer.price")
        assert "/hour" in str(price["value"])
        assert "KEEPS RUNNING" in str(price["fix"])

class TestTheBranchDrawsWhatItCanActuallyUse:
    def test_the_key_is_asked_for_now_that_it_answers_something(self) -> None:
        assert ladder.preflight_available() is True
        stage = next(one for one in
                     ladder.build(_as_the_app_reads({ladder.MODE_KEY: "rented"}), this_host="x")["stages"]
                     if one["id"] == "renderer")
        assert "RUNPOD_API_KEY" in [row["name"] for row in stage["fields"]]

    def test_the_route_refuses_to_spend_on_an_unanswered_question(
            self, api) -> None:
        """"""
        for kind in ("rent_pod", "stock_drive"):
            answer = api.post("/api/setup/tasks",
                              json={"kind": kind, "confirm": kind})
            assert answer.status_code >= 400, f"{kind} spent without a key"
            assert "refused before anything started" in \
                answer.json()["error"]["message"]

class TestAStoredCredentialLooksStored:
    def test_the_box_says_so_without_saying_what_it_holds(self, with_disk) -> None:
        """"""

        stage = next(one for one in ladder.build(_as_the_app_reads(
            {ladder.MODE_KEY: "rented", "RUNPOD_API_KEY": KEY,
             "CIVITAI_TOKEN": "civitai-token", "RUNPOD_VOLUME_ID": "vol1"}),
            this_host="x")["stages"] if one["id"] == "renderer")
        box = next(row for row in stage["fields"]
                   if row["name"] == "RUNPOD_API_KEY")
        assert box["state"] == "set"
        assert box["value"] == "", "the value never leaves this server"
        assert "stored" in str(box["placeholder"]).lower()
        assert KEY not in str(box["placeholder"])

    def test_an_unset_one_says_nothing_of_the_kind(self) -> None:
        stage = next(one for one in ladder.build(_as_the_app_reads(
            {ladder.MODE_KEY: "rented"}), this_host="x")["stages"]
            if one["id"] == "renderer")
        box = next(row for row in stage["fields"]
                   if row["name"] == "RUNPOD_API_KEY")
        assert box["state"] == "not set"
        assert "stored" not in str(box["placeholder"]).lower()

class TestTheDiskIsFilledBeforeAnyCardIsRented:
    """"""

    def test_the_drive_screen_comes_before_the_card(self, provider, monkeypatch) -> None:
        monkeypatch.setattr(ladder, "_machine_busy", lambda settings: False)
        settings = {ladder.MODE_KEY: "rented", "RUNPOD_API_KEY": KEY,
                    "CIVITAI_TOKEN": "civitai-token"}

        stage = next(one for one in ladder.build(_as_the_app_reads(settings), this_host="x")["stages"]
                     if one["id"] == "renderer")
        offered = [one["id"] for one in stage["actions"]]
        assert offered.index("stock_drive") < offered.index("rent_pod")

    def test_stocking_spends_so_it_waits_for_the_same_questions(self, monkeypatch) -> None:
        """"""
        monkeypatch.setattr(ladder, "_machine_busy", lambda settings: False)
        stage = next(one for one in ladder.build(_as_the_app_reads(
            {ladder.MODE_KEY: "rented"}), this_host="x")["stages"]
            if one["id"] == "renderer")
        stock = next(a for a in stage["actions"] if a["id"] == "stock_drive")
        assert stock["danger"] is True, "it spends; it confirms like renting"

    def test_a_cpu_flavour_is_priced_per_vcpu_and_pinned(self) -> None:
        """"""
        from farm.runpod import fleet

        class Cat(fleet.Provider):
            def __init__(self) -> None:
                super().__init__(KEY)

            def cpus(self):
                return [{"id": "cpu3c", "name": "Compute-Optimized",
                         "price": {"securePerVcpu": 0.03}},
                        {"id": "cpu5m", "name": "Memory-Optimized",
                         "price": {"securePerVcpu": 0.065}}]

        found = fleet._cpu_candidates(Cat(), "EU-RO-1")
        assert found, "no flavour was offered"
        assert all(one.datacenter == "EU-RO-1" for one in found)
        cheapest = found[0]
        assert cheapest.gpu == "cpu3c"
        assert cheapest.hourly == pytest.approx(0.03 * fleet.STOCK_VCPU)
        assert cheapest.memory_gb == 0, (
            "there is no card; a number here would read as one"
        )

    def test_stocking_climbs_the_free_rungs_and_stops(self) -> None:
        from farm.runpod import managed_walk

        climbed = [s.id for s in managed_walk.STOCK_STEPS]
        assert climbed[-1] == "models", (
            "stocking ends when the files are down; the renderer and its proof "
            "frame are what need a card"
        )
        assert "renderer" not in climbed and "proof" not in climbed

        assert managed_walk.stock_steps() < managed_walk.steps()

class TestTheCardsDescribeWhatPressingThemDoes:
    def test_renting_no_longer_says_it_is_unavailable(self) -> None:
        """"""
        rented = next(one for one in ladder.RENDERER_MODES
                      if one["id"] == "rented")
        assert "not in this build" not in rented["detail"].lower()
        assert "rent" in rented["detail"].lower()

    def test_a_compulsory_token_does_not_say_only_if(self) -> None:
        """"""
        row = next(one for one in ladder.SETTINGS
                   if one.key == "CIVITAI_TOKEN")
        drawn = ladder._required_placeholder(row, {})
        assert "only" not in drawn.lower()

class TestTheNumbersSayWhenTheyWereRead:
    """"""

    def test_a_read_is_stamped_with_the_time_it_happened(self, provider) -> None:
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        when = next(row for row in report.rows if row.id == "checked")
        assert when.status == preflight.PASS
        assert ":" in when.summary, "a time, not a description of one"
        assert len(when.summary) < 20, (
            "the time and nothing else -- what was here explained why it is "
            "live, which is a note to whoever built this rather than something "
            "the operator needs to read on every look"
        )

    def test_it_is_last_so_it_reads_as_a_footer(self, provider) -> None:
        report = preflight.run({"RUNPOD_API_KEY": KEY})
        assert report.rows[-1].id == "checked"

    def test_nothing_is_cached_between_reads(self, provider) -> None:
        """"""
        provider.balance = 25.0
        first = preflight.run({"RUNPOD_API_KEY": KEY})
        provider.balance = 3.0
        second = preflight.run({"RUNPOD_API_KEY": KEY})
        assert first.balance == pytest.approx(25.0)
        assert second.balance == pytest.approx(3.0), (
            "a cached balance would still say 25 and the operator would be "
            "deciding on a number that is no longer true"
        )

class TestTheTokenIsAskedToProveItself:
    """"""

    def test_a_working_token_is_reported_per_file(
            self, every_source_serves) -> None:
        """"""
        summary = preflight.downloads({"CIVITAI_TOKEN": "a-token"})
        assert summary.status == preflight.PASS

        rows = preflight.files({"CIVITAI_TOKEN": "a-token"})
        assert len(rows) == 5, "one row per model file the drop-in names"
        assert all(row.status == preflight.PASS for row in rows)
        assert all(row.label.endswith(".safetensors") for row in rows), (
            "the row is named for the file, so a failure names itself"
        )
        assert all(row.summary == "" for row in rows), (
            "the dot beside the name is already the answer; a line saying "
            "Reachable under each turns seven files into fourteen lines"
        )

    def test_a_refused_file_names_itself_and_keeps_the_setting_case(
            self, refused_source) -> None:
        """"""
        rows = preflight.files({"CIVITAI_TOKEN": "wrong"})
        bad = [row for row in rows if row.status == preflight.FAIL]
        assert bad, "the fixture refuses every gated file"
        assert any("CIVITAI_TOKEN" in row.summary for row in bad)

    def test_a_refused_token_is_caught_before_anything_is_rented(
            self, refused_source) -> None:
        """"""
        row = preflight.downloads({"CIVITAI_TOKEN": "wrong"})
        assert row.status == preflight.FAIL

        assert "DarkestDnDKrea2Raw.safetensors" in row.summary
        assert "CIVITAI_TOKEN" in row.summary
        assert "Nothing was downloaded to find this out" in row.fix
        
        refused = [one for one in preflight.files({"CIVITAI_TOKEN": "wrong"})
                   if one.status == preflight.FAIL]
        assert refused and any("CIVITAI_TOKEN" in one.summary for one in refused)

    def test_a_missing_token_is_refused_before_a_request_is_made(self) -> None:
        """"""
        row = preflight.downloads({})
        assert row.status == preflight.FAIL
        assert "need an account" in row.summary

    def test_nothing_is_downloaded_to_answer_it(self) -> None:
        """"""
        source = Path("farm/runpod/fetch.py").read_text(encoding="utf-8")
        probe = source[source.index("def reach("):]
        probe = probe[:probe.index("\ndef reachable(")]
        assert "bytes=0-0" in probe
        assert "_NoRedirect" in probe

class TestOneCardOneCheck:
    """"""

    def test_the_runpod_check_asks_nothing_of_the_download_sources(
            self, provider, monkeypatch) -> None:
        asked: list[str] = []
        monkeypatch.setattr(
            "farm.runpod.fetch.reachable",
            lambda source, token="", **_: asked.append(source.url) or "")
        report = preflight.account({"RUNPOD_API_KEY": KEY})
        assert [row.id for row in report.rows] == ["release", "credit", "rights", "checked"]
        assert asked == [], (
            "a screen about a RunPod key must not wait on Civitai"
        )

    def test_the_download_check_asks_nothing_of_the_account(
            self, provider, monkeypatch) -> None:
        provider.mode = "badkey"      
        report = preflight.downloads_check({"CIVITAI_TOKEN": "a-token"})
        ids = [row.id for row in report.rows]
        assert "credit" not in ids and "rights" not in ids

        assert "downloads" not in ids and "checked" not in ids
        assert sum(1 for one in ids if one.startswith("file.")) == 5
        assert len(ids) == 5

    def test_the_two_account_reads_are_made_together(self) -> None:
        """"""
        source = Path("farm/runpod/preflight.py").read_text(encoding="utf-8")
        body = source[source.index("def account("):source.index("def run(")]
        assert "ThreadPoolExecutor" in body

    def test_a_check_nobody_offers_is_refused(self, api) -> None:
        answer = api.get("/api/setup/check/everything")
        assert answer.status_code >= 400
        assert "is not something this checks" in answer.json()["error"]["message"]

class TestACardThatSpendsExplainsItself:
    """"""

    def test_the_disk_card_says_what_how_much_and_what_it_leaves(self) -> None:
        rows = preflight.disk_check({}).rows
        said = " ".join(row.summary for row in rows)
        assert "model files" in said, "what goes on it"
        assert "GB" in said, "how big"
        assert "no graphics card" in said.lower(), "why it is cheap"
        assert "an hour" in said, "what the machine costs"
        assert "by the day" in said, "what the disk costs after"
        assert "carries on" in said, "what stopping means"

    def test_it_costs_nothing_to_say(self, monkeypatch) -> None:
        """"""
        monkeypatch.setattr(
            "farm.runpod.fetch.reachable",
            lambda *a, **k: pytest.fail("the disk card must not reach a source"))
        preflight.disk_check({})

    def test_the_machine_card_states_the_bill_before_the_button(
            self, provider) -> None:
        rows = preflight.machine_check({"RUNPOD_API_KEY": KEY}).rows
        said = " ".join(row.summary for row in rows)
        assert "an hour" in said
        assert "KEEPS RUNNING" in said, (
            "a crash does not stop a rented machine, and the card that rents "
            "one has to say so before it is pressed"
        )

    def test_with_no_key_it_says_that_rather_than_a_price(self) -> None:
        rows = preflight.machine_check({}).rows
        assert rows[0].status == preflight.FAIL
        assert "No RunPod API key" in rows[0].summary

class TestTheCornerWidgetOnlySpeaksAboutAMachine:
    """"""

    def test_a_fresh_install_has_nothing_to_report(self) -> None:
        machine = fleet.state({})
        assert machine.pod_id == ""
        assert machine.anomaly == "", (
            "not configured is not an anomaly; with no key nothing has ever "
            "been rented and nothing is billing"
        )

    def test_whitespace_is_no_key_rather_than_a_broken_one(self) -> None:
        machine = fleet.state({"RUNPOD_API_KEY": "   "})
        assert machine.anomaly == ""

    def test_a_key_that_cannot_be_read_is_still_an_anomaly(
            self, provider) -> None:
        """"""
        _Provider.mode = "badkey"
        machine = fleet.state({"RUNPOD_API_KEY": KEY})
        assert machine.anomaly != ""

    def test_no_sentence_tells_anybody_to_paste_something_above(self) -> None:
        """"""
        source = (Path(fleet.__file__).read_text(encoding="utf-8"))
        assert "paste it in above" not in source

class TestABoxSaysWhereItsValueIsMade:
    """"""

    def test_the_runpod_key_names_its_page(self) -> None:
        row = next(one for one in ladder.SETTINGS
                   if one.key == "RUNPOD_API_KEY")
        assert row.where == preflight.KEY_PAGE

    def test_every_fetched_credential_has_one(self) -> None:
        for key in ("RUNPOD_API_KEY", "CIVITAI_TOKEN", "HUGGINGFACE_TOKEN"):
            row = next(one for one in ladder.SETTINGS if one.key == key)
            assert row.where.startswith("https://"), key

    def test_it_reaches_the_browser(self) -> None:

        drawn = ladder.build(_as_the_app_reads({ladder.MODE_KEY: "rented"}),
                             this_host="test").get("stages", [])
        renderer = next(one for one in drawn if one["id"] == "renderer")
        field = next(one for one in renderer["fields"]
                     if one["name"] == "RUNPOD_API_KEY")
        assert field["where"] == preflight.KEY_PAGE

class TestTheBrowserIsToldWhichJobsExist:
    def test_every_task_names_a_job_the_walk_polls(self) -> None:
        """"""
        from server import routes

        assert set(routes._job_kinds()) == set(routes.JOB_FOR.values())
        for kind in routes.TASK_KINDS:
            if kind in routes.JOB_FOR:
                assert routes.JOB_FOR[kind] in routes._job_kinds(), kind

class TestASourceHavingABadMinuteDoesNotRefuseARun:
    """"""

    def test_it_is_reported_and_does_not_block(self, one_source_unwell) -> None:
        row = preflight.downloads({"CIVITAI_TOKEN": "a-token"})
        assert row.status == preflight.NOTE
        assert "HTTP 503" in row.summary
        assert "does not stop the setup" in row.fix

    def test_the_whole_report_still_says_go(self, provider,
                                            one_source_unwell) -> None:
        """"""
        report = preflight.run({"RUNPOD_API_KEY": KEY,
                                "CIVITAI_TOKEN": "a-token"})
        assert report.ready, [row.summary for row in report.blocking]

    def test_a_refused_token_still_stops_it(self, provider,
                                            refused_source) -> None:
        report = preflight.run({"RUNPOD_API_KEY": KEY,
                                "CIVITAI_TOKEN": "wrong"})
        assert not report.ready

    def test_the_file_rows_mark_it_as_a_warning_not_a_failure(
            self, one_source_unwell) -> None:
        rows = preflight.files({"CIVITAI_TOKEN": "a-token"})
        unwell = [one for one in rows if one.status != preflight.PASS]
        assert unwell
        assert all(one.status == preflight.NOTE for one in unwell)

class TestAFailureCanBeReportedWithoutLeakingAnything:
    """"""

    def test_a_runpod_key_never_survives_the_report(self) -> None:
        said = report.redact(
            f"tried {KEY} and Authorization: Bearer {KEY}")
        assert KEY not in said
        assert "rpa_<redacted>" in said
        assert "Bearer <redacted>" in said

    def test_a_civitai_token_never_survives(self) -> None:
        """"""
        assert "deadbeef" not in report.redact("deadbeef" * 4)

    def test_a_token_in_a_query_string_never_survives(self) -> None:
        """"""
        said = report.redact(
            "https://civitai.com/api/download/models/1?token=abc123XYZ&x=1")
        assert "abc123XYZ" not in said
        assert "token=<redacted>" in said
        assert "&x=1" in said, "only the credential goes"

    def test_the_operators_own_name_goes_too(self) -> None:
        """"""
        home = str(Path.home())
        assert report.redact(f"{home}/castden/keys/runpod") \
            == "~/castden/keys/runpod"

    def test_the_report_says_the_version_and_the_machine(self) -> None:
        text = report.build()
        for heading in ("CASTDEN", "THIS COMPUTER", "SETTINGS",
                        "WHERE THE SETUP GOT TO", "BACKGROUND WORK",
                        "LAST CALLS TO RUNPOD", "HOW WE REACH A MACHINE"):
            assert heading in text, heading

    def test_the_report_finds_the_disk_the_installation_made(self, monkeypatch) -> None:
        from farm.runpod import managed_control, fleet
        from server import ladder

        monkeypatch.setattr(ladder, "renting_automated", lambda: True)
        monkeypatch.setattr(managed_control, "state", lambda settings: {
            "pod_id": "", "status": "", "hourly": 0.0, "anomaly": "",
            "volume": {"id": "vol1", "size_gb": 50, "data_center": "EUR-IS-1"}})
        monkeypatch.setattr(fleet, "state", lambda settings: pytest.fail("the older record never saw this disk"))
        assert any("vol1 50 GB in EUR-IS-1" in line for line in report._pod({}))

    def test_the_report_says_what_the_installation_did(self, tmp_path, monkeypatch) -> None:
        from installer.managed.orchestrator import save_json
        from installer.managed.store import ManagedStore

        monkeypatch.setenv("FARM_DATA", str(tmp_path / "data"))
        store = ManagedStore.initialize(tmp_path / "data")
        run = store.start_run()
        save_json(store.directory / "runs" / run["id"] / "plan.json",
                  {"data_center": "EUR-IS-1", "render": [{"id": "NVIDIA GeForce RTX 4090"}]})
        for number in range(15):
            store.event(run["id"], "renderer", f"message {number}")
        lines = report._installation({})
        assert lines[0].startswith("run ")
        assert lines[1].startswith("set up       no: This computer has no record of its disk.")
        assert lines[2] == "plan         EUR-IS-1: NVIDIA GeForce RTX 4090"
        assert len(lines) == 15 and lines[-1].endswith("message 14")

    def test_the_report_says_when_and_where_a_failure_happened(self, monkeypatch, tmp_path) -> None:
        from farm import config
        from farm.runpod import jobs

        monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
        jobs._jobs.clear()
        jobs._jobs["provision"] = jobs.Job(
            kind="provision", state=jobs.FAILED, step="Verifying", steps_done=4, steps_total=12,
            started=0.0, finished=12.0, error="An old reason.", version="975993a", began_at=1_000_000.0)
        jobs._save()
        jobs._jobs.clear()
        monkeypatch.setattr(jobs, "BOOT", "a-later-process")
        jobs._load()
        said = "\n".join(report._jobs())
        jobs._jobs.clear()
        assert "975993a" in said and "an earlier server process" in said and "1970-01-12" in said

    def test_the_report_shows_what_the_server_printed(self, monkeypatch, tmp_path) -> None:
        current = tmp_path / "server.log"
        current.write_text('this run\nINFO:     127.0.0.1:50 - "GET /api/setup/pod HTTP/1.1" 200 OK\n'
                           'INFO:     127.0.0.1:50 - "POST /api/studio/cards/c1/produce HTTP/1.1" 409 Conflict\n', encoding="utf-8")
        (tmp_path / "server.previous.log").write_text("Traceback: the last run died\n", encoding="utf-8")
        monkeypatch.setenv("CASTDEN_SERVER_LOG", str(current))
        said = report.server_output()
        assert "Traceback: the last run died" in said and "this run" in said
        assert not any('"GET /api/setup/pod' in line for line in said), "routine polling would push the errors out"
        assert any("409 Conflict" in line for line in said), "a refused request is exactly what this section is for"
        monkeypatch.delenv("CASTDEN_SERVER_LOG")
        assert "not started by npm" in report.server_output()[0]

    def test_the_report_shows_how_long_writing_and_rendering_took(self, tmp_path) -> None:
        import sqlite3

        (tmp_path / "studio").mkdir()
        connection = sqlite3.connect(tmp_path / "studio" / "catalog.db")
        connection.execute("CREATE TABLE jobs (lane, kind, state, created_at, started_at, finished_at, error)")
        connection.execute("INSERT INTO jobs VALUES ('writer', 'card_write', 'done', '2026-11-01T10:00:00', '2026-11-01T10:00:01', '2026-11-01T10:00:46', NULL)")
        connection.execute("INSERT INTO jobs VALUES ('writer', 'card_prompt', 'error', '2026-11-01T09:00:00', '2026-11-01T09:00:01', '2026-11-01T09:00:02', 'The writer answered HTTP 500.')")
        connection.commit()
        connection.close()
        lines = report._work({"FARM_DATA": str(tmp_path)})
        assert "card_write" in lines[0] and "waited 1s" in lines[0] and "ran 45s" in lines[0]
        assert "card_prompt" in lines[1] and "The writer answered HTTP 500." in lines[2]

    def test_the_report_folds_a_repeated_event(self, tmp_path, monkeypatch) -> None:
        from installer.managed.store import ManagedStore

        monkeypatch.setenv("FARM_DATA", str(tmp_path / "data"))
        store = ManagedStore.initialize(tmp_path / "data")
        run = store.start_run()
        store.event(run["id"], "storage", "Checked the disk.")
        for _ in range(40):
            store.event(run["id"], "deadline_release", "The same line.")
        lines = report._installation({})
        assert any("Checked the disk." in line for line in lines), "a flood must not push out what came before"
        assert any("The same line." in line and "(x40)" in line for line in lines)

    def test_a_secret_setting_is_reported_by_length_not_by_value(self) -> None:
        """"""
        text = report.build()
        assert "RUNPOD_API_KEY" in text
        assert "characters)" in text or "not set" in text

    def test_the_call_log_keeps_the_path_and_drops_the_query(self) -> None:
        from farm.runpod import client

        client.RECENT.clear()
        client._remember("GET", "https://x/v2/pods?token=secretvalue", "200 ok", 0.0)
        assert client.RECENT[0]["path"] == "/v2/pods"
        assert "secretvalue" not in json.dumps(client.RECENT)

    def test_the_call_log_is_bounded(self) -> None:
        from farm.runpod import client

        client.RECENT.clear()
        for one in range(client.RECENT_LIMIT + 40):
            client._remember("GET", f"https://x/v2/pods/{one}", "200 ok", 0.0)
        assert len(client.RECENT) == client.RECENT_LIMIT

    def test_a_report_that_cannot_be_built_is_still_an_answer(
            self, monkeypatch) -> None:
        """"""
        from server import routes

        monkeypatch.setattr(report, "build",
                            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
        answer = routes.read_report()
        assert "could not be built" in answer["text"]

class TestAServerRestartDoesNotEraseWhatHappened:
    """"""

    def test_a_finished_job_is_still_there_after_a_restart(
            self, monkeypatch, tmp_path) -> None:
        from farm import config
        from farm.runpod import jobs

        monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
        jobs._jobs.clear()
        jobs._jobs["stock"] = jobs.Job(
            kind="stock", state=jobs.FAILED, step="Making a disk",
            steps_done=3, steps_total=9, started=0.0, finished=12.0,
            error="RunPod refused the request (HTTP 422).")
        jobs._save()

        jobs._jobs.clear()
        monkeypatch.setattr(jobs, "BOOT", "a-different-process")
        jobs._load()
        held = jobs.read("stock")
        assert held is not None
        assert held.state == jobs.FAILED
        assert "422" in held.error, "the reason is the point"
        assert held.step == "Making a disk"

    def test_a_failure_saved_by_an_earlier_server_says_so(self, monkeypatch, tmp_path) -> None:
        from farm import config
        from farm.runpod import jobs
        from server.routes import read_job

        monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
        jobs._jobs.clear()
        jobs._jobs["provision"] = jobs.Job(
            kind="provision", state=jobs.FAILED, step="Checking", steps_done=4, steps_total=12,
            started=0.0, finished=12.0, error="An old reason.")
        jobs._save()
        jobs._load()
        assert read_job("provision")["earlier"] is False, "a failure in this process belongs on the screen"
        jobs._jobs.clear()
        monkeypatch.setattr(jobs, "BOOT", "a-later-process")
        jobs._load()
        assert read_job("provision")["earlier"] is True, "after a restart it must not take over the first screen"
        assert read_job("provision")["outdated"] is True, "a record with no version came from older code"
        held = jobs.read("provision")
        jobs._jobs["provision"] = jobs.replace(held, version=__import__("server.build", fromlist=["version"]).version())
        assert read_job("provision")["outdated"] is False, "the same code's failure can still be shown"
        jobs._jobs["provision"] = held
        assert read_job("provision")["error"] == "An old reason.", "and its reason stays readable"
        jobs._jobs.clear()

    def test_a_running_job_from_a_dead_process_is_not_called_running(
            self, monkeypatch, tmp_path) -> None:
        """"""
        from farm import config
        from farm.runpod import jobs

        monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
        jobs._jobs.clear()
        jobs._jobs["stock"] = jobs.Job(
            kind="stock", state=jobs.RUNNING, step="Moving the renderer",
            steps_done=5, steps_total=9, started=0.0)
        jobs._save()

        jobs._jobs.clear()
        monkeypatch.setattr(jobs, "BOOT", "a-different-process")
        jobs._load()
        held = jobs.read("stock")
        assert held is not None
        assert held.state == jobs.FAILED
        assert "server restarted" in held.error
        assert "carries on from there" in held.error, (
            "an interruption that sounds like data loss sends somebody to "
            "delete a disk that is fine"
        )
        assert "console.runpod.io/pods" in held.error, (
            "a machine may still be running and it is the operator's money"
        )

    def test_this_process_own_running_job_is_left_alone(
            self, monkeypatch, tmp_path) -> None:
        from farm import config
        from farm.runpod import jobs

        monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
        jobs._jobs.clear()
        jobs._jobs["stock"] = jobs.Job(
            kind="stock", state=jobs.RUNNING, step="Moving the renderer",
            steps_done=5, steps_total=9, started=0.0)
        jobs._save()
        jobs._jobs.clear()
        jobs._load()
        held = jobs.read("stock")
        assert held is not None and held.state == jobs.RUNNING

    def test_a_dismissed_failure_does_not_come_back(
            self, monkeypatch, tmp_path) -> None:
        from farm import config
        from farm.runpod import jobs

        monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
        jobs._jobs.clear()
        jobs._jobs["stock"] = jobs.Job(
            kind="stock", state=jobs.FAILED, step="x", steps_done=1,
            steps_total=9, started=0.0, finished=2.0, error="no")
        jobs._save()
        jobs.forget("stock")
        jobs._jobs.clear()
        jobs._load()
        assert jobs.read("stock") is None

    def test_an_unwritable_data_directory_never_stops_the_work(
            self, monkeypatch, tmp_path) -> None:
        """"""
        from farm import config
        from farm.runpod import jobs

        monkeypatch.setattr(config, "data_dir",
                            lambda: tmp_path / "nope" / "\\0bad")
        jobs._jobs.clear()
        jobs._jobs["stock"] = jobs.Job(
            kind="stock", state=jobs.RUNNING, step="x", steps_done=0,
            steps_total=9, started=0.0)
        jobs._save()          

class TestTheDiskButtonIsNeverADeadEnd:
    """"""

    def test_an_existing_disk_does_not_disable_the_button(
            self, monkeypatch) -> None:
        monkeypatch.setattr(ladder, "_stocked", lambda _settings: True)
        monkeypatch.setattr(ladder, "renting_automated", lambda: True)
        action = ladder._stock_action({})
        assert action["enabled"] is True, (
            "stocking is idempotent -- on a full disk it finds everything "
            "present and gives the machine back having spent cents"
        )

    def test_but_the_label_says_what_is_known(self, monkeypatch) -> None:
        """"""
        monkeypatch.setattr(ladder, "renting_automated", lambda: True)

        monkeypatch.setattr(ladder, "_stocked", lambda _settings: True)
        known = ladder._stock_action({})["label"]
        assert "finish" not in known.lower(), (
            f"{known!r} tells somebody whose disk is full that it is not")
        for overclaim in ("ready", "done", "complete"):
            assert overclaim not in known.lower(), (
                f"{known!r} claims a state nobody measured")
        assert known != ladder._stock_action.__doc__
        assert known.strip() != ""

        monkeypatch.setattr(ladder, "_stocked", lambda _settings: False)
        fresh = ladder._stock_action({})["label"]
        assert fresh == "Set up the disk"
        assert fresh != known, (
            "the two states have to read differently, or the label carries no "
            "information at all")

    def test_two_checkouts_do_not_share_one_job_record(self) -> None:
        """"""
        from farm.runpod import jobs

        assert jobs._file().name.startswith("jobs-")
        assert jobs._file().name.endswith(".json")

        assert str(jobs.ROOT) not in jobs._file().name

class TestTheProvidersOwnWordsReachTheOperator:
    """"""

    def test_a_capacity_refusal_says_it_is_capacity(self) -> None:
        import urllib.error
        from io import BytesIO

        body = (b'{"detail":"There are no longer any instances available with '
                b'the requested specifications.","status":400}')
        exc = urllib.error.HTTPError(
            "https://api.runpod.io/v2/pods", 400, "Bad Request", {},
            BytesIO(body))
        said = Rented(KEY)._refusal(exc)
        assert "no longer any instances available" in said, (
            "the reason was in the body, unread, three times over"
        )

    def test_a_401_does_not_accuse_a_key_that_may_be_fine(self) -> None:
        """"""
        import urllib.error
        from io import BytesIO

        exc = urllib.error.HTTPError(
            "https://api.runpod.io/v2/pods", 401, "Unauthorized", {},
            BytesIO(b'{"detail":"Invalid API key","status":401}'))
        said = Rented(KEY)._refusal(exc)
        assert "occasionally RunPod itself" in said
        assert "try once more before replacing it" in said

    def test_a_setting_the_shell_overrides_is_named(self, monkeypatch,
                                                    tmp_path) -> None:
        """"""
        from installer import environment

        env = tmp_path / ".env"
        env.write_text("COMFY_URL=http://from-the-file:8188\n"
                       "WRITER_MODEL=agreed\n")
        monkeypatch.setenv("COMFY_URL", "http://from-the-shell:8188")
        monkeypatch.setenv("WRITER_MODEL", "agreed")
        assert environment.shadowed(env_file=env) == ["COMFY_URL"], (
            "only the one that DIFFERS; a shell that agrees with the file "
            "shadows nothing worth saying"
        )

    def test_neither_value_is_ever_returned(self, monkeypatch,
                                            tmp_path) -> None:
        from installer import environment

        env = tmp_path / ".env"
        env.write_text("COMFY_URL=http://written-in-the-file:8188\n")
        monkeypatch.setenv("COMFY_URL", "http://exported-in-the-shell:8188")
        said = " ".join(environment.shadowed(env_file=env))
        assert "written-in" not in said and "exported-in" not in said

class TestStageThreeAsksTheLoadersThisProductActuallyUses:
    """"""

    def _renderer(self, object_info):
        from installer import checks

        made = checks.Renderer.__new__(checks.Renderer)
        made._inventory = None
        made._ask = lambda _what: object_info
        return made

    def test_a_base_loaded_by_unetloader_counts_as_present(self) -> None:
        info = {"UNETLoader": {"input": {"required": {
            "unet_name": [["krea2_turbo_fp8_scaled.safetensors"]]}}}}
        held = self._renderer(info).inventory()
        assert "krea2_turbo_fp8_scaled.safetensors" in held["checkpoints"]

    def test_a_base_that_really_is_a_checkpoint_still_counts(self) -> None:
        """"""
        info = {"CheckpointLoaderSimple": {"input": {"required": {
            "ckpt_name": [["something_v1.safetensors"]]}}}}
        held = self._renderer(info).inventory()
        assert "something_v1.safetensors" in held["checkpoints"]

    def test_both_lora_loaders_are_asked(self) -> None:
        info = {
            "LoraLoader": {"input": {"required": {
                "lora_name": [["one.safetensors"]]}}},
            "LoraLoaderModelOnly": {"input": {"required": {
                "lora_name": [["two.safetensors"]]}}},
        }
        held = self._renderer(info).inventory()
        assert held["adapters"] == ["one.safetensors", "two.safetensors"]

    def test_the_shipped_bank_would_pass_on_a_renderer_holding_its_files(
            self) -> None:
        """"""
        from farm import recipes
        from farm.runpod import fetch

        names = sorted(fetch.catalogue())
        info = {
            "UNETLoader": {"input": {"required": {"unet_name": [names]}}},
            "LoraLoaderModelOnly": {"input": {"required": {"lora_name": [names]}}},
        }
        held = self._renderer(info).inventory()
        bank = recipes.load()
        for one in bank.recipes:
            base = recipes.resolve(bank, one).recipe.base
            assert base.lower() in {n.lower() for n in held["checkpoints"]}, base

class TestAnAddressDoesNotOutliveItsMachine:
    """"""

    def test_stopping_the_machine_clears_the_address(self) -> None:
        source = Path("server/routes.py").read_text(encoding="utf-8")
        route = source[source.index('def stop_pod('):]
        route = route[:route.index('@router.get("/setup/job/{kind}")')]
        assert '_write_env({"COMFY_URL": "", "COMFY_TOKEN": ""})' in route, (
            "a provision writes a fresh address the moment one exists, so "
            "there is nothing here worth keeping"
        )

    def test_a_configured_renderer_that_fails_is_reported(self) -> None:
        """"""
        source = Path("server/ladder.py").read_text(encoding="utf-8")
        assert "renderer_said = _result(rows, \"renderer\")" in source

        assert "elif told:\n                headline = renderer_said.summary" in source

    def test_with_no_address_the_stage_says_why_it_has_no_verdict(self) -> None:
        """"""
        drawn = ladder.build(_as_the_app_reads({ladder.MODE_KEY: "rented"}),
                             this_host="test").get("stages", [])
        renderer = next(one for one in drawn if one["id"] == "renderer")
        assert renderer["checks"] == [], (
            "the cards still fetch their own rows; nothing was moved back into "
            "the ladder"
        )
        assert renderer["headline"] != ""
        assert "rented" in renderer["headline"]

    def test_no_stage_is_ever_current_with_nothing_on_it(self) -> None:
        """"""
        for settings in (
            {},
            {ladder.MODE_KEY: "rented"},
            {ladder.MODE_KEY: "local"},
            {ladder.MODE_KEY: "rented", "COMFY_URL": "http://127.0.0.1:8188"},
            {ladder.MODE_KEY: "local", "COMFY_URL": "http://127.0.0.1:8188"},
        ):
            drawn = ladder.build(_as_the_app_reads(dict(settings)), this_host="test")
            for stage in drawn.get("stages", []):
                if stage["state"] != "current":
                    continue
                assert (stage["headline"] != ""
                        or stage["checks"]
                        or stage["actions"]
                        or stage["modes"]), (
                    f"stage {stage['id']!r} is the one the operator is on and "
                    f"carries no headline, no checks, no actions and no "
                    f"choices, under {settings!r} -- that is a blank screen"
                )

    def test_an_address_whose_machine_is_gone_clears_itself(self) -> None:
        """"""
        source = Path("server/routes.py").read_text(encoding="utf-8")
        route = source[source.index('def read_pod('):]
        route = route[:route.index('@router.post("/setup/pod/stop")')]
        assert "fleet.pod_behind" in route
        assert "machine.asked and machine.pod_id != stale" in route, (
            "cleared only when the provider was actually asked and answered: "
            "an unreachable provider is not evidence that a machine is gone"
        )

    def test_only_an_address_of_ours_is_ever_cleared(self) -> None:
        assert fleet.pod_behind("http://127.0.0.1:8188") == ""
        assert fleet.pod_behind("https://comfy.example.com") == ""
        assert fleet.pod_behind(
            "https://abc123-8188.proxy.runpod.net") == "abc123"

    def test_a_provider_that_cannot_be_asked_changes_nothing(self) -> None:
        """"""
        machine = fleet.state({})
        assert machine.asked is False
