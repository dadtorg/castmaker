---
title: "World schema reference"
description: "Every field of the six YAML world blocks with its type and whether it is required, followed by the smallest complete world the loader accepts."
sidebar:
  order: 9
---

# World schema reference

This page lists every field the six blocks accept, with its type and whether a world must supply it. A key missing from these tables is refused wherever it appears, and every string must be non-empty. "Locale key" marks a field resolved through the world's locale files ([World locale files](localisation.md)); every other string is used as written. `server/worlds/schema.py` checks each block alone, and `server/worlds/loader.py` and `server/worlds/grammar.py` check the references between blocks.

## Identity

| Field | Type | Required |
|---|---|---|
| `noun`, `noun_plural` | string | yes |
| `wall_title`, `page_label` | string | yes |
| `wardrobe_label`, `outfit_noun`, `scene_word` | string | yes |
| `age_label`, `look_label` | string | yes |
| `subject_noun`, `subject_noun_plural` | string, English prompt text | yes |

## Form

| Field | Type | Required |
|---|---|---|
| `axes` | list of axes | yes, at least one |
| `axes[].key` | string, unique among axes and detail fields | yes |
| `axes[].label` | locale key | yes |
| `axes[].options` | list of options | exactly one of `options`, `groups` or `bank` |
| `axes[].groups[].label` | locale key | yes, per group |
| `axes[].groups[].options` | list of options | yes, at least one per group |
| `axes[].bank` | path under the worlds root, such as `banks/hair_length.yaml` | exactly one of `options`, `groups` or `bank` |
| option `key` | string, unique within its axis, stored by records | yes |
| option `value` | string, English prompt text | yes |
| option `label` | locale key | yes |
| `detail_fields` | list | no |
| `detail_fields[].key` | string | yes |
| `detail_fields[].label` | locale key | yes |
| `detail_fields[].placeholder` | locale key | no |

A bank file holds exactly one of `options` or `groups`, in the same shapes as an axis.

## Grammar

| Field | Type | Required |
|---|---|---|
| `identity_sentence.slots` | ordered list of engine-owned composer names, no repeats, including `subject` | yes, at least one |
| `identity_sentence.prose.<axis key>.<option value>` | string, English clause | no, and an unmapped value falls back to itself |

The composer names are `subject`, `origin`, `char_class`, `build`, `bust`, `hair` and `anchor`, and [Grammar](grammar.md) lists what each one reads.

## Doctrine

| Field | Type | Required |
|---|---|---|
| `register` | string | yes |
| `boundary` | string | yes |
| `subject_grammar.noun` | the literal `subject_noun` | yes |
| `presentation` | string | no |

## Ladder

| Field | Type | Required |
|---|---|---|
| `name` | locale key | yes |
| `rungs` | list, levels running 1 to n in order | yes, at least one |
| `rungs[].level` | integer from 1 | yes |
| `rungs[].label` | string | yes |
| `rungs[].wardrobe`, `.hands`, `.camera`, `.light` | string | yes |
| `rungs[].presence_face`, `.presence_body` | string | yes |

## Gates

| Field | Type | Required |
|---|---|---|
| `gates` | list | no, and the whole file may be empty |
| `gates[].id` | `minimum_age`, `cast_isolation` or `apparent_age_only`, each at most once | yes |
| `gates[].floor` | integer of at least 21, on `minimum_age` only | no |

`load_json_schema("gates")` returns the compiled gates object as a JSON Schema. It is the only block with a published schema, and asking for any other block raises `WorldValidationError` instead of returning an empty schema that every assertion would pass.

## The smallest complete world

A world needs all six files, and a locale file whenever a block references a locale key. The files below load as they stand, and they are the shape of the fixture every test in `tests/boundaries/test_world_schema_validation.py` starts from before changing one field.

```yaml
# worlds/example/identity.yaml
noun: Hero
noun_plural: Heroes
wall_title: The Roster
page_label: HEROES
wardrobe_label: ARMORY
outfit_noun: armor
scene_word: scene
age_label: AGE
look_label: RACE
subject_noun: hero
subject_noun_plural: heroes
```

```yaml
# worlds/example/form.yaml
axes:
  - key: build
    label: BUILD_LABEL
    options:
      - { key: lean, value: Lean, label: BUILD_LEAN }
```

```yaml
# worlds/example/grammar.yaml
identity_sentence:
  slots: [subject, build]
  prose:
    build:
      Lean: lean and hard-used
```

```yaml
# worlds/example/doctrine.yaml
register: Cinematic fantasy.
boundary: Restrained fantasy violence. Every combatant is 21 or older.
subject_grammar:
  noun: subject_noun
```

```yaml
# worlds/example/ladder.yaml
name: LADDER_NAME
rungs:
  - level: 1
    label: THE WATCH
    wardrobe: the armor complete and closed
    hands: one hand resting closed over a sheathed hilt
    camera: slightly below eye level, full length
    light: low side light tracing every buckle
    presence_face: eyes on the middle distance
    presence_body: weight even through both feet
```

```yaml
# worlds/example/gates.yaml
gates:
  - id: minimum_age
    floor: 21
```

```yaml
# worlds/example/locale/en.yaml
BUILD_LABEL: Build
BUILD_LEAN: Lean
LADDER_NAME: Peril
```

A subject stored with an apparent age of 30 and the build `lean` composes "A 30-year-old adult hero, lean and hard-used." in this world. The complete RPG world in `worlds/rpg/` uses every block at full size, with six axes, a detail field, four rungs and a prose map for each axis whose fallback would read wrongly.
