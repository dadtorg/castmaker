---
title: Cheat sheet
description: The commands, addresses, folders, keys and charges you need once Castmaker is set up, on one page.
sidebar:
  order: 0.25
---

# Cheat sheet

This page lists what you need once Castmaker is set up. Run every command in a terminal opened in the Castmaker folder.

## The commands

| What you want | What to do |
| --- | --- |
| Start Castmaker | `npm start` |
| Stop Castmaker | Press Ctrl+C in its terminal, or close that terminal |
| Install Castmaker, or finish an update | `npm run setup` |
| Get a help report | Open the machine pill at the bottom right and press COPY REPORT, run `npm run debug`, or double-click Castmaker Doctor in the Castmaker folder |
| Report a bug | Press the bug button beside the machine pill, capture the area, write what went wrong, press MAKE THE REPORT, then OPEN ON GITHUB |
| Read the diagnostic log | `npm run trace` |
| Stop the rented machine from a terminal | `npm run setup -- runpod stop` |

On Windows, if PowerShell says `npm.ps1 cannot be loaded`, type `npm.cmd` in place of `npm`.

Castmaker is one program, and it runs in the terminal where you started it. That program shows the screens, sends the writing tasks and sends the picture descriptions to the renderer. Keep its terminal open while you work, because closing it stops all of that. Closing the browser tab leaves Castmaker running.

## The addresses

| Page | Address |
| --- | --- |
| Castmaker | `http://127.0.0.1:8421` |
| This documentation | `http://127.0.0.1:8421/docs/` |
| Writer setup | `http://127.0.0.1:8421/#writer` |

Castmaker uses the next free port when 8421 is taken. The terminal prints the address it chose.

## The folders

| System | Library folder |
| --- | --- |
| macOS | `~/Library/Application Support/castden` |
| Linux | `$XDG_DATA_HOME/castden`, or `~/.local/share/castden` when that variable is not set |
| Windows | `%LOCALAPPDATA%\castden` |

The library folder holds your characters, outfits, scenes, pictures and saved keys. The Castmaker folder holds the program. [Install and start Castmaker](installation.md#where-your-library-is-stored) explains how to keep the library somewhere else.

## The keys

| Key | Where to enter or change it |
| --- | --- |
| Civitai token | The screen What is your Civitai token? in setup |
| OpenRouter key | The screen What is your OpenRouter key? in setup, or Castmaker's address followed by `/#writer` |
| RunPod key | The screen What is your RunPod key? in setup |

Setup asks for the keys in this order. OPEN SETUP in SETTINGS → SETUP opens setup from Studio, and reads CONNECTIONS once every step is done. Setup saves your keys in the library folder and keeps each one until you replace it. It checks a saved Civitai token and a saved RunPod key again each time you reach their screens. A new OpenRouter key has to pass TEST THE WRITER.

## The charges

| What bills | When it bills | How to end it |
| --- | --- | --- |
| The rented machine | By the hour while it runs | Open the machine pill at the bottom right and press STOP THE MACHINE |
| The model disk on RunPod | By the month until you delete it | Delete it at [console.runpod.io/user/storage](https://console.runpod.io/user/storage). Its name starts with `castden` |
| OpenRouter | For each writing task | Nothing runs between sessions |

The rented machine also stops itself when nobody is using it. Closing Castmaker's terminal leaves the machine running until that happens. Keeping the model disk lets the next session start without downloading the models again. [Stop and uninstall](stop-and-uninstall.md) ends every charge, step by step.

## The update steps

1. Make a backup with BACK UP NOW in SETTINGS → DATA.
2. Stop the rented machine, then press Ctrl+C in Castmaker's terminal.
3. Run `git pull` in the Castmaker folder.
4. Run `npm start`.
5. Choose OPEN STUDIO if a setup screen shows it.

[Update Castmaker](updating.md) covers a ZIP download and explains each step. [Troubleshooting](troubleshooting.md) lists problems by what appears on screen.
