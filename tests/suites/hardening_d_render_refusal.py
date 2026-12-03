""""""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from server.studio_host import LiveRenderer

def _host(unavailable: dict) -> SimpleNamespace:
    return SimpleNamespace(
        verified_configuration=lambda: {"comfy_url": "http://renderer.test", "comfy_token": "", "revision": 1},
        record_renderer_files=lambda: None,
        readiness=SimpleNamespace(snapshot=lambda: {"module": {"unavailable_recipes": unavailable}}))

class _NeverReached:
    def __init__(self, **kwargs):
        pass

    async def render(self, *args):
        raise AssertionError("An unavailable style must never reach the renderer")

@pytest.mark.parametrize("recipe_id", ["signature-style", "rpg/signature-style"])
def test_an_unavailable_style_is_refused_by_name_in_either_id_form(monkeypatch, recipe_id):
    from engine.core.providers import comfy
    monkeypatch.setattr(comfy, "ComfyRenderer", _NeverReached)
    host = _host({"signature-style": ["style-adapter.safetensors"]})
    renderer = LiveRenderer(host)
    with pytest.raises(RuntimeError, match="style-adapter.safetensors"):
        asyncio.run(renderer.render("a prompt", "", {"comfy_recipe_id": recipe_id}, 1))

def test_the_refusal_names_every_missing_file(monkeypatch):
    from engine.core.providers import comfy
    monkeypatch.setattr(comfy, "ComfyRenderer", _NeverReached)
    host = _host({"signature-style": ["a.safetensors", "b.safetensors"]})
    renderer = LiveRenderer(host)
    with pytest.raises(RuntimeError) as caught:
        asyncio.run(renderer.render("a prompt", "", {"comfy_recipe_id": "signature-style"}, 1))
    assert "a.safetensors" in str(caught.value) and "b.safetensors" in str(caught.value)

def test_an_available_style_still_reaches_the_renderer(monkeypatch):
    from engine.core.providers import comfy
    submitted = []

    class Provider:
        def __init__(self, **kwargs):
            pass

        async def render(self, *args):
            submitted.append(args)
            return "fixture-result"

    monkeypatch.setattr(comfy, "ComfyRenderer", Provider)
    host = _host({"some-other-style": ["irrelevant.safetensors"]})
    renderer = LiveRenderer(host)
    result = asyncio.run(renderer.render("a prompt", "", {"comfy_recipe_id": "signature-style"}, 1))
    assert result == "fixture-result"
    assert submitted

def test_a_non_rpg_recipe_is_never_checked_against_rpg_availability(monkeypatch):
    """"""
    from engine.core.providers import comfy

    class Reached:
        def __init__(self, **kwargs):
            pass

        async def render(self, *args):
            return "reached-the-other-themes-renderer"

    monkeypatch.setattr(comfy, "ComfyRenderer", Reached)
    calls = []
    host = SimpleNamespace(
        verified_configuration=lambda: {"comfy_url": "http://renderer.test", "comfy_token": "", "revision": 1},
        verify_theme=lambda identifier, revision: calls.append((identifier, revision)),
        record_renderer_files=lambda: None,
        readiness=SimpleNamespace(snapshot=lambda: pytest.fail("must not consult RPG readiness for another theme")))
    renderer = LiveRenderer(host)
    result = asyncio.run(renderer.render("a prompt", "", {"comfy_recipe_id": "addon/portrait"}, 1))
    assert result == "reached-the-other-themes-renderer"
    assert calls == [("addon", 1)]
