---
title: "Ladder block"
description: "The progression dial in ladder.yaml: its name, its numbered rungs, the seven clauses every rung states, and how the RPG world's four rungs build a combat arc."
sidebar:
  order: 6
---

# Ladder block

`ladder.yaml` names a progression dial and lists its **rungs**, the stages a scene can pass through from its opening image to its most intense one. `name` is a locale key, which the RPG world sets to `LADDER_NAME` and translates as "Peril". `rungs` needs at least one entry, and the levels must run 1, 2, 3 and onward in order with no gap and no repeat, because a scene's ceiling is given as a rung number and a gap would let one number point at two different rungs.

Each rung has a `level` and seven required clauses, all plain strings. The two presence clauses divide crops by the face, and neither is written for a crop that catches a face only at its edge or out of focus.

| Field | States |
|---|---|
| `label` | The rung's name, such as THE WATCH |
| `wardrobe` | What is worn, and its condition at this stage |
| `hands` | What the hands are doing |
| `camera` | Distance, height and angle |
| `light` | What the light does to the materials and the body in frame |
| `presence_face` | The clause for a crop that holds the face as the point of the frame |
| `presence_body` | The clause for a crop that holds no face at all |

## The RPG world's four rungs

The RPG ladder is a combat arc in four rungs: THE WATCH, a composed stance with the armour closed; THE CLASH, a strike with one gauntlet strap snapped; THE WOUND, the mail torn at the wrist and the free hand pressed over it; and THE RECKONING, both hands on the grip after the fight. Neighbouring rungs change few of their seven clauses. THE CLASH and THE WOUND share a camera position and a light almost word for word, and the difference between them is the free hand, open for balance on one rung and closed over the wound on the next. A scene's arc therefore lives in one detail changing across a transition, with the other clauses held steady.

## Who reads it

The loader validates and compiles the block into a `Ladder` with its rungs. No running feature in this version places shots on a world's ladder, and the format itself carries no placement rule. Studio's scenes climb the installed theme's four-rung ladder instead, reaching the chosen intensity over roughly the first 40 percent of the set ([Scenes](../01-concepts/scenes.md)). The install ladder in `server/ladder.py`, which groups setup's checks into five stages, shares only its name with this block.
