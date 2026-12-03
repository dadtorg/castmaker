---
title: "0016. A rented machine enforces its own deadline"
description: "Each rented instance holds an idle deadline and an absolute deadline on the machine itself, and the operator's computer can only extend the idle one by making contact."
sidebar:
  order: 16
---

# 0016. A rented machine enforces its own deadline

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `infra/runpod/image/podagent.py`, `farm/runpod/managed_control.py` (`renew_lease`, `rearm`), `installer/managed/watchdog.py`, `installer/managed/cli.py`, `tests/suites/hardening_c_pod_lease.py`, `tests/suites/managed_watchdog.py`, `tests/suites/managed_orchestrator.py` |

## Context

A rented GPU bills by the hour whether anybody is using it or not. A guard that runs inside the operator's local process stops at the moment it is most needed: when the terminal closes, the laptop sleeps, the network drops or the process crashes. Operators also leave tabs open and forget the machines they started, and a disk left on an account keeps billing for storage long after its last render.

## Decision

Every instance Castmaker rents runs an agent, `infra/runpod/image/podagent.py`, that holds two deadlines. The idle deadline moves forward each time the operator's computer renews the lease, and the absolute deadline, set when the instance is created, never moves. The agent releases its own compute when the earlier of the two passes, and it keeps the absolute deadline in force even when its own start-up fails. A renewal needs a successful round trip with the agent, so a stopped process, a sleeping computer, a revoked credential and a broken network all end with the machine releasing itself. The browser's Keep it running control renews the idle deadline only while its tab is open and visible.

The installer also runs a local watchdog that checks the account, the recorded resources, the deadline and the spending limit, and the host re-arms it at start-up and on every status read when a run with live compute has no watchdog. Every installation runs under limits the operator confirms before anything is created, by default $8 for the whole installation and $2 per hour for the renderer. Before it creates a new network volume, the installer lists the volumes and instances on the account whose names start with `castden` and which this data folder did not create, and it waits for the operator to acknowledge them. Stopping is cooperative and verified: the stop request is saved, an in-flight request is allowed to return, and the result reports release only after the provider confirms it.

## Consequences

Compute billing stops at the idle deadline for an operator who walks away, and no renewal can carry a machine past its absolute deadline. A long session needs the Keep it running control in a visible tab, and a rented renderer can never become permanent hosting. The network volume that holds the models survives the release of compute, so the next rental skips the model download, and it keeps billing for storage until the operator deletes it at the provider. The release message names the volume's size, its estimated monthly cost and where to delete it.

## Alternatives considered

- A local idle timer that stops the machine was rejected because it dies with the process that runs it.
- Unlimited renewal from the local host was rejected because a bug or a forgotten tab could then keep a machine running indefinitely.
