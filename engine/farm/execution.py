from __future__ import annotations
import hashlib
import json
import re
from typing import Any
SPEC_VERSION = 1
RECEIPT_VERSION = 1

class ReferenceRefused(ValueError):
    pass

class ArmRefused(ValueError):
    pass
REFERENCE_SUFFIXES = ('.jpg', '.jpeg')
_REFERENCE_FIELDS_BY_SOURCE = {'cast_face': ('source', 'card_id', 'card_prompt_sha256', 'render_id', 'frame', 'sha256', 'name'), 'set_anchor': ('source', 'image_id', 'render_id', 'frame', 'sha256', 'name'), 'cast_donor': ('source', 'card_id', 'source_card_id', 'source_frame', 'frame', 'sha256', 'name', 'face_in_crop')}
_REFERENCE_DIGEST_FIELDS = ('card_prompt_sha256', 'sha256', 'name')
_REFERENCE_BOOL_FIELDS = ('face_in_crop',)
_SHA256 = re.compile('^[0-9a-f]{64}$')
REFERENCE_FOLDER_BY_SOURCE = {'cast_face': 'renders', 'set_anchor': 'renders', 'cast_donor': 'donors'}

def reference_folder(source: str) -> str:
    folder = REFERENCE_FOLDER_BY_SOURCE.get(source) if isinstance(source, str) else None
    if folder is None:
        raise ReferenceRefused(f"the reference picture's source {source!r} is not one this farm knows")
    return folder

def reference_name(sha256: str, frame: str) -> str:
    if not isinstance(sha256, str) or not _SHA256.match(sha256):
        raise ReferenceRefused("the reference picture's digest is not a sha256")
    suffix = '.' + str(frame or '').rsplit('.', 1)[-1].lower() if '.' in str(frame or '') else ''
    if suffix not in REFERENCE_SUFFIXES:
        raise ReferenceRefused(f'the reference must be the stored display copy (a stripped JPEG); {str(frame)!r} is not one')
    return f'ref_{sha256[:32]}{suffix}'

def verified_reference(ref: Any) -> dict:
    if not isinstance(ref, dict):
        raise ReferenceRefused("the reference picture's record is missing")
    source = ref.get('source')
    fields = _REFERENCE_FIELDS_BY_SOURCE.get(source) if isinstance(source, str) else None
    if fields is None:
        raise ReferenceRefused(f"the reference picture's source {source!r} is not one this farm knows")
    unknown = sorted((str(k) for k in set(ref) - set(fields)))
    missing = [k for k in fields if k not in ref]
    if unknown or missing:
        raise ReferenceRefused(f"the reference picture's record is malformed (unknown: {unknown}, missing: {missing})")
    for key in fields:
        if key in _REFERENCE_DIGEST_FIELDS:
            continue
        if key in _REFERENCE_BOOL_FIELDS:
            if not isinstance(ref[key], bool):
                raise ReferenceRefused(f"the reference picture's {key} must be true or false")
            continue
        if not isinstance(ref[key], str) or not ref[key].strip() or '\x00' in ref[key]:
            raise ReferenceRefused(f"the reference picture's {key} is empty")
    if 'card_prompt_sha256' in fields and (not (isinstance(ref['card_prompt_sha256'], str) and _SHA256.match(ref['card_prompt_sha256']))):
        raise ReferenceRefused("the reference picture's card digest is not a sha256")
    name = reference_name(ref['sha256'], ref['frame'])
    if ref['name'] != name:
        raise ReferenceRefused("the reference picture's name does not match its digest, so the specification cannot be trusted for it")
    if source == 'cast_donor':
        folder = reference_folder(source)
        frame = ref['frame']
        if not frame.startswith(folder + '/') or '/' in frame[len(folder) + 1:] or '..' in frame:
            raise ReferenceRefused(f"the reference picture's file must be a bare name in the catalogue's {folder} folder")
    return {k: ref[k] for k in fields}

def reference_of_spec(spec: dict) -> dict | None:
    from engine.rendering.recipes import declares_face_edit, reference_source
    recipe = spec.get('resolved_recipe') if isinstance(spec.get('resolved_recipe'), dict) else {}
    declared = reference_source(recipe)
    raw = spec.get('reference')
    if raw is None:
        if declared:
            raise ReferenceRefused(f"this specification's recipe takes its reference from {declared!r} and no picture was frozen into it")
        return None
    if not declared:
        raise ReferenceRefused('this specification froze a reference picture for a recipe that takes none')
    ref = verified_reference(raw)
    if declared != ref['source']:
        raise ReferenceRefused("the frozen reference's source disagrees with the recipe's")
    if (recipe.get('reference') or {}).get('image') != ref['name']:
        raise ReferenceRefused("the recipe's reference image is not the frozen picture")
    if declares_face_edit(recipe):
        if 'face_in_crop' not in ref or recipe['face_edit'].get('face_in_crop') is not ref['face_in_crop']:
            raise ReferenceRefused("the recipe's face stage disagrees with the frozen record about whether the crop holds a face")
    request = spec.get('provider_request') or spec
    workflow = request.get('workflow')
    if isinstance(workflow, dict):
        loaded = [(n.get('inputs') or {}).get('image') for n in workflow.values() if isinstance(n, dict) and n.get('class_type') == 'LoadImage']
        if loaded != [ref['name']]:
            raise ReferenceRefused('the workflow loads a picture other than the frozen reference')
    return ref

def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)

def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()

def read_json(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value or '{}')
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}

def prepare_spec(prompt: str, negative: str, recipe_id: str, seed: int, width: int, height: int, *, execution_spec: dict | None=None, strict: bool=False, package: dict | None=None, reference: dict | None=None, recipe: dict | None=None) -> dict:
    if execution_spec and reference is not None:
        raise ReferenceRefused('a frozen specification carries its own reference picture')
    if execution_spec:
        spec = json.loads(canonical(execution_spec))
        if spec.get('schema_version') != SPEC_VERSION:
            raise ValueError('Unsupported render specification schema')
        expected = (prompt, negative or '', recipe_id, int(seed), int(width), int(height))
        actual = tuple((spec.get(k) for k in ('prompt', 'negative', 'recipe_id', 'seed', 'width', 'height')))
        if expected != actual or not isinstance(spec.get('resolved_recipe'), dict):
            raise ValueError('Render specification disagrees with ticket inputs')
        claimed = spec.pop('digest', None)
        if claimed != digest(spec):
            raise ValueError('Render specification digest mismatch')
        spec['digest'] = claimed
        request = spec.get('provider_request') or spec
        if spec.get('provider', 'comfy') != 'comfy' or request.get('provider', 'comfy') != 'comfy':
            raise ValueError('Farm cannot execute this frozen provider; restore its application render owner')
        if request is not spec:
            inner = dict(request)
            inner_hash = inner.pop('digest', None)
            if inner_hash != digest(inner) or tuple((request.get(k) for k in ('prompt', 'negative', 'recipe_id', 'seed', 'width', 'height'))) != expected:
                raise ValueError('Frozen provider request disagrees with farm ticket inputs')
        if request.get('workflow') is not None and (not isinstance(request['workflow'], dict) or request.get('workflow_sha256') != digest(request['workflow'])):
            raise ValueError('Frozen Comfy workflow digest mismatch')
        reference_of_spec(spec)
        return spec
    if recipe is not None:
        recipe = json.loads(canonical(recipe))
    else:
        from engine.farm.recipe_source import _recipe_for_ticket
        from engine.rendering.config import RecipeNotFound
        try:
            recipe = _recipe_for_ticket(recipe_id)
        except RecipeNotFound:
            if strict:
                raise
            return {}
    from engine.rendering.recipes import compose_prompt, declares_face_edit, reference_source
    from engine.rendering import build_workflow, __version__
    frozen_reference = None
    declared = reference_source(recipe)
    if declares_face_edit(recipe) and 'face_in_crop' in recipe['face_edit']:
        raise ReferenceRefused(f'recipe {recipe_id!r} fixes face_edit.face_in_crop itself; the enqueue step freezes it per frame')
    if reference is not None:
        if not declared:
            raise ReferenceRefused(f'recipe {recipe_id!r} takes no reference picture')
        frozen_reference = verified_reference(reference)
        if frozen_reference['source'] != declared:
            raise ReferenceRefused(f"recipe {recipe_id!r} takes its reference from {declared!r}, not {frozen_reference['source']!r}")
        recipe = json.loads(canonical(recipe))
        recipe['reference']['image'] = frozen_reference['name']
        if declares_face_edit(recipe):
            if 'face_in_crop' not in frozen_reference:
                raise ReferenceRefused(f'recipe {recipe_id!r} edits a face, and its frozen record does not say whether the crop holds one')
            recipe['face_edit']['face_in_crop'] = frozen_reference['face_in_crop']
    elif declared:
        raise ReferenceRefused(f'recipe {recipe_id!r} renders from a reference picture, and this request supplied none')
    workflow = build_workflow(prompt=prompt, negative=negative or '', recipe=recipe, seed=int(seed), width=int(width), height=int(height))
    spec = {'schema_version': SPEC_VERSION, 'engine_contract': 'render.v1', 'provider': 'comfy', 'graph_contract': __version__, 'prompt': prompt, 'negative': negative or '', 'recipe_id': recipe_id, 'seed': int(seed), 'width': int(width), 'height': int(height), 'resolved_recipe': recipe, 'package': package, 'composed_prompt': str(compose_prompt(recipe, prompt)), 'workflow': workflow, 'workflow_sha256': digest(workflow)}
    if frozen_reference is not None:
        spec['reference'] = frozen_reference
    spec['digest'] = digest(spec)
    return json.loads(canonical(spec))

def respec(spec: dict, recipe_id: str, change: Any) -> dict:
    from engine.rendering.recipe_change import apply, normalise
    from engine.rendering.recipes import compose_prompt
    from engine.rendering import build_workflow, __version__
    source = read_json(spec)
    if not source:
        raise ValueError('this frame has no frozen render specification to change')
    verified = prepare_spec(source.get('prompt'), source.get('negative') or '', source.get('recipe_id'), source.get('seed'), source.get('width'), source.get('height'), execution_spec=source)
    if not str(recipe_id or '').strip():
        raise ValueError('a changed specification needs its own recipe id')
    canonical_change = normalise(change)
    recipe = apply(verified['resolved_recipe'], canonical_change)
    out = {key: value for key, value in verified.items() if key not in ('digest', 'provider_request', 'workflow', 'workflow_sha256')}
    workflow = build_workflow(prompt=out['prompt'], negative=out['negative'], recipe=recipe, seed=int(out['seed']), width=int(out['width']), height=int(out['height']))
    knobs = dict(verified.get('render_recipe') or {})
    knobs['recipe_id'] = recipe_id
    knobs['declared_recipe_id'] = verified['recipe_id']
    out.update({'recipe_id': recipe_id, 'resolved_recipe': recipe, 'graph_contract': __version__, 'composed_prompt': str(compose_prompt(recipe, out['prompt'])), 'workflow': workflow, 'workflow_sha256': digest(workflow), 'render_recipe': knobs, 'recipe_change': canonical_change, 'changed_from': {'recipe_id': verified['recipe_id'], 'digest': verified['digest']}, 'test_purpose': 'recipe_lab'})
    out['digest'] = digest(out)
    return json.loads(canonical(out))
