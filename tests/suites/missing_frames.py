""""""
from __future__ import annotations

import asyncio
import importlib
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture
def catalog(tmp_path):
    """"""
    import engine
    from server.studio_schema import install

    engine.configure(data_dir=tmp_path, packages_dir=ROOT / "packages",
                     comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError("No external providers")))
    from engine.core import db, genres
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services import export_tasks
    from engine.core.services.jobs import JobPools
    genres.load()
    install(tmp_path / "catalog.db")

    class Writer:
        name = "synthetic"

        async def write(self, kind: str, context: dict) -> dict:
            raise AssertionError(f"No external providers ({kind})")

    pools = JobPools(Writer(), ComfyRenderer())
    app = FastAPI()
    app.state.pools = pools
    for name in ("cards", "scenes", "images", "jobs"):
        app.include_router(importlib.import_module(f"engine.core.routes.{name}").router, prefix="/api")
    conn = db.connect()
    db.render_dir().mkdir(parents=True, exist_ok=True)
    with TestClient(app) as client:
        yield client, conn, db.render_dir()
    asyncio.run(export_tasks.shutdown())
    conn.close()

def card(client, conn, age=30) -> str:
    body = {"category": "rpg", "name": "Synthetic Ranger", "brief": "An archer in a grey cloak."}
    if age is not None:
        body["age"] = age
    response = client.post("/api/cards", json=body)
    assert response.status_code == 201, response.text
    card_id = response.json()["id"]
    conn.execute("UPDATE cards SET prompt = 'A 30-year-old archer in a grey cloak.' WHERE id = ?", (card_id,))
    conn.commit()
    return card_id

def render(conn, root: Path, card_id: str, revision: int, *, on_disk: bool) -> str:
    name = f"portrait-{card_id}-{revision}.jpg"
    conn.execute("INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, width, height, file_path, created_at) "
                 "VALUES (?, 'card', ?, ?, 'A 30-year-old archer.', 'comfy', ?, 768, 1024, ?, ?)",
                 (f"r{revision}-{card_id}", card_id, revision, 4000 + revision, f"renders/{name}", f"2026-12-0{revision}T10:00:00"))
    conn.commit()
    if on_disk:
        (root / name).write_bytes(b"\xff\xd8\xff\xd9")
    return name

def shown(client, card_id: str):
    response = client.get(f"/api/cards/{card_id}")
    assert response.status_code == 200, response.text
    current = response.json().get("current_render")
    return None if current is None else current["file_path"]

def test_a_missing_newest_image_falls_back_to_the_previous_one_and_keeps_its_record(catalog):
    client, conn, root = catalog
    from engine.core import missing_frames
    card_id = card(client, conn)
    kept = render(conn, root, card_id, 1, on_disk=True)
    render(conn, root, card_id, 2, on_disk=False)
    lines = missing_frames.scan(conn, root)
    assert shown(client, card_id) == f"renders/{kept}"
    assert len(lines) == 1 and "previous image" in lines[0] and "record is kept" in lines[0]
    assert conn.execute("SELECT COUNT(*) FROM renders WHERE subject_id = ?", (card_id,)).fetchone()[0] == 2

def test_a_card_whose_only_image_is_gone_shows_no_image_until_it_is_rendered_again(catalog):
    client, conn, root = catalog
    from engine.core import missing_frames
    card_id = card(client, conn)
    render(conn, root, card_id, 1, on_disk=False)
    lines = missing_frames.scan(conn, root)
    assert shown(client, card_id) is None
    assert "no image until it is rendered again" in lines[0]

def test_a_file_that_comes_back_is_shown_again_on_the_next_start(catalog):
    client, conn, root = catalog
    from engine.core import missing_frames
    card_id = card(client, conn)
    name = render(conn, root, card_id, 1, on_disk=False)
    missing_frames.scan(conn, root)
    (root / name).write_bytes(b"\xff\xd8\xff\xd9")
    assert missing_frames.scan(conn, root) == []
    assert shown(client, card_id) == f"renders/{name}"

def test_a_file_found_missing_while_running_is_set_aside_at_once(catalog):
    client, conn, root = catalog
    from engine.core import missing_frames
    card_id = card(client, conn)
    kept = render(conn, root, card_id, 1, on_disk=True)
    gone = render(conn, root, card_id, 2, on_disk=True)
    missing_frames.scan(conn, root)
    (root / gone).unlink()
    assert missing_frames.note_file(conn, gone) == 1
    assert shown(client, card_id) == f"renders/{kept}"

def test_render_again_queues_the_same_seed_for_the_subject_of_the_file(catalog):
    client, conn, root = catalog
    card_id = card(client, conn)
    name = render(conn, root, card_id, 1, on_disk=False)
    response = client.post("/api/renders/render-again", json={"file": f"/api/studio/media/renders/{name}"})
    assert response.status_code == 202, response.text
    job = conn.execute("SELECT kind, target_id, payload FROM jobs").fetchone()
    assert job[0] == "portrait_render" and job[1] == card_id and '"seed": 4001' in job[2]

def test_render_again_of_an_unknown_file_is_not_found(catalog):
    client, _, _ = catalog
    response = client.post("/api/renders/render-again", json={"file": "renders/nobody.jpg"})
    assert response.status_code == 404, response.text

def test_render_again_passes_the_age_gate(catalog):
    client, conn, root = catalog
    card_id = card(client, conn, age=None)
    name = render(conn, root, card_id, 1, on_disk=False)
    response = client.post("/api/renders/render-again", json={"file": f"renders/{name}"})
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "age_gate", response.text
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
