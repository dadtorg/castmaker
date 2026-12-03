---
title: "Drop-in format"
description: "The JSON document, its blocks and limits, and the one-line scai1 envelope with its checksum."
sidebar:
  order: 2
---

# Drop-in format

A drop-in is a JSON object with `kind: "dropin"` and `format: 1`, a `category` naming its theme, optional `meta`, and up to three blocks. `engine/core/services/dropin.py` reads and writes it, and `engine/core/services/dropin_map.py` turns it into catalog records.

| Block | Carries |
|---|---|
| `model` | One card: its name, age, appearance fields, brief, tags, direction slots, prompt and recipe, with its theme `attributes` and `package_provenance`. |
| `cloth` | Up to 24 outfits, each with its fields, up to 12 pieces, and its prompt. |
| `scene` | A scene's title, brief, direction, style, intensity, aspect ratio, rulebook, progression, notes and target count, its locations, its `cast` of up to 16 members (names, with the carried card and outfit marked), up to 256 `story_beats` and up to 256 `shots` with their prompts. |
| `weights` | Declared model references, which are never downloaded on import. |

A document carries one person; each additional character travels in its own document. An outfit imported without its card needs a wearer chosen from the destination library.

## The one-line envelope

The line form is:

```text
scai1.<URL-safe base64 of the gzip-compressed JSON, without padding>.<checksum>
```

The JSON is compact and key-sorted UTF-8, and the checksum is the first eight hexadecimal characters of the SHA-256 of the uncompressed JSON. Standard tools decode it: strip the prefix and the checksum, restore the padding, decode the base64 and decompress.

## Reading

The reader limits the decompressed document to 16 MiB and requires one complete compressed stream. It bounds every collection and text field, drops unknown fields, repairs what it can, and reports every change with its reason. A checksum mismatch marks the document as damaged and still reads it, so the preview can show what survived, and the recipient can ask for a fresh copy. The checksum detects accidental damage only: anyone can compute a valid one, so it says nothing about who wrote the document or whether it is safe to apply.

An integration keeps the whole line intact, sends it to the read route with the intended theme, shows the preview's repairs and required choices, and applies it only once those choices are made. It watches any returned jobs separately from the created records. A document written by hand has to match the exact JSON and compression rules to produce the same checksum, which is why exports use the application's own encoder.

See [Drop-in documents](index.md) and the [Library tools API](../09-api/library.md).
