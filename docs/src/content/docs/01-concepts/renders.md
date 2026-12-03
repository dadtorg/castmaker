---
title: "Renders"
description: "A render is one picture: a revision of a card, an outfit or a shot, with a snapshot of the inputs that produced it."
sidebar:
  order: 6
---

# Renders

A render is one picture produced by the renderer. It belongs to a card (a portrait), an outfit (a plate) or a shot through `subject_type` and `subject_id`, and it carries a revision number within that subject's history. New pictures add revisions and never replace earlier ones ([ADR 0007](../adr/0007-renders-are-revisions.md)).

| Field | Meaning |
|---|---|
| `id`, `subject_type`, `subject_id`, `revision` | Identity and place in the subject's history. |
| `prompt_snapshot`, `negative_snapshot` | The prompt the picture was drawn from, kept even after the subject's prompt changes. |
| `composed_prompt` | The final text sent to the renderer, where it was recorded. |
| `recipe`, `provider`, `seed` | The rendering style's settings, the renderer and the seed. |
| `width`, `height`, `file_path` | The dimensions and the display file's path. |
| `starred`, `starred_at`, `created_at` | Selection and chronology. |

## Files

Each render has two files. The renderer's original bytes are written to `studio/sources`, and a display copy without embedded metadata to `studio/renders`; when that copy cannot be encoded, the display file is the original bytes. File names are a sanitised key followed by 32 random hexadecimal characters, created exclusively and flushed to disk, and the SHA-256 and size of both copies are recorded. The gallery's ZIP export strips metadata from every file it packs.

The snapshot supports diagnosis and a reproduction attempt. The same prompt, seed and recipe can still produce different pixels on different model files, hardware or dependency versions, so the files themselves are what a backup has to keep. Deleting renders is always an explicit operation; [Retention and deletion](../07-data/retention.md) lists what each delete removes.

See the [Images API](../09-api/images.md) and [Render files](../07-data/files.md).
