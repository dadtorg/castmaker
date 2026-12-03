""""""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from farm.state import ledger
from farm.state.facts import Cost, Verdict
from farm.state.plan import Change, Plan

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

class Refused(Exception):
    """"""

@dataclass
class Done:
    """"""

    fact: str
    action: str
    ok: bool
    said: str

    proved: bool = False

def gate(change: Change, *, confirm: str = "") -> str:
    """"""
    one = change.fact
    
    if change.refusal:
        return change.refusal
    unknown = [need for need, held in change.needs.items() if held is UNKNOWN]
    if unknown:
        return (f"{', '.join(unknown)} could not be measured, so it is not "
                f"known whether this is needed or safe")
    unmet = [need for need, held in change.needs.items() if held is FALSE]
    if unmet:
        return f"{', '.join(unmet)} is not true yet"

    if one.cost in (Cost.SPENDS, Cost.DESTROYS, Cost.BYTES):
        wanted = one.action
        if confirm != wanted:
            what = ("starts billing" if one.cost is Cost.SPENDS
                    else "ends something" if one.cost is Cost.DESTROYS
                    else "moves a large amount of data")
            return (f"this {what}, so it needs `confirm` to be exactly "
                    f"{wanted!r}")
    return ""

def one(todo: Plan, fact_id: str, settings: dict[str, str], *,
        confirm: str = "") -> Done:
    """"""
    change = todo.by_fact(fact_id)
    if change is None:
        raise Refused(
            f"{fact_id} needs nothing done to it, or is not a fact this build "
            f"knows. The registry is farm/state/facts.py.")
    why = gate(change, confirm=confirm)
    if why:
        ledger.refused(change.id, why=why, fact=fact_id)
        raise Refused(why)

    action = ACTIONS.get(change.id)
    if action is None:
        why = (f"{change.id!r} is named as the way to satisfy {fact_id}, and "
               f"nothing implements it. That is a gap in this build, not "
               f"something you can fix from here.")
        ledger.refused(change.id, why=why, fact=fact_id)
        raise Refused(why)

    ledger.attempted(change.id, fact=fact_id, why=change.fact.question)
    try:
        said = action(settings, todo) or ""
    except Exception as exc:  # noqa: BLE001 -- the reason is the product here
        ledger.outcome(change.id, ok=False, said=str(exc), fact=fact_id)
        return Done(fact=fact_id, action=change.id, ok=False, said=str(exc))

    proved = _proved(fact_id, settings, todo)
    ledger.outcome(change.id, ok=proved, said=said, fact=fact_id)
    return Done(fact=fact_id, action=change.id, ok=True, said=said,
                proved=proved)

def automatic(todo: Plan, settings: dict[str, str]) -> list[Done]:
    """"""
    done: list[Done] = []
    for change in todo.automatic():
        if change.id not in ACTIONS:
            continue
        try:
            held = one(todo, change.fact.id, settings)
        except Refused:
            continue
        done.append(held)
        if not held.proved:
            break
    return done

def _proved(fact_id: str, settings: dict[str, str], todo: Plan) -> bool:
    """"""
    from farm.state import observe

    try:
        again = observe.sweep(settings, host=todo.seen.host, deep=False)
    except Exception:  # noqa: BLE001
        return False
    return again.verdict(fact_id) is TRUE

def _make_runtime_dir(settings: dict[str, str], todo: Plan) -> str:
    from installer import runtime

    where = runtime.data_directory(settings)
    where.mkdir(parents=True, exist_ok=True)
    (where / "frames").mkdir(exist_ok=True)
    return f"made {where}"

def _make_frames_dir(settings: dict[str, str], todo: Plan) -> str:
    from farm import config

    where = config.data_dir() / "frames"
    where.mkdir(parents=True, exist_ok=True)
    return f"made {where}"

def _repair_toolchain(settings: dict[str, str], todo: Plan) -> str:
    """"""
    import os
    import stat
    from pathlib import Path

    from installer import checks

    binaries = Path(getattr(checks, "WEB", Path("web"))) / "node_modules" / ".bin"
    mended = 0
    for held in binaries.iterdir() if binaries.is_dir() else []:
        try:
            if not os.access(held, os.X_OK):
                held.chmod(held.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP
                           | stat.S_IXOTH)
                mended += 1
        except OSError:
            continue
    if not mended:
        return "nothing needed restoring"
    return (f"restored the executable bit on {mended} file"
            f"{'' if mended == 1 else 's'}")

def why_not(action: str) -> str:
    """"""
    if action == "migrate":
        from installer import setup

        if not setup.MIGRATIONS.is_dir():
            return ("no migrations ship in this checkout yet, so there is "
                    "nothing to apply. The library schema is not written -- "
                    "that is a gap in the build rather than anything wrong "
                    "with your machine, and nothing here can render without "
                    "it")
    return ""

def _migrate(settings: dict[str, str], todo: Plan) -> str:
    """"""
    from installer import checks, runtime, setup

    if not setup.MIGRATIONS.is_dir():
        raise Refused(
            "no migrations ship in this checkout yet, so there is nothing to "
            "apply. The library schema is not written; this is a gap in the "
            "build rather than anything wrong with your machine.")
    where = runtime.data_directory(settings) / "library.db"
    held = setup.migrate(where, setup.MIGRATIONS)
    applied = getattr(held, "applied", None)
    if not applied:
        return f"the database at {checks.short(where)} was already up to date"
    return (f"applied {len(applied)} migration"
            f"{'' if len(applied) == 1 else 's'} to "
            f"{checks.short(where)}")

ACTIONS: dict[str, Callable[[dict[str, str], Plan], str]] = {
    "migrate": _migrate,
    "make_runtime_dir": _make_runtime_dir,
    "make_frames_dir": _make_frames_dir,
    "repair_toolchain": _repair_toolchain,
}

def _long_actions() -> dict[str, Callable[[dict[str, str], Plan], str]]:
    """"""
    try:
        from farm.state import work

        return dict(work.ACTIONS)
    except Exception:  # noqa: BLE001 -- a screen that cannot draw is worse

        return {}

ACTIONS.update(_long_actions())

assert "terminate" not in ACTIONS
assert not any("terminate" in one or "delete" in one for one in ACTIONS)
