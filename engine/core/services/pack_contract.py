from __future__ import annotations
import re
REQUIRED_KEYS: dict[str, tuple[str, ...]] = {'card_styling': ('wardrobe', 'setting'), 'card_prompt': ('prompt',), 'outfit_prompt': ('prompt',), 'card_looks': ('looks', 'brief'), 'image_prompt': ('prompt',), 'image_revise': ('prompt',), 'scene_direction': ('direction', 'title', 'progression'), 'scene_beats': ('beats',), 'set_plan': ('beats', 'shots'), 'location_description': ('description',), 'outfit_key_art': ('kit', 'stare', 'mouth', 'element', 'palette', 'atmosphere', 'world'), 'key_art_frame': ('shot', 'light_source', 'light_trace')}

def actions_that_can_render(gid: str, config: dict | None=None) -> tuple[str, ...]:
    from .. import genres
    from . import render_actions
    if config is not None:
        render = config.get('render', {})
    else:
        try:
            render = genres.pack(gid)
        except genres.GenreError:
            return ()
    recipes = [*(render.get('recipes') or []), *(render.get('unlisted_recipes') or []), *(render.get('default_recipe_by_kind') or {}).values()]
    ids = [str(r.get('id') if isinstance(r, dict) else r) for r in recipes]
    return tuple(sorted((action for action in render_actions.ACTIONS if any((rid.endswith(f'-{action}') or _routes(rid, action) for rid in ids)))))

def _routes(rid: str, action: str) -> bool:
    try:
        from engine.rendering.recipes import resolve_recipe
    except ImportError:
        return False
    try:
        return resolve_recipe(rid, 2, 3, **{action: True}) != resolve_recipe(rid, 2, 3)
    except TypeError:
        return False

def sentinels_for(gid: str, config: dict | None=None) -> dict[str, tuple[str, ...]]:
    from . import prompt_rules
    zero_emit = tuple((k for k, v in prompt_rules.PATTERN_PROSE.items() if v == ''))
    bare = ('Barefoot', 'Bare legs')
    actions = actions_that_can_render(gid, config)
    if config is not None:
        copies = (config.get('form') or {}).get('plate_copies_garments') is True
    else:
        from .. import genres
        copies = genres.plate_copies_garments(gid)
    plate = {'outfit_prompt': ('fixed_garments',)} if copies else {}
    return {**plate, 'outfit_fields': zero_emit + bare, 'image_prompt': actions, 'image_revise': actions}

def validate_bodies(config: dict) -> None:
    from ..pack_contracts import PackContractError
    from . import soul
    sentinels = sentinels_for(config['id'], config)
    for kind, body in config.get('prompts', {}).items():
        required = soul.SLOTS if kind == 'card_person' else REQUIRED_KEYS.get(kind, ())
        missing = [key for key in (*required, *sentinels.get(kind, ())) if re.search(f'\\b{re.escape(key)}\\b', body) is None]
        if missing:
            raise PackContractError('invalid_prompt_contract', f'prompts.{kind}', f'does not declare parser fields/sentinel values {missing}')
