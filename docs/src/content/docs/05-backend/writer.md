---
title: "The writer integration"
description: "How Castmaker calls an OpenAI-compatible writer: configuration per call, response formats, retries and rate limits, and diagnosing a failed writing job."
sidebar:
  order: 4
---

# The writer integration

The host gives the engine a `LiveWriter` (`server/studio_host.py`), which reads the verified writer configuration at the start of each call and holds it until the call ends, so a setting changed in setup never redirects a request already running. An empty address selects OpenRouter's OpenAI-compatible endpoint, which requires a key, and on OpenRouter the engine's built-in route decides which model and host each task reaches ([Writer route](../11-operations/configuration.md#writer-route)). A scene that names its own writer uses it only when the route carries that model, and the writer refuses any other before anything is sent. Requests to DeepSeek V4.1 Flash ask for zero data retention, requests to `openai/gpt-6-luna` allow OpenAI to keep what it is sent, and every request asks for no data collection ([ADR 0010](../adr/0010-separate-writer-and-renderer.md)).

`engine/core/providers/local.py` posts each task to `{base}/chat/completions` with the task's system and user messages. It asks for structured output: prompt, plate, plan and key-art tasks try a JSON schema, then plain text, then a JSON object, and field-writing tasks try a JSON object and then plain text, and the adapter remembers which format the service accepted. A failed request is retried up to `LOCAL_WRITER_RETRIES` times with a growing wait, and a rate limit (HTTP 429 or 529) starts a separate, longer cooldown shared by every request to the same service; [Configuration](../11-operations/configuration.md#writing-and-rendering) lists the defaults.

## Diagnose a failed writing job

1. Read the job's error in the dock or in `GET /api/studio/jobs`.
2. Check the writer's readiness in setup; an address, key or model problem is reported there.
3. Compare the shot's layers with its saved prompt to see what the writer received and what it returned.
4. Retry once the named cause is fixed.

Tests replace the live writer with a fake that returns known answers or failures, which checks validation, chaining and saving without calling a service. The quality of the writing depends on the model, and a change to writing rules comes with fixtures that show the intended difference.
