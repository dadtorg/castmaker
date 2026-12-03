from __future__ import annotations
import sqlite3
from typing import Any, Optional
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from ..deps import get_db, get_pools, get_read_db
from ..errors import invalid, not_found
from ..services import column_history, minted_recipes, workshop
from ..services.jobs import JobPools
router = APIRouter()

def _refusal(exc: Exception):
    text = str(exc)
    if text in ('No such grid.', 'No such set.', 'No such column.'):
        return not_found(text.rstrip('.').removeprefix('No such ').capitalize())
    return invalid(text)

@router.get('/workshop/files')
def get_files(genre: str, conn: sqlite3.Connection=Depends(get_read_db)):
    try:
        return workshop.files(conn, genre)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

class HiddenPut(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre: str
    file: Optional[str] = Field(default=None, min_length=1, max_length=300)
    files: list[str] = Field(default_factory=list, max_length=2000)
    hidden: bool

@router.put('/workshop/files/hidden')
def put_hidden(body: HiddenPut, conn: sqlite3.Connection=Depends(get_db)):
    try:
        workshop.set_hidden(conn, body.genre, [*([body.file] if body.file else []), *body.files], body.hidden)
        return workshop.files(conn, body.genre)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

@router.get('/workshop/sets')
def get_sets(genre: str, q: str='', limit: int=60, conn: sqlite3.Connection=Depends(get_read_db)):
    try:
        return {'sets': workshop.sets(conn, genre, q, limit)}
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

@router.get('/workshop/official')
def get_official(genre: str, conn: sqlite3.Connection=Depends(get_read_db)):
    try:
        return {'recipes': workshop.official(conn, genre)}
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

@router.get('/workshop/grids')
def get_grids(genre: str, conn: sqlite3.Connection=Depends(get_read_db)):
    return {'grids': workshop.list_grids(conn, genre)}

@router.get('/workshop/subjects')
def get_subjects(genre: str, kind: str, conn: sqlite3.Connection=Depends(get_read_db)):
    try:
        return {'subjects': workshop.subjects(conn, genre, kind)}
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

class GridCreate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    genre: str
    kind: str = 'set'
    scene_id: Optional[str] = None
    row_ids: list[str] = Field(default_factory=list, max_length=2000)
    title: str = Field(default='', max_length=120)
    prompts: str = Field(default='', max_length=400000)

@router.post('/workshop/grids', status_code=201)
def create_grid(body: GridCreate, conn: sqlite3.Connection=Depends(get_db)):
    try:
        if body.kind == 'set':
            return workshop.create(conn, body.genre, body.scene_id or '', body.title)
        if body.kind == 'prompt':
            return workshop.create_prompt_grid(conn, body.genre, body.prompts, body.title)
        return workshop.create_from(conn, body.genre, body.kind, body.row_ids, body.title)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

@router.get('/workshop/grids/{grid_id}')
def get_grid(grid_id: str, conn: sqlite3.Connection=Depends(get_read_db)):
    try:
        return workshop.get(conn, grid_id)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

class GridPatch(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: Optional[str] = Field(default=None, max_length=120)
    row_ids: Optional[list[str]] = None
    column_defs: Optional[list[dict[str, Any]]] = None

@router.patch('/workshop/grids/{grid_id}')
def patch_grid(grid_id: str, body: GridPatch, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return workshop.update(conn, grid_id, title=body.title, row_ids=body.row_ids, column_defs=body.column_defs)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

@router.post('/workshop/grids/{grid_id}/render', status_code=202)
def render_grid(grid_id: str, conn: sqlite3.Connection=Depends(get_db), pools: JobPools=Depends(get_pools)):
    try:
        return workshop.render(conn, pools, grid_id)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

class PromptsPost(BaseModel):
    model_config = ConfigDict(extra='forbid')
    prompts: str = Field(max_length=400000)

@router.post('/workshop/grids/{grid_id}/prompts', status_code=201)
def add_prompts(grid_id: str, body: PromptsPost, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return workshop.add_prompts(conn, grid_id, body.prompts)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

class CellPut(BaseModel):
    model_config = ConfigDict(extra='forbid')
    image_id: str
    column_key: str
    starred: Optional[bool] = None
    discarded: Optional[bool] = None

@router.put('/workshop/grids/{grid_id}/cells')
def put_cell(grid_id: str, body: CellPut, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return workshop.mark(conn, grid_id, body.image_id, body.column_key, starred=body.starred, discarded=body.discarded)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

class MintPost(BaseModel):
    model_config = ConfigDict(extra='forbid')
    label: str = Field(min_length=1, max_length=80)

@router.post('/workshop/grids/{grid_id}/columns/{column_key}/mint', status_code=201)
def mint_column(grid_id: str, column_key: str, body: MintPost, conn: sqlite3.Connection=Depends(get_db)):
    try:
        recipe = workshop.mint_column(conn, grid_id, column_key, body.label)
        return {'recipe': recipe, 'grid': workshop.get(conn, grid_id)}
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc

@router.post('/workshop/grids/{grid_id}/archive')
def archive_grid(grid_id: str, conn: sqlite3.Connection=Depends(get_db)):
    try:
        workshop.archive(conn, grid_id)
    except workshop.WorkshopError as exc:
        raise _refusal(exc) from exc
    return {'archived': True}

@router.get('/workshop/history')
def get_history(genre: str, q: str='', limit: int=500, conn: sqlite3.Connection=Depends(get_read_db)):
    return {'history': column_history.listing(conn, genre, q, limit)}

@router.delete('/workshop/history/{entry_id}')
def forget_history(entry_id: str, conn: sqlite3.Connection=Depends(get_db)):
    if not column_history.forget(conn, entry_id):
        raise not_found('Remembered column')
    return {'forgotten': True}

@router.get('/workshop/recipes')
def get_minted(genre: str, archived: bool=False, conn: sqlite3.Connection=Depends(get_read_db)):
    return {'recipes': minted_recipes.listing(conn, genre, archived=archived)}

@router.post('/workshop/recipes/{recipe_id}/archive')
def archive_minted(recipe_id: str, conn: sqlite3.Connection=Depends(get_db)):
    try:
        return minted_recipes.archive(conn, recipe_id)
    except minted_recipes.MintRefused as exc:
        raise not_found('Minted recipe') from exc
