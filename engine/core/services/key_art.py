from __future__ import annotations
import json
import logging
import re
logger = logging.getLogger('uvicorn.error')
SHEET_VERSION = 2
KIT_RENDERINGS = ('full', 'upper', 'close')
HOLD_KINDS = ('planted_before', 'planted_beside', 'held_upright', 'rested_on_shoulder', 'held_low', 'drawn_or_reversed', 'hands_on_hilts', 'object_raised', 'object_against_body', 'other')
SHOTS = ('presence', 'story', 'action')
FRAME_TYPES = ('presence', 'full', 'action', 'three_quarter', 'waist_up', 'close', 'detail', 'rear')
_EXTENT_TYPES = (('hands-and-fabric', 'detail'), ('feet-and-residual', 'detail'), ('back detail', 'detail'), ('macro', 'detail'), ('extreme close', 'detail'), ('tight crop', 'detail'), ('tight face', 'close'), ('head-and-shoulders', 'close'), ('chest-up', 'close'), ('waist-up', 'waist_up'), ('three-quarter', 'three_quarter'), ('full-length', 'full'), ('environmental wide', 'full'))
LOW_POSTURES = ('seated', 'crouching', 'kneeling', 'lying')
_REAR_VIEWS = ('three-quarter rear', 'full rear', 'from directly behind', 'rear view', 'from behind')
_HEIGHTS = (('directly overhead', 'high angle looking down'), ('high angle', 'high angle looking down'), ('low angle', 'low angle'), ('from below', 'low angle'), ('below eye level', 'low angle'), ('eye level', 'eye-level camera'))
SHEET_CAPS = {'kit_item': 24, 'kit_items': 6, 'weapon': 5, 'stare': 3, 'mouth': 8, 'substance': 7, 'motion': 18, 'motion_near': 9, 'field': 3, 'accent': 3, 'atmosphere': 8, 'world': 10, 'motif': 3}
_ABSENT_VALUES = frozenset({'', 'bare', 'bare legs', 'barefoot', 'solid', 'none'})

class KeyArtError(ValueError):
    pass

def config(genre: str | None) -> dict | None:
    gid = str(genre or '').strip().lower()
    if not gid:
        return None
    from .. import genres
    try:
        declared = genres.pack(gid).get('key_art')
    except Exception:
        return None
    return declared if isinstance(declared, dict) and declared else None

def declared(genre: str | None) -> bool:
    return config(genre) is not None

def pronouns(noun: str, genre: str | None) -> tuple[str, str]:
    from . import prompt_rules
    subject, possessive = prompt_rules.pronoun_forms((noun or '').strip().lower(), genre)[:2]
    return (subject[:1].upper() + subject[1:], possessive)

def _agree(template: str, subject: str) -> str:
    if subject.lower() != 'they':
        return template
    head, _, rest = template.partition(' ')
    if head.endswith('s') and (not head.endswith('ss')):
        head = head[:-1]
    return f'{head} {rest}'.strip()

def _article(word: str) -> str:
    return 'an' if word[:1].lower() in 'aeiou' else 'a'

def _join(items: list[str]) -> str:
    clean = [i.strip().rstrip('.,') for i in items if str(i or '').strip()]
    if len(clean) <= 1:
        return clean[0] if clean else ''
    if len(clean) == 2:
        return f'{clean[0]} and {clean[1]}'
    return f"{', '.join(clean[:-1])}, and {clean[-1]}"

def _sentence(text: object) -> str:
    text = ' '.join(str(text or '').split()).strip().rstrip('.,;')
    return f'{text[:1].upper()}{text[1:]}.' if text else ''

def _clause(text: object) -> str:
    return ' '.join(str(text or '').split()).strip().rstrip('.,;')

def _words(text: object) -> int:
    return len(str(text or '').split())

def parse_sheet(raw: object) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        value = json.loads(str(raw or '{}'))
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}

def dump_sheet(sheet: dict) -> str:
    return json.dumps(sheet, ensure_ascii=False, sort_keys=True)

def is_written(sheet: dict) -> bool:
    kit = sheet.get('kit') if isinstance(sheet, dict) else None
    return bool(isinstance(kit, dict) and kit.get('full'))

def fields_hash(outfit: dict) -> str:
    from . import prompt_rules
    return prompt_rules.source_hash(*(outfit.get(f) for f in prompt_rules.OUTFIT_PROMPT_FIELDS))

def is_stale(sheet: dict, outfit: dict) -> bool:
    return is_written(sheet) and sheet.get('fields_hash') != fields_hash(outfit)

def _hero_words(genre: str) -> list[str]:
    from .. import genres
    try:
        flat = genres.pack(genre)
    except Exception:
        return []
    words: set[str] = set()
    for axis in flat.get('axes') or ():
        if isinstance(axis, dict) and axis.get('key') in ('look', 'char_class'):
            words |= {str(o).lower() for o in axis.get('options') or () if str(o).strip()}
    return sorted(words, key=len, reverse=True)

def _strip_hero_lead(item: str, genre: str) -> str:
    words = _hero_words(genre)
    if not words:
        return item
    alt = '|'.join((re.escape(w) for w in words))
    out = re.sub(f"(?i)^(?:an?\\s+|the\\s+)?(?:adult\\s+)?(?:(?:{alt})\\s+)*(?:{alt})'s\\s+", '', item)
    return out or item

def _colour_tail(value: str, genre: str) -> str:
    head, sep, tail = (value or '').rpartition(' in ')
    if sep and head and _ends_on_colour(tail, genre):
        return tail.strip()
    return value
HEAD_COVERS = ('closed', 'open')
HEAD_PIECE_WORDS = 12

def _head_answer(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    cover = _clause(value.get('cover')).lower()
    piece = ' '.join(_clause(value.get('piece')).split()[:HEAD_PIECE_WORDS])
    return {'cover': cover, 'piece': piece} if cover in HEAD_COVERS and piece else None

def _kit_without_head(kit: dict, head: dict | None) -> dict:
    if not head:
        return kit
    named = re.split('\\s(?:of|with|in)\\s', head['piece'].lower(), maxsplit=1)[0].split()
    if not named:
        return kit
    noun = re.compile(f'\\b{re.escape(named[-1])}s?\\b', re.I)
    return {key: [i for i in items if not noun.search(i)] or items for key, items in kit.items()}

def head_cover(sheet: dict, head_off: object=False) -> dict:
    if head_off:
        return {}
    return _head_answer((sheet or {}).get('head')) or {}

def head_sentence(genre: str, head: dict) -> str:
    cfg = config(genre) or {}
    text = cfg.get(f"head_{(head or {}).get('cover')}")
    return text.format(piece=head['piece']) if isinstance(text, str) and text else ''

def normalise_sheet(answer: object, genre: str='') -> dict:
    a: dict = answer if isinstance(answer, dict) else {}
    kit_in: dict = a['kit'] if isinstance(a.get('kit'), dict) else {}
    kit = {}
    for key in KIT_RENDERINGS:
        items = kit_in.get(key)
        if isinstance(items, str):
            items = [items]
        kit[key] = [_strip_hero_lead(_clause(i), genre) for i in items or [] if _clause(i)][:SHEET_CAPS['kit_items']]
    element: dict = a['element'] if isinstance(a.get('element'), dict) else {}
    palette: dict = a['palette'] if isinstance(a.get('palette'), dict) else {}
    weapon = re.sub('(?i)^(a|an|the|his|her|their|its)\\s+', '', _clause(a.get('weapon')))
    field = re.sub('(?i)^desaturated\\s+', '', _clause(palette.get('field')))
    head = _head_answer(a.get('head'))
    kit = _kit_without_head(kit, head)
    return {**({'head': head} if head else {}), 'v': SHEET_VERSION, 'motif': _clause(a.get('motif')), 'kit': kit, 'weapon': weapon, 'stare': _clause(a.get('stare')), 'mouth': _clause(a.get('mouth')), 'element': {k: _clause(element.get(k)) for k in ('substance', 'motion', 'motion_near')}, 'palette': {'field': _colour_tail(field, genre), 'accent': _colour_tail(_clause(palette.get('accent')), genre)}, 'atmosphere': _clause(a.get('atmosphere')), 'world': _clause(a.get('world'))}

def lock_strings(sheet: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    kit = sheet.get('kit') or {}
    for key in KIT_RENDERINGS:
        for i, item in enumerate(kit.get(key) or []):
            out[f'kit.{key}[{i}]'] = item
    for key in ('weapon', 'stare', 'mouth', 'atmosphere', 'world'):
        if sheet.get(key):
            out[key] = sheet[key]
    for key, value in (sheet.get('element') or {}).items():
        if value:
            out[f'element.{key}'] = value
    for key, value in (sheet.get('palette') or {}).items():
        if value:
            out[f'palette.{key}'] = value
    return out

def dropdown_values(outfit: dict) -> list[str]:
    from . import prompt_rules
    values: list[str] = []
    for field in ('color', 'material', 'neckwear', 'legwear', 'footwear'):
        values.append(str(outfit.get(field) or ''))
    for piece in prompt_rules.parse_pieces(outfit.get('pieces') or ''):
        values.append(str(piece.get('color') or ''))
    seen: list[str] = []
    for v in values:
        clean = ' '.join(v.split()).strip()
        if clean.lower() in _ABSENT_VALUES or clean.lower() in (s.lower() for s in seen):
            continue
        seen.append(clean)
    return seen

def missing_dropdowns(sheet: dict, outfit: dict) -> list[str]:
    text = ' '.join((sheet.get('kit') or {}).get('full') or []).lower()
    return [v for v in dropdown_values(outfit) if not re.search(f'(?<![a-z]){re.escape(v.lower())}(?![a-z])', text)]

def _ends_on_colour(text: str, genre: str) -> bool:
    words = [w for w in re.split('[\\s-]+', (text or '').lower()) if w]
    vocabulary = set((config(genre) or {}).get('colour_words') or [])
    return bool(words) and words[-1] in vocabulary

def light_verb_ok(trace: str, genre: str) -> bool:
    text = ' '.join((trace or '').lower().split())
    verbs = (config(genre) or {}).get('light_verbs') or []
    return any((text == v or text.startswith(v + ' ') for v in verbs))

def sheet_problems(sheet: dict, outfit: dict, genre: str, meets: str='') -> list[str]:
    from . import prompt_repair, prompt_rules
    problems: list[str] = []
    kit = sheet.get('kit') or {}
    for key in KIT_RENDERINGS:
        items = kit.get(key) or []
        if not items:
            problems.append(f"kit.{key} is empty: give it one to {SHEET_CAPS['kit_items']} noun phrases.")
        if len(items) > SHEET_CAPS['kit_items']:
            problems.append(f"kit.{key} has {len(items)} items; the most is {SHEET_CAPS['kit_items']}.")
        for i, item in enumerate(items):
            if _words(item) > SHEET_CAPS['kit_item']:
                problems.append(f"kit.{key}[{i}] is {_words(item)} words; the most is {SHEET_CAPS['kit_item']}.")
    for key in ('stare', 'mouth', 'atmosphere', 'world'):
        if not sheet.get(key):
            problems.append(f'`{key}` is empty.')
        elif _words(sheet[key]) > SHEET_CAPS[key]:
            problems.append(f'`{key}` is {_words(sheet[key])} words; the most is {SHEET_CAPS[key]}.')
    if sheet.get('mouth') and (not sheet['mouth'].lower().startswith('the ')):
        problems.append('`mouth` must open with "the", naming the mouth or the jaw and the state it is held in.')
    if sheet.get('weapon'):
        if _words(sheet['weapon']) > SHEET_CAPS['weapon']:
            problems.append(f"`weapon` is {_words(sheet['weapon'])} words; the most is {SHEET_CAPS['weapon']}.")
        if re.match('(?i)(a|an|the|his|her|their|its)\\s', sheet['weapon']):
            problems.append('`weapon` is the bare noun phrase with no article; the application writes "the" in front of it.')
    for key in ('substance', 'motion', 'motion_near'):
        value = (sheet.get('element') or {}).get(key, '')
        if not value:
            problems.append(f'`element.{key}` is empty.')
        elif _words(value) > SHEET_CAPS[key]:
            problems.append(f'`element.{key}` is {_words(value)} words; the most is {SHEET_CAPS[key]}.')
    for key in ('field', 'accent'):
        value = (sheet.get('palette') or {}).get(key, '')
        if not value:
            problems.append(f'`palette.{key}` is empty.')
        elif _words(value) > SHEET_CAPS[key]:
            problems.append(f'`palette.{key}` is {_words(value)} words; the most is {SHEET_CAPS[key]}.')
    for name, text in lock_strings(sheet).items():
        negations = prompt_rules.find_negations(text)
        if negations:
            problems.append(f"`{name}` names an absence ({', '.join(negations)}); write what is there.")
        banned = prompt_rules.find_banned_terms(text)
        if banned:
            problems.append(f'`{name}`: {prompt_rules.banned_message(banned)}')
        removed: list[str] = []
        probe = text
        for strip in (prompt_repair.strip_youth_terms, prompt_repair.strip_substances, prompt_repair.strip_negations):
            probe, notes = strip(probe)
            removed.extend(notes)
        if removed:
            problems.append(f"`{name}` carries words this setting removes from every prompt ({'; '.join(removed)}); choose other words for it.")
    motif = sheet.get('motif', '')
    if not motif:
        problems.append('`motif` is empty: name the one theme this look is built around.')
    else:
        if _words(motif) > SHEET_CAPS['motif']:
            problems.append(f"`motif` is {_words(motif)} words; the most is {SHEET_CAPS['motif']}.")
        flat = ' '.join(motif.lower().replace('-', ' ').split())
        for key in KIT_RENDERINGS:
            for i, item in enumerate((sheet.get('kit') or {}).get(key) or []):
                if flat and flat in ' '.join(item.lower().replace('-', ' ').split()):
                    problems.append(f'kit.{key}[{i}] types the motif {motif!r} into the kit; name the pieces that carry it, never its words.')
    for key in ('field', 'accent'):
        value = (sheet.get('palette') or {}).get(key, '')
        if value and (not _ends_on_colour(value, genre)):
            problems.append(f'`palette.{key}` must end on a colour word; {value!r} ends on something else.')
    stare = sheet.get('stare', '')
    if stare and (not re.fullmatch("[A-Za-z'-]+, [A-Za-z'-]+", stare)):
        problems.append('`stare` is two words joined by a comma.')
    meets_words = {w for w in re.findall("[a-z'-]+", (meets or '').lower()) if len(w) >= 4 and w not in ('meets', 'then', 'them', 'they', 'their', 'with', 'that', 'this', 'from', 'into')}
    copied = [w for w in re.findall("[a-z'-]+", stare.lower()) if w in meets_words]
    if copied:
        problems.append(f"`stare` copies the MEETS line ({', '.join(copied)}); choose the kind of hold it describes in other words.")
    for key in ('motion', 'motion_near'):
        value = (sheet.get('element') or {}).get(key, '')
        if re.match('(?i)(they|it|he|she|them)\\b', value):
            problems.append(f'`element.{key}` opens on a pronoun; it continues the substance, so it opens on its verb.')
    missing = missing_dropdowns(sheet, outfit)
    if missing:
        problems.append(f"kit.full must name each of the record's own values, word for word: {', '.join((repr(m) for m in missing))}.")
    return problems

def merge_partial(old: dict, new: dict, colour_moved: bool) -> dict:
    merged = json.loads(json.dumps(old))
    merged['kit'] = new.get('kit') or merged.get('kit')
    if colour_moved and (new.get('palette') or {}).get('accent'):
        merged.setdefault('palette', {})['accent'] = new['palette']['accent']
    return merged

def _extent(camera: str) -> str:
    text = ' '.join((camera or '').lower().split())
    return text.split('·', 1)[1] if '·' in text else text

def _view(camera: str) -> str:
    text = ' '.join((camera or '').lower().split())
    return text.split('·', 1)[0] if '·' in text else text
_LOW_STEMS = ('seat', 'sit', 'crouch', 'kneel', 'knelt', 'lying', 'lie', 'lies', 'squat')

def _low_posture(posture: str) -> bool:
    first = (str(posture or '').strip().lower().split() or [''])[0]
    return first in LOW_POSTURES or any((first.startswith(stem) for stem in _LOW_STEMS))

def frame_type(camera: str, shot: str='', posture: str='') -> str:
    extent = _extent(camera)
    base = 'full'
    for token, kind in _EXTENT_TYPES:
        if token in extent:
            base = kind
            break
    if base in ('full', 'three_quarter') and any((v in _view(camera) for v in _REAR_VIEWS)):
        return 'rear'
    if base in ('three_quarter', 'waist_up') and _low_posture(posture):
        base = 'full'
    if base == 'full' and shot == 'action':
        return 'action'
    return base

def shows_face(ftype: str) -> bool:
    return ftype != 'detail'

def kit_rendering(ftype: str) -> str:
    return {'three_quarter': 'upper', 'waist_up': 'upper', 'close': 'close', 'detail': ''}.get(ftype, 'full')

def composition(cfg: dict, camera: str, ftype: str, placed: bool=False) -> str:
    comp = cfg.get('composition') or {}
    if ftype == 'presence':
        return comp.get('presence', '')
    if ftype == 'detail':
        return comp.get('detail', '')
    view = _view(camera)
    height = ''
    for token, phrase in _HEIGHTS:
        if token in view:
            height = phrase
            break
    if not height:
        height = (comp.get('default_height') or {}).get(ftype, '')
    tail = '' if placed else comp.get('action_tail' if ftype == 'action' else 'tail', '')
    return ', '.join((p for p in (height, tail) if p))

def placement(block: dict, ftype: str, subject: str, possessive: str) -> str:
    if ftype in ('detail', 'presence'):
        return ''
    holes = {'Subject': subject, 'subject': subject.lower(), 'Possessive': possessive[:1].upper() + possessive[1:], 'possessive': possessive}
    return ' '.join((_sentence(str(t).format(**holes)) for t in block.get('placed') or [] if str(t).strip()))

def detail_identity(card: dict) -> str:
    from . import assembly
    parts = assembly.compose_subject_parts(card)
    head = next((t for region, t in parts if region == assembly.REGION_PERSON and t), '')
    if not head:
        return ''
    body = assembly._look_body(card)
    head = f'{head}, {body}' if body else head
    return assembly._named(card, head[:1].upper() + head[1:]).rstrip('.')

def _weapon(text: str, sheet: dict) -> str:
    weapon = re.sub('(?i)^(a|an|the|his|her|their|its)\\s+', '', sheet.get('weapon') or '')
    text = re.sub('(?i)\\b(?:a|an|the|his|her|their|its)\\s+(\\{weapon\\})', '\\1', text)
    if '{weapon}' in text:
        return text.replace('{weapon}', f'the {weapon}' if weapon else 'the weapon')
    return text

def _light(cfg: dict, source: str, trace: str, face: bool) -> str:
    light = cfg['light'].format(source=_clause(source), trace=_clause(trace))
    if face and cfg.get('cheekbone'):
        light = f"{light} {cfg['cheekbone']}"
    return light

def _palette(cfg: dict, sheet: dict) -> str:
    pal = sheet.get('palette') or {}
    field = re.sub('(?i)^desaturated\\s+', '', pal.get('field', ''))
    return cfg['palette'].format(field=field, accent=pal.get('accent', ''))

def _element(sheet: dict, near: bool) -> str:
    el = sheet.get('element') or {}
    motion = el.get('motion_near') if near else el.get('motion')
    substance = el.get('substance') or ''
    lead = ' '.join(substance.lower().split()[:3])
    if motion and lead and motion.lower().startswith(lead):
        return _sentence(motion)
    words = {w for w in re.split('[\\s,-]+', substance.lower()) if len(w) > 2}
    first = re.split('\\s+', (motion or '').strip().lower(), maxsplit=1)[0] if motion else ''
    first = re.sub('^(the|a|an)$', '', first)
    if first and any((part in words for part in first.split('-') if len(part) > 2)):
        return _sentence(motion)
    return _sentence(' '.join((p for p in (substance, motion) if p)))
_PLACE_WORDS = ('on', 'in', 'at', 'by', 'beside', 'before', 'behind', 'among', 'amid', 'under', 'beneath', 'below', 'above', 'near', 'inside', 'outside', 'within', 'atop', 'upon', 'against', 'between', 'along', 'across', 'over', 'under', 'facing', 'under', 'through', 'into', 'onto', 'within', 'around', 'at', 'next', 'where')

def _placed(place: str) -> str:
    first = (place.split() or [''])[0].lower()
    return place if not place or first in _PLACE_WORDS else f'at {place}'

def _atmosphere(sheet: dict, scene: dict | None, frame: str='') -> str:
    return str(frame or '').strip() or (scene or {}).get('atmosphere') or sheet.get('atmosphere', '')

def required_answers(kind: str, ftype: str, answers: dict) -> list[str]:
    need = ['light_source', 'light_trace']
    if kind == 'outfit_prompt' or ftype == 'presence':
        need += ['hold', 'place']
    elif ftype == 'detail':
        need += ['detail_subject', 'detail']
    else:
        need += ['action']
    return [k for k in need if not _clause(answers.get(k))]

def wanted_answers(kind: str, ftype: str, answers: dict) -> list[str]:
    want = ['wind'] if kind == 'outfit_prompt' or ftype == 'presence' else ['surroundings']
    if kind != 'outfit_prompt' and ftype not in ('presence', 'detail', 'close'):
        want.append('posture')
    return [k for k in want if not _clause(answers.get(k))]
WANTED_MESSAGES = {'wind': 'On a stance frame name the moving air too: `wind`, a source in this place and the cloth or hair it throws back.', 'surroundings': 'Name what the place is doing around the hero in this frame: `surroundings`, one sentence of depth, with any other bodies at uneven distances in it.', 'posture': 'Name how the body meets the ground in this frame: `posture`, one of standing, seated, crouching, kneeling, lying.'}

def compose(kind: str, answers: dict, block: dict, genre: str) -> str:
    cfg = config(genre)
    if cfg is None:
        raise KeyArtError(f'genre {genre!r} declares no render.key_art')
    sheet = block.get('sheet') or {}
    if not is_written(sheet):
        return ''
    camera = str(block.get('camera') or '')
    shot = _clause(answers.get('shot')).lower()
    ftype = 'presence' if kind == 'outfit_prompt' else frame_type(camera, shot, _clause(answers.get('posture')).lower())
    if required_answers(kind, ftype, answers):
        return ''
    subject, possessive = pronouns(block.get('noun', ''), genre)
    head = block.get('head') if isinstance(block.get('head'), dict) else {}
    face = shows_face(ftype) and head.get('cover') != 'closed'
    medium = cfg['medium']
    scales = cfg.get('scales') or {}
    scale = scales.get(ftype, '')
    if ftype in ('full', 'action', 'rear') and 'environmental wide' in _extent(camera):
        scale = scales.get('wide_rear' if ftype == 'rear' else 'wide') or scales.get('wide') or scale
    craft = cfg['craft_detail'] if ftype == 'detail' else cfg['craft']
    placed = placement(block, ftype, subject, possessive) if kind != 'outfit_prompt' else ''
    tail = ', '.join((p for p in (_light(cfg, answers['light_source'], answers['light_trace'], face), _palette(cfg, sheet), _atmosphere(sheet, block.get('scene'), block.get('frame_atmosphere', '')), composition(cfg, camera, ftype, bool(placed)), craft) if p))
    if ftype == 'detail':
        head = f"{medium}, {scale} of {_clause(answers['detail_subject'])} of {block.get('detail_identity', '')}, {_clause(_weapon(answers['detail'], sheet))}."
        element = '' if answers.get('element_in_action') else _element(sheet, near=True)
        around = _sentence(answers.get('surroundings')) if _clause(answers.get('surroundings')) else ''
        return ' '.join((p for p in (head, element, around, f'{tail}.') if p))
    identity = _clause(block.get('identity', ''))
    parts = [f'{medium}, {scale} of {identity}.']
    kit = (sheet.get('kit') or {}).get(kit_rendering(ftype)) or []
    if kit:
        parts.append(f"{subject} {_agree(cfg['wears'], subject)} {_join(kit)}.")
    worn_head = head_sentence(genre, head)
    if worn_head:
        parts.append(worn_head)
    if _clause(answers.get('condition')) and block.get('condition_state'):
        parts.append(_sentence(answers['condition']))
    if ftype == 'presence':
        stance = _agree(cfg['stance'], subject).format(possessive=possessive)
        parts.append(_sentence(', '.join((p for p in (f'{subject} {stance}', _clause(_weapon(answers['hold'], sheet)), _clause(answers.get('wind'))) if p))))
    else:
        parts.append(_sentence(_weapon(answers['action'], sheet)))
    if ftype != 'rear' and head.get('cover') != 'closed':
        mouth = sheet.get('mouth', '')
        if ftype != 'presence' and _clause(answers.get('mouth')):
            mouth = _clause(answers['mouth'])
        target = _clause(answers.get('gaze'))
        if ftype == 'presence' or target.lower() in ('', 'lens', 'the lens'):
            stare = sheet.get('stare', '')
            gaze = _agree(cfg['gaze_lens'], subject).format(article=_article(stare), stare=stare)
            parts.append(_sentence(f'{subject} {gaze}, {mouth}'))
        else:
            parts.append(_sentence(f'{possessive} eyes are fixed on {target}, {mouth}'))
    if not answers.get('element_in_action'):
        parts.append(_element(sheet, near=ftype == 'close'))
    if ftype != 'presence' and _clause(answers.get('surroundings')):
        parts.append(_sentence(answers['surroundings']))
    if ftype == 'presence':
        parts.append(_sentence(f"{subject} {_agree('stands', subject)} {_placed(_clause(answers['place']))}"))
    if placed:
        parts.append(placed)
    parts.append(f'{tail}.')
    return ' '.join((p for p in parts if p))

def answer_text(answers: dict) -> str:
    keys = ('hold', 'wind', 'place', 'action', 'detail', 'detail_subject', 'mouth', 'surroundings', 'condition', 'light_source', 'light_trace')
    words = [_clause(answers.get(k)) for k in keys]
    gaze = _clause(answers.get('gaze'))
    if gaze.lower() not in ('', 'lens', 'the lens'):
        words.append(gaze)
    return '. '.join((w for w in words if w))

def expected_locks(block: dict, answers: dict, kind: str) -> list[str]:
    sheet = block.get('sheet') or {}
    camera = str(block.get('camera') or '')
    ftype = 'presence' if kind == 'outfit_prompt' else frame_type(camera, _clause(answers.get('shot')).lower(), _clause(answers.get('posture')).lower())
    locks = []
    if ftype != 'detail':
        locks += (sheet.get('kit') or {}).get(kit_rendering(ftype)) or []
    locks.append((sheet.get('palette') or {}).get('field', ''))
    locks.append((sheet.get('palette') or {}).get('accent', ''))
    locks.append(_atmosphere(sheet, block.get('scene'), block.get('frame_atmosphere', '')))
    target = _clause(answers.get('gaze')).lower()
    closed = isinstance(block.get('head'), dict) and block['head'].get('cover') == 'closed'
    if not closed and (ftype == 'presence' or (ftype != 'detail' and ftype != 'rear' and (target in ('', 'lens', 'the lens')))):
        locks.append(sheet.get('stare', ''))
    return [l for l in locks if l]

def removed_words(text: str) -> list[str]:
    from . import prompt_repair
    return prompt_repair.word_removals(text or '')[1]

def missing_locks(prompt: str, block: dict, answers: dict, kind: str) -> list[str]:
    return [l for l in expected_locks(block, answers, kind) if l not in (prompt or '')]

def materialise(kind: str, data: dict, context: dict) -> dict:
    block = context.get('key_art') if isinstance(context, dict) else None
    if not isinstance(block, dict) or not isinstance(data, dict):
        return data
    genre = str(context.get('genre') or '')
    out = dict(data)
    try:
        out['prompt'] = compose(kind, out, block, genre)
    except (KeyError, IndexError, ValueError) as exc:
        logger.warning('key-art composition failed kind=%s: %s', kind, exc)
        out['prompt'] = ''
    out.setdefault('negative_prompt', '')
    if kind == 'outfit_prompt':
        out['scale'] = 'full-length'
    return out
