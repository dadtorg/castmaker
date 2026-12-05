from __future__ import annotations
import json
import sqlite3
from . import genres
from .db import one, rows
from .services import entity_attributes
from .services import age_gate, assembly, casting_deal, prompt_rules
from .services import soul as soul_service
from .faces import current_render
from .services.jobs import active_job_for

def _plate_state(subject: dict, current_hash: str, render_count: int) -> dict:
    has_prompt = bool((subject.get('prompt') or '').strip())
    stored = subject.get('prompt_hash') or ''
    if not has_prompt:
        status = 'absent'
    elif stored != current_hash:
        status = 'stale'
    else:
        status = 'ready'
    return {'status': status, 'action': 'regenerate' if status == 'ready' and render_count > 0 else 'generate', 'stale': status == 'stale', 'has_prompt': has_prompt, 'has_render': render_count > 0}
RENDER_RECIPE_ID_SQL = "COALESCE(CASE WHEN json_valid({col}) THEN json_extract({col}, '$.recipe_id') END, '')"
RENDER_MODERATION_SQL = "COALESCE(CASE WHEN json_valid({col}) THEN json_extract({col}, '$.moderation') END, '')"
_RENDER_COLS = 'id, revision, provider, seed, width, height, file_path, starred, starred_at, created_at, ' + RENDER_RECIPE_ID_SQL.format(col='recipe') + ' AS recipe_id, ' + RENDER_MODERATION_SQL.format(col='recipe') + ' AS moderation'
_RENDER_COLS_RECEIPT = _RENDER_COLS + ', recipe'
_RENDER_COLS_FULL = _RENDER_COLS + ', recipe, prompt_snapshot, composed_prompt, negative_snapshot'

def _renders_for(conn: sqlite3.Connection, subject_type: str, subject_id: str, *, full: bool=False, receipt: bool=False) -> list[dict]:
    columns = _RENDER_COLS_FULL if full else _RENDER_COLS_RECEIPT if receipt else _RENDER_COLS
    return rows(conn, f'SELECT {columns} FROM renders WHERE subject_type = ? AND subject_id = ? ORDER BY revision', (subject_type, subject_id))

def _image_jobs(conn: sqlite3.Connection, image_id: str) -> tuple[dict | None, bool]:
    found = rows(conn, "SELECT id, lane, kind, state, label, error, created_at FROM jobs WHERE target_type = 'image' AND target_id = ? AND state IN ('queued', 'running', 'error') ORDER BY created_at", (image_id,))
    active = next((r for r in found if r['state'] in ('queued', 'running')), None)
    return (active, any((r['state'] == 'error' for r in found)))
_BULK_CHUNK = 400

def _chunks(items: list[str]) -> list[list[str]]:
    return [items[i:i + _BULK_CHUNK] for i in range(0, len(items), _BULK_CHUNK)]

def prefetch_images(conn: sqlite3.Connection, image_ids: list[str]) -> dict:
    renders: dict[str, list[dict]] = {}
    jobs: dict[str, list[dict]] = {}
    if not image_ids:
        return {'renders': renders, 'jobs': jobs}
    for chunk in _chunks(image_ids):
        marks = ','.join(('?' for _ in chunk))
        for row in rows(conn, f"SELECT subject_id, {_RENDER_COLS} FROM renders WHERE subject_type = 'image' AND subject_id IN ({marks}) ORDER BY subject_id, revision, rowid", tuple(chunk)):
            renders.setdefault(row.pop('subject_id'), []).append(row)
        for row in rows(conn, f"SELECT target_id, id, lane, kind, state, label, error, created_at FROM jobs WHERE target_type = 'image' AND target_id IN ({marks}) AND state IN ('queued', 'running', 'error') ORDER BY target_id, created_at, rowid", tuple(chunk)):
            jobs.setdefault(row.pop('target_id'), []).append(row)
    return {'renders': renders, 'jobs': jobs}

def prefetch_scene_jobs(conn: sqlite3.Connection, scene_ids: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not scene_ids:
        return counts
    for chunk in _chunks(scene_ids):
        marks = ','.join(('?' for _ in chunk))
        for row in rows(conn, f"SELECT target_id, COUNT(*) AS n FROM jobs WHERE target_type = 'scene' AND target_id IN ({marks}) AND state IN ('queued', 'running') GROUP BY target_id", tuple(chunk)):
            counts[row['target_id']] = row['n']
    return counts

def prefetch_scenes(conn: sqlite3.Connection, scene_ids: list[str], index: bool=False) -> dict:
    bulk = {'images': {}, 'locations': {}, 'cast': {}, 'cards': {}, 'outfits': {}, 'plate_renders': {}, 'index': index}
    for chunk in _chunks(scene_ids):
        marks = ','.join(('?' for _ in chunk))
        for table, relation in (('images', 'images'), ('locations', 'locations'), ('scene_cast', 'cast')):
            if index and table == 'images':
                continue
            for row in rows(conn, f'SELECT * FROM {table} WHERE scene_id IN ({marks}) ORDER BY scene_id, position', tuple(chunk)):
                bulk[relation].setdefault(row['scene_id'], []).append(row)
    members = [member for group in bulk['cast'].values() for member in group]
    for table, ids, columns in (('cards', list({m['card_id'] for m in members}), 'id, name, age, subject_class, category, archived, recipe_id'), ('outfits', list({m['outfit_id'] for m in members if m['outfit_id']}), 'id, name, otype, archived')):
        for chunk in _chunks(ids):
            marks = ','.join(('?' for _ in chunk))
            for row in rows(conn, f'SELECT {columns} FROM {table} WHERE id IN ({marks})', tuple(chunk)):
                bulk[table][row['id']] = row
            kind = 'card' if table == 'cards' else 'outfit'
            for row in rows(conn, f'SELECT subject_id, {_RENDER_COLS} FROM renders WHERE subject_type = ? AND subject_id IN ({marks}) ORDER BY subject_id, revision, rowid', (kind, *chunk)):
                bulk['plate_renders'].setdefault((kind, row.pop('subject_id')), []).append(row)
    bulk.update(prefetch_images(conn, [image['id'] for group in bulk['images'].values() for image in group]))
    bulk['scene_jobs'] = prefetch_scene_jobs(conn, scene_ids)
    return bulk

def _job_brief(job: dict | None) -> dict | None:
    if job is None:
        return None
    return {'id': job['id'], 'lane': job['lane'], 'kind': job['kind'], 'state': job['state'], 'label': job['label'], 'error': job['error']}

def outfit_out(conn: sqlite3.Connection, outfit: dict, with_renders: bool=True, card: dict | None=None) -> dict:
    out = dict(outfit)
    out['pieces'] = prompt_rules.parse_pieces(outfit.get('pieces'))
    from .services import key_art as _key_art
    out['key_art_raw'] = outfit.get('key_art') or '{}'
    out['key_art'] = _key_art.parse_sheet(outfit.get('key_art'))
    out['active_job'] = _job_brief(active_job_for(conn, 'outfit', outfit['id']))
    renders = _renders_for(conn, 'outfit', outfit['id'], full=with_renders)
    out['current_render'] = current_render(renders)
    if card is None:
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (outfit['card_id'],))
    out.update(entity_attributes.response_fields(outfit, (card or {}).get('category', 'models'), 'outfit'))
    out.pop('package_history', None)
    out['plate'] = _plate_state(outfit, prompt_rules.outfit_hash(outfit, card or {}), len(renders))
    feet = prompt_rules.feet_sentence(outfit)
    if feet:
        nouns = [n for n in (prompt_rules.legwear_phrase(outfit), prompt_rules.footwear_phrase(outfit)) if n]
        body = (outfit.get('prompt') or '').lower()
        out['feet'] = {'phrase': ', '.join(nouns), 'in_prompt': bool(body) and all((n.lower() in body for n in nouns))}
    else:
        out['feet'] = None
    entries, _ = assembly.plate_garments(outfit, (card or {}).get('category'))
    if entries:
        prompt_text = outfit.get('prompt') or ''
        missing = prompt_rules.missing_garment_entries(prompt_rules.strip_plate_restore(prompt_text), entries)
        out['garment_status'] = {'entries': entries, 'missing': missing, 'in_prompt': bool(prompt_text.strip()) and (not missing)}
        if missing and out['plate']['has_prompt']:
            out['plate']['action'] = 'generate'
    if with_renders:
        out['renders'] = renders
    return out

def default_look_id(conn: sqlite3.Connection, card_id: str, outfits: list[dict]) -> str | None:
    outfits = [o for o in outfits if str(o['garments'] or '').strip()]
    if not outfits:
        return None
    ids = [o['id'] for o in outfits]
    marks = ','.join(('?' for _ in ids))
    used = {r['outfit_id']: r['n'] for r in rows(conn, f'SELECT sc.outfit_id AS outfit_id, COUNT(*) AS n FROM scene_cast sc JOIN scenes s ON s.id = sc.scene_id WHERE s.archived = 0 AND sc.outfit_id IN ({marks}) GROUP BY sc.outfit_id', tuple(ids))}
    return min(outfits, key=lambda o: (used.get(o['id'], 0), o['position']))['id']

def card_out(conn: sqlite3.Connection, card: dict, full: bool=False) -> dict:
    out = dict(card)
    out.update(entity_attributes.response_fields(card, card['category'], 'card'))
    out.pop('package_history', None)
    out['tags'] = json.loads(card['tags'] or '[]')
    try:
        out['soul'] = soul_service.parse(card.get('soul')) or {}
    except soul_service.SoulError:
        out['soul'] = {}
    out['casting'] = casting_deal.parse(card.get('casting'))
    out.pop('mechanics', None)
    try:
        out['soul_default_slots'] = soul_service.default_slots(out['soul'], 'soul', card['category'])
    except genres.GenreError:
        out['soul_default_slots'] = soul_service.default_slots(out['soul'], 'soul')
    out['age_ok'] = age_gate.castable(card)
    out['gate_message'] = None if out['age_ok'] else age_gate.castable_message(card)
    outfits = rows(conn, ('SELECT * FROM outfits' if full else 'SELECT id, garments, position FROM outfits') + ' WHERE card_id = ? AND archived = 0 ORDER BY position', (card['id'],))
    out['outfit_count'] = len(outfits)
    if genres.casting_looks(card['category']):
        out['default_look_id'] = default_look_id(conn, card['id'], outfits)
    out['active_job'] = _job_brief(one(conn, "SELECT * FROM jobs WHERE (card_id = ? OR (target_type = 'card' AND target_id = ?)) AND state IN ('queued', 'running') ORDER BY created_at LIMIT 1", (card['id'], card['id'])))
    renders = _renders_for(conn, 'card', card['id'], full=full)
    out['current_render'] = current_render(renders)
    out['plate'] = _plate_state(card, prompt_rules.card_hash(card), len(renders))
    if full:
        out['renders'] = renders
        out['outfits'] = [outfit_out(conn, o, card=card) for o in outfits]
        out['history'] = rows(conn, "SELECT * FROM plate_prompt_history WHERE subject_type = 'card' AND subject_id = ? ORDER BY created_at DESC, id DESC", (card['id'],))
    return out

def image_state(conn: sqlite3.Connection, image: dict, render_count: int, job: dict | None=None, has_error: bool | None=None) -> str:
    if job is None and has_error is None:
        job, has_error = _image_jobs(conn, image['id'])
    if job is not None:
        if job['state'] == 'queued':
            return 'queued'
        return 'writing' if job['lane'] == 'writer' else 'rendering'
    if has_error is None:
        has_error = one(conn, "SELECT id FROM jobs WHERE target_type = 'image' AND target_id = ? AND state = 'error' LIMIT 1", (image['id'],)) is not None
    if has_error:
        return 'error'
    if render_count > 0:
        return 'rendered'
    if image['prompt'].strip():
        return 'prompt_ready'
    return 'beat_only'

def image_out(conn: sqlite3.Connection, image: dict, full: bool=False, bulk: dict | None=None, *, receipt: bool=False) -> dict:
    out = dict(image)
    out.pop('frame_spec', None)
    out.pop('deck_draws', None)
    out['use_scene_cast'] = bool(image['use_scene_cast'])
    out['freedom'] = bool(image['freedom'])
    out['cast_override'] = json.loads(image['cast_override']) if image['cast_override'] else None
    if bulk is not None and (not full) and (not receipt):
        renders = bulk['renders'].get(image['id'], [])
        found = bulk['jobs'].get(image['id'], [])
    else:
        renders = _renders_for(conn, 'image', image['id'], full=full, receipt=receipt)
        found = None
    out['render_count'] = len(renders)
    out['current_render'] = current_render(renders)
    if found is None:
        job, has_error = _image_jobs(conn, image['id'])
    else:
        job = next((r for r in found if r['state'] in ('queued', 'running')), None)
        has_error = any((r['state'] == 'error' for r in found))
    out['state'] = image_state(conn, image, len(renders), job, has_error)
    out['active_job'] = _job_brief(job)
    if full:
        try:
            current = prompt_rules.image_hash(assembly.flatten(assembly.layers(conn, image)))
        except ValueError:
            current = ''
        out['plate'] = _plate_state(image, current, len(renders))
    if full:
        out['renders'] = renders
        out['history'] = rows(conn, 'SELECT * FROM prompt_history WHERE image_id = ? ORDER BY created_at DESC, id DESC', (image['id'],))
    else:
        out.pop('prompt', None)
        out.pop('negative_prompt', None)
    return out

def cast_out(conn: sqlite3.Connection, scene_id: str, bulk: dict | None=None) -> list[dict]:
    members = bulk['cast'].get(scene_id, []) if bulk and 'cast' in bulk else rows(conn, 'SELECT sc.card_id, sc.outfit_id, sc.position, c.name, c.age, c.tags FROM scene_cast sc JOIN cards c ON c.id = sc.card_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,))
    out = []
    for m in members:
        card = bulk['cards'].get(m['card_id']) if bulk and 'cards' in bulk else one(conn, 'SELECT * FROM cards WHERE id = ?', (m['card_id'],))
        outfit = (bulk['outfits'].get(m['outfit_id']) if bulk and 'outfits' in bulk else one(conn, 'SELECT * FROM outfits WHERE id = ?', (m['outfit_id'],))) if m['outfit_id'] else None
        card_renders = bulk['plate_renders'].get(('card', m['card_id']), []) if bulk and 'plate_renders' in bulk else _renders_for(conn, 'card', m['card_id'])
        outfit_renders = (bulk['plate_renders'].get(('outfit', m['outfit_id']), []) if bulk and 'plate_renders' in bulk else _renders_for(conn, 'outfit', m['outfit_id'])) if m['outfit_id'] else []
        out.append({'card_id': m['card_id'], 'card_name': card['name'] if card else '', 'age_ok': age_gate.castable(card), 'card_render': card_renders[-1]['file_path'] if card_renders else None, 'card_archived': bool(card and card['archived']), 'card_recipe_id': (card['recipe_id'] if card else '') or '', 'outfit_id': m['outfit_id'], 'outfit_name': outfit['name'] if outfit else None, 'outfit_otype': outfit['otype'] or '' if outfit else '', 'outfit_render': outfit_renders[-1]['file_path'] if outfit_renders else None, 'outfit_archived': bool(outfit and outfit['archived']), 'position': m['position']})
    return out

def scene_out(conn: sqlite3.Connection, scene: dict, full: bool=False, bulk: dict | None=None, summary: bool=False, *, receipt: bool=False) -> dict:
    out = dict(scene)
    if not (bulk or {}).get('index'):
        out.update(entity_attributes.response_fields(scene, scene['category'], 'scene'))
    out.pop('package_history', None)
    try:
        _brief = (json.loads(scene.get('deck_draws') or '{}') or {}).get('brief') or {}
    except (TypeError, ValueError):
        _brief = {}
    if isinstance(_brief, dict):
        _sig = str(_brief.get('signature') or _brief.get('chosen_signature') or '')
        if _sig:
            out['signature'] = _sig
        _pace = _brief.get('pace')
        if isinstance(_pace, dict) and isinstance(_pace.get('climb'), list):
            out['pace_read'] = {k: _pace.get(k) for k in ('words', 'from', 'to', 'climb')}
    out.pop('deck_draws', None)
    variants = genres.set_variant_options(scene['category']) if genres.exists(scene['category']) else []
    if variants:
        out['set_variant_options'] = variants
    if (scene.get('set_variant') or '').strip():
        _novel = one(conn, 'SELECT title, reference, model FROM scene_novels WHERE scene_id = ? ORDER BY created_at DESC LIMIT 1', (scene['id'],))
        if _novel is not None:
            out['novel'] = dict(_novel)
    out['locations'] = bulk['locations'].get(scene['id'], []) if bulk and 'locations' in bulk else rows(conn, 'SELECT * FROM locations WHERE scene_id = ? ORDER BY position', (scene['id'],))
    out['cast'] = cast_out(conn, scene['id'], bulk=bulk)
    if bulk and 'cards' in bulk:
        cast_cards = [bulk['cards'].get(member['card_id']) for member in out['cast']]
        failed = next((card for card in cast_cards if not age_gate.castable(card or {})), None)
        ok = all((age_gate.castable(card or {}) for card in cast_cards))
        msg = age_gate.castable_message(failed or {}) if not ok else ''
    else:
        ok, msg = age_gate.check_scene_cast(conn, scene['id'])
    out['cast_issues'] = []
    for member in out['cast']:
        if member['card_archived'] or member['outfit_archived']:
            name, outfit_name = (member['card_name'], member['outfit_name'])
            out['cast_issues'].append({'kind': 'card_archived' if member['card_archived'] else 'outfit_archived', 'card_id': member['card_id'], 'card_name': name, 'outfit_name': outfit_name, 'message': f'{name} was archived and is still cast in this set.' if member['card_archived'] else f"{name}'s outfit '{outfit_name}' was archived."})
    if ok and out['cast_issues']:
        ok, msg = (False, ' '.join((issue['message'] for issue in out['cast_issues'])))
    out['gate'] = not ok
    out['gate_message'] = msg or None
    images = bulk['images'].get(scene['id'], []) if bulk and 'images' in bulk else rows(conn, 'SELECT * FROM images WHERE scene_id = ? ORDER BY position', (scene['id'],))
    shaped = [image_out(conn, im, full=False, bulk=bulk, receipt=receipt) for im in images]
    out['images'] = shaped
    is_index = bool((bulk or {}).get('index'))
    out['image_count'] = scene.get('_image_count', 0) if is_index else len(shaped)
    out['prompt_ready_count'] = scene.get('_prompt_ready_count', 0) if is_index else sum((1 for im in images if im['prompt'].strip()))
    out['rendered_count'] = scene.get('_rendered_count', 0) if is_index else sum((1 for im in shaped if im['render_count'] > 0))
    cast_rows = [{key: member[key] for key in ('card_id', 'outfit_id', 'position')} for member in out['cast']]
    primary = next((loc for loc in out['locations'] if (loc.get('description') or '').strip()), out['locations'][0] if out['locations'] else None)
    current = prompt_rules.scene_setup_hash(scene, cast_rows, primary)
    stale = bool(scene['setup_hash']) and scene['setup_hash'] != current
    scene_jobs = (bulk or {}).get('scene_jobs')
    if scene_jobs is None:
        counted = one(conn, "SELECT COUNT(*) AS n FROM jobs WHERE target_type = 'scene' AND target_id = ? AND state IN ('queued', 'running')", (scene['id'],))
        pending = counted['n'] if counted else 0
    else:
        pending = scene_jobs.get(scene['id'], 0)
    pending += sum((1 for im in shaped if im['active_job']))
    out['set_state'] = {'status': 'absent' if not out['image_count'] else 'stale' if stale else 'ready', 'action': 'regenerate' if out['image_count'] else 'generate', 'stale': stale, 'image_count': out['image_count'], 'rendered_count': out['rendered_count'], 'pending_count': pending}
    out['cover'] = next((image['current_render'] for image in shaped if image['current_render']), None)
    out['cover_image'] = next((image for image in shaped if image['current_render']), None)
    writing = sum((1 for im in shaped if im['active_job'] and im['active_job']['lane'] == 'writer'))
    generating = sum((1 for im in shaped if im['active_job'] and im['active_job']['lane'] != 'writer'))
    out['work'] = {'writing': writing + max(0, pending - writing - generating), 'generating': generating, 'pending': sum((1 for im in shaped if not im['active_job'] and im['state'] == 'prompt_ready'))}
    out['summary'] = summary
    if summary:
        out['images'] = []
    return out
