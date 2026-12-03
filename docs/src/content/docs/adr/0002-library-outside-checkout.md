---
title: "0002. The library lives outside the source checkout"
description: "Runtime data goes to FARM_DATA or a per-platform application-data folder, and the host refuses to start when that folder is inside the checkout."
sidebar:
  order: 2
---

# 0002. The library lives outside the source checkout

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `installer/runtime.py`, `server/app.py` (`startup_refusal`), `engine/core/services/backup.py`, `installer/themes/__init__.py`, `installer/managed/store.py`, `tests/suites/conformance.py`, `tests/suites/backup.py` |

## Context

A Castmaker checkout is software that a person replaces on every update, whether by downloading a new release folder or by pulling from Git. The library is a different kind of data: the catalog database, the rendered files, the saved connection settings and the records of rented machines accumulate over months and cannot be recreated from the source. SQLite also keeps a live database in three files, `catalog.db` with its `-wal` and `-shm` companions, which rely on file locks that only one machine understands, so a copy made by a file-sync service while the database is open can be inconsistent.

## Decision

Castmaker writes runtime data to the folder named by `FARM_DATA`, or to a per-platform default when that variable is unset: `~/Library/Application Support/castden` on macOS, `$XDG_DATA_HOME/castden` or `~/.local/share/castden` on Linux, and `%LOCALAPPDATA%\castden` on Windows. `installer/runtime.py` resolves the location and raises an error when it cannot resolve one, so a live database never lands in a folder the operator did not choose.

The host checks the resolved folder before it serves anything, and `startup_refusal` in `server/app.py` refuses to start when the folder lies inside the checkout, naming `FARM_DATA` as the setting that fixes it. The same check runs again before a backup, a restore and a theme installation, so no write path can place live data inside the source tree. On Windows, the managed-renderer CLI also refuses a `--data-dir` outside the signed-in user's profile, because that folder holds provider keys that other accounts on the machine could otherwise read.

## Consequences

Updating Castmaker means replacing the checkout and leaving the data folder alone, and a fresh checkout finds the existing library on its first start. A complete backup of an installation is a copy of the data folder, since the checkout contains none of the library. The runtime location is the one failure that the setup screens cannot report, because those screens are served by the host that would be writing there, and it is therefore the only condition that stops the host from starting. Keeping the live database out of a synchronised folder remains the operator's responsibility, since Castmaker can detect a folder inside the checkout and has no way to detect a folder managed by a sync service.

## Alternatives considered

- A `data/` folder inside the checkout, excluded by `.gitignore`, was rejected because an ignore rule has no effect on a sync service or on a person who deletes the folder to install a new release.
- Falling back to a guessed location when a platform variable is missing was rejected because it would put a live database somewhere the operator never chose.
