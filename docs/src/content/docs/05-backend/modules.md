---
title: "Source map"
description: "Which directory or module to open for each part of Castmaker, starting from the routes the host mounts."
sidebar:
  order: 2
---

# Source map

A bug or a feature starts from the route the host mounts in `server/studio_host.py`, then follows the service it calls. Some directories hold components the Studio path does not use, and the last rows name them so their code is not mistaken for the running path.

| Directory or file | Role |
|---|---|
| `web/src/catalog` | Studio's interface and its client state. |
| `web/src/onboard` | The guided setup screens. |
| `server/app.py`, `server/studio_host.py` | The host, the local boundary and Studio activation. |
| `server/routes.py`, `server/readiness*.py`, `server/ladder.py` | Setup, readiness and the setup ladder. |
| `engine/core/db.py`, `server/studio_schema.py` | Catalog connections, the schema and its migrations. |
| `engine/core/schemas.py` | The request models behind every Studio route. |
| `engine/core/routes` | Cards, scenes, images, jobs, metadata, labels, wardrobe, drop-ins, keywords, prompt overrides, the Recipe Workshop and LoRAs on your pod. |
| `engine/core/services/workshop.py`, `column_history.py`, `workshop_files.py` | The Recipe Workshop's grids, cells and remembered columns, and the files a renderer offers. |
| `engine/core/brief_lines.py` | The dice lines on a set's brief: checked when a theme loads, served by what they fit. |
| `engine/core/services/pod_loras.py`, `lora_installs.py` | LoRAs on your pod: the link lookup and its refusals, the list, and the install task. |
| `engine/core/services/assembly.py` | The labelled prompt layers. |
| `engine/core/services/jobs.py` | The job lanes, the workers and the generation chains. |
| `engine/core/services/prompt_rules.py`, `prompt_repair.py` | The deterministic prompt checks and repairs. |
| `engine/core/services/age_gate.py` | Subject eligibility. |
| `engine/core/genres.py` | Loading and validating theme packs. |
| `engine/core/providers` | The writer and ComfyUI adapters. |
| `engine/rendering` | Workflow graphs and renderer requirements. |
| `packages/rpg`, `packages/locales` | The RPG theme and the interface strings. |
| `installer` | Setup, the ComfyUI helper, theme installation and the managed RunPod installer. |
| `farm/runpod`, `infra/runpod` | RunPod control and the renderer image. |
| `farm/queue.py` | A separate ticket queue that the Studio render lane does not use ([Farm queue](../08-farm/queue.md)). |
| `server/worlds`, `worlds/` | The YAML world format read by setup's proof render ([World format](../04-worlds/index.md)). |

Keep interface changes in step with the request models in `engine/core/schemas.py` and the types in `web/src/catalog/types.ts`; `npm test` type-checks the browser against its declared contract.
