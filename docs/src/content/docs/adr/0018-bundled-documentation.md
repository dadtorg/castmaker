---
title: "0018. The documentation ships inside the application as a verified bundle"
description: "The Markdown under docs/ is built into a static site in server/static/docs, served at /docs/ from a hash manifest and kept readable on GitHub."
sidebar:
  order: 18
---

# 0018. The documentation ships inside the application as a verified bundle

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `docs/scripts/build.mjs`, `docs/scripts/check-bundle.mjs`, `server/documentation.py`, `tools/public_release/documentation.py`, `tests/suites/documentation.py`, `tests/suites/documentation_export.py` |

## Context

Castmaker's users need help before the application runs, while it runs and when it cannot start. A hosted documentation site would add a service to operate, a domain to maintain and a network dependency for reading help, and its pages could describe a different version from the one a person installed.

## Decision

The documentation is ordinary Markdown with relative links, so GitHub renders it directly. A maintainer build, `npm run docs:build`, checks every link and fragment, turns the Markdown into an Astro Starlight site with the base path `/docs/`, and writes it to `server/static/docs` with a `manifest.json` that records the SHA-256 and size of every output file and every source input. `npm run docs:check` fails when a source changed after the build. The local host serves `/docs/` through `server/documentation.py`, which reads only files the manifest declares, verifies each file's size and hash before sending it and refuses symlinks and path traversal. When the bundle is missing or damaged, the route answers with a page naming the build command, and setup and Studio keep working. The site loads no external scripts, fonts or search services, and Help in setup and Studio opens it on the port the launcher chose.

## Consequences

The installed help matches the installed version, works offline and needs no documentation toolchain on the user's computer. Maintainers rebuild the bundle with every documentation change, and a stale bundle blocks the public export. The repository carries the generated site next to its sources, which adds about 13 MB to every clone. The Markdown remains the reference when the application cannot start.

## Alternatives considered

- A hosted documentation site was rejected because it adds a service, a domain and a network dependency, and it can describe a different version from the one installed.
- Building the site during setup was rejected because it would install a documentation toolchain on every user's computer.
