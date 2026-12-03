---
title: "0008. Backups are verified snapshots, and a failed restore rolls back"
description: "The built-in backup copies the catalog with SQLite's backup API together with the display renders, and a restore verifies its result and reverts on failure."
sidebar:
  order: 8
---

# 0008. Backups are verified snapshots, and a failed restore rolls back

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/services/backup.py`, `server/operations.py`, `server/studio_host.py` (recovery at start), `web/src/catalog/ops-panels.tsx`, `tests/suites/backup.py` |

## Context

The catalog is the only record of the library ([ADR 0006](0006-catalog-is-authoritative.md)), and copying a live SQLite file while it is being written can produce a damaged copy. Operators need a backup they can make from the application while it runs, and a restore that cannot leave them with a half-replaced library.

## Decision

SETTINGS → DATA offers BACK UP NOW, a verification action and RESTORE, served under `/api/studio/ops/data/backup` and implemented in `engine/core/services/backup.py`. A backup is a folder named by its UTC timestamp under `studio/backups`. It holds a copy of `catalog.db` made with SQLite's online backup API, the display renders from `studio/renders` hard-linked where the file system allows and copied otherwise, and a `manifest.json` that records the database's SHA-256 and size, the row counts of the main tables and the number and total size of the render files. Verification recomputes the database checksum, runs SQLite's integrity check and compares the table counts. Only one backup or restore runs at a time.

A restore refuses while any job is running and requires the operator to type the backup's name. It makes a new backup of the current catalog, stops Studio's workers, stages the database and renders, swaps them in behind a recovery marker and verifies the restored database. When that verification fails, it puts the pre-restore backup back and verifies it as well. When Castmaker stops in the middle of a restore, the next start finds the marker and completes the recovery before Studio opens, and Studio stays closed when the result cannot be verified.

## Consequences

An operator can protect the library with one action, and a failed restore returns them to the state they started from. The backup lives in the same data folder and on the same disk, so it protects against mistakes and damaged files and gives no protection when that disk is lost, which leaves copying the backup elsewhere as a manual step. A backup contains neither `studio/sources` nor connection settings, credentials, theme releases or model files, and verification checks the database while leaving the render files unhashed. Hard links keep backups small on one volume, and they are safe because a render file is never modified after it is written.

## Alternatives considered

- Copying the database file directly was rejected because a copy taken during a write can be inconsistent, while the backup API produces a consistent snapshot of a running database.
- Restoring in place without a pre-restore backup was rejected because a restore that failed halfway would leave the operator with neither the current library nor a working copy of the backup.
