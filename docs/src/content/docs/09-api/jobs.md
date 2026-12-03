---
title: "Jobs API"
description: "Routes for the durable writing and rendering jobs: list, retry, clear errors and dismiss."
sidebar:
  order: 7
---

# Jobs API

Writing and rendering routes answer `202` with a job that is already saved in the catalog. `GET /api/studio/jobs` lists jobs with their `state` (`queued`, `running`, `done` or `error`), lane, target and error, and a client polls it, then re-reads the target record when its job finishes. A finished job can be one step of a longer chain, such as the writing step of a `produce`. `retry` requeues a failed job with its original inputs, and `clear-errors` and `DELETE` dismiss reports without changing any saved prompt or picture.

A render that was running when Castmaker stopped is marked as an error at the next start and waits for an explicit retry, because the renderer may still deliver the first picture ([ADR 0011](../adr/0011-durable-jobs.md)).

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| GET | `/api/studio/jobs` | `list_jobs` |  | `active` | 200 |
| POST | `/api/studio/jobs/clear-errors` | `clear_errored_jobs` |  |  | 200 |
| DELETE | `/api/studio/jobs/{job_id}` | `dismiss_job` |  |  | 200 |
| POST | `/api/studio/jobs/{job_id}/retry` | `retry_job` |  |  | 200 |

<!-- generated:api-reference:end -->
