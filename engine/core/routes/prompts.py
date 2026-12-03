from __future__ import annotations
import sqlite3
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from .. import genres
from ..deps import get_db
from ..errors import invalid
from ..services import prompt_overrides
router = APIRouter()

class PromptSave(BaseModel):
    body: str
    note: str = ''

class RestoreAll(BaseModel):
    note: str = ''

def _known(kind: str) -> None:
    if kind not in prompt_overrides.kinds():
        raise invalid(f'no writer instruction named {kind!r}')

def _known_genre(genre: str) -> str:
    if not genres.exists(genre):
        raise invalid(f"unknown genre {genre!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return genre

@router.get('/prompts')
def list_prompts(genre: str, conn: sqlite3.Connection=Depends(get_db)):
    gid = _known_genre(genre)
    prompt_overrides.refresh(conn)
    items = prompt_overrides.listing(conn, gid)
    return {'prompts': items, 'groups': prompt_overrides.groups(), 'genre': gid, 'total_chars': sum((i['chars'] for i in items)), 'total_compiled_chars': sum((i.get('compiled_chars') or 0 for i in items)), 'edited_count': sum((1 for i in items if i['overridden']))}

@router.get('/prompts/{kind}')
def read_prompt(kind: str, genre: str, conn: sqlite3.Connection=Depends(get_db)):
    _known(kind)
    return prompt_overrides.detail(conn, kind, _known_genre(genre))

@router.put('/prompts/{kind}')
def save_prompt(kind: str, genre: str, patch: PromptSave, conn: sqlite3.Connection=Depends(get_db)):
    _known(kind)
    gid = _known_genre(genre)
    prompt_overrides.save(conn, kind, patch.body, patch.note)
    return prompt_overrides.detail(conn, kind, gid)

@router.delete('/prompts/{kind}')
def restore_prompt(kind: str, genre: str, conn: sqlite3.Connection=Depends(get_db)):
    _known(kind)
    gid = _known_genre(genre)
    prompt_overrides.restore(conn, kind, 'restore')
    return prompt_overrides.detail(conn, kind, gid)

@router.post('/prompts/restore-all')
def restore_all(body: RestoreAll, conn: sqlite3.Connection=Depends(get_db)):
    restored = prompt_overrides.restore_all(conn, body.note)
    return {'restored': restored}
