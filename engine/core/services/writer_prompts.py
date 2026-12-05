from __future__ import annotations
from . import intensity
from .content_defaults import writer_text as _content
import hashlib
import re
SUBJECT_NOUN_LAW = _content('SUBJECT_NOUN_LAW')
SOUL_SUBJECT_NOUN_LAW = _content('SOUL_SUBJECT_NOUN_LAW')
FREEDOM_LAW = _content('FREEDOM_LAW')
FACE_ACCESSORY_LAW = _content('FACE_ACCESSORY_LAW')
PLATE_SOUL_IS = _content('PLATE_SOUL_IS')
SOUL_IS = _content('SOUL_IS')
SHAPES_IS = _content('SHAPES_IS')
SHAPE_IS = _content('SHAPE_IS')
MUST_COVER_IS = _content('MUST_COVER_IS')
SHOT_TYPE_IS = _content('SHOT_TYPE_IS')
MOOD_IS = _content('MOOD_IS')
LOCATION_IS = _content('LOCATION_IS')
PROGRESSION_IS = _content('PROGRESSION_IS')
CONTENT_BOUNDARY = _content('CONTENT_BOUNDARY')
FORM_LENGTH_LAW = _content('FORM_LENGTH_LAW')
MOTION_FORM_LAW = _content('MOTION_FORM_LAW')
_LADDER_KINDS = ('scene_direction', 'scene_beats', 'set_plan')
CARD_SOUL_MEETS_WORLD_NEUTRAL = _content('CARD_SOUL_MEETS_WORLD_NEUTRAL')
CARD_SOUL_REGISTER_NOTE = _content('CARD_SOUL_REGISTER_NOTE')
SYSTEMS: dict[str, str] = {kind: '' for kind in ('card_person', 'card_styling', 'card_fields', 'outfit_fields', 'scene_direction', 'location_description', 'scene_beats', 'beat_remix', 'set_plan', 'image_prompt', 'image_revise', 'card_prompt', 'outfit_prompt', 'motion_prompt', 'motion_revise', 'outfit_key_art', 'key_art_frame', 'card_looks', 'scene_brief', 'brief_parts', 'brief_keep', 'look_design', 'look_plan', 'scene_novel')}
GROUPS: tuple[dict, ...] = ({'id': 'casting', 'label': 'Casting — who she is', 'blurb': 'One brief becomes a person: her axes and her face, then who she is, what she wears to be seen in, and the portrait that fixes her for the whole catalogue. Four calls — the body half was a fifth answer nothing rendered, so it is retired and the frame carries its own body direction.', 'kinds': ('card_fields', 'card_person', 'card_styling', 'card_prompt')}, {'id': 'wardrobe', 'label': 'Wardrobe — what she wears', 'blurb': 'A garment set, documented on the person it belongs to. The plate copies the casting sentence character for character; rebuilt from parts it comes back a different woman.', 'kinds': ('card_looks', 'look_plan', 'look_design', 'outfit_fields', 'outfit_key_art', 'outfit_prompt')}, {'id': 'set', 'label': 'The set — where, and what happens', 'blurb': 'The shoot is planned before any frame of it is written: the mood and the arc, the empty room, then the shot list. Nothing written here is ever quoted into a render prompt.', 'kinds': ('brief_parts', 'scene_brief', 'brief_keep', 'scene_direction', 'location_description', 'scene_beats', 'beat_remix', 'set_plan', 'scene_novel')}, {'id': 'frame', 'label': 'The frame — the photograph itself', 'blurb': 'Everything above lands here. One beat becomes one prompt, a note revises one that already rendered, and an approved still becomes a clip.', 'kinds': ('image_prompt', 'key_art_frame', 'image_revise', 'motion_prompt', 'motion_revise')})

def kinds_in_order() -> list[str]:
    ordered = [k for g in GROUPS for k in g['kinds'] if k in SYSTEMS]
    return ordered + sorted(set(SYSTEMS) - set(ordered))

def group_of(kind: str) -> dict:
    order = kinds_in_order()
    for group in GROUPS:
        if kind in group['kinds']:
            return {'group': group['id'], 'group_label': group['label'], 'ordinal': order.index(kind) + 1}
    return {'group': '', 'group_label': '', 'ordinal': order.index(kind) + 1 if kind in order else 0}
_MARKERS: tuple[tuple[str, str], ...] = (('FORM', 'FORM — the single biggest lever on quality.'), ('FORM (motion)', 'FORM — and this kind INVERTS the form law'), ('PHYSICS', 'PHYSICS — measured rules for prompt adherence.'), ('SKIN', 'SKIN — how it renders, and the two ways it goes wrong.'), ('HANDS', 'HANDS. A hand must be DOING something'), ('HERO GRAMMAR', 'WHAT THE BEST FRAMES IN THIS PROJECT DO'), ('SHOT VOCABULARY', 'THE SHOT VOCABULARY — what to reach for'), ('CROP PRIORITY', 'WRITE IN THE ORDER THE CAMERA SEES.'), ('AGE LAW', 'ABSOLUTE RULE — EXACT AGES, NEVER "YOUNG".'), ('AGE LAW (casting)', 'CASTING AGE LAW.'), ('AFFIRMATIVE LAW', 'ABSOLUTE RULE — AFFIRMATIVE ONLY.'), ('FACE ACCESSORY', 'FACE ACCESSORY — COPY THE WORDING'), ('FREEDOM MODE', 'FREEDOM MODE — you compose this frame.'), ('SUBJECT NOUN', 'THIS SUBJECT IS NOT A WOMAN'), ('JSON', 'Return strict JSON only. No commentary, no markdown fence.'))
_PACK_LAW_LABELS: tuple[tuple[str, str], ...] = (('form', 'FORM'), ('physics', 'PHYSICS'), ('skin', 'SKIN'), ('hands', 'HANDS'), ('art_direction', 'ART DIRECTION'), ('age', 'AGE LAW'), ('affirmative', 'AFFIRMATIVE LAW'), ('hero_grammar', 'HERO GRAMMAR'), ('shot_vocabulary', 'SHOT VOCABULARY'), ('crop_priority', 'CROP PRIORITY'), ('card_age', 'AGE LAW (casting)'))
_USER_TURN_NOTES: tuple[tuple[str, str], ...] = (('soul_is', 'SOUL_IS'), ('plate_soul_is', 'PLATE_SOUL_IS'), ('must_cover_is', 'MUST_COVER_IS'), ('shot_type_is', 'SHOT_TYPE_IS'), ('shapes_is', 'SHAPES_IS'), ('shape_is', 'SHAPE_IS'), ('progression_is', 'PROGRESSION_IS'))

def resolve_user_turn_notes(genre: str | None, context: dict) -> dict:
    if not (genre or '').strip():
        return context
    swapped = None
    for name, const in _USER_TURN_NOTES:
        shipped = globals()[const]
        for key, value in context.items():
            if value is shipped or value == shipped:
                own = pack_text(genre, name, shipped)
                if own != shipped:
                    if swapped is None:
                        swapped = dict(context)
                    swapped[key] = own
    return swapped if swapped is not None else context

def pack_text(genre: str | None, name: str, shipped: str) -> str:
    if not (genre or '').strip():
        return shipped
    own = _genres_mod().law(str(genre).strip().lower(), name)
    return own if own else shipped

def _genres_mod():
    from .. import genres
    return genres

def body_is_pack_authored(genre: str, kind: str) -> bool:
    if not (genre or '').strip():
        return False
    try:
        from .. import genres
        return genres.prompt_body(str(genre).strip().lower(), kind) is not None
    except Exception:
        return False

def segments(kind: str, context: dict | None=None, *, conn=None) -> list[dict]:
    compiled = system_for(kind, context, conn=conn)
    marks: list[tuple[int, str]] = []

    def claim(label: str, marker: str) -> None:
        if not marker:
            return
        at = compiled.find(marker)
        if at >= 0 and all((at != seen for seen, _ in marks)):
            marks.append((at, label))
    for label, marker in _MARKERS:
        claim(label, marker)
    gid = str((context or {}).get('genre') or '').strip()
    superseded = body_is_pack_authored(gid, kind)
    if gid:
        try:
            from .. import genres
            doctrine = genres.doctrine(gid)
            claim('GENRE REGISTER', doctrine['register'].splitlines()[0])
            claim('GENRE BOUNDARY', doctrine['boundary'].splitlines()[0])
            for name, label in _PACK_LAW_LABELS:
                own = genres.law(gid, name)
                if own:
                    claim(label, own.splitlines()[0])
            register = str(genres.pack(gid).get('presentation_register') or '').strip()
            if register:
                claim('PRESENTATION', register.splitlines()[0])
        except Exception:
            pass
        if kind in _LADDER_KINDS:
            try:
                claim('INTENSITY LADDER', intensity.table_for_writer(gid).splitlines()[0])
            except Exception:
                pass
    if kind == 'card_styling':
        from . import prompt_rules
        menu = prompt_rules.setup_menu()
        at = compiled.find(menu.rstrip('\n'))
        if at >= 0:
            marks.append((at, 'SETTING MENU'))
    marks.sort()
    out: list[dict] = []
    body_len = marks[0][0] if marks else len(compiled)
    out.append({'label': "SETTING'S OWN TEXT" if superseded else 'YOUR TEXT', 'chars': body_len, 'text': compiled[:body_len], 'editable': not superseded})
    for i, (at, label) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(compiled)
        out.append({'label': label, 'chars': end - at, 'text': compiled[at:end], 'editable': False})
    return out
PROMPT_KINDS = frozenset({'image_prompt', 'image_revise', 'card_prompt', 'outfit_prompt', 'motion_prompt', 'motion_revise', 'key_art_frame'})
PROMPT_WORD_RANGES = {'card_prompt': (110, 190), 'image_prompt': (110, 190), 'image_revise': (110, 190), 'outfit_prompt': (130, 300), 'motion_prompt': (90, 170), 'motion_revise': (90, 170)}

def word_range(kind: str) -> tuple[int, int]:
    return PROMPT_WORD_RANGES.get(kind, (110, 190))
RECAST_BLOCK = _content('RECAST_BLOCK')

def _recast_block(context: dict | None) -> str:
    if not context or not context.get('recast'):
        return ''
    return pack_text((context or {}).get('genre'), 'recast', RECAST_BLOCK)

def _hardware_block(context: dict | None) -> str:
    if not context:
        return ''
    from . import prompt_rules
    from .. import genres
    genre = (context or {}).get('genre')
    if genre and (not genres.has_face_accessory(genre)):
        return ''
    haystack: list[str] = []
    for key in ('anchor', 'brief', 'assembled'):
        value = context.get(key)
        if isinstance(value, str):
            haystack.append(value)
    for layer in context.get('layers') or []:
        if isinstance(layer, dict) and isinstance(layer.get('text'), str):
            haystack.append(layer['text'])
    for subject in context.get('subjects') or []:
        if isinstance(subject, dict):
            for value in subject.values():
                if isinstance(value, str):
                    haystack.append(value)
    if not any((prompt_rules.face_accessory(text) for text in haystack)):
        return ''
    return '\n\n' + pack_text((context or {}).get('genre'), 'face_accessory', FACE_ACCESSORY_LAW)

def _freedom_block(context: dict | None) -> str:
    if not context or not context.get('freedom'):
        return ''
    return '\n\n' + pack_text((context or {}).get('genre'), 'freedom', FREEDOM_LAW)

def _frame_deck_note(kind: str, context: dict | None) -> str:
    if kind != 'image_prompt':
        return ''
    from .. import genres as _decks_genres
    if (context or {}).get(_decks_genres.DECK_CONTEXT_KEY) is not True:
        return ''
    gid = str((context or {}).get('genre') or '').strip().lower()
    note = _decks_genres.decks_notes(gid).get(_decks_genres.DECK_NOTE_FRAME, '').strip() if gid else ''
    return f'\n\n{note}' if note else ''

def _subject_noun_of(context: dict | None) -> str:
    from . import prompt_rules
    noun = str((context or {}).get('subject_noun') or '').strip().lower()
    if not noun or noun == prompt_rules.DEFAULT_SUBJECT_NOUN:
        return ''
    return noun

def _retell_in_noun(text: str, noun: str, genre: str | None=None) -> str:
    plural = _plural_of(noun, genre)
    for was, now in (('adult woman', f'adult {noun}'), ('adult women', f'adult {plural}')):
        text = re.sub(re.escape(was), lambda m, now=now: now.capitalize() if m.group(0)[0].isupper() else now, text, flags=re.IGNORECASE)
    return text

def _plural_of(noun: str, genre: str | None=None) -> str:
    from . import prompt_rules
    return prompt_rules.subject_plural(noun, genre)

def _subject_noun_block(context: dict | None) -> str:
    from . import prompt_rules
    noun = _subject_noun_of(context)
    if not noun:
        return ''
    they, their, theirs, themselves = prompt_rules.pronoun_forms(noun, (context or {}).get('genre'))
    return '\n\n' + SUBJECT_NOUN_LAW.format(noun=noun, plural=_plural_of(noun, (context or {}).get('genre')), they=they, their=their, theirs=theirs, themselves=themselves)

def _soul_subject_noun_block(context: dict | None) -> str:
    from . import prompt_rules
    noun = _subject_noun_of(context)
    if not noun:
        return ''
    they, their, theirs, themselves = prompt_rules.pronoun_forms(noun, (context or {}).get('genre'))
    return '\n\n' + SOUL_SUBJECT_NOUN_LAW.format(noun=noun, plural=_plural_of(noun, (context or {}).get('genre')), they=they, their=their, theirs=theirs, themselves=themselves)

def _ladder_caps_frame(context: dict | None) -> bool:
    gid = str((context or {}).get('genre') or '').strip()
    if not gid:
        return False
    try:
        from .. import genres
        return bool((genres.ladder(gid) or {}).get('caps_frame'))
    except Exception:
        return False

def _cut_replace(text: str, start: str, stop: str, replacement: str) -> str:
    i = text.find(start)
    if i < 0:
        raise KeyError(f'writer_prompts: marker {start!r} not found')
    j = text.find(stop, i + 1)
    if j < 0:
        raise KeyError(f'writer_prompts: marker {stop!r} not found after {start!r}')
    return text[:i] + replacement + text[j:]

def _slot_table(order: tuple[str, ...], prompts: dict[str, str]) -> str:
    width = max((len(s) for s in order)) + 2
    return '\n'.join((f'    {slot.ljust(width)}{prompts[slot]}' for slot in order))

def _presentation_register(context: dict | None) -> str:
    gid = str((context or {}).get('genre') or '').strip()
    if not gid:
        return ''
    try:
        from .. import genres
        return str(genres.pack(gid).get('presentation_register') or '').strip()
    except Exception:
        return ''

def _casting_setups_for(context: dict | None) -> object:
    gid = str((context or {}).get('genre') or '').strip()
    if not gid:
        return None
    try:
        from .. import genres
        return genres.pack(gid).get('casting_setups') or None
    except Exception:
        return None

def _doctrine_for(kind: str, context: dict | None) -> dict:
    from .. import genres
    gid = (context or {}).get('genre')
    if not gid:
        raise KeyError(f'no genre in the writer context for kind {kind!r}; a rendering prompt cannot be compiled without a boundary')
    return genres.doctrine(gid)
_GENRE_SENSITIVE_KINDS = frozenset({'card_fields', 'card_styling'})

def system_for(kind: str, context: dict | None=None, *, conn=None) -> str:
    if kind in _GENRE_SENSITIVE_KINDS and (not str((context or {}).get('genre') or '').strip()):
        raise KeyError(f"system_for({kind!r}) needs context['genre']: this kind has a genre-conditional branch and would silently compile the Models variant. Pass the card's or scene's category.")
    from . import prompt_overrides
    if kind not in SYSTEMS:
        raise KeyError(f'No writer guidance for kind {kind!r}')
    base = prompt_overrides.body_for(conn, kind)
    from .. import genres as _genres
    _genre = str((context or {}).get('genre') or '').strip().lower()
    if _genre:
        _genres.require_writer_kind(_genre, kind)
    pack_body = _genres.prompt_body(_genre, kind) if _genre else None
    _variant = str((context or {}).get('prompt_variant') or '').strip()
    if _variant:
        varied = _genres.prompt_variant(_genre, kind, _variant) if _genre else None
        if varied is None:
            raise KeyError(f"{_genre or 'no setting'} declares no {kind!r} variant {_variant!r}")
        pack_body = varied
    if pack_body is not None:
        base = pack_body
    if kind in ('motion_prompt', 'motion_revise') and pack_body is None and _genre and (_genres.subject_class(_genre) in _genres.NON_PERSON_CLASSES):
        raise KeyError(f"setting {_genre!r} casts no people (identity.subject_class = {_genres.subject_class(_genre)!r}) and authors no {kind!r} body, so the only instruction available is the shipped one, which is written for an adult woman in front of a camera. Refusing rather than sending it. Author prompts.{kind} in that setting's pack.")
    if not base.strip():
        if not _genre:
            raise KeyError(f'no genre in the writer context for kind {kind!r}; the body and the boundary both come from the setting, and the engine ships neither')
        raise _genres.GenreError(f"genre {_genre!r}: {kind} has no body. The engine ships none -- author prompts.{kind} in that setting's genre.json, or store an override for this kind on the settings screen.")
    if kind == 'image_revise':
        return base
    _genre = str((context or {}).get('genre') or '').strip().lower()
    if kind == 'card_styling':
        from . import prompt_rules
        return f'{base}\n{prompt_rules.setup_menu(_casting_setups_for(context))}\n'
    if kind == 'outfit_key_art':
        doctrine = _doctrine_for(kind, context)
        pack_age = _genres.law(_genre, 'age')
        if not pack_age:
            raise _genres.GenreError(f'genre {_genre!r}: {kind} needs laws.age. The engine ships no law text; author laws.age in its genre.json')
        affirmative = _genres.law(_genre, 'affirmative')
        if not affirmative:
            raise _genres.GenreError(f'genre {_genre!r}: {kind} needs laws.affirmative. The engine ships no law text; author it in its genre.json')
        compiled = f"{base}\n\n{doctrine['boundary']}\n\n{pack_age}\n\n{affirmative}"
        noun = _subject_noun_of(context)
        if noun:
            compiled = _retell_in_noun(compiled, noun, (context or {}).get('genre'))
        return f'{compiled}\n\nReturn strict JSON only. No commentary, no markdown fence.'
    if kind in PROMPT_KINDS:

        def _own_law(name: str) -> bool:
            return bool(_genres.law(_genre, name)) if _genre else False

        def _law(name: str) -> str:
            if _genre:
                own = _genres.law(_genre, f'{name}@{kind}') or _genres.law(_genre, name)
                if own:
                    return own
                raise _genres.GenreError(f'genre {_genre!r}: {kind} needs laws.{name}. The engine ships no law text; author laws.{name} (or laws.{name}@{kind}) in its genre.json')
            return ''
        from . import key_art as _key_art
        _keyart = kind == 'key_art_frame' or (kind == 'outfit_prompt' and _key_art.declared(_genre))
        physics = '' if kind == 'card_prompt' or _keyart else f"\n\n{_law('physics')}"
        skin = '' if kind == 'card_prompt' or _keyart else f"\n\n{_law('skin')}"
        hands = '' if kind in ('card_prompt', 'outfit_prompt') or _keyart else f"\n\n{_law('hands')}"
        _own_mouth = _own_law('mouth')
        _no_people = bool(_genre) and _genres.subject_class(_genre) in _genres.NON_PERSON_CLASSES
        mouth = '' if kind in ('card_prompt', 'outfit_prompt', 'motion_prompt', 'motion_revise') or _keyart or (_no_people and (not _own_mouth)) else f"\n\n{_law('mouth')}"
        if kind == 'outfit_prompt' and (not _keyart):
            if not _own_law('skin'):
                skin = _cut_replace(skin, '    full-length     the lumbar curve', '\nPick the row your crop is on.', '    full-length          the turn of a hip, the length of a thigh,\n                         the fall of the hem\n    three-quarter        the turn of a hip, the line of a thigh,\n                         where the cloth breaks over the knee\n    waist-up             the turn of a shoulder, the line of a\n                         collarbone, the weave across the ribs\n    chest-up             the collarbone, the hollow of the throat,\n                         the edge of the neckline\n    head-and-shoulders   the cheekbone, the jawline, the collar\n                         standing against the neck\n    detail crop          the tendon on the back of a hand, the\n                         knuckles, the taut weave\n')
            if not _own_law('skin'):
                skin = _cut_replace(skin, _content('SKIN_CUT_MARK'), 'Keep the light clause on the form', '') if _content('SKIN_CUT_MARK') else skin
            if not _own_law('physics'):
                physics = _cut_replace(physics, 'deformation or path it creates:', 'A compliant object deforms.', 'deformation or path it creates: a strap drawn tight over a\nshoulder; a waistband gathering the cloth into folds above it; a\ncuff pushed back and holding its own crease. ')
            if not _own_law('physics'):
                physics = _cut_replace(physics, 'For a rigid object,', '\n\nONE STATE PER', 'For a rigid object -- a buckle, a clasp, a boned seam -- say how\nthe cloth deforms around it and where it sits.')
            if not _own_law('physics'):
                _mouth = physics.find('MOUTH EXCEPTIONS')
                if _mouth < 0:
                    raise KeyError('writer_prompts: PHYSICS_LAW no longer ends with MOUTH EXCEPTIONS -- the outfit_prompt cut needs re-aiming')
                physics = physics[:_mouth].rstrip() + '\n'
        pack_art = _genres.law(_genre, 'art_direction') if _genre else None
        _art_replaces_hero = bool(pack_art) and kind in ('image_prompt', 'outfit_prompt') and (not _keyart)
        hero = '' if _art_replaces_hero or kind != 'image_prompt' else f"\n\n{_law('hero_grammar')}\n\n{_law('shot_vocabulary')}"
        if _keyart:
            hero = ''
        crop = f"\n\n{_law('crop_priority')}" if kind == 'image_prompt' else ''
        age_law = None
        if _art_replaces_hero:
            hero = f'\n\n{pack_art}'
        pack_age = _genres.law(_genre, 'age') if _genre else None
        if pack_age:
            age_law = pack_age
        if kind == 'card_prompt':
            pack_card_age = _genres.law(_genre, 'card_age') if _genre else None
            if pack_card_age:
                age_law = pack_card_age
        if age_law is None:
            age_law = _law('age')
        if kind in ('image_prompt', 'outfit_prompt') and (not _keyart):
            register = _presentation_register(context)
            if register:
                hero = f'{hero}\n\n{register}'
        if kind == 'image_prompt' and _ladder_caps_frame(context):
            ceiling = intensity.ceiling_for_frame(str((context or {}).get('genre') or ''), (context or {}).get('intensity'))
            if ceiling:
                hero = f'{hero}\n\n{ceiling}'
        form_law = MOTION_FORM_LAW if kind in ('motion_prompt', 'motion_revise') else _law('form')
        if kind == 'outfit_prompt' and (not _keyart):
            form_law = form_law.replace(FORM_LENGTH_LAW, "LENGTH: 130 to 300 words, and length never fails a job. A wardrobe\nplate spends more than a scene beat does: the garment's construction,\nhow it sits, and what the light does to that specific cloth all have\nto be on the page.").replace('NAME THE FABRIC BY WEAVE, never by adjective: silk charmeuse, wool crepe,\ncotton poplin, tricot, patent leather, brushed jersey. The weave word carries\nthe sheen. "Shiny" does not.', 'THE FABRIC IS NOT YOURS TO NAME — see COLOUR AND MATERIAL ARE NOT YOURS\nabove, which is the whole rule. Describe how the cloth BEHAVES.').replace('Write ONE clause chain: comma-separated noun phrases. No full sentences, no\n"she wears" / "the fabric falls" verb constructions, no labelled sections.', 'Write SHORT DECLARATIVE SENTENCES, the form every rated frame of 2026-07-28\nused: the garment first, then the wearer, then what her body is doing, then\nthe camera, then what the light does. One idea per sentence. No labelled\nsections. A comma chain is what this plate used to be and it rendered a\nmannequin.')
        elif kind == 'card_prompt':
            form_law = form_law.replace('Write ONE clause chain: comma-separated noun phrases. No full sentences, no\n"she wears" / "the fabric falls" verb constructions, no labelled sections.', _content('CARD_FORM_SENTENCES'))
            from .. import genres
            if genres.prints_age(str((context or {}).get('genre') or '').strip().lower()):
                form_law = form_law.replace('OPEN with the medium, using the REGISTER words given for your kind. A renderer\ntold it is making a photograph makes one; told nothing, it makes an\nillustration.', 'OPEN with the article and the age — "A 31-year-old adult woman of ...". The\napplication supplies the photographic register in its own sentence, so a\nregister opener here only pushes the age out of the position that matters.')
        if kind in ('card_prompt', 'outfit_prompt') and _genre:
            from .. import genres
            from . import prompt_rules as _casting_rules
            try:
                render_pack = genres.pack(_genre)
            except genres.GenreError:
                render_pack = {}
            if kind == 'card_prompt':
                treatment = str(render_pack.get('casting_treatment') or '').strip()
                sentence = f"{treatment.rstrip('.')}." if treatment else ''
                if treatment and treatment != _casting_rules._CASTING_TREATMENT and (sentence not in base):
                    base = base.replace('Unretouched reportage finish, honest colour, nothing corrected.', sentence)
            accent = str(render_pack.get('accent_color_directive') or '').strip()
            if accent and accent not in base and (not _keyart):
                base = f'{base}\n\n{accent}'
        doctrine = _doctrine_for(kind, context)
        form = f'\n\n{form_law}' if form_law else ''
        from .. import genres as _register_genres
        register = '' if kind in _register_genres.register_skips((context or {}).get('genre')) else f"{doctrine['register']}\n\n"
        compiled = f"{base}\n\n{register}{doctrine['boundary']}{form}\n\n{physics}{skin}{hands}{mouth}{hero}{crop}\n\n{age_law}\n\n{_law('affirmative')}{_hardware_block(context)}{_freedom_block(context)}{(_recast_block(context) if kind == 'image_prompt' else '')}{_frame_deck_note(kind, context)}"
        noun = _subject_noun_of(context)
        if noun:
            compiled = _retell_in_noun(compiled, noun, (context or {}).get('genre'))
        return compiled + _subject_noun_block(context)
    if kind == 'card_person':
        _genre = str((context or {}).get('genre') or '').strip().lower()
        if _genre and pack_body is None:
            from . import soul as soul_service
            base = _cut_replace(base, 'THE FIVE SOUL SLOTS.', 'MEETS IS THE ONE', 'THE FIVE SOUL SLOTS.\n\n' + _slot_table(soul_service.SLOTS, soul_service.slot_prompts(_genre)) + '\n\n')
            if _genres.subject_class(_genre) in _genres.NON_PERSON_CLASSES:
                base = _cut_replace(base, 'MEETS IS THE ONE THAT DECIDES', 'TWO STATES PER SLOT.', CARD_SOUL_MEETS_WORLD_NEUTRAL)
                base = f'{base}\n\n{CARD_SOUL_REGISTER_NOTE}'
        noun = _subject_noun_of(context)
        compiled = _retell_in_noun(base, noun, (context or {}).get('genre')) if noun else base
        compiled = f'{compiled}\n\nReturn strict JSON only. No commentary, no markdown fence.{_hardware_block(context)}'
        return compiled + _soul_subject_noun_block(context)
    if kind in _LADDER_KINDS:
        gid = (context or {}).get('genre')
        if gid:
            from .. import genres as _decks_genres
            decks_on = (context or {}).get(_decks_genres.DECK_CONTEXT_KEY) is True
            held = (context or {}).get(_decks_genres.DECK_DEALT_KEY)
            dealt = tuple((s for s in _decks_genres.DECK_SLOTS if decks_on and isinstance(held, list) and (s in held)))
            table = intensity.table_for_writer(gid, decks_on=decks_on, dealt=dealt, rulebook=(context or {}).get('style'))
            base = f'{base}\n\n{table}'
            note = _decks_genres.decks_notes(gid).get(kind, '').strip() if decks_on else ''
            if note:
                base = f'{base}\n\n{note}'
            for slot in dealt:
                deck = _decks_genres.deck_for_slot(gid, slot)
                deck_note = _decks_genres.deck_note(gid, deck['key'], kind) if deck else ''
                if deck_note:
                    base = f'{base}\n\n{deck_note}'
    return f'{base}\n\nReturn strict JSON only. No commentary, no markdown fence.{_hardware_block(context)}'

def prompt_version(kind: str, genre: str, subject_noun: str='') -> str:
    context = {'genre': genre}
    if subject_noun:
        context['subject_noun'] = subject_noun
    return hashlib.sha256(system_for(kind, context).encode('utf-8')).hexdigest()[:16]
