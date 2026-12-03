""""""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

from installer import checks
from server.readiness import ReadinessService
from server.studio_modules import RPGModule

def _requirements() -> dict:
    return json.loads((checks.ROOT / "packages/rpg/requirements.json").read_text())

def _recipes() -> dict:
    return json.loads((checks.ROOT / "packages/rpg/recipes.json").read_text())

def _install() -> dict:
    return json.loads((checks.ROOT / "packages/rpg/install.json").read_text())

def _seed_only_file() -> str:
    """"""
    files = [f for f in _install()["files"] if f.get("seed") and not f.get("url") and not f.get("mirrors")]
    assert len(files) == 1, "expected exactly one seed-only file in packages/rpg/install.json"
    return files[0]["path"].rsplit("/", 1)[-1]

def _lora_names(recipe: dict) -> set[str]:
    return {entry[0] if isinstance(entry, list) else entry for entry in recipe.get("loras", [])}

def _recipes_needing(filename: str) -> set[str]:
    return {r["id"] for r in _recipes()["recipes"] if r.get("enabled") and filename in _lora_names(r)}

def _enabled_recipe_ids() -> set[str]:
    return {r["id"] for r in _recipes()["recipes"] if r.get("enabled")}

def _nodes_from_requirements() -> dict:
    """"""
    requirements = _requirements()
    nodes = {name: {"input": {"required": {}}} for name in requirements["nodes"]}
    for kind, inputs in requirements["models"].items():
        nodes[kind]["input"]["required"] = {key: [names] for key, names in inputs.items()}
    return nodes

def _drop_lora(nodes: dict, *names: str) -> None:
    present = nodes["LoraLoaderModelOnly"]["input"]["required"]["lora_name"][0]
    nodes["LoraLoaderModelOnly"]["input"]["required"]["lora_name"] = [
        [name for name in present if name not in names]]

@pytest.fixture
def module(tmp_path):
    service = ReadinessService(tmp_path / "data")
    return RPGModule(service, checks.ROOT / "packages" / "rpg", lambda: None)

def test_seed_lora_missing_is_ready_with_its_styles_unavailable(tmp_path):
    """"""
    module = _stub_package(tmp_path, recipes=[
        {"id": "public-style", "enabled": True, "loras": [["public.safetensors", 0.8]]},
        {"id": "seeded-style", "enabled": True, "loras": [["seeded.safetensors", 0.8]]}],
        loras=["public.safetensors", "seeded.safetensors"],
        install=[{"path": "loras/seeded.safetensors", "seed": "seeded.safetensors", "url": None}])
    nodes = {"Checkpoint": {"input": {"required": {"ckpt_name": [["base.safetensors"]]}}},
             "LoraLoaderModelOnly": {"input": {"required": {"lora_name": [["public.safetensors"]]}}}}
    result = module.renderer_inventory(nodes)
    assert result["status"] == "ready", result["message"]
    assert result["available_recipes"] == ["public-style"]
    assert result["unavailable_recipes"] == {"seeded-style": ["seeded.safetensors"]}
    assert "seeded-style" in result["message"] and "seeded.safetensors" in result["message"]
    assert "ships only with the rented renderer" in result["message"]

def _style_adapter() -> str:
    """"""
    first = next(r for r in _recipes()["recipes"] if r.get("enabled"))
    return sorted(_lora_names(first))[0]

def test_the_shipped_pack_follows_the_per_style_rule(module):
    """"""
    nodes = _nodes_from_requirements()
    complete = module.renderer_inventory(nodes)
    assert complete["status"] == "ready", complete["message"]
    assert set(complete["available_recipes"]) == _enabled_recipe_ids()
    adapter = _style_adapter()
    blocked = _recipes_needing(adapter)
    _drop_lora(nodes, adapter)
    result = module.renderer_inventory(nodes)
    survivors = _enabled_recipe_ids() - blocked
    assert set(result["available_recipes"]) == survivors
    for recipe_id in blocked:
        assert adapter in result["unavailable_recipes"][recipe_id]
    assert result["status"] == ("ready" if survivors else "needs_attention"), result["message"]
    assert adapter in result["message"]

def test_a_base_model_missing_is_not_ready(module):
    requirements = _requirements()
    vae_files = set(requirements["models"]["VAELoader"]["vae_name"])
    nodes = _nodes_from_requirements()
    nodes["VAELoader"]["input"]["required"]["vae_name"] = [[]]
    result = module.renderer_inventory(nodes)
    assert result["status"] == "needs_attention"
    assert vae_files <= set(result["missing_models"])

    assert set(result["available_recipes"]) == _enabled_recipe_ids()

def test_every_lora_missing_leaves_no_style_available(module):
    nodes = _nodes_from_requirements()
    nodes["LoraLoaderModelOnly"]["input"]["required"]["lora_name"] = [[]]
    result = module.renderer_inventory(nodes)
    assert result["status"] == "needs_attention"
    assert not result["missing_nodes"] and not result["missing_models"]
    assert result["available_recipes"] == []
    assert set(result["unavailable_recipes"]) == _enabled_recipe_ids()

def test_check_rpg_adapters_follows_the_same_rule_and_names_the_style(tmp_path):
    adapter = _style_adapter()
    blocked = _recipes_needing(adapter)
    survivors = _enabled_recipe_ids() - blocked
    nodes = _nodes_from_requirements()
    _drop_lora(nodes, adapter)
    renderer = Mock()
    renderer._ask.return_value = nodes
    result = checks.check_rpg_adapters({"FARM_DATA": str(tmp_path)}, renderer)
    assert result.status == (checks.PASS if survivors else checks.FAIL)
    assert any(recipe_id in result.summary for recipe_id in blocked)

def test_describe_unavailable_uses_plural_verb_for_more_than_one_missing_file():
    """"""
    unavailable = {"styleA": ["a.safetensors", "b.safetensors"]}
    seed_only = frozenset({"a.safetensors", "b.safetensors"})
    message = RPGModule._describe_unavailable(unavailable, seed_only)
    assert "which ship only with the rented renderer" in message
    assert "ships only" not in message

def test_describe_unavailable_keeps_singular_verb_for_one_missing_file():
    unavailable = {"styleA": ["a.safetensors"]}
    seed_only = frozenset({"a.safetensors"})
    message = RPGModule._describe_unavailable(unavailable, seed_only)
    assert "which ships only with the rented renderer" in message
    assert "which ship only" not in message

def _stub_package(tmp_path, *, recipes: list[dict], loras: list[str] | None = None,
                  install: list[dict] | None = None) -> "RPGModule":
    """"""
    package = tmp_path / "package"
    package.mkdir()
    for name in ("genre", "compiler", "authoring"):
        (package / f"{name}.json").write_text("{}")
    requirements = {"nodes": ["Checkpoint", "LoraLoaderModelOnly"],
                    "models": {"Checkpoint": {"ckpt_name": ["base.safetensors"]},
                               "LoraLoaderModelOnly": {"lora_name": loras or []}}}
    (package / "requirements.json").write_text(json.dumps(requirements))
    (package / "recipes.json").write_text(json.dumps({"recipes": recipes}))
    (package / "install.json").write_text(json.dumps({"files": install or []}))
    service = ReadinessService(tmp_path / "data")
    return RPGModule(service, package, lambda: None)

def test_message_names_disabled_styles_instead_of_trailing_off_empty(tmp_path):
    """"""
    module = _stub_package(tmp_path, recipes=[
        {"id": "disabled-one", "enabled": False, "loras": [["x.safetensors"]]}])
    nodes = {"Checkpoint": {"input": {"required": {"ckpt_name": [["base.safetensors"]]}}},
             "LoraLoaderModelOnly": {"input": {"required": {"lora_name": [["x.safetensors"]]}}}}
    result = module.renderer_inventory(nodes)
    assert result["status"] == "needs_attention"
    assert result["available_recipes"] == []
    assert result["unavailable_recipes"] == {}
    assert result["message"] == "None of RPG's styles are enabled."
