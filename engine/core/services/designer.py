from __future__ import annotations
import json
import sqlite3
from ..db import rows
from . import app_settings, casting_deal
HOUSE_EXCLUDED = " AND c.id NOT IN (SELECT value FROM app_settings WHERE key LIKE 'designer.house.%')"
HOUSE_EXCLUDED_CARDS = " AND id NOT IN (SELECT value FROM app_settings WHERE key LIKE 'designer.house.%')"

def house_key(gid: str) -> str:
    return f'designer.house.{gid}'

def house_card_id(conn: sqlite3.Connection, gid: str) -> str:
    return app_settings.get(conn, house_key(gid), '')

def entries(view: dict | None) -> list[dict]:
    out: list[dict] = []
    for slot in (view or {}).get('slots') or []:
        if slot.get('themes'):
            out += [{'slot': slot['key'], 'theme': t['theme']} for t in slot['themes']]
        else:
            out += [{'slot': slot['key'], 'otype': o} for o in slot.get('otypes') or []]
    return out

def _house_looks(conn: sqlite3.Connection, card_id: str) -> list[dict]:
    return [dict(r) for r in rows(conn, "SELECT o.id, o.otype, o.brief, o.created_at, (SELECT r.file_path FROM renders r WHERE r.subject_type = 'outfit' AND r.subject_id = o.id  ORDER BY r.revision DESC LIMIT 1) AS file_path FROM outfits o WHERE o.card_id = ? ORDER BY o.created_at DESC", (card_id,))]

def _active_singles(conn: sqlite3.Connection, card_id: str) -> list[dict]:
    out = []
    for r in rows(conn, "SELECT payload FROM jobs WHERE target_type = 'card' AND target_id = ? AND kind = 'card_looks' AND state IN ('queued', 'running')", (card_id,)):
        try:
            single = (json.loads(r['payload'] or '{}') or {}).get('single')
        except (TypeError, ValueError):
            single = None
        if isinstance(single, dict):
            out.append(single)
    return out

def previews(conn: sqlite3.Connection, gid: str, view: dict | None, looks: dict | None) -> dict:
    card_id = house_card_id(conn, gid)
    tiles = entries(view)
    if not card_id:
        return {'house': None, 'entries': [dict(t, outfit_id=None, file_path=None, state='none') for t in tiles]}
    card = next(iter(rows(conn, 'SELECT id, name, category, archived FROM cards WHERE id = ?', (card_id,))), None)
    if card is None or card['category'] != gid:
        return {'house': None, 'entries': [dict(t, outfit_id=None, file_path=None, state='none') for t in tiles]}
    own = _house_looks(conn, card_id)
    singles = _active_singles(conn, card_id)
    themed = {}
    for slot in (looks or {}).get('slots') or []:
        for theme in slot.get('themes') or [] if isinstance(slot, dict) else []:
            if isinstance(theme, dict):
                themed[theme['name']] = (list(theme.get('words') or []), set(theme.get('otypes') or slot.get('otypes') or []))
    all_words = {name: words for name, (words, _types) in themed.items()}
    out = []
    for tile in tiles:
        match = None
        if tile.get('theme'):
            words, types = themed.get(tile['theme'], ([], set()))
            match = next((o for o in own if o['otype'] in types and casting_deal.themes_in(o['brief'], {tile['theme']: words})), None)
            queued = any((s.get('theme') == tile['theme'] for s in singles))
        else:
            match = next((o for o in own if o['otype'] == tile['otype'] and (not casting_deal.themes_in(o['brief'], all_words))), None)
            queued = any((s.get('slot') == tile['slot'] and (not s.get('theme')) and (s.get('otype') in (None, tile['otype'])) for s in singles))
        state = 'ready' if match and match['file_path'] else 'rendering' if match else 'queued' if queued else 'none'
        out.append(dict(tile, outfit_id=match['id'] if match else None, file_path=match['file_path'] if match else None, state=state))
    return {'house': {'card_id': card['id'], 'name': card['name']}, 'entries': out}
