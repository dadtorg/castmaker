---
title: "Writing a decision record"
description: "When a decision deserves a record, what the record contains, and how it changes with the code."
sidebar:
  order: 100
---

# Writing a decision record

A decision deserves a record when a capable contributor could reverse it without knowing why it exists: a security boundary, a storage format, a cost control, or a rule that protects the people shown in generated images. A record describes a decision that the code enforces. A proposal or an experiment stays in an issue or a pull request until the code that implements it lands, and its record arrives in the same change.

## Contents of a record

- A title that states the decision as a complete sentence, prefixed with the next unused four-digit number.
- A table with the status (Accepted), the date the record was last rewritten, and the modules and test suites that enforce the decision.
- Context: the problem and the constraints that make a decision necessary, with measured numbers where they exist.
- Decision: the behaviour, the module that owns it, and the limits and defaults in force.
- Consequences: what becomes easier, what the decision costs, and what an operator or an integrator has to do because of it.
- Alternatives considered: each serious option and the reason it lost.

## Changing or removing a decision

When a decision changes, rewrite its record in the same change as the code, update its date and its list of enforcing modules and tests, and keep its number. When a decision is withdrawn, delete its record and its row in the [index](index.md) in the same change, and leave its number unused. The repository history keeps every earlier version of every record, so this section holds only the decisions that are true of the code beside it.
