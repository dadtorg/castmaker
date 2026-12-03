""""""
import asyncio
import shutil
import sqlite3

import pytest
from fastapi.testclient import TestClient

from server.app import create_app
from engine.core.services import backup

@pytest.fixture
def studio():
    app = create_app()
    host = app.state.studio
    assert not host.error
    host.module.install()
    with TestClient(app) as client:
        assert host.pools is not None
        yield host, client

def test_create_verify_list_round_trip(studio):
    host, client = studio
    made = client.post("/api/studio/ops/data/backup")
    assert made.status_code == 200, made.text
    manifest = made.json()
    assert manifest["db_sha256"]
    assert manifest["tables"]["cards"] == 0

    listing = client.get("/api/studio/ops/data/backup").json()["backups"]
    assert any(b["name"] == manifest["name"] for b in listing)

    outcome = client.post(f"/api/studio/ops/data/backup/{manifest['name']}/verify")
    assert outcome.status_code == 200, outcome.text
    assert outcome.json()["ok"] is True

def test_verify_catches_a_corrupted_copy(studio, tmp_path):
    host, client = studio
    manifest = backup.create(host.module.catalog.parent)
    entry = host.module.catalog.parent / "backups" / manifest["name"] / "catalog.db"
    entry.write_bytes(entry.read_bytes() + b"\x00corrupted")
    outcome = backup.verify(host.module.catalog.parent, manifest["name"])
    assert outcome["ok"] is False
    assert outcome["reason"]

def test_restore_refuses_backups_never_live_inside_checkout(tmp_path):
    import installer.runtime as installer_runtime
    inside = installer_runtime.ROOT / "private" / "backup-test-scratch"
    inside.mkdir(parents=True, exist_ok=True)
    try:
        with pytest.raises(RuntimeError, match="inside the application checkout"):
            backup.create(inside)
    finally:
        import shutil
        shutil.rmtree(inside, ignore_errors=True)

def test_restore_refuses_while_a_job_is_running(studio):
    host, client = studio
    with sqlite3.connect(host.module.catalog) as conn:
        conn.execute("INSERT INTO jobs(id, lane, kind, state, target_type, target_id, created_at) "
                     "VALUES ('running_job', 'writer', 'card_prompt', 'running', 'card', 'x', datetime('now'))")
        conn.commit()
    manifest = client.post("/api/studio/ops/data/backup").json()
    response = client.post("/api/studio/ops/data/backup/restore",
                            json={"name": manifest["name"], "confirm_name": manifest["name"]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert "running" in body["refused"] or "queued" in body["refused"]

def test_restore_refuses_on_a_confirm_name_mismatch(studio):
    host, client = studio
    manifest = client.post("/api/studio/ops/data/backup").json()
    response = client.post("/api/studio/ops/data/backup/restore",
                            json={"name": manifest["name"], "confirm_name": "not-the-right-name"})
    body = response.json()
    assert body["ok"] is False
    assert body["refused"]

def test_restore_round_trip_swaps_the_live_catalog(studio):
    host, client = studio
    with sqlite3.connect(host.module.catalog) as conn:
        conn.execute("INSERT INTO cards(id, category, name, age, archived, rev, created_at, updated_at) "
                     "VALUES ('card_before', 'rpg', 'Before', 30, 0, 1, datetime('now'), datetime('now'))")
        conn.commit()
    manifest = client.post("/api/studio/ops/data/backup").json()

    with sqlite3.connect(host.module.catalog) as conn:
        conn.execute("INSERT INTO cards(id, category, name, age, archived, rev, created_at, updated_at) "
                     "VALUES ('card_after', 'rpg', 'After', 30, 0, 1, datetime('now'), datetime('now'))")
        conn.commit()

    response = client.post("/api/studio/ops/data/backup/restore",
                            json={"name": manifest["name"], "confirm_name": manifest["name"]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["rolled_back"] is False
    assert host.pools is not None  

    with sqlite3.connect(host.module.catalog) as conn:
        ids = {row[0] for row in conn.execute("SELECT id FROM cards")}
    assert ids == {"card_before"}

def test_restore_rolls_back_automatically_when_the_swap_fails_verification(studio, monkeypatch):
    host, client = studio
    manifest = client.post("/api/studio/ops/data/backup").json()

    original_verify = backup.verify_live
    calls = {"n": 0}

    def flaky_verify(data_root, name):
        calls["n"] += 1
        if calls["n"] == 1:
            return {"ok": False, "reason": "synthetic corruption"}
        return original_verify(data_root, name)

    monkeypatch.setattr(backup, "verify_live", flaky_verify)
    response = client.post("/api/studio/ops/data/backup/restore",
                            json={"name": manifest["name"], "confirm_name": manifest["name"]})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert body["rolled_back"] is True
    assert body["rollback_verify"]["ok"] is True
    assert host.pools is not None  

def test_a_swap_that_raises_midway_is_rolled_back_and_verified(studio, monkeypatch):
    host, client = studio
    manifest = client.post("/api/studio/ops/data/backup").json()
    original = backup._finish_renders
    calls = {"n": 0}

    def breaks_once(data_root):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("synthetic disk failure")
        return original(data_root)

    monkeypatch.setattr(backup, "_finish_renders", breaks_once)
    body = client.post("/api/studio/ops/data/backup/restore",
                       json={"name": manifest["name"], "confirm_name": manifest["name"]}).json()
    assert body["ok"] is False
    assert body["rolled_back"] is True
    assert body["rollback_verify"]["ok"] is True
    assert not (host.module.catalog.parent / backup._MARKER).exists()
    assert host.pools is not None

def test_a_failed_rollback_is_never_reported_as_rolled_back(studio, monkeypatch):
    host, client = studio
    manifest = client.post("/api/studio/ops/data/backup").json()
    monkeypatch.setattr(backup, "verify_live", lambda data_root, name: {"ok": False, "reason": "synthetic"})
    body = client.post("/api/studio/ops/data/backup/restore",
                       json={"name": manifest["name"], "confirm_name": manifest["name"]}).json()
    assert body["ok"] is False
    assert body["rolled_back"] is False
    assert body["rollback_verify"]["ok"] is False
    assert (host.module.catalog.parent / backup._MARKER).exists()
    assert body.get("restart_error")
    assert host.pools is None

def test_an_interrupted_swap_is_finished_or_discarded_on_the_next_start(studio):
    host, client = studio
    data_root = host.module.catalog.parent
    manifest = client.post("/api/studio/ops/data/backup").json()
    from engine.core.db import render_dir
    live = render_dir()
    staged = data_root / ".renders.restoring"
    shutil.copytree(data_root / "backups" / manifest["name"] / "renders", staged)
    shutil.copy2(data_root / "backups" / manifest["name"] / "catalog.db", data_root / "catalog.db")
    for suffix in ("-wal", "-shm"):
        (data_root / ("catalog.db" + suffix)).unlink(missing_ok=True)
    if live.exists():
        shutil.rmtree(live)
    backup._write_marker(data_root, {"backup": manifest["name"], "rollback_to": None, "phase": "db-swapped"})
    report = backup.recover(data_root)
    assert report["ok"] is True and report["recovered"] == "completed"
    assert live.is_dir() and not staged.exists()
    assert not (data_root / backup._MARKER).exists()

    (data_root / ".catalog.db.restoring").write_bytes(b"partial")
    backup._write_marker(data_root, {"backup": manifest["name"], "rollback_to": None, "phase": "staged"})
    report = backup.recover(data_root)
    assert report["recovered"] == "discarded"
    assert not (data_root / ".catalog.db.restoring").exists()
    assert backup.recover(data_root) is None

def test_a_recovery_that_cannot_verify_keeps_refusing_until_a_backup_is_restored(studio, monkeypatch):
    host, client = studio
    data_root = host.module.catalog.parent
    manifest = client.post("/api/studio/ops/data/backup").json()
    backup._write_marker(data_root, {"backup": manifest["name"], "rollback_to": None, "phase": "db-swapped"})
    monkeypatch.setattr(backup, "verify_live", lambda root, name: {"ok": False, "reason": "synthetic"})
    first = backup.recover(data_root)
    assert first["ok"] is False
    assert (data_root / backup._MARKER).exists()
    second = backup.recover(data_root)
    assert second is not None and second["ok"] is False
    monkeypatch.undo()
    body = client.post("/api/studio/ops/data/backup/restore",
                       json={"name": manifest["name"], "confirm_name": manifest["name"]}).json()
    assert body["ok"] is True
    assert not (data_root / backup._MARKER).exists()
    assert backup.recover(data_root) is None

def test_live_verification_catches_a_different_database_with_equal_counts(studio):
    host, client = studio
    data_root = host.module.catalog.parent
    first = client.post("/api/studio/ops/data/backup").json()
    import time
    time.sleep(1.1)
    with sqlite3.connect(host.module.catalog) as conn:
        conn.execute("PRAGMA user_version = 77")
        conn.commit()
    assert backup.verify_live(data_root, first["name"])["ok"] is False

def test_backup_names_cannot_leave_the_backups_folder(studio):
    host, _client = studio
    for bad in ("..", "a/b", "a\\b", "D:temp", "", "."):
        with pytest.raises(RuntimeError):
            backup._entry(host.module.catalog.parent, bad)
