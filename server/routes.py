""""""
from __future__ import annotations

import hashlib
import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Body, Request

from farm import comfy, dropin, graph, recipes
from installer import checks, environment, runtime
from installer.probe import ProbeError, get_json
from server import ladder, trace
from server.app import ApiError
from installer.runtime import replace_file

router = APIRouter()

CONFIG_HOST_KEY = "SETUP_CONFIG_HOST"

MODES: dict[str, tuple[str, tuple[str, ...]]] = {
    "renderer": (
        ladder.MODE_KEY,
        tuple(str(mode["id"]) for mode in ladder.RENDERER_MODES),
    ),
}

URL_SETTINGS = ("COMFY_URL", "WRITER_URL")

TASK_KINDS = ("build_local_pack", "stock_drive", "rent_pod", "set_up_renderer", "install_models", "prepare_themes", "fix_comfy")

DANGER_KINDS = ("rent_pod", "stock_drive", "set_up_renderer", "prepare_themes")

JOB_FOR = {"stock_drive": "stock", "rent_pod": "provision", "set_up_renderer": "provision",
           "install_models": "download", "prepare_themes": "themes", "fix_comfy": "adopt"}

NO_RENTING = (
    "renting is not implemented in this checkout: farm/runpod/ holds no code, "
    "so nothing here can start, renew or stop a rented machine. If one is "
    "running, it is still billing and only the provider's own console can "
    "stop it."
)

APPLIABLE_KINDS = ("recipe_pack",)

LOCAL_PACK_NAME = "detected.local.json"

LOCALE_FILE = environment.ROOT / "core" / "locale" / "en.yaml"

WORLDS_DIR = environment.ROOT / "worlds"

PROOF_SEED = 7
PROOF_WIDTH = 1024
PROOF_HEIGHT = 1360

PROOF_DEADLINE_SECONDS = 300.0
PROOF_POLL_SECONDS = 2.0

def _required_text(payload: dict[str, Any], key: str) -> str:
    """"""
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ApiError(
            "invalid",
            f"`{key}` is required and must be a non-empty string. The request "
            f"carried {type(value).__name__ if key in payload else 'nothing'} "
            f"for it.",
            detail={"key": key},
        )
    return value

def _this_host() -> str:
    return socket.gethostname()

def _refuse_when_another_host_owns(settings: dict[str, str]) -> None:
    """"""
    owner = settings.get(CONFIG_HOST_KEY, "").strip()
    host = _this_host()
    if owner and owner != host:
        raise ApiError(
            "conflict",
            f"configuration on this checkout is owned by {owner}, and this is "
            f"{host}. Change it there, or clear {CONFIG_HOST_KEY} in .env if "
            f"that machine is gone.",
            detail={"config_host": owner, "this_host": host},
        )

def _replace_file(path: Path, text: str) -> None:
    """"""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
        _rename_over(Path(temporary), path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise

_RENAME_ATTEMPTS = 12
_RENAME_PAUSE_SECONDS = 0.05

def _rename_over(temporary: Path, path: Path) -> None:
    """"""
    for remaining in range(_RENAME_ATTEMPTS - 1, -1, -1):
        try:
            replace_file(temporary, path)
            return
        except PermissionError:
            if not remaining:
                raise ApiError(
                    "conflict",
                    f"`{path.name}` is open in another program on this "
                    f"machine, so the setting was not saved. A file-sync "
                    f"client or a virus scanner is the usual cause, and both "
                    f"release the file within moments. Nothing was changed, "
                    f"so pressing save again is safe.",
                    detail={"file": path.name},
                ) from None
            time.sleep(_RENAME_PAUSE_SECONDS)

def _key_of(line: str) -> str | None:
    """"""
    text = line.strip()
    if not text or text.startswith("#"):
        return None
    if text.startswith("export "):
        text = text[len("export "):].lstrip()
    name, separator, _ = text.partition("=")
    return name.strip() if separator else None

def _written(key: str, value: str) -> str:
    """"""
    if value.splitlines() != ([value] if value else []):

        raise ApiError(
            "invalid",
            f"the value for `{key}` contains a line break. A .env line holds "
            f"one setting, so a value carrying one would write a second "
            f"variable nobody asked for.",
            detail={"key": key},
        )
    edged = len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'"
    if value != value.strip() or edged:
        return f'{key}="{value}"'
    return f"{key}={value}"

def _write_env(changes: dict[str, str]) -> list[dict[str, str]]:
    """"""
    from server.readiness import get_service, ReadinessError
    from server.readiness_store import StorageError
    settings = environment.load()
    _refuse_when_another_host_owns(settings)
    try:
        get_service().configure_setup(changes, initial=settings)
    except ReadinessError as exc:
        raise ApiError("invalid", str(exc)) from None
    except StorageError as exc:
        raise ApiError("conflict", str(exc)) from None
    return [{"key": key, "target": "private application settings", "effect": "cleared" if not value else "live", "warning": ""}
            for key, value in changes.items()]

def _relative(path: Path) -> str:
    """"""
    try:
        return path.resolve().relative_to(environment.ROOT).as_posix()
    except ValueError:
        return str(path)

@router.get("/locale/core")
def core_locale() -> dict[str, str]:
    """"""
    if not LOCALE_FILE.is_file():
        return {}
    try:
        import yaml

        table = yaml.safe_load(LOCALE_FILE.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise RuntimeError(
            f"{_relative(LOCALE_FILE)} is present and could not be read: "
            f"{type(exc).__name__}: {exc}. Fix the file or remove it -- an "
            f"absent table is a state this server serves, an unreadable one is "
            f"not."
        ) from exc
    if table is None:

        return {}
    if not isinstance(table, dict):
        raise RuntimeError(
            f"{_relative(LOCALE_FILE)} is a {type(table).__name__} at its top "
            f"level. The core table is one flat object of key to string."
        )
    return {str(key): str(value) for key, value in table.items()}

def _job_kinds() -> list[str]:
    return sorted(set(JOB_FOR.values()))

@router.get("/setup/ladder")
def ladder_document() -> dict[str, Any]:
    """"""
    from farm.runpod import simulate

    settings = environment.load()

    return {**ladder.build(settings, this_host=_this_host()),
            "jobs": _job_kinds(),
            "simulating": simulate.enabled(settings)}

@router.get("/setup/inventory")
def inventory_document() -> dict[str, Any]:
    """"""
    return ladder.inventory(environment.load())

@router.post("/setup/config")
def write_config(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    values = payload.get("values")
    if not isinstance(values, dict) or not values:
        raise ApiError(
            "invalid",
            "the request carried no settings to write. `values` is an object "
            "of variable name to the text typed into its box, holding only the "
            "boxes that were edited.",
            detail={"key": "values"},
        )

    allowed = [setting.key for setting in ladder.SETTINGS]
    changes: dict[str, str] = {}
    for name, value in values.items():
        key = str(name)
        if ladder.setting(key) is None:
            raise ApiError(
                "invalid",
                f"`{key}` is not a setting this server writes. Configuration "
                f"is sourced into the process environment, so the writer takes "
                f"an allowlist and refuses everything else by name.",
                detail={"key": key, "allowed": allowed},
            )
        if not isinstance(value, str):
            raise ApiError(
                "invalid",
                f"`{key}` was sent as a {type(value).__name__}. Every setting "
                f"is the text of its own box; clearing one is an empty string.",
                detail={"key": key},
            )
        if key in URL_SETTINGS and value.strip() and not value.startswith(
            ("http://", "https://")
        ):
            raise ApiError(
                "invalid",
                f"`{key}` must begin http:// or https://. A host name on its "
                f"own is not enough -- the scheme decides the port and whether "
                f"the connection is encrypted -- and every request this server "
                f"makes to that address is refused before it is sent without "
                f"one.",
                detail={"key": key},
            )
        changes[key] = value

    results = _write_env(changes)
    return {"results": results, "restart_note": ladder.restart_hint(environment.load())}

@router.post("/setup/mode")
def set_mode(payload: dict[str, Any] = Body(default={})) -> dict[str, str]:
    """"""
    stage = _required_text(payload, "stage")
    mode = _required_text(payload, "mode")

    known = [spec.id for spec in ladder.STAGES]
    if stage not in known:
        raise ApiError(
            "invalid",
            f"`{stage}` is not a stage on this ladder. It has: "
            f"{', '.join(known)}.",
            detail={"key": "stage", "stages": known},
        )
    if stage not in MODES:
        raise ApiError(
            "invalid",
            f"the {stage} stage has no branches to choose between, so there is "
            f"nothing to store for it.",
            detail={"key": "stage"},
        )

    key, offered = MODES[stage]
    if mode not in offered:
        raise ApiError(
            "invalid",
            f"`{mode}` is not a branch the {stage} stage offers. It offers: "
            f"{', '.join(offered)}.",
            detail={"key": "mode", "modes": list(offered)},
        )

    _write_env({key: mode})
    return {"stage": stage, "mode": mode}

@router.post("/setup/reset/{stage}")
def reset_stage(
    stage: str, payload: dict[str, Any] = Body(default={})
) -> dict[str, Any]:
    """"""
    spec = next((one for one in ladder.STAGES if one.id == stage), None)
    if spec is None:
        known = [one.id for one in ladder.STAGES]
        raise ApiError(
            "not_found",
            f"there is no `{stage}` stage. This ladder has: {', '.join(known)}.",
            detail={"stage": stage, "stages": known},
        )
    if not spec.resettable:

        raise ApiError(
            "invalid",
            f"{spec.id}: {spec.reset_effect}",
            detail={"stage": stage},
        )
    if payload.get("confirm") is not True:
        raise ApiError(
            "invalid",
            f"resetting the {spec.id} stage deletes settings, so it requires "
            f"`confirm` to be exactly true. Absent, false and anything else "
            f"all refuse.",
            detail={"key": "confirm"},
        )

    before = environment.load()
    keys = [setting.key for setting in ladder.SETTINGS if setting.stage == stage]
    mode_key, _ = MODES.get(stage, ("", ()))
    if mode_key:
        keys.append(mode_key)

    _write_env({key: "" for key in keys})

    shadow = environment.shadowed_detail()
    did = []
    for key in keys:
        if key == mode_key or not before.get(key, "").strip():
            continue
        line = f"{key} was cleared from Castmaker's private settings."
        if ".env" in shadow.get(key, []):
            line += (
                f" {key} still has a value in .env. Castmaker does not use it "
                f"while setup holds one; remove it there too if it should "
                f"be gone."
            )
        did.append(line)
    if mode_key and before.get(mode_key, "").strip():
        did.append(
            "The stored branch was cleared; this stage asks which one again "
            "before it draws anything."
        )
    if not did:
        did.append(
            f"Nothing on the {spec.id} stage was set, so nothing was undone."
        )

    pod = NO_RENTING if payload.get("stop_pod") is True else ""
    return {"stage": stage, "did": did, "pod": pod}

@router.post("/setup/probe/renderer")
def probe_renderer(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    settings = environment.load()
    override = payload.get("url")
    if override is not None:
        if not isinstance(override, str) or not override.startswith(
            ("http://", "https://")
        ):
            raise ApiError(
                "invalid",
                "`url` must be an http or https address, or be left out to use "
                "COMFY_URL.",
                detail={"key": "url"},
            )
        url = override.rstrip("/")
    else:
        url = environment.value(
            settings, "COMFY_URL", default=checks.DEFAULT_COMFY_URL
        ).rstrip("/")

    renderer = checks.Renderer(
        url=url, token=environment.value(settings, "COMFY_TOKEN")
    )
    result = checks.check_renderer(settings, renderer)
    if result.status != checks.PASS:
        return {
            "ok": False,
            "reachable": False,
            "url": url,
            "gpu": "",
            "checkpoints": 0,
            "adapters": 0,
            "error": "\n".join([result.summary, *result.remedy]),
        }

    inventory = renderer.inventory()
    return {
        "ok": True,
        "reachable": True,
        "url": url,
        "gpu": _gpu_of(renderer),
        "checkpoints": len(inventory["checkpoints"]),
        "adapters": len(inventory["adapters"]),
        "error": "",
    }

def _gpu_of(renderer: checks.Renderer) -> str:
    """"""
    devices = renderer.stats().get("devices") or []
    for device in devices[:1]:
        if isinstance(device, dict) and device.get("name"):
            return str(device["name"])
    return ""

@router.post("/setup/probe/writer")
def probe_writer(payload: dict[str, Any] = Body(default={}), request: Request = None) -> dict[str, Any]:
    """"""
    from engine.core import config as engine_config
    from server.readiness import WRITER_ROUTE_WIRES, writer_answers, writer_connection
    settings = environment.load()
    url, model, key = writer_connection(settings)
    settings = {**settings, "WRITER_URL": url}
    if not url:
        return _writer_test_recorded(settings, {
            "ok": False,
            "reachable": False,
            "url": "",
            "model": model,
            "models": [],
            "answers": [],
            "error": "Add your OpenRouter key, then test the writer again.",
        })
    try:
        listing, _ = get_json(f"{url}/models", timeout=15.0, token=key)
    except ProbeError as exc:
        return _writer_test_recorded(settings, {
            "ok": False,
            "reachable": False,
            "url": url,
            "model": model,
            "models": [],
            "answers": [],
            "error": str(exc),
        })

    served = sorted(checks._model_ids(listing))
    result = checks.check_writer(settings)
    errors = [] if result.status == checks.PASS else ["\n".join([result.summary, *result.remedy])]
    routed = engine_config.on_router(url)
    if routed and not key:
        errors.append("Add your OpenRouter key in setup, then test the writer again.")
    if routed and model not in ("", WRITER_ROUTE_WIRES[0]):
        errors.append(f"On OpenRouter, Castmaker writes with {WRITER_ROUTE_WIRES[0]} and {WRITER_ROUTE_WIRES[1]}. "
                      "Clear the writer model in setup, or enter your own writer address, then test the writer again.")
    if routed:
        missing = [wire for wire in WRITER_ROUTE_WIRES if wire not in served]
        if missing:
            errors.append(f"OpenRouter does not list {' or '.join(missing)} for this key. Castmaker needs both "
                          "writing models. Check the key's model settings on OpenRouter, then test the writer again.")
    answers: list[dict[str, Any]] = []
    if not errors:
        _engine_ready(request)
        answers = writer_answers(url, model, key)
        errors += [row["error"] for row in answers if not row["ok"]]
        if not answers:
            errors.append("No writing model is set. Enter the writer model in setup, then test the writer again.")
    return _writer_test_recorded(settings, {
        "ok": not errors,
        "reachable": True,
        "url": url,
        "model": model,
        "models": served,
        "answers": [{name: row[name] for name in ("model", "wire", "hosts", "zdr", "ok", "host")} for row in answers],
        "error": "\n".join(errors),
    })

def _writer_test_recorded(settings: dict[str, str], answer: dict[str, Any]) -> dict[str, Any]:
    """"""
    from server.readiness import record_writer_test
    from server.readiness_store import StorageError
    try:
        record_writer_test(settings, answer["ok"])
    except StorageError as exc:
        return {**answer, "ok": False, "error": str(exc)}
    return answer

def _engine_ready(request: Request | None) -> None:
    """"""
    import engine
    try:
        engine.runtime()
    except RuntimeError:
        if request is None:
            raise
        request.app.state.studio.configure()

@router.post("/setup/proof-render")
def proof_render(payload: dict[str, Any] = Body(default={}), request: Request = None) -> dict[str, Any]:
    """"""
    settings = environment.load()
    if settings.get("SETUP_RENDERER_MODE") in {"local", "rented"}:
        from server.setup_proof import render
        from engine.rendering.config import PipelineError
        try:
            if request is not None and request.app.state.studio.pools is None:
                request.app.state.studio.configure()
            return render(settings, width=PROOF_WIDTH, height=PROOF_HEIGHT,
                          seed=PROOF_SEED, timeout=PROOF_DEADLINE_SECONDS)

        except (ValueError, PipelineError) as exc:

            return _proof_failed(str(exc))
        except Exception:
            return _proof_failed("RPG rendering could not complete. Its saved request is retained; reconnect and retry to recover that request.")

    try:
        from server import worlds
    except ModuleNotFoundError as exc:
        return _proof_failed(str(exc))

    settings = environment.load()
    renderer = checks.Renderer(
        url=environment.value(
            settings, "COMFY_URL", default=checks.DEFAULT_COMFY_URL
        ).rstrip("/"),
        token=environment.value(settings, "COMFY_TOKEN"),
    )
    verdict = checks.check_renderer(settings, renderer)
    if verdict.status != checks.PASS:
        return _proof_failed("\n".join([verdict.summary, *verdict.remedy]))

    try:
        registry = worlds.load_registry(WORLDS_DIR)
    except (worlds.WorldValidationError, OSError) as exc:
        return _proof_failed(str(exc))
    names = sorted(registry.worlds)
    if not names:
        return _proof_failed(
            f"there is no world to compose a prompt from, and this server "
            f"writes none of its own. {registry.summary()}"
        )
    world = registry.worlds[names[0]]

    subject = worlds.Subject(
        apparent_age=worlds.ENGINE_AGE_FLOOR,
        values={
            axis.key: axis.options[0].key
            for axis in world.form.axes if axis.options
        },
    )
    prompt = worlds.compose_identity(subject, world)
    if not prompt:
        return _proof_failed(
            f"the `{world.id}` world composed no identity sentence, so there "
            f"is nothing to render. Its grammar block names the slots that "
            f"write one."
        )

    try:
        bank = recipes.load()
    except recipes.RecipeError as exc:
        return _proof_failed(str(exc))
    known = sorted(bank.recipes)
    if not known:
        return _proof_failed(
            "this machine knows no recipes, so there is no stack to render "
            "with. The shipped bank is farm/recipes.json and it is committed."
        )

    resolved = recipes.resolve(bank, known[0])

    request_digest = hashlib.sha256(
        "\x1f".join([
            resolved.digest, prompt, str(PROOF_SEED),
            f"{PROOF_WIDTH}x{PROOF_HEIGHT}",
        ]).encode("utf-8")
    ).hexdigest()
    try:
        workflow = graph.build(
            resolved, prompt=prompt, seed=PROOF_SEED, width=PROOF_WIDTH,
            height=PROOF_HEIGHT, request_digest=request_digest,
        )
    except graph.GraphError as exc:
        return _proof_failed(str(exc))

    started = time.monotonic()
    try:
        media_path = _render_one(
            renderer, workflow, request_digest, settings,

            made={
                "recipe": resolved.recipe.id,
                "prompt": prompt,
                "seed": PROOF_SEED,
                "size": f"{PROOF_WIDTH}x{PROOF_HEIGHT}",
                "gpu": _gpu_of(renderer),
                "address": renderer.url,
            },
        )
    except (comfy.Gone, comfy.EngineError, httpx.HTTPError, OSError) as exc:

        return _proof_failed(
            f"{type(exc).__name__}: {exc}",
            recipe=resolved.recipe.id,
            gpu=_gpu_of(renderer),
            seconds=time.monotonic() - started,
        )

    return {
        "ok": True,
        "media_path": media_path,
        "gpu": _gpu_of(renderer),
        "recipe": resolved.recipe.id,
        "seconds": round(time.monotonic() - started, 1),
        "error": "",
    }

def _proof_failed(
    error: str, *, recipe: str = "", gpu: str = "", seconds: float = 0.0
) -> dict[str, Any]:
    """"""
    return {
        "ok": False,
        "media_path": "",
        "gpu": gpu,
        "recipe": recipe,
        "seconds": round(seconds, 1),
        "error": error,
    }

def _render_one(
    renderer: checks.Renderer,
    workflow: dict[str, Any],
    request_digest: str,
    settings: dict[str, str],
    made: dict[str, Any],
) -> str:
    """"""
    frames = runtime.data_directory(settings) / runtime.FRAMES

    frames.mkdir(parents=True, exist_ok=True)

    with comfy.Client(base_url=renderer.url, token=renderer.token) as client:
        prompt_id = client.submit(
            workflow, prompt_id=comfy.prompt_id_for(request_digest)
        )
        deadline = time.monotonic() + PROOF_DEADLINE_SECONDS
        while time.monotonic() < deadline:
            progress = client.poll(prompt_id)
            if progress.state == comfy.FAILED:
                raise comfy.EngineError(progress.error)
            if progress.state == comfy.DONE:
                descriptor = progress.images[0]
                suffix = Path(str(descriptor.get("filename") or "")).suffix or ".png"
                name = f"proof-{request_digest[:12]}{suffix}"
                raw = client.download(descriptor)
                target = frames / name
                target.write_bytes(raw)

                from farm.state import receipts

                receipts.write(target, **made, bytes=len(raw),
                               digest=request_digest)
                return name
            time.sleep(PROOF_POLL_SECONDS)
    raise TimeoutError(
        f"the renderer at {renderer.url} had not finished after "
        f"{int(PROOF_DEADLINE_SECONDS)} seconds and reported no failure. The "
        f"submission may still be in its queue, so the frame may yet appear "
        f"-- nothing here cancelled it."
    )

@router.post("/setup/pod/lease")
def lease_pod() -> dict[str, Any]:
    """"""
    from farm.runpod import managed_control

    settings = environment.load()
    try:
        renewed = managed_control.renew_lease(settings)
    except managed_control.LeaseError as exc:
        raise ApiError("conflict", str(exc), detail={}) from None
    _recheck_renderer_behind()
    return renewed

def _recheck_renderer_behind() -> None:
    """"""
    from server.readiness import get_service

    try:
        service = get_service()
        if service.machine_seen()["current"]:
            return
    except Exception:  # noqa: BLE001 -- the next render checks it anyway
        return

    def check() -> None:
        try:
            service.check("renderer")
        except Exception:  # noqa: BLE001 -- the next render checks it anyway
            pass

    threading.Thread(target=check, name="castmaker-renderer-recheck", daemon=True).start()

CHECKS = ("runpod", "downloads", "disk", "machine", "setup")

@router.get("/setup/check/{what}")
def read_check(what: str) -> dict[str, Any]:
    """"""
    if what not in CHECKS:
        raise ApiError(
            "invalid",
            f"`{what}` is not something this checks. It checks: "
            f"{', '.join(CHECKS)}.",
            detail={"key": "what", "checks": list(CHECKS)},
        )
    if not ladder.preflight_available():
        return {"rows": [], "ready": False}
    from farm.runpod import preflight

    settings = environment.load()
    report = {
        "runpod": preflight.account,
        "downloads": preflight.downloads_check,
        "disk": preflight.disk_check,
        "machine": preflight.machine_check,
        "setup": _setup_check,
    }[what](settings)
    return {
        "rows": [{
            "id": f"renderer.{row.id}",
            "label": row.label,
            "severity": {"pass": "ok", "fail": "fail"}.get(row.status, "warn"),
            "value": row.summary,
            "fix": row.fix,
            "detail": "",
        } for row in report.rows],

        "ready": all(row.status != preflight.FAIL for row in report.rows),
        "completed": report.completed,
    }

@router.get("/doctor")
def read_doctor() -> dict[str, Any]:
    from server import doctor

    try:
        return {"text": doctor.markdown()}
    except Exception as exc:  # noqa: BLE001
        return {"text": doctor.redact(f"The help report could not be built: {type(exc).__name__}: {exc}\n")}

@router.get("/setup/report")
def read_report() -> dict[str, Any]:
    """"""
    from server import report

    try:
        return {"text": report.build()}
    except Exception as exc:  # noqa: BLE001 -- see the docstring
        return {"text": report.redact(
            f"The report could not be built: {type(exc).__name__}: {exc}\n"
            f"That is itself worth reporting.\n")}

@router.post("/support/screenshot")
def write_screenshot(data: bytes = Body(default=b"", media_type="image/png")) -> dict[str, Any]:
    """"""
    from server import support

    try:
        name = support.save_screenshot(environment.load(), data)
    except ValueError as exc:
        raise ApiError("invalid", str(exc), detail={"key": "body"}) from exc
    return {"name": name}

@router.post("/support/report")
def write_support_report(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    from server import report, support

    def text(key: str) -> str:
        value = payload.get(key)
        return value if isinstance(value, str) else ""

    errors = payload.get("errors")
    errors = [str(one) for one in errors] if isinstance(errors, list) else []
    screenshot = text("screenshot")
    if screenshot and not support.folder(environment.load()).joinpath(Path(screenshot).name).is_file():
        screenshot = ""
    try:
        sections = report.blocks()
    except Exception as exc:  # noqa: BLE001 -- a report that cannot read a section still carries the comment
        sections = [("REPORT", [f"The details could not be gathered: {type(exc).__name__}"])]
    traced = trace.tail(40) if trace.on() else []
    return support.build(text("comment"), Path(screenshot).name if screenshot else "", text("screen"), errors,
                         sections, traced, report.redact, issues=support.repository_issues())

@router.post("/support/open-folder")
def open_support_folder() -> dict[str, Any]:
    """"""
    from server import support

    where = support.folder(environment.load())
    return {"opened": support.open_folder(where), "path": str(where)}

@router.post("/trace")
def write_trace(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    if not trace.on():
        return {"written": 0, "tracing": False}
    events = payload.get("events")
    if not isinstance(events, list):
        raise ApiError(
            "invalid",
            "`events` is required and must be a list of trace records.",
            detail={"key": "events"},
        )

    written = 0
    for event in events[:200]:
        if not isinstance(event, dict):
            continue
        kind = str(event.get("kind") or "browser.event")
        fields = {k: v for k, v in event.items() if k != "kind"}

        said = fields.pop("at", None)
        if isinstance(said, str) and said != "":
            fields["at_"] = said

        trace.write(f"browser.{kind}", **fields)
        written += 1
    return {"written": written, "tracing": True}

@router.get("/trace")
def read_trace() -> dict[str, Any]:
    """"""
    return {
        "on": trace.on(),
        "path": str(trace.path()),
        "tail": trace.tail(200),
    }

@router.get("/setup/preflight")
def read_preflight() -> dict[str, Any]:
    """"""
    if not ladder.preflight_available():
        return {"rows": [], "ready": False}
    from farm.runpod import preflight

    settings = environment.load()
    report = preflight.run(settings)
    rows = list(report.rows) + list(preflight.files(settings))
    return {
        "rows": [{
            "id": f"renderer.{row.id}",
            "label": row.label,
            "severity": {"pass": "ok", "fail": "fail"}.get(row.status, "warn"),
            "value": row.summary,
            "fix": row.fix,
            "detail": "",
        } for row in rows],

        "ready": all(row.status != preflight.FAIL for row in rows),
    }

MACHINE_PROVIDER_SECONDS = 15.0
MACHINE_KEEPS_LAST_SECONDS = 120.0
_MACHINE_LOCK = threading.Lock()
_MACHINE_SEEN: dict[str, Any] = {"at": 0.0, "answered": 0.0, "pod": None, "set_up": False}

_NO_MANAGED_RUN: dict[str, Any] = {
    "stopping": False, "released": False, "released_said": "", "released_pod_id": "",
    "keep_alive": False, "idle_release_at": None, "deadline_at": None,
    "volume": None, "foreign": [],
}

@router.get("/setup/pod")
def read_pod() -> dict[str, Any]:
    """"""
    if not ladder.renting_automated():
        return {"asked": False, "pod_id": "", "status": "", "gpu": "",
                "hourly": 0.0, "address": "", "anomaly": "", "watching": False,
                **_NO_MANAGED_RUN}
    from farm.runpod import fleet

    settings = environment.load()
    from farm.runpod import managed_control
    managed = managed_control.state(settings)
    if managed is not None:

        if managed_control.released_address(settings, managed):
            _write_env({"COMFY_URL": "", "COMFY_TOKEN": ""})
        return managed
    machine = fleet.state(settings)

    stale = fleet.pod_behind(str(settings.get("COMFY_URL") or ""))
    if stale and machine.asked and machine.pod_id != stale:
        _write_env({"COMFY_URL": "", "COMFY_TOKEN": ""})

    return {
        "asked": machine.asked,
        "pod_id": machine.pod_id,
        "status": machine.status,
        "gpu": machine.gpu,
        "hourly": round(float(machine.hourly), 4),
        "address": machine.address,
        "anomaly": machine.anomaly,
        "watching": fleet.watching(),
        **_NO_MANAGED_RUN,
    }

def _machine_job() -> dict[str, Any] | None:
    """"""
    from farm.runpod import jobs
    from server.build import version as running_version

    held = next((seen for seen in (jobs.read(kind) for kind in ("provision", "stock"))
                 if seen is not None and seen.state == jobs.RUNNING), None) or jobs.read("provision")
    if held is None:
        return None
    from farm.runpod import managed_walk
    named = managed_walk.STOCK_STEPS if held.kind == "stock" else managed_walk.STEPS
    detail = held.detail if isinstance(held.detail, dict) else {}
    return {"running": held.state == jobs.RUNNING, "step": held.step, "steps_done": held.steps_done,
            "steps_total": held.steps_total, "error": held.error,
            "step_name": named[min(held.steps_done, len(named) - 1)].saying if named else "",
            "began_at": held.began_at or None,
            "files_done": detail.get("files_done"), "files_total": detail.get("files_total"),
            "failed": held.state == jobs.FAILED and not (held.earlier and held.version != running_version())}

def _machine_lookup(settings: dict[str, str], fresh: bool) -> tuple[dict[str, Any], bool]:
    """"""
    from farm.runpod import managed_walk

    now = time.monotonic()
    with _MACHINE_LOCK:
        seen = dict(_MACHINE_SEEN)
    if not fresh and seen["pod"] is not None and now - seen["at"] < MACHINE_PROVIDER_SECONDS:
        return seen["pod"], seen["set_up"]
    try:
        pod = read_pod()
    except Exception:  # noqa: BLE001 -- an unanswered read is a state this reports
        pod = {"asked": False}
    if not pod.get("asked") and seen["pod"] is not None and now - seen["answered"] < MACHINE_KEEPS_LAST_SECONDS:
        pod = seen["pod"]
    else:
        seen["answered"] = now if pod.get("asked") else seen["answered"]
    set_up = managed_walk.already_set_up(settings)
    with _MACHINE_LOCK:
        _MACHINE_SEEN.update(at=now, pod=pod, set_up=set_up, answered=seen["answered"])
    return pod, set_up

def _pack_words(locale: str) -> dict[str, dict[str, Any]]:
    """"""
    from engine.core import genres
    return genres.registry(locale)

def _run_figures(settings: dict[str, str], pod: dict[str, Any], studio: Any, locale: str) -> dict[str, Any]:
    """"""
    from installer.runtime import data_directory
    from server import machine_runs

    connection = studio.read_connection() if studio is not None else None
    try:
        return machine_runs.figures(data_directory(settings) / machine_runs.LEDGER, pod, connection, time.time(),
                                    lambda: _pack_words(locale))
    except Exception:  # noqa: BLE001 -- the machine's state still shows without its figures
        return {}
    finally:
        if connection is not None:
            connection.close()

@router.get("/setup/machine")
def read_machine(fresh: int = 0, quote: int = 0, locale: str = "en", request: Request = None) -> dict[str, Any]:
    """"""
    from server import machine_state

    settings = environment.load()
    local = settings.get("SETUP_RENDERER_MODE") == "local"
    pod, set_up = ({"asked": True}, False) if not ladder.renting_automated() else _machine_lookup(settings, bool(fresh))
    studio = getattr(getattr(getattr(request, "app", None), "state", None), "studio", None)
    job = _machine_job()
    said = machine_state.describe(
        pod=pod,
        job=job,
        up=studio.machine_answers() if studio is not None else False,
        set_up=set_up,
        has_key=bool(settings.get("RUNPOD_API_KEY", "").strip()),
        local=local,
        work=studio.work_counts() if studio is not None else {},
        now=time.time(),
    )
    if ladder.renting_automated() and not local:
        from farm.runpod import managed_walk
        said["last_start_seconds"] = managed_walk.last_start(settings)
        said.update(_run_figures(settings, pod, studio, locale))
    if quote and said["can_start"]:
        from farm.runpod import managed_preflight
        said["quote"] = managed_preflight.start_quote(settings)
    if said["open_setup"] and not local and ladder.renting_automated():
        from farm.runpod import managed_walk
        said["set_up_missing"] = [managed_walk.SETUP_GAPS[gap] for gap in managed_walk.setup_gaps(settings)]
    return said

@router.post("/setup/pod/stop")
def stop_pod(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    if payload.get("confirm") != "stop_pod":
        raise ApiError(
            "invalid",
            "Stopping the machine needs `confirm` to be exactly `stop_pod`.",
            detail={"key": "confirm"},
        )
    if not ladder.renting_automated():
        raise ApiError("conflict", NO_RENTING, detail={})
    from farm.runpod import jobs, fleet

    from farm.runpod import managed_control
    try:
        managed = managed_control.stop(environment.load())
    except Exception:
        raise ApiError("conflict", "Managed compute release could not be confirmed. Installation may still be active; its lease and spending guard remain in force. Retry after the active operation finishes.") from None
    if managed is not None:
        if managed.get("stopped") is True:
            _write_env({"COMFY_URL": "", "COMFY_TOKEN": ""})
        return managed
    fleet.cancel()
    ended = fleet.stop(environment.load())

    _write_env({"COMFY_URL": "", "COMFY_TOKEN": ""})
    held = jobs.read("provision")
    return {
        "stopped": True,
        "pod_id": getattr(ended, "pod_id", ""),
        "said": getattr(ended, "said", "") or
               "The machine is stopping. The disk and everything on it are kept.",
        "was_running": held is not None and held.state == jobs.RUNNING,
    }

@router.get("/setup/job/{kind}")
def read_job(kind: str) -> dict[str, Any]:
    """"""
    from farm.runpod import jobs
    from server.build import version as running_version

    held = jobs.read(kind)
    if held is None:
        return {
            "kind": kind, "state": "none", "running": False,
            "step": "", "steps_done": 0, "steps_total": 0,
            "seconds": 0.0, "error": "", "result": {},
        }
    return {
        "kind": held.kind,
        "state": held.state,
        "running": held.state == jobs.RUNNING,

        "step": held.step,
        "steps_done": held.steps_done,
        "steps_total": held.steps_total,
        "seconds": round(held.seconds, 1),

        "budget": round(held.budget, 1),

        "detail": dict(held.detail),
        "error": held.error,
        "earlier": held.earlier,
        "outdated": held.earlier and held.version != running_version(),
        "result": {name: value for name, value in dict(held.result).items() if not _secret_name(name)},
    }

@router.post("/setup/job/{kind}/forget")
def forget_job(kind: str) -> dict[str, Any]:
    """"""
    from farm.runpod import jobs

    try:
        jobs.forget(kind)
    except jobs.JobError as exc:
        raise ApiError("conflict", str(exc), detail={"kind": kind}) from None
    return {"kind": kind, "forgotten": True}

@router.post("/setup/tasks")
def run_task(payload: dict[str, Any] = Body(default={}), request: Request = None) -> dict[str, Any]:
    """"""
    kind = _required_text(payload, "kind")
    if kind not in TASK_KINDS:
        raise ApiError(
            "invalid",
            f"`{kind}` is not a kind of work this server runs. It runs: "
            f"{', '.join(TASK_KINDS)}.",
            detail={"key": "kind", "kinds": list(TASK_KINDS)},
        )
    if kind in DANGER_KINDS and payload.get("confirm") != kind:

        raise ApiError(
            "invalid",
            f"`{kind}` spends money, so `confirm` must be exactly `{kind}`.",
            detail={"key": "confirm", "kind": kind},
        )
    if kind in JOB_FOR:
        raw_ack = payload.get("acknowledge_foreign")
        if raw_ack is not None and not (
            isinstance(raw_ack, list)
            and all(isinstance(item, str) for item in raw_ack)
        ):
            raise ApiError(
                "invalid",
                "`acknowledge_foreign` must be a list of resource ids.",
                detail={"key": "acknowledge_foreign"},
            )
        studio = getattr(getattr(getattr(request, "app", None), "state", None), "studio", None)
        return _start_long(kind, acknowledge_foreign=raw_ack, studio=studio)
    return _build_local_pack(kind)

def _secret_name(name: str) -> bool:
    """"""
    return any(part in name.upper() for part in ("TOKEN", "KEY", "PASSWORD", "SECRET"))

WRITER_UNTESTED = "The writer has not passed its test, so renting waits."
RESTART_ROWS = {"disk.now", "machine.card"}

def _setup_check(settings: dict[str, str]) -> Any:
    """"""
    from farm.runpod import preflight
    from server.readiness import writer_tested
    disk, machine = preflight.disk_check(settings), preflight.machine_check(settings)
    writer = (preflight.Row("writer", "The writer", preflight.PASS, "The writer answered its test.")
              if writer_tested(settings) else
              preflight.Row("writer", "The writer", preflight.FAIL, WRITER_UNTESTED,
                            "Go back to the OpenRouter key and choose TEST THE WRITER."))
    rows = [writer, *disk.rows, *machine.rows]
    from farm.runpod import managed_walk
    if managed_walk.already_set_up(settings):
        rows = [row for row in rows if row.status == preflight.FAIL or row.id in RESTART_ROWS]
    return preflight.Report(rows=rows, completed=bool(disk.completed and machine.completed))

def _first_frame(settings: dict[str, str], studio: Any = None) -> dict[str, Any]:
    """"""
    try:
        if studio is not None and studio.pools is None:
            studio.configure()
        from server.setup_proof import render
        return render(settings, width=PROOF_WIDTH, height=PROOF_HEIGHT, seed=PROOF_SEED, timeout=PROOF_DEADLINE_SECONDS)
    except Exception as exc:  # noqa: BLE001 -- the job still finishes; the frame can be rendered from the screen
        return {"ok": False, "error": str(exc)[:300]}

def _start_long(kind: str, *,
                acknowledge_foreign: list[str] | None = None, studio: Any = None) -> dict[str, Any]:
    """"""
    from farm.runpod import jobs, preflight

    settings = environment.load()
    job = JOB_FOR[kind]

    if kind == "set_up_renderer":
        from server.readiness import writer_tested
        if not writer_tested(settings):
            raise ApiError("conflict", f"Renting was refused before anything started: {WRITER_UNTESTED}",
                           detail={"kind": kind, "blocking": ["writer"]})

    if kind == "fix_comfy":
        from server import local_comfy

        if not local_comfy.enabled(settings):
            raise ApiError("conflict", "Using your own ComfyUI is not switched on in this version.",
                           detail={"kind": kind})

        def adopt_work(progress: Any) -> dict[str, Any]:
            return local_comfy.fix(settings, progress)

        try:
            jobs.start(job, adopt_work, steps=1)
        except jobs.JobError as exc:
            raise ApiError("conflict", str(exc), detail={"kind": kind, "job": job}) from None
        return {"kind": kind, "job": job, "started": True}

    if kind == "prepare_themes":
        from farm.runpod import managed_walk

        def work(progress: Any) -> dict[str, Any]:
            return managed_walk.prepare(settings, progress)

        try:
            jobs.start(job, work, steps=1)
        except jobs.JobError as exc:
            raise ApiError("conflict", str(exc), detail={"kind": kind, "job": job}) from None
        return {"kind": kind, "job": job, "started": True}

    if kind in ("rent_pod", "stock_drive", "set_up_renderer"):
        from farm.runpod import managed_walk, fleet, simulate

        if simulate.enabled(settings):

            blocking = [row for row in preflight.local_refusals(settings)
                       if row.status == preflight.FAIL]
            if blocking:
                raise ApiError(
                    "conflict",
                    "Renting was refused before anything started: "
                    + " ".join(row.summary for row in blocking),
                    detail={"kind": kind,
                            "blocking": [row.id for row in blocking]},
                )
            rehearsing = kind == "stock_drive"
            whole = kind == "set_up_renderer"

            def work(progress: Any) -> dict[str, Any]:
                if whole:
                    simulate.stock(settings, progress)
                report = (simulate.stock(settings, progress) if rehearsing
                          else simulate.provision_pod(settings, progress))

                return report

            steps = (managed_walk.stock_steps() + managed_walk.steps() if whole
                     else managed_walk.stock_steps() if rehearsing
                     else managed_walk.steps())
        else:
            from farm.runpod import managed_control
            if kind in ("rent_pod", "set_up_renderer") and managed_control.machine_answers(settings, fresh=True):
                raise ApiError(
                    "conflict",
                    "Your machine is already running, so nothing new was rented. Castmaker is using it.",
                    detail={"kind": kind, "running": True},
                )

            report = preflight.run(settings)
            if not report.ready:
                raise ApiError(
                    "conflict",
                    "Renting was refused before anything started: "
                    + " ".join(row.summary for row in report.blocking),
                    detail={"kind": kind,
                            "blocking": [row.id for row in report.blocking]},
                )

            from farm.runpod import managed_preflight

            try:
                ids = managed_preflight.foreign_volume_ids(settings)
            except Exception:  # noqa: BLE001 -- see above
                ids = []
            if ids and sorted(acknowledge_foreign or []) != sorted(ids):
                try:
                    _, _, plan = managed_preflight._plan(settings)
                    foreign_rows = [
                        {"kind": item.get("kind"), "id": item.get("id"),
                         "name": item.get("name"),
                         "monthly_usd": item.get("monthly_usd")}
                        for item in plan.get("foreign", [])
                        if item.get("kind") == "volume" and item.get("id") in ids
                    ]
                except Exception:  # noqa: BLE001 -- the ids still name it
                    foreign_rows = []
                raise ApiError(
                    "conflict",
                    "This RunPod account already has Castmaker disks this "
                    "computer did not create, and creating another adds a "
                    "monthly cost. Confirm to create a separate disk, or "
                    "delete the old ones at "
                    "https://console.runpod.io/user/storage and check again.",
                    detail={"kind": kind, "foreign": foreign_rows,
                            "acknowledge": ids},
                )

            stocking = kind == "stock_drive"
            whole = kind == "set_up_renderer" and not managed_walk.already_set_up(settings)

            def work(progress: Any) -> dict[str, Any]:

                if whole:
                    
                    managed_walk.stock(settings, progress, acknowledge_foreign=acknowledge_foreign)
                    progress.say("Renting the GPU on the disk.")
                report = (managed_walk.stock(settings, progress,
                                             acknowledge_foreign=acknowledge_foreign)
                          if stocking else
                          managed_walk.run(settings, progress,
                                           acknowledge_foreign=acknowledge_foreign))

                keep = managed_walk.remembered(report)
                if keep:
                    _write_env(keep)
                
                if not isinstance(report, dict):
                    return report
                shown = {name: value for name, value in report.items() if name != "COMFY_TOKEN"}
                if whole:
                    progress.say("Rendering a first frame to prove the whole path.")
                    proved = _first_frame(environment.load(), studio)
                    shown["said"] = ("A first frame came out of the renderer." if proved.get("ok")
                                     else "The renderer is up; the first frame did not finish: " + str(proved.get("error") or ""))
                return shown

            steps = (managed_walk.stock_steps() + managed_walk.steps() + 1 if whole
                     else managed_walk.stock_steps() if stocking
                     else managed_walk.steps())
    else:
        from farm import comfy_setup

        found = comfy_setup.survey(settings)
        root = comfy_setup.prove_root(settings, found.offered)
        todo = comfy_setup.plan(found, root, settings)
        if not todo.items:
            raise ApiError(
                "conflict",
                "There is nothing here that this can download for you. "
                + (todo.by_hand[0].why if todo.by_hand else
                   "Every file the recipes name is already on the renderer."),
                detail={"kind": kind},
            )

        def work(progress: Any) -> dict[str, Any]:
            return comfy_setup.close(todo, settings, progress=progress)

        steps = comfy_setup.steps_for(todo)

    try:
        jobs.start(job, work, steps=steps)
    except jobs.JobError as exc:

        raise ApiError("conflict", str(exc),
                       detail={"kind": kind, "job": job}) from None
    return {"kind": kind, "job": job, "started": True}

def _build_local_pack(kind: str) -> dict[str, Any]:
    """"""
    settings = environment.load()
    inventory = ladder.inventory(settings)
    if inventory.get("reachable") is not True:
        return {
            "ok": False,
            "kind": kind,
            "did": [],
            "error": str(inventory.get("error") or inventory.get("headline") or ""),
        }

    found = _found_locally(inventory)
    if not found:
        return {
            "ok": False,
            "kind": kind,
            "did": [],
            "error": (
                "every adapter this renderer holds is already named by a "
                "shipped recipe, so there is nothing a local pack would add."
            ),
        }

    path = recipes.PACKS_DIR / LOCAL_PACK_NAME
    if path.exists():
        return {
            "ok": False,
            "kind": kind,
            "did": [],
            "error": (
                f"{_relative(path)} already exists and was not touched. It may "
                f"hold slot fillings you edited, and overwriting them is not "
                f"something this button gets to do -- rename or delete it "
                f"first."
            ),
        }

    empty = recipes.load().unfilled_slots()
    document = {
        "_": (
            "Written by the setup screen from what this renderer reported. "
            "Nothing is filled: move one of the filenames below onto a slot "
            "name under `slots` to fill it. This file is never committed."
        ),
        "kind": "recipe_pack",
        "format": 1,
        "meta": {
            "label": "Detected on this machine",
            "note": (
                f"{len(found)} adapter file(s) the renderer holds that no "
                f"shipped recipe names, and {len(empty)} slot(s) the bank "
                f"leaves empty."
            ),
        },
        "slots": {
            "_found": list(found),
            "_empty": [f"@{slot}" for slot in empty],
        },
        "recipes": [],
    }
    _replace_file(path, json.dumps(document, indent=2, ensure_ascii=True) + "\n")

    did = [
        f"Wrote {_relative(path)}.",
        f"It records the {len(found)} adapter file(s) this renderer holds that "
        f"no shipped recipe names.",
    ]
    if empty:
        did.append(
            f"It fills none of them: the bank leaves "
            f"{', '.join('@' + slot for slot in empty)} empty, and which of "
            f"your files belongs in which slot is yours to say. Put a filename "
            f"beside a slot name in that file and press check again."
        )
    else:
        did.append(
            "No shipped recipe leaves a slot empty, so this file is a record "
            "of what was found rather than something that changes a render."
        )
    return {"ok": True, "kind": kind, "did": did, "error": ""}

def _found_locally(inventory: dict[str, Any]) -> list[str]:
    """"""
    groups = inventory.get("groups")
    if not isinstance(groups, list):
        return []
    names: list[str] = []
    for group in groups:
        if not isinstance(group, dict) or group.get("id") != "found_locally":
            continue
        for item in group.get("items") or []:
            if isinstance(item, dict) and item.get("name"):
                names.append(str(item["name"]))
    return names

def _summary_lines(loaded: dropin.Loaded) -> list[str]:
    """"""
    document = loaded.doc
    lines: list[str] = []
    if loaded.kind == "recipe_pack":
        entries = document.get("recipes") or []
        lines.append(
            f"{len(entries)} recipe(s): "
            f"{', '.join(str(entry.get('id') or '?') for entry in entries) or 'none'}"
        )
        filled = document.get("slots") or {}
        lines.append(
            f"{len(filled)} slot(s) filled: "
            f"{', '.join('@' + name for name in sorted(filled)) or 'none'}"
        )
        sources = document.get("models") or []
        if sources:
            lines.append(f"{len(sources)} model source(s) named")
    elif loaded.kind == "story":
        lines.append(f"{len(document.get('shots') or [])} shot(s)")
        lines.append(f"{len(document.get('roles') or [])} role(s) to fill")
    elif loaded.kind == "cast_entry":
        lines.append(f"a {document.get('type') or 'cast entry'}")
    elif loaded.kind:
        lines.append(f"a {loaded.kind} document")
    if loaded.damaged:
        lines.append("its checksum did not match, so bytes may be missing")
    return lines

def _replaces(loaded: dropin.Loaded) -> list[str]:
    """"""
    if loaded.kind != "recipe_pack":
        return []
    try:
        bank = recipes.load()
    except recipes.RecipeError:

        return []
    lines: list[str] = []
    for entry in loaded.doc.get("recipes") or []:
        recipe_id = str(entry.get("id") or "")
        known = bank.recipes.get(recipe_id)
        if known is not None:
            lines.append(f"recipe {recipe_id}, which comes from {known.source}")
    for name in sorted(loaded.doc.get("slots") or {}):
        if name in bank.slots:
            lines.append(f"slot @{name}, filled now by {bank.slots[name]}")
    return lines

def _refusal_for(loaded: dropin.Loaded) -> str:
    """"""
    if not loaded.usable:
        return (
            "nothing in that text was readable as a drop-in. A drop-in is one "
            "`scai1` line or the JSON document behind it."
        )
    if loaded.damaged:
        return (
            "the checksum in that envelope does not match what it carries, so "
            "bytes are missing. Copy the line again from the original message "
            "-- one that was wrapped or truncated on the way here is not one "
            "to write to disk."
        )
    if loaded.kind not in APPLIABLE_KINDS:
        return (
            f"this server applies {', '.join(APPLIABLE_KINDS)} documents only. "
            f"A {loaded.kind} belongs to the library, which is not part of the "
            f"setup server -- it reads here, and it applies there."
        )
    return ""

@router.post("/dropins/read")
def read_dropin(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    loaded = dropin.read(_required_text(payload, "text"))
    refusal = _refusal_for(loaded)
    return {
        "usable": loaded.usable,
        "kind": loaded.kind,
        "shape": loaded.summary(),
        "summary": _summary_lines(loaded),
        "replaces": _replaces(loaded),
        "repairs": [{"text": str(repair)} for repair in loaded.repairs],
        "refusal": refusal,
        "ready": loaded.usable and refusal == "",
    }

@router.post("/dropins/apply")
def apply_dropin(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    text = _required_text(payload, "text")
    loaded = dropin.read(text)
    refusal = _refusal_for(loaded)
    if refusal:
        raise ApiError("invalid", refusal, detail={"kind": loaded.kind})

    line = dropin.write(loaded.doc)
    digest = hashlib.sha256(line.encode("utf-8")).hexdigest()[:12]
    path = recipes.PACKS_DIR / f"dropin-{digest}.local.json"
    _replace_file(path, json.dumps(loaded.doc, indent=2, ensure_ascii=True) + "\n")
    return {"ok": True, "path": _relative(path), "applied": _summary_lines(loaded)}
