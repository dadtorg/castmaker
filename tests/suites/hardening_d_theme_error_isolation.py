""""""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from installer import checks
from installer.themes import ThemeError
from server import theme_readiness
from server.studio_host import StudioHost

@pytest.fixture(autouse=True)
def _engine(tmp_path):

    import engine
    engine.configure(data_dir=tmp_path, packages_dir=checks.ROOT / "packages")

def _host(rpg_result: dict) -> StudioHost:
    host = object.__new__(StudioHost)
    host.module = SimpleNamespace(renderer_inventory=lambda nodes: dict(rpg_result))
    host.readiness = SimpleNamespace(store=SimpleNamespace(data_root=Path("/unused")))
    return host

def test_a_broken_theme_registry_is_reported_separately_from_a_ready_rpg(monkeypatch):
    import engine.rendering.requirements as rpg_requirements
    monkeypatch.setattr(rpg_requirements, "rpg_problems", lambda nodes: [])
    rpg_result = {"digest": "d", "status": "ready", "message": "RPG is fine.",
                  "missing_nodes": [], "missing_models": [], "available_recipes": ["a"], "unavailable_recipes": {}}
    host = _host(rpg_result)

    def broken(data_root, nodes):
        raise ThemeError("The installed theme registry needs repair")

    monkeypatch.setattr(theme_readiness, "inventory", broken)
    result = host.inventory({})
    assert result["status"] == "ready"
    assert result["message"] == "RPG is fine."
    assert result["themes_issue"] == "The installed theme registry needs repair"
    assert "themes" not in result

def test_a_broken_theme_registry_does_not_hide_an_rpg_problem_either(monkeypatch):
    rpg_result = {"digest": "d", "status": "needs_attention", "message": "RPG needs a missing base model.",
                  "missing_nodes": [], "missing_models": ["base.safetensors"], "available_recipes": [],
                  "unavailable_recipes": {}}
    host = _host(rpg_result)

    def broken(data_root, nodes):
        raise ThemeError("A theme release is corrupted")

    monkeypatch.setattr(theme_readiness, "inventory", broken)
    result = host.inventory({})
    assert result["status"] == "needs_attention"
    assert result["message"] == "RPG needs a missing base model."
    assert result["themes_issue"] == "A theme release is corrupted"

def test_a_healthy_theme_registry_still_reports_normally(monkeypatch):
    import engine.rendering.requirements as rpg_requirements
    monkeypatch.setattr(rpg_requirements, "rpg_problems", lambda nodes: [])
    rpg_result = {"digest": "d", "status": "ready", "message": "ok",
                  "missing_nodes": [], "missing_models": [], "available_recipes": ["a"], "unavailable_recipes": {}}
    host = _host(rpg_result)
    monkeypatch.setattr(theme_readiness, "inventory", lambda data_root, nodes: {"addon": {"status": "ready"}})
    result = host.inventory({})
    assert result["themes"] == {"addon": {"status": "ready"}}
    assert "themes_issue" not in result
