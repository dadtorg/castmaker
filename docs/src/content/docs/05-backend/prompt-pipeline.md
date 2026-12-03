---
title: "The prompt pipeline"
description: "How stored records become labelled layers, how the camera decides what each prompt includes, and how a prompt is checked, saved and sent to the renderer."
sidebar:
  order: 3
---

# The prompt pipeline

A shot's prompt is built in four stages on the server: assembly turns stored records into labelled layers, the writer turns the layers into prompt text, deterministic checks and repairs correct the text, and rendering composes the final request from the saved prompt and the chosen recipe. The browser only displays the layers and the result ([ADR 0004](../adr/0004-server-assembles-prompts.md)).

```mermaid
flowchart LR
  Records[Card, outfit, scene and shot records] --> Assembly[Labelled layers]
  Theme[Theme profile and ladder] --> Assembly
  Assembly --> Writer[Writer]
  Writer --> Checks[Checks and repairs]
  Checks --> Saved[Saved prompt and history]
  Saved --> Compose[Recipe prefix, suffix and trigger]
  Compose --> Provider[ComfyUI request]
```

## Assembly

`assembly.layers()` in `engine/core/services/assembly.py` returns an ordered list of layers, each with a `label`, a `source` and its `text`:

| Layer | Carries |
|---|---|
| PRODUCTION or CONDITION | PRODUCTION holds the wording of the shot's rung on the theme's ladder: its name and wardrobe, the hands, the presence the camera allows and the light. When a single cast member's outfit carries key art, CONDITION replaces it with the rung's wardrobe from the second rung on, and nothing replaces it on the first. |
| ATTRIBUTES | The scene's theme-declared attributes, when the theme declares any. |
| RULEBOOK | The scene's standing direction. |
| PROGRESSION | Where this shot sits in the scene's arc. |
| LOCATION | The shot's location. |
| IDENTITY | One layer per cast member, from the card's stored fields, filtered for the camera. |
| OUTFIT | What each cast member wears, filtered for the camera. |
| KEY ART | The outfit's shared details. |
| THIS BEAT | The beat's intent and continuity. |
| THIS SHOT | The shot's brief and camera. |
| ASK | The operator's request for this shot. |

A shot in `freedom` mode receives only ATTRIBUTES, when the scene has any, then PERSON and CLOTHES for each cast member and ASK, which leaves the scene's direction out. The writer receives the layers, their flattened text and the subjects' details as its context, and `GET /api/studio/images/{id}/layers` returns the same layers for inspection.

## The camera decides what is included

The camera text sets how visible the face is, and `assembly.identity_for_crop()` chooses the identity wording to match, using the face states in `engine/core/services/intensity.py`. A close portrait keeps the facial details and leaves out the boots; a distant view keeps the silhouette and leaves out a small facial mark, so the prompt never asks for something the frame cannot show. The shot's rung on the ladder climbs from the first rung to the scene's intensity over roughly the first 40 per cent of the set, and it chooses the rung's wardrobe, hands, presence and light wording; the scene's style reaches the writer as part of its context and does not appear in the PRODUCTION text.

Tests for a change here cover a face that is the subject, a face that is incidental, a face outside the frame and a camera description the engine does not recognise, in both normal and `freedom` modes.

## Checks, repairs and the final request

After the writer answers, the engine validates the reply's structure and applies the deterministic rules in `prompt_rules.py` and `prompt_repair.py` ([Prompt rules](../10-safety/prompt-laws.md), [Deterministic repair](../10-safety/term-repair.md)); a brief cannot switch those rules off. The prompt is saved with a history entry. At render time the engine adds the recipe's prompt prefix, suffix and trigger words and records the result as the render's `composed_prompt`, so a diagnosis compares the layers, the saved prompt and the composed prompt in turn.

A finished writing job means the prompt was written; the picture is a separate render job ([Jobs](jobs.md)).
