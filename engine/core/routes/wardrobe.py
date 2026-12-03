from __future__ import annotations
import sqlite3
from fastapi import APIRouter, Depends, Request
from .. import genres
from ..db import rows
from ..deps import get_read_db
from ..errors import invalid
from ..serial import _RENDER_COLS, _chunks, _job_brief, current_render
from ..serving import json_payload
from ..services import prompt_rules
router = APIRouter()

@router.get('/wardrobe')
def list_wardrobe(category: str, conn: sqlite3.Connection=Depends(get_read_db), request: Request=None):
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    cards = rows(conn, 'SELECT id FROM cards WHERE category = ? AND archived = 0 ORDER BY created_at DESC', (category,))
    order = {card['id']: i for i, card in enumerate(cards)}
    outfits: list[dict] = []
    for chunk in _chunks(list(order)):
        marks = ','.join('?' * len(chunk))
        outfits += rows(conn, f'SELECT id, card_id, name, color, pieces, position FROM outfits WHERE card_id IN ({marks}) AND archived = 0', tuple(chunk))
    outfits.sort(key=lambda o: (order[o['card_id']], o['position']))
    renders: dict[str, list[dict]] = {}
    jobs: dict[str, dict] = {}
    for chunk in _chunks([outfit['id'] for outfit in outfits]):
        marks = ','.join('?' * len(chunk))
        for row in rows(conn, f"SELECT subject_id, {_RENDER_COLS} FROM renders WHERE subject_type = 'outfit' AND subject_id IN ({marks}) ORDER BY subject_id, revision, rowid", tuple(chunk)):
            renders.setdefault(row.pop('subject_id'), []).append(row)
        for row in rows(conn, f"SELECT target_id, id, lane, kind, state, label, error FROM jobs WHERE target_type = 'outfit' AND target_id IN ({marks}) AND state IN ('queued', 'running') ORDER BY target_id, created_at, rowid", tuple(chunk)):
            jobs.setdefault(row.pop('target_id'), row)
    return json_payload({'outfits': [{'id': outfit['id'], 'card_id': outfit['card_id'], 'name': outfit['name'], 'color': outfit['color'], 'pieces': prompt_rules.parse_pieces(outfit['pieces']), 'position': outfit['position'], 'current_render': current_render(renders.get(outfit['id'], [])), 'active_job': _job_brief(jobs.get(outfit['id']))} for outfit in outfits]}, request)
