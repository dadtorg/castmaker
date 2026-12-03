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
    with TestClient(app) as client:
        yield client, conn
    asyncio.run(export_tasks.shutdown())
    conn.close()

def jobs(conn) -> int:
    return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]

def refused(response) -> None:
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "age_gate", response.text

def card(client, age, name="Synthetic Ranger") -> dict:
    body = {"category": "rpg", "name": name, "brief": "An archer in a grey cloak."}
    if age is not None:
        body["age"] = age
    response = client.post("/api/cards", json=body)
    assert response.status_code == 201, response.text
    return response.json()

@pytest.mark.parametrize("age, eligible", [
    (21, True), (22, True), (120, True),
    (20, False), (0, False), (-21, False),
    (None, False), (True, False), (False, False),
    ("21", False), (21.0, False),
])
def test_a_person_needs_an_integer_age_of_21_or_more(age, eligible):
    from engine.core.services import age_gate
    assert age_gate.age_ok({"age": age}) is eligible

def test_the_floor_is_21():
    from engine.core.services import age_gate
    assert age_gate.MIN_AGE == 21

def test_rpg_subjects_are_people_and_an_unknown_theme_counts_as_people(catalog):
    from engine.core import genres
    assert genres.subject_class("rpg") == "person"
    assert genres.subject_class("no-such-theme") == "person"

def test_a_creature_or_object_subject_must_carry_no_age(monkeypatch):
    from engine.core.services import age_gate
    for subject_class in ("creature", "object"):
        monkeypatch.setattr(age_gate, "_class_of", lambda _card, c=subject_class: c)
        assert age_gate.castable({"age": None}) is True
        assert age_gate.castable({"age": 30}) is False

@pytest.mark.parametrize("age", [20, 0])
def test_an_age_under_21_is_never_saved(catalog, age):
    client, conn = catalog
    response = client.post("/api/cards", json={"category": "rpg", "name": "Synthetic Ranger", "age": age})
    assert response.status_code == 422, response.text
    assert response.json()["detail"]["code"] == "invalid"
    assert conn.execute("SELECT COUNT(*) FROM cards").fetchone()[0] == 0
    row = card(client, 30)
    patched = client.patch(f"/api/cards/{row['id']}", json={"base_rev": row["rev"], "age": age})
    assert patched.status_code == 422, patched.text
    assert conn.execute("SELECT age FROM cards WHERE id = ?", (row["id"],)).fetchone()[0] == 30

@pytest.mark.parametrize("action", ["write", "write-prompt", "render-portrait", "produce"])
def test_card_actions_refuse_a_person_without_an_age_before_queueing(catalog, action):
    client, conn = catalog
    row = card(client, None)
    refused(client.post(f"/api/cards/{row['id']}/{action}", json={}))
    assert jobs(conn) == 0

def test_an_eligible_person_is_queued(catalog):
    client, conn = catalog
    row = card(client, 21)
    response = client.post(f"/api/cards/{row['id']}/write", json={})
    assert response.status_code == 202, response.text
    assert jobs(conn) == 1

def test_casting_refuses_a_person_without_an_age(catalog):
    client, conn = catalog
    scene = client.post("/api/scenes", json={"category": "rpg", "title": "Synthetic Gate"}).json()
    ageless = card(client, None)
    response = client.put(f"/api/scenes/{scene['id']}/cast",
                          json={"base_rev": scene["rev"], "cast": [{"card_id": ageless["id"]}]})
    refused(response)
    cast = conn.execute("SELECT COUNT(*) FROM scene_cast WHERE scene_id = ?", (scene["id"],)).fetchone()[0]
    assert cast == 0

def test_shot_actions_refuse_when_a_cast_member_becomes_ineligible(catalog):
    client, conn = catalog
    ranger = card(client, 30)
    scene = client.post("/api/scenes", json={"category": "rpg", "title": "Synthetic Gate"}).json()
    scene = client.put(f"/api/scenes/{scene['id']}/cast",
                       json={"base_rev": scene["rev"], "cast": [{"card_id": ranger["id"]}]}).json()
    shot = client.post(f"/api/scenes/{scene['id']}/images", json={"beat": "The ranger reaches the gate."})
    assert shot.status_code == 201, shot.text
    image_id = shot.json()["id"]
    current = client.get(f"/api/cards/{ranger['id']}").json()
    patched = client.patch(f"/api/cards/{ranger['id']}", json={"base_rev": current["rev"], "age": None})
    assert patched.status_code == 200, patched.text
    before = jobs(conn)
    refused(client.post(f"/api/images/{image_id}/write", json={}))
    refused(client.post(f"/api/images/{image_id}/render", json={}))
    assert jobs(conn) == before

def test_the_refusal_comes_from_the_gate(catalog, monkeypatch):
    client, conn = catalog
    row = card(client, None)
    refused(client.post(f"/api/cards/{row['id']}/write", json={}))
    assert jobs(conn) == 0
    from engine.core.services import age_gate
    monkeypatch.setattr(age_gate, "castable", lambda _card: True)
    assert client.post(f"/api/cards/{row['id']}/write", json={}).status_code == 202
    assert jobs(conn) == 1
