---
title: Castmaker documentation
description: The user guide for making characters, scenes and pictures with Castmaker, and the technical reference for operating and extending it.
---

# Castmaker documentation

Castmaker builds a library of pictures around reusable characters, their outfits and the scenes they appear in. It runs on your own computer. This documentation has two parts: one for making pictures, and one for working on the code.

## Make pictures

The [User Guide](user-guide/index.md) follows the screens from installation to a first set of pictures. The [cheat sheet](user-guide/cheat-sheet.md) lists the commands, addresses, folders, keys and charges on one page.

| What you want | Where to go |
|---|---|
| Install Castmaker for the first time | [Before you start](user-guide/before-you-start.md) |
| Start Castmaker again | [Cheat sheet](user-guide/cheat-sheet.md) |
| Make a first hero, armor and set | [Your first hero, armor and set](user-guide/first-hero.md) |
| Learn the screens | [Find your way around Studio](user-guide/studio.md) |
| Stop every charge | [Stop and uninstall](user-guide/stop-and-uninstall.md) |
| Fix a problem | [Troubleshooting](user-guide/troubleshooting.md) |

## Work on the code

| What you want | Where to go |
|---|---|
| Install and maintain Castmaker | [Operate Castmaker](11-operations/index.md), with [what setup and start do](11-operations/install.md) and every [configuration setting](11-operations/configuration.md) |
| Prepare a renderer | [Local ComfyUI](../../../local-comfy.md) for a computer you control, [managed installation](../../../managed-installation.md) for RunPod |
| Understand the design | [Architecture at a glance](00-overview/architecture.md), then the [domain model](01-concepts/index.md) and the [architecture decisions](adr/index.md) |
| Write a script or integration | The [HTTP API](09-api/index.md), whose route tables are generated from the running application |
| Install or write a theme | [Themes](../../../themes.md) |
| Change the code | [Testing](12-testing/index.md), and the [public release checklist](../../../public-release.md) before a distribution |

The application serves this site at `/docs/` on its local address, and the Help link in setup and Studio opens it. The same Markdown files are readable on GitHub, so the documentation remains available when the application cannot start.
