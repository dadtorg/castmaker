---
title: "0013. A person needs a verified adult age before any writing or rendering"
description: "A card in a theme whose subjects are people needs an integer age of at least 21, checked by the server before a job exists. The floor is fixed in code."
sidebar:
  order: 13
---

# 0013. A person needs a verified adult age before any writing or rendering

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/services/age_gate.py`, `engine/core/genres.py` (`subject_class`), `engine/core/routes/cards.py`, `engine/core/routes/images.py`, `engine/core/services/dropin_map.py`, `server/studio_schema.sql`, `tests/suites/age_gate.py` |

## Context

Castmaker generates images of people from text, and an image model asked to depict a person without a stated adult age can produce someone who looks underage. A fantasy theme also invites characters whose fictional age says nothing about how they should look. The protection has to hold on every path that produces an image: a card's portrait, an outfit's plate, a scene's shots, a duplicated scene and an imported document.

## Decision

`engine/core/services/age_gate.py` defines the rule. In a theme whose subjects are people, which is also the class assumed when a theme declares none, a card is eligible only when its `age` field holds an integer of at least 21, and a missing value, a boolean or any other type fails. In a theme whose subjects are creatures or objects, a card must carry no age at all, because a number there would describe a person in the wrong theme or a value invented to pass the check. When the theme's class cannot be read, the check treats the subject as a person.

Saving a card refuses an age under 21 with the code `invalid`, the catalog's `cards` table repeats the rule as `CHECK (age IS NULL OR age >= 21)`, and insert triggers on `scene_cast` refuse an ineligible card joining a cast inside the database. The routes that queue writing or rendering check the card, or every card in a shot's cast, before they create the job, and a refusal returns HTTP 409 with the code `age_gate` and a message naming the card. Casting applies the same rule and also refuses archived cards. An imported document whose subject has no eligible age arrives with nobody cast. The floor of 21 is a constant in the engine, and no theme, setting or request field reaches it.

## Consequences

An operator sets an exact age on every person before generating anything, and the card shows as HELD with the reason until they do. Names, biographies and fictional lifespans have no effect on eligibility. The check runs on the server before the job exists, so a client that calls the API directly meets the same refusal as the browser. Whether the age appears in the prompt text is a separate theme setting (`prints_age`), and eligibility is the same in either case.

## Alternatives considered

- Inferring age from the brief or from the generated image was rejected because an inference can be wrong in either direction and leaves nothing to audit afterwards.
- A floor configured per theme was rejected because a missing or careless value would change who can be depicted ([ADR 0003](0003-themes-are-data.md)).
