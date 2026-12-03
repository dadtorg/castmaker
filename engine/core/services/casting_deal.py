from __future__ import annotations
import collections
import copy
import hashlib
import json
import re
import sqlite3
from typing import Any
from .. import genres
from ..db import rows
_HOUSE = " AND c.id NOT IN (SELECT value FROM app_settings WHERE key LIKE 'designer.house.%')"
_HOUSE_CARDS = " AND id NOT IN (SELECT value FROM app_settings WHERE key LIKE 'designer.house.%')"
KINDS = ('card_fields', 'card_person', 'card_styling', 'card_looks')
_RECORD_KEYS = ('lane', 'face_hand', 'mark', 'marks_asked', 'accents', 'accent_variant', 'looks_hand', 'brief_sha')
_GEOMETRY_COLUMNS = ('face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose')

def _norm(value: object) -> str:
    return ' '.join(str(value or '').split()).strip().lower()

def _hash(*parts: object) -> str:
    return hashlib.sha256('|'.join((str(p) for p in parts)).encode()).hexdigest()

def brief_sha(brief: object) -> str:
    return hashlib.sha256(' '.join(str(brief or '').split()).encode()).hexdigest()[:16]

def parse(raw: object) -> dict:
    if isinstance(raw, dict):
        return dict(raw)
    try:
        loaded = json.loads(str(raw or '') or '{}')
    except (TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}

def _word_pattern(word: str) -> re.Pattern[str]:
    spot = '\\s+'.join((re.escape(part) for part in _norm(word).split()))
    return re.compile(f'(?<![\\w-]){spot}(?![\\w-])')

def families_in(text: object, table: dict[str, list[str]]) -> set[str]:
    value = _norm(text)
    if not value:
        return set()
    return {family for family, words in table.items() if any((_word_pattern(w).search(value) for w in words))}

def _window(decl: dict) -> int:
    window = decl.get('deal_window', 24)
    return window if isinstance(window, int) and (not isinstance(window, bool)) and (window > 0) else 24

def _recent(conn: sqlite3.Connection, card: dict, decl: dict) -> list[dict]:
    columns = ', '.join(sorted(set(genres.CASTING_FACE_SLOTS.values())))
    return [dict(r) for r in rows(conn, f'SELECT id, casting, {columns} FROM cards WHERE category = ? AND archived = 0 AND id != ?' + _HOUSE_CARDS + ' ORDER BY created_at DESC LIMIT ?', (card['category'], card['id'], _window(decl)))]

def _least_used(keys: list[str], counts: collections.Counter, seed: str, salt: str) -> str:
    return sorted(keys, key=lambda k: (counts.get(k, 0), _hash(seed, salt, k)))[0]

def _soul_written(card: dict) -> bool:
    try:
        data = json.loads(str(card.get('soul') or '').strip() or 'null')
    except ValueError:
        return False
    return isinstance(data, dict) and any(data.values())

def _writing_held(card: dict) -> bool:
    return _soul_written(card) or bool(str(card.get('wardrobe') or '').strip()) or bool(str(card.get('setting') or '').strip())

def never_dealt(card: dict) -> bool:
    return not parse(card.get('casting'))

def quotable_brief(brief: object, gid: object) -> str:
    text = _norm(brief)
    try:
        roster = (genres.authoring(str(gid or '')) or {}).get('roster') or {}
        own = [roster.get('closer'), *(roster.get('openers') or {}).values()]
    except Exception:
        return ''
    for words in own:
        spot = _norm(words)
        if spot:
            text = text.replace(spot, ' ')
    return ' '.join(text.split())

def identity_brief(brief: object, decl: dict | None) -> str:
    text = str(brief or '')
    for item in accent_items(decl):
        sentence = str(item.get('pill_text') or '').strip()
        if item.get('kind') == 'styling' and sentence:
            text = text.replace(sentence, ' ').replace(_norm(sentence), ' ')
    return ' '.join(text.split())

def _deal_lane(decl: dict, recent: list[dict], seed: str) -> str:
    counts = collections.Counter((parse(r.get('casting')).get('lane') for r in recent))
    return _least_used(sorted(decl['lanes']), counts, seed, 'lane')

def _deal_face(decl: dict, recent: list[dict], seed: str, slot: str, table: dict, exclude: frozenset=frozenset()) -> str:
    column = genres.CASTING_FACE_SLOTS[slot]
    counts: collections.Counter = collections.Counter()
    for row in recent:
        used = set(families_in(row.get(column), table))
        dealt = parse(row.get('casting')).get('face_hand') or {}
        dealt = dealt.get(slot) if isinstance(dealt, dict) else None
        if isinstance(dealt, str) and dealt in table:
            used.add(dealt)
        counts.update(used)
    return _least_used(sorted((f for f in table if f not in exclude)), counts, seed, f'face:{slot}')

def _cap_extremes(decl: dict, recent: list[dict], seed: str, hand: dict, held: dict) -> dict:
    spec = decl.get('face_extremes') or {}
    marked = {slot: frozenset(v) for slot, v in (spec.get('families') or {}).items()}
    if not marked:
        return hand
    families = decl.get('face_families') or {}
    hand = dict(hand)
    over = [slot for slot in sorted(hand) if hand[slot] in marked.get(slot, ())]
    fresh = sorted((slot for slot in over if held.get(slot) != hand[slot]), key=lambda slot: _hash(seed, 'face-extreme', slot))
    for slot in fresh:
        if len(over) <= int(spec['limit']):
            break
        hand[slot] = _deal_face(decl, recent, seed, slot, families[slot], exclude=marked[slot])
        over.remove(slot)
    return hand

def _dealt_mark_keys(decl: dict) -> list[str]:
    return sorted((m['key'] for m in decl.get('marks') or [] if not m.get('asked_only')))

def marks_asked(decl: dict | None, quotable: object) -> list[str]:
    table = {m['key']: list(m['words']) for m in (decl or {}).get('marks') or [] if m.get('words')}
    found = themes_in(quotable, table)
    return [k for k in table if k in found]

def _deal_mark(decl: dict, recent: list[dict], seed: str) -> str:
    keys = _dealt_mark_keys(decl)
    rate = decl.get('mark_rate') or 0
    if not keys or rate <= 0:
        return ''
    roll = int(_hash(seed, 'mark-roll')[:8], 16) / 4294967296
    if roll >= rate:
        return ''
    counts = collections.Counter((parse(r.get('casting')).get('mark') for r in recent))
    return _least_used(keys, counts, seed, 'mark')

def deal(conn: sqlite3.Connection, card: dict, decl: dict, seed: str, mode: str, *, accents_allowed: bool=False, quotable: str='') -> tuple[dict, bool]:
    stored = parse(card.get('casting'))
    sha = brief_sha(card.get('brief'))
    keep = {} if mode == 'rewrite' or stored.get('brief_sha') != sha else stored
    recent = _recent(conn, card, decl)
    record: dict[str, Any] = {}
    if _writing_held(card):
        lane = stored.get('lane') if stored.get('lane') in decl['lanes'] else None
    else:
        lane = keep.get('lane') if keep.get('lane') in decl['lanes'] else _deal_lane(decl, recent, seed)
    if lane:
        record['lane'] = lane
    families = decl.get('face_families') or {}
    if families:
        held = keep.get('face_hand') if isinstance(keep.get('face_hand'), dict) else {}
        record['face_hand'] = {slot: held[slot] if held.get(slot) in table else _deal_face(decl, recent, seed, slot, table) for slot, table in sorted(families.items())}
        record['face_hand'] = _cap_extremes(decl, recent, seed, record['face_hand'], held)
    marks = decl.get('marks') or []
    if marks:
        asked = marks_asked(decl, quotable)
        if asked:
            record['mark'], record['marks_asked'] = ('', asked)
        else:
            mark = keep.get('mark')
            valid = isinstance(mark, str) and (mark == '' or mark in _dealt_mark_keys(decl))
            record['mark'] = mark if valid else _deal_mark(decl, recent, seed)
    if (decl.get('accents') or {}).get('items'):
        held = keep.get('accents')
        known = {i['key'] for i in accent_items(decl)}
        if accents_allowed:
            if isinstance(held, list) and set(held) <= known:
                record['accents'] = list(held)
                record['accent_variant'] = _clean_variants(decl, held, keep.get('accent_variant'))
            else:
                record['accents'], record['accent_variant'] = _deal_accents(decl, recent, seed, quotable, card)
        elif isinstance(stored.get('accents'), list):
            record['accents'] = list(stored['accents'])
            record['accent_variant'] = _clean_variants(decl, stored['accents'], stored.get('accent_variant'))
    if isinstance(stored.get('looks_hand'), list):
        record['looks_hand'] = stored['looks_hand']
    record['brief_sha'] = sha
    return (record, record != {k: stored.get(k) for k in _RECORD_KEYS if k in stored})
_LENGTH_TABLES = {'hair_worn': 'worn_allowed_by_length', 'hair_texture': 'texture_allowed_by_length'}

def accent_items(decl: dict | None) -> list[dict]:
    accents = (decl or {}).get('accents')
    items = accents.get('items') if isinstance(accents, dict) else None
    return [i for i in items or [] if isinstance(i, dict) and i.get('key')]

def _accent_by_key(decl: dict | None) -> dict[str, dict]:
    return {i['key']: i for i in accent_items(decl)}

def accents_asked(decl: dict | None, quotable: object) -> list[str]:
    table = {i['key']: list(i.get('words') or []) for i in accent_items(decl) if not i.get('retired')}
    found = themes_in(quotable, table)
    return [k for k in table if k in found]

def accent_axis_options(item: dict, card: dict, decl: dict) -> list[str]:
    target = item.get('target') or {}
    axis = target.get('axis')
    if not axis:
        return []
    options = [str(o) for o in target.get('options') or []]
    table = decl.get(_LENGTH_TABLES.get(axis, '')) or {} if axis in _LENGTH_TABLES else {}
    allowed = table.get(str(card.get('hair_length') or '').strip())
    return [o for o in options if o in allowed] if allowed else options

def _accent_fits(item: dict, card: dict, decl: dict) -> bool:
    if item.get('retired'):
        return False
    for axis_key, values in (item.get('unless') or {}).items():
        if str(card.get(axis_key) or '').strip() in values:
            return False
    axis = (item.get('target') or {}).get('axis')
    if not axis:
        return True
    if str(card.get(axis) or '').strip():
        return False
    return bool(accent_axis_options(item, card, decl))

def _variants(item: dict) -> list[str]:
    target = item.get('target') or {}
    return [str(v) for v in target.get('variants') or target.get('accessories') or []]

def _clean_variants(decl: dict, keys: list, raw: object) -> dict[str, int]:
    by_key = _accent_by_key(decl)
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key in keys:
        index = raw.get(key)
        if key in by_key and isinstance(index, int) and (not isinstance(index, bool)) and (0 <= index < len(_variants(by_key[key]))):
            out[key] = index
    return out

def _deal_accents(decl: dict, recent: list[dict], seed: str, quotable: str, card: dict) -> tuple[list[str], dict[str, int]]:
    by_key = _accent_by_key(decl)
    asked = [k for k in accents_asked(decl, quotable) if _accent_fits(by_key[k], card, decl)]
    keys: list[str] = asked
    if not asked:
        rate = (decl.get('accents') or {}).get('rate') or 0
        roll = int(_hash(seed, 'accent-roll')[:8], 16) / 4294967296
        pool = [i for i in by_key.values() if _accent_fits(i, card, decl)]
        if pool and roll < rate:
            counts = collections.Counter((k for r in recent for k in parse(r.get('casting')).get('accents') or [] if isinstance(k, str)))
            pick = sorted(pool, key=lambda i: ((counts.get(i['key'], 0) + 1) / float(i.get('weight', 1)), _hash(seed, 'accent', i['key'])))[0]
            keys = [pick['key']]
    variants: dict[str, int] = {}
    for key in keys:
        options = _variants(by_key[key])
        if len(options) < 2:
            if options:
                variants[key] = 0
            continue
        used = collections.Counter(((parse(r.get('casting')).get('accent_variant') or {}).get(key) for r in recent))
        variants[key] = sorted(range(len(options)), key=lambda n: (used.get(n, 0), _hash(seed, 'variant', key, n)))[0]
    return (keys, variants)

def accent_text(decl: dict | None, record: dict | None, key: str) -> str:
    item = _accent_by_key(decl).get(key)
    if not item:
        return ''
    options = _variants(item)
    index = ((record or {}).get('accent_variant') or {}).get(key, 0)
    return options[index] if isinstance(index, int) and 0 <= index < len(options) else ''

def identity_face_texts(decl: dict | None, record: dict | None) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    by_key = _accent_by_key(decl)
    for key in (record or {}).get('accents') or []:
        item = by_key.get(key)
        slot = ((item or {}).get('target') or {}).get('face_slot')
        if item and item.get('kind') == 'identity' and slot:
            text = accent_text(decl, record, key)
            if text:
                out.setdefault(slot, []).append(text)
    return out

def accent_axis_narrow(decl: dict | None, record: dict | None, card: dict) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    by_key = _accent_by_key(decl)
    for key in (record or {}).get('accents') or []:
        item = by_key.get(key)
        axis = ((item or {}).get('target') or {}).get('axis')
        if item and axis:
            options = accent_axis_options(item, card, decl or {})
            if options:
                out[axis] = options
    return out

def designer_entry(looks: dict | None, slot_key: object, theme_name: object) -> dict | None:
    for slot in (looks or {}).get('slots') or []:
        if not isinstance(slot, dict) or slot.get('key') != slot_key or (not slot.get('designer')):
            continue
        if theme_name:
            for theme in slot.get('themes') or []:
                if isinstance(theme, dict) and theme.get('name') == theme_name:
                    return {'otypes': list(theme.get('otypes') or slot.get('otypes') or []), 'palettes': [list(p) for p in theme.get('palettes') or slot.get('palettes') or []], 'hands': look_hands(looks, slot_key, theme_name)}
            return None
        return {'otypes': list(slot.get('otypes') or []), 'palettes': [list(p) for p in slot.get('palettes') or []], 'hands': look_hands(looks, slot_key, None)}
    return None

def styling_accents(decl: dict | None, record: dict | None) -> list[dict]:
    out = []
    by_key = _accent_by_key(decl)
    for key in (record or {}).get('accents') or []:
        item = by_key.get(key)
        if item and item.get('kind') == 'styling':
            out.append({'key': key, 'text': accent_text(decl, record, key), 'words': list(item.get('words') or []), 'look_slots': list(item.get('look_slots') or []), 'themes': list(item.get('themes') or [])})
    return out

def apply_accents(written: dict, decl: dict | None, record: dict | None, brief: object) -> list[str]:
    if not decl or not record or 'accents' not in record:
        return []
    if not any((str(written.get(c) or '').strip() for c in _GEOMETRY_COLUMNS)):
        return []
    slots = {(i.get('target') or {}).get('face_slot') for i in accent_items(decl)} - {None}
    texts = identity_face_texts(decl, record)
    by_key = _accent_by_key(decl)
    notes = []
    for slot in sorted(slots):
        dealt = texts.get(slot, [])
        current = str(written.get(slot) or '').strip()
        if _quoted(written, slot, brief):
            value = current
            for key in record.get('accents') or []:
                item = by_key.get(key) or {}
                text = accent_text(decl, record, key)
                if (item.get('target') or {}).get('face_slot') == slot and (not themes_in(value, {key: list(item.get('words') or [])})) and (not (text and _norm(text) in _norm(value))):
                    value = ', '.join((v for v in (value, text) if v))
        else:
            value = ', '.join(dealt)
        if _norm(value) != _norm(current):
            notes.append(f'{slot} {current!r} decided as {value!r} by the accent deal')
        written[slot] = value
    return notes

def deal_looks(conn: sqlite3.Connection, card: dict, decl: dict, looks: dict, record: dict, seed: str) -> list[str]:
    lane = (record or {}).get('lane')
    types = (looks.get('otypes_by_lane') or {}).get(lane)
    if not isinstance(types, list) or not types:
        return []
    counts: collections.Counter = collections.Counter((_norm(r['otype']) for r in rows(conn, 'SELECT o.otype FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND c.id != ?' + _HOUSE + ' ORDER BY o.created_at DESC LIMIT ?', (card['category'], card['id'], _window(decl)))))
    ranked = sorted(types, key=lambda t: (counts.get(_norm(t), 0), _hash(seed, 'look', t)))
    return ranked[:max(1, int(looks.get('count') or 1))]

def axis_column(looks: dict, category: object) -> tuple[str, str]:
    table = (looks or {}).get('otypes_by_axis')
    key = str(table.get('axis') or '') if isinstance(table, dict) else ''
    if not key:
        return ('', '')
    try:
        for axis in genres.pack(str(category or '')).get('axes') or []:
            if isinstance(axis, dict) and axis.get('key') == key:
                return (key, genres.axis_column(axis))
    except Exception:
        pass
    return (key, key)

def axis_types(looks: dict, card: dict) -> list[str]:
    _key, column = axis_column(looks, card.get('category'))
    value = _norm(card.get(column)) if column else ''
    if not value:
        return []
    for option, types in ((looks.get('otypes_by_axis') or {}).get('rows') or {}).items():
        if _norm(option) == value and isinstance(types, list):
            return [str(t) for t in types]
    return []

def _axis_counts(conn: sqlite3.Connection, card: dict, decl: dict, looks: dict) -> collections.Counter:
    _key, column = axis_column(looks, card.get('category'))
    value = _norm(card.get(column)) if column else ''
    if not value:
        return collections.Counter()
    window = _window(decl)
    found = rows(conn, 'SELECT o.otype AS look_otype, c.* FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND c.id != ?' + _HOUSE + ' ORDER BY o.created_at DESC LIMIT ?', (card['category'], card['id'], window * 4))
    same = [r for r in found if _norm(r.get(column)) == value][:window]
    return collections.Counter((_norm(r['look_otype']) for r in same))

def _slot_theme_types(theme: dict, slot_types: list[str]) -> list[str]:
    own = theme.get('otypes')
    return list(own) if isinstance(own, list) and own else list(slot_types)
_THEME_DASHES = {**dict.fromkeys(map(ord, '‐‑‒'), '-'), **dict.fromkeys(map(ord, '–—―'), ' ')}

def _theme_text(value: object) -> str:
    return _norm(str(value or '').translate(_THEME_DASHES))

def _theme_pattern(word: str) -> re.Pattern[str]:
    spot = '\\s+'.join((re.escape(part) for part in _theme_text(word).split()))
    return re.compile(f'(?<![\\w-]){spot}(?!\\w)')

def themes_in(text: object, table: dict[str, list[str]]) -> set[str]:
    value = _theme_text(text)
    if not value:
        return set()
    return {name for name, words in table.items() if any((_theme_pattern(w).search(value) for w in words))}

def wardrobe2(looks: dict | None) -> bool:
    looks = looks or {}
    if any((k in looks for k in ('theme_window', 'handed_axes', 'palette_neutrals', 'stocking_pool', 'fallback_brief'))):
        return True
    return any((isinstance(slot, dict) and (slot.get('palettes') or slot.get('hands') or any((isinstance(t, dict) and (t.get('palettes') or 'weight' in t) for t in slot.get('themes') or []))) for slot in looks.get('slots') or []))

def _colours_of(row: dict) -> set[str]:
    found = {_norm(row.get('color'))}
    try:
        pieces = json.loads(str(row.get('pieces') or '') or '[]')
    except (TypeError, ValueError):
        pieces = []
    for piece in pieces if isinstance(pieces, list) else []:
        if isinstance(piece, dict):
            found.add(_norm(piece.get('color')))
    return found - {''}

def deal_palette(palettes: list, recent: list[dict], hands_held: list[dict], also: list[list], seed: str, salt: str) -> list[str]:
    rows = [list(p) for p in palettes if isinstance(p, list) and len(p) == 3]
    if not rows:
        return []
    taken = {_norm(p[0]) for p in also}

    def used(p: list) -> int:
        pair = {_norm(p[0]), _norm(p[1])}
        n = sum((1 for r in recent if pair <= _colours_of(r)))
        n += sum((1 for h in hands_held if [_norm(c) for c in h.get('palette') or []][:2] == [_norm(p[0]), _norm(p[1])]))
        n += sum((1 for a in also if [_norm(c) for c in a][:2] == [_norm(p[0]), _norm(p[1])]))
        return n
    open_rows = [p for p in rows if _norm(p[0]) not in taken] or rows
    return sorted(open_rows, key=lambda p: (used(p), _hash(seed, salt, *p)))[0]

def _deal_handed(axis: str, options: list, recent: list[dict], per: int, seed: str, salt: str) -> list[str]:
    counts = collections.Counter((_norm(r.get(axis)) for r in recent))
    ranked = sorted((str(o) for o in options), key=lambda o: (counts.get(_norm(o), 0), _hash(seed, salt, axis, o)))
    return ranked if len(ranked) <= per else ranked[:per]

def look_hands(looks: dict, slot_key: object, theme: object) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for slot in (looks or {}).get('slots') or []:
        if isinstance(slot, dict) and slot.get('key') == slot_key and isinstance(slot.get('hands'), dict):
            out.update({str(a): [str(v) for v in vals] for a, vals in slot['hands'].items() if isinstance(vals, list)})
    out.update(theme_hands(looks, theme))
    return out

def stocking_colour(palette: list, looks: dict, seed: str) -> str:
    pool = [str(c) for c in looks.get('stocking_pool') or []]
    if not pool:
        return ''
    for colour in palette[1:2] + palette[:1] + palette[2:3] if len(palette) == 3 else []:
        if colour in pool:
            return colour
    return sorted(pool, key=lambda c: _hash(seed, 'stocking', c))[0]

def deal_slotted_looks(conn: sqlite3.Connection, card: dict, decl: dict, looks: dict, record: dict, seed: str, *, only_slot: str | None=None, force_themes: dict[str, list[str]] | None=None, force: dict | None=None) -> list[dict]:
    lane = (record or {}).get('lane')
    lane_types = (looks.get('otypes_by_lane') or {}).get(lane)
    if not isinstance(lane_types, list) or not lane_types:
        return []
    w2 = wardrobe2(looks)
    if not w2:
        recent = rows(conn, 'SELECT o.otype, o.brief FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND c.id != ?' + _HOUSE + ' ORDER BY o.created_at DESC LIMIT ?', (card['category'], card['id'], _window(decl)))
        wide = recent
        held_hands: list[dict] = []
    else:
        window = max(_window(decl), int(looks.get('theme_window') or 0))
        wide = [dict(r) for r in rows(conn, 'SELECT o.*, o.card_id AS look_card FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND c.id != ?' + _HOUSE + ' ORDER BY o.created_at DESC LIMIT ?', (card['category'], card['id'], window))]
        recent = wide[:_window(decl)]
        dressed = {r['look_card'] for r in wide}
        held_hands = [h for r in _recent(conn, card, decl) if r.get('id') not in dressed for h in parse(r.get('casting')).get('looks_hand') or [] if isinstance(h, dict)]
    type_counts: collections.Counter = collections.Counter((_norm(r['otype']) for r in recent))
    taken: set[str] = set()
    out: list[dict] = []
    axis_counts: collections.Counter | None = None
    dealt_palettes: list[list] = []
    handed_axes = [str(a) for a in looks.get('handed_axes') or []] if w2 else []
    for slot in looks.get('slots') or []:
        key = str(slot.get('key') or '')
        if only_slot is not None and key != only_slot:
            continue
        counts = type_counts
        if slot.get('from_lane'):
            types = list(lane_types)
        elif slot.get('from_axis'):
            types = axis_types(looks, card)
            if types:
                if axis_counts is None:
                    axis_counts = _axis_counts(conn, card, decl, looks)
                counts = axis_counts
            else:
                types = list(lane_types)
        else:
            types = list(slot.get('otypes') or [])
        look: dict[str, Any] = {'register': str(slot.get('register') or '')}
        themes = [t for t in slot.get('themes') or [] if isinstance(t, dict) and t.get('name')]
        forced = [n for n in (force_themes or {}).get(key) or [] if n in {t['name'] for t in themes}]
        if forced:
            themes = [t for t in themes if t['name'] in forced]
        theme: dict | None = None
        if themes:
            worn_in = {t['name']: {_norm(o) for o in _slot_theme_types(t, types)} for t in themes}
            used: collections.Counter = collections.Counter()
            for r in wide if w2 else recent:
                otype = _norm(r['otype'])
                table = {t['name']: list(t.get('words') or []) for t in themes if otype in worn_in[t['name']]}
                if table:
                    used.update(themes_in(r['brief'], table))
            for h in held_hands:
                if h.get('slot') == key and h.get('theme'):
                    used[h['theme']] += 1
            open_themes = [t for t in themes if set(_slot_theme_types(t, types)) - taken] or themes
            if w2:
                theme = sorted(open_themes, key=lambda t: ((used.get(t['name'], 0) + 1) / float(t.get('weight', 1)), _hash(seed, f'theme:{key}', t['name'])))[0]
            else:
                theme = sorted(open_themes, key=lambda t: (used.get(t['name'], 0), _hash(seed, f'theme:{key}', t['name'])))[0]
            look['theme'] = theme['name']
            types = _slot_theme_types(theme, types)
        free = [t for t in types if t not in taken] or types
        if not free:
            continue
        chosen = (force or {}).get('otype') if only_slot is not None else None
        weights = slot.get('otype_weights') if w2 and isinstance(slot.get('otype_weights'), dict) else None
        if chosen and chosen in types:
            otype = chosen
        elif weights:
            otype = sorted(free, key=lambda t, c=counts: ((c.get(_norm(t), 0) + 1) / float(weights.get(t, 1)), _hash(seed, f'look:{key}', t)))[0]
        else:
            otype = sorted(free, key=lambda t, c=counts: (c.get(_norm(t), 0), _hash(seed, f'look:{key}', t)))[0]
        taken.add(otype)
        entry: dict[str, Any] = {'otype': otype, **look}
        if w2:
            entry['slot'] = key
            palettes = (theme or {}).get('palettes') or slot.get('palettes')
            index = (force or {}).get('palette') if only_slot is not None else None
            if palettes and isinstance(index, int) and (not isinstance(index, bool)) and (0 <= index < len(palettes)):
                entry['palette'] = list(palettes[index])
                dealt_palettes.append(entry['palette'])
            elif palettes:
                palette = deal_palette(palettes, wide, held_hands, dealt_palettes, seed, f'palette:{key}')
                if palette:
                    entry['palette'] = palette
                    dealt_palettes.append(palette)
            narrow = look_hands(looks, key, look.get('theme'))
            handed = {axis: _deal_handed(axis, narrow[axis], wide, 3, seed, f'hand:{key}') for axis in handed_axes if narrow.get(axis)}
            chosen_hands = (force or {}).get('choose') if only_slot is not None else None
            for axis, option in (chosen_hands or {}).items():
                if axis in handed_axes and option in (narrow.get(axis) or []):
                    handed[axis] = [option]
            if handed:
                entry['handed'] = handed
        out.append(entry)
    return out

def theme_words(looks: dict, name: object) -> list[str]:
    for slot in (looks or {}).get('slots') or []:
        for theme in slot.get('themes') or []:
            if isinstance(theme, dict) and theme.get('name') == name:
                return [str(w) for w in theme.get('words') or []]
    return []

def theme_hands(looks: dict, name: object) -> dict[str, list[str]]:
    if not name:
        return {}
    for slot in (looks or {}).get('slots') or []:
        for theme in slot.get('themes') or []:
            if isinstance(theme, dict) and theme.get('name') == name:
                narrow = theme.get('hands')
                if not isinstance(narrow, dict):
                    return {}
                return {str(axis): [str(v) for v in values] for axis, values in narrow.items() if isinstance(values, list)}
    return {}

def mark_text(decl: dict, record: dict) -> str:
    texts = {entry['key']: entry['text'] for entry in decl.get('marks') or []}
    keys = record.get('marks_asked') or [record.get('mark')]
    return ', '.join((texts[k] for k in keys if isinstance(k, str) and k in texts))

def context_key(kind: str, decl: dict | None, record: dict | None, *, gid: object) -> dict | None:
    if not decl or not record or kind not in KINDS or (not genres.casting(gid, kind)):
        return None
    out: dict[str, Any] = {}
    lane = (decl.get('lanes') or {}).get(record.get('lane'))
    if lane:
        fields = genres.CASTING_LANE_FIELDS
        by_kind = decl.get('lane_fields_by_kind') or {}
        chosen = by_kind.get(kind) if kind in by_kind else (decl.get('looks') or {}).get('lane_fields') if kind == 'card_looks' else None
        if isinstance(chosen, list) and chosen:
            fields = tuple((f for f in genres.CASTING_LANE_FIELDS if f in chosen))
        out['lane'] = {f: lane[f] for f in fields if f in lane}
    if kind != 'card_fields':
        return out or None
    hand = record.get('face_hand') if isinstance(record.get('face_hand'), dict) else {}
    face = {slot: list(decl['face_families'][slot][family]) for slot, family in sorted(hand.items()) if family in (decl.get('face_families') or {}).get(slot, {})}
    if face:
        out['face'] = face
    if decl.get('marks') and 'mark' in record:
        out['mark'] = mark_text(decl, record)
    return out or None

def _quoted(written: dict, key: str, brief: object) -> bool:
    quotes = written.get('from_brief') if isinstance(written.get('from_brief'), dict) else {}
    quote = _norm(quotes.get(key))
    return len(quote) >= 3 and quote in _norm(brief)

def family_faults(written: dict, decl: dict | None, record: dict | None, brief: object) -> list[str]:
    if not decl or not record:
        return []
    hand = record.get('face_hand') if isinstance(record.get('face_hand'), dict) else {}
    faults = []
    for slot, family in sorted(hand.items()):
        words = ((decl.get('face_families') or {}).get(slot) or {}).get(family)
        column = genres.CASTING_FACE_SLOTS.get(slot)
        value = _norm(written.get(column)) if column else ''
        if not words or not value:
            continue
        if families_in(value, {family: words}) or _quoted(written, column, brief):
            continue
        faults.append(f'{column} {written.get(column)!r} names none of the words you were dealt for it, {words}, and `from_brief` quotes no words of the brief for it. Build the answer around one of them, with its feature named.')
    return faults

def apply_mark(written: dict, decl: dict | None, record: dict | None, brief: object) -> str:
    if not decl or not record or (not decl.get('marks')) or ('mark' not in record):
        return ''
    if not any((str(written.get(c) or '').strip() for c in _GEOMETRY_COLUMNS)):
        return ''
    if _quoted(written, 'face_mark', brief) and (not record.get('marks_asked')):
        return ''
    decided = mark_text(decl, record)
    if _norm(written.get('face_mark')) == _norm(decided):
        written['face_mark'] = decided
        return ''
    note = f"face_mark {written.get('face_mark')!r} replaced by the dealt mark {decided!r}"
    written['face_mark'] = decided
    return note

def gate_import(value: object, decl: dict | None) -> tuple[str, list[tuple[str, str]]]:
    record = parse(value) if value else {}
    if not record:
        return ('{}', [])
    if not decl:
        return ('{}', [('casting', 'this setting deals no lane, so the deal was dropped')])
    notes: list[tuple[str, str]] = []
    lane = record.get('lane')
    if 'lane' in record and lane not in (decl.get('lanes') or {}):
        return ('{}', [('casting.lane', f'{lane!r} is not a lane this setting declares; the whole deal was dropped and is dealt again on the next write')])
    kept: dict[str, Any] = {'lane': lane} if 'lane' in record else {}
    families = decl.get('face_families') or {}
    hand = record.get('face_hand') if isinstance(record.get('face_hand'), dict) else {}
    cleaned = {}
    for slot, family in hand.items():
        if family in (families.get(slot) or {}):
            cleaned[slot] = family
        else:
            notes.append((f'casting.face_hand.{slot}', f'{family!r} is not a family this setting declares; dropped'))
    if cleaned:
        kept['face_hand'] = cleaned
    mark = record.get('mark')
    if isinstance(mark, str) and (mark == '' or mark in {m['key'] for m in decl.get('marks') or []}):
        kept['mark'] = mark
    elif 'mark' in record:
        notes.append(('casting.mark', f'{mark!r} is not a mark this setting declares; dropped'))
    asked = record.get('marks_asked')
    if isinstance(asked, list):
        known = {m['key'] for m in decl.get('marks') or []}
        stay = [k for k in asked if k in known]
        for key in asked:
            if key not in known:
                notes.append((f'casting.marks_asked.{key}', 'not a mark this setting declares; dropped'))
        if stay:
            kept['marks_asked'] = stay
    accents = record.get('accents')
    if isinstance(accents, list):
        known = _accent_by_key(decl)
        stay = [k for k in accents if k in known]
        for key in accents:
            if key not in known:
                notes.append((f'casting.accents.{key}', 'not an accent this setting declares; dropped'))
        if stay or not accents:
            kept['accents'] = stay
            variants = _clean_variants(decl, stay, record.get('accent_variant'))
            for key, index in (record.get('accent_variant') or {}).items() if isinstance(record.get('accent_variant'), dict) else []:
                if key in stay and variants.get(key) != index:
                    notes.append((f'casting.accent_variant.{key}', 'not a variant this setting declares; dropped'))
            kept['accent_variant'] = variants
    if 'looks_hand' in record:
        notes.append(('casting.looks_hand', 'a looks deal in flight belongs to the catalogue it was made in; dropped'))
    if isinstance(record.get('brief_sha'), str):
        kept['brief_sha'] = record['brief_sha']
    return (json.dumps(kept, ensure_ascii=False, sort_keys=True), notes)

def library_use(conn: sqlite3.Connection, card: dict, window: int) -> tuple[collections.Counter, collections.Counter, collections.Counter]:
    whole_used: collections.Counter = collections.Counter()
    ref_used: collections.Counter = collections.Counter()
    kind_used: collections.Counter = collections.Counter()
    for r in rows(conn, 'SELECT casting FROM cards WHERE category = ? AND id != ?' + _HOUSE_CARDS + ' ORDER BY created_at DESC LIMIT ?', (card['category'], card['id'], window)):
        held = parse(r['casting'])
        hands = held.get('looks_hand') or []
        portrait = held.get('portrait_look')
        if not hands and isinstance(portrait, dict) and portrait.get('library'):
            whole_used[str(portrait['library'])] += 1
        for hand in hands:
            if not isinstance(hand, dict):
                continue
            if hand.get('library'):
                whole_used[str(hand['library'])] += 1
            if hand.get('design'):
                kind_used[str(hand['design'])] += 1
            for ref in hand.get('references') or []:
                ref_used[str(ref)] += 1
    return (whole_used, ref_used, kind_used)

def library_entries(library: dict, card: dict) -> list[dict]:
    entries = [e for e in library.get('entries') or [] if isinstance(e, dict)]
    if not any(('fits' in e for e in entries)):
        return entries
    _, column = axis_column(genres.casting_looks(card.get('category')) or {}, card.get('category'))
    value = _norm(str(card.get(column) or '')) if column else ''
    fitting = [e for e in entries if 'fits' not in e or value in {_norm(str(v)) for v in e.get('fits') or []}]
    return fitting if value and fitting else entries

def deal_library_whole(conn: sqlite3.Connection, card: dict, library: dict, seed: str) -> dict | None:
    entries = library_entries(library, card)
    if not entries:
        return None
    whole_used, _, _ = library_use(conn, card, _library_window(library))
    return copy.deepcopy(sorted(entries, key=lambda e: (whole_used.get(e['id'], 0), _hash(seed, 'library', e['id'])))[0])

def _library_window(library: dict) -> int:
    window = library.get('window', 24)
    return window if isinstance(window, int) and (not isinstance(window, bool)) and (window > 0) else 24

def deal_library_looks(conn: sqlite3.Connection, card: dict, library: dict, seed: str, whole_id: str='') -> list[dict]:
    entries = library_entries(library, card)
    kinds = [str(k) for k in library.get('kinds') or [] if any((e.get('kind') == k for e in entries))]
    if not entries or not kinds:
        return []
    window = _library_window(library)
    wanted = library.get('references', 3)
    wanted = wanted if isinstance(wanted, int) and (not isinstance(wanted, bool)) and (wanted > 0) else 3
    whole_used, ref_used, kind_used = library_use(conn, card, window)
    whole = next((e for e in entries if whole_id and e['id'] == whole_id), None) or sorted(entries, key=lambda e: (whole_used.get(e['id'], 0), _hash(seed, 'library', e['id'])))[0]
    others = {e.get('kind') for e in entries if e['id'] != whole['id']}
    open_kinds = [k for k in kinds if k != whole.get('kind') and k in others] or [k for k in kinds if k in others] or kinds
    kind = sorted(open_kinds, key=lambda k: (kind_used.get(k, 0), _hash(seed, 'design', k)))[0]
    pool = [e for e in entries if e.get('kind') == kind and e['id'] != whole['id']]
    references = sorted(pool, key=lambda e: (ref_used.get(e['id'], 0), _hash(seed, 'reference', e['id'])))[:wanted]
    return [{'source': 'library', 'entry': copy.deepcopy(whole)}, {'source': 'design', 'kind': kind, 'references': copy.deepcopy(references)}]
