---
title: "The browser application"
description: "How the React application chooses between setup and Studio, how Studio is organised, and how it builds its forms from theme metadata."
sidebar:
  order: 1
---

# The browser application

`web/src/main.tsx` mounts one of two screens: the guided setup in `web/src/onboard`, or Studio in `web/src/catalog`. A `?view=studio` address opens Studio directly, and a fresh load also opens Studio once setup's four stages (the computer, the renderer, the model files and the first picture) have all been completed; any other load opens setup. `/#writer` opens setup's writer section, which is also where Studio's settings link points. Interface strings load in parallel with the first paint, so a failed translation request never leaves a blank page, and the Help link in both screens opens this documentation at `/docs/`.

## Studio

Studio reads readiness and the theme metadata before it creates its store, and it opens on an installed library even while the writer or the renderer is disconnected. Its four pages are the card wall (HEROES in RPG), the scene board, the gallery and settings, and a job dock follows work from every page.

| Component | Role |
|---|---|
| `CardWall`, `CardView`, `NewCardDialog` | The character wall, one character's page and the creation dialog. |
| `OutfitDrawer` | One outfit's editor and plate. |
| `ScenesBoard`, `SetView`, `SceneDrawer` | The scene board, one set's shots and the set's shared settings. |
| `ImageDrawer`, `AddShotDialog`, `RemixDialog` | One shot's editor, adding a shot, and reusing a shot in another set. |
| `Gallery`, `Showcase` | Reviewing, choosing, organising and exporting pictures. |
| `JobDock` | Queued, running, finished and failed jobs. |
| `SettingsPage`, `PromptSettings` | The settings tabs and the writer's standing instructions. |
| `RecipeWorkshop`, `WorkshopGrid` | The Recipe Workshop: its grid list, one grid, its columns and their hovers. |
| `PodLoras` | LoRAs on your pod, in the RunPod tab. |
| `LookPicker`, `BriefDice` in `plate.tsx` | The armor picker's steps, and the dice beside a set's brief. |
| `DropIn` | Importing and exporting drop-in documents. |

Every editor follows the same order: save the draft, ask for writing, read the result, then render. A local edit changes the record only, while produce, copy, import and revision actions can start writing and rendering, so the editors state which button starts provider work. A writer failure leaves the draft as it was, and a revision conflict is resolved in the editor, apart from any generation.

## Forms come from theme metadata

`server/catalog_metadata.py` answers `GET /api/studio/meta` with each installed theme's categories, labels, capabilities, attribute schemas for cards, outfits and scenes, identity and version, recipes, lane limits and locale data, and `GET /api/studio/writer-models` separately lists the models the writer service reported. Studio builds its category selector and its form controls from that answer, so a new theme's fields appear without interface changes, and a hard-coded field list never hides a required input. Adopting a record into a newer theme version is an explicit action with its own revision check.

See [Client state and saving](state.md), [Gallery and media](gallery.md) and [Interface localisation](localisation.md).
