---
title: "Deterministic prompt repair"
description: "The fixed corrections applied to every written prompt, in order, and the notes they leave."
sidebar:
  order: 5
---

# Deterministic prompt repair

`prompt_repair.repair()` in `engine/core/services/prompt_repair.py` applies five fixed corrections to every prompt the writer returns, before the checks in [Prompt rules](prompt-laws.md) run. Each correction records a note describing what it changed, and a correction that fails records that it was skipped instead of stopping the job.

1. Youth-signalling words are replaced with adult equivalents ("girl" becomes "woman") or removed ("young", "youthful"). An ambiguous word is left in place and reported for a person to decide.
2. References to smoking and vaping are removed, including "blunt" and "joint" when they are smoked, while "blunt" describing a hair cut and "joint" in a knee, an armour or a bridge are left alone.
3. Negated clauses are removed, since an image model tends to draw what a negation names.
4. A prompt that opens without a stated age gets one: "a 31-year-old adult" followed by its noun. The later age pass then replaces 31 with the card's own age.
5. In a theme that gives one facial feature a fixed wording, a misspelled or generic name for that feature is replaced with the theme's wording. RPG declares no such feature, so this step leaves RPG prompts unchanged.

The writer adapter adds one related step outside `repair()`: for a single character in a scene shot, in a theme that declares that feature, it restores the character's own wording for it.

The repairs are narrow on purpose. Each one targets a known pattern, is safe to run twice on the same text, and leaves every other word as the writer or the operator wrote it. Tests for a repair cover the pattern inside longer words, punctuation, capitals, text that is already correct, and a second run over its own output.

Repairs apply to prompts; they change no record, no brief and no saved choice. The prompt stored after repair is the one rendering uses, and its history keeps earlier versions. Public examples of a repair use neutral, invented text.
