""""""
from __future__ import annotations

import json
from pathlib import Path

from installer import themes

SIZES = ((1184, 2112), (2112, 1184))

def _releases(data_root: Path):
    """"""
    releases = {}
    for root in themes.package_roots(data_root):
        gid, digest = root.parent.name, root.name
        manifest, files = themes.inspect_bundle(root / gid, digest)
        if manifest['id'] != gid or gid in releases:
            raise themes.ThemeError('The installed theme registry needs repair')
        releases[gid] = (digest, files)
    return releases

def current_identities(data_root: Path) -> dict[str, str]:
    """"""
    return {gid: digest for gid, (digest, _) in _releases(data_root).items()}

def inventory(data_root: Path, nodes: dict) -> dict[str, dict[str, str]]:
    """"""
    result = {}
    releases = _releases(data_root)
    for gid, (digest, files) in releases.items():
        status = 'needs_attention'
        message = 'This theme needs a valid renderer inventory. Reconnect ComfyUI and retry.'
        if not isinstance(nodes, dict):
            result[gid] = {'digest': digest, 'status': status, 'message': message}
            continue
        try:
            from engine.rendering.graph import build_workflow
            from engine.rendering.durable import recovery_workflow
            from engine.rendering.requirements import readiness_problems
            recipes = json.loads(files['recipes.json'])['recipes']
            if not isinstance(recipes, list) or not recipes:
                raise ValueError('No recipes')
            failures = 0
            for recipe in recipes:
                for width, height in SIZES:
                    graph = build_workflow(prompt='A subject beside a stone arch.',
                                           negative='', recipe=recipe, seed=1,
                                           width=width, height=height)
                    graph, _ = recovery_workflow(graph, 'theme-readiness')
                    if readiness_problems(graph, nodes):
                        failures += 1
            if failures:
                message = (f'This theme needs compatible rendering nodes, model files, or input settings '
                           f'({failures} workflow checks failed). Prepare its ComfyUI requirements and reconnect.')
            else:
                status = 'ready'
                message = 'This theme’s rendering workflows and recovery outputs are compatible with the connected renderer.'
        except Exception:

            message = 'This theme’s workflows could not be checked. Repair its installation and reconnect ComfyUI.'
        result[gid] = {'digest': digest, 'status': status, 'message': message}
    return result
