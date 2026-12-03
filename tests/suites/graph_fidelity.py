""""""
from __future__ import annotations

import json

import pytest

from farm import graph, recipes

FILLINGS = {"subject": "a-tuned-subject.safetensors",
            "style": "a-tuned-style.safetensors"}

DIGEST = "d3b07384d113edec49eaa6238ad5ff00" * 2

GOLDENS: dict = json.loads(r"""
{
  "realism-v1": {
    "cfg_override": null,
    "height": 1360,
    "negative": "",
    "prompt": "a lighthouse keeper at dusk",
    "recipe": "realism-v1",
    "seed": 7,
    "width": 1024,
    "workflow": {
      "1": {
        "class_type": "UNETLoader",
        "inputs": {
          "unet_name": "krea2_turbo_fp8_scaled.safetensors",
          "weight_dtype": "default"
        }
      },
      "100": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-subject.safetensors",
          "model": [
            "1",
            0
          ],
          "strength_model": 0.6
        }
      },
      "101": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_a.safetensors",
          "model": [
            "100",
            0
          ],
          "strength_model": 0.7
        }
      },
      "102": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_b.safetensors",
          "model": [
            "101",
            0
          ],
          "strength_model": 0.8
        }
      },
      "103": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-style.safetensors",
          "model": [
            "102",
            0
          ],
          "strength_model": 0.8
        }
      },
      "2": {
        "class_type": "CLIPLoader",
        "inputs": {
          "clip_name": "qwen3vl_4b_fp8_scaled.safetensors",
          "device": "default",
          "type": "krea2"
        }
      },
      "3": {
        "class_type": "VAELoader",
        "inputs": {
          "vae_name": "qwen_image_vae.safetensors"
        }
      },
      "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "a lighthouse keeper at dusk"
        }
      },
      "5": {
        "class_type": "ConditioningZeroOut",
        "inputs": {
          "conditioning": [
            "4",
            0
          ]
        }
      },
      "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {
          "batch_size": 1,
          "height": 1360,
          "width": 1024
        }
      },
      "7": {
        "class_type": "KSampler",
        "inputs": {
          "cfg": 1.0,
          "denoise": 1.0,
          "latent_image": [
            "6",
            0
          ],
          "model": [
            "103",
            0
          ],
          "negative": [
            "5",
            0
          ],
          "positive": [
            "4",
            0
          ],
          "sampler_name": "euler",
          "scheduler": "simple",
          "seed": 7,
          "steps": 12
        }
      },
      "8": {
        "class_type": "VAEDecode",
        "inputs": {
          "samples": [
            "7",
            0
          ],
          "vae": [
            "3",
            0
          ]
        }
      },
      "9": {
        "class_type": "SaveImageWebsocket",
        "inputs": {
          "images": [
            "8",
            0
          ]
        }
      }
    }
  },
  "realism-v1@cfg3.5": {
    "cfg_override": 3.5,
    "height": 1360,
    "negative": "blurry, extra fingers",
    "prompt": "a lighthouse keeper at dusk",
    "recipe": "realism-v1",
    "seed": 7,
    "width": 1024,
    "workflow": {
      "1": {
        "class_type": "UNETLoader",
        "inputs": {
          "unet_name": "krea2_turbo_fp8_scaled.safetensors",
          "weight_dtype": "default"
        }
      },
      "100": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-subject.safetensors",
          "model": [
            "1",
            0
          ],
          "strength_model": 0.6
        }
      },
      "101": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_a.safetensors",
          "model": [
            "100",
            0
          ],
          "strength_model": 0.7
        }
      },
      "102": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_b.safetensors",
          "model": [
            "101",
            0
          ],
          "strength_model": 0.8
        }
      },
      "103": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-style.safetensors",
          "model": [
            "102",
            0
          ],
          "strength_model": 0.8
        }
      },
      "2": {
        "class_type": "CLIPLoader",
        "inputs": {
          "clip_name": "qwen3vl_4b_fp8_scaled.safetensors",
          "device": "default",
          "type": "krea2"
        }
      },
      "3": {
        "class_type": "VAELoader",
        "inputs": {
          "vae_name": "qwen_image_vae.safetensors"
        }
      },
      "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "a lighthouse keeper at dusk"
        }
      },
      "5": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "blurry, extra fingers"
        }
      },
      "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {
          "batch_size": 1,
          "height": 1360,
          "width": 1024
        }
      },
      "7": {
        "class_type": "KSampler",
        "inputs": {
          "cfg": 3.5,
          "denoise": 1.0,
          "latent_image": [
            "6",
            0
          ],
          "model": [
            "103",
            0
          ],
          "negative": [
            "5",
            0
          ],
          "positive": [
            "4",
            0
          ],
          "sampler_name": "euler",
          "scheduler": "simple",
          "seed": 7,
          "steps": 12
        }
      },
      "8": {
        "class_type": "VAEDecode",
        "inputs": {
          "samples": [
            "7",
            0
          ],
          "vae": [
            "3",
            0
          ]
        }
      },
      "9": {
        "class_type": "SaveImageWebsocket",
        "inputs": {
          "images": [
            "8",
            0
          ]
        }
      }
    }
  },
  "rpg-hero": {
    "cfg_override": null,
    "height": 1216,
    "negative": "",
    "prompt": "a knight in a burnt field",
    "recipe": "rpg-hero",
    "seed": 3,
    "width": 832,
    "workflow": {
      "1": {
        "class_type": "UNETLoader",
        "inputs": {
          "unet_name": "krea2_turbo_fp8_scaled.safetensors",
          "weight_dtype": "default"
        }
      },
      "100": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_a.safetensors",
          "model": [
            "1",
            0
          ],
          "strength_model": 0.7
        }
      },
      "101": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_b.safetensors",
          "model": [
            "100",
            0
          ],
          "strength_model": 0.8
        }
      },
      "102": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "DarkestDnDKrea2Raw.safetensors",
          "model": [
            "101",
            0
          ],
          "strength_model": 0.6
        }
      },
      "103": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-style.safetensors",
          "model": [
            "102",
            0
          ],
          "strength_model": 0.8
        }
      },
      "2": {
        "class_type": "CLIPLoader",
        "inputs": {
          "clip_name": "qwen3vl_4b_fp8_scaled.safetensors",
          "device": "default",
          "type": "krea2"
        }
      },
      "3": {
        "class_type": "VAELoader",
        "inputs": {
          "vae_name": "qwen_image_vae.safetensors"
        }
      },
      "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "a knight in a burnt field"
        }
      },
      "5": {
        "class_type": "ConditioningZeroOut",
        "inputs": {
          "conditioning": [
            "4",
            0
          ]
        }
      },
      "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {
          "batch_size": 1,
          "height": 1216,
          "width": 832
        }
      },
      "7": {
        "class_type": "KSampler",
        "inputs": {
          "cfg": 1.0,
          "denoise": 1.0,
          "latent_image": [
            "6",
            0
          ],
          "model": [
            "103",
            0
          ],
          "negative": [
            "5",
            0
          ],
          "positive": [
            "4",
            0
          ],
          "sampler_name": "euler",
          "scheduler": "simple",
          "seed": 3,
          "steps": 12
        }
      },
      "8": {
        "class_type": "VAEDecode",
        "inputs": {
          "samples": [
            "7",
            0
          ],
          "vae": [
            "3",
            0
          ]
        }
      },
      "9": {
        "class_type": "SaveImageWebsocket",
        "inputs": {
          "images": [
            "8",
            0
          ]
        }
      }
    }
  },
  "rpg-hero-grim": {
    "cfg_override": null,
    "height": 1216,
    "negative": "",
    "prompt": "a ruined chapel in fog",
    "recipe": "rpg-hero-grim",
    "seed": 12345,
    "width": 832,
    "workflow": {
      "1": {
        "class_type": "UNETLoader",
        "inputs": {
          "unet_name": "krea2_turbo_fp8_scaled.safetensors",
          "weight_dtype": "default"
        }
      },
      "100": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_a.safetensors",
          "model": [
            "1",
            0
          ],
          "strength_model": 0.7
        }
      },
      "101": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "realism_b.safetensors",
          "model": [
            "100",
            0
          ],
          "strength_model": 0.8
        }
      },
      "102": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "DarkestDnDKrea2Raw.safetensors",
          "model": [
            "101",
            0
          ],
          "strength_model": 0.8
        }
      },
      "103": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-style.safetensors",
          "model": [
            "102",
            0
          ],
          "strength_model": 0.8
        }
      },
      "2": {
        "class_type": "CLIPLoader",
        "inputs": {
          "clip_name": "qwen3vl_4b_fp8_scaled.safetensors",
          "device": "default",
          "type": "krea2"
        }
      },
      "3": {
        "class_type": "VAELoader",
        "inputs": {
          "vae_name": "qwen_image_vae.safetensors"
        }
      },
      "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "a ruined chapel in fog"
        }
      },
      "5": {
        "class_type": "ConditioningZeroOut",
        "inputs": {
          "conditioning": [
            "4",
            0
          ]
        }
      },
      "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {
          "batch_size": 1,
          "height": 1216,
          "width": 832
        }
      },
      "7": {
        "class_type": "KSampler",
        "inputs": {
          "cfg": 1.0,
          "denoise": 1.0,
          "latent_image": [
            "6",
            0
          ],
          "model": [
            "103",
            0
          ],
          "negative": [
            "5",
            0
          ],
          "positive": [
            "4",
            0
          ],
          "sampler_name": "euler",
          "scheduler": "simple",
          "seed": 12345,
          "steps": 12
        }
      },
      "8": {
        "class_type": "VAEDecode",
        "inputs": {
          "samples": [
            "7",
            0
          ],
          "vae": [
            "3",
            0
          ]
        }
      },
      "9": {
        "class_type": "SaveImageWebsocket",
        "inputs": {
          "images": [
            "8",
            0
          ]
        }
      }
    }
  },
  "rpg-painted": {
    "cfg_override": null,
    "height": 512,
    "negative": "",
    "prompt": "a heron on a wet rock",
    "recipe": "rpg-painted",
    "seed": 0,
    "width": 512,
    "workflow": {
      "1": {
        "class_type": "UNETLoader",
        "inputs": {
          "unet_name": "krea2_turbo_fp8_scaled.safetensors",
          "weight_dtype": "default"
        }
      },
      "100": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "DarkestDnDKrea2Raw.safetensors",
          "model": [
            "1",
            0
          ],
          "strength_model": 0.8
        }
      },
      "2": {
        "class_type": "CLIPLoader",
        "inputs": {
          "clip_name": "qwen3vl_4b_fp8_scaled.safetensors",
          "device": "default",
          "type": "krea2"
        }
      },
      "3": {
        "class_type": "VAELoader",
        "inputs": {
          "vae_name": "qwen_image_vae.safetensors"
        }
      },
      "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "a heron on a wet rock"
        }
      },
      "5": {
        "class_type": "ConditioningZeroOut",
        "inputs": {
          "conditioning": [
            "4",
            0
          ]
        }
      },
      "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {
          "batch_size": 1,
          "height": 512,
          "width": 512
        }
      },
      "7": {
        "class_type": "KSampler",
        "inputs": {
          "cfg": 1.0,
          "denoise": 1.0,
          "latent_image": [
            "6",
            0
          ],
          "model": [
            "100",
            0
          ],
          "negative": [
            "5",
            0
          ],
          "positive": [
            "4",
            0
          ],
          "sampler_name": "euler",
          "scheduler": "simple",
          "seed": 0,
          "steps": 12
        }
      },
      "8": {
        "class_type": "VAEDecode",
        "inputs": {
          "samples": [
            "7",
            0
          ],
          "vae": [
            "3",
            0
          ]
        }
      },
      "9": {
        "class_type": "SaveImageWebsocket",
        "inputs": {
          "images": [
            "8",
            0
          ]
        }
      }
    }
  },
  "rpg-portrait": {
    "cfg_override": null,
    "height": 1024,
    "negative": "",
    "prompt": "an old cartographer",
    "recipe": "rpg-portrait",
    "seed": 99,
    "width": 768,
    "workflow": {
      "1": {
        "class_type": "UNETLoader",
        "inputs": {
          "unet_name": "krea2_turbo_fp8_scaled.safetensors",
          "weight_dtype": "default"
        }
      },
      "100": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "krea2_darkbrush.safetensors",
          "model": [
            "1",
            0
          ],
          "strength_model": 0.8
        }
      },
      "101": {
        "class_type": "LoraLoaderModelOnly",
        "inputs": {
          "lora_name": "a-tuned-style.safetensors",
          "model": [
            "100",
            0
          ],
          "strength_model": 0.3
        }
      },
      "2": {
        "class_type": "CLIPLoader",
        "inputs": {
          "clip_name": "qwen3vl_4b_fp8_scaled.safetensors",
          "device": "default",
          "type": "krea2"
        }
      },
      "3": {
        "class_type": "VAELoader",
        "inputs": {
          "vae_name": "qwen_image_vae.safetensors"
        }
      },
      "4": {
        "class_type": "CLIPTextEncode",
        "inputs": {
          "clip": [
            "2",
            0
          ],
          "text": "an old cartographer"
        }
      },
      "5": {
        "class_type": "ConditioningZeroOut",
        "inputs": {
          "conditioning": [
            "4",
            0
          ]
        }
      },
      "6": {
        "class_type": "EmptyLatentImage",
        "inputs": {
          "batch_size": 1,
          "height": 1024,
          "width": 768
        }
      },
      "7": {
        "class_type": "KSampler",
        "inputs": {
          "cfg": 1.0,
          "denoise": 1.0,
          "latent_image": [
            "6",
            0
          ],
          "model": [
            "101",
            0
          ],
          "negative": [
            "5",
            0
          ],
          "positive": [
            "4",
            0
          ],
          "sampler_name": "euler",
          "scheduler": "simple",
          "seed": 99,
          "steps": 12
        }
      },
      "8": {
        "class_type": "VAEDecode",
        "inputs": {
          "samples": [
            "7",
            0
          ],
          "vae": [
            "3",
            0
          ]
        }
      },
      "9": {
        "class_type": "SaveImageWebsocket",
        "inputs": {
          "images": [
            "8",
            0
          ]
        }
      }
    }
  }
}
""")

DELIBERATELY_DIFFERENT = "9"

CHAINS = {
    "realism-v1": [["@subject", 0.6], ["realism_a.safetensors", 0.7],
                   ["realism_b.safetensors", 0.8], ["@style", 0.8]],
    "rpg-hero": [["realism_a.safetensors", 0.7], ["realism_b.safetensors", 0.8],
                 ["DarkestDnDKrea2Raw.safetensors", 0.6], ["@style", 0.8]],
    "rpg-hero-grim": [["realism_a.safetensors", 0.7], ["realism_b.safetensors", 0.8],
                      ["DarkestDnDKrea2Raw.safetensors", 0.8], ["@style", 0.8]],
}

@pytest.fixture()
def bank(tmp_path):
    """The goldens hold a chain of four adapters, which these neutral names stand in for."""
    written = json.loads(recipes.SHIPPED_BANK.read_text(encoding="utf-8"))
    hero = next(one for one in written["recipes"] if one["id"] == "rpg-hero")
    written["recipes"].append({**hero, "id": "realism-v1", "label": "Realism"})
    for recipe in written["recipes"]:
        recipe["loras"] = CHAINS.get(recipe["id"], recipe["loras"])
    path = tmp_path / "bank.json"
    path.write_text(json.dumps(written), encoding="utf-8")
    shipped = recipes.load(bank=path, packs=[])
    return recipes.Bank(recipes=shipped.recipes, slots=dict(FILLINGS),
                        notes=shipped.notes)

def emit(bank, case: dict) -> dict:
    """"""
    ready = recipes.resolve(bank, case["recipe"])
    assert not ready.unfilled, (
        f"{case['recipe']} still has unfilled slots {ready.unfilled}; the "
        f"acceptance bar is stated with both filled"
    )
    if case["cfg_override"] is not None:

        ready = recipes.Resolved(
            recipe=recipes.Recipe(
                **{**vars(ready.recipe), "cfg": case["cfg_override"]}),
            loras=ready.loras, unfilled=ready.unfilled,
            digest=ready.digest, note=ready.note)
    return graph.build(ready, prompt=case["prompt"], negative=case["negative"],
                       seed=case["seed"], width=case["width"],
                       height=case["height"], request_digest=DIGEST)

def cases():
    return sorted(GOLDENS)

class TestTheGraphMatchesTheOneThatMadeTheFrames:
    @pytest.mark.parametrize("name", cases())
    def test_every_node_matches_the_reference(self, bank, name):
        case = GOLDENS[name]
        mine, theirs = emit(bank, case), case["workflow"]

        assert sorted(mine) == sorted(theirs), (
            f"{name}: the builder emits nodes {sorted(set(mine) - set(theirs))} "
            f"that the reference does not, and omits "
            f"{sorted(set(theirs) - set(mine))}"
        )
        for node_id in sorted(theirs):
            if node_id == DELIBERATELY_DIFFERENT:
                continue
            assert mine[node_id] == theirs[node_id], (
                f"{name}: node {node_id} differs from the reference "
                f"graph.\n  reference: "
                f"{json.dumps(theirs[node_id], sort_keys=True)}\n  port:     "
                f"{json.dumps(mine[node_id], sort_keys=True)}"
            )

    @pytest.mark.parametrize("name", cases())
    def test_the_lora_chain_keeps_its_order_and_its_weights(self, bank, name):
        """"""
        case = GOLDENS[name]
        mine, theirs = emit(bank, case), case["workflow"]
        chain = [(nid, n["inputs"]["lora_name"], n["inputs"]["strength_model"])
                 for nid, n in sorted(theirs.items())
                 if n["class_type"] == "LoraLoaderModelOnly"]
        assert chain, f"{name} has no adapters, so this asserts nothing"
        assert [(nid, mine[nid]["inputs"]["lora_name"],
                 mine[nid]["inputs"]["strength_model"])
                for nid, _, _ in chain] == chain

    @pytest.mark.parametrize("name", cases())
    def test_the_terminal_node_is_the_only_thing_that_moved(self, bank, name):
        """"""
        case = GOLDENS[name]
        mine, theirs = emit(bank, case), case["workflow"]
        assert mine[DELIBERATELY_DIFFERENT] != theirs[DELIBERATELY_DIFFERENT]

class TestTheDeliberateDifferences:
    def test_1_the_base_is_three_loaders_not_one_checkpoint(self, bank):
        """"""
        built = emit(bank, GOLDENS["realism-v1"])
        loaders = {nid: n["class_type"] for nid, n in built.items()
                   if n["class_type"].endswith("Loader")}
        assert loaders == {"1": "UNETLoader", "2": "CLIPLoader",
                           "3": "VAELoader"}
        ready = recipes.resolve(bank, "realism-v1")
        assert built["1"]["inputs"]["unet_name"] == ready.recipe.base
        assert built["2"]["inputs"]["clip_name"] == graph.CLIP_NAME
        assert built["3"]["inputs"]["vae_name"] == graph.VAE_NAME

    def test_2_a_recipe_holds_nine_keys_not_twenty_five(self, bank):
        """"""
        assert graph.ENGINES == {"ksampler"}
        assert set(graph.ENGINES_NOT_BUILT) == {
            "clownshark", "clownshark-refine", "reid"}
        written = set(recipes.Recipe.__dataclass_fields__)
        assert written == {"id", "label", "base", "engine", "steps", "cfg",
                           "sampler", "scheduler", "loras", "source"}

    def test_3_the_prompt_reaches_the_encoder_unedited(self, bank):
        """"""
        case = GOLDENS["realism-v1"]
        assert emit(bank, case)["4"]["inputs"]["text"] == case["prompt"]

    def test_4_the_terminal_node_writes_a_file_under_a_per_render_prefix(
            self, bank):
        """"""
        case = GOLDENS["realism-v1"]
        built, theirs = emit(bank, case), case["workflow"]
        assert theirs["9"]["class_type"] == "SaveImageWebsocket"
        assert built["9"]["class_type"] == "SaveImage"
        assert built["9"]["inputs"]["images"] == theirs["9"]["inputs"]["images"], \
            "the swap is a drop-in on the same single `images` input"
        assert built["9"]["inputs"]["filename_prefix"].endswith(DIGEST)

    def test_two_renders_never_share_a_filename_prefix(self, bank):
        """"""
        case = GOLDENS["realism-v1"]
        ready = recipes.resolve(bank, case["recipe"])
        prefixes = {
            graph.build(ready, prompt=case["prompt"], seed=case["seed"],
                        width=case["width"], height=case["height"],
                        request_digest=d)["9"]["inputs"]["filename_prefix"]
            for d in ("a" * 64, "b" * 64)
        }
        assert len(prefixes) == 2

class TestTheBuilderRefusesWhatItCannotMake:
    @staticmethod
    def _resolved(bank, **over):
        ready = recipes.resolve(bank, "realism-v1")
        return recipes.Resolved(
            recipe=recipes.Recipe(**{**vars(ready.recipe), **over}),
            loras=ready.loras, unfilled=ready.unfilled,
            digest=ready.digest, note=ready.note)

    @staticmethod
    def _build(resolved, **over):
        args = dict(prompt="a pier", seed=1, width=512, height=512,
                    request_digest=DIGEST)
        args.update(over)
        return graph.build(resolved, **args)

    @pytest.mark.parametrize("engine", ["clownshark", "clownshark-refine",
                                        "reid", "ksamper", ""])
    def test_an_engine_this_build_does_not_render_is_refused_by_name(
            self, bank, engine):
        """"""
        with pytest.raises(graph.GraphError, match="does not render"):
            self._build(self._resolved(bank, engine=engine))

    def test_a_recipe_with_no_checkpoint_is_refused(self, bank):
        with pytest.raises(graph.GraphError, match="names no `base`"):
            self._build(self._resolved(bank, base=""))

    def test_a_recipe_with_no_steps_is_refused(self, bank):
        with pytest.raises(graph.GraphError, match="at least one"):
            self._build(self._resolved(bank, steps=0))

    @pytest.mark.parametrize("size", [{"width": 0}, {"height": -5}])
    def test_an_impossible_size_is_refused(self, bank, size):
        with pytest.raises(graph.GraphError, match="must be positive"):
            self._build(self._resolved(bank), **size)

    def test_an_empty_request_digest_is_refused(self, bank):
        """"""
        with pytest.raises(graph.GraphError, match="filename prefix"):
            self._build(self._resolved(bank), request_digest="   ")

class TestTheGoldensCoverWhatTheyClaim:
    """"""

    def test_every_shipped_recipe_is_captured(self):
        shipped = set(recipes.load(packs=[]).recipes)
        assert {c["recipe"] for c in GOLDENS.values()} >= shipped

    def test_both_conditioning_branches_are_captured(self):
        """"""
        branches = {c["workflow"]["5"]["class_type"] for c in GOLDENS.values()}
        assert branches == {"ConditioningZeroOut", "CLIPTextEncode"}

    def test_the_negative_branch_carries_the_negative_text(self):
        above = [c for c in GOLDENS.values()
                 if c["workflow"]["5"]["class_type"] == "CLIPTextEncode"]
        assert above
        for case in above:
            assert case["negative"]
            assert case["workflow"]["5"]["inputs"]["text"] == case["negative"]

    def test_chains_of_more_than_one_length_are_captured(self):
        """"""
        lengths = {
            sum(1 for n in c["workflow"].values()
                if n["class_type"] == "LoraLoaderModelOnly")
            for c in GOLDENS.values()
        }
        assert len(lengths) > 1 and max(lengths) >= 4
