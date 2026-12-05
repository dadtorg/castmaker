""""""
from __future__ import annotations

import copy
import socket

import pytest

from installer.managed import modules, models
from installer.managed.agent import AgentError
from installer.managed.orchestrator import Installer, InstallationError, read_json, save_json
from installer.managed.provider import ProviderError
from installer.managed.store import ManagedStore

IMAGE = {"download": "castden/comfyui@sha256:" + "a" * 64,
         "renderer": "castden/comfyui@sha256:" + "b" * 64, "version": "2026.1"}

def manifest(*, name="landscapes", filename="landscape.safetensors", auth="none", seed=False):
    row = {"group": "styles", "path": "loras/" + filename, "bytes": 1000, "sha256": "c" * 64,
           "url": "https://civitai.com/api/download/models/123?fileId=456", "auth": auth}
    if seed:
        row.update(seed=filename, url=None, auth="none")
    if auth == "huggingface":
        row["url"] = "https://huggingface.co/example/models/resolve/" + "a" * 40 + "/model.safetensors"
    return {"schema": 1, "module": name, "version": "1", "files": [row]}

def model_receipt(document):
    entries = modules._files(document)
    return {"manifest_sha256": models.manifest_digest(document), "files": entries,
            "total_bytes": sum(item["bytes"] for item in entries)}

class Provider:
    def __init__(self):
        self.identity, self.credit = "account1", 18.0
        self.calls, self.instances, self.bodies = [], {}, []
        self.loss, self.refuse = False, False
        self.size, self.grown = 50, []

    def account(self):
        self.calls.append("account")
        return {"id": self.identity, "balance": self.credit}

    def volume(self, identifier):
        self.calls.append("volume")
        return {"id": identifier, "size": self.size, "dataCenter": "US-TEST-1"}

    def grow_volume(self, identifier, size_gb):
        self.calls.append("grow")
        self.grown.append((identifier, size_gb))
        self.size = size_gb
        return {"id": identifier, "size": size_gb}

    def cpu_availability(self, region):
        self.calls.append("cpu-capacity")
        return [{"id": "cpu1", "availability": "HIGH", "vcpu": {"min": 2, "max": 32}, "price": {"securePerVcpu": .02}}]

    def availability(self, region):
        self.calls.append("gpu-capacity")
        return [{"id": "gpu1", "availability": "HIGH", "price": {"secure": .5}}]

    def create_volume(self, **_kwargs):
        pytest.fail("A module attempted to create a drive")

    def create_pod(self, body):
        self.calls.append("create-pod")
        self.bodies.append(copy.deepcopy(body))
        if self.loss:
            raise ProviderError("lost", "The create reply was lost.", ambiguous=True)
        if self.refuse:
            raise ProviderError("unavailable", "The selected capacity is unavailable.", status=409)
        identifier = "pod" + str(len(self.bodies))
        self.instances[identifier] = {"id": identifier, **body}
        return self.instances[identifier]

    def pod(self, identifier):
        self.calls.append("pod")
        if identifier not in self.instances:
            raise ProviderError("missing", "This pod is absent.", status=404)
        return self.instances[identifier]

    def pods(self):
        self.calls.append("pods")
        return list(self.instances.values())

    def terminate_pod(self, identifier):
        self.calls.append("terminate")
        self.instances.pop(identifier, None)

@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    def deny(*_args, **_kwargs):
        pytest.fail("Module tests cannot open network connections")
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(socket.socket, "connect_ex", deny)

@pytest.fixture
def installation(tmp_path, monkeypatch):
    base = manifest(name="rpg", filename="base.safetensors", seed=True)
    base["files"][0]["group"] = "rpg"
    monkeypatch.setattr(models, "load_manifest", lambda _group: copy.deepcopy(base))
    preflights = []
    monkeypatch.setattr(models, "preflight_access",
                        lambda doc, credentials, accepted_origins=(): preflights.append((doc, credentials, tuple(accepted_origins))))
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"account_id": "account1", "runpod_api_key": "private-runpod-fixture", "civitai_token": "private-model-fixture",
                          "volume_id": "volume1", "data_center_id": "US-TEST-1", "pod_id": "existing-renderer"})
    setup = store.start_run()
    root = store.directory / "runs" / setup["id"]
    digest = models.manifest_digest(base)
    save_json(root / "plan.json", {"manifest_digest": digest, "account_id": "account1", "data_center": "US-TEST-1", "images": IMAGE})
    save_json(root / "models.json", model_receipt(base))
    save_json(root / "complete.json", {"run_id": setup["id"], "manifest_digest": digest, "volume_id": "volume1", "data_center": "US-TEST-1", "images": IMAGE})
    store.update_run(setup["id"], "succeeded")
    provider, guards, tasks = Provider(), [], {}
    class Agent:
        def __init__(self, identifier, token):
            self.identifier = identifier
        def status(self):
            env = provider.instances[self.identifier]["env"]
            return {"product": "castden-agent", "protocol_version": 1, "instance_id": env["CASTDEN_INSTANCE_ID"],
                    "role": "download", "image_version": IMAGE["version"], "ready": True,
                    "storage": {"network_verified": True, "quota_bytes": provider.size * 1_000_000_000}}
        def task(self, identifier, wait=None):
            if identifier not in tasks:
                raise AgentError("This task is absent.", status=404)
            return tasks[identifier]
        def install(self, identifier, document, accepted_origins=()):
            tasks[identifier] = {"id": identifier, "digest": models.manifest_digest(document), "status": "succeeded",
                                 "receipt": model_receipt(document), "accepted_origins": tuple(accepted_origins)}
            return tasks[identifier]
    class FastInstaller(Installer):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs, clock=lambda: 100.0, wait=lambda _seconds: None, agent_factory=Agent)
    monkeypatch.setattr(modules, "Installer", FastInstaller)
    return store, provider, base, guards, preflights, tasks

def run(installation, document=None, plan=None):
    store, provider, _base, guards, *_ = installation
    document = document or manifest()
    plan = plan or modules.module_plan(store, provider, document)
    return modules.module_install(store, provider, document, plan, emit=lambda _message: None,
                                  guard_start=lambda _store, identifier: guards.append(identifier))

def test_plan_reuses_qualified_drive_and_quotes_download_only(installation):
    store, provider, *_ = installation
    plan = modules.module_plan(store, provider, manifest())
    assert plan["download"]["type"] == "cpu" and plan["render"] == []
    assert plan["mode"] == "model-only" and plan["volume_id"] == "volume1"
    assert plan["images"] == IMAGE
    assert set(provider.calls) == {"account", "volume", "cpu-capacity", "gpu-capacity"}
    assert store.latest_run("module:landscapes") is None
    assert "private" not in str(plan)

def test_missing_base_refuses_before_any_provider_call(tmp_path):
    provider = Provider()
    with pytest.raises(InstallationError, match="qualify"):
        modules.module_plan(ManagedStore(tmp_path), provider, manifest())
    assert provider.calls == []

@pytest.mark.parametrize("kind", ["sha", "bytes", "case"])
def test_conflicting_rpg_pin_refuses_before_any_provider_call(installation, kind):
    store, provider, base, *_ = installation
    document = manifest(filename="base.safetensors")
    if kind == "sha":
        document["files"][0]["sha256"] = "d" * 64
    elif kind == "bytes":
        document["files"][0]["bytes"] = 2000
    else:
        document["files"][0].update(path="loras/BASE.safetensors", sha256="d" * 64)
    with pytest.raises(models.ModelManifestError, match="conflicts"):
        modules.module_plan(store, provider, document)
    assert provider.calls == []

def test_matching_base_pin_and_bundled_seed_are_compatible(installation):
    store, provider, base, *_ = installation
    document = {**base, "module": "styles"}
    assert modules.module_plan(store, provider, document)["inventory"]["files"] == 1

def test_unknown_seed_refuses_before_any_provider_call(installation):
    store, provider, *_ = installation
    with pytest.raises(models.ModelManifestError, match="seed"):
        modules.module_plan(store, provider, manifest(seed=True))
    assert provider.calls == []

@pytest.mark.parametrize("auth", ["civitai", "huggingface"])
def test_unconfigured_download_access_refuses_before_resources(installation, auth):
    store, provider, *_ = installation
    store.write_settings({"civitai_token": ""})
    with pytest.raises(models.ModelAccessError):
        modules.module_plan(store, provider, manifest(auth=auth))
    assert provider.calls == []

def test_wrong_account_never_rents_compute(installation):
    store, provider, *_ = installation
    provider.identity = "other-account"
    with pytest.raises(InstallationError, match="account"):
        modules.module_plan(store, provider, manifest())
    assert provider.calls == ["account"]

def test_install_verifies_models_releases_compute_and_preserves_renderer(installation):
    store, provider, _base, guards, preflights, tasks = installation
    complete = run(installation)
    assert complete["mode"] == "model-only" and complete["compute"] == "released"
    assert complete["catalog_activated"] is False and complete["render_qualified"] is False
    assert len(guards) == 1 and len(preflights) == 1 and len(tasks) == 1
    assert provider.calls.count("create-pod") == 1 and provider.calls.count("terminate") == 1
    assert provider.instances == {}
    body = provider.bodies[0]
    assert "cpu" in body and "gpu" not in body and body["ports"] == ["19124/http"]
    assert body["env"]["CASTDEN_ROLE"] == "download" and "COMFY_WEB_PASSWORD" not in body["env"]
    assert store.read_settings()["pod_id"] == "existing-renderer"
    assert store.latest_run("module:landscapes")["status"] == "succeeded"
    root = store.directory / "runs" / complete["run_id"]
    assert read_json(root / "complete.json") == complete
    assert (root / "manifest.json").stat().st_mode & 0o777 == 0o600

def test_completed_identical_module_does_not_reinstall_or_recheck_model_origin(installation):
    first = run(installation)
    store, provider, _base, guards, preflights, _tasks = installation
    second = run(installation)
    assert second == first
    assert provider.calls.count("create-pod") == 1
    assert len(preflights) == 1 and len(guards) == 1

def test_changed_manifest_cannot_replace_unfinished_run(installation):
    store, provider, *_ = installation
    provider.loss = True
    with pytest.raises(InstallationError):
        run(installation)
    changed = manifest()
    changed["files"][0]["sha256"] = "d" * 64
    with pytest.raises(InstallationError, match="different requirements"):
        modules.module_plan(store, provider, changed)
    assert provider.calls.count("create-pod") == 1

def test_unknown_creation_never_replays_and_retains_budget(installation):
    store, provider, *_ = installation
    provider.loss = True
    document = manifest()
    original = modules.module_plan(store, provider, document, max_total=3)
    for _ in range(2):
        with pytest.raises(InstallationError):
            run(installation, document, original)
        provider.credit -= .1
    assert provider.calls.count("create-pod") == 1
    latest = store.latest_run("module:landscapes")
    saved = read_json(store.directory / "runs" / latest["id"] / "plan.json")
    assert saved["balance"] == 18 and saved["max_total"] == 3
    assert store.intents(latest["id"])[0]["status"] == "ambiguous"
    resumed = modules.module_plan(store, provider, document, max_total=8)
    assert resumed["balance"] == 18 and resumed["max_total"] == 3
    with pytest.raises(InstallationError, match="limits"):
        modules.module_plan(store, provider, document, max_total=2)

def test_failed_access_check_happens_before_run_or_resource_creation(installation, monkeypatch):
    store, provider, *_ = installation
    plan = modules.module_plan(store, provider, manifest())
    def refuse(*_args, **_kwargs):
        raise models.ModelAccessError("Origin refused access.")
    monkeypatch.setattr(models, "preflight_access", refuse)
    with pytest.raises(models.ModelAccessError):
        run(installation, plan=plan)
    assert "create-pod" not in provider.calls and store.latest_run("module:landscapes") is None

def test_saved_verified_models_resume_with_cleanup_only(installation):
    store, provider, _base, guards, preflights, _tasks = installation
    document = manifest()
    plan = modules.module_plan(store, provider, document)
    saved = store.start_run("module:landscapes")
    root = store.directory / "runs" / saved["id"]
    save_json(root / "manifest.json", document)
    save_json(root / "plan.json", {**plan, "deadline_at": 90})
    save_json(root / "models.json", model_receipt(document))
    result = run(installation, document, plan)
    assert result["compute"] == "released" and store.run(saved["id"])["status"] == "succeeded"
    assert "create-pod" not in provider.calls and guards == [] and preflights == []

def test_spent_budget_cannot_start_new_epoch_or_compute(installation):
    store, provider, *_ = installation
    document = manifest()
    plan = modules.module_plan(store, provider, document, max_total=3)
    saved = store.start_run("module:landscapes")
    root = store.directory / "runs" / saved["id"]
    save_json(root / "manifest.json", document)
    save_json(root / "plan.json", {**plan, "deadline_at": 90})
    provider.credit = 14
    with pytest.raises(InstallationError, match="spending limit"):
        run(installation, document, plan)
    assert "create-pod" not in provider.calls
    assert read_json(root / "plan.json")["balance"] == 18

def test_new_version_after_success_is_an_explicit_new_model_run(installation):
    first = run(installation)
    document = manifest()
    document["version"] = "2"
    document["files"][0]["sha256"] = "d" * 64
    second = run(installation, document)
    assert first["run_id"] != second["run_id"] and second["version"] == "2"
    assert installation[1].calls.count("create-pod") == 2

ORIGIN_IMAGE = {**IMAGE, "version": modules.ORIGIN_IMAGE_VERSION}

def own_host_manifest(name="landscapes"):
    """"""
    return {"schema": 1, "module": name, "version": "1",
            "origins": [{"name": "own", "base": "https://cdn.example.org/models/"}],
            "files": [{"group": "styles", "path": "loras/landscape.safetensors", "bytes": 1000, "sha256": "c" * 64,
                       "url": "https://cdn.example.org/models/landscape.safetensors", "auth": "none"}]}

def qualified_on(store, image):
    run = modules.qualifying_run(store)
    for name in ("plan.json", "complete.json"):
        path = store.directory / "runs" / run["id"] / name
        save_json(path, {**read_json(path), "images": image})

def test_a_rerent_does_not_hide_the_run_that_qualified_the_drive(installation):
    store, provider, base, *_ = installation
    rerent = store.start_run()
    save_json(store.directory / "runs" / rerent["id"] / "complete.json",
              {"run_id": rerent["id"], "reattach_of": "earlier", "manifest_digest": models.manifest_digest(base),
               "volume_id": "volume1", "data_center": "US-TEST-1", "images": IMAGE})
    store.update_run(rerent["id"], "succeeded")
    assert modules.qualifying_run(store)["id"] != rerent["id"]
    assert run(installation)["compute"] == "released"

def test_an_unconfirmed_pack_host_refuses_before_any_provider_call(installation):
    store, provider, *_ = installation
    qualified_on(store, ORIGIN_IMAGE)
    with pytest.raises(models.ModelAccessError, match="cdn.example.org"):
        modules.module_plan(store, provider, own_host_manifest())
    assert provider.calls == []

def test_a_drive_on_an_image_without_host_consent_refuses_before_renting(installation):
    store, provider, *_ = installation
    with pytest.raises(InstallationError, match="current Castmaker image"):
        modules.module_plan(store, provider, own_host_manifest(), accepted_origins=["cdn.example.org"])
    assert provider.calls == []

def test_a_confirmed_pack_host_reaches_the_access_check_and_the_pod(installation, monkeypatch):
    store, provider, _base, guards, preflights, tasks = installation
    qualified_on(store, ORIGIN_IMAGE)
    monkeypatch.setitem(IMAGE, "version", modules.ORIGIN_IMAGE_VERSION)  
    document = own_host_manifest()
    plan = modules.module_plan(store, provider, document, accepted_origins=["cdn.example.org"])
    assert plan["hosts"] == ["cdn.example.org"]
    modules.module_install(store, provider, document, plan, emit=lambda _message: None,
                           guard_start=lambda _store, identifier: guards.append(identifier),
                           accepted_origins=["cdn.example.org"])
    assert preflights[-1][2] == ("cdn.example.org",)
    assert [task["accepted_origins"] for task in tasks.values()] == [("cdn.example.org",)]

def test_a_module_without_its_own_host_sends_no_consent_at_all(installation):
    *_, preflights, tasks = installation
    run(installation)
    assert preflights[-1][2] == () and [task["accepted_origins"] for task in tasks.values()] == [()]

@pytest.fixture
def registry(installation, tmp_path, monkeypatch):
    """"""
    from installer import themes
    entries = {}

    def add(gid, document, budget=None, hosts=()):
        folder = tmp_path / "themes" / gid
        folder.mkdir(parents=True)
        save_json(folder / "install.json", document)
        entries[gid] = {"id": gid, "digest": "e" * 64, "consent": {"hosts": list(hosts), "model_budget": budget}}

    monkeypatch.setattr(themes, "installed", lambda _root: {"schema": 1, "themes": entries})
    monkeypatch.setattr(themes, "package_roots_for", lambda _root, gid, _digest: tmp_path / "themes" / gid)
    return add

def test_any_installed_theme_with_files_off_the_drive_is_pending(installation, registry):
    store, *_ = installation
    registry("backwoods", manifest(name="backwoods"), budget=2)
    rows = modules.pending_themes(store)
    assert [row["id"] for row in rows] == ["backwoods"] and rows[0]["model_budget"] == 2

def test_a_theme_using_only_base_files_is_never_pending(installation, registry):
    store, _provider, base, *_ = installation
    registry("echoes", {**base, "module": "echoes"})
    assert modules.pending_themes(store) == []

def live(installation):
    """"""
    store, provider, *_ = installation
    provider.instances["renderer1"] = {"id": "renderer1", "status": "RUNNING", "env": {"CASTDEN_ROLE": "renderer"}}
    store.write_settings({"pod_id": "renderer1", "renderer_mode": "runpod", "agent_token": "agent-fixture"})
    setup = store.latest_run("setup")
    path = store.directory / "runs" / setup["id"] / "plan.json"
    save_json(path, {**read_json(path), "deadline_at": 10_000.0, "balance": 18.0, "max_total": 8.0})

def test_a_prepared_theme_stops_being_pending_until_the_drive_changes(installation, registry):
    store, provider, *_ = installation
    live(installation)
    registry("backwoods", manifest(name="backwoods"), budget=2)
    [row] = modules.prepare_themes(store, provider)
    assert row["status"] == "ready" and modules.pending_themes(store) == []
    store.write_settings({"volume_id": "volume2"})
    assert [row["id"] for row in modules.pending_themes(store)] == ["backwoods"]

def test_a_theme_installs_through_the_running_renderer_and_rents_nothing(installation, registry):
    store, provider, _base, _guards, _preflights, tasks = installation
    live(installation)
    registry("backwoods", manifest(name="backwoods"), budget=2)
    modules.prepare_themes(store, provider)
    assert "create-pod" not in provider.calls and len(tasks) == 1
    complete = read_json(store.directory / "runs" / store.latest_run("module:backwoods")["id"] / "complete.json")
    assert complete["compute"] == "renderer" and complete["renderer"] == "renderer1"

def test_with_no_renderer_running_every_theme_waits_and_nothing_is_rented(installation, registry):
    store, provider, *_ = installation
    registry("backwoods", manifest(name="backwoods"), budget=2)
    [row] = modules.prepare_themes(store, provider, explicit=True)
    assert row["status"] == "waiting" and "create-pod" not in provider.calls

def test_a_theme_without_a_budget_waits_and_rents_nothing(installation, registry):
    store, provider, *_ = installation
    live(installation)
    registry("backwoods", manifest(name="backwoods"))
    [row] = modules.prepare_themes(store, provider)
    assert row["status"] == "waiting" and "create-pod" not in provider.calls

def test_one_theme_failing_does_not_stop_another(installation, registry):
    store, provider, *_ = installation
    live(installation)
    registry("alpha", own_host_manifest(name="alpha"), budget=2)
    registry("beta", manifest(name="beta"), budget=2)
    rows = {row["id"]: row for row in modules.prepare_themes(store, provider)}
    assert rows["alpha"]["status"] == "needs_attention" and rows["beta"]["status"] == "ready"

def test_the_renderer_link_refuses_a_folder_with_no_installation(tmp_path):
    from installer.managed import renderer_link
    with pytest.raises(renderer_link.LinkError, match="no managed installation"):
        renderer_link.renderer_link(tmp_path)

def test_the_renderer_link_names_every_missing_value(installation, monkeypatch):
    from installer.managed import renderer_link, orchestrator as orch
    store, *_ = installation
    monkeypatch.setattr(orch, "release_images", lambda: dict(IMAGE))
    with pytest.raises(renderer_link.LinkError, match="agent_token") as refused:
        renderer_link.renderer_link(store.directory.parent)
    assert "comfy_token" in str(refused.value)

def test_the_renderer_link_answers_from_a_complete_record(installation, monkeypatch):
    from installer.managed import renderer_link, orchestrator as orch
    store, *_ = installation
    monkeypatch.setattr(orch, "release_images", lambda: dict(IMAGE))
    store.write_settings({"agent_token": "a" * 48, "comfy_web_password": "p" * 32, "volume_size_gb": 50})
    monkeypatch.setattr(type(store), "read_settings", lambda self: {**ManagedStore._read_settings_file(self), "comfy_token": "t" * 60})
    value = renderer_link.renderer_link(store.directory.parent)
    assert (value["image"], value["volume_id"], value["data_center"]) == (IMAGE["renderer"], "volume1", "US-TEST-1")


def big(name="portraits"):
    """A module whose 40 GB base model cannot fit beside the RPG files on a 50 GB drive."""
    document = manifest(name=name, filename=name + ".safetensors")
    document["files"][0].update(path="diffusion_models/" + name + ".safetensors", bytes=40_000_000_000)
    return document

def test_a_module_that_fits_never_grows_the_drive(installation):
    store, provider, *_ = installation
    plan = modules.module_plan(store, provider, manifest())
    assert "volume_grows_from" not in plan and plan["volume_size_gb"] == 50
    run(installation, plan=plan)
    assert provider.grown == []

def test_a_module_too_big_for_the_drive_plans_a_larger_drive_and_grows_it(installation):
    store, provider, *_ = installation
    plan = modules.module_plan(store, provider, big())
    assert plan["volume_grows_from"] == 50 and plan["volume_size_gb"] == 90
    assert plan["volume_monthly_usd"] == 6.3 and provider.grown == []
    run(installation, document=big(), plan=plan)
    assert provider.grown == [("volume1", 90)] and store.read_settings()["volume_size_gb"] == 90
    assert provider.bodies[0]["env"]["CASTDEN_VOLUME_BYTES"] == str(90 * 1_000_000_000)

def test_a_theme_too_big_for_the_drive_grows_it_and_waits_for_the_next_start(installation, registry):
    store, provider, _base, _guards, _preflights, tasks = installation
    live(installation)
    registry("portraits", big(), budget=2)
    registry("zeta", manifest(name="zeta"), budget=2)
    rows = {row["id"]: row for row in modules.prepare_themes(store, provider)}
    assert rows["portraits"]["status"] == "waiting" and "from 50 GB to 90 GB" in rows["portraits"]["message"]
    assert rows["zeta"]["status"] == "waiting" and tasks == {} and "create-pod" not in provider.calls
    assert provider.grown == [("volume1", 90)] and store.read_settings()["volume_size_gb"] == 90
    assert [row["id"] for row in modules.pending_themes(store)] == ["portraits", "zeta"]
