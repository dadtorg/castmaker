---
title: "Metadata and themes API"
description: "Routes that describe the installed themes to Studio: vocabulary, schemas, recipes, interface strings, writer models, theme readiness and Studio status."
sidebar:
  order: 11
---

# Metadata and themes API

Studio builds its screens from `GET /api/studio/meta`, which returns each installed theme's categories, labels, capabilities, attribute schemas for cards, outfits and scenes, recipes, lane limits and interface strings, together with the locale, its text direction and the available locales. Clients build their controls from these values instead of hard-coding a theme's fields. `writer-models` separates the configured writer model from the models the writer service reported, `/api/themes/readiness` reports each installed theme's compatibility with the connected renderer, and `/api/studio/status` reports whether Studio is installed and running. `/api/locale/core` returns the setup screens' strings.

Themes install from the command line ([Themes](../../../../themes.md)); these routes only read them.

<!-- generated:api-reference:start -->

| Method | Path | Handler | Request body | Query | Success |
|---|---|---|---|---|---|
| GET | `/api/locale/core` | `core_locale` |  |  | 200 |
| POST | `/api/modules/rpg/install` | `install` |  |  | 200 |
| GET | `/api/studio/meta` | `read_metadata` |  | `locale` | 200 |
| GET | `/api/studio/meta` | `get_meta` |  | `locale` | 200 |
| GET | `/api/studio/moderation` | `get_moderation` |  |  | 200 |
| PUT | `/api/studio/moderation` | `put_moderation` | `ModerationPut` |  | 200 |
| GET | `/api/studio/render-defaults` | `get_render_defaults` |  |  | 200 |
| PUT | `/api/studio/render-defaults` | `put_render_default` | `RenderDefaultPut` |  | 200 |
| POST | `/api/studio/restart` | `restart` |  |  | 200 |
| GET | `/api/studio/status` | `status` |  |  | 200 |
| GET | `/api/studio/themes/files` | `theme_files` |  |  | 200 |
| POST | `/api/studio/themes/inspect` | `theme_inspect` |  |  | 200 |
| POST | `/api/studio/themes/install` | `theme_install` |  |  | 200 |
| POST | `/api/studio/themes/prepare` | `theme_prepare` |  |  | 200 |
| POST | `/api/studio/themes/update` | `theme_update` |  |  | 200 |
| GET | `/api/studio/themes/updates` | `theme_updates_check` |  | `fresh` | 200 |
| POST | `/api/studio/themes/upload` | `theme_upload` |  |  | 200 |
| GET | `/api/studio/writer-models` | `read_writer_models` |  |  | 200 |
| GET | `/api/themes/readiness` | `theme_readiness` |  |  | 200 |

### ModerationPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `genre` | string | yes |  |  |
| `mode` | string | yes |  |  |

### RenderDefaultPut

| Field | Type | Required | Default | Bounds |
|---|---|---|---|---|
| `genre` | string | yes |  |  |
| `recipe_id` | string | no | `""` |  |

<!-- generated:api-reference:end -->
