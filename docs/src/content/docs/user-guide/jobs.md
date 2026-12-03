---
title: Jobs and rendering
description: Follow writing and rendering in the job dock, recover a failed job, and stop waiting work and rented machines.
sidebar:
  order: 7
---

# Jobs and rendering

Every writing and rendering request becomes a job, and the job dock at the bottom of Studio follows it from any page. A writing job prepares text; a rendering job draws a picture from a finished prompt. When one action needs both, Castmaker queues them in order, so a picture never starts before its prompt is ready.

![Job dock with one queued prompt, one rendering error and its retry controls.](../../../../assets/screenshots/queue.png)

The example dock shows one waiting prompt and one simulated rendering error with RETRY and DISMISS.

## Read the dock

| State or lane | Meaning |
| --- | --- |
| QUEUED | The job is waiting for a free worker or for the job it depends on. |
| WRITING, or the PROMPTS lane | The writer is preparing text. |
| RENDERING, or the IMAGES lane | The renderer is drawing a picture. |
| FINISHING… | Castmaker is saving the result. |
| DONE | The job finished; open the record or the gallery to see the result. |
| ERROR | The job failed; open it to read the reason. |
| IDLE | No work is waiting or running in this Studio. A rented machine can still be running. |

Up to 16 writing jobs and 5 rendering jobs run at once, and the renderer receives one picture at a time unless it was configured for more. Pressing a button twice queues the work twice, so give the first request a moment to appear in the dock. You can keep browsing and editing while jobs run, and closing the browser cancels nothing.

## Keep the machine busy

Rendering is cheapest when the machine never goes idle. It bills by the hour and stops itself when nothing is left to do, and starting it again bills the start-up again. While a picture renders, start another hero or another set. Writing runs separately from rendering, so new work starts writing at once, and its pictures join the queue. The dock shows this advice the first time, and DISMISS removes it.

Writing a new hero usually takes about a minute before its portrait can start, because the portrait is drawn from what the writer wrote. That wait belongs to each hero. Other heroes write and render during it.

## Recover a failed job

1. Open the error in the dock and read the message. Several jobs can share one cause.
2. Fix what the message names. A writer key error needs the key checked in setup; a missing model needs the renderer prepared; a held cast needs the character or the scene fixed.
3. Retry one of the failed jobs and wait for it to finish before retrying the rest.
4. Use DISMISS or DISMISS ALL to clear errors you no longer need. Dismissing removes the message only; the missing picture still needs a retry.

If the dock says RENDER LANE: NOTHING IS CLAIMING IT or FARM NOT ATTACHED, open SETTINGS → RENDERING and return to setup to reconnect the renderer.

When Castmaker restarts in the middle of work, writing jobs that were running go back to the queue on their own. Rendering jobs that were running are marked as errors with the message "Rendering was interrupted before its result arrived. The renderer may still finish that request. Check it before retrying." Castmaker never resubmits those automatically, because the renderer may still deliver the first picture and a second request would be charged twice. Look in the gallery first, and retry only the shots whose picture never arrived.

## Stop waiting work and rented machines

STOP on a scene cancels its waiting work and keeps its shots, prompts and pictures. A picture the renderer is already drawing finishes there.

A rented RunPod machine is stopped separately, with STOP THE MACHINE in the machine pill at the bottom right, or with STOP in SETTINGS → RUNPOD. STOPPING… means the request was sent and the machine has not yet confirmed its release; billing for the machine ends once Castmaker reports it stopped. The model disk stays on your account after the machine stops and keeps its monthly storage charge until you delete it, as [Stop and uninstall](stop-and-uninstall.md) explains.
