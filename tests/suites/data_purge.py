""""""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.app import create_app

OPS = "/api/studio/ops/data"
LONG_AGO = "2020-01-01T00:00:00.000+00:00"

@pytest.fixture
def studio():
    app = create_app()
    host = app.state.studio
    assert not host.error
    host.module.install()
    with TestClient(app) as client:
        yield host, client

def db(host):
    conn = sqlite3.connect(host.module.catalog)
    conn.row_factory = sqlite3.Row
    return closing(conn)

def add_card(conn, card_id, name, *, category="rpg", archived=0, created=LONG_AGO):
    conn.execute("INSERT INTO cards(id, category, name, age, archived, rev, created_at, updated_at) "
                 "VALUES (?, ?, ?, 30, ?, 1, ?, ?)", (card_id, category, name, archived, created, created))

def add_outfit(conn, outfit_id, card_id, *, archived=0):
    conn.execute("INSERT INTO outfits(id, card_id, name, archived, rev, created_at, updated_at) "
                 "VALUES (?, ?, 'wool suit', ?, 1, ?, ?)", (outfit_id, card_id, archived, LONG_AGO, LONG_AGO))

def add_scene(conn, scene_id, *, category="rpg", archived=0, starred=0, created=LONG_AGO):
    conn.execute("INSERT INTO scenes(id, category, title, archived, starred, rev, created_at, updated_at) "
                 "VALUES (?, ?, 'Set', ?, ?, 1, ?, ?)", (scene_id, category, archived, starred, created, created))
    return conn.execute("SELECT set_no FROM scenes WHERE id = ?", (scene_id,)).fetchone()[0]

def cast(conn, scene_id, card_id, outfit_id=None):
    conn.execute("INSERT INTO scene_cast(scene_id, card_id, outfit_id, position) VALUES (?, ?, ?, 0)",
                 (scene_id, card_id, outfit_id))

def add_shot(conn, image_id, scene_id, *, position=0, **fields):
    conn.execute("INSERT INTO images(id, scene_id, position, beat, rev, created_at, updated_at) "
                 "VALUES (?, ?, ?, 'at the window', 1, ?, ?)", (image_id, scene_id, position, LONG_AGO, LONG_AGO))
    for column, value in fields.items():
        conn.execute(f"UPDATE images SET {column} = ? WHERE id = ?", (value, image_id))

def add_frame(host, conn, render_id, subject_type, subject_id, *, revision=1, starred=0, stored=None):
    stored = stored or f"renders/{render_id}.png"
    if stored.startswith("renders/") and ".." not in stored:
        target = host.module.catalog.parent / stored
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"frame-" + render_id.encode())
    conn.execute("INSERT INTO renders(id, subject_type, subject_id, revision, prompt_snapshot, provider, seed, "
                 "width, height, file_path, created_at, starred) VALUES (?, ?, ?, ?, 'p', 'synthetic', 1, 4, 4, ?, ?, ?)",
                 (render_id, subject_type, subject_id, revision, stored, LONG_AGO, starred))
    return stored

def add_job(conn, job_id, state, target_type, target_id, *, lane="lab", kind="image_render",
            created=LONG_AGO, finished=None):
    conn.execute("INSERT INTO jobs(id, lane, kind, state, target_type, target_id, created_at, finished_at) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (job_id, lane, kind, state, target_type, target_id, created, finished))

def frames_on_disk(host):
    base = host.module.catalog.parent / "renders"
    return sorted(p.name for p in base.iterdir() if p.is_file()) if base.is_dir() else []

def plan(client, **params):
    response = client.get(f"{OPS}/purge/plan", params={"category": "rpg", **params})
    assert response.status_code == 200, response.text
    return response.json()

def purge(client, made, **params):
    return client.post(f"{OPS}/purge", json={"category": "rpg", "token": made["token"], **params})

def count(host, table, where="1 = 1", params=()):
    with db(host) as conn:
        return conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params).fetchone()[0]

def one_set(host, *, with_shot=True, archived=1, category="rpg", names=("Vera",), tag=""):
    ids = {}
    with db(host) as conn:
        ids["scene"] = f"scn_{tag}a"
        ids["set_no"] = add_scene(conn, ids["scene"], archived=archived, category=category)
        ids["cards"] = []
        for index, name in enumerate(names):
            card = f"crd_{tag}{index}"
            outfit = f"out_{tag}{index}"
            add_card(conn, card, name, category=category)
            add_outfit(conn, outfit, card)
            cast(conn, ids["scene"], card, outfit)
            ids["cards"].append((card, outfit))
        if with_shot:
            ids["image"] = f"img_{tag}a"
            add_shot(conn, ids["image"], ids["scene"])
            ids["frame"] = f"rnd_{tag}a"
            add_frame(host, conn, ids["frame"], "image", ids["image"])
            add_job(conn, f"job_{tag}w", "done", "image", ids["image"], lane="writer", kind="image_write")
            add_job(conn, f"job_{tag}r", "done", "image", ids["image"], lane="render")
        conn.commit()
    return ids

def test_the_bin_takes_a_deleted_set_its_shots_and_its_frames(studio):
    host, client = studio
    made = one_set(host)
    assert len(frames_on_disk(host)) == 1

    found = plan(client, scope="bin")
    assert found["counts"] == {"scenes": 1, "cards": 0, "outfits": 0, "images": 1, "frames": 1, "videos": 0}
    assert found["blocked"] == []
    assert found["frame_bytes"] > 0

    done = purge(client, found, scope="bin")
    assert done.status_code == 200, done.text
    assert done.json()["files_removed"] == 1
    assert count(host, "scenes") == count(host, "images") == count(host, "renders") == 0
    assert count(host, "cards") == 1
    assert frames_on_disk(host) == []
    assert made["scene"]

def test_a_preview_that_moved_removes_nothing(studio):
    host, client = studio
    one_set(host, tag="a")
    found = plan(client, scope="bin")
    one_set(host, tag="b")

    refused = purge(client, found, scope="bin")
    assert refused.status_code == 409
    assert count(host, "scenes") == 2

def test_a_removal_without_its_token_is_refused(studio):
    host, client = studio
    one_set(host)
    for body in ({"category": "rpg", "scope": "bin"}, {"category": "rpg", "scope": "bin", "token": ""},
                 {"category": "rpg", "scope": "bin", "token": "0" * 24}):
        assert client.post(f"{OPS}/purge", json=body).status_code in (409, 422)
    assert count(host, "scenes") == 1
    assert len(frames_on_disk(host)) == 1

def test_a_deleted_card_still_in_a_live_scene_is_held(studio):
    host, client = studio
    with db(host) as conn:
        add_scene(conn, "scn_live", archived=0)
        add_card(conn, "crd_vera", "Vera", archived=1)
        cast(conn, "scn_live", "crd_vera")
        conn.commit()

    found = plan(client, scope="bin")
    assert found["counts"]["cards"] == 0
    assert [h["name"] for h in found["held"]] == ["Vera"]
    assert found["held"][0]["why"] == "in_use" and found["held"][0]["sets"]

def test_removing_one_card_takes_its_outfits_and_scenes(studio):
    host, client = studio
    solo = one_set(host, archived=0, tag="v", names=("Vera",))
    other = one_set(host, archived=0, tag="n", names=("Nina",))

    found = plan(client, scope="card", card_id=solo["cards"][0][0])
    assert found["counts"] == {"scenes": 1, "cards": 1, "outfits": 1, "images": 1, "frames": 1, "videos": 0}
    assert found["blocked"] == []
    assert purge(client, found, scope="card", card_id=solo["cards"][0][0]).status_code == 200
    with db(host) as conn:
        assert {r[0] for r in conn.execute("SELECT id FROM scenes")} == {other["scene"]}
        assert conn.execute("SELECT COUNT(*) FROM cards WHERE id = ?", (solo["cards"][0][0],)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM outfits WHERE card_id = ?", (solo["cards"][0][0],)).fetchone()[0] == 0

def test_a_card_that_shares_a_scene_is_refused_and_the_scene_is_named(studio):
    host, client = studio
    shared = one_set(host, archived=0, with_shot=False, names=("Vera", "Nina"))
    found = plan(client, scope="card", card_id=shared["cards"][0][0])
    assert [s["id"] for s in found["shared_sets"]] == [shared["scene"]]
    assert [b["code"] for b in found["blocked"]] == ["shared"]
    assert found["blocked"][0]["sets"] == [shared["set_no"]]
    assert purge(client, found, scope="card", card_id=shared["cards"][0][0]).status_code == 409
    assert count(host, "cards") == 2

def test_a_shot_naming_the_card_in_its_own_cast_counts_as_shared(studio):
    host, client = studio
    ninas = one_set(host, archived=0, names=("Nina",))
    with db(host) as conn:
        add_card(conn, "crd_vera", "Vera")
        conn.execute("UPDATE images SET use_scene_cast = 0, cast_override = ? WHERE id = ?",
                     (json.dumps([{"card_id": "crd_vera", "outfit_id": None}]), ninas["image"]))
        conn.commit()
    found = plan(client, scope="card", card_id="crd_vera")
    assert [s["id"] for s in found["shared_sets"]] == [ninas["scene"]]
    assert found["blocked"]

def test_the_card_the_designer_dresses_is_held(studio):
    host, client = studio
    with db(host) as conn:
        add_card(conn, "crd_vera", "Vera")
        conn.execute("INSERT INTO app_settings(key, value, updated_at) VALUES ('designer.house.rpg', 'crd_vera', 'x')")
        conn.commit()
    found = plan(client, scope="before", before="2999-01-01", with_cards=True)
    assert found["counts"]["cards"] == 0
    assert [h["why"] for h in found["held"]] == ["house"]

    whole = plan(client, scope="pack")
    assert whole["counts"]["cards"] == 1
    assert purge(client, whole, scope="pack").status_code == 200
    assert count(host, "app_settings", "key = 'designer.house.rpg'") == 0

def test_the_card_the_designer_dresses_cannot_be_removed_alone(studio):
    host, client = studio
    with db(host) as conn:
        add_card(conn, "crd_vera", "Vera")
        conn.execute("INSERT INTO app_settings(key, value, updated_at) VALUES ('designer.house.rpg', 'crd_vera', 'x')")
        conn.commit()
    found = plan(client, scope="card", card_id="crd_vera")
    assert [b["code"] for b in found["blocked"]] == ["house"]
    assert purge(client, found, scope="card", card_id="crd_vera").status_code == 409
    assert count(host, "cards") == 1

def test_a_card_from_another_theme_is_refused(studio):
    host, client = studio
    with db(host) as conn:
        add_card(conn, "crd_other", "Kaelen", category="second")
        conn.commit()
    response = client.get(f"{OPS}/purge/plan", params={"category": "rpg", "scope": "card", "card_id": "crd_other"})
    assert response.status_code == 422

def test_a_theme_removal_never_reaches_another_theme(studio):
    host, client = studio
    one_set(host, tag="a", with_shot=False)
    with db(host) as conn:
        add_card(conn, "crd_other", "Kaelen", category="second")
        add_scene(conn, "scn_other", category="second")
        conn.commit()
    found = plan(client, scope="pack")
    assert purge(client, found, scope="pack").status_code == 200
    with db(host) as conn:
        assert {r[0] for r in conn.execute("SELECT id FROM cards")} == {"crd_other"}
        assert {r[0] for r in conn.execute("SELECT id FROM scenes")} == {"scn_other"}

def test_starred_work_blocks_until_it_is_included(studio):
    host, client = studio
    made = one_set(host)
    with db(host) as conn:
        conn.execute("UPDATE renders SET starred = 1 WHERE id = ?", (made["frame"],))
        conn.commit()

    found = plan(client, scope="bin")
    assert found["starred"]["frames"] == 1
    assert found["blocked"]
    assert purge(client, found, scope="bin").status_code == 409
    assert count(host, "scenes") == 1

    found = plan(client, scope="bin", include_starred=True)
    assert found["blocked"] == []
    assert purge(client, found, scope="bin", include_starred=True).status_code == 200
    assert count(host, "scenes") == 0

def test_a_starred_scene_blocks_the_same_way(studio):
    host, client = studio
    made = one_set(host, with_shot=False)
    with db(host) as conn:
        conn.execute("UPDATE scenes SET starred = 1 WHERE id = ?", (made["scene"],))
        conn.commit()
    found = plan(client, scope="bin")
    assert found["starred"]["scenes"] == 1
    assert [b["code"] for b in found["blocked"]] == ["starred"]

def test_work_in_flight_blocks_the_removal(studio):
    host, client = studio
    made = one_set(host)
    with db(host) as conn:
        add_job(conn, "job_busy", "running", "image", made["image"], lane="render")
        conn.commit()
    found = plan(client, scope="bin")
    assert found["busy"] == 1
    assert purge(client, found, scope="bin").status_code == 409
    assert count(host, "scenes") == 1

def test_a_job_naming_a_card_as_its_lead_blocks_the_removal(studio):
    host, client = studio
    made = one_set(host, archived=0)
    card_id = made["cards"][0][0]
    with db(host) as conn:
        conn.execute("INSERT INTO jobs(id, lane, kind, state, target_type, target_id, card_id, created_at) "
                     "VALUES ('job_lead', 'lab', 'image_render', 'queued', 'scene', ?, ?, ?)",
                     (made["scene"], card_id, LONG_AGO))
        conn.commit()
    found = plan(client, scope="card", card_id=card_id)
    assert found["busy"] >= 1

def test_set_numbers_are_never_reused_after_a_removal(studio):
    host, client = studio
    made = one_set(host, with_shot=False)
    found = plan(client, scope="bin")
    assert purge(client, found, scope="bin").status_code == 200
    with db(host) as conn:
        later = add_scene(conn, "scn_after")
        conn.commit()
    assert later > made["set_no"]

def test_without_the_set_number_floor_the_removal_refuses(studio):
    from fastapi import HTTPException

    from engine.core import db as engine_db
    from engine.core.services import data_purge

    host, _ = studio
    one_set(host, with_shot=False)
    with db(host) as conn:
        conn.execute("DROP TRIGGER trg_scenes_set_no_ins")
        conn.execute("CREATE TRIGGER trg_scenes_set_no_ins AFTER INSERT ON scenes WHEN NEW.set_no IS NULL BEGIN "
                     "UPDATE scenes SET set_no = (SELECT COALESCE(MAX(set_no), 99999) FROM scenes) + 1 "
                     "WHERE id = NEW.id; END")
        conn.commit()
    with closing(engine_db.connect()) as conn:
        found = data_purge.plan(conn, category="rpg", scope="bin")
        assert {"code": "migration"} in found["blocked"]
        with pytest.raises(HTTPException) as caught:
            data_purge.run(conn, token=found["token"], category="rpg", scope="bin")
    assert caught.value.status_code == 409
    assert count(host, "scenes") == 1

def test_before_a_day_takes_older_sets_only(studio):
    host, client = studio
    one_set(host, archived=0, with_shot=False)
    assert plan(client, scope="before", before="2000-01-01")["counts"]["scenes"] == 0
    everything = plan(client, scope="before", before="2999-01-01")
    assert everything["counts"]["scenes"] == 1
    assert everything["counts"]["cards"] == 0
    assert plan(client, scope="before", before="2999-01-01", with_cards=True)["counts"]["cards"] == 1
    bad = client.get(f"{OPS}/purge/plan", params={"category": "rpg", "scope": "before", "before": "last week"})
    assert bad.status_code == 422

def test_a_plan_that_covers_every_set_says_so(studio):
    host, client = studio
    one_set(host, archived=0, with_shot=False)
    assert plan(client, scope="before", before="2999-01-01")["covers_pack"] is True
    assert plan(client, scope="before", before="2000-01-01")["covers_pack"] is False

def test_rerolls_keep_the_newest_and_the_starred_frame(studio):
    host, client = studio
    made = one_set(host, archived=0)
    with db(host) as conn:
        add_frame(host, conn, "rnd_r2", "image", made["image"], revision=2)
        add_frame(host, conn, "rnd_r3", "image", made["image"], revision=3)
        conn.execute("UPDATE renders SET starred = 1 WHERE id = ?", (made["frame"],))
        conn.commit()

    found = plan(client, scope="rerolls")
    assert found["counts"]["frames"] == 1
    assert purge(client, found, scope="rerolls").status_code == 200
    with db(host) as conn:
        assert {r[0] for r in conn.execute("SELECT revision FROM renders WHERE subject_id = ?", (made["image"],))} == {1, 3}
    assert sorted(frames_on_disk(host)) == sorted([f"{made['frame']}.png", "rnd_r3.png"])

def test_rerolls_keep_a_notes_before_frame_and_skip_sets_with_work_in_flight(studio):
    host, client = studio
    made = one_set(host, archived=0)
    with db(host) as conn:
        add_shot(conn, "img_second", made["scene"], position=1)
        add_frame(host, conn, "rnd_s1", "image", "img_second", revision=1)
        add_frame(host, conn, "rnd_s2", "image", "img_second", revision=2)
        add_frame(host, conn, "rnd_f2", "image", made["image"], revision=2)
        conn.execute("UPDATE images SET pending_note = 'note_x', pending_note_render = ? WHERE id = ?",
                     (made["frame"], made["image"]))
        conn.commit()
    found = plan(client, scope="rerolls")
    assert found["counts"]["frames"] == 1

    with db(host) as conn:
        add_job(conn, "job_busy", "queued", "image", "img_second", lane="lab")
        conn.commit()
    found = plan(client, scope="rerolls")
    assert found["counts"]["frames"] == 0
    assert [h["why"] for h in found["held"]] == ["working"]

def test_finished_jobs_for_what_goes_are_archived_then_dropped(studio):
    host, client = studio
    made = one_set(host)
    found = plan(client, scope="bin")
    done = purge(client, found, scope="bin").json()
    assert done["jobs_archived"] == 2
    assert count(host, "jobs", "target_id = ?", (made["image"],)) == 0
    lines = (host.module.catalog.parent / "jobs-archive.jsonl").read_text().splitlines()
    assert {json.loads(line)["id"] for line in lines} == {"job_w", "job_r"}

def test_a_frame_path_outside_the_renders_folder_is_never_unlinked(studio):
    host, client = studio
    made = one_set(host, with_shot=False)
    with db(host) as conn:
        add_shot(conn, "img_escape", made["scene"])
        add_frame(host, conn, "rnd_escape", "image", "img_escape", stored="renders/../catalog.db")
        conn.commit()
    found = plan(client, scope="bin")
    assert found["frame_bytes"] == 0
    assert purge(client, found, scope="bin").status_code == 200
    assert host.module.catalog.is_file()
    assert count(host, "renders") == 0

def test_the_cards_picker_lists_deleted_cards_with_their_use(studio):
    host, client = studio
    with db(host) as conn:
        add_card(conn, "crd_b", "bea", archived=1)
        add_card(conn, "crd_a", "Ada")
        add_scene(conn, "scn_x")
        cast(conn, "scn_x", "crd_a")
        add_card(conn, "crd_c", "Other", category="second")
        conn.commit()
    listed = client.get(f"{OPS}/purge/cards", params={"category": "rpg"}).json()["cards"]
    assert [c["id"] for c in listed] == ["crd_a", "crd_b"]
    assert listed[0]["scenes"] == 1 and listed[1]["archived"] == 1

def test_compact_waits_for_a_moment_with_nothing_running(studio):
    host, client = studio
    with db(host) as conn:
        add_job(conn, "job_run", "running", "card", "c", lane="pod", kind="x")
        conn.commit()
    assert client.post(f"{OPS}/compact").status_code == 409
    shrunk = client.post(f"{OPS}/shrink")
    assert shrunk.status_code == 200
    assert shrunk.json()["compact"] is None and shrunk.json()["compact_refused"]

def test_health_and_compact_answer_on_a_fresh_catalog(studio):
    _, client = studio
    health = client.get(f"{OPS}/health").json()
    assert health["ok"] is True
    assert health["integrity"] == ["ok"]
    compact = client.post(f"{OPS}/compact")
    assert compact.status_code == 200, compact.text
    assert compact.json()["bytes_after"] > 0

def test_health_lists_a_frame_file_that_has_no_row(studio):
    host, client = studio
    (host.module.catalog.parent / "renders").mkdir(exist_ok=True)
    (host.module.catalog.parent / "renders" / "loose.png").write_bytes(b"loose")
    health = client.get(f"{OPS}/health").json()
    assert health["files_without_row"] == 1
    assert health["files_without_row_bytes"] == 5

def test_shrink_keeps_one_copy_per_theme_version_and_reads_back_the_same(studio):
    from engine.core.services import entity_attributes

    host, client = studio
    created = client.post("/api/studio/cards", json={"category": "rpg", "name": "Vera", "age": 30})
    assert created.status_code == 201, created.text
    card_id = created.json()["id"]
    with db(host) as conn:
        row = dict(conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone())
    full = json.loads(row["package_provenance"])
    assert "config" in full

    before = client.get(f"{OPS}/report").json()["shrink"]
    assert before["rows"] >= 1
    shrunk = client.post(f"{OPS}/shrink")
    assert shrunk.status_code == 200, shrunk.text
    assert shrunk.json()["compacted"] >= 1
    assert shrunk.json()["after"]["rows"] == 0

    with db(host) as conn:
        row = dict(conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone())
    assert json.loads(row["package_provenance"]) == {"identity": full["identity"]}
    assert entity_attributes.provenance(row) == full
    again = client.get(f"/api/studio/cards/{card_id}")
    assert again.status_code == 200
    assert again.json()["package_provenance"] == {"identity": full["identity"]}

def test_a_compact_record_whose_stored_copy_is_gone_is_an_error_not_an_empty_configuration(studio):
    from fastapi import HTTPException

    from engine.core.services import entity_attributes

    host, client = studio
    card_id = client.post("/api/studio/cards", json={"category": "rpg", "name": "Vera", "age": 30}).json()["id"]
    assert client.post(f"{OPS}/shrink").status_code == 200
    with db(host) as conn:
        conn.execute("DELETE FROM package_versions")
        conn.commit()
        row = dict(conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone())
    from engine.core.services import provenance_store

    provenance_store._CACHE.clear()
    with pytest.raises(HTTPException) as caught:
        entity_attributes.provenance(row)
    assert caught.value.status_code == 422

def test_the_job_preview_counts_what_the_prune_removes_and_failed_jobs_stay(studio):
    host, client = studio
    with db(host) as conn:
        add_job(conn, "old_done", "done", "card", "c", lane="writer", kind="card_write", finished="2020-01-01T00:00:01.000+00:00")
        add_job(conn, "old_error", "error", "card", "c", lane="writer", kind="card_write", finished="2020-01-01T00:00:01.000+00:00")
        conn.commit()
    preview = client.get(f"{OPS}/report").json()["prune"]["categories"][0]
    assert preview["id"] == "jobs" and preview["count"] == 1
    result = client.post(f"{OPS}/prune", json={"category": "jobs", "confirm_count": 1, "keep_days": 30})
    assert result.json() == {"removed": 1, "refused": ""}
    with db(host) as conn:
        assert {r[0] for r in conn.execute("SELECT id FROM jobs")} == {"old_error"}
    archived = (host.module.catalog.parent / "jobs-archive.jsonl").read_text().splitlines()
    assert [json.loads(line)["id"] for line in archived] == ["old_done"]

def test_the_speed_report_names_the_page_behind_each_statement(studio):
    from engine.core import db_timing

    host, client = studio
    db_timing.reset()
    with db(host) as conn:
        add_job(conn, "job_w", "done", "card", "c", lane="writer", kind="card_write",
                created="2999-01-01T00:00:00.000+00:00", finished="2999-01-01T00:00:01.000+00:00")
        conn.execute("UPDATE jobs SET started_at = '2999-01-01T00:00:00.500+00:00' WHERE id = 'job_w'")
        conn.commit()
    assert client.get(f"{OPS}/report").status_code == 200
    perf = client.get(f"{OPS}/perf", params={"hours": 1}).json()
    assert perf["db"]["statements"] > 0
    assert any(o["origin"].startswith("GET /api/studio/ops/data/report") for o in perf["db"]["origins"]), perf["db"]["origins"]
    assert "models" in perf["writer"]
    assert "ledger" not in perf["writer"]

PERF_FIXTURE = Path(__file__).resolve().parents[2] / "web" / "tests" / "fixtures" / "perf-answer.json"

def _shape(value):
    """"""
    if isinstance(value, dict):
        return {key: _shape(inner) for key, inner in sorted(value.items())}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    return type(value).__name__ if value is not None else "null"

def _same_shape(real, drawn, where="perf"):
    """"""
    if isinstance(drawn, dict):
        assert isinstance(real, dict), where
        assert sorted(real) == sorted(drawn), (where, sorted(real), sorted(drawn))
        for key in drawn:
            _same_shape(real[key], drawn[key], f"{where}.{key}")
    elif isinstance(drawn, list):
        assert isinstance(real, list) and real and drawn, where
        _same_shape(real[0], drawn[0], f"{where}[0]")

def test_the_data_tab_fixture_has_the_real_speed_answer_shape(studio, tmp_path, monkeypatch):
    from engine.core import db_timing

    ledger = tmp_path / "writer.jsonl"
    ledger.write_text(json.dumps({"at": "2999-01-01T00:00:00+00:00", "provider": "openrouter", "model": "m", "ok": True,
                                  "duration_ms": 900, "prompt_tokens": 10, "completion_tokens": 5, "cached_tokens": 0}) + "\n")
    monkeypatch.setenv("CASTDEN_WRITER_LEDGER", str(ledger))
    host, client = studio
    db_timing.reset()
    with db(host) as conn:
        add_job(conn, "job_w", "done", "card", "c", lane="writer", kind="card_write",
                created="2999-01-01T00:00:00.000+00:00", finished="2999-01-01T00:00:01.000+00:00")
        conn.execute("UPDATE jobs SET started_at = '2999-01-01T00:00:00.500+00:00' WHERE id = 'job_w'")
        conn.commit()
    assert client.get(f"{OPS}/report").status_code == 200
    real = client.get(f"{OPS}/perf", params={"hours": 1}).json()
    assert real["writer"]["models"], real["writer"]
    _same_shape(real, json.loads(PERF_FIXTURE.read_text()))

def test_step_timings_read_the_job_log_inside_one_theme(studio):
    host, client = studio
    with db(host) as conn:
        add_card(conn, "crd_a", "Ada")
        add_card(conn, "crd_o", "Other", category="second")
        for job_id, card, started, finished in (("j1", "crd_a", "2999-01-01T00:00:02.000+00:00", "2999-01-01T00:00:06.000+00:00"),
                                               ("j2", "crd_o", "2999-01-01T00:00:02.000+00:00", "2999-01-01T00:00:09.000+00:00")):
            add_job(conn, job_id, "done", "card", card, lane="writer", kind="card_write", created="2999-01-01T00:00:00.000+00:00", finished=finished)
            conn.execute("UPDATE jobs SET started_at = ? WHERE id = ?", (started, job_id))
        conn.commit()
    steps = client.get(f"{OPS}/perf", params={"hours": 24, "category": "rpg"}).json()["steps"]
    assert steps["category"] == "rpg"
    row = {s["kind"]: s for s in steps["steps"]}["card_write"]
    assert row["jobs"] == 1 and row["run_p50_ms"] == 4000 and row["wait_p50_ms"] == 2000

def test_the_table_list_shows_the_plate_history(studio):
    _, client = studio
    tables = {t["table"] for t in client.get(f"{OPS}/report").json()["database"]["tables"]}
    assert "plate_prompt_history" in tables
    assert "plate_plate_history" not in tables

def test_the_reading_routes_change_no_row(studio):
    host, client = studio
    one_set(host)

    def rows_now():
        with db(host) as conn:
            return {name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
                    for name in ("cards", "outfits", "scenes", "images", "renders", "jobs", "app_settings")}

    before = rows_now()
    assert client.get(f"{OPS}/perf").status_code == 200
    assert client.get(f"{OPS}/health").status_code == 200
    assert client.get(f"{OPS}/purge/cards", params={"category": "rpg"}).status_code == 200
    for scope in ("bin", "pack", "rerolls"):
        assert plan(client, scope=scope)["counts"] is not None
    assert rows_now() == before
    assert len(frames_on_disk(host)) == 1

def _add_lab(host, conn, image_id, *, state="done"):
    conn.execute("INSERT INTO lab_runs(id, source_type, source_id, prompt, seed, created_at) VALUES ('run_l', 'image', ?, 'p', 1, ?)",
                 (image_id, LONG_AGO))
    stored = "renders/lab/run_l_labr_l.png"
    target = host.module.catalog.parent / stored
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"lab-frame")
    conn.execute("INSERT INTO lab_renders(id, run_id, recipe_id, state, file_path, created_at) VALUES ('labr_l', 'run_l', 'mint-x', ?, ?, ?)",
                 (state, stored, LONG_AGO))
    return target

def test_a_removed_set_takes_its_workshop_renders_and_their_files(studio):
    host, client = studio
    made = one_set(host)
    with db(host) as conn:
        lab_file = _add_lab(host, conn, made["image"])
        add_job(conn, "job_lab", "done", "lab_render", "labr_l", kind="lab_render")
        conn.commit()
    found = plan(client, scope="bin")
    done = purge(client, found, scope="bin")
    assert done.status_code == 200, done.text
    assert count(host, "lab_runs") == count(host, "lab_renders") == 0
    assert count(host, "jobs", "id = 'job_lab'") == 0
    assert not lab_file.exists()

def test_a_workshop_render_in_flight_blocks_the_removal(studio):
    host, client = studio
    made = one_set(host)
    with db(host) as conn:
        _add_lab(host, conn, made["image"], state="queued")
        add_job(conn, "job_lab", "queued", "lab_render", "labr_l", kind="lab_render")
        conn.commit()
    found = plan(client, scope="bin")
    assert found["busy"] == 1 and [b["code"] for b in found["blocked"]] == ["busy"]
