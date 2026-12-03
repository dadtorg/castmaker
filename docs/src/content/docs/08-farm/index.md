---
title: "Rendering topologies"
description: "Where the renderer can run relative to Castmaker, what stays local in each arrangement, and how a rented renderer is managed."
sidebar:
  order: 1
---

# Rendering topologies

Castmaker keeps its catalog, its job workers and its settings on the operator's computer, and it sends rendering work to one ComfyUI endpoint. That endpoint can run on the same computer, on another computer the operator controls, or on a machine rented from RunPod, and only the path of the render requests changes between them.

```mermaid
flowchart LR
  Browser[Browser] --> Host[Castmaker on 127.0.0.1]
  Host --> DB[(Catalog and pictures)]
  Host --> Endpoint{ComfyUI endpoint}
  Endpoint --> Local[Same computer]
  Endpoint --> Remote[Another computer]
  Endpoint --> Rented[Rented RunPod machine]
  Managed[Managed installer and watchdog] -. prepares and guards .-> Rented
```

| Arrangement | What changes | What stays local |
|---|---|---|
| Same computer | ComfyUI shares the computer's GPU and memory. | Everything. |
| Another computer | The address, its token and its model preparation. | The catalog, the pictures, the settings and the jobs. |
| Rented RunPod machine | Renting, the machine's deadlines and RunPod's charges. | The catalog, the pictures, the settings and the jobs. |

Castmaker's own host stays bound to 127.0.0.1 in every arrangement, and connecting a remote renderer never makes the library reachable from the network ([ADR 0001](../adr/0001-loopback-single-operator.md)). Renders travel as requests and results, so the renderer never needs the catalog, and the live database stays on a local, unsynchronised disk.

## A rented renderer

The managed installer in `installer/managed`, driven from setup or from `npm run setup -- runpod`, plans the storage and compute, checks the spending limits, prepares a network disk with the models, rents the renderer and qualifies it with test pictures ([Managed installation](../../../../managed-installation.md)). The machine holds an idle deadline and an absolute deadline of its own, renewed only while a visible Castmaker tab is open, and a local watchdog checks the account and the limits ([ADR 0016](../adr/0016-rented-machine-deadlines.md)). Only the renderer release recorded as qualified can be rented ([ADR 0015](../adr/0015-locked-renderer-inputs.md)).

| Stage | Evidence |
|---|---|
| Plan | The account check, the capacity found and the limits shown before anything is created. |
| Disk | The preparation task's progress and its verified model downloads. |
| Renderer | The machine's status, then setup's readiness and file checks. |
| Qualified | The test pictures and their receipts. |
| Stopped | Castmaker's confirmation that RunPod released the machine. |

Closing the browser stops the lease renewals, and the machine then releases itself at its idle deadline; STOP releases it at once. The network disk stays on the account and keeps its monthly storage charge until it is deleted at RunPod. Writer charges are separate from both.

See [Connecting another renderer](adding-a-machine.md), [Recipes and renderer requirements](recipes.md) and [Rendering and capacity](../05-backend/engines.md).
