from __future__ import annotations
import copy
import hashlib
import json
import re
from .. import genres
from . import intensity, prompt_rules

def on(scene: dict | None) -> bool:
    if not scene:
        return False
    try:
        from . import entity_attributes
        return genres.decks_on(str(scene['category']), entity_attributes.values(scene))
    except Exception:
        return False

def active(conn, scene: dict | None) -> bool:
    if not on(scene):
        return False
    try:
        row = conn.execute('SELECT COUNT(*) FROM scene_cast WHERE scene_id = ?', (scene['id'],)).fetchone()
        return row is not None and int(row[0]) == 1
    except Exception:
        return False

def _parsed(value: object) -> object:
    try:
        return json.loads(value) if isinstance(value, (str, bytes)) and value else value
    except (TypeError, ValueError):
        return None

def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())
LIGHT = 'light'
SITUATION = 'situation'
HANDS_YIELD = 'hands_yield'
ROOM = 'room'
DEAL_FAULTS = '_deal_faults'
_SHA = re.compile('^[0-9a-f]{64}$')

def draws(value: object) -> dict[str, dict]:
    raw = _parsed(value)
    if not isinstance(raw, dict):
        return {}
    out: dict[str, dict] = {}
    for slot in genres.DECK_FRAME_SLOTS:
        entry = raw.get(slot)
        if not (isinstance(entry, dict) and isinstance(entry.get('key'), str) and entry['key'] and (type(entry.get('version')) is int) and _text(entry.get('render'))):
            continue
        kept = {'key': entry['key'], 'version': entry['version'], 'render': entry['render']}
        if slot == LIGHT:
            if not (_text(entry.get('render_close')) and _text(entry.get('location_id')) and isinstance(entry.get('location_sha'), str) and _SHA.match(entry['location_sha'])):
                continue
            kept['render_close'] = entry['render_close']
            kept['location_id'] = entry['location_id']
            kept['location_sha'] = entry['location_sha']
        out[slot] = kept
    return out

def hands_yield(value: object) -> bool:
    raw = _parsed(value)
    return isinstance(raw, dict) and raw.get(HANDS_YIELD) is True

def _room_of(entry: object) -> 'tuple[str, str] | None':
    if isinstance(entry, dict) and _text(entry.get('location_id')) and isinstance(entry.get('location_sha'), str) and _SHA.match(entry['location_sha']):
        return (entry['location_id'], entry['location_sha'])
    return None

def hands_room(value: object) -> 'tuple[str, str] | None':
    raw = _parsed(value)
    if not isinstance(raw, dict):
        return None
    return _room_of(raw.get(ROOM)) or _room_of(raw.get(LIGHT))

def location_sha(text: object) -> str:
    return hashlib.sha256(' '.join(str(text or '').split()).encode('utf-8')).hexdigest()

def rebind_light(value: object, location_map: dict) -> object:
    raw = _parsed(value)
    if not isinstance(raw, dict) or not any((isinstance(raw.get(s), dict) for s in (LIGHT, ROOM))):
        return value
    kept = dict(raw)
    for slot in (LIGHT, ROOM):
        if not isinstance(kept.get(slot), dict):
            continue
        new_id = location_map.get(str(kept[slot].get('location_id') or ''))
        if new_id:
            kept[slot] = {**kept[slot], 'location_id': new_id}
        else:
            kept.pop(slot)
    return json.dumps(kept, ensure_ascii=False) if kept else '{}'

def portable(value: object) -> dict[str, dict]:
    return {slot: entry for slot, entry in draws(value).items() if slot in genres.DECK_PORTABLE_SLOTS}

def scene_record(value: object) -> dict:
    raw = _parsed(value)
    if not isinstance(raw, dict):
        return {}
    out: dict = {}
    sit = raw.get(SITUATION)
    if isinstance(sit, dict) and _text(sit.get('key')) and (type(sit.get('version')) is int) and (sit['version'] >= 1):
        out[SITUATION] = {'key': sit['key'], 'version': sit['version']}
        if isinstance(sit.get('routed'), dict):
            out[SITUATION]['routed'] = sit['routed']
    light = raw.get(LIGHT)
    if isinstance(light, dict) and _text(light.get('key')) and (type(light.get('version')) is int) and (light['version'] >= 1) and _text(light.get('render')) and _text(light.get('render_close')):
        out[LIGHT] = {'key': light['key'], 'version': light['version'], 'render': light['render'], 'render_close': light['render_close']}
    facts = raw.get('_facts')
    if isinstance(facts, dict) and _text(facts.get('place')) and isinstance(facts.get('location_sha'), str) and _SHA.match(facts['location_sha']):
        out['_facts'] = {'place': facts['place'], 'location_sha': facts['location_sha']}
    for name in ('_faults', DEAL_FAULTS):
        faults = raw.get(name)
        if isinstance(faults, list) and any((isinstance(f, str) for f in faults)):
            out[name] = [f for f in faults if isinstance(f, str)]
    return out

def deal_record(value: object) -> str:
    rec = scene_record(value)
    if SITUATION not in rec:
        return '{}'
    return json.dumps({k: rec[k] for k in (SITUATION, LIGHT, '_facts') if k in rec}, ensure_ascii=False)

def scene_slots(value: object) -> dict[str, str]:
    rec = scene_record(value)
    return {slot: rec[slot]['key'] for slot in (SITUATION, LIGHT) if slot in rec}

def redirect(value: object, location_text: object) -> tuple[dict, list[str]]:
    rec = scene_record(value)
    if SITUATION not in rec:
        return ({}, [])
    if (rec.get('_facts') or {}).get('location_sha') == location_sha(location_text):
        return ({k: rec[k] for k in (SITUATION, LIGHT, '_facts') if k in rec}, [])
    return ({}, [f"the primary location changed after the {rec[SITUATION]['key']!r} situation was dealt; the situation and its light are cleared"])
DEAL_SEPARATOR = '\x03'
FACE = 'face'

def settled(genre: str, composure: object) -> bool:
    try:
        hit = genres.composure_rung(genre, str(composure or ''))
        if hit is None:
            return False
        key = str(hit.get('key') or '')
        return bool(key) and key in {genres.composure_ceiling(genre), genres.composure_baseline(genre)} - {''}
    except Exception:
        return False

def face_yields(genre: str, composure: object) -> bool:
    if settled(genre, composure):
        return True
    try:
        hit = genres.composure_rung(genre, str(composure or ''))
        if hit is None or hit.get('once') is True:
            return False
        words = hit.get('words')
        return isinstance(words, list) and bool(words)
    except Exception:
        return False

def face_state(genre: str, camera: str) -> str:
    if genres.has_headless_crops(genre):
        return intensity.face_state_by_scale(camera)
    return intensity.face_state(camera)

def face_frame(genre: str, frame: dict) -> bool:
    if frame.get('freedom') or str(frame.get('brief') or '').strip():
        return False
    if not face_yields(genre, frame.get('composure')):
        return False
    camera = str(frame.get('camera') or '')
    if not prompt_rules.shows_face(camera):
        return False
    return face_state(genre, camera) == intensity.FACE_SUBJECT

def _passes(card: dict, filters: list, facts: dict) -> bool:
    for field, op, fact in filters:
        have = card.get(field)
        want = facts.get(fact)
        if want is None:
            return False
        if op == 'contains':
            if not isinstance(have, list) or want not in have:
                return False
        elif op == 'equals':
            if have != want:
                return False
        elif op == 'in':
            if not isinstance(want, (list, tuple, set, frozenset)) or have not in want:
                return False
        else:
            return False
    return True

def deal_faces(genre: str, seed: str, frames: list[dict], *, cast_count: int, taken: 'set[str] | frozenset[str]'=frozenset(), recent: 'dict[str, int] | None'=None) -> tuple[dict[int, dict], list[str], dict]:
    deck = next((d for d in genres.flow_decks(genre) if d.get('slot') == FACE and d.get('stage') == 'after_plan'), None)
    if deck is None or deck.get('retired') is True or cast_count != 1:
        return ({}, [], {})
    record = {'deck': str(deck['key']), 'version': int(deck['version'])}
    cards, fault = genres.load_deck(genre, str(deck['key']))
    if fault:
        return ({}, [fault], record)
    filters = [f for f in deck.get('filters') or [] if isinstance(f, list) and len(f) == 3]
    unique = deck.get('unique_in_set') is True
    memory = recent if deck.get('memory') is True else None
    used = set(taken)
    draws: dict[int, dict] = {}
    faults: list[str] = []
    for index, frame in enumerate(frames):
        if not face_frame(genre, frame):
            continue
        rung = frame.get('rung')
        pool = [c for c in cards if isinstance(c.get('render'), str) and c['render'].strip() and (not (unique and str(c['key']) in used)) and _passes(c, filters, {'rung': rung})]
        if not pool:
            note = f"deck {record['deck']!r} has no card left for rung {rung}; the frame keeps the beat's face"
            if note not in faults:
                faults.append(note)
            continue
        pool.sort(key=lambda c: (genres.recency_rank(memory, c['key']), hashlib.sha256(f"{seed}{DEAL_SEPARATOR}{c['key']}".encode('utf-8')).hexdigest()))
        card = pool[0]
        used.add(str(card['key']))
        draws[index] = {'key': str(card['key']), 'version': record['version'], 'render': str(card['render'])}
    return (draws, faults, record)
HAND_SEPARATOR = '\x04'

def lead_deck(genre: str) -> dict | None:
    return next((d for d in genres.flow_decks(genre) if d.get('stage') == 'director_hand' and 'hand' in d), None)

def _paired(genre: str, lead: dict) -> dict | None:
    pairs = lead.get('pairs')
    return genres.flow_deck(genre, pairs['deck']) if isinstance(pairs, dict) else None

def _rank(seed: str, memory: 'dict[str, int] | None', card: dict) -> tuple:
    return (genres.recency_rank(memory, card['key']), hashlib.sha256(f"{seed}{HAND_SEPARATOR}{card['key']}".encode('utf-8')).hexdigest())

def deck_facts_for(genre: str, deck_key: str, *, ceiling: object, rulebook: object) -> dict:
    entry = genres.rulebook_decks(genre, rulebook).get(deck_key)
    out: dict = {}
    for name, decl in genres.deck_facts(genre).items():
        source = decl.get('source')
        if source == 'ceiling':
            try:
                out[name] = max(1, min(genres.LADDER_RUNGS, int(ceiling)))
            except (TypeError, ValueError):
                pass
        elif source == 'rulebook_kinds' and entry is not None and ('kinds' in entry):
            out[name] = list(entry['kinds'])
        elif source == 'rulebook_settings' and entry is not None and ('settings' in entry):
            out[name] = list(entry['settings'])
        elif source == 'constant':
            out[name] = decl.get('value')
    return out

def deal_hand(genre: str, seed: str, *, ceiling: object, rulebook: object, cast_count: int, recent: 'dict[str, dict[str, int]] | None'=None) -> tuple[list[dict], list[str], dict]:
    lead = lead_deck(genre)
    if lead is None or cast_count != 1:
        return ([], [], {})
    paired = _paired(genre, lead)
    record: dict = {'deck': str(lead['key']), 'version': int(lead['version'])}
    if paired is not None:
        record['paired'] = {'deck': str(paired['key']), 'version': int(paired['version'])}
    decks = [lead] + ([paired] if paired is not None else [])
    gated = [d for d in decks if d.get('rulebook_gated') is True]
    entries = genres.rulebook_decks(genre, rulebook)
    if any((d['key'] not in entries for d in gated)):
        return ([], [], record)
    cards, fault = genres.load_deck(genre, lead['key'])
    if fault:
        return ([], [fault], record)
    partners: dict[str, dict] = {}
    if paired is not None:
        partner_cards, fault = genres.load_deck(genre, paired['key'])
        if fault:
            return ([], [fault], record)
        partners = {str(c['key']): c for c in partner_cards}
    lead_filters = [f for f in lead.get('filters') or [] if isinstance(f, list) and len(f) == 3]
    lead_facts = deck_facts_for(genre, lead['key'], ceiling=ceiling, rulebook=rulebook)
    paired_filters = [f for f in paired.get('filters') or [] if isinstance(f, list) and len(f) == 3] if paired is not None else []
    paired_facts = deck_facts_for(genre, paired['key'], ceiling=ceiling, rulebook=rulebook) if paired is not None else {}
    memory = recent or {}
    lead_memory = memory.get(lead['slot']) if lead.get('memory') is True else None
    paired_memory = memory.get(paired['slot']) if paired is not None and paired.get('memory') is True else None
    field = (lead.get('pairs') or {}).get('field')
    spread = lead.get('spread')
    ranked: list[dict] = []
    for card in sorted((c for c in cards if _passes(c, lead_filters, lead_facts)), key=lambda c: _rank(seed, lead_memory, c)):
        item: dict = {'situation': copy.deepcopy(card), 'light': None}
        if paired is not None:
            listed = card.get(field) if isinstance(card.get(field), list) else []
            options = [partners[k] for k in listed if isinstance(k, str) and k in partners and _passes(partners[k], paired_filters, paired_facts)]
            if not options:
                continue
            options.sort(key=lambda c: _rank(seed, paired_memory, c))
            item['light'] = copy.deepcopy(options[0])
        ranked.append(item)
    if not ranked:
        return ([], [f"deck {lead['key']!r} has no card left for ceiling {ceiling!r} under this rulebook; the set plans without one"], record)
    hand: list[dict] = []
    seen: set = set()
    for item in ranked:
        if len(hand) >= int(lead['hand']):
            break
        value = item['situation'].get(spread) if isinstance(spread, str) else None
        if isinstance(spread, str) and value in seen:
            continue
        seen.add(value)
        hand.append(item)
    for item in ranked:
        if len(hand) >= int(lead['hand']):
            break
        if not any((item is h for h in hand)):
            hand.append(item)
    return (hand, [], record)

def route(genre: str, deck_key: str, kind: str, card: object) -> dict:
    try:
        deck = genres.flow_deck(genre, deck_key) or {}
        fields = (deck.get('routes') or {}).get(kind) or []
        return {f: copy.deepcopy(card[f]) for f in fields if isinstance(card, dict) and f in card}
    except Exception:
        return {}

def brief_names_task(genre: str, brief: object) -> bool:
    text = str(brief or '')
    if not text.strip():
        return False
    try:
        if prompt_rules.brief_names_worn(text, genres.brief_worn(genre)):
            return False
        phrases = (lead_deck(genre) or {}).get('named_task') or []
        if not isinstance(phrases, list):
            return False
        return any((prompt_rules.contains_phrase(text, phrase) for phrase in phrases if isinstance(phrase, str)))
    except Exception:
        return False

def excluded_shapes(genre: str) -> frozenset[str]:
    lead = lead_deck(genre)
    return frozenset((str(s).strip().lower() for s in (lead or {}).get('excludes_shapes') or []))

def shape_excluded(genre: str, shape: object) -> bool:
    return str(shape or '').strip().lower() in excluded_shapes(genre)

def resolve_answer(genre: str, hand: list[dict], answer: object) -> dict:
    out = {'status': 'missing', 'key': '', 'place': '', 'item': None, 'faults': []}
    lead = lead_deck(genre)
    spec = (lead or {}).get('answer') if lead else None
    if not lead or not isinstance(spec, dict):
        return out
    deck = str(lead['key'])
    given = answer.get(spec['field']) if isinstance(answer, dict) else None
    agrees = spec.get('agrees') if isinstance(spec.get('agrees'), dict) else None
    fact = genres.deck_facts(genre).get(agrees['fact']) if agrees else None
    if fact:
        said = answer.get(fact['field']) if isinstance(answer, dict) else None
        if isinstance(said, str) and said.strip():
            vocab, _fault = genres.deck_vocab(genre, agrees['fact'])
            said = said.strip().lower()
            out['place'] = said if said in vocab else str(fact['other'])
    if not isinstance(given, str) or not given.strip():
        out['faults'].append(f"deck {deck!r}: the director's answer carries no {spec['field']!r}; nothing is stored")
        return out
    key = given.strip().lower()
    out['key'] = key
    if key == genres.DECK_NONE_ANSWER:
        out['status'] = 'none'
        return out
    item = next((h for h in hand if str(h['situation']['key']).lower() == key), None)
    if item is None:
        out['status'] = 'fault'
        if fact:
            out['place'] = str(fact['other'])
        out['faults'].append(f'deck {deck!r}: the director chose {key!r}, which is not in the hand; nothing is stored')
        return out
    if agrees:
        card_value = str(item['situation'].get(agrees['card_field']) or '').strip().lower()
        if out['place'] != card_value:
            out['status'] = 'fault'
            out['faults'].append(f"deck {deck!r}: the director chose {key!r} and named {out['place'] or 'no value'!r} where the card holds {card_value!r}; nothing is stored")
            return out
    out['status'] = 'chosen'
    out['item'] = item
    return out

def build_scene_record(genre: str, item: dict, *, place: str, location_text: object) -> dict:
    lead = lead_deck(genre) or {}
    card = item['situation']
    rec: dict = {SITUATION: {'key': str(card['key']), 'version': int(lead.get('version') or 1)}}
    routed = route(genre, str(lead.get('key') or ''), 'scene_beats', card)
    if routed:
        rec[SITUATION]['routed'] = routed
    light = item.get('light')
    paired = _paired(genre, lead) if lead else None
    if isinstance(light, dict) and paired is not None:
        rec[LIGHT] = {'key': str(light['key']), 'version': int(paired['version']), 'render': str(light.get('render') or ''), 'render_close': str(light.get('render_close') or '')}
    rec['_facts'] = {'place': place, 'location_sha': location_sha(location_text)}
    return scene_record(rec)
import logging
logger = logging.getLogger(__name__)

def replan_record(value: object) -> str:
    out = json.loads(deal_record(value))
    faults = scene_record(value).get(DEAL_FAULTS)
    if faults:
        out[DEAL_FAULTS] = faults
    return json.dumps(out, ensure_ascii=False) if out else '{}'

def standing(record: dict, location: object) -> bool:
    try:
        text = location['description'] if location is not None else ''
    except (KeyError, IndexError, TypeError):
        return False
    facts = record.get('_facts') if isinstance(record, dict) else None
    return bool(SITUATION in (record or {}) and isinstance(text, str) and text.strip() and isinstance(facts, dict) and (facts.get('location_sha') == location_sha(text)))

def _gate_passes(genre: str, style: object, light_key: object, ceiling: object) -> bool:
    lead = lead_deck(genre)
    paired = _paired(genre, lead) if lead else None
    if lead is None or paired is None:
        return False
    entries = genres.rulebook_decks(genre, style)
    if any((d.get('rulebook_gated') is True and d['key'] not in entries for d in (lead, paired))):
        return False
    cards, fault = genres.load_deck(genre, paired['key'])
    card = next((c for c in cards if str(c.get('key')) == str(light_key)), None)
    if fault or card is None:
        return False
    filters = [f for f in paired.get('filters') or [] if isinstance(f, list) and len(f) == 3]
    return _passes(card, filters, deck_facts_for(genre, paired['key'], ceiling=ceiling, rulebook=style))

def _light_fault(record: dict) -> str:
    return f"the light dealt with the {record[SITUATION]['key']!r} situation fails the rulebook of this set as it reads now. The situation stands and the frames print the rung's own light"

def deals_situation(genre: str, style: object) -> bool:
    lead = lead_deck(genre)
    if lead is None:
        return False
    return lead.get('rulebook_gated') is not True or lead['key'] in genres.rulebook_decks(genre, style)

def _stored_item(genre: str, record: dict) -> dict | None:
    lead = lead_deck(genre)
    if lead is None or SITUATION not in record:
        return None
    cards, fault = genres.load_deck(genre, lead['key'])
    card = next((c for c in cards if str(c.get('key')) == record[SITUATION]['key']), None)
    if fault or card is None:
        return None
    light = None
    paired = _paired(genre, lead)
    if paired is not None and LIGHT in record:
        partners, fault = genres.load_deck(genre, paired['key'])
        light = next((copy.deepcopy(c) for c in partners if not fault and str(c.get('key')) == record[LIGHT]['key']), None)
    return {'situation': copy.deepcopy(card), 'light': light}

def hand_context(genre: str, hand: list[dict]) -> list[dict]:
    lead = lead_deck(genre)
    if lead is None:
        return []
    paired = _paired(genre, lead)
    out: list[dict] = []
    for item in hand:
        entry = {'key': str(item['situation']['key']), **route(genre, lead['key'], 'scene_direction', item['situation'])}
        if paired is not None and isinstance(item.get('light'), dict):
            entry['light'] = route(genre, paired['key'], 'scene_direction', item['light'])
        out.append(entry)
    return out

def director_hand(conn, scene: dict, *, location_text: object, location_given: bool, rewrite: bool, recent: 'dict[str, dict[str, int]] | None'=None) -> dict:
    genre = scene['category']
    lead = lead_deck(genre)
    out: dict = {'active': False, 'hand': [], 'kept': None, 'faults': [], 'touch': True}
    if lead is None or not on(scene):
        return out
    out['active'] = True
    if not active(conn, scene):
        out['touch'] = False
        return out
    stored = {} if rewrite else scene_record(scene['deck_draws'])
    if not deals_situation(genre, scene['style']):
        if SITUATION in stored:
            out['faults'].append(f"the rulebook of this set deals no situations. The stored {stored[SITUATION]['key']!r} situation and its light are cleared")
        return out
    if SITUATION in stored:
        kept, faults = redirect(stored, location_text)
        out['faults'] += faults
        if kept:
            item = _stored_item(genre, kept)
            if item is not None:
                if LIGHT in kept and (not _gate_passes(genre, scene['style'], kept[LIGHT]['key'], scene['intensity'])):
                    kept = {k: v for k, v in kept.items() if k != LIGHT}
                    item['light'] = None
                    out['faults'].append(_light_fault(kept))
                out['hand'], out['kept'] = ([item], kept)
                return out
            out['faults'].append(f"the stored situation {stored[SITUATION]['key']!r} is no longer in its deck; the situation and its light are cleared")
    if location_given:
        return out
    if brief_names_task(genre, scene.get('brief')):
        return out
    hand, faults, _record = deal_hand(genre, genres.deal_seed(scene['id'], scene['deal_salt']), ceiling=scene['intensity'], rulebook=scene['style'], cast_count=1, recent=recent)
    out['hand'] = hand
    out['faults'] += faults
    return out

def settle(genre: str, prepared: dict, answer: object, *, shape: object, location_text: object) -> tuple[dict | None, list[str]]:
    faults = list(prepared['faults'])
    if not prepared.get('active') or not prepared.get('touch', True):
        return (None, faults)
    parts: dict = {}
    if prepared.get('kept'):
        parts = {k: prepared['kept'][k] for k in (SITUATION, LIGHT, '_facts') if k in prepared['kept']}
    elif prepared.get('hand'):
        res = resolve_answer(genre, prepared['hand'], answer)
        faults += res['faults']
        if res['status'] == 'chosen':
            if not str(location_text or '').strip():
                faults.append(f"the director chose {res['key']!r} and wrote no location for it; nothing is stored")
            else:
                parts = {k: v for k, v in build_scene_record(genre, res['item'], place=res['place'], location_text=location_text).items()}
    if parts and shape_excluded(genre, shape):
        faults.append(f'the {str(shape).strip().lower()!r} shape leaves no room for a situation; the situation is dropped and the shape stands')
        parts = {}
    return (parts, faults)

def write_deal(conn, scene_id: str, parts: 'dict | None', faults: list[str]) -> None:
    row = conn.execute('SELECT deck_draws FROM scenes WHERE id = ?', (scene_id,)).fetchone()
    raw = _parsed(row['deck_draws'] if row is not None else '{}')
    current = dict(raw) if isinstance(raw, dict) else {}
    if parts is not None:
        for key in (SITUATION, LIGHT, '_facts'):
            current.pop(key, None)
        current.update(parts)
    current.pop(DEAL_FAULTS, None)
    if faults:
        current[DEAL_FAULTS] = list(faults)
    text = json.dumps(current, ensure_ascii=False) if current else '{}'
    if text != (row['deck_draws'] if row is not None else '{}'):
        conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (text, scene_id))

def standing_record(conn, scene: dict) -> tuple[dict, list[str]]:
    try:
        genre = scene['category']
        if lead_deck(genre) is None or not active(conn, scene):
            return ({}, [])
        row = conn.execute('SELECT deck_draws FROM scenes WHERE id = ?', (scene['id'],)).fetchone()
        record = scene_record(row['deck_draws'] if row is not None else '{}')
        if SITUATION not in record:
            return ({}, [])
        if not deals_situation(genre, scene['style']):
            return ({}, ['the rulebook of this set deals no situations; the stored situation is not used'])
        from . import assembly
        if not standing(record, assembly.planned_location(conn, scene['id'])):
            return ({}, [f"the room changed after the {record[SITUATION]['key']!r} situation was dealt; the plan runs without it"])
        kept = {k: record[k] for k in (SITUATION, LIGHT, '_facts') if k in record}
        if LIGHT in kept and (not _gate_passes(genre, scene['style'], kept[LIGHT]['key'], scene['intensity'])):
            kept.pop(LIGHT)
            return (kept, [_light_fault(kept)])
        return (kept, [])
    except Exception:
        logger.warning('decks.standing_record failed for scene=%s', scene.get('id'), exc_info=True)
        return ({}, [])

def situation_spine(routed: object) -> str:
    if not isinstance(routed, dict):
        return ''
    steps = routed.get('steps')
    if not isinstance(steps, list):
        return ''
    seeds: list[str] = []
    for step in steps:
        if isinstance(step, dict):
            seed = str(step.get('seed') or '').strip()
        else:
            seed = str(step or '').strip()
        if seed:
            seeds.append(seed)
    return ' → '.join(seeds)

def planner_context(genre: str, record: dict) -> dict:
    lead = lead_deck(genre)
    if lead is None or SITUATION not in record:
        return {}
    ctx: dict = {}
    dealt = [SITUATION]
    routed = record[SITUATION].get('routed')
    if routed:
        ctx[SITUATION] = copy.deepcopy(routed)
    paired = _paired(genre, lead)
    if paired is not None and LIGHT in record:
        dealt.append(LIGHT)
        fields = route(genre, paired['key'], 'scene_beats', record[LIGHT])
        if fields:
            ctx[LIGHT] = fields
    ctx[genres.DECK_DEALT_KEY] = dealt
    return ctx

def freeze(conn, scene_id: str, image_id: str, *, source: object=None) -> None:
    try:
        scene = conn.execute('SELECT * FROM scenes WHERE id = ?', (scene_id,)).fetchone()
        image = conn.execute('SELECT * FROM images WHERE id = ?', (image_id,)).fetchone()
        if scene is None or image is None or (not active(conn, dict(scene))):
            return
        scene = dict(scene)
        genre = scene['category']
        current_text = image['deck_draws'] if 'deck_draws' in image.keys() else '{}'
        current = _parsed(current_text)
        base = dict(current) if isinstance(current, dict) else {}
        if source is not None:
            base = {slot: entry for slot, entry in draws(source).items() if slot != LIGHT}
        for key in (LIGHT, HANDS_YIELD, ROOM):
            base.pop(key, None)
        record = scene_record(scene['deck_draws'])
        lead = lead_deck(genre)
        if lead is not None and SITUATION in record and deals_situation(genre, scene['style']):
            from . import assembly
            room = assembly.resolved_location(conn, scene_id, image['location_id'])
            if standing(record, room):
                bound = {'location_id': str(room['id']), 'location_sha': location_sha(room['description'])}
                base[HANDS_YIELD] = True
                base[ROOM] = bound
                if _paired(genre, lead) is not None and LIGHT in record and _gate_passes(genre, scene['style'], record[LIGHT]['key'], scene['intensity']):
                    base[LIGHT] = {**{k: record[LIGHT][k] for k in ('key', 'version', 'render', 'render_close')}, **bound}
        text = json.dumps(base, ensure_ascii=False) if base else '{}'
        if text != (current_text or '{}'):
            conn.execute('UPDATE images SET deck_draws = ? WHERE id = ?', (text, image_id))
    except Exception:
        logger.warning('decks.freeze failed for image=%s', image_id, exc_info=True)

def refreeze(conn, scene_id: str) -> None:
    try:
        ids = [r['id'] for r in conn.execute('SELECT id FROM images WHERE scene_id = ? ORDER BY position', (scene_id,)).fetchall()]
    except Exception:
        return
    for image_id in ids:
        freeze(conn, scene_id, image_id)
