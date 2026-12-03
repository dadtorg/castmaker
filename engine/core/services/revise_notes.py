from __future__ import annotations
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from ..db import one
_LOCK = threading.Lock()

def notes_path() -> Path:
    from engine import runtime
    return Path(os.environ.get('CASTDEN_REVISE_NOTES') or runtime().data_dir / 'revise_notes.jsonl')

def _append(row: dict) -> None:
    try:
        path = notes_path()
        with _LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + '\n')
                fh.flush()
                os.fsync(fh.fileno())
    except Exception:
        pass

def record(*, job_id: str, image_id: str, note: str, prompt: str='', render_id: str='') -> None:
    _append({'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'job_id': job_id, 'image_id': image_id, 'render_id': render_id or '', 'note': note, 'prompt': prompt})

def record_decision(*, image_id: str, keep: str, render_id: str='', history_id: str='') -> None:
    _append({'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'kind': 'decision', 'image_id': image_id, 'render_id': render_id or '', 'keep': keep, 'history_id': history_id or ''})

def latest_for(image_id: str) -> str:
    try:
        path = notes_path()
        if not path.exists():
            return ''
        latest = ''
        with path.open(encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('image_id') or '') != image_id:
                    continue
                note = str(row.get('note') or '').strip()
                if note:
                    latest = note
        return latest
    except Exception:
        return ''

def latest_kept_for(image_id: str, starred_render_id: str='') -> str:
    try:
        path = notes_path()
        if not path.exists():
            return ''
        entries: list[dict] = []
        with path.open(encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                if str(row.get('image_id') or '') != image_id:
                    continue
                if str(row.get('kind') or '') == 'decision':
                    if entries:
                        entries[-1]['keep'] = str(row.get('keep') or '')
                    continue
                note = str(row.get('note') or '').strip()
                if note:
                    entries.append({'note': note, 'render_id': str(row.get('render_id') or ''), 'keep': ''})
        if not entries:
            return ''
        newest = entries[-1]
        if not newest['keep'] and starred_render_id and newest['render_id']:
            newest['keep'] = 'original' if starred_render_id == newest['render_id'] else 'edit'
        for entry in reversed(entries):
            if entry['keep'] == 'edit':
                return entry['note']
            if entry['keep'] == 'original':
                continue
            return ''
        return ''
    except Exception:
        return ''

def kept_note_for(conn: sqlite3.Connection, image_id: str) -> str:
    try:
        starred = one(conn, "SELECT id FROM renders WHERE subject_type = 'image' AND subject_id = ? AND starred = 1 ORDER BY revision DESC, created_at DESC LIMIT 1", (image_id,))
        return latest_kept_for(image_id, str(starred['id']) if starred else '')
    except Exception:
        return ''
