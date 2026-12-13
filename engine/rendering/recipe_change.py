from __future__ import annotations
import copy
import math
import re
from typing import Any
from .config import PipelineError
MINTED_PREFIX = 'mint-'
CHANGE_KEYS = ('steps', 'cfg', 'sampler', 'scheduler', 'model', 'loras')
STEPS_RANGE = (1, 150)
CFG_RANGE = (0.0, 30.0)
WEIGHT_RANGE = (-4.0, 4.0)
_MAX_NAME = 200
_MAX_LORAS = 24
_SAMPLER_NAME = re.compile('^[a-z0-9][a-z0-9_.-]{0,47}$')

class ChangeRefused(PipelineError, ValueError):
    pass

def _sampler_name(value: Any, what: str) -> str:
    name = str(value or '').strip()
    if not _SAMPLER_NAME.match(name):
        raise ChangeRefused(f'{what} {name!r} is not a sampler name')
    return name

def _file_name(value: Any, what: str) -> str:
    name = str(value or '').strip()
    if not name:
        raise ChangeRefused(f'{what} has no file name')
    if len(name) > _MAX_NAME:
        raise ChangeRefused(f'{what} {name[:40]!r}… is longer than {_MAX_NAME} characters')
    parts = name.replace('\\', '/').split('/')
    if name.startswith(('/', '\\')) or ':' in name or '..' in parts:
        raise ChangeRefused(f'{what} {name!r} is not a file in a models folder')
    return name

def _number(value: Any, what: str, low: float, high: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ChangeRefused(f'{what} must be a number, not {value!r}') from None
    if not math.isfinite(number) or not low <= number <= high:
        raise ChangeRefused(f'{what} must be between {low:g} and {high:g}, not {value!r}')
    return number

def normalise(change: Any) -> dict[str, Any]:
    if change is None:
        return {}
    if not isinstance(change, dict):
        raise ChangeRefused('a recipe change is an object')
    unknown = sorted(set(change) - set(CHANGE_KEYS))
    if unknown:
        raise ChangeRefused(f"a recipe change takes {', '.join(CHANGE_KEYS)}; it does not take {', '.join(unknown)}")
    out: dict[str, Any] = {}
    if change.get('steps') is not None:
        steps = _number(change['steps'], 'steps', *STEPS_RANGE)
        if steps != int(steps):
            raise ChangeRefused(f"steps must be a whole number, not {change['steps']!r}")
        out['steps'] = int(steps)
    if change.get('cfg') is not None:
        out['cfg'] = round(_number(change['cfg'], 'CFG', *CFG_RANGE), 4)
    for key, what in (('sampler', 'the sampler'), ('scheduler', 'the scheduler')):
        if change.get(key) is not None and str(change[key]).strip():
            out[key] = _sampler_name(change[key], what)
    if change.get('model') is not None and str(change['model']).strip():
        out['model'] = _file_name(change['model'], 'the model')
    loras = change.get('loras')
    if loras is not None:
        if not isinstance(loras, dict) or set(loras) - {'remove', 'set'}:
            raise ChangeRefused('loras is an object with `remove` and `set`')
        set_lines: dict[str, float] = {}
        for line in loras.get('set') or []:
            if not isinstance(line, (list, tuple)) or len(line) != 2:
                raise ChangeRefused('each LoRA line is [file, weight]')
            name = _file_name(line[0], 'a LoRA')
            set_lines.pop(name, None)
            set_lines[name] = round(_number(line[1], f'the weight of {name}', *WEIGHT_RANGE), 4)
        removed = {_file_name(name, 'a LoRA') for name in loras.get('remove') or []}
        both = sorted(removed & set(set_lines))
        if both:
            raise ChangeRefused(f"{', '.join(both)} cannot be both removed and set")
        if len(set_lines) > _MAX_LORAS:
            raise ChangeRefused(f'a change sets at most {_MAX_LORAS} LoRAs')
        part: dict[str, Any] = {}
        if removed:
            part['remove'] = sorted(removed)
        if set_lines:
            part['set'] = [[name, weight] for name, weight in set_lines.items()]
        if part:
            out['loras'] = part
    return out

def is_empty(change: Any) -> bool:
    return not normalise(change)

def apply(recipe: Any, change: Any) -> dict[str, Any]:
    if not isinstance(recipe, dict):
        raise ChangeRefused('a recipe change applies to a recipe')
    canonical = normalise(change)
    engine = str(recipe.get('engine') or 'ksampler').lower()
    if engine != 'ksampler' and ('sampler' in canonical or 'scheduler' in canonical):
        raise ChangeRefused(f"this stack's engine ({engine}) sets its sampler per pass, so a sampler or scheduler change would not reach the graph")
    out = copy.deepcopy(recipe)
    for key in ('steps', 'cfg', 'sampler', 'scheduler', 'model'):
        if key in canonical:
            out[key] = canonical[key]
    part = canonical.get('loras')
    if part:
        removed = set(part.get('remove') or [])
        wanted = {name: weight for name, weight in part.get('set') or []}
        stack: list[list[Any]] = []
        seen: set[str] = set()
        for line in out.get('loras') or []:
            name, weight = (line[0], line[1])
            if name in removed:
                continue
            if name in wanted:
                weight = wanted[name]
            stack.append([name, weight])
            seen.add(name)
        for name, weight in part.get('set') or []:
            if name not in seen:
                stack.append([name, weight])
        out['loras'] = stack
    return out

def merge(first: Any, second: Any) -> dict[str, Any]:
    a, b = (normalise(first), normalise(second))
    out: dict[str, Any] = {k: v for k, v in a.items() if k != 'loras'}
    out.update({k: v for k, v in b.items() if k != 'loras'})
    a_part, b_part = (a.get('loras') or {}, b.get('loras') or {})
    b_set = {name: weight for name, weight in b_part.get('set') or []}
    b_removed = set(b_part.get('remove') or [])
    lines: dict[str, float] = {}
    for name, weight in a_part.get('set') or []:
        if name not in b_removed:
            lines[name] = weight
    for name, weight in b_set.items():
        lines.pop(name, None)
        lines[name] = weight
    removed = (set(a_part.get('remove') or []) | b_removed) - set(b_set)
    loras: dict[str, Any] = {}
    if removed:
        loras['remove'] = sorted(removed)
    if lines:
        loras['set'] = [[name, weight] for name, weight in lines.items()]
    if loras:
        out['loras'] = loras
    return normalise(out)

def added_files(change: Any) -> dict[str, list[str]]:
    canonical = normalise(change)
    return {'loras': [name for name, _ in (canonical.get('loras') or {}).get('set') or []], 'models': [canonical['model']] if 'model' in canonical else []}

def is_minted_id(recipe_id: Any) -> bool:
    return str(recipe_id or '').startswith(MINTED_PREFIX)
