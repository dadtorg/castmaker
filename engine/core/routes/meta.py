from __future__ import annotations
import sqlite3
import json
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, ConfigDict, Field
from ..db import one, rows
from ..deps import get_db, get_read_db
from ..errors import invalid, not_found, conflict, age_gate as age_gate_error
from ..serial import RENDER_RECIPE_ID_SQL, current_render
from ..services import intensity, prompt_rules
from ..services.jobs import LANE_LIMITS, RENDER_LANE_OWNER
from .. import exports, genres, i18n, pack_authoring
from ..serving import json_payload
router = APIRouter()

class DraftPreviewRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    base_rev: int = Field(ge=1)

@router.post('/scenes/{scene_id}/draft-preview')
def draft_preview(scene_id: str, body: DraftPreviewRequest, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import age_gate, draft_preview as compiler, entity_attributes
    from ..pack_contracts import PackContractError
    conn.execute('SAVEPOINT draft_preview_inputs')
    try:
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene_id,))
        if scene is None:
            raise not_found('Scene')
        if scene['rev'] != body.base_rev:
            raise conflict('The scene changed before preview; refresh and retry.')
        entity_attributes.require_current(scene, 'scene')
        ok, reason = age_gate.check_scene_cast(conn, scene_id)
        if not ok:
            raise age_gate_error(reason)
        ok, reason = age_gate.check_cast_present(conn, scene_id)
        if not ok:
            raise invalid(reason)
        subjects = []
        for member in rows(conn, 'SELECT card_id,outfit_id FROM scene_cast WHERE scene_id=? ORDER BY position', (scene_id,)):
            card = one(conn, 'SELECT * FROM cards WHERE id=?', (member['card_id'],))
            if card is None or card['category'] != scene['category']:
                raise invalid("The cast does not belong to the scene's package.")
            entity_attributes.require_current(card, 'card', scene['category'])
            outfit = one(conn, 'SELECT * FROM outfits WHERE id=?', (member['outfit_id'],)) if member['outfit_id'] else None
            if outfit:
                entity_attributes.require_current(outfit, 'outfit', scene['category'])
                outfit['pieces'] = prompt_rules.parse_pieces(outfit.get('pieces'))
            subjects.append({'card': card, 'outfit': outfit})
        pinned = entity_attributes.planning_snapshot(scene, scene['category'], 'scene') or genres.snapshot(scene['category'])
        with genres.using_snapshot(pinned):
            return compiler.preview(scene, subjects, pinned)
    except (PackContractError, ValueError) as exc:
        raise invalid(str(exc)) from exc
    finally:
        conn.execute('RELEASE SAVEPOINT draft_preview_inputs')

@router.get('/exports/{token}')
def collect_export(token: str):
    staged = exports.claim(token)
    if staged is None or not staged.path.is_file():
        raise not_found('Export')
    return FileResponse(staged.path, media_type='application/zip', filename=staged.filename, headers={'Content-Encoding': 'identity', 'Cache-Control': 'no-store'}, background=BackgroundTask(staged.path.unlink, missing_ok=True))

@router.get('/meta')
def get_meta(request: Request, locale: str=i18n.BASE, conn: sqlite3.Connection=Depends(get_read_db)):
    pools = request.app.state.pools
    from .. import recipe_bank
    from ..services import minted_recipes, render_default
    categories = genres.registry(locale)
    minted = minted_recipes.picker_items(conn)
    activation = genres.activation_status()
    for gid, category in categories.items():
        lines = genres.served_brief_lines(gid)
        if lines:
            category['brief_lines'] = lines
        category['ladder_words'] = genres.ladder_words(gid, locale)
        versions = genres.set_versions(gid)
        if versions:
            category['set_versions'] = [{'key': key, 'label': i18n.resolve(kind['label'], locale, gid)} for key, kind in versions.items()]
        casting = category.get('casting')
        if isinstance(casting, dict):
            category['casting'] = genres.casting_served(casting, gid)
        from ..services import dataset as dataset_service
        category['dataset'] = dataset_service.served(gid, locale)
        authoring = genres.authoring(gid)
        cap = genres.capabilities(gid)
        cap['local_draft'] = bool(category.get('has_local_draft') and authoring.get('local_draft'))
        category.update(package_identity=genres.package_identity(gid), capabilities=cap, subject_class=genres.subject_class(gid), condition_required=genres.condition_required(gid), attributes={'schema_version': 1, **{kind: genres.attribute_schema(gid, kind) for kind in ('card', 'outfit', 'scene')}}, authoring=authoring, activation=activation.get(gid))
        own_minted = [m['id'] for m in minted if m['genre'] == gid]
        if own_minted and isinstance(category.get('recipes'), list):
            category['recipes'] = [*category['recipes'], *own_minted]
        picked = render_default.chosen(conn, gid)
        category['pack_default_recipe'] = genres.default_recipe(gid, 'scene')
        if picked:
            category['default_recipe_by_kind'] = {kind: picked for kind in genres.RECIPE_KINDS}
    return {'locale': locale, 'dir': i18n.direction(locale), 'locales': i18n.available(), 'strings': i18n.strings(locale), 'categories': categories, 'package_activation': {'consumer': 'api', 'packages': activation}, 'authoring_profile': pack_authoring.profile_identity(), 'lanes': LANE_LIMITS, 'render_lane_owner': RENDER_LANE_OWNER, 'providers': {'writer': pools.writer.name, 'renderer': pools.renderer.name}, 'recipes': _with_minted(recipe_bank.listing(), minted), 'intensity_rungs': {g: intensity.listing(g) for g in genres.ids()}, 'crop_face_states': intensity.CROP_FACE_STATE}

def _with_minted(listing: dict, minted: list[dict]) -> dict:
    if not minted:
        return listing
    return {**listing, 'items': [*(listing.get('items') or []), *minted]}

class RenderDefaultPut(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre: str
    recipe_id: str = ''

@router.get('/render-defaults')
def get_render_defaults(conn: sqlite3.Connection=Depends(get_read_db)):
    from ..services import render_default
    return {'items': render_default.listing(conn)}

@router.put('/render-defaults')
def put_render_default(body: RenderDefaultPut, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import render_default
    try:
        render_default.set_choice(conn, body.genre, body.recipe_id)
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    return {'items': render_default.listing(conn)}

class ModerationPut(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre: str
    mode: str

@router.get('/moderation')
def get_moderation(conn: sqlite3.Connection=Depends(get_read_db)):
    from ..services import moderation
    return {'items': moderation.listing(conn)}

@router.put('/moderation')
def put_moderation(body: ModerationPut, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import moderation
    try:
        moderation.set_choice(conn, body.genre, body.mode)
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    return {'items': moderation.listing(conn)}

class DatasetTaggingPut(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre: str
    mode: str

@router.get('/dataset/tagging')
def get_dataset_tagging(conn: sqlite3.Connection=Depends(get_read_db)):
    from ..services import dataset
    return {'items': dataset.listing(conn)}

@router.put('/dataset/tagging')
def put_dataset_tagging(body: DatasetTaggingPut, conn: sqlite3.Connection=Depends(get_db)):
    from ..services import dataset
    try:
        dataset.set_choice(conn, body.genre, body.mode)
    except ValueError as exc:
        raise invalid(str(exc)) from exc
    return {'items': dataset.listing(conn)}

@router.get('/dataset')
def get_dataset(category: str, conn: sqlite3.Connection=Depends(get_read_db)):
    from ..services import dataset
    if not genres.exists(category) or genres.dataset(category) is None:
        raise invalid(f'{category!r} has no DATASET page')
    return dataset.frames(conn, category)

@router.get('/health')
def health(request: Request, conn: sqlite3.Connection=Depends(get_read_db)):
    counts = one(conn, "SELECT SUM(CASE WHEN state = 'queued' THEN 1 ELSE 0 END) AS queued, SUM(CASE WHEN state = 'running' THEN 1 ELSE 0 END) AS running, SUM(CASE WHEN state = 'error' THEN 1 ELSE 0 END) AS errors FROM jobs")
    pools = request.app.state.pools
    mode = getattr(request.app.state, 'processing_mode', 'embedded')
    if mode == 'embedded':
        processing = {'mode': mode, 'available': True, 'state': 'running'}
    else:
        processing = {'mode': mode, 'available': False, 'state': 'stopped'}
    return {'ok': True, 'db': True, 'role': 'serving', 'processing': processing, 'jobs': counts, 'providers': {'writer': pools.writer.name, 'renderer': pools.renderer.name}}
_RECENT_SQL: dict[str, str] = {'card': "SELECT r.id, r.subject_type, r.subject_id, r.revision, r.file_path, r.width, r.height, r.seed, r.provider, r.starred, r.created_at, c.name AS title, '' AS subtitle, c.id AS card_id, NULL AS scene_id, NULL AS set_no, NULL AS position FROM renders r JOIN cards c ON c.id = r.subject_id WHERE r.subject_type = 'card' AND c.category = ? AND c.archived = 0", 'outfit': "SELECT r.id, r.subject_type, r.subject_id, r.revision, r.file_path, r.width, r.height, r.seed, r.provider, r.starred, r.created_at, c.name AS title, o.name AS subtitle, c.id AS card_id, NULL AS scene_id, NULL AS set_no, NULL AS position FROM renders r JOIN outfits o ON o.id = r.subject_id JOIN cards c ON c.id = o.card_id WHERE r.subject_type = 'outfit' AND c.category = ? AND c.archived = 0 AND o.archived = 0", 'image': "SELECT r.id, r.subject_type, r.subject_id, r.revision, r.file_path, r.width, r.height, r.seed, r.provider, r.starred, r.created_at, s.title AS title, i.beat AS subtitle, NULL AS card_id, s.id AS scene_id, s.set_no AS set_no, i.position AS position FROM renders r JOIN images i ON i.id = r.subject_id JOIN scenes s ON s.id = i.scene_id WHERE r.subject_type = 'image' AND s.category = ? AND s.archived = 0"}
RECENT_MAX = 500

@router.get('/renders/recent')
def recent_renders(category: str, subject: str='all', limit: int=120, before: str | None=None, set_no: int | None=None, conn: sqlite3.Connection=Depends(get_db)):
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    if subject != 'all' and subject not in _RECENT_SQL:
        raise invalid(f"unknown subject {subject!r}; expected all, {', '.join(sorted(_RECENT_SQL))}")
    limit = max(1, min(int(limit), RECENT_MAX))
    wanted = sorted(_RECENT_SQL) if subject == 'all' else [subject]
    union = ' UNION ALL '.join((_RECENT_SQL[key] for key in wanted))
    where, args = ([], [])
    if before:
        where.append('created_at < ?')
        args.append(before)
    if set_no is not None:
        where.append('set_no = ?')
        args.append(int(set_no))
    clause = ' WHERE ' + ' AND '.join(where) if where else ''
    items = rows(conn, f'SELECT * FROM ({union}){clause} ORDER BY created_at DESC LIMIT ?', (*[category] * len(wanted), *args, limit))
    every = ' UNION ALL '.join((_RECENT_SQL[key] for key in sorted(_RECENT_SQL)))
    totals = {row['subject_type']: row['n'] for row in rows(conn, f'SELECT subject_type, COUNT(*) AS n FROM ({every}) GROUP BY subject_type', tuple([category] * len(_RECENT_SQL)))}
    return {'items': items, 'limit': limit, 'next_before': items[-1]['created_at'] if len(items) == limit else None, 'subject': subject, 'totals': {key: totals.get(key, 0) for key in sorted(_RECENT_SQL)}}

@router.get('/gallery')
def gallery(category: str, conn: sqlite3.Connection=Depends(get_read_db), scene_ids: str | None=None, request: Request=None):
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    selected = None
    if scene_ids is not None:
        selected = list(dict.fromkeys((value.strip() for value in scene_ids.split(',') if value.strip())))
        if not selected or len(selected) > 32:
            raise invalid('scene_ids must name between 1 and 32 scenes.')
    scope = 's.category = ? AND s.archived = 0'
    params = [category]
    if selected:
        scope += ' AND s.id IN (' + ','.join(('?' for _ in selected)) + ')'
        params.extend(selected)
    scenes = rows(conn, 'SELECT s.id,s.set_no,s.title,s.style,s.intensity,s.aspect_ratio FROM scenes s WHERE ' + scope + ' ORDER BY s.created_at DESC', tuple(params))
    images_by_scene = {}
    for image in rows(conn, 'SELECT i.id,i.scene_id,i.position,i.beat,i.pending_pick,i.pending_note,i.pending_note_render,i.label_id FROM images i JOIN scenes s ON s.id=i.scene_id WHERE ' + scope + ' ORDER BY i.scene_id,i.position', tuple(params)):
        images_by_scene.setdefault(image['scene_id'], []).append(image)
    renders_by_image = {}
    latest_by_scene = {}
    for render in rows(conn, 'SELECT r.subject_id,i.scene_id AS _scene_id,r.id,r.revision,r.file_path,r.width,r.height,r.seed,r.provider,r.starred,r.starred_at,r.created_at,' + RENDER_RECIPE_ID_SQL.format(col='r.recipe') + " AS recipe_id FROM renders r JOIN images i ON i.id=r.subject_id JOIN scenes s ON s.id=i.scene_id WHERE r.subject_type='image' AND " + scope + ' ORDER BY r.subject_id,r.revision', tuple(params)):
        image_id = render.pop('subject_id')
        scene_id = render.pop('_scene_id')
        latest_by_scene[scene_id] = max(latest_by_scene.get(scene_id, ''), render['created_at'])
        renders_by_image.setdefault(image_id, []).append(render)
    groups = []
    for scene in scenes:
        images = images_by_scene.get(scene['id'], [])
        items = []
        for image in images:
            renders = renders_by_image.get(image['id'], [])
            if not renders:
                continue
            items.append({'image_id': image['id'], 'position': image['position'], 'beat': image['beat'], 'current': current_render(renders), 'revisions': renders, 'pending_pick': image['pending_pick'], 'pending_note': image['pending_note'], 'pending_note_render': image['pending_note_render'], 'label_id': image['label_id']})
        if not items:
            continue
        groups.append({'scene_id': scene['id'], 'set_no': scene['set_no'], 'title': scene['title'], 'style': scene['style'], 'intensity': scene['intensity'], 'aspect_ratio': scene['aspect_ratio'], 'rendered_count': len(items), 'image_count': len(images), 'items': items})
    groups.sort(key=lambda group: latest_by_scene[group['scene_id']], reverse=True)
    return json_payload({'groups': groups}, request)
