from __future__ import annotations
import json
from typing import Any
from . import __version__
from .graph import build_workflow
from .recipe_change import apply, normalise
from .recipes import compose_prompt
SUPPORTED = ('comfy', 'stub')

def _object(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    try:
        loaded = json.loads(value or '{}')
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}

def respec(spec: Any, recipe_id: str, change: Any) -> dict:
    from engine.core.services import render_specs as frozen
    source = _object(spec)
    if not source:
        raise ValueError('this frame has no frozen render specification to change')
    if not source.get('provider_request'):

        from engine.farm.execution import respec as farm_respec
        return farm_respec(source, recipe_id, change)
    verified = frozen.validate_request(source)
    if not str(recipe_id or '').strip():
        raise ValueError('a changed specification needs its own recipe id')
    provider = verified.get('provider') or 'comfy'
    if provider not in SUPPORTED:
        raise ValueError(f'a {provider} specification cannot be rendered again on another stack')
    canonical = normalise(change)
    inner = dict(verified.get('provider_request') or {})
    if not inner:
        raise ValueError("this frame's specification has no frozen provider request to change")
    frozen.validate_request(inner, provider)
    inner.pop('digest', None)
    recipe = verified.get('resolved_recipe')
    if provider == 'comfy':
        recipe = apply(inner['resolved_recipe'], canonical)
        workflow = build_workflow(prompt=inner['prompt'], negative=inner['negative'], recipe=recipe, seed=int(inner['seed']), width=int(inner['width']), height=int(inner['height']))
        inner.update({'recipe_id': recipe_id, 'resolved_recipe': recipe, 'composed_prompt': str(compose_prompt(recipe, inner['prompt'])), 'workflow': workflow, 'workflow_sha256': frozen.fingerprint(workflow), 'graph_contract': __version__})
    else:
        inner.update({'recipe_id': recipe_id})
    knobs = dict(verified.get('render_recipe') or {})
    knobs['recipe_id'] = recipe_id
    knobs['declared_recipe_id'] = verified['recipe_id']
    out = {key: value for key, value in verified.items() if key not in ('digest', 'provider_request')}
    out.update({'provider_request': frozen.seal_request(inner), 'recipe_id': recipe_id, 'resolved_recipe': recipe, 'render_recipe': knobs, 'recipe_change': canonical, 'changed_from': {'recipe_id': verified['recipe_id'], 'digest': verified['digest']}, 'test_purpose': 'recipe_lab'})
    return frozen.seal_request(out)
