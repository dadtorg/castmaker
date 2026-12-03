""""""
from __future__ import annotations

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from server import documentation
from server.app import create_app

@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path / "docs"
    root.mkdir()
    monkeypatch.setattr(documentation, "DOCS_ROOT", root)
    files = {
        "index.html": b"<h1>Local documentation</h1>",
        "user-guide/index.html": b"<h1>User guide</h1>",
        "_astro/style.css": b"body { color: black; }",
        "_astro/search.js": b"export const search = true;",
        "search.json": b'{"pages": []}',
    }
    manifest = {"schema": 1, "base": "/docs/", "inputs": {}, "files": {}}
    for name, data in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        manifest["files"][name] = {
            "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
        }
    (root / "manifest.json").write_text(json.dumps(manifest))
    
    return root, manifest, TestClient(create_app())

def test_directory_urls_and_help_page(site):
    _, _, client = site
    for source, destination in [("/docs", "/docs/"), ("/docs/user-guide", "/docs/user-guide/")]:
        response = client.get(source, follow_redirects=False)
        assert response.status_code == 308
        assert response.headers["location"] == destination
    response = client.get("/docs/user-guide/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == "<h1>User guide</h1>"

@pytest.mark.parametrize("path,mime", [
    ("/docs/_astro/style.css", "text/css"),
    ("/docs/_astro/search.js", "javascript"),
    ("/docs/search.json", "application/json"),
])
def test_asset_mime_head_and_cache(site, path, mime):
    _, _, client = site
    response = client.get(path)
    assert response.status_code == 200
    assert mime in response.headers["content-type"]
    assert response.headers["x-content-type-options"] == "nosniff"
    head = client.head(path)
    assert head.status_code == 200
    assert head.content == b""
    assert head.headers["content-length"] == str(len(response.content))
    assert head.headers["etag"] == response.headers["etag"]
    cached = client.get(path, headers={"If-None-Match": response.headers["etag"]})
    assert cached.status_code == 304
    assert cached.content == b""

def test_unlisted_files_and_other_surfaces_do_not_fall_through(site):
    root, _, client = site
    (root / "private.txt").write_text("not exported")
    assert client.get("/docs/private.txt").status_code == 404
    assert client.get("/docs/manifest.json").status_code == 404
    missing = client.get("/docs/absent/")
    assert missing.status_code == 404
    assert "npm run docs:build" in missing.text
    assert client.head("/docs/absent/").content == b""
    assert client.post("/docs/").status_code == 405
    for path in ("/api/no-such-route", "/not-documentation"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
    assert client.get("/api/health").status_code == 200

@pytest.mark.parametrize("path", [
    "/docs/%2e%2e/private.txt", "/docs/%2e/private.txt",
    "/docs/.env", "/docs/nested/.secret", "/docs/..%5cprivate.txt",
    "/docs/%2Fprivate.txt",
])
def test_unsafe_paths_are_refused_even_if_manifest_declares_them(site, path):
    root, manifest, client = site
    (root.parent / "private.txt").write_text("private")
    for name in ("../private.txt", "./private.txt", ".env", "nested/.secret", "..\\private.txt", "/private.txt"):
        manifest["files"][name] = {"sha256": hashlib.sha256(b"private").hexdigest(), "bytes": 7}
    (root / "manifest.json").write_text(json.dumps(manifest))
    response = client.get(path)
    assert response.status_code == 404
    assert "private" not in response.text

@pytest.mark.parametrize("kind", ["file", "directory", "manifest", "root"])
def test_symlink_escape_is_refused(site, kind, monkeypatch):
    root, manifest, client = site
    outside = root.parent / "outside"
    outside.mkdir()
    data = b"private material"
    (outside / "secret.txt").write_bytes(data)
    name = "secret.txt" if kind == "file" else "linked/secret.txt"
    if kind == "file":
        (root / name).symlink_to(outside / "secret.txt")
    elif kind == "directory":
        (root / "linked").symlink_to(outside, target_is_directory=True)
    elif kind == "manifest":
        (outside / "manifest.json").write_text(json.dumps(manifest))
        (root / "manifest.json").unlink()
        (root / "manifest.json").symlink_to(outside / "manifest.json")
        assert client.get("/docs/").status_code == 404
        return
    else:
        alias = root.parent / "alias"
        alias.symlink_to(root, target_is_directory=True)
        monkeypatch.setattr(documentation, "DOCS_ROOT", alias)
        assert client.get("/docs/").status_code == 404
        return
    manifest["files"][name] = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
    (root / "manifest.json").write_text(json.dumps(manifest))
    response = client.get("/docs/" + name)
    assert response.status_code == 404
    assert "private material" not in response.text

@pytest.mark.parametrize("damage", ["missing", "malformed", "schema", "base", "digest", "size", "file"])
def test_broken_build_is_docs_only_and_recovery_needs_no_restart(site, damage):
    root, manifest, client = site
    original = (root / "manifest.json").read_bytes()
    if damage == "missing":
        (root / "manifest.json").unlink()
    elif damage == "malformed":
        (root / "manifest.json").write_text("not JSON")
    elif damage == "file":
        (root / "index.html").write_text("changed after build")
    else:
        if damage in ("schema", "base"):
            manifest[damage] = "wrong"
        else:
            manifest["files"]["index.html"]["sha256" if damage == "digest" else "bytes"] = "wrong"
        (root / "manifest.json").write_text(json.dumps(manifest))
    assert client.get("/docs/").status_code == 404
    assert client.get("/api/health").status_code == 200
    (root / "manifest.json").write_bytes(original)
    (root / "index.html").write_bytes(b"<h1>Local documentation</h1>")
    assert client.get("/docs/").status_code == 200

@pytest.mark.parametrize("headers", [
    {"Host": "untrusted.example"},
    {"Origin": "https://untrusted.example"},
    {"Sec-Fetch-Site": "cross-site"},
])
def test_docs_keeps_local_security_boundary(site, headers):
    _, _, client = site
    response = client.get("/docs/", headers=headers)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"

def test_absent_root_does_not_stop_application(tmp_path, monkeypatch):
    monkeypatch.setattr(documentation, "DOCS_ROOT", tmp_path / "not-built")
    client = TestClient(create_app())
    assert client.get("/api/health").status_code == 200
    assert client.get("/docs/").status_code == 404
