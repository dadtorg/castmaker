---
title: "API conventions and local security"
description: "Authentication, the error envelope and its codes, revision checks, long-running work and retries for every Castmaker route."
sidebar:
  order: 2
---

# API conventions and local security

These rules apply to every route in this reference. The route pages list each path, its handler, its request body and its success status; this page covers what they share.

## Authentication

The API's authentication scheme is none, because the host binds to localhost only: a local-first application's trust boundary is the operating system's own user session, rather than a token exchanged over a network. The address is the constant `127.0.0.1` in `server/app.py`, and no setting can change it ([ADR 0001](../adr/0001-loopback-single-operator.md)).

A middleware in `server/local_security.py` still guards every request against other web pages open in the same browser. It answers HTTP 403 with the code `forbidden` when the `Host` is not `localhost`, `127.0.0.1` or `::1`, when an `Origin` header names a different scheme, host or port, or when `Sec-Fetch-Site` reports a cross-site request. Forwarded headers never count as evidence of a trusted origin. A script on the same computer, which sends no `Origin`, passes these checks, and exposing the host through a proxy or tunnel would expose an unauthenticated control surface.

## Errors

Every failure uses one envelope:

```json
{"error": {"code": "invalid", "message": "A sentence naming the problem and the fix.", "detail": {}}}
```

| Code | Status | Meaning |
|---|---|---|
| `not_found` | 404 | The id in the path names nothing. |
| `invalid` | 422 | The request is shaped right and a value is wrong, or a required precondition such as a finished prompt is missing. |
| `conflict` | 409 | The write lost a race against a newer one; `detail.server` holds the current record. |
| `age_gate` | 409 | A person involved has no exact adult age of 21 or more; `detail.card` names the card. |
| `forbidden` | 403 | The local boundary refused the request. |
| `internal_error` | 500 | An unexpected failure. The message carries no internal values; re-read the resource before trying again. |

Routes raise only the four codes of the first four rows, and `server/app.py` refuses to construct an error with any other code. The last two rows come from the local boundary and from the handler for unexpected exceptions. The `message` is written for a person and names what to do next, while clients branch on `code`.

## Revisions

Editable records carry a `rev` number. A `PATCH` sends the `base_rev` it was based on, and the server applies it only when the record still has that revision; otherwise it answers `conflict` with the current record in `detail.server` ([ADR 0009](../adr/0009-record-revisions.md)). Merge the two versions and send the patch again with the new revision.

## Long-running work

Writing and rendering routes answer `202` with a job. The job is saved before the answer is sent, so a client that loses the connection can find it in `GET /api/studio/jobs`. Poll the jobs, then re-read the affected record when its job finishes ([Jobs](jobs.md)). A network error leaves the outcome of any request unknown, so a client re-reads the resource and the job list before repeating a request that creates records or starts provider work.

## Other conventions

Request and response bodies are JSON, except the media, export and download routes, which return files. Filtering and paging are specific to each list route, and its query parameters are listed in the route tables. The interactive OpenAPI pages are switched off; the request models in `engine/core/schemas.py` are the source of the tables in this reference, which `tools/docs_api/generate.py` writes from the running application.
