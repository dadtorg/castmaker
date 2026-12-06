from pathlib import Path
import json
import re
import pytest

@pytest.fixture(autouse=True)
def isolated_engine(tmp_path):
    import engine
    global genres, key_art, prompt_rules, writer_prompts
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()
    from engine.core.services import key_art, prompt_rules, writer_prompts
_EMPTY_OUTFIT = {k: '' for k in ('color', 'material', 'neckwear', 'legwear', 'footwear', 'pieces')}
_PRESENCE = re.compile('^Premium fantasy key art, full-length portrait of (?P<identity>.+?)\\. (?P<Pron>He|She) wears (?P<kit>.+?)\\. (?:He|She) stands three-quarter to the viewer with (?:his|her) chin lifted, (?P<holdwind>.+?)\\. (?:He|She) looks straight into the lens with an? (?P<stare>[^.]+?) stare, (?P<mouth>the (?:mouth|jaw)[^.]*)\\. (?P<element>[^.]+)\\. (?:He|She) stands (?P<place>[^.]+)\\. Hard rim light from (?P<src>.+?) (?P<trace>traces .+?) and lays a warm band across the near cheekbone, desaturated (?P<field>.+?) palette with a single saturated (?P<accent>.+?) accent, (?P<atmos>.+?), low angle looking up, rule of thirds, strong readable silhouette, crisp material separation, lifelike anatomy\\.$')
RATED_WORDS = {'medium': 'Premium fantasy key art', 'craft': 'strong readable silhouette, crisp material separation, lifelike anatomy', 'craft_detail': 'crisp material separation, lifelike anatomy'}

@pytest.fixture(autouse=True)
def _rated_words(isolated_engine, monkeypatch):
    live = key_art.config

    def rated(genre):
        cfg = live(genre)
        return {**cfg, **RATED_WORDS} if cfg else cfg
    monkeypatch.setattr(key_art, 'config', rated)

def test_the_live_rpg_medium_asks_for_a_painting():
    cfg = genres.pack('rpg')['key_art']
    assert 'oil painting' in cfg['medium'] and 'brushwork' in cfg['medium']
    for key in ('craft', 'craft_detail'):
        assert 'lifelike' not in cfg[key] and 'painted' in cfg[key]

@pytest.mark.parametrize('posture', ['crouching', 'kneeling', 'lying', 'seated'])
@pytest.mark.parametrize('camera', ['three-quarter front · three-quarter length', 'front · waist-up'])
def test_a_low_body_on_a_cropped_camera_is_drawn_whole(camera, posture):
    assert key_art.frame_type(camera, 'story', posture) == 'full'
    assert key_art.frame_type(camera, 'action', posture) == 'action'

@pytest.mark.parametrize('posture', ['', 'standing', 'leaning'])
def test_a_standing_or_unnamed_body_keeps_the_camera_crop(posture):
    assert key_art.frame_type('front · waist-up', 'story', posture) == 'waist_up'
    assert key_art.frame_type('front · head-and-shoulders', 'story', 'kneeling') == 'close'

def _sheet(**over) -> dict:
    sheet = {'kit': {'full': ['a kit'], 'upper': ['an upper kit'], 'close': ['a close kit']}, 'weapon': '', 'stare': 'level, steady', 'mouth': 'the mouth closed', 'element': {'substance': 'Motes', 'motion': 'drift in front of her', 'motion_near': 'drift through the air'}, 'palette': {'field': 'grey', 'accent': 'gold'}, 'atmosphere': 'drifting dust and haze', 'world': 'a stone hall'}
    sheet.update(over)
    return sheet

@pytest.mark.parametrize('camera,shot,expected', [('low angle from below · full-length, 35mm', 'presence', 'full'), ('low angle from below · full-length, 35mm', 'action', 'action'), ('low angle from below · full-length, 35mm', 'story', 'full'), ('three-quarter oblique at hip height · three-quarter, 50mm', 'story', 'three_quarter'), ('slightly below eye level · waist-up, 50mm', 'action', 'waist_up'), ('straight-on at eye level · head-and-shoulders, 50mm', 'presence', 'close'), ('front · tight face, 50mm', 'story', 'close'), ('three-quarter front · hands-and-fabric detail, 50mm', 'presence', 'detail'), ('three-quarter rear · full-length, 35mm', 'story', 'rear'), ('', 'presence', 'full')])
def test_frame_type(camera, shot, expected):
    assert key_art.frame_type(camera, shot) == expected

def test_a_neutral_hero_gets_verbs_that_agree():
    block = {'sheet': _sheet(), 'identity': 'Ash Vey, an adult person of Human descent.', 'noun': 'person', 'camera': ''}
    answers = {'hold': 'both hands on a staff', 'wind': 'a wind throwing the hem back', 'place': 'in a hall', 'light_source': 'a window', 'light_trace': 'traces the collar'}
    out = key_art.compose('outfit_prompt', answers, block, 'rpg')
    assert 'They wear a kit.' in out
    assert 'They stand three-quarter to the viewer with their chin lifted' in out
    assert 'They look straight into the lens' in out and 'They stand in a hall.' in out

def test_a_missing_answer_composes_nothing():
    block = {'sheet': _sheet(), 'identity': 'X.', 'noun': 'woman', 'camera': ''}
    assert key_art.compose('outfit_prompt', {'hold': 'h', 'wind': 'w'}, block, 'rpg') == ''

def test_an_unwritten_sheet_composes_nothing():
    block = {'sheet': {}, 'identity': 'X.', 'noun': 'woman', 'camera': ''}
    answers = {'hold': 'h', 'wind': 'w', 'place': 'p', 'light_source': 's', 'light_trace': 't'}
    assert key_art.compose('outfit_prompt', answers, block, 'rpg') == ''

def test_the_set_world_overrides_the_look_atmosphere():
    block = {'sheet': _sheet(), 'identity': 'X.', 'noun': 'woman', 'camera': '', 'scene': {'world': 'a snowfield', 'atmosphere': 'falling snow and ice mist'}}
    answers = {'hold': 'h', 'wind': 'w', 'place': 'p', 'light_source': 's', 'light_trace': 't'}
    out = key_art.compose('outfit_prompt', answers, block, 'rpg')
    assert 'falling snow and ice mist' in out and 'drifting dust and haze' not in out

def test_a_lock_that_prompt_repair_would_change_is_refused():
    outfit = {'color': '', 'material': '', 'neckwear': '', 'legwear': '', 'footwear': '', 'pieces': ''}
    sheet = key_art.normalise_sheet(_sheet(atmosphere='drifting sparks and forge smoke'))
    problems = key_art.sheet_problems(sheet, outfit, 'rpg')
    assert any(('atmosphere' in p and 'removes' in p for p in problems))

def test_every_dropdown_value_must_be_named_in_the_full_kit():
    outfit = {'color': 'Crimson', 'material': 'Silk', 'neckwear': 'Bare', 'legwear': '', 'footwear': 'Soft leather boots', 'pieces': ''}
    sheet = key_art.normalise_sheet(_sheet(kit={'full': ['a crimson silk robe'], 'upper': ['x'], 'close': ['x']}))
    assert key_art.missing_dropdowns(sheet, outfit) == ['Soft leather boots']

def test_a_clean_sheet_has_no_problems():
    outfit = {'color': 'Gold', 'material': '', 'neckwear': '', 'legwear': '', 'footwear': '', 'pieces': ''}
    sheet = key_art.normalise_sheet(_sheet(motif='sun oath', kit={'full': ['a gold-edged sunburst plate harness'], 'upper': ['x'], 'close': ['x']}))
    assert key_art.sheet_problems(sheet, outfit, 'rpg') == []

def test_a_look_without_a_motif_or_with_it_typed_into_the_kit_is_refused():
    no_motif = key_art.normalise_sheet(_sheet())
    assert any(('motif' in p for p in key_art.sheet_problems(no_motif, _EMPTY_OUTFIT, 'rpg')))
    typed = key_art.normalise_sheet(_sheet(motif='cold hearth', kit={'full': ['a cold hearth coat of wolf pelts'], 'upper': ['x'], 'close': ['x']}))
    assert any(('types the motif' in p for p in key_art.sheet_problems(typed, _EMPTY_OUTFIT, 'rpg')))
    absent = key_art.normalise_sheet(_sheet(motif='storm oath'))
    assert not any(('motif' in p for p in key_art.sheet_problems(absent, _EMPTY_OUTFIT, 'rpg')))

@pytest.mark.parametrize('field,accent,ok', [('slate', 'electric-blue', True), ('obsidian', 'violet', True), ('grey-brown road dust', 'gold', False), ('slate', 'crimson silk', False), ('slate', 'sunburst steel sheen', False)])
def test_the_palette_ends_on_a_colour_word(field, accent, ok):
    sheet = key_art.normalise_sheet(_sheet(motif='kit', palette={'field': field, 'accent': accent}))
    problems = [p for p in key_art.sheet_problems(sheet, _EMPTY_OUTFIT, 'rpg') if 'palette' in p]
    assert (problems == []) is ok, problems

def test_the_stare_is_two_words_and_copies_nothing_from_meets():
    meets = 'MEETS     they meet whoever is watching and hold their ground, then return'
    bad = key_art.normalise_sheet(_sheet(motif='kit', stare='holds it, chin set'))
    assert any(('stare' in p for p in key_art.sheet_problems(bad, _EMPTY_OUTFIT, 'rpg', meets)))
    copied = key_art.normalise_sheet(_sheet(motif='kit', stare='watching, level'))
    assert any(('copies' in p for p in key_art.sheet_problems(copied, _EMPTY_OUTFIT, 'rpg', meets)))
    good = key_art.normalise_sheet(_sheet(motif='kit', stare='burning, unblinking'))
    assert not [p for p in key_art.sheet_problems(good, _EMPTY_OUTFIT, 'rpg', meets) if 'stare' in p]

def test_mechanical_faults_are_fixed_in_code():
    sheet = key_art.normalise_sheet(_sheet(weapon='a heavy longsword', palette={'field': 'desaturated slate', 'accent': 'red'}))
    assert sheet['weapon'] == 'heavy longsword'
    assert sheet['palette']['field'] == 'slate'

@pytest.mark.parametrize('trace,ok', [('traces the gold edging', True), ('runs along the blade', True), ('tracing the gold edging', False), ('across the pauldron', False)])
def test_the_light_opens_on_a_light_verb(trace, ok):
    assert key_art.light_verb_ok(trace, 'rpg') is ok

def test_a_colour_edit_rederives_the_kit_and_the_accent_and_keeps_the_look():
    old = _sheet(stare='cold, predatory', world='an underground city')
    new = _sheet(kit={'full': ['a new kit'], 'upper': ['u'], 'close': ['c']}, stare='warm, open', palette={'field': 'ash', 'accent': 'blue'})
    merged = key_art.merge_partial(old, new, colour_moved=True)
    assert merged['kit']['full'] == ['a new kit']
    assert merged['palette'] == {'field': 'grey', 'accent': 'blue'}
    assert merged['stare'] == 'cold, predatory' and merged['world'] == 'an underground city'

def test_the_sheet_writer_carries_the_boundary_and_the_age_law():
    compiled = writer_prompts.system_for('outfit_key_art', {'genre': 'rpg'})
    doctrine = genres.doctrine('rpg')
    assert doctrine['boundary'] in compiled
    assert genres.law('rpg', 'age') in compiled
    assert genres.law('rpg', 'affirmative') in compiled

def test_key_art_kinds_carry_no_prose_laws_and_no_free_accent():
    for kind in ('key_art_frame', 'outfit_prompt'):
        compiled = writer_prompts.system_for(kind, {'genre': 'rpg'})
        assert genres.law('rpg', 'hands') not in compiled
        assert genres.law('rpg', 'skin') not in compiled
        assert genres.law('rpg', 'art_direction') not in compiled
        assert genres.pack('rpg')['accent_color_directive'] not in compiled
        assert genres.doctrine('rpg')['boundary'] in compiled

@pytest.mark.parametrize('kind', ['outfit_key_art', 'key_art_frame', 'outfit_prompt'])
def test_key_art_kinds_segment_into_exactly_the_compiled_prompt(kind):
    context = {'genre': 'rpg'}
    blocks = writer_prompts.segments(kind, context)
    assert sum((b['chars'] for b in blocks)) == len(writer_prompts.system_for(kind, context))

def test_a_set_frame_is_never_the_presence_stance():
    block = {'sheet': _sheet(), 'identity': 'Aldric Voss, an adult man of Human descent.', 'noun': 'man', 'camera': 'slightly below eye level · full-length, 35mm'}
    answers = {'shot': 'presence', 'hold': 'both hands on the pommel of {weapon}', 'wind': 'a gust', 'place': 'in the middle of the road', 'light_source': 'the horizon', 'light_trace': 'traces the pauldrons'}
    assert key_art.compose('key_art_frame', answers, block, 'rpg') == ''
    assert key_art.required_answers('key_art_frame', key_art.frame_type(block['camera'], 'presence'), answers) == ['action']

def test_a_stance_with_no_wind_still_composes():
    block = {'sheet': _sheet(), 'identity': 'Aldric Voss, an adult man of Human descent.', 'noun': 'man', 'camera': 'slightly below eye level · full-length, 35mm'}
    answers = {'shot': 'presence', 'hold': 'both hands on the pommel of {weapon}', 'wind': '', 'place': 'in the middle of the road', 'light_source': 'the horizon', 'light_trace': 'traces the pauldrons'}
    out = key_art.compose('outfit_prompt', answers, block, 'rpg')
    assert 'He stands three-quarter to the viewer with his chin lifted, both hands on the pommel' in out
    assert key_art.wanted_answers('outfit_prompt', 'presence', answers) == ['wind']

def test_a_non_presence_frame_wants_surroundings_not_wind():
    assert key_art.wanted_answers('key_art_frame', 'full', {}) == ['surroundings', 'posture']
    assert key_art.wanted_answers('key_art_frame', 'full', {'posture': 'standing'}) == ['surroundings']
    assert key_art.wanted_answers('key_art_frame', 'close', {}) == ['surroundings']
    assert key_art.wanted_answers('key_art_frame', 'presence', {}) == ['wind']
    assert key_art.wanted_answers('outfit_prompt', 'presence', {}) == ['wind']

def test_wanted_messages_covers_every_wanted_key_by_backtick_name():
    assert set(key_art.WANTED_MESSAGES) == {'wind', 'surroundings', 'posture'}
    assert '`posture`' in key_art.WANTED_MESSAGES['posture']
    assert '`wind`' in key_art.WANTED_MESSAGES['wind']
    assert '`surroundings`' in key_art.WANTED_MESSAGES['surroundings']

def test_surroundings_and_a_declared_condition_weave_into_a_story_frame():
    block = {'sheet': _sheet(), 'identity': 'X, an adult man of Human descent.', 'noun': 'man', 'camera': 'eye level · full-length, 35mm', 'condition_state': True}
    answers = {'shot': 'story', 'action': 'draws the blade the slightest measure, testing its balance', 'light_source': 'the hearth', 'light_trace': 'traces the pommel', 'surroundings': 'two guards drift back toward the wall', 'posture': 'standing', 'condition': 'a fresh tear along the sleeve'}
    ftype = key_art.frame_type(block['camera'], answers['shot'])
    assert key_art.wanted_answers('key_art_frame', ftype, answers) == []
    out = key_art.compose('key_art_frame', answers, block, 'rpg')
    assert 'two guards drift back toward the wall' in out.lower()
    assert 'a fresh tear along the sleeve' in out.lower()
    assert 'two guards' in key_art.answer_text(answers).lower()

def test_condition_is_dropped_without_a_declared_condition_state():
    block = {'sheet': _sheet(), 'identity': 'X, an adult man of Human descent.', 'noun': 'man', 'camera': 'eye level · full-length, 35mm'}
    answers = {'shot': 'story', 'action': 'draws the blade', 'light_source': 'the hearth', 'light_trace': 'traces the pommel', 'surroundings': 'two guards drift back toward the wall', 'condition': 'a fresh tear along the sleeve'}
    out = key_art.compose('key_art_frame', answers, block, 'rpg')
    assert 'a fresh tear along the sleeve' not in out

def test_a_detail_frame_can_still_name_its_surroundings():
    block = {'sheet': _sheet(), 'identity': 'X.', 'noun': 'man', 'camera': 'three-quarter front · hands-and-fabric detail, 50mm', 'detail_identity': 'the belt buckle'}
    answers = {'detail_subject': 'the belt buckle', 'detail': 'catches the light along its edge', 'light_source': 'the window', 'light_trace': 'traces the buckle', 'surroundings': 'the market noise carries in from the square'}
    out = key_art.compose('key_art_frame', answers, block, 'rpg')
    assert 'the market noise carries in from the square' in out.lower()

def test_close_frame_with_a_named_gaze_target_no_longer_forces_the_stare_lock():
    block = {'sheet': _sheet(), 'identity': 'X, an adult man of Human descent.', 'noun': 'man', 'camera': 'straight-on at eye level · head-and-shoulders, 50mm'}
    answers = {'action': 'holds still', 'light_source': 'the window', 'light_trace': 'traces the jaw', 'gaze': 'the distant treeline'}
    out = key_art.compose('key_art_frame', answers, block, 'rpg')
    assert 'level, steady' not in out
    assert 'eyes are fixed on the distant treeline' in out
    assert 'level, steady' not in key_art.expected_locks(block, answers, 'key_art_frame')

def test_close_frame_with_no_gaze_target_still_expects_the_stare_lock():
    block = {'sheet': _sheet(), 'identity': 'X, an adult man of Human descent.', 'noun': 'man', 'camera': 'straight-on at eye level · head-and-shoulders, 50mm'}
    answers = {'action': 'holds still', 'light_source': 'the window', 'light_trace': 'traces the jaw'}
    out = key_art.compose('key_art_frame', answers, block, 'rpg')
    assert 'level, steady' in out
    assert 'level, steady' in key_art.expected_locks(block, answers, 'key_art_frame')

def test_removed_words_reports_what_the_repair_passes_touched():
    assert key_art.removed_words('') == []
    assert key_art.removed_words(None) == []
    removed = key_art.removed_words('drifting sparks and forge smoke')
    assert removed

def test_an_older_sheet_still_composes_its_weapon_and_field_cleanly():
    block = {'sheet': _sheet(weapon='a heavy longsword', palette={'field': 'desaturated slate', 'accent': 'red'}), 'identity': 'X, an adult man.', 'noun': 'man', 'camera': ''}
    answers = {'hold': 'both hands on {weapon}', 'place': 'on a road', 'light_source': 'the sky', 'light_trace': 'traces the plate'}
    out = key_art.compose('outfit_prompt', answers, block, 'rpg')
    assert 'both hands on the heavy longsword' in out
    assert 'desaturated slate palette' in out and 'desaturated desaturated' not in out

def test_an_element_motion_is_not_flagged_for_the_age_the_repair_would_supply():
    sheet = key_art.normalise_sheet(_sheet(motif='kit'))
    assert not [p for p in key_art.sheet_problems(sheet, _EMPTY_OUTFIT, 'rpg') if 'removes' in p]

def test_a_kit_longer_than_six_is_cut_in_code():
    sheet = key_art.normalise_sheet(_sheet(kit={'full': [f'piece {i}' for i in range(9)], 'upper': ['u'], 'close': ['c']}))
    assert len(sheet['kit']['full']) == 6

def test_sheet_plate_and_editor_persist_with_conflict_protection(tmp_path, monkeypatch):
    import asyncio
    from fastapi import HTTPException
    from engine.core import db
    from engine.core.routes.cards import create_card, create_outfit, patch_outfit_key_art
    from engine.core.schemas import CardCreate, OutfitCreate
    from engine.core.services.jobs import JobPools
    from engine.core.providers.local import LocalWriter
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    conn = db.connect()
    card = create_card(CardCreate(category='rpg', name='Synthetic Knight', age=31), conn)
    outfit = create_outfit(card['id'], OutfitCreate(brief='A gold kit', color='Gold'), conn)
    sheet = _sheet(motif='sun oath', kit={'full': ['a gold-edged sun oath plate harness'], 'upper': ['a gold collar'], 'close': ['a gold collar']})
    answers = {'hold_kind': 'planted_beside', 'hold': 'both hands on a staff', 'wind': '', 'place': 'in a stone hall', 'light_source': 'a window', 'light_trace': 'traces the collar'}
    provider = LocalWriter(model='synthetic', base_url='http://unused.invalid', api_key='')
    calls = []

    async def chat(kind, system, user, **kwargs):
        calls.append((kind, kwargs.get('family')))
        return json.dumps(sheet if kind == 'outfit_key_art' else answers)
    monkeypatch.setattr(provider, '_chat', chat)
    pools = JobPools(provider, object())
    monkeypatch.setattr(pools, '_write', provider.write)
    stored = asyncio.run(pools._fresh_key_art(conn, outfit['id']))
    assert stored['kit']['full'] == sheet['kit']['full']
    row = dict(conn.execute('SELECT * FROM outfits WHERE id=?', (outfit['id'],)).fetchone())
    assert row['rev'] == outfit['rev']
    block = {'sheet': stored, 'identity': 'a 31-year-old adult woman', 'noun': 'woman', 'camera': ''}
    asyncio.run(pools._plate_write(conn, 'outfit_prompt', 'outfits', 'outfit', row, [], 'synthetic-hash', [{'age': 31}], 'rpg', extra={'key_art': block}))
    conn.commit()
    row = dict(conn.execute('SELECT * FROM outfits WHERE id=?', (outfit['id'],)).fetchone())
    assert row['prompt'].startswith('Premium fantasy key art, full-length portrait')
    assert 'gold-edged sun oath plate harness' in row['prompt']
    assert json.loads(row['key_art'])['anchor']['hold_kind'] == 'planted_beside'
    assert ('outfit_prompt', 'key_art_plate') in calls
    edited = patch_outfit_key_art(outfit['id'], {'base': row['key_art'], 'stare': 'calm, iron'}, conn)
    assert edited['key_art']['stare'] == 'calm, iron'
    assert edited['rev'] == row['rev']
    with pytest.raises(HTTPException) as conflict:
        patch_outfit_key_art(outfit['id'], {'base': row['key_art'], 'stare': 'level, steady'}, conn)
    assert conflict.value.status_code == 409
    conn.close()

def test_nonempty_sheet_faults_are_retained_after_one_retry(tmp_path, monkeypatch):
    import asyncio
    from engine.core import db
    from engine.core.routes.cards import create_card, create_outfit
    from engine.core.schemas import CardCreate, OutfitCreate
    from engine.core.services.jobs import JobPools
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    conn = db.connect()
    card = create_card(CardCreate(category='rpg', name='Synthetic Knight', age=31), conn)
    outfit = create_outfit(card['id'], OutfitCreate(brief='A kit'), conn)
    calls = []

    async def write(kind, context):
        calls.append(kind)
        return _sheet(motif='')
    pools = JobPools(object(), object())
    monkeypatch.setattr(pools, '_write', write)
    result = asyncio.run(pools._fresh_key_art(conn, outfit['id']))
    assert result['kit']['full'] == ['a kit']
    assert calls == ['outfit_key_art', 'outfit_key_art']
    conn.close()

def test_key_art_qualifies_at_every_rung_with_a_condition_layer_above_rung_1(tmp_path):
    from engine.core import db
    from engine.core.routes.cards import create_card, create_outfit
    from engine.core.routes.scenes import create_scene, put_cast, add_image
    from engine.core.schemas import CardCreate, OutfitCreate, SceneCreate, CastPut, CastMember, ImageCreate
    from engine.core.services import assembly, intensity
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    conn = db.connect()
    card = create_card(CardCreate(category='rpg', name='Synthetic Hero', age=31), conn)
    outfit = create_outfit(card['id'], OutfitCreate(brief='A kit'), conn)
    written = key_art.normalise_sheet(_sheet())
    conn.execute('UPDATE outfits SET key_art = ? WHERE id = ?', (json.dumps(written), outfit['id']))
    conn.commit()
    scene = create_scene(SceneCreate(category='rpg', title='Synthetic Journey', intensity=4), conn)
    put_cast(scene['id'], CastPut(base_rev=scene['rev'], cast=[CastMember(card_id=card['id'], outfit_id=outfit['id'])]), conn)
    image = add_image(scene['id'], ImageCreate(beat='A hall.'), conn, None)
    conn.execute('UPDATE images SET rung = 1 WHERE id = ?', (image['id'],))
    conn.commit()
    row = dict(conn.execute('SELECT * FROM images WHERE id = ?', (image['id'],)).fetchone())
    scene_row = dict(conn.execute('SELECT * FROM scenes WHERE id = ?', (scene['id'],)).fetchone())
    assert assembly.key_art_member(conn, scene_row, row) is not None
    layers_at_rung_1 = assembly.layers(conn, row)
    labels_1 = [l['label'] for l in layers_at_rung_1]
    assert 'PRODUCTION' not in labels_1 and 'CONDITION' not in labels_1
    assert any((l['label'] == 'KEY ART' for l in layers_at_rung_1))
    conn.execute('UPDATE images SET rung = 3 WHERE id = ?', (image['id'],))
    conn.commit()
    row = dict(conn.execute('SELECT * FROM images WHERE id = ?', (image['id'],)).fetchone())
    assert assembly.key_art_member(conn, scene_row, row) is not None
    layers_at_rung_3 = assembly.layers(conn, row)
    labels_3 = [l['label'] for l in layers_at_rung_3]
    assert 'PRODUCTION' not in labels_3
    condition = next((l for l in layers_at_rung_3 if l['label'] == 'CONDITION'))
    assert condition['text'] == intensity.rung(3, 'rpg')['wardrobe']
    assert condition['text']
    conn.close()

def test_condition_state_reaches_the_image_writer_context(tmp_path):
    from engine.core import db
    from engine.core.routes.cards import create_card, create_outfit
    from engine.core.routes.scenes import create_scene, put_cast, add_image
    from engine.core.schemas import CardCreate, OutfitCreate, SceneCreate, CastPut, CastMember, ImageCreate
    from engine.core.services.jobs import image_writer_context
    from engine.core.services import intensity
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    conn = db.connect()
    card = create_card(CardCreate(category='rpg', name='Synthetic Hero', age=31), conn)
    outfit = create_outfit(card['id'], OutfitCreate(brief='A kit'), conn)
    written = key_art.normalise_sheet(_sheet())
    conn.execute('UPDATE outfits SET key_art = ? WHERE id = ?', (json.dumps(written), outfit['id']))
    conn.commit()
    scene = create_scene(SceneCreate(category='rpg', title='Synthetic Journey', intensity=4), conn)
    put_cast(scene['id'], CastPut(base_rev=scene['rev'], cast=[CastMember(card_id=card['id'], outfit_id=outfit['id'])]), conn)
    image = add_image(scene['id'], ImageCreate(beat='A hall.'), conn, None)
    conn.execute('UPDATE images SET rung = 3 WHERE id = ?', (image['id'],))
    conn.commit()
    row = dict(conn.execute('SELECT * FROM images WHERE id = ?', (image['id'],)).fetchone())
    context = image_writer_context(conn, row)
    assert context['key_art']['condition_state'] == intensity.rung(3, 'rpg')['wardrobe']
    conn.close()

def test_a_joint_is_removed_only_when_it_is_smoked():
    from engine.core.services import prompt_repair
    for good in ('the bridge joints groan under the weight', 'her knee joints braced against the stone', 'sabatons glowing orange at the joints', 'torchlight catching the joints of her armour', 'the joints of the old bridge give way', "the hero's joints ache after the climb", 'holding the joint of the beam steady'):
        out, notes = prompt_repair.strip_substances(good)
        assert out == good and notes == [], (good, out, notes)
    for bad in ('a joint between her fingers', 'smoking a joint on the steps', 'passing the joint to her friend', 'rolling a joint at the table', 'a woman with a lit joint on the steps', 'a joint of weed on the table', 'a half-smoked joint by the window'):
        out, notes = prompt_repair.strip_substances(bad)
        assert notes and 'joint' not in out, (bad, out)

def test_a_setting_that_prints_no_age_is_never_handed_one():
    from engine.core.services import prompt_repair
    text, notes = prompt_repair.repair('A woman stands on the ridge with her sword drawn.', 'rpg')
    assert 'year-old' not in text and not any('age' in n for n in notes), (text, notes)
    text, notes = prompt_repair.repair('A woman stands on the ridge with her sword drawn.')
    assert '31-year-old adult woman' in text and 'supplied a stated adult age' in notes

def test_the_writer_neither_corrects_nor_prefixes_an_age_where_the_setting_prints_none(monkeypatch, capsys):
    import asyncio
    from engine.core.providers.local import LocalWriter
    provider = LocalWriter(model='synthetic', base_url='http://unused.invalid', api_key='')

    async def chat(kind, system, user, **kwargs):
        return json.dumps({'prompt': 'A 31-year-old adult woman stands on the ridge, her sword drawn against the storm.'})
    monkeypatch.setattr(provider, '_chat', chat)
    out = asyncio.run(provider.write('image_prompt', {'genre': 'rpg', 'subjects': [{'age': 21}], 'subject_noun': 'woman'}))
    assert 'year-old' not in out['prompt'], out['prompt']
    assert 'corrected stated age' not in capsys.readouterr().out
