---
title: "Backup and restore"
description: "What the built-in backup contains, how it is verified, how a restore protects the current library, and what else a full recovery needs."
sidebar:
  order: 6
---

# Backup and restore

The built-in backup, BACK UP NOW in SETTINGS → DATA or `POST /api/studio/ops/data/backup`, runs while Castmaker keeps working ([ADR 0008](../adr/0008-verified-backups.md)). It writes a folder named by the UTC time under `studio/backups/`, holding a copy of `catalog.db` made with SQLite's backup API, the display pictures from `studio/renders` hard-linked where the disk allows and copied otherwise, and a `manifest.json` with the database's SHA-256 and size, the row counts of the main tables, and the number and total size of the pictures. Only one backup or restore runs at a time.

VERIFY recomputes the database checksum, runs SQLite's integrity check and compares the table counts with the manifest, which checks the stored database and leaves the picture files unread. A restore checks the pictures as well: after the swap, it verifies the live database the same way and compares the number of picture files with the manifest, and their contents are left unhashed.

## Restore

```mermaid
flowchart TD
  Request[Backup name, typed confirmation] --> Refuse{Any job queued or running?}
  Refuse -->|yes| Stop[Refused]
  Refuse -->|no| Before[Back up the current library]
  Before --> Workers[Stop Studio's workers]
  Workers --> Stage[Stage the database and pictures]
  Stage --> Swap[Swap them in behind a recovery marker]
  Swap --> Check{Restored database verifies?}
  Check -->|yes| Start[Restart the workers]
  Check -->|no| Rollback[Put the previous library back and verify it]
```

A restore needs the backup's name typed as confirmation and refuses while any job is queued or running. When Castmaker stops during a restore, the next start finds the recovery marker and finishes the recovery before Studio opens, and Studio stays closed with a message when the result cannot be verified. Keep the marker and the pre-restore backup in place when investigating a failure.

## What a full recovery needs

| Data | Where it is protected |
|---|---|
| Catalog records and choices | The built-in backup. |
| Display pictures | The built-in backup. |
| The renderer's originals, `studio/sources` | A copy of the library folder. |
| Connection settings and keys | A copy of the library folder, kept private. |
| Installed themes and RunPod records | A copy of the library folder. |
| The program | A new download of the same Castmaker version. |

The backup folder sits on the same disk as the library, so it protects against mistakes and damaged files and gives no protection against losing the disk. Copy backups, and the whole library folder when originals and settings matter, to another disk from time to time, and test a restore on a spare library before relying on it. [Settings and backups](../user-guide/settings.md#move-your-library-to-another-computer) covers moving a library to another computer.
