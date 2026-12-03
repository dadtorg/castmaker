""""""
from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Any

from engine.rendering import get_recipe
from engine.rendering.recipes import RECIPE_NAMESPACE_SEP

@functools.lru_cache(maxsize=16)
def _recipe_bank_revision(path: str, mtime_ns: int, size: int) -> list[dict[str, Any]]:
    """"""
    from engine.rendering.recipes import load_recipes
    return load_recipes(path)

def _recipe_for_ticket(recipe_id: str) -> dict[str, Any]:
    """"""
    if RECIPE_NAMESPACE_SEP not in str(recipe_id or ''):
        from engine.rendering.recipes import bank_paths
        rows: list[dict[str, Any]] = []
        for bank in bank_paths():
            stamp = bank.stat()
            rows.extend(_recipe_bank_revision(str(bank), stamp.st_mtime_ns, stamp.st_size))
        return json.loads(json.dumps(get_recipe(rows, recipe_id)))
    from engine.core import genres
    gid, _local = genres.split_recipe_id(recipe_id)
    found = genres.recipe_defs(gid).get(recipe_id)
    if found is None:
        raise RuntimeError(
            f'recipe {recipe_id!r} is namespaced to theme {gid!r}, and that theme defines no '
            'such recipe (or will not load). Refusing to render: another recipe would put a '
            'different picture on record under this id.')
    return found
