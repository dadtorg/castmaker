""""""
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import threading
import urllib.error
import urllib.request

import pytest

ROOT = Path(__file__).resolve().parents[2]

@pytest.fixture
def downloader(monkeypatch):
    spec = importlib.util.spec_from_file_location("tested_model_install", ROOT / "infra/runpod/image/model_install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "RESERVE_BYTES", 0)
    monkeypatch.setattr(module, "_open", lambda *_: pytest.fail("Unexpected network request"))
    if os.name == "nt":
        def linux_pod_only(*_args, **_kwargs):
            pytest.skip("the model installer writes to the Linux pod's volume only")
        monkeypatch.setattr(module, "run_manifest", linux_pod_only)
        monkeypatch.setattr(module, "_locked", linux_pod_only)
    return module

def manifest(data=b"synthetic tensor payload", *, seed=False):
    entry = {"path": "loras/example.safetensors", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
             "group": "rpg", "url": "https://huggingface.co/Example/Model/resolve/" + "a" * 40 + "/example.safetensors", "auth": "none"}
    if seed:
        entry.update(url=None, seed="example.safetensors")
    return {"schema": 1, "module": "example", "version": "1", "files": [entry]}

class Response(io.BytesIO):
    def __init__(self, data, status=200, **headers):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Type": "application/octet-stream", **headers}

def run(module, doc, root, **kwargs):
    return module.run_manifest(doc, kwargs.pop("progress", lambda _: None), kwargs.pop("cancelled", lambda: False), models_dir=root, **kwargs)

@pytest.mark.parametrize("change", [
    {"path": "../outside.safetensors"}, {"path": "loras/../outside.safetensors"},
    {"path": "loras/.hidden.safetensors"}, {"path": "loras/code.py"},
    {"path": "loras/back\\slash.safetensors"}, {"bytes": True}, {"bytes": 0},
    {"sha256": "a" * 63}, {"url": "http://huggingface.co/a/b"},
    {"url": "https://huggingface.co/Example/Model/resolve/main/example.safetensors"},
    {"url": "https://huggingface.co.evil.test/Example/Model/resolve/" + "a" * 40 + "/example.safetensors"},
    {"url": "https://civitai.com/api/download/models/123?token=secret"},
    {"auth": "civitai"}, {"command": "execute"}, {"seed": "../../secret"},
])
def test_rejects_unsafe_or_unpinned_manifest(downloader, change):
    doc = manifest()
    doc["files"][0].update(change)
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(doc)

def test_manifest_canonical_order_and_no_mutation(downloader):
    doc = manifest()
    second = {**doc["files"][0], "path": "loras/another.safetensors"}
    doc["files"].append(second)
    old = copy.deepcopy(doc)
    one = downloader.manifest_digest(doc)
    doc["files"].reverse()
    assert downloader.manifest_digest(doc) == one
    assert downloader.validate_manifest(old)["files"][0]["path"] == "loras/another.safetensors"
    assert old["files"][0]["path"] == "loras/example.safetensors"

def test_casefold_duplicate_destination_refused(downloader):
    doc = manifest()
    doc["files"].append({**doc["files"][0], "path": "loras/EXAMPLE.safetensors"})
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(doc)

def test_full_download_verifies_and_rerun_opens_no_socket(downloader, monkeypatch, tmp_path):
    data = b"model bytes"
    doc = manifest(data)
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data, **{"Content-Length": str(len(data))}))
    result = run(downloader, doc, tmp_path)
    assert (tmp_path / doc["files"][0]["path"]).read_bytes() == data
    assert result["manifest_sha256"] == downloader.manifest_digest(doc)
    receipt = tmp_path / ".castden-receipts" / (result["manifest_sha256"] + ".json")
    assert json.loads(receipt.read_text()) == result
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("Verified model must remain offline"))
    assert run(downloader, doc, tmp_path)["files"] == result["files"]

def test_cancel_keeps_partial_then_range_resumes(downloader, monkeypatch, tmp_path):
    data = b"0123456789" * 10
    doc = manifest(data)
    monkeypatch.setattr(downloader, "CHUNK", 16)
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data))
    stopped = False
    def progress(event):
        nonlocal stopped
        if event["phase"] == "downloading":
            stopped = True
    with pytest.raises(downloader.InstallCancelled):
        run(downloader, doc, tmp_path, progress=progress, cancelled=lambda: stopped)
    part = next((tmp_path / "loras").glob("*.part-*"))
    assert part.read_bytes() == data[:16]
    assert not list(tmp_path.glob(".castden-receipts/*.json"))
    offsets = []
    def opened(entry, offset, credentials):
        offsets.append(offset)
        return Response(data[offset:], 206, **{"Content-Range": f"bytes {offset}-{len(data)-1}/{len(data)}"})
    monkeypatch.setattr(downloader, "_open", opened)
    run(downloader, doc, tmp_path)
    assert offsets == [16]
    assert not part.exists()

def test_range_ignored_restarts_without_appending(downloader, monkeypatch, tmp_path):
    data = b"1234567890"
    doc = manifest(data)
    folder = tmp_path / "loras"
    folder.mkdir()
    part = folder / ("example.safetensors.part-" + doc["files"][0]["sha256"][:16])
    part.write_bytes(data[:3])
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data, 200))
    run(downloader, doc, tmp_path)
    assert (folder / "example.safetensors").read_bytes() == data

def test_short_response_retries_with_validated_range(downloader, monkeypatch, tmp_path):
    data = b"1234567890"
    offsets = []
    def opened(entry, offset, credentials):
        offsets.append(offset)
        if offset == 0:
            return Response(data[:4])
        return Response(data[offset:], 206, **{"Content-Range": "bytes 4-9/10"})
    monkeypatch.setattr(downloader, "_open", opened)
    run(downloader, manifest(data), tmp_path)
    assert offsets == [0, 4]

@pytest.mark.parametrize("content_range", ["", "bytes 0-9/10", "bytes 3-9/999", "bytes 4-9/10"])
def test_invalid_resume_does_not_modify_partial(downloader, monkeypatch, tmp_path, content_range):
    data = b"1234567890"
    doc = manifest(data)
    folder = tmp_path / "loras"
    folder.mkdir()
    part = folder / ("example.safetensors.part-" + doc["files"][0]["sha256"][:16])
    part.write_bytes(data[:3])
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data[3:], 206, **{"Content-Range": content_range}))
    with pytest.raises(downloader.InstallError, match="resume range"):
        run(downloader, doc, tmp_path)
    assert part.read_bytes() == data[:3]

def test_wrong_hash_is_quarantined_and_existing_model_retained(downloader, monkeypatch, tmp_path):
    data = b"right bytes"
    doc = manifest(data)
    target = tmp_path / doc["files"][0]["path"]
    target.parent.mkdir()
    target.write_bytes(b"old user file")
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(b"wrong bytes"))
    with pytest.raises(downloader.InstallError, match="SHA-256"):
        run(downloader, doc, tmp_path)
    assert target.read_bytes() == b"old user file"
    assert len(list(target.parent.glob("*.rejected-*"))) == 1
    assert not list(tmp_path.glob(".castden-receipts/*.json"))

    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data))
    events = []
    run(downloader, doc, tmp_path, progress=events.append)
    assert target.read_bytes() == data

    assert not list(target.parent.glob("*.rejected-*"))
    assert not list(target.parent.glob("*.replaced-*"))
    complete = next(event for event in events if event.get("phase") == "complete")
    assert complete["cleanup_bytes_freed"] == len(b"old user file") + len(b"wrong bytes")

def test_cleanup_also_runs_for_an_already_verified_file(downloader, monkeypatch, tmp_path):
    """"""
    data = b"already installed"
    doc = manifest(data)
    target = tmp_path / doc["files"][0]["path"]
    target.parent.mkdir()
    target.write_bytes(data)
    stale = target.with_name(target.name + ".replaced-1")
    stale.write_bytes(b"leftover")
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("An already-verified file must not be re-fetched"))
    events = []
    run(downloader, doc, tmp_path, progress=events.append)
    assert not stale.exists()
    complete = next(event for event in events if event.get("phase") == "complete")
    assert complete["cleanup_bytes_freed"] == len(b"leftover")

def test_cleanup_never_follows_or_deletes_a_symlinked_leftover(downloader, tmp_path):
    data = b"right bytes"
    doc = manifest(data)
    target = tmp_path / doc["files"][0]["path"]
    target.parent.mkdir()
    outside = tmp_path.parent / "outside-secret"
    outside.write_bytes(b"must not be touched")
    (target.parent / (target.name + ".replaced-1")).symlink_to(outside)
    freed = downloader._cleanup_stale_siblings(target, tmp_path)
    assert freed == 0
    assert outside.exists() and outside.read_bytes() == b"must not be touched"
    assert (target.parent / (target.name + ".replaced-1")).is_symlink()

def test_symlink_destination_refused_without_touching_target(downloader, tmp_path):
    outside = tmp_path / "outside"
    outside.write_bytes(b"safe")
    root = tmp_path / "models"
    (root / "loras").mkdir(parents=True)
    (root / "loras/example.safetensors").symlink_to(outside)
    with pytest.raises(downloader.InstallError, match="symbolic"):
        run(downloader, manifest(), root)
    assert outside.read_bytes() == b"safe"

def test_seed_copies_without_network_and_is_verified(downloader, tmp_path):
    data = b"bundled model"
    seeds = tmp_path / "seeds"
    seeds.mkdir()
    (seeds / "example.safetensors").write_bytes(data)
    result = run(downloader, manifest(data, seed=True), tmp_path / "models", seed_dir=seeds)
    assert result["total_bytes"] == len(data)

def test_corrupt_seed_never_installs_or_receipts(downloader, tmp_path):
    seeds = tmp_path / "seeds"
    seeds.mkdir()
    (seeds / "example.safetensors").write_bytes(b"bad!")
    with pytest.raises(downloader.InstallError, match="SHA-256"):
        run(downloader, manifest(b"good", seed=True), tmp_path / "models", seed_dir=seeds)
    assert not (tmp_path / "models/loras/example.safetensors").exists()
    assert not list((tmp_path / "models").glob(".castden-receipts/*.json"))

def test_cancellation_before_commit_creates_no_receipt(downloader, monkeypatch, tmp_path):
    stopped = False
    def progress(event):
        nonlocal stopped
        if event["phase"] == "verified":
            stopped = True
    data = b"model"
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data))
    with pytest.raises(downloader.InstallCancelled):
        run(downloader, manifest(data), tmp_path, progress=progress, cancelled=lambda: stopped)
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    assert not list(tmp_path.glob(".castden-receipts/*.json"))

def test_missing_seed_or_credential_refused_before_transfer(downloader, tmp_path):
    with pytest.raises(downloader.InstallError, match="bundled model"):
        run(downloader, manifest(seed=True), tmp_path / "models", seed_dir=tmp_path / "missing")
    doc = manifest()
    doc["files"][0].update(url="https://civitai.com/api/download/models/123?fileId=456", auth="civitai")
    with pytest.raises(downloader.InstallError, match="Connect civitai"):
        run(downloader, doc, tmp_path / "models")

def test_quota_measures_volume_not_cluster_capacity(downloader, tmp_path):
    data = b"model bytes"
    (tmp_path / "unrelated").write_bytes(b"x" * 25)
    with pytest.raises(downloader.InstallError, match="free space"):
        run(downloader, manifest(data), tmp_path / "models", quota_bytes=30, volume_root=tmp_path)

def test_concurrent_volume_installer_is_refused(downloader, tmp_path):
    with downloader._locked(tmp_path):
        with pytest.raises(downloader.InstallError, match="Another installer"):
            run(downloader, manifest(), tmp_path)

def test_auth_is_stripped_on_approved_cdn_redirect_and_other_hosts_denied(downloader):
    req = urllib.request.Request("https://civitai.com/api/download/models/123?fileId=456", headers={"Authorization": "Bearer fixture-secret", "Range": "bytes=4-"})
    handler = downloader._Redirects("civitai")
    moved = handler.redirect_request(req, None, 302, "Found", {}, "https://b2.civitai.com/file?signature=synthetic")
    assert not any(key.lower() == "authorization" for key in moved.headers)
    assert moved.get_header("Range") == "bytes=4-"
    with pytest.raises(downloader.InstallError) as error:
        handler.redirect_request(req, None, 302, "Found", {}, "http://localhost/private?token=fixture-secret")
    assert "fixture-secret" not in str(error.value)

def test_raw_provider_error_does_not_escape(downloader, monkeypatch, tmp_path):
    def denied(*_):
        raise urllib.error.HTTPError("https://origin?token=fixture-secret", 401, "fixture-secret", {}, io.BytesIO(b"fixture-secret"))
    monkeypatch.setattr(downloader, "_open", denied)
    with pytest.raises(downloader.InstallError) as error:
        run(downloader, manifest(), tmp_path)
    assert "fixture-secret" not in str(error.value)

def test_public_asset_inventory_and_current_graph_closure(tmp_path):
    import engine
    from installer.managed import models
    engine.configure(data_dir=tmp_path, packages_dir=ROOT / "packages")
    assert models.inventory("core")["files"] == 3
    assert models.inventory("core")["bytes"] == 18638004998
    assert models.inventory("core")["credential_providers"] == []
    assert models.inventory("rpg")["files"] == 5
    from engine.rendering.requirements import rpg_requirements
    expected = {name for fields in rpg_requirements()["models"].values() for names in fields.values() for name in names}
    assert {Path(f["path"]).name for f in models.load_manifest()["files"]} == expected
    cases = models.qualification_cases()
    assert not any(n["class_type"] == "LoraLoaderModelOnly" for n in cases[0]["workflow"].values())
    assert any(n["class_type"] == "Krea2PromptWeight" for n in cases[2]["workflow"].values())
    assert cases[2]["workflow_sha256"] == cases[3]["workflow_sha256"]
    assert cases[1]["workflow"]["6"]["inputs"]["height"] == 2112
    assert cases[2]["workflow"]["6"]["inputs"]["width"] == 2112

def test_the_rpg_proof_frames_render_the_themes_own_written_prompt(tmp_path):
    import engine
    from installer.managed import models
    engine.configure(data_dir=tmp_path, packages_dir=ROOT / "packages")
    genre = json.loads((ROOT / "packages/rpg/genre.json").read_text(encoding="utf-8"))
    written = genre["render"]["reference_prompts"]["rpgv7.3"][0]
    texts = lambda case: " ".join(n["inputs"]["text"] for n in case["workflow"].values()  # noqa: E731
                                  if isinstance(n["inputs"].get("text"), str))
    cases = models.qualification_cases()
    assert written[:80] not in texts(cases[0]) and models.PROMPT in texts(cases[0])
    for case in cases[1:]:
        assert written[:80] in texts(case) and models.PROMPT not in texts(case)

class HeadResponse:
    status = 200

    def __init__(self, headers=None):
        self.headers = {"Content-Type": "application/octet-stream", **(headers or {})}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, *_):
        pytest.fail("HEAD preflight must never read a model response body")

class RangeResponse(HeadResponse):
    def __init__(self, total, status=206, headers=None):
        super().__init__({"Content-Length": "1" if status == 206 else str(total),
                          **({"Content-Range": f"bytes 0-0/{total}"} if status == 206 else {}),
                          **(headers or {})})
        self.status = status
        self.reads = []
        self.closed = False

    def read(self, count):
        assert count == 1 and not self.reads, "CivitAI preflight can sample one byte only"
        self.reads.append(count)
        return b"x"

    def __exit__(self, *_):
        self.closed = True
        return False

def test_access_preflight_checks_all_remote_files_without_seed_or_full_payload(monkeypatch):
    from installer.managed import models
    doc = models.load_manifest("rpg")
    sizes = {entry["url"]: entry["bytes"] for entry in doc["files"] if entry["url"]}
    requests = []
    class Opener:
        def open(self, request, timeout):
            requests.append(request)
            assert 0 < timeout <= models.ACCESS_TIMEOUT_SECONDS
            if request.full_url.startswith("https://civitai.com/"):
                assert request.get_method() == "GET"
                assert request.get_header("Range") == "bytes=0-0"
                return RangeResponse(sizes[request.full_url])
            assert request.get_method() == "HEAD"
            return HeadResponse({"Content-Length": str(sizes[request.full_url])})
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    result = models.preflight_access(doc, {"civitai": "synthetic-key"})
    assert len(requests) == result["remote_files_checked"] == 5
    assert result["seed_files"] == 0
    assert result["credential_providers_verified"] == ["civitai"]
    assert all(row["length_verified"] for row in result["files"])
    assert "synthetic-key" not in json.dumps(result)
    for request in requests:
        if request.full_url.startswith("https://huggingface.co"):
            assert request.get_header("Authorization") is None

@pytest.mark.parametrize("family", ["civitai", "huggingface"])
def test_access_preflight_preserves_method_range_and_strips_credentials_on_redirect(monkeypatch, family):
    from installer.managed import models
    doc = manifest()
    doc["files"][0]["auth"] = family
    if family == "civitai":
        doc["files"][0]["url"] = "https://civitai.com/api/download/models/123?fileId=456"
    seen = []
    def build(*handlers):
        redirect = handlers[-1]
        assert redirect.max_redirections == 3
        class Opener:
            def open(self, request, timeout):
                expected = "GET" if family == "civitai" else "HEAD"
                assert request.get_method() == expected
                assert request.get_header("Authorization") == "Bearer synthetic-key"
                target = "https://civitai-delivery-worker-prod.5ac0637cfd0766c97916cefa3764fbdf.r2.cloudflarestorage.com/file?signature=private-synthetic" if family == "civitai" else "https://us.aws.cdn.hf.co/file?signature=private-synthetic"
                moved = redirect.redirect_request(request, None, 307, "Found", {}, target)
                seen.append(moved)
                assert moved.get_method() == expected
                assert not any(key.lower() == "authorization" for key in moved.headers)
                if family == "civitai":
                    assert moved.get_header("Range") == "bytes=0-0"
                    return RangeResponse(doc["files"][0]["bytes"])
                return HeadResponse({"Content-Length": str(doc["files"][0]["bytes"])})
        return Opener()
    monkeypatch.setattr(models.urllib.request, "build_opener", build)
    result = models.preflight_access(doc, {family: "synthetic-key"})
    assert len(seen) == 1
    assert "private-synthetic" not in json.dumps(result)

@pytest.mark.parametrize("status", [200, 206])
def test_civitai_access_samples_only_one_byte_and_closes_even_when_range_ignored(monkeypatch, status):
    from installer.managed import models
    doc = manifest()
    doc["files"][0].update(url="https://civitai.com/api/download/models/123?fileId=456", auth="civitai")
    response = RangeResponse(doc["files"][0]["bytes"], status)
    class Opener:
        def open(self, request, **_kwargs):
            assert request.get_method() == "GET"
            assert request.get_header("Range") == "bytes=0-0"
            return response
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    result = models.preflight_access(doc, {"civitai": "synthetic-key"})
    assert response.reads == [1] and response.closed
    assert result["files"][0]["sampled_bytes"] == 1
    assert result["files"][0]["length_verified"] is True

@pytest.mark.parametrize("status,headers", [
    (206, {"Content-Range": "bytes 0-0/999"}),
    (206, {"Content-Range": "bytes 0-1/23"}),
    (206, {"Content-Range": ""}),
    (206, {"Content-Length": "2"}),
    (200, {"Content-Length": "999"}),
    (200, {"Content-Length": "invalid"}),
])
def test_civitai_access_rejects_bad_ranges_and_sizes_before_reading(monkeypatch, status, headers):
    from installer.managed import models
    doc = manifest()
    doc["files"][0].update(url="https://civitai.com/api/download/models/123?fileId=456", auth="civitai")
    response = RangeResponse(doc["files"][0]["bytes"], status, headers)
    class Opener:
        def open(self, *_args, **_kwargs):
            return response
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    with pytest.raises(models.ModelAccessError):
        models.preflight_access(doc, {"civitai": "synthetic-key"})
    assert response.reads == [] and response.closed

def test_civitai_access_refuses_ignored_range_without_total_length(monkeypatch):
    from installer.managed import models
    doc = manifest()
    doc["files"][0].update(url="https://civitai.com/api/download/models/123?fileId=456", auth="civitai")
    response = RangeResponse(doc["files"][0]["bytes"], 200)
    response.headers.pop("Content-Length")
    class Opener:
        def open(self, *_args, **_kwargs):
            return response
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    with pytest.raises(models.ModelAccessError):
        models.preflight_access(doc, {"civitai": "synthetic-key"})
    assert response.reads == [] and response.closed

@pytest.mark.parametrize("headers", [{"Content-Length": "999"}, {"Content-Length": "invalid"},
                                      {"Content-Type": "text/html"}, {"Content-Type": "application/json"},
                                      {"Content-Encoding": "gzip"}])
def test_access_preflight_rejects_wrong_size_or_login_pages(monkeypatch, headers):
    from installer.managed import models
    class Opener:
        def open(self, *_args, **_kwargs):
            return HeadResponse(headers)
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    with pytest.raises(models.ModelAccessError):
        models.preflight_access(manifest(), {})

def test_access_preflight_distinguishes_missing_length_from_verified_bytes(monkeypatch):
    from installer.managed import models
    class Opener:
        def open(self, *_args, **_kwargs):
            return HeadResponse()
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    assert models.preflight_access(manifest(), {})["files"][0]["length_verified"] is False

@pytest.mark.parametrize("status", [401, 403, 405, 500])
def test_access_preflight_sanitizes_refusals_without_get_fallback(monkeypatch, status):
    from installer.managed import models
    methods = []
    class Opener:
        def open(self, request, **_kwargs):
            methods.append(request.get_method())
            raise urllib.error.HTTPError("https://origin?token=fixture-secret", status, "fixture-secret", {}, io.BytesIO(b"fixture-secret"))
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    with pytest.raises(models.ModelAccessError) as error:
        models.preflight_access(manifest(), {})
    assert methods == ["HEAD"]
    assert "fixture-secret" not in str(error.value)

def test_access_preflight_refuses_missing_or_invalid_key_before_network(monkeypatch):
    from installer.managed import models
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: pytest.fail("No requests before credential validation"))
    doc = manifest()
    doc["files"][0].update(url="https://civitai.com/api/download/models/123?fileId=456", auth="civitai")
    for credentials in ({}, {"civitai": ""}, {"civitai": "bad\nkey"}):
        with pytest.raises(models.ModelAccessError):
            models.preflight_access(doc, credentials)

def test_access_preflight_denies_unapproved_redirect(monkeypatch):
    from installer.managed import models
    def build(*handlers):
        handler = handlers[-1]
        class Opener:
            def open(self, request, **_kwargs):
                handler.redirect_request(request, None, 302, "Found", {}, "https://example.test/file?token=fixture-secret")
                pytest.fail("Unapproved redirect must be refused")
        return Opener()
    monkeypatch.setattr(models.urllib.request, "build_opener", build)
    with pytest.raises(models.ModelAccessError) as error:
        models.preflight_access(manifest(), {})
    assert "fixture-secret" not in str(error.value)

def test_access_preflight_concurrency_is_bounded(monkeypatch):
    import threading
    import time
    from installer.managed import models
    doc = manifest()
    doc["files"] = [{**doc["files"][0], "path": f"loras/file-{index}.safetensors"} for index in range(9)]
    lock = threading.Lock()
    active = maximum = checked = 0
    class Opener:
        def open(self, request, **_kwargs):
            nonlocal active, maximum, checked
            with lock:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.015)
            with lock:
                active -= 1
                checked += 1
            return HeadResponse()
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: Opener())
    result = models.preflight_access(doc, {})
    assert 1 < maximum <= models.ACCESS_WORKERS
    assert checked == result["remote_files_checked"] == 9

def test_access_preflight_expired_budget_opens_no_connection(monkeypatch):
    from installer.managed import models
    monkeypatch.setattr(models, "ACCESS_BUDGET_SECONDS", -1)
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: pytest.fail("No requests after budget expiry"))
    with pytest.raises(models.ModelAccessError, match="timed out"):
        models.preflight_access(manifest(), {})

def test_generic_dropin_preserves_all_groups_without_rpg_assumptions(tmp_path, monkeypatch):
    from installer.managed import models
    monkeypatch.setattr(models.urllib.request, "build_opener", lambda *_: pytest.fail("Loading a manifest must stay offline"))
    doc = manifest()
    doc.update(module="landscape-kit", version="2.1")
    doc["files"][0]["group"] = "foundation"
    doc["files"].append({**doc["files"][0], "path": "loras/brushwork.safetensors", "group": "brushwork"})
    source = tmp_path / "module.json"
    source.write_text(json.dumps(doc))
    loaded = models.load_module_manifest(str(source))
    assert loaded["module"] == "landscape-kit"
    assert {row["group"] for row in loaded["files"]} == {"foundation", "brushwork"}
    assert models.manifest_digest(loaded) == models.manifest_digest(doc)
    assert json.loads(source.read_text()) == doc
    assert list(tmp_path.iterdir()) == [source]
    with pytest.raises(models.ModelManifestError, match="other modules"):
        models.load_manifest(path=source)

def test_generic_dropin_reports_matching_image_seeds_without_local_copy(tmp_path):
    from installer.managed import models
    doc = manifest(seed=True)
    source = tmp_path / "module.json"
    source.write_text(json.dumps(doc))
    loaded = models.load_module_manifest(source)
    before = copy.deepcopy(loaded)
    report = models.module_inventory(loaded)
    assert loaded == before
    assert report["download_bytes"] == 0
    assert report["image_requirements"] == {
        "manifest_schema": 1, "model_formats": ["safetensors"], "download_origins": [],
        "bundled_seeds": [{"name": "example.safetensors", "bytes": doc["files"][0]["bytes"], "sha256": doc["files"][0]["sha256"]}],
        "custom_node_installation": False, "executable_hooks": False}

@pytest.mark.parametrize("raw", [b'{"key":"fixture-secret"', b'\xff', b'{"schema":1,"schema":2}',
                                  b'null', b'[]'])
def test_generic_dropin_refuses_malformed_files_without_echoing_contents(tmp_path, raw):
    from installer.managed import models
    source = tmp_path / "module.json"
    source.write_bytes(raw)
    with pytest.raises(models.ModelManifestError) as error:
        models.load_module_manifest(source)
    assert "fixture-secret" not in str(error.value)

def test_generic_dropin_rejects_size_limit_symlinks_and_nonfiles(tmp_path, monkeypatch):
    from installer.managed import models
    source = tmp_path / "module.json"
    source.write_text(json.dumps(manifest()))
    alias = tmp_path / "alias.json"
    alias.symlink_to(source)
    for candidate in (alias, tmp_path, tmp_path / "missing.json"):
        with pytest.raises(models.ModelManifestError):
            models.load_module_manifest(candidate)
    monkeypatch.setattr(models, "MAX_MANIFEST_BYTES", 10)
    with pytest.raises(models.ModelManifestError, match="regular model manifest"):
        models.load_module_manifest(source)

def test_generic_dropin_rejects_changed_file_identity(tmp_path, monkeypatch):
    from installer.managed import models
    source = tmp_path / "module.json"
    source.write_text(json.dumps(manifest()))
    real_fstat = models.os.fstat
    calls = 0
    def changed(fd):
        nonlocal calls
        calls += 1
        if calls == 2:
            source.write_text(json.dumps({**manifest(), "version": "changed"}))
        return real_fstat(fd)
    monkeypatch.setattr(models.os, "fstat", changed)
    with pytest.raises(models.ModelManifestError, match="changed while reading"):
        models.load_module_manifest(source)

def test_a_stat_by_name_that_lags_the_open_handle_is_not_a_change(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from installer.managed import models
    source = tmp_path / "module.json"
    source.write_text(json.dumps(manifest()))
    real_lstat = Path.lstat
    def lagging(self):
        value = real_lstat(self)
        if self != source:
            return value
        return SimpleNamespace(st_mode=value.st_mode, st_dev=value.st_dev, st_ino=value.st_ino,
                               st_size=0, st_mtime_ns=0, st_ctime_ns=0)
    monkeypatch.setattr(Path, "lstat", lagging)
    assert models.load_module_manifest(source)["module"] == "example"

def test_generic_dropin_enforces_frozen_image_schema(tmp_path):
    from installer.managed import models
    source = tmp_path / "module.json"
    for update in ({"schema": 2}, {"custom_nodes": ["install-code"]}, {"hooks": ["run-code"]}):
        source.write_text(json.dumps({**manifest(), **update}))
        with pytest.raises(models.ModelManifestError, match="Unsupported model manifest"):
            models.load_module_manifest(source)

def test_default_rpg_inventory_and_group_selection_remain_compatible():
    from installer.managed import models
    assert models.load_manifest()["module"] == "rpg"
    assert {row["group"] for row in models.load_manifest("core")["files"]} == {"core"}
    assert models.inventory("rpg")["files"] == 5
    assert models.inventory("rpg")["image_requirements"]["download_origins"] == ["civitai", "huggingface"]

def test_resumed_transfer_digest_matches_uninterrupted(downloader, monkeypatch, tmp_path):
    """"""
    data = bytes(range(256)) * 4  
    doc = manifest(data)
    monkeypatch.setattr(downloader, "CHUNK", 32)
    folder = tmp_path / "loras"
    folder.mkdir()
    part = folder / ("example.safetensors.part-" + doc["files"][0]["sha256"][:16])
    part.write_bytes(data[:70])  

    def opened(entry, offset, credentials):
        assert offset == 70
        return Response(data[offset:], 206, **{"Content-Range": f"bytes {offset}-{len(data) - 1}/{len(data)}"})

    monkeypatch.setattr(downloader, "_open", opened)
    digest = downloader._transfer(doc["files"][0], part, {}, lambda _: None, lambda: False, seed_dir=tmp_path)
    assert digest == hashlib.sha256(data).hexdigest()

    assert digest != hashlib.sha256(data[70:]).hexdigest()
    assert part.read_bytes() == data

def test_concurrent_files_transfer_at_once_and_all_verify(downloader, monkeypatch, tmp_path):
    import threading
    import time

    payload = b"synthetic concurrent payload"
    count = 8
    files = [{"path": f"loras/file-{index}.safetensors", "bytes": len(payload),
              "sha256": hashlib.sha256(payload).hexdigest(), "group": "rpg",
              "url": f"https://huggingface.co/Example/Model/resolve/{'a' * 40}/file-{index}.safetensors",
              "auth": "none"} for index in range(count)]
    doc = {"schema": 1, "module": "example", "version": "1", "files": files}
    lock = threading.Lock()
    active = 0
    maximum = 0
    events = []

    def opened(entry, offset, credentials):
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.05)
        with lock:
            active -= 1
        return Response(payload, **{"Content-Length": str(len(payload))})

    def progress(event):
        with lock:
            events.append(event)

    monkeypatch.setattr(downloader, "_open", opened)
    result = run(downloader, doc, tmp_path, progress=progress)
    assert len(result["files"]) == count

    assert 1 < maximum <= downloader.MAX_CONCURRENT_FILES
    for index in range(count):
        assert (tmp_path / f"loras/file-{index}.safetensors").read_bytes() == payload
    
    overall_events = [e for e in events if "overall_completed_bytes" in e]
    assert overall_events
    assert all(e["overall_completed_bytes"] <= e["overall_total_bytes"] for e in overall_events)
    complete = [e for e in events if e["phase"] == "complete"]
    assert complete and complete[-1]["overall_completed_bytes"] == complete[-1]["overall_total_bytes"] == count * len(payload)

def test_segmented_transfer_splits_ranges_and_verifies(downloader, monkeypatch, tmp_path):
    data = bytes(range(256)) * 2  
    doc = manifest(data)
    monkeypatch.setattr(downloader, "SEGMENT_THRESHOLD_BYTES", 100)
    monkeypatch.setattr(downloader, "MIN_SEGMENT_BYTES", 100)
    monkeypatch.setattr(downloader, "TARGET_SEGMENT_BYTES", 128)
    monkeypatch.setattr(downloader, "MAX_SEGMENTS", 4)
    monkeypatch.setattr(downloader, "MIN_STEAL_BYTES", 32)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    requested = []

    def opened_range(entry, start, end, credentials):
        requested.append((start, end))
        chunk = data[start:end + 1]
        return Response(chunk, 206, **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                       "Content-Length": str(len(chunk))})

    monkeypatch.setattr(downloader, "_open_range", opened_range)
    result = run(downloader, doc, tmp_path)
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    assert result["manifest_sha256"] == downloader.manifest_digest(doc)

    assert len(requested) >= 4, "the queue should have handed out at least its initial ranges"
    assert min(s for s, _ in requested) == 0
    assert max(e for _, e in requested) == len(data) - 1
    assert all(0 <= s <= e <= len(data) - 1 for s, e in requested)

@pytest.mark.skipif(os.name == "nt", reason="the model installer writes to the Linux pod's volume only")
def test_segmented_cancellation_keeps_the_partial_and_a_record_of_what_it_lacks(downloader, monkeypatch, tmp_path):
    """A cancelled segmented download keeps its bytes. A record beside them names the ranges still missing,
    so the partial can never pass for complete, and the next run fetches only those ranges."""
    data = bytes(range(256)) * 2
    doc = manifest(data)
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    lock = threading.Lock()
    reads = [0]

    class CountedResponse(Response):
        def read(self, *args):
            with lock:
                reads[0] += 1
            return super().read(*args)

    def opened_range(_source, start, end, _credentials):
        return CountedResponse(data[start:end + 1], 206, **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                                            "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", opened_range)
    with pytest.raises(downloader.InstallCancelled):
        run(downloader, doc, tmp_path, cancelled=lambda: reads[0] >= 6)
    part = next((tmp_path / "loras").glob("*.part-*[0-9a-f]"))
    record = json.loads(downloader._ranges_record(part).read_text())
    missing = [tuple(span) for span in record["missing"]]
    lacking = sum(e - s + 1 for s, e in missing)
    assert record["size"] == len(data) and 0 < lacking < len(data)
    kept = part.read_bytes()
    covered = set(range(len(data))) - {i for s, e in missing for i in range(s, e + 1)}
    assert all(kept[i] == data[i] for i in covered), "a byte the record calls written is wrong"

    written = []
    real_pwrite = os.pwrite

    def recording_pwrite(fd, payload, offset):
        with lock:
            written.append((offset, len(payload)))
        return real_pwrite(fd, payload, offset)

    monkeypatch.setattr(os, "pwrite", recording_pwrite)
    monkeypatch.setattr(downloader, "_open_range", opened_range)
    run(downloader, doc, tmp_path)
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    rewritten = {i for offset, length in written for i in range(offset, offset + length)}
    assert rewritten == {i for s, e in missing for i in range(s, e + 1)}, "the resumed run refetched bytes it had"
    assert not list((tmp_path / "loras").glob("*.ranges")), "the record outlived its promoted file"

@pytest.mark.skipif(os.name == "nt", reason="the model installer writes to the Linux pod's volume only")
def test_a_partial_with_holes_counts_only_its_written_bytes(downloader, tmp_path):
    part = tmp_path / "loras" / "x.safetensors.part-0123456789abcdef"
    part.parent.mkdir()
    with part.open("wb") as stream:
        stream.truncate(1000)
    downloader._write_missing(part, 1000, [(100, 199), (900, 999)])
    assert downloader._partial_bytes(part, 1000) == 800
    downloader._ranges_record(part).write_text("{not json")
    assert downloader._partial_bytes(part, 1000) == 0, "an unreadable record must not vouch for any byte"

@pytest.mark.skipif(os.name == "nt", reason="the model installer writes to the Linux pod's volume only")
def test_a_streamed_download_never_trusts_a_segmented_partial(downloader, monkeypatch, tmp_path):
    """A partial with holes has the full length, so the single-stream path must start it over."""
    data = b"streamed payload " * 20
    doc = manifest(data)
    target = tmp_path / "loras/example.safetensors"
    part = target.with_name(target.name + ".part-" + doc["files"][0]["sha256"][:16])
    part.parent.mkdir()
    part.write_bytes(b"\0" * len(data))
    downloader._write_missing(part, len(data), [(0, len(data) - 1)])
    offsets = []

    def opened(_entry, have, _credentials):
        offsets.append(have)
        return Response(data, **{"Content-Length": str(len(data))})

    monkeypatch.setattr(downloader, "_open", opened)
    run(downloader, doc, tmp_path)
    assert offsets == [0] and target.read_bytes() == data

def test_progress_events_gain_additive_fields_without_losing_existing_ones(downloader, monkeypatch, tmp_path):
    """"""
    data = b"x" * 5000
    doc = manifest(data)
    monkeypatch.setattr(downloader, "CHUNK", 500)
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(data, **{"Content-Length": str(len(data))}))
    events = []
    run(downloader, doc, tmp_path, progress=events.append)
    downloading = [e for e in events if e["phase"] == "downloading"]
    assert downloading
    for event in downloading:
        assert {"phase", "path", "completed_bytes", "total_bytes"} <= set(event)
        assert event["file_index"] == 1 and event["file_count"] == 1
        assert event["attempt"] == 1
        assert event["connections"] == 1
        assert event["overall_total_bytes"] == len(data)
        assert event["overall_completed_bytes"] <= event["overall_total_bytes"]

    assert "bytes_per_second" in downloading[-1]
    assert "eta_seconds" in downloading[-1]

def _segmented(downloader, monkeypatch):
    """"""
    monkeypatch.setattr(downloader, "SEGMENT_THRESHOLD_BYTES", 100)
    monkeypatch.setattr(downloader, "MIN_SEGMENT_BYTES", 100)
    monkeypatch.setattr(downloader, "TARGET_SEGMENT_BYTES", 128)
    monkeypatch.setattr(downloader, "MAX_SEGMENTS", 4)
    monkeypatch.setattr(downloader, "MIN_STEAL_BYTES", 32)

    monkeypatch.setattr(downloader, "CHUNK", 16)

@pytest.mark.skipif(os.name == "nt", reason="the model installer writes to the Linux pod's volume only")
def test_every_byte_is_written_exactly_once_while_ranges_are_stolen(downloader, monkeypatch, tmp_path):
    """"""
    data = bytes(range(256)) * 2
    doc = manifest(data)
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    written = []
    lock = threading.Lock()
    real_pwrite = os.pwrite

    def recording_pwrite(fd, payload, offset):
        with lock:
            written.append((offset, len(payload)))
        return real_pwrite(fd, payload, offset)

    monkeypatch.setattr(os, "pwrite", recording_pwrite)
    monkeypatch.setattr(downloader, "_open_range", lambda _source, start, end, _c: Response(
        data[start:end + 1], 206, **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                     "Content-Length": str(end - start + 1)}))
    run(downloader, doc, tmp_path)
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    seen = set()
    for offset, length in written:
        span = range(offset, offset + length)
        assert not seen.intersection(span), f"byte written twice near offset {offset}"
        seen.update(span)
    assert seen == set(range(len(data))), "every byte is written exactly once"

def test_a_straggling_range_is_taken_over_rather_than_left_to_one_connection(downloader, monkeypatch, tmp_path):
    """"""
    data = bytes(range(256)) * 2
    doc = manifest(data)
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    handed_out = []
    lock = threading.Lock()

    def opened_range(_source, start, end, _credentials):
        with lock:
            handed_out.append((start, end))
        return Response(data[start:end + 1], 206,
                        **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                           "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", opened_range)
    run(downloader, doc, tmp_path)

    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    assert all(0 <= s <= e < len(data) for s, e in handed_out)

def test_the_range_queue_hands_a_stragglers_tail_to_a_freed_worker(downloader):
    """"""
    size = 1024 * 1024 * 1024  
    queue = downloader._RangeQueue(size, 2)
    first, second = queue.take(), queue.take()
    assert (first.start, first.end) == (0, size // 2 - 1)
    assert (second.start, second.end) == (size // 2, size - 1)
    original_end = first.end
    stolen = queue.take()
    assert stolen is not None, "a freed worker was given nothing while a straggler held half the file"

    assert stolen.start == first.end + 1 and stolen.end == original_end
    assert first.end < stolen.start <= original_end
    
    assert stolen.start >= first.cursor + downloader.CHUNK

def test_the_range_queue_leaves_a_nearly_finished_straggler_alone(downloader):
    """"""
    queue = downloader._RangeQueue(downloader.MIN_STEAL_BYTES, 1)
    only = queue.take()
    assert only is not None
    assert queue.take() is None

def test_a_mirror_is_held_to_the_same_origin_allowlist_as_its_primary(downloader, tmp_path):
    """"""
    doc = manifest(b"payload")
    doc["files"][0]["mirrors"] = [{"url": "https://mirror.invalid/model.safetensors", "auth": "none"}]
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(doc)

def test_a_mirror_credential_must_match_its_own_origin(downloader):
    doc = manifest(b"payload")
    doc["files"][0]["mirrors"] = [
        {"url": "https://civitai.com/api/download/models/3064297?fileId=2943083", "auth": "huggingface"}]
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(doc)

def test_a_valid_mirror_is_accepted_and_carries_its_own_auth(downloader):
    doc = manifest(b"payload")
    doc["files"][0]["mirrors"] = [
        {"url": "https://civitai.com/api/download/models/3064297?fileId=2943083", "auth": "civitai"}]
    checked = downloader.validate_manifest(doc)
    sources = downloader._sources(checked["files"][0], credentials={"civitai": "fixture-access"})
    assert len(sources) == 2
    assert sources[1]["auth"] == "civitai" and "civitai.com" in sources[1]["url"]

def test_a_mirror_whose_key_is_absent_is_never_asked(downloader, monkeypatch, tmp_path):
    """Without a CivitAI key the CivitAI mirror can only fail, and each failure counts against the transfer."""
    data = bytes(range(256)) * 2
    doc = manifest(data)
    doc["files"][0]["mirrors"] = [
        {"url": "https://civitai.com/api/download/models/3064297?fileId=2943083", "auth": "civitai"}]
    assert len(downloader._sources(downloader.validate_manifest(doc)["files"][0], credentials={})) == 1
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "STREAM_GRACE_SECONDS", 0)
    monkeypatch.setattr(downloader, "MIN_STREAM_BYTES_PER_SECOND", 1 << 40)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    used = set()

    def opened(source, start, end, _credentials):
        used.add(source["url"])
        return Response(data[start:end + 1], 206, **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                                     "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", opened)
    run(downloader, doc, tmp_path)
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    assert not any("civitai" in url for url in used)

def _refusing(url, code=403):
    return urllib.error.HTTPError(url, code, "Forbidden", {}, None)

def test_a_refusing_mirror_never_aborts_a_working_primary(downloader, monkeypatch, tmp_path):
    data = bytes(range(256)) * 2
    doc = manifest(data)
    doc["files"][0]["mirrors"] = [
        {"url": "https://civitai.com/api/download/models/3064297?fileId=2943083", "auth": "civitai"}]
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "MAX_RANGE_FAILURES", 0)
    monkeypatch.setattr(downloader, "STREAM_GRACE_SECONDS", 0)
    monkeypatch.setattr(downloader, "MIN_STREAM_BYTES_PER_SECOND", 1 << 40)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    refusals = []
    lock = threading.Lock()

    def opened(source, start, end, _credentials):
        if "civitai" in source["url"]:
            with lock:
                refusals.append(start)
            raise _refusing(source["url"])
        return Response(data[start:end + 1], 206, **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                                     "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", opened)
    run(downloader, doc, tmp_path, credentials={"civitai": "fixture-access"})
    assert refusals, "the mirror was never tried, so this proves nothing"
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data

def test_when_every_source_refuses_the_partial_is_kept_and_the_refusal_named(downloader, monkeypatch, tmp_path):
    data = bytes(range(256)) * 2
    doc = manifest(data)
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    served = [0]
    lock = threading.Lock()

    def opened(source, start, end, _credentials):
        with lock:
            served[0] += 1
            first = served[0] == 1
        if not first:
            raise _refusing(source["url"])
        return Response(data[start:end + 1], 206, **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                                                     "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", opened)
    with pytest.raises(downloader.InstallError, match="refused download access"):
        run(downloader, doc, tmp_path)
    part = next((tmp_path / "loras").glob("*.part-*[0-9a-f]"))
    assert 0 < downloader._partial_bytes(part, len(data)) < len(data), "the bytes fetched before the refusal were lost"

def test_a_bundled_seed_cannot_declare_mirrors(downloader):
    doc = manifest(b"payload")
    entry = doc["files"][0]
    entry["url"] = None
    entry["auth"] = "none"
    entry["seed"] = entry["path"].split("/")[1]
    entry["mirrors"] = [{"url": "https://civitai.com/api/download/models/1?fileId=2", "auth": "civitai"}]
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(doc)

def test_a_dropped_range_connection_returns_its_bytes_to_the_queue(downloader, monkeypatch, tmp_path):
    """"""
    data = bytes(range(256)) * 2
    doc = manifest(data)
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    failed = []
    lock = threading.Lock()

    def flaky(_source, start, end, _credentials):
        with lock:
            first = not failed
            if first:
                failed.append((start, end))
        if first:
            raise urllib.error.URLError("synthetic dropped connection")
        return Response(data[start:end + 1], 206,
                        **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                           "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", flaky)
    result = run(downloader, doc, tmp_path)
    assert failed, "the synthetic failure never fired"
    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    assert result["manifest_sha256"] == downloader.manifest_digest(doc)

def test_the_queue_requeues_only_the_unfetched_remainder(downloader):
    """"""
    queue = downloader._RangeQueue(1000, 1)
    claimed = queue.take()
    queue.advance(claimed, 400)
    queue.release(claimed)
    again = queue.take()
    assert again is not None
    assert (again.start, again.end) == (400, 999), "the released range restarted from zero"

def test_a_crawling_stream_is_abandoned_and_its_bytes_move_to_another_origin(downloader, monkeypatch, tmp_path):
    """"""
    data = bytes(range(256)) * 2
    doc = manifest(data)
    doc["files"][0]["mirrors"] = [
        {"url": "https://civitai.com/api/download/models/3064297?fileId=2943083", "auth": "civitai"}]
    _segmented(downloader, monkeypatch)
    monkeypatch.setattr(downloader, "STREAM_GRACE_SECONDS", 0)
    monkeypatch.setattr(downloader, "MIN_STREAM_BYTES_PER_SECOND", 1 << 40)  
    monkeypatch.setattr(downloader, "_open", lambda *_: pytest.fail("A segmented file must not use the single-stream opener"))
    used = []
    lock = threading.Lock()

    def opened(source, start, end, _credentials):
        with lock:
            used.append(source["url"])
        return Response(data[start:end + 1], 206,
                        **{"Content-Range": f"bytes {start}-{end}/{len(data)}",
                           "Content-Length": str(end - start + 1)})

    monkeypatch.setattr(downloader, "_open_range", opened)
    result = downloader.run_manifest(doc, lambda _e: None, lambda: False, models_dir=tmp_path,
                                     credentials={"civitai": "fixture-access"})

    assert (tmp_path / "loras/example.safetensors").read_bytes() == data
    assert result["manifest_sha256"] == downloader.manifest_digest(doc)
    assert len({u for u in used}) == 2, "a stalling stream never rotated to the mirror"
