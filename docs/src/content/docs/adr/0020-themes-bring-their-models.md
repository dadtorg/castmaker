---
title: "0020. An installed theme's model files reach the managed drive through the server, within consent given at installation"
description: "The operator accepts a theme's download hosts and a model budget once, when installing it. The server then fills the drive with that theme's files on its own and reports each theme separately."
sidebar:
  order: 20
---

# 0020. An installed theme's model files reach the managed drive through the server, within consent given at installation

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-10-11 |
| Enforced by | `installer/themes/__init__.py`, `installer/managed/modules.py`, `installer/managed/agent.py`, `infra/runpod/image/podagent.py`, `farm/runpod/managed_walk.py`, `farm/runpod/managed_control.py`, `server/routes.py`, `server/studio_host.py`, `tests/suites/managed_modules.py`, `tests/suites/theme_installation.py`, `tests/suites/managed_image.py` |

## Context

A theme lists the model files its recipes need in `install.json`. Before this decision, an operator put those files on a rented drive with a separate command, `runpod module-install`, which expects the operator to know the command exists. A theme can also declare one download host of its own, and the downloader refuses that host until someone confirms it. No part of the application passed that confirmation to the rented machine, so a theme with its own host could not be installed at all. A theme is a data pack written for people who run Castmaker without an engineer beside them, so its files have to arrive without a command.

## Decision

The operator gives consent once, when installing the theme. `python -m installer.themes install` takes `--accept-host` for every host the theme declares and an optional `--model-budget` in dollars, at most 50. A theme whose declared host is not accepted is refused, and nothing is installed. A host the theme does not declare cannot be accepted. The registry entry for the theme records the accepted hosts and the budget.

A theme is pending when its manifest names a file outside RPG's own manifest and no succeeded `module:<theme>` run holds a receipt for that manifest on the drive in use. `modules.pending_themes` computes this for every installed theme in the same way. No code path names a theme.

One machine does the work. The renderer the operator rents fills the drive with RPG's files, renders the qualification frames, and then installs every pending theme, each as its own `module:<theme>` run after RPG's receipt is written. No second machine is rented for model files; a CPU machine is used only to fill a drive when no graphics card can be placed, and only when the operator asks for that. Files already verified on the drive are hashed again and not downloaded.

The server prepares pending themes that have a budget on its own, at the two moments the operator is present: right after a rent, and when a render asks for a theme whose files are missing. In that last case the render returns a message saying the files are on their way. Both use the renderer already running, inside the plan that rented it. A theme with no budget waits until the operator starts the `prepare_themes` task, which requires the confirmation word like every other paid task. With no renderer running, every theme waits for the next rent; preparing never rents a machine. One theme's failure is reported on that theme and leaves RPG and every other theme untouched.

The renderer carries the model-download key, since it installs files. The key's scope is downloads; the agent removes it from ComfyUI's own environment, and the image's custom nodes are the reviewed, pinned set. The account key is never passed to any machine.

Two themes may share a model file only when it is the same file; a theme naming another theme's path with different bytes is refused at installation. A new computer takes over an existing drive with `runpod adopt --volume <id>`, which rents nothing; the next install verifies every file on it and qualifies the renderer again.

The confirmed hosts travel with each installation task as `accepted_origins`. The rented agent accepts only hosts the task's own manifest declares and passes them to the downloader. A task without hosts keeps the original body, which every earlier image accepts. A theme that declares a host needs a drive qualified on image `2026.10.11.1` or later, and the installer says so before renting anything.

The machine panel lists any theme download machine an older installation started, and Stop releases it together with the renderer.

## Consequences

Installing a theme with a model budget is the last thing the operator does. Its files arrive on the next rent, or at once when a drive is already qualified. A larger theme can need more space than the current drive has, and the installation refuses before renting and names the shortfall. The consent recorded in the registry adds two fields, `hosts` and `model_budget`, to each theme entry. The agent's task body may carry a fourth key, `accepted_origins`.

## Alternatives considered

- Installing theme files inside the base installation was rejected because a theme that failed would mark the RPG installation as needing attention. Themes therefore run after it, as their own runs, on the same renderer.
- A separate CPU machine for model files was rejected for the default path: it saved cents on a download and cost a second image, a second boot and a second place to fail.
- Asking for confirmation on every preparation was rejected because the operator already stated the hosts and the amount when installing the theme, and a request they cannot answer from a phone or a browser tab would leave the theme unusable.
- Moving every theme's own files to a built-in host such as Hugging Face was rejected because it would place a publisher's own training output on a third party's service as a condition of installation.
