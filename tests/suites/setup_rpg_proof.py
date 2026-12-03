""""""
import json
from pathlib import Path
from unittest.mock import Mock

from installer import checks
from installer.managed import models
from server import setup_proof

def test_inventory_requires_rpg_assets_not_old_slots(tmp_path):
    requirements = json.loads((checks.ROOT / "packages/rpg/requirements.json").read_text())
    nodes = {name: {"input": {"required": {}}} for name in requirements["nodes"]}
    for kind, inputs in requirements["models"].items():
        nodes[kind]["input"]["required"] = {key: [names] for key, names in inputs.items()}
    renderer = Mock()
    renderer._ask.return_value = nodes
    assert checks.check_rpg_adapters({"FARM_DATA": str(tmp_path)}, renderer).status == checks.PASS
    nodes["LoraLoaderModelOnly"]["input"]["required"]["lora_name"] = [[]]
    result = checks.check_rpg_adapters({"FARM_DATA": str(tmp_path)}, renderer)
    assert result.status == checks.FAIL

    recipes = json.loads((checks.ROOT / "packages/rpg/recipes.json").read_text())
    style = next(r for r in recipes["recipes"] if r.get("enabled", True))
    assert any((entry[0] if isinstance(entry, list) else entry) in result.summary for entry in style["loras"])

def test_first_frame_uses_actual_theme_workflow_and_stable_operation(tmp_path, monkeypatch):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=checks.ROOT / "packages")
    from engine.rendering import durable, validate

    requirements = json.loads((checks.ROOT / "packages/rpg/requirements.json").read_text())
    nodes = {name: {"input": {"required": {}}} for name in requirements["nodes"]}
    for kind, inputs in requirements["models"].items():
        nodes[kind]["input"]["required"] = {key: [names] for key, names in inputs.items()}
    renderer = Mock()
    renderer.url = "http://127.0.0.1:8188"
    renderer.token = "test-token"
    renderer._ask.return_value = nodes
    renderer.stats.return_value = {"devices": [{"name": "Test GPU"}]}
    monkeypatch.setattr(checks, "Renderer", lambda *args: renderer)
    monkeypatch.setattr(validate, "workflow_problems", lambda *args: [])
    requests = []
    def submit(url, workflow, **kwargs):
        requests.append((workflow, kwargs["operation_id"]))
        return [b"synthetic-final-image"], 1.0
    monkeypatch.setattr(durable, "submit_durable", submit)
    settings = {"FARM_DATA": str(tmp_path), "COMFY_URL": renderer.url}
    first = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    second = setup_proof.render(settings, width=1024, height=1360, seed=1, timeout=30)
    assert first["ok"] and first["media_path"] == second["media_path"]
    assert requests[0] == requests[1]
    assert requests[0][0] == models.workflow_for("rpg", width=1024, height=1360, seed=1, recipe=first["recipe"])
    assert first["recipe"] != "realism-v1"
