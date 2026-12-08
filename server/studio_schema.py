""""""
from __future__ import annotations

import sqlite3
import uuid
from pathlib import Path

SCHEMA = Path(__file__).with_suffix(".sql")
VERSION = 16
MIGRATIONS = {
    16: (
         "CREATE TABLE render_tags ( render_id TEXT PRIMARY KEY REFERENCES renders (id) ON DELETE CASCADE, tags TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(tags) AND json_type(tags) = 'object'), invalid TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(invalid) AND json_type(invalid) = 'array'), model TEXT NOT NULL DEFAULT '', prompt_sha TEXT NOT NULL DEFAULT '', cost_usd REAL NOT NULL DEFAULT 0, error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL )",
    ),
    15: (
         "CREATE TABLE scene_novels ( id TEXT PRIMARY KEY, scene_id TEXT NOT NULL REFERENCES scenes(id) ON DELETE CASCADE, model TEXT NOT NULL DEFAULT '', reference TEXT NOT NULL DEFAULT '', title TEXT NOT NULL DEFAULT '', intro TEXT NOT NULL DEFAULT '', scenes TEXT NOT NULL DEFAULT '[]', raw TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL )",
         'CREATE INDEX idx_scene_novels_scene ON scene_novels (scene_id, created_at)',
         "ALTER TABLE images ADD COLUMN worn TEXT NOT NULL DEFAULT ''",
    ),
    14: (
         "CREATE TABLE places ( id TEXT PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', description TEXT NOT NULL, source_scene_id TEXT, archived INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, rev INTEGER NOT NULL DEFAULT 1 )",
         'CREATE INDEX idx_places_category ON places (category, archived, created_at)',
         'CREATE UNIQUE INDEX ux_places_text ON places (category, description)',
    ),
    13: (
         "ALTER TABLE scenes ADD COLUMN set_variant TEXT NOT NULL DEFAULT ''",
    ),
    12: (
         'CREATE TABLE _workshop_prompts_hold AS SELECT * FROM workshop_prompts',
         'DROP TABLE workshop_prompts',
         "CREATE TABLE workshop_prompts ( id TEXT PRIMARY KEY CHECK (id GLOB 'wsp_?*'), grid_id TEXT NOT NULL REFERENCES workshop_grids (id) ON DELETE CASCADE, typed TEXT NOT NULL CHECK (length(trim(typed)) > 0), prompt TEXT NOT NULL CHECK (length(trim(prompt)) > 0), repair_notes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(repair_notes) AND json_type(repair_notes) = 'array'), aspect_ratio TEXT NOT NULL CHECK (length(aspect_ratio) > 0), seed INTEGER NOT NULL, spec TEXT CHECK (spec IS NULL OR (json_valid(spec) AND json_type(spec) = 'object')), created_at TEXT NOT NULL )",
         'INSERT INTO workshop_prompts (id, grid_id, typed, prompt, repair_notes, aspect_ratio, seed, spec, created_at) SELECT id, grid_id, typed, prompt, repair_notes, aspect_ratio, seed, spec, created_at FROM _workshop_prompts_hold',
         'DROP TABLE _workshop_prompts_hold',
         'CREATE INDEX idx_workshop_prompts_grid ON workshop_prompts (grid_id, created_at)',
         "CREATE TRIGGER trg_workshop_prompts_keep_grid BEFORE UPDATE OF grid_id ON workshop_prompts BEGIN SELECT RAISE(ABORT, 'a typed-prompt row keeps its grid'); END",
         'CREATE TRIGGER trg_workshop_cells_prompt_gone AFTER DELETE ON workshop_prompts BEGIN DELETE FROM workshop_cells WHERE image_id = OLD.id; END',
    ),
    11: (
         'CREATE TABLE _workshop_grids_hold AS SELECT * FROM workshop_grids',
         'CREATE TABLE _workshop_cells_hold AS SELECT * FROM workshop_cells',
         'DROP TABLE workshop_cells',
         'DROP TABLE workshop_grids',
         "CREATE TABLE workshop_grids ( id TEXT PRIMARY KEY, genre TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'set' CHECK (kind IN ('set', 'card', 'outfit', 'prompt')), scene_id TEXT REFERENCES scenes (id) ON DELETE CASCADE, title TEXT NOT NULL DEFAULT '', row_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(row_ids) AND json_type(row_ids) = 'array'), pool_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(pool_ids) AND json_type(pool_ids) = 'array'), column_defs TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(column_defs) AND json_type(column_defs) = 'array'), created_at TEXT NOT NULL, updated_at TEXT NOT NULL, archived_at TEXT, CHECK ((kind = 'set') = (scene_id IS NOT NULL)) )",
         'INSERT INTO workshop_grids (id, genre, kind, scene_id, title, row_ids, pool_ids, column_defs, created_at, updated_at, archived_at) SELECT id, genre, kind, scene_id, title, row_ids, pool_ids, column_defs, created_at, updated_at, archived_at FROM _workshop_grids_hold',
         'CREATE INDEX idx_workshop_grids_genre ON workshop_grids (genre, archived_at, updated_at)',
         "CREATE TABLE workshop_cells ( id TEXT PRIMARY KEY, grid_id TEXT NOT NULL REFERENCES workshop_grids (id) ON DELETE CASCADE, image_id TEXT NOT NULL, column_key TEXT NOT NULL CHECK (length(column_key) > 0), lab_render_id TEXT REFERENCES lab_renders (id) ON DELETE SET NULL, starred INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0, 1)), discarded_at TEXT, created_at TEXT NOT NULL, UNIQUE (grid_id, image_id, column_key), CHECK (column_key <> 'site' OR lab_render_id IS NULL) )",
         'INSERT INTO workshop_cells (id, grid_id, image_id, column_key, lab_render_id, starred, discarded_at, created_at) SELECT id, grid_id, image_id, column_key, lab_render_id, starred, discarded_at, created_at FROM _workshop_cells_hold',
         'CREATE INDEX idx_workshop_cells_grid ON workshop_cells (grid_id, column_key)',
         'DROP TABLE _workshop_cells_hold',
         'DROP TABLE _workshop_grids_hold',
         "CREATE TABLE workshop_prompts ( id TEXT PRIMARY KEY CHECK (id GLOB 'wsp_?*'), grid_id TEXT NOT NULL REFERENCES workshop_grids (id) ON DELETE CASCADE, card_id TEXT NOT NULL REFERENCES cards (id) ON DELETE CASCADE, typed TEXT NOT NULL CHECK (length(trim(typed)) > 0), prompt TEXT NOT NULL CHECK (length(trim(prompt)) > 0), repair_notes TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(repair_notes) AND json_type(repair_notes) = 'array'), aspect_ratio TEXT NOT NULL CHECK (length(aspect_ratio) > 0), seed INTEGER NOT NULL, spec TEXT CHECK (spec IS NULL OR (json_valid(spec) AND json_type(spec) = 'object')), created_at TEXT NOT NULL )",
         'CREATE INDEX idx_workshop_prompts_grid ON workshop_prompts (grid_id, created_at)',
         "CREATE TRIGGER trg_workshop_prompts_category_wall BEFORE INSERT ON workshop_prompts WHEN (SELECT category FROM cards WHERE id = NEW.card_id) IS NOT (SELECT genre FROM workshop_grids WHERE id = NEW.grid_id) BEGIN SELECT RAISE(ABORT, 'category wall: a typed-prompt row and its grid belong to different settings'); END",
         "CREATE TRIGGER trg_workshop_prompts_category_wall_upd BEFORE UPDATE OF card_id, grid_id ON workshop_prompts BEGIN SELECT RAISE(ABORT, 'a typed-prompt row keeps its model and its grid'); END",
         "CREATE TRIGGER trg_workshop_grids_category_wall_ins BEFORE INSERT ON workshop_grids WHEN NEW.scene_id IS NOT NULL AND (SELECT category FROM scenes WHERE id = NEW.scene_id) IS NOT NEW.genre BEGIN SELECT RAISE(ABORT, 'category wall: workshop grid and its set belong to different categories'); END",
         "CREATE TRIGGER trg_workshop_grids_category_wall_upd BEFORE UPDATE OF genre, scene_id ON workshop_grids WHEN NEW.scene_id IS NOT NULL AND (SELECT category FROM scenes WHERE id = NEW.scene_id) IS NOT NEW.genre BEGIN SELECT RAISE(ABORT, 'category wall: workshop grid and its set belong to different categories'); END",
         "CREATE TRIGGER trg_workshop_cells_set_wall BEFORE INSERT ON workshop_cells WHEN NOT EXISTS ( SELECT 1 FROM workshop_grids g WHERE g.id = NEW.grid_id AND ( (g.kind = 'set' AND g.scene_id = (SELECT scene_id FROM images WHERE id = NEW.image_id)) OR (g.kind = 'card' AND g.genre = (SELECT category FROM cards WHERE id = NEW.image_id)) OR (g.kind = 'outfit' AND g.genre = (SELECT c.category FROM outfits o JOIN cards c ON c.id = o.card_id WHERE o.id = NEW.image_id)) OR EXISTS (SELECT 1 FROM workshop_prompts p WHERE p.id = NEW.image_id AND p.grid_id = g.id))) BEGIN SELECT RAISE(ABORT, 'workshop wall: a cell''s row belongs to another set or setting'); END",
         'CREATE TRIGGER trg_workshop_cells_prompt_gone AFTER DELETE ON workshop_prompts BEGIN DELETE FROM workshop_cells WHERE image_id = OLD.id; END',
    ),

    10: ("CREATE TABLE _workshop_grids_hold AS SELECT * FROM workshop_grids",
         "CREATE TABLE _workshop_cells_hold AS SELECT * FROM workshop_cells",
         "DROP TABLE workshop_cells",
         "DROP TABLE workshop_grids",
         "CREATE TABLE workshop_grids ("
         "id TEXT PRIMARY KEY, "
         "genre TEXT NOT NULL, "
         "kind TEXT NOT NULL DEFAULT 'set' CHECK (kind IN ('set', 'card', 'outfit')), "
         "scene_id TEXT REFERENCES scenes (id) ON DELETE CASCADE, "
         "title TEXT NOT NULL DEFAULT '', "
         "row_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(row_ids) AND json_type(row_ids) = 'array'), "
         "pool_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(pool_ids) AND json_type(pool_ids) = 'array'), "
         "column_defs TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(column_defs) AND json_type(column_defs) = 'array'), "
         "created_at TEXT NOT NULL, "
         "updated_at TEXT NOT NULL, "
         "archived_at TEXT, "
         "CHECK ((kind = 'set') = (scene_id IS NOT NULL)))",
         "INSERT INTO workshop_grids (id, genre, kind, scene_id, title, row_ids, column_defs, created_at, updated_at, archived_at) "
         "SELECT id, genre, 'set', scene_id, title, row_ids, column_defs, created_at, updated_at, archived_at FROM _workshop_grids_hold",
         "CREATE INDEX idx_workshop_grids_genre ON workshop_grids (genre, archived_at, updated_at)",
         "CREATE TABLE workshop_cells ("
         "id TEXT PRIMARY KEY, "
         "grid_id TEXT NOT NULL REFERENCES workshop_grids (id) ON DELETE CASCADE, "
         "image_id TEXT NOT NULL, "
         "column_key TEXT NOT NULL CHECK (length(column_key) > 0), "
         "lab_render_id TEXT REFERENCES lab_renders (id) ON DELETE SET NULL, "
         "starred INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0, 1)), "
         "discarded_at TEXT, "
         "created_at TEXT NOT NULL, "
         "UNIQUE (grid_id, image_id, column_key), "
         "CHECK (column_key <> 'site' OR lab_render_id IS NULL))",
         "INSERT INTO workshop_cells (id, grid_id, image_id, column_key, lab_render_id, starred, discarded_at, created_at) "
         "SELECT id, grid_id, image_id, column_key, lab_render_id, starred, discarded_at, created_at FROM _workshop_cells_hold",
         "CREATE INDEX idx_workshop_cells_grid ON workshop_cells (grid_id, column_key)",
         "DROP TABLE _workshop_cells_hold",
         "DROP TABLE _workshop_grids_hold",
         "CREATE TRIGGER trg_workshop_grids_category_wall_ins BEFORE INSERT ON workshop_grids "
         "WHEN NEW.scene_id IS NOT NULL AND (SELECT category FROM scenes WHERE id = NEW.scene_id) IS NOT NEW.genre "
         "BEGIN SELECT RAISE(ABORT, 'category wall: workshop grid and its set belong to different categories'); END",
         "CREATE TRIGGER trg_workshop_grids_category_wall_upd BEFORE UPDATE OF genre, scene_id ON workshop_grids "
         "WHEN NEW.scene_id IS NOT NULL AND (SELECT category FROM scenes WHERE id = NEW.scene_id) IS NOT NEW.genre "
         "BEGIN SELECT RAISE(ABORT, 'category wall: workshop grid and its set belong to different categories'); END",
         "CREATE TRIGGER trg_workshop_cells_set_wall BEFORE INSERT ON workshop_cells "
         "WHEN NOT EXISTS (SELECT 1 FROM workshop_grids g WHERE g.id = NEW.grid_id AND ("
         "(g.kind = 'set' AND g.scene_id = (SELECT scene_id FROM images WHERE id = NEW.image_id)) "
         "OR (g.kind = 'card' AND g.genre = (SELECT category FROM cards WHERE id = NEW.image_id)) "
         "OR (g.kind = 'outfit' AND g.genre = (SELECT c.category FROM outfits o JOIN cards c ON c.id = o.card_id WHERE o.id = NEW.image_id)))) "
         "BEGIN SELECT RAISE(ABORT, 'workshop wall: a cell''s row belongs to another set or setting'); END",
         "CREATE TRIGGER trg_workshop_cells_image_gone AFTER DELETE ON images "
         "BEGIN DELETE FROM workshop_cells WHERE image_id = OLD.id; END",
         "CREATE TRIGGER trg_workshop_cells_card_gone AFTER DELETE ON cards "
         "BEGIN DELETE FROM workshop_cells WHERE image_id = OLD.id; END",
         "CREATE TRIGGER trg_workshop_cells_outfit_gone AFTER DELETE ON outfits "
         "BEGIN DELETE FROM workshop_cells WHERE image_id = OLD.id; END"),
    9: ("ALTER TABLE images ADD COLUMN head_off INTEGER NOT NULL DEFAULT 0",),
    8: ("CREATE TABLE workshop_column_history ("
        "id TEXT PRIMARY KEY CHECK (id GLOB 'wch_?*'), "
        "genre TEXT NOT NULL CHECK (length(genre) > 0), "
        "change TEXT NOT NULL CHECK (json_valid(change) AND json_type(change) = 'object' AND change <> '{}'), "
        "label TEXT NOT NULL DEFAULT '', "
        "base_recipe_id TEXT NOT NULL DEFAULT '', "
        "created_at TEXT NOT NULL, "
        "last_used_at TEXT NOT NULL, "
        "UNIQUE (genre, change))",
        "CREATE INDEX idx_workshop_column_history_genre ON workshop_column_history (genre, last_used_at)"),

    7: ("DROP TRIGGER trg_scenes_set_no_ins",
        "CREATE TRIGGER trg_scenes_set_no_ins\n"
        "AFTER INSERT ON scenes\n"
        "WHEN NEW.set_no IS NULL\n"
        "BEGIN\n"
        "  UPDATE scenes\n"
        "     SET set_no = MAX(\n"
        "           (SELECT COALESCE(MAX(set_no), 99999) FROM scenes),\n"
        "           COALESCE((SELECT CAST(value AS INTEGER) FROM app_settings\n"
        "                      WHERE key = 'scenes.set_no_floor'), 99999)\n"
        "         ) + 1\n"
        "   WHERE id = NEW.id;\n"
        "END"),
    6: ("CREATE TABLE lab_runs ("
        "id TEXT PRIMARY KEY, "
        "source_type TEXT NOT NULL CHECK (source_type IN ('card', 'outfit', 'image')), "
        "source_id TEXT NOT NULL, "
        "source_label TEXT NOT NULL DEFAULT '', "
        "prompt TEXT NOT NULL, "
        "negative_prompt TEXT NOT NULL DEFAULT '', "
        "aspect_ratio TEXT NOT NULL DEFAULT '3:4', "
        "seed INTEGER NOT NULL, "
        "master_recipe TEXT NOT NULL DEFAULT '', "
        "created_at TEXT NOT NULL, "
        "master_render_path TEXT NOT NULL DEFAULT '', "
        "master_prompt TEXT NOT NULL DEFAULT '', "
        "master_seed INTEGER, "
        "master_provider TEXT NOT NULL DEFAULT '')",
        "CREATE INDEX idx_lab_runs_source ON lab_runs (source_type, source_id, created_at)",
        "CREATE TABLE lab_renders ("
        "id TEXT PRIMARY KEY, "
        "run_id TEXT NOT NULL REFERENCES lab_runs (id) ON DELETE CASCADE, "
        "recipe_id TEXT NOT NULL, "
        "engine TEXT NOT NULL DEFAULT '', "
        "state TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'error')), "
        "provider TEXT NOT NULL DEFAULT '', "
        "seed INTEGER, "
        "width INTEGER, "
        "height INTEGER, "
        "file_path TEXT, "
        "error TEXT, "
        "created_at TEXT NOT NULL, "
        "finished_at TEXT, "
        "execution TEXT NOT NULL DEFAULT '{}', "
        "UNIQUE (run_id, recipe_id))",
        "CREATE INDEX idx_lab_renders_run ON lab_renders (run_id)",
        "CREATE TABLE minted_recipes ("
        "id TEXT PRIMARY KEY CHECK (id GLOB 'mint-?*'), "
        "genre TEXT NOT NULL CHECK (length(genre) > 0), "
        "label TEXT NOT NULL CHECK (length(trim(label)) BETWEEN 1 AND 80), "
        "base_recipe_id TEXT NOT NULL CHECK (length(base_recipe_id) > 0 AND base_recipe_id NOT GLOB 'mint-*'), "
        "change TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(change) AND json_type(change) = 'object'), "
        "source TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(source) AND json_type(source) = 'object'), "
        "created_at TEXT NOT NULL, "
        "archived_at TEXT)",
        "CREATE INDEX idx_minted_recipes_genre ON minted_recipes (genre, archived_at, created_at)",
        "CREATE TABLE workshop_grids ("
        "id TEXT PRIMARY KEY, "
        "genre TEXT NOT NULL, "
        "scene_id TEXT NOT NULL REFERENCES scenes (id) ON DELETE CASCADE, "
        "title TEXT NOT NULL DEFAULT '', "
        "row_ids TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(row_ids) AND json_type(row_ids) = 'array'), "
        "column_defs TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(column_defs) AND json_type(column_defs) = 'array'), "
        "created_at TEXT NOT NULL, "
        "updated_at TEXT NOT NULL, "
        "archived_at TEXT)",
        "CREATE INDEX idx_workshop_grids_genre ON workshop_grids (genre, archived_at, updated_at)",
        "CREATE TABLE workshop_cells ("
        "id TEXT PRIMARY KEY, "
        "grid_id TEXT NOT NULL REFERENCES workshop_grids (id) ON DELETE CASCADE, "
        "image_id TEXT NOT NULL REFERENCES images (id) ON DELETE CASCADE, "
        "column_key TEXT NOT NULL CHECK (length(column_key) > 0), "
        "lab_render_id TEXT REFERENCES lab_renders (id) ON DELETE SET NULL, "
        "starred INTEGER NOT NULL DEFAULT 0 CHECK (starred IN (0, 1)), "
        "discarded_at TEXT, "
        "created_at TEXT NOT NULL, "
        "UNIQUE (grid_id, image_id, column_key), "
        "CHECK (column_key <> 'site' OR lab_render_id IS NULL))",
        "CREATE INDEX idx_workshop_cells_grid ON workshop_cells (grid_id, column_key)",
        "CREATE TRIGGER trg_workshop_grids_category_wall_ins BEFORE INSERT ON workshop_grids "
        "WHEN (SELECT category FROM scenes WHERE id = NEW.scene_id) IS NOT NEW.genre "
        "BEGIN SELECT RAISE(ABORT, 'category wall: workshop grid and its set belong to different categories'); END",
        "CREATE TRIGGER trg_workshop_grids_category_wall_upd BEFORE UPDATE OF genre, scene_id ON workshop_grids "
        "WHEN (SELECT category FROM scenes WHERE id = NEW.scene_id) IS NOT NEW.genre "
        "BEGIN SELECT RAISE(ABORT, 'category wall: workshop grid and its set belong to different categories'); END",
        "CREATE TRIGGER trg_workshop_cells_set_wall BEFORE INSERT ON workshop_cells "
        "WHEN (SELECT scene_id FROM images WHERE id = NEW.image_id) "
        "IS NOT (SELECT scene_id FROM workshop_grids WHERE id = NEW.grid_id) "
        "BEGIN SELECT RAISE(ABORT, 'workshop wall: a cell''s frame belongs to another set'); END"),
    5: ("DROP TRIGGER IF EXISTS trg_scenes_set_no_ins",
        "CREATE TRIGGER trg_scenes_set_no_ins AFTER INSERT ON scenes WHEN NEW.set_no IS NULL BEGIN "
        "UPDATE scenes SET set_no = MAX((SELECT COALESCE(MAX(set_no), 99999) FROM scenes), "
        "COALESCE((SELECT CAST(value AS INTEGER) FROM app_settings WHERE key = 'scenes.set_no_floor'), 99999)) + 1 "
        "WHERE id = NEW.id; END"),
    4: ("ALTER TABLE scenes ADD COLUMN deal_salt INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE cards ADD COLUMN face_eyes TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE cards ADD COLUMN face_mouth TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE images ADD COLUMN frame_spec TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(frame_spec) AND json_type(frame_spec) = 'object')",
        "ALTER TABLE scenes ADD COLUMN deck_draws TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(deck_draws) AND json_type(deck_draws) = 'object')",
        "ALTER TABLE images ADD COLUMN deck_draws TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(deck_draws) AND json_type(deck_draws) = 'object')",
        "ALTER TABLE cards ADD COLUMN casting TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(casting) AND json_type(casting) = 'object')"),
    3: ("ALTER TABLE outfits ADD COLUMN key_art TEXT NOT NULL DEFAULT '{}'",
        "ALTER TABLE scenes ADD COLUMN key_art TEXT NOT NULL DEFAULT '{}'"),
    2: ("ALTER TABLE images ADD COLUMN wearing TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE scenes ADD COLUMN emotional_reach TEXT NOT NULL DEFAULT ''"),
}

class CatalogError(RuntimeError):
    """"""

def _objects(connection: sqlite3.Connection) -> dict[tuple[str, str], str]:
    return {(kind, name): " ".join(sql.split()).rstrip(";")
            for kind, name, sql in connection.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'")}

def expected_objects(version: int = VERSION) -> dict[tuple[str, str], str]:
    with sqlite3.connect(":memory:") as reference:
        reference.executescript(SCHEMA.read_text(encoding="utf-8"))
        for number in range(2, version + 1):
            for statement in MIGRATIONS[number]:
                reference.execute(statement)
        return _objects(reference)

def verify(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise CatalogError("Install RPG to prepare your Studio catalog.")
    try:
        with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2) as connection:
            if connection.execute("PRAGMA user_version").fetchone()[0] != VERSION:
                raise CatalogError("This catalog needs a compatible Castmaker version. Your work has been kept.")
            actual = _objects(connection)
            if any(actual.get(key) != sql for key, sql in expected_objects().items()):
                raise CatalogError("The catalog structure needs repair. Your work has been kept.")
            if connection.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise CatalogError("The catalog needs recovery from a backup. Your current files have been kept.")
    except sqlite3.Error:
        raise CatalogError("The catalog could not be checked. Close other Castmaker instances and retry.") from None

def install(path: Path) -> None:
    """"""
    if path.is_symlink():
        raise CatalogError("The catalog must be a regular file. Your existing files have been kept.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    connection = sqlite3.connect(path, timeout=5)
    try:
        path.chmod(0o600)
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("BEGIN IMMEDIATE")
        current = _objects(connection)
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        wanted = expected_objects()
        if not current and version == 0:

            statement = ""
            for line in SCHEMA.read_text(encoding="utf-8").splitlines(keepends=True):
                statement += line
                if sqlite3.complete_statement(statement):
                    connection.execute(statement)
                    statement = ""
            for number in range(2, VERSION + 1):
                for statement in MIGRATIONS[number]:
                    connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {VERSION}")
        elif 1 <= version < VERSION:
            previous = expected_objects(version)
            if any(current.get(key) != sql for key, sql in previous.items()):
                raise CatalogError("The previous catalog schema is not recognized; restore a compatible backup")
            backup = path.with_name(path.name + f'.v{version}-backup-' + uuid.uuid4().hex + '.sqlite3')

            with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as reader:
                with sqlite3.connect(backup) as saved:
                    reader.backup(saved)
            backup.chmod(0o600)
            with sqlite3.connect(backup.resolve().as_uri() + "?mode=ro", uri=True) as saved:
                if (saved.execute("PRAGMA quick_check").fetchone()[0] != 'ok'
                        or saved.execute("PRAGMA user_version").fetchone()[0] != version
                        or _objects(saved) != current):
                    raise CatalogError("Catalog backup verification failed; migration has not run")
            for number in range(version + 1, VERSION + 1):
                for statement in MIGRATIONS[number]:
                    connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {VERSION}")
        elif version == VERSION:
            for (kind, name), sql in wanted.items():
                actual = current.get((kind, name))
                if actual == sql:
                    continue
                if actual is None and kind in {"index", "trigger"}:
                    connection.execute(sql)
                else:
                    raise CatalogError("The catalog needs a compatible repair. Your work has been kept.")
        else:
            raise CatalogError("An unrecognized catalog already exists. Your work has been kept.")
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise CatalogError("The catalog could not be prepared. Check free space and close other Castmaker instances, then retry.") from None
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()
    verify(path)
