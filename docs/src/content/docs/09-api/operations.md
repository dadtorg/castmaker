---
title: "Operations API"
description: "Routes behind SETTINGS: renderer status and recipe checks, data reports, clean-up, stale prompts, backups and restores, and performance measurements."
sidebar:
  order: 10
---

# Operations API

These routes serve SETTINGS → RENDERING, DATA and PERFORMANCE. `rendering/status` reports the connected renderer, its GPU and its queue, and `check-recipes` checks every style against the renderer's inventory. `data/report` summarises the catalog and the files, `prune` removes orphaned records or old finished jobs after a `confirm_count` that matches its preview, and `stale-plates` lists prompts that no longer match a changed card or outfit, which `stale-plates/rewrite` rewrites and optionally renders.

`purge/plan` previews a removal for good inside one theme and returns a token over the exact rows it names; `purge` rebuilds the plan inside its write transaction and refuses when the token no longer matches. `purge/cards` lists the characters a removal can name. `health` checks the database and the files, `compact` rebuilds the database while nothing runs, `shrink` points records at one stored copy of their theme settings, and `perf` reports statement, step and writer timings.

The backup routes list, create and verify backups and restore one after a `confirm_name` that matches it ([ADR 0008](../adr/0008-verified-backups.md)). The telemetry routes collect browser timings, report the in-memory measurements and reset them.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| GET | `/api/studio/ops/data/backup` | `list_backups` |  |  | 200 |
| POST | `/api/studio/ops/data/backup` | `make_backup` |  |  | 200 |
| POST | `/api/studio/ops/data/backup/restore` | `restore_backup` |  |  | 200 |
| POST | `/api/studio/ops/data/backup/{name}/verify` | `verify_backup` |  |  | 200 |
| POST | `/api/studio/ops/data/compact` | `compact` |  |  | 200 |
| GET | `/api/studio/ops/data/health` | `health` |  |  | 200 |
| GET | `/api/studio/ops/data/perf` | `perf` |  | `hours`, `category` | 200 |
| POST | `/api/studio/ops/data/prune` | `prune` |  |  | 200 |
| POST | `/api/studio/ops/data/purge` | `purge` |  |  | 200 |
| GET | `/api/studio/ops/data/purge/cards` | `purge_cards` |  | `category` | 200 |
| GET | `/api/studio/ops/data/purge/plan` | `purge_plan` |  | `category`, `scope`, `card_id`, `before`, `with_cards`, `include_starred` | 200 |
| GET | `/api/studio/ops/data/report` | `report` |  |  | 200 |
| POST | `/api/studio/ops/data/shrink` | `shrink` |  |  | 200 |
| GET | `/api/studio/ops/data/stale-plates` | `stale_plates` |  |  | 200 |
| POST | `/api/studio/ops/data/stale-plates/rewrite` | `rewrite_stale` |  |  | 200 |
| POST | `/api/studio/ops/rendering/check-recipes` | `check_recipes` |  |  | 200 |
| GET | `/api/studio/ops/rendering/status` | `status` |  |  | 200 |
| POST | `/api/studio/ops/telemetry/client` | `client_events` |  |  | 200 |
| GET | `/api/studio/ops/telemetry/media` | `media_status` |  |  | 200 |
| GET | `/api/studio/ops/telemetry/report` | `get_report` |  | `window_s` | 200 |
| POST | `/api/studio/ops/telemetry/reset` | `reset_report` |  |  | 200 |

<!-- generated:api-reference:end -->
