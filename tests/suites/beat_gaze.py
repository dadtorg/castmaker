from __future__ import annotations

from pathlib import Path

import pytest

FACE = 'three-quarter front at chest height · waist-up, 50mm'
HANDS = 'front at waist height · hands-and-fabric detail'
DECLARED = {'sentence': 'Eyes on {gaze}.', 'lens_words': ['lens', 'camera'], 'lens_one_in': 4}

@pytest.fixture(autouse=True)
def isolated_engine(tmp_path, monkeypatch):
    import engine
    global genres, faults_of, with_gaze
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()
    from engine.core.services.jobs import _beat_gaze_faults as faults_of, _beat_with_gaze as with_gaze
    live = genres.beat_gaze
    monkeypatch.setattr(genres, 'beat_gaze', lambda gid: DECLARED if gid == 'declares' else live(gid))

def _beat(gaze, camera=FACE):
    return {'beat': 'They sit at the table', 'camera': camera, 'gaze': gaze}

def test_a_gaze_is_required_on_a_face_crop_only():
    assert faults_of([_beat(''), _beat('', HANDS), _beat('the window')], 'declares') == ['`gaze` is empty on the beats that show the face: 1']

def test_the_lens_is_capped_at_the_declared_share():
    beats = [_beat('the lens'), _beat('the camera')] + [_beat('the window')] * 6
    assert faults_of(beats, 'declares') == []
    beats = [_beat('the lens')] * 3 + [_beat('the window')] * 5
    assert '3 of 8' in faults_of(beats, 'declares')[0]

def test_the_gaze_is_stored_on_a_face_crop_and_left_off_a_headless_one():
    assert with_gaze(_beat('the window.'), 'declares') == 'They sit at the table Eyes on the window.'
    assert with_gaze(_beat('the window', HANDS), 'declares') == 'They sit at the table'

def test_a_theme_that_declares_nothing_is_untouched():
    assert genres.beat_gaze('rpg') == {}
    assert faults_of([_beat('')], 'rpg') == []
    assert with_gaze(_beat('the window'), 'rpg') == 'They sit at the table'
