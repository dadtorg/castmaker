---
title: "Preparing a public source release"
description: "The allowlisted export that produces the public repository, the checks it runs, and the reviews a release needs before publication."
sidebar:
  order: 4
---

# Preparing a public source release

A release is assembled from an explicit file allowlist. Never publish an existing private checkout or copy its `.git` directory: removed files, author identities, reflogs and remote URLs remain in history. The exporter leaves the source repository unchanged and produces a separate directory without history.

## Export

Use Python 3.11 or newer and Node 22.18 or newer. Install the locked frontend dependencies with `npm --prefix web ci` and the documentation dependencies with `npm --prefix docs ci`. Build and verify the reviewed local documentation artifact before exporting:

```sh
npm run docs:build
npm run docs:check
```

Choose a destination that does not already exist and is outside the source checkout:

```sh
python -m tools.public_release.export export --destination /path/to/public-source
```

For a private prepublication audit, supply an external JSON policy containing a `private_terms` list. Include personal aliases, old project names, personal domains, known machine names, addresses and other identifying terms. Use an optional `private_words` list for ambiguous short names that should match complete words, instead of matching innocent longer identifiers. Keep that policy outside the exported tree:

```sh
python -m tools.public_release.export export \
  --destination /path/to/public-source \
  --private-policy /path/to/private-scan-policy.json
```

The command exits nonzero on a finding. `PUBLIC-SOURCE-MANIFEST.json` records exported paths, hashes, modes and findings, never the matching secret values. A blocked directory is retained for inspection and must not be published. Do not suppress a finding by weakening the scanner. Fix the public copy or source as appropriate, then export to a new destination.

## Included material

The policy lists runtime source roots, file extensions and individual project files. Private notes, history, keys, environments, rendered media, database state, model weights, dependency directories and image seeds are excluded. Public contributor documentation and environment examples come from reviewed templates. The documentation source, approved screenshot assets and prebuilt documentation site have explicit export rules; arbitrary files under `docs/` are not publication authority. Runtime asset manifests remain in the distribution; actual asset redistribution is a separate decision.

Python comments and docstrings are removed from the public copy with token/AST validation that executable nodes remain equivalent. License notices and compiler directives are preserved. Docstrings are documentation metadata: runtime introspection will see empty docstrings. JavaScript and TypeScript remove parser-identified comments in place, preserving original code formatting; equal emitted syntax trees are required before accepting the result. Protected directives and license notices retain their exact position. Executable strings are never blindly rewritten. Upstream API contract fixtures keep validation constraints but omit illustrative examples and prose.

Source files must be UTF-8 text. Standalone `.pyz` and `.zip` artifacts are inspected member by member, including names and metadata, with bounded decompression. Unexpected prefixes, trailing payloads, timestamps, comments, nested archives and symlinks are refused. Approved documentation screenshots are accepted only through their dedicated image rules. Other unreviewed binary files are refused. Bytes are written into new files without copying filesystem metadata; exported modification times are normalized. A release receipt contains only relative public paths and public-content hashes. The scan is a reviewable privacy boundary. Human inspection and a project-specific private policy remain necessary, because pattern matching cannot recognise every detail that identifies an author.

## Local documentation artifact

The User Guide and Architecture reference are authored under `docs/src/content/docs/`, with the four operational reference pages at the root of `docs/`. Use standard relative Markdown links to real source files so the pages remain readable on GitHub. The build translates those links into local site routes and emits the reviewed site into `server/static/docs/`, with `manifest.json` recording its artifact inventory.

Maintain the artifact with `npm run docs:build` and verify it with `npm run docs:check`. The documentation toolchain is a maintainer dependency; ordinary `npm run setup` serves the prebuilt artifact and does not install or build the documentation toolchain. After dependencies are installed, the build uses local sources and assets. The resulting site is served by the application at `/docs/`, and its runtime must not depend on externally loaded scripts or fonts.

Screenshots belong under `docs/assets/screenshots/` and must show neutral examples from isolated application fixtures. Review the visible text and image metadata before approving an asset, and retain evidence of the source state used to capture it. A documentation screenshot records what a control looks like; provider runs, model quality and release qualification have their own evidence.

Export and scan the exact prebuilt site alongside its reviewed source and assets. Rebuild after any documentation change, rerun the documentation check, and inspect the local pages and search before accepting the export. A stale artifact or missing page is a release defect even when the Markdown source reads correctly.

## Required acceptance gates

1. Run the Python suite, frontend tests and production build against the exported directory as well as the development source. Use temporary application data and no production credentials.
2. Verify documentation sources, relative links, approved screenshots and the prebuilt bundle with `npm run docs:check` in the exported directory. Scan the frontend build output as well as the source: `python -m tools.public_release.export scan --source /path/to/public-source/web/dist --private-policy /path/to/private-scan-policy.json`.
3. Inspect documentation, screenshots, source strings, fixture text, dependency origins and packaged metadata for private material that pattern matching cannot classify. Open the locally served guide and Architecture pages, check search and navigation, and confirm that no runtime requests depend on a separate documentation host.
4. Verify local and managed renderer setup against the supported platform and exact image/runtime release. Simulated tests do not establish live execution or human visual acceptance.
5. Confirm that `LICENSE.md` (PolyForm Noncommercial 1.0.0), `NOTICE.md` and `CONTRIBUTOR-AGREEMENT.md` are in the export, and that `NOTICE.md` lists every third-party component and model the release uses with its license or terms. The exporter copies these files and grants no rights of its own.
6. Create a new public repository only from the accepted export, with the intended public author identity. Do not add the private repository as a remote or import its objects. Publication and committing are separate explicit steps.
7. Clone that new repository into another directory and rescan it, including commit author/committer identities and history. The source scanner deliberately rejects `.git` objects; inspect Git metadata separately without printing secrets. Test the clone and inspect the final release archive before publishing it.

The CI workflow validates an exported tree on Linux with Python 3.12 and Node 22.18. Windows, macOS, live GPU rendering, download permissions, the third-party license review and public history each need their own receipt, added to a release once it is complete.
