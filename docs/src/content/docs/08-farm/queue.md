---
title: "The farm ticket queue"
description: "The lease-based ticket queue in farm/queue.py: its states, how attempts are charged, and how late results are refused."
sidebar:
  order: 4
---

# The farm ticket queue

`farm/queue.py` is a ticket queue for spreading renders across several worker machines. Studio's own render lane does not use it: Studio saves its jobs in the catalog and sends them to one endpoint ([Jobs](../05-backend/jobs.md)). The queue ships with its tests as a building block for a multi-machine farm, and its recipes come from the farm recipe bank ([Recipes](recipes.md)).

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> leased: a worker claims it with a token and an expiry
  leased --> done: the owner reports success
  leased --> queued: failure with attempts left, a release, or an expired lease
  leased --> dead: attempts exhausted
  queued --> cancelled: cancel
  leased --> cancelled: cancel resolved
```

## How attempts are charged

Claiming a ticket charges one attempt up front. A reported failure keeps the charge; a deliberate release refunds it, because the worker's machine went away before it could finish; an expired lease keeps it, so a worker that wedges without reporting cannot retry forever. Completion, failure and release must present the lease token, so a late result from a worker whose lease expired is refused and can never overwrite a newer owner's result. Every compare-and-act step runs inside one immediate transaction.

`reap()` resolves each expired lease the way a reported failure is resolved: the ticket returns to the queue, becomes dead once its attempts are used up, or becomes cancelled when a cancellation was requested. A lease bounds a worker's silence, and a healthy worker renews it, so a long render finishes normally. An empty claim can mean there is no work, no work matching the worker's capabilities, or no free capacity, so it is not a sign that the farm is idle. A worker advertises only recipes it can serve, because the queue never infers a machine's model files from a recipe name.
