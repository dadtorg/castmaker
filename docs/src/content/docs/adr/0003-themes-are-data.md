---
title: "0003. Themes are data packs that cannot add code or change the safety floor"
description: "A theme is a set of bounded JSON files pinned by a SHA-256 digest. It selects gates from the engine's registry and has no way to run code or lower the adult-age floor."
sidebar:
  order: 3
---

# 0003. Themes are data packs that cannot add code or change the safety floor

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-10-11 |
| Enforced by | `installer/themes/__init__.py`, `engine/core/genres.py`, `tests/suites/theme_installation.py`, `tests/suites/theme_readiness.py` |

## Context

A theme gives Castmaker its vocabulary, its form fields, its writing guidance, its render recipes and the list of model files those recipes need. RPG ships with the application, and other themes can be installed into the data folder by their publishers. Theme files are written by people outside the project, so everything a theme can express has to be safe to load even when its author made a mistake, and the checks that protect people in generated images have to hold whatever a theme's files say.

## Decision

A theme consists of data files and nothing that runs. The installer in `installer/themes` accepts a directory holding four required JSON files (`genre.json`, `recipes.json`, `requirements.json` and `install.json`), the optional `compiler.json`, `keyword_shortlist.json`, `runtime.json` and `prompts.example.json`, and per-language files under `locale/` and deck files under `decks/`. It rejects links and every file it does not recognise, which excludes scripts, hooks and archives, and it limits each file to 4 MB and the whole bundle to 24 MB. The operator supplies the SHA-256 digest of the publisher's `theme.json` manifest from a channel they trust, and the installer refuses a manifest with a different digest or files that differ from the manifest. Verified files are staged under `themes/releases/<theme>/<digest>` in the data folder, validated as a package, and selected by an atomic update of the theme registry. The files are verified again every time the application loads them. RPG belongs to the application and changes only with an application release.

The engine keeps the safety rules. A theme lists its gates by identifier, and `engine/core/genres.py` refuses any identifier outside its registry of `minimum_age`, `cast_isolation` and `no_injury`, so a new safety property always arrives as an engine change. The adult-age floor of 21 has no theme field. A theme declares whether its subjects are people, creatures or objects, an undeclared class counts as people, and a creature or object theme must store no age on its subjects ([ADR 0013](0013-adult-age-gate.md)). A theme's recipes join one recipe bank beside RPG's, and the installer refuses a recipe identifier that another theme already defines, so one theme cannot replace another theme's recipes. A theme's optional `compiler.json` adjusts the engine's wording tables for every theme while it is installed, because the engine reads one profile, and those tables take effect when Castmaker next starts.

## Consequences

Installing a theme needs its publisher's digest and a command-line step, and the browser offers no theme store. A theme changes what Castmaker writes and renders only through fields the engine already understands, so a publisher who needs a new capability asks for an engine change. Installing a theme downloads no model files at that moment. The server puts them on the managed drive afterwards, within the consent recorded at installation ([ADR 0020](0020-themes-bring-their-models.md)), and the renderer checks each recipe's files the next time it connects. A failed installation leaves the previously selected release and the whole catalog untouched, and a release directory modified after installation fails verification when it is next loaded.

## Alternatives considered

- Themes as Python plug-ins were rejected because loading one would run a stranger's code with the operator's credentials.
- An age floor configured per theme was rejected because a missing or careless value would change who can be depicted.
- Trusting a digest shipped inside the downloaded bundle was rejected because a hash that travels with the files proves only that the files match themselves.
