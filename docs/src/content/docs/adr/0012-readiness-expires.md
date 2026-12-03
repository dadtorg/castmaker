---
title: "0012. Provider readiness is an observation with an expiry"
description: "Setup checks record what each service answered and when, and every writer or renderer call needs a current observation made under the current settings."
sidebar:
  order: 12
---

# 0012. Provider readiness is an observation with an expiry

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `server/readiness.py` (`VERIFY_SECONDS`, `ConfigurationConflict`), `server/readiness_store.py`, `server/studio_host.py` (`verified_configuration`), `tests/suites/readiness.py`, `tests/suites/hardening_d_render_refusal.py`, `tests/suites/hardening_d_per_style_readiness.py` |

## Context

A renderer that answered five minutes ago can be gone now, a key can be revoked and a rented machine can be released without any change in Castmaker's settings. Setup is also the screen where an operator enters the settings that make the services work, so the host has to start on a machine where nothing is configured yet.

## Decision

The host starts without any provider settings and serves setup, while every action that needs a provider refuses until its service is ready. `server/readiness.py` records one observation for each component (the computer, the renderer and the writer), with a status of unconfigured, checking, ready, unavailable or needs attention. Each observation carries the host session that made it and an expiry 300 seconds after the check, and an observation from another session, an expired one or one made under different settings reads as needing attention. Reading readiness never contacts a provider, and only an explicit check does.

Before each writer or renderer call, the host requires the Studio module and every component to be ready. It runs a fresh check when any of them is not ready, waits for that check within the 12-second check timeout, and refuses with a message when the settings changed after the observation. The renderer check also records which RPG styles lack a model file or a node, and a render in such a style refuses by naming what is missing while the other styles remain available.

## Consequences

Drafts, the catalog and the gallery work while the services are disconnected, and every refusal names the setting or file to fix. A setting changed in one window invalidates the observations made under the old settings, so a stale "ready" cannot authorise a request to a different endpoint. A call made after an observation has expired waits for a fresh check before it starts. A passing check shows that the service answered at that moment, and the first completed job confirms the whole path.

## Alternatives considered

- Refusing to start until every credential is set was rejected because the setup screens that collect those credentials are served by the same host.
- Treating a saved "ready" as valid until the operator changes a setting was rejected because services fail and rented machines stop while Castmaker's settings stay the same.
