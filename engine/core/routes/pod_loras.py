from __future__ import annotations
import sqlite3
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from ..deps import get_db
from ..errors import invalid
from ..services import pod_loras
router = APIRouter()

class Link(BaseModel):
    model_config = ConfigDict(extra='forbid')
    link: str = Field(min_length=1, max_length=500)

class Install(Link):
    confirm: str = Field(default='', max_length=20)

class Remove(BaseModel):
    model_config = ConfigDict(extra='forbid')
    file: str = Field(min_length=1, max_length=300)

@router.get('/pod/loras')
def get_loras(conn: sqlite3.Connection=Depends(get_db)):
    try:
        return pod_loras.listing(conn)
    except pod_loras.PodLoraError as exc:
        raise invalid(str(exc)) from exc

@router.post('/pod/loras/lookup')
def lookup(body: Link, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return pod_loras.lookup(conn, body.link)
    except pod_loras.PodLoraError as exc:
        raise invalid(str(exc)) from exc

@router.post('/pod/loras', status_code=202)
def install(body: Install, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return pod_loras.add(conn, body.link, body.confirm)
    except pod_loras.PodLoraError as exc:
        raise invalid(str(exc)) from exc

@router.post('/pod/loras/remove')
def remove(body: Remove, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return pod_loras.remove(conn, body.file)
    except pod_loras.PodLoraError as exc:
        raise invalid(str(exc)) from exc
