---
title: "Interface localisation"
description: "Where interface strings live, how a key resolves to text, and why translation never changes stored values or prompts."
sidebar:
  order: 4
---

# Interface localisation

Castmaker translates what a person reads and leaves stored values and prompt text in the theme's own language ([ADR 0005](../adr/0005-labels-translate-values-stay.md)). Strings live in three places, each looked up by a stable key.

| Strings | File | Languages |
|---|---|---|
| The setup screens | `core/locale/en.yaml`, served by `GET /api/locale/core` | English |
| Studio's interface | `packages/locales/<code>.json` | English, Arabic, Chinese (Simplified), French, German, Hindi, Japanese, Portuguese, Russian, Spanish |
| A theme's labels | `packages/<theme>/locale/<code>.json`, or the theme's `locale/` folder once installed | The languages the theme provides |

Buttons and error messages translate once, in core, and are shared by every theme rather than repeated inside each one; a theme's files hold only its own labels, such as its nouns and its field names.

## How a key resolves

`engine/core/i18n.py` resolves a key for a requested locale by trying the locale itself, then its base language (`pt` for `pt-BR`), then English. At each step it looks in the theme's table before the core table, so a theme can rename a label without copying the rest. A key that resolves nowhere in this chain renders as the key itself, visibly, in every environment including production, so a missing translation is something a person notices on screen rather than a gap discovered later by comparing two language files line by line. Each core table names its language and its text direction under `_meta.name` and `_meta.dir`, and Studio's metadata returns the locale, its direction and the available locales, which lets Arabic render right to left.

The browser mounts before its strings arrive, so a failed request shows keys instead of a blank page, and `web/src/i18n.ts` holds no English fallback of its own. Studio keeps the chosen language in local storage under `castden.locale`.

## Labels, keys and values

A theme's option has a stored value and a translated label. The value is what the catalog saves and what enters the prompt layers, in the theme's language; the label is what the form shows. Changing the interface language therefore changes no card's category, no stored choice and no prompt, and a translator can change a label without affecting existing work. Tests for a new language cover missing keys and an unsupported locale falling back to English.
