from __future__ import annotations
import sqlite3
from fastapi import APIRouter, Depends, Query
from .. import genres
from ..deps import get_db
from ..errors import invalid
from ..services import keywords
router = APIRouter()

def _known(category: str) -> str:
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    return category

@router.get('/keywords/cloud')
def cloud(category: str, picked: list[str]=Query(default=[]), conn: sqlite3.Connection=Depends(get_db)):
    _known(category)
    return keywords.look(conn, category, picked)
