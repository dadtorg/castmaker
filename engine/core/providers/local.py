from __future__ import annotations
import asyncio
import collections
import json
import logging
import threading
import time
from typing import Any
import httpx
from ..config import optional, require
from .base import _prints_age, camera_of, finish_card_prompt, normalise_writer_result, user_message
from .. import genres
from ..services import key_art, prompt_overrides, prompt_repair, prompt_rules, render_actions, writer_prompts
from . import retry_policy, writer_ledger, writer_trace
from .writer_errors import WriterRefused, extract_json as _extract_json
logger = logging.getLogger('uvicorn.error')
NO_THINK = '/no_think'
CORRECTION_TOKENS = 4096
_PROMPT_SCHEMA = {'name': 'writer_output', 'strict': True, 'schema': {'type': 'object', 'properties': {'prompt': {'type': 'string'}, 'negative_prompt': {'type': 'string'}, 'attitude': {'type': 'string'}, 'camera': {'type': 'string'}, 'scale': {'type': 'string'}, 'light': {'type': 'string'}, 'actions': {'type': 'array', 'items': {'type': 'string'}}}, 'required': ['prompt', 'negative_prompt'], 'additionalProperties': True}}
_PROMPT_FORMATS = (('json_schema', {'type': 'json_schema', 'json_schema': _PROMPT_SCHEMA}), ('text', {'type': 'text'}), ('json_object', {'type': 'json_object'}))
_PLATE_SCHEMA = {'name': 'writer_output', 'strict': True, 'schema': {'type': 'object', 'properties': dict(_PROMPT_SCHEMA['schema']['properties'], hands={'type': 'string'}, skin={'type': 'string'}), 'required': ['prompt', 'negative_prompt', 'scale'], 'additionalProperties': True}}
_PLATE_FORMATS = (('json_schema', {'type': 'json_schema', 'json_schema': _PLATE_SCHEMA}), ('text', {'type': 'text'}), ('json_object', {'type': 'json_object'}))
_PLAN_SCHEMA = {'name': 'set_plan', 'strict': True, 'schema': {'type': 'object', 'properties': {'beats': {'type': 'array', 'items': {'type': 'object', 'properties': {'name': {'type': 'string'}, 'role': {'type': 'string'}, 'intent': {'type': 'string'}, 'composure': {'type': 'string'}, 'continuity': {'type': 'object', 'additionalProperties': True}}, 'required': ['name', 'role', 'intent', 'composure'], 'additionalProperties': True}}, 'shots': {'type': 'array', 'items': {'type': 'object', 'properties': {'n': {'type': 'integer'}, 'beat_position': {'type': 'integer'}, 'beat': {'type': 'string'}, 'camera': {'type': 'string'}, 'brief': {'type': 'string'}}, 'required': ['n', 'beat_position', 'beat', 'camera', 'brief'], 'additionalProperties': True}}}, 'required': ['beats', 'shots'], 'additionalProperties': True}}
_PLAN_FORMATS = (('json_schema', {'type': 'json_schema', 'json_schema': _PLAN_SCHEMA}), ('text', {'type': 'text'}), ('json_object', {'type': 'json_object'}))

def _family_for(kind: str, context: dict | None=None) -> str:
    from ..services import writer_prompts as _wp
    if kind == 'outfit_key_art':
        return 'key_art_sheet'
    if kind == 'key_art_frame':
        return 'key_art_frame'
    if kind == 'outfit_prompt' and isinstance((context or {}).get('key_art'), dict):
        return 'key_art_plate'
    if kind == 'outfit_prompt':
        return 'plate'
    if kind == 'set_plan':
        return 'plan'
    return 'prompt' if kind in _wp.PROMPT_KINDS else 'field'
_FIELD_FORMATS = (('json_object', {'type': 'json_object'}), ('text', {'type': 'text'}))
_KEY_ART_PLATE_SCHEMA = {'name': 'key_art_plate', 'strict': True, 'schema': {'type': 'object', 'properties': {k: {'type': 'string'} for k in ('hold_kind', 'hold', 'wind', 'place', 'light_source', 'light_trace', 'negative_prompt')}, 'required': ['hold_kind', 'hold', 'wind', 'place', 'light_source', 'light_trace', 'negative_prompt'], 'additionalProperties': True}}
_KEY_ART_FRAME_SCHEMA = {'name': 'key_art_frame', 'strict': True, 'schema': {'type': 'object', 'properties': dict({k: {'type': 'string'} for k in ('shot', 'hold_kind', 'hold', 'wind', 'place', 'action', 'gaze', 'mouth', 'surroundings', 'condition', 'detail_subject', 'detail', 'light_source', 'light_trace', 'negative_prompt')}, element_in_action={'type': 'boolean'}, actions={'type': 'array', 'items': {'type': 'string'}}), 'required': ['shot', 'light_source', 'light_trace', 'negative_prompt'], 'additionalProperties': True}}
_KEY_ART_SHEET_SCHEMA = {'name': 'key_art_sheet', 'strict': True, 'schema': {'type': 'object', 'properties': {'kit': {'type': 'object', 'additionalProperties': True}, 'weapon': {'type': 'string'}, 'stare': {'type': 'string'}, 'mouth': {'type': 'string'}, 'element': {'type': 'object', 'additionalProperties': True}, 'palette': {'type': 'object', 'additionalProperties': True}, 'atmosphere': {'type': 'string'}, 'world': {'type': 'string'}}, 'required': ['kit', 'weapon', 'stare', 'mouth', 'element', 'palette', 'atmosphere', 'world'], 'additionalProperties': True}}

def _strict_formats(schema: dict) -> tuple:
    return (('json_schema', {'type': 'json_schema', 'json_schema': schema}), ('text', {'type': 'text'}), ('json_object', {'type': 'json_object'}))
_FORMATS_BY_FAMILY = {'key_art_plate': _strict_formats(_KEY_ART_PLATE_SCHEMA), 'key_art_frame': _strict_formats(_KEY_ART_FRAME_SCHEMA), 'key_art_sheet': _strict_formats(_KEY_ART_SHEET_SCHEMA), 'plan': _PLAN_FORMATS, 'plate': _PLATE_FORMATS, 'prompt': _PROMPT_FORMATS, 'field': _FIELD_FORMATS}
_COOLDOWNS: dict[str, 'retry_policy.Cooldown'] = {}

def reset_cooldowns() -> None:
    _COOLDOWNS.clear()

def _shared_cooldown(base_url: str) -> 'retry_policy.Cooldown':
    window = _COOLDOWNS.get(base_url)
    if window is None:
        window = retry_policy.Cooldown(base=float(optional('LOCAL_WRITER_RATELIMIT_BASE', str(retry_policy.RATE_LIMIT_BASE))), cap=float(optional('LOCAL_WRITER_RATELIMIT_CAP', str(retry_policy.RATE_LIMIT_CAP))))
        _COOLDOWNS[base_url] = window
    return window

def _route_pairs() -> dict[str, str]:
    pairs: dict[str, str] = {}
    for item in optional('WRITER_ROUTE_MODELS', '').split(','):
        if not item.strip():
            continue
        name, sep, wire = item.strip().partition('=')
        if not (sep and name.strip() and wire.strip()):
            raise WriterRefused(f'WRITER_ROUTE_MODELS has an entry that is not name=wire: {item.strip()!r}.')
        pairs[name.strip()] = wire.strip()
    return pairs
_PACE_LOCK = threading.Lock()
_PACE_SENT: dict[str, collections.deque] = {}

def _pace_budget(model: str) -> int:
    for item in optional('WRITER_ROUTE_RPM', '').split(','):
        name, sep, count = item.strip().partition('=')
        if sep and name.strip() == model:
            try:
                return max(1, int(count))
            except ValueError as exc:
                raise WriterRefused(f'WRITER_ROUTE_RPM has a count that is not a number: {item.strip()!r}.') from exc
    return 0

async def _paced(model: str, kind: str) -> None:
    budget = _pace_budget(model)
    if not budget:
        return
    while True:
        with _PACE_LOCK:
            sent = _PACE_SENT.setdefault(model, collections.deque())
            now = time.monotonic()
            while sent and now - sent[0] >= 60.0:
                sent.popleft()
            if len(sent) < budget:
                sent.append(now)
                return
            wait = 60.0 - (now - sent[0]) + 0.05
        logger.info('local writer pacing %s %.1fs — %s holds %d requests a minute', kind, wait, model, budget)
        await asyncio.sleep(wait)

def _route_for(model: str) -> dict | None:
    url = optional('WRITER_ROUTE_URL', '').strip().rstrip('/')
    pairs = _route_pairs()
    if not url:
        if pairs or optional('WRITER_ROUTE_KEY', '').strip() or optional('WRITER_ROUTE_HOSTS', '').strip():
            raise WriterRefused('WRITER_ROUTE_URL is empty while other WRITER_ROUTE_ lines are set. Set the URL or remove every WRITER_ROUTE_ line.')
        return None
    if not url.startswith('https://'):
        raise WriterRefused(f'WRITER_ROUTE_URL must be https: {url!r}.')
    if model not in pairs:
        return None
    key = optional('WRITER_ROUTE_KEY', '').strip()
    if not key:
        raise WriterRefused(f'WRITER_ROUTE_KEY is not set, and {model} is routed through {url}. Set the key or remove the model from WRITER_ROUTE_MODELS.')
    hosts = [h.strip() for h in optional('WRITER_ROUTE_HOSTS', '').split(',') if h.strip()]
    own: dict[str, list[str]] = {}
    for item in optional('WRITER_ROUTE_MODEL_HOSTS', '').split(','):
        if not item.strip():
            continue
        name, sep, listed = item.strip().partition('=')
        named = [h.strip() for h in listed.split('|') if h.strip()]
        if not (sep and name.strip() and named):
            raise WriterRefused(f'WRITER_ROUTE_MODEL_HOSTS has an entry that is not name=host|host: {item.strip()!r}.')
        own[name.strip()] = named
    retaining = {m.strip() for m in optional('WRITER_ROUTE_RETAINING', '').split(',') if m.strip()}
    if model in retaining and model not in own:
        raise WriterRefused(f'{model} is in WRITER_ROUTE_RETAINING without its own hosts in WRITER_ROUTE_MODEL_HOSTS; the shared host list keeps zero data retention.')
    hosts = own.get(model, hosts)
    if not hosts:
        raise WriterRefused('WRITER_ROUTE_HOSTS is empty. A routed model needs its closed host list, or the router may send adult text to a host that refuses it or keeps it.')
    return {'url': url, 'key': key, 'wire': pairs[model], 'hosts': hosts, 'zdr': model not in retaining, 'reasoning': _route_reasoning(model)}
_REASONING = {'off': {'enabled': False}, 'minimal': {'effort': 'minimal'}, 'high': {'effort': 'high'}}

def _route_reasoning(model: str) -> dict | None:
    for item in optional('WRITER_ROUTE_REASONING', '').split(','):
        if not item.strip():
            continue
        name, sep, value = item.strip().partition('=')
        if not (sep and name.strip() and (value.strip() in _REASONING)):
            raise WriterRefused(f'WRITER_ROUTE_REASONING has an entry that is not name=off|minimal|high: {item.strip()!r}.')
        if name.strip() == model:
            return dict(_REASONING[value.strip()])
    return None

def _is_error_body(body: Any) -> bool:
    return isinstance(body, dict) and bool(body.get('error')) and (not body.get('choices'))

def _usage_counts(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    result = {key: raw[key] for key in ('prompt_tokens', 'completion_tokens') if type(raw.get(key)) is int and raw[key] >= 0}
    for key, field in (('prompt_tokens_details', 'cached_tokens'), ('completion_tokens_details', 'reasoning_tokens')):
        detail = raw.get(key)
        if isinstance(detail, dict) and type(detail.get(field)) is int and detail[field] >= 0:
            result[key] = {field: detail[field]}
    return result

def _length_said(kind: str, cap: int, usage: dict[str, Any]) -> str:
    written = usage.get('completion_tokens')
    reasoned = (usage.get('completion_tokens_details') or {}).get('reasoning_tokens') or 0
    spent = f'{written} tokens written, {reasoned} of them reasoning' if isinstance(written, int) else 'no token count returned'
    said = f'Local writer hit its cap of {cap} tokens before finishing (kind={kind}, {spent}).'
    if reasoned:
        return f'{said} The model spent its budget reasoning: switch reasoning off for it.'
    return f'{said} The answer ran on without closing.'

def _host_of(body: Any) -> str:
    if not isinstance(body, dict):
        return ''
    if body.get('provider'):
        return str(body['provider'])
    error = body.get('error')
    meta = error.get('metadata') if isinstance(error, dict) else None
    return str(meta.get('provider_name') or '') if isinstance(meta, dict) else ''

class LocalWriter:

    def __init__(self, *, model: str | None=None, base_url: str | None=None, api_key: str | None=None, timeout: float | None=None, lab: bool=False, max_tokens: int | None=None, temperature: float | None=None) -> None:
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.base_url = (base_url or require('LOCAL_WRITER_URL')).rstrip('/')
        self.model = model or require('LOCAL_WRITER_MODEL')
        self.api_key = api_key if api_key is not None else optional('LOCAL_WRITER_KEY', '')
        self.wire_model = self.model
        self.route_hosts: list[str] = []
        self.route_zdr = True
        self.route_reasoning: dict | None = None
        route = _route_for(self.model) if base_url is None and api_key is None else None
        if route is not None:
            self.base_url, self.api_key = (route['url'], route['key'])
            self.wire_model, self.route_hosts = (route['wire'], route['hosts'])
            self.route_zdr = route['zdr']
            self.route_reasoning = route['reasoning']
        elif base_url is None and optional('WRITER_ROUTE_URL', '').strip() and (self.model == optional('LOCAL_WRITER_MODEL', '')):
            logger.warning('WRITER_ROUTE_URL is set but the production model %s is not in WRITER_ROUTE_MODELS; it stays on LOCAL_WRITER_URL.', self.model)
        self.lab = bool(lab)
        try:
            self.timeout = float(timeout) if timeout is not None else float(optional('LOCAL_WRITER_TIMEOUT', '600'))
        except ValueError as exc:
            raise WriterRefused(f'LOCAL_WRITER_TIMEOUT is not a number: {exc}') from exc
        if self.timeout <= 0:
            raise WriterRefused('LOCAL_WRITER_TIMEOUT must be greater than zero.')
        self.attempts = retry_policy.attempts_from(optional('LOCAL_WRITER_RETRIES'), name='LOCAL_WRITER_RETRIES', log=logger)
        self.backoff_base = float(optional('LOCAL_WRITER_BACKOFF', str(retry_policy.DEFAULT_BASE)))
        self.backoff_cap = float(optional('LOCAL_WRITER_BACKOFF_CAP', str(retry_policy.DEFAULT_CAP)))
        self.rate_limit = _shared_cooldown(self.base_url)
        self.model_limit = _shared_cooldown(f'{self.base_url}#{self.model}')
        self.no_think = optional('LOCAL_WRITER_NO_THINK', 'true').lower() not in ('0', 'false', 'no', 'off')
        self._format: dict[str, dict[str, Any]] = {}
        self.name = f'local:{self.model}'

    def _cap(self, cap: int | None=None) -> int:
        full = self.max_tokens or int(optional('LOCAL_WRITER_MAX_TOKENS', '6144'))
        return min(full, cap) if cap else full

    async def _post(self, kind: str, system: str, user: str, fmt: dict, timing: dict | None=None, cap: int | None=None) -> tuple[Any, int, int]:
        payload = {'model': self.wire_model, 'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}], 'temperature': self.temperature if self.temperature is not None else float(optional('WRITER_TEMP_PROMPT' if kind in writer_prompts.PROMPT_KINDS else 'WRITER_TEMP_PLAN', '0.25' if kind in writer_prompts.PROMPT_KINDS else '0.65')), 'max_completion_tokens': self._cap(cap), 'response_format': fmt}
        if self.route_hosts:
            payload['provider'] = {'order': list(self.route_hosts), 'only': list(self.route_hosts), 'allow_fallbacks': False, 'data_collection': 'deny'}
            if self.route_zdr:
                payload['provider']['zdr'] = True
            if self.route_reasoning:
                payload['reasoning'] = dict(self.route_reasoning)
        headers = {'Content-Type': 'application/json'}
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        attempts, base, cap = (self.attempts, self.backoff_base, self.backoff_cap)
        started = time.monotonic()
        last_attempt_ms = 0
        response = None
        tries = 0
        for attempt_no in range(attempts):
            tries = attempt_no + 1
            last = attempt_no == attempts - 1
            account_held = self.rate_limit.wait_seconds()
            model_held = self.model_limit.wait_seconds()
            held = max(account_held, model_held)
            if held > 0:
                logger.info('local writer holding %s %.1fs — %s (strike %d)', kind, held, 'the ACCOUNT is rate limited' if account_held >= model_held else f'{self.model} is overloaded', (self.rate_limit if account_held >= model_held else self.model_limit).strikes)
                await asyncio.sleep(held)
            await _paced(self.model, kind)
            try:
                attempt_started = time.monotonic()
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    response = await client.post(f'{self.base_url}/chat/completions', headers=headers, json=payload)
                last_attempt_ms = round((time.monotonic() - attempt_started) * 1000)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                if last:
                    writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=False, duration_ms=round((time.monotonic() - started) * 1000), attempts=tries, error=f'{type(exc).__name__} after {attempts} attempts')
                    raise WriterRefused(f'Local writer unreachable after {attempts} attempts: {type(exc).__name__}') from exc
                wait = retry_policy.backoff_seconds(attempt_no, base=base, cap=cap) or 0.0
                logger.warning('local writer %s on %s, attempt %d of %d — retrying in %.1fs', type(exc).__name__, kind, tries, attempts, wait)
                await asyncio.sleep(wait)
                continue
            if response.status_code == 200 and self.route_hosts:
                try:
                    routed_body = response.json()
                except ValueError:
                    routed_body = None
                if _is_error_body(routed_body):
                    said = json.dumps(routed_body.get('error'), ensure_ascii=False)
                    code = (routed_body.get('error') or {}).get('code') if isinstance(routed_body.get('error'), dict) else None
                    code = code if isinstance(code, int) else None
                    if code is not None and (not retry_policy.is_retryable_status(code)):
                        break
                    if code in retry_policy.RATE_LIMIT_STATUS or retry_policy.is_model_overload(said):
                        self.model_limit.arm()
                        if last:
                            break
                        continue
                    if last:
                        break
                    wait = retry_policy.backoff_seconds(attempt_no, base=base, cap=cap) or 0.0
                    logger.warning('local writer 200 with an error body on %s from %s, attempt %d of %d — retrying in %.1fs', kind, _host_of(routed_body) or 'the router', tries, attempts, wait)
                    await asyncio.sleep(wait)
                    continue
            if response.status_code == 200:
                self.rate_limit.clear()
                self.model_limit.clear()
            limited = response.status_code in retry_policy.RATE_LIMIT_STATUS
            held = None
            if limited:
                window = self.model_limit if retry_policy.is_model_overload(response.text) else self.rate_limit
                held = window.arm(retry_after=response.headers.get('Retry-After'))
                logger.warning('local writer HTTP %s on %s (strike %d) — %s; holding %s', response.status_code, kind, window.strikes, f'{self.model} is OVERLOADED' if window is self.model_limit else 'the ACCOUNT is limited', 'past our cap, giving up' if held is None else f'{held:.1f}s')
            if last or not retry_policy.is_retryable_status(response.status_code):
                break
            if limited:
                if held is None:
                    break
                continue
            wait = retry_policy.backoff_seconds(attempt_no, base=base, cap=cap, retry_after=response.headers.get('Retry-After'))
            if wait is None:
                logger.warning('local writer HTTP %s on %s asked for Retry-After: %s — longer than the %.0fs cap, giving up after %d attempt(s)', response.status_code, kind, response.headers.get('Retry-After'), cap, tries)
                break
            logger.warning('local writer HTTP %s on %s, attempt %d of %d — retrying in %.1fs', response.status_code, kind, tries, attempts, wait)
            await asyncio.sleep(wait)
        assert response is not None
        elapsed_ms = round((time.monotonic() - started) * 1000)
        if timing is not None:
            timing['last_attempt_ms'] = last_attempt_ms
        if response.status_code != 200:
            return (response, elapsed_ms, tries)
        try:
            body = response.json()
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            message = 'Writer returned an invalid JSON response (HTTP 200). Retry this task.'
            writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=False, duration_ms=elapsed_ms, attempts=tries, error=message)
            raise WriterRefused(message) from None
        return (body, elapsed_ms, tries)

    async def _chat(self, kind: str, system: str, user: str, *, attempt: int, sink: dict | None=None, force: dict | None=None, family: str | None=None, cap: int | None=None) -> str:
        if self.no_think:
            user = f'{user}\n\n{NO_THINK}'
        family = family or _family_for(kind)
        remembered = self._format.get(family)
        candidates = ((None, force),) if force is not None else ((None, remembered),) if remembered else _FORMATS_BY_FAMILY[family]
        body: Any = None
        elapsed_ms = 0
        tries = 1
        timing: dict = {}
        for label, fmt in candidates:
            timing.clear()
            body, elapsed_ms, tries = await self._post(kind, system, user, fmt, timing, cap)
            if _is_error_body(body):
                host = _host_of(body) or 'the router'
                said = f'The writer route answered with an error from {host} after {tries} attempt(s) in {elapsed_ms / 1000:.0f}s. Retry this task.'
                writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=False, duration_ms=elapsed_ms, attempts=tries, host=_host_of(body), error=said)
                raise WriterRefused(said)
            if isinstance(body, dict):
                if force is None:
                    self._format[family] = fmt
                break
            text = body.text[:300]
            if 'response_format' in text and label is not None:
                continue
            suffix = f' after {tries} attempts' if tries > 1 else ''
            try:
                failed_host = _host_of(body.json()) if self.route_hosts else ''
            except ValueError:
                failed_host = ''
            writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=False, duration_ms=elapsed_ms, attempts=tries, host=failed_host, error=f'HTTP {body.status_code}{suffix}')
            raise WriterRefused(f'The writer answered HTTP {body.status_code} after {tries} attempt(s) in {elapsed_ms / 1000:.0f}s. Retry this task.')
        if not isinstance(body, dict):
            raise WriterRefused('Local writer: no response_format dialect accepted.')
        usage = _usage_counts(body.get('usage'))
        choices = body.get('choices')
        choice = choices[0] if isinstance(choices, list) and choices and isinstance(choices[0], dict) else {}
        if choice.get('finish_reason') in ('error', 'content_filter'):
            writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=False, duration_ms=elapsed_ms, usage=usage, attempts=tries, host=_host_of(body) if self.route_hosts else '', error=f"finish_reason={choice.get('finish_reason')}")
            raise WriterRefused(f"Local writer: the answer ended with finish_reason={choice.get('finish_reason')} (kind={kind}, host={_host_of(body) or 'unknown'}) after {tries} attempt(s).")
        if choice.get('finish_reason') == 'length':
            writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=False, duration_ms=elapsed_ms, usage=usage, attempts=tries, error='finish_reason=length')
            raise WriterRefused(_length_said(kind, self._cap(cap), usage))
        logger.info('Local writer kind=%s attempt=%s duration_ms=%s prompt_tokens=%s completion_tokens=%s model=%s', kind, attempt, elapsed_ms, usage.get('prompt_tokens'), usage.get('completion_tokens'), self.model)
        writer_ledger.record(lab=self.lab, provider='local', model=self.model, kind=kind, ok=True, duration_ms=elapsed_ms, usage=usage, attempts=tries, host=_host_of(body) if self.route_hosts else '', request_id=str(body.get('id') or '') if self.route_hosts else '')
        _content = ''
        try:
            _content = choice['message']['content'] or ''
        except (KeyError, TypeError):
            _content = ''
        writer_trace.call(kind=kind, provider='local', model=self.model, system=system, user=user, raw=_content, attempt=attempt, usage=usage)
        if sink is not None:
            sink['provider_ms'] = timing.get('last_attempt_ms') or elapsed_ms
            sink['attempts'] = sink.get('attempts', 0) + tries
            for key in ('prompt_tokens', 'completion_tokens'):
                if usage.get(key) is not None:
                    sink[key] = sink.get(key, 0) + int(usage[key])
            cached = (usage.get('prompt_tokens_details') or {}).get('cached_tokens')
            if cached is not None:
                sink['cached_tokens'] = sink.get('cached_tokens', 0) + int(cached)
        try:
            content = choice['message']['content'] or ''
        except (KeyError, TypeError):
            raise WriterRefused('The writer answer had no message content. Retry this task.') from None
        if not isinstance(content, str):
            raise WriterRefused('The writer answer content was not text. Retry this task.')
        return content

    async def write(self, kind: str, context: dict) -> dict:
        variant_context = context
        if 'prompt_variant' in context:
            context = {k: v for k, v in context.items() if k != 'prompt_variant'}
        try:
            system = writer_prompts.system_for(kind, variant_context)
        except KeyError as exc:
            raise WriterRefused(str(exc)) from exc
        user = user_message(kind, context)
        if not self.lab:
            prompt_overrides.capture(None, kind, system, user)
        sink: dict | None = {} if self.lab else None
        family = _family_for(kind, context)
        family_kw = {'family': family} if family != _family_for(kind) else {}
        raw = await self._chat(kind, system, user, attempt=1, sink=sink, **family_kw)
        data = key_art.materialise(kind, _extract_json(raw), context)
        if isinstance(context.get('key_art'), dict) and (not str(data.get('prompt') or '').strip()):
            ftype = 'presence' if kind == 'outfit_prompt' else key_art.frame_type(str(context['key_art'].get('camera') or ''), str(data.get('shot') or ''), str(data.get('posture') or '').strip().lower())
            missing = key_art.required_answers(kind, ftype, data)
            if missing:
                logger.info('key-art answer missing %s kind=%s; re-asking once', missing, kind)
                data = key_art.materialise(kind, _extract_json(await self._chat(kind, system, f"{user}\n\nYour previous answer could not be composed. For this frame these answers are required and were empty: {', '.join(missing)}. Return every key again with them filled.", attempt=2, sink=sink, **family_kw)), context)
        if kind in writer_prompts.PROMPT_KINDS and (not str(data.get('prompt') or '').strip()):
            cached = self._format.get(family)

            def restore() -> None:
                if cached is None:
                    self._format.pop(family, None)
                else:
                    self._format[family] = cached
            alternates = [f for _, f in _FORMATS_BY_FAMILY[family] if f != cached]
            for retry, fmt in enumerate(alternates):
                logger.warning('local writer returned an empty prompt for %s — re-asking in a different response_format (%d of %d)', kind, retry + 1, len(alternates))
                try:
                    data = key_art.materialise(kind, _extract_json(await self._chat(kind, system, user, attempt=1, sink=sink, force=fmt, **family_kw)), context)
                except Exception:
                    restore()
                    raise
                if str(data.get('prompt') or '').strip():
                    self._format[family] = fmt
                    break
                restore()
            else:
                raise WriterRefused(f'Local writer returned an empty prompt for {kind} three times. Nothing was written; the previous prompt stands.')
        if kind in writer_prompts.PROMPT_KINDS:
            text = data.get('prompt') or ''
            text, notes = prompt_repair.repair(text, str(context.get('genre') or ''))
            for note in notes:
                logger.info('Local writer repair kind=%s: %s', kind, note)
            subjects = context.get('subjects') or []
            freedom = bool(context.get('freedom'))
            keyed = isinstance(context.get('key_art'), dict)
            plate_entries = [str(e) for e in context.get(genres.PLATE_GARMENTS_KEY) or [] if str(e or '').strip()] if kind == 'outfit_prompt' and (not keyed) else []

            def _faults(data: dict, text: str) -> list[str]:
                problems: list[str] = []
                checked = key_art.answer_text(data) if keyed else text
                negations = prompt_rules.find_negations(checked)
                if negations:
                    problems.append(f"Your previous answer used these, and a renderer has no 'not': {json.dumps(negations, ensure_ascii=False)}. Rewrite affirmatively — describe what IS there.")
                banned = prompt_rules.find_banned_terms(checked)
                if banned:
                    problems.append(prompt_rules.banned_message(banned))
                if kind != 'card_prompt' and (not freedom):
                    backdrop = prompt_rules.find_backdrop_terms(checked)
                    if backdrop:
                        problems.append(prompt_rules.backdrop_message(backdrop))
                identity_terms = [str(subject.get(field) or '').strip() for subject in subjects for field in ('look', 'heritage') if str(subject.get(field) or '').strip()]
                missing_identity = [] if freedom or keyed else prompt_rules.missing_identity_terms(text, identity_terms)
                if missing_identity:
                    problems.append(prompt_rules.identity_terms_message(missing_identity))
                noun_plural = str(context.get('subject_noun_plural') or 'women')
                mixed = bool(context.get('subject_nouns_mixed'))
                if kind == 'image_prompt' and len(subjects) > 1 and (not mixed) and (not prompt_rules.has_exact_subject_count(text, len(subjects), noun_plural)):
                    problems.append(prompt_rules.subject_count_message(len(subjects), noun_plural))
                if prompt_rules.excess_subject_introductions(checked, 0 if keyed else len(subjects)):
                    problems.append(prompt_rules.duplicate_subject_message(checked, max(1, len(subjects))))
                camera = camera_of(context)
                if kind in ('image_prompt', 'image_revise', 'key_art_frame') and camera:
                    out_of_crop = prompt_rules.find_out_of_crop(checked, camera)
                    if out_of_crop:
                        problems.append(prompt_rules.out_of_crop_message(out_of_crop, camera))
                if kind in ('image_prompt', 'image_revise', 'key_art_frame'):
                    doubled = prompt_rules.find_double_placed_garments(checked)
                    if doubled:
                        problems.append(prompt_rules.double_placement_message(doubled))
                if keyed and kind == 'outfit_prompt':
                    hold_kind = str(data.get('hold_kind') or '').strip()
                    used = [str(u) for u in context.get('used_hold_kinds') or []]
                    if hold_kind not in key_art.HOLD_KINDS:
                        problems.append(f"`hold_kind` must be one of {', '.join(key_art.HOLD_KINDS)}; you returned {hold_kind!r}.")
                    elif hold_kind in used and hold_kind != 'other':
                        problems.append(f"`hold_kind` {hold_kind!r} is already on one of the latest plates of this setting ({', '.join(used)}). Choose how THIS hero's hands meet their weapon or their place, and write `hold` to match.")
                if keyed and data.get('light_trace') and (not key_art.light_verb_ok(str(data.get('light_trace')), str(context.get('genre') or ''))):
                    problems.append(f"`light_trace` must open with one of {', '.join((key_art.config(str(context.get('genre') or '')) or {}).get('light_verbs') or [])}.")
                if keyed:
                    wanted = key_art.wanted_answers(kind, key_art.frame_type(str((context.get('key_art') or {}).get('camera') or ''), str(data.get('shot') or ''), str(data.get('posture') or '').strip().lower()) if kind != 'outfit_prompt' else 'presence', data)
                    for key in wanted:
                        problems.append(key_art.WANTED_MESSAGES[key])
                    missing = key_art.required_answers(kind, key_art.frame_type(str((context.get('key_art') or {}).get('camera') or ''), str(data.get('shot') or ''), str(data.get('posture') or '').strip().lower()) if kind != 'outfit_prompt' else 'presence', data)
                    if missing:
                        problems.append(f"This frame cannot be composed without these answers: {', '.join(missing)}.")
                for action in render_actions.normalise(data.get('actions'))[0]:
                    gaps = render_actions.missing_beats(action, text)
                    if gaps:
                        problems.append(render_actions.beat_message(action, gaps))
                if genres.has_gate(context.get('genre'), 'no_injury'):
                    injury = prompt_rules.find_injury_terms(text)
                    if injury:
                        problems.append(prompt_rules.injury_message(injury))
                if plate_entries:
                    absent = prompt_rules.missing_garment_entries(prompt_rules.strip_plate_restore(text), plate_entries)
                    if absent:
                        problems.append(prompt_rules.garments_message(absent))
                return problems
            problems = _faults(data, text)
            if kind in ('image_revise', 'motion_revise'):
                if problems:
                    logger.warning('Local writer revise fault (reported, NOT re-asked) kind=%s: %s', kind, ' | '.join((p.splitlines()[0] for p in problems)))
                problems = []
            if problems:
                logger.info('Local writer correction pass kind=%s faults=%s', kind, ' | '.join((p.splitlines()[0] for p in problems)))
                retry_user = f'{user}\n\n' + '\n\n'.join(problems)
                try:
                    raw = await self._chat(kind, system, retry_user, attempt=2, sink=sink, cap=CORRECTION_TOKENS, **family_kw)
                    retry_data = key_art.materialise(kind, _extract_json(raw), context)
                except Exception as exc:
                    logger.warning('Local writer correction pass failed kind=%s; keeping the first answer: %s', kind, str(exc)[:300])
                    retry_data = None
                if retry_data is not None and str(retry_data.get('prompt') or '').strip():
                    retry_text, notes = prompt_repair.repair(retry_data.get('prompt') or '', str(context.get('genre') or ''))
                    retry_problems = _faults(retry_data, retry_text)
                    injury_gate = genres.has_gate(context.get('genre'), 'no_injury')

                    def _rank(candidate: str, faults: list[str]) -> tuple[bool, int, int]:
                        injured = bool(injury_gate and prompt_rules.find_injury_terms(candidate))
                        absent = len(prompt_rules.missing_garment_entries(prompt_rules.strip_plate_restore(candidate), plate_entries)) if plate_entries else 0
                        return (injured, absent, len(faults))
                    shrunk = prompt_rules.word_count(retry_text) < 0.6 * max(1, prompt_rules.word_count(text))
                    if not shrunk and _rank(retry_text, retry_problems) <= _rank(text, problems):
                        data, text = (retry_data, retry_text)
                        for note in notes:
                            logger.info('Local writer repair kind=%s: %s', kind, note)
                    else:
                        logger.info('Local writer kept the first answer kind=%s: the correction has %d fault(s) against %d%s', kind, len(retry_problems), len(problems), ' and collapsed' if shrunk else '')
                else:
                    logger.info('Local writer correction answer was empty kind=%s; keeping the first answer', kind)
            if genres.has_gate(context.get('genre'), 'no_injury'):
                text, cut = prompt_rules.strip_injury(text)
                for note in cut:
                    logger.warning('Local writer injury kind=%s: %s', kind, note)
            ages = [s.get('age') for s in subjects if s.get('age')]
            if _prints_age(context):
                text, age_notes = prompt_rules.correct_ages(text, ages)
                if age_notes:
                    logger.info('Local writer corrected the stated age kind=%s notes=%s', kind, '; '.join(age_notes))
                    print(f"writer: corrected stated age ({', '.join(age_notes)}) to match the card")
                if not prompt_rules.has_explicit_age(text):
                    prefix = prompt_rules.age_prefix(ages, str(context.get('subject_noun') or 'woman'), str(context.get('subject_noun_plural') or 'women'))
                    if prefix:
                        text = prefix + text[0].lower() + text[1:] if text else prefix
            if kind != 'card_prompt' and len(subjects) == 1:
                wanted = str(subjects[0].get('hardware') or '')
                if wanted:
                    text, hw_notes = prompt_rules.restore_face_accessory(text, wanted)
                    for note in hw_notes:
                        logger.info('Local writer scene hardware kind=%s: %s', kind, note)
                    if hw_notes:
                        print(f"writer: restored the card's face accessory on a scene beat ({'; '.join(hw_notes)})")
            if kind in ('image_prompt', 'image_revise', 'key_art_frame'):
                solo = len(subjects) == 1 or (kind == 'image_revise' and (not subjects))
                if solo:
                    text, face_notes = prompt_rules.restore_directed_face(text, str(context.get(genres.DIRECTED_FACE_KEY) or ''))
                    for note in face_notes:
                        logger.info('Local writer directed face kind=%s: %s', kind, note)
                    text, worn_notes = prompt_rules.restore_declared_worn(text, str(context.get(genres.WORN_BRIEF_KEY) or ''), camera_of(context), genres.brief_worn(context.get('genre')))
                    for note in worn_notes:
                        logger.info('Local writer worn object kind=%s: %s', kind, note)
            if kind == 'card_prompt':
                text, hw_notes = finish_card_prompt(context, text)
                for note in hw_notes:
                    logger.info('Local writer hardware kind=%s: %s', kind, note)
                low, high = (110, 190)
                words = prompt_rules.word_count(text)
                if not low <= words <= high:
                    logger.info('Local writer compiled casting prompt is %s words, outside %s-%s — shipping anyway. %s', words, low, high, prompt_rules.length_message(text, low, high))
            if keyed:
                lost = key_art.missing_locks(text, context['key_art'], data, kind)
                if lost:
                    logger.warning('KEY-ART LOCK LOST kind=%s: %s -- the sheet should have refused these words', kind, lost)
            data['prompt'] = text
        out = normalise_writer_result(kind, data, genre=str(context.get('genre') or ''))
        writer_trace.result(kind=kind, provider='local', model=self.model, genre=str(context.get('genre') or ''), out=out)
        if sink is not None:
            out['_meta'] = sink
        return out
