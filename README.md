# Castmaker

**Community:** [r/castmaker](https://www.reddit.com/r/castmaker/) for questions, ideas and your pictures. [GitHub issues](../../issues/new/choose) for bugs.

<p align="center"><img src="docs/assets/screenshots/showcase.png" alt="Keldrin Marr, an old dwarf warrior, at the broken gate of a mountain hold: picture 5 of the set The Gatekeeper's Vow." width="100%"></p>

**Make one character, in every picture.** Describe a hero once, give them armor, and place them in a scene. Castmaker writes every picture's description and renders it, and the same person comes back in each one. The pictures on this page were rendered with the included RPG theme and its `rpgv7.3` recipes, each hero from a short brief of their own.

Castmaker is a studio built on ComfyUI, made for people with no ComfyUI skill. Its own interface replaces ComfyUI's. It rents and sets up a RunPod machine for you, or it prepares a ComfyUI you already run. On RunPod a picture costs between $0.009 and $0.02. A long batch sits near the low end, because the machine starts once for the whole batch. One machine renders about 3 pictures a minute, at 1184 × 2112 for a portrait and 2112 × 1184 for a landscape.

<p align="center"><img src="docs/assets/screenshots/showcase-armory.png" alt="Keldrin Marr beside the two armors in his ARMORY, each on its own reference picture." width="100%"></p>

<p align="center"><img src="docs/assets/screenshots/showcase-set.png" alt="Aelith Varyn, a high elf mage, in a ruined tower during a storm of lightning: picture 3 of the set The Lightning Ward." width="100%"></p>

## New features

**December 2026**

- **Your own ComfyUI.** Setup's "I already run ComfyUI" choice finds the ComfyUI running on your computer by itself, Desktop, Portable or a manual install. It reads your graphics card and says whether it can run the RPG theme: an NVIDIA card with 22 GB or more is ready, and an Apple chip works slowly. Before anything is written, it lists each file with its folder and size (about 19 GB for RPG), the node pack and the Python packages it adds. Your packages keep their versions. It downloads with live speed, asks you to restart ComfyUI, waits for the new nodes and renders your first picture. Tested on Windows with ComfyUI Portable 0.48 and a 24 GB card.
- **A clearer theme drop.** Dropping a theme's zip opens one box that shows which model files it adds and which ones you already have, and whether your card has the memory for it. On RunPod the same box shows the first-install cost and what the larger drive costs each month.
- **Theme updates.** An installed theme that has a newer release shows UPDATE in SETTINGS → THEMES and in a line above every page. Castmaker installs only a release its publisher list names.

## How it works

1. **A hero.** Choose an exact age and write two lines. The writer names the hero and fills their card, and the renderer draws the portrait and two armors from the theme's library.
2. **Armor.** Each armor has its own reference picture, so you check the clothing before any scene uses it.
3. **A set.** Press NEW SET on an armor, pick a frame shape and a number of pictures, and Castmaker plans the scene and renders it, picture after picture.

Your library stays on your computer. The writer works through OpenRouter. Hero and armor writing goes to `openai/gpt-6-luna`, served by OpenAI, which may keep what it is sent. Everything else goes to `deepseek/deepseek-v4.1-flash-1017`, on providers that keep nothing. The renderer is ComfyUI, either on a machine rented from RunPod, which Castmaker sets up for you and shows the price of first, or a ComfyUI you already run. SETTINGS holds each theme's defaults, how a theme moderates what reaches the renderer, the tools that remove work for good, and a Recipe Workshop that renders a set again in a changed style so the two can be compared. This is version 1.0.0, a test launch. More themes are planned: horror, science fiction and the backrooms.

## Requirements

Setup needs Node.js 20 or later with npm. It uses the computer's Python when that is a version from 3.11 to 3.14, and otherwise downloads a private copy for Castmaker, so Python needs no separate installation. On Windows, if PowerShell says `npm.ps1 cannot be loaded`, type `npm.cmd` in place of `npm`. The browser application's own tests need Node.js 22.18 or later; on an older Node, `npm test` reports them as not run and still runs everything else. Rendering needs a RunPod account with credit, or your own ComfyUI on an NVIDIA card with 22 GB of memory or more. Both need a Civitai API key for the model downloads. Writing needs an OpenRouter key or another OpenAI-compatible text service.

## Start here

Open a terminal in this folder and run:

```sh
npm run setup
```

Setup prepares a private Python environment, installs and builds the application, creates the library folder and opens the local setup page in your browser. Keep the terminal open while you use Castmaker. [Before you start](docs/src/content/docs/user-guide/before-you-start.md) lists the five things to have ready, with download links, and [Setup and connections](docs/src/content/docs/user-guide/setup.md) shows every setup screen. [Your first hero, armor and set](docs/src/content/docs/user-guide/first-hero.md) walks through the pictures above, screen by screen.

For later sessions, run:

```sh
npm start
```

The [cheat sheet](docs/src/content/docs/user-guide/cheat-sheet.md) lists every command, address, folder and key on one page.

When something goes wrong, double-click Castmaker Doctor in this folder (`.command` on a Mac, `.cmd` on Windows), or run `npm run debug`. It checks the installation, lists what is missing and writes a report you can paste into a GitHub issue, with your keys and personal paths removed.

A completed installation opens Studio, and an unfinished one returns to setup. The application serves its documentation at `/docs/` on its local address, normally `http://127.0.0.1:8421/docs/`, and the same pages are readable in this repository.

## Community

Castmaker is new, and its first users are testing it with us. Tell us what works and what breaks.

| For | Go to |
| --- | --- |
| A bug or a broken screen | A [GitHub issue](../../issues/new/choose), with the report from `npm run debug` or from the bug button beside the machine pill |
| Questions, ideas and your pictures | [r/castmaker](https://www.reddit.com/r/castmaker/) |

This repository covers Castmaker and its RPG theme. Adult content is off-topic here, in issues and in pull requests alike. Questions about adult themes go to [r/castmaker18](https://www.reddit.com/r/castmaker18/), which is for adults only.

## Go further

| Need | Read |
| --- | --- |
| Use the application, page by page | [User Guide](docs/src/content/docs/user-guide/index.md) |
| Understand what Castmaker is made of | [About Castmaker](docs/src/content/docs/00-overview/index.md) and [Architecture at a glance](docs/src/content/docs/00-overview/architecture.md) |
| Operate an installation | [Operate Castmaker](docs/src/content/docs/11-operations/index.md) |
| Call the API from a script | [HTTP API](docs/src/content/docs/09-api/index.md) |
| Install or write a theme | [Themes](docs/themes.md) |
| Prepare a public distribution | [Public release checklist](docs/public-release.md) |

## Choose a rendering path

Castmaker renders on a rented RunPod machine or on a ComfyUI you already run.

**On RunPod.** Use setup's guided rental or the [managed installer](docs/managed-installation.md). It shows the storage, the compute and the spending limits before creating anything. The disk holding the model files stays after the machine is released and RunPod keeps charging for its storage until you delete it. Castmaker stops an idle machine on its own. Checking in the RunPod console that every machine is stopped remains your responsibility.

**On your own ComfyUI.** Start ComfyUI, run setup and choose I already run ComfyUI. Setup finds it, checks your card and asks before it downloads anything. [Setup and connections](docs/src/content/docs/user-guide/setup.md#your-own-comfyui) shows each screen, and the [local ComfyUI reference](docs/local-comfy.md) has the details. Your own ComfyUI is new, so tell us how it goes on your machine.

The writer is configured separately from rendering. Setup asks for one OpenRouter key and tests it before it rents a renderer. The two writing models are built in. [Setup and connections](docs/src/content/docs/user-guide/setup.md) explains the connection checks and the first real task, which is what proves that writing works.

## Where your work lives

The library lives in an application data folder outside this source folder, so updating or deleting the source leaves your work in place. Back up that whole folder, or use BACK UP NOW in Studio's SETTINGS, before moving or upgrading an installation ([Settings and backups](docs/src/content/docs/user-guide/settings.md)). Writing sends each task's text to the writer you configured, and rendering sends workflows and prompts to your renderer, so both leave the computer whenever those services run elsewhere.

## Release status

The checked-in RunPod descriptor, `infra/runpod/release.json`, identifies the qualified renderer release `2026.10.11.1` by immutable image references and a requirements digest. The qualification covers those recorded images and requirements: a different image is refused for ordinary rentals until it is qualified, and a local GPU installation is checked by setup's own connection and file checks. The source repository contains no model weights, which a renderer downloads from their declared sources.

## Development

| Folder | Holds |
| --- | --- |
| `server/` | The local host: the loopback boundary, setup, readiness, Studio activation and the documentation routes |
| `engine/` | The catalog, prompt assembly, the writer and render jobs, backups and drop-ins |
| `web/` | The setup screens and Studio |
| `packages/` | The RPG theme and the interface translations |
| `installer/` | Setup's checks, theme installation, local ComfyUI preparation and the managed RunPod installer |
| `farm/` | Recipes, the RunPod client and the farm ticket queue |
| `infra/runpod/` | The rented renderer's image and its qualified release descriptor |
| `worlds/` | The YAML world used by setup's proof render |
| `docs/` | The documentation and its local site |
| `tests/` | The Python suites and boundary tests |
| `tools/` | The public export, the documentation generators and the provider contract tool |

Development needs Python 3.11 or later on the computer. Install the development dependencies and run every check:

```sh
python3 -m pip install -e '.[dev]'
npm --prefix web ci
npm test
```

`npm test` runs the Python suites, the browser typecheck and the browser tests, and reports each as passed, failed or not run. [Testing](docs/src/content/docs/12-testing/index.md) describes the test tree and the documentation checks. Read the [contribution guidance](CONTRIBUTING.md) before changing a contract or preparing a release. The tests use temporary data and synthetic providers, and anything that contacts a live provider is a separate, explicit step.

## License

Castmaker is free for noncommercial use under the PolyForm Noncommercial License 1.0.0, in [LICENSE.md](LICENSE.md). Commercial use needs a separate license, and [NOTICE.md](NOTICE.md) explains how to ask for one and lists the third-party software and models Castmaker uses. Contributions are accepted under the [contributor agreement](CONTRIBUTOR-AGREEMENT.md). The model files a renderer downloads stay under their publishers' own terms, which NOTICE.md lists with their sources.
