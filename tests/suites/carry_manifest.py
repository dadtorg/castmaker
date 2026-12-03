""""""
from __future__ import annotations

from pathlib import Path

import pytest

@pytest.fixture
def schema(tmp_path):
    """"""
    import sqlite3

    import engine
    from server.studio_schema import install

    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages',
                     comfy_endpoint=lambda: (_ for _ in ()).throw(AssertionError('No external providers')))
    install(tmp_path / 'catalog.db')
    conn = sqlite3.connect(tmp_path / 'catalog.db')
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()

def _columns(conn, table: str) -> set[str]:
    return {row['name'] for row in conn.execute(f'PRAGMA table_info({table})')}

@pytest.mark.parametrize('table', ['cards', 'outfits', 'scenes', 'images', 'story_beats', 'locations'])
def test_every_column_has_an_answer(schema, table):
    """"""
    from engine.core.services import carry_manifest
    answered = set(carry_manifest.BY_TABLE[table])
    actual = _columns(schema, table)
    assert not actual - answered, (
        f'{table}: no carry answer for {sorted(actual - answered)} — add a line to '
        'engine/core/services/carry_manifest.py saying whether it TRAVELS, COPIES, '
        'is FRESH on arrival, is RETIRED, or is REMAPPED')

@pytest.mark.parametrize('table', ['cards', 'outfits', 'scenes', 'images', 'story_beats', 'locations'])
def test_the_manifest_names_no_column_that_does_not_exist(schema, table):
    from engine.core.services import carry_manifest
    answered = set(carry_manifest.BY_TABLE[table])
    actual = _columns(schema, table)
    assert not answered - actual, (
        f'{table}: manifest answers for {sorted(answered - actual)}, which the schema does not have')

def test_travels_and_the_import_agree_in_both_directions(schema):
    """"""
    from engine.core.services import carry_manifest, dropin_map
    pairs = [
        ('cards', dropin_map.CARD_COLUMNS),
        ('outfits', dropin_map.OUTFIT_COLUMNS),
        ('scenes', dropin_map.SCENE_COLUMNS),
        ('images', dropin_map.IMAGE_COLUMNS),
        ('story_beats', dropin_map.STORY_BEAT_COLUMNS),
        ('locations', dropin_map.LOCATION_COLUMNS),
    ]
    for table, columns in pairs:
        manifest = carry_manifest.BY_TABLE[table]
        claimed = {name for name, verdict in manifest.items() if verdict == carry_manifest.TRAVELS}
        wired = set(columns)
        assert claimed == wired, (
            f'{table}: manifest says these travel and the import does not carry them: '
            f'{sorted(claimed - wired)}; the import carries these and the manifest does '
            f'not say they travel: {sorted(wired - claimed)}')

def test_every_remapped_reference_is_one_the_import_repoints(schema):
    """"""
    from engine.core.services import carry_manifest, dropin_map
    remapped = {name for name, verdict in carry_manifest.IMAGES.items() if verdict == carry_manifest.REMAPPED}
    assert remapped == set(dropin_map.IMAGE_REFERENCES)
