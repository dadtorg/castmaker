""""""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import urllib.request

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://files.example.org/checkpoints/"
HOST = "files.example.org"

@pytest.fixture
def downloader(monkeypatch):
    spec = importlib.util.spec_from_file_location("origin_model_install", ROOT / "infra/runpod/image/model_install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "RESERVE_BYTES", 0)
    monkeypatch.setattr(module, "_open", lambda *_: pytest.fail("Unexpected network request"))
    return module

class Response(io.BytesIO):
    def __init__(self, data, status=200, **headers):
        super().__init__(data)
        self.status = status
        self.headers = {"Content-Type": "application/octet-stream", **headers}

def pack_manifest(data=b"own adapter bytes", *, url=BASE + "own.safetensors", auth="none", origins=None):
    entry = {"path": "loras/own.safetensors", "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
             "group": "theme", "url": url, "auth": auth}
    return {"schema": 1, "module": "theme", "version": "1", "files": [entry],
            "origins": [{"name": "own", "base": BASE}] if origins is None else origins}

def run(module, doc, root, **kwargs):
    return module.run_manifest(doc, lambda _: None, lambda: False, models_dir=root, **kwargs)

def test_a_declared_origin_resolves_and_an_undeclared_one_does_not(downloader):
    origins = [{"name": "own", "base": BASE}]
    assert downloader._url_family(BASE + "own.safetensors", origins) == "origin:own"
    with pytest.raises(downloader.InstallError):
        downloader._url_family(BASE + "own.safetensors")
    canonical = downloader.validate_manifest(pack_manifest())
    assert canonical["origins"] == origins

@pytest.mark.parametrize("base", [
    "http://files.example.org/checkpoints/", "https://files.example.org/checkpoints",
    "https://files.example.org/", "https://files.example.org:8443/checkpoints/",
    "https://files.example.org:443/checkpoints/", "https://@files.example.org/checkpoints/",
    "https://files.example.org/checkpoints/?x=1", "https://files.example.org/checkpoints/#a",
    "https://files.example.org/check%2Fpoints/", "https://files.example.org/../checkpoints/",
    "https://Files.Example.org/checkpoints/", "https://files.example.org./checkpoints/",
    "https://203.0.113.10/checkpoints/", "https://localhost/checkpoints/", "https://nas.local/checkpoints/",
    "https://files.example.test/checkpoints/", "https://huggingface.co/checkpoints/",
    "https://cdn.huggingface.co/checkpoints/", "https://civitai.com/checkpoints/",
    "https://github.com/checkpoints/", "https://bücher.example.org/checkpoints/",
])
def test_an_origin_base_that_is_not_one_exact_public_https_folder_is_refused(downloader, base):
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(pack_manifest(url=base + "own.safetensors", origins=[{"name": "own", "base": base}]))

@pytest.mark.parametrize("origins", [
    [], [{"name": "own", "base": BASE}, {"name": "two", "base": "https://more.example.org/w/"}],
    [{"name": "civitai", "base": BASE}], [{"name": "Own", "base": BASE}], [{"name": "o", "base": BASE}],
    [{"name": "own", "base": BASE, "auth": "none"}], [{"name": "own"}], "https://files.example.org/checkpoints/",
    {"name": "own", "base": BASE},
])
def test_the_origin_declaration_itself_is_strict(downloader, origins):
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(pack_manifest(origins=origins))

@pytest.mark.parametrize("url", [
    BASE + "own.safetensors?x=1", BASE + "sub/own.safetensors", BASE + "own.bin", BASE + "own%2F.safetensors",
    BASE + "..%2Fown.safetensors", "https://files.example.org/other/own.safetensors",
    "https://files.example.org.evil.test/checkpoints/own.safetensors", "http://files.example.org/checkpoints/own.safetensors",
    "https://files.example.org:8443/checkpoints/own.safetensors", "https://FILES.example.org/checkpoints/own.safetensors",
])
def test_a_file_url_must_sit_exactly_one_level_under_the_declared_folder(downloader, url):
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(pack_manifest(url=url))

@pytest.mark.parametrize("auth", ["civitai", "huggingface"])
def test_no_credential_is_ever_attached_to_a_pack_origin(downloader, auth):
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(pack_manifest(auth=auth))
    doc = pack_manifest()
    doc["files"][0]["mirrors"] = [{"url": BASE + "own.safetensors", "auth": auth}]
    with pytest.raises(downloader.InstallError):
        downloader.validate_manifest(doc)

def test_a_manifest_without_an_origin_canonicalizes_exactly_as_before(downloader):
    rpg = json.loads((ROOT / "packages/rpg/install.json").read_text())
    canonical = downloader.validate_manifest(rpg)
    assert "origins" not in canonical and set(canonical) == {"schema", "module", "version", "files"}
    with_origin = pack_manifest()
    without = copy.deepcopy(with_origin)
    without.pop("origins")
    without["files"][0]["url"] = "https://huggingface.co/Example/Model/resolve/" + "a" * 40 + "/own.safetensors"
    assert downloader.manifest_digest(with_origin) != downloader.manifest_digest(without)

def test_every_download_path_refuses_an_unconfirmed_origin_before_any_network(downloader, tmp_path):
    with pytest.raises(downloader.InstallError, match=HOST):
        run(downloader, pack_manifest(), tmp_path)
    with pytest.raises(downloader.InstallError, match=HOST):
        run(downloader, pack_manifest(), tmp_path, accepted_origins={"other.example.org"})
    assert not any(tmp_path.rglob("*.safetensors*")) and not (tmp_path / ".castden-receipts").exists()

def test_a_confirmed_origin_downloads_without_credentials_and_is_bound_by_its_hash(downloader, monkeypatch, tmp_path):
    data = b"own adapter bytes"
    seen = []

    def opened(entry, offset, credentials):
        seen.append((entry["url"], dict(credentials), tuple(entry.get("origins", ()))))
        return Response(data, **{"Content-Length": str(len(data))})
    monkeypatch.setattr(downloader, "_open", opened)
    receipt = run(downloader, pack_manifest(data), tmp_path, accepted_origins={HOST}, credentials={"civitai": "fixture-key"})
    assert (tmp_path / "loras/own.safetensors").read_bytes() == data
    assert receipt["manifest_sha256"] == downloader.manifest_digest(pack_manifest(data))
    assert seen[0][0] == BASE + "own.safetensors" and seen[0][2] == ({"name": "own", "base": BASE},)
    monkeypatch.setattr(downloader, "_open", lambda *_: Response(b"replaced bytes!!!"))
    (tmp_path / "loras/own.safetensors").unlink()
    with pytest.raises(downloader.InstallError, match="SHA-256"):
        run(downloader, pack_manifest(data), tmp_path, accepted_origins={HOST})

def test_the_real_opener_sends_no_authorization_to_a_pack_origin(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("origin_opener", ROOT / "infra/runpod/image/model_install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    captured = []

    class Opener:
        def open(self, request, timeout):
            captured.append(dict(request.header_items()))
            return Response(b"x")
    monkeypatch.setattr(module.urllib.request, "build_opener", lambda *handlers: Opener())
    entry = {"url": BASE + "own.safetensors", "auth": "none", "origins": ({"name": "own", "base": BASE},)}
    module._open(entry, 0, {"civitai": "fixture-key", "huggingface": "fixture-key"})
    assert captured and not any(k.lower() == "authorization" for k in captured[0])
    with pytest.raises(module.InstallError):
        module._open({**entry, "auth": "civitai"}, 0, {"civitai": "fixture-key"})

def test_a_pack_origin_redirects_only_to_its_own_host(downloader):
    assert downloader._redirect_allowed("origin:own", BASE + "own.safetensors?sig=1", HOST)
    assert not downloader._redirect_allowed("origin:own", "https://elsewhere.example.org/own.safetensors", HOST)
    assert not downloader._redirect_allowed("origin:own", "http://files.example.org/own.safetensors", HOST)
    assert not downloader._redirect_allowed("origin:own", BASE + "own.safetensors")
    handler = downloader._Redirects("origin:own", HOST)
    request = urllib.request.Request(BASE + "own.safetensors")
    with pytest.raises(downloader.InstallError):
        handler.redirect_request(request, None, 302, "Found", {}, "https://elsewhere.example.org/own.safetensors")

def test_the_managed_access_check_refuses_an_unconfirmed_origin_without_network(monkeypatch):
    from installer.managed import models
    monkeypatch.setattr(urllib.request, "build_opener", lambda *_: pytest.fail("Unexpected network request"))
    with pytest.raises(models.ModelAccessError, match=HOST):
        models.preflight_access(pack_manifest())
    summary = models.module_inventory(pack_manifest())
    assert summary["image_requirements"]["download_origins"] == ["origin:own"]

def test_the_local_comfyui_path_uses_a_downloader_that_refuses_an_unconfirmed_origin(tmp_path):
    from installer.local_comfy import host
    module = host.portable_downloader()
    with pytest.raises(module.InstallError, match=HOST):
        module.run_manifest(pack_manifest(), lambda _: None, lambda: False, models_dir=tmp_path)

def test_drop_in_fetch_never_accepts_a_pack_origin():
    from engine.core.services import dropin
    repairs = []
    assert dropin._repair_weight_source({"source": "pack", "file": "loras/own.safetensors"}, 0, repairs) is None
    assert repairs
