---
title: "Outfits"
description: "An outfit belongs to one card and holds what the character wears, its key art and its plate prompt."
sidebar:
  order: 3
---

# Outfits

An outfit holds what one card's character wears; RPG calls it armor and the collection the Armory. The card supplies the person and the age, and the outfit supplies the clothing and equipment, so the same character can wear different outfits in different scenes. A scene's cast pairs each card with one of its outfits.

| Fields | Purpose |
|---|---|
| `id`, `card_id`, `rev`, `archived`, `position` | Identity, owner, revision, archive state and order in the wardrobe. |
| `name`, `brief`, `otype` | The label, the text the writer reads, and the outfit type. |
| `color`, `pattern`, `material`, `garments`, `accessories` | The main garment choices. |
| `neckwear`, `legwear`, `legwear_color`, `footwear`, `footwear_heel`, `footwear_upper`, `footwear_color` | Details by body region. |
| `pieces` | Separate parts with their own colors. |
| `key_art` | Shared details, such as kit, weapon, expression, element, palette and world, that reappear in every picture of the outfit. |
| `attributes`, `package_provenance`, `package_history` | Theme-declared attributes and the theme version. |
| `prompt`, `negative_prompt` | The plate prompt. |

## Working with an outfit

1. Create it under its card with `POST /api/studio/cards/{card_id}/outfits`.
2. Edit it with `PATCH /api/studio/outfits/{outfit_id}`, carrying the revision.
3. Write its fields or its plate prompt with `write` or `write-prompt`.
4. Draw a plate with `render-plate`, which adds a render revision for the outfit.
5. Choose the outfit when casting its card in a scene.

A plate's render snapshot keeps the prompt it was drawn from, so later edits to the outfit leave existing plates unchanged. Archiving an outfit keeps its renders; scenes that cast it report the gap until another outfit is chosen. When an outfit changes after its plate was drawn, the operations routes can list and rewrite the prompts that no longer match ([Revisions and stale work](../05-backend/staleness.md)).

See the [Outfits API](../09-api/outfits.md) and [Scenes](scenes.md).
