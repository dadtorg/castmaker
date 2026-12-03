""""""
from __future__ import annotations

import socket
from dataclasses import dataclass, field
from typing import Any

import pytest

from farm.runpod import fake
from farm.state import observe, renderer
from farm.state.facts import Verdict

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

HOST = "testbox"

PASSWORD = "NotARealToken_" + "A" * 18

TWO_LINE = "hunter2-real-comfy-password" + "\n" + "X"

SETTINGS = {
    "RUNPOD_API_KEY": "rpa_" + "x" * 20,
    "CIVITAI_TOKEN": "y" * 32,
    "COMFY_TOKEN": PASSWORD,
}

R_FACTS = ("R1", "R2", "R3", "R4", "R5", "R6", "R7")

class Reached(AssertionError):
    """"""

@pytest.fixture
def sockets(monkeypatch):
    """"""
    tried: list[str] = []

    def refuse(*args: Any, **kwargs: Any):
        tried.append(repr(args)[:80])
        raise Reached("a socket was opened during a test driven by the fake "
                      "provider")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    yield tried

class Refused(Exception):
    """"""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status

@dataclass
class Held:
    """"""

    answered: bool = True
    said: str = ""
    restarts: Any = 0
    degraded: Any = ()

@dataclass
class Wire:
    """"""

    answers: dict[str, Any] = field(default_factory=dict)
    agent_answer: Any = field(default_factory=Held)
    asked: list[tuple[str, str, str]] = field(default_factory=list)
    paused: list[float] = field(default_factory=list)

    def ask(self, address: str, path: str, *, token: str = "",
            timeout: float = 30.0) -> dict[str, Any]:
        self.asked.append((address, path, token))
        held = self.answers.get(path, {})
        if isinstance(held, Exception):
            raise held
        if callable(held):
            return held(len([one for one in self.asked if one[1] == path]))
        return held

    def agent(self, address: str, token: str) -> Any:
        self.asked.append((address, "/agent/status", token))
        if isinstance(self.agent_answer, Exception):
            raise self.agent_answer
        return self.agent_answer

    def pause(self, seconds: float) -> None:
        self.paused.append(seconds)

    def transport(self) -> renderer.Transport:
        return renderer.Transport(ask=self.ask, agent=self.agent,
                                  pause=self.pause)

def seen_for(**knobs: Any):
    """"""
    return observe.sweep(dict(SETTINGS), provider=fake.with_machine(HOST),
                         host=HOST, deep=False, **knobs)

def evidence(seen) -> str:
    """"""
    return repr(seen.said) + repr(seen.verdicts)

def node_table() -> dict[str, Any]:
    """"""
    return {"KSampler": {"input": {"required": {"sampler_name": [["euler"]]}}}}

class TestZeroSockets:
    def test_the_deliverable_a_full_run_against_the_fake_opens_none(
            self, sockets):
        """"""
        seen = seen_for()
        assert seen.pod_id == "fake0001", "the fixture stopped inventing ids"

        wire = Wire(answers={
            "/object_info": node_table(),
            "/system_stats": Refused(401, "The renderer answered 401."),
            "/queue": {"queue_running": [], "queue_pending": []},
        })
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())

        assert sockets == [], (
            "the renderer tier opened a socket while running against a pod id "
            "that never existed")
        assert wire.asked, "the transport was never used, so this proved nothing"
        assert seen.verdict("R1") is TRUE
        assert seen.verdict("R6") is TRUE

    def test_with_no_transport_it_asks_nothing_and_claims_nothing(
            self, sockets):
        """"""
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS))

        assert sockets == []
        for one in R_FACTS:
            assert seen.verdict(one) is UNKNOWN, (
                f"{one} was answered by a tier that asked nothing")
            assert seen.evidence(one), f"{one} is UNKNOWN with no reason"
            assert "transport" in seen.evidence(one)

    def test_with_no_transport_no_credential_is_even_read(self, sockets,
                                                          monkeypatch):
        """"""
        from farm.state import receipts

        def refuse(volume_id: str) -> str:
            raise AssertionError("the cached password was read by a tier that "
                                 "had nothing to send it to")

        monkeypatch.setattr(receipts, "recall_token", refuse)
        seen = seen_for()
        renderer.read(seen, {"RUNPOD_API_KEY": SETTINGS["RUNPOD_API_KEY"]})
        assert seen.verdict("R1") is UNKNOWN

    def test_network_is_the_only_way_out_and_it_is_named(self):
        """"""
        made = renderer.network()
        assert made.ask is renderer._ask_over_http
        assert made.agent is renderer._agent_over_http

    def test_it_never_raises_however_hostile_the_transport(self, sockets):
        class Hostile:
            def ask(self, *a: Any, **k: Any): raise TypeError("wrong shape")
            def agent(self, *a: Any): raise AttributeError("no such thing")
            def pause(self, *a: Any): raise KeyboardInterrupt  # noqa: F841

        wire = Hostile()
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS),
                      transport=renderer.Transport(ask=wire.ask,
                                                   agent=wire.agent))
        for one in R_FACTS:
            assert seen.verdict(one) is not TRUE
            assert seen.evidence(one), f"{one} carries no reason"
        assert sockets == []

class TestTheCredentialNeverPrints:
    def test_a_password_echoed_back_verbatim_is_scrubbed(self, sockets):
        """"""
        leak = f"The renderer could not be reached: bad header 'Bearer {PASSWORD}'"
        wire = Wire(answers={
            "/object_info": Refused(0, leak),
            "/system_stats": Refused(0, leak),
            "/queue": Refused(0, leak),
        }, agent_answer=Held(answered=False, said=leak))

        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())

        assert PASSWORD not in evidence(seen), (
            "the renderer password is in what the install screen prints")
        assert sockets == []

    def test_a_password_echoed_back_ESCAPED_is_scrubbed(self, sockets):
        """"""
        two_line = TWO_LINE
        leak = "Illegal header value %r" % (f"Bearer {two_line}".encode(),)
        assert two_line not in leak, (
            "the premise is wrong: this test is not exercising the escape")
        assert "hunter2-real-comfy-password" in leak

        settings = dict(SETTINGS, COMFY_TOKEN=two_line)
        wire = Wire(answers={
            "/object_info": Refused(0, leak),
            "/system_stats": Refused(0, leak),
            "/queue": Refused(0, leak),
        }, agent_answer=Held(answered=False, said=leak))

        seen = seen_for()
        renderer.read(seen, settings, transport=wire.transport())

        blob = evidence(seen)
        assert "hunter2-real-comfy-password" not in blob, (
            "the escaped form of the password reached the screen")
        assert two_line not in blob
        assert sockets == []

    def test_a_password_that_cannot_be_a_header_is_never_sent(self, sockets):
        """"""
        settings = dict(SETTINGS, COMFY_TOKEN=TWO_LINE)
        wire = Wire(answers={"/system_stats": Refused(401, "401")})

        seen = seen_for()
        renderer.read(seen, settings, transport=wire.transport())

        sent = [one for one in wire.asked if one[2]]
        assert sent == [], f"a password that cannot be a header was sent: {sent}"
        assert seen.verdict("R1") is UNKNOWN
        assert "HTTP header" in seen.evidence("R1")
        assert "hunter2" not in evidence(seen)
        assert sockets == []

    def test_a_password_from_outside_plain_ascii_is_never_sent(self, sockets):
        """"""
        smart = "hunter2" + chr(0x2019) + "password"
        settings = dict(SETTINGS, COMFY_TOKEN=smart)
        wire = Wire(answers={"/system_stats": Refused(401, "401")})

        seen = seen_for()
        renderer.read(seen, settings, transport=wire.transport())

        assert [one for one in wire.asked if one[2]] == []
        assert seen.verdict("R1") is UNKNOWN
        assert "hunter2" not in evidence(seen)
        assert sockets == []

    def test_the_agents_own_sentence_is_scrubbed_too(self, sockets):
        """"""
        leak = "the machine's agent did not answer: Invalid header value %r" % (
            f"Bearer {PASSWORD}".encode(),)
        wire = Wire(answers={"/object_info": node_table(),
                             "/system_stats": Refused(401, "401"),
                             "/queue": {"queue_running": [],
                                        "queue_pending": []}},
                    agent_answer=Held(answered=False, said=leak))

        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())

        assert seen.verdict("R7") is UNKNOWN
        assert PASSWORD not in evidence(seen)
        assert sockets == []

    @pytest.mark.parametrize("shape", [
        "curl: header %r rejected",                 
        "the proxy logged X-Auth=%s",               
        "Illegal header value %s",                  
    ])
    def test_every_shape_a_third_party_can_echo_it_in(self, shape):
        """"""
        two_line = TWO_LINE
        for held in (two_line, two_line.encode(), f"Bearer {two_line}".encode()):
            text = shape % (held,)
            cleaned = renderer._safe(text, two_line)
            assert "hunter2" not in cleaned, (text, cleaned)
            assert "comfy-password" not in cleaned, (text, cleaned)

    def test_ordinary_prose_is_left_alone(self):
        said = "the renderer at http://127.0.0.1:8188 answered 401"
        assert renderer._safe(said, PASSWORD) == said

    def test_the_length_is_reported_and_the_value_is_not(self, sockets):
        wire = Wire(answers={"/object_info": node_table(),
                             "/system_stats": Refused(401, "401"),
                             "/queue": {"queue_running": [],
                                        "queue_pending": []}})
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        assert f"{len(PASSWORD)} characters" in seen.evidence("R1")
        assert PASSWORD not in evidence(seen)

class TestR2:
    def _run(self, anonymous: Any, node: Any = None, **kw: Any):
        wire = Wire(answers={
            "/object_info": node_table() if node is None else node,
            "/system_stats": anonymous,
            "/queue": {"queue_running": [], "queue_pending": []},
        })
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        return seen

    def test_a_refusal_after_the_renderer_answered_us_is_a_pass(self, sockets):
        seen = self._run(Refused(401, "The renderer answered 401."))
        assert seen.verdict("R1") is TRUE
        assert seen.verdict("R2") is TRUE
        assert sockets == []

    def test_a_refusal_from_an_unidentified_edge_claims_nothing(self, sockets):
        """"""
        seen = self._run(Refused(401, "401"),
                         node=Refused(0, "could not be reached"))
        assert seen.verdict("R1") is UNKNOWN
        assert seen.verdict("R2") is UNKNOWN, (
            "a 401 from an unidentified edge was recorded as proof that a "
            "renderer refuses strangers")
        assert "has ended" in seen.evidence("R2")
        assert sockets == []

    def test_a_redirect_to_a_login_page_is_not_an_open_renderer(self, sockets):
        """"""
        seen = self._run(Refused(302, "Something is answering and it is not a "
                                      "renderer."))
        assert seen.verdict("R2") is UNKNOWN
        assert "billing by the hour" not in seen.evidence("R2")
        assert sockets == []

    def test_an_unreachable_address_is_unmeasured_and_never_a_pass(
            self, sockets):
        seen = self._run(Refused(0, "could not be reached"))
        assert seen.verdict("R2") is UNKNOWN
        assert sockets == []

    def test_only_a_decoded_answer_makes_it_open(self, sockets):
        seen = self._run({"system": {"comfyui_version": "0.3.0"}})
        assert seen.verdict("R2") is FALSE
        assert "billing by the hour" in seen.evidence("R2")
        assert sockets == []

    def test_the_anonymous_probe_does_not_ask_for_the_node_table(self,
                                                                 sockets):
        """"""
        wire = Wire(answers={"/object_info": node_table(),
                             "/system_stats": Refused(401, "401"),
                             "/queue": {"queue_running": [],
                                        "queue_pending": []}})
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        anonymous = [one for one in wire.asked if one[2] == ""]
        assert anonymous, "the anonymous probe was never made"
        assert all(one[1] == "/system_stats" for one in anonymous), anonymous

class TestAnEmptyBody:
    def test_an_empty_object_is_not_a_node_table(self, sockets):
        """"""
        wire = Wire(answers={"/object_info": {},
                             "/system_stats": Refused(401, "401"),
                             "/queue": {"queue_running": [],
                                        "queue_pending": []}})
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())

        assert seen.verdict("R1") is UNKNOWN, seen.evidence("R1")
        for one in ("R3", "R4", "R5"):
            assert seen.verdict(one) is UNKNOWN, (
                f"{one} was answered against a node table that does not exist: "
                f"{seen.evidence(one)!r}")
        assert sockets == []

    def test_and_r2_does_not_read_it_as_an_open_renderer_either(self, sockets):
        wire = Wire(answers={"/object_info": {}, "/system_stats": {},
                             "/queue": {}})
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        assert seen.verdict("R2") is UNKNOWN
        assert sockets == []

class TestAStaleCachedPassword:
    def _with_cache(self, monkeypatch, cached: str) -> list[str]:
        from farm.state import receipts

        forgotten: list[str] = []
        monkeypatch.setattr(receipts, "recall_token", lambda vol: cached)
        monkeypatch.setattr(receipts, "forget_token",
                            lambda vol: forgotten.append(vol))
        return forgotten

    def test_a_refused_cache_is_forgotten_and_nothing_is_claimed(
            self, sockets, monkeypatch):
        """"""
        forgotten = self._with_cache(monkeypatch, "an-old-password")
        settings = {k: v for k, v in SETTINGS.items() if k != "COMFY_TOKEN"}
        wire = Wire(answers={"/object_info": Refused(401, "401"),
                             "/system_stats": Refused(401, "401")})

        seen = seen_for()
        assert seen.volume_id, "the fixture stopped attaching a disk"
        renderer.read(seen, settings, transport=wire.transport())

        assert seen.verdict("R1") is UNKNOWN, (
            "a stale cache was reported as a renderer that refuses us")
        assert forgotten == [seen.volume_id], (
            "the refused cache was believed rather than dropped")
        assert "an-old-password" not in evidence(seen)
        assert sockets == []

    def test_a_typed_password_that_is_refused_is_a_finding(self, sockets,
                                                           monkeypatch):
        """"""
        forgotten = self._with_cache(monkeypatch, "an-old-password")
        wire = Wire(answers={"/object_info": Refused(401, "401"),
                             "/system_stats": Refused(401, "401")})

        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())

        assert seen.verdict("R1") is FALSE
        assert forgotten == []
        assert sockets == []

class TestR7KeepsWhatItLearned:
    def _run(self, agent_answer: Any):
        wire = Wire(answers={"/object_info": node_table(),
                             "/system_stats": Refused(401, "401"),
                             "/queue": {"queue_running": [],
                                        "queue_pending": []}},
                    agent_answer=agent_answer)
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        return seen

    def test_degraded_files_survive_an_unjoinable_list(self, sockets):
        """"""
        seen = self._run(Held(degraded=[1, 2, 3]))
        assert seen.verdict("R7") is FALSE, (
            "a degraded-file finding was lost to a formatting error")
        assert sockets == []

    def test_degraded_survives_a_list_that_cannot_even_be_walked(self,
                                                                 sockets):
        class Awkward:
            def __bool__(self) -> bool: return True
            def __iter__(self): raise TypeError("not iterable after all")

        seen = self._run(Held(degraded=Awkward()))
        assert seen.verdict("R7") is FALSE
        assert "could not read" in seen.evidence("R7")
        assert sockets == []

    def test_a_restart_count_that_will_not_convert_still_reports(self,
                                                                 sockets):
        seen = self._run(Held(restarts=object()))
        assert seen.verdict("R7") is FALSE
        assert sockets == []

    def test_an_agent_that_raises_is_unknown_and_not_a_pass(self, sockets):
        seen = self._run(ValueError("could not shape the answer"))
        assert seen.verdict("R7") is UNKNOWN
        assert seen.evidence("R7")
        assert sockets == []

    def test_a_healthy_agent_passes(self, sockets):
        seen = self._run(Held())
        assert seen.verdict("R7") is TRUE
        assert sockets == []

    def test_the_agent_is_asked_even_when_the_renderer_is_unreachable(
            self, sockets):
        """"""
        wire = Wire(answers={"/object_info": Refused(0, "unreachable"),
                             "/system_stats": Refused(0, "unreachable")},
                    agent_answer=Held(restarts=9))
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        assert seen.verdict("R7") is FALSE
        assert "9 time(s)" in seen.evidence("R7")
        assert sockets == []

    def test_the_queue_is_not_asked_twice_after_nothing_was_reached(
            self, sockets):
        """"""
        wire = Wire(answers={"/object_info": Refused(0, "unreachable"),
                             "/system_stats": Refused(0, "unreachable")})
        seen = seen_for()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        assert [one for one in wire.asked if one[1] == "/queue"] == []
        assert seen.verdict("R6") is UNKNOWN
        assert sockets == []

def offer_hiding(hidden: set[str]) -> dict[str, Any]:
    """"""
    from farm import comfy_setup, recipes

    doc: dict[str, Any] = {}
    for want in comfy_setup.wants(recipes.load()):
        entry = doc.setdefault(want.node, {"input": {"required": {}}})
        if not want.field:
            continue
        held = entry["input"]["required"].setdefault(want.field, [[], {}])
        if want.value not in hidden and want.value not in held[0]:
            held[0].append(want.value)
    return doc

GATED = {"DarkestDnDKrea2Raw.safetensors"}

class TestAFileWaitingOnATokenIsNotAFault:
    def _run(self, settings: dict[str, str]):
        wire = Wire(answers={"/object_info": offer_hiding(GATED),
                             "/system_stats": Refused(401, "401"),
                             "/queue": {"queue_running": [],
                                        "queue_pending": []}})
        seen = seen_for()
        renderer.read(seen, settings, transport=wire.transport())
        return seen

    def test_a_healthy_renderer_is_not_red_over_an_unset_download_token(
            self, sockets):
        """"""
        settings = {k: v for k, v in SETTINGS.items() if k != "CIVITAI_TOKEN"}
        seen = self._run(settings)

        assert seen.verdict("R3") is TRUE, seen.evidence("R3")
        assert seen.verdict("R4") is TRUE, seen.evidence("R4")
        assert "A5" in seen.evidence("R3")
        assert sockets == []

    def test_the_same_gap_with_the_token_set_is_a_finding(self, sockets):
        """"""
        seen = self._run(dict(SETTINGS))
        assert seen.verdict("R3") is FALSE, seen.evidence("R3")
        assert sockets == []

    def test_a_recipe_this_build_cannot_build_is_not_charged_to_the_renderer(
            self):
        """"""
        found = Survey(url="http://x", built=("a",), wants=("w",),
                       unbuildable=(("b", "its engine is not one we render"),))
        seen = observe.Observation()
        renderer._r3(seen, found, (), ())
        assert seen.verdict("R3") is TRUE
        assert "did not build on this computer" in seen.evidence("R3")

    def test_nothing_renderable_and_nothing_but_waiting_is_unknown(self):
        """"""
        found = Survey(url="http://x", built=("a", "b"), wants=("w",),
                       renderable=())
        seen = observe.Observation()
        renderer._r4(seen, found, ("gap",), ())
        renderer._r5(seen, Bank(("a", "b")), found, ("gap",), ())
        assert seen.verdict("R4") is UNKNOWN, seen.evidence("R4")
        assert seen.verdict("R5") is UNKNOWN, seen.evidence("R5")

    def test_nothing_renderable_with_a_real_gap_is_false(self):
        found = Survey(url="http://x", built=("a", "b"), wants=("w",),
                       renderable=())
        seen = observe.Observation()
        renderer._r4(seen, found, (), (Gap("this renderer has no KSampler"),))
        assert seen.verdict("R4") is FALSE

@dataclass
class Gap:
    """"""

    summary: str
    want: Any = None

    def __post_init__(self) -> None:
        if self.want is None:
            object.__setattr__(self, "want", _Want())

@dataclass
class _Want:
    kind: str = "node"

@dataclass
class Bank:
    recipes: tuple[str, ...] = ()

@dataclass
class Survey:
    """"""

    url: str = ""
    built: tuple[str, ...] = ()
    wants: tuple[Any, ...] = ()
    renderable: tuple[str, ...] = ()
    blocking: tuple[Any, ...] = ()
    unmeasured: tuple[Any, ...] = ()
    unbuildable: tuple[tuple[str, str], ...] = ()

class TestEveryUnknownSaysWhy:
    def test_a_pod_with_an_unusable_id_still_explains_itself(self, sockets):
        seen = observe.Observation()
        seen.pod_id = "   "
        wire = Wire()
        renderer.read(seen, dict(SETTINGS), transport=wire.transport())
        for one in R_FACTS:
            assert seen.verdict(one) is UNKNOWN
            assert seen.evidence(one), f"{one} is UNKNOWN carrying no sentence"
        assert wire.asked == []
        assert sockets == []

    def test_a_stored_address_naming_a_pod_is_refused_by_name(self, sockets):
        seen = observe.Observation()
        settings = dict(SETTINGS,
                        COMFY_URL="https://abc123-8188.proxy.runpod.net")
        wire = Wire()
        renderer.read(seen, settings, transport=wire.transport())
        assert wire.asked == [], "a stored pod address was asked anyway"
        assert "abc123" in seen.evidence("R1")
        assert sockets == []

    def test_r3c_is_handed_back_to_the_stocking_machine(self, sockets):
        """"""
        seen = seen_for()
        seen.note("R3c", UNKNOWN, "answered by the renderer; not reached in "
                                  "this sweep")
        renderer.read(seen, dict(SETTINGS))
        assert "stocking machine" in seen.evidence("R3c")
        assert sockets == []

    def test_an_answered_r3c_is_never_overwritten(self, sockets):
        seen = seen_for()
        seen.note("R3c", TRUE, "proved on the stocking pod")
        renderer.read(seen, dict(SETTINGS))
        assert seen.verdict("R3c") is TRUE
        assert seen.evidence("R3c") == "proved on the stocking pod"

class TestWhatCountsAsPublic:
    @pytest.mark.parametrize("address", [
        "http://127.0.0.1:8188",
        "http://localhost:8188",
        "http://[::1]:8188",
        "http://user@127.0.0.1:8188/",
    ])
    def test_a_loopback_address_is_never_called_public(self, address):
        """"""
        assert renderer._public(address) is False, address

    @pytest.mark.parametrize("address", [
        "https://fake0001-8188.proxy.runpod.net",
        "http://203.0.113.7:8188",
    ])
    def test_anything_else_is_public(self, address):
        assert renderer._public(address) is True, address
