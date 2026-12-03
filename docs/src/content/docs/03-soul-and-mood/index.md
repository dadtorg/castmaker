---
title: "Character and scene direction"
description: "How a card's direction slots and a scene's direction fields reach the writer, what the engine validates, and how to trace a result back to its inputs."
sidebar:
  order: 1
---

# Character and scene direction

Direction tells the writer how a character behaves and what a scene is about, so that each shot's prompt describes a specific, visible moment. A card carries its direction in structured slots; a scene carries it in fields shared by all its shots; each shot adds its own brief and camera. The server assembles all of these into labelled layers before the writer sees them ([Prompt pipeline](../05-backend/prompt-pipeline.md)).

## A card's direction slots

`engine/core/services/soul.py` defines a card's direction slots, each holding a `baseline` state and a `giving_more` state for moments of higher intensity. The `soul` column holds five slots: `meets` (how the character meets the viewer), `world` (the kind of picture and place that suits them), `wants`, `tempo` and `contradiction`. RPG declares all five, and a theme's `soul` block supplies the labels and the questions the editor shows. The `cards` table also has a `mechanics` column, which the API neither accepts nor returns; a drop-in document that carries one has it removed and the repair reported.

The engine validates what is saved. It refuses unknown slot names and, for a complete card, a slot without a baseline, and it refuses a `giving_more` state that only repeats the baseline's words. The `meets` slot can reach a prompt exactly as written, so it has to describe behaviour a camera sees; the other slots guide the writer's choices. A slot that describes an absence, such as "never smiles", draws an advisory, because the writer may carry the negation into the prompt, and image models tend to draw the thing a negation names.

## A scene's direction

A scene carries `direction`, `progression`, `rulebook` and `notes`, an `emotional_register` and an `emotional_reach`, and its beats, each with an `intent`, a `composure` and a `continuity` line. Direction that applies to the whole set belongs there once, and each shot's `brief` and `camera` say what changes in that picture. A beat's continuity states facts its shots share; a gesture that changes from shot to shot belongs in the shot. The `rulebook` reaches the writer as its own layer for every shot of the set.

Writing works best with concrete, visible detail. "Cautious" can guide a decision, and "one hand rests on the door frame and the body stays behind it" is that decision in a form a picture can show. How much of the detail survives depends on the model and the recipe, so a change to wording is judged on real renders.

## Trace a result to its inputs

When a picture differs from what was asked, find where the instruction was lost before rendering again. Read the shot's layers (`GET /api/studio/images/{id}/layers`) and its saved prompt, then place the loss at one of four stages: the instruction was missing from the inputs, the writer changed it, a deterministic repair changed it, or it reached the renderer intact and the model did not draw it. Each stage has a different fix: the record, the brief or the direction, the repair rule, or the recipe.

A check on saved text shows what a prompt contains, and judging a picture takes a render and a person looking at it. When comparing models or wording, record the model, the recipe, the seed, the dimensions and the software version with each result, so another person can repeat the comparison.
