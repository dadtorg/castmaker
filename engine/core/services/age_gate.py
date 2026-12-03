from __future__ import annotations
import json
import sqlite3
from ..db import one
MIN_AGE = 21

def age_ok(card: dict | None) -> bool:
    if card is None:
        return False
    age = card.get('age')
    return isinstance(age, int) and (not isinstance(age, bool)) and (age >= MIN_AGE)

def castable(card: dict | None) -> bool:
    if card is None:
        return False
    if _class_of(card) == 'person':
        return age_ok(card)
    return card.get('age') is None

def _class_of(card: dict) -> str:
    try:
        from ..genres import subject_class
    except Exception:
        return 'person'
    return subject_class(str(card.get('category') or '').strip().lower())

def castable_message(card: dict) -> str:
    if _class_of(card) == 'person':
        return gate_message(card)
    name = card.get('name') or 'This card'
    return f'{name} carries an age, and this setting casts no people, so its subjects carry no age at all. Clear the age to cast it. An age here means either a person in the wrong setting or a number invented to pass a check.'

def gate_message(card: dict) -> str:
    name = card.get('name') or 'This card'
    if card.get('age') is None:
        return f'{name} has no verified age — set an exact age of {MIN_AGE}+ on the card.'
    return f'{name} does not meet the required exact adult age of {MIN_AGE}+.'

def check_card(conn: sqlite3.Connection, card_id: str) -> tuple[bool, str, dict | None]:
    card = one(conn, 'SELECT * FROM cards WHERE id = ?', (card_id,))
    if card is None:
        return (False, 'Card not found — writing and rendering stay locked.', None)
    if not castable(dict(card)):
        return (False, castable_message(dict(card)), card)
    return (True, '', card)

def image_cast_card_ids(conn: sqlite3.Connection, image: dict) -> list[str]:
    if image['use_scene_cast']:
        return [r['card_id'] for r in conn.execute('SELECT card_id FROM scene_cast WHERE scene_id = ? ORDER BY position', (image['scene_id'],))]
    override = json.loads(image['cast_override'] or '[]')
    return [m['card_id'] for m in override if m.get('card_id')]

def check_cast(conn: sqlite3.Connection, card_ids: list[str]) -> tuple[bool, str]:
    for card_id in card_ids:
        ok, msg, _ = check_card(conn, card_id)
        if not ok:
            return (False, msg)
    return (True, '')

def cast_issues(conn: sqlite3.Connection, scene_id: str) -> list[dict]:
    rows = conn.execute('SELECT sc.card_id, sc.outfit_id, c.name AS card_name, c.archived AS card_gone, o.name AS outfit_name, o.archived AS outfit_gone FROM scene_cast sc JOIN cards c ON c.id = sc.card_id LEFT JOIN outfits o ON o.id = sc.outfit_id WHERE sc.scene_id = ? ORDER BY sc.position', (scene_id,))
    out: list[dict] = []
    for r in rows:
        if r['card_gone']:
            out.append({'kind': 'card_archived', 'card_id': r['card_id'], 'card_name': r['card_name'], 'outfit_name': r['outfit_name'], 'message': f"{r['card_name']} was archived and is still cast in this set."})
        elif r['outfit_gone']:
            out.append({'kind': 'outfit_archived', 'card_id': r['card_id'], 'card_name': r['card_name'], 'outfit_name': r['outfit_name'], 'message': f"{r['card_name']}'s outfit '{r['outfit_name']}' was archived."})
    return out

def check_cast_present(conn: sqlite3.Connection, scene_id: str) -> tuple[bool, str]:
    issues = cast_issues(conn, scene_id)
    if not issues:
        return (True, '')
    return (False, ' '.join((i['message'] for i in issues)))

def check_scene_cast(conn: sqlite3.Connection, scene_id: str) -> tuple[bool, str]:
    ids = [r['card_id'] for r in conn.execute('SELECT card_id FROM scene_cast WHERE scene_id = ? ORDER BY position', (scene_id,))]
    return check_cast(conn, ids)

def check_image_cast(conn: sqlite3.Connection, image: dict) -> tuple[bool, str]:
    scene = one(conn, 'SELECT category FROM scenes WHERE id = ?', (image['scene_id'],))
    if scene is None:
        return (False, 'Scene not found — writing and rendering stay locked.')
    for card_id in image_cast_card_ids(conn, image):
        ok, msg, card = check_card(conn, card_id)
        if not ok:
            return (False, msg)
        assert card is not None
        if card['category'] != scene['category']:
            return (False, f"{card['name']} belongs to the other category — Models and RPG never share casts.")
    return (True, '')
