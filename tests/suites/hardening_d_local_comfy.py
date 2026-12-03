""""""
from __future__ import annotations

import copy
import hashlib
import sys
from pathlib import Path

import pytest

from installer.local_comfy import host

EXTRA_DATA = b"an extra normal model"

def _lock_for(*, seed_only: bool, include_extra: bool = False, data: bytes = b"model") -> dict:
    from installer.local_comfy import contracts
    row = {"group": "test", "path": "loras/test.safetensors", "bytes": len(data),
           "sha256": hashlib.sha256(data).hexdigest(), "auth": "none", "seed": "test.safetensors",
           "url": None if seed_only else "https://example.org/test.safetensors"}
    files = [row]
    if include_extra:
        files.append({"group": "test", "path": "loras/extra.safetensors", "bytes": len(EXTRA_DATA),
                      "sha256": hashlib.sha256(EXTRA_DATA).hexdigest(), "auth": "none",
                      "url": "https://huggingface.co/org/repo/resolve/"
                             + "e5ea8b4dd7f38f348b138eb0fe29f92c0e367e96/extra.safetensors"})
    lock = {"schema": 1, "theme": {"id": "test", "version": "1", "digest": "a" * 64},
            "models": {"schema": 1, "module": "test", "version": "1", "files": files},
            "workflows": [{"id": "test", "graph": {"1": {"class_type": "Test", "inputs": {"model": "test.safetensors"}}}}],
            "runtime": copy.deepcopy(contracts.RUNTIME)}
    lock["digest"] = contracts.digest(lock)
    return lock

def _fake_host(tmp_path: Path) -> dict:
    root = tmp_path / "ComfyUI"
    root.mkdir()
    (root / "models/loras").mkdir(parents=True)
    return {"root": str(root), "python": sys.executable, "kind": "manual", "system": "Linux",
            "version": [3, 12, 0], "machine": "x86_64", "executable": sys.executable,
            "gpu": {"cuda": True, "torch": "2.10.0+cu128", "cuda_version": "12.8"}, "fingerprint": "f" * 64}

def test_no_seeds_at_all_skips_the_seed_only_file_instead_of_blocking(tmp_path):
    selected = _fake_host(tmp_path)
    plan = host.make_plan(_lock_for(seed_only=True), selected, tmp_path / "managed")
    assert plan["blockers"] == []
    assert plan["skipped"] == [{"path": "loras/test.safetensors", "note": host.SEED_ONLY_NOTE}]

def test_seeds_given_but_wrong_still_blocks(tmp_path):
    """"""
    selected = _fake_host(tmp_path)
    seeds = tmp_path / "seeds"
    seeds.mkdir()
    (seeds / "test.safetensors").write_bytes(b"the wrong bytes entirely")
    plan = host.make_plan(_lock_for(seed_only=True), selected, tmp_path / "managed", seeds=seeds)
    assert plan["skipped"] == []
    assert any("bundled model" in b for b in plan["blockers"])

def test_seed_only_requires_neither_a_url_nor_mirrors():
    """"""
    assert host._seed_only({"seed": "x.safetensors"})
    assert not host._seed_only({"seed": "x.safetensors", "mirrors": [{"url": "https://example.org/x"}]})
    assert not host._seed_only({"url": "https://example.org/x.safetensors"})
    assert not host._seed_only({})

def test_apply_plan_prepares_everything_else_and_reports_what_it_skipped(tmp_path, monkeypatch):
    """"""
    selected = _fake_host(tmp_path)
    lock = _lock_for(seed_only=True)
    plan = host.make_plan(lock, selected, tmp_path / "managed")
    assert not plan["blockers"]
    monkeypatch.setattr(host, "discover", lambda *a: selected)
    result = host.apply_plan(lock, plan, approved_digest=plan["digest"])
    assert result["prepared"] is True
    assert result["skipped"] == [{"path": "loras/test.safetensors", "note": host.SEED_ONLY_NOTE}]

    assert not (tmp_path / "managed/models/loras/test.safetensors").exists()
    assert (tmp_path / "managed/launch.py").is_file()

def test_apply_plan_installs_the_other_files_when_one_is_skipped(tmp_path, monkeypatch):
    """"""
    selected = _fake_host(tmp_path)
    (Path(selected["root"]) / "models/loras/extra.safetensors").write_bytes(EXTRA_DATA)
    lock = _lock_for(seed_only=True, include_extra=True)
    plan = host.make_plan(lock, selected, tmp_path / "managed")
    assert not plan["blockers"]
    assert plan["skipped"] == [{"path": "loras/test.safetensors", "note": host.SEED_ONLY_NOTE}]
    monkeypatch.setattr(host, "discover", lambda *a: selected)
    result = host.apply_plan(lock, plan, approved_digest=plan["digest"])
    assert result["prepared"] is True
    assert result["skipped"] == [{"path": "loras/test.safetensors", "note": host.SEED_ONLY_NOTE}]
    assert (tmp_path / "managed/models/loras/extra.safetensors").read_bytes() == EXTRA_DATA
    assert not (tmp_path / "managed/models/loras/test.safetensors").exists()

def test_a_reparse_point_is_refused_even_when_is_junction_is_unavailable(tmp_path, monkeypatch):
    """"""
    import os as os_module

    monkeypatch.delattr(Path, "is_junction", raising=False)
    target = tmp_path / "workspace"
    target.mkdir()
    real_lstat = os_module.lstat

    class FakeStat:
        st_file_attributes = 0x400  
        st_mode = 0o040755

    def fake_lstat(path, *args, **kwargs):
        if Path(path) == target:
            return FakeStat()
        return real_lstat(path, *args, **kwargs)

    monkeypatch.setattr(os_module, "lstat", fake_lstat)
    with pytest.raises(host.SetupError, match="symbolic links or junctions"):
        host.safe_path(target)

def test_the_check_is_a_no_op_off_windows_where_st_file_attributes_does_not_exist(tmp_path):
    """"""
    import os as os_module

    target = tmp_path / "workspace"
    target.mkdir()
    assert not hasattr(os_module.lstat(target), "st_file_attributes")
    assert host.safe_path(target) == target.absolute()

def test_verify_is_ready_despite_an_unresolved_seed_only_file(tmp_path, monkeypatch):
    """"""
    selected = _fake_host(tmp_path)
    lock = _lock_for(seed_only=True)
    responses = {"/object_info": {"Test": {"input": {"required": {"model": [["test.safetensors"]]}}}},
                 "/system_stats": {"devices": [{"type": "cuda"}], "system": {"comfyui_version": "0.33.1"}},
                 "/queue": {"queue_running": [], "queue_pending": []}}
    monkeypatch.setattr(host, "api_json", lambda url, path, token: responses[path])
    monkeypatch.setattr(host, "installation_owns_port", lambda *a: True)
    monkeypatch.setattr(host, "node_revisions_match", lambda *a: True)

    result = host.verify(lock, selected, tmp_path / "managed", "http://127.0.0.1:8188")
    assert all(c["passed"] for c in result["checks"])
    assert result["models_verified"] is True
    assert result["ready"] is True
    assert result["skipped"] == [{"path": "loras/test.safetensors", "note": host.SEED_ONLY_NOTE}]

def test_verify_still_blocks_on_an_ordinary_missing_file(tmp_path, monkeypatch):
    """"""
    from installer.local_comfy import contracts
    selected = _fake_host(tmp_path)
    data = b"model"
    row = {"group": "test", "path": "loras/test.safetensors", "bytes": len(data),
           "sha256": hashlib.sha256(data).hexdigest(), "auth": "none",
           "url": "https://huggingface.co/org/repo/resolve/"
                  "e5ea8b4dd7f38f348b138eb0fe29f92c0e367e96/test.safetensors"}
    lock = {"schema": 1, "theme": {"id": "test", "version": "1", "digest": "a" * 64},
            "models": {"schema": 1, "module": "test", "version": "1", "files": [row]},
            "workflows": [{"id": "test", "graph": {"1": {"class_type": "Test", "inputs": {"model": "test.safetensors"}}}}],
            "runtime": copy.deepcopy(contracts.RUNTIME)}
    lock["digest"] = contracts.digest(lock)
    responses = {"/object_info": {"Test": {"input": {"required": {"model": [["test.safetensors"]]}}}},
                 "/system_stats": {"devices": [{"type": "cuda"}], "system": {"comfyui_version": "0.33.1"}},
                 "/queue": {"queue_running": [], "queue_pending": []}}
    monkeypatch.setattr(host, "api_json", lambda url, path, token: responses[path])
    monkeypatch.setattr(host, "installation_owns_port", lambda *a: True)
    monkeypatch.setattr(host, "node_revisions_match", lambda *a: True)
    result = host.verify(lock, selected, tmp_path / "managed", "http://127.0.0.1:8188")
    assert result["models_verified"] is False
    assert result["ready"] is False
    assert result["skipped"] == []

def test_an_ordinary_directory_is_not_refused(tmp_path):
    target = tmp_path / "workspace"
    target.mkdir()
    assert host.safe_path(target) == target.absolute()

def test_a_path_that_does_not_exist_yet_is_not_refused(tmp_path):
    target = tmp_path / "not-created-yet" / "nested"
    assert host.safe_path(target) == target.absolute()
