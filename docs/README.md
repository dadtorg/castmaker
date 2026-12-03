# Castmaker documentation

This folder holds Castmaker's documentation, which is readable here on GitHub and is also served by the application at `/docs/`, where the Help link in setup and Studio opens it. The local site adds a sidebar, search and rendered diagrams, and both forms are built from the same Markdown files.

## Read the documentation

- [About Castmaker](src/content/docs/00-overview/index.md)
- [User Guide](src/content/docs/user-guide/index.md)
- [Architecture at a glance](src/content/docs/00-overview/architecture.md)
- [Operate Castmaker](src/content/docs/11-operations/index.md)
- [HTTP API](src/content/docs/09-api/index.md)
- [Testing](src/content/docs/12-testing/index.md)
- [Architecture decisions](src/content/docs/adr/index.md)

The four installation and release references live in this folder: [local ComfyUI](local-comfy.md), [managed installation](managed-installation.md), [themes](themes.md) and the [public release checklist](public-release.md).

## Edit the documentation

The pages are Markdown under `docs/src/content/docs/`, plus the four reference pages above. Each page starts with frontmatter holding a `title`, a `description` unique to that page and its sidebar `order`, followed by an H1 matching the title, which the site removes because it prints the title itself. Links are ordinary relative Markdown links and images are local files, so every page works on GitHub and on the local site. Screenshots live in `docs/assets/screenshots/` with the manifest `tools/docs_capture/capture.mjs` writes when it recaptures them. The writing rules are in [VOICE.md](VOICE.md), and `node docs/scripts/voice-check.mjs` reports the constructions they ban.

The route and request-model tables in the API pages are generated. `python3 tools/docs_api/generate.py` rewrites the tables between their `generated:api-reference` markers from the application's own routes, and `--check` fails when a table is stale.

## Build the local site

The repository includes the built site in `server/static/docs/`, so reading it needs only the application. After editing, rebuild and check it from the repository root:

```sh
npm --prefix docs ci
npm run docs:build
npm run docs:check
```

These are maintainer commands, and normal application setup installs none of the documentation tools. The build writes the site and a manifest recording the hash of every source input and output file, and the application serves a file only when its bytes match the manifest, answering any other request with a "page unavailable" 404. The public export verifies the same manifest before it includes the site ([Build and bundle the documentation](src/content/docs/11-operations/deploying-docs.md)).
