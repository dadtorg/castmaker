---
title: "Prepare a computer running ComfyUI"
description: "Run the release's preparation helper on a computer that already runs ComfyUI: what it audits, which models it downloads and verifies, and what it never changes."
sidebar:
  order: 1
---

# Prepare a computer running ComfyUI

## Setup connects to your ComfyUI

Setup's "I already run ComfyUI" choice connects to the ComfyUI you already run
and prepares it the way Castmaker prepares a rented machine
(`installer/local_comfy/adopt.py`). This path is new. A theme declares the card
memory it needs (`requirements.memory_gb` in `theme.json`, 22 GB when absent),
and setup compares it with the memory ComfyUI reports, so a 24 GB card passes.
On an Apple chip it works, slowly, and its frames do not match a rented
machine's pixel for pixel. The whole path, from detection to the first frame,
was run on Windows with ComfyUI Portable v0.48.0 and an NVIDIA L4.

1. It finds ComfyUI by asking ports 8188, 8000, 8189, 8190 and 8001 on this
   computer, then reads ComfyUI's own API: its version, its card, its nodes,
   its model lists and the folders it reads models from. It tells Desktop,
   Portable and manual installs apart from the command line ComfyUI runs.
2. Stocked lists, per installed theme, whether every style passes ComfyUI's own
   check, and what is missing.
3. Fix it for me downloads the missing model files into those folders under the
   names a rented machine uses, adds the missing node packs to `custom_nodes`
   at the revisions the rented image pins, and installs their packages into the
   Python that runs ComfyUI. Every package already there stays at its version.
   Packages are read with `pip list --format=freeze`, because Portable installs
   its packages from wheel files, which `pip freeze` prints without a version.
   Before anything starts, the approval names any download token the missing
   files need.
   A file of the same name with other contents is never replaced.
4. New nodes need a restart. The job asks you to restart ComfyUI and finishes
   by itself when the nodes answer.

Files are written only when ComfyUI runs on the same computer as Castmaker.
For a ComfyUI on another computer, Stocked lists the same steps as commands.
What was added is recorded in `local-comfy-receipt.json` in the data folder.

The helper below remains for preparing a separate, pinned runtime by hand.
Download the release's `comfy-setup.pyz`, move it to that
computer and run it with Python 3.11 or 3.12. No Castmaker clone or Python packages
are needed to run the helper. For Windows portable, its `python_embeded\python.exe`
can run the helper and install models; preparing a separate runtime requires a
full Python installation with `venv` support, selected separately with
`--bootstrap-python`. Keep `--python` pointed at ComfyUI’s actual embedded
interpreter so GPU discovery uses its installed torch.

The helper never modifies the existing ComfyUI source, custom nodes, workflows,
model files, Python environment or model-path YAML. It uses a separate directory.
It does not start, stop or restart ComfyUI, submit a render, or provision compute.

## Supported preparation paths

| Installation | Audit and model preparation | Isolated runtime preparation |
|---|---|---|
| Manual NVIDIA ComfyUI, Linux, Python 3.11/3.12 | Implemented | Implemented; Git and venv required |
| Manual NVIDIA ComfyUI, Windows, Python 3.11/3.12 | Implemented | Implemented; Git and venv required |
| Windows portable NVIDIA ComfyUI | Implemented using its embedded Python | Requires separately installed full Python |
| Desktop, containers, macOS/MPS, AMD/ROCm | Audit only | Not supported by this release helper |

Each implemented path is covered by synthetic tests of its safety and workflow
contracts. Native Linux and Windows installation and first-render qualification
remain release gates.

## Audit first

Examples use generic paths. Substitute the actual ComfyUI source root and the
exact Python executable used by its launcher. The managed directory must be
outside that source root, and must not contain that root.

```sh
python comfy-setup.pyz audit \
  --root /opt/ComfyUI --python /opt/ComfyUI/.venv/bin/python \
  --workspace /opt/castden-comfy
```

```powershell
python comfy-setup.pyz audit --root "D:\ComfyUI_windows_portable\ComfyUI" --python "D:\ComfyUI_windows_portable\python_embeded\python.exe" --workspace "D:\CastmakerComfy"
```

Audit does not create files unless `--output` explicitly requests a saved report.
It verifies several ComfyUI source markers together, probes the selected Python
and NVIDIA availability, hashes required models, reads existing
`extra_model_paths.yaml` using ComfyUI's existing PyYAML, and measures space.
Use `--model-path /another/models` to include additional model roots that your
launcher configures separately. That root must contain standard category folders.
Unsupported or ambiguous installations remain blocked with a remedy.

An existing model file counts as a match when its byte count and SHA-256 both
match, whatever its file name. Preparation copies them into a separate managed cache, preserving
the originals. Allow space for those copies. This avoids changing model search
precedence in another application's configuration or trusting unknown files.

Every RPG file has a declared download. Its style adapters are obtained from
CivitAI using the required Civitai token. A theme manifest may still declare
a `seed`: a file with no download of its own that ships only inside Castmaker's
rented renderer image. For such a theme, supply the release's separately
distributed seed folder using `--seeds /path/to/seeds` if you have it, and the
helper verifies its bytes and hash before mutation.

Without `--seeds`, a seed file is skipped instead: the plan and the prepared
receipt each carry a `skipped` list naming the file, with a sentence noting
that it has no public download and ships only inside the rented image, and
preparation continues past it. The styles built on that file are then reported
unavailable once Castmaker connects. Naming the wrong file in `--seeds`, or a
file whose size and hash differ from the record, blocks preparation.

## Review and apply an exact plan

For an existing compatible runtime, omit `--prepare-runtime`. To prepare pinned
ComfyUI and custom nodes in their own directory and Python environment, include
it. Existing dependency conflicts are avoided through isolation; this does not
upgrade or uninstall packages in the user's environment.

```sh
python comfy-setup.pyz plan \
  --root /opt/ComfyUI --python /opt/ComfyUI/.venv/bin/python \
  --workspace /opt/castden-comfy \
  --prepare-runtime --output comfy-plan.json
```

For Windows portable, add `--bootstrap-python "C:\Python312\python.exe"`
while retaining its embedded Python in `--python`. The bootstrap Python is only
used to create the new environment and does not need torch installed.

Inspect `actions`, `required_bytes`, `blockers`, `restore` and the exact local
paths. Plans are private local files that contain those paths, so redact them
before attaching one to a public issue. Copy the displayed plan digest:

```sh
python comfy-setup.pyz apply --plan-file comfy-plan.json --approve PLAN_DIGEST
```

For authenticated model sources, set `CIVITAI_TOKEN` or `HF_TOKEN` in the local
shell environment. Do not put credentials in the command line, plan or URL.
Credentials are used only by the shared verified model downloader. They are
removed from installation subprocess environments and never saved in receipts.

The helper rechecks the release lock, installation identity, seeds, disk space
and reusable model hashes before writing. Models use the same downloader as
RunPod, including its approved HTTPS source policy, partial-download resume,
per-file verification and atomic completion receipts. The Windows adapter only
changes locking, binary-file and directory-flush primitives; Windows uses the
shared resumable sequential transfer per file because it lacks `os.pwrite`.
Independent files can still download concurrently. It does not fork that logic.

Runtime source revisions are those reviewed in the renderer Dockerfile. ComfyUI
and custom-node sources are fetched at those revisions, while torch, torchvision
and torchaudio use the reviewed CUDA 12.8 versions. Node and ComfyUI requirements
are installed under those constraints into the separate venv, then `pip check`
must pass. Transitive Python dependencies are not yet fully hash-locked;
fresh-environment qualification and a complete dependency lock remain release
requirements. The helper never accepts arbitrary repositories, hooks or pip
arguments from a theme manifest.

An interrupted operation retains its workspace and model partials. Repeating
the same approved plan revalidates completed models and resumes missing work.
If managed source has unexpected local changes, use a fresh workspace; the
helper preserves those changes instead of resetting them. The original ComfyUI
remains available throughout.

## Start and verify

After preparation, the managed workspace contains `launch.py`, `launch.json`,
`castden-model-paths.yaml` and a preparation receipt. Stop competing GPU work
before starting the prepared renderer:

```sh
python /opt/castden-comfy/launch.py
```

The launcher uses loopback port 8188, loads the managed model paths, and for an
isolated runtime only enables reviewed custom nodes. If the port is occupied,
stop the existing renderer deliberately; preparation never stops it for you.

In another shell, verify the actual running source root and interpreter. For
isolated runtime preparation these are recorded in `launch.json`, under
`runtimes/<requirements-digest>/ComfyUI` and its adjacent `venv`:

```sh
python comfy-setup.pyz verify \
  --root /opt/castden-comfy/runtimes/REQUIREMENTS_DIGEST/ComfyUI \
  --python /opt/castden-comfy/runtimes/REQUIREMENTS_DIGEST/venv/bin/python \
  --workspace /opt/castden-comfy \
  --url http://127.0.0.1:8188 --output comfy-receipt.json
```

Windows uses `venv\Scripts\python.exe`. For models-only preparation, pass the
original root and interpreter. Run the helper as the same user that launched
ComfyUI so it can associate the listening process with that installation. On
Windows, use the generated launcher: it spells the script as an absolute path,
which allows conservative process identification without guessing its working
directory. A server that cannot be associated with the selected source is
reported unverified.

If the server requires authentication, set `COMFY_TOKEN` in the helper shell.
Only loopback HTTP/HTTPS addresses without embedded credentials are accepted;
redirects and proxy forwarding are disabled.

Verification reads `/object_info`, `/system_stats` and `/queue`. It validates
every compiled workflow using the engine's validator, checks required model
hashes, the reviewed ComfyUI and torch versions, exact Git revisions and clean
tracked files for the required custom nodes, NVIDIA availability and source/process
identity. The receipt contains requirement and model-manifest hashes, per-recipe
pass/fail and readiness. It contains no paths, IP addresses, tokens, raw server
responses or private model-inventory values. Readiness is a compatibility check:
`render_qualified` stays false because this command never submits GPU work.

Copy the local connection address into Castmaker when both applications run on the
same computer. When Castmaker runs elsewhere, configure authenticated access to
ComfyUI explicitly; this helper does not expose it to the network. Castmaker must
then check reachability from its own host. A receipt alone cannot prove that a
second computer can connect or that a generation succeeded.

Once Castmaker is actually connected, it checks readiness per style. A
renderer missing one style's adapter can still render the others, and the
report names the missing file.

Castmaker's setup page offers "Install what is missing" for the older recipe
bank only. RPG's own files come from the preparation helper above, which
reads RPG's manifest.

To restore the previous runtime, stop the managed renderer and use the original
ComfyUI launcher. No restoration of original files or packages is required.

## Build the downloadable helper

From a release checkout:

```sh
python scripts/comfy-setup.py bundle --output /output/comfy-setup.pyz
```

`installer.local_comfy.contracts.build_lock(package_root)` compiles the selected
theme's enabled recipes in an isolated process without reconfiguring the running
engine. `installer.local_comfy.cli.build_bundle(destination, lock)` includes that
lock, compiled workflows, the exact shared model downloader and the engine's
workflow-validation functions. Archive members have fixed timestamps and a
stable ordering; the same source and requirements produce the same bytes.

Changing recipes or the LoRA mix requires regenerating this bundle and repeating
affected validation. A helper built for an earlier lock cannot apply a plan for
a different release. Models themselves are distributed through their pinned
manifest sources or an accompanying seed artifact.
