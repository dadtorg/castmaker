""""""
from __future__ import annotations

import re
import socket
from typing import Any

import pytest

from farm import comfy, config
from farm.runpod import fake, fleet
from farm.state import image, names, observe, receipts, work

HOST = "testbox"
SETTINGS = {"RUNPOD_API_KEY": "rpa_" + "x" * 20, "CIVITAI_TOKEN": "y" * 32}

class Todo:
    """"""

    def __init__(self, seen: Any) -> None:
        self.seen = seen

def observation(**fields: Any) -> Any:
    """"""
    seen = observe.Observation(host=HOST)
    for key, value in fields.items():
        setattr(seen, key, value)
    return seen

def offer(hourly: float = 0.69) -> tuple:
    """"""
    return (fleet.Candidate(
        datacenter="EU-RO-1", gpu="NVIDIA L4", label="NVIDIA L4",
        memory_gb=24, hourly=hourly, cloud="SECURE", availability="HIGH"),)

class Ignoring(fake.FakeProvider):
    """"""

    def _made(self, body: dict[str, Any]) -> dict[str, Any]:
        made = super()._made(body)
        made.pop("mounts", None)
        made["networkVolumeId"] = None
        return made

class Late(fake.FakeProvider):
    """"""

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.silent_reads = 2

    def machines(self) -> list[dict[str, Any]]:
        rows = super().machines()
        if self.silent_reads > 0:
            self.silent_reads -= 1
            return [{k: v for k, v in row.items() if k != "mounts"}
                    for row in rows]
        return rows

@pytest.fixture
def nowhere(monkeypatch, tmp_path):
    """"""
    tried: list[str] = []

    def watch(name):
        def refuse(*args, **kw):
            tried.append(name)
            raise AssertionError("a socket was opened during a fake-driven test")
        return refuse

    monkeypatch.setattr(socket, "socket", watch("socket"))
    monkeypatch.setattr(socket, "create_connection", watch("create_connection"))
    monkeypatch.setattr(socket, "getaddrinfo", watch("getaddrinfo"))
    monkeypatch.setattr(config, "data_dir", lambda: tmp_path)
    yield tmp_path
    assert tried == [], (
        f"{len(tried)} socket attempt(s) ({', '.join(sorted(set(tried)))}). "
        f"Every invented pod id resolves at the provider's wildcard proxy, so "
        f"each one is a real request to a third party carrying a credential.")

@pytest.fixture
def key_on_disk(tmp_path):
    """"""
    return dict(SETTINGS)

def renting(account, **kw):
    """"""
    seen = observation(volume_id="vol0001", datacenter="EU-RO-1")
    return work.rent_pod(kw.pop("settings", SETTINGS), Todo(seen),
                         account=account, candidates=offer(),
                         sleep=lambda _seconds: None, **kw)

class TestOnlyANegativeAnswerLicensesATerminate:
    def test_a_row_that_never_says_is_left_running_and_reported(
            self, nowhere, key_on_disk):
        """"""
        account = fake.healthy(HOST)
        account.no_mount = True          
        with pytest.raises(work.WorkError) as refused:
            renting(account, settings=key_on_disk)
        said = str(refused.value)
        assert account.creates == 1, "the fixture did not get as far as renting"
        assert account.terminates == 0, (
            "a machine was destroyed over a field that was merely absent")
        assert "not said whether" in said and "no mount field" in said
        assert "charging by the hour" in said, (
            "a machine was left running and the operator was not told")
        assert work.POD_PAGE in said

    def test_a_row_that_says_no_disk_is_destroyed_on_sight(
            self, nowhere, key_on_disk):
        """"""
        account = Ignoring(
            volumes_=[{"id": "vol0001", "name": names.VOLUME, "size": 50,
                       "dataCenterId": "EU-RO-1"}])
        with pytest.raises(work.WorkError) as refused:
            renting(account, settings=key_on_disk)
        assert account.creates == 1
        assert account.terminates == 1, (
            "a machine that reported no disk was left to look healthy and lose "
            "everything put on it")
        assert "destroyed on sight" in str(refused.value)

    def test_a_mount_that_arrives_late_is_waited_for(self, nowhere, key_on_disk):
        """"""
        account = Late(
            volumes_=[{"id": "vol0001", "name": names.VOLUME, "size": 50,
                       "dataCenterId": "EU-RO-1"}])
        said = renting(account, settings=key_on_disk)
        assert account.terminates == 0
        assert "The disk vol0001 is attached" in said

    def test_the_mount_read_has_three_values(self):
        """"""
        assert work._mount_of({}) == ("", False)
        assert work._mount_of({"networkVolumeId": None}) == ("", True)
        assert work._mount_of({"mounts": {"network": []}}) == ("", True)
        assert work._mount_of(
            {"mounts": {"network": [{"volumeId": "vol0001"}]}}
        ) == ("vol0001", True)
        assert work._mount_of({"networkVolumeId": "vol0009"}) == ("vol0009", True)

class TestAnUnknownIsNeverAConfidentAnswer:
    def test_a_machine_that_did_not_say_its_price_is_not_free(self):
        """"""
        said = work._adopted(
            {"id": "fake0009", "name": names.pod_name("render", HOST),
             "desiredStatus": "RUNNING",
             "mounts": {"network": [{"volumeId": "vol0001"}]}},
            "vol0001")
        assert "$0.00" not in said
        assert "does not say what it costs" in said

    def test_a_machine_that_did_not_say_its_mount_is_not_said_to_have_one(self):
        """"""
        said = work._adopted(
            {"id": "fake0009", "name": names.pod_name("render", HOST),
             "desiredStatus": "RUNNING", "costPerHr": 0.69}, "")
        assert not re.search(r"The disk\s*is attached", said), (
            "a disk with no id was asserted as attached")
        assert "not known" in said

    def test_a_machine_reporting_no_disk_is_told_apart_from_one_that_is_silent(
            self):
        said = work._adopted(
            {"id": "fake0009", "name": names.pod_name("render", HOST),
             "desiredStatus": "RUNNING", "costPerHr": 0.69,
             "networkVolumeId": None}, "")
        assert "reports no disk attached" in said

    def test_a_container_disk_nobody_reported_is_said_rather_than_skipped(
            self, nowhere, key_on_disk):
        """"""
        account = fake.healthy(HOST)
        said = renting(account, settings=key_on_disk)
        for row in account.machines_:
            row["containerDiskInGb"] = 0
        said = work._verify(
            account, dict(account.machines_[0]), "vol0001", offer()[0],
            made_here=False, sleep=lambda _seconds: None)
        assert "did not say how big its container disk is" in said
        assert str(image.CONTAINER_DISK_GB) in said

class TestACreateIsResolvedByNameAndTheAskCanFail:
    def test_a_disk_made_by_a_request_that_did_not_answer_is_reported(
            self, nowhere):
        """"""
        account = fake.healthy(HOST)
        account.volumes_ = []
        account.unreachable_after = 1
        with pytest.raises(work.WorkError) as refused:
            work.create_volume(SETTINGS, Todo(observation()),
                               account=account, where="EU-RO-1")
        said = str(refused.value)
        assert account.volumes_, "the fixture did not actually make a disk"
        assert "not known" in said
        assert fleet.VOLUME_PAGE in said
        assert "charged for every month" in said
        assert "asked for twice" in said

    def test_a_disk_that_cannot_be_looked_for_is_never_made(self, nowhere):
        """"""
        account = fake.healthy(HOST)
        account.reads_one_surface = "pods"     
        with pytest.raises(work.WorkError) as refused:
            work.create_volume(SETTINGS, Todo(observation()),
                               account=account, where="EU-RO-1")
        assert "create_volume" not in account.calls, (
            "a disk was created while it was unknown whether one existed")
        assert "could not be listed" in str(refused.value)

    def test_a_second_press_makes_nothing(self, nowhere):
        account = fake.healthy(HOST)
        said = work.create_volume(SETTINGS, Todo(observation()),
                                  account=account, where="EU-RO-1")
        assert "already exists" in said
        assert "create_volume" not in account.calls

class TestABugArrivesAsABug:
    def test_a_missing_method_is_not_a_shortage_of_cards(self, nowhere):
        """"""
        account = fake.healthy(HOST)
        account.volumes_ = []            
        with pytest.raises(AttributeError):
            work.create_volume(SETTINGS, Todo(observation()), account=account)
        assert "create_volume" not in account.calls

    def test_a_missing_method_is_not_an_unreadable_price(self, nowhere):
        with pytest.raises(AttributeError):
            work._cards(fake.healthy(HOST), "EU-RO-1")

class TestNothingHereNeedsTheOperatorsRealKey:
    def test_stocking_takes_an_account(self, nowhere):
        """"""
        account = fake.healthy(HOST)
        with pytest.raises(Exception) as stopped:      # noqa: PT011
            work.stock_disk({}, Todo(observation()), account=account,
                            background=False, sleep=lambda _seconds: None)
        said = str(stopped.value)
        assert "no RunPod API key" not in said, (
            "the injected account was ignored and a real client was built")

    def test_every_action_takes_the_account_or_the_renderer(self):
        """"""
        import inspect

        for named in ("create_volume", "rent_pod", "stock_disk", "start_comfy",
                      "survey_on_stock", "proof_render"):
            taken = inspect.signature(work.ACTIONS[named]).parameters
            assert "account" in taken, f"{named} cannot be given an account"
        for named, seam in (("start_comfy", "ask"),

                            ("start_comfy", "agent_factory"),
                            ("stock_disk", "store"),
                            ("survey_on_stock", "ask"),
                            ("proof_render", "ask"), ("proof_render", "client"),
                            ("arm_lease", "renew")):
            taken = inspect.signature(work.ACTIONS[named]).parameters
            assert seam in taken, f"{named} has no {seam} seam"

    def test_the_renderer_is_asked_through_the_seam(self, nowhere):
        """"""
        asked: list[str] = []

        def ask(address, path, *, token=""):
            asked.append(path)
            raise fleet.RendererRefused(503, "not up yet")

        class Agentless:
            """"""

            def __init__(self, pod_id, token, **kw) -> None: ...

            def renderer_credential(self) -> str:
                return "a-password-to-try"

        seen = observation(pod_id="fake0001", volume_id="vol0001",
                           pod_name=names.pod_name("render", HOST))
        receipts.remember_token("vol0001", "a-password-to-try")
        with pytest.raises(work.WorkError):
            work.start_comfy(SETTINGS, Todo(seen), account=fake.with_machine(HOST),
                             background=False, ask=ask,
                             agent_factory=Agentless,
                             sleep=lambda _seconds: None)
        assert asked, "the renderer was not asked through the seam at all"

class Refusing:
    """"""

    def __init__(self, fails: int, state: str = comfy.DONE) -> None:
        self.fails = fails
        self.state = state
        self.polls = 0

    def poll(self, prompt_id: str) -> Any:
        self.polls += 1
        if self.polls <= self.fails:
            raise OSError("the proxy dropped it")
        return comfy.Progress(self.state)

class Noting:
    def __init__(self) -> None:
        self.steps: list[str] = []

    def say(self, step: str) -> None:
        self.steps.append(step)

    def allow(self, seconds: float) -> None:
        pass

class TestAPollThatFailedIsNotARenderThatFailed:
    def test_a_blip_does_not_abandon_a_paid_render(self, nowhere):
        """"""
        held = work._await(Refusing(3), "p1", Noting(), "", "",
                           sleep=lambda _seconds: None)
        assert held.state == comfy.DONE

    def test_the_lease_is_still_renewed_while_the_poll_is_failing(
            self, nowhere, monkeypatch):
        renewals: list[str] = []
        monkeypatch.setattr(work.leases, "renew",
                            lambda address, token: renewals.append(address))
        with pytest.raises(work.WorkError) as refused:
            work._await(Refusing(10 ** 6), "p1", Noting(), "an-address", "t",
                        sleep=lambda _seconds: None)
        assert renewals, (
            "the deadline stopped being extended the moment polling faltered, "
            "which is the promise this function makes")
        assert "may still be going" in str(refused.value)

class TestACachedPasswordIsDroppedOnlyOnARefusal:
    def test_a_pod_id_containing_403_does_not_drop_it(self):
        assert work._refused_credential(
            "not renewed: <urlopen error> https://fake0403-19124.proxy") is False

    def test_a_status_line_does(self):
        assert work._refused_credential("HTTP Error 401: Unauthorized") is True
        assert work._refused_credential("the agent answered 403") is True

    def test_a_spelled_out_refusal_does(self):
        assert work._refused_credential("Forbidden") is True

    def test_nothing_else_does(self):
        assert work._refused_credential("") is False
        assert work._refused_credential("connection reset") is False

class TestNoCredentialReachesASentence:
    def test_a_bearer_header_is_removed(self):
        assert "Bearer (hidden)" in work._said(
            RuntimeError("refused: Authorization: Bearer sk-not-a-real-token"))

    def test_a_provider_key_is_removed_by_shape(self):
        said = work._said(RuntimeError(f"401 for {SETTINGS['RUNPOD_API_KEY']}"))
        assert SETTINGS["RUNPOD_API_KEY"] not in said

    def test_a_password_we_are_holding_is_removed_by_value(self):

        held = "a-string-that-is-long-enough-to-hide"
        assert held not in work._said(RuntimeError(f"used {held}"), held)

    def test_a_message_is_one_line_and_bounded(self):
        said = work._said(RuntimeError("a\nb\n" + "x" * 500))
        assert "\n" not in said and len(said) <= 200

class TestOneInstallationHasOneAgentCredential:
    """"""

    def test_renting_hands_the_machine_the_stores_token(
            self, tmp_path, monkeypatch, nowhere) -> None:
        """"""
        from farm.state import work

        monkeypatch.setenv("FARM_DATA", str(tmp_path))
        held = work.agent_credential()
        assert held, "an installation must always have an agent credential"

        account = fake.healthy(HOST)
        sent: list[dict] = []

        class Enough(Exception):
            """"""

        def capture(body):
            sent.append(body)
            raise Enough

        account.create_pod = capture
        if getattr(account, "create_pod_from_template", None) is not None:
            account.create_pod_from_template = capture

        with pytest.raises(work.WorkError):
            renting(account)
        assert sent, "nothing was rented, so there is no body to inspect"
        env = sent[-1].get("env", {})
        assert env.get("CASTDEN_AGENT_TOKEN") == held, (
            "the machine was handed a bearer this installation does not hold, "
            "so every later read of its agent answers 401")

    def test_it_is_minted_once_and_then_recalled(self, tmp_path, monkeypatch) -> None:
        from farm.state import work

        monkeypatch.setenv("FARM_DATA", str(tmp_path))
        first = work.agent_credential()
        assert work.agent_credential() == first, (
            "a second mint strands every machine rented against the first")

    def test_the_machine_survey_asks_with_that_same_token(self, tmp_path, monkeypatch) -> None:
        """"""
        from farm.state import machine, work

        monkeypatch.setenv("FARM_DATA", str(tmp_path))
        held = work.agent_credential()
        seen = []

        class Recording:
            def __init__(self, pod_id, token, **kw) -> None:
                seen.append(token)

        monkeypatch.setattr("installer.managed.agent.Agent", Recording)
        machine._agent_onto(type("S", (), {"pod_id": "pod1"})(), {})
        assert seen == [held]
