---
title: "Where data lives"
description: "The library folder, what each part of it holds, and why it stays outside the program folder."
sidebar:
  order: 1
---

# Where data lives

The Castmaker folder holds the program and the bundled RPG theme. Everything that accumulates while it runs, the catalog, the pictures, the backups, the saved settings and the records of rented machines, lives in a separate library folder named by `FARM_DATA` or by the platform's application-data default ([Configuration](../11-operations/configuration.md#library-location)).

## Outside the source tree

The host refuses to start when the library folder is inside the Castmaker folder, and backups and theme installations refuse in the same case ([ADR 0002](../adr/0002-library-outside-checkout.md)). An update replaces the program folder, so a library inside it would be deleted with the old version. The live database also needs a folder that no file-sync service replicates: SQLite keeps it in three files, `catalog.db` with its `-wal` and `-shm` companions, which rely on file locks that only one computer understands.

## Studio's files

```text
<library folder>/
  studio/
    catalog.db       the catalog: records, relationships, prompts, jobs and choices
    renders/         display copies of every picture
    sources/         the renderer's original files
    previews/        gallery previews, rebuilt on demand
    backups/         backups made from SETTINGS → DATA
  readiness/         setup's saved connections and readiness observations
  bootstrap/         setup's private Python environment
  managed/           RunPod credentials, runs and receipts
  themes/            installed theme releases and their registry
```


```mermaid
flowchart LR
  Provider[Renderer output] --> Source[studio/sources original]
  Source --> Display[studio/renders display copy]
  Display --> Row[(renders row in catalog.db)]
  Row --> Gallery[Studio media routes and gallery]
  Row --> Backup[Backup snapshot]
  Display --> Backup
```

The catalog is the authoritative record of the library ([ADR 0006](../adr/0006-catalog-is-authoritative.md)). Picture files cannot rebuild it, since they carry no record of which shot they belong to or which one was chosen, and the catalog cannot rebuild the pictures, since a seed does not guarantee the same pixels on another setup. A complete backup therefore keeps both ([Backup and restore](backup.md)).

See [The catalog database](library.md), [Render files](files.md), [Migrations](migrations.md) and [Retention and deletion](retention.md).
