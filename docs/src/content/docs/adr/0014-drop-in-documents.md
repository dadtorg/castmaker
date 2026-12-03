---
title: "0014. Definitions travel as a checksummed text document, and pictures travel separately"
description: "A drop-in carries cards, outfits and scenes as compressed JSON in one line of text, the reader repairs and reports, and images leave only through an explicit export."
sidebar:
  order: 14
---

# 0014. Definitions travel as a checksummed text document, and pictures travel separately

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `engine/core/services/dropin.py`, `engine/core/services/dropin_map.py`, `engine/core/routes/dropins.py`, `engine/core/exports.py`, `tests/suites/test_dropins.py`, `tests/suites/dropin_carry.py`, `tests/suites/dropin_shots.py` |

## Context

Operators share characters, outfits and scene setups with each other through chat messages, forum posts and files. The recipient needs to see what a document contains before anything touches their library. A document damaged in transit, written by an older version or edited by hand should still be usable where possible, with a clear account of what was changed. Sharing a picture is a separate choice, since a person may want to share a character's definition without any image of it.

## Decision

A drop-in is a JSON document of kind `dropin` and format 1, with optional `model`, `cloth` and `scene` blocks for a card, its outfits and a scene; a scene block can include its beats and its shots with their prompts. `engine/core/services/dropin.py` encodes it as `scai1.` followed by the URL-safe base64 of the gzip-compressed JSON and a checksum made of the first eight hexadecimal characters of the SHA-256 of the uncompressed JSON. The same document can be downloaded as plain JSON. The reader limits the inflated size to 16 MiB and bounds every collection and text field. It repairs what it can, removes what it cannot use and reports each change with its reason, and a checksum mismatch marks the document as damaged in the same report.

Import has two steps. `POST /api/studio/dropins/read` returns a preview listing the repairs, the records it would create, the cast choices it needs and whether any writing or rendering would start. `POST /api/studio/dropins/apply` repeats every check against the current catalog before it writes, and it refuses only when the destination cannot accept the result, which the preview reports first. A drop-in never contains image bytes. Pictures leave through the gallery's ZIP export, which strips metadata from every file.

## Consequences

A document fits in a chat message and can be decoded with standard tools, so a recipient or a reviewer can inspect it without Castmaker. The checksum detects accidental damage and says nothing about who wrote the document, since anyone can compute a valid one. Imported definitions carry no model files, credentials or renderer settings, so a recipient may need a theme and its models before generating. Shots arrive when the recipient keeps the option to bring them, the document's theme matches and its cast can be resolved, and otherwise the scene arrives as its brief and the writer plans new beats.

## Alternatives considered

- Encrypting documents with a key built into the application was rejected because a key shipped in every copy is public, so encryption would only hide the content from the person reviewing it.
- Attaching sample images to definitions was rejected because deciding to share a picture is a judgement the operator makes about that picture.
- Refusing any document that fails validation was rejected because most faults are repairable, and a refusal would leave the recipient with nothing to inspect.
