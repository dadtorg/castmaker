""""""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import zipfile
import pytest

from installer.local_comfy import contracts, host
from installer.local_comfy.cli import build_bundle

ROOT = Path(__file__).resolve().parents[2]

def lock_for(data=b"model"):
    row = {"group": "test", "path": "loras/test.safetensors", "bytes": len(data),
           "sha256": hashlib.sha256(data).hexdigest(), "url": None, "auth": "none", "seed": "test.safetensors"}
    lock = {"schema": 1, "theme": {"id": "test", "version": "1", "digest": "a" * 64},
            "models": {"schema": 1, "module": "test", "version": "1", "files": [row]},
            "workflows": [{"id": "test", "graph": {"1": {"class_type": "Test", "inputs": {"model": "test.safetensors"}}}}],
            "runtime": copy.deepcopy(contracts.RUNTIME)}
    lock["digest"] = contracts.digest(lock)
    return lock

def fake_host(tmp_path):
    root = tmp_path / "ComfyUI"
    root.mkdir()
    (root / "models/loras").mkdir(parents=True)
    return {"root": str(root), "python": sys.executable, "kind": "manual", "system": "Linux",
            "version": [3, 12, 0], "machine": "x86_64", "executable": sys.executable,
            "gpu": {"cuda": True, "torch": "2.10.0+cu128", "cuda_version": "12.8"}, "fingerprint": "f" * 64}

def test_filename_is_not_installation_identity(tmp_path):
    root = tmp_path / "ComfyUI"
    root.mkdir()
    (root / "main.py").write_text("pass")
    with pytest.raises(host.SetupError, match="source directory"):
        host.discover(root, Path(sys.executable))

def test_ambiguous_interpreters_require_selection(tmp_path):
    for name in ("main.py", "folder_paths.py", "requirements.txt", "comfy/cli_args.py", ".venv/bin/python", "venv/bin/python"):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("pass")
    with pytest.raises(host.SetupError, match="ambiguous"):
        host.discover(tmp_path)

def test_audit_is_read_only_and_a_seed_only_file_is_skipped_not_blocked(tmp_path):
    """"""
    selected = fake_host(tmp_path)
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    result = host.make_plan(lock_for(), selected, tmp_path / "managed")
    assert not result["blockers"]
    assert result["skipped"] == [{"path": "loras/test.safetensors", "note": host.SEED_ONLY_NOTE}]
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before

def test_hash_required_and_original_model_preserved(tmp_path, monkeypatch):
    selected = fake_host(tmp_path)
    original = Path(selected["root"]) / "models/loras/test.safetensors"
    original.write_bytes(b"model")
    lock = lock_for()
    plan = host.make_plan(lock, selected, tmp_path / "managed")
    assert not plan["blockers"]
    monkeypatch.setattr(host, "discover", lambda *a: selected)
    result = host.apply_plan(lock, plan, approved_digest=plan["digest"])
    assert result["prepared"] and not result["ready"]
    assert original.read_bytes() == b"model"
    assert (tmp_path / "managed/models/loras/test.safetensors").read_bytes() == b"model"
    assert (tmp_path / "managed/launch.py").is_file()
    assert not list(Path(selected["root"]).glob("castden*"))
    assert host.apply_plan(lock, plan, approved_digest=plan["digest"])["prepared"]

def test_approve_and_preconditions_checked_before_mutation(tmp_path, monkeypatch):
    selected = fake_host(tmp_path)
    plan = host.make_plan(lock_for(), selected, tmp_path / "managed")
    monkeypatch.setattr(host, "discover", lambda *a: dict(selected, fingerprint="changed"))
    with pytest.raises(host.SetupError, match="exact saved plan"):
        host.apply_plan(lock_for(), plan, approved_digest="wrong")
    with pytest.raises(host.SetupError, match="installation changed"):
        host.apply_plan(lock_for(), plan, approved_digest=plan["digest"])
    assert not (tmp_path / "managed").exists()

def test_wrong_seed_never_downloads(tmp_path, monkeypatch):
    selected = fake_host(tmp_path)
    seeds = tmp_path / "seeds"; seeds.mkdir()
    (seeds / "test.safetensors").write_bytes(b"wrong")
    plan = host.make_plan(lock_for(), selected, tmp_path / "managed", seeds=seeds)
    monkeypatch.setattr(host, "discover", lambda *a: selected)
    with pytest.raises(host.SetupError, match="bundled model"):
        host.apply_plan(lock_for(), plan, approved_digest=plan["digest"])
    assert not (tmp_path / "managed").exists()

def test_portable_and_desktop_limits_are_explicit(tmp_path):
    selected = fake_host(tmp_path)
    selected["kind"] = "windows-portable"; selected["system"] = "Windows"
    plan = host.make_plan(lock_for(), selected, tmp_path / "managed", runtime=True)
    assert any("Portable Python" in b for b in plan["blockers"])
    selected["kind"] = "desktop-audit-only"
    assert any("audit only" in b for b in host.make_plan(lock_for(), selected, tmp_path / "managed")["blockers"])

def test_managed_workspace_cannot_overlap_original(tmp_path):
    selected = fake_host(tmp_path)
    with pytest.raises(host.SetupError, match="separate"):
        host.make_plan(lock_for(), selected, Path(selected["root"]) / "castden")

def test_lock_cannot_supply_arbitrary_runtime_code():
    lock = lock_for()
    lock["runtime"]["nodes"][0]["repository"] = "https://example.org/evil.git"
    lock["digest"] = contracts.digest({k:v for k,v in lock.items() if k != "digest"})
    with pytest.raises(ValueError, match="reviewed runtime"):
        contracts.validate_lock(lock)

def test_verify_checks_all_graphs_and_never_leaks_server_strings(tmp_path, monkeypatch):
    selected = fake_host(tmp_path)
    (Path(selected["root"]) / "models/loras/test.safetensors").write_bytes(b"model")
    responses = {"/object_info": {"Test": {"input": {"required": {"model": [["test.safetensors", "/private/operator/other.safetensors"]]}}}},
                 "/system_stats": {"devices": [{"type": "cuda"}], "system": {"comfyui_version": "0.33.1"}},
                 "/queue": {"queue_running": [], "queue_pending": []}}
    monkeypatch.setattr(host, "api_json", lambda url,path,token: responses[path])
    monkeypatch.setattr(host, "installation_owns_port", lambda *a: True)
    monkeypatch.setattr(host, "node_revisions_match", lambda *a: True)
    result = host.verify(lock_for(), selected, tmp_path / "managed", "http://127.0.0.1:8188", "secret")
    assert result["ready"] and not result["render_qualified"]
    assert "secret" not in json.dumps(result) and "/private" not in json.dumps(result)
    responses["/object_info"] = {}
    assert not host.verify(lock_for(), selected, tmp_path / "managed", "http://127.0.0.1:8188")["ready"]

def test_unbound_server_is_never_ready(tmp_path, monkeypatch):
    selected = fake_host(tmp_path)
    (Path(selected["root"]) / "models/loras/test.safetensors").write_bytes(b"model")
    monkeypatch.setattr(host, "api_json", lambda url,path,token: {"Test":{"input":{"required":{"model":[["test.safetensors"]]}}}} if path == "/object_info" else {"devices":[{"type":"cuda"}],"system":{"comfyui_version":"0.33.1"}})
    monkeypatch.setattr(host, "installation_owns_port", lambda *a: False)
    assert not host.verify(lock_for(), selected, tmp_path / "managed", "http://127.0.0.1:8188")["ready"]

@pytest.mark.parametrize("url", ["http://user:secret@127.0.0.1:8188", "https://example.com", "http://localhost:8188/?secret=key"])
def test_api_rejects_credentials_and_nonlocal_targets(url):
    with pytest.raises(host.SetupError, match="loopback"):
        host.api_json(url, "/object_info")

def test_bundle_is_reproducible_and_standalone(tmp_path):
    lock = contracts.build_lock(ROOT / "packages/rpg")
    one, two = tmp_path / "one.pyz", tmp_path / "two.pyz"
    build_bundle(one, lock); build_bundle(two, lock)
    assert one.read_bytes() == two.read_bytes()
    with zipfile.ZipFile(one) as archive:
        assert archive.read("installer/local_comfy/_model_install.py") == (ROOT / "infra/runpod/image/model_install.py").read_bytes()
        assert all("/Users/" not in name and ".." not in name for name in archive.namelist())
    result = subprocess.run([sys.executable, "-I", str(one), "--help"], cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 0 and "audit" in result.stdout
    assert len(lock["workflows"]) == len([r for r in json.loads((ROOT / "packages/rpg/recipes.json").read_text())["recipes"] if r.get("enabled", True)])

def test_pins_match_renderer_dockerfile():
    dockerfile = (ROOT / "infra/runpod/image/Dockerfile").read_text()
    assert "COMFYUI_VERSION=" + contracts.RUNTIME["comfyui_revision"] in dockerfile
    for node in contracts.RUNTIME["nodes"]:
        assert node["revision"] in dockerfile

def test_windows_adapter_uses_shared_resumable_transfer_without_pwrite():
    module = host.portable_downloader(windows=True)
    assert module.SEGMENT_THRESHOLD_BYTES > 512 * 1024**3
    assert module._locked is host.volume_lock
    assert hasattr(module.os, "O_WRONLY")

def test_node_revision_verification_cannot_guess_from_directory_name(tmp_path):
    selected = fake_host(tmp_path)
    for node in contracts.RUNTIME["nodes"]:
        (Path(selected["root"]) / "custom_nodes" / node["directory"]).mkdir(parents=True)
    assert not host.node_revisions_match(selected)

def test_lock_refuses_package_drift_during_compilation(tmp_path, monkeypatch):
    import shutil
    package = tmp_path / "rpg"
    shutil.copytree(ROOT / "packages/rpg", package)
    original = contracts.subprocess.run
    def changing(*args, **kwargs):
        result = original(*args, **kwargs)
        path = package / "recipes.json"
        path.write_text(path.read_text() + "\n")
        return result
    monkeypatch.setattr(contracts.subprocess, "run", changing)
    with pytest.raises(ValueError, match="changed during workflow"):
        contracts.build_lock(package)

def test_portable_runtime_can_bootstrap_without_torch_in_full_python(tmp_path, monkeypatch):
    selected = fake_host(tmp_path)
    selected.update(kind="windows-portable", system="Windows")
    (Path(selected["root"]) / "models/loras/test.safetensors").write_bytes(b"model")
    monkeypatch.setattr(host, "bootstrap_probe", lambda p:{"system":"Windows","version":[3,12,4],"venv":True})
    monkeypatch.setattr(host.shutil, "which", lambda command:"fixture-git")
    monkeypatch.setattr(host.shutil, "disk_usage", lambda path: host.shutil._ntuple_diskusage(1 << 40, 0, 1 << 40))
    result = host.make_plan(lock_for(), selected, tmp_path / "managed", runtime=True, bootstrap_python=Path(sys.executable))
    assert not result["blockers"]
    assert result["host"]["python"] == selected["python"]
    assert result["bootstrap"]["venv"] and result["bootstrap_python"]

def test_the_release_lock_is_what_the_qualified_release_names():
    """"""
    release = json.loads((ROOT / "infra/runpod/release.json").read_text())
    assert contracts.build_lock(ROOT / "packages/rpg")["digest"] == release["requirements_digest"]

def test_a_theme_file_has_the_same_name_on_every_system():
    """"""
    from pathlib import PurePosixPath, PureWindowsPath
    assert contracts.theme_file_name(PureWindowsPath(r"C:\castmaker\packages\rpg\locale\ja.json"),
                                     PureWindowsPath(r"C:\castmaker\packages\rpg")) == "locale/ja.json"
    assert contracts.theme_file_name(PurePosixPath("/castmaker/packages/rpg/locale/ja.json"),
                                     PurePosixPath("/castmaker/packages/rpg")) == "locale/ja.json"

def theme_row(name="landscapes", path="loras/landscape.safetensors", sha="c" * 64, hosts=("cdn.example.org",)):
    manifest = {"schema": 1, "module": name, "version": "1",
                "origins": [{"name": "own", "base": "https://cdn.example.org/models/"}],
                "files": [{"group": "styles", "path": path, "bytes": 10, "sha256": sha,
                           "url": "https://cdn.example.org/models/" + path.split("/")[1], "auth": "none"}]}
    return {"id": name, "models": manifest, "hosts": list(hosts),
            "workflows": [{"id": "look", "graph": {"1": {"class_type": "Test", "inputs": {}}}}]}

def local_lock(*rows):
    lock = {"schema": 2, "base": lock_for(), "themes": list(rows)}
    lock["digest"] = contracts.digest(lock)
    return contracts.validate_local_lock(lock)

def test_a_local_lock_installs_each_manifest_with_its_own_accepted_hosts():
    lock = local_lock(theme_row())
    assert [hosts for _manifest, hosts in contracts.manifests(lock)] == [(), ("cdn.example.org",)]
    assert [entry["path"] for entry in contracts.model_files(lock)] == ["loras/test.safetensors", "loras/landscape.safetensors"]
    assert [row["id"] for row in contracts.workflows(lock)] == ["test", "landscapes/look"]

def test_a_theme_host_its_operator_did_not_accept_refuses_the_local_lock(tmp_path, monkeypatch):
    folder = tmp_path / "landscapes"
    folder.mkdir()
    (folder / "install.json").write_text(json.dumps(theme_row()["models"]))
    monkeypatch.setattr(contracts, "_compile_workflows", lambda _root: [{"id": "look", "graph": {"1": {}}}])
    with pytest.raises(ValueError, match="not accepted"):
        contracts.build_local_lock(lock_for(), [{"id": "landscapes", "root": folder, "hosts": []}])
    built = contracts.build_local_lock(lock_for(), [{"id": "landscapes", "root": folder, "hosts": ["cdn.example.org"]}])
    assert built["schema"] == 2 and built["themes"][0]["hosts"] == ["cdn.example.org"]

def test_torch_comes_from_pypi_on_a_mac_and_from_the_cuda_index_elsewhere():
    mac, mac_index = host.torch_pins("Darwin")
    linux, linux_index = host.torch_pins("Linux")
    assert mac == {"torch": "2.10.0", "torchvision": "0.25.0", "torchaudio": "2.10.0"} and mac_index == []
    assert linux["torch"] == contracts.RUNTIME["torch"] and "--index-url" in linux_index

def test_an_apple_silicon_mac_prepares_a_runtime_and_needs_no_cuda(tmp_path):
    selected = {**fake_host(tmp_path), "system": "Darwin", "machine": "arm64",
                "gpu": {"cuda": False, "torch": None, "cuda_version": None, "mps": False}}
    without = host.make_plan(lock_for(), selected, tmp_path / "managed")
    assert any("--prepare-runtime" in blocker for blocker in without["blockers"])
    assert not any("CUDA" in blocker for blocker in without["blockers"])
    intel = host.make_plan(lock_for(), {**selected, "machine": "x86_64"}, tmp_path / "managed2", runtime=True)
    assert any("Apple silicon" in blocker for blocker in intel["blockers"])
