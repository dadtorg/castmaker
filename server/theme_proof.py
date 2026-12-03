""""""
from __future__ import annotations

import hashlib
import json

from installer import checks, runtime

def render(settings: dict[str, str], identifier: str, *, seed: int = 1, timeout: float = 600.0) -> dict:
    from engine.rendering.durable import atomic, fingerprint, recovery_workflow, submit_durable
    from engine.rendering.graph import build_workflow
    from engine.rendering.requirements import readiness_problems
    from farm.state import receipts
    from server.theme_readiness import _releases

    root = runtime.data_directory(settings)
    releases = _releases(root)
    if identifier not in releases:
        return {"ok": False, "skipped": False, "media_path": "", "error": "This theme is not installed."}
    _digest, files = releases[identifier]
    genre = json.loads(files["genre.json"])
    prompt = str((genre.get("render") or {}).get("proof_prompt") or "").strip()
    if not prompt:
        return {"ok": False, "skipped": True, "media_path": "", "error": "This theme declares no test frame."}
    bank = json.loads(files["recipes.json"])
    by_id = {row["id"]: row for row in bank["recipes"]}
    name = next((one for one in bank.get("catalog_shortlist", []) if by_id.get(one, {}).get("enabled", True)), None)
    if name is None:
        return {"ok": False, "skipped": False, "media_path": "", "error": "This theme ships no recipe to render with."}
    portrait = (genre.get("render") or {}).get("orientation", "portrait") != "landscape"
    width, height = (1184, 2112) if portrait else (2112, 1184)
    workflow = build_workflow(prompt=prompt, negative="", recipe=by_id[name], seed=seed, width=width, height=height)
    renderer = checks.Renderer(settings.get("COMFY_URL", ""), settings.get("COMFY_TOKEN", ""))
    nodes = renderer._ask("object_info")
    identity = fingerprint({"endpoint": renderer.url, "workflow": workflow})
    operation = "theme-proof-" + identity
    converted, _ = recovery_workflow(workflow, operation)
    if readiness_problems(converted, nodes):
        return {"ok": False, "skipped": False, "media_path": "", "error": "The renderer cannot run this theme's recipe yet."}
    proof: dict = {}
    images, elapsed = submit_durable(renderer.url, workflow, operation_id=operation,
                                     directory=root / "setup-render-operations", timeout=timeout,
                                     token=renderer.token, receipt=proof)
    if len(images) != 1:
        raise ValueError("A theme's test frame is exactly one picture.")
    frames = root / runtime.FRAMES
    frames.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(images[0]).hexdigest()
    target = frames / f"proof-theme-{identifier}-{identity[:16]}-{digest[:8]}.png"
    if target.is_symlink():
        raise ValueError("The saved test frame must be a regular file.")
    if not target.exists():
        atomic(target, images[0])
        receipts.write(target, recipe=name, prompt=prompt, seed=seed, size=f"{width}x{height}",
                       gpu="", bytes=len(images[0]), digest=identity, operation_id=operation,
                       workflow_sha256=fingerprint(workflow), prompt_id=proof.get("prompt_id"))
    return {"ok": True, "skipped": False, "media_path": target.name, "recipe": name,
            "seconds": round(elapsed, 1), "error": ""}
