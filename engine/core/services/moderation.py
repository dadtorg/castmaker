from __future__ import annotations
import asyncio
import collections
import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from .. import genres
from . import app_settings
logger = logging.getLogger(__name__)
MODES = genres.MODERATION_MODES
KINDS = frozenset({'image_render', 'portrait_render', 'outfit_render', 'workshop_prompt'})
_KEY = 'moderation.mode.{gid}'

class ModerationUnavailable(ValueError):
    pass

def offered(gid: str) -> list[str]:
    block = genres.moderation(gid)
    return list(block['modes']) if block else ['off']

def default_mode(gid: str) -> str:
    block = genres.moderation(gid)
    return block['default_mode'] if block else 'off'

def chosen(conn: sqlite3.Connection, gid: str) -> str:
    if not gid:
        return 'off'
    saved = app_settings.get(conn, _KEY.format(gid=gid), '').strip()
    return saved if saved in offered(gid) else default_mode(gid)

def set_choice(conn: sqlite3.Connection, gid: str, mode: str) -> None:
    if gid not in genres.ids():
        raise ValueError(f'Unknown setting {gid!r}.')
    if mode not in offered(gid):
        raise ValueError(f"The {gid!r} setting offers {', '.join(offered(gid))}, not {mode!r}.")
    if mode == 'llm':
        _route(((genres.moderation(gid) or {}).get('rewrite') or {}).get('model', ''))
    app_settings.set(conn, _KEY.format(gid=gid), mode)

def listing(conn: sqlite3.Connection) -> list[dict]:
    out = []
    for gid in genres.ids():
        block = genres.moderation(gid)
        out.append({'genre': gid, 'declared': block is not None, 'modes': offered(gid), 'default_mode': default_mode(gid), 'chosen': chosen(conn, gid), 'rewrite_model': (block.get('rewrite') or {}).get('model', '') if block else '', 'explicit': bool(genres.capabilities(gid).get('extended_framing'))})
    return out

def _stored(conn: sqlite3.Connection, kind: str, target_id: str) -> tuple[str, str] | None:
    sql = {'image_render': 'SELECT i.prompt, s.category FROM images i JOIN scenes s ON s.id = i.scene_id WHERE i.id = ?', 'portrait_render': 'SELECT prompt, category FROM cards WHERE id = ?', 'outfit_render': 'SELECT o.prompt, c.category FROM outfits o JOIN cards c ON c.id = o.card_id WHERE o.id = ?', 'workshop_prompt': 'SELECT p.prompt, g.genre AS category FROM workshop_prompts p JOIN workshop_grids g ON g.id = p.grid_id WHERE p.id = ?'}.get(kind)
    row = conn.execute(sql, (target_id,)).fetchone() if sql else None
    if row is None or not (row['prompt'] or '').strip():
        return None
    return (row['prompt'], row['category'] or '')

def _cast(conn: sqlite3.Connection, kind: str, target_id: str) -> list[dict]:
    from . import age_gate
    if kind == 'portrait_render':
        ids = [target_id]
    elif kind == 'outfit_render':
        row = conn.execute('SELECT card_id FROM outfits WHERE id = ?', (target_id,)).fetchone()
        ids = [row['card_id']] if row is not None and row['card_id'] else []
    elif kind == 'workshop_prompt':
        ids = []
    else:
        image = conn.execute('SELECT scene_id, use_scene_cast, cast_override FROM images WHERE id = ?', (target_id,)).fetchone()
        ids = age_gate.image_cast_card_ids(conn, dict(image)) if image is not None else []
    cards = []
    for card_id in ids:
        row = conn.execute('SELECT * FROM cards WHERE id = ?', (card_id,)).fetchone()
        if row is not None:
            cards.append(dict(row))
    return cards

def _face_hand(card: dict) -> dict:
    try:
        return (json.loads(card.get('casting') or '{}') or {}).get('face_hand') or {}
    except (TypeError, ValueError, AttributeError):
        return {}

def _term_re(term: str) -> re.Pattern:
    return re.compile(f'\\b{re.escape(term)}\\b', re.IGNORECASE)

def _cased(found: str, replacement: str) -> str:
    if found[:1].isupper() and replacement[:1].islower():
        return replacement[0].upper() + replacement[1:]
    return replacement

def _raise_ages(text: str, cast: list[dict], floor: int | None, changes: list[str]) -> str:
    if not floor:
        return text
    from . import assembly
    for noun in dict.fromkeys((assembly.subject_noun(card) for card in cast)):
        pattern = re.compile(f'\\b(\\d{{1,3}})-year-old (adult )?{re.escape(noun)}\\b')

        def lift(m: re.Match) -> str:
            age = int(m.group(1))
            if age >= floor:
                return m.group(0)
            changes.append(f'age {age} → {floor}')
            return f"{floor}-year-old {m.group(2) or ''}{noun}"
        text = pattern.sub(lift, text)
    return text

def code_pass(text: str, cast: list[dict], block: dict) -> tuple[str, list[str], list[str]]:
    swaps: list[tuple[str, str, str]] = []
    for card in cast:
        hand = _face_hand(card)
        for slot, rule in (block.get('face') or {}).items():
            words = (card.get(f'face_{slot}') or '').strip()
            if hand.get(slot) in rule['families'] and words and (words in text) and (words != rule['words']):
                swaps.append((slot, words, rule['words']))
    terms = sorted(block.get('terms') or [], key=lambda pair: -len(pair[0]))
    changes: list[str] = []
    out = _raise_ages(text, cast, block.get('raise_age_to'), changes)
    fired = ['age'] if changes else []
    if not swaps and (not fired) and (not any((_term_re(term).search(out) for term, _ in terms))):
        return (text, [], [])
    fired.extend((f'face:{slot}' for slot, _, _ in swaps))
    for _, words, adult in swaps:
        if words in out:
            out = out.replace(words, adult)
            changes.append(f'{words} → {adult}')
    for term, replacement in terms:
        out, n = _term_re(term).subn(lambda m: _cased(m.group(0), replacement), out)
        if n:
            fired.append(f'term:{term}')
            changes.append(f'{term} → {replacement}' + (f' ×{n}' if n > 1 else ''))
    return (out, changes, fired)

def _split_identity(text: str, cast: list[dict]) -> tuple[str, str] | None:
    ends = []
    for card in cast:
        name = (card.get('name') or '').strip()
        at = text.find(name) if name and (not name.lower().startswith('new ')) else -1
        stop = text.find('. ', at + len(name)) if at >= 0 else -1
        if stop < 0:
            return None
        ends.append(stop + 2)
    if not ends:
        return None
    cut = max(ends)
    return (text[:cut], text[cut:]) if text[cut:].strip() else None

def _route(model: str) -> dict:
    from ..providers import local
    from ..providers.writer_errors import WriterRefused
    try:
        route = local._route_for(model)
    except WriterRefused as exc:
        raise ModerationUnavailable(f'LLM moderation cannot run: {exc}') from exc
    if route is None:
        raise ModerationUnavailable(f'LLM moderation cannot run: {model} is not on the writer route. Add it to WRITER_ROUTE_MODELS with WRITER_ROUTE_URL and WRITER_ROUTE_KEY, or choose Code.')
    return route

def _call(block: dict, rest: str) -> tuple[str, dict, str]:
    import httpx
    from ..providers import retry_policy, writer_ledger
    model = block['rewrite']['model']
    route = _route(model)
    payload = {'model': route['wire'], 'temperature': 0.2, 'max_tokens': 1200, 'reasoning': {'enabled': False}, 'messages': [{'role': 'system', 'content': block['rewrite']['instruction']}, {'role': 'user', 'content': rest.strip()}], 'provider': {'order': list(route['hosts']), 'only': list(route['hosts']), 'allow_fallbacks': False, 'data_collection': 'deny'}}
    if route['zdr']:
        payload['provider']['zdr'] = True
    started, error, usage, text, host = (time.monotonic(), '', {}, '', '')
    for attempt in range(2):
        try:
            r = httpx.post(f"{route['url']}/chat/completions", json=payload, timeout=90, headers={'Authorization': f"Bearer {route['key']}"})
            body = r.json() if r.content else {}
        except (httpx.HTTPError, ValueError) as exc:
            error = f'{type(exc).__name__}: {exc}'[:200]
            continue
        usage = body.get('usage') or {} if isinstance(body, dict) else {}
        host = str(body.get('provider') or '') if isinstance(body, dict) else ''
        if r.status_code == 200 and isinstance(body, dict) and body.get('choices'):
            text = ((body['choices'][0].get('message') or {}).get('content') or '').strip()
            error = '' if text else 'the rewrite came back empty'
            break
        error = f'HTTP {r.status_code}: {json.dumps(body, ensure_ascii=False)[:160]}'
        if attempt == 0 and r.status_code in retry_policy.RETRYABLE_STATUS:
            time.sleep(2.0)
            continue
        break
    writer_ledger.record(provider='local', model=model, kind='moderation_rewrite', ok=not error, duration_ms=(time.monotonic() - started) * 1000, usage=usage, error=error, host=host)
    return (text, usage, error)
_CACHE: 'collections.OrderedDict[str, tuple[str, dict, str, float]]' = collections.OrderedDict()
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 4096
_FAILURE_TTL_S = 600.0

def _key(block: dict, rest: str) -> str:
    rw = block['rewrite']
    return hashlib.sha256(json.dumps([rw['model'], rw['instruction'], rest]).encode()).hexdigest()

def _cached(key: str) -> tuple[str, dict, str] | None:
    with _CACHE_LOCK:
        hit = _CACHE.get(key)
        if hit is None or (hit[2] and time.monotonic() - hit[3] > _FAILURE_TTL_S):
            return None
        _CACHE.move_to_end(key)
        return hit[:3]

def _store(key: str, result: tuple[str, dict, str]) -> None:
    with _CACHE_LOCK:
        _CACHE[key] = (*result, time.monotonic())
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)

def _rewritten(block: dict, rest: str) -> tuple[str, dict, str]:
    key = _key(block, rest)
    hit = _cached(key)
    if hit is None:
        hit = _call(block, rest)
        _store(key, hit)
    return hit

def _check(new_rest: str, rest: str, floor: int | None) -> list[str]:
    from . import prompt_rules
    if not new_rest.strip():
        return ['the rewrite came back empty']
    problems = []
    if len(new_rest.strip()) < len(rest.strip()) // 2:
        problems.append('the rewrite dropped more than half the scene')
    if prompt_rules.find_negations(new_rest):
        problems.append('a negation in the rewrite')
    if prompt_rules.BANNED_TERMS_RE.search(new_rest):
        problems.append('a banned age term in the rewrite')
    for m in re.finditer('\\b(\\d{1,3})-year-old\\b', new_rest):
        if floor and int(m.group(1)) < floor:
            problems.append(f'age {m.group(1)} in the rewrite, under {floor}')
    return problems

def moderate(conn: sqlite3.Connection, kind: str, target_id: str, category: str, text: str) -> tuple[str, dict | None]:
    block = genres.moderation(category or '')
    if kind not in KINDS or block is None:
        return (text, None)
    mode = chosen(conn, category)
    if mode == 'off':
        return (text, {'mode': mode})
    return moderate_text(text, _cast(conn, kind, target_id), block, mode)

def moderate_text(text: str, cast: list[dict], block: dict, mode: str) -> tuple[str, dict]:
    if mode == 'off':
        return (text, {'mode': mode})
    coded, changes, fired = code_pass(text, cast, block)
    if not fired:
        return (text, {'mode': mode, 'fired': []})
    record: dict = {'mode': mode, 'fired': fired, 'changes': changes}
    if mode != 'llm':
        return (coded, record)
    record['llm_model'] = block['rewrite']['model']
    split = _split_identity(coded, cast)
    if split is None:
        record['llm'] = 'kept the Code text: the identity sentence was not found'
        return (coded, record)
    head, rest = split
    new_rest, usage, error = _rewritten(block, rest)
    if usage.get('cost') is not None:
        record['llm_cost'] = usage['cost']
    problems = [error] if error else _check(new_rest, rest, block.get('raise_age_to'))
    if problems:
        record['llm'] = 'kept the Code text: ' + '; '.join(problems)
        return (coded, record)
    record['llm'] = 'rewritten'
    return (head + new_rest.strip(), record)

def needed_rewrites(conn: sqlite3.Connection, specs: list[dict]) -> list[tuple[str, dict, str]]:
    if not any((spec.get('kind') in KINDS for spec in specs)):
        return []
    if not any((chosen(conn, gid) == 'llm' for gid in genres.ids())):
        return []
    calls: dict[str, tuple[str, dict, str]] = {}
    for spec in specs:
        kind, target_id = (spec.get('kind'), str(spec.get('target_id') or ''))
        if kind not in KINDS or (spec.get('payload') or {}).get('render_spec'):
            continue
        found = _stored(conn, kind, target_id)
        if found is None:
            continue
        text, category = found
        block = genres.moderation(category)
        if block is None or chosen(conn, category) != 'llm':
            continue
        cast = _cast(conn, kind, target_id)
        coded, _, fired = code_pass(text, cast, block)
        split = _split_identity(coded, cast) if fired else None
        if split is None:
            continue
        key = _key(block, split[1])
        if key not in calls and _cached(key) is None:
            calls[key] = (key, block, split[1])
    return list(calls.values())

def fulfil(calls: list[tuple[str, dict, str]]) -> None:
    if not calls:
        return
    for _, block, _ in calls:
        _route(block['rewrite']['model'])
    with ThreadPoolExecutor(max_workers=min(8, len(calls))) as pool:
        results = list(pool.map(lambda call: _call(call[1], call[2]), calls))
    for (key, _, _), result in zip(calls, results):
        _store(key, result)

async def warm(conn: sqlite3.Connection, specs: list[dict]) -> None:
    calls = needed_rewrites(conn, specs)
    if calls:
        await asyncio.to_thread(fulfil, calls)
