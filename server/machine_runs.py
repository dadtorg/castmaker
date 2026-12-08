""""""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

LEDGER = "machine_runs.json"
GUARD_SECONDS = 60
WATCHED_SECONDS = 120
QUIET_SECONDS = 30
FRAMES_SHOWN = 5
LAB_LANE = "lab"

_lock = threading.Lock()

def _number(value: Any) -> float | None:
    """"""
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

def _stamp(seconds: float) -> str:
    """"""
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds")

def _read(path: Path) -> dict[str, dict[str, Any]]:
    """"""
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: value for key, value in loaded.items() if isinstance(value, dict)} if isinstance(loaded, dict) else {}

def _write(path: Path, runs: dict[str, dict[str, Any]]) -> None:
    """"""
    path.parent.mkdir(parents=True, exist_ok=True)
    spare = path.with_name(path.name + ".tmp")
    spare.write_text(json.dumps(runs, sort_keys=True), encoding="utf-8")
    os.replace(spare, path)

def _end(run: dict[str, Any], now: float) -> float:
    """"""
    ended = _number(run.get("ended_at"))
    if ended is not None:
        return ended
    seen = _number(run.get("seen_at")) or now
    idle = _number(run.get("idle_release_at"))
    end = max(seen, idle + GUARD_SECONDS) if idle is not None else seen
    deadline = _number(run.get("deadline_at"))
    return min(end, deadline + GUARD_SECONDS) if deadline is not None else end

def spent(run: dict[str, Any], now: float, *, live: bool = False) -> float:
    """"""
    started = _number(run.get("started_at"))
    hourly = _number(run.get("hourly"))
    if started is None or not hourly:
        return 0.0
    end = now if live else _end(run, now)
    return hourly * max(0.0, end - started) / 3600

def images(connection: sqlite3.Connection, start: float, end: float | None = None) -> int:
    """"""
    window = " AND created_at <= ?" if end is not None else ""
    values: list[Any] = [_stamp(start)] + ([_stamp(end)] if end is not None else [])
    frames_made = connection.execute(
        "SELECT COUNT(*) FROM renders WHERE COALESCE(file_path, '') <> '' AND created_at >= ?" + window, values).fetchone()[0]
    lab = connection.execute(
        "SELECT COUNT(*) FROM jobs WHERE lane = ? AND state = 'done' AND finished_at >= ?" + window.replace("created_at", "finished_at"),
        [LAB_LANE, *values]).fetchone()[0]
    return int(frames_made) + int(lab)

def _without_seen(runs: dict[str, dict[str, Any]], pod_id: str) -> dict[str, dict[str, Any]]:
    """"""
    return {key: {field: value for field, value in run.items() if not (key == pod_id and field == "seen_at")}
            for key, run in runs.items()}

def _quiet(before: dict[str, dict[str, Any]], after: dict[str, dict[str, Any]], pod_id: str, now: float) -> bool:
    """"""
    seen = _number(before.get(pod_id, {}).get("seen_at"))
    return _without_seen(before, pod_id) == _without_seen(after, pod_id) and seen is not None and now - seen < QUIET_SECONDS

def note(path: Path, pod: dict[str, Any], connection: sqlite3.Connection | None, now: float) -> dict[str, Any]:
    """"""
    pod_id = str(pod.get("pod_id") or "")
    started = _number(pod.get("started_at"))
    with _lock:
        before = _read(path)
        runs = json.loads(json.dumps(before))
        for key, run in runs.items():
            if key == pod_id or run.get("closed") or not pod.get("asked"):
                continue
            if not pod_id and pod.get("released_pod_id") == key and now - (_number(run.get("seen_at")) or 0) < WATCHED_SECONDS:
                run["ended_at"] = now
            if connection is not None and _number(run.get("started_at")) is not None:
                run["images"] = images(connection, float(run["started_at"]), _end(run, now))
            run["spent"] = round(spent(run, now), 4)
            run["closed"] = True
        if pod_id and started is not None:
            run = runs.setdefault(pod_id, {"started_at": started})
            run.update(hourly=_number(pod.get("hourly")) or 0.0, seen_at=now,
                       idle_release_at=_number(pod.get("idle_release_at")), deadline_at=_number(pod.get("deadline_at")))
            if connection is not None:
                run["images"] = images(connection, started)
        if runs != before and not _quiet(before, runs, pod_id, now):
            _write(path, runs)
        return dict(runs.get(pod_id) or {})

def per_image(path: Path, current: str, now: float) -> float | None:
    """"""
    with _lock:
        runs = _read(path)
    money = count = 0.0
    for key, run in runs.items():
        if run.get("closed"):
            money += _number(run.get("spent")) or 0.0
        else:
            money += spent(run, now, live=key == current)
        count += _number(run.get("images")) or 0
    return round(money / count, 4) if count else None

def run_per_image(run: dict[str, Any], now: float) -> float | None:
    """"""
    count = _number(run.get("images")) or 0
    return round(spent(run, now, live=True) / count, 4) if count else None

def today(path: Path, current: str, now: float) -> float:
    """"""
    with _lock:
        runs = _read(path)
    day = datetime.fromtimestamp(now).date()
    total = 0.0
    for key, run in runs.items():
        started = _number(run.get("started_at"))
        if started is None or datetime.fromtimestamp(started).date() != day:
            continue
        total += (_number(run.get("spent")) or 0.0) if run.get("closed") else spent(run, now, live=key == current)
    return round(total, 4)

def _newest_closed(runs: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    """"""
    closed = [run for run in runs.values() if run.get("closed")]
    return max(closed, key=lambda run: _number(run.get("started_at")) or 0.0) if closed else None

def last_run(path: Path) -> dict[str, Any] | None:
    """"""
    with _lock:
        newest = _newest_closed(_read(path))
    if newest is None:
        return None
    return {"images": int(_number(newest.get("images")) or 0), "spent": round(_number(newest.get("spent")) or 0.0, 4),
            "started_at": _number(newest.get("started_at")), "ended_at": _end(newest, _number(newest.get("seen_at")) or 0.0)}

def frames(connection: sqlite3.Connection, since: float, words: Callable[[], dict[str, dict[str, Any]]],
           until: float | None = None) -> list[dict[str, str]]:
    """"""
    rows = connection.execute(
        "SELECT r.subject_type, r.subject_id, r.file_path, "
        "CASE r.subject_type WHEN 'card' THEN c.category WHEN 'outfit' THEN oc.category ELSE s.category END, "
        "CASE r.subject_type WHEN 'card' THEN c.name WHEN 'outfit' THEN oc.name ELSE s.title END, "
        "CASE r.subject_type WHEN 'card' THEN c.id WHEN 'outfit' THEN oc.id ELSE s.id END "
        "FROM renders r "
        "LEFT JOIN cards c ON r.subject_type = 'card' AND c.id = r.subject_id "
        "LEFT JOIN outfits o ON r.subject_type = 'outfit' AND o.id = r.subject_id "
        "LEFT JOIN cards oc ON oc.id = o.card_id "
        "LEFT JOIN images i ON r.subject_type = 'image' AND i.id = r.subject_id "
        "LEFT JOIN scenes s ON s.id = i.scene_id "
        "WHERE COALESCE(r.file_path, '') <> '' AND r.created_at >= ? AND r.created_at <= ? "
        "ORDER BY r.created_at DESC, r.rowid DESC LIMIT ?",
        (_stamp(since), _stamp(until) if until is not None else "9999", FRAMES_SHOWN)).fetchall()
    shown: list[dict[str, str]] = []
    vocabulary = words() if rows else {}
    for kind, subject, file_path, category, name, owner in rows:
        if not category or not owner:
            continue
        vocab = vocabulary.get(str(category), {})
        place = vocab.get({"card": "noun_plural", "outfit": "wardrobe_label"}.get(kind, "scene_word"), "")
        page = "scenes" if kind == "image" else "cards"
        href = f"#/{category}/{page}/{owner}" + {"image": f"?view={subject}", "outfit": f"?look={subject}"}.get(kind, "")
        shown.append({"file": f"/api/studio/media/renders/{Path(file_path).name}", "place": str(place),
                      "name": str(name or ""), "href": href})
    return shown

def figures(path: Path, pod: dict[str, Any], connection: sqlite3.Connection | None, now: float,
            words: Callable[[], dict[str, dict[str, Any]]]) -> dict[str, Any]:
    """"""
    run = note(path, pod, connection, now)
    pod_id = str(pod.get("pod_id") or "")
    started = _number(run.get("started_at"))
    before = None if pod_id else last_run(path)
    shown: list[dict[str, str]] = []
    if connection is not None and pod_id and started is not None:
        shown = frames(connection, started, words)
    elif connection is not None and before is not None and before.get("started_at") is not None and before["images"]:
        shown = frames(connection, float(before["started_at"]), words, before.get("ended_at"))
    return {"images": int(run.get("images") or 0), "per_image": per_image(path, pod_id, now),
            "run_per_image": run_per_image(run, now) if pod_id else None, "today": today(path, pod_id, now),
            "frames": shown, "last_run": None if before is None else {"images": before["images"], "spent": before["spent"]}}
