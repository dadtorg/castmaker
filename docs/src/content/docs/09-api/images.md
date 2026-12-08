---
title: "Images API"
description: "Routes for shots, their renders and prompt history, the gallery, and the picture files Castmaker serves."
sidebar:
  order: 6
---

# Images API

In the API an image is a shot: one planned picture in a scene, with its brief, camera, prompt and history. Its pictures are renders, each a revision with its own prompt, recipe and seed snapshot ([ADR 0007](../adr/0007-renders-are-revisions.md)). `GET …/layers` returns the labelled input the writer receives ([ADR 0004](../adr/0004-server-assembles-prompts.md)). `render` needs a finished prompt and accepts `count` from 1 to 4; `revise` applies a correction note, and `note-decision` keeps the edit or the original. `restore/{history_id}` puts back an earlier prompt.

Deletion is explicit. `DELETE /images/{image_id}` also deletes the shot's renders and their files unless `keep_renders` is set, and removing a shot's last render in some gallery actions removes the shot as well, so read each handler before automating clean-up. `/api/studio/media/{file}` serves the display copy of a render, `/media/thumb/{tier}/{file}` a bounded preview, and both refuse any path outside the renders folder.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| GET | `/api/studio/dataset` | `get_dataset` |  | `category` | 200 |
| GET | `/api/studio/dataset/tagging` | `get_dataset_tagging` |  |  | 200 |
| PUT | `/api/studio/dataset/tagging` | `put_dataset_tagging` | `DatasetTaggingPut` |  | 200 |
| GET | `/api/studio/exports/{token}` | `collect_export` |  |  | 200 |
| GET | `/api/studio/gallery` | `gallery` |  | `category`, `scene_ids` | 200 |
| DELETE | `/api/studio/images/{image_id}` | `delete_image` |  | `keep_renders` | 200 |
| GET | `/api/studio/images/{image_id}` | `get_image` |  |  | 200 |
| PATCH | `/api/studio/images/{image_id}` | `patch_image` | `ImagePatch` |  | 200 |
| GET | `/api/studio/images/{image_id}/layers` | `get_layers` |  |  | 200 |
| POST | `/api/studio/images/{image_id}/note-decision` | `note_decision` | `NoteDecisionRequest` |  | 200 |
| POST | `/api/studio/images/{image_id}/pick` | `pick_render` | `PickRequest` |  | 200 |
| POST | `/api/studio/images/{image_id}/remix` | `remix_image` | `ImageRemix` |  | 201 |
| POST | `/api/studio/images/{image_id}/render` | `render_image` | `RenderRequest` |  | 202 |
| POST | `/api/studio/images/{image_id}/restore/{history_id}` | `restore_prompt` |  |  | 200 |
| POST | `/api/studio/images/{image_id}/revise` | `revise_image` | `ImageReviseRequest` |  | 202 |
| POST | `/api/studio/images/{image_id}/write` | `write_image` | `ImageWriteRequest` |  | 202 |
| GET | `/api/studio/media/thumb/{tier}/{file:path}` | `media` |  |  | 200 |
| GET | `/api/studio/media/{file:path}` | `media` |  | `tier` | 200 |
| POST | `/api/studio/renders/bulk-delete` | `bulk_delete_renders` | `RenderIds` |  | 200 |
| GET | `/api/studio/renders/recent` | `recent_renders` |  | `category`, `subject`, `limit`, `before`, `set_no` | 200 |
| POST | `/api/studio/renders/render-again` | `render_again` | `RenderAgain` |  | 202 |
| DELETE | `/api/studio/renders/{render_id}` | `delete_render` |  | `cascade` | 200 |
| PUT | `/api/studio/renders/{render_id}/star` | `star_render` | `StarPut` |  | 200 |

### DatasetTaggingPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `genre` | string | yes |  |  |
| `mode` | string | yes |  |  |

### ImagePatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `actions` | list[string] \| null | no | `null` |  |
| `beat` | string \| null | no | `null` |  |
| `camera` | string \| null | no | `null` |  |
| `brief` | string \| null | no | `null` |  |
| `composure` | string \| null | no | `null` |  |
| `freedom` | boolean \| null | no | `null` |  |
| `location_id` | string \| null | no | `null` |  |
| `use_scene_cast` | boolean \| null | no | `null` |  |
| `cast_override` | list[CastMember] \| null | no | `null` |  |
| `prompt` | string \| null | no | `null` |  |
| `negative_prompt` | string \| null | no | `null` |  |

### ImageRemix

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `scene_id` | string | yes |  |  |
| `location_id` | string \| null | no | `null` |  |
| `and_render` | boolean | no | `true` |  |

### ImageReviseRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `note` | string | yes |  | min length 2, max length 600 |
| `and_render` | boolean | no | `true` |  |
| `seed` | integer \| null | no | `null` |  |
| `recipe_id` | string \| null | no | `null` |  |
| `render_id` | string \| null | no | `null` |  |

### ImageWriteRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `and_render` | boolean | no | `false` |  |
| `keep_note` | boolean | no | `false` |  |

### NoteDecisionRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `keep` | "edit" \| "original" | yes |  |  |

### PickRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `render_id` | string \| null | no | `null` |  |

### RenderAgain

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `file` | string | yes |  | min length 1, max length 400 |

### RenderIds

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `ids` | list[string] | yes |  | min length 1, max length 120 |
| `cascade` | string | no | `""` |  |

### RenderRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `seed` | integer \| null | no | `null` |  |
| `recipe_id` | string \| null | no | `null` |  |
| `comfy_recipe_id` | string \| null | no | `null` |  |
| `count` | integer | no | `1` | ≥1, ≤4 |

### StarPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `starred` | boolean | yes |  |  |

<!-- generated:api-reference:end -->
