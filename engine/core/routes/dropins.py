from __future__ import annotations
import re
import sqlite3
from fastapi import APIRouter, Depends
from .. import genres
from ..db import one, rows
from ..deps import get_db, get_pools
from ..errors import invalid, not_found
from ..schemas import DropInExport, DropInRequest
from ..services import age_gate, dropin, dropin_map
from ..services.jobs import JobPools
router = APIRouter()

def _known(category: str) -> str:
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return category

def _wearers(conn: sqlite3.Connection, category: str) -> list[dict]:
    return [{'id': c['id'], 'name': c['name'], 'age_ok': age_gate.castable(dict(c))} for c in rows(conn, 'SELECT id, name, age FROM cards WHERE category = ? AND archived = 0 ORDER BY name, created_at', (category,))]

def _forecast(planned: dropin_map.Planned) -> dict:
    answers = [dropin_map.forecast(p) for p in (planned, *planned.also)]
    return next((a for a in answers if a['will_render']), answers[0])

def _preview(planned: dropin_map.Planned, conn: sqlite3.Connection) -> dict:
    loaded = planned.loaded
    creates: dict = {}
    if planned.card is not None:
        creates['model'] = {'name': planned.card['name'], 'age': planned.card['age'], 'brief': planned.card['brief'], 'has_prompt': bool(planned.card['prompt'].strip()), 'held': planned.card['age'] is None}
    if planned.outfits:
        creates['cloth'] = [{'name': o['name'], 'otype': o['otype'], 'has_prompt': bool(o['prompt'].strip())} for o in planned.outfits]
    if planned.scene is not None:
        creates['scene'] = {'title': planned.scene['title'], 'brief': planned.scene['brief'], 'intensity': planned.scene['intensity'], 'target_count': planned.scene['target_count'], 'aspect_ratio': planned.scene['aspect_ratio'], 'locations': len(planned.locations)}
    if planned.wearer is not None:
        creates['wearer'] = {'id': planned.wearer['id'], 'name': planned.wearer['name']}
    if planned.also:
        everyone = [planned, *planned.also]
        creates['wearers'] = [{'id': p.wearer['id'], 'name': p.wearer['name'], 'age_ok': age_gate.castable(p.wearer)} for p in everyone]
        creates['looks_total'] = len(planned.outfits) * len(everyone)
    if planned.scene is not None and planned.shots_in_file:
        creates['scene']['shots_in_file'] = planned.shots_in_file
        creates['scene']['shots'] = len(planned.shots) if planned.shots_arrive else 0
        creates['scene']['labels_created'] = planned.labels_created
        members = (planned.loaded.doc.get('scene') or {}).get('cast') or []
        creates['scene']['cast'] = [{'position': i, 'name': m.get('name') or '', 'carried': bool(m.get('carried')) and planned.card is not None} for i, m in enumerate(members)]
    out = {'usable': loaded.usable, 'kind': loaded.kind, 'shape': planned.shape, 'category': planned.category, 'damaged': loaded.damaged, 'refusal': planned.refusal, 'blocked': planned.blocked, 'ready': planned.ready, 'calls_writer': planned.calls_writer, 'summary': loaded.summary(), 'notes': planned.notes, 'repairs': [r.as_dict() for r in planned.repairs], 'creates': creates, 'render': _forecast(planned)}
    if planned.outfits and planned.card is None:
        out['wearers'] = _wearers(conn, planned.category)
    creates_scene = creates.get('scene') or {}
    if any((not m['carried'] for m in creates_scene.get('cast') or [])):
        out['players'] = [w for w in _wearers(conn, planned.category) if w['age_ok']]
    if planned.only_cloth_offered:
        out['only_cloth'] = {'on': planned.only_cloth, 'model': str((loaded.doc.get('model') or {}).get('name') or '')}
    out['next'] = 'duplicate' if planned.shots_arrive else None
    return out

def _plan(conn: sqlite3.Connection, body: DropInRequest, loaded, category: str):
    ids = list(dict.fromkeys((i for i in body.wearer_ids if i)))
    if len(ids) > 1:
        return dropin_map.plan_many(conn, loaded, category, ids, body.only_cloth)
    wearer_id = ids[0] if ids else body.wearer_id
    return dropin_map.plan(conn, loaded, category, wearer_id, body.cast_picks, body.bring_shots, body.only_cloth)

@router.post('/dropins/read')
def read_dropin(body: DropInRequest, conn: sqlite3.Connection=Depends(get_db)):
    category = _known(body.category)
    loaded = dropin.read(body.text)
    return _preview(_plan(conn, body, loaded, category), conn)

@router.post('/dropins/apply', status_code=201)
def apply_dropin(body: DropInRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    category = _known(body.category)
    loaded = dropin.read(body.text)
    planned = _plan(conn, body, loaded, category)
    if not loaded.usable:
        raise invalid('There is nothing readable in that.', {'preview': _preview(planned, conn)})
    if planned.refusal:
        raise invalid(planned.refusal, {'preview': _preview(planned, conn)})
    if planned.blocked:
        raise invalid(planned.blocked, {'preview': _preview(planned, conn)})
    try:
        result = (dropin_map.apply_many if planned.also else dropin_map.apply)(conn, pools, planned, and_render=body.and_render, render_plates=body.render_plates)
    except dropin_map.ImportRefused as exc:
        raise invalid(str(exc)) from exc
    result['preview'] = _preview(planned, conn)
    result['next'] = 'duplicate' if planned.shots_arrive and result['created']['scene_id'] else None
    return result
_SLUG = re.compile('[^a-z0-9]+')

def _filename(doc: dict) -> str:
    label = (doc.get('model') or {}).get('name') or (doc.get('scene') or {}).get('title') or (doc.get('cloth') or [{}])[0].get('name') or 'dropin'
    slug = _SLUG.sub('-', str(label).lower()).strip('-') or 'dropin'
    return f'{slug}.dropin.json'

@router.post('/dropins/export')
def export_dropin(body: DropInExport, conn: sqlite3.Connection=Depends(get_db)):
    if body.card_id and one(conn, 'SELECT id FROM cards WHERE id = ?', (body.card_id,)) is None:
        raise not_found('Card')
    if body.scene_id and one(conn, 'SELECT id FROM scenes WHERE id = ?', (body.scene_id,)) is None:
        raise not_found('Scene')
    doc = dropin_map.export(conn, card_id=body.card_id, outfit_ids=body.outfit_ids, scene_id=body.scene_id)
    if not any((doc.get(block) for block in dropin.BLOCKS)):
        raise invalid('Nothing was ticked — a drop-in has to carry something.')
    exported = dropin.Loaded(doc)
    refusal = exported.refusal_for(condition_required=dropin_map.condition_required(str(doc.get('category') or '')))
    if refusal:
        raise invalid(refusal)
    return {'doc': doc, 'line': dropin.write(doc), 'filename': _filename(doc), 'shape': exported.shape}
