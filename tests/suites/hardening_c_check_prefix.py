""""""
from __future__ import annotations

from unittest.mock import Mock

import pytest

from farm.runpod import managed_preflight, preflight
from server import routes

class TestRunpodCheckLeadsWithRelease:
    def test_release_is_first_and_carries_the_prefix(self, monkeypatch):
        monkeypatch.setattr(routes.ladder, "preflight_available", lambda: True)
        monkeypatch.setattr(
            preflight, "release_row",
            lambda: preflight.Row("release", "Renderer release", preflight.PASS,
                                  "Rented renderer release 1 is qualified."))
        monkeypatch.setattr(routes.environment, "load", lambda: {})

        result = routes.read_check("runpod")

        assert result["rows"][0]["id"] == "renderer.release"
        assert result["rows"][0]["severity"] == "ok"

class TestDiskCheckCarriesForeignRow:
    def test_a_foreign_disk_is_named_with_the_prefix(self, monkeypatch):
        monkeypatch.setattr(routes.ladder, "preflight_available", lambda: True)
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "rented"})

        store, provider = Mock(), Mock()
        store.read_settings.return_value = {}
        provider.volume.return_value = {"id": "v", "size": 50}
        plan = {"download": {"type": "cpu", "hourly": 0.05},
               "volume_size_gb": 50, "volume_monthly_usd": 3.5, "max_total": 8,
               "foreign": [{"kind": "volume", "id": "foreign-vol",
                           "name": "castden-old", "monthly_usd": 3.5}]}
        monkeypatch.setattr(managed_preflight, "_plan",
                            lambda settings: (store, provider, plan))
        monkeypatch.setattr(managed_preflight, "_models_recorded",
                            lambda *a: True)

        result = routes.read_check("disk")

        ids = {row["id"] for row in result["rows"]}
        assert "renderer.disk.foreign" in ids
        row = next(r for r in result["rows"] if r["id"] == "renderer.disk.foreign")
        assert row["severity"] == "warn"
        assert "castden-old" not in row["value"] or "foreign-vol" in row["value"]

    def test_no_foreign_row_when_nothing_is_foreign(self, monkeypatch):
        monkeypatch.setattr(routes.ladder, "preflight_available", lambda: True)
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "rented"})

        store, provider = Mock(), Mock()
        store.read_settings.return_value = {}
        provider.volume.return_value = {"id": "v", "size": 50}
        plan = {"download": {"type": "cpu", "hourly": 0.05},
               "volume_size_gb": 50, "volume_monthly_usd": 3.5, "max_total": 8,
               "foreign": []}
        monkeypatch.setattr(managed_preflight, "_plan",
                            lambda settings: (store, provider, plan))
        monkeypatch.setattr(managed_preflight, "_models_recorded",
                            lambda *a: True)

        result = routes.read_check("disk")
        ids = {row["id"] for row in result["rows"]}
        assert "renderer.disk.foreign" not in ids
