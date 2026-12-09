""""""
from pathlib import Path
from unittest.mock import Mock

from farm.runpod import managed_preflight as subject, preflight
from installer.managed import models

SETTINGS = {"SETUP_RENDERER_MODE": "rented", "CIVITAI_TOKEN": "test-token"}

def test_browser_checks_the_managed_manifest(monkeypatch):
    seen = []
    monkeypatch.setattr(models, "preflight_access", lambda manifest, credentials: seen.append(manifest))
    rows = preflight.files(SETTINGS)
    manifest = models.load_manifest("rpg")
    assert seen == [manifest]
    assert {row.label for row in rows} == {Path(entry["path"]).name for entry in manifest["files"]}
    assert "krea2_darkbrush.safetensors" in {row.label for row in rows}
    for entry, row in zip(manifest["files"], rows):
        assert row.status == (preflight.NOTE if "seed" in entry else preflight.PASS)

def test_managed_access_failure_blocks_the_card_and_paid_preflight(monkeypatch):
    def denied(*args):
        raise models.ModelAccessError("Download access refused for required RPG asset.")
    monkeypatch.setattr(models, "preflight_access", denied)
    assert not preflight.downloads_check(SETTINGS).ready
    assert preflight.downloads(SETTINGS).status == preflight.FAIL

def _plan():
    return {"download": {"type": "gpu", "hourly": 0.31},
            "render": [{"id": "Test GPU", "memory_gb": 48, "hourly": 1.17}],
            "data_center": "TEST-1", "volume_size_gb": 70,
            "volume_monthly_usd": 4.9, "max_total": 8}

def test_disk_offer_uses_actual_plan_and_manifest(monkeypatch):
    monkeypatch.setattr(subject, "_models_recorded", lambda *args: True)
    store, provider = Mock(), Mock()
    store.read_settings.return_value = {"volume_id": "owned-volume"}
    provider.volume.return_value = {"id": "owned-volume", "size": 70}
    monkeypatch.setattr(subject, "_plan", lambda settings: (store, provider, _plan()))
    report = preflight.disk_check(SETTINGS)
    assert report.completed
    rows = {row.id: row for row in report.rows}
    provider.volume.assert_called_once_with("owned-volume")
    assert "5 RPG model files" in rows["disk.what"].summary
    assert "70 GB" in rows["disk.what"].summary
    assert "GPU preparation at $0.31/hour" in rows["disk.how"].summary
    assert "$4.90/month" in rows["disk.after"].summary

def test_machine_offer_uses_saved_rate_and_shutdown_contract(monkeypatch):
    from farm.runpod import managed_control
    monkeypatch.setattr(managed_control, "state", lambda settings: None)
    store = Mock()
    store.read_settings.return_value = {}
    monkeypatch.setattr(subject, "_plan", lambda settings: (store, None, _plan()))
    rows = {row.id: row for row in preflight.machine_check(SETTINGS).rows}
    assert "$1.17/hour" in rows["machine.card"].summary
    assert "$8.00" in rows["machine.bills"].summary
    assert "fixed deadline" in rows["machine.watch"].summary

def test_provider_error_does_not_leak_exception_details(monkeypatch):
    def fail(settings):
        raise ValueError("private-provider-response")
    monkeypatch.setattr(subject, "_plan", fail)
    for report in (preflight.disk_check(SETTINGS), preflight.machine_check(SETTINGS)):
        assert not report.ready
        assert "private-provider-response" not in str(report)

def _store(tmp_path, *, volume_id=""):
    from installer.managed.orchestrator import save_json
    from installer.managed.store import ManagedStore
    store = ManagedStore.initialize(tmp_path / "data")
    run = store.start_run()
    save_json(store.directory / "runs" / run["id"] / "plan.json", {"account_id": "a", **_plan(), "max_hourly": 2.0})
    if volume_id:
        store.write_settings({"volume_id": volume_id})
    return store

def _plan_seams(monkeypatch, store, provider):
    monkeypatch.setattr(subject, "ManagedStore", lambda _directory: store)
    monkeypatch.setattr(subject, "RunPod", lambda _key: provider)

def test_a_saved_plan_is_not_shown_until_a_disk_holds_it_to_its_region(tmp_path, monkeypatch):
    store, provider = _store(tmp_path), Mock()
    _plan_seams(monkeypatch, store, provider)
    fresh = {"data_center": "FRESH-1"}
    monkeypatch.setattr(subject.Installer, "quote", lambda self: fresh)
    assert subject._plan({**SETTINGS, "FARM_DATA": str(tmp_path / "data")})[2] is fresh

def test_a_disk_keeps_its_saved_region(tmp_path, monkeypatch):
    store, provider = _store(tmp_path, volume_id="owned-volume"), Mock()
    provider.account.return_value = {"id": "a"}
    _plan_seams(monkeypatch, store, provider)
    monkeypatch.setattr(subject.Installer, "quote", lambda self: _never())
    assert subject._plan({**SETTINGS, "FARM_DATA": str(tmp_path / "data")})[2]["data_center"] == "TEST-1"

def _never():
    raise AssertionError("a disk cannot move, so its region is not chosen again")

def _machine(monkeypatch, tmp_path, rows):
    from farm.runpod import managed_control
    monkeypatch.setattr(managed_control, "state", lambda settings: None)
    store, provider = _store(tmp_path, volume_id="owned-volume"), Mock()
    provider.availability.return_value = rows
    monkeypatch.setattr(subject, "_plan", lambda settings: (store, provider, {**_plan(), "max_hourly": 2.0}))
    return {row.id: row for row in preflight.machine_check(SETTINGS).rows}

def test_the_plan_screen_names_what_the_disks_region_has_now(tmp_path, monkeypatch):
    rows = _machine(monkeypatch, tmp_path, [
        {"id": "Test GPU", "availability": "NONE"},
        {"id": "NVIDIA GeForce RTX 4090", "availability": "LOW", "price": {"secure": 0.89},
         "memory": 24, "manufacturer": "NVIDIA"}])
    assert "NVIDIA GeForce RTX 4090, 24 GB, $0.89/hour in TEST-1." in rows["machine.card"].summary
    assert rows["machine.card"].status == preflight.PASS

def test_the_plan_screen_says_setup_waits_when_the_disks_region_is_empty(tmp_path, monkeypatch):
    rows = _machine(monkeypatch, tmp_path, [{"id": "Test GPU", "availability": "NONE"}])
    assert "No GPU is free in TEST-1 right now" in rows["machine.card"].summary
    assert rows["machine.card"].status == preflight.NOTE

def test_empty_stock_anywhere_never_blocks_the_button(monkeypatch):
    from installer.managed.planning import NoStock
    def empty(settings):
        raise NoStock("none")
    monkeypatch.setattr(subject, "_plan", empty)
    for report in (preflight.disk_check(SETTINGS), preflight.machine_check(SETTINGS)):
        assert report.ready
        assert report.rows[0].status == preflight.NOTE
