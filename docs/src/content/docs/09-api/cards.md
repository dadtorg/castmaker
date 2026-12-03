---
title: "Cards API"
description: "Routes for characters: create, edit, write, render portraits, export as prints and archive."
sidebar:
  order: 3
---

# Cards API

A card is a character. Create one with its theme's `category`; a person also needs an `age` of 21 or more before any writing or rendering ([ADR 0013](../adr/0013-adult-age-gate.md)). `write` turns the brief into fields, `write-prompt` composes the portrait prompt, `render-portrait` draws it, and `produce` chains all three. Each answers `202` with the first job. `export` prepares printable cards for the given ids and returns a download. `DELETE` archives the card: its outfits, renders and history stay, and scenes that cast it report the gap. `adopt-package` moves a card authored under an older theme version onto the current one, validating its attributes.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| GET | `/api/studio/cards` | `list_cards` |  | `category` | 200 |
| POST | `/api/studio/cards` | `create_card` | `CardCreate` |  | 201 |
| POST | `/api/studio/cards/export` | `export_cards` | `CardExport` |  | 200 |
| DELETE | `/api/studio/cards/{card_id}` | `archive_card` |  |  | 200 |
| GET | `/api/studio/cards/{card_id}` | `get_card` |  |  | 200 |
| PATCH | `/api/studio/cards/{card_id}` | `patch_card` | `CardPatch` |  | 200 |
| POST | `/api/studio/cards/{card_id}/adopt-package` | `adopt_card_package` | `PackageAdopt` |  | 200 |
| POST | `/api/studio/cards/{card_id}/looks` | `deal_a_look` |  |  | 202 |
| POST | `/api/studio/cards/{card_id}/looks/pick` | `pick_a_look` | `LookPickRequest` |  | 202 |
| GET | `/api/studio/cards/{card_id}/looks/picker` | `look_picker` |  |  | 200 |
| POST | `/api/studio/cards/{card_id}/looks/plan` | `plan_a_wardrobe` | `LookPlanRequest` |  | 200 |
| POST | `/api/studio/cards/{card_id}/produce` | `produce_card` |  |  | 202 |
| PUT | `/api/studio/cards/{card_id}/recipe` | `set_card_recipe` | `RecipePut` |  | 200 |
| POST | `/api/studio/cards/{card_id}/render-portrait` | `render_portrait` |  |  | 202 |
| POST | `/api/studio/cards/{card_id}/write` | `write_card` | `WriteRequest` |  | 202 |
| POST | `/api/studio/cards/{card_id}/write-prompt` | `write_card_prompt` |  |  | 202 |
| DELETE | `/api/studio/looks/designer/{category}/house` | `designer_house_clear` |  |  | 200 |
| POST | `/api/studio/looks/designer/{category}/house` | `designer_house` | `DesignerHouseRequest` |  | 200 |
| GET | `/api/studio/looks/previews` | `designer_previews` |  | `category` | 200 |
| POST | `/api/studio/looks/previews/{category}` | `designer_render` | `DesignerPreviewRequest` |  | 202 |

### CardCreate

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `attributes` | dict[string, object] | no | `{}` |  |
| `category` | string | yes |  |  |
| `name` | string | no | `""` | max length 200 |
| `age` | integer \| null | no | `null` |  |
| `look` | string | no | `""` |  |
| `heritage` | string | no | `""` |  |
| `hair` | string | no | `""` |  |
| `hair_color` | string | no | `""` |  |
| `hair_length` | string | no | `""` |  |
| `hair_texture` | string | no | `""` |  |
| `hair_cut` | string | no | `""` |  |
| `hair_fringe` | string | no | `""` |  |
| `hair_worn` | string | no | `""` |  |
| `build` | string | no | `""` |  |
| `bust` | string | no | `""` |  |
| `groom` | string | no | `""` |  |
| `char_class` | string | no | `""` |  |
| `gender` | string | no | `""` |  |
| `anchor` | string | no | `""` |  |
| `brief` | string | no | `""` |  |
| `tweak` | string | no | `""` | max length 400 |
| `tags` | list[string] | no | `[]` |  |

### CardExport

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `category` | string | yes |  |  |
| `ids` | list[string] | no | `[]` |  |

### CardPatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `attributes` | dict[string, object] \| null | no | `null` |  |
| `base_rev` | integer | yes |  |  |
| `name` | string \| null | no | `null` | min length 1, max length 200 |
| `age` | integer \| null | no | `null` |  |
| `look` | string \| null | no | `null` |  |
| `heritage` | string \| null | no | `null` |  |
| `hair` | string \| null | no | `null` |  |
| `hair_color` | string \| null | no | `null` |  |
| `hair_length` | string \| null | no | `null` |  |
| `hair_texture` | string \| null | no | `null` |  |
| `hair_cut` | string \| null | no | `null` |  |
| `hair_fringe` | string \| null | no | `null` |  |
| `hair_worn` | string \| null | no | `null` |  |
| `build` | string \| null | no | `null` |  |
| `bust` | string \| null | no | `null` |  |
| `groom` | string \| null | no | `null` |  |
| `char_class` | string \| null | no | `null` |  |
| `gender` | string \| null | no | `null` |  |
| `anchor` | string \| null | no | `null` |  |
| `face_silhouette` | string \| null | no | `null` |  |
| `face_eyes` | string \| null | no | `null` |  |
| `face_mouth` | string \| null | no | `null` |  |
| `face_jaw` | string \| null | no | `null` |  |
| `face_nose` | string \| null | no | `null` |  |
| `face_mark` | string \| null | no | `null` |  |
| `face_hardware` | string \| null | no | `null` |  |
| `brief` | string \| null | no | `null` |  |
| `soul` | dict[string, dict[string, string]] \| null | no | `null` |  |
| `tweak` | string \| null | no | `null` | max length 400 |
| `wardrobe` | string \| null | no | `null` | max length 400 |
| `setting` | string \| null | no | `null` | max length 60 |
| `tags` | list[string] \| null | no | `null` |  |

### DesignerHouseRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `card_id` | string | yes |  |  |

### DesignerPreviewRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `entries` | list[dict[string, string]] | yes |  |  |
| `confirm_count` | integer | yes |  |  |

### LookPickRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `kind` | string | no | `""` |  |
| `entry` | string | no | `""` |  |
| `palette` | list[LookPickPiece] | no | `[]` |  |
| `note` | string | no | `""` |  |
| `custom` | string | no | `""` |  |
| `layered` | boolean \| null | no | `null` |  |

### LookPlanRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `brief` | string | yes |  |  |

### PackageAdopt

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `attributes` | dict[string, object] \| null | no | `null` |  |

### RecipePut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `recipe_id` | string | no | `""` |  |

### WriteRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `mode` | "fill_empty" \| "rewrite" | no | `"fill_empty"` |  |

<!-- generated:api-reference:end -->
