---
title: "Architecture decisions"
description: "The decisions this version of Castmaker is built on, where each one is enforced, and how a record changes."
sidebar:
  order: 0
---

# Architecture decisions

Each record in this section states one decision that the current code enforces, the problem it solves, what it costs and which modules and tests hold it in place. The records were written from the code of this version on 2026-09-27. Every record is kept true: when a decision changes, its record is rewritten in the same change as the code, and the repository history keeps the earlier text.

## Boundaries

| Record | Decision |
|---|---|
| [0001](0001-loopback-single-operator.md) | Castmaker serves one operator on the loopback interface. |
| [0002](0002-library-outside-checkout.md) | The library lives outside the source checkout. |

## Themes and prompts

| Record | Decision |
|---|---|
| [0003](0003-themes-are-data.md) | Themes are data packs that cannot add code or change the safety floor. |
| [0004](0004-server-assembles-prompts.md) | The server assembles every prompt. |
| [0005](0005-labels-translate-values-stay.md) | Only interface labels change with the interface language. |

## Library and storage

| Record | Decision |
|---|---|
| [0006](0006-catalog-is-authoritative.md) | The SQLite catalog is the authoritative record of the library. |
| [0007](0007-renders-are-revisions.md) | Every render is a new revision that keeps its own inputs. |
| [0008](0008-verified-backups.md) | Backups are verified snapshots, and a failed restore rolls back. |
| [0009](0009-record-revisions.md) | Concurrent edits are detected with record revisions. |

## Generation

| Record | Decision |
|---|---|
| [0010](0010-separate-writer-and-renderer.md) | Writing and rendering are separate, independently configured services. |
| [0011](0011-durable-jobs.md) | Generation runs as durable jobs, and an interrupted render is never resubmitted automatically. |
| [0012](0012-readiness-expires.md) | Provider readiness is an observation with an expiry. |
| [0013](0013-adult-age-gate.md) | A person needs a verified adult age before any writing or rendering. |

## Sharing

| Record | Decision |
|---|---|
| [0014](0014-drop-in-documents.md) | Definitions travel as a checksummed text document, and pictures travel separately. |

## Rendering infrastructure

| Record | Decision |
|---|---|
| [0015](0015-locked-renderer-inputs.md) | Renderers are built from a locked set of inputs, and rented renderers must be qualified. |
| [0016](0016-rented-machine-deadlines.md) | A rented machine enforces its own deadline. |
| [0017](0017-local-comfyui-untouched.md) | Castmaker prepares an existing ComfyUI without changing it. |
| [0020](0020-themes-bring-their-models.md) | An installed theme's model files reach the managed drive through the server, within consent given at installation. |

## Distribution

| Record | Decision |
|---|---|
| [0018](0018-bundled-documentation.md) | The documentation ships inside the application as a verified bundle. |
| [0019](0019-allowlisted-public-export.md) | The public repository is an allowlisted export without history. |

## Adding or changing a record

A new decision, or a change to an existing one, follows [Writing a decision record](template.md). A record lands in the same change as the code that implements it, so this section always describes the software in the same commit. A decision that is withdrawn loses its record and its row here, and its number stays unused.
