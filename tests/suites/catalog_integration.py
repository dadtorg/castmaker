""""""
from __future__ import annotations

import hashlib
from io import BytesIO

import pytest
from PIL import Image

from server.studio_media import preview

@pytest.mark.parametrize("tier,edge,encoding", [
    ("wall", 400, "JPEG"), ("tile", 600, "JPEG"),
    ("grid", 1400, "JPEG"), ("plate", 1800, "WEBP"),
])
def test_catalog_browse_tiers_preserve_source_dimensions_and_original(tmp_path, tier, edge, encoding):
    source = tmp_path / "synthetic.png"
    Image.new("RGB", (1200, 1800), "#6a5b40").save(source)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    target = preview(source, tmp_path / "cache", tier)
    with Image.open(BytesIO(target.read_bytes())) as derived:
        assert max(derived.size) == edge
        assert derived.format == encoding
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    assert preview(source, tmp_path / "cache", tier) == target

def test_catalog_native_plate_applies_orientation_and_removes_metadata(tmp_path):
    source = tmp_path / "synthetic.jpg"
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "synthetic fixture metadata"
    Image.new("RGB", (120, 180), "#6a5b40").save(source, exif=exif)
    target = preview(source, tmp_path / "cache", "plate")
    with Image.open(target) as derived:
        assert derived.size == (180, 120)
        assert not derived.getexif()

def test_catalog_preview_rejects_redirected_cache(tmp_path):
    source = tmp_path / "synthetic.png"
    Image.new("RGB", (10, 10)).save(source)
    other = tmp_path / "elsewhere"
    other.mkdir()
    cache = tmp_path / "cache"
    cache.symlink_to(other, target_is_directory=True)
    with pytest.raises(ValueError, match="storage needs repair"):
        preview(source, cache, "plate")
    assert not list(other.iterdir())

from suites.studio_contract import made, studio

def test_catalogue_organization_and_setup_copies_work_offline(studio):
    client, host = studio
    original = made(client, "/scenes", {"category": "rpg", "title": "Observatory"})
    copied = client.post(f"/api/studio/scenes/{original['id']}/duplicate", json={"mode": "setup"})
    assert copied.status_code == 201, copied.text
    assert copied.json()["id"] != original["id"]
    assert copied.json()["queued"] == 0
    response = client.post(f"/api/studio/scenes/{original['id']}/images", json={"beat": "Dawn", "and_write": False, "and_render": False})
    assert response.status_code == 201, response.text
    assert client.get("/api/studio/jobs?active=1").json()["jobs"] == []
    assert host.readiness.snapshot()["configuration"]["deepinfra_api_key_set"] is False

def test_catalogue_copy_generation_is_refused_before_creating_another_scene(studio):
    client, _host = studio
    original = made(client, "/scenes", {"category": "rpg", "title": "Observatory"})
    response = client.post(f"/api/studio/scenes/{original['id']}/duplicate", json={"mode": "shots", "render": True})
    assert response.status_code == 409
    assert "Reconnect in setup" in response.json()["error"]["message"]
    assert client.get("/api/studio/scenes?category=rpg").json()["total"] == 1
    assert client.get("/api/studio/jobs?active=1").json()["jobs"] == []

def test_catalogue_roster_import_keeps_explicit_offline_intent(studio):
    import json
    client, _host = studio
    document = json.dumps({"kind": "dropin", "format": 1, "model": {"name": "Imported Knight", "age": 32}})
    body = {"category": "rpg", "text": document, "and_render": False, "render_plates": False}
    previewed = client.post('/api/studio/dropins/read', json=body)
    assert previewed.status_code == 200, previewed.text
    assert client.get('/api/studio/cards?category=rpg').json()['cards'] == []
    imported = client.post('/api/studio/dropins/apply', json=body)
    assert imported.status_code == 201, imported.text
    assert client.get('/api/studio/cards?category=rpg').json()['cards'][0]['name'] == 'Imported Knight'
    assert client.get('/api/studio/jobs?active=1').json()['jobs'] == []
