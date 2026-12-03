---
title: "Form block"
description: "Axes, options, groups, shared banks and free-text detail fields in form.yaml, and why every option carries a stored key, a prompt value and a display label."
sidebar:
  order: 3
---

# Form block

`form.yaml` lists the **axes** a subject is built from, where an axis is one attribute with a list of options, such as hair colour or build. It may also list **detail fields**, which are free-text lines for what no list of options covers. `axes` needs at least one entry and `detail_fields` is optional. The RPG world defines six axes (`look`, `char_class`, `build`, `hair_color`, `hair_length` and `hair_cut`) and one detail field, `hair`.

## Axes and options

```yaml
axes:
  - key: hair_length
    label: HAIR_LENGTH_LABEL
    options:
      - { key: shoulder_length, value: Shoulder-length, label: HAIR_LENGTH_SHOULDER }
      - { key: waist_length, value: Waist-length, label: HAIR_LENGTH_WAIST }
```

Every option carries three strings, and each one has a different reader. The `key` is what a record stores, and it never changes once a record uses it, because renaming a key silently reassigns every record that chose it. The `value` is the English the identity sentence receives, and it is never translated. The `label` is a locale key for the text a person reads, so it can be corrected or translated without touching the other two.

An axis names exactly one source of options: `options`, a flat list; `groups`, a list of labelled groups; or `bank`, a shared file. The loader refuses an axis with none or with two, since the order it happened to read them in would otherwise decide the list. It also refuses two axes with the same key, two options with the same key on one axis, and a key used by both an axis and a detail field, because one record cannot store a list value and a free-text line under the same name.

A stored value that matches no option key is used exactly as written. A record can therefore hold free text on any axis, and a word the options never anticipated still reaches the sentence. The RPG world's `look` axis lists 18 peoples, and a record can name any other as free text.

## Groups

```yaml
  - key: look
    label: RACE_LABEL
    groups:
      - label: RACE_GROUP_ELVENKIND
        options:
          - { key: half_elf, value: Half-elf, label: RACE_HALF_ELF }
          - { key: wood_elf, value: Wood elf, label: RACE_WOOD_ELF }
```

A group is a labelled separator inside a long list, so a person scans a region of the list instead of reading it alphabetically. An earlier 121-row list sorted alphabetically put the wanted entry three screens away, and regrouping it by region, with one entry kept for each difference a camera renders, brought it down to 54 rows. The compiled options keep their written order, and each one carries its group's label, which is a locale key that must resolve like any other.

## Banks

```yaml
  - key: hair_length
    label: HAIR_LENGTH_LABEL
    bank: banks/hair_length.yaml
```

A bank is a list of options in its own file, referenced by more than one world. It lives in `banks/` under the worlds root and holds exactly one of `options` or `groups`, in the same shapes an axis accepts. The path resolves from the worlds root instead of from the world's own folder, so two worlds naming `banks/hair_length.yaml` read the same file. `bank` is the only field in the format that names a path, and the loader refuses a path that resolves outside the worlds root as well as one naming a missing file. The RPG world defines its options inline, and the repository has no `worlds/banks/` folder.

## Detail fields

```yaml
detail_fields:
  - key: hair
    label: HAIR_DETAIL_LABEL
    placeholder: HAIR_DETAIL_PLACEHOLDER
```

A detail field has a required `key` and `label` and an optional `placeholder`, and the label and placeholder are locale keys. People describe hair in a sentence more readily than through four separate lists for texture, cut, fringe and how the hair is worn. A sentence also survives a rewrite by the writer with its meaning intact, where a category word comes back as a different word, so those details share one free-text line. The RPG world keeps colour, length and cut as axes, since a fantasy cut is a named style, and the `hair` composer places the free text last in the hair clause.
