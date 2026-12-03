from __future__ import annotations
import json
import sqlite3
from ..db import new_id, now_iso, one, rows

class StoryError(RuntimeError):
    pass

def beats(conn: sqlite3.Connection, scene_id: str) -> list[dict]:
    out = []
    for row in rows(conn, 'SELECT * FROM story_beats WHERE scene_id = ? ORDER BY position, id', (scene_id,)):
        beat = dict(row)
        beat['continuity'] = _parse(row['continuity'])
        out.append(beat)
    return out

def _parse(raw: object) -> dict:
    try:
        found = json.loads(str(raw or '') or '{}')
    except json.JSONDecodeError:
        return {}
    return {str(k): str(v) for k, v in found.items()} if isinstance(found, dict) else {}

def set_beats(conn: sqlite3.Connection, scene_id: str, spec: list[dict]) -> list[dict]:
    scene = one(conn, 'SELECT id FROM scenes WHERE id = ?', (scene_id,))
    if scene is None:
        raise StoryError('Scene not found.')
    previous = {b['position']: b['id'] for b in beats(conn, scene_id)}
    at_position = {row['id']: row['position'] for row in rows(conn, 'SELECT i.id, b.position FROM images i JOIN story_beats b ON b.id = i.story_beat_id WHERE i.scene_id = ?', (scene_id,))}
    conn.execute('UPDATE images SET story_beat_id = NULL WHERE scene_id = ?', (scene_id,))
    conn.execute('DELETE FROM story_beats WHERE scene_id = ?', (scene_id,))
    ts = now_iso()
    for position, entry in enumerate(spec):
        beat_id = previous.get(position) or new_id('beat')
        continuity = entry.get('continuity') or {}
        if not isinstance(continuity, dict):
            raise StoryError(f'Beat {position + 1}: `continuity` must be a map.')
        conn.execute('INSERT INTO story_beats (id, scene_id, position, name, intent, composure, continuity, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)', (beat_id, scene_id, position, str(entry.get('name') or ''), str(entry.get('intent') or ''), str(entry.get('composure') or ''), json.dumps({str(k): str(v) for k, v in continuity.items()}, ensure_ascii=False), ts))
    fresh = {b['position']: b['id'] for b in beats(conn, scene_id)}
    for image_id, position in at_position.items():
        beat_id = fresh.get(position)
        if beat_id:
            conn.execute('UPDATE images SET story_beat_id = ? WHERE id = ?', (beat_id, image_id))
    conn.commit()
    return beats(conn, scene_id)

def assign(conn: sqlite3.Connection, scene_id: str, spread: bool=True) -> int:
    ordered = beats(conn, scene_id)
    if not ordered:
        raise StoryError('This scene has no beats yet.')
    frames = rows(conn, 'SELECT id FROM images WHERE scene_id = ? ORDER BY position, id', (scene_id,))
    if not frames:
        return 0
    if not spread:
        return 0
    per = len(frames) / len(ordered)
    for i, frame in enumerate(frames):
        beat = ordered[min(int(i / per), len(ordered) - 1)]
        conn.execute('UPDATE images SET story_beat_id = ? WHERE id = ?', (beat['id'], frame['id']))
    conn.commit()
    return len(frames)

def beat_of(conn: sqlite3.Connection, image: dict) -> dict | None:
    beat_id = image.get('story_beat_id') if isinstance(image, dict) else None
    if not beat_id:
        return None
    row = one(conn, 'SELECT * FROM story_beats WHERE id = ?', (beat_id,))
    if row is None:
        return None
    beat = dict(row)
    beat['continuity'] = _parse(row['continuity'])
    return beat

def layer_text(beat: dict) -> str:
    lines: list[str] = []
    name = str(beat.get('name') or '').strip()
    if name:
        lines.append(f'THIS BEAT: {name}.')
    intent = str(beat.get('intent') or '').strip()
    if intent:
        lines.append(f'What the beat is for — a reason, never words to reuse: {intent}')
    continuity = beat.get('continuity') or {}
    if continuity:
        lines.append('TRUE OF THE WORLD RIGHT NOW, and it stays true for every frame in this beat — carry it, never contradict it:')
        for axis, state in continuity.items():
            lines.append(f'  {axis}: {state}')
    return '\n'.join(lines).strip()
