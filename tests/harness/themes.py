""""""
from __future__ import annotations

import json
import shutil
from pathlib import Path

RPG = Path(__file__).resolve().parents[2] / 'packages' / 'rpg'

def _write(path: Path, value) -> None:
    from installer import themes
    path.write_bytes(themes.canonical(value))

def clone_rpg(dest: Path, gid: str, *, edit_genre=None, edit_recipes=None) -> dict[str, str]:
    """"""
    shutil.copytree(RPG, dest)
    genre = json.loads((dest / 'genre.json').read_text(encoding='utf-8'))
    data = json.loads((dest / 'recipes.json').read_text(encoding='utf-8'))
    names = {row['id']: f"{gid}-{row['id']}" for row in data['recipes']}
    data['recipes'] = [{**row, 'id': names[row['id']]} for row in data['recipes']]
    data['catalog_shortlist'] = [names[rid] for rid in data.get('catalog_shortlist', [])]
    for key in ('wide_recipe', 'thumb_recipe'):
        data[key] = {names[a]: names[b] for a, b in (data.get(key) or {}).items()}
    genre['id'] = gid
    render = genre['render']
    render['recipes'] = [names[rid] for rid in render['recipes']]
    render['default_recipe_by_kind'] = {k: names[v] for k, v in render['default_recipe_by_kind'].items()}
    if isinstance(render.get('reference_prompts'), dict):
        render['reference_prompts'] = {names.get(k, k): v for k, v in render['reference_prompts'].items()}
    if edit_genre:
        edit_genre(genre)
    if edit_recipes:
        edit_recipes(data)
    install = json.loads((dest / 'install.json').read_text(encoding='utf-8'))
    install['module'] = gid
    _write(dest / 'genre.json', genre)
    _write(dest / 'recipes.json', data)
    _write(dest / 'install.json', install)
    return names
