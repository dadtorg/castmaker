""""""
from __future__ import annotations

import hashlib
import ipaddress
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from engine.rendering.config import RenderFailed, http_headers
from engine.rendering.transport import open_request

GATEWAY_ERRORS = (502, 503, 504)
GATEWAY_RETRIES = 3
GATEWAY_BACKOFF = 1.5
DEFAULT_TIMEOUT = 30

CONTRACT_SKIP_OPTIONS = frozenset({('LoadImage', 'image')})

class ReferenceUploadRefused(RenderFailed):
    """"""

def read_frozen_reference(reference: dict, root: Path | None = None) -> bytes:
    """"""
    from engine.farm.execution import ReferenceRefused, reference_folder
    from engine.farm.website import reference_frame_path
    data = reference_frame_path(reference['frame'], root=root,
                                folder=reference_folder(reference.get('source'))).read_bytes()
    if hashlib.sha256(data).hexdigest() != reference['sha256']:
        raise ReferenceRefused(
            "the reference picture's file changed after the render was frozen; "
            'its bytes no longer match the frozen digest')
    return data

def _is_loopback(base_url: str) -> bool:
    host = (urllib.parse.urlsplit(base_url).hostname or '').strip().lower()
    if host == 'localhost' or host.endswith('.localhost'):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False

def _status_without_token(url: str, timeout: float) -> int:
    for attempt in range(GATEWAY_RETRIES + 1):
        request = urllib.request.Request(url, headers=http_headers(None))
        try:
            with open_request(request, timeout=timeout) as response:
                return int(response.status)
        except urllib.error.HTTPError as exc:
            if exc.code not in GATEWAY_ERRORS or attempt == GATEWAY_RETRIES:
                return int(exc.code)
        except (urllib.error.URLError, OSError):
            if attempt == GATEWAY_RETRIES:
                raise ReferenceUploadRefused(
                    'ComfyUI could not be reached to check its login; reconnect in setup, then retry') from None
        time.sleep(GATEWAY_BACKOFF * (attempt + 1))
    raise ReferenceUploadRefused('ComfyUI could not be reached to check its login')

def check_comfy_for_reference(base_url: str, token: str | None, timeout: float = DEFAULT_TIMEOUT) -> str:
    """"""
    if _is_loopback(base_url):
        return ''
    if not (token or '').strip():
        return 'this ComfyUI is on another machine and no login token is set, so the picture is never sent'
    status = _status_without_token(base_url.rstrip('/') + '/system_stats', timeout)
    if status != 401:
        return (f'ComfyUI answered {status} to a request with no login token (it must answer 401), '
                'so the picture would be readable by anyone who knows its address')
    return ''

def _get_json(url: str, token: str | None, timeout: float) -> dict:
    for attempt in range(GATEWAY_RETRIES + 1):
        request = urllib.request.Request(url, headers=http_headers(token))
        try:
            with open_request(request, timeout=timeout) as response:
                answer = json.loads(response.read())
            return answer if isinstance(answer, dict) else {}
        except urllib.error.HTTPError as exc:
            if exc.code not in GATEWAY_ERRORS or attempt == GATEWAY_RETRIES:
                raise ReferenceUploadRefused(f'ComfyUI refused its node list (HTTP {exc.code})') from None
        except (urllib.error.URLError, OSError, ValueError):
            if attempt == GATEWAY_RETRIES:
                raise ReferenceUploadRefused('ComfyUI could not be read for its node list') from None
        time.sleep(GATEWAY_BACKOFF * (attempt + 1))
    raise ReferenceUploadRefused('ComfyUI could not be read for its node list')

def node_contract_problems(base_url: str, token: str | None, workflow: dict,
                           timeout: float = DEFAULT_TIMEOUT) -> list[str]:
    """"""
    from engine.rendering.validate import workflow_problems
    base = base_url.rstrip('/')
    classes = sorted({str(n.get('class_type')) for n in workflow.values() if isinstance(n, dict)})
    info: dict[str, dict] = {}
    for cls in classes:
        answer = _get_json(f"{base}/object_info/{urllib.parse.quote(cls, safe='')}", token, timeout)
        schema = answer.get(cls)
        if isinstance(schema, dict):
            info[cls] = schema
    return workflow_problems(workflow, info, skip_options=CONTRACT_SKIP_OPTIONS)

def upload_reference(base_url: str, token: str | None, data: bytes, name: str,
                     timeout: float = DEFAULT_TIMEOUT) -> dict:
    """"""
    from engine.rendering.client import UploadFailed, upload_image_response
    last: Exception | None = None
    for attempt in range(GATEWAY_RETRIES + 1):
        try:
            return upload_image_response(data, name, url=base_url, token=token,
                                         overwrite=False, timeout=timeout)
        except UploadFailed as exc:
            if exc.status not in GATEWAY_ERRORS:
                raise
            last = exc
        if attempt < GATEWAY_RETRIES:
            time.sleep(GATEWAY_BACKOFF * (attempt + 1))
    assert last is not None
    raise last

def send_reference(base_url: str, token: str | None, reference: dict, data: bytes,
                   workflow: dict, timeout: float = DEFAULT_TIMEOUT) -> dict:
    """"""
    why = check_comfy_for_reference(base_url, token, timeout)
    if why:
        raise ReferenceUploadRefused(f'ComfyUI refused the reference picture: {why}')
    problems = node_contract_problems(base_url, token, workflow, timeout)
    if problems:
        raise ReferenceUploadRefused("ComfyUI's nodes refuse this workflow: " + '; '.join(problems)[:600])
    answer = upload_reference(base_url, token, data, reference['name'], timeout)
    if (answer.get('name') != reference['name'] or (answer.get('subfolder') or '') != ''
            or answer.get('type') != 'input'):
        raise ReferenceUploadRefused(
            'ComfyUI stored the reference picture under another name or folder than the frozen '
            'one, so the workflow would load something else; clear its input folder of that name')
    return answer
