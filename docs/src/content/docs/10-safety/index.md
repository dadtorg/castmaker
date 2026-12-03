---
title: "Safety and trust boundaries"
description: "Each boundary Castmaker enforces, the code that enforces it, and the principle they share."
sidebar:
  order: 1
---

# Safety and trust boundaries

Castmaker enforces its boundaries on the server, where every client meets them: a disabled button in the browser guides a person, and the route behind it refuses the same request from a script. Each boundary below has one owner in the code, and each refusal names what is missing.

| Boundary | Enforced by |
|---|---|
| Only software on this computer, and only same-origin browser pages, reach the host | `server/app.py` and `server/local_security.py` ([ADR 0001](../adr/0001-loopback-single-operator.md)). |
| Requests are well formed and edits are based on the current revision | The request models in `engine/core/schemas.py` and the compare-and-set updates ([ADR 0009](../adr/0009-record-revisions.md)). |
| People have an exact adult age, and casts stay within their theme | `engine/core/services/age_gate.py` and the cast routes ([Subject eligibility](subject-gate.md)). |
| Prompts pass fixed checks and repairs | `prompt_rules.py`, `prompt_repair.py` and the writer adapter ([Prompt rules](prompt-laws.md)). |
| A theme's moderation rules adjust the text sent to the renderer, and the stored prompt stays as written | `engine/core/services/moderation.py`, applied once when a render is queued by `engine/farm/resolver.py`. A mode that cannot run refuses the render by name. |
| Providers are called only when ready | `verified_configuration` in `server/studio_host.py` ([ADR 0012](../adr/0012-readiness-expires.md)). |
| Files are served only from their own folders | The media, asset and documentation routes, which resolve each path and refuse escapes. |
| Themes are data | The theme installer and the pack validation ([Theme and world limits](world-limits.md)). |

Everything that arrives from outside, a theme's files, an imported document, a writer's reply, is treated as data: it cannot change a folder boundary, install a credential, mark a failed check as passed or run code. [Refusals and recovery](fail-closed.md) describes how a refusal looks and why nothing is ever permitted by an absent value.

These checks cover the software's behaviour. Reviewing the pictures and deciding what to share remains the operator's responsibility.
