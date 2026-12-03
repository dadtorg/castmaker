---
title: "Glossary"
description: "The words Castmaker shows on screen, the names its API and source use for the same things, and how the two lists map onto each other."
sidebar:
  order: 3
---

# Glossary

Castmaker's screens use the installed theme's words, while its API and source code use one fixed name for each kind of record whatever the theme calls it. The RPG theme shows a character as a Hero and the wardrobe as the ARMORY, and the API calls the same records cards and outfits. The first table defines the words a person meets in the application, with the API name beside each one, and the second defines the names a developer meets in routes, records and code.

## On screen

| Word | Meaning | API name |
|---|---|---|
| Character, or Hero in RPG | A person or being with a lasting appearance that recurs in every picture of them | card |
| Outfit, or armor in RPG | What one character wears, belonging to that character; ARMORY is the page that lists a hero's outfits | outfit |
| Scene set | A group of pictures sharing a cast, a place, a direction and a style | scene |
| Shot | One planned picture in a set, described by its action and framing | image |
| Render | One picture the renderer produced for a shot; a shot can have several | render |
| Beat | A moment in a scene's story that one or more shots show | `story_beats`, and `beat` on a shot |
| Intensity | How far a set climbs the theme's four-rung ladder, from 1 to 4 | `intensity` |
| Style | The look a set asks for, such as RPG's Cinematic realism, Painterly or Gritty, which shapes the prompts and the model files the renderer needs | `style` |
| Theme | The vocabulary, forms, writing rules and recipes for one genre | category |
| Writer | The text service that writes descriptions, plans and prompts | writer |
| Renderer | The ComfyUI installation that makes the pictures | renderer |
| Job dock | The panel following queued, running, finished and failed work | jobs |
| HELD | A badge showing that generation waits for a named item, such as a character's age | `age_gate` and other refusal codes |
| CONFLICT: REVIEW | A save refused because the record changed elsewhere since it was opened | `conflict` |
| Drop-in | A document that carries a character, an outfit or a scene from one library to another | dropin |
| Backup | A verified snapshot of the catalog and the display pictures, made from SETTINGS | backup |

## In the API and source

| Name | Meaning |
|---|---|
| card | A catalog subject, served at `/api/studio/cards` ([Cards](../01-concepts/cards.md)). |
| category | The id of the theme a record belongs to, such as `rpg`, fixed when the record is created. |
| image | A shot record, served at `/api/studio/images`, which holds the prompt and points at its renders. |
| render | One revision of an image's picture, with its prompt and recipe snapshot, its source file and its display copy ([Renders](../01-concepts/renders.md)). |
| `rev`, `base_rev` | A record's revision number, and the number a write sends back, which is refused with `409 conflict` when the record has moved on ([ADR 0009](../adr/0009-record-revisions.md)). |
| job, lane | A durable unit of writing or rendering work, and the worker group that runs it: the writer lane runs up to 16 jobs at once and the render lane up to 5. |
| recipe | A rendering configuration naming its sampler settings and model files, identified as `theme/recipe` ([Recipes](../08-farm/recipes.md)). |
| theme pack | The data files that define a theme, such as `genre.json` and `recipes.json`, verified by SHA-256 ([ADR 0003](../adr/0003-themes-are-data.md)). |
| gate | A safety property from the engine's registry, selected by id and never defined by a theme. |
| readiness | The record of a writer or renderer check, valid for 300 seconds and only under the settings revision it was made with ([ADR 0012](../adr/0012-readiness-expires.md)). |
| data folder | The folder outside the checkout that holds the catalog, the pictures, the settings and the backups ([Where data lives](../07-data/index.md)). |
| world | A folder in the [YAML world format](../04-worlds/index.md), which setup's proof render reads. |
| ticket | A work item in the farm queue, with a lease and an attempt count ([The farm ticket queue](../08-farm/queue.md)). |
| proof render | Setup's test picture, rendered on request to confirm the renderer works end to end. |
