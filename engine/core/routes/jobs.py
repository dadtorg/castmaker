from __future__ import annotations
import sqlite3
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, Request
from ..db import one, rows
from ..deps import get_db, get_read_db, get_pools
from ..errors import invalid, not_found
from ..services.jobs import JobPools
from ..serving import json_payload
router = APIRouter()

@router.get('/jobs')
def list_jobs(active: int=0, conn: sqlite3.Connection=Depends(get_read_db), request: Request=None):
    if active:
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(timespec='milliseconds')
        jobs = rows(conn, "SELECT j.*, CASE WHEN j.target_type = 'scene' THEN j.target_id ELSE i.scene_id END AS scene_id FROM (SELECT * FROM jobs WHERE state IN ('queued', 'running', 'error') UNION ALL SELECT * FROM jobs WHERE state = 'done' AND finished_at > ?) AS j LEFT JOIN images i ON j.target_type = 'image' AND i.id = j.target_id ORDER BY j.created_at, j.id", (cutoff,))
    else:
        jobs = rows(conn, "SELECT j.*, CASE WHEN j.target_type = 'scene' THEN j.target_id ELSE i.scene_id END AS scene_id FROM (SELECT * FROM jobs ORDER BY created_at DESC LIMIT 200) AS j LEFT JOIN images i ON j.target_type = 'image' AND i.id = j.target_id ORDER BY j.created_at DESC")
    return json_payload({'jobs': jobs}, request)

@router.post('/jobs/{job_id}/retry')
def retry_job(job_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    job = pools.retry(conn, job_id)
    if job is None:
        raise invalid('Only errored jobs can be retried.')
    return {'job': job}

@router.post('/jobs/clear-errors')
def clear_errored_jobs(conn: sqlite3.Connection=Depends(get_db)):
    by_lane = {r['lane']: r['n'] for r in rows(conn, "SELECT lane, COUNT(*) AS n FROM jobs WHERE state = 'error' GROUP BY lane")}
    cur = conn.execute("DELETE FROM jobs WHERE state = 'error'")
    conn.commit()
    return {'dismissed': cur.rowcount, 'by_lane': by_lane, 'message': f'{cur.rowcount} errored job(s) dismissed. Renders and prompts are untouched — this clears the report, not the work.' if cur.rowcount else 'No errored jobs to dismiss.'}

@router.delete('/jobs/{job_id}')
def dismiss_job(job_id: str, conn: sqlite3.Connection=Depends(get_db)):
    job = one(conn, 'SELECT * FROM jobs WHERE id = ?', (job_id,))
    if job is None:
        raise not_found('Job')
    if job['state'] in ('queued', 'running'):
        raise invalid('Active jobs cannot be dismissed — let them finish or fail.')
    conn.execute('DELETE FROM jobs WHERE id = ?', (job_id,))
    conn.commit()
    return {'dismissed': True}
