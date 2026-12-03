from __future__ import annotations
from typing import Any
ALLOWED_HOSTS = ('huggingface', 'civitai')
WEIGHT_KEYS = {'source', 'model_id', 'version_id', 'repo', 'revision', 'file', 'dest', 'sha256', 'bytes', 'licence', 'license', 'token_env'}
REQUIRED_WEIGHT_KEYS = ('source', 'file', 'sha256')
WEIGHT_SUFFIX = '.safetensors'

def normalise_source(value: Any) -> str | None:
    source = str(value or '').strip().lower()
    return source if source in ALLOWED_HOSTS else None

def basename(path: Any) -> str:
    text = str(path or '').strip().replace('\\', '/')
    return text.rsplit('/', 1)[-1]

def entry_fault(entry: Any, where: str) -> str:
    if not isinstance(entry, dict):
        return f'{where} is a {type(entry).__name__}, not a weights entry object'
    unknown = sorted((k for k in entry if k not in WEIGHT_KEYS and (not k.startswith('_'))))
    if unknown:
        return f'{where} carries {unknown}, which no fetcher reads. A weights entry holds {sorted(WEIGHT_KEYS)}'
    if normalise_source(entry.get('source')) is None:
        return f"{where}.source is {entry.get('source')!r}; only {' and '.join(ALLOWED_HOSTS)} are fetched. A pack may not name a host this build has not been told about"
    for key in REQUIRED_WEIGHT_KEYS:
        if not str(entry.get(key) or '').strip():
            return f'{where}.{key} is missing or empty. A weights entry needs {list(REQUIRED_WEIGHT_KEYS)} — a file nobody can name the origin and the hash of is a weight this build will not declare it has'
    return ''

def declared_files(entries: Any) -> set[str]:
    out: set[str] = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        if normalise_source(entry.get('source')) is None:
            continue
        name = basename(entry.get('file'))
        if name:
            out.add(name)
    return out

def safetensors_named(value: Any) -> set[str]:
    out: set[str] = set()
    if isinstance(value, str):
        name = basename(value)
        if name.lower().endswith(WEIGHT_SUFFIX):
            out.add(name)
    elif isinstance(value, dict):
        for item in value.values():
            out |= safetensors_named(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            out |= safetensors_named(item)
    return out
