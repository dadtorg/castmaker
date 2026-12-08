from __future__ import annotations
import json
import sqlite3
from dataclasses import dataclass, field, replace
from typing import Any
from . import entity_attributes
from .. import genres
from ..db import new_id, now_iso, one, rows
from . import age_gate, prompt_repair, prompt_rules, render_actions
from . import decks as decks_service
from . import casting_deal
from . import soul as soul_service
from .dropin import Loaded, Repair
from . import dropin
CARD_COLUMNS = ('name', 'age', 'look', 'heritage', 'hair', 'hair_color', 'hair_length', 'hair_texture', 'hair_cut', 'hair_fringe', 'hair_worn', 'build', 'bust', 'char_class', 'gender', 'anchor', 'brief', 'tweak', 'wardrobe', 'setting', 'face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose', 'face_mark', 'face_hardware', 'groom', 'soul', 'tags', 'recipe_id', 'prompt', 'negative_prompt', 'attributes', 'package_provenance', 'casting')
OUTFIT_COLUMNS = ('name', 'otype', 'color', 'pattern', 'material', 'neckwear', 'legwear', 'legwear_color', 'footwear', 'footwear_heel', 'footwear_upper', 'footwear_color', 'garments', 'accessories', 'brief', 'pieces', 'prompt', 'negative_prompt', 'attributes', 'package_provenance')
SCENE_COLUMNS = ('title', 'brief', 'direction', 'style', 'intensity', 'aspect_ratio', 'rulebook', 'progression', 'notes', 'target_count', 'recipe_id', 'actions', 'written_setup', 'attributes', 'package_provenance')
IMAGE_COLUMNS = ('beat', 'camera', 'brief', 'freedom', 'prompt', 'negative_prompt', 'prompt_hash', 'actions', 'rung', 'archetype', 'composure', 'deck_draws')
IMAGE_REFERENCES = ('location_id', 'story_beat_id', 'label_id')
STORY_BEAT_COLUMNS = ('name', 'intent', 'composure', 'continuity')
LOCATION_COLUMNS = ('name', 'description')

class ImportRefused(ValueError):
    pass

def condition_required(category: str) -> bool:
    try:
        declared = genres.condition_required(category)
    except Exception:
        return True
    return declared

@dataclass
class Planned:
    loaded: Loaded
    category: str
    condition_required: bool = True
    repairs: list[Repair] = field(default_factory=list)
    card: dict | None = None
    outfits: list[dict] = field(default_factory=list)
    scene: dict | None = None
    locations: list[dict] = field(default_factory=list)
    wearer: dict | None = None
    rewrite_plates: bool = False
    only_cloth_offered: bool = False
    only_cloth: bool = False
    blocked: str | None = None
    notes: list[str] = field(default_factory=list)
    shots_in_file: int = 0
    shots_arrive: bool = False
    shots: list[dict] = field(default_factory=list)
    story_beats: list[dict] = field(default_factory=list)
    cast: list[dict] = field(default_factory=list)
    labels_created: list[str] = field(default_factory=list)
    also: list['Planned'] = field(default_factory=list)

    @property
    def shape(self) -> str:
        return self.loaded.shape

    @property
    def refusal(self) -> str | None:
        return self.loaded.refusal_for(condition_required=self.condition_required)

    @property
    def calls_writer(self) -> bool:
        return self.scene is not None and (not self.shots_arrive)

    @property
    def ready(self) -> bool:
        return bool(self.loaded.usable) and (not self.refusal) and (not self.blocked)

def _gate_prompt(text: str, where: str, out: list[Repair]) -> str:
    if not (text or '').strip():
        return ''
    repaired, notes = prompt_repair.repair(text)
    for note in notes:
        out.append(Repair(where, 'as pasted', 'as gated', note))
    return repaired

def _gate_gender(value: str, category: str, out: list[Repair]) -> str:
    gender = (value or '').strip()
    if not gender:
        return ''
    try:
        nouns = genres.pack(category).get('gender_nouns') or {}
    except Exception:
        nouns = {}
    if gender in nouns:
        return gender
    out.append(Repair('model.gender', gender, None, f"{category} has no subject noun for that; left unset, so this card composes on the genre's own noun"))
    return ''

def _gate_age(value: object, category: str, out: list[Repair]) -> object:
    if value is None:
        return None
    try:
        casts_people = genres.subject_class(category) not in genres.NON_PERSON_CLASSES
    except Exception:
        casts_people = True
    if casts_people:
        return value
    out.append(Repair('model.age', value, None, f'{category} casts no people, so its subjects carry no age at all — a card with one cannot be cast'))
    return None

def _gate_setting(value: str, category: str, out: list[Repair]) -> str:
    slug = (value or '').strip().lower()
    if not slug:
        return ''
    try:
        from ..genres import pack as _pack
        legal = prompt_rules.setup_slugs_for(_pack(category).get('casting_setups') or None)
    except (ValueError, TypeError):
        legal = ()
    if slug in legal:
        return slug
    out.append(Repair('model.setting', slug, None, f"not a casting setup {category!r} declares; left unset, so the setup is chosen by the card's own id"))
    return ''

def _gate_recipe(value: str, where: str, out: list[Repair]) -> str:
    recipe_id = (value or '').strip()
    if not recipe_id:
        return ''
    from .. import recipe_bank
    try:
        return recipe_bank.validate_id(recipe_id)
    except Exception as exc:
        out.append(Repair(f'{where}.recipe_id', recipe_id, None, f'this build has no such recipe ({exc}); the bank default will be used'))
        return ''

def _gate_actions(value: Any, out: list[Repair], where: str='scene.actions') -> str:
    good, bad = render_actions.normalise(value)
    for slug in bad:
        out.append(Repair(where, slug, None, 'is not an action this build knows; dropped'))
    return json.dumps(good)

def _gate_deck_draws(value: Any, out: list[Repair], where: str) -> str:
    if not isinstance(value, dict) or not value:
        return '{}'
    kept: dict[str, dict] = {}
    for slot, entry in value.items():
        if slot not in genres.DECK_SLOTS:
            out.append(Repair(f'{where}.deck_draws.{slot}', slot, None, 'is not a deck slot this build knows; dropped'))
            continue
        if slot not in genres.DECK_PORTABLE_SLOTS:
            out.append(Repair(f'{where}.deck_draws.{slot}', slot, None, 'is bound to a location of the catalogue that wrote it; dropped'))
            continue
        render = _gate_prompt(str(entry.get('render') or ''), f'{where}.deck_draws.{slot}.render', out)
        if not render:
            continue
        kept[slot] = {'key': str(entry['key']), 'version': int(entry['version']), 'render': render}
    return json.dumps(kept, ensure_ascii=False, sort_keys=True)

def _gate_slots(value: dict, column: str, out: list[Repair]) -> str:
    if not value:
        return ''
    problems = soul_service.validate(value, complete=False)
    if problems:
        out.append(Repair(f'model.{column}', '<slots>', None, '; '.join(problems) + ' — dropped, so the panel stays fillable'))
        return ''
    return json.dumps(value, ensure_ascii=False)

def _gate_casting(value: Any, category: str, out: list[Repair]) -> str:
    if not value:
        return '{}'
    kept, notes = casting_deal.gate_import(value, genres.casting(category))
    for what, why in notes:
        out.append(Repair(f'model.{what}', '<casting>', None, why))
    return kept

def _wearer(conn: sqlite3.Connection, wearer_id: str | None, category: str) -> tuple[dict | None, str | None]:
    wearer = one(conn, 'SELECT * FROM cards WHERE id = ?', (wearer_id,)) if wearer_id else None
    if wearer is None:
        return (None, 'This drop-in is a look with no wearer. Choose who wears it.')
    if wearer['category'] != category:
        return (None, f"{wearer['name'] or 'That card'} belongs to the other genre — Models and RPG never share cards.")
    return (dict(wearer), None)

def plan(conn: sqlite3.Connection, loaded: Loaded, category: str, wearer_id: str | None=None, cast_picks: dict[str, str] | None=None, bring_shots: bool=True, only_cloth: bool=False) -> Planned:
    out: list[Repair] = list(loaded.repairs)
    planned = Planned(loaded=loaded, category=category, repairs=out, condition_required=condition_required(category))
    if not loaded.usable:
        return planned
    stated = str(loaded.doc.get('category') or '').strip().lower()
    if stated and stated != category:
        out.append(Repair('category', stated, category, 'this pack was authored for another genre; imported into the one you are looking at, because Models and RPG never share cards'))
    model = loaded.doc.get('model') or {}
    cloth = loaded.doc.get('cloth') or []
    scene = loaded.doc.get('scene') or {}
    planned.only_cloth_offered = bool(model and cloth and (not scene))
    planned.only_cloth = bool(only_cloth and planned.only_cloth_offered)
    if model and (not planned.only_cloth):
        planned.card = _plan_card(model, category, out)
    if cloth:
        planned.outfits = [_plan_outfit(c, i, out, category) for i, c in enumerate(cloth)]
    if scene:
        planned.scene, planned.locations = _plan_scene(scene, category, out)
        _plan_shots(conn, planned, scene, stated, cast_picks or {}, bring_shots, out)
    if planned.outfits and (not planned.card):
        wearer, blocked = _wearer(conn, wearer_id, category)
        if blocked:
            planned.blocked = blocked
        else:
            planned.wearer = dict(wearer)
            for values in planned.outfits:
                values['prompt'] = ''
            planned.rewrite_plates = True
            who = planned.wearer['name'] or 'this card'
            if planned.only_cloth:
                left = str(model.get('name') or 'The model')
                planned.notes.append(f'Only the clothing: {left} stays behind.')
            planned.notes.append(f'The plate is written for {who} on import: the look arrives field for field and the writer runs once per outfit.')
    if planned.scene is not None and planned.shots_arrive:
        planned.notes.append(f'{len(planned.shots)} shot(s) arrive exactly as they were written. Next is the duplicate step: who is in it, what they wear, the room and the frame. Then it renders.')
    elif planned.scene is not None:
        planned.notes.append(f"The writer runs once, to plan {planned.scene['target_count']} beat(s). Nothing else in this import calls a model.")
        if planned.card is not None and planned.card.get('age') is None:
            planned.notes.append(f'No age at or above {age_gate.MIN_AGE} was stated, so the set arrives with nobody cast — set an age on the card and cast them.')
        if planned.card is not None and (not planned.outfits):
            planned.notes.append('No cloth block: the subject is cast with the middle slot empty, which this setting allows. Nothing is composed for it, rather than a sentence about absence.')
    elif (planned.card is not None or planned.outfits) and (not planned.rewrite_plates):
        planned.notes.append('No model is called: the fields and the prompts arrive written.')
    return planned
SEVERAL_NEED_A_LOOK_ALONE = 'Several wearers take clothing on its own. This drop-in carries a model or a set, so choose one wearer, or tick only the clothing.'

def plan_many(conn: sqlite3.Connection, loaded: Loaded, category: str, wearer_ids: list[str], only_cloth: bool=False) -> Planned:
    ids = list(dict.fromkeys((i for i in wearer_ids if i)))
    first = plan(conn, loaded, category, ids[0] if ids else None, None, True, only_cloth)
    if len(ids) < 2 or not first.ready:
        return first
    if first.card is not None or first.scene is not None or (not first.outfits):
        first.blocked = SEVERAL_NEED_A_LOOK_ALONE
        return first
    for wearer_id in ids[1:]:
        wearer, blocked = _wearer(conn, wearer_id, category)
        if blocked:
            first.blocked = blocked
            first.also = []
            return first
        first.also.append(replace(first, wearer=wearer, also=[], notes=[], repairs=list(first.repairs), outfits=[dict(values) for values in first.outfits]))
    everyone = [first, *first.also]
    held = [p.wearer['name'] or 'unnamed' for p in everyone if p.wearer is not None and (not age_gate.castable(p.wearer))]
    looks = len(first.outfits)
    first.notes = [n for n in first.notes if not n.startswith('The plate is written for')]
    first.notes.append(f'{looks} look(s) go on each of {len(everyone)} cards: {looks * len(everyone)} in all. Each plate is written for its wearer on import, then rendered.')
    if held:
        first.notes.append('Imported without a render, held by the age gate: ' + ', '.join(held) + '.')
    return first

def apply_many(conn: sqlite3.Connection, pools, planned: Planned, and_render: bool=False, render_plates: bool | None=None) -> dict:
    everyone = [planned, *planned.also]
    done: list[tuple[Planned, dict]] = []
    for each in everyone:
        try:
            done.append((each, apply(conn, pools, each, and_render=and_render, render_plates=render_plates)))
        except Exception as exc:
            if not done:
                raise
            dressed = ', '.join((p.wearer['name'] or 'unnamed' for p, _ in done))
            raise ImportRefused(f"Stopped at {each.wearer['name'] or 'a card'}: {exc}. Already dressed: {dressed}.") from exc
    created = {'card_id': None, 'scene_id': None, 'outfit_ids': [o for _, r in done for o in r['created']['outfit_ids']]}
    jobs = [j for _, r in done for j in r['jobs']]
    renders = [r['render'] for _, r in done]
    started = [r for r in renders if r['started']]
    render = {'started': bool(started), 'job_ids': [j for r in renders for j in r['job_ids']], 'why': None if started else renders[0]['why'], 'offer': any((r['offer'] for r in renders))}
    looks = len(planned.outfits)
    sentence = f"{looks} outfit(s) onto each of {len(everyone)} cards, {len(created['outfit_ids'])} in all."
    if render['job_ids']:
        sentence += f" {len(render['job_ids'])} plate(s) being written for their wearers, then rendered — no second press needed."
    held = [p.wearer['name'] or 'unnamed' for p, r in done if not r['render']['started']]
    if held and started:
        sentence += ' Nothing renders for ' + ', '.join(held) + '.'
    elif not started and render['why']:
        sentence += f" {render['why']}"
    return {'created': created, 'destination': None, 'jobs': jobs, 'render': render, 'cast_held': False, 'cascade': sentence, 'wearers': [{'id': p.wearer['id'], 'name': p.wearer['name'], 'outfit_ids': r['created']['outfit_ids'], 'started': r['render']['started']} for p, r in done]}

def _plan_shots(conn: sqlite3.Connection, planned: Planned, scene: dict, stated: str, picks: dict[str, str], bring_shots: bool, out: list[Repair]) -> None:
    shots = scene.get('shots') or []
    planned.shots_in_file = len(shots)
    if not shots:
        return
    category = planned.category

    def leave(why: str) -> None:
        out.append(Repair('scene.shots', f'{len(shots)} shot(s)', None, why))
    if not bring_shots:
        return leave('left behind as asked; the set arrives as its brief and the writer plans new beats')
    if stated != category:
        return leave('written for another genre, or for no stated genre. A finished shot prompt cannot move between genres, so the set arrives as its brief')
    members = scene.get('cast') or []
    if not members:
        return leave('the set has nobody in it and these shots picture somebody, so the set arrives as its brief')
    cast: list[dict] = []
    missing: list[str] = []
    used: set[str] = set()
    for position, member in enumerate(members):
        name = str(member.get('name') or '').strip() or f'cast member {position + 1}'
        entry = {'position': position, 'name': name, 'carried': False, 'card_id': None, 'cloth': None, 'age': None}
        if member.get('carried') and planned.card is not None:
            if not age_gate.castable({**planned.card, 'category': category}):
                return leave(f"{planned.card.get('name') or 'the model'} has no verified {age_gate.MIN_AGE}+ age, so nobody could be cast; the set arrives as its brief")
            entry.update(carried=True, cloth=member.get('cloth'), age=planned.card.get('age'))
        else:
            pick = picks.get(str(position))
            row = one(conn, 'SELECT * FROM cards WHERE id = ?', (pick,)) if pick else None
            if row is None:
                missing.append(name)
            elif row['category'] != category or row['archived'] or (not age_gate.castable(dict(row))):
                planned.blocked = f"{row['name'] or 'That card'} cannot play {name}. The card is archived, from the other genre, or has no verified {age_gate.MIN_AGE}+ age."
                return
            elif row['id'] in used:
                planned.blocked = 'The same person is chosen for two parts in this set.'
                return
            else:
                used.add(row['id'])
                entry.update(card_id=row['id'], age=row['age'])
        cast.append(entry)
    planned.cast = cast
    if missing:
        planned.blocked = f"Choose who plays {', '.join(missing)} in this set, or leave the shots behind."
        return
    from . import labels as label_book
    rooms = {room.get('key') for room in planned.locations}
    beats = {beat.get('key') for beat in scene.get('story_beats') or []}
    ages = [cast[0]['age']] if len(cast) == 1 and isinstance(cast[0]['age'], int) else []
    seen: set[str] = set()
    for index, shot in enumerate(shots):
        where = f'scene.shots[{index}]'
        values: dict[str, Any] = {key: str(shot.get(key) or '') for key in ('beat', 'camera', 'brief', 'negative_prompt', 'prompt_hash', 'archetype', 'composure')}
        values['freedom'] = int(shot.get('freedom') or 0)
        values['rung'] = int(shot.get('rung') or 0)
        prompt = _gate_prompt(str(shot.get('prompt') or ''), f'{where}.prompt', out)
        if ages and prompt:
            prompt, fixes = prompt_rules.correct_ages(prompt, ages)
            for fix in fixes:
                out.append(Repair(f'{where}.prompt', fix, f'{ages[0]}', 'a stated age disagreed with the card; the card wins'))
        values['prompt'] = prompt
        values['actions'] = _gate_actions(shot.get('actions'), out, f'{where}.actions')
        values['deck_draws'] = _gate_deck_draws(shot.get('deck_draws'), out, where)
        values['location'] = shot.get('location') if shot.get('location') in rooms else None
        values['story_beat'] = shot.get('story_beat') if shot.get('story_beat') in beats else None
        label = str(shot.get('label') or '').strip() or None
        values['label'] = label
        if label and ' '.join(label.split()).casefold() not in seen:
            seen.add(' '.join(label.split()).casefold())
            if label_book.find(conn, category, label) is None:
                planned.labels_created.append(label)
        planned.shots.append(values)
    planned.story_beats = [{'key': beat.get('key'), **{k: str(beat.get(k) or '') for k in STORY_BEAT_COLUMNS}} for beat in scene.get('story_beats') or []]
    planned.shots_arrive = True

def _write_shots(conn: sqlite3.Connection, planned: Planned, scene_id: str, card_id: str | None, created: dict, room_ids: dict[str, str], ts: str) -> None:
    from . import labels as label_book
    for member in planned.cast:
        if member['carried']:
            member_card = card_id
            cloth = member['cloth']
            outfit_id = created['outfit_ids'][cloth] if isinstance(cloth, int) and 0 <= cloth < len(created['outfit_ids']) else None
        else:
            member_card, outfit_id = (member['card_id'], None)
        row = one(conn, 'SELECT * FROM cards WHERE id = ?', (member_card,)) if member_card else None
        if row is None or row['archived'] or (not age_gate.castable(dict(row))):
            raise ImportRefused(f"{member['name']} can no longer be cast. The card was archived or lost its verified {age_gate.MIN_AGE}+ age since the preview. Nothing was imported.")
        conn.execute('INSERT INTO scene_cast (scene_id, card_id, outfit_id, position) VALUES (?, ?, ?, ?)', (scene_id, member_card, outfit_id, member['position']))
    beat_ids: dict[str, str] = {}
    for position, beat in enumerate(planned.story_beats):
        beat_id = new_id('beat')
        if beat.get('key'):
            beat_ids[beat['key']] = beat_id
        conn.execute('INSERT INTO story_beats (id, scene_id, position, name, intent, composure, continuity, created_at) VALUES (?,?,?,?,?,?,?,?)', (beat_id, scene_id, position, *(beat[k] for k in STORY_BEAT_COLUMNS), ts))
    label_ids: dict[str, str] = {}
    for position, shot in enumerate(planned.shots):
        label_id = None
        if shot['label']:
            fold = ' '.join(shot['label'].split()).casefold()
            label_id = label_ids.get(fold) or label_book.find(conn, planned.category, shot['label']) or label_book.append(conn, planned.category, shot['label'])
            label_ids[fold] = label_id
        conn.execute('INSERT INTO images (id, scene_id, position, beat, camera, location_id, use_scene_cast, cast_override, prompt, negative_prompt, rev, created_at, updated_at, prompt_hash, brief, freedom, actions, label_id, rung, archetype, composure, story_beat_id, deck_draws) VALUES (?,?,?,?,?,?,1,NULL,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?)', (new_id('img'), scene_id, position, shot['beat'], shot['camera'], room_ids.get(shot['location']) if shot['location'] else None, shot['prompt'], shot['negative_prompt'], ts, ts, shot['prompt_hash'], shot['brief'], shot['freedom'], shot['actions'], label_id, shot['rung'], shot['archetype'], shot['composure'], beat_ids.get(shot['story_beat']) if shot['story_beat'] else None, shot['deck_draws']))

def _package_fields(block: dict, category: str, kind: str, out: list[Repair] | None=None, where: str='') -> dict:
    snapshot = block.get('package_provenance')
    if snapshot is not None and (not isinstance(snapshot, dict)):
        from ..errors import invalid
        raise invalid('package_provenance must be an object.')
    attrs = block.get('attributes', {})
    if not isinstance(attrs, dict):
        from ..errors import invalid
        raise invalid('attributes must be an object.')
    if snapshot and set(snapshot) <= {'identity'}:
        carried = snapshot.get('identity') or {}
        active = genres.package_identity(category)
        if carried.get('digest') == active.get('digest'):
            return entity_attributes.create_fields(category, kind, attrs)
        kept, dropped = _attributes_that_fit(category, kind, attrs)
        if out is not None:
            out.append(Repair(f'{where}.package_provenance', carried.get('version') or carried.get('digest') or 'older', active.get('version') or active.get('digest'), 'written under another version of this setting; the version this catalogue runs was adopted'))
            for key in dropped:
                out.append(Repair(f'{where}.attributes.{key}', attrs[key], None, 'does not fit the version of the setting this catalogue runs'))
        return entity_attributes.create_fields(category, kind, kept)
    if snapshot:
        try:
            genres.capabilities(category, snapshot=snapshot)
        except (genres.GenreError, ValueError, TypeError) as exc:
            from ..errors import invalid
            raise invalid(f'package_provenance does not verify: {exc}') from exc
        carried = snapshot.get('identity') or {}
        active = genres.package_identity(category)
        if carried.get('digest') != active.get('digest'):
            kept, dropped = _attributes_that_fit(category, kind, attrs)
            if out is not None:
                out.append(Repair(f'{where}.package_provenance', carried.get('version') or carried.get('digest') or 'older', active.get('version') or active.get('digest'), 'written under another version of this setting; the version this catalogue runs was adopted'))
                for key in dropped:
                    out.append(Repair(f'{where}.attributes.{key}', attrs[key], None, 'does not fit the version of the setting this catalogue runs'))
            return entity_attributes.create_fields(category, kind, kept)
    return entity_attributes.create_fields(category, kind, attrs, snapshot=snapshot)

def _attributes_that_fit(category: str, kind: str, attrs: dict) -> tuple[dict, list[str]]:
    try:
        genres.validate_attributes(category, kind, attrs)
        return (dict(attrs), [])
    except (genres.GenreError, ValueError, TypeError):
        pass
    kept: dict = {}
    dropped: list[str] = []
    for key, value in attrs.items():
        candidate = {**kept, key: value}
        try:
            genres.validate_attributes(category, kind, candidate)
            kept = candidate
        except (genres.GenreError, ValueError, TypeError):
            dropped.append(key)
    return (kept, dropped)

def _plan_card(model: dict, category: str, out: list[Repair]) -> dict:
    values: dict[str, Any] = {column: '' for column in CARD_COLUMNS}
    for column in CARD_COLUMNS:
        raw = model.get(column)
        if isinstance(raw, str):
            values[column] = raw
    values['casting'] = '{}'
    values['age'] = _gate_age(model.get('age'), category, out)
    values['gender'] = _gate_gender(model.get('gender', ''), category, out)
    values['setting'] = _gate_setting(model.get('setting', ''), category, out)
    values['recipe_id'] = _gate_recipe(model.get('recipe_id', ''), 'model', out)
    values['soul'] = _gate_slots(model.get('soul') or {}, 'soul', out)
    values['casting'] = _gate_casting(model.get('casting'), category, out)
    values['tags'] = json.dumps(model.get('tags') or [])
    if not values['anchor'].strip():
        from . import assembly
        composed = assembly.join_face_slots(values)
        if composed:
            values['anchor'] = composed
            out.append(Repair('model.anchor', '', composed, 'composed from the face slots, as the card writer does; an empty anchor gives her frames no face'))
    values['prompt'] = _gate_prompt(model.get('prompt', ''), 'model.prompt', out)
    values['negative_prompt'] = model.get('negative_prompt', '')
    values.update(_package_fields(model, category, 'card', out, 'model'))
    return values

def _plan_outfit(cloth: dict, index: int, out: list[Repair], category: str='models') -> dict:
    values: dict[str, Any] = {column: '' for column in OUTFIT_COLUMNS}
    for column in OUTFIT_COLUMNS:
        raw = cloth.get(column)
        if isinstance(raw, str):
            values[column] = raw
    options = genres.piece_materials(category)
    pieces: list[dict] = []
    for j, raw in enumerate(cloth.get('pieces') or []):
        if not isinstance(raw, dict):
            continue
        piece = {'garment': raw.get('garment', ''), 'color': raw.get('color', '')}
        stated = raw.get('material')
        if isinstance(stated, str) and stated.strip():
            spot = f'cloth[{index}].pieces[{j}].material'
            matched = prompt_rules.match_material_option(stated, options)
            if not matched:
                why = f'{stated!r}: this setting keeps one material for the whole look, so a piece carries none of its own' if not options else f'{stated!r} is not a piece material this setting offers'
                out.append(Repair(spot, stated, None, why))
            elif not prompt_rules.same_material(matched, values['material']):
                piece['material'] = matched
        pieces.append(piece)
    values['pieces'] = json.dumps(pieces) if pieces else ''
    values['prompt'] = _gate_prompt(cloth.get('prompt', ''), f'cloth[{index}].prompt', out)
    values['negative_prompt'] = cloth.get('negative_prompt', '')
    values.update(_package_fields(cloth, category, 'outfit', out, f'cloth[{index}]'))
    return values

def _plan_scene(scene: dict, category: str, out: list[Repair]) -> tuple[dict, list[dict]]:
    try:
        pack = genres.pack(category)
    except genres.GenreError:
        pack = {}
    values: dict[str, Any] = {column: '' for column in SCENE_COLUMNS}
    for column in SCENE_COLUMNS:
        raw = scene.get(column)
        if isinstance(raw, str):
            values[column] = raw
    values['intensity'] = scene.get('intensity', dropin.DEFAULT_INTENSITY)
    values['target_count'] = scene.get('target_count', dropin.DEFAULT_TARGET)
    values['recipe_id'] = _gate_recipe(scene.get('recipe_id', ''), 'scene', out)
    values['actions'] = _gate_actions(scene.get('actions'), out)
    record = {key: str(value) for key, value in (scene.get('written_setup') or {}).items() if key in dropin.WRITTEN_SETUP_KEYS}
    values['written_setup'] = json.dumps(record) if record else ''
    values['style'] = values['style'] or pack.get('default_style', '')
    values['aspect_ratio'] = values['aspect_ratio'] or pack.get('default_aspect_ratio', '')
    values['rulebook'] = values['rulebook'] or pack.get('default_rulebook', '')
    locations = list(scene.get('locations') or [])
    if not locations:
        locations = [{'name': 'New location', 'description': ''}]
    values.update(_package_fields(scene, category, 'scene', out, 'scene'))
    return (values, locations)

def apply(conn: sqlite3.Connection, pools, planned: Planned, and_render: bool=False, render_plates: bool | None=None) -> dict:
    ts = now_iso()
    created: dict[str, Any] = {'card_id': None, 'outfit_ids': [], 'scene_id': None}
    try:
        card_id = None
        card_values = planned.card
        if card_values is not None:
            card_id = new_id('card')
            columns = ('id', 'category', 'subject_class', *CARD_COLUMNS, 'created_at', 'updated_at')
            conn.execute(f"INSERT INTO cards ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", (card_id, planned.category, genres.subject_class(planned.category), *(card_values[c] for c in CARD_COLUMNS), ts, ts))
            created['card_id'] = card_id
        elif planned.wearer is not None:
            card_id = planned.wearer['id']
        for values in planned.outfits:
            outfit_id = new_id('out')
            next_position = one(conn, 'SELECT COALESCE(MAX(position) + 1, 0) AS p FROM outfits WHERE card_id = ?', (card_id,))
            position = next_position['p'] if next_position else 0
            columns = ('id', 'card_id', *OUTFIT_COLUMNS, 'position', 'created_at', 'updated_at')
            conn.execute(f"INSERT INTO outfits ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", (outfit_id, card_id, *(values[c] for c in OUTFIT_COLUMNS), position, ts, ts))
            created['outfit_ids'].append(outfit_id)
        card_row = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,)) if card_id else None
        if created['card_id'] and card_row is not None and card_row['prompt'].strip():
            conn.execute('UPDATE cards SET prompt_hash = ? WHERE id = ?', (prompt_rules.card_hash(card_row), card_id))
            card_row = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,))
        for outfit_id in created['outfit_ids']:
            outfit_row = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit_id,))
            if outfit_row is not None and outfit_row['prompt'].strip():
                conn.execute('UPDATE outfits SET prompt_hash = ? WHERE id = ?', (prompt_rules.outfit_hash(outfit_row, dict(card_row or {})), outfit_id))
        cast_held = False
        scene_values = planned.scene
        if scene_values is not None:
            scene_id = new_id('sc')
            columns = ('id', 'category', *SCENE_COLUMNS, 'created_at', 'updated_at')
            conn.execute(f"INSERT INTO scenes ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", (scene_id, planned.category, *(scene_values[c] for c in SCENE_COLUMNS), ts, ts))
            room_ids: dict[str, str] = {}
            for position, location in enumerate(planned.locations):
                location_id = new_id('loc')
                if location.get('key'):
                    room_ids[location['key']] = location_id
                conn.execute('INSERT INTO locations (id, scene_id, name, description, position) VALUES (?, ?, ?, ?, ?)', (location_id, scene_id, location['name'], location['description'], position))
            created['scene_id'] = scene_id
            if planned.shots_arrive:
                _write_shots(conn, planned, scene_id, card_id, created, room_ids, ts)
            elif card_id and card_row is not None and age_gate.castable(dict(card_row)):
                conn.execute('INSERT INTO scene_cast (scene_id, card_id, outfit_id, position) VALUES (?, ?, ?, 0)', (scene_id, card_id, created['outfit_ids'][0] if created['outfit_ids'] else None))
            elif card_id:
                cast_held = True
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    jobs: list[dict] = []
    stored_scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (created['scene_id'],)) if created['scene_id'] else None
    if stored_scene is not None and (not planned.shots_arrive):
        jobs.append(pools.enqueue(conn, 'writer', 'scene_plan', f"Plan {stored_scene['target_count']} beat(s) · {stored_scene['title']}", 'scene', stored_scene['id'], {'produce': bool(and_render)}))
    render_jobs, render = _plate_renders(conn, pools, planned, created, has_scene=stored_scene is not None, and_render=and_render, render_plates=render_plates)
    jobs.extend(render_jobs)
    return {'created': created, 'destination': _destination(planned, created), 'jobs': jobs, 'render': render, 'cast_held': cast_held, 'cascade': _cascade(planned, created, cast_held, and_render, render)}

def _destination(planned: Planned, created: dict) -> dict | None:
    if created['scene_id']:
        return {'kind': 'scene', 'id': created['scene_id']}
    if created['card_id']:
        return {'kind': 'card', 'id': created['card_id']}
    if created['outfit_ids'] and planned.wearer is not None:
        return {'kind': 'card', 'id': planned.wearer['id']}
    return None
SET_NEEDS_A_CAST = 'A set needs a subject and a condition chosen before a frame means anything — the beats are being planned now. Render it from the set page once it is cast.'
NOTHING_TO_BE_OF = 'Nothing was created that a frame could be of.'
NOTHING_TO_DRAW = 'Nothing here carries a prompt yet — there is nothing to draw.'
NOT_ASKED_TO_RENDER = 'This import was asked not to render.'

def forecast(planned: Planned) -> dict:
    held = planned.card is not None and planned.card['age'] is None
    if planned.scene is not None and planned.shots_arrive:
        return {'offer': False, 'will_render': False, 'code': 'duplicate_next', 'why': None}
    if planned.scene is not None:
        castable = planned.card is not None and (not held)
        return {'offer': castable, 'will_render': False, 'code': 'set_ready' if castable else 'set_needs_cast', 'why': None if castable else SET_NEEDS_A_CAST}
    if planned.card is None and planned.wearer is None:
        return {'offer': False, 'will_render': False, 'code': 'nothing_to_be_of', 'why': NOTHING_TO_BE_OF}
    if held:
        return {'offer': False, 'will_render': False, 'code': 'held', 'why': age_gate.castable_message(dict(planned.card))}
    if planned.card is None and planned.wearer is not None and (not age_gate.castable(planned.wearer)):
        return {'offer': False, 'will_render': False, 'code': 'held', 'why': age_gate.castable_message(planned.wearer)}
    if planned.rewrite_plates and planned.outfits:
        return {'offer': True, 'will_render': True, 'code': 'starts', 'why': None}
    words = planned.card is not None and bool(planned.card['prompt'].strip()) or any((bool(o['prompt'].strip()) for o in planned.outfits))
    if not words:
        return {'offer': False, 'will_render': False, 'code': 'no_prompt', 'why': NOTHING_TO_DRAW}
    return {'offer': True, 'will_render': True, 'code': 'starts', 'why': None}

def _plate_renders(conn: sqlite3.Connection, pools, planned: Planned, created: dict, *, has_scene: bool, and_render: bool, render_plates: bool | None) -> tuple[list[dict], dict]:
    if has_scene:
        cast = conn.execute('SELECT COUNT(*) AS n FROM scene_cast WHERE scene_id = ?', (created['scene_id'],)).fetchone() if created['scene_id'] else None
        has_cast = bool(cast and cast['n'])
        if and_render and (not has_cast):
            return ([], {'started': False, 'job_ids': [], 'offer': False, 'why': SET_NEEDS_A_CAST})
        return ([], {'started': bool(and_render), 'job_ids': [], 'why': None if and_render else SET_NEEDS_A_CAST, 'offer': has_cast})
    if render_plates is False:
        if planned.rewrite_plates and planned.wearer is not None and age_gate.castable(planned.wearer):
            pools.enqueue_many(conn, [_rewrite_spec(conn, outfit_id, planned.wearer['id'], and_render=False) for outfit_id in created['outfit_ids']])
        return ([], {'started': False, 'job_ids': [], 'why': NOT_ASKED_TO_RENDER, 'offer': True})
    card_id = created['card_id'] or (planned.wearer['id'] if planned.wearer is not None else None)
    card = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,)) if card_id else None
    if card is None:
        return ([], {'started': False, 'job_ids': [], 'offer': False, 'why': NOTHING_TO_BE_OF})
    if not age_gate.castable(card):
        return ([], {'started': False, 'job_ids': [], 'offer': False, 'why': age_gate.castable_message(card)})
    from .jobs import job_subject
    specs: list[dict] = []
    if created['card_id'] and (card['prompt'] or '').strip():
        specs.append({'lane': 'render', 'kind': 'portrait_render', 'label': f'Portrait · {job_subject(card)}', 'target_type': 'card', 'target_id': card['id'], 'payload': {}, 'card_id': card['id']})
    for outfit_id in created['outfit_ids']:
        if planned.rewrite_plates:
            specs.append(_rewrite_spec(conn, outfit_id, card['id'], and_render=True))
            continue
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit_id,))
        if outfit is None or not (outfit['prompt'] or '').strip():
            continue
        specs.append({'lane': 'render', 'kind': 'outfit_render', 'label': f"Plate · {outfit['name'] or 'untitled'}", 'target_type': 'outfit', 'target_id': outfit_id, 'payload': {}, 'card_id': card['id']})
    if not specs:
        return ([], {'started': False, 'job_ids': [], 'offer': False, 'why': NOTHING_TO_DRAW})
    jobs = pools.enqueue_many(conn, specs)
    return (jobs, {'started': True, 'job_ids': [job['id'] for job in jobs], 'why': None, 'offer': True})

def _rewrite_spec(conn: sqlite3.Connection, outfit_id: str, card_id: str, *, and_render: bool) -> dict:
    outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit_id,))
    return {'lane': 'writer', 'kind': 'outfit_prompt', 'label': f"Prompt · {(outfit or {}).get('name') or 'untitled'}", 'target_type': 'outfit', 'target_id': outfit_id, 'payload': {'and_render': and_render, 'base_rev': (outfit or {}).get('rev', 1), 'seed': None}, 'card_id': card_id}

def _cascade(planned: Planned, created: dict, cast_held: bool, and_render: bool, render: dict) -> str:
    bits: list[str] = []
    if created['card_id'] and planned.card is not None:
        bits.append(f"{planned.card.get('name') or 'One unnamed card'} imported")
    if created['outfit_ids']:
        worn = planned.wearer['name'] if planned.wearer else None
        bits.append(f"{len(created['outfit_ids'])} outfit(s)" + (f' onto {worn}' if worn else ''))
    if created['scene_id'] and planned.scene is not None:
        bits.append(f"one set — the writer is planning {planned.scene['target_count']} beat(s)" + (', then writing and rendering them' if and_render else ''))
    sentence = ', '.join(bits) + '.' if bits else 'Nothing to import.'
    if cast_held:
        sentence += f' Nobody is cast: the card carries no verified {age_gate.MIN_AGE}+ age.'
    if render['job_ids'] and planned.rewrite_plates:
        sentence += f" {len(render['job_ids'])} plate(s) being written for {(planned.wearer['name'] if planned.wearer else 'the wearer')}, then rendered — no second press needed."
    elif render['job_ids']:
        sentence += f" {len(render['job_ids'])} render(s) queued — no second press needed."
    elif render['why'] and (not render['started']):
        sentence += f" {render['why']}"
    if planned.repairs:
        sentence += f' {len(planned.repairs)} repair(s) were applied on the way in.'
    return sentence

def _export_package(row: dict, block: dict) -> dict:
    pinned = entity_attributes.provenance(row)
    attrs = entity_attributes.values(row)
    if attrs or pinned.get('identity', {}).get('schema_version', 1) >= 2:
        block['attributes'] = attrs
        block['package_provenance'] = {'identity': pinned.get('identity') or {}}
    return block

def _model_block(card: dict) -> dict:
    block: dict[str, Any] = {'subject_form': 'person'}
    for key in dropin.MODEL_TEXT:
        value = (card[key] if key in card.keys() else '') or ''
        if value:
            block[key] = value
    for key in ('name', 'tweak', 'wardrobe', 'setting', 'face_silhouette', 'face_eyes', 'face_mouth', 'face_jaw', 'face_nose', 'face_mark', 'face_hardware', 'prompt', 'negative_prompt'):
        value = (card[key] if key in card.keys() else '') or ''
        if value:
            block[key] = value
    if card['age'] is not None and int(card['age']) >= age_gate.MIN_AGE:
        block['age'] = int(card['age'])
    try:
        slots = soul_service.parse(card['soul']) or {}
    except soul_service.SoulError:
        slots = {}
    if slots:
        block['soul'] = slots
    deal = casting_deal.parse(card['casting'] if 'casting' in card.keys() else '')
    if deal:
        block['casting'] = deal
    tags = json.loads(card['tags'] or '[]')
    if tags:
        block['tags'] = tags
    return _export_package(card, block)

def _cloth_block(outfit: dict) -> dict:
    block: dict[str, Any] = {}
    for key in (*dropin.CLOTH_TEXT, 'name', 'prompt', 'negative_prompt'):
        value = (outfit[key] if key in outfit.keys() else '') or ''
        if value:
            block[key] = value
    pieces = prompt_rules.parse_pieces(outfit['pieces'] if 'pieces' in outfit.keys() else '')
    if pieces:
        block['pieces'] = pieces
    return _export_package(outfit, block)

def _row_json(row: dict, column: str, empty: Any) -> Any:
    if column not in row.keys():
        return empty
    try:
        loaded = json.loads(row[column] or 'null')
    except (TypeError, ValueError):
        return empty
    return loaded if isinstance(loaded, type(empty)) else empty

def _scene_block(conn: sqlite3.Connection, scene: dict, card_id: str | None=None, outfit_ids: list[str] | None=None) -> dict:
    block: dict[str, Any] = {'title': scene['title'], 'intensity': scene['intensity'], 'target_count': scene['target_count']}
    for key in dropin.SCENE_TEXT:
        value = (scene[key] if key in scene.keys() else '') or ''
        if value:
            block[key] = value
    block['actions'] = _row_json(scene, 'actions', [])
    if not block['actions']:
        block.pop('actions')
    record = _row_json(scene, 'written_setup', {})
    record = {k: str(v) for k, v in record.items() if k in dropin.WRITTEN_SETUP_KEYS} if isinstance(record, dict) else {}
    if record:
        block['written_setup'] = record
    room_key: dict[str, str] = {}
    locations = []
    for index, loc in enumerate(rows(conn, 'SELECT id, name, description FROM locations WHERE scene_id = ? ORDER BY position', (scene['id'],))):
        room_key[loc['id']] = f'L{index}'
        locations.append({'key': f'L{index}', 'name': loc['name'], 'description': loc['description']})
    if locations:
        block['locations'] = locations
    _shot_list(conn, scene, block, room_key, card_id, list(outfit_ids or []))
    return _export_package(scene, block)

def _shot_list(conn: sqlite3.Connection, scene: dict, block: dict, room_key: dict[str, str], card_id: str | None, outfit_ids: list[str]) -> None:
    cast = []
    for member in rows(conn, 'SELECT sc.card_id, sc.outfit_id, c.name FROM scene_cast sc LEFT JOIN cards c ON c.id = sc.card_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene['id'],)):
        carried = bool(card_id) and member['card_id'] == card_id
        entry: dict[str, Any] = {'name': member['name'] or '', 'carried': carried}
        if carried and member['outfit_id'] in outfit_ids:
            entry['cloth'] = outfit_ids.index(member['outfit_id'])
        cast.append(entry)
    if cast:
        block['cast'] = cast
    beat_key: dict[str, str] = {}
    beats = []
    for index, beat in enumerate(rows(conn, 'SELECT * FROM story_beats WHERE scene_id = ? ORDER BY position', (scene['id'],))):
        beat_key[beat['id']] = f'B{index}'
        beats.append({'key': f'B{index}', **{k: _row_value(beat, k, '') or '' for k in STORY_BEAT_COLUMNS}})
    if beats:
        block['story_beats'] = beats
    label_name = {row['id']: row['name'] for row in rows(conn, 'SELECT id, name FROM labels WHERE category = ?', (scene['category'],))}
    shots = []
    for image in rows(conn, 'SELECT * FROM images WHERE scene_id = ? ORDER BY position', (scene['id'],)):
        shot: dict[str, Any] = {key: _row_value(image, key, '') or '' for key in ('beat', 'camera', 'brief', 'prompt', 'negative_prompt', 'prompt_hash', 'archetype', 'composure')}
        shot['freedom'] = int(_row_value(image, 'freedom', 0) or 0)
        shot['rung'] = int(_row_value(image, 'rung', 0) or 0)
        actions = _row_json(image, 'actions', [])
        if actions:
            shot['actions'] = actions
        deck_draws = decks_service.portable(_row_json(image, 'deck_draws', {}))
        if deck_draws:
            shot['deck_draws'] = deck_draws
        if _row_value(image, 'location_id', None) in room_key:
            shot['location'] = room_key[image['location_id']]
        if _row_value(image, 'story_beat_id', None) in beat_key:
            shot['story_beat'] = beat_key[image['story_beat_id']]
        if _row_value(image, 'label_id', None) in label_name:
            shot['label'] = label_name[image['label_id']]
        shots.append(shot)
    if shots:
        block['shots'] = shots

def _row_value(row: dict, column: str, empty: Any) -> Any:
    return row[column] if column in row.keys() else empty

def export(conn: sqlite3.Connection, *, card_id: str | None=None, outfit_ids: list[str] | None=None, scene_id: str | None=None) -> dict:
    doc: dict[str, Any] = {'kind': dropin.KINDS[0], 'format': 1}
    card = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,)) if card_id else None
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene_id,)) if scene_id else None
    if card is not None:
        doc['category'] = card['category']
        doc['model'] = _model_block(card)
    elif scene is not None:
        doc['category'] = scene['category']
    cloth = []
    carried_outfits: list[str] = []
    for outfit_id in outfit_ids or []:
        outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit_id,))
        if outfit is None:
            continue
        carried_outfits.append(outfit_id)
        if doc.get('category') is None:
            owner = one(conn, 'SELECT * FROM cards WHERE id = ?', (outfit['card_id'],))
            if owner is not None:
                doc['category'] = owner['category']
        cloth.append(_cloth_block(outfit))
    if cloth:
        doc['cloth'] = cloth
    if scene is not None:
        doc['scene'] = _scene_block(conn, scene, card_id if card is not None else None, carried_outfits)
    return doc
