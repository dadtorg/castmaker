---
title: "Prompt rules and validation"
description: "The checks every written prompt passes, the single correction pass, the age statements, and what a theme can and cannot change."
sidebar:
  order: 4
---

# Prompt rules and validation

Every prompt the writer returns passes the same sequence in `engine/core/providers/local.py` before it is saved: a deterministic repair, a set of checks, at most one correction pass, and a final pass over the stated ages. The rules follow from how image models read text, and each one exists because its failure showed up in rendered pictures.

## The checks

| Check | What it catches |
|---|---|
| Negations | A clause that describes an absence, such as "no hat", which image models tend to draw as a hat. |
| Youth-signalling words | Words such as "young", "girl" or "teen", which pull a picture toward youth whatever age is stated. |
| Backdrop words | Studio-backdrop wording in a scene prompt, which belongs to portraits and plates. |
| Missing identity | A character's chosen look or heritage absent from the prompt. |
| Subject count | A prompt for several people that does not state their exact number, or introduces someone twice. |
| Out of crop | Details the camera's framing cannot show, such as boots in a face close-up. |
| Double placement | The same garment placed on the body twice. |
| Key-art answers | Missing or invalid answers for key-art frames. |
| Injury | Wounds or broken skin, in a theme that selects the `no_injury` gate. |

When any check fails, the writer is asked once more with the list of faults added to its instructions, and the repair runs again on its answer. Revision tasks report their faults without asking again.

## Every prompt states an adult age

A prompt opens on a stated adult age paired with a plain adult noun, never on an attribute. After the checks, the engine corrects any stated age that differs from the card's own, and it adds the cards' ages at the front of a prompt that states none. Each card's age is at least 21, which the [subject gate](subject-gate.md) enforces before any writing starts.

## What a theme can change

A theme supplies the writer's instructions, and it can replace named laws, questions and prompt bodies through `genre.json`. The wording tables that some checks use, such as the crop zones, the garment nouns and the casting wording, belong to the engine's profile (`engine/core/profile.json`), and an installed theme's `compiler.json` can adjust them for the whole application. The sequence itself, the youth-signalling word list, the negation and age rules and the correction pass are engine code, and no theme field reaches them ([ADR 0003](../adr/0003-themes-are-data.md)).

A text check shows what a prompt says; whether the picture follows it takes a render. A change to a rule comes with a fixture that shows the fault and the corrected output, and a repair stays narrow so it never rewrites an operator's own choices. The saved prompt and the composed provider prompt can differ, so a diagnosis compares both ([Prompt pipeline](../05-backend/prompt-pipeline.md)).
