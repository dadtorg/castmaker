---
title: "Revisions and stale work"
description: "The difference between an edit conflict and a prompt that no longer matches its inputs, and the action each one needs."
sidebar:
  order: 7
---

# Revisions and stale work

Two different problems look alike at first. An edit conflict means an edit was based on an older revision of a record, and the server refused it to protect the newer one. Stale work means a saved prompt or picture was produced from inputs that have changed since, such as a card whose hair colour was edited after its outfit plate was drawn.

A conflict is resolved by reading the current record, merging the two versions and saving again with the new revision ([ADR 0009](../adr/0009-record-revisions.md)). Retrying the same request with only the revision number updated would discard the other edit. Stale work is resolved by deciding what the change should affect: existing renders keep their snapshots as a record of what was drawn, and the prompt can be rewritten before the next render.

| Intention | Action |
|---|---|
| Keep an earlier result | Leave the render and its snapshot as they are. |
| Use a changed brief or card | Rewrite the affected prompt, then render. |
| Draw again from the same prompt | Render from the saved prompt. |
| Recover a refused edit | Merge with the current record and save with its revision. |

Each prompt stores a hash of the inputs it was written from (`prompt_hash`), which is how Castmaker finds stale prompts. SETTINGS → DATA lists the portrait and outfit prompts whose inputs changed and can rewrite them, optionally rendering new plates, after a confirmation that repeats the count. Rewriting calls the writer, and rendering uses the renderer, so a large rewrite is worth a backup first.
