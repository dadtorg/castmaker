---
title: "Theme and world limits"
description: "What a theme pack or a YAML world can declare, and which guarantees stay in engine code whatever they declare."
sidebar:
  order: 6
---

# Theme and world limits

Themes and YAML worlds supply data inside contracts the engine owns. A theme pack declares vocabulary, form fields, writing guidance, recipes and model files, and the engine validates each declaration and every record that uses it ([ADR 0003](../adr/0003-themes-are-data.md)). The guarantees below hold whatever a theme's files say.

| A theme declares | The guarantee stays in |
|---|---|
| Its subject nouns and whether its subjects are people | The age gate's constant floor of 21 ([Subject eligibility](subject-gate.md)). |
| A list of gate ids | The engine's gate registry, which refuses any unknown id. |
| Writing laws and a boundary text | The prompt checks and the correction pass in engine code ([Prompt rules](prompt-laws.md)). |
| Recipe names | The renderer's reported inventory, checked per style. |
| Model file sources | The downloader's HTTPS rules and the SHA-256 of every file. |
| Attribute labels | The request models and each record's revision and theme version. |

A theme that parses may still need its models installed before it renders, and a record authored under an older theme version moves to a newer one only through an explicit adoption with its own revision check. A change to any contract comes with tests and an adoption or migration path, and incompatible data is refused by name instead of being dropped quietly or moved to another theme.

## The YAML world format is closed at six blocks

The [YAML world format](../04-worlds/index.md) reads exactly six blocks, `identity`, `form`, `grammar`, `doctrine`, `ladder` and `gates`, and its loader refuses any other file in a world folder by name, such as a `soul.yaml`. A world that needed a seventh block beyond the six would be asking for a capability outside what the format was built to grant, and the format has no field for that request either. A new capability arrives as an engine change, available to every world at once, and a world's gates can select registered checks and raise the age floor while the floor itself stays in code.
