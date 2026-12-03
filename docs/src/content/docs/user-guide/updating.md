---
title: Update Castmaker
description: Back up, replace the program folder with a newer version, and run npm start, which upgrades the library.
sidebar:
  order: 11
---

# Update Castmaker

An update replaces the Castmaker folder, which holds the program, and leaves the library folder, which holds your work, where it is. Setup then brings the program's dependencies up to date, and Studio upgrades the library's format when the new version needs it.

## Update step by step

1. Let running jobs finish, then make a backup with BACK UP NOW in SETTINGS → DATA ([Settings and backups](settings.md#back-up-your-library)).
2. If you use RunPod, stop the machine and wait until Castmaker confirms that it was released.
3. Stop Castmaker with Ctrl+C in its terminal.
4. Get the new version. If you cloned the folder with Git, run `git pull` inside it. If you downloaded a ZIP, download the new one, extract it, and copy your `.env` file from the old folder into the new one when you changed it, for example to set `FARM_DATA`.
5. In a terminal inside the Castmaker folder, run `npm start`. It installs whatever changed, upgrades your library and opens Castmaker. When the library's format changes, Castmaker first saves a checked copy of your library database next to it. If the upgrade cannot finish, the terminal says why, your library stays as it was, and Studio asks you to open setup.
6. Open a few characters, scenes and pictures to confirm that everything is there before starting new work.

`npm run setup` does the same preparation and stays available. If Castmaker was still running, `npm start` prepares the update and asks you to stop that copy first.

## After the update

An upgraded library opens only in the new version or later versions, so keep the backup from step 1 until you are sure you will stay on the new version. Settings you saved in setup, such as your writer and renderer connections, live in the library folder and carry over.

A new version can also use a new renderer release for RunPod. The first rental after such an update runs a full installation instead of a quick restart, and it checks the renderer with test pictures, within the installation spending limit you confirm. Your own ComfyUI may need the helper run again; setup's file checks name anything that is missing.
