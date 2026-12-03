from __future__ import annotations
import sqlite3
from fastapi import HTTPException, Request
from .db import connect, connect_read
from .services.jobs import JobPools

def get_db():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()

def get_pools(request: Request) -> JobPools:
    return request.app.state.pools

def get_read_db():
    conn = None
    try:
        conn = connect_read()
        yield conn
    except sqlite3.OperationalError as exc:
        if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
            raise HTTPException(503, 'The catalogue read is busy; retry shortly.', headers={'Retry-After': '1'}) from exc
        if 'not created yet' in str(exc):
            raise HTTPException(503, str(exc), headers={'Retry-After': '5'}) from exc
        raise
    finally:
        if conn is not None:
            conn.close()
