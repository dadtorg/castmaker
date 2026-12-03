# Documentation screenshots

`capture.mjs` renders the actual React components with the existing neutral
catalog test fixture, then captures that markup in headless Chromium at
1440 × 1000. Server-side rendering skips effects and callbacks; all browser
network requests are blocked and any attempted request fails the capture.
No application server, production catalog, credentials or provider is used.
Image records are cleared so the real placeholder UI is shown, except on the
last setup screen. That capture reads `web/tests/fixtures/example-frame.json`
and is served the first frame of a test library from the folder given with
`--examples`, without metadata. The manifest records the picture's SHA-256.
Without `--examples`, that capture keeps its published image.

`app_capture.mjs` takes the `first-*` screens of the first-hero guide from a
running Castmaker on this computer whose library holds an RPG hero with
armor and a finished set. It opens Studio in headless Chromium, walks NEW HERO,
the hero, the armor picker, an armor, the armor's NEW SET lightbox, the set's
side drawer, the set and the Gallery, and records the SHA-256 of every picture
the app served for each screen. It types into the NEW HERO lightbox and never
presses a button that writes or renders. Every request to another host fails
the capture, except the interface fonts.

```sh
node tools/docs_capture/app_capture.mjs \
  --browser "$BROWSER_PATH" \
  --playwright "$PLAYWRIGHT_MODULE_PATH" \
  --python "$PYTHON_WITH_PILLOW" \
  --url http://127.0.0.1:8421 \
  --hero "Hero name" --armor "Armor name" --set "Set title" \
  --age 34 --brief "The brief to show in the NEW HERO lightbox"
```

State seeds follow `web/tests/catalog-render.test.ts`. The setup animation is
seeded at its settled visible state. The product's shared Help link is included.
These screenshots document synthetic example states, not completed operations.

Maintainer prerequisites: installed web development dependencies, an external
`playwright-core` module, a compatible Chromium executable, and Python with
Pillow. They are not application runtime dependencies.

```sh
node tools/docs_capture/capture.mjs \
  --browser "$BROWSER_PATH" \
  --playwright "$PLAYWRIGHT_MODULE_PATH" \
  --python "$PYTHON_WITH_PILLOW" \
  --examples "$EXAMPLE_RENDERS"
```

The command writes PNGs and their SHA-256 manifest under
`docs/assets/screenshots/`. It re-encodes every PNG without metadata and closes
the browser on completion or error. Review the images before publishing them.
