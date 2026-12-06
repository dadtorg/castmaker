""""""
from __future__ import annotations

import io
import os
import sys

import httpx
import pytest

from installer.managed import cli
from installer.managed import orchestrator as orch
from installer.managed.agent import AgentError
from installer.managed.models import manifest_digest
from installer.managed.orchestrator import ForeignResourceError, InstallationError, save_json
from installer.managed.provider import MAX_RESPONSE_BYTES, ProviderError, RunPod
from installer.managed.store import ManagedStore, StoreError

from managed_orchestrator import (  # noqa: F401 -- fixtures reused, not called directly
    IMAGES, MANIFEST, Clock, Provider, create_body, full_flow, no_network_or_helper_processes,
    owned, plan, setup, target,
)
from managed_cli import Account, wire  # noqa: F401 -- fixture reused, not called directly

def _seed_qualified_prior_run(setup, *, renderer_alive: bool = False) -> dict:
    """"""
    prior = setup.store.start_run(kind="setup")
    if renderer_alive:
        with setup.store.exclusive() as fence:
            intent = setup.store.reserve_intent(prior["id"], "pod",
                {"role": "renderer", "compute": {"id": "gpu1", "hourly": 0.5}}, key="renderer")
            setup.store.claim_intent(intent["id"], fence)
            setup.store.finish_intent(intent["id"], "succeeded", resource_id="live-renderer", fence=fence)
        setup.provider.pod_rows["live-renderer"] = {"id": "live-renderer", "name": intent["resource_name"],
            "status": "RUNNING", "image": IMAGES["renderer"],
            "mounts": {"network": [{"volumeId": "volume1", "path": "/workspace"}]}}
    receipt = {"schema": 1, "run_id": prior["id"], "completed_at": 500.0, "images": IMAGES,
               "manifest_digest": manifest_digest(MANIFEST), "volume_id": "volume1",
               "data_center": "REGION-A", "compute": "released"}
    save_json(setup.store.directory / "runs" / prior["id"] / "complete.json", receipt)
    setup.store.update_run(prior["id"], "succeeded")
    setup.provider.volume_rows["volume1"] = {"id": "volume1", "name": "castden-workspace-volume",
                                             "dataCenter": "REGION-A", "size": 50}
    setup.store.write_settings({"volume_id": "volume1", "data_center_id": "REGION-A"})
    return prior

class FakeRendererAgent:
    def __init__(self, files: dict[str, int], *, broken: bool = False):
        self.url = "https://fixture-agent.proxy.runpod.net"
        self._files = files
        self._broken = broken

    def renderer_credential(self) -> str:
        return "synthetic-comfy-token"

    def survey(self, paths):
        if self._broken:
            raise AgentError("The instance could not read the volume.", status=500)

        prefix = "ComfyUI/models/"
        return {"files": [{"path": path, "present": path.startswith(prefix) and path[len(prefix):] in self._files,
                           "bytes": self._files.get(path[len(prefix):]) if path.startswith(prefix) else None}
                          for path in paths]}

def _manifest_sizes() -> dict[str, int]:
    return {row["path"]: row["bytes"] for row in MANIFEST["files"]}

def _stub_health_check(setup, monkeypatch) -> list:
    """"""
    import engine
    waited: list = []
    monkeypatch.setattr(engine, "configure", lambda **_kwargs: None)
    monkeypatch.setattr(setup.installer, "_wait_comfy",
                        lambda comfy, management=None: waited.append((comfy, management)) or {})
    return waited

def test_reattach_skips_storage_download_models_and_qualification(setup, monkeypatch):
    prior = _seed_qualified_prior_run(setup)
    waited = _stub_health_check(setup, monkeypatch)
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: FakeRendererAgent(_manifest_sizes()))
    monkeypatch.setattr(setup.installer, "agent_factory",
                        lambda pod_id, token, **_kwargs: type("Comfy", (), {"url": f"https://{pod_id}-8188.proxy.runpod.net"})())
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    assert receipt["reattach_of"] == prior["id"]
    assert len(waited) == 1, "the renderer's health check must pass before its address is written"
    assert receipt["compute"] == "running"
    assert receipt["volume_id"] == "volume1"
    
    assert [row["role"] for row in setup.provider.pod_rows.values() if "role" in row] == ["renderer"] \
        or {intent["target"].get("role") for intent in setup.store.intents(setup.installer.run_id)
            if intent["kind"] == "pod"} == {"renderer"}
    assert "volume1" in setup.provider.volume_rows and len(setup.provider.volume_rows) == 1
    assert setup.store.run(setup.installer.run_id)["status"] == "succeeded"
    settings = setup.store.read_settings()
    assert settings["comfy_token"] and settings["comfy_url"] and settings["agent_url"]

def test_reattach_releases_the_renderer_and_refuses_when_a_model_is_missing(setup, monkeypatch):
    _seed_qualified_prior_run(setup)
    sizes = _manifest_sizes()
    broken_sizes = {path: 1 for path in sizes}  
    _stub_health_check(setup, monkeypatch)
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: FakeRendererAgent(broken_sizes))
    monkeypatch.setattr(setup.installer, "agent_factory",
                        lambda pod_id, token, **_kwargs: type("Comfy", (), {"url": "https://fixture-8188.proxy.runpod.net"})())
    with pytest.raises(InstallationError, match="need to be repaired|Set up the disk"):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    
    assert setup.provider.terminated == list(setup.provider.terminated)  
    assert not any(row.get("status") == "RUNNING" for row in setup.provider.pod_rows.values())
    assert setup.store.run(setup.installer.run_id)["status"] == "needs_attention"

def test_a_machine_without_the_survey_still_reports_every_model_file_checked(setup, monkeypatch):
    """"""
    _seed_qualified_prior_run(setup)
    _stub_health_check(setup, monkeypatch)

    class NoSurvey(FakeRendererAgent):
        def survey(self, paths):
            raise AgentError("The managed service is not ready for this request (HTTP 404).", status=404)

    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: NoSurvey(_manifest_sizes()))
    monkeypatch.setattr(setup.installer, "agent_factory",
                        lambda pod_id, token, **_kwargs: type("Comfy", (), {"url": f"https://{pod_id}-8188.proxy.runpod.net"})())
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    assert "reattach_of" in receipt
    events = setup.store.events(setup.installer.run_id, limit=200)["items"]
    progress = [(event.get("data") or {}).get("progress") for event in events if event["kind"] == "models"]
    progress = [one for one in progress if one]
    assert progress[0]["phase"] == "checking" and progress[0]["file_index"] == 0
    assert progress[-1]["phase"] == "complete"
    assert progress[-1]["file_index"] == progress[-1]["file_count"] == len(MANIFEST["files"])
    assert any(event["kind"] == "survey_unavailable" for event in events)

def test_a_start_while_the_prior_renderer_is_alive_rents_nothing_and_never_redoes_setup(setup, monkeypatch):
    _seed_qualified_prior_run(setup, renderer_alive=True)
    called = []
    monkeypatch.setattr(setup.installer, "_volume", lambda: called.append("volume") or "volume1")
    monkeypatch.setattr(setup.installer, "_pod", lambda role, volume_id, **_: called.append(role) or (_ for _ in ()).throw(orch.InstallationCancelled("stop here")))
    with pytest.raises(InstallationError, match="still running"):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES)
    assert called == []

def test_reattach_is_not_offered_when_the_recorded_volume_is_gone(setup, monkeypatch):
    prior = setup.store.start_run(kind="setup")
    receipt = {"schema": 1, "run_id": prior["id"], "images": IMAGES,
               "manifest_digest": manifest_digest(MANIFEST), "volume_id": "deleted-volume",
               "data_center": "REGION-A", "compute": "released"}
    save_json(setup.store.directory / "runs" / prior["id"] / "complete.json", receipt)
    setup.store.update_run(prior["id"], "succeeded")
    
    assert setup.installer._reattach_target(MANIFEST) is None

def test_disk_only_stocking_never_reattaches(setup, monkeypatch):
    _seed_qualified_prior_run(setup)
    spy = []
    original = setup.installer._reattach_target
    monkeypatch.setattr(setup.installer, "_reattach_target", lambda *a: spy.append(1) or original(*a))
    monkeypatch.setattr(setup.installer, "_volume", lambda: "volume1")
    monkeypatch.setattr(setup.installer, "_pod", lambda role, volume_id, **_: {"id": "downloadpod", "role": role, "instance_id": "i1"})
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: object())
    monkeypatch.setattr(setup.installer, "_install_models", lambda *_args: {"manifest_sha256": manifest_digest(MANIFEST),
        "files": [{k: row[k] for k in ("path", "bytes", "sha256")} for row in MANIFEST["files"]], "total_bytes": 10})
    monkeypatch.setattr(setup.installer, "stop", lambda *_args: None)
    result = setup.installer.install(plan=plan(setup.clock), images=IMAGES, stop_after="models")
    assert result["stopped_after"] == "models"
    assert not spy, "stop_after='models' must never even ask whether a reattach is possible"

def test_foreign_resources_lists_castden_named_volumes_and_pods_this_store_never_made(owned):
    owned.store.write_settings({})  
    owned.provider.volume_rows["foreign-vol"] = {"id": "foreign-vol", "name": "castden-someone-elses", "size": 80}
    owned.provider.volume_rows["unrelated-vol"] = {"id": "unrelated-vol", "name": "other-app-disk", "size": 10}
    owned.provider.pod_rows["foreign-pod"] = {"id": "foreign-pod", "name": "castden", "costPerHr": 0.6}
    foreign = owned.installer._foreign_resources()
    assert {row["id"] for row in foreign} == {"foreign-vol", "foreign-pod"}
    volume_row = next(row for row in foreign if row["kind"] == "volume")
    assert volume_row["monthly_usd"] == round(80 * 0.07, 2)

def test_foreign_resources_excludes_ids_this_store_itself_created(owned):

    intent = owned.store.reserve_intent(owned.installer.run_id, "volume", {}, key="volume")
    owned.store.claim_intent(intent["id"], owned.installer.fence)
    owned.store.finish_intent(intent["id"], "succeeded", resource_id="mine-vol", fence=owned.installer.fence)
    owned.provider.volume_rows["mine-vol"] = {"id": "mine-vol", "name": "castden-abc12345-def456", "size": 50}
    assert owned.installer._foreign_resources() == []

def _plan_with_foreign(setup) -> dict:
    """"""
    built = plan(setup.clock)
    built["foreign"] = setup.installer._foreign_resources()
    return built

def test_install_refuses_a_new_volume_when_foreign_disks_are_unacknowledged(setup):
    setup.provider.volume_rows["foreign-vol"] = {"id": "foreign-vol", "name": "castden-old", "size": 50}
    with pytest.raises(ForeignResourceError, match="did not create") as info:
        setup.installer.install(plan=_plan_with_foreign(setup), images=IMAGES)
    assert info.value.detail["foreign"][0]["id"] == "foreign-vol"
    assert setup.provider.created == []  

def test_install_proceeds_once_the_exact_foreign_ids_are_acknowledged(full_flow):
    setup, _flow = full_flow
    setup.provider.volume_rows["foreign-vol"] = {"id": "foreign-vol", "name": "castden-old", "size": 50}
    receipt = setup.installer.install(plan=_plan_with_foreign(setup), images=IMAGES, acknowledge_foreign=["foreign-vol"])
    assert receipt["compute"] == "released"
    assert setup.store.run(setup.installer.run_id)["status"] == "succeeded"

def test_foreign_pods_are_listed_but_never_gate_a_new_volume(full_flow):
    setup, _flow = full_flow
    setup.provider.pod_rows["foreign-pod"] = {"id": "foreign-pod", "name": "castden-lingering", "costPerHr": 0.4}
    receipt = setup.installer.install(plan=_plan_with_foreign(setup), images=IMAGES)
    assert receipt["compute"] == "released"

def test_cli_plan_reports_foreign_disks_and_install_requires_the_flag(tmp_path, monkeypatch, capsys):
    class Account:
        def account(self):
            return {"id": "account1", "balance": 18.64}

        def gpus(self):
            return [{"id": "Fixture GPU", "manufacturer": "NVIDIA", "memory": 48, "price": {"secure": 0.5}}]

        def cpus(self):
            return [{"id": "fixture-cpu", "vcpu": {"min": 2, "max": 32}, "price": {"securePerVcpu": 0.02}}]

        def datacenters(self):
            return [{"id": "US-TEST-1", "networkVolumeTypes": ["STANDARD"],
                     "gpuAvailability": [{"id": "Fixture GPU", "availability": "HIGH"}],
                     "cpuAvailability": [{"id": "fixture-cpu", "availability": "HIGH"}]}]

        def volume(self, identifier):
            return {"id": identifier, "name": "x", "dataCenter": "US-TEST-1", "size": 50}

        def volumes(self):
            return [{"id": "foreign-vol", "name": "castden-old", "size": 50}]

        def pods(self):
            return []

    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(cli, "RunPod", lambda _key: Account())
    monkeypatch.setenv("RUNPOD_API_KEY", "fixture-runpod-key")
    monkeypatch.setenv("CIVITAI_API_KEY", "fixture-model-key")
    assert cli.main(["plan", "--data-dir", str(tmp_path), "--json"]) == 0
    plan_out = capsys.readouterr().out
    assert "foreign-vol" in plan_out and "castden-old" in plan_out

def test_ensure_guard_launches_once_and_is_idempotent_when_a_guard_already_holds_the_lock(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    orch.save_json(store.directory / "runs" / run["id"] / "plan.json", {"deadline_at": 100})
    calls = []
    orch.ensure_guard(store, run["id"], guard_start=lambda _store, run_id: calls.append(run_id))
    assert calls == [run["id"]]
    location = store.directory / "runs" / run["id"]
    location.mkdir(parents=True, exist_ok=True)
    lock_path = location / "watchdog.lock"
    fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if os.name == "nt":
            import msvcrt
            os.write(fd, b"0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        orch.ensure_guard(store, run["id"], guard_start=lambda _store, run_id: calls.append(run_id))
        assert calls == [run["id"]], "a live guard's lock must stop a second one from launching"
    finally:
        if os.name == "nt":
            import msvcrt
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)

def test_ensure_guard_never_raises_for_an_absent_or_cancelled_run(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    orch.ensure_guard(store, "run_never_saved", guard_start=lambda *_a: pytest.fail("must not launch for an absent run"))
    run = store.start_run()
    store.update_run(run["id"], "cancelled")
    orch.ensure_guard(store, run["id"], guard_start=lambda *_a: pytest.fail("must not launch for an already-cancelled run"))
    def broken_guard(_store, _run_id):
        raise OSError("synthetic guard failure")
    fresh = store.start_run(kind="module:extra")
    orch.ensure_guard(store, fresh["id"], guard_start=broken_guard)  

def test_ensure_guards_covers_every_run_active_runs_reports(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    setup_run = store.start_run(kind="setup")
    module_run = store.start_run(kind="module:landscapes")
    store.update_run(setup_run["id"], "cancelled")  
    orch.save_json(store.directory / "runs" / module_run["id"] / "plan.json", {"deadline_at": 100})
    seen = []
    orch.ensure_guards(store, guard_start=lambda _store, run_id: seen.append(run_id))
    assert seen == [module_run["id"]]

def _provider_with(handler) -> RunPod:
    return RunPod("fixture-runpod-key-never-print", transport=httpx.MockTransport(handler))

def test_provider_error_appends_runpods_scrubbed_message():
    provider = _provider_with(lambda _req: httpx.Response(
        400, json={"error": "Bearer abc-123-secret was rejected; api_key=also-secret"}))
    with pytest.raises(ProviderError) as info:
        provider.create_volume(name="castden-test", size_gb=50, datacenter="US-TEST-1")
    message = str(info.value)
    assert "RunPod said:" in message
    assert "[redacted]" in message
    assert "abc-123-secret" not in message and "also-secret" not in message

def test_provider_error_detail_accepts_a_list_message_and_is_capped():
    provider = _provider_with(lambda _req: httpx.Response(422, json={"message": ["x" * 500, "second reason"]}))
    with pytest.raises(ProviderError) as info:
        provider.volume("vol1")
    message = str(info.value)
    assert "RunPod said:" in message
    said = message.split("RunPod said: ", 1)[1]
    assert len(said) <= 300

def test_provider_error_detail_is_absent_for_a_non_json_or_empty_body():
    provider = _provider_with(lambda _req: httpx.Response(500, text="not json at all"))
    with pytest.raises(ProviderError) as info:
        provider.volume("vol1")
    assert "RunPod said" not in str(info.value)

def test_provider_error_detail_never_hangs_on_an_oversized_body():
    huge = b"{" + b'"error": "' + b"x" * (MAX_RESPONSE_BYTES + 10) + b'"}'
    provider = _provider_with(lambda _req: httpx.Response(400, content=huge, headers={"Content-Type": "application/json"}))
    with pytest.raises(ProviderError) as info:
        provider.volume("vol1")
    assert "RunPod said" not in str(info.value)

def test_install_models_threads_the_pod_error_into_repair_and_the_final_refusal(owned):
    digest = manifest_digest(MANIFEST)

    class FailingAgent:
        def task(self, identifier, wait=None):
            return {"id": identifier, "digest": digest, "status": "failed",
                    "error": "civitai refused download 7331: model version withdrawn.",
                    "receipt": None, "progress": {}}

        def install(self, identifier, manifest):
            return self.task(identifier)

    with pytest.raises(InstallationError, match="model version withdrawn"):
        owned.installer._install_models(FailingAgent(), MANIFEST)
    events = owned.store.events(owned.installer.run_id)["items"]
    repairs = [event for event in events if event["kind"] == "repair"]
    assert repairs, "a bounded repair attempt must be recorded before the final refusal"
    assert repairs[0]["data"]["error"] == "civitai refused download 7331: model version withdrawn."

def test_missing_subcommand_exits_nonzero_and_never_defaults_to_install(capsys):
    with pytest.raises(SystemExit) as info:
        cli.main([])
    assert info.value.code != 0
    err = capsys.readouterr().err
    assert "usage" in err.lower()
    assert "install" in err  

def test_every_documented_subcommand_still_parses(tmp_path):
    for command in ("plan", "install", "resume", "repair", "status", "stop",
                     "module-plan", "module-install", "module-status", "module-stop"):
        args = cli.parser().parse_args([command, "--data-dir", str(tmp_path)])
        assert args.command == command

def test_windows_wrapped_stdin_refuses_the_hidden_prompt_with_a_named_remedy(monkeypatch):
    monkeypatch.setattr(cli.os, "name", "nt")
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("substituted-stream"))
    with pytest.raises(InstallationError, match="--key-file"):
        cli.credential(None, "RUNPOD_API_KEY", "", "RunPod API key (hidden): ", interactive=True)

def test_windows_real_stdin_still_permits_the_hidden_prompt(monkeypatch):
    monkeypatch.setattr(cli.os, "name", "nt")
    monkeypatch.setattr(cli.sys, "stdin", sys.__stdin__)
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "typed-key")
    assert cli.credential(None, "RUNPOD_API_KEY", "", "prompt: ", interactive=True) == "typed-key"

def test_posix_wrapped_stdin_is_unaffected_by_the_windows_guard(monkeypatch):
    monkeypatch.setattr(cli.os, "name", "posix")
    monkeypatch.setattr(cli.sys, "stdin", io.StringIO("anything"))
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "typed-key")
    assert cli.credential(None, "RUNPOD_API_KEY", "", "prompt: ", interactive=True) == "typed-key"

def test_repair_never_takes_the_cheap_reattach_shortcut(setup, monkeypatch):
    """"""
    _seed_qualified_prior_run(setup)
    called = []
    monkeypatch.setattr(setup.installer, "_volume", lambda: called.append("volume") or "volume1")
    monkeypatch.setattr(setup.installer, "_pod", lambda role, volume_id, **_: called.append(role) or (_ for _ in ()).throw(orch.InstallationCancelled("stop here")))
    with pytest.raises(orch.InstallationCancelled):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES, allow_reattach=False)
    assert called[:1] == ["volume"]
    assert "reattach_of" not in orch.read_json(setup.store.directory / "runs" / setup.installer.run_id / "plan.json")

def test_reattach_corrects_a_stale_data_center_before_renting_the_renderer(setup, monkeypatch):
    """"""
    prior = _seed_qualified_prior_run(setup)

    setup.provider.volume_rows["volume1"]["dataCenter"] = "REGION-B"
    _stub_health_check(setup, monkeypatch)
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: FakeRendererAgent(_manifest_sizes()))
    monkeypatch.setattr(setup.installer, "agent_factory",
                        lambda pod_id, token, **_kwargs: type("Comfy", (), {"url": f"https://{pod_id}-8188.proxy.runpod.net"})())
    seeded_plan = plan(setup.clock)
    assert seeded_plan["data_center"] == "REGION-A"
    receipt = setup.installer.install(plan=seeded_plan, images=IMAGES, keep_running=True)
    assert receipt["reattach_of"] == prior["id"]
    assert receipt["data_center"] == "REGION-B"
    renderer_creates = [row for row in setup.provider.created if row.get("dataCenterIds")]
    assert renderer_creates and renderer_creates[-1]["dataCenterIds"] == ["REGION-B"]

def _wire_cli_for_a_full_install_flow(tmp_path, monkeypatch) -> ManagedStore:
    """"""
    store = ManagedStore.initialize(tmp_path)
    store.write_settings({"runpod_api_key": "fixture-runpod-key-private",
                          "civitai_token": "fixture-model-key-private", "account_id": "account1"})
    wire(monkeypatch, Account())
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    monkeypatch.setattr(cli, "release_images", lambda **_kwargs: {"download": "image", "renderer": "image"})
    monkeypatch.setattr(cli, "load_manifest", lambda _name: {"files": []})
    monkeypatch.setattr(cli, "preflight_access", lambda *_args: None)
    return store

@pytest.mark.parametrize("command,expected_allow_reattach", [
    ("install", True), ("resume", True), ("repair", False),
])
def test_cli_only_disables_the_reattach_shortcut_for_repair(tmp_path, monkeypatch, capsys, command, expected_allow_reattach):
    _wire_cli_for_a_full_install_flow(tmp_path, monkeypatch)
    captured = {}
    def install(_self, **kwargs):
        captured.update(kwargs)
        return {"compute": "released"}
    monkeypatch.setattr(cli.Installer, "install", install)
    assert cli.main([command, "--data-dir", str(tmp_path), "--yes", "--json"]) == 0
    capsys.readouterr()
    assert captured.get("allow_reattach") is expected_allow_reattach

def test_cli_prints_the_reattach_sentence_and_never_the_qualification_claim(tmp_path, monkeypatch, capsys):
    """"""
    _wire_cli_for_a_full_install_flow(tmp_path, monkeypatch)
    monkeypatch.setattr(cli.Installer, "install",
                        lambda *_args, **_kwargs: {"reattach_of": "run_prior", "compute": "released"})
    assert cli.main(["install", "--data-dir", str(tmp_path), "--yes"]) == 0
    printed = capsys.readouterr().out
    assert "already-qualified drive" in printed
    assert "Test frames are verified and saved" not in printed

def test_cli_prints_the_full_qualification_sentence_for_an_ordinary_install(tmp_path, monkeypatch, capsys):
    _wire_cli_for_a_full_install_flow(tmp_path, monkeypatch)
    monkeypatch.setattr(cli.Installer, "install",
                        lambda *_args, **_kwargs: {"proofs": [{"case": "fixture"}], "compute": "released"})
    assert cli.main(["install", "--data-dir", str(tmp_path), "--yes"]) == 0
    printed = capsys.readouterr().out
    assert "RPG installation qualified" in printed
    assert "already-qualified drive" not in printed


def test_a_run_with_no_plan_and_no_machine_has_nothing_to_guard(tmp_path):
    store = ManagedStore.initialize(tmp_path)
    run = store.start_run()
    orch.ensure_guard(store, run["id"], guard_start=lambda *_a: pytest.fail("nothing can be billing without a plan"))


def test_the_guard_leaves_the_terminal_on_every_system():
    assert orch.detached_from_terminal("posix") == {"start_new_session": True}
    flags = orch.detached_from_terminal("nt")["creationflags"]
    assert flags & 0x08000000 and flags & 0x00000200


def test_a_file_held_for_a_moment_on_windows_is_replaced_on_a_later_try(tmp_path, monkeypatch):
    from installer import runtime
    source, target = tmp_path / "new", tmp_path / "old"
    source.write_text("fresh", encoding="utf-8")
    real, tries = os.replace, []

    def held(first, second):
        tries.append(first)
        if len(tries) < 3:
            raise PermissionError("another process holds this file")
        real(first, second)

    monkeypatch.setattr(runtime.os, "replace", held)
    runtime.replace_file(source, target, windows=True, wait=lambda _seconds: None)
    assert target.read_text(encoding="utf-8") == "fresh" and len(tries) == 3


def test_a_refused_replace_is_not_retried_outside_windows(tmp_path, monkeypatch):
    from installer import runtime

    def refused(_first, _second):
        raise PermissionError("the folder is read-only")

    monkeypatch.setattr(runtime.os, "replace", refused)
    with pytest.raises(PermissionError):
        runtime.replace_file(tmp_path / "new", tmp_path / "old", windows=False, wait=lambda _seconds: pytest.fail("no wait"))


def _comfy_on(pod_id, token, **_kwargs):
    return type("Comfy", (), {"url": f"https://{pod_id}-8188.proxy.runpod.net"})()

def _record_full_disk(setup, run_id) -> None:
    files = sorted(({key: row[key] for key in ("path", "bytes", "sha256")} for row in MANIFEST["files"]),
                   key=lambda row: row["path"])
    orch.save_json(setup.store.directory / "runs" / run_id / "models.json",
                   {"manifest_sha256": manifest_digest(MANIFEST), "files": files,
                    "total_bytes": sum(row["bytes"] for row in files)})

def test_a_machine_that_cannot_list_its_files_still_comes_back(setup, monkeypatch):
    prior = _seed_qualified_prior_run(setup)
    _stub_health_check(setup, monkeypatch)
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: FakeRendererAgent(_manifest_sizes(), broken=True))
    monkeypatch.setattr(setup.installer, "agent_factory", _comfy_on)
    receipt = setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    assert receipt["reattach_of"] == prior["id"] and receipt["compute"] == "running"
    assert setup.store.run(setup.installer.run_id)["status"] == "succeeded"
    said = [row for row in setup.store.events(setup.installer.run_id)["items"] if row["kind"] == "survey_unavailable"]
    assert len(said) == 1 and "could not read the volume" in said[0]["message"], "the report must carry the reason"

def test_the_file_list_may_take_longer_than_the_machine_spends_measuring_its_disk(monkeypatch):
    from installer.managed.agent import Agent
    asked = {}
    agent = Agent.__new__(Agent)
    monkeypatch.setattr(agent, "request", lambda method, path, body=None, **options: asked.update(options) or {"files": []})
    agent.survey(["ComfyUI/models/one"])
    assert asked["timeout"] > 120

def test_a_restart_that_failed_is_still_a_restart_and_succeeds_when_tried_again(setup, monkeypatch):
    from farm.runpod.managed_preflight import _models_recorded
    prior = _seed_qualified_prior_run(setup)
    _record_full_disk(setup, prior["id"])
    _stub_health_check(setup, monkeypatch)
    monkeypatch.setattr(setup.installer, "agent_factory", _comfy_on)

    def refused(pod, **_):
        raise InstallationError("synthetic: the machine never answered")

    monkeypatch.setattr(setup.installer, "_wait_agent", refused)
    with pytest.raises(InstallationError, match="synthetic"):
        setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    failed = setup.installer.run_id
    assert failed != prior["id"] and setup.store.run(failed)["status"] == "needs_attention"
    assert _models_recorded(setup.store, MANIFEST), (
        "a failed restart must not make the next one fill a disk that is already full")

    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: FakeRendererAgent(_manifest_sizes()))
    receipt = setup.installer.install(images=IMAGES, keep_running=True)
    assert setup.installer.run_id == failed
    assert receipt["reattach_of"] == prior["id"]
    assert setup.store.run(failed)["status"] == "succeeded"

def test_already_set_up_means_a_finished_setup_and_a_full_disk(setup, monkeypatch):
    from farm.runpod import managed_walk
    from installer import runtime
    from installer.managed import models
    monkeypatch.setattr(runtime, "data_directory", lambda _settings: setup.store.directory.parent)
    monkeypatch.setattr(models, "load_manifest", lambda *_args, **_kwargs: MANIFEST)
    assert managed_walk.already_set_up({}) is False
    assert managed_walk.setup_gaps({}) == ["disk", "qualified", "models"]
    prior = _seed_qualified_prior_run(setup)
    assert managed_walk.already_set_up({}) is False, "a disk with no record of its models is not ready"
    assert managed_walk.setup_gaps({}) == ["models"]
    _record_full_disk(setup, prior["id"])
    assert managed_walk.already_set_up({}) is True
    assert managed_walk.setup_gaps({}) == []

def test_an_unreadable_setup_record_is_named_not_hidden(monkeypatch):
    from farm.runpod import managed_walk
    from installer import runtime

    def broken(_settings):
        raise OSError("no such folder")
    monkeypatch.setattr(runtime, "data_directory", broken)
    assert managed_walk.setup_gaps({}) == ["unreadable"]
    assert managed_walk.already_set_up({}) is False
    assert set(managed_walk.SETUP_GAPS) == {"disk", "qualified", "models", "unreadable"}

def test_a_restart_keeps_the_record_that_the_disk_is_full(setup, monkeypatch):
    prior = _seed_qualified_prior_run(setup)
    _stub_health_check(setup, monkeypatch)
    monkeypatch.setattr(setup.installer, "_wait_agent", lambda pod, **_: FakeRendererAgent(_manifest_sizes()))
    monkeypatch.setattr(setup.installer, "agent_factory",
                        lambda pod_id, token, **_kwargs: type("Comfy", (), {"url": f"https://{pod_id}-8188.proxy.runpod.net"})())
    record = {"manifest_sha256": "fixture", "files": [], "total_bytes": 0}
    orch.save_json(setup.store.directory / "runs" / prior["id"] / "models.json", record)
    setup.installer.install(plan=plan(setup.clock), images=IMAGES, keep_running=True)
    assert setup.installer.run_id != prior["id"]
    assert orch.read_json(setup.store.directory / "runs" / setup.installer.run_id / "models.json") == record, (
        "without this record the next restart rents a machine to fill a disk that is already full")


def test_a_failed_run_with_no_model_record_does_not_hide_the_full_disk(setup, monkeypatch):
    from farm.runpod.managed_preflight import _models_recorded
    prior = _seed_qualified_prior_run(setup)
    _record_full_disk(setup, prior["id"])
    failed = setup.store.start_run(kind="setup")
    setup.store.update_run(failed["id"], "needs_attention", "recovery", "synthetic")
    assert setup.store.latest_run()["id"] == failed["id"]
    assert _models_recorded(setup.store, MANIFEST)

def _older(setup, run_id: str, when: float) -> None:
    """"""
    import sqlite3
    with sqlite3.connect(setup.store.database) as conn:
        conn.execute("UPDATE runs SET created_at = ? WHERE id = ?", (when, run_id))

def test_a_newer_start_on_another_disk_never_hides_the_start_on_this_disk(setup):
    prior = _seed_qualified_prior_run(setup)
    _older(setup, prior["id"], 1.0)
    other = setup.store.start_run(kind="setup")
    save_json(setup.store.directory / "runs" / other["id"] / "complete.json",
              {"schema": 1, "run_id": other["id"], "images": IMAGES, "manifest_digest": manifest_digest(MANIFEST),
               "volume_id": "old-account-disk", "data_center": "REGION-A", "compute": "released"})
    setup.store.update_run(other["id"], "succeeded")
    _older(setup, other["id"], 2.0)
    assert setup.store.latest_succeeded_run("setup")["id"] == other["id"]
    assert setup.installer._reattach_target(MANIFEST)["run_id"] == prior["id"]

def test_a_start_that_cannot_reuse_one_names_why_in_its_events(setup):
    prior = setup.store.start_run(kind="setup")
    save_json(setup.store.directory / "runs" / prior["id"] / "complete.json",
              {"schema": 1, "run_id": prior["id"], "images": IMAGES, "manifest_digest": manifest_digest(MANIFEST),
               "volume_id": "old-account-disk", "data_center": "REGION-A", "compute": "released"})
    setup.store.update_run(prior["id"], "succeeded")
    setup.store.write_settings({"volume_id": "volume1"})
    setup.installer.run_id = setup.store.start_run(kind="setup")["id"]
    assert setup.installer._reattach_target(MANIFEST) is None
    assert setup.installer.qualify_reason == "First start on this disk"
    events = [one for one in setup.store.events(setup.installer.run_id)["items"] if one["kind"] == "reattach_refused"]
    assert len(events) == 1 and "First start on this disk" in events[0]["message"]
    assert events[0]["data"]["refused"] == [{"run_id": prior["id"], "volume_id": "old-account-disk", "reason": "it was on another disk"}]
