from __future__ import annotations
import sqlite3
from ..db import rows
from ..services import age_gate, prompt_rules
from ..services.jobs import PRIORITY_BACKFILL, JobPools

def _stale_rows(conn: sqlite3.Connection, category: str) -> dict:
    cards = rows(conn, 'SELECT * FROM cards WHERE category = ? AND archived = 0', (category,))
    by_id = {card['id']: card for card in cards}
    stale_cards = [card for card in cards if (card['prompt'] or '').strip() and (card['prompt_hash'] or '') != prompt_rules.card_hash(card)]
    outfits = rows(conn, f"SELECT * FROM outfits WHERE archived = 0 AND card_id IN ({','.join('?' * len(by_id))})", tuple(by_id)) if by_id else []
    stale_outfits = [outfit for outfit in outfits if (outfit['prompt'] or '').strip() and (outfit['prompt_hash'] or '') != prompt_rules.outfit_hash(outfit, by_id[outfit['card_id']])]
    return {'cards': stale_cards, 'outfits': stale_outfits, 'by_id': by_id}

def _split(conn: sqlite3.Connection, found: dict) -> dict:
    by_id = found['by_id']
    held_cards = [c for c in found['cards'] if not age_gate.castable(c)]
    held_outfits = [o for o in found['outfits'] if not age_gate.castable(by_id[o['card_id']])]
    ok_cards = [c for c in found['cards'] if age_gate.castable(c)]
    ok_outfits = [o for o in found['outfits'] if age_gate.castable(by_id[o['card_id']])]
    rendered = sum((1 for subject_type, subject in [('card', c) for c in ok_cards] + [('outfit', o) for o in ok_outfits] if conn.execute('SELECT 1 FROM renders WHERE subject_type = ? AND subject_id = ? LIMIT 1', (subject_type, subject['id'])).fetchone()))
    return {'cards': ok_cards, 'outfits': ok_outfits, 'rewritable': len(ok_cards) + len(ok_outfits), 'held': len(held_cards) + len(held_outfits), 'with_renders': rendered}

def plan(conn: sqlite3.Connection, categories: list[str]) -> dict:
    genres = []
    for category in categories:
        split = _split(conn, _stale_rows(conn, category))
        genres.append({'category': category, 'rewritable': split['rewritable'], 'cards': len(split['cards']), 'outfits': len(split['outfits']), 'with_renders': split['with_renders'], 'held': split['held']})
    return {'law': prompt_rules.PROMPT_LAW_VERSION, 'genres': genres, 'total': sum((g['rewritable'] for g in genres))}

def rewrite(conn: sqlite3.Connection, pools: JobPools, *, category: str, confirm_count: int, and_render: bool=False) -> dict:
    split = _split(conn, _stale_rows(conn, category))
    if confirm_count != split['rewritable']:
        return {'queued': 0, 'skipped_busy': 0, 'refused': f"The plan said {confirm_count} and there are now {split['rewritable']}. Nothing was queued — reload and try again."}
    subjects = [('card', 'card_prompt', c) for c in split['cards']]
    subjects += [('outfit', 'outfit_prompt', o) for o in split['outfits']]
    jobs = pools.enqueue_many(conn, [{'lane': 'writer', 'kind': kind, 'label': f"Repair · {(subject['name'] or '').strip() or 'untitled'}", 'target_type': target_type, 'target_id': subject['id'], 'payload': {'and_render': and_render, 'base_rev': subject['rev'], 'seed': None}, 'card_id': subject['id'] if target_type == 'card' else subject['card_id'], 'priority': PRIORITY_BACKFILL} for target_type, kind, subject in subjects])
    skipped = sum((1 for job in jobs if job.get('deduped')))
    return {'queued': len(jobs) - skipped, 'skipped_busy': skipped, 'refused': ''}
