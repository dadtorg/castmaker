---
title: "Drop-in documents"
description: "What a drop-in carries, how an import is previewed and applied, and how it differs from a backup, a theme and a picture export."
sidebar:
  order: 1
---

# Drop-in documents

A drop-in is a portable document that carries editable definitions from one Castmaker to another: a card, its outfits, and a scene with its locations, beats and shots. It carries no pictures, no model files, no keys and no renderer settings ([ADR 0014](../adr/0014-drop-in-documents.md)). The same document travels as a `.dropin.json` file or as one line of text that fits in a chat message ([Format](format.md)).

| Need | What to use |
|---|---|
| Give someone a character, an outfit or a scene to build on | A drop-in document. |
| Recover or move a whole library | A backup or a copy of the library folder ([Backup and restore](../07-data/backup.md)). |
| Add a new theme's vocabulary and recipes | Theme installation ([Themes](../../../../themes.md)). |
| Send finished pictures | The gallery's ZIP export, which strips metadata from every file. |

## Import in two steps

```mermaid
flowchart LR
  Text[Pasted line or JSON file] --> Read[Read and repair]
  Read --> Preview[Preview: repairs, records, cast choices, rendering]
  Preview --> Choices[Choose the theme, the wearer, the cast, the shots]
  Choices --> Apply[Apply, checked again]
  Apply --> Records[New catalog records]
  Apply --> Jobs[Writing or rendering, only when chosen or already written]
```

`POST /api/studio/dropins/read` repairs what it can, reports every change, and returns a preview of the records it would create, the cast choices it needs, and whether any writing or rendering would start; it writes nothing. `POST /api/studio/dropins/apply` repeats every check against the current catalog, because the chosen theme, the cast and the library may have changed since the preview. A person still needs an exact adult age before anything is generated, and an imported person without one arrives with nobody cast.

Shots arrive only when the importer keeps the option to bring them, the document's theme matches the destination, and its cast can be matched to cards there; otherwise the scene arrives as its brief and the writer plans new beats. When a document already carries finished prompts, the preview says that pictures will start on import, and writing and rendering the shots is otherwise off by default.

## Before sharing

A document can contain names, briefs, appearance details, prompts, places and theme references, and a checksum proves nothing about who wrote it. Read an export before posting it, and treat a document from someone else as untrusted input to preview before applying. Record the Castmaker version and the theme a document needs, because the recipient may lack the theme or its model files. Castmaker's export writes a file or a line and publishes nothing anywhere.
