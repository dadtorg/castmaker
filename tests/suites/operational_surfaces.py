""""""
from __future__ import annotations

import contextlib
import io
import json
import os
import re
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from types import SimpleNamespace

from installer import checks, environment, probe, runtime, setup
from server import ladder
from installer.__main__ import main as installer_main

class Service:
    """"""

    def __init__(self, routes: dict[str, tuple[int, object]]):
        self.routes = routes
        self.seen: list[tuple[str, str]] = []
        service = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):                                    # noqa: N802
                service.seen.append((self.path, self.headers.get("Authorization", "")))
                status, payload = service.routes.get(self.path, (404, {"error": "no route"}))
                body = json.dumps(payload).encode("utf-8") if payload is not None else b"not json"
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):                        # noqa: A003
                """"""

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> str:
        self.thread.start()
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

def comfy_object_info(checkpoints: list[str], adapters: list[str]) -> dict:
    """"""
    return {
        "CheckpointLoaderSimple": {"input": {"required": {"ckpt_name": [checkpoints, {}]}}},
        "LoraLoader": {"input": {"required": {"lora_name": [adapters, {}]}}},
    }

COMFY_STATS = {
    "system": {"comfyui_version": "0.3.40", "python_version": "3.11.9"},
    "devices": [{"name": "NVIDIA GeForce RTX 4090", "vram_total": 25769803776}],
}

def bank(*recipes: dict) -> dict:
    return {"kind": "recipe_pack", "format": 1, "recipes": list(recipes)}

@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """"""
    directory = tmp_path / "runtime"
    directory.mkdir()
    return directory

def settings_for(data_dir: Path, **overrides) -> dict[str, str]:
    values = {
        "FARM_DATA": str(data_dir),
        "FARM_TOKEN": "a-token",
        "WRITER_URL": "http://127.0.0.1:9",
        "WRITER_MODEL": "a-model",
        "WRITER_API_KEY": "a-key",
    }
    values.update(overrides)
    return values

def stamped_database(path: Path, stamp: int) -> None:
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE actors (id TEXT PRIMARY KEY)")
    connection.execute(f"PRAGMA user_version = {stamp}")
    connection.commit()
    connection.close()

def migrations_at(root: Path, highest: int) -> Path:
    directory = root / "migrations"
    directory.mkdir()
    for number in range(1, highest + 1):
        (directory / f"{number:03d}_step.sql").write_text("SELECT 1;\n", encoding="utf-8")
    return directory

class TestEveryFailureCarriesARemedy:
    """"""

    def test_a_run_against_a_bare_machine_still_remedies_everything(self, data_dir):
        results = checks.run(settings_for(data_dir))
        assert results, "the run produced no checks at all"
        for result in results:
            if result.status == checks.FAIL:
                assert result.remedy, f"{result.name} failed without a remedy"
            if result.status == checks.PASS:
                assert not result.remedy, f"{result.name} passed but printed a remedy"

    def test_a_remedy_names_something_the_operator_can_act_on(self, data_dir):
        """"""
        labelled = [setting.label.lower() for setting in ladder.SETTINGS]
        assert labelled, "no settings at all: this test would pass vacuously"
        concrete = re.compile(r"\b[A-Z][A-Z0-9_]{3,}\b|[/\\]\S")

        for result in checks.run(settings_for(data_dir)):
            if result.status != checks.FAIL:
                continue
            text = " ".join(result.remedy)
            names_setting = any(label in text.lower() for label in labelled)
            assert concrete.search(text) or names_setting, (
                f"{result.name} failed with a remedy that names no variable, no "
                f"path and no setting, so it describes the problem without "
                f"giving the operator anything to act on:\n{text}"
            )

    def test_nothing_printed_needs_more_than_ascii(self, data_dir, tmp_path, monkeypatch):
        """"""
        monkeypatch.setattr(checks, "RECIPE_BANK", tmp_path / "recipes.json")
        checks.RECIPE_BANK.write_text(json.dumps(bank({
            "id": "rpg-core",
            "base": "present.safetensors",
            "loras": [["tuned.safetensors", 0.7]],
        })), encoding="utf-8")
        routes = {
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info(["present.safetensors"], [])),
        }
        with Service(routes) as url:
            printable = [
                checks.report(checks.run(settings_for(data_dir, COMFY_URL=url))),
                checks.report([checks.check_adapters(
                    checks.Renderer(url=url, token="", timeout=5.0))]),
                environment.refusal(list(environment.REQUIRED)),
            ]
        for text in printable:
            text.encode("ascii")     

    def test_the_report_prints_every_row_and_its_remedy(self, data_dir):
        results = checks.run(settings_for(data_dir))
        text = checks.report(results)
        for result in results:
            assert result.summary in text
            for line in result.remedy:
                assert line in text

class TestNothingIsWrittenByLooking:
    """"""

    def test_a_run_creates_nothing_in_the_runtime_directory(self, data_dir):
        checks.run(settings_for(data_dir))
        assert list(data_dir.iterdir()) == [], (
            "a check left something behind in the directory it was inspecting"
        )

    def test_a_run_does_not_create_the_database_it_reports_missing(self, data_dir, monkeypatch):
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(data_dir.parent, 3))
        result = checks.check_database(settings_for(data_dir))
        assert result.status == checks.FAIL
        assert not (data_dir / runtime.LIBRARY_DB).exists(), (
            "the check created the database whose absence it was reporting"
        )

    def test_the_write_probe_does_not_survive_the_check(self, data_dir):
        assert checks.check_runtime_directory(settings_for(data_dir)).status == checks.PASS
        assert list(data_dir.iterdir()) == [], "the writability probe was left on disk"

class TestPython:
    def test_an_old_interpreter_names_both_versions(self, monkeypatch):
        monkeypatch.setattr(checks, "REQUIRED_PYTHON", (99, 0))
        result = checks.check_python()
        assert result.status == checks.FAIL
        assert "99.0" in result.summary, "the required version is not named"
        assert ".".join(str(p) for p in sys.version_info[:3]) in result.summary

    def test_this_interpreter_passes_and_names_itself(self):
        result = checks.check_python()
        assert result.status == checks.PASS
        assert sys.executable in result.summary

class TestDependencies:
    def test_a_missing_one_names_the_exact_install_command(self, monkeypatch, tmp_path):
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        monkeypatch.setattr(
            checks, "_declared_dependencies", lambda: ["fastapi", "notinstalledanywhere"]
        )
        result = checks.check_dependencies()
        assert result.status == checks.FAIL
        assert "notinstalledanywhere" in result.summary
        remedy = " ".join(result.remedy)
        assert "pip install -e ." in remedy
        assert sys.executable in remedy, (
            "the remedy did not name which interpreter to install into, which is "
            "the whole failure it exists to prevent"
        )

    def test_an_import_name_that_differs_is_read_rather_than_guessed(
        self, monkeypatch, tmp_path
    ):
        """"""
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        monkeypatch.setattr(checks, "_declared_dependencies", lambda: ["pillow"])
        assert checks._installed_modules()[checks._normalised("pillow")] == ["PIL"]
        assert checks.check_dependencies().status == checks.PASS

    @pytest.mark.parametrize("written,normalised", [
        ("sse-starlette", "sse-starlette"),
        ("sse_starlette", "sse-starlette"),
        ("Pillow", "pillow"),
        ("uvicorn", "uvicorn"),
    ])
    def test_a_distribution_name_is_matched_however_it_is_spelled(
        self, written, normalised
    ):
        assert checks._normalised(written) == normalised

    def test_an_empty_dependency_list_is_a_failure_not_a_pass(self, monkeypatch, tmp_path):
        """"""
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        monkeypatch.setattr(checks, "_declared_dependencies", lambda: [])
        assert checks.check_dependencies().status == checks.FAIL

    def test_the_browser_half_is_checked_too(self, monkeypatch, tmp_path):
        """"""
        web = tmp_path / "web"
        web.mkdir()
        (web / "package.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(checks, "WEB", web)
        result = checks.check_dependencies()
        assert result.status == checks.FAIL
        assert "npm install" in " ".join(result.remedy)

    def test_a_stale_install_is_caught_by_the_manifest_being_newer(
        self, monkeypatch, tmp_path
    ):
        """"""
        web = tmp_path / "web"
        (web / "node_modules").mkdir(parents=True)
        manifest = web / "package.json"
        manifest.write_text("{}", encoding="utf-8")
        later = (web / "node_modules").stat().st_mtime + 3600
        os.utime(manifest, (later, later))
        monkeypatch.setattr(checks, "WEB", web)
        result = checks.check_dependencies()
        assert result.status == checks.FAIL
        assert "package.json" in result.summary or "package.json" in " ".join(result.remedy)

    def test_an_optional_compiled_accelerator_is_not_a_broken_install(self):
        """"""
        assert checks._public(["_yaml", "yaml"]) == ["yaml"]
        assert checks._public(["PIL"]) == ["PIL"]

    def test_a_distribution_of_only_private_modules_still_gets_tested(self):
        """"""
        assert checks._public(["_everything"]) == ["_everything"]

    def test_no_browser_application_is_not_a_failure(self, monkeypatch, tmp_path):
        """"""
        monkeypatch.setattr(checks, "WEB", tmp_path / "absent")
        checks.forget_installed_modules()
        assert checks.check_dependencies().status == checks.PASS

class TestRuntimeDirectory:
    def test_a_directory_inside_the_checkout_is_refused(self, monkeypatch, tmp_path):
        inside = checks.ROOT / "runtime-state"
        result = checks.check_runtime_directory({"FARM_DATA": str(inside)})
        assert result.status == checks.FAIL
        remedy = " ".join(result.remedy)
        assert "sync" in remedy and "-wal" in remedy, (
            "the remedy did not say why, and this is the rule an operator is "
            "most likely to talk themselves out of"
        )
        assert not inside.exists(), "the check created the path it was refusing"

    def test_a_missing_directory_names_the_command_that_creates_it(self, tmp_path):
        absent = tmp_path / "never-created"
        result = checks.check_runtime_directory({"FARM_DATA": str(absent)})
        assert result.status == checks.FAIL
        assert "python3 -m installer" in " ".join(result.remedy)
        assert not absent.exists()

    def test_a_file_where_the_directory_belongs_is_refused(self, tmp_path):
        blocker = tmp_path / "not-a-directory"
        blocker.write_text("", encoding="utf-8")
        result = checks.check_runtime_directory({"FARM_DATA": str(blocker)})
        assert result.status == checks.FAIL
        assert "not a directory" in result.summary

    def test_windows_without_localappdata_refuses_rather_than_guessing(self, monkeypatch):
        """"""
        monkeypatch.setattr(runtime, "os", SimpleNamespace(name="nt"))
        monkeypatch.setattr(runtime.sys, "platform", "win32")
        with pytest.raises(runtime.RuntimeLocationError) as caught:
            runtime.default_directory({})
        assert "FARM_DATA" in str(caught.value)

class TestDatabase:
    def test_a_checkout_without_migrations_cannot_clear_a_database(self, data_dir, monkeypatch):
        """"""
        monkeypatch.setattr(checks, "MIGRATIONS", data_dir.parent / "no-migrations-here")
        database = data_dir / runtime.LIBRARY_DB
        stamped_database(database, 5)
        before = database.read_bytes()

        result = checks.check_database(settings_for(data_dir))

        assert database.read_bytes() == before, (
            "the database was touched by a check that had no schema to check "
            "it against"
        )
        assert result.status != checks.PASS, (
            "reported as verified when nothing was verified"
        )
        assert result.remedy, "a non-passing row with no remedy is a dead end"

    def test_a_database_behind_this_build_names_both_numbers(self, data_dir, monkeypatch):
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(data_dir.parent, 5))
        stamped_database(data_dir / runtime.LIBRARY_DB, 3)
        result = checks.check_database(settings_for(data_dir))
        assert result.status == checks.FAIL
        assert "stamp 3" in result.summary and "build 5" in result.summary
        assert "python3 -m installer" in " ".join(result.remedy)

    def test_a_database_ahead_of_this_build_does_not_say_run_setup(self, data_dir, monkeypatch):
        """"""
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(data_dir.parent, 2))
        stamped_database(data_dir / runtime.LIBRARY_DB, 9)
        result = checks.check_database(settings_for(data_dir))
        assert result.status == checks.FAIL
        remedy = " ".join(result.remedy)
        assert "Update the checkout" in remedy
        assert "python3 -m installer" not in remedy

    def test_an_unstamped_database_with_tables_is_refused(self, data_dir, monkeypatch):
        """"""
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(data_dir.parent, 4))
        stamped_database(data_dir / runtime.LIBRARY_DB, 0)
        result = checks.check_database(settings_for(data_dir))
        assert result.status == checks.FAIL
        assert "no schema stamp" in result.summary

    def test_a_matching_stamp_passes(self, data_dir, monkeypatch):
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(data_dir.parent, 4))
        stamped_database(data_dir / runtime.LIBRARY_DB, 4)
        assert checks.check_database(settings_for(data_dir)).status == checks.PASS

    def test_a_directory_name_with_uri_punctuation_is_still_found(self, tmp_path, monkeypatch):
        """"""
        awkward = tmp_path / "my renders #2"
        awkward.mkdir()
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(tmp_path, 2))
        stamped_database(awkward / runtime.LIBRARY_DB, 2)
        result = checks.check_database(settings_for(awkward))
        assert result.status == checks.PASS, result.summary

    def test_something_that_is_not_a_database_is_refused(self, data_dir, monkeypatch):
        monkeypatch.setattr(checks, "MIGRATIONS", migrations_at(data_dir.parent, 1))
        (data_dir / runtime.LIBRARY_DB).write_text("not a database\n", encoding="utf-8")
        assert checks.check_database(settings_for(data_dir)).status == checks.FAIL

class TestRenderer:
    """"""

    def test_an_unreachable_renderer_names_the_address_and_what_to_set(self, data_dir):
        renderer = checks.Renderer(url="http://127.0.0.1:9", token="", timeout=2.0)
        result = checks.check_renderer(settings_for(data_dir), renderer)
        assert result.status == checks.FAIL
        assert "http://127.0.0.1:9" in result.summary
        assert "renderer address" in " ".join(result.remedy).lower(), (
            "the remedy does not say which setting to change"
        )
        assert "COMFY_URL" in result.detail, (
            "the variable is not findable anywhere, so a terminal reader is stuck"
        )

    def test_a_login_in_front_of_it_says_to_set_the_token(self, data_dir):
        with Service({"/system_stats": (401, {"detail": "Unauthorized"})}) as url:
            renderer = checks.Renderer(url=url, token="", timeout=5.0)
            result = checks.check_renderer(settings_for(data_dir), renderer)
        assert result.status == checks.FAIL
        assert "renderer token" in " ".join(result.remedy).lower()
        assert "COMFY_TOKEN" in result.detail

    def test_a_remedy_never_sends_somebody_to_a_file_they_can_edit_on_screen(
            self, data_dir):
        """"""
        renderer = checks.Renderer(url="http://127.0.0.1:9", token="", timeout=2.0)
        remedy = " ".join(checks.check_renderer(settings_for(data_dir), renderer).remedy)
        assert ".env" not in remedy, remedy

    def test_a_healthy_renderer_reports_its_available_models(self, data_dir):
        routes = {
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info(["realism.safetensors"], ["a.safetensors"])),
        }
        with Service(routes) as url:
            renderer = checks.Renderer(url=url, token="", timeout=5.0)
            result = checks.check_renderer(settings_for(data_dir), renderer)
        assert result.status == checks.PASS
        assert "realism.safetensors" in result.summary
        assert "1 adapter" in result.summary

    def test_a_configured_token_reaches_the_renderer_as_a_bearer_header(self, data_dir):
        """"""
        service = Service({
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info([], [])),
        })
        with service as url:
            renderer = checks.Renderer(url=url, token="secret-token", timeout=5.0)
            checks.check_renderer(settings_for(data_dir), renderer)
        assert [header for _, header in service.seen] == [
            "Bearer secret-token", "Bearer secret-token",
        ]

    def test_a_down_renderer_is_asked_once_not_once_per_check(self, data_dir):
        """"""
        renderer = checks.Renderer(url="http://127.0.0.1:9", token="", timeout=2.0)
        attempts = []
        original = checks.get_json

        def counted(url, **kwargs):
            attempts.append(url)
            return original(url, **kwargs)

        checks.get_json = counted
        try:
            checks.check_renderer(settings_for(data_dir), renderer)
            checks.check_adapters(renderer)
        finally:
            checks.get_json = original
        assert len(attempts) == 1, f"the renderer was asked {len(attempts)} times"

class TestAdapters:
    def test_a_missing_base_checkpoint_is_a_failure(self, tmp_path, monkeypatch):
        monkeypatch.setattr(checks, "RECIPE_BANK", tmp_path / "recipes.json")
        checks.RECIPE_BANK.write_text(json.dumps(bank(
            {"id": "rpg-core", "base": "absent.safetensors", "loras": []}
        )), encoding="utf-8")
        routes = {
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info(["present.safetensors"], [])),
        }
        with Service(routes) as url:
            result = checks.check_adapters(checks.Renderer(url=url, token="", timeout=5.0))
        assert result.status == checks.FAIL, "a recipe that renders nothing was not a failure"
        assert "rpg-core needs absent.safetensors" in " ".join(result.remedy)

    def test_an_unfilled_adapter_slot_is_a_note_and_not_a_failure(self, tmp_path, monkeypatch):
        """"""
        monkeypatch.setattr(checks, "RECIPE_BANK", tmp_path / "recipes.json")
        checks.RECIPE_BANK.write_text(json.dumps(bank({
            "id": "rpg-core",
            "base": "present.safetensors",
            "loras": [["tuned.safetensors", 0.7]],
        })), encoding="utf-8")
        routes = {
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info(["present.safetensors"], [])),
        }
        with Service(routes) as url:
            result = checks.check_adapters(checks.Renderer(url=url, token="", timeout=5.0))
        assert result.status == checks.NOTE
        remedy = " ".join(result.remedy)
        assert "rpg-core -> tuned.safetensors" in remedy, "the empty slot was not named"
        assert ".local.json" in remedy, "the remedy did not say a pack fills it"

    def test_a_note_does_not_fail_the_command(self):
        """"""
        note = checks.Result("adapters", checks.NOTE, "one slot unfilled", ("fill it",))
        passed = checks.Result("python", checks.PASS, "fine")
        failed = checks.Result("renderer", checks.FAIL, "down", ("start it",))
        assert checks.exit_code([passed, note]) == 0
        assert checks.exit_code([passed, note, failed]) == 1

    def test_every_named_file_present_passes(self, tmp_path, monkeypatch):
        monkeypatch.setattr(checks, "RECIPE_BANK", tmp_path / "recipes.json")
        checks.RECIPE_BANK.write_text(json.dumps(bank({
            "id": "rpg-core",
            "base": "present.safetensors",
            "loras": [["tuned.safetensors", 0.7]],
        })), encoding="utf-8")
        routes = {
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info(
                ["present.safetensors"], ["tuned.safetensors"])),
        }
        with Service(routes) as url:
            result = checks.check_adapters(checks.Renderer(url=url, token="", timeout=5.0))
        assert result.status == checks.PASS

    def test_a_renderer_that_did_not_answer_is_not_reported_as_all_present(
        self, tmp_path, monkeypatch
    ):
        """"""
        monkeypatch.setattr(checks, "RECIPE_BANK", tmp_path / "recipes.json")
        checks.RECIPE_BANK.write_text(json.dumps(bank({
            "id": "rpg-core", "base": "absent.safetensors", "loras": [],
        })), encoding="utf-8")
        renderer = checks.Renderer(url="http://127.0.0.1:9", token="", timeout=2.0)
        result = checks.check_adapters(renderer)

        assert result.status != checks.PASS
        assert result.status == checks.NOTE
        assert "did not answer" in result.summary

    def test_a_bank_that_cannot_be_parsed_is_a_failure(self, tmp_path, monkeypatch):
        monkeypatch.setattr(checks, "RECIPE_BANK", tmp_path / "recipes.json")
        checks.RECIPE_BANK.write_text("{ this is not json", encoding="utf-8")
        renderer = checks.Renderer(url="http://127.0.0.1:9", token="", timeout=2.0)
        assert checks.check_adapters(renderer).status == checks.FAIL

class TestWriter:
    def test_an_unreachable_writer_names_both_variables(self, data_dir):
        result = checks.check_writer(settings_for(data_dir))
        assert result.status == checks.FAIL
        remedy = " ".join(result.remedy)
        assert "WRITER_URL" in remedy and "WRITER_MODEL" in remedy

    def test_a_model_the_endpoint_does_not_serve_is_refused(self, data_dir):
        listing = {"data": [{"id": "another-model"}, {"id": "a-third"}]}
        with Service({"/models": (200, listing)}) as url:
            result = checks.check_writer(settings_for(data_dir, WRITER_URL=url))
        assert result.status == checks.FAIL
        assert "a-model" in result.summary
        assert "another-model" in " ".join(result.remedy), "it did not say what IS served"

    def test_an_endpoint_listing_nothing_is_refused_rather_than_assumed(self, data_dir):
        with Service({"/models": (200, {"data": []})}) as url:
            result = checks.check_writer(settings_for(data_dir, WRITER_URL=url))
        assert result.status == checks.FAIL
        assert "without listing any model" in result.summary

    def test_a_served_model_passes(self, data_dir):
        listing = {"data": [{"id": "a-model"}]}
        with Service({"/models": (200, listing)}) as url:
            result = checks.check_writer(settings_for(data_dir, WRITER_URL=url))
        assert result.status == checks.PASS

    def test_the_api_key_is_sent_as_a_bearer_token(self, data_dir):
        service = Service({"/models": (200, {"data": [{"id": "a-model"}]})})
        with service as url:
            checks.check_writer(settings_for(data_dir, WRITER_URL=url, WRITER_API_KEY="k-123"))
        assert service.seen == [("/models", "Bearer k-123")]

class TestAMissingCredentialNeverGatesTheChecks:
    """"""

    def test_every_check_runs_even_with_nothing_configured(self, monkeypatch, capsys):
        """"""
        monkeypatch.setattr(environment, "load", lambda **kwargs: {})
        ran: list[bool] = []

        def record(settings):
            ran.append(True)
            return []

        monkeypatch.setattr(checks, "run", record)
        checks.main()
        assert ran, (
            "the checker refused before a single check ran, so an operator with "
            "an empty .env learns nothing about their machine"
        )

    def test_every_missing_name_is_reported_at_once(self):
        """"""
        assert environment.missing({}) == list(environment.REQUIRED)

    def test_a_variable_set_to_nothing_counts_as_unset(self):
        """"""
        assert environment.missing({name: "   " for name in environment.REQUIRED}) == list(
            environment.REQUIRED
        )

    def test_no_check_summary_mentions_a_missing_credential(self, data_dir):
        for result in checks.run(settings_for(data_dir)):
            assert "API_KEY" not in result.summary
            assert "FARM_TOKEN" not in result.summary

class TestConfigurationPrecedence:
    """"""

    def test_the_process_environment_wins_over_the_file(self, tmp_path, monkeypatch):
        env_file = tmp_path / ".env"
        env_file.write_text("FARM_TOKEN=from-the-file\n", encoding="utf-8")
        monkeypatch.setenv("FARM_TOKEN", "from-the-shell")
        assert environment.load(env_file=env_file)["FARM_TOKEN"] == "from-the-shell"

    def test_the_file_fills_what_the_shell_left_empty(self, tmp_path, monkeypatch):
        env_file = tmp_path / ".env"
        env_file.write_text("WRITER_MODEL=from-the-file\n", encoding="utf-8")
        monkeypatch.delenv("WRITER_MODEL", raising=False)
        assert environment.load(env_file=env_file)["WRITER_MODEL"] == "from-the-file"

    def test_an_exported_line_is_read_as_the_variable_it_names(self, tmp_path, monkeypatch):
        """"""
        env_file = tmp_path / ".env"
        env_file.write_text('export WRITER_MODEL="quoted-value"\n', encoding="utf-8")
        monkeypatch.delenv("WRITER_MODEL", raising=False)
        assert environment.load(env_file=env_file)["WRITER_MODEL"] == "quoted-value"

    def test_a_tuning_value_has_a_default_and_a_required_one_does_not(self):
        assert environment.value({}, "COMFY_URL", default="http://x") == "http://x"
        with pytest.raises(environment.ConfigError) as caught:
            environment.require({}, "WRITER_MODEL")
        assert "WRITER_MODEL" in str(caught.value)

class FakeShell:
    """"""

    def __init__(self, answers: dict[str, tuple[int, list[str]]] | None = None):
        self.answers = answers or {}
        self.seen: list[tuple[str, ...]] = []

        self.directories: list[Path | None] = []

    def __call__(self, command, narrator, cwd=None):
        command = tuple(command)
        self.seen.append(command)
        self.directories.append(cwd)
        for prefix, answer in self.answers.items():
            if " ".join(command).startswith(prefix):
                return answer
        return 0, []

    def directory_for(self, prefix: str):
        """"""
        for command, cwd in zip(self.seen, self.directories):
            if " ".join(command).startswith(prefix):
                return cwd
        raise AssertionError(f"no command starting {prefix!r} was run")

@pytest.fixture
def quiet():
    return setup.Narrator(io.StringIO())

@pytest.fixture
def checkout(tmp_path, monkeypatch):
    """"""
    root = tmp_path / "checkout"
    (root / "web").mkdir(parents=True)
    (root / ".env.example").write_text(
        "FARM_TOKEN=\nWRITER_URL=\nWRITER_MODEL=\nWRITER_API_KEY=\n", encoding="utf-8"
    )
    monkeypatch.setattr(setup, "ROOT", root)

    monkeypatch.setattr(setup, "WEB", root / "web")
    monkeypatch.setattr(checks, "WEB", root / "web")
    monkeypatch.setattr(setup, "MIGRATIONS", root / "migrations")
    monkeypatch.setattr(environment, "ENV_FILE", root / ".env")
    monkeypatch.setattr(environment, "ENV_TEMPLATE", root / ".env.example")
    return root

class TestMigrationsAreAppliedOnceAndInOrder:
    """"""

    def test_they_run_in_number_order_and_stamp_as_they_go(self, tmp_path):
        directory = tmp_path / "migrations"
        directory.mkdir()
        (directory / "002_second.sql").write_text(
            "ALTER TABLE actors ADD COLUMN soul TEXT;", encoding="utf-8")
        (directory / "001_init.sql").write_text(
            "CREATE TABLE actors (id TEXT PRIMARY KEY);", encoding="utf-8")

        result = setup.migrate(tmp_path / "library.db", directory)

        assert result.applied == ("001_init.sql", "002_second.sql")
        assert result.stamp == 2
        connection = sqlite3.connect(tmp_path / "library.db")
        columns = {row[1] for row in connection.execute("PRAGMA table_info(actors)")}
        connection.close()
        assert columns == {"id", "soul"}

    def test_a_second_run_applies_nothing(self, tmp_path):
        directory = tmp_path / "migrations"
        directory.mkdir()
        (directory / "001_init.sql").write_text(
            "CREATE TABLE actors (id TEXT PRIMARY KEY);", encoding="utf-8")
        database = tmp_path / "library.db"
        setup.migrate(database, directory)
        again = setup.migrate(database, directory)
        assert again.applied == ()
        assert again.stamp == 1

    def test_a_failing_migration_leaves_neither_the_change_nor_the_stamp(self, tmp_path):
        """"""
        directory = tmp_path / "migrations"
        directory.mkdir()
        (directory / "001_init.sql").write_text(
            "CREATE TABLE actors (id TEXT PRIMARY KEY);", encoding="utf-8")
        (directory / "002_broken.sql").write_text(
            "CREATE TABLE costumes (id TEXT);\n"
            "CREATE TABLE costumes (id TEXT);\n",          
            encoding="utf-8",
        )
        database = tmp_path / "library.db"
        with pytest.raises(sqlite3.Error):
            setup.migrate(database, directory)

        connection = sqlite3.connect(database)
        stamp = connection.execute("PRAGMA user_version").fetchone()[0]
        tables = {row[0] for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        connection.close()
        assert stamp == 1, "the stamp moved even though the migration did not finish"
        assert "costumes" not in tables, "half a migration survived the rollback"

    def test_a_semicolon_inside_a_string_is_not_a_statement_boundary(self):
        """"""
        sql = "INSERT INTO worlds (id, label) VALUES ('a', 'one; two');"
        assert list(setup._statements(sql)) == [sql]

    def test_only_migrations_above_the_stamp_are_pending(self, tmp_path):
        directory = tmp_path / "migrations"
        directory.mkdir()
        for name in ("001_a.sql", "002_b.sql", "003_c.sql", "notes.md", "draft.sql"):
            (directory / name).write_text("SELECT 1;", encoding="utf-8")
        assert [n for n, _ in setup.pending(directory, 1)] == [2, 3]
        assert setup.pending(directory, 3) == []

class TestSetupInstallsWhatIsMissingAndNothingElse:
    def test_the_settings_file_is_written_from_the_template(self, checkout, quiet):
        outcome = setup.step_settings(quiet)
        assert (checkout / ".env").exists()
        assert (checkout / ".env").read_text(encoding="utf-8") == (
            checkout / ".env.example").read_text(encoding="utf-8")
        assert outcome.status == setup.DONE, (
            "writing the file is this step's whole job; an unfilled template is "
            "the expected state of a fresh clone, not a failed install"
        )

    def test_an_unfilled_template_never_becomes_a_numbered_step(self, checkout, quiet):
        """"""
        outcome = setup.step_settings(quiet)
        assert outcome.status != setup.BLOCKED
        printed = "\n".join(setup.handover([outcome], environment.REQUIRED))
        assert "step(s) need you" not in printed, (
            "an unfilled template was reported as a step that needs you"
        )
        assert "Edit" not in printed, "the operator was sent to a text editor"
        for name in environment.REQUIRED:
            assert name not in printed, (
                f"{name} is listed in the conclusion. The application asks for "
                f"it on the stage that needs it, where far more can be said "
                f"about it than a farewell block can carry."
            )

    def test_an_existing_settings_file_is_never_overwritten(self, checkout, quiet):
        (checkout / ".env").write_text("FARM_TOKEN=mine\n", encoding="utf-8")
        setup.step_settings(quiet)
        assert (checkout / ".env").read_text(encoding="utf-8") == "FARM_TOKEN=mine\n", (
            "setup overwrote settings the operator had already filled in"
        )

    def test_dependencies_already_importable_are_not_reinstalled(
        self, quiet, monkeypatch, tmp_path
    ):
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        checks.forget_installed_modules()
        shell = FakeShell()
        outcome = setup.step_dependencies(quiet, shell)
        assert outcome.status == setup.ALREADY
        assert shell.seen == [], "pip ran for dependencies that already import"

    def test_installing_tells_the_process_the_disk_changed(
        self, quiet, monkeypatch, tmp_path
    ):
        """"""
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        monkeypatch.setattr(
            checks, "_declared_dependencies", lambda: ["notinstalledanywhere"])
        told: list[str] = []
        monkeypatch.setattr(
            checks, "forget_installed_modules", lambda: told.append("memo"))
        monkeypatch.setattr(
            setup.importlib, "invalidate_caches", lambda: told.append("imports"))

        setup.step_dependencies(quiet, FakeShell())
        assert sorted(told) == ["imports", "memo"], (
            f"setup installed and then asked a stale process: told {told}"
        )

    def test_pip_succeeding_is_not_taken_as_proof(self, quiet, monkeypatch, tmp_path):
        """"""
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        monkeypatch.setattr(
            checks, "_declared_dependencies", lambda: ["notinstalledanywhere"])
        shell = FakeShell()
        outcome = setup.step_dependencies(quiet, shell)
        assert outcome.status == setup.BLOCKED
        assert any("pip" in " ".join(c) for c in shell.seen), "pip was never run"
        assert "notinstalledanywhere" in outcome.detail, (
            "the row does not say which dependency is unusable"
        )

    def test_a_failing_pip_quotes_what_it_actually_said(self, quiet, monkeypatch, tmp_path):
        monkeypatch.setattr(checks, "WEB", tmp_path / "no-web-here")
        monkeypatch.setattr(
            checks, "_declared_dependencies", lambda: ["notinstalledanywhere"])
        shell = FakeShell({"": (1, ["ERROR: No matching distribution found"])})
        outcome = setup.step_dependencies(quiet, shell)
        assert outcome.status == setup.BLOCKED
        assert "No matching distribution" in " ".join(outcome.remedy)

    def test_the_runtime_directory_is_created_outside_the_checkout(
        self, checkout, quiet, tmp_path
    ):
        target = tmp_path / "elsewhere" / "castden"
        outcome = setup.step_runtime_directory(quiet, {"FARM_DATA": str(target)})
        assert outcome.status == setup.DONE
        assert target.is_dir()

    def test_it_refuses_to_create_one_inside_the_checkout(self, quiet):
        inside = checks.ROOT / "runtime-state"
        outcome = setup.step_runtime_directory(quiet, {"FARM_DATA": str(inside)})
        assert outcome.status == setup.BLOCKED
        assert not inside.exists(), "setup created the directory it was refusing"

    def test_a_checkout_without_migrations_builds_no_database(
        self, checkout, quiet, tmp_path
    ):
        """"""
        data = tmp_path / "runtime"
        data.mkdir()
        outcome = setup.step_database(quiet, {"FARM_DATA": str(data)})
        assert outcome.status == setup.WAITING
        assert not (data / runtime.LIBRARY_DB).exists(), (
            "a database was created against a schema nobody has written"
        )

    def test_a_checkout_with_migrations_builds_and_stamps_one(
        self, checkout, quiet, tmp_path
    ):
        migrations_at(checkout, 2)
        data = tmp_path / "runtime"
        data.mkdir()
        outcome = setup.step_database(quiet, {"FARM_DATA": str(data)})
        assert outcome.status == setup.DONE
        connection = sqlite3.connect(data / runtime.LIBRARY_DB)
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        connection.close()

    def test_the_browser_application_is_not_guessed_at(self, checkout, quiet):
        outcome = setup.step_browser_application(quiet, FakeShell())
        assert outcome.status == setup.WAITING
        assert "package.json" in outcome.detail

    def test_a_manifest_present_and_uninstalled_is_the_operators_to_fix(
        self, checkout, quiet, monkeypatch
    ):
        """"""
        (checkout / "web" / "package.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(setup.shutil, "which", lambda name: None)
        outcome = setup.step_browser_application(quiet, FakeShell())
        assert outcome.status == setup.BLOCKED

    def test_npm_is_not_run_when_node_modules_is_already_there(self, checkout, quiet):
        (checkout / "web" / "package.json").write_text("{}", encoding="utf-8")
        (checkout / "web" / "node_modules").mkdir()
        shell = FakeShell()
        assert setup.step_browser_application(quiet, shell).status == setup.ALREADY
        assert shell.seen == []

    def test_npm_runs_in_the_directory_the_step_announced(self, checkout, quiet):
        """"""
        (checkout / "web" / "package.json").write_text("{}", encoding="utf-8")
        shell = FakeShell()
        outcome = setup.step_browser_application(quiet, shell)
        assert outcome.status == setup.DONE
        assert shell.directory_for("npm ci") == setup.WEB, (
            "npm ran somewhere other than web/, where a root package.json with "
            "no dependencies makes 'up to date' mean nothing was installed"
        )

    def test_the_install_never_rewrites_the_tracked_lockfile(self, checkout,
                                                             quiet):
        """"""
        (checkout / "web" / "package.json").write_text("{}", encoding="utf-8")
        shell = FakeShell()
        setup.step_browser_application(quiet, shell)
        ran = " ".join(shell.seen[0]) if shell.seen else ""
        assert "npm ci" in ran, (
            f"setup ran {ran!r}; `npm install` rewrites the tracked lockfile "
            f"and breaks `git pull` for everyone who runs setup"
        )
        assert "npm install" not in ran

class TestABlockedStepDescribesTheFaultItActuallyFound:
    """"""

    def test_a_browser_only_failure_is_not_reported_as_a_python_one(
        self, checkout, quiet, monkeypatch
    ):
        monkeypatch.setattr(checks, "check_dependencies", lambda **kw: checks.Result(
            "dependencies", checks.FAIL,
            "5 of 5 python import, but browser dependencies are not installed",
            ("    cd web && npm install",),
        ))
        outcome = setup.step_dependencies(quiet, FakeShell())
        assert outcome.status == setup.BLOCKED
        assert "python import" in outcome.detail, (
            "the step overwrote the check's own account of what failed"
        )
        assert "do not import" not in outcome.detail, (
            "a browser-only failure was reported as Python modules failing to import"
        )

    def test_a_real_python_failure_still_says_so(self, checkout, quiet, monkeypatch):
        """"""
        monkeypatch.setattr(checks, "check_dependencies", lambda **kw: checks.Result(
            "dependencies", checks.FAIL,
            "1 of 5 unusable: pillow",
            ("    reinstall it",),
        ))
        outcome = setup.step_dependencies(quiet, FakeShell())
        assert outcome.status == setup.BLOCKED
        assert "unusable" in outcome.detail and "pillow" in outcome.detail

class TestTheHandover:
    """"""

    def test_blocked_steps_come_out_numbered_and_in_order(self):
        outcomes = [
            setup.Outcome("settings", setup.BLOCKED, "two unset", ("fill them in",)),
            setup.Outcome("dependencies", setup.DONE, "installed"),
            setup.Outcome("database", setup.BLOCKED, "wrong perms", ("chmod it",)),
        ]
        text = "\n".join(setup.handover(outcomes))
        assert "1. settings" in text and "2. database" in text
        assert "dependencies" not in text, "a finished step was listed as a remedy"
        assert "fill them in" in text and "chmod it" in text

    def test_a_waiting_step_is_never_given_a_number(self):
        """"""
        outcomes = [
            setup.Outcome("settings", setup.BLOCKED, "two unset", ("fill them in",)),
            setup.Outcome("starter studio", setup.WAITING, "nothing to seed",
                          ("it arrives with server/",)),
        ]
        text = "\n".join(setup.handover(outcomes))
        assert "1. settings" in text
        assert "2. starter studio" not in text and "1. starter studio" not in text

    def test_waiting_alone_is_not_a_complete_install(self):
        """"""
        waiting = [setup.Outcome("starter studio", setup.WAITING, "nothing to seed",
                                 ("it arrives with server/",))]
        assert setup.finished(waiting) is False
        assert "npm start" in "\n".join(setup.handover(waiting)), (
            "the operator was left with no command"
        )
        assert setup.finished([setup.Outcome("settings", setup.DONE, "written")]) is True

    def test_nothing_follows_the_command(self):
        """"""
        outcomes = [
            setup.Outcome("settings", setup.DONE, "written"),
            setup.Outcome("starter studio", setup.WAITING, "nothing to seed",
                          ("it arrives with server/",)),
        ]
        text = "\n".join(setup.handover(outcomes)).rstrip()
        assert text.endswith("npm start"), (
            f"something was printed after the command:\n"
            f"{text[text.rfind('npm start'):]}"
        )

    def test_a_clean_run_hands_over(self):
        """"""
        outcomes = [setup.Outcome("settings", setup.DONE, "written")]
        assert "npm start" in "\n".join(setup.handover(outcomes))

    def test_every_unfinished_step_says_something_useful(self, checkout, tmp_path, monkeypatch):
        monkeypatch.setenv("FARM_DATA", str(tmp_path / "runtime"))
        out = io.StringIO()
        outcomes = setup.run_setup(out=out, run=FakeShell())
        assert outcomes, "setup produced no steps"
        for outcome in outcomes:
            if outcome.status in (setup.BLOCKED, setup.WAITING):
                assert outcome.remedy, f"{outcome.name} stopped without saying why"

    def test_a_numbered_remedy_is_always_something_the_operator_can_do(
        self, checkout, tmp_path, monkeypatch
    ):
        """"""
        monkeypatch.setenv("FARM_DATA", str(tmp_path / "runtime"))
        outcomes = setup.run_setup(out=io.StringIO(), run=FakeShell())
        for outcome in outcomes:
            if outcome.status != setup.BLOCKED:
                continue
            assert "arrives with" not in " ".join(outcome.remedy), (
                f"{outcome.name} is numbered but waits on another session"
            )

    def test_nothing_setup_prints_needs_more_than_ascii(self, checkout, tmp_path, monkeypatch):
        monkeypatch.setenv("FARM_DATA", str(tmp_path / "runtime"))
        out = io.StringIO()
        outcomes = setup.run_setup(out=out, run=FakeShell())
        out.getvalue().encode("ascii")
        setup.report(outcomes).encode("ascii")

    def test_an_interpreter_that_is_too_old_stops_before_installing_anything(
        self, checkout, monkeypatch
    ):
        """"""
        monkeypatch.setattr(checks, "REQUIRED_PYTHON", (99, 0))
        shell = FakeShell()
        outcomes = setup.run_setup(out=io.StringIO(), run=shell)
        assert [o.name for o in outcomes] == ["interpreter"]
        assert shell.seen == []
        assert not (checkout / ".env").exists()

class TestTheTwoCommandsAreDistinct:
    """"""

    def test_no_arguments_runs_setup(self, monkeypatch):
        called = []
        monkeypatch.setattr(setup, "main", lambda: called.append("setup") or 0)
        assert installer_main([]) == 0
        assert called == ["setup"]

    def test_check_runs_the_checks(self, monkeypatch):
        called = []
        monkeypatch.setattr(checks, "main", lambda: called.append("check") or 0)
        assert installer_main(["check"]) == 0
        assert called == ["check"]

    def test_a_mistyped_command_runs_neither(self, monkeypatch, capsys):
        monkeypatch.setattr(setup, "main", lambda: pytest.fail("setup ran on a typo"))
        monkeypatch.setattr(checks, "main", lambda: pytest.fail("checks ran on a typo"))
        assert installer_main(["chekc"]) == 2
        assert "Unknown command" in capsys.readouterr().err

class TestNoCredentialValueEverReachesTheOutput:
    """"""

    SENTINELS = {
        "FARM_TOKEN": "ftk-" + "0123456789abcdef",
        "WRITER_API_KEY": "wak-" + "0123456789abcdef",
        "COMFY_TOKEN": "ctk-" + "0123456789abcdef",
    }

    def settings(self, data_dir: Path, **extra) -> dict[str, str]:
        values = settings_for(data_dir)
        values.update(self.SENTINELS)
        values.update(extra)
        return values

    def test_no_sentinel_survives_a_run_against_services_that_refuse(self, data_dir):
        """"""
        with Service({"/system_stats": (401, {"detail": "no"})}) as comfy:
            with Service({"/models": (401, {"detail": "no"})}) as writer:
                results = checks.run(
                    self.settings(data_dir, COMFY_URL=comfy, WRITER_URL=writer))
        printed = checks.report(results)
        for name, value in self.SENTINELS.items():
            assert value not in printed, f"{name}'s value reached the report"

    def test_no_sentinel_survives_a_run_against_services_that_answer(self, data_dir):
        comfy_routes = {
            "/system_stats": (200, COMFY_STATS),
            "/object_info": (200, comfy_object_info(["a.safetensors"], [])),
        }
        with Service(comfy_routes) as comfy:
            with Service({"/models": (200, {"data": [{"id": "a-model"}]})}) as writer:
                results = checks.run(
                    self.settings(data_dir, COMFY_URL=comfy, WRITER_URL=writer))
        printed = checks.report(results)
        for name, value in self.SENTINELS.items():
            assert value not in printed, f"{name}'s value reached the report"

    def test_a_credential_inside_a_url_is_redacted_before_printing(self, data_dir):
        """"""
        embedded = "https://someone:" + "wak-0123456789abcdef" + "@127.0.0.1:9/v1"
        results = checks.run(self.settings(data_dir, WRITER_URL=embedded))
        printed = checks.report(results)
        assert "wak-0123456789abcdef" not in printed, "the URL leaked its userinfo"
        assert "someone" not in printed, "the URL leaked its account name"
        assert "127.0.0.1:9" in printed, "the address was redacted past usefulness"

    @pytest.mark.parametrize("url,expected", [
        ("https://user:secret@host/v1", "https://********@host/v1"),
        ("http://127.0.0.1:8188", "http://127.0.0.1:8188"),
        ("https://host/path@notuserinfo", "https://********@notuserinfo"),
        ("not-a-url", "not-a-url"),
    ])
    def test_redaction_keeps_the_address_and_drops_the_rest(self, url, expected):
        assert probe.redact(url) == expected

    def test_the_refusal_names_variables_and_never_values(self):
        """"""
        text = environment.refusal(list(environment.REQUIRED))
        for name in environment.REQUIRED:
            assert name in text
        for value in self.SENTINELS.values():
            assert value not in text

class TestTheInstalledMetadataMemo:
    """"""

    def test_the_answer_is_memoised(self):
        first = checks._installed_modules()
        assert checks._installed_modules() is first, "the metadata walk repeats"

    def test_the_memo_can_be_dropped(self):
        """"""
        first = checks._installed_modules()
        checks.forget_installed_modules()
        assert checks._installed_modules() is not first, (
            "the memo survived its own invalidation"
        )

    def test_it_still_answers_correctly_after_being_dropped(self):
        checks.forget_installed_modules()
        assert checks._installed_modules()[checks._normalised("pillow")] == ["PIL"]

    def test_the_fast_path_agrees_with_the_walk_it_replaced(self):
        """"""
        walked = checks._installed_modules()
        for name in checks._declared_dependencies():
            assert checks._modules_of(name) == sorted(
                walked.get(checks._normalised(name), [])
            ), f"the fast path and the walk disagree about {name}"

    def test_a_dependency_installed_after_the_first_look_is_seen(self):
        """"""
        checks._modules_of("pillow")
        assert checks._modules_of.cache_info().currsize > 0
        checks.forget_installed_modules()
        assert checks._modules_of.cache_info().currsize == 0, (
            "the fast path kept its answer across an install"
        )
        assert checks._installed_modules.cache_info().currsize == 0

class TestTheTerminalSideOfTheFarm:
    """"""

    ACTOR = {
        "kind": "cast_entry", "type": "actor", "subject_form": "person",
        "apparent_age": 34, "identity_sentence": "A weathered mountain smith.",
    }

    def run(self, *argv):
        from farm import cli
        return cli.main(list(argv))

    def test_the_declared_entry_point_resolves(self):
        """"""
        import tomllib
        from importlib.metadata import EntryPoint

        root = Path(__file__).resolve().parent.parent.parent
        with open(root / "pyproject.toml", "rb") as fh:
            declared = tomllib.load(fh)["project"]["scripts"]

        for name, target in declared.items():
            loaded = EntryPoint(name, target, "console_scripts").load()
            assert callable(loaded), f"`{name}` names {target}, which is not callable"

    def test_the_report_command_people_are_taught_cannot_become_npms_own_doctor(self):
        """"""
        root = Path(__file__).resolve().parent.parent.parent
        scripts = json.loads((root / "package.json").read_text(encoding="utf-8"))["scripts"]
        assert scripts["debug"] == scripts["doctor"] == "node scripts/doctor.mjs"
        for taught in (
            "README.md",
            ".github/ISSUE_TEMPLATE/bug_report.md",
            "docs/src/content/docs/user-guide/cheat-sheet.md",
            "docs/src/content/docs/user-guide/troubleshooting.md",
        ):
            assert "npm run debug" in (root / taught).read_text(encoding="utf-8"), taught
        for table in [*(root / "packages" / "locales").glob("*.json"), root / "web/src/catalog/locales.en.json"]:
            assert "npm run debug" in json.loads(table.read_text(encoding="utf-8"))["settings.help_failed"], table.name

    def test_saved_help_reports_stay_out_of_git(self):
        """"""
        root = Path(__file__).resolve().parent.parent.parent
        for ignore in (".gitignore", "tools/public_release/templates/gitignore"):
            assert "/Debug/" in (root / ignore).read_text(encoding="utf-8").splitlines(), ignore

    def test_supported_and_documented_pack_commands_exist(self):
        """"""
        root = Path(__file__).resolve().parent.parent.parent
        readme = (root / "README.md").read_text(encoding="utf-8")
        taught = set(re.findall(r"^farm pack (\w+)", readme, re.MULTILINE))
        for sub in taught | {"show", "add", "export"}:
            with pytest.raises(SystemExit) as exit:
                self.run("pack", sub, "--help")
            assert exit.value.code == 0, f"Supported command `farm pack {sub}` does not exist"

    def test_show_writes_nothing(self, tmp_path):
        src = tmp_path / "actor.json"
        src.write_text(json.dumps(self.ACTOR), encoding="utf-8")
        before = set(tmp_path.iterdir())
        assert self.run("pack", "show", str(src)) == 0
        assert set(tmp_path.iterdir()) == before, "`pack show` left something behind"

    def test_export_writes_nothing(self, tmp_path, capsys):
        src = tmp_path / "actor.json"
        src.write_text(json.dumps(self.ACTOR), encoding="utf-8")
        before = set(tmp_path.iterdir())
        assert self.run("pack", "export", str(src)) == 0
        assert set(tmp_path.iterdir()) == before, "`pack export` left something behind"
        assert capsys.readouterr().out.strip().startswith("scai1."), (
            "export printed something that is not an envelope"
        )

    def test_add_writes_nothing_until_told_twice(self, tmp_path):
        src = tmp_path / "actor.json"
        src.write_text(json.dumps(self.ACTOR), encoding="utf-8")
        into = tmp_path / "library"

        assert self.run("pack", "add", str(src), "--into", str(into)) == 0
        assert not into.exists(), (
            "`pack add` wrote into the library without --yes, so the preview lied"
        )

        assert self.run("pack", "add", str(src), "--into", str(into), "--yes") == 0
        assert list(into.glob("*.json")), "`pack add --yes` wrote nothing"

    def test_add_refuses_to_overwrite_without_replace(self, tmp_path):
        src = tmp_path / "actor.json"
        src.write_text(json.dumps(self.ACTOR), encoding="utf-8")
        into = tmp_path / "library"
        assert self.run("pack", "add", str(src), "--into", str(into), "--yes") == 0
        written = next(into.glob("*.json"))
        written.write_text('{"kind": "cast_entry", "MINE": true}', encoding="utf-8")

        assert self.run("pack", "add", str(src), "--into", str(into), "--yes") == 1
        assert "MINE" in written.read_text(encoding="utf-8"), (
            "an existing file was overwritten without --replace"
        )

    def test_a_file_and_its_envelope_describe_the_same_thing(self, tmp_path, capsys):
        """"""
        src = tmp_path / "actor.json"
        src.write_text(json.dumps(self.ACTOR), encoding="utf-8")

        def described(out: str) -> str:
            return out.split("\n\n")[0]

        self.run("pack", "show", str(src))
        from_file = capsys.readouterr().out
        self.run("pack", "export", str(src))
        line = capsys.readouterr().out.strip()
        self.run("pack", "show", line)
        from_string = capsys.readouterr().out

        assert described(from_file) == described(from_string), (
            "the same document read two ways described itself differently"
        )
        assert "Nothing needed fixing" in from_string, (
            "the envelope still needed repair, so export shipped the unrepaired document"
        )

    def test_content_the_console_cannot_encode_is_not_a_traceback(self, tmp_path, capsys):
        """"""
        doc = dict(self.ACTOR, identity_sentence="A smith known as \u5c0f\u6797.")
        src = tmp_path / "actor.json"
        src.write_text(json.dumps(doc), encoding="utf-8")

        stream = io.TextIOWrapper(io.BytesIO(), encoding="cp1252", errors="strict")
        with contextlib.redirect_stdout(stream):
            code = self.run("pack", "show", str(src))
        assert code == 0, "content outside the console encoding stopped the command"

    def test_nothing_readable_is_said_in_words(self, tmp_path, capsys):
        src = tmp_path / "junk.json"
        src.write_text("{ not json at all", encoding="utf-8")
        assert self.run("pack", "show", str(src)) == 1
        said = capsys.readouterr().out
        assert "Nothing readable" in said
        assert "readable JSON" in said, "the reason was not carried to the operator"
