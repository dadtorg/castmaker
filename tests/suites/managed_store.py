""""""
from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import uuid

import pytest

from installer.managed.orchestrator import InstallationError
from installer.managed.store import Conflict, ManagedStore, StoreError

SECRET = "runpod-secret"

_OLD_DDL = (
    "CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    "CREATE TABLE runs (id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL, stage TEXT NOT NULL DEFAULT '', message TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL)",
    "CREATE TABLE intents (id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs(id), operation_key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, target TEXT NOT NULL, resource_name TEXT NOT NULL UNIQUE, status TEXT NOT NULL, resource_id TEXT NOT NULL DEFAULT '', fence INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL, updated_at REAL NOT NULL)",
    "CREATE TABLE events (sequence INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL REFERENCES runs(id), kind TEXT NOT NULL, message TEXT NOT NULL, data TEXT NOT NULL, created_at REAL NOT NULL)",
    "CREATE INDEX event_run_sequence ON events(run_id,sequence)",
)

def _build_old_database(tmp_path: Path, *, workspace_id: str | None = None) -> tuple[Path, str]:
    """"""
    managed = tmp_path / "managed"
    managed.mkdir(mode=0o700)
    os.chmod(managed, 0o700)
    database = managed / "installer.db"
    workspace_id = workspace_id or uuid.uuid4().hex
    conn = sqlite3.connect(database)
    try:
        for statement in _OLD_DDL:
            conn.execute(statement)
        conn.execute("INSERT OR IGNORE INTO metadata VALUES ('schema_version','1')")
        conn.execute("INSERT OR IGNORE INTO metadata VALUES ('workspace_id',?)", (workspace_id,))
        conn.execute("INSERT OR IGNORE INTO metadata VALUES ('fence','0')")
        conn.commit()
    finally:
        conn.close()
    os.chmod(database, 0o600)
    return database, workspace_id

def test_identity_and_active_run_survive_new_store(tmp_path):
    first = ManagedStore.initialize(tmp_path)
    run = first.start_run()
    second = ManagedStore(tmp_path)
    assert second.workspace_id == first.workspace_id
    assert second.start_run() == run
    assert second.latest_run() == run
    second.update_run(run["id"], "succeeded")
    assert ManagedStore.initialize(tmp_path).start_run()["id"] != run["id"]

def test_reserved_create_can_be_claimed_only_once_across_restart(tmp_path):
    first = ManagedStore.initialize(tmp_path)
    run = first.start_run()
    intent = first.reserve_intent(run["id"], "create_volume", {"account_id": "account1", "region": "US-TEST-1", "size": 50}, key="primary-volume")
    with first.exclusive() as fence:
        assert first.claim_intent(intent["id"], fence)
    second = ManagedStore(tmp_path)
    assert second.reserve_intent(run["id"], "create_volume", intent["target"], key="primary-volume")["id"] == intent["id"]
    with second.exclusive() as new_fence:
        assert new_fence > fence
        assert not second.claim_intent(intent["id"], new_fence)
        second.finish_intent(intent["id"], "ambiguous", fence=new_fence)
        assert not second.claim_intent(intent["id"], new_fence)
        result = second.finish_intent(intent["id"], "succeeded", resource_id="volume1", fence=new_fence)
    assert result["resource_id"] == "volume1"
    assert result["resource_name"] == intent["resource_name"]

def test_unsubmitted_reservation_can_resume(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    intent = store.reserve_intent(run["id"], "create_volume", {"size": 50}, key="volume")
    resumed = ManagedStore(tmp_path)
    with resumed.exclusive() as fence:
        assert resumed.claim_intent(intent["id"], fence)

def test_targets_and_bound_resources_are_immutable(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    intent = store.reserve_intent(run["id"], "create_pod", {"volume_id": "volume1", "account_id": "account1"}, key="renderer")
    with pytest.raises(Conflict):
        store.reserve_intent(run["id"], "create_pod", {"volume_id": "volume2", "account_id": "account1"}, key="renderer")
    with store.exclusive() as fence:
        store.claim_intent(intent["id"], fence)
        store.finish_intent(intent["id"], "succeeded", resource_id="pod1", fence=fence)
        with pytest.raises(Conflict):
            store.finish_intent(intent["id"], "succeeded", resource_id="pod2", fence=fence)
    assert store.intent(intent["id"])["resource_id"] == "pod1"

def test_stale_or_missing_fence_cannot_dispatch_or_finish(tmp_path):
    first = ManagedStore.initialize(tmp_path)
    run = first.start_run()
    intent = first.reserve_intent(run["id"], "create_pod", {}, key="renderer")
    with pytest.raises(Conflict):
        first.claim_intent(intent["id"], 1)
    with first.exclusive() as old_fence:
        first.claim_intent(intent["id"], old_fence)
        with pytest.raises(Conflict):
            ManagedStore(tmp_path).exclusive().__enter__()
    second = ManagedStore(tmp_path)
    with second.exclusive() as new_fence:
        with pytest.raises(Conflict):
            first.finish_intent(intent["id"], "refused", fence=old_fence)
        second.finish_intent(intent["id"], "ambiguous", fence=new_fence)

def test_process_crash_releases_lock_but_does_not_release_submitted_intent(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    intent = store.reserve_intent(run["id"], "create_pod", {}, key="renderer")
    script = """import os,sys
from pathlib import Path
from installer.managed.store import ManagedStore
store=ManagedStore(Path(sys.argv[1]))
with store.exclusive() as fence:
    assert store.claim_intent(sys.argv[2],fence)
    os._exit(0)
"""
    result = subprocess.run([sys.executable, "-c", script, str(tmp_path), intent["id"]], cwd=Path(__file__).resolve().parents[2], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    with store.exclusive() as fence:
        assert not store.claim_intent(intent["id"], fence)
    assert store.intent(intent["id"])["status"] == "submitted"

def test_credentials_are_private_atomic_and_revision_checked(tmp_path):
    store = ManagedStore(tmp_path)
    first = store.write_settings({"runpod_api_key": SECRET, "civitai_token": "asset-secret", "comfy_web_password": "web-secret", "renderer_image": "image@sha256:abc"})
    assert first["revision"] == 1
    with pytest.raises(Conflict):
        store.write_settings({"runpod_api_key": "new"}, expected_revision=0)
    assert store.read_settings()["runpod_api_key"] == SECRET
    if os.name != "nt":
        assert store.settings_file.stat().st_mode & 0o777 == 0o600
        assert store.directory.stat().st_mode & 0o777 == 0o700
    with pytest.raises(StoreError):
        store.write_settings({"arbitrary_secret": "wrong"})
    assert not list(store.directory.glob(".settings-*"))

def test_settings_damage_is_preserved_and_never_silently_reset(tmp_path):
    store = ManagedStore(tmp_path)
    store.write_settings({"runpod_api_key": SECRET})
    store.settings_file.write_text("broken")
    with pytest.raises(StoreError):
        store.write_settings({"runpod_api_key": "replacement"})
    assert store.settings_file.read_text() == "broken"

def test_secrets_cannot_enter_targets_and_are_redacted_from_events(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": SECRET, "comfy_web_password": "web-secret"})
    run = store.start_run()
    with pytest.raises(StoreError):
        store.reserve_intent(run["id"], "create_pod", {"env": {"AGENT_TOKEN": "secret"}}, key="bad")
    with pytest.raises(StoreError):
        store.reserve_intent(run["id"], "create_pod", {"name": SECRET}, key="also-bad")
    store.event(run["id"], "progress", f"result {SECRET} Bearer other-secret web-secret", {"token": "new-secret", "detail": SECRET})
    store.update_run(run["id"], "needs_attention", message=SECRET)
    output = json.dumps(store.events(run["id"])) + json.dumps(store.run(run["id"]))
    assert all(value not in output for value in [SECRET, "other-secret", "web-secret", "new-secret"])
    assert "[redacted]" in output
    assert SECRET.encode() not in store.database.read_bytes()

def test_event_pages_have_stable_cursors_and_byte_bounds(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    ids = [store.event(run["id"], "progress", "x" * 3000, {"step": i}) for i in range(9)]
    first = store.events(run["id"], max_bytes=10_000)
    assert len(first["items"]) == 3 and first["has_more"]
    assert first["next"] == ids[2]
    second = store.events(run["id"], after=first["next"], limit=2)
    assert [item["sequence"] for item in second["items"]] == ids[3:5]
    assert second["has_more"]
    last = store.events(run["id"], after=ids[-1])
    assert last == {"items": [], "next": ids[-1], "has_more": False}
    with pytest.raises(StoreError):
        store.events(run["id"], limit=100_000)

@pytest.mark.skipif(os.name == "nt", reason="POSIX permission and symlink contract")
def test_unsafe_files_and_private_permissions_fail_closed(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    outside = tmp_path / "outside"
    outside.write_text("unchanged")
    store.settings_file.symlink_to(outside)
    with pytest.raises(StoreError):
        store.write_settings({"runpod_api_key": SECRET})
    assert outside.read_text() == "unchanged"
    store.database.chmod(0o644)
    with pytest.raises(StoreError):
        ManagedStore(tmp_path)

def test_plain_construction_never_creates_anything_and_reads_as_empty(tmp_path):
    store = ManagedStore(tmp_path)
    assert not (tmp_path / "managed").exists(), "plain construction created the data directory"
    assert store.latest_run() is None
    assert store.intents("missing-run") == []
    assert store.events("missing-run") == {"items": [], "next": 0, "has_more": False}
    assert store.cancellation_requested("missing-run") == 0
    assert store.resource_ids() == set()
    assert store.active_runs() == []
    
    assert store.read_settings()["revision"] == 0

def test_plain_construction_write_methods_refuse_with_a_named_remedy(tmp_path):
    store = ManagedStore(tmp_path)
    for attempt in (
        lambda: store.start_run(),
        lambda: store.event("run", "kind", "message"),
        lambda: store.request_cancel("run"),
        lambda: store.exclusive().__enter__(),
    ):
        with pytest.raises(InstallationError, match="no managed installation"):
            attempt()
    assert not (tmp_path / "managed").exists()

def test_initialize_creates_directory_database_and_workspace_identity(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    assert (tmp_path / "managed" / "installer.db").is_file()
    with sqlite3.connect(store.database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == ManagedStore.SCHEMA_VERSION
    assert store.workspace_id and len(store.workspace_id) == 32
    
    again = ManagedStore.initialize(tmp_path)
    assert again.workspace_id == store.workspace_id

def test_initialize_adopts_a_real_v0_database_without_rewriting_its_rows(tmp_path):
    database, workspace_id = _build_old_database(tmp_path)
    before_bytes = database.read_bytes()
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0

    read_only = ManagedStore(tmp_path)
    assert read_only.workspace_id == workspace_id
    assert database.read_bytes() == before_bytes

    adopted = ManagedStore.initialize(tmp_path)
    assert adopted.workspace_id == workspace_id
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == ManagedStore.SCHEMA_VERSION
        
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"metadata", "runs", "intents", "events"} <= tables
    
    run = adopted.start_run()
    assert run["kind"] == "setup"

def test_adoption_refuses_a_v0_database_whose_schema_does_not_match(tmp_path):
    managed = tmp_path / "managed"
    managed.mkdir(mode=0o700)
    os.chmod(managed, 0o700)
    database = managed / "installer.db"
    conn = sqlite3.connect(database)
    try:
        conn.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("CREATE TABLE runs (id TEXT PRIMARY KEY)")  
        conn.execute("INSERT INTO metadata VALUES ('workspace_id', ?)", (uuid.uuid4().hex,))
        conn.commit()
    finally:
        conn.close()
    os.chmod(database, 0o600)
    before = database.read_bytes()
    with pytest.raises(InstallationError, match="does not match the schema"):
        ManagedStore.initialize(tmp_path)
    assert database.read_bytes() == before

def test_a_schema_newer_than_this_code_understands_is_refused_not_rewritten(tmp_path):
    ManagedStore.initialize(tmp_path)
    database = tmp_path / "managed" / "installer.db"
    with sqlite3.connect(database) as connection:
        connection.execute(f"PRAGMA user_version={ManagedStore.SCHEMA_VERSION + 1}")
    before = database.read_bytes()
    with pytest.raises(InstallationError, match="newer"):
        ManagedStore(tmp_path)
    with pytest.raises(InstallationError, match="newer"):
        ManagedStore.initialize(tmp_path)
    assert database.read_bytes() == before

def test_resume_acknowledgement_cannot_erase_a_newer_stop(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    observed = store.request_cancel(run["id"])
    newer = ManagedStore(tmp_path).request_cancel(run["id"])
    with store.exclusive() as fence:
        store.acknowledge_cancel(run["id"], observed, fence)
        assert store.cancellation_requested(run["id"]) == newer
        store.acknowledge_cancel(run["id"], newer, fence)
    assert store.cancellation_requested(run["id"]) == 0

def test_active_runs_includes_a_succeeded_run_still_billing_a_renderer(tmp_path):
    from installer.managed.orchestrator import save_json

    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    with store.exclusive() as fence:
        intent = store.reserve_intent(run["id"], "pod", {"role": "renderer"}, key="renderer")
        store.claim_intent(intent["id"], fence)
        store.finish_intent(intent["id"], "succeeded", resource_id="pod1", fence=fence)
    store.update_run(run["id"], "succeeded")
    location = store.directory / "runs" / run["id"] / "plan.json"
    save_json(location, {"deadline_at": 9_999_999_999})
    active = store.active_runs()
    assert [row["id"] for row in active] == [run["id"]]

    save_json(location, {"deadline_at": 1})
    assert store.active_runs() == []

def test_active_runs_includes_every_non_terminal_run_regardless_of_kind(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    setup_run = store.start_run(kind="setup")
    module_run = store.start_run(kind="module:landscapes")
    ids = {row["id"] for row in store.active_runs()}
    assert ids == {setup_run["id"], module_run["id"]}
    store.update_run(setup_run["id"], "cancelled")
    assert {row["id"] for row in store.active_runs()} == {module_run["id"]}

def test_resource_ids_spans_every_run(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    first_run = store.start_run()
    with store.exclusive() as fence:
        intent = store.reserve_intent(first_run["id"], "volume", {}, key="volume")
        store.claim_intent(intent["id"], fence)
        store.finish_intent(intent["id"], "succeeded", resource_id="volume1", fence=fence)
    store.update_run(first_run["id"], "succeeded")
    second_run = store.start_run()
    with store.exclusive() as fence:
        intent = store.reserve_intent(second_run["id"], "pod", {}, key="renderer")
        store.claim_intent(intent["id"], fence)
        store.finish_intent(intent["id"], "succeeded", resource_id="pod1", fence=fence)
    assert store.resource_ids() == {"volume1", "pod1"}

@pytest.mark.skipif(os.name != "nt", reason="Windows-only data-directory guard")
def test_windows_refuses_a_data_directory_outside_the_user_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "profile"))
    with pytest.raises(InstallationError, match="user profile"):
        ManagedStore(tmp_path / "elsewhere")
    with pytest.raises(InstallationError, match="user profile"):
        ManagedStore.initialize(tmp_path / "elsewhere")
    monkeypatch.delenv("USERPROFILE", raising=False)
    with pytest.raises(InstallationError, match="user profile"):
        ManagedStore(tmp_path / "profile" / "data")

@pytest.mark.skipif(os.name == "nt", reason="checks the guard on the other systems")
def test_windows_guard_is_inert_off_windows(tmp_path, monkeypatch):
    
    monkeypatch.delenv("USERPROFILE", raising=False)
    ManagedStore(tmp_path / "anywhere")
