---
title: "YAML world format"
description: "What a world folder holds, which parts of Castmaker read it today, and how the loader accepts a world whole or refuses it with the file and field at fault."
sidebar:
  order: 1
---

# YAML world format

A **world** is a folder of six YAML files under `worlds/<name>/` that names a genre's subjects, lists the attributes a subject is built from, and states how those attributes become the sentence a picture prompt opens with. The package `server/worlds/` reads the format, and `worlds/rpg/` is the one world in the repository. Studio's cards, outfits and scenes take their vocabulary from installed themes instead ([Themes](../../../../themes.md)), so a folder added under `worlds/` installs nothing in Studio.

Two parts of Castmaker read the format in this version. Setup's proof render (`POST /api/setup/proof-render`) uses it when no renderer mode has been saved: it loads every world, takes the first by name, composes the identity sentence for a subject aged 21 with the first option of every axis, and renders that sentence with the recipe whose name sorts first in the farm recipe bank. When `SETUP_RENDERER_MODE` is `local` or `rented`, the proof renders through the RPG theme instead and reads no world file. The farm's drop-in reader (`farm/dropin.py`) also accepts a `world` document carrying the six blocks, and the setup server reads and repairs one without applying it, because setup applies recipe packs only.

## The six blocks

| Block | Decides | Checked against the other blocks |
|---|---|---|
| [Identity](identity.md) | The eleven names: subject nouns, page titles, labels, and the noun a prompt opens on | Nothing. Doctrine and Grammar refer to it. |
| [Form](form.md) | The axes a subject is built from, their options, and free-text detail fields | A bank must resolve to a file inside the worlds root. |
| [Grammar](grammar.md) | The order of the identity sentence's clauses, and the English clause for each value | Every slot names an engine composer, and a composer that reads Form keys needs at least one of them defined; every prose map names a Form key. |
| [Doctrine](doctrine.md) | The writer's register, boundary and presentation for the genre | Its subject noun must be Identity's `subject_noun`. |
| [Ladder](ladder.md) | The progression dial's name and its rungs | Rung levels run from 1 with no gap. |
| [Gates](gates.md) | Which engine gates the world names, and how high it sets the age floor | Every id must exist in the engine's gate registry. |

The loader reads the blocks in this order, which `schema.BLOCKS` fixes. Identity comes first because Doctrine quotes its subject noun, and Gates comes last because no other block depends on it. None of the six contains code: every behaviour, from joining clauses to applying a gate, belongs to the engine, and a world supplies the data that behaviour reads. The [schema reference](schema.md) lists every field of every block in one place.

## Loading a world

```mermaid
flowchart LR
  Folder[One folder under worlds] --> Files[Six files and an optional locale folder]
  Files --> Parse[Strict YAML parse]
  Parse --> Alone[Each block checked alone]
  Alone --> Together[Banks, slots, prose maps and locale keys checked together]
  Together --> World[Compiled world]
  Files -. refused .-> Reason[Refusal naming the file and field]
  Parse -. refused .-> Reason
  Alone -. refused .-> Reason
  Together -. refused .-> Reason
```

A world folder holds exactly the six files and an optional `locale/` folder. Any other file or folder refuses the world by name, because nothing would read it and its author would believe it was in effect; names beginning with a dot are ignored, so a `.DS_Store` left by the Finder refuses nothing. Each file must be UTF-8 and is parsed with PyYAML's safe loader, which constructs no Python objects from tags. A key written twice in one mapping refuses the world with its line number, since YAML would otherwise keep the second value silently.

Each block then goes through its own checker in `server/worlds/schema.py`. A key the checker does not recognise is refused, because it is either a typo that leaves the intended field unset or a field from a newer engine that this one cannot honour. Every string field is required and must be non-empty, and no field has a default, so a world never loads with a word the genre's author did not choose. `gates.yaml` is the one block that may be empty, for the reason [Gates](gates.md) explains. The cross-block checks in `server/worlds/loader.py` and `server/worlds/grammar.py` run last, and every failure raises `WorldValidationError` with the file and the field in its message.

## Whole or absent

A world that fails validation is absent rather than partly loaded, since a form assembled from half a schema would silently offer axes with no prose map behind it. The defect would surface much later, as one sentence with a hole in it on one attribute nobody retested, after records had been built against the world. `load_world()` therefore returns a compiled, immutable `World` or raises, and it never repairs a file or fills in a block.

`load_registry()` loads every subdirectory of the worlds root except `banks/` and names beginning with a dot. It returns two mappings: `worlds`, holding every world that loaded, and `refused`, holding each world that did not with its reason. `summary()` states both, for example "1 worlds loaded: rpg." or a line ending "1 REFUSED: broken.", so a refusal is reported instead of looking like a missing folder. The folder listing is the whole registry and no other list names a world, which makes adding a world a matter of creating a folder and removing one a matter of deleting it. The proof render calls `load_registry()` on every request, so an edited file takes effect on the next proof.
