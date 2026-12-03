---
title: "0011. Generation runs as durable jobs, and an interrupted render is never resubmitted automatically"
description: "Writing and rendering are rows in the catalog's jobs table served by bounded worker lanes. After a restart, writing resumes at most three times and interrupted renders wait for the operator."
sidebar:
  order: 11
---

# 0011. Generation runs as durable jobs, and an interrupted render is never resubmitted automatically

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/services/jobs.py` (`LANE_LIMITS`, `recover_interrupted`), `engine/core/services/engines.py`, `server/studio_host.py` (start-up recovery), `tests/suites/engine_jobs.py` |

## Context

Writing a scene or rendering a batch can run for many minutes while the operator keeps working in other parts of Studio. The browser can close, the computer can sleep and the host can restart in the middle of that work. Rendering on a rented GPU costs money for every request, and a render whose reply was lost may still be running on the renderer.

## Decision

Every writing and rendering request becomes a row in the `jobs` table of the catalog before the API answers, and the route returns HTTP 202 with that job. Two lanes of workers claim jobs: the writer lane runs up to 16 at once, a number that `WRITER_LANE_WORKERS` can change, and the render lane runs up to 5. A separate limiter allows one ComfyUI request at a time unless `CASTDEN_COMFY_CONCURRENCY` sets a higher number. A produce action chains its steps, so a render is queued only after the writing it depends on has succeeded. The browser follows progress by polling `/api/studio/jobs` and re-reads the affected records when a job finishes.

When Studio starts, render jobs that were running become errors whose message says that the renderer may still finish the request. Writer jobs that were running return to the queue, at most three times each, and a job interrupted a fourth time becomes an error because it may be what stopped the host. Every other retry is an action the operator takes.

## Consequences

Closing the browser cancels nothing, and a restart loses no queued request. An interrupted render costs the operator a decision instead of a second charge: they check the gallery or the renderer, then retry the job if the image never arrived. A job marked done can represent one step of a longer chain, so integrations re-read the target record and its related jobs. The render lane belongs to the application process and talks to one configured ComfyUI endpoint, and spreading one catalog's renders across several machines is outside this version.

## Alternatives considered

- Requeuing interrupted renders automatically was rejected because a lost connection leaves the renderer's state unknown, and a second submission can double both the cost and the output.
- Keeping jobs in memory was rejected because a restart would silently drop queued work.
