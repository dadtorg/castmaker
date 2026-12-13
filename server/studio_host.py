""""""
from __future__ import annotations

import asyncio
import importlib
import hashlib
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from server.readiness import CHECK_TIMEOUT, DEFAULT_WRITER_URL, get_service
from server.studio_modules import MachineStopped, ModuleError, RendererStarting, RPGModule
from server.studio_schema import CatalogError

PACKAGES = Path(__file__).resolve().parents[1] / "packages"

THEME_FILES_WAIT = 1800.0
WRITING_NEEDS = ("runtime", "writer")
ALL_NEEDS = ("runtime", "renderer", "writer")
MACHINE_LANES = ("render", "lab")
MACHINE_LOSS = ("MachineStopped", "RendererStarting", "ComfyRenderUnreachable", "DurableRenderUnresolved")
MACHINE_REQUEUES = 3
MACHINE_LOSS_HOURS = 72

def requeue_machine_loss(connection: Any, *, job_id: str | None = None, message: str = "") -> int:
    """"""
    if job_id is not None:
        if message.split(":", 1)[0].strip() not in MACHINE_LOSS:
            return 0
        rows = connection.execute("SELECT id, payload FROM jobs WHERE id = ? AND state = 'running' AND lane IN ('render','lab')",
                                  (job_id,)).fetchall()
    else:
        since = (datetime.now(timezone.utc) - timedelta(hours=MACHINE_LOSS_HOURS)).isoformat(timespec="milliseconds")
        rows = [row for row in connection.execute(
                    "SELECT id, payload, error FROM jobs WHERE state = 'error' AND lane IN ('render','lab') "
                    "AND julianday(finished_at) >= julianday(?)",
                    (since,)).fetchall()
                if str(row[2] or "").split(":", 1)[0].strip() in MACHINE_LOSS]
    requeued = 0
    for row in rows:
        try:
            payload = json.loads(row[1] or "{}")
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        seen = int(payload.get("machine_requeues") or 0) + 1
        if seen > MACHINE_REQUEUES:
            continue
        payload["machine_requeues"] = seen
        connection.execute("UPDATE jobs SET state = 'queued', error = NULL, started_at = NULL, finished_at = NULL, payload = ? "
                           "WHERE id = ?", (json.dumps(payload, ensure_ascii=False), row[0]))
        requeued += 1
    connection.commit()
    return requeued

def retire_a_lost_machines_record(operation_id: Any, url: str) -> bool:
    """"""
    if not isinstance(operation_id, str) or not operation_id or not url:
        return False
    from engine import runtime
    root = Path(runtime().data_dir).absolute() / "render-operations"
    directory = root / hashlib.sha256(operation_id.encode()).hexdigest()
    endpoint = hashlib.sha256(url.rstrip("/").encode()).hexdigest()
    named = []
    for name in ("intent.json", "complete.json"):
        path = directory / name
        if not path.is_file():
            continue
        try:
            record = json.loads(path.read_bytes())
        except (OSError, ValueError):
            return False
        if not isinstance(record, dict) or record.get("operation_id") != operation_id:
            return False
        named.append(record.get("endpoint_sha256"))
    if not named or all(one == endpoint for one in named):
        return False
    retired = root / "retired"
    try:
        retired.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.replace(retired / f"{directory.name}-{time.time_ns()}")
    except OSError:
        return False
    return True
MACHINE_LOOK_SECONDS = 5.0
ATTENTION_RECHECK_SECONDS = 30.0
RENDERER_RETRIES = 2
RENDERER_RETRY_PAUSE = 3.0
RATE_WINDOW_MINUTES = 5

def _theme_source(payload: dict[str, Any]) -> Path:
    """"""
    raw = str(payload.get("path") or "").strip()
    source = Path(raw).expanduser()
    if not raw or not source.is_absolute() or not source.is_dir() or not (source / "theme.json").is_file():
        raise HTTPException(422, "Name the theme's folder: the one that holds theme.json.")
    return source

def _held_by_the_machine(pools: type, host: "StudioHost") -> type:
    """"""
    class MachineHeldPools(pools):
        def _claim(self, conn: Any, lane: str) -> dict | None:
            if lane in MACHINE_LANES:
                waiting = conn.execute("SELECT 1 FROM jobs WHERE lane = ? AND state = 'queued' LIMIT 1", (lane,)).fetchone()
                if waiting is None or not host.machine_answers():
                    return None
            return super()._claim(conn, lane)

        def _fail(self, conn: Any, job_id: str, message: str) -> None:
            if requeue_machine_loss(conn, job_id=job_id, message=message):
                host.machine_lost()
                return
            super()._fail(conn, job_id, message)
    return MachineHeldPools

class LiveWriter:
    """"""
    def __init__(self, host: "StudioHost", model: str = "", *, lab: bool = False,
                 timeout: float | None = None) -> None:
        self.host = host
        self.model = model
        self.lab = lab
        self.timeout = timeout
        self.identity: tuple[str, ...] | None = None
        self.provider: Any = None

    async def write(self, kind: str, context: dict) -> dict:
        from engine.core import config as engine_config
        config = await run_in_threadpool(self.host.writing_configuration)
        base_url = config.get("setup", {}).get("WRITER_URL") or DEFAULT_WRITER_URL
        stored, key = config["deepinfra_model"], config["deepinfra_api_key"]
        routed = engine_config.on_router(base_url)
        if (routed and not key) or (not routed and not stored):
            raise RuntimeError("Reconnect the prompt assistant in setup, then retry this task.")
        if routed and stored not in ("", engine_config.PRODUCTION_WIRE):
            raise RuntimeError(f"On OpenRouter, Castmaker writes with {engine_config.PRODUCTION_WIRE} and "
                               f"{engine_config.CARD_MODEL}. Clear the writer model in setup, then retry.")
        name, listed = self.model, self.model
        if routed and self.model:
            name = engine_config.route_name(self.model)
            if not name:
                raise RuntimeError(f"This set names the writer {self.model}, which the built-in route does not carry. "
                                   "Choose the default writer for this set, then retry.")
            listed = engine_config.route_models()[name]
        if self.model and listed not in self.host.readiness.snapshot()["available_models"]:
            raise RuntimeError("This scene's prompt model is not available. Choose an available model and retry.")
        identity = (name, key, base_url, stored)
        if identity != self.identity:
            from engine.core.providers.local import LocalWriter
            self.host.configure_writer(base_url, stored, key)
            options: dict[str, Any] = {}
            if name:
                options["model"] = name
            if self.timeout is not None:
                options["timeout"] = self.timeout
            if self.lab:
                options["lab"] = True
            self.provider = LocalWriter(**options)
            self.identity = identity
        provider = self.provider
        return await provider.write(kind, context)

class LiveRenderer:
    """"""
    name = "comfy"

    def __init__(self, host: "StudioHost") -> None:
        from engine.core.providers.comfy import ComfyRenderer
        self.host = host
        self.provider = ComfyRenderer()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.provider, name)

    async def render(self, prompt: str, negative: str, recipe: dict, seed: int) -> Any:
        config = await run_in_threadpool(self.host.verified_configuration)
        from engine.core.providers.comfy import ComfyRenderer

        class RequestRenderer(ComfyRenderer):
            def _live_url(self) -> str:
                return config["comfy_url"]

        provider = RequestRenderer(url=config["comfy_url"], token=config["comfy_token"])
        recipe_id = str((recipe.get("_render_spec") or {}).get("recipe_id") or recipe.get("comfy_recipe_id") or recipe.get("recipe_id") or "rpg")
        from engine.rendering.recipes import bank_owner
        theme_id = recipe_id.split("/", 1)[0] if "/" in recipe_id else (bank_owner(recipe_id) or "rpg")
        if theme_id != "rpg":
            await run_in_threadpool(self.host.verify_theme, theme_id, config["revision"])
        else:
            pure_id = recipe_id.split("/", 1)[1] if "/" in recipe_id else recipe_id
            snapshot = await run_in_threadpool(self.host.readiness.snapshot)
            missing = ((snapshot.get("module") or {}).get("unavailable_recipes") or {}).get(pure_id)
            if missing:
                names = missing[0] if len(missing) == 1 else ", ".join(missing[:-1]) + " and " + missing[-1]
                raise RuntimeError(f"This style needs {names}, which is not on your renderer. "
                                   f"Choose another style, or use the rented renderer.")
        await run_in_threadpool(retire_a_lost_machines_record, recipe.get("_render_operation_id"), config["comfy_url"])
        result = await provider.render(prompt, negative, recipe, seed)
        self.host.record_renderer_files()
        return result

class StudioHost:
    def __init__(self, app: Any) -> None:
        self.app = app
        self.readiness = get_service()
        self.module = RPGModule(self.readiness, PACKAGES / "rpg", self.validate_package)
        self.readiness.module_probe = self.probe
        self.readiness.renderer_probe = self.inventory
        self.error = ""
        self.pools: Any = None
        self.activation_lock = asyncio.Lock()
        self.verification_lock = threading.Lock()
        self.process_lock: Any = None
        self.files_recorded = False
        self.machine_lock = threading.Lock()
        self.machine_looked = -MACHINE_LOOK_SECONDS
        self.machine_up = False
        self.machine_asking = False
        self.machine_doubt = 0.0
        self.machine_ask_after = 0.0
        self.recheck_lock = threading.Lock()
        self.rechecking = False

    def probe(self) -> dict[str, Any]:
        result = self.module.probe(remembered=True)
        if result["installed"] and self.error:
            result.update(status="needs_attention", code="studio_reconnect_required", message=self.error)
        return result

    def inventory(self, nodes: dict[str, Any]) -> dict[str, Any]:
        result = self.module.renderer_inventory(nodes)
        if result["status"] == "ready":
            from engine.rendering.requirements import rpg_problems
            problems = rpg_problems(nodes)
            if problems:
                result.update(status="needs_attention", message="RPG needs compatible ComfyUI nodes. " + "; ".join(problems[:5]))
        from installer.themes import ThemeError
        from server.theme_readiness import inventory
        try:
            result["themes"] = inventory(self.readiness.store.data_root, nodes)
        except ThemeError as exc:

            result["themes_issue"] = str(exc)
        return result

    def refresh_renderer_files(self) -> bool:
        """"""
        from engine.core.db import connect
        from engine.core.services import workshop_files
        try:
            with connect() as connection:
                recorded = workshop_files.refresh(connection)
        except Exception:  # noqa: BLE001 -- a renderer that is not up yet is asked again later
            return False
        self.files_recorded = self.files_recorded or recorded
        return recorded

    def record_renderer_files(self) -> None:
        """"""
        if not self.files_recorded:
            asyncio.get_running_loop().run_in_executor(None, self.refresh_renderer_files)

    def theme_status(self) -> dict[str, Any]:
        from server.theme_readiness import current_identities
        identities = current_identities(self.readiness.store.data_root)
        with self.readiness.store.lock:
            config, config_issue = self.readiness._config()
            state, state_issue = self.readiness._state(config)
            renderer = state["components"]["renderer"]
            fresh = (not config_issue and not state_issue and state["config_revision"] == config["revision"]
                     and renderer.get("session_id") == self.readiness.session_id
                     and renderer.get("expires_at", 0) > self.readiness.clock()
                     and renderer.get("status") == "ready")
            saved = renderer.get("rpg", {}).get("themes", {})
            themes = {}
            for identifier, digest in identities.items():
                result = saved.get(identifier, {})
                current = fresh and result.get("digest") == digest
                themes[identifier] = {"digest": digest,
                    "status": result.get("status", "needs_attention") if current else "needs_attention",
                    "message": result.get("message", "Checked against the renderer again at its next render.") if current else "Checked against the renderer again at its next render."}
            for identifier, files in self.theme_models().items():
                if identifier in themes:
                    themes[identifier]["models"] = files
            return {"configuration_revision": config["revision"], "themes": themes}

    def theme_models(self) -> dict[str, Any]:
        """"""
        try:
            from installer.managed.modules import pending_themes
            from installer.managed.store import ManagedStore
            store = ManagedStore(self.readiness.store.data_root)
            pending = pending_themes(store)
        except Exception:  # noqa: BLE001 -- no managed drive, or receipts unreadable: nothing to offer
            return {}
        return {row["id"]: {"pending": True, "gigabytes": round(row["bytes"] / 1e9, 2), "hosts": row["hosts"],
                            "model_budget": row["model_budget"],
                            "message": ("The server puts this theme's model files on your drive through the renderer: "
                                        "right after the next rent, or as soon as a render asks for this theme."
                                        if row["model_budget"] is not None else
                                        "This theme's model files are not on your drive yet. Prepare them from setup while the renderer runs.")}
                for row in pending}

    def theme_loaded(self) -> dict[str, str]:
        """"""
        pending = set(self.theme_models())
        self.readiness.check("renderer")
        themes = self.theme_status()["themes"]
        stuck = {gid: row["message"] for gid, row in themes.items() if gid not in pending and row["status"] != "ready"}
        if stuck:
            raise RuntimeError("; ".join(f"{gid}: {message}" for gid, message in stuck.items()))
        return {gid: row["status"] for gid, row in themes.items()}

    def theme_proofs(self, identifiers: list[str]) -> dict[str, dict[str, Any]]:
        """"""
        from installer import environment
        from server.theme_proof import render
        settings = environment.load()
        frames = {}
        for identifier in identifiers:
            frame = render(settings, identifier)
            if not frame["ok"] and not frame.get("skipped"):
                raise RuntimeError(f"{identifier}: the test frame did not come out: {frame['error']}")
            frames[identifier] = frame
        return frames

    def prepare_theme_files(self) -> bool:
        """"""
        from installer import environment
        from farm.runpod import managed_walk
        self.files_recorded = False  
        return managed_walk.start_auto_prepare(environment.load(), after=self.theme_loaded, proof=self.theme_proofs)

    def verify_theme(self, identifier: str, revision: int) -> None:
        if identifier == "rpg":
            return
        status = self.theme_status()
        if status["themes"].get(identifier, {}).get("status") != "ready":
            self._renderer_checked()
            status = self.theme_status()
        if status["configuration_revision"] != revision or status["themes"].get(identifier, {}).get("status") != "ready":
            if identifier in self.theme_models():
                from farm.runpod import jobs
                preparing = self.prepare_theme_files()
                held = jobs.read("themes")
                if preparing or (held is not None and held.state == jobs.RUNNING):
                    
                    deadline = self.readiness.clock() + THEME_FILES_WAIT
                    while self.readiness.clock() < deadline:
                        held = jobs.read("themes")
                        if held is None or held.state != jobs.RUNNING:
                            break
                        time.sleep(5)
                    if held is not None and held.state == jobs.RUNNING:
                        raise ModuleError("This theme's model files are still arriving on your drive. Retry when setup shows them ready. RPG remains available.")
                    if held is not None and held.error:
                        raise ModuleError(f"This theme's model files could not be put on your drive: {held.error}")
                    self._renderer_checked()
                    status = self.theme_status()
                    if status["themes"].get(identifier, {}).get("status") == "ready":
                        return
                raise ModuleError("This theme's model files are not on your drive yet. Rent the renderer, or prepare them from setup while it runs, then retry. RPG remains available.")
            raise ModuleError("This theme's rendering components need verification. Prepare its models and reconnect before retrying. RPG remains available.")

    def _renderer_checked(self) -> None:
        """"""
        self._settled(self.readiness.check("renderer"))

    def configuration(self) -> dict[str, Any]:
        with self.readiness.store.lock:
            config, issue = self.readiness._config()
            if issue:
                raise ModuleError("Restore your connection settings in setup before continuing.")
            return config

    def endpoint(self) -> tuple[str, str]:
        config = self.configuration()
        if not config["comfy_url"]:
            raise RuntimeError("Reconnect rendering in setup, then retry this task.")
        return config["comfy_url"], config["comfy_token"]

    def verified_configuration(self) -> dict[str, Any]:
        with self.verification_lock:
            snapshot = self.readiness.snapshot()
            if snapshot["module"]["status"] != "ready" or any(c["status"] != "ready" for c in snapshot["components"]):
                if self._proof_holds() and self.readiness.recently_verified(ALL_NEEDS):
                    self._recheck_behind("all")
                    return self._current_configuration(snapshot)
                snapshot = self.readiness.check("all")
            snapshot = self._settled(snapshot)
            if self._renderer_not_ready(snapshot):
                if not self._rented_machine_answers():
                    raise MachineStopped("No rented machine is running. It stops itself when nobody is using it. "
                                      "Start it from the machine pill at the bottom right. Your work is kept.")
                for _ in range(RENDERER_RETRIES):
                    time.sleep(RENDERER_RETRY_PAUSE)
                    snapshot = self._settled(self.readiness.check("renderer"))
                    if not self._renderer_not_ready(snapshot):
                        break
                else:
                    raise RendererStarting("The rented machine is running, but its renderer has not answered yet. "
                                           "ComfyUI can take a minute or two to load after the machine starts. "
                                           "Try again in a minute. Your work is kept.")
            if snapshot["module"]["status"] != "ready" or any(c["status"] != "ready" for c in snapshot["components"]):
                raise ModuleError("Your services need attention. Reconnect in setup, then retry this task. Your work is kept.")
            config = self.configuration()
            if config["revision"] != snapshot["configuration_revision"]:
                raise ModuleError("Connection settings changed. Reconnect in setup, then retry this task.")
            return config

    def _settled(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        """"""
        deadline = time.monotonic() + CHECK_TIMEOUT + 2
        while any(c["status"] == "checking" for c in snapshot["components"]) and time.monotonic() < deadline:
            time.sleep(0.1)
            snapshot = self.readiness.snapshot()
        return snapshot

    @staticmethod
    def _renderer_not_ready(snapshot: dict[str, Any]) -> bool:
        return any(c.get("id") == "renderer" and c["status"] != "ready" for c in snapshot["components"])

    def _rented_machine_answers(self) -> bool:
        """"""
        try:
            from installer import environment
            from farm.runpod import managed_control
            if self.readiness.snapshot().get("renderer_mode") != "runpod":
                return False
            return managed_control.machine_answers(environment.load())
        except Exception:  # noqa: BLE001 -- unknowable is the stopped machine, which setup can start
            return False

    def writer_settings(self) -> tuple[str, str, str]:
        """"""
        try:
            config = self.configuration()
        except Exception:  # noqa: BLE001 -- no readable settings: every routed write refuses
            return DEFAULT_WRITER_URL, "", ""
        return (config.get("setup", {}).get("WRITER_URL") or DEFAULT_WRITER_URL,
                config["deepinfra_model"], config["deepinfra_api_key"])

    def named_writer(self, provider: str, model: str, *, lab: bool = True,
                     timeout: float | None = None) -> "LiveWriter":
        """"""
        return LiveWriter(self, model, lab=lab, timeout=timeout)

    def configure_writer(self, url: str, model: str, key: str) -> None:
        """"""
        import engine
        held = engine.runtime()
        if (held.writer_url, held.writer_model, held.writer_key) == (url, model, key):
            return
        engine.configure(data_dir=held.data_dir, packages_dir=held.packages_dir,
                         additional_packages_dirs=held.additional_packages_dirs,
                         writer_url=url, writer_model=model, writer_key=key,
                         comfy_url=held.comfy_url, comfy_token=held.comfy_token,
                         comfy_endpoint=held.comfy_endpoint, writer_factory=held.writer_factory)

    def configure(self) -> None:
        import engine
        from installer.themes import package_roots
        writer_url, writer_model, writer_key = self.writer_settings()
        engine.configure(data_dir=self.module.catalog.parent, packages_dir=PACKAGES, additional_packages_dirs=package_roots(self.readiness.store.data_root),
                         writer_url=writer_url, writer_model=writer_model, writer_key=writer_key,
                         comfy_endpoint=self.endpoint, writer_factory=self.named_writer)

    def _proof_holds(self) -> bool:
        """"""
        with self.readiness.store.lock:
            config, _ = self.readiness._config()
            state, _ = self.readiness._state(config)
        proof = state["components"]["renderer"].get("rpg", {})
        return (self.module.recently_installed() and not self.error and proof.get("status") == "ready"
                and proof.get("digest") == self.module.recent_digest())

    def _current_configuration(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        config = self.configuration()
        if config["revision"] != snapshot["configuration_revision"]:
            raise ModuleError("Connection settings changed. Reconnect in setup, then retry this task.")
        return config

    def _recheck_behind(self, *components: str) -> None:
        """"""
        with self.recheck_lock:
            if self.rechecking:
                return
            self.rechecking = True
        def recheck() -> None:
            try:
                for component in components:
                    self.readiness.check(component)
            except Exception:  # noqa: BLE001 -- the next task asks again
                pass
            finally:
                with self.recheck_lock:
                    self.rechecking = False
        threading.Thread(target=recheck, name="castmaker-recheck", daemon=True).start()

    def writing_configuration(self) -> dict[str, Any]:
        """"""
        with self.verification_lock:
            snapshot = self.readiness.snapshot()
            needed = lambda seen: [c for c in seen["components"] if c.get("id") in WRITING_NEEDS]
            if any(c["status"] != "ready" for c in needed(snapshot)) and self.readiness.recently_verified(WRITING_NEEDS):
                self._recheck_behind(*WRITING_NEEDS)
                return self._current_configuration(snapshot)
            for component in needed(snapshot):
                if component["status"] not in {"ready", "checking"}:
                    snapshot = self.readiness.check(component["id"])
            deadline = time.monotonic() + CHECK_TIMEOUT + 2
            while any(c["status"] == "checking" for c in needed(snapshot)) and time.monotonic() < deadline:
                time.sleep(0.1)
                snapshot = self.readiness.snapshot()
            if any(c["status"] != "ready" for c in needed(snapshot)):
                raise ModuleError("Your services need attention. Reconnect in setup, then retry this task. Your work is kept.")
            config = self.configuration()
            if config["revision"] != snapshot["configuration_revision"]:
                raise ModuleError("Connection settings changed. Reconnect in setup, then retry this task.")
            return config

    def machine_answers(self) -> bool:
        """"""
        with self.machine_lock:
            now = time.monotonic()
            if now - self.machine_looked < MACHINE_LOOK_SECONDS:
                return self.machine_up
            self.machine_looked = now
        seen = self.readiness.machine_seen()
        with self.machine_lock:
            if self.machine_doubt and seen["current"] and seen["verified_at"] > self.machine_doubt:
                self.machine_doubt = 0.0
            if self.machine_doubt:
                self.machine_up = False
                ask = seen["address"] and not self.machine_asking
            else:
                self.machine_up = seen["current"] or self.readiness.recently_verified(("renderer",))
                ask = not seen["current"] and seen["address"] and not self.machine_asking
            ask = ask and now >= self.machine_ask_after
            if ask:
                self.machine_asking = True
        if ask:
            threading.Thread(target=self._ask_machine, name="castmaker-machine-check", daemon=True).start()
        return self.machine_up

    def machine_lost(self) -> None:
        """"""
        with self.machine_lock:
            self.machine_up = False
            self.machine_doubt = self.readiness.clock()
            self.machine_looked = time.monotonic()
            self.machine_ask_after = 0.0
            ask = not self.machine_asking
            if ask:
                self.machine_asking = True
        if ask:
            threading.Thread(target=self._ask_machine, name="castmaker-machine-check", daemon=True).start()

    def _ask_machine(self) -> None:
        """"""
        try:
            self.readiness.check("renderer")
        except Exception:  # noqa: BLE001 -- the next look asks again
            pass
        finally:
            attention = self.readiness.settled.get("renderer", {}).get("status") == "needs_attention"
            with self.machine_lock:
                self.machine_asking = False
                self.machine_looked = -MACHINE_LOOK_SECONDS
                self.machine_ask_after = time.monotonic() + ATTENTION_RECHECK_SECONDS if attention else 0.0

    def renderer_trouble(self) -> str:
        """"""
        settled = self.readiness.settled.get("renderer", {})
        return settled.get("message", "") if settled.get("status") == "needs_attention" else ""

    def read_connection(self) -> Any:
        """"""
        if self.pools is None:
            return None
        from engine.core.db import connect_read, db_path
        return connect_read() if db_path().exists() else None

    def work_counts(self) -> dict[str, Any]:
        """"""
        empty = {"writing": 0, "rendering": 0, "waiting": 0, "per_minute": 0.0, "last_finished_at": ""}
        if self.pools is None:
            return empty
        from engine.core.db import connect_read, db_path
        if not db_path().exists():
            return empty
        since = datetime.now(timezone.utc) - timedelta(minutes=RATE_WINDOW_MINUTES)
        connection = connect_read()
        try:
            counts = connection.execute("SELECT lane, state, COUNT(*) FROM jobs WHERE state IN ('queued','running') GROUP BY lane, state").fetchall()
            finished = connection.execute("SELECT finished_at FROM jobs WHERE lane IN ('render','lab') AND state='done' AND finished_at >= ?",
                                          (since.isoformat(timespec="milliseconds"),)).fetchall()
            newest = connection.execute("SELECT MAX(finished_at) FROM jobs WHERE lane IN ('render','lab') AND state='done'").fetchone()
        finally:
            connection.close()
        for lane, state, count in counts:
            if lane == "writer":
                empty["writing"] += count
            elif lane in MACHINE_LANES:
                empty["rendering" if state == "running" else "waiting"] += count
        empty["last_finished_at"] = str(newest[0] or "") if newest else ""
        if finished:
            minutes = (datetime.now(timezone.utc) - datetime.fromisoformat(min(row[0] for row in finished))).total_seconds() / 60
            empty["per_minute"] = round(len(finished) / max(1.0, minutes), 1)
        return empty

    def validate_package(self) -> None:
        self.configure()
        from engine.core import genres
        loaded = genres.load()
        if "rpg" not in loaded:
            raise ModuleError("The RPG package could not be loaded. Run setup to repair it.")
        from engine.rendering.requirements import rpg_requirements
        declared = json.loads((PACKAGES / "rpg" / "requirements.json").read_text(encoding="utf-8"))
        if declared != rpg_requirements():
            raise ModuleError("RPG's renderer requirements do not match its recipes. Run setup to repair them.")

    def acquire(self) -> None:
        """"""
        import os
        path = self.module.catalog.parent / ".worker.lock"
        fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        held = os.fdopen(fd, "r+b")
        try:
            if os.name == "nt":
                import msvcrt
                held.write(b"\0")
                held.flush()
                held.seek(0)
                msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            held.close()
            raise ModuleError("Another Castmaker instance is using this Studio. Close it and reconnect.") from None
        self.process_lock = held

    async def start(self) -> None:
        async with self.activation_lock:
            if self.pools is not None or not self.module.installed():
                return
            self.validate_package()
            from engine.core.services import content_defaults
            if content_defaults.restart_needed():
                raise ModuleError("Restart Castmaker to use the theme you installed. "
                                  "Its writing rules load when Castmaker starts.")
            self.acquire()
            pools = None
            try:
                from engine.core.services import backup as backup_service
                recovered = backup_service.recover(self.module.catalog.parent)
                if recovered is not None and not recovered.get('ok'):
                    raise ModuleError('A restore could not be verified, so Studio stays closed. Your backups are kept. Restore one from Settings, Data, then reconnect.')
                from engine.core.db import connect, render_dir, verify_schema
                from engine.core.services.jobs import JobPools, recover_interrupted
                with connect() as connection:
                    verify_schema(connection)

                    connection.execute("UPDATE jobs SET state='error', error=?, finished_at=datetime('now') "
                        "WHERE lane IN ('render','lab') AND state='running'",
                        ("Rendering was interrupted before its result arrived. The renderer may still finish that request. Check it before retrying.",))
                    connection.execute("UPDATE lab_renders SET state='error', error=?, finished_at=datetime('now') WHERE state='running'",
                        ("Rendering was interrupted before its result arrived. Render the column again.",))
                    connection.commit()
                    recover_interrupted(connection, lanes=["writer"])
                    requeue_machine_loss(connection)
                if any((self.module.catalog.parent / name).is_symlink() for name in ("renders", "sources", "previews")):
                    raise ModuleError("Studio image storage needs repair. Your existing files are kept.")
                render_dir().mkdir(parents=True, exist_ok=True)
                from engine.core import missing_frames
                with connect() as connection:
                    for line in missing_frames.scan(connection, render_dir()):
                        print(line, flush=True)
                pools = _held_by_the_machine(JobPools, self)(writer=LiveWriter(self), renderer=LiveRenderer(self))
                self.app.state.pools = pools
                await pools.start()
                self.pools = pools
                self.error = ""
                self.record_renderer_files()
            except BaseException:
                try:
                    if pools is not None:
                        await pools.stop()
                finally:
                    if getattr(self.app.state, "pools", None) is pools:
                        self.app.state.pools = None
                    if self.process_lock is not None:
                        self.process_lock.close()
                        self.process_lock = None
                raise

    async def stop(self) -> None:
        async with self.activation_lock:
            try:
                try:
                    if self.pools is not None:
                        await self.pools.stop()
                finally:
                    from engine.core.services import export_tasks
                    await export_tasks.shutdown()
            finally:
                self.pools = None
                self.app.state.pools = None
                if self.process_lock is not None:
                    self.process_lock.close()
                    self.process_lock = None
                sampler = getattr(self.app.state, "ops_sampler", None)
                if sampler is not None:
                    await sampler.stop()

    def require_catalog(self, request: Request) -> None:
        if not self.module.recently_installed():
            raise HTTPException(409, "RPG needs installation or repair. Open setup to resume; your work is kept.")
        if request.method != "GET" and (self.error or self.pools is None):
            raise HTTPException(409, self.error or "Studio is reconnecting. Open setup and repair RPG to resume.")
        draft = re.fullmatch(
            r"/api/studio/(?:cards|scenes|labels|labels/assign|cards/export|renders/bulk-delete|"
            r"scenes/bulk-archive|jobs/clear-errors|prompts/restore-all|dropins/(?:read|export)|"
            r"cards/[^/]+/outfits|(?:cards|outfits|scenes)/[^/]+/adopt-package|"
            r"scenes/[^/]+/(?:locations|beats/assign|accept-plan|merge|prune-cast|export|draft-preview)|"
            r"images/[^/]+/(?:pick|note-decision|restore/[^/]+)|"
            r"workshop/(?:grids|grids/[^/]+/(?:archive|columns/[^/]+/mint)|recipes/[^/]+/archive)|pod/loras(?:/lookup|/remove)?)", request.url.path)
        draft = draft or getattr(request.state, "catalog_local_action", False)
        if request.method == "POST" and not draft and request.url.path.rsplit("/", 1)[-1] not in {"stop", "cancel"}:
            try:
                self.writing_configuration()
            except ModuleError as error:
                raise HTTPException(409, {"code": "conflict", "message": str(error)}) from None

    async def require_catalog_action(self, request: Request) -> None:
        """"""
        if request.method == "POST" and request.url.path == "/api/studio/dropins/apply" and self.module.installed():
            from engine.core.schemas import DropInRequest
            from engine.core.db import connect_read
            from engine.core.services import dropin, dropin_map
            try:
                options = DropInRequest.model_validate(await request.json())
            except ValueError:
                raise HTTPException(422, "Check the options for this catalog import.") from None

            def local_import() -> bool:
                connection = connect_read()
                try:
                    planned = dropin_map.plan(connection, dropin.read(options.text), options.category, options.wearer_id, options.cast_picks, options.bring_shots)
                    if not planned.loaded.usable or planned.refusal or planned.blocked:
                        return True  
                    return planned.scene is None and (options.render_plates is False or not dropin_map.forecast(planned)["will_render"])
                finally:
                    connection.close()

            request.state.catalog_local_action = await run_in_threadpool(local_import)
        if request.method == "POST" and re.fullmatch(r"/api/studio/scenes/[^/]+/(?:duplicate|images)", request.url.path):
            from engine.core.schemas import ImageCreate, SceneDuplicate
            from pydantic import ValidationError
            try:
                body = await request.json()
                if request.url.path.endswith("/duplicate"):
                    options = SceneDuplicate.model_validate(body or {})
                    local = options.mode == "setup" or (not options.renders() and not options.rewrite and not options.relocate)
                else:
                    options = ImageCreate.model_validate(body)
                    local = not options.and_write and not options.and_render
                request.state.catalog_local_action = local
            except (ValueError, ValidationError):
                raise HTTPException(422, "Check the options for this catalog action.") from None
        await run_in_threadpool(self.require_catalog, request)

def attach(app: Any) -> StudioHost:
    host = StudioHost(app)
    router = APIRouter()

    @router.post("/api/setup/studio")
    async def open_studio(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        if payload:
            raise HTTPException(422, "Opening Studio does not need options.")
        try:
            from installer import environment
            if not (host.readiness.store.directory / "config.json").exists():
                await run_in_threadpool(host.readiness.configure_setup, {}, initial=environment.load())
            await run_in_threadpool(host.module.install)
            await host.start()
            if host.pools is None:
                raise ModuleError(host.error or "Studio could not start. Retry to resume.")
            return {"installed": True, "running": True}
        except (ModuleError, CatalogError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post("/api/modules/rpg/install")
    async def install(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        if payload:
            raise HTTPException(422, "RPG installation does not need any options.")
        try:
            await run_in_threadpool(host.module.install)
            await host.start()
            return await run_in_threadpool(host.readiness.check, "all")
        except (ModuleError, CatalogError) as exc:
            raise HTTPException(409, str(exc)) from None
        except Exception:
            raise HTTPException(409, "RPG could not finish starting. Your progress is saved. Run setup to repair the application and retry.") from None

    @router.get("/api/themes/readiness")
    def theme_readiness() -> dict[str, Any]:
        try:
            return host.theme_status()
        except (ValueError, RuntimeError):
            raise HTTPException(409, "Installed theme files need repair before their renderer requirements can be verified.") from None

    def inspected(source: Path) -> dict[str, Any]:
        from installer import themes
        from installer.themes import updates as theme_updates
        try:
            raw = (source / "theme.json").read_bytes()
            manifest = json.loads(raw)
            files = themes._files(source)
            hosts = themes.declared_hosts(files)
            models = json.loads(files["install.json"]).get("files") or []
        except (OSError, ValueError, KeyError, themes.ThemeError) as exc:
            raise HTTPException(422, f"This folder is not a theme Castmaker can install: {exc}") from None
        digest = hashlib.sha256(raw).hexdigest()
        return {"id": manifest.get("id"), "version": manifest.get("version"), "path": str(source),
                "digest": digest, "known": theme_updates.trusted(digest), "hosts": hosts,
                "gigabytes": round(sum(int(row.get("bytes") or 0) for row in models) / 1e9, 2),
                "installed": themes.installed(host.readiness.store.data_root).get("themes", {}).get(manifest.get("id")),
                **theme_fit(manifest, models)}

    def theme_fit(manifest: dict[str, Any], models: list[dict[str, Any]]) -> dict[str, Any]:
        """What the drop box draws: each file it adds or reuses, the renderer's card against its need."""
        from installer import environment
        from installer.local_comfy import adopt
        from server import ladder, local_comfy

        settings = environment.load()
        renderer = ladder.renderer_mode(settings)
        data_root = host.readiness.store.data_root
        try:
            have = {(row["path"], row["sha256"]) for _gid, _wf, rows in adopt._theme_rows(adopt.cached_lock(data_root))
                    for row in rows}
        except Exception:  # noqa: BLE001 -- no lock yet: every file counts as added
            have = set()
        card: dict[str, Any] | None = None
        info: dict[str, Any] = {}
        if renderer == "local":
            assessed = local_comfy.assess(settings)
            if not assessed.get("error"):
                found = assessed["survey"]
                info = found["info"]
                gpu = next((d for d in found["devices"] if d["type"] not in ("cpu", "")), None)
                if gpu is not None:
                    card = {"name": local_comfy._short_card(gpu["name"]), "memory_gb": round(float(gpu["vram_gb"]), 1),
                            "apple": gpu["type"] == "mps"}

        def present(row: dict[str, Any]) -> bool:
            if (row.get("path"), row.get("sha256")) in have:
                return True
            if not info:
                return False
            folder, name = str(row.get("path", "")).split("/", 1) if "/" in str(row.get("path", "")) else ("", "")
            node_field = adopt.LOADER_FOR.get(folder)
            return name in (adopt._listed(info, *node_field) if node_field else adopt._all_listed(info))

        requirements = manifest.get("requirements") if isinstance(manifest.get("requirements"), dict) else {}
        need = float(requirements.get("memory_gb") or local_comfy.KREA2_MEMORY_GB)
        files = [{"name": str(row.get("path", "")).split("/")[-1], "folder": str(row.get("path", "")).split("/")[0],
                  "bytes": int(row.get("bytes") or 0), "have": present(row)} for row in models]
        return {"renderer": renderer, "files": files, "need_gb": need, "card": card,
                "adds_gigabytes": round(sum(f["bytes"] for f in files if not f["have"]) / 1e9, 2)}

    @router.post("/api/studio/themes/inspect")
    def theme_inspect(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """"""
        return inspected(_theme_source(payload))

    @router.post("/api/studio/themes/upload")
    async def theme_upload(request: Request) -> dict[str, Any]:
        """"""
        import shutil
        import uuid
        from installer import themes
        received = bytearray()
        async for chunk in request.stream():
            received.extend(chunk)
            if len(received) > themes.MAX_ZIP:
                raise HTTPException(413, f"This file is larger than a theme can be ({themes.MAX_ZIP // 1_000_000} MB at most).")
        uploads = host.readiness.store.data_root / "theme-uploads"
        if uploads.is_dir():
            for older in uploads.iterdir():
                if older.is_dir() and not older.is_symlink():
                    shutil.rmtree(older, ignore_errors=True)
        try:
            folder = await run_in_threadpool(themes.unpack_zip, bytes(received), uploads / uuid.uuid4().hex)
        except themes.ThemeError as exc:
            raise HTTPException(422, str(exc)) from None
        return inspected(folder)

    @router.get("/api/studio/themes/updates")
    async def theme_updates_check(fresh: int = 0) -> dict[str, Any]:
        """Each installed theme that names an update address: what is installed and what is offered."""
        from installer import themes
        from installer.themes import updates as theme_updates
        try:
            found = await run_in_threadpool(theme_updates.check, host.readiness.store.data_root, fresh=bool(fresh))
        except themes.ThemeError as exc:
            raise HTTPException(409, str(exc)) from None
        return {"themes": found}

    @router.post("/api/studio/themes/update")
    async def theme_update(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """Download the offered release of one theme and answer as an upload does; installing stays the same step."""
        import shutil
        import uuid
        from installer import themes
        from installer.themes import updates as theme_updates
        gid = str(payload.get("id") or "").strip()
        if not themes._ID.fullmatch(gid):
            raise HTTPException(422, "Name the theme to update.")
        uploads = host.readiness.store.data_root / "theme-uploads"
        if uploads.is_dir():
            for older in uploads.iterdir():
                if older.is_dir() and not older.is_symlink():
                    shutil.rmtree(older, ignore_errors=True)
        try:
            folder, _ = await run_in_threadpool(theme_updates.download, host.readiness.store.data_root, gid,
                                                uploads / uuid.uuid4().hex)
        except themes.ThemeError as exc:
            raise HTTPException(422, str(exc)) from None
        return inspected(folder)

    @router.post("/api/studio/restart")
    def restart(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """"""
        if payload.get("confirm") != "restart":
            raise HTTPException(422, "Confirm the restart.")
        from server import app as served
        return {"restarting": served.request_restart()}

    @router.post("/api/studio/themes/install")
    async def theme_install(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        """"""
        source = _theme_source(payload)
        digest = str(payload.get("sha256") or "").strip().lower()
        hosts = [str(one) for one in payload.get("accept_hosts") or []]
        budget = payload.get("model_budget")
        from installer import themes
        if not digest:
            try:
                own = hashlib.sha256((source / "theme.json").read_bytes()).hexdigest()
            except OSError:
                own = ""
            from installer.themes import updates as theme_updates
            if theme_updates.trusted(own):
                digest = own
        await host.stop()
        from engine.core.services import content_defaults
        try:
            receipt = await run_in_threadpool(lambda: themes.install_bundle(
                source, host.readiness.store.data_root, digest, accepted_hosts=hosts, model_budget=budget))
        except themes.ThemeError as exc:
            raise HTTPException(422, str(exc)) from None
        finally:
            if not content_defaults.restart_needed():
                try:
                    await host.start()
                except ModuleError as exc:
                    host.error = str(exc)
            from engine.core import i18n
            i18n.load()
        models = host.theme_models().get(receipt.get("id"))
        restart_required = content_defaults.restart_needed()
        started = bool(models) and not restart_required and await run_in_threadpool(host.prepare_theme_files)
        return {"theme": receipt, "models": models, "started": started, "restart_required": restart_required}

    @router.get("/api/studio/themes/files")
    def theme_files() -> dict[str, Any]:
        """"""
        from farm.runpod import jobs
        held = jobs.read("themes")
        running = None if held is None else {
            "state": held.state, "step": held.step, "seconds": round(held.seconds, 1), "error": held.error,
            "steps_done": held.steps_done, "steps_total": held.steps_total, "detail": dict(held.detail),
            "frames": {gid: {"media_path": row.get("media_path", ""), "skipped": bool(row.get("skipped")),
                             "seconds": row.get("seconds")}
                       for gid, row in ((held.result or {}).get("frames") or {}).items()}}
        return {"pending": host.theme_models(), "job": running}

    @router.post("/api/studio/themes/prepare")
    async def theme_prepare() -> dict[str, Any]:
        """"""
        from farm.runpod import jobs
        held = jobs.read("themes")
        if held is not None and held.state == jobs.RUNNING:
            return {"started": True}
        if not host.theme_models():
            return {"started": False, "reason": "ready"}
        started = await run_in_threadpool(host.prepare_theme_files)
        return {"started": started, "reason": "" if started else "stopped"}

    @router.get("/api/studio/status")
    def status() -> dict[str, Any]:
        return {"installed": host.module.installed(), "running": host.pools is not None,
                "module": host.module.probe()}

    @router.get("/api/studio/media/{file:path}")
    @router.get("/api/studio/media/thumb/{tier}/{file:path}")
    def media(request: Request, file: str, tier: str | None = None) -> Response:
        if not host.module.recently_installed():
            raise HTTPException(404, "Install RPG to open Studio media.")
        stored_root = host.module.catalog.parent / "renders"
        if stored_root.is_symlink():
            raise HTTPException(404, "Studio image storage needs repair.")
        root = stored_root.resolve()

        relative = file.removeprefix("renders/")
        target = (root / relative).resolve()
        if (not target.is_relative_to(root) or not target.is_file()
                or target.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}):
            if target.is_relative_to(root) and target.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                from engine.core import missing_frames
                from engine.core.db import connect
                try:
                    with connect() as connection:
                        missing_frames.note_file(connection, target.name)
                except Exception:  # noqa: BLE001 -- the answer is a 404 either way
                    pass
            raise HTTPException(404, "This Studio image is not available.")
        from server.studio_media import bounded_preview, cache_headers, matches_etag
        headers = cache_headers(target, root, tier)
        if matches_etag(request.headers.get("if-none-match"), headers["ETag"]):
            return Response(status_code=304, headers=headers)
        if tier is not None:
            try:
                target = bounded_preview(target, host.module.catalog.parent / "previews", tier)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from None
        return FileResponse(target, headers=headers)

    app.include_router(router)
    from server.operations import attach as attach_operations
    attach_operations(app, host)
    try:
        host.validate_package()
        from server.catalog_metadata import router as metadata_router
        app.include_router(metadata_router(host))
        for name in ("cards", "scenes", "images", "jobs", "meta", "labels", "wardrobe", "dropins", "keywords", "prompts", "workshop", "pod_loras", "places"):
            module = importlib.import_module(f"engine.core.routes.{name}")
            app.include_router(module.router, prefix="/api/studio", dependencies=[Depends(host.require_catalog_action)])
    except Exception:
        host.error = "RPG application files need repair. Run setup to restore them."

        @app.api_route("/api/studio/{path:path}", methods=["GET", "POST", "PATCH", "PUT", "DELETE"])
        def unavailable(path: str) -> None:
            raise HTTPException(409, host.error)
    return host
