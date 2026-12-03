---
title: "Identity block"
description: "The eleven literal strings in identity.yaml that name a world's subjects, pages and labels, including the plain adult noun every prompt opens on."
sidebar:
  order: 2
---

# Identity block

`identity.yaml` holds eleven strings that name things, all required and all non-empty, with no lists and no logic. The other blocks refer to its fields instead of repeating them: Doctrine's `subject_grammar.noun` names `subject_noun`, and Grammar's `subject` slot writes it. The strings are literals, so the loader never looks them up in a locale file, and a translated world supplies its own words here.

| Field | Names |
|---|---|
| `noun`, `noun_plural` | One subject and several subjects |
| `wall_title` | The title over the full list of subjects |
| `page_label` | The running heading of the list view |
| `wardrobe_label` | The heading over a subject's outfits |
| `outfit_noun` | One outfit |
| `scene_word` | One scene |
| `age_label` | The label beside a subject's age |
| `look_label` | The label above the `look` axis, which carries a subject's descent |
| `subject_noun`, `subject_noun_plural` | The plain adult noun a prompt opens on, in English |

## The RPG world

```yaml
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

`look_label` shows how a label and a key divide the work. The engine's `origin` composer reads the axis whose key is `look` in every world, and each world chooses only the word printed above that axis, which the RPG world spells RACE. Studio's own labels come from theme metadata, so in this version the proof render is the one output these strings reach, and it uses `subject_noun` alone.

## The prompt noun

`subject_noun` and `subject_noun_plural` are prompt text, while the other nine fields are interface text. The identity sentence opens on the stated age followed by this noun, so a hero stored with an apparent age of 34 is written as "A 34-year-old adult hero", and a subject with no age as "An adult hero". A prompt that opens on an age with no plain adult noun beside it renders less reliably as an adult, which is why the noun is a required field and why Grammar refuses a slot list that leaves out the `subject` slot. Both fields stay in English in every locale, because the renderer reads English prompt text.
