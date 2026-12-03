---
title: User Guide
description: Install Castmaker, connect its two services, and make a first set of consistent character images.
sidebar:
  label: Guide overview
  order: 0
---

# User Guide

Castmaker keeps a character looking like the same person across many pictures. You describe a character once, give them outfits, and place them in scenes; Castmaker writes the picture descriptions and sends them to an image renderer. Your library of characters, outfits, scenes and pictures stays on your own computer.

Castmaker relies on two services that you connect during setup. A writer, which is a text model reached over the internet, turns your short descriptions into detailed instructions. A renderer, which is ComfyUI on a machine rented from RunPod, turns those instructions into pictures. Connecting a ComfyUI you run yourself is coming in a later version.

This guide follows the English interface with the included RPG theme. RPG calls its characters Heroes and its wardrobe the Armory, so those words appear on screen where this guide says character and wardrobe. Other themes use their own words for the same things.

## Your first set, step by step

1. [Before you start](before-you-start.md) lists what to prepare: Node.js, the Castmaker folder, and accounts for the writer and the renderer.
2. [Install and start Castmaker](installation.md).
3. [Connect a writer and a renderer](setup.md), then open Studio.
4. Follow [your first hero, armor and set](first-hero.md), with a picture of each step.
5. [Create a character](characters.md) and [give them an outfit](wardrobe.md).
6. [Create a scene and its shots](scenes.md), and follow the work in the [job dock](jobs.md).
7. [Review the results in the gallery](gallery.md), then [export or share them](sharing.md).

Start small: one character, one outfit and a scene of three or four shots. A small set shows quickly whether the likeness, the clothing and the framing come out the way you want, before you spend time or rental money on a larger batch.

## Find a task

| Task | Page |
| --- | --- |
| Start Castmaker again, or find a command, a folder or a key | [Cheat sheet](cheat-sheet.md) |
| Rent a renderer on RunPod and connect the writer | [Setup and connections](setup.md) |
| See a first hero, armor and set, with pictures | [Your first hero, armor and set](first-hero.md) |
| Learn the screens and how saving works | [Find your way around Studio](studio.md) |
| Follow progress or recover a failed job | [Jobs and rendering](jobs.md) |
| Back up or move your library | [Settings and backups](settings.md) |
| Install a newer version | [Update Castmaker](updating.md) |
| Stop all charges or remove Castmaker | [Stop and uninstall](stop-and-uninstall.md) |
| Fix a problem | [Troubleshooting](troubleshooting.md) |

## What leaves your computer

The library itself stays in a folder on your computer. Two kinds of work leave it. Each writing task sends its text (the brief, the relevant character and scene details) through OpenRouter to one model. Hero and armor writing goes to `openai/gpt-6-luna`, served by OpenAI, which may keep what it is sent. Everything else goes to `deepseek/deepseek-v4.1-flash-1017`, served by Krea, Nebius or CoreWeave, which keep nothing. A writer of your own receives all of it instead. Each rendering task sends a picture description and a workflow, the list of steps ComfyUI follows to make the picture, to the renderer, which is another computer when you use RunPod or a second machine of your own. Setup also contacts RunPod when you rent a renderer, and the model sites (CivitAI and Hugging Face) when a renderer downloads its model files. Castmaker's own performance measurements stay in memory on your computer.

The Help link in setup and in Studio opens this guide from Castmaker itself, so it works without an internet connection. The same pages can be read on GitHub.
