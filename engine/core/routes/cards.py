from __future__ import annotations
import json
import sqlite3
from fastapi import APIRouter, Depends, HTTPException, Request
from ..db import new_id, now_iso, one, rows
from ..deps import get_db, get_read_db, get_pools
from .. import genres
from ..errors import age_gate as age_gate_error
from ..errors import bad_request, conflict, invalid, not_found
from ..patching import apply_patch
from ..schemas import DesignerHouseRequest, DesignerPreviewRequest, LookDealRequest, LookPickRequest, LookPlanRequest, CardCreate, CardExport, CardPatch, CardProduceRequest, OutfitCreate, OutfitPatch, PackageAdopt, ProduceRequest, PromptRequest, RecipePut, RenderRequest, WriteRequest
from ..serial import card_out, outfit_out
from ..services import entity_attributes
from ..services import lab_writers
from ..services import outfit_rows
from ..services import age_gate
from ..services import prompt_rules
from ..services import soul as soul_service
from ..services.jobs import JobPools, job_subject, plate_person_block
from ..serving import json_payload
router = APIRouter()
MIN_AGE = age_gate.MIN_AGE

def _load_card(conn: sqlite3.Connection, card_id: str) -> dict:
    card = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,))
    if card is None:
        raise not_found('Card')
    return card

def _load_outfit(conn: sqlite3.Connection, outfit_id: str) -> dict:
    outfit = one(conn, 'SELECT * FROM outfits WHERE id = ?', (outfit_id,))
    if outfit is None:
        raise not_found('Outfit')
    return outfit

def _require_castable(conn: sqlite3.Connection, card_id: str) -> dict:
    ok, msg, card = age_gate.check_card(conn, card_id)
    if not ok:
        raise age_gate_error(msg, card={'id': card_id, 'name': (card or {}).get('name')})
    assert card is not None
    return card

def _require_pack_pins(category: str, body: RenderRequest, conn: sqlite3.Connection | None=None) -> None:
    from .. import recipe_bank
    try:
        recipe_bank.validate_pins_for_pack(category, body.recipe_id, body.comfy_recipe_id, conn=conn)
    except recipe_bank.RecipeBankError as exc:
        raise invalid(str(exc)) from exc
    for pin in (body.recipe_id, body.comfy_recipe_id):
        if recipe_bank.is_reference_recipe(pin or '', conn):
            raise invalid(f"Recipe {pin!r} renders from a reference picture and applies to a set's shots only; a portrait or a plate cannot be pressed on it.")

def _validate_age(age: int | None) -> None:
    if age is not None and age < MIN_AGE:
        raise invalid(f'Exact adult age must be {MIN_AGE} or older — {age} cannot be saved.')

def _subject_class(category: str) -> str:
    return genres.subject_class((category or '').strip().lower())

def _validate_class_and_age(category: str, age: int | None) -> None:
    _validate_age(age)
    if age is not None and _subject_class(category) in genres.NON_PERSON_CLASSES:
        raise invalid(f'This setting casts no people, so its subjects carry no age at all — {age} cannot be saved. An age here means either a person in the wrong setting or a number invented to pass a check.')

@router.get('/cards')
def list_cards(category: str, conn: sqlite3.Connection=Depends(get_read_db), request: Request=None):
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    cards = rows(conn, 'SELECT * FROM cards WHERE category = ? AND archived = 0 ORDER BY created_at', (category,))
    return json_payload({'cards': [card_out(conn, c) for c in cards]}, request)

@router.post('/cards/export')
async def export_cards(body: CardExport):
    from ..services import export_tasks
    return await export_tasks.run(export_tasks.prepare_cards, body.category, tuple(body.ids))

@router.post('/cards', status_code=201)
def create_card(body: CardCreate, conn: sqlite3.Connection=Depends(get_db)):
    _validate_class_and_age(body.category, body.age)
    package_fields = entity_attributes.create_fields(body.category, 'card', body.attributes)
    card_id = new_id('card')
    ts = now_iso()
    conn.execute('INSERT INTO cards (id, category, subject_class, name, age, look, heritage, hair, hair_color, hair_length, hair_texture, hair_cut, hair_fringe, hair_worn, build, bust, char_class, gender, anchor, brief, tweak, tags, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (card_id, body.category, _subject_class(body.category), body.name, body.age, body.look, body.heritage, body.hair, body.hair_color, body.hair_length, body.hair_texture, body.hair_cut, body.hair_fringe, body.hair_worn, body.build, body.bust, body.char_class, body.gender, body.anchor, body.brief, body.tweak, json.dumps(body.tags), ts, ts))
    conn.execute('UPDATE cards SET attributes = ?, package_provenance = ? WHERE id = ?', (*package_fields.values(), card_id))
    conn.commit()
    return card_out(conn, _load_card(conn, card_id), full=True)

@router.get('/cards/{card_id}')
def get_card(card_id: str, conn: sqlite3.Connection=Depends(get_read_db), request: Request=None):
    return json_payload(card_out(conn, _load_card(conn, card_id), full=True), request)

@router.patch('/cards/{card_id}')
def patch_card(card_id: str, body: CardPatch, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    card = _load_card(conn, card_id)
    fields = body.model_dump(exclude_unset=True)
    fields.pop('base_rev', None)
    entity_attributes.patch_fields(card, card['category'], 'card', fields)
    if 'age' in fields:
        _validate_class_and_age(card['category'], fields['age'])
    if 'tags' in fields and fields['tags'] is not None:
        fields['tags'] = json.dumps(fields['tags'])
    for column in soul_service.SLOT_COLUMNS:
        if fields.get(column) is not None:
            fields[column] = json.dumps(fields[column], ensure_ascii=False)
    out = apply_patch(conn, 'cards', card, body.base_rev, fields, lambda c, row: card_out(c, row, full=True))
    return out

@router.delete('/cards/{card_id}')
def archive_card(card_id: str, conn: sqlite3.Connection=Depends(get_db)):
    card = _load_card(conn, card_id)
    outfit_count = one(conn, 'SELECT COUNT(*) AS n FROM outfits WHERE card_id = ?', (card_id,))['n']
    cast_count = one(conn, 'SELECT COUNT(*) AS n FROM scene_cast WHERE card_id = ?', (card_id,))['n']
    conn.execute('UPDATE cards SET archived = 1, rev = rev + 1, updated_at = ? WHERE id = ?', (now_iso(), card_id))
    conn.commit()
    return {'archived': True, 'cascade': f"{card['name']} archived. {outfit_count} outfit(s) kept on the card. " + (f'{cast_count} set(s) still list them — each will flag the gap and offer to rebuild without them.' if cast_count else 'No set used them.') + ' Renders and history stay.'}

@router.post('/cards/{card_id}/write', status_code=202)
def write_card(card_id: str, body: WriteRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    card = _require_castable(conn, card_id)
    label = f'Card · {job_subject(card)} — ' + ('fill empty' if body.mode == 'fill_empty' else 'REWRITE')
    job = pools.enqueue(conn, 'writer', 'card_write', label, 'card', card_id, {'mode': body.mode, 'base_rev': card['rev']}, card_id=card_id)
    return {'job': job}

@router.put('/cards/{card_id}/recipe')
def set_card_recipe(card_id: str, body: RecipePut, conn: sqlite3.Connection=Depends(get_db)):
    card = _load_card(conn, card_id)
    recipe_id = (body.recipe_id or '').strip()
    if recipe_id:
        from .. import recipe_bank
        try:
            recipe_id = recipe_bank.validate_for_pack(card['category'], recipe_id, conn)
        except recipe_bank.RecipeBankError as exc:
            raise invalid(str(exc)) from exc
        if recipe_bank.is_reference_recipe(recipe_id, conn):
            raise invalid(f"Recipe {recipe_id!r} renders from a reference picture and applies to a set's shots only; it cannot be a subject's own recipe, which its portrait and plates inherit. Pin it on a set instead.")
    conn.execute('UPDATE cards SET recipe_id = ?, updated_at = ? WHERE id = ?', (recipe_id, now_iso(), card['id']))
    conn.commit()
    return card_out(conn, _load_card(conn, card_id), full=True)

@router.post('/cards/{card_id}/produce', status_code=202)
def produce_card(card_id: str, body: CardProduceRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or CardProduceRequest()
    "The brief dialog's one action: save the brief, then run the whole chain.\n\n    brief → fields → prompt → portrait, as a single queued chain.\n\n    Defaults to `fill_empty`: fields the operator already picked are kept and\n    handed to the writer as context, and only the blanks get filled. This used\n    to default to `rewrite`, which discarded every hand-picked value the moment\n    the brief ran. `rewrite` remains available for a deliberate re-cast.\n\n    THE LAB CARD-WRITER SWITCH (2026-10-04). `writer_model` names one entry of the\n    configured lab writer list (`lab_writers.resolve`) or the default. It is\n    decided FIRST, before the brief is saved, so a name off the list is a 400 that\n    wrote nothing. A lab choice rides the `card_write` payload, and every job the\n    chain queues carries it on. Absent, the payload is byte for byte what it was.\n    "
    try:
        writer_model = lab_writers.resolve(body.writer_model)
        if body.writer_model is None:
            writer_model = lab_writers.card_default()
    except lab_writers.UnknownWriter as exc:
        raise bad_request(f'writer_model refused: {exc}') from exc
    card = _load_card(conn, card_id)
    active = one(conn, "SELECT * FROM jobs WHERE state IN ('queued', 'running') AND target_type = 'card' AND target_id = ? ORDER BY created_at LIMIT 1", (card_id,))
    if active is not None:
        _refuse_absorbing_writer(active, writer_model, saved=False)
    if body.brief is not None and body.brief != card['brief']:
        if body.base_rev is None:
            raise invalid('Changing the brief requires base_rev.')
        cur = conn.execute('UPDATE cards SET brief = ?, rev = rev + 1, updated_at = ? WHERE id = ? AND rev = ?', (body.brief, now_iso(), card_id, body.base_rev))
        if cur.rowcount != 1:
            conn.rollback()
            raise conflict('This card changed while you were editing the brief — nothing overwritten.', server=card_out(conn, _load_card(conn, card_id), full=True))
        conn.commit()
        card = _load_card(conn, card_id)
    _require_castable(conn, card_id)
    label = f'Card · {job_subject(card)} — ' + ('fill empty' if body.mode == 'fill_empty' else 'REWRITE')
    payload = {'mode': body.mode, 'base_rev': card['rev'], 'and_prompt': True, 'and_render': body.and_render}
    if writer_model:
        payload[lab_writers.PAYLOAD_KEY] = writer_model
    job = pools.enqueue(conn, 'writer', 'card_write', label, 'card', card_id, payload, card_id=card_id)
    if job.get('deduped'):
        _refuse_absorbing_writer(job, writer_model, saved=True)
    return {'job': job, 'card': card_out(conn, card, full=True)}

def _refuse_absorbing_writer(job: dict, writer_model: str, *, saved: bool) -> None:
    try:
        queued_with = json.loads(job.get('payload') or '{}').get(lab_writers.PAYLOAD_KEY) or ''
    except (TypeError, ValueError, AttributeError):
        queued_with = ''
    if queued_with == writer_model:
        return
    kind = str(job.get('kind') or 'job')
    runs = f"It was queued with writer {queued_with or 'default'!r}." if kind in lab_writers.CARD_CHAIN_KINDS else 'It runs no writer.'
    outcome = 'The brief was saved. Nothing new was queued.' if saved else 'Nothing was saved or queued.'
    raise conflict(f"A {kind} job is already active on this card. {runs} This press asked for writer {writer_model or 'default'!r} and would be absorbed by it. {outcome} Wait for it to finish, then press again.", server={'job': job})

@router.post('/cards/{card_id}/write-prompt', status_code=202)
def write_card_prompt(card_id: str, body: PromptRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or PromptRequest()
    try:
        writer_model = lab_writers.resolve(body.writer_model)
    except lab_writers.UnknownWriter as exc:
        raise bad_request(f'writer_model refused: {exc}') from exc
    card = _require_castable(conn, card_id)
    pending = one(conn, "SELECT * FROM jobs WHERE kind = 'card_prompt' AND target_type = 'card' AND target_id = ? AND state = 'queued' ORDER BY created_at LIMIT 1", (card_id,))
    if pending is not None:
        pending['deduped'] = True
        return {'job': pending}
    payload = {'and_render': body.and_render, 'base_rev': card['rev'], 'seed': body.seed}
    if writer_model:
        payload[lab_writers.PAYLOAD_KEY] = writer_model
    variant = (body.prompt_variant or '').strip()
    if variant:
        if genres.prompt_variant(card['category'], 'card_prompt', variant) is None:
            raise bad_request(f'prompt_variant refused: this setting declares no card_prompt variant {variant!r}')
        payload['prompt_variant'] = variant
    job = pools.enqueue(conn, 'writer', 'card_prompt', f'Prompt · {job_subject(card)}', 'card', card_id, payload, card_id=card_id, dedupe=False)
    return {'job': job}

@router.post('/cards/{card_id}/render-portrait', status_code=202)
def render_portrait(card_id: str, body: RenderRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or RenderRequest()
    card = _require_castable(conn, card_id)
    if not card['prompt'].strip():
        raise invalid('This card has no prompt yet — write the brief first, or use Generate.')
    _require_pack_pins(card['category'], body, conn)
    label = f'Portrait · {job_subject(card)}'
    asked_for_something_specific = any((v is not None for v in (body.seed, body.recipe_id, body.comfy_recipe_id)))
    job = pools.enqueue(conn, 'render', 'portrait_render', label, 'card', card_id, {'seed': body.seed, 'recipe_id': body.recipe_id, 'comfy_recipe_id': body.comfy_recipe_id}, card_id=card_id, dedupe=not asked_for_something_specific)
    return {'job': job}

def _pieces_json(pieces, genre: str | None=None, look_material: str='') -> str:
    if not pieces:
        return ''
    options = genres.piece_materials(genre)
    built: list[dict] = []
    rejected: list[str] = []
    for piece in pieces:
        item = {'garment': piece.garment, 'color': piece.color}
        stated = (piece.material or '').strip()
        if stated:
            matched = prompt_rules.match_material_option(stated, options)
            if not matched:
                rejected.append(f"{piece.garment or 'a piece'}: {stated!r}")
            elif not prompt_rules.same_material(matched, look_material):
                item['material'] = matched
        built.append(item)
    if rejected:
        if options:
            message = "A piece's material must be one of this setting's piece materials; not accepted: " + '; '.join(rejected)
        else:
            message = 'This setting keeps one material for the whole look, so a piece cannot carry its own; not accepted: ' + '; '.join(rejected)
        raise invalid(message, {'pieces': rejected, 'allowed': options})
    return json.dumps(built)

@router.post('/cards/{card_id}/outfits', status_code=201)
def create_outfit(card_id: str, body: OutfitCreate, conn: sqlite3.Connection=Depends(get_db)):
    card = _load_card(conn, card_id)
    outfit_id = outfit_rows.insert_outfit(conn, card, {column: getattr(body, column) for column in outfit_rows.TEXT_COLUMNS}, pieces=_pieces_json(body.pieces, card['category'], body.material), attributes=body.attributes)
    conn.commit()
    return outfit_out(conn, _load_outfit(conn, outfit_id))

@router.post('/cards/{card_id}/looks', status_code=202)
def deal_a_look(card_id: str, body: LookDealRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    from ..services import casting_deal
    body = body or LookDealRequest()
    card = _require_castable(conn, card_id)
    looks = genres.casting_looks(card['category'])
    decl = genres.casting(card['category'], 'card_looks')
    if not looks or not decl or (not looks.get('slots')):
        raise bad_request('This setting deals no looks.')
    slots = {s.get('key'): s for s in looks['slots'] if isinstance(s, dict)}
    if body.slot is not None and body.slot not in slots:
        raise bad_request(f"slot {body.slot!r} is not one of this setting's look slots.")
    if body.theme is not None:
        home = [key for key, slot in slots.items() if any((isinstance(t, dict) and t.get('name') == body.theme for t in slot.get('themes') or []))]
        if not home:
            raise bad_request(f"theme {body.theme!r} is not one of this setting's look themes.")
        if body.slot is not None and body.slot not in home:
            raise bad_request(f'theme {body.theme!r} is not a theme of slot {body.slot!r}.')
    styling = {i['key'] for i in casting_deal.accent_items(decl) if i.get('kind') == 'styling' and (not i.get('retired'))}
    stray = [k for k in body.accents if k not in styling]
    if stray or len(set(body.accents)) != len(body.accents):
        raise bad_request(f'accents must be distinct styling details of this setting; refused {stray}.')
    single: dict = {'slot': body.slot, 'theme': body.theme, 'accents': list(body.accents)}
    if body.palette is not None or body.otype is not None or body.choose:
        slot_key = body.slot or (home[0] if body.theme is not None else None)
        entry = casting_deal.designer_entry(looks, slot_key, body.theme) if slot_key else None
        if entry is None:
            raise bad_request('A palette, a garment type or a chip needs a theme or a slot the wardrobe designer shows.')
        if body.palette is not None:
            if isinstance(body.palette, bool) or not 0 <= body.palette < len(entry['palettes']):
                raise bad_request(f"palette {body.palette!r} is not one of this choice's palettes.")
            single['palette'] = body.palette
        if body.otype is not None:
            if body.otype not in entry['otypes']:
                raise bad_request(f"otype {body.otype!r} is not one of this choice's garment types.")
            single['otype'] = body.otype
        if body.choose:
            off = {a: v for a, v in body.choose.items() if v not in (entry['hands'].get(a) or [])}
            if off:
                raise bad_request(f'choose holds options this choice does not offer: {off}.')
            single['choose'] = dict(body.choose)
        single['slot'] = slot_key
    job = pools.enqueue(conn, 'writer', 'card_looks', f'Look · {job_subject(card)}', 'card', card_id, {'single': single, 'and_render': True}, card_id=card_id, dedupe=False)
    return {'job': job}

@router.get('/cards/{card_id}/looks/picker')
def look_picker(card_id: str, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import look_picker as picker
    card = _require_castable(conn, card_id)
    served = picker.view(conn, card)
    if served is None:
        raise bad_request('This setting has no look picker.')
    return served

@router.post('/cards/{card_id}/looks/pick', status_code=202)
def pick_a_look(card_id: str, body: LookPickRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    from ..services import look_picker as picker
    card = _require_castable(conn, card_id)
    pick, why = picker.check_pick(card, body.model_dump())
    if pick is None:
        raise bad_request(why)
    job = pools.enqueue(conn, 'writer', 'card_looks', f'Look · {job_subject(card)}', 'card', card_id, {'single': {'pick': pick}, 'and_render': True}, card_id=card_id, dedupe=False)
    return {'job': job}

@router.post('/cards/{card_id}/looks/plan')
async def plan_a_wardrobe(card_id: str, body: LookPlanRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    from ..services import look_picker as picker
    card = _require_castable(conn, card_id)
    context, why = picker.plan_context(card, body.brief)
    if context is None:
        raise bad_request(why)
    plan = picker.check_plan(context, await pools._write('look_plan', context))
    if plan is None:
        raise HTTPException(status_code=502, detail='The writer planned no look from this brief.')
    return plan

def _designer(category: str) -> tuple[dict, dict, dict]:
    looks = genres.casting_looks(category)
    decl = genres.casting(category, 'card_looks')
    view = genres.designer_view(genres.pack(category).get('casting') or {}) if looks else None
    if not looks or not decl or (not view):
        raise bad_request('This setting has no wardrobe designer.')
    return (looks, decl, view)

@router.get('/looks/previews')
def designer_previews(category: str, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import designer
    if not genres.exists(category):
        raise bad_request(f'unknown setting {category!r}')
    looks, _decl, view = _designer(category)
    return designer.previews(conn, category, view, looks)

@router.post('/looks/designer/{category}/house')
def designer_house(category: str, body: DesignerHouseRequest, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import app_settings, casting_deal, designer
    if not genres.exists(category):
        raise bad_request(f'unknown setting {category!r}')
    looks, _decl, _view = _designer(category)
    card = _require_castable(conn, body.card_id)
    if card['category'] != category:
        raise bad_request('That card belongs to another setting.')
    if card['archived']:
        raise bad_request('An archived card cannot be the wardrobe model.')
    lane = casting_deal.parse(card['casting']).get('lane')
    if lane not in (looks.get('otypes_by_lane') or {}):
        raise bad_request('This card was cast before looks could be dealt to it, so it cannot be the wardrobe model. Pick a card made with the New dialog.')
    app_settings.set(conn, designer.house_key(category), card['id'])
    conn.commit()
    return {'house': {'card_id': card['id'], 'name': card['name']}}

@router.delete('/looks/designer/{category}/house')
def designer_house_clear(category: str, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import app_settings, designer
    if not genres.exists(category):
        raise bad_request(f'unknown setting {category!r}')
    cleared = app_settings.clear(conn, designer.house_key(category))
    conn.commit()
    return {'cleared': cleared}

@router.post('/looks/previews/{category}', status_code=202)
def designer_render(category: str, body: DesignerPreviewRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    from ..services import designer
    if not genres.exists(category):
        raise bad_request(f'unknown setting {category!r}')
    looks, _decl, view = _designer(category)
    house = designer.house_card_id(conn, category)
    if not house:
        raise bad_request('Name a wardrobe model first.')
    card = _require_castable(conn, house)
    if card['archived']:
        raise bad_request('The wardrobe model is archived.')
    known = {(e['slot'], e.get('theme') or '', e.get('otype') or '') for e in designer.entries(view)}
    asked = [(e.get('slot', ''), e.get('theme', ''), e.get('otype', '')) for e in body.entries]
    if not asked or len(asked) > 16 or len(set(asked)) != len(asked) or set(asked) - known:
        raise bad_request("entries must be 1 to 16 distinct tiles of this setting's designer.")
    state = {(e['slot'], e.get('theme') or '', e.get('otype') or ''): e['state'] for e in designer.previews(conn, category, view, looks)['entries']}
    todo = [a for a in asked if state.get(a) == 'none']
    if body.confirm_count != len(todo):
        raise conflict(f'{len(todo)} of these tiles need a picture now, not {body.confirm_count}. Nothing was queued.')
    jobs = []
    for slot, theme, otype in todo:
        single: dict = {'slot': slot, 'theme': theme or None, 'accents': [], 'palette': 0}
        if otype:
            single['otype'] = otype
        jobs.append(pools.enqueue(conn, 'writer', 'card_looks', f'Look · {job_subject(card)}', 'card', house, {'single': single, 'and_render': True}, card_id=house, dedupe=False))
    return {'queued': len(jobs)}

@router.get('/outfits/{outfit_id}')
def get_outfit(outfit_id: str, conn: sqlite3.Connection=Depends(get_db)):
    return outfit_out(conn, _load_outfit(conn, outfit_id))

@router.patch('/outfits/{outfit_id}')
def patch_outfit(outfit_id: str, body: OutfitPatch, conn: sqlite3.Connection=Depends(get_db)):
    outfit = _load_outfit(conn, outfit_id)
    fields = body.model_dump(exclude_unset=True)
    fields.pop('base_rev', None)
    card = _load_card(conn, outfit['card_id'])
    entity_attributes.patch_fields(outfit, card['category'], 'outfit', fields)
    if 'pieces' in fields and fields['pieces'] is not None:
        look = fields['material'] if 'material' in fields and fields['material'] is not None else outfit['material']
        fields['pieces'] = _pieces_json(body.pieces, card['category'], look or '')
    return apply_patch(conn, 'outfits', outfit, body.base_rev, fields, outfit_out)
_SHEET_TEXT_KEYS = ('weapon', 'stare', 'mouth', 'atmosphere', 'world')
_SHEET_NESTED_KEYS = {'element': ('substance', 'motion', 'motion_near'), 'palette': ('field', 'accent')}

@router.patch('/outfits/{outfit_id}/key_art')
def patch_outfit_key_art(outfit_id: str, body: dict, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import key_art
    outfit = _load_outfit(conn, outfit_id)
    card = _load_card(conn, outfit['card_id'])
    if not key_art.declared(card['category']):
        raise invalid('This setting composes no key art.')
    read = outfit.get('key_art') or '{}'
    if str(body.get('base') or '') != read:
        raise conflict('The sheet changed since it was opened. Nothing was saved.', server=outfit_out(conn, outfit))
    old = key_art.parse_sheet(read)
    if not key_art.is_written(old):
        raise invalid('This look has no sheet yet. Write the outfit first.')
    new = json.loads(json.dumps(old))
    for key in _SHEET_TEXT_KEYS:
        if key in body:
            new[key] = key_art._clause(body[key])
    for block, keys in _SHEET_NESTED_KEYS.items():
        for key in keys:
            if isinstance(body.get(block), dict) and key in body[block]:
                new.setdefault(block, {})[key] = key_art._clause(body[block][key])
    before = set(key_art.sheet_problems(old, outfit, card['category']))
    added = [p for p in key_art.sheet_problems(new, outfit, card['category']) if p not in before]
    if added:
        raise invalid('The sheet was not saved: ' + ' '.join(added), detail=added)
    cur = conn.execute('UPDATE outfits SET key_art = ? WHERE id = ? AND key_art = ?', (key_art.dump_sheet(new), outfit_id, read))
    if cur.rowcount != 1:
        conn.rollback()
        raise conflict('The sheet changed while it was being saved. Nothing was saved.', server=outfit_out(conn, _load_outfit(conn, outfit_id)))
    conn.commit()
    return outfit_out(conn, _load_outfit(conn, outfit_id))

@router.delete('/outfits/{outfit_id}')
def archive_outfit(outfit_id: str, conn: sqlite3.Connection=Depends(get_db)):
    outfit = _load_outfit(conn, outfit_id)
    cast_uses = one(conn, 'SELECT COUNT(*) AS n FROM scene_cast WHERE outfit_id = ?', (outfit_id,))['n']
    conn.execute('UPDATE outfits SET archived = 1, rev = rev + 1, updated_at = ? WHERE id = ?', (now_iso(), outfit_id))
    conn.commit()
    label = f"'{outfit['name']}'" if outfit['name'] else 'That unnamed piece'
    return {'archived': True, 'cascade': f'{label} archived. ' + (f'{cast_uses} set(s) still wear it — each will flag the gap so you can pick another outfit or rebuild without it.' if cast_uses else 'No set used it.') + ' Existing renders keep their prompt snapshots.'}

@router.post('/outfits/{outfit_id}/write', status_code=202)
def write_outfit(outfit_id: str, body: WriteRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    outfit = _load_outfit(conn, outfit_id)
    card = _require_castable(conn, outfit['card_id'])
    label = f"Outfit · {outfit['name'] or 'untitled'} ({job_subject(card)}) — " + ('fill empty' if body.mode == 'fill_empty' else 'REWRITE')
    job = pools.enqueue(conn, 'writer', 'outfit_write', label, 'outfit', outfit_id, {'mode': body.mode, 'base_rev': outfit['rev']}, card_id=outfit['card_id'])
    return {'job': job}

@router.post('/outfits/{outfit_id}/produce', status_code=202)
def produce_outfit(outfit_id: str, body: CardProduceRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or CardProduceRequest()
    try:
        writer_model = lab_writers.resolve(body.writer_model)
    except lab_writers.UnknownWriter as exc:
        raise bad_request(f'writer_model refused: {exc}') from exc
    outfit = _load_outfit(conn, outfit_id)
    if body.brief is not None and body.brief != outfit['brief']:
        if body.base_rev is None:
            raise invalid('Changing the brief requires base_rev.')
        cur = conn.execute('UPDATE outfits SET brief = ?, rev = rev + 1, updated_at = ? WHERE id = ? AND rev = ?', (body.brief, now_iso(), outfit_id, body.base_rev))
        if cur.rowcount != 1:
            conn.rollback()
            raise conflict('This outfit changed while you were editing the brief — nothing overwritten.', server=outfit_out(conn, _load_outfit(conn, outfit_id)))
        conn.commit()
        outfit = _load_outfit(conn, outfit_id)
    card = _require_castable(conn, outfit['card_id'])
    label = f"Outfit · {outfit['name'] or 'untitled'} ({job_subject(card)}) — " + ('fill empty' if body.mode == 'fill_empty' else 'REWRITE')
    payload = {'mode': body.mode, 'base_rev': outfit['rev'], 'and_prompt': True, 'and_render': body.and_render}
    if writer_model:
        payload[lab_writers.PAYLOAD_KEY] = writer_model
    job = pools.enqueue(conn, 'writer', 'outfit_write', label, 'outfit', outfit_id, payload, card_id=outfit['card_id'])
    return {'job': job, 'outfit': outfit_out(conn, outfit)}

@router.post('/outfits/{outfit_id}/write-prompt', status_code=202)
def write_outfit_prompt(outfit_id: str, body: PromptRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or PromptRequest()
    try:
        writer_model = lab_writers.resolve(body.writer_model)
    except lab_writers.UnknownWriter as exc:
        raise bad_request(f'writer_model refused: {exc}') from exc
    outfit = _load_outfit(conn, outfit_id)
    _require_castable(conn, outfit['card_id'])
    payload = {'and_render': body.and_render, 'base_rev': outfit['rev'], 'seed': body.seed}
    if writer_model:
        payload[lab_writers.PAYLOAD_KEY] = writer_model
    job = pools.enqueue(conn, 'writer', 'outfit_prompt', f"Prompt · {outfit['name'] or 'untitled'}", 'outfit', outfit_id, payload, card_id=outfit['card_id'])
    return {'job': job}

@router.post('/outfits/{outfit_id}/render-plate', status_code=202)
def render_outfit_plate(outfit_id: str, body: RenderRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or RenderRequest()
    outfit = _load_outfit(conn, outfit_id)
    owner = _require_castable(conn, outfit['card_id'])
    if not outfit['prompt'].strip():
        raise invalid('This outfit has no prompt yet — write the brief first, or use Generate.')
    _require_pack_pins(owner['category'], body, conn)
    label = f"Plate · {outfit['name'] or 'untitled'}"
    asked_for_something_specific = any((v is not None for v in (body.seed, body.recipe_id, body.comfy_recipe_id)))
    job = pools.enqueue(conn, 'render', 'outfit_render', label, 'outfit', outfit_id, {'seed': body.seed, 'recipe_id': body.recipe_id, 'comfy_recipe_id': body.comfy_recipe_id}, card_id=outfit['card_id'], dedupe=not asked_for_something_specific)
    return {'job': job}

@router.post('/cards/{card_id}/adopt-package')
def adopt_card_package(card_id: str, body: PackageAdopt, conn: sqlite3.Connection=Depends(get_db)):
    card = _load_card(conn, card_id)
    fields = entity_attributes.adoption_fields(card, card['category'], 'card', body.attributes)
    return apply_patch(conn, 'cards', card, body.base_rev, fields, lambda c, row: card_out(c, row, full=True))

@router.post('/outfits/{outfit_id}/adopt-package')
def adopt_outfit_package(outfit_id: str, body: PackageAdopt, conn: sqlite3.Connection=Depends(get_db)):
    outfit = _load_outfit(conn, outfit_id)
    card = _load_card(conn, outfit['card_id'])
    fields = entity_attributes.adoption_fields(outfit, card['category'], 'outfit', body.attributes)
    return apply_patch(conn, 'outfits', outfit, body.base_rev, fields, outfit_out)
