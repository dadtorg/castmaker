---
title: "Architecture at a glance"
description: "The processes and folders that make up Castmaker, who owns which responsibility, and the path a request takes from the browser to a provider and back."
sidebar:
  order: 2
---

# Architecture at a glance

Castmaker is one Python process and one browser application. The process is a FastAPI application bound to `127.0.0.1`, which serves the browser application from `web/dist`, the setup and readiness routes under `/api`, Studio's routes under `/api/studio`, the pictures through the media routes, and this documentation at `/docs/`. Inside it, the engine runs the writer and render workers that call the external services. The catalog, the pictures and the settings stay in the data folder on the same computer, and the writer and renderer are reached over HTTP.

```mermaid
flowchart TB
  subgraph Computer["The person's computer"]
    direction TB
    Browser[Browser: setup and Studio] --> Host["Castmaker process on 127.0.0.1"]
    Host --> Engine[Engine routes and job workers]
    Engine <--> DB[(Catalog database)]
    Engine --> Files[Render files]
  end
  subgraph Services["Configured services"]
    direction LR
    Writer[Writer: OpenAI-compatible API]
    Comfy[Renderer: ComfyUI]
  end
  Engine <-->|writing tasks and results| Writer
  Engine <-->|workflows and pictures| Comfy
```

## Who owns what

| Component | Responsibility | Source |
|---|---|---|
| Browser application | Setup screens, Studio, the job dock, the gallery and SETTINGS | `web/src/main.tsx`, `web/src/onboard`, `web/src/catalog` |
| Host | The local boundary, setup, readiness, theme readiness, Studio activation, the media routes and the documentation | `server/app.py`, `server/routes.py`, `server/readiness.py`, `server/studio_host.py` |
| Engine | Catalog operations, prompt assembly, the writer and render jobs, backups and drop-ins | `engine/core` |
| Rendering | Workflow graphs built from recipes and sent to ComfyUI | `engine/rendering`, `engine/core/providers` |
| Themes | Vocabulary, forms, writing rules, recipes and model requirements | `packages/rpg`, installed themes in the data folder |
| Installer | Setup's checks, theme installation, local ComfyUI preparation and the managed RunPod installer | `installer/` |
| Farm | Recipes, the RunPod client, the farm's drop-in reader and its ticket queue | `farm/` |
| Rented machine image | The renderer image, its agent and its deadlines | `infra/runpod/` |

The [source map](../05-backend/modules.md) lists the modules inside `server/` and `engine/`, and [What the server owns](../05-backend/index.md) divides the work between the host and the engine.

## The path of a request

An edit is saved in one database transaction and works while the services are disconnected. A request to write or render is checked for eligibility, saved as a job and answered at once, and a worker calls the provider only after confirming that both services were verified recently under the current settings. [What the server owns](../05-backend/index.md) follows a request through these steps, and [Durable jobs and recovery](../05-backend/jobs.md) covers the job states and restarts.

Rendering goes directly from the engine to ComfyUI. The farm's ticket queue in `farm/queue.py` is a separate tool for batch work across machines, and Studio's jobs never pass through it ([The farm ticket queue](../08-farm/queue.md)). A renderer on another computer or a rented machine changes only where those requests go, and the Castmaker process stays bound to `127.0.0.1` in every arrangement ([Rendering topologies](../08-farm/index.md)).
