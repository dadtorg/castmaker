---
title: "0009. Concurrent edits are detected with record revisions"
description: "Every editable record carries a revision number, and a save based on an older revision returns 409 with the current record."
sidebar:
  order: 9
---

# 0009. Concurrent edits are detected with record revisions

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/schemas.py` (`base_rev`), `engine/core/routes/cards.py`, `engine/core/routes/scenes.py`, `engine/core/routes/images.py`, `engine/core/services/jobs.py`, `server/readiness.py` (`ConfigurationConflict`), `tests/suites/catalog_operations.py`, `tests/suites/studio_contract.py` |

## Context

Castmaker can be open in several browser tabs, and background jobs write fields and prompts while the operator is editing. When the last save simply wins, a tab holding an older copy of a card can overwrite a prompt that a job has just written, and nobody sees the loss.

## Decision

Editable records carry a `rev` column. Patch requests include the `base_rev` they were based on, and the engine updates a row with `UPDATE … WHERE id = ? AND rev = ?`, incrementing `rev` in the same statement. When no row matches, the route returns HTTP 409 with the code `conflict` and the current server record in the error detail, and the browser keeps both versions and shows CONFLICT: REVIEW so the operator can choose. Jobs that write fields record the revision they started from and compare it before saving their result. Connection settings follow the same rule with a configuration revision, so a stale setup tab cannot overwrite settings saved from another window.

## Consequences

A lost update becomes a visible conflict that the operator resolves, and repeating a stale request fails again until the client reads the current record. Integrations read a record, send its revision with every patch and handle a 409 by merging the two versions. After a network error the outcome of a write is unknown, so a client re-reads the record before repeating the request.

## Alternatives considered

- Saves where the last write wins were rejected because they discard work without any signal.
- Locking a record while an editor has it open was rejected because a closed tab or a crashed browser would leave the lock behind with nobody to release it.
