---
title: "0005. Only interface labels change with the interface language"
description: "Stored values and prompt text stay in the theme's own language whichever language the interface shows."
sidebar:
  order: 5
---

# 0005. Only interface labels change with the interface language

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `server/catalog_metadata.py`, `engine/core/genres.py`, `packages/locales/`, `web/src/catalog/index.tsx`, `tests/suites/catalog_metadata.py` |

## Context

The interface ships in ten languages, and a theme can add translated labels for its own fields. The values a person selects on a card or an outfit are stored in the catalog and copied into the prompt layers, and a prompt is tested against a renderer and its models in the language it was written in. If a translated label were stored, the same selection would produce different records and different prompts depending on the language the person happened to use that day.

## Decision

Castmaker separates what a person reads from what the catalog stores and what the writer and the renderer receive. Interface strings come from `packages/locales/<language>.json` and theme labels from each theme's `locale/<language>.json`, and both are looked up by key when a screen is drawn. The option values a theme declares are stored as declared and enter the prompt layers as declared, in the theme's own language, which is English for RPG. Studio metadata returns the active locale, its text direction and the list of available locales, so right-to-left interfaces work without changing any stored value. The browser keeps the chosen language in local storage under `castden.locale`.

## Consequences

Two operators who make the same selections produce the same records and the same prompt layers in any interface language. A translator can change a label without any effect on existing work or on the prompts that later renders use. A theme that wants prompts in another language has to be written in that language, and its prompts then need their own testing against the renderer. Free text that the operator types, such as a brief, reaches the writer exactly as typed.

## Alternatives considered

- Translating option values together with their labels was rejected because stored records and prompts would then depend on the interface language.
- Translating saved prompts on demand was rejected because it would rewrite the record of how an existing render was produced.
