from __future__ import annotations
import hashlib
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from typing import Any
from .. import errors
from ..config import REPO_ROOT

def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)

def fingerprint(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode('utf-8')).hexdigest()

def seal_request(request: dict) -> dict:
    out = json.loads(_canonical(request))
    out.pop('digest', None)
    out['digest'] = fingerprint(out)
    return out

def validate_request(request: dict, provider: str | None=None) -> dict:
    if not isinstance(request, dict) or request.get('schema_version') != 1:
        raise ValueError('Unsupported render request schema')
    if provider and request.get('provider') != provider:
        raise ValueError('Frozen render request belongs to a different provider')
    sealed = seal_request(request)
    if sealed['digest'] != request.get('digest'):
        raise ValueError('Frozen render request digest mismatch')
    return sealed

def _website():
    from engine.farm import website
    return website

def refuse_reference_recipe(recipe_id: str):
    from engine.farm.execution import ReferenceRefused
    raise ReferenceRefused(f"{recipe_id!r} renders from a reference picture, and only the render farm supplies one; the application's own render lane cannot render it")

def prepare(conn, kind: str, target_id: str, payload: dict | None, job_id: str, package: dict | None, renderer, *, owner: str | None=None) -> dict:
    from engine.farm.execution import ArmRefused, ReferenceRefused
    from .moderation import ModerationUnavailable
    try:
        return _prepare(conn, kind, target_id, payload, job_id, package, renderer, owner=owner)
    except ReferenceRefused as exc:
        raise errors.invalid(str(exc), {'code': 'reference_refused'}) from exc
    except ArmRefused as exc:
        raise errors.invalid(str(exc), {'code': 'arm_refused'}) from exc
    except ModerationUnavailable as exc:
        raise errors.invalid(str(exc), {'code': 'moderation_unavailable'}) from exc

def _prepare(conn, kind: str, target_id: str, payload: dict | None, job_id: str, package: dict | None, renderer, *, owner: str | None=None) -> dict:
    website = _website()
    out = dict(payload or {})
    if kind not in website._CLAIM_KINDS:
        return out
    if out.get('render_spec'):
        validate_request(out['render_spec'])
        return out
    return website.pin_catalog_job(conn, kind, target_id, out, job_id, package_snapshot=package)

async def render(renderer, prompt: str, negative: str, recipe: dict, seed: int, spec: dict | None=None, *, operation_id: str | None=None):
    knobs = dict(recipe or {})
    frozen = validate_request(spec) if spec else None
    if frozen and frozen.get('reference') is not None and not getattr(renderer, 'uploads_references', False):
        refuse_reference_recipe(frozen.get('recipe_id'))
    if frozen:
        prompt, negative, seed = (frozen['prompt'], frozen['negative'], frozen['seed'])
        knobs = dict(frozen.get('render_recipe') or knobs)
        request = frozen.get('provider_request')
        if request is None:
            request = seal_request({**frozen, 'provider': frozen.get('provider', 'comfy')})
        if request['provider'] == 'stub':
            if getattr(renderer, 'name', '') not in ('stub-renderer', 'stub'):
                raise ValueError('A stub snapshot cannot execute on a real provider')
        else:
            knobs['_render_spec'] = request
    if operation_id is not None:
        knobs['_render_operation_id'] = operation_id
    result = await renderer.render(prompt, negative, knobs, seed)
    receipt = getattr(result, 'execution_receipt', None)
    source_hash = hashlib.sha256(result.image_bytes).hexdigest()
    if receipt:
        receipt = {**receipt, 'spec_digest': frozen.get('digest') if frozen else None, 'package': frozen.get('package') if frozen else None, 'artifact': {'sha256': source_hash, 'bytes': len(result.image_bytes), 'role': 'source'}}
    elif frozen and frozen.get('provider') == 'stub':
        receipt = {'schema_version': 1, 'provider': 'stub', 'attempt_id': uuid.uuid4().hex, 'spec_digest': frozen['digest'], 'package': frozen.get('package'), 'composed_prompt': prompt, 'seed': seed, 'width': result.width, 'height': result.height, 'artifact': {'sha256': source_hash, 'bytes': len(result.image_bytes), 'role': 'source'}, 'finished_at': datetime.now(timezone.utc).isoformat(), 'synthetic': True, 'model_weight_hashes': None}
    return (result, {'schema_version': 1, 'receipt_available': bool(receipt), 'spec': frozen, 'receipt': receipt, 'source_artifact_sha256': source_hash, 'display_artifact': {'sha256': source_hash, 'bytes': len(result.image_bytes), 'role': 'display'}})

def execution_out(value: Any) -> dict:
    try:
        parsed = value if isinstance(value, dict) else json.loads(value or '{}')
    except (TypeError, ValueError):
        parsed = {}
    if not isinstance(parsed, dict) or not parsed:
        return {'schema_version': 1, 'receipt_available': False, 'spec': None, 'receipt': None}
    return parsed
