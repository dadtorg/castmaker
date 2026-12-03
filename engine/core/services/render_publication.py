from __future__ import annotations
import os
from pathlib import Path
import secrets
import sqlite3
from ..db import now_iso, one

def begin(conn: sqlite3.Connection, job: dict, table: str, target_id: str, states: tuple[str, ...]) -> bool:
    if table not in {'lab_renders', 'writer_arms'}:
        raise ValueError('Unsupported publication target')
    if not conn.in_transaction:
        conn.execute('BEGIN IMMEDIATE')
    current = one(conn, 'SELECT state FROM jobs WHERE id=?', (job['id'],)) if job.get('id') else None
    target = one(conn, f'SELECT state FROM {table} WHERE id=?', (target_id,))
    if job.get('id') and (not current or current['state'] != 'running') or not target or target['state'] not in states:
        conn.rollback()
        return False
    return True

def finish_job(conn: sqlite3.Connection, job: dict) -> None:
    if job.get('id'):
        conn.execute("UPDATE jobs SET state='done', finished_at=? WHERE id=? AND state='running'", (now_iso(), job['id']))

def stage(directory: Path, key: str, result) -> str:
    directory.mkdir(parents=True, exist_ok=True)
    key = ''.join((c if c.isalnum() or c in '_-' else '_' for c in key))
    ext = str(getattr(result, 'ext', 'png') or 'png').lower()
    if ext not in {'png', 'jpg', 'jpeg', 'webp'}:
        raise ValueError('Unsupported rendered artifact extension')
    filename = f'{key}_{secrets.token_hex(16)}.{ext}'
    with (directory / filename).open('xb') as artifact:
        artifact.write(result.image_bytes)
        artifact.flush()
        os.fsync(artifact.fileno())
    return filename
