from __future__ import annotations
import json
import sqlite3
from .. import genres
from ..db import rows
from . import casting_deal
NOTE_MAX = 500
BRIEF_MAX = 500
WARDROBE_MAX = 12
LINE_MAX = 200
DEFAULT_LOOKS = 6
CUSTOM_MAX = 200
CUSTOM_LOOKS_MAX = WARDROBE_MAX
TONES = ('library', 'darker', 'lighter')
SHARES = ('all', 'half', 'few')

def _her(conn: sqlite3.Connection, card: dict) -> tuple[dict[str, int], list[str]]:
    kinds: dict[str, int] = {}
    for hand in casting_deal.parse(card['casting']).get('looks_hand') or []:
        kind = hand.get('kind') or hand.get('design') if isinstance(hand, dict) else None
        if kind:
            kinds[str(kind)] = kinds.get(str(kind), 0) + 1
    colours: set[str] = set()
    for r in rows(conn, 'SELECT pieces, color FROM outfits WHERE card_id = ? AND archived = 0', (card['id'],)):
        try:
            pieces = json.loads(r['pieces'] or '[]')
        except ValueError:
            pieces = []
        for piece in pieces if isinstance(pieces, list) else []:
            if isinstance(piece, dict) and piece.get('color'):
                colours.add(str(piece['color']))
        if r['color']:
            colours.add(str(r['color']))
    return (kinds, sorted(colours))

def _previews(conn: sqlite3.Connection, category: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for r in rows(conn, "SELECT o.brief, r.file_path FROM outfits o JOIN cards c ON c.id = o.card_id JOIN renders r ON r.subject_type = 'outfit' AND r.subject_id = o.id WHERE c.category = ? AND o.archived = 0 AND r.file_path != '' ORDER BY r.created_at", (category,)):
        out[' '.join(str(r['brief'] or '').split())] = r['file_path']
    return out

def _used_previews(conn: sqlite3.Connection, category: str) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    links: list[tuple[str, str | None, str | None]] = []
    for r in rows(conn, 'SELECT casting FROM cards WHERE category = ?', (category,)):
        for hand in casting_deal.parse(r['casting']).get('looks_hand') or []:
            if not isinstance(hand, dict) or not hand.get('outfit'):
                continue
            if hand.get('library'):
                links.append((str(hand['outfit']), str(hand['library']), hand.get('kind')))
            elif hand.get('picked'):
                refs = hand.get('references') or []
                links.append((str(hand['outfit']), str(refs[0]) if refs else None, hand.get('design')))
            elif hand.get('design'):
                links.append((str(hand['outfit']), None, hand.get('design')))
    if not links:
        return ({}, {})
    newest: dict[str, tuple[str, str]] = {}
    ids = sorted({o for o, _, _ in links})
    for chunk in range(0, len(ids), 400):
        part = ids[chunk:chunk + 400]
        for r in rows(conn, f"SELECT r.subject_id, r.file_path, r.created_at FROM renders r JOIN outfits o ON o.id = r.subject_id WHERE r.subject_type = 'outfit' AND o.archived = 0 AND r.file_path != '' AND r.subject_id IN ({','.join('?' * len(part))})", tuple(part)):
            at = str(r['created_at'] or '')
            if r['subject_id'] not in newest or at > newest[r['subject_id']][0]:
                newest[r['subject_id']] = (at, r['file_path'])
    by_entry: dict[str, tuple[str, str]] = {}
    by_kind: dict[str, tuple[str, str]] = {}
    for outfit, entry, kind in links:
        shot = newest.get(outfit)
        if not shot:
            continue
        if entry and (entry not in by_entry or shot[0] > by_entry[entry][0]):
            by_entry[entry] = shot
        if kind and (kind not in by_kind or shot[0] > by_kind[kind][0]):
            by_kind[str(kind)] = shot
    return (by_entry, by_kind)

def view(conn: sqlite3.Connection, card: dict) -> dict | None:
    gid = card['category']
    library = genres.looks_library(gid)
    if library is None or not isinstance(library.get('picker'), dict):
        return None
    vocab = genres.pack(gid)
    axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}
    window = library.get('window', 24)
    whole, refs, kinds_used = casting_deal.library_use(conn, dict(card), window if isinstance(window, int) else 24)
    previews = _previews(conn, gid)
    used_entry, used_kind = _used_previews(conn, gid)
    her_kinds, her_colours = _her(conn, card)
    looks = genres.casting_looks(gid) or {}
    palettes: list[list[str]] = []
    for slot in looks.get('slots') or []:
        for pal in list(slot.get('palettes') or []) + [p for t in slot.get('themes') or [] for p in t.get('palettes') or []]:
            if isinstance(pal, list) and pal not in palettes:
                palettes.append(pal)
    entries = []
    for e in library.get('entries') or []:
        brief = ' '.join(f"{e.get('cloth', '')} {e.get('feet', '')}".split())
        entries.append({'id': e['id'], 'kind': e['kind'], 'rating': e.get('rating', ''), 'name': e.get('name') or e.get('style', ''), 'pattern': e.get('pattern', 'Solid') if axes.get('pattern') else '', 'pieces': e.get('pieces') or [], 'used': whole[e['id']] + refs[e['id']], 'preview': (used_entry.get(e['id']) or (None, None))[1] or previews.get(brief)})
    kind_previews = {k: v[1] for k, v in used_kind.items()}
    return {'kinds': list(library.get('kinds') or []), 'kind_used': dict(kinds_used), 'kind_previews': kind_previews, 'her_kinds': her_kinds, 'her_colors': her_colours, 'entries': entries, 'patterns': list((axes.get('pattern') or {}).get('options') or []), 'fabrics': list((axes.get('material') or {}).get('options') or []), 'swatches': dict(vocab.get('color_swatches') or {}), 'palettes': palettes, 'picker': library.get('picker') or {}, 'brief': bool(genres.prompt_body(gid, 'look_plan')), **({'layers': {'pieces': library['layers']['pieces'], 'kinds': list(library['layers']['kinds'])}} if isinstance(library.get('layers'), dict) else {})}

def check_pick(card: dict, pick: dict) -> tuple[dict | None, str]:
    gid = card['category']
    library = genres.looks_library(gid)
    if library is None or not isinstance(library.get('picker'), dict):
        return (None, 'This setting has no look picker.')
    if not isinstance(pick, dict):
        return (None, 'pick must be an object.')
    custom = ' '.join(str(pick.get('custom') or '').split())
    if custom:
        if len(custom) > CUSTOM_MAX:
            return (None, f'a custom look holds at most {CUSTOM_MAX} characters.')
        if pick.get('entry') or pick.get('palette'):
            return (None, 'a custom look names no library entry and no palette.')
        kind = pick.get('kind') or ''
        if kind and kind not in (library.get('kinds') or []):
            return (None, f"kind {kind!r} is not one of this setting's look kinds.")
        note = ' '.join(str(pick.get('note') or '').split())
        if len(note) > NOTE_MAX:
            return (None, f'the creative note holds at most {NOTE_MAX} characters.')
        layered = pick.get('layered')
        if layered is not None and (not isinstance(layered, bool) or not isinstance(library.get('layers'), dict)):
            return (None, 'this setting builds no look in layers.')
        return ({'kind': kind, 'custom': custom, 'palette': [], 'note': note, **({'layered': layered} if layered is not None else {})}, '')
    entries = {e['id']: e for e in library.get('entries') or []}
    kind, entry_id = (pick.get('kind'), pick.get('entry'))
    if kind not in (library.get('kinds') or []):
        return (None, f"kind {kind!r} is not one of this setting's look kinds.")
    if entry_id not in entries:
        return (None, f"entry {entry_id!r} is not in this setting's look library.")
    vocab = genres.pack(gid)
    axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}
    allowed = {k: set((axes.get(k) or {}).get('options') or []) for k in ('color', 'pattern', 'material')}
    palette = pick.get('palette')
    if not isinstance(palette, list) or not palette or len(palette) > 6:
        return (None, 'palette must list one to six pieces.')
    clean = []
    for piece in palette:
        if not isinstance(piece, dict) or not str(piece.get('garment') or '').strip():
            return (None, 'every palette piece needs a garment.')
        if piece.get('color') not in allowed['color']:
            return (None, f"colour {piece.get('color')!r} is not one of this setting's colours.")
        pattern = piece.get('pattern', 'Solid') if allowed['pattern'] else ''
        if allowed['pattern'] and pattern not in allowed['pattern']:
            return (None, f"pattern {piece.get('pattern')!r} is not one of this setting's patterns.")
        if not allowed['pattern'] and piece.get('pattern', 'Solid') not in ('', 'Solid'):
            return (None, 'this setting has no patterns.')
        if piece.get('fabric') and piece['fabric'] not in allowed['material']:
            return (None, f"fabric {piece.get('fabric')!r} is not one of this setting's materials.")
        clean.append({'garment': ' '.join(str(piece['garment']).split())[:60], 'color': piece['color'], 'pattern': pattern, 'fabric': piece.get('fabric') or ''})
    note = ' '.join(str(pick.get('note') or '').split())
    if len(note) > NOTE_MAX:
        return (None, f'the creative note holds at most {NOTE_MAX} characters.')
    layered = pick.get('layered')
    if layered is not None and (not isinstance(layered, bool) or not isinstance(library.get('layers'), dict)):
        return (None, 'this setting builds no look in layers.')
    return ({'kind': kind, 'entry': entry_id, 'palette': clean, 'note': note, **({'layered': layered} if layered is not None else {})}, '')

def layers_context(library: dict | None, kind: str, asked: object=None) -> dict:
    layers = (library or {}).get('layers')
    if not isinstance(layers, dict):
        return {}
    wanted = asked if isinstance(asked, bool) else kind in (layers.get('kinds') or [])
    return {'layer_pieces': layers['pieces']} if wanted else {}

def library_fabrics(library: dict) -> list[str]:
    count: dict[str, int] = {}
    for e in library.get('entries') or []:
        for piece in e.get('pieces') or []:
            fabric = piece.get('fabric') if isinstance(piece, dict) else None
            if fabric:
                count[str(fabric)] = count.get(str(fabric), 0) + 1
    return sorted(count, key=lambda f: (-count[f], f))

def plan_context(card: dict, brief: str) -> tuple[dict | None, str]:
    gid = card['category']
    library = genres.looks_library(gid)
    if library is None or not isinstance(library.get('picker'), dict) or (not genres.prompt_body(gid, 'look_plan')):
        return (None, 'This setting reads no wardrobe brief.')
    brief = ' '.join(str(brief or '').split())
    if not brief:
        return (None, 'Write a brief first.')
    if len(brief) > BRIEF_MAX:
        return (None, f'the brief holds at most {BRIEF_MAX} characters.')
    vocab = genres.pack(gid)
    axes = {genres.axis_column(a): a for a in vocab.get('outfit_axes') or [] if isinstance(a, dict)}
    groups = {str(g['name']): list(g.get('fabrics') or []) for g in library['picker'].get('fabric_groups') or [] if isinstance(g, dict) and g.get('name')}
    return ({'genre': gid, 'brief': brief, 'kinds': list(library.get('kinds') or []), 'fabrics': library_fabrics(library), **({'fabric_groups': groups} if groups else {}), 'colours': list((axes.get('color') or {}).get('options') or []), 'max': WARDROBE_MAX}, '')

def check_plan(context: dict, answer: object) -> dict | None:
    if not isinstance(answer, dict) or not isinstance(answer.get('looks'), dict):
        return None
    asked = answer.get('leave_out') if isinstance(answer.get('leave_out'), list) else []
    out = [f for f in context['fabrics'] if f in asked]
    for name, fabrics in (context.get('fabric_groups') or {}).items():
        if name in asked:
            out += [f for f in fabrics if f not in out]
    said = answer.get('total')
    said = said if type(said) is int and said > 0 else 0
    left = WARDROBE_MAX
    custom: list[dict] = []
    for item in answer.get('custom') if isinstance(answer.get('custom'), list) else []:
        text = ' '.join(item.get('look').split())[:CUSTOM_MAX] if isinstance(item, dict) and isinstance(item.get('look'), str) else ''
        if not text or left < 1 or len(custom) >= CUSTOM_LOOKS_MAX:
            continue
        if any((f.lower() in text.lower() for f in out)):
            continue
        custom.append({'look': text, 'kind': item.get('kind') if item.get('kind') in context['kinds'] else '', 'layered': item.get('layered') is True})
        left -= 1
    left = max(0, min(WARDROBE_MAX, said or max(DEFAULT_LOOKS, len(custom))) - len(custom))
    looks: dict[str, int] = {}
    for kind in context['kinds']:
        n = answer['looks'].get(kind)
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            continue
        n = min(n, left)
        if n:
            looks[kind] = n
            left -= n
    if not looks and (not custom):
        return None
    tone = answer.get('tone') if answer.get('tone') in TONES else 'library'
    share = answer.get('share') if answer.get('share') in SHARES else 'half'
    named = answer.get('colours') if isinstance(answer.get('colours'), list) else []
    colours = [c for c in context['colours'] if c in named]

    def line(value: object) -> str:
        return ' '.join(value.split())[:LINE_MAX] if isinstance(value, str) else ''
    return {'looks': looks, 'custom': custom, 'tone': tone, 'share': share, 'leave_out': out, 'colours': colours, 'layered': answer.get('layered') is True, 'styling': line(answer.get('styling')), 'footwear': line(answer.get('footwear')), 'accessories': line(answer.get('accessories'))}
