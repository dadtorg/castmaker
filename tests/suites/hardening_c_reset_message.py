""""""
from __future__ import annotations

import pytest

from installer import environment
from server import routes

@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """"""
    monkeypatch.setenv("FARM_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(environment, "ENV_FILE", tmp_path / ".env")
    return tmp_path

def _did_text(result: dict) -> str:
    return " ".join(result["did"])

def test_says_private_settings_with_no_dotenv_value(isolated):
    routes._write_env({"RUNPOD_API_KEY": "secret-value"})
    result = routes.reset_stage("renderer", {"confirm": True})
    said = _did_text(result)
    assert "RUNPOD_API_KEY was cleared from Castmaker's private settings." in said
    assert ".env" not in said

def test_names_dotenv_only_when_it_still_holds_a_value(isolated):
    (isolated / ".env").write_text(
        "RUNPOD_API_KEY=old-key\n", encoding="utf-8")
    routes._write_env({"RUNPOD_API_KEY": "secret-value"})
    result = routes.reset_stage("renderer", {"confirm": True})
    said = _did_text(result)
    assert "RUNPOD_API_KEY was cleared from Castmaker's private settings." in said
    assert "RUNPOD_API_KEY still has a value in .env." in said
    assert "Castmaker does not use it while setup holds one" in said
    assert "remove it there too if it should be gone" in said

def test_never_claims_dotenv_itself_was_changed(isolated):
    (isolated / ".env").write_text("RUNPOD_API_KEY=stale\n", encoding="utf-8")
    routes._write_env({"RUNPOD_API_KEY": "secret"})
    result = routes.reset_stage("renderer", {"confirm": True})
    for line in result["did"]:
        assert "was cleared from .env" not in line
        assert "was cleared from Castmaker's private settings" in line or ".env" not in line

def test_an_empty_dotenv_value_is_not_reported_as_shadowing(isolated):
    """"""
    (isolated / ".env").write_text("RUNPOD_API_KEY=\n", encoding="utf-8")
    routes._write_env({"RUNPOD_API_KEY": "secret-value"})
    result = routes.reset_stage("renderer", {"confirm": True})
    said = _did_text(result)
    assert "RUNPOD_API_KEY was cleared from Castmaker's private settings." in said
    assert ".env" not in said

def test_nothing_set_says_so_plainly(isolated):
    result = routes.reset_stage("renderer", {"confirm": True})
    assert result["did"] == [
        "Nothing on the renderer stage was set, so nothing was undone."]
