---
title: "World locale files"
description: "Which world fields are locale keys, how a world's locale folder is checked at load, and why prompt text never enters a translation."
sidebar:
  order: 8
---

# World locale files

A world translates its own labels in a `locale/` folder beside its six blocks, holding one YAML file per language named by its code, such as `en.yaml` or `fr-CA.yaml`. Each file is a flat mapping from a locale key to a non-empty string, and the loader ignores files that do not end in `.yaml` or `.yml`. A key such as `HAIR_LENGTH_WAIST` exists only inside a world's own tree, because only that world's Form uses it, so two worlds never compete for one key. Studio's interface text and theme labels use separate string tables ([Interface localisation](../06-frontend/localisation.md)), and editing a world's locale file changes nothing on a Studio screen.

## Which fields are keys

Six kinds of field hold a locale key: an axis `label`, a group `label`, an option `label`, a detail field's `label` and `placeholder`, and the ladder's `name`. Every other string in a world is taken literally, including Identity's eleven fields and a rung's seven clauses, so a translated world writes its own words into those fields. The RPG world references 83 keys, and its English file defines exactly those 83, from `LADDER_NAME: Peril` to the label of every option.

## The load check

The loader collects every key the world references and requires each one in `locale/en.yaml`, the world's default locale. A world that references keys and has no English file is refused, since every label would otherwise print as its own key and read as a broken install. A key that exists nowhere in the chain is a validation failure at world-load time, for the same reason a missing bank reference is. The refusal lists up to eight of the missing keys.

The format's lookup order for a label is the requested regional locale, such as `fr-CA`, then its base language, `fr`, then the world's English file, which the load check guarantees can answer. No screen in this version displays a world's labels, so the load check is the part of this order that runs.

## Prompt text stays in English

An option's `value`, Identity's `subject_noun` and `subject_noun_plural`, and every clause in a Grammar prose map carry no locale key in any world or language. They are prompt text, and the sentence Grammar assembles from them goes to a renderer that reads English, so a translated clause would change the picture. A French world therefore translates what a person reads on screen and keeps the words a picture is made from in English.
