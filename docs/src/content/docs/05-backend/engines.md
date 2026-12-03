---
title: "Rendering and capacity"
description: "How a render reaches ComfyUI: the live renderer, per-style readiness, the render lane and the concurrency limit."
sidebar:
  order: 5
---

# Rendering and capacity

Studio renders through the host's `LiveRenderer`, which freezes the verified renderer address and token for each request and sends the recipe's workflow to ComfyUI. Before sending, it checks the chosen style: a style from an installed theme is checked against that theme's compatibility with the connected renderer, and an RPG style that lacks a model file or a node is refused with a message naming what is missing, while the other styles keep working.

Two limits govern how many renders run together. The render lane runs up to five jobs at once, and the engine's limiter lets `CASTDEN_COMFY_CONCURRENCY` requests (default 1) reach ComfyUI together, which matches a single GPU running one workflow at a time. Raising the limit helps only when the renderer can actually run workflows in parallel; it adds no GPU memory.

| Condition | Response |
|---|---|
| Renderer disconnected | Reconnect in setup and run the renderer check. |
| A style lacks a model file or node | Install the named file, or choose another style. |
| Jobs wait behind capacity | Let them finish before raising the concurrency limit. |
| The renderer returns an error | Read the job's error and fix that cause before retrying. |

The render lane belongs to the application process and talks to one configured ComfyUI endpoint, which can be on this computer, another computer or a rented RunPod machine ([Rendering topologies](../08-farm/index.md)). A render that was running when Castmaker stopped becomes an error at the next start and waits for an explicit retry ([Jobs](jobs.md)).
