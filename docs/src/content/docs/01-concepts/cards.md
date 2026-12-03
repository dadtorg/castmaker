---
title: "Cards"
description: "A card holds a character's lasting appearance, an exact age, its writing direction and its portrait prompt."
sidebar:
  order: 2
---

# Cards

A card is Studio's record of a character, which RPG calls a Hero. Every later picture of the character starts from it, so it holds only what should stay the same from picture to picture.

| Fields | Purpose |
|---|---|
| `id`, `category`, `rev`, `archived` | Identity, theme, revision for edits, and archive state. |
| `name`, `brief`, `tags`, `tweak` | The label, the text the writer reads, organisation tags, and a short extra instruction for the portrait writer. |
| `age`, `subject_class` | An exact age for a person, 21 or more; creatures and objects carry none. |
| `look`, `heritage`, `gender`, `build`, `bust`, `char_class`, `anchor` | Appearance choices from the theme's form. |
| `hair`, `hair_color`, `hair_length`, `hair_texture`, `hair_cut`, `hair_fringe`, `hair_worn`, `groom` | Hair and grooming. |
| `face_silhouette`, `face_jaw`, `face_nose`, `face_mark`, `face_hardware` | Facial details that should recur. |
| `soul` | Character direction for the writer ([Character direction](../03-soul-and-mood/index.md)). |
| `attributes`, `package_provenance`, `package_history` | Theme-declared attributes and the theme version they were written against. |
| `prompt`, `negative_prompt`, `recipe_id` | The portrait prompt and the chosen rendering style. |

## Editing and generation

A card is created with its theme's `category` and edited with `PATCH` requests that carry `base_rev`, so an older copy can never silently overwrite a newer one ([ADR 0009](../adr/0009-record-revisions.md)). Writing and rendering are separate, explicit actions: `write` fills fields from the brief, `write-prompt` composes the portrait prompt, `render-portrait` draws it, and `produce` chains the three. Each checks the card's eligibility before any job exists: a person without an exact age of 21 or more is refused with the code `age_gate` ([ADR 0013](../adr/0013-adult-age-gate.md)).

A portrait is a render of the card, and its snapshot keeps the prompt it was drawn from, so later edits never change an existing portrait. A card can appear in many scenes. Archiving it keeps its outfits, renders and history, and scenes that still cast it report the gap and offer to rebuild their cast.

See the [Cards API](../09-api/cards.md), [Outfits](outfits.md) and [subject eligibility](../10-safety/subject-gate.md).
