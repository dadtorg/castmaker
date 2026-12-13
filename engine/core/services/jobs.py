from __future__ import annotations
import asyncio
import collections
import contextvars
import functools
import hashlib
import logging
import os
import json
import random
import re
import secrets
import sqlite3
import time
import unicodedata
from typing import Any, Callable
from contextlib import nullcontext
from ..db import BUSY_TIMEOUT_JOB_MS, BUSY_TIMEOUT_WORKER_MS, connect, new_id, now_iso, one, render_dir, rows
from ..providers.base import RenderProvider, WriterProvider
from .. import genres, errors
from ..pack_contracts import UnsupportedCapability
from . import age_gate, assembly, casting_deal, decks as decks_service, engines, intensity, key_art, prompt_rules, revise_notes, sheet, writer_prompts, package_jobs, render_specs, writer_configuration, job_capabilities, spec_check, outfit_rows, prompt_repair, lab_writers, designer, moderation, look_picker
from .render_actions import declared_actions_json, merged_actions_json
from .worker_threads import proxy as owner_proxy, run_worker

def log_framing_faults(text: str, image_id: str, where: str) -> None:
    for fault in prompt_rules.find_framing_faults(text):
        logger.warning('%s %s: %s', where, image_id, fault)

def _row_actions(row) -> str:
    try:
        value = row['actions']
    except (IndexError, KeyError, TypeError):
        return '[]'
    return value if isinstance(value, str) and value.strip() else '[]'

def _has(row, column: str) -> bool:
    try:
        row[column]
        return True
    except (IndexError, KeyError, TypeError):
        return False
from . import soul as soul_service
logger = logging.getLogger('app.jobs')
_JOB_WRITER: contextvars.ContextVar = contextvars.ContextVar('job_writer', default=None)
_PROMPT_VARIANT: contextvars.ContextVar = contextvars.ContextVar('prompt_variant', default='')

def _carry_writer(payload: dict, into: dict) -> dict:
    named = (payload or {}).get(lab_writers.PAYLOAD_KEY)
    if named:
        into[lab_writers.PAYLOAD_KEY] = named
    return into
LANE_LIMITS = {'writer': int(os.environ.get('WRITER_LANE_WORKERS', '16')), 'render': 5, 'lab': 1}
RENDER_LANE_OWNER = 'app'

def _owned_lanes() -> dict[str, int]:
    if RENDER_LANE_OWNER == 'farm':
        return {lane: n for lane, n in LANE_LIMITS.items() if lane not in ('render', 'lab')}
    return dict(LANE_LIMITS)
_LANE_KINDS: dict[str, tuple[str, ...]] = {'render': ('image_render', 'portrait_render', 'outfit_render'), 'lab': ('lab_render',)}
_FARM_CLAIMED_KINDS: frozenset[str] = frozenset({'image_render', 'portrait_render', 'outfit_render', 'writer_lab_render', 'lab_render'})

def orphan_kinds(owned: dict[str, int] | None=None) -> dict[str, list[str]]:
    have = _owned_lanes() if owned is None else owned
    out: dict[str, list[str]] = {}
    for lane, kinds in _LANE_KINDS.items():
        if lane in have:
            continue
        stranded = [k for k in kinds if k not in _FARM_CLAIMED_KINDS]
        if stranded:
            out[lane] = stranded
    return out
PRIORITY_INTERACTIVE = 0
PRIORITY_LAB = 50
PRIORITY_RESEARCH = 100
PRIORITY_NORMAL = 500
PRIORITY_BACKFILL = 900

def claim_next(conn: sqlite3.Connection, lane: str, free_engines: set[str] | None=None) -> dict | None:
    if free_engines is None:
        job = one(conn, "SELECT * FROM jobs WHERE lane = ? AND state = 'queued' ORDER BY priority, created_at, rowid LIMIT 1", (lane,))
    else:
        placeholders = ','.join(('?' for _ in free_engines)) or "''"
        job = one(conn, f"SELECT * FROM jobs WHERE lane = ? AND state = 'queued' AND (engine = '' OR engine IN ({placeholders})) ORDER BY priority, created_at, rowid LIMIT 1", (lane, *sorted(free_engines)))
    if job is None:
        return None
    try:
        cur = conn.execute("UPDATE jobs SET state = 'running', started_at = ? WHERE id = ? AND state = 'queued' RETURNING *", (now_iso(), job['id']))
        claimed = cur.fetchone()
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    if claimed is None:
        return None
    return dict(claimed)
CARD_OVERRIDABLE = ('look', 'heritage', 'hair_color', 'hair_length', 'build', 'bust', 'groom', 'char_class', 'gender', 'hair_texture', 'hair_worn')
CARD_RETIRED = ('hair_cut', 'hair_fringe')
CARD_FACE_SLOTS = assembly.FACE_SLOTS
_ANCHOR_ORDER = assembly.FACE_SLOTS

def _compose_anchor(written: dict) -> str:
    return assembly.join_face_slots(written)

def _face_ledger(rows_: list[dict]) -> dict[str, list[str]]:
    out: dict[str, set[str]] = {}
    for row in rows_:
        for slot in CARD_FACE_SLOTS:
            value = ' '.join(str(row.get(slot) or '').split()).strip().lower()
            if value:
                out.setdefault(slot, set()).add(value)
    return {k: sorted(v) for k, v in sorted(out.items())}
_CLASH_SLOTS = tuple((s for s in CARD_FACE_SLOTS if s not in ('face_eyes', 'face_mouth', 'face_mark', 'face_hardware')))

def _face_clash(written: dict, wall: list[dict]) -> str:
    mine = {slot: ' '.join(str(written.get(slot) or '').split()).strip().lower() for slot in _CLASH_SLOTS}
    if not any(mine.values()):
        return ''
    for row in wall:
        shared = [slot for slot, value in mine.items() if value and value == ' '.join(str(row.get(slot) or '').split()).strip().lower()]
        if len(shared) >= 2:
            detail = '; '.join((f'{slot} {mine[slot]!r}' for slot in shared))
            return f"This face is already on the wall — {row.get('name') or 'another card'} has the same {detail}. Two features matching another card makes them the same casting. Change at least two of them."
    return ''
_FACE_SLOT_NOUNS = {'face_silhouette': ('face',), 'face_eyes': ('eyes',), 'face_mouth': ('mouth', 'lips'), 'face_jaw': ('jaw', 'jawline', 'chin'), 'face_nose': ('nose',)}

def _face_missing_noun(written: dict) -> str:
    missing = [slot for slot, nouns in _FACE_SLOT_NOUNS.items() if (value := ' '.join(str(written.get(slot) or '').split()).lower()) and (not any((re.search(f'\\b{noun}\\b', value) for noun in nouns)))]
    if not missing:
        return ''
    detail = '; '.join((f"{slot} {' '.join(str(written.get(slot) or '').split())!r} (needs {' or '.join((repr(n) for n in _FACE_SLOT_NOUNS[slot]))})" for slot in missing))
    return f'These face answers name no feature, so they reach the photograph as bare adjectives with nothing to attach to — {detail}. Each geometry answer must contain its own noun.'
CARD_WRITER_OWNED = ('hair', 'anchor') + CARD_FACE_SLOTS
CARD_WRITABLE = CARD_OVERRIDABLE + CARD_WRITER_OWNED
CARD_VISIBLE = CARD_OVERRIDABLE + CARD_RETIRED + CARD_WRITER_OWNED
CARD_NAME_MAX = 90

def _writer_may_name(card: dict) -> bool:
    return not (card['name'] or '').strip()

def _first_word(name: object) -> str:
    words = str(name or '').split()
    return words[0] if words else ''

def _wall_first_names(wall: list[dict]) -> dict[str, str]:
    taken: dict[str, str] = {}
    for row in wall:
        first = _first_word(row.get('name'))
        if first:
            taken.setdefault(first.casefold(), first)
    return taken

def _first_name_fault(written: dict, taken: dict[str, str]) -> str:
    first = _first_word(written.get('name'))
    if not first or first.casefold() not in taken:
        return ''
    return f'the first name {first!r} is already on the wall; give this card a first name that `first_names_taken` does not hold'
_FACE_GEOMETRY_WORD_CAP = 6
_CARD_VALUE_CHAR_CAP = 90

def _unasked_mark(written: dict, card: dict, vocab: dict) -> str:
    words = [w.strip().lower() for w in (vocab.get('casting') or {}).get('mark_needs_asking') or [] if w.strip()]
    mark = _norm_text(written.get('face_mark'))
    if not mark or not words:
        return ''
    asked = _norm_text(' '.join([str(card.get('brief') or ''), str(written.get('build') or card.get('build') or '')]))
    hits = [w for w in words if re.search(f'\\b{re.escape(w)}', mark) and (not re.search(f'\\b{re.escape(w)}', asked))]
    if not hits:
        return ''
    return f"face_mark {written.get('face_mark')!r} names a {' or '.join(hits)} that neither the brief nor the build asks for. Most castings carry no mark: return an empty face_mark, or a mark that is not a {' or '.join(hits)}."

def _card_over_cap(written: dict) -> str:
    over = []
    for slot in ('face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose'):
        words = len(str(written.get(slot) or '').split())
        if words > _FACE_GEOMETRY_WORD_CAP:
            over.append(f'{slot} is {words} words (at most {_FACE_GEOMETRY_WORD_CAP})')
    for slot in ('hair', 'face_mark', 'face_hardware', 'face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose'):
        chars = len(' '.join(str(written.get(slot) or '').split()))
        if chars > _CARD_VALUE_CHAR_CAP:
            over.append(f'{slot} is {chars} characters (at most {_CARD_VALUE_CHAR_CAP})')
    if not over:
        return ''
    return 'These answers are longer than this card allows, and every word of them is copied into every frame the hero appears in: ' + '; '.join(over) + '. Say the same feature in fewer words.'
_CARD_REQUIRED_FACE = ('face_silhouette', 'face_jaw', 'face_nose')
_CARD_REQUIRED_AXES = ('hair_color', 'hair_length', 'hair_texture', 'hair_worn', 'build')

def _card_fields_missing(written: dict, card: dict, axis_keys: set[str]) -> str:
    missing = [slot for slot in _CARD_REQUIRED_FACE if not str(written.get(slot) or '').strip() and (not str(card.get(slot) or '').strip())]
    missing += [axis for axis in _CARD_REQUIRED_AXES if axis in axis_keys and (not str(card.get(axis) or '').strip()) and (not str(written.get(axis) or '').strip())]
    if _writer_may_name(card) and (not str(written.get('name') or '').strip()):
        missing.append('name')
    if not missing:
        return ''
    return 'These answers came back empty, and every casting needs them: ' + ', '.join(missing) + '. Answer every one.'
_DEALABLE = frozenset({'hair_color', 'hair_length', 'hair_texture', 'hair_worn'})

def _norm_text(value: object) -> str:
    return ' '.join(str(value or '').split()).strip().lower()

def _deal_casting_hands(conn: sqlite3.Connection, card: dict, vocab: dict, seed: str, narrow: dict[str, list[str]] | None=None) -> dict[str, list[str]]:
    import hashlib
    narrow = narrow or {}
    casting = vocab.get('casting') or {}
    never = {k: set(v) for k, v in (casting.get('never_deal') or {}).items()}
    axes = {a['key']: a for a in vocab.get('axes', [])}
    hands: dict[str, list[str]] = {}
    for key in casting.get('deal_axes') or []:
        if key not in _DEALABLE or key not in axes or str(card.get(key) or '').strip():
            continue
        options = [str(o) for o in axes[key].get('options') or []]
        counts = collections.Counter((_norm_text(r[key]) for r in rows(conn, f'SELECT {key} FROM cards WHERE category = ? AND archived = 0 AND id != ?{designer.HOUSE_EXCLUDED_CARDS} ORDER BY created_at DESC LIMIT ?', (card['category'], card['id'], int(casting.get('deal_window') or 24)))))
        if key in narrow:
            pool = [o for o in options if o in narrow[key] and o not in never.get(key, set())]
            pool.sort(key=lambda o: (counts.get(_norm_text(o), 0), hashlib.sha256(f'{seed}|{key}|{o}'.encode()).hexdigest()))
            if pool:
                hands[key] = pool[:3]
            continue
        groups = axes[key].get('groups') or [{'options': options}]
        hand: list[str] = []
        for group in groups:
            pool = [o for o in group.get('options') or [] if o in options and o not in never.get(key, set())]
            if not pool:
                continue
            pool.sort(key=lambda o: (counts.get(_norm_text(o), 0), hashlib.sha256(f'{seed}|{key}|{o}'.encode()).hexdigest()))
            hand.append(pool[0])
        if hand:
            hands[key] = hand
    return hands

def _deal_wardrobe_hands(conn: sqlite3.Connection, outfit: dict, category: str, vocab: dict, seed: str, mode: str, also_used: dict[str, list[str]] | None=None, narrow: dict[str, list[str]] | None=None) -> dict[str, list[str]]:
    narrow = narrow or {}
    import hashlib
    draw = vocab.get('wardrobe_draw') or {}
    if not draw:
        return {}
    axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}
    always = {k: list(v) for k, v in (draw.get('always') or {}).items()}
    never = {k: set(v) for k, v in (draw.get('never_deal') or {}).items()}
    per = int(draw.get('per_axis') or 4)
    brief = outfit.get('brief') or ''
    hands: dict[str, list[str]] = {}
    for key in draw.get('deal_axes') or []:
        axis = axes.get(key)
        if axis is None or key not in OUTFIT_WRITABLE:
            continue
        if mode == 'fill_empty' and str(outfit.get(key) or '').strip():
            continue
        options = [str(o) for o in axis.get('options') or []]
        if any((_brief_names_option(brief, [o]) for o in options)):
            continue
        counts = collections.Counter((_norm_text(r[key]) for r in rows(conn, f'SELECT o.{key} FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND o.id != ?{designer.HOUSE_EXCLUDED} ORDER BY o.created_at DESC LIMIT ?', (category, outfit['id'], int(draw.get('deal_window') or 24)))))
        counts.update((_norm_text(v) for v in (also_used or {}).get(key, [])))

        def rank(pool: list[str]) -> list[str]:
            return sorted(pool, key=lambda o: (counts.get(_norm_text(o), 0), hashlib.sha256(f'{seed}|{key}|{o}'.encode()).hexdigest()))
        usable = [o for o in options if o not in never.get(key, set())]
        if key in narrow:
            usable = [o for o in usable if o in narrow[key]]
        groups = axis.get('groups') or []
        if groups:
            picks = [ranked[0] for group in groups if (ranked := rank([o for o in group.get('options') or [] if o in usable]))]
            hand = rank(picks)[:per]
        else:
            hand = rank(usable)[:per]
        for value in always.get(key, []):
            if value in options and value not in hand and (key not in narrow or value in narrow[key]):
                hand.append(value)
        if hand:
            hands[key] = hand
    return hands

def _brief_decides_every_dealt_axis(brief: str, vocab: dict) -> bool:
    draw = vocab.get('wardrobe_draw') or {}
    axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}
    dealt = [k for k in draw.get('deal_axes') or [] if k in axes]
    if not dealt:
        return False
    return all((_options_named(brief, [str(o) for o in axes[k].get('options') or []]) for k in dealt))

def _deal_wardrobe_move(vocab: dict, seed: str) -> str:
    import hashlib
    moves = [m for m in (vocab.get('wardrobe_draw') or {}).get('moves') or [] if m.strip()]
    if not moves:
        return ''
    return moves[int(hashlib.sha256(f'{seed}|move'.encode()).hexdigest(), 16) % len(moves)]

def _wardrobe_faults(written: dict, hands: dict[str, list[str]]) -> list[str]:
    faults = []
    for key, hand in hands.items():
        given = str(written.get(key) or '').strip()
        if given and given not in hand:
            faults.append(f'`{key}`: {given!r} is not in your dealt hand {hand}. Choose from it.')
    return faults
OUTFIT_NAME_MAX_WORDS = 8
OUTFIT_NAME_REASK_CLIP = 60
OUTFIT_NAME_HEAD_WORDS = 4
_NAME_SENTENCE_END_RE = re.compile('[.!?;](\\s|$)')
_NAME_ABBREVIATIONS = frozenset({'dr', 'st', 'no', 'mr', 'mrs', 'ms', 'jr', 'sr', 'vs'})

def _name_sentence_end(text: str) -> int:
    for match in _NAME_SENTENCE_END_RE.finditer(text):
        at = match.start()
        if text[at] == '.':
            word = re.search('([A-Za-z]+)$', text[:at])
            if word and word.group(1).lower() in _NAME_ABBREVIATIONS and text[match.end():].strip():
                continue
        return at
    return -1

def _name_faults(written: dict) -> list[str]:
    name = written.get('name')
    if not isinstance(name, str) or not name.strip():
        return []
    name = name.strip()
    if len(name.split()) > OUTFIT_NAME_MAX_WORDS or _name_sentence_end(name) >= 0 or '\n' in name or ('\r' in name):
        return ['`name`: a label of 2-4 words, no sentence, no commentary. Put only the label in `name`.']
    return []
_NAME_HEAD_CUT_RE = re.compile('[,;\\n\\r\\u2014\\u2013]|\\s-\\s')
_NAME_HEAD_CONNECTIVE_RE = re.compile('\\s(?:with|over|in|on|under|at|by|for)\\s', re.IGNORECASE)
_NAME_HEAD_LEADING = frozenset({'a', 'an', 'the'})
_NAME_HEAD_TRAILING = frozenset({'a', 'an', 'the', 'with', 'and', 'over', 'in', 'on', 'of', 'to', 'for', 'at', 'by', 'from', 'under'})

def _name_from_garments(garments: object) -> str:
    text = str(garments or '').strip()
    if not text:
        return ''
    head = _NAME_HEAD_CUT_RE.split(text, maxsplit=1)[0]
    end = _name_sentence_end(head)
    if end >= 0:
        head = head[:end]
    head = _NAME_HEAD_CONNECTIVE_RE.split(head, maxsplit=1)[0]
    words = head.split()
    while words and words[0].lower() in _NAME_HEAD_LEADING:
        words.pop(0)
    words = words[:OUTFIT_NAME_HEAD_WORDS]
    while words and words[-1].lower() in _NAME_HEAD_TRAILING:
        words.pop()
    return ' '.join(words)
_GARMENTS_MISSING = '`garments` came back empty. Write `garments` in full, and answer every other key with it.'
_BRIEF_CLAUSE_RE = re.compile(':\\s+')
_LABEL_TRAILING_PUNCT = ' .,;:!?…"'

def _blank_name_fallback(garments: object, brief: object, otype: object) -> str:
    head = _name_from_garments(garments).rstrip(_LABEL_TRAILING_PUNCT)
    if head:
        return head
    clauses = _BRIEF_CLAUSE_RE.split(str(brief or ''))
    if len(clauses) > 1:
        head = _name_from_garments(clauses[1]).rstrip(_LABEL_TRAILING_PUNCT)
        if head and (not head[0].isdigit()):
            return head
    return ' '.join(str(otype or '').split())

def _casting_faults(written: dict, card: dict, vocab: dict, hands: dict[str, list[str]], roster_names: set[str]) -> list[str]:
    casting = vocab.get('casting') or {}
    options = {a['key']: [str(o) for o in a.get('options') or []] for a in vocab.get('axes', [])}
    brief = _norm_text(card.get('brief'))
    quotes = written.get('from_brief') if isinstance(written.get('from_brief'), dict) else {}
    faults: list[str] = []
    for key in sorted(_DEALABLE):
        value = str(written.get(key) or '').strip()
        if not value or value == str(card.get(key) or '').strip():
            continue
        if options.get(key) and value not in options[key]:
            faults.append(f'{key} {value!r} is not one of its options')
        elif key in hands and value not in hands[key]:
            quote = _norm_text(quotes.get(key))
            if not (len(quote) >= 3 and quote in brief):
                faults.append(f'{key} {value!r} is not in your dealt hand {hands[key]}, and `from_brief` quotes no words of the brief for it')
    length = str(written.get('hair_length') or card.get('hair_length') or '').strip()
    for table, key in (('worn_allowed_by_length', 'hair_worn'), ('texture_allowed_by_length', 'hair_texture')):
        allowed = (casting.get(table) or {}).get(length)
        value = str(written.get(key) or card.get(key) or '').strip()
        if allowed and value and (value not in allowed):
            faults.append(f'{key} {value!r} is a style {length} hair cannot hold; choose one of {allowed}')
    kit = str(((casting.get('looks') or {}).get('otypes_by_axis') or {}).get('axis') or '')
    if kit and kit not in _DEALABLE:
        value = str(written.get(kit) or '').strip()
        if value and value != str(card.get(kit) or '').strip() and options.get(kit) and (value not in options[kit]):
            faults.append(f"{kit} {value!r} is not one of its options; take the exact option of axis_options.{kit} nearest the brief's")
    name = _norm_text(written.get('name'))
    if name and name in roster_names:
        faults.append(f"the name {written.get('name')!r} is already on the wall")
    return faults

def _merge_reask(first: dict, second: dict) -> dict:
    merged = dict(first)
    for key, value in (second or {}).items():
        if value is None or (isinstance(value, str) and (not value.strip())) or value == []:
            continue
        if key == 'from_brief' and isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
            continue
        merged[key] = value
    return merged

def _card_is_established(conn: sqlite3.Connection, card_id: str) -> bool:
    row = one(conn, "SELECT (  EXISTS(SELECT 1 FROM cards WHERE id = ? AND coalesce(prompt,'') <> '')  OR EXISTS(SELECT 1 FROM renders             WHERE subject_type = 'card' AND subject_id = ?)) AS established", (card_id, card_id))
    return bool(row and row['established'])

def _card_has_had_outfits(conn: sqlite3.Connection, card_id: str) -> bool:
    return one(conn, 'SELECT 1 AS n FROM outfits WHERE card_id = ? LIMIT 1', (card_id,)) is not None

def _looks_due(conn: sqlite3.Connection, card: dict, deal_record: dict) -> bool:
    looks = genres.casting_looks(card['category'])
    if not looks:
        return False
    if (deal_record or {}).get('lane') not in (looks.get('otypes_by_lane') or {}):
        return False
    return not _card_is_established(conn, card['id']) and (not _card_has_had_outfits(conn, card['id']))

def _look_briefs(written: object) -> list[str]:
    raw = written.get('looks') if isinstance(written, dict) else None
    out: list[str] = []
    for item in raw if isinstance(raw, list) else []:
        text = item.get('brief') if isinstance(item, dict) else item
        out.append(' '.join(str(text or '').split()) if isinstance(text, str) else '')
    return out

def _designed_look(written: object) -> tuple[str, str] | None:
    raw = written.get('looks') if isinstance(written, dict) else None
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        cloth = ' '.join(str(item.get('cloth') or '').split())
        feet = ' '.join(str(item.get('feet') or '').split())
        if cloth and feet:
            style = ' '.join(str(item.get('style') or '').split())
            return (style, f'{cloth} {feet}')
    return None

def _designed_feet(written: object) -> str:
    raw = written.get('looks') if isinstance(written, dict) else None
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict):
            cloth = ' '.join(str(item.get('cloth') or '').split())
            feet = ' '.join(str(item.get('feet') or '').split())
            if cloth and feet:
                return feet
    return ''

def _clean_look_briefs(briefs: list[str]) -> tuple[list[str], dict[int, list[str]]]:
    cleaned: list[str] = []
    changed: dict[int, list[str]] = {}
    for i, brief in enumerate(briefs):
        text, notes = prompt_repair.word_removals(brief)
        cleaned.append(text.strip())
        if notes:
            changed[i] = notes
    return (cleaned, changed)

def _look_named_types(brief: str, otype: str, axes: dict[str, dict]) -> list[str]:
    elsewhere = {str(o).lower() for column, axis in axes.items() if column != 'otype' for o in axis.get('options') or []}
    options = [str(o) for o in (axes.get('otype') or {}).get('options') or []]
    return [o for o in _options_named(brief, options) if o == otype or o.lower() not in elsewhere]

def _colours_named(brief: str, options: list[str], aliases: dict | None) -> list[str]:
    text = ' '.join(str(brief or '').translate(_TYPED_MARKS).lower().split())
    for phrase, colour in sorted((aliases or {}).items(), key=lambda kv: -len(kv[0])):
        text = re.sub(f"\\b{re.escape(' '.join(str(phrase).lower().split()))}\\b", str(colour).lower(), text)
    return _options_named(text, options)

def _stocking_named(brief: str, colour: str, legwear: list[str], bare: list[str]) -> list[str]:
    text = ' '.join(str(brief or '').translate(_TYPED_MARKS).lower().split())
    missing = []
    for option in _options_named(text, legwear):
        if option in bare:
            continue
        if not re.search(f'\\b{re.escape(colour.lower())}\\s+{re.escape(option.lower())}\\b', text):
            missing.append(option)
    return missing

def _fallback_look_brief(want: dict, looks: dict) -> str:
    template = str(looks.get('fallback_brief') or '')
    fallback = looks.get('fallback') or {}
    if not template:
        return ''
    hands = want.get('hands') or {}
    palette = want.get('palette') or {}
    colour = palette.get('dominant') or (hands.get('color') or [''])[0]
    otype = want['otype']
    bare = [str(o) for o in looks.get('bare_legwear') or []]
    hand_legs = [str(o) for o in hands.get('legwear') or []]
    covered = [o for o in hand_legs if o not in bare]
    legs = covered[0] if covered else hand_legs[0] if hand_legs else fallback.get('legwear', '')
    values = {'otype': otype, 'color': colour, 'secondary': palette.get('secondary') or colour, 'pattern': (hands.get('pattern') or [''])[0], 'material': (hands.get('material') or [None])[0] or (fallback.get('material_by_otype') or {}).get(otype) or fallback.get('material', ''), 'theme': want.get('theme') or '', 'legwear': legs, 'legwear_color': '' if legs in bare else want.get('legwear_color') or '', 'footwear': (hands.get('footwear') or [fallback.get('footwear', '')])[0]}
    if not values['theme']:
        template = template.replace(', {theme}', '').replace('{theme}, ', '').replace('{theme}', '')
    text = template
    for key, value in values.items():
        text = text.replace('{' + key + '}', str(value))
    return ' '.join(text.split())

def _look_faults(briefs: list[str], dealt: list[dict], vocab: dict, looks: dict) -> dict[int, list[str]]:
    axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}

    def options(column: str) -> list[str]:
        return [str(o) for o in (axes.get(column) or {}).get('options') or []]
    faults: dict[int, list[str]] = {}
    for i, want in enumerate(dealt):
        brief = briefs[i] if i < len(briefs) else ''
        found: list[str] = []
        if not brief.strip():
            found.append('the brief is missing or empty')
        else:
            named = _look_named_types(brief, want['otype'], axes)
            if named != [want['otype']]:
                extra = [o for o in named if o != want['otype']]
                found.append(f"`otype`: the brief names {named or 'no garment type'} and it must name {want['otype']!r}, spelled so, as the only option of axis_options.otype." + (f' Rewrite every part that uses {extra} with words that name its cut or its place on the body and are not an option of axis_options.otype.' if extra else ''))
            theme = want.get('theme')
            if want.get('slot'):
                narrowed = casting_deal.look_hands(looks, want['slot'], theme)
                narrowed = {a: v for a, v in narrowed.items() if a in (want.get('hands') or {}) or a in _DRAW_AXES(vocab)}
            else:
                narrowed = casting_deal.theme_hands(looks, theme) if theme else {}
            dealt_hands = dict(want.get('hands') or {})
            for axis in narrowed:
                dealt_hands.setdefault(axis, [])
            optional = {str(a) for a in looks.get('optional_hand_axes') or []} - set(want.get('_forced') or [])
            for axis, hand in dealt_hands.items():
                got = _options_named(brief, options(axis))
                if axis in optional:
                    stray = [o for o in got if o not in hand]
                    if stray:
                        found.append(f'`{axis}`: the brief names {stray}, outside your dealt hand {hand}. Use one of the hand or name none.')
                    continue
                worn_in = hand or narrowed.get(axis) or []
                stray = [o for o in got if o not in worn_in] if axis in narrowed else []
                if stray:
                    found.append(f'`{axis}`: the brief names {stray}, outside your dealt hand {worn_in}. Wear every piece in an option of that hand.')
                elif hand and (not set(got) & set(hand)):
                    found.append(f"`{axis}`: the brief names {got or 'no option'} and none of your dealt hand {hand}. Name one of them.")
            for axis in looks.get('must_name') or []:
                got = _options_named(brief, options(axis))
                if len(got) != 1:
                    found.append(f"`{axis}`: the brief names {got or 'no option'}. Name exactly one option of axis_options.{axis}.")
            words = casting_deal.theme_words(looks, theme) if theme else []
            if words and (not casting_deal.themes_in(brief, {str(theme): words})):
                found.append(f'`theme`: the brief never names its dealt theme {theme!r}. Name it in the opening clause, spelled as it was dealt.')
            palette = want.get('palette')
            if isinstance(palette, dict):
                colours = _colours_named(brief, options('color'), looks.get('colour_aliases'))
                trio = [palette.get('dominant'), palette.get('secondary'), palette.get('accent')]
                allowed = set(trio) | {str(c) for c in looks.get('palette_neutrals') or []}
                if palette.get('secondary') not in colours:
                    found.append(f"`palette`: the brief never names the secondary colour {palette.get('secondary')!r}. Put it on one piece.")
                stray = [c for c in colours if c not in allowed]
                if stray:
                    found.append(f'`palette`: the brief names {stray}, outside the palette {trio}. Keep every piece to those colours.')
            stocking = want.get('legwear_color')
            if stocking:
                missing = _stocking_named(brief, stocking, options('legwear'), [str(o) for o in looks.get('bare_legwear') or []])
                if missing:
                    found.append(f'`legwear_color`: the brief names {missing} without the dealt colour. Write it as "{stocking.lower()} {missing[0].lower()}".')
            accent_words = want.get('_accent_words')
            if accent_words and (not casting_deal.themes_in(brief, {'accent': list(accent_words)})):
                found.append(f"`accent`: the brief never wears its dealt detail {want.get('accent')!r}. Name it on her.")
            absent = prompt_rules.find_negations(brief)
            if absent:
                found.append(f'the brief states an absence ({absent}). Say what is worn.')
        if found:
            faults[i] = [f'looks[{i}]: {line}' for line in found]
    return faults

def _DRAW_AXES(vocab: dict) -> set[str]:
    return {str(k) for k in (vocab.get('wardrobe_draw') or {}).get('deal_axes') or []}

def _portrait_look(conn: sqlite3.Connection, card: dict, record: dict, seed: str) -> dict | None:
    gid = card['category']
    looks = genres.casting_looks(gid) or {}
    slot_key = str(looks.get('portrait_slot') or '')
    decl = genres.casting(gid, 'card_looks')
    if not slot_key or not record or (not decl) or (not looks.get('slots')):
        return None
    slot = next((x for x in looks['slots'] if x.get('key') == slot_key), {})
    library = genres.looks_library(gid)
    if library is not None:
        entry = casting_deal.deal_library_whole(conn, dict(card), library, seed)
        if not entry or not entry.get('otype'):
            return None
        return {'slot': slot_key, 'otype': entry['otype'], 'register': str(slot.get('register') or ''), 'library': entry['id'], 'look': ' '.join(f"{entry.get('cloth', '')} {entry.get('feet', '')}".split())}
    dealt = casting_deal.deal_slotted_looks(conn, dict(card), decl, looks, record, seed, only_slot=slot_key)
    if not dealt or not dealt[0].get('otype'):
        return None
    return {'slot': slot_key, 'otype': dealt[0]['otype'], 'register': str(slot.get('register') or '')}

def _for_writer(dealt: list[dict]) -> list[dict]:
    return [{k: v for k, v in entry.items() if not str(k).startswith('_')} for entry in dealt]

def _single_slot(conn: sqlite3.Connection, card: dict, looks: dict, single: dict) -> tuple[str, str]:
    slots = [s for s in looks.get('slots') or [] if isinstance(s, dict)]
    theme = str(single.get('theme') or '')
    if theme:
        for slot in slots:
            if any((isinstance(t, dict) and t.get('name') == theme for t in slot.get('themes') or [])):
                return (str(slot['key']), theme)
    if single.get('slot'):
        return (str(single['slot']), '')
    held = collections.Counter((_norm_text(r['otype']) for r in rows(conn, 'SELECT otype FROM outfits WHERE card_id = ? AND archived = 0', (card['id'],))))

    def worn(slot: dict) -> int:
        types = set(slot.get('otypes') or []) | {o for t in slot.get('themes') or [] if isinstance(t, dict) for o in t.get('otypes') or []}
        return sum((held.get(_norm_text(t), 0) for t in types))
    ranked = sorted(enumerate(slots), key=lambda pair: (worn(pair[1]), -pair[0]))
    return (str(ranked[0][1]['key']), '')

def _merge_look_briefs(first: list[str], second: list[str], faulty: set[int], count: int) -> list[str]:
    merged = (list(first) + [''] * count)[:count]
    for i in faulty:
        if i < len(second) and second[i].strip():
            merged[i] = second[i]
    return merged

def job_subject(card: dict) -> str:
    return (card['name'] or '').split(' ')[0] or 'unnamed'
OUTFIT_WRITABLE = ('name', 'otype', 'color', 'pattern', 'material', 'neckwear', 'legwear', 'legwear_color', 'footwear', 'footwear_heel', 'footwear_upper', 'footwear_color', 'garments', 'accessories', 'pieces')
OUTFIT_JSON_FIELDS = frozenset({'pieces'})
MAX_RESTART_RECOVERIES = 3

def recover_interrupted(conn: sqlite3.Connection, *, lanes: list[str] | tuple[str, ...] | None=None) -> int:
    where, params = ("state = 'running'", ())
    if lanes is not None:
        if not lanes:
            return 0
        where += ' AND lane IN (' + ','.join(('?' for _ in lanes)) + ')'
        params = tuple(lanes)
    requeued = failed = 0
    for row in conn.execute(f'SELECT id, payload FROM jobs WHERE {where}', params).fetchall():
        try:
            payload = json.loads(row['payload'] or '{}')
        except (TypeError, ValueError):
            payload = {}
        seen = int(payload.get('restart_recoveries') or 0) + 1
        if seen > MAX_RESTART_RECOVERIES:
            conn.execute("UPDATE jobs SET state = 'error', error = ?, finished_at = ? WHERE id = ?", (f'interrupted by restart {seen} times — not requeued again; this job may be what is bringing the server down', now_iso(), row['id']))
            failed += 1
            continue
        payload['restart_recoveries'] = seen
        conn.execute("UPDATE jobs SET state = 'queued', started_at = NULL, error = NULL, finished_at = NULL, payload = ? WHERE id = ?", (json.dumps(payload), row['id']))
        requeued += 1
    conn.commit()
    if failed:
        logger.warning('restart recovery: requeued %s job(s), gave up on %s after %s attempts', requeued, failed, MAX_RESTART_RECOVERIES)
    return requeued
_TYPED_MARKS = {8216: "'", 8217: "'", 8208: '-', 8209: '-', 8210: '-'}

def _options_named(brief: str, options: list, *, hyphen_joins: bool=False) -> list[str]:
    text = ' '.join(str(brief or '').translate(_TYPED_MARKS).lower().split())
    if not text:
        return []
    lead, tail = ('(?<![\\w-])', '(?![\\w-])') if hyphen_joins else ('\\b', '\\b')
    present = [str(o) for o in options if str(o).strip() and re.search(f'{lead}{re.escape(str(o).lower())}{tail}', text)]
    return [o for o in present if not any((o.lower() != p.lower() and re.search(f'\\b{re.escape(o.lower())}\\b', p.lower()) for p in present))]

def _brief_names_option(brief: str, options: list, *, hyphen_joins: bool=False) -> str:
    present = _options_named(brief, options, hyphen_joins=hyphen_joins)
    return present[0] if len(present) == 1 else ''

def _axis_columns_of_other_packs(category: str) -> frozenset[str]:
    others = {genres.axis_column(axis) for gid in genres.ids() if gid != category for axis in genres.pack(gid).get('axes') or () if isinstance(axis, dict)}
    return frozenset((c for c in others if not genres.declares_axis(category, c)))

def _reference_prompts(conn: sqlite3.Connection, scene: dict | None, image: dict) -> list[str]:
    category = str((scene or {}).get('category') or '').strip()
    if not category:
        return []
    from .. import genres
    from . import render_default
    from . import minted_recipes
    recipe_id = str((scene or {}).get('recipe_id') or '').strip() or assembly.cast_recipe_id(conn, image['id']) or render_default.default_recipe(conn, category, 'scene')
    minted = minted_recipes.get(conn, recipe_id)
    if minted is not None:
        recipe_id = minted['base_recipe_id']
    return genres.reference_prompts(category, recipe_id)
_SCALES: tuple[tuple[str, str], ...] = (('environmental wide', 'environmental wide'), ('full-length', 'full[- ]length|head[- ]to[- ]toe'), ('three-quarter', '(?<!front )(?<!rear )three-quarter(?!\\s*(?:rear|front|oblique|view|angle))|mid-thigh up'), ('waist-up', 'waist[- ]up'), ('chest-up', 'chest[- ]up'), ('hips-to-upper-thigh', 'hips?[- ]to[- ]upper[- ]thigh|hips?[- ]to[- ]thigh'), ('head-and-shoulders', 'head[- ]and[- ]shoulders'), ('tight face', 'tight face'), ('hands-and-fabric', 'hands?[- ]and[- ]fabric'), ('feet-and-residual', 'feet[- ]and[- ]residual'), ('back detail', 'back detail|\\bnape\\b'))
_CLOSE = {'tight face', 'head-and-shoulders', 'hands-and-fabric'}
_LOWER_REAR = {'hips-to-upper-thigh', 'back detail', 'feet-and-residual'}
_WIDE = {'environmental wide', 'full-length'}

def _scale_of(camera: str, beat: str='') -> str:
    text = f"{camera or ''} {beat or ''}".lower()
    for name, pattern in _SCALES:
        if re.search(pattern, text):
            return name
    return ''

def _ladder_shortfall(scales: list[str], allowed: list[str] | None=None, extended_framing: bool=True) -> list[str]:
    total = len(scales)
    if total < 3:
        return []
    per_six = max(1, (total + 5) // 6)
    named = [s for s in scales if s]
    out: list[str] = []
    menu = {a.strip().lower() for a in allowed or [] if a and a.strip()}
    menu &= {name for name, _ in _SCALES}
    if len(named) * 2 < total:
        out.append(f"{total - len(named)} of {total} beats name no SCALE at all — every camera line needs one VIEWPOINT and one SCALE joined by '·'")
    if not named:
        return out
    lower_rear = _LOWER_REAR if extended_framing else _LOWER_REAR - {'hips-to-upper-thigh'}
    lower_label = 'lower or rear close (hips-to-upper-thigh, back detail, feet-and-residual)' if extended_framing else 'lower or rear close (back detail, feet-and-residual)'
    for label, group in (('close (tight face, head-and-shoulders, hands-and-fabric)', _CLOSE), (lower_label, lower_rear), ('wide (environmental or full-length)', _WIDE)):
        if menu and (not group & menu):
            continue
        have = sum((1 for s in named if s in group))
        if have < per_six:
            out.append(f'only {have} {label} beat(s); this set needs at least {per_six}')
    ceiling = 2 * per_six
    if menu:
        ceiling = max(ceiling, -(-total // len(menu)))
    for name, _ in _SCALES:
        if menu and name not in menu:
            continue
        used = named.count(name)
        if used > ceiling:
            out.append(f"'{name}' used {used} times (max {ceiling}) — no scale may fill the set")
    return out
_PROGRESSION_STOP = frozenset({'with', 'from', 'onto', 'into', 'over', 'that', 'this', 'then', 'when', 'after', 'before', 'than', 'them', 'they', 'their', 'hers', 'have', 'been', 'were', 'will', 'just', 'very', 'some', 'each', 'close', 'shot', 'scene', 'beat'})

def progression_steps(text: str) -> list[str]:
    raw = (text or '').replace('→', '->')
    return [part.strip() for part in raw.split('->') if part.strip()]

def _step_tokens(step: str) -> set[str]:
    words = re.findall('[a-z]+', (step or '').lower())
    return {w for w in words if len(w) >= 4 and w not in _PROGRESSION_STOP}

def _token_in(token: str, hay: str) -> bool:
    return bool(re.search('\\b' + re.escape(token), hay))

def _shot_shortfall(dealt: list, beats: list, genre: str, ceiling: int, held_share: 'float | None'=None, paced: bool=False) -> list[str]:
    out: list[str] = []
    rows = [b for b in beats or [] if isinstance(b, dict)]
    if not rows:
        return []
    if dealt:
        placed: dict[str, list[dict]] = {}
        for b in rows:
            placed.setdefault(str(b.get('shot_type') or '').strip().lower(), []).append(b)
        for a in dealt:
            key = str(a.get('key') or '').lower()
            if key not in placed:
                out.append(f"the required frame {key!r} ({a.get('label')}) never appears — no beat carries it as `shot_type`")
                continue
            if len(placed[key]) > 1:
                out.append(f'{key!r} is placed {len(placed[key])} times — a required frame appears once')
            want = str(a.get('scale') or '').strip().lower()
            for beat in placed[key]:
                camera = str(beat.get('camera') or '')
                got = _scale_of(spec_check.split_camera(camera)[1])
                if want and got != want:
                    out.append(f"{key!r} is shot at the wrong distance — it is a {want!r} frame and this beat's camera is {camera!r}")
    top = max(1, min(4, int(ceiling or 1)))
    if top > 1 and (not paced):
        rungs = [_declared_rung(b, top) for b in rows]
        named = [r for r in rungs if r]
        if named:
            if top not in named:
                out.append(f'the set never reaches its ceiling of rung {top} — the highest declared is {max(named)}')
            else:
                first = named.index(top)
                by = genres.rung_curve(len(named), top, held_share).index(top)
                if first > by:
                    out.append(f'the ceiling arrives at beat {first + 1} of {len(named)}; it belongs inside the first {by + 1}, and the set holds it from there')
            peak = 0
            for i, r in enumerate(named):
                if r and r < peak:
                    out.append(f'beat {i + 1} declares rung {r} after the set had already reached rung {peak} — the ladder does not go backwards')
                    break
                peak = max(peak, r or 0)
    return out

def _progression_shortfall(progression: str, beats: list) -> list[str]:
    steps = progression_steps(progression)
    if not steps:
        return []
    texts: list[str] = []
    for beat in beats or []:
        if isinstance(beat, dict):
            texts.append(str(beat.get('beat') or ''))
        else:
            texts.append(str(beat or ''))
    if not any((t.strip() for t in texts)):
        return []
    hay = ' '.join(texts).lower()
    missing: list[str] = []
    for step in steps:
        tokens = _step_tokens(step)
        if not tokens:
            continue
        if not all((_token_in(t, hay) for t in tokens)):
            missing.append(step)
    return missing

def _step_labels(beats: list, n_steps: int) -> list[int | None]:
    out: list[int | None] = []
    for beat in beats or []:
        raw = beat.get('step') if isinstance(beat, dict) else None
        if isinstance(raw, bool):
            raw = None
        elif isinstance(raw, str) and raw.strip().isdigit():
            raw = int(raw.strip())
        out.append(raw if isinstance(raw, int) and 1 <= raw <= n_steps else None)
    return out

def _step_shortfall(progression: str, beats: list, fresh: bool) -> tuple[list[str], list[str]] | None:
    steps = progression_steps(progression)
    rows = [b for b in beats or [] if isinstance(b, dict)]
    if not steps or not any(('step' in b for b in rows)):
        return None
    labels = _step_labels(rows, len(steps))
    faults: list[str] = []
    unlabelled = [i + 1 for i, s in enumerate(labels) if s is None]
    if unlabelled:
        faults.append(f"beats {', '.join(map(str, unlabelled))} carry no `step` between 1 and {len(steps)}")
    prev: tuple[int, int] | None = None
    for i, s in enumerate(labels):
        if s is None:
            continue
        if prev is not None and s < prev[1]:
            faults.append(f'beat {i + 1} shoots step {s} after beat {prev[0]} shot step {prev[1]}')
            break
        prev = (i + 1, s)
    dropped: list[str] = []
    if fresh and len(rows) >= len(steps):
        held = set(labels)
        dropped = [text for k, text in enumerate(steps, 1) if k not in held]
    return (dropped, faults)

def _writer_setup(scene: dict) -> dict[str, str]:
    try:
        loaded = json.loads(scene['written_setup'] or '{}')
    except (KeyError, IndexError, TypeError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}

def _authored(stored: str | None, generated: str | None) -> str:
    value = str(stored or '').strip()
    if not value or value == str(generated or '').strip():
        return ''
    return value

def _genre_context(category: str | None) -> dict:
    if not category:
        raise ValueError("cannot choose a subject noun with no genre: the image's scene could not be read, and guessing one would open the prompt on another genre's noun")
    vocab = genres.pack(category)
    return {'genre': category, 'subject_noun': vocab['subject_noun'], 'subject_noun_plural': vocab['subject_noun_plural']}

def _subject_noun_context(category: str | None, subjects: list[dict]) -> dict:
    context = _genre_context(category)
    nouns = {str(s.get('subject_noun') or '').strip() for s in subjects if str(s.get('subject_noun') or '').strip()}
    if len(nouns) == 1:
        noun = nouns.pop()
        context['subject_noun'] = noun
        context['subject_noun_plural'] = prompt_rules.subject_plural(noun, category)
    elif len(nouns) > 1:
        context['subject_nouns_mixed'] = True
    return context

def _scale_aware_identity(card: dict, image: dict, cover: str='') -> str:
    text = assembly.identity_contract(card)
    camera = image.get('camera') or ''
    text, _head, _composed = assembly.identity_for_crop(card, text, camera, cover)
    if not prompt_rules.mouth_legible(camera):
        text, _dropped = prompt_rules.strip_face_accessory(text)
    text, _out = prompt_rules.strip_out_of_crop(text, assembly.crop_inventory_for(card, camera))
    if not prompt_rules.shows_face(camera):
        text, _behind = prompt_rules.strip_out_of_crop(text, prompt_rules.CROP_NO_FACE)
    if not prompt_rules.holds_bust(camera):
        text, _chest = prompt_rules.strip_bust(text)
    if not prompt_rules.holds_hips(camera):
        text, _anchor = prompt_rules.strip_hair_landmark(text)
    if not prompt_rules.holds_hips(camera):
        text, _groom = prompt_rules.strip_groom(text, assembly._groom_prose(card.get('groom') or ''))
    return text

def _subjects(conn: sqlite3.Connection, image: dict) -> list[dict]:
    out: list[dict] = []
    camera = image.get('camera') or ''
    frame_scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image.get('scene_id'),))
    worn_by = {m['card']['id']: m['outfit'] for m in assembly._cast_members(conn, frame_scene, image)} if frame_scene is not None else {}
    for card_id in age_gate.image_cast_card_ids(conn, image):
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,))
        if card is not None:
            headless = not prompt_rules.holds_head(camera) and genres.has_headless_crops(card['category'])
            cover = assembly.frame_head(worn_by.get(card_id), image).get('cover', '')
            headless = headless or bool(cover)
            out.append({'name': card['name'], 'age': card['age'], 'look': card['look'], 'heritage': card['heritage'], 'subject_noun': assembly.subject_noun(card), 'fixed_subject': _scale_aware_identity(card, image, cover), 'hair_length': '' if headless else prompt_rules.hair_length_for_crop(card['hair_length'], image.get('camera') or ''), 'hair_color': '' if headless else card['hair_color'], 'hair_worn': '' if headless else card['hair_worn'], 'hardware': prompt_rules.face_accessory_clause(card['anchor']) if prompt_rules.mouth_legible(image.get('camera') or '') else ''})
    return out
PLATE_SOUL_FIELDS = ('meets',)

def _used_clauses(conn: sqlite3.Connection, column: str, slots: tuple[str, ...], exclude_id: str, category: str) -> set[str]:
    if column not in soul_service.SLOT_COLUMNS:
        raise ValueError(f'Not a slot column: {column!r}')
    used: set[str] = set()
    for row in rows(conn, f'SELECT {column} AS blob FROM cards WHERE id != ? AND archived = 0 AND category = ?', (exclude_id, category)):
        try:
            parsed = soul_service.parse(row['blob'], slots)
        except soul_service.SoulError:
            continue
        for states in (parsed or {}).values():
            for text in states.values():
                used |= soul_service.used_keys(text)
    return used

def _plate_soul(card: dict, slots: tuple[str, ...], register: str='baseline') -> str:
    try:
        parsed = soul_service.parse(card['soul'] if 'soul' in card.keys() else None)
    except soul_service.SoulError:
        return ''
    if not parsed:
        return ''
    lines = [f"{slot.upper():<9} {parsed[slot].get(register) or parsed[slot]['baseline']}" for slot in slots if parsed.get(slot, {}).get('baseline')]
    return '\n'.join(lines)

def plate_person_block(card: dict) -> str:
    return '\n'.join((x for x in (_plate_soul(card, PLATE_SOUL_FIELDS),) if x))

def _person(card: dict, register: str='baseline') -> str:
    try:
        soul_text = soul_service.render(card['soul'], '', register).strip()
    except soul_service.SoulError as exc:
        logger.warning('Unusable soul on %s: %s', card['id'], exc)
        soul_text = ''
    if soul_text:
        return soul_text
    return (card['brief'] or '').strip()

def _souls(conn: sqlite3.Connection, image: dict, register: str='baseline') -> str:
    parts: list[tuple[str, str]] = []
    for card_id in age_gate.image_cast_card_ids(conn, image):
        card = one(conn, 'SELECT id, name, brief, soul, category FROM cards WHERE id = ?', (card_id,))
        if card is None:
            continue
        reach = genres.soul_reach(card['category'], 'frame')
        text = (_plate_soul(dict(card), reach, register) if reach else '') or _person(card, register)
        if text:
            parts.append(((card['name'] or '').strip(), text))
    if not parts:
        return ''
    if len(parts) == 1:
        return parts[0][1]
    return '\n\n'.join((f"{name or 'she'} — {brief}" for name, brief in parts))

def image_writer_context(conn: sqlite3.Connection, image: dict) -> dict:
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
    layer_list = assembly.layers(conn, image)
    subjects = _subjects(conn, image)
    context: dict = {'layers': [{'label': l['label'], 'source': l['source'], 'text': l['text']} for l in layer_list], 'assembled': assembly.flatten(layer_list), 'negative_prompt': image['negative_prompt'], 'default_negative': assembly.DEFAULT_NEGATIVE, 'reference_prompts': _reference_prompts(conn, scene, image), 'subjects': subjects, 'freedom': bool(image['freedom']), 'intensity': scene['intensity'] if scene is not None else None, 'aspect_ratio': scene['aspect_ratio'] if scene is not None else '', **_subject_noun_context(scene['category'] if scene else None, subjects)}
    if scene is not None and context['reference_prompts'] and (not prompt_rules.holds_head(image.get('camera') or '')) and genres.has_headless_crops(scene['category']):
        context.pop('reference_prompts')
    arch = genres.archetype(scene['category'] if scene is not None else '', image['archetype'] if 'archetype' in image.keys() else '')
    if arch and (not image['freedom']):
        context['shot_type'] = {'label': arch['label'], 'subject': arch['subject'], 'direction': arch['direction']}
        context['shot_type_is'] = writer_prompts.SHOT_TYPE_IS
    if not image['freedom']:
        soul = _souls(conn, image)
        if soul:
            context['soul'] = soul
            context['soul_is'] = writer_prompts.SOUL_IS
        mood = (scene['direction'] or '').strip() if scene is not None else ''
        if mood:
            context['mood'] = mood
            context['mood_is'] = writer_prompts.MOOD_IS
    if scene is not None and any((l['label'] == 'PRODUCTION' for l in layer_list)) and intensity.holds_posed_body(image.get('camera') or '') and decks_service.active(conn, scene) and assembly.frame_decks(conn, image):
        context[genres.DECK_CONTEXT_KEY] = True
    member = assembly.key_art_member(conn, scene, image) if scene is not None else None
    if member is not None:
        sheet = key_art.parse_sheet(member['outfit'].get('key_art'))
        if key_art.is_written(sheet) and subjects:
            context['key_art'] = JobPools._key_art_block(member['card'], sheet, image.get('camera') or '', scene, subjects[0].get('fixed_subject') or '', image.get('head_off'))
            condition = next((l['text'] for l in context.get('layers') or [] if l.get('label') == 'CONDITION'), '')
            context['key_art']['condition_state'] = condition
            context.pop('reference_prompts', None)
            context['used_hold_kinds'] = _used_hold_kinds_for(conn, scene['category'], member['outfit']['id'])
    worn = prompt_rules.worn_brief_for(scene['category'] if scene is not None else '', scene['brief'] if scene is not None else '')
    if worn:
        context[genres.WORN_BRIEF_KEY] = worn
    composure = ''
    if image is not None and 'composure' in image.keys():
        composure = image['composure'] or ''
    face_sentence = prompt_rules.directed_face_sentence(scene['category'] if scene is not None else '', composure, scene['brief'] if scene is not None else '', (image.get('camera') if image is not None else '') or '')
    dealt_render = ''
    if image is not None and face_sentence:
        dealt_render = assembly.dealt_face_for(conn, image)[0]
    if face_sentence and (not dealt_render):
        context[genres.DIRECTED_FACE_KEY] = face_sentence
    retired = genres.retired_poses(scene['category']) if scene else ()
    if retired:
        context['retired_poses'] = list(retired)
    stored = _stored_frame_cards(scene)
    position = int(image.get('position') or 0) if image is not None else -1
    if 0 <= position < len(stored):
        texts = _frame_card_texts(scene['category'], stored[position])
        if texts:
            context['frame_card'] = texts
            context['frame_card_is'] = _frame_card_note(scene['category'], 'image_prompt')
        placed = _frame_card_sentences(scene['category'], stored[position])
        if placed and isinstance(context.get('key_art'), dict):
            context['key_art']['placed'] = placed
        atmos = _frame_card_atmosphere(scene['category'], stored[position])
        if atmos and isinstance(context.get('key_art'), dict):
            context['key_art']['frame_atmosphere'] = atmos
    if scene:
        context.update(_pace_words(_deck_record(scene['deck_draws'])))
    if scene is not None:
        records = [_attribute_input(dict(row), 'card', scene['category']) for row in rows(conn, "SELECT c.* FROM scene_cast x JOIN cards c ON c.id = x.card_id WHERE x.scene_id = ? AND c.attributes NOT IN ('', '{}') ORDER BY x.position", (scene['id'],))]
        records = [r for r in records if r]
        if records:
            context['package_attributes'] = records
    return context

def _used_hold_kinds_for(conn: sqlite3.Connection, category: str, outfit_id: str) -> list[str]:
    return JobPools._used_hold_kinds(conn, category, outfit_id)

def _cast_souls(conn: sqlite3.Connection, scene_id: str) -> str:
    parts: list[str] = []
    for row in rows(conn, 'SELECT c.id, c.name, c.brief, c.soul FROM scene_cast sc JOIN cards c ON c.id = sc.card_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,)):
        text = _person(row, 'baseline')
        if text:
            parts.append(text)
    return '\n\n'.join(parts)
TITLES_TAKEN_MAX = 80

def _titles_taken(conn: sqlite3.Connection, scene: dict) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for row in rows(conn, 'SELECT title FROM scenes WHERE category = ? AND id <> ? AND archived = 0 ORDER BY updated_at DESC', (scene['category'], scene['id'])):
        title = ' '.join(str(row['title'] or '').split())
        key = title.casefold()
        if not title or key == 'untitled set' or key in seen:
            continue
        seen.add(key)
        out.append(title)
        if len(out) >= TITLES_TAKEN_MAX:
            break
    return out

def _model_history(conn: sqlite3.Connection, scene: dict, *, cards: bool=True, shapes: bool=True, decks: bool=False) -> dict[str, dict]:
    out: dict[str, dict] = {'cards': {}, 'shapes': {}, 'decks': {}}
    cast = [r['card_id'] for r in rows(conn, 'SELECT card_id FROM scene_cast WHERE scene_id = ?', (scene['id'],))]
    if not cast or not (cards or shapes or decks):
        return out
    marks = ', '.join('?' * len(cast))
    theirs = rows(conn, f'SELECT s.id, s.shape, COALESCE((SELECT MAX(i.created_at) FROM images i WHERE i.scene_id = s.id), s.created_at) AS used_at FROM scenes s WHERE s.category = ? AND s.archived = 0 AND s.id <> ? AND EXISTS (SELECT 1 FROM scene_cast sc WHERE sc.scene_id = s.id AND sc.card_id IN ({marks})) ORDER BY used_at DESC, s.set_no DESC LIMIT ?', (scene['category'], scene['id'], *cast, genres.MEMORY_SETS))
    age_of = {r['id']: age for age, r in enumerate(theirs)}
    if shapes:
        for r in theirs:
            key = str(r['shape'] or '').strip().lower()
            if key and key not in out['shapes']:
                out['shapes'][key] = age_of[r['id']]
    if cards and age_of:
        ids = list(age_of)
        for r in rows(conn, f"SELECT scene_id, archetype FROM images WHERE scene_id IN ({', '.join('?' * len(ids))}) AND archetype != ''", tuple(ids)):
            key = str(r['archetype']).strip().lower()
            age = age_of[r['scene_id']]
            if key and age < out['cards'].get(key, genres.MEMORY_SETS):
                out['cards'][key] = age
    if decks and age_of:
        ids = list(age_of)
        for r in rows(conn, f"SELECT scene_id, deck_draws FROM images WHERE scene_id IN ({', '.join('?' * len(ids))}) AND deck_draws != '{{}}'", tuple(ids)):
            age = age_of[r['scene_id']]
            for slot, entry in decks_service.draws(r['deck_draws']).items():
                key = entry['key'].strip().lower()
                seen = out['decks'].setdefault(slot, {})
                if key and age < seen.get(key, genres.MEMORY_SETS):
                    seen[key] = age
        for r in rows(conn, f"SELECT id, deck_draws FROM scenes WHERE id IN ({', '.join('?' * len(ids))}) AND deck_draws != '{{}}'", tuple(ids)):
            age = age_of[r['id']]
            for slot, key in decks_service.scene_slots(r['deck_draws']).items():
                key = key.strip().lower()
                seen = out['decks'].setdefault(slot, {})
                if key and age < seen.get(key, genres.MEMORY_SETS):
                    seen[key] = age
    return out

def _locks_dropped_by_revision(conn: sqlite3.Connection, scene: dict | None, image: dict, before: str, after: str) -> list[str]:
    if scene is None:
        return []
    member = assembly.key_art_member(conn, scene, image)
    if member is None:
        return []
    sheet = key_art.parse_sheet(member['outfit'].get('key_art'))
    return [text for text in key_art.lock_strings(sheet).values() if text in before and text not in after]

def _cast_worlds(conn: sqlite3.Connection, scene_id: str) -> list[dict]:
    out = []
    for row in rows(conn, 'SELECT o.key_art FROM scene_cast sc JOIN outfits o ON o.id = sc.outfit_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,)):
        sheet = key_art.parse_sheet(row['key_art'])
        if sheet.get('world'):
            out.append({'world': sheet['world'], 'atmosphere': sheet.get('atmosphere', '')})
    return out

def _short_sha(text: str) -> str:
    return hashlib.sha256((text or '').strip().encode()).hexdigest()[:16]

def _deck_record(value: object) -> dict:
    if isinstance(value, dict):
        return dict(value)
    try:
        parsed = json.loads(value or '{}')
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}

def _restore_bare_statement(prompt: str, layers: list, genre: str, subject: dict) -> str:
    leads = [x.strip() for x in (genres.condition_bare(genre), genres.condition_partial(genre)) if x]
    line = next((str(l.get('text') or '').strip() for l in layers if isinstance(l, dict) and l.get('label') == 'OUTFIT'), '')
    if not prompt or not line or (not leads) or (not any((line.startswith(x) for x in leads))):
        return prompt
    word = re.sub('[^\\w-]', '', line.split()[0])
    if not word or re.search(f'\\b{re.escape(word)}\\b', prompt, re.IGNORECASE):
        return prompt
    sentences = re.split('(?<=[.!?])\\s+', prompt)
    age = subject.get('age') if isinstance(subject, dict) else None
    at = next((i for i, s in enumerate(sentences) if age and f'{age}-year-old' in s), 0)
    return ' '.join(sentences[:at + 1] + [line] + sentences[at + 1:])

def _restore_style_look(prompt: str, genre: str, style: object) -> str:
    return prompt_rules.restore_look(prompt, genres.rulebook_look(genre, style))[0]

def _restore_accessories(prompt: str, layers: list, outfit: dict | None, genre: str, subject: dict) -> str:
    if not prompt or not outfit:
        return prompt
    line = next((str(l.get('text') or '') for l in layers if isinstance(l, dict) and l.get('label') == 'OUTFIT'), '').lower()
    if not line:
        return prompt
    carried = [p for p in (' '.join(seg.split()).strip(' .,') for seg in str(outfit.get('accessories') or '').split(',')) if p and p.lower() in line]

    def _named(entry: str) -> bool:
        return any((re.search(f'\\b{re.escape(w)}s?\\b', prompt, re.IGNORECASE) for w in re.findall('[\\w-]{4,}', entry)))
    carried = [p for p in carried if not _named(p)]
    if not carried:
        return prompt
    sentence = prompt_rules.accessories_sentence({'accessories': ', '.join(carried)}, already_named=prompt, noun=str(subject.get('subject_noun') or '') if isinstance(subject, dict) else '', genre=genre or None)
    if not sentence:
        return prompt
    sentences = re.split('(?<=[.!?])\\s+', prompt)
    age = subject.get('age') if isinstance(subject, dict) else None
    at = next((i for i, s in enumerate(sentences) if age and f'{age}-year-old' in s), 0)
    return ' '.join(sentences[:at + 1] + [sentence] + sentences[at + 1:])

def _brief_is_the_spine(scene: dict) -> bool:
    decl = genres.brief_expand(scene['category'])
    if not decl or decl.get('steps_lead') is not True:
        return False
    record = _deck_record(scene.get('deck_draws')).get('brief')
    return isinstance(record, dict) and bool(record.get('out_sha')) and (record.get('out_sha') == _short_sha(scene.get('brief') or ''))

def keep_brief_record(old: object, new_text: str) -> str:
    brief = _deck_record(old).get('brief')
    if not isinstance(brief, dict):
        return new_text
    out = _deck_record(new_text)
    out['brief'] = brief
    return json.dumps(out, ensure_ascii=False)

def _chosen_room(conn: sqlite3.Connection, scene_id: str) -> str:
    for room in rows(conn, 'SELECT name, description FROM locations WHERE scene_id = ? ORDER BY position', (scene_id,)):
        if prompt_rules.location_is_authored(room):
            name = (room.get('name') or '').strip()
            seen = (room.get('description') or '').strip()
            return ': '.join((part for part in (name if prompt_rules.location_name_is_authored(name) else '', seen) if part))
    return ''

def _deal_brief_hand(conn: sqlite3.Connection, scene: dict, decl: dict, skip: 'frozenset[str]'=frozenset()) -> dict[str, str]:
    window = int(decl.get('window', 12))
    recent = rows(conn, 'SELECT deck_draws FROM scenes WHERE category = ? AND id <> ? ORDER BY created_at DESC LIMIT ?', (scene['category'], scene['id'], window))
    used: dict[tuple[str, str], int] = {}
    for r in recent:
        dealt = (_deck_record(r['deck_draws']).get('brief') or {}).get('dealt') or {}
        if isinstance(dealt, dict):
            for name, entry in dealt.items():
                used[str(name), str(entry)] = used.get((str(name), str(entry)), 0) + 1
    salt = f"{scene['id']}|{scene.get('deal_salt') or ''}"
    return {name: min(table, key=lambda o, n=name: (used.get((n, o), 0), hashlib.sha256(f'{salt}|{n}|{o}'.encode()).hexdigest())) for name, table in (decl.get('deal') or {}).items() if name not in skip}

def _undealt_retired(decl: dict) -> dict:
    block = decl.get('frame_cards') if isinstance(decl, dict) else None
    if not isinstance(block, dict) or not isinstance(block.get('decks'), dict):
        return decl
    decks = {d: [c for c in cards if not (isinstance(c, dict) and c.get('retired'))] for d, cards in block['decks'].items()}
    return {**decl, 'frame_cards': {**block, 'decks': decks}}

def _deal_frame_cards(conn: sqlite3.Connection, scene: dict, decl: dict, rungs: list[int]) -> list[dict[str, str]]:
    decl = _undealt_retired(decl)
    block = decl.get('frame_cards') if isinstance(decl, dict) else None
    if not isinstance(block, dict) or not rungs:
        return []
    recent = rows(conn, 'SELECT deck_draws FROM scenes WHERE category = ? AND id <> ? ORDER BY created_at DESC LIMIT ?', (scene['category'], scene['id'], int(block.get('window', 6))))
    used: dict[tuple[str, str], int] = {}
    last: set[tuple[str, str]] = set()
    previous = _deck_record(recent[0]['deck_draws']).get('brief') or {} if recent else {}
    for frame in previous.get('cards') or []:
        if isinstance(frame, dict):
            last.update(((str(d), str(k)) for d, k in frame.items()))
    for r in recent:
        for frame in (_deck_record(r['deck_draws']).get('brief') or {}).get('cards') or []:
            if isinstance(frame, dict):
                for deck, key in frame.items():
                    used[str(deck), str(key)] = used.get((str(deck), str(key)), 0) + 1
    for deck, cards in (block.get('decks') or {}).items():
        seen = [used[deck, c['key']] for c in cards if (deck, c['key']) in used]
        if seen:
            mean = sum(seen) / len(seen)
            for c in cards:
                used.setdefault((deck, c['key']), mean)
    salt = f"{scene['id']}|{scene.get('deal_salt') or ''}"
    want = genres.aspect_class(scene.get('aspect_ratio') or '')
    clash: dict[str, set[str]] = {}
    for entry in block.get('clashes') or []:
        for other in entry['with']:
            clash.setdefault(entry['card'], set()).add(other)
            clash.setdefault(other, set()).add(entry['card'])
    held: dict[tuple[str, str], int] = {}
    out: list[dict[str, str]] = []
    sparse = set(block.get('sparse') or [])
    apart = set(block.get('apart') or [])
    shape = {(d, c['key']): c.get('shape') for d, cards in (block.get('decks') or {}).items() for c in cards}

    def repeats(deck: str, key: str) -> bool:
        if deck not in apart or not out or deck not in out[-1]:
            return False
        before = out[-1][deck]
        return before == key or (shape.get((deck, key)) is not None and shape.get((deck, key)) == shape.get((deck, before)))
    ordered = set(block.get('ordered') or [])
    for index, rung in enumerate(rungs):
        frame: dict[str, str] = {}
        for deck, cards in (block.get('decks') or {}).items():
            if deck in sparse:
                continue
            near = [c for c in cards if rung in c['rungs']] or list(cards)
            if deck in ordered:
                pick = near[min(len(near) - 1, index * len(near) // len(rungs))]['key']
                frame[deck] = pick
                held[deck, pick] = held.get((deck, pick), 0) + 1
                continue
            taken = {f'{d}:{k}' for d, k in frame.items()}
            calm = [c for c in near if not clash.get(f"{deck}:{c['key']}", set()) & taken]
            shaped = [c for c in calm if not want or not c.get('formats') or want in c['formats']]
            fits = [c['key'] for c in shaped or calm or near]
            pick = min(fits, key=lambda k, d=deck, i=index: (repeats(d, k), held.get((d, k), 0), (d, k) in last, used.get((d, k), 0), hashlib.sha256(f'{salt}|{i}|{d}|{k}'.encode()).hexdigest()))
            frame[deck] = pick
            held[deck, pick] = held.get((deck, pick), 0) + 1
        out.append(frame)
    return out

def _recent_briefs(conn: sqlite3.Connection, scene: dict, window: int) -> list[dict]:
    recent = rows(conn, 'SELECT deck_draws FROM scenes WHERE category = ? AND id <> ? ORDER BY created_at DESC LIMIT ?', (scene['category'], scene['id'], window))
    return [_deck_record(r['deck_draws']).get('brief') or {} for r in recent]

def _deal_signature(conn: sqlite3.Connection, scene: dict, decl: dict) -> dict | None:
    table = [s for s in decl.get('signatures') or [] if isinstance(s, dict)]
    if not table:
        return None
    chosen = _chosen_signature(scene)
    if chosen:
        hit = next((s for s in table if s.get('key') == chosen), None)
        if hit is not None:
            return dict(hit)
    briefs = _recent_briefs(conn, scene, int(decl.get('window', 12)))
    used: dict[str, int] = {}
    for b in briefs:
        key = str(b.get('signature') or '')
        if key:
            used[key] = used.get(key, 0) + 1
    last = str((briefs[0] if briefs else {}).get('signature') or '')
    salt = f"{scene['id']}|{scene.get('deal_salt') or ''}"
    return dict(min(table, key=lambda s: (s['key'] == last, used.get(s['key'], 0), hashlib.sha256(f"{salt}|signature|{s['key']}".encode()).hexdigest())))

def _stored_signature(scene: dict | None) -> dict | None:
    if not scene:
        return None
    key = str((_deck_record(scene.get('deck_draws')).get('brief') or {}).get('signature') or '')
    if not key:
        return None
    return next((s for s in genres.signatures(scene['category']) if s['key'] == key), None)

def _read_pace(answer: object, states: int) -> dict | None:
    if not isinstance(answer, dict):
        return None
    try:
        start, end = (int(answer.get('from')), int(answer.get('to')))
    except (TypeError, ValueError):
        return None
    if not (1 <= start <= states and 1 <= end <= states):
        return None
    words = answer.get('words')
    return {'from': start, 'to': end, 'words': words.strip() if isinstance(words, str) else ''}

def _lay_pace(start: int, end: int, top: int, count: int) -> list[int]:
    start, end = (min(start, top), min(end, top))
    if count <= 1:
        return [max(start, end)][:max(count, 0)]
    return [round(start + (end - start) * i / (count - 1)) for i in range(count)]

def _paced_climb(scene: dict | None) -> list[int]:
    if not scene:
        return []
    pace = (_deck_record(scene['deck_draws']).get('brief') or {}).get('pace')
    climb = pace.get('climb') if isinstance(pace, dict) else None
    return [int(r) for r in climb] if isinstance(climb, list) and all((isinstance(r, int) for r in climb)) else []

def _pace_words(record: dict) -> dict:
    pace = (record.get('brief') or {}).get('pace') if isinstance(record, dict) else None
    words = pace.get('words') if isinstance(pace, dict) else None
    return {'pace_words': words.strip()} if isinstance(words, str) and words.strip() else {}

def _pace_comes_down(scene: dict | None) -> bool:
    climb = _paced_climb(scene)
    return any((b < a for a, b in zip(climb, climb[1:])))

def _pace_laid(scene: dict | None) -> bool:
    if not scene:
        return False
    pace = (_deck_record(scene['deck_draws']).get('brief') or {}).get('pace')
    return bool(isinstance(pace, dict) and pace.get('laid') and _paced_climb(scene))

def _held_share(scene: dict | None) -> float | None:
    sig = _stored_signature(scene)
    return float(sig['held']) if sig else None

def _spread(eligible: list[int], count: int, salt: str) -> list[int]:
    if count <= 0 or not eligible:
        return []
    count = min(count, len(eligible))
    offset = int(hashlib.sha256(salt.encode()).hexdigest()[:8], 16) / 4294967295
    picks = sorted({eligible[min(len(eligible) - 1, int((j + offset) * len(eligible) / count))] for j in range(count)})
    rest = [p for p in eligible if p not in picks]
    return sorted(picks + rest[:count - len(picks)])

def _deal_sparse(conn: sqlite3.Connection, scene: dict, decl: dict, rungs: list[int], cards: list[dict], signature: dict | None) -> list[dict]:
    decl = _undealt_retired(decl)
    block = decl.get('frame_cards') if isinstance(decl, dict) else None
    if not isinstance(block, dict) or not signature or (not cards):
        return cards
    decks = block.get('decks') or {}
    sparse = [d for d in block.get('sparse') or [] if d in decks]
    if not sparse:
        return cards
    total = len(cards)
    out = [dict(c) for c in cards]
    clash: dict[str, set[str]] = {}
    for entry in block.get('clashes') or []:
        for other in entry['with']:
            clash.setdefault(entry['card'], set()).add(other)
            clash.setdefault(other, set()).add(entry['card'])
    used: dict[tuple[str, str], int] = {}
    for b in _recent_briefs(conn, scene, int(block.get('window', 6))):
        for frame in b.get('cards') or []:
            if isinstance(frame, dict):
                for d, k in frame.items():
                    used[str(d), str(k)] = used.get((str(d), str(k)), 0) + 1
    salt = f"{scene['id']}|{scene.get('deal_salt') or ''}"
    closing = (genres.shot_mix(scene['category']) or {}).get('ends_on_her') or 0
    by_key = {d: {c['key']: c for c in decks[d]} for d in decks}
    rules = block.get('rules') or {}
    yields = [d for d in block.get('yields') or [] if d in decks]
    held: dict[tuple[str, str], int] = {}

    def taken(frame: dict) -> set[str]:
        return {f'{d}:{k}' for d, k in frame.items()}

    def fits(deck: str, i: int) -> list[dict]:
        giving = {f'{y}:{out[i].get(y)}' for y in yields}
        return [c for c in decks[deck] if rungs[i] in c['rungs'] and (not clash.get(f"{deck}:{c['key']}", set()) & taken(out[i]) - giving)]

    def scaled_outside(i: int, scales: list) -> bool:
        return any((by_key.get(d, {}).get(k, {}).get('scale') not in (None, *scales) for d, k in out[i].items()))
    counts = signature.get('counts') or {}
    for deck in sparse:
        rule = rules.get(deck) or {}
        want = round(int(counts.get(deck, 0)) * total / 12)
        last = total - closing if rule.get('spares_end') else total
        eligible = [i for i in range(max(0, min(total, last))) if fits(deck, i)]
        if rule.get('scales'):
            eligible = [i for i in eligible if not scaled_outside(i, rule['scales'])]
        for i in _spread(eligible, want, f'{salt}|{deck}'):
            options = fits(deck, i)
            if not options:
                continue
            pick = min(options, key=lambda c, i=i: (held.get((deck, c['key']), 0), used.get((deck, c['key']), 0), hashlib.sha256(f"{salt}|{i}|{deck}|{c['key']}".encode()).hexdigest()))
            out[i][deck] = pick['key']
            held[deck, pick['key']] = held.get((deck, pick['key']), 0) + 1
            against = clash.get(f"{deck}:{pick['key']}", set())
            for y in yields:
                own = out[i].get(y)
                if not own or f'{y}:{own}' not in against:
                    continue
                calm = [c['key'] for c in decks[y] if rungs[i] in c['rungs'] and f"{y}:{c['key']}" not in against]
                if calm:
                    out[i][y] = min(calm, key=lambda k, i=i, y=y: (sum((1 for f in out if f.get(y) == k)), hashlib.sha256(f'{salt}|{i}|{y}|{k}'.encode()).hexdigest()))
    return out

def _held_piece(phrases: list[str], words: object, covering: frozenset[int]) -> int | None:
    for n, phrase in enumerate(phrases):
        if n in covering and any((re.search(f'\\b{re.escape(str(w))}(e?s)?\\b', str(phrase).lower()) for w in words or [])):
            return n
    return None

def _covering_pieces(category: str, phrases: list[str]) -> frozenset[int]:
    rule = genres.top_rung_bare(category)
    if rule is None:
        return frozenset()
    return frozenset((n for n, phrase in enumerate(phrases) if any((re.search(f'\\b{re.escape(w)}(e?s)?\\b', str(phrase).lower()) for w in rule[1]))))

def _deal_last_frame(conn: sqlite3.Connection, scene: dict, decl: dict, rungs: list[int], cards: list[dict]) -> list[dict]:
    block = decl.get('frame_cards') if isinstance(decl, dict) else None
    cl = (block or {}).get('last_frame') if isinstance(block, dict) else None
    if not isinstance(cl, dict) or not cards or (not rungs):
        return cards
    deck = (block.get('decks') or {}).get(cl.get('deck')) or []
    if not deck:
        return cards
    used: dict[str, int] = {}
    for b in _recent_briefs(conn, scene, int(block.get('window', 6))):
        for frame in b.get('cards') or []:
            if isinstance(frame, dict) and frame.get(cl['deck']):
                used[str(frame[cl['deck']])] = used.get(str(frame[cl['deck']]), 0) + 1
    salt = f"{scene['id']}|{scene.get('deal_salt') or ''}"
    out = [dict(c) for c in cards]
    n = min(int(cl.get('frames') or 1), len(out))
    for i in range(len(out) - n, len(out)):
        options = [c for c in deck if rungs[i] in c['rungs']] or list(deck)
        pick = min(options, key=lambda c, i=i: (used.get(c['key'], 0), hashlib.sha256(f"{salt}|{i}|{cl['deck']}|{c['key']}".encode()).hexdigest()))
        out[i][cl['deck']] = pick['key']
        used[pick['key']] = used.get(pick['key'], 0) + 1
        for deck in block.get('sparse') or []:
            if deck != cl['deck']:
                out[i].pop(deck, None)
    return out

def _deal_top_hold(conn: sqlite3.Connection, scene: dict, decl: dict, rungs: list[int], cards: list[dict], phrases: list[str] | None=None) -> list[dict]:
    block = decl.get('frame_cards') if isinstance(decl, dict) else None
    tc = (block or {}).get('top_hold') if isinstance(block, dict) else None
    if not isinstance(tc, dict) or not cards or (not rungs):
        return cards
    deck = (block.get('decks') or {}).get(tc.get('deck')) or []
    top = max(rungs)
    if tc.get('when_bare'):
        bare_rule = genres.top_rung_bare(scene['category'])
        if bare_rule is None or top < bare_rule[0]:
            return cards
    elif top < genres.LADDER_RUNGS:
        return cards
    at_top = [i for i, r in enumerate(rungs) if r == top]
    picks = at_top[:max(0, min(int(tc.get('frames') or 0), len(at_top) - 1))]
    if not deck or not picks:
        return cards
    used: dict[str, int] = {}
    for b in _recent_briefs(conn, scene, int(block.get('window', 6))):
        for frame in b.get('cards') or []:
            if isinstance(frame, dict) and frame.get(tc['deck']):
                used[str(frame[tc['deck']])] = used.get(str(frame[tc['deck']]), 0) + 1
    salt = f"{scene['id']}|{scene.get('deal_salt') or ''}"
    out = [dict(c) for c in cards]
    held: dict[str, int] = {}
    covering = _covering_pieces(scene['category'], phrases) if phrases is not None else frozenset()
    garment: int | None = None
    for i in picks:
        aim = covering if garment is None else frozenset({garment})
        options = [c for c in deck if top in c['rungs'] and (phrases is None or 'acts_on' not in c or _held_piece(phrases, c['acts_on'], aim) is not None)]
        if not options:
            continue
        first = next((c for c in options if c['key'] in held), None) if tc.get('same_card') else None
        pick = first or min(options, key=lambda c, i=i: (held.get(c['key'], 0), used.get(c['key'], 0), hashlib.sha256(f"{salt}|{i}|{tc['deck']}|{c['key']}".encode()).hexdigest()))
        out[i][tc['deck']] = pick['key']
        if tc.get('replaces'):
            out[i].pop(str(tc['replaces']), None)
        if phrases is not None and garment is None and pick.get('acts_on'):
            garment = _held_piece(phrases, pick['acts_on'], covering)
        held[pick['key']] = held.get(pick['key'], 0) + 1
    return out

def _top_hold_keep(category: str, dealt: list, phrases: list[str]) -> dict[int, int]:
    decl = genres.brief_expand(category) or {}
    tc = (decl.get('frame_cards') or {}).get('top_hold') or {}
    deck = tc.get('deck') if isinstance(tc, dict) else None
    if not deck:
        return {}
    covering = _covering_pieces(category, phrases)
    out: dict[int, int] = {}
    garment: int | None = None
    for i, f in enumerate(dealt):
        card = _card_by_key(category, deck, f.get(deck)) if isinstance(f, dict) else None
        if card and card.get('acts_on'):
            aim = covering if garment is None else frozenset({garment})
            n = _held_piece(phrases, card['acts_on'], aim)
            if n is not None:
                out[i] = n
                garment = n if garment is None else garment
    return out

def _top_hold_frames(category: str, dealt: list) -> frozenset[int]:
    decl = genres.brief_expand(category) or {}
    tc = (decl.get('frame_cards') or {}).get('top_hold') or {}
    deck = tc.get('deck') if isinstance(tc, dict) else None
    if not deck:
        return frozenset()
    return frozenset((i for i, f in enumerate(dealt) if isinstance(f, dict) and f.get(deck)))
_AZIMUTHS = sorted(spec_check._VIEWPOINT_TIERS[0], key=len, reverse=True)

def _splice_view(camera: str, view: str) -> str:
    text = (camera or '').strip()
    head, dot, tail = text.partition('·')
    low = head.lower()
    side = next((a for a in _AZIMUTHS if a in low), '')
    new_head = f'{side}, {view}' if side else view
    return f"{new_head} · {tail.rsplit('·', 1)[-1].strip()}" if dot else new_head

def _splice_side(camera: str, side: str) -> str:
    text = (camera or '').strip()
    head, dot, tail = text.partition('·')
    low = head.lower()
    found = next((a for a in _AZIMUTHS if a in low), '')
    if found:
        at = low.index(found)
        head = head[:at] + side + head[at + len(found):]
    else:
        head = f'{side}, {head.strip()}' if head.strip() else side
    return f'{head.strip()} ·{tail}' if dot else head.strip()

def _frame_rules(category: str) -> dict[str, dict]:
    decl = genres.brief_expand(category) or {}
    rules = (decl.get('frame_cards') or {}).get('rules') or {}
    return {str(d): r for d, r in rules.items() if isinstance(r, dict)}

def _words_re(words: object) -> 're.Pattern[str] | None':
    listed = sorted({str(w) for w in words or [] if str(w).strip()}, key=len, reverse=True)
    if not listed:
        return None
    return re.compile('\\b(?:' + '|'.join((re.escape(w) for w in listed)) + ')\\b', re.IGNORECASE)

def _chosen_signature(scene: dict | None) -> str:
    brief = _deck_record((scene or {}).get('deck_draws')).get('brief') or {}
    if not isinstance(brief, dict):
        return ''
    return str(brief.get('chosen_signature') or '').strip()

def set_chosen_signature(conn: sqlite3.Connection, scene_id: str, key: str) -> None:
    row = one(conn, 'SELECT deck_draws FROM scenes WHERE id = ?', (scene_id,))
    record = _deck_record(row['deck_draws'] if row else '{}')
    brief = dict(record.get('brief') or {}) if isinstance(record.get('brief'), dict) else {}
    if key:
        brief['chosen_signature'] = key
        if brief.get('signature') or brief.get('out_sha'):
            brief['signature'] = key
    else:
        brief.pop('chosen_signature', None)
    if brief:
        record['brief'] = brief
    else:
        record.pop('brief', None)
    conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (json.dumps(record, ensure_ascii=False) if record else '{}', scene_id))
    conn.commit()

def _splice_scale(camera: str, scale: str) -> str:
    text = (camera or '').strip()
    if '·' not in text:
        return f'{text} · {scale}' if text else scale
    head, _, tail = text.partition('·')
    lens = tail.split(',', 1)[1] if ',' in tail else ''
    return f'{head.strip()} · {scale},{lens}' if lens else f'{head.strip()} · {scale}'

def _tidy_clause(text: str) -> str:
    text = re.sub('[ \\t]{2,}', ' ', text or '')
    text = re.sub('\\s+,', ',', text)
    text = re.sub('(?:,\\s*){2,}', ', ', text)
    text = re.sub('\\s+([.!?])', '\\1', text)
    text = re.sub('\\(\\s*', '(', text)
    text = re.sub('\\s+\\)', ')', text)
    return text.strip(' ,')

def _strip_word_clauses(text: str, words: 're.Pattern[str]', *, keep_lead: bool=False) -> str:
    if not text or not words.search(text):
        return text or ''
    lead, body = ('', text)
    if keep_lead:
        matched = re.match('^(.*?-year-old.*?\\.)(\\s*)', text, re.DOTALL)
        if matched:
            lead, body = (matched.group(0), text[matched.end():])
    sentences = re.split('(?<=[.!?])\\s+', body.strip())
    kept: list[str] = []
    for sentence in sentences:
        if not sentence:
            continue
        end = sentence[-1] if sentence[-1] in '.!?' else ''
        core = sentence[:-1] if end else sentence
        if ',' in core:
            clauses = [c.strip() for c in core.split(',') if c.strip() and (not words.search(c))]
            if clauses:
                kept.append(', '.join(clauses) + end)
            continue
        if not words.search(sentence):
            kept.append(sentence)
            continue
        cleaned = _tidy_clause(words.sub('', sentence))
        if cleaned and re.search('[A-Za-z]', cleaned):
            kept.append(cleaned)
    out = _tidy_clause(' '.join(kept))
    if not out and body.strip():
        out = _tidy_clause(words.sub('', body))
    return (lead + out).strip() if lead else out

def _strip_crop_words(beat: str, camera: str) -> str:
    hits = prompt_rules.crop_word_hits(beat, camera)
    if not hits:
        return beat
    out = beat
    words = sorted({w for _zone, found in hits for w in found}, key=len, reverse=True)
    for word in words:
        out = re.sub(f'\\b{re.escape(word)}\\b', '', out, flags=re.IGNORECASE)
    return _tidy_clause(out)

def _card_by_key(category: str, deck: str, key: object) -> dict | None:
    if not key:
        return None
    decl = genres.brief_expand(category) or {}
    cards = ((decl.get('frame_cards') or {}).get('decks') or {}).get(deck) or []
    return next((c for c in cards if c.get('key') == key), None)

def _lock_dealt_beats(category: str, beats: list, dealt: list) -> list:
    rules = _frame_rules(category)
    strips = {d: _words_re(r.get('only_when_dealt')) for d, r in rules.items()}
    crops = genres.has_headless_crops(category)
    out = []
    for i, beat in enumerate(beats):
        if not isinstance(beat, dict):
            out.append(beat)
            continue
        frame = dealt[i] if i < len(dealt) and isinstance(dealt[i], dict) else {}
        b = dict(beat)
        camera = str(b.get('camera') or '')
        text = str(b.get('beat') or '')
        held = {d: _card_by_key(category, d, k) for d, k in frame.items()}
        held = {d: c for d, c in held.items() if c}
        for card in held.values():
            if card.get('side'):
                camera = _splice_side(camera, str(card['side']))
        for card in held.values():
            if card.get('view'):
                camera = _splice_view(camera, str(card['view']))
        for card in held.values():
            if card.get('scale'):
                camera = _splice_scale(camera, str(card['scale']))
        for deck, rule in rules.items():
            if deck in held and rule.get('scales'):
                got = spec_check._pick(camera.split('·')[-1] if camera else '', spec_check.SCALES)
                if got not in rule['scales']:
                    camera = _splice_scale(camera, str(rule['fallback_scale']))
        for deck, rule in rules.items():
            if deck in held and rule.get('append'):
                card_text = str(held[deck].get('text') or '').strip()
                if card_text and card_text not in text:
                    text = (text.rstrip().rstrip('.') + '. ' + card_text).strip()
            elif deck not in held and strips.get(deck) is not None:
                text = _strip_word_clauses(text, strips[deck])
        if crops and camera and text:
            text = _strip_crop_words(text, camera)
        b['camera'] = camera
        b['beat'] = text
        out.append(b)
    return out

def _lock_expression_prompt(text: str, scene: dict, position: int) -> tuple[str, str]:
    cards = _stored_frame_cards(scene)
    if position < 0 or position >= len(cards) or (not isinstance(cards[position], dict)):
        return (text, '')
    category = str(scene.get('category') or '')
    frame = cards[position]
    out, notes = (text or '', [])
    for deck, rule in _frame_rules(category).items():
        card = _card_by_key(category, deck, frame.get(deck))
        if card:
            card_text = str(card.get('text') or '').strip()
            if rule.get('prompt') and card_text and (card_text not in out):
                out = (out.rstrip() + ' ' + card_text).strip()
                notes.append(f'{deck} card appended')
            continue
        words = _words_re(rule.get('only_when_dealt'))
        if words is not None:
            stripped = _strip_word_clauses(out, words, keep_lead=True)
            if stripped != out:
                out = stripped
                notes.append(f'words of an undealt {deck} card stripped')
    if out == (text or ''):
        return (text, '')
    return (out, '; '.join(notes))

def _frame_card_texts(category: object, frame: object) -> dict[str, str]:
    decl = genres.brief_expand(str(category or '')) or {}
    decks = (decl.get('frame_cards') or {}).get('decks') or {}
    if not isinstance(frame, dict):
        return {}
    out = {}
    for deck, key in frame.items():
        text = next((c['text'] for c in decks.get(deck) or [] if c['key'] == key), '')
        if text:
            out[deck] = text
    return out

def _frame_card_sentences(category: object, frame: object) -> list[str]:
    decl = genres.brief_expand(str(category or '')) or {}
    decks = (decl.get('frame_cards') or {}).get('decks') or {}
    if not isinstance(frame, dict):
        return []
    out = []
    for deck, key in frame.items():
        card = next((c for c in decks.get(deck) or [] if c['key'] == key), None)
        if card and str(card.get('frame') or '').strip():
            out.append(card['frame'])
    return out

def _frame_card_atmosphere(category: object, frame: object) -> str:
    decl = genres.brief_expand(str(category or '')) or {}
    decks = (decl.get('frame_cards') or {}).get('decks') or {}
    found = ''
    for deck, key in frame.items() if isinstance(frame, dict) else []:
        card = next((c for c in decks.get(deck) or [] if c['key'] == key), None)
        if card and str(card.get('atmosphere') or '').strip():
            found = str(card['atmosphere']).strip()
    return found

def _frame_card_note(category: object, writer: str) -> str:
    decl = genres.brief_expand(str(category or '')) or {}
    return str(((decl.get('frame_cards') or {}).get('notes') or {}).get(writer) or '')

def _stored_frame_cards(scene: dict | None) -> list:
    if not scene:
        return []
    cards = (_deck_record(scene['deck_draws']).get('brief') or {}).get('cards')
    return cards if isinstance(cards, list) else []

def remix_wardrobe(conn: sqlite3.Connection, scene_id: str) -> list[dict]:
    out: list[dict] = []
    for row in rows(conn, 'SELECT c.name AS card_name, c.category AS category, o.id AS outfit_id, o.name AS outfit_name FROM scene_cast sc JOIN cards c ON c.id = sc.card_id LEFT JOIN outfits o ON o.id = sc.outfit_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,)):
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (row['outfit_id'],)) if row['outfit_id'] else None
        out.append({'name': row['card_name'], 'outfit': row['outfit_name'] or '', 'wardrobe': assembly._outfit_text(outfit, worn=False, genre=(row['category'] or '').strip() or None)})
    return out

def _solo_wearer(conn: sqlite3.Connection, scene_id: str) -> tuple[dict, str | None] | None:
    cast = rows(conn, 'SELECT c.id AS card_id, c.category AS category, sc.outfit_id AS outfit_id FROM scene_cast sc JOIN cards c ON c.id = sc.card_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,))
    if len(cast) != 1 or not cast[0]['outfit_id']:
        return None
    genre = (cast[0]['category'] or '').strip() or None
    if not genre or not genres.has_wardrobe_state(genre):
        return None
    outfit = one(conn, 'SELECT * FROM outfits WHERE id = ? AND card_id = ?', (cast[0]['outfit_id'], cast[0]['card_id']))
    if outfit is None or not assembly.outfit_pieces(dict(outfit), genre):
        return None
    return (dict(outfit), genre)

def _planner_headgear(conn: sqlite3.Connection, scene: dict) -> dict:
    members = assembly._cast_members(conn, scene, {'use_scene_cast': 1})
    if len(members) != 1:
        return {}
    head = assembly.frame_head(members[0].get('outfit'))
    return {'headgear': head} if head else {}

def _planner_cast(conn: sqlite3.Connection, scene_id: str, wearer: tuple[dict, str | None] | None) -> list[dict]:
    cast = remix_wardrobe(conn, scene_id)
    if wearer is not None and len(cast) == 1:
        outfit, genre = wearer
        cast[0]['pieces'] = [{'n': n, 'piece': text} for n, text in enumerate(assembly.outfit_pieces(outfit, genre))]
    return cast

def _stored_picks(raw: object) -> list[int] | None:
    try:
        data = json.loads(str(raw or ''))
    except ValueError:
        return None
    picks = data.get('pieces') if isinstance(data, dict) else None
    return picks if isinstance(picks, list) else None

def _last_declared_wearing(existing: list, wearer: tuple[dict, str | None] | None=None) -> list[int] | None:
    for e in reversed(existing):
        picks = _stored_picks(e['wearing'])
        if picks is None:
            continue
        if wearer is None:
            return picks
        outfit, genre = wearer
        return assembly.declared_wearing(dict(e), outfit, genre)
    return None

def _piece_numbers(raw: object, count: int) -> list[int] | None:
    if not isinstance(raw, list) or any((not isinstance(n, int) or isinstance(n, bool) or (not 0 <= n < count) for n in raw)):
        return None
    return sorted(set(raw))

def _one_way_walk(previous: list[int] | None, answers: list[list[int] | None]) -> tuple[list[list[int] | None], list[list[int]], list[list[int | None]]]:
    state = previous
    first: int | None = None
    since: dict[int, int] = {}
    kept: list[list[int] | None] = []
    returns: list[list[int]] = []
    left: list[list[int | None]] = []
    for i, picks in enumerate(answers):
        if picks is None:
            kept.append(list(state) if state is not None else None)
            returns.append([])
            left.append([])
            continue
        if state is None:
            first = i
        back = [n for n in picks if state is not None and n not in state]
        held = [n for n in picks if n not in back]
        kept.append(held)
        returns.append(back)
        left.append([since.get(n, first) for n in back])
        for n in state or []:
            if n not in held:
                since[n] = i
        state = held
    return (kept, returns, left)

def _one_way_wearing(previous: list[int] | None, answers: list[list[int] | None]) -> tuple[list[list[int] | None], list[list[int]]]:
    kept, returns, _left = _one_way_walk(previous, answers)
    return (kept, returns)

def _declared_wearing(wearer: tuple[dict, str | None] | None, beats: list, existing: list, first_position: int, *, one_way: bool=False, bare: 'tuple[int, frozenset[int]] | None'=None, intensity: object=None, keep: 'frozenset[int] | dict[int, int]'=frozenset()) -> tuple[list[str], list[str]]:
    out = [''] * len(beats)
    faults: list[str] = []
    if wearer is None or not any((isinstance(b, dict) and 'wearing' in b for b in beats)):
        return (out, faults)
    outfit, genre = wearer
    count = len(assembly.outfit_pieces(outfit, genre))
    previous = _last_declared_wearing(existing)
    answers = [_piece_numbers(b.get('wearing') if isinstance(b, dict) else None, count) for b in beats]
    if bare is not None:
        at_rung_before = any(((e['rung'] or 0) >= bare[0] for e in existing if isinstance(e, dict) or hasattr(e, 'keys')))
        first_at_rung = None if at_rung_before else next((i for i, b in enumerate(beats) if isinstance(b, dict) and _declared_rung(b, intensity) >= bare[0]), None)
        for i, beat in enumerate(beats):
            if isinstance(keep, dict) and i in keep and (answers[i] is not None):
                answers[i] = sorted({n for n in answers[i] if n not in bare[1]} | {keep[i]})
                continue
            if i == first_at_rung:
                continue
            if i in keep:
                continue
            if answers[i] is not None and isinstance(beat, dict) and (_declared_rung(beat, intensity) >= bare[0]):
                gone = [n for n in answers[i] if n in bare[1]]
                if gone:
                    answers[i] = [n for n in answers[i] if n not in bare[1]]
                    faults.append(f'beat {first_position + i + 1}: piece(s) {gone} cover her at rung {bare[0]}; taken off (flow.top_rung_bare)')
    kept, returns = _one_way_wearing(_last_declared_wearing(existing, wearer), answers) if one_way else ([], [])
    for i, beat in enumerate(beats):
        label = f'beat {first_position + i + 1}'
        picks = answers[i]
        if picks is None:
            raw = beat.get('wearing') if isinstance(beat, dict) else None
            if one_way and kept[i] is not None:
                faults.append(f'{label}: `wearing` is not a list of piece numbers from 0 to {count - 1} ({raw!r}) — the frame keeps the pieces the beat before it held')
                out[i] = assembly.wearing_record(outfit, genre, kept[i], _stored_beat(beat, genre))
                continue
            faults.append(f'{label}: `wearing` is not a list of piece numbers from 0 to {count - 1} ({raw!r}) — the frame keeps the whole wardrobe')
            continue
        if one_way:
            if returns[i]:
                faults.append(f'{label}: `wearing` put back piece(s) {returns[i]} after they had left her; removed, so each piece stays off once it has left her')
            out[i] = assembly.wearing_record(outfit, genre, kept[i] or [], _stored_beat(beat, genre))
            continue
        if previous is not None and (not set(picks) <= set(previous)):
            faults.append(f'{label}: `wearing` puts back piece(s) {sorted(set(picks) - set(previous))} after they had left her')
        out[i] = assembly.wearing_record(outfit, genre, picks, _stored_beat(beat, genre))
        previous = picks
    return (out, faults)

def _cast_brief(conn: sqlite3.Connection, scene_id: str) -> list[dict]:
    return rows(conn, 'SELECT c.name AS card_name, o.name AS outfit_name FROM scene_cast sc JOIN cards c ON c.id = sc.card_id LEFT JOIN outfits o ON o.id = sc.outfit_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,))

def active_job_for(conn: sqlite3.Connection, target_type: str, target_id: str) -> dict | None:
    return one(conn, "SELECT * FROM jobs WHERE target_type = ? AND target_id = ? AND state IN ('queued', 'running') ORDER BY created_at LIMIT 1", (target_type, target_id))

def _gaze_applies(beat: object) -> bool:
    camera = str(beat.get('camera') or '') if isinstance(beat, dict) else ''
    return prompt_rules.holds_head(camera) and prompt_rules.shows_face(camera)

def _beat_gaze_faults(beats: list, genre: str) -> list[str]:
    declared = genres.beat_gaze(genre)
    if not declared:
        return []
    faces = [(i, b) for i, b in enumerate(beats or []) if _gaze_applies(b)]
    missing = [i + 1 for i, b in faces if not str(b.get('gaze') or '').strip()]
    words = [str(w).lower() for w in declared['lens_words']]
    at_lens = sum((1 for _, b in faces if any((re.search(f'\\b{re.escape(w)}\\b', str(b.get('gaze') or '').lower()) for w in words))))
    allowed = max(1, len(faces) // int(declared['lens_one_in']))
    faults: list[str] = []
    if missing:
        faults.append('`gaze` is empty on the beats that show the face: ' + ', '.join((str(n) for n in missing)))
    if at_lens > allowed:
        faults.append(f'`gaze` is on the camera on {at_lens} of {len(faces)} beats that show the face, and this set allows {allowed}')
    return faults

def _stored_beat(beat: object, genre: str | None) -> str:
    if not isinstance(beat, dict):
        return ''
    return _beat_with_gaze(beat, genre) if genre else str(beat.get('beat') or '')

def _beat_with_gaze(beat: dict, genre: str) -> str:
    text = str(beat.get('beat') or '')
    declared = genres.beat_gaze(genre)
    gaze = str(beat.get('gaze') or '').strip().rstrip('.')
    if not declared or not gaze or (not _gaze_applies(beat)):
        return text
    return f"{text.rstrip()} {declared['sentence'].format(gaze=gaze)}".strip()

def _dealt_rung_faults(beats: list, rungs: list[int], ceiling: object) -> list[str]:
    out = []
    for i, (beat, rung) in enumerate(zip(beats, rungs or [])):
        if not isinstance(beat, dict):
            continue
        said = _declared_rung(beat, ceiling)
        if said == 0:
            beat['rung'] = rung
        elif said != rung:
            out.append(f'beat {i + 1} declares rung {said}; it was dealt rung {rung}. Write that beat at rung {rung}')
    return out

def _declared_rung(beat: dict, ceiling: object) -> int:
    try:
        want = int(beat.get('rung') or 0)
    except (TypeError, ValueError):
        return 0
    if want <= 0:
        return 0
    try:
        top = int(ceiling or 0)
    except (TypeError, ValueError):
        return want
    return min(want, top) if top > 0 else want

def _rung_composure(genre: str, rung: int) -> str:
    top = genres.composure_ceiling(genre)
    if not top:
        return ''
    if rung == 1:
        return genres.composure_baseline(genre)
    return top if 2 <= rung <= genres.LADDER_RUNGS else ''

def _declared_composure(beat: dict, genre: str, rung: int) -> str:
    raw = str(beat.get('composure') or '').strip().lower()
    hit = genres.composure_rung(genre, raw)
    if hit:
        return str(hit['key'])
    guess = _rung_composure(genre, int(rung) if rung else 0)
    hit = genres.composure_rung(genre, guess) if guess else None
    return str(hit['key']) if hit else ''
_REACH_OPENS = {'': frozenset(), 'affect': frozenset({'affect'}), 'event': frozenset({'affect', 'event', 'after'})}

def _earned_composures(beats: list, genre: str, ceiling: int, already: list | None=None, reach: str='', sources: tuple=(), named: str='') -> list[str]:
    declared = [_declared_composure(b, genre, _declared_rung(b, ceiling)) for b in beats]
    try:
        rung_rows = list(genres.composure(genre).get('rungs') or [])
    except Exception:
        rung_rows = []
    roles = {str(r.get('key') or '').lower(): str(r.get('earned') or '') for r in rung_rows}
    worded = {str(r.get('key') or '').lower() for r in rung_rows if r.get('words')}
    once_keys = {str(r.get('key') or '').lower() for r in rung_rows if r.get('once')}
    opened: set[str] = set()
    if sources:
        for rung in rung_rows:
            words = rung.get('words') or []
            key = str(rung.get('key') or '').lower()
            if key and isinstance(words, list) and any((_quoted_in(word, *sources) for word in words)):
                opened.add(key)
    if not genres.has_emotion(genre) or not any(roles.values()):
        return declared
    top = genres.composure_ceiling(genre)
    opens = _REACH_OPENS.get(str(reach or '').strip().lower(), frozenset())
    broken = any((roles.get(str(c or '').strip().lower()) == 'event' for c in already or []))
    out: list[str] = []
    for key in declared:
        role = roles.get(key, '')
        if key and role:
            if role not in opens or (role == 'after' and (not broken)):
                logger.info("composure %r refused -- it is %r and this set's brief reaches %r; using %r", key, role, reach or '(nothing)', top or '(undeclared)')
                key = top
            elif role == 'event':
                broken = True
        if sources and key in worded and (key not in opened) and top:
            logger.info('composure %r refused -- its brief-words are absent; using %r', key, top)
            key = top
        out.append(key)
    if once_keys and top:
        seen: set[str] = set()
        for i in range(len(out) - 1, -1, -1):
            if out[i] in once_keys:
                if out[i] in seen:
                    out[i] = top
                else:
                    seen.add(out[i])
    if 'affect' in opens and sources and named and top:
        rows = {str(r.get('key') or '').lower(): r for r in rung_rows}

        def _named(key: str) -> bool:
            words = rows[key].get('words') or []
            return isinstance(words, list) and any((_quoted_in(word, named) for word in words))
        opened_fill = [key for key in opened if key in rows and (not rows[key].get('once')) and (str(rows[key].get('earned') or '') == 'affect') and _named(key)]
        opened_once = [key for key in opened if key in rows and rows[key].get('once') and (str(rows[key].get('earned') or '') == 'affect') and _named(key)]
        if len(opened_fill) <= 1 and (len(opened_fill) == 1 or len(opened_once) == 1):
            visible = [i for i, beat in enumerate(beats) if prompt_rules.holds_head(str(beat.get('camera') or '')) and prompt_rules.shows_face(str(beat.get('camera') or ''))]
            if len(opened_once) == 1 and (not any((out[i] == opened_once[0] for i in visible))):
                try:
                    ceiling_n = int(ceiling or 0)
                except (TypeError, ValueError):
                    ceiling_n = 0
                candidates = [i for i in visible if out[i] == top and ceiling_n > 0 and (_declared_rung(beats[i], ceiling) == ceiling_n)]
                if candidates:
                    logger.info('composure %r placed -- the brief opened %r on the last ceiling frame that shows her face', top, opened_once[0])
                    out[candidates[-1]] = opened_once[0]
            if len(opened_fill) == 1:
                for i in visible:
                    if out[i] == top:
                        logger.info('composure %r filled -- the brief opened %r and this frame shows her face', top, opened_fill[0])
                        out[i] = opened_fill[0]
    return out
_LETTER_RUN = re.compile('[^\\W\\d_]+')

def _words(text: object) -> list[str]:
    folded = unicodedata.normalize('NFKC', str(text or '')).casefold()
    return _LETTER_RUN.findall(folded.replace('’', "'"))

def _quoted_in(phrase: object, *sources: object) -> bool:
    want = _words(phrase)
    if not want:
        return False
    n = len(want)
    for source in sources:
        have = _words(source)
        if any((have[i:i + n] == want for i in range(len(have) - n + 1))):
            return True
    return False

def _directed_reach(genre: str, reach: object, quote: object, brief: object, progression: object='') -> str:
    token = str(reach or '').strip().lower()
    if not token or token not in _REACH_OPENS:
        return ''
    if not genres.has_emotion(genre):
        return ''
    declared = set(genres.composure_earned(genre, token))
    if not declared:
        return ''
    if not _quoted_in(quote, brief, progression):
        return ''
    return token

def _attribute_input(entity: dict, kind: str, category: str | None=None) -> dict:
    from . import entity_attributes
    values = entity_attributes.values(entity)
    if kind == 'scene':
        switch = genres.decks_switch(category or str(entity.get('category') or ''))
        if switch and switch in values:
            values = {k: v for k, v in values.items() if k != switch}
    if not values:
        return {}
    return {'entity_id': entity['id'], 'kind': kind, 'attributes': values, 'clauses': assembly._attribute_text(entity, kind, category)}

def _attributes_to_fill(card: dict) -> dict:
    from . import entity_attributes
    try:
        schema = genres.writer_fill_schema(str(card.get('category') or ''), 'card')
    except Exception:
        return {}
    held = entity_attributes.values(dict(card))
    return {key: {**spec, 'if_the_brief_does_not_say': random.Random(f"{card.get('id')}:{key}").choice(spec['options'])} for key, spec in schema.items() if not str(held.get(key) or '').strip()}

def _filled_attributes(card: dict, to_fill: dict, written: dict) -> str | None:
    from . import entity_attributes
    answer = written.get('attributes') if isinstance(written.get('attributes'), dict) else {}
    picks = {key: str(answer.get(key)).strip() if str(answer.get(key) or '').strip() in to_fill[key]['options'] else to_fill[key]['if_the_brief_does_not_say'] for key in to_fill}
    if not picks:
        return None
    merged = {**entity_attributes.values(dict(card)), **picks}
    try:
        pinned = entity_attributes.provenance(dict(card)) or None
        valid = genres.validate_attributes(card['category'], 'card', merged, snapshot=pinned)
    except Exception as exc:
        logger.warning('card attributes not filled on %s: %s', card['id'], str(exc)[:200])
        return None
    return json.dumps(valid, ensure_ascii=False)

def _with_portrait_attribute_lines(prompt: str, card: dict, category: str) -> str:
    from . import entity_attributes
    lines = genres.portrait_attribute_lines(category, entity_attributes.values(card))
    lines = [line for line in lines if line not in prompt]
    if not lines:
        return prompt
    block = ' '.join((line if line.endswith('.') else f'{line}.' for line in lines))
    treatment = str(genres.pack(category).get('casting_treatment') or '').strip()
    head = treatment[:40]
    at = prompt.find(head) if head else -1
    if at > 0:
        return f'{prompt[:at].rstrip()} {block} {prompt[at:]}'
    return f'{prompt.rstrip()} {block}'

def _card_attribute_context(card: dict | None) -> dict:
    record = _attribute_input(dict(card), 'card') if card else {}
    return {'package_attributes': [record]} if record else {}

def _scene_attribute_inputs(conn: sqlite3.Connection, scene: dict) -> dict:
    records = [_attribute_input(scene, 'scene')]
    for kind, table, column in (('card', 'cards', 'card_id'), ('outfit', 'outfits', 'outfit_id')):
        for entity in rows(conn, f"SELECT e.* FROM scene_cast x JOIN {table} e ON e.id=x.{column} WHERE x.scene_id=? AND e.attributes <> '{{}}' ORDER BY x.position", (scene['id'],)):
            records.append(_attribute_input(entity, kind, scene['category']))
    records = [record for record in records if record]
    return {'package_attributes': records} if records else {}

def _worn_by(card: dict) -> dict:
    return {'name': card['name'], 'age': card['age'], 'look': card['look'], 'hair_color': card['hair_color'] if 'hair_color' in card.keys() else '', 'hair': card['hair'], 'build': card['build'], 'bust': card['bust'], **({'char_class': card['char_class']} if key_art.declared(card['category']) else {})}

def _her_facts(card: Any) -> dict[str, str]:
    if card is None:
        return {}
    row = dict(card)
    out: dict[str, str] = {}
    for axis in genres.pack(row.get('category') or '').get('axes') or []:
        value = str(row.get(genres.axis_column(axis)) or '').strip()
        if value:
            out[axis['key']] = value
    return out

def _kit_axis(category: str, card: dict | None) -> dict[str, str]:
    if not card:
        return {}
    looks = genres.casting_looks(category)
    key, column = casting_deal.axis_column(looks or {}, category)
    if not key:
        return {}
    value = str(card[column] if column in card.keys() else '').strip()
    return {key: value} if value else {}

def _wardrobe_soul(card: dict) -> str:
    reach = genres.soul_reach(card['category'], 'looks')
    return _plate_soul(dict(card), reach if reach else ('meets',) if key_art.declared(card['category']) else ('meets', 'wants', 'tempo', 'world'))

def _frozen_engine(spec: dict) -> str:
    render_specs.validate_request(spec)
    provider = spec.get('provider', 'comfy')
    if provider == 'stub':
        return engines.UNBOUND
    if provider not in {'comfy', 'replicate'}:
        raise ValueError(f'Unsupported frozen render provider: {provider}')
    return provider

class JobPools:

    def __init__(self, writer: WriterProvider, renderer: RenderProvider):
        self.writer = writer
        self.renderer = renderer
        self.engines = engines.EngineLimiter()
        self.wake = {lane: asyncio.Event() for lane in LANE_LIMITS}
        self.tasks: list[asyncio.Task] = []
        self.stopping = False
        self.owner_loop = None

    async def start(self) -> None:
        self.stopping = False
        self.owner_loop = asyncio.get_running_loop()
        self.writer = owner_proxy(self.writer, self.owner_loop)
        self.renderer = owner_proxy(self.renderer, self.owner_loop)
        self.engines = owner_proxy(self.engines, self.owner_loop)
        self.wake = {lane: owner_proxy(event, self.owner_loop) for lane, event in self.wake.items()}
        owned = _owned_lanes()
        for lane in LANE_LIMITS:
            if lane in owned:
                continue
            logger.warning('%s lane is owned by the FARM: this process enqueues %s jobs and never claims them. Start the farm with --website, or set RENDER_LANE_OWNER=app to render here against COMFYUI_URL.', lane, lane)
        for lane, kinds in orphan_kinds(owned).items():
            logger.error('%s lane is dropped here and the farm does not claim %s: those jobs will queue and NOBODY will run them. Either add the kind to farm/website.py::_CLAIM_KINDS or keep the %s lane in _owned_lanes().', lane, ', '.join(kinds), lane)
        for lane, limit in owned.items():
            for slot in range(limit):
                self.tasks.append(asyncio.create_task(self._worker(lane, slot)))
        self.tasks.append(asyncio.create_task(self._dataset_reader(), name='dataset-reader'))

    async def stop(self) -> None:
        self.stopping = True
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []

    def enqueue(self, conn: sqlite3.Connection, lane: str, kind: str, label: str, target_type: str, target_id: str, payload: dict | None=None, card_id: str | None=None, dedupe: bool=True, engine: str | None=None, priority: int=PRIORITY_NORMAL) -> dict:
        return self.enqueue_many(conn, [{'lane': lane, 'kind': kind, 'label': label, 'target_type': target_type, 'target_id': target_id, 'payload': payload, 'card_id': card_id, 'dedupe': dedupe, 'engine': engine, 'priority': priority}])[0]

    async def aenqueue(self, conn: sqlite3.Connection, lane: str, kind: str, label: str, target_type: str, target_id: str, payload: dict | None=None, **options) -> dict:
        spec = {'lane': lane, 'kind': kind, 'label': label, 'target_type': target_type, 'target_id': target_id, 'payload': payload, **options}
        return (await self.aenqueue_many(conn, [spec]))[0]

    async def aenqueue_many(self, conn: sqlite3.Connection, specs: list[dict]) -> list[dict]:
        try:
            await moderation.warm(conn, specs)
        except moderation.ModerationUnavailable as exc:
            raise JobRefused(str(exc)) from exc
        return self.enqueue_many(conn, specs)

    def enqueue_many(self, conn: sqlite3.Connection, specs: list[dict]) -> list[dict]:
        if not specs:
            return []
        try:
            moderation.fulfil(moderation.needed_rewrites(conn, specs))
        except moderation.ModerationUnavailable as exc:
            raise errors.invalid(str(exc), {'code': 'moderation_unavailable'}) from exc
        if not conn.in_transaction:
            conn.execute('BEGIN IMMEDIATE')
        wanted = [s for s in specs if s.get('dedupe', True)]
        active: dict[tuple[str, str], dict] = {}
        keys = [(s['target_type'], s['target_id']) for s in wanted]
        for start in range(0, len(keys), 400):
            chunk = keys[start:start + 400]
            marks = ','.join(('(?, ?)' for _ in chunk))
            found = rows(conn, f"SELECT * FROM jobs WHERE state IN ('queued', 'running') AND (target_type, target_id) IN ({marks}) ORDER BY created_at", tuple((value for key in chunk for value in key)))
            for job in found:
                active.setdefault((job['target_type'], job['target_id']), job)
        out: list[dict] = []
        fresh: list[dict] = []
        claimed: set[tuple[str, str]] = set()
        stamp = now_iso()
        package_cache: dict = {}
        for spec in specs:
            key = (spec['target_type'], spec['target_id'])
            if spec.get('dedupe', True):
                existing = active.get(key)
                if existing is not None:
                    existing = dict(existing)
                    existing['deduped'] = True
                    out.append(existing)
                    continue
                if key in claimed:
                    twin = dict(next((j for j in fresh if (j['target_type'], j['target_id']) == key)))
                    twin['deduped'] = True
                    out.append(twin)
                    continue
                claimed.add(key)
            payload, pinned_package = package_jobs.capture(conn, spec['target_type'], spec['target_id'], spec.get('payload') or {}, cache=package_cache)
            try:
                job_capabilities.require(spec['kind'], payload, pinned_package)
            except UnsupportedCapability as exc:
                raise errors.invalid(str(exc), {'code': exc.code, 'path': exc.path}) from exc
            job = {'id': new_id('job'), 'lane': spec['lane'], 'kind': spec['kind'], 'state': 'queued', 'label': spec['label'], 'target_type': spec['target_type'], 'target_id': spec['target_id'], 'card_id': spec.get('card_id'), 'payload': json.dumps(payload), 'error': None, 'priority': int(spec.get('priority', PRIORITY_NORMAL)), 'created_at': stamp, 'started_at': None, 'finished_at': None}
            if spec['kind'] in self.RENDER_KINDS:
                table = {'image_render': 'images', 'portrait_render': 'cards', 'outfit_render': 'outfits', 'lab_render': 'lab_renders', 'writer_lab_render': 'writer_arms'}[spec['kind']]
                target = one(conn, f'SELECT id FROM {table} WHERE id=?', (spec['target_id'],))
                if target:
                    payload = render_specs.prepare(conn, spec['kind'], spec['target_id'], payload, job['id'], pinned_package, self.renderer, owner=RENDER_LANE_OWNER)
                    job['payload'] = json.dumps(payload)
            engine = spec.get('engine')
            job['engine'] = engine if engine is not None else self._engine_hint(conn, spec['kind'], spec['target_id'], payload)
            fresh.append(job)
            out.append(job)
        if fresh:
            conn.executemany('INSERT INTO jobs (id, lane, kind, state, label, target_type, target_id, card_id, payload, engine, priority, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [(j['id'], j['lane'], j['kind'], 'queued', j['label'], j['target_type'], j['target_id'], j['card_id'], j['payload'], j['engine'], j['priority'], j['created_at']) for j in fresh])
            conn.commit()
            for lane in {j['lane'] for j in fresh}:
                self.wake[lane].set()
        return out
    RENDER_KINDS = frozenset({'image_render', 'portrait_render', 'outfit_render', 'lab_render', 'writer_lab_render'})

    @staticmethod
    def _engine_hint(conn: sqlite3.Connection, kind: str, target_id: str, payload: dict) -> str:
        if kind not in JobPools.RENDER_KINDS:
            return engines.UNBOUND
        if payload.get('render_spec'):
            return _frozen_engine(payload['render_spec'])
        recipe_id = str(payload.get('recipe_id') or '').strip()
        if not recipe_id:
            if kind == 'image_render':
                row = one(conn, 'SELECT s.recipe_id AS rid FROM images i JOIN scenes s ON s.id = i.scene_id WHERE i.id = ?', (target_id,))
                recipe_id = (row or {}).get('rid') or assembly.cast_recipe_id(conn, target_id) or ''
            elif kind == 'portrait_render':
                row = one(conn, 'SELECT recipe_id FROM cards WHERE id = ?', (target_id,))
                recipe_id = (row or {}).get('recipe_id') or ''
            elif kind == 'outfit_render':
                row = one(conn, 'SELECT c.recipe_id AS rid FROM outfits o JOIN cards c ON c.id = o.card_id WHERE o.id = ?', (target_id,))
                recipe_id = (row or {}).get('rid') or ''
            elif kind == 'lab_render':
                row = one(conn, 'SELECT recipe_id FROM lab_renders WHERE id = ?', (target_id,))
                recipe_id = (row or {}).get('recipe_id') or ''
            elif kind == 'writer_lab_render':
                row = one(conn, 'SELECT r.recipe_id AS rid FROM writer_arms a JOIN writer_runs r ON r.id = a.run_id WHERE a.id = ?', (target_id,))
                recipe_id = (row or {}).get('rid') or ''
        return engines.engine_for_recipe(recipe_id)

    @staticmethod
    def _guard_rev(payload: dict, row: dict, what: str) -> None:
        base_rev = payload.get('base_rev')
        if base_rev is not None and row['rev'] != base_rev:
            raise JobRefused(f'{what} changed since this job was queued — nothing overwritten. Re-run the writer against the current version.')

    @staticmethod
    def _carry_own_rev(conn: sqlite3.Connection, job: dict, payload: dict, table: str, row_id: str) -> None:
        if payload.get('base_rev') is None:
            return
        row = one(conn, f'SELECT rev FROM {table} WHERE id = ?', (row_id,))
        if row is None:
            return
        payload['base_rev'] = row['rev']
        if not job.get('id'):
            return
        stored = json.loads(job.get('payload') or '{}')
        stored['base_rev'] = row['rev']
        conn.execute('UPDATE jobs SET payload = ? WHERE id = ?', (json.dumps(stored, ensure_ascii=False), job['id']))

    def retry(self, conn: sqlite3.Connection, job_id: str) -> dict | None:
        job = one(conn, 'SELECT * FROM jobs WHERE id = ?', (job_id,))
        if job is None or job['state'] != 'error':
            return None
        conn.execute("UPDATE jobs SET state = 'queued', error = NULL, started_at = NULL, finished_at = NULL WHERE id = ?", (job_id,))
        conn.commit()
        self.wake[job['lane']].set()
        return one(conn, 'SELECT * FROM jobs WHERE id = ?', (job_id,))

    async def _dataset_reader(self) -> None:
        from . import dataset

        def once() -> int:
            conn = connect(busy_timeout_ms=BUSY_TIMEOUT_WORKER_MS)
            try:
                return dataset.sweep(conn, render_root=render_dir())
            finally:
                conn.close()
        while not self.stopping:
            try:
                done = await asyncio.to_thread(once)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception('dataset reader pass failed')
                done = 0
            await asyncio.sleep(1 if done else 15)

    async def _worker(self, lane: str, slot: int) -> None:
        await run_worker(lambda: self._worker_body(lane, slot), name=f'catalog-{lane}-{slot}')

    async def _worker_body(self, lane: str, slot: int) -> None:
        conn = connect(busy_timeout_ms=BUSY_TIMEOUT_WORKER_MS)
        claim_misses, claim_reported_at = (0, 0.0)
        try:
            while not self.stopping:
                try:
                    conn.execute(f'PRAGMA busy_timeout = {BUSY_TIMEOUT_WORKER_MS}')
                    job = self._claim(conn, lane)
                except Exception as exc:
                    claim_misses += 1
                    if time.monotonic() - claim_reported_at >= 60:
                        logger.warning('%s worker %d could not claim %d time(s) in the last minute: %s', lane, slot, claim_misses, exc)
                        claim_misses, claim_reported_at = (0, time.monotonic())
                    await asyncio.sleep(0.25)
                    continue
                if job is None:
                    try:
                        await asyncio.wait_for(self.wake[lane].wait(), timeout=1.0)
                        self.wake[lane].clear()
                    except asyncio.TimeoutError:
                        pass
                    continue
                try:
                    conn.execute(f'PRAGMA busy_timeout = {BUSY_TIMEOUT_JOB_MS}')
                    await self._execute(conn, job)
                    conn.execute("UPDATE jobs SET state = 'done', finished_at = ? WHERE id = ? AND state = 'running'", (now_iso(), job['id']))
                    conn.commit()
                except JobRefused as refused:
                    conn.rollback()
                    self._fail(conn, job['id'], str(refused))
                except Exception as exc:
                    conn.rollback()
                    self._fail(conn, job['id'], f'{type(exc).__name__}: {exc}')
        except asyncio.CancelledError:
            pass
        finally:
            conn.close()

    def _claim(self, conn: sqlite3.Connection, lane: str) -> dict | None:
        return claim_next(conn, lane, self.engines.available())

    def _fail(self, conn: sqlite3.Connection, job_id: str, message: str) -> None:
        conn.execute("UPDATE jobs SET state = 'error', error = ?, finished_at = ? WHERE id = ? AND state = 'running'", (message[:500], now_iso(), job_id))
        conn.commit()

    async def _execute(self, conn: sqlite3.Connection, job: dict) -> None:
        payload = json.loads(job['payload'] or '{}')
        handler = {'card_write': self._card_write, 'outfit_write': self._outfit_write, 'scene_direction': self._scene_direction, 'location_description': self._location_description, 'scene_plan': self._scene_plan, 'image_write': self._image_write, 'image_remix': self._image_remix, 'image_revise': self._image_revise, 'card_prompt': self._card_prompt, 'card_looks': self._card_looks, 'outfit_prompt': self._outfit_prompt, 'lab_render': self._lab_render, 'image_render': self._image_render, 'portrait_render': self._portrait_render, 'outfit_render': self._outfit_render}.get(job['kind'])
        if handler is None:
            raise JobRefused(f"Unknown job kind: {job['kind']}")
        pinned = package_jobs.load(conn, payload)
        job_capabilities.require(job['kind'], payload, pinned)
        writer_config = writer_configuration.load(conn, payload)
        job_writer = self._writer_for_payload(job['kind'], payload)
        token = _JOB_WRITER.set(job_writer) if job_writer is not None else None
        try:
            with genres.using_snapshot(pinned) if pinned else nullcontext(), writer_configuration.using_snapshot(writer_config):
                await handler(conn, job, payload)
        finally:
            if token is not None:
                _JOB_WRITER.reset(token)

    def _writer_for_payload(self, kind: str, payload: dict):
        named = payload.get(lab_writers.PAYLOAD_KEY)
        if named is None:
            return None
        if kind not in lab_writers.CARD_CHAIN_KINDS:
            raise JobRefused(f"Writer refused — a {kind} job names writer {named!r}, and a lab writer rides only the card chain ({', '.join(sorted(lab_writers.CARD_CHAIN_KINDS))}).")
        try:
            wanted = lab_writers.resolve(named)
        except lab_writers.UnknownWriter as exc:
            raise JobRefused(f'Writer refused — {exc}') from exc
        if not wanted:
            return None
        try:
            default = wanted == lab_writers.card_default()
        except lab_writers.UnknownWriter:
            default = False
        provider, _, model = wanted.partition(':')
        try:
            from ..providers import factory as writer_factory
            factory = owner_proxy(writer_factory, self.owner_loop)
            built = factory.writer_for(provider, model, lab=False) if default else factory.writer_for(provider, model)
        except Exception as exc:
            raise JobRefused(f'Writer refused — {wanted} will not build: {exc}') from exc
        return owner_proxy(built, self.owner_loop)

    async def _write(self, kind: str, context: dict, *, writer=None) -> dict:
        category = context.get('genre')
        if category:
            genres.require_writer_kind(category, kind)
            context = writer_prompts.resolve_user_turn_notes(category, context)
        if writer is None:
            job_writer = _JOB_WRITER.get()
            if job_writer is not None:
                written = await job_writer.write(kind, context)
                if isinstance(written, dict):
                    written.pop('_meta', None)
                return written
            writer = self.writer
        return await writer.write(kind, context)

    async def _fill_person(self, conn: sqlite3.Connection, card_id: str, brief_text: str, *, context: dict, genre: str) -> None:
        import functools as _ft
        try:
            answer = await self._write('card_person', context)
        except Exception as exc:
            logger.warning('card_person failed for %s, the soul falls back to its own retry: %s', card_id, str(exc)[:300])
            answer = None
        await self._fill_slots(conn, card_id, brief_text, column='soul', kind='card_person', context=context, extract=_ft.partial(sheet.extract_soul, genre=genre), slots=soul_service.SLOTS, verbatim=soul_service.VERBATIM_SLOTS, genre=genre, prefetched=answer)

    async def _fill_slots(self, conn: sqlite3.Connection, card_id: str, brief_text: str, *, column: str, kind: str, context: dict, extract: Callable[[Any], dict[str, dict[str, str]]], slots: tuple[str, ...], verbatim: tuple[str, ...], genre: str, prefetched: Any | None=None) -> Any | None:
        if not brief_text and (not context.get('her_facts')):
            return None
        row = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,))
        if row is None:
            return None
        try:
            if soul_service.parse(row[column], slots):
                return None
        except soul_service.SoulError:
            pass
        filled, raw_used = await self._write_slots(conn, card_id, column, kind, context, extract, slots, genre, prefetched=prefetched)
        for note in soul_service.advisories(filled, slots, verbatim):
            logger.warning('%s advisory on %s: %s', column, card_id, note)
        conn.execute(f'UPDATE cards SET {column} = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (json.dumps(filled, ensure_ascii=False), now_iso(), card_id))
        conn.commit()
        return raw_used

    async def _write_slots(self, conn: sqlite3.Connection, card_id: str, column: str, kind: str, context: dict, extract: Callable[[Any], dict[str, dict[str, str]]], slots: tuple[str, ...], genre: str, prefetched: Any | None=None) -> tuple[dict[str, dict[str, str]], Any | None]:
        used = _used_clauses(conn, column, slots, card_id, genre)
        problems: list[str] = []
        best: dict[str, Any] = {}
        raw_used: Any | None = None
        for attempt in (1, 2):
            ask = dict(context)
            if problems:
                ask['_your_previous_answer_had_these_problems'] = problems
                ask['_ask'] = f"{context.get('_ask', '')} Your previous answer had the problems listed in `_your_previous_answer_had_these_problems`. Fix every one and return EVERY slot with BOTH states filled — a set missing one slot cannot be stored, and a clause already used on another person makes these two people the same person on the sheet."
            try:
                raw = prefetched if attempt == 1 and prefetched is not None else await self._write(kind, ask)
                raw_used = raw
                filled = extract(raw)
            except sheet.BriefError as exc:
                if exc.partial:
                    best = exc.partial
                problems = [str(exc)]
                logger.warning('%s rejected on ask %d for %s: %s', column, attempt, card_id, str(exc)[:300])
                continue
            except Exception as exc:
                logger.warning('%s writer failed for %s: %s', column, card_id, str(exc)[:300])
                break
            clashes = soul_service.collisions(filled, used, slots)
            if not clashes:
                return (filled, raw_used)
            best = filled
            problems = [f'{slot}.{state} is already stored word for word on a different person in this catalogue: {text!r}' for slot, state, text in clashes]
            logger.warning('%s on %s reuses %d clause(s) from another card', column, card_id, len(clashes))
            if attempt == 2:
                return (filled, raw_used)
        completed = soul_service.fill_gaps(best, column, genre)
        generic = soul_service.default_slots(completed, column, genre)
        logger.warning('%s for %s falls back to the default on %s. The panel shows the default rather than nothing, and marks it.', column, card_id, ', '.join(generic) or 'every slot')
        return (completed, raw_used)

    async def _card_write(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        ok, msg, card = age_gate.check_card(conn, job['target_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        self._guard_rev(payload, card, 'Card')
        mode = payload.get('mode', 'fill_empty')
        vocab = genres.pack(card['category'])
        wall = [dict(r) for r in rows(conn, 'SELECT name, ' + ', '.join(CARD_FACE_SLOTS) + ' FROM cards WHERE category = ? AND archived = 0 AND id != ? ORDER BY created_at', (card['category'], card['id']))]
        used_face = _face_ledger(wall)
        existing_roster = [{'name': r['name']} for r in wall]
        context = {**({'package_attributes': [_attribute_input(card, 'card')]} if _attribute_input(card, 'card') else {}), 'genre': card['category'], 'brief': casting_deal.identity_brief(card['brief'], genres.casting(card['category'])), 'name': card['name'], **({} if genres.unique_first_names(card['category']) else {'existing_roster': existing_roster}), **({'used_face': used_face} if (vocab.get('casting') or {}).get('face_ledger_in_context', True) else {}), 'axis_options': {axis['key']: axis['options'] for axis in vocab.get('axes', []) if mode == 'rewrite' or not str(dict(card).get(genres.axis_column(axis)) or '').strip()}, 'human_picked': {'age': card['age']}}
        context.update({f: card[f] for f in CARD_VISIBLE})
        context['operator_set'] = sorted((f for f in CARD_OVERRIDABLE + CARD_RETIRED if card[f]))
        context['retired_axes'] = [f for f in CARD_RETIRED if card[f]]
        context['may_replace_operator_values'] = mode == 'rewrite'
        context['writer_owned'] = list(CARD_WRITER_OWNED)
        context['needs_name'] = _writer_may_name(card)
        first_names = _wall_first_names(wall) if context['needs_name'] and genres.unique_first_names(card['category']) else {}
        if first_names:
            context['first_names_taken'] = sorted(first_names.values(), key=str.casefold)
        deal_decl = genres.casting(card['category'])
        if deal_decl and casting_deal.never_dealt(dict(card)) and _card_is_established(conn, card['id']):
            logger.info('card_fields casting deal skipped on %s: established, never dealt', card['id'])
            deal_decl = None
        quotable = casting_deal.quotable_brief(card['brief'], card['category']) if deal_decl else ''
        face_quotable = casting_deal.identity_brief(quotable, deal_decl)
        deal_record: dict = {}
        if deal_decl:
            deal_record, moved = casting_deal.deal(conn, dict(card), deal_decl, str(job.get('id') or card['id']), mode, accents_allowed=not _card_is_established(conn, card['id']), quotable=quotable)
            if moved:
                conn.execute('UPDATE cards SET casting = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (json.dumps(deal_record, ensure_ascii=False, sort_keys=True), now_iso(), card['id']))
                self._carry_own_rev(conn, job, payload, 'cards', card['id'])
                conn.commit()
            logger.info('card_fields casting deal on %s: %s%s', card['id'], deal_record, '' if moved else ' (kept)')
        hands = _deal_casting_hands(conn, card, vocab, str(job.get('id') or card['id']), narrow=casting_deal.accent_axis_narrow(deal_decl, deal_record, dict(card)))
        if hands:
            context['dealt'] = hands
            logger.info('card_fields dealt on %s: %s', card['id'], hands)
        if deal_decl:
            deal_key = casting_deal.context_key('card_fields', deal_decl, deal_record, gid=card['category'])
            if deal_key:
                context['casting'] = deal_key
        roster_names = {_norm_text(r['name']) for r in wall if str(r['name'] or '').strip()}
        to_fill = _attributes_to_fill(dict(card))
        if to_fill:
            context['attributes_to_fill'] = to_fill
        written = await self._write('card_fields', context)
        mark_note = casting_deal.apply_mark(written, deal_decl, deal_record, face_quotable)
        if mark_note:
            logger.info('card_fields on %s: %s', card['id'], mark_note)
        for note in casting_deal.apply_accents(written, deal_decl, deal_record, face_quotable):
            logger.info('card_fields on %s: %s', card['id'], note)
        keyed_card = key_art.declared(card['category'])
        axis_keys = {axis['key'] for axis in vocab.get('axes', [])}
        problems = [problem for problem in (_face_clash(written, wall), _face_missing_noun(written), _card_fields_missing(written, card, axis_keys), _card_over_cap(written) if keyed_card else '', _unasked_mark(written, card, vocab), _first_name_fault(written, first_names)) if problem] + _casting_faults(written, card, vocab, hands, roster_names) + casting_deal.family_faults(written, deal_decl, deal_record, face_quotable)
        if problems:
            logger.info('card_fields face re-ask on %s: %s', card['id'], ' | '.join(problems))
            retry = dict(context)
            retry['_your_previous_answer_had_these_problems'] = problems
            retry['_your_previous_answer'] = dict(written)
            written = _merge_reask(written, await self._write('card_fields', retry))
            casting_deal.apply_mark(written, deal_decl, deal_record, face_quotable)
            casting_deal.apply_accents(written, deal_decl, deal_record, face_quotable)
            if _unasked_mark(written, card, vocab):
                logger.info('card_fields dropped an unasked mark on %s: %r', card['id'], written.get('face_mark'))
                written['face_mark'] = ''
            still = [problem for problem in (_face_clash(written, wall), _face_missing_noun(written), _card_fields_missing(written, card, axis_keys), _card_over_cap(written) if keyed_card else '', _first_name_fault(written, first_names)) if problem] + _casting_faults(written, card, vocab, hands, roster_names) + casting_deal.family_faults(written, deal_decl, deal_record, face_quotable)
            if still:
                logger.warning('card_fields face still faulty after one re-ask on %s: %s', card['id'], ' | '.join(still))
        composed = _compose_anchor(written)
        if composed:
            written['anchor'] = composed
        fields, values = ([], [])
        foreign_axes = _axis_columns_of_other_packs(card['category'])
        for f in CARD_WRITABLE:
            if f not in written:
                continue
            if f in foreign_axes:
                continue
            if mode == 'fill_empty' and card[f] and (f in CARD_OVERRIDABLE):
                continue
            if keyed_card and f in CARD_WRITER_OWNED and (card[f] or '').strip() and _card_is_established(conn, card['id']):
                continue
            if f == 'gender' and (not (card[f] or '').strip()) and _card_is_established(conn, card['id']):
                continue
            value = '' if written[f] is None else written[f]
            if f in _DEALABLE and isinstance(value, str) and value.strip() and (value.strip() != str(card[f] or '').strip()) and (value.strip() not in {str(o) for a in vocab.get('axes', []) if a['key'] == f for o in a.get('options') or []}):
                logger.warning('card_fields off-list %s on %s dropped: %r', f, card['id'], value)
                continue
            if isinstance(value, str) and value.strip():
                found = prompt_rules.find_negations(value)
                if found:
                    cleaned = prompt_rules.strip_negated_clauses(value)
                    logger.warning('card_fields returned a negation in %s for %s (%s) — dropped: %r -> %r', f, card['id'], found, value, cleaned)
                    value = cleaned
            fields.append(f'{f} = ?')
            values.append(value)
        name = str(written.get('name') or '').strip()[:CARD_NAME_MAX]
        if name and _norm_text(name) in roster_names:
            logger.warning('card_fields duplicate name on %s left unset: %r', card['id'], name)
            name = ''
        if name and _writer_may_name(card):
            fields.append('name = ?')
            values.append(name)
        filled = _filled_attributes(dict(card), to_fill, written) if to_fill else None
        if filled is not None:
            fields.append('attributes = ?')
            values.append(filled)
        if fields:
            conn.execute(f"UPDATE cards SET {', '.join(fields)}, rev = rev + 1, updated_at = ? WHERE id = ?", (*values, now_iso(), card['id']))
            self._carry_own_rev(conn, job, payload, 'cards', card['id'])
            conn.commit()
        brief_text = casting_deal.identity_brief((card['brief'] or '').strip(), genres.casting(card['category']))
        card_genre = card['category']
        card_noun = assembly.subject_noun(card)
        facts = _her_facts(one(conn, 'SELECT * FROM cards WHERE id = ?', (card['id'],)) or card)
        await self._fill_person(conn, card['id'], brief_text, context={**_card_attribute_context(one(conn, 'SELECT * FROM cards WHERE id = ?', (card['id'],))), **sheet.person_context(brief_text, card['age'], genre=card_genre, casting=casting_deal.context_key('card_person', deal_decl, deal_record, gid=card_genre), facts=facts), 'genre': card_genre, 'subject_noun': card_noun}, genre=card_genre)
        fresh = one(conn, 'SELECT * FROM cards WHERE id = ?', (card['id'],))
        stored_soul = ((fresh['soul'] if fresh is not None else '') or '').strip()
        already_styled = fresh is not None and ((fresh['wardrobe'] or '').strip() or (fresh['setting'] or '').strip())
        portrait = _portrait_look(conn, dict(fresh), deal_record, str(job.get('id') or card['id'])) if fresh is not None and stored_soul and (not already_styled) else None
        if stored_soul and (not already_styled):
            try:
                styling_kind = 'card_styling'
                styling_ctx = sheet.styling_context(brief_text, stored_soul, hair_length=(fresh['hair_length'] if fresh else '') or '', hair_worn=(fresh['hair_worn'] if fresh else '') or '', genre=card['category'], casting=casting_deal.context_key('card_styling', deal_decl, deal_record, gid=card['category']), kit_axis=_kit_axis(card['category'], fresh), facts=_her_facts(fresh))
                styling_ctx.update(_card_attribute_context(fresh))
                if portrait:
                    styling_ctx['portrait_look'] = {'otype': portrait['otype'], 'register': portrait['register'], **({'look': portrait['look']} if portrait.get('look') else {})}
                written_styling = await self._write(styling_kind, styling_ctx)
                wardrobe, setting = sheet.extract_styling(written_styling)
            except Exception as exc:
                logger.warning('Styling not written for %s: %s', card['id'], str(exc)[:400])
            else:
                legal = prompt_rules.setup_slugs_for(writer_prompts._casting_setups_for({'genre': card['category']}))
                if setting and setting not in legal:
                    logger.warning('Styling for %s named an unknown setting %r; falling back to the id hash.', card['id'], setting)
                    setting = ''
                if wardrobe or setting:
                    conn.execute('UPDATE cards SET wardrobe = ?, setting = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (wardrobe, setting, now_iso(), card['id']))
                if wardrobe and portrait:
                    held = casting_deal.parse(fresh['casting'])
                    held['portrait_look'] = {'slot': portrait['slot'], 'otype': portrait['otype'], **({'library': portrait['library']} if portrait.get('library') else {})}
                    conn.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(held, ensure_ascii=False, sort_keys=True), card['id']))
                    self._carry_own_rev(conn, job, payload, 'cards', card['id'])
        if payload.get('and_prompt'):
            conn.commit()
            chain = _carry_writer(payload, {'and_render': payload.get('and_render', True), 'seed': payload.get('seed')})
            if _looks_due(conn, dict(card), deal_record):
                chain['and_looks'] = True
            self.enqueue(conn, 'writer', 'card_prompt', f'Prompt · {job_subject(card)}', 'card', card['id'], chain, card_id=card['id'], dedupe=False)

    @staticmethod
    def _answer_pieces(outfit, written: dict, options: list[str], mode: str, log: bool=False) -> tuple[list[dict], list[str]]:
        raw = written.get('pieces')
        if raw is None:
            return ([], [])
        if mode == 'fill_empty' and outfit['pieces']:
            return ([], [p['material'] for p in prompt_rules.parse_pieces(outfit['pieces']) if p.get('material')])
        will_store_material = 'material' in written and (not (mode == 'fill_empty' and outfit['material']))
        look = written.get('material') or '' if will_store_material else outfit['material'] or ''
        cleaned, rejected = prompt_rules.resolve_piece_materials(raw, options, str(look))
        if log:
            for garment, value in rejected:
                logger.info('outfit_fields on %s: piece material %r on %r dropped — %s', outfit['id'], value, garment, "not one of this setting's piece materials" if options else 'this setting keeps one material for the whole look')
        return (cleaned, [p['material'] for p in cleaned if p.get('material')])

    async def _outfit_write(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (job['target_id'],))
        if outfit is None:
            raise JobRefused('Outfit not found')
        ok, msg, _ = age_gate.check_card(conn, outfit['card_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        self._guard_rev(payload, outfit, 'Outfit')
        mode = payload.get('mode', 'fill_empty')
        keep_otype = bool(payload.get('keep_otype'))
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (outfit['card_id'],))
        vocab = genres.pack(card['category']) if card else {}
        attributes = [value for value in (_attribute_input(outfit, 'outfit', card['category'] if card else None), _attribute_input(card, 'card') if card else {}) if value]
        context = {**({'package_attributes': attributes} if attributes else {}), 'genre': card['category'] if card else None, 'brief': outfit['brief'], 'current_name': str(outfit['name'])[:OUTFIT_NAME_REASK_CLIP] if _name_faults({'name': outfit['name']}) else outfit['name'], 'current_garment_type': outfit['otype'], 'axis_options': {axis['key']: axis['options'] for axis in vocab.get('outfit_axes', [])}, 'worn_by': _worn_by(card) if card else None, 'soul': _wardrobe_soul(card) if card else '', 'soul_is': writer_prompts.SOUL_IS}
        if mode == 'fill_empty':
            context.update({f: outfit[f] for f in OUTFIT_WRITABLE})
            context['pieces'] = prompt_rules.parse_pieces(outfit['pieces'])
        brief_decides = bool(payload.get('brief_decides'))
        dealt = _deal_wardrobe_hands(conn, dict(outfit), card['category'], vocab, str(job.get('id') or outfit['id']), mode) if card and (not brief_decides) else {}
        if dealt:
            context['dealt'] = dealt
            logger.info('outfit_fields dealt on %s: %s', outfit['id'], dealt)
        move = _deal_wardrobe_move(vocab, str(job.get('id') or outfit['id'])) if card and (not brief_decides) and (not _brief_decides_every_dealt_axis(outfit['brief'] or '', vocab)) else ''
        if move:
            context['dealt_move'] = move
        written = await self._write('outfit_fields', context)
        brief = outfit['brief'] or ''
        feet = ' '.join(str(payload.get('feet_sentence') or '').split())
        garment_words = ' '.join(brief.split())
        if feet and feet in garment_words:
            garment_words = garment_words.replace(feet, ' ')
        piece_options = genres.piece_materials(card['category']) if card else []
        _, piece_materials_in_answer = self._answer_pieces(outfit, written, piece_options, mode)
        faults = []
        for axis in vocab.get('outfit_axes', []) or []:
            if not isinstance(axis, dict):
                continue
            key = genres.axis_column(axis)
            if keep_otype and key == 'otype':
                continue
            options = axis.get('options') or []
            named = _brief_names_option(garment_words, options, hyphen_joins=True)
            given = str(written.get(key) or '')
            if key == 'material' and named and any((prompt_rules.same_material(named, m) for m in piece_materials_in_answer)):
                continue
            if key in OUTFIT_WRITABLE and named and (given != named) and (_brief_names_option(garment_words, [given], hyphen_joins=True) != given):
                faults.append(f'`{key}`: the brief names {named!r} in its own words and you returned {given!r}. Return {named!r} unless the brief uses that word for a different piece.')
        faults += _wardrobe_faults(written, dealt)
        palette = payload.get('palette') if isinstance(payload.get('palette'), list) else []
        if palette and card is not None:
            looks_decl = genres.casting_looks(card['category']) or {}
            allowed = set(palette) | {str(c) for c in looks_decl.get('palette_neutrals') or []}
            stray = sorted({str(p.get('color')) for p in written.get('pieces') or [] if isinstance(p, dict) and str(p.get('color') or '').strip() and (str(p.get('color')) not in allowed)})
            if stray:
                faults.append(f"`pieces`: colours {stray} are outside this look's palette {palette}. Wear every piece in a palette colour.")
        stored_name = str(outfit['name'] or '').strip()
        name_kept = mode == 'fill_empty' and bool(stored_name)
        name_faults = [] if name_kept else _name_faults(written)
        faults += name_faults
        if not str(written.get('garments') or '').strip() and (not (mode == 'fill_empty' and str(outfit['garments'] or '').strip())):
            faults.append(_GARMENTS_MISSING)
        if faults:
            logger.info('outfit_fields re-ask on %s: %s', outfit['id'], ' | '.join((f[:200] for f in faults)))
            retry = dict(context)
            retry['_your_previous_answer_had_these_problems'] = faults
            previous = dict(written)
            if name_faults:
                previous['name'] = str(previous['name'])[:OUTFIT_NAME_REASK_CLIP]
            retry['_your_previous_answer'] = previous
            written = _merge_reask(written, await self._write('outfit_fields', retry))
        if not name_kept and _name_faults(written):
            garments = outfit['garments'] if mode == 'fill_empty' and outfit['garments'] else written.get('garments')
            head = _name_from_garments(garments)
            if head:
                logger.info('outfit_fields name on %s: still not a label after the re-ask, named from garments: %r', outfit['id'], head)
                written['name'] = head
            else:
                logger.info('outfit_fields name on %s: still not a label after the re-ask and no garments to name it from, stored name kept', outfit['id'])
                written.pop('name', None)
        if not name_kept and stored_name and ('name' in written) and (not str(written.get('name') or '').strip()):
            logger.info('outfit_fields name on %s: written blank, stored name kept', outfit['id'])
            written.pop('name')
        landing = outfit['name'] if name_kept or 'name' not in written else written.get('name')
        if not str(landing or '').strip():
            garments = outfit['garments'] if mode == 'fill_empty' and outfit['garments'] else written.get('garments')
            otype = outfit['otype'] if (keep_otype or mode == 'fill_empty') and outfit['otype'] else written.get('otype') or outfit['otype']
            fallback = _blank_name_fallback(garments, outfit['brief'], otype)
            if fallback:
                logger.info('outfit_fields name on %s: blank, named %r', outfit['id'], fallback)
                written['name'] = fallback
        for axis, option in (payload.get('choose') or {}).items() if isinstance(payload.get('choose'), dict) else []:
            if axis in OUTFIT_WRITABLE and axis not in OUTFIT_JSON_FIELDS and isinstance(option, str):
                if str(written.get(axis) or '') != option:
                    logger.info('outfit_fields %s on %s: the writer answered %r, the chosen %r stands', axis, outfit['id'], written.get(axis), option)
                written[axis] = option
        carried = [payload.get('accent')] + list(payload.get('accents') or [])
        for accent in (a for a in carried if isinstance(a, dict)):
            if not str(accent.get('text') or '').strip():
                continue
            worn = ' '.join((str(written.get(k) if k in written else outfit[k] or '') for k in ('accessories', 'neckwear', 'garments')))
            if not casting_deal.themes_in(worn, {'accent': [str(w) for w in accent.get('words') or []]}):
                have = str(written.get('accessories') if 'accessories' in written else outfit['accessories'] or '').strip()
                written['accessories'] = ', '.join((x for x in (have, str(accent['text']).strip()) if x))
                logger.info('outfit_fields on %s: dealt detail %r written into accessories', outfit['id'], accent['text'])
        fields, values = ([], [])
        for f in OUTFIT_WRITABLE:
            if f not in written:
                continue
            if mode == 'fill_empty' and (stored_name if f == 'name' else outfit[f]):
                continue
            if keep_otype and f == 'otype' and outfit['otype']:
                if written[f] != outfit['otype']:
                    logger.info('outfit_fields otype on %s: the writer answered %r, the dealt %r stands', outfit['id'], written[f], outfit['otype'])
                continue
            fields.append(f'{f} = ?')
            if f in OUTFIT_JSON_FIELDS:
                cleaned, _ = self._answer_pieces(outfit, written, piece_options, mode, log=True)
                values.append(json.dumps(cleaned) if cleaned else '')
            else:
                values.append('' if written[f] is None else written[f])
        if fields:
            conn.execute(f"UPDATE outfits SET {', '.join(fields)}, rev = rev + 1, updated_at = ? WHERE id = ?", (*values, now_iso(), outfit['id']))
        if card is not None and key_art.declared(card['category']):
            conn.commit()
            try:
                await self._fresh_key_art(conn, outfit['id'], rewrite=True)
            except JobRefused:
                raise
            except Exception as exc:
                logger.warning('key-art sheet not written for %s: %s', outfit['id'], str(exc)[:300])
        if payload.get('and_prompt'):
            conn.commit()
            self.enqueue(conn, 'writer', 'outfit_prompt', f"Prompt · {outfit['name'] or 'untitled'}", 'outfit', outfit['id'], _carry_writer(payload, {'and_render': payload.get('and_render', True), 'seed': payload.get('seed')}), card_id=outfit['card_id'], dedupe=False)

    async def _scene_direction(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (job['target_id'],))
        if scene is None:
            raise JobRefused('Scene not found')
        self._guard_rev(payload, scene, 'Scene')
        scene = await self._expand_brief(conn, scene, keep_place=payload.get('mode', 'fill_empty') != 'rewrite')
        rewrite = payload.get('mode', 'fill_empty') == 'rewrite'
        _rooms = rows(conn, 'SELECT * FROM locations WHERE scene_id = ? ORDER BY position', (scene['id'],))
        primary = next((r for r in _rooms if prompt_rules.location_is_authored(r)), _rooms[0] if _rooms else None)
        location_given = prompt_rules.location_is_authored(primary) and (not rewrite)
        context = {**_scene_attribute_inputs(conn, scene), 'brief': scene['brief'], 'genre': scene['category'], 'cast': remix_wardrobe(conn, scene['id']), **({'cast_worlds': _cast_worlds(conn, scene['id'])} if key_art.declared(scene['category']) else {}), 'intensity': scene['intensity'], 'style': scene['style'], 'aspect_ratio': scene['aspect_ratio'], 'target_count': scene['target_count'], 'rulebook': scene['rulebook'], **({'rungs': dealt} if (dealt := (_paced_climb(scene) or genres.deal_rungs(scene['category'], scene['intensity'], scene['target_count'], held_share=_held_share(scene)))) else {})}
        arc_leads = _brief_is_the_spine(scene)
        soul = '' if arc_leads else _cast_souls(conn, scene['id'])
        if soul:
            context['soul'] = soul
            context['soul_is'] = writer_prompts.SOUL_IS
        deck_hand = decks_service.director_hand(conn, scene, location_text=primary['description'] if primary else '', location_given=location_given, rewrite=rewrite, recent=_model_history(conn, scene, cards=False, shapes=False, decks=True)['decks'] if decks_service.on(scene) and decks_service.lead_deck(scene['category']) else None)
        if arc_leads and deck_hand.get('hand'):
            deck_hand = dict(deck_hand, hand=[])
        dealt = genres.deal_shapes(scene['category'], genres.deal_seed(scene['id'], scene['deal_salt']), recent=_model_history(conn, scene, cards=False)['shapes'] if genres.flow_shapes(scene['category']) else None, exclude=decks_service.excluded_shapes(scene['category']) if deck_hand['hand'] else ())
        if dealt:
            context['shapes'] = [{'key': s['key'], 'label': s['label'], 'rule': s['rule']} for s in dealt]
            context['shapes_is'] = writer_prompts.SHAPES_IS
        titles_taken = _titles_taken(conn, scene)
        if titles_taken:
            context['titles_taken'] = titles_taken
        if location_given:
            context['location'] = {'name': primary['name'] if prompt_rules.location_name_is_authored(primary['name']) else '', 'description': primary['description']}
            context['location_is'] = writer_prompts.LOCATION_IS
        last_written = _writer_setup(scene)
        authored_progression = '' if rewrite else _authored(scene['progression'], last_written.get('progression'))
        if authored_progression:
            context['progression'] = authored_progression
            context['progression_is'] = writer_prompts.PROGRESSION_IS
        if decks_service.active(conn, scene):
            context[genres.DECK_CONTEXT_KEY] = True
        if deck_hand['hand']:
            context[genres.DECK_HAND_KEY] = decks_service.hand_context(scene['category'], deck_hand['hand'])
            context[genres.DECK_DEALT_KEY] = [slot for slot in (decks_service.SITUATION, decks_service.LIGHT) if slot == decks_service.SITUATION or any((item.get('light') for item in deck_hand['hand']))]
        written = await self._write('scene_direction', context, writer=self._writer_for_scene(conn, scene['id']))
        title = str(written.get('title') or '').strip() or scene['title']
        if title.casefold() in {t.casefold() for t in titles_taken}:
            logger.info("scene_direction title %r on scene=%s repeats another set's title", title, scene['id'])
        proposed_progression = str(written.get('progression') or '').strip()
        if authored_progression and proposed_progression and (proposed_progression != authored_progression):
            logger.info('scene_direction kept the existing progression on scene=%s (the writer proposed a different one; clear the field to replace it)', scene['id'])
        mood = '' if rewrite else _authored(scene['direction'], last_written.get('direction'))
        proposed = str(written.get('direction') or '').strip()
        if mood and proposed and (proposed != mood):
            logger.info('scene_direction kept the existing mood on scene=%s (the writer proposed a different one; clear the field to replace it)', scene['id'])
        next_progression = authored_progression or proposed_progression
        next_mood = mood or proposed
        chosen = str(written.get('shape') or '').strip().lower()
        dealt_keys = {s['key'] for s in context.get('shapes') or []}
        if chosen and chosen not in dealt_keys:
            logger.info('scene_direction named shape %r on scene=%s, which was not in its hand %s — ignored', chosen, scene['id'], sorted(dealt_keys))
            chosen = ''
        if not chosen and dealt_keys:
            chosen = (context.get('shapes') or [{}])[0].get('key', '')
        emotion = str(written.get('emotion') or '').strip()
        if emotion.lower() in {'none', 'n/a', 'na', 'no', 'nothing', 'neutral', '-', 'empty', 'null'}:
            emotion = ''
        reach = _directed_reach(scene['category'], written.get('emotion_reach'), emotion, scene['brief'], authored_progression)
        if str(written.get('emotion_reach') or '').strip() and (not reach):
            logger.info('scene_direction reach %r refused on scene=%s: quote %r is not in the brief, or the setting has no rung for it', written.get('emotion_reach'), scene['id'], emotion)
        if key_art.declared(scene['category']):
            over_world = key_art._clause(written.get('world'))
            over_atmos = key_art._clause(written.get('atmosphere'))
            usable = over_world and over_atmos and (len(over_world.split()) <= key_art.SHEET_CAPS['world']) and (len(over_atmos.split()) <= key_art.SHEET_CAPS['atmosphere']) and (not key_art.removed_words(over_atmos))
            if usable:
                conn.execute('UPDATE scenes SET key_art = ? WHERE id = ?', (key_art.dump_sheet({'world': over_world, 'atmosphere': over_atmos}), scene['id']))
            elif rewrite and (not over_world):
                conn.execute("UPDATE scenes SET key_art = '{}' WHERE id = ?", (scene['id'],))
            elif over_world or over_atmos:
                logger.warning('scene_direction world override refused on %s: %r / %r', scene['id'], over_world, over_atmos)
        conn.execute('UPDATE scenes SET title = ?, direction = ?, progression = ?, shape = ?, emotional_register = ?, emotional_reach = ?, written_setup = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (title, next_mood, next_progression, chosen, emotion, reach, json.dumps({'progression': '' if authored_progression else next_progression, 'direction': '' if mood else next_mood}), now_iso(), scene['id']))
        name = str(written.get('location_name') or '').strip()
        description = str(written.get('location_description') or '').strip()
        final_description = description if primary is None and (name or description) else ''
        if primary is None:
            if name or description:
                conn.execute('INSERT INTO locations (id, scene_id, name, description, position) VALUES (?, ?, ?, ?, 0)', (new_id('loc'), scene['id'], name, description))
        else:
            keep_name = prompt_rules.location_name_is_authored(primary['name']) and (not rewrite)
            keep_description = bool((primary['description'] or '').strip()) and (not rewrite)
            if keep_name and name and (name != primary['name']):
                logger.info("scene_direction kept the operator's location name on scene=%s (the writer proposed %r; clear the field to replace it)", scene['id'], name)
            if rewrite and (name or description):
                next_name, next_description = (name, description)
            else:
                next_name = primary['name'] if keep_name else name or primary['name']
                next_description = primary['description'] if keep_description else description or primary['description']
            final_description = next_description
            if (next_name, next_description) != (primary['name'], primary['description']):
                conn.execute('UPDATE locations SET name = ?, description = ?, rev = rev + 1 WHERE id = ?', (next_name, next_description, primary['id']))
        if deck_hand['active']:
            deck_parts, deck_faults = decks_service.settle(scene['category'], deck_hand, written, shape=chosen, location_text=final_description)
            decks_service.write_deal(conn, scene['id'], deck_parts, deck_faults)
            if deck_faults:
                logger.info('scene_direction deck faults scene=%s: %s', scene['id'], ' | '.join(deck_faults))
            if deck_parts is not None and (not payload.get('and_produce')):
                decks_service.refreeze(conn, scene['id'])
        if payload.get('and_produce'):
            conn.commit()
            self._reset_set(conn, scene['id'], job['id'], keep_faults=True)
            fresh = one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene['id'],))
            self.enqueue(conn, 'writer', 'scene_plan', f"Plan {fresh['target_count']} beat(s) · {fresh['title']}", 'scene', scene['id'], {'produce': True}, dedupe=False)

    @staticmethod
    def cancel_scene_queue(conn: sqlite3.Connection, scene_id: str, image_ids: list[str] | None=None, except_job_id: str | None=None) -> dict[str, int]:
        if image_ids is None:
            image_ids = [r['id'] for r in rows(conn, 'SELECT id FROM images WHERE scene_id = ?', (scene_id,))]
        targets: list[tuple[str, str]] = [('scene', scene_id)]
        targets += [('image', image_id) for image_id in image_ids]
        doomed = "state IN ('queued', 'running') AND id IS NOT ?"
        cancelled: dict[str, int] = {}
        for start in range(0, len(targets), 400):
            chunk = targets[start:start + 400]
            marks = ','.join(('(?, ?)' for _ in chunk))
            flat = (except_job_id, *(value for pair in chunk for value in pair))
            for row in rows(conn, f'SELECT lane, COUNT(*) AS n FROM jobs WHERE {doomed} AND (target_type, target_id) IN ({marks}) GROUP BY lane', flat):
                cancelled[row['lane']] = cancelled.get(row['lane'], 0) + row['n']
            conn.execute(f'DELETE FROM jobs WHERE {doomed} AND (target_type, target_id) IN ({marks})', flat)
        conn.commit()
        return cancelled

    @staticmethod
    def _reset_set(conn: sqlite3.Connection, scene_id: str, except_job_id: str | None=None, keep_faults: bool=False) -> int:
        doomed = [r['id'] for r in rows(conn, "SELECT id FROM images WHERE scene_id = ? AND brief = ''", (scene_id,))]
        count = len(doomed)
        JobPools.cancel_scene_queue(conn, scene_id, doomed, except_job_id)
        conn.execute("DELETE FROM images WHERE scene_id = ? AND brief = ''", (scene_id,))
        kept = one(conn, 'SELECT deck_draws FROM scenes WHERE id = ?', (scene_id,))
        conn.execute("UPDATE scenes SET plan_faults = '', deal_salt = deal_salt + 1, deck_draws = ? WHERE id = ?", (keep_brief_record(kept['deck_draws'] if kept else '{}', (decks_service.replan_record if keep_faults else decks_service.deal_record)(kept['deck_draws'] if kept else '{}')), scene_id))
        for position, survivor in enumerate(rows(conn, 'SELECT id FROM images WHERE scene_id = ? ORDER BY position', (scene_id,))):
            conn.execute('UPDATE images SET position = ? WHERE id = ?', (position, survivor['id']))
        conn.commit()
        return count

    async def _location_description(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        location = one(conn, 'SELECT * FROM locations WHERE id = ?', (job['target_id'],))
        if location is None:
            raise JobRefused('Location not found')
        self._guard_rev(payload, location, 'Location')
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (location['scene_id'],))
        written = await self._write('location_description', {'genre': scene['category'] if scene else None, 'brief': location['name'], 'description': location['description'], 'shoot': {'title': scene['title'], 'brief': scene['brief'], 'style': scene['style'], 'direction': scene['direction']} if scene else None})
        conn.execute('UPDATE locations SET description = ?, rev = rev + 1 WHERE id = ?', (written['description'], location['id']))

    def _novel_writer(self):
        from ..config import optional
        from ..providers.local import LocalWriter
        model = optional('NOVELIST_MODEL', '').strip()
        if not model:
            raise JobRefused('NOVELIST_MODEL is not set in server/.env. A novelist set needs its writer named there (and routed in WRITER_ROUTE_MODELS); nothing was planned.')
        try:
            built = LocalWriter(model=model, timeout=float(optional('NOVELIST_TIMEOUT', '900')), max_tokens=int(optional('NOVELIST_MAX_TOKENS', '60000')), temperature=float(optional('NOVELIST_TEMPERATURE', '1.0')))
        except Exception as exc:
            raise JobRefused(f'The novelist {model!r} will not build: {exc}') from exc
        return owner_proxy(built, self.owner_loop)

    async def _novel_plan(self, conn: sqlite3.Connection, scene: dict, existing: list, missing: int, payload: dict) -> None:
        category = scene['category']
        cast = []
        for member in rows(conn, 'SELECT card_id, outfit_id FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene['id'],)):
            card = one(conn, 'SELECT * FROM cards WHERE id = ?', (member['card_id'],))
            if card is None:
                continue
            outfit = one(conn, 'SELECT * FROM outfits WHERE id = ? AND card_id = ?', (member['outfit_id'], card['id'])) if member['outfit_id'] else None
            cast.append({'who': ' '.join((p for p in (assembly._basic_identity_text(card), assembly._attribute_text(card, 'card')) if p)), 'arrives_wearing': ' '.join((p for p in (assembly._basic_outfit_text(outfit, category), assembly._attribute_text(outfit, 'outfit', category)) if p)) if outfit else ''})
        if not cast:
            raise JobRefused('A novelist set needs its cast before it is planned.')
        rungs = genres.ladder(category)['rungs']
        top = max(1, min(len(rungs), int(scene['intensity'] or 1)))
        shot_lead = str((genres.novelist(category) or {}).get('shot_lead') or '').strip()
        before = one(conn, 'SELECT reference FROM scene_novels WHERE scene_id = ? ORDER BY created_at DESC LIMIT 1', (scene['id'],))
        briefs = rows(conn, 'SELECT brief, worn FROM images WHERE scene_id = ? ORDER BY position', (scene['id'],))
        context = {'genre': category, 'operator_brief': scene['brief'] or '', 'cast': cast, 'scenes': missing, 'how_far_the_set_goes': str(rungs[top - 1].get('wardrobe') or ''), 'places': [{'name': loc['name'], 'description': loc['description']} for loc in rows(conn, 'SELECT name, description FROM locations WHERE scene_id = ? ORDER BY position', (scene['id'],))], **({'scenes_so_far': [{'scene': str(b['brief'] or '').split('\n\n' + shot_lead)[0] if shot_lead else str(b['brief'] or ''), 'wearing': str(b['worn'] or '')} for b in briefs]} if existing else {}), **({'your_reference': before['reference']} if before and before['reference'] else {})}
        from ..config import optional
        writer = self._novel_writer()
        model = optional('NOVELIST_MODEL', '').strip()
        conn.commit()
        answer = await self._write('scene_novel', context, writer=writer)
        scenes = []
        for entry in answer.get('scenes') or [] if isinstance(answer, dict) else []:
            text, worn, shot = (entry.get('scene'), entry.get('wearing'), entry.get('shot')) if isinstance(entry, dict) else (entry, '', '')
            if str(text or '').strip():
                scenes.append((str(text).strip(), str(worn or '').strip(), str(shot or '').strip()))
        texts = [t for t, _, _ in scenes]
        if not texts:
            raise JobRefused('The novelist answered no scenes; nothing was planned.')
        ts = now_iso()
        conn.execute('INSERT INTO scene_novels (id, scene_id, model, reference, title, intro, scenes, raw, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)', (new_id('nov'), scene['id'], model, str(answer.get('reference') or ''), str(answer.get('title') or ''), str(answer.get('intro') or ''), json.dumps([{'scene': t, 'wearing': w, 'shot': c} for t, w, c in scenes], ensure_ascii=False), json.dumps(answer, ensure_ascii=False), ts))
        if len(texts) != missing:
            note = f'novelist: asked for {missing} scene(s), answered {len(texts)}; {min(missing, len(texts))} planned'
            logger.info('scene_plan %s scene=%s', note, scene['id'])
            conn.execute("UPDATE scenes SET plan_faults = CASE WHEN plan_faults = '' THEN ? ELSE plan_faults || char(10) || ? END WHERE id = ?", (note, note, scene['id']))
        next_pos = max((e['position'] for e in existing)) + 1 if existing else 0
        inserted = []
        for i, (text, worn, shot) in enumerate(scenes[:missing]):
            image_id = new_id('img')
            brief = f'{text}\n\n{shot_lead} {shot}' if shot and shot_lead else text
            conn.execute("INSERT INTO images (id, scene_id, position, beat, camera, brief, freedom, worn, created_at, updated_at) VALUES (?, ?, ?, '', '', ?, 1, ?, ?, ?)", (image_id, scene['id'], next_pos + i, brief, worn, ts, ts))
            inserted.append((image_id, next_pos + i))
        conn.commit()
        if payload.get('produce'):
            for image_id, position in inserted:
                self.enqueue(conn, 'writer', 'image_write', f"IMG {position + 1:02d} · {scene['title']}", 'image', image_id, {'and_render': True})

    async def _scene_plan(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (job['target_id'],))
        if scene is None:
            raise JobRefused('Scene not found')
        existing = rows(conn, 'SELECT id, position, beat, camera, composure, rung, wearing, archetype FROM images WHERE scene_id = ? ORDER BY position', (scene['id'],))
        missing = scene['target_count'] - len(existing)
        if missing <= 0:
            if payload.get('produce'):
                raise JobRefused(f"Nothing to plan: this set asks for {scene['target_count']} frame(s) and already holds {len(existing)}. A shot with its own brief is kept through Regenerate. Raise the frame count, or remove a shot, and produce again.")
            return
        if genres.novelist(scene['category']) is not None:
            await self._novel_plan(conn, scene, existing, missing, payload)
            return
        wearer = _solo_wearer(conn, scene['id'])
        one_way = wearer is not None and genres.wearing_one_way(scene['category']) and (not _pace_comes_down(scene))
        beats_context = {**_scene_attribute_inputs(conn, scene), **({'key_art': True} if key_art.declared(scene['category']) else {}), 'brief': scene['brief'], 'genre': scene['category'], 'camera_viewpoints': genres.rulebook_viewpoints(scene['category'], scene['style']), 'camera_scales': genres.rulebook_scales(scene['category'], scene['style']), 'intensity': scene['intensity'], 'progression': scene['progression'], 'direction': scene['direction'], 'rulebook': scene['rulebook'], 'style': scene['style'], 'count': missing, 'existing_beats': [{'position': e['position'], 'beat': e['beat'], 'camera': e['camera'], 'composure': e['composure'], 'rung': e['rung'], **({'shot_type': e['archetype']} if e['archetype'] else {}), **({'wearing': _stored_picks(e['wearing'])} if wearer is not None else {})} for e in existing], 'cast': _planner_cast(conn, scene['id'], wearer), **_planner_headgear(conn, scene), 'locations': [{'name': loc['name'], 'description': loc['description']} for loc in rows(conn, 'SELECT name, description FROM locations WHERE scene_id = ? ORDER BY position', (scene['id'],))]}
        soul = '' if _brief_is_the_spine(scene) else _cast_souls(conn, scene['id'])
        if soul:
            beats_context['soul'] = soul
            beats_context['soul_is'] = writer_prompts.SOUL_IS
        shape = genres.flow_shape(scene['category'], scene['shape'] if 'shape' in scene.keys() else '')
        if shape:
            beats_context['shape'] = {'label': shape['label'], 'rule': shape['rule']}
            beats_context['shape_is'] = writer_prompts.SHAPE_IS
        directed_reach = _directed_reach(scene['category'], scene['emotional_reach'] if 'emotional_reach' in scene.keys() else '', scene['emotional_register'] if 'emotional_register' in scene.keys() else '', scene['brief'], _authored(scene['progression'], _writer_setup(scene).get('progression')))
        if directed_reach:
            beats_context['emotion'] = {'named_in_brief': scene['emotional_register'], 'reach': directed_reach}
        cover = genres.deal_archetypes(scene['category'], genres.deal_seed(scene['id'], scene['deal_salt']), scene['aspect_ratio'], count=missing, placed=[e['archetype'] for e in existing if e['archetype']], scales=beats_context.get('camera_scales') or None, recent=_model_history(conn, scene, shapes=False)['cards'] if genres.archetypes(scene['category']) else None)
        if cover:
            beats_context['must_cover'] = [{'key': a['key'], 'label': a['label'], 'scale': a['scale'], 'subject': a['subject'], 'direction': a['direction']} for a in cover]
            beats_context['must_cover_is'] = writer_prompts.MUST_COVER_IS
        rungs = genres.deal_rungs(scene['category'], scene['intensity'], missing, [e['rung'] or 0 for e in existing], held_share=_held_share(scene))
        paced_climb = _paced_climb(scene)
        if rungs and paced_climb:
            rungs = (paced_climb[len(existing):len(existing) + missing] + rungs[max(0, len(paced_climb) - len(existing)):])[:missing]
        if rungs:
            beats_context['rungs'] = rungs
        dealt_cards = _stored_frame_cards(scene)[len(existing):len(existing) + missing]
        if dealt_cards:
            beats_context['frame_cards'] = [{'frame': len(existing) + i + 1, **_frame_card_texts(scene['category'], f)} for i, f in enumerate(dealt_cards)]
            beats_context['frame_cards_are'] = _frame_card_note(scene['category'], 'scene_beats')
        beats_context.update(_pace_words(_deck_record(scene['deck_draws'])))
        retired = genres.retired_poses(scene['category'])
        if retired:
            beats_context['retired_poses'] = list(retired)
        if decks_service.active(conn, scene):
            beats_context[genres.DECK_CONTEXT_KEY] = True
        deal_faults: list[str] = []
        if decks_service.on(scene):
            standing_deal, deal_faults = decks_service.standing_record(conn, scene)
            if standing_deal:
                beats_context.update(decks_service.planner_context(scene['category'], standing_deal))
        card_spine = decks_service.situation_spine(beats_context.get('situation'))
        brief_spine = _brief_is_the_spine(scene)
        if brief_spine:
            beats_context['steps_lead'] = True
        if card_spine or brief_spine:
            cover = []
            beats_context.pop('must_cover', None)
            beats_context.pop('must_cover_is', None)
        written = await self._write('scene_beats', beats_context, writer=self._writer_for_scene(conn, scene['id']))

        def _plan_scales(beats: list) -> list[str]:
            return [_scale_of(str(b.get('camera') or ''), str(b.get('beat') or '')) for b in beats if isinstance(b, dict)]

        def _spine(beats: list) -> tuple[list[str], list[str]]:
            progression = card_spine or scene['progression']
            looked_up = _step_shortfall(progression, list(beats or [])[:missing], fresh=not existing)
            if looked_up is None:
                return (_progression_shortfall(progression, list(beats or [])[:missing]), [])
            return looked_up
        prior = [_scale_of(e['camera'] or '', e['beat'] or '') for e in existing]
        headless = genres.has_headless_crops(scene['category'])

        def _crop_faults(kept: list) -> list[str]:
            if not headless:
                return []
            out: list[str] = []
            for i, b in enumerate(kept):
                if not isinstance(b, dict):
                    continue
                camera = prompt_rules.clean_camera(str(b.get('camera') or ''))
                hits = prompt_rules.crop_word_hits(str(b.get('beat') or ''), camera)
                if not hits:
                    continue
                extent = camera.split('·')[-1].split(',')[0].strip() or camera
                named = '; '.join((f"the {zone} ({', '.join(words)})" if words else f'the {zone}' for zone, words in hits))
                out.append(f'beat {i + 1} ({extent}): names {named}; this crop cannot hold that, so write what it holds')
            return out
        mix_rule = genres.shot_mix(scene['category'])
        prior_cameras = [e['camera'] or '' for e in existing]
        prior_numbers = [int(e['position']) + 1 for e in existing]
        mix_lower = set(_LOWER_REAR) if genres.has_extended_framing(scene['category']) else set(_LOWER_REAR) - {'hips-to-upper-thigh'}

        def _mix_faults(kept: list) -> list[str]:
            if not mix_rule:
                return []
            return spec_check.shot_mix_faults(prior_cameras, [prompt_rules.clean_camera(str(b.get('camera') or '')) if isinstance(b, dict) else '' for b in kept], mix_rule, viewpoints=beats_context.get('camera_viewpoints'), scales=beats_context.get('camera_scales'), dealt=[str(a.get('scale') or '') for a in cover or []], lower_or_rear=mix_lower, prior_numbers=prior_numbers)
        one_way_pieces = assembly.outfit_pieces(*wearer) if one_way else []
        one_way_start = _last_declared_wearing(existing, wearer) if one_way else None

        def _return_faults(kept: list) -> list[str]:
            if not one_way or not any((isinstance(b, dict) and 'wearing' in b for b in kept)):
                return []
            answers = [_piece_numbers(b.get('wearing') if isinstance(b, dict) else None, len(one_way_pieces)) for b in kept]
            _, returns, left = _one_way_walk(one_way_start, answers)
            lines: list[str] = []
            for i, back in enumerate(returns):
                if not back:
                    continue
                clauses = [f'piece {n} ({one_way_pieces[n]}), which left her ' + (f'at beat {at + 1}' if at is not None else 'in an existing frame') for n, at in zip(back, left[i])]
                joined = clauses[0] if len(clauses) == 1 else ', '.join(clauses[:-1]) + ', and ' + clauses[-1]
                lines.append(f'beat {i + 1} puts back {joined}')
            return lines

        def _judge(beats: list) -> tuple[list[str], list[str], list[str], list[str], list[str], list[str]]:
            kept = list(beats or [])[:missing]
            off_deal = _dealt_rung_faults(kept, rungs, scene['intensity'])
            ladder = [] if card_spine or brief_spine else _ladder_shortfall(prior + _plan_scales(kept), beats_context.get('camera_scales'), genres.has_extended_framing(scene['category']))
            lost, steps = _spine(kept)
            shots = _shot_shortfall(cover, kept, scene['category'], scene['intensity'], held_share=_held_share(scene), paced=_pace_laid(scene))
            shots = [*off_deal, *shots]
            if len(kept) < missing:
                shots = [*shots, f'the shot list has {len(kept)} of the {missing} beats this pass asked for']
            return (ladder, lost, shots, steps, _crop_faults(kept), _mix_faults(kept))

        def _labelled(ladder: list[str], lost: list[str], shots: list[str], steps: list[str], crops: list[str]=(), mix: list[str]=()) -> list[str]:
            return list(ladder) + [f'progression step never landed: {d}' for d in lost] + list(shots) + list(steps) + list(crops) + list(mix)
        planned = written.get('beats') or []
        shortfall, dropped, short_shots, step_faults, crop_faults, mix_faults = _judge(planned)
        return_faults = _return_faults(list(planned)[:missing])
        gaze_faults = _beat_gaze_faults(list(planned)[:missing], scene['category'])
        faults: list[str] = []
        if shortfall or dropped or short_shots or step_faults or crop_faults or mix_faults or return_faults or gaze_faults:
            logger.info('scene_beats re-ask scene=%s ladder=%s dropped=%s steps=%s crop=%s mix=%s wearing=%s', scene['id'], ' | '.join(shortfall) if shortfall else '-', ' | '.join(dropped) if dropped else '-', ' | '.join(step_faults) if step_faults else '-', ' | '.join(crop_faults) if crop_faults else '-', ' | '.join(mix_faults) if mix_faults else '-', ' | '.join(return_faults) if return_faults else '-')
            retry = dict(beats_context)
            notes: list[str] = []
            if shortfall:
                retry['ladder_shortfall'] = shortfall
                notes.append('Your previous shot list did not work the scale ladder: ' + '; '.join(shortfall) + '. Fix the shortfall by changing the SCALE of the beats that repeat one — not by adding beats. A set shot at two distances reads as one moment repeated, however much the hands change.')
            if dropped:
                retry['progression_shortfall'] = dropped
                notes.append('Your beats dropped these progression steps: ' + '; '.join(dropped) + '. The progression is the spine of the set. Every step must be present as a shootable action, in order. Do not replace a two-person step with a solo wardrobe change.')
            if step_faults:
                retry['step_shortfall'] = step_faults
                notes.append('Your `step` numbers broke the progression: ' + '; '.join(step_faults) + '. Every beat returns the number of the step it shoots, and the steps run in order.')
            if short_shots:
                retry['shot_shortfall'] = short_shots
                notes.append('Your shot list broke rules it was given: ' + '; '.join(short_shots) + '. A required frame is a frame this set must contain, and it is shot at the distance it declares — an archetype at another distance is a different photograph. The rung climbs to the ceiling early and never goes back down.')
            if crop_faults:
                retry['crop_shortfall'] = crop_faults
                notes.append('Your beats name a part of her that their frame cannot hold: ' + '; '.join(crop_faults) + ". A crop shows only what its extent holds. Keep the beat's action and write it through what the crop contains - the hands, the cloth, the skin in frame.")
            if mix_faults:
                retry['shot_mix_shortfall'] = mix_faults
                repeats = [f for f in mix_faults if f.startswith(spec_check.MIX_REPEAT)]
                rears = [f for f in mix_faults if f.startswith(spec_check.MIX_REAR)]
                leans = [f for f in mix_faults if f.startswith((spec_check.MIX_DETAIL, spec_check.MIX_MEDIUM))]
                endings = [f for f in mix_faults if f.startswith(spec_check.MIX_CLOSING)]
                squares = [f for f in mix_faults if f.startswith(spec_check.MIX_FRONTAL)]
                closes = [f for f in mix_faults if f.startswith(spec_check.MIX_CLOSE)]
                flat = [str(x) for x in mix_rule.get('frontal_scales') or []]
                if endings:
                    notes.append('Your set ends away from her: ' + '; '.join(endings) + '. Give each beat named a VIEWPOINT from the front or three-quarter front and a SCALE of waist-up, three-quarter, full-length or environmental wide, so the set closes on her whole body turned to the camera. ' + (f"At {' or '.join(flat)}, that VIEWPOINT is three-quarter front. " if flat else '') + 'Keep its action and its step.')
                if squares:
                    notes.append('Your shot list squares the camera to her at a scale that renders flat: ' + '; '.join(squares) + '. Move each beat named to a VIEWPOINT of three-quarter front, three-quarter oblique or true profile. Keep its scale, its action and its step.')
                keep = 'Keep its action and its step, and keep its scale unless the scale ladder note above changes it.' if shortfall else 'Keep its scale, its action and its step.'
                if repeats:
                    notes.append('Your shot list repeats a picture: ' + '; '.join(repeats) + '. Change the VIEWPOINT of each beat named. ' + keep)
                if rears:
                    notes.append('Your shot list stays behind the subject too long: ' + '; '.join(rears) + '. Move each beat named to a VIEWPOINT from the front or the side. ' + keep)
                if closes:
                    notes.append('Your shot list keeps the camera away from her: ' + '; '.join(closes) + '. Bring enough beats closer to meet it: change the SCALE of beats whose `shot_type` is empty to a tight face, head-and-shoulders, hands-and-fabric, hips-to-upper-thigh or back detail, wherever the action reads closest. Keep its action and its step.')
                if leans:
                    notes.append('Your shot list leans on one distance: ' + '; '.join(leans) + '. Change the SCALE of a beat whose `shot_type` is empty, and keep its action and its step.')
            if return_faults:
                retry['wearing_shortfall'] = return_faults
                notes.append('Your `wearing` lists put a piece back on her after it had left: ' + '; '.join(return_faults) + ". Keep each piece off once it has left her: each beat's `wearing` holds only numbers the beat before it still holds, and its beat names only what is still on her or in her hand. Correct whichever list is wrong: keep the piece in every list from the beat it left her at through the beat that has it back, or take it off that later beat and every beat after it. Keep each beat's action, its scale and its step.")
            if gaze_faults:
                retry['gaze_shortfall'] = gaze_faults
                notes.append('Your `gaze` answers need correcting: ' + '; '.join(gaze_faults) + ". Return `gaze` on every beat as the system prompt describes, and keep each beat's action, its scale and its step.")
            retry['ladder_note'] = ' '.join(notes) + ' Rewrite ALL ' + str(missing) + ' beats. Keep every beat visually distinct from the existing ones and from each other.'
            faults = _labelled(shortfall, dropped, short_shots, step_faults, crop_faults, mix_faults)
            first_count = (len(faults) - len(mix_faults), len(mix_faults) + len(return_faults) + len(gaze_faults))
            try:
                second = await self._write('scene_beats', retry, writer=self._writer_for_scene(conn, scene['id']))
            except Exception as exc:
                logger.info('scene_beats re-ask failed, keeping the first shot list scene=%s err=%s', scene['id'], exc)
                second = {}
            if second.get('beats'):
                judged = _judge(second['beats'])
                still_faults = _labelled(*judged)
                second_returns = _return_faults(list(second['beats'])[:missing])
                second_gaze = _beat_gaze_faults(list(second['beats'])[:missing], scene['category'])
                second_count = (len(still_faults) - len(judged[5]), len(judged[5]) + len(second_returns) + len(second_gaze))
                shortened = len(list(second['beats'])[:missing]) < missing <= len(list(planned)[:missing])
                if not shortened and second_count <= first_count:
                    written, faults = (second, still_faults)
                    gaze_faults = second_gaze
                else:
                    logger.info('scene_beats kept the first shot list scene=%s: the re-ask has %d fault(s) against %d', scene['id'], len(still_faults), len(faults))
            faults = [*faults, *gaze_faults]
            if faults:
                logger.info('scene_beats STILL short after one pass, planning anyway scene=%s faults=%s', scene['id'], ' | '.join(faults))
        if one(conn, 'SELECT 1 FROM jobs WHERE id = ?', (job['id'],)) is None:
            logger.info('scene_plan cancelled mid-write, planning nothing scene=%s job=%s', scene['id'], job['id'])
            return
        if not existing:
            conn.execute('UPDATE scenes SET plan_faults = ? WHERE id = ?', ('\n'.join(faults), scene['id']))
        elif faults:
            joined_faults = '\n'.join(faults)
            conn.execute("UPDATE scenes SET plan_faults = CASE WHEN plan_faults = '' THEN ? ELSE plan_faults || char(10) || ? END WHERE id = ?", (joined_faults, joined_faults, scene['id']))
        next_pos = existing[-1]['position'] + 1 if existing else 0
        default_loc = assembly.planned_location(conn, scene['id'])
        ts = now_iso()
        inserted: list[tuple[str, int]] = []
        if isinstance(written.get('beats'), list):
            span = list(written['beats'])[:missing]
            dealt_now = _stored_frame_cards(scene)[len(existing):len(existing) + len(span)]
            if span and len(dealt_now) == len(span):
                written['beats'] = _lock_dealt_beats(scene['category'], span, dealt_now) + list(written['beats'])[missing:]
        planned_beats = written['beats'][:missing]
        earned = _earned_composures(planned_beats, scene['category'], scene['intensity'], [r['composure'] for r in rows(conn, 'SELECT composure FROM images WHERE scene_id = ? ORDER BY position', (scene['id'],))], reach=directed_reach, sources=(scene['brief'], _authored(scene['progression'], _writer_setup(scene).get('progression'))), named=str(scene['emotional_register'] or '') if 'emotional_register' in scene.keys() else '')
        bare_rule = genres.top_rung_bare(scene['category']) if wearer is not None else None
        bare = None
        if bare_rule is not None:
            phrases = assembly.outfit_pieces(*wearer)
            hit = frozenset((n for n, phrase in enumerate(phrases) if any((re.search(f'\\b{re.escape(w)}(e?s)?\\b', str(phrase).lower()) for w in bare_rule[1]))))
            bare = (bare_rule[0], hit) if hit else None
        span_cards = _stored_frame_cards(scene)[len(existing):len(existing) + len(planned_beats)]
        keep = (_top_hold_keep(scene['category'], span_cards, assembly.outfit_pieces(*wearer)) if wearer is not None else {}) or _top_hold_frames(scene['category'], span_cards)
        wearing, wardrobe_faults = _declared_wearing(wearer, planned_beats, existing, next_pos, one_way=one_way, bare=bare, intensity=scene['intensity'], keep=keep)
        dealt_frames: list[dict] = []
        decks_is_on = decks_service.on(scene)
        for i, beat in enumerate(planned_beats):
            image_id = new_id('img')
            rung_here = _declared_rung(beat, scene['intensity'])
            conn.execute('INSERT INTO images (id, scene_id, position, beat, camera, archetype, rung, composure, location_id, created_at, updated_at, wearing, head_off) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (image_id, scene['id'], next_pos + i, _beat_with_gaze(beat, scene['category']), prompt_rules.clean_camera(beat.get('camera', '')), str((genres.archetype(scene['category'], str(beat.get('shot_type') or '')) or {}).get('key', '')), rung_here, earned[i], default_loc['id'] if default_loc else None, ts, ts, wearing[i], 1 if beat.get('head_off') is True else 0))
            if decks_is_on:
                decks_service.freeze(conn, scene['id'], image_id)
            inserted.append((image_id, next_pos + i))
            dealt_frames.append({'id': image_id, 'position': next_pos + i, 'camera': prompt_rules.clean_camera(beat.get('camera', '')), 'composure': earned[i], 'rung': rung_here})
        stored_reach = str(scene['emotional_reach'] if 'emotional_reach' in scene.keys() else '').strip()
        if stored_reach and (not directed_reach):
            note = f"emotion not applied: the director read {stored_reach!r} from {scene['emotional_register']!r}, and those words are not in the brief as it reads now"
            logger.info('scene_plan %s scene=%s', note, scene['id'])
            conn.execute("UPDATE scenes SET plan_faults = CASE WHEN plan_faults = '' THEN ? ELSE plan_faults || char(10) || ? END WHERE id = ?", (note, note, scene['id']))
        if wardrobe_faults:
            logger.info('scene_plan wardrobe faults scene=%s: %s', scene['id'], ' | '.join(wardrobe_faults))
            joined = '\n'.join(wardrobe_faults)
            conn.execute("UPDATE scenes SET plan_faults = CASE WHEN plan_faults = '' THEN ? ELSE plan_faults || char(10) || ? END WHERE id = ?", (joined, joined, scene['id']))
        if decks_is_on:
            if decks_service.active(conn, scene):
                self._fold_deal_faults(conn, scene, deal_faults, fresh=not existing)
            self._deal_decks(conn, scene, dealt_frames, existing, ceiling=scene['intensity'])
        conn.execute('UPDATE scenes SET setup_hash = ? WHERE id = ?', (prompt_rules.scene_setup_hash(scene, rows(conn, 'SELECT card_id, outfit_id, position FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene['id'],)), default_loc and one(conn, 'SELECT * FROM locations WHERE id = ?', (default_loc['id'],))), scene['id']))
        if payload.get('produce') and inserted:
            conn.commit()
            if key_art.declared(scene['category']):
                for cast in rows(conn, 'SELECT outfit_id FROM scene_cast WHERE scene_id = ? AND outfit_id IS NOT NULL', (scene['id'],)):
                    await self._fresh_key_art(conn, cast['outfit_id'])
            for image_id, position in inserted:
                self.enqueue(conn, 'writer', 'image_write', f"IMG {position + 1:02d} · {scene['title']}", 'image', image_id, {'and_render': True})

    @staticmethod
    def _fold_deal_faults(conn: sqlite3.Connection, scene: dict, found: list[str], *, fresh: bool) -> None:
        reported = decks_service.scene_record(scene['deck_draws']).get(decks_service.DEAL_FAULTS) or [] if fresh else []
        lines = [f'decks: {f}' for f in [*reported, *found]]
        if not lines:
            return
        current = one(conn, 'SELECT plan_faults FROM scenes WHERE id = ?', (scene['id'],))
        have = set(str((current or {}).get('plan_faults') or '').split('\n'))
        fresh_lines = [line for n, line in enumerate(lines) if line not in have and line not in lines[:n]]
        if not fresh_lines:
            return
        joined = '\n'.join(fresh_lines)
        conn.execute("UPDATE scenes SET plan_faults = CASE WHEN plan_faults = '' THEN ? ELSE plan_faults || char(10) || ? END WHERE id = ?", (joined, joined, scene['id']))

    def _deal_decks(self, conn: sqlite3.Connection, scene: dict, frames: list[dict], existing: list, *, ceiling: object) -> None:
        cast = rows(conn, 'SELECT card_id FROM scene_cast WHERE scene_id = ?', (scene['id'],))
        total = len(existing) + len(frames)
        for frame in frames:
            if not frame['rung']:
                frame['rung'] = int(intensity.rung_for(frame['position'], total, scene['intensity'], scene['category'])['level'])
            frame['rung'] = min(int(frame['rung']), int(ceiling))
        taken = {entry['key'].strip().lower() for r in rows(conn, "SELECT deck_draws FROM images WHERE scene_id = ? AND deck_draws != '{}'", (scene['id'],)) for entry in [decks_service.draws(r['deck_draws']).get(decks_service.FACE)] if entry}
        recent = _model_history(conn, scene, cards=False, shapes=False, decks=True)['decks'].get(decks_service.FACE)
        draws, faults, record = decks_service.deal_faces(scene['category'], genres.deal_seed(scene['id'], scene['deal_salt']), frames, cast_count=len(cast), taken=taken, recent=recent)
        if not record:
            return
        for index, draw in draws.items():
            held = one(conn, 'SELECT deck_draws FROM images WHERE id = ?', (frames[index]['id'],))
            try:
                row = json.loads((held or {}).get('deck_draws') or '{}')
            except (TypeError, ValueError):
                row = {}
            row = row if isinstance(row, dict) else {}
            row[decks_service.FACE] = draw
            conn.execute('UPDATE images SET deck_draws = ? WHERE id = ?', (json.dumps(row, ensure_ascii=False), frames[index]['id']))
        try:
            kept = json.loads(scene['deck_draws'] or '{}') if existing else json.loads(keep_brief_record(scene['deck_draws'], decks_service.deal_record(scene['deck_draws'])))
        except (TypeError, ValueError):
            kept = {}
        if not isinstance(kept, dict):
            kept = {}
        slot = kept.get(decks_service.FACE)
        dealt = dict(slot.get('dealt') or {}) if isinstance(slot, dict) else {}
        dealt.update({frames[i]['id']: d['key'] for i, d in draws.items()})
        kept[decks_service.FACE] = {**record, 'dealt': dealt}
        old_faults = [f for f in kept.get('_faults') or [] if isinstance(f, str)]
        kept['_faults'] = old_faults + [f for f in faults if f not in old_faults]
        conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (json.dumps(kept, ensure_ascii=False), scene['id']))
        if faults:
            logger.info('scene_plan deck faults scene=%s: %s', scene['id'], ' | '.join(faults))
            if not existing:
                joined = '\n'.join((f'decks: {f}' for f in faults))
                conn.execute("UPDATE scenes SET plan_faults = CASE WHEN plan_faults = '' THEN ? ELSE plan_faults || char(10) || ? END WHERE id = ?", (joined, joined, scene['id']))

    async def _image_remix(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (job['target_id'],))
        if image is None:
            raise JobRefused('Image not found')
        ok, msg = age_gate.check_image_cast(conn, image)
        if not ok:
            raise JobRefused(f'Held — {msg}')
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
        if scene is None:
            raise JobRefused('Scene not found')
        source_beat = (image['beat'] or '').strip()
        if not source_beat:
            self._chain_remix_write(conn, image, scene, payload)
            return
        location = None
        if image['location_id']:
            location = one(conn, 'SELECT * FROM locations WHERE id = ?', (image['location_id'],))
        if location is None:
            location = one(conn, 'SELECT * FROM locations WHERE scene_id = ? ORDER BY position LIMIT 1', (scene['id'],))
        context = {'genre': scene['category'], 'source_beat': source_beat, 'source_cast_names': [m['card_name'] for m in _cast_brief(conn, payload.get('source_scene_id') or '')], 'cast': remix_wardrobe(conn, scene['id']), 'location': {'name': location['name'] if location is not None else '', 'description': location['description'] if location is not None else ''}, 'camera': image['camera'] or '', 'style': scene['style'] or ''}
        written = await self._write('beat_remix', context, writer=self._writer_for_scene(conn, image['scene_id']))
        beat = str(written.get('beat') or '').strip()
        if not beat:
            raise JobRefused("The remix writer returned no beat. The shot still carries the beat it was remixed from, which names the other set's cast and wardrobe — retry, or edit it by hand before writing this frame.")
        conn.execute('UPDATE images SET beat = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (beat, now_iso(), image['id']))
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (image['id'],))
        assert image is not None
        self._chain_remix_write(conn, image, scene, payload)

    def _chain_remix_write(self, conn: sqlite3.Connection, image: dict, scene: dict, payload: dict) -> None:
        conn.commit()
        forward: dict = {'and_render': bool(payload.get('and_render', True)), 'base_rev': image['rev']}
        if payload.get('recast'):
            forward['recast'] = True
        if payload.get('note'):
            forward['note'] = payload['note']
        self.enqueue(conn, 'writer', 'image_write', f"IMG {image['position'] + 1:02d} · {scene['title']} — remix", 'image', image['id'], forward, dedupe=False)

    async def _image_write(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (job['target_id'],))
        if image is None:
            raise JobRefused('Image not found')
        ok, msg = age_gate.check_image_cast(conn, image)
        if not ok:
            raise JobRefused(f'Held — {msg}')
        self._guard_rev(payload, image, 'Image')
        for cast_card_id in age_gate.image_cast_card_ids(conn, image):
            await self._fresh_wearer(conn, cast_card_id, f"Frame {image['id']}")
        scene_row = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
        if scene_row is not None:
            member = assembly.key_art_member(conn, scene_row, image)
            if member is not None:
                await self._fresh_key_art(conn, member['outfit']['id'])
        context = image_writer_context(conn, image)
        assembled = context['assembled']
        if payload.get('recast'):
            context['recast'] = True
        keyed = isinstance(context.get('key_art'), dict)
        written: dict = {}
        if keyed:
            try:
                written = await self._write('key_art_frame', context, writer=self._writer_for_scene(conn, image['scene_id']))
            except Exception as exc:
                logger.warning('key-art frame %s fell back to image_prompt: %s', image['id'], str(exc)[:300])
                written = {}
            if not str(written.get('prompt') or '').strip():
                context.pop('key_art', None)
                context.pop('used_hold_kinds', None)
                keyed = False
        if not keyed:
            written = await self._write('image_prompt', context, writer=self._writer_for_scene(conn, image['scene_id']))
        written['negative_prompt'] = prompt_rules.merge_negative_guards(written.get('negative_prompt', ''), len(context['subjects']))
        stripped, hw_notes = prompt_rules.strip_hardware_for_crop(written.get('prompt') or '', camera=image.get('camera') or '', genre=str(context.get('genre') or ''))
        if hw_notes:
            logger.info('image_write hardware strip image=%s: %s', image['id'], '; '.join(hw_notes))
            written['prompt'] = stripped
        if genres.has_headless_crops(context.get('genre')):
            headless_text, head_notes = prompt_rules.strip_head_on_headless(written.get('prompt') or '', image.get('camera') or '')
            if head_notes:
                logger.info('image_write head strip image=%s: %s', image['id'], '; '.join(head_notes))
                written['prompt'] = headless_text
        restored, id_notes = (written.get('prompt') or '', []) if keyed else prompt_rules.restore_identity_contract(written.get('prompt') or '', camera=image.get('camera') or '', subjects=context.get('subjects') or [])
        if id_notes:
            logger.info('image_write identity restore image=%s: %s', image['id'], '; '.join(id_notes))
            written['prompt'] = restored
        if not keyed and scene_row is not None:
            locked_prompt, expr_note = _lock_expression_prompt(written.get('prompt') or '', dict(scene_row), int(image.get('position') or 0))
            if expr_note:
                logger.info('image_write expression lock image=%s: %s', image['id'], expr_note)
                written['prompt'] = locked_prompt
        if not keyed:
            face_render, face_noun = assembly.dealt_face_for(conn, image, context.get('layers'))
            sole = (context.get('subjects') or [None])[0] if len(context.get('subjects') or []) == 1 else None
            if face_render and sole is not None:
                spliced, face_notes = prompt_rules.restore_expression(written.get('prompt') or '', render=face_render, possessive=prompt_rules.pronoun_forms(face_noun or str(context.get('subject_noun') or ''), context.get('genre'))[1], name=str(sole.get('name') or ''), age=sole.get('age'))
                if face_notes:
                    logger.info('image_write expression restore image=%s: %s', image['id'], '; '.join(face_notes))
                written['prompt'] = spliced
        if not keyed and len(context.get('subjects') or []) == 1:
            restored_bare = _restore_bare_statement(written.get('prompt') or '', context.get('layers') or [], str(context.get('genre') or ''), (context.get('subjects') or [{}])[0])
            if restored_bare != (written.get('prompt') or ''):
                logger.info('image_write wardrobe restore image=%s', image['id'])
                written['prompt'] = restored_bare
        if not keyed and len(context.get('subjects') or []) == 1 and (scene_row is not None):
            members = assembly._cast_members(conn, scene_row, image)
            if len(members) == 1:
                restored_acc = _restore_accessories(written.get('prompt') or '', context.get('layers') or [], members[0].get('outfit'), str(context.get('genre') or ''), (context.get('subjects') or [{}])[0])
                if restored_acc != (written.get('prompt') or ''):
                    logger.info('image_write accessories restore image=%s', image['id'])
                    written['prompt'] = restored_acc
        if scene_row is not None:
            looked = _restore_style_look(written.get('prompt') or '', str(context.get('genre') or ''), scene_row['style'])
            if looked != (written.get('prompt') or ''):
                logger.info('image_write style look restore image=%s', image['id'])
                written['prompt'] = looked
        log_framing_faults(written.get('prompt', ''), image['id'], 'image_write')
        ts = now_iso()
        if image['prompt']:
            conn.execute("INSERT INTO prompt_history (id, image_id, prompt, negative_prompt, actions, source, created_at) VALUES (?, ?, ?, ?, ?, 'writer', ?)", (new_id('ph'), image['id'], image['prompt'], image['negative_prompt'], _row_actions(image), ts))
        conn.execute('UPDATE images SET prompt = ?, negative_prompt = ?, prompt_hash = ?, actions = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (written['prompt'], written['negative_prompt'], prompt_rules.image_hash(assembled), declared_actions_json(written.get('actions')), ts, image['id']))
        note = str(payload.get('note') or '')
        if not note and payload.get('keep_note'):
            note = revise_notes.kept_note_for(conn, image['id'])
        if note:
            scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
            conn.commit()
            self.enqueue(conn, 'writer', 'image_revise', f"IMG {image['position'] + 1:02d} · {(scene['title'] if scene else '')} — note", 'image', image['id'], {'note': note, 'and_render': bool(payload.get('and_render')), 'base_rev': image['rev'] + 1}, dedupe=False)
        elif payload.get('and_render'):
            scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
            conn.commit()
            await self.aenqueue(conn, 'render', 'image_render', f"IMG {image['position'] + 1:02d} · {(scene['title'] if scene else '')}", 'image', image['id'], {}, dedupe=False)

    async def _image_revise(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (job['target_id'],))
        if image is None:
            raise JobRefused('Image not found')
        ok, msg = age_gate.check_image_cast(conn, image)
        if not ok:
            raise JobRefused(f'Held — {msg}')
        if not (image['prompt'] or '').strip():
            raise JobRefused('There is no prompt to revise — write one first.')
        note = (payload.get('note') or '').strip()
        if not note:
            raise JobRefused('A revision needs a note saying what to change.')
        self._guard_rev(payload, image, 'Image')
        named = self._named_render(conn, image, payload)
        source = ((named or {}).get('prompt_snapshot') or '').strip()
        base_render = named or self._newest_render(conn, image)
        subjects = _subjects(conn, image)
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
        context = {'prompt': source or image['prompt'], 'note': note, 'genre': scene['category'] if scene else None}
        worn = prompt_rules.worn_brief_for(scene['category'] if scene is not None else '', scene['brief'] if scene is not None else '')
        if worn:
            context[genres.WORN_BRIEF_KEY] = worn
            context['camera'] = image.get('camera') or ''
        face_sentence = prompt_rules.directed_face_sentence(scene['category'] if scene is not None else '', image['composure'] if image is not None and 'composure' in image.keys() else '', scene['brief'] if scene is not None else '', image.get('camera') or '')
        dealt_render = ''
        if image is not None and scene is not None and face_sentence:
            dealt_render = assembly.dealt_face_for(conn, image)[0]
        if face_sentence and (not dealt_render):
            context[genres.DIRECTED_FACE_KEY] = face_sentence
        written = await self._write('image_revise', context)
        _unused, hw_report = prompt_rules.strip_hardware_for_crop(written.get('prompt') or '', camera=image.get('camera') or '', genre=str(scene['category'] if scene else ''))
        if hw_report:
            logger.warning('image_revise %s: %s (reported; the revision stands)', image['id'], '; '.join(hw_report))
        written['negative_prompt'] = prompt_rules.merge_negative_guards(image['negative_prompt'] or '', len(subjects))
        if not (written.get('prompt') or '').strip():
            raise JobRefused('The writer returned an empty revision.')
        log_framing_faults(written.get('prompt', ''), image['id'], 'image_revise')
        _lost = _locks_dropped_by_revision(conn, scene, image, str(context.get('prompt') or ''), str(written.get('prompt') or ''))
        if _lost:
            logger.warning('image_revise on %s dropped key-art locks the note may not have named: %s', image['id'], _lost)
        if written['prompt'].strip() == context['prompt'].strip():
            logger.warning('image_revise: writer returned the prompt unchanged for %s — re-asking once with the refusal attached', image['id'])
            written = await self._write('image_revise', {**context, 'note': f'{note}\n\nYOU RETURNED THE TEXT BYTE FOR BYTE UNCHANGED. That is not an available answer. The note above is not optional and it is not already satisfied — whatever the text claims did not survive the render. Apply it now: name the physical detail that was missing, and change the words that carry it.'})
            written['negative_prompt'] = prompt_rules.merge_negative_guards(image['negative_prompt'] or '', len(subjects))
            if not (written.get('prompt') or '').strip():
                raise JobRefused('The writer returned an empty revision.')
        if written['prompt'].strip() == context['prompt'].strip():
            raise JobRefused('The writer would not move this prompt, twice — asked once plainly and once with the refusal quoted back at it. Your note is saved. Try naming the physical thing you want different (what it looks like, not what to fix).')
        ts = now_iso()
        history_id = new_id('ph')
        conn.execute("INSERT INTO prompt_history (id, image_id, prompt, negative_prompt, actions, source, created_at) VALUES (?, ?, ?, ?, ?, 'writer', ?)", (history_id, image['id'], image['prompt'], image['negative_prompt'], _row_actions(image), ts))
        deciding = bool(named and payload.get('and_render'))
        conn.execute('UPDATE images SET prompt = ?, negative_prompt = ?, actions = ?, pending_note = ?, pending_note_render = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (written['prompt'], written['negative_prompt'], merged_actions_json(written, image['actions'] if 'actions' in image.keys() else '[]'), history_id if deciding else '', (named or {}).get('id', '') if deciding else '', ts, image['id']))
        if payload.get('and_render'):
            conn.commit()
            seed = payload.get('seed')
            if seed is None:
                seed = (base_render or {}).get('seed')
            await self.aenqueue(conn, 'render', 'image_render', f"IMG {image['position'] + 1:02d} · {(scene['title'] if scene else '')}", 'image', image['id'], {'seed': seed, 'recipe_id': payload.get('recipe_id')}, dedupe=False)

    @staticmethod
    def _named_render(conn: sqlite3.Connection, image: dict, payload: dict) -> dict | None:
        render_id = str(payload.get('render_id') or '').strip()
        if not render_id:
            return None
        row = one(conn, "SELECT * FROM renders WHERE id = ? AND subject_type = 'image' AND subject_id = ?", (render_id, image['id']))
        return dict(row) if row is not None else None

    @staticmethod
    def _newest_render(conn: sqlite3.Connection, image: dict) -> dict | None:
        row = one(conn, "SELECT * FROM renders WHERE subject_type = 'image' AND subject_id = ? ORDER BY revision DESC LIMIT 1", (image['id'],))
        return dict(row) if row is not None else None
    MOTION_CAMERA = 'CAMERA — ALREADY WRITTEN, BY THE CODE THAT ASSEMBLES THIS CLIP. The shot is on a locked-off camera holding one framing for its whole length, and that sentence is already in the text your motion is dropped into. Treat the camera item on your list as answered, and spend every word you have on what SHE does: this is the motion of a body inside a frame that stays still.'


    async def _render_common(self, conn: sqlite3.Connection, subject_type: str, subject_id: str, prompt: str, negative: str, recipe: dict, seed: int | None, *, spec: dict | None=None, job_id: str | None=None) -> None:
        from . import render_publication
        if conn.in_transaction:
            raise JobRefused('Rendering requires a committed database boundary.')
        if spec:
            render_specs.validate_request(spec)
            prompt, negative, seed = (spec['stored_prompt'], spec['negative'], spec['seed'])
            recipe = dict(spec['render_recipe'])
        seed = seed if seed is not None else int.from_bytes(secrets.token_bytes(3), 'big')
        sent = prompt_rules.with_wide_frame(prompt, recipe.get('aspect_ratio'))
        engine = _frozen_engine(spec) if spec else engines.engine_for_recipe(recipe.get('recipe_id'))
        async with engines.engine_slot(self.engines, engine):
            result, execution = await render_specs.render(self.renderer, sent, negative, recipe, seed, spec, operation_id=job_id)
        recipe = {**recipe, 'execution': execution}
        recipe_json = json.dumps(recipe)
        render_id = new_id('ren')
        filename = render_publication.stage(render_dir(), f'{subject_type}_{subject_id}_{render_id}_{seed}', result)
        conn.execute('BEGIN IMMEDIATE')
        if job_id:
            current_job = one(conn, 'SELECT state FROM jobs WHERE id=?', (job_id,))
            if not current_job or current_job['state'] != 'running':
                conn.rollback()
                (render_dir() / filename).unlink(missing_ok=True)
                return
        current = one(conn, 'SELECT MAX(revision) AS m FROM renders WHERE subject_type = ? AND subject_id = ?', (subject_type, subject_id))
        revision = ((current or {}).get('m') or 0) + 1
        conn.execute('INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, composed_prompt, negative_snapshot, provider, recipe, seed, width, height, file_path, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (render_id, subject_type, subject_id, revision, prompt, getattr(result, 'composed_prompt', '') or (sent if sent != prompt else ''), negative, result.provider, recipe_json, result.seed, result.width, result.height, f'renders/{filename}', now_iso()))
        render_publication.finish_job(conn, {'id': job_id})

    @staticmethod
    def _recipe(payload: dict, base: dict) -> dict:
        out = dict(base)
        for key in ('recipe_id', 'comfy_recipe_id'):
            value = (payload.get(key) or '').strip()
            if value:
                out[key] = value
        return out

    async def _lab_render(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        from . import lab, render_publication
        row = one(conn, 'SELECT * FROM lab_renders WHERE id = ?', (job['target_id'],))
        if row is None:
            raise JobRefused('Lab render not found')
        run = one(conn, 'SELECT * FROM lab_runs WHERE id = ?', (row['run_id'],))
        if run is None:
            raise JobRefused('Lab run not found')
        if run['source_type'] in ('card', 'outfit'):
            from .workshop import _subject_row
            subject = _subject_row(conn, run['source_type'], run['source_id'])
            ok, msg = (age_gate.check_card(conn, subject['card_id'])[:2] if subject
                       else (False, f"This {run['source_type']} is gone."))
        else:
            image = one(conn, 'SELECT * FROM images WHERE id = ?', (run['source_id'],))
            typed = None if image else one(conn, 'SELECT * FROM workshop_prompts WHERE id = ?', (run['source_id'],))
            if image:
                ok, msg = age_gate.check_image_cast(conn, image)
            elif typed:
                from .workshop import _prompt_row_refusal
                why = _prompt_row_refusal(conn, typed)
                ok, msg = (why is None, why or '')
            else:
                ok, msg = (False, 'This shot is gone.')
        if not ok:
            if render_publication.begin(conn, job, 'lab_renders', row['id'], ('queued', 'running', 'error')):
                lab.mark(conn, row['id'], 'error', error=f'Held — {msg}'[:500])
            raise JobRefused(f'Held — {msg}')
        if not render_publication.begin(conn, job, 'lab_renders', row['id'], ('queued', 'running', 'error')):
            return
        lab.mark(conn, row['id'], 'running')
        spec = payload.get('render_spec')
        engine = _frozen_engine(spec) if spec else engines.engine_for_recipe(row['recipe_id'])
        try:
            async with engines.engine_slot(self.engines, engine):
                result, execution = await render_specs.render(self.renderer, run['prompt'], run['negative_prompt'], {'recipe_id': row['recipe_id'], 'aspect_ratio': run['aspect_ratio']}, run['seed'], spec, operation_id=job['id'])
        except Exception as exc:
            if not render_publication.begin(conn, job, 'lab_renders', row['id'], ('running',)):
                return
            lab.mark(conn, row['id'], 'error', error=f'{type(exc).__name__}: {exc}'[:500])
            raise
        filename = render_publication.stage(render_dir() / 'lab', f"{run['id']}_{row['id']}", result)
        if not render_publication.begin(conn, job, 'lab_renders', row['id'], ('running',)):
            (render_dir() / 'lab' / filename).unlink(missing_ok=True)
            return
        conn.execute('UPDATE lab_renders SET execution=? WHERE id=?', (json.dumps(execution), row['id']))
        render_publication.finish_job(conn, job)
        lab.mark(conn, row['id'], 'done', provider=result.provider, seed=result.seed, width=result.width, height=result.height, file_path=f'renders/lab/{filename}', error=None)




    async def _image_render(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (job['target_id'],))
        if image is None:
            raise JobRefused('Image not found')
        ok, msg = age_gate.check_image_cast(conn, image)
        if not ok:
            raise JobRefused(f'Held — {msg}')
        if not image['prompt'].strip():
            raise JobRefused('Rendering is disabled until a final prompt exists.')
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
        base = {'style': scene['style'] if scene else '', 'aspect_ratio': scene['aspect_ratio'] if scene else '3:4', 'intensity': scene['intensity'] if scene else 2}
        inherited = (scene['recipe_id'] if scene else '') or assembly.cast_recipe_id(conn, image['id'])
        if inherited:
            base['recipe_id'] = inherited
        recipe = self._recipe(payload, base)
        await self._render_common(conn, 'image', image['id'], image['prompt'], image['negative_prompt'], recipe, payload.get('seed'), spec=payload.get('render_spec'), job_id=job.get('id'))

    async def _plate_write(self, conn: sqlite3.Connection, kind: str, table: str, subject_type: str, subject: dict, layer_list: list[dict], source_hash: str, subjects: list[dict], category: str, extra: dict | None=None, garments: list[str] | None=None) -> None:
        assembled = assembly.flatten(layer_list)
        written = await self._write(kind, {'layers': [{'label': l['label'], 'source': l['source'], 'text': l['text']} for l in layer_list], 'assembled': assembled, 'negative_prompt': subject['negative_prompt'], 'default_negative': assembly.DEFAULT_NEGATIVE, 'subjects': subjects, **_subject_noun_context(category, subjects), **(extra or {}), **({genres.PLATE_GARMENTS_KEY: list(garments)} if garments else {}), **({'prompt_variant': _PROMPT_VARIANT.get()} if _PROMPT_VARIANT.get() else {})})
        ts = now_iso()
        if subject['prompt']:
            conn.execute("INSERT INTO plate_prompt_history (id, subject_type, subject_id, prompt, negative_prompt, source, created_at) VALUES (?, ?, ?, ?, ?, 'writer', ?)", (new_id('pph'), subject_type, subject['id'], subject['prompt'], subject['negative_prompt'], ts))
        negative = prompt_rules.merge_negative_guards(written['negative_prompt'] or (assembly.DEFAULT_NEGATIVE if kind in ('card_prompt', 'outfit_prompt') else ''), len(subjects) or 1)
        prompt = written['prompt']
        if kind == 'card_prompt' and len(subjects) == 1 and str(prompt or '').strip():
            prompt, given_notes = prompt_rules.restore_given_sentence(prompt, str(subjects[0].get('fixed_subject') or ''))
            if given_notes:
                logger.info('Portrait %s: %s', subject['id'], '; '.join(given_notes))
            prompt = _with_portrait_attribute_lines(prompt, dict(subject), category)
        if not str(prompt or '').strip():
            raise JobRefused('The writer returned an empty prompt. Nothing was written — the previous prompt is untouched. Run it again.')
        if kind == 'outfit_prompt' and (extra or {}).get('key_art'):
            anchor = {k: str(written.get(k) or '') for k in ('hold_kind', 'hold', 'wind', 'place', 'light_source', 'light_trace')}
            conn.execute("UPDATE outfits SET key_art = json_set(key_art, '$.anchor', json(?)) WHERE id = ? AND key_art != '{}'", (json.dumps(anchor, ensure_ascii=False), subject['id']))
        elif kind == 'outfit_prompt':
            if garments:
                absent = prompt_rules.missing_garment_entries(prompt_rules.strip_plate_restore(prompt), garments)
                if absent:
                    logger.warning("Plate %s: the writer's answer lacks %s of fixed_garments; restored in code", subject['id'], absent)
            prompt, plate_hw = prompt_rules.strip_hardware_for_crop(prompt, camera=str(written.get('scale') or ''), genre=category)
            if plate_hw:
                logger.info('Plate %s hardware strip: %s', subject['id'], '; '.join(plate_hw))
            prompt = prompt_rules.finish_outfit_plate(prompt, subject['color'] or '', subject['material'] or '', subject['pieces'] if 'pieces' in subject.keys() else '', outfit=subject, scale=str(written.get('scale') or ''), genre=category, noun=str((subjects[0] if len(subjects) == 1 else {}).get('subject_noun') or ''), copies_garments=bool(garments), garments=tuple(garments or ()))
        if table == 'cards':
            conn.execute('UPDATE cards SET prompt = ?, negative_prompt = ?, prompt_hash = ?, prompt_fields_hash = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (prompt, negative, source_hash, prompt_rules.card_fields_hash(subject), ts, subject['id']))
        else:
            conn.execute(f'UPDATE {table} SET prompt = ?, negative_prompt = ?, prompt_hash = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (prompt, negative, source_hash, ts, subject['id']))

    async def _card_prompt(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        ok, msg, card = age_gate.check_card(conn, job['target_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        self._guard_rev(payload, card, 'Card')
        variant = _PROMPT_VARIANT.set(str(payload.get('prompt_variant') or ''))
        try:
            await self._card_plate_write(conn, card)
        finally:
            _PROMPT_VARIANT.reset(variant)
        specs: list[dict] = []
        if payload.get('and_render'):
            specs.append({'lane': 'render', 'kind': 'portrait_render', 'label': f'Portrait · {job_subject(card)}', 'target_type': 'card', 'target_id': card['id'], 'payload': {'seed': payload.get('seed')}, 'card_id': card['id'], 'dedupe': False})
        if payload.get('and_looks'):
            specs.append({'lane': 'writer', 'kind': 'card_looks', 'label': f'Looks · {job_subject(card)}', 'target_type': 'card', 'target_id': card['id'], 'payload': _carry_writer(payload, {'and_render': payload.get('and_render', True), 'seed': payload.get('seed')}), 'card_id': card['id'], 'dedupe': False})
        if specs:
            conn.commit()
            await self.aenqueue_many(conn, specs)

    async def _keep_brief(self, scene: dict, typed: str, draft: str) -> str:
        if not str(typed or '').strip() or not str(draft or '').strip():
            return draft
        body = str((genres._require(scene['category']).get('prompts') or {}).get('brief_keep') or '')
        if not body.strip():
            return draft
        try:
            written = await self._write('brief_keep', {'genre': scene['category'], 'operator': typed, 'draft': draft})
        except Exception as exc:
            logger.warning('brief_keep on %s failed (%s); the draft stands', scene['id'], str(exc)[:300])
            return draft
        if not isinstance(written, dict):
            logger.warning('brief_keep on %s answered %s; the draft stands', scene['id'], type(written).__name__)
            return draft
        kept = written.get('kept')
        if kept is True:
            return draft
        if kept is False:
            revised = str(written.get('brief') or '').strip()
            if revised:
                logger.info('brief_keep rewrote the arc on %s', scene['id'])
                return revised
        logger.warning('brief_keep on %s answered kept=%r; the draft stands', scene['id'], kept)
        return draft

    async def _expand_brief(self, conn: sqlite3.Connection, scene: dict, keep_place: bool=True) -> dict:
        decl = genres.brief_expand(scene['category'])
        if decl is None:
            return scene
        typed = scene['brief'] or ''
        stored = _deck_record(scene['deck_draws'])
        prior = stored.get('brief') if isinstance(stored.get('brief'), dict) else {}
        if typed.strip() and prior.get('out_sha') == _short_sha(typed):
            return scene
        named: dict[str, str] = {}
        paced: dict | None = None
        states = [str(w) for w in decl.get('wearing') or []]
        if typed.strip() and str((genres._require(scene['category']).get('prompts') or {}).get('brief_parts') or '').strip():
            conn.commit()
            ask = {'genre': scene['category'], 'operator_brief': typed, 'parts': sorted(decl.get('deal') or {})}
            if decl.get('pace') and states:
                ask['dress_states'] = {str(i + 1): w for i, w in enumerate(states)}
            asked = await self._write('brief_parts', ask)
            got = asked.get('named') if isinstance(asked, dict) else None
            if isinstance(got, dict):
                named = {k: v.strip() for k, v in got.items() if k in (decl.get('deal') or {}) and isinstance(v, str) and v.strip()}
            if decl.get('pace') and states and isinstance(asked, dict):
                paced = _read_pace(asked.get('pace'), len(states))
        place = str(decl.get('place') or '')
        if keep_place and place in (decl.get('deal') or {}):
            room = _chosen_room(conn, scene['id'])
            if room:
                named[place] = room
        hand = _deal_brief_hand(conn, scene, decl, skip=frozenset(named))
        pending = _deck_record(one(conn, 'SELECT deck_draws FROM scenes WHERE id = ?', (scene['id'],))['deck_draws'])
        chosen = str(prior.get('chosen_signature') or '')
        carry = {'chosen_signature': chosen} if chosen else {}
        pending['brief'] = {'operator': typed, 'named': named, 'dealt': hand, 'out_sha': None, **carry}
        conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (json.dumps(pending, ensure_ascii=False), scene['id']))
        conn.commit()
        rungs = genres.ladder(scene['category'])['rungs']
        top = max(1, min(len(rungs), int(scene['intensity'] or 1)))
        wear = [str(w) for w in decl.get('wearing') or []] or [str(r.get('wardrobe') or '') for r in rungs]
        signature = _deal_signature(conn, scene, decl)
        climb = genres.deal_rungs(scene['category'], top, int(scene['target_count'] or 0), held_share=signature['held'] if signature else None)
        if paced and climb:
            laid = not (paced['from'] == 1 and min(paced['to'], top) == top)
            if laid:
                climb = _lay_pace(paced['from'], paced['to'], top, len(climb))
            pending['brief']['pace'] = {**paced, 'climb': climb, 'laid': laid}
            conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (json.dumps(pending, ensure_ascii=False), scene['id']))
            conn.commit()
        steps = [{'frame': i + 1, 'rung': r, 'wearing': wear[r - 1]} for i, r in enumerate(climb)]
        cards = _deal_sparse(conn, scene, decl, climb, _deal_frame_cards(conn, scene, decl, climb), signature)
        solo = _solo_wearer(conn, scene['id'])
        phrases = assembly.outfit_pieces(*solo) if solo is not None else None
        cards = _deal_top_hold(conn, scene, decl, climb, cards, phrases)
        cards = _deal_last_frame(conn, scene, decl, climb, cards)
        tc = (decl.get('frame_cards') or {}).get('top_hold') or {}
        cloth_piece = _top_hold_keep(scene['category'], cards, phrases) if phrases is not None else {}
        for i in _top_hold_frames(scene['category'], cards):
            if i < len(steps) and isinstance(tc, dict) and tc.get('wearing'):
                kept = str(tc.get('kept_line') or '')
                steps[i]['wearing'] = str(tc['wearing']) + ('; ' + kept.replace('{piece}', phrases[cloth_piece[i]]) if kept and i in cloth_piece else '')
        if signature:
            pending['brief']['signature'] = signature['key']
        if cards:
            pending['brief']['cards'] = cards
            conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (json.dumps(pending, ensure_ascii=False), scene['id']))
            conn.commit()
        for step, frame in zip(steps, cards):
            step.update(_frame_card_texts(scene['category'], frame))
        context = {'genre': scene['category'], 'operator_brief': typed, 'named': named, **_pace_words(pending), 'cast': remix_wardrobe(conn, scene['id']), 'intensity': top, 'how_far_the_set_goes': wear[top - 1], 'frames': scene['target_count'], 'steps': steps, 'dealt': hand, **({'frame_cards_are': _frame_card_note(scene['category'], 'scene_brief')} if cards else {})}
        if genres.retired_poses(scene['category']):
            context['retired_poses'] = list(genres.retired_poses(scene['category']))
        conn.commit()
        written = await self._write('scene_brief', context)
        text = str((written or {}).get('brief') or '').strip() if isinstance(written, dict) else ''
        if text:
            conn.commit()
            text = await self._keep_brief(scene, typed, text)
        if not text:
            row = one(conn, 'SELECT deck_draws FROM scenes WHERE id = ?', (scene['id'],))
            record = _deck_record(row['deck_draws'] if row else '{}')
            if prior:
                record['brief'] = prior
            else:
                record.pop('brief', None)
            conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (json.dumps(record, ensure_ascii=False) if record else '{}', scene['id']))
            conn.commit()
            logger.warning('scene_brief on %s answered no brief; the set keeps the brief as typed', scene['id'])
            return scene
        row = one(conn, 'SELECT deck_draws FROM scenes WHERE id = ?', (scene['id'],))
        record = _deck_record(row['deck_draws'] if row else '{}')
        pace = (pending.get('brief') or {}).get('pace')
        record['brief'] = {'operator': typed, 'named': named, 'dealt': hand, 'out_sha': _short_sha(text), **({'cards': cards} if cards else {}), **({'signature': signature['key']} if signature else {}), **({'chosen_signature': chosen} if chosen else {}), **({'pace': pace} if isinstance(pace, dict) else {})}
        conn.execute('UPDATE scenes SET brief = ?, deck_draws = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (text, json.dumps(record, ensure_ascii=False), now_iso(), scene['id']))
        conn.commit()
        logger.info('scene_brief expanded %s (%d to %d words), dealt %s', scene['id'], len(typed.split()), len(text.split()), hand)
        return one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene['id'],))

    async def _card_looks(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        ok, msg, card = age_gate.check_card(conn, job['target_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        gid = card['category']
        looks = genres.casting_looks(gid)
        decl = genres.casting(gid, 'card_looks')
        if not looks or not decl:
            logger.info('card_looks on %s: %s declares no looks, nothing written', card['id'], gid)
            return
        single = payload.get('single') if isinstance(payload.get('single'), dict) else None
        if single is None and _card_has_had_outfits(conn, card['id']):
            logger.info('card_looks on %s: she has had an outfit, nothing written', card['id'])
            return
        if single is not None and isinstance(single.get('pick'), dict):
            await self._card_look_picked(conn, job, payload, card, decl, single['pick'])
            return
        library = genres.looks_library(gid) if single is None else None
        if library is not None:
            await self._card_looks_library(conn, job, payload, card, decl, library)
            return
        record = casting_deal.parse(card['casting'])
        seed = str(job.get('id') or card['id'])
        w2 = bool(looks.get('slots')) and casting_deal.wardrobe2(looks)
        if single is not None:
            own = casting_deal.styling_accents(decl, record)
            by_key = {a['key']: a for a in casting_deal.styling_accents(decl, {'accents': list(single.get('accents') or []), 'accent_variant': {}})}
            held = {a['key'] for a in own}
            styling = own + [by_key[k] for k in single.get('accents') or [] if k in by_key and k not in held]
        else:
            styling = casting_deal.styling_accents(decl, record) if w2 else []
        force: dict[str, list[str]] = {}
        for accent in styling:
            for slot_key in accent['look_slots']:
                if accent['themes']:
                    force.setdefault(slot_key, []).extend(accent['themes'])
        only_slot = None
        if single is not None:
            only_slot, theme = _single_slot(conn, card, looks, single)
            if theme:
                force[only_slot] = [theme]
        slotted = bool(looks.get('slots'))
        if slotted:
            chosen = {k: single[k] for k in ('otype', 'palette', 'choose') if single.get(k) is not None} if single is not None else None
            assigned = casting_deal.deal_slotted_looks(conn, dict(card), decl, looks, record, seed, only_slot=only_slot, force_themes=force or None, force=chosen)
        else:
            assigned = [{'otype': otype} for otype in casting_deal.deal_looks(conn, dict(card), decl, looks, record, seed)]
        if not assigned:
            logger.info('card_looks on %s: no looks dealt (lane %r)', card['id'], record.get('lane'))
            return
        worn = record.get('portrait_look') if single is None and slotted else None
        worn_at = -1
        if isinstance(worn, dict) and (card['wardrobe'] or '').strip():
            keys = [str(x.get('key')) for x in looks.get('slots') or []]
            if worn.get('slot') in keys and keys.index(worn['slot']) < len(assigned):
                worn_at = keys.index(worn['slot'])
                assigned[worn_at] = {**assigned[worn_at], 'otype': worn['otype']}
                for j, other in enumerate(assigned):
                    if j == worn_at or other.get('otype') != worn['otype']:
                        continue
                    slot = (looks.get('slots') or [])[j] if j < len(looks.get('slots') or []) else {}
                    row = (looks.get('otypes_by_lane') or {}).get(str(record.get('lane') or ''), []) if slot.get('from_lane') else list(slot.get('otypes') or [])
                    held = {a.get('otype') for a in assigned}
                    spare = [t for t in row if t not in held]
                    if spare:
                        assigned[j] = {**other, 'otype': spare[0]}
        if looks.get('otypes_by_axis') and (not casting_deal.axis_types(looks, dict(card))):
            kit_key, kit_column = casting_deal.axis_column(looks, gid)
            logger.info('card_looks on %s: no otypes_by_axis row for %s %r; the axis slot is dealt from the lane', card['id'], kit_key, card[kit_column] if kit_column in card.keys() else None)
        vocab = genres.pack(gid)
        used: dict[str, list[str]] = {}
        dealt: list[dict] = []
        accent_of: dict[int, dict] = {}
        placed: set[str] = set()
        for index, look in enumerate(assigned):
            if w2:
                narrow = casting_deal.look_hands(looks, look.get('slot'), look.get('theme'))
                if look.get('palette'):
                    narrow['color'] = [look['palette'][0]]
            else:
                narrow = casting_deal.theme_hands(looks, look.get('theme'))
            hands = _deal_wardrobe_hands(conn, {'id': '', 'brief': ''}, gid, vocab, f'{seed}|look{index}', 'rewrite', also_used=used, narrow=narrow)
            for axis, hand in hands.items():
                used.setdefault(axis, []).extend(hand)
            entry: dict = {'n': index + 1, 'otype': look['otype']}
            for key in ('register', 'theme'):
                if look.get(key):
                    entry[key] = look[key]
            entry['hands'] = hands
            if index == worn_at:
                entry['worn_in_portrait'] = card['wardrobe'].strip()
            if w2:
                entry['slot'] = look['slot']
                entry['hands'].update(look.get('handed') or {})
                picked = [a for a in (single or {}).get('choose') or {} if a in entry['hands']]
                if picked:
                    entry['_forced'] = picked
                palette = look.get('palette')
                if palette:
                    entry['palette'] = {'dominant': palette[0], 'secondary': palette[1], 'accent': palette[2]}
                    stocking = casting_deal.stocking_colour(palette, looks, f'{seed}|look{index}')
                    if stocking:
                        entry['legwear_color'] = stocking
                    moves = [m for m in looks.get('palette_moves') or [] if str(m).strip()]
                    if moves:
                        entry['move'] = moves[int(casting_deal._hash(seed, 'palette-move', index)[:8], 16) % len(moves)]
                for accent in styling:
                    if accent['key'] in placed:
                        continue
                    if single is not None or look['slot'] in accent['look_slots']:
                        here = [s for s in accent['look_slots'] if s in {a.get('slot') for a in assigned}]
                        if single is None and here and (here[0] != look['slot']):
                            continue
                        text = accent['text']
                        metals = [str(m) for m in looks.get('palette_metals') or []]
                        metal = (palette or [None, None, None])[2]
                        metal = metal if metal in metals else metals[0] if metals else ''
                        text = ' '.join(text.replace('{metal}', metal.lower()).split())
                        entry['accent'] = text
                        entry['_accent_words'] = accent['words']
                        accent_of[index] = {'text': text, 'words': accent['words']}
                        placed.add(accent['key'])
                        break
            dealt.append(entry)
        logger.info('card_looks dealt on %s: %s', card['id'], dealt)
        if w2 and single is None:
            record['looks_hand'] = [{'slot': a.get('slot'), 'theme': a.get('theme'), 'palette': a.get('palette') or []} for a in assigned]
            conn.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(record, ensure_ascii=False, sort_keys=True), card['id']))
        attributes = _attribute_input(card, 'card')
        context = {**({'package_attributes': [attributes]} if attributes else {}), 'genre': gid, 'brief': card['brief'], 'worn_by': _worn_by(card), 'soul': _wardrobe_soul(card), 'soul_is': writer_prompts.SOUL_IS, 'axis_options': {axis['key']: axis['options'] for axis in vocab.get('outfit_axes', [])}, 'brief_names': list(looks.get('must_name') or []), 'dealt_looks': _for_writer(dealt)}
        key = casting_deal.context_key('card_looks', decl, record, gid=gid)
        if key:
            context['casting'] = key
        conn.commit()
        written = await self._write('card_looks', context)
        axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}
        briefs, changed = _clean_look_briefs(_look_briefs(written))
        faults = _look_faults(briefs, dealt, vocab, looks)
        if faults:
            lines = [line for index in sorted(faults) for line in faults[index]]
            logger.info('card_looks re-ask on %s: %s', card['id'], ' | '.join((l[:200] for l in lines)))
            retry = dict(context)
            retry['_your_previous_answer_had_these_problems'] = lines
            retry['_your_previous_answer'] = {'looks': [{'brief': briefs[i] if i < len(briefs) else ''} for i in range(len(dealt))]}
            second, second_changed = _clean_look_briefs(_look_briefs(await self._write('card_looks', retry)))
            briefs = _merge_look_briefs(briefs, second, set(faults), len(dealt))
            for i in faults:
                if i < len(second) and second[i].strip():
                    changed.pop(i, None)
                    if i in second_changed:
                        changed[i] = second_changed[i]
            still = _look_faults(briefs, dealt, vocab, looks)
            if still:
                logger.warning('card_looks still faulty after one re-ask on %s: %s', card['id'], ' | '.join((l[:200] for index in sorted(still) for l in still[index])))
        else:
            briefs = (briefs + [''] * len(dealt))[:len(dealt)]
        made: list[tuple[str, str, int]] = []
        for index, (want, brief) in enumerate(zip(dealt, briefs)):
            for note in changed.get(index, []):
                logger.info('card_looks repair on %s: %s', card['id'], note)
            if brief.strip() and changed.get(index) and (_look_named_types(brief, want['otype'], axes) != [want['otype']]):
                logger.warning('card_looks on %s: look %s lost its garment type to the word removals, skipped', card['id'], want['n'])
                continue
            if brief.strip():
                made.append((want['otype'], brief.strip(), index))
            else:
                logger.warning('card_looks on %s: look %s has no brief after the re-ask, skipped', card['id'], want['n'])
        if not made:
            fallback = _fallback_look_brief(dealt[0], looks) if dealt else ''
            if not fallback:
                logger.warning('card_looks on %s: no usable brief, nothing written', card['id'])
                return
            logger.warning('card_looks on %s: no usable brief; look 1 written from its deal: %r', card['id'], fallback)
            made = [(dealt[0]['otype'], fallback, 0)]
        subject = job_subject(card)
        if not conn.in_transaction:
            conn.execute('BEGIN IMMEDIATE')
        try:
            if single is None and _card_has_had_outfits(conn, card['id']):
                conn.rollback()
                logger.info('card_looks on %s: an outfit appeared during the writer call, nothing written', card['id'])
                return
            ok, msg, _ = age_gate.check_card(conn, card['id'])
            if not ok:
                conn.rollback()
                raise JobRefused(f'Held at the door — {msg}')
            specs: list[dict] = []
            for otype, brief, index in made:
                outfit_id = outfit_rows.insert_outfit(conn, dict(card), {'otype': otype, 'brief': brief})
                rev = one(conn, 'SELECT rev FROM outfits WHERE id = ?', (outfit_id,))['rev']
                look_payload = {'mode': 'rewrite', 'base_rev': rev, 'and_prompt': True, 'and_render': payload.get('and_render', True), 'seed': payload.get('seed')}
                if dealt[index].get('palette'):
                    look_payload['palette'] = [dealt[index]['palette'][k] for k in ('dominant', 'secondary', 'accent')]
                if index in accent_of:
                    look_payload['accent'] = accent_of[index]
                if single is not None:
                    metals = [str(m) for m in looks.get('palette_metals') or []]
                    metal = (dealt[index].get('palette') or {}).get('accent') if isinstance(dealt[index].get('palette'), dict) else None
                    metal = metal if metal in metals else metals[0] if metals else ''
                    mine = [{'text': ' '.join(a['text'].replace('{metal}', metal.lower()).split()), 'words': a['words']} for a in casting_deal.styling_accents(decl, record) if a['text'].strip()]
                    if mine:
                        look_payload['accents'] = mine
                if single is not None and isinstance(single.get('choose'), dict) and single['choose']:
                    look_payload['choose'] = dict(single['choose'])
                if slotted:
                    look_payload['keep_otype'] = True
                specs.append({'lane': 'writer', 'kind': 'outfit_write', 'label': f'Outfit · untitled ({subject}) — REWRITE', 'target_type': 'outfit', 'target_id': outfit_id, 'payload': _carry_writer(payload, look_payload), 'card_id': card['id'], 'dedupe': False})
            self.enqueue_many(conn, specs)
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise

    async def _card_looks_library(self, conn: sqlite3.Connection, job: dict, payload: dict, card, decl: dict, library: dict) -> None:
        seed = str(job.get('id') or card['id'])
        record = casting_deal.parse(card['casting'])
        worn = record.get('portrait_look')
        dealt = casting_deal.deal_library_looks(conn, dict(card), library, seed, whole_id=str(worn.get('library') or '') if isinstance(worn, dict) else '')
        if not dealt:
            logger.info('card_looks on %s: the look library deals nothing', card['id'])
            return
        whole, design = (dealt[0]['entry'], dealt[1])
        record['looks_hand'] = [{'library': whole['id'], 'kind': whole['kind']}, {'design': design['kind'], 'references': [r['id'] for r in design['references']]}]
        conn.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(record, ensure_ascii=False, sort_keys=True), card['id']))
        logger.info('card_looks library deal on %s: %s', card['id'], record['looks_hand'])

        def garment_text(entry: dict) -> dict:
            return {k: str(entry.get(k) or '') for k in ('style', 'cloth', 'feet')}
        context = {'genre': card['category'], 'worn_by': _worn_by(card), 'soul': _wardrobe_soul(card), 'kind': design['kind'], 'references': [garment_text(r) for r in design['references']], 'her_other_look': garment_text(whole), **look_picker.layers_context(library, design['kind']), **({'kit_for': kit_for} if (kit_for := _kit_axis(card['category'], card)) else {})}
        key = casting_deal.context_key('card_looks', decl, record, gid=card['category'])
        if key:
            context['casting'] = key
        conn.commit()
        answer = await self._write('look_design', context)
        designed = _designed_look(answer)
        if designed is None:
            retry = dict(context)
            retry['_your_previous_answer_had_these_problems'] = ['The answer held no look with a non-empty `cloth` and `feet`. Return {"looks": [{"style": "...", "cloth": "...", "feet": "..."}]}.']
            answer = await self._write('look_design', retry)
            designed = _designed_look(answer)
        looks = [(whole['style'], f"{whole['cloth'].strip()} {whole['feet'].strip()}")]
        feet_of = [' '.join(whole['feet'].split()), _designed_feet(answer) if designed else '']
        if designed is not None:
            looks.append(designed)
        else:
            logger.warning('card_looks on %s: the designer answered no look twice; she keeps the library look', card['id'])
        briefs, changed = _clean_look_briefs([brief for _, brief in looks])
        made = []
        for index, ((style, _), brief) in enumerate(zip(looks, briefs)):
            for note in changed.get(index, []):
                logger.info('card_looks repair on %s: %s', card['id'], note)
            if brief.strip():
                made.append((index, style, brief))
        if not made:
            logger.warning('card_looks on %s: no usable brief, nothing written', card['id'])
            return
        subject = job_subject(card)
        if not conn.in_transaction:
            conn.execute('BEGIN IMMEDIATE')
        try:
            if _card_has_had_outfits(conn, card['id']):
                conn.rollback()
                logger.info('card_looks on %s: an outfit appeared during the writer call, nothing written', card['id'])
                return
            ok, msg, _ = age_gate.check_card(conn, card['id'])
            if not ok:
                conn.rollback()
                raise JobRefused(f'Held at the door — {msg}')
            specs: list[dict] = []
            fresh_row = one(conn, 'SELECT casting FROM cards WHERE id = ?', (card['id'],))
            hand_now = casting_deal.parse(fresh_row['casting'] if fresh_row else '{}')
            metals = [str(m) for m in (genres.casting_looks(card['category']) or {}).get('palette_metals') or []]
            details = [{'text': ' '.join(a['text'].replace('{metal}', (metals[0] if metals else '').lower()).split()), 'words': a['words']} for a in casting_deal.styling_accents(decl, hand_now) if a['text'].strip()]
            for index, style, brief in made:
                name = ' '.join(style.split())[:OUTFIT_NAME_REASK_CLIP]
                outfit_id = outfit_rows.insert_outfit(conn, dict(card), {'name': name, 'brief': brief})
                slots = hand_now.get('looks_hand') or []
                if index < len(slots) and isinstance(slots[index], dict):
                    slots[index]['outfit'] = outfit_id
                rev = one(conn, 'SELECT rev FROM outfits WHERE id = ?', (outfit_id,))['rev']
                look_payload = {'mode': 'rewrite', 'base_rev': rev, 'and_prompt': True, 'and_render': payload.get('and_render', True), 'seed': payload.get('seed'), 'brief_decides': True, **({'accents': details} if details else {}), **({'feet_sentence': feet_of[index]} if index < len(feet_of) and feet_of[index] else {})}
                specs.append({'lane': 'writer', 'kind': 'outfit_write', 'label': f"Outfit · {name or 'untitled'} ({subject}) — REWRITE", 'target_type': 'outfit', 'target_id': outfit_id, 'payload': _carry_writer(payload, look_payload), 'card_id': card['id'], 'dedupe': False})
            if hand_now.get('looks_hand'):
                conn.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(hand_now, ensure_ascii=False, sort_keys=True), card['id']))
            self.enqueue_many(conn, specs)
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise

    async def _card_look_picked(self, conn: sqlite3.Connection, job: dict, payload: dict, card, decl: dict, pick: dict) -> None:
        library = genres.looks_library(card['category']) or {}
        custom = str(pick.get('custom') or '')
        entry = next((e for e in library.get('entries') or [] if e.get('id') == pick.get('entry')), None)
        if entry is None and (not custom):
            raise JobRefused(f"Look library entry {pick.get('entry')!r} is gone")

        def text_of(e: dict) -> dict:
            return {k: str(e.get(k) or '') for k in ('style', 'cloth', 'feet')}
        palette = [dict(p) for p in pick.get('palette') or []]
        if custom:
            entry = {'id': '', 'name': custom}
            same = [e for e in library.get('entries') or [] if pick.get('kind') and e.get('kind') == pick.get('kind')]
            base = {'custom': custom, **({'kind': pick['kind']} if pick.get('kind') else {}), **({'references': [text_of(e) for e in same[:int(library.get('references', 3))]]} if same else {})}
        else:
            base = {'kind': pick.get('kind'), 'references': [text_of(entry)], 'build_on': text_of(entry), 'palette': palette}
        context = {'genre': card['category'], 'worn_by': _worn_by(card), 'soul': _wardrobe_soul(card), **base, **look_picker.layers_context(library, str(pick.get('kind') or ''), pick.get('layered')), **({'note': pick['note']} if pick.get('note') else {})}
        record = casting_deal.parse(card['casting'])
        key = casting_deal.context_key('card_looks', decl, record, gid=card['category'])
        if key:
            context['casting'] = key
        conn.commit()

        def missing(look: tuple[str, str] | None) -> list[str]:
            text = f" {(look or ('', ''))[1].lower()} "
            return sorted({p['color'] for p in palette if not re.search(f"\\b{re.escape(p['color'].lower())}\\b", text)})
        designed = _designed_look(await self._write('look_design', context))
        lacking = missing(designed) if designed else []
        if designed is None or lacking:
            retry = dict(context)
            retry['_your_previous_answer_had_these_problems'] = [f'Name every picked colour on its piece; missing: {lacking}.'] if designed else ['The answer held no look with a non-empty `cloth` and `feet`. Return {"looks": [{"style": "...", "cloth": "...", "feet": "..."}]}.']
            second = _designed_look(await self._write('look_design', retry))
            if second is not None and (designed is None or len(missing(second)) <= len(lacking)):
                designed = second
        if designed is None:
            raise JobRefused('The designer answered no look for this pick twice')
        if missing(designed):
            logger.warning('card_looks pick on %s: colours %s still unnamed after one re-ask', card['id'], missing(designed))
        style, brief = designed
        briefs, changed = _clean_look_briefs([brief])
        for note in changed.get(0, []):
            logger.info('card_looks repair on %s: %s', card['id'], note)
        brief = briefs[0].strip()
        if not brief:
            raise JobRefused('The picked look lost its whole brief to the word removals')
        subject = job_subject(card)
        if not conn.in_transaction:
            conn.execute('BEGIN IMMEDIATE')
        try:
            ok, msg, fresh = age_gate.check_card(conn, card['id'])
            if not ok or fresh is None:
                conn.rollback()
                raise JobRefused(f'Held at the door — {msg}')
            name = ' '.join((style or entry.get('name') or '').split())[:OUTFIT_NAME_REASK_CLIP]
            outfit_id = outfit_rows.insert_outfit(conn, dict(card), {'name': name, 'brief': brief})
            rev = one(conn, 'SELECT rev FROM outfits WHERE id = ?', (outfit_id,))['rev']
            now = casting_deal.parse(fresh['casting'])
            now['looks_hand'] = list(now.get('looks_hand') or []) + [{'custom': custom, **({'design': pick['kind']} if pick.get('kind') else {}), **({'layered': True} if pick.get('layered') is True else {}), 'outfit': outfit_id} if custom else {'design': pick.get('kind'), 'references': [entry['id']], 'picked': True, 'outfit': outfit_id}]
            conn.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(now, ensure_ascii=False, sort_keys=True), card['id']))
            colours = list(dict.fromkeys((p['color'] for p in palette)))
            metals = [str(m) for m in (genres.casting_looks(card['category']) or {}).get('palette_metals') or []]
            details = [{'text': ' '.join(a['text'].replace('{metal}', (metals[0] if metals else '').lower()).split()), 'words': a['words']} for a in casting_deal.styling_accents(decl, casting_deal.parse(card['casting'])) if a['text'].strip()]
            self.enqueue_many(conn, [{'lane': 'writer', 'kind': 'outfit_write', 'label': f"Outfit · {name or 'untitled'} ({subject}) — REWRITE", 'target_type': 'outfit', 'target_id': outfit_id, 'payload': _carry_writer(payload, {'mode': 'rewrite', 'base_rev': rev, 'and_prompt': True, 'and_render': payload.get('and_render', True), 'seed': payload.get('seed'), 'brief_decides': True, **({'palette': colours} if colours else {}), **({'accents': details} if details else {})}), 'card_id': card['id'], 'dedupe': False}])
        except BaseException:
            if conn.in_transaction:
                conn.rollback()
            raise

    async def _card_plate_write(self, conn: sqlite3.Connection, card: dict) -> None:
        await self._plate_write(conn, 'card_prompt', 'cards', 'card', card, assembly.card_layers(card), prompt_rules.card_hash(card), [{'name': card['name'], 'age': card['age'], 'look': card['look'], 'heritage': card['heritage'], 'fixed_subject': assembly.compose_subject(card), 'subject_noun': assembly.subject_noun(card), 'tweak': card['tweak'] if 'tweak' in card.keys() else '', 'hair_length': card['hair_length'], 'hair_worn': card['hair_worn'], 'hardware': prompt_rules.face_accessory_clause(card['anchor']), 'card_id': card['id'], 'soul': plate_person_block(card), 'soul_is': writer_prompts.PLATE_SOUL_IS, 'garment': (card['wardrobe'] or '').strip() or genres.pack(card['category']).get('casting_garment', ''), 'setup': (card['setting'] or '').strip(), 'setup_text': prompt_rules.casting_setup_text((card['setting'] or '').strip(), writer_prompts._casting_setups_for({'genre': card['category']}))}], card['category'], extra=_card_attribute_context(card) or None)

    def _writer_for_scene(self, conn: sqlite3.Connection, scene_id: str):
        try:
            scene = one(conn, 'SELECT writer_model FROM scenes WHERE id = ?', (scene_id,))
            named = str((scene or {})['writer_model'] or '').strip()
        except Exception:
            named = ''
        if not named:
            return self.writer
        provider, _, model = named.partition(':')
        if not model:
            provider, model = ('local', provider)
        try:
            from ..providers import factory as writer_factory
            return owner_proxy(owner_proxy(writer_factory, self.owner_loop).writer_for(provider.strip(), model.strip()), self.owner_loop)
        except Exception as exc:
            logger.warning('scene %s names writer %r which will not build (%s) — using the production writer', scene_id, named, exc)
            return self.writer

    async def _fresh_wearer(self, conn: sqlite3.Connection, card_id: str, what: str) -> dict:
        ok, msg, card = age_gate.check_card(conn, card_id)
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        if not str(card['prompt'] or '').strip():
            return card
        stored_fields = ''
        if 'prompt_fields_hash' in card.keys():
            stored_fields = str(card['prompt_fields_hash'] or '')
        if not stored_fields:
            return card
        if stored_fields == prompt_rules.card_fields_hash(card):
            return card
        logger.warning("%s: rewriting %s's stale portrait prompt first.", what, card['name'])
        await self._card_plate_write(conn, card)
        conn.commit()
        ok, msg, card = age_gate.check_card(conn, card_id)
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        if card['prompt_hash'] != prompt_rules.card_hash(card):
            raise JobRefused(f"{card['name']}'s own portrait prompt is stale, was rewritten, and came back stale again — this copies its identity sentence verbatim, so nothing was written. Rewrite the card first.")
        return card

    async def _write_key_art_sheet(self, conn: sqlite3.Connection, outfit: dict, card: dict, keep: dict | None=None) -> dict:
        genre = card['category']
        soul = _plate_soul(dict(card), ('meets',))
        context: dict = {'genre': genre, 'brief': outfit['brief'], 'outfit': {f: outfit[f] for f in ('name', *OUTFIT_WRITABLE)}, 'dropdown_values': key_art.dropdown_values(dict(outfit)), 'worn_by': {'look': card['look'], 'build': card['build'], 'hair_color': card['hair_color'], 'char_class': card['char_class']}, 'soul': soul, 'soul_is': writer_prompts.SOUL_IS, **_subject_noun_context(genre, [{'subject_noun': assembly.subject_noun(card)}]), **_card_attribute_context(card)}
        if keep:
            context['keep'] = {k: v for k, v in keep.items() if k not in ('kit', 'fields_hash', 'v', 'anchor', 'color')}
        used_motifs = self._used_motifs(conn, genre, outfit['id'])
        context['used_motifs'] = used_motifs
        meets = soul

        def faults(sheet: dict) -> tuple[list[str], list[str]]:
            hard = key_art.sheet_problems(sheet, dict(outfit), genre, meets)
            soft = [f"`motif` {sheet['motif']!r} is on one of the latest looks ({', '.join(used_motifs)}); build this look around its own theme."] if sheet.get('motif') and sheet['motif'].lower() in (m.lower() for m in used_motifs) else []
            return (hard, soft)
        answer = key_art.normalise_sheet(await self._write('outfit_key_art', context), genre)
        hard, soft = faults(answer)
        if hard or soft:
            logger.info('outfit_key_art re-ask on %s: %s', outfit['id'], ' | '.join(hard + soft))
            retry = dict(context)
            retry['_your_previous_answer'] = answer
            retry['_your_previous_answer_had_these_problems'] = hard + soft
            second = key_art.normalise_sheet(await self._write('outfit_key_art', retry), genre)
            hard2, soft2 = faults(second)
            if len(hard2) + len(soft2) <= len(hard) + len(soft):
                answer, hard, soft = (second, hard2, soft2)
            if hard or soft:
                logger.warning('outfit_key_art kept with faults on %s: %s', outfit['id'], ' | '.join(hard + soft))
        if not (answer.get('kit') or {}).get('full'):
            raise JobRefused("The writer returned no kit for this look's key-art sheet. Nothing was stored; run it again.")
        answer['fields_hash'] = key_art.fields_hash(dict(outfit))
        answer['color'] = [outfit['color'], outfit['pieces']]
        return answer

    async def _fresh_key_art(self, conn: sqlite3.Connection, outfit_id: str, *, rewrite: bool=False) -> dict:
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit_id,))
        if outfit is None:
            return {}
        ok, msg, card = age_gate.check_card(conn, outfit['card_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        if not key_art.declared(card['category']):
            return {}
        read = outfit['key_art'] if 'key_art' in outfit.keys() else '{}'
        sheet = key_art.parse_sheet(read)
        if key_art.is_written(sheet) and (not rewrite) and (not key_art.is_stale(sheet, dict(outfit))):
            return sheet
        if key_art.is_written(sheet) and (not rewrite):
            colour_moved = sheet.get('color') != [outfit['color'], outfit['pieces']]
            fresh = await self._write_key_art_sheet(conn, outfit, card, keep=sheet)
            new = key_art.merge_partial(sheet, fresh, colour_moved)
            new['fields_hash'], new['color'] = (fresh['fields_hash'], fresh['color'])
        else:
            new = await self._write_key_art_sheet(conn, outfit, card)
        if sheet.get('anchor') and 'anchor' not in new:
            new['anchor'] = sheet['anchor']
        conn.execute('UPDATE outfits SET key_art = ? WHERE id = ? AND key_art = ?', (key_art.dump_sheet(new), outfit_id, read))
        conn.commit()
        stored = one(conn, 'SELECT key_art FROM outfits WHERE id = ?', (outfit_id,))
        return key_art.parse_sheet(stored['key_art'] if stored else '{}')

    @staticmethod
    def _used_motifs(conn: sqlite3.Connection, category: str, outfit_id: str) -> list[str]:
        motifs: list[str] = []
        for row in rows(conn, "SELECT o.key_art FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND o.id != ? AND o.archived = 0 AND o.key_art != '{}'" + designer.HOUSE_EXCLUDED + ' ORDER BY o.updated_at DESC LIMIT 12', (category, outfit_id)):
            motif = str(key_art.parse_sheet(row['key_art']).get('motif') or '')
            if motif and motif.lower() not in (m.lower() for m in motifs):
                motifs.append(motif)
            if len(motifs) == 3:
                break
        return motifs

    @staticmethod
    def _used_hold_kinds(conn: sqlite3.Connection, category: str, outfit_id: str) -> list[str]:
        kinds: list[str] = []
        for row in rows(conn, "SELECT o.key_art FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND o.id != ? AND o.key_art != '{}'" + designer.HOUSE_EXCLUDED + ' ORDER BY o.updated_at DESC LIMIT 12', (category, outfit_id)):
            kind = str((key_art.parse_sheet(row['key_art']).get('anchor') or {}).get('hold_kind') or '')
            if kind and kind not in kinds:
                kinds.append(kind)
            if len(kinds) == 3:
                break
        return kinds

    @staticmethod
    def _key_art_block(card: dict, sheet: dict, camera: str, scene: dict | None, identity: str, head_off: object=False) -> dict:
        visible = {k: sheet[k] for k in ('kit', 'weapon', 'stare', 'mouth', 'element', 'palette', 'atmosphere', 'world') if k in sheet}
        return {'sheet': visible, 'head': key_art.head_cover(sheet, head_off), 'identity': identity, 'condition_state': '', 'detail_identity': key_art.detail_identity(dict(card)), 'noun': assembly.subject_noun(card), 'camera': camera, 'scene': key_art.parse_sheet((scene or {}).get('key_art')) if scene else {}}

    async def _outfit_prompt(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (job['target_id'],))
        if outfit is None:
            raise JobRefused('Outfit not found')
        ok, msg, card = age_gate.check_card(conn, outfit['card_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        self._guard_rev(payload, outfit, 'Outfit')
        card = await self._fresh_wearer(conn, outfit['card_id'], f"Plate {outfit['id']}")
        extra: dict | None = None
        if key_art.declared(card['category']):
            sheet = await self._fresh_key_art(conn, outfit['id'])
            if not key_art.is_written(sheet):
                raise JobRefused('This look has no key-art sheet and the writer could not produce one. Nothing was written; run the plate again.')
            outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit['id'],))
            extra = {'key_art': self._key_art_block(card, sheet, '', None, prompt_rules.strip_face_accessory(assembly.identity_for_crop(dict(card), assembly.identity_contract(card), '', key_art.head_cover(sheet).get('cover', ''))[0])[0]), 'used_hold_kinds': self._used_hold_kinds(conn, card['category'], outfit['id'])}
        garments, garment_notes = assembly.plate_garments(outfit, card['category'])
        for note in garment_notes:
            logger.info('Plate %s fixed_garments repair: %s', outfit['id'], note)
        await self._plate_write(conn, 'outfit_prompt', 'outfits', 'outfit', outfit, assembly.outfit_layers(outfit, card), prompt_rules.outfit_hash(outfit, card), [{'name': card['name'], 'age': card['age'], 'look': card['look'], 'heritage': card['heritage'], 'fixed_subject': prompt_rules.plate_identity(assembly.identity_contract(card))[0], **({'fixed_garments': assembly.fixed_garments_phrase(garments)} if garments else {}), 'subject_noun': assembly.subject_noun(card), 'hair_length': card['hair_length'], 'hair_worn': card['hair_worn'], 'soul': '\n'.join((x for x in (_plate_soul(dict(card), genres.soul_reach(card['category'], 'looks') or soul_service.SLOTS),) if x)), 'soul_is': writer_prompts.SOUL_IS}], card['category'], extra=extra, garments=garments or None)
        if payload.get('and_render'):
            conn.commit()
            await self.aenqueue(conn, 'render', 'outfit_render', f"Plate · {outfit['name'] or 'untitled'}", 'outfit', outfit['id'], {'seed': payload.get('seed')}, card_id=outfit['card_id'], dedupe=False)

    async def _portrait_render(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        ok, msg, card = age_gate.check_card(conn, job['target_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        if not card['prompt'].strip():
            raise JobRefused('This card has no prompt yet — write one before rendering its portrait.')
        base = {'style': 'reference portrait', 'aspect_ratio': '3:4'}
        if card['recipe_id']:
            base['recipe_id'] = card['recipe_id']
        await self._render_common(conn, 'card', card['id'], card['prompt'], card['negative_prompt'], self._recipe(payload, base), payload.get('seed'), spec=payload.get('render_spec'), job_id=job.get('id'))

    async def _outfit_render(self, conn: sqlite3.Connection, job: dict, payload: dict) -> None:
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (job['target_id'],))
        if outfit is None:
            raise JobRefused('Outfit not found')
        ok, msg, card = age_gate.check_card(conn, outfit['card_id'])
        if not ok:
            raise JobRefused(f'Held at the door — {msg}')
        assert card is not None
        if not outfit['prompt'].strip():
            raise JobRefused('This outfit has no prompt yet — write one before rendering its plate.')
        base = {'style': 'wardrobe plate', 'aspect_ratio': '3:4'}
        if card['recipe_id']:
            base['recipe_id'] = card['recipe_id']
        await self._render_common(conn, 'outfit', outfit['id'], outfit['prompt'], outfit['negative_prompt'], self._recipe(payload, base), payload.get('seed'), spec=payload.get('render_spec'), job_id=job.get('id'))

class JobRefused(Exception):
    pass
