from __future__ import annotations

from pathlib import Path

import pytest

CARD = {
    'category': 'rpg', 'name': '', 'age': 40, 'look': 'Human', 'gender': 'Male', 'build': 'broad',
    'hair': '', 'hair_color': 'black', 'hair_length': 'short', 'hair_style': 'straight',
    'hair_worn': 'loose', 'anchor': 'square face, grey eyes',
    'face_silhouette': 'square face', 'face_eyes': 'grey eyes',
}
HELM = {'cover': 'closed', 'piece': 'a blackened steel great helm'}

@pytest.fixture(autouse=True)
def isolated_engine(tmp_path):
    import engine
    global assembly, key_art
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()
    from engine.core.services import assembly, key_art

def _sentence(cover=''):
    return assembly.identity_for_crop(CARD, 'stored words with a face', 'front at eye level · waist-up, 50mm', cover)

def test_normalise_keeps_a_worn_head_and_drops_everything_else():
    assert key_art.normalise_sheet({'head': HELM}, 'rpg')['head'] == HELM
    for bad in ({'cover': 'bare', 'piece': ''}, {'cover': 'closed', 'piece': ''},
                {'cover': 'visor', 'piece': 'a helm'}, 'closed', None):
        assert 'head' not in key_art.normalise_sheet({'head': bad}, 'rpg')

def test_head_off_and_old_sheets_read_bare():
    assert key_art.head_cover({'head': HELM}) == HELM
    assert key_art.head_cover({'head': HELM}, 1) == {}
    assert key_art.head_cover({}) == {}

def test_a_closed_helm_takes_the_face_and_the_hair_and_an_open_one_the_hair():
    closed, _, _ = _sentence('closed')
    opened, _, _ = _sentence('open')
    assert 'stored words' not in closed and 'stored words' not in opened
    assert 'adult' in closed
    assert 'grey eyes' not in closed and 'black' not in closed
    assert 'grey eyes' in opened and 'black' not in opened

def test_no_cover_changes_nothing():
    assert _sentence('') == ('stored words with a face', [], False)

def test_the_theme_writes_the_sentence_and_no_head_writes_none():
    assert 'great helm' in key_art.head_sentence('rpg', HELM)
    assert key_art.head_sentence('rpg', {}) == ''

def test_the_kit_leaves_a_worn_helm_to_the_head_key():
    kit = {'full': ['a blackened steel great helm', 'steel pauldrons'], 'upper': ['great helm'], 'close': ['gorget']}
    sheet = key_art.normalise_sheet({'head': HELM, 'kit': kit}, 'rpg')
    assert sheet['kit']['full'] == ['steel pauldrons']
    assert sheet['kit']['upper'] == ['great helm']
    assert sheet['kit']['close'] == ['gorget']
