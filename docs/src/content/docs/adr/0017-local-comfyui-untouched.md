---
title: "0017. Castmaker prepares an existing ComfyUI without changing it"
description: "The downloadable helper audits an installation, applies only an approved plan in its own workspace and leaves the original ComfyUI, its nodes, models and Python environment as they were."
sidebar:
  order: 17
---

# 0017. Castmaker prepares an existing ComfyUI without changing it

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-10-11 |
| Enforced by | `installer/local_comfy/`, `scripts/comfy-setup.py`, `tests/suites/local_comfy.py`, `tests/suites/local_comfy_routes.py`, `tests/suites/hardening_d_local_comfy.py` |

## Context

Many operators already run ComfyUI with their own custom nodes, model folders and Python environment, often shared with other tools. RPG needs specific model files, custom nodes at reviewed revisions and a compatible PyTorch. Installing those into an existing environment can break the operator's other workflows in ways that are hard to undo, and ComfyUI often runs on a different computer from Castmaker.

## Decision

Setup offers a single-file helper, `comfy-setup.pyz`, which runs with Python 3.11 or 3.12 on the computer that runs ComfyUI and needs nothing else from Castmaker. The helper leaves the existing ComfyUI source, custom nodes, workflows, model files, Python environment and model-path configuration exactly as they were, and it never starts, stops or restarts ComfyUI. `audit` reads the installation and reports blockers. `plan` writes a JSON plan listing every action, the disk space it needs and how to restore the previous state, and `apply` runs only the plan whose digest the operator passes with `--approve`.

Existing model files are matched by size and SHA-256 and copied into a separate managed cache, and missing files are downloaded and verified. With `--prepare-runtime`, the helper builds pinned ComfyUI and custom nodes in their own Python environment under its workspace, and its generated launcher starts that renderer on loopback port 8188 with only the reviewed nodes. `verify` writes a receipt with per-recipe compatibility that contains no paths, addresses or credentials. Runtime preparation supports NVIDIA installations on Windows and Linux and, since 2026-10-11, Apple silicon Macs, where the pinned ComfyUI and nodes run on the same PyTorch release from PyPI with Metal. On a Mac, `verify` reports `render_parity: false`: the same recipes are exposed from the same ComfyUI, nodes and model bytes, and pixels are expected to match a rented renderer only on NVIDIA. The helper only audits other platforms.

With `--data-root`, the helper also prepares every theme installed in that Castmaker data folder ([ADR 0020](0020-themes-bring-their-models.md)). It composes a local lock (schema 2) from the release lock and each theme's own manifest and workflows, and each theme's files download with the hosts its operator accepted. The release lock and its pinned runtime never change for a theme or a platform, so a rented release stays qualified against exactly what it was qualified on.

## Consequences

The original ComfyUI keeps working throughout, and returning to it means stopping the prepared renderer and using the old launcher. Copying model files costs disk space, which the plan reports before anything is written. The receipt checks compatibility without rendering, so the operator runs setup's first-frame check from Castmaker to confirm generation. A renderer on another computer has to be made reachable by its owner, with authentication, since the helper opens nothing to the network.

## Alternatives considered

- Installing nodes and packages into the operator's environment was rejected because an upgrade there can break unrelated workflows.
- Editing the operator's `extra_model_paths.yaml` was rejected because it changes which model files other applications load.
