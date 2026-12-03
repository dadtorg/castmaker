from __future__ import annotations
import json
import re
import sqlite3
from pathlib import Path
from ..db import rows
def _seed_path() -> Path:
    """"""
    from engine import runtime
    from .. import genres
    found = runtime().packages_dir / 'keyword_shortlist.json'
    for root in runtime().additional_packages_dirs:
        for child in genres.installed_dirs(Path(root)):
            if (child / 'keyword_shortlist.json').is_file():
                found = child / 'keyword_shortlist.json'
    return found
_CACHE: dict[str, object] = {'mtime': None, 'categories': {}}
_MATCH: dict[str, object] = {'mtime': object(), 'index': (set(), set(), 1)}
_SCAN: dict[str, object] = {'key': None, 'value': ([], {})}

def shortlist() -> dict[str, list[str]]:
    try:
        seed = _seed_path()
        mtime = (str(seed), seed.stat().st_mtime_ns)
    except OSError:
        return {}
    if _CACHE['mtime'] != mtime:
        try:
            raw = json.loads(seed.read_text(encoding='utf-8'))
            found = raw.get('categories') or {}
        except Exception:
            found = {}
        _CACHE['categories'] = {str(name): [str(p).strip().lower() for p in phrases if str(p).strip()] for name, phrases in found.items() if isinstance(phrases, list)}
        _CACHE['mtime'] = mtime
    return _CACHE['categories']

def phrases() -> list[str]:
    seen: list[str] = []
    for group in shortlist().values():
        for phrase in group:
            if phrase not in seen:
                seen.append(phrase)
    return seen

def _rendered(conn: sqlite3.Connection, category: str) -> list[sqlite3.Row]:
    return rows(conn, "SELECT i.id AS id, i.prompt AS prompt FROM images i JOIN scenes s ON s.id = i.scene_id WHERE s.category = ? AND s.archived = 0 AND i.prompt <> '' AND EXISTS (SELECT 1 FROM renders r             WHERE r.subject_type = 'image' AND r.subject_id = i.id)", (category,))

def _home() -> dict[str, str]:
    return {phrase: group for group, words in shortlist().items() for phrase in words}
_WORD = re.compile('[a-z]+')

def _flat(text: str) -> str:
    return text.replace('-', ' ')

def _index() -> tuple[dict[str, list[str]], set[str], int]:
    key = _CACHE['mtime']
    if _MATCH.get('mtime') != key:
        wanted: dict[str, list[str]] = {}
        for phrase in phrases():
            wanted.setdefault(_flat(phrase), []).append(phrase)
        _MATCH['mtime'] = key
        _MATCH['index'] = (wanted, {flat.split(' ', 1)[0] for flat in wanted if ' ' in flat}, max((flat.count(' ') + 1 for flat in wanted), default=1))
    return _MATCH['index']

def _in(text: str) -> set[str]:
    wanted, starters, longest = _index()
    flat = _flat(text)
    spans = [(m.group(0), m.start(), m.end()) for m in _WORD.finditer(flat)]
    found: set[str] = set()

    def take(piece: str) -> None:
        if piece in wanted:
            found.update(wanted[piece])
        elif piece.endswith('s') and piece[:-1] in wanted:
            found.update(wanted[piece[:-1]])
    for i, (word, _start, _end) in enumerate(spans):
        take(word)
        if word not in starters:
            continue
        piece = word
        for j in range(i + 1, min(i + longest, len(spans))):
            if flat[spans[j - 1][2]:spans[j][1]] != ' ':
                break
            piece = piece + ' ' + spans[j][0]
            take(piece)
    return found

def _fingerprint(conn: sqlite3.Connection, category: str) -> tuple:
    row = conn.execute("SELECT COUNT(*) AS n, COALESCE(MAX(i.updated_at), '') AS m FROM images i JOIN scenes s ON s.id = i.scene_id WHERE s.category = ? AND s.archived = 0 AND i.prompt <> '' AND EXISTS (SELECT 1 FROM renders r             WHERE r.subject_type = 'image' AND r.subject_id = i.id)", (category,)).fetchone()
    return (category, row[0], row[1], _CACHE['mtime'])

def _scan(conn: sqlite3.Connection, category: str) -> tuple[list[str], dict[str, set[str]]]:
    wanted = phrases()
    seen = _fingerprint(conn, category)
    if _SCAN.get('key') == seen:
        return _SCAN['value']
    every: list[str] = []
    found: dict[str, set[str]] = {phrase: set() for phrase in wanted}
    for row in _rendered(conn, category):
        every.append(row['id'])
        for phrase in _in((row['prompt'] or '').lower()):
            found[phrase].add(row['id'])
    _SCAN['key'] = seen
    _SCAN['value'] = (every, found)
    return (every, found)

def _facet(found: dict[str, set[str]], home: dict[str, str], picked: list[str]) -> set[str] | None:
    groups: dict[str, set[str]] = {}
    for word in picked:
        ids = found.get(word)
        if ids is None:
            continue
        groups.setdefault(home.get(word, word), set()).update(ids)
    if not groups:
        return None
    pool: set[str] | None = None
    for ids in groups.values():
        pool = set(ids) if pool is None else pool & ids
    return pool

def look(conn: sqlite3.Connection, category: str, picked: list[str] | None=None) -> dict:
    chosen = list(picked or [])
    every, found = _scan(conn, category)
    home = _home()
    pool = _facet(found, home, chosen)
    tally: dict[str, int] = {}
    for phrase in found:
        toggled = [word for word in chosen if word != phrase] if phrase in chosen else [*chosen, phrase]
        after = _facet(found, home, toggled)
        tally[phrase] = len(every) if after is None else len(after)
    return {'categories': shortlist(), 'totals': {phrase: len(ids) for phrase, ids in found.items()}, 'counts': tally, 'image_ids': None if pool is None else sorted(pool), 'picked': chosen, 'total': len(every)}
