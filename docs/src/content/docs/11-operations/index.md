---
title: "Operate Castmaker"
description: "The routine for running an installation, the commands that inspect it, and where recovery starts."
sidebar:
  order: 1
---

# Operate Castmaker

This section is for the person who installs and maintains Castmaker: [What setup and start do](install.md) records what the commands do, [configuration](configuration.md) lists every setting, and [building the documentation](deploying-docs.md) covers the bundled help. The [User Guide](../user-guide/index.md) holds the day-to-day tasks, including [backups](../user-guide/settings.md#back-up-your-library), [updates](../user-guide/updating.md) and [troubleshooting](../user-guide/troubleshooting.md).

## Routine

1. Start Castmaker with `npm start` and use the address it prints.
2. Check in setup that the renderer and the writer are ready before long work; each readiness result lasts five minutes, and Castmaker checks again before every job.
3. Make a backup from SETTINGS → DATA before updates and large clean-ups, and copy the backup folder to another disk regularly.
4. Stop rented machines with their STOP control, confirm the release, and delete the RunPod disk when it is no longer needed.

## Inspecting an installation

| Command | What it shows |
|---|---|
| `npm run setup -- --check` | Whether the Python environment, the browser dependencies and the build match the checkout. |
| `npm run trace` | Where the diagnostic log is, its size and its last lines; `CASTDEN_TRACE=1` switches the log on. |
| `npm run setup -- runpod status` | The saved state of a RunPod installation, without contacting RunPod. |
| `npm test` | The Python test suite and the browser application's type check ([Testing](../12-testing/index.md)). |

`/api/health` answers with the product name, the version and the running instance's identifier, which tells a support conversation which server a browser is talking to.

## Recovery starts from the message

Every refusal names its cause and its remedy, and Castmaker keeps the library as it is when it refuses. Leave the database, its `-wal` and `-shm` companions and any restore marker in place; deleting them to force a clean start destroys the evidence and sometimes the data. [Backup and restore](../07-data/backup.md) describes the recovery Castmaker performs on its own, including an interrupted restore.
