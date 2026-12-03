---
title: "Durable jobs and recovery"
description: "The writer and render lanes, job states and chains, and what happens to running jobs when Castmaker restarts."
sidebar:
  order: 6
---

# Durable jobs and recovery

Studio saves every writing and rendering request as a row in the `jobs` table of the catalog before it answers, so a job survives a closed browser and a restart. Workers in two lanes claim jobs: the writer lane runs up to 16 at once (`WRITER_LANE_WORKERS`) and the render lane up to 5, and a separate limiter decides how many renders reach ComfyUI together ([Rendering and capacity](engines.md)). Studio's metadata reports these limits, and the design is recorded in [ADR 0011](../adr/0011-durable-jobs.md).

```mermaid
stateDiagram-v2
  [*] --> queued: request saved
  queued --> running: a worker claims it
  running --> done: result saved
  running --> error: the call fails
  error --> queued: explicit retry
  running --> queued: restart, writer jobs, at most 3 times
  running --> error: restart, render jobs
```

## Job kinds

`JobPools.SUPPORTED_KINDS` in `engine/core/services/jobs.py` lists thirteen kinds, and a request for any other kind is refused before it is saved. Routes are under `/api/studio`.

| Kind | Lane | Queued by | Queues next |
|---|---|---|---|
| `card_write` | writer | `POST /cards/{id}/write`, `POST /cards/{id}/produce` | `card_prompt`, when queued by `produce` |
| `card_prompt` | writer | `POST /cards/{id}/write-prompt` | `portrait_render`, unless the request sets `and_render` to false |
| `portrait_render` | render | `POST /cards/{id}/render-portrait`, a drop-in import with a finished prompt | nothing |
| `outfit_write` | writer | `POST /outfits/{id}/write`, `POST /outfits/{id}/produce` | `outfit_prompt`, when queued by `produce` |
| `outfit_prompt` | writer | `POST /outfits/{id}/write-prompt` | `outfit_render`, unless the request sets `and_render` to false |
| `outfit_render` | render | `POST /outfits/{id}/render-plate`, a drop-in import with a finished prompt | nothing |
| `scene_direction` | writer | `POST /scenes/{id}/write-direction`, which also writes the first location's name and description and keeps values a person entered unless the request rewrites | `scene_plan`, when the request sets `and_render` |
| `location_description` | writer | `POST /locations/{id}/write` | nothing |
| `scene_plan` | writer | `POST /scenes/{id}/plan`, `POST /scenes/{id}/produce`, `POST /scenes/{id}/regenerate`, a drop-in import | one `image_write` per new shot, when producing |
| `image_write` | writer | `POST /images/{id}/write`, `POST /scenes/{id}/images`, `POST /scenes/{id}/produce`, a plan that produces | `image_revise` when a note is attached, otherwise `image_render` when rendering was asked for |
| `image_revise` | writer | `POST /images/{id}/revise` | `image_render`, when rendering was asked for |
| `image_remix` | writer | `POST /images/{id}/remix` | `image_write` for the remixed shot |
| `image_render` | render | `POST /images/{id}/render`, `POST /scenes/{id}/generate-missing`, `POST /scenes/{id}/produce`, a written shot | nothing |

## Chains

A produce action runs as a chain of these jobs: the writer fills the fields, composes the prompt, and a render job is queued once the prompt is saved. Each step is its own job, so a job marked `done` can be one step of a longer chain; a client re-reads the target record and its related jobs before concluding that the whole chain finished. The browser polls `GET /api/studio/jobs` and refreshes the affected cards and scenes. Dismissing an error removes the report and leaves prompts and pictures as they are.

## When Castmaker restarts

At start-up, before its workers run, Studio handles the jobs that were running when the previous process stopped. Render jobs become errors with the message "Rendering was interrupted before its result arrived. The renderer may still finish that request. Check it before retrying." They wait for an explicit retry, because a lost connection leaves the renderer's state unknown, and a second request could produce and bill the same picture twice.

Writer jobs return to the queue. `recover_interrupted` counts these returns in the job's payload and stops at three: a job interrupted a fourth time becomes an error, because it may be what stops the host. A job whose saved payload cannot be read becomes an error on its own, and the other jobs recover normally.

The separate ticket queue in `farm/queue.py` has its own states and leases ([Farm queue](../08-farm/queue.md)), and Studio's render lane does not use it.
