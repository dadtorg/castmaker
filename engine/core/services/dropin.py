from __future__ import annotations
import base64
import binascii
import gzip
import zlib
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any
from .age_gate import MIN_AGE as AGE_FLOOR
from . import prompt_rules
from .pack_weights import ALLOWED_HOSTS, WEIGHT_KEYS
PREFIX = 'scai1'
MIN_INTENSITY, MAX_INTENSITY, DEFAULT_INTENSITY = (1, 4, 4)
MIN_TARGET, MAX_TARGET, DEFAULT_TARGET = (0, 64, 10)
MAX_AGE = 120
NAME_MAX, TWEAK_MAX, WARDROBE_MAX, SETTING_MAX = (200, 400, 400, 60)
MAX_CLOTH = 500
MAX_PIECES = 12
MAX_TAGS = 40
KINDS = ('dropin',)
BLOCKS = ('model', 'cloth', 'scene')
SUBJECT_FORMS = ('person', 'creature', 'object')
SHAPES = {('model',): 'model', ('cloth',): 'cloth', ('scene',): 'scene', ('model', 'cloth'): 'model+cloth', ('model', 'scene'): 'model+scene', ('cloth', 'scene'): 'cloth+scene', ('model', 'cloth', 'scene'): 'model+cloth+scene'}
SUBJECT_AND_STAGE = ('model', 'scene')
CONDITION_REQUIRED_WHY = 'This setting says its subject always carries a condition — the middle slot, which the document calls `cloth` — so a model and a scene with nothing between them is not a drop-in it can apply. Add a cloth block, or import the model on its own.'
TOP_KEYS = {'kind', 'format', 'meta', 'category', 'model', 'cloth', 'scene', 'weights'}
MODEL_KEYS = {'name', 'age', 'look', 'heritage', 'hair', 'hair_color', 'hair_length', 'hair_texture', 'hair_cut', 'hair_fringe', 'hair_worn', 'build', 'bust', 'char_class', 'gender', 'anchor', 'brief', 'tweak', 'tags', 'wardrobe', 'setting', 'soul', 'casting', 'face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose', 'face_mark', 'face_hardware', 'groom', 'subject_form', 'recipe_id', 'prompt', 'negative_prompt'}
RETIRED_MODEL_KEYS = {'mechanics'}
MODEL_TEXT = ('look', 'heritage', 'hair', 'hair_color', 'hair_length', 'hair_texture', 'hair_cut', 'hair_fringe', 'hair_worn', 'build', 'bust', 'char_class', 'gender', 'anchor', 'brief', 'face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose', 'face_mark', 'face_hardware', 'groom', 'recipe_id')
CLOTH_KEYS = {'name', 'otype', 'color', 'pattern', 'material', 'neckwear', 'legwear', 'legwear_color', 'footwear', 'footwear_heel', 'footwear_upper', 'footwear_color', 'garments', 'accessories', 'brief', 'pieces', 'prompt', 'negative_prompt'}
CLOTH_TEXT = ('otype', 'color', 'pattern', 'material', 'neckwear', 'legwear', 'legwear_color', 'footwear', 'footwear_heel', 'footwear_upper', 'footwear_color', 'garments', 'accessories', 'brief')
SCENE_KEYS = {'title', 'brief', 'direction', 'style', 'intensity', 'aspect_ratio', 'rulebook', 'progression', 'notes', 'target_count', 'recipe_id', 'locations', 'actions', 'written_setup', 'cast', 'story_beats', 'shots'}
MAX_SHOTS = 256
MAX_BEATS = 256
MAX_CAST = 16
SHOT_TEXT = ('beat', 'camera', 'brief', 'prompt', 'negative_prompt', 'prompt_hash', 'archetype', 'composure')
BEAT_TEXT = ('name', 'intent', 'composure', 'continuity')
MAX_DECK_SLOTS = 8
DECK_SLOT_RE = re.compile('^[a-z][a-z0-9_]{0,31}$')
DECK_KEY_MAX = 64
DECK_RENDER_MAX = 2000
WRITTEN_SETUP_KEYS = ('progression', 'direction')
MAX_ACTIONS = 24
SCENE_TEXT = ('brief', 'direction', 'style', 'aspect_ratio', 'rulebook', 'progression', 'notes', 'recipe_id')
for _keys in (MODEL_KEYS, CLOTH_KEYS, SCENE_KEYS):
    _keys.update({'attributes', 'package_provenance'})

def _carry_package(src: dict, dst: dict) -> dict:
    for key in ('attributes', 'package_provenance'):
        if key in src:
            dst[key] = src[key]
    return dst

@dataclass
class Repair:
    where: str
    was: Any
    now: Any
    why: str

    def __str__(self) -> str:
        if self.now is None:
            return f'{self.where}: removed — {self.why}'
        return f'{self.where}: {self.was!r} → {self.now!r} — {self.why}'

    def as_dict(self) -> dict:
        return {'where': self.where, 'was': self.was if isinstance(self.was, (str, int, float, bool, type(None))) else f'<{type(self.was).__name__}>', 'now': self.now if isinstance(self.now, (str, int, float, bool, type(None))) else f'<{type(self.now).__name__}>', 'why': self.why, 'text': str(self)}

@dataclass
class Loaded:
    doc: dict
    repairs: list[Repair] = field(default_factory=list)
    damaged: bool = False

    @property
    def kind(self) -> str:
        return str(self.doc.get('kind') or '')

    @property
    def usable(self) -> bool:
        return bool(self.doc)

    @property
    def blocks(self) -> tuple[str, ...]:
        present = []
        for name in BLOCKS:
            value = self.doc.get(name)
            if name == 'cloth':
                if value:
                    present.append(name)
            elif isinstance(value, dict) and value:
                present.append(name)
        return tuple(present)

    @property
    def shape(self) -> str:
        return SHAPES.get(self.blocks, '')

    def refusal_for(self, *, condition_required: bool) -> str | None:
        if not self.usable:
            return None
        if self.blocks == SUBJECT_AND_STAGE and condition_required:
            return CONDITION_REQUIRED_WHY
        return None

    @property
    def refusal(self) -> str | None:
        return self.refusal_for(condition_required=True)

    def summary(self) -> str:
        if not self.usable:
            return 'nothing readable in that'
        bits = [self.shape or self.kind or 'unknown']
        if self.doc.get('model'):
            bits.append(str(self.doc['model'].get('name') or 'unnamed'))
        if self.doc.get('cloth'):
            bits.append(f"{len(self.doc['cloth'])} cloth")
        if self.doc.get('scene'):
            shots = len(self.doc['scene'].get('shots') or [])
            bits.append(f'+ scene ({shots} shots)' if shots else '+ scene (the writer plans its beats)')
        if self.repairs:
            bits.append(f'{len(self.repairs)} repair(s)')
        if self.damaged:
            bits.append('DAMAGED IN TRANSIT')
        return ' · '.join(bits)

def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:8]

def write(doc: dict) -> str:
    raw = json.dumps(doc, separators=(',', ':'), sort_keys=True).encode('utf-8')
    packed = gzip.compress(raw, mtime=0)
    payload = base64.urlsafe_b64encode(packed).decode('ascii').rstrip('=')
    return f'{PREFIX}.{payload}.{_digest(raw)}'

MAX_INFLATED = 16 * 1024 * 1024

def _inflate(packed: bytes) -> bytes:
    import zlib
    inflater = zlib.decompressobj(16 + zlib.MAX_WBITS)
    raw = inflater.decompress(packed, MAX_INFLATED + 1)
    if len(raw) > MAX_INFLATED or inflater.unconsumed_tail:
        raise ValueError('drop-in payload is larger than any document this build writes')
    if not inflater.eof or inflater.unused_data:
        raise ValueError('drop-in payload is not one complete document')
    return raw

def _unwrap(text: str) -> tuple[dict, list[Repair], bool]:
    repairs: list[Repair] = []
    cleaned = re.sub('\\s+', '', text.strip())
    parts = cleaned.split('.')
    if len(parts) < 2:
        return ({}, [Repair('envelope', text[:40], None, 'not a drop-in line')], False)
    prefix, payload = (parts[0], parts[1])
    checksum = parts[2] if len(parts) > 2 else ''
    if prefix != PREFIX:
        repairs.append(Repair('envelope', prefix, PREFIX, f'made by a different build ({prefix}); read anyway'))
    try:
        packed = base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4))
        raw = _inflate(packed)
    except (binascii.Error, gzip.BadGzipFile, OSError, ValueError, zlib.error):
        return ({}, repairs + [Repair('payload', None, None, 'could not be decoded — copy the whole line again')], True)
    damaged = bool(checksum) and _digest(raw) != checksum
    if damaged:
        repairs.append(Repair('checksum', checksum, _digest(raw), 'damaged in transit — some fields may be wrong'))
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError:
        return ({}, repairs + [Repair('payload', None, None, 'decoded but is not readable')], damaged)
    if not isinstance(doc, dict):
        return ({}, repairs + [Repair('payload', type(doc).__name__, None, 'is not a drop-in document')], damaged)
    return (doc, repairs, damaged)

def _text(doc: dict, key: str, default: str, out: list[Repair], where: str, cap: int=0) -> str:
    v = doc.get(key)
    if isinstance(v, str) and v.strip():
        return _cap(v.strip(), cap, out, where, key)
    if isinstance(v, str):
        if default:
            out.append(Repair(f'{where}.{key}', v, default, 'was empty'))
        return default
    if v is None:
        if default:
            out.append(Repair(f'{where}.{key}', None, default, 'was missing'))
        return default
    coerced = str(v).strip() or default
    out.append(Repair(f'{where}.{key}', v, coerced, 'was not text'))
    return _cap(coerced, cap, out, where, key)

def _cap(value: str, cap: int, out: list[Repair], where: str, key: str) -> str:
    if not cap or len(value) <= cap:
        return value
    out.append(Repair(f'{where}.{key}', f'{len(value)} characters', f'{cap} characters', f'longer than this column holds; trimmed to {cap}'))
    return value[:cap].rstrip()

def _number(doc: dict, key: str, default, lo, hi, out: list[Repair], where: str, cast: Any=int):
    v = doc.get(key)
    if v is None:
        out.append(Repair(f'{where}.{key}', None, default, 'was missing'))
        return default
    try:
        n = cast(v)
    except (TypeError, ValueError):
        out.append(Repair(f'{where}.{key}', v, default, 'was not a number'))
        return default
    if n < lo or n > hi:
        clamped = min(max(n, lo), hi)
        out.append(Repair(f'{where}.{key}', n, clamped, f'outside {lo}–{hi}'))
        return clamped
    return n

def _drop_retired(doc: dict, retired: set[str], out: list[Repair], where: str) -> dict:
    kept = {}
    for k, v in doc.items():
        if k in retired:
            out.append(Repair(f'{where}.{k}' if where else k, v if not isinstance(v, (dict, list)) else f'<{type(v).__name__}>', None, 'retired — this build reads no such field; the rest of the document imports normally'))
        else:
            kept[k] = v
    return kept

def _drop_unknown(doc: dict, allowed: set[str], out: list[Repair], where: str) -> dict:
    kept = {}
    for k, v in doc.items():
        if k in allowed or k.startswith('_'):
            kept[k] = v
        else:
            out.append(Repair(f'{where}.{k}' if where else k, v if not isinstance(v, (dict, list)) else f'<{type(v).__name__}>', None, 'not a field this build knows; dropped'))
    return kept

def _carry_comments(src: dict, dst: dict) -> dict:
    for k, v in src.items():
        if k.startswith('_') and k not in dst:
            dst[k] = v
    return dst

def _slots(value: Any, out: list[Repair], where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        out.append(Repair(where, f'<{type(value).__name__}>', None, 'was not a slot map'))
        return {}
    kept: dict[str, dict[str, str]] = {}
    for slot, states in value.items():
        if not isinstance(states, dict):
            out.append(Repair(f'{where}.{slot}', f'<{type(states).__name__}>', None, 'was not a slot'))
            continue
        inner = {str(k): str(v) for k, v in states.items() if isinstance(v, (str, int, float))}
        if inner:
            kept[str(slot)] = inner
    return kept

def _casting_shape(value: Any, out: list[Repair], where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        out.append(Repair(where, f'<{type(value).__name__}>', None, 'was not an object'))
        return {}
    kept: dict[str, Any] = {}
    for key, item in value.items():
        if key in ('lane', 'mark', 'brief_sha') and isinstance(item, str):
            kept[key] = item
        elif key == 'face_hand' and isinstance(item, dict):
            kept[key] = {str(k): v for k, v in item.items() if isinstance(v, str)}
        elif key == 'accents' and isinstance(item, list):
            kept[key] = [str(k) for k in item if isinstance(k, str)]
        elif key == 'accent_variant' and isinstance(item, dict):
            kept[key] = {str(k): v for k, v in item.items() if isinstance(v, int) and (not isinstance(v, bool))}
        elif not key.startswith('_'):
            out.append(Repair(f'{where}.{key}', item if not isinstance(item, (dict, list)) else f'<{type(item).__name__}>', None, 'not part of a casting deal; dropped'))
    return kept

def _tags(value: Any, out: list[Repair], where: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        out.append(Repair(f'{where}.tags', f'<{type(value).__name__}>', [], 'was not a list'))
        return []
    kept = []
    for tag in value[:MAX_TAGS]:
        text = str(tag).strip()
        if text:
            kept.append(text)
    if len(value) > MAX_TAGS:
        out.append(Repair(f'{where}.tags', len(value), MAX_TAGS, 'more tags than a card carries'))
    return kept

def _slugs(value: Any, out: list[Repair], where: str, key: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        out.append(Repair(f'{where}.{key}', f'<{type(value).__name__}>', [], 'was not a list'))
        return []
    kept = [text for text in (str(v).strip() for v in value[:MAX_ACTIONS]) if text]
    if len(value) > MAX_ACTIONS:
        out.append(Repair(f'{where}.{key}', len(value), MAX_ACTIONS, 'more actions than a set declares'))
    return kept

def _deck_draws(value: Any, out: list[Repair], where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        out.append(Repair(f'{where}.deck_draws', f'<{type(value).__name__}>', None, 'was not an object; the shot keeps no deck text'))
        return {}
    kept: dict[str, dict] = {}
    for slot, entry in value.items():
        spot = f'{where}.deck_draws.{slot}'
        if len(kept) >= MAX_DECK_SLOTS:
            out.append(Repair(spot, '…', None, f'beyond the {MAX_DECK_SLOTS} slots a frame carries'))
            break
        if not isinstance(slot, str) or not DECK_SLOT_RE.match(slot):
            out.append(Repair(spot, str(slot)[:40], None, 'is not a slot name'))
            continue
        if not isinstance(entry, dict):
            out.append(Repair(spot, f'<{type(entry).__name__}>', None, 'was not an object'))
            continue
        key, version, render = (entry.get('key'), entry.get('version'), entry.get('render'))
        if not isinstance(key, str) or not key.strip() or len(key) > DECK_KEY_MAX or (type(version) is not int) or (version < 1) or (not isinstance(render, str)) or (not render.strip()):
            out.append(Repair(spot, '<entry>', None, 'needs a text key, a positive integer version and the render text; the shot keeps no deck text for this slot'))
            continue
        kept[slot] = {'key': key.strip(), 'version': version, 'render': _cap(render.strip(), DECK_RENDER_MAX, out, spot, 'render')}
    return kept

def _key(value: Any, fallback: str, taken: set[str]) -> str:
    text = str(value).strip() if isinstance(value, (str, int)) else ''
    if not text or text in taken:
        text = fallback
        n = 0
        while text in taken:
            n += 1
            text = f'{fallback}.{n}'
    taken.add(text)
    return text

def _list_of_dicts(value: Any, cap: int, out: list[Repair], where: str, what: str) -> list[dict]:
    if value is None:
        return []
    if not isinstance(value, list):
        out.append(Repair(where, f'<{type(value).__name__}>', [], 'was not a list'))
        return []
    if len(value) > cap:
        out.append(Repair(where, len(value), cap, f'more {what} than a set carries'))
    kept = []
    for j, item in enumerate(value[:cap]):
        if isinstance(item, dict):
            kept.append(item)
        else:
            out.append(Repair(f'{where}[{j}]', f'<{type(item).__name__}>', None, f'is not {what[:-1]}'))
    return kept

def _int(value: Any, lo: int, hi: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return lo
    return max(lo, min(hi, number))

def _written_setup(value: Any, carried: dict, out: list[Repair], where: str) -> dict:
    if value is None:
        return {}
    if not isinstance(value, dict):
        out.append(Repair(f'{where}.written_setup', f'<{type(value).__name__}>', None, 'was not a record of what the writer produced'))
        return {}
    kept: dict[str, str] = {}
    for key, text in value.items():
        name = str(key)
        if name not in WRITTEN_SETUP_KEYS:
            out.append(Repair(f'{where}.written_setup.{name}', name, None, 'is not a field the writer records'))
            continue
        if not str(carried.get(name) or '').strip():
            out.append(Repair(f'{where}.written_setup.{name}', name, None, 'records a field this document does not carry'))
            continue
        kept[name] = str(text)
    return kept

def _repair_model(m: Any, out: list[Repair]) -> dict:
    where = 'model'
    if not isinstance(m, dict):
        out.append(Repair(where, f'<{type(m).__name__}>', None, 'is not a model'))
        return {}
    m = _drop_retired(m, RETIRED_MODEL_KEYS, out, where)
    m = _drop_unknown(m, MODEL_KEYS, out, where)
    form = str(m.get('subject_form') or '').strip().lower()
    if form not in SUBJECT_FORMS:
        if m.get('subject_form') is not None:
            out.append(Repair(f'{where}.subject_form', m.get('subject_form'), 'person', 'was not person, creature or object'))
        form = 'person'
    fixed: dict[str, Any] = {'subject_form': form, 'name': _text(m, 'name', '', out, where, cap=NAME_MAX), 'tweak': _text(m, 'tweak', '', out, where, cap=TWEAK_MAX), 'wardrobe': _text(m, 'wardrobe', '', out, where, cap=WARDROBE_MAX), 'setting': _text(m, 'setting', '', out, where, cap=SETTING_MAX).lower(), 'tags': _tags(m.get('tags'), out, where), 'soul': _slots(m.get('soul'), out, f'{where}.soul'), 'casting': _casting_shape(m.get('casting'), out, f'{where}.casting'), 'prompt': _text(m, 'prompt', '', out, where), 'negative_prompt': _text(m, 'negative_prompt', '', out, where)}
    for key in MODEL_TEXT:
        fixed[key] = _text(m, key, '', out, where)
    if form == 'person':
        age = m.get('age')
        stated = age if isinstance(age, (int, float)) and (not isinstance(age, bool)) else None
        if stated is not None and AGE_FLOOR <= int(stated) <= MAX_AGE and (stated == int(stated)):
            fixed['age'] = int(stated)
        else:
            out.append(Repair(f'{where}.age', age, None, f'no age at or above {AGE_FLOOR} was stated — left unset, so this card cannot render until you set one'))
    elif m.get('age') is not None:
        out.append(Repair(f'{where}.age', m.get('age'), None, f'a {form} has no age; removed'))
    return _carry_comments(m, _carry_package(m, fixed))

def _repair_cloth(c: Any, i: int, out: list[Repair]) -> dict | None:
    where = f'cloth[{i}]'
    if not isinstance(c, dict):
        out.append(Repair(where, f'<{type(c).__name__}>', None, 'is not an outfit'))
        return None
    c = _drop_unknown(c, CLOTH_KEYS, out, where)
    fixed: dict[str, Any] = {'name': _text(c, 'name', '', out, where, cap=NAME_MAX), 'prompt': _text(c, 'prompt', '', out, where), 'negative_prompt': _text(c, 'negative_prompt', '', out, where), 'pieces': []}
    for key in CLOTH_TEXT:
        fixed[key] = _text(c, key, '', out, where)
    raw_pieces = c.get('pieces')
    if raw_pieces is not None and (not isinstance(raw_pieces, list)):
        out.append(Repair(f'{where}.pieces', f'<{type(raw_pieces).__name__}>', [], 'was not a list'))
        raw_pieces = []
    for j, piece in enumerate(raw_pieces or []):
        spot = f'{where}.pieces[{j}]'
        if len(fixed['pieces']) >= MAX_PIECES:
            out.append(Repair(spot, '…', None, f'beyond the {MAX_PIECES} pieces a look carries'))
            break
        if not isinstance(piece, dict) or not str(piece.get('garment') or '').strip():
            out.append(Repair(spot, piece if not isinstance(piece, dict) else '<dict>', None, 'names no garment'))
            continue
        entry = {'garment': str(piece['garment']).strip(), 'color': str(piece.get('color') or piece.get('colour') or '').strip()}
        stated = piece.get('material')
        if isinstance(stated, str) and stated.strip():
            if len(stated.strip()) <= prompt_rules.PIECE_MATERIAL_MAX:
                entry['material'] = stated.strip()
            else:
                out.append(Repair(f'{spot}.material', stated[:40], None, f'is longer than {prompt_rules.PIECE_MATERIAL_MAX} characters'))
        elif stated is not None and (not (isinstance(stated, str) and (not stated.strip()))):
            out.append(Repair(f'{spot}.material', f'<{type(stated).__name__}>' if not isinstance(stated, str) else stated, None, 'is not a material name'))
        fixed['pieces'].append(entry)
    return _carry_comments(c, _carry_package(c, fixed))

def _repair_scene(s: Any, out: list[Repair]) -> dict:
    where = 'scene'
    if not isinstance(s, dict):
        out.append(Repair(where, f'<{type(s).__name__}>', None, 'is not a scene'))
        return {}
    s = _drop_unknown(s, SCENE_KEYS, out, where)
    fixed: dict[str, Any] = {'title': _text(s, 'title', 'Untitled Set', out, where, cap=NAME_MAX), 'intensity': _number(s, 'intensity', DEFAULT_INTENSITY, MIN_INTENSITY, MAX_INTENSITY, out, where), 'target_count': _number(s, 'target_count', DEFAULT_TARGET, MIN_TARGET, MAX_TARGET, out, where), 'locations': []}
    for key in SCENE_TEXT:
        fixed[key] = _text(s, key, '', out, where)
    fixed['actions'] = _slugs(s.get('actions'), out, where, 'actions')
    fixed['written_setup'] = _written_setup(s.get('written_setup'), fixed, out, where)
    if not fixed['brief'] and (not fixed['direction']):
        out.append(Repair(f'{where}.brief', s.get('brief'), None, 'names nothing to shoot — the writer will have no brief to plan beats from'))
    raw = s.get('locations')
    if raw is not None and (not isinstance(raw, list)):
        out.append(Repair(f'{where}.locations', f'<{type(raw).__name__}>', [], 'was not a list'))
        raw = []
    room_keys: set[str] = set()
    for j, loc in enumerate(raw or []):
        spot = f'{where}.locations[{j}]'
        if not isinstance(loc, dict):
            out.append(Repair(spot, f'<{type(loc).__name__}>', None, 'is not a location'))
            continue
        name = str(loc.get('name') or '').strip()
        description = str(loc.get('description') or '').strip()
        if not name and (not description):
            out.append(Repair(spot, '<empty>', None, 'names no place'))
            continue
        fixed['locations'].append({'key': _key(loc.get('key'), f'L{j}', room_keys), 'name': name, 'description': description})
    fixed['cast'] = []
    for j, member in enumerate(_list_of_dicts(s.get('cast'), MAX_CAST, out, f'{where}.cast', 'members')):
        cloth = member.get('cloth')
        fixed['cast'].append({'name': str(member.get('name') or '').strip(), 'carried': member.get('carried') is True, 'cloth': cloth if isinstance(cloth, int) and (not isinstance(cloth, bool)) and (cloth >= 0) else None})
    beat_keys: set[str] = set()
    fixed['story_beats'] = []
    for j, beat in enumerate(_list_of_dicts(s.get('story_beats'), MAX_BEATS, out, f'{where}.story_beats', 'beats')):
        row = {'key': _key(beat.get('key'), f'B{j}', beat_keys)}
        for key in BEAT_TEXT:
            row[key] = _text(beat, key, '', out, f'{where}.story_beats[{j}]')
        fixed['story_beats'].append(row)
    rooms = {room['key'] for room in fixed['locations']}
    fixed['shots'] = []
    for j, shot in enumerate(_list_of_dicts(s.get('shots'), MAX_SHOTS, out, f'{where}.shots', 'shots')):
        spot = f'{where}.shots[{j}]'
        row: dict[str, Any] = {key: _text(shot, key, '', out, spot) for key in SHOT_TEXT}
        row['freedom'] = _int(shot.get('freedom'), 0, 10)
        row['rung'] = _int(shot.get('rung'), 0, 99)
        row['actions'] = _slugs(shot.get('actions'), out, spot, 'actions')
        row['deck_draws'] = _deck_draws(shot.get('deck_draws'), out, spot)
        label = shot.get('label')
        row['label'] = str(label).strip() if isinstance(label, str) and label.strip() else None
        for ref, known in (('location', rooms), ('story_beat', beat_keys)):
            value = shot.get(ref)
            value = str(value).strip() if isinstance(value, (str, int)) and str(value).strip() else None
            if value is not None and value not in known:
                out.append(Repair(f'{spot}.{ref}', value, None, 'names nothing this document carries; the shot keeps no reference'))
                value = None
            row[ref] = value
        fixed['shots'].append(row)
    return _carry_comments(s, _carry_package(s, fixed))

def _repair_weight_source(m: Any, i: int, out: list[Repair]) -> dict | None:
    where = f'weights[{i}]'
    if not isinstance(m, dict):
        out.append(Repair(where, f'<{type(m).__name__}>', None, 'is not a weights entry'))
        return None
    m = _drop_unknown(m, WEIGHT_KEYS, out, where)
    source = str(m.get('source') or '').strip().lower()
    if source not in ALLOWED_HOSTS:
        out.append(Repair(f'{where}.source', m.get('source'), None, f"only {' and '.join(ALLOWED_HOSTS)} are fetched; entry dropped"))
        return None
    entry: dict[str, Any] = {'source': source, 'dest': _text(m, 'dest', 'models/loras', out, where)}
    for k in ('model_id', 'version_id', 'bytes'):
        if m.get(k) is not None:
            entry[k] = _number(m, k, 0, 0, 2 ** 63, out, where)
    for k in ('repo', 'revision', 'file', 'sha256', 'token_env'):
        if m.get(k) is not None:
            entry[k] = _text(m, k, '', out, where)
    lic = m.get('licence') or m.get('license')
    if isinstance(lic, dict):
        entry['licence'] = lic
    return _carry_comments(m, entry)

def read(text: str) -> Loaded:
    if not text or not text.strip():
        return Loaded({}, [Repair('input', None, None, 'was empty')])
    stripped = text.strip()
    if stripped.startswith('{'):
        try:
            doc = json.loads(stripped)
            repairs: list[Repair] = []
            damaged = False
        except json.JSONDecodeError as exc:
            return Loaded({}, [Repair('input', None, None, f'is not readable JSON — {exc.msg} at line {exc.lineno}')])
        if not isinstance(doc, dict):
            return Loaded({}, [Repair('input', type(doc).__name__, None, 'is not a drop-in document')])
    else:
        doc, repairs, damaged = _unwrap(stripped)
        if not doc:
            return Loaded({}, repairs, damaged)
    kind = str(doc.get('kind') or '').strip().lower()
    if kind not in KINDS:
        if any((doc.get(b) for b in BLOCKS)):
            repairs.append(Repair('kind', doc.get('kind'), KINDS[0], 'was missing or unknown; inferred from its blocks'))
        else:
            repairs.append(Repair('kind', doc.get('kind'), None, 'is not a kind this build knows, and carries no model, cloth or scene'))
            return Loaded({}, repairs, damaged)
    doc = _drop_unknown(doc, TOP_KEYS, repairs, '')
    fixed: dict[str, Any] = {'kind': KINDS[0], 'format': 1, 'meta': doc.get('meta') if isinstance(doc.get('meta'), dict) else {}}
    category = str(doc.get('category') or '').strip().lower()
    if category:
        fixed['category'] = category
    if doc.get('model') is not None:
        model = _repair_model(doc.get('model'), repairs)
        if model:
            fixed['model'] = model
    raw_cloth = doc.get('cloth')
    if raw_cloth is not None and (not isinstance(raw_cloth, list)):
        if isinstance(raw_cloth, dict):
            repairs.append(Repair('cloth', '<dict>', '<list>', 'was one outfit, not a list'))
            raw_cloth = [raw_cloth]
        else:
            repairs.append(Repair('cloth', f'<{type(raw_cloth).__name__}>', [], 'was not a list of outfits'))
            raw_cloth = []
    cloth: list[dict] = []
    for i, entry in enumerate(raw_cloth or []):
        if len(cloth) >= MAX_CLOTH:
            repairs.append(Repair(f'cloth[{i}]', '…', None, f'beyond the {MAX_CLOTH} outfits one import carries'))
            break
        got = _repair_cloth(entry, i, repairs)
        if got:
            cloth.append(got)
    if cloth:
        fixed['cloth'] = cloth
    if doc.get('scene') is not None:
        scene = _repair_scene(doc.get('scene'), repairs)
        if scene:
            fixed['scene'] = scene
    weights: list[dict] = []
    raw_weights = doc.get('weights')
    if raw_weights is not None and (not isinstance(raw_weights, list)):
        repairs.append(Repair('weights', f'<{type(raw_weights).__name__}>', [], 'was not a list'))
        raw_weights = []
    for i, entry in enumerate(raw_weights or []):
        got = _repair_weight_source(entry, i, repairs)
        if got:
            weights.append(got)
    if weights:
        fixed['weights'] = weights
    if not any((fixed.get(b) for b in BLOCKS)):
        repairs.append(Repair('document', None, None, 'carries no model, no cloth and no scene — there is nothing here to import'))
        return Loaded({}, repairs, damaged)
    return Loaded(_carry_comments(doc, fixed), repairs, damaged)
