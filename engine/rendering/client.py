from __future__ import annotations
import json
import math
from pathlib import Path
import struct
import time
import urllib.error
import urllib.request
import uuid
from typing import Any
from .config import DEFAULT_HEIGHT, DEFAULT_SEED, DEFAULT_TIMEOUT, DEFAULT_WIDTH, PipelineError, RenderFailed, http_headers, resolve_comfy_token, resolve_comfy_url, ws_headers
from .graph import build_workflow
from .transport import open_request
_QUEUE_TIMEOUT = 30
_HEADER_BYTES = 8
_IMAGE_TYPE_PNG = 2
_PNG_MAGIC = b'\x89PNG\r\n\x1a\n'

def render(prompt: str, negative: str='', recipe: dict[str, Any] | None=None, seed: int=DEFAULT_SEED, width: int=DEFAULT_WIDTH, height: int=DEFAULT_HEIGHT, url: str | None=None, timeout: int=DEFAULT_TIMEOUT, token: str | None=None) -> bytes:
    target = resolve_comfy_url(url)
    workflow = build_workflow(prompt=prompt, negative=negative, recipe=recipe, seed=seed, width=width, height=height)
    images, _ = submit_workflow(target, workflow, timeout, token)
    if not images:
        raise RenderFailed('Rendering finished without sending an image. Check the SaveImageWebsocket node in ComfyUI.')
    return images[-1]

def submit_workflow(url: str, workflow: dict[str, Any], timeout: int=DEFAULT_TIMEOUT, token: str | None=None, *, operation_id: str | None=None, journal_dir: Path | None=None, receipt: dict | None=None) -> tuple[list[bytes], float]:
    if type(timeout) not in {int, float} or not math.isfinite(timeout) or not 0 < timeout <= 7200:
        raise RenderFailed('Choose a render timeout between zero and two hours')
    if operation_id is not None:
        if journal_dir is None:
            raise RenderFailed('Durable rendering requires private operation storage')
        from .durable import submit_durable
        return submit_durable(url, workflow, operation_id=operation_id, directory=journal_dir, timeout=timeout, token=resolve_comfy_token(token), receipt=receipt)
    try:
        from websocket import create_connection
    except ImportError as exc:
        raise PipelineError('websocket-client is not installed — pip install websocket-client') from exc
    base = url.rstrip('/')
    token = resolve_comfy_token(token)
    client_id = str(uuid.uuid4())
    ws_url = f"ws{base[len('http'):]}/ws?clientId={client_id}"
    started = time.monotonic()
    deadline = started + timeout
    try:
        ws = create_connection(ws_url, timeout=min(20, timeout), header=ws_headers(token), redirect_limit=0)
    except Exception as exc:
        raise _connection_failure('Rendering connection', exc) from None
    try:
        if ws.status != 101:
            status = ws.status if type(ws.status) is int else None
            raise _status_failure('Rendering connection', status)
        prompt_id = _queue(base, workflow, client_id, token)
        if receipt is not None:
            receipt.update(prompt_id=prompt_id, output_recovery='websocket')
        images: list[bytes] = []
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RenderFailed('Rendering reached its deadline; inspect the original request before retrying')
            ws.settimeout(min(20.0, remaining))
            try:
                frame = ws.recv()
            except Exception:
                raise RenderFailed('Rendering connection closed before the task finished. Reconnect in setup, then retry.') from None
            if isinstance(frame, (bytes, bytearray)):
                png = _png_from_binary_frame(bytes(frame))
                if png is not None:
                    images.append(png)
                continue
            try:
                message = json.loads(frame)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(message, dict):
                continue
            data = message.get('data') or {}
            if not isinstance(data, dict):
                continue
            if data.get('prompt_id') not in (None, prompt_id):
                continue
            if message.get('type') == 'execution_error':
                raise RenderFailed('ComfyUI could not execute this workflow. Check the models and nodes it needs, then retry.')
            if message.get('type') == 'executing' and data.get('node') is None and (data.get('prompt_id') == prompt_id):
                break
        return (images, round(time.monotonic() - started, 1))
    finally:
        try:
            ws.close()
        except Exception:
            pass

def free_cache(url: str | None=None, token: str | None=None) -> None:
    target = resolve_comfy_url(url).rstrip('/')
    request = urllib.request.Request(target + '/free', data=json.dumps({'free_memory': True, 'unload_models': False}).encode(), headers={'Content-Type': 'application/json', **http_headers(resolve_comfy_token(token))})
    try:
        open_request(request, timeout=_QUEUE_TIMEOUT).close()
    except Exception:
        pass

class UploadFailed(RenderFailed):

    def __init__(self, message: str, status: int | None=None):
        super().__init__(message)
        self.status = status
        self.status_code = status

def upload_image_response(image_bytes: bytes, filename: str, url: str | None=None, token: str | None=None, subfolder: str='', overwrite: bool=True, timeout: float=_QUEUE_TIMEOUT) -> dict[str, Any]:
    target = resolve_comfy_url(url).rstrip('/')
    token = resolve_comfy_token(token)
    boundary = f'----castmaker{uuid.uuid4().hex}'

    def field(name: str, value: str) -> bytes:
        return f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    body = b''.join([field('type', 'input'), field('overwrite', 'true' if overwrite else 'false'), *([field('subfolder', subfolder)] if subfolder else []), f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode(), image_bytes, f'\r\n--{boundary}--\r\n'.encode()])
    request = urllib.request.Request(target + '/upload/image', data=body, headers={'Content-Type': f'multipart/form-data; boundary={boundary}', **http_headers(token)})
    try:
        with open_request(request, timeout=timeout) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise UploadFailed(str(_status_failure('Image upload', exc.code)), status=exc.code) from None
    except (urllib.error.URLError, OSError):
        raise UploadFailed('Image upload could not connect. Reconnect ComfyUI in setup, then retry.') from None
    except json.JSONDecodeError:
        raise UploadFailed('Image upload returned an invalid JSON response. Reconnect ComfyUI in setup, then retry.') from None
    if not isinstance(payload, dict) or not isinstance(payload.get('name'), str) or not payload.get('name'):
        raise UploadFailed('Image upload returned no file name. Retry the upload.')
    return payload

def upload_image(image_bytes: bytes, filename: str, url: str | None=None, token: str | None=None, subfolder: str='', overwrite: bool=True) -> str:
    payload = upload_image_response(image_bytes, filename, url=url, token=token, subfolder=subfolder, overwrite=overwrite)
    got_subfolder = payload.get('subfolder') or ''
    return f"{got_subfolder}/{payload['name']}" if got_subfolder else str(payload['name'])

def _queue(base_url: str, workflow: dict[str, Any], client_id: str, token: str | None=None) -> str:
    request = urllib.request.Request(base_url + '/prompt', data=json.dumps({'prompt': workflow, 'client_id': client_id}).encode(), headers={'Content-Type': 'application/json', **http_headers(token)})
    try:
        with open_request(request, timeout=_QUEUE_TIMEOUT) as response:
            body = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        raise _status_failure('Rendering request', exc.code) from None
    except (urllib.error.URLError, OSError):
        raise RenderFailed('Rendering request could not connect. Reconnect ComfyUI in setup, then retry.') from None
    except json.JSONDecodeError:
        raise RenderFailed('Rendering request returned an invalid JSON response. Reconnect ComfyUI in setup, then retry.') from None
    prompt_id = body.get('prompt_id') if isinstance(body, dict) else None
    if not isinstance(prompt_id, str) or not prompt_id:
        raise RenderFailed('ComfyUI did not accept the workflow. Check the models and nodes it needs, then retry.')
    return str(prompt_id)

def _status_failure(operation: str, status: int | None) -> RenderFailed:
    status = status if type(status) is int and 100 <= status <= 599 else None
    detail = f' (HTTP {status})' if status else ''
    if status is not None and 300 <= status < 400:
        action = 'Redirects are refused. Enter the direct ComfyUI address in setup, then retry.'
    elif status in (401, 403):
        action = 'Check your rendering access token in setup, then retry.'
    else:
        action = 'Reconnect ComfyUI in setup, then retry.'
    error = RenderFailed(f'{operation} failed{detail}. {action}')
    error.status_code = status
    return error

def _connection_failure(operation: str, exc: Exception) -> RenderFailed:
    from websocket import WebSocketException
    if isinstance(exc, WebSocketException) and str(exc) == 'Redirect limit exhausted':
        return RenderFailed(f'{operation} failed. Redirects are refused. Enter the direct ComfyUI address in setup, then retry.')
    return _status_failure(operation, getattr(exc, 'status_code', None))

def _png_from_binary_frame(frame: bytes) -> bytes | None:
    if len(frame) < _HEADER_BYTES + 8:
        return None
    _event_type, image_type = struct.unpack_from('>II', frame, 0)
    if image_type != _IMAGE_TYPE_PNG:
        return None
    payload = frame[_HEADER_BYTES:]
    if not payload.startswith(_PNG_MAGIC):
        return None
    return payload
