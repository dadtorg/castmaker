---
title: "Outfits API"
description: "Routes for outfits under a card: create, edit, set key art, write, render plates and archive."
sidebar:
  order: 4
---

# Outfits API

An outfit belongs to one card and is created under it. Edits carry `base_rev`, and `key_art` holds the shared details that reappear in every picture of the outfit. `write`, `write-prompt` and `render-plate` mirror the card routes, `produce` chains them, and each new plate is a new render revision. Archiving keeps the outfit's renders; scenes that cast it report the gap until another outfit is chosen.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| POST | `/api/studio/cards/{card_id}/outfits` | `create_outfit` | `OutfitCreate` |  | 201 |
| DELETE | `/api/studio/outfits/{outfit_id}` | `archive_outfit` |  |  | 200 |
| GET | `/api/studio/outfits/{outfit_id}` | `get_outfit` |  |  | 200 |
| PATCH | `/api/studio/outfits/{outfit_id}` | `patch_outfit` | `OutfitPatch` |  | 200 |
| POST | `/api/studio/outfits/{outfit_id}/adopt-package` | `adopt_outfit_package` | `PackageAdopt` |  | 200 |
| PATCH | `/api/studio/outfits/{outfit_id}/key_art` | `patch_outfit_key_art` |  |  | 200 |
| POST | `/api/studio/outfits/{outfit_id}/produce` | `produce_outfit` |  |  | 202 |
| POST | `/api/studio/outfits/{outfit_id}/render-plate` | `render_outfit_plate` |  |  | 202 |
| POST | `/api/studio/outfits/{outfit_id}/write` | `write_outfit` | `WriteRequest` |  | 202 |
| POST | `/api/studio/outfits/{outfit_id}/write-prompt` | `write_outfit_prompt` |  |  | 202 |

### OutfitCreate

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `attributes` | dict[string, object] | no | `{}` |  |
| `name` | string | no | `""` |  |
| `otype` | string | no | `""` |  |
| `color` | string | no | `""` |  |
| `material` | string | no | `""` |  |
| `neckwear` | string | no | `""` |  |
| `legwear` | string | no | `""` |  |
| `legwear_color` | string | no | `""` |  |
| `footwear` | string | no | `""` |  |
| `footwear_heel` | string | no | `""` |  |
| `footwear_upper` | string | no | `""` |  |
| `footwear_color` | string | no | `""` |  |
| `pattern` | string | no | `""` |  |
| `garments` | string | no | `""` |  |
| `accessories` | string | no | `""` |  |
| `brief` | string | no | `""` |  |
| `pieces` | list[OutfitPiece] | no | `[]` | max length 8 |

### OutfitPatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `attributes` | dict[string, object] \| null | no | `null` |  |
| `base_rev` | integer | yes |  |  |
| `name` | string \| null | no | `null` |  |
| `otype` | string \| null | no | `null` |  |
| `color` | string \| null | no | `null` |  |
| `material` | string \| null | no | `null` |  |
| `neckwear` | string \| null | no | `null` |  |
| `legwear` | string \| null | no | `null` |  |
| `legwear_color` | string \| null | no | `null` |  |
| `footwear` | string \| null | no | `null` |  |
| `footwear_heel` | string \| null | no | `null` |  |
| `footwear_upper` | string \| null | no | `null` |  |
| `footwear_color` | string \| null | no | `null` |  |
| `pattern` | string \| null | no | `null` |  |
| `garments` | string \| null | no | `null` |  |
| `accessories` | string \| null | no | `null` |  |
| `brief` | string \| null | no | `null` |  |
| `pieces` | list[OutfitPiece] \| null | no | `null` | max length 8 |

### PackageAdopt

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `attributes` | dict[string, object] \| null | no | `null` |  |

### WriteRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `mode` | "fill_empty" \| "rewrite" | no | `"fill_empty"` |  |

<!-- generated:api-reference:end -->
