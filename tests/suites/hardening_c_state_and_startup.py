""""""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from farm.runpod import managed_control, simulate
from server import routes
from server.app import create_app

@pytest.fixture
def bare_env(monkeypatch):
    monkeypatch.setattr("installer.environment.load", lambda: {})
    monkeypatch.setattr(managed_control, "rearm", lambda settings: 0)

class TestStateRouteIsGone:
    def test_get_api_state_answers_404(self, bare_env):
        with TestClient(create_app()) as client:
            answer = client.get("/api/state")
        assert answer.status_code == 404

    def test_post_state_apply_and_destroy_are_also_gone(self, bare_env):
        with TestClient(create_app()) as client:
            assert client.post("/api/state/apply", json={"fact": "x"}).status_code == 404
            assert client.post("/api/state/destroy", json={}).status_code == 404

    def test_no_route_object_carries_the_path(self, bare_env):
        app = create_app()
        paths = {getattr(route, "path", "") for route in app.routes}
        assert not any(path.startswith("/api/state") for path in paths)

    def test_the_module_underneath_still_works_standalone(self):
        """"""
        from server import state_routes

        assert hasattr(state_routes, "read_state")
        assert hasattr(state_routes, "router")

    def test_other_routers_are_unaffected(self, bare_env):
        with TestClient(create_app()) as client:
            answer = client.get("/api/health")
        assert answer.status_code == 200

class TestStartupRearm:
    def test_rearm_is_called_at_startup_with_real_settings(self, monkeypatch):
        calls = []
        monkeypatch.setattr("installer.environment.load",
                            lambda: {"FARM_DATA": "/tmp/hardening-c-fixture"})
        monkeypatch.setattr(managed_control, "rearm",
                            lambda settings: calls.append(dict(settings)) or 0)
        with TestClient(create_app()):
            pass
        assert len(calls) == 1
        assert calls[0]["FARM_DATA"] == "/tmp/hardening-c-fixture"

    def test_a_broken_rearm_never_stops_the_server_from_starting(
            self, monkeypatch):
        monkeypatch.setattr("installer.environment.load", lambda: {})

        def broken(_settings):
            raise RuntimeError("synthetic failure re-arming a watchdog")
        monkeypatch.setattr(managed_control, "rearm", broken)

        with TestClient(create_app()) as client:
            answer = client.get("/api/health")
        assert answer.status_code == 200

    def test_a_broken_import_of_the_module_itself_never_stops_startup(
            self, monkeypatch):
        """"""
        monkeypatch.setattr("installer.environment.load", lambda: {})
        import builtins
        real_import = builtins.__import__

        def guarded(name, *args, **kwargs):
            if name == "farm.runpod.managed_control":
                raise ImportError("synthetic import failure")
            return real_import(name, *args, **kwargs)
        monkeypatch.setattr(builtins, "__import__", guarded)

        with TestClient(create_app()) as client:
            answer = client.get("/api/health")
        assert answer.status_code == 200

class TestRehearsalStartupLog:
    def test_prints_the_exact_line_when_simulating(self, bare_env, monkeypatch,
                                                   capsys):
        monkeypatch.setattr(simulate, "enabled", lambda settings: True)
        with TestClient(create_app()):
            pass
        out = capsys.readouterr().out
        assert ("Castmaker is in rehearsal mode (CASTDEN_SIMULATE_PROVISION): "
               "nothing will be rented.") in out

    def test_says_nothing_when_not_rehearsing(self, bare_env, monkeypatch,
                                              capsys):
        monkeypatch.setattr(simulate, "enabled", lambda settings: False)
        with TestClient(create_app()):
            pass
        out = capsys.readouterr().out
        assert "rehearsal mode" not in out

class TestProofRenderValueError:
    def test_a_value_error_is_surfaced_verbatim(self, monkeypatch):
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "local"})

        def broken(settings, *, width, height, seed, timeout):
            raise ValueError(
                "The saved first frame changed. Preserve it before retrying.")
        monkeypatch.setattr("server.setup_proof.render", broken)

        result = routes.proof_render({}, request=None)
        assert result["ok"] is False
        assert result["error"] == (
            "The saved first frame changed. Preserve it before retrying.")

    def test_a_different_value_error_is_also_surfaced(self, monkeypatch):
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "rented"})

        def broken(settings, *, width, height, seed, timeout):
            raise ValueError("RPG setup requires exactly one final frame.")
        monkeypatch.setattr("server.setup_proof.render", broken)

        result = routes.proof_render({}, request=None)
        assert result["error"] == "RPG setup requires exactly one final frame."

    def test_an_engine_render_failure_is_surfaced_by_name(self, monkeypatch):
        from engine.rendering.config import RenderFailed
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "local"})

        def broken(settings, *, width, height, seed, timeout):
            raise RenderFailed("ComfyUI did not accept the workflow. Check the RPG models and nodes, then retry.")
        monkeypatch.setattr("server.setup_proof.render", broken)

        result = routes.proof_render({}, request=None)
        assert result["ok"] is False
        assert result["error"] == "ComfyUI did not accept the workflow. Check the RPG models and nodes, then retry."

    def test_an_unexpected_exception_keeps_the_generic_sentence(self, monkeypatch):
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "local"})

        def broken(settings, *, width, height, seed, timeout):
            raise RuntimeError("some internal detail nobody outside should see")
        monkeypatch.setattr("server.setup_proof.render", broken)

        result = routes.proof_render({}, request=None)
        assert result["ok"] is False
        assert "some internal detail" not in result["error"]
        assert "reconnect and retry" in result["error"]

    def test_a_successful_render_is_unaffected(self, monkeypatch):
        monkeypatch.setattr(routes.environment, "load",
                            lambda: {"SETUP_RENDERER_MODE": "local"})
        ok = {"ok": True, "media_path": "proof-rpg-abc.png", "gpu": "",
             "recipe": "portrait", "seconds": 1.0, "error": ""}
        monkeypatch.setattr("server.setup_proof.render",
                            lambda settings, **_kw: ok)
        result = routes.proof_render({}, request=None)
        assert result == ok

def test_the_pod_answer_has_one_shape_with_no_installer_run(monkeypatch):
    """"""
    from types import SimpleNamespace
    from farm.runpod import fleet, managed_control
    monkeypatch.setattr(routes.environment, "load", lambda: {})
    monkeypatch.setattr(managed_control, "state", lambda settings: None)
    monkeypatch.setattr(fleet, "state", lambda settings: SimpleNamespace(
        asked=True, pod_id="", status="", gpu="", hourly=0.0, address="", anomaly=""))
    monkeypatch.setattr(fleet, "watching", lambda: False)
    answer = routes.read_pod()
    for key in ("stopping", "released", "released_said", "released_pod_id", "keep_alive",
                "idle_release_at", "deadline_at", "volume", "foreign"):
        assert key in answer
    assert answer["volume"] is None and answer["foreign"] == [] and answer["released"] is False
