from __future__ import annotations
import copy
import functools
import hashlib
import json
import pathlib
import string
from .pack_contracts import PackContractError
PROFILE = pathlib.Path(__file__).resolve().parent / 'legacy-authoring-v1.json'

@functools.lru_cache(maxsize=1)
def _legacy() -> dict:
    return json.loads(PROFILE.read_text(encoding='utf-8'))

def profile_identity() -> dict:
    return {'id': 'legacy-authoring-v1', 'digest': hashlib.sha256(PROFILE.read_bytes()).hexdigest()}

def validate(value: object) -> None:
    if not isinstance(value, dict) or value.get('schema_version') != 1:
        raise PackContractError('invalid_authoring', 'authoring', 'requires schema_version 1')
    unknown = set(value) - {'schema_version', 'roster', 'local_draft', 'frame_spec'}
    if unknown:
        raise PackContractError('invalid_authoring', 'authoring', f'unknown keys {sorted(unknown)}')
    if 'frame_spec' in value:
        spec = value['frame_spec']
        keys = {'schema_version', 'image_prompt', 'scene_beats'}
        if not isinstance(spec, dict) or set(spec) != keys or type(spec.get('schema_version')) is not int or (spec['schema_version'] != 1) or any((not isinstance(spec.get(k), str) or not spec[k].strip() or len(spec[k]) > 20000 for k in ('image_prompt', 'scene_beats'))):
            raise PackContractError('invalid_authoring', 'authoring.frame_spec', 'requires version 1 and nonempty image_prompt/scene_beats text')
    for block in ('roster', 'local_draft'):
        candidate = value.get(block)
        if candidate is None:
            continue
        reference = _legacy()[block]
        if not isinstance(candidate, dict) or set(candidate) != set(reference):
            raise PackContractError('invalid_authoring', f'authoring.{block}', f'requires keys {sorted(reference)}')
        if block == 'local_draft' and candidate.get('compiler') != 'legacy-editorial-v1':
            raise PackContractError('unsupported_capability', 'authoring.local_draft.compiler', 'supported adapter: legacy-editorial-v1')
        _same_shape(candidate, reference, f'authoring.{block}')

MAY_BE_EMPTY = {'authoring.roster.pinned'}
HEADLINE_SEGMENTS = 'authoring.roster.headline_segments'
SEGMENT_FIELDS = {'keys': list, 'prefix': str, 'suffix': str, 'lower': bool}

def _headline_segments(value, path):
    if not isinstance(value, list) or not value:
        raise PackContractError('invalid_authoring', path, 'requires a nonempty array')
    for i, segment in enumerate(value):
        here = f'{path}.{i}'
        if not isinstance(segment, dict) or 'keys' not in segment or set(segment) - set(SEGMENT_FIELDS):
            raise PackContractError('invalid_authoring', here, 'allows keys, prefix, suffix and lower, and requires keys')
        for field, kind in SEGMENT_FIELDS.items():
            if field in segment and type(segment[field]) is not kind:
                raise PackContractError('invalid_authoring', f'{here}.{field}', f'requires {kind.__name__}')
        if not segment['keys'] or not all(isinstance(key, str) and key for key in segment['keys']):
            raise PackContractError('invalid_authoring', f'{here}.keys', 'requires axis names')

def _same_shape(value, reference, path):
    if path == HEADLINE_SEGMENTS:
        _headline_segments(value, path)
        return
    if isinstance(reference, dict):
        if not isinstance(value, dict) or set(value) != set(reference):
            raise PackContractError('invalid_authoring', path, 'object keys differ from the adapter contract')
        for key in reference:
            _same_shape(value[key], reference[key], f'{path}.{key}')
    elif isinstance(reference, list):
        if not isinstance(value, list) or (not value and path not in MAY_BE_EMPTY):
            raise PackContractError('invalid_authoring', path, 'requires a nonempty array')
        if path.endswith(('stages', 'wardrobe_states', 'duo_beats', 'rulebook')) and len(value) != len(reference):
            raise PackContractError('invalid_authoring', path, f'requires {len(reference)} entries')
        for i, item in enumerate(value):
            _same_shape(item, reference[min(i, len(reference) - 1)], f'{path}.{i}')
    elif type(value) is not type(reference):
        raise PackContractError('invalid_authoring', path, f'requires {type(reference).__name__}')
    elif isinstance(value, str):
        if len(value) > 20000:
            raise PackContractError('invalid_authoring', path, 'text exceeds 20000 characters')
        try:
            expected = {f for _, f, _, _ in string.Formatter().parse(reference) if f is not None}
            fields = list(string.Formatter().parse(value))
        except ValueError as exc:
            raise PackContractError('invalid_authoring', path, 'malformed template braces') from exc
        if any((f is not None and (f not in expected or spec or conversion) for _, f, spec, conversion in fields)):
            raise PackContractError('invalid_authoring', path, f'allowed template fields: {sorted(expected)}')

def for_config(config: dict) -> dict:
    if 'authoring' in config:
        return copy.deepcopy(config['authoring'])
    if config.get('schema_version', 1) == 1 or config.get('package', {}).get('authoring_profile') == 'legacy-authoring-v1':
        return copy.deepcopy(_legacy())
    return {'schema_version': 1}
