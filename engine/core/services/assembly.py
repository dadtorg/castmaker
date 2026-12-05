from __future__ import annotations
from .content_defaults import value as _profile_value
import hashlib
import json
import re
import sqlite3
from ..db import one, rows
from . import intensity, prompt_rules
DEFAULT_NEGATIVE = _profile_value('assembly', 'DEFAULT_NEGATIVE')

def _attribute_text(row: dict | None, kind: str, category: str | None=None) -> str:
    if not row or not row.get('attributes') or row.get('attributes') in ('{}', {}):
        return ''
    from .. import genres
    from . import entity_attributes
    category = category or row.get('category')
    return genres.render_attributes(category, kind, entity_attributes.values(row), snapshot=entity_attributes.planning_snapshot(row, category, kind))

def _scene_attributes(scene: dict) -> list[dict]:
    text = _attribute_text(scene, 'scene')
    return [{'label': 'ATTRIBUTES', 'source': 'scene', 'source_id': scene['id'], 'field': 'attributes', 'text': text}] if text else []

def cast_pairs(conn: sqlite3.Connection, scene: dict, image: dict) -> list[dict]:
    if image['use_scene_cast']:
        return rows(conn, 'SELECT card_id, outfit_id FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene['id'],))
    return json.loads(image['cast_override'] or '[]')

def _cast_members(conn: sqlite3.Connection, scene: dict, image: dict) -> list[dict]:
    pairs = cast_pairs(conn, scene, image)
    members = []
    for p in pairs:
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (p.get('card_id'),))
        if card is None:
            continue
        outfit = None
        if p.get('outfit_id'):
            outfit = one(conn, 'SELECT * FROM outfits WHERE id = ? AND card_id = ?', (p['outfit_id'], card['id']))
        members.append({'card': card, 'outfit': outfit})
    return members

def cast_recipe_id(conn: sqlite3.Connection, image_id: str) -> str:
    image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id,))
    if image is None:
        return ''
    for member in _cast_members(conn, {'id': image['scene_id']}, image):
        rid = str(member['card'].get('recipe_id') or '').strip()
        if rid:
            return rid
    return ''

def _hair_text(card: dict) -> str:
    color = (card.get('hair_color') or '').strip()
    length = (card.get('hair_length') or '').strip()
    axes = [(card.get(key) or '').strip() for key in ('hair_texture', 'hair_cut', 'hair_fringe', 'hair_worn')]
    detail = (card.get('hair') or '').strip()
    any_axis = length or any(axes)
    head = f'{color} hair' if color else 'hair' if any_axis else ''
    structured = ', '.join((p for p in (head, length, *axes) if p))
    if structured and detail:
        return f'{structured}, {detail}'
    return structured or detail

def _origin_text(card: dict) -> str:
    primary = (card.get('look') or '').strip()
    mixed = (card.get('heritage') or '').strip()
    if primary and mixed and (mixed != primary):
        return f'{primary} and {mixed} heritage'
    return primary

def _look_body(card: dict) -> str:
    look = (card.get('look') or '').strip()
    if not look:
        return ''
    from .. import genres
    try:
        bodies = genres.pack(card.get('category') or '').get('look_bodies') or {}
    except Exception:
        return ''
    return str(bodies.get(look) or '').strip()

def subject_noun(card: dict) -> str:
    from .. import genres
    gender = (card.get('gender') or '').strip()
    category = (card.get('category') or '').strip()
    pack = None
    if category:
        try:
            pack = genres.pack(category)
        except Exception:
            pack = None
    if pack is None:
        if gender:
            raise ValueError(f"card states gender {gender!r} but its genre ({category or 'unset'!r}) could not be read, so the noun it resolves to is unknown; composing a default here would render the wrong person")
        return prompt_rules.DEFAULT_SUBJECT_NOUN
    if gender:
        noun = (pack.get('gender_nouns') or {}).get(gender)
        if not noun:
            raise ValueError(f"card states gender {gender!r}, which genre {category!r} does not map to a subject noun; its options are {sorted(pack.get('gender_nouns') or {})}")
        return noun
    return pack.get('subject_noun') or prompt_rules.DEFAULT_SUBJECT_NOUN

def _genre_subject_noun(card: dict) -> str:
    from .. import genres
    category = (card.get('category') or '').strip()
    if not category:
        return prompt_rules.DEFAULT_SUBJECT_NOUN
    try:
        return genres.pack(category).get('subject_noun') or prompt_rules.DEFAULT_SUBJECT_NOUN
    except Exception:
        return prompt_rules.DEFAULT_SUBJECT_NOUN

def _identity_text(card: dict) -> str:
    head = card['name']
    if card['age'] is not None and prints_age(card):
        head = f"{card['name']}, {card['age']}"
    noun = subject_noun(card)
    genre_noun = _genre_subject_noun(card)
    fragments = [f for f in (f'an adult {noun}' if noun != genre_noun else '', _origin_text(card) and f'of {_origin_text(card)} descent', _look_body(card), card.get('char_class'), card['build'], _hair_text(card), card.get('bust') and f"{card['bust']} bust") if f]
    text = head
    if fragments:
        text += ' — ' + ', '.join(fragments)
    text += '.'
    if card['anchor']:
        text += f" Face and distinguishing marks: {card['anchor']}."
    attributes = _attribute_text(card, 'card')
    return text + (' ' + attributes if attributes else '')
_LENGTH_PROSE = _profile_value('assembly', '_LENGTH_PROSE')
HAIR_GATHERED_UP = frozenset(_profile_value('assembly', 'HAIR_GATHERED_UP'))
_LENGTH_GATHERED = _profile_value('assembly', '_LENGTH_GATHERED')
_WORN_PROSE = _profile_value('assembly', '_WORN_PROSE')
_FRINGE_PROSE = _profile_value('assembly', '_FRINGE_PROSE')

def _hair_prose(card: dict) -> str:
    colour = (card.get('hair_color') or '').strip()
    length = (card.get('hair_length') or '').strip()
    texture = (card.get('hair_texture') or '').strip()
    cut = (card.get('hair_cut') or '').strip()
    fringe = (card.get('hair_fringe') or '').strip()
    worn = (card.get('hair_worn') or '').strip()
    detail = (card.get('hair') or '').strip().rstrip('.')
    any_axis = length or texture or cut or fringe or worn
    head = f'{colour[0].lower() + colour[1:]} hair' if colour else 'hair' if any_axis else ''
    if not head:
        return detail
    out = head
    if length and worn in HAIR_GATHERED_UP:
        out += ', ' + _LENGTH_GATHERED.get(length, length.lower())
    elif length:
        _, possessive, _, _ = prompt_rules.pronoun_forms(subject_noun(card), card.get('category'))
        fallback = f'falling {length.lower()}' if length.lower().startswith('to ') else f'falling to {length.lower()}'
        out += ' ' + _LENGTH_PROSE.get(length, fallback).format(their=possessive)
    parts = [out]
    if texture:
        parts.append(texture[0].lower() + texture[1:])
    if cut:
        cut = cut[0].lower() + cut[1:]
        if cut.startswith(('in ', 'with ', 'into ', 'worn ')):
            parts[-1] = f'{out} {cut}'
        else:
            parts.append(cut)
    if fringe:
        parts.append(_FRINGE_PROSE.get(fringe, fringe[0].lower() + fringe[1:]))
    if worn:
        parts.append(_WORN_PROSE.get(worn, f'worn {worn.lower()}'))
    if detail:
        parts.append(detail)
    return ', '.join(parts)

def compose_subject(card: dict) -> str:
    return _named(card, ', '.join((t for _region, t in compose_subject_parts(card) if t)) + '.')
REGION_PERSON = 'person'
REGION_CHEST = 'chest'
REGION_HEAD = 'head'
REGION_FACE = 'face'
REGION_GROOM = 'groom'
FACE_SLOTS = ('face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose', 'face_mark', 'face_hardware')

def _slot_case(text: str) -> str:
    if len(text) > 1 and text[0].isupper() and (not text[1].isupper()):
        return text[0].lower() + text[1:]
    return text

def join_face_slots(values: dict) -> str:
    parts = [_slot_case(' '.join(str(values.get(slot) or '').split()).strip(' ,.')) for slot in FACE_SLOTS]
    return ', '.join((p for p in parts if p))

def anchor_is_face_slots(card: dict) -> bool:
    joined = join_face_slots(card)
    anchor = ' '.join(str(card.get('anchor') or '').split()).strip().rstrip('.')
    return bool(joined) and anchor.lower() == joined.lower()

def prints_age(card: dict) -> bool:
    from .. import genres
    return genres.prints_age((card.get('category') or '').strip().lower())
_GROOM_ABSENCE = frozenset(_profile_value('assembly', '_GROOM_ABSENCE'))

def _groom_prose(value: str) -> str:
    v = (value or '').strip().rstrip('.')
    if not v:
        return ''
    words = _profile_value('assembly', '_GROOM_WORDS')
    if any((w in v.lower() for w in words['keep'])):
        return v
    if any((w in v.lower().split() for w in _GROOM_ABSENCE)):
        return f"{v}{words['absent']}"
    if v.lower().endswith(' hair'):
        return v[:-len('hair')] + words['hair']
    return f"{v}{words['of']}"

def _subject_head(card: dict, noun: str, age: int | None) -> str:
    from .. import genres
    category = card.get('category')
    if category:
        template = genres.pack(category).get('subject_head')
        if template:
            return template.format(noun=noun)
    return f'A {age}-year-old adult {noun}' if age is not None else f'An adult {noun}'

def compose_subject_parts(card: dict) -> list[tuple[str, str]]:
    bits: list[tuple[str, str]] = []
    age = card.get('age')
    noun = subject_noun(card)
    origin = _origin_text(card) or ''
    origin = origin.replace(' heritage', '')
    if not prints_age(card):
        age = None
    head = _subject_head(card, noun, age)
    if origin and noun in prompt_rules.NOUNS_WITHOUT_DESCENT:
        primary = (card.get('look') or '').strip()
        mixed = (card.get('heritage') or '').strip()
        head = (f'A {age}-year-old adult {primary.lower()} {noun}' if age is not None else f'An adult {primary.lower()} {noun}') if primary else head
        bits.append((REGION_PERSON, head))
        if mixed and mixed != primary:
            bits.append((REGION_PERSON, f'of {mixed.lower()} heritage'))
    else:
        bits.append((REGION_PERSON, f'{head} of {origin} descent' if origin else head))
    if _look_body(card):
        bits.append((REGION_PERSON, _look_body(card)))
    from .. import genres
    declared = card.get('category') or ''
    for key in ('build', 'bust'):
        if not genres.declares_axis(declared, key):
            continue
        v = (card.get(key) or '').strip()
        if v and key == 'build':
            bits.append((REGION_PERSON, v[0].lower() + v[1:]))
        elif v and key == 'bust' and (v.lower() not in (card.get('build') or '').lower()):
            bits.append((REGION_CHEST, f'a {v.lower()} bust'))
    hair = _hair_prose(card)
    if hair:
        bits.append((REGION_HEAD, hair))
    groom = _groom_prose(card.get('groom') or '') if genres.has_extended_framing(declared) else ''
    if groom:
        bits.append((REGION_GROOM, groom))
    anchor = (card.get('anchor') or '').strip().rstrip('.')
    if anchor and anchor_is_face_slots(card):
        anchor = join_face_slots(card)
    if anchor:
        anchor, _eyewear = prompt_rules.normalise_eyewear(anchor)
        bits.append((REGION_FACE, anchor))
    attributes = _attribute_text(card, 'card')
    if attributes:
        bits.append((REGION_PERSON, attributes))
    return bits

def _named(card: dict, sentence: str) -> str:
    name = (card.get('name') or '').strip().rstrip(',')
    if not name or not sentence:
        return sentence
    if name.lower().startswith('new '):
        return sentence
    return f'{name}, {sentence[0].lower() + sentence[1:]}'

def subject_sentence(card: dict) -> str:
    stored = (card.get('prompt') or '').strip()
    if stored:
        first = stored.split('.', 1)[0].strip()
        if first and _looks_like_subject_sentence(first, card):
            return f'{first}.'
    return compose_subject(card)

def identity_contract(card: dict) -> str:
    stored = (card.get('prompt') or '').strip()
    if stored:
        first = stored.split('.', 1)[0].strip()
        if first and _looks_like_subject_sentence(first, card):
            return f'{first}.'
    return compose_subject(card)

def _is_field_derived(card: dict, sentence: str) -> bool:

    def bare(text: str) -> str:
        name = (card.get('name') or '').strip().rstrip(',')
        if name and text.lower().startswith(f'{name.lower()}, '):
            text = text[len(name) + 2:]
        return ' '.join(text.split()).strip().lower()
    return bool(sentence) and bare(sentence) == bare(compose_subject(card))

def frame_head(outfit: dict | None, image: dict | None=None) -> dict:
    from . import key_art
    if not outfit:
        return {}
    head_off = image.get('head_off') if image is not None and hasattr(image, 'get') else False
    return key_art.head_cover(key_art.parse_sheet(outfit.get('key_art')), head_off)

def identity_for_crop(card: dict, sentence: str, camera: str, cover: str='') -> tuple[str, list[str], bool]:
    no_head = prompt_rules.crop_inventory(camera or '') in (prompt_rules.CROP_NO_HEAD, prompt_rules.CROP_DETAIL)
    from .. import genres
    hair_out = not no_head and (not prompt_rules.holds_head(camera or '')) and genres.has_headless_crops(card.get('category'))
    no_face = (no_head or not prompt_rules.shows_face(camera or '') or (not prompt_rules.holds_head(camera or ''))) and anchor_is_face_slots(card)
    if not no_head and (not no_face) and (not hair_out) and (not cover):
        return (sentence, [], False)
    if not cover and (not _is_field_derived(card, sentence)):
        return (sentence, [], False)
    parts = compose_subject_parts(card)
    known = {REGION_PERSON, REGION_CHEST, REGION_HEAD, REGION_FACE, REGION_GROOM}
    if any((region not in known for region, _t in parts)):
        return (sentence, [], False)
    _drop = ({REGION_HEAD, REGION_GROOM} if no_head else set()) | ({REGION_HEAD} if hair_out else set()) | ({REGION_FACE} if no_face else set()) | ({REGION_HEAD} if cover else set()) | ({REGION_FACE} if cover == 'closed' else set())
    dropped = [t for region, t in parts if region in _drop and t]
    if not dropped:
        return (sentence, [], True)
    kept = [t for region, t in parts if region not in _drop and t]
    if not kept:
        return (sentence, [], False)
    name = (card.get('name') or '').strip().rstrip(',')
    joined = ', '.join(kept) + '.'
    return (_named(card, joined) if name and sentence.lower().startswith(f'{name.lower()}, ') else joined, [f'{t!r} not composed: it describes the head or face, and this frame does not show it' for t in dropped], True)

def crop_inventory_for(card: dict, camera: str) -> str:
    from .. import genres
    inventory = prompt_rules.crop_inventory(camera or '')
    if inventory in (prompt_rules.CROP_FULL, prompt_rules.CROP_NO_FACE) and (not prompt_rules.holds_head(camera or '')) and genres.has_headless_crops(card.get('category')):
        return prompt_rules.CROP_NO_HEAD
    return inventory
_LEGACY_PLATE_MARKERS = ('backdrop', 'seamless', 'catchlight', 'head-and-shoulders', 'framing', 'window', 'fill', 'lens', 'three-quarter oblique', 'photograph of')

def _looks_like_subject_sentence(text: str, card: dict | None=None) -> bool:
    if len(text.split()) > 70:
        return False
    lowered = text.lower()
    if any((marker in lowered for marker in _LEGACY_PLATE_MARKERS)):
        return False
    flat = ' '.join(lowered.split())
    name = ' '.join(str((card or {}).get('name') or '').split()).lower()
    return bool(name) and name in flat or 'adult' in flat.split()

def _folds_look_fabric(genre: str | None) -> bool:
    if not genre:
        return False
    from .. import genres
    return bool(genres.piece_materials(genre))

def garment_headline(outfit: dict | None, genre: str | None=None) -> str:
    if outfit is None:
        return ''
    from .. import genres
    garment_grammar = genres.condition_grammar(genre) == 'garment'
    material = (outfit.get('material') or '').strip()
    listed = prompt_rules.piece_phrase(outfit.get('pieces'), material, _folds_look_fabric(genre)) if garment_grammar else ''
    if listed:
        return listed
    color = (outfit.get('color') or '').strip()
    if garment_grammar and prompt_rules.is_scheme_colour(color):
        color = ''
    qualifiers = ' '.join((q for q in (color, material) if q)).lower()
    raw_label = outfit.get('name') or outfit.get('otype') or ''
    label = _strip_colour_words(raw_label, keep=color) if garment_grammar and color else raw_label
    return f'{qualifiers} {label}'.strip() if qualifiers else label

def _pack_colour_options(genre: str) -> tuple[list[str], list[str]]:
    from .. import genres
    try:
        flat = genres.pack(genre)
    except Exception:
        return ([], [])
    look: list[str] = []
    for axis in flat.get('outfit_axes') or []:
        if isinstance(axis, dict) and genres.axis_column(axis) == 'color':
            look += [str(o) for o in axis.get('options') or [] if isinstance(o, str)]
    return (look, [str(o) for o in flat.get('piece_colors') or [] if isinstance(o, str)])

def _concrete_colour(value, options: list[str]) -> bool:
    folded = prompt_rules._fold(value)
    return bool(folded) and (not prompt_rules.is_scheme_colour(str(value or ''))) and (folded in {prompt_rules._fold(o) for o in options})

def plate_owns_colour(outfit: dict | None, genre: str | None=None) -> bool:
    if outfit is None or not genre:
        return False
    from .. import genres
    from . import key_art
    if not genres.plate_copies_garments(genre) or key_art.declared(genre):
        return False
    look_options, piece_options = _pack_colour_options(genre)
    pieces = prompt_rules.parse_pieces(outfit.get('pieces'))
    if pieces:
        return all((_concrete_colour(p.get('color'), piece_options) for p in pieces))
    return _concrete_colour(outfit.get('color'), look_options)

def plate_garments(outfit: dict | None, genre: str | None=None) -> tuple[list[str], list[str]]:
    if outfit is None or not genre:
        return ([], [])
    pieces = prompt_rules.parse_pieces(outfit.get('pieces'))
    if not pieces or not plate_owns_colour(outfit, genre):
        return ([], [])
    from . import prompt_repair
    notes: list[str] = []
    repaired: list[dict] = []
    for piece in pieces:
        noun, found = prompt_repair.repair_phrase(piece['garment'], genre)
        notes.extend(found)
        noun = ' '.join(noun.split()).strip(' ,-').rstrip(' .,;:-')
        if not noun:
            notes.append(f"the garment {piece['garment']!r} repairs to nothing; this plate hands no fixed_garments")
            return ([], notes)
        repaired.append({**piece, 'garment': noun})
    entries = prompt_rules.piece_entries(repaired, (outfit.get('material') or '').strip(), _folds_look_fabric(genre))
    for entry in entries:
        if prompt_repair.repair_phrase(entry, genre)[0] != entry:
            notes.append(f'the entry {entry!r} changes under repair; this plate hands no fixed_garments')
            return ([], notes)
        if prompt_rules.find_negations(entry):
            notes.append(f'the entry {entry!r} carries a negation; this plate hands no fixed_garments')
            return ([], notes)
    return (entries, notes)

def fixed_garments_phrase(entries: list[str]) -> str:
    return prompt_rules.join_entries(entries)

def _option_words(option: str) -> list[str]:
    return re.findall('[^\\W_]+', prompt_rules._fold(option))
_BRIEF_HEAD_RE = re.compile(':\\s+')
_WORD_CHAR = re.compile('[^\\W_]')
_DASHES = ('-', '–', '—')

def _brief_head_vocabulary(outfit: dict, genre: str) -> tuple[list[tuple[list[str], bool]], list[list[str]]]:
    from .. import genres
    look_options, piece_options = _pack_colour_options(genre)
    try:
        flat = genres.pack(genre)
    except Exception:
        return ([], [])
    material_options: list[str] = []
    for axis in flat.get('outfit_axes') or []:
        if isinstance(axis, dict) and genres.axis_column(axis) == 'material':
            material_options += [str(o) for o in axis.get('options') or [] if isinstance(o, str)]
    material_options += [str(o) for o in flat.get('piece_materials') or [] if isinstance(o, str)]
    pieces = prompt_rules.parse_pieces(outfit.get('pieces'))
    record = {prompt_rules._fold(v) for v in ([p.get('color') for p in pieces] if pieces else [outfit.get('color')]) if str(v or '').strip()}
    colours: dict[str, tuple[list[str], bool]] = {}
    for option in look_options + piece_options:
        words = _option_words(option)
        if words:
            colours[' '.join(words)] = (words, prompt_rules._fold(option) not in record)
    materials = {' '.join(w): w for w in map(_option_words, material_options) if w}
    return (sorted(colours.values(), key=lambda c: len(c[0]), reverse=True), sorted(materials.values(), key=len, reverse=True))

def _trim_stale_colours(text: str, outfit: dict, genre: str) -> str:
    head_end = _BRIEF_HEAD_RE.search(text or '')
    if head_end is None or not plate_owns_colour(outfit, genre):
        return text
    head = text[:head_end.start()]
    own_type = prompt_rules._fold(outfit.get('otype'))
    if not own_type or not prompt_rules._fold(head).startswith(f'{own_type} in '):
        return text
    colours, materials = _brief_head_vocabulary(outfit, genre)
    if not any((stale for _, stale in colours)):
        return text
    tokens = [(m.start(), m.end(), prompt_rules._fold(m.group(0))) for m in re.finditer('[^\\W_]+', head)]

    def run_at(i: int, words: list[str]) -> bool:
        window = tokens[i:i + len(words)]
        return len(window) == len(words) and [t[2] for t in window] == words and all((re.fullmatch('\\s+', head[a[1]:b[0]]) for a, b in zip(window, window[1:])))

    def dash_joined(start: int, end: int) -> bool:
        before = head[start - 1:start] in _DASHES and bool(_WORD_CHAR.match(head[start - 2:start - 1]))
        after = head[end:end + 1] in _DASHES and bool(_WORD_CHAR.match(head[end + 1:end + 2]))
        return before or after
    protected: set[int] = set()
    i = 0
    while i < len(tokens):
        hit = next((w for w in materials if run_at(i, w)), None)
        if hit:
            protected.update(range(i, i + len(hit)))
            i += len(hit)
        else:
            i += 1
    cuts: list[tuple[int, int]] = []
    i = 0
    while i < len(tokens):
        hit = None if i in protected else next(((w, stale) for w, stale in colours if run_at(i, w) and (not protected.intersection(range(i, i + len(w))))), None)
        if hit is None:
            i += 1
            continue
        words, stale = hit
        start, end = (tokens[i][0], tokens[i + len(words) - 1][1])
        if stale and (not dash_joined(start, end)):
            cuts.append((start, end))
        i += len(words)
    if not cuts:
        return text
    out, last = ([], 0)
    for start, end in cuts:
        out.append(head[last:start])
        last = end
    out.append(head[last:])
    trimmed = ''.join(out)
    trimmed = re.sub('[ \\t]{2,}', ' ', trimmed)
    trimmed = re.sub('[ \\t]+([,.;])', '\\1', trimmed)
    return trimmed.lstrip(' \t,').rstrip(' \t,') + text[head_end.start():]

def _outfit_text(outfit: dict | None, *, worn: bool=True, genre: str | None=None) -> str:
    if outfit is None:
        return ''
    from .. import genres
    garment_grammar = genres.condition_grammar(genre) == 'garment'
    headline = garment_headline(outfit, genre)
    conflict = ''
    desc = outfit['garments'] or outfit['brief'] or ''
    pattern = prompt_rules.pattern_phrase(outfit) if garment_grammar else ''
    if headline and pattern:
        headline = f'{headline} {pattern}'
    lead = genres.condition_lead(genre, worn=worn)
    text = f'{lead}{headline}' if headline else lead.rstrip(' —')
    if desc:
        text = f'{text}: {desc}' if text else desc
    if not text.endswith('.'):
        text += '.'
    text += conflict
    attached = [w for w in (outfit.get('neckwear') if _wearable(outfit.get('neckwear')) else '', prompt_rules.legwear_phrase(outfit), prompt_rules.footwear_phrase(outfit), outfit.get('accessories')) if w] if garment_grammar else []
    if attached:
        text += f" {', '.join(attached)}."
    text = text if headline or desc or attached else ''
    attributes = _attribute_text(outfit, 'outfit', genre)
    return ' '.join((part for part in (text, attributes) if part))

def _wearable(value: str | None) -> bool:
    text = (value or '').strip()
    return bool(text) and text.lower() not in _WORN_STATES
_WORN_STATES = ('bare', 'bare legs', 'barefoot')

def _piece_table(outfit: dict | None, genre: str | None) -> list[tuple[str, str]]:
    if outfit is None:
        return []
    from .. import genres
    if genres.condition_grammar(genre) != 'garment':
        return []
    table: list[tuple[str, str]] = []
    material = (outfit.get('material') or '').strip()
    listed = prompt_rules.parse_pieces(outfit.get('pieces'))
    if listed:
        for piece in listed:
            phrase = prompt_rules.piece_phrase([piece], material, _folds_look_fabric(genre))
            if phrase:
                table.append(('garment', phrase))
    else:
        desc = outfit.get('garments') or outfit.get('brief') or ''
        for segment in desc.split(','):
            text = ' '.join(segment.split()).strip(' .')
            if text:
                table.append(('garment', text))
    neck = (outfit.get('neckwear') or '').strip()
    if not _wearable(neck):
        neck = ''
    legs = prompt_rules.legwear_phrase(outfit)
    feet = prompt_rules.footwear_phrase(outfit)
    for value in (neck, legs, feet):
        if value:
            table.append(('state' if value.lower() in _WORN_STATES else 'attached', value))
    for segment in (outfit.get('accessories') or '').split(','):
        text = ' '.join(segment.split()).strip(' .')
        if text:
            table.append(('attached', text))
    return table

def outfit_pieces(outfit: dict | None, genre: str | None=None) -> list[str]:
    return [text for kind, text in _piece_table(outfit, genre) if kind != 'state']

def wearing_fingerprint(text: str | None) -> str:
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()

def wearing_record(outfit: dict | None, genre: str | None, picks: list[int], beat: str | None) -> str:
    return json.dumps({'pieces': sorted(set(picks)), 'of': len(outfit_pieces(outfit, genre)), 'wardrobe_sha': wearing_fingerprint(_outfit_text(outfit, worn=False, genre=genre)), 'beat_sha': wearing_fingerprint(beat)}, sort_keys=True)

def declared_wearing(image: dict, outfit: dict | None, genre: str | None) -> list[int] | None:
    raw = image.get('wearing') if hasattr(image, 'get') else None
    if not raw or outfit is None:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    picks = data.get('pieces')
    if not isinstance(picks, list) or not all((isinstance(i, int) and (not isinstance(i, bool)) for i in picks)):
        return None
    pieces = outfit_pieces(outfit, genre)
    if not pieces or data.get('of') != len(pieces):
        return None
    if any((i < 0 or i >= len(pieces) for i in picks)):
        return None
    if data.get('wardrobe_sha') != wearing_fingerprint(_outfit_text(outfit, worn=False, genre=genre)):
        return None
    if data.get('beat_sha') != wearing_fingerprint(image.get('beat') or ''):
        return None
    return sorted(set(picks))
_GARMENT_IS_SUBJECT = ('macro', 'extreme close', 'tight crop', 'edge to edge', 'hands-and-fabric', 'hands and fabric')
_REGION_UNNAMED = ('head-and-shoulders', 'head and shoulders', 'nape', 'back detail')
_UPPER_GARMENT_HELD = ('back detail', 'head-and-shoulders', 'head and shoulders')
_TORSO_ONE_PIECE_RE = re.compile('\\b(bodysuits?|corsets?|bustiers?)\\b', re.IGNORECASE)

def _crop_extent(camera: str) -> str:
    text = ' '.join((camera or '').lower().split())
    return text.split('·', 1)[1] if '·' in text else text

def _decidable_pieces(outfit: dict | None, genre: str | None) -> list[dict]:
    from .. import genres
    if outfit is None or not genres.piece_materials(genre):
        return []
    if genres.condition_grammar(genre) != 'garment':
        return []
    listed = prompt_rules.parse_pieces(outfit.get('pieces'))
    if not listed or len(_piece_table(outfit, genre)) < len(listed):
        return []
    return listed

def holds_upper_garment(outfit: dict | None, genre: str | None, camera: str) -> bool:
    extent = _crop_extent(camera or '')
    if not any((scale in extent for scale in _UPPER_GARMENT_HELD)):
        return False
    return bool(_decidable_pieces(outfit, genre))

def crop_picks(outfit: dict | None, genre: str | None, camera: str) -> list[int] | None:
    listed = _decidable_pieces(outfit, genre)
    if not listed:
        return None
    table = _piece_table(outfit, genre)
    camera = camera or ''
    extent = _crop_extent(camera)
    if any((scale in extent for scale in _GARMENT_IS_SUBJECT)):
        return None
    upper_held = any((scale in extent for scale in _UPPER_GARMENT_HELD))
    out_of_crop: set[int] = set()
    for index, piece in enumerate(listed):
        noun = piece['garment']
        if not prompt_rules.holds_feet(camera) and (not prompt_rules.strip_distal(noun, fail_safe=False)[0]):
            out_of_crop.add(index)
        elif not prompt_rules.holds_hips(camera) and (not prompt_rules.strip_below_chest(noun, fail_safe=False)[0]):
            out_of_crop.add(index)
        elif not (upper_held or prompt_rules.holds_bust(camera)) and (not prompt_rules.strip_above_crop(noun, fail_safe=False)[0]):
            if prompt_rules.holds_hips(camera) and _TORSO_ONE_PIECE_RE.search(noun):
                continue
            out_of_crop.add(index)
    if not out_of_crop:
        return None
    if len(out_of_crop) == len(listed) and any((scale in extent for scale in _REGION_UNNAMED)):
        return None
    pickable = sum((1 for kind, _ in table if kind != 'state'))
    return [i for i in range(pickable) if i not in out_of_crop]

def garment_removed(outfit: dict | None, genre: str | None, removed: 'set[int] | frozenset[int]') -> bool:
    if outfit is None or not removed:
        return False
    kinds = [kind for kind, _ in _piece_table(outfit, genre) if kind != 'state']
    return any((k == 'garment' and i in removed for i, k in enumerate(kinds)))

def worn_outfit_text(outfit: dict | None, genre: str | None, picks: list[int], removed: 'set[int] | frozenset[int]'=frozenset()) -> str:
    if outfit is None:
        return ''
    table = _piece_table(outfit, genre)
    pickable = sum((1 for kind, _ in table if kind != 'state'))
    chosen = {i for i in picks if 0 <= i < pickable}
    if pickable and len(chosen) == pickable:
        return _outfit_text(outfit, worn=False, genre=genre)
    from .. import genres
    table_kinds = [kind for kind, _ in table if kind != 'state']
    garment_gone = any((k == 'garment' and i in removed for i, k in enumerate(table_kinds)))
    if not chosen:
        every_gone = all((i in removed for i, k in enumerate(table_kinds) if k == 'garment'))
        return genres.condition_bare(genre) or '' if every_gone and garment_gone else ''
    garments: list[str] = []
    attached: list[str] = []
    worn_attached: list[str] = []
    index = -1
    for kind, text in table:
        if kind == 'state':
            attached.append(text)
            continue
        index += 1
        if index in chosen:
            if kind == 'garment':
                garments.append(text)
            else:
                attached.append(text)
                worn_attached.append(text)
    if not garments:
        attached = worn_attached
    lead = (genres.condition_partial(genre) if garment_gone else None) or genres.condition_lead(genre, worn=False)
    if garments:
        head = ', '.join(garments)
        if not prompt_rules.parse_pieces(outfit.get('pieces')):
            colour = (outfit.get('color') or '').strip()
            if prompt_rules.is_scheme_colour(colour):
                colour = ''
            material = (outfit.get('material') or '').strip()
            qualifiers = ' '.join((q for q in (colour, material) if q)).lower()
            if qualifiers:
                head = f'{qualifiers}: {head}'
        pattern = prompt_rules.pattern_phrase(outfit)
        if pattern:
            head = f'{head} {pattern}'
        text = f'{lead}{head}'
        if not text.endswith('.'):
            text += '.'
        if attached:
            text += f" {', '.join(attached)}."
    else:
        text = f"{lead}{', '.join(attached)}."
    attributes = _attribute_text(outfit, 'outfit', genre)
    return ' '.join((part for part in (text, attributes) if part))
_COLOUR_WORDS = tuple(_profile_value('assembly', '_COLOUR_WORDS'))

def _strip_colour_words(label: str, keep: str) -> str:
    if not label:
        return label
    keep_l = keep.strip().lower()
    out = label
    for word in _COLOUR_WORDS:
        if word in keep_l:
            continue
        out = re.sub(f'\\b{re.escape(word)}\\b', '', out, flags=re.IGNORECASE)
    return re.sub('\\s{2,}', ' ', out).strip(' ,-')

def _basic_identity_text(card: dict) -> str:
    noun = subject_noun(card)
    age = card['age'] if prints_age(card) else None
    head = _subject_head(card, noun, age)
    origin = _origin_text(card)
    if origin and noun in prompt_rules.NOUNS_WITHOUT_DESCENT:
        primary = (card.get('look') or '').strip()
        mixed = (card.get('heritage') or '').strip()
        if primary:
            head = f'A {age}-year-old adult {primary.lower()} {noun}' if age is not None else f'An adult {primary.lower()} {noun}'
        origin_fragment = f'of {mixed.lower()} heritage' if mixed and mixed != primary else ''
    else:
        origin_fragment = origin and f'of {origin} descent'
    fragments = [f for f in (origin_fragment, _look_body(card), card['build'], _hair_text(card), card.get('bust') and f"{card['bust']} bust") if f]
    text = f"{head} — {', '.join(fragments)}." if fragments else f'{head}.'
    return _named(card, text)

def _basic_outfit_text(outfit: dict | None, genre: str | None=None) -> str:
    if outfit is None:
        return ''
    listed = prompt_rules.piece_phrase(outfit.get('pieces'), outfit['material'] or '', _folds_look_fabric(genre))
    if listed:
        text = f'Wearing {listed}'
    else:
        color = '' if prompt_rules.is_scheme_colour(outfit['color']) else outfit['color']
        parts = [p for p in (color, outfit['material'], outfit['otype']) if p]
        if not parts:
            return ''
        text = f"Wearing {' '.join(parts).lower()}"
    pattern = prompt_rules.pattern_phrase(outfit)
    if pattern:
        text += f' {pattern}'
    extras = [f for f in (outfit['neckwear'] and f"{outfit['neckwear'].lower()} at the neck", prompt_rules.legwear_phrase(outfit), prompt_rules.footwear_phrase(outfit)) if f]
    if extras:
        text += ', ' + ', '.join(extras)
    return text + '.'

def _freedom_layers(conn: sqlite3.Connection, scene: dict, image: dict) -> list[dict]:
    out: list[dict] = _scene_attributes(scene)
    from .. import genres
    novel = genres.novelist(scene['category']) if (image.get('brief') or '').strip() else None
    for member in _cast_members(conn, scene, image):
        out.append({'label': 'PERSON', 'source': 'card', 'source_id': member['card']['id'], 'text': ' '.join((part for part in (_basic_identity_text(member['card']), _attribute_text(member['card'], 'card')) if part))})
        basic = _basic_outfit_text(member['outfit'], scene['category'])
        worn = str(image.get('worn') or '').strip()
        if novel is not None and worn:
            basic = f"{novel['worn_lead'].strip()} {worn}"
        elif novel is not None and basic.startswith('Wearing '):
            basic = f"{novel['look_lead'].strip()} {basic[len('Wearing '):]} {novel['look_close'].strip()}"
        wardrobe = ' '.join((part for part in (basic, _attribute_text(member['outfit'], 'outfit', scene['category'])) if part))
        if wardrobe:
            out.append({'label': 'CLOTHES', 'source': 'outfit', 'source_id': member['outfit']['id'], 'text': wardrobe})
    if (image.get('brief') or '').strip():
        out.append({'label': 'ASK', 'source': 'image', 'source_id': image['id'], 'text': image['brief'].strip()})
    return out

def _deck_arguments(scene: dict, image: dict, members: list, location: dict | None=None) -> dict:
    from . import decks as decks_service
    if (image.get('brief') or '').strip() or len(members) != 1 or (not decks_service.on(scene)):
        return {}
    draws = decks_service.draws(image.get('deck_draws'))
    here = (str(location['id']), decks_service.location_sha(location['description'])) if location is not None and (location['description'] or '').strip() else None
    light = draws.get(decks_service.LIGHT)
    if light is not None and here != (light['location_id'], light['location_sha']):
        draws.pop(decks_service.LIGHT)
    out: dict = {'decks_on': True, 'draws': draws}
    if here is not None and decks_service.hands_yield(image.get('deck_draws')) and (here == decks_service.hands_room(image.get('deck_draws'))):
        out['hands_yield'] = True
    return out

def _frame_composure(conn: sqlite3.Connection, image: dict) -> str:
    return str(image.get('composure') or '') or _beat_composure(conn, image)

def frame_decks(conn: sqlite3.Connection, image: dict) -> dict:
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
    if scene is None or image.get('freedom'):
        return {}
    return _deck_arguments(scene, image, _cast_members(conn, scene, image))

def dealt_face_for(conn: sqlite3.Connection, image: dict, layer_list: 'list[dict] | None'=None) -> tuple[str, str]:
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
    if scene is None or image.get('freedom'):
        return ('', '')
    members = _cast_members(conn, scene, image)
    args = _deck_arguments(scene, image, members)
    if not args:
        return ('', '')
    nouns = {subject_noun(m['card']) for m in members}
    noun = nouns.pop() if len(nouns) == 1 else ''
    from .. import genres
    occupied = prompt_rules.brief_names_worn(str(scene['brief'] if 'brief' in scene.keys() else ''), genres.brief_worn(scene['category']))
    render = intensity.dealt_face(scene['category'], image['camera'], _frame_composure(conn, image), decks_on=True, draws=args.get('draws'), mouth_occupied=occupied)
    render = prompt_rules.retell_pronouns(render, noun, scene['category'])
    if render and layer_list is not None and (not any((l.get('label') == 'PRODUCTION' and prompt_rules.fold_text(render) in prompt_rules.fold_text(l.get('text')) for l in layer_list))):
        return ('', noun)
    return (render, noun)

def _beat_composure(conn: sqlite3.Connection, image: dict) -> str:
    from . import story
    beat = story.beat_of(conn, dict(image))
    return str((beat or {}).get('composure') or '')

def written_location(conn: sqlite3.Connection, scene_id: str) -> dict | None:
    return one(conn, "SELECT * FROM locations WHERE scene_id = ? AND TRIM(description) != '' ORDER BY position LIMIT 1", (scene_id,))

def planned_location(conn: sqlite3.Connection, scene_id: str) -> dict | None:
    return written_location(conn, scene_id) or one(conn, 'SELECT * FROM locations WHERE scene_id = ? ORDER BY position LIMIT 1', (scene_id,))

def resolved_location(conn: sqlite3.Connection, scene_id: str, location_id: str | None) -> dict | None:
    location = None
    if location_id:
        location = one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))
    if location is None or not (location['description'] or '').strip():
        location = written_location(conn, scene_id) or location
    return location

def _set_moment_clause(scene: dict) -> str:
    try:
        record = json.loads(scene.get('deck_draws') or '{}').get('brief') or {}
    except (TypeError, ValueError, AttributeError):
        return ''
    moment = (record.get('named') or {}).get('moment') or (record.get('dealt') or {}).get('moment') if isinstance(record, dict) else None
    moment = ' '.join(str(moment or '').split()).rstrip('.')
    return f' The light: {moment}.' if moment else ''

def layers(conn: sqlite3.Connection, image: dict) -> list[dict]:
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
    if scene is None:
        raise ValueError('Image has no scene')
    if image.get('freedom'):
        return _freedom_layers(conn, scene, image)
    location = resolved_location(conn, scene['id'], image['location_id'])
    members = _cast_members(conn, scene, image)
    cast_nouns = {subject_noun(m['card']) for m in members}
    frame_noun = cast_nouns.pop() if len(cast_nouns) == 1 else ''
    shot_count = one(conn, 'SELECT COUNT(*) AS n FROM images WHERE scene_id = ?', (scene['id'],))['n']
    declared = int(image['rung'] or 0) if 'rung' in image.keys() else 0
    if declared:
        rung_here = intensity.rung(min(declared, int(scene['intensity'])), scene['category'])
    else:
        rung_here = intensity.rung_for(image['position'], shot_count, scene['intensity'], scene['category'])
    keyed = key_art_member(conn, scene, image, members=members, level=int(rung_here['level']))
    keyed_condition = ''
    if keyed and int(rung_here['level']) > 1:
        keyed_condition = str(rung_here.get('wardrobe') or '').strip()
    from .. import genres
    mouth_occupied = prompt_rules.brief_names_worn(scene['brief'] if scene is not None else '', genres.brief_worn(scene['category'] if scene is not None else ''))
    out: list[dict] = ([{'label': 'CONDITION', 'source': 'scene', 'source_id': scene['id'], 'text': keyed_condition}] if keyed_condition else []) if keyed else [{'label': 'PRODUCTION', 'source': 'scene', 'source_id': scene['id'], 'text': intensity.production_text(scene['style'], int(rung_here['level']), image['camera'], scene['category'], frame_noun, _frame_composure(conn, image), mouth_occupied=mouth_occupied, face_covered=bool(members) and all((frame_head(m['outfit'], image).get('cover') == 'closed' for m in members)), **_deck_arguments(scene, image, members, location))}]
    out.extend(_scene_attributes(scene))
    if scene['rulebook']:
        out.append({'label': 'RULEBOOK', 'source': 'scene', 'source_id': scene['id'], 'text': scene['rulebook'] + ('' if scene['rulebook'].endswith('.') else '.')})
    if scene['progression']:
        out.append({'label': 'PROGRESSION', 'source': 'scene', 'source_id': scene['id'], 'text': f"Progression: {scene['progression']}."})
    if location is not None and location['description']:
        where, trimmed = prompt_rules.location_for_crop(location['description'], image['camera'] or '')
        out.append({'label': 'LOCATION', 'source': 'location', 'source_id': location['id'], 'text': f"Behind {prompt_rules.pronoun_forms(frame_noun, scene['category'])[1]}: {where}." + _set_moment_clause(scene) if trimmed else f'Location: {where}.'})
    legible = prompt_rules.mouth_legible(image.get('camera') or '')
    holds_bust = prompt_rules.holds_bust(image.get('camera') or '')
    shows_face = prompt_rules.shows_face(image.get('camera') or '')
    holds_hips = prompt_rules.holds_hips(image.get('camera') or '')
    for member in members:
        identity = subject_sentence(member['card'])
        worn_head = frame_head(member['outfit'], image)
        identity, _head, _composed = identity_for_crop(member['card'], identity, image.get('camera') or '', worn_head.get('cover', ''))
        if not legible:
            identity, _dropped = prompt_rules.strip_face_accessory(identity)
        identity, _out = prompt_rules.strip_out_of_crop(identity, crop_inventory_for(member['card'], image.get('camera') or ''))
        if not shows_face:
            identity, _behind = prompt_rules.strip_out_of_crop(identity, prompt_rules.CROP_NO_FACE)
        if not holds_bust:
            identity, _chest = prompt_rules.strip_bust(identity)
        if not holds_hips:
            identity, _anchor = prompt_rules.strip_hair_landmark(identity)
        if not holds_hips:
            identity, _groom = prompt_rules.strip_groom(identity, _groom_prose(member['card'].get('groom') or ''))
        if worn_head and prompt_rules.holds_head(image.get('camera') or ''):
            from . import key_art as _key_art
            sentence = _key_art.head_sentence(member['card'].get('category'), worn_head)
            identity = f'{identity} {sentence}'.strip()
        out.append({'label': 'IDENTITY', 'source': 'card', 'source_id': member['card']['id'], 'text': identity})
        member_genre = (member['card'].get('category') or '').strip() or None
        outfit_text = _outfit_text(member['outfit'], worn=False, genre=member_genre)
        picks = declared_wearing(image, member['outfit'], member_genre) if len(members) == 1 else None
        removed = set(range(len(outfit_pieces(member['outfit'], member_genre)))) - set(picks) if picks is not None else set()
        in_frame = crop_picks(member['outfit'], member_genre, image.get('camera') or '')
        if in_frame is not None:
            every = list(range(len(outfit_pieces(member['outfit'], member_genre))))
            picks = sorted(set(every if picks is None else picks) & set(in_frame))
        subset = picks is not None and len(picks) < len(outfit_pieces(member['outfit'], member_genre))
        if subset and picks is not None:
            outfit_text = worn_outfit_text(member['outfit'], member_genre, picks, removed)
        keep_on_empty = not subset
        if not prompt_rules.holds_feet(image.get('camera') or ''):
            outfit_text, _shed = prompt_rules.strip_distal(outfit_text, fail_safe=keep_on_empty)
        garment_subject = genres.garment_crop_keeps_outfit(member_genre) and any((scale in _crop_extent(image.get('camera') or '') for scale in _GARMENT_IS_SUBJECT))
        if not garment_subject and (not prompt_rules.holds_hips(image.get('camera') or '')):
            outfit_text, _below = prompt_rules.strip_below_chest(outfit_text, fail_safe=keep_on_empty)
        if not garment_subject and (not prompt_rules.holds_bust(image.get('camera') or '')) and (not holds_upper_garment(member['outfit'], member_genre, image.get('camera') or '')):
            outfit_text, _above = prompt_rules.strip_above_crop(outfit_text, fail_safe=keep_on_empty)
        outfit_text, _worn = prompt_rules.strip_worn_out_of_crop(outfit_text, image.get('camera') or '', fail_safe=keep_on_empty)
        if subset and garment_removed(member['outfit'], member_genre, removed):
            from .. import genres
            lead = (genres.condition_partial(member_genre) or '').strip()
            bare_line = genres.condition_bare(member_genre)
            if not outfit_text.strip() and bare_line:
                outfit_text = bare_line
            elif lead and outfit_text.strip() and (not outfit_text.startswith(lead)) and (outfit_text.strip() != bare_line):
                body = outfit_text.strip()
                outfit_text = f'{lead} {body[0].lower()}{body[1:]}'
        if outfit_text:
            out.append({'label': 'OUTFIT', 'source': 'outfit', 'source_id': member['outfit']['id'] if member['outfit'] else member['card']['id'], 'text': outfit_text})
        if keyed and member['outfit']:
            look = key_art_layer_text(member['outfit'], scene)
            if look:
                out.append({'label': 'KEY ART', 'source': 'outfit', 'source_id': member['outfit']['id'], 'text': look})
    from . import story
    beat_row = story.beat_of(conn, dict(image))
    if beat_row is not None:
        beat_text = story.layer_text(beat_row)
        if beat_text:
            out.append({'label': 'THIS BEAT', 'source': 'story_beat', 'source_id': beat_row['id'], 'text': beat_text})
    if image['beat'] or image['camera']:
        shot = f"Shot: {image['beat']}." if image['beat'] else ''
        if image['camera']:
            shot = f"{shot} Camera: {image['camera']}.".strip()
            from .. import genres as _genres
            holds = prompt_rules.framing_holds(image['camera'])
            if holds and _genres.has_extended_framing(scene['category']):
                shot = f'{shot} {holds}'
        out.append({'label': 'THIS SHOT', 'source': 'image', 'source_id': image['id'], 'text': shot})
    from .. import genres
    if not image.get('freedom') and genres.has_extended_framing(scene['category']):
        asked = ' '.join((part for part in (str(scene['brief'] or ''), str(image.get('brief') or '')) if part))
        anatomy = prompt_rules.implied_parts(asked, image.get('camera') or '')
        top = len(genres.ladder(scene['category'])['rungs'])
        if not anatomy and image.get('rung') is not None and (int(image['rung']) == top) and (int(scene['intensity'] or 0) >= top):
            anatomy = prompt_rules.top_rung_anatomy(image.get('camera') or '')
        bare_rule = genres.top_rung_bare(scene['category'])
        if bare_rule is not None and image.get('rung') is not None and (int(image['rung']) < bare_rule[0]):
            anatomy = [a for a in anatomy if a not in _profile_value('prompt_rules', '_BARE_ONLY_PARTS')]
        if anatomy:
            out.append({'label': 'ASK', 'source': 'image', 'source_id': image['id'], 'text': prompt_rules.ask_text(anatomy, image.get('camera') or '')})
    if (image.get('brief') or '').strip():
        out.append({'label': 'ASK', 'source': 'image', 'source_id': image['id'], 'text': image['brief'].strip()})
    return out

def key_art_member(conn: sqlite3.Connection, scene: dict, image: dict, *, members: list[dict] | None=None, level: int | None=None) -> dict | None:
    from . import key_art
    if not key_art.declared(scene.get('category') if isinstance(scene, dict) else scene['category']):
        return None
    if image.get('freedom'):
        return None
    cast = members if members is not None else _cast_members(conn, scene, image)
    if len(cast) != 1 or not cast[0].get('outfit'):
        return None
    return cast[0]

def key_art_layer_text(outfit: dict, scene: dict | None) -> str:
    from . import key_art
    sheet = key_art.parse_sheet(outfit.get('key_art'))
    if not key_art.is_written(sheet):
        return ''
    over = key_art.parse_sheet((scene or {}).get('key_art')) if scene else {}
    pal = sheet.get('palette') or {}
    el = sheet.get('element') or {}
    head_of = key_art.head_cover(sheet)
    lines = [f"Kit: {'; '.join((sheet.get('kit') or {}).get('full') or [])}.", f"Weapon: {sheet.get('weapon') or 'none'}.", *([f"Head: {head_of['piece']}."] if head_of else []), *([] if head_of.get('cover') == 'closed' else [f"Stare: {sheet.get('stare', '')}; {sheet.get('mouth', '')}."]), f"Element: {el.get('substance', '')}, {el.get('motion', '')}.", f"Palette: {pal.get('field', '')}, accent {pal.get('accent', '')}.", f"Atmosphere: {over.get('atmosphere') or sheet.get('atmosphere', '')}.", f"World: {over.get('world') or sheet.get('world', '')}."]
    return ' '.join(lines)

def assemble(conn: sqlite3.Connection, image: dict) -> str:
    return '\n'.join((layer['text'] for layer in layers(conn, image)))

def card_layers(card: dict) -> list[dict]:
    out = [{'label': 'IDENTITY', 'source': 'card', 'source_id': card['id'], 'text': _identity_text(card)}]
    from .. import genres
    from . import casting_deal
    brief = casting_deal.identity_brief(card['brief'] or '', genres.casting(card['category']))
    if brief:
        out.append({'label': 'BRIEF', 'source': 'card', 'source_id': card['id'], 'text': brief})
    return out

def outfit_layers(outfit: dict, card: dict) -> list[dict]:
    out = [{'label': 'IDENTITY', 'source': 'card', 'source_id': card['id'], 'text': subject_sentence(card)}]
    genre = (card.get('category') or '').strip()
    brief = outfit.get('brief') or ''
    if brief.strip():
        brief = _trim_stale_colours(brief, outfit, genre)
    garment_text = _outfit_text(outfit if outfit.get('garments') else {**outfit, 'brief': brief}, genre=genre or None)
    if garment_text:
        out.append({'label': 'OUTFIT', 'source': 'outfit', 'source_id': outfit['id'], 'text': garment_text})
    if outfit['otype']:
        out.append({'label': 'GARMENT TYPE', 'source': 'outfit', 'source_id': outfit['id'], 'text': outfit['otype']})
    if brief.strip():
        out.append({'label': 'BRIEF', 'source': 'outfit', 'source_id': outfit['id'], 'text': brief})
    return out

def flatten(layer_list: list[dict]) -> str:
    return '\n'.join((layer['text'] for layer in layer_list if layer['text']))
