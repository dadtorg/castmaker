---
title: "Engine boundaries"
description: "The rules every Studio operation relies on, and the code that enforces each one."
sidebar:
  order: 7
---

# Engine boundaries

Every Studio operation relies on a short list of rules that the server enforces on every request, whichever client sends it. A disabled button in the browser is guidance for a person; the rule itself lives in the route or the service below, so a script calling the API directly meets the same refusal.

| Rule | Where it is enforced |
|---|---|
| A person needs an exact age of 21 or more before any writing, rendering or casting. | `engine/core/services/age_gate.py`, called by the card, scene and image routes before a job exists ([ADR 0013](../adr/0013-adult-age-gate.md)). |
| A cast only includes cards of the scene's theme, and each outfit belongs to its card. | `PUT /api/studio/scenes/{id}/cast` in `engine/core/routes/scenes.py`. |
| An edit based on an older revision never overwrites a newer one. | Compare-and-set updates on `rev` in `engine/core/patching.py`, answering `conflict` ([ADR 0009](../adr/0009-record-revisions.md)). |
| Only the server composes prompts. | `engine/core/services/assembly.py` and the job service ([ADR 0004](../adr/0004-server-assembles-prompts.md)). |
| A render keeps the inputs that produced it. | The prompt, recipe and seed snapshots on each `renders` row ([ADR 0007](../adr/0007-renders-are-revisions.md)). |
| Writing and rendering start only with ready services. | `verified_configuration` in `server/studio_host.py` before every provider call ([ADR 0012](../adr/0012-readiness-expires.md)). |
| The library never lives inside the program folder. | `startup_refusal` in `server/app.py` and the checks before backups and theme installs ([ADR 0002](../adr/0002-library-outside-checkout.md)). |
| A theme cannot add code or lower the age floor. | The theme installer and the pack validation in `engine/core/genres.py` ([ADR 0003](../adr/0003-themes-are-data.md)). |

A test for one of these rules calls the real route or service and checks both the refusal and the absence of its side effect: no job created, no file written, no provider called ([Boundary tests](../12-testing/boundary-tests.md)). A theme that adds a category or an attribute works inside these rules, and its labels and writing guidance leave every check unchanged.
