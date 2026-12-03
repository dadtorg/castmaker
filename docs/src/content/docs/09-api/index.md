---
title: "HTTP API"
description: "Every route Castmaker serves, grouped by what it works on, with the rules they share."
sidebar:
  order: 1
---

# HTTP API

The API is rooted at `http://127.0.0.1:8421/api`, or at the port the launcher printed when 8421 was taken. Studio's catalog routes live under `/api/studio`, and setup, readiness and the host's own routes sit directly under `/api`. [Conventions](conventions.md) covers authentication, the error envelope, revisions and long-running work.

| Page | Routes |
|---|---|
| [Cards](cards.md) | Characters: create, edit, write, render portraits, export and archive. |
| [Outfits](outfits.md) | Outfits under a card: create, edit, write, render plates and archive. |
| [Scenes](scenes.md) | Scene sets, their cast, locations, beats and plans, and the actions that produce, stop, copy and merge them. |
| [Images](images.md) | Shots, their renders and prompt history, the gallery, and the picture files. |
| [Jobs](jobs.md) | The durable writing and rendering jobs: list, retry and dismiss. |
| [Library tools](library.md) | Labels, writer prompt overrides, keywords, the wardrobe view and drop-in documents. |
| [Metadata and themes](worlds.md) | Theme vocabulary and schemas, writer models, theme readiness, Studio status and interface strings. |
| [Setup and readiness](setup.md) | The guided setup, connection checks, rented renderers, diagnostics and the host's health check. |
| [Operations](operations.md) | Renderer status, data reports, clean-up, backups and restores, and performance measurements. |

The route tables on these pages are generated from the application by `python tools/docs_api/generate.py`, so they list every mounted route with its handler, request model, query parameters and success status. The prose around them explains the behaviour that a route table cannot show.

## What changes the outcome of a request

Reading and editing work while the writer and the renderer are disconnected. Actions that write or render check the cast's eligibility first ([ADR 0013](../adr/0013-adult-age-gate.md)) and answer `202` with a job, and the job itself checks that both services are ready before it calls them ([ADR 0012](../adr/0012-readiness-expires.md)). Several routes behave differently depending on their options: copying a scene, adding shots and applying a drop-in document can be local edits or can start writing and rendering, and the route pages say which option does what.
