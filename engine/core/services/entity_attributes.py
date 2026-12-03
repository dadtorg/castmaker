from __future__ import annotations
import json
from typing import Any
from .. import genres
from ..db import now_iso
from ..errors import invalid

def _object(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (ValueError, TypeError):
        raise invalid('Stored package attributes are malformed; restore the record before editing.')
    if not isinstance(parsed, dict):
        raise invalid('Package attributes must be an object.')
    return parsed

def provenance(row: dict) -> dict:
    from . import provenance_store
    return provenance_store.hydrate(_object(row.get('package_provenance')))

def values(row: dict) -> dict:
    return _object(row.get('attributes'))

def _validate(category: str, kind: str, attrs: dict, snapshot: dict | None=None) -> dict:
    try:
        return genres.validate_attributes(category, kind, attrs, snapshot=snapshot)
    except (ValueError, TypeError) as exc:
        raise invalid(str(exc)) from exc

def create_fields(category: str, kind: str, attrs: dict | None=None, snapshot: dict | None=None) -> dict[str, str]:
    pinned = snapshot or genres.snapshot(category)
    if pinned.get('identity', {}).get('id') != category:
        raise invalid('The package snapshot belongs to a different category.')
    valid = _validate(category, kind, attrs or {}, pinned)
    return {'attributes': json.dumps(valid, ensure_ascii=False), 'package_provenance': json.dumps(pinned, ensure_ascii=False)}

def patch_fields(row: dict, category: str, kind: str, fields: dict) -> None:
    if 'attributes' not in fields:
        return
    if fields['attributes'] is None:
        raise invalid('attributes must be an object; use {} to clear optional values.')
    if carried_forward(row, category, kind):
        fields.update(create_fields(category, kind, fields['attributes']))
        return
    pinned = provenance(row)
    fields['attributes'] = json.dumps(_validate(category, kind, fields['attributes'], pinned or None), ensure_ascii=False)

def _fits_active(row: dict, category: str, kind: str) -> bool:
    try:
        genres.validate_attributes(category, kind, values(row))
        return True
    except (genres.GenreError, ValueError, TypeError):
        return False

def status(row: dict, category: str, kind: str, *, pinned: dict | None=None) -> dict:
    if pinned is None:
        pinned = provenance(row)
    if not pinned:
        return {'state': 'legacy', 'compatible': True}
    try:
        active = genres.package_identity(category)
    except genres.GenreError:
        return {'state': 'unavailable', 'compatible': False}
    identity = pinned.get('identity') or {}
    current = identity.get('digest') == active.get('digest')
    return {'state': 'current' if current else 'changed', 'compatible': current or _fits_active(row, category, kind), 'active': active}

def carried_forward(row: dict, category: str, kind: str, *, pinned: dict | None=None) -> bool:
    state = status(row, category, kind, pinned=pinned)
    return state['state'] == 'changed' and state['compatible']

def planning_snapshot(row: dict, category: str, kind: str, *, pinned: dict | None=None) -> dict | None:
    if pinned is None:
        pinned = provenance(row)
    if carried_forward(row, category, kind, pinned=pinned):
        return None
    return pinned or None

def require_current(row: dict, kind: str, category: str | None=None) -> None:
    category = category or row.get('category')
    if not category:
        raise invalid("The entity's package category is missing.")
    if not status(row, category, kind)['compatible']:
        raise invalid(f'This {kind} holds attribute values the active package no longer accepts. Review its attributes and adopt the active package before planning new work.')

def adoption_fields(row: dict, category: str, kind: str, attrs: dict | None=None) -> dict[str, str]:
    new = create_fields(category, kind, values(row) if attrs is None else attrs)
    try:
        history = json.loads(row.get('package_history') or '[]')
    except (ValueError, TypeError):
        raise invalid('Stored package history is malformed; adoption cannot overwrite it.')
    if not isinstance(history, list):
        raise invalid('Stored package history must be a list.')
    history.append({'adopted_at': now_iso(), 'rev': row['rev'], 'attributes': values(row), 'package_provenance': provenance(row)})
    new['package_history'] = json.dumps(history, ensure_ascii=False)
    return new

def response_fields(row: dict, category: str, kind: str) -> dict:
    pinned = provenance(row)
    try:
        schema = genres.attribute_schema(category, kind, snapshot=planning_snapshot(row, category, kind, pinned=pinned))
    except genres.GenreError:
        schema = {}
    return {'attributes': values(row), 'package_provenance': {'identity': pinned.get('identity', {})}, 'attribute_schema': schema, 'package_status': status(row, category, kind, pinned=pinned)}
