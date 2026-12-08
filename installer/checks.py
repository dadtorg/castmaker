""""""
from __future__ import annotations

import functools
import importlib
import importlib.metadata as metadata
import json
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from installer import environment, runtime
from installer.probe import ProbeError, get_json, redact, status_code

ROOT = Path(__file__).resolve().parent.parent
RECIPE_BANK = ROOT / "farm" / "recipes.json"
MIGRATIONS = ROOT / "migrations"
PYPROJECT = ROOT / "pyproject.toml"

REQUIRED_PYTHON = (3, 11)

WEB = ROOT / "web"

DEFAULT_COMFY_URL = "http://127.0.0.1:8188"

PASS = "PASS"
FAIL = "FAIL"
NOTE = "NOTE"

@dataclass(frozen=True)
class Result:
    """"""

    name: str
    status: str
    summary: str
    remedy: tuple[str, ...] = ()

    absent: bool = False

    detail: str = ""

@dataclass
class Renderer:
    """"""

    url: str
    token: str
    timeout: float = 10.0
    _stats: dict[str, Any] | None = field(default=None, init=False)
    _inventory: dict[str, list[str]] | None = field(default=None, init=False)
    _failure: ProbeError | None = field(default=None, init=False)

    def _ask(self, endpoint: str) -> Any:
        """"""
        if self._failure is not None:
            raise self._failure
        try:
            data, _ = get_json(
                f"{self.url}/{endpoint}", timeout=self.timeout, token=self.token
            )
        except ProbeError as exc:
            self._failure = exc
            raise
        return data

    def stats(self) -> dict[str, Any]:
        if self._stats is None:
            data = self._ask("system_stats")
            self._stats = data if isinstance(data, dict) else {}
        return self._stats

    def inventory(self) -> dict[str, list[str]]:
        """"""
        if self._inventory is None:
            data = self._ask("object_info")

            self._inventory = {
                "checkpoints": sorted(set(
                    _loader_options(data, "CheckpointLoaderSimple", "ckpt_name")
                    + _loader_options(data, "UNETLoader", "unet_name"))),
                "adapters": sorted(set(
                    _loader_options(data, "LoraLoader", "lora_name")
                    + _loader_options(data, "LoraLoaderModelOnly", "lora_name"))),
            }
        return self._inventory

def short(path: Path) -> str:
    """"""
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)

def _loader_options(object_info: Any, node: str, field_name: str) -> list[str]:
    """"""
    if not isinstance(object_info, dict):
        return []
    spec = object_info.get(node)
    if not isinstance(spec, dict):
        return []
    required = (spec.get("input") or {}).get("required") or {}
    entry = required.get(field_name)

    if isinstance(entry, list) and entry and isinstance(entry[0], list):
        return [str(option) for option in entry[0]]
    return []

def check_settings_file() -> Result:
    """"""
    said = environment.trouble()
    if not said:
        return Result("settings file", PASS,
                      f"readable at {short(environment.ENV_FILE)}"
                      if environment.ENV_FILE.exists()
                      else "none yet, which is the state of a fresh clone")
    return Result(
        "settings file", FAIL,
        f"{short(environment.ENV_FILE)} could not be read whole",
        tuple(said.splitlines()) + (
            "",
            "Every line it could not decode has been ignored rather than",
            "guessed at, so a setting you believe is set may be absent below.",
        ),
        detail=said,
    )

def check_python() -> Result:
    found = ".".join(str(part) for part in sys.version_info[:3])
    wanted = ".".join(str(part) for part in REQUIRED_PYTHON)
    if sys.version_info >= REQUIRED_PYTHON:
        return Result("python", PASS, f"python {found} at {sys.executable}")
    return Result(
        "python", FAIL,
        f"python {found} is too old -- {wanted} or newer is required",
        (
            f"Found {found} at {sys.executable}.",
            f"Install Python {wanted} or newer, then run this again with that",
            "interpreter. Nothing below this line was measured against the",
            "version the application will actually run on.",
        ),
    )

def _declared_dependencies() -> list[str]:
    """"""
    import tomllib     

    data = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    requirements = (data.get("project") or {}).get("dependencies") or []
    names = []
    for requirement in requirements:

        name = re.split(r"[\[<>=!~;\s]", str(requirement), maxsplit=1)[0].strip()
        if name:
            names.append(name)
    return names

def _normalised(distribution: str) -> str:
    """"""
    return re.sub(r"[-_.]+", "-", distribution).lower()

@functools.lru_cache(maxsize=64)
def _modules_of(name: str) -> list[str]:
    """"""
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return []

    declared = dist.read_text("top_level.txt")
    if declared:
        found = {line.strip() for line in declared.splitlines() if line.strip()}
    else:
        found = set()
        for path in dist.files or ():
            head = path.parts[0] if path.parts else ""
            found.add(head[:-3] if head.endswith(".py") else head)

    return sorted(module for module in found if module.isidentifier())

@functools.lru_cache(maxsize=1)
def _installed_modules() -> dict[str, list[str]]:
    """"""
    from importlib.metadata import packages_distributions

    provided: dict[str, list[str]] = {}
    for module, distributions in packages_distributions().items():
        for name in distributions:
            provided.setdefault(_normalised(name), []).append(module)
    return provided

def forget_installed_modules() -> None:
    """"""
    _modules_of.cache_clear()
    _installed_modules.cache_clear()

def _public(modules: list[str]) -> list[str]:
    """"""
    public = [module for module in modules if not module.startswith("_")]
    return public or modules

def _web_dependencies() -> tuple[str, tuple[str, ...]]:
    """"""
    manifest = WEB / "package.json"
    modules = WEB / "node_modules"
    if not manifest.exists():
        return "no browser application in this checkout", ()
    if not modules.is_dir():
        return "browser dependencies are not installed", (
            "Nothing in Python notices this: the symptom is a page that never",
            f"loads, which reads as a different fault. {short(manifest)} says",
            "what it needs:",
            f"    cd {short(WEB)} && npm install",
        )
    if manifest.stat().st_mtime > modules.stat().st_mtime:
        return "browser dependencies are older than package.json", (
            f"{short(manifest)} changed after they were last installed, so what",
            "is on disk is not what it asks for:",
            f"    cd {short(WEB)} && npm install",
        )
    return "browser dependencies installed", ()

def check_dependencies(include_browser: bool = True) -> Result:
    """"""
    if sys.version_info < REQUIRED_PYTHON:
        return Result(
            "dependencies", FAIL,
            "dependencies were not checked -- reading pyproject.toml needs a newer python",
            (
                "Fix the python row above first. The dependency list lives in",
                f"{PYPROJECT.name}, and parsing it uses a module that arrives with",
                f"Python {'.'.join(str(p) for p in REQUIRED_PYTHON)}.",
            ),
        )
    try:
        declared = _declared_dependencies()
    except (OSError, ValueError) as exc:
        return Result(
            "dependencies", FAIL,
            f"the dependency list could not be read from {PYPROJECT.name}",
            (
                f"{type(exc).__name__}: {exc}",
                f"Repair {PYPROJECT}, or restore it from the repository.",
            ),
        )
    if not declared:
        return Result(
            "dependencies", FAIL,
            f"{PYPROJECT.name} declares no dependencies",
            (
                "This checkout cannot say what it needs installed, so nothing",
                "here could be verified. Restore the [project] dependencies list",
                f"in {PYPROJECT}.",
            ),
        )

    absent: list[str] = []
    broken: list[str] = []
    for distribution in declared:

        modules = _modules_of(distribution)
        if not modules:
            modules = _installed_modules().get(_normalised(distribution)) or []
        if not modules:
            absent.append(distribution)
            continue
        for module in _public(modules):
            try:
                importlib.import_module(module)
            except ImportError as exc:

                broken.append(f"{distribution} ({module}: {exc})")
                break

    web, web_remedy = _web_dependencies()
    if absent or broken:
        unusable = absent + [entry.split(" (")[0] for entry in broken]
        return Result(
            "dependencies", FAIL,
            f"{len(unusable)} of {len(declared)} unusable: {', '.join(unusable)}",
            tuple(
                ["Install them into the interpreter this ran on, not another",
                 "one -- installing into a different python is why this row",
                 "survives a successful-looking install:",
                 f'    "{sys.executable}" -m pip install -e .']
                + ([f"    not installed: {', '.join(absent)}"] if absent else [])
                + ([f"    installed but will not import: {b}" for b in broken])
                + list(web_remedy)
            ),
        )
    if not include_browser:
        return Result(
            "dependencies", PASS,
            f"{len(declared)} of {len(declared)} import: {', '.join(declared)}",
        )
    if web_remedy:
        return Result(
            "dependencies", FAIL,
            f"{len(declared)} of {len(declared)} python import, but {web}",
            web_remedy,
        )
    return Result(
        "dependencies", PASS,
        f"{len(declared)} of {len(declared)} import: {', '.join(declared)}; {web}",
    )

def check_runtime_directory(settings: dict[str, str]) -> Result:
    try:
        directory = runtime.data_directory(settings)
    except runtime.RuntimeLocationError as exc:
        return Result(
            "runtime directory", FAIL,
            "the runtime directory could not be resolved",
            (str(exc),),
        )

    if runtime.is_inside_checkout(directory):
        return Result(
            "runtime directory", FAIL,
            f"the runtime directory is inside this repository: {directory}",
            (
                "Runtime state must live outside the checkout. A .gitignore line",
                "does not reach a file-sync client, so state kept here still",
                "replicates -- and a live SQLite database becomes three files",
                "(.db, -wal, -shm) copied independently under locks that mean",
                "something to one machine only. That combination corrupts",
                "databases.",
                "Unset FARM_DATA to use the per-platform default, or point it",
                "at a directory outside this tree.",
            ),
        )

    if not directory.exists():
        return Result(
            "runtime directory", FAIL,
            f"the runtime directory does not exist: {directory}",
            (
                "Setup creates it, along with the database inside it:",
                "    python3 -m installer",
                "To put it somewhere else instead, set FARM_DATA to that path",
                "and run setup again.",
            ),
        )
    if not directory.is_dir():
        return Result(
            "runtime directory", FAIL,
            f"the runtime path exists but is not a directory: {directory}",
            (
                "Move or remove that file, or set FARM_DATA to a different path.",
            ),
        )

    problem = runtime.writable(directory)
    if problem:
        return Result(
            "runtime directory", FAIL,
            f"the runtime directory cannot be written to: {directory}",
            (
                problem,
                "Fix its permissions, or set FARM_DATA to a directory this user",
                "owns. Every frame and every library write lands here.",
            ),
        )
    return Result("runtime directory", PASS, f"writable, outside the tree: {directory}")

def build_stamp() -> int:
    """"""
    if not MIGRATIONS.is_dir():
        return -1
    numbers = [
        int(match.group(1))
        for path in MIGRATIONS.glob("*.sql")
        if (match := re.match(r"(\d+)_", path.name))
    ]
    return max(numbers) if numbers else -1

def check_database(settings: dict[str, str]) -> Result:
    expected = build_stamp()
    if expected < 0:

        return Result(
            "database", NOTE,
            "no library schema ships in this checkout yet, so none was verified",
            (
                "Nothing is wrong with this machine and there is nothing to fix",
                "here. Numbered files arrive at migrations/, named 001_init.sql",
                "and upward, when the library schema is written; setup applies",
                "every one of them the moment they exist and needs no change to",
                "do it.",
                "Until then there is no database to check, and inventing a shape",
                "to check against would be a guess that hides the gap rather",
                "than naming it.",
            ),
            absent=True,
        )

    try:
        directory = runtime.data_directory(settings)
    except runtime.RuntimeLocationError as exc:
        return Result(
            "database", FAIL,
            "the database was not checked -- its directory could not be resolved",
            (str(exc), "Fix the runtime directory row above first."),
        )

    path = directory / runtime.LIBRARY_DB
    if not path.exists():
        return Result(
            "database", FAIL,
            f"no library database at {path}",
            (
                "Setup creates it and applies every migration:",
                "    python3 -m installer",
                f"It will be written to {path}, outside this checkout.",
                "Nothing is lost by doing this on a machine that has never run",
                "the application -- there is no database to overwrite.",
            ),
        )

    try:

        connection = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return Result(
            "database", FAIL,
            f"the library database will not open: {path}",
            (
                f"sqlite3: {exc}",
                "If it is corrupt, move it aside and run setup again -- the",
                "library rebuilds from the record files and frame sidecars",
                "beside it, and nothing irreplaceable lives in the database:",
                f"    mv {path} {path}.broken",
                "    python3 -m installer",
            ),
        )
    try:
        found = int(connection.execute("PRAGMA user_version").fetchone()[0])
        tables = int(
            connection.execute(
                "SELECT count(*) FROM sqlite_master WHERE type = 'table'"
            ).fetchone()[0]
        )

        integrity = str(connection.execute("PRAGMA quick_check(1)").fetchone()[0])
    except (sqlite3.Error, TypeError, ValueError) as exc:
        return Result(
            "database", FAIL,
            f"the library database opened but could not be read: {path}",
            (
                f"sqlite3: {exc}",
                "Move it aside and run setup again. The library rebuilds from",
                "the record files and frame sidecars, which are the authority:",
                f"    mv {path} {path}.broken",
                "    python3 -m installer",
            ),
        )
    finally:
        connection.close()

    if integrity != "ok":
        return Result(
            "database", FAIL,
            f"the library database is corrupt: {path}",
            (
                f"sqlite reports: {integrity}",
                "A corrupt database is not repairable in place. Move it aside",
                "and rebuild -- the library re-derives from the record files and",
                "frame sidecars beside it, which are the authority, so nothing",
                "a person decided is lost:",
                f"    mv {path} {path}.corrupt",
                "    python3 -m installer",
            ),
        )

    if tables and found == 0:
        return Result(
            "database", FAIL,
            f"the library database carries no schema stamp: {path}",
            (
                f"It holds {tables} table(s) but reports user_version 0, so",
                "nothing here can tell which migrations have run. A database",
                "whose shape cannot be established is not one to write to.",
                "Move it aside and run setup again:",
                f"    mv {path} {path}.unstamped",
                "    python3 -m installer",
            ),
        )
    if found > expected:
        return Result(
            "database", FAIL,
            f"the library database is newer than this checkout: stamp {found}, build {expected}",
            (
                f"{path} was written by a later version of Castmaker, and",
                "running this build against it would read a shape the code does",
                "not know. Update the checkout instead:",
                "    git pull",
                "Setup will not help here. The database is ahead of the code",
                "rather than behind it, and migrations only ever run forward.",
            ),
        )
    if found < expected:
        return Result(
            "database", FAIL,
            f"the library database is behind this checkout: stamp {found}, build {expected}",
            (
                f"{expected - found} migration(s) in {short(MIGRATIONS)} have not",
                "been applied. Setup is the only place a migration ever runs,",
                "and it is safe to repeat -- anything already applied is left",
                "alone:",
                "    python3 -m installer",
            ),
        )
    return Result("database", PASS, f"stamp {found}, matching this build: {path}")

def check_renderer(settings: dict[str, str], renderer: Renderer) -> Result:
    try:
        stats = renderer.stats()
    except ProbeError as exc:
        if status_code(exc) == 401:
            return Result(
                "renderer", FAIL,
                f"renderer refused the request at {redact(renderer.url)}",
                (
                    "That address needs a password. Set the renderer token.",
                ),
                detail=f"{exc}\nThe renderer token is COMFY_TOKEN.",
            )
        if status_code(exc) == 404:
            return Result(
                "renderer", FAIL,
                f"something answered at {redact(renderer.url)}, but it is not the renderer",
                (
                    "Something is running there, but it is not ComfyUI. Check "
                    "the renderer address.",
                ),
                detail=f"{exc}\nThe renderer address is COMFY_URL.",
            )
        return Result(
            "renderer", FAIL,
            f"renderer unreachable at {redact(renderer.url)}",
            (
                "Start ComfyUI, then check again. If it runs somewhere else, "
                "set the renderer address to it.",
            ),
            detail=f"{exc}\nThe renderer address is COMFY_URL.",
        )

    try:
        inventory = renderer.inventory()
    except ProbeError as exc:
        return Result(
            "renderer", FAIL,
            f"renderer answered but would not list its models at {redact(renderer.url)}",
            (
                str(exc),
                "Something is listening and it is not a complete render server.",
                "Check COMFY_URL points at the render server itself rather than",
                "at a proxy or a different service on the same host.",
            ),
        )

    system = stats.get("system") or {}
    devices = stats.get("devices") or []
    described = [str(system.get("comfyui_version", "")).strip() or "unknown version"]
    for device in devices[:1]:
        if isinstance(device, dict) and device.get("name"):
            described.append(str(device["name"]))
    checkpoints = inventory["checkpoints"]
    shown = ", ".join(checkpoints[:4]) or "none"
    if len(checkpoints) > 4:
        shown += f", and {len(checkpoints) - 4} more"
    return Result(
        "renderer", PASS,
        f"{redact(renderer.url)} answering -- {', '.join(described)}; "
        f"{len(checkpoints)} checkpoint(s): {shown}; "
        f"{len(inventory['adapters'])} adapter(s) available",
    )

def _recipes() -> list[dict[str, Any]]:
    """"""
    document = json.loads(RECIPE_BANK.read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise ValueError("the top level is not an object")
    recipes = document.get("recipes")
    if not isinstance(recipes, list):
        raise ValueError("there is no `recipes` list")
    return [entry for entry in recipes if isinstance(entry, dict)]

def check_rpg_adapters(settings: dict[str, str], renderer: Renderer) -> Result:
    """"""
    from server.readiness import ReadinessService
    from server.studio_modules import RPGModule
    from installer.managed.models import load_manifest
    try:
        module = RPGModule(ReadinessService(runtime.data_directory(settings)),
                           ROOT / "packages" / "rpg", load_manifest)
        report = module.renderer_inventory(renderer._ask("object_info"))
        return Result("adapters", PASS if report["status"] == "ready" else FAIL,
                      report["message"], () if report["status"] == "ready" else
                      ("Run the ComfyUI helper or repair the managed installation, then reconnect.",))
    except ProbeError:
        return Result("adapters", NOTE, "RPG components were not checked because the renderer did not answer.",
                      ("Connect the renderer, then check again.",))
    except Exception:
        return Result("adapters", FAIL, "RPG component requirements could not be verified.",
                      ("Repair the RPG package and reconnect the renderer.",))

def _local_comfy(settings: dict[str, str]) -> bool:
    """Local mode with the lab switch on: the operator's own ComfyUI, adopted."""
    if settings.get("SETUP_RENDERER_MODE") != "local":
        return False
    from server import local_comfy
    return local_comfy.enabled(settings)

def check_local_comfy(settings: dict[str, str]) -> Result:
    """Every installed theme against the operator's own ComfyUI (installer/local_comfy/adopt.py)."""
    from server import local_comfy
    assessed = local_comfy.assess(settings)
    ready, said, remedy = local_comfy.summary(assessed)
    if assessed.get("unreachable"):
        return Result("adapters", NOTE, said, ("Connect the renderer, then check again.",))
    return Result("adapters", PASS if ready else FAIL, said, remedy)

def check_adapters(renderer: Renderer) -> Result:
    if not RECIPE_BANK.exists():
        return Result(
            "adapters", FAIL,
            f"this checkout ships no recipe bank at {short(RECIPE_BANK)}",
            (
                "Nothing names an adapter, so nothing could be checked for.",
                "The bank is source rather than runtime state, so it comes back",
                "from the repository rather than being written by hand:",
                f"    git checkout -- {short(RECIPE_BANK)}",
            ),
        )
    try:
        recipes = _recipes()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return Result(
            "adapters", FAIL,
            f"the recipe bank could not be read: {short(RECIPE_BANK)}",
            (
                f"{type(exc).__name__}: {exc}",
                "A bank that cannot be parsed is a bank whose recipes cannot be",
                "rendered with either. Bring the committed one back:",
                f"    git checkout -- {short(RECIPE_BANK)}",
            ),
        )

    try:
        inventory = renderer.inventory()
    except ProbeError as exc:

        return Result(
            "adapters", NOTE,
            "adapters were not checked -- the renderer did not answer",
            (
                str(exc),
                "The renderer is the only authority on which files it can load;",
                "a directory listing would answer a different question. Fix the",
                "renderer row above and run this again.",
            ),
        )

    present_checkpoints = {name.lower() for name in inventory["checkpoints"]}
    present_adapters = {name.lower() for name in inventory["adapters"]}
    missing_bases: list[str] = []
    unfilled: list[str] = []
    slots = 0

    for recipe in recipes:
        recipe_id = str(recipe.get("id") or "an unnamed recipe")
        base = str(recipe.get("base") or "").strip()
        if base and base.lower() not in present_checkpoints:
            missing_bases.append(f"{recipe_id} needs {base}")
        for entry in recipe.get("loras") or []:
            if not isinstance(entry, (list, tuple)) or not entry:
                continue
            filename = str(entry[0]).strip()
            if not filename:
                continue
            slots += 1
            if filename.lower() not in present_adapters:
                unfilled.append(f"{recipe_id} -> {filename}")

    if missing_bases:
        return Result(
            "adapters", FAIL,
            f"{len(missing_bases)} recipe(s) name a checkpoint the renderer does not have",
            tuple(
                ["A recipe without its base checkpoint renders nothing at all."]
                + [f"    {line}" for line in missing_bases]
                + [
                    f"Install it where the render server at {redact(renderer.url)} reads",
                    "its checkpoints from, then re-run this check. The server is",
                    "the authority on what it can load, so a file on some other",
                    "disk does not count.",
                ]
            ),
        )

    if unfilled:
        return Result(
            "adapters", NOTE,
            f"{len(unfilled)} of {slots} adapter slot(s) are unfilled",
            tuple(
                [f"    {line}" for line in unfilled]
                + [
                    "This is not a failure. Renders will work and look untuned:",
                    "the shipped bank is an RPG and fantasy stack on",
                    "general-purpose realism adapters, and a local pack fills",
                    "these slots. Copy farm/packs/example.json to",
                    "farm/packs/<name>.local.json and point it at your own",
                    "adapters -- that name is never committed.",
                ]
            ),
        )
    return Result("adapters", PASS, f"every file {len(recipes)} recipe(s) name is present")

def check_writer(settings: dict[str, str]) -> Result:
    url = environment.value(settings, "WRITER_URL").rstrip("/")
    model = environment.value(settings, "WRITER_MODEL")
    key = environment.value(settings, "WRITER_API_KEY")

    if not url:

        return Result(
            "writer", NOTE,
            "no writer key yet -- setup tests it before anything is rented",
            (
                "WRITER_URL is unset, so nothing was contacted. It is the base",
                "address of any endpoint speaking the OpenAI chat protocol --",
                "a hosted API, or a local server on this machine.",
                f"Set it in {environment.ENV_FILE}, along with WRITER_MODEL and",
                "WRITER_API_KEY, then run this again.",
            ),
        )

    try:
        payload, _ = get_json(f"{url}/models", timeout=15.0, token=key)
    except ProbeError as exc:
        return Result(
            "writer", FAIL,
            f"writer unreachable at {redact(url)}",
            (
                str(exc),
                "The two settings that decide this are WRITER_URL, which must be",
                "the endpoint's base address, and WRITER_MODEL, which must be an",
                "id that endpoint serves. Correct them in .env and run this",
                "again.",
            ),
        )

    served = _model_ids(payload)
    if not served:
        return Result(
            "writer", FAIL,
            f"writer at {redact(url)} answered without listing any model",
            (
                "Nothing there could confirm WRITER_MODEL resolves, and a writer",
                "whose model cannot be confirmed rewrites every prompt in the",
                "library if it silently resolves to another one.",
                "Check WRITER_URL is the endpoint's base address -- the model",
                "list is served one level below it.",
            ),
        )
    from engine.core import config as writer_config

    wanted = sorted(writer_config.route_models().values()) if writer_config.on_router(url) else [model]
    missing = [name for name in wanted if name not in served]
    if missing:
        shown = ", ".join(sorted(served)[:5])
        if len(served) > 5:
            shown += f", and {len(served) - 5} more"
        if writer_config.on_router(url):
            advice = ("Castmaker writes with both models, so the key's OpenRouter account must",
                      "allow each of them. Check its model and provider settings, then run this again.")
        else:
            advice = ("Set WRITER_MODEL in .env to one of those ids, or set WRITER_URL",
                      "to the endpoint that serves the model you meant. The writer",
                      "refuses to start rather than choosing one for you, because a",
                      "silently substituted model rewrites every prompt in the library.")
        return Result("writer", FAIL, f"writer at {redact(url)} does not serve {', '.join(missing)}",
                      (f"It serves {len(served)}: {shown}", *advice))
    return Result("writer", PASS, f"{redact(url)} serving {', '.join(wanted)}")

def _model_ids(payload: Any) -> set[str]:
    """"""
    entries = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(entries, list):
        return set()
    ids = set()
    for entry in entries:
        if isinstance(entry, dict) and entry.get("id"):
            ids.add(str(entry["id"]))
        elif isinstance(entry, str):
            ids.add(entry)
    return ids

def run(settings: dict[str, str]) -> list[Result]:
    """"""
    renderer = Renderer(
        url=environment.value(settings, "COMFY_URL", default=DEFAULT_COMFY_URL).rstrip("/"),
        token=environment.value(settings, "COMFY_TOKEN"),
    )
    return [
        check_settings_file(),
        check_python(),
        check_dependencies(),
        check_runtime_directory(settings),
        check_database(settings),
        check_renderer(settings, renderer),
        (check_local_comfy(settings) if _local_comfy(settings)
         else check_rpg_adapters(settings, renderer) if settings.get("SETUP_RENDERER_MODE") in {"local", "rented"}
         else check_adapters(renderer)),
        check_writer(settings),
    ]

def report(results: list[Result]) -> str:
    lines = ["", "  Castmaker -- checks", ""]
    for result in results:
        lines.append(f"  {result.status}  {result.summary}")
        lines += [f"        {line}" for line in result.remedy]
        if result.remedy:
            lines.append("")
    failed = sum(1 for r in results if r.status == FAIL)
    noted = sum(1 for r in results if r.status == NOTE)
    passed = sum(1 for r in results if r.status == PASS)
    lines.append(f"  {failed} failed, {noted} note(s), {passed} passed.")
    if failed:
        lines.append("  Fix the failures above in order; each says what to type.")
    lines.append("")
    return "\n".join(lines)

def exit_code(results: list[Result]) -> int:
    """"""
    return 1 if any(result.status == FAIL for result in results) else 0

def main() -> int:

    settings = environment.load()
    results = run(settings)
    print(report(results))
    return exit_code(results)

if __name__ == "__main__":
    sys.exit(main())
