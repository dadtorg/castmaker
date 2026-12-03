---
title: "Render files"
description: "The original, display and preview files behind every render, how they are named, and which of them a backup and an export include."
sidebar:
  order: 3
---

# Render files

Every render has an original file and a display file. `stage_display` in `engine/core/services/render_publication.py` first writes the renderer's bytes to `studio/sources`, then encodes a copy without embedded metadata into `studio/renders`; when that encoding fails, the display file is the renderer's original bytes. The catalog row points at the display file and records the SHA-256 and size of both ([ADR 0007](../adr/0007-renders-are-revisions.md)).

Each file name is a sanitised key followed by 32 random hexadecimal characters, the file is created exclusively so that nothing can overwrite it, and it is flushed to disk before the record is saved. The names carry no meaning of their own, so every view of the library reaches a file through its catalog record.

| Files | Purpose | In a built-in backup | In a gallery export |
|---|---|---|---|
| `studio/sources` | The renderer's exact output. | No; copy it separately when originals matter. | No. |
| `studio/renders` | The display copy Studio serves. | Yes. | Yes, with metadata stripped from every file. |
| `studio/previews` | Bounded previews for the gallery, made on demand. | No; they are rebuilt. | No. |

The media routes serve only picture file types from the renders folder and refuse any path that leaves it, so a request can never reach the catalog, the originals or a settings file ([Gallery and media](../06-frontend/gallery.md)). A display file made by the fallback path can still carry the renderer's embedded prompt and workflow, so share pictures through the gallery's export, which strips that information from every file.
