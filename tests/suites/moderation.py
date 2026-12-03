""""""
import copy
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from installer import themes
from harness.themes import clone_rpg

ROOT = Path(__file__).resolve().parents[2]
BLOCK = {'modes': ['off', 'code'], 'default_mode': 'code', 'raise_age_to': 30,
         'terms': [['ribbon', 'barrette'], ['satin bow', 'silk scarf']]}

def _save(path, value):
    path.write_bytes(themes.canonical(value))

@pytest.fixture
def world(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    source = tmp_path / 'example'

    def declare(genre):
        genre['moderation'] = copy.deepcopy(BLOCK)
        genre['identity']['prints_age'] = True
    clone_rpg(source, 'example', edit_genre=declare)
    raw = themes.canonical(themes.create_manifest(source))
    (source / 'theme.json').write_bytes(raw)
    data_root = tmp_path / 'data'
    themes.install_bundle(source, data_root, hashlib.sha256(raw).hexdigest())
    engine.configure(data_dir=data_root / 'studio', packages_dir=ROOT / 'packages', additional_packages_dirs=themes.package_roots(data_root))
    from engine.core import genres
    genres.load()
    from server.studio_schema import install as install_catalog
    install_catalog(data_root / 'studio' / 'catalog.db')
    from engine.core import db
    conn = db.connect()
    yield conn
    conn.close()
    engine.configure(data_dir=tmp_path / 'data' / 'studio', packages_dir=ROOT / 'packages')
    genres.load()

def _cast(**extra):
    return [{'category': 'example', 'name': 'Mira Vale', 'age': 24, 'gender': 'Female', **extra}]

def test_a_theme_declares_its_rules_and_rpg_declares_none(world):
    from engine.core.services import moderation
    rows = {row['genre']: row for row in moderation.listing(world)}
    assert rows['rpg']['modes'] == ['off'] and rows['rpg']['chosen'] == 'off' and not rows['rpg']['declared']
    assert rows['example']['modes'] == ['off', 'code'] and rows['example']['chosen'] == 'code'

@pytest.mark.parametrize('change, message', [
    (lambda b: b.update(extra=1), 'unknown keys'),
    (lambda b: b.update(default_mode='loud'), 'default_mode'),
    (lambda b: b.update(raise_age_to=18), 'raise_age_to'),
    (lambda b: b.update(terms=[['ribbon', 'barrette'], ['Ribbon', 'bow']]), 'twice'),
    (lambda b: b.update(modes=['off', 'code', 'llm']), 'rewrite'),
])
def test_the_validator_refuses_a_malformed_block(world, change, message):
    from engine.core import genres
    pack = copy.deepcopy(genres._require('example'))
    change(pack['moderation'])
    with pytest.raises(genres.GenreError, match=message):
        genres._validate_moderation('example', pack)

def test_off_and_a_text_that_fires_nothing_come_back_byte_for_byte(world):
    from engine.core import genres
    from engine.core.services import moderation
    block = genres.moderation('example')
    text = 'Mira Vale, a 24-year-old adult woman. She ties a ribbon at her collar.'
    assert moderation.moderate_text(text, _cast(), block, 'off') == (text, {'mode': 'off'})
    quiet = 'Mira Vale, a 41-year-old adult woman. She leans on the rail at dusk.'
    assert moderation.moderate_text(quiet, _cast(age=41), block, 'code') == (quiet, {'mode': 'code', 'fired': []})

def test_code_raises_the_age_and_swaps_the_terms_keeping_a_capital(world):
    from engine.core import genres
    from engine.core.services import moderation
    block = genres.moderation('example')
    text = 'Mira Vale, a 24-year-old adult woman. Ribbon in hand, she ties a satin bow and a ribbon.'
    out, record = moderation.moderate_text(text, _cast(), block, 'code')
    assert out.startswith('Mira Vale, a 30-year-old adult woman.')
    assert 'Barrette in hand' in out and 'silk scarf' in out and 'ribbon' not in out.lower()
    assert record['mode'] == 'code' and 'term:ribbon' in record['fired'] and 'term:satin bow' in record['fired']

def test_an_age_at_or_over_the_floor_is_kept(world):
    from engine.core import genres
    from engine.core.services import moderation
    text = 'Mira Vale, a 41-year-old adult woman. She ties a ribbon.'
    out, _ = moderation.moderate_text(text, _cast(age=41), genres.moderation('example'), 'code')
    assert out.startswith('Mira Vale, a 41-year-old adult woman.')

def test_the_switch_saves_an_offered_mode_and_refuses_the_rest(world):
    from engine.core.services import moderation
    moderation.set_choice(world, 'example', 'off')
    assert moderation.chosen(world, 'example') == 'off'
    with pytest.raises(ValueError, match='offers'):
        moderation.set_choice(world, 'example', 'llm')
    with pytest.raises(ValueError, match='offers'):
        moderation.set_choice(world, 'rpg', 'code')
    with pytest.raises(ValueError, match='Unknown setting'):
        moderation.set_choice(world, 'nowhere', 'off')

def test_the_freeze_sends_the_moderated_text_and_keeps_the_stored_one(world):
    from engine.core.db import new_id, now_iso
    from engine.farm import execution, website as resolver
    stored = 'Mira Vale, a 24-year-old adult woman of Human descent. She ties a ribbon at her collar.'
    card_id = new_id('card')
    stamp = now_iso()
    world.execute("INSERT INTO cards (id, category, name, age, gender, prompt, created_at, updated_at) VALUES (?, 'example', 'Mira Vale', 24, 'Female', ?, ?, ?)", (card_id, stored, stamp, stamp))
    world.commit()
    job = {'id': 'job_freeze', 'kind': 'portrait_render', 'target_id': card_id, 'payload': '{}'}
    moderated = resolver._resolve_job(world, job, compatibility='farm', moderate=True)
    assert 'barrette' in moderated['prompt'] and '30-year-old' in moderated['prompt']
    assert moderated['stored_prompt'] == stored
    assert moderated['recipe']['moderation']['mode'] == 'code'
    plain = resolver._resolve_job(world, job, compatibility='farm')
    assert 'ribbon' in plain['prompt'] and 'moderation' not in plain['recipe']
    assert world.execute('SELECT prompt FROM cards WHERE id = ?', (card_id,)).fetchone()[0] == stored

def test_moderation_off_freezes_the_stored_text_and_records_the_mode(world):
    from engine.core.db import new_id, now_iso
    from engine.core.services import moderation
    from engine.farm import execution, website as resolver
    moderation.set_choice(world, 'example', 'off')
    stored = 'Mira Vale, a 24-year-old adult woman of Human descent. She ties a ribbon at her collar.'
    card_id = new_id('card')
    stamp = now_iso()
    world.execute("INSERT INTO cards (id, category, name, age, gender, prompt, created_at, updated_at) VALUES (?, 'example', 'Mira Vale', 24, 'Female', ?, ?, ?)", (card_id, stored, stamp, stamp))
    world.commit()
    out = resolver._resolve_job(world, {'id': 'job_off', 'kind': 'portrait_render', 'target_id': card_id, 'payload': '{}'}, compatibility='farm', moderate=True)
    assert 'ribbon' in out['prompt'] and out['recipe']['moderation'] == {'mode': 'off'}

def test_the_engine_module_names_no_theme():
    source = (ROOT / 'engine' / 'core' / 'services' / 'moderation.py').read_text()
    for word in ("'rpg'", '"rpg"', 'models', 'backrooms'):
        assert word not in source
