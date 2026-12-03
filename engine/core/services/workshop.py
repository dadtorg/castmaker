from __future__ import annotations
import json
import logging
import re
import secrets
import sqlite3
from typing import Any
from .. import genres
from ..db import new_id, now_iso, one, rows
from . import age_gate, app_settings, column_history, minted_recipes, prompt_repair
_STATED_AGE = re.compile('\\b([\\w]+)[-\\s]+years?[-\\s]+old\\b|\\baged?\\s+(\\d+)\\b|\\b(\\d+)\\s*y\\.?\\s?o\\.?(?=\\W|$)', re.IGNORECASE)
logger = logging.getLogger(__name__)
SITE = 'site'
from .workshop_files import INVENTORY_SETTING
_HIDDEN_SETTING = 'workshop.hidden.{gid}'
_REMOVED_SETTING = 'workshop.removed_files'
_COLUMN_KEY = re.compile('^c[0-9]{1,3}$')
MAX_COLUMNS = 12
MAX_LABEL = 60

class WorkshopError(ValueError):
    pass
_SUBJECT_OF = {'set': 'image', 'card': 'card', 'outfit': 'outfit', 'prompt': 'prompt'}
_ROW_KINDS = ('card', 'outfit')
MAX_ROWS = 100
MAX_PROMPT = 4000
_FIRST_PROMPT_COLUMN = {'key': 'c2', 'label': 'Default', 'change': {}}

def _rc():
    return minted_recipes._change_module()

def _basename(name: str) -> str:
    return str(name or '').rsplit('/', 1)[-1]

def inventory(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return app_settings.get_json(conn, INVENTORY_SETTING)

def _install_record() -> dict[str, Any] | None:
    from .render_specs import _website
    _website()
    try:
        from . import workshop_files
        return workshop_files.install_record()
    except Exception:
        return None
_LISTS = ('loras', 'models', 'samplers', 'schedulers')

def available(conn: sqlite3.Connection) -> dict[str, Any] | None:
    report, record = (inventory(conn), _install_record())
    if report and record and report.get('volume_id') and record.get('volume_id') and (report['volume_id'] != record['volume_id']):
        report = None
    sources = [x for x in (report, record) if x]
    if not sources:
        return None
    out: dict[str, Any] = {key: sorted(set().union(*(set(x.get(key) or []) for x in sources))) for key in _LISTS}
    out['reported_at'] = max((str(x.get('reported_at') or '') for x in sources))
    out['sources'] = [str(x.get('source') or 'pod') for x in sources]
    out['pod'] = next((x.get('pod', '') for x in sources if x.get('pod')), '')
    return out
_SAMPLER_CACHE: dict[str, set[str]] = {}

def _shipped_samplers() -> dict[str, set[str]]:
    if _SAMPLER_CACHE:
        return _SAMPLER_CACHE
    _rc()
    from engine.rendering.graph import DEFAULTS
    from engine.rendering.recipes import DEFAULT_RECIPES_PATH, load_recipes
    out: dict[str, set[str]] = {'samplers': {str(DEFAULTS['sampler'])}, 'schedulers': {str(DEFAULTS['scheduler'])}}
    for recipe in [*load_recipes(), *genres.all_recipe_defs().values()]:
        if not isinstance(recipe, dict) or str(recipe.get('engine') or 'ksampler').lower() != 'ksampler':
            continue
        if recipe.get('sampler'):
            out['samplers'].add(str(recipe['sampler']))
        if recipe.get('scheduler'):
            out['schedulers'].add(str(recipe['scheduler']))
    _SAMPLER_CACHE.update(out)
    return out

def sampler_options(drive: dict[str, Any] | None) -> dict[str, list[str]]:
    shipped = _shipped_samplers()
    return {key: sorted(shipped[key] | set((drive or {}).get(key) or [])) for key in ('samplers', 'schedulers')}

def hidden(conn: sqlite3.Connection, gid: str) -> list[str]:
    stored = app_settings.get_json(conn, _HIDDEN_SETTING.format(gid=gid)) or {}
    return sorted({str(x) for x in stored.get('files') or [] if str(x).strip()})

def set_hidden(conn: sqlite3.Connection, gid: str, names: list[str] | str, hide: bool) -> list[str]:
    if gid not in genres.ids():
        raise WorkshopError(f'Unknown setting {gid!r}.')
    wanted = [names] if isinstance(names, str) else list(names)
    clean = {str(n).strip() for n in wanted if str(n).strip()}
    if not clean:
        raise WorkshopError('Name the file to hide.')
    current = set(hidden(conn, gid))
    current = current | clean if hide else current - clean
    app_settings.set_json(conn, _HIDDEN_SETTING.format(gid=gid), {'files': sorted(current)})
    return sorted(current)

def removed_files(conn: sqlite3.Connection) -> set[str]:
    stored = app_settings.get_json(conn, _REMOVED_SETTING) or {}
    return {str(x) for x in stored.get('files') or []}

def set_removed(conn: sqlite3.Connection, name: str, gone: bool) -> None:
    current = removed_files(conn)
    current = current | {name} if gone else current - {name}
    app_settings.set_json(conn, _REMOVED_SETTING, {'files': sorted(current)})
_WALL_CACHE: dict[str, frozenset[str]] = {}

def foreign_files(gid: str) -> frozenset[str]:
    if gid in _WALL_CACHE:
        return _WALL_CACHE[gid]
    from . import workshop_files as weights_plan
    table, _unresolved, _fault = weights_plan._required_for(list(genres.ids()))
    out = frozenset((_basename(name) for name, row in table.items() if row.get('genres') and gid not in row['genres']))
    _WALL_CACHE[gid] = out
    return out

def files(conn: sqlite3.Connection, gid: str) -> dict[str, Any]:
    if gid not in genres.ids():
        raise WorkshopError(f'Unknown setting {gid!r}.')
    report = available(conn)
    wall = foreign_files(gid)
    hide = set(hidden(conn, gid))
    gone = removed_files(conn)

    def listed(names: list[str]) -> list[dict[str, Any]]:
        return [{'file': n, 'hidden': n in hide} for n in sorted(names or []) if _basename(n) not in wall and n not in gone]
    return {'reported': report is not None, 'reported_at': (report or {}).get('reported_at', ''), 'sources': (report or {}).get('sources', []), 'pod': (report or {}).get('pod', ''), 'loras': listed((report or {}).get('loras') or []), 'models': listed((report or {}).get('models') or []), **sampler_options(report)}

def check_files(conn: sqlite3.Connection, gid: str, change: Any, already: set[str]) -> None:
    rc = _rc()
    canonical = rc.normalise(change)
    added = rc.added_files(canonical)
    wall = foreign_files(gid)
    report = available(conn)
    options = sampler_options(report)
    for key, what in (('sampler', 'samplers'), ('scheduler', 'schedulers')):
        if key in canonical and canonical[key] not in options[what]:
            raise WorkshopError(f'{canonical[key]} is not a {key} this renderer lists.')
    known = (set((report or {}).get('loras') or []) | set((report or {}).get('models') or [])) - removed_files(conn)
    for name in [*added['loras'], *added['models']]:
        if name in already:
            continue
        if _basename(name) in wall:
            raise WorkshopError(f"{name} is loaded only by another setting's recipes, so this setting does not offer it.")
        if report is None:
            raise WorkshopError('The renderer has no file list yet. It appears once Studio reaches the renderer; until then a column can only re-weight or remove what the frames already load, or change steps and CFG.')
        if name not in known:
            raise WorkshopError(f"{name} is not among the renderer's files (last report {report.get('reported_at', '?')}).")

def _current_render(conn: sqlite3.Connection, image_id: str, subject: str='image') -> dict | None:
    return one(conn, 'SELECT * FROM renders WHERE subject_type = ? AND subject_id = ? ORDER BY revision DESC LIMIT 1', (subject, image_id))

def timing(execution: Any) -> dict[str, Any]:
    try:
        data = execution if isinstance(execution, dict) else json.loads(execution or '{}')
    except (TypeError, ValueError):
        return {}
    receipt = (data or {}).get('receipt') or {}
    clock = receipt.get('timing') or {}
    rate = (receipt.get('backend') or {}).get('rate') or {}
    out: dict[str, Any] = {}
    if clock.get('render_seconds') is not None:
        out['render_seconds'] = float(clock['render_seconds'])
    elif (clock.get('phases') or {}).get('execute') is not None:
        out['execute_seconds'] = float(clock['phases']['execute'])
    elif receipt.get('provider_elapsed_seconds') is not None:
        out['execute_seconds'] = float(receipt['provider_elapsed_seconds'])
    if rate.get('gpu_type'):
        out['gpu'] = str(rate['gpu_type'])
    if out.get('render_seconds') is not None and rate.get('cost_per_hr'):
        out['cost'] = round(out['render_seconds'] * float(rate['cost_per_hr']) / 3600.0, 5)
    return out

def _spec_of(render: dict | None) -> dict:
    if not render:
        return {}
    try:
        recipe = json.loads(render.get('recipe') or '{}')
    except (TypeError, ValueError):
        return {}
    spec = (recipe.get('execution') or {}).get('spec') if isinstance(recipe, dict) else None
    return spec if isinstance(spec, dict) else {}

def _stack(spec: dict) -> dict[str, Any]:
    _rc()
    from engine.rendering.graph import DEFAULTS
    recipe = spec.get('resolved_recipe') or {}
    knobs = spec.get('render_recipe') or {}
    return {'recipe_id': spec.get('recipe_id', ''), 'base_recipe_id': knobs.get('minted_base_recipe_id') and spec.get('recipe_id') or knobs.get('declared_recipe_id') or spec.get('recipe_id', ''), 'steps': recipe.get('steps', DEFAULTS.get('steps')), 'cfg': recipe.get('cfg', DEFAULTS.get('cfg')), 'sampler': recipe.get('sampler') or DEFAULTS.get('sampler'), 'scheduler': recipe.get('scheduler') or DEFAULTS.get('scheduler'), 'engine': str(recipe.get('engine') or 'ksampler').lower(), 'model': recipe.get('model') or DEFAULTS.get('model'), 'loras': [[str(n), float(w)] for n, w in recipe.get('loras') or []]}

def official(conn: sqlite3.Connection, gid: str) -> list[dict[str, Any]]:
    from .. import recipe_bank
    if gid not in genres.ids():
        raise WorkshopError(f'Unknown setting {gid!r}.')
    rc = _rc()
    out: list[dict[str, Any]] = []
    for rid in genres.pack(gid).get('recipes') or []:
        rid = str(rid).strip()
        try:
            recipe = recipe_bank.get_recipe(rid)
        except recipe_bank.RecipeBankError:
            continue
        out.append({'id': rid, 'label': rid, 'minted': False, 'stack': _stack({'recipe_id': rid, 'resolved_recipe': recipe})})
    for minted in minted_recipes.offered(conn, gid):
        try:
            recipe = rc.apply(minted_recipes.base_definition(minted['base_recipe_id']), minted['change'])
        except (recipe_bank.RecipeBankError, rc.ChangeRefused):
            continue
        out.append({'id': minted['id'], 'label': minted['label'] or minted['id'], 'minted': True, 'stack': _stack({'recipe_id': minted['id'], 'resolved_recipe': recipe})})
    return out

def _frame(conn: sqlite3.Connection, subject: str, row: dict, position: int, label: str='') -> dict[str, Any]:
    render = _current_render(conn, row['id'], subject)
    spec = _spec_of(render)
    return {'image_id': row['id'], 'position': position, 'label': label, 'render_id': (render or {}).get('id'), 'file_path': (render or {}).get('file_path'), 'width': (render or {}).get('width'), 'height': (render or {}).get('height'), 'frozen': bool(spec), 'current': bool(spec) and _is_current(row, spec), 'timing': timing((json.loads((render or {}).get('recipe') or '{}') or {}).get('execution')), 'stack': _stack(spec) if spec else None}

def set_frames(conn: sqlite3.Connection, scene_id: str) -> list[dict[str, Any]]:
    return [_frame(conn, 'image', image, image['position']) for image in rows(conn, 'SELECT id, position, prompt FROM images WHERE scene_id = ? ORDER BY position', (scene_id,))]

def _subject_row(conn: sqlite3.Connection, kind: str, row_id: str) -> dict | None:
    if kind == 'card':
        return one(conn, 'SELECT id, id AS card_id, name, prompt, category FROM cards WHERE id = ? AND archived = 0', (row_id,))
    return one(conn, 'SELECT o.id, o.card_id, o.name, o.prompt, c.category, c.name AS card_name FROM outfits o JOIN cards c ON c.id = o.card_id WHERE o.id = ? AND o.archived = 0 AND c.archived = 0', (row_id,))

def _subject_label(kind: str, row: dict) -> str:
    return row['name'] if kind == 'card' else ' · '.join((p for p in (row['card_name'], row['name']) if p))

def _prompt_rows(conn: sqlite3.Connection, grid_id: str) -> list[dict]:
    return rows(conn, 'SELECT p.* FROM workshop_prompts p WHERE p.grid_id = ? ORDER BY p.created_at, p.rowid', (grid_id,))

def _prompt_spec(row: dict) -> dict:
    try:
        spec = json.loads(row.get('spec') or 'null')
    except (TypeError, ValueError):
        return {}
    return spec if isinstance(spec, dict) else {}

def _prompt_frame(row: dict, position: int, number: int) -> dict[str, Any]:
    spec = _prompt_spec(row)
    return {'image_id': row['id'], 'position': position, 'label': f'P{number:02d}', 'render_id': None, 'file_path': None, 'width': spec.get('width'), 'height': spec.get('height'), 'frozen': bool(spec), 'current': True, 'timing': {}, 'stack': _stack(spec) if spec else None, 'row_kind': 'prompt', 'typed': row['typed'], 'aspect_ratio': row['aspect_ratio'], 'repair_notes': json.loads(row['repair_notes'] or '[]')}

def _frames_of(conn: sqlite3.Connection, grid: dict) -> list[dict[str, Any]]:
    kind = grid['kind']
    if kind == 'set':
        out = set_frames(conn, grid['scene_id'])
    else:
        out = []
        for position, row_id in enumerate(grid['pool_ids']):
            row = _subject_row(conn, kind, row_id)
            if row:
                out.append(_frame(conn, kind, row, position, _subject_label(kind, row)))
    start = max([f['position'] for f in out], default=-1) + 1
    for number, row in enumerate(_prompt_rows(conn, grid['id']), start=1):
        out.append(_prompt_frame(row, start + number - 1, number))
    return out

def subjects(conn: sqlite3.Connection, gid: str, kind: str) -> list[dict[str, Any]]:
    if gid not in genres.ids():
        raise WorkshopError(f'Unknown setting {gid!r}.')
    if kind not in _ROW_KINDS:
        raise WorkshopError(f'Unknown grid kind {kind!r}.')
    if kind == 'card':
        found = rows(conn, 'SELECT id FROM cards WHERE category = ? AND archived = 0 ORDER BY created_at DESC, id', (gid,))
    else:
        found = rows(conn, 'SELECT o.id FROM outfits o JOIN cards c ON c.id = o.card_id WHERE c.category = ? AND o.archived = 0 AND c.archived = 0 ORDER BY c.created_at DESC, c.id, o.position, o.id', (gid,))
    out = []
    for item in found:
        row = _subject_row(conn, kind, item['id'])
        if not row or not age_gate.check_card(conn, row['card_id'])[0]:
            continue
        frame = _frame(conn, kind, row, 0)
        if not (frame['file_path'] and frame['frozen'] and frame['current']):
            continue
        out.append({'id': row['id'], 'name': row['name'], 'card_id': row['card_id'], 'card_name': row.get('card_name') or row['name'], 'file_path': frame['file_path'], 'width': frame['width'], 'height': frame['height']})
    return out

def _is_current(image: dict, spec: dict) -> bool:
    frozen = str(spec.get('stored_prompt') or spec.get('prompt') or '').strip()
    return bool(frozen) and frozen == str(image.get('prompt') or '').strip()

def _reference_refusal(conn: sqlite3.Connection, image: dict, spec: dict) -> str | None:
    reference = spec.get('reference') or {}
    if not reference:
        return None
    for key in ('card_id', 'source_card_id'):
        card_id = reference.get(key)
        if card_id:
            ok, msg, _card = age_gate.check_card(conn, card_id)
            if not ok:
                return msg
    card_id = reference.get('card_id')
    if card_id and card_id not in set(age_gate.image_cast_card_ids(conn, image)):
        return 'This frame was rendered from a picture of someone this shot no longer casts, so it cannot be rendered again like for like.'
    return None

def sets(conn: sqlite3.Connection, gid: str, query: str='', limit: int=60) -> list[dict]:
    if gid not in genres.ids():
        raise WorkshopError(f'Unknown setting {gid!r}.')
    text = ' '.join(str(query or '').split())
    params: list[Any] = [gid]
    clause = ''
    if text:
        clause = ' AND (s.title LIKE ? OR CAST(s.set_no AS TEXT) LIKE ?)'
        params += [f'%{text}%', f"%{text.lstrip('#')}%"]
    found = rows(conn, f'SELECT s.id, s.title, s.set_no, s.aspect_ratio, s.recipe_id, s.updated_at, (SELECT COUNT(*) FROM images i WHERE i.scene_id = s.id) AS shots FROM scenes s WHERE s.category = ? AND COALESCE(s.archived, 0) = 0{clause} ORDER BY COALESCE(s.set_no, 0) DESC, s.updated_at DESC LIMIT ?', (*params, max(1, min(int(limit), 200))))
    out = []
    for scene in found:
        strip = []
        for image in rows(conn, 'SELECT id FROM images WHERE scene_id = ? ORDER BY position LIMIT 8', (scene['id'],)):
            render = _current_render(conn, image['id'])
            if render and render.get('file_path'):
                strip.append({'file_path': render['file_path'], 'width': render['width'], 'height': render['height']})
        out.append({**scene, 'strip': strip})
    return out

def _grid_row(conn: sqlite3.Connection, grid_id: str) -> dict:
    grid = one(conn, 'SELECT * FROM workshop_grids WHERE id = ?', (grid_id,))
    if grid is None:
        raise WorkshopError('No such grid.')
    grid['row_ids'] = json.loads(grid['row_ids'] or '[]')
    grid['pool_ids'] = json.loads(grid['pool_ids'] or '[]')
    grid['column_defs'] = json.loads(grid['column_defs'] or '[]')
    return grid

def _recipe_id_for(grid_id: str, key: str) -> str:
    return f"grid-{grid_id.split('_', 1)[-1]}-{key}"

def create(conn: sqlite3.Connection, gid: str, scene_id: str, title: str='') -> dict:
    scene = one(conn, 'SELECT id, category, title FROM scenes WHERE id = ?', (scene_id,))
    if scene is None:
        raise WorkshopError('No such set.')
    if scene['category'] != gid:
        raise WorkshopError('That set belongs to another setting.')
    frames = [f for f in set_frames(conn, scene_id) if f['file_path']]
    if not frames:
        raise WorkshopError('This set has no rendered frame yet, so there is nothing to compare.')
    grid_id = new_id('wsg')
    stamp = now_iso()
    conn.execute("INSERT INTO workshop_grids (id, genre, scene_id, title, row_ids, column_defs, created_at, updated_at) VALUES (?, ?, ?, ?, ?, '[]', ?, ?)", (grid_id, gid, scene_id, (title or scene['title'] or '').strip()[:120], json.dumps([f['image_id'] for f in frames]), stamp, stamp))
    conn.commit()
    return get(conn, grid_id)

def create_from(conn: sqlite3.Connection, gid: str, kind: str, row_ids: list[str], title: str='') -> dict:
    offered = {s['id'] for s in subjects(conn, gid, kind)}
    if not row_ids:
        raise WorkshopError('Pick at least one row.')
    if len(set(row_ids)) != len(row_ids):
        raise WorkshopError('A row appears twice.')
    if len(row_ids) > MAX_ROWS:
        raise WorkshopError(f'A grid holds at most {MAX_ROWS} rows.')
    if any((row_id not in offered for row_id in row_ids)):
        raise WorkshopError('A row is not available in this setting, or has no frame that can be rendered again.')
    grid_id = new_id('wsg')
    stamp = now_iso()
    conn.execute("INSERT INTO workshop_grids (id, genre, kind, title, row_ids, pool_ids, column_defs, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, '[]', ?, ?)", (grid_id, gid, kind, ' '.join(title.split())[:120], json.dumps(row_ids), json.dumps(row_ids), stamp, stamp))
    conn.commit()
    return get(conn, grid_id)

def _age_refusal(text: str) -> str | None:
    for found in _STATED_AGE.finditer(text or ''):
        token = next((g for g in found.groups() if g))
        if not token.isdigit() or int(token) < age_gate.MIN_AGE:
            return f'It states an age (“{found.group(0)}”). Write every age in digits, {age_gate.MIN_AGE} or over.'
    return None

def _typed_lines(text: str) -> list[str]:
    lines = [' '.join(line.split()) for line in str(text or '').splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        raise WorkshopError('Type a prompt, one per line.')
    long = next((n for n, line in enumerate(lines, 1) if len(line) > MAX_PROMPT), None)
    if long:
        raise WorkshopError(f'Prompt {long} is longer than {MAX_PROMPT} characters.')
    return lines

def _insert_prompts(conn: sqlite3.Connection, grid: dict, lines: list[str]) -> list[str]:
    typed_rows = one(conn, 'SELECT COUNT(*) AS n FROM workshop_prompts WHERE grid_id = ?', (grid['id'],))['n']
    kept_other = len([i for i in grid['row_ids'] if not str(i).startswith('wsp_')])
    if kept_other + typed_rows + len(lines) > MAX_ROWS:
        raise WorkshopError(f'A grid holds at most {MAX_ROWS} rows, dropped typed rows included.')
    aspect = str(genres.pack(grid['genre']).get('default_aspect_ratio') or '').strip()
    if not aspect:
        raise WorkshopError('This setting declares no default canvas.')
    repaired = [prompt_repair.repair(typed, grid['genre']) for typed in lines]
    for number, (prompt, _notes) in enumerate(repaired, 1):
        why = _age_refusal(prompt)
        if why:
            raise WorkshopError(f'Prompt {number}: {why}')
    stamp = now_iso()
    ids: list[str] = []
    for typed, (prompt, notes) in zip(lines, repaired):
        for note in notes:
            logger.info('workshop prompt row repair (grid %s): %s', grid['id'], note)
        row_id = new_id('wsp')
        conn.execute('INSERT INTO workshop_prompts (id, grid_id, typed, prompt, repair_notes, aspect_ratio, seed, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (row_id, grid['id'], typed, prompt, json.dumps(notes), aspect, secrets.randbelow(2 ** 31 - 1) + 1, stamp))
        ids.append(row_id)
    return ids

def create_prompt_grid(conn: sqlite3.Connection, gid: str, text: str, title: str='') -> dict:
    if gid not in genres.ids():
        raise WorkshopError(f'Unknown setting {gid!r}.')
    lines = _typed_lines(text)
    grid_id = new_id('wsg')
    stamp = now_iso()
    conn.execute("INSERT INTO workshop_grids (id, genre, kind, title, row_ids, pool_ids, column_defs, created_at, updated_at) VALUES (?, ?, 'prompt', ?, '[]', '[]', ?, ?, ?)", (grid_id, gid, ' '.join((title or lines[0]).split())[:120], json.dumps([_FIRST_PROMPT_COLUMN], separators=(',', ':')), stamp, stamp))
    try:
        ids = _insert_prompts(conn, _grid_row(conn, grid_id), lines)
    except BaseException:
        conn.rollback()
        raise
    conn.execute('UPDATE workshop_grids SET row_ids = ? WHERE id = ?', (json.dumps(ids), grid_id))
    conn.commit()
    return _frozen_now(conn, grid_id)

def add_prompts(conn: sqlite3.Connection, grid_id: str, text: str) -> dict:
    grid = _grid_row(conn, grid_id)
    if grid['archived_at']:
        raise WorkshopError('This grid is archived.')
    lines = _typed_lines(text)
    try:
        ids = _insert_prompts(conn, grid, lines)
    except BaseException:
        conn.rollback()
        raise
    conn.execute('UPDATE workshop_grids SET row_ids = ?, updated_at = ? WHERE id = ?', (json.dumps(grid['row_ids'] + ids), now_iso(), grid_id))
    conn.commit()
    return _frozen_now(conn, grid_id)

def _frozen_now(conn: sqlite3.Connection, grid_id: str) -> dict:
    reasons = _freeze_prompts(conn, _grid_row(conn, grid_id))
    out = get(conn, grid_id)
    out['refused'] = [{'image_id': k, 'column_key': None, 'reason': v} for k, v in reasons.items()]
    return out

def _prompt_row_refusal(conn: sqlite3.Connection, row: dict) -> str | None:
    return _age_refusal(row.get('prompt') or '')

def _freeze_prompts(conn: sqlite3.Connection, grid: dict) -> dict[str, str]:
    from .moderation import ModerationUnavailable
    from .render_specs import _website
    website = _website()
    from engine.farm.execution import ArmRefused, ReferenceRefused
    kept = set(grid['row_ids'])
    reasons: dict[str, str] = {}
    for row in _prompt_rows(conn, grid['id']):
        if row['id'] not in kept or _prompt_spec(row):
            continue
        why = _prompt_row_refusal(conn, row)
        if why:
            reasons[row['id']] = why
            continue
        try:
            spec = website.freeze_workshop_prompt(conn, row['id'])
        except (ReferenceRefused, ArmRefused, ModerationUnavailable, ValueError) as exc:
            reasons[row['id']] = str(exc)[:300]
            continue
        except Exception as exc:
            logger.exception('workshop prompt row %s could not be frozen', row['id'])
            reasons[row['id']] = f'This prompt could not be prepared: {type(exc).__name__}: {exc}'[:300]
            continue
        conn.execute('UPDATE workshop_prompts SET spec = ? WHERE id = ? AND spec IS NULL', (json.dumps(spec, separators=(',', ':')), row['id']))
        conn.commit()
    return reasons

def _rendered_change(execution: Any) -> dict | None:
    try:
        data = execution if isinstance(execution, dict) else json.loads(execution or '{}')
    except (TypeError, ValueError):
        return None
    spec = (data or {}).get('spec') or {}
    return spec.get('recipe_change') if isinstance(spec.get('recipe_change'), dict) else None

def _cells(conn: sqlite3.Connection, grid_id: str, changes: dict[str, Any] | None=None) -> list[dict]:
    rc = _rc()
    found = rows(conn, 'SELECT c.*, r.state AS render_state, r.file_path, r.error AS render_error, r.width, r.height, r.recipe_id, r.execution FROM workshop_cells c LEFT JOIN lab_renders r ON r.id = c.lab_render_id WHERE c.grid_id = ?', (grid_id,))
    ids = [c['lab_render_id'] for c in found if c['lab_render_id']]
    jobs: dict[str, dict] = {}
    for start in range(0, len(ids), 400):
        chunk = ids[start:start + 400]
        marks = ','.join(('?' for _ in chunk))
        for job in rows(conn, f"SELECT id, state, error, target_id, created_at FROM jobs WHERE target_type = 'lab_render' AND target_id IN ({marks}) ORDER BY created_at", tuple(chunk)):
            jobs[job['target_id']] = job
    out = []
    for cell in found:
        job = jobs.get(cell['lab_render_id'] or '')
        if cell['column_key'] == SITE:
            state = 'site'
        elif cell['render_state'] in ('done', 'error'):
            state = cell['render_state']
        elif job is not None:
            state = 'error' if job['state'] == 'error' else job['state']
        else:
            state = cell['render_state'] or 'empty'
        obsolete = False
        rendered_change = None
        if state == 'done' and changes is not None and (cell['column_key'] in changes):
            was = _rendered_change(cell.get('execution'))
            if was is not None:
                was = rc.normalise(was)
                obsolete = was != rc.normalise(changes[cell['column_key']])
                rendered_change = was if obsolete else None
        out.append({'image_id': cell['image_id'], 'column_key': cell['column_key'], 'starred': bool(cell['starred']), 'discarded': bool(cell['discarded_at']), 'state': state, 'obsolete': obsolete, 'rendered_change': rendered_change, 'file_path': cell['file_path'], 'width': cell['width'], 'height': cell['height'], 'error': cell['render_error'] or (job or {}).get('error'), 'lab_render_id': cell['lab_render_id'], 'timing': timing(cell.get('execution')) if state == 'done' else {}})
    return out

def get(conn: sqlite3.Connection, grid_id: str) -> dict:
    grid = _grid_row(conn, grid_id)
    frames = {f['image_id']: f for f in _frames_of(conn, grid)}
    scene = one(conn, 'SELECT title, set_no, recipe_id, aspect_ratio FROM scenes WHERE id = ?', (grid['scene_id'],)) or {}
    kept = [frames[i] for i in grid['row_ids'] if i in frames]
    removed = [f for i, f in frames.items() if i not in grid['row_ids'] and (f['file_path'] or f.get('row_kind') == 'prompt')]
    base = next((f['stack'] for f in kept if f['stack']), None)
    minted_ids = {c.get('minted_id') for c in grid['column_defs'] if c.get('minted_id')}
    minted = {rid: minted_recipes.get(conn, rid) for rid in minted_ids}
    return {'id': grid['id'], 'genre': grid['genre'], 'kind': grid['kind'], 'scene_id': grid['scene_id'], 'title': grid['title'], 'set_title': scene.get('title', ''), 'set_no': scene.get('set_no'), 'created_at': grid['created_at'], 'updated_at': grid['updated_at'], 'archived': bool(grid['archived_at']), 'rows': kept, 'removed_rows': removed, 'columns': [{**c, 'recipe_id': _recipe_id_for(grid['id'], c['key']), 'minted': minted.get(c.get('minted_id') or '')} for c in grid['column_defs']], 'base': base, 'next_key': _next_key(conn, grid), 'cells': _cells(conn, grid_id, {c['key']: c.get('change') for c in grid['column_defs']})}

def _cover(conn: sqlite3.Connection, grid: dict) -> str | None:
    subject = _SUBJECT_OF[grid['kind']]
    starred = one(conn, 'SELECT c.column_key, c.image_id, r.file_path FROM workshop_cells c LEFT JOIN lab_renders r ON r.id = c.lab_render_id WHERE c.grid_id = ? AND c.starred = 1 AND c.discarded_at IS NULL ORDER BY c.created_at LIMIT 1', (grid['id'],))
    if starred:
        if starred['column_key'] == SITE:
            render = _current_render(conn, starred['image_id'], subject)
            if render and render.get('file_path'):
                return render['file_path']
        elif starred['file_path']:
            return starred['file_path']
    done = one(conn, "SELECT r.file_path FROM workshop_cells c JOIN lab_renders r ON r.id = c.lab_render_id WHERE c.grid_id = ? AND r.state = 'done' AND c.discarded_at IS NULL ORDER BY r.finished_at LIMIT 1", (grid['id'],))
    if done and done['file_path']:
        return done['file_path']
    for image_id in json.loads(grid['row_ids'] or '[]'):
        render = _current_render(conn, image_id, subject)
        if render and render.get('file_path'):
            return render['file_path']
    return None

def list_grids(conn: sqlite3.Connection, gid: str) -> list[dict]:
    out = []
    for grid in rows(conn, 'SELECT * FROM workshop_grids WHERE genre = ? AND archived_at IS NULL ORDER BY updated_at DESC', (gid,)):
        counts = {'done': 0, 'queued': 0, 'running': 0, 'error': 0, 'starred': 0}
        for cell in _cells(conn, grid['id']):
            if cell['state'] in counts:
                counts[cell['state']] += 1
            if cell['starred'] and (not cell['discarded']):
                counts['starred'] += 1
        scene = one(conn, 'SELECT title, set_no FROM scenes WHERE id = ?', (grid['scene_id'],)) or {}
        out.append({'id': grid['id'], 'kind': grid['kind'], 'title': grid['title'], 'set_title': scene.get('title', ''), 'set_no': scene.get('set_no'), 'updated_at': grid['updated_at'], 'rows': len(json.loads(grid['row_ids'] or '[]')), 'columns': len(json.loads(grid['column_defs'] or '[]')), 'counts': counts, 'cover': _cover(conn, grid)})
    return out

def _used_keys(conn: sqlite3.Connection, grid: dict) -> set[str]:
    prefix = _recipe_id_for(grid['id'], '')
    found = rows(conn, 'SELECT DISTINCT recipe_id FROM lab_renders WHERE substr(recipe_id, 1, ?) = ?', (len(prefix), prefix))
    return {r['recipe_id'][len(prefix):] for r in found} | {c['key'] for c in grid['column_defs']}

def _next_key(conn: sqlite3.Connection, grid: dict) -> str:
    numbers = [int(k[1:]) for k in _used_keys(conn, grid) if _COLUMN_KEY.match(k)]
    return f'c{max([1, *numbers]) + 1}'

def _rendered_columns(conn: sqlite3.Connection, grid_id: str) -> set[str]:
    return {r['column_key'] for r in rows(conn, 'SELECT DISTINCT column_key FROM workshop_cells WHERE grid_id = ? AND lab_render_id IS NOT NULL', (grid_id,))}

def _stack_files(conn: sqlite3.Connection, grid: dict) -> set[str]:
    out: set[str] = set()
    for frame in _frames_of(conn, grid):
        if frame['stack']:
            out |= {name for name, _ in frame['stack']['loras']}
            if frame['stack'].get('model'):
                out.add(frame['stack']['model'])
    return out

def _grid_base(conn: sqlite3.Connection, grid: dict) -> str:
    frames = {f['image_id']: f for f in _frames_of(conn, grid)}
    for image_id in grid['row_ids']:
        stack = (frames.get(image_id) or {}).get('stack')
        if stack:
            return str(stack.get('base_recipe_id') or '')
    return ''

def remember_all(conn: sqlite3.Connection) -> dict:
    remembered: list[list[str]] = []
    empty: list[list[str]] = []
    for row in rows(conn, 'SELECT id FROM workshop_grids ORDER BY created_at, id'):
        grid = _grid_row(conn, row['id'])
        base = _grid_base(conn, grid)
        for column in grid['column_defs']:
            where = [grid['id'], column['key']]
            if column_history.remember(conn, grid['genre'], column.get('change'), label=column.get('label') or '', base_recipe_id=base):
                remembered.append(where)
            else:
                empty.append(where)
    grids = {_recipe_id_for(r['id'], ''): r for r in rows(conn, 'SELECT id, genre FROM workshop_grids')}
    earlier = 0
    for lab in rows(conn, "SELECT recipe_id, execution FROM lab_renders WHERE recipe_id LIKE 'grid-%'"):
        prefix = str(lab['recipe_id']).rsplit('-', 1)[0] + '-'
        grid = grids.get(prefix)
        change = _rendered_change(lab['execution'])
        if grid and change and (column_history.canonical(change) != '{}') and (not column_history.holds(conn, grid['genre'], change)):
            column_history.remember(conn, grid['genre'], change)
            earlier += 1
    conn.commit()
    return {'remembered': remembered, 'empty': empty, 'earlier': earlier}

def unremembered(conn: sqlite3.Connection) -> list[list[str]]:
    missing: list[list[str]] = []
    for row in rows(conn, 'SELECT id, genre, column_defs FROM workshop_grids ORDER BY created_at, id'):
        for column in json.loads(row['column_defs'] or '[]'):
            if not column_history.holds(conn, row['genre'], column.get('change')):
                missing.append([row['id'], column['key']])
    return missing

def update(conn: sqlite3.Connection, grid_id: str, *, title: str | None=None, row_ids: list[str] | None=None, column_defs: list[dict] | None=None) -> dict:
    rc = _rc()
    grid = _grid_row(conn, grid_id)
    sets_: list[str] = []
    values: list[Any] = []
    if title is not None:
        sets_.append('title = ?')
        values.append(' '.join(title.split())[:120])
    if row_ids is not None:
        shots = {f['image_id'] for f in _frames_of(conn, grid) if f['file_path'] or f.get('row_kind') == 'prompt'}
        unknown = [i for i in row_ids if i not in shots]
        if unknown:
            raise WorkshopError('A row names a frame that is not a rendered shot of this set.')
        if not row_ids:
            raise WorkshopError('A grid keeps at least one row.')
        if len(set(row_ids)) != len(row_ids):
            raise WorkshopError('A frame appears twice in the rows.')
        sets_.append('row_ids = ?')
        values.append(json.dumps(list(row_ids)))
    if column_defs is not None:
        if len(column_defs) > MAX_COLUMNS:
            raise WorkshopError(f"A grid holds at most {MAX_COLUMNS} columns besides the site's.")
        old = {c['key']: c for c in grid['column_defs']}
        used = _used_keys(conn, grid)
        rendered = _rendered_columns(conn, grid_id)
        already = _stack_files(conn, grid)
        clean: list[dict] = []
        seen: set[str] = set()
        to_remember: list[dict] = []
        for column in column_defs:
            key = str((column or {}).get('key') or '')
            if not _COLUMN_KEY.match(key) or key in seen:
                raise WorkshopError(f'Column key {key!r} is not a fresh c<number>.')
            seen.add(key)
            if key not in old and key in used:
                raise WorkshopError(f'Column key {key} belonged to a removed column; a new column takes {_next_key(conn, grid)}.')
            label = ' '.join(str(column.get('label') or '').split())[:MAX_LABEL]
            try:
                change = rc.normalise(column.get('change'))
            except rc.ChangeRefused as exc:
                raise WorkshopError(f'Column {label or key}: {exc}') from exc
            unchanged = key in old and change == rc.normalise(old[key].get('change'))
            if not unchanged:
                check_files(conn, grid['genre'], change, already)
                to_remember.append({'label': label, 'change': change})
            if key in old and key in rendered and (not unchanged):
                conn.execute("DELETE FROM jobs WHERE state IN ('queued', 'running') AND target_type = 'lab_render' AND target_id IN (SELECT lab_render_id FROM workshop_cells WHERE grid_id = ? AND column_key = ? AND lab_render_id IS NOT NULL)", (grid_id, key))
                conn.execute("UPDATE lab_renders SET state = 'error', error = ? WHERE state <> 'done' AND id IN (SELECT lab_render_id FROM workshop_cells WHERE grid_id = ? AND column_key = ? AND lab_render_id IS NOT NULL)", ('The column changed before this frame rendered; RENDER queues it with the new values.', grid_id, key))
            entry = {'key': key, 'label': label, 'change': change}
            if old.get(key, {}).get('minted_id') and unchanged:
                entry['minted_id'] = old[key]['minted_id']
            clean.append(entry)
        dropped = [k for k in old if k not in seen]
        for key in dropped:
            conn.execute("DELETE FROM jobs WHERE state IN ('queued', 'running') AND target_type = 'lab_render' AND target_id IN (SELECT lab_render_id FROM workshop_cells WHERE grid_id = ? AND column_key = ? AND lab_render_id IS NOT NULL)", (grid_id, key))
            conn.execute('DELETE FROM workshop_cells WHERE grid_id = ? AND column_key = ?', (grid_id, key))
        sets_.append('column_defs = ?')
        values.append(json.dumps(clean, separators=(',', ':')))
        if any((c['change'] for c in to_remember)):
            base = _grid_base(conn, grid)
            for entry in to_remember:
                column_history.remember(conn, grid['genre'], entry['change'], label=entry['label'], base_recipe_id=base)
    if sets_:
        sets_.append('updated_at = ?')
        values.append(now_iso())
        conn.execute(f"UPDATE workshop_grids SET {', '.join(sets_)} WHERE id = ?", (*values, grid_id))
        conn.commit()
    return get(conn, grid_id)

def _cell(conn: sqlite3.Connection, grid_id: str, image_id: str, key: str) -> dict:
    found = one(conn, 'SELECT * FROM workshop_cells WHERE grid_id = ? AND image_id = ? AND column_key = ?', (grid_id, image_id, key))
    if found:
        return found
    cell_id = new_id('wsc')
    conn.execute('INSERT INTO workshop_cells (id, grid_id, image_id, column_key, created_at) VALUES (?, ?, ?, ?, ?)', (cell_id, grid_id, image_id, key, now_iso()))
    return one(conn, 'SELECT * FROM workshop_cells WHERE id = ?', (cell_id,))

def mark(conn: sqlite3.Connection, grid_id: str, image_id: str, column_key: str, *, starred: bool | None=None, discarded: bool | None=None) -> dict:
    grid = _grid_row(conn, grid_id)
    if image_id not in grid['row_ids']:
        raise WorkshopError('That frame is not a row of this grid.')
    if column_key != SITE and column_key not in {c['key'] for c in grid['column_defs']}:
        raise WorkshopError('No such column.')
    cell = _cell(conn, grid_id, image_id, column_key)
    if starred is not None:
        conn.execute('UPDATE workshop_cells SET starred = ? WHERE id = ?', (1 if starred else 0, cell['id']))
    if discarded is not None:
        conn.execute('UPDATE workshop_cells SET discarded_at = ? WHERE id = ?', (now_iso() if discarded else None, cell['id']))
    conn.execute('UPDATE workshop_grids SET updated_at = ? WHERE id = ?', (now_iso(), grid_id))
    conn.commit()
    return next((c for c in _cells(conn, grid_id, {c['key']: c.get('change') for c in grid['column_defs']}) if c['image_id'] == image_id and c['column_key'] == column_key))

def _row_name(frame: dict) -> str:
    return frame.get('label') or f"IMG {int(frame['position']) + 1:02d}"

def _run_for_row(conn: sqlite3.Connection, grid: dict, image_id: str, frame: dict, spec: dict, stamp: str) -> str:
    held = one(conn, 'SELECT r.run_id FROM workshop_cells c JOIN lab_renders r ON r.id = c.lab_render_id WHERE c.grid_id = ? AND c.image_id = ? LIMIT 1', (grid['id'], image_id))
    if held:
        return held['run_id']
    run_id = new_id('lab')
    if frame.get('row_kind') == 'prompt':
        conn.execute("INSERT INTO lab_runs (id, source_type, source_id, source_label, prompt, negative_prompt, aspect_ratio, seed, master_recipe, created_at) VALUES (?, 'image', ?, ?, ?, ?, ?, ?, ?, ?)", (run_id, image_id, f"Grid · {grid['title']} · {_row_name(frame)}"[:200], spec.get('stored_prompt') or spec.get('prompt') or '', spec.get('negative') or '', frame.get('aspect_ratio') or '', int(spec.get('seed') or 0), spec.get('recipe_id') or '', stamp))
        return run_id
    subject = _SUBJECT_OF[grid['kind']]
    render = _current_render(conn, image_id, subject) or {}
    conn.execute('INSERT INTO lab_runs (id, source_type, source_id, source_label, prompt, negative_prompt, aspect_ratio, seed, master_recipe, master_render_path, master_prompt, master_seed, master_provider, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (run_id, subject, image_id, f"Grid · {grid['title']} · {_row_name(frame)}"[:200], spec.get('stored_prompt') or spec.get('prompt') or '', spec.get('negative') or '', (spec.get('render_recipe') or {}).get('aspect_ratio') or '', int(spec.get('seed') or 0), spec.get('recipe_id') or '', render.get('file_path') or '', render.get('prompt_snapshot') or '', render.get('seed'), render.get('provider') or '', stamp))
    return run_id

def render(conn: sqlite3.Connection, pools, grid_id: str) -> dict:
    from .jobs import PRIORITY_LAB
    from .render_specs import _website
    _website()
    from engine.farm.execution import respec
    rc = _rc()
    unfrozen = _freeze_prompts(conn, _grid_row(conn, grid_id))
    if not conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    try:
        return _render(conn, pools, grid_id, rc, respec, PRIORITY_LAB, unfrozen)
    except BaseException:
        if conn.in_transaction:
            conn.rollback()
        raise

def _render(conn: sqlite3.Connection, pools, grid_id: str, rc, respec, priority: int, unfrozen: dict[str, str] | None=None) -> dict:
    grid = _grid_row(conn, grid_id)
    if grid['archived_at']:
        raise WorkshopError('This grid is archived.')
    if not grid['column_defs']:
        raise WorkshopError("Add a column first: column 1 is the site's own render.")
    frames = {f['image_id']: f for f in _frames_of(conn, grid)}
    subject = _SUBJECT_OF[grid['kind']]
    refused: list[dict] = []
    gated: dict[str, dict] = {}
    prompts = {r['id']: r for r in _prompt_rows(conn, grid_id)}
    for image_id in grid['row_ids']:
        frame = frames.get(image_id)
        if image_id in prompts:
            row = prompts[image_id]
            why = _prompt_row_refusal(conn, row)
            spec = _prompt_spec(row)
            if frame is None:
                refused.append({'image_id': image_id, 'column_key': None, 'reason': 'This row is gone.'})
            elif why:
                refused.append({'image_id': image_id, 'column_key': None, 'reason': why})
            elif not spec:
                refused.append({'image_id': image_id, 'column_key': None, 'reason': (unfrozen or {}).get(image_id) or 'This prompt could not be prepared for rendering.'})
            else:
                gated[image_id] = {'frame': frame, 'spec': spec}
            continue
        image = one(conn, 'SELECT * FROM images WHERE id = ?', (image_id,)) if subject == 'image' else _subject_row(conn, subject, image_id)
        if frame is None or image is None:
            refused.append({'image_id': image_id, 'column_key': None, 'reason': 'This shot is gone.'})
            continue
        ok, msg = age_gate.check_image_cast(conn, image) if subject == 'image' else age_gate.check_card(conn, image['card_id'])[:2]
        if not ok:
            refused.append({'image_id': image_id, 'column_key': None, 'reason': msg})
            continue
        spec = _spec_of(_current_render(conn, image_id, subject))
        if not spec:
            refused.append({'image_id': image_id, 'column_key': None, 'reason': 'This frame has no frozen render record, so it cannot be rendered again like for like.'})
            continue
        if not _is_current(image, spec):
            refused.append({'image_id': image_id, 'column_key': None, 'reason': 'This shot was rewritten after this frame was rendered. Render the shot again on the site, then start a new grid.'})
            continue
        why = _reference_refusal(conn, image, spec) if subject == 'image' else 'This frame was rendered from a reference picture.' if spec.get('reference') else None
        if why:
            refused.append({'image_id': image_id, 'column_key': None, 'reason': why})
            continue
        gated[image_id] = {'frame': frame, 'spec': spec}
    existing = {(c['image_id'], c['column_key']): c for c in _cells(conn, grid_id, {c['key']: c.get('change') for c in grid['column_defs']})}
    stamp = now_iso()
    specs: list[dict] = []
    for column in grid['column_defs']:
        recipe_id = _recipe_id_for(grid['id'], column['key'])
        for image_id in grid['row_ids']:
            if image_id not in gated:
                continue
            held = existing.get((image_id, column['key']))
            if held and held['state'] in ('queued', 'running', 'done') and (not held['obsolete']):
                continue
            try:
                frozen = respec(gated[image_id]['spec'], recipe_id, column['change'])
            except (rc.ChangeRefused, ValueError, RuntimeError) as exc:
                refused.append({'image_id': image_id, 'column_key': column['key'], 'reason': str(exc)[:300]})
                continue
            cell = _cell(conn, grid_id, image_id, column['key'])
            lab_render_id = cell['lab_render_id']
            if lab_render_id:
                conn.execute("UPDATE lab_renders SET state = 'queued', error = NULL, file_path = NULL, finished_at = NULL WHERE id = ?", (lab_render_id,))
                if held and held['obsolete']:
                    conn.execute('UPDATE workshop_cells SET starred = 0, discarded_at = NULL WHERE id = ?', (cell['id'],))
            else:
                run_id = _run_for_row(conn, grid, image_id, gated[image_id]['frame'], gated[image_id]['spec'], stamp)
                lab_render_id = new_id('labr')
                conn.execute('INSERT INTO lab_renders (id, run_id, recipe_id, created_at) VALUES (?, ?, ?, ?)', (lab_render_id, run_id, recipe_id, stamp))
                conn.execute('UPDATE workshop_cells SET lab_render_id = ? WHERE id = ?', (lab_render_id, cell['id']))
            specs.append({'lane': 'lab', 'kind': 'lab_render', 'label': f"Workshop · {grid['title'][:24]} · {column.get('label') or column['key']} · {_row_name(gated[image_id]['frame'])}", 'target_type': 'lab_render', 'target_id': lab_render_id, 'payload': {'render_spec': frozen}, 'dedupe': False, 'priority': priority})
    conn.execute('UPDATE workshop_grids SET updated_at = ? WHERE id = ?', (stamp, grid_id))
    if specs:
        pools.enqueue_many(conn, specs)
    else:
        conn.commit()
    return {'queued': len(specs), 'refused': refused, 'grid': get(conn, grid_id)}

def mint_column(conn: sqlite3.Connection, grid_id: str, column_key: str, label: str) -> dict:
    grid = _grid_row(conn, grid_id)
    column = next((c for c in grid['column_defs'] if c['key'] == column_key), None)
    if column is None:
        raise WorkshopError('No such column.')
    if column.get('minted_id'):
        raise WorkshopError(f"This column is already minted as {column['minted_id']}.")
    bases = sorted({f['stack']['base_recipe_id'] for f in _frames_of(conn, grid) if f['image_id'] in grid['row_ids'] and f['stack']})
    if not bases:
        raise WorkshopError("None of this grid's frames has a frozen render record to mint from.")
    if len(bases) > 1:
        raise WorkshopError(f"This grid's frames were rendered on more than one recipe ({', '.join(bases)}), so a column over them has no single base.")
    check_files(conn, grid['genre'], column['change'], _stack_files(conn, grid))
    try:
        recipe = minted_recipes.mint(conn, grid['genre'], label, bases[0], column['change'], source={'grid_id': grid_id, 'column_key': column_key})
    except minted_recipes.MintRefused as exc:
        raise WorkshopError(str(exc)) from exc
    defs = [{**c, 'minted_id': recipe['id']} if c['key'] == column_key else c for c in grid['column_defs']]
    if not (column.get('label') or '').strip():
        defs = [{**c, 'label': recipe['label'][:MAX_LABEL]} if c['key'] == column_key else c for c in defs]
    conn.execute('UPDATE workshop_grids SET column_defs = ?, updated_at = ? WHERE id = ?', (json.dumps(defs, separators=(',', ':')), now_iso(), grid_id))
    conn.commit()
    return recipe

def archive(conn: sqlite3.Connection, grid_id: str) -> None:
    _grid_row(conn, grid_id)
    conn.execute("DELETE FROM jobs WHERE state IN ('queued', 'running') AND target_type = 'lab_render' AND target_id IN (SELECT lab_render_id FROM workshop_cells WHERE grid_id = ? AND lab_render_id IS NOT NULL)", (grid_id,))
    conn.execute("UPDATE lab_renders SET state = 'error', error = ? WHERE state <> 'done' AND id IN (SELECT lab_render_id FROM workshop_cells WHERE grid_id = ? AND lab_render_id IS NOT NULL)", ('The grid was deleted before this frame rendered.', grid_id))
    conn.execute('UPDATE workshop_grids SET archived_at = ?, updated_at = ? WHERE id = ?', (now_iso(), now_iso(), grid_id))
    conn.commit()
