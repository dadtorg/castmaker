from __future__ import annotations
import json
import time
import pathlib
from engine import runtime
LOCALES_DIR = runtime().packages_dir / 'locales'
BASE = 'en'
LOCALISED_IDENTITY = ('label', 'noun', 'noun_plural', 'wall_title', 'page_label', 'wardrobe_label', 'outfit_noun', 'scene_word', 'age_label', 'look_label')
LOCALISED_FIELD = ('label', 'placeholder')
_CORE: dict[str, dict[str, str]] = {}
_GENRE: dict[str, dict[str, dict[str, str]]] = {}
_STAMP: float | None = None
_CHECKED = 0.0

def _disk_stamp() -> float:
    files = list(LOCALES_DIR.glob('*.json'))
    from . import genres as _genres
    for location in [_genres.GENRES_DIR, *runtime().additional_packages_dirs]:
        for child in _genres.installed_dirs(location):
            files += list((child / 'locale').glob('*.json'))
    return max((f.stat().st_mtime for f in files), default=0.0)

def load(core_dir: pathlib.Path | None=None, genres_dir: pathlib.Path | None=None) -> tuple[int, int]:
    global _STAMP
    root = core_dir or LOCALES_DIR
    _STAMP = _disk_stamp() if core_dir is None and genres_dir is None else None
    _CORE.clear()
    for path in sorted(root.glob('*.json')):
        _CORE[path.stem] = json.loads(path.read_text(encoding='utf-8'))
    _GENRE.clear()
    from . import genres as _genres
    gdir = genres_dir or _genres.GENRES_DIR
    roots = [gdir] + ([] if genres_dir is not None else list(runtime().additional_packages_dirs))
    for child in [child for location in roots for child in _genres.installed_dirs(location)]:
        if _genres.is_disabled(child):
            continue
        locale_dir = child / 'locale'
        if not locale_dir.is_dir():
            continue
        _GENRE[child.name] = {path.stem: json.loads(path.read_text(encoding='utf-8')) for path in sorted(locale_dir.glob('*.json'))}
    return (len(_CORE), len(_GENRE))

def _ensure() -> None:
    global _CHECKED
    if not _CORE:
        load()
        return
    if _STAMP is None:
        return
    now = time.monotonic()
    if now - _CHECKED < 1.0:
        return
    _CHECKED = now
    if _disk_stamp() != _STAMP:
        load()

def available() -> list[dict[str, str]]:
    _ensure()
    out = []
    for code in sorted(_CORE, key=lambda c: (c != BASE, c)):
        table = _CORE[code]
        out.append({'code': code, 'name': table.get('_meta.name', code), 'dir': table.get('_meta.dir', 'ltr')})
    return out

def direction(locale: str) -> str:
    _ensure()
    for candidate in _chain(locale):
        table = _CORE.get(candidate)
        if table and '_meta.dir' in table:
            return table['_meta.dir']
    return 'ltr'

def _chain(locale: str) -> list[str]:
    locale = (locale or BASE).strip()
    out = [locale]
    if '-' in locale:
        out.append(locale.split('-', 1)[0])
    if BASE not in out:
        out.append(BASE)
    return out

def resolve(key: str, locale: str=BASE, genre: str | None=None) -> str:
    _ensure()
    tables = _GENRE.get(genre or '', {})
    for candidate in _chain(locale):
        if candidate in tables and key in tables[candidate]:
            return tables[candidate][key]
        if candidate in _CORE and key in _CORE[candidate]:
            return _CORE[candidate][key]
    return key

def strings(locale: str=BASE) -> dict[str, str]:
    _ensure()
    base = _CORE.get(BASE, {})
    out = {key: resolve(key, locale) for key in base}
    for candidate in reversed(_chain(locale)):
        out.update(_CORE.get(candidate, {}))
    return out

def untranslated(locale: str) -> list[str]:
    _ensure()
    if locale == BASE:
        return []
    misses = []
    for key in _CORE.get(BASE, {}):
        if not any((key in _CORE.get(c, {}) for c in _chain(locale)[:-1])):
            misses.append(key)
    return sorted(misses)

def localise_pack(pack: dict, genre: str, locale: str=BASE) -> dict:
    out = dict(pack)
    for field in LOCALISED_IDENTITY:
        if field in out:
            out[field] = resolve(out[field], locale, genre)
    for axis_group in ('axes', 'outfit_axes'):
        axes = []
        for axis in out.get(axis_group, []):
            axis = dict(axis)
            axis['label'] = resolve(axis['label'], locale, genre)
            if axis.get('groups'):
                axis['groups'] = [{**g, 'label': resolve(g['label'], locale, genre)} for g in axis['groups']]
            axes.append(axis)
        if axes:
            out[axis_group] = axes
    out['detail_fields'] = [{**f, **{k: resolve(f[k], locale, genre) for k in LOCALISED_FIELD if f.get(k)}} for f in out.get('detail_fields', [])]
    casting = out.get('casting')
    looks = casting.get('looks') if isinstance(casting, dict) else None
    if isinstance(looks, dict) and looks.get('note'):
        out['casting'] = {**casting, 'looks': {**looks, 'note': resolve(looks['note'], locale, genre)}}
    casting = out.get('casting')
    looks = casting.get('looks') if isinstance(casting, dict) else None
    if isinstance(looks, dict) and isinstance(looks.get('bundles'), list):
        out['casting'] = {**casting, 'looks': {**looks, 'bundles': [{**b, 'label': resolve(b['label'], locale, genre)} if isinstance(b, dict) and b.get('label') else b for b in looks['bundles']]}}
    casting = out.get('casting')
    if isinstance(casting, dict):
        accents = casting.get('accents')
        if isinstance(accents, dict) and any((isinstance(i, dict) and i.get('pill') for i in accents.get('items') or [])):
            casting = {**casting, 'accents': {**accents, 'items': [{**i, 'pill': resolve(i['pill'], locale, genre)} if isinstance(i, dict) and i.get('pill') else i for i in accents.get('items') or []]}}
        marks = casting.get('marks')
        if isinstance(marks, list) and any((isinstance(m, dict) and m.get('pill') for m in marks)):
            casting = {**casting, 'marks': [{**m, 'pill': resolve(m['pill'], locale, genre)} if isinstance(m, dict) and m.get('pill') else m for m in marks]}
        looks = casting.get('looks')
        slots = looks.get('slots') if isinstance(looks, dict) else None
        if isinstance(slots, list) and any((isinstance(sl, dict) and (sl.get('label') or any((isinstance(t, dict) and t.get('group') for t in sl.get('themes') or []))) for sl in slots)):

            def _theme(t: dict) -> dict:
                t = dict(t)
                if t.get('group'):
                    t['group_label'] = resolve(t['group'], locale, genre)
                if t.get('label'):
                    t['title'] = resolve(t['label'], locale, genre)
                return t

            def _slot(sl: dict) -> dict:
                sl = dict(sl)
                if sl.get('label'):
                    sl['label'] = resolve(sl['label'], locale, genre)
                if isinstance(sl.get('themes'), list):
                    sl['themes'] = [_theme(t) if isinstance(t, dict) else t for t in sl['themes']]
                return sl
            casting = {**casting, 'looks': {**looks, 'slots': [_slot(sl) if isinstance(sl, dict) else sl for sl in slots]}}
        looks = casting.get('looks')
        designer = looks.get('designer') if isinstance(looks, dict) else None
        if isinstance(designer, dict) and designer.get('dress_label'):
            casting = {**casting, 'looks': {**looks, 'designer': {**designer, 'dress_label_text': resolve(designer['dress_label'], locale, genre)}}}
        out['casting'] = casting
    return out
