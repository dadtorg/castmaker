""""""
import sqlite3
import threading
import time

import pytest
from fastapi.testclient import TestClient

from server import studio_media
from server.app import create_app

@pytest.fixture
def studio():
    app = create_app()
    host = app.state.studio
    assert not host.error
    host.module.install()
    with TestClient(app) as client:
        assert host.pools is not None
        yield host, client

def _insert_card(conn, card_id="card_1", category="rpg", name="Test"):
    conn.execute(
        "INSERT INTO cards(id, category, name, age, archived, rev, created_at, updated_at) "
        "VALUES (?, ?, ?, 30, 0, 1, datetime('now'), datetime('now'))",
        (card_id, category, name),
    )

def _insert_render(conn, render_id, subject_type, subject_id, *, starred=0, file_path=None, revision=1):
    conn.execute(
        "INSERT INTO renders(id, subject_type, subject_id, revision, prompt_snapshot, negative_snapshot, "
        "provider, recipe, seed, width, height, file_path, created_at, starred) "
        "VALUES (?, ?, ?, ?, 'p', '', 'comfy', '{}', 1, 512, 512, ?, datetime('now'), ?)",
        (render_id, subject_type, subject_id, revision, file_path or "renders/missing.jpg", starred),
    )

def test_rendering_status_reports_unreachable_when_unconfigured(studio):
    _, client = studio
    response = client.get("/api/studio/ops/rendering/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["reachable"] is False
    assert body["message"]
    assert "jobs" in body

def test_check_recipes_refuses_without_renderer(studio):
    _, client = studio
    assert client.post("/api/studio/ops/rendering/check-recipes").status_code == 409

def test_data_report_shape(studio):
    host, client = studio
    response = client.get("/api/studio/ops/data/report")
    assert response.status_code == 200, response.text
    body = response.json()
    assert "database" in body and "frames" in body and "prune" in body
    assert body["database"]["path"] == str(host.module.catalog)

def test_prune_orphans_never_touches_starred_frames_and_is_fail_closed(studio):
    host, client = studio
    with sqlite3.connect(host.module.catalog) as conn:
        _insert_card(conn, "card_a")
        _insert_render(conn, "r_orphan", "card", "missing_card")
        _insert_render(conn, "r_starred", "card", "missing_card_2", starred=1)
        conn.commit()

    stale = client.post("/api/studio/ops/data/prune", json={"category": "orphan_renders", "confirm_count": 999})
    assert stale.status_code == 200, stale.text
    assert stale.json()["removed_rows"] == 0
    assert stale.json()["refused"]

    report = client.get("/api/studio/ops/data/report").json()
    correct = report["prune"]["orphan_removable"]
    assert correct == 1  

    result = client.post("/api/studio/ops/data/prune", json={"category": "orphan_renders",
                                                              "confirm_count": correct, "delete_files": False})
    assert result.status_code == 200, result.text
    assert result.json()["removed_rows"] == 1
    assert result.json()["refused"] == ""

    with sqlite3.connect(host.module.catalog) as conn:
        remaining = {row[0] for row in conn.execute("SELECT id FROM renders")}
    assert remaining == {"r_starred"}

def test_prune_jobs_removes_only_finished_rows_older_than_keep_days(studio):
    host, client = studio
    with sqlite3.connect(host.module.catalog) as conn:
        conn.execute("INSERT INTO jobs(id, lane, kind, state, target_type, target_id, created_at) "
                     "VALUES ('done_old', 'writer', 'card_prompt', 'done', 'card', 'x', "
                     "datetime('now', '-60 days'))")
        conn.execute("INSERT INTO jobs(id, lane, kind, state, target_type, target_id, created_at) "
                     "VALUES ('queued_recent', 'writer', 'card_prompt', 'queued', 'card', 'x', datetime('now'))")
        conn.commit()

    stale = client.post("/api/studio/ops/data/prune", json={"category": "jobs", "confirm_count": 0, "keep_days": 30})
    assert stale.json()["removed"] == 0
    assert stale.json()["refused"]

    result = client.post("/api/studio/ops/data/prune", json={"category": "jobs", "confirm_count": 1, "keep_days": 30})
    assert result.status_code == 200, result.text
    assert result.json() == {"removed": 1, "refused": ""}

    with sqlite3.connect(host.module.catalog) as conn:
        remaining = {row[0] for row in conn.execute("SELECT id FROM jobs")}
    assert remaining == {"queued_recent"}

def test_stale_plates_plan_lists_loaded_genres(studio):
    _, client = studio
    response = client.get("/api/studio/ops/data/stale-plates")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["law"]
    assert any(g["category"] == "rpg" for g in body["genres"])

def test_stale_plates_rewrite_is_fail_closed_on_a_stale_count(studio):
    _, client = studio
    response = client.post("/api/studio/ops/data/stale-plates/rewrite",
                            json={"category": "rpg", "confirm_count": 999})
    assert response.status_code == 200, response.text
    assert response.json()["queued"] == 0
    assert response.json()["refused"]

def test_bounded_preview_deduplicates_concurrent_requests_for_the_same_tier(tmp_path, monkeypatch):
    source = tmp_path / "source.jpg"
    source.write_bytes(b"not-a-real-image-but-preview-is-stubbed")
    cache = tmp_path / "previews"
    calls = []
    release = threading.Event()

    def slow_preview(src, cache_dir, tier):
        calls.append((src, tier))
        release.wait(timeout=5)
        return src  

    monkeypatch.setattr(studio_media, "preview", slow_preview)
    results = []
    errors = []

    def worker():
        try:
            results.append(studio_media.bounded_preview(source, cache, "tile"))
        except Exception as exc:  # noqa: BLE001 -- captured for the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for thread in threads:
        thread.start()
    time.sleep(0.1)  
    release.set()
    for thread in threads:
        thread.join(timeout=5)

    assert not errors
    assert len(calls) == 1  
    assert len(results) == 5
    assert all(r == source for r in results)

def test_bounded_preview_refuses_new_work_past_capacity(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_media, "_capacity", lambda: 1)
    release = threading.Event()

    def slow_preview(src, cache_dir, tier):
        release.wait(timeout=5)
        return src

    monkeypatch.setattr(studio_media, "preview", slow_preview)
    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"
    first.write_bytes(b"one")
    second.write_bytes(b"two")
    cache = tmp_path / "previews"

    holder = threading.Thread(target=lambda: studio_media.bounded_preview(first, cache, "tile"))
    holder.start()
    time.sleep(0.1)  
    try:
        with pytest.raises(ValueError, match="busy"):
            studio_media.bounded_preview(second, cache, "tile")
    finally:
        release.set()
        holder.join(timeout=5)

def test_bounded_preview_returns_when_the_preview_is_already_done(tmp_path, monkeypatch):
    """"""
    from concurrent.futures import Future

    class Immediate:
        def submit(self, fn, *args):
            done = Future()
            done.set_result(fn(*args))
            return done

    monkeypatch.setattr(studio_media, "_executor", lambda: Immediate())
    monkeypatch.setattr(studio_media, "preview", lambda src, cache_dir, tier: src)
    source = tmp_path / "cached.jpg"
    source.write_bytes(b"stub")
    results = []
    worker = threading.Thread(target=lambda: results.append(
        studio_media.bounded_preview(source, tmp_path / "previews", "tile")), daemon=True)
    worker.start()
    worker.join(timeout=3)
    assert not worker.is_alive(), "bounded_preview deadlocked on an already-finished preview"
    assert results == [source]
    assert studio_media.bounded_preview(source, tmp_path / "previews", "tile") == source
