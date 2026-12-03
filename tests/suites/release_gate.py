""""""
import json
import pytest
from installer.managed.orchestrator import InstallationError, release_images
from installer.local_comfy import contracts

def release(tmp_path, **extra):
    value = {'schema': 1, 'version': 'fixture', 'status': 'candidate',
             'download': 'castden/comfyui@sha256:' + 'a' * 64,
             'renderer': 'castden/comfyui@sha256:' + 'b' * 64, **extra}
    path = tmp_path / 'release.json'
    path.write_text(json.dumps(value))
    return path

def test_candidate_is_refused_by_default_but_explicitly_testable(tmp_path):
    path = release(tmp_path)
    with pytest.raises(InstallationError, match='qualification'):
        release_images(path)
    assert release_images(path, allow_candidate=True)['version'] == 'fixture'

def test_qualified_release_must_match_current_workflow_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(contracts, 'build_lock', lambda package: {'digest': 'current'})
    with pytest.raises(InstallationError, match='changed'):
        release_images(release(tmp_path, status='qualified', requirements_digest='previous'))
    assert release_images(release(tmp_path, status='qualified', requirements_digest='current'))['version'] == 'fixture'

def test_candidate_flag_does_not_allow_mutable_images(tmp_path):
    with pytest.raises(InstallationError, match='immutable'):
        release_images(release(tmp_path, renderer='castden/comfyui:latest'), allow_candidate=True)

def test_the_shipped_release_verifies_against_the_shipped_pack():
    """"""
    import json
    from installer.managed.orchestrator import ROOT
    shipped = json.loads((ROOT / "infra/runpod/release.json").read_text())
    if shipped.get("status") != "qualified":
        return
    assert release_images()["version"] == shipped["version"]
