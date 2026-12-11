from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture(autouse=True)
def isolated_engine(tmp_path):
    import engine
    global brief_lines, genres
    engine.configure(data_dir=tmp_path, packages_dir=ROOT / 'packages')
    from engine.core import brief_lines, genres
    genres.load()

def _doc():
    return brief_lines.read(genres.GENRES_DIR / 'rpg', genres._require('rpg'))

def _small():
    pack = {'form': {'outfit_types': ['A', 'B']},
            'attributes': {'card': {'mood': {'enum': ['x', 'y']}}},
            'ladder': {'rungs': [{'level': 1}, {'level': 2}]}}
    doc = {'schema_version': 1,
           'axes': {'look': {'source': 'outfit.otype', 'groups': {'one': ['A'], 'two': ['B']}},
                    'mood': {'source': 'card.attributes.mood', 'groups': {'all': ['x', 'y']}}},
           'lines': [{'id': 'l1', 'text': 'One.', 'status': 'shipped', 'fits': {'intensity': [1, 2]}},
                     {'id': 'l2', 'text': 'Two.', 'status': 'candidate',
                      'fits': {'intensity': [1], 'look': ['two']}, 'note': 'for writers'}]}
    return doc, pack

def test_every_line_obeys_the_prompt_laws():
    assert brief_lines.line_faults(_doc()) == []

def test_every_rung_can_roll():
    served = genres.served_brief_lines('rpg')
    for rung in genres._require('rpg')['ladder']['rungs']:
        assert any(rung['level'] in line['fits']['intensity'] for line in served['lines'])

def test_a_line_with_a_law_broken_is_named():
    assert brief_lines.line_faults({'lines': [{'id': 'a', 'text': 'A room with no windows.'}]})[0].startswith('a: holds the negation')

def test_a_good_file_serves_shipped_lines_only_and_no_notes():
    doc, pack = _small()
    served = brief_lines.served(brief_lines.parse(doc, pack))
    assert [line['id'] for line in served['lines']] == ['l1']
    assert set(served['lines'][0]) == {'id', 'text', 'fits'}
    assert [axis['key'] for axis in served['axes']] == ['look', 'mood']

def test_a_file_may_name_the_frame_shapes_its_moments_were_written_for():
    doc, pack = _small()
    pack['render'] = {'aspect_ratios': ['9:16', '16:9']}
    assert 'moments_ratios' not in brief_lines.served(brief_lines.parse(doc, pack))
    doc['moments_ratios'] = ['9:16']
    assert brief_lines.served(brief_lines.parse(doc, pack))['moments_ratios'] == ['9:16']
    for bad in ([], ['4:3'], ['9:16', '9:16'], '9:16', [916]):
        doc['moments_ratios'] = bad
        with pytest.raises(brief_lines.Refused, match='moments_ratios'):
            brief_lines.parse(doc, pack)

def test_a_line_may_carry_a_more_freedom_text_with_four_climb_steps():
    doc, pack = _small()
    doc['lines'][0]['free'] = {'text': 'Free text.', 'climb': ['a', 'b', 'c', 'd']}
    served = brief_lines.served(brief_lines.parse(doc, pack))
    assert served['lines'][0]['free'] == {'text': 'Free text.', 'climb': ['a', 'b', 'c', 'd']}
    assert brief_lines.climb_spans(12) == [(1, 4, 0), (5, 8, 1), (9, 11, 2), (12, 12, 3)]
    assert brief_lines.climb_spans(10) == [(1, 3, 0), (4, 6, 1), (7, 9, 2), (10, 10, 3)]
    assert brief_lines.climb_spans(6) == [(1, 2, 0), (3, 4, 1), (5, 5, 2), (6, 6, 3)]
    assert brief_lines.climb_spans(3) == [(1, 1, 0), (2, 2, 2), (3, 3, 3)]
    assert brief_lines.climb_spans(1) == [(1, 1, 3)]
    assert brief_lines.compose_free(doc['lines'][0], 6) == (
        'Free text.\nFrames 1 to 2: a\nFrames 3 to 4: b\nFrame 5: c\nFrame 6: d')
    assert brief_lines.compose_free(doc['lines'][1], 6) == 'Two.'
    for bad in ({'text': 'x'}, {'text': 'x', 'climb': ['a', 'b', 'c']}, {'text': ' x', 'climb': list('abcd')},
                {'text': 'x' * 901, 'climb': list('abcd')}, {'text': 'x', 'climb': ['a', 'b', 'c', 'd\ne']},
                {'text': 'x', 'climb': list('abcd'), 'extra': 1}, 'x'):
        doc['lines'][0]['free'] = bad
        with pytest.raises(brief_lines.Refused, match='free'):
            brief_lines.parse(doc, pack)


def test_a_file_of_candidates_has_no_dice():
    doc, pack = _small()
    doc['lines'][0]['status'] = 'candidate'
    assert brief_lines.served(brief_lines.parse(doc, pack)) is None

@pytest.mark.parametrize('break_it', [
    lambda d: d.update(extra=1),
    lambda d: d.update(schema_version=2),
    lambda d: d['axes']['look']['groups']['one'].remove('A'),
    lambda d: d['axes']['look']['groups']['one'].append('Z'),
    lambda d: d['axes']['look']['groups']['two'].append('A'),
    lambda d: d['axes']['look'].update(source='outfit.color'),
    lambda d: d['axes']['mood'].update(source='card.attributes.none'),
    lambda d: d['lines'][0].update(id='Bad Id'),
    lambda d: d['lines'][0].update(text=' padded '),
    lambda d: d['lines'][0].update(text='x' * 241),
    lambda d: d['lines'][0].update(status='maybe'),
    lambda d: d['lines'][0].update(colour='red'),
    lambda d: d['lines'][0]['fits'].update(intensity=[9]),
    lambda d: d['lines'][0]['fits'].pop('intensity'),
    lambda d: d['lines'][0]['fits'].update(look=['three']),
    lambda d: d['lines'][0]['fits'].update(elsewhere=['one']),
    lambda d: d['lines'][1].update(id='l1'),
    lambda d: d['lines'][1].update(text='One.'),
    lambda d: d['lines'][0]['fits'].update(intensity=[1]),
])
def test_a_broken_file_is_refused(break_it):
    doc, pack = _small()
    broken = copy.deepcopy(doc)
    break_it(broken)
    with pytest.raises(brief_lines.Refused):
        brief_lines.parse(broken, pack)

def test_a_broken_file_refuses_its_theme(tmp_path):
    target = tmp_path / 'rpg'
    shutil.copytree(ROOT / 'packages' / 'rpg', target)
    (target / brief_lines.FILE_NAME).write_text('{half', encoding='utf-8')
    with pytest.raises(genres.GenreError, match='_brief_lines'):
        genres.validate_pack_dir('rpg', target)

def test_lines_stay_out_of_the_theme_and_its_render_lock():
    from installer.local_comfy import contracts
    assert 'brief_lines' not in genres._require('rpg')['form']
    assert 'decks/_brief_lines.json' not in contracts._locked_files(ROOT / 'packages' / 'rpg')
    assert 'genre.json' in contracts._locked_files(ROOT / 'packages' / 'rpg')

def test_the_line_file_may_travel_in_a_theme_archive():
    from installer import themes
    assert themes._allowed('decks/_brief_lines.json')

def test_candidates_are_not_served():
    served = {line['id'] for line in genres.served_brief_lines('rpg')['lines']}
    candidates = {line['id'] for line in _doc()['lines'] if line['status'] == 'candidate'}
    assert served and not served & candidates
