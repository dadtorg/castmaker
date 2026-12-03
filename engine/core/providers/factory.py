""""""
from ..config import optional
from .local import LocalWriter

LAB_PROVIDERS = ('local',)

_LAB_WRITERS: dict[tuple, object] = {}

def writer_for(provider, model='', *, lab=True):
    """"""
    from engine import runtime
    hook = runtime().writer_factory
    key = (provider or '', model or '', bool(lab), hook)
    cached = _LAB_WRITERS.get(key)
    if cached is not None:
        return cached
    if provider != 'local':
        raise RuntimeError(f'A named writer cannot run provider {provider!r}. Expected one of: ' + ', '.join(LAB_PROVIDERS))
    timeout = float(optional('LAB_WRITER_TIMEOUT', '240'))
    if hook is not None:
        built = hook(provider, model or '', lab=bool(lab), timeout=timeout)
    else:
        built = LocalWriter(model=model or None, timeout=timeout, lab=bool(lab))
    _LAB_WRITERS[key] = built
    return built
