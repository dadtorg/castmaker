from __future__ import annotations
import sqlite3
from ..db import new_id, now_iso, one
from . import entity_attributes
TEXT_COLUMNS = ('name', 'otype', 'color', 'pattern', 'material', 'neckwear', 'legwear', 'legwear_color', 'footwear', 'footwear_heel', 'footwear_upper', 'footwear_color', 'garments', 'accessories', 'brief')

def insert_outfit(conn: sqlite3.Connection, card: dict, values: dict | None=None, *, pieces: str='', attributes: dict | None=None) -> str:
    values = dict(values or {})
    stray = set(values) - set(TEXT_COLUMNS)
    if stray:
        raise ValueError(f'insert_outfit: unknown columns {sorted(stray)}')
    package_fields = entity_attributes.create_fields(card['category'], 'outfit', attributes or {})
    position = one(conn, 'SELECT COALESCE(MAX(position) + 1, 0) AS p FROM outfits WHERE card_id = ?', (card['id'],))['p']
    outfit_id = new_id('out')
    ts = now_iso()
    text = {column: values.get(column, '') for column in TEXT_COLUMNS}
    conn.execute('INSERT INTO outfits (id, card_id, name, otype, color, pattern, material, neckwear, legwear, legwear_color, footwear, footwear_heel, footwear_upper, footwear_color, garments, accessories, brief, pieces, position, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', (outfit_id, card['id'], text['name'], text['otype'], text['color'], text['pattern'], text['material'], text['neckwear'], text['legwear'], text['legwear_color'], text['footwear'], text['footwear_heel'], text['footwear_upper'], text['footwear_color'], text['garments'], text['accessories'], text['brief'], pieces, position, ts, ts))
    conn.execute('UPDATE outfits SET attributes = ?, package_provenance = ? WHERE id = ?', (*package_fields.values(), outfit_id))
    return outfit_id
