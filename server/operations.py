""""""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

from engine.core.errors import invalid
from server import telemetry
from server.studio_media import _capacity as thumb_capacity, _pending as thumb_pending
from server.studio_modules import ModuleError

COMFY_TIMEOUT = httpx.Timeout(5.0, connect=5.0)

def _require_installed(host: Any) -> None:
    if not host.module.installed():
        raise HTTPException(409, "RPG needs installation or repair. Open setup to resume; your work is kept.")

def _data_root(host: Any) -> Path:
    return host.module.catalog.parent

def _get_db():
    from engine.core.db import connect
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()

def _get_read_db():
    from engine.core.db import connect_read
    conn = connect_read()
    try:
        yield conn
    finally:
        conn.close()

def _get_pools(request: Request):
    return request.app.state.pools

async def _comfy_get(client: httpx.AsyncClient, url: str, token: str, path: str) -> dict | None:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        response = await client.get(url.rstrip("/") + path, headers=headers)
    except (httpx.TimeoutException, httpx.RequestError):
        return None
    if response.status_code != 200:
        return None
    try:
        return response.json()
    except ValueError:
        return None

def _rendering_router(host: Any) -> APIRouter:
    router = APIRouter(prefix="/rendering", tags=["ops-rendering"])

    @router.get("/status")
    async def status(conn=Depends(_get_read_db)) -> dict[str, Any]:
        by_lane: dict[str, dict[str, int]] = {}
        for row in conn.execute("SELECT lane, state, COUNT(*) AS n FROM jobs GROUP BY lane, state"):
            by_lane.setdefault(row["lane"], {})[row["state"]] = row["n"]
        out: dict[str, Any] = {"jobs": by_lane, "reachable": False, "message": "", "gpu": None,
                                "queue": None, "capabilities": {"clear_finished": True}}
        try:
            config = await run_in_threadpool(host.configuration)
        except ModuleError as exc:
            out["message"] = str(exc)
            return out
        if not config.get("comfy_url"):
            out["message"] = "Reconnect rendering in setup, then retry."
            return out
        async with httpx.AsyncClient(timeout=COMFY_TIMEOUT, trust_env=False) as client:
            stats = await _comfy_get(client, config["comfy_url"], config["comfy_token"], "/system_stats")
            queue = await _comfy_get(client, config["comfy_url"], config["comfy_token"], "/queue")
        if stats is None:
            out["message"] = "The renderer did not answer. Confirm it is running and reconnect in setup."
            return out
        devices = stats.get("devices") if isinstance(stats, dict) else None
        if isinstance(devices, list) and devices and isinstance(devices[0], dict):
            device = devices[0]
            out["gpu"] = {"name": device.get("name"), "vram_total_bytes": device.get("vram_total"),
                          "vram_free_bytes": device.get("vram_free")}
        out["reachable"] = True
        out["message"] = "Connected."
        if isinstance(queue, dict):
            out["queue"] = {"running": len(queue.get("queue_running") or []),
                            "pending": len(queue.get("queue_pending") or [])}
        else:
            out["message"] = "Connected, but the queue depth could not be read."
        return out

    @router.post("/check-recipes")
    async def check_recipes() -> dict[str, Any]:
        try:
            config = await run_in_threadpool(host.configuration)
        except ModuleError as exc:
            raise HTTPException(409, str(exc)) from None
        if not config.get("comfy_url"):
            raise HTTPException(409, "Reconnect rendering in setup, then retry.")
        async with httpx.AsyncClient(timeout=COMFY_TIMEOUT, trust_env=False) as client:
            nodes = await _comfy_get(client, config["comfy_url"], config["comfy_token"], "/object_info")
        if not isinstance(nodes, dict) or not nodes:
            raise HTTPException(409, "The renderer's node catalog could not be read. Confirm it is running.")
        from engine.rendering.requirements import rpg_problems
        problems = rpg_problems(nodes)
        return {"ready": not problems, "problems": problems}

    return router

def _prune_jobs(conn: Any, keep_days: int, confirm_count: int) -> dict[str, Any]:
    """"""
    import json
    import os
    from engine.core.db import db_path
    from engine.core.services import data_report
    if keep_days < 1:
        raise invalid("keep_days must be at least 1; 0 would retire today's work.")
    doomed = data_report.retirable_jobs(conn, keep_days)
    if confirm_count != len(doomed):
        return {"removed": 0, "refused": f"The plan said {confirm_count} and there are now {len(doomed)}. "
                                         "Nothing was removed. Reload and try again."}
    if doomed:
        with (db_path().parent / "jobs-archive.jsonl").open("a", encoding="utf-8") as handle:
            for job in doomed:
                handle.write(json.dumps(job, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        conn.executemany("DELETE FROM jobs WHERE id = ?", [(job["id"],) for job in doomed])
        conn.commit()
    return {"removed": len(doomed), "refused": ""}

def _data_router(host: Any) -> APIRouter:
    router = APIRouter(prefix="/data", tags=["ops-data"])

    @router.get("/report")
    def report(conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_report
        return data_report.run(conn)

    @router.post("/prune")
    def prune(body: dict[str, Any] = Body(...), conn=Depends(_get_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_report
        category = body.get("category")
        try:
            confirm_count = int(body.get("confirm_count"))
        except (TypeError, ValueError):
            raise invalid("confirm_count is required.") from None
        if category == "jobs":
            return _prune_jobs(conn, int(body.get("keep_days", 30)), confirm_count)
        if category == "orphan_renders":
            return data_report.prune_orphans(conn, delete_files=bool(body.get("delete_files", True)), confirm_count=confirm_count)
        raise invalid("category must be 'jobs' or 'orphan_renders'.")

    @router.get("/stale-plates")
    def stale_plates(conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core import genres
        from engine.core.services import plate_repair
        return plate_repair.plan(conn, list(genres.ids()))

    @router.post("/stale-plates/rewrite")
    def rewrite_stale(body: dict[str, Any] = Body(...), conn=Depends(_get_db), pools=Depends(_get_pools)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import plate_repair
        category = str(body.get("category") or "")
        try:
            confirm_count = int(body.get("confirm_count"))
        except (TypeError, ValueError):
            raise invalid("confirm_count is required.") from None
        if not category:
            raise invalid("category is required.")
        if pools is None:
            raise HTTPException(409, "Studio is reconnecting. Open setup and repair RPG to resume.")
        result = plate_repair.rewrite(conn, pools, category=category, confirm_count=confirm_count,
                                       and_render=bool(body.get("and_render", False)))
        conn.commit()
        return result

    @router.get("/purge/plan")
    def purge_plan(category: str, scope: str, card_id: str | None = None, before: str | None = None,
                   with_cards: bool = False, include_starred: bool = False, conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_purge
        return data_purge.plan(conn, category=category, scope=scope, card_id=card_id, before=before,
                               with_cards=with_cards, include_starred=include_starred)

    @router.post("/purge")
    def purge(body: dict[str, Any] = Body(...), conn=Depends(_get_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_purge
        category, scope, token = body.get("category"), body.get("scope"), body.get("token")
        if not all(isinstance(value, str) and value for value in (category, scope, token)):
            raise invalid("category, scope and token are required.")
        card_id, before = body.get("card_id"), body.get("before")
        if card_id is not None and not isinstance(card_id, str):
            raise invalid("card_id must be text.")
        if before is not None and not isinstance(before, str):
            raise invalid("before must be text.")
        return data_purge.run(conn, token=token, category=category, scope=scope, card_id=card_id, before=before,
                              with_cards=body.get("with_cards") is True, include_starred=body.get("include_starred") is True)

    @router.get("/purge/cards")
    def purge_cards(category: str, conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_purge
        return {"cards": data_purge.cards(conn, category)}

    @router.get("/health")
    def health(conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_report
        return data_report.health(conn)

    @router.post("/compact")
    def compact(conn=Depends(_get_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_report
        return data_report.compact(conn)

    @router.post("/shrink")
    def shrink(conn=Depends(_get_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import data_report, provenance_store
        shrunk = provenance_store.shrink(conn)
        refusal = data_report.compact_refusal(conn)
        compacted = None if refusal else data_report.compact(conn)
        return {**shrunk, "compact": compacted, "compact_refused": refusal, "after": provenance_store.plan(conn)}

    @router.get("/perf")
    def perf(hours: int = 24, category: str | None = None, conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core import db_timing
        from engine.core.services import perf_report
        hours = max(1, min(int(hours), 24 * 30))
        writer = perf_report.writer(hours)
        writer.pop("ledger", None)  
        return {"db": db_timing.report(hours * 3600), "steps": perf_report.steps(conn, hours, category),
                "writer": writer}

    @router.get("/backup")
    def list_backups() -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import backup
        return {"backups": backup.list_backups(_data_root(host))}

    @router.post("/backup")
    def make_backup() -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import backup
        try:
            return backup.create(_data_root(host))
        except RuntimeError as exc:
            raise HTTPException(409, str(exc)) from None

    @router.post("/backup/{name}/verify")
    def verify_backup(name: str) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import backup
        try:
            return backup.verify(_data_root(host), name)
        except RuntimeError as exc:
            raise HTTPException(404, str(exc)) from None

    @router.post("/backup/restore")
    async def restore_backup(body: dict[str, Any] = Body(...), conn=Depends(_get_read_db)) -> dict[str, Any]:
        _require_installed(host)
        from engine.core.services import backup
        name = str(body.get("name") or "")
        confirm_name = str(body.get("confirm_name") or "")
        if not name:
            raise invalid("name is required.")
        outcome = await backup.restore(_data_root(host), name=name, confirm_name=confirm_name,
                                        conn=conn, stop=host.stop, start=host.start)
        return outcome

    return router

def _telemetry_router() -> APIRouter:
    router = APIRouter(prefix="/telemetry", tags=["ops-telemetry"])

    @router.post("/client")
    def client_events(body: dict[str, Any] = Body(default={})) -> dict[str, Any]:
        events = body.get("events")
        if not isinstance(events, list):
            return {"kept": 0}
        return {"kept": telemetry.record_many(events, source="browser")}

    @router.get("/report")
    def get_report(window_s: float | None = None) -> dict[str, Any]:
        return telemetry.report(window_s)

    @router.post("/reset")
    def reset_report() -> dict[str, Any]:
        telemetry.reset()
        return {"ok": True}

    @router.get("/media")
    def media_status() -> dict[str, Any]:
        return {"inflight": len(thumb_pending), "capacity": thumb_capacity()}

    return router

def attach(app: Any, host: Any) -> None:
    """"""
    router = APIRouter(prefix="/api/studio/ops")
    router.include_router(_rendering_router(host))
    router.include_router(_data_router(host))
    router.include_router(_telemetry_router())
    app.include_router(router)

    sampler = telemetry.LoopLagSampler()
    app.state.ops_sampler = sampler

    async def _timed(request, call_next):
        sampler.ensure_running()
        return await telemetry.middleware(request, call_next)

    app.middleware("http")(_timed)
