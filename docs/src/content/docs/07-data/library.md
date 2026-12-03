---
title: "The catalog database"
description: "What studio/catalog.db holds, how it is opened, what a render record proves, and what to keep for a defect report."
sidebar:
  order: 2
---

# The catalog database

`studio/catalog.db` is the authoritative record of the library: cards, outfits, scenes, cast, locations, beats, shots, renders, jobs, labels, prompt history, writer prompt overrides, settings, and the theme and writer configurations that records were written against. Much of that information exists nowhere else, such as which render was chosen or how a prompt read three edits ago. [ADR 0006](../adr/0006-catalog-is-authoritative.md) records why the catalog is the authoritative record and how its schema versions change. Never remove `catalog.db` to “reindex” an existing installation.

Every connection enables foreign keys and SQLite's write-ahead log, and one Castmaker process at a time may open a catalog. A copy of the live database is made with SQLite's backup API, which the built-in backup uses; copying `catalog.db` alone while it is being written can produce a damaged file. The `-wal` and `-shm` files beside it are part of the live database and stay with it.

## What a render record answers

A render row records its subject, its revision, the prompt and negative prompt it was drawn from, the composed prompt sent to the renderer, the recipe, the provider, the seed, the dimensions and the file path, and its publication record adds the SHA-256 and size of the display and source files. Those snapshots answer which instruction produced a given picture even after the current prompt has changed, and `package_versions` and `writer_configurations` keep the theme and writer settings that earlier jobs used. A render record supports a reproduction attempt; identical pixels also depend on the same model files, hardware and dependencies.

## For a defect report

A useful report names the resource and job ids, the relevant inputs, what was expected, what happened and the Castmaker version. `npm run trace` prints where the diagnostic log is and its last lines, and the log leaves out keys and bearer tokens, so its output can go into the report once `CASTDEN_TRACE=1` has recorded the problem. Remove unrelated private records before sharing anything, and never attach the database itself, since it holds the whole library.

See [Backup and restore](backup.md) and [Migrations](migrations.md).
