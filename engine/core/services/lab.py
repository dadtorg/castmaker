from __future__ import annotations
import sqlite3
import secrets
from ..db import new_id, now_iso, one, rows

def _effective_recipe(recipe_id: str | None) -> str:
    rid = (recipe_id or '').strip()
    if rid:
        return rid
    try:
        from .. import recipe_bank
        return str(recipe_bank.listing().get('default_id') or '').strip()
    except Exception:
        return ''

def _master_render(conn: sqlite3.Connection, subject_type: str, subject_id: str) -> dict:
    row = one(conn, 'SELECT file_path, prompt_snapshot, seed, provider FROM renders WHERE subject_type = ? AND subject_id = ? ORDER BY revision DESC LIMIT 1', (subject_type, subject_id))
    if row is None:
        return {'path': '', 'prompt': '', 'seed': None, 'provider': ''}
    return {'path': row['file_path'], 'prompt': row['prompt_snapshot'], 'seed': row['seed'], 'provider': row['provider']}

def source_of(conn: sqlite3.Connection, source_type: str, source_id: str) -> dict:
    if source_type == 'card':
        row = one(conn, 'SELECT * FROM cards WHERE id = ?', (source_id,))
        if row is None:
            raise LabError('Card not found')
        return {'label': row['name'], 'prompt': row['prompt'], 'negative_prompt': row['negative_prompt'], 'aspect_ratio': '3:4', 'master_recipe': row['recipe_id']}
    if source_type == 'outfit':
        row = one(conn, 'SELECT * FROM outfits WHERE id = ?', (source_id,))
        if row is None:
            raise LabError('Outfit not found')
        card = one(conn, 'SELECT * FROM cards WHERE id = ?', (row['card_id'],))
        return {'label': f"{(card['name'] if card else '?')} — {row['name'] or 'untitled'}", 'prompt': row['prompt'], 'negative_prompt': row['negative_prompt'], 'aspect_ratio': '3:4', 'master_recipe': (card or {}).get('recipe_id') or ''}
    if source_type == 'image':
        row = one(conn, 'SELECT * FROM images WHERE id = ?', (source_id,))
        if row is None:
            raise LabError('Image not found')
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (row['scene_id'],))
        return {'label': f"{(scene['title'] if scene else '?')} — shot {row['position'] + 1}", 'prompt': row['prompt'], 'negative_prompt': row['negative_prompt'], 'aspect_ratio': (scene or {}).get('aspect_ratio') or '3:4', 'master_recipe': (scene or {}).get('recipe_id') or ''}
    raise LabError(f'Unknown source type {source_type!r}')

def create_run(conn: sqlite3.Connection, source_type: str, source_id: str, recipe_ids: list[str], seed: int | None=None) -> dict:
    src = source_of(conn, source_type, source_id)
    if not (src['prompt'] or '').strip():
        raise LabError('This has no prompt yet — write one before comparing recipes. The lab re-renders an existing prompt, it never writes a new one.')
    if not recipe_ids:
        raise LabError('Pick at least one recipe to compare.')
    master_recipe = _effective_recipe(src['master_recipe'])
    master = _master_render(conn, source_type, source_id)
    run_id = new_id('lab')
    ts = now_iso()
    conn.execute('INSERT INTO lab_runs (id, source_type, source_id, source_label, prompt, negative_prompt, aspect_ratio, seed, master_recipe, master_render_path, master_prompt, master_seed, master_provider, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (run_id, source_type, source_id, src['label'], src['prompt'], src['negative_prompt'], src['aspect_ratio'], seed if seed is not None else int.from_bytes(secrets.token_bytes(3), 'big'), master_recipe, master['path'], master['prompt'], master['seed'], master['provider'], ts))
    for recipe_id in recipe_ids:
        if master_recipe and recipe_id == master_recipe and master['path']:
            continue
        conn.execute('INSERT INTO lab_renders (id, run_id, recipe_id, created_at) VALUES (?, ?, ?, ?)', (new_id('labr'), run_id, recipe_id, ts))
    conn.commit()
    return run_out(conn, run_id)

def run_out(conn: sqlite3.Connection, run_id: str) -> dict:
    run = one(conn, 'SELECT * FROM lab_runs WHERE id = ?', (run_id,))
    if run is None:
        raise LabError('Lab run not found')
    results = rows(conn, 'SELECT * FROM lab_renders WHERE run_id = ? ORDER BY created_at, id', (run_id,))
    out = dict(run)
    from .render_specs import execution_out
    out['results'] = [{**dict(r), 'is_master': False, 'execution': execution_out(dict(r).get('execution'))} for r in results]
    out['master'] = {'recipe_id': run['master_recipe'] or '(none set)', 'file_path': run['master_render_path'] or None, 'seed': run['master_seed'], 'provider': run['master_provider'], 'same_prompt': bool(run['master_render_path']) and ' '.join((run['master_prompt'] or '').split()) == ' '.join((run['prompt'] or '').split())}
    out['done_count'] = sum((1 for r in results if r['state'] == 'done'))
    out['pending_count'] = sum((1 for r in results if r['state'] in ('queued', 'running')))
    out['error_count'] = sum((1 for r in results if r['state'] == 'error'))
    return out

def mark(conn: sqlite3.Connection, lab_render_id: str, state: str, **fields: object) -> None:
    sets = ['state = ?']
    values: list[object] = [state]
    for key, value in fields.items():
        sets.append(f'{key} = ?')
        values.append(value)
    if state in ('done', 'error'):
        sets.append('finished_at = ?')
        values.append(now_iso())
    conn.execute(f"UPDATE lab_renders SET {', '.join(sets)} WHERE id = ?", (*values, lab_render_id))
    conn.commit()

class LabError(RuntimeError):
    pass
