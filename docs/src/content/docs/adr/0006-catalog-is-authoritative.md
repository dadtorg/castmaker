---
title: "0006. The SQLite catalog is the authoritative record of the library"
description: "studio/catalog.db holds every record and decision, its schema is versioned, and only the explicit installation step migrates it."
sidebar:
  order: 6
---

# 0006. The SQLite catalog is the authoritative record of the library

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `server/studio_schema.py`, `server/studio_schema.sql`, `server/studio_modules.py`, `engine/core/db.py`, `server/studio_host.py` (process lock), `tests/suites/studio_schema.py`, `tests/suites/catalog_operations.py` |

## Context

The library holds cards, outfits, scenes, locations, shots, beats, labels, prompt history, jobs and render records, and many of those facts exist nowhere else: the choice of which render to keep, the history of a prompt, the cast of a scene. The rendered files sit beside the database, and a folder of image files cannot say which shot a file belongs to or why it was kept.

## Decision

`studio/catalog.db` is the authoritative record, and it refers to image files by path. The database runs in SQLite's write-ahead-log mode with foreign keys enforced. Its schema version is stored in SQLite's `user_version`, and the current version is 3. `server/studio_schema.py` owns the schema and its numbered migrations, and only the explicit Studio installation step applies them: it opens an immediate write transaction, makes a SQLite backup of a recognised older catalog, verifies that backup's integrity, version and schema objects, and applies the numbered changes in the same transaction. A catalog with an unrecognised version or an unexpected structure is refused and left untouched. Whenever Studio is probed or started, it checks the version, every expected table, index and trigger, and SQLite's `quick_check`.

One Castmaker process at a time may open a catalog. The host takes an operating-system file lock when Studio starts, and a second instance stops with a message naming the conflict.

## Consequences

Deleting or rebuilding the database loses the library even when every image file survives, so recovery depends on backups ([ADR 0008](0008-verified-backups.md)). Only the installation step creates or alters tables, so ordinary requests always run against a schema that the tests have exercised. A catalog migrated by a newer version cannot be opened by an older one, so an upgrade is a one-way step protected by the backup that the migration makes first. Two copies of Castmaker pointed at the same data folder, for example from two checkouts, stop at the second start instead of writing to the same files.

## Alternatives considered

- A disposable database rebuilt from per-image sidecar files was rejected because selections, labels and prompt history would then need a second storage format kept in agreement with the database.
- Creating or altering tables on demand inside request handlers was rejected because catalogs would drift into shapes that nobody tested.
