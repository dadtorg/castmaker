---
title: "0004. The server assembles every prompt"
description: "The engine composes prompt input from stored records and theme rules, and the browser displays the assembled layers and sends field edits."
sidebar:
  order: 4
---

# 0004. The server assembles every prompt

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/services/assembly.py`, `engine/core/services/jobs.py`, `engine/core/routes/images.py` (`get_layers`, `write_image`, `render_image`), `tests/suites/key_art.py` |

## Context

A shot's prompt draws on many records at once: the scene's direction and rulebook, the identity of each cast member, the selected outfits, the location, the beat, the camera and the shot's own brief. Theme rules then decide which details a given crop can show, since a close portrait has no use for boots and a distant view has no use for a small facial mark. The same composition runs for three kinds of image (a card's portrait, an outfit's plate and a scene's shot), and each of them has to apply the same rules.

## Decision

Prompt composition runs in the engine and nowhere else. `engine/core/services/assembly.py` builds an ordered list of labelled layers from the stored records and the active theme profile, and the writer job receives both the list and its flattened text as its context. `GET /api/studio/images/{id}/layers` returns the same list, so the shot editor shows the operator exactly what the writer was given. The browser sends field edits and generation requests and holds no copy of the layer order, the crop rules or the theme's wording.

A prompt the operator edits by hand is saved as an explicit edit with its own history entry. Rendering starts from the saved prompt text, and the engine composes the final provider request from it. The routes that queue writing or rendering check the eligibility of every card involved before they create a job ([ADR 0013](0013-adult-age-gate.md)).

## Consequences

A rule change takes effect for portraits, plates and shots together, and one implementation carries the tests. The prompt shown in the editor updates after a field is saved and the writer has run, since the browser cannot preview a composition it does not perform. An integration that wants to explain a result reads the layers and the saved prompt from the API. A saved prompt can describe older inputs after a card or a scene changes, and the operator decides whether to rewrite it, while earlier renders keep the snapshot they were made from ([ADR 0007](0007-renders-are-revisions.md)).

## Alternatives considered

- A composer in the browser for live previews was rejected because two implementations of the same rules drift apart, and a preview that disagrees with the render misleads the operator.
- Splitting composition between the browser and the server was rejected because the three image paths would then have to agree on which half runs where.
