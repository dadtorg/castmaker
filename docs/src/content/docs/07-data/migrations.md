---
title: "Catalog installation and migrations"
description: "How the catalog schema is versioned, when it is upgraded, and what protects an upgrade."
sidebar:
  order: 4
---

# Catalog installation and migrations

`server/studio_schema.py` owns the catalog's schema and its numbered migrations, and the schema version lives in SQLite's `user_version`. The current version is 16. Version 2 added `images.wearing` and `scenes.emotional_reach`, version 3 added `outfits.key_art` and `scenes.key_art`, version 4 added the casting and deck columns, version 5 keeps set numbers from being handed out again after a removal, version 6 added the Recipe Workshop's grids, its lab renders and minted recipes, version 7 keeps a floor under set numbers, version 8 added the Workshop's column history, version 9 added `images.head_off`, version 10 lets a Workshop grid hold cards or outfits as its rows, version 11 lets a Workshop grid hold rows of typed prompts, version 12 lets a typed prompt stand without a character, version 13 added `scenes.set_variant` for a set's text version, version 14 added the official locations (`places`), version 15 added a set's written scenes (`scene_novels`) and `images.worn`, what a frame says she wears, and version 16 added `render_tags`, what the DATASET page's tagger read in a frame ([ADR 0006](../adr/0006-catalog-is-authoritative.md)).

Two steps change the schema. Studio's installation step, OPEN STUDIO in setup or `POST /api/modules/rpg/install`, creates it for a new library and upgrades an older one. The server's start does the same for a library Studio was already installed on, so `npm start` after an update upgrades the library by itself and prints "Castmaker updated your library for this version. Your work is kept." When that upgrade fails, the terminal says why, the library stays as it was, and setup offers the repair. For a catalog at versions 1 to 9 the upgrade opens an immediate write transaction, saves a SQLite backup next to the database as `catalog.db.v<N>-backup-<id>.sqlite3`, verifies that backup's integrity, version and schema objects, and applies the numbered changes in the same transaction. At the current version it adds any missing index or trigger and refuses any other difference. A catalog with an unknown version or an unexpected structure is refused and left untouched.

Whenever Studio is probed or started, it checks the version, every expected table, index and trigger, and SQLite's `quick_check`, and it reports a catalog that needs repair or a newer Castmaker without changing it. `npm run setup` prepares the program and never touches the schema, and theme installation never changes the catalog.

An upgraded catalog opens only in the new version or later ones. Before upgrading a valuable library, keep a backup made from SETTINGS → DATA and the previous program folder until the new version has been checked, and never apply SQL by hand to a catalog whose version looks close.
