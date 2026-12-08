""""""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from server.catalog_metadata import router
from server.readiness import ACCOUNT_URL, MODEL_URL, VERIFY_SECONDS, ReadinessService

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture
def catalogue(tmp_path, monkeypatch):
    import engine
    monkeypatch.setattr(engine, "_runtime", engine._runtime)
    engine.configure(data_dir=tmp_path / "catalogue", packages_dir=ROOT / "packages")
    from engine.core import genres, i18n
    from engine.core.services import prompt_overrides
    monkeypatch.setattr(genres, "_REGISTRY", {})
    monkeypatch.setattr(i18n, "_CORE", {})
    monkeypatch.setattr(i18n, "_GENRE", {})
    monkeypatch.setattr(prompt_overrides, "_CACHE", {})
    genres.load(ROOT / "packages")
    def unexpected(request):
        raise AssertionError(f"Unexpected provider request: {request.method}")
    service = ReadinessService(tmp_path / "connections", transport=httpx.MockTransport(unexpected))
    host = SimpleNamespace(readiness=service)
    app = FastAPI()
    app.include_router(router(host))
    client = TestClient(app)
    yield client, host, app, tmp_path / "catalogue"
    client.close()

def test_complete_metadata_precedes_installation_and_provider_connection(catalogue):
    client, host, _app, data = catalogue
    response = client.get("/api/studio/meta?locale=en")
    assert response.status_code == 200, response.text
    value = response.json()
    assert set(value["categories"]) == {"rpg"}
    vocab = value["categories"]["rpg"]
    assert vocab["axes"] and vocab["outfit_axes"]
    assert vocab["age_options"] and vocab["piece_colors"]
    assert vocab["authoring"]["roster"]
    assert vocab["capabilities"]["motion"] is False
    assert vocab["capabilities"]["local_draft"] is False
    assert set(vocab["attributes"]) == {"schema_version", "card", "outfit", "scene"}
    assert vocab["default_aspect_ratio"] in vocab["aspect_ratios"]
    assert value["recipes"]["items"]
    assert value["recipes"]["default_id"] in {item["id"] for item in value["recipes"]["items"]}
    assert set(value["lanes"]) == {"writer", "render", "lab"}
    assert value["render_lane_owner"] == "app"
    assert len(value["intensity_rungs"]["rpg"]) == 4
    assert value["categories"]["rpg"]["brief_lines"]["lines"], "the dice on a set's brief reads this"
    assert value["crop_face_states"]
    assert value["providers"] == {"writer": "OpenRouter", "renderer": "comfy"}
    assert not data.exists()
    assert not host.readiness.store.data_root.exists()

def test_core_locale_inventory_direction_and_fallback(catalogue):
    client, _host, _app, _data = catalogue
    english = client.get("/api/studio/meta?locale=en").json()

    assert len(english["strings"]) == 1681
    assert {item["code"] for item in english["locales"]} == {"ar", "de", "en", "es", "fr", "hi", "ja", "pt", "ru", "zh-Hans"}
    for locale in english["locales"]:
        value = client.get("/api/studio/meta", params={"locale": locale["code"]}).json()
        assert set(value["strings"]) == set(english["strings"])
        assert value["dir"] == locale["dir"]
    assert client.get("/api/studio/meta?locale=ar").json()["dir"] == "rtl"
    french = client.get("/api/studio/meta?locale=fr").json()
    regional = client.get("/api/studio/meta?locale=fr-CA").json()
    assert regional["strings"] == french["strings"]
    assert client.get("/api/studio/meta?locale=unknown").json()["strings"] == english["strings"]

def test_writer_model_roster_is_disk_only_and_honest_offline(catalogue):
    client, host, _app, _data = catalogue
    assert client.get("/api/studio/writer-models").json()["items"] == []
    host.readiness.configure({"deepinfra_model": "deepseek/deepseek-v4.1-flash-1017", "deepinfra_api_key": "synthetic-private-key"})
    offline = client.get("/api/studio/writer-models")
    row = offline.json()["items"][0]
    assert row == {"id": "local:deepseek/deepseek-v4.1-flash-1017", "provider": "local", "model": "deepseek/deepseek-v4.1-flash-1017",
                   "production": True, "runnable": False, "why": "Reconnect OpenRouter in setup to verify this prompt model."}
    assert "synthetic-private-key" not in offline.text
    calls = []
    def reply(request):
        calls.append(str(request.url))
        assert request.method == "GET"
        if str(request.url) == ACCOUNT_URL:
            return httpx.Response(200, json={"data": {"limit_remaining": None, "usage": 0}})
        assert str(request.url) == MODEL_URL
        return httpx.Response(200, json={"data": [
            {"id": "deepseek/deepseek-v4.1-flash-1017", "architecture": {"output_modalities": ["text"]}},
            {"id": "openai/gpt-6-luna", "architecture": {"output_modalities": ["text"]}},
            {"id": "synthetic/second", "architecture": {"output_modalities": ["text"]}},
            {"id": "synthetic/image", "architecture": {"output_modalities": ["image"]}},
        ]})
    host.readiness.transport = httpx.MockTransport(reply)
    now = [10000.0]
    host.readiness.clock = lambda: now[0]
    host.readiness.check("writer")
    live = client.get("/api/studio/writer-models").json()["items"]
    assert len(live) == 2 and all(row["runnable"] for row in live)
    assert [(row["model"], row["production"]) for row in live] == [("deepseek/deepseek-v4.1-flash-1017", True), ("openai/gpt-6-luna", False)]
    assert len(calls) == 2
    now[0] += VERIFY_SECONDS + 1
    expired = client.get("/api/studio/writer-models").json()["items"]
    assert all(not row["runnable"] and row["why"] for row in expired)
    assert len(calls) == 2

def test_prompt_settings_preserve_full_detail_and_package_authored_rules(catalogue):
    client, _host, app, data = catalogue
    from server.studio_schema import install
    from engine.core.routes import prompts
    install(data / "catalog.db")
    app.include_router(prompts.router, prefix="/api/studio")
    response = client.get("/api/studio/prompts?genre=rpg")
    assert response.status_code == 200, response.text
    listing = response.json()
    assert len(listing["prompts"]) == 22 and "scene_novel" in {row["kind"] for row in listing["prompts"]}
    assert not {row["kind"] for row in listing["prompts"]} & {"motion_prompt", "motion_revise"}
    assert "look_design" in {row["kind"] for row in listing["prompts"]}
    assert listing["groups"] and listing["total_compiled_chars"] > 0
    assert listing["edited_count"] == 0
    assert {row["kind"]: row["superseded_by_pack"] for row in listing["prompts"]}["card_prompt"]
    path = "/api/studio/prompts/card_prompt?genre=rpg"
    original = client.get(path).json()
    assert original["genre"] == "rpg" and original["resolved_error"] == ""
    assert original["blocks"] and not any(block["editable"] for block in original["blocks"])
    assert original["sample"] is None and original["history"] == []
    saved = client.put(path, json={"body": "Synthetic generic instruction.", "note": "fixture"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["body"] == "Synthetic generic instruction."
    assert saved.json()["overridden"] is True
    assert saved.json()["resolved"] == original["resolved"]
    assert saved.json()["history"][0]["action"] == "save"
    restored = client.delete(path).json()
    assert restored["body"] == original["default_body"]
    assert restored["overridden"] is False
    assert restored["resolved"] == original["resolved"]
    assert {item["action"] for item in restored["history"]} == {"save", "restore"}
    assert client.put(path, json={"body": "Another generic instruction."}).status_code == 200
    assert client.post("/api/studio/prompts/restore-all", json={"note": "fixture"}).json() == {"restored": 1}
    assert client.get("/api/studio/prompts").status_code == 422
    assert client.get("/api/studio/prompts?genre=missing").status_code == 422
    assert client.get("/api/studio/prompts/missing?genre=rpg").status_code == 422

def test_locale_files_keep_the_public_key_inventory():
    tables = [json.loads(path.read_text()) for path in sorted((ROOT / "packages" / "locales").glob("*.json"))]
    assert len(tables) == 10
    assert all(set(table) == set(tables[0]) for table in tables)
    assert all(isinstance(value, str) for table in tables for value in table.values())

def test_the_story_dial_has_a_plain_name_and_one_line_per_step(catalogue):
    client, _host, _app, _data = catalogue
    english = client.get("/api/studio/meta?locale=en").json()["categories"]["rpg"]["ladder_words"]
    assert english["name"] == "HOW FAR IT GOES"
    assert set(english["hints"]) == {"1", "2", "3", "4"}
    assert english["hints"]["1"] == "The ready"
    french = client.get("/api/studio/meta?locale=fr").json()["categories"]["rpg"]["ladder_words"]
    assert french["name"] == "JUSQU'OÙ ÇA VA" and len(french["hints"]) == 4

def test_the_dataset_page_reaches_studio_in_the_readers_language(catalogue):
    client, _host, _app, _data = catalogue
    english = client.get("/api/studio/meta?locale=en").json()["categories"]["rpg"]["dataset"]
    french = client.get("/api/studio/meta?locale=fr").json()["categories"]["rpg"]["dataset"]
    assert english["tabs"] and english["tags"]
    assert [tab["id"] for tab in english["tabs"]] == [tab["id"] for tab in french["tabs"]]
    assert [tab["label"] for tab in english["tabs"]] != [tab["label"] for tab in french["tabs"]]

def test_the_rpg_pack_stays_as_it_was_qualified():
    import json
    from installer.local_comfy.contracts import build_lock
    release = json.loads((ROOT / "infra/runpod/release.json").read_text())
    assert build_lock(ROOT / "packages/rpg")["digest"] == release["requirements_digest"]