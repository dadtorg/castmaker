---
title: "0001. Castmaker serves one operator on the loopback interface"
description: "The local host binds 127.0.0.1, holds no user accounts and refuses browser requests that come from another site."
sidebar:
  order: 1
---

# 0001. Castmaker serves one operator on the loopback interface

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `server/app.py`, `server/local_security.py`, `tests/suites/local_boundary.py` |

## Context

Castmaker holds a person's library, their provider keys and the controls that rent paid GPU machines. One local HTTP host serves every screen that changes those things, and the only person expected to use it is the person sitting at the computer. An account system with passwords and sessions would protect the host from other people on a network, at the cost of a login step, a credential store and a recovery procedure for a forgotten password, all for an audience of one.

## Decision

The host binds the loopback address 127.0.0.1 and no other address. The address is a constant in `server/app.py` that no setting can change, and port 8421 is the default that the launcher leaves only when another program already holds it. The operating system's user session is therefore the whole of the access control, because a request can reach the host only from software running on the same computer.

A middleware in `server/local_security.py` runs on every request and answers HTTP 403 with the code `forbidden` when the request's host is a name other than `localhost`, `127.0.0.1` or `::1`, when its `Origin` header names a different scheme, host or port, or when its `Sec-Fetch-Site` header reports a cross-site request. The last two checks stop a web page open in the same browser from driving the local API. Forwarded headers are never accepted as evidence of a trusted origin, and the interactive OpenAPI pages that FastAPI serves by default are switched off.

## Consequences

Castmaker has no accounts, no login screen and no shared mode. A reverse proxy, a tunnel or a port forward in front of the host would expose an unauthenticated control surface, so remote access is supported only for the renderer, which is a separate service with its own address and token. A script on the same computer can call the API with the same rights as the browser. People who want to work on the same characters use separate installations and exchange definitions as described in [ADR 0014](0014-drop-in-documents.md).

## Alternatives considered

- Local accounts with passwords were rejected because they add a credential store and a recovery procedure to protect a host that no other person can reach while it listens only on loopback.
- A configurable bind address was rejected because a settings form that could change it would turn the host into a network service from inside the same unauthenticated interface.
- A bearer token for the browser was rejected because any process in the same user session could read it, so it would add setup without narrowing who can reach the host.
