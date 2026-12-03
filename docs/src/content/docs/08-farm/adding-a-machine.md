---
title: "Connecting another renderer"
description: "Prepare ComfyUI on another computer, make it reachable safely, and switch Castmaker to it without losing running work."
sidebar:
  order: 2
---

# Connecting another renderer

Castmaker renders through one configured ComfyUI endpoint at a time, and that endpoint can be a computer other than the one running Castmaker.

1. Prepare ComfyUI on the other computer with the [ComfyUI helper](../../../../local-comfy.md), which installs RPG's model files and pinned nodes in its own workspace.
2. Make ComfyUI reachable from the Castmaker computer through a connection you control, with a token when it crosses a network. The helper opens nothing to the network by itself.
3. Enter the address and the token in setup, keeping the token out of the address.
4. Run the renderer check and fix each file it names as missing.
5. Draw the first test picture to confirm generation end to end.

Before switching a renderer that is in use, let its running jobs finish or stop them, because a request already sent belongs to the old endpoint. Connecting a second computer adds no fleet: Castmaker keeps one endpoint, and its catalog never moves to the renderer. The farm queue can distribute work across machines on its own terms, and the Studio render lane does not use it ([Farm queue](queue.md)).
