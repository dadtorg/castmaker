from __future__ import annotations
HEAD_ONLY = ('tight face', 'head-and-shoulders')
FACE_SUBJECT = 'subject'
FACE_INCIDENTAL = 'incidental'
FACE_ABSENT = 'absent'
CROP_FACE_STATE: dict[str, str] = {'tight face': FACE_SUBJECT, 'head-and-shoulders': FACE_SUBJECT, 'waist-up': FACE_SUBJECT, 'full length': FACE_SUBJECT, 'full-length': FACE_SUBJECT, 'chest-up': FACE_SUBJECT, 'three-quarter': FACE_SUBJECT, 'environmental wide': FACE_INCIDENTAL, 'three-quarter oblique': FACE_INCIDENTAL, 'over-the-shoulder': FACE_INCIDENTAL, 'hips-to-upper-thigh': FACE_INCIDENTAL, 'back detail': FACE_INCIDENTAL, 'hands-and-fabric': FACE_ABSENT, 'feet-and-residual': FACE_ABSENT}
INCIDENTAL_FACE = 'if her face enters the frame at all it is turned away and soft, behind the focal plane, with only her hair and the tone of her skin reading clearly'

def face_state(camera: str) -> str:
    return _matched_face_state(camera) or FACE_INCIDENTAL

def _matched_face_state(text: str) -> str | None:
    text = (text or '').lower().replace('-', ' ')
    for crop in sorted(CROP_FACE_STATE, key=len, reverse=True):
        if crop.replace('-', ' ') in text:
            return CROP_FACE_STATE[crop]
    return None

def face_state_by_scale(camera: str) -> str:
    from . import prompt_rules, spec_check
    if not prompt_rules.holds_head(camera or ''):
        return FACE_ABSENT
    _view, scale = spec_check.split_camera(camera or '')
    return _matched_face_state(scale) or _matched_face_state(camera) or FACE_INCIDENTAL

def _rungs(genre: str) -> list[dict]:
    from .. import genres
    return genres.ladder(genre)['rungs']
MIN_LEVEL = 1
MAX_LEVEL = 4

def rung(level: int, genre: str) -> dict[str, object]:
    clamped = max(MIN_LEVEL, min(MAX_LEVEL, int(level or MIN_LEVEL)))
    return _rungs(genre)[clamped - 1]

def rung_for(position: int, count: int, ceiling: int, genre: str) -> dict[str, object]:
    top = max(MIN_LEVEL, min(MAX_LEVEL, int(ceiling or MIN_LEVEL)))
    if count <= 1:
        return rung(top, genre)
    span = top - MIN_LEVEL
    from .. import genres
    here = max(0, min(position, count - 1))
    return rung(genres.rung_curve(count, MIN_LEVEL + span)[here], genre)

def dealt_face(genre: str, camera: str, composure: object, *, decks_on: bool=False, draws: 'dict | None'=None, mouth_occupied: bool=False) -> str:
    if not decks_on or mouth_occupied:
        return ''
    try:
        from .. import genres
        from . import decks as decks_service, prompt_rules
        state = face_state_by_scale(camera) if genres.has_headless_crops(genre) else face_state(camera)
        if state != FACE_SUBJECT or not decks_service.face_yields(genre, composure):
            return ''
        if not prompt_rules.shows_face(camera or ''):
            return ''
        dealt = (draws or {}).get(decks_service.FACE)
        if isinstance(dealt, dict):
            return str(dealt.get('render') or '').strip()
    except Exception:
        return ''
    return ''

def holds_posed_body(camera: str) -> bool:
    from . import prompt_rules
    text = ' '.join((camera or '').lower().replace('-', ' ').split())
    if not prompt_rules.holds_head(camera or ''):
        return False
    return not any((h.replace('-', ' ') in text for h in HEAD_ONLY))

def production_text(style: str, level: int, camera: str, genre: str, noun: str='', composure: str='', *, decks_on: bool=False, draws: 'dict | None'=None, hands_yield: bool=False, mouth_occupied: bool=False, face_covered: bool=False) -> str:
    from .. import genres
    current = rung(level, genre)
    headless_pack = genres.has_headless_crops(genre)
    state = face_state_by_scale(camera) if headless_pack else face_state(camera)
    if face_covered:
        state = FACE_ABSENT
    directed = genres.composure_rung(genre, composure)
    yield_rungs: tuple = ()
    yields: dict = {}
    light_rungs: tuple = ()
    hands_rungs: tuple = ()
    if decks_on:
        from . import decks as decks_service
        yields = genres.decks_yields(genre)
        yield_rungs = tuple(yields.get('presence_body_rungs') or ())
        light_rungs = tuple(yields.get('light_rungs') or ())
        hands_rungs = tuple(yields.get('hands_rungs') or ())
    if state == FACE_SUBJECT:
        face = str((directed or current)['face' if directed else 'presence_face'])
        if mouth_occupied and directed:
            occupied = str(directed.get('face_worn') or '').strip()
            if occupied:
                face = occupied
        yield_composure_body = False
        if decks_on:
            at_rest = decks_service.settled(genre, composure)
            yield_composure_body = bool(yields.get('composure_body')) and at_rest
            face = dealt_face(genre, camera, composure, decks_on=True, draws=draws, mouth_occupied=mouth_occupied) or face
        presence = [face]
        if camera and (not any((h in camera for h in HEAD_ONLY))):
            if int(current['level']) not in yield_rungs:
                presence.append(str(current['presence_body']))
            if directed and (not yield_composure_body):
                presence.append(str(directed['body']))
    elif state == FACE_ABSENT:
        presence = [str(current['presence_body'])]
        if directed and (not headless_pack):
            presence.append(str(directed['body']))
    else:
        presence = [] if int(current['level']) in yield_rungs else [str(current['presence_body'])]
        if directed:
            presence.append(str(directed['body']))
        presence.append(INCIDENTAL_FACE)
    headless = state == FACE_ABSENT
    register = str((current.get('register_headless') if headless else None) or current.get('register') or '').strip()
    light = str((current.get('light_headless') if headless else None) or current.get('light') or '')
    hands = str(current.get('hands') or '')
    if decks_on:
        dealt_light = (draws or {}).get(decks_service.LIGHT)
        if isinstance(dealt_light, dict) and int(current['level']) in light_rungs:
            close = headless or any((h in (camera or '') for h in HEAD_ONLY))
            text = str(dealt_light.get('render_close' if close else 'render') or '').strip()
            if text:
                light = text
        if hands_yield is True and int(current['level']) in hands_rungs:
            hands = ''
    parts = [*([register] if register else []), f"{str(current['label']).lower()} — {current['wardrobe']}", hands, *presence, light]
    from . import prompt_rules
    return prompt_rules.retell_pronouns('. '.join((p for p in parts if p)) + '.', noun, genre)

def _condition_word(genre: str, fallback: str) -> str:
    try:
        from .. import genres
        word = str(genres.pack(genre).get('outfit_noun') or '').strip().lower()
    except Exception:
        return fallback
    return word if word and '.' not in word else fallback

def table_for_writer(genre: str, decks_on: bool=False, *, dealt: 'tuple[str, ...] | list[str]'=(), rulebook: object='') -> str:
    yielded: set = set()
    yield_note = ''
    light_note = hands_note = ''
    light_rungs: set = set()
    hands_rungs: set = set()
    free_by_rung: dict = {}
    if decks_on:
        from .. import genres
        yielded = set(genres.decks_yields(genre).get('presence_body_rungs') or ())
        yield_note = genres.decks_notes(genre).get(genres.DECK_NOTE_LADDER, '').strip()
        if not yield_note:
            yielded = set()
        yields = genres.decks_yields(genre)
        held = {s for s in dealt or () if s in genres.DECK_SLOTS}
        for slot in ('light', 'situation'):
            deck = genres.deck_for_slot(genre, slot) if slot in held else None
            note = genres.deck_note(genre, deck['key'], genres.DECK_NOTE_LADDER) if deck else ''
            if slot == 'light' and note:
                light_note, light_rungs = (note, set(yields.get('light_rungs') or ()))
            elif slot == 'situation':
                if note:
                    hands_note, hands_rungs = (note, set(yields.get('hands_rungs') or ()))
                if deck:
                    free_by_rung = {r: genres.free_hands(genre, r, rulebook) for r in genres.decks_hands(genre)}
    lines = ['INTENSITY LADDER — the dial is a CEILING. The set arcs from rung 1 up to', 'it and always reaches it; rung 1 is always included because the', 'establishing look is what identity is built on.', '']
    label = f"{_condition_word(genre, 'wardrobe')}:"
    for r in _rungs(genre):
        hands_text = hands_note if int(r['level']) in hands_rungs else str(r.get('hands') or '')
        light_text = light_note if int(r['level']) in light_rungs else str(r.get('light') or '')
        lines.extend([f"  {r['level']}. {r['label']}", f"     {label:<9} {r['wardrobe']}", *([f'     hands:    {hands_text}'] if hands_text else []), *([f"     free hands: {free_by_rung[int(r['level'])]}"] if free_by_rung.get(int(r['level'])) is not None else []), f"     presence: {r['presence_face']} (head in frame)", f"               {r['presence_body']} (head out of frame)", *([f'               {yield_note} (head and body in frame)'] if int(r['level']) in yielded else []), f"     camera:   {r['camera']}", *([f'     light:    {light_text}'] if light_text else [])])
    return '\n'.join(lines)

def ceiling_for_frame(genre: str, level: object) -> str:
    if isinstance(level, bool) or not isinstance(level, (int, str)):
        return ''
    try:
        want = int(str(level).strip())
    except (TypeError, ValueError):
        return ''
    if not MIN_LEVEL <= want <= MAX_LEVEL:
        return ''
    try:
        rung = next((r for r in _rungs(genre) if int(r['level']) == want))
    except Exception:
        return ''
    return '\n'.join([f"THIS FRAME SITS AT RUNG {rung['level']} — {rung['label']}.", '', 'The rung below is the CONDITION OF THE SUBJECT, and it is complete: it', 'names everything the world has done to this body and this equipment.', f"    {_condition_word(genre, 'equipment') + ':':<10} {rung['wardrobe']}", *([f"    hands:     {rung['hands']}"] if str(rung.get('hands') or '').strip() else []), '', 'Damage, wear, blood and grime are properties of the RUNG, not of the', 'genre. A frame at rung 1 shows equipment in the condition rung 1', 'describes. Anything the rung does not name is not on this body — and if', 'the picture wants more than the rung gives it, the scene needs a higher', 'rung, not a heavier hand.'])

def listing(genre: str) -> list[dict]:
    return [dict(r) for r in _rungs(genre)]
