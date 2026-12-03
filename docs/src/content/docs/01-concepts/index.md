---
title: "The Studio domain model"
description: "Cards, outfits, scenes, locations, beats, shots and renders, how they relate, and which table holds each."
sidebar:
  order: 1
---

# The Studio domain model

Studio separates what stays the same across pictures from what changes in each one. A card holds a character's lasting appearance, and its outfits hold what the character wears. A scene casts cards in chosen outfits, places them in locations and divides the action into beats; each shot is one planned picture in the scene, and each render is one picture produced for a card, an outfit or a shot.

```mermaid
erDiagram
  CARD ||--o{ OUTFIT : owns
  SCENE ||--o{ SCENE_CAST : casts
  CARD ||--o{ SCENE_CAST : appears_in
  OUTFIT o|--o{ SCENE_CAST : worn_in
  SCENE ||--o{ LOCATION : contains
  SCENE ||--o{ STORY_BEAT : divides_into
  SCENE ||--o{ IMAGE : plans
  STORY_BEAT o|--o{ IMAGE : groups
  IMAGE ||--o{ RENDER : produces
  IMAGE ||--o{ PROMPT_HISTORY : keeps
```

Portraits and outfit plates are renders too: a render row names its subject with `subject_type` (`card`, `outfit` or `image`) and `subject_id`, so one table holds every picture's record. The diagram shows the shot relationship because it is the one most integrations follow.

| Word in RPG's interface | API resource | Table | Page |
|---|---|---|---|
| Hero | `cards` | `cards` | [Cards](cards.md) |
| Armor, outfit | `outfits` | `outfits` | [Outfits](outfits.md) |
| Scene set | `scenes` | `scenes`, `scene_cast`, `locations`, `story_beats` | [Scenes](scenes.md) |
| Shot | `images` | `images`, `prompt_history` | [Shots](shots.md) |
| Frame, picture | `renders` | `renders` | [Renders](renders.md) |

Every card, outfit and scene belongs to one theme through its `category`, carries the theme's declared `attributes`, and records in `package_provenance` which version of the theme it was authored against. The records live in the catalog database and the pictures in files beside it ([Where data lives](../07-data/index.md)). Integrations read a theme's field schemas from `/api/studio/meta` and validate against the request models in the [API reference](../09-api/index.md). The rules every operation relies on are listed in [Engine boundaries](invariants.md).
