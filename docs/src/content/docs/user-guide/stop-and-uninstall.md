---
title: Stop and uninstall
description: End every RunPod charge, withdraw service keys, and remove Castmaker and its library from the computer.
sidebar:
  order: 12
---

# Stop and uninstall

Castmaker can leave charges running on a RunPod account after you close it, because a rented machine and its model disk are billed by RunPod until they are stopped or deleted. This page ends those charges first, then removes the keys and the program.

## End RunPod charges

1. Stop the machine with STOP in SETTINGS → RUNPOD, and wait until Castmaker reports that it was released. From a terminal, `npm run setup -- runpod stop` does the same.
2. Delete the model disk at [console.runpod.io/user/storage](https://console.runpod.io/user/storage). Its name starts with `castden`. The disk holds the 19.3 GB of RPG models; after deleting it, the next rental downloads them again.
3. Check [console.runpod.io/pods](https://console.runpod.io/pods) for any machine still running whose name starts with `castden`, and stop it there.

Castmaker never deletes the model disk itself, so step 2 is the only way to end its storage charge.

## Withdraw service keys

The writer service charges only for the tasks Castmaker sends it, so nothing runs up between sessions. To make sure the keys Castmaker holds can no longer be used, delete them at each service: the writer key in your writer service's dashboard (OpenRouter by default), the RunPod key at [console.runpod.io/user/credentials](https://console.runpod.io/user/credentials?tab=api-key), and the CivitAI key in your CivitAI account settings.

## Remove Castmaker from the computer

1. Stop Castmaker with Ctrl+C in its terminal.
2. Delete the Castmaker folder, which holds the program.
3. Delete the library folder listed in [Install and start Castmaker](installation.md#where-your-library-is-stored) to remove your characters, scenes, pictures, backups, saved keys and Castmaker's private Python. This cannot be undone, so copy anything you want to keep first, such as the backups in `studio/backups` or an export of your best pictures.

If you set `FARM_DATA` to keep the library elsewhere, delete that folder as well as the default one, which still holds Castmaker's private Python. On a computer that ran the ComfyUI helper, the helper's own folder can be deleted once ComfyUI is started with its original launcher again.
