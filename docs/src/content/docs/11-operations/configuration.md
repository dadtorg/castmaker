---
title: "Configuration and credentials"
description: "Every setting Castmaker reads, where each one comes from, its default, and which one wins when several are set."
sidebar:
  order: 3
---

# Configuration and credentials

Castmaker reads its settings from three places, applied in order so that each overrides the one before it: the `.env` file in the Castmaker folder, then the environment of the terminal that started the program, then the connection settings saved through setup. The saved settings always win for the values setup manages, so a variable left over in an old terminal can never undo a connection an operator corrected in the interface. `installer/environment.py` implements this order in `load()`.

Setup stores its connection settings, including keys, in the library folder with owner-only file permissions, and it copies `.env.example` to `.env` on the first run. Most people never edit either file, because every connection has a screen in setup.

## Connections

These values have screens in setup. Set as variables, they act as starting values that setup's saved settings replace.

| Variable | Default | Purpose |
|---|---|---|
| `COMFY_URL` | `http://127.0.0.1:8188` | The ComfyUI renderer's address. |
| `COMFY_TOKEN` | none | The renderer's token, when it requires one. |
| `WRITER_URL` | `https://openrouter.ai/api/v1` when a writer key or model is set | The writer's OpenAI-compatible API address. |
| `WRITER_MODEL` | none | The exact model name the writer uses; Castmaker never picks one itself. |
| `WRITER_API_KEY` | none | The writer service's key. |
| `RUNPOD_API_KEY` | none | Lets Castmaker rent and stop RunPod machines. |
| `CIVITAI_TOKEN` | none | Downloads the RPG model files from CivitAI. The managed CLI also reads the older name `CIVITAI_API_KEY`. |
| `HUGGINGFACE_TOKEN` | none | Setup's token for model files that Hugging Face serves only to signed-in accounts, used while setup stocks the renderer. |
| `HF_TOKEN` | none | The same kind of token for the ComfyUI preparation helper, `comfy-setup.pyz`, which reads it from its own environment. |
| `COMFY_MODELS_DIR` | none | For a renderer on this computer, the ComfyUI folder its models are read from. Setup downloads missing model files into it, and without it setup only reports what is missing. |
| `SETUP_CONFIG_HOST` | this computer's name | Written by setup on every save and never typed: the computer that owns the configuration. A save from another computer is refused with `conflict` naming both, until the value is cleared from `.env`. It also names the rented machine, as `castden-` followed by that name in lower case. |

## Library location

`FARM_DATA` names the folder that holds the library, the saved settings and the records of rented machines. When it is unset, Castmaker uses its application-data folder:

| System | Default |
|---|---|
| macOS | `~/Library/Application Support/castden` |
| Linux | `${XDG_DATA_HOME:-~/.local/share}/castden` |
| Windows | `%LOCALAPPDATA%\castden` |

The name `castden` is the application-data name in `installer/runtime.py`, which existing libraries depend on. Castmaker refuses to start when the resolved folder is inside the Castmaker folder, and it also refuses when Windows provides no `LOCALAPPDATA` instead of guessing a location. [Where data lives](../07-data/index.md#outside-the-source-tree) explains why the library stays outside the program folder.

## Writing and rendering

| Variable | Default | Purpose |
|---|---|---|
| `CASTDEN_COMFY_CONCURRENCY` | `1` | ComfyUI requests Castmaker sends at the same time. A positive integer raises it. |
| `WRITER_LANE_WORKERS` | `16` | Writing jobs that run at the same time. |
| `WRITER_TEMP_PROMPT` | `0.25` | Sampling temperature for tasks that write prompts. |
| `WRITER_TEMP_PLAN` | `0.65` | Sampling temperature for planning and field-writing tasks. |
| `LOCAL_WRITER_MAX_TOKENS` | `16384` | Maximum length of one writer reply, in tokens, including any reasoning the model does before it answers. |
| `LOCAL_WRITER_TIMEOUT` | `60` | Seconds one writing request may take. A set that names its own writer, and the card writer, use 240 seconds (`LAB_WRITER_TIMEOUT`). |
| `LOCAL_WRITER_RETRIES` | `3` | Attempts for a writer request that fails with a retryable error. |
| `LOCAL_WRITER_BACKOFF`, `LOCAL_WRITER_BACKOFF_CAP` | `2`, `20` | First and longest wait, in seconds, between those attempts. |
| `LOCAL_WRITER_RATELIMIT_BASE`, `LOCAL_WRITER_RATELIMIT_CAP` | `8`, `60` | First and longest wait, in seconds, after the service reports a rate limit (HTTP 429 or 529). |
| `LOCAL_WRITER_NO_THINK` | `true` | Appends `/no_think` to each request, which asks models that support it to answer without a reasoning phase. |
| `CASTDEN_THUMB_WORKERS` | `3`, range 1–8 | Threads that make gallery previews. |
| `CASTDEN_THUMB_CAPACITY` | `64`, range 1–512 | Previews waiting to be made before new requests are turned away. |
| `CASTDEN_MEDIA_ORIGIN` | none | Redirects picture requests to another port (`:PORT`) or origin (`http(s)://host`), for serving media from a separate server. |

The render lane runs up to five jobs at once, a fixed number; `CASTDEN_COMFY_CONCURRENCY` limits how many of them reach ComfyUI together.

## Writer route

When the writer address in setup is OpenRouter's, Castmaker sends every writing task over a route built into `engine/core/config.py`, and no setting changes which model or host receives the text. Setup asks for the OpenRouter key alone. The card chain, which writes a hero, the hero's looks and their armour, runs on `openai/gpt-6-luna`, served only by OpenAI, which may keep what it is sent. Every other task, from the set's brief to each frame's prompt, runs on DeepSeek V4.1 Flash (`deepseek/deepseek-v4.1-flash-1017`), served only by Krea, Nebius or CoreWeave with zero data retention. Neither model falls back to another provider. DeepSeek V4.1 Flash runs with its thinking turned off, so a long set is written within its token budget.

| Tasks | Model | Hosts | Requests per minute |
|---|---|---|---|
| `card_fields`, `card_person`, `card_styling`, `card_prompt`, `look_design`, `outfit_fields`, `outfit_key_art`, `outfit_prompt` | `openai/gpt-6-luna` | OpenAI | 15 |
| `brief_parts`, `scene_brief`, `scene_direction`, `scene_beats`, `key_art_frame` and the other set and frame tasks | `deepseek/deepseek-v4.1-flash-1017` | Krea, Nebius, CoreWeave | no cap |

A writer address other than OpenRouter's writes every task with the one model named in setup. A routed reply that carries an error body fails the task with the host's name, and the task can be retried.

## Diagnostics and development

| Variable | Default | Purpose |
|---|---|---|
| `CASTDEN_TRACE` | off | Writes a diagnostic log for one incident; `npm run trace` shows where it is. |
| `CASTDEN_WRITER_TRACE`, `CASTDEN_WRITER_TRACE_RUN` | off | Records every writer request and reply, with full prompt text, to the named file, labelled with the run name. Castmaker refuses a file inside the Castmaker folder. |
| `CASTDEN_BOOTSTRAP_HOME` | `<application data>/bootstrap` | Where setup keeps its private Python environment. |
| `CASTDEN_LIBRARY_PORT` | set by `npm run dev` | The port the development interface forwards API requests to. |
| `CASTDEN_SIMULATE_PROVISION`, `CASTDEN_SIMULATE_SPEED`, `CASTDEN_SIMULATE_FAIL` | off, `4`, none | Replays a RunPod installation on a clock without contacting RunPod, for checking the setup screens. The interface shows a rehearsal banner while it is on. |
## Changing a connection

Every readiness check is tied to the settings revision it was made under. After changing an address, a model or a key, run setup's check again, because a result from before the change no longer counts ([ADR 0012](../adr/0012-readiness-expires.md)). Keep keys out of source files and support reports, and share a diagnostic log only after reading it.
