---
title: "0010. Writing and rendering are separate, independently configured services"
description: "The writer is any OpenAI-compatible chat endpoint with an exact model identifier, and the renderer is a ComfyUI server reached over HTTP."
sidebar:
  order: 10
---

# 0010. Writing and rendering are separate, independently configured services

| Field | Value |
|---|---|
| Status | Accepted |
| Recorded | 2026-09-27 |
| Enforced by | `server/studio_host.py` (`LiveWriter`, `LiveRenderer`), `server/readiness.py`, `engine/core/providers/local.py`, `engine/core/providers/comfy.py`, `tests/suites/provider_boundaries.py`, `tests/suites/writer_prompt_ports.py`, `tests/suites/comfy_config.py` |

## Context

Castmaker needs two very different kinds of work. The writer turns briefs into structured fields and prompt text, which a hosted language model does well at a low cost per task. The renderer runs diffusion workflows on a GPU with specific models and custom nodes. Operators choose their writer by price, privacy and quality, and they choose their renderer by the hardware they own or rent, so tying the two together would force one choice to follow the other.

## Decision

Setup configures the two services separately and checks each one on its own. The writer is any endpoint that speaks the OpenAI chat-completions protocol: the operator supplies its base address, an exact model identifier and a key, and an empty address selects OpenRouter's OpenAI-compatible endpoint. `engine/core/providers/local.py` sends each writing task to `/chat/completions` and asks for structured output in a response format the endpoint accepts: prompt, plate, plan and key-art tasks try JSON schema, plain text and a JSON object in that order, and tasks that only fill fields try a JSON object and then plain text. The renderer is a ComfyUI server at an HTTP or HTTPS address with an optional token, on the same computer or on another one, including a rented RunPod machine.

The host reads the verified configuration for every new call and holds it until that call finishes, so a change saved in setup never redirects a request already in flight. The first-frame check in setup renders a prepared prompt, so a renderer can be verified before any writer is configured.

## Consequences

An operator can pair any writer with any renderer and replace either one without touching the other, and every error names the service that failed. Hosted writing sends the text of each task to the chosen provider, and remote rendering sends workflows and inputs to the rendering machine, while the library itself stays on the operator's computer. A missing or unavailable model identifier stops writing with a message, since Castmaker never picks a model on the operator's behalf. The connection check reads the endpoint's model list, and the first small writing task shows how well the chosen model writes.

## Alternatives considered

- Choosing a default model when none is configured was rejected because a substituted model would rewrite every prompt in the library.
- Supporting a single writer provider was rejected because operators choose writers by price, privacy and quality, and the OpenAI chat protocol is offered by most hosted and self-hosted model servers.
