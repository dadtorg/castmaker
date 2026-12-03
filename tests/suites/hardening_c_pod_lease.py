""""""
from __future__ import annotations

import pytest

from farm.runpod import managed_control
from server import routes

@pytest.fixture(autouse=True)
def _renting_is_automated(monkeypatch):
    monkeypatch.setattr(routes.ladder, "renting_automated", lambda: True)

@pytest.fixture
def settings(monkeypatch):
    held = {"RUNPOD_API_KEY": "rpa_" + "x" * 20, "COMFY_URL": "",
           "COMFY_TOKEN": ""}
    monkeypatch.setattr(routes.environment, "load", lambda: dict(held))
    return held

class TestReadPodClearsOnlyOnAConfirmedRelease:
    def test_clears_the_address_when_released_address_is_true(
            self, settings, monkeypatch):
        settings["COMFY_URL"] = "https://gone-pod-8188.proxy.runpod.net"
        settings["COMFY_TOKEN"] = "old-token"
        state = {"asked": True, "released": True, "released_pod_id": "gone-pod",
                "released_said": "The rented machine was released."}
        monkeypatch.setattr(managed_control, "state", lambda _s: state)
        monkeypatch.setattr(managed_control, "released_address",
                            lambda s, st: True)
        written = {}
        monkeypatch.setattr(routes, "_write_env", lambda changes: written.update(changes) or [])

        result = routes.read_pod()

        assert result is state
        assert written == {"COMFY_URL": "", "COMFY_TOKEN": ""}

    def test_leaves_the_address_alone_when_released_address_is_false(
            self, settings, monkeypatch):
        settings["COMFY_URL"] = "https://live-pod-8188.proxy.runpod.net"
        state = {"asked": True, "released": False}
        monkeypatch.setattr(managed_control, "state", lambda _s: state)
        monkeypatch.setattr(managed_control, "released_address",
                            lambda s, st: False)

        def forbidden(_changes):
            raise AssertionError("the address was cleared although "
                                 "released_address said no")
        monkeypatch.setattr(routes, "_write_env", forbidden)

        result = routes.read_pod()
        assert result is state

    def test_released_address_is_asked_with_the_same_state_object(
            self, settings, monkeypatch):
        """"""
        state = {"asked": True, "released": True, "released_pod_id": "x"}
        seen = {}

        def spy(passed_settings, passed_state):
            seen["state"] = passed_state
            return passed_state is state
        monkeypatch.setattr(managed_control, "state", lambda _s: state)
        monkeypatch.setattr(managed_control, "released_address", spy)
        monkeypatch.setattr(routes, "_write_env", lambda changes: [])

        routes.read_pod()
        assert seen["state"] is state

class TestLeasePodRoute:
    def test_a_successful_renewal_answers_200(self, settings, monkeypatch):
        monkeypatch.setattr(managed_control, "renew_lease",
                            lambda _s: {"renewed": True, "idle_release_at": 111.0,
                                       "deadline_at": 222.0})
        result = routes.lease_pod()
        assert result == {"renewed": True, "idle_release_at": 111.0,
                          "deadline_at": 222.0}

    @pytest.mark.parametrize("current", [False, True])
    def test_a_renewal_asks_a_stale_renderer_check_again(self, settings, monkeypatch, current):
        import threading
        from server import readiness

        checked = threading.Event()
        asked = []

        class Service:
            def machine_seen(self):
                return {"current": current}

            def check(self, component):
                asked.append(component)
                checked.set()

        monkeypatch.setattr(readiness, "get_service", lambda: Service())
        monkeypatch.setattr(managed_control, "renew_lease",
                            lambda _s: {"renewed": True, "idle_release_at": None, "deadline_at": None})
        assert routes.lease_pod()["renewed"] is True
        assert checked.wait(timeout=2) is not current
        assert asked == ([] if current else ["renderer"])

    def test_a_lease_error_becomes_a_409_conflict(self, settings, monkeypatch):
        def refuse(_settings):
            raise managed_control.LeaseError("No rented renderer is "
                                             "currently running to keep alive.")
        monkeypatch.setattr(managed_control, "renew_lease", refuse)

        with pytest.raises(routes.ApiError) as caught:
            routes.lease_pod()
        assert caught.value.code == "conflict"
        assert caught.value.status == 409
        assert "currently running" in caught.value.message

    def test_takes_no_confirm_word_and_no_body(self, settings, monkeypatch):
        """"""
        import inspect

        signature = inspect.signature(routes.lease_pod)
        assert list(signature.parameters) == []

    def test_never_makes_a_real_http_request(self, settings, monkeypatch):
        """"""
        import httpx

        def forbidden_transport(request):
            raise AssertionError("the lease route made an HTTP request "
                                 "of its own")

        def fake(_settings):

            with httpx.Client(transport=httpx.MockTransport(forbidden_transport)):
                pass
            return {"renewed": True, "idle_release_at": None, "deadline_at": None}
        monkeypatch.setattr(managed_control, "renew_lease", fake)
        result = routes.lease_pod()
        assert result["renewed"] is True
