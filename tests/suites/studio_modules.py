""""""
import json
import time

import httpx
import pytest

from server.readiness import ReadinessService
from server.studio_modules import ModuleError, RPGModule

@pytest.fixture
def module(tmp_path):
    package = tmp_path / "package"
    package.mkdir()
    for name in ("genre", "recipes", "install"):
        (package / f"{name}.json").write_text("{}")
    requirements = {"nodes": ["Loader", "Sample"], "models": {"Loader": {"model": ["rpg.safetensors"]}}}
    (package / "requirements.json").write_text(json.dumps(requirements))
    now = [time.time()]
    nodes = {"Loader": {"input": {"required": {"model": [["rpg.safetensors"]]}}}, "Sample": {}}

    def handler(request):
        if request.url.path == "/system_stats":
            return httpx.Response(200, json={"system": {}, "devices": []})
        return httpx.Response(200, json=nodes)

    service = ReadinessService(tmp_path / "data", transport=httpx.MockTransport(handler), clock=lambda: now[0])
    result = RPGModule(service, package, lambda: None)
    service.module_probe = result.probe
    service.renderer_probe = result.renderer_inventory
    service.configure({"renderer_mode": "local", "comfy_url": "http://renderer.test"})
    result.test_clock = now
    result.test_nodes = nodes
    return result

def test_install_receipt_needs_renderer_evidence(module):
    assert not module.installed()
    module.install()
    assert module.installed()
    assert module.probe()["status"] == "needs_attention"
    snapshot = module.readiness.check("renderer")
    assert snapshot["module"]["status"] == "ready"
    assert snapshot["module"]["installed"] is True

def test_reconnect_after_expiration_preserves_catalogue_access(module):
    module.install()
    module.readiness.check("renderer")
    module.test_clock[0] += 301
    assert module.probe()["code"] == "rpg_reconnect_required"
    assert module.probe()["installed"] is True
    assert module.readiness.check("renderer")["module"]["status"] == "ready"

def test_restart_invalidates_evidence_without_removing_installation(module):
    module.install()
    module.readiness.check("renderer")
    module.readiness.session_id = "new-session"
    assert module.probe()["code"] == "rpg_reconnect_required"
    assert module.installed()

def test_missing_model_is_repairable_on_same_renderer(module):
    module.install()
    module.test_nodes["Loader"]["input"]["required"]["model"] = [[]]
    failed = module.readiness.check("renderer")["module"]
    assert failed["code"] == "rpg_components_missing"
    assert "rpg.safetensors" in failed["message"]
    module.test_nodes["Loader"]["input"]["required"]["model"] = ["COMBO", {"options": ["rpg.safetensors"]}]
    assert module.readiness.check("renderer")["module"]["status"] == "ready"

def test_new_renderer_never_inherits_old_evidence(module):
    module.install()
    module.readiness.check("renderer")
    module.readiness.configure({"comfy_url": "http://another-renderer.test"})
    assert module.probe()["code"] == "rpg_reconnect_required"

def test_changed_package_requires_explicit_repair_keeps_catalog(module):
    module.install()
    original = module.catalog.stat().st_ino
    (module.package_root / "genre.json").write_text('{"version":2}')
    assert module.probe()["code"] == "rpg_repair_required"
    module.install()
    assert module.installed()
    assert module.catalog.stat().st_ino == original

def test_incomplete_package_never_creates_catalog(module):
    (module.package_root / "recipes.json").unlink()
    with pytest.raises(ModuleError):
        module.install()
    assert not module.catalog.exists()

def test_package_validation_failure_does_not_activate(module):
    def fail():
        raise ModuleError("Invalid package")
    module.validate_package = fail
    with pytest.raises(ModuleError):
        module.install()
    assert not module.installed()
    assert not module.catalog.exists()

def test_snapshot_has_no_network_side_effect(module):
    module.install()
    module.readiness.check("renderer")
    def fail(*args):
        raise AssertionError("Snapshots must not inspect a provider")
    module.renderer_inventory = fail
    assert module.readiness.snapshot()["module"]["status"] == "ready"
