""""""
import copy
import hashlib
import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from engine import runtime

CORE = Path(__file__).resolve().parents[1] / 'profile.json'
SECTIONS = ('writer', 'assembly', 'prompt_rules')
_THEME = ContextVar('compiler_theme', default='rpg')
_FLAGS = {'I': re.I, 'IGNORECASE': re.I, 'M': re.M, 'MULTILINE': re.M, 'S': re.S, 'DOTALL': re.S, 'X': re.X, 'VERBOSE': re.X}

@contextmanager
def using_theme(gid, kind=None):
    token = _THEME.set(gid or 'rpg')
    try:
        yield
    finally:
        _THEME.reset(token)

def _read(path):
    document = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(document, dict) or document.get('schema_version') != 1 or not isinstance(document.get('id'), str):
        raise ValueError('Unsupported compiler profile')
    return document

def overlay_paths():
    from .. import genres
    found = []
    for root in runtime().additional_packages_dirs:
        if Path(root).is_dir():
            for child in genres.installed_dirs(Path(root)):
                if (child / 'compiler.json').is_file():
                    found.append(child / 'compiler.json')
    return found

def _shape(value, path):
    if isinstance(value, (str, int, float, bool)) or value is None:
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _shape(item, f'{path}[{index}]')
        return
    if isinstance(value, dict) and set(value) == {'re', 'flags'}:
        if not isinstance(value['re'], str) or not all(flag in _FLAGS for flag in value['flags']):
            raise ValueError('Compiler pattern is malformed: ' + path)
        re.compile(value['re'])
        return
    if isinstance(value, dict) and set(value) == {'tuple'}:
        _shape(value['tuple'], path)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError('Compiler keys must be text: ' + path)
            _shape(item, f'{path}.{key}')
        return
    raise ValueError('Compiler value has an unsupported type: ' + path)

def validate_profile(document):
    if (not isinstance(document, dict) or document.get('schema_version') != 1
            or not isinstance(document.get('id'), str) or not document['id']):
        raise ValueError('Unsupported compiler profile')
    core = _read(CORE)
    for section in SECTIONS:
        values = document.get(section, {})
        if not isinstance(values, dict):
            raise ValueError('Compiler sections differ from the supported adapter contract')
        unknown = set(values) - set(core[section])
        if unknown:
            raise ValueError('Compiler fields differ from the supported adapter contract')
        if section == 'writer' and any(not isinstance(v, str) for v in values.values()):
            raise ValueError('Writer compiler fields must be text')
        for key, item in values.items():
            _shape(item, f'{section}.{key}')

@lru_cache(maxsize=8)
def _merged(paths):
    document = copy.deepcopy(_read(CORE))
    for path in paths:
        overlay = _read(path)
        validate_profile(overlay)
        for section in SECTIONS:
            document[section].update(copy.deepcopy(overlay.get(section, {})))
    return document

_LOADED = None

def profile():
    global _LOADED
    paths = tuple(str(p) for p in overlay_paths())
    if _LOADED is None:
        _LOADED = paths
    return _merged(paths)

def restart_needed():
    """"""
    return _LOADED is not None and tuple(str(p) for p in overlay_paths()) != _LOADED

def _decode(value):
    if isinstance(value, dict) and set(value) == {'re', 'flags'}:
        flags = 0
        for flag in value['flags']:
            flags |= _FLAGS[flag]
        return re.compile(value['re'], flags)
    if isinstance(value, dict) and set(value) == {'tuple'}:
        return tuple(_decode(item) for item in value['tuple'])
    if isinstance(value, list):
        return [_decode(item) for item in value]
    if isinstance(value, dict):
        return {key: _decode(item) for key, item in value.items()}
    return value

def writer_text(key):
    text = profile()['writer'][key]
    if not isinstance(text, str):
        raise TypeError(f'Compiler text {key!r} must be a string')
    return text

def value(section, key):
    return _decode(copy.deepcopy(profile()[section][key]))

def identity():
    document = profile()
    raw = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return {'id': document['id'], 'sha256': hashlib.sha256(raw).hexdigest()}
