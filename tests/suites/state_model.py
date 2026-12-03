""""""
from __future__ import annotations

import os
import time

import pytest

from farm.runpod import fake
from farm.state import apply, destroy, facts, names, observe, plan
from farm.state.facts import Verdict

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

HOST = "testbox"
SETTINGS = {"RUNPOD_API_KEY": "rpa_" + "x" * 20, "CIVITAI_TOKEN": "y" * 32}

def sweep(account, **kw):
    return observe.sweep(dict(SETTINGS), provider=account, host=HOST,
                         deep=False, **kw)

class TestNothingOfSomebodyElsesIsEverTouched:
    def test_the_prefix_set_is_exactly_one(self):
        """"""
        assert names.PREFIX == "castden"
        assert names.ROLES == ("stock", "render")

    def test_a_stranger_is_invisible(self):
        account = fake.stranger(HOST)
        seen = sweep(account)
        assert seen.verdict("M1") is FALSE
        assert seen.pod_id == ""
        assert seen.elsewhere == [], (
            "somebody else's machine was reported as one of ours")
        assert "training-run" not in seen.evidence("A6"), (
            "a stranger's machine was named on our screen")

    def test_an_unnamed_pod_is_never_ours(self):
        """"""
        assert names.ours("") is False
        assert names.ours("   ") is False
        assert names.ours(None) is False  # type: ignore[arg-type]

    def test_another_computer_is_reported_and_never_adopted(self):
        account = fake.elsewhere(HOST, "thinkpad")
        seen = sweep(account)
        assert seen.verdict("M1") is FALSE, "another computer's pod was adopted"
        assert seen.elsewhere, "another computer's pod was not reported at all"
        assert "another of your computers" in seen.evidence("A6")

    def test_destroy_refuses_the_whole_batch_for_one_foreign_pod(self):
        """"""
        account = fake.with_machine(HOST)
        account.machines_.append({
            "id": "other", "name": names.pod_name("render", "thinkpad"),
            "desiredStatus": "RUNNING", "costPerHr": 1.29})
        report = destroy.machines(dict(SETTINGS), confirm="end_machines",
                                  provider=account, host=HOST)
        assert report.refused, "a foreign pod did not refuse the batch"
        assert account.terminates == 0, "something was ended anyway"
        assert "thinkpad" in report.refused

    def test_destroy_needs_the_word(self):
        account = fake.with_machine(HOST)
        for said in ("", "yes", "END_MACHINES", "end machines"):
            report = destroy.machines(dict(SETTINGS), confirm=said,
                                      provider=account, host=HOST)
            assert report.refused, f"{said!r} was accepted as confirmation"
        assert account.terminates == 0

class TestAnUnansweredQuestionIsNeverANo:
    def test_an_unreachable_provider_leaves_unknowns_not_falses(self):
        """"""
        account = fake.with_machine(HOST, unreachable_after=0)
        seen = sweep(account)
        for one in ("A2", "A3", "A4", "A6", "D1", "D2", "M1"):
            assert seen.verdict(one) is UNKNOWN, (
                f"{one} was answered {seen.verdict(one).value} by a provider "
                f"that never replied")
        assert seen.asked_provider is False

    def test_the_local_facts_still_answer_when_the_provider_does_not(self):
        """"""
        account = fake.with_machine(HOST, unreachable_after=0)
        seen = sweep(account)
        assert seen.verdict("C1") is TRUE
        assert seen.verdict("C1").settled

    def test_no_key_asks_the_provider_nothing_at_all(self):
        """"""
        account = fake.healthy(HOST)
        seen = observe.sweep({"CIVITAI_TOKEN": "y" * 32}, provider=account,
                             host=HOST, deep=False)
        assert seen.verdict("A1") is FALSE
        assert seen.verdict("M1") is UNKNOWN
        assert account.calls == [], (
            f"the provider was asked {account.calls} with no key")

    def test_a_scope_limited_key_is_false_and_not_unknown(self):
        """"""
        account = fake.healthy(HOST)
        account.reads_one_surface = "pods"
        seen = sweep(account)
        assert seen.verdict("A2") is FALSE, (
            "a scope-limited key was not distinguished from a working one")
        assert "scope-limited" in seen.evidence("A2")

    def test_complete_is_not_the_absence_of_failures(self):
        """"""
        account = fake.with_machine(HOST, unreachable_after=0)
        seen = sweep(account)
        todo = plan.from_observation(seen)
        assert not todo.complete
        assert todo.unknown

    def test_apply_refuses_a_change_whose_precondition_is_unknown(self):
        account = fake.healthy(HOST)
        account.unreachable_after = 0
        seen = sweep(account)
        todo = plan.from_observation(seen)
        for change in todo.changes:
            if any(held is UNKNOWN for held in change.needs.values()):
                why = apply.gate(change, confirm=change.id)
                assert why, (
                    f"{change.fact.id} was allowed with an unknown "
                    f"precondition")

                assert any(word in why for word in
                           ("not known", "could not be measured",
                            "is not true")), why

class TestNothingSpendsWithoutTheWord:
    def test_no_spending_change_is_ever_automatic(self):
        account = fake.healthy(HOST)
        seen = sweep(account)
        todo = plan.from_observation(seen)
        for change in todo.changes:
            if change.fact.cost in (facts.Cost.SPENDS, facts.Cost.DESTROYS,
                                    facts.Cost.BYTES):
                assert not change.auto, (
                    f"{change.fact.id} ({change.fact.cost.value}) was marked "
                    f"automatic")

    def test_the_gate_demands_the_exact_word(self):

        account = fake.healthy(HOST)
        account.volumes_ = []
        seen = sweep(account)
        todo = plan.from_observation(seen)
        spending = [one for one in todo.changes
                    if one.fact.cost is facts.Cost.SPENDS and not one.blocked]
        assert spending, "this fixture no longer offers anything that spends"
        for change in spending:
            assert apply.gate(change, confirm="")
            assert apply.gate(change, confirm="yes")
            assert apply.gate(change, confirm=change.id.upper())
            assert not apply.gate(change, confirm=change.id)

    def test_apply_has_no_terminate_verb_at_all(self):
        """"""
        for named in apply.ACTIONS:
            assert "terminate" not in named
            assert "delete" not in named
            assert "destroy" not in named
        source = __import__("pathlib").Path("farm/state/apply.py").read_text(
            encoding="utf-8")
        assert "terminate_pod" not in source

    def test_the_plan_always_says_what_it_would_cost(self):
        account = fake.healthy(HOST)
        seen = sweep(account)
        todo = plan.from_observation(seen)
        said = todo.text()
        assert "would start billing" in said
        assert "would move" in said
        assert "still unknown after" in said

    def test_a_running_machine_is_named_on_every_plan(self):
        """"""
        account = fake.with_machine(HOST)
        seen = sweep(account)
        todo = plan.from_observation(seen)
        assert "RUNNING NOW" in todo.text()
        assert names.pod_name("render", HOST) in todo.text()

class TestNothingDerivedIsEverStored:
    def test_the_address_is_a_function_and_not_a_setting(self):
        """"""
        assert names.address_of("abc") == "https://abc-8188.proxy.runpod.net"
        assert names.address_of("") == ""

    def test_no_state_module_writes_a_derived_key_to_env(self):
        from pathlib import Path

        for module in ("observe", "plan", "apply", "destroy", "names",
                       "lease", "ledger"):
            source = Path(f"farm/state/{module}.py").read_text(encoding="utf-8")
            for derived in ("COMFY_URL", "COMFY_TOKEN", "RUNPOD_VOLUME_ID"):
                assert f'"{derived}"' not in source or "never" in source, (
                    f"farm/state/{module}.py mentions {derived} without "
                    f"saying it must not be stored")

    def test_the_observation_holds_ids_and_never_persists_them(self):
        """"""
        account = fake.with_machine(HOST)
        seen = sweep(account)
        assert seen.pod_id, "the sweep did not observe the running machine"
        again = sweep(fake.healthy(HOST))
        assert again.pod_id == "", (
            "a pod id survived into a sweep of an account that has none")

    def test_position_is_derived_and_has_no_setter(self):
        """"""
        account = fake.healthy(HOST)
        seen = sweep(account)
        todo = plan.from_observation(seen)
        first = todo.next_change()
        assert first is not None
        assert todo.next_change() is first, "position is not a pure function"
        assert not hasattr(todo, "set_position")
        assert not hasattr(plan, "advance")

class TestEveryOfferedControlCanActuallyRun:
    """"""

    def _plan(self):
        account = fake.healthy(HOST)
        return plan.from_observation(sweep(account))

    def test_nothing_offered_is_unimplemented(self):
        todo = self._plan()
        for change in todo.changes:
            if change.blocked:
                continue
            assert change.id in apply.ACTIONS, (
                f"{change.fact.id} offers {change.id!r} and nothing "
                f"implements it, so pressing it can only report that")

    def test_an_action_that_cannot_help_is_not_offered(self):
        """"""
        todo = self._plan()
        change = todo.by_fact("C6")
        assert change is not None
        from installer import setup

        if not setup.MIGRATIONS.is_dir():
            assert change.blocked, (
                "migrate was offered on a checkout that ships no migrations")
            assert "nothing to apply" in change.refusal
            assert "gap in the build" in change.refusal, (
                "the refusal must say whose problem it is, or the operator "
                "goes looking for something to fix on their machine")

    def test_a_blocked_control_still_says_what_it_is_waiting_for(self):
        todo = self._plan()
        for change in todo.changes:
            if not change.blocked:
                continue
            assert len(change.refusal) > 20, (
                f"{change.fact.id} is blocked and says {change.refusal!r}, "
                f"which is the blank screen again with a border on it")

class TestARepairProvesItself:
    def test_every_fact_names_a_reason_for_every_edge(self):
        """"""
        for one in facts.ALL:
            for need in one.needs:
                assert one.why.get(need), (
                    f"{one.id} needs {need} and does not say why")

    def test_every_fact_says_why_it_matters(self):
        for one in facts.ALL:
            assert len(one.because) > 40, (
                f"{one.id} does not explain itself: {one.because!r}")
            assert one.question.strip()

    def test_every_named_action_exists_or_is_absent_on_purpose(self):
        """"""
        named = {one.action for one in facts.ALL if one.action}
        missing = named - set(apply.ACTIONS)

        elsewhere = {
            "install_python", "install_node", "install_deps", "migrate",
            "fix_env_encoding", "set_runpod_key", "replace_runpod_key",
            "add_credit", "set_civitai_token", "create_volume", "rent_pod",
            "replace_pod", "stock_disk", "free_space", "wait_for_login",
            "arm_lease", "survey_on_stock", "start_comfy", "proof_render",
            "set_renderer_password", "remove_guest_mode",
        }
        assert missing <= elsewhere, (
            f"{sorted(missing - elsewhere)} are named as remedies and nothing "
            f"implements them anywhere")

    def test_the_dependency_graph_has_no_cycle(self):
        assert len(facts.ordered()) == len(facts.ALL)

    def test_a_fact_comes_after_everything_it_needs(self):
        seen: set[str] = set()
        for one in facts.ordered():
            for need in one.needs:
                assert need in seen, (
                    f"{one.id} is ordered before its precondition {need}")
            seen.add(one.id)

class TestTheFakeIsFaithful:
    def test_the_fake_offers_what_the_sweep_needs(self):
        account = fake.healthy(HOST)
        for call in ("volumes", "machines", "balance"):
            assert callable(getattr(account, call))

    def test_the_create_answer_does_not_carry_the_mount(self):
        """"""
        account = fake.healthy(HOST)
        made = account.create_pod({"name": names.pod_name("render", HOST),
                                   "networkVolumeId": "vol0001"})
        assert "mounts" not in made
        full = account.pod(made["id"])
        assert full["mounts"]["network"][0]["volumeId"] == "vol0001"

    def test_a_pod_that_mounted_nothing_looks_healthy_until_read_back(self):
        account = fake.with_machine(HOST, no_mount=True)
        seen = sweep(account)
        assert seen.verdict("M1") is TRUE, "the fixture is not running"
        assert seen.verdict("M2") is FALSE, (
            "a machine with no disk attached was reported as fine; everything "
            "done on it would be lost when it ends")

    def test_a_timed_out_create_still_made_one(self):
        """"""
        account = fake.healthy(HOST)
        account.create_times_out = True
        with pytest.raises(fake.FakeRefused):
            account.create_pod({"name": names.pod_name("render", HOST),
                                "networkVolumeId": "vol0001"})
        account.create_times_out = False
        assert account.creates == 1
        seen = sweep(account)
        assert seen.verdict("M1") is TRUE, (
            "the machine a timed-out create left behind was not found by name")

    def test_a_wrong_image_is_caught_by_reading_it_back(self):
        account = fake.with_machine(HOST, wrong_image="somebody/else:latest")
        seen = sweep(account)
        assert seen.verdict("M3") is FALSE
        assert "somebody/else" in seen.evidence("M3")

class TestACheckThatVerifiedNothingIsNotAFailure:
    """"""

    def test_note_becomes_unknown_and_never_false(self):
        from installer import checks

        held = checks.Result("database", checks.NOTE, "nothing was verified", ())
        assert observe._verdict_of(held) is Verdict.UNKNOWN

    def test_pass_and_fail_still_mean_what_they_say(self):
        from installer import checks

        good = checks.Result("x", checks.PASS, "fine", ())
        bad = checks.Result("x", checks.FAIL, "broken", ())
        assert observe._verdict_of(good) is Verdict.TRUE
        assert observe._verdict_of(bad) is Verdict.FALSE

    def test_a_status_this_code_has_never_heard_of_is_unknown(self):
        """"""
        from installer import checks

        odd = checks.Result("x", "SOMETHING_NEW", "who knows", ())
        assert observe._verdict_of(odd) is Verdict.UNKNOWN

    def test_the_reported_fact_is_not_red_on_a_healthy_machine(self):
        """"""
        from installer import setup

        seen = sweep(fake.healthy(HOST))
        if not setup.MIGRATIONS.is_dir():
            assert seen.verdict("C6") is Verdict.UNKNOWN, (
                f"C6 is {seen.verdict('C6').value} on a checkout that ships no "
                f"migrations, so a finished COMPUTER step shows an error the "
                f"operator cannot clear: {seen.evidence('C6')!r}")

    def test_no_group_the_walk_has_passed_holds_a_failure(self):
        """"""
        seen = sweep(fake.healthy(HOST))
        todo = plan.from_observation(seen)
        nxt = todo.next_change()
        if nxt is None:
            return
        order = list(facts.GROUPS)
        frontier = order.index(nxt.fact.group)
        for one in facts.ALL:
            if order.index(one.group) >= frontier:
                continue
            assert seen.verdict(one.id) is not Verdict.FALSE, (
                f"{one.id} is FALSE in {one.group}, which the walk has already "
                f"moved past on its way to {nxt.fact.group}: {seen.evidence(one.id)!r}")

class TestEveryActionCarriesAnInstruction:
    """"""

    def test_every_fact_naming_an_action_says_what_it_does(self):
        for one in facts.ALL:
            if not one.action:
                continue
            assert one.todo, (
                f"{one.id} names {one.action!r} with no instruction, so the "
                f"screen would print its question -- a predicate -- as a "
                f"thing to do")

    def test_the_registry_refuses_one_that_does_not(self):
        """"""
        import importlib
        import re
        from pathlib import Path

        source = Path(facts.__file__).read_text(encoding="utf-8")
        assert re.search(r"if _one\.action and not _one\.todo:", source), (
            "nothing checks the rule at import, so a fact added without an "
            "instruction would reach an operator's screen")

    def test_an_instruction_is_not_the_question_wearing_a_hat(self):
        """"""
        for one in facts.ALL:
            if not one.action:
                continue
            assert one.todo.strip().rstrip(".").lower() != \
                one.question.strip().rstrip(".").lower(), (
                f"{one.id}'s instruction is its question restated, which is "
                f"the indicative sentence that was on the screen")

    def test_an_instruction_reads_as_an_instruction(self):
        """"""
        for one in facts.ALL:
            if not one.action:
                continue
            said = one.todo.strip()
            assert said[:1].isupper() and said.endswith("."), (
                f"{one.id}'s instruction is not a sentence: {said!r}")
            first = said.split()[0].lower()
            assert first not in {"a", "an", "the", "every", "no", "it", "is"}, (
                f"{one.id}'s instruction opens with {first!r}, which is how "
                f"every predicate in this registry opens: {said!r}")

    def test_the_instruction_reaches_the_wire(self):
        """"""
        from server import state_routes

        seen = sweep(fake.healthy(HOST))
        wire = state_routes._wire(seen, plan.from_observation(seen))
        for change in wire["plan"]:
            assert change.get("todo"), (
                f"{change['fact']} arrives at the browser with no instruction, "
                f"so the screen falls back to printing its predicate")

class TestASidecarIsNotAFrame:
    """"""

    def _frames(self, directory):
        from farm.state import receipts

        return [one for one in directory.iterdir()
                if one.is_file() and not one.name.endswith(receipts.SUFFIX)]

    def test_a_described_frame_reports_as_described(self, tmp_path):
        from farm.state import observe as watch, receipts

        frame = tmp_path / "castden-000001.png"
        frame.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 4 + b"IHDR"
                          + (1024).to_bytes(4, "big") + (1024).to_bytes(4, "big")
                          + b"\x00" * 8)
        receipts.write(frame, recipe="portrait", seed=7, pod="castden-render-mac")

        seen = watch.Observation(host=HOST)
        watch._tier_frames(seen, self._frames(tmp_path))
        assert seen.verdict("P3") is Verdict.TRUE, seen.evidence("P3")
        assert seen.verdict("P4") is Verdict.TRUE, seen.evidence("P4")

    def test_one_render_counts_as_one_frame(self, tmp_path):
        from farm.state import receipts

        frame = tmp_path / "castden-000001.png"
        frame.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 24)
        receipts.write(frame, recipe="portrait", seed=7, pod="p")
        assert len(list(tmp_path.iterdir())) == 2, "the sidecar was not written"
        assert len(self._frames(tmp_path)) == 1, (
            "the sidecar was counted as a frame, so one render reports two")

    def test_the_sweep_itself_excludes_sidecars(self):
        """"""
        import re
        from pathlib import Path

        source = Path(observe.__file__).read_text(encoding="utf-8")
        found = re.search(r"made = \[one for one in frames\.iterdir\(\)(.*?)\]",
                          source, re.S)
        assert found, "the frames listing moved; this test must follow it"
        assert "SUFFIX" in found.group(1), (
            "the sweep lists every file in the frames directory again, so a "
            "successful render will report as a failed one")

class TestAnUndescribableFrameIsNotAFault:
    """"""

    def _frames(self, directory):
        from farm.state import receipts

        return [one for one in directory.iterdir()
                if one.is_file() and not one.name.endswith(receipts.SUFFIX)]

    def _png(self, path):
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 4 + b"IHDR"
                         + (1024).to_bytes(4, "big") + (1360).to_bytes(4, "big")
                         + b"\x00" * 8)
        return path

    def test_a_frame_from_before_receipts_is_unknown_and_not_a_fault(self, tmp_path):
        """"""
        self._png(tmp_path / "proof-a63f33f39f52.png")

        seen = observe.Observation(host=HOST)
        observe._tier_frames(seen, self._frames(tmp_path))

        assert seen.verdict("P3") is UNKNOWN, (
            "a frame made before this build wrote provenance down was reported "
            "as a provenance failure, on a screen with no control to fix it")
        assert seen.verdict("P4") is TRUE, seen.evidence("P4")
        said = seen.evidence("P3")
        assert "proof-a63f33f39f52.png" in said, (
            f"the reason does not name the file it is about: {said!r}")

    def test_unknown_never_reads_as_a_pass(self, tmp_path):
        """"""
        self._png(tmp_path / "proof-a63f33f39f52.png")

        seen = observe.Observation(host=HOST)
        observe._tier_frames(seen, self._frames(tmp_path))
        assert seen.verdict("P3") is not TRUE
        assert "P3" in plan.from_observation(seen).unknown, (
            "an unmeasured fact was dropped from the plan's unknown list, so "
            "the install would report itself complete over it")

    def test_a_frame_this_build_failed_to_describe_stays_false(self, tmp_path):
        """"""
        from farm.state import receipts

        earlier = self._png(tmp_path / "portrait-7-aaaaaaaa.png")
        receipts.write(earlier, recipe="portrait", prompt="a face", seed=7,
                       size="1024x1360", pod="castden-render-mac", image="img")
        later = self._png(tmp_path / "portrait-8-bbbbbbbb.png")
        os.utime(later, (time.time() + 60, time.time() + 60))

        seen = observe.Observation(host=HOST)
        observe._tier_frames(seen, self._frames(tmp_path))

        assert seen.verdict("P3") is FALSE, (
            "a frame this installation rendered without recording how is a "
            "real provenance failure and was excused")
        assert later.name in seen.evidence("P3")

    def test_an_unparseable_sidecar_does_not_prove_recording(self, tmp_path):
        """"""
        from farm.state import receipts

        (tmp_path / f"gone.png{receipts.SUFFIX}").write_text("{ truncated",
                                                             encoding="utf-8")
        self._png(tmp_path / "proof-a63f33f39f52.png")

        assert receipts.recording_since(tmp_path) == 0.0
        seen = observe.Observation(host=HOST)
        observe._tier_frames(seen, self._frames(tmp_path))
        assert seen.verdict("P3") is UNKNOWN

    def test_a_described_frame_is_still_true_and_says_what_it_holds(self, tmp_path):
        """"""
        from farm.state import receipts

        frame = self._png(tmp_path / "proof-a63f33f39f52.png")
        receipts.write(frame, recipe="portrait", prompt="a face", seed=7,
                       size="1024x1360", gpu="RTX 4090",
                       address="http://127.0.0.1:8188")

        seen = observe.Observation(host=HOST)
        observe._tier_frames(seen, self._frames(tmp_path))
        assert seen.verdict("P3") is TRUE, seen.evidence("P3")
        said = seen.evidence("P3")
        for one in ("recipe", "prompt", "seed", "size", "gpu"):
            assert one in said, f"{one} was recorded and not named: {said!r}"
        assert "pod" not in said and "image" not in said, (
            f"fields this path cannot know were claimed anyway: {said!r}")

    def test_the_setup_proof_path_records_how_the_frame_was_made(self, tmp_path,
                                                                 monkeypatch):
        """"""
        from farm import comfy
        from farm.state import receipts
        from installer import checks, runtime
        from server import routes

        monkeypatch.setattr(runtime, "data_directory", lambda settings: tmp_path)

        class _Fake:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def submit(self, workflow, prompt_id=""):
                return "p1"

            def poll(self, prompt_id):
                return type("Progress", (), {
                    "state": comfy.DONE, "error": "",
                    "images": [{"filename": "out.png"}]})()

            def download(self, descriptor):
                return (b"\x89PNG\r\n\x1a\n" + b"\x00" * 4 + b"IHDR"
                        + (1024).to_bytes(4, "big")
                        + (1360).to_bytes(4, "big") + b"\x00" * 8)

        monkeypatch.setattr(comfy, "Client", lambda **kw: _Fake())
        renderer = checks.Renderer(url="http://127.0.0.1:8188", token="")

        name = routes._render_one(
            renderer, {}, "d" * 64, dict(SETTINGS),
            made={"recipe": "portrait", "prompt": "a face", "seed": 7,
                  "size": "1024x1360", "gpu": "RTX 4090",
                  "address": renderer.url})

        frames = tmp_path / runtime.FRAMES
        held = receipts.read(frames / name)
        assert held, (
            "the setup proof render wrote a frame with no record of its own "
            "making, which is the file the operator reported")
        assert held["recipe"] == "portrait" and held["prompt"] == "a face"
        assert held["seed"] == 7 and held["digest"] == "d" * 64

        seen = observe.Observation(host=HOST)
        observe._tier_frames(seen, self._frames(frames))
        assert seen.verdict("P3") is TRUE, seen.evidence("P3")

    def test_the_ladder_does_not_count_a_sidecar_as_a_frame(self, tmp_path,
                                                            monkeypatch):
        """"""
        from farm.state import receipts
        from installer import runtime
        from server import ladder

        monkeypatch.setattr(runtime, "data_directory", lambda settings: tmp_path)
        frames = tmp_path / runtime.FRAMES
        frames.mkdir(parents=True, exist_ok=True)
        receipts.write(self._png(frames / "proof-a63f33f39f52.png"),
                       recipe="portrait", prompt="a face", seed=7)

        assert len(list(frames.iterdir())) == 2, "the sidecar was not written"
        assert ladder.frames_made(dict(SETTINGS)) == 1, (
            "one render reported as two frames, because the sidecar beside it "
            "was counted as a picture")
