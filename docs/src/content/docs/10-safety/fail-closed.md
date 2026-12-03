---
title: "Refusals and recovery"
description: "How Castmaker refuses when something is missing or wrong, why it starts without credentials, and which settings source wins."
sidebar:
  order: 3
---

# Refusals and recovery

A missing or invalid prerequisite always produces a refusal that names it, and never an action that quietly proceeds without it. Absent credentials deny, an input that could not be read counts as unchecked, and no environment, whether a development machine or a test run, has a switch that relaxes a check.

| Failure | Behaviour |
|---|---|
| The library folder is inside the Castmaker folder, or cannot be resolved | The host refuses to start and names `FARM_DATA`. |
| A setting that cannot be parsed, such as a malformed `CASTDEN_MEDIA_ORIGIN` | The host refuses to start and names the value. |
| A missing or unconfirmed writer or renderer setting | Setup shows the stage as not ready, and every writing or rendering job refuses before calling the provider. |
| An unrecognised catalog schema | The catalog is left untouched and Studio asks for a compatible version or a repair. |
| A person without an exact adult age | Writing, rendering and casting refuse with the code `age_gate`. |
| A style missing a model file or a node | That style refuses and names the file; the other styles render. |
| A media path outside the renders folder | The request is refused. |
| A request from another web page in the browser | The local boundary answers 403. |

## Why Castmaker starts without its credentials

Castmaker starts on a machine where nothing is configured, because the setup screens that collect the writer and renderer settings are served by the same process; a host that refused to start until those settings existed would close the only way to provide them. Starting the host grants no provider access: each missing setting appears in setup as a stage that is not ready, with its fix, and every job that needs a provider checks for a current, ready observation made under the current settings before it calls anything ([ADR 0012](../adr/0012-readiness-expires.md)). The library location is the one setting checked before start-up, since the setup screens cannot report a problem with the folder the host would write to.

A value that cannot be parsed is treated differently from a missing one: no interpretation of it is safe, so the host refuses to start and names the value, and the operator corrects that line without needing anything from the running program.

## One setting, three sources

A setting such as `RUNPOD_API_KEY`, `CIVITAI_TOKEN` or one of the writer's settings can come from three places, and `installer/environment.py` applies them in this order, each overriding the one before:

1. `.env` in the Castmaker folder.
2. The environment of the terminal that started Castmaker.
3. A value saved through setup, held privately in the library folder, which always wins.

The saved value wins so that a key corrected in setup takes effect even when an old value lingers in a shell profile or in `.env`. Setup and its diagnostic report name, by key only, any lower source that still holds a different value, because such a leftover is a value nobody is using. A required setting that resolves from none of the three produces the same refusal whichever source was expected to supply it.

## Recovery keeps the evidence

A refusal leaves drafts, records and files as they were. A failed restore returns the library to its previous state or keeps Studio closed, a lost reply from RunPod is reconciled before anything is repeated, and an interrupted render waits for a person to retry it. Tests for these rules check both the refusal and the absence of its side effect ([Boundary tests](../12-testing/boundary-tests.md)).
