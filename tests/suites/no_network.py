""""""
from __future__ import annotations

import socket

import pytest

from farm.runpod import fake
from farm.state import facts, observe, plan
from farm.state.facts import Verdict

HOST = "testbox"
SETTINGS = {
    "RUNPOD_API_KEY": "rpa_" + "x" * 20,
    "CIVITAI_TOKEN": "y" * 32,

    "COMFY_TOKEN": "NotARealToken_" + "A" * 18,
}

@pytest.fixture
def no_sockets(monkeypatch):
    """"""
    tried: list[str] = []

    def watch(name):
        def refuse(*args, **kwargs):
            tried.append(name)
            raise AssertionError(
                "a socket was opened during a test driven by the fake "
                "provider")
        return refuse

    monkeypatch.setattr(socket, "socket", watch("socket"))
    monkeypatch.setattr(socket, "create_connection", watch("create_connection"))
    monkeypatch.setattr(socket, "getaddrinfo", watch("getaddrinfo"))
    yield tried
    assert tried == [], (
        f"{len(tried)} socket attempt(s) ({', '.join(sorted(set(tried)))}) "
        f"during a test driven by the fake provider. Every fake pod id "
        f"resolves at the provider's wildcard proxy, so each one is a real "
        f"request to a third party -- and the renderer tier attaches the "
        f"operator's COMFY_TOKEN to exactly these calls.")

def test_the_wildcard_is_real_and_this_suite_is_not_theatre():
    """"""
    made = fake.with_machine(HOST)
    ids = {str(one.get("id") or "") for one in made.machines_}
    assert ids, "the fake stopped inventing pod ids"
    from farm.state import names

    for one in ids:
        derived = names.address_of(one)
        assert derived.endswith("-8188.proxy.runpod.net"), (
            "the address a fake pod id derives to is a real hostname at a "
            "wildcard proxy, which is the whole reason for this file")

class TestASweepOpensNoSocket:
    def test_a_shallow_sweep_touches_nothing(self, no_sockets):
        seen = observe.sweep(dict(SETTINGS), provider=fake.with_machine(HOST),
                             host=HOST, deep=False)
        assert seen.verdict("M1") is Verdict.TRUE, (
            "the fixture is not running, so this test proved nothing")

    def test_a_deep_sweep_touches_nothing(self, no_sockets):
        """"""
        seen = observe.sweep(dict(SETTINGS), provider=fake.with_machine(HOST),
                             host=HOST, deep=True)

        for one in facts.ALL:
            assert seen.verdict(one.id) in (
                Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN)

    def test_the_unreachable_tiers_say_unknown_and_not_false(self, no_sockets):
        """"""
        seen = observe.sweep(dict(SETTINGS), provider=fake.with_machine(HOST),
                             host=HOST, deep=True)
        for one in ("D3", "D4", "D5", "D6", "M5", "M6", "M7",
                    "R1", "R2", "R3", "R4", "R5", "R6", "R7"):
            assert seen.verdict(one) is not Verdict.FALSE, (
                f"{one} was answered FALSE by a tier that could not open a "
                f"socket: {seen.evidence(one)!r}")

    def test_planning_from_it_touches_nothing(self, no_sockets):
        seen = observe.sweep(dict(SETTINGS), provider=fake.with_machine(HOST),
                             host=HOST, deep=True)
        todo = plan.from_observation(seen)
        assert todo.text()

    def test_no_credential_reaches_any_evidence(self, no_sockets):
        """"""
        seen = observe.sweep(dict(SETTINGS), provider=fake.with_machine(HOST),
                             host=HOST, deep=True)
        blob = repr(seen.said) + repr(seen.verdicts)
        for named, value in SETTINGS.items():
            assert value not in blob, (
                f"{named}'s value appears in what a screen would print")

class TestNothingQuotesACredentialOnTHELIVEPATH:
    """"""

    TOKEN = "NotARealToken_" + "A" * 18

    def _live(self):
        from farm.state import observe as watch

        seen = watch.Observation(host=HOST)
        seen.pod_id, seen.pod_name = "abc", "castden-render-testbox"
        seen.live = True
        return seen

    def test_a_shell_that_echoes_the_token_is_hidden(self):
        """"""
        from farm.state import machine

        class Echoing:
            def run(self, script, timeout=0):
                import re

                found = re.search(r"castden-ran (\S+)", script)
                nonce = found.group(1) if found else "x"
                said = (f"castden-ran {nonce} Bearer "
                        f"{TestNothingQuotesACredentialOnTHELIVEPATH.TOKEN} "
                        + "pad " * 900)

                class Ran:
                    code, out, told = 0, said, said

                Ran.said = said
                return Ran()

        seen = self._live()
        machine.read(seen, {"COMFY_TOKEN": self.TOKEN}, shell=Echoing())
        said = seen.evidence("M5")
        assert self.TOKEN not in said, "the token reached the install screen"
        assert len(said) < 400, (
            f"the machine's output was quoted at {len(said)} characters; every "
            f"other quote in the tier is bounded and this one was not")

    def test_an_agent_that_reflects_the_request_line_is_hidden(self):
        """"""
        from farm.state import lease, machine

        def reflecting(address, token):
            return lease.Held(
                answered=False,
                said=f"the machine's agent did not answer: HTTP/1.1 200 "
                     f"Authorization: Bearer {token}")

        class Quiet:
            def run(self, script, timeout=0):
                class Ran:
                    code, out, said, told = 0, "", "", ""
                return Ran()

        seen = self._live()
        machine.read(seen, {"COMFY_TOKEN": self.TOKEN}, shell=Quiet(),
                     agent=reflecting)
        for one in ("M6", "M7"):
            assert self.TOKEN not in seen.evidence(one), (
                f"the token reached {one}'s evidence, which the install screen "
                f"prints and the ledger keeps")

class TestTheProviderIsTheOnlyWayOut:
    def test_a_sweep_with_no_provider_and_no_key_asks_nothing(self, no_sockets):
        """"""
        seen = observe.sweep({"CIVITAI_TOKEN": "y" * 32}, host=HOST, deep=True)
        assert seen.verdict("A1") is Verdict.FALSE
        assert seen.verdict("M1") is Verdict.UNKNOWN

    def test_a_provider_that_raises_anything_is_survived(self, no_sockets):
        """"""
        class Hostile:
            def volumes(self): raise AttributeError("no such attribute")
            def machines(self): raise TypeError("wrong shape entirely")
            def balance(self): raise ValueError("not a number")
            def ssh_keys(self): raise KeyError("missing")

        seen = observe.sweep(dict(SETTINGS), provider=Hostile(),  # type: ignore[arg-type]
                             host=HOST, deep=True)
        assert seen.verdict("M1") is Verdict.UNKNOWN
        assert seen.verdict("D1") is Verdict.UNKNOWN
        assert seen.asked_provider is False
