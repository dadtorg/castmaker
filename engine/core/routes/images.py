from __future__ import annotations
import json
import secrets
import sqlite3
from typing import Any
from fastapi import APIRouter, Depends
from ..db import db_path, new_id, now_iso, one, render_dir, rows
from ..deps import get_db, get_pools
from ..errors import age_gate as age_gate_error
from ..errors import invalid, not_found
from ..patching import apply_patch
from ..schemas import ImagePatch, ImageRemix, ImageReviseRequest, ImageWriteRequest, NoteDecisionRequest, PickRequest, RenderAgain, RenderIds, RenderRequest, StarPut
from ..serial import _RENDER_COLS, image_out
from ..services import age_gate, assembly, revise_notes
from ..services import decks as decks_service
from ..services.render_actions import declared_actions_json
from ..services.jobs import JobPools, log_framing_faults

def sweep_clips_of_renders(conn, render_ids):
    return (0, 0)

def clip_tail(count):
    return ''
router = APIRouter()

def _row_actions(row: Any) -> str:
    try:
        value = row['actions']
    except (IndexError, KeyError, TypeError):
        return '[]'
    return value if isinstance(value, str) and value.strip() else '[]'

def _load_image(conn: sqlite3.Connection, image_id: str) -> dict:
    image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id,))
    if image is None:
        raise not_found('Image')
    return image

def _col(row: Any, name: str, default: Any='') -> Any:
    try:
        value = row[name]
    except (IndexError, KeyError, TypeError):
        return default
    return default if value is None else value

def _scene_of(conn: sqlite3.Connection, image: dict) -> dict:
    scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (image['scene_id'],))
    assert scene is not None
    return scene

def _require_pack_pins(category: str, *pins: str | None, conn: sqlite3.Connection | None=None) -> None:
    from .. import recipe_bank
    try:
        recipe_bank.validate_pins_for_pack(category, *pins, conn=conn)
    except recipe_bank.RecipeBankError as exc:
        raise invalid(str(exc)) from exc

def _require_cast_ok(conn: sqlite3.Connection, image: dict) -> None:
    ok, msg = age_gate.check_image_cast(conn, image)
    if not ok:
        raise age_gate_error(f'Held — {msg}')

def _unlink_render(render: dict) -> bool:
    target = (db_path().parent / render['file_path']).resolve()
    try:
        target.relative_to(render_dir().resolve())
    except ValueError:
        return False
    try:
        target.unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise invalid(f'Could not remove the file: {exc}')

def validate_cast_override(conn: sqlite3.Connection, scene: dict, members: list[dict]) -> None:
    for member in members:
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (member.get('card_id'),))
        if card is None:
            raise not_found('Card')
        if card['category'] != scene['category']:
            raise invalid(f"{card['name']} belongs to the other category — Models and RPG never share casts.")
        if not age_gate.castable(card):
            raise age_gate_error(f"{card['name']} is held — no verified {age_gate.MIN_AGE}+ age. It cannot join this shot's cast.", card={'id': card['id'], 'name': card['name']})
        if member.get('outfit_id'):
            outfit = one(conn, 'SELECT id FROM outfits WHERE id = ? AND card_id = ?', (member['outfit_id'], card['id']))
            if outfit is None:
                raise invalid(f"Outfit does not belong to {card['name']}.")

@router.get('/images/{image_id}')
def get_image(image_id: str, conn: sqlite3.Connection=Depends(get_db)):
    return image_out(conn, _load_image(conn, image_id), full=True)

@router.patch('/images/{image_id}')
def patch_image(image_id: str, body: ImagePatch, conn: sqlite3.Connection=Depends(get_db)):
    image = _load_image(conn, image_id)
    scene = _scene_of(conn, image)
    fields = body.model_dump(exclude_unset=True)
    fields.pop('base_rev', None)
    if 'location_id' in fields and fields['location_id'] is not None:
        loc = one(conn, 'SELECT id FROM locations WHERE id = ? AND scene_id = ?', (fields['location_id'], scene['id']))
        if loc is None:
            raise invalid('Location does not belong to this scene.')
    if 'cast_override' in fields and fields['cast_override'] is not None:
        validate_cast_override(conn, scene, fields['cast_override'])
        fields['cast_override'] = json.dumps(fields['cast_override'])
    if 'use_scene_cast' in fields:
        fields['use_scene_cast'] = 1 if fields['use_scene_cast'] else 0
    if 'freedom' in fields:
        fields['freedom'] = 1 if fields['freedom'] else 0
    if 'actions' in fields:
        fields['actions'] = declared_actions_json(fields['actions'])
    if 'prompt' in fields and image['prompt'].strip() and (fields['prompt'] != image['prompt']):
        conn.execute("INSERT INTO prompt_history (id, image_id, prompt, negative_prompt, actions, source, created_at) VALUES (?, ?, ?, ?, ?, 'manual', ?)", (new_id('ph'), image_id, image['prompt'], image['negative_prompt'], _row_actions(image), now_iso()))
    patched = apply_patch(conn, 'images', image, body.base_rev, fields, lambda c, row: image_out(c, row, full=True))
    if fields.get('prompt', '').strip():
        log_framing_faults(fields['prompt'], image_id, 'manual')
    return patched

def _close_position_gaps(conn: sqlite3.Connection, scene_id: str) -> None:
    conn.execute('UPDATE images SET position = (  SELECT COUNT(*) FROM images AS earlier   WHERE earlier.scene_id = images.scene_id     AND earlier.position < images.position) WHERE scene_id = ?', (scene_id,))

def _remove_shot(conn: sqlite3.Connection, image: dict, purge_renders: bool) -> dict:
    scene = _scene_of(conn, image)
    frames = rows(conn, "SELECT * FROM renders WHERE subject_type = 'image' AND subject_id = ?", (image['id'],))
    files_removed = 0
    if purge_renders:
        files_removed = sum((1 for frame in frames if _unlink_render(frame)))
        conn.execute("DELETE FROM renders WHERE subject_type = 'image' AND subject_id = ?", (image['id'],))
    position = image['position']
    conn.execute('DELETE FROM images WHERE id = ?', (image['id'],))
    _close_position_gaps(conn, scene['id'])
    conn.commit()
    if purge_renders:
        tail = f'Its {len(frames)} frame(s) went with it.' if frames else 'It had no renders.'
    else:
        tail = f'Its {len(frames)} render(s) are kept, unreachable until re-linked.' if frames else 'It had no renders.'
    return {'deleted': True, 'shot_removed': True, 'frames_removed': len(frames) if purge_renders else 0, 'files_removed': files_removed, 'remaining': 0 if purge_renders else len(frames), 'cascade': f"Shot {position + 1} removed from '{scene['title']}'. {tail}"}

@router.delete('/images/{image_id}')
def delete_image(image_id: str, keep_renders: int=0, conn: sqlite3.Connection=Depends(get_db)):
    image = _load_image(conn, image_id)
    return _remove_shot(conn, image, purge_renders=not keep_renders)

@router.get('/images/{image_id}/layers')
def get_layers(image_id: str, conn: sqlite3.Connection=Depends(get_db)):
    image = _load_image(conn, image_id)
    return {'layers': assembly.layers(conn, image)}

@router.post('/images/{image_id}/write', status_code=202)
def write_image(image_id: str, body: ImageWriteRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    image = _load_image(conn, image_id)
    _require_cast_ok(conn, image)
    scene = _scene_of(conn, image)
    label = f"IMG {image['position'] + 1:02d} · {scene['title']} — write"
    job = pools.enqueue(conn, 'writer', 'image_write', label, 'image', image_id, {'and_render': body.and_render, 'keep_note': body.keep_note, 'base_rev': image['rev']})
    return {'job': job}

@router.post('/images/{image_id}/render', status_code=202)
def render_image(image_id: str, body: RenderRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    image = _load_image(conn, image_id)
    _require_cast_ok(conn, image)
    if not image['prompt'].strip():
        raise invalid('Rendering is disabled until a final prompt exists.')
    scene = _scene_of(conn, image)
    _require_pack_pins(scene['category'], body.recipe_id, body.comfy_recipe_id, conn=conn)
    label = f"IMG {image['position'] + 1:02d} · {scene['title']}"
    if body.count > 1:
        return _render_batch(conn, pools, image, label, body)
    job = pools.enqueue(conn, 'render', 'image_render', label, 'image', image_id, {'seed': body.seed, 'recipe_id': body.recipe_id, 'comfy_recipe_id': body.comfy_recipe_id})
    return {'job': job}

def _batch_seeds(n: int, given: int | None) -> list[int]:
    seeds: list[int] = [] if given is None else [int(given)]
    while len(seeds) < n:
        candidate = int.from_bytes(secrets.token_bytes(3), 'big')
        if candidate not in seeds:
            seeds.append(candidate)
    return seeds

def _render_batch(conn: sqlite3.Connection, pools: JobPools, image: dict, label: str, body: RenderRequest) -> dict:
    seeds = _batch_seeds(body.count, body.seed)
    conn.execute('UPDATE images SET pending_pick = ? WHERE id = ?', (len(seeds), image['id']))
    jobs = pools.enqueue_many(conn, [{'lane': 'render', 'kind': 'image_render', 'label': f'{label} · seed {seed}', 'target_type': 'image', 'target_id': image['id'], 'payload': {'seed': seed, 'recipe_id': body.recipe_id, 'comfy_recipe_id': body.comfy_recipe_id, 'batch': len(seeds)}, 'dedupe': False} for seed in seeds])
    return {'job': jobs[0], 'jobs': jobs, 'seeds': seeds, 'pending_pick': len(seeds)}

@router.post('/images/{image_id}/pick')
def pick_render(image_id: str, body: PickRequest, conn: sqlite3.Connection=Depends(get_db)):
    _load_image(conn, image_id)
    if body.render_id:
        render = one(conn, 'SELECT id, subject_type, subject_id FROM renders WHERE id = ?', (body.render_id,))
        if render is None:
            raise not_found('Render')
        if render['subject_type'] != 'image' or render['subject_id'] != image_id:
            raise invalid('That frame belongs to a different shot.')
        conn.execute('UPDATE renders SET starred = 1, starred_at = ? WHERE id = ?', (now_iso(), body.render_id))
    conn.execute('UPDATE images SET pending_pick = 0 WHERE id = ?', (image_id,))
    conn.commit()
    return image_out(conn, _load_image(conn, image_id), full=True)

@router.post('/images/{image_id}/revise', status_code=202)
def revise_image(image_id: str, body: ImageReviseRequest, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    image = _load_image(conn, image_id)
    _require_cast_ok(conn, image)
    if not image['prompt'].strip():
        raise invalid('There is no prompt to revise yet — write one first.')
    scene = _scene_of(conn, image)
    _require_pack_pins(scene['category'], body.recipe_id, conn=conn)
    label = f"IMG {image['position'] + 1:02d} · {scene['title']} — revise"
    job = pools.enqueue(conn, 'writer', 'image_revise', label, 'image', image_id, {'note': body.note, 'and_render': body.and_render, 'seed': body.seed, 'recipe_id': body.recipe_id, 'render_id': body.render_id, 'base_rev': image['rev']})
    revise_notes.record(job_id=job['id'], image_id=image_id, note=body.note, prompt=image['prompt'], render_id=body.render_id or '')
    return {'job': job}

def _after_render(conn: sqlite3.Connection, image_id: str, before_id: str) -> dict | None:
    return one(conn, "SELECT * FROM renders WHERE subject_type = 'image' AND subject_id = ? AND id != ? ORDER BY revision DESC, created_at DESC LIMIT 1", (image_id, before_id))

@router.post('/images/{image_id}/note-decision')
def note_decision(image_id: str, body: NoteDecisionRequest, conn: sqlite3.Connection=Depends(get_db)):
    image = _load_image(conn, image_id)
    history_id = _col(image, 'pending_note', '')
    if not history_id:
        raise invalid('There is no note decision open on this shot.')
    before_id = _col(image, 'pending_note_render', '')
    ts = now_iso()
    if body.keep == 'original':
        entry = one(conn, 'SELECT * FROM prompt_history WHERE id = ? AND image_id = ?', (history_id, image_id))
        if entry is None:
            raise not_found('The prompt this note replaced')
        _put_back(conn, image, entry, ts)
        keeper = before_id
    else:
        keeper = (_after_render(conn, image_id, before_id) or {}).get('id') or ''
    if keeper:
        conn.execute("UPDATE renders SET starred = 1, starred_at = ? WHERE id = ? AND subject_type = 'image' AND subject_id = ?", (ts, keeper, image_id))
    conn.execute("UPDATE images SET pending_note = '', pending_note_render = '' WHERE id = ?", (image_id,))
    conn.commit()
    revise_notes.record_decision(image_id=image_id, keep=body.keep, render_id=before_id, history_id=history_id)
    return image_out(conn, _load_image(conn, image_id), full=True)

@router.post('/images/{image_id}/remix', status_code=201)
def remix_image(image_id: str, body: ImageRemix, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    source = _load_image(conn, image_id)
    source_scene = _scene_of(conn, source)
    target = one(conn, 'SELECT * FROM scenes WHERE id = ?', (body.scene_id,))
    if target is None:
        raise not_found('Scene')
    if target['archived']:
        raise invalid('That set is archived — restore it before remixing into it.')
    if target['category'] != source_scene['category']:
        raise invalid(f"{source_scene['category']} and {target['category']} never share shots. Pick a set in the same genre.")
    if not one(conn, 'SELECT COUNT(*) AS n FROM scene_cast WHERE scene_id = ?', (target['id'],))['n']:
        raise invalid("That set has nobody cast in it. A remix needs the set's own model — that is the half it contributes. Cast it first.")
    ok, msg = age_gate.check_scene_cast(conn, target['id'])
    if not ok:
        raise age_gate_error(f'Held — {msg}')
    present, gap = age_gate.check_cast_present(conn, target['id'])
    if not present:
        raise invalid(gap)
    location_id = body.location_id
    if location_id is not None:
        loc = one(conn, 'SELECT * FROM locations WHERE id = ? AND scene_id = ?', (location_id, target['id']))
        if loc is None:
            raise invalid('Location does not belong to that set.')
    else:
        first = one(conn, 'SELECT id FROM locations WHERE scene_id = ? ORDER BY position LIMIT 1', (target['id'],))
        location_id = first['id'] if first is not None else None
    position = one(conn, 'SELECT COALESCE(MAX(position) + 1, 0) AS p FROM images WHERE scene_id = ?', (target['id'],))['p']
    image_id_new = new_id('img')
    ts = now_iso()
    conn.execute('INSERT INTO images (id, scene_id, position, beat, camera, brief, freedom, location_id, use_scene_cast, composure, archetype, rung, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,1,?,?,?,?,?)', (image_id_new, target['id'], position, source['beat'], source['camera'], source['brief'], source['freedom'], location_id, _col(source, 'composure'), _col(source, 'archetype'), _col(source, 'rung', 0), ts, ts))
    decks_service.freeze(conn, target['id'], image_id_new, source=_col(source, 'deck_draws', '{}'))
    conn.commit()
    image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id_new,))
    assert image is not None
    job = pools.enqueue(conn, 'writer', 'image_remix', f"IMG {position + 1:02d} · {target['title']} — remix", 'image', image_id_new, {'and_render': body.and_render, 'source_image_id': image_id, 'source_scene_id': source_scene['id']})
    out = image_out(conn, image, full=True)
    out['scene_id'] = target['id']
    out['job'] = job
    return out

@router.put('/renders/{render_id}/star')
def star_render(render_id: str, body: StarPut, conn: sqlite3.Connection=Depends(get_db)):
    render = one(conn, 'SELECT * FROM renders WHERE id = ?', (render_id,))
    if render is None:
        raise not_found('Render')
    conn.execute('UPDATE renders SET starred = ?, starred_at = ? WHERE id = ?', (1 if body.starred else 0, now_iso() if body.starred else '', render_id))
    if body.starred and render['subject_type'] == 'image':
        conn.execute('UPDATE images SET pending_pick = 0 WHERE id = ?', (render['subject_id'],))
    conn.commit()
    fresh = one(conn, f'SELECT {_RENDER_COLS}, subject_type, subject_id FROM renders WHERE id = ?', (render_id,))
    assert fresh is not None
    return fresh

@router.delete('/renders/{render_id}')
def delete_render(render_id: str, cascade: str='', conn: sqlite3.Connection=Depends(get_db)):
    render = one(conn, 'SELECT * FROM renders WHERE id = ?', (render_id,))
    if render is None:
        raise not_found('Render')
    if cascade == 'shot' and render['subject_type'] == 'image':
        doomed = [r['id'] for r in rows(conn, "SELECT id FROM renders WHERE subject_type = 'image' AND subject_id = ?", (render['subject_id'],))]
        clips_removed, clip_files_removed = sweep_clips_of_renders(conn, doomed)
        out = _delete_shot_of(conn, render)
        out['clips_removed'] = clips_removed
        out['clip_files_removed'] = clip_files_removed
        out['cascade'] += clip_tail(clips_removed)
        return out
    clips_removed, clip_files_removed = sweep_clips_of_renders(conn, [render_id])
    removed_file = _unlink_render(render)
    conn.execute('DELETE FROM renders WHERE id = ?', (render_id,))
    conn.commit()
    remaining = one(conn, 'SELECT COUNT(*) AS n FROM renders WHERE subject_type = ? AND subject_id = ?', (render['subject_type'], render['subject_id']))['n']
    return {'deleted': True, 'file_removed': removed_file, 'remaining': remaining, 'clips_removed': clips_removed, 'clip_files_removed': clip_files_removed, 'cascade': f"Revision {render['revision']} deleted. " + (f'{remaining} render(s) left on this shot.' if remaining else 'That was its last render — the shot keeps its prompt.') + clip_tail(clips_removed)}

def _delete_shot_of(conn: sqlite3.Connection, render: dict) -> dict:
    image = one(conn, 'SELECT * FROM images WHERE id = ?', (render['subject_id'],))
    if image is None:
        removed = _unlink_render(render)
        conn.execute('DELETE FROM renders WHERE id = ?', (render['id'],))
        conn.commit()
        return {'deleted': True, 'file_removed': removed, 'remaining': 0, 'shot_removed': False, 'cascade': f"Revision {render['revision']} deleted."}
    out = _remove_shot(conn, image, purge_renders=True)
    out['file_removed'] = out['files_removed'] > 0
    return out

@router.post('/renders/render-again', status_code=202)
def render_again(body: RenderAgain, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    from pathlib import Path
    name = Path(body.file).name
    found = [r for r in rows(conn, 'SELECT subject_type, subject_id, seed, file_path FROM renders WHERE instr(file_path, ?) > 0 ORDER BY created_at DESC', (name,)) if Path(r['file_path']).name == name] if name else []
    if not found:
        raise not_found('render')
    row = found[0]
    again = RenderRequest(seed=row['seed'])
    if row['subject_type'] == 'image':
        return render_image(row['subject_id'], again, conn, pools)
    from .cards import render_outfit_plate, render_portrait
    if row['subject_type'] == 'card':
        return render_portrait(row['subject_id'], again, conn, pools)
    return render_outfit_plate(row['subject_id'], again, conn, pools)

@router.post('/renders/bulk-delete')
def bulk_delete_renders(body: RenderIds, conn: sqlite3.Connection=Depends(get_db)):
    ids = list(dict.fromkeys(body.ids))
    found = rows(conn, f"SELECT * FROM renders WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))
    if not found:
        raise invalid('Nothing to delete — those frames are gone already.')
    doomed = [r['id'] for r in found]
    if body.cascade == 'shot':
        named_shots = list(dict.fromkeys((r['subject_id'] for r in found if r['subject_type'] == 'image')))
        if named_shots:
            doomed += [r['id'] for r in rows(conn, f"SELECT id FROM renders WHERE subject_type = 'image' AND subject_id IN ({','.join('?' * len(named_shots))})", tuple(named_shots))]
    clips_removed, clip_files_removed = sweep_clips_of_renders(conn, doomed)
    frames_removed = 0
    files_removed = 0
    shots_removed = 0
    scenes_touched: set[str] = set()
    if body.cascade == 'shot':
        shot_ids = list(dict.fromkeys((r['subject_id'] for r in found if r['subject_type'] == 'image')))
        shots = rows(conn, f"SELECT * FROM images WHERE id IN ({','.join('?' * len(shot_ids))})", tuple(shot_ids)) if shot_ids else []
        for image in shots:
            siblings = rows(conn, "SELECT * FROM renders WHERE subject_type = 'image' AND subject_id = ?", (image['id'],))
            files_removed += sum((1 for frame in siblings if _unlink_render(frame)))
            conn.execute("DELETE FROM renders WHERE subject_type = 'image' AND subject_id = ?", (image['id'],))
            conn.execute('DELETE FROM images WHERE id = ?', (image['id'],))
            frames_removed += len(siblings)
            shots_removed += 1
            scenes_touched.add(image['scene_id'])
    for render in found:
        if conn.execute('SELECT 1 FROM renders WHERE id = ?', (render['id'],)).fetchone() is None:
            continue
        files_removed += 1 if _unlink_render(render) else 0
        conn.execute('DELETE FROM renders WHERE id = ?', (render['id'],))
        frames_removed += 1
    for scene_id in scenes_touched:
        _close_position_gaps(conn, scene_id)
    conn.commit()
    tail = f' {shots_removed} shot(s) across {len(scenes_touched)} set(s) went with them, prompt history included.' if shots_removed else ' The shots keep their prompts.'
    return {'deleted': frames_removed, 'shots_removed': shots_removed, 'files_removed': files_removed, 'clips_removed': clips_removed, 'clip_files_removed': clip_files_removed, 'skipped': len(ids) - len(found), 'cascade': f'{frames_removed} frame(s) deleted.{tail}{clip_tail(clips_removed)}'}

def _put_back(conn: sqlite3.Connection, image: dict, entry: dict, ts: str) -> None:
    if image['prompt'].strip():
        conn.execute("INSERT INTO prompt_history (id, image_id, prompt, negative_prompt, actions, source, created_at) VALUES (?, ?, ?, ?, ?, 'restore', ?)", (new_id('ph'), image['id'], image['prompt'], image['negative_prompt'], _row_actions(image), ts))
    conn.execute('UPDATE images SET prompt = ?, negative_prompt = ?, actions = ?, rev = rev + 1, updated_at = ? WHERE id = ?', (entry['prompt'], entry['negative_prompt'], _row_actions(entry), ts, image['id']))

@router.post('/images/{image_id}/restore/{history_id}')
def restore_prompt(image_id: str, history_id: str, conn: sqlite3.Connection=Depends(get_db)):
    image = _load_image(conn, image_id)
    entry = one(conn, 'SELECT * FROM prompt_history WHERE id = ? AND image_id = ?', (history_id, image_id))
    if entry is None:
        raise not_found('Prompt history entry')
    _put_back(conn, image, entry, now_iso())
    conn.commit()
    return image_out(conn, _load_image(conn, image_id), full=True)
