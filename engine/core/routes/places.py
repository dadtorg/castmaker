from __future__ import annotations
import sqlite3
from fastapi import APIRouter, Depends
from .. import genres
from ..db import new_id, now_iso, one, rows
from ..deps import get_db
from ..errors import conflict, invalid, not_found
from ..schemas import PlaceNew, PlacePatch
router = APIRouter()
_COLUMNS = 'id, category, name, description, source_scene_id, created_at, updated_at, rev'

def _known(category: str) -> str:
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return category

def _clean(text: str) -> str:
    return ' '.join((text or '').split())

@router.get('/places')
def list_places(category: str, conn: sqlite3.Connection=Depends(get_db)):
    return {'places': rows(conn, f'SELECT {_COLUMNS} FROM places WHERE category = ? AND archived = 0 ORDER BY created_at, id', (_known(category),))}

@router.get('/places/covers')
def set_covers(category: str, conn: sqlite3.Connection=Depends(get_db)):
    found = rows(conn, "SELECT i.scene_id, i.position, (  SELECT r.file_path FROM renders r  WHERE r.subject_type = 'image' AND r.subject_id = i.id  ORDER BY r.revision DESC, r.rowid DESC LIMIT 1) AS file_path FROM images i JOIN scenes s ON s.id = i.scene_id WHERE s.category = ? AND s.archived = 0 ORDER BY i.scene_id, i.position", (_known(category),))
    covers: dict[str, str] = {}
    for row in found:
        if row['file_path'] and row['scene_id'] not in covers:
            covers[row['scene_id']] = row['file_path']
    return {'covers': covers}

@router.post('/places', status_code=201)
def promote_place(body: PlaceNew, conn: sqlite3.Connection=Depends(get_db)):
    category = _known(body.category)
    source_scene_id = None
    name, description = (_clean(body.name), _clean(body.description))
    if body.from_location_id:
        location = one(conn, 'SELECT l.name, l.description, s.id AS scene_id, s.category FROM locations l JOIN scenes s ON s.id = l.scene_id WHERE l.id = ?', (body.from_location_id,))
        if location is None:
            raise not_found('Location')
        if location['category'] != category:
            raise invalid("That location belongs to another genre's set.")
        source_scene_id = location['scene_id']
        name = name or _clean(location['name'])
        description = description or _clean(location['description'])
    if not description:
        raise invalid('A location needs a description: it is the part that reaches a prompt.')
    ts = now_iso()
    held = one(conn, 'SELECT id, archived FROM places WHERE category = ? AND description = ?', (category, description))
    if held is not None:
        if held['archived']:
            conn.execute('UPDATE places SET archived = 0, name = ?, updated_at = ?, rev = rev + 1 WHERE id = ?', (name or '', ts, held['id']))
            conn.commit()
        place_id = held['id']
    else:
        place_id = new_id('plc')
        conn.execute('INSERT INTO places (id, category, name, description, source_scene_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)', (place_id, category, name, description, source_scene_id, ts, ts))
        conn.commit()
    return one(conn, f'SELECT {_COLUMNS} FROM places WHERE id = ?', (place_id,))

@router.patch('/places/{place_id}')
def retype_place(place_id: str, body: PlacePatch, conn: sqlite3.Connection=Depends(get_db)):
    place = one(conn, 'SELECT * FROM places WHERE id = ? AND archived = 0', (place_id,))
    if place is None:
        raise not_found('Location')
    if body.base_rev != place['rev']:
        raise conflict('That location changed since you opened it.', one(conn, f'SELECT {_COLUMNS} FROM places WHERE id = ?', (place_id,)))
    name = place['name'] if body.name is None else _clean(body.name)
    description = place['description'] if body.description is None else _clean(body.description)
    if not description:
        raise invalid('A location needs a description: it is the part that reaches a prompt.')
    clash = one(conn, 'SELECT id FROM places WHERE category = ? AND description = ? AND id <> ?', (place['category'], description, place_id))
    if clash is not None:
        raise invalid('Another official location already has that description.')
    conn.execute('UPDATE places SET name = ?, description = ?, updated_at = ?, rev = rev + 1 WHERE id = ?', (name, description, now_iso(), place_id))
    conn.commit()
    return one(conn, f'SELECT {_COLUMNS} FROM places WHERE id = ?', (place_id,))

@router.delete('/places/{place_id}')
def archive_place(place_id: str, conn: sqlite3.Connection=Depends(get_db)):
    place = one(conn, 'SELECT id FROM places WHERE id = ?', (place_id,))
    if place is None:
        raise not_found('Location')
    conn.execute('UPDATE places SET archived = 1, updated_at = ?, rev = rev + 1 WHERE id = ?', (now_iso(), place_id))
    conn.commit()
    return {'ok': True}
