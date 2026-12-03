""""""
from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from server import library_upgrade, studio_schema

@pytest.fixture
def app(tmp_path, monkeypatch):
    import engine
    from server.app import create_app

    monkeypatch.setattr(engine, "_runtime", engine._runtime)
    return create_app()

def _make_it_older(host, version=6):
    host.module.install()
    path = host.module.catalog
    path.unlink()
    with sqlite3.connect(path) as db:
        db.executescript(studio_schema.SCHEMA.read_text(encoding="utf-8"))
        for number in range(2, version + 1):
            for statement in studio_schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute(f"PRAGMA user_version = {version}")
        db.execute("INSERT INTO app_settings VALUES ('retained', 'value', 'now')")
    db.close()
    return path

def _version(path):
    with sqlite3.connect(path) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]

def test_starting_upgrades_an_older_library_and_opens_studio(app):
    host = app.state.studio
    path = _make_it_older(host)
    assert host.module.installed() is False
    with TestClient(app) as client:
        assert _version(path) == studio_schema.VERSION
        assert host.pools is not None, "Studio is open with nobody pressing anything"
        assert client.get("/api/readiness").json()["module"]["installed"] is True
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone()[0] == "value"
    backups = list(path.parent.glob(f"{path.name}.v6-backup-*.sqlite3"))
    assert len(backups) == 1, "a checked copy of the old library stays beside it"
    assert _version(backups[0]) == 6

def test_starting_accepts_a_theme_that_changed_with_the_update(app):
    host = app.state.studio
    host.module.install()
    receipt = host.module.store.directory / "rpg.json"
    saved = json.loads(receipt.read_text(encoding="utf-8"))
    host.module.store.write("rpg.json", {**saved, "digest": "from the version before"})
    assert host.module.installed() is False
    with TestClient(app):
        assert host.module.installed() is True
        assert host.pools is not None

def test_a_library_already_current_is_left_alone(app):
    host = app.state.studio
    host.module.install()
    calls = []
    host.module.install = lambda: calls.append(1)
    assert library_upgrade.upgrade(host) is False
    assert calls == []

def test_a_new_computer_is_not_installed_behind_the_walk(app):
    host = app.state.studio
    assert library_upgrade.upgrade(host) is False
    assert not host.module.catalog.exists(), "the first run still walks through setup"

def test_a_library_it_cannot_read_stays_as_it_was_and_the_server_still_starts(app, capsys):
    host = app.state.studio
    host.module.install()
    path = host.module.catalog
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA user_version = 77")
        db.execute("INSERT INTO app_settings VALUES ('retained', 'value', 'now')")
    db.close()
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert host.pools is None
    assert _version(path) == 77
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone()[0] == "value"
    db.close()
    assert not list(path.parent.glob(f"{path.name}.v*-backup-*"))
    assert "Your work is kept" in capsys.readouterr().out
