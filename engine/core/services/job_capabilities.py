from __future__ import annotations
from .. import genres, pack_contracts
from ..pack_contracts import UnsupportedCapability
PRIMARY_WRITERS = {'card_write': 'card_fields', 'outfit_write': 'outfit_fields', 'scene_direction': 'scene_direction', 'location_description': 'location_description', 'scene_plan': 'scene_beats', 'image_write': 'image_prompt', 'image_remix': 'beat_remix', 'image_revise': 'image_revise', 'motion_write': 'motion_prompt', 'card_prompt': 'card_prompt', 'card_looks': 'card_looks', 'outfit_prompt': 'outfit_prompt', 'writer_lab_write': 'image_prompt', 'writer_lab_revise': 'image_revise'}
IMAGE_JOBS = frozenset({'image_write', 'image_remix', 'image_revise', 'card_prompt', 'outfit_prompt', 'card_looks', 'image_render', 'portrait_render', 'card_render', 'outfit_render', 'lab_render', 'writer_lab_write', 'writer_lab_revise', 'writer_lab_render'})
CONDITION_JOBS = frozenset({'outfit_write', 'outfit_prompt', 'outfit_render', 'card_looks'})
PLANNING_JOBS = frozenset({'scene_direction', 'scene_plan', 'image_remix'})
MOTION_JOBS = frozenset({'motion_write', 'motion_render', 'video_render'})

def require(kind: str, payload: dict | None, package: dict | None) -> None:
    if package is None:
        return
    from .writer_prompts import SYSTEMS
    config = genres.verified_snapshot(package)
    gid = config['id']
    known_writers = set(SYSTEMS)
    cap = pack_contracts.capabilities(config, known_writers)
    payload = payload or {}
    features = set()
    writers = {PRIMARY_WRITERS[kind]} if kind in PRIMARY_WRITERS else set()
    if kind in IMAGE_JOBS:
        features.add('images')
    if kind in CONDITION_JOBS:
        features.add('conditions')
    if kind in PLANNING_JOBS:
        features.add('planning')
    if kind in MOTION_JOBS:
        features.add('motion')
    if payload.get('and_render'):
        features.add('images')
    if kind in {'card_write', 'outfit_write'} and payload.get('and_prompt'):
        writers.add('card_prompt' if kind == 'card_write' else 'outfit_prompt')
        features.add('images')
    if kind == 'card_prompt' and payload.get('and_looks') or kind == 'card_looks':
        writers.update({'card_looks', 'outfit_fields', 'outfit_prompt'})
        features.update({'images', 'conditions'})
    if kind == 'scene_direction' and payload.get('and_produce'):
        writers.update({'scene_beats', 'image_prompt'})
        features.update({'planning', 'images'})
    if kind == 'scene_plan' and payload.get('produce'):
        writers.add('image_prompt')
        features.add('images')
    if kind == 'image_remix':
        writers.add('image_prompt')
    for feature in sorted(features):
        if not cap[feature]:
            raise UnsupportedCapability('unsupported_capability', f'{gid}.{kind}', f'the package does not support this {feature} workflow')
    for writer in sorted(writers):
        pack_contracts.require_writer_kind(config, writer, known_writers)
