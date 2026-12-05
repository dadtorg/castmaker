""""""
from __future__ import annotations

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from starlette.requests import Request

@pytest.fixture
def studio(tmp_path, monkeypatch):
    import engine
    from server.app import create_app

    monkeypatch.setattr(engine, "_runtime", engine._runtime)
    app = create_app()
    host = app.state.studio
    assert host.module.catalog.is_relative_to(tmp_path.parent)
    host.module.install()
    
    host.pools = object()
    app.state.pools = host.pools
    client = TestClient(app)
    yield client, host
    client.close()

def made(client, path, body):
    response = client.post("/api/studio" + path, json=body)
    assert response.status_code == 201, response.text
    return response.json()

def test_character_outfit_and_revision_contracts(studio):
    client, host = studio
    card = made(client, "/cards", {
        "category": "rpg", "name": "Cartographer", "age": 30, "brief": "Maps forgotten kingdoms."
    })
    assert card["age_ok"] is True
    assert card["outfits"] == []
    assert card["current_render"] is None
    assert card["active_job"] is None
    listed = client.get("/api/studio/cards?category=rpg").json()["cards"]
    assert listed[0]["id"] == card["id"]
    response = client.patch(f"/api/studio/cards/{card['id']}", json={
        "base_rev": card["rev"], "name": "Astronomer", "age": 30, "brief": "Studies distant stars."
    })
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["rev"] > card["rev"]
    conflict = client.patch(f"/api/studio/cards/{card['id']}", json={"base_rev": card["rev"], "brief": "Stale draft"})
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "conflict"
    assert client.get(f"/api/studio/cards/{card['id']}").json()["brief"] == "Studies distant stars."
    outfit = made(client, f"/cards/{card['id']}/outfits", {"name": "Travelling cloak", "brief": "Worn leather boots."})
    changed = client.patch(f"/api/studio/outfits/{outfit['id']}", json={
        "base_rev": outfit["rev"], "name": "Winter cloak", "brief": "Wool and brass clasps."
    })
    assert changed.status_code == 200, changed.text
    detail = client.get(f"/api/studio/cards/{card['id']}").json()
    assert detail["outfits"][0]["name"] == "Winter cloak"
    with sqlite3.connect(host.module.catalog) as connection:
        assert connection.execute("SELECT count(*) FROM jobs").fetchone() == (0,)

def test_scene_default_cast_and_paginated_summary_contracts(studio):
    client, _host = studio
    card = made(client, "/cards", {"category": "rpg", "name": "Astronomer", "age": 30, "brief": ""})
    outfit = made(client, f"/cards/{card['id']}/outfits", {"name": "Cloak", "brief": ""})
    scene = made(client, "/scenes", {
        "category": "rpg", "title": "Observatory", "brief": "Above the clouds.",
        "target_count": 10, "aspect_ratio": ""
    })
    from engine.core import genres
    expected = genres.rulebook_aspect("rpg", scene["style"]) or genres.pack("rpg")["default_aspect_ratio"]
    assert scene["aspect_ratio"] == expected
    assert scene["target_count"] == 10
    assert scene["images"] == []
    response = client.put(f"/api/studio/scenes/{scene['id']}/cast", json={
        "base_rev": scene["rev"], "cast": [{"card_id": card["id"], "outfit_id": outfit["id"]}]
    })
    assert response.status_code == 200, response.text
    casted = response.json()
    assert casted["cast"][0]["card_id"] == card["id"]
    assert casted["cast"][0]["outfit_id"] == outfit["id"]
    changed = client.patch(f"/api/studio/scenes/{scene['id']}", json={
        "base_rev": casted["rev"], "title": "Old observatory", "brief": "Dawn.", "target_count": 10,
        "aspect_ratio": "16:9"
    })
    assert changed.status_code == 200, changed.text
    made(client, "/scenes", {"category": "rpg", "title": "Mountain pass"})
    first = client.get("/api/studio/scenes?category=rpg&summary=true&limit=1").json()
    assert first["total"] == 2
    assert len(first["scenes"]) == 1
    assert first["next_cursor"]
    second = client.get("/api/studio/scenes", params={
        "category": "rpg", "summary": "true", "limit": 1, "cursor": first["next_cursor"]
    }).json()
    assert second["next_cursor"] is None
    assert first["scenes"][0]["id"] != second["scenes"][0]["id"]
    assert client.get("/api/studio/gallery?category=rpg").json() == {"groups": []}
    assert client.get("/api/studio/jobs?active=1").json()["jobs"] == []

def test_gallery_current_revision_uses_stored_relative_paths(studio):
    client, host = studio
    scene = made(client, "/scenes", {"category": "rpg", "title": "Observatory"})
    with sqlite3.connect(host.module.catalog) as connection:
        connection.execute("INSERT INTO images(id,scene_id,beat,created_at,updated_at) VALUES (?,?,?,?,?)",
                           ("im_synthetic", scene["id"], "Dawn", "2026-01-01", "2026-01-01"))
        for revision in (1, 2):
            connection.execute("INSERT INTO renders(id,subject_type,subject_id,revision,file_path,width,height,seed,provider,created_at,prompt_snapshot) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (f"render_{revision}", "image", "im_synthetic", revision, f"renders/test-{revision}.png", 100, 100, 42, "synthetic", f"2026-01-0{revision}", "A mountain observatory."))
    group = client.get("/api/studio/gallery?category=rpg").json()["groups"][0]
    assert group["scene_id"] == scene["id"]
    assert group["items"][0]["current"]["file_path"] == "renders/test-2.png"
    assert len(group["items"][0]["revisions"]) == 2

def test_disconnected_providers_do_not_hide_the_saved_library(studio):
    client, host = studio
    card = made(client, "/cards", {"category": "rpg", "name": "Astronomer", "age": 30})
    assert host.readiness.snapshot()["module"]["installed"] is True
    assert client.get(f"/api/studio/cards/{card['id']}").status_code == 200
    response = client.post(f"/api/studio/cards/{card['id']}/produce", json={})
    assert response.status_code == 409
    assert "Reconnect in setup" in response.json()["error"]["message"]
    assert " -- POST" not in response.json()["error"]["message"], "a person reads this sentence, so it carries no route"
    assert client.get("/api/studio/jobs?active=1").json()["jobs"] == []

def test_reconnect_applies_current_configuration_before_allowing_generation(studio, monkeypatch):
    client, host = studio
    from server.readiness import ACCOUNT_URL, MODEL_URL
    requests = []
    def reply(request):
        requests.append(request)
        assert request.method == "GET"
        if str(request.url) == ACCOUNT_URL:
            if request.headers.get("Authorization") == "Bearer synthetic-rejected-key":
                return httpx.Response(401, json={"error": "Rejected"})
            return httpx.Response(200, json={"data": {"limit_remaining": None, "usage": 0}})
        if str(request.url) == MODEL_URL:
            return httpx.Response(200, json={"data": [
                {"id": name, "architecture": {"output_modalities": ["text"]}} for name in ("deepseek/deepseek-v4.1-flash-1017", "openai/gpt-6-luna")
            ]})
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"system": {}, "devices": []})
        assert request.url.path == "/object_info"
        return httpx.Response(200, json={"SyntheticNode": {}})
    monkeypatch.setattr(host.readiness, "transport", httpx.MockTransport(reply))
    
    monkeypatch.setattr(host.readiness, "renderer_probe", lambda _nodes: {
        "status": "ready", "digest": host.module.digest(), "message": "Synthetic inventory verified."
    })
    configured = client.post("/api/readiness/configure", json={
        "renderer_mode": "local", "comfy_url": "http://renderer.test:8188", "comfy_token": "synthetic-renderer-key",
        "deepinfra_api_key": "synthetic-writer-one", "deepinfra_model": "deepseek/deepseek-v4.1-flash-1017"
    })
    assert configured.status_code == 200, configured.text
    generation = Request({"type": "http", "method": "POST", "path": "/api/studio/cards/card_test/produce", "headers": []})
    assert requests == []
    assert host.require_catalog(generation) is None
    assert not [request for request in requests if request.url.host == "renderer.test"], "writing asks nothing of the machine"
    assert host.readiness.machine_seen() == {"address": True, "answered": False, "current": False, "verified_at": 0.0}
    before = host.readiness.clock()
    host.readiness.check("renderer")
    seen = host.readiness.machine_seen()
    assert {key: seen[key] for key in ("address", "answered", "current")} == {"address": True, "answered": True, "current": True}
    assert seen["verified_at"] >= before
    checked = client.get("/api/readiness")
    assert checked.status_code == 200, checked.text
    assert checked.json()["stage"] == "studio"
    assert checked.json()["module"]["installed"] is True
    assert len(requests) == 4
    assert host.require_catalog(generation) is None
    assert len(requests) == 4
    revision = checked.json()["configuration_revision"]
    changed = client.post("/api/readiness/configure", json={
        "expected_revision": revision, "deepinfra_api_key": "synthetic-writer-two", "deepinfra_model": ""
    })
    assert changed.status_code == 200
    assert changed.json()["module"]["installed"] is True
    assert host.require_catalog(generation) is None
    rechecked = client.get("/api/readiness")
    assert rechecked.status_code == 200
    assert rechecked.json()["stage"] == "studio"
    assert host.require_catalog(generation) is None
    account_requests = [request for request in requests if str(request.url) == ACCOUNT_URL]
    assert [request.headers["Authorization"] for request in account_requests] == ["Bearer synthetic-writer-one", "Bearer synthetic-writer-two"]
    assert "synthetic-writer-two" not in rechecked.text
    assert client.post("/api/readiness/configure", json={"deepinfra_api_key": "synthetic-rejected-key"}).status_code == 200
    with pytest.raises(HTTPException) as refusal:
        host.require_catalog(generation)
    assert refusal.value.status_code == 409
    assert client.get("/api/readiness").json()["module"]["installed"] is True
    assert [request.headers["Authorization"] for request in requests if str(request.url) == ACCOUNT_URL][-1] == "Bearer synthetic-rejected-key"

def test_live_writer_changes_future_calls_and_keeps_inflight_identity(studio, monkeypatch):
    _client, host = studio
    from engine.core.providers import local
    from server.studio_host import LiveWriter

    monkeypatch.setattr(host, "writing_configuration", host.configuration)
    initialized = []
    calls = []
    async def exercise():
        entered, release = asyncio.Event(), asyncio.Event()
        class SyntheticWriter:
            def __init__(self, **configuration):
                from engine.core import config
                
                self.configuration = {**configuration, "api_key": config.optional("WRITER_ROUTE_KEY"),
                                      "base_url": config.optional("WRITER_ROUTE_URL"),
                                      "model": config.optional("LOCAL_WRITER_MODEL")}
                initialized.append(self.configuration)
            async def write(self, kind, context):
                calls.append((kind, context, self.configuration.copy()))
                if context.get("hold"):
                    entered.set()
                    await release.wait()
                return {"key": self.configuration["api_key"]}
        monkeypatch.setattr(local, "LocalWriter", SyntheticWriter)
        host.readiness.configure({"deepinfra_model": "deepseek/deepseek-v4.1-flash-1017", "deepinfra_api_key": "synthetic-key-one"})
        writer = LiveWriter(host)
        pending = asyncio.create_task(writer.write("card", {"hold": True}))
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
            host.readiness.configure({"deepinfra_api_key": "synthetic-key-two"})
            assert await asyncio.wait_for(writer.write("card", {}), timeout=2) == {"key": "synthetic-key-two"}
            release.set()
            assert await asyncio.wait_for(pending, timeout=2) == {"key": "synthetic-key-one"}
            assert await asyncio.wait_for(writer.write("card", {}), timeout=2) == {"key": "synthetic-key-two"}
            host.readiness.configure({"deepinfra_api_key": ""})
            with pytest.raises(RuntimeError, match="Reconnect"):
                await asyncio.wait_for(writer.write("card", {}), timeout=2)
        finally:
            release.set()
            if not pending.done():
                pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
    asyncio.run(exercise())
    assert len(initialized) == 2
    assert [call[2]["api_key"] for call in calls] == ["synthetic-key-one", "synthetic-key-two", "synthetic-key-two"]
    assert {item["base_url"] for item in initialized} == {"https://openrouter.ai/api/v1"}
    assert {item["model"] for item in initialized} == {"deepseek/deepseek-v4.1-flash-1017"}

def test_concurrent_generation_joins_one_connection_verification(studio, monkeypatch):
    _client, host = studio
    state = {"module": {"status": "ready"}, "components": [{"status": "checking"}],
             "configuration_revision": host.configuration()["revision"]}
    entered, release = threading.Event(), threading.Event()
    checks = []
    def check(component):
        checks.append(component)
        entered.set()
        assert release.wait(timeout=2)
        state["components"] = [{"status": "ready"}]
        return state
    monkeypatch.setattr(host.readiness, "snapshot", lambda: state)
    monkeypatch.setattr(host.readiness, "check", check)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(host.verified_configuration)
        try:
            assert entered.wait(timeout=2)
            second = pool.submit(host.verified_configuration)
            assert not second.done()
            release.set()
            assert first.result(timeout=2) == second.result(timeout=2)
        finally:
            release.set()
    assert checks == ["all"]

@pytest.mark.parametrize("completes", [True, False])
def test_verification_joins_setup_check_with_a_bounded_wait(studio, monkeypatch, completes):
    _client, host = studio
    from server import studio_host
    from server.studio_modules import ModuleError
    elapsed = [0.0]
    checks = []
    def snapshot():
        return {"module": {"status": "ready"}, "components": [{"status": "ready" if completes and elapsed[0] >= 0.2 else "checking"}],
                "configuration_revision": host.configuration()["revision"]}
    def check(component):
        checks.append(component)
        return snapshot()
    def advance(seconds):
        elapsed[0] += seconds
    monkeypatch.setattr(studio_host, "time", SimpleNamespace(monotonic=lambda: elapsed[0], sleep=advance))
    monkeypatch.setattr(host.readiness, "snapshot", snapshot)
    monkeypatch.setattr(host.readiness, "check", check)
    if completes:
        assert host.verified_configuration() == host.configuration()
        assert elapsed[0] == pytest.approx(0.2)
    else:
        with pytest.raises(ModuleError, match="Reconnect"):
            host.verified_configuration()
        assert studio_host.CHECK_TIMEOUT + 2 <= elapsed[0] < studio_host.CHECK_TIMEOUT + 2.2
    assert checks == ["all"]

def test_an_expired_check_never_holds_the_work_back(studio, monkeypatch):
    _client, host = studio
    import threading
    release, asked = threading.Event(), threading.Event()
    revision = host.configuration()["revision"]
    state = {"module": {"status": "needs_attention"}, "components": [{"id": "renderer", "status": "needs_attention"}],
             "configuration_revision": revision}
    def check(component):
        asked.set()
        assert release.wait(timeout=5)
        return state
    monkeypatch.setattr(host.readiness, "snapshot", lambda: state)
    monkeypatch.setattr(host.readiness, "check", check)
    monkeypatch.setattr(host.readiness, "recently_verified", lambda needs: True)
    monkeypatch.setattr(host, "_proof_holds", lambda: True)
    try:
        assert host.verified_configuration() == host.configuration()
        assert asked.wait(timeout=2)
        assert host.verified_configuration() == host.configuration()
        assert host.writing_configuration() == host.configuration()
    finally:
        release.set()

def test_work_waits_for_the_check_once_the_proof_is_gone(studio, monkeypatch):
    _client, host = studio
    from server.studio_modules import MachineStopped
    state = {"module": {"status": "ready"}, "components": [{"id": "renderer", "status": "unavailable"}],
             "configuration_revision": host.configuration()["revision"]}
    checks = []
    monkeypatch.setattr(host.readiness, "snapshot", lambda: state)
    monkeypatch.setattr(host.readiness, "check", lambda component: checks.append(component) or state)
    monkeypatch.setattr(host.readiness, "recently_verified", lambda needs: False)
    with pytest.raises(MachineStopped):
        host.verified_configuration()
    assert checks == ["all"]

def _renderer_down(host, monkeypatch, *, answers, comes_up_after=None):
    from server import studio_host
    checks = []
    revision = host.configuration()["revision"]
    def state(ready):
        return {"module": {"status": "ready"}, "renderer_mode": "runpod", "configuration_revision": revision,
                "components": [{"id": "renderer", "status": "ready" if ready else "unavailable"}]}
    def check(component):
        checks.append(component)
        return state(comes_up_after is not None and checks.count("renderer") >= comes_up_after)
    monkeypatch.setattr(studio_host, "time", SimpleNamespace(monotonic=lambda: 0.0, sleep=lambda _s: None))
    monkeypatch.setattr(host.readiness, "snapshot", lambda: state(False))
    monkeypatch.setattr(host.readiness, "check", check)
    monkeypatch.setattr(host.readiness, "recently_verified", lambda needs: False)
    monkeypatch.setattr(host, "_rented_machine_answers", lambda: answers)
    return checks

def test_a_running_machine_whose_renderer_is_still_loading_is_not_called_stopped(studio, monkeypatch):
    _client, host = studio
    from server.studio_modules import MachineStopped, RendererStarting
    checks = _renderer_down(host, monkeypatch, answers=True)
    with pytest.raises(RendererStarting, match="machine is running, but its renderer has not answered yet") as caught:
        host.verified_configuration()
    assert not isinstance(caught.value, MachineStopped)
    assert checks == ["all", "renderer", "renderer"], "the renderer is asked again before giving up"

def test_a_renderer_that_answers_on_the_recheck_lets_the_work_through(studio, monkeypatch):
    _client, host = studio
    checks = _renderer_down(host, monkeypatch, answers=True, comes_up_after=1)
    assert host.verified_configuration() == host.configuration()
    assert checks == ["all", "renderer"]

def test_no_recorded_machine_still_says_none_is_running(studio, monkeypatch):
    _client, host = studio
    from server.studio_modules import MachineStopped
    checks = _renderer_down(host, monkeypatch, answers=False)
    with pytest.raises(MachineStopped, match="No rented machine is running"):
        host.verified_configuration()
    assert checks == ["all"]

def test_a_local_renderer_is_never_asked_about_a_rented_machine(studio, monkeypatch):
    _client, host = studio
    from farm.runpod import managed_control
    monkeypatch.setattr(host.readiness, "snapshot", lambda: {"renderer_mode": "local"})
    monkeypatch.setattr(managed_control, "machine_answers", lambda _settings: pytest.fail("asked RunPod"))
    assert host._rented_machine_answers() is False

def test_a_job_start_does_not_rehash_the_package(studio, monkeypatch):
    _client, host = studio
    host.module.recently_installed()
    host.module.recent_digest()
    def hashed():
        raise AssertionError("the full check ran on the job path")
    monkeypatch.setattr(host.module, "installed", hashed)
    monkeypatch.setattr(host.module, "digest", hashed)
    assert host.probe()["installed"] is True

class _RecordingPools:
    def __init__(self):
        self.one, self.many = [], []

    def enqueue(self, conn, lane, kind, label, target_type, target_id, payload, **_):
        self.one.append((kind, target_id, payload))
        return {'kind': kind}

    def enqueue_many(self, conn, specs):
        self.many.extend(specs)

def _cast_scene(client, host):
    card = made(client, "/cards", {"category": "rpg", "name": "Astronomer", "age": 30})
    scene = made(client, "/scenes", {"category": "rpg", "title": "Observatory", "target_count": 4})
    cast = client.put(f"/api/studio/scenes/{scene['id']}/cast",
                      json={"base_rev": scene["rev"], "cast": [{"card_id": card["id"]}]})
    assert cast.status_code == 200, cast.text
    return scene

def test_a_fresh_set_is_produced_by_one_plan_job(studio):
    
    client, host = studio
    scene = _cast_scene(client, host)
    from engine.core.routes.scenes import produce_scene
    pools = _RecordingPools()
    with sqlite3.connect(host.module.catalog) as conn:
        conn.row_factory = sqlite3.Row
        answer = produce_scene(scene["id"], conn, pools)
    assert pools.one == [] and [spec["kind"] for spec in pools.many] == ["scene_plan"]
    assert pools.many[0]["payload"]["produce"] is True and answer["queued"] == 4

def test_a_set_that_already_has_shots_keeps_the_plan_path(studio):
    client, host = studio
    scene = _cast_scene(client, host)
    with sqlite3.connect(host.module.catalog) as conn:
        conn.execute("INSERT INTO images(id,scene_id,beat,position,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                     ("im_one", scene["id"], "Dawn", 0, "2026-01-01", "2026-01-01"))
    from engine.core.routes.scenes import produce_scene
    pools = _RecordingPools()
    with sqlite3.connect(host.module.catalog) as conn:
        conn.row_factory = sqlite3.Row
        produce_scene(scene["id"], conn, pools)
    assert pools.one == [] and [spec["kind"] for spec in pools.many][0] == "scene_plan"

def test_a_closed_studio_says_why_on_every_write(studio):
    """"""
    client, host = studio
    host.pools = None
    host.error = "Restart Castmaker to use the theme you installed. Its writing rules load when Castmaker starts."
    refused = client.post("/api/studio/cards", json={"category": "rpg", "name": "Ysolde", "age": 30, "brief": "A ranger."})
    assert refused.status_code == 409
    assert "Restart Castmaker" in refused.text and "repair RPG" not in refused.text
    host.error = ""
    reconnecting = client.post("/api/studio/cards", json={"category": "rpg", "name": "Ysolde", "age": 30, "brief": "A ranger."})
    assert reconnecting.status_code == 409 and "Studio is reconnecting" in reconnecting.text

def _jobs_table():
    connection = sqlite3.connect(":memory:")
    connection.execute("CREATE TABLE jobs (id TEXT PRIMARY KEY, lane TEXT, state TEXT, error TEXT, started_at TEXT, "
                       "finished_at TEXT, payload TEXT)")
    return connection

def test_a_render_lost_with_the_machine_waits_again_three_times_then_fails(studio):
    from server.studio_host import requeue_machine_loss
    connection = _jobs_table()
    connection.execute("INSERT INTO jobs VALUES ('job_a', 'render', 'running', NULL, 'now', NULL, '{\"card_id\": \"c\"}')")
    lost = "ComfyRenderUnreachable: The original submission could not be reconciled."
    for turn in (1, 2, 3):
        assert requeue_machine_loss(connection, job_id="job_a", message=lost) == 1
        state, payload, started = connection.execute("SELECT state, payload, started_at FROM jobs").fetchone()
        assert state == "queued" and started is None
        assert __import__("json").loads(payload) == {"card_id": "c", "machine_requeues": turn}
        connection.execute("UPDATE jobs SET state = 'running'")
    assert requeue_machine_loss(connection, job_id="job_a", message=lost) == 0
    assert requeue_machine_loss(connection, job_id="job_a", message="ValueError: a broken prompt") == 0

def test_studio_start_puts_recent_machine_losses_back_in_the_queue(studio):
    from datetime import datetime, timedelta, timezone
    from server.studio_host import requeue_machine_loss
    connection = _jobs_table()
    now = datetime.now(timezone.utc)
    rows = [("lost_now", "render", "MachineStopped: No rented machine is running.", now.isoformat(timespec="milliseconds")),
            ("lost_lab", "lab", "ComfyRenderUnreachable: Rendering could not finish.", now.strftime("%Y-%m-%d %H:%M:%S")),
            ("lost_long_ago", "render", "MachineStopped: No rented machine is running.",
             (now - timedelta(days=4)).isoformat(timespec="milliseconds")),
            ("interrupted", "render", "Rendering was interrupted before its result arrived.", now.isoformat()),
            ("writer", "writer", "MachineStopped: No rented machine is running.", now.isoformat()),
            ("prompt", "render", "ValueError: a broken prompt", now.isoformat())]
    for job_id, lane, error, finished in rows:
        connection.execute("INSERT INTO jobs VALUES (?, ?, 'error', ?, ?, ?, '{}')", (job_id, lane, error, finished, finished))
    assert requeue_machine_loss(connection) == 2
    states = dict(connection.execute("SELECT id, state FROM jobs").fetchall())
    assert states == {"lost_now": "queued", "lost_lab": "queued", "lost_long_ago": "error", "interrupted": "error",
                      "writer": "error", "prompt": "error"}

def _render_record(operation_id: str, url: str, *, complete: bool = False):
    import hashlib
    import engine
    from engine.rendering import durable
    directory = (engine.runtime().data_dir.absolute() / "render-operations"
                 / hashlib.sha256(operation_id.encode()).hexdigest())
    directory.mkdir(parents=True, exist_ok=True)
    identity = {"operation_id": operation_id, "endpoint_sha256": hashlib.sha256(url.rstrip("/").encode()).hexdigest(),
                "workflow_sha256": "w", "submitted_workflow_sha256": "s"}
    durable.save(directory / "intent.json", {"schema": 1, **identity, "status": "accepted", "prompt_id": "p1"})
    if complete:
        durable.save(directory / "complete.json", {"schema": 1, **identity, "status": "succeeded"})
    return directory

def test_a_render_requeued_onto_a_new_machine_sets_the_old_machines_record_aside(studio):
    from server.studio_host import retire_a_lost_machines_record
    old = "https://first-8188.proxy.runpod.net"
    new = "https://second-8188.proxy.runpod.net/"
    directory = _render_record("job_lost", old)
    original = (directory / "intent.json").read_bytes()
    assert retire_a_lost_machines_record("job_lost", new) is True
    assert not directory.exists()
    kept = list((directory.parent / "retired").glob(directory.name + "-*"))
    assert len(kept) == 1 and (kept[0] / "intent.json").read_bytes() == original
    assert retire_a_lost_machines_record("job_lost", new) is False

def test_a_render_on_the_same_machine_keeps_its_record_to_reconcile(studio):
    from server.studio_host import retire_a_lost_machines_record
    url = "https://first-8188.proxy.runpod.net"
    directory = _render_record("job_same", url, complete=True)
    assert retire_a_lost_machines_record("job_same", url + "/") is False
    assert (directory / "intent.json").is_file() and (directory / "complete.json").is_file()
    assert retire_a_lost_machines_record(None, url) is False
    assert retire_a_lost_machines_record("job_never_sent", url) is False

def test_a_render_an_older_build_failed_on_a_new_machine_waits_again_at_start(studio):
    from datetime import datetime, timezone
    from server.studio_host import requeue_machine_loss
    connection = _jobs_table()
    finished = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    connection.execute("INSERT INTO jobs VALUES ('stuck', 'render', 'error', ?, ?, ?, '{}')",
                       ("DurableRenderUnresolved: This job belongs to a different workflow or renderer. "
                        "Preserve its original record before planning a separate render", finished, finished))
    assert requeue_machine_loss(connection) == 1
    assert connection.execute("SELECT state FROM jobs").fetchone()[0] == "queued"

def test_a_lost_machine_keeps_the_render_lane_shut_until_it_answers_again(studio, monkeypatch):
    _client, host = studio
    from server import studio_host
    ticks = iter(range(0, 10_000, 10))
    monkeypatch.setattr(studio_host, "time", SimpleNamespace(monotonic=lambda: float(next(ticks))))
    seen = {"address": True, "answered": True, "current": True, "verified_at": 100.0}
    asked = threading.Event()
    monkeypatch.setattr(host.readiness, "clock", lambda: 200.0)
    monkeypatch.setattr(host.readiness, "machine_seen", lambda: dict(seen))
    monkeypatch.setattr(host.readiness, "recently_verified", lambda needs: True)
    monkeypatch.setattr(host.readiness, "check", lambda component: asked.set())
    assert host.machine_answers() is True
    host.machine_lost()
    assert asked.wait(timeout=2), "the machine is asked again at once"
    for _ in range(3):
        assert host.machine_answers() is False, "an answer from before the loss no longer opens the lane"
    seen["verified_at"] = 250.0
    assert host.machine_answers() is True
