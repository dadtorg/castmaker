""""""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from farm import recipes
from installer import checks, environment, runtime
from installer.probe import ProbeError

from server import trace
from server.build import version as running_version

PASS = checks.PASS
NOTE = checks.NOTE
FAIL = checks.FAIL

_SEVERITY = {PASS: "ok", NOTE: "warn", FAIL: "fail"}

_CHOOSE_FIRST = ("Pick one below. Castmaker can send its work to a ComfyUI you "
                 "already run, or rent a machine by the hour and set it up "
                 "for you.")

MODE_KEY = "SETUP_RENDERER_MODE"

DEFAULT_MODE = ""

RENDERER_MODES: tuple[dict[str, object], ...] = (
    {
        "id": "rented",
        "label": "Rent a GPU by the hour",

        "detail": "Castmaker rents a machine, fills its disk with everything the "
                  "recipes need, and gives it back when you are done. You need "
                  "a RunPod account with a little credit on it.",
    },
    {
        "id": "local",
        "label": "I already run ComfyUI",
        "detail": "Connecting a ComfyUI server you run, on this computer or on "
                  "your network, is coming in a later version.",
        "note": "Coming soon",
        "unavailable": True,
    },
)

_MODE_IDS = tuple(mode["id"] for mode in RENDERER_MODES)

def renderer_modes(settings: dict[str, str]) -> list[dict[str, object]]:
    """The renderer choices; "I already run ComfyUI" opens with the lab switch."""
    from server import local_comfy

    out = [dict(mode) for mode in RENDERER_MODES]
    if local_comfy.enabled(settings):
        for mode in out:
            if mode["id"] == "local":
                mode.update(detail="Castmaker connects to the ComfyUI you run, checks it, and adds "
                                   "the model files and nodes it lacks. You restart ComfyUI once.",
                            note="Lab", unavailable=False)
    return out

@dataclass(frozen=True)
class StageSpec:
    """"""

    id: str
    n: int
    label: str
    question: str
    check_names: tuple[str, ...]
    needs: str
    resettable: bool
    reset_effect: str

@dataclass(frozen=True)
class Setting:
    """"""

    key: str
    stage: str
    label: str
    control: str
    secret: bool
    effect: str
    placeholder: str
    modes: tuple[str, ...]
    warning: str

    where: str = ""

    optional: bool = False

STAGES: tuple[StageSpec, ...] = (
    StageSpec(
        id="machine",
        n=1,
        label="This machine",
        question="Can this computer run Castmaker?",
        check_names=("python", "dependencies", "runtime directory", "database"),
        needs="",
        resettable=False,
        reset_effect="This stage cannot be reset. It reports on the computer "
                     "itself, and the one setting it offers, FARM_DATA, names "
                     "the directory the library database and every frame "
                     "already live in -- clearing it would move where the "
                     "application looks without moving anything that is there.",
    ),
    StageSpec(
        id="renderer",
        n=2,
        label="The renderer",
        question="Is there something that can render a frame?",
        check_names=("renderer",),
        needs="machine",
        resettable=True,
        reset_effect="Clears the renderer address, its token and the RunPod "
                     "key, and returns this stage to its local branch. "
                     "Nothing that has been rendered is touched, and no file "
                     "on the render server is removed.",
    ),
    StageSpec(
        id="stocked",
        n=3,
        label="Stocked",
        question="Does the renderer hold every file the recipes name?",
        check_names=("adapters",),
        needs="renderer",
        resettable=True,
        reset_effect="Clears CIVITAI_TOKEN, which is the one credential this "
                     "stage holds. No model file is deleted -- nothing here "
                     "reaches the disk the render server loads from.",
    ),
    StageSpec(
        id="writer",
        n=4,
        label="The writer",
        question="Can it write a prompt?",
        check_names=("writer",),

        needs="",
        resettable=True,
        reset_effect="Clears WRITER_URL, WRITER_MODEL and WRITER_API_KEY. No "
                     "prompt that has already been written is changed.",
    ),
    StageSpec(
        id="first",
        n=5,
        label="First frame",
        question="Has anything actually come out of it?",
        check_names=(),

        needs="",
        resettable=False,
        reset_effect="There is nothing here to undo. This stage counts work "
                     "you did, and the ladder does not delete work.",
    ),
)

SETTINGS: tuple[Setting, ...] = (

    Setting(
        "FARM_DATA",
        optional=True,
        stage="machine",
        label="Runtime directory",
        control="text",
        secret=False,
        effect="needs_restart",
        placeholder="the per-platform default for this machine",
        modes=(),
        warning="FARM_DATA moves where the library database and the frames "
                "are looked for. The rows on this stage measure the new "
                "directory immediately; anything already running keeps "
                "writing to the old one until it is restarted.",
    ),
    Setting(
        "COMFY_URL",
        stage="renderer",
        label="Renderer address",
        control="text",
        secret=False,
        effect="needs_restart",
        placeholder=checks.DEFAULT_COMFY_URL,

        modes=("local",),
        warning="The checks on this screen use the new address now. Anything "
                "that renders reads it once at startup, so restart the server "
                "before trusting a frame to have come from the new one.",

        optional=False,
    ),
    Setting(
        "COMFY_TOKEN",
        stage="renderer",
        label="Renderer token",
        control="password",
        secret=True,
        effect="needs_restart",
        placeholder="usually empty -- a box on this network has no login",
        modes=(),
        warning="The checks on this screen use the new token now. Anything "
                "that renders reads it once at startup, so restart the server "
                "before trusting a frame to have come from the new one.",

        optional=True,
    ),

    Setting(
        "RUNPOD_API_KEY",
        stage="renderer",
        label="RunPod API key",
        control="password",
        secret=True,
        effect="live",
        placeholder="",
        modes=("rented",),
        warning="",
        where="https://console.runpod.io/user/credentials?tab=api-key",
    ),

    Setting(
        "HUGGINGFACE_TOKEN",
        stage="stocked",
        label="HuggingFace token",
        control="password",
        secret=True,
        effect="live",
        placeholder="only for a base that is gated",
        optional=True,
        modes=(),
        warning="",
        where="https://huggingface.co/settings/tokens",
    ),
    Setting(
        "CIVITAI_TOKEN",
        stage="stocked",
        label="Civitai token",
        optional=True,
        control="password",
        secret=True,
        effect="live",

        placeholder="only for downloads from a source that gates them",
        modes=(),
        warning="",
        where="https://civitai.com/user/account",
    ),

    Setting(
        "COMFY_MODELS_DIR",
        stage="stocked",
        label="Models directory",
        control="text",
        secret=False,
        effect="live",
        placeholder="the ComfyUI directory this renderer reads models from",
        optional=True,
        modes=("local",),
        warning="",
    ),
    Setting(
        "WRITER_URL",
        stage="writer",
        label="Writer address",
        control="text",
        secret=False,
        effect="live",
        placeholder="Leave empty to use OpenRouter "
                    "(https://openrouter.ai/api/v1), or enter your "
                    "own OpenAI-compatible address",
        modes=(),
        warning="",
    ),
    Setting(
        "WRITER_MODEL",
        stage="writer",
        label="Writer model",

        control="text",
        secret=False,
        effect="live",
        placeholder="Only for your own address. The built-in writers are "
                    "deepseek/deepseek-v4.1-flash-1017 and openai/gpt-6-luna.",
        modes=(),
        warning="",
    ),
    Setting(
        "WRITER_API_KEY",
        stage="writer",
        label="OpenRouter API key",
        control="password",
        secret=True,
        effect="live",
        placeholder="",
        modes=(),
        warning="",
        where="https://openrouter.ai/keys",
    ),
)

_RESTART_KEYS = tuple(row.key for row in SETTINGS if row.effect == "needs_restart")

def _at_import() -> dict[str, str]:
    """"""
    started = environment.load()
    return {key: environment.value(started, key) for key in _RESTART_KEYS}

_AT_IMPORT = _at_import()

@dataclass(frozen=True)
class _Held:
    """"""

    url: str
    checkpoints: tuple[str, ...]
    adapters: tuple[str, ...]
    refusal: str

def setting(key: str) -> Setting | None:
    """"""
    for row in SETTINGS:
        if row.key == key:
            return row
    return None

def severity_of(status: str) -> str:
    """"""
    severity = _SEVERITY.get(status)
    if severity is None:
        raise ValueError(
            f"installer/checks.py returned the status {status!r}, which this "
            f"file cannot map to ok, warn or fail. A status nothing maps has "
            f"not been graded, and picking one here would be this file "
            f"forming a verdict it is not allowed to have. Add the new status "
            f"to _SEVERITY in server/ladder.py, deciding deliberately which "
            f"of the three colours it is."
        )
    return severity

def check_row(result: checks.Result) -> dict[str, object]:
    """"""
    return {
        "id": result.name.replace(" ", "_"),
        "label": result.name,
        "severity": severity_of(result.status),
        "value": result.summary,
        "fix": "\n".join(result.remedy),

        "detail": result.detail,
    }

def renderer_mode(settings: dict[str, str]) -> str:
    """"""
    stored = settings.get(MODE_KEY, "").strip()
    return stored if stored in _MODE_IDS else DEFAULT_MODE

def frames_made(settings: dict[str, str]) -> int:
    """"""

    from farm.state import receipts

    try:
        directory = runtime.data_directory(settings) / runtime.FRAMES
        return sum(1 for entry in directory.iterdir()
                   if entry.is_file() and not entry.name.endswith(receipts.SUFFIX))
    except (runtime.RuntimeLocationError, OSError):
        return 0

_PROOF_FRAME_GLOB = "proof-rpg-*.png"

def _latest_frame(settings: dict[str, str]) -> str:
    """"""
    try:
        directory = runtime.data_directory(settings) / runtime.FRAMES
        candidates = [entry for entry in directory.glob(_PROOF_FRAME_GLOB)
                     if entry.is_file()]
    except (runtime.RuntimeLocationError, OSError):
        return ""
    if not candidates:
        return ""
    return max(candidates, key=lambda entry: entry.stat().st_mtime).name

def fields_for(spec: StageSpec, settings: dict[str, str], mode: str,
               *, rows: dict[str, checks.Result] | None = None
               ) -> list[dict[str, object]]:
    """"""
    drawn: list[dict[str, object]] = []

    shadow = environment.shadowed_detail()

    borrowed = (("CIVITAI_TOKEN",)
                if spec.id == "renderer" and mode == "rented"
                and renting_automated() else ())
    for row in SETTINGS:
        if row.stage != spec.id and row.key not in borrowed:
            continue
        if row.modes and mode not in row.modes:
            continue

        if row.key == "RUNPOD_API_KEY" and not preflight_available():
            continue

        held = settings.get(row.key, "").strip()
        drawn.append({
            "name": row.key,
            "label": row.label,
            "control": row.control,
            "secret": row.secret,
            "value": "" if row.secret else held,
            "state": "set" if held else "not set",
            "options": [],

            "placeholder": ("Stored. Type a new one to replace it."
                            if row.secret and held
                            else _required_placeholder(row, settings)),

            "optional": row.optional and not _token_required(row.key),
            "where": row.where,
            "shadowed": list(shadow.get(row.key, [])),

            "needed": (_models_dir_needed(rows, settings)
                       if row.key == "COMFY_MODELS_DIR" else False),
        })
    return drawn

def restart_hint(settings: dict[str, str]) -> str:
    """"""
    changed = sorted(
        key for key in _RESTART_KEYS
        if environment.value(settings, key) != _AT_IMPORT[key]
    )
    if not changed:
        return ""
    return (
        f"{_joined(changed)} changed after this server started. Its checks "
        f"read the new value on every load; anything that renders reads these "
        f"once at startup. Restart the server to make the two agree."
    )

def build(settings: dict[str, str], *, this_host: str) -> dict[str, object]:
    """"""
    rows = {result.name: result for result in checks.run(settings)}
    mode = renderer_mode(settings)
    frames = frames_made(settings)

    resting = mode == "rented" and _set_up(settings)
    settled = {
        spec.id: ("done" if resting and spec.id in RESTING_STAGES
                  else _settlement(spec, rows, mode=mode, frames=frames))
        for spec in STAGES
    }
    current = next(
        (spec.id for spec in STAGES if not settled[spec.id]),
        STAGES[-1].id,
    )

    stages = [
        _stage(spec, rows, settled=settled, current=current, mode=mode,
               frames=frames, settings=settings, resting=resting)
        for spec in STAGES
    ]

    config_host = settings.get("SETUP_CONFIG_HOST", "").strip()

    if trace.on():
        trace.write(
            "ladder.build",
            current=current,
            mode=mode,
            stages=[{"id": one["id"], "state": one["state"],
                     "headline": one["headline"],
                     "checks": len(one["checks"]),
                     "actions": len(one["actions"])} for one in stages],
        )
    return {
        "stages": stages,
        "current": current,
        "complete": all(settled[spec.id] for spec in STAGES),
        "config_host": config_host,
        "this_host": this_host,

        "config_read_only": config_host != "" and config_host != this_host,
        "restart_hint": restart_hint(settings),
        "local_adopt": _adopting(settings),
        "writer_tested": _writer_tested(settings),

        "version": running_version(),
    }

def _writer_tested(settings: dict[str, str]) -> bool:
    """"""
    from server.readiness import writer_tested
    return writer_tested(settings)

def inventory(settings: dict[str, str]) -> dict[str, object]:
    """"""
    bank = recipes.load()
    held = _held(settings)
    if held.refusal:
        return {
            "reachable": False,
            "error": held.refusal,
            "headline": f"Nothing was measured. The renderer at {held.url} is "
                        f"the only authority on which files it can load, and "
                        f"it did not answer.",
            "groups": [
                _group("runs_now", "Runs now", "ok", [],
                       "Not measured -- no renderer answered."),
                _group("needs_slot", "Needs a slot filled", "warn", [],
                       "Not measured -- no renderer answered."),
                _group("found_locally", "Found on this renderer", "ok", [],
                       "Not measured -- no renderer answered."),
            ],
            "local_pack_offer": "",
        }

    checkpoints = {name.lower() for name in held.checkpoints}
    adapters = {name.lower() for name in held.adapters}
    runs_now: list[dict[str, str]] = []
    needs_slot: list[dict[str, str]] = []
    for recipe_id in sorted(bank.recipes):
        resolved = recipes.resolve(bank, recipe_id)
        base = resolved.recipe.base
        base_absent = bool(base) and base.lower() not in checkpoints
        absent = [name for name, _ in resolved.loras
                  if name.lower() not in adapters]
        if not base_absent and not absent and not resolved.unfilled:
            runs_now.append({
                "name": recipe_id,
                "detail": f"{resolved.recipe.label} -- {base or 'no base'}, "
                          f"{len(resolved.loras)} adapter(s), all present",
            })
            continue
        needs_slot.append({
            "name": recipe_id,
            "detail": _wanting(base if base_absent else "", absent, resolved.note),
        })

    unnamed = _unnamed(held, bank)
    found = [{"name": name,
              "detail": "on this renderer, named by no recipe and no pack"}
             for name in unnamed]
    return {
        "reachable": True,
        "error": "",
        "headline": f"{len(bank.recipes)} recipe(s) measured against "
                    f"{len(held.checkpoints)} checkpoint(s) and "
                    f"{len(held.adapters)} adapter(s) at {held.url}.",
        "groups": [
            _group("runs_now", "Runs now", "ok", runs_now,
                   _runs_now_note(runs_now)),

            _group("needs_slot", "Needs a slot filled", "warn", needs_slot,
                   _needs_slot_note(needs_slot)),
            _group("found_locally", "Found on this renderer", "ok", found,
                   _found_note(found)),
        ],
        "local_pack_offer": _offer(unnamed),
    }

def _stage(spec: StageSpec, rows: dict[str, checks.Result], *,
           settled: dict[str, str], current: str, mode: str, frames: int,
           settings: dict[str, str], resting: bool = False) -> dict[str, object]:
    """"""
    blocker = _blocker(spec, settled)
    if blocker is not None:

        state = "blocked"
    else:
        state = settled[spec.id] or ("current" if spec.id == current else "todo")

    results = [_result(rows, name) for name in spec.check_names]
    renders_modes = spec.id == "renderer"

    if renders_modes and mode == "" and not settled[spec.id]:
        results = []
        headline = _CHOOSE_FIRST
        preflight_rows = []
    elif renders_modes and mode == "rented" and (not settled[spec.id] or resting):
        results = []

        renderer_said = _result(rows, "renderer")
        told = str(settings.get("COMFY_URL") or "").strip() != ""
        if not renting_automated():
            headline = _RENTING_BRANCH
        elif resting and renderer_said.status != PASS:
            headline = _resting_said(settings)
            told = False
        else:

            released_said = _release_notice(settings)
            if released_said:
                headline = released_said
            elif told:
                headline = renderer_said.summary
            else:
                headline = _rented_headline(settings) or _RENTING_NOT_YET

        preflight_rows = [check_row(renderer_said)] if told else []
    elif spec.id == "stocked" and resting and _result(rows, "adapters").status != PASS:
        results = []
        headline = _STOCKED_RESTING
        preflight_rows = []
    else:
        headline = _headline(results, blocker=blocker, frames=frames)
        preflight_rows = None

    checks_drawn = (preflight_rows if preflight_rows is not None
                    else [check_row(result) for result in results] if results
                    else _measured_rows(spec, frames))
    if spec.id == "stocked" and mode == "local" and blocker is None and _adopting(settings):
        from server import local_comfy
        checks_drawn = [*checks_drawn, *local_comfy.rows(local_comfy.assess(settings))]
    if spec.id == "renderer" and mode == "local":
        exposure_row = _exposure_row(settings)
        if exposure_row is not None:
            checks_drawn = [*checks_drawn, exposure_row]

    return {
        "id": spec.id,
        "n": spec.n,
        "label": spec.label,
        "question": spec.question,
        "state": state,
        "headline": headline,
        "blocked_by": blocker.id if blocker is not None else "",
        "mode": mode if renders_modes else "",
        "modes": renderer_modes(settings) if renders_modes else [],
        "checks": checks_drawn,

        "rent_blocked": _rent_blocked() if renders_modes else "",

        "frame": _latest_frame(settings) if spec.id == "first" else "",
        "actions": _actions(spec, rows, mode=mode, settings=settings,
                            ),
        "fields": fields_for(spec, settings, mode, rows=rows),
        "sub": _sub(spec, rows),
        "resettable": spec.resettable,
        "reset_effect": spec.reset_effect,
    }

def _settlement(spec: StageSpec, rows: dict[str, checks.Result], *,
                mode: str, frames: int) -> str:
    """"""
    if not spec.check_names:
        
        return "done" if frames > 0 else ""

    statuses = [_result(rows, name).status for name in spec.check_names]
    if any(status == FAIL for status in statuses):
        return ""

    noted = [name for name in spec.check_names
             if _result(rows, name).status == NOTE
             and not _result(rows, name).absent]
    return "degraded" if noted else "done"

def _blocker(spec: StageSpec, settled: dict[str, str]) -> StageSpec | None:
    """"""
    if not spec.needs or settled[spec.needs]:
        return None
    return next(one for one in STAGES if one.id == spec.needs)

def _headline(results: list[checks.Result], *, blocker: StageSpec | None,
              frames: int) -> str:
    """"""
    if blocker is not None:
        return (
            f"Nothing here can be measured yet. Stage {blocker.n}, "
            f"{blocker.label.lower()}, has to answer first."
        )
    if not results:
        return (f"{frames} frame(s) have come out of this installation."
                if frames > 0
                else "Nothing has been rendered on this machine yet.")
    if len(results) == 1:
        return results[0].summary

    failed = sum(1 for result in results if result.status == FAIL)
    noted = sum(1 for result in results if result.status == NOTE)
    if failed:
        return f"{failed} of {len(results)} checks on this stage failed."

    return f"All {len(results)} checks on this stage pass."

def _measured_rows(spec: StageSpec, frames: int) -> list[dict[str, object]]:
    """"""
    if spec.id != "first":
        return []
    return [{
        "id": "frames",
        "label": "frames rendered",

        "severity": "ok" if frames > 0 else "warn",
        "value": (f"{frames} frame(s) in this installation's frames directory"
                  if frames > 0
                  else "no frame has been written on this machine"),
        "fix": "" if frames > 0 else (
            "Use the render action below. It puts one frame through the whole "
            "path -- the recipe bank, the graph builder and the renderer this "
            "ladder is pointed at -- and hands back the picture that came out."
        ),
        "detail": "",
    }]

def _sub(spec: StageSpec, rows: dict[str, checks.Result]) -> list[dict[str, object]]:
    """"""
    if spec.id != "stocked":
        return []
    status = _result(rows, "adapters").status
    return [
        {"label": "base checkpoints", "ok": status != FAIL},
        {"label": "adapter slots", "ok": status == PASS},
    ]

def _exposure_row(settings: dict[str, str]) -> dict[str, object] | None:
    """"""
    try:
        from farm import comfy_setup

        note = comfy_setup.exposure(settings)
    except Exception:  # noqa: BLE001 -- unaskable is not a warning
        return None
    if not note:
        return None
    return {
        "id": "renderer.exposure",
        "label": "Renderer exposure",
        "severity": "warn",
        "value": note,
        "fix": "",
        "detail": "",
    }

_NO_RENTING = (
    "Renting is not automated in this checkout: farm/runpod/ is an empty "
    "directory, so nothing here can start a machine, stop one, or say what a "
    "running one is costing."
)

RESTING_STAGES = ("renderer", "stocked")

_STOCKED_RESTING = ("The disk holds every model file the recipes need. They were checked "
                    "when the disk was set up, and the machine checks them again each time it starts.")

_RENTING_NOT_YET = (
    "Nothing has been rented yet, so there is no renderer to report on. "
    "The cards below ask the provider as you reach them."
)

_RENTING_BRANCH = (
    _NO_RENTING + " Rent a machine from any provider, then choose \"I already "
    "run ComfyUI\" above and give it that machine's address -- Castmaker cannot "
    "tell the difference, and does not need to."
)

def preflight_available() -> bool:
    """"""
    return (Path(__file__).resolve().parent.parent
            / "farm" / "runpod" / "preflight.py").is_file()

def _rent_blocked() -> str:
    """"""
    if not preflight_available():
        return ""
    from farm.runpod import preflight

    row = preflight.release_row()
    return row.summary if row.status == preflight.FAIL else ""

def _stocked(settings: dict[str, str]) -> bool:
    if not renting_automated():
        return False
    from installer.managed.store import ManagedStore
    from installer.runtime import data_directory

    try:
        store = ManagedStore(data_directory(settings))
        return bool(store.read_settings().get("volume_id"))
    except Exception:  # noqa: BLE001 -- unknowable is not stocked
        return False

def _bank_files() -> int:
    """"""
    try:
        from farm import comfy_setup, recipes

        return len([w for w in comfy_setup.wants(recipes.load())
                    if w.kind == "file"])
    except Exception:  # noqa: BLE001
        return 0

def _required_placeholder(row: Setting, settings: dict[str, str]) -> str:
    """"""
    if _token_required(row.key):
        return "needed for the model files this drop-in downloads"
    return _placeholder(row, settings)

def _token_required(key: str) -> bool:
    """"""
    if not preflight_available():
        return False
    try:
        from farm.runpod import fetch

        return any(source.gated and source.token_env == key
                   for source in fetch.catalogue().values())
    except Exception:  # noqa: BLE001 -- unaskable is not compulsory
        return False

def _models_dir_needed(rows: dict[str, checks.Result] | None,
                       settings: dict[str, str]) -> bool:
    """"""
    if settings.get("COMFY_MODELS_DIR", "").strip():
        return False
    if rows is None:
        return False
    renderer = rows.get("renderer")
    if renderer is None or renderer.status != PASS:
        return False
    try:
        from farm import comfy_setup

        found = comfy_setup.survey(settings)
        root = comfy_setup.prove_root(settings, found.offered)
        if root.proven:
            return False
        todo = comfy_setup.plan(found, root, settings)
    except Exception:  # noqa: BLE001 -- unaskable is not "needed"
        return False

    return any(item.gap.want.kind == comfy_setup.FILE for item in todo.by_hand)

def _preflight_rows(settings: dict[str, str]) -> list[dict[str, object]]:
    """"""
    if not preflight_available():
        return []
    from farm.runpod import preflight, fleet

    try:
        stocked_now = fleet.stocked(settings)
    except Exception:  # noqa: BLE001
        stocked_now = False

    try:
        report = preflight.run(settings)
    except Exception as exc:  # noqa: BLE001 -- a broken check is not a verdict
        return [{
            "id": "renderer.preflight", "label": "Renting",
            "severity": "fail",
            "value": f"The checks that come before renting could not run: {exc}",
            "fix": "", "detail": "",
        }]

    per_file = []
    try:
        per_file = preflight.files(settings)
    except Exception:  # noqa: BLE001 -- a broken listing is not a verdict
        per_file = []

    rows = [{
        "id": f"renderer.{row.id}",
        "label": row.label,
        "severity": {"pass": "ok", "fail": "fail"}.get(row.status, "warn"),
        "value": row.summary,
        "fix": row.fix,
        "detail": "",
    } for row in list(report.rows) + list(per_file)]

    if not stocked_now:
        rows.append({
            "id": "renderer.drive", "label": "The disk",
            "severity": "warn",
            "value": (f"Not set up yet. It will hold ComfyUI and the "
                      f"{_bank_files()} model files the recipes name."),
            "fix": ("A cheap machine with no graphics card fills it, then is given "
                    "back. The disk stays, charged by the day, and makes every "
                    "later start fast."),
            "detail": "",
        })

    card = report.cheapest
    if card is not None:
        hours = report.balance / card.cheapest if card.cheapest else 0.0
        rows.append({
            "id": "renderer.price", "label": "What it costs",
            "severity": "ok",
            "value": (f"{card.name}, {card.memory_gb}GB, from "
                      f"${card.cheapest:.2f}/hour"
                      + (f" -- about {hours:.0f} hours at the current balance."
                         if hours >= 1 else ".")),
            "fix": ("It bills from the moment it starts. If this application crashes "
                    "or you close the tab, the machine KEEPS RUNNING AND KEEPS BILLING "
                    "until it stops itself."),
            "detail": "",
        })
    return rows

def renting_automated() -> bool:
    """"""
    return (Path(__file__).resolve().parent.parent
            / "farm" / "runpod" / "fleet.py").is_file()

def _machine_busy(settings: dict[str, str]) -> bool:
    """"""
    try:
        from farm.runpod import jobs, managed_control
        if any(held is not None and held.state == jobs.RUNNING
               for held in (jobs.read("provision"), jobs.read("stock"), jobs.read("themes"))):
            return True
        managed = managed_control.state(settings)
        if managed is not None and managed.get("pod_id") and not managed.get("released"):
            return True
        return managed_control.machine_answers(settings)
    except Exception:  # noqa: BLE001 -- an unknown machine is never offered a paid start
        return True

def _actions(spec: StageSpec, rows: dict[str, checks.Result], *, mode: str,
             settings: dict[str, str]) -> list[dict[str, object]]:
    """"""

    offered: list[dict[str, object]] = [_action("recheck", "Check", "reload")]

    if spec.id == "renderer":

        if mode != "rented":

            offered.append(_action("probe_renderer", "Test the connection", "probe"))
        if mode == "rented":
            if not _set_up(settings) and not _machine_busy(settings):
                offered.append(_stock_action(settings))
                offered.append(_rent_action(settings))
                offered.append(_setup_action(settings))

            offered.append(_action("keep_pod", "Keep it running", "lease"))

    if spec.id == "stocked" and mode == "local" and _adopting(settings):
        offered.append(_fix_comfy_action(settings))
    elif spec.id == "stocked" and mode == "local":

        offered.append(_install_action(rows, settings))
        offered.append(_local_pack_action(rows, settings))

    if spec.id == "writer":

        offered.append(_action("probe_writer", "Test the writer", "probe"))

    if spec.id == "first":
        offered.append(_proof_action(rows))

    return offered

def _rented_headline(settings: dict[str, str]) -> str:
    """"""
    from farm.runpod import managed_control

    managed = managed_control.state(settings)
    if managed is not None:

        if managed.get("released"):
            return str(managed.get("released_said") or "")
        if managed.get("anomaly"):
            return str(managed["anomaly"])
        if not managed.get("asked"):
            if not settings.get("RUNPOD_API_KEY", "").strip():
                return ""   
            return ("The provider did not answer, so what is rented on this "
                    "account is unknown. Press Check to ask again.")
        if managed.get("pod_id"):
            return f"A machine is {str(managed.get('status') or '').lower()}."
        return ""

    from farm.runpod import fleet

    machine = fleet.state(settings)

    if machine.anomaly:
        return machine.anomaly
    if not machine.asked:
        if not settings.get("RUNPOD_API_KEY", "").strip():
            return ""       
        return ("The provider did not answer, so what is rented on this "
                "account is unknown. Press Check to ask again.")
    if machine.pod_id:
        return f"A machine is {machine.status.lower()}."

    return ""

def _release_notice(settings: dict[str, str]) -> str:
    """"""
    if not renting_automated():
        return ""
    from farm.runpod import managed_control

    try:
        managed = managed_control.state(settings)
    except Exception:  # noqa: BLE001 -- a read that failed says nothing
        return ""
    if managed and managed.get("released"):
        return str(managed.get("released_said") or "")
    return ""

def _stock_action(settings: dict[str, str]) -> dict[str, object]:
    """"""
    if not renting_automated():
        return _action("stock_drive", "Set up the disk", "task", danger=True,
                       enabled=False, disabled_reason=_NO_RENTING)

    label = ("Top up the disk" if _stocked(settings)
             else "Set up the disk")

    return _action("stock_drive", label, "task", danger=True, enabled=True)

def _rent_action(settings: dict[str, str]) -> dict[str, object]:
    """"""
    label = "Rent a GPU"
    if not renting_automated():
        return _action("rent_pod", label, "task", danger=True, enabled=False,
                       disabled_reason=_NO_RENTING)

    return _action("rent_pod", label, "task", danger=True, enabled=True)

def _set_up(settings: dict[str, str]) -> bool:
    """"""
    if not renting_automated():
        return False
    from farm.runpod import managed_walk
    return managed_walk.already_set_up(settings)

def _resting_said(settings: dict[str, str]) -> str:
    """"""
    monthly = None
    try:
        from farm.runpod import managed_control
        managed = managed_control.state(settings) or {}
        monthly = (managed.get("volume") or {}).get("monthly_usd")
    except Exception:  # noqa: BLE001 -- the price is a detail, the resting state holds without it
        monthly = None
    if isinstance(monthly, (int, float)) and not isinstance(monthly, bool):
        kept = f"The disk keeps your models for about ${monthly:.2f} a month."
    else:
        kept = "The disk keeps your models."
    return f"Off, ready to start. {kept} The machine starts by itself when the Studio needs it."

def _setup_action(settings: dict[str, str]) -> dict[str, object]:
    """"""
    label = "Set up the renderer"
    if not renting_automated():
        return _action("set_up_renderer", label, "task", danger=True, enabled=False,
                       disabled_reason=_NO_RENTING)
    return _action("set_up_renderer", label, "task", danger=True, enabled=True)

def _adopting(settings: dict[str, str]) -> bool:
    from server import local_comfy
    return local_comfy.enabled(settings)

def _fix_comfy_action(settings: dict[str, str]) -> dict[str, object]:
    """Fix it for me: add what the operator's ComfyUI lacks (server/local_comfy.py)."""
    from server import local_comfy

    reason = local_comfy.can_fix(local_comfy.assess(settings))
    return _action("fix_comfy", "Fix it for me", "task", enabled=not reason, disabled_reason=reason)

def _install_action(rows: dict[str, checks.Result],
                    settings: dict[str, str]) -> dict[str, object]:
    """"""
    label = "Install what is missing"
    renderer = _result(rows, "renderer")
    if renderer.status != PASS:
        return _action("install_models", label, "task", enabled=False,
                       disabled_reason=renderer.summary)
    try:
        from farm import comfy_setup

        found = comfy_setup.survey(settings)
        root = comfy_setup.prove_root(settings, found.offered)
        todo = comfy_setup.plan(found, root, settings)
    except Exception as exc:  # noqa: BLE001
        return _action("install_models", label, "task", enabled=False,
                       disabled_reason=f"What is missing could not be worked "
                                       f"out from here: {exc}")
    if not todo.items:
        reason = (todo.by_hand[0].why if todo.by_hand
                  else "Every file the recipes name is already on this renderer.")
        return _action("install_models", label, "task", enabled=False,
                       disabled_reason=reason)
    return _action("install_models", label, "task", enabled=True)

def _local_pack_action(rows: dict[str, checks.Result],
                       settings: dict[str, str]) -> dict[str, object]:
    """"""
    label = "Build a local pack"
    renderer = _result(rows, "renderer")
    if renderer.status != PASS:
        return _action("build_local_pack", label, "task", enabled=False,
                       disabled_reason=renderer.summary)
    try:
        bank = recipes.load()
    except recipes.RecipeError as exc:
        return _action("build_local_pack", label, "task", enabled=False,
                       disabled_reason=str(exc))
    held = _held(settings)
    if held.refusal:
        return _action("build_local_pack", label, "task", enabled=False,
                       disabled_reason=held.refusal)
    if not _unnamed(held, bank):
        return _action(
            "build_local_pack", label, "task", enabled=False,
            disabled_reason="There is nothing on this renderer that a shipped "
                            "recipe or an installed pack does not already "
                            "name, so a pack built from it would be empty.",
        )
    return _action("build_local_pack", label, "task")

def _proof_action(rows: dict[str, checks.Result]) -> dict[str, object]:
    """"""
    label = "Render one frame"
    renderer = _result(rows, "renderer")
    if renderer.status != PASS:
        return _action("proof_render", label, "render", enabled=False,
                       disabled_reason=renderer.summary)
    refusal = _composer_refusal()
    if refusal:
        return _action("proof_render", label, "render", enabled=False,
                       disabled_reason=refusal)
    return _action("proof_render", label, "render")

def _composer_refusal() -> str:
    """"""
    try:
        import server.worlds  # noqa: F401
    except ImportError as exc:
        return str(exc)
    return ""

def _action(action_id: str, label: str, kind: str, *, danger: bool = False,
            enabled: bool = True, disabled_reason: str = "") -> dict[str, object]:
    """"""
    return {
        "id": action_id,
        "label": label,
        "kind": kind,
        "danger": danger,
        "enabled": enabled,
        "disabled_reason": disabled_reason,
    }

def _placeholder(row: Setting, settings: dict[str, str]) -> str:
    """"""
    if row.key != "FARM_DATA":
        return row.placeholder
    try:
        return str(runtime.default_directory(settings))
    except runtime.RuntimeLocationError:
        return row.placeholder

def _result(rows: dict[str, checks.Result], name: str) -> checks.Result:
    """"""
    found = rows.get(name)
    if found is None:
        raise ValueError(
            f"installer/checks.py no longer returns a check named {name!r}. "
            f"STAGES in server/ladder.py maps that name onto a stage, so the "
            f"stage would draw no rows and the screen would report on an "
            f"installation nothing measured. Point the stage at the check "
            f"that replaced it. Returned this run: "
            f"{', '.join(sorted(rows)) or 'nothing at all'}."
        )
    return found

def _renderer(settings: dict[str, str]) -> checks.Renderer:
    """"""
    return checks.Renderer(
        url=environment.value(
            settings, "COMFY_URL", default=checks.DEFAULT_COMFY_URL
        ).rstrip("/"),
        token=environment.value(settings, "COMFY_TOKEN"),
    )

def _held(settings: dict[str, str]) -> _Held:
    """"""
    renderer = _renderer(settings)
    try:
        found = renderer.inventory()
    except ProbeError as exc:
        return _Held(renderer.url, (), (), str(exc))
    return _Held(
        renderer.url,
        tuple(found["checkpoints"]),
        tuple(found["adapters"]),
        "",
    )

def _unnamed(held: _Held, bank: recipes.Bank) -> tuple[str, ...]:
    """"""
    named = {filling.lower() for filling in bank.slots.values()}
    for recipe in bank.recipes.values():
        named.update(name.lower() for name, _ in recipe.loras)
    return tuple(name for name in held.adapters if name.lower() not in named)

def _wanting(base: str, absent: list[str], note: str) -> str:
    """"""
    parts: list[str] = []
    if base:
        parts.append(f"The checkpoint {base} is not on this renderer.")
    if absent:
        parts.append(f"{len(absent)} adapter(s) it names are not on this "
                     f"renderer: {', '.join(absent)}.")
    if note:

        parts.append(note)
    return " ".join(parts)

def _group(group_id: str, label: str, severity: str,
           items: list[dict[str, str]], note: str) -> dict[str, object]:
    """"""
    return {
        "id": group_id,
        "label": label,
        "severity": severity,
        "items": items,
        "note": note,
    }

def _runs_now_note(items: list[dict[str, str]]) -> str:
    if items:
        return f"Every file these {len(items)} recipe(s) name is on the renderer."
    return ("No recipe on this machine has every file it names. The check rows "
            "on this stage say which files are missing and where they go.")

def _needs_slot_note(items: list[dict[str, str]]) -> str:
    if items:
        return ("Not a fault. This is the designed default state of a fresh "
                "clone: these render, and they look untuned. A local pack "
                "fills the slots -- copy farm/packs/example.json to "
                "farm/packs/<name>.local.json and name your own adapters in "
                "it. That filename is never committed.")
    return "Nothing here is short of a file."

def _found_note(items: list[dict[str, str]]) -> str:
    if items:
        return ("The reverse diff: files this renderer holds that nothing "
                "shipped here names. Nothing was copied, moved or downloaded "
                "to produce this list.")
    return ("Nothing on this renderer went unused -- every adapter it offers "
            "is named by a recipe or by an installed pack.")

def _offer(unnamed: tuple[str, ...]) -> str:
    """"""
    if not unnamed:
        return ""
    return (
        f"{len(unnamed)} adapter(s) on this renderer are named by nothing that "
        f"ships here. Building a local pack writes their filenames into "
        f"farm/packs/<name>.local.json, which is the one name git never takes. "
        f"No file is copied, moved or downloaded."
    )

def _joined(names: list[str]) -> str:
    """"""
    if len(names) == 1:
        return names[0]
    return f"{', '.join(names[:-1])} and {names[-1]}"
