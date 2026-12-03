""""""
from __future__ import annotations

import time as _time
from typing import Any

from fastapi import APIRouter, Body

from farm.state import apply as apply_
from farm.state import destroy as destroy_
from farm.state import facts, ledger, observe, plan
from installer import environment
from server.app import ApiError

router = APIRouter()

def _wire(seen: observe.Observation, todo: plan.Plan) -> dict[str, Any]:
    """"""
    return {
        "facts": [
            {
                "id": one.id,
                "group": one.group,
                "question": one.question,
                "because": one.because,
                "verdict": seen.verdict(one.id).value,
                "said": seen.evidence(one.id),
                "needs": list(one.needs),
            }
            for one in facts.ALL
        ],
        "groups": list(facts.GROUPS),
        "plan": [
            {
                "fact": one.fact.id,
                "action": one.id,
                "question": one.fact.question,

                "todo": one.fact.todo,
                "because": one.fact.because,
                "group": one.fact.group,
                "cost": one.fact.cost.value,
                "auto": one.auto,
                "blocked": one.blocked,
                "refusal": one.refusal,
                "needs": {need: held.value for need, held in one.needs.items()},
                "starts_hourly": one.starts_hourly,
                "starts_monthly": one.starts_monthly,
                "moves_gb": one.moves_gb,

                "confirm": "" if one.auto else one.id,
            }
            for one in todo.changes
        ],

        "next": (todo.next_change().fact.id
                 if todo.next_change() is not None else ""),
        "complete": todo.complete,
        "unknown": list(todo.unknown),
        "totals": {
            "starts_hourly": todo.starts_billing,
            "starts_monthly": todo.starts_monthly,
            "moves_gb": todo.moves_gb,
        },
        
        "running": ({
            "pod": seen.pod_name,
            "hourly": seen.pod_hourly,
            "gpu": seen.pod_gpu,
        } if seen.pod_name else None),
        "elsewhere": [
            {"name": str(one.get("name") or ""),
             "hourly": float(one.get("costPerHr") or 0.0)}
            for one in seen.elsewhere
        ],
        "asked_provider": seen.asked_provider,

        "observed_at": _time.time(),
        "version": _version(),
    }

def _version() -> str:
    from server.build import version

    return version()

@router.get("/state")
def read_state(deep: bool = False) -> dict[str, Any]:
    """"""
    settings = environment.load()
    seen = observe.sweep(settings, deep=deep)
    ledger.observed(seen)
    return _wire(seen, plan.from_observation(seen))

@router.post("/state/apply")
def apply_change(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    fact = str(payload.get("fact") or "").strip()
    if not fact:
        raise ApiError("invalid", "`fact` is required and names the thing to "
                                  "satisfy.", detail={"key": "fact"})
    confirm = str(payload.get("confirm") or "")
    settings = environment.load()
    seen = observe.sweep(settings, deep=bool(payload.get("deep")))
    todo = plan.from_observation(seen)
    try:
        held = apply_.one(todo, fact, settings, confirm=confirm)
    except apply_.Refused as why:

        raise ApiError("conflict", str(why), detail={"fact": fact}) from None
    return {"fact": held.fact, "action": held.action, "ok": held.ok,
            "proved": held.proved, "said": held.said}

@router.post("/state/repair")
def repair() -> dict[str, Any]:
    """"""
    settings = environment.load()
    seen = observe.sweep(settings)
    todo = plan.from_observation(seen)
    done = apply_.automatic(todo, settings)
    return {"done": [{"fact": one.fact, "action": one.action,
                      "proved": one.proved, "said": one.said}
                     for one in done]}

@router.post("/state/destroy")
def destroy(payload: dict[str, Any] = Body(default={})) -> dict[str, Any]:
    """"""
    settings = environment.load()
    confirm = str(payload.get("confirm") or "")
    if payload.get("disk"):
        return {"said": destroy_.disk(settings, confirm=confirm)}
    report = destroy_.machines(settings, confirm=confirm)
    return {
        "refused": report.refused,
        "ended": [{"pod": one.pod_id, "name": one.name,
                   "outcome": one.outcome, "said": one.said}
                  for one in report.ended],
        "remaining": [{"name": str(one.get("name") or ""),
                       "hourly": float(one.get("costPerHr") or 0.0)}
                      for one in report.remaining],
        "all_gone": report.all_gone,
    }
