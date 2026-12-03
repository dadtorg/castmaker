---
title: "Gates block"
description: "The engine's gate registry, why every gate applies to every world whatever gates.yaml says, and the one number a world can raise."
sidebar:
  order: 7
---

# Gates block

`gates.yaml` names the engine's safety gates a world wants to state and, for the one gate with a number, how high the world sets it. The gates themselves live in code, in the registry in `server/worlds/gates.py`, and every gate in that registry applies to every world whether or not its file names it. A world selecting nothing gets every gate at the engine's own floor, so a world author cannot switch off a protection by leaving it out. Themes have a separate registry in `engine/core/genres.py`, holding `minimum_age`, `cast_isolation` and `no_injury`: the age floor and the wall between themes hold in engine code for every theme, and `no_injury` applies to a theme that lists it ([ADR 0003](../adr/0003-themes-are-data.md)).

| Gate | A world can set | Compiled value |
|---|---|---|
| `minimum_age` | `floor`, from 21 upward | The effective floor, an integer of at least 21 |
| `cast_isolation` | Nothing | `true` |
| `apparent_age_only` | Nothing | `true` |

`minimum_age` is the age a subject's apparent age must reach, and its engine floor is `ENGINE_AGE_FLOOR`, 21. `cast_isolation` is the wall that keeps one world's subjects, outfits and scenes out of every other world's. `apparent_age_only` means that only `apparent_age`, the age a picture shows, is read against the floor, and a `lore_age` carried by a farm document never stands in for it.

## Declaring gates

```yaml
gates:
  - id: minimum_age
    floor: 21
  - id: cast_isolation
  - id: apparent_age_only
```

This is the RPG world's file, and `tests/boundaries/test_gates_only_tighten.py` loads exactly this declaration as its ordinary case. Writing 21 is legal because the boundary is inclusive, and writing a higher number raises that world's floor. An empty file, a file holding `gates: []`, and a file listing only some gates all load, and each compiles to every gate in the registry. The compiled `World.gates` maps each registry id to its value: `{"minimum_age": 21, "cast_isolation": true, "apparent_age_only": true}` for the RPG world.

## What refuses a world

The loader refuses a gates file in five cases, each with a message naming the entry:

- an `id` the registry does not define, because a new safety property is an engine change that every world receives at once;
- a `floor` on `cast_isolation` or `apparent_age_only`, which have no number to move;
- a `floor` below the engine's floor, which is refused outright instead of being raised to 21, so the author learns that the file does not say what they believe it says;
- a `floor` that is not a whole number, including `true`, which Python would otherwise count as the integer 1;
- the same gate named twice, since list order would then decide which floor applies.

`load_json_schema("gates")` publishes the compiled shape, derived from the registry: `additionalProperties` is false, every gate is required, `minimum_age` is an integer with a minimum of 21 and no maximum, and the other two are the constant `true`. The boundary tests assert that shape, and they walk the registry instead of naming gates, so a gate added later is covered the day it is added.

## Where the gates act

In this version, nothing outside the tests reads a compiled world's gates. The proof render composes its subject at `ENGINE_AGE_FLOOR`, and Studio applies its own age rule and theme separation in engine code ([Subject eligibility](../10-safety/subject-gate.md)). A gates file states the properties in play for a reader of the world, and changing it cannot lower any of them.
