from __future__ import annotations
import json
import urllib.error
import urllib.request
from typing import Any
from .config import PipelineError, http_headers, resolve_comfy_token, resolve_comfy_url
from .graph import build_workflow
from .transport import open_request
_OBJECT_INFO_TIMEOUT = 60
SMOKE_PROMPT = 'abstract smooth color gradient, soft noise, no text, no logos'

def validate_recipe(recipe: dict[str, Any], url: str | None=None, prompt: str=SMOKE_PROMPT, token: str | None=None) -> list[str]:
    target = resolve_comfy_url(url)
    return validate_workflow(build_workflow(prompt, recipe=recipe), target, token)

def fetch_object_info(url: str, token: str | None=None) -> dict[str, Any]:
    base = url.rstrip('/')
    request = urllib.request.Request(base + '/object_info', headers=http_headers(resolve_comfy_token(token)))
    try:
        with open_request(request, timeout=_OBJECT_INFO_TIMEOUT) as resp:
            info = json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        from .client import _status_failure
        raise _status_failure('Renderer inventory', exc.code) from None
    except (urllib.error.URLError, OSError) as exc:
        raise PipelineError('Renderer inventory could not connect. Reconnect ComfyUI in setup, then retry.') from None
    except json.JSONDecodeError as exc:
        raise PipelineError('Renderer inventory returned an invalid JSON response. Reconnect ComfyUI in setup.') from None
    if not isinstance(info, dict):
        raise PipelineError('Renderer inventory must be a JSON object. Reconnect ComfyUI in setup.')
    return info

def validate_workflow(workflow: dict[str, Any], url: str, token: str | None=None) -> list[str]:
    return workflow_problems(workflow, fetch_object_info(url, token))

def workflow_problems(workflow: dict[str, Any], info: dict[str, Any], skip_options: frozenset[tuple[str, str]]=frozenset()) -> list[str]:
    problems: list[str] = []
    for nid, node in sorted(workflow.items(), key=_node_order):
        cls = node.get('class_type')
        if cls not in info:
            problems.append(f"node {nid}: class '{cls}' not installed on the server")
            continue
        spec = (info[cls] or {}).get('input') or {}
        required = spec.get('required') or {}
        optional = spec.get('optional') or {}
        given = node.get('inputs') or {}
        for key in required:
            if key not in given:
                problems.append(f"node {nid} ({cls}): missing required input '{key}'")
        for key, value in given.items():
            if key not in required and key not in optional:
                problems.append(f"node {nid} ({cls}): unknown input '{key}'")
                continue
            if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int):
                if str(value[0]) not in workflow:
                    problems.append(f"node {nid} ({cls}): input '{key}' links to missing node {value[0]}")
                continue
            declaration = required.get(key) or optional.get(key)
            allowed = None if (cls, key) in skip_options else _allowed_values(declaration)
            if allowed is not None:
                if value not in allowed:
                    shown = ', '.join(map(str, allowed[:6])) + ('...' if len(allowed) > 6 else '')
                    problems.append(f"node {nid} ({cls}): '{key}' = {value!r} is not one of [{shown}]")
                continue
            low, high = _numeric_bounds(declaration)
            if low is None and high is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            if low is not None and value < low or (high is not None and value > high):
                problems.append(f"node {nid} ({cls}): '{key}' = {value!r} is outside the server's declared range [{low}, {high}]")
    return problems

def _node_order(item: tuple[str, Any]) -> tuple[int, int, str]:
    nid = str(item[0])
    return (0, int(nid), '') if nid.isdigit() else (1, 0, nid)

def _numeric_bounds(declaration: Any) -> tuple[float | None, float | None]:
    if not isinstance(declaration, (list, tuple)) or len(declaration) < 2:
        return (None, None)
    if declaration[0] not in ('INT', 'FLOAT'):
        return (None, None)
    spec = declaration[1]
    if not isinstance(spec, dict):
        return (None, None)

    def number(key: str) -> float | None:
        raw = spec.get(key)
        return float(raw) if isinstance(raw, (int, float)) and (not isinstance(raw, bool)) else None
    return (number('min'), number('max'))

def _allowed_values(declaration: Any) -> list[Any] | None:
    if not isinstance(declaration, (list, tuple)) or not declaration:
        return None
    decl = declaration[0]
    if isinstance(decl, list):
        return decl
    if decl == 'COMBO':
        extra = declaration[1] if len(declaration) > 1 else None
        options = extra.get('options') if isinstance(extra, dict) else None
        return options if isinstance(options, list) else None
    return None
