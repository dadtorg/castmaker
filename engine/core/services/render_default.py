from __future__ import annotations
import sqlite3
from .. import genres
from . import app_settings
_KEY = 'render.default_recipe.{gid}'

def _key(gid: str) -> str:
    return _KEY.format(gid=gid)

def choices(gid: str, conn: sqlite3.Connection | None=None) -> list[str]:
    try:
        render = genres.pack(gid)
    except genres.GenreError:
        return []
    out = [str(r).strip() for r in render.get('recipes') or [] if str(r).strip()]
    if conn is not None:
        from . import minted_recipes
        out += minted_recipes.offered_ids(conn, gid)
    return out

def _offered(gid: str, recipe_id: str, conn: sqlite3.Connection | None) -> bool:
    from . import minted_recipes
    if minted_recipes.is_minted(recipe_id):
        return conn is not None and minted_recipes.owned_by(conn, gid, recipe_id)
    return recipe_id in choices(gid)

def uniform(gid: str) -> bool:
    found = {genres.default_recipe(gid, kind) for kind in genres.RECIPE_KINDS}
    return len(found) == 1 and '' not in found

def chosen(conn: sqlite3.Connection, gid: str) -> str:
    if not gid:
        return ''
    value = app_settings.get(conn, _key(gid), '').strip()
    if not value or not uniform(gid) or (not _offered(gid, value, conn)):
        return ''
    return value

def default_recipe(conn: sqlite3.Connection | None, gid: str, kind: str) -> str:
    if conn is not None:
        picked = chosen(conn, gid)
        if picked:
            return picked
    return genres.default_recipe(gid, kind)

def set_choice(conn: sqlite3.Connection, gid: str, recipe_id: str) -> None:
    if gid not in genres.ids():
        raise ValueError(f'Unknown setting {gid!r}.')
    rid = (recipe_id or '').strip()
    if not rid:
        app_settings.clear(conn, _key(gid))
        return
    if not uniform(gid):
        raise ValueError(f'The {gid!r} setting renders portraits, wardrobe and scenes on different recipes, so it has no single default to replace.')
    if not _offered(gid, rid, conn):
        raise ValueError(f"Recipe {rid!r} is not in the {gid!r} picker: {', '.join(choices(gid)) or 'none'}.")
    app_settings.set(conn, _key(gid), rid)

def listing(conn: sqlite3.Connection) -> list[dict]:
    from . import minted_recipes
    out = []
    for gid in genres.ids():
        offered = choices(gid, conn)
        if len(offered) < 2 or not uniform(gid):
            continue
        out.append({'genre': gid, 'pack_default': genres.default_recipe(gid, 'scene'), 'chosen': chosen(conn, gid), 'choices': offered, 'labels': {r['id']: r['label'] for r in minted_recipes.offered(conn, gid)}})
    return out
