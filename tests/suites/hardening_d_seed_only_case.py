""""""
from __future__ import annotations

import json

from farm import comfy_setup

def _manifest_with_one_seed(tmp_path, monkeypatch) -> str:
    """"""
    manifest = tmp_path / "install.json"
    manifest.write_text(json.dumps({"files": [
        {"path": "loras/Seeded-Style.safetensors", "seed": "Seeded-Style.safetensors", "url": None},
        {"path": "loras/public.safetensors", "url": "https://civitai.com/api/download/models/1?fileId=1"}]}))
    monkeypatch.setattr(comfy_setup, "_RPG_INSTALL_MANIFEST", manifest)
    return "Seeded-Style.safetensors"

def test_seed_only_lookup_matches_regardless_of_case(tmp_path, monkeypatch):
    filename = _manifest_with_one_seed(tmp_path, monkeypatch)
    assert comfy_setup._seed_only_filename(filename)
    assert comfy_setup._seed_only_filename(filename.swapcase())
    assert not comfy_setup._seed_only_filename("public.safetensors")

def test_seed_only_lookup_is_false_for_an_unrelated_filename():
    assert not comfy_setup._seed_only_filename("not-a-real-file.safetensors")
