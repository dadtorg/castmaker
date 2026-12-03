---
title: Install and start Castmaker
description: Run setup once, open Castmaker in the browser, start it again later, and find where your library is stored.
sidebar:
  order: 1
---

# Install and start Castmaker

Castmaker runs as a small program on your computer and shows its screens in your web browser. The computer that runs it holds your library. Rendering can happen on the same computer, on another computer of yours, or on a rented RunPod machine, and the library stays on this computer in every case.

## Run setup

Open a terminal in the Castmaker folder ([Before you start](before-you-start.md#the-castmaker-folder-and-a-terminal) shows how) and run:

```sh
npm run setup
```

Setup checks Node.js, prepares a private Python environment, creates the library folder, installs and builds the browser application, starts Castmaker and opens it in your browser. The first run downloads software, so it takes longer than later runs. If the browser does not open, copy the address that the terminal prints, normally `http://127.0.0.1:8421`, into the browser's address bar.

Keep the terminal open while you use Castmaker, because closing it stops the program. If setup stops with an error, the last lines in the terminal name the problem and what to do about it. Fix that and run the same command again; running setup again never changes your library.

The browser now shows the first-run screen. Continue with [Setup and connections](setup.md).

## Start it again later

```sh
npm start
```

`npm start` opens Castmaker without installing anything. After you download a newer version it asks you to run `npm run setup` first, as [Update Castmaker](updating.md) describes. If Castmaker is already running, the command opens the running copy instead of starting a second one.

The [cheat sheet](cheat-sheet.md) lists this command with the others.

To stop Castmaker, press Ctrl+C in its terminal or close the terminal. Closing the browser tab leaves the program running. A rented RunPod machine keeps running and billing until you press its STOP control or its idle timer runs out, whatever happens to the browser or the terminal ([Jobs and rendering](jobs.md#stop-waiting-work-and-rented-machines) explains both).

## Where your library is stored

Castmaker keeps the library in an application-data folder outside the Castmaker folder:

| System | Library folder |
| --- | --- |
| macOS | `~/Library/Application Support/castden` |
| Linux | `$XDG_DATA_HOME/castden`, or `~/.local/share/castden` when that variable is not set |
| Windows | `%LOCALAPPDATA%\castden` |

The folder keeps its original name, `castden`, so existing libraries keep working. Inside it, `studio/catalog.db` holds your characters, outfits, scenes, prompts and choices, `studio/renders` holds the pictures, `studio/sources` holds the renderer's original files, and `studio/backups` holds the backups made from Settings. The same folder stores your connection settings, including your service keys, and the records of any rented machines.

To keep the library somewhere else, set `FARM_DATA` to the chosen folder in the `.env` file inside the Castmaker folder before the first run. Castmaker refuses to start when the library folder is inside the Castmaker folder, because replacing the program folder during an update would then delete the library. On Windows the folder also has to be inside your user folder, because your keys are saved there and only your account should read them. [Settings and backups](settings.md) explains how to back up the library and move it to another computer.
