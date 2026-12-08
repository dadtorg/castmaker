---
title: "Setup and readiness API"
description: "Routes behind the guided setup: connection settings and checks, the first picture, rented renderers, diagnostics and the host's health check."
sidebar:
  order: 9
---

# Setup and readiness API

The guided setup reads its whole state from `GET /api/setup/ladder`, which reports each stage and what it needs, `/api/readiness/configure` saves the renderer and writer settings under a revision and refuses a save based on an older one, and `/api/setup/config` saves the other setup values, such as the RunPod and CivitAI keys, reporting the outcome per key. The probe and check routes test the renderer and the writer and record the result with its expiry ([ADR 0012](../adr/0012-readiness-expires.md)); reading readiness never contacts a provider. `proof-render` draws the first test picture from a prepared prompt.

The `pod` routes observe a rented RunPod machine, renew its idle lease (`pod/lease`) and stop it (`pod/stop`), and `tasks` and `job/{kind}` run and follow the managed installation steps ([ADR 0016](../adr/0016-rented-machine-deadlines.md)). `comfy-helper` downloads the ComfyUI helper and `comfy-report` imports its report ([ADR 0017](../adr/0017-local-comfyui-untouched.md)). `/api/setup/studio` and `/api/modules/rpg/install` install the RPG theme and open Studio. The host's own `/api/dropins` routes read and apply recipe-pack documents for the setup server's recipe bank; catalog documents use the [library routes](library.md). `/api/trace` records and returns diagnostic events when `CASTDEN_TRACE` is on, and `/api/health` returns the product, the version and the running instance's id.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| GET | `/api/doctor` | `read_doctor` |  |  | 200 |
| POST | `/api/dropins/apply` | `apply_dropin` |  |  | 200 |
| POST | `/api/dropins/read` | `read_dropin` |  |  | 200 |
| GET | `/api/health` | `health` |  |  | 200 |
| GET | `/api/readiness` | `read_readiness` |  |  | 200 |
| POST | `/api/readiness/check` | `check_readiness` |  |  | 200 |
| POST | `/api/readiness/configure` | `configure_readiness` |  |  | 200 |
| POST | `/api/readiness/reconnect` | `reconnect_readiness` |  |  | 200 |
| GET | `/api/setup/check/{what}` | `read_check` |  |  | 200 |
| GET | `/api/setup/comfy-helper` | `comfy_helper` |  |  | 200 |
| POST | `/api/setup/comfy-report` | `comfy_report` |  |  | 200 |
| POST | `/api/setup/config` | `write_config` |  |  | 200 |
| GET | `/api/setup/inventory` | `inventory_document` |  |  | 200 |
| GET | `/api/setup/job/{kind}` | `read_job` |  |  | 200 |
| POST | `/api/setup/job/{kind}/forget` | `forget_job` |  |  | 200 |
| GET | `/api/setup/ladder` | `ladder_document` |  |  | 200 |
| GET | `/api/setup/machine` | `read_machine` |  | `fresh`, `quote`, `locale` | 200 |
| POST | `/api/setup/mode` | `set_mode` |  |  | 200 |
| GET | `/api/setup/pod` | `read_pod` |  |  | 200 |
| POST | `/api/setup/pod/lease` | `lease_pod` |  |  | 200 |
| POST | `/api/setup/pod/stop` | `stop_pod` |  |  | 200 |
| GET | `/api/setup/preflight` | `read_preflight` |  |  | 200 |
| POST | `/api/setup/probe/renderer` | `probe_renderer` |  |  | 200 |
| POST | `/api/setup/probe/writer` | `probe_writer` |  |  | 200 |
| POST | `/api/setup/proof-render` | `proof_render` |  |  | 200 |
| GET | `/api/setup/report` | `read_report` |  |  | 200 |
| POST | `/api/setup/reset/{stage}` | `reset_stage` |  |  | 200 |
| POST | `/api/setup/studio` | `open_studio` |  |  | 200 |
| POST | `/api/setup/tasks` | `run_task` |  |  | 200 |
| GET | `/api/studio/health` | `health` |  |  | 200 |
| POST | `/api/support/open-folder` | `open_support_folder` |  |  | 200 |
| POST | `/api/support/report` | `write_support_report` |  |  | 200 |
| POST | `/api/support/screenshot` | `write_screenshot` |  |  | 200 |
| GET | `/api/trace` | `read_trace` |  |  | 200 |
| POST | `/api/trace` | `write_trace` |  |  | 200 |

<!-- generated:api-reference:end -->
