---
title: "Grammar block"
description: "How grammar.yaml orders the engine's composers into the identity sentence, how prose maps word each value, and what happens to a value with no entry."
sidebar:
  order: 4
---

# Grammar block

`grammar.yaml` turns a subject's stored values into the **identity sentence**, the fixed description that opens every prompt for that subject. It holds an ordered slot list and optional prose maps under one key, `identity_sentence`. The code that walks the slots and joins the clauses is `compose_identity()` in `server/worlds/grammar.py`, and it is the same for every world, so a world changes its sentence only through these two fields. The same subject and world always produce the same sentence, byte for byte, and no model writes any part of it.

```yaml
identity_sentence:
  slots: [subject, origin, char_class, build, hair, anchor]
  prose:
    build:
      Lean and scarred: lean and scarred
      Broad: broad through the shoulder and stone-slow with it
    hair_cut:
      Warrior's knot: bound up in a warrior's knot
```

For a hero stored as a 34-year-old half-elf warden, lean and scarred, with jet black waist-length hair in a warrior's knot and the anchor "a pale scar through the left brow", the RPG world composes:

```text
A 34-year-old adult hero of half-elven descent, a warden, lean and scarred, jet black hair waist-length, bound up in a warrior's knot, a pale scar through the left brow.
```

## Slots

A slot names one of the engine's seven composers, and the list sets the order their clauses appear in. A world selects and orders composers and cannot add one, since a composer is code.

| Slot | Reads | Writes |
|---|---|---|
| `subject` | The subject's apparent age and Identity's `subject_noun` | "A 34-year-old adult hero", or "An adult hero" when no age is stored |
| `origin` | The `look` axis | The whole clause from `prose.look`, or "of … descent" around the value |
| `char_class` | The `char_class` axis | The calling with its article, such as "a warden" |
| `build` | The `build` axis | The build clause |
| `bust` | The `bust` axis | The value with its article, followed by "bust" |
| `hair` | Any of `hair_color`, `hair_length`, `hair_texture`, `hair_cut`, `hair_fringe`, `hair_worn` and the `hair` detail field | One clause for the whole head |
| `anchor` | The subject's own anchor text, meaning the face and marks that make them one person | The closing clause |

The loader checks the list against Form. Every slot must name a composer, and a composer that reads Form keys needs at least one of them defined, so no slot opens a position in the sentence with nothing behind it; `subject` and `anchor` read no Form key, and every world can use them. The list must include `subject` and must not repeat a slot. The "at least one" rule lets `hair` serve a world with a single hair axis as well as a world with six.

The composers join their clauses with commas, except `origin`, which continues the noun phrase with a space, so the sentence reads "an adult hero of half-elven descent" as one phrase. A composer with nothing to write drops its clause, so a record filled halfway still gives a grammatical sentence, and the sentence ends with a full stop. The `hair` clause leads with the colour and the word "hair", adds the length after a space, follows with the other filled hair values, and ends with the free text, which reads best as a closing remark.

## Prose maps

A prose map gives the English clause for a value, under `prose.<axis key>.<option value>`, and it is keyed by the option's English `value` rather than by its stored key. Each entry must be a non-empty string, and a map naming an axis or detail field that Form does not define refuses the world, since its clauses could never be reached. For `look`, the entry is the whole clause, because a genre can contain peoples for whom "descent" is the wrong word: the RPG world writes "of half-elven descent" for a half-elf and "forge-made, plate and pin where a body would be" for a construct.

A value with no prose entry falls back to itself with its first letter lower-cased, so a bank grown after the map was written never breaks a sentence, because it renders a little plainer until someone writes the entry for it. The RPG world leaves "Wiry" and "Massive" out of its `build` map on purpose, because the fallback already reads correctly for them. A value stored as free text goes through the same lookup and fallback, and a value stored under a key this world does not define writes nothing, so one world's vocabulary never appears in another world's sentence.

## Writing entries that render

The RPG world's entries follow two rules its grammar file records. Hair lengths are written as properties such as "waist-length", which stay true whatever the hair is doing, instead of positions such as "falling to the waist": one plate composed "jet black hair falling to the waist, worn in a low bun", and the renderer drew long hanging hair and a bun at once. The schema has no field to say which cuts gather the hair, so property wording is how a world keeps a length and a cut from contradicting each other. Cuts are written as states, such as "bound up in a warrior's knot", because a verb acting on the hair made the renderer invent an object to perform it, such as a headband drawn across the face.
