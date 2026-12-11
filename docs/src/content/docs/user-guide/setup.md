---
title: Setup and connections
description: Rent a renderer on RunPod, connect a writer, and open Studio.
sidebar:
  order: 2
---

# Setup and connections

Castmaker uses two services for two kinds of work. The writer turns a short brief into detailed character, outfit and shot descriptions. The renderer, ComfyUI, turns those descriptions into pictures. Setup connects them one at a time, so that when something fails the message points at the right one.

The guided setup checks this computer, asks which renderer to use and collects your three keys: Civitai, OpenRouter and RunPod. Each key is checked before anything is rented. Setup then rents the renderer, fills its disk with the files the RPG theme needs, and draws a first test picture. You can open the writer screen at any time by adding `/#writer` to Castmaker's address.

## What setup looks like

The guided setup is a short series of screens. The pictures below show each one, with example values; your own screens show your account's figures.

![Castmaker first-run screen with the BEGIN control.](../../../../assets/screenshots/setup.png)

**1. Welcome.** BEGIN starts the guided setup.

![Setup checking this computer, with every check passing.](../../../../assets/screenshots/setup-machine.png)

**2. This computer.** Setup checks Python, the libraries and the library folder. Every check passes on a supported computer, and CONTINUE moves on.

![Setup asking where pictures are drawn: rent a GPU, or use the ComfyUI you already run.](../../../../assets/screenshots/setup-renderer.png)

**3. The renderer.** Choose Rent a GPU by the hour, or I already run ComfyUI to use your own. Your own ComfyUI is new, and the next section covers it.

![The Civitai token screen, listing the five RPG model files.](../../../../assets/screenshots/setup-civitai.png)

**4. Your Civitai token.** Paste the token. Setup checks that each of the five RPG model files can be downloaded.

![The OpenRouter key screen, with TEST THE WRITER.](../../../../assets/screenshots/setup-writer.png)

**5. Your OpenRouter key.** Paste the key and choose TEST THE WRITER. The test sends one short request to each of the two writing models. Setup moves on once both have answered.

![The RunPod key screen, with the qualified release, the account credit and the key permissions.](../../../../assets/screenshots/setup-runpod.png)

**6. Your RunPod key.** Paste the key. Setup reads your credit and checks the key's permissions and the renderer release. Nothing is rented on this screen.

![The rental plan: the disk, the model files, the machine, the spending limit and the automatic shutdown.](../../../../assets/screenshots/setup-plan.png)

**7. The plan.** Read what will be rented and what it costs: the 50 GB disk and its monthly price, the GPU and its hourly price, and the spending limit. SET UP THE RENDERER starts the rental.

![The renderer installing, at step 5 of 12, downloading the model files.](../../../../assets/screenshots/setup-installing.png)

**8. Installing.** Twelve steps run on their own, the longest being the 19.3&nbsp;GB model download. During the download the screen shows the gigabytes received, the speed and a small graph of it. The clock shows the time so far. Leaving the page does not stop the work.

![The renderer set up: 12 of 12 steps and a first frame.](../../../../assets/screenshots/setup-done.png)

**9. Done.** The renderer drew its first frame. CARRY ON leads to the last screen.

![Setup finished, with the first picture the renderer drew.](../../../../assets/screenshots/setup-finished.png)

**10. Castmaker is set up.** The last screen shows the first picture your renderer drew. It also says how to start Castmaker next time and how to stop the rented machine. OPEN STUDIO opens your library, where you create your first hero.

## Your own ComfyUI

Choose I already run ComfyUI when ComfyUI runs on your computer. Start ComfyUI before you begin.

1. **Found.** Setup looks for ComfyUI on this computer and shows what it found: its address, its version, whether it is Desktop, Portable or a manual install, and its models folder. When it finds more than one, choose one. When it finds none, it keeps looking while you start ComfyUI, and TYPE AN ADDRESS takes one by hand. Most installations answer at `http://127.0.0.1:8188`, and Desktop at `http://127.0.0.1:8000`.
2. **Your card.** Setup shows your graphics card's memory beside what the RPG theme needs, and the free disk beside the download. An NVIDIA card with 22 GB or more is ready. A smaller card, or no card, gets RENT A GPU INSTEAD. On an Apple chip it works slowly, and its pictures do not match a rented machine's exactly.
3. **Approve.** Setup lists each file it will download, with its folder and size (about 19 GB for RPG), the node pack it adds to `custom_nodes` and the Python packages it adds to the Python that runs ComfyUI. A package already there keeps its version. A file of the same name with other contents is never replaced. When some files come from Civitai, the screen asks for your Civitai key here, and APPROVE AND DOWNLOAD waits for it.
4. **Download.** Each file shows its progress, with the speed and the total.
5. **Restart.** Restart ComfyUI when setup asks: close it and start it again the way you usually do. Setup sees it stop, come back and load the new nodes, and carries on by itself.
6. **First picture.** RENDER THE FIRST FRAME draws a test picture on your ComfyUI. On a 24 GB card the first one takes about four minutes, because the models load for the first time.

Your own ComfyUI is new. On an Apple chip it works slowly, and its pictures do not match a rented machine's exactly. For a ComfyUI on another computer, setup lists the same steps as commands to run there. If something goes wrong, the report from Castmaker Doctor helps us fix it ([Report a problem](troubleshooting.md#report-a-problem)). The [local ComfyUI reference](../../../../local-comfy.md) has the details.

## Rent a renderer on RunPod

Have your RunPod API key and your CivitAI API key ready ([Before you start](before-you-start.md#a-renderer)). The RunPod key lets Castmaker rent machines on your account, and the CivitAI key lets the machine download the RPG model files.

1. Choose the rented path.
2. Enter the CivitAI key when asked. Setup checks that each required model file can be downloaded before anything is rented.
3. Test the writer, as the next section describes. Renting waits until the writer has passed its test.
4. At What is your RunPod key?, enter the key. Setup then checks your account and the renderer release.
5. On Set up the renderer, read the plan: the disk and its monthly storage, the model download, the GPU and its hourly price, and the spending limit. It also lists any Castmaker disks on your account that this installation did not create, and asks you to confirm before adding another. One button then does the whole step: a cheap machine fills the disk with 19.3 GB of models, the GPU is rented on that disk, and a first frame proves the path. Setup ends on Castmaker is set up.

RunPod's stock moves within seconds, and a disk stays in the region where it was made. If no GPU is free in that region when the disk is ready, the screen says so. Setup checks every 15 seconds for up to 30 minutes and rents the first card that comes free. Only the disk bills during that time. If the wait ends, choose SET UP THE RENDERER again, and setup carries on with the same disk.

Each step on the screen says how long it usually takes. Those figures come from our own test installations, and the whole setup took between three and eight minutes once a machine was free.

Pressing STOP THE MACHINE while setup is running ends the setup, so Castmaker asks you first. The disk is kept, and setting up again normally carries on from there. If it cannot, delete the disk at [console.runpod.io/user/storage](https://console.runpod.io/user/storage) and set up again. Castmaker treats a missing disk as a new setup and reinstalls everything on a new disk.

The machine stops itself when nobody is using it. While you work, Studio keeps it running: the idle timer is renewed while work is queued or rendering, or when you used the page in the last few minutes. An open tab nobody touches does not keep it running. When you finish, press STOP THE MACHINE in the pill and wait until Castmaker confirms that the machine was released. The disk stays on your account and keeps its monthly storage charge until you delete it ([Stop and uninstall](stop-and-uninstall.md)), which lets the next session start without downloading the models again. The [managed installation reference](../../../../managed-installation.md) covers the same steps from the command line, with the storage, deadlines and recovery in detail.

## The machine pill

The pill at the bottom right of every screen says what the machine is doing.

| The pill says | It means |
|---|---|
| MACHINE OFF | Nothing is rented and nothing bills by the hour. Your disk is kept. |
| MACHINE STARTING 3/6 · 1:52 · 4¢ | It is starting. The step, the time so far and the money spent. You can keep working. |
| MACHINE READY · STOPS IN 12:30 | The renderer answers and nothing is rendering. It stops itself when the countdown ends. |
| RENDERING · 2.2¢ PER IMAGE · 72 AN HOUR | Frames are coming out. The average cost of an image, then the pace over the last few minutes. |
| MACHINE STOPPING | It is being released. |
| MACHINE NEEDS YOU | Something failed. Open the pill to read why. |

The ring at the left of the pill shows the same state by its shape. It is a thin circle when the machine is off, six segments while it starts, a full ring with a dot while it renders, and an arc that shrinks toward the stop while it waits. The four newest frames of the run sit beside the pill. The newest is named with the place it went to for a few seconds, and a click on a frame opens that place.

Press the pill to open it. While it renders it shows the average per image, the images per hour, and what is done, waiting and spent. While it starts it shows the clock, how long the last start took, the six steps and the model files. While it waits it counts down to the stop, with KEEP IT RUNNING and STOP THE MACHINE side by side. When it is off it sums up the last run and shows your disk. The ? holds three tips, and COPY REPORT and HELP sit at the bottom.

The average per image is everything the machine has cost on this computer, over every run, divided by every image it made. A first run has only its own figures, so its average starts high and falls as the images come out.

Writing needs no machine. Renders you start while the machine is off wait in the queue and begin when it is ready, so the pill opens by itself on START THE MACHINE.

## Connect the writer

1. At What is your OpenRouter key?, paste a key from [openrouter.ai/keys](https://openrouter.ai/keys), then choose TEST THE WRITER. The test sends one short request to each of the two writing models. It passes only when both answer.
2. To change the key later, open Castmaker's address followed by `/#writer` and test the new key. A new key has to pass its own test before the next setup rental.
3. Once Studio is open, write one small brief to see the writing before a large batch.

Castmaker sends each writing task through OpenRouter to one of two models. Hero and armor writing goes to `openai/gpt-6-luna`. OpenAI is the only provider that serves it. OpenAI may keep what it is sent. Everything else goes to `deepseek/deepseek-v4.1-flash-1017`. Only Krea, Nebius or CoreWeave serve it. Castmaker asks them for zero data retention, so they keep nothing. Neither model may fall back to another provider.

A writer of your own is set with `WRITER_URL` and `WRITER_MODEL` in `.env` ([Configuration](../11-operations/configuration.md)). That server then writes everything with its one model.

## Open Studio

OPEN STUDIO appears once the renderer is set up, or once this installation has drawn a picture. On a new installation, setup first walks you through the RunPod key, the Civitai token and the rental. When you choose OPEN STUDIO, Castmaker installs or checks the RPG theme, prepares the library and opens Studio. Studio opens even while the writer still needs its key or the rented machine has been released, so you can browse and edit your library at any time. Generation waits until both services are ready. If OPEN STUDIO reports a problem, follow its message, and run `npm run setup` when the message asks for it. A connection problem never requires deleting the library.

Next, [make your first hero, armor and set](first-hero.md).
