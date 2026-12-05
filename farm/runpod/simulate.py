""""""
from __future__ import annotations

import os
import time
from typing import Any

from . import managed_walk

CURVE: tuple[tuple[float, float, int, float], ...] = (
    (0, 244.8, 1, 0.34), (6, 464.1, 7, 2.57), (12, 76.9, 2, 4.61),
    (18, 115.9, 3, 6.69), (24, 376.8, 7, 8.16), (30, 57.5, 2, 9.59),
    (36, 441.7, 7, 11.14), (42, 420.3, 7, 12.60), (48, 278.9, 7, 13.91),
    (54, 304.8, 7, 15.20), (60, 175.8, 7, 16.53), (66, 299.4, 7, 18.05),
    (72, 66.2, 3, 19.46), (78, 312.4, 3, 20.66), (84, 77.2, 1, 21.31),
    (91, 10.7, 1, 21.32), (99, 2.0, 1, 21.33), (107, 3.0, 1, 21.34),
    (113, 0.9, 1, 21.34),
)

MEASURED: dict[str, float] = {

    "plan": 2.0,        
    "storage": 3.0,     
    "download": 6.3,    
    "boot": 169.0,      
    "models": 113.0,    
    "renderer": 17.3,   

}
DEFAULT = 2.0

MAX_SPEED = 60.0

def speed() -> float:
    """"""
    try:
        value = float(os.environ.get("CASTDEN_SIMULATE_SPEED", "4") or "4")
    except ValueError:
        return 4.0
    return min(MAX_SPEED, max(1.0, value))

KEY = "CASTDEN_SIMULATE_PROVISION"
_OFF = ("", "0", "false", "no")

def enabled(settings: dict[str, str] | None = None) -> bool:
    """"""
    held = (settings or {}).get(KEY, "")
    if str(held).strip().lower() not in _OFF:
        return True
    return os.environ.get(KEY, "").strip().lower() not in _OFF

FAIL_KEY = "CASTDEN_SIMULATE_FAIL"

def fails_at(settings: dict[str, str] | None = None) -> str:
    """"""
    held = (settings or {}).get(FAIL_KEY, "")
    return str(held).strip() or os.environ.get(FAIL_KEY, "").strip()

class Refused(RuntimeError):
    """"""

SAYINGS: dict[str, str] = {
    "plan": "No datacentre has a card with at least 48GB free right now. "
            "Nothing was rented and nothing is charging.",
    "storage": "The provider refused to create the disk: the region reported "
               "no capacity. Nothing is charging.",
    "download": "The provider refused to rent the machine that fills the "
                "disk. No machine was created, so nothing is charging.",
    "boot": "The machine was rented and never answered its agent within 15 "
            "minutes. It may still be running and charging -- check the pod "
            "list before pressing again.",
    "models": "The download stopped at 12.60 of 21.34 GB and could not "
              "reconnect. Everything already on the disk is kept; starting "
              "again carries on from there.",
    "renderer": "The renderer started and refuses the credential held for "
                "this disk. The machine is running and charging.",
    "proof": "The qualification frame did not render. The machine is running "
             "and charging.",
}

SIMULATED_FILES = 7

def _sleep(seconds: float, rate: float) -> None:
    time.sleep(max(0.0, seconds) / rate)

def _transfer(progress: Any, rate: float) -> None:
    """"""
    total = CURVE[-1][3]
    previous = 0.0
    for at, mbps, links, done in CURVE:
        _sleep(at - previous, rate)
        previous = at
        progress.say("Fetching the model files")
        progress.detail(gb_done=round(done, 2), gb_total=round(total, 2),
                        mbps=round(mbps, 1), connections=links,
                        files_done=int(SIMULATED_FILES * done / total), files_total=SIMULATED_FILES,
                        elapsed=round(at, 1), of=CURVE[-1][0])

def _walk(progress: Any, *, stocking: bool,
          settings: dict[str, str] | None = None) -> dict[str, Any]:
    rate = speed()
    stumble = fails_at(settings)

    climbing = managed_walk.STOCK_STEPS if stocking else managed_walk.STEPS
    for step in climbing:
        progress.say(step.saying)
        held = MEASURED.get(step.id, DEFAULT)

        progress.allow(round(held * 1.6, 1))

        if step.id == "models":
            _transfer(progress, rate)
        else:
            _sleep(held, rate)
        if stumble == step.id:
            raise Refused(SAYINGS.get(step.id, "That step did not work."))
        progress.finished_step()
    if stocking:

        return {"simulated": True}

    return {
        "COMFY_URL": "https://simulated-pod-8188.invalid",
        "COMFY_TOKEN": "simulated-not-a-real-token",
        "simulated": True,
    }

def provision_pod(settings: dict[str, str], progress: Any) -> dict[str, Any]:
    """"""
    return _walk(progress, stocking=False, settings=settings)

def stock(settings: dict[str, str], progress: Any) -> dict[str, Any]:
    """"""
    return _walk(progress, stocking=True, settings=settings)
