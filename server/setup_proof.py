""""""
from __future__ import annotations

import hashlib
import json

from installer import checks, runtime

def render(settings: dict[str, str], *, width: int, height: int, seed: int, timeout: float) -> dict:
    from engine import runtime as engine_runtime
    from engine.rendering.durable import submit_durable, fingerprint, atomic, recovery_workflow
    from engine.rendering.requirements import readiness_problems
    from installer.managed.models import workflow_for, load_manifest, PROMPT
    from installer.probe import ProbeError
    from server.readiness import ReadinessService
    from server.studio_modules import ModuleError, RPGModule
    from farm.state import receipts

    renderer = checks.Renderer(settings.get("COMFY_URL", ""), settings.get("COMFY_TOKEN", ""))
    module = RPGModule(ReadinessService(runtime.data_directory(settings)),
                       engine_runtime().packages_dir / "rpg", load_manifest)
    try:
        nodes = renderer._ask("object_info")
        inventory = module.renderer_inventory(nodes)
    except ProbeError as exc:
        return {"ok": False, "media_path": "", "gpu": "", "recipe": "", "seconds": 0,
                "error": f"The renderer did not answer: {exc}"}
    except ModuleError as exc:
        return {"ok": False, "media_path": "", "gpu": "", "recipe": "", "seconds": 0, "error": str(exc)}
    except Exception:

        return {"ok": False, "media_path": "", "gpu": "", "recipe": "", "seconds": 0,
                "error": "RPG component requirements could not be verified."}
    if inventory["status"] != "ready":
        return {"ok": False, "media_path": "", "gpu": "", "recipe": "", "seconds": 0, "error": inventory["message"]}

    bank = json.loads((engine_runtime().packages_dir / "rpg" / "recipes.json").read_text(encoding="utf-8"))
    available = set(inventory.get("available_recipes", []))
    recipe = next((one for one in bank["catalog_shortlist"] if one in available), None)
    if recipe is None:
        return {"ok": False, "media_path": "", "gpu": "", "recipe": "", "seconds": 0,
                "error": "None of RPG's shipped styles are available on this renderer yet."}
    if width > height:

        wide = bank.get("wide_recipe", {}).get(recipe)
        if wide and wide in available:
            recipe = wide

    workflow = workflow_for("rpg", width=width, height=height, seed=seed, recipe=recipe)
    identity = fingerprint({"endpoint": renderer.url, "workflow": workflow})
    operation = "setup-rpg-" + identity
    converted, _ = recovery_workflow(workflow, operation)
    if readiness_problems(converted, nodes):
        return {"ok": False, "media_path": "", "gpu": "", "recipe": recipe, "seconds": 0,
                "error": "The renderer cannot execute this RPG workflow. Run the ComfyUI helper or repair the managed installation."}
    root = runtime.data_directory(settings)
    proof = {}
    images, elapsed = submit_durable(renderer.url, workflow, operation_id=operation,
        directory=root / "setup-render-operations", timeout=timeout, token=renderer.token, receipt=proof)
    if len(images) != 1:
        raise ValueError("RPG setup requires exactly one final frame.")
    frames = root / runtime.FRAMES
    frames.mkdir(parents=True, exist_ok=True)
    digest_bytes = hashlib.sha256(images[0]).digest()
    name = "proof-rpg-" + identity[:24] + ".png"
    target = frames / name
    if target.exists():
        if target.is_symlink():
            raise ValueError("The saved first-frame image must be a regular file.")
        if hashlib.sha256(target.read_bytes()).digest() != digest_bytes:

            name = "proof-rpg-" + identity[:24] + "-" + digest_bytes.hex()[:8] + ".png"
            target = frames / name
            if target.exists():
                if target.is_symlink():
                    raise ValueError("The saved first-frame image must be a regular file.")
                if hashlib.sha256(target.read_bytes()).digest() != digest_bytes:
                    raise ValueError("The saved first frame changed. Preserve it before retrying.")
            else:
                atomic(target, images[0])
    else:
        atomic(target, images[0])
    devices = renderer.stats().get("devices", [])
    gpu = str(devices[0].get("name", "")) if devices else ""
    sidecar = target.with_name(target.name + receipts.SUFFIX)
    if sidecar.is_symlink():
        raise ValueError("The saved first-frame receipt must be a regular file.")
    if not sidecar.exists():
        receipts.write(target, recipe=recipe, prompt=PROMPT, seed=seed, size=f"{width}x{height}",
                       gpu=gpu, bytes=len(images[0]), digest=identity,
                       operation_id=operation, workflow_sha256=fingerprint(workflow), prompt_id=proof.get("prompt_id"))
    if receipts.read(target).get("digest") != identity:
        raise ValueError("The first-frame receipt could not be verified. Preserve it before retrying.")
    return {"ok": True, "media_path": name, "gpu": gpu, "recipe": recipe, "seconds": elapsed, "error": ""}
