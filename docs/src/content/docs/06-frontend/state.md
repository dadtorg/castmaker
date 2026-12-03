---
title: "Client state and saving"
description: "What Studio's store holds, how saving and conflicts are shown, and how the API client schedules its requests."
sidebar:
  order: 2
---

# Client state and saving

Studio's store, `StoreProvider` in `web/src/catalog/store.tsx`, holds the active category, the current page, the selected card and scene, the open drawers, the gallery view, the jobs, the filters and any edit conflict. URL helpers write the navigable part of that state into the address, so reloading or sharing a Studio address returns to the same view. Local storage keeps only small preferences, such as the language under `castden.locale`, while the catalog database remains the authoritative record of the library.

## Saving

Each edit moves through saved, saving, conflict or error, shown at the top right as SAVED, SAVING…, CONFLICT: REVIEW or SAVE ERROR. A conflict keeps both the server's current record and the local edit, so the person can choose which to keep ([ADR 0009](../adr/0009-record-revisions.md)). The status reads SAVED only once the server has accepted the write, so a change shown on screen that failed to save is marked SAVE ERROR.

## Requests

The API client in `web/src/catalog/api.ts` merges identical GET requests that are in flight at the same time and runs at most four reads at once, serving foreground requests before background polling. Each read times out after 20 seconds and can be cancelled, and any write clears the shared read cache. Together these rules keep the job polling from delaying navigation. After a job finishes, Studio refreshes the records it affected, so a stale card on screen never prompts a duplicate generation request.

While a rented renderer is running, the application renews its idle lease every five minutes, and only while the page is visible, so a hidden or closed tab lets the machine stop itself ([ADR 0016](../adr/0016-rented-machine-deadlines.md)).
