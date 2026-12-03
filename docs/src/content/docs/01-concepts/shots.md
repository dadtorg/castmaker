---
title: "Shots"
description: "A shot is one planned picture in a scene: its brief, camera, location, cast choice, prompt and prompt history."
sidebar:
  order: 5
---

# Shots

A shot, the `images` resource in the API, is one planned picture in a scene. It holds the moment to show and how to frame it, the prompt the writer produced for it, and the history of every earlier prompt. The pictures themselves are its renders.

```mermaid
flowchart LR
  Scene[Scene, cast and location] --> Layers[Labelled layers on the server]
  Shot[Shot brief, camera and beat] --> Layers
  Layers --> Writer[Writer]
  Writer --> Saved[Saved prompt and history]
  Saved --> Render[Render job]
  Render --> Revision[New render revision]
```

| Field | Effect |
|---|---|
| `brief` | The moment this shot shows. |
| `camera` | The framing, which decides which details the prompt includes ([Prompt pipeline](../05-backend/prompt-pipeline.md)). |
| `beat`, `story_beat_id`, `rung` | The beat the shot belongs to and its rung on the theme's ladder. |
| `location_id` | One of the scene's locations. |
| `use_scene_cast`, `cast_override` | The scene's cast, or a cast for this shot alone. |
| `freedom` | A reduced set of layers that leaves out most scene direction, for shots that should depart from the set. |
| `prompt`, `negative_prompt`, `prompt_hash` | The prompt rendering uses, and a hash of the inputs it was written from. |
| `pending_pick`, `pending_note` | A choice among new renders, and a correction note, waiting for the operator. |

`GET /api/studio/images/{id}/layers` returns the labelled layers the writer receives, and the browser shows them instead of building its own copy ([ADR 0004](../adr/0004-server-assembles-prompts.md)). A shot in `freedom` mode receives fewer layers, so fixtures for a change to layer selection cover both modes.

A prompt edited by hand is saved with its own history entry, and `restore/{history_id}` puts back any earlier prompt. Rendering always starts from the saved prompt: when the scene or a card changes after the prompt was written, the operator chooses whether to rewrite it before rendering again ([Revisions and stale work](../05-backend/staleness.md)).

See the [Images API](../09-api/images.md) and [Renders](renders.md).
