from __future__ import annotations
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
from typing import Callable, TypeVar
from fastapi import HTTPException
from .. import exports, genres
from ..db import connect_read, one, render_dir, rows
from ..errors import invalid, not_found
T = TypeVar('T')

class ExportExecutor:

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='catalog-export')
        self._capacity = threading.BoundedSemaphore(1)

    async def run(self, function: Callable[..., T], *args) -> T:
        if not self._capacity.acquire(blocking=False):
            raise HTTPException(503, {'code': 'export_busy', 'message': 'Another export is being prepared. Please try again shortly.'}, headers={'Retry-After': '2'})
        try:
            future = self._executor.submit(function, *args)
        except BaseException:
            self._capacity.release()
            raise
        future.add_done_callback(lambda _done: self._capacity.release())
        return await asyncio.wrap_future(future)

    async def shutdown(self) -> None:
        await asyncio.to_thread(self._executor.shutdown, wait=True, cancel_futures=True)
_pool: ExportExecutor | None = None

async def run(function: Callable[..., T], *args) -> T:
    global _pool
    if _pool is None:
        _pool = ExportExecutor()
    return await _pool.run(function, *args)

async def shutdown() -> None:
    global _pool
    pool, _pool = (_pool, None)
    if pool is not None:
        await pool.shutdown()

def _archive(filename: str, count: int, build: Callable[[Path], None]) -> dict:
    handle = tempfile.NamedTemporaryFile(suffix='.zip', delete=False)
    handle.close()
    archive = Path(handle.name)
    try:
        build(archive)
        size = archive.stat().st_size
        token = exports.stage(archive, filename, count)
    except BaseException:
        archive.unlink(missing_ok=True)
        raise
    return {'token': token, 'filename': filename, 'count': count, 'bytes': size}

def prepare_cards(category: str, ids: tuple[str, ...]) -> dict:
    if not genres.exists(category):
        raise invalid(f"unknown genre {category!r}; loaded: {', '.join(sorted(genres.ids()))}")
    conn = connect_read()
    try:
        cards = rows(conn, 'SELECT * FROM cards WHERE category = ? AND archived = 0 ORDER BY created_at', (category,))
        by_id = {card['id']: card for card in cards}
        chosen = [by_id[cid] for cid in ids if cid in by_id] if ids else cards
        if not chosen:
            raise invalid('No cards to export.')
        base = render_dir().resolve()
        prints: list[exports.CardPrint] = []
        for card in chosen:
            render = one(conn, "SELECT file_path FROM renders WHERE subject_type = 'card' AND subject_id = ? ORDER BY revision DESC LIMIT 1", (card['id'],))
            portrait = None
            if render is not None:
                try:
                    target = (base.parent / render['file_path']).resolve()
                except (OSError, ValueError):
                    target = None
                if target is not None and target.is_relative_to(base) and target.is_file():
                    portrait = target
            prints.append(exports.CardPrint(id=card['id'], name=card['name'] or '', subtitle=card['look'] or '', render=portrait))
        title = genres.pack(category).get('wall_title') or category
    finally:
        conn.close()
    return _archive(f"{exports.slug(title, 'cards')}.zip", len(prints), lambda archive: exports.build_card_zip(archive, title, prints))

def prepare_scene(scene_id: str) -> dict:
    conn = connect_read()
    try:
        scene = one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene_id,))
        if scene is None:
            raise not_found('Scene')
        base = render_dir().resolve()
        frames: list[Path] = []
        prefixes: list[str] = []
        for image in rows(conn, 'SELECT i.id, l.rank AS label_rank, l.name AS label_name FROM images i LEFT JOIN labels l ON l.id = i.label_id WHERE i.scene_id = ? ORDER BY CASE WHEN l.id IS NULL THEN 1 ELSE 0 END, l.rank, i.position', (scene_id,)):
            render = one(conn, "SELECT file_path FROM renders WHERE subject_type = 'image' AND subject_id = ? ORDER BY revision DESC LIMIT 1", (image['id'],))
            if render is None:
                continue
            try:
                target = (base.parent / render['file_path']).resolve()
            except (OSError, ValueError):
                continue
            if target.is_relative_to(base) and target.is_file():
                frames.append(target)
                prefixes.append(exports.label_prefix(image['label_rank'], image['label_name']))
        if not frames:
            raise invalid('This set has no rendered frames to export yet.')
        organised = any((head != exports.UNLABELLED_PREFIX for head in prefixes))
        name = exports.set_folder(scene['title'], scene['set_no'])
    finally:
        conn.close()
    return _archive(f'{name}.zip', len(frames), lambda archive: exports.build_zip(archive, scene['title'], frames, scene['set_no'], prefixes if organised else None))
