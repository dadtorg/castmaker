---
title: Before you start
description: The computer, software, accounts and budget Castmaker needs, gathered in one place before installation.
sidebar:
  order: 0.5
---

# Before you start

Castmaker runs on your own computer and rents a graphics card by the hour on RunPod. Gather the five pieces below first. With all of them ready, a first installation takes about ten minutes.

## The checklist

| You need | What it does | Where to get it | Time |
| --- | --- | --- | --- |
| Node.js 22 (LTS) | Runs setup and Castmaker | [nodejs.org/en/download](https://nodejs.org/en/download): the macOS installer (`.pkg`) or the Windows installer (`.msi`) | 3&nbsp;min |
| The Castmaker folder | The program itself | The Castmaker GitHub page: `git clone` with the address shown under Code, or Code → Download ZIP | 1&nbsp;min |
| A RunPod account, credit and an API key | Rents the graphics card | Sign up at [runpod.io](https://www.runpod.io), add credit under Billing ($10 is enough to start), then create a key with read and write access under [Settings → API Keys](https://console.runpod.io/user/credentials?tab=api-key) | 5&nbsp;min |
| A Civitai API key | Downloads the RPG model files | [civitai.com/user/account](https://civitai.com/user/account), section API Keys → Add API key | 2&nbsp;min |
| An OpenRouter API key and credit | Writes your characters and shots | Create a key at [openrouter.ai/keys](https://openrouter.ai/keys) and add a few dollars under Credits | 3&nbsp;min |

Setup uses Python 3.11 to 3.14 when the computer has it, or downloads a private copy for Castmaker, so Python needs no separate step. Git is optional: on a Mac, `xcode-select --install` provides it, and on Windows it comes from [git-scm.com/download/win](https://git-scm.com/download/win).

Paste the three keys into setup when it asks for them, or put them in a file named `.env` inside the Castmaker folder before you start, as `RUNPOD_API_KEY=…`, `CIVITAI_TOKEN=…` and `WRITER_API_KEY=…`. Setup then shows them as SET and skips the typing.

## How long it takes and what it costs

These figures come from one clean installation on 2026-10-31, on a rented RTX 5090. Times change with the card and the region RunPod has in stock.

| Step | Time |
| --- | --- |
| Setup, from `npm run setup` to the first test picture | about&nbsp;7&nbsp;minutes |
| A first hero, with portrait and two outfits | about&nbsp;2&nbsp;minutes |
| A set of ten pictures | about&nbsp;4&nbsp;to&nbsp;5&nbsp;minutes |
| Installing a drop-in theme | about&nbsp;1½&nbsp;minutes |

That whole session cost about $0.60 on RunPod. The model disk then costs about $3.50 a month for as long as you keep it, and [Stop and uninstall](stop-and-uninstall.md) shows how to delete it. OpenRouter bills each writing request, and its Activity page lists every charge.

## A computer and Node.js

Castmaker itself runs on macOS, Windows or Linux. It needs Node.js 20 or newer; installing the current long-term-support (LTS) release from [nodejs.org](https://nodejs.org/) covers this. Setup finds a suitable Python on its own, or downloads a private copy for Castmaker's use, so there is no Python to install. To confirm that Node.js is ready, open a terminal and type `node --version`; any number from 20 upward works.

Castmaker keeps its library in a folder of its own, separate from the program. The library starts small and grows with every picture you keep, so leave a few gigabytes free for it.

## The Castmaker folder and a terminal

Get the Castmaker folder from the project's GitHub page. With Git, run `git clone` followed by the address shown under the green Code button; a cloned folder updates later with `git pull`. Without Git, choose Code → Download ZIP and extract it into an ordinary folder such as Documents. The folder is the program; your library lives elsewhere, so the folder can be replaced by a newer version later without touching your work.

Installation runs one command in a terminal opened inside that folder:

- macOS: in Finder, right-click the folder and choose New Terminal at Folder.
- Windows: in File Explorer, right-click the folder and choose Open in Terminal. If PowerShell says `npm.ps1 cannot be loaded`, type `npm.cmd` in place of `npm`.
- Linux: open a terminal and use `cd` to move into the folder.

## A writer account

The writer is a text model that turns your short descriptions into detailed picture instructions. Castmaker writes through OpenRouter. Create an account at openrouter.ai, add credit, and create an API key under Keys. Setup asks for that key and nothing else.

Two models do the writing. Hero and armor writing goes to `openai/gpt-6-luna`, served by OpenAI. OpenAI may keep what it is sent. Everything else goes to `deepseek/deepseek-v4.1-flash-1017`, served by providers that keep nothing. OpenRouter bills each request.

A server of your own that offers an OpenAI-compatible API can take OpenRouter's place. It then writes everything with one model.

## A renderer

The renderer is ComfyUI, the program that draws the pictures. Castmaker 1.0 rents it on RunPod and sets it up for you: you need a RunPod account with credit and an API key, and a Civitai API key for the RPG model downloads. RunPod bills the machine by the hour while it runs and the model disk by the month while it exists, and Castmaker shows both prices before anything starts. Using a ComfyUI that you already run on your own graphics card is coming in a later version, and setup shows that option as Coming soon.

Castmaker rents a machine with at least 24&nbsp;GB of graphics memory, the amount RPG is qualified on. The rental runs under two spending limits that you confirm first: by default $8 for the whole installation and $2 per hour for the machine. The model disk stays on your RunPod account after the machine stops, so the next session starts without downloading the models again, and it keeps costing its monthly storage fee until you delete it ([Stop and uninstall](stop-and-uninstall.md) shows where).
