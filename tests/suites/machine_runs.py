""""""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone

import pytest

from server import machine_runs

START = 1_800_000_000.0

def stamp(seconds: float) -> str:
    """"""
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds")

@pytest.fixture
def catalog(tmp_path):
    """"""
    from server.studio_schema import install
    path = tmp_path / "catalog.db"
    install(path)
    connection = sqlite3.connect(path)
    yield connection, tmp_path / machine_runs.LEDGER
    connection.close()

def finish(connection: sqlite3.Connection, count: int, at: float, lane: str = "render") -> None:
    """"""
    for index in range(count):
        connection.execute("INSERT INTO jobs (id, lane, kind, state, target_type, target_id, created_at, finished_at) "
                           "VALUES (?, ?, 'image_render', 'done', 'image', 'x', ?, ?)",
                           (f"j{at}-{index}", lane, stamp(at), stamp(at + index)))
        if lane == "render":
            connection.execute("INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, width, height, file_path, created_at) "
                               "VALUES (?, 'image', ?, 1, 'p', 'comfy', 1, 768, 1024, ?, ?)",
                               (f"r{at}-{index}", f"x{at}-{index}", f"renders/{at}-{index}.jpg", stamp(at + index)))
    connection.commit()

def pod(pod_id: str = "p1", **extra) -> dict:
    """"""
    return {"asked": True, "pod_id": pod_id, "started_at": START, "hourly": 1.8, **extra}

def test_this_run_counts_only_images_finished_since_the_machine_started(catalog):
    connection, ledger = catalog
    finish(connection, 3, START - 600)
    finish(connection, 5, START + 60)
    finish(connection, 2, START + 90, lane="writer")
    run = machine_runs.figures(ledger, pod(), connection, START + 600, lambda: {})
    assert run["images"] == 5

def test_per_image_on_a_first_run_is_the_money_spent_so_far_over_its_images(catalog):
    connection, ledger = catalog
    finish(connection, 9, START + 60)
    run = machine_runs.figures(ledger, pod(), connection, START + 600, lambda: {})
    assert run["per_image"] == pytest.approx(1.8 * 600 / 3600 / 9, abs=1e-4)

def test_per_image_averages_every_run_with_the_one_running_now(catalog):
    connection, ledger = catalog
    finish(connection, 50, START + 60)
    machine_runs.figures(ledger, pod(idle_release_at=START + 1800), connection, START + 1000, lambda: {})
    later = START + 10_000
    finish(connection, 4, later + 60)
    run = machine_runs.figures(ledger, {"asked": True, "pod_id": "p2", "started_at": later, "hourly": 1.8},
                               connection, later + 300, lambda: {})
    first = 1.8 * (1800 + machine_runs.GUARD_SECONDS) / 3600
    second = 1.8 * 300 / 3600
    assert run["images"] == 4
    assert run["per_image"] == pytest.approx((first + second) / 54, abs=1e-4)
    saved = json.loads(ledger.read_text(encoding="utf-8"))
    assert saved["p1"]["closed"] is True and saved["p1"]["images"] == 50

def test_a_release_seen_while_watching_ends_the_run_when_it_was_seen(catalog):
    connection, ledger = catalog
    machine_runs.figures(ledger, pod(idle_release_at=START + 1800), connection, START + 600, lambda: {})
    machine_runs.figures(ledger, {"asked": True, "pod_id": "", "released_pod_id": "p1"}, connection, START + 640, lambda: {})
    saved = json.loads(ledger.read_text(encoding="utf-8"))
    assert saved["p1"]["ended_at"] == START + 640
    assert saved["p1"]["spent"] == pytest.approx(1.8 * 640 / 3600, abs=1e-4)

def test_a_release_found_after_a_crash_bills_to_the_lease_and_not_to_the_moment_it_was_noticed(catalog):
    connection, ledger = catalog
    machine_runs.figures(ledger, pod(idle_release_at=START + 900), connection, START + 30, lambda: {})
    machine_runs.figures(ledger, {"asked": True, "pod_id": "", "released_pod_id": "p1"}, connection, START + 86_400, lambda: {})
    saved = json.loads(ledger.read_text(encoding="utf-8"))
    assert "ended_at" not in saved["p1"]
    assert saved["p1"]["spent"] == pytest.approx(1.8 * (900 + machine_runs.GUARD_SECONDS) / 3600, abs=1e-4)

def test_an_unanswered_read_never_closes_the_run_still_billing(catalog):
    connection, ledger = catalog
    machine_runs.figures(ledger, pod(), connection, START + 30, lambda: {})
    machine_runs.figures(ledger, {"asked": False, "pod_id": ""}, connection, START + 60, lambda: {})
    saved = json.loads(ledger.read_text(encoding="utf-8"))
    assert not saved["p1"].get("closed")

def test_no_images_yet_gives_no_per_image_figure(catalog):
    connection, ledger = catalog
    assert machine_runs.figures(ledger, pod(), connection, START + 120, lambda: {})["per_image"] is None

def test_the_latest_frames_say_where_each_went_in_the_pack_words(catalog):
    connection, ledger = catalog
    at = stamp(START)
    connection.execute("INSERT INTO cards (id, category, name, age, created_at, updated_at) VALUES ('c1', 'rpg', 'Veyra', 30, ?, ?)", (at, at))
    connection.execute("INSERT INTO outfits (id, card_id, name, created_at, updated_at) VALUES ('o1', 'c1', 'Plate', ?, ?)", (at, at))
    connection.execute("INSERT INTO scenes (id, category, title, created_at, updated_at) VALUES ('s1', 'rpg', 'The Gate', ?, ?)", (at, at))
    connection.execute("INSERT INTO images (id, scene_id, created_at, updated_at) VALUES ('i1', 's1', ?, ?)", (at, at))
    for index, (kind, subject) in enumerate([("card", "c1"), ("outfit", "o1"), ("image", "i1"), ("card", "c1"), ("card", "c1")]):
        connection.execute("INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, width, height, file_path, created_at) "
                           "VALUES (?, ?, ?, ?, 'p', 'comfy', 1, 768, 1024, ?, ?)",
                           (f"r{index}", kind, subject, index + 2, f"renders/f{index}.jpg", stamp(START + 60 + index)))
    connection.execute("INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, width, height, file_path, created_at) "
                       "VALUES ('old', 'card', 'c1', 1, 'p', 'comfy', 1, 768, 1024, 'renders/old.jpg', ?)", (stamp(START - 60),))
    connection.commit()
    words = {"rpg": {"noun_plural": "Heroes", "wardrobe_label": "Armory", "scene_word": "Scene"}}
    shown = machine_runs.figures(ledger, pod(), connection, START + 600, lambda: words)["frames"]
    assert [frame["file"] for frame in shown] == [f"/api/studio/media/renders/f{n}.jpg" for n in (4, 3, 2, 1, 0)]
    assert shown[2] == {"file": "/api/studio/media/renders/f2.jpg", "place": "Scene", "name": "The Gate", "href": "#/rpg/scenes/s1?view=i1"}
    assert shown[3] == {"file": "/api/studio/media/renders/f1.jpg", "place": "Armory", "name": "Veyra", "href": "#/rpg/cards/c1?look=o1"}
    assert shown[0]["place"] == "Heroes"

def test_frames_are_never_shown_without_a_machine(catalog):
    connection, ledger = catalog
    assert machine_runs.figures(ledger, {"asked": True, "pod_id": ""}, connection, START, lambda: {"rpg": {}})["frames"] == []

def test_with_the_machine_off_the_last_run_is_summed_up(catalog):
    connection, ledger = catalog
    finish(connection, 12, START + 60)
    machine_runs.figures(ledger, pod(), connection, START + 600, lambda: {})
    off = machine_runs.figures(ledger, {"asked": True, "pod_id": "", "released_pod_id": "p1"}, connection, START + 620, lambda: {})
    assert off["last_run"] == {"images": 12, "spent": pytest.approx(1.8 * 620 / 3600, abs=1e-4)}
    assert off["per_image"] == pytest.approx(1.8 * 620 / 3600 / 12, abs=1e-4)

def test_done_counts_the_frames_made_and_matches_the_frames_shown(catalog):
    connection, ledger = catalog
    finish(connection, 4, START + 60)
    connection.execute("INSERT INTO jobs (id, lane, kind, state, target_type, target_id, created_at, finished_at) "
                       "VALUES ('stuck', 'render', 'image_render', 'running', 'image', 'x', ?, NULL)", (stamp(START + 70),))
    connection.commit()
    run = machine_runs.figures(ledger, pod(), connection, START + 600, lambda: {})
    assert run["images"] == 4

def test_this_session_and_lifetime_per_image_are_both_given(catalog):
    connection, ledger = catalog
    finish(connection, 10, START + 60)
    machine_runs.figures(ledger, pod(idle_release_at=START + 1800), connection, START + 1000, lambda: {})
    later = START + 10_000
    finish(connection, 5, later + 60)
    run = machine_runs.figures(ledger, {"asked": True, "pod_id": "p2", "started_at": later, "hourly": 1.8},
                               connection, later + 360, lambda: {})
    assert run["run_per_image"] == pytest.approx(1.8 * 360 / 3600 / 5, abs=1e-4)
    first = 1.8 * (1800 + machine_runs.GUARD_SECONDS) / 3600
    assert run["per_image"] == pytest.approx((first + 1.8 * 360 / 3600) / 15, abs=1e-4)

def test_today_sums_every_run_started_today(catalog):
    connection, ledger = catalog
    machine_runs.figures(ledger, pod(idle_release_at=START + 900), connection, START + 300, lambda: {})
    off = machine_runs.figures(ledger, {"asked": True, "pod_id": "", "released_pod_id": "p1"}, connection, START + 320, lambda: {})
    assert off["today"] == pytest.approx(1.8 * 320 / 3600, abs=1e-4)
    assert off["run_per_image"] is None

def test_with_the_machine_off_the_last_run_frames_stay(catalog):
    connection, ledger = catalog
    finish(connection, 3, START + 60)
    machine_runs.figures(ledger, pod(), connection, START + 600, lambda: {"rpg": {}})
    off = machine_runs.figures(ledger, {"asked": True, "pod_id": "", "released_pod_id": "p1"}, connection, START + 620, lambda: {"rpg": {}})
    assert off["last_run"]["images"] == 3
