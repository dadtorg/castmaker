""""""
from __future__ import annotations

from typing import Any

from .recipes import Resolved

Workflow = dict[str, dict[str, Any]]

CLIP_NAME = "qwen3vl_4b_fp8_scaled.safetensors"
CLIP_TYPE = "krea2"
VAE_NAME = "qwen_image_vae.safetensors"

DENOISE = 1.0

GUIDANCE_WITHOUT_NEGATIVE = 1.0

FIRST_LORA_NODE = 100

FRAMES_SUBFOLDER = "farm"

ENGINES = frozenset({"ksampler"})

ENGINES_NOT_BUILT = ("clownshark", "clownshark-refine", "reid")

class GraphError(RuntimeError):
    """"""

def build(resolved: Resolved, *, prompt: str, seed: int, width: int,
          height: int, request_digest: str, negative: str = "") -> Workflow:
    """"""
    recipe = resolved.recipe
    if recipe.engine not in ENGINES:
        raise GraphError(
            f"recipe {recipe.id!r} names engine {recipe.engine!r}, which this "
            f"build does not render. It renders: {', '.join(sorted(ENGINES))}. "
            f"An engine this builder does not know is refused rather than "
            f"rendered as the default, because a frame that came out fine "
            f"under the wrong name is the hardest kind of wrong to notice."
        )
    if not recipe.base:
        raise GraphError(
            f"recipe {recipe.id!r} names no `base`, so there is no model to "
            f"load. Set it to the diffusion model filename as ComfyUI lists it."
        )
    if recipe.steps < 1:
        raise GraphError(
            f"recipe {recipe.id!r} has steps={recipe.steps}; a render needs at "
            f"least one."
        )
    if width <= 0 or height <= 0:
        raise GraphError(
            f"size must be positive, got {width}x{height} for recipe "
            f"{recipe.id!r}."
        )
    if not request_digest.strip():
        raise GraphError(
            f"request_digest is empty for recipe {recipe.id!r}. It becomes the "
            f"frame's filename prefix, and a shared prefix is what let two "
            f"machines overwrite each other's frames 70 times."
        )

    cfg = float(recipe.cfg)
    nodes: Workflow = {
        "1": {"class_type": "UNETLoader",
              "inputs": {"unet_name": recipe.base, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader",
              "inputs": {"clip_name": CLIP_NAME, "type": CLIP_TYPE,
                         "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE_NAME}},
        "4": {"class_type": "CLIPTextEncode",
              "inputs": {"clip": ["2", 0], "text": prompt}},
        "6": {"class_type": "EmptyLatentImage",
              "inputs": {"width": int(width), "height": int(height),
                         "batch_size": 1}},
        "8": {"class_type": "VAEDecode",
              "inputs": {"samples": ["7", 0], "vae": ["3", 0]}},
        "9": {"class_type": "SaveImage",
              "inputs": {"images": ["8", 0],
                         "filename_prefix": f"{FRAMES_SUBFOLDER}/{request_digest}"}},
    }

    if cfg <= GUIDANCE_WITHOUT_NEGATIVE:
        nodes["5"] = {"class_type": "ConditioningZeroOut",
                      "inputs": {"conditioning": ["4", 0]}}
    else:
        nodes["5"] = {"class_type": "CLIPTextEncode",
                      "inputs": {"clip": ["2", 0], "text": negative}}

    source = _stack_loras(nodes, resolved.loras)

    nodes["7"] = {"class_type": "KSampler", "inputs": {
        "model": [source, 0], "seed": int(seed), "steps": int(recipe.steps),
        "cfg": cfg, "sampler_name": recipe.sampler,
        "scheduler": recipe.scheduler, "denoise": DENOISE,
        "positive": ["4", 0], "negative": ["5", 0],
        "latent_image": ["6", 0]}}
    return nodes

def _stack_loras(nodes: Workflow,
                 stack: tuple[tuple[str, float], ...]) -> str:
    """"""
    node, next_id = "1", FIRST_LORA_NODE
    for name, strength in stack:
        nodes[str(next_id)] = {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {"model": [node, 0], "lora_name": name,
                       "strength_model": float(strength)},
        }
        node, next_id = str(next_id), next_id + 1
    return node
