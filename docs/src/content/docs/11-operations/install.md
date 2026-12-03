---
title: "What setup and start do"
description: "What npm run setup, npm start and npm run dev do, the options they accept, and what each run checks."
sidebar:
  order: 2
---

# What setup and start do

The whole installation is two commands with no file to edit in between: `npm run setup` prepares and starts Castmaker, and `npm start` (or `npm run dev` while developing) runs it afterwards. Every credential is collected by the setup screens, so `.env` stays optional. The [User Guide](../user-guide/installation.md) walks through the same steps for a first-time user; this page records what the commands do.

## Requirements

The launcher needs Node.js 20 or newer and refuses to continue on an older version. It also needs Python 3.11 or newer, the floor set by `requires-python` in `pyproject.toml`, and it finds one itself: it tries `python3`, `python` and `py -3` in that order, uses the first that can create a virtual environment with pip, and otherwise downloads a private Python 3.12 with uv, fetching uv as well when it is not installed. An internet connection is needed during setup to download the locked dependencies.

## What `npm run setup` does

1. Checks the Node.js version and takes a lock, so that two setups cannot run at once for the same checkout.
2. Creates its state folder outside the checkout, at `<application data>/bootstrap/<hash of the checkout path>` unless `CASTDEN_BOOTSTRAP_HOME` names another place.
3. Copies `.env.example` to `.env` with owner-only permissions when `.env` does not exist yet.
4. Creates the Python environment if its fingerprint changed, installs `requirements.lock` with hash checking and binary packages only, and installs the Castmaker project into it.
5. Prepares the library folder.
6. Runs `npm ci` in `web/` when the browser dependencies changed, and builds the browser application when its sources or dependencies changed.
7. Records the fingerprints of the Python environment, the browser dependencies and the build in `installation.json`, then starts the server and opens the browser.

Setup accepts `--no-open` to skip opening the browser, `--prepare-only` to stop after step 7's recording, `--check` to verify the recorded fingerprints without changing anything, and `--port NUMBER` to ask for a port between 1024 and 65535. `npm run setup -- runpod …` hands over to the managed RunPod installer instead ([managed installation](../../../../managed-installation.md)).

## `npm start` and `npm run dev`

`npm start` verifies the recorded fingerprints. When any of them no longer matches the checkout, which is what happens after an update, it installs and rebuilds what changed before it starts. When Castmaker is already running for this checkout, it reuses that server; when the running server was started from an older build, it asks for that server to be stopped first. Otherwise it starts the server on port 8421, or the next free port at or above it, waits until the server answers, and opens the browser.

`npm run dev` starts the server and the Vite development interface together, on port 8421 and port 5273 or the next free ports, prints both addresses and opens nothing. The interface forwards API requests to the server's actual port, which `CASTDEN_LIBRARY_PORT` carries.

## Checking each stage

| Stage | How to confirm it |
|---|---|
| Prerequisites installed | `npm run setup -- --check` reports them ready. |
| Server running | The printed address answers, and `/api/health` returns the product and version. |
| Studio installed | OPEN STUDIO has completed and Studio opens the library. |
| Services connected | The renderer and writer checks in setup show ready. |
| Generation working | A first picture or a first writing job finishes. |

After an update, `npm start` prepares what changed; [Update Castmaker](../user-guide/updating.md) lists the whole sequence. The server listens on 127.0.0.1 only ([ADR 0001](../adr/0001-loopback-single-operator.md)).
