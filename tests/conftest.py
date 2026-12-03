""""""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

sys.path.insert(0, str(Path(__file__).resolve().parent))

import os
import tempfile

import pytest

import engine

engine.configure(data_dir=Path(tempfile.mkdtemp(prefix="castmaker-tests-")),
                 packages_dir=Path(__file__).resolve().parent.parent / "packages")

@pytest.fixture(autouse=True)
def _test_clients_use_the_local_application_address(monkeypatch):
    """"""
    from fastapi.testclient import TestClient

    original = TestClient.__init__

    def initialize(self, *args, **kwargs):
        kwargs.setdefault("base_url", "http://127.0.0.1")
        return original(self, *args, **kwargs)

    monkeypatch.setattr(TestClient, "__init__", initialize)

@pytest.fixture(autouse=True, scope="session")
def _the_operators_env_file_never_reaches_a_test():
    """"""
    import os

    from installer import environment

    for name in _parse_env_file(environment.ENV_FILE):
        os.environ.pop(name, None)
    yield

def _parse_env_file(path) -> list[str]:
    """"""
    if not path.is_file():
        return []
    found = []
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name = line.partition("=")[0].strip()
        if name:
            found.append(name)
    return found

@pytest.fixture(autouse=True)
def _data_dir_is_never_the_operators(tmp_path_factory, monkeypatch):
    """"""

    home = tmp_path_factory.mktemp("castden-data")
    monkeypatch.setenv("FARM_DATA", str(home))

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path_factory.mktemp("xdg")))

    monkeypatch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
    from installer import runtime
    try:
        runtime.default_directory({}).mkdir(parents=True, exist_ok=True)
    except runtime.RuntimeLocationError:
        pass
    yield home
