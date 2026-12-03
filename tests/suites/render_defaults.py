""""""
from pathlib import Path
import sqlite3

import pytest

@pytest.fixture
def catalog(tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.core import genres
    genres.load()
    from server.studio_schema import install
    install(tmp_path / 'catalog.db')
    conn = sqlite3.connect(tmp_path / 'catalog.db')
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()

def test_rpg_offers_two_recipes_and_no_saved_choice(catalog):
    from engine.core.services import render_default
    assert [row['genre'] for row in render_default.listing(catalog)] == ['rpg']
    assert render_default.chosen(catalog, 'rpg') == ''

def test_a_style_the_theme_does_not_offer_is_refused(catalog):
    from engine.core.services import render_default
    with pytest.raises(ValueError, match="is not in the 'rpg' picker"):
        render_default.set_choice(catalog, 'rpg', 'no-such-style')
    with pytest.raises(ValueError, match='Unknown setting'):
        render_default.set_choice(catalog, 'no-such-theme', 'rpgv7.3')

def test_without_a_saved_choice_the_theme_default_renders(catalog):
    from engine.core import genres
    from engine.core.services import render_default
    for kind in genres.RECIPE_KINDS:
        assert render_default.default_recipe(catalog, 'rpg', kind) == genres.default_recipe('rpg', kind)

def test_a_style_above_cfg_one_is_refused_a_wide_canvas_and_an_action(monkeypatch, tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.farm import execution, website as resolver
    from engine.farm import recipe_source
    monkeypatch.setattr(recipe_source, '_recipe_for_ticket', lambda rid: {'id': rid, 'cfg': 3.5})
    wide = {'recipe_id': 'guided', 'width': 2112, 'height': 1184, 'actions': []}
    with pytest.raises(execution.ArmRefused, match='wider than tall'):
        resolver.refuse_where_no_arm('image_render', wide)
    acting = {'recipe_id': 'guided', 'width': 1184, 'height': 2112, 'actions': ['hold']}
    with pytest.raises(execution.ArmRefused, match='declared action'):
        resolver.refuse_where_no_arm('image_render', acting)
    resolver.refuse_where_no_arm('image_render', {'recipe_id': 'guided', 'width': 1184, 'height': 2112, 'actions': []})

def test_a_style_at_cfg_one_renders_any_canvas(monkeypatch, tmp_path):
    import engine
    engine.configure(data_dir=tmp_path, packages_dir=Path(__file__).resolve().parents[2] / 'packages')
    from engine.farm import execution, website as resolver
    from engine.farm import recipe_source
    monkeypatch.setattr(recipe_source, '_recipe_for_ticket', lambda rid: {'id': rid, 'cfg': 1.0})
    resolver.refuse_where_no_arm('image_render', {'recipe_id': 'plain', 'width': 2112, 'height': 1184, 'actions': ['hold']})
