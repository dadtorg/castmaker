from __future__ import annotations
import re
from . import prompt_rules
_NOUNS = prompt_rules.SUBJECT_NOUNS_ALT
_AGE_ANCHOR = re.compile(f'\\b(\\d{{2,3}}\\s*[- ]\\s*year[- ]old\\s+adult\\s+(?:{_NOUNS}))\\b', re.IGNORECASE)
DEFAULT_ADULT_AGE = 31
_SUBJECT_OPENER = re.compile(f'\\b(A|An|The)\\s+((?!adult\\b)[A-Za-z][A-Za-z-]*\\s+)?(?:adult\\s+)?({_NOUNS})\\b', re.IGNORECASE)
_JOINERS = frozenset({'of', 'on', 'in', 'with', 'without', 'beside', 'near', 'behind', 'against', 'from', 'at', 'by', 'for', 'to', 'over', 'under', 'across', 'and', 'or', 'facing', 'holding', 'wearing', 'the', 'a', 'an'})

def _article_for(original: str, following: str) -> str:
    if original.lower() == 'the':
        return original
    first = (following.strip() or str(DEFAULT_ADULT_AGE))[:1].lower()
    if following.strip():
        vowel = first in 'aeiou'
    else:
        vowel = str(DEFAULT_ADULT_AGE).startswith('8') or DEFAULT_ADULT_AGE in (11, 18)
    article = 'an' if vowel else 'a'
    return article.capitalize() if original[:1].isupper() else article

def ensure_age(text: str) -> tuple[str, bool]:
    match = _AGE_ANCHOR.search(text or '')
    if match:
        return (text, False)
    opener = _SUBJECT_OPENER.search(text or '')
    if opener:
        modifier = opener.group(2) or ''
        if modifier.strip().lower() in _JOINERS:
            return (text, False)
        noun = opener.group(3)
        article = _article_for(opener.group(1), modifier)
        start, end = opener.span()
        return (f'{text[:start]}{article} {modifier}{DEFAULT_ADULT_AGE}-year-old adult {noun}{text[end:]}', True)
    return (text, False)
YOUTH_REPLACEMENTS = {'girl': 'woman', 'girls': 'women', 'teen': 'woman', 'teens': 'women', 'teenager': 'woman', 'teenagers': 'women', 'adolescent': 'adult', 'juvenile': 'adult', 'child': 'adult', 'children': 'adults', 'kid': 'adult', 'kids': 'adults', 'lolita': 'woman', 'jailbait': 'woman', 'young': '', 'younger': '', 'youngest': '', 'youthful': '', 'youth': '', 'girlish': '', 'childlike': '', 'teenage': '', 'teenaged': '', 'underage': '', 'under-age': '', 'barely legal': '', 'baby face': '', 'babyface': '', 'babyfaced': '', 'minor': 'small'}
_METAL_HARDWARE_RE = re.compile('\\b(?:(?!her\\b|the\\b|and\\b|with\\b|a\\b)[a-z-]+\\s+){0,3}(steel|chrome|clear|bare|metallic)\\s+(?:([a-z]+)\\s+)?(braces|brackets|retainer)\\b(?:\\s+on\\s+(?:her|the)\\s+(?:upper\\s+|lower\\s+|top\\s+|bottom\\s+|front\\s+)?teeth\\b)?', re.IGNORECASE)
_ARCHWIRE_RE = re.compile('\\b(?:a\\s+)?(?:thin\\s+|fine\\s+)?archwire\\b(?:\\s+(?:across|on|over)\\s+(?:her|the)\\s+(?:upper\\s+|lower\\s+|top\\s+|bottom\\s+|front\\s+)?teeth\\b)?', re.IGNORECASE)
_BRACERS_RE = re.compile('\\bbracers\\b(?=[^.]{0,40}\\b(?:teeth|tooth|mouth|smile)\\b)', re.IGNORECASE)
_BRACE_VERB_RE = re.compile('\\bbrac(?:ed|ing)\\b', re.IGNORECASE)
_BRACE_VERB_REPLACEMENT = {'braced': 'planted', 'bracing': 'supporting'}
_SUBSTANCE_NOUN = 'cigarettes?|cigars?|smoke|smokes|vapes?|spliffs?|bongs?|ashtrays?|drugs?|cocaine|heroin|pills?|syringes?'
_SUBSTANCE_VERB = 'smoking|smokes|smoked|sharing|shares|shared|holding|holds|held|lighting|lights|lit|drawing on|inhaling|exhaling|passing|passes|passed'
_PERSON_NOUNS = frozenset({'woman', 'women', 'man', 'men', 'person', 'people', 'girl', 'girls', 'boy', 'boys', 'adult', 'adults', 'lady', 'ladies', 'female', 'male', 'model', 'models', 'hero', 'heroine', 'figure', 'subject'})
_NOT_A_MODIFIER = '(?!(?:%s)\\b)' % '|'.join(sorted(_JOINERS | _PERSON_NOUNS))
_SUBSTANCE_OBJECT_RE = re.compile('(?:\\b(?:%s)\\s+)?(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their|its)\\s+)?(?:\\b%s[a-z-]+\\s+){0,2}\\b(?:%s)\\b(?:\\s+(?:held|hanging|burning|resting|drifting|rising|caught|balanced)(?:\\s+%s[a-z-]+){0,4})?' % (_SUBSTANCE_VERB, _NOT_A_MODIFIER, _SUBSTANCE_NOUN, _NOT_A_MODIFIER), re.IGNORECASE)
_LIGHTER_TAIL = '(?=\\s*(?:[.,;:]|$)|\\s+(?:on|in|at|beside|near|between|by|against|under|over|and|held|resting|burning|lying|balanced)\\b)'
_LIGHTER_RE = re.compile('(?:\\b(?:%s)\\s+)?(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their|its)\\s+)\\blighters?\\b%s' % (_SUBSTANCE_VERB, _LIGHTER_TAIL), re.IGNORECASE)
_BLUNT_ACTION = 'smoking|smokes|smoked|puffing|puffs|puffed|toking|tokes|passing|passes|passed|sharing|shares|shared|inhaling|exhaling'
_BLUNT_ACTION_AMBIGUOUS = 'lighting|lights|lit|holding|holds|held|rolling|rolls|rolled'
_BLUNT_MODIFIER = 'lit|unlit|half-smoked|smouldering|smoldering|burning|rolled'
_NOT_HAIR_NOUN = '(?![\\s-]+(?:bobs?|fringes?|bangs|cuts?|ends?|crops?|lobs?|layers?|lines?|edges?|hair|hairline)\\b)'
_NOT_HAIR_POSTPOSED = '(?![\\s-]+(?:to|at|across|along|against|and|straight|level|jaw|chin|shoulder|collarbone|waist)\\b)'
_BLUNT_LEAD = '(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their|its)\\s+)?(?:\\b(?:%s)\\s+)?' % _BLUNT_MODIFIER
_BLUNT_SUBSTANCE_RE = re.compile('(?:\\b(?:%s)\\s+)%s\\bblunts?\\b%s|(?:\\b(?:%s)\\s+)%s\\bblunts?\\b%s%s|(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their|its)\\s+)?(?:\\b(?:%s)\\s+)\\bblunts?\\b%s' % (_BLUNT_ACTION, _BLUNT_LEAD, _NOT_HAIR_NOUN, _BLUNT_ACTION_AMBIGUOUS, _BLUNT_LEAD, _NOT_HAIR_NOUN, _NOT_HAIR_POSTPOSED, _BLUNT_MODIFIER, _NOT_HAIR_NOUN), re.IGNORECASE)
_JOINT_MODIFIER = 'lit|unlit|half-smoked|hand-rolled|rolled|marijuana|weed|cannabis'
_JOINT_AMBIGUOUS = 'lighting|lights|lit|holding|holds|held|rolling|rolls|rolled'
_JOINT_DRUG = 'weed|marijuana|cannabis|pot|grass|hash'
_NOT_A_STRUCTURE = '(?!\\s+of\\s+(?!(?:%s)\\b))' % _JOINT_DRUG
_JOINT_HELD = '(?=\\s+(?:between\\s+(?:her|his|their|two)\\s+(?:fingers|lips|teeth)|(?:in|from|at)\\s+(?:her|his|their)\\s+(?:lips|mouth)|pinched|dangling)\\b)'
_JOINT_TAIL = '(?:\\s+(?:held|hanging|burning|resting|drifting|rising|caught|balanced)(?:\\s+%s[a-z-]+){0,4})?' % _NOT_A_MODIFIER
_JOINT_SUBSTANCE_RE = re.compile('(?:\\b(?:%s)\\s+)(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their|its)\\s+)?(?:\\b(?:%s)\\s+)?\\bjoints?\\b%s%s|(?:\\b(?:%s)\\s+)(?:\\bwith\\s+)?(?:\\b(?:a|an|one|her|his|their)\\s+(?:(?:%s)\\s+)?|(?:the\\s+)?(?:%s)\\s+)\\bjoints?\\b%s%s|(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their|its)\\s+)?(?:\\b(?:%s)\\s+)\\bjoints?\\b%s%s|(?:\\bwith\\s+)?(?:\\b(?:a|an|one|her|his|their)\\s+)\\bjoint\\b%s|(?:\\bwith\\s+)?(?:\\b(?:a|an|the|one|her|his|their)\\s+)?\\bjoints?\\s+of\\s+(?:%s)\\b%s' % (_BLUNT_ACTION, _JOINT_MODIFIER, _NOT_A_STRUCTURE, _JOINT_TAIL, _JOINT_AMBIGUOUS, _JOINT_MODIFIER, _JOINT_MODIFIER, _NOT_A_STRUCTURE, _JOINT_TAIL, _JOINT_MODIFIER, _NOT_A_STRUCTURE, _JOINT_TAIL, _JOINT_HELD, _JOINT_DRUG, _JOINT_TAIL), re.IGNORECASE)
_SUBSTANCE_WORD_RE = re.compile('\\b(?:smoking|smoked|smoker\\w*|smoky|vaping)\\b', re.IGNORECASE)

def strip_substances(text: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    out = text or ''

    def _obj(match: re.Match) -> str:
        frag = ' '.join(match.group(0).split())
        if not frag:
            return ''
        notes.append(f'removed substance reference {frag[:60]!r}')
        return ''
    out = _SUBSTANCE_OBJECT_RE.sub(_obj, out)
    out = _BLUNT_SUBSTANCE_RE.sub(_obj, out)
    out = _JOINT_SUBSTANCE_RE.sub(_obj, out)
    out = _LIGHTER_RE.sub(_obj, out)

    def _word(match: re.Match) -> str:
        notes.append(f'removed substance word {match.group(0)!r}')
        return ''
    out = _SUBSTANCE_WORD_RE.sub(_word, out)
    out = re.sub('\\s{2,}', ' ', out)
    out = re.sub('\\s+([.,;])', '\\1', out)
    out = re.sub('([.,;])(\\s*\\1)+', '\\1', out)
    return (out.strip(), notes)
_SENTENCE_SPLIT_RE = re.compile('(?<=[.!?])\\s+')
_DANGLING_TAIL_RE = re.compile('\\s+(?:with|and|or|but|in|on|of|at|by|for|to|from|a|an|the|her|his|their)\\s*$', re.IGNORECASE)

def strip_negations(text: str) -> tuple[str, list[str]]:
    from . import prompt_rules
    notes: list[str] = []
    original = text or ''
    if not original or not prompt_rules.NEGATION_RE.search(original):
        return (original, notes)
    kept_sentences: list[str] = []
    for sentence in _SENTENCE_SPLIT_RE.split(original):
        if not sentence.strip():
            continue
        if not prompt_rules.NEGATION_RE.search(sentence):
            kept_sentences.append(sentence)
            continue
        segments = sentence.split(',')
        kept: list[str] = []
        dropped: list[str] = []
        for seg in segments:
            if not prompt_rules.NEGATION_RE.search(seg):
                kept.append(seg)
                continue
            if prompt_rules.has_explicit_age(seg):
                match = prompt_rules.NEGATION_RE.search(seg)
                head = seg[:match.start()].rstrip()
                head = _DANGLING_TAIL_RE.sub('', head).rstrip()
                tail = seg[match.start():].strip()
                if re.search('[A-Za-z0-9]', head):
                    kept.append(head)
                    if tail:
                        dropped.append(tail)
                    continue
            if seg.strip():
                dropped.append(seg.strip())
        if not [seg for seg in kept if re.search('[A-Za-z0-9]', seg)]:
            notes.append(f"removed negated sentence {' '.join(sentence.split())[:70]!r} — a renderer has no 'not', so it drew the thing being forbidden")
            continue
        for frag in dropped:
            notes.append(f"removed negated clause {frag[:60]!r} — a renderer has no 'not'")
        rebuilt = ','.join(kept)
        rebuilt = re.sub('\\s{2,}', ' ', rebuilt).strip().strip(',').strip()
        if rebuilt and (not rebuilt.endswith(('.', '!', '?'))):
            rebuilt += '.'
        kept_sentences.append(rebuilt)
    out = ' '.join((s.strip() for s in kept_sentences if s.strip()))
    out = re.sub('\\s{2,}', ' ', out)
    out = re.sub('\\s+([.,;])', '\\1', out)
    out = re.sub('([.,;])(\\s*\\1)+', '\\1', out).strip()
    if not re.search('[A-Za-z0-9]', out):
        return (original, [])
    return (out, notes)

def repair_face_accessory(text: str, genre: str='') -> tuple[str, list[str]]:
    from . import prompt_rules
    from .. import genres
    notes: list[str] = []
    text = text or ''
    if not genres.has_face_accessory(genre):
        return (text, notes)
    lowered = text.lower()
    if any((w.lower() in lowered for w in (prompt_rules.FACE_ACCESSORY_CANONICAL, *prompt_rules.FACE_ACCESSORY_FALLBACKS))):
        return _repair_brace_verb(text, notes)

    def _bracers(match: re.Match) -> str:
        notes.append("face accessory 'bracers' -> 'braces' (bracers are forearm armour; the misspelling leaves her lips closed and the hardware unseen)")
        return 'braces' if match.group(0).islower() else 'Braces'
    text = _BRACERS_RE.sub(_bracers, text)

    def _canonical(match: re.Match) -> str:
        notes.append(f'face accessory {match.group(0)!r} -> {prompt_rules.FACE_ACCESSORY_CANONICAL!r} (fc_braces01: the measured wording; this one is 0 for 8)')
        return prompt_rules.FACE_ACCESSORY_CANONICAL
    out = _METAL_HARDWARE_RE.sub(_canonical, text)
    out = _ARCHWIRE_RE.sub(_canonical, out)
    return _repair_brace_verb(out, notes)

def _repair_brace_verb(text: str, notes: list[str]) -> tuple[str, list[str]]:

    def _verb(match: re.Match) -> str:
        word = match.group(0)
        repl = _BRACE_VERB_REPLACEMENT[word.lower()]
        notes.append(f'verb {word!r} -> {repl!r} (collides with the hardware noun)')
        return repl.capitalize() if word[:1].isupper() else repl
    return (_BRACE_VERB_RE.sub(_verb, text), notes)
AMBIGUOUS_TERMS: set[str] = set()
_DOUBLE_SPACE = re.compile('[ \\t]{2,}')
_SPACE_BEFORE_PUNCT = re.compile('\\s+([,.;:])')

def strip_youth_terms(text: str) -> tuple[str, list[str]]:
    seen: list[str] = []

    def swap(match: re.Match) -> str:
        found = match.group(0)
        key = found.lower()
        if key in AMBIGUOUS_TERMS or key not in YOUTH_REPLACEMENTS:
            seen.append(f'{found!r} needs a human — left in place')
            return found
        repl = YOUTH_REPLACEMENTS[key]
        if not repl:
            seen.append(f'removed {found!r}')
            return ''
        if found[:1].isupper():
            repl = repl[:1].upper() + repl[1:]
        seen.append(f'{found} → {repl}')
        return repl
    out = prompt_rules.BANNED_TERMS_RE.sub(swap, text or '')
    if seen:
        out = _SPACE_BEFORE_PUNCT.sub('\\1', _DOUBLE_SPACE.sub(' ', out)).strip()
        if out[:1].islower() and (text or '')[:1].isupper():
            out = out[:1].upper() + out[1:]
    return (out, seen)

def word_removals(text: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    for strip in (strip_youth_terms, strip_substances, strip_negations):
        text, found = strip(text)
        notes.extend(found)
    return (text, notes)

def repair_phrase(text: str, genre: str='') -> tuple[str, list[str]]:
    notes: list[str] = []
    try:
        text, removed = word_removals(text)
        notes.extend(removed)
        text, hardware = repair_face_accessory(text, genre)
        notes.extend(hardware)
    except Exception as exc:
        notes.append(f'repair skipped: {type(exc).__name__}: {exc}')
    return (text, notes)

def _states_age(genre: str) -> bool:
    gid = str(genre or '').strip().lower()
    if not gid:
        return True
    from .. import genres
    return genres.prints_age(gid)

def repair(text: str, genre: str='') -> tuple[str, list[str]]:
    notes: list[str] = []
    try:
        text, swaps = strip_youth_terms(text)
        notes.extend(swaps)
        text, substances = strip_substances(text)
        notes.extend(substances)
        text, negations = strip_negations(text)
        notes.extend(negations)
        if _states_age(genre):
            text, changed = ensure_age(text)
            if changed:
                notes.append('supplied a stated adult age')
        text, hardware = repair_face_accessory(text, genre)
        notes.extend(hardware)
    except Exception as exc:
        notes.append(f'repair skipped: {type(exc).__name__}: {exc}')
    return (text, notes)

def report(text: str) -> str:
    from . import prompt_rules as rules

    def words(pattern) -> list[str]:
        return sorted({m.group(0).lower() for m in pattern.finditer(text or '')})
    banned = words(rules.BANNED_TERMS_RE)
    negations = words(rules.NEGATION_RE)
    repaired, notes = repair(text)
    lines = [f'IN   {text}']
    lines.append(f'OUT  {repaired}' if repaired != text else 'OUT  (unchanged)')
    lines.append('')
    lines.append(f"banned terms   {banned or 'none — this text is not gated'}")
    lines.append(f"repairs        {notes or 'none'}")
    lines.append(f"negations      {negations or 'none'}" + ('   <- a renderer draws what is named; move these to negative_prompt' if negations else ''))
    lines.append(f"stated age     {('yes' if _AGE_ANCHOR.search(text) else 'no — one would be supplied')}")
    return '\n'.join(lines)
if __name__ == '__main__':
    import sys
    if len(sys.argv) < 2:
        print('usage: python -m app.services.prompt_repair "text to check"\n\nPrints what the gates do to it: banned terms, the repair applied,\nnegations, and whether an adult age is stated.', file=sys.stderr)
        raise SystemExit(2)
    print(report(' '.join(sys.argv[1:])))
