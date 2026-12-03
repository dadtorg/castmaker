---
title: "Scenes"
description: "A scene set holds the cast, locations, beats, direction and rendering choices shared by its shots."
sidebar:
  order: 4
---

# Scenes

A scene set gathers the decisions that a sequence of shots shares, so each shot only has to say what changes. It belongs to one theme and holds its cast, its locations, its beats and its direction.

| Scene-level state | Shot-level state |
|---|---|
| `category`, and the cast in `scene_cast` (a card and one of its outfits, in order) | The scene's cast, or a `cast_override` for this shot alone |
| `locations`, each with a name and a description | One `location_id` |
| `direction`, `progression`, `rulebook`, `notes`, `emotional_register`, `emotional_reach` | The shot's `brief`, `camera` and `beat` |
| `story_beats`, each with an intent, composure and continuity | The beat the shot belongs to, through `story_beat_id` |
| `style`, `intensity` (1 to 4), `aspect_ratio`, `recipe_id`, `writer_model`, `key_art` | The render requests and their snapshots |
| `target_count`, the number of shots the plan aims for | The shot's position in the set |

## Planning, writing and rendering

Planning, writing and rendering are separate operations that a produce action can chain. `plan` asks the writer for the shots still missing up to `target_count` and never rewrites existing shots. `accept-plan` checks the cast and that every planned shot has a prompt, then records the scene's current setup as accepted, and `produce` runs planning, writing and rendering in order. `intensity` sets how far the set climbs the theme's four-rung ladder: the first shots start on the first rung and reach the chosen level over roughly the first 40 per cent of the set.

## Changing an existing scene

Scene edits carry `base_rev`, and replacing the cast checks each card's theme, age and outfit ownership. Changing the cast or the direction leaves existing prompts as they were, so the operator decides whether to rewrite them; existing renders keep their own snapshots. Copying a set can copy its setup or its shots, and its options decide whether the copies are rewritten or rendered, so a copy can be a free local edit or a batch of paid renders. A backup before a structural change keeps the old arrangement recoverable ([Backup and restore](../07-data/backup.md)).

See the [Scenes API](../09-api/scenes.md), [Shots](shots.md) and [Character direction](../03-soul-and-mood/index.md).
