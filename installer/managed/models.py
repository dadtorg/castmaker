""""""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = Path(__file__).resolve().parents[2]
INSTALL_MANIFEST = ROOT / "packages" / "rpg" / "install.json"
PROMPT = ("A cinematic fantasy illustration of an adult knight wearing riveted steel armor "
          "and a wool cloak, standing beside a stone archway, a shield held at the side, "
          "warm torchlight across the face and armor, cool evening light beyond the arch.")
ACCESS_TIMEOUT_SECONDS = 10
ACCESS_BUDGET_SECONDS = 60
ACCESS_WORKERS = 4
MAX_MANIFEST_BYTES = 2 * 1024 * 1024

class ModelAccessError(RuntimeError):
    """"""

class ModelManifestError(RuntimeError):
    """"""

def _installer():
    """"""
    spec = importlib.util.spec_from_file_location("castden_model_install", ROOT / "infra" / "runpod" / "image" / "model_install.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("The model installer is unavailable. Repair the local installation.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def load_module_manifest(path: str | Path) -> dict:
    """"""
    installer = _installer()
    try:
        source = Path(path).expanduser()
        before = source.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_MANIFEST_BYTES:
            raise ModelManifestError("Choose a regular model manifest file no larger than 2 MiB.")
        fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as stream:
            opened = os.fstat(stream.fileno())
            if not stat.S_ISREG(opened.st_mode) or (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                raise ModelManifestError("The model manifest changed while opening. Retry after saving it.")
            raw = stream.read(MAX_MANIFEST_BYTES + 1)
            after = os.fstat(stream.fileno())
        current = source.lstat()
        # Size and times come from the open handle only: on Windows a stat by name can lag a stat by
        # handle just after a write. The path is still held to the same file by device and inode.
        identity = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)
        if identity(opened) != identity(after) or (current.st_dev, current.st_ino) != (after.st_dev, after.st_ino):
            raise ModelManifestError("The model manifest changed while reading. Retry after saving it.")
        if len(raw) > MAX_MANIFEST_BYTES:
            raise ModelManifestError("The model manifest is larger than the supported 2 MiB limit.")

        def unique_keys(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ModelManifestError("The model manifest contains duplicate JSON fields.")
                result[key] = value
            return result

        document = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
        return installer.validate_manifest(document)
    except installer.InstallError as error:
        raise ModelManifestError(str(error)) from None
    except (OSError, UnicodeError, ValueError, RecursionError):
        raise ModelManifestError("The model manifest could not be read as valid UTF-8 JSON. Check the file and retry.") from None

def module_inventory(manifest: dict) -> dict:
    """"""
    installer = _installer()
    document = installer.validate_manifest(manifest)
    files = document["files"]
    groups = {}
    for row in files:
        group = groups.setdefault(row["group"], {"files": 0, "bytes": 0})
        group["files"] += 1
        group["bytes"] += row["bytes"]
    return {"module": document["module"], "version": document["version"],
            "manifest_sha256": installer.manifest_digest(document),
            "files": len(files), "bytes": sum(row["bytes"] for row in files),
            "download_bytes": sum(row["bytes"] for row in files if "seed" not in row),
            "groups": dict(sorted(groups.items())),
            "credential_providers": sorted({row["auth"] for row in files if row["auth"] != "none"}),
            "image_requirements": {"manifest_schema": document["schema"], "model_formats": ["safetensors"],
                                   "download_origins": sorted({installer._url_family(row["url"], document.get("origins", ()))
                                                               for row in files if "seed" not in row}),
                                   "bundled_seeds": [{"name": row["seed"], "bytes": row["bytes"], "sha256": row["sha256"]}
                                                     for row in files if "seed" in row],
                                   "custom_node_installation": False, "executable_hooks": False}}

def load_manifest(group: str = "rpg", *, path: str | Path = INSTALL_MANIFEST) -> dict:
    """"""
    if group not in {"core", "rpg"}:
        raise ValueError("Choose the core or RPG model group.")
    validated = load_module_manifest(path)
    if validated["module"] != "rpg" or {row["group"] for row in validated["files"]} - {"core", "rpg"}:
        raise ModelManifestError("Use load_module_manifest for other modules; RPG group selection cannot infer their dependencies.")
    selected = {"core"} if group == "core" else {"core", "rpg"}
    validated["files"] = [row for row in validated["files"] if row["group"] in selected]
    return _installer().validate_manifest(validated)

def manifest_digest(manifest: dict) -> str:
    return _installer().manifest_digest(manifest)

def inventory(group: str = "rpg") -> dict:
    manifest = load_manifest(group)
    return {"group": group, **module_inventory(manifest)}

def preflight_access(manifest: dict, credentials: dict | None = None, *, accepted_origins=()) -> dict:
    """"""
    installer = _installer()
    document = installer.validate_manifest(manifest)
    unconfirmed = installer.declared_origin_hosts(document) - set(accepted_origins)
    if unconfirmed:
        raise ModelAccessError("This module downloads from " + ", ".join(sorted(unconfirmed))
                               + ", a host its own pack declares. Confirm that host before checking access.")
    origins = document.get("origins", [])
    secrets = dict(credentials or {})
    if any(key not in {"civitai", "huggingface"} or not isinstance(value, str)
           or "\r" in value or "\n" in value for key, value in secrets.items()):
        raise ModelAccessError("Provide valid model-download credentials for the declared origins only.")
    remote = [entry for entry in document["files"] if "seed" not in entry]
    required = sorted({entry["auth"] for entry in remote if entry["auth"] != "none"})
    missing = [provider for provider in required if not secrets.get(provider, "").strip()]
    if missing:
        raise ModelAccessError("Connect model-download access before renting resources: " + ", ".join(missing) + ".")
    began = time.monotonic()
    deadline = began + ACCESS_BUDGET_SECONDS

    class AccessRedirects(installer._Redirects):
        max_redirections = 3
        max_repeats = 2

        def redirect_request(self, req, fp, code, msg, headers, newurl):
            if time.monotonic() >= deadline:
                raise ModelAccessError("Model access checks exceeded their time budget. Retry before renting resources.")
            result = super().redirect_request(req, fp, code, msg, headers, newurl)
            if result is not None:
                result.method = req.get_method()
                if result.method == "GET":
                    result.add_header("Range", "bytes=0-0")
            return result

    def check(entry):
        path = entry["path"]
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None, f"{path}: access check timed out; retry before renting resources."
        family = installer._url_family(entry["url"], origins)
        ranged = family == "civitai"
        headers = {"User-Agent": "castden-model-installer/1", "Accept-Encoding": "identity"}
        if ranged:
            headers["Range"] = "bytes=0-0"
        if entry["auth"] != "none":
            headers["Authorization"] = "Bearer " + secrets[entry["auth"]]
        request = urllib.request.Request(entry["url"], method="GET" if ranged else "HEAD", headers=headers)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                                 AccessRedirects(family, installer._origin_host(family, entry["url"])))
            with opener.open(request, timeout=min(ACCESS_TIMEOUT_SECONDS, remaining)) as response:
                if response.status not in ((200, 206) if ranged else (200,)):
                    return None, f"{path}: the download server did not confirm download access."
                kind = response.headers.get("Content-Type", "").lower()
                if "text/" in kind or "json" in kind or response.headers.get("Content-Encoding", "identity") not in ("identity", ""):
                    return None, f"{path}: the download server returned a page instead of a model; check access and model terms."
                length = response.headers.get("Content-Length")
                length_verified = length is not None
                if ranged and response.status == 206:
                    declared_range = re.fullmatch(r"bytes 0-0/([1-9][0-9]*)", response.headers.get("Content-Range", ""))
                    if not declared_range or int(declared_range[1]) != entry["bytes"] or (length is not None and length != "1"):
                        return None, f"{path}: the download server's byte-range total does not match the pinned file."
                    length_verified = True
                elif (ranged and length is None) or (length is not None and (not length.isdecimal() or int(length) != entry["bytes"])):
                    return None, f"{path}: the published download size does not match the pinned artifact."
                sampled_bytes = 0
                if ranged:
                    sampled_bytes = len(response.read(1))
                    if sampled_bytes != 1:
                        return None, f"{path}: the download server did not return the requested access-check byte."
                return {"path": path, "bytes": entry["bytes"], "status": response.status,
                        "length_verified": length_verified, "sampled_bytes": sampled_bytes,
                        "authenticated": entry["auth"] != "none"}, None
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                return None, f"{path}: download access was refused (HTTP {error.code}); check the key and accept required model terms."
            return None, f"{path}: the download server refused the access check (HTTP {error.code}); no resources were rented by this check."
        except (ModelAccessError, installer.InstallError):
            return None, f"{path}: the download server could not complete an approved redirect within the access-check limits."
        except Exception:

            return None, f"{path}: download access could not be verified; check the network and retry before renting resources."

    with ThreadPoolExecutor(max_workers=ACCESS_WORKERS) as workers:
        outcomes = list(workers.map(check, remote))
    failures = [error for _, error in outcomes if error]
    if failures:
        raise ModelAccessError("Model download preflight failed. " + " ".join(failures))
    return {"manifest_sha256": installer.manifest_digest(document),
            "remote_files_checked": len(remote), "seed_files": len(document["files"]) - len(remote),
            "credential_providers_verified": required, "files": [result for result, _ in outcomes],
            "total_bytes": sum(entry["bytes"] for entry in document["files"]),
            "elapsed_seconds": round(time.monotonic() - began, 3)}

def workflow_for(group: str = "core", *, width: int = 512, height: int = 512,
                 seed: int = 1, thumb: bool = False, recipe: str | None = None) -> dict:
    """"""
    if group not in {"core", "rpg"}:
        raise ValueError("Choose the core or RPG workflow group.")
    if type(width) is not int or type(height) is not int or width < 64 or height < 64 or width > 4096 or height > 4096 or width % 16 or height % 16:
        raise ValueError("Qualification dimensions must be multiples of 16 between 64 and 4096.")
    if type(seed) is not int or not 0 <= seed < 2**63:
        raise ValueError("The qualification seed must be a nonnegative signed 64-bit integer.")
    import engine
    runtime = engine.runtime()
    from engine.rendering.graph import build_workflow
    recipe_row = {"id": "krea-core", "engine": "ksampler", "loras": []}
    prompt = PROMPT
    if group == "rpg":
        bank = json.loads((runtime.packages_dir / "rpg" / "recipes.json").read_text(encoding="utf-8"))
        if recipe is not None:
            by_id = {row["id"]: row for row in bank["recipes"]}
            if recipe not in by_id or not by_id[recipe].get("enabled"):
                raise ValueError(f"{recipe!r} is not an available RPG recipe.")
            recipe_row = by_id[recipe]
        else:
            name = bank["catalog_shortlist"][0]
            genre = json.loads((runtime.packages_dir / "rpg" / "genre.json").read_text(encoding="utf-8"))
            references = (genre.get("render") or {}).get("reference_prompts") or {}
            written = [text for text in references.get(name) or [] if isinstance(text, str) and text.strip()]
            if written:
                prompt = written[0]
            if width > height:
                name = bank.get("wide_recipe", {}).get(name, name)
            if thumb:
                name = bank.get("thumb_recipe", {}).get(name, name)
            recipe_row = next(row for row in bank["recipes"] if row["id"] == name)
    return build_workflow(prompt=prompt, negative="", recipe=recipe_row, seed=seed, width=width, height=height)

def workflow_requirements(workflow: dict) -> dict:
    from engine.rendering.requirements import MODEL_INPUTS
    nodes, models = set(), {}
    for node in workflow.values():
        kind = node["class_type"]
        nodes.add(kind)
        for name, value in node.get("inputs", {}).items():
            if name in MODEL_INPUTS and isinstance(value, str) and value:
                models.setdefault(kind, {}).setdefault(name, set()).add(value)
    return {"nodes": sorted(nodes), "models": {kind: {name: sorted(values) for name, values in sorted(fields.items())}
            for kind, fields in sorted(models.items())}}

def qualification_cases(*, seed: int = 1) -> list[dict]:
    """"""
    cases = [("krea-baseline", "core", 512, 512, False),
             ("rpg-portrait", "rpg", 1184, 2112, False),
             ("rpg-wide", "rpg", 2112, 1184, False),
             ("rpg-thumb-route", "rpg", 2112, 1184, True)]
    result = []
    for name, group, width, height, thumb in cases:
        workflow = workflow_for(group, width=width, height=height, seed=seed, thumb=thumb)
        result.append({"id": name, "group": group, "width": width, "height": height,
                       "thumb": thumb, "seed": seed, "workflow": workflow,
                       "workflow_sha256": hashlib.sha256(json.dumps(workflow, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
                       "requirements": workflow_requirements(workflow)})
    return result
