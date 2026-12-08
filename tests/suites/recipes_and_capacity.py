""""""
from __future__ import annotations

import hashlib
import io
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from PIL import Image

from farm import comfy, graph, queue, recipes, sim

RENDER_SECONDS = 0.02
POLL_SECONDS = 0.005

@pytest.fixture()
def fake():
    """"""
    with sim.Simulator(render_seconds=RENDER_SECONDS) as running:
        yield running

@pytest.fixture()
def engine(fake):
    with comfy.Client(base_url=fake.url, timeout=5.0) as client:
        yield client

@pytest.fixture()
def conn(tmp_path):
    c = queue.connect(tmp_path / "farm.db")
    queue.init(c)
    yield c
    c.close()

@pytest.fixture()
def ready():
    """"""
    shipped = recipes.load(packs=[])
    return recipes.resolve(
        recipes.Bank(recipes=shipped.recipes,
                     slots={"subject": "a-tuned-subject.safetensors",
                            "style": "a-tuned-style.safetensors"},
                     notes=shipped.notes),
        "rpg-hero",
    )

@pytest.fixture()
def add(conn, ready):
    """"""
    counter = {"n": 0}

    def _add(**kw):
        counter["n"] += 1
        params = dict(
            prompt=f"a photograph, number {counter['n']}",
            recipe=ready.recipe.id,
            recipe_digest=ready.digest,
            guidance=ready.recipe.cfg,
            seed=counter["n"],
            width=512,
            height=512,
        )
        params.update(kw)
        ticket, _ = queue.enqueue(conn, **params)
        return ticket

    return _add

def _digest(label: str) -> str:
    """"""
    return hashlib.sha256(label.encode("utf-8")).hexdigest()

def _workflow(ticket, ready) -> dict:
    """"""
    return graph.build(ready, prompt=ticket["prompt"], seed=ticket["seed"],
                       width=ticket["width"], height=ticket["height"],
                       request_digest=ticket["request_digest"],
                       negative=ticket["negative"])

def _await_render(engine, prompt_id: str, timeout: float = 10.0):
    """"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        progress = engine.poll(prompt_id)
        if progress.state != comfy.PENDING:
            return progress
        time.sleep(POLL_SECONDS)
    raise AssertionError(
        f"{prompt_id} was still pending after {timeout}s -- the simulated GPU "
        f"thread is not draining its queue"
    )

def render_one(conn, engine, ready, *, owner: str,
               lease_seconds: int = 300) -> dict:
    """"""
    held = queue.lease(conn, owner=owner, lease_seconds=lease_seconds)
    if not held:
        return {}
    ticket = held[0]
    prompt_id = comfy.prompt_id_for(ticket["request_digest"])
    try:
        engine.submit(_workflow(ticket, ready), prompt_id=prompt_id)
        progress = _await_render(engine, prompt_id)
        if progress.state == comfy.FAILED:
            return queue.fail(conn, ticket["id"], owner=owner,
                              token=ticket["lease_token"],
                              error=progress.error) or {}
        pixels = engine.download(progress.images[0])
    except comfy.Gone as exc:
        return queue.release(conn, ticket["id"], owner=owner,
                             token=ticket["lease_token"],
                             reason=str(exc)) or {}
    except (comfy.EngineError, httpx.HTTPError) as exc:
        return queue.fail(conn, ticket["id"], owner=owner,
                          token=ticket["lease_token"], error=str(exc)) or {}
    return queue.complete(conn, ticket["id"], owner=owner,
                          token=ticket["lease_token"],
                          result=hashlib.sha256(pixels).hexdigest()) or {}

class TestOneEngineRendersOneThingAtATime:
    def test_a_burst_never_overlaps_two_renders(self, fake, engine):
        """"""
        ids = [comfy.prompt_id_for(_digest(f"f{n}"))
               for n in range(8)]
        for prompt_id in ids:
            engine.submit({"9": {}}, prompt_id=prompt_id)
        for prompt_id in ids:
            _await_render(engine, prompt_id)
        assert fake.executed == 8
        assert fake.peak_concurrent == 1, (
            "two renders overlapped inside one engine -- depth is buying "
            "compute concurrency it cannot buy"
        )

    def test_a_submission_returns_before_its_render_finishes(self, fake, engine):
        """"""
        slow = sim.Simulator(render_seconds=0.4)
        try:
            with comfy.Client(base_url=slow.url, timeout=5.0) as client:
                first = comfy.prompt_id_for(_digest("a"))
                second = comfy.prompt_id_for(_digest("b"))
                client.submit({"9": {}}, prompt_id=first)
                started = time.monotonic()
                client.submit({"9": {}}, prompt_id=second)
                submit_took = time.monotonic() - started
                assert submit_took < 0.3, (
                    f"the second submit blocked for {submit_took:.2f}s behind "
                    f"a render -- POST /prompt must return immediately"
                )
                _await_render(client, second, timeout=10)
        finally:
            slow.close()

    def test_front_jumps_the_queue_inside_one_engine(self):
        """"""
        waiting = [comfy.prompt_id_for(_digest(f"w{n}"))
                   for n in range(4)]
        urgent = comfy.prompt_id_for(_digest("urgent"))
        with sim.Simulator(render_seconds=0.3) as slow, \
                comfy.Client(base_url=slow.url, timeout=5.0) as engine:
            for prompt_id in waiting:
                engine.submit({"9": {}}, prompt_id=prompt_id)
            engine.submit({"9": {}}, prompt_id=urgent, front=True)

            _await_render(engine, urgent)
            finished_last = sum(
                1 for prompt_id in waiting
                if engine.poll(prompt_id).state == comfy.PENDING
            )
        assert finished_last > 0, (
            "the urgent submission finished only after every waiting one, so "
            "`front` did nothing"
        )

class TestARenderCompletesWithNoGpuAndNoAccount:
    def test_a_ticket_goes_from_queued_to_done_with_a_real_image(
            self, conn, add, engine, ready):
        ticket = add()
        settled = render_one(conn, engine, ready, owner="laptop/0")
        assert settled["id"] == ticket["id"]
        assert settled["state"] == "done"
        assert settled["result"], "a done ticket must carry its frame"
        assert queue.counts(conn) == {
            "queued": 0, "leased": 0, "done": 1, "dead": 0, "cancelled": 0}

    def test_the_frame_is_an_image_a_library_could_hold(
            self, conn, add, engine, ready):
        """"""
        add()
        held = queue.lease(conn, owner="laptop/0")[0]
        prompt_id = comfy.prompt_id_for(held["request_digest"])
        engine.submit(_workflow(held, ready), prompt_id=prompt_id)
        progress = _await_render(engine, prompt_id)
        pixels = engine.download(progress.images[0])

        frame = Image.open(io.BytesIO(pixels))
        assert frame.format == "PNG"
        assert frame.size == (48, 48)

        done = queue.complete(conn, held["id"], owner="laptop/0",
                              token=held["lease_token"],
                              result=hashlib.sha256(pixels).hexdigest())
        assert done["result"] == hashlib.sha256(pixels).hexdigest()

    def test_two_tickets_produce_two_different_frames(
            self, conn, add, engine, ready):
        """"""
        add()
        add()
        first = render_one(conn, engine, ready, owner="laptop/0")
        second = render_one(conn, engine, ready, owner="laptop/0")
        assert first["result"] and second["result"]
        assert first["result"] != second["result"]

    def test_an_empty_queue_renders_nothing_and_does_not_raise(
            self, conn, engine, ready):
        """"""
        assert render_one(conn, engine, ready, owner="laptop/0") == {}

class TestFailureArrivesTheWayARealOneDoes:
    def test_a_failed_render_is_reported_after_a_successful_submit(self, conn, add):
        """"""
        with sim.Simulator(render_seconds=RENDER_SECONDS, fail_rate=1.0) as bad:
            with comfy.Client(base_url=bad.url, timeout=5.0) as client:
                prompt_id = comfy.prompt_id_for(_digest("c"))
                assert client.submit({"9": {}}, prompt_id=prompt_id) == prompt_id
                progress = _await_render(client, prompt_id)
                assert progress.state == comfy.FAILED
                assert "simulated failure" in progress.error

    def test_a_failed_render_charges_an_attempt_and_requeues(
            self, conn, add, ready):
        """"""
        with sim.Simulator(render_seconds=RENDER_SECONDS, fail_rate=1.0) as bad:
            with comfy.Client(base_url=bad.url, timeout=5.0) as client:
                add(max_attempts=3)
                settled = render_one(conn, client, ready, owner="laptop/0")
                assert settled["state"] == "queued"
                assert settled["attempts"] == 1
                assert "simulated failure" in settled["last_error"]

class TestTheClientDoesNotCareWhereTheEngineIs:
    def test_the_engine_sees_a_named_user_agent(self, fake, engine):
        """"""
        engine.submit({"9": {}}, prompt_id=comfy.prompt_id_for(_digest("d")))
        assert fake.user_agents == {comfy.USER_AGENT}
        assert not any(agent.startswith("Python-urllib")
                       for agent in fake.user_agents)

    def test_a_box_with_no_token_is_served_not_refused(self, fake):
        """"""
        with comfy.Client(base_url=fake.url, timeout=5.0) as client:
            assert "Authorization" not in client._http.headers
            prompt_id = comfy.prompt_id_for(_digest("e"))
            assert client.submit({"9": {}}, prompt_id=prompt_id) == prompt_id

    def test_a_token_becomes_a_bearer_header(self, fake):
        """"""
        with comfy.Client(base_url=fake.url, token="s3cret", timeout=5.0) as c:
            assert c._http.headers["Authorization"] == "Bearer s3cret"

    def test_an_empty_base_url_is_refused_by_name(self):
        with pytest.raises(ValueError, match="COMFY_URL"):
            comfy.Client(base_url="   ")

    def test_a_404_reads_as_the_engine_being_gone(self, engine):
        """"""
        with pytest.raises(comfy.Gone, match="Release the ticket"):
            engine.download({"filename": "a-file-this-engine-never-made.png"})

    def test_a_gone_engine_refunds_the_attempt_rather_than_spending_it(
            self, conn, add, engine, ready, monkeypatch):
        add(max_attempts=3)
        monkeypatch.setattr(
            comfy.Client, "download",
            lambda self, image: (_ for _ in ()).throw(comfy.Gone("it vanished")))
        settled = render_one(conn, engine, ready, owner="laptop/0")
        assert settled["state"] == "queued"
        assert settled["attempts"] == 0, (
            "an engine disappearing must not spend a ticket's attempt cap"
        )

    def test_a_prompt_id_needs_a_real_digest(self):
        with pytest.raises(ValueError, match="at least 32"):
            comfy.prompt_id_for("abc")

    def test_the_prompt_id_is_the_request_digest(self, conn, add):
        """"""
        ticket = add()
        again = queue.get(conn, ticket["id"])
        assert comfy.prompt_id_for(ticket["request_digest"]) \
            == comfy.prompt_id_for(again["request_digest"])

class _FlakyGateway(BaseHTTPRequestHandler):
    """"""
    bad_gets = 0
    seen: dict = {}

    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        self.seen["get"] = self.seen.get("get", 0) + 1
        if self.seen["get"] <= self.bad_gets:
            self._send(503, b'{"error":"bad gateway"}')
            return
        prompt_id = self.path[len("/history/"):]
        self._send(200, json.dumps({prompt_id: {
            "status": {"status_str": "success", "completed": True,
                       "messages": []},
            "outputs": {"9": {"images": [{"filename": "x.png",
                                          "subfolder": "",
                                          "type": "output"}]}},
        }}).encode())

    def do_POST(self):
        self.seen["post"] = self.seen.get("post", 0) + 1
        self._send(503, b'{"error":"bad gateway"}')

    def _send(self, code, body):
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

@pytest.fixture()
def flaky():
    """"""
    running = []

    def _start(bad_gets: int):
        seen: dict = {}
        handler = type("BoundFlaky", (_FlakyGateway,),
                       {"bad_gets": bad_gets, "seen": seen})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        running.append((server, thread))
        return f"http://127.0.0.1:{server.server_address[1]}", seen

    yield _start
    for server, thread in running:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)

class TestAFlakyProxyIsNotAFailedTicket:
    def test_a_gateway_error_on_a_read_is_retried(self, flaky, monkeypatch):
        monkeypatch.setattr(comfy, "GATEWAY_BACKOFF_SECONDS", 0.0)
        url, seen = flaky(bad_gets=2)
        with comfy.Client(base_url=url, timeout=2.0) as client:
            progress = client.poll(comfy.prompt_id_for(_digest("f")))
        assert progress.state == comfy.DONE
        assert seen["get"] == 3, "the read should have been retried twice"

    def test_a_read_that_never_recovers_still_gives_up(self, flaky, monkeypatch):
        monkeypatch.setattr(comfy, "GATEWAY_BACKOFF_SECONDS", 0.0)
        url, seen = flaky(bad_gets=99)
        with comfy.Client(base_url=url, timeout=2.0) as client:
            with pytest.raises(comfy.EngineError, match="503"):
                client.poll(comfy.prompt_id_for(_digest("g")))
        assert seen["get"] == comfy.GATEWAY_RETRIES + 1, (
            "a retry loop with no bound is a worker that never reports"
        )

    def test_a_submit_is_never_retried(self, flaky, monkeypatch):
        """"""
        monkeypatch.setattr(comfy, "GATEWAY_BACKOFF_SECONDS", 0.0)
        url, seen = flaky(bad_gets=0)
        with comfy.Client(base_url=url, timeout=2.0) as client:
            with pytest.raises(comfy.EngineError, match="/prompt"):
                client.submit({"9": {}}, prompt_id=comfy.prompt_id_for(_digest("h")))
        assert seen["post"] == 1

class TestFreeMemoryIsBestEffortAlways:
    def test_an_engine_that_obliges_says_so(self, fake, engine):
        assert engine.free_memory() is True
        assert fake.free_calls == 1

    def test_an_engine_that_refuses_does_not_fail_a_ticket(self, flaky):
        """"""
        url, _ = flaky(bad_gets=0)
        with comfy.Client(base_url=url, timeout=2.0) as client:
            assert client.free_memory() is False

    def test_an_engine_that_is_not_there_does_not_raise(self):
        with comfy.Client(base_url="http://127.0.0.1:1", timeout=0.5) as c:
            assert c.free_memory() is False

SHIPPED_ADAPTER = "krea2_darkbrush.safetensors"
TUNED_ADAPTER = "a-tuned-subject.safetensors"

def _recipe(recipe_id: str, loras: list, **over) -> dict:
    """"""
    written = dict(id=recipe_id, label=recipe_id, engine="ksampler",
                   base="a-checkpoint.safetensors", steps=12, cfg=1.0,
                   sampler="euler", scheduler="simple", loras=loras)
    written.update(over)
    return written

@pytest.fixture()
def bank_at(tmp_path):
    """"""
    packs_dir = tmp_path / "packs"
    packs_dir.mkdir()

    def _build(*, written, packs=None, bank_slots=None):
        document = {"kind": "recipe_pack", "format": 1, "recipes": written}
        if bank_slots is not None:
            document["slots"] = bank_slots
        bank_path = tmp_path / "recipes.json"
        bank_path.write_text(json.dumps(document), encoding="utf-8")
        for name, body in (packs or {}).items():
            (packs_dir / name).write_text(json.dumps(body), encoding="utf-8")
        return recipes.load(bank=bank_path,
                            packs=sorted(packs_dir.glob("*.local.json")))

    return _build

class TestASlotIsFilledInPlace:
    def test_a_filled_slot_is_the_same_stack_as_the_adapter_written_inline(
            self, bank_at, tmp_path):
        """"""
        slotted = bank_at(
            written=[_recipe("portrait", [["@subject", 0.6],
                                          [SHIPPED_ADAPTER, 0.8]])],
            packs={"studio.local.json": {"kind": "recipe_pack",
                                         "slots": {"subject": TUNED_ADAPTER}}},
        )
        inline_dir = tmp_path / "inline"
        inline_dir.mkdir()
        inline_path = inline_dir / "recipes.json"
        inline_path.write_text(json.dumps({
            "kind": "recipe_pack", "format": 1,
            "recipes": [_recipe("portrait", [[TUNED_ADAPTER, 0.6],
                                             [SHIPPED_ADAPTER, 0.8]])],
        }), encoding="utf-8")
        inline = recipes.load(bank=inline_path, packs=[])

        filled = recipes.resolve(slotted, "portrait")
        written = recipes.resolve(inline, "portrait")
        assert filled.loras == written.loras
        assert filled.digest == written.digest, (
            "a filled slot and the same adapter written inline must be one "
            "piece of work, or two machines disagree about what they have "
            "already rendered"
        )
        assert filled.note == ""

    def test_the_filling_lands_at_its_own_index_and_strength(self, bank_at):
        bank = bank_at(
            written=[_recipe("stack", [["first.safetensors", 0.4],
                                       ["@subject", 0.6],
                                       ["last.safetensors", 0.9]])],
            packs={"a.local.json": {"kind": "recipe_pack",
                                    "slots": {"subject": TUNED_ADAPTER}}},
        )
        assert recipes.resolve(bank, "stack").loras == (
            ("first.safetensors", 0.4),
            (TUNED_ADAPTER, 0.6),
            ("last.safetensors", 0.9),
        )

class TestAPackCannotReorderOrReweight:
    """"""

    def test_a_filling_carrying_a_strength_is_dropped_and_reported(self, bank_at):
        bank = bank_at(
            written=[_recipe("stack", [["@subject", 0.6]])],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "slots": {"subject": [TUNED_ADAPTER, 0.95]}}},
        )
        assert bank.slots == {}, "a weight in a filling must not be honoured"
        assert any("carries a strength" in note.what for note in bank.notes)
        ready = recipes.resolve(bank, "stack")
        assert ready.unfilled == ("subject",)
        assert ready.loras == ()

    def test_filling_a_slot_no_recipe_references_adds_nothing(self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("stack", [[SHIPPED_ADAPTER, 0.8]])],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "slots": {"subject": TUNED_ADAPTER,
                          "style": "another.safetensors"}}},
        )
        assert recipes.resolve(bank, "stack").loras == ((SHIPPED_ADAPTER, 0.8),)

    def test_a_filling_that_names_no_adapter_file_is_dropped(self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("stack", [["@subject", 0.6]])],
            packs={"a.local.json": {"kind": "recipe_pack",
                                    "slots": {"subject": "my favourite lora"}}},
        )
        assert bank.slots == {}
        assert any(".safetensors" in note.what for note in bank.notes)

    def test_a_filling_that_is_a_path_is_dropped(self, bank_at):
        bank = bank_at(
            written=[_recipe("stack", [["@subject", 0.6]])],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "slots": {"subject": "../../etc/x.safetensors"}}},
        )
        assert bank.slots == {}
        assert any("path rather than a filename" in note.what
                   for note in bank.notes)

class TestAnUnfilledSlotIsDroppedAndReported:
    """"""

    def test_the_slot_is_dropped_and_the_rest_of_the_stack_survives(self, bank_at):
        bank = bank_at(written=[_recipe("portrait", [["@subject", 0.6],
                                                     [SHIPPED_ADAPTER, 0.8],
                                                     ["@style", 0.8]])])
        ready = recipes.resolve(bank, "portrait")
        assert ready.loras == ((SHIPPED_ADAPTER, 0.8),)
        assert ready.unfilled == ("subject", "style")

    def test_the_note_says_what_is_empty_in_plain_words(self, bank_at):
        bank = bank_at(written=[_recipe("portrait", [["@subject", 0.6]])])
        note = recipes.resolve(bank, "portrait").note
        assert "@subject" in note
        assert "untuned, not" in note, (
            "the note has to say the render is real; an operator reading "
            "'slot empty' with no more than that files a bug"
        )

    def test_the_note_lists_what_is_filled_so_a_typo_is_visible(self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("portrait", [["@subjectt", 0.6]])],
            packs={"a.local.json": {"kind": "recipe_pack",
                                    "slots": {"subject": TUNED_ADAPTER}}},
        )
        note = recipes.resolve(bank, "portrait").note
        assert "@subjectt" in note and "@subject" in note

    def test_an_unfilled_slot_is_not_an_error(self, bank_at):
        bank = bank_at(written=[_recipe("portrait", [["@subject", 0.6]])])
        ready = recipes.resolve(bank, "portrait")
        assert ready.digest, "an untuned recipe still has an identity"
        assert ready.loras == ()

    def test_the_bank_names_every_empty_slot_before_a_render_is_asked_for(
            self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("a", [["@subject", 0.6]]),
                     _recipe("b", [["@style", 0.8], ["@subject", 0.6]])],
            packs={"p.local.json": {"kind": "recipe_pack",
                                    "slots": {"subject": TUNED_ADAPTER}}},
        )
        assert bank.unfilled_slots() == ("style",)

    def test_two_machines_filling_a_slot_differently_are_doing_different_work(
            self, bank_at, tmp_path):
        """"""
        written = [_recipe("portrait", [["@subject", 0.6]])]
        empty = bank_at(written=written)
        filled = bank_at(written=written,
                         packs={"z.local.json": {
                             "kind": "recipe_pack",
                             "slots": {"subject": TUNED_ADAPTER}}})
        assert recipes.resolve(empty, "portrait").digest \
            != recipes.resolve(filled, "portrait").digest

class TestAPackMergesOverTheShippedBank:
    def test_a_pack_adds_a_recipe(self, bank_at):
        bank = bank_at(
            written=[_recipe("shipped", [[SHIPPED_ADAPTER, 0.8]])],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "recipes": [_recipe("mine", [[TUNED_ADAPTER, 0.7]])]}},
        )
        assert set(bank.recipes) == {"shipped", "mine"}

    def test_a_pack_overrides_a_shipped_recipe_by_reusing_its_id(self, bank_at):
        bank = bank_at(
            written=[_recipe("portrait", [[SHIPPED_ADAPTER, 0.8]], steps=12)],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "recipes": [_recipe("portrait", [[TUNED_ADAPTER, 0.7]],
                                    steps=20)]}},
        )
        overridden = bank.recipes["portrait"]
        assert overridden.steps == 20
        assert overridden.loras == ((TUNED_ADAPTER, 0.7),)
        assert overridden.source == "a.local.json", (
            "a report that cannot say which file a recipe came from cannot "
            "help anybody find the one they need to edit"
        )

    def test_later_filename_wins_between_two_packs(self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("portrait", [[SHIPPED_ADAPTER, 0.8]])],
            packs={
                "a-first.local.json": {"kind": "recipe_pack",
                                       "slots": {"subject": "first.safetensors"}},
                "b-second.local.json": {"kind": "recipe_pack",
                                        "slots": {"subject": "second.safetensors"}},
            },
        )
        assert bank.slots["subject"] == "second.safetensors"

    def test_the_same_validation_runs_against_a_pack(self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("shipped", [[SHIPPED_ADAPTER, 0.8]])],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "recipes": [_recipe("mine", [[TUNED_ADAPTER, 0.7]],
                                    steps="twelve", shft=3.16)]}},
        )
        assert bank.recipes["mine"].steps == 20, "repaired to the default"
        assert any("shft" in note.where for note in bank.notes), (
            "a mistyped field must be reported, or it builds a graph "
            "byte-identical to one without it and scores as an arm"
        )

    def test_a_pack_is_never_refused(self, bank_at):
        """"""
        bank = bank_at(
            written=[_recipe("shipped", [[SHIPPED_ADAPTER, 0.8]])],
            packs={"a.local.json": {
                "kind": "recipe_pack",
                "nonsense": {"deeply": ["wrong"]},
                "slots": "not a map",
                "recipes": [_recipe("mine", [[TUNED_ADAPTER, 99.0]])]}},
        )
        assert set(bank.recipes) == {"shipped", "mine"}
        assert bank.recipes["mine"].loras == ((TUNED_ADAPTER, 3.0),), \
            "a strength beyond a usable range is clamped, not honoured"
        assert len(bank.notes) >= 3

class TestTheShippedBank:
    """"""

    def test_it_loads_from_a_fresh_clone_with_nothing_to_report(self):
        bank = recipes.load(packs=[])
        assert bank.recipes, "the committed bank is the default recipe list"
        assert [str(n) for n in bank.notes] == []

    def test_every_shipped_recipe_renders_untuned_rather_than_not_at_all(self):
        """"""
        bank = recipes.load(packs=[])
        for recipe_id in bank.recipes:
            ready = recipes.resolve(bank, recipe_id)
            assert ready.loras, (
                f"{recipe_id} resolves to an empty stack on a fresh clone, so "
                f"it ships nothing general-purpose to render with"
            )
            assert ready.recipe.base, f"{recipe_id} names no checkpoint"
            if ready.unfilled:
                assert ready.note

    def test_it_fills_no_slots_itself(self):
        """"""
        bank = recipes.load(packs=[])
        assert bank.slots == {}
        assert bank.unfilled_slots(), (
            "the shipped bank declares no slots at all, so nothing here is "
            "protecting the boundary the slots exist for"
        )

    def test_a_filling_in_the_committed_bank_is_dropped_and_reported(
            self, bank_at):
        bank = bank_at(written=[_recipe("portrait", [["@subject", 0.6]])],
                       bank_slots={"subject": TUNED_ADAPTER})
        assert bank.slots == {}
        assert any("in git" in note.what for note in bank.notes)

    def test_the_example_pack_is_documentation_and_is_not_loaded(self):
        """"""
        assert (recipes.PACKS_DIR / "example.json").is_file()
        assert recipes.PACK_GLOB == "*.local.json"
        assert "example-fantasy" not in recipes.load().recipes

    def test_no_local_pack_is_sitting_beside_it(self):
        assert list(recipes.PACKS_DIR.glob(recipes.PACK_GLOB)) == []

class TestTheDigestCoversContentsNotIdentity:
    def test_two_ids_with_one_stack_are_one_piece_of_work(self, bank_at):
        """"""
        bank = bank_at(written=[
            _recipe("portrait", [[SHIPPED_ADAPTER, 0.8]]),
            _recipe("portrait-renamed", [[SHIPPED_ADAPTER, 0.8]]),
        ])
        assert recipes.resolve(bank, "portrait").digest \
            == recipes.resolve(bank, "portrait-renamed").digest

    def test_one_id_with_two_stacks_is_two_pieces_of_work(self, bank_at):
        """"""
        shipped = bank_at(written=[_recipe("portrait", [[SHIPPED_ADAPTER, 0.8]])])
        tuned = bank_at(
            written=[_recipe("portrait", [[SHIPPED_ADAPTER, 0.8]])],
            packs={"z.local.json": {
                "kind": "recipe_pack",
                "recipes": [_recipe("portrait", [[TUNED_ADAPTER, 0.8]])]}},
        )
        assert recipes.resolve(shipped, "portrait").digest \
            != recipes.resolve(tuned, "portrait").digest

    @pytest.mark.parametrize("change", [
        {"base": "another-checkpoint.safetensors"},
        {"engine": "clownshark"},
        {"steps": 24},
        {"cfg": 3.5},
        {"sampler": "dpmpp_2m"},
        {"scheduler": "beta"},
    ])
    def test_every_setting_that_shapes_a_render_is_in_the_digest(
            self, bank_at, change):
        one = bank_at(written=[_recipe("r", [[SHIPPED_ADAPTER, 0.8]])])
        other = bank_at(written=[_recipe("r", [[SHIPPED_ADAPTER, 0.8]], **change)])
        assert recipes.resolve(one, "r").digest \
            != recipes.resolve(other, "r").digest, f"{change} changes the render"

    def test_a_label_is_not_part_of_the_work(self, bank_at):
        one = bank_at(written=[_recipe("r", [[SHIPPED_ADAPTER, 0.8]],
                                       label="Portrait")])
        other = bank_at(written=[_recipe("r", [[SHIPPED_ADAPTER, 0.8]],
                                         label="Portrait, warm")])
        assert recipes.resolve(one, "r").digest \
            == recipes.resolve(other, "r").digest

    def test_stack_order_changes_the_digest(self, bank_at):
        """"""
        one = bank_at(written=[_recipe("r", [["a.safetensors", 0.5],
                                             ["b.safetensors", 0.8]])])
        other = bank_at(written=[_recipe("r", [["b.safetensors", 0.8],
                                               ["a.safetensors", 0.5]])])
        assert recipes.resolve(one, "r").digest \
            != recipes.resolve(other, "r").digest

    def test_a_digest_feeds_the_queue_that_stores_it(self, conn, bank_at):
        """"""
        bank = bank_at(written=[_recipe("portrait", [[SHIPPED_ADAPTER, 0.8]],
                                        cfg=1.0)])
        ready = recipes.resolve(bank, "portrait")
        ticket, is_new = queue.enqueue(
            conn, prompt="a lighthouse", recipe=ready.recipe.id,
            recipe_digest=ready.digest, guidance=ready.recipe.cfg,
            negative="blurry", seed=1, width=512, height=512)
        assert is_new
        assert ticket["recipe_digest"] == ready.digest
        assert ticket["negative"] == "", (
            "the shipped bank runs at cfg 1.0, where the graph zeroes negative "
            "conditioning — so the queue must not store text that cannot "
            "change one pixel"
        )

class TestARecipeThatIsNotThere:
    def test_resolving_an_unknown_recipe_names_what_is_known(self, bank_at):
        bank = bank_at(written=[_recipe("portrait", [[SHIPPED_ADAPTER, 0.8]])])
        with pytest.raises(recipes.RecipeError, match="portrait"):
            recipes.resolve(bank, "no-such-recipe")

    def test_a_missing_shipped_bank_is_an_install_fault(self, tmp_path):
        with pytest.raises(recipes.RecipeError, match="incomplete checkout"):
            recipes.load(bank=tmp_path / "not-here.json", packs=[])
