from __future__ import annotations
import json
import base64
import hashlib
import unicodedata
import sqlite3
from collections import Counter
from typing import Callable
from fastapi import APIRouter, Depends, Request
from ..db import new_id, now_iso, one, rows
from ..deps import get_db, get_read_db, get_pools
from ..errors import age_gate as age_gate_error
from ..errors import bad_request, conflict, invalid, not_found
from ..patching import apply_patch
from ..schemas import CastPut, ImageCreate, LocationCreate, LocationPatch, PackageAdopt, ProduceRequest, RecipePut, Relocate, SceneCreate, SceneDuplicate, SceneFromFrames, SceneIds, SceneMerge, ScenePatch, SceneVersion, StarPut, StoryBeatsPut
from ..serial import image_out, prefetch_images, prefetch_scene_jobs, prefetch_scenes, scene_out
from ..services import entity_attributes
from ..services import age_gate, assembly, prompt_rules, revise_notes, spec_check, story
from ..services import decks as decks_service
from ..services.jobs import JobPools, active_job_for, keep_brief_record, set_chosen_signature
from .. import genres
from .images import validate_cast_override
from ..serving import json_payload
router = APIRouter()

def _load_scene(conn: sqlite3.Connection, scene_id: str) -> dict:
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene_id,))
    if scene is None:
        raise not_found('Scene')
    return scene

def _search_fold(value: str) -> str:
    return ''.join((char for char in unicodedata.normalize('NFD', value.lower()) if not '̀' <= char <= 'ͯ'))

def _scene_selection(conn: sqlite3.Connection, category: str, cast: str, q: str, starred: bool, render_state: str) -> tuple[str, list]:
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    if render_state not in ('all', 'unfinished', 'unstarted'):
        raise invalid('render_state must be all, unfinished, or unstarted.')
    sql = "WITH image_counts AS (\n        SELECT i.scene_id, COUNT(*) AS image_count,\n               SUM(CASE WHEN TRIM(i.prompt) != '' THEN 1 ELSE 0 END) AS prompt_ready_count,\n               SUM(CASE WHEN ir.latest_render IS NOT NULL THEN 1 ELSE 0 END) AS rendered_count,\n               MAX(ir.latest_render) AS latest_render\n        FROM images i LEFT JOIN (\n            SELECT subject_id, MAX(created_at) AS latest_render FROM renders\n            WHERE subject_type = 'image' GROUP BY subject_id\n        ) ir ON ir.subject_id = i.id GROUP BY i.scene_id\n    ), selected AS (\n        SELECT s.*, COALESCE(ic.image_count, 0) AS _image_count,\n               COALESCE(ic.prompt_ready_count, 0) AS _prompt_ready_count,\n               COALESCE(ic.rendered_count, 0) AS _rendered_count, ic.latest_render,\n               MAX(COALESCE(ic.latest_render, ''), s.created_at) AS sort_key\n        FROM scenes s LEFT JOIN image_counts ic ON ic.scene_id = s.id\n        WHERE s.category = ? AND s.archived = 0\n    ) SELECT * FROM selected s WHERE 1=1"
    params: list = [category]
    cast_ids = list(dict.fromkeys((part for part in cast.split(',') if part)))
    if len(cast_ids) > 200:
        raise invalid('At most 200 cast IDs may be filtered at once.')
    if cast_ids:
        sql += ' AND EXISTS (SELECT 1 FROM scene_cast sc WHERE sc.scene_id=s.id AND sc.card_id IN (' + ','.join(('?' for _ in cast_ids)) + '))'
        params.extend(cast_ids)
    if starred:
        sql += ' AND s.starred = 1'
    if render_state == 'unstarted':
        sql += ' AND s._rendered_count = 0'
    elif render_state == 'unfinished':
        sql += ' AND (s._rendered_count = 0 OR s._rendered_count < s._image_count)'
    if len(q) > 1000:
        raise invalid('Search text is limited to 1000 characters.')
    if q.strip():
        conn.create_function('search_fold', 1, _search_fold, deterministic=True)
        haystack = "search_fold(COALESCE(s.title,'') || ' ' || COALESCE(s.direction,'') || ' ' ||\n            COALESCE(s.brief,'') || ' ' || COALESCE(s.notes,'') || ' ' || COALESCE(s.style,'') ||\n            ' ' || s.set_no || ' #' || s.set_no || ' ' ||\n            COALESCE((SELECT GROUP_CONCAT(l.name, ' ') FROM locations l WHERE l.scene_id=s.id),'') || ' ' ||\n            COALESCE((SELECT GROUP_CONCAT(c.name || ' ' || COALESCE(o.name,''), ' ')\n              FROM scene_cast sc JOIN cards c ON c.id=sc.card_id LEFT JOIN outfits o ON o.id=sc.outfit_id\n              WHERE sc.scene_id=s.id),''))"
        for word in _search_fold(q.strip()).split():
            sql += ' AND instr(' + haystack + ', ?) > 0'
            params.append(word)
    return (sql, params)

@router.get('/scenes')
def list_scenes(category: str, summary: bool=False, limit: int | None=None, cursor: str | None=None, cast: str='', q: str='', starred: bool=False, render_state: str='all', index: bool=False, conn: sqlite3.Connection=Depends(get_read_db), request: Request=None):
    if limit is not None and (not 1 <= limit <= 200):
        raise invalid('limit must be between 1 and 200.')
    if cursor and limit is None:
        raise invalid('A cursor requires a page limit.')
    sql, params = _scene_selection(conn, category, cast, q, starred, render_state)
    fingerprint = hashlib.sha256(json.dumps([category, cast, q, starred, render_state]).encode()).hexdigest()[:16]
    total = one(conn, 'SELECT COUNT(*) AS n FROM (' + sql + ')', tuple(params))['n'] if limit is not None else None
    if cursor:
        try:
            decoded = json.loads(base64.urlsafe_b64decode(cursor + '=' * (-len(cursor) % 4)))
            sort_key, scene_id, scope = decoded
            if not all((isinstance(value, str) for value in decoded)) or scope != fingerprint:
                raise ValueError
        except (ValueError, TypeError, UnicodeError):
            raise invalid('The scene cursor is malformed or belongs to different filters.')
        sql += ' AND (s.sort_key < ? OR (s.sort_key = ? AND s.id < ?))'
        params.extend([sort_key, sort_key, scene_id])
    sql += ' ORDER BY s.sort_key DESC, s.id DESC'
    if limit:
        sql += ' LIMIT ?'
        params.append(limit + 1)
    if index:
        columns = [row['name'] for row in rows(conn, 'PRAGMA table_info(scenes)') if row['name'] not in {'package_provenance', 'package_history', 'deck_draws'}]
        identity = "(SELECT json_object('identity', json_extract(p.package_provenance, '$.identity')) FROM scenes p WHERE p.id = o.id AND COALESCE(p.attributes, '') NOT IN ('', '{}')) AS package_provenance"
        projection = ', '.join(columns + [identity, '_image_count', '_prompt_ready_count', '_rendered_count', 'latest_render', 'sort_key'])
        sql = 'SELECT ' + projection + ' FROM (' + sql + ') AS o'
    selected = rows(conn, sql, tuple(params))
    more = limit is not None and len(selected) > limit
    selected = selected[:limit] if limit else selected
    if total is None:
        total = len(selected)
    next_cursor = None
    if more and selected:
        last = selected[-1]
        next_cursor = base64.urlsafe_b64encode(json.dumps([last['sort_key'], last['id'], fingerprint]).encode()).decode().rstrip('=')
    bulk = prefetch_scenes(conn, [scene['id'] for scene in selected], index=index)
    result = [scene_out(conn, scene, bulk=bulk, summary=summary or index) for scene in selected]
    for scene in result:
        if index:
            scene.pop('attribute_schema', None)
            scene.pop('attributes', None)
            scene.pop('package_provenance', None)
            scene.pop('package_status', None)
        for key in ('sort_key', '_image_count', '_prompt_ready_count', '_rendered_count'):
            scene.pop(key, None)
    return json_payload({'scenes': result, 'total': total, 'next_cursor': next_cursor}, request)

def _style_and_rulebook(category: str, style: str | None, rulebook: str | None, vocab: dict) -> tuple[str, str]:
    typed = ' '.join((rulebook or '').split())
    named = (style or '').strip()
    if typed:
        return (genres.rulebook_name_for(category, typed), typed)
    if named:
        text = genres.rulebook_text(category, named)
        return (named, text or vocab['default_rulebook'])
    return (vocab['default_style'], vocab['default_rulebook'])

def _aspect_for_rulebook(category: str, style: str, asked: str | None, vocab: dict) -> str:
    if (asked or '').strip():
        return asked.strip()
    fixed = genres.rulebook_aspect(category, style)
    if fixed and fixed in (vocab.get('aspect_ratios') or []):
        return fixed
    return vocab['default_aspect_ratio']

@router.post('/scenes', status_code=201)
def create_scene(body: SceneCreate, conn: sqlite3.Connection=Depends(get_db)):
    package_fields = entity_attributes.create_fields(body.category, 'scene', body.attributes)
    vocab = genres.pack(body.category)
    scene_id = new_id('sc')
    ts = now_iso()
    conn.execute('INSERT INTO scenes (id, category, title, brief, direction, style, intensity, aspect_ratio, rulebook, progression, notes, target_count, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (scene_id, body.category, body.title, body.brief, body.direction, *_style_and_rulebook(body.category, body.style, body.rulebook, vocab)[:1], body.intensity, _aspect_for_rulebook(body.category, _style_and_rulebook(body.category, body.style, body.rulebook, vocab)[0], body.aspect_ratio, vocab), _style_and_rulebook(body.category, body.style, body.rulebook, vocab)[1], body.progression, body.notes, body.target_count, ts, ts))
    conn.execute("INSERT INTO locations (id, scene_id, name, description, position) VALUES (?, ?, ?, '', 0)", (new_id('loc'), scene_id, prompt_rules.PLACEHOLDER_LOCATION_NAME))
    conn.execute('UPDATE scenes SET attributes = ?, package_provenance = ? WHERE id = ?', (*package_fields.values(), scene_id))
    conn.commit()
    return scene_out(conn, _load_scene(conn, scene_id))

@router.get('/scenes/{scene_id}')
def get_scene(scene_id: str, conn: sqlite3.Connection=Depends(get_read_db), request: Request=None):
    return json_payload(scene_out(conn, _load_scene(conn, scene_id), receipt=True), request)

@router.patch('/scenes/{scene_id}')
def patch_scene(scene_id: str, body: ScenePatch, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    fields = body.model_dump(exclude_unset=True)
    fields.pop('base_rev', None)
    signature_set = 'signature' in fields
    chosen_signature = ''
    if signature_set:
        chosen_signature = (fields.pop('signature') or '').strip()
        legal = {s['key'] for s in genres.signatures(scene['category'])}
        if chosen_signature and chosen_signature not in legal:
            raise bad_request(f'signature refused: this setting declares no signature {chosen_signature!r}')
    if 'set_variant' in fields:
        name = (fields['set_variant'] or '').strip()
        known = {o['name'] for o in genres.set_variant_options(scene['category'])}
        if name and name not in known:
            raise bad_request(f'set_variant refused: this setting declares no set variant {name!r}')
        fields['set_variant'] = name
    entity_attributes.patch_fields(scene, scene['category'], 'scene', fields)
    if 'style' in fields or 'rulebook' in fields:
        _before = scene['style']
        fields['style'], fields['rulebook'] = _style_and_rulebook(scene['category'], fields.get('style', scene['style']), fields.get('rulebook') if 'rulebook' in fields else None, genres.pack(scene['category']))
        if 'aspect_ratio' not in fields and fields['style'] != _before:
            fixed = genres.rulebook_aspect(scene['category'], fields['style'])
            if fixed and fixed in (genres.pack(scene['category']).get('aspect_ratios') or []):
                fields['aspect_ratio'] = fixed
    saved = apply_patch(conn, 'scenes', scene, body.base_rev, fields, scene_out)
    if signature_set:
        set_chosen_signature(conn, scene_id, chosen_signature)
        return scene_out(conn, _load_scene(conn, scene_id))
    return saved

@router.delete('/scenes/{scene_id}')
def archive_scene(scene_id: str, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    image_count = one(conn, 'SELECT COUNT(*) AS n FROM images WHERE scene_id = ?', (scene_id,))['n']
    conn.execute('UPDATE scenes SET archived = 1, rev = rev + 1, updated_at = ? WHERE id = ?', (now_iso(), scene_id))
    conn.commit()
    return {'archived': True, 'cascade': f"'{scene['title']}' archived with its {image_count} image(s). Renders and prompt history are kept; cards are untouched."}

@router.post('/scenes/bulk-archive')
def bulk_archive(body: SceneIds, conn: sqlite3.Connection=Depends(get_db)):
    ids = list(dict.fromkeys(body.ids))
    found = rows(conn, f"SELECT id, title, archived FROM scenes WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))
    live = [s for s in found if not s['archived']]
    if not live:
        raise invalid('Nothing to archive — those sets are gone already.')
    frames = one(conn, f"SELECT COUNT(*) AS n FROM renders r JOIN images i ON i.id = r.subject_id WHERE r.subject_type = 'image' AND i.scene_id IN ({','.join('?' * len(live))})", tuple((s['id'] for s in live)))['n']
    ts = now_iso()
    conn.executemany('UPDATE scenes SET archived = 1, rev = rev + 1, updated_at = ? WHERE id = ?', [(ts, s['id']) for s in live])
    conn.commit()
    return {'archived': len(live), 'skipped': len(ids) - len(live), 'cascade': f'{len(live)} set(s) archived with their {frames} frame(s). Renders and prompt history are kept; cards are untouched.'}

@router.post('/scenes/{scene_id}/merge')
def merge_scenes(scene_id: str, body: SceneMerge, conn: sqlite3.Connection=Depends(get_db)):
    master = _load_scene(conn, scene_id)
    if master['archived']:
        raise invalid('That set is archived — un-archive it before merging into it.')
    ids = [i for i in dict.fromkeys(body.source_ids) if i != scene_id]
    if not ids:
        raise invalid('Pick at least one other set to merge into this one.')
    sources = []
    for source_id in ids:
        source = _load_scene(conn, source_id)
        if source['category'] != master['category']:
            raise invalid(f"'{source['title']}' is a {source['category']} set and '{master['title']}' is {master['category']} — the two never share shots.")
        if source['archived']:
            continue
        sources.append(source)
    if not sources:
        raise invalid('Nothing to merge — those sets are archived already.')
    ts = now_iso()
    position = one(conn, 'SELECT COALESCE(MAX(position), -1) AS last FROM images WHERE scene_id = ?', (scene_id,))['last'] + 1
    moved = 0
    for source in sources:
        for image in rows(conn, 'SELECT id FROM images WHERE scene_id = ? ORDER BY position', (source['id'],)):
            conn.execute('UPDATE images SET scene_id = ?, position = ?, location_id = NULL, rev = rev + 1, updated_at = ? WHERE id = ?', (scene_id, position, ts, image['id']))
            position += 1
            moved += 1
        conn.execute('UPDATE scenes SET archived = 1, rev = rev + 1, updated_at = ? WHERE id = ?', (ts, source['id']))
    conn.commit()
    fresh = scene_out(conn, _load_scene(conn, scene_id))
    fresh['cascade'] = f"{moved} shot(s) from {len(sources)} set(s) moved into '{master['title']}', which now has {fresh['image_count']}. The emptied sets are archived; nothing was deleted."
    return fresh

@router.put('/scenes/{scene_id}/star')
def set_star(scene_id: str, body: StarPut, conn: sqlite3.Connection=Depends(get_db)):
    _load_scene(conn, scene_id)
    conn.execute('UPDATE scenes SET starred = ? WHERE id = ?', (1 if body.starred else 0, scene_id))
    conn.commit()
    return scene_out(conn, _load_scene(conn, scene_id))

@router.get('/scenes/{scene_id}/spec')
def get_spec(scene_id: str, conn: sqlite3.Connection=Depends(get_db)):
    _load_scene(conn, scene_id)
    return spec_check.spec_report_for_scene(conn, scene_id)

@router.get('/scenes/{scene_id}/beats')
def get_beats(scene_id: str, conn: sqlite3.Connection=Depends(get_db)):
    _load_scene(conn, scene_id)
    beats = story.beats(conn, scene_id)
    counts = {row['story_beat_id']: row['n'] for row in rows(conn, 'SELECT story_beat_id, COUNT(*) AS n FROM images WHERE scene_id = ? AND story_beat_id IS NOT NULL GROUP BY story_beat_id', (scene_id,))}
    unassigned = one(conn, 'SELECT COUNT(*) AS n FROM images WHERE scene_id = ? AND story_beat_id IS NULL', (scene_id,))['n']
    return {'beats': [{**b, 'frames': counts.get(b['id'], 0)} for b in beats], 'unassigned': unassigned}

@router.put('/scenes/{scene_id}/beats')
def put_beats(scene_id: str, body: StoryBeatsPut, conn: sqlite3.Connection=Depends(get_db)):
    _load_scene(conn, scene_id)
    try:
        made = story.set_beats(conn, scene_id, [b.model_dump() for b in body.beats])
    except story.StoryError as exc:
        raise invalid(str(exc)) from exc
    assigned = 0
    if body.assign and made:
        assigned = story.assign(conn, scene_id)
    return {'beats': made, 'assigned': assigned, 'message': f'{len(made)} beat(s).' + (f' {assigned} frame(s) spread across them.' if assigned else '')}

@router.post('/scenes/{scene_id}/beats/assign')
def assign_beats(scene_id: str, conn: sqlite3.Connection=Depends(get_db)):
    _load_scene(conn, scene_id)
    try:
        n = story.assign(conn, scene_id)
    except story.StoryError as exc:
        raise invalid(str(exc)) from exc
    return {'assigned': n, 'message': f'{n} frame(s) spread across the beats.'}

@router.put('/scenes/{scene_id}/cast')
def put_cast(scene_id: str, body: CastPut, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    if body.base_rev != scene['rev']:
        raise conflict('The scene changed while you were editing the cast — nothing overwritten.', server=scene_out(conn, scene))
    validated = []
    for member in body.cast:
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (member.card_id,))
        if card is None:
            raise not_found('Card')
        if card['category'] != scene['category']:
            raise invalid(f"{card['name']} belongs to the other category — Models and RPG never share cards.")
        if not age_gate.castable(card):
            raise age_gate_error(f"{card['name']} is held — no verified {age_gate.MIN_AGE}+ age on the card. It cannot join a cast.", card={'id': card['id'], 'name': card['name']})
        outfit_id = member.outfit_id
        if outfit_id is not None:
            outfit = one(conn, 'SELECT * FROM outfits WHERE id = ? AND card_id = ?', (outfit_id, card['id']))
            if outfit is None:
                raise invalid(f"Outfit does not belong to {card['name']}.")
        validated.append((member.card_id, outfit_id))
    conn.execute('DELETE FROM scene_cast WHERE scene_id = ?', (scene_id,))
    for position, (card_id, outfit_id) in enumerate(validated):
        conn.execute('INSERT INTO scene_cast (scene_id, card_id, outfit_id, position) VALUES (?, ?, ?, ?)', (scene_id, card_id, outfit_id, position))
    conn.execute('UPDATE scenes SET rev = rev + 1, updated_at = ? WHERE id = ?', (now_iso(), scene_id))
    conn.commit()
    return scene_out(conn, _load_scene(conn, scene_id))

@router.post('/scenes/{scene_id}/locations', status_code=201)
def create_location(scene_id: str, body: LocationCreate, conn: sqlite3.Connection=Depends(get_db)):
    _load_scene(conn, scene_id)
    position = one(conn, 'SELECT COALESCE(MAX(position) + 1, 0) AS p FROM locations WHERE scene_id = ?', (scene_id,))['p']
    location_id = new_id('loc')
    conn.execute('INSERT INTO locations (id, scene_id, name, description, position) VALUES (?, ?, ?, ?, ?)', (location_id, scene_id, body.name, body.description, position))
    conn.commit()
    return one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))

@router.get('/locations/{location_id}')
def get_location(location_id: str, conn: sqlite3.Connection=Depends(get_db)):
    location = one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))
    if location is None:
        raise not_found('Location')
    return location

@router.patch('/locations/{location_id}')
def patch_location(location_id: str, body: LocationPatch, conn: sqlite3.Connection=Depends(get_db)):
    location = one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))
    if location is None:
        raise not_found('Location')
    fields = body.model_dump(exclude_unset=True)
    fields.pop('base_rev', None)
    if body.base_rev != location['rev']:
        raise conflict('This location changed elsewhere — nothing overwritten.', server=location)
    if fields:
        sets = ', '.join((f'{k} = ?' for k in fields))
        cur = conn.execute(f'UPDATE locations SET {sets}, rev = rev + 1 WHERE id = ? AND rev = ?', (*fields.values(), location_id, body.base_rev))
        if cur.rowcount != 1:
            conn.rollback()
            raise conflict('This location changed while saving — nothing overwritten.', server=one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,)))
        conn.commit()
    return one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))

@router.delete('/locations/{location_id}')
def delete_location(location_id: str, conn: sqlite3.Connection=Depends(get_db)):
    location = one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))
    if location is None:
        raise not_found('Location')
    used = one(conn, 'SELECT COUNT(*) AS n FROM images WHERE location_id = ?', (location_id,))['n']
    conn.execute('DELETE FROM locations WHERE id = ?', (location_id,))
    conn.commit()
    return {'deleted': True, 'cascade': f"'{location['name']}' deleted; {used} image(s) fall back to the scene's first location."}

@router.post('/locations/{location_id}/write', status_code=202)
def write_location(location_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    location = one(conn, 'SELECT * FROM locations WHERE id = ?', (location_id,))
    if location is None:
        raise not_found('Location')
    label = f"Location · {location['name'] or 'unnamed'}"
    job = pools.enqueue(conn, 'writer', 'location_description', label, 'location', location_id, {'base_rev': location['rev']})
    return {'job': job}

@router.post('/scenes/{scene_id}/write-direction', status_code=202)
def write_direction(scene_id: str, body: ProduceRequest | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or ProduceRequest()
    scene = _load_scene(conn, scene_id)
    if body.brief is not None and body.brief != scene['brief']:
        if body.base_rev is None:
            raise invalid('Changing the brief requires base_rev.')
        cur = conn.execute('UPDATE scenes SET brief = ?, rev = rev + 1, updated_at = ? WHERE id = ? AND rev = ?', (body.brief, now_iso(), scene_id, body.base_rev))
        if cur.rowcount != 1:
            conn.rollback()
            raise conflict('This set changed while you were editing the brief — nothing overwritten.', server=scene_out(conn, _load_scene(conn, scene_id)))
        conn.commit()
        scene = _load_scene(conn, scene_id)
    discarded = one(conn, "SELECT COUNT(*) AS n FROM images WHERE scene_id = ? AND brief = ''", (scene_id,))['n']
    kept = one(conn, "SELECT COUNT(*) AS n FROM images WHERE scene_id = ? AND brief != ''", (scene_id,))['n']
    label = f"Set · {scene['title']} — from brief"
    job = pools.enqueue(conn, 'writer', 'scene_direction', label, 'scene', scene_id, {'base_rev': scene['rev'], 'and_produce': body.and_render, 'mode': body.mode})
    return {'job': job, 'scene': scene_out(conn, scene), 'cascade': f'Rebuilding the set — {discarded} planned shot(s) will be replaced' + (f', {kept} shot(s) you asked for kept' if kept else '') + '. Rendered images are kept in the gallery.' if discarded and body.and_render else None}

@router.put('/scenes/{scene_id}/recipe')
def set_scene_recipe(scene_id: str, body: RecipePut, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    recipe_id = (body.recipe_id or '').strip()
    if recipe_id:
        from .. import recipe_bank
        try:
            recipe_id = recipe_bank.validate_for_pack(scene['category'], recipe_id, conn)
        except recipe_bank.RecipeBankError as exc:
            raise invalid(str(exc)) from exc
    conn.execute('UPDATE scenes SET recipe_id = ?, updated_at = ? WHERE id = ?', (recipe_id, now_iso(), scene['id']))
    conn.commit()
    return scene_out(conn, _load_scene(conn, scene_id))

@router.post('/scenes/{scene_id}/prune-cast')
def prune_cast(scene_id: str, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    issues = age_gate.cast_issues(conn, scene_id)
    if not issues:
        return {'pruned': 0, 'cascade': 'Nothing to resolve — every cast member is live.'}
    dropped = [i for i in issues if i['kind'] == 'card_archived']
    undressed = [i for i in issues if i['kind'] == 'outfit_archived']
    for issue in dropped:
        conn.execute('DELETE FROM scene_cast WHERE scene_id = ? AND card_id = ?', (scene_id, issue['card_id']))
    for issue in undressed:
        conn.execute('UPDATE scene_cast SET outfit_id = NULL WHERE scene_id = ? AND card_id = ?', (scene_id, issue['card_id']))
    conn.execute('UPDATE scenes SET rev = rev + 1, updated_at = ? WHERE id = ?', (now_iso(), scene_id))
    conn.commit()
    parts = []
    if dropped:
        parts.append(f"removed {', '.join((i['card_name'] for i in dropped))}")
    if undressed:
        parts.append(f'cleared {len(undressed)} archived outfit selection(s)')
    return {'pruned': len(issues), 'scene': scene_out(conn, _load_scene(conn, scene_id)), 'cascade': f"Cast updated — {'; '.join(parts)}. Regenerate the set so the shots match the new cast."}

@router.post('/scenes/{scene_id}/stop')
def stop_set(scene_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    scene = _load_scene(conn, scene_id)
    cancelled = pools.cancel_scene_queue(conn, scene_id)
    total = sum(cancelled.values())
    return {'cancelled': total, 'by_lane': cancelled, 'scene': scene_out(conn, _load_scene(conn, scene['id'])), 'cascade': f"{total} job(s) cancelled — {cancelled.get('render', 0)} render(s), {cancelled.get('writer', 0)} prompt(s). Shots, prompts and frames are untouched; tweak the set and generate again." if total else 'Nothing was waiting — this set has no work in the queue.'}

@router.post('/scenes/{scene_id}/regenerate', status_code=202)
def regenerate_set(scene_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    scene = _load_scene(conn, scene_id)
    ok, msg = age_gate.check_scene_cast(conn, scene_id)
    if not ok:
        raise age_gate_error(msg)
    present, gap = age_gate.check_cast_present(conn, scene_id)
    if not present:
        raise invalid(f'{gap} Resolve the cast before generating.')
    kept = one(conn, "SELECT COUNT(*) AS n FROM images WHERE scene_id = ? AND brief != ''", (scene_id,))['n']
    discarded = pools._reset_set(conn, scene_id)
    job = pools.enqueue(conn, 'writer', 'scene_plan', f"Plan {scene['target_count']} beat(s) · {scene['title']}", 'scene', scene_id, {'produce': True}, dedupe=False)
    parts = []
    if discarded:
        parts.append(f'{discarded} planned shot(s) replaced')
    if kept:
        parts.append(f'{kept} shot(s) you asked for kept')
    return {'job': job, 'discarded': discarded, 'kept': kept, 'cascade': f"{'; '.join(parts)}. Rendered images are kept in the gallery." if parts else 'Planning a fresh set.'}

@router.post('/scenes/{scene_id}/export')
async def export_scene(scene_id: str):
    from ..services import export_tasks
    return await export_tasks.run(export_tasks.prepare_scene, scene_id)

@router.post('/scenes/{scene_id}/duplicate', status_code=201)
def duplicate_scene(scene_id: str, body: SceneDuplicate | None=None, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    body = body or SceneDuplicate()
    source = _load_scene(conn, scene_id)
    members = rows(conn, 'SELECT * FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene_id,))
    swap = _recast_map(conn, source, members, body.recast)
    moved = _relocate_map(conn, scene_id, body.relocate)
    aspect = _duplicate_aspect(source, body.aspect_ratio)
    now = now_iso()
    copy_id = new_id('scene')
    conn.execute('INSERT INTO scenes (id, category, title, brief, direction, style, intensity, aspect_ratio, rulebook, progression, notes, target_count, recipe_id, written_setup, archived, rev, created_at, updated_at, actions) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,1,?,?,?)', (copy_id, source['category'], _copy_title(source['title']), source['brief'], source['direction'], source['style'], source['intensity'], aspect, source['rulebook'], source['progression'], source['notes'], source['target_count'], source['recipe_id'], source['written_setup'], now, now, source['actions']))
    conn.execute('UPDATE scenes SET attributes = ?, package_provenance = ?, package_history = ? WHERE id = ?', (source.get('attributes') or '{}', source.get('package_provenance') or '{}', source.get('package_history') or '[]', copy_id))
    conn.execute('UPDATE scenes SET deck_draws = ? WHERE id = ?', (keep_brief_record(source.get('deck_draws'), decks_service.deal_record(source.get('deck_draws'))), copy_id))
    location_map: dict[str, str] = {}
    for loc in rows(conn, 'SELECT * FROM locations WHERE scene_id = ? ORDER BY position', (scene_id,)):
        loc_id = new_id('loc')
        location_map[loc['id']] = loc_id
        move = moved.get(loc['id'])
        name = move.name.strip() or loc['name'] if move else loc['name']
        description = move.description.strip() if move else loc['description']
        conn.execute('INSERT INTO locations (id, scene_id, name, description, position, rev) VALUES (?,?,?,?,?,1)', (loc_id, copy_id, name, description, loc['position']))
    beat_map: dict[str, str] = {}
    for beat in rows(conn, 'SELECT * FROM story_beats WHERE scene_id = ? ORDER BY position', (scene_id,)):
        beat_id = new_id('beat')
        beat_map[beat['id']] = beat_id
        conn.execute('INSERT INTO story_beats (id, scene_id, position, name, intent, composure, continuity, created_at) VALUES (?,?,?,?,?,?,?,?)', (beat_id, copy_id, beat['position'], beat['name'], beat['intent'], beat['composure'], beat['continuity'], now))
    dropped: list[str] = []
    for member in members:
        stand_in = swap.get(member['card_id'])
        card_id = stand_in['card_id'] if stand_in else member['card_id']
        outfit_id = stand_in['outfit_id'] if stand_in else member['outfit_id']
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,))
        if card is None or card['archived'] or (not age_gate.castable(card)):
            dropped.append(card['name'] if card is not None else card_id)
            continue
        conn.execute('INSERT INTO scene_cast (scene_id, card_id, outfit_id, position) VALUES (?,?,?,?)', (copy_id, card_id, outfit_id, member['position']))
    copied: list[tuple[str, int, str]] = []
    if body.mode == 'shots':
        copied = _copy_shots(conn, scene_id, copy_id, location_map, beat_map, swap, now)
    conn.commit()
    queued, held = _queue_the_copy(conn, pools, copy_id, _copy_title(source['title']), copied, dropped, render=body.renders(), rewrite=body.rewrite or bool(body.relocate), recast=bool(body.recast), relocated=bool(body.relocate), keep_notes=body.keep_notes, source_scene_of=lambda _source_image_id: source['id'])
    out = scene_out(conn, _load_scene(conn, copy_id), full=True)
    out['copied'] = len(copied)
    out['queued'] = queued
    out['held'] = held
    return out

@router.post('/scenes/{scene_id}/version', status_code=201)
def version_scene(scene_id: str, body: SceneVersion, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    source = _load_scene(conn, scene_id)
    kind = genres.set_versions(source['category']).get(body.kind)
    if kind is None:
        raise bad_request(f"{body.kind!r} is not one of this setting's set versions.")
    ok, msg = age_gate.check_scene_cast(conn, scene_id)
    if not ok:
        raise age_gate_error(msg)
    created = duplicate_scene(scene_id, SceneDuplicate(), conn, pools)
    copy_id = created['id']
    rungs = len(genres.ladder(source['category']).get('rungs') or []) or 4
    intensity = max(1, min(rungs, 4, int(source['intensity']) + int(kind['step'])))
    brief = genres.set_version_brief(kind, source)
    note = body.note.strip()
    if note:
        brief = f"{brief} {(note if note[-1] in '.!?' else note + '.')}"
    conn.execute('UPDATE scenes SET brief = ?, intensity = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (brief, intensity, now_iso(), copy_id))
    conn.commit()
    copy = _load_scene(conn, copy_id)
    job = pools.enqueue(conn, 'writer', 'scene_direction', f"Set · {copy['title']} — version", 'scene', copy_id, {'base_rev': copy['rev'], 'and_produce': True, 'mode': 'rewrite'})
    out = scene_out(conn, copy, full=True)
    out['job'] = job
    return out

@router.post('/scenes/from-frames', status_code=201)
def scene_from_frames(body: SceneFromFrames, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    if len(set(body.image_ids)) != len(body.image_ids):
        raise invalid('The same frame is named twice.')
    images: list[dict] = []
    for image_id in body.image_ids:
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id,))
        if image is None:
            raise not_found('Image')
        images.append(image)
    scene_ids = list(dict.fromkeys((image['scene_id'] for image in images)))
    sources = {scene_id: _load_scene(conn, scene_id) for scene_id in scene_ids}
    if len({source['category'] for source in sources.values()}) != 1:
        raise invalid('Those frames come from more than one genre — Models and RPG never share a set.')
    counts = Counter((image['scene_id'] for image in images))
    base = sources[max(scene_ids, key=lambda scene_id: counts[scene_id])]
    aspect = _duplicate_aspect(base, body.aspect_ratio)
    if body.outfit_id and (not body.card_id):
        raise invalid('An outfit was named without the woman who wears it.')
    pick = {'card_id': body.card_id, 'outfit_id': body.outfit_id} if body.card_id else None
    if pick:
        validate_cast_override(conn, base, [pick])
    room = body.room
    if room is not None and (not room.description.strip()):
        raise invalid('A new room needs a description — that is the only part of a location that reaches a prompt.')
    scene_casts = {scene_id: [{'card_id': r['card_id'], 'outfit_id': r['outfit_id']} for r in rows(conn, 'SELECT card_id, outfit_id FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene_id,))] for scene_id in scene_ids}

    def own_cast(image: dict) -> list[dict] | None:
        if image['use_scene_cast']:
            return scene_casts[image['scene_id']]
        try:
            members = json.loads(image['cast_override'] or '[]')
        except (TypeError, ValueError):
            return None
        if not isinstance(members, list):
            return None
        return [{'card_id': m.get('card_id'), 'outfit_id': m.get('outfit_id')} for m in members if isinstance(m, dict) and m.get('card_id')]
    if pick:
        cast = [pick]
    else:
        cast = []
        seen: set[str] = set()
        for image in images:
            for member in own_cast(image) or []:
                if member['card_id'] not in seen:
                    seen.add(member['card_id'])
                    cast.append(member)
    now = now_iso()
    copy_id = new_id('scene')
    title = body.title.strip() or _copy_title(base['title'])
    conn.execute('INSERT INTO scenes (id, category, title, brief, direction, style, intensity, aspect_ratio, rulebook, progression, notes, target_count, recipe_id, written_setup, archived, rev, created_at, updated_at, actions) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,1,?,?,?)', (copy_id, base['category'], title, base['brief'], base['direction'], base['style'], base['intensity'], aspect, base['rulebook'], base['progression'], base['notes'], len(images), base['recipe_id'], base['written_setup'], now, now, base['actions']))
    conn.execute('UPDATE scenes SET attributes = ?, package_provenance = ?, package_history = ?, deck_draws = ? WHERE id = ?', (base.get('attributes') or '{}', base.get('package_provenance') or '{}', base.get('package_history') or '[]', keep_brief_record(base.get('deck_draws'), decks_service.deal_record(base.get('deck_draws'))), copy_id))
    location_map: dict[str, str] = {}
    shot_room: dict[str, str | None] = {}
    new_room = new_id('loc') if room is not None else None
    if new_room is not None and room is not None:
        conn.execute('INSERT INTO locations (id, scene_id, name, description, position, rev) VALUES (?,?,?,?,0,1)', (new_room, copy_id, room.name.strip(), room.description.strip()))
    positions = 0
    for image in images:
        resolved = assembly.resolved_location(conn, image['scene_id'], image['location_id'])
        if new_room is not None:
            for source_loc in (image['location_id'], resolved['id'] if resolved else None):
                if source_loc:
                    location_map[source_loc] = new_room
            shot_room[image['id']] = new_room
            continue
        if resolved is None:
            shot_room[image['id']] = None
            continue
        if resolved['id'] not in location_map:
            loc_id = new_id('loc')
            location_map[resolved['id']] = loc_id
            conn.execute('INSERT INTO locations (id, scene_id, name, description, position, rev) VALUES (?,?,?,?,?,1)', (loc_id, copy_id, resolved['name'], resolved['description'], positions))
            positions += 1
        shot_room[image['id']] = location_map[resolved['id']]
    beat_map: dict[str, str] = {}
    for image in images:
        source_beat = image['story_beat_id'] if 'story_beat_id' in image.keys() else None
        if not source_beat or source_beat in beat_map:
            continue
        beat = one(conn, 'SELECT * FROM story_beats WHERE id = ?', (source_beat,))
        if beat is None:
            continue
        beat_id = new_id('beat')
        beat_map[source_beat] = beat_id
        conn.execute('INSERT INTO story_beats (id, scene_id, position, name, intent, composure, continuity, created_at) VALUES (?,?,?,?,?,?,?,?)', (beat_id, copy_id, len(beat_map) - 1, beat['name'], beat['intent'], beat['composure'], beat['continuity'], now))
    dropped: list[str] = []
    taken: list[dict] = []
    for member in cast:
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (member['card_id'],))
        if card is None or card['archived'] or (not age_gate.castable(card)):
            dropped.append(card['name'] if card is not None else member['card_id'])
            continue
        conn.execute('INSERT INTO scene_cast (scene_id, card_id, outfit_id, position) VALUES (?,?,?,?)', (copy_id, member['card_id'], member['outfit_id'], len(taken)))
        taken.append(member)
    copied: list[tuple[str, int, str]] = []
    source_scene: dict[str, str] = {}
    for position, image in enumerate(images):
        if pick:
            use_scene_cast, cast_override = (1, None)
        else:
            members = own_cast(image)
            if members is None:
                use_scene_cast, cast_override = (0, image['cast_override'])
            elif members == taken:
                use_scene_cast, cast_override = (1, None)
            else:
                use_scene_cast, cast_override = (0, json.dumps(members))
        image_id = _insert_shot(conn, image, copy_id, position, shot_room[image['id']], location_map, beat_map, use_scene_cast, cast_override, now)
        copied.append((image_id, position, image['id']))
        source_scene[image['id']] = image['scene_id']
    conn.commit()
    queued, held = _queue_the_copy(conn, pools, copy_id, title, copied, dropped, render=True, rewrite=bool(pick) or room is not None, recast=bool(pick), relocated=room is not None, keep_notes=False, source_scene_of=lambda source_image_id: source_scene[source_image_id])
    out = scene_out(conn, _load_scene(conn, copy_id), full=True)
    out['copied'] = len(copied)
    out['queued'] = queued
    out['held'] = held
    return out

def _queue_the_copy(conn: sqlite3.Connection, pools: JobPools, copy_id: str, title: str, copied: list[tuple[str, int, str]], dropped: list[str], *, render: bool, rewrite: bool, recast: bool, relocated: bool, keep_notes: bool, source_scene_of: Callable[[str], str]) -> tuple[int, str]:
    if not copied or not (rewrite or render):
        return (0, '')
    if dropped:
        return (0, f"{', '.join(dropped)} could not be copied into the new set — no verified {age_gate.MIN_AGE}+ age, or archived since. The shots came across; nothing was queued against a short cast.")
    ok, message = age_gate.check_scene_cast(conn, copy_id)
    if not ok:
        return (0, message)
    present, gap = age_gate.check_cast_present(conn, copy_id)
    if not present:
        return (0, gap)
    specs: list[dict] = []
    for image_id, position, source_image_id in copied:
        label = f'IMG {position + 1:02d} · {title}'
        if rewrite:
            payload: dict = {'and_render': render, 'recast': recast}
            if keep_notes:
                note = revise_notes.kept_note_for(conn, source_image_id)
                if note:
                    payload['note'] = note
            if relocated:
                payload['source_image_id'] = source_image_id
                payload['source_scene_id'] = source_scene_of(source_image_id) if recast else ''
            specs.append({'lane': 'writer', 'kind': 'image_remix' if relocated else 'image_write', 'label': label, 'target_type': 'image', 'target_id': image_id, 'payload': payload})
        else:
            prompt = one(conn, 'SELECT prompt FROM images WHERE id = ?', (image_id,))
            if prompt is None or not (prompt['prompt'] or '').strip():
                continue
            specs.append({'lane': 'render', 'kind': 'image_render', 'label': label, 'target_type': 'image', 'target_id': image_id, 'payload': {}})
    if specs:
        pools.enqueue_many(conn, specs)
    return (len(specs), '')

def _duplicate_aspect(source: dict, asked: str | None) -> str:
    if not asked or asked == source['aspect_ratio']:
        return source['aspect_ratio']
    vocab = genres.pack(source['category'])
    allowed = set(vocab['aspect_ratios']) | {source['aspect_ratio']}
    if asked not in allowed:
        raise invalid(f"{asked!r} is not a frame shape this genre renders; offered: {', '.join(sorted(vocab['aspect_ratios']))}.")
    return asked

def _recast_map(conn: sqlite3.Connection, source: dict, members: list[dict], recast: list) -> dict[str, dict]:
    if not recast:
        return {}
    cast_ids = {member['card_id'] for member in members}
    swap: dict[str, dict] = {}
    for entry in recast:
        if entry.from_card_id not in cast_ids:
            raise invalid("Recast names somebody who is not in this set's cast.")
        if entry.from_card_id in swap:
            raise invalid('Recast names the same cast member twice.')
        swap[entry.from_card_id] = {'card_id': entry.card_id, 'outfit_id': entry.outfit_id}
    validate_cast_override(conn, source, list(swap.values()))
    resulting = [swap.get(cid, {'card_id': cid})['card_id'] for cid in (member['card_id'] for member in members)]
    if len(set(resulting)) != len(resulting):
        raise invalid('That recast would put the same person in the cast twice.')
    return swap

def _relocate_map(conn: sqlite3.Connection, scene_id: str, relocate: list[Relocate]) -> dict[str, Relocate]:
    if not relocate:
        return {}
    known = {row['id'] for row in rows(conn, 'SELECT id FROM locations WHERE scene_id = ?', (scene_id,))}
    moved: dict[str, Relocate] = {}
    for entry in relocate:
        if entry.from_location_id not in known:
            raise invalid('Relocate names a room that is not in this set.')
        if entry.from_location_id in moved:
            raise invalid('Relocate names the same room twice.')
        if not entry.description.strip():
            raise invalid('A new room needs a description — that is the only part of a location that reaches a prompt.')
        moved[entry.from_location_id] = entry
    return moved

def _copy_shots(conn: sqlite3.Connection, scene_id: str, copy_id: str, location_map: dict[str, str], beat_map: dict[str, str], swap: dict[str, dict], now: str) -> list[tuple[str, int, str]]:
    copied: list[tuple[str, int, str]] = []
    for image in rows(conn, 'SELECT * FROM images WHERE scene_id = ? ORDER BY position', (scene_id,)):
        image_id = _insert_shot(conn, image, copy_id, image['position'], location_map.get(image['location_id']) if image['location_id'] else None, location_map, beat_map, image['use_scene_cast'], _remap_override(image['cast_override'], swap), now)
        copied.append((image_id, image['position'], image['id']))
    return copied

def _insert_shot(conn: sqlite3.Connection, image: dict, copy_id: str, position: int, location_id: str | None, location_map: dict[str, str], beat_map: dict[str, str], use_scene_cast: int, cast_override: str | None, now: str) -> str:
    image_id = new_id('img')
    conn.execute('INSERT INTO images (id, scene_id, position, beat, camera, location_id, use_scene_cast, cast_override, prompt, negative_prompt, rev, created_at, updated_at, prompt_hash, brief, freedom, actions, label_id, rung, archetype, composure, story_beat_id, wearing, deck_draws, worn) VALUES (?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (image_id, copy_id, position, image['beat'], image['camera'], location_id, use_scene_cast, cast_override, image['prompt'], image['negative_prompt'], now, now, image['prompt_hash'], image['brief'], image['freedom'], image['actions'], image['label_id'], image['rung'] if 'rung' in image.keys() else 0, image['archetype'] if 'archetype' in image.keys() else '', image['composure'] if 'composure' in image.keys() else '', beat_map.get(image['story_beat_id']) if 'story_beat_id' in image.keys() and image['story_beat_id'] else None, image['wearing'] if 'wearing' in image.keys() else '', decks_service.rebind_light(image['deck_draws'], location_map) if 'deck_draws' in image.keys() else '{}', image['worn'] if 'worn' in image.keys() else ''))
    return image_id

def _remap_override(stored: str | None, swap: dict[str, dict]) -> str | None:
    if not stored or not swap:
        return stored
    try:
        members = json.loads(stored)
    except (TypeError, ValueError):
        return stored
    if not isinstance(members, list):
        return stored
    out = []
    for member in members:
        stand_in = swap.get(str(member.get('card_id') or '')) if isinstance(member, dict) else None
        out.append({**member, **stand_in} if stand_in else member)
    return json.dumps(out)

def _copy_title(title: str) -> str:
    return (title or '').strip() or 'Untitled Set'

@router.post('/scenes/{scene_id}/plan', status_code=202)
def plan_scene(scene_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    scene = _load_scene(conn, scene_id)
    count = one(conn, 'SELECT COUNT(*) AS n FROM images WHERE scene_id = ?', (scene_id,))['n']
    missing = scene['target_count'] - count
    if missing <= 0:
        return {'job': None, 'planned': 0, 'message': 'Target met — planning never rewrites existing images.'}
    label = f"Plan {missing} beat(s) · {scene['title']}"
    job = pools.enqueue(conn, 'writer', 'scene_plan', label, 'scene', scene_id, {})
    return {'job': job, 'planned': missing, 'message': f'Planning {missing} beat(s) — existing images preserved.'}

@router.post('/scenes/{scene_id}/accept-plan')
def accept_plan(scene_id: str, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    ok, msg = age_gate.check_scene_cast(conn, scene_id)
    if not ok:
        raise age_gate_error(msg)
    present, gap = age_gate.check_cast_present(conn, scene_id)
    if not present:
        raise invalid(f'{gap} Resolve the cast before accepting the plan.')
    images = rows(conn, 'SELECT * FROM images WHERE scene_id = ? ORDER BY position', (scene_id,))
    if len(images) != scene['target_count']:
        raise invalid(f"Plan has {len(images)} image(s), expected {scene['target_count']}.")
    missing_prompts = [image['position'] + 1 for image in images if not image['prompt'].strip()]
    if missing_prompts:
        raise invalid(f"Every planned image needs a prompt before acceptance. Missing: {', '.join((str(n) for n in missing_prompts))}.")
    cast_rows = rows(conn, 'SELECT card_id, outfit_id, position FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene_id,))
    primary = assembly.planned_location(conn, scene_id)
    setup_hash = prompt_rules.scene_setup_hash(scene, cast_rows, primary)
    conn.execute('UPDATE scenes SET setup_hash = ?, updated_at = ? WHERE id = ?', (setup_hash, now_iso(), scene_id))
    conn.commit()
    return {'accepted': True, 'scene': scene_out(conn, _load_scene(conn, scene_id))}

@router.post('/scenes/{scene_id}/produce', status_code=202)
def produce_scene(scene_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    scene = _load_scene(conn, scene_id)
    ok, msg = age_gate.check_scene_cast(conn, scene_id)
    if not ok:
        raise age_gate_error(msg)
    present, gap = age_gate.check_cast_present(conn, scene_id)
    if not present:
        raise invalid(f'{gap} Resolve the cast before generating.')
    images = rows(conn, 'SELECT * FROM images WHERE scene_id = ? ORDER BY position', (scene_id,))
    queued = 0
    specs: list[dict] = []
    missing = scene['target_count'] - len(images)
    if missing > 0:
        specs.append({'lane': 'writer', 'kind': 'scene_plan', 'label': f"Plan {missing} beat(s) · {scene['title']}", 'target_type': 'scene', 'target_id': scene_id, 'payload': {'produce': True}})
        queued += missing
    for image in images:
        has_render = one(conn, "SELECT COUNT(*) AS n FROM renders WHERE subject_type = 'image' AND subject_id = ?", (image['id'],))['n']
        if has_render or active_job_for(conn, 'image', image['id']) is not None:
            continue
        label = f"IMG {image['position'] + 1:02d} · {scene['title']}"
        if image['prompt'].strip():
            specs.append({'lane': 'render', 'kind': 'image_render', 'label': label, 'target_type': 'image', 'target_id': image['id'], 'payload': {}})
        else:
            specs.append({'lane': 'writer', 'kind': 'image_write', 'label': label, 'target_type': 'image', 'target_id': image['id'], 'payload': {'and_render': True, 'base_rev': image['rev']}})
        queued += 1
    pools.enqueue_many(conn, specs)
    return {'queued': queued}

@router.post('/scenes/{scene_id}/generate-missing', status_code=202)
def generate_missing(scene_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    scene = _load_scene(conn, scene_id)
    ok, msg = age_gate.check_scene_cast(conn, scene_id)
    if not ok:
        raise age_gate_error(f'Held — {msg}')
    images = rows(conn, 'SELECT * FROM images WHERE scene_id = ? ORDER BY position', (scene_id,))
    specs: list[dict] = []
    for image in images:
        if not image['prompt'].strip():
            continue
        has_render = one(conn, "SELECT COUNT(*) AS n FROM renders WHERE subject_type = 'image' AND subject_id = ?", (image['id'],))['n']
        if has_render:
            continue
        if active_job_for(conn, 'image', image['id']) is not None:
            continue
        specs.append({'lane': 'render', 'kind': 'image_render', 'label': f"IMG {image['position'] + 1:02d} · {scene['title']}", 'target_type': 'image', 'target_id': image['id'], 'payload': {}})
    queued = [job['id'] for job in pools.enqueue_many(conn, specs)]
    return {'queued': len(queued), 'message': f'{len(queued)} render(s) queued — existing images untouched.' if queued else 'Nothing missing — every prompt-ready image has a render.'}

@router.post('/scenes/{scene_id}/images', status_code=201)
def add_image(scene_id: str, body: ImageCreate, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    scene = _load_scene(conn, scene_id)
    if body.location_id is not None:
        loc = one(conn, 'SELECT * FROM locations WHERE id = ? AND scene_id = ?', (body.location_id, scene_id))
        if loc is None:
            raise invalid('Location does not belong to this scene.')
    override_json = None
    if body.cast_override is not None:
        members = [m.model_dump() for m in body.cast_override]
        validate_cast_override(conn, scene, members)
        override_json = json.dumps(members)
    if body.and_render and (not body.and_write):
        raise invalid('A new shot has no prompt yet — rendering it requires and_write.')
    position = one(conn, 'SELECT COALESCE(MAX(position) + 1, 0) AS p FROM images WHERE scene_id = ?', (scene_id,))['p']
    image_id = new_id('img')
    ts = now_iso()
    conn.execute('INSERT INTO images (id, scene_id, position, beat, camera, brief, freedom, location_id, use_scene_cast, cast_override, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (image_id, scene_id, position, body.beat, body.camera, body.brief, 1 if body.freedom else 0, body.location_id, 1 if body.use_scene_cast else 0, override_json, ts, ts))
    decks_service.freeze(conn, scene_id, image_id)
    conn.commit()
    image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id,))
    assert image is not None
    if body.and_write:
        ok, msg = age_gate.check_image_cast(conn, image)
        if not ok:
            raise age_gate_error(f'Held — {msg}')
        pools.enqueue(conn, 'writer', 'image_write', f"IMG {position + 1:02d} · {scene['title']} — asked", 'image', image_id, {'and_render': body.and_render, 'base_rev': image['rev']})
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id,))
        assert image is not None
    return image_out(conn, image, full=True)

@router.post('/scenes/{scene_id}/adopt-package')
def adopt_scene_package(scene_id: str, body: PackageAdopt, conn: sqlite3.Connection=Depends(get_db)):
    scene = _load_scene(conn, scene_id)
    fields = entity_attributes.adoption_fields(scene, scene['category'], 'scene', body.attributes)
    return apply_patch(conn, 'scenes', scene, body.base_rev, fields, scene_out)
