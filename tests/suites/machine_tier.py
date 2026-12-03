""""""
from __future__ import annotations

import re
import socket

import pytest

from farm.runpod import fake, fleet
from farm.state import lease, machine, observe
from farm.state.facts import Verdict

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

HOST = "testbox"
TOKEN = "NotARealToken_" + "A" * 18
SETTINGS = {
    "RUNPOD_API_KEY": "rpa_" + "x" * 20,
    "CIVITAI_TOKEN": "y" * 32,
    "COMFY_TOKEN": TOKEN,
}

MOUNT = fleet.MOUNT
UNET = f"{fleet.MODELS}/diffusion_models/krea2_turbo_fp8_scaled.safetensors"

def seen_with_machine(volume_gb: int = 50) -> observe.Observation:
    """"""
    seen = observe.Observation(host=HOST)
    seen.pod_id = "fake0001"
    seen.pod_name = "castden-render-testbox"
    seen.volume_gb = volume_gb
    return seen

class Probe:
    """"""

    def __init__(self, *, mounted: str = "yes", used_kb: str = "1000000",
                 have: dict[str, int] | None = None,
                 state_word: dict[str, str] | None = None,
                 password: str = "present", guest: str = "absent",
                 finish: bool = True, silent: bool = False,
                 code: int = 0, extra: str = "") -> None:
        self.mounted = mounted
        self.used_kb = used_kb
        self.have = have or {}
        self.state_word = state_word or {}
        self.password = password
        self.guest = guest
        self.finish = finish
        self.silent = silent
        self.code = code
        self.extra = extra
        self.asked: list[str] = []

    def survey(self, paths: list[str]) -> dict:
        self.asked = list(paths)
        if self.silent:
            raise RuntimeError(self.extra or "it did not answer")
        mount = fleet.MOUNT.rstrip("/")
        out: dict = {"mount": mount, "mounted": self.mounted == "yes",
                     "quota_bytes": None, "used_bytes": None, "files": []}
        if self.mounted != "yes":
            return out
        try:
            out["used_bytes"] = int(self.used_kb) * 1024
        except (TypeError, ValueError):
            out["used_bytes"] = None

        password = f"{mount}/ComfyUI/login/PASSWORD"
        guest = f"{mount}/ComfyUI/login/{machine.GUEST_MARKER}"
        rows = list(paths)
        if not self.finish:

            models = [one for one in rows
                      if f"{mount}/{one}" not in (password, guest)]
            keep = {one for one in rows} - {models[-1]} if models else set(rows)
            rows = [one for one in rows if one in keep]
        for relative in rows:
            full = f"{mount}/{relative}"
            if full == password:
                size = {"present": 4096, "empty": 0}.get(self.password)
                out["files"].append({"path": relative, "present": size is not None,
                                     "bytes": size})
                continue
            if full == guest:
                there = self.guest == "present"
                out["files"].append({"path": relative, "present": there,
                                     "bytes": 12 if there else None})
                continue
            have = self.have.get(full, 0)
            forced = self.state_word.get(full)
            if forced is not None:

                if forced == "unreadable":
                    out["files"].append({"path": relative, "present": True,
                                         "bytes": None})
                    continue
                have = {machine.MISSING: 0,
                        machine.PLACEHOLDER: 1,
                        machine.SHORT: 1_000_001,
                        machine.WHOLE: 10 ** 12}.get(forced, have)
            out["files"].append({"path": relative, "present": have > 0,
                                 "bytes": have})
        return out

def whole_disk(**kw) -> Probe:
    """"""
    from farm.runpod import fetch

    known = fetch.catalogue()
    have = {}
    for want in fetch.wanted():
        source = known.sources.get(want.filename)
        size = int(getattr(source, "bytes_expected", 0) or 0)
        have[f"{fleet.MODELS}/{want.lands_in}/{want.filename}"] = size
    kw.setdefault("have", have)
    return Probe(**kw)

def agent_saying(**block):
    """"""
    return lambda address, token: {"lease": dict(block)}

def held_saying(**kw):
    """"""
    return lambda address, token: lease.Held(answered=True, **kw)

def drive(seen, probe, *, agent=None, settings=None):
    machine.read(seen, dict(settings if settings is not None else SETTINGS),
                 provider=fake.with_machine(HOST), shell=probe, agent=agent)
    return seen

class TestTheAgentsSilenceIsNeverANo:
    def test_a_lease_block_with_nothing_in_it_answers_neither_fact(self):
        """"""
        seen = drive(seen_with_machine(), whole_disk(), agent=agent_saying())
        assert seen.verdict("M7") is UNKNOWN, seen.evidence("M7")
        assert seen.verdict("M6") is UNKNOWN, seen.evidence("M6")
        assert "was refused on a read" not in seen.evidence("M7")
        assert "deadline has passed" not in seen.evidence("M6")

    def test_a_held_that_never_mentioned_the_credential_is_unknown(self):
        """"""
        seen = drive(seen_with_machine(), whole_disk(),
                     agent=held_saying(remaining=900.0))
        assert seen.verdict("M6") is TRUE
        assert seen.verdict("M7") is UNKNOWN, seen.evidence("M7")

    def test_an_explicit_refusal_in_the_document_is_false(self):
        """"""
        seen = drive(seen_with_machine(), whole_disk(),
                     agent=agent_saying(remaining_seconds=900,
                                        credential_accepted=False))
        assert seen.verdict("M7") is FALSE
        assert "refused" in seen.evidence("M7")

    def test_an_explicit_acceptance_is_true(self):
        seen = drive(seen_with_machine(), whole_disk(),
                     agent=agent_saying(remaining_seconds=900,
                                        credential_accepted=True))
        assert seen.verdict("M7") is TRUE
        assert seen.verdict("M6") is TRUE

    def test_an_expired_deadline_the_machine_stated_is_false(self):
        seen = drive(seen_with_machine(), whole_disk(),
                     agent=agent_saying(remaining_seconds=0,
                                        credential_accepted=True))
        assert seen.verdict("M6") is FALSE
        assert "has passed" in seen.evidence("M6")

    def test_terminate_proven_keeps_its_three_values(self):
        for proven, word in ((True, "proven to work"),
                             (False, "REFUSED"),
                             (None, "not proven")):
            seen = drive(seen_with_machine(), whole_disk(),
                         agent=agent_saying(remaining_seconds=900,
                                            credential_accepted=True,
                                            terminate_proven=proven))
            assert word in seen.evidence("M7"), (proven, seen.evidence("M7"))

    def test_a_refused_agent_is_not_reported_as_a_machine_that_is_down(self):
        """"""
        def refuses(address, token):
            return lease.Held(answered=False,
                              said="the machine's agent refused (HTTP 401)")

        seen = drive(seen_with_machine(), whole_disk(), agent=refuses)
        assert seen.verdict("M6") is UNKNOWN
        assert "refused the credential" in seen.evidence("M6")
        assert "COMFY_TOKEN" in seen.evidence("M6")

    def test_an_agent_that_returns_rubbish_is_survived(self):
        for answer in (None, 7, "hello", object()):
            seen = drive(seen_with_machine(), whole_disk(),
                         agent=lambda a, t, held=answer: held)
            assert seen.verdict("M6") is UNKNOWN
            assert seen.verdict("M7") is UNKNOWN

    def test_an_agent_that_raises_is_survived(self):
        def explodes(address, token):
            raise ValueError("could not convert string to float: 'soon'")

        seen = drive(seen_with_machine(), whole_disk(), agent=explodes)
        assert seen.verdict("M6") is UNKNOWN
        assert seen.verdict("M7") is UNKNOWN

    def test_no_token_asks_the_agent_nothing_at_all(self):
        """"""
        asked: list[str] = []

        def counted(address, token):
            asked.append(address)
            return lease.Held(answered=True, remaining=900.0)

        for value in ("", "   ", None):
            settings = dict(SETTINGS)
            if value is None:
                settings.pop("COMFY_TOKEN")
            else:
                settings["COMFY_TOKEN"] = value
            seen = drive(seen_with_machine(), whole_disk(), agent=counted,
                         settings=settings)
            assert seen.verdict("M6") is UNKNOWN
            assert seen.verdict("M7") is UNKNOWN
        assert asked == [], f"the agent was asked {asked} with no credential"

class TestSilenceIsNotAnAnswer:
    def test_a_missing_mount_marker_does_not_claim_the_disk_is_unmounted(self):
        """"""
        probe = whole_disk()
        inner = probe.survey

        def without_mounted(paths):
            answer = inner(paths)
            answer.pop("mounted", None)
            return answer

        probe.survey = without_mounted  # type: ignore[method-assign]
        seen = drive(seen_with_machine(), probe, agent=agent_saying())
        assert seen.verdict("M5") is TRUE, (
            "the machine answered its agent; M5 is proven")
        for one in ("D3", "D4", "D5", "D6"):
            assert seen.verdict(one) is UNKNOWN
            assert "did not say whether" in seen.evidence(one), (
                one, seen.evidence(one))
            assert "has no disk mounted" not in seen.evidence(one)

    def test_a_machine_that_says_no_is_quoted_as_saying_it(self):
        seen = drive(seen_with_machine(), Probe(mounted="no"),
                     agent=agent_saying())
        for one in ("D3", "D4", "D5", "D6"):
            assert seen.verdict(one) is UNKNOWN
            assert "says nothing is mounted" in seen.evidence(one)

    def test_a_missing_du_line_is_not_du_giving_no_answer(self):
        probe = whole_disk()
        inner = probe.survey

        def without_used(paths):
            answer = inner(paths)

            answer.pop("used_bytes", None)
            return answer

        probe.survey = without_used  # type: ignore[method-assign]
        seen = drive(seen_with_machine(), probe, agent=agent_saying())
        assert seen.verdict("D3") is UNKNOWN
        assert "never reported a measurement" in seen.evidence("D3")

    def test_a_du_that_answered_nothing_says_that_instead(self):
        seen = drive(seen_with_machine(), whole_disk(used_kb=""),
                     agent=agent_saying())
        assert seen.verdict("D3") is UNKNOWN
        assert "gave no answer" in seen.evidence("D3")

    def test_a_truncated_file_list_is_not_a_disk_missing_files(self):
        seen = drive(seen_with_machine(), whole_disk(finish=False),
                     agent=agent_saying())
        assert seen.verdict("D4") is UNKNOWN
        assert seen.verdict("D3") is UNKNOWN
        assert "part-way" in seen.evidence("D4")

    def test_a_file_the_machine_could_not_read_is_never_bucketed_as_absent(self):
        """"""
        seen = drive(seen_with_machine(),
                     whole_disk(state_word={UNET: "unreadable"}),
                     agent=agent_saying())
        assert seen.verdict("D4") is UNKNOWN, seen.evidence("D4")
        assert "not there" not in seen.evidence("D4")

    def test_a_probe_that_printed_nothing_claims_no_connection(self):
        """"""
        seen = drive(seen_with_machine(), Probe(silent=True),
                     agent=agent_saying())
        for one in ("D3", "D4", "D5", "D6", "M5"):
            assert seen.verdict(one) is UNKNOWN
        said = seen.evidence("M5")
        assert "accepted a connection" not in said, said
        assert "did not answer" in said, said

    def test_a_read_that_failed_says_why_and_claims_nothing(self):
        """"""
        seen = drive(seen_with_machine(),
                     Probe(silent=True, extra="it did not answer in time"),
                     agent=agent_saying())
        assert seen.verdict("M5") is UNKNOWN
        assert "did not answer in time" in seen.evidence("M5")
        assert "printed nothing at all" not in seen.evidence("M5")

    def test_a_fact_the_machine_proved_survives_a_later_failure(self):
        """"""
        def explode(*args, **kw):
            raise ZeroDivisionError("counting went wrong")

        seen = seen_with_machine()
        original = machine._note_room
        machine._note_room = explode  # type: ignore[assignment]
        try:
            machine.read(seen, dict(SETTINGS),
                         provider=fake.with_machine(HOST), shell=whole_disk(),
                         agent=agent_saying())
        finally:
            machine._note_room = original  # type: ignore[assignment]
        assert seen.verdict("M5") is TRUE, seen.evidence("M5")
        assert seen.verdict("D4") is TRUE, "D4 answered before the break"
        assert seen.verdict("D5") is TRUE, "D5 depends on nothing that broke"
        assert seen.verdict("D6") is TRUE, "D6 depends on nothing that broke"
        assert seen.verdict("D3") is UNKNOWN
        assert "could not be asked" in seen.evidence("D3")

    def test_a_guest_marker_that_is_there_is_the_failure(self):
        """"""
        seen = drive(seen_with_machine(), whole_disk(guest="present"),
                     agent=agent_saying())
        assert seen.verdict("D6") is FALSE
        assert "lets anyone through" in seen.evidence("D6")

class TestRoomIsMeasuredAgainstWhatIsLeftToMove:
    def test_a_half_moved_file_is_charged_only_what_remains(self):
        """"""
        probe = whole_disk()
        half = 6_500_000_000
        probe.have[UNET] = half
        
        used = sum(probe.have.values())
        probe.used_kb = str(used // 1024)
        seen = drive(seen_with_machine(volume_gb=25), probe,
                     agent=agent_saying())
        assert seen.verdict("D4") is FALSE, "the fixture is not half stocked"
        assert seen.verdict("D3") is TRUE, seen.evidence("D3")
        assert "6.5 GB still to move" in seen.evidence("D3"), (
            seen.evidence("D3"))

    def test_a_missing_file_is_charged_its_whole_size(self):
        probe = whole_disk()
        probe.have[UNET] = 0
        probe.used_kb = str(sum(probe.have.values()) // 1024)
        seen = drive(seen_with_machine(volume_gb=25), probe,
                     agent=agent_saying())
        assert "13.0 GB still to move" in seen.evidence("D3"), (
            seen.evidence("D3"))

    def test_a_full_disk_with_nothing_left_to_move_is_true(self):
        probe = whole_disk()
        probe.used_kb = str(sum(probe.have.values()) // 1024)
        seen = drive(seen_with_machine(volume_gb=25), probe,
                     agent=agent_saying())
        assert seen.verdict("D4") is TRUE
        assert seen.verdict("D3") is TRUE
        assert "0 bytes still to move" in seen.evidence("D3")

    def test_a_disk_of_unknown_size_subtracts_from_nothing(self):
        seen = drive(seen_with_machine(volume_gb=0), whole_disk(),
                     agent=agent_saying())
        assert seen.verdict("D3") is UNKNOWN
        assert "not known" in seen.evidence("D3")

class TestNothingIsDroppedAndNothingLeaks:
    def test_a_name_that_cannot_cross_the_protocol_is_named(self, monkeypatch):
        """"""
        from farm.runpod import fetch

        real = fetch.wanted

        def with_a_broken_name(*args, **kw):
            got = list(real(*args, **kw))
            got.append(fetch.Want("bad\nname.safetensors", "lora", ("x",)))
            return tuple(got)

        monkeypatch.setattr(fetch, "wanted", with_a_broken_name)
        seen = drive(seen_with_machine(), whole_disk(), agent=agent_saying())
        for one in ("D3", "D4"):
            assert seen.verdict(one) is UNKNOWN, seen.evidence(one)
            assert "cannot be asked about" in seen.evidence(one)
        assert "whole" not in seen.evidence("D4")

    def test_a_name_merely_containing_the_terminator_still_travels(self):
        """"""
        assert machine._crosses(f"/w/a{machine._ROWS_END}b.safetensors")
        assert not machine._crosses(machine._ROWS_END)
        assert not machine._crosses("/w/a\nb.safetensors")

    def test_a_local_failure_is_not_blamed_on_the_machine(self, monkeypatch):
        """"""
        from farm.runpod import fetch

        probe = whole_disk()          

        def explodes(*args, **kw):
            raise KeyError("checkpoint")

        monkeypatch.setattr(fetch, "wanted", explodes)
        seen = drive(seen_with_machine(), probe, agent=agent_saying())
        assert seen.verdict("D4") is UNKNOWN
        assert "on this computer" in seen.evidence("D4")
        assert "the machine could not be asked" not in seen.evidence("D4")
        
        assert seen.verdict("M5") is TRUE
        assert seen.verdict("D5") is TRUE

    def test_an_exception_carrying_a_token_never_reaches_the_screen(self):
        """"""
        class Leaky:
            def survey(self, paths):
                raise RuntimeError(f"curl -H 'Authorization: Bearer {TOKEN}'")

        seen = seen_with_machine()
        machine.read(seen, dict(SETTINGS), provider=fake.with_machine(HOST),
                     shell=Leaky(), agent=agent_saying())
        blob = repr(seen.said)
        assert TOKEN not in blob, blob
        assert "(hidden)" in blob

    def test_a_token_the_machine_echoed_back_never_reaches_the_screen(self):
        seen = drive(seen_with_machine(),
                     Probe(silent=True, extra=f"bash: Bearer {TOKEN}: no"),
                     agent=agent_saying())
        assert TOKEN not in repr(seen.said)
        assert "(hidden)" in seen.evidence("M5")

    def test_a_credential_too_short_to_redact_drops_the_quote(self):
        """"""
        settings = dict(SETTINGS, COMFY_TOKEN="ab")
        seen = drive(seen_with_machine(),
                     Probe(silent=True, extra="connecting to ab failed"),
                     agent=agent_saying(), settings=settings)
        said = seen.evidence("M5")
        assert "RuntimeError" in said, said
        assert "connecting to ab" not in said, said

    def test_a_credential_under_the_eight_character_floor_is_redacted(self):
        """"""
        settings = dict(SETTINGS, COMFY_TOKEN="abcd123")
        seen = drive(seen_with_machine(),
                     Probe(silent=True, extra="bash: abcd123: not found"),
                     agent=agent_saying(), settings=settings)
        assert "abcd123" not in repr(seen.said)

    def test_a_credential_whose_name_is_not_a_suffix_is_redacted(self):
        """"""
        settings = dict(SETTINGS, TOKEN_FOR_THE_AGENT="Zx" + "Q" * 20)
        seen = drive(seen_with_machine(),
                     Probe(silent=True, extra=f"bash: {'Zx' + 'Q' * 20}: no"),
                     agent=agent_saying(), settings=settings)
        assert ("Zx" + "Q" * 20) not in repr(seen.said)

    def test_d5_true_claims_only_what_it_measured(self):
        """"""
        seen = drive(seen_with_machine(), whole_disk(), agent=agent_saying())
        assert seen.verdict("D5") is TRUE
        assert "not asked here" in seen.evidence("D5")

class TestThePathsAreDerivedAndNotWrittenOutAgain:
    def test_every_path_asked_about_follows_the_mount_constant(self):
        """"""
        probe = whole_disk()
        drive(seen_with_machine(), probe, agent=agent_saying())
        asked = probe.asked
        assert asked, "the machine was never asked about anything"
        mount = fleet.MOUNT.rstrip("/")
        for one in asked:
            assert not one.startswith("/"), (one, "sent as an absolute path")
            assert ".." not in one.split("/"), (one, "climbs out of the mount")
        full = {f"{mount}/{one}" for one in asked}
        assert fleet.PASSWORD_FILE in full, "D5 was never asked about"
        assert f"{fleet.COMFY}/login/{machine.GUEST_MARKER}" in full, (
            "D6 was never asked about")
        assert any(one.startswith(fleet.MODELS) for one in full), (
            "no model file was asked about")

    def test_no_path_is_hardcoded_beside_a_constant(self):
        """"""
        from pathlib import Path

        source = Path("farm/state/machine.py").read_text(encoding="utf-8")
        body = source.split('"""', 2)[2]        
        for literal in ('"/workspace', "'/workspace", "/workspace/ComfyUI"):
            assert literal not in body, (
                f"{literal!r} is written out in machine.py beside a constant "
                f"in fleet.py that already says it")

@pytest.fixture
def no_sockets(monkeypatch):
    """"""
    tried: list[str] = []

    def watch(name):
        def refuse(*args, **kwargs):
            tried.append(name)
            raise AssertionError("a socket was opened during a hermetic test")
        return refuse

    monkeypatch.setattr(socket, "socket", watch("socket"))
    monkeypatch.setattr(socket, "create_connection", watch("create_connection"))
    monkeypatch.setattr(socket, "getaddrinfo", watch("getaddrinfo"))
    yield tried
    assert tried == [], (
        f"{len(tried)} socket attempt(s) ({', '.join(sorted(set(tried)))}). "
        f"Every fake pod id resolves at the provider's wildcard proxy, so "
        f"each one is a real request to a third party carrying COMFY_TOKEN.")

class TestASubstitutedWorldOpensNoSocket:
    def test_a_full_read_with_both_seams_touches_nothing(self, no_sockets):
        seen = drive(seen_with_machine(), whole_disk(),
                     agent=agent_saying(remaining_seconds=900,
                                        credential_accepted=True))
        assert seen.verdict("M5") is TRUE
        assert seen.verdict("M6") is TRUE

    def test_the_default_agent_is_not_reached_through_a_fake(self, no_sockets):
        """"""
        seen = seen_with_machine()
        machine.read(seen, dict(SETTINGS), provider=fake.with_machine(HOST),
                     shell=whole_disk())
        for one in ("M6", "M7"):
            assert seen.verdict(one) is UNKNOWN
            assert "no agent was asked" in seen.evidence(one)
        assert TOKEN not in repr(seen.said)

    def test_every_fact_still_has_a_verdict_and_none_is_missing(self,
                                                                no_sockets):
        seen = seen_with_machine()
        machine.read(seen, dict(SETTINGS), provider=fake.with_machine(HOST),
                     shell=whole_disk())
        for one in machine.ANSWERS:
            assert seen.verdict(one) in (TRUE, FALSE, UNKNOWN)
            assert seen.evidence(one), f"{one} has a verdict and no sentence"

    def test_no_machine_observed_asks_nothing_at_all(self, no_sockets):
        seen = observe.Observation(host=HOST)
        machine.read(seen, dict(SETTINGS))
        for one in machine.ANSWERS:
            assert seen.verdict(one) is UNKNOWN
            assert "no machine of ours" in seen.evidence(one)
