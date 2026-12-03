---
title: "About Castmaker"
description: "What Castmaker does, the parts it is built from, what stays on the computer and what leaves it, and the limits it is designed around."
sidebar:
  order: 1
---

# About Castmaker

Castmaker is an application for building a library of pictures around reusable characters. A person creates a character with a fixed description, gives it outfits, places it in scenes with other characters, and renders shots, and every picture keeps the prompt and settings that produced it so it can be traced, compared or made again. Castmaker runs on the person's own computer and opens in a web browser at a local address, normally `http://127.0.0.1:8421`. This documentation describes version 1.0.0.

## The parts

| Part | What it does |
|---|---|
| Setup | Prepares the computer, connects and checks a writer and a renderer, and prepares the library when a person chooses OPEN STUDIO ([Setup and connections](../user-guide/setup.md)). Studio then opens whether or not both services are ready, and generation waits until they are. |
| Studio | Holds the library: characters, outfits, scenes and their shots, the gallery, the job dock and settings ([Find your way around Studio](../user-guide/studio.md)). |
| Writer | A text-generation service reached through an OpenAI-compatible API, which writes descriptions, scene plans and picture prompts. The person chooses the service and supplies its key, and OpenRouter is used when no address is given. |
| Renderer | A ComfyUI installation that turns a prompt into a picture, running on the same computer, on another computer, or on a machine rented from RunPod ([Rendering topologies](../08-farm/index.md)). |
| Theme | The vocabulary, forms, writing rules and rendering recipes for one genre. The RPG theme ships with Castmaker and calls its characters Heroes and its wardrobe the Armory, and other themes can be installed from their publishers ([Themes](../../../../themes.md)). |

The writer and the renderer are separate services with separate settings, so a person can use a hosted writer with a local renderer or any other combination ([ADR 0010](../adr/0010-separate-writer-and-renderer.md)). Castmaker saves every writing and rendering request as a durable job before running it, so a restart loses no request: interrupted writing resumes on its own, and an interrupted render is marked as an error and waits for a person to retry it, since the renderer may already have drawn it ([Durable jobs and recovery](../05-backend/jobs.md)).

## What stays on the computer

The library lives in a data folder outside the source folder: the catalog database, the rendered pictures, the saved settings and the backups ([Where data lives](../07-data/index.md)). Updating or deleting the source folder leaves that folder in place, and a backup made from SETTINGS copies the catalog and the display pictures into a verified snapshot. Castmaker accepts connections only from the same computer, so the library is never offered to the network ([ADR 0001](../adr/0001-loopback-single-operator.md)).

Four kinds of request leave the computer, each started by a person's setting or action. Writing tasks send their text to the writer. Rendering sends workflows and prompts to the renderer, which is a network request when the renderer runs elsewhere. Renting a machine sends requests to RunPod's API with the person's RunPod key. Preparing a renderer downloads model files from Hugging Face, CivitAI, GitHub or an installed theme's own download folder, each checked against its SHA-256 digest.

## Designed limits

Castmaker serves one person on one computer, and it has no user accounts, no sharing server and no remote access ([ADR 0001](../adr/0001-loopback-single-operator.md)). Every person depicted must have an exact age of 21 or more recorded before anything is written, rendered or cast for them, and no theme or setting can lower that floor ([ADR 0013](../adr/0013-adult-age-gate.md)). The source repository contains no model weights, and a renderer obtains them from their declared sources. The [architecture overview](architecture.md) shows how the parts connect, and the [glossary](glossary.md) defines the terms used on screen and in the API.
