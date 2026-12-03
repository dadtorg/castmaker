""""""
from __future__ import annotations

import hashlib
import random
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from farm import comfy, graph, queue, sim

@pytest.fixture()
def db(tmp_path):
    """"""
    path = tmp_path / "farm.db"
    conn = queue.connect(path)
    queue.init(conn)
    conn.close()
    return path

@pytest.fixture()
def conn(db):
    """"""
    c = queue.connect(db)
    yield c
    c.close()

@pytest.fixture()
def t0() -> datetime:
    """"""
    return datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)

@pytest.fixture()
def add(conn):
    """"""
    counter = {"n": 0}

    def _add(**kw):
        counter["n"] += 1
        params = dict(
            prompt=f"a photograph, number {counter['n']}",
            recipe="portrait-warm",
            recipe_digest="sha256-of-portrait-warm-as-shipped",
            guidance=7.5,
            seed=counter["n"],
            width=1024,
            height=1360,
        )
        params.update(kw)
        ticket, _ = queue.enqueue(conn, **params)
        return ticket

    return _add

def _drain(errors: list[BaseException]):
    """"""
    def wrap(fn):
        def run():
            try:
                fn()
            except BaseException as exc:  # noqa: BLE001 - re-raised in the test
                errors.append(exc)
        return run
    return wrap

def _table_exists(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone() is not None

class TestTheMigrationLadder:
    """"""

    def test_init_stamps_the_version_it_applied(self, tmp_path):
        conn = queue.connect(tmp_path / "farm.db")
        queue.init(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == \
            queue.SCHEMA_VERSION
        conn.close()

    def test_init_twice_changes_nothing(self, conn, add):
        add()
        queue.init(conn)
        assert conn.execute("PRAGMA user_version").fetchone()[0] == \
            queue.SCHEMA_VERSION
        assert queue.counts(conn)["queued"] == 1

    def test_a_database_from_a_newer_build_is_refused_by_number(self, tmp_path):
        """"""
        conn = queue.connect(tmp_path / "farm.db")
        queue.init(conn)
        conn.execute(f"PRAGMA user_version = {queue.SCHEMA_VERSION + 1}")
        with pytest.raises(queue.QueueError, match="newer Castmaker"):
            queue.init(conn)
        conn.close()

    def test_an_unstamped_database_with_tickets_is_refused(self, tmp_path):
        """"""
        conn = queue.connect(tmp_path / "farm.db")
        conn.execute("CREATE TABLE tickets (id TEXT PRIMARY KEY)")
        with pytest.raises(queue.QueueError, match="predates the migration"):
            queue.init(conn)
        conn.close()

    def test_a_migration_that_fails_partway_leaves_nothing_behind(
            self, monkeypatch, tmp_path):
        """"""
        conn = queue.connect(tmp_path / "farm.db")
        queue.init(conn)
        broken = ("CREATE TABLE half_applied (id TEXT)", "THIS IS NOT SQL")
        monkeypatch.setattr(queue, "MIGRATIONS",
                            (queue.MIGRATIONS[0], broken))
        monkeypatch.setattr(queue, "SCHEMA_VERSION", 2)

        with pytest.raises(sqlite3.OperationalError):
            queue.init(conn)

        assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
        assert not _table_exists(conn, "half_applied")
        conn.close()

class TestRequestIdentity:
    def test_a_new_ticket_starts_queued_with_no_attempts_and_no_result(self, add):
        t = add()
        assert t["state"] == "queued"
        assert t["attempts"] == 0
        assert t["lease_owner"] is None
        assert t["lease_token"] is None
        assert t["result"] is None
        assert t["finished_at"] is None

    def test_the_same_work_asked_for_twice_is_one_ticket(self, conn, add):
        first = add(seed=7)
        second = add(seed=7, prompt=first["prompt"])
        assert first["id"] == second["id"]
        assert queue.counts(conn)["queued"] == 1

    @pytest.mark.parametrize("change", [
        {"prompt": "a different lighthouse"},
        {"recipe": "cinematic"},
        {"recipe_digest": "sha256-of-portrait-warm-as-a-pack-overrode-it"},
        {"engine_pool": "replicate"},
        {"seed": 8},
        {"width": 1280},
        {"height": 1024},
        {"negative": "blurry"},
    ])
    def test_changing_any_determining_field_makes_a_new_ticket(
            self, conn, change):
        base = dict(prompt="a lighthouse", negative="", recipe="portrait-warm",
                    recipe_digest="sha256-shipped", engine_pool="comfy",
                    guidance=7.5, seed=7, width=1024, height=1360)
        queue.enqueue(conn, **base)
        _, is_new = queue.enqueue(conn, **{**base, **change})
        assert is_new is True, f"{change} should be different work"
        assert queue.counts(conn)["queued"] == 2

    def test_a_pack_overriding_a_recipe_id_is_different_work(self, conn):
        """"""
        shipped = dict(prompt="a pier", recipe="portrait-warm", guidance=7.5,
                       seed=3, width=1024, height=1360)
        a, new_a = queue.enqueue(conn, recipe_digest="sha256-shipped", **shipped)
        b, new_b = queue.enqueue(conn, recipe_digest="sha256-tuned", **shipped)
        assert new_a and new_b
        assert a["id"] != b["id"]

    def test_a_recipe_digest_is_required(self, conn):
        with pytest.raises(queue.QueueError, match="recipe_digest is empty"):
            queue.enqueue(conn, prompt="a pier", recipe="portrait-warm",
                          recipe_digest="  ", guidance=7.5, seed=1,
                          width=512, height=512)

    @pytest.mark.parametrize("bad,message", [
        ({"prompt": "   "}, "prompt is empty"),
        ({"recipe": ""}, "recipe is empty"),
        ({"width": 0}, "size must be positive"),
        ({"height": -5}, "size must be positive"),
        ({"max_attempts": 0}, "max_attempts"),
    ])
    def test_unrenderable_work_is_refused_at_the_door(self, conn, bad, message):
        params = dict(prompt="a lighthouse", recipe="portrait-warm",
                      recipe_digest="d", guidance=7.5, seed=1,
                      width=1024, height=1360)
        params.update(bad)
        with pytest.raises(queue.QueueError, match=message):
            queue.enqueue(conn, **params)

    def test_get_by_digest_finds_the_same_ticket_enqueue_would(self, conn):
        """"""
        ask = dict(prompt="a pier", negative="grainy", recipe="portrait-warm",
                   recipe_digest="d", engine_pool="", guidance=7.5,
                   seed=3, width=1024, height=1360)
        t, _ = queue.enqueue(conn, **ask)
        found = queue.get_by_digest(conn, queue.request_digest(**ask))
        assert found["id"] == t["id"]

    def test_an_unknown_ticket_is_none_not_an_error(self, conn):
        assert queue.get(conn, "tkt_nope") is None

class TestDeadNegativeText:
    """"""

    def test_a_negative_at_guidance_one_is_not_stored(self, conn):
        t, _ = queue.enqueue(conn, prompt="a pier", recipe="r",
                             recipe_digest="d", guidance=1.0,
                             negative="blurry, low quality", seed=1,
                             width=512, height=512)
        assert t["negative"] == ""

    def test_two_asks_differing_only_by_dead_negative_are_one_ticket(self, conn):
        ask = dict(prompt="a pier", recipe="r", recipe_digest="d",
                   guidance=1.0, seed=1, width=512, height=512)
        first, new_first = queue.enqueue(conn, negative="blurry", **ask)
        second, new_second = queue.enqueue(conn, negative="", **ask)
        assert new_first is True and new_second is False
        assert first["id"] == second["id"]

    def test_above_guidance_one_the_negative_is_live_and_distinguishes(self, conn):
        ask = dict(prompt="a pier", recipe="r", recipe_digest="d",
                   guidance=7.5, seed=1, width=512, height=512)
        first, _ = queue.enqueue(conn, negative="blurry", **ask)
        second, is_new = queue.enqueue(conn, negative="", **ask)
        assert is_new is True
        assert first["id"] != second["id"]
        assert first["negative"] == "blurry"

    def test_below_guidance_one_the_negative_is_dead_too(self, conn):
        """"""
        t, _ = queue.enqueue(conn, prompt="a pier", recipe="r",
                             recipe_digest="d", guidance=0.5,
                             negative="blurry", seed=1, width=512, height=512)
        assert t["negative"] == ""

    def test_the_queue_and_the_graph_agree_on_the_threshold(self):
        """"""
        assert queue.GUIDANCE_WITHOUT_NEGATIVE \
            == graph.GUIDANCE_WITHOUT_NEGATIVE

class TestLease:
    def test_an_empty_queue_gives_nothing_and_does_not_raise(self, conn):
        assert queue.lease(conn, owner="w1") == []

    def test_leasing_marks_the_ticket_and_charges_one_attempt(self, conn, add, t0):
        add()
        held = queue.lease(conn, owner="pod-a/0", now=t0)
        assert len(held) == 1
        assert held[0]["state"] == "leased"
        assert held[0]["lease_owner"] == "pod-a/0"
        assert held[0]["lease_token"]
        assert held[0]["attempts"] == 1

    def test_a_lease_batch_fills_the_buffer_in_one_transaction(self, conn, add):
        for _ in range(5):
            add()
        queue.lease(conn, owner="pod-a/0", n=3)
        assert queue.counts(conn) == {
            "queued": 2, "leased": 3, "done": 0, "dead": 0, "cancelled": 0}

    def test_a_batch_larger_than_the_queue_takes_what_is_there(self, conn, add):
        add()
        assert len(queue.lease(conn, owner="w1", n=10)) == 1

    def test_every_ticket_gets_its_own_token(self, conn, add):
        for _ in range(3):
            add()
        held = queue.lease(conn, owner="w1", n=3)
        assert len({h["lease_token"] for h in held}) == 3, \
            "a shared token would let one result close another ticket"

    def test_two_workers_never_get_the_same_ticket(self, conn, add):
        add()
        assert len(queue.lease(conn, owner="w1")) == 1
        assert queue.lease(conn, owner="w2") == [], \
            "the second worker must find the queue empty"

    def test_an_anonymous_lease_is_refused(self, conn, add):
        add()
        with pytest.raises(queue.QueueError, match="owner must be named"):
            queue.lease(conn, owner="  ")

    def test_lease_size_must_be_positive(self, conn):
        with pytest.raises(queue.QueueError, match="at least 1"):
            queue.lease(conn, owner="w1", n=0)

class TestPriority:
    def test_lower_priority_number_runs_first(self, conn, add):
        add(priority=queue.PRIORITY_BACKFILL)
        urgent = add(priority=queue.PRIORITY_URGENT)
        add(priority=queue.PRIORITY_NORMAL)
        assert queue.lease(conn, owner="w1")[0]["id"] == urgent["id"]

    def test_equal_priority_is_strictly_oldest_first(self, conn, add):
        made = [add(priority=queue.PRIORITY_NORMAL) for _ in range(4)]
        held = queue.lease(conn, owner="w1", n=4)
        assert [h["id"] for h in held] == [m["id"] for m in made]

    def test_urgent_work_added_later_still_goes_first(self, conn, add):
        """"""
        for _ in range(10):
            add(priority=queue.PRIORITY_BACKFILL)
        late = add(priority=queue.PRIORITY_URGENT)
        assert queue.lease(conn, owner="w1")[0]["id"] == late["id"]

class TestTheResultAndItsToken:
    def test_completing_records_what_came_out(self, conn, add, t0):
        t = add()
        held = queue.lease(conn, owner="w1", now=t0)[0]
        done = queue.complete(conn, t["id"], owner="w1",
                              token=held["lease_token"],
                              result="sha256:abc", now=t0)
        assert done["state"] == "done"
        assert done["result"] == "sha256:abc"
        assert done["finished_at"] is not None
        assert done["lease_owner"] is None
        assert done["lease_token"] is None

    def test_a_result_is_required_and_may_not_be_blank(self, conn, add):
        """"""
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        with pytest.raises(queue.QueueError, match="needs the result"):
            queue.complete(conn, t["id"], owner="w1",
                           token=held["lease_token"], result="   ")
        assert queue.get(conn, t["id"])["state"] == "leased"

    def test_a_result_cannot_land_without_a_matching_token(self, conn, add):
        """"""
        t = add()
        first = queue.lease(conn, owner="w1")[0]
        queue.release(conn, t["id"], owner="w1", token=first["lease_token"])
        second = queue.lease(conn, owner="w2")[0]

        surplus = queue.complete(conn, t["id"], owner="w1",
                                 token=first["lease_token"],
                                 result="sha256:from-the-ghost")
        assert surplus is None, "the old owner's result must be refused"
        after = queue.get(conn, t["id"])
        assert after["state"] == "leased"
        assert after["result"] is None, "a refused result must not be written"

        real = queue.complete(conn, t["id"], owner="w2",
                              token=second["lease_token"],
                              result="sha256:from-the-owner")
        assert real["state"] == "done"
        assert real["result"] == "sha256:from-the-owner"

    def test_the_right_token_from_the_wrong_owner_is_refused(self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        assert queue.complete(conn, t["id"], owner="w2",
                              token=held["lease_token"], result="x") is None

    def test_completing_an_unleased_ticket_is_refused(self, conn, add):
        t = add()
        assert queue.complete(conn, t["id"], owner="w1", token="anything",
                              result="x") is None

    def test_re_asking_for_finished_work_returns_the_frame_it_made(self, conn, add):
        """"""
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        queue.complete(conn, t["id"], owner="w1", token=held["lease_token"],
                       result="sha256:the-frame")
        again = add(prompt=t["prompt"], seed=t["seed"])
        assert again["state"] == "done"
        assert again["result"] == "sha256:the-frame"

class TestFailAndRelease:
    def test_fail_keeps_the_attempt_and_requeues(self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        out = queue.fail(conn, t["id"], owner="w1",
                         token=held["lease_token"], error="bad checkpoint")
        assert out["state"] == "queued"
        assert out["attempts"] == 1, "a real failure spends an attempt"
        assert out["last_error"] == "bad checkpoint"

    def test_release_refunds_the_attempt(self, conn, add):
        """"""
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        out = queue.release(conn, t["id"], owner="w1",
                            token=held["lease_token"], reason="pod vanished")
        assert out["state"] == "queued"
        assert out["attempts"] == 0, \
            "hardware faults must not retire healthy work"

    def test_a_ticket_released_forever_is_never_retired(self, conn, add):
        """"""
        t = add(max_attempts=3)
        for _ in range(20):
            held = queue.lease(conn, owner="w1")[0]
            queue.release(conn, t["id"], owner="w1", token=held["lease_token"])
        after = queue.get(conn, t["id"])
        assert after["state"] == "queued"
        assert after["attempts"] == 0

    def test_attempts_exhausted_retires_the_ticket(self, conn, add):
        t = add(max_attempts=3)
        out = None
        for _ in range(3):
            held = queue.lease(conn, owner="w1")[0]
            out = queue.fail(conn, t["id"], owner="w1",
                             token=held["lease_token"], error="boom")
        assert out["state"] == "dead"
        assert out["attempts"] == 3
        assert queue.lease(conn, owner="w1") == [], \
            "a dead ticket is not handed out"

    def test_a_stale_token_cannot_fail_or_release(self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        queue.release(conn, t["id"], owner="w1", token=held["lease_token"])
        queue.lease(conn, owner="w2")
        assert queue.fail(conn, t["id"], owner="w1",
                          token=held["lease_token"], error="x") is None
        assert queue.release(conn, t["id"], owner="w1",
                             token=held["lease_token"]) is None

    def test_a_long_error_is_stored_but_bounded(self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        out = queue.fail(conn, t["id"], owner="w1",
                         token=held["lease_token"], error="x" * 9000)
        assert 0 < len(out["last_error"]) <= 2000

class TestReap:
    def test_an_expired_lease_comes_back_on_its_own(self, conn, add, t0):
        """"""
        t = add()
        queue.lease(conn, owner="w1", lease_seconds=60, now=t0)
        assert queue.reap(conn, now=t0 + timedelta(seconds=30))["requeued"] == 0
        assert queue.get(conn, t["id"])["state"] == "leased"

        assert queue.reap(conn, now=t0 + timedelta(seconds=61))["requeued"] == 1
        back = queue.get(conn, t["id"])
        assert back["state"] == "queued"
        assert back["lease_owner"] is None
        assert back["lease_token"] is None

    def test_an_expired_lease_keeps_its_charge(self, conn, add, t0):
        """"""
        t = add()
        queue.lease(conn, owner="w1", lease_seconds=60, now=t0)
        queue.reap(conn, now=t0 + timedelta(seconds=61))
        assert queue.get(conn, t["id"])["attempts"] == 1

    def test_a_silently_wedging_worker_eventually_exhausts_the_ticket(
            self, conn, add, t0):
        t = add(max_attempts=3)
        moment = t0
        for _ in range(3):
            queue.lease(conn, owner="w1", lease_seconds=60, now=moment)
            moment += timedelta(seconds=61)
            queue.reap(conn, now=moment)
        assert queue.get(conn, t["id"])["state"] == "dead"

    def test_renewing_keeps_a_slow_render_from_being_stolen(self, conn, add, t0):
        """"""
        t = add()
        held = queue.lease(conn, owner="w1", lease_seconds=60, now=t0)[0]
        for step in range(1, 10):
            moment = t0 + timedelta(seconds=50 * step)
            assert queue.renew(conn, t["id"], owner="w1",
                               token=held["lease_token"],
                               lease_seconds=60, now=moment) is True
            assert queue.reap(conn, now=moment)["requeued"] == 0
        assert queue.get(conn, t["id"])["state"] == "leased"

    def test_a_stale_token_cannot_renew(self, conn, add, t0):
        t = add()
        held = queue.lease(conn, owner="w1", lease_seconds=60, now=t0)[0]
        queue.reap(conn, now=t0 + timedelta(seconds=61))
        assert queue.renew(conn, t["id"], owner="w1",
                           token=held["lease_token"]) is False

    def test_reaping_an_idle_queue_does_nothing(self, conn, add, t0):
        add()
        assert queue.reap(conn, now=t0) == {
            "requeued": 0, "dead": 0, "cancelled": 0}

    def test_the_reaper_never_touches_a_live_lease(self, conn, add, t0):
        add()
        add()
        queue.lease(conn, owner="w1", n=1, lease_seconds=30, now=t0)
        queue.lease(conn, owner="w2", n=1, lease_seconds=600, now=t0)
        assert queue.reap(conn, now=t0 + timedelta(seconds=31))["requeued"] == 1
        assert queue.counts(conn)["leased"] == 1

class TestCancel:
    def test_cancelling_queued_work_removes_it_immediately(self, conn, add):
        t = add()
        assert queue.cancel(conn, [t["id"]])["cancelled"] == 1
        assert queue.get(conn, t["id"])["state"] == "cancelled"
        assert queue.lease(conn, owner="w1") == []

    def test_cancelling_a_render_in_flight_does_not_interrupt_it(self, conn, add):
        """"""
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        assert queue.cancel(conn, [t["id"]]) == {
            "cancelled": 0, "pending": 1, "ignored": 0}
        assert queue.get(conn, t["id"])["state"] == "leased"

        done = queue.complete(conn, t["id"], owner="w1",
                              token=held["lease_token"], result="sha256:late")
        assert done["state"] == "cancelled", \
            "the operator's decision outranks a late result"
        assert done["result"] == "sha256:late"

    def test_a_cancelled_in_flight_ticket_that_fails_is_also_cancelled(
            self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        queue.cancel(conn, [t["id"]])
        out = queue.fail(conn, t["id"], owner="w1",
                         token=held["lease_token"], error="boom")
        assert out["state"] == "cancelled", "a cancelled ticket must not retry"

    def test_a_cancelled_in_flight_ticket_that_is_released_is_also_cancelled(
            self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        queue.cancel(conn, [t["id"]])
        out = queue.release(conn, t["id"], owner="w1",
                            token=held["lease_token"])
        assert out["state"] == "cancelled"

    def test_a_cancelled_in_flight_ticket_whose_worker_dies_is_cancelled(
            self, conn, add, t0):
        t = add()
        queue.lease(conn, owner="w1", lease_seconds=60, now=t0)
        queue.cancel(conn, [t["id"]])
        assert queue.reap(conn, now=t0 + timedelta(seconds=61)) == {
            "requeued": 0, "dead": 0, "cancelled": 1}
        assert queue.get(conn, t["id"])["state"] == "cancelled"

    def test_cancelling_finished_work_is_a_no_op_not_an_error(self, conn, add):
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        queue.complete(conn, t["id"], owner="w1", token=held["lease_token"],
                       result="sha256:done")
        assert queue.cancel(conn, [t["id"]]) == {
            "cancelled": 0, "pending": 0, "ignored": 1}
        assert queue.get(conn, t["id"])["state"] == "done"

    def test_cancelling_nothing_is_harmless(self, conn):
        assert queue.cancel(conn, []) == {
            "cancelled": 0, "pending": 0, "ignored": 0}

class TestCancelIsNotPermanent:
    """"""

    def test_asking_again_for_cancelled_work_reopens_it(self, conn, add):
        t = add()
        queue.cancel(conn, [t["id"]])
        again = add(prompt=t["prompt"], seed=t["seed"])
        assert again["id"] == t["id"]
        assert again["state"] == "queued"
        assert again["attempts"] == 0
        assert again["cancel_requested"] == 0
        assert again["result"] is None

    def test_the_reopened_ticket_is_actually_leasable(self, conn, add):
        t = add()
        queue.cancel(conn, [t["id"]])
        add(prompt=t["prompt"], seed=t["seed"])
        assert [x["id"] for x in queue.lease(conn, owner="w1")] == [t["id"]]

    def test_a_done_ticket_is_still_never_silently_re_run(self, conn, add):
        """"""
        t = add()
        held = queue.lease(conn, owner="w1")[0]
        queue.complete(conn, t["id"], owner="w1", token=held["lease_token"],
                       result="sha256:done")
        _, is_new = queue.enqueue(
            conn, prompt=t["prompt"], recipe=t["recipe"],
            recipe_digest=t["recipe_digest"], guidance=7.5, seed=t["seed"],
            width=t["width"], height=t["height"])
        assert is_new is False

class TestReprioritise:
    def test_raising_priority_changes_what_runs_next(self, conn, add):
        first = add(priority=queue.PRIORITY_NORMAL)
        later = add(priority=queue.PRIORITY_BATCH)
        assert queue.reprioritise(conn, [later["id"]],
                                  queue.PRIORITY_URGENT) == 1
        assert queue.lease(conn, owner="w1")[0]["id"] == later["id"]
        assert queue.lease(conn, owner="w1")[0]["id"] == first["id"]

    def test_work_already_on_a_gpu_is_not_reordered(self, conn, add):
        t = add()
        queue.lease(conn, owner="w1")
        assert queue.reprioritise(conn, [t["id"]], queue.PRIORITY_URGENT) == 0

    def test_reprioritising_nothing_is_harmless(self, conn):
        assert queue.reprioritise(conn, [], queue.PRIORITY_URGENT) == 0

class TestRevive:
    def test_reviving_a_dead_ticket_restores_its_attempts(self, conn, add):
        t = add(max_attempts=1)
        held = queue.lease(conn, owner="w1")[0]
        queue.fail(conn, t["id"], owner="w1", token=held["lease_token"],
                   error="x")
        assert queue.get(conn, t["id"])["state"] == "dead"

        assert queue.revive(conn, [t["id"]]) == 1
        back = queue.get(conn, t["id"])
        assert back["state"] == "queued"
        assert back["attempts"] == 0
        assert back["finished_at"] is None

    def test_revive_only_touches_dead_tickets(self, conn, add):
        alive = add()
        assert queue.revive(conn, [alive["id"]]) == 0
        assert queue.get(conn, alive["id"])["state"] == "queued"

class TestRecipeCapability:
    def test_a_worker_is_only_handed_recipes_it_can_serve(self, conn, add):
        add(recipe="has-it")
        add(recipe="missing-adapters")
        held = queue.lease(conn, owner="w1", n=5, serves=["has-it"])
        assert [t["recipe"] for t in held] == ["has-it"]

    def test_an_unservable_ticket_stays_queued_rather_than_dying(self, conn, add):
        """"""
        t = add(recipe="missing-adapters")
        for _ in range(10):
            assert queue.lease(conn, owner="w1", serves=["something-else"]) == []
        after = queue.get(conn, t["id"])
        assert after["state"] == "queued"
        assert after["attempts"] == 0, \
            "a capability gap must not spend the cap"

    def test_another_worker_with_the_files_still_gets_it(self, conn, add):
        t = add(recipe="needs-a-rare-lora")
        assert queue.lease(conn, owner="poor", serves=["common"]) == []
        held = queue.lease(conn, owner="rich",
                           serves=["common", "needs-a-rare-lora"])
        assert [x["id"] for x in held] == [t["id"]]

    def test_a_worker_that_serves_nothing_takes_nothing(self, conn, add):
        add()
        assert queue.lease(conn, owner="w1", serves=[]) == []

    def test_no_filter_means_unfiltered(self, conn, add):
        """"""
        add(recipe="a")
        add(recipe="b")
        assert len(queue.lease(conn, owner="w1", n=5)) == 2

    def test_capability_does_not_disturb_priority_order(self, conn, add):
        add(recipe="yes", priority=queue.PRIORITY_BACKFILL)
        urgent = add(recipe="yes", priority=queue.PRIORITY_URGENT)
        add(recipe="no", priority=queue.PRIORITY_URGENT)
        held = queue.lease(conn, owner="w1", serves=["yes"])
        assert held[0]["id"] == urgent["id"]

class TestEnginePools:
    """"""

    def test_a_ticket_for_a_saturated_pool_is_not_handed_out(self, conn, add):
        add(engine_pool="comfy")
        assert queue.lease(conn, owner="w1", free_pools=["replicate"]) == []

    def test_it_is_handed_out_once_a_slot_frees(self, conn, add):
        t = add(engine_pool="comfy")
        assert queue.lease(conn, owner="w1", free_pools=["replicate"]) == []
        held = queue.lease(conn, owner="w1", free_pools=["comfy"])
        assert [x["id"] for x in held] == [t["id"]]

    def test_an_unset_pool_is_always_eligible(self, conn, add):
        """"""
        t = add(engine_pool="")
        held = queue.lease(conn, owner="w1", free_pools=["comfy"])
        assert [x["id"] for x in held] == [t["id"]]

    def test_every_pool_saturated_means_nothing_moves(self, conn, add):
        add(engine_pool="comfy")
        assert queue.lease(conn, owner="w1", free_pools=[]) == []

    def test_a_ticket_must_pass_both_filters(self, conn, add):
        add(recipe="good", engine_pool="comfy")
        add(recipe="good", engine_pool="replicate")
        add(recipe="bad", engine_pool="comfy")
        held = queue.lease(conn, owner="w1", n=5, serves=["good"],
                           free_pools=["comfy"])
        assert len(held) == 1
        assert held[0]["recipe"] == "good"
        assert held[0]["engine_pool"] == "comfy"

    def test_what_is_filtered_out_is_still_there_afterwards(self, conn, add):
        add(recipe="good", engine_pool="comfy")
        add(recipe="bad", engine_pool="comfy")
        add(recipe="good", engine_pool="replicate")
        queue.lease(conn, owner="w1", n=5, serves=["good"],
                    free_pools=["comfy"])
        counts = queue.counts(conn)
        assert counts["leased"] == 1
        assert counts["queued"] == 2, "filtered work waits; it does not vanish"

class TestStuck:
    """"""

    def test_an_empty_lake_says_so(self, conn):
        report = queue.stuck(conn)
        assert report.queued == 0
        assert report.leasable == 0
        assert "lake is empty" in report.note

    def test_a_healthy_queue_reports_that_nothing_is_stuck(self, conn, add):
        add()
        add()
        report = queue.stuck(conn)
        assert report.leasable == 2
        assert "nothing is stuck" in report.note

    def test_work_this_worker_cannot_render_is_named_and_counted(self, conn, add):
        add(recipe="needs-a-rare-lora")
        add(recipe="needs-a-rare-lora")
        add(recipe="also-missing")
        report = queue.stuck(conn, serves=["portrait-warm"])
        assert report.queued == 3
        assert report.leasable == 0
        assert report.blocked_by_recipe == {
            "needs-a-rare-lora": 2, "also-missing": 1}
        assert "needs-a-rare-lora (2)" in report.note
        assert "not equipped" in report.note

    def test_a_worker_that_declares_nothing_is_told_so(self, conn, add):
        add()
        report = queue.stuck(conn, serves=[])
        assert report.leasable == 0
        assert "declares no recipes" in report.note

    def test_every_pool_saturated_reads_as_capacity_not_as_a_gap(
            self, conn, add):
        add()
        report = queue.stuck(conn, free_pools=[])
        assert report.leasable == 0
        assert "Every engine pool" in report.note

    def test_a_busy_pool_is_named_when_the_models_are_all_present(
            self, conn, add):
        add(engine_pool="comfy")
        add(engine_pool="comfy")
        report = queue.stuck(conn, free_pools=["replicate"])
        assert report.blocked_by_pool == {"comfy": 2}
        assert "No model is missing" in report.note

    def test_a_ticket_failing_both_filters_is_counted_once(self, conn, add):
        """"""
        add(recipe="missing", engine_pool="busy")
        report = queue.stuck(conn, serves=["present"], free_pools=["free"])
        assert report.blocked_by_recipe == {"missing": 1}
        assert report.blocked_by_pool == {}

    @pytest.mark.parametrize("serves,free_pools", [
        (None, None),
        (["portrait-warm"], None),
        (None, ["comfy"]),
        (["portrait-warm"], ["comfy"]),
        ([], None),
        (None, []),
        (["nothing-here"], ["nowhere"]),
    ])
    def test_the_three_counts_always_partition_the_queue(
            self, conn, add, serves, free_pools):
        add(recipe="portrait-warm", engine_pool="comfy")
        add(recipe="portrait-warm", engine_pool="")
        add(recipe="other", engine_pool="replicate")
        report = queue.stuck(conn, serves=serves, free_pools=free_pools)
        total = (report.leasable
                 + sum(report.blocked_by_recipe.values())
                 + sum(report.blocked_by_pool.values()))
        assert total == report.queued == 3

    @pytest.mark.parametrize("serves,free_pools", [
        (None, None),
        (["portrait-warm"], None),
        (None, ["comfy"]),
        (["portrait-warm"], ["comfy"]),
        ([], None),
        (None, []),
        (["nothing-here"], ["nowhere"]),
    ])
    def test_the_diagnosis_can_never_disagree_with_the_claim(
            self, conn, add, serves, free_pools):
        """"""
        add(recipe="portrait-warm", engine_pool="comfy")
        add(recipe="portrait-warm", engine_pool="")
        add(recipe="other", engine_pool="replicate")
        report = queue.stuck(conn, serves=serves, free_pools=free_pools)
        held = queue.lease(conn, owner="w1", n=99, serves=serves,
                           free_pools=free_pools)
        assert len(held) == report.leasable

class TestReading:
    def test_counts_always_names_every_state(self, conn):
        assert set(queue.counts(conn)) == set(queue.STATES)
        assert all(v == 0 for v in queue.counts(conn).values())

    def test_depth_by_priority_reports_the_oldest_wait(self, conn, add, t0):
        add(priority=queue.PRIORITY_URGENT)
        add(priority=queue.PRIORITY_BACKFILL)
        add(priority=queue.PRIORITY_BACKFILL)
        tiers = {d["tier"]: d for d in
                 queue.depth_by_priority(conn, now=t0 + timedelta(days=3650))}
        assert tiers["urgent"]["queued"] == 1
        assert tiers["backfill"]["queued"] == 2
        assert tiers["backfill"]["oldest_wait_s"] > 0

    def test_in_flight_shows_only_leased_work(self, conn, add):
        add()
        add()
        queue.lease(conn, owner="pod-a/0", n=1)
        flying = queue.in_flight(conn)
        assert len(flying) == 1
        assert flying[0]["lease_owner"] == "pod-a/0"

    def test_throughput_counts_only_finished_frames(self, conn, add, t0):
        for _ in range(3):
            t = add()
            held = queue.lease(conn, owner="w1")[0]
            queue.complete(conn, t["id"], owner="w1",
                           token=held["lease_token"], result="sha256:x",
                           now=t0 + timedelta(minutes=1))
        add()  
        assert queue.completed_since(conn, t0) == 3
        assert queue.completed_since(conn, t0 + timedelta(minutes=5)) == 0

    def test_an_instant_is_spelled_with_z(self, conn, add):
        """"""
        t = add()
        assert t["created_at"].endswith("Z")
        assert "+00:00" not in t["created_at"]

class TestOneConnectionPerThread:
    """"""

    def test_a_connection_refuses_to_cross_a_thread(self, db):
        conn = queue.connect(db)
        caught: list[BaseException] = []

        def elsewhere():
            try:
                queue.counts(conn)
            except BaseException as exc:  # noqa: BLE001 - asserted below
                caught.append(exc)

        thread = threading.Thread(target=elsewhere)
        thread.start()
        thread.join(timeout=10)
        conn.close()
        assert caught and isinstance(caught[0], sqlite3.ProgrammingError), \
            "a shared connection must be refused, not merely discouraged"

    def test_the_factory_gives_each_thread_its_own(self, db):
        pool = queue.Connections(db)
        handed: list[sqlite3.Connection] = []
        lock = threading.Lock()
        errors: list[BaseException] = []
        guard = _drain(errors)

        @guard
        def body():
            mine = pool.mine()
            queue.counts(mine)
            with lock:
                handed.append(mine)

        threads = [threading.Thread(target=body) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)
        if errors:
            raise errors[0]
        assert len({id(c) for c in handed}) == 4

    def test_the_factory_reuses_one_connection_within_a_thread(self, db):
        pool = queue.Connections(db)
        assert pool.mine() is pool.mine()
        pool.close_mine()
        assert pool.mine() is not None

def force_cancel_during_read(monkeypatch, db, ticket_id: str) -> dict:
    """"""
    outcome: dict = {"hooked": False, "landed_inside": False, "thread": None}
    fired = threading.Event()
    real_held = queue._held_ticket

    def attempt_cancel():
        conn = queue.connect(db)
        try:
            queue.cancel(conn, [ticket_id])
        except Exception:  # noqa: BLE001 - a blocked cancel is a pass
            pass
        finally:
            conn.close()

    def racing_held(conn, tid, owner, token):
        got = real_held(conn, tid, owner, token)
        if not fired.is_set():
            fired.set()
            outcome["hooked"] = True
            thread = threading.Thread(target=attempt_cancel)
            thread.start()

            thread.join(timeout=1.0)
            outcome["landed_inside"] = not thread.is_alive()
            outcome["thread"] = thread
        return got

    monkeypatch.setattr(queue, "_held_ticket", racing_held)
    return outcome

class _NoRows:
    rowcount = 0

    def fetchone(self):
        return None

    def fetchall(self):
        return []

class Unguarded:
    """"""
    _TRANSACTION = {"BEGIN", "BEGIN IMMEDIATE", "COMMIT", "ROLLBACK"}

    def __init__(self, real: sqlite3.Connection) -> None:
        self._real = real

    def execute(self, sql, args=()):
        if sql.strip().upper() in self._TRANSACTION:
            return _NoRows()
        return self._real.execute(sql, args)

    def __getattr__(self, name):
        return getattr(self._real, name)

class TestCancelIsNeverLost:
    """"""

    @pytest.mark.parametrize("verb", ["complete", "fail", "release"])
    def test_a_cancel_forced_into_the_write_window_is_never_overwritten(
            self, db, monkeypatch, verb):
        conn = queue.connect(db)
        try:
            t, _ = queue.enqueue(conn, prompt="one frame", recipe="r",
                                 recipe_digest="d", guidance=7.5, seed=1,
                                 width=512, height=512)
            held = queue.lease(conn, owner="w1")[0]
            outcome = force_cancel_during_read(monkeypatch, db, t["id"])

            if verb == "complete":
                queue.complete(conn, t["id"], owner="w1",
                               token=held["lease_token"], result="sha256:x")
            elif verb == "fail":
                queue.fail(conn, t["id"], owner="w1",
                           token=held["lease_token"], error="boom")
            else:
                queue.release(conn, t["id"], owner="w1",
                              token=held["lease_token"])

            monkeypatch.undo()
            thread = outcome["thread"]
            if thread is not None:
                thread.join(timeout=10)

            assert outcome["hooked"], (
                f"the race hook never fired for {verb}() -- it no longer goes "
                f"through queue._held_ticket, so this test was not testing "
                f"anything. Re-point the hook; do not delete the assertion."
            )
            assert outcome["landed_inside"] is False, (
                f"{verb}() did not hold the write lock across its read -- a "
                f"cancel committed inside the compare-then-act window"
            )
            row = queue.get(conn, t["id"])
            assert not (row["cancel_requested"] and row["state"] != "cancelled"), (
                f"{verb}() overwrote a cancel: state={row['state']}, "
                f"cancel_requested={row['cancel_requested']}"
            )
        finally:
            conn.close()

    def test_this_harness_still_detects_the_bug_it_names(self, db, monkeypatch):
        """"""
        conn = queue.connect(db)
        try:
            t, _ = queue.enqueue(conn, prompt="one frame", recipe="r",
                                 recipe_digest="d", guidance=7.5, seed=1,
                                 width=512, height=512)
            held = queue.lease(conn, owner="w1")[0]
            outcome = force_cancel_during_read(monkeypatch, db, t["id"])

            queue.complete(Unguarded(conn), t["id"], owner="w1",
                           token=held["lease_token"], result="sha256:x")

            monkeypatch.undo()
            assert outcome["hooked"], (
                "the race hook never fired -- it no longer goes through "
                "queue._held_ticket, so nothing here is being tested"
            )
            outcome["thread"].join(timeout=10)
            assert outcome["landed_inside"], (
                "the cancel did not commit within a second even with no write "
                "lock held. That is this machine being slow, not evidence "
                "about the guard -- re-run, and raise the join timeout in "
                "force_cancel_during_read if it persists."
            )
            row = queue.get(conn, t["id"])
            assert row["cancel_requested"] and row["state"] != "cancelled", (
                "the unguarded verb did NOT lose the cancel, so the harness "
                "can no longer tell a guarded implementation from an "
                "unguarded one"
            )
        finally:
            conn.close()

    def test_no_ticket_finishes_done_while_flagged_for_cancellation(self, db):
        writers, cancels, total = 4, 2, 60
        producer = queue.connect(db)
        ids = [
            queue.enqueue(producer, prompt=f"frame {i}", recipe="r",
                          recipe_digest="d", guidance=7.5, seed=i,
                          width=512, height=512)[0]["id"]
            for i in range(total)
        ]
        producer.close()

        errors: list[BaseException] = []
        guard = _drain(errors)
        start = threading.Barrier(writers + cancels)

        @guard
        def worker():
            conn = queue.connect(db)
            start.wait()
            try:
                while True:
                    held = queue.lease(conn, owner=f"w{threading.get_ident()}")
                    if not held:
                        return
                    t = held[0]
                    queue.complete(conn, t["id"], owner=t["lease_owner"],
                                   token=t["lease_token"],
                                   result=f"sha256:{t['id']}")
            finally:
                conn.close()

        @guard
        def canceller():
            conn = queue.connect(db)
            rng = random.Random(threading.get_ident())
            start.wait()
            try:
                for _ in range(total):
                    queue.cancel(conn, [rng.choice(ids)])
            finally:
                conn.close()

        threads = ([threading.Thread(target=worker) for _ in range(writers)]
                   + [threading.Thread(target=canceller) for _ in range(cancels)])
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert not any(t.is_alive() for t in threads), "a thread deadlocked"
        if errors:
            raise errors[0]

        check = queue.connect(db)
        try:
            lost = check.execute(
                "SELECT id, state FROM tickets"
                " WHERE cancel_requested = 1 AND state != 'cancelled'"
            ).fetchall()
            assert [dict(r) for r in lost] == [], (
                "a cancel was read and then written over -- these tickets "
                "carry the flag but did not end cancelled"
            )
            counts = queue.counts(check)
            assert counts["leased"] == 0, "every ticket should have settled"
            assert counts["done"] + counts["cancelled"] == total
        finally:
            check.close()

    def test_a_cancelled_ticket_is_never_handed_back_to_a_gpu(self, db):
        """"""
        conn = queue.connect(db)
        other = queue.connect(db)
        try:
            t, _ = queue.enqueue(conn, prompt="one frame", recipe="r",
                                 recipe_digest="d", guidance=7.5, seed=1,
                                 width=512, height=512, max_attempts=5)
            held = queue.lease(conn, owner="w1")[0]
            queue.cancel(other, [t["id"]])
            queue.fail(conn, t["id"], owner="w1",
                       token=held["lease_token"], error="boom")

            assert queue.get(conn, t["id"])["state"] == "cancelled"
            assert queue.lease(conn, owner="w2") == [], \
                "a cancelled ticket was offered to a worker"
        finally:
            conn.close()
            other.close()

    def test_a_cancelled_ticket_cannot_become_an_immortal_render(self, db):
        """"""
        conn = queue.connect(db)
        other = queue.connect(db)
        try:
            t, _ = queue.enqueue(conn, prompt="one frame", recipe="r",
                                 recipe_digest="d", guidance=7.5, seed=1,
                                 width=512, height=512, max_attempts=1)
            held = queue.lease(conn, owner="w1")[0]
            queue.cancel(other, [t["id"]])
            queue.fail(conn, t["id"], owner="w1",
                       token=held["lease_token"], error="boom")

            assert queue.get(conn, t["id"])["state"] == "cancelled"
            assert queue.revive(conn, [t["id"]]) == 0, \
                "revive() must not resurrect a cancelled ticket"
        finally:
            conn.close()
            other.close()

class TestOneTicketOneWorker:
    def test_many_workers_never_split_a_ticket(self, db):
        """"""
        total, workers = 200, 8
        producer = queue.connect(db)
        for i in range(total):
            queue.enqueue(producer, prompt=f"frame {i}", recipe="r",
                          recipe_digest="d", guidance=7.5, seed=i,
                          width=512, height=512)
        producer.close()

        seen: list[str] = []
        lock = threading.Lock()
        errors: list[BaseException] = []
        guard = _drain(errors)
        start = threading.Barrier(workers)

        @guard
        def worker():
            conn = queue.connect(db)
            mine: list[str] = []
            start.wait()
            try:
                while True:
                    held = queue.lease(conn, owner=f"w{threading.get_ident()}",
                                       n=3)
                    if not held:
                        return
                    for t in held:
                        mine.append(t["id"])
                        queue.complete(conn, t["id"], owner=t["lease_owner"],
                                       token=t["lease_token"],
                                       result=f"sha256:{t['id']}")
            finally:
                with lock:
                    seen.extend(mine)
                conn.close()

        threads = [threading.Thread(target=worker) for _ in range(workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        assert not any(t.is_alive() for t in threads), "a thread deadlocked"
        if errors:
            raise errors[0]

        assert len(seen) == total, f"expected {total} claims, saw {len(seen)}"
        assert len(set(seen)) == total, "a ticket was handed to two workers"

        check = queue.connect(db)
        try:
            assert queue.counts(check)["done"] == total
        finally:
            check.close()

    def test_a_reaper_running_beside_workers_never_steals_live_work(self, db):
        """"""
        total, workers = 80, 4
        producer = queue.connect(db)
        for i in range(total):
            queue.enqueue(producer, prompt=f"frame {i}", recipe="r",
                          recipe_digest="d", guidance=7.5, seed=i,
                          width=512, height=512)
        producer.close()

        errors: list[BaseException] = []
        guard = _drain(errors)
        done = threading.Event()
        start = threading.Barrier(workers + 1)

        @guard
        def worker():
            conn = queue.connect(db)
            start.wait()
            try:
                while True:
                    held = queue.lease(conn, owner=f"w{threading.get_ident()}",
                                       lease_seconds=3600)
                    if not held:
                        return
                    t = held[0]
                    out = queue.complete(conn, t["id"], owner=t["lease_owner"],
                                         token=t["lease_token"],
                                         result=f"sha256:{t['id']}")
                    assert out is not None, (
                        "a healthy worker lost its claim -- the reaper stole "
                        "live work"
                    )
            finally:
                conn.close()

        @guard
        def reaper():
            conn = queue.connect(db)
            start.wait()
            try:
                while not done.is_set():
                    assert queue.reap(conn)["requeued"] == 0, \
                        "a live lease was reaped"
            finally:
                conn.close()

        threads = [threading.Thread(target=worker) for _ in range(workers)]
        reaper_thread = threading.Thread(target=reaper)
        reaper_thread.start()
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        done.set()
        reaper_thread.join(timeout=10)
        if errors:
            raise errors[0]

        check = queue.connect(db)
        try:
            assert queue.counts(check)["done"] == total
        finally:
            check.close()

class TestEnqueueUnderContention:
    def test_the_same_work_from_many_threads_is_still_one_ticket(self, db):
        """"""
        threads_n, per_thread = 8, 25
        errors: list[BaseException] = []
        guard = _drain(errors)
        start = threading.Barrier(threads_n)
        new_counts: list[int] = []
        lock = threading.Lock()

        @guard
        def producer():
            conn = queue.connect(db)
            made = 0
            start.wait()
            try:
                for i in range(per_thread):
                    _, is_new = queue.enqueue(
                        conn, prompt=f"contended {i % 5}", recipe="r",
                        recipe_digest="d", guidance=7.5, seed=i % 5,
                        width=512, height=512)
                    made += 1 if is_new else 0
            finally:
                with lock:
                    new_counts.append(made)
                conn.close()

        threads = [threading.Thread(target=producer) for _ in range(threads_n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=60)
        if errors:
            raise errors[0]

        check = queue.connect(db)
        try:
            assert queue.counts(check)["queued"] == 5, \
                "five distinct pieces of work"
            assert sum(new_counts) == 5, \
                "exactly one thread may be told a given ticket is new"
        finally:
            check.close()

class TestAWedgedRendererIsRecoveredByLeaseExpiryAlone:
    """"""

    @staticmethod
    def _render(client, ticket) -> bytes:
        prompt_id = comfy.prompt_id_for(ticket["request_digest"])
        client.submit({"9": {"class_type": "SaveImage"}}, prompt_id=prompt_id)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            progress = client.poll(prompt_id)
            if progress.state == comfy.DONE:
                return client.download(progress.images[0])
            assert progress.state == comfy.PENDING, progress.error
            time.sleep(0.005)
        raise AssertionError("the healthy engine never finished the render")

    def test_the_ticket_comes_back_and_another_machine_finishes_it(
            self, conn, add, t0):
        
        wedged = sim.Simulator(render_seconds=0.01, wedge_after=1)
        healthy = sim.Simulator(render_seconds=0.01)
        submitted = threading.Event()
        ticket = add()

        held = queue.lease(conn, owner="laptop/0", lease_seconds=60, now=t0)[0]

        def wedging_worker():
            prompt_id = comfy.prompt_id_for(held["request_digest"])
            with comfy.Client(base_url=wedged.url, timeout=30.0) as client:
                client.submit({"9": {}}, prompt_id=prompt_id)
                submitted.set()
                try:
                    client.poll(prompt_id)   
                except Exception:            # noqa: BLE001 - teardown wakes it
                    pass

        worker = threading.Thread(target=wedging_worker, daemon=True)
        worker.start()
        try:
            assert submitted.wait(timeout=10), "the worker never got started"

            assert queue.reap(conn, now=t0 + timedelta(seconds=61)) == {
                "requeued": 1, "dead": 0, "cancelled": 0}
            assert worker.is_alive(), (
                "the wedged worker finished on its own, so this test is no "
                "longer about a machine that stopped answering"
            )

            back = queue.get(conn, ticket["id"])
            assert back["state"] == "queued"
            assert back["attempts"] == 1, (
                "an unrenewed lease cannot be told apart from a worker alive "
                "and stuck on this one ticket forever, so the charge stands"
            )

            second = queue.lease(conn, owner="desktop/0", now=t0)[0]
            with comfy.Client(base_url=healthy.url, timeout=5.0) as client:
                pixels = self._render(client, second)
            done = queue.complete(conn, ticket["id"], owner="desktop/0",
                                  token=second["lease_token"],
                                  result=hashlib.sha256(pixels).hexdigest())
            assert done["state"] == "done"
            assert done["result"]

            assert queue.complete(conn, ticket["id"], owner="laptop/0",
                                  token=held["lease_token"],
                                  result="sha256:from-the-wedged-one") is None
            assert queue.get(conn, ticket["id"])["result"] == done["result"]
        finally:
            wedged.close()
            healthy.close()
            worker.join(timeout=10)

def test_a_ticket_survives_everything_and_still_renders(conn, add, t0):
    """"""
    t = add(max_attempts=5)

    ghost = queue.lease(conn, owner="pod-a/0", lease_seconds=60, now=t0)[0]
    queue.reap(conn, now=t0 + timedelta(seconds=61))
    assert queue.get(conn, t["id"])["state"] == "queued"

    second = queue.lease(conn, owner="pod-b/0", now=t0)[0]
    queue.fail(conn, t["id"], owner="pod-b/0",
               token=second["lease_token"], error="OOM")
    assert queue.get(conn, t["id"])["state"] == "queued"

    third = queue.lease(conn, owner="pod-c/0", now=t0)[0]
    assert queue.complete(conn, t["id"], owner="pod-a/0",
                          token=ghost["lease_token"],
                          result="sha256:the-ghosts-frame") is None

    done = queue.complete(conn, t["id"], owner="pod-c/0",
                          token=third["lease_token"],
                          result="sha256:the-real-frame")
    assert done["state"] == "done"
    assert done["attempts"] == 3
    assert done["result"] == "sha256:the-real-frame"
    assert queue.counts(conn) == {
        "queued": 0, "leased": 0, "done": 1, "dead": 0, "cancelled": 0}
