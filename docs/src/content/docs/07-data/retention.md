---
title: "Retention and deletion"
description: "What archiving keeps, what each delete removes, and how clean-up and job dismissal differ."
sidebar:
  order: 5
---

# Retention and deletion

Castmaker keeps everything until someone asks for it to be removed, and removal comes in two strengths. Archiving hides a record and keeps its data: an archived card keeps its outfits, renders and history, and an archived outfit keeps its renders, while scenes that still cast them report the gap. Deleting removes rows and, for pictures, their files.

| Action | Removes |
|---|---|
| Archive a card, outfit or scene | Nothing; the record is hidden and can be found again. |
| `DELETE /api/studio/renders/{id}` | The render row and its files. |
| `POST /api/studio/renders/bulk-delete` | The chosen renders and their files. |
| `DELETE /api/studio/images/{id}` | The shot, and its renders and files unless `keep_renders` is set. |
| Removing a shot's last render in some gallery actions | The render, and the shot with it. |
| Prune in SETTINGS → DATA | Orphaned records and, unless `delete_files` is false, their files, after a confirmation that repeats the count shown. |
| Dismissing a job error | Only the error report; prompts and pictures stay. |

A picture's age, or the absence of a star, never makes it eligible for automatic removal: every delete is an action someone starts and confirms. Before removing work, check the exact selection and its confirmation, and make a backup when the pictures matter ([Backup and restore](backup.md)).
