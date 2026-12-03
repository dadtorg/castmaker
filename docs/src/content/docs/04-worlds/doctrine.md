---
title: "Doctrine block"
description: "The register, boundary, subject noun reference and presentation in doctrine.yaml, the four keys the block accepts, and which rules stay with the engine."
sidebar:
  order: 5
---

# Doctrine block

`doctrine.yaml` holds the guidance a writer model receives for one world, on top of rules the engine applies to every world. It accepts four keys and refuses any other.

| Key | Holds | Required |
|---|---|---|
| `register` | The vocabulary native to the genre, and how to use it | Yes, a non-empty string |
| `boundary` | The subject matter the world allows, stated no wider than the engine's own rules | Yes, a non-empty string |
| `subject_grammar.noun` | A reference to Identity's field, and the only accepted value is the literal `subject_noun` | Yes |
| `presentation` | How a picture in this world should look, as distinct from what it may contain | No, and a non-empty string when present |

The RPG world's `register` asks for fantasy as material fact: a metal named by its finish and wear, leather by its cut, a wound by what it did, because a renderer draws steel, rivet and scar and has nothing to draw for "epic" or "legendary". Its `boundary` allows restrained fantasy violence in still images, requires every combatant to be an adult aged 21 or older, and rules out severed limbs, exposed viscera and torture. Its `presentation` sets a desaturated field with one saturated warm accent, an atmospheric background in receding planes, and full-length staging with the camera low. The presentation names no medium, since the medium line a prompt opens on belongs to the engine and changes only after a measured comparison.

## Fixed by the engine

`subject_grammar.noun` accepts only `subject_noun`, so the schema has no way to redefine or replace the subject noun. A doctrine able to state its own noun could disagree with the noun every prompt in the world opens on, so the word is set once, in [Identity](identity.md). The four keys above are the whole block, which leaves no field that could widen the boundary past the engine's rules, relax a [prompt rule](../10-safety/prompt-laws.md), or change how an age is written.

A boundary that restates the age floor informs the writer and enforces nothing. The floor is checked in code before any job reaches a writer ([Subject eligibility](../10-safety/subject-gate.md)), and a world's own gates can only raise it ([Gates](gates.md)).

## Who reads it

The loader validates and compiles the block into a `Doctrine` object with the four fields. No running feature in this version sends a world's doctrine to a writer: the proof render composes only the identity sentence, and Studio's writer takes its register and boundary from the installed theme's `genre.json` ([Writer](../05-backend/writer.md)). The tests in `tests/suites/prompt_intelligence.py` read the compiled `presentation` and check that it names no medium and records why.
