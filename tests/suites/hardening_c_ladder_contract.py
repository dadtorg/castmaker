""""""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from installer import checks, environment
from server import ladder

RENDERER_SPEC = next(spec for spec in ladder.STAGES if spec.id == "renderer")
STOCKED_SPEC = next(spec for spec in ladder.STAGES if spec.id == "stocked")

def _rows(*, renderer_status=checks.PASS, adapters_status=checks.PASS):
    return {
        "renderer": checks.Result("renderer", renderer_status, "renderer said so"),
        "adapters": checks.Result("adapters", adapters_status, "adapters said so"),
    }

class TestRentBlocked:
    def test_empty_when_the_release_is_qualified(self, monkeypatch):
        from farm.runpod import preflight

        monkeypatch.setattr(
            preflight, "release_row",
            lambda: preflight.Row("release", "Renderer release", preflight.PASS,
                                  "Rented renderer release 1 is qualified."))
        document = ladder.build({}, this_host="x")
        stage = next(s for s in document["stages"] if s["id"] == "renderer")
        assert stage["rent_blocked"] == ""

    def test_names_the_fail_summary_on_a_candidate_release(self, monkeypatch):
        from farm.runpod import preflight

        monkeypatch.setattr(
            preflight, "release_row",
            lambda: preflight.Row("release", "Renderer release", preflight.FAIL,
                                  "This Castmaker version's rented renderer has "
                                  "not passed release qualification yet."))
        document = ladder.build({}, this_host="x")
        stage = next(s for s in document["stages"] if s["id"] == "renderer")
        assert "not passed release qualification" in stage["rent_blocked"]

    def test_never_touches_a_provider(self, monkeypatch):
        """"""
        document = ladder.build({}, this_host="x")
        stage = next(s for s in document["stages"] if s["id"] == "renderer")
        assert isinstance(stage["rent_blocked"], str)

    def test_empty_off_the_renderer_stage(self):
        document = ladder.build({}, this_host="x")
        for stage in document["stages"]:
            if stage["id"] != "renderer":
                assert stage["rent_blocked"] == ""

class TestShadowedOnFields:
    def test_a_shadowed_key_is_named_on_its_own_field(self, monkeypatch):
        monkeypatch.setattr(
            environment, "shadowed_detail",
            lambda **_kw: {"RUNPOD_API_KEY": ["environment", ".env"]})
        drawn = ladder.fields_for(RENDERER_SPEC, {}, "rented")
        row = next(r for r in drawn if r["name"] == "RUNPOD_API_KEY")
        assert row["shadowed"] == ["environment", ".env"]

    def test_an_unshadowed_key_carries_an_empty_list(self, monkeypatch):
        monkeypatch.setattr(environment, "shadowed_detail", lambda **_kw: {})
        drawn = ladder.fields_for(RENDERER_SPEC, {}, "rented")
        for row in drawn:
            assert row["shadowed"] == []

    def test_never_carries_a_value_only_layer_names(self, monkeypatch):
        monkeypatch.setattr(
            environment, "shadowed_detail",
            lambda **_kw: {"RUNPOD_API_KEY": ["environment"]})
        drawn = ladder.fields_for(RENDERER_SPEC, {}, "rented")
        row = next(r for r in drawn if r["name"] == "RUNPOD_API_KEY")
        assert row["shadowed"] == ["environment"]
        assert all(layer in ("environment", ".env") for layer in row["shadowed"])

    def test_fields_for_still_works_with_no_rows_argument(self):
        """"""
        drawn = ladder.fields_for(RENDERER_SPEC, {}, ladder.DEFAULT_MODE)
        assert isinstance(drawn, list)

class TestFrameField:
    def test_empty_with_no_frames_directory(self, tmp_path, monkeypatch):
        from installer import runtime

        monkeypatch.setattr(runtime, "data_directory", lambda settings: tmp_path)
        document = ladder.build({}, this_host="x")
        first = next(s for s in document["stages"] if s["id"] == "first")
        assert first["frame"] == ""

    def test_the_newest_matching_frame_wins(self, tmp_path, monkeypatch):
        import os
        import time

        from installer import runtime

        frames = tmp_path / runtime.FRAMES
        frames.mkdir(parents=True)
        older = frames / "proof-rpg-aaaaaaaaaaaaaaaaaaaaaaaa.png"
        newer = frames / "proof-rpg-bbbbbbbbbbbbbbbbbbbbbbbb-deadbeef.png"
        older.write_bytes(b"\x89PNG")
        newer.write_bytes(b"\x89PNG")
        now = time.time()
        os.utime(older, (now - 100, now - 100))
        os.utime(newer, (now, now))
        monkeypatch.setattr(runtime, "data_directory", lambda settings: tmp_path)
        document = ladder.build({}, this_host="x")
        first = next(s for s in document["stages"] if s["id"] == "first")
        assert first["frame"] == newer.name

    def test_a_frame_from_a_different_path_never_counts(self, tmp_path, monkeypatch):
        """"""
        import os
        import time

        from installer import runtime

        frames = tmp_path / runtime.FRAMES
        frames.mkdir(parents=True)
        (frames / "proof-abc123456789.png").write_bytes(b"\x89PNG")
        monkeypatch.setattr(runtime, "data_directory", lambda settings: tmp_path)
        document = ladder.build({}, this_host="x")
        first = next(s for s in document["stages"] if s["id"] == "first")
        assert first["frame"] == ""

    def test_empty_off_stage_five(self, tmp_path, monkeypatch):
        from installer import runtime

        frames = tmp_path / runtime.FRAMES
        frames.mkdir(parents=True)
        (frames / "proof-rpg-aaaaaaaaaaaaaaaaaaaaaaaa.png").write_bytes(b"\x89PNG")
        monkeypatch.setattr(runtime, "data_directory", lambda settings: tmp_path)
        document = ladder.build({}, this_host="x")
        for stage in document["stages"]:
            if stage["id"] != "first":
                assert stage["frame"] == ""

class TestModelsDirField:
    def test_drawn_only_in_local_mode(self):
        local = ladder.fields_for(STOCKED_SPEC, {}, "local")
        rented = ladder.fields_for(STOCKED_SPEC, {}, "rented")
        assert any(row["name"] == "COMFY_MODELS_DIR" for row in local)
        assert not any(row["name"] == "COMFY_MODELS_DIR" for row in rented)

    def test_optional(self):
        row = next(r for r in ladder.fields_for(STOCKED_SPEC, {}, "local")
                  if r["name"] == "COMFY_MODELS_DIR")
        assert row["optional"] is True

    def test_needed_false_with_no_check_rows_at_all(self):
        row = next(r for r in ladder.fields_for(STOCKED_SPEC, {}, "local")
                  if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is False

    def test_needed_false_when_the_directory_is_already_set(self):
        rows = _rows()
        drawn = ladder.fields_for(STOCKED_SPEC, {"COMFY_MODELS_DIR": "/models"},
                                  "local", rows=rows)
        row = next(r for r in drawn if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is False

    def test_needed_false_when_the_renderer_itself_is_the_blocker(self):
        rows = _rows(renderer_status=checks.FAIL)
        drawn = ladder.fields_for(STOCKED_SPEC, {}, "local", rows=rows)
        row = next(r for r in drawn if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is False

    def test_needed_false_when_nothing_is_actually_missing(self, monkeypatch):
        from farm import comfy_setup

        monkeypatch.setattr(comfy_setup, "survey",
                            lambda settings: SimpleNamespace(offered=None))
        monkeypatch.setattr(comfy_setup, "prove_root",
                            lambda settings, offered: SimpleNamespace(proven=False))
        monkeypatch.setattr(comfy_setup, "plan",
                            lambda found, root, settings: SimpleNamespace(by_hand=[]))
        drawn = ladder.fields_for(STOCKED_SPEC, {}, "local", rows=_rows())
        row = next(r for r in drawn if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is False

    def test_needed_true_only_while_unset_renderer_up_and_something_missing(
            self, monkeypatch):
        from farm import comfy_setup

        file_by_hand = SimpleNamespace(
            gap=SimpleNamespace(want=SimpleNamespace(kind=comfy_setup.FILE)))
        monkeypatch.setattr(comfy_setup, "survey",
                            lambda settings: SimpleNamespace(offered=None))
        monkeypatch.setattr(comfy_setup, "prove_root",
                            lambda settings, offered: SimpleNamespace(proven=False))
        monkeypatch.setattr(comfy_setup, "plan",
                            lambda found, root, settings:
                                SimpleNamespace(by_hand=[file_by_hand]))
        drawn = ladder.fields_for(STOCKED_SPEC, {}, "local", rows=_rows())
        row = next(r for r in drawn if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is True

    def test_needed_false_when_by_hand_is_all_non_file_gaps(self, monkeypatch):
        """"""
        from farm import comfy_setup

        node_by_hand = SimpleNamespace(
            gap=SimpleNamespace(want=SimpleNamespace(kind=comfy_setup.NODE)))
        option_by_hand = SimpleNamespace(
            gap=SimpleNamespace(want=SimpleNamespace(kind=comfy_setup.OPTION)))
        monkeypatch.setattr(comfy_setup, "survey",
                            lambda settings: SimpleNamespace(offered=None))
        monkeypatch.setattr(comfy_setup, "prove_root",
                            lambda settings, offered: SimpleNamespace(proven=False))
        monkeypatch.setattr(
            comfy_setup, "plan",
            lambda found, root, settings:
                SimpleNamespace(by_hand=[node_by_hand, option_by_hand]))
        drawn = ladder.fields_for(STOCKED_SPEC, {}, "local", rows=_rows())
        row = next(r for r in drawn if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is False

    def test_needed_false_once_the_directory_is_proven(self, monkeypatch):
        from farm import comfy_setup

        monkeypatch.setattr(comfy_setup, "survey",
                            lambda settings: SimpleNamespace(offered=None))
        monkeypatch.setattr(comfy_setup, "prove_root",
                            lambda settings, offered: SimpleNamespace(proven=True))

        def forbidden(*_a, **_k):
            raise AssertionError("plan() should not be asked once the "
                                 "directory is already proven")
        monkeypatch.setattr(comfy_setup, "plan", forbidden)
        drawn = ladder.fields_for(STOCKED_SPEC, {}, "local", rows=_rows())
        row = next(r for r in drawn if r["name"] == "COMFY_MODELS_DIR")
        assert row["needed"] is False

class TestInstallActionsAreLocalOnly:
    def test_install_models_and_build_local_pack_absent_when_rented(self):
        actions = ladder._actions(STOCKED_SPEC, _rows(), mode="rented", settings={})
        ids = {one["id"] for one in actions}
        assert "install_models" not in ids
        assert "build_local_pack" not in ids

    def test_install_models_and_build_local_pack_absent_with_no_mode_chosen(self):
        actions = ladder._actions(STOCKED_SPEC, _rows(), mode="", settings={})
        ids = {one["id"] for one in actions}
        assert "install_models" not in ids
        assert "build_local_pack" not in ids

    def test_local_mode_offers_fix_it_for_me_instead(self, monkeypatch):
        from server import local_comfy

        monkeypatch.setattr(local_comfy, "assess", lambda settings: {"error": "ComfyUI did not answer."})
        actions = ladder._actions(STOCKED_SPEC, _rows(), mode="local", settings={})
        ids = {one["id"] for one in actions}
        assert "fix_comfy" in ids
        assert "install_models" not in ids and "build_local_pack" not in ids

class TestExposureRow:
    def test_present_and_warn_when_the_renderer_is_exposed(self, monkeypatch):
        from farm import comfy_setup

        monkeypatch.setattr(comfy_setup, "exposure",
                            lambda settings: "http://192.0.2.4:8188 is not on "
                                             "this machine and no COMFY_TOKEN "
                                             "is set.")
        document = ladder.build({"SETUP_RENDERER_MODE": "local"}, this_host="x")
        stage = next(s for s in document["stages"] if s["id"] == "renderer")
        row = next(r for r in stage["checks"] if r["id"] == "renderer.exposure")
        assert row["severity"] == "warn"
        assert "not on this machine" in row["value"]

    def test_absent_when_exposure_says_nothing(self, monkeypatch):
        from farm import comfy_setup

        monkeypatch.setattr(comfy_setup, "exposure", lambda settings: "")
        document = ladder.build({"SETUP_RENDERER_MODE": "local"}, this_host="x")
        stage = next(s for s in document["stages"] if s["id"] == "renderer")
        assert not any(r["id"] == "renderer.exposure" for r in stage["checks"])

    def test_never_drawn_on_the_rented_branch(self, monkeypatch):
        from farm import comfy_setup

        monkeypatch.setattr(comfy_setup, "exposure",
                            lambda settings: "this must never be seen here")

        def forbidden(settings):
            raise AssertionError("exposure() asked on the rented branch")
        monkeypatch.setattr(comfy_setup, "exposure", forbidden)
        
        ladder.build({"SETUP_RENDERER_MODE": "rented"}, this_host="x")

class TestWriterPlaceholder:
    def test_writer_url_names_the_openrouter_default(self):
        setting = ladder.setting("WRITER_URL")
        assert "openrouter" in setting.placeholder.lower()
        assert "openrouter.ai/api/v1" in setting.placeholder
        assert "Leave empty" in setting.placeholder

    def test_writer_model_and_key_placeholders_are_plain(self):
        model = ladder.setting("WRITER_MODEL")
        key = ladder.setting("WRITER_API_KEY")
        assert "openrouter" not in model.placeholder.lower()
        assert key.placeholder == ""

    def test_probe_writer_action_stays(self):
        writer_spec = next(spec for spec in ladder.STAGES if spec.id == "writer")
        actions = ladder._actions(writer_spec, _rows(), mode="", settings={})
        assert any(one["id"] == "probe_writer" for one in actions)

class TestKeepPodAction:
    def test_enabled_with_no_disabled_reason(self):
        actions = ladder._actions(RENDERER_SPEC, _rows(), mode="rented", settings={})
        keep = next(one for one in actions if one["id"] == "keep_pod")
        assert keep["enabled"] is True
        assert keep["disabled_reason"] == ""
        assert keep["kind"] == "lease"

    def test_absent_off_the_rented_branch(self):
        actions = ladder._actions(RENDERER_SPEC, _rows(), mode="local", settings={})
        assert not any(one["id"] == "keep_pod" for one in actions)

class TestStockedReadsTheManagedStore:
    def test_true_once_a_volume_is_recorded(self, tmp_path, monkeypatch):
        from installer.managed.store import ManagedStore

        ManagedStore.initialize(tmp_path).write_settings({"volume_id": "vol-1"})

        def forbidden(*_a, **_k):
            raise AssertionError("_stocked asked fleet.stocked() instead of "
                                 "the managed store")
        from farm.runpod import fleet
        monkeypatch.setattr(fleet, "stocked", forbidden)
        assert ladder._stocked({"FARM_DATA": str(tmp_path)}) is True

    def test_false_on_an_uninitialized_store(self, tmp_path):
        assert ladder._stocked({"FARM_DATA": str(tmp_path)}) is False

    def test_false_with_no_recorded_volume(self, tmp_path):
        from installer.managed.store import ManagedStore

        ManagedStore.initialize(tmp_path)
        assert ladder._stocked({"FARM_DATA": str(tmp_path)}) is False

    def test_a_bare_castden_named_volume_from_the_old_matcher_is_irrelevant(
            self, tmp_path):
        """"""
        from installer.managed.store import ManagedStore

        ManagedStore.initialize(tmp_path).write_settings(
            {"volume_id": "castden-abcdefgh-0123456789ab"})
        assert ladder._stocked({"FARM_DATA": str(tmp_path)}) is True
