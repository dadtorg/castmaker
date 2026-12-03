from __future__ import annotations
from ..config import optional
CARD_CHAIN_KINDS = frozenset({'card_write', 'card_prompt', 'card_looks', 'outfit_write', 'outfit_prompt'})
PAYLOAD_KEY = 'writer_model'

class UnknownWriter(ValueError):
    pass

def candidates() -> list[dict]:
    from ..providers import factory as writer_factory
    live_provider = (optional('WRITER_PROVIDER') or '').strip()
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(provider: str, model: str, *, production: bool) -> None:
        key = (provider, model)
        if not model or key in seen:
            return
        seen.add(key)
        if provider == 'local':
            ok = bool((optional('LOCAL_WRITER_URL') or '').strip())
            why = '' if ok else 'LOCAL_WRITER_URL is not set.'
        else:
            ok, why = (False, f'{provider!r} is not a writer-lab provider.')
        out.append({'id': f'{provider}:{model}', 'provider': provider, 'model': model, 'runnable': ok, 'why': why, 'production': production})
    if live_provider in writer_factory.LAB_PROVIDERS:
        add(live_provider, optional('LOCAL_WRITER_MODEL') or '', production=True)
    for entry in (optional('LAB_WRITER_MODELS') or '').split(','):
        text = entry.strip()
        if not text:
            continue
        provider, _, model = text.partition(':')
        if not model:
            provider, model = ('local', provider)
        add(provider.strip(), model.strip(), production=False)
    return out

def canonical(value: object) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    provider, _, model = text.partition(':')
    if not model:
        provider, model = ('local', provider)
    return f'{provider.strip()}:{model.strip()}'

def card_default() -> str:
    from ..providers import factory as writer_factory
    if (optional('WRITER_PROVIDER') or '').strip() not in writer_factory.LAB_PROVIDERS:
        return ''
    return resolve(optional('CARD_WRITER_MODEL') or '')

def resolve(value: object) -> str:
    if value is None:
        return ''
    if not isinstance(value, str):
        raise UnknownWriter(f'a writer is named by its id as text, not {type(value).__name__}')
    wanted = canonical(value)
    if not wanted:
        return ''
    listed = {c['id']: c for c in candidates()}
    found = listed.get(wanted)
    if found is None:
        raise UnknownWriter(f"{value!r} is not one of the configured writers; the list is {sorted(listed) or 'empty'} (Castmaker's built-in writer route).")
    if not found['runnable']:
        raise UnknownWriter(f"{wanted} is configured and cannot run here: {found['why']}")
    return '' if found['production'] else wanted
