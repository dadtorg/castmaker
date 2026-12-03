""""""
from __future__ import annotations

import hashlib
import json
from unittest.mock import Mock

import pytest

from installer import checks, runtime
from server import setup_proof, studio_modules

def _bank():
    return json.loads((checks.ROOT / "packages/rpg/recipes.json").read_text())

def _fake_inventory(available):
    def inventory(self, nodes):
        return {"status": "ready", "message": "ok", "missing_nodes": [], "missing_models": [],
                "available_recipes": list(available), "unavailable_recipes": {}}
    return inventory

@pytest.fixture
def rendered(tmp_path, monkeypatch):
    """"""
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=checks.ROOT / "packages")
    from engine.rendering import durable, validate
    renderer = Mock()
    renderer.url = "http://127.0.0.1:8188"
    renderer.token = "test-token"
    renderer._ask.return_value = {}
    renderer.stats.return_value = {"devices": [{"name": "Test GPU"}]}
    monkeypatch.setattr(checks, "Renderer", lambda *args: renderer)
    monkeypatch.setattr(validate, "workflow_problems", lambda *args: [])
    outputs = [b"first-image-bytes"]
    requests = []

    def submit(url, workflow, **kwargs):
        requests.append((workflow, kwargs["operation_id"]))
        return [outputs.pop(0)], 1.0

    monkeypatch.setattr(durable, "submit_durable", submit)
    settings = {"FARM_DATA": str(tmp_path), "COMFY_URL": renderer.url}
    return settings, requests, outputs

def test_recipe_choice_falls_through_to_the_next_available_shortlist_entry(rendered, monkeypatch, tmp_path):
    """"""
    import shutil
    import engine
    settings, requests, _ = rendered
    packages = tmp_path / "packages-copy"
    shutil.copytree(checks.ROOT / "packages", packages)
    bank = json.loads((packages / "rpg/recipes.json").read_text())
    enabled = [row["id"] for row in bank["recipes"] if row.get("enabled", True)]
    assert len(enabled) >= 2, "expected at least two enabled recipes to build a two-entry shortlist"
    first, second = bank["catalog_shortlist"][0], next(one for one in enabled if one != bank["catalog_shortlist"][0])
    bank["catalog_shortlist"] = [first, second]
    (packages / "rpg/recipes.json").write_text(json.dumps(bank))
    engine.configure(data_dir=tmp_path, packages_dir=packages)
    monkeypatch.setattr(studio_modules.RPGModule, "renderer_inventory", _fake_inventory([second]))
    result = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert result["ok"], result["error"]
    assert result["recipe"] == second
    assert requests

def test_wide_map_applies_only_when_the_wide_variant_is_also_available(rendered, monkeypatch):
    settings, requests, _ = rendered
    bank = _bank()
    base = bank["catalog_shortlist"][0]
    wide = bank.get("wide_recipe", {}).get(base)
    assert wide, "expected the first shortlist style to have a wide variant"
    
    monkeypatch.setattr(studio_modules.RPGModule, "renderer_inventory", _fake_inventory([base]))
    result = setup_proof.render(settings, width=1360, height=1024, seed=1, timeout=30)
    assert result["ok"], result["error"]
    assert result["recipe"] == base

def test_wide_map_is_applied_when_the_wide_variant_is_available_too(rendered, monkeypatch):
    settings, requests, _ = rendered
    bank = _bank()
    base = bank["catalog_shortlist"][0]
    wide = bank.get("wide_recipe", {}).get(base)
    assert wide
    monkeypatch.setattr(studio_modules.RPGModule, "renderer_inventory", _fake_inventory([base, wide]))
    result = setup_proof.render(settings, width=1360, height=1024, seed=1, timeout=30)
    assert result["ok"], result["error"]
    assert result["recipe"] == wide

def test_no_available_style_is_a_named_refusal_never_a_render(rendered, monkeypatch):
    settings, requests, _ = rendered
    monkeypatch.setattr(studio_modules.RPGModule, "renderer_inventory", _fake_inventory([]))
    result = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert result["ok"] is False
    assert result["media_path"] == "" and result["gpu"] == "" and result["recipe"] == "" and result["seconds"] == 0
    assert result["error"]
    assert not requests

def test_unexpected_inventory_error_returns_the_documented_shape_not_a_raw_exception(rendered, monkeypatch):
    """"""
    settings, requests, _ = rendered
    def boom(self, nodes):
        raise ValueError("requirements.json is not valid JSON")
    monkeypatch.setattr(studio_modules.RPGModule, "renderer_inventory", boom)
    result = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert result["ok"] is False
    assert result["media_path"] == "" and result["gpu"] == "" and result["recipe"] == "" and result["seconds"] == 0
    assert result["error"]
    assert not requests

def test_a_retried_frame_with_different_bytes_gets_its_own_suffixed_file(rendered, monkeypatch):
    settings, requests, outputs = rendered
    bank = _bank()
    monkeypatch.setattr(studio_modules.RPGModule, "renderer_inventory",
                        _fake_inventory([bank["catalog_shortlist"][0]]))
    first = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert first["ok"], first["error"]
    outputs.append(b"a-different-second-render")
    second = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert second["ok"], second["error"]
    assert first["media_path"] != second["media_path"]
    suffix = hashlib.sha256(b"a-different-second-render").hexdigest()[:8]
    assert second["media_path"].endswith(f"-{suffix}.png")
    root = runtime.data_directory(settings)
    original = root / runtime.FRAMES / first["media_path"]
    assert original.read_bytes() == b"first-image-bytes", "the earlier saved frame must never be overwritten"

    outputs.append(b"first-image-bytes")
    third = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert third["ok"] and third["media_path"] == first["media_path"]
