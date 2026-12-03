---
title: "Recipes and renderer requirements"
description: "The two recipe formats: a theme's recipes that Studio renders with, and the setup server's recipe bank with its slots and packs."
sidebar:
  order: 3
---

# Recipes and renderer requirements

A recipe names everything a render needs besides its prompt: the model, the sampler settings and the stack of adapters. Castmaker has two recipe formats. Studio, and setup's first test picture, render with each theme's own recipes; a separate recipe bank serves the farm queue and setup's proof render when no renderer mode has been saved.

## A theme's recipes

A theme's `recipes.json` lists recipes with an `id`, a `label`, an `engine`, the sampler settings (`sampler`, `scheduler`, `steps`, `cfg`, `denoise`), a `loras` stack of adapter files and strengths, a `trigger`, a `prompt_prefix` and `prompt_suffix`, and an `enabled` flag; RPG ships `rpgv7.3` and `rpgv7.2`, each with a wide variant for a canvas wider than tall (`rpgv7.3-wide`, `rpgv7.2-wide`), and renders with `rpgv7.3` unless a card or a set names the other. `engine/rendering/graph.py` compiles each enabled recipe into a ComfyUI workflow, and `requirements.json` lists the nodes and model files those workflows need, which the theme installer checks against the workflows themselves ([Themes](../../../../themes.md)). When the renderer connects, Castmaker compares every recipe's requirements with the renderer's reported inventory, so one style can be switched off for a missing file while the others render.

Every render records its recipe, so an investigation can tell a prompt change from a rendering change. Changing a recipe changes the compiled workflows, and for RPG that changes the requirements digest the rented renderer was qualified against, which switches renting off until the release is qualified again ([ADR 0015](../adr/0015-locked-renderer-inputs.md)).

## The setup server's recipe bank

`farm/recipes.json` is a bank of recipes in a simpler shape. The farm queue uses it, and so does setup's proof render when no renderer mode has been saved, composing its prompt from the [YAML world format](../04-worlds/index.md). Each recipe has an `id`, a `label`, an `engine` (`ksampler`), one `base`, "the checkpoint the render starts from", the `steps`, `cfg`, `sampler` and `scheduler`, and a `loras` stack of `[filename, strength]` pairs. The stack loads a diffusion model, a text encoder and a VAE separately, and `base` names the diffusion model, since the encoder and the decoder belong to that model family.

A stack entry can name a slot, written `@subject` or `@style`, instead of a file. Local packs, files named `*.local.json` under `farm/packs/`, fill slots by name and in place: a pack cannot reorder the stack, add to it or change a strength, and a slot no pack fills is dropped with a note. A mistyped field name is rejected outright rather than quietly producing a render that used the wrong sampler or skipped an adapter: the field is dropped and the loader reports it, while the rest of the pack still loads. The resolved stack's digest is what the queue stores as a ticket's `recipe_digest`.

| Change | What to check |
|---|---|
| Prompt only | The layers and the saved prompt, then a render. |
| A recipe's settings or stack | The workflow tests and the renderer's requirement check. |
| Model files on the renderer | Setup's file checks for every style. |
| The renderer's address | The connection and readiness checks. |

Raising the renderer's concurrency does not follow from having several recipes: GPU memory and model switching decide what can run together ([Rendering and capacity](../05-backend/engines.md)).
