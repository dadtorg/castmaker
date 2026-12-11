---
title: "Themes"
description: "Install a theme pack from its zip, and the files, fields and rules a theme pack is made of."
sidebar:
  order: 3
---

# Themes

A theme gives Castmaker its vocabulary, its form fields, its writing guidance, its render recipes and the list of model files those recipes need. Castmaker ships the RPG theme, which changes only with an application release. Other themes install into the library folder as verified data packs, and they add categories next to RPG's without touching existing cards, outfits, scenes or pictures. [ADR 0003](src/content/docs/adr/0003-themes-are-data.md) records why a theme is data only.

## Install a theme

Drop a theme's `.zip` anywhere in Studio, or open SETTINGS → THEMES and choose CHOOSE A ZIP. Castmaker unpacks the zip into `theme-uploads` in the library folder and finds the folder that holds `theme.json`. A zip that names a file outside its own folder, holds a link, holds more than one theme or exceeds the size limits is refused, and nothing from it is kept. A folder on disk can be checked under FROM A FOLDER. Castmaker then shows the theme, its version, the size of its model files and the hosts it downloads them from. A theme Castmaker publishes is recognised by its digest, listed in `installer/themes/publisher.json`, and installs with no digest to type. A theme from someone else needs the digest its publisher gave you, entered under A theme from someone else, and INSTALL stays off until it matches and you have allowed each download host. A box offers to put the theme's model files on the drive now. It shows the size, the minutes and the cost of machine time for the first install, and what the larger drive costs each month. A new theme changes the words the writer uses, so Castmaker restarts itself to load it and says so. When the box is ticked, the machine then starts and the install screen follows four numbered steps: room on the drive, each file downloaded and checked against the theme's fingerprint, the renderer confirming it can load every file, and the theme's own test frame. A theme declares that frame's prompt in `render.proof_prompt`, in its own `genre.json`; a theme without one skips the step. It then offers to make the theme's first card. When the box is left clear, the files wait until you prepare them from setup while the machine runs. When a theme's files do not fit, Castmaker enlarges the drive in place, to the next size in tens of gigabytes that holds them with 5 GB to spare. The new monthly storage price shows on the screen. RunPod only ever grows a drive, and nothing on it moves. A machine that is already running measured the drive when it started, so the files go on at the next start. While files move, a banner on every page links back to the install screen. The command line below does the same.

A publisher supplies a folder holding `theme.json` and the JSON files it lists, and publishes the SHA-256 digest of `theme.json` through a channel you trust, such as a signed release page. The digest you pass is the only thing that ties the files to their publisher: a digest shipped inside the same download proves only that the files match themselves.

```sh
python -m installer.themes install /path/to/theme --sha256 TRUSTED_SHA256 --data-root /path/to/castmaker-data
python -m installer.themes list --data-root /path/to/castmaker-data
```

Stop Studio's workers before installing, then reopen Studio and reconnect the renderer, so that the new recipes are checked against the renderer's actual nodes and models. Installing a theme downloads no model files: prepare them with the [ComfyUI helper](local-comfy.md) or the [managed installer](managed-installation.md), using the theme's `install.json`. On a rented renderer, a theme installed with a model budget gets its files at the next rental, or at its first render, which waits for the files and then runs.

```mermaid
flowchart TB
  Bundle[Theme folder and trusted digest] --> Inspect[Check allowed files, sizes and hashes]
  Inspect --> Stage[Stage the verified bytes]
  Stage --> Valid{Pack and compiler valid?}
  Valid -->|no| Keep[Keep the previously selected release]
  Valid -->|yes| Select[Select the release atomically]
  Select --> Load[Stop workers, then reload themes]
  Load --> Assets[Prepare the declared model files]
  Assets --> Check[Reconnect and read the renderer's inventory]
  Check --> Match{Every recipe compatible?}
  Match -->|no| Attention[Theme needs attention]
  Attention --> Assets
  Match -->|yes| Ready[Theme ready to render]
```

The installer stages verified files under `themes/releases/<theme>/<digest>` in the library folder and selects the release by an atomic update of the theme registry, `themes.json`. A failed installation leaves the previous release selected and the catalog untouched, earlier releases stay on disk for recovery, and installing the same release twice changes nothing. Every load verifies the release again, so a release folder edited after installation is refused. Compatibility is checked separately, after the renderer connects: each recipe is compiled in both orientations and validated against the renderer's reported nodes and models, and a style that lacks a file is switched off while the others render.

## Updates

A theme that carries `updates.json` names the address where its publisher describes the current release. Castmaker reads that address when it starts and every six hours after. When the release differs from the installed one, SETTINGS → THEMES shows the new version beside the theme with an UPDATE button, and a line above every page offers the same. The address answers with the release's id, version, name, the SHA-256 of its `theme.json`, the SHA-256 and size of its zip, and a download on the same host. UPDATE downloads the zip, checks it against both fingerprints and opens the same install box as a dropped zip. Castmaker offers and installs a release only when `installer/themes/publisher.json` names its digest, either in this checkout or in the same file on the main branch of the GitHub repository the checkout was cloned from. A checkout with no GitHub remote trusts its own list only. A release that is missing from both lists, a download that differs from its fingerprints, a download on another host and an address that is not https are all refused, and the installed theme stays selected. A theme without `updates.json` is never checked.

## Pack format

A theme folder holds four required files and six optional kinds, all JSON, each at most 4 MB and together at most 24 MB. The installer rejects links and every other file.

| File | Required | Holds |
|---|---|---|
| `genre.json` | yes | The theme itself: vocabulary, form, doctrine, progression, gates and capabilities, described below. |
| `recipes.json` | yes | The render recipes: each with an `id`, `label`, `engine`, sampler settings (`sampler`, `scheduler`, `steps`, `cfg`, `denoise`), `loras`, `trigger`, prompt prefix and suffix, and `enabled`. |
| `requirements.json` | yes | The ComfyUI `nodes` and `models` the enabled recipes need. It must equal what the compiled workflows require. |
| `install.json` | yes | The model files to download, described below. |
| `compiler.json` | no | An overlay on the engine's profile (`engine/core/profile.json`): `writer` texts, `assembly` tables and `prompt_rules` patterns, each a key the engine already defines. The engine reads one profile for every theme, so an overlay changes the wording tables for the whole application, and it takes effect when Castmaker next starts. |
| `keyword_shortlist.json` | no | The find tags the gallery's showcase offers, replacing the list that ships in `packages/`. |
| `runtime.json`, `prompts.example.json` | no | Runtime requirements and example prompts. |
| `updates.json` | no | Where the publisher offers newer releases: `{"schema": 1, "feed": "https://…"}`. See Updates. |
| `locale/<language>.json` | no | Translated labels, looked up by key. |
| `theme.json` | generated | The manifest: theme id, semantic version, engine contract, and each file's length and SHA-256. `python -m installer.themes manifest /path/to/theme` writes it once the other files are final. |

A theme may also carry a `decks/` folder of JSON deck files, named `decks/<name>.json`, with facet tables named `decks/_<name>.json`. `decks/_brief_lines.json` holds the lines the dice on a set's brief rolls, tagged by intensity, look and any axis the theme declares. A line marked `placeless` names no place of its own. When a set has a chosen place the dice rolls only placeless lines, so a theme that ships any ships one for every intensity. The file may name `moments_ratios`, the frame shapes from `render.aspect_ratios` its frame moments were written for. A set in any other shape gets a line's opening without its frame moments, so the writer places every camera for that shape. A line may carry `free`, the brief that opening roll gives in its place: `text`, one paragraph of at most 900 characters with the place, the hour and its light, why the subject is there and what the set turns on, and `climb`, four steps for the start, a third in, two thirds in and the last frame. The dice places the steps on the set's own frames, so twelve frames read 1 to 4, 5 to 8, 9 to 11 and 12. A step names no camera, so the writer still places every shot. A broken file refuses the theme at startup, and the file stays out of the renderer's qualification digest because it never reaches a frame. The `flow` block of `genre.json` names each deck it deals from, and a deck path that leaves the folder is refused.

A theme's authoring data, such as the roster suggestions, lives under `authoring` in `genre.json`. Its recipes join one recipe bank beside RPG's, so every recipe a theme offers or defaults to is one its own `recipes.json` defines, and the installer refuses a recipe id another installed theme already defines. The wide and gesture routes in `recipes.json` name only that file's recipes, and a theme's model file may not reuse one of RPG's model paths with different content.

### genre.json

`engine/core/genres.py` validates every pack when it loads and refuses one that breaks any rule below, naming the rule. A top-level key it does not recognise is refused as well, because a key nothing reads is indistinguishable from one that works.

| Block | Required keys and rules |
|---|---|
| `id`, `schema_version`, `package` | The id matches the folder name. `package` carries the version, the engine contract and the taxonomy version. |
| `identity` | `label`, `noun`, `noun_plural`, `wall_title`, `page_label`, `wardrobe_label`, `outfit_noun`, `scene_word`, `age_label`, `look_label`, `subject_noun`, `subject_noun_plural`. `subject_class` is `person`, `creature` or `object`, and absence means `person`. `condition_required` and `prints_age` are true or false; `prints_age` decides only whether the prompt states the age. An optional `look_bodies` table gives a body sentence to a `look` option the form offers, and names no other. |
| `render` | `orientation`, `styles`, `aspect_ratios`, `default_aspect_ratio`, `default_style`, `default_rulebook`, plus optional recipe routing, rulebooks and key-art settings. `proof_prompt` is the theme's install test frame. A rulebook may declare `look`, words taken from its own text, and they are put back into every frame's prompt when the writer drops them. `portrait_opener` is a sentence placed in front of a casting portrait when it is sent to the renderer; the stored portrait keeps its own first sentence. `portrait_attribute_lines` maps an attribute's value to one sentence that every portrait of that character carries once. |
| `form` | `age_options`, `axes`, `detail_fields`, `outfit_axes`. A person theme offers at least one age and every option is 21 or older; a creature or object theme offers none. Each axis has a `key` and options or groups. An optional `casting` block can declare a `card_looks` look `library`, which opens the look picker in the wardrobe; a library entry may name the garment type it is (`otype`) and the card options it `fits`, and a `portrait_slot` dresses each new portrait in one fitting library look. |
| `doctrine` | `register` and `boundary`, both non-empty. |
| `set_variants` | Optional. Named versions of a set's text, each a `label` and a `patch` over the blocks a variant may change. A set records its variant, and the set routes refuse a variant the theme does not declare. `form.set_form.freedom` names the variant the New set form's More freedom switch applies, an optional `aspect` from `render.aspect_ratios` that the switch also sets (Models names none, so the FRAME dial stays where it is), and an optional `dice: "opening"`, which makes the dice on the brief roll a line's opening without its frame moments. |
| `ladder` | A `name` and exactly four `rungs`, levels 1 to 4, each with `label`, `wardrobe`, `hands`, `presence_face`, `presence_body`, `camera` and `light`. Scene intensity climbs this ladder. |
| `gates` | A list of gate ids from the engine's registry: `minimum_age`, `cast_isolation`, `no_injury`. Any other id is refused. |
| `soul`, `composure` | The character-direction slots (`meets`, `world`, `wants`, `tempo`, `contradiction`) and the composure rungs with their ceiling. |
| `capabilities` | What the theme uses: `planning`, `images`, `conditions`, `emotion`, and the `writer_kinds` it calls. The public application renders still images only. |
| `flow` | Optional. How a set is dealt: `deal_rungs` spreads frames across the ladder, `brief_expand` turns a short brief into a full one, `shot_mix`, `cover` and `archetypes` shape the shot list, and `decks` names the deck files. |
| `laws`, `asks`, `prompts` | Optional replacements for named writer laws, questions and prompt bodies. A law can apply to every writer kind or to one, as in `skin@outfit_prompt`. Unknown names and empty texts are refused. |
| `attributes` | Optional fields for cards, outfits and scenes. A string field with an `enum` may set `writer_fills`, and the card writer then fills it from that list when the operator leaves it empty. |
| `moderation` | Optional. `modes` (from `off`, `code`, `llm`), `default_mode`, and the rules: `raise_age_to` (an exact age of 21 or older, for a theme whose identity prints the age), `face` (face families from the casting deal with the words that replace them), `terms` (pairs of a word and its replacement) and, when `llm` is offered, `rewrite` (`model` and `instruction`). A theme with no block offers Off only. The rules apply to the text sent to the renderer and never to the stored prompt. |

The engine owns every safety rule: a theme selects gates and cannot supply their code, and the adult-age floor of 21 is a constant that no theme field reaches ([ADR 0013](src/content/docs/adr/0013-adult-age-gate.md)). Queued jobs record the theme profile they were written against and fail with an explicit message if it changes before they run.

### install.json

`install.json` carries `schema`, `module` (the theme id), `version` and between 1 and 256 `files`. Each file entry has a `group`, a `path` in one of the model folders (`diffusion_models`, `text_encoders`, `vae`, `loras`, `checkpoints`, `upscale_models`) ending in `.safetensors`, its exact `bytes` and `sha256`, a download `url` with optional `mirrors`, and `auth`, which is `none`, `civitai` or `huggingface`. The downloaders accept HTTPS addresses from Hugging Face (pinned to a commit), CivitAI's download API and GitHub, use a credential only with its own service, resume partial downloads and accept a file only when its SHA-256 matches.

A theme may also declare one download folder of its own under `origins`, with a short `name` and an HTTPS `base`. Files from it never carry a credential, may redirect only to the same host, and are accepted only by their SHA-256. Every installation path refuses such a theme until the person installing it confirms that host, and no screen offers that confirmation yet, so today only the built-in services download anything. RPG declares no origin.

## Catalog upgrades

Themes never change the catalog's structure. The catalog is at schema version 16: version 2 added `images.wearing` and `scenes.emotional_reach`, version 3 added `outfits.key_art` and `scenes.key_art`, version 4 added the casting and deck columns, version 5 keeps set numbers from being handed out again after a removal, version 6 added the Recipe Workshop's grids, its lab renders and minted recipes, version 7 keeps a floor under set numbers, version 8 added the Workshop's column history, version 9 added `images.head_off`, version 10 lets a Workshop grid hold cards or outfits as its rows, version 11 lets a Workshop grid hold rows of typed prompts, version 12 lets a typed prompt stand without a character, version 13 added `scenes.set_variant` for a set's text version, version 14 added the official locations (`places`), version 15 added a set's written scenes (`scene_novels`) and `images.worn`, what a frame says she wears, and version 16 added `render_tags`, what the DATASET page's tagger read in a frame. OPEN STUDIO upgrades a catalog, and so does `npm start` on a library from an earlier version; both recognise versions 1 to 15, hold a write lock, save and verify a SQLite backup, and apply the numbered changes in one transaction ([ADR 0006](src/content/docs/adr/0006-catalog-is-authoritative.md)).

A theme may name the model that writes its cards and looks with a top-level `card_writer` in its `genre.json`: `model` (vendor/model), `hosts` (OpenRouter host names, in order, with no fallback), `zero_retention`, `requests_per_minute` and `reasoning` (`native`, or `off` to ask the model not to reason). Sets keep the main writer. The card writer is used only with an OpenRouter writer.
