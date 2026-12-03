from __future__ import annotations
import copy
import hashlib
import json
import math
import re
import string
from typing import Any
ENGINE_CONTRACT = 1
SCHEMA_VERSIONS = (1, 2)
ATTRIBUTE_KINDS = ('card', 'outfit', 'scene')
ATTRIBUTE_TYPES = ('string', 'number', 'integer', 'boolean', 'string[]')
_PRERELEASE = '(?:0|[1-9]\\d*|\\d*[A-Za-z-][0-9A-Za-z-]*)'
_SEMVER = re.compile(f'^(0|[1-9]\\d*)\\.(0|[1-9]\\d*)\\.(0|[1-9]\\d*)(?:-{_PRERELEASE}(?:\\.{_PRERELEASE})*)?(?:\\+[0-9A-Za-z-]+(?:\\.[0-9A-Za-z-]+)*)?$')
_ATTRIBUTE_KEY = re.compile('^[a-z][a-z0-9_]{0,63}$')
_CAPABILITIES = {'planning', 'images', 'motion', 'conditions', 'emotion', 'face_accessory', 'wardrobe_state', 'extended_framing', 'headless_crops', 'writer_kinds'}
_DEFINITION_KEYS = {'type', 'label', 'enum', 'required', 'default', 'minimum', 'maximum', 'max_length', 'prompt', 'order', 'writer_fills'}

class PackContractError(ValueError):

    def __init__(self, code: str, path: str, message: str):
        self.code, self.path = (code, path)
        super().__init__(f'{path}: {message} [{code}]')

class UnsupportedCapability(PackContractError, KeyError):
    pass

def _error(path: str, message: str, code: str='invalid_package') -> None:
    raise PackContractError(code, path, message)

def _closed(value: object, keys: set[str], path: str) -> dict:
    if not isinstance(value, dict):
        _error(path, 'must be an object')
    unknown = set(value) - keys
    if unknown:
        _error(path, f'unknown keys {sorted(unknown)}')
    return value

def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')

def validate_config(config: dict, writer_kinds: set[str]) -> None:
    try:
        canonical_bytes(config)
    except (ValueError, TypeError) as exc:
        _error('config', f'must be finite JSON data: {exc}', 'invalid_json')
    version = config.get('schema_version', 1)
    if type(version) is not int or version not in SCHEMA_VERSIONS:
        _error('schema_version', f'supported versions are {list(SCHEMA_VERSIONS)}', 'unsupported_schema')
    for key in ('package', 'capabilities', 'attributes'):
        if version == 2 and key not in config:
            _error(key, 'is required by schema 2')
    if 'package' in config:
        package = _closed(config['package'], {'version', 'engine_contract', 'taxonomy_version', 'defaults_profile', 'authoring_profile'}, 'package')
        for field in ('version', 'taxonomy_version'):
            value = package.get(field)
            if not isinstance(value, str) or not _SEMVER.fullmatch(value):
                _error(f'package.{field}', 'must be a semantic version such as 1.0.0')
        if type(package.get('engine_contract')) is not int or package['engine_contract'] != ENGINE_CONTRACT:
            _error('package.engine_contract', f'this engine supports {ENGINE_CONTRACT}', 'incompatible_engine')
        if 'defaults_profile' in package and package['defaults_profile'] != 'legacy-v1':
            _error('package.defaults_profile', 'this engine supports the legacy-v1 compatibility profile', 'unsupported_profile')
        if 'authoring_profile' in package and package['authoring_profile'] != 'legacy-authoring-v1':
            _error('package.authoring_profile', 'this engine supports the legacy-authoring-v1 authoring profile', 'unsupported_profile')
    if 'capabilities' in config:
        cap = _closed(config['capabilities'], _CAPABILITIES, 'capabilities')
        for field in ('planning', 'images', 'motion', 'conditions'):
            if type(cap.get(field)) is not bool:
                _error(f'capabilities.{field}', 'must be a boolean')
        if 'emotion' in cap and type(cap['emotion']) is not bool:
            _error('capabilities.emotion', 'must be a boolean')
        if 'face_accessory' in cap and type(cap['face_accessory']) is not bool:
            _error('capabilities.face_accessory', 'must be a boolean')
        if 'wardrobe_state' in cap and type(cap['wardrobe_state']) is not bool:
            _error('capabilities.wardrobe_state', 'must be a boolean')
        if 'extended_framing' in cap and type(cap['extended_framing']) is not bool:
            _error('capabilities.extended_framing', 'must be a boolean')
        if 'headless_crops' in cap and type(cap['headless_crops']) is not bool:
            _error('capabilities.headless_crops', 'must be a boolean')
        kinds = cap.get('writer_kinds')
        if not isinstance(kinds, list) or any((not isinstance(k, str) for k in kinds)) or len(set(kinds)) != len(kinds):
            _error('capabilities.writer_kinds', 'must be a list of unique writer kind names')
        if set(kinds) - writer_kinds:
            _error('capabilities.writer_kinds', f'unknown writer kinds {sorted(set(kinds) - writer_kinds)}', 'unsupported_capability')
        if cap['motion'] and 'motion_prompt' not in kinds:
            _error('capabilities.motion', 'requires the motion_prompt writer kind')
        if cap['planning'] and 'scene_beats' not in kinds:
            _error('capabilities.planning', 'requires the scene_beats writer kind')
        if cap['images'] and 'image_prompt' not in kinds:
            _error('capabilities.images', 'requires the image_prompt writer kind')
        if not cap['conditions'] and config.get('identity', {}).get('condition_required', True):
            _error('capabilities.conditions', 'cannot be false when identity.condition_required is true')
        if version == 2 and (not config.get('package', {}).get('defaults_profile')):
            missing = set(kinds) - set(config.get('prompts', {}))
            if missing:
                _error('prompts', f'supported writer kinds need authored bodies: {sorted(missing)}; the engine ships none', 'missing_prompt_body')
    if 'attributes' in config:
        attrs = _closed(config['attributes'], {'schema_version', 'retired', *ATTRIBUTE_KINDS}, 'attributes')
        if type(attrs.get('schema_version')) is not int or attrs['schema_version'] != 1:
            _error('attributes.schema_version', 'supported version is 1', 'unsupported_schema')
        retired = _closed(attrs.get('retired', {}), set(ATTRIBUTE_KINDS), 'attributes.retired')
        for kind, keys in retired.items():
            path = f'attributes.retired.{kind}'
            if not isinstance(keys, list) or len(set(map(str, keys))) != len(keys) or any((not isinstance(k, str) or not _ATTRIBUTE_KEY.fullmatch(k) for k in keys)):
                _error(path, 'must be a list of unique lower-case attribute keys')
            declared = attrs.get(kind, {})
            both = sorted(set(keys) & set(declared if isinstance(declared, dict) else {}))
            if both:
                _error(path, f'retires keys it still declares: {both}')
        for kind in ATTRIBUTE_KINDS:
            definitions = attrs.get(kind, {})
            if not isinstance(definitions, dict):
                _error(f'attributes.{kind}', 'must be an object')
            if len(definitions) > 100:
                _error(f'attributes.{kind}', 'at most 100 attributes may be declared')
            for key, definition in definitions.items():
                path = f'attributes.{kind}.{key}'
                if not isinstance(key, str) or not _ATTRIBUTE_KEY.fullmatch(key):
                    _error(path, 'attribute keys must be lower-case identifiers')
                _validate_definition(definition, path)

def _validate_definition(definition: object, path: str) -> None:
    d = _closed(definition, _DEFINITION_KEYS, path)
    if d.get('type') not in ATTRIBUTE_TYPES:
        _error(f'{path}.type', f'must be one of {list(ATTRIBUTE_TYPES)}')
    if not isinstance(d.get('label'), str) or not d['label'].strip():
        _error(f'{path}.label', 'must be a nonempty string')
    if 'required' in d and type(d['required']) is not bool:
        _error(f'{path}.required', 'must be a boolean')
    for field in ('order', 'max_length'):
        if field in d and (type(d[field]) is not int or d[field] < 0):
            _error(f'{path}.{field}', 'must be a nonnegative integer')
    if 'max_length' in d and d['type'] not in ('string', 'string[]'):
        _error(f'{path}.max_length', 'only applies to strings and string arrays')
    for field in ('minimum', 'maximum'):
        if field in d and (d['type'] not in ('number', 'integer') or type(d[field]) not in (int, float) or (not math.isfinite(d[field]))):
            _error(f'{path}.{field}', 'must be a finite numeric bound on a numeric attribute')
    if 'minimum' in d and 'maximum' in d and (d['minimum'] > d['maximum']):
        _error(path, 'minimum exceeds maximum')
    if 'enum' in d:
        options = d['enum']
        if d['type'] not in ('string', 'string[]') or not isinstance(options, list) or (not options) or any((not isinstance(v, str) for v in options)) or (len(set(options)) != len(options)):
            _error(f'{path}.enum', 'must contain unique string options on a string attribute')
    if 'prompt' in d:
        if not isinstance(d['prompt'], str):
            _error(f'{path}.prompt', 'must be a literal template containing {value}')
        try:
            fields = list(string.Formatter().parse(d['prompt']))
        except ValueError:
            _error(f'{path}.prompt', 'has malformed braces')
        if not any((field == 'value' for _, field, _, _ in fields)):
            _error(f'{path}.prompt', 'must contain {value}')
        if any((field is not None and (field != 'value' or spec or conversion) for _, field, spec, conversion in fields)):
            _error(f'{path}.prompt', 'only the literal {value} placeholder is supported')
    if 'default' in d:
        _validate_value(d['default'], d, f'{path}.default')
    if 'writer_fills' in d:
        if type(d['writer_fills']) is not bool:
            _error(f'{path}.writer_fills', 'must be a boolean')
        if d['writer_fills'] and (d['type'] != 'string' or not d.get('enum')):
            _error(f'{path}.writer_fills', 'applies only to a string attribute with an enum')

def writer_fill_schema(config: dict, kind: str) -> dict:
    return {key: {'label': d['label'], 'options': list(d['enum'])} for key, d in attribute_schema(config, kind).items() if d.get('writer_fills')}

def _validate_value(value: Any, d: dict, path: str) -> None:
    kind = d['type']
    good = kind == 'string' and isinstance(value, str) or (kind == 'integer' and type(value) is int) or (kind == 'number' and type(value) in (int, float) and math.isfinite(value)) or (kind == 'boolean' and type(value) is bool) or (kind == 'string[]' and isinstance(value, list) and all((isinstance(v, str) for v in value)))
    if not good:
        _error(path, f'must have type {kind}', 'invalid_attribute')
    if 'enum' in d:
        values = value if isinstance(value, list) else [value]
        if any((v not in d['enum'] for v in values)):
            _error(path, f"must use declared options {d['enum']}", 'invalid_attribute')
    for bound, wrong in (('minimum', lambda v, b: v < b), ('maximum', lambda v, b: v > b)):
        if bound in d and wrong(value, d[bound]):
            _error(path, f'violates {bound} {d[bound]}', 'invalid_attribute')
    if 'max_length' in d and len(value) > d['max_length']:
        _error(path, f"exceeds max_length {d['max_length']}", 'invalid_attribute')
    if isinstance(value, str) and len(value) > 10000:
        _error(path, 'exceeds the 10000-character attribute limit', 'invalid_attribute')
    if isinstance(value, list) and (len(value) > 100 or any((len(v) > 10000 for v in value))):
        _error(path, 'exceeds the string-array size limit', 'invalid_attribute')

def package_identity(config: dict) -> dict:
    package = config.get('package', {})
    return {'id': config['id'], 'version': package.get('version'), 'digest': hashlib.sha256(canonical_bytes(config)).hexdigest(), 'schema_version': config.get('schema_version', 1), 'engine_contract': package.get('engine_contract', ENGINE_CONTRACT), 'taxonomy_version': package.get('taxonomy_version')}

def snapshot(config: dict) -> dict:
    detached = copy.deepcopy(config)
    return {'identity': package_identity(detached), 'config': detached}

def verified_snapshot(value: object, writer_kinds: set[str]) -> dict:
    snap = _closed(value, {'identity', 'config'}, 'snapshot')
    config = snap.get('config')
    if not isinstance(config, dict) or not isinstance(config.get('id'), str):
        _error('snapshot.config', 'must be a package configuration', 'invalid_snapshot')
    validate_config(config, writer_kinds)
    if snap.get('identity') != package_identity(config):
        _error('snapshot.identity', 'does not match the recorded configuration', 'snapshot_mismatch')
    return copy.deepcopy(config)

def capabilities(config: dict, writer_kinds: set[str]) -> dict:
    if 'capabilities' in config:
        return copy.deepcopy(config['capabilities'])
    non_person = config.get('identity', {}).get('subject_class', 'person') != 'person'
    motion = not non_person or 'motion_prompt' in config.get('prompts', {})
    supported = writer_kinds if motion else writer_kinds - {'motion_prompt', 'motion_revise'}
    return {'planning': True, 'images': True, 'motion': motion, 'conditions': True, 'emotion': not non_person, 'face_accessory': False, 'wardrobe_state': False, 'extended_framing': False, 'headless_crops': False, 'writer_kinds': sorted(supported)}

def require_writer_kind(config: dict, kind: str, writer_kinds: set[str]) -> None:
    cap = capabilities(config, writer_kinds)
    disabled = kind not in cap['writer_kinds'] or (kind.startswith('motion_') and (not cap['motion'])) or (kind in ('scene_beats', 'set_plan', 'beat_remix') and (not cap['planning'])) or (kind in ('image_prompt', 'image_revise') and (not cap['images'])) or (kind.startswith('outfit_') and (not cap['conditions']))
    inherited_motion = kind.startswith('motion_') and config.get('identity', {}).get('subject_class', 'person') != 'person' and (kind not in config.get('prompts', {}))
    if disabled or inherited_motion:
        raise UnsupportedCapability('unsupported_capability', f"{config['id']}.{kind}", 'the package does not support this writer workflow')

def attribute_schema(config: dict, kind: str) -> dict:
    if kind not in ATTRIBUTE_KINDS:
        _error('entity_kind', f'must be one of {list(ATTRIBUTE_KINDS)}')
    return copy.deepcopy(config.get('attributes', {}).get(kind, {}))

def retired_attributes(config: dict, kind: str) -> frozenset[str]:
    return frozenset((config.get('attributes', {}).get('retired') or {}).get(kind) or ())

def validate_attributes(config: dict, kind: str, values: object) -> dict:
    schema = attribute_schema(config, kind)
    if not isinstance(values, dict):
        _error('attributes', 'must be an object', 'invalid_attribute')
    retired = retired_attributes(config, kind)
    values = {key: value for key, value in values.items() if key not in retired}
    unknown = set(values) - set(schema)
    if unknown:
        _error('attributes', f'undeclared keys {sorted(unknown)}', 'unknown_attribute')
    flow = config.get('flow') if isinstance(config.get('flow'), dict) else {}
    switch = flow.get('decks_switch') if isinstance(flow.get('decks_switch'), str) else ''
    out = copy.deepcopy(values)
    for key, definition in schema.items():
        if key not in out and 'default' in definition and (key != switch):
            out[key] = copy.deepcopy(definition['default'])
        if key not in out:
            if definition.get('required'):
                _error(f'attributes.{key}', 'is required', 'missing_attribute')
            continue
        _validate_value(out[key], definition, f'attributes.{key}')
    return out

def render_attributes(config: dict, kind: str, values: object) -> str:
    checked = validate_attributes(config, kind, values)
    schema = attribute_schema(config, kind)
    parts = []
    for key in sorted(checked, key=lambda k: (schema[k].get('order', 0), k)):
        template = schema[key].get('prompt')
        if template:
            value = checked[key]
            text = ', '.join(value) if isinstance(value, list) else str(value).lower() if isinstance(value, bool) else str(value)
            parts.append(template.format(value=text))
    return ' '.join(parts)
