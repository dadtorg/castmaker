"""The opt-in finishing blocks `seedvr2` and `model_upscale`, and the photo finish a recipe names.

Absent, a recipe's graph gains no node; present, the block's own node ids appear and the frame keeps the
render canvas (model_upscale) or grows by `by` (seedvr2); a malformed block fails loudly. The finish adds
no node: it runs on the CPU where the frame arrives, keeps the frame's size and repeats for a seed.
"""
from __future__ import annotations

import copy
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from engine.rendering import PipelineError, build_workflow, get_recipe

RECIPES = json.loads((Path(__file__).resolve().parents[2] / "packages/rpg/recipes.json").read_text())["recipes"]


def _base() -> dict:
    return copy.deepcopy(get_recipe(RECIPES, "rpgv7.3"))


def _wf(recipe: dict) -> dict:
    return build_workflow("a test", recipe=recipe, width=1184, height=2112)


def test_absent_blocks_add_no_node():
    assert not {key for key in _wf(_base()) if key.startswith(("60", "61"))}


def test_model_upscale_goes_back_to_the_canvas():
    recipe = _base(); recipe["model_upscale"] = {"model": "upscaler.safetensors", "sharpen": 0.5}
    wf = _wf(recipe)
    assert wf["610"]["inputs"]["model_name"] == "upscaler.safetensors"
    assert (wf["612"]["inputs"]["width"], wf["612"]["inputs"]["height"]) == (1184, 2112)
    assert wf["9"]["inputs"]["images"] == ["613", 0]


def test_model_upscale_without_sharpen_ends_on_the_scale():
    recipe = _base(); recipe["model_upscale"] = {"model": "x.safetensors", "sharpen": 0}
    wf = _wf(recipe)
    assert "613" not in wf and wf["9"]["inputs"]["images"] == ["612", 0]


def test_seedvr2_block_is_wired():
    recipe = _base(); recipe["seedvr2"] = {"model": "m.safetensors", "vae": "v.safetensors", "by": 1.5, "color": "lab"}
    wf = _wf(recipe)
    assert wf["600"]["inputs"]["scale_by"] == 1.5 and wf["9"]["inputs"]["images"] == ["608", 0]


@pytest.mark.parametrize("key,block", [
    ("model_upscale", {"model": "x.safetensors"}),
    ("model_upscale", {"model": "x.safetensors", "sharpen": 3}),
    ("seedvr2", {"model": "m", "vae": "v", "by": 9, "color": "lab"}),
    ("seedvr2", {"model": "m", "vae": "v", "by": 1.5, "color": "teal"}),
])
def test_a_malformed_block_fails_loudly(key, block):
    recipe = _base(); recipe[key] = block
    with pytest.raises(PipelineError):
        _wf(recipe)


def test_finish_key_is_validated_and_adds_no_node():
    recipe = _base(); recipe["finish"] = "finc-v1"
    assert _wf(recipe) == _wf(_base())
    recipe["finish"] = "nope"
    with pytest.raises(PipelineError):
        _wf(recipe)


def test_finc_v1_keeps_size_and_is_deterministic():
    from engine.rendering import finish
    source = io.BytesIO()
    Image.new("RGB", (64, 96), (180, 120, 90)).save(source, format="PNG")
    a = finish.apply(source.getvalue(), "finc-v1", 7)
    b = finish.apply(source.getvalue(), "finc-v1", 7)
    c = finish.apply(source.getvalue(), "finc-v1", 8)
    assert a == b and a != c
    assert Image.open(io.BytesIO(a)).size == (64, 96)
    with pytest.raises(finish.FinishError):
        finish.apply(source.getvalue(), "nope", 7)
