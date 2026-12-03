""""""
import json
from pathlib import Path

import pytest

GID = 'rpg'

@pytest.fixture(autouse=True)
def engine_loaded(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()

def _card(**over):
    card = {'id': 'card_test', 'category': GID, 'attributes': '{}', 'package_provenance': ''}
    card.update(over)
    return card

def test_rpg_declares_alignment_and_power_for_the_writer_to_fill():
    from engine.core import genres
    fill = genres.writer_fill_schema(GID, 'card')
    assert set(fill) == {'alignment', 'power'}
    assert 'Chaotic evil' in fill['alignment']['options'] and 'Fire' in fill['power']['options']

def test_the_attributes_carry_no_prompt_template_so_no_frame_prints_the_word():
    from engine.core import genres
    assert all('prompt' not in d for d in genres.attribute_schema(GID, 'card').values())

def test_only_the_empty_attributes_are_asked():
    from engine.core.services import jobs
    assert set(jobs._attributes_to_fill(_card())) == {'alignment', 'power'}
    assert set(jobs._attributes_to_fill(_card(attributes=json.dumps({'alignment': 'Lawful good'})))) == {'power'}

def test_a_listed_pick_is_stored_and_anything_else_takes_the_draw():
    from engine.core.services import jobs
    card = _card()
    to_fill = jobs._attributes_to_fill(card)
    drawn = {key: spec['if_the_brief_does_not_say'] for key, spec in to_fill.items()}
    out = jobs._filled_attributes(card, to_fill, {'attributes': {'alignment': 'Neutral evil', 'power': 'Lava'}})
    assert json.loads(out) == {'alignment': 'Neutral evil', 'power': drawn['power']}
    assert json.loads(jobs._filled_attributes(card, to_fill, {})) == drawn

def test_the_draw_is_a_real_option_and_stays_the_same_for_a_card():
    from engine.core.services import jobs
    first = jobs._attributes_to_fill(_card())
    assert all(spec['if_the_brief_does_not_say'] in spec['options'] for spec in first.values())
    assert first == jobs._attributes_to_fill(_card())

@pytest.mark.parametrize('definition', [
    {'type': 'string', 'label': 'X', 'writer_fills': True},
    {'type': 'integer', 'label': 'X', 'writer_fills': True},
    {'type': 'string', 'label': 'X', 'enum': ['a'], 'writer_fills': 'yes'},
])
def test_writer_fills_is_refused_where_no_list_can_be_looked_up(definition):
    from engine.core import pack_contracts
    with pytest.raises(pack_contracts.PackContractError):
        pack_contracts._validate_definition(definition, 'attributes.card.x')

def test_the_chosen_power_puts_its_fixed_line_before_the_treatment_once():
    from engine.core import genres
    from engine.core.services import jobs
    treatment = genres.pack(GID)['casting_treatment']
    prompt = 'Sera Hale, an adult woman of Human descent. She looks up. ' + treatment + '.'
    card = _card(attributes=json.dumps({'alignment': 'Chaotic good', 'power': 'Fire'}))
    out = jobs._with_portrait_attribute_lines(prompt, card, GID)
    line = genres.portrait_attribute_lines(GID, {'power': 'Fire'})[0]
    assert line in out and out.index(line) < out.index(treatment[:40])
    assert jobs._with_portrait_attribute_lines(out, card, GID) == out

def test_no_power_leaves_the_portrait_alone():
    from engine.core.services import jobs
    prompt = 'Sera Hale, an adult woman of Human descent. She looks up.'
    assert jobs._with_portrait_attribute_lines(prompt, _card(attributes=json.dumps({'power': 'None'})), GID) == prompt
    assert jobs._with_portrait_attribute_lines(prompt, _card(), GID) == prompt

def test_every_power_but_none_has_its_portrait_line():
    from engine.core import genres
    for option in genres.attribute_schema(GID, 'card')['power']['enum']:
        assert (genres.portrait_attribute_lines(GID, {'power': option}) == []) is (option == 'None'), option

def _hero(look):
    return {'category': GID, 'look': look, 'heritage': '', 'gender': 'Male', 'name': '', 'age': 30,
            'build': 'Graceful', 'anchor': '', 'char_class': 'Barbarian'}

def test_every_declared_body_names_a_look_the_form_offers():
    from engine.core import genres
    bodies = {k: v for k, v in genres.pack(GID)['look_bodies'].items() if not k.startswith('_')}
    looks = next(a['options'] for a in genres.pack(GID)['axes'] if a.get('key') == 'look')
    assert set(bodies) <= set(looks) and all(v.strip() for v in bodies.values())

def test_an_orc_carries_its_body_and_a_human_carries_none():
    from engine.core.services import assembly
    assert 'tusks' in assembly._look_body(_hero('Orc'))
    assert assembly._look_body(_hero('Human')) == ''

def test_a_body_naming_an_unknown_look_is_refused():
    from engine.core import genres
    raw = json.loads((Path(__file__).resolve().parents[2] / 'packages' / GID / 'genre.json').read_text())
    raw['identity']['look_bodies']['Gnome'] = 'pointed ears'
    with pytest.raises(Exception):
        genres._validate_look_bodies(GID, raw)

def _named(prompt):
    return {'category': GID, 'name': 'Vaelor Senn', 'look': 'Dark elf', 'heritage': '', 'gender': 'Male', 'age': 21,
            'build': 'Slight, deliberate', 'anchor': '', 'char_class': 'Ranger', 'hair_color': 'White', 'prompt': prompt}

def test_a_leading_medium_sentence_is_not_the_hero():
    from engine.core.services import assembly
    card = _named('Cinematic fantasy oil portrait. Vaelor Senn, an adult man of Dark elf descent. His gaze rises from reading.')
    for compose in (assembly.subject_sentence, assembly.identity_contract):
        out = compose(card)
        assert out.startswith('Vaelor Senn') and 'Cinematic fantasy oil portrait' not in out, out
        assert 'slate-grey skin' in out

def test_the_heros_own_first_sentence_is_still_copied_verbatim():
    from engine.core.services import assembly
    sentence = 'Vaelor Senn, an adult man of Dark elf descent, a scar of starlight on one cheek.'
    card = _named(sentence + ' His gaze rises from reading.')
    assert assembly.subject_sentence(card) == sentence
    assert assembly.identity_contract(card) == sentence
