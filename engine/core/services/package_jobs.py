from __future__ import annotations
import json
import sqlite3
from .. import genres, pack_authoring
from ..db import one, now_iso
from . import entity_attributes, content_defaults, writer_configuration

def owner(conn: sqlite3.Connection, target_type: str, target_id: str) -> tuple[dict | None, str]:
    if target_type in {'card', 'outfit', 'scene'}:
        table = {'card': 'cards', 'outfit': 'outfits', 'scene': 'scenes'}[target_type]
        row = one(conn, f'SELECT * FROM {table} WHERE id = ?', (target_id,))
        return (row, target_type)
    if target_type == 'lab_render':
        source = one(conn, 'SELECT r.source_type,r.source_id FROM lab_renders l JOIN lab_runs r ON r.id=l.run_id WHERE l.id=?', (target_id,))
        return owner(conn, source['source_type'], source['source_id']) if source else (None, 'scene')
    if target_type in {'writer_lab_arm', 'writer_lab_write', 'writer_lab_revise'}:
        target_type = 'writer_lab_render'
    queries = {'image': 'SELECT s.* FROM images i JOIN scenes s ON s.id=i.scene_id WHERE i.id=?', 'location': 'SELECT s.* FROM locations l JOIN scenes s ON s.id=l.scene_id WHERE l.id=?', 'clip': 'SELECT s.* FROM clips c JOIN images i ON i.id=c.image_id JOIN scenes s ON s.id=i.scene_id WHERE c.id=?', 'writer_lab_render': 'SELECT s.* FROM writer_arms a JOIN writer_runs r ON r.id=a.run_id JOIN images i ON i.id=r.image_id JOIN scenes s ON s.id=i.scene_id WHERE a.id=?'}
    sql = queries.get(target_type)
    return (one(conn, sql, (target_id,)) if sql else None, 'scene')

def _set_overlay(row: dict, category: str, pinned: dict, name: str) -> dict:
    if not genres.overlay_in_use(category):
        return genres.snapshot_of(genres.with_set_variant(genres.verified_snapshot(pinned), name))
    for base in (entity_attributes.provenance(row), genres.shipped_snapshot(category)):
        if not base:
            continue
        config = genres.verified_snapshot(base)
        if name not in (config.get('set_variants') or {}):
            continue
        if genres.snapshot_of(genres.with_set_variant(config, name))['identity']['digest'] == pinned['identity']['digest']:
            return pinned
    raise genres.GenreError(f"{category!r} declares no set variant {name!r} matching this job's package")

def capture(conn: sqlite3.Connection, target_type: str, target_id: str, payload: dict, *, cache: dict | None=None) -> tuple[dict, dict | None]:
    result, _ = writer_configuration.capture(conn, payload, cache=cache)
    if result.get('package_ref'):
        return (result, load(conn, result))
    row, kind = owner(conn, target_type, target_id)
    if row is None:
        return (result, None)
    cache_key = (kind, row['id'], row.get('rev'))
    if cache is not None and cache_key in cache:
        saved, pinned = cache[cache_key]
        result.update(saved)
        return (result, pinned)
    category = row.get('category')
    if kind == 'outfit':
        card = one(conn, 'SELECT * FROM cards WHERE id=?', (row['card_id'],))
        category = (card or {}).get('category')
    if not category:
        return (result, None)
    entity_attributes.require_current(row, kind, category)
    pinned = entity_attributes.planning_snapshot(row, category, kind)
    if not pinned or pinned.get('identity', {}).get('schema_version', 1) < 2:
        pinned = genres.snapshot(category)
    if kind == 'scene' and (row.get('set_variant') or '').strip():
        try:
            pinned = _set_overlay(row, category, pinned, row['set_variant'].strip())
        except genres.GenreError as exc:
            raise ValueError(f'This set names a variant its pack no longer declares: {exc}') from exc
    if kind == 'scene':
        for member in conn.execute('SELECT c.* FROM scene_cast x JOIN cards c ON c.id=x.card_id WHERE x.scene_id=?', (row['id'],)):
            entity_attributes.require_current(dict(member), 'card')
        for outfit in conn.execute('SELECT o.* FROM scene_cast x JOIN outfits o ON o.id=x.outfit_id WHERE x.scene_id=?', (row['id'],)):
            entity_attributes.require_current(dict(outfit), 'outfit', category)
    genres.verified_snapshot(pinned)
    identity = pinned['identity']
    conn.execute('INSERT OR IGNORE INTO package_versions(digest,package_id,snapshot_json,created_at) VALUES(?,?,?,?)', (identity['digest'], identity['id'], json.dumps(pinned, ensure_ascii=False), now_iso()))
    result['package_ref'] = identity
    result['compiler_ref'] = {'engine_contract': 1, 'profile': content_defaults.identity(), 'authoring_profile': pack_authoring.profile_identity()}
    if cache is not None:
        cache[cache_key] = ({key: result[key] for key in ('package_ref', 'compiler_ref')}, pinned)
    return (result, pinned)

def load(conn: sqlite3.Connection, payload: dict) -> dict | None:
    compiler = payload.get('compiler_ref')
    if compiler and compiler != {'engine_contract': 1, 'profile': content_defaults.identity(), 'authoring_profile': pack_authoring.profile_identity()}:
        raise ValueError('Queued compiler profile differs; restore the recorded profile before retrying')
    identity = payload.get('package_ref')
    if not identity:
        return None
    if not isinstance(identity, dict) or not identity.get('digest'):
        raise ValueError('Invalid queued package reference')
    row = one(conn, 'SELECT snapshot_json FROM package_versions WHERE digest=?', (identity['digest'],))
    if row is None:
        raise ValueError('Queued package snapshot is unavailable; restore it before retrying')
    snapshot = json.loads(row['snapshot_json'])
    genres.verified_snapshot(snapshot)
    if snapshot['identity'] != identity:
        raise ValueError('Queued package reference does not match its snapshot')
    return snapshot
