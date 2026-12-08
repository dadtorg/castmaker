---
title: Settings and backups
description: Maintain connections, back up and restore your library from Settings, move it to another computer, and clean up safely.
sidebar:
  order: 10
---

# Settings and backups

SETTINGS gathers the connections, the renderer controls and the library tools. Some tabs show their full controls only after the RPG theme is installed; when a tab points to setup, choose OPEN SETUP and finish the step it names.

| Tab | Purpose |
| --- | --- |
| SETUP | Returns to the guided connection and installation screens, and holds the defaults for each theme. |
| HISTORY | Shows recent scene pictures, portraits and outfit plates. |
| RENDERING | Shows the renderer's status and its queue. |
| RUNPOD | Shows a rented machine's status, its timers and its STOP control. |
| THEMES | Lists the installed themes and installs a drop-in theme. |
| DATA | Reports the library's size, backs it up and restores it, removes work for good, and shows how fast each step runs. |
| INSTRUCTIONS | Holds the standing instructions the writer follows. |
| PERFORMANCE | Shows how long recent requests took. |
| WORKSHOP | Renders a set's pictures again on changed style settings, side by side, and saves a column as a style of your own. |

## Defaults per theme

SETUP → DEFAULTS PER THEME is a grid with one row per installed theme. RENDER ENGINE picks the style that renders every character, wardrobe plate and set that names no style of its own. A character or a set with its own style keeps it. MODERATION picks how new renders of that theme are moderated. DATASET TAGS picks where the DATASET page's tags come from: Free reads what each set asked for, Qwen reads the finished picture ([Review and organise images](gallery.md#browse-every-frame-by-its-tags)). A cell reads No choice available when the theme offers one style, and No rule available when the theme declares no moderation rules. A style the theme does not offer is refused.

## Prompt moderation

A theme can declare moderation rules: an age floor, words it replaces, and an optional rewrite step. The rules run when a render is queued, on the text sent to the renderer. The stored prompt stays exactly as the writer wrote it, so editing and re-rendering always start from the original.

| Mode | What a new render gets |
| --- | --- |
| OFF | The stored text as written. |
| CODE | The theme's rules applied in code. An age under the theme's floor is raised to it and each listed word is replaced. A text no rule matches is sent unchanged. |
| LLM | The CODE result, then the scene sentences after the identity sentence rewritten by the writer's model on a closed route. When the rewrite fails its check, the CODE text is sent and the frame records why. |

CODE is the default for a theme that declares rules. LLM needs the writer connected to OpenRouter and is refused by name when it is not. Turning a theme's moderation OFF asks for confirmation first. The included RPG theme declares no rules, so it offers OFF only. A drop-in theme brings its own rules.

A picture whose render was moderated carries a MODERATED tag in the viewer, and the tag's hover lists what changed. A change of mode applies to renders queued afterwards.

![Settings page on its SETUP tab with the OPEN SETUP control.](../../../../assets/screenshots/settings.png)

The example shows the SETUP tab, which leads back to the guided setup.

## Try a style in the Recipe Workshop

WORKSHOP renders a set's pictures again on changed style settings, so you can compare them shot by shot. + NEW GRID asks what the rows are. A set gives every rendered picture of that set. Your characters give a diversity test: how different they stay from each other under each column. Their outfits give a consistency test: pick every outfit of a few characters and see whether one person holds up across them. Choose rows by hand, or roll a number at random. The first column is the ORIGINAL RENDER. Each + COLUMN changes the stack: add or remove a LoRA, change a weight, the steps, the CFG, the sampler or the model. A column offers only files the renderer holds, and never a file that only another theme's styles load. In a new column, START FROM AN OFFICIAL RECIPE lists the theme's own styles and every style you minted. Picking one fills the LoRAs, their weights, the steps, the CFG, the sampler and the model with that style's own. RENDER renders every row of every column with that row's own prompt, seed and canvas, so only the stack differs. A column edited after it rendered marks its pictures OBSOLETE until it renders again. Renaming a column changes nothing else, so its pictures stay current. While a column holds obsolete pictures, the amber ↶ in its header restores the settings they were rendered with: they are current again and nothing renders. RENDER replaces them, and the way back goes with them.

Hover a column's settings to see each LoRA as a row of weights: the original render's, the column on its left, then this column's. A LoRA whose weight changed from the column on its left is amber and bold.

Every column you save is remembered apart from its grid, and it stays when the set is gone. + FROM HISTORY lists these remembered columns with your minted styles, and adds one to the grid as a new column ready to change. A remembered column holds settings only, and it joins no style picker.

A star marks a picture worth keeping, and discard drops it from the grid. RENDER MATRIX builds a new grid on one picture, with two settings and a list of values each, one column per pair. RENDER DUPLICATE copies the grid's columns onto another set, unrendered, so you can trim them first. DELETE GRID on a grid's page, or the ✕ on its card, asks once and takes the grid out of the Workshop. Its waiting pictures leave the queue. Its finished pictures stay on disk, and the styles you minted from it keep working.

PROMPTS makes a grid of your own prompts, one per line, each line a row and each column a recipe. The text renders as you type it, with no character and no writer. + ADD IMAGE adds typed-prompt rows to any grid. A stated age must be in digits and 21 or over, and a line with no age gets an adult one.

✦ MINT saves a column as a style of your own. A minted style joins its theme's style picker and can be the theme's default in DEFAULTS PER THEME. Workshop pictures stay in the Workshop: they never enter a set or the gallery. Every row passes the same 21+ check as a set's own render, when you press RENDER and again when it renders.

## Add a LoRA to your disk

SETTINGS → RUNPOD lists every LoRA on your disk under LoRAs on your pod. OFFICIAL files come with a theme and stay in that theme's Workshop. YOURS shows in every theme's Workshop. The list folds under its title, and Castmaker remembers whether you left it open.

ADD LORA takes a civitai.com link to a LoRA built for Krea 2 or Krea 2 Turbo, the model your renders use. A link to a model's page takes its newest version built for that model. LOOK UP shows the file, its size and the most the download can spend, before anything is rented. INSTALL starts at once and rents a small machine for one download, with a limit of $2. While it runs, the row shows the download's progress. The file is verified against the size and SHA-256 the publisher lists, and the machine is released. Castmaker refuses a LoRA that CivitAI does not list publicly, and a file the publisher does not confirm is free of a real person's likeness.

REMOVE takes one of your files off the lists. The file stays on your disk, and adding it again brings it back.

## Maintain connections

While a setup step is unfinished, OPEN SETUP takes you back to it. Once every step is done the button reads CONNECTIONS. It lists the writer, the renderer, the disk and the keys. CHECK on a line reads that connection again and starts no machine. CHANGE opens its step in setup. SET UP THE WRITER, or `/#writer` after Castmaker's address, also changes the writer. After any change, test the connection and then try one small task before starting a large batch.

INSTRUCTIONS changes how the writer works on every later task, across all your characters and scenes. Keep a copy of your own wording before editing it, and try the change on one small brief first.

## Back up your library

SETTINGS → DATA holds the backup tools. BACK UP NOW makes a backup while Castmaker keeps running: a consistent copy of the library database and all your pictures, stored in the library folder under `studio/backups`. VERIFY checks a backup against the fingerprint recorded when it was made, and RESTORE puts a backup back after you type its name to confirm. Before a restore replaces anything, Castmaker makes a fresh backup of the current library, and it checks the result afterwards; when that check fails, it returns the library to how it was before the restore.

A backup made this way covers your characters, outfits, scenes, prompts, choices and the pictures shown in Studio. It leaves out the renderer's original files in `studio/sources`, your connection settings and keys, installed themes and model files. It also sits on the same disk as the library, so it protects against mistakes and damaged files and gives no protection against losing the disk. Copy the backup folders to another drive or to cloud storage from time to time.

## Move your library to another computer

Moving needs a copy of the whole library folder, which [Install and start Castmaker](installation.md#where-your-library-is-stored) locates on each system.

1. Let running jobs finish, or stop the waiting work.
2. If you use RunPod, stop the machine and wait until Castmaker confirms that it was released.
3. Stop Castmaker with Ctrl+C in its terminal, so that no file changes during the copy.
4. Copy the whole library folder to the new computer's matching location. Keep `catalog.db` and the files beside it together.
5. Install the same version of Castmaker on the new computer, start it, and check your characters, scenes and pictures before using the new copy.

The library folder contains your service keys, so protect the copy as carefully as the original and never attach it to a support request. On the new computer, the renderer address or other paths may need updating in setup. If you used RunPod, check the disks on your RunPod account before creating new ones, and run only one Castmaker against those rented resources at a time.

## Clean up safely

DATA reports the database, the number of pictures and any picture files missing on this computer. A picture recorded as missing usually means files were moved or copied incompletely, so look for them before removing records. Make a backup before any removal.

Deleting a character, an outfit or a set in Studio hides it and keeps its rows and pictures. REMOVE FOR GOOD removes rows and picture files inside one theme, in one of five scopes:

| Scope | What goes |
| --- | --- |
| EMPTY THE BIN | Everything already deleted. A date limits it to what was deleted before that day. |
| REMOVE ONE character | One character, their wardrobe, and every set where they are the only one cast. A set they share keeps them. |
| CLEAR BEFORE A DATE | Every set made before the day you pick, with its shots and pictures. |
| OLD RE-ROLLS | The older pictures of each shot. The newest picture stays and a starred picture stays. |
| CLEAR THE WHOLE THEME | Every character, outfit, set and picture of the theme. Labels and settings stay. You type the theme's name to confirm. |

Each scope shows what it would remove before it runs. Work still rendering blocks a removal, and starred work stays unless you include it on purpose. The finished jobs of what goes are written to `jobs-archive.jsonl` in the library folder before their rows are removed. Set numbers are never handed out again after a removal, so a number in an old note always points at the set it named.

UPKEEP holds the smaller tools. OLD JOB LOG retires finished job rows to the same archive. FRAME ROWS WITH NO SHOT removes picture records whose shot is gone, with or without their files. HEALTH AND COMPACT checks every page of the database and rebuilds it smaller while nothing is running. SHRINK THE FILE points records at one stored copy of their theme settings, then compacts. SPEED shows how long database statements, each production step and the writer took over the last day.

When prompts no longer match a changed character or outfit, DATA can rewrite them. Check whether the action rewrites text only or also renders new pictures, since rendering costs rental time.
