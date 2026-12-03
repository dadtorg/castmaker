""""""
from __future__ import annotations

import importlib
import json
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
RPG_DIR = ROOT / 'packages' / 'rpg'

_PLACEHOLDER_PARTS = {'pattern': 'zzparts-trigger', 'anatomy': ['zzparts']}

def _clone_pack(themes_root: Path, pack_id: str, *, extended_framing: bool, face_accessory: bool) -> Path:
    """"""
    from harness.themes import clone_rpg

    def declare(genre):
        genre['capabilities']['extended_framing'] = extended_framing
        genre['capabilities']['face_accessory'] = face_accessory
    dest = themes_root / pack_id
    clone_rpg(dest, pack_id, edit_genre=declare)
    overlay = {'schema_version': 1, 'id': 'legacy-v1', 'engine_overlay': True,
               'writer': {'ASK_OPENING': 'Test asks for ', 'ASK_FORM': '.', 'ASK_SCALE': ''}}
    (dest / 'compiler.json').write_text(json.dumps(overlay), encoding='utf-8')
    return dest

@pytest.fixture
def placeholder_parts(monkeypatch):
    """"""
    import re
    from engine.core.services import prompt_rules
    monkeypatch.setattr(prompt_rules, '_CROP_PARTS', ((re.compile(_PLACEHOLDER_PARTS['pattern'], re.I), tuple(_PLACEHOLDER_PARTS['anatomy'])),))

@pytest.fixture
def studio(tmp_path):
    import engine
    from server.studio_schema import install

    themes_root = tmp_path / 'themes'
    themes_root.mkdir()
    _clone_pack(themes_root, 'zzonpack', extended_framing=True, face_accessory=True)

    engine.configure(data_dir=tmp_path, packages_dir=ROOT / 'packages',
                      additional_packages_dirs=(themes_root,),
                      comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError('No external providers in this test')))
    from engine.core import db, genres
    genres.load()
    assert not genres.quarantined(), genres.quarantined()
    assert {'rpg', 'zzonpack'} <= set(genres.ids())

    install(tmp_path / 'catalog.db')
    from engine.core.providers.comfy import ComfyRenderer
    from engine.core.services.jobs import JobPools

    class _NoProviders:
        name = 'synthetic'

        async def write(self, *_):
            raise AssertionError('No external providers in this test')

    app = FastAPI()
    app.state.pools = JobPools(_NoProviders(), ComfyRenderer())
    for name in ('cards', 'scenes'):
        app.include_router(importlib.import_module(f'engine.core.routes.{name}').router, prefix='/api')
    conn = db.connect()
    with TestClient(app) as client:
        yield client, conn
    conn.close()

def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()

def _make_scene_with_image(client, conn, category, *, brief='', image_brief=''):
    from engine.core.db import one
    card = ok(client.post('/api/cards', json={'category': category, 'name': 'Zzsynthetic', 'age': 30}), 201)
    scene = ok(client.post('/api/scenes', json={'category': category, 'title': 'Zzscene', 'brief': brief}), 201)
    scene = ok(client.put(f"/api/scenes/{scene['id']}/cast",
                           json={'base_rev': scene['rev'], 'cast': [{'card_id': card['id']}]}))
    image = ok(client.post(f"/api/scenes/{scene['id']}/images", json={'brief': image_brief}), 201)
    return one(conn, 'SELECT * FROM scenes WHERE id = ?', (scene['id'],)), \
        one(conn, 'SELECT * FROM images WHERE id = ?', (image['id'],))

def test_pack_validation_rejects_non_bool_extended_framing():
    from engine.core.pack_contracts import PackContractError, validate_config
    config = {
        'schema_version': 2,
        'id': 'zzbad',
        'package': {'version': '1.0.0', 'engine_contract': 1, 'taxonomy_version': '1.0.0'},
        'capabilities': {'planning': True, 'images': True, 'motion': False, 'conditions': True,
                          'writer_kinds': [], 'extended_framing': 'yes'},
        'attributes': {'schema_version': 1},
    }
    with pytest.raises(PackContractError):
        validate_config(config, set())

def test_has_extended_framing_true_only_for_declaring_pack(studio):
    from engine.core import genres
    assert genres.has_extended_framing('zzonpack') is True
    assert genres.has_extended_framing('rpg') is False
    assert genres.has_extended_framing('') is False
    assert genres.has_extended_framing('no-such-pack') is False

def test_ladder_shortfall_drops_hips_quota_label_when_not_declared():
    from engine.core.services.jobs import _ladder_shortfall
    scales = ['waist-up'] * 6  
    with_parts = _ladder_shortfall(scales, extended_framing=True)
    without_parts = _ladder_shortfall(scales, extended_framing=False)
    assert any('hips-to-upper-thigh' in line for line in with_parts)
    assert not any('hips-to-upper-thigh' in line for line in without_parts)
    
    assert any('lower or rear close' in line for line in without_parts)

def test_compose_subject_parts_gates_groom_on_capability_and_axis_on_declaration():
    from engine.core.services.assembly import compose_subject_parts, REGION_GROOM, REGION_CHEST

    on_card = {'category': 'zzonpack', 'groom': 'a zzgroom detail', 'build': 'a zzbuild frame',
               'bust': 'a zzbust line', 'age': 30}
    off_card = {'category': 'rpg', 'groom': 'a zzgroom detail', 'build': 'a zzbuild frame',
                'bust': 'a zzbust line', 'age': 30}

    on_regions = {region for region, _text in compose_subject_parts(on_card)}
    off_regions = {region for region, _text in compose_subject_parts(off_card)}

    assert REGION_GROOM in on_regions
    assert REGION_GROOM not in off_regions

    assert REGION_CHEST not in on_regions
    assert REGION_CHEST not in off_regions

def test_ask_layer_only_appears_for_the_declaring_pack(studio, placeholder_parts):
    client, conn = studio
    from engine.core.services import assembly

    on_scene, on_image = _make_scene_with_image(client, conn, 'zzonpack', brief='zzparts-trigger')
    off_scene, off_image = _make_scene_with_image(client, conn, 'rpg', brief='zzparts-trigger')

    on_layers = assembly.layers(conn, dict(on_image))
    off_layers = assembly.layers(conn, dict(off_image))

    on_ask = [layer for layer in on_layers if layer['label'] == 'ASK']
    off_ask = [layer for layer in off_layers if layer['label'] == 'ASK']

    assert any('Test asks for zzparts.' in layer['text'] for layer in on_ask)
    assert not off_ask, off_ask

def test_hardware_law_only_compiled_for_a_pack_that_declares_face_accessory(studio):
    from engine.core.services import writer_prompts

    context_on = {'genre': 'zzonpack', 'anchor': 'a jaw fitted with a metal grill'}
    context_off = {'genre': 'rpg', 'anchor': 'a jaw fitted with a metal grill'}

    on_text = writer_prompts.system_for('card_prompt', context_on)
    off_text = writer_prompts.system_for('card_prompt', context_off)

    assert 'FACE ACCESSORY' in on_text or 'hardware' in on_text.lower()
    assert 'grill' not in off_text.lower()

def test_rpg_compiled_writer_prompts_and_layers_carry_no_ask_entry(studio):
    client, conn = studio
    from engine.core.services import assembly, writer_prompts

    for kind in sorted(writer_prompts.SYSTEMS):
        try:
            text = writer_prompts.system_for(kind, {'genre': 'rpg'})
        except Exception:
            continue
        assert '\nASK' not in text and not text.startswith('ASK')

    _scene, image = _make_scene_with_image(client, conn, 'rpg')
    labels = [layer['label'] for layer in assembly.layers(conn, dict(image))]
    assert 'ASK' not in labels

def test_hardware_block_is_empty_for_a_theme_without_face_accessory(studio):
    from engine.core.services import writer_prompts
    context = {'brief': 'a grill of iron over the hearth', 'anchor': 'grill', 'assembled': 'grill'}
    assert writer_prompts._hardware_block({**context, 'genre': 'rpg'}) == ''

def test_flow_block_may_carry_archetypes_without_shapes(studio):
    from engine.core import genres
    pack = json.loads((RPG_DIR / 'genre.json').read_text(encoding='utf-8'))
    pack['id'] = 'zzflow'
    pack['flow'] = {'archetypes': [{'key': 'a1', 'label': 'One', 'scale': 'waist-up',
                                    'subject': 'the hero', 'direction': 'stands at the gate'}]}
    try:
        genres._validate('zzflow', pack)
    except genres.GenreError as exc:
        assert 'neither shapes nor archetypes' not in str(exc)
    empty = dict(pack, flow={})
    with pytest.raises(genres.GenreError, match='neither shapes nor archetypes'):
        genres._validate('zzflow', empty)
    dealt = dict(pack, flow={**pack['flow'], 'deal': 2})
    with pytest.raises(genres.GenreError, match='no shapes'):
        genres._validate('zzflow', dealt)

def test_action_sentinel_is_only_demanded_of_the_kinds_that_read_it(studio):
    from engine.core.services import pack_contract
    kinds = set(pack_contract.sentinels_for('rpg'))
    assert 'outfit_prompt' not in kinds
    assert {'image_prompt', 'image_revise'} <= kinds


def test_a_roster_may_pin_nothing_and_a_headline_segment_may_use_only_its_four_fields():
    import copy
    import json
    from pathlib import Path

    import pytest

    from engine.core import pack_authoring
    from engine.core.pack_contracts import PackContractError

    genre = json.loads((Path(__file__).resolve().parents[2] / "packages/rpg/genre.json").read_text(encoding="utf-8"))
    roster = genre["authoring"]["roster"]
    assert roster["pinned"] == [], "the RPG theme deals gender instead of copying the wall"
    pack_authoring._headline_segments(roster["headline_segments"], pack_authoring.HEADLINE_SEGMENTS)
    for broken in ([], [{"prefix": "A "}], [{"keys": []}], [{"keys": ["look"], "colour": "red"}], [{"keys": ["look"], "lower": "yes"}]):
        with pytest.raises(PackContractError):
            pack_authoring._headline_segments(copy.deepcopy(broken), pack_authoring.HEADLINE_SEGMENTS)
    with pytest.raises(PackContractError):
        pack_authoring._same_shape([], ["other"], "authoring.roster.openers")

