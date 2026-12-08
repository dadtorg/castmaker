""""""
import sqlite3

import pytest

from server import studio_schema as schema

def test_install_is_idempotent_and_keeps_work(tmp_path):
    path = tmp_path / "studio" / "catalog.db"
    schema.install(path)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO app_settings VALUES ('example', 'retained', 'now')")
    schema.install(path)
    schema.verify(path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM app_settings").fetchone() == ("retained",)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT count(*) FROM cards").fetchone() == (0,)

def test_resume_after_empty_file_creation(tmp_path):
    path = tmp_path / "catalog.db"
    path.touch()
    schema.install(path)
    schema.verify(path)

def test_repair_recreates_missing_index_and_keeps_rows(tmp_path):
    path = tmp_path / "catalog.db"
    schema.install(path)
    with sqlite3.connect(path) as db:
        name = db.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL LIMIT 1").fetchone()[0]
        db.execute(f'DROP INDEX "{name}"')
        db.execute("INSERT INTO app_settings VALUES ('example', 'retained', 'now')")
    with pytest.raises(schema.CatalogError):
        schema.verify(path)
    schema.install(path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM app_settings").fetchone() == ("retained",)

def test_unknown_catalog_is_not_overwritten(tmp_path):
    path = tmp_path / "catalog.db"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE work(value TEXT)")
        db.execute("INSERT INTO work VALUES ('retained')")
    with pytest.raises(schema.CatalogError):
        schema.install(path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT value FROM work").fetchone() == ("retained",)

def test_catalog_symlink_refused(tmp_path):
    target = tmp_path / "private.db"
    target.write_text("retained")
    path = tmp_path / "catalog.db"
    path.symlink_to(target)
    with pytest.raises(schema.CatalogError):
        schema.install(path)
    assert target.read_text() == "retained"

def test_transaction_rollback_after_invalid_schema(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    original = schema.expected_objects()
    bad = tmp_path / "schema.sql"
    bad.write_text("CREATE TABLE work(value TEXT);\nINVALID STATEMENT;\n")
    monkeypatch.setattr(schema, "SCHEMA", bad)
    monkeypatch.setattr(schema, "expected_objects", lambda: original)
    with pytest.raises(schema.CatalogError):
        schema.install(path)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == []

def test_catalog_missing_table_is_not_silently_recreated(tmp_path):
    path = tmp_path / "catalog.db"
    schema.install(path)
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE app_settings")
    with pytest.raises(schema.CatalogError):
        schema.install(path)

@pytest.mark.parametrize('version', [1, 2])
def test_upgrade_keeps_work_and_verified_previous_version(tmp_path, version):
    path = tmp_path / 'catalog.db'
    with sqlite3.connect(path) as db:
        db.executescript(schema.SCHEMA.read_text())
        for number in range(2, version + 1):
            for statement in schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute(f'PRAGMA user_version = {version}')
        db.execute("INSERT INTO app_settings VALUES ('retained', 'value', 'now')")
    schema.install(path)
    backups = list(tmp_path.glob(f'catalog.db.v{version}-backup-*.sqlite3'))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as old:
        assert old.execute('PRAGMA user_version').fetchone()[0] == version
        assert old.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone()[0] == 'value'
        assert 'key_art' not in [r[1] for r in old.execute('PRAGMA table_info(outfits)')]
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == schema.VERSION
        assert 'casting' in [r[1] for r in db.execute('PRAGMA table_info(cards)')]
        assert 'deck_draws' in [r[1] for r in db.execute('PRAGMA table_info(images)')]
        assert db.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone()[0] == 'value'
        for table in ('outfits', 'scenes'):
            assert 'key_art' in [r[1] for r in db.execute(f'PRAGMA table_info({table})')]
    schema.install(path)
    assert list(tmp_path.glob(f'catalog.db.v{version}-backup-*.sqlite3')) == backups

def test_a_version_three_catalog_gains_the_deal_columns_and_keeps_its_work(tmp_path):
    path = tmp_path / 'catalog.db'
    with sqlite3.connect(path) as db:
        db.executescript(schema.SCHEMA.read_text())
        for number in range(2, 4):
            for statement in schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute('PRAGMA user_version = 3')
        db.execute("INSERT INTO app_settings VALUES ('retained', 'value', 'now')")
    schema.install(path)
    assert len(list(tmp_path.glob('catalog.db.v3-backup-*.sqlite3'))) == 1
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == schema.VERSION
        assert db.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone()[0] == 'value'
        columns = {table: [r[1] for r in db.execute(f'PRAGMA table_info({table})')] for table in ('cards', 'scenes', 'images')}
    assert {'casting', 'face_eyes', 'face_mouth'} <= set(columns['cards'])
    assert {'deal_salt', 'deck_draws'} <= set(columns['scenes'])
    assert {'frame_spec', 'deck_draws'} <= set(columns['images'])

def test_a_set_number_is_never_handed_out_twice_after_a_purge(tmp_path):
    path = tmp_path / 'catalog.db'
    schema.install(path)
    insert = "INSERT INTO scenes (id, category, created_at, updated_at) VALUES (?, 'rpg', 'now', 'now')"
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO app_settings VALUES ('scenes.set_no_floor', '100041', 'now')")
        db.execute(insert, ('scn_a',))
        assert db.execute("SELECT set_no FROM scenes WHERE id = 'scn_a'").fetchone()[0] == 100042
        db.execute("DELETE FROM app_settings WHERE key = 'scenes.set_no_floor'")
        db.execute(insert, ('scn_b',))
        assert db.execute("SELECT set_no FROM scenes WHERE id = 'scn_b'").fetchone()[0] == 100043
        db.execute("DELETE FROM scenes")
        db.execute(insert, ('scn_c',))
        assert db.execute("SELECT set_no FROM scenes WHERE id = 'scn_c'").fetchone()[0] == 100000

WORKSHOP_TABLES = ('lab_runs', 'lab_renders', 'minted_recipes', 'workshop_grids', 'workshop_cells')

def test_a_version_five_catalog_gains_the_workshop_tables_and_keeps_its_work(tmp_path):
    path = tmp_path / 'catalog.db'
    with sqlite3.connect(path) as db:
        db.executescript(schema.SCHEMA.read_text())
        for number in range(2, 6):
            for statement in schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute('PRAGMA user_version = 5')
        db.execute("INSERT INTO app_settings VALUES ('retained', 'value', 'now')")
        before = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not before & set(WORKSHOP_TABLES)
    schema.install(path)
    assert len(list(tmp_path.glob('catalog.db.v5-backup-*.sqlite3'))) == 1
    schema.verify(path)
    with sqlite3.connect(path) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == schema.VERSION
        assert db.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone()[0] == 'value'
        assert set(WORKSHOP_TABLES) <= {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []

def test_the_workshop_walls_hold_in_the_schema_itself(tmp_path):
    path = tmp_path / 'catalog.db'
    schema.install(path)
    stamp = '2026-01-01T00:00:00Z'
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys = ON')
        for scene, category in (('scn_a', 'one'), ('scn_b', 'two')):
            db.execute("INSERT INTO scenes (id, category, created_at, updated_at) VALUES (?, ?, ?, ?)", (scene, category, stamp, stamp))
            db.execute("INSERT INTO images (id, scene_id, created_at, updated_at) VALUES (?, ?, ?, ?)", (f'img_{scene}', scene, stamp, stamp))
        grid = "INSERT INTO workshop_grids (id, genre, scene_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?)"
        with pytest.raises(sqlite3.IntegrityError, match='category wall'):
            db.execute(grid, ('wsg_x', 'two', 'scn_a', stamp, stamp))
        db.execute(grid, ('wsg_a', 'one', 'scn_a', stamp, stamp))
        cell = "INSERT INTO workshop_cells (id, grid_id, image_id, column_key, created_at) VALUES (?, 'wsg_a', ?, ?, ?)"
        with pytest.raises(sqlite3.IntegrityError, match='workshop wall'):
            db.execute(cell, ('wsc_x', 'img_scn_b', 'c2', stamp))
        db.execute(cell, ('wsc_a', 'img_scn_a', 'c2', stamp))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(cell, ('wsc_dup', 'img_scn_a', 'c2', stamp))
        db.execute("INSERT INTO lab_runs (id, source_type, source_id, prompt, seed, created_at) VALUES ('lab_a', 'image', 'img_scn_a', 'p', 1, ?)", (stamp,))
        db.execute("INSERT INTO lab_renders (id, run_id, recipe_id, created_at) VALUES ('labr_a', 'lab_a', 'grid-a-c2', ?)", (stamp,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE workshop_cells SET column_key = 'site', lab_render_id = 'labr_a' WHERE id = 'wsc_a'")
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("UPDATE lab_renders SET state = 'unknown' WHERE id = 'labr_a'")
        minted = "INSERT INTO minted_recipes (id, genre, label, base_recipe_id, created_at) VALUES (?, 'one', 'x', ?, ?)"
        db.execute(minted, ('mint-first-1', 'base', stamp))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(minted, ('mint-second-2', 'mint-first-1', stamp))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(minted, ('plain-recipe', 'base', stamp))
        db.execute("DELETE FROM scenes WHERE id = 'scn_a'")
        assert db.execute("SELECT COUNT(*) FROM workshop_grids").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM workshop_cells").fetchone()[0] == 0

def test_a_version_ten_catalog_gains_prompt_rows_text_versions_and_places_and_keeps_its_work(tmp_path):
    path = tmp_path / 'catalog.db'
    stamp = '2026-01-01T00:00:00Z'
    with sqlite3.connect(path) as db:
        db.executescript(schema.SCHEMA.read_text())
        for number in range(2, 11):
            for statement in schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute('PRAGMA user_version = 10')
        db.execute("INSERT INTO scenes (id, category, created_at, updated_at) VALUES ('scn_a', 'one', ?, ?)", (stamp, stamp))
        db.execute("INSERT INTO images (id, scene_id, created_at, updated_at) VALUES ('img_a', 'scn_a', ?, ?)", (stamp, stamp))
        db.execute("INSERT INTO workshop_grids (id, genre, scene_id, title, created_at, updated_at) VALUES ('wsg_a', 'one', 'scn_a', 'kept', ?, ?)", (stamp, stamp))
        db.execute("INSERT INTO workshop_cells (id, grid_id, image_id, column_key, starred, created_at) VALUES ('wsc_a', 'wsg_a', 'img_a', 'c2', 1, ?)", (stamp,))
    schema.install(path)
    assert len(list(tmp_path.glob('catalog.db.v10-backup-*.sqlite3'))) == 1
    schema.verify(path)
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys = ON')
        assert db.execute('PRAGMA user_version').fetchone()[0] == schema.VERSION == 16
        assert db.execute("SELECT worn FROM images WHERE id = 'img_a'").fetchone() == ('',)
        assert db.execute('SELECT count(*) FROM scene_novels').fetchone() == (0,)
        assert db.execute("SELECT title FROM workshop_grids WHERE id = 'wsg_a'").fetchone() == ('kept',)
        assert db.execute("SELECT starred FROM workshop_cells WHERE id = 'wsc_a'").fetchone() == (1,)
        assert db.execute("SELECT set_variant FROM scenes WHERE id = 'scn_a'").fetchone() == ('',)
        assert 'card_id' not in [r[1] for r in db.execute('PRAGMA table_info(workshop_prompts)')]
        db.execute("INSERT INTO workshop_grids (id, genre, kind, created_at, updated_at) VALUES ('wsg_p', 'one', 'prompt', ?, ?)", (stamp, stamp))
        db.execute("INSERT INTO workshop_prompts (id, grid_id, typed, prompt, aspect_ratio, seed, created_at) VALUES ('wsp_a', 'wsg_p', 'a line', 'a line', '2:3', 7, ?)", (stamp,))
        db.execute("INSERT INTO workshop_cells (id, grid_id, image_id, column_key, created_at) VALUES ('wsc_p', 'wsg_p', 'wsp_a', 'c2', ?)", (stamp,))
        with pytest.raises(sqlite3.IntegrityError, match='workshop wall'):
            db.execute("INSERT INTO workshop_cells (id, grid_id, image_id, column_key, created_at) VALUES ('wsc_x', 'wsg_a', 'wsp_a', 'c2', ?)", (stamp,))
        with pytest.raises(sqlite3.IntegrityError, match='keeps its grid'):
            db.execute("UPDATE workshop_prompts SET grid_id = 'wsg_a' WHERE id = 'wsp_a'")
        db.execute("DELETE FROM workshop_prompts WHERE id = 'wsp_a'")
        assert db.execute("SELECT COUNT(*) FROM workshop_cells WHERE image_id = 'wsp_a'").fetchone()[0] == 0
        place = "INSERT INTO places (id, category, description, created_at, updated_at) VALUES (?, 'one', 'a quiet harbour', ?, ?)"
        db.execute(place, ('plc_a', stamp, stamp))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(place, ('plc_b', stamp, stamp))
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []


def test_a_version_fifteen_catalog_gains_frame_tags_that_leave_with_their_frame(tmp_path):
    path = tmp_path / 'catalog.db'
    stamp = '2026-01-01T00:00:00Z'
    with sqlite3.connect(path) as db:
        db.executescript(schema.SCHEMA.read_text())
        for number in range(2, 16):
            for statement in schema.MIGRATIONS[number]:
                db.execute(statement)
        db.execute('PRAGMA user_version = 15')
        db.execute("INSERT INTO app_settings VALUES ('retained', 'value', 'now')")
    schema.install(path)
    assert len(list(tmp_path.glob('catalog.db.v15-backup-*.sqlite3'))) == 1
    schema.verify(path)
    with sqlite3.connect(path) as db:
        db.execute('PRAGMA foreign_keys = ON')
        assert db.execute('PRAGMA user_version').fetchone()[0] == 16
        assert db.execute("SELECT value FROM app_settings WHERE key='retained'").fetchone() == ('value',)
        db.execute("INSERT INTO renders (id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, "
                   "width, height, file_path, created_at) VALUES ('ren_a', 'image', 'img_a', 1, '', 'stub', 1, 64, 80, "
                   "'renders/a.png', ?)", (stamp,))
        db.execute("INSERT INTO render_tags (render_id, tags, created_at) VALUES ('ren_a', '{\"light\": \"window\"}', ?)", (stamp,))
        with pytest.raises(sqlite3.IntegrityError):
            db.execute("INSERT INTO render_tags (render_id, tags, created_at) VALUES ('ren_b', '[]', ?)", (stamp,))
        db.execute("DELETE FROM renders WHERE id = 'ren_a'")
        assert db.execute('SELECT count(*) FROM render_tags').fetchone() == (0,)
