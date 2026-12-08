from __future__ import annotations
import base64
import hashlib
import io
import json
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from .. import genres, i18n
from ..config import optional
from . import app_settings
logger = logging.getLogger(__name__)
MODES = ('vision', 'brief')
DEFAULT_MODE = 'vision'
_KEY = 'dataset.tagging.{gid}'
VISION_MODEL = 'qwen/qwen3-vl-235b-a22b-instruct'
VISION_PROVIDER = {'data_collection': 'deny'}
LONG_SIDE = 512
NONE = 'none'

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def chosen(conn: sqlite3.Connection, gid: str) -> str:
    saved = app_settings.get(conn, _KEY.format(gid=gid), '').strip()
    return saved if saved in MODES else DEFAULT_MODE

def routed() -> bool:
    try:
        _route()
    except RuntimeError:
        return False
    return True

def mode_of(conn: sqlite3.Connection, gid: str) -> str:
    return chosen(conn, gid) if routed() else 'brief'

def set_choice(conn: sqlite3.Connection, gid: str, mode: str) -> None:
    if genres.dataset(gid) is None:
        raise ValueError(f'{gid!r} has no DATASET page')
    if mode not in MODES:
        raise ValueError(f'tagging is one of {list(MODES)}')
    app_settings.set(conn, _KEY.format(gid=gid), mode)

def listing(conn: sqlite3.Connection) -> list[dict]:
    modes, default = (list(MODES), DEFAULT_MODE) if routed() else (['brief'], 'brief')
    return [{'genre': gid, 'modes': modes, 'default_mode': default, 'mode': mode_of(conn, gid)} for gid in genres.ids() if genres.dataset(gid) is not None]

def served(gid: str, locale: str=i18n.BASE) -> dict | None:
    schema = genres.dataset(gid)
    if schema is None:
        return None

    def say(key: str, fallback: str) -> str:
        text = i18n.resolve(key, locale, gid)
        return fallback if text == key else text
    tags = {}
    for name, tag in schema['tags'].items():
        values = []
        for v in tag['values']:
            if tag['group_of'] is not None or tag['kind'] == 'list':
                label = say(v['label'], v['key'])
            else:
                label = v.get('label') or v['key']
            values.append({'key': v['key'], 'label': label, **({'swatch': v['swatch']} if v.get('swatch') else {})})
        tags[name] = {'label': say(tag['label'], name.split('.', 1)[-1].replace('_', ' ')), 'kind': tag['kind'], 'values': values}
    tabs = []
    for t in schema['tabs']:
        sections = [{**sec, 'label': say(sec['label'], sec['label'])} for sec in t['sections']]
        tabs.append({'id': t['id'], 'label': say(t['label'], t['id']), 'all': t['all'], 'sections': sections, 'tags': t['tags']})
    return {'tabs': tabs, 'tags': tags, 'figure': schema['figure']}

def brief_tags(schema: dict, card: dict | None, outfit: dict | None, frame_card: dict | None) -> dict:
    out: dict[str, str] = {}
    for name, tag in schema['tags'].items():
        if tag['kind'] == 'list':
            continue
        if tag['kind'] == 'frame':
            deck = name.split('.', 1)[1]
            raw = (frame_card or {}).get(deck)
        else:
            row = card if tag['kind'] == 'card' else outfit
            raw = (row or {}).get(tag['column']) if tag['column'] else None
            if tag['group_of'] is not None and raw is not None:
                raw = tag['group_of'].get(str(raw))
        if raw is None or raw == '':
            continue
        raw = str(raw)
        if any((v['key'] == raw for v in tag['values'])):
            out[name] = raw
    for name, tag in schema['tags'].items():
        for src, table in (tag.get('from') or {}).items():
            hit = table.get(out.get(src, '')) if src in out else None
            if hit is not None:
                out[name] = hit
                break
    return out

def _loads(text: str | None, default):
    try:
        value = json.loads(text or '')
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default

def frames(conn: sqlite3.Connection, gid: str) -> dict:
    schema = _schema(gid)
    mode = mode_of(conn, gid)
    scenes = {r['id']: dict(r) for r in conn.execute('SELECT id, set_no, title, deck_draws FROM scenes WHERE category = ? AND archived = 0', (gid,))}
    if not scenes:
        return {'mode': mode, 'items': [], 'read': 0}
    marks = ','.join(('?' for _ in scenes))
    ids = tuple(scenes)
    cast: dict[str, tuple] = {}
    for r in conn.execute(f'SELECT scene_id, card_id, outfit_id FROM scene_cast WHERE scene_id IN ({marks}) ORDER BY scene_id, position DESC', ids):
        cast[r['scene_id']] = (r['card_id'], r['outfit_id'])
    images = [dict(r) for r in conn.execute(f'SELECT id, scene_id, position, use_scene_cast, cast_override FROM images WHERE scene_id IN ({marks}) ORDER BY scene_id, position, created_at', ids)]
    card_ids, outfit_ids = (set(), set())
    for img in images:
        who = cast.get(img['scene_id'])
        if not img['use_scene_cast']:
            override = _loads(img['cast_override'], [])
            who = (override[0].get('card_id'), override[0].get('outfit_id')) if override and isinstance(override[0], dict) else None
        img['_who'] = who
        if who:
            card_ids.add(who[0])
            if who[1]:
                outfit_ids.add(who[1])
    cards = _rows_by_id(conn, 'cards', card_ids)
    outfits = _rows_by_id(conn, 'outfits', outfit_ids)
    renders: dict[str, list] = {}
    for r in conn.execute(f"SELECT r.id, r.subject_id, r.revision, r.file_path, r.width, r.height, r.starred, r.starred_at, r.created_at FROM renders r JOIN images i ON i.id = r.subject_id WHERE r.subject_type = 'image' AND i.scene_id IN ({marks}) ORDER BY r.subject_id, r.revision", ids):
        renders.setdefault(r['subject_id'], []).append(dict(r))
    from ..faces import current_render
    current = {iid: current_render(rs) for iid, rs in renders.items()}
    seen = {r['render_id']: dict(r) for r in _vision_rows(conn, [c['id'] for c in current.values() if c])}
    items, read, rank = ([], 0, {})
    for img in images:
        k = rank.get(img['scene_id'], 0)
        rank[img['scene_id']] = k + 1
        ren = current.get(img['id'])
        if not ren:
            continue
        scene = scenes[img['scene_id']]
        dealt = (_loads(scene['deck_draws'], {}).get('brief') or {}).get('cards') or []
        frame_card = dealt[k] if k < len(dealt) and isinstance(dealt[k], dict) else None
        who = img['_who']
        tags = brief_tags(schema, cards.get(who[0]) if who else None, outfits.get(who[1]) if who and who[1] else None, frame_card)
        source = 'brief'
        row = seen.get(ren['id'])
        if mode == 'vision' and row and (not row['error']):
            tags, source = (_loads(row['tags'], {}), 'vision')
            read += 1
        items.append({'render_id': ren['id'], 'image_id': img['id'], 'scene_id': img['scene_id'], 'set_no': scene['set_no'], 'title': scene['title'], 'position': img['position'], 'file_path': ren['file_path'], 'width': ren['width'], 'height': ren['height'], 'starred': ren['starred'], 'created_at': ren['created_at'], 'tags': tags, 'source': source})
    items.sort(key=lambda it: it['created_at'], reverse=True)
    return {'mode': mode, 'items': items, 'read': read}

def _rows_by_id(conn: sqlite3.Connection, table: str, ids: set) -> dict[str, dict]:
    if not ids:
        return {}
    marks = ','.join(('?' for _ in ids))
    return {r['id']: dict(r) for r in conn.execute(f'SELECT * FROM {table} WHERE id IN ({marks})', tuple(ids))}

def _vision_rows(conn: sqlite3.Connection, render_ids: list[str]):
    for i in range(0, len(render_ids), 500):
        chunk = render_ids[i:i + 500]
        marks = ','.join(('?' for _ in chunk))
        yield from conn.execute(f'SELECT render_id, tags, error FROM render_tags WHERE render_id IN ({marks})', tuple(chunk))

def instruction(gid: str) -> str:
    schema = _schema(gid)
    lines = []
    for name, tag in schema['tags'].items():
        if tag['kind'] == 'frame':
            items = '; '.join((f"{v['key']} = {v['text']}" for v in tag['values']))
        else:
            items = ' | '.join((v['key'] for v in tag['values']))
        lines.append(f'- "{name}": {items}')
    return schema['instruction'].strip() + f'''\n\nReturn one JSON object and nothing else, with one key per tag below. Each value is exactly one item copied character for character from that tag's list, or "{NONE}". Where a list gives "key = description", return the key.\n\nTags:\n''' + '\n'.join(lines)

def check(schema: dict, doc: dict) -> tuple[dict, list[str]]:
    tags, bad = ({}, [])
    for name, tag in schema['tags'].items():
        value = doc.get(name)
        if value is None or value == NONE:
            continue
        if isinstance(value, str) and any((v['key'] == value for v in tag['values'])):
            tags[name] = value
        else:
            bad.append(f'{name}={value!r}')
    return (tags, bad)

def _image_data_url(path: Path) -> str:
    from PIL import Image, ImageOps
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((LONG_SIDE, LONG_SIDE), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, 'JPEG', quality=90)
    return 'data:image/jpeg;base64,' + base64.b64encode(buf.getvalue()).decode()

def _route() -> tuple[str, str]:
    url, key = (optional('WRITER_ROUTE_URL').rstrip('/'), optional('WRITER_ROUTE_KEY'))
    if not url.startswith('https://') or not key:
        raise RuntimeError('WRITER_ROUTE_URL (https) and WRITER_ROUTE_KEY are needed to read frames')
    return (url, key)

def ask_vision(prompt: str, data_url: str, *, post=None) -> tuple[dict, float]:
    import httpx
    url, key = _route()
    body = {'model': VISION_MODEL, 'max_tokens': 2000, 'temperature': 0.1, 'provider': VISION_PROVIDER, 'usage': {'include': True}, 'messages': [{'role': 'system', 'content': prompt}, {'role': 'user', 'content': [{'type': 'image_url', 'image_url': {'url': data_url}}, {'type': 'text', 'text': 'Tag this image.'}]}]}
    send = post or (lambda u, **kw: httpx.post(u, timeout=90, **kw))
    resp = send(url + '/chat/completions', json=body, headers={'authorization': f'Bearer {key}'})
    resp.raise_for_status()
    data = resp.json()
    text = data['choices'][0]['message']['content'] or ''
    start, end = (text.find('{'), text.rfind('}'))
    if start < 0 or end <= start:
        raise ValueError('the answer holds no JSON object')
    return (json.loads(text[start:end + 1]), float((data.get('usage') or {}).get('cost') or 0))
RETRY_AFTER_S = 3600
WORKERS = 4

def _schema(gid: str) -> dict:
    schema = genres.dataset(gid)
    if schema is None:
        raise ValueError(f'{gid!r} has no DATASET page')
    return schema

def pending(conn: sqlite3.Connection, limit: int) -> list[tuple[str, str, str]]:
    gids = [g['genre'] for g in listing(conn) if g['mode'] == 'vision']
    if not gids:
        return []
    marks = ','.join(('?' for _ in gids))
    stale = datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() - RETRY_AFTER_S, timezone.utc).isoformat(timespec='seconds')
    return [(r['id'], r['category'], r['file_path']) for r in conn.execute(f"SELECT r.id, s.category, r.file_path FROM renders r JOIN images i ON i.id = r.subject_id JOIN scenes s ON s.id = i.scene_id LEFT JOIN render_tags t ON t.render_id = r.id WHERE r.subject_type = 'image' AND s.archived = 0 AND (t.render_id IS NULL OR (t.error != '' AND t.created_at < ?)) AND s.category IN ({marks}) ORDER BY r.created_at DESC LIMIT ?", (stale, *gids, limit))]

def read_frame(gid: str, file_path: str, *, render_root: Path, ask=None) -> dict:
    schema = _schema(gid)
    prompt = instruction(gid)
    out = {'tags': {}, 'invalid': [], 'cost_usd': 0.0, 'error': '', 'prompt_sha': hashlib.sha256(prompt.encode()).hexdigest()[:12]}
    try:
        root = render_root.resolve()
        source = (root / Path(file_path).name).resolve()
        if not source.is_relative_to(root) or not source.is_file():
            raise FileNotFoundError(f'render file missing: {file_path}')
        doc, out['cost_usd'] = (ask or ask_vision)(prompt, _image_data_url(source))
        out['tags'], out['invalid'] = check(schema, doc)
    except Exception as exc:
        out['error'] = f'{type(exc).__name__}: {exc}'[:500]
    return out

def store(conn: sqlite3.Connection, render_id: str, read: dict) -> None:
    conn.execute("INSERT INTO render_tags (render_id, tags, invalid, model, prompt_sha, cost_usd, error, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(render_id) DO UPDATE SET tags = excluded.tags, invalid = excluded.invalid, model = excluded.model, prompt_sha = excluded.prompt_sha, cost_usd = render_tags.cost_usd + excluded.cost_usd, error = excluded.error, created_at = excluded.created_at WHERE render_tags.error != ''", (render_id, json.dumps(read['tags'], ensure_ascii=False), json.dumps(read['invalid'], ensure_ascii=False), VISION_MODEL, read['prompt_sha'], read['cost_usd'], read['error'], _now()))
    conn.commit()
    if read['error']:
        logger.warning('dataset: %s not read: %s', render_id, read['error'])

def sweep(conn: sqlite3.Connection, *, render_root: Path, limit: int=8, ask=None) -> int:
    import concurrent.futures
    todo = pending(conn, limit)
    if not todo:
        return 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        reads = list(pool.map(lambda t: read_frame(t[1], t[2], render_root=render_root, ask=ask), todo))
    for (render_id, _, _), read in zip(todo, reads):
        store(conn, render_id, read)
    return len(todo)
