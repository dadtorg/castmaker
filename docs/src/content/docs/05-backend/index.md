---
title: "What the server owns"
description: "The division of work between the local host and the engine, and the path a request takes through them."
sidebar:
  order: 1
---

# What the server owns

Castmaker's server has two parts. The host, under `server/`, owns the local boundary, setup, readiness, theme installation and the documentation; the engine, under `engine/`, owns the catalog, prompt assembly, the writer and render jobs and the picture files. The host mounts the engine's routes under `/api/studio` and supplies it with the live writer and renderer.

| Owner | Responsibilities |
|---|---|
| `server/app.py` | The ASGI application, the loopback binding, the local-boundary middleware, the error envelope and the static files. |
| `server/studio_host.py` | Studio activation, the single-process lock, the live writer and renderer, and route mounting. |
| `server/readiness.py`, `server/readiness_store.py` | Saved connection settings and readiness observations. |
| `server/operations.py` | The operations routes behind SETTINGS. |
| `engine/core/routes` | Request validation and catalog operations. |
| `engine/core/services` | Assembly, the writer and render jobs, backups, drop-ins and publication of pictures. |

## The path of a request

A draft edit is validated against its request model, checked against the record's revision and written to the catalog in one transaction, so editing works while the services are disconnected. A generation request is checked for the cast's eligibility, saved as a job, and answered with `202`. A worker in the writer or render lane claims the job, the host confirms that every service is ready and that the settings have not changed, and only then calls the provider ([ADR 0012](../adr/0012-readiness-expires.md)). The result is saved in the catalog, and the browser learns about it by polling the jobs.

See [Source map](modules.md), [Jobs](jobs.md) and the [API conventions](../09-api/conventions.md).
