---
title: "Managed rendering installation"
description: "The RunPod installer's commands, the storage and compute it creates, its spending limits and deadlines, and how an interrupted installation recovers."
sidebar:
  order: 2
---

# Managed rendering installation

The RunPod CLI prepares persistent model storage, installs the RPG models, starts a renderer and verifies real output files. It saves progress outside the checkout so an interrupted installation can reconnect to its recorded resources.

This command handles rendering infrastructure and the RPG package. Writer configuration is separate. The checked-in descriptor in `infra/runpod/release.json` identifies qualified release `2026.10.11.1` by immutable image references and its requirements digest. That recorded qualification applies to those exact artifacts; publication of a source distribution remains a separate release decision.

Before renting, the installer checks the release descriptor. A different build marked as a candidate refuses ordinary installation and reports the missing qualification. Maintainer qualification remains an explicit operation, and account readiness, model-download access and capacity are checked independently. The [User Guide](src/content/docs/user-guide/setup.md) follows the corresponding browser screens.

## Start with a plan

Install the Node.js version supported by the repository, then run these commands from the checkout:

```sh
npm run setup -- runpod plan
npm run setup -- runpod install --max-cost 8 --max-hourly 2
```

`npm run setup -- runpod` with no subcommand is refused, and the refusal lists the subcommands, so a bare command can never start the paid `install`. The setup launcher prepares the managed Python environment. You do not need Docker or a separately configured Python environment to use the CLI. The first command reads your account and current capacity; it creates no cloud resources. The second checks model access and shows storage, compute and spending limits before asking to start. Add `--yes` only when you want to accept the displayed plan within those limits without an interactive confirmation.

The defaults are an $8 installation spending limit, a $2 maximum renderer hourly rate and a renderer with at least 24 GB of VRAM, the memory RPG is qualified on. `--region <data-center-id>` selects a compatible data center; `--min-vram` (or `CASTDEN_MIN_VRAM` for setup in the browser) changes the memory filter. Capacity reflects what RunPod reports at planning time and reserves nothing. If compatible capacity is unavailable, planning stops without creating resources.

A maintainer testing a build before it is qualified passes `--qualify-candidate` to `install`, which lifts the release refusal above for that one run and still enforces every spending limit shown. It is not a flag an ordinary user needs: qualifying a release is a one-time maintainer action recorded in `infra/runpod/release.json`, after which `install` works for everyone without it.

## Existing disks on this account

Before creating a new network volume, `plan` and `install` list every `castden`- or `castden-`-named volume and pod already on the account that this data folder never created: something left over from a separate installation, an earlier data folder, or a disk created outside this CLI entirely. Creating a new volume while any of those are still listed is refused, naming them by id and the monthly cost the new one would add, until the operator either deletes the old ones at the RunPod console or explicitly confirms the new one anyway with `--acknowledge-existing`. The browser asks the same question as a confirmation dialog naming the same disks and cost, for the same reason: an account that already carries a forgotten disk is charged twice for storage nobody is using, and the one moment that can be caught and asked about is the moment before a second one is created.

This check only fires when a new volume is about to be created. Resuming, repairing or renting again onto a volume this data folder already recorded never asks it again.

## Credentials stay private

The CLI accepts the RunPod key through a hidden prompt, the `RUNPOD_API_KEY` environment variable or `--key-file <private-file>`. Model downloads use a separate hidden prompt, `CIVITAI_TOKEN` (the older `CIVITAI_API_KEY` is also read) or `--model-key-file <private-file>` when required by the RPG manifest. Credential files must be small regular files, readable only by their owner on systems supporting POSIX permissions.

The order is explicit file, environment variable, saved credential, then hidden prompt. There is no command-line argument containing the key itself. The RunPod account is checked before replacing a saved key; an existing data folder cannot silently switch to a different account. Use a separate `--data-dir <folder>` for another account.

Credentials are supplied to instances at runtime. No provider key, download key, renderer password or agent token belongs in an image, Docker build argument, model manifest or public receipt. The installer creates separate agent and renderer credentials. Runtime provider access lets an instance request release of its own compute when its lease expires.

## What runs remotely

| Role | Purpose | Lifetime |
| --- | --- | --- |
| Network volume | Holds verified models and resumable installation state in the selected region. | Retained after compute stops; storage remains billable. |
| Download instance | Fills a drive when no graphics card can be placed, and only when you ask for that. Runs the same agent, checks hashes and resumes model downloads on CPU capacity. | Released after the files are verified or at protection expiry. |
| Renderer instance | Fills the drive with RPG's model files and then every installed theme's, verifying each by hash, and runs ComfyUI with the released node set on the same volume. ComfyUI's output, input and temporary files stay on the renderer's own disk, under `/castden-scratch/artifacts`, so the volume never holds a rendered frame. A new renderer also deletes generated files that older images left under `/workspace/.castden/instances/*/artifacts`, skipping any instance that is still running. | Released after qualification unless `--keep-running` is selected. Its own disk, and every frame on it, ends with the pod. |

The local installer records resource creation intent before sending a request. Both runtime roles use renewable idle leases and a fixed absolute deadline; renewing or restarting cannot extend that deadline. A local watchdog also checks the account, recorded resource identity, deadline and spending limit; server startup and every status read re-arm that watchdog whenever a run with active compute is found without one already guarding it, so a watchdog process that died with the local controller does not leave a rented machine unwatched until somebody happens to run `status` again.

The installation limit is a spending ceiling that Castmaker checks while it works; RunPod bills the actual use. Provider billing and observation delays can affect the final amount, and unrelated spending on the same account can trigger the account-based check. The displayed monthly storage amount is an estimate. Retaining the volume continues to incur storage charges after compute release; this CLI does not delete it.

## Which card is rented

The plan reads RunPod's live stock in every region with network disks. Fast cards go first (under 60 seconds a frame), in stock before low stock, then by speed, then by price; slower cards are a fallback after every fast one. The region whose best card ranks best wins, and among equals the one with more cards to fall back on, because a disk never leaves its region. RunPod's stock moves within seconds, so the plan holds its region only once a disk exists. If the planned region has lost its cards before the disk is created, the installer chooses a region again. If no region has a card, it checks every 15 seconds for up to 30 minutes, with nothing rented. Right before renting the GPU, the installer reads the disk's region again, drops any card that has gone and adds any new card within the memory and hourly limits. A card refused at creation is asked for again at the next check. A machine that has not answered within seven minutes is released and the next card is tried. With no card in stock, the installer checks every 15 seconds for up to 30 minutes, and only the disk bills during that time. When that wait ends, the disk is kept and setting up again carries on from it without renting a download machine.

The machine that prepares the disk works the same way. When RunPod refuses every machine saved in the plan, setup reads that region's stock again, checks every 15 seconds for up to 30 minutes, and rents the first one that comes free. STOP ends either wait, and only the disk bills during it.

A refusal stops the wait only when RunPod's own words are about something other than stock. Setup then shows those words, because waiting would not change the answer.

When the recorded disk no longer exists at RunPod, setup starts a new installation with a new disk and downloads the models again. The old installation's records stay in its own folder.

## Keep it running

A live renderer carries two independent clocks: an idle-release deadline, which resets every time something renews the lease, and a fixed absolute deadline, which nothing can extend. The browser's "Keep it running" control is enabled while a managed renderer is running, and sends a renewal on a heartbeat only while its own tab stays open and visible. Closing that tab stops the heartbeat, so a renderer nobody is watching still releases on its idle clock rather than running unattended until the absolute deadline. Neither clock ever exceeds the plan's own deadline, and no renewal, restart or `--keep-running` changes that ceiling.

When a status read confirms the pod behind a still-recorded address is actually gone, Castmaker reports it as released, states which disk and models are kept and their estimated monthly cost, and clears the stored address so the next screen does not try to reach a machine that no longer exists. A request that failed to reach the provider at all changes nothing: the address is cleared only on an actual answer that the pod is gone.

Qualification submits the bundled still-image workflows, waits for the recorded jobs and saves PNG output with checksums, dimensions and operation receipts. A verified output receipt shows that the workflow completed and its file was saved, and judging how the pictures look remains a person's task.

## Resume, inspect and stop

```sh
npm run setup -- runpod status
npm run setup -- runpod resume --max-cost 8 --max-hourly 2
npm run setup -- runpod repair --max-cost 8 --max-hourly 2
npm run setup -- runpod stop
```

| Command | Behavior |
| --- | --- |
| `status` | Shows saved progress and recent events without contacting RunPod. The npm launcher may first prepare or repair the local runtime. |
| `resume` | Reuses the saved plan, operation IDs and resource identities. Conflicting limits or region are refused; passing higher limits does not enlarge the saved budget. |
| `repair` | Requests a fresh verification after a completed installation, retaining model storage. If an unfinished run exists, its saved plan is resumed. |
| `stop` | Persists a stop request even while installation is active. Reports pending until the owner finishes its bounded request and verifies compute release. Model storage is retained. |

Renting again once a qualified installation already exists, through `install` or the browser's own rent action, skips the model download and the qualification renders entirely. It starts only a new renderer pod on the already-recorded volume, confirms the agent survey still finds the models it expects, and reconnects Castmaker to it; nothing is re-downloaded and no fresh spending limit against the whole install is asked for. A checkout whose release image or model manifest no longer matches what that installation qualified runs a fresh `install` instead, since a cheap reattach onto a mismatched disk would serve models the qualification never verified. `--keep-running` retains the renderer only until its bounded idle lease or absolute deadline, in either case, and never becomes permanent hosting.

Stopping is cooperative: an in-flight provider request or model long-poll is allowed to return before cleanup. The browser displays “Stopping…” while release is pending; a saved request survives closing the browser or restarting the local controller. The independent guard can finish cleanup after the owner exits, and the absolute deadline still applies if the owner is stuck. A pending response does not mean billing has ended. Once release is confirmed, the response names the retained disk's size and its estimated monthly cost, and where to delete it. The next explicit resume acknowledges the completed stop, rechecks ownership and reuses the retained drive and budget. Verified and partial downloads are preserved; a cancelled remote task is retried with a separate bounded task identifier.

If a request loses its reply, recovery looks for the exact recorded operation and target. An unknown create or generation outcome is not automatically submitted again. Preserve the private data folder and use `status` and `resume`; do not delete receipts to force a retry. A refused or unresolved ownership check needs reconciliation before the installer can act on that resource.

Use `--json` for structured results; progress is written to standard error. Status reports whether each credential is configured and never prints a credential's value.

## Themes bring their own model files

An installed theme's model files reach the managed drive through the server. Accept each download host the theme declares and give it a model budget when you install it:

```sh
python3 -m installer.themes install ./landscapes --sha256 <publisher digest> \
  --data-root "$HOME/Library/Application Support/castden" \
  --accept-host cdn.example.org --model-budget 2
```

A theme whose declared host you do not accept is refused, and nothing is installed. With a budget, the server puts the theme's files on the drive through the renderer: right after the next rent, or when a render first asks for the theme. Setup reports each theme as ready or as needing attention with the reason. Without a budget, the files wait until you start **Prepare theme models** in setup while the renderer runs, which asks for confirmation like every other paid action. Preparing never rents a machine of its own.

On a new computer, take over an existing drive with `npm run setup -- runpod adopt --volume <id>`. Nothing is rented; the next `install` verifies the files on it and qualifies the renderer again. A theme that declares a host of its own needs a drive qualified on image `2026.10.11.1` or later. The installer says so before renting anything, and `repair` brings the drive to the current image. See [ADR 0020](src/content/docs/adr/0020-themes-bring-their-models.md).

## Add a model-only module

A module is a set of additional model files, such as an extra LoRA pack, for an already-qualified RPG installation, and it reuses that installation's volume and download machinery. Schema 1 installs compatible `.safetensors` model files only. It never installs executable code, custom nodes or theme configuration, and a module command never creates a new drive, starts a renderer or activates a catalog.

```sh
npm run setup -- runpod module-plan --manifest ./extra-styles-pack.json
npm run setup -- runpod module-install --manifest ./extra-styles-pack.json --max-cost 8 --max-hourly 2 --yes
npm run setup -- runpod module-status --manifest ./extra-styles-pack.json
npm run setup -- runpod module-stop --manifest ./extra-styles-pack.json
```

`--manifest <path>` names a compatible model manifest file and is required for every `module-*` command; passing `--manifest` to any other command is refused. `--max-cost`, `--max-hourly`, `--yes`, `--data-dir`, `--key-file` and `--model-key-file` behave exactly as they do for the base commands above. `--region`, `--min-vram` and `--keep-running` have no effect on a module: its data center is fixed to the already-qualified drive's region, and no renderer is ever started.

| Command | Behavior |
| --- | --- |
| `module-plan` | Reads the account, the qualified drive and download capacity, and prints the plan as JSON (always, independent of `--json`). Creates no cloud resources. |
| `module-install` | Plans, then checks model access before showing the installation limit and download compute rate and asking to start; `--yes` skips that confirmation. Downloads and verifies the module's files onto the existing qualified volume, then releases the download compute. With `--json`, the final result is the saved receipt as JSON; otherwise a confirmation sentence. |
| `module-status` | The same status report as plain `status` above (saved run, recent events, configured/not-configured indicators), scoped to this module's own run history. Never contacts RunPod. |
| `module-stop` | Reconciles and releases compute recorded for this module's run, then confirms release. Model files already downloaded are retained. |

Requirements and reuse:

- The RPG installation must already be qualified — a succeeded `install`/`repair` on the same account and drive currently configured — before adding any module; this is checked before any provider call.
- A module file cannot reuse an RPG-pinned destination with different content, and a bundled seed must already be present in the qualified image. A module file that Hugging Face serves only to signed-in accounts is refused before any resource is created, because this installer does not configure authenticated Hugging Face downloads for modules. A module file from CivitAI that needs an account requires the CivitAI token first (`CIVITAI_TOKEN`, as described above).
- A module whose files do not fit on the drive plans a larger drive: `volume_grows_from` names the current size, and `volume_size_gb` and `volume_monthly_usd` the new one, the next multiple of 10 GB that holds the RPG files, the module's files and room to download the largest of them, with 5 GB to spare. `module-install` enlarges the drive in place before renting the download machine. RunPod only ever grows a drive, and nothing on it moves. Setup does the same when the RPG files outgrow a saved drive.
- An unfinished module run resumes with its original saved budget; a lower or conflicting request is refused rather than silently shrinking it, and no fresh capacity quote is requested.
- A completed identical module returns its saved receipt directly — no live account, drive or capacity check, and no create — so re-running `module-install` for something already installed is a safe, inexpensive no-op even when the account balance or regional capacity has since changed.
- A new module version (a changed manifest under the same module name) starts an explicit new run; it does not silently replace the finished one.

## Saved state

The default application data folder is:

| System | Folder |
| --- | --- |
| macOS | `~/Library/Application Support/castden` |
| Linux | `$XDG_DATA_HOME/castden`, or `~/.local/share/castden` |
| Windows | `%LOCALAPPDATA%\castden` |

`--data-dir` selects another external folder. On Windows, that folder must stay inside the signed-in user's own profile; a path outside it is refused, because a folder anyone who can log in to the machine can read cannot hold the keys `settings.json` holds privately. Under `managed/`, `settings.json` contains private credentials and configuration; `installer.db` stores runs, immutable resource intents and bounded events, stamped with its own schema version so a database this build does not recognise is refused rather than silently rewritten. A read-only command such as `status` never creates this database, so an installer folder that has only been read has no database yet, which is an ordinary state. Each `runs/<run-id>/` folder holds the saved plan, completion and qualification receipts, and proof files. Private files use owner-only permissions where supported. Keep this folder out of Git, shared build contexts and support attachments.

A hidden credential prompt needs an interactive console. On Windows, a wrapped or piped standard input makes the usual hidden-input call fall back to echoing whatever is typed, so the CLI refuses the prompt in that case instead of printing a key to whatever is holding the stream, and names `--key-file`/`--model-key-file` or the environment variable as the remedy.

## Publish runtime images

Maintainers need Docker with Buildx and registry access to `castden/comfyui`. The RPG manifest currently bundles no seed file, so `--seed-dir` is needed only when an entry in `packages/rpg/install.json` declares one. Authenticate Docker separately; never provide cloud or model credentials to a build.

```sh
node scripts/publish-runpod-images.mjs \
  --version 2026.09.27.2 \
  --output-dir /path/to/private/publication-records
```

The default is a local plan. It stages only the reviewed image files plus any manifest-listed seeds, verifying each seed's exact size and SHA256. It makes no Docker or registry calls. Add `--publish` to execute the same procedure:

```sh
node scripts/publish-runpod-images.mjs \
  --version 2026.09.27.2 \
  --output-dir /path/to/private/publication-records \
  --publish
```

The helper builds the `download` and `renderer` targets for `linux/amd64`, with version tags ending in `-download` and `-renderer`. Its context excludes the checkout, credentials and unrelated files. It passes only the public build-version argument, removes provider credentials from the Docker subprocess environment and disables build provenance. Docker registry authentication remains available to the Docker client.

The private publication record captures input hashes and each published digest. The helper reads the digest back from the registry, verifies architecture and checks image environment metadata for credential values. Existing tags are not overwritten. A known completed publication can be rechecked from its saved record; an ambiguous push without a recorded digest requires manual reconciliation. If a process was killed, verify it has stopped before removing its publication lock.

Publishing does not update the release descriptor or mark an image qualified. The descriptor's `version` is the version baked into the images at build time, which every rented agent reports and the installer compares; requalifying a changed theme on the same images keeps that `version` and records only the new `requirements_digest`. Qualify the exact digests on clean resources, including installation, authentication, rendering, recovery and confirmed compute release. Only then record the approved immutable references in `infra/runpod/release.json`. The installer accepts only digest references of the form `castden/comfyui@sha256:…`, so a tag that can be moved to a different image is refused.

The build is repeatable, and two builds can still differ byte for byte because the base distribution and transitive dependency resolution are not fully locked. The published digest identifies the exact artifact that must be qualified. Docker documents [build contexts](https://docs.docker.com/build/concepts/context/), [Buildx publication and metadata](https://docs.docker.com/reference/cli/docker/buildx/build/) and [registry inspection](https://docs.docker.com/reference/cli/docker/buildx/imagetools/inspect/).
