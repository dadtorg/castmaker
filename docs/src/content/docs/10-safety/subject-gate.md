---
title: "Subject eligibility"
description: "The adult-age rule for people, how creatures and objects differ, where the rule is checked, and how the YAML world format applies it."
sidebar:
  order: 2
---

# Subject eligibility

A person in Castmaker needs an exact age of 21 or more before anything is written, rendered or cast for them ([ADR 0013](../adr/0013-adult-age-gate.md)). `engine/core/services/age_gate.py` defines the rule, and the floor is a constant that no theme, setting or request field can change.

## The rule

In a theme whose subjects are people, which is also the class assumed when a theme declares none or its class cannot be read, a card is eligible only when its `age` holds an integer of 21 or more. A missing age, a boolean, a text value or any other type fails, and so does a name, a biography or a fictional lifespan written elsewhere on the card. In a theme whose subjects are creatures or objects, a card must carry no age at all, because a number there would describe a person in the wrong theme or a value invented to pass the check.

## Where it is checked

The rule is enforced in four places. Saving a card refuses an age under 21, and any age in a creature or object theme, with the code `invalid` (422). The catalog's `cards` table carries the constraint `CHECK (age IS NULL OR age >= 21)`, so no code path can store a lower age. The `scene_cast` table's insert triggers in `server/studio_schema.sql` refuse, inside the database, a person without an age of 21 or more, a creature or object that carries an age, and a card whose theme differs from its scene's. The card, scene and image routes then check eligibility before they create a writing or rendering job, and a refusal answers HTTP 409 with the code `age_gate` and the card's name. Replacing a scene's cast checks every card, and a shot's own cast is checked against its scene. Accepting a scene's plan checks the whole cast. An imported drop-in document whose person has no eligible age arrives with nobody cast. Studio shows the card as HELD with the reason until its age is set.

`tests/suites/age_gate.py` tests the rule at 20, 21, with no age, with a boolean and with a text value, in person, creature and object themes, and through the real routes: saving and editing a card, card writing and portraits, casting, and shot writing and rendering. Each refusal is checked together with its side effect, no stored age and no job, and one test switches the gate off to show that the suite notices.

## In the YAML world format

The [YAML world format](../04-worlds/index.md), which setup's proof render reads when no renderer mode has been saved and which the farm's drop-in reader accepts as a `world` document, names the same floor `ENGINE_AGE_FLOOR` (21) in `server/worlds/gates.py`. There a subject's age is `apparent_age`, the age a picture shows, and the `apparent_age_only` gate reads only that field against the floor. A farm document may also carry a `lore_age`, a character's age in their own story, which has no floor and which nothing that composes a prompt ever reads. A subject without an `apparent_age` still composes a readable sentence opening "An adult …" for display, and it cannot be rendered.
