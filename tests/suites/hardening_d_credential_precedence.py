""""""
from __future__ import annotations

import os

from installer import environment

def test_shadowed_detail_names_the_environment_layer(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("COMFY_URL=http://from-the-file:8188\n", encoding="utf-8")
    monkeypatch.setenv("COMFY_URL", "http://from-the-shell:8188")
    detail = environment.shadowed_detail(env_file=env_file)
    assert detail["COMFY_URL"] == [".env"]
    assert environment.shadowed(env_file=env_file) == ["COMFY_URL"]

def test_shadowed_detail_names_both_layers_when_neither_is_used(tmp_path, monkeypatch):
    """"""
    env_file = tmp_path / ".env"
    env_file.write_text("COMFY_URL=http://from-the-file:8188\n", encoding="utf-8")
    monkeypatch.setenv("COMFY_URL", "http://from-the-shell:8188")

    def resolves_to_the_store(*, env_file=None):

        return {**os.environ, "COMFY_URL": "http://from-the-private-store:8188"}

    monkeypatch.setattr(environment, "load", resolves_to_the_store)
    detail = environment.shadowed_detail(env_file=env_file)
    assert sorted(detail["COMFY_URL"]) == [".env", "environment"]

def test_a_shell_value_that_agrees_with_the_file_shadows_nothing(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("WRITER_MODEL=agreed\n", encoding="utf-8")
    monkeypatch.setenv("WRITER_MODEL", "agreed")
    assert environment.shadowed(env_file=env_file) == []

def test_neither_value_is_ever_returned_from_shadowed_detail(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("COMFY_URL=http://written-in-the-file:8188\n", encoding="utf-8")
    monkeypatch.setenv("COMFY_URL", "http://exported-in-the-shell:8188")
    detail = environment.shadowed_detail(env_file=env_file)
    dumped = repr(detail)
    assert "written-in" not in dumped and "exported-in" not in dumped
    assert detail == {"COMFY_URL": [".env"]}

def test_the_store_silently_overriding_a_stale_env_file_is_now_caught(tmp_path, monkeypatch):
    """"""
    env_file = tmp_path / ".env"
    env_file.write_text("RUNPOD_API_KEY=old-key\n", encoding="utf-8")
    monkeypatch.delenv("RUNPOD_API_KEY", raising=False)

    def resolves_to_the_store(*, env_file=None):
        return {**os.environ, "RUNPOD_API_KEY": ""}

    monkeypatch.setattr(environment, "load", resolves_to_the_store)
    detail = environment.shadowed_detail(env_file=env_file)
    assert detail == {"RUNPOD_API_KEY": [".env"]}
