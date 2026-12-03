""""""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from installer.runtime import replace_file

COMPUTER = "computer"
CHOICE = "choice"
RUNPOD = "runpod"
CIVITAI = "civitai"
DRIVE = "drive"
RENDER = "render"

ORDER: tuple[str, ...] = (COMPUTER, CHOICE, RUNPOD, CIVITAI, DRIVE, RENDER)

RENTED_ONLY: frozenset[str] = frozenset({RUNPOD, DRIVE})

QUESTION: dict[str, str] = {
    COMPUTER: "Is this computer ready?",
    CHOICE:   "Rent a machine, or use the ComfyUI you already run?",
    RUNPOD:   "Your RunPod key",
    CIVITAI:  "Your Civitai token",
    DRIVE:    "Your drive, and the models on it",
    RENDER:   "Make one picture, then shut it down",
}

PENDING = "pending"

DONE = "done"

STUCK = "stuck"

SKIPPED = "skipped"

@dataclass
class Step:
    """"""

    id: str
    state: str
    said: str = ""

    fix: str = ""

    @property
    def trouble(self) -> bool:
        return self.state == STUCK

def _file() -> Path:
    from farm import config

    return Path(config.data_dir()) / "walk.json"

@dataclass
class Memory:
    """"""

    done: dict[str, float] = field(default_factory=dict)
    
    choice: str = ""
    
    drive: str = ""
    
    frame: str = ""

    def as_json(self) -> dict:
        return {"version": 1, "done": dict(self.done), "choice": self.choice,
                "drive": self.drive, "frame": self.frame}

def load() -> Memory:
    """"""
    try:
        raw = json.loads(_file().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return Memory()
    if not isinstance(raw, dict):
        return Memory()

    done = raw.get("done")
    if not isinstance(done, dict):
        done = {}
    return Memory(
        done={str(k): float(v) for k, v in done.items() if _is_number(v)},
        choice=str(raw.get("choice") or ""),
        drive=str(raw.get("drive") or ""),
        frame=str(raw.get("frame") or ""),
    )

def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)

def save(memory: Memory) -> None:
    """"""
    target = _file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{target.name}.{os.getpid()}.new")
        temporary.write_text(json.dumps(memory.as_json(), indent=1),
                             encoding="utf-8")
        replace_file(temporary, target)
    except OSError:
        pass

def applies(step: str, choice: str) -> bool:
    """"""
    if choice != "local":
        return True
    return step not in RENTED_ONLY

def where(memory: Memory | None = None) -> str:
    """"""
    held = load() if memory is None else memory
    for step in ORDER:
        if not applies(step, held.choice):
            continue
        if step not in held.done:
            return step
    return ORDER[-1]

def complete(memory: Memory | None = None) -> bool:
    held = load() if memory is None else memory
    return all(step in held.done
               for step in ORDER if applies(step, held.choice))

def state_of(step: str, memory: Memory | None = None) -> str:
    """"""
    held = load() if memory is None else memory
    if not applies(step, held.choice):
        return SKIPPED
    return DONE if step in held.done else PENDING

CHECKS: dict[str, Callable[[], Step]] = {}

def check(step: str) -> Step:
    """"""
    runner = CHECKS.get(step)
    if runner is None:
        return Step(step, PENDING, "this build has no check for that step yet")
    try:
        return runner()
    except Exception as exc:  # noqa: BLE001 -- a check never takes a screen down
        return Step(step, STUCK, f"the check could not run: {exc}")

def finish(step: str, memory: Memory | None = None, *,
           measured: Step | None = None) -> Step:
    """"""
    held = load() if memory is None else memory
    answer = measured if measured is not None else check(step)
    if answer.state != DONE:
        return answer
    held.done[step] = time.time()
    save(held)
    return answer

def again(step: str, memory: Memory | None = None) -> Memory:
    """"""
    held = load() if memory is None else memory
    held.done.pop(step, None)
    save(held)
    return held

def choose(route: str, memory: Memory | None = None) -> Memory:
    """"""
    held = load() if memory is None else memory
    held.choice = route if route in ("rented", "local") else ""
    if held.choice:
        held.done[CHOICE] = time.time()
    else:
        held.done.pop(CHOICE, None)
    save(held)
    return held
