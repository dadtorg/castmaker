---
title: Troubleshooting
description: Find the message you see, apply its fix, recover interrupted work, and send a useful report.
sidebar:
  order: 13
---

# Troubleshooting

Every problem Castmaker detects comes with a message that names what failed and what to do. Start from that exact message, keep your library folder as it is while you investigate, and fix the named cause before starting new work.

## Starting Castmaker

| What you see | What to do |
| --- | --- |
| `npm` or `node` is not found. | Install Node.js from nodejs.org, open a new terminal, and check with `node --version`. |
| "npm.ps1 cannot be loaded because running scripts is disabled." | PowerShell refused to run `npm`. Type `npm.cmd run setup`, or open Command Prompt and run `npm run setup` there. |
| "The Python on this computer cannot install what Castmaker needs." | Nothing is wrong. Setup prepares its own private Python and carries on. The lines after this message say what your Python could not install. |
| "The last attempt did not finish" appears on a setup screen. | Castmaker restarted after a setup attempt failed, and the note keeps the reason. Press the screen's button to try again from where it stopped, or press DISMISS to remove the note. Castmaker hides this note after an update, because the reason came from older code. |
| The pill at the bottom right says MACHINE OFF and your renders are waiting. | The machine stopped itself or you stopped it. Writing carries on without it, and renders wait in the queue. Open the pill, read the price and press START THE MACHINE. It starts on the same disk with no new download and no test render, and the waiting renders begin when it is ready. |
| The pill says MACHINE NEEDS YOU. | Open it to read the reason. Press START THE MACHINE to try again, or COPY REPORT to ask for help. |
| Setup will not carry on after you stopped it or after repeated failures. | Stop the machine, delete the disk at [console.runpod.io/user/storage](https://console.runpod.io/user/storage) (its name starts with `castden`), then choose SET UP THE RENDERER. Castmaker treats a missing disk as a new setup, makes a new disk and downloads the models again. |
| "RunPod refused to start the machine." | RunPod's own reason follows that sentence. Nothing was rented and the disk is kept. Fix what RunPod names, then set up again. |
| "On Windows, keep Castmaker's data inside your user profile" | Set `FARM_DATA` in the `.env` file to a folder under your user folder, then run `npm run setup`. |
| "Node.js 20 or newer is required." | Install the current LTS release of Node.js, then run the command again. |
| Setup stops while preparing dependencies. | Read the last lines in the terminal; they name the cause, usually the internet connection, free disk space or folder permissions. Fix it and run `npm run setup` again. |
| `npm start` takes longer than usual after an update. | It is installing and rebuilding what changed, and it opens Castmaker when it finishes. |
| "Castmaker is already running at …" | Use that address. When the message asks you to stop the running copy, press Ctrl+C in its terminal and start again. |
| "Another Castmaker instance is using this Studio." | Another copy of Castmaker, perhaps from a second folder, has the library open. Close it, then reconnect. |
| Castmaker refuses to start because of the library location. | The library folder is inside the Castmaker folder. Set `FARM_DATA` in `.env` to a folder outside it ([Install and start Castmaker](installation.md#where-your-library-is-stored)). |
| The library is under `AppData\Local\Packages\Claude_…\LocalCache\Local\castden` instead of `%LOCALAPPDATA%\castden`. | Castmaker was started from the Claude desktop app, and Windows gives that app its own `%LOCALAPPDATA%`. The library there is complete. Start Castmaker the same way each time, or set `FARM_DATA` in `.env` so every start uses one folder. |
| The browser cannot reach Castmaker. | Check that the terminal running Castmaker is still open and use the address it printed. Run `npm start` if it stopped. |

## Connections and rendering

| What you see | What to do |
| --- | --- |
| The ComfyUI test fails. | Check that ComfyUI is running at the address in setup, and that its token is in the token field. Choose TEST THE CONNECTION again. |
| A model or node is named as missing. | Run the [ComfyUI helper](../../../../local-comfy.md) again on the ComfyUI computer, or `npm run setup -- runpod repair` for a rented renderer, then check again. |
| Only one style is unavailable. | That style lacks one of its own files. Add the file or choose another style; the rest keep working. |
| The writer test fails. | Check that the address, the key and the model name all belong to the same service, save them, and test again. Setup rents nothing until this test passes. |
| Renting refuses because the theme or workflows changed after qualification. | The Castmaker folder differs from the released version that was tested on RunPod. Replace it with an unmodified copy of the release. |
| "RunPod needs at least $5 in the account before it makes a disk" | RunPod makes a disk only for an account holding $5 or more. Nothing was created. Add credit at [console.runpod.io/user/billing](https://console.runpod.io/user/billing), then choose SET UP THE RENDERER again. |
| "The rented machine is running, but its renderer has not answered yet." | ComfyUI is still loading on the machine. Wait a minute and try again. Your work is kept. |
| Setup says no GPU is free in your region. | RunPod has no card free in the region that holds your disk. Setup checks every 15 seconds for up to 30 minutes and rents the first card that comes free. Only the disk bills during that time. If the wait ends, choose SET UP THE RENDERER again, and setup carries on with the same disk. |
| RunPod shows STOPPING… for a long time. | Castmaker is waiting for RunPod to confirm the release. Keep Castmaker open, and check [console.runpod.io/pods](https://console.runpod.io/pods) if it does not finish. |

## Work in Studio

| What you see | What to do |
| --- | --- |
| A card or set is HELD. | Read its reason. The usual causes are a missing exact adult age, an empty cast or a missing outfit. |
| Jobs stay QUEUED. | Check the dock's lane message and SETTINGS → RENDERING, and reconnect the renderer or the writer in setup. Avoid resubmitting in the meantime, since each click queues more work. |
| "Rendering was interrupted before its result arrived." | Castmaker restarted while a picture was being drawn. Look in the gallery first; retry only if the picture never arrived. |
| CONFLICT: REVIEW appears. | The record was saved elsewhere while you edited it. Compare both versions and choose one. |
| A picture is missing from the gallery. | Portraits and outfit plates are in SETTINGS → HISTORY. For a scene shot, check that its job finished. |
| Studio asks you to open setup, or OPEN STUDIO appears again. | Choose OPEN STUDIO in setup. It checks the RPG theme and brings the library up to date, keeping your work. |
| "A restore could not be verified, so Studio stays closed." | A restore was interrupted. Restore one of your backups from SETTINGS → DATA, then reconnect. |

## Resume an interrupted RunPod installation

Run commands from the same Castmaker folder, so that they use the same library folder, which records every rented resource and every partial download. `npm run setup -- runpod status` shows where the installation stopped without contacting RunPod, `resume` continues it with the saved plan and limits, `repair` checks a finished installation again, and `stop` releases the machine. A lost network reply can leave an operation's outcome unknown, and in that case Castmaker checks with RunPod before repeating it. Starting over with a new library folder would lose track of resources that still exist on your account. The [managed installation reference](../../../../managed-installation.md#resume-inspect-and-stop) describes each command.

## Your own ComfyUI

Start ComfyUI before setup checks it. If setup cannot reach it, open its address in a browser on the same computer. If another program holds port 8188, find out which one before changing anything. Castmaker never stops a running ComfyUI. When setup says your card is too small, RENT A GPU INSTEAD switches to the rented path and keeps everything else you entered. After Fix it for me, restart ComfyUI. If the new nodes do not load, ComfyUI's console names the error. A download that stops keeps what it fetched, and Fix it for me resumes it.

## Report a problem

When something does not work, ask Castmaker for a help report. In the Castmaker folder, double-click **Castmaker Doctor**: `Castmaker Doctor.command` on a Mac, `Castmaker Doctor.cmd` on Windows. A window opens, runs the checks and stays open until you press a key. The first time on a Mac, macOS may ask whether to open a file from the internet: right-click the file, choose Open, then confirm. From a terminal in the Castmaker folder, the same check is:

```sh
npm run debug
```

The quickest report is COPY REPORT in the machine pill at the bottom right of every screen. It puts the report on your clipboard, and your keys are not included. In a terminal, type `npm run debug`. `npm run doctor` runs the same check. `npm doctor`, without the word `run`, is npm's own checkup and knows nothing about Castmaker.

To report a bug from the screen where it happened, press the bug button beside the machine pill. Press CAPTURE AN AREA and drag over the problem; the browser asks once whether Castmaker may see this tab. Write what went wrong and press MAKE THE REPORT. The report goes to your clipboard with your words and the screenshot's name at the top and the details folded below. OPEN ON GITHUB opens a new issue with its title filled in: paste the report there, and drag in the screenshot from OPEN THE SCREENSHOT FOLDER. The screenshot stays in the `bug-reports` folder of your library until you add it yourself. Keys, prompts, story text, image file names and network addresses are left out of the report. Read it before you post it.

The doctor checks Node.js, setup, the `.env` file, your keys, the library, the last rental and the server's recent errors, then lists what looks wrong at the top. It reads the latest failed jobs and the rental log, saves everything to a dated file in the `Debug` folder inside the Castmaker folder and copies it to your clipboard. The last line in the window gives the file's exact path, and each run keeps its own file. Paste it into a new issue on the project's GitHub page. Keys and tokens appear only as set or not set, and your home folder and this computer's name are removed. Read the report before you post it, and remove anything else you prefer to keep private. When Castmaker is running, SETTINGS → SETUP → COPY A HELP REPORT copies the same report.

`npm run trace` shows where Castmaker's diagnostic log is and prints its last lines. The log is off by default: start Castmaker with `CASTDEN_TRACE=1` set (on macOS and Linux, `CASTDEN_TRACE=1 npm start`), reproduce the problem, and run `npm run trace` again. `npm run trace -- --clear` starts a fresh log.

A useful report gives the Castmaker version, the operating system, what you did, the exact message, and whether the problem appears during setup, writing, rendering or saving. Remove keys, tokens, personal paths and private creative content from anything you attach, and never attach the library folder or the `.env` file.
