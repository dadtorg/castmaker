""""""
import asyncio
import copy
import json
import sqlite3
from pathlib import Path

import pytest

GID = 'rpg'

@pytest.fixture
def catalog(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    from engine.core import db
    conn = db.connect()
    yield conn
    conn.close()

def _library():
    from engine.core import genres
    library = genres.looks_library(GID)
    assert library
    return library

def _rows():
    from engine.core import genres
    return genres.casting_looks(GID)['otypes_by_axis']['rows']

def _hero(conn, char_class, name='Ysolde Marr'):
    from engine.core.db import new_id, now_iso
    card_id = new_id('card')
    stamp = now_iso()
    conn.execute("INSERT INTO cards (id, category, name, age, char_class, brief, casting, created_at, updated_at) VALUES (?, ?, ?, 30, ?, 'A hero of the road.', ?, ?, ?)",
                 (card_id, GID, name, char_class, json.dumps({'lane': 'tower_study', 'brief_sha': 'x'}), stamp, stamp))
    conn.commit()
    return dict(conn.execute('SELECT * FROM cards WHERE id = ?', (card_id,)).fetchone())

class Writer:
    def __init__(self):
        self.calls = []

    async def write(self, kind, context):
        self.calls.append((kind, copy.deepcopy(context)))
        if kind != 'look_design':
            return {}
        return {'looks': [{'style': 'storm-grey travelling coat',
                           'cloth': 'A storm-grey wool coat to the knee over a black leather jerkin, a silver clasp at the throat.',
                           'feet': 'Black leather boots to the knee.'}]}

def test_rpg_declares_its_looks_each_with_its_classes_and_type(catalog):
    from engine.core import genres
    from engine.core.services import writer_prompts
    library = _library()
    entries = library['entries']
    assert len(entries) == len({e['id'] for e in entries}) == 66
    assert {'ice', 'fire', 'legendary'} <= set(library['kinds'])
    otypes = set(genres.pack(GID)['outfit_types'])
    for entry in entries:
        assert 'rating' not in entry and entry.get('recommended', True) in (True, False), entry['id']
        assert entry['otype'] in otypes and entry['fits'], entry['id']
        assert set(entry['fits']) <= set(_rows()), entry['id']
    assert {c for e in entries for c in e['fits']} == set(_rows()), 'every class has a look'
    assert library['picker']['curated'] and all(e['pieces'] for e in entries)
    assert writer_prompts.system_for('look_design', {'genre': GID})

@pytest.mark.parametrize('edit, words', [
    (lambda looks: looks['library']['entries'][0].update(fits=['Pirate']), 'fits'),
    (lambda looks: looks['library']['entries'][0].update(otype='Bikini'), 'garment type'),
    (lambda looks: looks['library']['entries'][0].pop('otype'), 'otype'),
    (lambda looks: looks.pop('otypes_by_axis'), 'no card axis'),
])
def test_the_validator_refuses_a_broken_fit(catalog, edit, words):
    from engine.core import genres
    pack = copy.deepcopy(genres._require(GID))
    looks = pack['form']['casting']['looks']
    edit(looks)
    with pytest.raises(Exception) as caught:
        genres._validate_library_fits(GID, pack, looks, set(pack['form']['outfit_types']))
    assert words in str(caught.value)

@pytest.mark.parametrize('char_class', ['Paladin', 'Mage', 'Druid', 'Monk', 'Necromancer'])
def test_a_hero_is_dealt_only_looks_their_class_fits(catalog, char_class):
    from engine.core.services import casting_deal
    card = _hero(catalog, char_class)
    whole, design = casting_deal.deal_library_looks(catalog, card, _library(), 'seed-a')
    assert char_class in whole['entry']['fits']
    assert design['references'], 'a designed kind always has a fitting look as its bar'
    assert all(char_class in r['fits'] and r['kind'] == design['kind'] for r in design['references'])

def test_a_hero_with_no_class_yet_is_dealt_from_the_whole_library(catalog):
    from engine.core.services import casting_deal
    card = _hero(catalog, '')
    assert casting_deal.library_entries(_library(), card) == _library()['entries']

def test_the_portrait_is_dealt_a_fitting_library_look_with_its_type_and_text(catalog):
    from engine.core.services import jobs
    card = _hero(catalog, 'Warlock')
    portrait = jobs._portrait_look(catalog, card, json.loads(card['casting']), 'seed-p')
    entry = next(e for e in _library()['entries'] if e['id'] == portrait['library'])
    assert 'Warlock' in entry['fits']
    assert portrait['slot'] == 'calling' and portrait['otype'] == entry['otype']
    assert portrait['look'] == ' '.join(f"{entry['cloth']} {entry['feet']}".split())

def test_the_looks_job_gives_the_hero_the_look_their_portrait_wore(catalog):
    from engine.core.services import jobs
    card = _hero(catalog, 'Cleric')
    worn = next(e for e in _library()['entries'] if 'Cleric' in e['fits'] and e['kind'] == 'fire')
    record = json.loads(card['casting'])
    record['portrait_look'] = {'slot': 'calling', 'otype': worn['otype'], 'library': worn['id']}
    catalog.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(record), card['id']))
    catalog.commit()
    writer = Writer()
    asyncio.run(jobs.JobPools(writer, None)._card_looks(catalog, {'id': 'job_rpglib', 'target_id': card['id']}, {'and_render': False}))
    catalog.commit()
    hand = json.loads(catalog.execute('SELECT casting FROM cards WHERE id = ?', (card['id'],)).fetchone()[0])['looks_hand']
    assert hand[0]['library'] == worn['id']
    design = [c for k, c in writer.calls if k == 'look_design'][0]
    assert design['kit_for'] == {'char_class': 'Cleric'}
    assert design['kind'] != 'fire'

def test_a_hero_cast_after_a_portrait_deal_is_dealt_another_look(catalog):
    from engine.core.services import jobs
    first = _hero(catalog, 'Monk', name='Ana Vell')
    record = json.loads(first['casting'])
    portrait = jobs._portrait_look(catalog, first, record, 'seed-1')
    record['portrait_look'] = {'slot': 'calling', 'otype': portrait['otype'], 'library': portrait['library']}
    catalog.execute('UPDATE cards SET casting = ? WHERE id = ?', (json.dumps(record), first['id']))
    catalog.commit()
    second = _hero(catalog, 'Monk', name='Bel Orrin')
    again = jobs._portrait_look(catalog, second, json.loads(second['casting']), 'seed-1')
    assert again['library'] != portrait['library']

def test_an_rpg_hero_gets_the_picker_with_no_patterns(catalog):
    from engine.core import genres
    from engine.core.services import look_picker
    hero = _hero(catalog, 'Bard')
    view = look_picker.view(catalog, hero)
    assert view['patterns'] == [] and len(view['entries']) == 66
    assert all(e['pattern'] == '' and e['pieces'] for e in view['entries'])
    assert set(view['picker']['curated']) == set(_library()['kinds'])
    colours = set(next(a for a in genres.pack(GID)['outfit_axes'] if a['key'] == 'color')['options'])
    assert set(view['swatches']) == colours
    assert 'cloth' not in json.dumps(view['entries'])
