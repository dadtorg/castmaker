---
title: "Library tools API"
description: "Routes for labels, the writer's prompt overrides, keywords, the wardrobe view, the Recipe Workshop and portable drop-in documents."
sidebar:
  order: 8
---

# Library tools API

Labels order and group pictures and sets; `assign` tags items, and exported file names follow the label order. The prompt routes read and replace the standing instructions each writer kind follows, one kind at a time, and `restore-all` returns every kind to the theme's text. The keyword cloud and the wardrobe view are read-only summaries used by Studio's filters.

The workshop routes serve SETTINGS → WORKSHOP. A grid holds one set's pictures, or cards or outfits named in `subjects`, as rows and up to twelve columns of stack changes; `render` queues every row of every column as a frozen request in the lab lane, which never writes into a set or the gallery. `files` lists the model files the renderer holds for the theme, and `files/refresh` reads them again from the renderer. A column can be minted as a recipe of the theme, and an archived recipe keeps rendering for anything that already names it. `history` lists every column saved in the theme, kept apart from its grid. The `pod/loras` routes list the LoRAs on the disk and add one from a CivitAI link; only the POST to `pod/loras` with its confirm word rents anything.

The drop-in routes carry characters, outfits and sets between installations ([ADR 0014](../adr/0014-drop-in-documents.md)). `read` returns a preview with every repair and writes nothing; `apply` repeats the checks against the current catalog before creating records; `export` returns both the document and its one-line `scai1.` form. [Drop-in documents](../02-sharing/index.md) describes the format.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| POST | `/api/studio/dropins/apply` | `apply_dropin` | `DropInRequest` |  | 201 |
| POST | `/api/studio/dropins/export` | `export_dropin` | `DropInExport` |  | 200 |
| POST | `/api/studio/dropins/read` | `read_dropin` | `DropInRequest` |  | 200 |
| GET | `/api/studio/keywords/cloud` | `cloud` |  | `category`, `picked` | 200 |
| GET | `/api/studio/labels` | `list_labels` |  | `category` | 200 |
| POST | `/api/studio/labels` | `create_label` | `LabelNew` |  | 201 |
| PUT | `/api/studio/labels` | `order_labels` | `LabelOrder` |  | 200 |
| POST | `/api/studio/labels/assign` | `assign_label` | `LabelAssign` |  | 200 |
| DELETE | `/api/studio/labels/{label_id}` | `delete_label` |  |  | 200 |
| GET | `/api/studio/pod/loras` | `get_loras` |  |  | 200 |
| POST | `/api/studio/pod/loras` | `install` | `Install` |  | 202 |
| POST | `/api/studio/pod/loras/lookup` | `lookup` | `Link` |  | 200 |
| POST | `/api/studio/pod/loras/remove` | `remove` | `Remove` |  | 200 |
| GET | `/api/studio/prompts` | `list_prompts` |  | `genre` | 200 |
| POST | `/api/studio/prompts/restore-all` | `restore_all` | `RestoreAll` |  | 200 |
| DELETE | `/api/studio/prompts/{kind}` | `restore_prompt` |  | `genre` | 200 |
| GET | `/api/studio/prompts/{kind}` | `read_prompt` |  | `genre` | 200 |
| PUT | `/api/studio/prompts/{kind}` | `save_prompt` | `PromptSave` | `genre` | 200 |
| GET | `/api/studio/wardrobe` | `list_wardrobe` |  | `category` | 200 |
| GET | `/api/studio/workshop/files` | `get_files` |  | `genre` | 200 |
| PUT | `/api/studio/workshop/files/hidden` | `put_hidden` | `HiddenPut` |  | 200 |
| GET | `/api/studio/workshop/grids` | `get_grids` |  | `genre` | 200 |
| POST | `/api/studio/workshop/grids` | `create_grid` | `GridCreate` |  | 201 |
| GET | `/api/studio/workshop/grids/{grid_id}` | `get_grid` |  |  | 200 |
| PATCH | `/api/studio/workshop/grids/{grid_id}` | `patch_grid` | `GridPatch` |  | 200 |
| POST | `/api/studio/workshop/grids/{grid_id}/archive` | `archive_grid` |  |  | 200 |
| PUT | `/api/studio/workshop/grids/{grid_id}/cells` | `put_cell` | `CellPut` |  | 200 |
| POST | `/api/studio/workshop/grids/{grid_id}/columns/{column_key}/mint` | `mint_column` | `MintPost` |  | 201 |
| POST | `/api/studio/workshop/grids/{grid_id}/prompts` | `add_prompts` | `PromptsPost` |  | 201 |
| POST | `/api/studio/workshop/grids/{grid_id}/render` | `render_grid` |  |  | 202 |
| GET | `/api/studio/workshop/history` | `get_history` |  | `genre`, `q`, `limit` | 200 |
| DELETE | `/api/studio/workshop/history/{entry_id}` | `forget_history` |  |  | 200 |
| GET | `/api/studio/workshop/official` | `get_official` |  | `genre` | 200 |
| GET | `/api/studio/workshop/recipes` | `get_minted` |  | `genre`, `archived` | 200 |
| POST | `/api/studio/workshop/recipes/{recipe_id}/archive` | `archive_minted` |  |  | 200 |
| GET | `/api/studio/workshop/sets` | `get_sets` |  | `genre`, `q`, `limit` | 200 |
| GET | `/api/studio/workshop/subjects` | `get_subjects` |  | `genre`, `kind` | 200 |

### CellPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `image_id` | string | yes |  |  |
| `column_key` | string | yes |  |  |
| `starred` | boolean \| null | no | `null` |  |
| `discarded` | boolean \| null | no | `null` |  |

### DropInExport

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `card_id` | string \| null | no | `null` |  |
| `outfit_ids` | list[string] | no | `[]` | max length 500 |
| `scene_id` | string \| null | no | `null` |  |

### DropInRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `text` | string | yes |  | max length 8000000 |
| `category` | string | yes |  |  |
| `wearer_id` | string \| null | no | `null` |  |
| `wearer_ids` | list[string] | no | `[]` | max length 1000 |
| `cast_picks` | dict[string, string] | no | `{}` |  |
| `bring_shots` | boolean | no | `true` |  |
| `and_render` | boolean | no | `false` |  |
| `render_plates` | boolean \| null | no | `null` |  |
| `only_cloth` | boolean | no | `false` |  |

### GridCreate

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `genre` | string | yes |  |  |
| `kind` | string | no | `"set"` |  |
| `scene_id` | string \| null | no | `null` |  |
| `row_ids` | list[string] | no | `[]` | max length 2000 |
| `title` | string | no | `""` | max length 120 |
| `prompts` | string | no | `""` | max length 400000 |

### GridPatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `title` | string \| null | no | `null` | max length 120 |
| `row_ids` | list[string] \| null | no | `null` |  |
| `column_defs` | list[dict[string, Any]] \| null | no | `null` |  |

### HiddenPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `genre` | string | yes |  |  |
| `file` | string \| null | no | `null` | min length 1, max length 300 |
| `files` | list[string] | no | `[]` | max length 2000 |
| `hidden` | boolean | yes |  |  |

### Install

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `link` | string | yes |  | min length 1, max length 500 |
| `confirm` | string | no | `""` | max length 20 |

### LabelAssign

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `label_id` | string \| null | no | `null` |  |
| `image_ids` | list[string] | yes |  | min length 1, max length 2000 |

### LabelNew

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `category` | string | yes |  |  |
| `name` | string | yes |  | min length 1, max length 40 |

### LabelOrder

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `category` | string | yes |  |  |
| `labels` | list[LabelRow] | yes |  | max length 200 |

### Link

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `link` | string | yes |  | min length 1, max length 500 |

### MintPost

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `label` | string | yes |  | min length 1, max length 80 |

### PromptSave

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `body` | string | yes |  |  |
| `note` | string | no | `""` |  |

### PromptsPost

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `prompts` | string | yes |  | max length 400000 |

### Remove

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `file` | string | yes |  | min length 1, max length 300 |

### RestoreAll

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `note` | string | no | `""` |  |

<!-- generated:api-reference:end -->
