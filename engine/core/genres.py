from __future__ import annotations
import hashlib
import copy
import contextlib
import contextvars
import functools
import json
import logging
import math
import pathlib
import re
import string
from .services.age_gate import MIN_AGE
from . import brief_lines
logger = logging.getLogger('app.genres')
from engine import runtime
GENRES_DIR = runtime().packages_dir
SHIPPED_PACKS = frozenset({'models', 'rpg', 'backrooms'})
GATE_REGISTRY = {'minimum_age': 'Verified adult age, floor 21, enforced in age_gate.py', 'cast_isolation': "One genre's cast, wardrobe and scenes stay out of every other's", 'no_injury': 'This setting photographs no broken skin — prompt_rules.find_injury_terms'}
_FLAT_BLOCKS = ('identity', 'render', 'form')
_REQUIRED_BLOCKS = ('identity', 'render', 'form', 'doctrine', 'ladder', 'gates', 'soul', 'composure')
_TOP_LEVEL_KEYS = frozenset(_REQUIRED_BLOCKS) | {'id', 'schema_version', 'prompts', 'laws', 'asks', 'flow', 'package', 'capabilities', 'attributes', 'authoring', 'brief_worn'}
_RUNG_KEYS = ('level', 'label', 'wardrobe', 'presence_face', 'presence_body', 'camera')
_RUNG_OPTIONAL_TEXT = ('hands', 'light', 'register_headless', 'light_headless')
LADDER_RUNGS = 4
_REQUIRED_IDENTITY = ('label', 'noun', 'noun_plural', 'wall_title', 'page_label', 'wardrobe_label', 'outfit_noun', 'scene_word', 'age_label', 'look_label', 'subject_noun', 'subject_noun_plural')
_REQUIRED_RENDER = ('orientation', 'styles', 'aspect_ratios', 'default_aspect_ratio', 'default_style', 'default_rulebook')
_REQUIRED_FORM = ('age_options', 'axes', 'detail_fields', 'outfit_axes')
_IDENTITY_KEYS = frozenset(_REQUIRED_IDENTITY) | {'subject_class', 'condition_required', 'prints_age', 'prints_face', 'gender_nouns', 'look_bodies', 'subject_pronouns', 'subject_head'}
_RENDER_KEYS = frozenset(_REQUIRED_RENDER) | {'recipes', 'default_recipe_by_kind', 'recipe_defs', 'weights', 'unlisted_recipes', 'reference_prompts', 'rulebooks', 'plate_aspect_ratio', 'portrait_opener', 'casting_treatment', 'accent_color_directive', 'condition_lead', 'condition_lead_worn', 'condition_grammar', 'condition_lead_partial', 'condition_bare', 'garment_crop_keeps_outfit', 'portrait_attribute_lines', 'casting_garment', 'casting_setups', 'presentation_register', 'portrait_last_sentence', 'key_art', 'has_local_draft', 'has_benchmarks', 'proof_prompt'}
_FORM_KEYS = frozenset(_REQUIRED_FORM) | {'retired_axes', 'piece_colors', 'piece_materials', 'plate_copies_garments', 'color_swatches', 'outfit_types', 'casting', 'wardrobe_draw', 'set_form'}
_DOCTRINE_KEYS = frozenset({'register', 'boundary', 'register_skips'})
_LADDER_KEYS = frozenset({'name', 'rungs', 'caps_frame'})
_COMPOSURE_KEYS = frozenset({'rungs', 'ceiling'})
_COMPOSURE_RUNG_KEYS = frozenset({'key', 'label', 'face', 'body', 'earned', 'words', 'once', 'face_worn'})
COMPOSURE_ROLES = ('event', 'after', 'affect')
_FLOW_KEYS = frozenset({'deal', 'shapes', 'archetypes', 'cover', 'away_every', 'deal_rungs', 'beat_gaze', 'decks', 'decks_switch', 'decks_yields', 'decks_notes', 'decks_facts', 'decks_facets', 'decks_hands', 'shot_mix', 'wearing_one_way', 'top_rung_bare', 'retired_poses', 'brief_expand', 'versions', 'novelist'})
_BRIEF_EXPAND_KEYS = frozenset({'_note', 'window', 'deal', 'wearing', 'steps_lead', 'frame_cards', 'signatures', 'pace', 'place'})
_FRAME_CARD_KEYS = frozenset({'_note', 'window', 'notes', 'decks', 'clashes', 'sparse', 'top_hold', 'apart', 'last_frame', 'rules', 'yields', 'ordered', 'off'})
_PACE_KEYS = frozenset({'_note', 'from_brief'})
_FRAME_RULE_KEYS = frozenset({'_note', 'spares_end', 'scales', 'fallback_scale', 'append', 'prompt', 'only_when_dealt'})
_LAST_FRAME_KEYS = frozenset({'_note', 'deck', 'frames'})
_TOP_HOLD_KEYS = frozenset({'_note', 'deck', 'frames', 'wearing', 'replaces', 'when_bare', 'kept_line', 'same_card'})
_SIGNATURE_KEYS = frozenset({'key', 'label', 'note', 'held', 'counts'})
FRAME_CARD_WRITERS = ('scene_brief', 'scene_beats', 'image_prompt')
FRAME_SENTENCE_HOLES = frozenset({'Subject', 'subject', 'Possessive', 'possessive'})

def _validate_frame_cards(gid: str, block: object) -> None:
    where = 'flow.brief_expand.frame_cards'
    if not isinstance(block, dict):
        _fail(gid, f'{where} must be an object')
    off = block.get('off', [])
    if not isinstance(off, list) or not all((isinstance(d, str) for d in off)) or any((d not in (block.get('decks') or {}) for d in off)):
        _fail(gid, f'{where}.off must list some of its decks')
    from .services import spec_check
    stray = set(block) - _FRAME_CARD_KEYS
    if stray:
        _fail(gid, f'{where} has unknown keys {sorted(stray)}')
    window = block.get('window', 6)
    if type(window) is not int or window < 1:
        _fail(gid, f'{where}.window is {window!r}; it must be a positive integer')
    notes = block.get('notes') or {}
    if not isinstance(notes, dict) or set(notes) - set(FRAME_CARD_WRITERS) or (not all((isinstance(v, str) and v.strip() for v in notes.values()))):
        _fail(gid, f'{where}.notes must map {list(FRAME_CARD_WRITERS)} to text')
    decks = block.get('decks')
    if not isinstance(decks, dict) or not decks:
        _fail(gid, f'{where}.decks must be a non-empty object of decks')
    for name, cards in decks.items():
        if not re.fullmatch('[a-z][a-z_]{0,23}', str(name)):
            _fail(gid, f'{where}.decks: {name!r} needs a short lowercase name')
        if not isinstance(cards, list) or len(cards) < 2:
            _fail(gid, f'{where}.decks.{name} needs at least two cards')
        keys = set()
        for card in cards:
            ok = isinstance(card, dict) and isinstance(card.get('key'), str) and re.fullmatch('[a-z][a-z0-9_]{0,39}', card['key']) and isinstance(card.get('text'), str) and card['text'].strip() and isinstance(card.get('rungs'), list) and card['rungs'] and all((type(r) is int and 1 <= r <= 4 for r in card['rungs']))
            if ok and 'formats' in card:
                ok = isinstance(card['formats'], list) and card['formats'] and all((f in ('portrait', 'landscape') for f in card['formats']))
            if ok and 'frame' in card:
                ok = isinstance(card['frame'], str) and card['frame'].strip() != '' and (set(re.findall('\\{(\\w+)\\}', card['frame'])) <= FRAME_SENTENCE_HOLES)
            if ok and 'scale' in card:
                ok = card['scale'] in spec_check.SCALES
            if ok and 'view' in card:
                ok = isinstance(card['view'], str) and 0 < len(card['view'].strip()) <= 90
            if ok and 'side' in card:
                ok = card['side'] in spec_check._VIEWPOINT_TIERS[0]
            if ok and 'atmosphere' in card:
                ok = isinstance(card['atmosphere'], str) and 0 < len(card['atmosphere'].split()) <= 12
            if ok and 'shape' in card:
                ok = isinstance(card['shape'], str) and bool(re.fullmatch('[a-z][a-z_]{0,23}', card['shape']))
            if ok and 'retired' in card:
                ok = card['retired'] is True
            if ok and 'acts_on' in card:
                ok = isinstance(card['acts_on'], list) and card['acts_on'] and all((isinstance(w, str) and w == w.lower() and w.strip() for w in card['acts_on']))
            if not ok:
                _fail(gid, f'{where}.decks.{name} has a malformed card {card!r}')
            if card['key'] in keys:
                _fail(gid, f"{where}.decks.{name}: card {card['key']!r} is declared twice")
            keys.add(card['key'])
        for rung in range(1, 5):
            if name in (block.get('sparse') or []):
                break
            if not any((rung in c['rungs'] for c in cards if not c.get('retired'))):
                _fail(gid, f'{where}.decks.{name} holds no card for rung {rung}')
    names = {f"{d}:{c['key']}" for d, cards in decks.items() for c in cards}
    sparse = block.get('sparse', [])
    if not isinstance(sparse, list) or any((s not in decks for s in sparse)) or len(set(sparse)) != len(sparse) or (len(sparse) >= len(decks)):
        _fail(gid, f'{where}.sparse is {sparse!r}; it must list some of its decks, never all')
    dense = [d for d in decks if d not in (sparse if isinstance(sparse, list) else [])]
    if 'top_hold' in block:
        tc = block['top_hold']
        if not isinstance(tc, dict) or set(tc) - _TOP_HOLD_KEYS or tc.get('deck') not in (sparse if isinstance(sparse, list) else []) or (type(tc.get('frames')) is not int) or (not 1 <= tc['frames'] <= 6) or (not isinstance(tc.get('wearing'), str)) or (not tc['wearing'].strip()) or ('replaces' in tc and tc['replaces'] not in dense) or ('when_bare' in tc and type(tc['when_bare']) is not bool) or ('same_card' in tc and type(tc['same_card']) is not bool) or ('kept_line' in tc and (not (isinstance(tc['kept_line'], str) and '{piece}' in tc['kept_line']))):
            _fail(gid, f'{where}.top_hold must be {{deck: a sparse deck, frames: 1 to 6, wearing: text, replaces: a dense deck, when_bare: true or false}}')
    rules = block.get('rules', {})
    if not isinstance(rules, dict) or any((d not in (sparse or []) for d in rules)):
        _fail(gid, f'{where}.rules must map some of its sparse decks to their rules')
    for deck, rule in rules.items():
        scales = rule.get('scales') if isinstance(rule, dict) else None
        words = rule.get('only_when_dealt') if isinstance(rule, dict) else None
        ok = isinstance(rule, dict) and (not set(rule) - _FRAME_RULE_KEYS) and all((type(rule[k]) is bool for k in ('spares_end', 'append', 'prompt') if k in rule)) and (scales is None or (isinstance(scales, list) and scales and all((s in spec_check.SCALES for s in scales)) and (rule.get('fallback_scale') in scales))) and (scales is not None or 'fallback_scale' not in rule) and (words is None or (isinstance(words, list) and words and all((isinstance(w, str) and re.fullmatch('[a-z][a-z -]{0,30}', w) for w in words))))
        if not ok:
            _fail(gid, f'{where}.rules.{deck} is malformed: {rule!r}')
    yields = block.get('yields', [])
    if not isinstance(yields, list) or any((d not in dense for d in yields)):
        _fail(gid, f'{where}.yields is {yields!r}; it must list some of its dense decks')
    apart = block.get('apart', [])
    if not isinstance(apart, list) or any((d not in decks or d in (sparse or []) for d in apart)):
        _fail(gid, f'{where}.apart is {apart!r}; it must list some of its dense decks')
    ordered = block.get('ordered', [])
    if not isinstance(ordered, list) or any((d not in decks or d in (sparse or []) for d in ordered)):
        _fail(gid, f'{where}.ordered is {ordered!r}; it must list some of its dense decks')
    if 'last_frame' in block:
        cl = block['last_frame']
        if not isinstance(cl, dict) or set(cl) - _LAST_FRAME_KEYS or cl.get('deck') not in (sparse if isinstance(sparse, list) else []) or (type(cl.get('frames')) is not int) or (not 1 <= cl['frames'] <= 2) or (not all((c.get('scale') for c in decks.get(cl.get('deck'), [])))):
            _fail(gid, f'{where}.last_frame must be {{deck: a sparse deck whose cards carry a scale, frames: 1 or 2}}')
    clashes = block.get('clashes', [])
    if not isinstance(clashes, list):
        _fail(gid, f'{where}.clashes must be a list')
    for entry in clashes:
        if not isinstance(entry, dict) or set(entry) != {'card', 'with'} or entry['card'] not in names or (not isinstance(entry['with'], list)) or (not entry['with']) or any((w not in names for w in entry['with'])):
            _fail(gid, f"{where}.clashes entry {entry!r} must be {{card, with}} naming dealt cards as 'deck:key'")

def _validate_signatures(gid: str, block: dict) -> None:
    where = 'flow.brief_expand.signatures'
    table = block['signatures']
    if not isinstance(table, list) or len(table) < 2:
        _fail(gid, f'{where} must be a list of at least two signatures')
    sparse = set((block.get('frame_cards') or {}).get('sparse') or [])
    keys = set()
    for sig in table:
        ok = isinstance(sig, dict) and (not set(sig) - _SIGNATURE_KEYS) and isinstance(sig.get('key'), str) and re.fullmatch('[a-z][a-z0-9_]{0,23}', sig['key']) and isinstance(sig.get('label'), str) and sig['label'].strip() and isinstance(sig.get('held'), (int, float)) and (not isinstance(sig.get('held'), bool)) and (0.2 <= sig['held'] <= 0.7) and isinstance(sig.get('counts', {}), dict) and all((type(n) is int and 0 <= n <= 6 for n in sig.get('counts', {}).values())) and isinstance(sig.get('note', ''), str)
        if not ok:
            _fail(gid, f'{where} has a malformed signature {sig!r}')
        if sig['key'] in keys:
            _fail(gid, f"{where}: {sig['key']!r} is declared twice")
        keys.add(sig['key'])
        for deck in sig.get('counts', {}):
            if deck not in sparse:
                _fail(gid, f"{where}.{sig['key']}.counts names {deck!r}, which is no sparse deck")

def signatures(gid: str) -> list[dict]:
    try:
        block = (_require(gid).get('flow') or {}).get('brief_expand') or {}
    except Exception:
        return []
    return [dict(s) for s in block.get('signatures') or []]

def _validate_brief_expand(gid: str, block: object) -> None:
    if not isinstance(block, dict):
        _fail(gid, 'flow.brief_expand must be an object')
    stray = set(block) - _BRIEF_EXPAND_KEYS
    if stray:
        _fail(gid, f'flow.brief_expand has unknown keys {sorted(stray)}')
    window = block.get('window', 12)
    if type(window) is not int or window < 1:
        _fail(gid, f'flow.brief_expand.window is {window!r}; it must be a positive integer')
    deal = block.get('deal')
    if not isinstance(deal, dict) or not deal:
        _fail(gid, 'flow.brief_expand.deal must be a non-empty object of tables')
    for name, table in deal.items():
        if not re.fullmatch('[a-z][a-z_]{0,23}', str(name)):
            _fail(gid, f'flow.brief_expand.deal table {name!r} needs a short lowercase name')
        if not isinstance(table, list) or not table or (not all((isinstance(t, str) and t.strip() for t in table))):
            _fail(gid, f'flow.brief_expand.deal.{name} must be a non-empty list of strings')
    if 'steps_lead' in block and (not isinstance(block['steps_lead'], bool)):
        _fail(gid, 'flow.brief_expand.steps_lead must be true or false')
    if 'place' in block and block['place'] not in deal:
        _fail(gid, f"flow.brief_expand.place is {block['place']!r}; it names one table of `deal`")
    if 'frame_cards' in block:
        _validate_frame_cards(gid, block['frame_cards'])
    if 'signatures' in block:
        _validate_signatures(gid, block)
    if 'pace' in block:
        pace = block['pace']
        if not isinstance(pace, dict) or set(pace) - _PACE_KEYS or pace.get('from_brief') is not True or ('wearing' not in block):
            _fail(gid, 'flow.brief_expand.pace must be {from_brief: true} beside a `wearing` list')
    if 'wearing' in block:
        wearing = block['wearing']
        if not isinstance(wearing, list) or not wearing or (not all((isinstance(w, str) and w.strip() for w in wearing))):
            _fail(gid, 'flow.brief_expand.wearing must be a non-empty list of strings, one per rung')

def _validate_shot_mix(gid: str, mix: object) -> None:
    import math
    from .services import spec_check
    if not isinstance(mix, dict) or not mix:
        _fail(gid, f'flow.shot_mix is {mix!r}; it must be a non-empty object or absent')
    unknown = set(mix) - spec_check.MIX_KEYS
    if unknown:
        _fail(gid, f'flow.shot_mix has unknown keys {sorted(unknown)}; it knows {sorted(spec_check.MIX_KEYS)}')
    if 'distinct' in mix and (not isinstance(mix['distinct'], bool)):
        _fail(gid, f"flow.shot_mix.distinct is {mix['distinct']!r}; it must be true or false")
    if 'ends_on_her' in mix and (type(mix['ends_on_her']) is not int or mix['ends_on_her'] < 1):
        _fail(gid, f"flow.shot_mix.ends_on_her is {mix['ends_on_her']!r}; it must be a whole number of at least 1")
    if 'frontal_scales' in mix:
        flat = mix['frontal_scales']
        if not isinstance(flat, list) or not flat or any((not isinstance(x, str) or x not in spec_check.SCALES for x in flat)):
            _fail(gid, f'flow.shot_mix.frontal_scales is {flat!r}; it must be a non-empty list of scales from {spec_check.SCALES}')
    if 'rear_in_a_row' in mix and (type(mix['rear_in_a_row']) is not int or mix['rear_in_a_row'] < 1):
        _fail(gid, f"flow.shot_mix.rear_in_a_row is {mix['rear_in_a_row']!r}; it must be a whole number of at least 1")
    for key, low_open, high_open in (('detail_share', True, False), ('medium_share', False, True), ('close_share', False, True)):
        if key not in mix:
            continue
        value = mix[key]
        number = not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
        if not number or value < 0 or value > 1 or (low_open and value == 0) or (high_open and value == 1):
            span = 'above 0 and at most 1' if low_open else 'from 0 and below 1'
            _fail(gid, f'flow.shot_mix.{key} is {value!r}; it must be a number {span}')
DECK_SLOTS = ('face', 'situation', 'light')
DECK_STAGES = ('after_plan', 'director_hand')
DECK_STAGE_OF_SLOT = {'face': 'after_plan', 'situation': 'director_hand', 'light': 'director_hand'}
DECK_FRAME_SLOTS = ('face', 'light')
DECK_PORTABLE_SLOTS = ('face',)
DECK_FILTER_OPS = ('contains', 'equals', 'in')
DECK_FACTS = ('rung',)
DECK_FACT_SOURCES = ('ceiling', 'rulebook_kinds', 'rulebook_settings', 'answer', 'constant')
DECK_LIST_FACT_SOURCES = ('rulebook_kinds', 'rulebook_settings')
DECK_NONE_ANSWER = 'none'
_DECK_KEYS = frozenset({'key', 'file', 'sha256', 'version', 'stage', 'slot', 'filters', 'retired', 'unique_in_set', 'memory', 'hand', 'spread', 'pairs', 'paired_only', 'rulebook_gated', 'excludes_shapes', 'answer', 'routes', 'named_task'})
_DECK_YIELD_KEYS = frozenset({'presence_body_rungs', 'composure_body', 'light_rungs', 'hands_rungs'})
_DECK_FACT_KEYS = {'ceiling': frozenset({'source'}), 'rulebook_kinds': frozenset({'source'}), 'rulebook_settings': frozenset({'source'}), 'answer': frozenset({'source', 'field', 'vocab', 'other'}), 'constant': frozenset({'source', 'value'})}
_RULEBOOK_DECK_KEYS = frozenset({'kinds', 'settings'})
DECK_NOTE_LADDER = 'ladder'
DECK_NOTE_FRAME = 'image_prompt'
DECK_CONTEXT_KEY = 'decks_on'
DECK_DEALT_KEY = 'decks_dealt'
DECK_HAND_KEY = 'hand'
PLATE_GARMENTS_KEY = 'plate_garments'
WORN_BRIEF_KEY = 'worn_brief'
DIRECTED_FACE_KEY = 'directed_face'
DECK_KEY_RE = re.compile('^[a-z][a-z0-9_]{0,31}$')
DECK_FILE_RE = re.compile('^decks/([a-z][a-z0-9_]{0,39})\\.json$')
DECK_FACETS_FILE_RE = re.compile('^decks/(_[a-z][a-z0-9_]{0,38})\\.json$')
_SHA256_RE = re.compile('^[0-9a-f]{64}$')
MAX_DECKS = 8
MAX_DECK_HAND = 6
MAX_DECK_ROUTE_FIELDS = 12
MAX_HANDS = 2
MAX_DECK_CARDS = 500
MAX_DECK_BYTES = 1024 * 1024
MAX_DECK_NOTE = 4000
_SOUL_KEYS = frozenset({'subject_label', 'slots', 'mechanic_slots', 'reach'})
SOUL_REACH_USES = ('looks', 'frame')
_BLOCK_KEYS = {'identity': _IDENTITY_KEYS, 'render': _RENDER_KEYS, 'form': _FORM_KEYS, 'doctrine': _DOCTRINE_KEYS, 'ladder': _LADDER_KEYS, 'composure': _COMPOSURE_KEYS, 'flow': _FLOW_KEYS, 'soul': _SOUL_KEYS}
_REGISTRY: dict[str, dict] = {}
_SNAPSHOT_OVERRIDES: contextvars.ContextVar[dict[str, dict]] = contextvars.ContextVar('package_snapshot_overrides', default={})
_QUARANTINE: dict[str, str] = {}
_DISABLED: dict[str, str] = {}
_PACK_DIRS: dict[str, pathlib.Path] = {}
_DECK_FAULTS: dict[str, dict[str, str]] = {}
_BRIEF_LINES: dict[str, dict] = {}
DISABLED_MARKER = 'DISABLED'

class GenreError(ValueError):
    pass

def is_disabled(directory: pathlib.Path) -> bool:
    try:
        return (directory / DISABLED_MARKER).is_file()
    except OSError:
        return False

def installed_dirs(root: pathlib.Path | None=None) -> list[pathlib.Path]:
    directory = root or GENRES_DIR
    if not directory.is_dir():
        return []
    return [child for child in sorted(directory.iterdir()) if not child.name.startswith('.') and (child / 'genre.json').is_file()]

def _fail(gid: str, message: str) -> None:
    raise GenreError(f'genre {gid!r}: {message}')

def _validate_flat_collisions(gid: str, pack: dict) -> None:
    where: dict[str, list[str]] = {}
    for block in _FLAT_BLOCKS:
        if not isinstance(pack[block], dict):
            _fail(gid, f'the {block!r} block must be an object, got {type(pack[block]).__name__}')
        for key in pack[block]:
            where.setdefault(key, []).append(block)
    clashes = {k: v for k, v in where.items() if len(v) > 1}
    if clashes:
        listed = ', '.join((f"{key!r} in {' and '.join(blocks)}" for key, blocks in sorted(clashes.items())))
        _fail(gid, f'the same key is defined in more than one flattened block: {listed}. pack() flattens {list(_FLAT_BLOCKS)} in that order, so every reader would get the last one while the checks here read the first — put the key in one block.')

def axis_column(axis: dict) -> str:
    declared = axis.get('column')
    if declared is None or not str(declared).strip():
        return str(axis.get('key') or '').strip()
    return str(declared).strip()

def _validate_portrait_attribute_lines(gid: str, pack: dict) -> None:
    lines = (pack.get('render') or {}).get('portrait_attribute_lines')
    if lines is None:
        return
    card = (pack.get('attributes') or {}).get('card') or {}
    if not isinstance(lines, dict):
        _fail(gid, 'render.portrait_attribute_lines must be an object')
    for key, table in lines.items():
        if key.startswith('_'):
            continue
        options = (card.get(key) or {}).get('enum') or []
        if not options:
            _fail(gid, f'render.portrait_attribute_lines names {key!r}, which is not a card attribute with options')
        if not isinstance(table, dict):
            _fail(gid, f'render.portrait_attribute_lines[{key!r}] must be an object')
        for option, sentence in table.items():
            if option.startswith('_'):
                continue
            if option not in options:
                _fail(gid, f'render.portrait_attribute_lines[{key!r}] names {option!r}, which attributes.card.{key} does not offer')
            if not isinstance(sentence, str) or not sentence.strip():
                _fail(gid, f'render.portrait_attribute_lines[{key!r}][{option!r}] must be a sentence')

def portrait_attribute_lines(gid: str, values: dict) -> list[str]:
    try:
        lines = pack(gid).get('portrait_attribute_lines') or {}
    except Exception:
        return []
    out = []
    for key, table in lines.items():
        if key.startswith('_') or not isinstance(table, dict):
            continue
        sentence = str(table.get(str((values or {}).get(key) or '')) or '').strip()
        if sentence:
            out.append(sentence)
    return out

def _validate_look_bodies(gid: str, pack: dict) -> None:
    bodies = pack['identity'].get('look_bodies')
    if bodies is None:
        return
    if not isinstance(bodies, dict):
        _fail(gid, 'identity.look_bodies must be an object mapping a look option to its body phrase')
    looks = set()
    for axis in (pack.get('form') or {}).get('axes') or []:
        if isinstance(axis, dict) and axis.get('key') == 'look':
            looks = {str(o) for o in axis.get('options') or []}
    for look, phrase in bodies.items():
        if look.startswith('_'):
            continue
        if look not in looks:
            _fail(gid, f'identity.look_bodies names {look!r}, which form.axes look does not offer')
        if not isinstance(phrase, str) or not phrase.strip():
            _fail(gid, f'identity.look_bodies[{look!r}] must be a non-empty phrase')

def _validate_subject_nouns(gid: str, pack: dict) -> None:
    from .services import prompt_rules
    known = set(prompt_rules.SUBJECT_NOUNS)
    identity = pack['identity']
    custom = pack.get('schema_version', 1) >= 2 and identity.get('subject_class') in NON_PERSON_CLASSES
    pronouns = identity.get('subject_pronouns')
    head = identity.get('subject_head')
    if head is not None:
        if not custom or not isinstance(head, str) or (not head.strip()) or (len(head) > 200):
            _fail(gid, 'identity.subject_head is a nonempty template for schema-2 non-person subjects only')
        try:
            fields = list(string.Formatter().parse(head))
        except ValueError:
            _fail(gid, 'identity.subject_head has malformed template braces')
        if not any((field == 'noun' for _, field, _, _ in fields)) or any((field is not None and (field != 'noun' or spec or conversion) for _, field, spec, conversion in fields)):
            _fail(gid, 'identity.subject_head supports only the literal {noun} placeholder')
    if pronouns is not None:
        if not isinstance(pronouns, list) or len(pronouns) != 4 or any((not isinstance(word, str) or not re.fullmatch('[a-z]+', word) for word in pronouns)):
            _fail(gid, 'identity.subject_pronouns must hold four lower-case words: subject, possessive, possessive-standalone, reflexive')
    nouns = pack['identity'].get('gender_nouns') or {}
    if not isinstance(nouns, dict):
        _fail(gid, 'identity.gender_nouns must be an object mapping each gender option to the subject noun it composes')
    for field in ('subject_noun',):
        value = str(pack['identity'].get(field) or '').strip()
        if value not in known and custom:
            plural = identity.get('subject_noun_plural')
            if not re.fullmatch('[a-z][a-z -]{0,63}', value):
                _fail(gid, f'identity.{field} must be a plain lower-case noun phrase')
            if not isinstance(plural, str) or not re.fullmatch('[a-z][a-z -]{0,63}', plural):
                _fail(gid, 'a custom subject noun requires its explicit lower-case subject_noun_plural')
            if pronouns is None:
                _fail(gid, 'a custom subject noun requires identity.subject_pronouns')
            if head is None:
                _fail(gid, 'a custom subject noun requires identity.subject_head')
        elif value not in known:
            _fail(gid, f"identity.{field} is {value!r}, which is not one of {sorted(known)}. That set is closed because prompt_repair's age repair is built from it — a noun outside it gets no age inserted at all.")
    for option, noun in nouns.items():
        if str(noun or '').strip() not in known:
            _fail(gid, f'identity.gender_nouns[{option!r}] is {noun!r}, which is not one of {sorted(known)}')
    axis = next((a for a in pack['form']['axes'] if axis_column(a) == 'gender'), None)
    if axis is None:
        if nouns:
            _fail(gid, "identity.gender_nouns is set but form.axes has no 'gender' axis, so nothing can ever select one of them")
        return
    missing = [o for o in axis.get('options', []) if o not in nouns]
    if missing:
        _fail(gid, f'gender axis offers {missing} with no entry in identity.gender_nouns — an option with no noun is a dropdown row that composes nothing')
RECIPE_KINDS = ('portrait', 'outfit', 'scene')

def default_recipe(gid: str, kind: str) -> str:
    try:
        render = pack(gid).get('default_recipe_by_kind') or {}
    except GenreError:
        return ''
    return str(render.get(kind) or '').strip()

def offered_recipes(gid: str) -> frozenset[str]:
    try:
        render = _require(gid)['render']
    except (GenreError, KeyError):
        return frozenset()
    out = {str(r).strip() for r in render.get('recipes') or []}
    out |= {str(r).strip() for r in render.get('unlisted_recipes') or []}
    out |= {str(r).strip() for r in (render.get('default_recipe_by_kind') or {}).values()}
    out |= set(recipe_defs(gid))
    return frozenset((r for r in out if r))

def owns_recipe(gid: str, recipe_id: str) -> bool:
    rid = str(recipe_id or '').strip()
    return bool(rid) and rid in offered_recipes(gid)

def owned_by_another_pack(gid: str, recipe_id: str) -> bool:
    rid = str(recipe_id or '').strip()
    if not rid or owns_recipe(gid, rid):
        return False
    return any((owns_recipe(other, rid) for other in ids() if other != gid))

def reference_prompts(gid: str, recipe_id: str) -> list[str]:
    try:
        table = _require(gid)['render'].get('reference_prompts') or {}
    except (GenreError, KeyError):
        return []
    rid = str(recipe_id or '').strip()
    return [str(p) for p in table.get(rid) or [] if str(p).strip()]

def recipe_defs(gid: str) -> dict[str, dict]:
    import copy
    try:
        declared = _require(gid)['render'].get('recipe_defs')
    except Exception:
        return {}
    if not isinstance(declared, dict):
        return {}
    out: dict[str, dict] = {}
    for local_id, definition in declared.items():
        if not isinstance(definition, dict):
            continue
        rid = namespaced_recipe_id(gid, str(local_id))
        entry = copy.deepcopy(definition)
        entry['id'] = rid
        out[rid] = entry
    return out

def all_recipe_defs() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for gid in ids():
        out.update(recipe_defs(gid))
    return out

def declared_weights(gid: str) -> list[dict]:
    import copy
    try:
        declared = _require(gid)['render'].get('weights')
    except Exception:
        return []
    if not isinstance(declared, list):
        return []
    return [copy.deepcopy(e) for e in declared if isinstance(e, dict)]
CUSTOM_RULEBOOK = 'Custom'

def rulebooks(gid: str) -> list[dict]:
    try:
        got = pack(gid).get('rulebooks') or []
    except GenreError:
        return []
    return [b for b in got if isinstance(b, dict) and b.get('name')]

def rulebook_viewpoints(gid: str, name: str) -> list[str]:
    want = (name or '').strip().casefold()
    if not want or want == CUSTOM_RULEBOOK.casefold():
        return []
    for book in rulebooks(gid):
        if str(book['name']).strip().casefold() == want:
            got = book.get('camera_viewpoints') or []
            return [str(v) for v in got if str(v).strip()]
    return []

def rulebook_scales(gid: str, name: str) -> list[str]:
    want = (name or '').strip().casefold()
    if not want or want == CUSTOM_RULEBOOK.casefold():
        return []
    for book in rulebooks(gid):
        if str(book['name']).strip().casefold() == want:
            got = book.get('camera_scales') or []
            return [str(v) for v in got if str(v).strip()]
    return []

def rulebook_aspect(gid: str, name: str) -> str:
    want = (name or '').strip().casefold()
    if not want or want == CUSTOM_RULEBOOK.casefold():
        return ''
    for book in rulebooks(gid):
        if str(book['name']).strip().casefold() == want:
            return str(book.get('aspect_ratio') or '').strip()
    return ''

def rulebook_text(gid: str, name: str) -> str:
    want = (name or '').strip().casefold()
    if not want or want == CUSTOM_RULEBOOK.casefold():
        return ''
    for book in rulebooks(gid):
        if str(book['name']).strip().casefold() == want:
            return str(book.get('text') or '').strip()
    return ''

def rulebook_name_for(gid: str, text: str) -> str:
    want = ' '.join((text or '').split()).casefold()
    if not want:
        return CUSTOM_RULEBOOK
    for book in rulebooks(gid):
        if ' '.join(str(book.get('text') or '').split()).casefold() == want:
            return str(book['name'])
    return CUSTOM_RULEBOOK
RECIPE_NAMESPACE_SEP = '/'
_LOCAL_RECIPE_ID = re.compile('^[a-z0-9][a-z0-9._-]*$')

def namespaced_recipe_id(gid: str, local_id: str) -> str:
    return f'{gid}{RECIPE_NAMESPACE_SEP}{local_id}'

def split_recipe_id(recipe_id: str) -> tuple[str | None, str]:
    rid = str(recipe_id or '').strip()
    if RECIPE_NAMESPACE_SEP not in rid:
        return (None, rid)
    gid, _, local = rid.partition(RECIPE_NAMESPACE_SEP)
    return (gid, local)

def _validate_weights(gid: str, pack: dict) -> None:
    from .services import pack_weights
    declared = (pack.get('render') or {}).get('weights')
    if declared is None:
        return
    if not isinstance(declared, list):
        _fail(gid, f'render.weights must be a list of weight entries, got {type(declared).__name__}')
    seen: dict[str, int] = {}
    for index, entry in enumerate(declared):
        where = f'render.weights[{index}]'
        fault = pack_weights.entry_fault(entry, where)
        if fault:
            _fail(gid, fault)
        name = pack_weights.basename(entry.get('file'))
        if name in seen:
            _fail(gid, f'{where} declares {name!r}, which render.weights[{seen[name]}] already declares. Two origins for one filename is two answers to the question this list exists to have one answer to')
        seen[name] = index

def _validate_recipe_defs(gid: str, pack: dict) -> None:
    from .services import pack_weights
    render = pack.get('render') or {}
    defs = render.get('recipe_defs')
    if defs is None:
        return
    if not isinstance(defs, dict) or not defs:
        _fail(gid, 'render.recipe_defs must be a non-empty object of <local id> -> <recipe definition>')
    declared_weights = pack_weights.declared_files(render.get('weights'))
    for local_id, definition in defs.items():
        if not isinstance(local_id, str) or not _LOCAL_RECIPE_ID.match(local_id):
            _fail(gid, f"render.recipe_defs key {local_id!r} is not a usable local recipe id. It is lowercase, starts with a letter or a digit, and holds only letters, digits, `.`, `_` and `-` — a {RECIPE_NAMESPACE_SEP!r} in particular is refused, because that is the character that would let this pack write an id inside another pack's namespace")
        if not isinstance(definition, dict) or not definition:
            _fail(gid, f'render.recipe_defs[{local_id!r}] must be a non-empty recipe definition object, got {type(definition).__name__}')
        stated = definition.get('id')
        if stated is not None and str(stated) != local_id:
            _fail(gid, f'render.recipe_defs[{local_id!r}] states id {stated!r}. The KEY is the id — this recipe is registered as {namespaced_recipe_id(gid, local_id)!r} and is known by that name everywhere. Drop the field or make it match')
        needed = pack_weights.safetensors_named(definition)
        missing = sorted(needed - declared_weights)
        if missing:
            _fail(gid, f"render.recipe_defs[{local_id!r}] loads {missing} and render.weights declares no origin for {('them' if len(missing) > 1 else 'it')}. Every {pack_weights.WEIGHT_SUFFIX} a pack-defined recipe names needs a weights entry with {list(pack_weights.REQUIRED_WEIGHT_KEYS)} — a weight that cannot be fetched renders the graph WITHOUT it, under the same recipe id, and that frame is indistinguishable in the ledger from a real one")

def _validate_reference_prompts(gid: str, pack: dict) -> None:
    render = pack.get('render') or {}
    table = render.get('reference_prompts')
    if table is None:
        return
    if not isinstance(table, dict):
        _fail(gid, 'render.reference_prompts must be an object of {recipe id: [prompt, ...]}')
    offered = {str(r).strip() for r in render.get('recipes') or []}
    offered |= {str(r).strip() for r in render.get('unlisted_recipes') or []}
    offered |= {str(r).strip() for r in (render.get('default_recipe_by_kind') or {}).values()}
    offered |= {namespaced_recipe_id(gid, str(k)) for k in render.get('recipe_defs') or {}}
    for rid, prompts in table.items():
        if rid not in offered:
            _fail(gid, f'render.reference_prompts names {rid!r}, which this pack does not offer in render.recipes, render.default_recipe_by_kind or render.recipe_defs')
        if not isinstance(prompts, list) or not prompts or (not all((isinstance(p, str) and p.strip() for p in prompts))):
            _fail(gid, f'render.reference_prompts[{rid!r}] must be a non-empty list of non-empty prompt strings')

def _validate_recipes(gid: str, pack: dict) -> None:
    render = pack.get('render') or {}
    _validate_weights(gid, pack)
    _validate_recipe_defs(gid, pack)
    own = set(render.get('recipe_defs') or {})

    def _check_namespace(where: str, rid: str) -> None:
        owner, local = split_recipe_id(rid)
        if owner is None:
            return
        if owner != gid:
            _fail(gid, f"{where} is {rid!r}, which is inside {owner!r}'s recipe namespace. A pack may name a shipped bank id or one of its OWN render.recipe_defs, never another pack's")
        if local not in own:
            _fail(gid, f'{where} is {rid!r} and this pack defines no render.recipe_defs[{local!r}] — the namespaced id resolves to nothing, so the render would fall back to the shortlist default silently')
    recipes = render.get('recipes')
    if recipes is not None:
        if not isinstance(recipes, list) or not recipes:
            _fail(gid, 'render.recipes must be a non-empty list of recipe ids')
        for index, rid in enumerate(recipes):
            if not isinstance(rid, str) or not rid.strip():
                _fail(gid, f'render.recipes holds a non-id entry {rid!r}')
            _check_namespace(f'render.recipes[{index}]', rid)
    unlisted = render.get('unlisted_recipes')
    if unlisted is not None:
        if not isinstance(unlisted, list):
            _fail(gid, 'render.unlisted_recipes must be a list of recipe ids')
        for index, rid in enumerate(unlisted):
            if not isinstance(rid, str) or not rid.strip():
                _fail(gid, f'render.unlisted_recipes holds a non-id entry {rid!r}')
            _check_namespace(f'render.unlisted_recipes[{index}]', rid)
            if recipes and rid in recipes:
                _fail(gid, f'render.unlisted_recipes[{index}] is {rid!r}, which render.recipes already lists; a recipe is listed or unlisted')
    by_kind = render.get('default_recipe_by_kind')
    if by_kind is None:
        return
    if not isinstance(by_kind, dict):
        _fail(gid, 'render.default_recipe_by_kind must be an object')
    unknown = sorted(set(by_kind) - set(RECIPE_KINDS))
    if unknown:
        _fail(gid, f'render.default_recipe_by_kind has unknown kind(s) {unknown} — expected any of {list(RECIPE_KINDS)}')
    for kind, rid in by_kind.items():
        if not isinstance(rid, str) or not rid.strip():
            _fail(gid, f'render.default_recipe_by_kind[{kind!r}] is not a recipe id')
        _check_namespace(f'render.default_recipe_by_kind[{kind!r}]', rid)
        if recipes and rid not in recipes:
            _fail(gid, f'render.default_recipe_by_kind[{kind!r}] is {rid!r}, which is not in render.recipes')
_RENDER_TEXT_FIELDS = ('casting_treatment', 'accent_color_directive', 'portrait_last_sentence')
_KEY_ART_TEXT = {'medium': (), 'wears': (), 'craft': (), 'craft_detail': (), 'cheekbone': (), 'stance': ('{possessive}',), 'gaze_lens': ('{article}', '{stare}'), 'light': ('{source}', '{trace}'), 'palette': ('{field}', '{accent}')}
_KEY_ART_SCALES = ('presence', 'full', 'action', 'three_quarter', 'waist_up', 'close', 'detail', 'rear')

def _validate_key_art(gid: str, pack: dict) -> None:
    declared = (pack.get('render') or {}).get('key_art')
    if declared is None:
        return
    if not isinstance(declared, dict):
        _fail(gid, 'render.key_art must be an object')
    for key, holes in _KEY_ART_TEXT.items():
        value = declared.get(key)
        if not isinstance(value, str) or not value.strip():
            _fail(gid, f'render.key_art.{key} must be a non-empty string')
        for hole in holes:
            if hole not in value:
                _fail(gid, f'render.key_art.{key} must carry {hole}')
    for key in ('head_closed', 'head_open'):
        if key in declared and (not isinstance(declared[key], str) or declared[key].count('{piece}') != 1):
            _fail(gid, f'render.key_art.{key} must be a string carrying {{piece}} once')
    scales = declared.get('scales')
    if not isinstance(scales, dict) or any((not isinstance(scales.get(k), str) or not scales.get(k).strip() for k in _KEY_ART_SCALES)):
        _fail(gid, f'render.key_art.scales must name every frame type {list(_KEY_ART_SCALES)}')
    for k in ('wide', 'wide_rear'):
        if k in scales and (not isinstance(scales[k], str) or not scales[k].strip()):
            _fail(gid, f'render.key_art.scales.{k} must be a non-empty string')
    comp = declared.get('composition')
    if not isinstance(comp, dict):
        _fail(gid, 'render.key_art.composition must be an object')
    prompts = pack.get('prompts') or {}
    for kind in ('outfit_key_art', 'key_art_frame', 'outfit_prompt'):
        if kind not in prompts:
            _fail(gid, f'render.key_art is declared, so prompts.{kind} must be authored: nothing else can answer its slots')

def _validate_render_text(gid: str, pack: dict) -> None:
    render = pack.get('render') or {}
    for key in _RENDER_TEXT_FIELDS:
        if key not in render:
            continue
        if not isinstance(render[key], str):
            _fail(gid, f'render.{key} must be a string, got {type(render[key]).__name__}')
    _validate_prompt_variants(gid, pack)
_TOP_LEVEL_KEYS = _TOP_LEVEL_KEYS | {'prompt_variants'}

def _validate_prompt_variants(gid: str, pack: dict) -> None:
    declared = pack.get('prompt_variants')
    if declared is None:
        return
    if not isinstance(declared, dict):
        _fail(gid, 'prompt_variants must be an object')
    bodies = pack.get('prompts') or {}
    for kind, named in declared.items():
        if kind not in bodies:
            _fail(gid, f'prompt_variants.{kind} varies a body this setting does not author')
        if not isinstance(named, dict) or not named:
            _fail(gid, f'prompt_variants.{kind} must name at least one variant')
        for name, body in named.items():
            if not isinstance(body, str) or not body.strip():
                _fail(gid, f'prompt_variants.{kind}.{name} must be a non-empty string')

def prompt_variant(gid: str, kind: str, name: str) -> str | None:
    try:
        declared = _require(gid).get('prompt_variants') or {}
    except Exception:
        return None
    body = (declared.get(kind) or {}).get(name)
    return body if isinstance(body, str) and body.strip() else None
_TOP_LEVEL_KEYS = _TOP_LEVEL_KEYS | {'moderation'}
MODERATION_MODES = ('off', 'code', 'llm')
_MODERATION_KEYS = frozenset({'modes', 'default_mode', 'raise_age_to', 'face', 'terms', 'rewrite'})

def _validate_moderation(gid: str, pack: dict) -> None:
    block = pack.get('moderation')
    if block is None:
        return
    if not isinstance(block, dict):
        _fail(gid, 'moderation must be an object')
    stray = set(block) - _MODERATION_KEYS
    if stray:
        _fail(gid, f'moderation has unknown keys {sorted(stray)}')
    modes = block.get('modes')
    if not isinstance(modes, list) or not modes or len(set(modes)) != len(modes) or any((m not in MODERATION_MODES for m in modes)):
        _fail(gid, f'moderation.modes must be distinct values from {list(MODERATION_MODES)}')
    if 'code' not in modes:
        _fail(gid, 'moderation.modes must offer code: every other mode builds on it')
    if block.get('default_mode') not in modes:
        _fail(gid, 'moderation.default_mode must be one of moderation.modes')
    if 'raise_age_to' in block:
        floor = block['raise_age_to']
        if not isinstance(floor, int) or isinstance(floor, bool) or floor < MIN_AGE:
            _fail(gid, f'moderation.raise_age_to must be an exact age of {MIN_AGE} or older')
        identity = pack.get('identity') or {}
        if identity.get('prints_age') is False or str(identity.get('subject_class') or 'person').strip().lower() in NON_PERSON_CLASSES:
            _fail(gid, 'moderation.raise_age_to needs an identity sentence that prints the age')
    face = block.get('face')
    if face is not None:
        families = ((pack.get('form') or {}).get('casting') or {}).get('face_families') or {}
        if not isinstance(face, dict) or not face:
            _fail(gid, 'moderation.face must be a non-empty object keyed by face slot')
        for slot, rule in face.items():
            if slot not in families:
                _fail(gid, f'moderation.face.{slot} is not a slot of form.casting.face_families')
            if not isinstance(rule, dict) or set(rule) != {'families', 'words'}:
                _fail(gid, f'moderation.face.{slot} must carry exactly families and words')
            named = rule['families']
            if not isinstance(named, list) or not named or any((f not in families[slot] for f in named)):
                _fail(gid, f'moderation.face.{slot}.families must name families the deal holds')
            if not isinstance(rule['words'], str) or not rule['words'].strip():
                _fail(gid, f'moderation.face.{slot}.words must be non-empty text')
    terms = block.get('terms')
    if terms is not None:
        if not isinstance(terms, list) or not terms:
            _fail(gid, 'moderation.terms must be a non-empty list of [term, replacement]')
        seen: set[str] = set()
        for pair in terms:
            if not isinstance(pair, list) or len(pair) != 2 or (not all((isinstance(p, str) and p.strip() for p in pair))):
                _fail(gid, f'moderation.terms entry {pair!r} must be [term, replacement]')
            if pair[0].casefold() in seen:
                _fail(gid, f'moderation.terms names {pair[0]!r} twice')
            seen.add(pair[0].casefold())
    if face is None and terms is None and ('raise_age_to' not in block):
        _fail(gid, 'moderation needs face or terms: nothing else can fire it')
    rewrite = block.get('rewrite')
    if ('llm' in modes) != (rewrite is not None):
        _fail(gid, 'moderation.rewrite is declared exactly when moderation.modes offers llm')
    if rewrite is not None:
        if not isinstance(rewrite, dict) or set(rewrite) != {'model', 'instruction'}:
            _fail(gid, 'moderation.rewrite must carry exactly model and instruction')
        if not all((isinstance(rewrite[k], str) and rewrite[k].strip() for k in ('model', 'instruction'))):
            _fail(gid, 'moderation.rewrite.model and .instruction must be non-empty text')

def moderation(gid: str) -> dict | None:
    _ensure()
    source = _REGISTRY.get(gid) or _SNAPSHOT_OVERRIDES.get().get(gid) or {}
    block = source.get('moderation')
    return copy.deepcopy(block) if isinstance(block, dict) else None
_TOP_LEVEL_KEYS = _TOP_LEVEL_KEYS | {'dataset'}
_DATASET_KEYS = frozenset({'_note', 'tabs', 'vision', 'lists', 'figure'})
_DATASET_TAB_KEYS = frozenset({'id', 'label', 'sections', 'all', 'tags'})
_DATASET_WIDGETS = {'ribbons': frozenset({'label', 'widget', 'tags'}), 'camera': frozenset({'label', 'widget', 'side', 'distance', 'height', 'aim'}), 'cards': frozenset({'label', 'widget', 'tags', 'size'}), 'swatches': frozenset({'label', 'widget', 'tags'})}
DATASET_CAMERA_SHAPE = {'side': 5, 'distance': 4, 'height': 7, 'aim': 4}
_DATASET_CARD_SIZES = ('big', 'small', 'tall')

def _dataset_tag_source(pack: dict, tag: str) -> dict | None:
    kind, _, rest = tag.partition('.')
    name, colon, mode = rest.partition(':')
    if colon and (mode != 'group' or kind in ('frame', 'list')):
        return None
    form = pack.get('form') or {}
    if kind in ('card', 'outfit'):
        for axis in form.get('axes' if kind == 'card' else 'outfit_axes') or []:
            if isinstance(axis, dict) and axis.get('key') == name:
                if colon and (not axis.get('groups')):
                    return None
                return {'kind': kind, 'axis': axis, 'by_group': bool(colon)}
    elif kind == 'frame':
        decks = (((pack.get('flow') or {}).get('brief_expand') or {}).get('frame_cards') or {}).get('decks') or {}
        deck = decks.get(name)
        if isinstance(deck, list) and deck:
            return {'kind': 'frame', 'deck': deck}
    elif kind == 'list':
        lists = (pack.get('dataset') or {}).get('lists') or {}
        lst = lists.get(name) if isinstance(lists, dict) else None
        if isinstance(lst, dict):
            return {'kind': 'list', 'list': lst, 'name': name}
    return None

def _dataset_values(pack: dict, tag: str) -> list[str]:
    src = _dataset_tag_source(pack, tag)
    if src is None:
        return []
    if src['kind'] == 'frame':
        return [str(e['key']) for e in src['deck'] if isinstance(e, dict) and e.get('key')]
    if src['kind'] == 'list':
        return [str(v.get('key')) for v in src['list'].get('values') or [] if isinstance(v, dict)]
    axis = src['axis']
    if axis.get('groups'):
        if src['by_group']:
            return [str(g['label']) for g in axis['groups']]
        return [str(o) for g in axis['groups'] for o in g.get('options') or []]
    return [str(o) for o in axis.get('options') or []]

def _validate_dataset(gid: str, pack: dict) -> None:
    block = pack.get('dataset')
    if block is None:
        return
    if not isinstance(block, dict):
        _fail(gid, 'dataset must be an object')
    stray = set(block) - _DATASET_KEYS
    if stray:
        _fail(gid, f'dataset has unknown keys {sorted(stray)}')
    lists = block.get('lists', {})
    if not isinstance(lists, dict):
        _fail(gid, 'dataset.lists must be an object')
    for name, lst in lists.items():
        if not isinstance(lst, dict) or set(lst) - {'label', 'values', 'from'}:
            _fail(gid, f'dataset.lists.{name} carries only label, values and from')
        if not isinstance(lst.get('label'), str) or not lst['label'].strip():
            _fail(gid, f'dataset.lists.{name}.label must be a locale key')
        values = lst.get('values')
        if not isinstance(values, list) or not values:
            _fail(gid, f'dataset.lists.{name}.values must be a non-empty list')
        keys = [v.get('key') if isinstance(v, dict) else None for v in values]
        if any((not isinstance(k, str) or not k.strip() for k in keys)) or len(set(keys)) != len(keys) or any((set(v) - {'key', 'label', 'swatch'} for v in values)):
            _fail(gid, f'dataset.lists.{name}.values are distinct {{key, label?, swatch?}}')
        for src_tag, table in (lst.get('from') or {}).items():
            have = set(_dataset_values(pack, src_tag))
            if not have or src_tag.startswith('list.') or (not isinstance(table, dict)):
                _fail(gid, f'dataset.lists.{name}.from names {src_tag!r}, which is no card axis, outfit axis or frame deck of this setting')
            for k, v in table.items():
                if k not in have or v not in keys:
                    _fail(gid, f'dataset.lists.{name}.from.{src_tag} maps {k!r} to {v!r}: both must be values of their lists')

    def tag_ok(where: str, tag: object) -> None:
        if not isinstance(tag, str) or _dataset_tag_source(pack, tag) is None:
            _fail(gid, f'{where} names {tag!r}, which is no card axis, outfit axis, frame deck or dataset list of this setting')
    tabs = block.get('tabs')
    if not isinstance(tabs, list) or not tabs:
        _fail(gid, 'dataset.tabs must be a non-empty list')
    seen: set[str] = set()
    named = 0
    for tab in tabs:
        if not isinstance(tab, dict) or set(tab) - _DATASET_TAB_KEYS:
            _fail(gid, f'dataset.tabs entry {tab!r} carries only id, label, sections and all')
        tid = tab.get('id')
        if not isinstance(tid, str) or not tid.strip() or tid in seen:
            _fail(gid, f'dataset.tabs id {tid!r} must be distinct non-empty text')
        seen.add(tid)
        if not isinstance(tab.get('label'), str) or not tab['label'].strip():
            _fail(gid, f'dataset.tabs.{tid}.label must be a locale key')
        if tab.get('all') is True:
            if 'sections' in tab:
                _fail(gid, f'dataset.tabs.{tid} lists every tag; it has no sections')
            extra = tab.get('tags', [])
            if not isinstance(extra, list) or len(set(map(str, extra))) != len(extra):
                _fail(gid, f'dataset.tabs.{tid}.tags must be distinct tags')
            for tag in extra:
                tag_ok(f'dataset.tabs.{tid}.tags', tag)
            named += len(extra)
            continue
        if 'all' in tab or 'tags' in tab:
            _fail(gid, f'dataset.tabs.{tid}.all is true or absent')
        sections = tab.get('sections')
        if not isinstance(sections, list) or not sections:
            _fail(gid, f'dataset.tabs.{tid}.sections must be a non-empty list')
        for k, sec in enumerate(sections):
            where = f'dataset.tabs.{tid}.sections[{k}]'
            widget = sec.get('widget') if isinstance(sec, dict) else None
            if widget not in _DATASET_WIDGETS or set(sec) - _DATASET_WIDGETS[widget]:
                _fail(gid, f'{where} is one of {sorted(_DATASET_WIDGETS)} with only its own keys')
            if not isinstance(sec.get('label'), str) or not sec['label'].strip():
                _fail(gid, f'{where}.label must be a locale key')
            if widget == 'camera':
                for part, size in DATASET_CAMERA_SHAPE.items():
                    tag_ok(f'{where}.{part}', sec.get(part))
                    if len(_dataset_values(pack, sec[part])) != size:
                        _fail(gid, f"{where}.{part} needs a list of exactly {size} values, in the dial's order")
                named += 4
                continue
            tags = sec.get('tags')
            want = (2, 4) if widget == 'ribbons' else (1, 1)
            if not isinstance(tags, list) or not want[0] <= len(tags) <= want[1] or len(set(map(str, tags))) != len(tags):
                _fail(gid, f'{where}.tags must name {want[0]} to {want[1]} distinct tags')
            for tag in tags:
                tag_ok(where, tag)
            if widget == 'cards' and sec.get('size', 'big') not in _DATASET_CARD_SIZES:
                _fail(gid, f'{where}.size is one of {list(_DATASET_CARD_SIZES)}')
            if widget == 'swatches':
                src = _dataset_tag_source(pack, tags[0])
                if src['kind'] != 'list' or not all((v.get('swatch') for v in src['list']['values'])):
                    _fail(gid, f'{where} needs a dataset list whose every value carries a swatch')
            named += len(tags)
    if not named:
        _fail(gid, 'dataset.tabs name no tag')
    figure = block.get('figure')
    if figure is not None and (not isinstance(figure, str) or '/' in figure or (not figure.endswith('.txt'))):
        _fail(gid, 'dataset.figure names a .txt file beside genre.json')
    vision = block.get('vision')
    if not isinstance(vision, dict) or set(vision) != {'instruction'} or (not isinstance(vision['instruction'], str)) or (not vision['instruction'].strip()):
        _fail(gid, 'dataset.vision must carry exactly a non-empty instruction')

def _dataset_tab_tags(tab: dict) -> list[str]:
    out: list[str] = list(tab.get('tags') or []) if tab.get('all') else []
    for sec in tab.get('sections') or []:
        names = [sec[p] for p in DATASET_CAMERA_SHAPE] if sec['widget'] == 'camera' else sec['tags']
        out += [n for n in names if n not in out]
    return out

def dataset(gid: str) -> dict | None:
    _ensure()
    pack = _REGISTRY.get(gid) or _SNAPSHOT_OVERRIDES.get().get(gid) or {}
    block = pack.get('dataset')
    if not isinstance(block, dict):
        return None
    order: list[str] = []
    for tab in block['tabs']:
        for tag in _dataset_tab_tags(tab):
            if tag not in order:
                order.append(tag)
    for lst in (block.get('lists') or {}).values():
        for src in lst.get('from') or {}:
            if src not in order:
                order.append(src)
    tags: dict[str, dict] = {}
    for name in order:
        src = _dataset_tag_source(pack, name)
        if src['kind'] == 'frame':
            values = [{'key': str(e['key']), 'text': str(e.get('text') or e.get('view') or e['key']), 'label': str(e.get('view') or str(e['key']).replace('_', ' '))} for e in src['deck'] if isinstance(e, dict) and e.get('key')]
            tags[name] = {'kind': 'frame', 'label': f"dataset.deck.{name.split('.', 1)[1]}", 'values': values, 'group_of': None, 'column': None, 'from': None}
            continue
        if src['kind'] == 'list':
            lst = src['list']
            values = [{'key': v['key'], 'text': v['key'], 'label': v.get('label') or v['key'], **({'swatch': v['swatch']} if v.get('swatch') else {})} for v in lst['values']]
            tags[name] = {'kind': 'list', 'label': lst['label'], 'values': values, 'group_of': None, 'column': None, 'from': copy.deepcopy(lst.get('from')) or None}
            continue
        axis = src['axis']
        group_of = None
        if axis.get('groups'):
            group_of, values = ({}, [])
            for group in axis['groups']:
                if src['by_group']:
                    values.append({'key': str(group['label']), 'text': str(group['label']), 'label': str(group['label'])})
                for option in group.get('options') or []:
                    group_of[str(option)] = str(group['label'])
                    if not src['by_group']:
                        values.append({'key': str(option), 'text': str(option), 'label': str(option)})
            if not src['by_group']:
                group_of = None
        else:
            values = [{'key': str(o), 'text': str(o), 'label': str(o)} for o in axis.get('options') or []]
        tags[name] = {'kind': src['kind'], 'label': str(axis.get('label') or f"axis.{axis['key']}"), 'values': values, 'group_of': group_of, 'column': axis_column(axis), 'from': None}
    tabs = []
    for t in block['tabs']:
        if t.get('all'):
            tabs.append({'id': t['id'], 'label': t['label'], 'all': True, 'sections': [], 'tags': list(t.get('tags') or [])})
        else:
            tabs.append({'id': t['id'], 'label': t['label'], 'all': False, 'sections': copy.deepcopy(t['sections']), 'tags': []})
    return {'tabs': tabs, 'tags': tags, 'figure': _dataset_figure(gid, block.get('figure')), 'instruction': block['vision']['instruction']}

def _dataset_figure(gid: str, name: str | None) -> str | None:
    if not name:
        return None
    path = pack_dir(gid) / name
    if not path.is_file():
        return None
    text = path.read_text(encoding='utf-8').strip()
    return text if text.startswith('data:image/') else None
_CONDITION_LEAD_FIELDS = ('condition_lead', 'condition_lead_worn', 'condition_lead_partial', 'condition_bare')

def _validate_condition(gid: str, pack: dict) -> None:
    render = pack.get('render') or {}
    for key in _CONDITION_LEAD_FIELDS:
        if key not in render:
            continue
        value = render[key]
        if not isinstance(value, str):
            _fail(gid, f'render.{key} must be a string, got {type(value).__name__}')
        if '{' in value:
            _fail(gid, f'render.{key} is {value!r}, which reads as a template. It is a PREFIX: nothing is ever substituted into it, so a brace is composed into the rendering prompt literally')
    grammar = render.get('condition_grammar')
    if grammar is None:
        return
    if not isinstance(grammar, str) or grammar.strip().lower() not in CONDITION_GRAMMARS:
        _fail(gid, f'render.condition_grammar is {grammar!r}; it is one of {list(CONDITION_GRAMMARS)}. Absence means {DEFAULT_CONDITION_GRAMMAR!r}, which is the clothing grammar every transform in assembly._outfit_text belongs to')
_SOUL_SLOTS = ('meets', 'world', 'wants', 'tempo', 'contradiction')

def _validate_soul_table(gid: str, block_name: str, table: object, slots: tuple[str, ...]) -> None:
    if not isinstance(table, dict):
        _fail(gid, f'soul.{block_name} must be an object')
    missing_slots = [s for s in slots if s not in table]
    if missing_slots:
        _fail(gid, f'soul.{block_name} is missing slot(s) {missing_slots}')
    unknown = sorted(set(table) - set(slots))
    if unknown:
        _fail(gid, f'soul.{block_name} has unknown slot(s) {unknown} — the {len(slots)} are {list(slots)}')
    for slot in slots:
        entry = table[slot]
        if not isinstance(entry, dict):
            _fail(gid, f'soul.{block_name}.{slot} must be an object')
        if not str(entry.get('label') or '').strip():
            _fail(gid, f'soul.{block_name}.{slot}.label is missing or empty')
        default = entry.get('default')
        if not isinstance(default, dict):
            _fail(gid, f'soul.{block_name}.{slot}.default must be an object')
        for state in ('baseline', 'giving_more'):
            if not str(default.get(state) or '').strip():
                _fail(gid, f'soul.{block_name}.{slot}.default.{state} is missing or empty')

def _validate_soul(gid: str, pack: dict) -> None:
    soul = pack.get('soul')
    if not isinstance(soul, dict):
        _fail(gid, 'soul must be an object')
    if not str(soul.get('subject_label') or '').strip():
        _fail(gid, 'soul.subject_label is missing or empty')
    _validate_soul_table(gid, 'slots', soul.get('slots'), _SOUL_SLOTS)
    reach = soul.get('reach')
    if reach is not None:
        if not isinstance(reach, dict) or set(reach) - set(SOUL_REACH_USES):
            _fail(gid, f'soul.reach must be keyed by {list(SOUL_REACH_USES)}')
        for use, slots in reach.items():
            if not _text_list(slots) or set(slots) - set(_SOUL_SLOTS):
                _fail(gid, f'soul.reach.{use} must list distinct soul slots of {list(_SOUL_SLOTS)}')
_COLUMN_BEARING_AXES = (('axes', 'cards'), ('outfit_axes', 'outfits'))
_CASTING_KEYS = frozenset({'_note', 'deal_axes', 'deal_window', 'never_deal', 'worn_allowed_by_length', 'texture_allowed_by_length', 'face_ledger_in_context', 'mark_needs_asking', 'lanes', 'face_families', 'marks', 'mark_rate', 'face_extremes', 'custom_closer', 'new_age_range', 'brief_facts_only', 'looks', 'unique_first_names', 'accents', 'lane_fields_by_kind'})
CASTING_FACE_SLOTS = {'silhouette': 'face_silhouette', 'eyes': 'face_eyes', 'mouth': 'face_mouth', 'jaw': 'face_jaw', 'nose': 'face_nose'}
CASTING_LANE_FIELDS = ('meets', 'world', 'light', 'wardrobe_register', 'hands')
CASTING_LANE_REQUIRED = ('meets', 'world', 'light', 'wardrobe_register')
CASTING_DEAL_KEYS = frozenset({'lanes', 'face_families', 'marks', 'mark_rate', 'accents', 'lane_fields_by_kind', 'face_extremes'})
CASTING_LANE_KINDS = ('card_fields', 'card_person', 'card_styling', 'card_looks')
CASTING_ACCENT_KEYS = frozenset({'_note', 'rate', 'items'})
CASTING_ACCENT_ITEM_KEYS = frozenset({'key', 'kind', 'weight', 'words', 'pill', 'pill_text', 'target', 'look_slots', 'themes', 'retired', 'unless'})
CASTING_ACCENT_KINDS = ('identity', 'styling')
CASTING_MARK_KEYS = frozenset({'key', 'text', 'pill', 'words', 'asked_only'})
CASTING_ACCENT_FACE_SLOTS = ('face_hardware',)
_W2_LOOKS_KEYS = ('theme_window', 'lane_fields', 'fallback_brief', 'fallback', 'stocking_pool', 'colour_aliases', 'palette_neutrals', 'palette_metals', 'handed_axes', 'optional_hand_axes', 'palette_moves', 'bare_legwear', 'designer')
CASTING_LOOKS_KEYS = frozenset({'_note', 'count', 'note', 'otypes_by_lane', 'must_name', 'slots', 'otypes_by_axis', *_W2_LOOKS_KEYS, 'library', 'portrait_slot', 'bundles'})
CASTING_LOOKS_DEAL_KEYS = frozenset({'_note', 'otypes_by_lane', 'must_name', 'slots', 'portrait_slot', 'otypes_by_axis', 'library', *_W2_LOOKS_KEYS})
_LOOKS_LIBRARY_KEYS = frozenset({'_note', 'window', 'references', 'kinds', 'entries', 'picker', 'layers'})
_LOOKS_LIBRARY_ENTRY_KEYS = frozenset({'id', 'kind', 'style', 'cloth', 'feet', 'rating', 'name', 'pieces', 'pattern', 'fits', 'otype'})
_LOOKS_PICKER_KEYS = frozenset({'curated', 'related', 'light', 'denim', 'piece_fabrics', 'plain', 'pattern_draw', 'surface', 'companion', 'default_fabrics', 'fabric_groups', 'pairs'})
LOOK_PICKER_DRAWINGS = frozenset({'plain', 'stripe', 'check', 'tartan', 'gingham', 'dots', 'flowers', 'small_flowers', 'spots', 'diagonal', 'teardrops', 'wash', 'block'})
LOOK_PICKER_SURFACES = frozenset({'sheen', 'gloss', 'velvet'})
CASTING_LOOKS_MAX = 6
LOOKS_FALLBACK_FIELDS = ('otype', 'color', 'secondary', 'pattern', 'material', 'theme', 'legwear', 'legwear_color', 'footwear')
CASTING_LOOK_SLOT_KEYS = frozenset({'_note', 'key', 'register', 'otypes', 'from_lane', 'from_axis', 'themes', 'palettes', 'hands', 'label', 'designer', 'otype_weights'})
CASTING_LOOKS_AXIS_KEYS = frozenset({'_note', 'axis', 'rows'})
CASTING_LOOK_THEME_KEYS = frozenset({'name', 'words', 'otypes', 'hands', 'palettes', 'weight', 'group', 'metallic', 'label'})
_CASTING_KEY_RE = re.compile('^[a-z][a-z0-9_]*$')

def _validate_casting_deal(gid: str, casting: dict) -> None:
    lanes = casting.get('lanes')
    if lanes is not None:
        if not isinstance(lanes, dict) or not lanes:
            _fail(gid, 'form.casting.lanes must be a non-empty object keyed by lane')
        for key, lane in lanes.items():
            if not isinstance(key, str) or not _CASTING_KEY_RE.match(key):
                _fail(gid, f'form.casting.lanes key {key!r} must be lower-case letters, digits and _')
            if not isinstance(lane, dict) or set(lane) - set(CASTING_LANE_FIELDS) or set(CASTING_LANE_REQUIRED) - set(lane):
                _fail(gid, f'form.casting.lanes.{key} must carry {list(CASTING_LANE_REQUIRED)} and may carry no field outside {list(CASTING_LANE_FIELDS)}')
            for field in lane:
                if not isinstance(lane[field], str) or not lane[field].strip():
                    _fail(gid, f'form.casting.lanes.{key}.{field} must be non-empty text')
    by_kind = casting.get('lane_fields_by_kind')
    if by_kind is not None:
        if not isinstance(by_kind, dict) or set(by_kind) - set(CASTING_LANE_KINDS):
            _fail(gid, f'form.casting.lane_fields_by_kind must be keyed by {list(CASTING_LANE_KINDS)}')
        for kind, fields in by_kind.items():
            if not _text_list(fields) or set(fields) - set(CASTING_LANE_FIELDS):
                _fail(gid, f'form.casting.lane_fields_by_kind.{kind} must list distinct fields of {list(CASTING_LANE_FIELDS)}')
    families = casting.get('face_families')
    if families is not None:
        if not isinstance(families, dict) or not families:
            _fail(gid, 'form.casting.face_families must be a non-empty object keyed by slot')
        if lanes is None:
            _fail(gid, 'form.casting.face_families needs form.casting.lanes: the deal is one block')
        for slot, table in families.items():
            if slot not in CASTING_FACE_SLOTS:
                _fail(gid, f'form.casting.face_families slot {slot!r} is not one of {sorted(CASTING_FACE_SLOTS)}')
            if not isinstance(table, dict) or len(table) < 2:
                _fail(gid, f'form.casting.face_families.{slot} needs at least two families')
            owner: dict[str, str] = {}
            for family, words in table.items():
                if not isinstance(family, str) or not _CASTING_KEY_RE.match(family):
                    _fail(gid, f'form.casting.face_families.{slot} family {family!r} must be lower-case letters, digits and _')
                if not isinstance(words, list) or not words or (not all((isinstance(w, str) and w.strip() for w in words))):
                    _fail(gid, f'form.casting.face_families.{slot}.{family} must be a list of non-empty words')
                for word in words:
                    spot = ' '.join(word.lower().split())
                    if spot in owner and owner[spot] != family:
                        _fail(gid, f'form.casting.face_families.{slot}: {word!r} belongs to both {owner[spot]!r} and {family!r}')
                    owner[spot] = family
    extremes = casting.get('face_extremes')
    if extremes is not None:
        if not isinstance(families, dict) or not families:
            _fail(gid, 'form.casting.face_extremes needs form.casting.face_families')
        if not isinstance(extremes, dict) or {k for k in extremes if not str(k).startswith('_')} != {'limit', 'families'} or (not isinstance(extremes['limit'], int)) or isinstance(extremes['limit'], bool) or (extremes['limit'] < 1) or (not isinstance(extremes['families'], dict)) or (not extremes['families']):
            _fail(gid, 'form.casting.face_extremes is {limit, families}: a limit of at least 1 and a non-empty object of slot -> families')
        for slot, marked in extremes['families'].items():
            if slot not in families:
                _fail(gid, f'form.casting.face_extremes.families slot {slot!r} is not a face slot this pack deals')
            if not isinstance(marked, list) or not marked or (not set(marked) <= set(families[slot])):
                _fail(gid, f'form.casting.face_extremes.families.{slot} must list families of form.casting.face_families.{slot}')
            if set(families[slot]) <= set(marked):
                _fail(gid, f'form.casting.face_extremes.families.{slot} marks every family, so a re-deal would have nothing to land on')
    marks = casting.get('marks')
    rate = casting.get('mark_rate')
    if marks is not None:
        if lanes is None:
            _fail(gid, 'form.casting.marks needs form.casting.lanes: the deal is one block')
        if not isinstance(marks, list) or not marks:
            _fail(gid, 'form.casting.marks must be a non-empty list of {key, text}')
        seen: set[str] = set()
        owner: dict[str, str] = {}
        for entry in marks:
            if not isinstance(entry, dict) or not {'key', 'text'} <= set(entry) or set(entry) - CASTING_MARK_KEYS or (not isinstance(entry['key'], str)) or (not _CASTING_KEY_RE.match(entry['key'])) or (not isinstance(entry['text'], str)) or (not entry['text'].strip()):
                _fail(gid, f"form.casting.marks entries are {{key, text}}, a lower-case key and non-empty text, with optional {sorted(CASTING_MARK_KEYS - {'key', 'text'})}")
            if entry['key'] in seen:
                _fail(gid, f"form.casting.marks key {entry['key']!r} is listed twice")
            seen.add(entry['key'])
            _validate_mark_pill(gid, entry, owner)
    if rate is not None:
        if marks is None:
            _fail(gid, 'form.casting.mark_rate needs form.casting.marks')
        if isinstance(rate, bool) or not isinstance(rate, (int, float)) or (not 0 <= rate <= 1):
            _fail(gid, 'form.casting.mark_rate must be a number from 0 to 1')

def _validate_mark_pill(gid: str, entry: dict, owner: dict[str, str]) -> None:
    at = f"form.casting.marks[{entry['key']}]"
    words, pill = (entry.get('words'), entry.get('pill'))
    if words is not None:
        if not _text_list(words):
            _fail(gid, f'{at}.words must be a list of distinct lookup words')
        flat = ' '.join(entry['text'].lower().split())
        if not any((re.search(f"(?<![\\w-]){re.escape(' '.join(w.lower().split()))}(?!\\w)", flat) for w in words)):
            _fail(gid, f'{at}.text must carry one of its words, or the pill is never heard')
        for word in words:
            spot = ' '.join(word.lower().split())
            if spot in owner:
                _fail(gid, f'{at}: {word!r} is also a word of {owner[spot]!r}; one ask would name both')
            owner[spot] = entry['key']
    if pill is not None and (not isinstance(pill, str) or not pill.strip() or words is None):
        _fail(gid, f"{at}.pill is a locale key and needs the mark's words")
    if not isinstance(entry.get('asked_only', False), bool):
        _fail(gid, f'{at}.asked_only must be true or false')
    if entry.get('asked_only') and words is None:
        _fail(gid, f'{at}: an asked-only mark needs words, or nothing can ever ask for it')

def _validate_marks_beside_accents(gid: str, casting: dict) -> None:
    marks = [m for m in casting.get('marks') or [] if isinstance(m, dict)]
    accents = casting.get('accents') if isinstance(casting.get('accents'), dict) else {}
    items = [i for i in accents.get('items') or [] if isinstance(i, dict)]
    if not marks or not items:
        return
    accent_keys = {i.get('key') for i in items}
    accent_words = {' '.join(str(w).lower().split()): i.get('key') for i in items if not i.get('retired') for w in i.get('words') or []}
    for mark in marks:
        if mark.get('key') in accent_keys:
            _fail(gid, f"form.casting.marks key {mark['key']!r} is also an accent's key")
        for word in mark.get('words') or []:
            spot = ' '.join(str(word).lower().split())
            if spot in accent_words:
                _fail(gid, f"form.casting.marks[{mark['key']}]: {word!r} is also a word of the accent {accent_words[spot]!r}; one ask would name both")

def _validate_casting_looks(gid: str, pack: dict, casting: dict) -> None:
    looks = casting.get('looks')
    if looks is None:
        return
    if not isinstance(looks, dict):
        _fail(gid, 'form.casting.looks must be an object')
    unknown = set(looks) - CASTING_LOOKS_KEYS
    if 'portrait_slot' in looks and looks['portrait_slot'] not in {str(x.get('key')) for x in looks.get('slots') or [] if isinstance(x, dict)}:
        _fail(gid, f"form.casting.looks.portrait_slot {looks['portrait_slot']!r} names no slot of form.casting.looks.slots")
    if unknown:
        _fail(gid, f'form.casting.looks has unknown keys {sorted(unknown)}')
    lanes = casting.get('lanes')
    if not lanes:
        _fail(gid, 'form.casting.looks needs form.casting.lanes: the looks follow the lane')
    count = looks.get('count')
    if not isinstance(count, int) or isinstance(count, bool) or (not 1 <= count <= CASTING_LOOKS_MAX):
        _fail(gid, f'form.casting.looks.count must be a whole number from 1 to {CASTING_LOOKS_MAX}')
    note = looks.get('note')
    if not isinstance(note, str) or not note.strip():
        _fail(gid, 'form.casting.looks.note must be a locale key (non-empty text)')
    axes = {axis_column(a): a for a in pack['form'].get('outfit_axes') or [] if isinstance(a, dict)}
    otypes = {str(o) for o in (axes.get('otype') or {}).get('options') or []}
    if not otypes:
        _fail(gid, 'form.casting.looks needs an outfit axis stored in `otype` that lists its options')
    table = looks.get('otypes_by_lane')
    if not isinstance(table, dict):
        _fail(gid, 'form.casting.looks.otypes_by_lane must be an object keyed by lane')
    if set(table) != set(lanes):
        _fail(gid, f"form.casting.looks.otypes_by_lane must list exactly the pack's lanes; missing {sorted(set(lanes) - set(table))}, unknown {sorted(set(table) - set(lanes))}")
    for lane, types in table.items():
        if not isinstance(types, list) or not types or (not all((isinstance(t, str) for t in types))) or (len(set(types)) != len(types)):
            _fail(gid, f'form.casting.looks.otypes_by_lane.{lane} must be a list of distinct garment types')
        stray = sorted(set(types) - otypes)
        if stray:
            _fail(gid, f'form.casting.looks.otypes_by_lane.{lane} names types the garment-type axis lacks: {stray}')
        slots = looks.get('slots')
        need = count if slots is None else sum((1 for slot in slots if isinstance(slot, dict) and (slot.get('from_lane') or slot.get('from_axis')))) if isinstance(slots, list) else count
        if len(types) < need:
            _fail(gid, f'form.casting.looks.otypes_by_lane.{lane} lists {len(types)} types and the pack deals {need} looks to a woman from her lane')
    must = looks.get('must_name', [])
    if not isinstance(must, list) or len(set(map(str, must))) != len(must) or any((not isinstance(k, str) or k not in axes or k == 'otype' for k in must)):
        _fail(gid, 'form.casting.looks.must_name must be a list of distinct outfit axes other than the garment type')
    _validate_looks_by_axis(gid, pack, looks, otypes)
    _validate_looks_slots(gid, looks, axes, otypes, pack['form'].get('wardrobe_draw') or {})
    _validate_looks_wardrobe2(gid, looks, axes, otypes, pack['form'].get('wardrobe_draw') or {})
    if 'library' in looks:
        _validate_looks_library(gid, looks['library'])
        _validate_library_fits(gid, pack, looks, otypes)
        _validate_looks_picker(gid, looks['library'], axes)
        if not str((pack.get('prompts') or {}).get('look_design') or '').strip():
            _fail(gid, 'form.casting.looks.library is declared but the pack authors no prompts.look_design')
    if 'bundles' in looks:
        _validate_looks_bundles(gid, looks)
SET_VERSION_KEYS = frozenset({'_note', 'label', 'step', 'brief', 'ended'})
SET_VERSION_FIELDS = ('{brief}', '{title}')

def _validate_flow_versions(gid: str, block: object) -> None:
    if not isinstance(block, dict):
        _fail(gid, 'flow.versions must be an object of version kinds')
    kinds = {k: v for k, v in block.items() if k != '_note'}
    if not kinds or len(kinds) > 6:
        _fail(gid, 'flow.versions must declare 1 to 6 version kinds')
    for key, kind in kinds.items():
        if not re.fullmatch('[a-z][a-z_]{0,23}', key):
            _fail(gid, f'flow.versions key {key!r} must be a short lowercase name')
        if not isinstance(kind, dict) or set(kind) - SET_VERSION_KEYS:
            _fail(gid, f"flow.versions.{key} must hold only {sorted(SET_VERSION_KEYS - {'_note'})}")
        if not isinstance(kind.get('label'), str) or not kind['label'].strip():
            _fail(gid, f'flow.versions.{key}.label must be a locale key')
        step = kind.get('step')
        if type(step) is not int or not -3 <= step <= 3:
            _fail(gid, f'flow.versions.{key}.step must be a whole number from -3 to 3')
        brief = kind.get('brief')
        if not isinstance(brief, str) or '{brief}' not in brief:
            _fail(gid, f'flow.versions.{key}.brief must be a sentence that names {{brief}}')
        stray = set(re.findall('\\{[a-z_]+\\}', brief)) - set(SET_VERSION_FIELDS)
        if stray:
            _fail(gid, f'flow.versions.{key}.brief names fields it cannot have: {sorted(stray)}')
        ended = kind.get('ended')
        if ended is not None and (not isinstance(ended, str) or '{progression}' not in ended):
            _fail(gid, f'flow.versions.{key}.ended must be a sentence that names {{progression}}')

def set_versions(gid: str) -> dict:
    try:
        block = (_require(str(gid)).get('flow') or {}).get('versions') or {}
    except Exception:
        return {}
    return copy.deepcopy({k: v for k, v in block.items() if k != '_note' and isinstance(v, dict)})

def set_version_brief(kind: dict, source: dict) -> str:
    brief = (source.get('brief') or '').strip() or (source.get('direction') or '').strip() or (source.get('title') or '').strip()
    text = kind['brief'].replace('{title}', (source.get('title') or '').strip()).replace('{brief}', brief)
    arc = (source.get('progression') or '').strip()
    if kind.get('ended') and arc:
        text = f"{text.rstrip()} {kind['ended'].replace('{progression}', arc)}"
    return text.strip()
LOOK_BUNDLES_MAX = 8
LOOK_BUNDLE_LOOKS_MAX = 12

def _validate_looks_bundles(gid: str, looks: dict) -> None:
    bundles = looks.get('bundles')
    library = looks.get('library')
    if not isinstance(library, dict):
        _fail(gid, 'form.casting.looks.bundles needs form.casting.looks.library: a bundle names its kinds')
    kinds = set(library.get('kinds') or [])
    if not isinstance(bundles, list) or not bundles or len(bundles) > LOOK_BUNDLES_MAX:
        _fail(gid, f'form.casting.looks.bundles must be a list of 1 to {LOOK_BUNDLES_MAX} bundles')
    labels: set[str] = set()
    for bundle in bundles:
        if not isinstance(bundle, dict) or set(bundle) - {'_note', 'label', 'looks'}:
            _fail(gid, 'form.casting.looks.bundles holds a bundle that is not {label, looks}')
        label = bundle.get('label')
        if not isinstance(label, str) or not label.strip() or label in labels:
            _fail(gid, 'form.casting.looks.bundles: every bundle needs its own label (a locale key)')
        labels.add(label)
        names = bundle.get('looks')
        if not isinstance(names, list) or not 1 <= len(names) <= LOOK_BUNDLE_LOOKS_MAX or (not all((isinstance(n, str) for n in names))):
            _fail(gid, f'form.casting.looks.bundles.{label}.looks must list 1 to {LOOK_BUNDLE_LOOKS_MAX} library kinds')
        stray = sorted(set(names) - kinds)
        if stray:
            _fail(gid, f'form.casting.looks.bundles.{label} names kinds the library lacks: {stray}')

def _text_list(value: object) -> bool:
    return isinstance(value, list) and bool(value) and all((isinstance(v, str) and v.strip() for v in value)) and (len(set(value)) == len(value))

def _validate_looks_library(gid: str, block: object) -> None:
    if not isinstance(block, dict):
        _fail(gid, 'form.casting.looks.library must be an object')
    stray = set(block) - _LOOKS_LIBRARY_KEYS
    if stray:
        _fail(gid, f'form.casting.looks.library has unknown keys {sorted(stray)}')
    for key, default in (('window', 24), ('references', 3)):
        value = block.get(key, default)
        if type(value) is not int or value < 1:
            _fail(gid, f'form.casting.looks.library.{key} is {value!r}; it must be a positive integer')
    kinds = block.get('kinds')
    if not isinstance(kinds, list) or not kinds or (not all((isinstance(k, str) and re.fullmatch('[a-z][a-z ]{0,23}', k) for k in kinds))) or (len(set(kinds)) != len(kinds)):
        _fail(gid, 'form.casting.looks.library.kinds must be a list of distinct short lowercase names')
    entries = block.get('entries')
    if not isinstance(entries, list) or not entries:
        _fail(gid, 'form.casting.looks.library.entries must be a non-empty list')
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            _fail(gid, 'form.casting.looks.library.entries holds a non-object')
        stray = set(entry) - _LOOKS_LIBRARY_ENTRY_KEYS
        if stray:
            _fail(gid, f'form.casting.looks.library entry has unknown keys {sorted(stray)}')
        eid = entry.get('id')
        if not isinstance(eid, str) or not re.fullmatch('[a-z0-9_]{1,16}', eid) or eid in seen:
            _fail(gid, f'form.casting.looks.library entry id {eid!r} must be a unique short id')
        seen.add(eid)
        if entry.get('kind') not in kinds:
            _fail(gid, f"form.casting.looks.library entry {eid} has kind {entry.get('kind')!r}, which `kinds` does not list")
        for key in ('style', 'cloth', 'feet'):
            if not isinstance(entry.get(key), str) or not entry[key].strip():
                _fail(gid, f'form.casting.looks.library entry {eid} needs a non-empty `{key}`')
    empty = [k for k in kinds if not any((e.get('kind') == k for e in entries))]
    if empty:
        _fail(gid, f'form.casting.looks.library.kinds {empty} have no entry')
    if 'layers' in block:
        layers = block['layers']
        if not isinstance(layers, dict) or set(layers) - {'_note', 'pieces', 'kinds'} or type(layers.get('pieces')) is not int or (not 4 <= layers['pieces'] <= 8) or (not isinstance(layers.get('kinds'), list)) or (not all((k in kinds for k in layers['kinds']))) or (len(set(layers['kinds'])) != len(layers['kinds'])):
            _fail(gid, 'form.casting.looks.library.layers needs `pieces` (4 to 8) and `kinds`, a list of distinct kinds the library lists')

def _validate_library_fits(gid: str, pack: dict, looks: dict, otypes: set[str]) -> None:
    entries = [e for e in looks['library'].get('entries') or [] if isinstance(e, dict)]
    for entry in entries:
        if 'otype' in entry and entry['otype'] not in otypes:
            _fail(gid, f"form.casting.looks.library entry {entry.get('id')} otype {entry['otype']!r} is no garment type")
    if looks.get('portrait_slot') and (not all((e.get('otype') for e in entries))):
        _fail(gid, 'form.casting.looks.library is read by a portrait_slot and every entry needs an `otype`')
    if not any(('fits' in e for e in entries)):
        return
    table = looks.get('otypes_by_axis')
    axis = table.get('axis') if isinstance(table, dict) else None
    card_axes = {str(a.get('key')): a for a in pack['form'].get('axes') or [] if isinstance(a, dict)}
    if axis not in card_axes:
        _fail(gid, 'form.casting.looks.library entries carry `fits` and the pack keys its looks by no card axis (otypes_by_axis)')
    offered = [str(o) for o in card_axes[axis].get('options') or []]
    fitted: set[str] = set()
    for entry in entries:
        fits = entry.get('fits')
        if not _text_list(fits) or set(fits) - set(offered):
            _fail(gid, f"form.casting.looks.library entry {entry.get('id')} needs `fits`, a list of distinct {axis} options")
        fitted |= set(fits)
    bare = [o for o in offered if o not in fitted]
    if bare:
        _fail(gid, f'form.casting.looks.library fits no look to {axis} {bare}')

def _validate_looks_picker(gid: str, block: dict, axes: dict) -> None:
    colours = set((axes.get('color') or {}).get('options') or [])
    patterns = set((axes.get('pattern') or {}).get('options') or [])
    fabrics = set((axes.get('material') or {}).get('options') or [])
    kinds = list(block.get('kinds') or [])
    for entry in block.get('entries') or []:
        eid = entry.get('id')
        if 'name' in entry and (not isinstance(entry['name'], str) or not entry['name'].strip()):
            _fail(gid, f'form.casting.looks.library entry {eid} has an empty `name`')
        if 'pattern' in entry and entry['pattern'] not in patterns:
            _fail(gid, f"form.casting.looks.library entry {eid} pattern {entry['pattern']!r} is no pattern option")
        pieces = entry.get('pieces')
        if pieces is None:
            continue
        if not isinstance(pieces, list) or not pieces:
            _fail(gid, f'form.casting.looks.library entry {eid} needs a non-empty `pieces` list')
        for piece in pieces:
            if not isinstance(piece, dict) or set(piece) - {'garment', 'color', 'fabric'} or (not str(piece.get('garment') or '').strip()):
                _fail(gid, f'form.casting.looks.library entry {eid} has a malformed piece {piece!r}')
            if piece.get('color') not in colours:
                _fail(gid, f"form.casting.looks.library entry {eid} piece colour {piece.get('color')!r} is no colour option")
            if 'fabric' in piece and piece['fabric'] not in fabrics:
                _fail(gid, f"form.casting.looks.library entry {eid} piece fabric {piece['fabric']!r} is no material option")
    picker = block.get('picker')
    if picker is None:
        return
    if not isinstance(picker, dict) or set(picker) - _LOOKS_PICKER_KEYS:
        _fail(gid, f'form.casting.looks.library.picker must be an object of {sorted(_LOOKS_PICKER_KEYS)}')
    curated = picker.get('curated') or {}
    if set(curated) != set(kinds):
        _fail(gid, "form.casting.looks.library.picker.curated must name exactly the library's kinds")
    for kind, row in curated.items():
        if not set(row.get('solids') or []) <= colours or not row.get('solids'):
            _fail(gid, f'form.casting.looks.library.picker.curated.{kind}.solids must be colour options')
        if not set(row.get('prints') or []) <= patterns:
            _fail(gid, f'form.casting.looks.library.picker.curated.{kind}.prints must be pattern options')
    for kind, others in (picker.get('related') or {}).items():
        if kind not in kinds or not set(others) <= set(kinds) or kind in others:
            _fail(gid, f'form.casting.looks.library.picker.related.{kind} must name other library kinds')
    if not set(picker.get('light') or []) <= colours:
        _fail(gid, 'form.casting.looks.library.picker.light must be colour options')
    for main, seconds in (picker.get('pairs') or {}).items():
        if main not in colours or not _text_list(seconds) or (not set(seconds) <= colours) or (main in seconds):
            _fail(gid, f'form.casting.looks.library.picker.pairs.{main} must list other colour options')
    denim = picker.get('denim') or {}
    if denim:
        if denim.get('fabric') not in fabrics:
            _fail(gid, 'form.casting.looks.library.picker.denim.fabric must be a material option')
        for top, washes in (denim.get('washes') or {}).items():
            if top not in colours or not set(washes) <= colours:
                _fail(gid, f'form.casting.looks.library.picker.denim.washes.{top} must be colour options')
        if not set(denim.get('wash_names') or {}) <= colours:
            _fail(gid, 'form.casting.looks.library.picker.denim.wash_names must be keyed by colour options')
    for row in picker.get('piece_fabrics') or []:
        if not row.get('words') or not set(row.get('fabrics') or []) <= fabrics:
            _fail(gid, 'form.casting.looks.library.picker.piece_fabrics rows need words and material options')
    if picker.get('plain') is not None and picker['plain'] not in patterns:
        _fail(gid, 'form.casting.looks.library.picker.plain must be a pattern option')
    draw = picker.get('pattern_draw') or {}
    if draw and (set(draw) != patterns or not set(draw.values()) <= LOOK_PICKER_DRAWINGS):
        _fail(gid, f'form.casting.looks.library.picker.pattern_draw must map every pattern option to one of {sorted(LOOK_PICKER_DRAWINGS)}')
    surface = picker.get('surface') or {}
    if not set(surface) <= fabrics or not set(surface.values()) <= LOOK_PICKER_SURFACES:
        _fail(gid, f'form.casting.looks.library.picker.surface maps material options to {sorted(LOOK_PICKER_SURFACES)}')
    companion = picker.get('companion') or {}
    named = [companion.get('on_light'), companion.get('on_dark'), *(companion.get('by_colour') or {}).keys(), *(companion.get('by_colour') or {}).values()]
    if companion and (not all((c in colours for c in named if c is not None))):
        _fail(gid, 'form.casting.looks.library.picker.companion must name colour options')
    if not set(picker.get('default_fabrics') or []) <= fabrics:
        _fail(gid, 'form.casting.looks.library.picker.default_fabrics must be material options')
    for group in picker.get('fabric_groups') or []:
        if not isinstance(group, dict) or not isinstance(group.get('name'), str) or (not group['name'].strip()) or (not group.get('fabrics')) or (not set(group['fabrics']) <= fabrics):
            _fail(gid, 'form.casting.looks.library.picker.fabric_groups need a name and material options')

def _validate_looks_wardrobe2(gid: str, looks: dict, axes: dict, otypes: set[str], draw: dict) -> None:
    colours = {str(o) for o in (axes.get('color') or {}).get('options') or []}
    legwear_colours = {str(o) for o in (axes.get('legwear_color') or {}).get('options') or []}
    dealt = {str(k) for k in draw.get('deal_axes') or []}
    window = looks.get('theme_window')
    if window is not None and (isinstance(window, bool) or not isinstance(window, int) or window < 1):
        _fail(gid, 'form.casting.looks.theme_window must be a positive whole number')
    fields = looks.get('lane_fields')
    if fields is not None and (not _text_list(fields) or set(fields) - set(CASTING_LANE_FIELDS)):
        _fail(gid, f'form.casting.looks.lane_fields must list distinct fields of {list(CASTING_LANE_FIELDS)}')
    legwear = {str(o) for o in (axes.get('legwear') or {}).get('options') or []}
    for key, pool in (('palette_neutrals', colours), ('palette_metals', colours), ('stocking_pool', legwear_colours), ('bare_legwear', legwear)):
        value = looks.get(key)
        if value is None:
            continue
        if not _text_list(value) or set(value) - pool:
            _fail(gid, f'form.casting.looks.{key} must list distinct options of its colour axis')
    aliases = looks.get('colour_aliases')
    if aliases is not None:
        if not isinstance(aliases, dict) or not all((isinstance(k, str) and k.strip() and (v in colours) for k, v in aliases.items())):
            _fail(gid, 'form.casting.looks.colour_aliases maps a phrase to a colour option')
    handed = looks.get('handed_axes')
    if handed is not None:
        if not _text_list(handed) or any((a not in axes or a in dealt or a in ('otype', 'color') for a in handed)):
            _fail(gid, 'form.casting.looks.handed_axes must list outfit axes the draw does not deal')
    optional = looks.get('optional_hand_axes')
    if optional is not None and (not _text_list(optional) or set(optional) - set(handed or [])):
        _fail(gid, 'form.casting.looks.optional_hand_axes must be a subset of handed_axes')
    designer = looks.get('designer')
    if designer is not None:
        if not isinstance(designer, dict) or set(designer) - {'_note', 'dress_label'} or (not isinstance(designer.get('dress_label'), str)) or (not designer['dress_label'].strip()):
            _fail(gid, 'form.casting.looks.designer holds {dress_label}, a pack locale key')
    moves = looks.get('palette_moves')
    if moves is not None and (not _text_list(moves)):
        _fail(gid, 'form.casting.looks.palette_moves must be a list of distinct sentences')
    template = looks.get('fallback_brief')
    fallback = looks.get('fallback')
    if (template is None) != (fallback is None):
        _fail(gid, 'form.casting.looks.fallback_brief and fallback come together')
    if template is not None:
        if not isinstance(template, str) or not template.strip():
            _fail(gid, 'form.casting.looks.fallback_brief must be non-empty text')
        used = set(re.findall('\\{(\\w+)\\}', template))
        unknown = used - set(LOOKS_FALLBACK_FIELDS)
        if unknown or 'otype' not in used:
            _fail(gid, f'form.casting.looks.fallback_brief may use {list(LOOKS_FALLBACK_FIELDS)} and must use {{otype}}; unknown {sorted(unknown)}')
        if not isinstance(fallback, dict) or set(fallback) - {'_note', 'material', 'material_by_otype', 'legwear', 'footwear'}:
            _fail(gid, 'form.casting.looks.fallback holds material, material_by_otype, legwear, footwear')
        for key in ('material', 'legwear', 'footwear'):
            options = {str(o) for o in (axes.get(key) or {}).get('options') or []}
            if fallback.get(key) not in options:
                _fail(gid, f'form.casting.looks.fallback.{key} must be an option of {key}')
        by_type = fallback.get('material_by_otype', {})
        materials = {str(o) for o in (axes.get('material') or {}).get('options') or []}
        if not isinstance(by_type, dict) or set(by_type) - otypes or (not all((v in materials for v in by_type.values()))):
            _fail(gid, 'form.casting.looks.fallback.material_by_otype maps garment types to materials')

def _validate_casting_accents(gid: str, pack: dict, casting: dict) -> None:
    accents = casting.get('accents')
    if accents is None:
        return
    if not casting.get('lanes'):
        _fail(gid, 'form.casting.accents needs form.casting.lanes: the deal is one block')
    if not isinstance(accents, dict) or set(accents) - CASTING_ACCENT_KEYS:
        _fail(gid, f'form.casting.accents holds {sorted(CASTING_ACCENT_KEYS)}')
    rate = accents.get('rate')
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or (not 0 <= rate <= 1):
        _fail(gid, 'form.casting.accents.rate must be a number from 0 to 1')
    items = accents.get('items')
    if not isinstance(items, list) or not items:
        _fail(gid, 'form.casting.accents.items must be a non-empty list')
    card_axes = {a['key']: {str(o) for o in a.get('options') or []} for a in pack['form']['axes']}
    looks = casting.get('looks') if isinstance(casting.get('looks'), dict) else {}
    slots = [s for s in looks.get('slots') or [] if isinstance(s, dict)]
    slot_keys = {s.get('key') for s in slots}
    themes = {t.get('name') for s in slots for t in s.get('themes') or [] if isinstance(t, dict)}
    keys: set[str] = set()
    owner: dict[str, str] = {}
    for index, item in enumerate(items):
        at = f'form.casting.accents.items[{index}]'
        if not isinstance(item, dict) or set(item) - CASTING_ACCENT_ITEM_KEYS:
            _fail(gid, f'{at} holds only {sorted(CASTING_ACCENT_ITEM_KEYS)}')
        key = item.get('key')
        if not isinstance(key, str) or not _CASTING_KEY_RE.match(key) or key in keys:
            _fail(gid, f'{at}.key must be a distinct lower-case identifier')
        keys.add(key)
        if item.get('kind') not in CASTING_ACCENT_KINDS:
            _fail(gid, f'{at}.kind must be one of {list(CASTING_ACCENT_KINDS)}')
        weight = item.get('weight', 1)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight <= 0:
            _fail(gid, f'{at}.weight must be a number above 0')
        words = item.get('words')
        if not _text_list(words):
            _fail(gid, f'{at}.words must be a list of distinct lookup words')
        if not isinstance(item.get('retired', False), bool):
            _fail(gid, f'{at}.retired must be true or false')
        unless = item.get('unless')
        if unless is not None:
            if not isinstance(unless, dict) or not unless or any((a not in card_axes or not _text_list(v) or set(v) - card_axes[a] for a, v in unless.items())):
                _fail(gid, f'{at}.unless maps card axes to some of their options')
        if item.get('retired'):
            if item.get('pill') is not None:
                _fail(gid, f'{at}: a retired detail offers no pill')
            continue
        for word in words:
            spot = ' '.join(word.lower().split())
            if spot in owner:
                _fail(gid, f'{at}: {word!r} is also a word of {owner[spot]!r}; one ask would name both')
            owner[spot] = key
        pill, pill_text = (item.get('pill'), item.get('pill_text'))
        if (pill is None) != (pill_text is None):
            _fail(gid, f'{at}.pill and pill_text come together')
        if pill is not None:
            if not isinstance(pill, str) or not pill.strip() or (not isinstance(pill_text, str)):
                _fail(gid, f'{at}.pill is a locale key and pill_text the sentence it writes')
            flat = ' '.join(pill_text.lower().split())
            if not any((re.search(f"(?<![\\w-]){re.escape(' '.join(w.lower().split()))}(?!\\w)", flat) for w in words)):
                _fail(gid, f'{at}.pill_text must carry one of its words, or the deal never hears the pill')
        target = item.get('target')
        if not isinstance(target, dict):
            _fail(gid, f'{at}.target must be an object')
        kinds = [k for k in ('face_slot', 'axis', 'accessories') if k in target]
        if len(kinds) != 1:
            _fail(gid, f'{at}.target takes exactly one of face_slot, axis, accessories')
        if item['kind'] == 'identity':
            if 'accessories' in target:
                _fail(gid, f'{at}: an identity accent writes a face slot or narrows a card axis')
            if 'face_slot' in target:
                if target['face_slot'] not in CASTING_ACCENT_FACE_SLOTS or not _text_list(target.get('variants')):
                    _fail(gid, f'{at}.target.face_slot is one of {list(CASTING_ACCENT_FACE_SLOTS)} with a list of variants')
            else:
                axis = target['axis']
                if axis not in (casting.get('deal_axes') or []):
                    _fail(gid, f'{at}.target.axis must be an axis form.casting deals')
                options = target.get('options')
                if not _text_list(options) or set(options) - card_axes.get(axis, set()):
                    _fail(gid, f'{at}.target.options must be options of {axis}')
            if item.get('look_slots') is not None or item.get('themes') is not None:
                _fail(gid, f'{at}: look_slots and themes belong to a styling accent')
        else:
            if not _text_list(target.get('accessories')):
                _fail(gid, f"{at}: a styling accent's target is {{accessories: [variant, ...]}}")
            look_slots = item.get('look_slots')
            if not _text_list(look_slots) or set(look_slots) - slot_keys:
                _fail(gid, f'{at}.look_slots must list slots form.casting.looks declares')
            named = item.get('themes')
            if named is not None and (not _text_list(named) or set(named) - themes):
                _fail(gid, f'{at}.themes must list themes form.casting.looks declares')

def _validate_looks_by_axis(gid: str, pack: dict, looks: dict, otypes: set[str]) -> None:
    table = looks.get('otypes_by_axis')
    slots = looks.get('slots') if isinstance(looks.get('slots'), list) else []
    readers = sum((1 for slot in slots if isinstance(slot, dict) and slot.get('from_axis')))
    if table is None:
        if readers:
            _fail(gid, 'a slot declares from_axis and form.casting.looks.otypes_by_axis is absent')
        return
    if not isinstance(table, dict):
        _fail(gid, 'form.casting.looks.otypes_by_axis must be an object')
    unknown = set(table) - CASTING_LOOKS_AXIS_KEYS
    if unknown:
        _fail(gid, f'form.casting.looks.otypes_by_axis has unknown keys {sorted(unknown)}')
    if not readers:
        _fail(gid, 'form.casting.looks.otypes_by_axis is read by no slot: give a slot from_axis')
    card_axes = {str(a.get('key')): a for a in pack['form'].get('axes') or [] if isinstance(a, dict)}
    axis = table.get('axis')
    if not isinstance(axis, str) or axis not in card_axes:
        _fail(gid, f"form.casting.looks.otypes_by_axis.axis {axis!r} is not one of this pack's card axes")
    offered = {str(o) for o in card_axes[axis].get('options') or []}
    rows_ = table.get('rows')
    if not isinstance(rows_, dict) or not rows_:
        _fail(gid, 'form.casting.looks.otypes_by_axis.rows must be a non-empty object keyed by options of its axis')
    stray = sorted(set(rows_) - offered)
    if stray:
        _fail(gid, f'form.casting.looks.otypes_by_axis.rows names values {axis!r} does not offer: {stray}')
    missing = sorted(offered - set(rows_))
    if missing:
        _fail(gid, f'form.casting.looks.otypes_by_axis.rows lacks values {axis!r} offers: {missing}')
    for value, types in rows_.items():
        where = f'form.casting.looks.otypes_by_axis.rows.{value}'
        if not isinstance(types, list) or not types or (not all((isinstance(t, str) for t in types))) or (len(set(types)) != len(types)):
            _fail(gid, f'{where} must be a list of distinct garment types')
        bad = sorted(set(types) - otypes)
        if bad:
            _fail(gid, f'{where} names types the garment-type axis lacks: {bad}')
        if len(types) < readers:
            _fail(gid, f'{where} lists {len(types)} types and {readers} slots read it')

def _named_otypes(text: str, otypes: set[str], axes: dict) -> set[str]:
    elsewhere = {str(o).lower() for column, axis in axes.items() if column != 'otype' for o in axis.get('options') or []}
    flat = ' '.join(str(text or '').lower().split())
    return {o for o in otypes if o.lower() not in elsewhere and re.search(f'\\b{re.escape(o.lower())}\\b', flat)}

def _validate_looks_slots(gid: str, looks: dict, axes: dict, otypes: set[str], draw: dict | None=None) -> None:
    draw = draw or {}
    dealt_axes = {str(k) for k in draw.get('deal_axes') or []}
    never = {str(k): {str(o) for o in v} for k, v in (draw.get('never_deal') or {}).items()}
    handed = {str(k) for k in looks.get('handed_axes') or []}
    slots = looks.get('slots')
    if slots is None:
        return
    if not isinstance(slots, list) or not slots or len(slots) > CASTING_LOOKS_MAX:
        _fail(gid, f'form.casting.looks.slots must be a list of 1 to {CASTING_LOOKS_MAX} slots')
    if looks.get('count') != len(slots):
        _fail(gid, 'form.casting.looks.count must equal the number of form.casting.looks.slots')
    seen_keys: set[str] = set()
    seen_themes: set[str] = set()
    for index, slot in enumerate(slots):
        where = f'form.casting.looks.slots[{index}]'
        if not isinstance(slot, dict):
            _fail(gid, f'{where} must be an object')
        unknown = set(slot) - CASTING_LOOK_SLOT_KEYS
        if unknown:
            _fail(gid, f'{where} has unknown keys {sorted(unknown)}')
        key = slot.get('key')
        if not isinstance(key, str) or not _CASTING_KEY_RE.match(key) or key in seen_keys:
            _fail(gid, f'{where}.key must be a distinct lower-case identifier')
        seen_keys.add(key)
        register = slot.get('register')
        if not isinstance(register, str) or not register.strip():
            _fail(gid, f'{where}.register must be non-empty text the writer reads')
        named = _named_otypes(register, otypes, axes)
        if named:
            _fail(gid, f'{where}.register names garment types {sorted(named)}: a brief that echoes it names a second look')
        from_lane = slot.get('from_lane', False)
        if not isinstance(from_lane, bool):
            _fail(gid, f'{where}.from_lane must be true or false')
        from_axis = slot.get('from_axis', False)
        if not isinstance(from_axis, bool):
            _fail(gid, f'{where}.from_axis must be true or false')
        types = slot.get('otypes')
        if [from_lane, from_axis, types is not None].count(True) != 1:
            _fail(gid, f'{where} takes its garment types from exactly one of `otypes`, `from_lane` and `from_axis`')
        if from_axis and slot.get('themes') is not None:
            _fail(gid, f"{where} reads its types from the card's axis and takes no themes")
        if types is not None:
            if not isinstance(types, list) or not types or (not all((isinstance(t, str) for t in types))) or (len(set(types)) != len(types)):
                _fail(gid, f'{where}.otypes must be a list of distinct garment types')
            stray = sorted(set(types) - otypes)
            if stray:
                _fail(gid, f'{where}.otypes names types the garment-type axis lacks: {stray}')
        _validate_look_hands(gid, f'{where}', slot.get('hands'), axes, dealt_axes, handed, never)
        _validate_look_palettes(gid, where, slot.get('palettes'), axes, draw, looks, metallic=False)
        if slot.get('label') is not None and (not isinstance(slot['label'], str) or not slot['label'].strip()):
            _fail(gid, f'{where}.label must be a locale key (non-empty text)')
        if not isinstance(slot.get('designer', False), bool):
            _fail(gid, f'{where}.designer must be true or false')
        if slot.get('designer') and (not slot.get('themes')) and (not slot.get('otypes')):
            _fail(gid, f'{where}: a slot the designer shows without themes must declare its own otypes')
        weights = slot.get('otype_weights')
        if weights is not None:
            own = set(slot.get('otypes') or [])
            if not isinstance(weights, dict) or not weights or set(weights) - own or (not all((isinstance(w, (int, float)) and (not isinstance(w, bool)) and (w > 0) for w in weights.values()))):
                _fail(gid, f"{where}.otype_weights maps the slot's own otypes to numbers above 0")
        themes = slot.get('themes')
        if themes is None:
            continue
        if not isinstance(themes, list) or not themes:
            _fail(gid, f'{where}.themes must be a non-empty list of themes')
        for t_index, theme in enumerate(themes):
            at = f'{where}.themes[{t_index}]'
            if not isinstance(theme, dict):
                _fail(gid, f'{at} must be an object')
            unknown = set(theme) - CASTING_LOOK_THEME_KEYS
            if unknown:
                _fail(gid, f'{at} has unknown keys {sorted(unknown)}')
            name = theme.get('name')
            if not isinstance(name, str) or not name.strip() or name in seen_themes:
                _fail(gid, f'{at}.name must be distinct non-empty text')
            seen_themes.add(name)
            words = theme.get('words')
            if not isinstance(words, list) or not words or (not all((isinstance(w, str) and w.strip() for w in words))):
                _fail(gid, f'{at}.words must be a list of non-empty lookup words')
            flat = ' '.join(name.lower().split())
            if not any((re.search(f"(?<![\\w-]){re.escape(' '.join(w.lower().split()))}(?![\\w-])", flat) for w in words)):
                _fail(gid, f'{at}.name must carry one of its own words, so a brief that names the theme as dealt passes its own check')
            own = theme.get('otypes')
            if own is not None:
                if not isinstance(own, list) or not own or (not all((isinstance(t, str) for t in own))) or (len(set(own)) != len(own)):
                    _fail(gid, f'{at}.otypes must be a list of distinct garment types')
                if types is None:
                    _fail(gid, f"{at}.otypes needs its slot's own `otypes` to draw from")
                stray = sorted(set(own) - set(types))
                if stray:
                    _fail(gid, f'{at}.otypes names types its slot does not offer: {stray}')
            allowed = set(own or types or ())
            named = _named_otypes(' '.join([name, *words]), otypes, axes) - allowed
            if named:
                _fail(gid, f'{at} names garment types {sorted(named)} outside its own: a brief that names the theme names a second look')
            _validate_look_hands(gid, at, theme.get('hands'), axes, dealt_axes, handed, never)
            _validate_look_palettes(gid, at, theme.get('palettes'), axes, draw, looks, metallic=theme.get('metallic', False))
            weight = theme.get('weight', 1)
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or weight <= 0:
                _fail(gid, f'{at}.weight must be a number above 0')
            if not isinstance(theme.get('metallic', False), bool):
                _fail(gid, f'{at}.metallic must be true or false')
            group = theme.get('group')
            if group is not None and (not isinstance(group, str) or not group.strip()):
                _fail(gid, f'{at}.group must be a locale key (non-empty text)')
            label = theme.get('label')
            if label is not None and (not isinstance(label, str) or not label.strip()):
                _fail(gid, f'{at}.label must be a locale key (non-empty text)')

def _validate_look_hands(gid: str, at: str, narrow: object, axes: dict, dealt_axes: set[str], handed: set[str], never: dict[str, set[str]]) -> None:
    if narrow is None:
        return
    if not isinstance(narrow, dict) or not narrow:
        _fail(gid, f'{at}.hands must be a non-empty object keyed by an axis the wardrobe draw deals or the looks block hands')
    for axis, values in narrow.items():
        if axis not in dealt_axes and axis not in handed:
            _fail(gid, f'{at}.hands names {axis!r}, which form.wardrobe_draw does not deal and form.casting.looks.handed_axes does not list')
        if not isinstance(values, list) or not values or (not all((isinstance(v, str) for v in values))) or (len(set(values)) != len(values)):
            _fail(gid, f'{at}.hands.{axis} must be a list of distinct options')
        offered = {str(o) for o in (axes.get(axis) or {}).get('options') or []}
        stray = sorted(set(values) - offered)
        if stray:
            _fail(gid, f'{at}.hands.{axis} names options the axis lacks: {stray}')
        held = sorted(set(values) & never.get(axis, set()))
        if held:
            _fail(gid, f'{at}.hands.{axis} names options the draw never deals: {held}')

def _validate_look_palettes(gid: str, at: str, palettes: object, axes: dict, draw: dict, looks: dict, *, metallic: bool) -> None:
    if palettes is None:
        return
    if not isinstance(palettes, list) or not palettes:
        _fail(gid, f'{at}.palettes must be a non-empty list of [dominant, secondary, accent]')
    offered = {str(o) for o in (axes.get('color') or {}).get('options') or []}
    never = {str(o) for o in (draw.get('never_deal') or {}).get('color') or []}
    metals = {str(m) for m in looks.get('palette_metals') or []}
    seen: set[tuple[str, ...]] = set()
    for row in palettes:
        if not isinstance(row, list) or len(row) != 3 or (not all((isinstance(c, str) for c in row))):
            _fail(gid, f'{at}.palettes rows are [dominant, secondary, accent], three colours')
        bad = sorted(set(row) - offered)
        if bad:
            _fail(gid, f'{at}.palettes {row} names colours the colour axis lacks: {bad}')
        held = sorted(set(row) & never)
        if held:
            _fail(gid, f'{at}.palettes {row} names colours the draw never deals: {held}')
        if not metallic and set(row[:2]) & metals:
            _fail(gid, f'{at}.palettes {row} leads with a metal; a metal is an accent unless the theme declares `metallic`')
        if tuple(row) in seen:
            _fail(gid, f'{at}.palettes lists {row} twice')
        seen.add(tuple(row))

def _validate_casting(gid: str, pack: dict) -> None:
    casting = pack['form'].get('casting')
    if casting is None:
        return
    if not isinstance(casting, dict):
        _fail(gid, 'form.casting must be an object')
    unknown = set(casting) - _CASTING_KEYS
    if unknown:
        _fail(gid, f'form.casting has unknown keys {sorted(unknown)}')
    options = {axis['key']: set(axis.get('options') or []) for axis in pack['form']['axes']}
    for key in casting.get('deal_axes') or []:
        if key not in options:
            _fail(gid, f"form.casting deals {key!r}, which is not one of this pack's axes")
    for key, values in (casting.get('never_deal') or {}).items():
        stray = set(values) - options.get(key, set())
        if stray:
            _fail(gid, f'form.casting.never_deal.{key} names options the axis lacks: {sorted(stray)}')
    for table, axis in (('worn_allowed_by_length', 'hair_worn'), ('texture_allowed_by_length', 'hair_texture')):
        for length, allowed in (casting.get(table) or {}).items():
            if length not in options.get('hair_length', set()):
                _fail(gid, f'form.casting.{table} names length {length!r}, which is not an option')
            stray = set(allowed) - options.get(axis, set())
            if stray:
                _fail(gid, f'form.casting.{table}.{length} names options {axis} lacks: {sorted(stray)}')
    window = casting.get('deal_window', 24)
    if not isinstance(window, int) or isinstance(window, bool) or window < 1:
        _fail(gid, 'form.casting.deal_window must be a positive whole number')
    if not isinstance(casting.get('face_ledger_in_context', True), bool):
        _fail(gid, 'form.casting.face_ledger_in_context must be true or false')
    if not isinstance(casting.get('custom_closer', False), bool):
        _fail(gid, 'form.casting.custom_closer must be true or false')
    if not isinstance(casting.get('unique_first_names', False), bool):
        _fail(gid, 'form.casting.unique_first_names must be true or false')
    if not isinstance(casting.get('brief_facts_only', False), bool):
        _fail(gid, 'form.casting.brief_facts_only must be true or false')
    if 'new_age_range' in casting:
        span = casting['new_age_range']
        ages = pack['form'].get('age_options') or []
        if not (isinstance(span, list) and len(span) == 2 and all((isinstance(a, int) and (not isinstance(a, bool)) for a in span)) and (span[0] <= span[1]) and (span[0] in ages) and (span[1] in ages)):
            _fail(gid, 'form.casting.new_age_range must be [low, high], both in age_options, low <= high')
    words = casting.get('mark_needs_asking', [])
    if not isinstance(words, list) or not all((isinstance(w, str) and w.strip() for w in words)):
        _fail(gid, 'form.casting.mark_needs_asking must be a list of non-empty words')
    _validate_casting_deal(gid, casting)
    _validate_casting_looks(gid, pack, casting)
    _validate_casting_accents(gid, pack, casting)
    _validate_marks_beside_accents(gid, casting)
_WARDROBE_DRAW_KEYS = frozenset({'_note', 'deal_axes', 'deal_window', 'per_axis', 'always', 'never_deal', 'moves'})

def _validate_wardrobe_draw(gid: str, pack: dict) -> None:
    draw = pack['form'].get('wardrobe_draw')
    if draw is None:
        return
    if not isinstance(draw, dict):
        _fail(gid, 'form.wardrobe_draw must be an object')
    unknown = set(draw) - _WARDROBE_DRAW_KEYS
    if unknown:
        _fail(gid, f'form.wardrobe_draw has unknown keys {sorted(unknown)}')
    options = {axis_column(axis): set(axis.get('options') or []) for axis in pack['form'].get('outfit_axes') or [] if isinstance(axis, dict)}
    for key in draw.get('deal_axes') or []:
        if key not in options:
            _fail(gid, f"form.wardrobe_draw deals {key!r}, which is not one of this pack's outfit axes")
    for table in ('always', 'never_deal'):
        for key, values in (draw.get(table) or {}).items():
            stray = set(values) - options.get(key, set())
            if stray:
                _fail(gid, f'form.wardrobe_draw.{table}.{key} names options the axis lacks: {sorted(stray)}')
    for field, default in (('deal_window', 24), ('per_axis', 4)):
        value = draw.get(field, default)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            _fail(gid, f'form.wardrobe_draw.{field} must be a positive whole number')
    moves = draw.get('moves', [])
    if not isinstance(moves, list) or not all((isinstance(m, str) and m.strip() for m in moves)):
        _fail(gid, 'form.wardrobe_draw.moves must be a list of non-empty directions')

def _material_options(pack: dict) -> list[str]:
    for axis in pack['form'].get('outfit_axes') or []:
        if isinstance(axis, dict) and axis_column(axis) == 'material':
            return [str(o) for o in axis.get('options') or []]
    return []

def _validate_color_swatches(gid: str, pack: dict) -> None:
    swatches = pack['form'].get('color_swatches')
    if swatches is None:
        return
    axes = {axis_column(a): a for a in pack['form'].get('outfit_axes') or [] if isinstance(a, dict)}
    colours = {str(o) for o in (axes.get('color') or {}).get('options') or []}
    if not isinstance(swatches, dict) or not swatches:
        _fail(gid, "form.color_swatches must be a non-empty object {colour option: '#RRGGBB'}")
    for colour, hexval in swatches.items():
        if colour not in colours:
            _fail(gid, f'form.color_swatches names {colour!r}, which the colour axis lacks')
        if not isinstance(hexval, str) or not re.fullmatch('#[0-9A-Fa-f]{6}', hexval):
            _fail(gid, f"form.color_swatches.{colour} must be '#RRGGBB'")
    looks = (pack['form'].get('casting') or {}).get('looks') or {}
    used = {c for slot in looks.get('slots') or [] if isinstance(slot, dict) for rows in [slot.get('palettes') or []] + [t.get('palettes') or [] for t in slot.get('themes') or [] if isinstance(t, dict)] for row in rows if isinstance(row, list) for c in row}
    missing = sorted(used - set(swatches))
    if missing:
        _fail(gid, f'form.color_swatches lacks the palette colours {missing}')
_SET_FORM_KEYS = frozenset({'_note', 'advanced', 'figures', 'freedom'})
_SET_FIGURE_RULE_KEYS = frozenset({'when', 'figure'})
SET_FIGURE_MARKER = 'marker'

def _validate_set_form(gid: str, pack: dict) -> None:
    block = pack['form'].get('set_form')
    if block is None:
        return
    where = 'form.set_form'
    if not isinstance(block, dict) or set(block) - _SET_FORM_KEYS or type(block.get('advanced')) is not bool:
        _fail(gid, f'{where} must be {{advanced: true or false, figures: [...]}}')
    free = block.get('freedom')
    if free is not None and (not isinstance(free, dict) or 'variant' not in free or set(free) - {'variant', 'aspect', 'dice'} or (not isinstance(free.get('variant'), str)) or (not free['variant'])):
        _fail(gid, f'{where}.freedom must be {{variant: a set variant, aspect: optional ratio, dice: optional "opening"}}')
    if free is not None and 'aspect' in free and (free['aspect'] not in (pack['render'].get('aspect_ratios') or [])):
        _fail(gid, f'{where}.freedom.aspect must be one of render.aspect_ratios')
    if free is not None and 'dice' in free and (free['dice'] != 'opening'):
        _fail(gid, f'{where}.freedom.dice must be "opening"')
    rules = block.get('figures')
    if not block['advanced']:
        if rules is not None:
            _fail(gid, f'{where}.figures is declared on a form that offers no ADVANCED mode')
        return
    if not isinstance(rules, list) or not rules:
        _fail(gid, f'{where}.figures must list at least the default figure')
    options: dict[str, set[str]] = {}
    for axis in pack['form']['axes']:
        values = set()
        for o in axis.get('options') or []:
            values.add(o if isinstance(o, str) else str((o or {}).get('value') or ''))
        for g in axis.get('groups') or []:
            for o in g.get('options') or []:
                values.add(o if isinstance(o, str) else str((o or {}).get('value') or ''))
        options[str(axis.get('key'))] = values
    for n, rule in enumerate(rules):
        last = n == len(rules) - 1
        if not isinstance(rule, dict) or set(rule) - _SET_FIGURE_RULE_KEYS or (not isinstance(rule.get('figure'), str)) or (not re.fullmatch('[a-z][a-z0-9_]{0,31}', rule['figure'])):
            _fail(gid, f'{where}.figures[{n}] must be {{when, figure: a lowercase drawing name}}')
        if rule['figure'] in SHIPPED_PACKS or rule['figure'] == gid:
            _fail(gid, f'{where}.figures[{n}] names a setting, not a drawing')
        when = rule.get('when')
        if last != (when is None):
            _fail(gid, f'{where}.figures: every rule but the last names `when`, and the last is the default')
        if when is None:
            continue
        if not isinstance(when, dict) or set(when) != {'axis', 'in'} or when['axis'] not in options or (not isinstance(when['in'], list)) or (not when['in']) or any((v not in options[when['axis']] for v in when['in'])):
            _fail(gid, f'{where}.figures[{n}].when must be {{axis: a card axis, in: some of its options}}')

def _validate_piece_materials(gid: str, pack: dict) -> None:
    declared = pack['form'].get('piece_materials')
    if declared is None:
        return
    if not isinstance(declared, list) or not declared:
        _fail(gid, 'form.piece_materials must be a non-empty list of material options')
    options = _material_options(pack)
    if not options:
        _fail(gid, 'form.piece_materials needs an outfit axis that stores into `material`')
    seen: set[str] = set()
    for value in declared:
        if not isinstance(value, str) or not value.strip():
            _fail(gid, 'form.piece_materials entries must be non-empty strings')
        if value not in options:
            _fail(gid, f"form.piece_materials names {value!r}, which is not an option of this pack's material axis")
        if value in seen:
            _fail(gid, f'form.piece_materials lists {value!r} twice')
        seen.add(value)

def _validate_plate_copies_garments(gid: str, pack: dict) -> None:
    declared = pack['form'].get('plate_copies_garments')
    if declared is None:
        return
    if not isinstance(declared, bool):
        _fail(gid, f'form.plate_copies_garments must be true or false, got {declared!r}')
    render = pack.get('render') or {}
    grammar = str(render.get('condition_grammar') or '').strip().lower()
    if declared and grammar == 'plain':
        _fail(gid, 'form.plate_copies_garments needs the garment grammar; this pack declares render.condition_grammar "plain", under which no garment phrase is composed for a plate writer to copy')
    if declared and render.get('key_art') is not None:
        _fail(gid, 'form.plate_copies_garments cannot sit beside render.key_art; a key-art plate is composed whole and hands its writer no garment phrase to copy')

def _validate_axis_columns(gid: str, pack: dict) -> None:
    from .schemas import CARD_AXIS_COLUMNS, OUTFIT_AXIS_COLUMNS
    legal_for = {'cards': CARD_AXIS_COLUMNS, 'outfits': OUTFIT_AXIS_COLUMNS}

    def refuse(block: str, name: object, column: str, table: str) -> None:
        _fail(gid, f'form.{block} {name!r} stores into {column!r}, which is not a patchable {table} column — the control would draw itself and then 422 on its first save. One of: {sorted(legal_for[table])}')
    for block, table in _COLUMN_BEARING_AXES:
        for axis in pack['form'][block]:
            declared = axis.get('column')
            if declared is not None and (not str(declared).strip()):
                _fail(gid, f"form.{block} axis {axis['key']!r} declares an empty `column`; leave the field out to store in the key itself, which is what every shipped axis does")
            column = axis_column(axis)
            key = str(axis.get('key') or '').strip()
            if column and key and (column != key):
                _fail(gid, f'axis {key!r} maps to column {column!r}, and nothing reads that mapping yet: the wardrobe drawer and the drop-in mapper both address the axis by its KEY, so the value would be written to {key!r} regardless. Name the axis after the column it stores in until the readers are moved')
            if column not in legal_for[table]:
                refuse(block, axis['key'], column, table)
    for column in pack['form'].get('retired_axes') or {}:
        if column not in CARD_AXIS_COLUMNS:
            refuse('retired_axes', column, column, 'cards')
    for field in pack['form']['detail_fields']:
        column = str(field.get('key') or '').strip()
        if column not in CARD_AXIS_COLUMNS:
            refuse('detail_fields', field.get('key'), column, 'cards')

def _validate_block_keys(gid: str, pack: dict) -> None:
    for block, known in _BLOCK_KEYS.items():
        got = pack.get(block)
        if not isinstance(got, dict):
            continue
        unknown = sorted((k for k in got if k not in known and (not k.startswith('_'))))
        if unknown:
            _fail(gid, f'the {block!r} block carries unknown key(s) {unknown}. It holds {sorted(known)}, and a key nothing reads is indistinguishable from a key that works — prefix a note with `_` if it was meant as one')
_RULEBOOK_KEYS = frozenset({'name', 'text', 'camera_viewpoints', 'camera_scales', 'aspect_ratio', 'decks', 'hands_held', 'look'})

def _validate_rulebooks(gid: str, pack: dict) -> None:
    books = (pack.get('render') or {}).get('rulebooks')
    if books is None:
        return
    if not isinstance(books, list):
        _fail(gid, f'render.rulebooks must be a list, got {type(books).__name__}')
    seen: set[str] = set()
    for index, book in enumerate(books):
        where = f'render.rulebooks[{index}]'
        if not isinstance(book, dict):
            _fail(gid, f'{where} is a {type(book).__name__}, not a rulebook object')
        unknown = sorted((k for k in book if k not in _RULEBOOK_KEYS and (not k.startswith('_'))))
        if unknown:
            _fail(gid, f'{where} carries unknown key(s) {unknown}; a rulebook holds {sorted(_RULEBOOK_KEYS)}. `text` misspelled is a pulldown row that resolves to the empty string, which is what picking {CUSTOM_RULEBOOK!r} already does')
        for key in ('name', 'text'):
            if not str(book.get(key) or '').strip():
                _fail(gid, f'{where}.{key} is missing or empty — a named rulebook with no text sets nothing, and one with no name is unreachable from the pulldown')
        lowered = str(book['name']).strip().casefold()
        if lowered == CUSTOM_RULEBOOK.casefold():
            _fail(gid, f"{where} is named {CUSTOM_RULEBOOK!r}, which every `rulebook_*` reader treats as 'the operator wrote their own' and resolves before consulting this list")
        if lowered in seen:
            _fail(gid, f"{where} repeats the name {book['name']!r}; the readers match on the first one, so the second is unreachable")
        seen.add(lowered)
        for key in ('camera_viewpoints', 'camera_scales'):
            if key not in book:
                continue
            value = book[key]
            if not isinstance(value, list) or not all((isinstance(v, str) for v in value)):
                _fail(gid, f'{where}.{key} must be a list of strings, got {type(value).__name__}')
        if 'look' in book:
            look = book['look']
            if not isinstance(look, str) or not look.strip():
                _fail(gid, f'{where}.look must be a non-empty string, got {look!r}')
            if ' '.join(look.split()).casefold() not in ' '.join(str(book['text']).split()).casefold():
                _fail(gid, f'{where}.look {look!r} is not words from its own text: a look is what the text already asks for, put back where the writer dropped it, never a second instruction')
        if 'aspect_ratio' in book and (not isinstance(book['aspect_ratio'], str)):
            _fail(gid, f"{where}.aspect_ratio must be a string, got {type(book['aspect_ratio']).__name__}")
        _validate_rulebook_decks(gid, pack, book, where)

def _validate_rulebook_decks(gid: str, pack: dict, book: dict, where: str) -> None:
    flow = pack.get('flow') if isinstance(pack.get('flow'), dict) else {}
    declared = {d.get('key'): d for d in flow.get('decks') or [] if isinstance(d, dict)}
    facts = flow.get('decks_facts') if isinstance(flow.get('decks_facts'), dict) else {}
    if 'decks' in book:
        entries = book['decks']
        if not isinstance(entries, dict):
            _fail(gid, f'{where}.decks must be an object {{deck key: {{kinds, settings}}}}, got {type(entries).__name__}')
        for key, entry in entries.items():
            if isinstance(key, str) and key.startswith('_'):
                continue
            deck = declared.get(key)
            if deck is None:
                _fail(gid, f'{where}.decks names {key!r}, which is not a deck this pack declares in flow.decks')
            if deck.get('rulebook_gated') is not True:
                _fail(gid, f'{where}.decks names {key!r}, which is not rulebook_gated; a rulebook speaks only to a deck that asks it')
            if not isinstance(entry, dict):
                _fail(gid, f'{where}.decks.{key} must be an object, got {type(entry).__name__}')
            unknown = sorted((k for k in entry if k not in _RULEBOOK_DECK_KEYS and (not k.startswith('_'))))
            if unknown:
                _fail(gid, f'{where}.decks.{key} carries unknown key(s) {unknown}; it holds {sorted(_RULEBOOK_DECK_KEYS)}')
            read = {facts.get(f[2], {}).get('source') for f in deck.get('filters') or [] if isinstance(f, list) and len(f) == 3}
            for name, source in (('kinds', 'rulebook_kinds'), ('settings', 'rulebook_settings')):
                if name not in entry:
                    continue
                value = entry[name]
                if not isinstance(value, list) or len(set(value)) != len(value) or any((not isinstance(v, str) or not v.strip() for v in value)):
                    _fail(gid, f'{where}.decks.{key}.{name} must be a list of distinct non-empty strings, got {value!r}')
                if source not in read:
                    _fail(gid, f'{where}.decks.{key}.{name} is set and no filter of deck {key!r} reads a {source!r} fact')
    if 'hands_held' in book:
        held = book['hands_held']
        if type(held) is not int or not 0 <= held <= MAX_HANDS:
            _fail(gid, f'{where}.hands_held is {held!r}; it is how many of her hands the rulebook holds in every frame, 0 to {MAX_HANDS}')
        if 'decks_hands' not in flow:
            _fail(gid, f'{where}.hands_held is set and the pack declares no flow.decks_hands budget to take it from')

def _is_rungs(value: object) -> bool:
    return isinstance(value, list) and len(set(value)) == len(value) and all((type(r) is int and 1 <= r <= LADDER_RUNGS for r in value))

def _validate_deck_facets(gid: str, flow: dict) -> dict:
    facets = flow.get('decks_facets')
    if facets is None:
        return {}
    if not isinstance(facets, dict):
        _fail(gid, 'flow.decks_facets must be an object {file, sha256, version}')
    unknown = sorted((k for k in facets if k not in {'file', 'sha256', 'version'} and (not k.startswith('_'))))
    if unknown:
        _fail(gid, f'flow.decks_facets carries unknown key(s) {unknown}; it holds file, sha256 and version')
    path = facets.get('file')
    if not isinstance(path, str) or not DECK_FACETS_FILE_RE.match(path):
        _fail(gid, f'flow.decks_facets names file {path!r}; the facet table is `decks/_<name>.json` inside the pack, and never a path that walks anywhere else')
    sha = facets.get('sha256')
    if not isinstance(sha, str) or not _SHA256_RE.match(sha):
        _fail(gid, f"flow.decks_facets declares sha256 {sha!r}; it is the 64 lower-case hex digits of the facet table's bytes")
    version = facets.get('version')
    if type(version) is not int or version < 1:
        _fail(gid, f'flow.decks_facets declares version {version!r}; it is a positive integer')
    return facets

def _validate_deck_facts(gid: str, flow: dict, facets: dict) -> dict[str, dict]:
    facts = flow.get('decks_facts')
    if facts is None:
        return {}
    if not isinstance(facts, dict) or not facts:
        _fail(gid, 'flow.decks_facts must be a non-empty object {fact name: declaration}')
    out: dict[str, dict] = {}
    for name, decl in facts.items():
        if isinstance(name, str) and name.startswith('_'):
            continue
        if not isinstance(name, str) or not DECK_KEY_RE.match(name) or name in DECK_FACTS:
            _fail(gid, f'flow.decks_facts names {name!r}; a fact is a lower-case identifier the engine does not already own ({list(DECK_FACTS)})')
        if not isinstance(decl, dict) or decl.get('source') not in DECK_FACT_SOURCES:
            _fail(gid, f"flow.decks_facts.{name} declares source {(decl.get('source') if isinstance(decl, dict) else decl)!r}; a fact comes from one of {list(DECK_FACT_SOURCES)}")
        allowed = _DECK_FACT_KEYS[decl['source']]
        unknown = sorted((k for k in decl if k not in allowed and (not k.startswith('_'))))
        if unknown:
            _fail(gid, f"flow.decks_facts.{name} carries unknown key(s) {unknown}; a {decl['source']!r} fact holds {sorted(allowed)}")
        if decl['source'] == 'answer':
            if not isinstance(decl.get('field'), str) or not DECK_KEY_RE.match(decl['field']):
                _fail(gid, f"flow.decks_facts.{name}.field is {decl.get('field')!r}; it names the director's answer field, a lower-case identifier")
            vocab = decl.get('vocab')
            if not isinstance(vocab, dict) or set(vocab) != {'list', 'field'} or any((not isinstance(v, str) or not DECK_KEY_RE.match(v) for v in vocab.values())):
                _fail(gid, f"flow.decks_facts.{name}.vocab is {vocab!r}; it is {{list, field}}: the facet table's list and the field that is each entry's key")
            other = decl.get('other')
            if not isinstance(other, str) or not other.strip():
                _fail(gid, f'flow.decks_facts.{name}.other is {other!r}; it is the non-empty value an answer outside the list lands on')
            if not facets:
                _fail(gid, f'flow.decks_facts.{name} reads the facet table, and the flow declares no flow.decks_facets')
        if decl['source'] == 'constant':
            value = decl.get('value')
            if 'value' not in decl or not isinstance(value, (bool, int, str)):
                _fail(gid, f'flow.decks_facts.{name}.value is {value!r}; a constant is a boolean, an integer or text')
        out[name] = decl
    if facets and (not any((d['source'] == 'answer' for d in out.values()))):
        _fail(gid, 'flow.decks_facets is declared and no fact reads it; a key nothing reads is indistinguishable from a key that works')
    return out

def _validate_decks(gid: str, pack: dict) -> None:
    flow = pack.get('flow')
    if not isinstance(flow, dict):
        return
    declared = [k for k in ('decks', 'decks_switch', 'decks_yields', 'decks_notes', 'decks_facts', 'decks_facets', 'decks_hands') if k in flow]
    if not declared:
        return
    decks = flow.get('decks')
    if not isinstance(decks, list) or not decks or len(decks) > MAX_DECKS or any((not isinstance(d, dict) for d in decks)):
        _fail(gid, f'flow.decks must be a non-empty list of at most {MAX_DECKS} deck declarations; {declared} are declared, and each is read only beside the decks')
    facets = _validate_deck_facets(gid, flow)
    facts = _validate_deck_facts(gid, flow, facets)
    used_facts: set[str] = set()
    seen_keys: set[str] = set()
    seen_files: set[str] = set()
    seen_slots: set[tuple[str, str]] = set()
    for deck in decks:
        unknown = sorted((k for k in deck if k not in _DECK_KEYS and (not k.startswith('_'))))
        if unknown:
            _fail(gid, f"flow deck {deck.get('key')!r} carries unknown key(s) {unknown}. A deck holds {sorted(_DECK_KEYS)}; prefix a note with `_`")
        key = deck.get('key')
        if not isinstance(key, str) or not DECK_KEY_RE.match(key):
            _fail(gid, f'flow deck key {key!r} is not a lower-case identifier (a letter, then letters, digits and underscores, at most 32)')
        if key in seen_keys:
            _fail(gid, f'flow deck {key!r} is declared twice')
        seen_keys.add(key)
        path = deck.get('file')
        if not isinstance(path, str) or not DECK_FILE_RE.match(path):
            _fail(gid, f'flow deck {key!r} names file {path!r}; a deck file is `decks/<name>.json` inside the pack, a lower-case name, and never a path that walks anywhere else')
        if path in seen_files:
            _fail(gid, f'flow deck file {path!r} is named by two decks')
        seen_files.add(path)
        sha = deck.get('sha256')
        if not isinstance(sha, str) or not _SHA256_RE.match(sha):
            _fail(gid, f"flow deck {key!r} declares sha256 {sha!r}; it is the 64 lower-case hex digits of the deck file's bytes")
        version = deck.get('version')
        if type(version) is not int or version < 1:
            _fail(gid, f'flow deck {key!r} declares version {version!r}; it is a positive integer')
        if deck.get('stage') not in DECK_STAGES:
            _fail(gid, f"flow deck {key!r} declares stage {deck.get('stage')!r}; this engine deals at {list(DECK_STAGES)}")
        if deck.get('slot') not in DECK_SLOTS:
            _fail(gid, f"flow deck {key!r} declares slot {deck.get('slot')!r}; this engine composes {list(DECK_SLOTS)}")
        if DECK_STAGE_OF_SLOT[deck['slot']] != deck['stage']:
            _fail(gid, f"flow deck {key!r} fills slot {deck['slot']!r} at stage {deck['stage']!r}; that slot is dealt at stage {DECK_STAGE_OF_SLOT[deck['slot']]!r}")
        if (deck['stage'], deck['slot']) in seen_slots:
            _fail(gid, f"flow deck {key!r} fills slot {deck['slot']!r} at stage {deck['stage']!r}, which another deck already fills")
        seen_slots.add((deck['stage'], deck['slot']))
        for flag in ('unique_in_set', 'memory', 'paired_only', 'rulebook_gated'):
            if flag in deck and (not isinstance(deck[flag], bool)):
                _fail(gid, f'flow deck {key!r} declares {flag} {deck[flag]!r}; it must be true, false or absent')
        filters = deck.get('filters', [])
        if not isinstance(filters, list):
            _fail(gid, f'flow deck {key!r} declares filters {filters!r}; it is a list of [card_field, op, fact]')
        for f in filters:
            ok = isinstance(f, list) and len(f) == 3 and all((isinstance(x, str) for x in f)) and DECK_KEY_RE.match(f[0]) and (f[1] in DECK_FILTER_OPS)
            if ok:
                fact = f[2]
                source = facts[fact]['source'] if fact in facts else 'engine' if fact in DECK_FACTS else None
                ok = source is not None and source != 'answer'
                if ok:
                    ok = (f[1] == 'in') == (source in DECK_LIST_FACT_SOURCES)
                if ok and source in DECK_LIST_FACT_SOURCES and (deck.get('rulebook_gated') is not True):
                    _fail(gid, f"flow deck {key!r} filters on the rulebook's {fact!r} and is not rulebook_gated, so no rulebook could state it")
            if not ok:
                _fail(gid, f"flow deck {key!r} declares filter {f!r}; a filter is [card_field, op, fact] with op in {list(DECK_FILTER_OPS)} and fact in {list(DECK_FACTS) + sorted((n for n, d in facts.items() if d['source'] != 'answer'))}; a list fact takes `in` and no scalar fact does")
            used_facts.add(f[2])
    by_key = {d['key']: d for d in decks}
    shape_keys = {s.get('key') for s in flow.get('shapes') or [] if isinstance(s, dict)}
    hand_keys = [d['key'] for d in decks if 'hand' in d]
    if len(hand_keys) > 1:
        _fail(gid, f'flow decks {hand_keys} each deal a hand; a set is dealt one hand')
    paired_by: dict[str, int] = {}
    for deck in decks:
        key = deck['key']
        if 'hand' in deck:
            hand = deck['hand']
            if type(hand) is not int or not 1 <= hand <= MAX_DECK_HAND:
                _fail(gid, f'flow deck {key!r} declares hand {hand!r}; it is the number of cards dealt, 1 to {MAX_DECK_HAND}')
            if deck['stage'] != 'director_hand':
                _fail(gid, f"flow deck {key!r} declares a hand and is dealt at {deck['stage']!r}; a hand is dealt at 'director_hand'")
            if deck.get('paired_only') is True:
                _fail(gid, f"flow deck {key!r} declares a hand and is paired_only; a deck is dealt by itself or through another's pairing")
        else:
            carried = [k for k in ('spread', 'pairs', 'excludes_shapes', 'answer', 'routes') if k in deck and (not (k == 'routes' and deck.get('paired_only') is True))]
            if carried:
                _fail(gid, f'flow deck {key!r} declares {carried} and no `hand`; only the deck that deals a hand carries them')
        if 'spread' in deck and (not isinstance(deck['spread'], str) or not DECK_KEY_RE.match(deck['spread'])):
            _fail(gid, f"flow deck {key!r} declares spread {deck['spread']!r}; it is the card field the hand is spread over")
        if 'pairs' in deck:
            pairs = deck['pairs']
            if not isinstance(pairs, dict) or set(pairs) != {'deck', 'field'} or (not isinstance(pairs['field'], str)) or (not DECK_KEY_RE.match(pairs['field'])):
                _fail(gid, f"flow deck {key!r} declares pairs {pairs!r}; it is {{deck, field}}: the paired deck and the card field that lists its cards' keys")
            target = by_key.get(pairs['deck'])
            if target is None or target['key'] == key:
                _fail(gid, f"flow deck {key!r} pairs {pairs['deck']!r}, which is not another deck this pack declares")
            if target.get('paired_only') is not True:
                _fail(gid, f"flow deck {key!r} pairs {target['key']!r}, which is not declared paired_only")
            if target['stage'] != deck['stage']:
                _fail(gid, f"flow deck {key!r} pairs {target['key']!r}, which is dealt at another stage")
            paired_by[target['key']] = paired_by.get(target['key'], 0) + 1
        elif deck.get('paired_only') is not True and deck['stage'] == 'director_hand' and ('hand' not in deck):
            _fail(gid, f"flow deck {key!r} is dealt at 'director_hand' and neither deals a hand nor is paired by one")
        if 'excludes_shapes' in deck:
            excluded = deck['excludes_shapes']
            if not isinstance(excluded, list) or not excluded or len(set(excluded)) != len(excluded) or any((s not in shape_keys for s in excluded)):
                _fail(gid, f'flow deck {key!r} declares excludes_shapes {excluded!r}; it is a list of distinct shapes this pack declares in flow.shapes')
        if 'named_task' in deck:
            if 'hand' not in deck:
                _fail(gid, f'flow deck {key!r} declares named_task and deals no hand; named_task is the brief lookup that yields the hand')
            _phrase_list(gid, deck['named_task'], f'flow deck {key!r}.named_task', required=True)
        if 'answer' in deck:
            answer = deck['answer']
            if not isinstance(answer, dict) or any((k not in {'field', 'agrees'} and (not k.startswith('_')) for k in answer)) or (not isinstance(answer.get('field'), str)) or (not DECK_KEY_RE.match(answer['field'])):
                _fail(gid, f"flow deck {key!r} declares answer {answer!r}; it is {{field, agrees?}}: the director's answer field naming the card")
            if 'agrees' in answer:
                agrees = answer['agrees']
                if not isinstance(agrees, dict) or set(agrees) != {'fact', 'card_field'} or (not isinstance(agrees['card_field'], str)) or (not DECK_KEY_RE.match(agrees['card_field'])) or ((facts.get(agrees['fact']) or {}).get('source') != 'answer'):
                    _fail(gid, f'flow deck {key!r} declares answer.agrees {agrees!r}; it is {{fact, card_field}}: an answer fact the director returns and the card field that must equal it')
                used_facts.add(agrees['fact'])
        if 'routes' in deck:
            from .services.writer_prompts import _LADDER_KINDS
            routes = deck['routes']
            if not isinstance(routes, dict) or not routes:
                _fail(gid, f'flow deck {key!r} declares routes {routes!r}; it is {{writer kind: [card fields]}}')
            for kind, fields in routes.items():
                if kind not in _LADDER_KINDS or not isinstance(fields, list) or (not fields) or (len(fields) > MAX_DECK_ROUTE_FIELDS) or (len(set(fields)) != len(fields)) or any((not isinstance(f, str) or not DECK_KEY_RE.match(f) for f in fields)):
                    _fail(gid, f'flow deck {key!r} routes {kind!r} to {fields!r}; a route is a planner that reads the ladder, {list(_LADDER_KINDS)}, and a list of at most {MAX_DECK_ROUTE_FIELDS} distinct card fields')
    for deck in decks:
        if deck.get('paired_only') is True and paired_by.get(deck['key'], 0) != 1:
            _fail(gid, f"flow deck {deck['key']!r} is paired_only and {paired_by.get(deck['key'], 0)} deck(s) pair it; exactly one does")
    unread = sorted(set(facts) - used_facts)
    if unread:
        _fail(gid, f"flow.decks_facts declares {unread}, which no deck's filters or answer read; a key nothing reads is indistinguishable from a key that works")
    slots = {d['slot'] for d in decks}
    switch = flow.get('decks_switch')
    if not isinstance(switch, str) or not switch:
        _fail(gid, 'flow.decks is declared with no flow.decks_switch; a deck is dealt only for a set whose boolean scene attribute turns it on')
    attributes = pack.get('attributes')
    scene_attrs = attributes.get('scene') if isinstance(attributes, dict) else None
    definition = scene_attrs.get(switch) if isinstance(scene_attrs, dict) else None
    if not isinstance(definition, dict):
        _fail(gid, f'flow.decks_switch names {switch!r}, which is not a scene attribute this pack declares')
    if definition.get('type') != 'boolean':
        _fail(gid, f"flow.decks_switch {switch!r} is a {definition.get('type')!r} attribute; the switch is boolean")
    for forbidden in ('prompt', 'required'):
        if forbidden in definition:
            _fail(gid, f"flow.decks_switch {switch!r} declares {forbidden!r}. The switch carries no prompt template (it would carry the switch into a writer's text) and is never required: absent means off")
    if 'default' in definition and definition.get('default') is not True:
        _fail(gid, f"flow.decks_switch {switch!r} declares 'default' {definition.get('default')!r}. The switch's default is true or absent. A false default is stored on every new set and freezes the arm off, and absent stays off")
    if 'beat_gaze' in flow:
        gaze = flow['beat_gaze']
        if not isinstance(gaze, dict) or not isinstance(gaze.get('sentence'), str) or gaze['sentence'].count('{gaze}') != 1 or (not isinstance(gaze.get('lens_words'), list)) or (not all((isinstance(w, str) and w.strip() for w in gaze['lens_words']))) or (not isinstance(gaze.get('lens_one_in'), int)) or (gaze['lens_one_in'] < 1):
            _fail(gid, 'flow.beat_gaze holds `sentence` with one {gaze}, `lens_words` (a list of words) and `lens_one_in` (a whole number, 1 or more)')
    if 'decks_yields' in flow:
        yields = flow['decks_yields']
        if not isinstance(yields, dict):
            _fail(gid, 'flow.decks_yields must be an object')
        unknown = sorted((k for k in yields if k not in _DECK_YIELD_KEYS and (not k.startswith('_'))))
        if unknown:
            _fail(gid, f'flow.decks_yields carries unknown key(s) {unknown}; it holds {sorted(_DECK_YIELD_KEYS)}')
        rungs = yields.get('presence_body_rungs', [])
        if not _is_rungs(rungs):
            _fail(gid, f'flow.decks_yields.presence_body_rungs is {rungs!r}; it is a list of distinct ladder rungs, each 1 to {LADDER_RUNGS}')
        if 'composure_body' in yields and (not isinstance(yields['composure_body'], bool)):
            _fail(gid, f"flow.decks_yields.composure_body is {yields['composure_body']!r}; it must be true or false")
        for name, slot in (('light_rungs', 'light'), ('hands_rungs', 'situation')):
            if name not in yields:
                continue
            if not _is_rungs(yields[name]):
                _fail(gid, f'flow.decks_yields.{name} is {yields[name]!r}; it is a list of distinct ladder rungs, each 1 to {LADDER_RUNGS}')
            if slot not in slots:
                _fail(gid, f'flow.decks_yields.{name} yields a line to the {slot!r} slot and no deck fills it')
    if 'decks_hands' in flow:
        hands = flow['decks_hands']
        if 'situation' not in slots:
            _fail(gid, "flow.decks_hands budgets the hands a situation step may use and no deck fills the 'situation' slot")
        want = {str(r) for r in range(1, LADDER_RUNGS + 1)}
        if not isinstance(hands, dict) or {k for k in hands if not k.startswith('_')} != want or any((type(v) is not int or not 0 <= v <= MAX_HANDS for k, v in hands.items() if k in want)):
            _fail(gid, f'flow.decks_hands is {hands!r}; it gives every ladder rung (1 to {LADDER_RUNGS}) the number of her hands left free, 0 to {MAX_HANDS}')
    if 'decks_notes' in flow:
        notes = flow['decks_notes']
        from .services.writer_prompts import _LADDER_KINDS
        if not isinstance(notes, dict):
            _fail(gid, 'flow.decks_notes must be an object {writer kind: text}')
        for kind, text in notes.items():
            if kind.startswith('_'):
                continue
            owner, _, bare = kind.rpartition(':')
            if owner and owner not in by_key:
                _fail(gid, f'flow.decks_notes names {kind!r}; {owner!r} is not a deck this pack declares')
            if bare not in _LADDER_KINDS and bare not in (DECK_NOTE_LADDER, DECK_NOTE_FRAME):
                _fail(gid, f'flow.decks_notes names kind {kind!r}; a note is appended only to a planner that reads the ladder, {list(_LADDER_KINDS)}, to the frame writer ({DECK_NOTE_FRAME!r}) or is the {DECK_NOTE_LADDER!r} wording of a yielded ladder field')
            if owner and bare == DECK_NOTE_FRAME:
                _fail(gid, f"flow.decks_notes names {kind!r}; the frame writer's note is the bare key {DECK_NOTE_FRAME!r}, never one owned by a deck")
            if not isinstance(text, str) or not text.strip() or len(text) > MAX_DECK_NOTE:
                _fail(gid, f'flow.decks_notes.{kind} must be non-empty text of at most {MAX_DECK_NOTE} characters')
_BRIEF_WORN_WHEN = frozenset({'face'})
_BRIEF_WORN_KEYS = frozenset({'when', 'any', 'all', 'present', 'sentence'})
_BRIEF_WORN_MAX = 8
_BRIEF_WORN_PHRASES = 16

def _phrase_list(gid: str, value: object, path: str, *, required: bool) -> list[str]:
    if value is None and (not required):
        return []
    if not isinstance(value, list) or (required and (not value)) or len(value) > _BRIEF_WORN_PHRASES:
        _fail(gid, f'`{path}` must be a list of at most {_BRIEF_WORN_PHRASES} phrases' + (' and cannot be empty' if required else ''))
    phrases: list[str] = []
    for phrase in value:
        text = phrase if isinstance(phrase, str) else ''
        if text != text.strip() or not 3 <= len(text) <= 80:
            _fail(gid, f'`{path}` phrase {phrase!r} must be 3 to 80 characters, with no surrounding space')
        phrases.append(text)
    return phrases

def _validate_brief_worn(gid: str, pack: dict) -> None:
    declared = pack.get('brief_worn')
    if declared is None:
        return
    if not isinstance(declared, list) or not 1 <= len(declared) <= _BRIEF_WORN_MAX:
        _fail(gid, f'`brief_worn` must be a list of 1 to {_BRIEF_WORN_MAX} objects, or absent')
    from .services import prompt_rules
    for index, item in enumerate(declared):
        path = f'brief_worn[{index}]'
        if not isinstance(item, dict):
            _fail(gid, f'`{path}` must be an object')
        unknown = sorted((key for key in item if not str(key).startswith('_') and key not in _BRIEF_WORN_KEYS))
        if unknown:
            _fail(gid, f'`{path}` names unknown key(s) {unknown}. The keys are {sorted(_BRIEF_WORN_KEYS)}')
        when = item.get('when')
        if when not in _BRIEF_WORN_WHEN:
            _fail(gid, f'`{path}.when` is {when!r}; it must be one of {sorted(_BRIEF_WORN_WHEN)}')
        any_phrases = _phrase_list(gid, item.get('any'), f'{path}.any', required=False)
        all_tokens = _phrase_list(gid, item.get('all'), f'{path}.all', required=False)
        if not any_phrases and (not all_tokens):
            _fail(gid, f'`{path}` needs `any` or `all`: phrases looked up in the brief')
        present = _phrase_list(gid, item.get('present'), f'{path}.present', required=True)
        sentence = item.get('sentence')
        if not isinstance(sentence, str) or sentence != sentence.strip() or (not 8 <= len(sentence) <= 400) or (not sentence.endswith('.')):
            _fail(gid, f'`{path}.sentence` must be one sentence of 8 to 400 characters ending in a period')
        fault = prompt_rules.worn_declaration_error(sentence, present)
        if fault:
            _fail(gid, f'`{path}.sentence` {fault}')

def _validate(gid: str, pack: dict) -> None:
    if pack.get('id') != gid:
        _fail(gid, f"`id` is {pack.get('id')!r} but the directory is {gid!r}")
    unknown_top = sorted(set(pack) - _TOP_LEVEL_KEYS)
    missing_blocks = [b for b in _REQUIRED_BLOCKS if b not in pack]
    if unknown_top:
        also = f', while the {missing_blocks} block(s) are missing — one of these is likely a misspelling of one of those' if missing_blocks else ''
        _fail(gid, f'unknown top-level key(s) {unknown_top}{also}. A pack carries only {sorted(_TOP_LEVEL_KEYS)}, and a key nothing reads is indistinguishable from a key that works')
    if missing_blocks:
        _fail(gid, f'missing the {missing_blocks[0]!r} block')
    from . import pack_contracts
    from .services.writer_prompts import SYSTEMS
    try:
        pack_contracts.validate_config(pack, set(SYSTEMS))
        if 'authoring' in pack:
            from . import pack_authoring
            pack_authoring.validate(pack['authoring'])
    except pack_contracts.PackContractError as exc:
        _fail(gid, str(exc))
    declared_laws = pack.get('laws')
    if declared_laws is not None:
        if not isinstance(declared_laws, dict):
            _fail(gid, '`laws` must be an object of law name -> text')

        def _law_base(key: str) -> str:
            return key.split('@', 1)[0]
        from .services import writer_prompts as _wp
        bad_kind = sorted((k for k in declared_laws if '@' in k and k.split('@', 1)[1] not in _wp.SYSTEMS))
        if bad_kind:
            _fail(gid, f'`laws` names unknown writer kind(s) in {bad_kind}. The kinds are {sorted(_wp.SYSTEMS)}')
        unknown_laws = sorted({_law_base(k) for k in declared_laws} - LAW_NAMES)
        if unknown_laws:
            _fail(gid, f'`laws` names unknown law(s) {unknown_laws}. The laws a pack may replace are {sorted(LAW_NAMES)}')
        for name, text in declared_laws.items():
            if not isinstance(text, str) or not text.strip():
                _fail(gid, f"`laws.{name}` is empty. Absence means 'use the shipped text' — remove the key rather than blanking it")
    declared_asks = pack.get('asks')
    if declared_asks is not None:
        if not isinstance(declared_asks, dict):
            _fail(gid, '`asks` must be an object of ask name -> question text')
        unknown_asks = sorted(set(declared_asks) - ASK_NAMES)
        if unknown_asks:
            _fail(gid, f'`asks` names unknown ask(s) {unknown_asks}. The asks a pack may replace are {sorted(ASK_NAMES)}')
        for name, text in declared_asks.items():
            if not isinstance(text, str) or not text.strip():
                _fail(gid, f"`asks.{name}` is empty. Absence means 'use the shipped text' — remove the key rather than blanking it")
    _validate_brief_worn(gid, pack)
    declared_prompts = pack.get('prompts')
    if declared_prompts is not None:
        if not isinstance(declared_prompts, dict):
            _fail(gid, '`prompts` must be an object of kind -> body text')
        from .services.writer_prompts import SYSTEMS
        unknown_kinds = sorted(set(declared_prompts) - set(SYSTEMS))
        if unknown_kinds:
            _fail(gid, f'`prompts` names unknown writer kind(s) {unknown_kinds}. The kinds are {sorted(SYSTEMS)}, and a body filed under a name no kind has is a body nothing will ever read')
        for kind, body in declared_prompts.items():
            if not isinstance(body, str) or not body.strip():
                _fail(gid, f"`prompts.{kind}` is empty. Absence means 'use the shipped text' — remove the key rather than blanking it, so the intent is visible")
    _validate_flat_collisions(gid, pack)
    _validate_block_keys(gid, pack)
    declared = pack['identity'].get('subject_class')
    if declared is not None:
        value = str(declared).strip().lower()
        if value not in SUBJECT_CLASSES:
            _fail(gid, f"identity.subject_class is {declared!r}; a pack casts one of {list(SUBJECT_CLASSES)}. Absence means 'person'. The 21+ floor is not a pack field and cannot be reached from here at all")
    required = pack['identity'].get('condition_required')
    if required is not None and (not isinstance(required, bool)):
        _fail(gid, f"identity.condition_required is {required!r}; it is true or false. A string is refused rather than coerced — 'no' and 'false' would both read as TRUE and the setting would keep a requirement its author meant to drop")
    prints = pack['identity'].get('prints_age')
    if prints is not None and (not isinstance(prints, bool)):
        _fail(gid, f'identity.prints_age is {prints!r}; it is true or false. It decides only whether the identity sentence carries the number — never whether an age is required')
    seen_keys: set[str] = set()
    for rung in pack['composure'].get('rungs') or []:
        unknown = sorted((key for key in rung if not str(key).startswith('_') and key not in _COMPOSURE_RUNG_KEYS))
        if unknown:
            _fail(gid, f"composure rung {rung.get('key')!r} names unknown key(s) {unknown}. The keys are {sorted(_COMPOSURE_RUNG_KEYS)}")
        for key in ('key', 'label', 'face', 'body'):
            if not str(rung.get(key) or '').strip():
                _fail(gid, f"composure rung {rung.get('key')!r} is missing {key!r}")
        worn_face = rung.get('face_worn')
        if worn_face is not None:
            from .services import prompt_rules
            if not isinstance(worn_face, str) or worn_face != worn_face.strip() or (not 8 <= len(worn_face) <= 400):
                _fail(gid, f"composure rung {rung.get('key')!r} face_worn must be 8 to 400 characters, with no surrounding space")
            if prompt_rules.find_negations(worn_face):
                _fail(gid, f"composure rung {rung.get('key')!r} face_worn states an absence")
            if prompt_rules.find_injury_terms(worn_face):
                _fail(gid, f"composure rung {rung.get('key')!r} face_worn names an injury")
        if rung['key'] in seen_keys:
            _fail(gid, f"composure rung {rung['key']!r} is defined twice")
        seen_keys.add(rung['key'])
    if not seen_keys:
        _fail(gid, 'the composure block carries no rungs')
    for rung in pack['composure']['rungs']:
        role = rung.get('earned')
        if role is not None and role not in COMPOSURE_ROLES:
            _fail(gid, f"composure rung {rung['key']!r} declares earned {role!r}; it is 'event', 'after', 'affect', or absent")
    rungs = pack['composure']['rungs']
    if any((r.get('earned') for r in rungs)):
        if pack['composure'].get('ceiling') is None:
            _fail(gid, 'composure marks rungs earned but declares no ceiling; an unearned frame needs a rung to land on')
        if rungs[0].get('earned'):
            _fail(gid, f"composure rung {rungs[0]['key']!r} is the neutral end of the axis and cannot be earned")
    after = [r['key'] for r in pack['composure']['rungs'] if r.get('earned') == 'after']
    if len(after) > 1:
        _fail(gid, f"composure declares {len(after)} 'after' rungs {after}; there is one face that comes after the event")
    top = pack['composure'].get('ceiling')
    if top is not None:
        if top not in seen_keys:
            _fail(gid, f"composure.ceiling is {top!r}, which is not one of this setting's rungs {sorted(seen_keys)}")
        if any((r['key'] == top and r.get('earned') for r in pack['composure']['rungs'])):
            _fail(gid, f'composure.ceiling is {top!r}, a rung marked earned. The ceiling is where an UNEARNED frame settles, so it cannot be a rung the set has to pay for')
    flow = pack.get('flow')
    if flow is not None:
        shapes = flow.get('shapes') or []
        if not shapes and (not (flow.get('archetypes') or [])):
            _fail(gid, 'the flow block carries neither shapes nor archetypes; omit the block instead')
        shape_keys: set[str] = set()
        for shape in shapes:
            for key in ('key', 'label', 'rule'):
                if not str(shape.get(key) or '').strip():
                    _fail(gid, f"flow shape {shape.get('key')!r} is missing {key!r}")
            if shape['key'] in shape_keys:
                _fail(gid, f"flow shape {shape['key']!r} is defined twice")
            shape_keys.add(shape['key'])
        if shapes:
            deal = flow.get('deal', 1)
            if not isinstance(deal, int) or deal < 1:
                _fail(gid, f'flow.deal is {deal!r}; it is how many shapes are offered at once and must be a positive integer')
            if deal > len(shapes):
                _fail(gid, f'flow.deal is {deal} but only {len(shapes)} shape(s) are declared, so every set would be dealt the same hand -- which is the repetition this block exists to break')
        elif flow.get('deal') is not None:
            _fail(gid, 'flow.deal is set but the pack declares no shapes')
        arch = flow.get('archetypes') or []
        if arch:
            from .services import spec_check
            known = set(spec_check.SCALES)
            keys: set[str] = set()
            for a in arch:
                for key in ('key', 'label', 'scale', 'subject', 'direction'):
                    if not str(a.get(key) or '').strip():
                        _fail(gid, f"flow archetype {a.get('key')!r} is missing {key!r}")
                if a['scale'] not in known:
                    _fail(gid, f"flow archetype {a['key']!r} declares scale {a['scale']!r}, which is not one the engine knows: {sorted(known)}")
                declared = a.get('formats')
                if declared is not None:
                    if not isinstance(declared, list) or not declared or any((f not in ('portrait', 'landscape') for f in declared)):
                        _fail(gid, f"flow archetype {a['key']!r} declares formats {declared!r}; it must be a non-empty list drawn from ['portrait', 'landscape'], or be absent. Absent and both-declared mean the same thing and absent is the one to write.")
                if 'away' in a and (not isinstance(a['away'], bool)):
                    _fail(gid, f"flow archetype {a['key']!r} declares away {a['away']!r}; it must be true, false or absent")
                if a['key'] in keys:
                    _fail(gid, f"flow archetype {a['key']!r} is defined twice")
                keys.add(a['key'])
            cover = flow.get('cover', 1)
            if not isinstance(cover, int) or cover < 1:
                _fail(gid, f'flow.cover is {cover!r}; it is how many archetypes a set must cover and must be a positive integer')
            if cover > len(arch):
                _fail(gid, f'flow.cover is {cover} but only {len(arch)} archetype(s) are declared')
        elif flow.get('cover') is not None:
            _fail(gid, 'flow.cover is set but the pack declares no archetypes')
        elif flow.get('away_every') is not None:
            _fail(gid, 'flow.away_every is set but the pack declares no archetypes')
        every = flow.get('away_every', 3)
        if type(every) is not int or every < 1:
            _fail(gid, f'flow.away_every is {every!r}; it is how many frames of a hand each away card needs and must be a positive integer')
        if 'deal_rungs' in flow and (not isinstance(flow['deal_rungs'], bool)):
            _fail(gid, f"flow.deal_rungs is {flow['deal_rungs']!r}; it must be true, false or absent")
        if 'shot_mix' in flow:
            _validate_shot_mix(gid, flow['shot_mix'])
        if 'versions' in flow:
            _validate_flow_versions(gid, flow['versions'])
        if 'brief_expand' in flow:
            _validate_brief_expand(gid, flow['brief_expand'])
            wearing = flow['brief_expand'].get('wearing')
            if wearing is not None and len(wearing) != len((pack.get('ladder') or {}).get('rungs') or []):
                _fail(gid, f"flow.brief_expand.wearing has {len(wearing)} entries; the ladder has {len((pack.get('ladder') or {}).get('rungs') or [])} rungs")
            if not str((pack.get('prompts') or {}).get('scene_brief') or '').strip():
                _fail(gid, 'flow.brief_expand is declared but the pack authors no prompts.scene_brief')
        if 'retired_poses' in flow and (not (isinstance(flow['retired_poses'], list) and flow['retired_poses'] and all((isinstance(x, str) and x.strip() and ('{' not in x) for x in flow['retired_poses'])))):
            _fail(gid, 'flow.retired_poses must be a non-empty list of pose descriptions')
        if 'top_rung_bare' in flow:
            block = flow['top_rung_bare']
            rungs = len((pack.get('ladder') or {}).get('rungs') or [])
            if not isinstance(block, dict) or set(block) - {'_note', 'rung', 'covers'} or type(block.get('rung')) is not int or (not 1 <= block['rung'] <= max(1, rungs)) or (not isinstance(block.get('covers'), list)) or (not block['covers']) or (not all((isinstance(w, str) and re.fullmatch('[a-z][a-z -]{1,30}', w) for w in block['covers']))):
                _fail(gid, 'flow.top_rung_bare must be {rung: a ladder rung, covers: [lowercase garment words]}')
        if 'wearing_one_way' in flow and (not isinstance(flow['wearing_one_way'], bool)):
            _fail(gid, f"flow.wearing_one_way is {flow['wearing_one_way']!r}; it must be true, false or absent")
        if 'novelist' in flow:
            block = flow['novelist']
            if not isinstance(block, dict) or set(block) - _NOVELIST_KEYS or (not all((isinstance(block.get(k), str) and block[k].strip() for k in ('look_lead', 'look_close', 'worn_lead')))) or ('shot_lead' in block and (not (isinstance(block['shot_lead'], str) and block['shot_lead'].strip()))):
                _fail(gid, "flow.novelist must be {look_lead, look_close, worn_lead, shot_lead?}: the words that state a novelist frame's clothes as its scene has them, and the lead of its pose-and-camera line")
    _validate_decks(gid, pack)
    for key in _REQUIRED_IDENTITY:
        if not pack['identity'].get(key):
            _fail(gid, f'identity.{key} is missing or empty')
    for key in _REQUIRED_RENDER:
        if not pack['render'].get(key):
            _fail(gid, f'render.{key} is missing or empty')
    for key in _REQUIRED_FORM:
        if key not in pack['form']:
            _fail(gid, f'form.{key} is missing')
    casts_people = str(pack['identity'].get('subject_class') or 'person').strip().lower() not in NON_PERSON_CLASSES
    options = pack['form']['age_options']
    if not isinstance(options, list):
        _fail(gid, f'form.age_options must be a list, got {type(options).__name__}')
    if casts_people and (not options):
        _fail(gid, 'form.age_options must be a non-empty list — a form offering no age can only make cards the age gate denies')
    if not casts_people and options:
        _fail(gid, f"form.age_options carries {options} on a pack whose identity.subject_class is {str(pack['identity'].get('subject_class'))!r} and casts no people. A non-person subject carries NO age at all — that is this pack's own declaration, and the card wall creates a card at age_options[0], so one entry stamps a fabricated number onto every subject in the roster. Leave the list empty, or declare a person class and mean it")
    for age in options:
        if not isinstance(age, int) or isinstance(age, bool) or age < MIN_AGE:
            _fail(gid, f'form.age_options carries {age!r}; every option must be an exact age of {MIN_AGE} or older, because a pack may not lower the age floor here either')
    for axis in list(pack['form']['axes']) + list(pack['form']['outfit_axes']):
        if not axis.get('key'):
            _fail(gid, 'an axis has no `key`')
        if not axis.get('options') and (not axis.get('groups')):
            _fail(gid, f"axis {axis['key']!r} offers neither options nor groups")
    _validate_axis_columns(gid, pack)
    _validate_casting(gid, pack)
    _validate_wardrobe_draw(gid, pack)
    _validate_piece_materials(gid, pack)
    _validate_set_form(gid, pack)
    _validate_color_swatches(gid, pack)
    _validate_plate_copies_garments(gid, pack)
    _validate_subject_nouns(gid, pack)
    _validate_look_bodies(gid, pack)
    _validate_portrait_attribute_lines(gid, pack)
    _validate_recipes(gid, pack)
    _validate_reference_prompts(gid, pack)
    _validate_rulebooks(gid, pack)
    _validate_render_text(gid, pack)
    _validate_key_art(gid, pack)
    _validate_moderation(gid, pack)
    _validate_dataset(gid, pack)
    _validate_condition(gid, pack)
    _validate_soul(gid, pack)
    doctrine = pack['doctrine']
    for key in ('register', 'boundary'):
        if not str(doctrine.get(key) or '').strip():
            _fail(gid, f'doctrine.{key} is missing or empty — a writer with no boundary is what this check exists to prevent')
    skips = doctrine.get('register_skips')
    if skips is not None:
        kinds = set((pack.get('capabilities') or {}).get('writer_kinds') or [])
        if not isinstance(skips, list) or not skips or (not all((isinstance(k, str) and k.strip() for k in skips))) or (len(set(skips)) != len(skips)):
            _fail(gid, 'doctrine.register_skips must be a list of distinct writer kinds')
        stray = sorted(set(skips) - kinds)
        if stray:
            _fail(gid, f'doctrine.register_skips names kinds this pack does not write: {stray}')
    rungs = pack['ladder'].get('rungs') or []
    if len(rungs) != LADDER_RUNGS:
        _fail(gid, f'ladder has {len(rungs)} rungs; exactly {LADDER_RUNGS} are allowed, because schemas.py bounds intensity at 1-4 and migrations/001_init.sql:46 CHECKs the same range')
    for index, rung in enumerate(rungs, start=1):
        missing = [k for k in _RUNG_KEYS if not str(rung.get(k) or '').strip()]
        if missing:
            _fail(gid, f'ladder rung {index} is missing {missing}')
        if rung['level'] != index:
            _fail(gid, f"ladder rung {index} declares level {rung['level']}")
        for key in _RUNG_OPTIONAL_TEXT:
            if key in rung and (not (isinstance(rung[key], str) and rung[key].strip())):
                _fail(gid, f'ladder rung {index} declares {key} as {rung[key]!r}; it must be nonempty text or absent')
    seen: set[str] = set()
    for gate in pack['gates']:
        gate_id = gate.get('id')
        if gate_id not in GATE_REGISTRY:
            _fail(gid, f'gate {gate_id!r} is not in the registry {sorted(GATE_REGISTRY)} — a new safety property is an engine change, not a pack field')
        if gate_id in seen:
            _fail(gid, f'gate {gate_id!r} declared twice')
        seen.add(gate_id)
        extra = set(gate) - {'id'}
        if extra:
            _fail(gid, f'gate {gate_id!r} carries {sorted(extra)}; gates are id-only and tune nothing')
    from .services import pack_contract
    try:
        pack_contract.validate_bodies(pack)
    except pack_contracts.PackContractError as exc:
        _fail(gid, str(exc))
    _validate_set_variants(gid, pack)
_TOP_LEVEL_KEYS = _TOP_LEVEL_KEYS | {'set_variants'}
SET_VARIANT_BLOCKS = frozenset({'prompts', 'laws', 'flow', 'ladder', 'composure', 'render', 'soul'})
_SET_VARIANT_UNREACHABLE = {'flow': frozenset({'decks', 'decks_facets'})}
_SET_VARIANT_NAME = re.compile('[a-z0-9][a-z0-9_-]{0,39}')

def _merge_patch(base: object, patch: object) -> object:
    if isinstance(base, dict) and isinstance(patch, dict):
        out = dict(base)
        for key, value in patch.items():
            out[key] = _merge_patch(base.get(key), value)
        return out
    return copy.deepcopy(patch)

def with_set_variant(config: dict, name: str) -> dict:
    declared = (config.get('set_variants') or {}).get(name)
    if not isinstance(declared, dict):
        raise GenreError(f"{config.get('id')!r} declares no set variant {name!r}")
    merged = copy.deepcopy(config)
    merged.pop('set_variants', None)
    for block, patch in declared['patch'].items():
        merged[block] = _merge_patch(merged.get(block), patch)
    return merged

def overlay_in_use(gid: str) -> bool:
    pinned = _SNAPSHOT_OVERRIDES.get().get(gid)
    return pinned is not None and 'set_variants' not in pinned

def shipped_snapshot(gid: str) -> dict:
    from . import pack_contracts
    _ensure()
    pack = _REGISTRY.get(gid)
    if pack is None:
        raise GenreError(f'unknown genre {gid!r}; loaded: {sorted(_REGISTRY)}')
    return pack_contracts.snapshot(pack)

def set_variant_options(gid: str) -> list[dict]:
    declared = _require(gid).get('set_variants') or {}
    return [{'name': name, 'label': entry['label']} for name, entry in declared.items()]

def _validate_set_variants(gid: str, pack: dict) -> None:
    declared = pack.get('set_variants')
    if declared is None:
        return
    if not isinstance(declared, dict) or not declared:
        _fail(gid, 'set_variants must be an object naming at least one variant')
    for name, entry in declared.items():
        where = f'set_variants.{name}'
        if not isinstance(name, str) or not _SET_VARIANT_NAME.fullmatch(name):
            _fail(gid, f"{where}: a variant name is 1-40 of a-z, 0-9, '_' or '-'")
        if not isinstance(entry, dict) or set(entry) - {'label', 'note', 'patch'}:
            _fail(gid, f'{where} must be an object of label, note and patch')
        if not isinstance(entry.get('label'), str) or not entry['label'].strip():
            _fail(gid, f'{where}.label must be a non-empty string')
        if 'note' in entry and (not isinstance(entry['note'], str)):
            _fail(gid, f'{where}.note must be a string')
        patch = entry.get('patch')
        if not isinstance(patch, dict) or not patch:
            _fail(gid, f'{where}.patch must be an object patching at least one block')
        outside = sorted(set(patch) - SET_VARIANT_BLOCKS)
        if outside:
            _fail(gid, f'{where}.patch reaches {outside}; a set variant patches only {sorted(SET_VARIANT_BLOCKS)}')
        for block, keys in _SET_VARIANT_UNREACHABLE.items():
            hit = sorted(keys & set(patch.get(block) or {}))
            if hit:
                _fail(gid, f'{where}.patch.{block} reaches {hit}, which are read from files on disk; a different deck is a pack edit')
        _validate(gid, with_set_variant(pack, name))

def _read_deck_file(directory: pathlib.Path, deck: dict) -> tuple[list[dict], str]:
    key = str(deck.get('key') or '')
    name = deck.get('file')
    if not isinstance(name, str) or not DECK_FILE_RE.match(name):
        return ([], f'deck {key!r} names no readable file')
    root = directory.resolve()
    target = (directory / name).resolve()
    if target.parent != root / 'decks':
        return ([], f"deck {key!r} file {name!r} does not resolve inside the pack's decks folder")
    try:
        with open(target, 'rb') as handle:
            raw = handle.read(MAX_DECK_BYTES + 1)
    except OSError as exc:
        return ([], f'deck {key!r} file {name!r} could not be read: {exc.__class__.__name__}')
    if len(raw) > MAX_DECK_BYTES:
        return ([], f'deck {key!r} file {name!r} is larger than {MAX_DECK_BYTES} bytes')
    if hashlib.sha256(raw).hexdigest() != deck.get('sha256'):
        return ([], f'deck {key!r} file {name!r} does not match its declared sha256; nothing is dealt from it')
    try:
        body = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ([], f'deck {key!r} file {name!r} is not readable JSON')
    if not isinstance(body, dict) or body.get('deck') != key:
        return ([], f'deck {key!r} file {name!r} does not say it is the deck {key!r}')
    if type(body.get('version')) is not int or body['version'] != deck.get('version'):
        return ([], f"deck {key!r} file {name!r} is version {body.get('version')!r} and the pack declares {deck.get('version')!r}")
    cards = body.get('cards')
    if not isinstance(cards, list) or not cards or len(cards) > MAX_DECK_CARDS:
        return ([], f'deck {key!r} file {name!r} holds no usable list of cards')
    seen: set[str] = set()
    for card in cards:
        card_key = card.get('key') if isinstance(card, dict) else None
        if not isinstance(card_key, str) or not card_key or card_key in seen:
            return ([], f'deck {key!r} file {name!r} holds a card with a missing or repeated key')
        seen.add(card_key)
    return (copy.deepcopy(cards), '')
DECK_FACETS_FAULT_KEY = '_facets'

def _read_facets_file(directory: pathlib.Path, declaration: dict) -> tuple[dict, str]:
    name = declaration.get('file') if isinstance(declaration, dict) else None
    if not isinstance(name, str) or not DECK_FACETS_FILE_RE.match(name):
        return ({}, 'the facet table names no readable file')
    root = directory.resolve()
    target = (directory / name).resolve()
    if target.parent != root / 'decks':
        return ({}, f"facet table {name!r} does not resolve inside the pack's decks folder")
    try:
        with open(target, 'rb') as handle:
            raw = handle.read(MAX_DECK_BYTES + 1)
    except OSError as exc:
        return ({}, f'facet table {name!r} could not be read: {exc.__class__.__name__}')
    if len(raw) > MAX_DECK_BYTES:
        return ({}, f'facet table {name!r} is larger than {MAX_DECK_BYTES} bytes')
    if hashlib.sha256(raw).hexdigest() != declaration.get('sha256'):
        return ({}, f'facet table {name!r} does not match its declared sha256; nothing is looked up in it')
    try:
        body = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ({}, f'facet table {name!r} is not readable JSON')
    if not isinstance(body, dict):
        return ({}, f'facet table {name!r} is not an object')
    if type(body.get('version')) is not int or body['version'] != declaration.get('version'):
        return ({}, f"facet table {name!r} is version {body.get('version')!r} and the pack declares {declaration.get('version')!r}")
    return (copy.deepcopy(body), '')

def _deck_file_faults(pack: dict, directory: pathlib.Path) -> dict[str, str]:
    flow = pack.get('flow') if isinstance(pack.get('flow'), dict) else {}
    decks = flow.get('decks')
    faults: dict[str, str] = {}
    for deck in decks or []:
        _cards, reason = _read_deck_file(directory, deck)
        if reason:
            faults[str(deck.get('key'))] = reason
    if isinstance(flow.get('decks_facets'), dict):
        _facets, reason = _read_facets_file(directory, flow['decks_facets'])
        if reason:
            faults[DECK_FACETS_FAULT_KEY] = reason
    return faults

def _read_pack(gid: str, path: pathlib.Path, deck_faults: 'dict[str, dict[str, str]] | None'=None, lines_out: 'dict[str, dict] | None'=None) -> dict:
    try:
        raw = path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        raise GenreError(f'genre {gid!r}: {path} could not be read: {exc}') from exc
    try:
        pack = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GenreError(f'genre {gid!r}: {path} is not valid JSON: {exc}') from exc
    if not isinstance(pack, dict):
        _fail(gid, f'{path} holds a {type(pack).__name__}, not an object')
    try:
        _validate(gid, pack)
    except GenreError:
        raise
    except Exception as exc:
        raise GenreError(f'genre {gid!r}: malformed pack — validation raised {type(exc).__name__}: {exc}') from exc
    faults = _deck_file_faults(pack, path.parent)
    if faults:
        if deck_faults is None:
            _fail(gid, '; '.join(faults.values()))
        deck_faults[gid] = faults
        for reason in faults.values():
            logger.error('genre %s: %s', gid, reason)
    try:
        lines = brief_lines.served(brief_lines.read(path.parent, pack))
    except brief_lines.Refused as exc:
        _fail(gid, f'{brief_lines.FILE_NAME}: {exc}')
    if lines_out is not None and lines:
        lines_out[gid] = lines
    return pack

def load(directory: pathlib.Path | None=None) -> dict[str, dict]:
    root = directory or GENRES_DIR
    if not root.is_dir():
        raise GenreError(f'no genres directory at {root}')
    packs: dict[str, dict] = {}
    quarantine: dict[str, str] = {}
    disabled_now: dict[str, str] = {}
    deck_faults_now: dict[str, dict[str, str]] = {}
    lines_now: dict[str, dict] = {}
    dirs_now: dict[str, pathlib.Path] = {}
    roots = [root] + ([] if directory is not None else list(runtime().additional_packages_dirs))
    for child in [child for location in roots for child in installed_dirs(location)]:
        if child.name in packs:
            raise GenreError(f'Duplicate installed theme {child.name!r}; remove the conflicting registration')
        path = child / 'genre.json'
        if is_disabled(child):
            disabled_now[child.name] = f'turned off ({child / DISABLED_MARKER})'
            logger.info('genre pack disabled and NOT loaded: %s', child.name)
            continue
        try:
            packs[child.name] = _read_pack(child.name, path, deck_faults_now, lines_now)
            dirs_now[child.name] = child
        except GenreError as exc:
            if child.name in SHIPPED_PACKS:
                raise
            quarantine[child.name] = str(exc)
            logger.error('genre pack quarantined and NOT loaded: %s', exc)
    if not packs:
        refused = ' Quarantined: ' + '; '.join((f'{gid} ({why})' for gid, why in quarantine.items())) if quarantine else ''
        off = ' Disabled: ' + ', '.join(sorted(disabled_now)) if disabled_now else ''
        raise GenreError(f'no genre loaded from {root}. Every genre failed to parse, is switched off, or the directory is empty; the server does not start without one.{refused}{off}')
    _REGISTRY.clear()
    _REGISTRY.update(packs)
    _QUARANTINE.clear()
    _QUARANTINE.update(quarantine)
    _BRIEF_LINES.clear()
    _BRIEF_LINES.update(lines_now)
    _DISABLED.clear()
    _DISABLED.update(disabled_now)
    _DECK_FAULTS.clear()
    _DECK_FAULTS.update(deck_faults_now)
    _PACK_DIRS.clear()
    _PACK_DIRS.update(dirs_now)
    return packs

def pack_dir(gid: str) -> pathlib.Path:
    return _PACK_DIRS.get(gid) or GENRES_DIR / gid

def deck_faults() -> dict[str, dict[str, str]]:
    return {gid: dict(faults) for gid, faults in _DECK_FAULTS.items()}

def quarantined() -> dict[str, str]:
    return dict(_QUARANTINE)

def disabled() -> dict[str, str]:
    return dict(_DISABLED)

def validate_pack_dir(gid: str, directory: pathlib.Path) -> dict:
    return _read_pack(gid, directory / 'genre.json')

def _ensure() -> None:
    if not _REGISTRY:
        load()

def ids() -> tuple[str, ...]:
    _ensure()
    return tuple(dict.fromkeys((*_REGISTRY, *_SNAPSHOT_OVERRIDES.get())))

def exists(gid: str) -> bool:
    if gid in _SNAPSHOT_OVERRIDES.get():
        return True
    _ensure()
    return gid in _REGISTRY

def _require(gid: str) -> dict:
    pinned = _SNAPSHOT_OVERRIDES.get().get(gid)
    if pinned is not None:
        return pinned
    _ensure()
    pack = _REGISTRY.get(gid)
    if pack is None:
        raise GenreError(f'unknown genre {gid!r}; loaded: {sorted(_REGISTRY)}')
    return pack

def pack(gid: str, locale: str | None=None) -> dict:
    from . import i18n
    source = _require(gid)
    flat: dict = {}
    for block in _FLAT_BLOCKS:
        flat.update(source[block])
    return i18n.localise_pack(flat, gid, locale or i18n.BASE)

def served_brief_lines(gid: str) -> dict | None:
    _ensure()
    return _BRIEF_LINES.get(gid)

def registry(locale: str | None=None) -> dict[str, dict]:
    _ensure()
    return {gid: pack(gid, locale) for gid in ids()}
_IDENTITY: dict[str, tuple[dict, dict]] = {}

def package_identity(gid: str) -> dict:
    from . import pack_contracts
    config = _require(gid)
    if gid in _SNAPSHOT_OVERRIDES.get():
        return pack_contracts.package_identity(config)
    hit = _IDENTITY.get(gid)
    if hit is not None and hit[0] is config:
        return dict(hit[1])
    identity = pack_contracts.package_identity(config)
    _IDENTITY[gid] = (config, identity)
    return dict(identity)

def snapshot(gid: str) -> dict:
    from . import pack_contracts
    return pack_contracts.snapshot(_require(gid))
package_provenance = snapshot

def snapshot_of(config: dict) -> dict:
    from . import pack_contracts
    _validate(config['id'], config)
    return pack_contracts.snapshot(config)

@functools.lru_cache(maxsize=16)
def _verified_config(canonical_snapshot: bytes) -> dict:
    from . import pack_contracts
    from .services.writer_prompts import SYSTEMS
    value = json.loads(canonical_snapshot)
    config = pack_contracts.verified_snapshot(value, set(SYSTEMS))
    _validate(config['id'], config)
    return config

def verified_snapshot(value: dict) -> dict:
    from . import pack_contracts
    return copy.deepcopy(_verified_config(pack_contracts.canonical_bytes(value)))

@contextlib.contextmanager
def using_snapshot(value: dict):
    config = verified_snapshot(value)
    previous = _SNAPSHOT_OVERRIDES.set({**_SNAPSHOT_OVERRIDES.get(), config['id']: config})
    try:
        yield config
    finally:
        _SNAPSHOT_OVERRIDES.reset(previous)

def _contract_config(gid: str, pinned: dict | None) -> dict:
    if pinned is None:
        return _require(gid)
    from . import pack_contracts
    config = _verified_config(pack_contracts.canonical_bytes(pinned))
    if config['id'] != gid:
        raise GenreError(f"snapshot for {config['id']!r} cannot be used as {gid!r}")
    return config

def capabilities(gid: str, snapshot: dict | None=None) -> dict:
    from . import pack_contracts
    from .services.writer_prompts import SYSTEMS
    return pack_contracts.capabilities(_contract_config(gid, snapshot), set(SYSTEMS))

def require_writer_kind(gid: str, kind: str, snapshot: dict | None=None) -> None:
    from . import pack_contracts
    from .services.writer_prompts import SYSTEMS
    pack_contracts.require_writer_kind(_contract_config(gid, snapshot), kind, set(SYSTEMS))

def authoring(gid: str, snapshot: dict | None=None) -> dict:
    from . import pack_authoring
    return pack_authoring.for_config(_contract_config(gid, snapshot))

def subject_language(gid: str, noun: str | None=None) -> dict | None:
    identity = _require(gid)['identity']
    primary = identity['subject_noun']
    if noun is not None and noun != primary:
        return None
    if 'subject_pronouns' not in identity:
        return None
    return {'noun': primary, 'plural': identity['subject_noun_plural'], 'pronouns': list(identity['subject_pronouns'])}

def attribute_schema(gid: str, kind: str, snapshot: dict | None=None) -> dict:
    from . import pack_contracts
    return pack_contracts.attribute_schema(_contract_config(gid, snapshot), kind)

def writer_fill_schema(gid: str, kind: str, snapshot: dict | None=None) -> dict:
    from . import pack_contracts
    return pack_contracts.writer_fill_schema(_contract_config(gid, snapshot), kind)

def validate_attributes(gid: str, kind: str, values: dict, snapshot: dict | None=None) -> dict:
    from . import pack_contracts
    return pack_contracts.validate_attributes(_contract_config(gid, snapshot), kind, values)

def render_attributes(gid: str, kind: str, values: dict, snapshot: dict | None=None) -> str:
    from . import pack_contracts
    return pack_contracts.render_attributes(_contract_config(gid, snapshot), kind, values)

def activation_status(directory: pathlib.Path | None=None) -> dict[str, dict]:
    from . import pack_contracts
    _ensure()
    result = {gid: {'active': package_identity(gid), 'installed': None, 'state': 'missing_on_disk'} for gid in _REGISTRY}
    for child in installed_dirs(directory or GENRES_DIR):
        row = result.setdefault(child.name, {'active': None, 'installed': None})
        if is_disabled(child):
            row['state'] = 'disabled_on_disk'
            continue
        try:
            row['installed'] = pack_contracts.package_identity(validate_pack_dir(child.name, child))
            row['state'] = 'active' if row['installed'] == row['active'] else 'activation_required'
        except GenreError as exc:
            row.update(state='invalid_on_disk', error=str(exc))
    return result
SUBJECT_CLASSES = ('person', 'creature', 'object')
NON_PERSON_CLASSES = ('creature', 'object')

def switched_off() -> frozenset[str]:
    out = set()
    if not GENRES_DIR.exists():
        return frozenset()
    for path in GENRES_DIR.iterdir():
        if path.is_dir() and (path / 'DISABLED').exists():
            out.add(path.name)
    return frozenset(out)
LAW_NAMES = frozenset({'art_direction', 'age', 'skin', 'hands', 'physics', 'form', 'affirmative', 'mouth', 'hero_grammar', 'shot_vocabulary', 'crop_priority', 'soul_is', 'plate_soul_is', 'must_cover_is', 'shot_type_is', 'shapes_is', 'shape_is', 'progression_is', 'freedom', 'face_accessory', 'recast', 'card_age'})
ASK_NAMES = frozenset({'card_person', 'card_soul'})

def ask(gid: str, name: str) -> str | None:
    try:
        declared = _require(gid).get('asks')
    except Exception:
        return None
    if not isinstance(declared, dict):
        return None
    text = declared.get(name)
    if not isinstance(text, str) or not text.strip():
        return None
    return text

def law(gid: str, name: str) -> str | None:
    try:
        declared = _require(gid).get('laws')
    except Exception:
        return None
    if not isinstance(declared, dict):
        return None
    text = declared.get(name)
    if not isinstance(text, str) or not text.strip():
        return None
    return text
STORED_ONCE_KINDS = frozenset({'card_looks', 'scene_brief', 'brief_parts', 'brief_keep', 'look_design', 'look_plan', 'scene_novel'})

def authored_text(gid: str) -> dict[str, str]:
    try:
        pack = _require(gid)
    except Exception:
        return {}
    out: dict[str, str] = {}
    for block in ('prompts', 'laws', 'asks'):
        declared = pack.get(block)
        if not isinstance(declared, dict):
            continue
        for key, text in declared.items():
            if block == 'prompts' and key in STORED_ONCE_KINDS:
                continue
            if isinstance(text, str):
                out[f'{block}.{key}'] = text
    return out

def prompt_body(gid: str, kind: str) -> str | None:
    try:
        declared = _require(gid).get('prompts')
    except Exception:
        return None
    if not isinstance(declared, dict):
        return None
    body = declared.get(kind)
    if not isinstance(body, str) or not body.strip():
        return None
    return body

def subject_class(gid: str) -> str:
    try:
        declared = _require(gid)['identity'].get('subject_class')
    except Exception:
        return 'person'
    value = str(declared or '').strip().lower()
    return value if value in SUBJECT_CLASSES else 'person'
CONDITION_LEAD_WORN = 'Wearing '
CONDITION_LEAD = 'Wardrobe — '
CONDITION_GRAMMARS = ('garment', 'plain')
DEFAULT_CONDITION_GRAMMAR = 'garment'

def condition_lead(gid: str | None, *, worn: bool) -> str:
    default = CONDITION_LEAD_WORN if worn else CONDITION_LEAD
    key = 'condition_lead_worn' if worn else 'condition_lead'
    try:
        declared = _require(str(gid or ''))['render'].get(key)
    except Exception:
        return default
    if not isinstance(declared, str) or '{' in declared:
        return default
    return declared

def condition_partial(gid: str | None) -> str | None:
    try:
        value = _require(str(gid or ''))['render'].get('condition_lead_partial')
    except Exception:
        return None
    return value if isinstance(value, str) and value and ('{' not in value) else None

def condition_bare(gid: str | None) -> str | None:
    try:
        value = _require(str(gid or ''))['render'].get('condition_bare')
    except Exception:
        return None
    return value.strip() if isinstance(value, str) and value.strip() and ('{' not in value) else None

def garment_crop_keeps_outfit(gid: str | None) -> bool:
    try:
        return _require(str(gid or ''))['render'].get('garment_crop_keeps_outfit') is True
    except Exception:
        return False

def condition_grammar(gid: str | None) -> str:
    try:
        declared = _require(str(gid or ''))['render'].get('condition_grammar')
    except Exception:
        return DEFAULT_CONDITION_GRAMMAR
    value = str(declared or '').strip().lower()
    return value if value in CONDITION_GRAMMARS else DEFAULT_CONDITION_GRAMMAR

def condition_required(gid: str) -> bool:
    try:
        declared = _require(gid)['identity'].get('condition_required')
    except Exception:
        return True
    return False if declared is False else True

def prints_age(gid: str) -> bool:
    try:
        declared = _require(gid)['identity'].get('prints_age')
    except Exception:
        return True
    return True if declared is None else bool(declared)

def prints_face(gid: str) -> bool:
    try:
        return bool(_require(gid)['identity'].get('prints_face'))
    except Exception:
        return False

def doctrine(gid: str) -> dict:
    return dict(_require(gid)['doctrine'])

def register_skips(gid: object) -> frozenset[str]:
    try:
        declared = _require(str(gid or '').strip())['doctrine'].get('register_skips')
    except Exception:
        return frozenset()
    return frozenset((str(k) for k in declared)) if isinstance(declared, list) else frozenset()

def composure(gid: str) -> dict:
    return _require(gid)['composure']

def has_emotion(gid: str) -> bool:
    try:
        return bool(capabilities(gid).get('emotion', False))
    except Exception:
        return False

def brief_worn(gid: object) -> list[dict]:
    try:
        declared = _require(str(gid or '').strip()).get('brief_worn') or []
    except Exception:
        return []
    if not isinstance(declared, list):
        return []
    return [dict(item) for item in declared if isinstance(item, dict)]

def has_face_accessory(gid: str) -> bool:
    try:
        return bool(capabilities(gid).get('face_accessory', False))
    except Exception:
        return False

def has_wardrobe_state(gid: str) -> bool:
    try:
        return bool(capabilities(gid).get('wardrobe_state', False))
    except Exception:
        return False

def has_extended_framing(gid: object) -> bool:
    gid = str(gid or '').strip()
    if not gid:
        return False
    try:
        return bool(capabilities(gid).get('extended_framing', False))
    except Exception:
        return False

def has_headless_crops(gid: object) -> bool:
    gid = str(gid or '').strip()
    if not gid:
        return False
    try:
        return bool(capabilities(gid).get('headless_crops', False))
    except Exception:
        return False

def casting(gid: object, kind: str='card_fields') -> dict | None:
    gid = str(gid or '').strip()
    if not gid:
        return None
    try:
        source = _require(gid)
        declared = (source.get('form') or {}).get('casting')
        prompts = source.get('prompts')
    except Exception:
        return None
    if not isinstance(declared, dict) or not declared.get('lanes'):
        return None
    for needed in dict.fromkeys(('card_fields', str(kind))):
        body = prompts.get(needed) if isinstance(prompts, dict) else None
        if not isinstance(body, str) or not body.strip():
            return None
    return copy.deepcopy(declared)

def unique_first_names(gid: object) -> bool:
    gid = str(gid or '').strip()
    if not gid:
        return False
    try:
        source = _require(gid)
        declared = ((source.get('form') or {}).get('casting') or {}).get('unique_first_names')
        body = (source.get('prompts') or {}).get('card_fields')
    except Exception:
        return False
    return declared is True and isinstance(body, str) and bool(body.strip())

def casting_looks(gid: object) -> dict | None:
    declared = casting(gid, 'card_looks')
    if not declared:
        return None
    looks = declared.get('looks')
    if not isinstance(looks, dict) or not looks.get('otypes_by_lane'):
        return None
    try:
        body = _require(str(gid).strip()).get('prompts', {}).get('outfit_fields')
    except Exception:
        return None
    if not isinstance(body, str) or not body.strip():
        return None
    return copy.deepcopy(looks)

def casting_served(casting_block: dict, gid: str | None=None) -> dict:
    looks = casting_block.get('looks')
    if not casting_block.keys() & CASTING_DEAL_KEYS and (not isinstance(looks, dict)):
        return casting_block
    out = {k: v for k, v in casting_block.items() if k not in CASTING_DEAL_KEYS}
    accents = casting_block.get('accents')
    pills: list[dict] = []
    if isinstance(accents, dict):
        for item in accents.get('items') or []:
            if not isinstance(item, dict) or not item.get('pill'):
                continue
            target = item.get('target') or {}
            if item.get('retired'):
                continue
            pill = {'key': item['key'], 'label': item['pill'], 'text': item['pill_text'], 'kind': item.get('kind')}
            if item.get('kind') == 'styling':
                pill['look_slots'] = list(item.get('look_slots') or [])
                if item.get('themes'):
                    pill['themes'] = list(item['themes'])
            if 'axis' in target:
                pill['axis'], pill['options'] = (target['axis'], list(target.get('options') or []))
            pills.append(pill)
    for mark in casting_block.get('marks') or []:
        if isinstance(mark, dict) and mark.get('pill'):
            text = str(mark['text']).strip()
            pills.append({'key': mark['key'], 'label': mark['pill'], 'text': f'{text[:1].upper()}{text[1:]}.', 'kind': 'identity'})
    if pills:
        out['accent_pills'] = pills
    if isinstance(looks, dict):
        if gid is None or casting_looks(gid):
            out['looks'] = {k: v for k, v in looks.items() if k not in CASTING_LOOKS_DEAL_KEYS}
            if isinstance(out['looks'].get('bundles'), list):
                out['looks']['bundles'] = [{'label': b.get('label'), 'looks': list(b.get('looks') or [])} for b in out['looks']['bundles'] if isinstance(b, dict)]
            themes = [{'slot': slot.get('key'), 'theme': theme.get('name'), 'group': theme.get('group') or '', 'group_label': theme.get('group_label') or theme.get('group') or ''} for slot in looks.get('slots') or [] if isinstance(slot, dict) for theme in slot.get('themes') or [] if isinstance(theme, dict)]
            if themes and any((t['group'] for t in themes)):
                out['looks']['look_themes'] = themes
                out['looks']['look_slots'] = [{'key': s.get('key'), 'label': s.get('label') or s.get('key')} for s in looks.get('slots') or [] if isinstance(s, dict)]
            designer = designer_view(casting_block)
            if designer:
                out['looks']['designer'] = designer
        else:
            out.pop('looks', None)
    return out
_DESIGNER_HAND_AXES = ('pattern', 'material', 'legwear', 'footwear')

def designer_view(casting_block: dict) -> dict | None:
    looks = casting_block.get('looks') if isinstance(casting_block, dict) else None
    designer = (looks or {}).get('designer') if isinstance(looks, dict) else None
    if not isinstance(designer, dict):
        return None

    def hands_of(narrow: object) -> dict:
        narrow = narrow if isinstance(narrow, dict) else {}
        return {a: list(narrow[a]) for a in _DESIGNER_HAND_AXES if isinstance(narrow.get(a), list)}
    groups: list[dict] = []
    seen: set[str] = set()
    slots = []
    for slot in looks.get('slots') or []:
        if not isinstance(slot, dict) or not slot.get('designer'):
            continue
        slot_hands = hands_of(slot.get('hands'))
        themes = []
        for theme in slot.get('themes') or []:
            if not isinstance(theme, dict):
                continue
            key = str(theme.get('group') or '')
            if key and key not in seen:
                seen.add(key)
                groups.append({'key': key, 'label': theme.get('group_label') or key})
            themes.append({'theme': theme.get('name'), 'title': theme.get('title') or theme.get('name'), 'group': key, 'otypes': list(theme.get('otypes') or slot.get('otypes') or []), 'palettes': [list(p) for p in theme.get('palettes') or slot.get('palettes') or []], 'hands': {**slot_hands, **hands_of(theme.get('hands'))}})
        slots.append({'key': slot.get('key'), 'label': slot.get('label') or slot.get('key'), 'otypes': list(slot.get('otypes') or []), 'palettes': [list(p) for p in slot.get('palettes') or []], 'hands': slot_hands, 'themes': themes})
    return {'dress_label': designer.get('dress_label_text') or designer.get('dress_label'), 'groups': groups, 'slots': slots}

def piece_materials(gid: str | None) -> list[str]:
    gid = str(gid or '').strip()
    if not gid:
        return []
    try:
        declared = _require(gid)['form'].get('piece_materials')
    except Exception:
        return []
    return [str(v) for v in declared] if isinstance(declared, list) else []

def plate_copies_garments(gid: str | None) -> bool:
    gid = str(gid or '').strip()
    if not gid:
        return False
    try:
        return _require(gid)['form'].get('plate_copies_garments') is True
    except Exception:
        return False

def declares_axis(gid: str, column: str) -> bool:
    try:
        flat = pack(gid)
    except Exception:
        return False
    for block in ('axes', 'outfit_axes'):
        for axis in flat.get(block) or ():
            if isinstance(axis, dict) and axis_column(axis) == column:
                return True
    for field in flat.get('detail_fields') or ():
        if (axis_column(field) if isinstance(field, dict) else field) == column:
            return True
    return False

def composure_baseline(gid: str) -> str:
    try:
        rungs = composure(gid).get('rungs') or []
        return str(rungs[0].get('key') or '') if rungs else ''
    except Exception:
        return ''

def composure_ceiling(gid: str) -> str:
    try:
        hit = composure_rung(gid, str(composure(gid).get('ceiling') or ''))
    except Exception:
        return ''
    return str(hit['key']) if hit else ''

def composure_earned(gid: str, role: str) -> tuple[str, ...]:
    try:
        rungs = composure(gid).get('rungs') or []
    except Exception:
        return ()
    return tuple((str(r['key']) for r in rungs if r.get('earned') == role))

def composure_rung(gid: str, key: str) -> dict | None:
    want = (key or '').strip().lower()
    if not want:
        return None
    for rung in composure(gid).get('rungs') or []:
        if str(rung.get('key') or '').lower() == want:
            return dict(rung)
    return None

def flow_shapes(gid: str) -> list[dict]:
    try:
        flow = _require(gid).get('flow') or {}
    except Exception:
        return []
    return [dict(s) for s in flow.get('shapes') or []]

def flow_shape(gid: str, key: str) -> dict | None:
    want = (key or '').strip().lower()
    if not want:
        return None
    for shape in flow_shapes(gid):
        if str(shape.get('key') or '').lower() == want:
            return dict(shape)
    return None

def archetypes(gid: str) -> list[dict]:
    try:
        flow = _require(gid).get('flow') or {}
    except Exception:
        return []
    return [dict(a) for a in flow.get('archetypes') or []]

def away_every(gid: str) -> int:
    try:
        every = (_require(gid).get('flow') or {}).get('away_every', 3)
    except Exception:
        return 3
    return every if type(every) is int and every >= 1 else 3

def shot_mix(gid: str) -> dict:
    try:
        mix = (_require(gid).get('flow') or {}).get('shot_mix')
    except Exception:
        return {}
    return dict(mix) if isinstance(mix, dict) else {}

def retired_poses(gid: object) -> 'tuple[str, ...]':
    try:
        poses = (_require(str(gid)).get('flow') or {}).get('retired_poses') or []
    except Exception:
        return ()
    return tuple((p for p in poses if isinstance(p, str) and p.strip()))

def top_rung_bare(gid: str) -> 'tuple[int, tuple[str, ...]] | None':
    try:
        block = (_require(gid).get('flow') or {}).get('top_rung_bare')
    except Exception:
        return None
    if not isinstance(block, dict) or type(block.get('rung')) is not int:
        return None
    covers = tuple((w for w in block.get('covers') or [] if isinstance(w, str) and w))
    return (block['rung'], covers) if covers else None
_NOVELIST_KEYS = frozenset({'_note', 'look_lead', 'look_close', 'worn_lead', 'shot_lead'})

def novelist(gid: object) -> dict | None:
    try:
        block = (_require(str(gid)).get('flow') or {}).get('novelist')
    except Exception:
        return None
    return block if isinstance(block, dict) and block.get('look_lead') else None

def wearing_one_way(gid: str) -> bool:
    try:
        return (_require(gid).get('flow') or {}).get('wearing_one_way') is True
    except Exception:
        return False

def looks_library(gid: object) -> dict | None:
    looks = casting_looks(gid)
    if not looks or not isinstance(looks.get('library'), dict):
        return None
    try:
        body = _require(str(gid).strip()).get('prompts', {}).get('look_design')
    except Exception:
        return None
    if not isinstance(body, str) or not body.strip():
        return None
    return copy.deepcopy(looks['library'])

def brief_expand(gid: str) -> dict | None:
    try:
        block = (_require(gid).get('flow') or {}).get('brief_expand')
    except Exception:
        return None
    if not (isinstance(block, dict) and block.get('deal')):
        return None
    if novelist(gid) is not None:
        return None
    return _without_off_decks(block)

def _without_off_decks(block: dict) -> dict:
    cards = block.get('frame_cards')
    off = set((cards or {}).get('off') or []) if isinstance(cards, dict) else set()
    if not off:
        return block
    fc = dict(cards)
    fc['decks'] = {d: v for d, v in (fc.get('decks') or {}).items() if d not in off}
    for key in ('sparse', 'apart', 'yields', 'ordered'):
        if isinstance(fc.get(key), list):
            fc[key] = [d for d in fc[key] if d not in off]
    if isinstance(fc.get('rules'), dict):
        fc['rules'] = {d: r for d, r in fc['rules'].items() if d not in off}
    if isinstance(fc.get('clashes'), list):
        named = lambda n: str(n).split(':', 1)[0] in off
        fc['clashes'] = [c for c in fc['clashes'] if isinstance(c, dict) and (not named(c.get('card'))) and (not any((named(w) for w in c.get('with') or [])))]
    if isinstance(fc.get('last_frame'), dict) and fc['last_frame'].get('deck') in off:
        fc.pop('last_frame')
    if isinstance(fc.get('top_hold'), dict) and (fc['top_hold'].get('deck') in off or fc['top_hold'].get('replaces') in off):
        fc.pop('top_hold')
    fc.pop('off', None)
    out = dict(block)
    out['frame_cards'] = fc
    return out

def flow_decks(gid: str) -> list[dict]:
    try:
        flow = _require(gid).get('flow') or {}
        decks = flow.get('decks') or []
        return [copy.deepcopy(d) for d in decks if isinstance(d, dict)]
    except Exception:
        return []

def flow_deck(gid: str, key: str) -> dict | None:
    want = str(key or '').strip().lower()
    if not want:
        return None
    for deck in flow_decks(gid):
        if str(deck.get('key') or '').lower() == want:
            return deck
    return None

def deck_for_slot(gid: str, slot: str) -> dict | None:
    for deck in flow_decks(gid):
        if deck.get('slot') == slot:
            return deck
    return None

def decks_switch(gid: str) -> str:
    try:
        flow = _require(gid).get('flow') or {}
        switch = flow.get('decks_switch')
        if isinstance(switch, str) and switch and flow_decks(gid):
            return switch
    except Exception:
        pass
    return ''

def decks_on(gid: str, values: object) -> bool:
    switch = decks_switch(gid)
    return bool(switch) and isinstance(values, dict) and (values.get(switch) is True)

def decks_yields(gid: str) -> dict:
    try:
        flow = _require(gid).get('flow') or {}
        raw = flow.get('decks_yields')
        if not isinstance(raw, dict) or not decks_switch(gid):
            return {}
        rungs = [r for r in raw.get('presence_body_rungs') or [] if type(r) is int]
        out: dict = {'presence_body_rungs': sorted(set(rungs)), 'composure_body': raw.get('composure_body') is True}
        for name in ('light_rungs', 'hands_rungs'):
            if name in raw:
                out[name] = sorted({r for r in raw.get(name) or [] if type(r) is int})
        return out
    except Exception:
        return {}

def beat_gaze(gid: str) -> dict:
    try:
        raw = (_require(gid).get('flow') or {}).get('beat_gaze')
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}

def decks_notes(gid: str) -> dict[str, str]:
    try:
        flow = _require(gid).get('flow') or {}
        raw = flow.get('decks_notes')
        if not isinstance(raw, dict) or not decks_switch(gid):
            return {}
        return {k: v for k, v in raw.items() if isinstance(k, str) and (not k.startswith('_')) and (':' not in k) and isinstance(v, str) and v.strip()}
    except Exception:
        return {}

def deck_note(gid: str, deck: str, kind: str) -> str:
    try:
        flow = _require(gid).get('flow') or {}
        raw = flow.get('decks_notes')
        if not isinstance(raw, dict) or not decks_switch(gid):
            return ''
        text = raw.get(f'{deck}:{kind}')
        return text.strip() if isinstance(text, str) else ''
    except Exception:
        return ''

def load_deck(gid: str, key: str) -> tuple[list[dict], str]:
    deck = flow_deck(gid, key)
    if deck is None:
        return ([], f'deck {str(key)!r} is not declared by {gid!r}')
    try:
        return _read_deck_file(pack_dir(gid), deck)
    except Exception as exc:
        return ([], f"deck {deck.get('key')!r} could not be read: {exc.__class__.__name__}")

def deck_cards(gid: str, key: str) -> list[dict]:
    return load_deck(gid, key)[0]

def deck_facts(gid: str) -> dict[str, dict]:
    try:
        raw = (_require(gid).get('flow') or {}).get('decks_facts')
        if not isinstance(raw, dict) or not decks_switch(gid):
            return {}
        return {k: copy.deepcopy(v) for k, v in raw.items() if isinstance(k, str) and (not k.startswith('_')) and isinstance(v, dict)}
    except Exception:
        return {}

def decks_hands(gid: str) -> dict[int, int]:
    try:
        raw = (_require(gid).get('flow') or {}).get('decks_hands')
        if not isinstance(raw, dict) or not decks_switch(gid):
            return {}
        return {int(k): int(v) for k, v in raw.items() if isinstance(k, str) and k.isdigit() and (type(v) is int)}
    except Exception:
        return {}

def _rulebook_book(gid: str, name: object) -> dict | None:
    want = str(name or '').strip().casefold()
    if not want or want == CUSTOM_RULEBOOK.casefold():
        return None
    for book in rulebooks(gid):
        if str(book['name']).strip().casefold() == want:
            return book
    return None

def rulebook_look(gid: str, name: object) -> str:
    book = _rulebook_book(gid, name)
    return ' '.join(str((book or {}).get('look') or '').split())

def rulebook_decks(gid: str, name: object) -> dict[str, dict]:
    try:
        book = _rulebook_book(gid, name)
        entries = book.get('decks') if book else None
        if not isinstance(entries, dict) or not decks_switch(gid):
            return {}
        return {k: copy.deepcopy(v) for k, v in entries.items() if isinstance(k, str) and (not k.startswith('_')) and isinstance(v, dict)}
    except Exception:
        return {}

def rulebook_hands_held(gid: str, name: object) -> int:
    try:
        book = _rulebook_book(gid, name)
        held = book.get('hands_held') if book else 0
        return held if type(held) is int and held > 0 else 0
    except Exception:
        return 0

def free_hands(gid: str, rung: object, rulebook: object='') -> int | None:
    try:
        budget = decks_hands(gid)
        if int(rung) not in budget:
            return None
        return max(0, budget[int(rung)] - rulebook_hands_held(gid, rulebook))
    except Exception:
        return None

def load_facets(gid: str) -> tuple[dict, str]:
    try:
        declaration = (_require(gid).get('flow') or {}).get('decks_facets')
        if not isinstance(declaration, dict) or not decks_switch(gid):
            return ({}, f'{gid!r} declares no facet table')
        return _read_facets_file(pack_dir(gid), declaration)
    except Exception as exc:
        return ({}, f'the facet table could not be read: {exc.__class__.__name__}')

def deck_vocab(gid: str, fact: str) -> tuple[list[str], str]:
    decl = deck_facts(gid).get(str(fact))
    if not decl or decl.get('source') != 'answer':
        return ([], f'{fact!r} is not an answer fact {gid!r} declares')
    table, fault = load_facets(gid)
    if fault:
        return ([], fault)
    entries = table.get(decl['vocab']['list'])
    field = decl['vocab']['field']
    if not isinstance(entries, list):
        return ([], f"the facet table holds no list {decl['vocab']['list']!r}")
    keys = [str(e.get(field) if isinstance(e, dict) else e).strip().lower() for e in entries if (e.get(field) if isinstance(e, dict) else e)]
    if not keys:
        return ([], f"the facet table's list {decl['vocab']['list']!r} is empty")
    return (keys, '')

def rung_curve(total: int, ceiling: object, held_share: 'float | None'=None) -> list[int]:
    if total < 1:
        return []
    try:
        top = max(1, min(4, int(ceiling or 1)))
    except (TypeError, ValueError):
        top = 1
    if total == 1 or top == 1:
        return [top] * total
    held = -(-total * 2 // 5) if held_share is None else max(1, min(total - 1, math.ceil(total * float(held_share))))
    lower = total - held
    span = top - 1
    if lower >= span:
        base, extra = divmod(lower, span)
        counts = [base + (1 if i >= span - extra else 0) for i in range(span)]
        below = [r for r in range(1, top) for _ in range(counts[r - 1])]
    else:
        below = sorted([1] + list(range(top - 1, 1, -1))[:max(0, lower - 1)])
    return below + [top] * held

def deal_rungs(gid: str, ceiling: object, count: int, placed: 'list[int] | tuple[int, ...]'=(), held_share: 'float | None'=None) -> list[int]:
    try:
        flow = _require(gid).get('flow') or {}
    except Exception:
        return []
    if flow.get('deal_rungs') is not True or count < 1:
        return []
    try:
        top = max(1, min(4, int(ceiling or 1)))
    except (TypeError, ValueError):
        return []
    done = [int(r) for r in placed if isinstance(r, int) or str(r).isdigit()]
    total = len(done) + count
    curve = rung_curve(total, top, held_share)
    peak = max(done, default=0)
    out: list[int] = []
    for rung in curve[len(done):]:
        peak = max(peak, rung)
        out.append(min(top, peak))
    return out

def archetype(gid: str, key: str) -> dict | None:
    want = (key or '').strip().lower()
    if not want:
        return None
    for a in archetypes(gid):
        if str(a.get('key') or '').lower() == want:
            return dict(a)
    return None

def aspect_class(aspect: str) -> str:
    parts = re.split('[^0-9.]+', str(aspect or '').strip())
    nums = [p for p in parts if p]
    if len(nums) < 2:
        return ''
    try:
        w, h = (float(nums[0]), float(nums[1]))
    except ValueError:
        return ''
    if w > h:
        return 'landscape'
    if h > w:
        return 'portrait'
    return ''
MEMORY_SETS = 6

def deal_seed(scene_id: str, salt: int) -> str:
    return scene_id if not salt else f'{scene_id}\x02{int(salt)}'

def recency_rank(recent: 'dict[str, int] | None', key: object) -> int:
    if not recent:
        return 0
    age = recent.get(str(key or '').strip().lower())
    return 0 if age is None else MEMORY_SETS - min(int(age), MEMORY_SETS - 1)

def deal_archetypes(gid: str, seed: str, aspect: str='', *, count: int | None=None, placed: 'tuple[str, ...] | list[str] | set[str]'=(), scales: 'list[str] | None'=None, recent: 'dict[str, int] | None'=None) -> list[dict]:
    arch = archetypes(gid)
    if placed:
        taken = {str(k).strip().lower() for k in placed if k}
        arch = [a for a in arch if str(a.get('key') or '').lower() not in taken]
    if scales:
        reachable = {str(s).strip().lower() for s in scales if s}
        arch = [a for a in arch if str(a.get('scale') or '').lower() in reachable]
    if not arch:
        return []
    try:
        cover = int((_require(gid).get('flow') or {}).get('cover', 1))
    except Exception:
        return []
    if count is not None:
        if count < 1:
            return []
        cover = min(cover, count)
    cover = max(1, min(cover, len(arch)))
    close = {'hips-to-upper-thigh', 'back detail', 'tight face', 'hands-and-fabric', 'feet-and-residual'}
    mid = {'waist-up', 'chest-up', 'head-and-shoulders'}
    want = aspect_class(aspect)

    def tier(a: dict) -> int:
        declared = a.get('formats')
        if not want or not declared or want in declared:
            return 0
        return 1

    def rank(pool: list[dict]) -> list[dict]:
        return sorted(pool, key=lambda a: (tier(a), recency_rank(recent, a.get('key')), hashlib.sha256(f"{seed}\x01{a.get('key')}".encode('utf-8')).hexdigest()))
    bands = {'close': rank([a for a in arch if a.get('scale') in close]), 'mid': rank([a for a in arch if a.get('scale') in mid]), 'wide': rank([a for a in arch if a.get('scale') not in close and a.get('scale') not in mid])}
    share = {'close': max(1, round(cover * 0.4)), 'mid': max(1, round(cover * 0.2))}
    share['wide'] = max(0, cover - share['close'] - share['mid'])
    out: list[dict] = []
    for band in ('close', 'mid', 'wide'):
        out.extend(bands[band][:share[band]])
    away = {str(a.get('key') or '') for a in archetypes(gid) if a.get('away') is True}
    room = max(1, cover // away_every(gid))
    if sum((1 for a in out if a.get('key') in away)) > room:
        keep, spare = ([], [])
        for a in out:
            (spare if a.get('key') in away and sum((1 for k in keep if k.get('key') in away)) >= room else keep).append(a)

        def band_of(a: dict) -> str:
            scale = a.get('scale')
            return 'close' if scale in close else 'mid' if scale in mid else 'wide'
        for a in spare:
            pool = [c for c in bands[band_of(a)] + rank(arch) if c.get('key') not in away and c not in keep]
            if pool:
                keep.append(pool[0])
        out = keep
    if len(out) < cover:
        rest = [a for a in rank(arch) if a not in out]
        rest.sort(key=lambda a: a.get('key') in away)
        out.extend(rest[:cover - len(out)])
    return out[:cover]

def deal_shapes(gid: str, seed: str, *, recent: 'dict[str, int] | None'=None, exclude: 'frozenset[str] | set[str] | tuple[str, ...]'=()) -> list[dict]:
    shapes = flow_shapes(gid)
    if exclude:
        away = {str(k).strip().lower() for k in exclude}
        left = [s for s in shapes if str(s.get('key') or '').strip().lower() not in away]
        shapes = left or shapes
    if not shapes:
        return []
    try:
        deal = int((_require(gid).get('flow') or {}).get('deal', 1))
    except Exception:
        return []
    deal = max(1, min(deal, len(shapes)))
    ranked = sorted(shapes, key=lambda s: (recency_rank(recent, s.get('key')), hashlib.sha256(f"{seed}\x00{s.get('key')}".encode('utf-8')).hexdigest()))
    return ranked[:deal]

def ladder(gid: str) -> dict:
    source = _require(gid)['ladder']
    return {'name': source['name'], 'rungs': [dict(r) for r in source['rungs']], 'caps_frame': bool(source.get('caps_frame'))}

def ladder_words(gid: str, locale: str | None=None) -> dict:
    from . import i18n
    chosen = locale or i18n.BASE

    def word(key: str) -> str:
        said = i18n.resolve(key, chosen, gid)
        return '' if said == key else said
    ladder = _require(gid)['ladder']
    labels = {str(rung.get('level')): str(rung.get('label') or '').strip() for rung in ladder.get('rungs') or []}
    hints = {str(level): word(f'ladder.hint.{level}') or labels.get(str(level), '').capitalize() for level in range(1, LADDER_RUNGS + 1)}
    return {'name': word('ladder.name') or str(ladder.get('name') or ''), 'hints': {level: line for level, line in hints.items() if line}}

def gates(gid: str) -> tuple[str, ...]:
    return tuple((g['id'] for g in _require(gid)['gates']))

def has_gate(gid: object, gate_id: str) -> bool:
    want = str(gate_id or '').strip()
    if not want:
        return True
    try:
        return want in gates(str(gid or '').strip())
    except Exception:
        return True

def soul_reach(gid: object, use: str) -> tuple[str, ...] | None:
    try:
        slots = (_require(str(gid))['soul'].get('reach') or {}).get(use)
    except Exception:
        return None
    return tuple(slots) if slots else None

def soul(gid: str) -> dict:
    import copy
    return copy.deepcopy(_require(gid)['soul'])
