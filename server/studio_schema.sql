-- Castden Studio catalog, schema version 1.
-- Tables are created only during explicit RPG installation.

CREATE TABLE app_settings (
  key        TEXT PRIMARY KEY,
  value      TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE "cards" (
  id          TEXT PRIMARY KEY,
  category    TEXT NOT NULL CHECK (category <> ''),
  name        TEXT NOT NULL,
  age         INTEGER,                      
  look        TEXT NOT NULL DEFAULT '',     
  hair        TEXT NOT NULL DEFAULT '',
  build       TEXT NOT NULL DEFAULT '',
  anchor      TEXT NOT NULL DEFAULT '',     
  brief       TEXT NOT NULL DEFAULT '',
  tags        TEXT NOT NULL DEFAULT '[]',   
  archived    INTEGER NOT NULL DEFAULT 0,
  rev         INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  bust            TEXT NOT NULL DEFAULT '',
  char_class      TEXT NOT NULL DEFAULT '',
  prompt          TEXT NOT NULL DEFAULT '',
  negative_prompt TEXT NOT NULL DEFAULT '',
  prompt_hash     TEXT NOT NULL DEFAULT '',
  recipe_id       TEXT NOT NULL DEFAULT '',
  heritage        TEXT NOT NULL DEFAULT '',
  hair_color      TEXT NOT NULL DEFAULT '',
  hair_length     TEXT NOT NULL DEFAULT '',
  hair_cut        TEXT NOT NULL DEFAULT '',
  tweak           TEXT NOT NULL DEFAULT '',
  hair_texture    TEXT NOT NULL DEFAULT '',
  hair_fringe     TEXT NOT NULL DEFAULT '',
  hair_worn       TEXT NOT NULL DEFAULT '',
  soul            TEXT NOT NULL DEFAULT '',
  wardrobe        TEXT NOT NULL DEFAULT '',
  setting         TEXT NOT NULL DEFAULT '',
  mechanics       TEXT NOT NULL DEFAULT '', gender TEXT NOT NULL DEFAULT '', face_silhouette TEXT NOT NULL DEFAULT '', face_jaw        TEXT NOT NULL DEFAULT '', face_nose       TEXT NOT NULL DEFAULT '', face_mark       TEXT NOT NULL DEFAULT '', face_hardware   TEXT NOT NULL DEFAULT '', groom TEXT NOT NULL DEFAULT '', prompt_fields_hash TEXT NOT NULL DEFAULT '', subject_class TEXT NOT NULL DEFAULT 'person', attributes TEXT NOT NULL DEFAULT '{}', package_provenance TEXT NOT NULL DEFAULT '{}', package_history TEXT NOT NULL DEFAULT '[]',
  CHECK (age IS NULL OR age >= 21)          
);

CREATE TABLE images (
  id              TEXT PRIMARY KEY,
  scene_id        TEXT NOT NULL REFERENCES scenes (id) ON DELETE CASCADE,
  position        INTEGER NOT NULL DEFAULT 0,
  beat            TEXT NOT NULL DEFAULT '',
  camera          TEXT NOT NULL DEFAULT '',
  location_id     TEXT REFERENCES locations (id) ON DELETE SET NULL,
  use_scene_cast  INTEGER NOT NULL DEFAULT 1,
  cast_override   TEXT,                     
  prompt          TEXT NOT NULL DEFAULT '',
  negative_prompt TEXT NOT NULL DEFAULT '',
  rev             INTEGER NOT NULL DEFAULT 1,
  created_at      TEXT NOT NULL,
  updated_at      TEXT NOT NULL
, prompt_hash TEXT NOT NULL DEFAULT '', brief TEXT NOT NULL DEFAULT '', freedom INTEGER NOT NULL DEFAULT 0, actions TEXT NOT NULL DEFAULT '[]', pending_pick INTEGER NOT NULL DEFAULT 0, composure TEXT NOT NULL DEFAULT '', story_beat_id TEXT REFERENCES story_beats (id), rung INTEGER NOT NULL DEFAULT 0, archetype TEXT NOT NULL DEFAULT '', label_id TEXT REFERENCES labels (id) ON DELETE SET NULL, pending_note        TEXT NOT NULL DEFAULT '', pending_note_render TEXT NOT NULL DEFAULT '');

CREATE TABLE "jobs" (
  id          TEXT PRIMARY KEY,
  lane        TEXT NOT NULL CHECK (lane IN ('writer', 'render', 'lab', 'pod')),
  kind        TEXT NOT NULL,
  state       TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'error')),
  label       TEXT NOT NULL DEFAULT '',
  target_type TEXT NOT NULL,
  target_id   TEXT NOT NULL,
  card_id     TEXT,
  payload     TEXT NOT NULL DEFAULT '{}',
  engine      TEXT NOT NULL DEFAULT '',
  priority    INTEGER NOT NULL DEFAULT 500,
  error       TEXT,
  created_at  TEXT NOT NULL,
  started_at  TEXT,
  finished_at TEXT
);

CREATE TABLE labels (
  id         TEXT PRIMARY KEY,
  category   TEXT NOT NULL,
  name       TEXT NOT NULL,

  rank       INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);

CREATE TABLE locations (
  id          TEXT PRIMARY KEY,
  scene_id    TEXT NOT NULL REFERENCES scenes (id) ON DELETE CASCADE,
  name        TEXT NOT NULL DEFAULT '',
  description TEXT NOT NULL DEFAULT '',     
  position    INTEGER NOT NULL DEFAULT 0,
  rev         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE outfits (
  id          TEXT PRIMARY KEY,
  card_id     TEXT NOT NULL REFERENCES cards (id) ON DELETE CASCADE,
  name        TEXT NOT NULL DEFAULT '',
  otype       TEXT NOT NULL DEFAULT '',     
  garments    TEXT NOT NULL DEFAULT '',     
  accessories TEXT NOT NULL DEFAULT '',     
  brief       TEXT NOT NULL DEFAULT '',
  position    INTEGER NOT NULL DEFAULT 0,
  archived    INTEGER NOT NULL DEFAULT 0,
  rev         INTEGER NOT NULL DEFAULT 1,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
, prompt          TEXT NOT NULL DEFAULT '', negative_prompt TEXT NOT NULL DEFAULT '', prompt_hash     TEXT NOT NULL DEFAULT '', color    TEXT NOT NULL DEFAULT '', material TEXT NOT NULL DEFAULT '', neckwear TEXT NOT NULL DEFAULT '', footwear TEXT NOT NULL DEFAULT '', pieces TEXT NOT NULL DEFAULT '', footwear_heel  TEXT NOT NULL DEFAULT '', footwear_upper TEXT NOT NULL DEFAULT '', footwear_color TEXT NOT NULL DEFAULT '', pattern TEXT NOT NULL DEFAULT '', legwear TEXT NOT NULL DEFAULT '', legwear_color TEXT NOT NULL DEFAULT '', attributes TEXT NOT NULL DEFAULT '{}', package_provenance TEXT NOT NULL DEFAULT '{}', package_history TEXT NOT NULL DEFAULT '[]');

CREATE TABLE package_versions (
    digest TEXT PRIMARY KEY,
    package_id TEXT NOT NULL,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE plate_prompt_history (
  id              TEXT PRIMARY KEY,
  subject_type    TEXT NOT NULL CHECK (subject_type IN ('card', 'outfit')),
  subject_id      TEXT NOT NULL,
  prompt          TEXT NOT NULL,
  negative_prompt TEXT NOT NULL DEFAULT '',
  source          TEXT NOT NULL CHECK (source IN ('writer', 'manual', 'restore')),
  created_at      TEXT NOT NULL
);

CREATE TABLE prompt_history (
  id              TEXT PRIMARY KEY,
  image_id        TEXT NOT NULL REFERENCES images (id) ON DELETE CASCADE,
  prompt          TEXT NOT NULL,
  negative_prompt TEXT NOT NULL DEFAULT '',
  source          TEXT NOT NULL CHECK (source IN ('writer', 'manual', 'restore')),
  created_at      TEXT NOT NULL
, actions TEXT NOT NULL DEFAULT '[]');

CREATE TABLE prompt_override_history (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  kind        TEXT NOT NULL,
  body        TEXT,                        
  note        TEXT NOT NULL DEFAULT '',
  action      TEXT NOT NULL CHECK (action IN ('save', 'restore')),
  created_at  TEXT NOT NULL
);

CREATE TABLE prompt_overrides (
  kind        TEXT PRIMARY KEY,
  body        TEXT NOT NULL,
  note        TEXT NOT NULL DEFAULT '',
  updated_at  TEXT NOT NULL
);

CREATE TABLE prompt_samples (
  kind        TEXT PRIMARY KEY,
  system_text TEXT NOT NULL,
  user_text   TEXT NOT NULL,
  captured_at TEXT NOT NULL
);

CREATE TABLE renders (
  id                TEXT PRIMARY KEY,
  subject_type      TEXT NOT NULL CHECK (subject_type IN ('image', 'card', 'outfit')),
  subject_id        TEXT NOT NULL,
  revision          INTEGER NOT NULL,       
  prompt_snapshot   TEXT NOT NULL,
  negative_snapshot TEXT NOT NULL DEFAULT '',
  provider          TEXT NOT NULL,
  recipe            TEXT NOT NULL DEFAULT '{}',  
  seed              INTEGER NOT NULL,
  width             INTEGER NOT NULL,
  height            INTEGER NOT NULL,
  file_path         TEXT NOT NULL,          
  created_at        TEXT NOT NULL, composed_prompt TEXT NOT NULL DEFAULT '', starred INTEGER NOT NULL DEFAULT 0, starred_at TEXT NOT NULL DEFAULT '',
  UNIQUE (subject_type, subject_id, revision)
);

CREATE TABLE scene_cast (
  scene_id  TEXT NOT NULL REFERENCES scenes (id) ON DELETE CASCADE,
  card_id   TEXT NOT NULL REFERENCES cards (id) ON DELETE CASCADE,
  outfit_id TEXT REFERENCES outfits (id) ON DELETE SET NULL,
  position  INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (scene_id, card_id)           
);

CREATE TABLE "scenes" (
  id           TEXT PRIMARY KEY,
  category     TEXT NOT NULL CHECK (category <> ''),
  title        TEXT NOT NULL DEFAULT 'Untitled Set',
  brief        TEXT NOT NULL DEFAULT '',
  direction    TEXT NOT NULL DEFAULT '',
  style        TEXT NOT NULL DEFAULT '',
  intensity    INTEGER NOT NULL DEFAULT 2 CHECK (intensity BETWEEN 1 AND 4),
  aspect_ratio TEXT NOT NULL DEFAULT '3:4',
  rulebook     TEXT NOT NULL DEFAULT '',
  progression  TEXT NOT NULL DEFAULT '',
  notes        TEXT NOT NULL DEFAULT '',
  target_count INTEGER NOT NULL DEFAULT 4,
  archived     INTEGER NOT NULL DEFAULT 0,
  rev          INTEGER NOT NULL DEFAULT 1,
  created_at   TEXT NOT NULL,
  updated_at   TEXT NOT NULL,
  recipe_id    TEXT NOT NULL DEFAULT '',
  setup_hash   TEXT NOT NULL DEFAULT ''
, starred INTEGER NOT NULL DEFAULT 0, actions TEXT NOT NULL DEFAULT '[]', set_no INTEGER, writer_model TEXT NOT NULL DEFAULT '', written_setup TEXT NOT NULL DEFAULT '', shape TEXT NOT NULL DEFAULT '', plan_faults TEXT NOT NULL DEFAULT '', emotional_register TEXT NOT NULL DEFAULT '', attributes TEXT NOT NULL DEFAULT '{}', package_provenance TEXT NOT NULL DEFAULT '{}', package_history TEXT NOT NULL DEFAULT '[]');

CREATE TABLE story_beats (
  id          TEXT PRIMARY KEY,
  scene_id    TEXT NOT NULL REFERENCES scenes (id) ON DELETE CASCADE,
  position    INTEGER NOT NULL,
  name        TEXT NOT NULL DEFAULT '',
  
  intent      TEXT NOT NULL DEFAULT '',

  composure   TEXT NOT NULL DEFAULT '',

  continuity  TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL,
  UNIQUE (scene_id, position)
);

CREATE TABLE writer_configurations (
    digest TEXT PRIMARY KEY,
    snapshot_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX idx_cards_category ON cards (category, archived);

CREATE INDEX idx_images_label ON images (label_id);

CREATE INDEX idx_images_scene ON images (scene_id, position);

CREATE INDEX idx_jobs_active
    ON jobs (created_at)
    WHERE state IN ('queued', 'running', 'error');

CREATE INDEX idx_jobs_card ON jobs (card_id, state, created_at);

CREATE INDEX idx_jobs_done_finished
    ON jobs (finished_at)
    WHERE state = 'done';

CREATE INDEX idx_jobs_lane_engine ON jobs (lane, state, engine, created_at);

CREATE INDEX idx_jobs_lane_priority ON jobs (lane, state, engine, priority, created_at);

CREATE INDEX idx_jobs_lane_state ON jobs (lane, state, created_at);

CREATE INDEX idx_jobs_target ON jobs (target_type, target_id, state);

CREATE INDEX idx_labels_category ON labels (category, rank);

CREATE INDEX idx_locations_scene ON locations (scene_id, position);

CREATE INDEX idx_outfits_card ON outfits (card_id, position);

CREATE INDEX idx_plate_history_subject
  ON plate_prompt_history (subject_type, subject_id, created_at);

CREATE INDEX idx_prompt_history_image ON prompt_history (image_id, created_at);

CREATE INDEX idx_prompt_history_kind ON prompt_override_history (kind, created_at DESC);

CREATE INDEX idx_renders_starred ON renders (created_at DESC)
  WHERE starred = 1;

CREATE INDEX idx_renders_subject ON renders (subject_type, subject_id, revision);

CREATE INDEX idx_scenes_category ON scenes (category, archived, starred);

CREATE UNIQUE INDEX idx_scenes_set_no ON scenes (set_no);

CREATE INDEX idx_story_beats_scene ON story_beats (scene_id, position);

CREATE TRIGGER trg_cards_subject_class_ins
BEFORE INSERT ON cards
WHEN NEW.subject_class NOT IN ('person', 'creature', 'object')
BEGIN
  SELECT RAISE(ABORT, 'subject_class must be person, creature or object');
END;

CREATE TRIGGER trg_cards_subject_class_upd
BEFORE UPDATE OF subject_class ON cards
WHEN NEW.subject_class NOT IN ('person', 'creature', 'object')
BEGIN
  SELECT RAISE(ABORT, 'subject_class must be person, creature or object');
END;

CREATE TRIGGER trg_cast_age_gate_ins
BEFORE INSERT ON scene_cast
WHEN COALESCE((SELECT subject_class FROM cards WHERE id = NEW.card_id), 'person')
       NOT IN ('creature', 'object')
 AND ((SELECT age FROM cards WHERE id = NEW.card_id) IS NULL
   OR (SELECT age FROM cards WHERE id = NEW.card_id) < 21)
BEGIN
  SELECT RAISE(ABORT, 'age gate: card has no verified 21+ age and cannot join a cast');
END;

CREATE TRIGGER trg_cast_ageless_class_ins
BEFORE INSERT ON scene_cast
WHEN COALESCE((SELECT subject_class FROM cards WHERE id = NEW.card_id), 'person')
       IN ('creature', 'object')
 AND (SELECT age FROM cards WHERE id = NEW.card_id) IS NOT NULL
BEGIN
  SELECT RAISE(ABORT, 'age gate: a non-person subject carries no age');
END;

CREATE TRIGGER trg_cast_category_wall_ins
BEFORE INSERT ON scene_cast
WHEN (SELECT category FROM cards WHERE id = NEW.card_id)
  != (SELECT category FROM scenes WHERE id = NEW.scene_id)
BEGIN
  SELECT RAISE(ABORT, 'category wall: card and scene belong to different categories');
END;

CREATE TRIGGER trg_scenes_set_no_ins
AFTER INSERT ON scenes
WHEN NEW.set_no IS NULL
BEGIN
  UPDATE scenes
     SET set_no = (SELECT COALESCE(MAX(set_no), 99999) + 1 FROM scenes)
   WHERE id = NEW.id;
END;
