from __future__ import annotations
import asyncio
import os
import struct
import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any
from .base import RenderResult
ENV_TIMEOUT = 'CASTDEN_COMFY_TIMEOUT'
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'

class ComfyRenderUnreachable(RuntimeError):
    pass
SIZE_BY_ASPECT: dict[str, tuple[int, int]] = {'9:16': (1184, 2112), '16:9': (2112, 1184), '3:4': (1360, 1808), '4:5': (1408, 1760), '1:1': (1568, 1568), '21:9': (2400, 1024), '3:2': (1920, 1280)}
DEFAULT_ASPECT = '3:4'
_PIXEL_BUDGET = 1360 * 1808
_SIZE_STEP = 16
_MIN_EDGE = 512

def _load_pipeline():
    from engine import rendering
    return rendering

def size_for_aspect(aspect_ratio: str | None) -> tuple[int, int]:
    key = (aspect_ratio or '').strip() or DEFAULT_ASPECT
    known = SIZE_BY_ASPECT.get(key)
    if known:
        return known
    try:
        w_ratio, h_ratio = (float(part) for part in key.split(':', 1))
        if w_ratio <= 0 or h_ratio <= 0:
            raise ValueError(key)
    except (ValueError, TypeError):
        return SIZE_BY_ASPECT[DEFAULT_ASPECT]
    ratio = w_ratio / h_ratio
    width = (_PIXEL_BUDGET * ratio) ** 0.5
    height = width / ratio
    return (_round_edge(width), _round_edge(height))

def _round_edge(value: float) -> int:
    return max(_MIN_EDGE, int(round(value / _SIZE_STEP)) * _SIZE_STEP)

def png_size(image_bytes: bytes) -> tuple[int, int] | None:
    if len(image_bytes) < 24 or not image_bytes.startswith(PNG_SIGNATURE):
        return None
    if image_bytes[12:16] != b'IHDR':
        return None
    width, height = struct.unpack('>II', image_bytes[16:24])
    if width <= 0 or height <= 0:
        return None
    return (int(width), int(height))

def _timeout() -> int | None:
    raw = (os.environ.get(ENV_TIMEOUT) or '').strip()
    if not raw:
        return None
    try:
        seconds = int(raw)
    except ValueError as exc:
        raise RuntimeError(f'{ENV_TIMEOUT} must be an integer.') from None
    if seconds <= 0:
        raise RuntimeError(f'{ENV_TIMEOUT} must be positive, got {seconds}')
    return seconds

class ComfyRenderer:
    name = 'comfy'
    uploads_references = True

    def __init__(self, url: str | None=None, token: str | None=None):
        self.pipeline = _load_pipeline()
        from engine import runtime
        self.url = (url or '').strip().rstrip('/') if runtime().comfy_endpoint else self.pipeline.resolve_comfy_url(url)
        self.token = self.pipeline.resolve_comfy_token(token)
        self.default_recipe_id = self.pipeline.resolve_recipe_id()
        if not self._known_comfy_id(self.default_recipe_id):
            raise RuntimeError(f'Unknown default Comfy recipe {self.default_recipe_id!r}')
        self.timeout = _timeout()

    def _known_comfy_id(self, recipe_id: str) -> bool:
        try:
            if '/' in recipe_id:
                from .. import genres
                return recipe_id in genres.recipe_defs(genres.split_recipe_id(recipe_id)[0])
            self.pipeline.get_recipe(None, recipe_id)
            return True
        except Exception:
            return False

    def recipe_id_for(self, recipe: dict[str, Any] | None) -> str:
        payload = recipe or {}
        explicit = str(payload.get('comfy_recipe_id') or '').strip()
        if explicit:
            return explicit
        shared = str(payload.get('recipe_id') or '').strip()
        if shared and self._known_comfy_id(shared):
            return shared
        return self.default_recipe_id

    def _live_url(self) -> str:
        from ..config import comfy_endpoint
        url, token = comfy_endpoint()
        self.token = token or None
        return self.pipeline.resolve_comfy_url(url or self.url)

    def prepare_request(self, prompt: str, negative: str, recipe: dict, seed: int) -> dict:
        from ..services.render_specs import seal_request
        recipe_id = self.recipe_id_for(recipe)
        width, height = size_for_aspect((recipe or {}).get('aspect_ratio'))
        actions = (recipe or {}).get('_declared_actions') or []
        if actions:
            from engine.rendering.recipes import resolve_recipe
            recipe_id = resolve_recipe(recipe_id, width, height, thumb='thumb' in actions)
        else:
            recipe_id = self.pipeline.wide_recipe(recipe_id, width, height)
        if '/' in recipe_id:
            from .. import genres
            comfy_recipe = genres.recipe_defs(genres.split_recipe_id(recipe_id)[0]).get(recipe_id)
            if comfy_recipe is None:
                raise ValueError(f'Unknown package recipe {recipe_id!r}')
        else:
            comfy_recipe = self.pipeline.get_recipe(None, recipe_id)
        from engine.rendering.recipes import reference_source
        if reference_source(comfy_recipe):
            from ..services.render_specs import refuse_reference_recipe
            refuse_reference_recipe(recipe_id)
        workflow = self.pipeline.build_workflow(prompt=prompt, negative=negative or '', recipe=comfy_recipe, seed=seed, width=width, height=height)
        from ..services.render_specs import fingerprint as digest
        return seal_request({'schema_version': 1, 'provider': 'comfy', 'prompt': prompt, 'negative': negative or '', 'seed': seed, 'recipe_id': recipe_id, 'width': width, 'height': height, 'resolved_recipe': comfy_recipe, 'composed_prompt': self.pipeline.compose_prompt(comfy_recipe, prompt), 'workflow': workflow, 'workflow_sha256': digest(workflow), 'graph_contract': getattr(self.pipeline, '__version__', None)})

    async def render(self, prompt: str, negative: str, recipe: dict, seed: int) -> RenderResult:
        from ..services.render_specs import validate_request
        request = (recipe or {}).get('_render_spec')
        request = validate_request(request, 'comfy') if request else self.prepare_request(prompt, negative, recipe, seed)
        prompt, negative, seed = (request['prompt'], request['negative'], request['seed'])
        recipe_id = request['recipe_id']
        width, height = (request['width'], request['height'])
        comfy_recipe = request['resolved_recipe']
        try:
            url = self._live_url()
        except Exception:
            raise ComfyRenderUnreachable('Rendering is not configured. Reconnect ComfyUI in setup, then retry this task.') from None
        from ..services.render_specs import fingerprint as digest
        workflow = request.get('workflow')
        workflow_origin = 'enqueue'
        if workflow is None:
            workflow_origin = 'execution_legacy'
            workflow = self.pipeline.build_workflow(prompt=prompt, negative=negative or '', recipe=comfy_recipe, seed=seed, width=width, height=height)
        elif not isinstance(workflow, dict) or request.get('workflow_sha256') != digest(workflow):
            raise ValueError('Frozen Comfy workflow digest mismatch')
        reference = None
        if request.get('reference') is not None:
            from engine.farm.execution import reference_of_spec
            from engine.farm.reference_upload import read_frozen_reference, send_reference
            reference = reference_of_spec(request)
            data = await asyncio.to_thread(read_frozen_reference, reference)
            await asyncio.to_thread(send_reference, url, self.token, reference, data, workflow)
        transport_receipt: dict[str, Any] = {}
        kwargs: dict[str, Any] = {'url': url, 'workflow': workflow, 'token': self.token, 'receipt': transport_receipt}
        operation_id = (recipe or {}).get('_render_operation_id')
        if operation_id:
            from engine import runtime
            kwargs.update(operation_id=operation_id, journal_dir=runtime().data_dir / 'render-operations')
        if self.timeout is not None:
            kwargs['timeout'] = self.timeout
        try:
            images, elapsed = await asyncio.to_thread(self.pipeline.submit_workflow, **kwargs)
            if not images:
                raise RuntimeError('Comfy finished without a streamed output artifact')
            image_bytes = images[-1]
        except Exception as exc:
            from engine.rendering.durable import DurableRenderUnresolved
            if isinstance(exc, DurableRenderUnresolved):
                raise ComfyRenderUnreachable(str(exc)) from None
            status = getattr(exc, 'status_code', None)
            if type(status) is not int or not 100 <= status <= 599:
                status = None
            detail = f' (HTTP {status})' if status else ''
            raise ComfyRenderUnreachable(f'Rendering failed{detail}. Reconnect ComfyUI in setup, then retry this task. Confirm the instance is running.') from None
        finish_record = None
        finish_name = comfy_recipe.get('finish') if isinstance(comfy_recipe, dict) else None
        if finish_name:
            import time
            from engine.rendering import finish as _finish
            source_sha = hashlib.sha256(image_bytes).hexdigest()
            started = time.monotonic()
            image_bytes = await asyncio.to_thread(_finish.apply, image_bytes, finish_name, int(seed))
            finish_record = {'name': finish_name, 'source_sha256': source_sha, 'cpu_seconds': round(time.monotonic() - started, 2)}
        actual = png_size(image_bytes) or (width, height)
        return RenderResult(image_bytes=image_bytes, width=actual[0], height=actual[1], provider=f'{self.name}:{recipe_id}', seed=seed, ext='png', composed_prompt=request['composed_prompt'], execution_receipt={'schema_version': 1, 'provider': 'comfy', 'attempt_id': uuid.uuid4().hex, 'request_digest': request['digest'], 'recipe_id': recipe_id, 'resolved_recipe': comfy_recipe, 'composed_prompt': request['composed_prompt'], 'negative': negative, 'effective_negative': negative or str(comfy_recipe.get('negative') or ''), 'workflow': workflow, 'workflow_sha256': digest(workflow), 'workflow_origin': workflow_origin, 'provider_elapsed_seconds': elapsed, 'prompt_id': transport_receipt.get('prompt_id'), 'operation_id': operation_id, 'submitted_workflow_sha256': transport_receipt.get('submitted_workflow_sha256', digest(workflow)), 'submitted_workflow': transport_receipt.get('submitted_workflow', workflow), 'output_recovery': transport_receipt.get('output_recovery'), 'reference': reference, 'seed': seed, 'width': actual[0], 'height': actual[1], 'artifact': {'sha256': hashlib.sha256(image_bytes).hexdigest(), 'bytes': len(image_bytes), 'role': 'source'}, 'model_weight_hashes': None, 'finish': finish_record, 'finished_at': datetime.now(timezone.utc).isoformat()})
