""""""
import asyncio
import sqlite3

import pytest
from fastapi.testclient import TestClient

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
    assert host.pools is None
    assert host.process_lock is None

def test_media_answers_without_rechecking_the_install_each_time(studio, monkeypatch):
    host, client = studio
    from PIL import Image
    renders = host.module.catalog.parent / "renders"
    renders.mkdir(exist_ok=True)
    Image.new("RGB", (64, 64), "white").save(renders / "cached_fixture_r1_7.png")
    Image.new("RGB", (64, 64), "white").save(renders / "revised.png")
    checks = []
    real = host.module.installed
    monkeypatch.setattr(host.module, "installed", lambda: checks.append(1) or real())
    host.module._installed_until = 0.0
    for tier in ("tile", "wall", "grid", "tile"):
        assert client.get(f"/api/studio/media/thumb/{tier}/renders/cached_fixture_r1_7.png").status_code == 200
    assert len(checks) == 1

    tile = client.get("/api/studio/media/thumb/tile/renders/cached_fixture_r1_7.png")
    assert "immutable" in tile.headers["cache-control"]
    assert tile.headers["x-content-type-options"] == "nosniff"
    again = client.get("/api/studio/media/thumb/tile/renders/cached_fixture_r1_7.png",
                       headers={"If-None-Match": tile.headers["etag"]})
    assert again.status_code == 304 and again.content == b""
    assert again.headers["etag"] == tile.headers["etag"]

    original = client.get("/api/studio/media/renders/cached_fixture_r1_7.png")
    assert original.headers["etag"] != tile.headers["etag"]
    assert "must-revalidate" in client.get("/api/studio/media/renders/revised.png").headers["cache-control"]

def test_media_refuses_once_the_remembered_install_lapses(studio):
    host, client = studio
    from PIL import Image
    renders = host.module.catalog.parent / "renders"
    renders.mkdir(exist_ok=True)
    Image.new("RGB", (8, 8), "white").save(renders / "lapse.png")
    assert client.get("/api/studio/media/renders/lapse.png").status_code == 200
    host.module.store.write("rpg.json", {"schema": 1, "digest": "other", "catalog_version": 0})
    host.module._installed_until = 0.0
    assert client.get("/api/studio/media/renders/lapse.png").status_code == 404
    assert client.get("/api/studio/media/renders/lapse.png").status_code == 404

def test_offline_catalogue_can_save_without_generating(studio):
    host, client = studio
    response = client.post("/api/studio/cards", json={"category": "rpg", "name": "Shield bearer", "age": 32,
                                                      "brief": "A weathered knight with a round shield."})
    assert response.status_code == 201, response.text
    card = response.json()
    assert client.get("/api/studio/cards?category=rpg").status_code == 200
    assert client.post(f"/api/studio/cards/{card['id']}/produce", json={}).status_code == 409
    with sqlite3.connect(host.module.catalog) as connection:
        assert connection.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0

def test_readiness_distinguishes_installed_from_connected(studio):
    _, client = studio
    module = client.get("/api/readiness").json()["module"]
    assert module["installed"] is True
    assert module["status"] != "ready"

def test_revision_conflict_preserves_structured_server_record(studio):
    _, client = studio
    card = client.post("/api/studio/cards", json={"category": "rpg", "name": "Knight", "age": 32}).json()
    url = f"/api/studio/cards/{card['id']}"
    assert client.patch(url, json={"base_rev": card["rev"], "name": "Updated"}).status_code == 200
    stale = client.patch(url, json={"base_rev": card["rev"], "name": "Stale edit"})
    assert stale.status_code == 409
    error = stale.json()["error"]
    assert error["code"] == "conflict"
    assert error["detail"]["server"]["name"] == "Updated"

def test_media_is_rooted_in_renders_and_refuses_links(studio, tmp_path):
    host, client = studio
    renders = host.module.catalog.parent / "renders"
    fixture = b"synthetic-jpeg-fixture"
    (renders / "fixture.jpg").write_bytes(fixture)
    assert client.get("/api/studio/media/renders/fixture.jpg").content == fixture
    assert client.get("/api/studio/media/%2e%2e/catalog.db").status_code == 404
    outside = tmp_path / "private.jpg"
    outside.write_bytes(b"not-public")
    (renders / "link.jpg").symlink_to(outside)
    assert client.get("/api/studio/media/renders/link.jpg").status_code == 404

def test_second_worker_cannot_claim_same_catalog(studio):
    host, _ = studio
    from server.studio_host import StudioHost
    from server.studio_modules import ModuleError
    other = StudioHost(host.app)
    with pytest.raises(ModuleError, match="Another Castmaker"):
        other.acquire()
    assert other.process_lock is None

def test_thumbnail_route_is_not_captured_by_original_media_route(studio):
    import io
    from PIL import Image
    host, client = studio
    source = host.module.catalog.parent / "renders" / "thumbnail-routing.jpg"
    Image.new("RGB", (800, 1000), "navy").save(source)
    result = client.get("/api/studio/media/thumb/tile/renders/thumbnail-routing.jpg")
    assert result.status_code == 200, result.text
    assert result.headers["content-type"].startswith("image/")
    with Image.open(io.BytesIO(result.content)) as image:
        assert 0 < image.width <= 800 and 0 < image.height <= 1000

def test_unconfigured_first_install_is_resumable_without_provider_calls(monkeypatch):
    app = create_app()
    host = app.state.studio
    
    with TestClient(app) as client:
        response = client.post("/api/modules/rpg/install", json={})
        assert response.status_code == 200, response.text
        assert response.json()["module"]["installed"] is True
        assert host.pools is not None
        assert client.post("/api/modules/rpg/install", json={}).status_code == 200
        with sqlite3.connect(host.module.catalog) as connection:
            assert connection.execute("SELECT count(*) FROM jobs").fetchone()[0] == 0

def test_partial_worker_start_stops_tasks_before_releasing_ownership(monkeypatch):
    app = create_app()
    host = app.state.studio
    host.module.install()
    from engine.core.services import jobs
    created = []

    class PartialPools:
        def __init__(self, **kwargs):
            self.tasks = []
            self.stopped = False
            created.append(self)

        async def start(self):
            self.tasks.append(asyncio.create_task(asyncio.Event().wait()))
            raise RuntimeError("Synthetic startup interruption")

        async def stop(self):
            for task in self.tasks:
                task.cancel()
            await asyncio.gather(*self.tasks, return_exceptions=True)
            self.stopped = True

    monkeypatch.setattr(jobs, "JobPools", PartialPools)
    with pytest.raises(RuntimeError, match="Synthetic"):
        asyncio.run(host.start())
    assert created[0].stopped
    assert all(task.done() for task in created[0].tasks)
    assert host.process_lock is None
    assert host.pools is None
    assert app.state.pools is None

def test_shutdown_failure_still_releases_worker_ownership():
    app = create_app()
    host = app.state.studio
    host.module.install()
    host.acquire()

    class BrokenStop:
        async def stop(self):
            raise RuntimeError("Synthetic shutdown error")

    host.pools = BrokenStop()
    with pytest.raises(RuntimeError, match="Synthetic"):
        asyncio.run(host.stop())
    assert host.process_lock is None
    assert host.pools is None

def test_media_rejects_storage_redirected_after_start(studio, tmp_path):
    host, client = studio
    renders = host.module.catalog.parent / "renders"
    renders.rmdir()
    (tmp_path / "outside.jpg").write_bytes(b"not-public")
    renders.symlink_to(tmp_path, target_is_directory=True)
    assert client.get("/api/studio/media/renders/outside.jpg").status_code == 404

def test_restart_does_not_resubmit_an_ambiguous_remote_render():
    app = create_app()
    host = app.state.studio
    host.module.install()
    with sqlite3.connect(host.module.catalog) as connection:
        connection.execute("INSERT INTO jobs(id,lane,kind,state,target_type,target_id,created_at) "
                           "VALUES('interrupted','render','render_card','running','card','missing','now')")
    with TestClient(app):
        with sqlite3.connect(host.module.catalog) as connection:
            state, error = connection.execute("SELECT state,error FROM jobs WHERE id='interrupted'").fetchone()
            assert state == "error"
            assert "may still finish" in error

def test_unhandled_exception_values_are_not_sent_to_browser(monkeypatch):
    app = create_app()
    from server import trace
    recorded = []
    monkeypatch.setattr(trace, "failure", lambda event, exc, **fields: recorded.append(str(exc)))

    @app.get("/api/synthetic-failure")
    def failure():
        raise RuntimeError("synthetic-secret-must-not-escape")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/synthetic-failure")
    assert response.status_code == 500
    assert "synthetic-secret" not in response.text
    assert all("synthetic-secret" not in item for item in recorded)
