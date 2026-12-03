from __future__ import annotations
import sqlite3
from fastapi import APIRouter, Depends
from .. import genres
from ..db import new_id, now_iso, one, rows
from ..deps import get_db
from ..errors import invalid, not_found
from ..schemas import LabelAssign, LabelNew, LabelOrder
from ..services import labels as label_book
router = APIRouter()

def _known(category: str) -> str:
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return category

def _list(conn: sqlite3.Connection, category: str) -> list[dict]:
    return rows(conn, "SELECT l.id, l.name, l.rank, (  SELECT COUNT(*) FROM images i  WHERE i.label_id = l.id AND EXISTS (    SELECT 1 FROM renders r    WHERE r.subject_type = 'image' AND r.subject_id = i.id)) AS n FROM labels l WHERE l.category = ? ORDER BY l.rank, l.created_at", (category,))

@router.get('/labels')
def list_labels(category: str, conn: sqlite3.Connection=Depends(get_db)):
    return {'labels': _list(conn, _known(category))}

@router.post('/labels', status_code=201)
def create_label(body: LabelNew, conn: sqlite3.Connection=Depends(get_db)):
    category = _known(body.category)
    name = body.name.strip()
    if not name:
        raise invalid('A label needs a name.')
    label_id = label_book.append(conn, category, name)
    conn.commit()
    return {'labels': _list(conn, category), 'id': label_id}

@router.put('/labels')
def order_labels(body: LabelOrder, conn: sqlite3.Connection=Depends(get_db)):
    category = _known(body.category)
    known = {row['id'] for row in _list(conn, category)}
    ts = [(index, row.name.strip(), row.id) for index, row in enumerate(body.labels) if row.id in known and row.name.strip()]
    if ts:
        conn.executemany('UPDATE labels SET rank = ?, name = ? WHERE id = ?', ts)
        conn.commit()
    return {'labels': _list(conn, category)}

@router.delete('/labels/{label_id}')
def delete_label(label_id: str, conn: sqlite3.Connection=Depends(get_db)):
    label = one(conn, 'SELECT * FROM labels WHERE id = ?', (label_id,))
    if label is None:
        raise not_found('Label')
    tagged = one(conn, 'SELECT COUNT(*) AS n FROM images WHERE label_id = ?', (label_id,))['n']
    conn.execute('DELETE FROM labels WHERE id = ?', (label_id,))
    conn.commit()
    return {'labels': _list(conn, label['category']), 'cascade': f"“{label['name']}” removed — {tagged} frame(s) untagged. No image was deleted." if tagged else f"“{label['name']}” removed."}

@router.post('/labels/assign')
def assign_label(body: LabelAssign, conn: sqlite3.Connection=Depends(get_db)):
    ids = list(dict.fromkeys(body.image_ids))
    marks = ','.join('?' * len(ids))
    if body.label_id is None:
        cur = conn.execute(f'UPDATE images SET label_id = NULL WHERE id IN ({marks})', tuple(ids))
        conn.commit()
        return {'tagged': 0, 'cleared': cur.rowcount, 'label_id': None}
    label = one(conn, 'SELECT * FROM labels WHERE id = ?', (body.label_id,))
    if label is None:
        raise not_found('Label')
    cur = conn.execute(f'UPDATE images SET label_id = ? WHERE id IN ({marks}) AND scene_id IN (  SELECT id FROM scenes WHERE category = ?)', (body.label_id, *ids, label['category']))
    conn.commit()
    return {'tagged': cur.rowcount, 'cleared': 0, 'label_id': body.label_id}
