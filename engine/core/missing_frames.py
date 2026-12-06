from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

_lock = threading.Lock()
_missing: set[str] = set()

def is_missing(render_id: object) -> bool:
    return isinstance(render_id, str) and render_id in _missing

def note(render_id: str) -> None:
    with _lock:
        _missing.add(render_id)

def note_file(conn: sqlite3.Connection, name: str) -> int:
    name = Path(name).name
    if not name:
        return 0
    found = [row[0] for row in conn.execute("SELECT id, file_path FROM renders WHERE instr(file_path, ?) > 0", (name,)).fetchall() if Path(row[1]).name == name]
    for render_id in found:
        note(render_id)
    return len(found)

def scan(conn: sqlite3.Connection, root: Path) -> list[str]:
    rows = conn.execute("SELECT id, subject_type, subject_id, revision, file_path FROM renders WHERE COALESCE(file_path, '') <> '' ORDER BY subject_type, subject_id, revision, rowid").fetchall()
    gone: set[str] = set()
    subjects: dict[tuple[str, str], list[tuple[str, int]]] = {}
    for render_id, kind, subject, revision, file_path in rows:
        subjects.setdefault((kind, subject), []).append((render_id, revision))
        if not (root / Path(file_path).name).is_file():
            gone.add(render_id)
    with _lock:
        _missing.clear()
        _missing.update(gone)
    lines = []
    for (kind, subject), renders in subjects.items():
        newest_id, newest_revision = renders[-1]
        if newest_id not in gone:
            continue
        kept = any(render_id not in gone for render_id, _ in renders)
        shown = 'its previous image' if kept else 'no image until it is rendered again'
        lines.append(f'The image file of {kind} {subject} (revision {newest_revision}) is missing on this computer. It now shows {shown}. Its record is kept.')
    return lines
