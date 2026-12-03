---
title: "0015. Renderers are built from a locked set of inputs, and rented renderers must be qualified"
description: "A requirements digest covers the theme files, the model manifest, the compiled workflows and the runtime revisions, and renting refuses when it differs from the qualified release."
sidebar:
  order: 15
---

# 0015. Renderers are built from a locked set of inputs, and rented renderers must be qualified

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `installer/local_comfy/contracts.py` (`build_lock`), `infra/runpod/release.json`, `installer/managed/orchestrator.py`, `installer/local_comfy/host.py`, `tests/suites/local_comfy.py`, `tests/suites/managed_orchestrator.py`, `tests/suites/managed_hardening_core.py` |

## Context

An image depends on much more than its prompt. The exact model files, the ComfyUI version, the custom nodes and the workflow graph all change the result, and a mismatch between any two of them can make a renderer fail after the operator has paid for the machine it runs on. A container image built and tested for one set of workflows can also be wrong for a theme whose recipes changed afterwards.

## Decision

`installer/local_comfy/contracts.py` computes a requirements lock for a theme. The lock records the SHA-256 of every JSON file in the theme folder, the validated model manifest from `install.json`, the workflow graph compiled for every enabled recipe and the reviewed runtime revisions of ComfyUI, its custom nodes and PyTorch, and its digest identifies that exact combination. Every model file in a manifest is declared with its source and its SHA-256. The shared downloader accepts only approved HTTPS sources, resumes partial downloads, verifies each file and records an atomic completion receipt.

The rented path pins its two container images by immutable digest in `infra/runpod/release.json`, together with the requirements digest of the release that passed a real installation and render. The managed installer refuses to rent when the checkout's requirements digest differs from that record, and a maintainer qualifies a changed release with `--qualify-candidate` before recording new digests. The local helper binds each preparation plan to the same digest, so a plan made for one release cannot be applied to another.

## Consequences

Operators rent only renderers that have been shown to install and render. Changing any JSON file in a theme, a recipe or the workflow compiler switches renting off until a maintainer qualifies the release again with a paid installation, which makes every such change deliberate. Container rebuilds are repeatable procedures whose results are identified by digest, because the base system packages are only partly locked. Model files come from their declared sources at install time, and the repository never contains them.

## Alternatives considered

- Following mutable image tags such as `latest` was rejected because a tag can point to a different image after qualification.
- Qualifying the container image alone was rejected because the same image renders differently when a theme's workflows or model manifest change.
