""""""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RPG_DIR = ROOT / 'packages' / 'rpg'

@pytest.fixture(autouse=True)
def isolated_engine(tmp_path):
    import engine
    global genres, prompt_rules, prompt_overrides, writer_prompts
    global finish_card_prompt, LocalWriter
    engine.configure(data_dir=tmp_path, packages_dir=RPG_DIR.parent)
    from engine.core import genres
    genres.load()
    from engine.core.services import prompt_rules, prompt_overrides, writer_prompts
    from engine.core.providers.base import finish_card_prompt
    from engine.core.providers.local import LocalWriter

def _sheet(**over) -> dict:
    outfit = {'legwear': 'plain grey leggings', 'footwear': 'worn leather boots', 'accessories': ''}
    outfit.update(over)
    return outfit

def test_wears_lead_with_no_noun_reproduces_she_wears():
    assert prompt_rules.wears_lead() == 'She wears'
    assert prompt_rules.wears_lead('', None) == 'She wears'

def test_wears_lead_agrees_with_the_cards_subject_noun():
    assert prompt_rules.wears_lead('man', 'rpg') == 'He wears'
    assert prompt_rules.wears_lead('creature', 'rpg') == 'It wears'

def test_wears_lead_uses_the_plural_verb_for_a_they_pronoun():
    lead = prompt_rules.wears_lead('person', 'rpg')
    assert lead.split(' ', 1)[1] == 'wear'

def test_feet_sentence_defaults_reproduce_current_text_exactly():
    outfit = _sheet()
    assert prompt_rules.feet_sentence(outfit).startswith('She wears ')

def test_feet_sentence_honours_a_noun_and_genre_when_given():
    outfit = _sheet()
    out = prompt_rules.feet_sentence(outfit, noun='man', genre='rpg')
    assert out.startswith('He wears ')

def test_accessories_sentence_defaults_reproduce_current_text_exactly():
    outfit = _sheet(accessories='a leather satchel')
    assert prompt_rules.accessories_sentence(outfit).startswith('She wears ')

def test_accessories_sentence_honours_a_noun_and_genre_when_given():
    outfit = _sheet(accessories='a leather satchel')
    out = prompt_rules.accessories_sentence(outfit, noun='man', genre='rpg')
    assert out.startswith('He wears ')

def test_finish_outfit_plate_threads_the_noun_into_feet_and_accessories():
    outfit = _sheet(accessories='a leather satchel')
    out = prompt_rules.finish_outfit_plate(
        'A body-length shot of the outfit.', '', '', outfit=outfit,
        scale='full-length', genre='rpg', noun='man',
    )
    assert 'He wears' in out
    assert 'She wears' not in out

@pytest.mark.parametrize('fn,text', [
    ('strip_below_chest', 'Her hips.'),
    ('strip_above_crop', 'Her shirt.'),
    ('strip_distal', 'Her boots.'),
])
def test_strip_functions_default_fail_safe_keeps_the_original_text(fn, text):
    out, notes = getattr(prompt_rules, fn)(text)
    assert out == text

@pytest.mark.parametrize('fn,text', [
    ('strip_below_chest', 'Her hips.'),
    ('strip_above_crop', 'Her shirt.'),
    ('strip_distal', 'Her boots.'),
])
def test_strip_functions_fail_safe_false_returns_empty_on_a_total_strip(fn, text):
    out, notes = getattr(prompt_rules, fn)(text, fail_safe=False)
    assert out == ''

def test_default_body_raises_for_an_unknown_kind():
    with pytest.raises(KeyError):
        prompt_overrides.default_body('not-a-real-kind')

def test_default_body_stays_empty_for_key_art_kinds_without_a_genre():
    assert prompt_overrides.default_body('outfit_key_art') == ''
    assert prompt_overrides.default_body('key_art_frame') == ''

def test_default_body_falls_back_to_the_packs_prompt_body_for_key_art_kinds():
    from engine.core import genres as _genres
    expected_outfit = _genres.prompt_body('rpg', 'outfit_key_art')
    expected_frame = _genres.prompt_body('rpg', 'key_art_frame')
    assert expected_outfit and expected_frame
    assert prompt_overrides.default_body('outfit_key_art', 'rpg') == expected_outfit
    assert prompt_overrides.default_body('key_art_frame', 'rpg') == expected_frame

def test_default_body_of_a_pack_kind_is_the_packs_prompt_body():
    from engine.core import genres as _genres
    assert prompt_overrides.default_body('card_prompt', 'rpg') == _genres.prompt_body('rpg', 'card_prompt')

def test_new_pack_law_labels_do_not_change_the_compiled_prompt():
    context = {'genre': 'rpg'}
    for kind in ('image_prompt', 'card_prompt', 'outfit_prompt'):
        compiled = writer_prompts.system_for(kind, context)
        blocks = writer_prompts.segments(kind, context)
        assert sum(b['chars'] for b in blocks) == len(compiled)
