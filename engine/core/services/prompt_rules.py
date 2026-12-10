from __future__ import annotations
from .content_defaults import value as _profile_value
import hashlib
import json
import re
import zlib
NEGATION_RE = re.compile("\\b(?:no|not|none|nor|neither|never|without|sans|minus|avoids?|avoiding|absent|lacking|lacks|devoid|excluding|except|omits?|omitting|do\\s?n[o']?t|does\\s?n[o']?t|did\\s?n[o']?t|is\\s?n[o']?t|are\\s?n[o']?t|was\\s?n[o']?t|were\\s?n[o']?t|wo\\s?n[o']?t|ca\\s?n[o']?t|cannot|should\\s?n[o']?t)\\b|\\bfree\\s+of\\b|\\bfree\\s+from\\b|\\bno-\\w+", re.IGNORECASE)
CONTEXT = 42
BANNED_TERMS_RE = re.compile('\\b(?:young|younger|youngest|youthful|youth|girl|girls|girlish|teen|teens|teenage|teenaged|teenager|teenagers|adolescent|juvenile|child|children|childlike|kid|kids|minor|underage|under-?age|barely\\s+legal|jailbait|lolita|baby\\s?face|babyfaced)\\b', re.IGNORECASE)
SUBJECT_NOUNS = _profile_value('prompt_rules', 'SUBJECT_NOUNS')
DEFAULT_SUBJECT_NOUN = _profile_value('prompt_rules', 'DEFAULT_SUBJECT_NOUN')
NOUNS_WITHOUT_DESCENT = frozenset(_profile_value('prompt_rules', 'NOUNS_WITHOUT_DESCENT'))

def _alternation(words) -> str:
    return '|'.join(sorted(set(words), key=lambda w: (-len(w), w)))
SUBJECT_NOUNS_ALT = _alternation(SUBJECT_NOUNS)
SUBJECT_NOUNS_ALT_ANY = _alternation({*SUBJECT_NOUNS, *SUBJECT_NOUNS.values()})
_FEMININE_FORMS = tuple(_profile_value('prompt_rules', '_FEMININE_FORMS'))

def pronoun_forms(noun: str, genre: str | None=None) -> tuple[str, str, str, str]:
    if genre:
        from .. import genres
        language = genres.subject_language(genre, noun)
        if language:
            return tuple(language['pronouns'])
    if noun == 'man':
        return ('he', 'his', 'his', 'himself')
    if noun == 'creature':
        return ('it', 'its', 'its', 'itself')
    if noun == 'woman':
        return _FEMININE_FORMS
    return ('they', 'their', 'theirs', 'themselves')
_PRONOUN_RE = re.compile(f"\\b({'|'.join(_FEMININE_FORMS)})\\b", re.IGNORECASE)

def wears_lead(noun: str='', genre: str | None=None) -> str:
    clean = (noun or '').strip().lower()
    if not clean:
        return 'She wears'
    subject = pronoun_forms(clean, genre)[0]
    verb = 'wear' if subject.lower() == 'they' else 'wears'
    return f'{subject[:1].upper()}{subject[1:]} {verb}'

def retell_pronouns(text: str, noun: str, genre: str | None=None) -> str:
    clean = (noun or '').strip().lower()
    if not clean or clean == DEFAULT_SUBJECT_NOUN or (not text):
        return text
    forms: dict[str, str] = dict(zip(_FEMININE_FORMS, pronoun_forms(clean, genre)))

    def swap(match: re.Match[str]) -> str:
        was = match.group(0)
        now = forms[was.lower()]
        return now.capitalize() if was[:1].isupper() else now
    return _PRONOUN_RE.sub(swap, text)

def subject_plural(noun: str, genre: str | None=None) -> str:
    clean = (noun or '').strip().lower()
    if genre:
        from .. import genres
        language = genres.subject_language(genre, clean)
        if language:
            return language['plural']
    return SUBJECT_NOUNS.get(clean, f'{clean}s' if clean else '')
AGE_RE = re.compile('\\b\\d{2,3}[-\\s]?year[-\\s]?old\\b', re.IGNORECASE)
WORD_RE = re.compile('\\S+')
IDENTITY_SEPARATOR_RE = re.compile('[\\W_]+', re.UNICODE)
NUMBER_WORDS = ('zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten')
MULTI_SUBJECT_NEGATIVES = tuple(_profile_value('prompt_rules', 'MULTI_SUBJECT_NEGATIVES'))
_CASTING_FRAMING_SHORT = _profile_value('prompt_rules', '_CASTING_FRAMING_SHORT')
_CASTING_FRAMING_LONG_HAIR = _profile_value('prompt_rules', '_CASTING_FRAMING_LONG_HAIR')
_CASTING_FURNITURE_OPENER = _profile_value('prompt_rules', '_CASTING_FURNITURE_OPENER')
_CASTING_LIGHT_AND_TREATMENT = _profile_value('prompt_rules', '_CASTING_LIGHT_AND_TREATMENT')
_BELOW_CROP_HAIR_RE = re.compile('\\b(?:mid[-\\s]?back|waist|hip|tailbone|small\\s+of\\s+(?:the\\s+|her\\s+)?back)\\b', re.IGNORECASE)

def hair_falls_below_crop(hair_length: str) -> bool:
    return bool(_BELOW_CROP_HAIR_RE.search(hair_length or ''))
_HAIR_PULLED_BACK_RE = re.compile('\\b(?:ponytail|pony\\s?tail|bun|chignon|updo|top[-\\s]?knot|french\\s+twist|nape\\s+knot|knot\\s+at\\s+the\\s+(?:nape|crown))\\b|\\b(?:gathered|pinned|scraped|slicked|swept|combed|brushed|pulled|twisted|piled|drawn|tied)\\s+(?:\\w+\\s+){0,2}?(?:back|up|high)\\b', re.IGNORECASE)

def hair_is_pulled_back(identity_clause: str) -> bool:
    return bool(_HAIR_PULLED_BACK_RE.search(identity_clause or ''))
_CASTING_SETUPS = tuple(_profile_value('prompt_rules', '_CASTING_SETUPS'))
CASTING_SETUP_SLUGS: tuple[str, ...] = tuple((s for s, _, _ in _CASTING_SETUPS))

def setup_slugs_for(bank: object=None) -> tuple[str, ...]:
    return tuple((s for s, _, _ in setups_for(bank)))

def setups_for(bank: object=None) -> tuple[tuple[str, str, str], ...]:
    if not bank:
        return _CASTING_SETUPS
    out: list[tuple[str, str, str]] = []
    for row in bank:
        slug, text, blurb = (str(x).strip() for x in row)
        if not (slug and text and blurb):
            raise ValueError(f'casting setup {slug!r} is missing text or blurb')
        out.append((slug, text, blurb))
    if not out:
        raise ValueError('a genre that declares casting_setups must declare one')
    return tuple(out)

def setup_menu(bank: object=None) -> str:
    return '\n'.join((f'  {slug:<17} {blurb}' for slug, _text, blurb in setups_for(bank)))
_CASTING_TREATMENT = _profile_value('prompt_rules', '_CASTING_TREATMENT')
CASTING_GARMENT_MODELS = _profile_value('prompt_rules', 'CASTING_GARMENT_MODELS')

def casting_setup(card_id: str, bank: object=None) -> int:
    return zlib.crc32((card_id or '').encode('utf-8')) % len(setups_for(bank))

def casting_setup_text(slug: str, bank: object=None) -> str:
    want = ' '.join((slug or '').split()).lower()
    for name, text, _blurb in setups_for(bank):
        if want and name.lower() == want:
            return text
    return ''

def casting_setup_index(slug: str, card_id: str='', bank: object=None) -> int:
    want = (slug or '').strip().lower()
    for i, (name, _text, _blurb) in enumerate(setups_for(bank)):
        if name == want:
            return i
    return casting_setup(card_id, bank)

def casting_suffix(hair_length: str='', card_id: str='', garment: str='', setup: str='', identity_clause: str='', *, treatment: str='', setups: object=None, wears: str='She wears', possessive: str='her') -> str:
    framing = (_CASTING_FRAMING_LONG_HAIR if hair_falls_below_crop(hair_length) and (not hair_is_pulled_back(identity_clause)) else _CASTING_FRAMING_SHORT).format(p=possessive)
    light = setups_for(setups)[casting_setup_index(setup, card_id, setups)][1]
    worn = garment.strip().rstrip('.')
    if worn.lower().startswith('she wears '):
        worn = worn[len('she wears '):]
    dressed = f'{wears} {worn}. ' if worn else ''
    treat = treatment.strip() or _CASTING_TREATMENT
    return f'{dressed}{_CASTING_FURNITURE_OPENER}{framing}. {light}. {treat}'
CARD_CASTING_SUFFIX = casting_suffix()
_EXPRESSION_WITH_FACE_ACCESSORY = _profile_value('prompt_rules', '_EXPRESSION_WITH_FACE_ACCESSORY')
_EXPRESSION_PLAIN = _profile_value('prompt_rules', '_EXPRESSION_PLAIN')
_FACE_ACCESSORY_RE = re.compile('\\b((?:[a-z-]+\\s+){0,3}?(?:braces|brackets?|archwire)|(?:[a-z-]+\\s+){0,2}?retainer|grill)\\b', re.IGNORECASE)

def face_accessory(text: str) -> str:
    match = _FACE_ACCESSORY_RE.search(text or '')
    if not match:
        return ''
    return ' '.join(match.group(1).split()).strip(' ,')
FACE_ACCESSORY_CANONICAL = _profile_value('prompt_rules', 'FACE_ACCESSORY_CANONICAL')
FACE_ACCESSORY_FALLBACKS = tuple(_profile_value('prompt_rules', 'FACE_ACCESSORY_FALLBACKS'))
_TEETH_TAIL_RE = re.compile('\\s+on\\s+(?:her|the)\\s+(?:upper\\s+|lower\\s+|top\\s+|bottom\\s+|front\\s+)?teeth\\b', re.IGNORECASE)
_HARDWARE_NOUN_RE = re.compile('\\b(?:braces|brackets?|retainer|grill|archwire)\\b', re.IGNORECASE)

def face_accessory_phrase(text: str) -> str:
    match = _FACE_ACCESSORY_RE.search(text or '')
    if not match:
        return ''
    end = match.end()
    tail = _TEETH_TAIL_RE.match(text, end)
    if tail:
        end = tail.end()
    return ' '.join(text[match.start():end].split()).strip(' ,')
EYEWEAR_CANONICAL = _profile_value('prompt_rules', 'EYEWEAR_CANONICAL')
EYEWEAR_SUN_CANONICAL = _profile_value('prompt_rules', 'EYEWEAR_SUN_CANONICAL')
_EYEWEAR_SUN_RE = re.compile('\\b(?:sun[\\s-]?glass(?:es)?|sun[\\s-]?spec(?:s|tacles)?|shades|dark\\s+glasses)\\b', re.IGNORECASE)
_EYEWEAR_CLEAR_RE = re.compile('\\b(?:eye[\\s-]?glass(?:es)?|eye[\\s-]?wear|spectacles|specs|reading\\s+glasses|optical\\s+glasses|glasses)\\b', re.IGNORECASE)

def normalise_eyewear(text: str) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    notes: list[str] = []
    sentinel = '\x00SUN\x00'

    def _sun(m: re.Match) -> str:
        if m.group(0).lower() != EYEWEAR_SUN_CANONICAL:
            notes.append(f'eyewear: {m.group(0)!r} -> {EYEWEAR_SUN_CANONICAL!r}')
        return sentinel
    out = _EYEWEAR_SUN_RE.sub(_sun, text)

    def _clear(m: re.Match) -> str:
        if m.group(0).lower() != EYEWEAR_CANONICAL:
            notes.append(f'eyewear: {m.group(0)!r} -> {EYEWEAR_CANONICAL!r}')
        return EYEWEAR_CANONICAL
    out = _EYEWEAR_CLEAR_RE.sub(_clear, out)
    return (out.replace(sentinel, EYEWEAR_SUN_CANONICAL), notes)

def strip_groom(text: str, groom: str) -> tuple[str, list[str]]:
    needle = (groom or '').strip().rstrip('.')
    if not text or not needle:
        return (text, [])
    kept, dropped = ([], [])
    for seg in (x.strip() for x in text.split(',')):
        if seg and seg.rstrip('.').casefold() == needle.casefold():
            dropped.append(seg)
        elif seg:
            kept.append(seg)
    if not dropped or not kept:
        return (text, [])
    out = ', '.join(kept)
    return (out + '.' if text.rstrip().endswith('.') else out, [f'grooming {d!r} not sent: this crop does not reach the pelvis' for d in dropped])

def face_accessory_clause(anchor: str) -> str:
    for part in (anchor or '').split(','):
        if _HARDWARE_NOUN_RE.search(part):
            return ' '.join(part.split()).strip(' ,.')
    return ''
_TOKEN_RE = re.compile('\\S+')
_TRAILING_PUNCT = '.,;:!?"\')]'

def _loose(phrase: str) -> str:
    return '\\s+'.join((re.escape(word) for word in phrase.split()))

def contains_phrase(text: str, phrase: str) -> bool:
    return _find_phrase(text or '', phrase or '') is not None

def _find_phrase(text: str, phrase: str) -> re.Match | None:
    if not phrase:
        return None
    return re.search(f'(?<!\\w){_loose(phrase)}(?!\\w)', text or '', re.IGNORECASE)

def _hardware_span(text: str, found: str, wanted: str) -> tuple[int, int] | None:
    match = _find_phrase(text, found)
    if match is None:
        return None
    start, end = (match.start(), match.end())
    fwords = [word.casefold() for word in found.split()]
    wwords = [word.casefold() for word in wanted.split()]
    anchor = next((i for i in range(len(wwords) - len(fwords) + 1) if wwords[i:i + len(fwords)] == fwords), None)
    if anchor is None:
        return (start, end)
    tokens = [(m.start(), m.end(), m.group()) for m in _TOKEN_RE.finditer(text)]
    left = anchor
    while left > 0:
        before = [tok for tok in tokens if tok[1] <= start]
        if not before:
            break
        tok_start, tok_end, token = before[-1]
        if text[tok_end:start].strip() or token.casefold() != wwords[left - 1]:
            break
        start = tok_start
        left -= 1
    right = anchor + len(fwords)
    while right < len(wwords):
        after = [tok for tok in tokens if tok[0] >= end]
        if not after:
            break
        tok_start, _tok_end, token = after[0]
        word = token.rstrip(_TRAILING_PUNCT)
        if text[end:tok_start].strip() or word.casefold() != wwords[right]:
            break
        end = tok_start + len(word)
        right += 1
    return (start, end)

def restore_face_accessory(text: str, wanted: str) -> tuple[str, list[str]]:
    wanted = ' '.join((wanted or '').split()).strip(' ,.')
    if not wanted:
        return (text, [])
    if _find_phrase(text, wanted):
        return (text, [])
    found = face_accessory_phrase(text)
    if found:
        span = _hardware_span(text, found, wanted)
        if span is None:
            return (text, [])
        start, end = span
        replaced = text[start:end]
        return (f'{text[:start]}{wanted}{text[end:]}', [f"face accessory {replaced!r} -> {wanted!r} (the operator's wording is authoritative)"])
    head, sep, rest = (text or '').partition('.')
    if not head.strip():
        return (text, [])
    return (f"{head.rstrip(' ,')}, {wanted}{sep}{rest}", [f'face accessory {wanted!r} restored (the writer dropped it entirely)'])
_WORN_WHEN = {'face': lambda camera: holds_head(camera) and shows_face(camera)}

def brief_names_worn(brief: str, declarations: object) -> bool:
    text = brief or ''
    if not text.strip() or not isinstance(declarations, list):
        return False
    return any((_worn_triggered(text, item) for item in declarations if isinstance(item, dict)))

def worn_brief_for(genre: object, brief: object) -> str:
    text = str(brief or '').strip()
    if not text or not str(genre or '').strip():
        return ''
    from .. import genres
    if not brief_names_worn(text, genres.brief_worn(genre)):
        return ''
    return text

def worn_declaration_error(sentence: str, present: list[str]) -> str:
    if find_negations(sentence):
        return 'states an absence'
    if find_injury_terms(sentence):
        return 'names an injury'
    for token in present:
        if _find_phrase(sentence, token) is None:
            return f'does not contain {token!r}, so the next write would append it again'
    return ''

def restore_declared_worn(text: str, brief: str, camera: str, declarations: object) -> tuple[str, list[str]]:
    if not (text or '').strip() or not (brief or '').strip():
        return (text, [])
    if not isinstance(declarations, list) or not declarations:
        return (text, [])
    out = text
    notes: list[str] = []
    for item in declarations:
        if not isinstance(item, dict):
            continue
        predicate = _WORN_WHEN.get(str(item.get('when') or ''))
        if predicate is None or not predicate(camera):
            continue
        if not _worn_triggered(brief, item):
            continue
        present = [str(token) for token in item.get('present') or []]
        if present and all((_find_phrase(out, token) for token in present)):
            continue
        sentence = ' '.join(str(item.get('sentence') or '').split()).strip()
        if not sentence or _find_phrase(out, sentence):
            continue
        body = out.rstrip()
        if body[-1] not in '.!?':
            body += '.'
        if not sentence.endswith(('.', '!', '?')):
            sentence += '.'
        out = f'{body} {sentence}'
        notes.append('declared worn object restored: the brief names it and this frame shows it')
    return (out, notes)

def directed_face_sentence(genre: object, composure: object, brief: object, camera: str) -> str:
    if not holds_head(camera) or not shows_face(camera):
        return ''
    from .. import genres
    rung = genres.composure_rung(str(genre or ''), str(composure or ''))
    if not rung or not rung.get('words'):
        return ''
    sentence = ''
    if brief_names_worn(str(brief or ''), genres.brief_worn(genre)):
        sentence = str(rung.get('face_worn') or '').strip()
    if not sentence:
        sentence = str(rung.get('face') or '').strip()
    return ' '.join(sentence.split())

def restore_directed_face(text: str, sentence: str) -> tuple[str, list[str]]:
    sentence = ' '.join(str(sentence or '').split()).strip()
    if not (text or '').strip() or not sentence:
        return (text, [])
    if find_negations(sentence) or find_injury_terms(sentence):
        return (text, [])
    if _find_phrase(text, sentence):
        return (text, [])
    body = text.rstrip()
    if body[-1] not in '.!?':
        body += '.'
    if not sentence.endswith(('.', '!', '?')):
        sentence += '.'
    return (f'{body} {sentence}', ['directed face restored: the brief opened it and this frame shows it'])

def _worn_triggered(brief: str, item: dict) -> bool:
    for phrase in item.get('any') or []:
        if _find_phrase(brief, str(phrase)):
            return True
    tokens = [str(token) for token in item.get('all') or [] if str(token).strip()]
    if tokens and all((_find_phrase(brief, token) for token in tokens)):
        return True
    return False

def _hair_chain_from_sentence(sentence: str) -> str:
    segs = [s.strip() for s in (sentence or '').split(',')]
    keep: list[str] = []
    in_chain = False
    for seg in segs:
        if _HAIR_FEATURE_RE.search(seg):
            in_chain = True
            keep.append(seg)
            continue
        if in_chain and (not _HAIR_CHAIN_STOP_RE.search(seg)) and re.search('\\b(worn|braid|braids|twist|bun|ponytail|part|windblown|coarse|fine|thick)\\b', seg, re.IGNORECASE):
            keep.append(seg)
            continue
        if in_chain:
            break
    return ', '.join(keep)

def _anchor_patterns(name: str, age: object) -> list[re.Pattern[str]]:
    patterns: list[re.Pattern[str]] = []
    if str(age or '').strip().isdigit():
        patterns.append(re.compile(f'\\b{int(str(age).strip())}[-\\s]?year[-\\s]?old\\b', re.IGNORECASE))
    if (name or '').strip():
        patterns.append(re.compile(f'\\b{re.escape(name.strip())}\\b', re.IGNORECASE))
    return patterns

def _anchor_index(sentences: list[str], patterns: list[re.Pattern[str]]) -> 'int | None':
    hit = next((i for pat in patterns for i, sentence in enumerate(sentences) if pat.search(sentence)), None)
    if hit is None:
        hit = next((i for i, sentence in enumerate(sentences) if has_explicit_age(sentence)), None)
    return hit

def _insert_clause_in_identity_sentence(prompt: str, clause: str, *, name: str='', age: object=None) -> str:
    if not clause or not (prompt or '').strip():
        return prompt
    p = prompt.strip()
    opener = ''
    rest = p
    for lead in ('A documentary photograph.', 'A gritty phone selfie.', 'A night flash photograph.', 'A security-camera still.'):
        if p.lower().startswith(lead.lower()):
            opener = p[:len(lead)]
            rest = p[len(lead):].lstrip()
            break

    def _splice(head: str) -> str:
        face = re.search(',\\s*(?:a\\s+)?(?:round|long|oval|square|narrow|heart)(?:\\s+\\w+)*\\s+face\\b', head, re.IGNORECASE)
        if face:
            return head[:face.start()] + ', ' + clause + head[face.start():]
        return head.rstrip(' ,') + ', ' + clause
    patterns = _anchor_patterns(name, age)
    if patterns:
        sentences = re.split('(?<=[.!?])\\s+', rest)
        hit = _anchor_index(sentences, patterns)
        if hit is None:
            return prompt
        target = sentences[hit]
        if clause.lower() in target.lower():
            return prompt
        body = target.rstrip()
        end = body[-1] if body and body[-1] in '.!?' else ''
        body = body[:-1] if end else body
        sentences[hit] = _splice(body) + end
        glued = ' '.join(sentences)
        return f'{opener} {glued.lstrip()}'.strip() if opener else glued
    head, sep, tail = rest.partition('.')
    if not head.strip():
        return prompt
    if clause.lower() in head.lower():
        return prompt
    glued = f'{_splice(head)}{sep}{tail}'
    return f'{opener} {glued.lstrip()}'.strip() if opener else glued

def _restore_name(text: str, name: str, age: object) -> tuple[str, list[str]]:
    name = ' '.join(name.split())
    if not name or not text.strip() or re.search(f'(?<!\\w){re.escape(name)}(?!\\w)', text):
        return (text, [])
    try:
        years = int(age)
    except (TypeError, ValueError):
        return (text, ['identity name not restored (no age on the card)'])
    found = re.search(f'\\b(an?)\\s+{years}-year-old\\b', text, re.IGNORECASE)
    if not found:
        return (text, [])
    lead = found.group(1)
    named = f'{name}, {lead.lower()}'
    restored = text[:found.start()] + named + text[found.start() + len(lead):]
    return (restored, [f'identity name restored ({name!r}) — the written prompt did not name her'])

def restore_given_sentence(prompt: str, given: str) -> tuple[str, list[str]]:
    text = ' '.join((prompt or '').split())
    given = ' '.join((given or '').split())
    if not given or given in text:
        return (prompt, [])
    first, _sep, rest = text.partition('. ')
    name = given.split(',', 1)[0].strip()
    if name and first.startswith(name):
        return (f'{given} {rest}'.strip(), [f'identity sentence restored over {first[:80]!r}'])
    return (f'{given} {text}'.strip(), ['identity sentence put back in front'])

def restore_identity_contract(prompt: str, *, camera: str, subjects: list) -> tuple[str, list[str]]:
    notes: list[str] = []
    text = prompt or ''
    subs = [s for s in subjects or [] if isinstance(s, dict)]
    if len(subs) != 1:
        return (text, notes)
    sub = subs[0]
    text, name_notes = _restore_name(text, str(sub.get('name') or ''), sub.get('age'))
    notes.extend(name_notes)
    wanted_hw = ' '.join(str(sub.get('hardware') or '').split())
    if wanted_hw:
        text, hw_notes = restore_face_accessory(text, wanted_hw)
        notes.extend(hw_notes)
    if not holds_head(camera):
        return (text, notes)
    color = ' '.join(str(sub.get('hair_color') or '').split())
    worn = ' '.join(str(sub.get('hair_worn') or '').split())
    lowered = text.lower()
    missing: list[str] = []
    if color and color.lower() not in lowered:
        missing.append(f'hair_color {color!r}')
    if worn and worn.lower() not in lowered:
        missing.append(f'hair_worn {worn!r}')
    if not missing:
        return (text, notes)
    chain = _hair_chain_from_sentence(str(sub.get('fixed_subject') or ''))
    if not chain:
        bits = []
        if color:
            bits.append(f'{color.lower()} hair')
        if worn:
            bits.append(f'worn in {worn.lower()}')
        chain = ', '.join(bits)
    if not chain:
        return (text, notes)
    restored = _insert_clause_in_identity_sentence(text, chain, name=str(sub.get('name') or ''), age=sub.get('age'))
    if restored == text:
        return (text, notes)
    notes.append('identity hair restored (' + ', '.join(missing) + ') — writer dropped the hair chain from a crop that shows a head')
    return (restored, notes)

def fold_text(text: str) -> str:
    return ' '.join(re.sub('[\\W_]+', ' ', (text or '').lower()).split())
_EXPRESSION_KEPT = 0.6

def _content_words(text: str) -> set[str]:
    return {w for w in fold_text(text).split() if len(w) >= 4}

def restore_expression(prompt: str, *, render: str, possessive: str, name: str='', age: object=None) -> tuple[str, list[str]]:
    clean = ' '.join((render or '').split()).strip(' ,.')
    poss = (possessive or '').strip()
    text = prompt or ''
    if not clean or not poss or (not text.strip()):
        return (text, [])
    if fold_text(clean) in fold_text(text):
        return (text, [])
    patterns = _anchor_patterns(name, age)
    spans = list(re.finditer('\\S.*?(?:[.!?]+(?=\\s|$)|$)', text, re.S))
    card_words = _content_words(clean)
    if card_words and any((len(card_words & _content_words(m.group(0))) >= _EXPRESSION_KEPT * len(card_words) for m in spans)):
        return (text, ["dealt expression kept in the writer's own words (most of the card's words in one sentence)"])
    hit = _anchor_index([m.group(0) for m in spans], patterns) if patterns else None
    if hit is None:
        return (text, ['dealt expression not restored (no sentence carries her age or name)'])
    head, tail = (text[:spans[hit].end()], text[spans[hit].end():])
    stop = '' if head[-1:] in '.!?' else '.'
    glued = f'{head}{stop} On {poss} face, {clean}.{tail}'
    return (glued, [f'dealt expression restored ({clean!r}) — not found in the written prompt'])
_MOUTH_LEGIBLE_CROPS = ('waist-up', 'waist up', 'chest-up', 'chest up', 'head-and-shoulders', 'head and shoulders', 'tight face', 'mouth')
_MOUTH_BLIND_VIEWPOINTS = _profile_value('prompt_rules', '_MOUTH_BLIND_VIEWPOINTS')
_MOUTH_ILLEGIBLE_SCALES = _profile_value('prompt_rules', '_MOUTH_ILLEGIBLE_SCALES')

def mouth_legible(camera: str) -> bool:
    text = ' '.join((camera or '').lower().split())
    if any((marker in text for marker in _MOUTH_BLIND_VIEWPOINTS)):
        return False
    extent = text.split('·', 1)[1] if '·' in text else text
    if any((scale in extent for scale in _MOUTH_ILLEGIBLE_SCALES)):
        return False
    return any((crop in extent for crop in _MOUTH_LEGIBLE_CROPS))
_FACE_HIDDEN_RE = re.compile('\\b(face|head)\\b[^.]{0,40}\\b(turned away|averted|hidden|obscured|away from (?:the )?(?:camera|lens|viewer))|\\b(turned away|looking away)\\b[^.]{0,30}\\b(face|camera|lens)\\b|\\bfrom behind\\b[^.]{0,30}\\bface\\b', re.I)
_FACE_DEFOCUSED_RE = re.compile('\\b(face|features|head)\\b[^.]{0,60}\\b(behind the focal plane|out of focus|soft focus|defocus\\w*|blurred|unfocused)|\\b(behind the focal plane|out of focus)\\b[^.]{0,40}\\b(face|features)\\b', re.I)
_HAND_ROLE_RES = _profile_value('prompt_rules', '_HAND_ROLE_RES')
HAND_BUDGET = 2

def hand_roles(text: str) -> list[str]:
    body = ' '.join((text or '').split())
    return [name for name, rx in _HAND_ROLE_RES if rx.search(body)]

def face_hidden_in_body(text: str) -> list[str]:
    body = ' '.join((text or '').split())
    out: list[str] = []
    if _FACE_HIDDEN_RE.search(body):
        out.append('the face is turned away')
    if _FACE_DEFOCUSED_RE.search(body):
        out.append('the face is out of the focal plane')
    return out

def find_framing_faults(text: str) -> list[str]:
    faults: list[str] = []
    roles = hand_roles(text)
    if len(roles) > HAND_BUDGET:
        faults.append(f'{len(roles)} hand/arm placements for two hands — ' + '; '.join(roles) + '. A renderer resolves the extra one by detaching it.')
    hidden = face_hidden_in_body(text)
    mouth_roles = [r for r in roles if 'mouth' in r]
    if hidden and mouth_roles:
        faults.append('the gesture is at the mouth but ' + ' and '.join(hidden) + ' — there is no mouth for it to enter')
    if hidden and face_accessory(text):
        faults.append(f'face accessory ({face_accessory(text)}) is named but ' + ' and '.join(hidden))
    return faults
_SENTENCE_SPLIT_RE = re.compile('(?<=\\.)\\s+')

def strip_face_accessory(text: str) -> tuple[str, list[str]]:
    if not text or not _HARDWARE_NOUN_RE.search(text):
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        segments = [s for s in sentence.split(',')]
        survivors = []
        for segment in segments:
            if _HARDWARE_NOUN_RE.search(segment):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        rebuilt = ','.join(survivors).strip()
        if not re.search('[A-Za-z0-9]', rebuilt):
            continue
        if not rebuilt.endswith(('.', '!', '?')):
            rebuilt += '.'
        kept.append(rebuilt)
    out = ' '.join(kept).strip()
    if not out:
        return (text, [])
    return (out, [f'face accessory {d!r} dropped: this crop cannot resolve a mouth' for d in dropped])
_ORTHO_CONTEXT_RE = re.compile('\\b(?:teeth|tooth|mouth|lips?|smile|ceramic|metallic|orthodontic|enamel|archwire)\\b', re.IGNORECASE)
_HARDWARE_DESCRIPTOR_RE = re.compile('(?:\\b(?:fine|thin|light|delicate|neat|small|square|clear|visible|bonded|dental|orthodontic|ceramic|metallic|metal|silver|gold|steel|wire|tooth-coloured|tooth-colored|pink|blue|red|black|white|purple|green|rose|clear-ceramic|colourless|colorless)\\s+)+$', re.IGNORECASE)
_HARDWARE_TAIL_RE = re.compile('\\s+(?:on|across|over|along)\\s+(?:her|his|their|the)\\s+(?:upper\\s+|lower\\s+|top\\s+|bottom\\s+|front\\s+)?teeth\\b', re.IGNORECASE)
_HARDWARE_CONNECTOR_RE = re.compile('\\b(?:(?:with|and|showing|revealing|over|wearing|her|the)\\s+){1,2}$', re.IGNORECASE)

def strip_hardware_for_crop(prompt: str, *, camera: str, genre: str) -> tuple[str, list[str]]:
    from .. import genres
    text = prompt or ''
    if not text or not genres.has_face_accessory(genre) or mouth_legible(camera):
        return (text, [])
    spans: list[tuple[int, int]] = []
    for match in _HARDWARE_NOUN_RE.finditer(text):
        seg_start = max(text.rfind(',', 0, match.start()), text.rfind('.', 0, match.start())) + 1
        cut = [i for i in (text.find(',', match.end()), text.find('.', match.end())) if i != -1]
        seg_end = min(cut) if cut else len(text)
        if not _ORTHO_CONTEXT_RE.search(text[seg_start:seg_end]):
            continue
        start, end = (match.start(), match.end())
        lead = _HARDWARE_DESCRIPTOR_RE.search(text[seg_start:start])
        if lead:
            start = seg_start + lead.start()
        tail = _HARDWARE_TAIL_RE.match(text, end)
        if tail:
            end = tail.end()
        joint = _HARDWARE_CONNECTOR_RE.search(text[seg_start:start])
        if joint:
            start = seg_start + joint.start()
        if spans and start <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(end, spans[-1][1]))
        else:
            spans.append((start, end))
    if not spans:
        return (text, [])
    pieces, last = ([], 0)
    for start, end in spans:
        pieces.append(text[last:start])
        last = end
    pieces.append(text[last:])
    out = ''.join(pieces)
    out = re.sub('[ \\t]{2,}', ' ', out)
    out = re.sub('\\s+([,.;:])', '\\1', out)
    out = re.sub(',\\s*(?=[,.])', '', out)
    out = re.sub('(^|[.]\\s+),\\s*', '\\1', out).strip()
    removed = [' '.join(text[s:e].split()) for s, e in spans]
    if not re.search('[A-Za-z]', out):
        return (text, [])
    if has_explicit_age(text) and (not has_explicit_age(out)):
        return (text, [f'face accessory {removed!r} kept: removing it would lose the stated age'])
    return (out, [f'face accessory {r!r} removed: this crop holds no mouth' for r in removed])
_FACE_GEOMETRY_RE = re.compile('\\b(face|facial|jaws?|jawlines?|chins?|noses?|nostrils?|brows?|eyebrows?|cheekbones?|cheeks?|moles?|dimples?|foreheads?|temples?|eyes?|iris|gaze|eyelids?|lash(?:es)?|lips?|mouths?|teeth|smile|smirk|grin|freckl\\w*)\\b', re.IGNORECASE)
_DISTAL_RE = re.compile('\\b(barefoot|feet|foot|ankles?|calf|calves|shins?|heels?|toes?|soles?|trainers?|sneakers?|boots?|sandals?|espadrilles?|stilettos?|pumps?|loafers?|socks?|stockings?|thigh-highs?|hold-ups?|tights|leggings|leg warmers)\\b', re.IGNORECASE)
_CHEST_RE = _profile_value('prompt_rules', '_CHEST_RE')
_HAIR_FEATURE_RE = re.compile('\\b(hair|hairline|braid\\w*|plait\\w*|ponytail|bun|fringe|bangs|curl\\w*|ringlets?|dreadlock\\w*|cornrow\\w*|wave[sd]?|centre part|center part|side part|middle part|parted|parting|crown|updo|chignon|tousled|one-length|glass-straight|poker-straight|blunt-cut|layered|scalp|roots|tendrils?|wisps?|strands?)\\b', re.IGNORECASE)
_NO_HEAD_SCALES = ('hands-and-fabric', 'hands and fabric', 'feet-and-residual', 'feet and residual')
_NO_FACE_SCALES = ('hips-to-upper-thigh', 'hips to upper thigh', 'hips-to-thigh', 'hips to thigh', 'back detail', 'nape', 'waist down', 'below the waist', 'lower torso', 'hips and belly', 'hip and thigh', 'hips and thighs')
_DETAIL_SCALES = ('macro', 'edge to edge', 'extreme close', 'tight crop')
CROP_FULL = 'full'
CROP_NO_FACE = 'no_face'
CROP_NO_HEAD = 'no_head'
CROP_DETAIL = 'detail'

def plate_identity(card_identity: str) -> tuple[str, list[str]]:
    text, notes = strip_face_accessory(card_identity or '')
    return (_one_of_her(text), notes)
_SUBJECT_ARTICLE_RE = re.compile('\\b(a|an)(?=\\s+(?:\\d|adult\\b))', re.I)

def _one_of_her(text: str) -> str:
    if not text or re.search('\\ba single\\b', text, re.I):
        return text

    def _sub(m: re.Match) -> str:
        article = 'A' if m.group(1)[0].isupper() else 'a'
        return f'{article} single'
    return _SUBJECT_ARTICLE_RE.sub(_sub, text, count=1)

def crop_inventory(camera: str) -> str:
    text = ' '.join((camera or '').lower().split())
    if any((scale in text for scale in _DETAIL_SCALES)):
        return CROP_DETAIL
    if any((scale in text for scale in _NO_HEAD_SCALES)):
        return CROP_NO_HEAD
    if any((scale in text for scale in _NO_FACE_SCALES)):
        return CROP_NO_FACE
    return CROP_FULL

def location_for_crop(description: str, camera: str) -> tuple[str, bool]:
    text = (description or '').strip()
    if not text or (crop_inventory(camera) == 'full' and (not _is_close_crop(camera))):
        return (text, False)
    if not _is_close_crop(camera):
        return (text, False)
    first = re.split('(?<=[a-z0-9])[,.;]\\s+', text)[0].strip().rstrip('.,;')
    if not first or len(first) >= len(text):
        return (text, False)
    return (first, True)
_CLOSE_CROP_RE = re.compile('\\b(tight face|head[- ]and[- ]shoulders|hands[- ]and[- ]fabric|chest[- ]up|hips[- ]to[- ]upper[- ]thigh|feet[- ]and[- ]residual|bust|macro|back detail)\\b', re.I)

def _is_close_crop(camera: str) -> bool:
    return bool(_CLOSE_CROP_RE.search(camera or ''))

def strip_out_of_crop(text: str, inventory: str) -> tuple[str, list[str]]:
    if not text or inventory not in (CROP_NO_HEAD, CROP_NO_FACE, CROP_DETAIL):
        return (text, [])
    patterns = [_FACE_GEOMETRY_RE, _CHEST_RE]
    if inventory in (CROP_NO_HEAD, CROP_DETAIL):
        patterns.append(_HAIR_FEATURE_RE)
    if inventory == CROP_DETAIL:
        patterns.append(_DISTAL_RE)
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors = []
        for segment in sentence.split(','):
            if any((rx.search(segment) for rx in patterns)):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned and (not survivors) and (not kept):
                    survivors.append(segment)
                    continue
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        rebuilt = ','.join(survivors).strip()
        if not re.search('[A-Za-z0-9]', rebuilt):
            continue
        if not rebuilt.endswith(('.', '!', '?')):
            rebuilt += '.'
        kept.append(rebuilt)
    out = ' '.join(kept).strip()
    if not out or not re.search('[A-Za-z0-9]', out):
        return (text, [])
    return (out, [f'{d!r} dropped: this crop cannot hold it, and naming it pulls the frame back out to include it' for d in dropped])
_BELOW_CHEST_RE = _profile_value('prompt_rules', '_BELOW_CHEST_RE')
_UPPER_GARMENT_RE = re.compile('\\b(crop tops?|tops?|t-?shirts?|shirts?|blouses?|bras?|bralettes?|bodysuits?|camisoles?|cami|tanks?|tank tops?|sweaters?|jumpers?|cardigans?|hoodies?|jackets?|coats?|blazers?|vests?|corsets?|bustiers?|halters?|turtlenecks?|knits?|sweatshirts?|tees?|polos?|henleys?|singlets?|camis)\\b', re.IGNORECASE)
_NO_HIPS_SCALES = ('tight face', 'head-and-shoulders', 'head and shoulders', 'chest-up', 'chest up', 'face', 'nape', 'back detail', 'macro', 'extreme close', 'feet-and-residual', 'feet and residual')
_HEAD_WEAR_RE = re.compile('\\b(sunglasses|eyeglasses|glasses|spectacles|eyewear|earrings?|ear cuffs?|barrettes?|hair clips?|hair pins?|hairpins?|headbands?|tiaras?|hair ribbons?|ribbons? (?:tied )?in (?:her|the) hair|scrunchies?|hair ties?)\\b', re.IGNORECASE)
_NECK_WEAR_RE = re.compile('\\b(necklaces?|chokers?|pendants?|silk ties?|neckties?)\\b', re.IGNORECASE)

def strip_worn_out_of_crop(text: str, camera: str, *, fail_safe: bool=True) -> tuple[str, list[str]]:
    rng = _crop_range(camera)
    if not text or rng is None:
        return (text, [])
    lo = rng[0]
    patterns = [rx for rx, zone in ((_HEAD_WEAR_RE, 1), (_NECK_WEAR_RE, 2)) if lo > zone or lo < 0]
    if not patterns:
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors = []
        for segment in sentence.split(','):
            if any((rx.search(segment) for rx in patterns)):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        joined = ','.join(survivors).strip(' ,.')
        if joined:
            kept.append(joined if joined.endswith('.') else joined + '.')
    out = ' '.join(kept).strip()
    if not dropped:
        return (text, [])
    if not re.search('[A-Za-z0-9]', out):
        return (text, []) if fail_safe else ('', dropped)
    return (out, dropped)
_HEAD_FEATURE_RE = re.compile('\\b(gaze|eyes?|eyelids?|lashes|brows?|eyebrows?|chin|face|jaw|jawline|nose|cheeks?|cheekbones?|forehead|temples?)\\b', re.IGNORECASE)

def strip_head_on_headless(text: str, camera: str) -> tuple[str, list[str]]:
    if not text or holds_head(camera) or _crop_range(camera) is None:
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors = []
        for segment in sentence.split(','):
            probe = segment
            for noise in _CROP_NOISE:
                probe = noise.sub(' ', probe)
            if _HEAD_FEATURE_RE.search(probe):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        joined = ','.join(survivors).strip(' ,.')
        if joined:
            kept.append(joined if joined.endswith('.') else joined + '.')
    if not dropped:
        return (text, [])
    out = ' '.join(kept).strip()
    if not re.search('[A-Za-z0-9]', out):
        return (text, [])
    return (out, dropped)

def holds_hips(camera: str) -> bool:
    text = ' '.join((camera or '').lower().split())
    extent = text.split('·', 1)[1] if '·' in text else text
    return not any((scale in extent for scale in _NO_HIPS_SCALES))

def strip_below_chest(text: str, *, fail_safe: bool=True) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors = []
        for segment in sentence.split(','):
            if _BELOW_CHEST_RE.search(segment) and (not _UPPER_GARMENT_RE.search(segment)):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        joined = ','.join(survivors)
        if joined.strip(' ,.'):
            kept.append(joined)
    out = ' '.join((k.strip() for k in kept if k.strip()))
    out = re.sub('\\s{2,}', ' ', out).strip(' ,.')
    if not re.search('[A-Za-z0-9]', out):
        if fail_safe:
            return (text, [])
        return ('', dropped)
    return (out + '.' if out and (not out.endswith('.')) else out, dropped)
_NO_BUST_SCALES = ('tight face', 'head-and-shoulders', 'head and shoulders', 'macro', 'extreme close', 'tight crop', 'edge to edge', 'hands-and-fabric', 'hands and fabric', 'feet-and-residual', 'feet and residual', 'hips-to-upper-thigh', 'hips to upper thigh', 'back detail', 'nape')

def strip_above_crop(text: str, *, fail_safe: bool=True) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors = []
        for segment in sentence.split(','):
            if _UPPER_GARMENT_RE.search(segment) and (not _BELOW_CHEST_RE.search(segment)):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        joined = ','.join(survivors).strip(' ,.')
        if joined:
            kept.append(joined if joined.endswith('.') else joined + '.')
    out = ' '.join(kept).strip()
    if not re.search('[A-Za-z0-9]', out):
        if fail_safe:
            return (text, [])
        return ('', dropped)
    return (out, dropped)

def holds_bust(camera: str) -> bool:
    text = ' '.join((camera or '').lower().split())
    extent = text.split('·', 1)[1] if '·' in text else text
    return not any((scale in extent for scale in _NO_BUST_SCALES))
_CONJUNCT_SPLIT_RE = re.compile('(\\s+(?:with|and)\\s+)', re.IGNORECASE)

def _without_chest_conjunct(segment: str) -> str | None:
    parts = _CONJUNCT_SPLIT_RE.split(segment)
    if len(parts) < 3:
        return None
    kept: list[tuple[str, str]] = []
    removed = False
    for i in range(0, len(parts), 2):
        piece = parts[i]
        if _CHEST_RE.search(piece):
            removed = True
            continue
        kept.append((parts[i - 1] if i else '', piece))
    if not removed or not kept:
        return None
    out = kept[0][1]
    for sep, piece in kept[1:]:
        out += (sep or ' ') + piece
    return out if re.search('[A-Za-z0-9]', out) else None
_REAR_VIEWPOINTS = ('full rear', 'rear view', 'from behind', 'back to the camera', 'back to camera', 'point of view')
_FACE_VISIBLE_DESPITE_REAR = ('over-the-shoulder', 'over the shoulder', 'look-back', 'look back', 'looking back', 'looks back', 'glancing back')

def shows_face(camera: str) -> bool:
    text = ' '.join((camera or '').lower().split())
    view = text.split('·', 1)[0] if '·' in text else text
    if any((k in view for k in _FACE_VISIBLE_DESPITE_REAR)):
        return True
    return not any((k in view for k in _REAR_VIEWPOINTS))

def holds_head(camera: str) -> bool:
    rng = _crop_range(camera)
    if rng is None:
        return True
    return rng[0] == 0

def strip_bust(text: str) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors: list[str] = []
        for segment in sentence.split(','):
            if _CHEST_RE.search(segment):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned and (not survivors) and (not kept):
                    survivors.append(segment)
                    continue
                finer = _without_chest_conjunct(segment)
                if finer is not None:
                    survivors.append(finer)
                    dropped.append(cleaned)
                    continue
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        rebuilt = ','.join(survivors).strip()
        if not re.search('[A-Za-z0-9]', rebuilt):
            continue
        if not rebuilt.endswith(('.', '!', '?')):
            rebuilt += '.'
        kept.append(rebuilt)
    out = ' '.join(kept).strip()
    if not out or not re.search('[A-Za-z0-9]', out):
        return (text, [])
    return (out, [f'{d!r} dropped: this crop ends above the bust, and naming it pulls the frame back out to include it' for d in dropped])
_HAIR_LANDMARK = _profile_value('prompt_rules', '_HAIR_LANDMARK')
_HAIR_FALL_RE = re.compile(f'\\s*\\b(?:falling|fallen|hanging|spilling|running|reaching|carried|worn)?\\s*(?:down\\s+(?:the|her|his)\\s+back\\s+)?(?:to|past|below|beyond|at)\\s+(?:the\\s+|her\\s+|his\\s+)?{_HAIR_LANDMARK}(?:[-\\s]length)?\\b', re.IGNORECASE)
_HAIR_LENGTH_RE = re.compile(f'\\b{_HAIR_LANDMARK}[-\\s]length\\b', re.IGNORECASE)
_HAIR_CHAIN_STOP_RE = _profile_value('prompt_rules', '_HAIR_CHAIN_STOP_RE')

def strip_hair_landmark(text: str) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    notes: list[str] = []
    out_segments: list[str] = []
    in_hair_chain = False
    for segment in text.split(','):
        if _HAIR_FEATURE_RE.search(segment):
            in_hair_chain = True
        elif in_hair_chain and _HAIR_CHAIN_STOP_RE.search(segment):
            in_hair_chain = False
        if not in_hair_chain:
            out_segments.append(segment)
            continue
        edited = _HAIR_FALL_RE.sub('', segment)
        edited = _HAIR_LENGTH_RE.sub('long', edited)
        edited = re.sub('(?:\\s+\\b(?:to|at|past|below|beyond|down|into|falling|fallen|hanging|spilling|running|reaching|cascading|tumbling|flowing|trailing|sweeping|worn|carried)\\b)+\\s*$', '', edited.rstrip())
        edited = re.sub('\\s{2,}', ' ', edited)
        if edited.strip(' .') != segment.strip(' .') and segment.strip(' ,.'):
            notes.append(f"{' '.join(segment.split()).strip(' ,.')!r} rewritten: this crop ends above the landmark, and hair reaching it needs a torso in the frame")
        if segment.strip(' ,.') and (not re.search('[A-Za-z0-9]', edited)):
            continue
        out_segments.append(edited)
    out = ','.join(out_segments)
    out = re.sub('\\s{2,}', ' ', out).strip()
    out = re.sub('\\s+([,.])', '\\1', out)
    if not out or not re.search('[A-Za-z0-9]', out):
        return (text, [])
    return (out, notes)
_BELOW_SHOULDER_LENGTH_RE = _profile_value('prompt_rules', '_BELOW_SHOULDER_LENGTH_RE')

def hair_length_for_crop(hair_length: str, camera: str) -> str:
    value = (hair_length or '').strip()
    if not value or holds_hips(camera):
        return value
    return 'Long' if _BELOW_SHOULDER_LENGTH_RE.search(value) else value
_NO_FEET_SCALES = ('hands-and-fabric', 'hands and fabric', 'hips-to-upper-thigh', 'hips to upper thigh', 'hips-to-thigh', 'hips to thigh', 'head-and-shoulders', 'head and shoulders', 'tight face', 'back detail', 'nape', 'chest-up', 'chest up', 'waist-up', 'waist up', 'three-quarter', 'three quarter', 'mid-thigh up', 'macro', 'edge to edge', 'extreme close', 'tight crop', 'waist down', 'below the waist', 'lower torso', 'hips and belly', 'hip and thigh', 'hips and thighs')

def holds_feet(camera: str) -> bool:
    text = ' '.join((camera or '').lower().split())
    extent = text.split('·', 1)[1] if '·' in text else text
    if 'feet-and-residual' in extent or 'feet and residual' in extent:
        return True
    return not any((scale in extent for scale in _NO_FEET_SCALES))
_CAMERA_GLOSS_RE = re.compile('\\s*[（(]\\s*(?:figure small[^)）]*|head[- ]to[- ]toe|mid-thigh up|nape[^)）]*|head to toe)\\s*[)）]', re.IGNORECASE)
_CAMERA_GLOSS_DASH_RE = re.compile('\\s*[—–-]\\s*figure small[^,·]*', re.IGNORECASE)

def clean_camera(camera: str) -> str:
    if not camera:
        return camera
    out = _CAMERA_GLOSS_RE.sub('', camera)
    out = _CAMERA_GLOSS_DASH_RE.sub('', out)
    out = re.sub('\\s+', ' ', out).strip()
    return re.sub('\\s*,\\s*(?=,|$)', '', out)

def strip_distal(text: str, *, fail_safe: bool=True) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    kept: list[str] = []
    dropped: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(text):
        survivors = []
        for segment in sentence.split(','):
            if _DISTAL_RE.search(segment):
                cleaned = ' '.join(segment.split()).strip(' ,.')
                if cleaned:
                    dropped.append(cleaned)
                continue
            survivors.append(segment)
        rebuilt = ','.join(survivors).strip()
        if not re.search('[A-Za-z0-9]', rebuilt):
            continue
        if not rebuilt.endswith(('.', '!', '?')):
            rebuilt += '.'
        kept.append(rebuilt)
    out = ' '.join(kept).strip()
    if not out or not re.search('[A-Za-z0-9]', out):
        if fail_safe:
            return (text, [])
        out = ''
    return (out, [f'{d!r} dropped: this crop does not reach her feet, and naming footwear pulls the frame back out until the shoes fit' for d in dropped])

def expression_from_soul(face_slot: str, identity_clause: str) -> str:
    face = (face_slot or '').strip()
    if not face:
        return expression_clause(identity_clause)
    text = f"Her expression: {face.rstrip('.')}"
    if face_accessory(identity_clause) and (not _MOUTH_STATED_RE.search(face)):
        text += ', her lips parted just enough to show the upper teeth'
    if not _WARMTH_STATED_RE.search(face):
        text += ', the warmth reaching her eyes'
    return text
_WARMTH_STATED_RE = re.compile('\\b(warm\\w*|cold|cool|flat|blank|hard|amused|laugh\\w*|smil\\w*|grin\\w*|delighted|bored|tired|dead|soft)\\b', re.IGNORECASE)
_MOUTH_STATED_RE = re.compile('\\b(mouth|lips?|teeth|smile|smirk|grin|tongue|jaw|parted|closed|open)\\b', re.IGNORECASE)

def expression_clause(identity_clause: str) -> str:
    if face_accessory(identity_clause):
        return _EXPRESSION_WITH_FACE_ACCESSORY
    return _EXPRESSION_PLAIN

def find_negations(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for match in NEGATION_RE.finditer(text or ''):
        start = max(0, match.start() - CONTEXT)
        end = min(len(text), match.end() + CONTEXT)
        fragment = ' '.join(text[start:end].split())
        if start > 0:
            fragment = '…' + fragment
        if end < len(text):
            fragment = fragment + '…'
        key = match.group(0).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(fragment)
    return out

def is_affirmative(text: str) -> bool:
    return not find_negations(text)

def strip_negated_clauses(text: str) -> str:
    if not text or not NEGATION_RE.search(text):
        return text
    kept = [seg for seg in text.split(',') if not NEGATION_RE.search(seg)]
    out = ','.join(kept).strip().strip(',').strip()
    out = re.sub('\\s{2,}', ' ', out)
    if not re.search('[A-Za-z0-9]', out):
        return text
    return out

def find_banned_terms(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for match in BANNED_TERMS_RE.finditer(text or ''):
        key = match.group(0).lower()
        if key in seen:
            continue
        seen.add(key)
        start = max(0, match.start() - CONTEXT)
        end = min(len(text), match.end() + CONTEXT)
        fragment = ' '.join(text[start:end].split())
        out.append(('…' if start else '') + fragment + ('…' if end < len(text) else ''))
    return out

def banned_message(fragments: list[str]) -> str:
    quoted = '; '.join((f'"{f}"' for f in fragments[:4]))
    return f"The prompt uses youth-signalling language, which a renderer weights toward youth no matter what age is stated later. Offending: {quoted}. Every subject here is a verified adult — say the exact age and use 'woman'/'man', never 'young', 'girl' or any age-ambiguous word."

def has_explicit_age(text: str) -> bool:
    return bool(AGE_RE.search(text or ''))

def missing_identity_terms(text: str, terms: list[str]) -> list[str]:
    haystack = IDENTITY_SEPARATOR_RE.sub(' ', text.casefold()).strip()
    missing: list[str] = []
    seen: set[str] = set()
    for raw in terms:
        term = str(raw or '').strip()
        key = IDENTITY_SEPARATOR_RE.sub(' ', term.casefold()).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        if key not in haystack:
            missing.append(term)
    return missing

def identity_terms_message(terms: list[str]) -> str:
    quoted = ', '.join((f'"{term}"' for term in terms))
    return f"The prompt omitted required casting identity term(s): {quoted}. State every term explicitly near that person's age and physical description; these are authoritative identity facts, not optional style."

def word_count(text: str) -> int:
    return len(WORD_RE.findall(text or ''))

def finish_card_portrait(identity_clause: str, hair_length: str='', hardware: str='', face_slot: str='', card_id: str='', garment: str='', setup: str='', *, treatment: str='') -> tuple[str, list[str]]:
    notes: list[str] = []
    head = (identity_clause or '').strip().rstrip(' ,;:')
    suffix = casting_suffix(hair_length, card_id, garment, setup, head, treatment=treatment)
    if not head:
        return (f'{suffix}.', notes)
    head, restored = restore_face_accessory(head, hardware)
    notes.extend(restored)
    head = head.strip().rstrip(' ,;:')
    if not head.endswith('.'):
        head += '.'
    expression = expression_from_soul(face_slot, hardware or head)
    return (f'{head} {expression}. {suffix}.', notes)
SCHEME_COLOURS = frozenset(_profile_value('prompt_rules', 'SCHEME_COLOURS'))

def identity_sentence(card_prompt: str) -> str:
    text = (card_prompt or '').strip()
    if not text:
        return ''
    cut = text.find(_CASTING_FURNITURE_OPENER)
    if cut != -1:
        text = text[:cut].strip()
    head = text.split('. ')[0].strip().rstrip(' .,;:')
    return f'{head}.' if head else ''
BACKDROP_RE = re.compile('\\b(?:plain\\s+seamless\\s+backdrop|seamless\\s+backdrop|grey\\s+seamless|gray\\s+seamless|studio\\s+cyclorama|cyclorama|plain\\s+background|white\\s+backdrop|studio\\s+backdrop|on\\s+a\\s+plinth)\\b', re.IGNORECASE)

def find_backdrop_terms(text: str) -> list[str]:
    seen: list[str] = []
    for match in BACKDROP_RE.finditer(text or ''):
        fragment = match.group(0)
        if fragment.lower() not in {s.lower() for s in seen}:
            seen.append(fragment)
    return seen

def backdrop_message(fragments: list[str]) -> str:
    listed = ', '.join((f'"{f}"' for f in fragments))
    return f'The prompt names studio furniture: {listed}. A plate is a photograph of a person in a real place, not a product shot. Name ONE simple real location in a short clause -- a doorway, a stairwell, a plaster wall, a window -- and give her the light that falls there.'
_CROP_ZONES = _profile_value('prompt_rules', '_CROP_ZONES')
_CROP_ZONE_RES = tuple(((i, n, re.compile(rx, re.I)) for i, n, rx in _CROP_ZONES))
_CROP_RANGES: tuple[tuple[str, tuple[int, int]], ...] = (('hands-and-fabric', (-1, -1)), ('hands and fabric', (-1, -1)), ('feet-and-residual', (8, 9)), ('feet and residual', (8, 9)), ('hips-to-upper-thigh', (6, 7)), ('hips to upper thigh', (6, 7)), ('head-and-shoulders', (0, 3)), ('head and shoulders', (0, 3)), ('tight face', (0, 1)), ('back detail', (0, 5)), ('chest-up', (0, 3)), ('chest up', (0, 3)), ('waist-up', (0, 5)), ('waist up', (0, 5)), ('three-quarter', (0, 7)))
_CROP_NOISE = tuple((re.compile(rx, re.I) for rx in ('\\bhair\\s+(?:falling|down|drawn|worn|swept|pulled)?\\s*(?:to|down|past|over)\\s+(?:the\\s+|her\\s+)?(?:waist|hips?|shoulders?|mid-back|thighs?)\\b', '\\b[\\w]+-length\\b', '\\b(?:tight|narrow|nipped|small|slim|slender|defined|high|low|broad|wide|full|soft|lean)\\s+(?:waist|hips?|bust)\\b', '\\b(?:lying|lies|lay)\\s+(?:down\\s+)?on\\s+(?:her|his|their)\\s+(?:belly|stomach|back|side)\\b', '\\b(?:at|from)\\s+[\\w-]+\\s+(?:height|level)\\b', '\\b(?:slender\\s+|petite\\s+|athletic\\s+|lean\\s+)?adult\\s+(?:face and neck|figure|proportions|build|body)\\b', '\\b(?:her |the )?face\\s+(?:turned|angled|hidden|dropped)[^,.]{0,60}', '\\bthe back of (?:her|the) head\\b', '\\bout of focus\\b|\\bbehind the focal plane\\b', '\\bmid-thigh up\\b|\\bhips-to-upper-thigh\\b|\\bwaist-up\\b|\\bchest-up\\b|\\bhead-and-shoulders\\b|\\bhands-and-fabric\\b|\\bfeet-and-residual\\b|\\bback detail\\b|\\bthree-quarter\\b|\\bfull-length\\b|\\bhead-to-toe\\b', '\\b\\d{2}mm\\b')))
_PLANNER_OBJECT_NOISE = tuple((re.compile(rx, re.I) for rx in ("\\bzip(?:per)?(?:['\\u2019]s)?\\s+teeth\\b|\\bteeth\\s+of\\s+(?:the|a|her)\\s+zip(?:per)?\\b", '\\blip\\s+of\\s+(?:the|a|an)\\b|\\b(?:over|on|along|at)\\s+the\\s+lip\\b', '\\bhook[- ]and[- ]eyes?\\b', '\\bhair\\s+(?:tie|band|clip|elastic)s?\\b', '\\bfringe\\s+of\\b', '\\bface[- ](?:down|up)\\b')))

def _crop_range(camera: str) -> tuple[int, int] | None:
    text = ' '.join((camera or '').lower().split())
    extent = text.split('·', 1)[1] if '·' in text else text
    for name, rng in _CROP_RANGES:
        if name in extent:
            return rng
    return None
_FRAMING_HOLDS: tuple[tuple[str, str], ...] = (('environmental', 'The frame holds the whole figure, small in the place around it, at one scale.'), ('full-length', 'The frame holds the whole figure from head to feet, at one scale.'), ('full length', 'The frame holds the whole figure from head to feet, at one scale.'), ('three-quarter', 'The frame holds the figure from the head to mid-thigh, at one scale.'), ('waist-up', 'The frame holds the figure from the head to the waist.'), ('waist up', 'The frame holds the figure from the head to the waist.'), ('chest-up', 'The frame holds the figure from the head to the chest.'), ('chest up', 'The frame holds the figure from the head to the chest.'))

def framing_holds(camera: str) -> str:
    text = ' '.join((camera or '').lower().split())
    extent = text.split('·', 1)[1] if '·' in text else ''
    for name, sentence in _FRAMING_HOLDS:
        if name in extent:
            return sentence
    return ''

def find_out_of_crop(text: str, camera: str) -> list[str]:
    rng = _crop_range(camera)
    if rng is None:
        return []
    lo, hi = rng
    body = text or ''
    for noise in _CROP_NOISE:
        body = noise.sub(' ', body)
    found: list[tuple[int, str]] = []
    for zone, name, pattern in _CROP_ZONE_RES:
        if not pattern.search(body):
            continue
        if lo < 0:
            gap = 3
        elif zone < lo:
            gap = lo - zone
        elif zone > hi:
            gap = zone - hi
        else:
            continue
        if gap >= 2:
            found.append((gap, name))
    return [name for _gap, name in sorted(found, reverse=True)]
_HEAD_ZONE_NAMES = ('hair', 'face')

def crop_word_hits(text: str, camera: str, zones: tuple[str, ...] | None=None) -> list[tuple[str, list[str]]]:
    body = text or ''
    for noise in _PLANNER_OBJECT_NOISE:
        body = noise.sub(' ', body)
    found = [z for z in find_out_of_crop(body, camera) if zones is None or z in zones]
    if not found:
        return []
    for noise in _CROP_NOISE:
        body = noise.sub(' ', body)
    out: list[tuple[str, list[str]]] = []
    for zone in found:
        pattern = next((p for _i, n, p in _CROP_ZONE_RES if n == zone))
        words: list[str] = []
        for m in pattern.finditer(body):
            w = m.group(0).lower()
            if w not in words:
                words.append(w)
        out.append((zone, words))
    return out

def head_word_hits(text: str, camera: str) -> list[tuple[str, list[str]]]:
    if holds_head(camera):
        return []
    return crop_word_hits(text, camera, _HEAD_ZONE_NAMES)

def head_words_on_headless(text: str, camera: str) -> list[str]:
    return [zone for zone, _words in head_word_hits(text, camera)]

def out_of_crop_message(regions: list[str], camera: str) -> str:
    listed = ', '.join(regions)
    extent = (camera or '').split('·')[-1].strip() or camera
    return f'The camera says {extent!r} and the prompt names {listed}. A renderer draws every noun, so a region this crop cannot hold does not fail to render -- it widens the frame until the region fits, and the close shot comes back a full-length. Rewrite naming ONLY what is inside this crop: what fills the frame first and in the most words, then what touches it, then the setting behind it in one clause.'
MIN_RENDER_AGE = 21

def render_age(card_age: int) -> int:
    age = int(card_age or 0)
    if age <= 0:
        return 0
    return max(age, MIN_RENDER_AGE)

def is_scheme_colour(color: str) -> bool:
    return (color or '').strip().lower() in SCHEME_COLOURS
MAX_PIECES = 8
PIECE_GARMENT_MAX = 48
PIECE_COLOUR_MAX = 32
PIECE_MATERIAL_MAX = 32

def parse_pieces(raw) -> list[dict]:
    if isinstance(raw, list):
        candidates = raw
    else:
        text = ('' if raw is None else str(raw)).strip()
        if not text:
            return []
        try:
            candidates = json.loads(text)
        except (ValueError, TypeError):
            return []
        if not isinstance(candidates, list):
            return []
    out: list[dict] = []
    for item in candidates[:MAX_PIECES]:
        if not isinstance(item, dict):
            continue
        garment = str(item.get('garment') or '').strip()[:PIECE_GARMENT_MAX]
        colour = str(item.get('color') or '').strip()[:PIECE_COLOUR_MAX]
        if not garment:
            continue
        piece = {'garment': garment, 'color': colour}
        material = str(item.get('material') or '').strip()[:PIECE_MATERIAL_MAX]
        if material:
            piece['material'] = material
        out.append(piece)
    return out

def _fold(text: str) -> str:
    import unicodedata
    decomposed = unicodedata.normalize('NFKD', str(text or ''))
    bare = ''.join((c for c in decomposed if not unicodedata.combining(c)))
    return ' '.join(bare.casefold().split())

def match_material_option(value, options) -> str:
    wanted = _fold(value)
    if not wanted:
        return ''
    for option in options or ():
        if _fold(option) == wanted:
            return str(option)
    return ''

def same_material(a, b) -> bool:
    return bool(_fold(a)) and _fold(a) == _fold(b)

def resolve_piece_materials(pieces, options, look_material: str='') -> tuple[list[dict], list[tuple[str, str]]]:
    look = _fold(look_material)
    out: list[dict] = []
    rejected: list[tuple[str, str]] = []
    for piece in parse_pieces(pieces):
        stated = piece.get('material', '')
        clean = {'garment': piece['garment'], 'color': piece['color']}
        if stated:
            matched = match_material_option(stated, options)
            if not matched:
                rejected.append((piece['garment'], stated))
            elif _fold(matched) != look:
                clean['material'] = matched
        out.append(clean)
    return (out, rejected)

def piece_fabric(garment: str, own: str, look: str, fold_look: bool=False) -> str:
    noun_words = set(re.findall('[^\\W_]+', _fold(garment)))

    def named(fabric: str) -> bool:
        words = re.findall('[^\\W_]+', _fold(fabric))
        return bool(words) and all((word in noun_words for word in words))
    own = (own or '').strip().lower()
    if not own:
        look = (look or '').strip().lower()
        return '' if fold_look and look and named(look) else look
    return '' if named(own) else own

def piece_phrase(pieces, material: str='', fold_look: bool=False) -> str:
    return join_entries(piece_entries(pieces, material, fold_look))

def piece_entries(pieces, material: str='', fold_look: bool=False) -> list[str]:
    phrases: list[str] = []
    for piece in parse_pieces(pieces):
        colour = '' if is_scheme_colour(piece['color']) else piece['color'].strip().lower()
        cloth = piece_fabric(piece['garment'], piece.get('material', ''), material, fold_look)
        words = ' '.join((w for w in (colour, cloth, piece['garment'].lower()) if w))
        phrases.append(f'{_article(words)}{words}')
    return phrases

def join_entries(phrases) -> str:
    phrases = [p for p in phrases or () if p]
    if not phrases:
        return ''
    if len(phrases) == 1:
        return phrases[0]
    return ', '.join(phrases[:-1]) + f' and {phrases[-1]}'
_LEADING_ARTICLE = re.compile('^(?:a|an)\\s+', re.IGNORECASE)

def _garment_fold(text: str) -> str:
    return fold_text(_fold(text))

def missing_garment_entries(prompt: str, entries) -> list[str]:
    haystack = f' {_garment_fold(prompt)} '
    missing: list[str] = []
    for entry in entries or ():
        needle = _garment_fold(_LEADING_ARTICLE.sub('', str(entry or '').strip()))
        if needle and f' {needle} ' not in haystack:
            missing.append(str(entry))
    return missing
PLATE_RESTORE_LEAD = 'The pieces are '
_PLATE_RESTORE_RE = re.compile('(?<!\\S)' + re.escape(PLATE_RESTORE_LEAD) + '.*?\\.(?=\\s|$)')

def strip_plate_restore(prompt: str) -> str:
    return ' '.join(_PLATE_RESTORE_RE.sub(' ', prompt or '').split())

def garments_message(missing: list[str]) -> str:
    return f'Your answer has to carry every entry of `fixed_garments` word for word. These entries still need to appear in it: {json.dumps(missing, ensure_ascii=False)}. Write your answer again, with every entry of `fixed_garments` copied word for word where your instructions place it.'

def _article(phrase: str) -> str:
    if phrase.rstrip().endswith('s'):
        return ''
    return 'an ' if phrase[:1].lower() in 'aeiou' else 'a '
PATTERN_PROSE = _profile_value('prompt_rules', 'PATTERN_PROSE')

def pattern_phrase(outfit) -> str:
    value = ((outfit or {}).get('pattern') or '').strip()
    if not value:
        return ''
    return PATTERN_PROSE.get(value, f'in {_article(value.lower())} {value.lower()}')

def footwear_phrase(outfit) -> str:
    outfit = outfit or {}
    family = (outfit.get('footwear') or '').strip()
    if not family:
        return ''
    if family.lower() == 'barefoot':
        return 'barefoot'
    colour = (outfit.get('footwear_color') or '').strip()
    if is_scheme_colour(colour):
        colour = ''
    heel = (outfit.get('footwear_heel') or '').strip()
    upper = (outfit.get('footwear_upper') or '').strip()
    if upper.lower() == 'plain':
        upper = ''
    if upper.lower().endswith(' boot') and family.lower() == 'boots':
        return ' '.join((w for w in (colour, heel, upper[:-len(' boot')], family) if w)).lower()
    words = ' '.join((w for w in (colour, upper, heel, family) if w))
    return words.lower()

def legwear_phrase(outfit) -> str:
    outfit = outfit or {}
    family = (outfit.get('legwear') or '').strip()
    if not family:
        return ''
    if family.lower() in ('bare legs', 'bare'):
        return 'bare legs'
    colour = (outfit.get('legwear_color') or '').strip()
    if is_scheme_colour(colour):
        colour = ''
    return ' '.join((w for w in (colour, family) if w)).lower()
PLATE_SCALES = ('full-length', 'three-quarter', 'waist-up', 'chest-up', 'head-and-shoulders', 'detail crop')
_FEET_SCALES = ('full-length',)
_FACE_SCALES = ('full-length', 'three-quarter', 'waist-up', 'chest-up', 'head-and-shoulders')

def _prints_face(genre: str) -> bool:
    gid = (genre or '').strip().lower()
    if not gid:
        return False
    try:
        from .. import genres
        return genres.prints_face(gid)
    except Exception:
        return False

def plate_scale_holds_face(scale: str) -> bool:
    value = ' '.join((scale or '').lower().split())
    if not value:
        return False
    if any((s in value for s in _NO_FACE_SCALES)):
        return False
    return any((s in value for s in _FACE_SCALES))

def face_sentence(already_named: str='') -> str:
    seen = (already_named or '').lower()
    if 'her face' in seen or 'the face' in seen:
        return ''
    return 'Her face is in the frame, turned toward the camera.'

def plate_scale_holds_feet(scale: str) -> bool:
    value = ' '.join((scale or '').lower().split())
    if not value:
        return False
    return any((s in value for s in _FEET_SCALES))

def pattern_sentence(outfit) -> str:
    phrase = pattern_phrase(outfit)
    if not phrase:
        return ''
    return f'The cloth is {phrase[3:].strip()}.' if phrase.startswith('in ') else ''

def feet_sentence(outfit, already_named: str='', noun: str='', genre: str | None=None) -> str:
    seen = (already_named or '').lower()
    legs = legwear_phrase(outfit)
    parts = [p for p in (legs, footwear_phrase(outfit)) if p and p.lower() not in seen]
    if not parts:
        return ''
    if legs:
        her = _possessive(noun, genre)
        bare_legs = 'bare legs' in parts
        rest = [p for p in parts if p not in ('bare legs', 'barefoot')]
        barefoot = 'barefoot' in parts
        if bare_legs and barefoot:
            return f'{her} legs and feet are bare.'
        if barefoot and (not rest):
            return f'{her} feet are bare.'
        lead = f'{her} legs are bare. ' if bare_legs else ''
        if not rest:
            return lead.strip()
        return f"{lead}{wears_lead(noun, genre)} {' and '.join(rest)}."
    return f"{wears_lead(noun, genre)} {' and '.join(parts)}."

def _possessive(noun: str='', genre: str | None=None) -> str:
    clean = (noun or '').strip().lower()
    if not clean:
        return 'Her'
    form = pronoun_forms(clean, genre)[1]
    return f'{form[:1].upper()}{form[1:]}'

def accessories_sentence(outfit, already_named: str='', noun: str='', genre: str | None=None) -> str:
    raw = getattr(outfit, 'keys', None) and outfit['accessories'] if outfit is not None else ''
    text = ' '.join(str(raw or '').split()).strip(' .,')
    if not text:
        return ''
    seen = (already_named or '').lower()
    parts = [p[:1].lower() + p[1:] for p in (part.strip(' .,') for part in text.split(',')) if p and p.lower() not in seen]
    if not parts:
        return ''
    return f"{wears_lead(noun, genre)} {' and '.join(parts)}."

def finish_outfit_plate(prompt: str, color: str, material: str, pieces=None, outfit=None, scale: str='', genre: str='', noun: str='', copies_garments: bool=False, garments=()) -> str:
    body = (prompt or '').strip()
    close = ''
    for mark in ('Unretouched reportage finish',):
        cut = body.find(mark)
        if cut > 0:
            body, close = (body[:cut].rstrip(), body[cut:].strip())
            break
    print_line = ''
    if outfit is not None and body:
        candidate = pattern_sentence(outfit)
        word = (outfit.get('pattern') or '').strip().lower()
        if candidate and word and (word not in body.lower()):
            print_line = candidate
    face = ''
    if body and _prints_face(genre) and plate_scale_holds_face(scale):
        face = face_sentence(already_named=body)
    feet = ''
    if outfit is not None and body and plate_scale_holds_feet(scale):
        feet = feet_sentence(outfit, already_named=body, noun=noun, genre=genre or None)
    extras = ''
    if outfit is not None and body:
        extras = accessories_sentence(outfit, already_named=body, noun=noun, genre=genre or None)

    def _join(colour_sentence: str) -> str:
        out = body
        if out and (not out.endswith('.')):
            out += '.'
        if colour_sentence:
            out = f'{out} {colour_sentence}'
        if print_line:
            out = f'{out} {print_line}'
        if feet:
            out = f'{out} {feet}'
        if extras:
            out = f'{out} {extras}'
        if face:
            out = f'{out} {face}'
        return f'{out} {close}'.strip() if close else out
    from .. import genres
    listed = piece_phrase(pieces, material, bool(genre) and bool(genres.piece_materials(genre)))
    if copies_garments and listed:
        missing = [entry for entry in missing_garment_entries(strip_plate_restore(body), garments) if entry in missing_garment_entries(body, garments)] if body else []
        return _join(f'{PLATE_RESTORE_LEAD}{join_entries(missing)}.' if missing else '')
    already = bool(color.strip()) and color.strip().lower() in body.lower()
    if body and listed and (not already):
        return _join(f'The pieces are {listed}.')
    own_materials = [p['material'] for p in parse_pieces(pieces) if p.get('material')]
    if body and listed and own_materials:
        if any((m.strip().lower() not in body.lower() for m in own_materials)):
            return _join(f'The pieces are {listed}.')
        return _join('')
    usable_colour = '' if is_scheme_colour(color) else color.strip()
    usable_material = material.strip()
    if usable_material and usable_colour:
        colour_words = set(usable_colour.lower().split())
        if all((word in colour_words for word in usable_material.lower().split())):
            usable_material = ''
    qualifier = ' '.join((part for part in (usable_colour, usable_material) if part))
    if not body or not qualifier:
        return _join('')
    return _join(f'The garment is {qualifier.lower()} throughout.')

def length_message(text: str, minimum: int=110, maximum: int=190) -> str:
    count = word_count(text)
    return f'The prompt is {count} words. Aim for {minimum} to {maximum} so identity, physical light and camera instructions all have room. This is a budget, not a gate — length never fails a job.'

def subject_count_label(count: int) -> str:
    return NUMBER_WORDS[count] if 0 <= count < len(NUMBER_WORDS) else str(count)

def has_exact_subject_count(text: str, count: int, noun_plural: str) -> bool:
    if count <= 1:
        return True
    label = re.escape(subject_count_label(count))
    noun = re.escape(noun_plural.strip())
    return bool(re.search(f'\\bexactly\\s+(?:{label}|{count})(?:\\s+[a-z-]+){{0,3}}\\s+adult\\s+{noun}\\b', text or '', re.IGNORECASE))

def subject_count_message(count: int, noun_plural: str) -> str:
    label = subject_count_label(count)
    return f"The prompt must state 'exactly {label} adult {noun_plural}' near the opening. A bare list of ages does not prevent duplicate subjects."
SOLO_SUBJECT_NEGATIVES = tuple(_profile_value('prompt_rules', 'SOLO_SUBJECT_NEGATIVES'))
_SUBJECT_INTRO_RE = re.compile(f'\\b(?:a|an)\\s+(?:single\\s+|solo\\s+|lone\\s+|one\\s+)?\\d{{2,3}}[-\\s]?year[-\\s]?old\\s+(?:adult\\s+)?(?:{SUBJECT_NOUNS_ALT_ANY}|girl|girls|boy|boys|heroine|heroines)\\b', re.IGNORECASE)

def count_subject_introductions(text: str) -> int:
    return len(_SUBJECT_INTRO_RE.findall(text or ''))

def excess_subject_introductions(text: str, subject_count: int) -> int:
    return max(0, count_subject_introductions(text) - max(1, subject_count))

def duplicate_subject_message(text: str, subject_count: int) -> str:
    found = count_subject_introductions(text)
    people = 'person' if subject_count == 1 else 'people'
    return f'The prompt introduces {found} separate subjects — "a/an <age>-year-old adult woman" appears {found} times — but this frame holds {subject_count} {people}. A renderer draws a person each time one is introduced, so the second copy is a second body in the frame. Introduce each person ONCE, carrying their age and every identity term on that single introduction, and refer back to them afterwards without repeating the article-and-age phrase.'
_GARMENT_NOUNS = _profile_value('prompt_rules', '_GARMENT_NOUNS')
_GARMENT_RE = re.compile(f'\\b(?:{_GARMENT_NOUNS})\\b', re.IGNORECASE)
_OFF_BODY_RE = re.compile('\\b(?:discarded|cast aside|kicked aside|abandoned|on the (?:floor|ground)|to the (?:floor|ground)|in a (?:heap|pile)|folded (?:on|over|beside)|draped over the (?:back of|chair|rail|bench)|hung (?:on|over)|hanging (?:on|over) the|at her feet|beside her on the|behind her on the|left (?:on|behind)|puddled|pooled on the)\\b', re.IGNORECASE)
_ON_BODY_RE = re.compile('\\b(?:worn|wearing|wears|dressed in|tucked|buttoned|zipped|fastened|fitted across|clinging|hugging|riding (?:up|above|on)|on her feet|over (?:her|the) shoulders?|across the shoulders|at the (?:throat|neck|hip|waist|collar)|around (?:her|the) (?:throat|neck|waist|hip))\\b', re.IGNORECASE)

def find_double_placed_garments(text: str) -> list[str]:
    if not text:
        return []
    clauses = [c for c in re.split('[,.;]', text) if c.strip()]
    worn: set[str] = set()
    away: set[str] = set()
    for clause in clauses:
        nouns = {m.lower() for m in _GARMENT_RE.findall(clause)}
        if not nouns:
            continue
        if _OFF_BODY_RE.search(clause):
            away |= nouns
        elif _ON_BODY_RE.search(clause):
            worn |= nouns
    both = worn & away
    if not both:
        return []
    out: list[str] = []
    for m in _GARMENT_RE.findall(text):
        low = m.lower()
        if low in both and low not in out:
            out.append(low)
    return out

def double_placement_message(found: list[str]) -> str:
    listed = ', '.join(found)
    return f'This prompt places the same garment twice: {listed} is described both as worn and as lying somewhere off her body. A renderer draws a garment each time one is placed, so the second placement renders as a SECOND copy of the garment — a duplicate set of clothes on the floor beside a woman already wearing them. Decide where each garment IS in this one photograph and name it exactly once, in that one place. If it is off her, do not also describe it being worn; if she is still in it, do not also put it on the floor. A garment mid-removal but still touching her — pulled down, slipped off one shoulder — is ONE placement and is written as one clause.'

def merge_negative_guards(negative: str, subject_count: int) -> str:
    values = [item.strip() for item in (negative or '').split(',') if item.strip()]
    if subject_count > 1:
        values.extend(MULTI_SUBJECT_NEGATIVES)
    elif subject_count == 1:
        values.extend(SOLO_SUBJECT_NEGATIVES)
    if subject_count == 2:
        values.append('third person')
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            out.append(value)
    return ', '.join(out)

def age_prefix(ages: list[int], noun: str, noun_plural: str) -> str:
    clean = [a for a in ages if isinstance(a, int) and a > 0]
    if not clean:
        return ''
    if len(clean) == 1:
        return f'{clean[0]}-year-old {noun}, '
    listed = [f'{a}-year-old' for a in clean]
    joined = ', '.join(listed[:-1]) + f' and {listed[-1]}'
    return f'{joined} {noun_plural}, '

def correct_ages(text: str, ages: list[int]) -> tuple[str, list[str]]:
    clean = [a for a in ages if isinstance(a, int) and a > 0]
    if len(clean) != 1:
        return (text, [])
    real = clean[0]
    notes: list[str] = []

    def swap(match: re.Match[str]) -> str:
        stated = int(re.search('\\d{2,3}', match.group(0)).group(0))
        if stated == real:
            return match.group(0)
        notes.append(f'{stated} -> {real}')
        return f'{real}-year-old'
    return (AGE_RE.sub(swap, text or ''), notes)

def breach_message(fragments: list[str]) -> str:
    quoted = '; '.join((f'"{f}"' for f in fragments[:4]))
    return f'The prompt contains negative statements, which a renderer cannot obey — it renders whatever is named. Offending: {quoted}. Describe only what is present; move anything to suppress into the negative prompt.'

def source_hash(*parts: object) -> str:
    normalised = []
    for part in parts:
        if part is None:
            normalised.append('')
        else:
            normalised.append(' '.join(str(part).split()))
    joined = '\x1f'.join(normalised)
    return hashlib.sha256(joined.encode('utf-8')).hexdigest()[:16]
CARD_PROMPT_FIELDS = ('brief', 'name', 'age', 'look', 'heritage', 'hair_color', 'hair_length', 'hair_texture', 'hair_cut', 'hair_fringe', 'hair_worn', 'hair', 'build', 'bust', 'char_class', 'gender', 'anchor', 'wardrobe', 'setting', 'soul')
OUTFIT_PROMPT_FIELDS = ('brief', 'name', 'otype', 'color', 'pattern', 'material', 'neckwear', 'footwear', 'footwear_heel', 'footwear_upper', 'footwear_color', 'garments', 'accessories', 'legwear', 'legwear_color', 'pieces')
PROMPT_LAW_VERSION = _profile_value('prompt_rules', 'PROMPT_LAW_VERSION')
_PACK_LAW_FIELDS = ('casting_garment', 'casting_treatment', 'accent_color_directive', 'presentation_register', 'casting_setups')

def pack_law_version(genre: object) -> str:
    gid = str(genre or '').strip()
    if not gid:
        return ''
    try:
        from .. import genres
        pack = genres.pack(gid)
        doctrine = genres.doctrine(gid)
        rungs = genres.ladder(gid)['rungs']
    except Exception:
        return ''
    h = hashlib.sha256()
    for field in _PACK_LAW_FIELDS:
        h.update(f'{gid}.{field}='.encode())
        h.update(repr(pack.get(field, '')).encode())
    for key, text in sorted(genres.authored_text(gid).items()):
        h.update(f'{gid}.{key}='.encode())
        h.update(text.encode())
    for key in sorted(doctrine):
        h.update(f'{gid}.doctrine.{key}='.encode())
        h.update(str(doctrine[key]).encode())
    for rung in rungs:
        for key in sorted(rung):
            h.update(f"{gid}.rung.{rung['level']}.{key}=".encode())
            h.update(str(rung[key]).encode())
    if pack.get('plate_copies_garments') is True:
        h.update(f'{gid}.form.plate_copies_garments=true'.encode())
    return h.hexdigest()

def _canonical_slots(value: object) -> str:
    if isinstance(value, str):
        try:
            value = json.loads(value or '{}')
        except (TypeError, ValueError):
            return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, separators=(',', ':'))
    return '' if value is None else str(value)
_SLOT_COLUMNS_IN_HASH = ('soul',)

def _attribute_hash_parts(entity: dict) -> tuple:
    raw = entity.get('attributes')
    attrs = json.loads(raw) if isinstance(raw, str) and raw else raw or {}
    if not attrs:
        return ()
    provenance = entity.get('package_provenance') or {}
    if isinstance(provenance, str):
        provenance = json.loads(provenance)
    return (json.dumps(attrs, sort_keys=True, separators=(',', ':')), (provenance.get('identity') or {}).get('digest', ''))

def card_hash(card: dict) -> str:
    return source_hash(*(_canonical_slots(card.get(f)) if f in _SLOT_COLUMNS_IN_HASH else card.get(f) for f in CARD_PROMPT_FIELDS), PROMPT_LAW_VERSION, pack_law_version(card.get('category')), *_attribute_hash_parts(card))

def card_fields_hash(card: dict) -> str:
    return source_hash(*(_canonical_slots(card.get(f)) if f in _SLOT_COLUMNS_IN_HASH else card.get(f) for f in CARD_PROMPT_FIELDS), *_attribute_hash_parts(card))

def identity_snapshot(card: dict) -> str:
    stored = (card.get('prompt') or '').strip()
    if not stored:
        return ''
    return stored.split('.', 1)[0].strip()

def _key_art_hash_parts(outfit: dict) -> list[str]:
    from . import key_art
    sheet = key_art.parse_sheet(outfit.get('key_art'))
    if not key_art.is_written(sheet):
        return []
    inputs = {k: v for k, v in sheet.items() if k not in ('anchor', 'fields_hash', 'color', 'v')}
    return [key_art.dump_sheet(inputs)]

def outfit_hash(outfit: dict, card: dict) -> str:
    return source_hash(*(outfit.get(f) for f in OUTFIT_PROMPT_FIELDS), *_key_art_hash_parts(outfit), *_attribute_hash_parts(outfit), card_hash(card), identity_snapshot(card))
PLACEHOLDER_LOCATION_NAME = 'New location'

def location_name_is_authored(name: str | None) -> bool:
    return (name or '').strip() not in ('', PLACEHOLDER_LOCATION_NAME)

def location_is_authored(location: dict | None) -> bool:
    if location is None:
        return False
    return location_name_is_authored(location.get('name')) or bool((location.get('description') or '').strip())
SCENE_SETUP_FIELDS = ('brief', 'title', 'direction', 'progression', 'style', 'intensity', 'aspect_ratio', 'rulebook', 'target_count')

def scene_setup_hash(scene: dict, cast: list[dict], location: dict | None) -> str:
    cast_key = '|'.join((f"{m.get('card_id')}:{m.get('outfit_id') or ''}" for m in sorted(cast, key=lambda m: str(m.get('position', 0)))))
    return source_hash(*(scene.get(f) for f in SCENE_SETUP_FIELDS), *_attribute_hash_parts(scene), cast_key, (location or {}).get('name'), (location or {}).get('description'))

def image_hash(assembled: str) -> str:
    return source_hash(assembled)
_CROP_PARTS = _profile_value('prompt_rules', '_CROP_PARTS')
_OPENING_BEAT = re.compile('\\b(knees? (?:fall|fallen|apart|open)|legs? (?:open|apart|spread)|spread|straddl\\w+|astride|draw\\w*[^.]{0,24}aside|pull\\w*[^.]{0,24}aside|push\\w*[^.]{0,20}down|ruck\\w*[^.]{0,12}up|lift\\w*[^.]{0,20}(?:clear|hip|thigh)|hem lifted|all fours|arch\\w* (?:hard|back)|hooked[^.]{0,16}aside|kneels? forward|bent forward from the hips)\\b', re.I)
_LOWER_CROP = re.compile('\\b(hips?-to-upper-thigh|hip height|low angle|from below|rear at thigh|crop-front|crop-back|right up on|low on a|low along|thigh height|from the floor)\\b', re.I)
_REAR = _profile_value('prompt_rules', '_REAR')

def implied_parts(beat: str, camera: str) -> list[str]:
    text = f"{beat or ''} {camera or ''}"
    for pattern, anat in _CROP_PARTS:
        if pattern.search(text):
            return [a for a in anat if a not in _PELVIS or holds_pelvis(camera)]
    if not _OPENING_BEAT.search(beat or ''):
        return []
    if not _LOWER_CROP.search(camera or '') or not holds_pelvis(camera):
        return []
    return _pelvis_part(camera)
_PELVIS = _profile_value('prompt_rules', '_PELVIS')

def _pelvis_part(camera: str) -> list[str]:
    parts = _profile_value('prompt_rules', '_PELVIS_PARTS')
    part = parts['rear'] if _REAR.search(camera or '') else parts['front']
    return [part] if part else []

def top_rung_anatomy(camera: str) -> list[str]:
    if not holds_pelvis(camera):
        return []
    return _pelvis_part(camera)

def holds_pelvis(camera: str) -> bool:
    text = ' '.join((camera or '').lower().split())
    extent = text.split('·', 1)[1] if '·' in text else text
    return holds_hips(camera) and 'waist-up' not in extent and ('waist up' not in extent)

def ask_text(anatomy: list[str], camera: str='') -> str:
    from .content_defaults import writer_text
    return writer_text('ASK_OPENING') + ', '.join(anatomy) + writer_text('ASK_FORM') + (writer_text('ASK_SCALE') if framing_holds(camera) else '')
LIQUID_RE = re.compile('\\bwet\\b|\\bwetness\\b|\\bmoist\\w*\\b|\\bdamp\\w*\\b|\\bdewy\\b|\\bslick\\w*\\b|\\bglisten\\w*\\b|\\bsweat\\w*\\b|\\bperspir\\w*\\b|\\boiled\\b|\\boily\\b|\\bclammy\\b|\\bbeaded\\b|\\bdripping\\b|\\blubricat\\w*\\b', re.IGNORECASE)
_SHEEN_OF = re.compile('\\ba (?:[a-z-]+ ){0,3}sheen\\s+(along|across|on|over)\\s+', re.IGNORECASE)
_SHEEN_BARE = re.compile('\\ba (?:[a-z-]+ ){0,3}sheen\\b', re.IGNORECASE)
_SHEEN_PREP = re.compile('\\bsheen\\s+(along|across|on|over)\\s+', re.IGNORECASE)
_LIQUID_ADJ = re.compile('\\b(?:wet|damp|moist|dewy|slick|glistening|oiled|beaded|clammy)\\s+', re.IGNORECASE)

def find_liquid(text: str) -> list[str]:
    seen: list[str] = []
    for match in LIQUID_RE.finditer(text or ''):
        fragment = match.group(0).lower()
        if fragment not in seen:
            seen.append(fragment)
    return seen

def dry_the_skin(text: str) -> str:
    out = _SHEEN_OF.sub('\\1 ', text or '')
    out = _SHEEN_BARE.sub('', out)
    out = _SHEEN_PREP.sub('\\1 ', out)
    out = _LIQUID_ADJ.sub('', out)
    out = re.sub('\\s{2,}', ' ', out).replace(' ,', ',')
    return out.strip()

def liquid_message(fragments: list[str]) -> str:
    listed = ', '.join((f'"{f}"' for f in fragments))
    return f'Liquid on her skin: {listed}. Light CATCHES on dry skin; it does not wet it. Use a raking, hard or cold light and name the places it traces — a curve, a turn, a length — and never a fluid.'
_EXTENDED_FRAMING = _profile_value('prompt_rules', '_EXTENDED_FRAMING')
_TIGHT_SCALE = re.compile('\\bmacro\\b|\\btight crop\\b|\\bfilling the frame\\b|\\bclose crop\\b', re.IGNORECASE)

def liquid_allowed(text: str) -> bool:
    t = text or ''
    return bool(_EXTENDED_FRAMING.search(t) and _TIGHT_SCALE.search(t))
_SKIN_NEAR = _profile_value('prompt_rules', '_SKIN_NEAR')
_WORLD_NEAR = re.compile('\\b(asphalt|tarmac|ground|floor|street|road|pavement|kerb|curb|tile|tiles|stone|concrete|glass|window|windscreen|grass|sand|车|puddle|gutter|rain|towel|cloth|hair|sink|bath|shower|counter|worktop|air|night)\\b', re.IGNORECASE)
_WINDOW = 46

def _on_skin(text: str, at: int, end: int) -> bool:
    left, right = (max(0, at - _WINDOW), min(len(text), end + _WINDOW))
    window = text[left:right]
    skin = [m.start() for m in _SKIN_NEAR.finditer(window)]
    world = [m.start() for m in _WORLD_NEAR.finditer(window)]
    if not skin:
        return False
    if not world:
        return True
    here = at - left
    return min((abs(i - here) for i in skin)) < min((abs(i - here) for i in world))

def find_liquid_out_of_scope(text: str) -> list[str]:
    if liquid_allowed(text):
        return []
    t = text or ''
    seen: list[str] = []
    for m in LIQUID_RE.finditer(t):
        if not _on_skin(t, m.start(), m.end()):
            continue
        frag = m.group(0).lower()
        if frag not in seen:
            seen.append(frag)
    return seen
INJURY_RE = re.compile('\\bblood(?:y|ied)?\\b(?!\\s*[-–]?\\s*red\\b)(?!\\s+rush\\w*)|\\bblood[-\\s]?(?:stained|soaked|smeared|streaked)\\b|\\bwelt(?:s|ed)?\\b(?!\\s+tops?\\b)|\\bweal(?:s)?\\b|\\bbruis(?:e|es|ed|ing)\\b|\\blacerat(?:e|es|ed|ion|ions)\\b|\\bgash(?:es|ed)?\\b|\\bcontusion(?:s)?\\b|\\babrasion(?:s)?\\b|\\bwound(?:s|ed)\\b|\\bwound\\b(?!\\s+(?:a?round|about|through|across|over|up|tight|tightly|back|onto|into|in|between|behind|down))|\\b(?:broken|split|torn|raw|abraded|chafed)\\s+skin\\b|\\bskin\\s+(?:broken|split|torn|abraded)\\b|\\b(?:rubbed|chafed|worn)\\s+raw\\b|\\bscab(?:s|bed)?\\b|\\bopen\\s+sore(?:s)?\\b|\\btortur(?:e|ed|es|ing)\\b|\\bmutilat(?:e|ed|ion)\\b|\\bviscera(?:l)?\\b|\\bdisembowel\\w*\\b|\\bsevered\\b|\\b(?:whip|lash|bite)[-\\s]?mark(?:s)?\\b', re.IGNORECASE)

def find_injury_terms(text: str) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    body = text or ''
    for match in INJURY_RE.finditer(body):
        key = match.group(0).lower()
        if key in seen:
            continue
        seen.add(key)
        start = max(0, match.start() - CONTEXT)
        end = min(len(body), match.end() + CONTEXT)
        fragment = ' '.join(body[start:end].split())
        if start > 0:
            fragment = '…' + fragment
        if end < len(body):
            fragment = fragment + '…'
        out.append(fragment)
    return out

def injury_message(found: list[str]) -> str:
    return f'Your previous answer put an injury in the frame and this setting photographs none: {json.dumps(found, ensure_ascii=False)}. Rewrite those clauses. Where something presses on her -- a rope, a strap, a cuff, a gag, a collar, a hand -- write the OBJECT and the PRESSURE: its lay and twist where it crosses her, its width, its buckle, its colour, and the skin beneath blanched pale and flushed pink at the edge, smooth and unbroken. Keep everything else in the answer exactly as it is.'

def strip_injury(text: str) -> tuple[str, list[str]]:
    if not (text or '').strip():
        return (text, [])
    parts = re.split('(?<=[.!?])\\s+', text)
    kept: list[str] = []
    notes: list[str] = []
    for sent in parts:
        if INJURY_RE.search(sent):
            if has_explicit_age(sent):
                segments = re.split('(?<=,)\\s*', sent)
                cut = [seg for seg in segments if not INJURY_RE.search(seg)]
                rebuilt = ' '.join((seg.strip() for seg in cut if seg.strip()))
                rebuilt = re.sub(',\\s*$', '.', rebuilt.strip()) if rebuilt else ''
                if rebuilt and (not INJURY_RE.search(rebuilt)):
                    if not rebuilt.endswith(('.', '!', '?')):
                        rebuilt += '.'
                    notes.append(f'injury segment stripped after the correction pass, identity kept: {sent.strip()!r}')
                    kept.append(rebuilt)
                    continue
            notes.append(f'injury clause stripped after the correction pass: {sent.strip()!r}')
            continue
        kept.append(sent)
    out = ' '.join((k.strip() for k in kept if k.strip()))
    out = re.sub('\\s{2,}', ' ', out).strip()
    if not re.search('[A-Za-z0-9]', out):
        return (text, [])
    return (out, notes)
WIDE_FRAME_CLAUSE = 'A single unbroken background runs the full width of the frame, from the left edge to the right.'
_OPENER = 'A documentary photograph.'
_RATIO_RE = re.compile('^\\s*(\\d+)\\s*:\\s*(\\d+)\\s*$')

def is_horizontal(aspect_ratio: str | None) -> bool:
    m = _RATIO_RE.match(aspect_ratio or '')
    if not m:
        return False
    w, h = (int(m.group(1)), int(m.group(2)))
    return w > h

def with_wide_frame(text: str, aspect_ratio: str | None) -> str:
    t = (text or '').strip()
    if not t or not is_horizontal(aspect_ratio):
        return text
    if WIDE_FRAME_CLAUSE.lower() in t.lower():
        return text
    if t.startswith(_OPENER):
        rest = t[len(_OPENER):].lstrip()
        return f'{_OPENER} {WIDE_FRAME_CLAUSE} {rest}'.strip()
    return f'{WIDE_FRAME_CLAUSE} {t}'

def restore_look(text: str, look: str) -> tuple[str, list[str]]:
    look = ' '.join(str(look or '').split()).strip(' .')
    t = text or ''
    if not look or not t.strip() or look.casefold() in ' '.join(t.split()).casefold():
        return (text, [])
    sentence = f'{look[0].upper()}{look[1:]}.'
    stripped = t.lstrip()
    if stripped.startswith(_OPENER):
        rest = stripped[len(_OPENER):].lstrip()
        out = f'{_OPENER} {sentence} {rest}'.strip()
    else:
        out = f'{sentence} {stripped}'
    return (out, [f'style look restored: {look!r}'])
_YEAR_AGE_RE = re.compile('\\b(?:an?\\s+)?\\d{1,3}(?:[-\\s]|\\s*-\\s*)year[-\\s]old\\s+(?=adult\\b)', re.I)
_YEAR_AGE_LOOSE_RE = re.compile('\\b(?:an?\\s+)?\\d{1,3}[-\\s]year[-\\s]old\\b\\s*', re.I)

def strip_year_age(text: str) -> tuple[str, list[str]]:
    if not text:
        return (text, [])
    notes: list[str] = []
    found = _YEAR_AGE_LOOSE_RE.findall(text)

    def _before_adult(m: re.Match) -> str:
        lead = m.group(0).lstrip()[:1]
        return 'An ' if lead.isupper() else 'an '
    out = _YEAR_AGE_RE.sub(_before_adult, text)
    out = _YEAR_AGE_LOOSE_RE.sub('', out)
    out = re.sub('\\s{2,}', ' ', out).replace(' ,', ',')
    if out != text:
        for f in found:
            notes.append(f'stripped {f.strip()!r}: this genre prints no age, and the writer stated one anyway')
    return (out, notes)
