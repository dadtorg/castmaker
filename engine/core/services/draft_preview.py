from __future__ import annotations
import math
import re
from .. import genres
from ..pack_contracts import UnsupportedCapability
from . import prompt_rules

def _words(value: str) -> list[str]:
    return value.strip().split()

def _clip(value: str, limit: int) -> str:
    return ' '.join(_words(re.sub('[.;]+$', '', value))[:limit])

def _clean(value: str) -> str:
    return re.sub('\\s*,\\s*', ', ', re.sub('\\s+', ' ', value)).strip()

def _join(values, sep=', '):
    return sep.join((str(v) for v in values if v))

def _number(value: int, config: dict) -> str:
    words = config['number_words']
    return words[value] if 0 <= value < len(words) else str(value)

def audit_prompt(prompt: str, ages: list[int], config: dict) -> list[dict]:
    audit = config['audit']
    detail = audit['details']
    count = len(_words(prompt))
    forbidden = [word for word in config['forbidden_positive'] if re.search(f'\\b{re.escape(word)}\\b', prompt, re.I)]
    missing = [age for age in ages if not re.search(audit['age_pattern'].format(age=age), prompt)]
    expected = _number(len(ages), config)
    exact = len(ages) <= 1 or bool(re.search(audit['count_pattern'].format(word=expected, number=len(ages)), prompt, re.I))
    camera = any((re.search(pattern, prompt, re.I) for pattern in audit['camera_patterns']))
    values = [('length', audit['minimum_words'] <= count <= audit['maximum_words'], detail['length'].format(count=count)), ('register', prompt.lower().startswith(audit['register_prefix']), detail['register']), ('ages', not missing, detail['ages_missing'].format(values=_join(missing)) if missing else detail['ages_all']), ('adult', bool(re.search(audit['adult_pattern'], prompt, re.I)), detail['adult']), ('subject_count', exact, detail['count_ok' if exact else 'count_missing'].format(count=expected) if len(ages) > 1 else detail['count_solo']), ('affirmative', not forbidden, detail['affirmative_missing'].format(values=_join(forbidden)) if forbidden else detail['affirmative_ok']), ('light', bool(re.search(audit['light_pattern'], prompt, re.I)), detail['light']), ('camera', bool(camera), detail['camera'])]
    return [{'id': key, 'label': audit['labels'][key], 'ok': bool(ok), 'detail': message} for key, ok, message in values]

def _identity(subject: dict, compact: bool, config: dict) -> str:
    card, text = (subject['card'], config['templates'])
    heritage = _join([card.get('look'), card.get('heritage')], ' and ')
    hair = _join([card.get(k) for k in ('hair_color', 'hair_length', 'hair_cut', 'hair')], ' ')
    parts = [text['heritage'].format(value=heritage) if heritage else '', text['hair'].format(value=hair) if hair else '', text['build'].format(value=card['build']) if card.get('build') else text['default_build'], card.get('anchor')]
    return _clip(_join(parts), 12 if compact else 18)

def _piece_phrase(outfit: dict, config: dict) -> str:
    cloth = (outfit.get('material') or '').strip().lower()
    schemes = config['scheme_colours']
    phrases = []
    for piece in outfit.get('pieces') or []:
        if not piece.get('garment', '').strip():
            continue
        color = piece.get('color', '').strip().lower()
        fabric = prompt_rules.piece_fabric(piece['garment'], piece.get('material', ''), cloth)
        words = _join(['' if color in schemes else color, fabric, piece['garment'].strip().lower()], ' ')
        phrases.append(f"{('an' if words[:1] in 'aeiou' else 'a')} {words}")
    if len(phrases) <= 1:
        return phrases[0] if phrases else ''
    return f"{', '.join(phrases[:-1])} and {phrases[-1]}"

def _wardrobe(subject: dict, stage: int, compact: bool, config: dict) -> str:
    outfit, text = (subject.get('outfit'), config['templates'])
    if not outfit:
        return text['no_outfit']
    piece = _piece_phrase(outfit, config)
    color = outfit.get('color') or ''
    if color.strip().lower() in config['scheme_colours']:
        color = ''
    base = _clean(_join([piece, outfit.get('garments')])) if piece else _clean(_join([color, outfit.get('material'), outfit.get('otype'), outfit.get('garments')], ' '))
    garment = base or outfit.get('name') or text['garment_fallback']
    footwear = outfit.get('footwear') or ''
    footwear = footwear if footwear and footwear.lower() != 'barefoot' else text['footwear_default']
    accessory = f", {outfit['accessories']}" if outfit.get('accessories') else ''
    neckwear = outfit.get('neckwear') or ''
    neckwear = f', {neckwear}' if neckwear and neckwear.lower() != 'bare' else ''
    worn = piece or _clean(_join([color, outfit.get('material'), outfit.get('otype')], ' ')) or outfit.get('name') or text['garment_fallback']
    result = config['wardrobe_states'][stage].format(garment=garment, worn=worn, footwear=footwear, accessory=accessory, neckwear=neckwear)
    return _clip(_clean(result), 16 if compact else 23)

def _age_opener(subjects: list[dict], config: dict) -> str:
    text = config['templates']
    if len(subjects) == 1:
        return text['age_solo'].format(age=subjects[0]['card']['age'])
    ages = [text['age_each'].format(age=s['card']['age']) for s in subjects]
    age_list = f'{ages[0]} and {ages[1]}' if len(ages) == 2 else f"{', '.join(ages[:-1])}, and {ages[-1]}"
    return text['age_multi'].format(count=_number(len(subjects), config), ages=age_list)

def _compose(scene: dict, subjects: list[dict], stage: int, beat: str, camera: str, config: dict) -> str:
    compact, text = (len(subjects) > 1, config['templates'])
    subject_clauses = []
    for i, subject in enumerate(subjects):
        ordinal = text['ordinal_first' if i == 0 else 'ordinal_other'] if compact else ''
        subject_clauses.append(f'{ordinal}{_identity(subject, compact, config)}, {_wardrobe(subject, stage, compact, config)}')
    visible = text['closing_multi' if compact else 'closing_solo'] if stage == 3 else beat
    clauses = [c for c in [_age_opener(subjects, config), *subject_clauses, _clip(visible, 13 if compact else 17), config['stages'][stage]['light'], text['style'].format(value=_clip(scene['style'], 4).lower()) if scene.get('style') else '', config['location_fragment'], text['camera'].format(value=camera.replace('·', ',', 1))] if c]
    while len(_words(', '.join(clauses))) > 100:
        candidates = sorted(((i, len(_words(c))) for i, c in enumerate(clauses) if 0 < i < len(clauses) - 3 and len(_words(c)) > 8), key=lambda pair: -pair[1])
        if not candidates:
            break
        index, length = candidates[0]
        clauses[index] = _clip(clauses[index], length - 1)
    for clause in [text['texture_skin'], text['texture_cloth' if stage < 3 else 'texture_final'], text['texture_multi' if compact else 'texture_solo']]:
        if len(_words(', '.join(clauses))) >= 70:
            break
        if len(_words(', '.join([*clauses, clause]))) <= 100:
            clauses.insert(len(clauses) - 2, clause)
    return _clean(', '.join(clauses))

def build_plan(scene: dict, subjects: list[dict], config: dict) -> dict:
    if config.get('compiler') != 'legacy-editorial-v1':
        raise UnsupportedCapability('unsupported_capability', 'local_draft.compiler', 'no preview adapter is installed')
    count = max(1, int(scene['target_count']))
    if not subjects or count > 100:
        raise ValueError('Preview requires a cast and at most 100 shots.')
    shots = []
    for position in range(count):
        last = max(0, min(3, scene['intensity'] - 1))
        stage = last if count <= 1 else math.floor(position / (count - 1) * last + 0.5)
        definition = config['stages'][stage]
        beat = config['duo_beats'][stage][position % len(config['duo_beats'][stage])] if len(subjects) > 1 else definition['soloBeat']
        camera = config['cameras'][position % len(config['cameras'])]
        prompt = _compose(scene, subjects, stage, beat, camera, config)
        shots.append({'stage': stage, 'stageLabel': definition['label'], 'garmentGuidance': definition['guidance'], 'beat': beat, 'camera': camera, 'prompt': prompt, 'negativePrompt': _join([config['negative_prompt'], config['multi_negative'] if len(subjects) > 1 else '', config['templates']['negative_third'] if len(subjects) == 2 else '', config['templates']['negative_final'] if stage == 3 else '']), 'checks': audit_prompt(prompt, [s['card']['age'] for s in subjects if s['card'].get('age') is not None], config)})
    text = config['templates']
    return {'direction': text['direction_multi' if len(subjects) > 1 else 'direction_solo'], 'progression': ' → '.join((shot['stageLabel'].lower() for shot in shots)), 'rulebook': _join([*config['rulebook'][:3], text['rulebook_multi'].format(count=_number(len(subjects), config)) if len(subjects) > 1 else '', config['rulebook'][3]], ' '), 'locationName': text['location_name'], 'locationDescription': text['location_description'], 'shots': shots}

def preview(scene: dict, subjects: list[dict], snapshot: dict | None=None) -> dict:
    category = scene['category']
    genres.require_writer_kind(category, 'image_prompt', snapshot)
    genres.require_writer_kind(category, 'scene_beats', snapshot)
    data = genres.authoring(category, snapshot).get('local_draft')
    if not data or not genres.pack(category).get('has_local_draft'):
        raise UnsupportedCapability('unsupported_capability', f'{category}.local_draft', 'deterministic preview is not enabled')
    plan = build_plan(scene, subjects, data)
    from . import entity_attributes
    rows = [('scene', scene)]
    for subject in subjects:
        rows.append(('card', subject['card']))
        if subject.get('outfit'):
            rows.append(('outfit', subject['outfit']))
    clauses = [genres.render_attributes(category, kind, entity_attributes.values(row), snapshot=entity_attributes.planning_snapshot(row, category, kind) or snapshot) for kind, row in rows]
    extension = _join(clauses)
    if extension:
        ages = [s['card']['age'] for s in subjects if s['card'].get('age') is not None]
        for shot in plan['shots']:
            shot['prompt'] = _clean(f"{shot['prompt']}, {extension}")
            shot['checks'] = audit_prompt(shot['prompt'], ages, data)
    plan['package_identity'] = snapshot['identity'] if snapshot else genres.package_identity(category)
    return plan
