""""""
from server import ladder, routes

def test_the_combined_task_is_a_spending_task_reported_as_the_rental():
    assert "set_up_renderer" in routes.TASK_KINDS
    assert "set_up_renderer" in routes.DANGER_KINDS
    assert routes.JOB_FOR["set_up_renderer"] == "provision"
    assert "setup" in routes.CHECKS

def test_the_ladder_offers_the_combined_action_where_renting_is_automated(monkeypatch):
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    action = ladder._setup_action({})
    assert (action["id"], action["kind"], action["danger"], action["enabled"]) == ("set_up_renderer", "task", True, True)

def test_setup_never_offers_a_start_on_a_disk_that_is_set_up(monkeypatch):
    from farm.runpod import managed_walk
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    monkeypatch.setattr(managed_walk, "already_set_up", lambda _settings: True)
    monkeypatch.setattr(ladder, "_machine_busy", lambda _settings: False)
    spec = next(s for s in ladder.STAGES if s.id == "renderer")
    ids = [a["id"] for a in ladder._actions(spec, {}, mode="rented", settings={})]
    assert not {"set_up_renderer", "rent_pod", "stock_drive"} & set(ids)
    assert ladder._setup_action({})["label"] == "Set up the renderer"

def test_a_set_up_disk_with_its_machine_off_is_the_settled_resting_state(monkeypatch, tmp_path):
    from farm.runpod import managed_walk
    from installer import checks
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    monkeypatch.setattr(managed_walk, "already_set_up", lambda _settings: True)
    monkeypatch.setattr(ladder, "_machine_busy", lambda _settings: False)
    monkeypatch.setattr(ladder, "_resting_said", lambda _settings: "Off, ready to start.")
    monkeypatch.setattr(ladder, "renderer_mode", lambda _settings: "rented")
    names = {name for spec in ladder.STAGES for name in spec.check_names}
    measured = [checks.Result(name=name, status=checks.FAIL if name in ("renderer", "adapters") else checks.PASS,
                              summary="the machine is off" if name in ("renderer", "adapters") else "fine")
                for name in sorted(names)]
    monkeypatch.setattr(checks, "run", lambda _settings: measured)
    built = ladder.build({"FARM_DATA": str(tmp_path)}, this_host="test")
    states = {one["id"]: one["state"] for one in built["stages"]}
    assert states["renderer"] == "done" and states["stocked"] == "done"
    renderer = next(one for one in built["stages"] if one["id"] == "renderer")
    stocked = next(one for one in built["stages"] if one["id"] == "stocked")
    assert renderer["headline"] == "Off, ready to start."
    assert "every model file" in stocked["headline"]
    assert "set_up_renderer" not in [a["id"] for a in renderer["actions"]]

def test_a_first_frame_that_cannot_render_is_reported_not_raised(monkeypatch):
    import server.setup_proof as proof
    monkeypatch.setattr(proof, "render", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("synthetic")))
    assert routes._first_frame({}) == {"ok": False, "error": "synthetic"}

def _writer(tmp_path, **more):
    return {"FARM_DATA": str(tmp_path), "WRITER_API_KEY": "key-one", **more}

def test_a_writer_is_untested_until_its_test_passes(tmp_path):
    from server.readiness import record_writer_test, writer_tested
    settings = _writer(tmp_path)
    assert not writer_tested(settings)
    record_writer_test(settings, True)
    assert writer_tested(settings)

def test_no_key_is_never_tested(tmp_path):
    from server.readiness import writer_tested
    assert not writer_tested({"FARM_DATA": str(tmp_path)})

def test_a_new_key_needs_its_own_test(tmp_path):
    from server.readiness import record_writer_test, writer_tested
    record_writer_test(_writer(tmp_path), True)
    assert not writer_tested(_writer(tmp_path, WRITER_API_KEY="key-two"))

def test_a_failed_test_withdraws_the_earlier_pass(tmp_path):
    from server.readiness import record_writer_test, writer_tested
    settings = _writer(tmp_path)
    record_writer_test(settings, True)
    record_writer_test(settings, False)
    assert not writer_tested(settings)

def test_a_pass_on_openrouter_survives_saving_the_default_model(tmp_path):
    from installer.connections import WRITER_MODEL_DEFAULT, WRITER_URL
    from server.readiness import record_writer_test, writer_tested
    record_writer_test(_writer(tmp_path), True)
    assert writer_tested(_writer(tmp_path, WRITER_URL=WRITER_URL, WRITER_MODEL=WRITER_MODEL_DEFAULT))

def test_a_writer_of_your_own_is_tested_with_its_own_model(tmp_path):
    from server.readiness import record_writer_test, writer_tested
    mine = _writer(tmp_path, WRITER_URL="http://127.0.0.1:9000/v1", WRITER_MODEL="mine")
    record_writer_test(mine, True)
    assert writer_tested(mine)
    assert not writer_tested({**mine, "WRITER_MODEL": "another"})

def test_a_damaged_record_counts_as_untested(tmp_path):
    from server.readiness import WRITER_TEST, record_writer_test, writer_tested
    settings = _writer(tmp_path)
    record_writer_test(settings, True)
    (tmp_path / "readiness" / WRITER_TEST).write_text("{", encoding="utf-8")
    assert not writer_tested(settings)

def test_the_record_holds_no_key(tmp_path):
    from server.readiness import WRITER_TEST, record_writer_test
    record_writer_test(_writer(tmp_path), True)
    assert "key-one" not in (tmp_path / "readiness" / WRITER_TEST).read_text(encoding="utf-8")

def test_the_combined_rental_waits_for_the_writer_test(tmp_path, monkeypatch):
    import pytest
    from server.readiness import record_writer_test
    monkeypatch.setattr(routes.environment, "load", lambda: _writer(tmp_path))
    with pytest.raises(routes.ApiError) as refused:
        routes._start_long("set_up_renderer")
    assert refused.value.detail["blocking"] == ["writer"]
    record_writer_test(_writer(tmp_path), True)
    from farm.runpod import jobs, preflight, simulate
    monkeypatch.setattr(simulate, "enabled", lambda _settings: True)
    monkeypatch.setattr(preflight, "local_refusals", lambda _settings: [])
    monkeypatch.setattr(jobs, "start", lambda *_args, **_kwargs: None)
    assert routes._start_long("set_up_renderer")["started"] is True

def _rental(tmp_path, monkeypatch, *, set_up):
    from farm.runpod import jobs, managed_preflight, managed_walk, preflight, simulate
    from server.readiness import record_writer_test
    settings = _writer(tmp_path)
    record_writer_test(settings, True)
    monkeypatch.setattr(routes.environment, "load", lambda: settings)
    monkeypatch.setattr(simulate, "enabled", lambda _settings: False)
    monkeypatch.setattr(preflight, "run", lambda _settings: type("Report", (), {"ready": True, "blocking": []})())
    monkeypatch.setattr(managed_preflight, "foreign_volume_ids", lambda _settings: [])
    monkeypatch.setattr(managed_walk, "already_set_up", lambda _settings: set_up)
    started, ran = {}, []
    monkeypatch.setattr(jobs, "start", lambda _job, work, steps: started.update(work=work, steps=steps))
    monkeypatch.setattr(managed_walk, "stock", lambda *_args, **_kwargs: ran.append("stock") or {})
    monkeypatch.setattr(managed_walk, "run", lambda *_args, **_kwargs: ran.append("rent") or {})
    monkeypatch.setattr(routes, "_first_frame", lambda *_args, **_kwargs: ran.append("first frame") or {"ok": True})
    routes._start_long("set_up_renderer")
    started["work"](type("Progress", (), {"say": lambda self, _message: None})())
    return started["steps"], ran

def test_a_restart_only_rents_with_no_disk_pass_and_no_test_render(tmp_path, monkeypatch):
    from farm.runpod import managed_walk
    steps, ran = _rental(tmp_path, monkeypatch, set_up=True)
    assert ran == ["rent"]
    assert steps == managed_walk.steps()

def test_a_first_setup_still_fills_the_disk_rents_and_proves_a_frame(tmp_path, monkeypatch):
    from farm.runpod import managed_walk
    steps, ran = _rental(tmp_path, monkeypatch, set_up=False)
    assert ran == ["stock", "rent", "first frame"]
    assert steps == managed_walk.stock_steps() + managed_walk.steps() + 1

def test_a_later_rental_does_not_ask_for_the_writer_test(tmp_path, monkeypatch):
    from farm.runpod import jobs, preflight, simulate
    monkeypatch.setattr(routes.environment, "load", lambda: _writer(tmp_path))
    monkeypatch.setattr(simulate, "enabled", lambda _settings: True)
    monkeypatch.setattr(preflight, "local_refusals", lambda _settings: [])
    monkeypatch.setattr(jobs, "start", lambda *_args, **_kwargs: None)
    assert routes._start_long("rent_pod")["started"] is True

def test_the_plan_names_the_missing_writer_test(tmp_path, monkeypatch):
    from farm.runpod import preflight
    from server.readiness import record_writer_test
    empty = preflight.Report(rows=[], completed=True)
    monkeypatch.setattr(preflight, "disk_check", lambda _settings: empty)
    monkeypatch.setattr(preflight, "machine_check", lambda _settings: empty)
    report = routes._setup_check(_writer(tmp_path))
    assert not report.ready and report.blocking[0].id == "writer"
    record_writer_test(_writer(tmp_path), True)
    assert routes._setup_check(_writer(tmp_path)).ready

def _probe(tmp_path, monkeypatch, *, answered):
    from installer import checks
    from server import readiness
    monkeypatch.setattr(routes.environment, "load", lambda: _writer(tmp_path))
    monkeypatch.setattr(routes, "get_json", lambda *_args, **_kwargs: (
        {"data": [{"id": wire} for wire in readiness.WRITER_ROUTE_WIRES]}, None))
    monkeypatch.setattr(routes.checks, "check_writer", lambda _settings: checks.Result("writer", checks.PASS, "listed"))
    row = {"model": "m", "wire": "w", "hosts": [], "zdr": True, "ok": answered, "host": "h", "error": "no credit"}
    monkeypatch.setattr(readiness, "writer_answers", lambda *_args, **_kwargs: [row])
    return routes.probe_writer({}, None)

def test_the_test_records_a_pass_with_a_key_and_no_saved_address(tmp_path, monkeypatch):
    from server.readiness import writer_tested
    assert _probe(tmp_path, monkeypatch, answered=True)["ok"] is True
    assert writer_tested(_writer(tmp_path))

def test_a_listing_alone_is_not_a_pass(tmp_path, monkeypatch):
    from server.readiness import writer_tested
    answer = _probe(tmp_path, monkeypatch, answered=False)
    assert answer["ok"] is False and "no credit" in answer["error"]
    assert not writer_tested(_writer(tmp_path))

def test_testing_with_no_key_says_to_add_one(tmp_path, monkeypatch):
    monkeypatch.setattr(routes.environment, "load", lambda: {"FARM_DATA": str(tmp_path)})
    answer = routes.probe_writer({}, None)
    assert answer["ok"] is False and "Add your OpenRouter key" in answer["error"]

def test_a_start_while_the_machine_answers_rents_nothing(tmp_path, monkeypatch):
    import pytest
    from farm.runpod import jobs, managed_control, preflight, simulate
    from server.readiness import record_writer_test
    settings = _writer(tmp_path)
    record_writer_test(settings, True)
    monkeypatch.setattr(routes.environment, "load", lambda: settings)
    monkeypatch.setattr(simulate, "enabled", lambda _settings: False)
    monkeypatch.setattr(managed_control, "machine_answers", lambda _settings, **_kwargs: True)
    monkeypatch.setattr(preflight, "run", lambda _settings: (_ for _ in ()).throw(AssertionError("no rental is planned")))
    monkeypatch.setattr(jobs, "start", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("no job starts")))
    for kind in ("set_up_renderer", "rent_pod"):
        with pytest.raises(routes.ApiError) as raised:
            routes._start_long(kind)
        assert "already running" in str(raised.value.message if hasattr(raised.value, "message") else raised.value)


def _described(**over):
    from server import machine_state
    base = dict(pod={"asked": True}, job=None, up=False, set_up=True, has_key=True, local=False, work={}, now=0.0)
    base.update(over)
    return machine_state.describe(**base)


def test_the_pill_offers_start_only_when_the_machine_is_known_to_be_off():
    assert _described()["can_start"] is True
    assert _described(up=True)["can_start"] is False
    assert _described(pod={"asked": False})["can_start"] is False


def test_setup_hides_every_paid_start_while_a_machine_is_busy(monkeypatch):
    monkeypatch.setattr(ladder, "renting_automated", lambda: True)
    spec = next(s for s in ladder.STAGES if s.id == "renderer")
    monkeypatch.setattr(ladder, "_machine_busy", lambda _settings: True)
    ids = [a["id"] for a in ladder._actions(spec, {}, mode="rented", settings={})]
    assert not {"set_up_renderer", "rent_pod", "stock_drive"} & set(ids)
    assert "keep_pod" in ids
