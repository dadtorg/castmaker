---
title: "Build and bundle the documentation"
description: "Check, build and verify the documentation site that Castmaker serves at /docs/, and refresh its screenshots."
sidebar:
  order: 5
---

# Build and bundle the documentation

Castmaker serves its documentation at `/docs/` from files under `server/static/docs`, which ship prebuilt in the repository, so users never install the documentation tools. Maintainers edit the Markdown under `docs/src/content/docs/` and the four reference pages at the root of `docs/`, then rebuild. The reasons for this arrangement are recorded in [ADR 0018](../adr/0018-bundled-documentation.md).

## Maintainer build

From the Castmaker folder:

```sh
npm --prefix docs ci
npm run docs:build
npm run docs:check
```

The build checks every Markdown link, image and fragment, converts the pages into the site with its `/docs/` base path, builds it with Astro Starlight, and writes `server/static/docs/manifest.json`, which records the SHA-256 and size of every generated file and of every source input. The bundle check fails when a source changed after the build or when the output differs from the manifest, and the public export refuses a stale bundle in the same way.

```mermaid
flowchart TB
  Markdown[Markdown pages and site sources] --> Links[Check links and fragments]
  Links --> Build[Prepare content and build with Astro]
  Build --> Bundle[server/static/docs and manifest.json]
  Bundle --> Check[Verify sources and file hashes]
  Check --> Export[Included in the public export]
  Export --> Host[Served by Castmaker at /docs/]
```

## Serving

`server/documentation.py` serves only the files the manifest declares, checks each file's size and hash before sending it, and refuses symbolic links and paths that leave the bundle. When the bundle is missing or damaged, `/docs/` answers with a page naming `npm run docs:build`, while setup and Studio keep working. The site loads no external scripts, fonts or search service, so it works offline. `npm --prefix docs run dev` offers a live preview while writing; the shipped help always comes from the built bundle.

## Screenshots

The screenshots under `docs/assets/screenshots/` are captured from the real interface components with invented example data, by `tools/docs_capture/capture.mjs` in a headless Chromium with every network request blocked. The tool writes each PNG without metadata and records its size, dimensions, SHA-256, caption and source component in `manifest.json`, and the export accepts only screenshots that match that manifest. Recapture them after any interface change they show, look at every image, and rebuild the documentation.
