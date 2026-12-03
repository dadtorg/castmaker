---
title: "Gallery and media"
description: "How the gallery groups renders, how picture files and previews are served, and what each removal action deletes."
sidebar:
  order: 3
---

# Gallery and media

The gallery shows scene renders grouped by set and shot, with every revision of each shot, and it reads them through the Studio routes that follow the catalog's relationships. A star, a pick among new candidates and a label are catalog state stored with the render or the shot; the picture itself is a file. A backup therefore needs both the catalog and the files, and downloading one picture keeps none of its scene, cast, prompt history or selection.

## Serving pictures

`/api/studio/media/{file}` serves a render's display copy from the renders folder, and it accepts a stored path that starts with `renders/`. The route resolves the target, refuses any path that leaves the folder or follows a symbolic link out of it, and serves only picture file types, so it can never return the catalog or a settings file. `/api/studio/media/thumb/{tier}/{file}` serves bounded previews made by `server/studio_media.py`, whose workers and queue size are set by `CASTDEN_THUMB_WORKERS` and `CASTDEN_THUMB_CAPACITY`. The renderer's original files in `studio/sources` are never served by these routes.

## Removing pictures

Removal actions differ in reach, and the gallery's confirmations name the scope. Removing a set from the board keeps its files. Deleting a render removes its row and its files; bulk deletion removes several, and removing a shot's last render in some actions also removes the shot. `DELETE /api/studio/images/{id}` deletes the shot's renders and files unless `keep_renders` is set. Dismissing a job error touches no picture at all.

See [Renders](../01-concepts/renders.md), [Retention and deletion](../07-data/retention.md) and the [Images API](../09-api/images.md).
