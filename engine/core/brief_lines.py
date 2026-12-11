from __future__ import annotations
import json
import pathlib
import re
FILE_NAME = 'decks/_brief_lines.json'
SCHEMA_VERSION = 1
MAX_TEXT = 240
MAX_DIRECTED_TEXT = 1600
FRAMES = 'frames'
POOL = 'pool'
PLACELESS = 'placeless'
MOMENTS_RATIOS = 'moments_ratios'
FREE = 'free'
CLIMB = 4
MAX_FREE_TEXT = 900
POOL_PARTS = {'moments': 8, 'close': 3, 'end': 2}
MAX_OPENING = 480
MAX_MOMENT = 240
MAX_NOTE = 500
MAX_LINES = 500
MAX_BYTES = 1024 * 1024
STATUSES = ('candidate', 'shipped')
SHIPPED = 'shipped'
INTENSITY = 'intensity'
_ID_RE = re.compile('^[a-z0-9_]{1,40}$')
_NAME_RE = re.compile('^[a-z][a-z0-9_]{0,31}$')
_ATTRIBUTE_SOURCE_RE = re.compile('^card\\.attributes\\.([a-z][a-z0-9_]{0,63})$')
OUTFIT_TYPE_SOURCE = 'outfit.otype'
_FILE_KEYS = frozenset({'schema_version', 'axes', 'lines'})
_AXIS_KEYS = frozenset({'source', 'groups'})
_LINE_KEYS = frozenset({'id', 'text', 'status', 'fits', 'note', POOL, PLACELESS, FREE})

class Refused(ValueError):
    pass

def _values_of(source: object, pack: dict) -> list[str]:
    if source == OUTFIT_TYPE_SOURCE:
        return [str(v) for v in pack['form'].get('outfit_types') or []]
    match = _ATTRIBUTE_SOURCE_RE.match(source) if isinstance(source, str) else None
    if not match:
        raise Refused(f"source {source!r} is neither {OUTFIT_TYPE_SOURCE!r} nor 'card.attributes.<key>'")
    declared = ((pack.get('attributes') or {}).get('card') or {}).get(match.group(1))
    values = declared.get('enum') if isinstance(declared, dict) else None
    if not values:
        raise Refused(f'source {source!r} names a card attribute this setting declares with no list of values')
    return [str(v) for v in values]

def _check_axes(axes: object, pack: dict) -> dict:
    if not isinstance(axes, dict):
        raise Refused('`axes` must be an object')
    for name, axis in axes.items():
        if name in (INTENSITY, FRAMES) or not _NAME_RE.match(str(name)):
            raise Refused(f'axis {name!r} needs a short lowercase name other than {INTENSITY!r} and {FRAMES!r}')
        if not isinstance(axis, dict) or set(axis) != _AXIS_KEYS:
            raise Refused(f'axis {name!r} holds exactly `source` and `groups`')
        groups = axis['groups']
        if not isinstance(groups, dict) or not groups:
            raise Refused(f'axis {name!r} needs at least one group')
        placed: list[str] = []
        for group, members in groups.items():
            if not _NAME_RE.match(str(group)):
                raise Refused(f'axis {name!r}: group {group!r} needs a short lowercase name')
            if not isinstance(members, list) or not members:
                raise Refused(f'axis {name!r}: group {group!r} needs a list of values')
            placed += [str(m) for m in members]
        values = _values_of(axis['source'], pack)
        missing = sorted(set(values) - set(placed))
        unknown = sorted(set(placed) - set(values))
        twice = sorted({m for m in placed if placed.count(m) > 1})
        if missing or unknown or twice:
            raise Refused(f"axis {name!r}: every value of {axis['source']} belongs to one group. Unplaced {missing}, unknown {unknown}, placed twice {twice}")
    return axes

def _rungs(pack: dict) -> list[int]:
    return [int(rung['level']) for rung in pack['ladder']['rungs']]

def _check_line(line: object, axes: dict, rungs: list[int]) -> None:
    if not isinstance(line, dict):
        raise Refused(f'a line must be an object, found {line!r}')
    where = f"line {line.get('id')!r}"
    if not _ID_RE.match(str(line.get('id'))):
        raise Refused(f'{where}: an id is lowercase letters, digits and underscores')
    unknown = sorted(set(line) - _LINE_KEYS)
    if unknown:
        raise Refused(f'{where} carries unknown key(s) {unknown}')
    fits = line.get('fits')
    directed = isinstance(fits, dict) and FRAMES in fits
    text = line.get('text')
    if POOL in line:
        if directed:
            raise Refused(f'{where}: a pool line fits every image count, so it names no `fits.frames`')
        if not isinstance(text, str) or not text or text != text.strip() or (len(text) > MAX_OPENING) or ('\n' in text):
            raise Refused(f"{where}: a pool line's `text` is its opening, one trimmed line of at most {MAX_OPENING} characters")
        _check_pool(line[POOL], where)
    elif directed:
        if not isinstance(text, str) or not text or text != text.strip() or (len(text) > MAX_DIRECTED_TEXT):
            raise Refused(f"{where}: a directed line's `text` is trimmed and at most {MAX_DIRECTED_TEXT} characters")
    elif not isinstance(text, str) or not text or text != text.strip() or (len(text) > MAX_TEXT) or ('\n' in text):
        raise Refused(f'{where}: `text` is one trimmed line of at most {MAX_TEXT} characters')
    if FREE in line:
        _check_free(line[FREE], where)
    if line.get('status') not in STATUSES:
        raise Refused(f'{where}: `status` is one of {list(STATUSES)}')
    if PLACELESS in line and line[PLACELESS] is not True:
        raise Refused(f'{where}: `placeless` is true, or left out of a line that names its place')
    note = line.get('note', '')
    if not isinstance(note, str) or len(note) > MAX_NOTE:
        raise Refused(f'{where}: `note` is text of at most {MAX_NOTE} characters')
    if not isinstance(fits, dict):
        raise Refused(f'{where}: `fits` must be an object')
    if directed:
        counts = fits[FRAMES]
        if not isinstance(counts, list) or not counts or (not all((isinstance(n, int) and (not isinstance(n, bool)) and (1 <= n <= 12) for n in counts))):
            raise Refused(f'{where}: `fits.frames` lists the image counts it is written for, 1 to 12')
    levels = fits.get(INTENSITY)
    if not isinstance(levels, list) or not levels or (not set(levels) <= set(rungs)):
        raise Refused(f'{where}: `fits.intensity` lists the rungs it holds, from {rungs}')
    for axis, groups in fits.items():
        if axis in (INTENSITY, FRAMES):
            continue
        if axis not in axes:
            raise Refused(f'{where}: `fits.{axis}` names no axis of this file')
        known = axes[axis]['groups']
        if not isinstance(groups, list) or not groups or (not set(groups) <= set(known)):
            raise Refused(f'{where}: `fits.{axis}` lists groups from {sorted(known)}. Leave the axis out when the line fits all of them')

def _check_free(free: object, where: str) -> None:
    text = free.get('text') if isinstance(free, dict) else None
    climb = free.get('climb') if isinstance(free, dict) else None
    if not isinstance(free, dict) or set(free) != {'text', 'climb'} or (not isinstance(text, str)) or (not text) or (text != text.strip()) or ('\n' in text) or (len(text) > MAX_FREE_TEXT) or (not isinstance(climb, list)) or (len(climb) != CLIMB) or (not all((isinstance(c, str) and c and (c == c.strip()) and ('\n' not in c) and (len(c) <= MAX_MOMENT) for c in climb))):
        raise Refused(f'{where}: `free` holds `text`, one trimmed line of at most {MAX_FREE_TEXT} characters, and `climb`, {CLIMB} trimmed lines of at most {MAX_MOMENT}')

def _check_pool(pool: object, where: str) -> None:
    if not isinstance(pool, dict) or set(pool) != set(POOL_PARTS):
        raise Refused(f'{where}: `pool` holds exactly {sorted(POOL_PARTS)}')
    for part, fewest in POOL_PARTS.items():
        items = pool[part]
        if not isinstance(items, list) or len(items) < fewest or (not all((isinstance(m, str) and m and (m == m.strip()) and ('\n' not in m) and (len(m) <= MAX_MOMENT) for m in items))) or (len(set(items)) != len(items)):
            raise Refused(f'{where}: `pool.{part}` lists at least {fewest} different moments, each one trimmed line of at most {MAX_MOMENT} characters')

def frame_parts(frames: int) -> list[str]:
    return ['end' if i == frames else 'close' if i % 3 == 0 else 'moments' for i in range(1, frames + 1)]

def climb_spans(frames: int) -> list[tuple[int, int, int]]:
    frames = max(1, min(12, int(frames)))
    before = frames - 1
    runs = 3 if before >= 3 else before
    steps = {3: [0, 1, 2], 2: [0, 2], 1: [0], 0: []}[runs]
    spans: list[tuple[int, int, int]] = []
    first = 1
    for k, step in enumerate(steps):
        size = before // runs + (1 if k < before % runs else 0)
        spans.append((first, first + size - 1, step))
        first += size
    return [*spans, (frames, frames, CLIMB - 1)]

def compose_free(line: dict, frames: int) -> str:
    if FREE not in line:
        return line['text']
    free = line[FREE]
    rows = [f"Frame {a}: {free['climb'][step]}" if a == b else f"Frames {a} to {b}: {free['climb'][step]}" for a, b, step in climb_spans(frames)]
    return '\n'.join([free['text'], *rows])

def compose(line: dict, frames: int, random) -> str:
    if POOL not in line:
        return line['text']
    parts = frame_parts(max(1, min(12, int(frames))))
    drawn = {part: random.sample(line[POOL][part], parts.count(part)) for part in POOL_PARTS}
    moments = [drawn[part].pop() for part in parts]
    return '\n'.join([line['text'], *(f'Frame {i}: {m}' for i, m in enumerate(moments, 1))])

def parse(doc: object, pack: dict) -> dict:
    if not isinstance(doc, dict) or not _FILE_KEYS <= set(doc) or set(doc) - _FILE_KEYS - {MOMENTS_RATIOS}:
        raise Refused(f'the file holds {sorted(_FILE_KEYS)}, and may name `{MOMENTS_RATIOS}`')
    if doc['schema_version'] != SCHEMA_VERSION:
        raise Refused(f'schema_version must be {SCHEMA_VERSION}')
    axes = _check_axes(doc['axes'], pack)
    if MOMENTS_RATIOS in doc:
        ratios, offered = (doc[MOMENTS_RATIOS], (pack.get('render') or {}).get('aspect_ratios') or [])
        if not isinstance(ratios, list) or not ratios or len(set(map(str, ratios))) != len(ratios) or (not all((isinstance(r, str) and r in offered for r in ratios))):
            raise Refused(f"`{MOMENTS_RATIOS}` lists the frame shapes the moments were written for, each once, from the setting's render.aspect_ratios {offered}")
    lines = doc['lines']
    if not isinstance(lines, list) or len(lines) > MAX_LINES:
        raise Refused(f'`lines` is a list of at most {MAX_LINES}')
    rungs = _rungs(pack)
    for line in lines:
        _check_line(line, axes, rungs)
    for key in ('id', 'text'):
        seen = [line[key] for line in lines]
        twice = sorted({value for value in seen if seen.count(value) > 1})
        if twice:
            raise Refused(f'two lines share the {key} {twice[0]!r}')
    shipped = [line for line in lines if line['status'] == SHIPPED]
    if shipped:
        bare = [r for r in rungs if not any((r in line['fits'][INTENSITY] for line in shipped))]
        if bare:
            raise Refused(f'no shipped line holds intensity {bare}, so the dice could come up empty there')
    placeless = [line for line in shipped if line.get(PLACELESS)]
    if placeless:
        bare = [r for r in rungs if not any((r in line['fits'][INTENSITY] for line in placeless))]
        if bare:
            raise Refused(f'no shipped placeless line holds intensity {bare}, so a set with a chosen place could come up empty there')
    return doc

def read(directory: pathlib.Path, pack: dict) -> dict | None:
    path = pathlib.Path(directory) / FILE_NAME
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise Refused(f'{path} could not be read: {exc}') from exc
    if len(raw) > MAX_BYTES:
        raise Refused(f'{path} is larger than {MAX_BYTES} bytes')
    try:
        doc = json.loads(raw)
    except ValueError as exc:
        raise Refused(f'{path} is not valid JSON: {exc}') from exc
    return parse(doc, pack)

def served(doc: dict | None) -> dict | None:
    if doc is None:
        return None
    lines = [{'id': line['id'], 'text': line['text'], 'fits': line['fits'], **({POOL: line[POOL]} if POOL in line else {}), **({PLACELESS: True} if line.get(PLACELESS) else {}), **({FREE: line[FREE]} if FREE in line else {})} for line in doc['lines'] if line['status'] == SHIPPED]
    if not lines:
        return None
    axes = [{'key': key, 'source': axis['source'], 'groups': axis['groups']} for key, axis in doc['axes'].items()]
    return {'axes': axes, 'lines': lines, **({MOMENTS_RATIOS: list(doc[MOMENTS_RATIOS])} if MOMENTS_RATIOS in doc else {})}

def line_faults(doc: dict) -> list[str]:
    from .services import prompt_rules
    faults: list[str] = []
    for line in doc['lines']:
        pool = line.get(POOL) or {}
        free = line.get(FREE) or {}
        for text in [line['text'], *(m for part in POOL_PARTS for m in pool.get(part, [])), *([free['text'], *free['climb']] if free else [])]:
            banned = prompt_rules.BANNED_TERMS_RE.search(text)
            if banned:
                faults.append(f"{line['id']}: holds the banned term {banned.group(0)!r}")
            for negation in prompt_rules.find_negations(text):
                faults.append(f"{line['id']}: holds the negation {negation!r}. A renderer draws what is named, so name what is there")
    return faults

def coverage(doc: dict, pack: dict, *, statuses: tuple[str, ...]=(SHIPPED,)) -> list[dict]:
    lines = [line for line in doc['lines'] if line['status'] in statuses]
    cells: list[dict] = [{'intensity': rung} for rung in _rungs(pack)]
    for key, axis in doc['axes'].items():
        cells = [{**cell, key: group} for cell in cells for group in axis['groups']]
    for cell in cells:
        cell['lines'] = sum((all((k == 'lines' or (k == INTENSITY and v in line['fits'][INTENSITY]) or (k != INTENSITY and v in line['fits'].get(k, [v])) for k, v in cell.items())) for line in lines))
    return cells
