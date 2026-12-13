""""""
from __future__ import annotations

import asyncio
import copy
import hashlib
import importlib
import json
import math
import re
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx

from engine.core import config as engine_config
from installer import environment, runtime
from server.readiness_store import ReadinessStore, StorageError

COMPONENTS = {"runtime": "Your computer", "renderer": "Rendering", "writer": "Prompt assistant"}
STATUSES = {"unconfigured", "checking", "ready", "unavailable", "needs_attention"}
FIELDS = {"renderer_mode", "comfy_url", "comfy_token", "deepinfra_api_key", "deepinfra_model"}
DEFAULT_WRITER_URL = "https://openrouter.ai/api/v1"
MODEL_URL = DEFAULT_WRITER_URL + "/models"
ACCOUNT_URL = DEFAULT_WRITER_URL + "/key"

WRITER_ROUTE_WIRES = (engine_config.PRODUCTION_WIRE, engine_config.CARD_MODEL)
ANSWER_TIMEOUT = 90.0
VERIFY_SECONDS = 300
CHECK_TIMEOUT = 12.0
RECHECK_GRACE_SECONDS = 60
MAX_RESPONSE_BYTES = 64_000_000

class ReadinessError(ValueError):
    """"""

class ConfigurationConflict(ReadinessError):
    """"""

    def __init__(self, revision: int) -> None:
        super().__init__("Connection settings changed in another window. Review the current settings before saving again.")
        self.revision = revision

class ResponseTooLarge(ValueError):
    """"""

    def __init__(self, size: int | None) -> None:
        super().__init__("Response too large")
        self.size = size

def _stamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()

def _component(identifier: str, status: str, code: str, message: str,
               action: str = "check", retryable: bool = True) -> dict[str, Any]:
    return {"id": identifier, "label": COMPONENTS[identifier], "status": status,
            "code": code, "message": message, "checked_at": None,
            "last_success_at": None, "retryable": retryable, "action": action}

def _too_large(identifier: str, size: int | None) -> dict[str, Any]:
    limit = MAX_RESPONSE_BYTES // 1_000_000
    what = "ComfyUI's node list" if identifier == "renderer" else "The prompt assistant's model list"
    said = (f"{what} is {math.ceil(size / 1_000_000)} MB. Castmaker reads at most {limit} MB." if size
            else f"{what} is larger than {limit} MB, the most Castmaker reads.")
    remedy = (" Turn off the custom node packs you do not use, restart ComfyUI, then reconnect." if identifier == "renderer"
              else " Check the prompt assistant's address, then reconnect.")
    return _component(identifier, "needs_attention", "response_too_large", said + remedy, "reconnect")

def _defaults() -> dict[str, Any]:
    return {"schema": 1, "revision": 0, **{key: "" for key in FIELDS}}

def _origin(url: str) -> tuple[str, str | None, int] | None:
    if not url:
        return None
    parsed = urlsplit(url)
    return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)

def _validate_configuration(payload: dict[str, Any], *, stored: bool = False) -> dict[str, str]:
    allowed = FIELDS | ({"schema", "revision", "setup"} if stored else set())
    if set(payload) - allowed:
        raise ReadinessError("Only rendering and prompt assistant settings can be changed here.")
    cleaned: dict[str, str] = {}
    for key in FIELDS & payload.keys():
        value = payload[key]
        if not isinstance(value, str) or len(value) > 4096 or any(ord(c) < 32 for c in value):
            raise ReadinessError("Settings must be plain text without control characters.")
        cleaned[key] = value.strip()
    if "renderer_mode" in cleaned and cleaned["renderer_mode"] not in ({"", "local", "runpod"} if stored else {"", "local", "runpod"}):
        raise ReadinessError("Choose your own ComfyUI or RunPod for rendering.")
    value = cleaned.get("comfy_url", "")
    if value:
        try:
            parsed = urlsplit(value)
            invalid = (parsed.scheme not in {"http", "https"} or not parsed.hostname
                       or parsed.username is not None or parsed.password is not None
                       or bool(parsed.query) or bool(parsed.fragment)
                       or any(c.isspace() for c in value) or "\\" in value)
            parsed.port
        except ValueError:
            invalid = True
        if invalid:
            raise ReadinessError("Enter an HTTP or HTTPS ComfyUI address. Put its token in the token field.")
        cleaned["comfy_url"] = value.rstrip("/")
    model = cleaned.get("deepinfra_model", "")
    if model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", model):
        raise ReadinessError("Choose a model identifier from OpenRouter's available models.")
    if cleaned.get("renderer_mode") == "runpod" and value and not value.startswith("https://"):
        raise ReadinessError("Use the HTTPS ComfyUI address provided by your RunPod instance.")
    return cleaned

def validate_saved_configuration(data: dict[str, Any]) -> dict[str, Any]:
    if type(data.get("schema")) is not int or data.get("schema") != 1 or type(data.get("revision")) is not int or data["revision"] < 0:
        raise ValueError
    if not FIELDS.issubset(data):
        raise ValueError
    values = _validate_configuration(data, stored=True)
    setup = data.get("setup", {})
    from installer.connections import SETUP_KEYS
    if not isinstance(setup, dict) or set(setup) - SETUP_KEYS or any(not isinstance(v, str) or len(v) > 4096 or any(ord(c) < 32 for c in v) for v in setup.values()):
        raise ValueError
    if setup.get("WRITER_URL"):
        _validate_configuration({"comfy_url": setup["WRITER_URL"]})
    from installer.connections import FORMER_WRITER_MODEL_DEFAULTS, WRITER_MODEL_DEFAULT, WRITER_URL
    if (setup.get("WRITER_URL") or WRITER_URL).rstrip("/") == WRITER_URL and values.get("deepinfra_model") in FORMER_WRITER_MODEL_DEFAULTS:
        values = {**values, "deepinfra_model": WRITER_MODEL_DEFAULT}
    return {"schema": 1, "revision": data["revision"], **values, "setup": setup}

class ReadinessService:
    """"""

    def __init__(self, data_root: Path, *, transport: Any = None,
                 clock: Callable[[], float] = time.time,
                 module_probe: Callable[[], dict[str, Any]] | None = None) -> None:
        self.store = ReadinessStore(data_root)
        self.transport = transport
        self.clock = clock
        self.module_probe = module_probe
        self.renderer_probe: Callable[[dict[str, Any]], dict[str, Any]] | None = None
        self.session_id = uuid.uuid4().hex
        self.active: set[str] = set()
        self.settled: dict[str, dict[str, str]] = {}

    def _config(self) -> tuple[dict[str, Any], str | None]:
        data, issue = self.store.read("config.json")
        if data is None:
            return _defaults(), issue
        try:
            return validate_saved_configuration(data), issue
        except ValueError:
            return _defaults(), "damaged_file"

    def _empty_state(self, config: dict[str, Any]) -> dict[str, Any]:
        return {"schema": 1, "revision": 0, "config_revision": config["revision"],
                "checked_at": None, "available_models": [], "components": {
                    "runtime": _component("runtime", "needs_attention", "not_checked", "Check this computer to prepare your studio."),
                    "renderer": _component("renderer", "unconfigured", "renderer_unconfigured", "Choose where to render your images.", "configure"),
                    "writer": _component("writer", "unconfigured", "writer_unconfigured", "Connect OpenRouter for the prompt assistant.", "configure"),
                }}

    def _state(self, config: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        data, issue = self.store.read("state.json")
        if data is None:
            return self._empty_state(config), issue
        try:
            if (data.get("schema") != 1 or type(data.get("revision")) is not int
                    or type(data.get("config_revision")) is not int
                    or data["revision"] < 0 or not isinstance(data.get("components"), dict)
                    or not isinstance(data.get("available_models"), list)):
                raise ValueError
            for identifier in COMPONENTS:
                entry = data["components"][identifier]
                if entry["status"] not in STATUSES or entry["id"] != identifier:
                    raise ValueError
                for key in ("code", "message", "action"):
                    if not isinstance(entry[key], str):
                        raise ValueError
                if not isinstance(entry.get("label"), str) or type(entry.get("retryable")) is not bool:
                    raise ValueError
                for key in ("checked_at", "last_success_at"):
                    if entry.get(key) is not None:
                        datetime.fromisoformat(entry[key])
                if entry["status"] == "ready" and (not isinstance(entry.get("expires_at"), (int, float))
                                                      or not math.isfinite(entry["expires_at"])
                                                      or not isinstance(entry.get("session_id"), str)
                                                      or not entry.get("checked_at")
                                                      or not entry.get("last_success_at")):
                    raise ValueError
            if any(not isinstance(model, str) for model in data["available_models"]):
                raise ValueError
            if data["checked_at"] is not None:
                datetime.fromisoformat(data["checked_at"])
            return data, issue
        except (KeyError, TypeError, ValueError, AttributeError):
            return self._empty_state(config), "damaged_file"

    def _module(self) -> dict[str, Any]:
        fallback = {"id": "rpg", "status": "unavailable", "code": "module_not_verified",
                    "message": "RPG installation and its required assets have not been verified."}
        if self.module_probe is None:
            return fallback
        try:
            result = self.module_probe()
            if not isinstance(result, dict) or result.get("status") not in STATUSES:
                return fallback
            available = result.get("available_recipes")
            unavailable = result.get("unavailable_recipes")
            return {"id": "rpg", "status": result["status"],
                    "code": str(result.get("code", "module_not_verified")),
                    "message": str(result.get("message", fallback["message"])),
                    "installed": result.get("installed") is True,
                    "available_recipes": available if isinstance(available, list) else [],
                    "unavailable_recipes": unavailable if isinstance(unavailable, dict) else {}}
        except Exception:
            return {**fallback, "code": "module_check_failed",
                    "message": "RPG needs another check. Your saved setup is still available."}

    def _snapshot(self, config: dict[str, Any], state: dict[str, Any],
                  config_issue: str | None, state_issue: str | None) -> dict[str, Any]:
        components = []
        for identifier in COMPONENTS:
            entry = copy.deepcopy(state["components"][identifier])
            changed = state["config_revision"] != config["revision"]
            interrupted = entry["status"] == "checking" and entry.get("operation") not in self.active
            expired = entry["status"] == "ready" and (entry.get("session_id") != self.session_id
                                                       or entry.get("expires_at", 0) <= self.clock())
            if changed or interrupted or expired or state_issue or config_issue:
                code = ("storage_needs_attention" if state_issue or config_issue else
                        "configuration_changed" if changed else
                        "check_interrupted" if interrupted else "verification_expired")
                entry.update(status="needs_attention", code=code,
                             message=("Restore your settings and reconnect to continue." if config_issue else
                                      "Check again to resume from your saved setup."),
                             retryable=True, action="configure" if config_issue else "check")
            components.append({key: entry.get(key) for key in (
                "id", "label", "status", "code", "message", "checked_at", "last_success_at", "retryable", "action")})
        by_id = {entry["id"]: entry for entry in components}
        module = self._module()
        stage = ("setup" if by_id["runtime"]["status"] != "ready" else
                 "rendering" if by_id["renderer"]["status"] != "ready" else
                 "rpg" if by_id["writer"]["status"] != "ready" or module["status"] != "ready" else "studio")
        issues = []
        for name, issue in (("settings", config_issue), ("progress", state_issue)):
            if issue:
                issues.append({"code": f"{name}_{issue}",
                               "message": f"Saved {name} could not be read safely. The original file will be preserved when repaired.",
                               "action": "configure" if name == "settings" else "check"})
        secrets = [config[key] for key in ("comfy_token", "deepinfra_api_key") if config[key]]
        models = [model for model in state["available_models"]
                  if not any(secret in model for secret in secrets)]
        return {"revision": state["revision"], "configuration_revision": config["revision"],
                "checked_at": state["checked_at"],
                "components": components, "stage": stage, "renderer_mode": config["renderer_mode"],
                "configuration": {"comfy_url": config["comfy_url"],
                                  "comfy_token_set": bool(config["comfy_token"]),
                                  "deepinfra_api_key_set": bool(config["deepinfra_api_key"]),
                                  "deepinfra_model": config["deepinfra_model"],
                                  "deepinfra_url": config.get("setup", {}).get("WRITER_URL") or DEFAULT_WRITER_URL},
                "available_models": models, "module": module, "issues": issues}

    def snapshot(self) -> dict[str, Any]:
        with self.store.lock:
            config, config_issue = self._config()
            state, state_issue = self._state(config)
            return self._snapshot(config, state, config_issue, state_issue)

    def recently_verified(self, identifiers: tuple[str, ...]) -> bool:
        """"""
        with self.store.lock:
            config, config_issue = self._config()
            state, state_issue = self._state(config)
            if config_issue or state_issue or state["config_revision"] != config["revision"]:
                return False
            for identifier in identifiers:
                entry = state["components"][identifier]
                rechecking = entry["status"] == "checking" and entry.get("operation") in self.active
                if ((entry["status"] != "ready" and not rechecking) or entry.get("session_id") != self.session_id
                        or not entry.get("last_success_at")
                        or entry.get("expires_at", 0) + RECHECK_GRACE_SECONDS <= self.clock()):
                    return False
            return True

    def machine_seen(self) -> dict[str, Any]:
        """"""
        with self.store.lock:
            config, config_issue = self._config()
            state, state_issue = self._state(config)
        entry = state["components"]["renderer"]
        answered = (not config_issue and not state_issue and entry.get("status") == "ready"
                    and entry.get("session_id") == self.session_id and state["config_revision"] == config["revision"])
        return {"address": bool(config["comfy_url"]), "answered": answered,
                "current": answered and entry.get("expires_at", 0) > self.clock(),
                "verified_at": entry.get("expires_at", 0) - VERIFY_SECONDS if answered else 0.0}

    def configure(self, payload: dict[str, Any], *, setup: dict[str, str] | None = None) -> dict[str, Any]:
        fields = dict(payload)
        expected = fields.pop("expected_revision", None)
        if "expected_revision" in payload and (type(expected) is not int or expected < 0):
            raise ReadinessError("The expected settings revision must be a nonnegative integer.")
        values = _validate_configuration(fields)
        if not values and setup is None:
            raise ReadinessError("Provide the rendering or prompt assistant settings to save.")
        with self.store.transaction():
            config, config_issue = self._config()
            if expected is not None and expected != config["revision"]:
                raise ConfigurationConflict(config["revision"])
            state, state_issue = self._state(config)
            updated = {**config, **values}
            if setup is not None:
                from installer.connections import SETUP_KEYS
                if set(setup) - SETUP_KEYS or any(not isinstance(v, str) or len(v) > 4096 or any(ord(c) < 32 for c in v) for v in setup.values()):
                    raise ReadinessError("Invalid installation setting.")
                if setup.get("WRITER_URL"):
                    _validate_configuration({"comfy_url": setup["WRITER_URL"]})
                updated["setup"] = {**config.get("setup", {}), **setup}
            old_writer_url = config.get("setup", {}).get("WRITER_URL") or DEFAULT_WRITER_URL
            writer_url = updated.get("setup", {}).get("WRITER_URL") or DEFAULT_WRITER_URL
            if _origin(old_writer_url) != _origin(writer_url) and "deepinfra_api_key" not in values:
                updated["deepinfra_api_key"] = ""
            if updated["deepinfra_api_key"] and updated["deepinfra_api_key"] in writer_url:
                raise ReadinessError("Keep prompt assistant credentials in the dedicated API key field.")
            token_cleared = ("comfy_token" not in values
                             and _origin(updated["comfy_url"]) != _origin(config["comfy_url"])
                             and bool(config["comfy_token"]))
            if token_cleared:
                updated["comfy_token"] = ""
            if updated["renderer_mode"] == "runpod" and updated["comfy_url"] and not updated["comfy_url"].startswith("https://"):
                raise ReadinessError("Use the HTTPS ComfyUI address provided by your RunPod instance.")
            for key in ("comfy_token", "deepinfra_api_key"):
                if updated[key] and any(updated[key] in updated[field] for field in ("comfy_url", "deepinfra_model")):
                    raise ReadinessError("Keep credentials in their dedicated token or API key field.")
            affected = set()
            if config_issue or any(updated[key] != config[key] for key in ("renderer_mode", "comfy_url", "comfy_token")):
                affected.add("renderer")
            if config_issue or any(updated[key] != config[key] for key in ("deepinfra_api_key", "deepinfra_model")) or updated.get("setup", {}).get("WRITER_URL") != config.get("setup", {}).get("WRITER_URL"):
                affected.add("writer")
            if not affected and not state_issue and updated.get("setup") == config.get("setup"):
                return self._snapshot(config, state, config_issue, state_issue)
            updated["revision"] += 1
            for identifier in affected:
                previous = state["components"][identifier]
                state["components"][identifier] = _component(identifier, "needs_attention", "configuration_changed",
                                                              "Settings saved. Check the connection to continue.")
                state["components"][identifier]["last_success_at"] = previous.get("last_success_at")
                if identifier == "renderer" and token_cleared:
                    state["components"][identifier]["message"] = (
                        "Address saved. The previous connection token was cleared. Add a token if this service requires one.")
            if "writer" in affected:
                state["available_models"] = []
            state["config_revision"] = updated["revision"]
            state["revision"] += 1
            self.store.write("config.json", updated, preserve=bool(config_issue))
            self.store.write("state.json", state, preserve=bool(state_issue))
            return self._snapshot(updated, state, None, None)

    def configure_setup(self, changes: dict[str, str], *, initial: dict[str, str] | None = None) -> dict[str, Any]:
        """"""
        from installer.connections import CONNECTION_KEYS, SETUP_KEYS, WRITER_URL
        allowed = set(CONNECTION_KEYS) | SETUP_KEYS | {"SETUP_RENDERER_MODE", "WRITER_URL"}
        if set(changes) - allowed:
            raise ReadinessError("This setting cannot be changed during an active installation.")
        if any(not isinstance(v, str) or len(v) > 4096 or any(ord(c) < 32 for c in v) for v in changes.values()):
            raise ReadinessError("Settings must be plain text without control characters.")
        supplied = dict(changes)
        if initial is not None and not (self.store.directory / "config.json").exists():
            supplied = {**{k: v for k, v in initial.items() if k in allowed}, **supplied}
        writer_url = supplied.get("WRITER_URL", "").strip().rstrip("/")
        if writer_url:
            try:
                endpoint = urlsplit(writer_url)
                invalid = endpoint.scheme not in {"http", "https"} or not endpoint.hostname or endpoint.username is not None or endpoint.password is not None or endpoint.query or endpoint.fragment or any(c.isspace() for c in writer_url) or "\\" in writer_url
                endpoint.port
            except ValueError:
                invalid = True
            if invalid:
                raise ReadinessError("Enter an HTTP or HTTPS prompt assistant address without credentials or query parameters.")
            supplied["WRITER_URL"] = writer_url
        values = {field: supplied[key] for key, field in CONNECTION_KEYS.items() if key in supplied}
        if values.get("deepinfra_api_key") and not values.get("deepinfra_model") \
                and (supplied.get("WRITER_URL") or WRITER_URL) == WRITER_URL:
            
            current, _ = self._config()
            if not current.get("deepinfra_model"):
                from installer.connections import WRITER_MODEL_DEFAULT
                values["deepinfra_model"] = WRITER_MODEL_DEFAULT
        if "SETUP_RENDERER_MODE" in supplied:
            mode = supplied["SETUP_RENDERER_MODE"]
            if mode not in {"", "local", "rented"}:
                raise ReadinessError("Choose local ComfyUI or Runpod.")
            values["renderer_mode"] = {"rented": "runpod", "local": "local", "": ""}[mode]
        elif supplied.get("COMFY_URL"):
            values["renderer_mode"] = "runpod" if ".proxy.runpod.net" in supplied["COMFY_URL"] else "local"
        return self.configure(values, setup={k: supplied[k] for k in SETUP_KEYS if k in supplied})

    def check(self, component: str = "all") -> dict[str, Any]:
        if component not in {*COMPONENTS, "all"}:
            raise ReadinessError("Choose this computer, rendering, or the prompt assistant to reconnect.")
        identifiers = list(COMPONENTS) if component == "all" else [component]
        operation = uuid.uuid4().hex
        with self.store.transaction():
            config, config_issue = self._config()
            state, state_issue = self._state(config)
            if config_issue:
                return self._snapshot(config, state, config_issue, state_issue)
            if any(state["components"][key].get("operation") in self.active for key in identifiers):
                return self._snapshot(config, state, None, state_issue)
            for identifier in identifiers:
                entry = state["components"][identifier]
                entry.update(status="checking", code="checking", message="Checking your connection…",
                             action="none", operation=operation, retryable=False)
            state["config_revision"] = config["revision"]
            state["revision"] += 1
            self.store.write("state.json", state, preserve=bool(state_issue))
            self.active.add(operation)
        try:
            results = asyncio.run(self._checks(identifiers, config))
            with self.store.transaction():
                current, config_issue = self._config()
                state, state_issue = self._state(current)
                if config_issue or state_issue or current["revision"] != config["revision"]:
                    self.active.discard(operation)
                    return self._snapshot(current, state, config_issue, state_issue)
                now = self.clock()
                for identifier, result in results.items():
                    previous = state["components"][identifier]
                    if previous.get("operation") != operation:
                        continue
                    result.update(checked_at=_stamp(now), last_success_at=previous.get("last_success_at"),
                                  session_id=self.session_id, expires_at=now + VERIFY_SECONDS)
                    if result["status"] == "ready":
                        result["last_success_at"] = _stamp(now)
                    if identifier == "writer":
                        state["available_models"] = result.pop("available_models", [])
                    state["components"][identifier] = result
                    self.settled[identifier] = {key: result[key] for key in ("status", "code", "message")}
                state["checked_at"] = _stamp(now)
                state["revision"] += 1
                self.store.write("state.json", state)
                return self._snapshot(current, state, None, None)
        finally:
            with self.store.lock:
                self.active.discard(operation)

    async def _checks(self, identifiers: list[str], config: dict[str, Any]) -> dict[str, dict[str, Any]]:
        async def one(identifier: str) -> tuple[str, dict[str, Any]]:
            if identifier == "runtime":
                return identifier, self._runtime()
            try:
                probe = self._renderer(config) if identifier == "renderer" else self._writer(config)
                return identifier, await asyncio.wait_for(probe, timeout=CHECK_TIMEOUT)
            except (TimeoutError, httpx.TimeoutException):
                return identifier, _component(identifier, "unavailable", "connection_timeout",
                                               "The service took too long to respond. Check its connection and reconnect.", "reconnect")
            except (httpx.RequestError, OSError):
                return identifier, _component(identifier, "unavailable", "connection_unavailable",
                                               "The service could not be reached. Check that it is running and reconnect.", "reconnect")
            except ResponseTooLarge as error:
                return identifier, _too_large(identifier, error.size)
            except (ValueError, TypeError, KeyError):
                return identifier, _component(identifier, "needs_attention", "unexpected_response",
                                               "The service returned an unexpected response. Check its address and reconnect.", "reconnect")
            except Exception:
                return identifier, _component(identifier, "needs_attention", "check_failed",
                                               "This connection could not be verified. Reconnect to try again; your settings are saved.", "reconnect")
        return dict(await asyncio.gather(*(one(identifier) for identifier in identifiers)))

    def _runtime(self) -> dict[str, Any]:
        if sys.version_info < (3, 11):
            return _component("runtime", "needs_attention", "python_version", "Python 3.11 or newer is required. Run setup to repair this computer.", "run_setup")
        try:
            for name in ("fastapi", "uvicorn", "httpx", "PIL", "yaml", "sqlite3"):
                importlib.import_module(name)
        except Exception:
            return _component("runtime", "needs_attention", "dependency_missing", "An application dependency is unavailable. Run setup to repair it.", "run_setup")
        if runtime.is_inside_checkout(self.store.data_root):
            return _component("runtime", "needs_attention", "data_inside_checkout", "Choose a data folder outside the application folder and run setup again.", "run_setup")
        try:
            self.store.data_root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryFile(dir=self.store.data_root) as probe:
                probe.write(b"castden")
                probe.flush()
        except OSError:
            return _component("runtime", "needs_attention", "data_unwritable", "The data folder is not writable. Check free space and permissions, then run setup again.", "run_setup")
        return _component("runtime", "ready", "runtime_verified", "Python, application dependencies, and your data folder are ready.", "none")

    async def _json(self, client: httpx.AsyncClient, url: str, token: str) -> tuple[int, Any]:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with client.stream("GET", url, headers=headers) as response:
            if response.status_code != 200:
                return response.status_code, None
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > MAX_RESPONSE_BYTES:
                raise ResponseTooLarge(int(declared))
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise ResponseTooLarge(None)
            return response.status_code, json.loads(body)

    def _http_issue(self, identifier: str, status: int) -> dict[str, Any] | None:
        if status == 200:
            return None
        if status in {401, 403}:
            return _component(identifier, "needs_attention", "credentials_rejected", "The service did not accept these credentials. Update them and reconnect.", "configure")
        if status == 429 or status >= 500:
            return _component(identifier, "unavailable", "service_busy", "The service is temporarily unavailable. Reconnect in a moment.", "reconnect")
        return _component(identifier, "needs_attention", "endpoint_unavailable", "The required service endpoint is unavailable. Check the connection settings and reconnect.", "configure")

    async def _renderer(self, config: dict[str, Any]) -> dict[str, Any]:
        if not config["renderer_mode"]:
            return _component("renderer", "unconfigured", "renderer_unconfigured", "Choose where to render your images.", "configure")
        if not config["comfy_url"]:
            message = ("Connect an existing RunPod ComfyUI instance using its HTTPS address. Managed installation is not available yet."
                       if config["renderer_mode"] == "runpod" else "Enter the address of your running ComfyUI service.")
            return _component("renderer", "unconfigured", "renderer_address_required", message, "configure")
        async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False, transport=self.transport) as client:
            status, stats = await self._json(client, config["comfy_url"] + "/system_stats", config["comfy_token"])
            issue = self._http_issue("renderer", status)
            if issue:
                return issue
            if not isinstance(stats, dict) or not isinstance(stats.get("system"), dict) or not isinstance(stats.get("devices"), list):
                raise ValueError("Not a ComfyUI service")
            status, nodes = await self._json(client, config["comfy_url"] + "/object_info", config["comfy_token"])
            issue = self._http_issue("renderer", status)
            if issue:
                return issue
            if not isinstance(nodes, dict) or not nodes or any(not isinstance(node, dict) for node in nodes.values()):
                raise ValueError("No ComfyUI capabilities")
        result = _component("renderer", "ready", "renderer_connected", "ComfyUI is connected and its node catalog is available. RPG compatibility is checked separately.", "none")
        if self.renderer_probe is not None:
            try:
                result["rpg"] = self.renderer_probe(nodes)
            except Exception:
                result["rpg"] = {"status": "needs_attention", "message": "RPG's renderer requirements could not be checked. Repair RPG and reconnect."}
        return result

    async def _writer(self, config: dict[str, Any]) -> dict[str, Any]:
        base = config.get("setup", {}).get("WRITER_URL") or DEFAULT_WRITER_URL
        if base != DEFAULT_WRITER_URL:
            async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                status, catalog = await self._json(client, base.rstrip("/") + "/models", config["deepinfra_api_key"])
            issue = self._http_issue("writer", status)
            if issue:
                return issue
            if not isinstance(catalog, dict) or not isinstance(catalog.get("data"), list):
                raise ValueError("Unexpected model catalog")
            models = sorted({entry["id"] for entry in catalog["data"] if isinstance(entry, dict) and isinstance(entry.get("id"), str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", entry["id"])})
            ready = bool(config["deepinfra_model"]) and config["deepinfra_model"] in models
            result = _component("writer", "ready" if ready else "needs_attention", "writer_connected" if ready else "writer_model_unavailable", "The service lists your selected model. Generation has not been tested." if ready else "Choose a model listed by the prompt assistant and reconnect.", "none" if ready else "configure")
            secrets = [config[k] for k in ("comfy_token", "deepinfra_api_key") if config[k]]
            result["available_models"] = [m for m in models if not any(k in m for k in secrets)]
            return result
        if not config["deepinfra_api_key"]:
            return _component("writer", "unconfigured", "writer_key_required", "Add your OpenRouter API key to connect the prompt assistant.", "configure")
        async with httpx.AsyncClient(timeout=5, follow_redirects=False, trust_env=False, transport=self.transport) as client:
            status, account = await self._json(client, ACCOUNT_URL, config["deepinfra_api_key"])
            issue = self._http_issue("writer", status)
            if issue:
                return issue
            key_info = account.get("data") if isinstance(account, dict) else None
            if not isinstance(key_info, dict):
                raise ValueError("Unexpected account response")
            remaining = key_info.get("limit_remaining")
            if remaining is not None and (type(remaining) not in (int, float) or not math.isfinite(remaining)):
                raise ValueError("Unexpected account response")
            if remaining is not None and remaining <= 0:
                return _component("writer", "needs_attention", "writer_account_limited",
                                  "OpenRouter accepted your key, but it has no credit left to spend. Add credit or raise the key's limit, then reconnect.", "reconnect")
            status, catalog = await self._json(client, MODEL_URL, config["deepinfra_api_key"])
            issue = self._http_issue("writer", status)
            if issue:
                return issue
            if not isinstance(catalog, dict) or not isinstance(catalog.get("data"), list):
                raise ValueError("Unexpected model catalog")
            chat_models = set()
            for entry in catalog["data"]:
                if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
                    continue
                architecture = entry.get("architecture")
                outputs = architecture.get("output_modalities") if isinstance(architecture, dict) else None
                if (not isinstance(outputs, list) or not all(isinstance(kind, str) for kind in outputs)
                        or "text" not in outputs):
                    continue
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,255}", entry["id"]):
                    chat_models.add(entry["id"])
        routed = sorted(set(WRITER_ROUTE_WIRES) & chat_models)
        missing = [wire for wire in WRITER_ROUTE_WIRES if wire not in chat_models]
        if config["deepinfra_model"] not in ("", WRITER_ROUTE_WIRES[0]):
            result = _component("writer", "needs_attention", "writer_model_not_routed",
                                f"On OpenRouter, Castmaker writes with {WRITER_ROUTE_WIRES[0]} and {WRITER_ROUTE_WIRES[1]}. "
                                "Clear the writer model in setup, or enter your own writer address, then reconnect.", "configure")
        elif missing:
            result = _component("writer", "needs_attention", "writer_model_unavailable",
                                f"OpenRouter does not list {' or '.join(missing)} as a text model for this key. "
                                "Castmaker needs both writing models. Check the key's model settings on OpenRouter, then reconnect.", "configure")
        else:
            result = _component("writer", "ready", "writer_connected", "OpenRouter accepted your key and lists both writing models. Generation has not been tested.", "none")
        result["available_models"] = routed
        return result

ANSWER_PROMPT = "Reply with the single word: ready."

def writer_answers(url: str, model: str, key: str, *, transport: Any = None,
                   timeout: float = ANSWER_TIMEOUT) -> list[dict[str, Any]]:
    """"""
    from engine.core.providers import local
    with engine_config.writer_connection(url, model, key):
        names = [engine_config.optional("LOCAL_WRITER_MODEL")]
        card = engine_config.optional("CARD_WRITER_MODEL").partition(":")[2]
        if card and card not in names:
            names.append(card)
        return [_answer(local, name, key, transport, timeout) for name in names if name]

def _answer(local: Any, name: str, key: str, transport: Any, timeout: float) -> dict[str, Any]:
    row: dict[str, Any] = {"model": name, "wire": name, "hosts": [], "zdr": None, "ok": False, "host": "", "error": ""}
    try:
        route = local._route_for(name)
    except local.WriterRefused as exc:
        row["error"] = str(exc)
        return row
    if route is None:
        base, token = engine_config.optional("LOCAL_WRITER_URL"), engine_config.optional("LOCAL_WRITER_KEY")
        provider = None
    else:
        base, token = route["url"], route["key"]
        row.update(wire=route["wire"], hosts=list(route["hosts"]), zdr=route["zdr"])
        provider = {"order": list(route["hosts"]), "only": list(route["hosts"]),
                    "allow_fallbacks": False, "data_collection": "deny"}
        if route["zdr"]:
            provider["zdr"] = True
    payload: dict[str, Any] = {"model": row["wire"], "messages": [{"role": "user", "content": ANSWER_PROMPT}],
                               "max_completion_tokens": 1024}
    if provider is not None:
        payload["provider"] = provider
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False, transport=transport) as client:
            response = client.post(base.rstrip("/") + "/chat/completions", json=payload, headers=headers)
        body = response.json() if response.content else {}
    except httpx.TimeoutException:
        row["error"] = f"{row['wire']} did not answer within {int(timeout)} seconds. Wait a moment, then test the writer again."
        return row
    except (httpx.HTTPError, ValueError) as exc:
        row["error"] = f"{row['wire']} could not be reached: {type(exc).__name__}. Check your connection, then test the writer again."
        return row
    served = str(body.get("provider") or "") if isinstance(body, dict) else ""
    row["host"] = served
    if response.status_code != 200 or not isinstance(body, dict) or not body.get("choices"):
        error = body.get("error") if isinstance(body, dict) else None
        said = str(error.get("message") or "") if isinstance(error, dict) else ""
        if key:
            said = said.replace(key, "[key]")
        row["error"] = (f"{row['wire']} did not answer (HTTP {response.status_code})"
                        + (f": {said[:200]}" if said else "")
                        + ". Check the key's credit and model settings on OpenRouter, then test the writer again.")
        return row
    if row["hosts"] and served.replace(" ", "").lower() not in {host.lower() for host in row["hosts"]}:
        row["error"] = (f"{row['wire']} was served by {served or 'an unnamed host'}, outside its hosts "
                        f"({', '.join(row['hosts'])}). Report this before you write anything, then test the writer again.")
        return row
    row["ok"] = True
    return row

_services: dict[str, ReadinessService] = {}
_services_lock = threading.Lock()

WRITER_TEST = "writer-test.json"

def writer_connection(settings: dict[str, str]) -> tuple[str, str, str]:
    """"""
    from installer.connections import WRITER_URL
    key = environment.value(settings, "WRITER_API_KEY")
    url = environment.value(settings, "WRITER_URL").rstrip("/") or (WRITER_URL if key else "")
    return url, environment.value(settings, "WRITER_MODEL"), key

def _writer_test_mark(settings: dict[str, str]) -> str:
    """"""
    url, model, key = writer_connection(settings)
    named = WRITER_ROUTE_WIRES if engine_config.on_router(url) else (model,)
    return hashlib.sha256("\0".join((url, key, *named)).encode("utf-8")).hexdigest()

def record_writer_test(settings: dict[str, str], passed: bool) -> None:
    """"""
    store = ReadinessStore(runtime.data_directory(settings))
    with store.transaction():
        store.write(WRITER_TEST, {"mark": _writer_test_mark(settings) if passed else "",
                                  "tested_at": _stamp(time.time())})

def writer_tested(settings: dict[str, str]) -> bool:
    """"""
    if not writer_connection(settings)[0]:
        return False
    try:
        held, issue = ReadinessStore(runtime.data_directory(settings)).read(WRITER_TEST)
    except (StorageError, runtime.RuntimeLocationError):
        return False
    return issue is None and held is not None and held.get("mark") == _writer_test_mark(settings)

def get_service() -> ReadinessService:
    data_root = runtime.data_directory(environment.load())
    with _services_lock:
        key = str(data_root)
        if key not in _services:
            _services[key] = ReadinessService(data_root)
        return _services[key]
