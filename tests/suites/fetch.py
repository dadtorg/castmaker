""""""
from __future__ import annotations

import hashlib
import json
import signal
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from farm.runpod import fetch

STANDIN = "a_stand_in_that_must_never_appear_in_a_message"

BODY = b"a plausible model file, " * 200_000          
DIGEST = hashlib.sha256(BODY).hexdigest()

class _Host(BaseHTTPRequestHandler):
    """"""

    files: dict[str, bytes] = {}
    behaviour = "normal"
    seen: list[str] = []
    auth_seen: list[str] = []
    flakes = 0
    redirect_to = ""

    def log_message(self, *a):  # noqa: ANN002, ANN003
        pass

    def do_GET(self):  # noqa: N802
        _Host.seen.append(self.path)
        _Host.auth_seen.append(self.headers.get("Authorization") or "")

        if _Host.redirect_to and self.path.startswith("/redirect/"):
            self.send_response(302)
            self.send_header(
                "location", _Host.redirect_to + self.path[len("/redirect"):])
            self.send_header("content-length", "0")
            self.end_headers()
            return

        if _Host.behaviour == "html":
            page = b"<html><body>please sign in</body></html>"
            self.send_response(200)
            self.send_header("content-type", "text/html; charset=utf-8")
            self.send_header("content-length", str(len(page)))
            self.end_headers()
            self.wfile.write(page)
            return

        if _Host.behaviour == "flaky" and _Host.flakes > 0:
            _Host.flakes -= 1
            self.send_response(429)
            self.send_header("content-length", "0")
            self.end_headers()
            return

        body = _Host.files.get(self.path.split("?")[0])
        if body is None:
            self.send_response(404)
            self.send_header("content-length", "0")
            self.end_headers()
            return

        if _Host.behaviour == "cut":
            body = body[: len(body) // 2]

        wanted = self.headers.get("Range") or ""
        if wanted.startswith("bytes=") and _Host.behaviour != "ignore_range":
            start = int(wanted[len("bytes="):].split("-")[0])
            piece = body[start:]
            self.send_response(206)
            self.send_header("content-range",
                             f"bytes {start}-{len(body) - 1}/{len(body)}")
            self.send_header("content-length", str(len(piece)))
            self.end_headers()
            self.wfile.write(piece)
            return

        self.send_response(200)
        self.send_header("content-type", "application/octet-stream")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):  # noqa: N802
        self.send_response(405)
        self.send_header("content-length", "0")
        self.end_headers()

def _serve() -> tuple[HTTPServer, str]:
    server = HTTPServer(("127.0.0.1", 0), _Host)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"

@pytest.fixture
def host(monkeypatch):
    """"""
    server, address = _serve()
    _Host.files = {"/file/model.safetensors": BODY}
    _Host.behaviour = "normal"
    _Host.seen = []
    _Host.auth_seen = []
    _Host.flakes = 0
    _Host.redirect_to = ""
    monkeypatch.setitem(fetch.HOST_ADDRESS, fetch.HUGGINGFACE, address)
    monkeypatch.setitem(fetch.HOST_ADDRESS, fetch.CIVITAI, address)

    monkeypatch.setattr(fetch, "BACKOFF_SECONDS", 0)
    try:
        yield address
    finally:
        server.shutdown()
        server.server_close()

def _doc(address: str, *, name: str = "model.safetensors",
         dest: str = "models/loras", kind: str = "lora",
         size: int = len(BODY), exact: bool = True, sha: str = "",
         token_env: str = "", path: str = "/file/model.safetensors",
         quota: int = 0) -> dict:
    """"""
    return {
        "kind": "fetch_plan", "format": 1, "digest": "test",
        "bytes_to_move": size, "quota_bytes": quota,
        "items": [{"file": name, "kind": kind, "dest": dest,
                   "url": address + path, "host": fetch.HUGGINGFACE,
                   "bytes": size, "exact": exact, "sha256": sha,
                   "token_env": token_env}],
    }

@pytest.fixture
def small_shipped(monkeypatch):
    """"""
    from farm import graph

    monkeypatch.setattr(fetch, "SHIPPED", tuple(
        {"source": "huggingface", "repo": "some/repo", "revision": "main",
         "file": f"{folder}/{name}", "dest": f"models/{folder}",
         "bytes": len(BODY)}
        for name, folder in ((graph.CLIP_NAME, "text_encoders"),
                             (graph.VAE_NAME, "vae"))))

def _bank(tmp_path: Path, *, models: list[dict], base: str,
          loras: list[list] | None = None) -> Path:
    """"""
    path = tmp_path / "bank.json"
    path.write_text(json.dumps({
        "kind": "recipe_pack", "format": 1,
        "recipes": [{"id": "one", "label": "One", "base": base,
                     "engine": "ksampler", "steps": 12, "cfg": 1.0,
                     "sampler": "euler", "scheduler": "simple",
                     "loras": loras or []}],
        "models": models,
    }), encoding="utf-8")
    return path

class TestNothingIsAskedOfAHostWithoutACredential:
    """"""

    def test_a_missing_token_is_refused_before_any_request(self, tmp_path, host):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "civitai", "version_id": 4242, "file": "base.safetensors",
             "dest": "models/diffusion_models", "bytes": len(BODY)}])
        ready = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        item = next(one for one in ready.items
                    if one.filename == "base.safetensors")
        assert item.state == fetch.REFUSED
        assert "CIVITAI_TOKEN" in item.remedy
        assert _Host.seen == [], "a request was made for a file it refused"

    def test_whitespace_is_not_a_token(self, tmp_path, host):
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "civitai", "version_id": 4242, "file": "base.safetensors",
             "dest": "models/diffusion_models", "bytes": len(BODY)}])
        ready = fetch.plan(tmp_path / "models", settings={"CIVITAI_TOKEN": "   "},
                           bank=bank, packs=[])
        item = next(one for one in ready.items
                    if one.filename == "base.safetensors")
        assert item.state == fetch.REFUSED

    def test_the_pod_side_refuses_too(self, tmp_path, host):
        """"""
        doc = _doc(host, token_env="CIVITAI_TOKEN")
        ready = fetch.plan_from(doc, models_dir=tmp_path)
        report = fetch.run(ready, settings={"CIVITAI_TOKEN": ""})
        assert report.failed and "CIVITAI_TOKEN" in report.failed[0].why
        assert _Host.seen == []

    def test_a_plan_that_names_no_setting_still_refuses_civitai(
            self, tmp_path, host):
        """"""
        doc = _doc(host, token_env="")
        doc["items"][0]["host"] = fetch.CIVITAI
        report = fetch.run(fetch.plan_from(doc, models_dir=tmp_path),
                           settings={})
        assert report.failed and "CIVITAI_TOKEN" in report.failed[0].why
        assert _Host.seen == [], "it asked anyway and let the host decide"

    def test_and_fetches_it_once_that_machine_has_the_token(self, tmp_path,
                                                            host):
        """"""
        doc = _doc(host, token_env="")
        doc["items"][0]["host"] = fetch.CIVITAI
        report = fetch.run(fetch.plan_from(doc, models_dir=tmp_path),
                           settings={"CIVITAI_TOKEN": STANDIN})
        assert report.complete
        assert _Host.auth_seen == [f"Bearer {STANDIN}"]

    def test_an_ungated_host_needs_nothing(self, tmp_path, host):
        """"""
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.complete
        assert _Host.auth_seen == [""]

class TestAStockedMachineOpensNoSocket:
    """"""

    def test_everything_present_asks_nobody_anything(self, tmp_path, host,
                                                     small_shipped):
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "civitai", "version_id": 4242, "file": "base.safetensors",
             "dest": "models/diffusion_models", "bytes": len(BODY)}])
        models = tmp_path / "models"
        for want in fetch.wanted(bank=bank, packs=[]):
            here = models / fetch.LANDS_IN[want.kind]
            here.mkdir(parents=True, exist_ok=True)
            (here / want.filename).write_bytes(BODY)

        ready = fetch.plan(models, settings={}, bank=bank, packs=[])
        assert [one.state for one in ready.items] == [fetch.PRESENT] * len(ready.items)
        assert ready.bytes_to_move == 0
        assert ready.ready is True
        assert _Host.seen == []

    def test_and_is_never_told_it_needs_an_account(self, tmp_path, host,
                                                   small_shipped):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "civitai", "version_id": 4242, "file": "base.safetensors",
             "dest": "models/diffusion_models", "bytes": len(BODY)}])
        models = tmp_path / "models"
        for want in fetch.wanted(bank=bank, packs=[]):
            here = models / fetch.LANDS_IN[want.kind]
            here.mkdir(parents=True, exist_ok=True)
            (here / want.filename).write_bytes(BODY)
        ready = fetch.plan(models, settings={}, bank=bank, packs=[])
        assert ready.refusals == ()

    def test_a_run_over_a_finished_plan_moves_nothing(self, tmp_path, host):
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(BODY)
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.bytes_moved == 0
        assert report.already_there == ("model.safetensors",)
        assert _Host.seen == []

class TestAFileIsEitherTheFileOrItIsNotThere:
    """"""

    def test_an_entry_with_no_size_and_no_digest_is_refused_at_read_time(
            self, tmp_path):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/diffusion_models"}])
        known = fetch.catalogue(bank=bank, packs=[])
        assert "base.safetensors" not in known
        why = " ".join(one.why for one in known.refusals)
        assert "neither a size nor a digest" in why

    def test_a_placeholder_is_undersize_and_the_deletion_is_said(
            self, tmp_path, host):
        """"""
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(b"x" * 900)
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        item = ready.items[0]
        assert item.state == fetch.UNDERSIZE
        assert "will be deleted" in item.remedy

        said: list[str] = []
        report = fetch.run(ready, settings={}, progress=_Progress(said))
        assert report.complete
        assert any("Removing" in one for one in said)
        assert (where / "model.safetensors").read_bytes() == BODY

    def test_a_larger_file_is_never_deleted(self, tmp_path, host):
        """"""
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(BODY + b"and then some")
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        item = ready.items[0]
        assert item.state == fetch.OVERSIZE
        assert "Nothing here will touch it" in item.remedy
        fetch.run(ready, settings={})
        assert (where / "model.safetensors").read_bytes().endswith(b"and then some")

    def test_a_short_transfer_is_not_reported_as_finished(self, tmp_path, host):
        _Host.behaviour = "cut"
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert not report.complete
        assert "stopped at" in report.failed[0].why
        assert not (tmp_path / "loras" / "model.safetensors").exists()

    def test_a_login_page_never_lands_as_a_model(self, tmp_path, host):
        _Host.behaviour = "html"
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert not report.complete
        assert "web page rather than a file" in report.failed[0].why
        assert not (tmp_path / "loras" / "model.safetensors").exists()

    def test_a_digest_that_does_not_match_throws_the_partial_away(
            self, tmp_path, host):
        """"""
        wrong = "0" * 64
        ready = fetch.plan_from(_doc(host, sha=wrong), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert not report.complete
        assert "do not match the digest" in report.failed[0].why
        assert not (tmp_path / "loras" / "model.safetensors.part").exists()

    def test_a_matching_digest_finishes(self, tmp_path, host):
        ready = fetch.plan_from(_doc(host, sha=DIGEST), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.complete
        assert report.placed[0].sha256 == DIGEST

    def test_a_file_of_the_right_length_and_the_wrong_bytes_is_not_called_short(
            self, tmp_path, host, small_shipped):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/diffusion_models",
             "bytes": len(BODY), "sha256": DIGEST}])
        where = tmp_path / "models" / "diffusion_models"
        where.mkdir(parents=True)
        (where / "base.safetensors").write_bytes(b"z" * len(BODY))

        ready = fetch.plan(tmp_path / "models", settings={}, bank=bank,
                           packs=[], verify=True)
        item = next(one for one in ready.items
                    if one.filename == "base.safetensors")
        assert item.state == fetch.UNDERSIZE
        assert "well under" not in item.sentence
        assert "the length it should be" in item.sentence
        assert "will be deleted" in item.remedy

    def test_a_digest_only_entry_is_not_judged_against_a_size_nobody_wrote(
            self, tmp_path, host, small_shipped):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/diffusion_models",
             "sha256": DIGEST}])
        where = tmp_path / "models" / "diffusion_models"
        where.mkdir(parents=True)
        (where / "base.safetensors").write_bytes(b"y" * 2_000_000)

        ready = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        item = next(one for one in ready.items
                    if one.filename == "base.safetensors")
        assert item.state == fetch.UNDERSIZE
        assert "0 bytes" not in item.sentence
        assert "digest" in item.sentence

    def test_a_plan_that_states_a_digest_and_no_size_says_the_same(
            self, tmp_path, host):
        """"""
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(b"y" * 2_000_000)
        ready = fetch.plan_from(_doc(host, size=0, sha=DIGEST),
                                models_dir=tmp_path)
        assert ready.items[0].state == fetch.UNDERSIZE
        assert "0 bytes" not in ready.items[0].sentence

    def test_a_rounded_size_is_a_floor_and_not_an_equality(self, tmp_path, host):
        """"""
        ready = fetch.plan_from(
            _doc(host, size=int(len(BODY) * 1.02), exact=False),
            models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.complete

class TestAnInterruptedDownloadIsResumedAndNeverDiscarded:
    """"""

    def test_a_partial_is_read_as_partial_and_says_so(self, tmp_path, host):
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors.part").write_bytes(BODY[:1000])
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        item = ready.items[0]
        assert item.state == fetch.PARTIAL
        assert "continues from there" in item.sentence
        assert item.bytes_to_move == len(BODY) - 1000

    def test_the_rest_is_asked_for_and_the_whole_file_is_correct(
            self, tmp_path, host):
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors.part").write_bytes(BODY[:1000])
        ready = fetch.plan_from(_doc(host, sha=DIGEST), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.complete
        assert report.placed[0].resumed is True
        assert report.placed[0].bytes_moved == len(BODY) - 1000
        assert (where / "model.safetensors").read_bytes() == BODY

    def test_a_host_that_ignores_the_range_restarts_instead_of_appending(
            self, tmp_path, host):
        """"""
        _Host.behaviour = "ignore_range"
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors.part").write_bytes(BODY[:1000])
        ready = fetch.plan_from(_doc(host, sha=DIGEST), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.complete
        assert report.placed[0].resumed is False
        assert (where / "model.safetensors").read_bytes() == BODY

    def test_a_transient_refusal_is_retried(self, tmp_path, host):
        """"""
        _Host.behaviour = "flaky"
        _Host.flakes = 2
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert report.complete

    def test_a_refusal_that_will_not_change_is_not_retried(self, tmp_path, host):
        ready = fetch.plan_from(_doc(host, path="/file/absent.safetensors"),
                                models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert not report.complete
        assert len([one for one in _Host.seen if "absent" in one]) == 1

class TestTheOperatorCanStopAndTheBytesSurvive:
    """"""

    def test_stopping_keeps_the_partial_and_places_no_file(self, tmp_path, host):
        stop = threading.Event()
        stop.set()
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors.part").write_bytes(BODY[:1000])
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={}, stop=stop)
        assert report.stopped is True
        assert report.complete is False
        assert (where / "model.safetensors.part").read_bytes() == BODY[:1000]
        assert not (where / "model.safetensors").exists()

    def test_and_the_next_run_finishes_it(self, tmp_path, host):
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors.part").write_bytes(BODY[:1000])
        stop = threading.Event()
        stop.set()
        doc = _doc(host, sha=DIGEST)
        fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={},
                  stop=stop)
        again = fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        assert again.complete
        assert (where / "model.safetensors").read_bytes() == BODY

class TestNothingKeepsBillingAfterTheOperatorSaysStop:
    """"""

    def test_a_stop_during_a_backoff_is_not_slept_through(self, tmp_path, host,
                                                          monkeypatch):
        """"""
        monkeypatch.setattr(fetch, "BACKOFF_SECONDS", 1)
        _Host.behaviour = "flaky"
        _Host.flakes = fetch.ATTEMPTS

        stop = threading.Event()
        said: list[str] = []

        class _StopWhenItRetries(_Progress):
            def say(self, step: str) -> None:
                super().say(step)
                if "trying again" in step:
                    stop.set()

        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        began = time.monotonic()
        report = fetch.run(ready, settings={}, stop=stop,
                           progress=_StopWhenItRetries(said))
        took = time.monotonic() - began

        assert report.stopped is True
        assert report.placed == ()
        assert took < 1.0, "it sat out the whole backoff after being stopped"

    def test_a_stop_ends_a_verify_pass_before_it_reads_the_disk(self, tmp_path,
                                                                host):
        """"""
        doc = _doc(host, sha=DIGEST)
        fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        (tmp_path / "loras" / "model.safetensors").write_bytes(b"z" * len(BODY))

        ready = fetch.plan_from(doc, models_dir=tmp_path)
        assert ready.items[0].state == fetch.PRESENT
        stop = threading.Event()
        stop.set()
        report = fetch.run(ready, settings={}, verify=True, stop=stop)
        assert report.stopped is True
        assert report.failed == (), "it hashed a file after being told to stop"

class TestNoCredentialLeavesThisMachine:
    """"""

    def test_a_plan_carries_the_name_of_a_setting_and_never_its_value(
            self, tmp_path, host):
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "civitai", "version_id": 4242, "file": "base.safetensors",
             "dest": "models/diffusion_models", "bytes": len(BODY)}])
        ready = fetch.plan(tmp_path / "models",
                           settings={"CIVITAI_TOKEN": STANDIN},
                           bank=bank, packs=[])
        written = json.dumps(fetch.plan_document(ready))
        assert STANDIN not in written
        assert "CIVITAI_TOKEN" in written

    def test_the_sidecar_records_the_file_and_nothing_else(self, tmp_path, host):
        ready = fetch.plan_from(_doc(host, token_env="CIVITAI_TOKEN"),
                                models_dir=tmp_path)
        fetch.run(ready, settings={"CIVITAI_TOKEN": STANDIN})
        beside = (tmp_path / "loras" /
                  ("model.safetensors" + fetch.SIDECAR_SUFFIX))
        assert STANDIN not in beside.read_text(encoding="utf-8")
        assert json.loads(beside.read_text(encoding="utf-8"))["bytes"] == len(BODY)

    def test_a_failure_sentence_does_not_carry_it(self, tmp_path, host):
        _Host.behaviour = "html"
        ready = fetch.plan_from(_doc(host, token_env="CIVITAI_TOKEN"),
                                models_dir=tmp_path)
        report = fetch.run(ready, settings={"CIVITAI_TOKEN": STANDIN})
        said = json.dumps(report.as_dict())
        assert STANDIN not in said

    def test_a_token_does_not_follow_a_redirect_onto_another_host(
            self, tmp_path, monkeypatch):
        """"""
        cdn_server, cdn = _serve()
        cdn_seen: list[str] = []

        class _Cdn(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: ANN002, ANN003
                pass

            def do_GET(self):  # noqa: N802
                cdn_seen.append(self.headers.get("Authorization") or "")
                self.send_response(200)
                self.send_header("content-length", str(len(BODY)))
                self.end_headers()
                self.wfile.write(BODY)

        cdn_server.shutdown()
        cdn_server.server_close()
        cdn_server = HTTPServer(("127.0.0.1", 0), _Cdn)
        threading.Thread(target=cdn_server.serve_forever, daemon=True).start()
        cdn = f"http://127.0.0.1:{cdn_server.server_address[1]}"

        origin, address = _serve()
        _Host.files = {}
        _Host.behaviour = "normal"
        _Host.seen = []
        _Host.auth_seen = []
        _Host.redirect_to = cdn
        monkeypatch.setitem(fetch.HOST_ADDRESS, fetch.HUGGINGFACE, address)
        try:
            doc = _doc(address, sha=DIGEST, token_env="CIVITAI_TOKEN",
                       path="/redirect/file/model.safetensors")
            report = fetch.run(fetch.plan_from(doc, models_dir=tmp_path),
                               settings={"CIVITAI_TOKEN": STANDIN})
        finally:
            origin.shutdown()
            origin.server_close()
            cdn_server.shutdown()
            cdn_server.server_close()

        assert report.complete
        assert _Host.auth_seen == [f"Bearer {STANDIN}"], "the origin needs it"
        assert cdn_seen == [""], "and the third party must never see it"

class TestAPathADocumentCarriesIsNotTrusted:
    """"""

    @pytest.mark.parametrize("dest", ["../../etc", "/etc", "models/../..",
                                      "models"])
    def test_a_destination_outside_the_models_directory_is_refused(
            self, tmp_path, dest):
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": dest, "bytes": len(BODY)}])
        known = fetch.catalogue(bank=bank, packs=[])
        assert "base.safetensors" not in known

    def test_a_file_path_that_climbs_out_of_its_repository_is_refused(
            self, tmp_path):
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "../../secrets/base.safetensors",
             "dest": "models/loras", "bytes": len(BODY)}])
        known = fetch.catalogue(bank=bank, packs=[])
        assert known.refusals
        assert "climbs out" in known.refusals[0].why

    def test_an_unlisted_host_is_dropped_before_it_reaches_this_module(
            self, tmp_path):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "somewhere-else.invalid", "file": "base.safetensors",
             "dest": "models/loras", "bytes": len(BODY)}])
        known = fetch.catalogue(bank=bank, packs=[])
        assert "base.safetensors" not in known

    def test_two_catalogues_claiming_one_name_is_a_conflict_not_a_merge(
            self, tmp_path):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "one/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/loras",
             "bytes": len(BODY)},
            {"source": "huggingface", "repo": "other/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/loras",
             "bytes": len(BODY)}])
        known = fetch.catalogue(bank=bank, packs=[])
        assert "base.safetensors" not in known
        assert known.refusals and "two catalogues name" in known.refusals[0].why

class TestAWrongFileIsNeverReportedAsAProvisionedOne:
    """"""

    def test_a_file_at_the_wrong_size_stops_the_run_claiming_complete(
            self, tmp_path, host):
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(BODY + b"and then some")
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)

        assert ready.items[0].state == fetch.OVERSIZE
        assert ready.ready is False, "it called a pod holding a wrong file stocked"
        assert [one.filename for one in ready.refusals] == ["model.safetensors"]

        report = fetch.run(ready, settings={})
        assert report.complete is False
        assert report.refused[0].filename == "model.safetensors"
        assert "Move it out of" in report.refused[0].remedy
        assert (where / "model.safetensors").read_bytes().endswith(b"and then some")
        assert _Host.seen == [], "it fetched over a file it refuses to replace"

class TestAFileGoesWhereItsLoaderReadsFrom:
    """"""

    def test_a_pack_that_forgets_to_say_where_is_refused_not_downloaded(
            self, tmp_path, host, small_shipped):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "bytes": len(BODY)}])
        assert fetch.catalogue(bank=bank, packs=[])["base.safetensors"].dest \
            == "loras", "the reader still repairs it the way dropin does"

        ready = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        item = next(one for one in ready.items
                    if one.filename == "base.safetensors")
        assert item.state == fetch.REFUSED
        assert item.bytes_to_move == 0
        assert "loras" in item.sentence and "diffusion_models" in item.sentence
        assert "models/diffusion_models" in item.remedy
        assert "base.safetensors" in [one.filename for one in ready.refusals]
        assert _Host.seen == []

    def test_a_pack_that_says_where_correctly_is_left_alone(
            self, tmp_path, host, small_shipped):
        """"""
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/diffusion_models",
             "bytes": len(BODY)}])
        ready = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        item = next(one for one in ready.items
                    if one.filename == "base.safetensors")
        assert item.state == fetch.ABSENT
        assert ready.refusals == ()

    def test_the_shipped_catalogue_agrees_with_every_loader(self):
        """"""
        known = fetch.catalogue()
        for want in fetch.wanted():
            assert known[want.filename].dest == want.lands_in, want.filename

class TestTheWantListIsWhatARenderActuallyLoads:
    """"""

    def test_the_encoder_and_the_decoder_are_wanted_though_no_recipe_names_them(
            self):
        """"""
        from farm import graph

        wants = {one.filename: one.kind for one in fetch.wanted()}
        assert wants.get(graph.CLIP_NAME) == "clip"
        assert wants.get(graph.VAE_NAME) == "vae"

    def test_the_base_is_a_unet_because_that_is_the_node_that_loads_it(self):
        """"""
        from farm import recipes

        base = recipes.load().recipes["rpg-painted"].base
        kinds = {one.filename: one.kind for one in fetch.wanted()}
        assert kinds[base] == "unet"
        assert fetch.LANDS_IN["unet"] == "diffusion_models"

    def test_an_unfilled_slot_is_not_wanted(self, tmp_path):
        """"""
        bank = _bank(tmp_path, base="base.safetensors",
                     loras=[["@subject", 0.6]], models=[])
        names = [one.filename for one in fetch.wanted(bank=bank, packs=[])]
        assert not any(one.startswith("@") for one in names)
        assert "subject" not in names

    def test_a_file_nothing_knows_a_source_for_is_reported_not_fatal(
            self, tmp_path):
        bank = _bank(tmp_path, base="nobody_ships_this.safetensors", models=[])
        ready = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        item = next(one for one in ready.items
                    if one.filename == "nobody_ships_this.safetensors")
        assert item.state == fetch.UNRESOLVED
        assert "one" in item.sentence, "it says which recipe wants it"
        assert "yourself" in item.remedy

class TestAFreshCloneCanActuallyBeStocked:
    """"""

    def test_every_file_the_shipped_bank_names_has_a_source(self):
        known = fetch.catalogue()
        missing = [one.filename for one in fetch.wanted()
                   if one.filename not in known]
        assert missing == [], (
            f"the shipped bank names {missing} and nothing knows where to get "
            f"them, so a fresh clone would stall at the first render"
        )

    def test_the_catalogue_itself_refuses_nothing_it_ships(self):
        assert fetch.catalogue().refusals == ()

    def test_each_one_lands_where_its_loader_reads_from(self):
        known = fetch.catalogue()
        for want in fetch.wanted():
            assert known[want.filename].dest == fetch.LANDS_IN[want.kind]

    def test_each_one_has_a_completion_test(self):
        """"""
        for name, source in fetch.catalogue().items():
            assert source.bytes_expected > 0 or source.sha256, name

    def test_the_encoder_and_decoder_need_no_account(self):
        """"""
        from farm import graph

        known = fetch.catalogue()
        base = None
        for want in fetch.wanted():
            if want.kind == "unet":
                base = want.filename
        for name in (graph.CLIP_NAME, graph.VAE_NAME, base):
            assert known[name].gated is False, name

class TestAskingTheRendererHasThreeAnswers:
    """"""

    def test_a_file_the_renderer_offers_is_there(self):
        info = {"UNETLoader": {"input": {"required": {
            "unet_name": [["base.safetensors"]]}}}}
        got = fetch.confirm([("base.safetensors", "unet")],
                            renderer=lambda: info)
        assert got[0].state == fetch.THERE
        assert got[0].node == "UNETLoader"

    def test_a_file_it_does_not_offer_is_not_there(self):
        info = {"UNETLoader": {"input": {"required": {
            "unet_name": [["something_else.safetensors"]]}}}}
        got = fetch.confirm([("base.safetensors", "unet")],
                            renderer=lambda: info)
        assert got[0].state == fetch.NOT_THERE

    def test_a_renderer_with_no_such_node_cannot_be_asked(self):
        got = fetch.confirm([("base.safetensors", "unet")], renderer=lambda: {})
        assert got[0].state == fetch.CANNOT_TELL
        assert got[0].state != fetch.NOT_THERE, (
            "a build with no loader offers no filenames at all, and reading "
            "that as a missing file reports a provisioned machine as empty "
            "forever"
        )
        assert got[0].node == ""
        assert "UNETLoader" in got[0].sentence
        assert "built without" in got[0].sentence

    def test_a_renderer_that_does_not_answer_cannot_be_asked_either(self):
        def refuse():
            raise RuntimeError("the renderer is not running")

        got = fetch.confirm([("base.safetensors", "unet")], renderer=refuse)
        assert got[0].state == fetch.CANNOT_TELL
        assert "not running" in got[0].sentence

    def test_the_adapter_field_is_the_one_the_graph_builds(self):
        """"""
        info = {"LoraLoaderModelOnly": {"input": {"required": {
            "lora_name": [["one.safetensors"]]}}}}
        got = fetch.confirm([("one.safetensors", "lora")], renderer=lambda: info)
        assert got[0].state == fetch.THERE
        assert got[0].node == "LoraLoaderModelOnly"

    def test_a_bare_filename_is_refused_because_it_names_no_field(self):
        with pytest.raises(fetch.FetchError) as caught:
            fetch.confirm(["one.safetensors"], renderer=lambda: {})
        assert "which loader field" in str(caught.value)

class TestWhatTheOperatorIsToldIsASentence:
    """"""

    def test_progress_is_prose_with_a_filename_and_a_size(self, tmp_path, host):
        said: list[str] = []
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        fetch.run(ready, settings={}, progress=_Progress(said))
        assert said
        for line in said:
            assert "Traceback" not in line
            assert "http://" not in line
            assert "$" not in line
        assert any("model.safetensors" in one for one in said)

    def test_a_finished_pull_quotes_the_time_it_measured(self, tmp_path, host):
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={})
        assert "seconds" in report.placed[0].sentence
        assert report.placed[0].seconds >= 0

    def test_events_are_facts_rather_than_prose(self, tmp_path, host):
        """"""
        seen: list[dict] = []
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        fetch.run(ready, settings={}, events=seen.append)
        kinds = [one["event"] for one in seen]
        assert "start" in kinds and "placed" in kinds
        start = next(one for one in seen if one["event"] == "start")
        assert start["bytes_expected"] == len(BODY)
        assert all(isinstance(one, dict) for one in seen)

    def test_a_broken_listener_does_not_lose_a_download(self, tmp_path, host):
        def explode(_facts):
            raise RuntimeError("the listener went away")

        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        report = fetch.run(ready, settings={}, events=explode)
        assert report.complete

    def test_instructions_name_the_file_the_size_and_the_folder(
            self, tmp_path, host):
        """"""
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        lines = fetch.instructions(ready)
        assert len(lines) == 1
        assert "model.safetensors" in lines[0]
        assert "loras" in lines[0]
        assert "MB" in lines[0]

class TestDecidingIsNotDoingAndTheDiskDecidesWhatIsOnIt:
    """"""

    def _one_file_bank(self, tmp_path: Path) -> Path:
        return _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/diffusion_models",
             "bytes": len(BODY)}])

    def test_a_models_directory_that_is_not_there_is_a_first_run(
            self, tmp_path, host, small_shipped):
        """"""
        models = tmp_path / "never-been-stocked"
        ready = fetch.plan(models, settings={},
                           bank=self._one_file_bank(tmp_path), packs=[])
        assert not models.exists(), "planning created a directory"
        assert [one.state for one in ready.items] == [fetch.ABSENT] * 3
        assert _Host.seen == []

    def test_a_file_where_the_folder_should_be_is_a_fault_and_says_so(
            self, tmp_path):
        """"""
        stray = tmp_path / "models"
        stray.write_text("not a directory", encoding="utf-8")
        with pytest.raises(fetch.FetchError) as caught:
            fetch.plan(stray, settings={})
        assert "is a file" in str(caught.value)
        assert stray.read_text(encoding="utf-8") == "not a directory"

    def test_deciding_for_another_machine_reads_no_disk_at_all(
            self, tmp_path, host, small_shipped):
        """"""
        bank = self._one_file_bank(tmp_path)
        models = tmp_path / "models"
        for want in fetch.wanted(bank=bank, packs=[]):
            here = models / fetch.LANDS_IN[want.kind]
            here.mkdir(parents=True, exist_ok=True)
            (here / want.filename).write_bytes(BODY)

        ready = fetch.plan(models, settings={}, bank=bank, packs=[],
                           on_this_machine=False)
        assert [one.state for one in ready.items] == [fetch.ABSENT] * 3
        assert ready.ready is False, "it called a disk it never read stocked"
        for one in ready.items:
            assert "decided on that machine" in one.sentence

    def test_a_plan_for_another_machine_is_never_called_stocked(
            self, tmp_path, host):
        """"""
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(BODY)
        stocked = fetch.plan_from(_doc(host), models_dir=tmp_path)
        assert stocked.ready is True

        elsewhere = replace(stocked, on_this_machine=False)
        assert elsewhere.moving == () and elsewhere.refusals == ()
        assert elsewhere.ready is False, "it called a disk it never read stocked"

    def test_a_plan_for_another_machine_is_refused_here(self, tmp_path, host):
        """"""
        ready = fetch.plan(tmp_path / "pod", settings={}, on_this_machine=False,
                           bank=self._one_file_bank(tmp_path), packs=[])
        with pytest.raises(fetch.FetchError) as caught:
            fetch.run(ready, settings={})
        assert "another machine" in str(caught.value)
        assert _Host.seen == []

    def test_a_rented_volume_planned_as_a_local_one_is_refused(self):
        """"""
        volume = Path("/", fetch.VOLUME_MOUNT)
        if volume.is_dir():
            pytest.skip("this machine really does have a network volume mounted")
        with pytest.raises(fetch.FetchError) as caught:
            fetch.plan(volume / "ComfyUI" / "models", settings={})
        assert "on_this_machine=False" in str(caught.value)
        assert not volume.exists(), "it created a pod's volume on the server"

    def test_the_pod_itself_plans_its_own_volume_without_complaint(
            self, tmp_path, host, monkeypatch, small_shipped):
        """"""
        monkeypatch.setattr(fetch, "VOLUME_MOUNT", tmp_path.resolve().parts[1])
        assert fetch._looks_like_a_network_volume(tmp_path)
        ready = fetch.plan(tmp_path / "models", settings={},
                           bank=self._one_file_bank(tmp_path), packs=[])
        assert len(ready.items) == 3
        assert not (tmp_path / "models").exists()

    def test_the_folder_is_made_one_moment_before_the_file_is_written(
            self, tmp_path, host):
        """"""
        models = tmp_path / "models"
        ready = fetch.plan_from(_doc(host), models_dir=models)
        assert not models.exists()
        report = fetch.run(ready, settings={})
        assert report.complete
        assert (models / "loras" / "model.safetensors").read_bytes() == BODY

    def test_the_far_machine_narrows_the_plan_the_server_widened(
            self, tmp_path, host):
        """"""
        where = tmp_path / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(BODY)
        carried = fetch.plan_from(_doc(host), models_dir=tmp_path)
        assert carried.items[0].state == fetch.PRESENT
        assert carried.bytes_to_move == 0
        assert fetch.run(carried, settings={}).bytes_moved == 0
        assert _Host.seen == []

class TestWhatIsClaimedAboutFreeSpace:
    """"""

    def test_a_stated_quota_is_measured_against(self, tmp_path):
        space = fetch._space(tmp_path, needed=10, quota_bytes=1_000_000)
        assert space.known is True
        assert space.enough is True

    def test_a_quota_smaller_than_the_run_is_not_enough(self, tmp_path):
        space = fetch._space(tmp_path, needed=2_000_000, quota_bytes=1_000_000)
        assert space.known is True
        assert space.enough is False

    def test_a_network_volume_is_not_claimed_about(self):
        """"""
        assert fetch._looks_like_a_network_volume(Path("/workspace/ComfyUI/models"))
        space = fetch._space(Path("/workspace/ComfyUI/models"), 10, 0)
        assert space.known is False
        assert "no claim is made" in space.sentence

    def test_a_local_disk_is_read_normally(self, tmp_path):
        assert not fetch._looks_like_a_network_volume(tmp_path)
        assert fetch._space(tmp_path, 10, 0).known is True

    def test_a_first_run_still_learns_how_much_room_it_has(self, tmp_path):
        """"""
        space = fetch._space(tmp_path / "models" / "not" / "yet", 10, 0)
        assert space.known is True
        assert space.measured_by == "the filesystem"
        assert not (tmp_path / "models").exists()

    def test_the_quota_is_about_the_volume_and_not_a_folder_inside_it(
            self, tmp_path, monkeypatch):
        """"""
        monkeypatch.setattr(fetch, "VOLUME_MOUNT", tmp_path.resolve().parts[1])
        inside = Path("/", fetch.VOLUME_MOUNT, "ComfyUI", "models")
        assert fetch._looks_like_a_network_volume(inside)
        assert fetch._volume_root(inside) == Path("/", fetch.VOLUME_MOUNT)
        assert fetch._volume_root(inside) != inside

    def test_and_that_is_the_disk_the_quota_is_actually_matched_against(
            self, tmp_path, monkeypatch):
        """"""
        monkeypatch.setattr(fetch, "VOLUME_MOUNT", tmp_path.resolve().parts[1])
        walked: list[Path] = []

        def _instead(where):
            walked.append(Path(where))
            return 0

        monkeypatch.setattr(fetch, "_used_bytes", _instead)
        models = Path("/", fetch.VOLUME_MOUNT, "ComfyUI", "models")
        space = fetch._space(models, needed=10, quota_bytes=1_000_000)
        assert walked == [Path("/", fetch.VOLUME_MOUNT)], \
            "it measured the models folder and called that the volume"
        assert space.known is True and space.free_bytes == 1_000_000

    def test_an_ordinary_disk_is_measured_where_it_was_pointed(self, tmp_path):
        """"""
        assert not fetch._looks_like_a_network_volume(tmp_path)
        assert fetch._volume_root(tmp_path / "models") == tmp_path / "models"

    def test_a_quota_for_somebody_elses_disk_is_not_free_space(self, tmp_path):
        """"""
        (tmp_path / "ballast.bin").write_bytes(b"x" * 4096)
        space = fetch._space(tmp_path, 10, 1_000_000, on_this_machine=False)
        assert space.known is False
        assert space.free_bytes == 0, "it walked a disk that was not the one"
        assert "no claim is made" in space.sentence

    def test_but_a_run_larger_than_the_whole_volume_is_settled_anyway(self):
        """"""
        space = fetch._space(Path("/workspace/ComfyUI/models"),
                             200_000_000_000, 150_000_000_000,
                             on_this_machine=False)
        assert space.known is True and space.enough is False
        assert "cannot fit even on an empty one" in space.sentence

    def test_a_figure_measured_on_the_far_disk_is_what_is_subtracted(
            self, tmp_path):
        """"""
        space = fetch._space(tmp_path, 200_000, 1_000_000, used_bytes=900_000,
                             on_this_machine=False)
        assert space.known is True
        assert space.free_bytes == 100_000
        assert space.enough is False

    def test_the_quota_travels_in_the_document_and_the_pod_measures_the_rest(
            self, tmp_path, host, small_shipped):
        """"""
        decided = fetch.plan(
            tmp_path / "pod-models", settings={}, on_this_machine=False,
            quota_bytes=1_000_000,
            bank=_bank(tmp_path, base="base.safetensors", models=[
                {"source": "huggingface", "repo": "some/repo",
                 "revision": "main", "file": "base.safetensors",
                 "dest": "models/diffusion_models", "bytes": len(BODY)}]),
            packs=[])
        doc = fetch.plan_document(decided)
        assert doc["quota_bytes"] == 1_000_000

        arrived = tmp_path / "arrived"
        (arrived / "loras").mkdir(parents=True)
        (arrived / "loras" / "something_else.bin").write_bytes(b"x" * 400_000)
        carried = fetch.plan_from(doc, models_dir=arrived)
        assert carried.quota_bytes == 1_000_000
        assert carried.space.known is True
        assert carried.space.free_bytes == 600_000

    def test_a_run_that_cannot_fit_moves_nothing_and_asks_nobody(
            self, tmp_path, host):
        """"""
        models = tmp_path / "models"
        (models / "loras").mkdir(parents=True)
        (models / "loras" / "ballast.bin").write_bytes(b"x" * len(BODY))
        ready = fetch.plan_from(_doc(host, quota=len(BODY) + 1000),
                                models_dir=models)
        assert ready.space.known is True and ready.space.enough is False
        assert ready.blocked is True

        said: list[str] = []
        report = fetch.run(ready, settings={}, progress=_Progress(said))
        assert report.bytes_moved == 0
        assert report.complete is False
        assert _Host.seen == [], "it started a download it knew could not land"
        volume = next(one for one in report.refused
                      if one.filename == "the volume")
        assert "is free" in volume.why and "run this again" in volume.remedy
        assert not (models / "loras" / "model.safetensors").exists()
        assert (models / "loras" / "ballast.bin").exists(), "it deleted to fit"
        assert said and "free" in said[0]

    def test_room_that_is_merely_unknown_never_stops_a_provision(
            self, tmp_path, host):
        """"""
        ready = fetch.plan_from(_doc(host), models_dir=tmp_path)
        blind = replace(ready, space=fetch.Space(
            False, 0, ready.bytes_to_move, "nothing",
            "Nothing here knows how much room that volume has."))
        assert blind.space.enough is True
        report = fetch.run(blind, settings={})
        assert report.complete
        assert (tmp_path / "loras" / "model.safetensors").read_bytes() == BODY

class TestRunningItTwiceIsSafeAndCheap:
    """"""

    def test_the_second_run_moves_nothing(self, tmp_path, host):
        doc = _doc(host, sha=DIGEST)
        first = fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        moved = len(_Host.seen)
        second = fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        assert first.complete and second.complete
        assert second.bytes_moved == 0
        assert len(_Host.seen) == moved, "it asked again for a file it has"

    def test_the_sidecar_turns_a_rounded_size_into_an_exact_test(
            self, tmp_path, host):
        """"""
        doc = _doc(host, size=int(len(BODY) * 1.02), exact=False)
        fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        beside = json.loads(
            (tmp_path / "loras" / ("model.safetensors" + fetch.SIDECAR_SUFFIX))
            .read_text(encoding="utf-8"))
        assert beside["bytes"] == len(BODY)
        assert beside["sha256"] == DIGEST
        again = fetch.plan_from(doc, models_dir=tmp_path)
        assert again.items[0].state == fetch.PRESENT

    def test_verify_re_reads_what_is_there_and_notices_a_change(
            self, tmp_path, host):
        """"""
        doc = _doc(host, sha=DIGEST)
        fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        where = tmp_path / "loras" / "model.safetensors"
        where.write_bytes(b"z" * len(BODY))

        blind = fetch.run(fetch.plan_from(doc, models_dir=tmp_path), settings={})
        assert blind.complete is True, "no size test can see this"
        assert blind.already_there == ("model.safetensors",)

        looked = fetch.run(fetch.plan_from(doc, models_dir=tmp_path),
                           settings={}, verify=True)
        assert looked.complete is False
        assert "no longer match" in looked.failed[0].why
        assert looked.already_there == ()

    def test_the_plan_digest_is_about_the_bytes_and_not_the_wrapping(
            self, tmp_path, host):
        bank = _bank(tmp_path, base="base.safetensors", models=[
            {"source": "huggingface", "repo": "some/repo", "revision": "main",
             "file": "base.safetensors", "dest": "models/diffusion_models",
             "bytes": len(BODY)}])
        one = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        two = fetch.plan(tmp_path / "models", settings={}, bank=bank, packs=[])
        assert one.digest == two.digest and one.digest != ""

class TestThePodSideEntryPoint:
    """"""

    @pytest.fixture(autouse=True)
    def _keep_the_signal_handlers(self):
        held = {one: signal.getsignal(one)
                for one in (signal.SIGINT, signal.SIGTERM)}
        yield
        for one, was in held.items():
            signal.signal(one, was)

    def test_it_reads_a_plan_runs_it_and_reports_zero(self, tmp_path, host,
                                                      capsys):
        written = tmp_path / "plan.json"
        written.write_text(json.dumps(_doc(host, sha=DIGEST)), encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models"),
                           "--events", "-"])
        assert code == 0
        lines = [json.loads(one) for one in
                 capsys.readouterr().out.strip().splitlines() if one.strip()]
        assert lines[-1]["event"] == "finished"
        assert lines[-1]["complete"] is True

    def test_a_file_that_did_not_arrive_is_a_non_zero_exit(self, tmp_path, host,
                                                           capsys):
        written = tmp_path / "plan.json"
        written.write_text(
            json.dumps(_doc(host, path="/file/absent.safetensors")),
            encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models"),
                           "--events", "-"])
        assert code == 1

    def test_something_that_is_not_a_plan_is_refused(self, tmp_path, capsys):
        written = tmp_path / "plan.json"
        written.write_text(json.dumps({"kind": "recipe_pack"}), encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models")])
        assert code == 2
        assert "not a fetch plan" in capsys.readouterr().err

    def test_a_size_that_is_not_a_number_is_a_refusal_and_not_a_traceback(
            self, tmp_path, capsys):
        """"""
        written = tmp_path / "plan.json"
        doc = _doc("http://renderer.invalid")
        doc["items"][0]["bytes"] = "13GB"
        written.write_text(json.dumps(doc), encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models")])
        assert code == 2
        said = capsys.readouterr().err
        assert "not a number of bytes" in said
        assert "Traceback" not in said

    def test_a_plan_whose_list_of_files_is_not_a_list_is_refused(
            self, tmp_path, capsys):
        """"""
        written = tmp_path / "plan.json"
        written.write_text(json.dumps(
            {"kind": "fetch_plan", "format": 1, "items": "model.safetensors"}),
            encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models")])
        assert code == 2
        assert "is not a list" in capsys.readouterr().err

    def test_a_pod_holding_the_wrong_file_does_not_exit_zero(self, tmp_path,
                                                             host, capsys):
        """"""
        where = tmp_path / "models" / "loras"
        where.mkdir(parents=True)
        (where / "model.safetensors").write_bytes(BODY + b"and then some")
        written = tmp_path / "plan.json"
        written.write_text(json.dumps(_doc(host)), encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models"),
                           "--events", "-"])
        assert code == 1
        lines = [json.loads(one) for one in
                 capsys.readouterr().out.strip().splitlines() if one.strip()]
        assert lines[-1]["complete"] is False
        assert lines[-1]["refused"][0]["file"] == "model.safetensors"

    def test_a_place_to_write_the_facts_that_will_not_open_is_said_plainly(
            self, tmp_path, host, capsys):
        """"""
        written = tmp_path / "plan.json"
        written.write_text(json.dumps(_doc(host)), encoding="utf-8")
        code = fetch.main(["--plan", str(written),
                           "--models-dir", str(tmp_path / "models"),
                           "--events", str(tmp_path / "nowhere" / "facts")])
        assert code == 2
        assert "could not be opened" in capsys.readouterr().err
        assert _Host.seen == []

    def test_a_plan_naming_a_host_this_build_does_not_fetch_from_is_refused(
            self, tmp_path):
        doc = _doc("http://renderer.invalid")
        doc["items"][0]["host"] = "somewhere-else.invalid"
        with pytest.raises(fetch.FetchError):
            fetch.plan_from(doc, models_dir=tmp_path)

class _Progress:
    """"""

    def __init__(self, into: list[str]) -> None:
        self.into = into
        self.steps = 0

    def say(self, step: str) -> None:
        self.into.append(step)

    def finished_step(self) -> None:
        self.steps += 1

@pytest.fixture
def served():
    """"""
    made: list[HTTPServer] = []

    def one(code: int) -> fetch.Source:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: ANN002, ANN003
                pass

            def do_GET(self):  # noqa: N802
                self.send_response(code)
                self.send_header("content-length", "1")
                self.end_headers()
                if code < 400:
                    self.wfile.write(b"x")

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        made.append(server)
        port = server.server_address[1]
        return fetch.Source(
            filename="one.safetensors", host="127.0.0.1",
            url=f"http://127.0.0.1:{port}/one.safetensors",
            dest="loras/one.safetensors")

    yield one
    for server in made:
        server.shutdown()
        server.server_close()

class TestWeatherIsNotADecision:
    """"""

    def test_a_refused_token_is_certain(self, served) -> None:
        source = served(401)
        one = fetch.reach(source, "a-token")
        assert one.why and one.certain, (
            "a token the source rejects will be rejected on the pod too"
        )

    def test_a_deleted_file_is_certain(self, served) -> None:
        one = fetch.reach(served(404))
        assert one.why and one.certain

    def test_a_source_having_a_bad_minute_is_not(self, served) -> None:
        for code in (429, 500, 502, 503):
            one = fetch.reach(served(code))
            assert one.why, code
            assert not one.certain, (
                f"HTTP {code} says nothing about whether the download works, "
                f"and blocking on it makes the button that spends a coin flip"
            )

    def test_a_gated_file_with_no_token_is_certain(self, served) -> None:
        source = replace(served(200), gated=True, token_env="CIVITAI_TOKEN")
        one = fetch.reach(source, "")
        assert one.why and one.certain

    def test_reachable_still_answers_with_the_sentence(self, served) -> None:
        assert fetch.reachable(served(200)) == ""
        assert fetch.reachable(served(404)) == fetch.reach(served(404)).why

class TestEveryRequestSaysWhoItIs:
    """"""

    def test_no_request_in_this_module_is_anonymous(self) -> None:
        """"""
        source = Path("farm/runpod/fetch.py").read_text(encoding="utf-8")
        built = [i for i, line in enumerate(source.splitlines())
                 if "urllib.request.Request(" in line]
        assert built, "this test must follow the requests it guards"
        lines = source.splitlines()
        for at in built:
            window = "\n".join(lines[at:at + 8])
            assert "USER_AGENT" in window, (
                f"the request built at farm/runpod/fetch.py:{at + 1} does not "
                f"identify itself; Civitai answers an anonymous urllib with a "
                f"403 and this repository reads that as a refused credential"
            )

    def test_the_probe_sends_it(self, served) -> None:
        seen: dict[str, str] = {}

        class Watching(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: ANN002, ANN003
                pass

            def do_GET(self):  # noqa: N802
                seen.update(self.headers)
                self.send_response(200)
                self.send_header("content-length", "1")
                self.end_headers()
                self.wfile.write(b"x")

        server = HTTPServer(("127.0.0.1", 0), Watching)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            source = fetch.Source(
                filename="one.safetensors", host="127.0.0.1",
                url=f"http://127.0.0.1:{server.server_address[1]}/one",
                dest="loras/one.safetensors")
            assert fetch.reach(source).why == ""
        finally:
            server.shutdown()
            server.server_close()
        assert seen.get("User-Agent") == fetch.USER_AGENT
        assert seen.get("Range") == "bytes=0-0"
