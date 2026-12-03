---
title: "Scenes API"
description: "Routes for scene sets, their cast, locations, beats and plans, and the actions that produce, stop, copy, merge and export them."
sidebar:
  order: 5
---

# Scenes API

A scene set belongs to one theme and holds its cast, locations, beats, direction and rendering choices. `PUT …/cast` replaces the cast, and it refuses cards from another theme, outfits that belong to another card and people without an eligible age. `plan` asks the writer to plan the shots still missing up to the set's target count and never rewrites existing shots; `accept-plan` checks that every planned shot has a prompt and that the cast is valid, then records the plan as accepted for the current setup. `produce` chains planning, writing and rendering, `generate-missing` renders the shots that have a prompt and no picture, and `stop` cancels the set's waiting jobs.

Some routes are local edits or provider work depending on their options. `POST …/images` adds a shot and writes or renders it only when `and_write` or `and_render` is set. `duplicate` copies the set's setup (`mode: "setup"`) or its shots (`mode: "shots"`); with `recast`, `relocate` or `rewrite` it asks the writer for new prompts, and `render` decides whether the copies are drawn. `export` returns the set's pictures as a ZIP with a contact sheet and no image metadata, and `draft-preview` composes a preview locally without calling any provider.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| DELETE | `/api/studio/locations/{location_id}` | `delete_location` |  |  | 200 |
| GET | `/api/studio/locations/{location_id}` | `get_location` |  |  | 200 |
| PATCH | `/api/studio/locations/{location_id}` | `patch_location` | `LocationPatch` |  | 200 |
| POST | `/api/studio/locations/{location_id}/write` | `write_location` |  |  | 202 |
| GET | `/api/studio/places` | `list_places` |  | `category` | 200 |
| POST | `/api/studio/places` | `promote_place` | `PlaceNew` |  | 201 |
| GET | `/api/studio/places/covers` | `set_covers` |  | `category` | 200 |
| DELETE | `/api/studio/places/{place_id}` | `archive_place` |  |  | 200 |
| PATCH | `/api/studio/places/{place_id}` | `retype_place` | `PlacePatch` |  | 200 |
| GET | `/api/studio/scenes` | `list_scenes` |  | `category`, `summary`, `limit`, `cursor`, `cast`, `q`, `starred`, `render_state`, `index` | 200 |
| POST | `/api/studio/scenes` | `create_scene` | `SceneCreate` |  | 201 |
| POST | `/api/studio/scenes/bulk-archive` | `bulk_archive` | `SceneIds` |  | 200 |
| POST | `/api/studio/scenes/from-frames` | `scene_from_frames` | `SceneFromFrames` |  | 201 |
| DELETE | `/api/studio/scenes/{scene_id}` | `archive_scene` |  |  | 200 |
| GET | `/api/studio/scenes/{scene_id}` | `get_scene` |  |  | 200 |
| PATCH | `/api/studio/scenes/{scene_id}` | `patch_scene` | `ScenePatch` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/accept-plan` | `accept_plan` |  |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/adopt-package` | `adopt_scene_package` | `PackageAdopt` |  | 200 |
| GET | `/api/studio/scenes/{scene_id}/beats` | `get_beats` |  |  | 200 |
| PUT | `/api/studio/scenes/{scene_id}/beats` | `put_beats` | `StoryBeatsPut` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/beats/assign` | `assign_beats` |  |  | 200 |
| PUT | `/api/studio/scenes/{scene_id}/cast` | `put_cast` | `CastPut` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/draft-preview` | `draft_preview` | `DraftPreviewRequest` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/duplicate` | `duplicate_scene` |  |  | 201 |
| POST | `/api/studio/scenes/{scene_id}/export` | `export_scene` |  |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/generate-missing` | `generate_missing` |  |  | 202 |
| POST | `/api/studio/scenes/{scene_id}/images` | `add_image` | `ImageCreate` |  | 201 |
| POST | `/api/studio/scenes/{scene_id}/locations` | `create_location` | `LocationCreate` |  | 201 |
| POST | `/api/studio/scenes/{scene_id}/merge` | `merge_scenes` | `SceneMerge` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/plan` | `plan_scene` |  |  | 202 |
| POST | `/api/studio/scenes/{scene_id}/produce` | `produce_scene` |  |  | 202 |
| POST | `/api/studio/scenes/{scene_id}/prune-cast` | `prune_cast` |  |  | 200 |
| PUT | `/api/studio/scenes/{scene_id}/recipe` | `set_scene_recipe` | `RecipePut` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/regenerate` | `regenerate_set` |  |  | 202 |
| GET | `/api/studio/scenes/{scene_id}/spec` | `get_spec` |  |  | 200 |
| PUT | `/api/studio/scenes/{scene_id}/star` | `set_star` | `StarPut` |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/stop` | `stop_set` |  |  | 200 |
| POST | `/api/studio/scenes/{scene_id}/version` | `version_scene` | `SceneVersion` |  | 201 |
| POST | `/api/studio/scenes/{scene_id}/write-direction` | `write_direction` |  |  | 202 |

### CastPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `cast` | list[CastMember] | yes |  |  |

### DraftPreviewRequest

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  | ≥1 |

### ImageCreate

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `beat` | string | no | `""` |  |
| `camera` | string | no | `""` |  |
| `brief` | string | no | `""` |  |
| `freedom` | boolean | no | `false` |  |
| `location_id` | string \| null | no | `null` |  |
| `use_scene_cast` | boolean | no | `true` |  |
| `cast_override` | list[CastMember] \| null | no | `null` |  |
| `and_write` | boolean | no | `false` |  |
| `and_render` | boolean | no | `false` |  |

### LocationCreate

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `name` | string | no | `""` |  |
| `description` | string | no | `""` |  |

### LocationPatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `name` | string \| null | no | `null` |  |
| `description` | string \| null | no | `null` |  |

### PackageAdopt

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `attributes` | dict[string, object] \| null | no | `null` |  |

### PlaceNew

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `category` | string | yes |  |  |
| `from_location_id` | string \| null | no | `null` |  |
| `name` | string | no | `""` | max length 120 |
| `description` | string | no | `""` | max length 2000 |

### PlacePatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `base_rev` | integer | yes |  |  |
| `name` | string \| null | no | `null` | max length 120 |
| `description` | string \| null | no | `null` | max length 2000 |

### RecipePut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `recipe_id` | string | no | `""` |  |

### SceneCreate

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `attributes` | dict[string, object] | no | `{}` |  |
| `category` | string | yes |  |  |
| `title` | string | no | `"Untitled Set"` |  |
| `brief` | string | no | `""` |  |
| `direction` | string | no | `""` |  |
| `style` | string | no | `""` |  |
| `intensity` | integer | no | `4` | ≥1, ≤4 |
| `aspect_ratio` | string | no | `""` |  |
| `rulebook` | string | no | `""` |  |
| `progression` | string | no | `""` |  |
| `notes` | string | no | `""` |  |
| `target_count` | integer | no | `10` | ≥0, ≤64 |

### SceneFromFrames

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `image_ids` | list[string] | yes |  | min length 1, max length 1000 |
| `card_id` | string \| null | no | `null` |  |
| `outfit_id` | string \| null | no | `null` |  |
| `room` | FramesRoom \| null | no | `null` |  |
| `aspect_ratio` | string \| null | no | `null` |  |
| `title` | string | no | `""` | max length 200 |

### SceneIds

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `ids` | list[string] | yes |  | min length 1, max length 200 |

### SceneMerge

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `source_ids` | list[string] | yes |  | min length 1, max length 64 |

### ScenePatch

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `attributes` | dict[string, object] \| null | no | `null` |  |
| `base_rev` | integer | yes |  |  |
| `title` | string \| null | no | `null` |  |
| `brief` | string \| null | no | `null` |  |
| `direction` | string \| null | no | `null` |  |
| `style` | string \| null | no | `null` |  |
| `intensity` | integer \| null | no | `null` | ≥1, ≤4 |
| `aspect_ratio` | string \| null | no | `null` |  |
| `rulebook` | string \| null | no | `null` |  |
| `progression` | string \| null | no | `null` |  |
| `notes` | string \| null | no | `null` |  |
| `target_count` | integer \| null | no | `null` | ≥0, ≤64 |
| `writer_model` | string \| null | no | `null` |  |
| `set_variant` | string \| null | no | `null` |  |
| `signature` | string \| null | no | `null` |  |

### SceneVersion

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `kind` | string | yes |  | min length 1, max length 24 |
| `note` | string | no | `""` | max length 600 |

### StarPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `starred` | boolean | yes |  |  |

### StoryBeatsPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `beats` | list[StoryBeat] | yes |  |  |
| `assign` | boolean | no | `false` |  |

<!-- generated:api-reference:end -->
