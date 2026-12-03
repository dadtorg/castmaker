---
title: "0019. The public repository is an allowlisted export without history"
description: "Public source is built by tools/public_release from an explicit file policy, scanned for private material and published as a new repository with no earlier history."
sidebar:
  order: 19
---

# 0019. The public repository is an allowlisted export without history

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `tools/public_release/export.py`, `tools/public_release/policy.json`, `tools/public_release/documentation.py`, `tests/suites/public_release.py`, `tests/suites/public_tree.py` |

## Context

The public repository has to contain the application, its tests and its documentation and nothing else: no credentials, no personal paths, no working notes and no history that could hold material removed from the current files. A file deleted from a Git repository stays in every earlier commit, so a public repository created from a working repository would publish everything that repository ever contained.

## Decision

`tools/public_release/export.py` builds the public tree in a new directory from `policy.json`, which lists the source roots, the file types and the individual files to include, and the path components to exclude everywhere. Reviewed templates replace files that exist only for maintainers, such as `CONTRIBUTING.md` and `.env.example`. Python comments and docstrings, and JavaScript and TypeScript comments, are removed, and the exporter compares syntax trees before and after to confirm that no executable code changed, while licence notices and compiler directives stay in place.

Every exported file is scanned for private keys, credential formats, credential URLs, home-directory paths and email addresses. A maintainer preparing a release also passes `--private-policy` with a list of private terms kept outside the tree, and the exporter then scans for those terms as well. Archives are inspected member by member, documentation screenshots must match their reviewed manifest, and every other binary file is refused. A finding stops the export and leaves the blocked directory in place for inspection. The public repository is created from an accepted export under a public author identity.

## Consequences

Public history starts at the first export, and each release arrives as a new export. Public source carries no comments or docstrings, so contributors learn the code from the documentation, the tests and the code itself. A file outside the policy stays out of the public tree until the policy names it, and every change to the policy is reviewed like code. The scan catches known patterns and listed terms, so each release still needs a person to review the documentation, the screenshots and the interface strings.

## Alternatives considered

- Publishing the working repository after deleting private files was rejected because the deleted files would remain in its history.
- Rewriting the working repository's history was rejected because a rewrite that misses one object publishes it, and checking a rewrite is harder than building a new tree from an allowlist.
