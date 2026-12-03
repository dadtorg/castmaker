""""""
from __future__ import annotations

import json
import os
import threading
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from installer.runtime import replace_file
from server import trace

RUNNING = "running"
DONE = "done"
FAILED = "failed"

@dataclass(frozen=True)
class Job:
    """"""

    kind: str
    state: str
    step: str
    steps_done: int
    steps_total: int
    started: float
    finished: float = 0.0
    error: str = ""
    result: dict = field(default_factory=dict)

    budget: float = 0.0

    detail: dict = field(default_factory=dict)
    earlier: bool = False
    version: str = ""
    began_at: float = 0.0
    ended_at: float = 0.0

    @property
    def seconds(self) -> float:
        return (self.finished or time.monotonic()) - self.started

class JobError(RuntimeError):
    """"""

def _redacted(text: str) -> str:
    """"""
    try:
        from server.report import redact

        return redact(text)
    except Exception:  # noqa: BLE001
        return "The error could not be reported without risking a credential."

_lock = threading.Lock()
_jobs: dict[str, Job] = {}

BOOT = uuid.uuid4().hex

ROOT = Path(__file__).resolve().parent.parent.parent

def _running_version() -> str:
    try:
        from server.build import version

        return version()
    except Exception:  # noqa: BLE001 -- a job record never stops the job
        return ""


def _file() -> Path:
    """"""
    import hashlib

    from farm import config

    here = hashlib.sha256(str(ROOT).encode("utf-8")).hexdigest()[:10]
    return config.data_dir() / f"jobs-{here}.json"

def _save() -> None:
    """"""
    try:
        path = _file()
        path.parent.mkdir(parents=True, exist_ok=True)
        held = {kind: {**asdict(job), "boot": BOOT, "seconds": job.seconds}
                for kind, job in _jobs.items()}
        temporary = path.with_name(path.name + f".{os.getpid()}.new")
        temporary.write_text(json.dumps(held, indent=1), encoding="utf-8")
        replace_file(temporary, path)
    except OSError:

        pass

def _load() -> None:
    """"""
    try:
        raw = json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict):
        return
    for kind, row in raw.items():
        if not isinstance(row, dict):
            continue
        try:
            seconds = float(row.get("seconds") or 0.0)
            job = Job(
                kind=str(row.get("kind") or kind),
                state=str(row.get("state") or FAILED),
                step=str(row.get("step") or ""),
                steps_done=int(row.get("steps_done") or 0),
                steps_total=int(row.get("steps_total") or 0),

                started=time.monotonic() - seconds,
                finished=time.monotonic() if row.get("finished") else 0.0,
                error=str(row.get("error") or ""),
                result=dict(row.get("result") or {}),
                budget=float(row.get("budget") or 0.0),
                earlier=bool(row.get("earlier")) or row.get("boot") != BOOT,
                version=str(row.get("version") or ""),
                began_at=float(row.get("began_at") or 0.0),
                ended_at=float(row.get("ended_at") or 0.0),
            )
        except (TypeError, ValueError):
            continue
        if row.get("boot") != BOOT and job.state == RUNNING:
            job = replace(
                job, state=FAILED, finished=time.monotonic(),
                error=(
                    "Setting up stopped when the server restarted, so this "
                    "run did not finish. Nothing already on the disk was "
                    "lost -- starting again carries on from there rather "
                    "than beginning again. Check for a machine still running "
                    "at https://console.runpod.io/pods ."
                ))
        _jobs[kind] = job

_load()

class Progress:
    """"""

    def __init__(self, kind: str, total: int) -> None:
        self._kind = kind
        self._total = total
        self._done = 0

    def say(self, step: str) -> None:
        """"""
        trace.write("job.step", kind=self._kind, step=step,
                    done=self._done, total=self._total)
        with _lock:
            held = _jobs.get(self._kind)
            if held is not None:

                kept = held.detail if step == held.step else {}
                _jobs[self._kind] = replace(held, step=step,
                                            steps_done=self._done, detail=kept)
                _save()

    def detail(self, **fields: float | int | str) -> None:
        """"""
        with _lock:
            held = _jobs.get(self._kind)
            if held is not None:
                _jobs[self._kind] = replace(held, detail=dict(fields))
                _save()

    def finished_step(self) -> None:
        self._done += 1

    def allow(self, seconds: float) -> None:
        """"""
        trace.write("job.budget", kind=self._kind, seconds=float(seconds))
        with _lock:
            held = _jobs.get(self._kind)
            if held is not None:
                _jobs[self._kind] = replace(held, budget=float(seconds))
                _save()

def start(kind: str, work, *, steps: int = 1):
    """"""
    with _lock:
        held = _jobs.get(kind)
        if held is not None and held.state == RUNNING:
            raise JobError(
                f"A {kind} is already running. It has been going for "
                f"{held.seconds:.0f}s, at: {held.step}"
            )
        _jobs[kind] = Job(kind=kind, state=RUNNING, step="starting",
                          steps_done=0, steps_total=steps,
                          started=time.monotonic(), began_at=time.time(),
                          version=_running_version())
        _save()

    progress = Progress(kind, steps)

    def _ended(state: str, *, error: str = "",
               result: dict | None = None) -> None:
        """"""
        with _lock:
            held = _jobs.get(kind)
            if held is None:
                return
            if state == DONE:

                _jobs[kind] = replace(
                    held, state=DONE, finished=time.monotonic(), ended_at=time.time(),
                    step="finished", steps_done=held.steps_total,
                    detail={}, result=dict(result or {}))
            else:
                _jobs[kind] = replace(
                    held, state=FAILED, finished=time.monotonic(), ended_at=time.time(), error=error)
            _save()

    trace.write("job.start", kind=kind, steps=steps)

    def run() -> None:

        try:
            result = work(progress) or {}

        except BaseException as exc:  # noqa: BLE001 -- the reason is the product

            said = _redacted(str(exc) or exc.__class__.__name__)
            _ended(FAILED, error=said)
            trace.failure("job.failed", exc, kind=kind)
            
            traceback.print_exc()

            if isinstance(exc, (SystemExit, KeyboardInterrupt)):
                raise
            return
        try:
            _ended(DONE, result=result)
        except BaseException as exc:  # noqa: BLE001 -- see above

            _ended(FAILED, error=_redacted(
                f"The work finished and its result could not be recorded: "
                f"{type(exc).__name__}: {exc}"))
            trace.failure("job.unrecordable", exc, kind=kind)
            traceback.print_exc()
            return
        trace.write("job.done", kind=kind,
                    result=sorted(dict(result).keys()))

    thread = threading.Thread(target=run, name=f"castden-{kind}", daemon=True)
    thread.start()
    return kind

def read(kind: str) -> Job | None:
    """"""
    with _lock:
        return _jobs.get(kind)

def forget(kind: str) -> None:
    """"""
    with _lock:
        held = _jobs.get(kind)
        if held is not None and held.state == RUNNING:
            raise JobError(f"The {kind} is still running.")
        _jobs.pop(kind, None)

        _save()
