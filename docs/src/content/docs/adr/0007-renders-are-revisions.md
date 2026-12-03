---
title: "0007. Every render is a new revision that keeps its own inputs"
description: "A render stores the provider's original bytes, a display copy without metadata and a snapshot of the prompt, recipe and seed that produced it."
sidebar:
  order: 7
---

# 0007. Every render is a new revision that keeps its own inputs

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/services/render_publication.py`, `engine/core/exports.py`, `server/studio_media.py`, `tests/suites/engine_media.py`, `tests/suites/catalog_operations.py` |

## Context

Operators render the same shot many times while they adjust prompts, seeds and recipes, and they compare the results before choosing one. A render has to stay explainable after its card, outfit or scene has changed. Provider output can also carry embedded metadata, including the full prompt and workflow, which a person sharing a picture may not want to send.

## Decision

A render is a row in the `renders` table that belongs to a card, an outfit or a shot through `subject_type` and `subject_id`, with its own revision number. The row stores the prompt snapshot, the negative snapshot, the composed provider prompt where one is recorded, the recipe, the provider and the seed. Each new render adds a revision, and earlier revisions keep their rows and files.

Publication in `engine/core/services/render_publication.py` writes the provider's bytes to `studio/sources` and then encodes a display copy without metadata into `studio/renders`. When that encoding fails, the display copy is the provider's original bytes. Each file name is a sanitised key followed by 32 random hexadecimal characters, the file is created with exclusive-create and flushed to disk, and the SHA-256 and size of both copies are recorded as metadata. The gallery's ZIP export strips metadata from every file it packs. Deleting renders is always an explicit operation that the operator starts and confirms.

## Consequences

Any render can be traced to the exact instruction that produced it, even after the current prompt has changed. The same prompt, seed and recipe can produce different pixels on different model files, hardware or dependency versions, so the snapshot supports diagnosis and a reproduction attempt, and valuable files still need backing up. File names carry no meaning, so the gallery and the API always reach files through the catalog. The source folder keeps a second copy of every render, and the built-in backup covers the display copies only ([ADR 0008](0008-verified-backups.md)).

## Alternatives considered

- File names derived from a hash of the image bytes were considered for deduplication. Every delete would then have to check whether another render still referenced the file, and the saving applies only when two renders produce identical bytes.
- Replacing a shot's image on every render was rejected because operators compare revisions and choose among them.
- Keeping the prompt only inside the image metadata was rejected because re-encoding and thumbnails remove it, and a shared file would carry the private text.
