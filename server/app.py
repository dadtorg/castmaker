""""""
from __future__ import annotations

import faulthandler
import threading
from typing import Any
import sys
import http
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError, StarletteHTTPException
from fastapi.responses import FileResponse, JSONResponse

from installer import environment, runtime
from server import trace

ROOT = Path(__file__).resolve().parent.parent

HOST = "127.0.0.1"

PORT = 8421

WEB_DIST = ROOT / "web" / "dist"

CODE_STATUS: dict[str, int] = {
    "not_found": 404,
    "invalid": 422,
    "conflict": 409,
    "age_gate": 409,
}

STATUS_CODE: dict[int, str] = {404: "not_found", 422: "invalid", 409: "conflict"}

class ApiError(Exception):
    """"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        detail: dict[str, object] | None = None,
    ) -> None:

        if code not in CODE_STATUS:
            raise ValueError(
                f"{code!r} is not one of the four codes documented in "
                f"docs/09-api/conventions.md: "
                f"{', '.join(sorted(CODE_STATUS))}. Raise one of those, or "
                f"add the new code to that document and to CODE_STATUS first."
            )
        super().__init__(message)
        self.code = code
        self.message = message
        self.detail: dict[str, object] = {} if detail is None else detail

    @property
    def status(self) -> int:
        return CODE_STATUS[self.code]

def envelope(code: str, message: str, detail: dict[str, object]) -> dict[str, object]:
    """"""
    return {"error": {"code": code, "message": message, "detail": detail}}

def frames_directory() -> Path:
    """"""
    return (runtime.data_directory(environment.load()) / runtime.FRAMES).resolve()

def startup_refusal(settings: dict[str, str]) -> str:
    """"""
    try:
        directory = runtime.data_directory(settings)
    except runtime.RuntimeLocationError as exc:
        return (
            f"REFUSED TO START -- the runtime directory cannot be resolved.\n"
            f"    {exc}\n"
            f"Set FARM_DATA to the directory the library database and the "
            f"frames should live in."
        )
    if runtime.is_inside_checkout(directory):
        return (
            f"REFUSED TO START -- the runtime directory resolves inside this "
            f"checkout:\n"
            f"    {directory}\n"
            f"A live database and its -wal and -shm files replicate through a "
            f"file-sync daemon whatever .gitignore says, which corrupts them. "
            f"Set FARM_DATA to a directory outside {ROOT}."
        )
    return ""

def _reason_phrase(status: int) -> str:
    """"""
    try:
        phrase = http.HTTPStatus(status).phrase
    except ValueError:
        return "http_error"
    return phrase.lower().replace(" ", "_").replace("-", "_")

def _validation_message(errors: list[dict[str, object]]) -> tuple[str, list[str]]:
    """"""
    fields: list[str] = []
    parts: list[str] = []
    for error in errors:
        location = error.get("loc") or ()
        name = ".".join(str(piece) for piece in location) or "body"
        fields.append(name)
        parts.append(f"{name}: {error.get('msg', 'is not acceptable')}")
    listed = "; ".join(parts)
    return (
        f"The request body is not the shape this endpoint accepts -- "
        f"{listed}. Send JSON matching the endpoint's documented body.",
        fields,
    )

def create_app() -> FastAPI:
    """"""

    from server import routes

    @asynccontextmanager
    async def lifespan(application):
        host = application.state.studio
        settings = environment.load()

        try:
            from farm.runpod import managed_control

            managed_control.rearm(settings)
        except Exception:  # noqa: BLE001 -- see above
            pass

        from farm.runpod import simulate

        if simulate.enabled(settings):

            print("Castmaker is in rehearsal mode (CASTDEN_SIMULATE_PROVISION): "
                  "nothing will be rented.")
        from starlette.concurrency import run_in_threadpool

        from server import library_upgrade

        try:
            if await run_in_threadpool(library_upgrade.upgrade, host):
                print("Castmaker updated your library for this version. Your work is kept.")
        except Exception as error:  # noqa: BLE001 -- the library stays as it was and setup offers the repair
            print(f"Your library could not be updated: {error} Your work is kept.")
        try:
            await host.start()
        except Exception:
            host.error = "Studio could not reconnect. Open setup to repair RPG; your work is kept."
        try:
            yield
        finally:
            await host.stop()

    app = FastAPI(
        title="Castmaker",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )

    from server.local_security import validate

    @app.middleware("http")
    async def _local_boundary(request: Request, call_next):
        refusal = validate(request)
        if refusal is not None:
            return refusal
        return await call_next(request)

    @app.get("/api/health")
    def health() -> dict[str, object]:
        return {"product": "castden", "version": "1.0.0", "ready": True,
                "instance_id": os.environ.get("CASTDEN_INSTANCE_ID", "")}

    @app.middleware("http")
    async def _traced(request: Request, call_next):  # type: ignore[no-untyped-def]
        if not trace.on():
            return await call_next(request)
        began = time.monotonic()
        trace.write("http.request", method=request.method,
                    path=request.url.path, query=str(request.url.query))
        try:
            answer = await call_next(request)
        except BaseException as exc:

            safe = RuntimeError("Unexpected internal failure").with_traceback(exc.__traceback__)
            trace.failure("http.crash", safe, method=request.method,
                          path=request.url.path,
                          error_type=type(exc).__name__,
                          ms=round((time.monotonic() - began) * 1000, 1))
            raise
        trace.write("http.response", method=request.method,
                    path=request.url.path, status=answer.status_code,
                    ms=round((time.monotonic() - began) * 1000, 1))
        return answer

    def _note(status: int, request: Request, said: str) -> None:
        from server.report import redact

        print(f"[castmaker] {status} {request.method} {request.url.path}: {redact(said)[:400]}",
              file=sys.stderr, flush=True)

    @app.exception_handler(ApiError)
    async def _refused(request: Request, exc: ApiError) -> JSONResponse:
        _note(exc.status, request, exc.message)
        trace.write("api.refused", code=exc.code, status=exc.status,
                    path=request.url.path, message=exc.message)
        return JSONResponse(
            status_code=exc.status,
            content=envelope(exc.code, exc.message, exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    async def _unshaped(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        message, fields = _validation_message(list(exc.errors()))
        trace.write("api.unshaped", path=request.url.path, fields=fields,
                    message=message)
        return JSONResponse(
            status_code=CODE_STATUS["invalid"],
            content=envelope("invalid", message, {"fields": fields}),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:

        status = int(exc.status_code)
        if isinstance(exc.detail, dict) and isinstance(exc.detail.get("code"), str) and isinstance(exc.detail.get("message"), str):
            _note(status, request, exc.detail["message"])
            return JSONResponse(status_code=status, content=envelope(
                exc.detail["code"], exc.detail["message"], exc.detail.get("detail") or {}))
        code = STATUS_CODE.get(status) or _reason_phrase(status)

        said = str(exc.detail) if exc.detail else _reason_phrase(status)
        _note(status, request, said)
        message = f"{said} -- {request.method} {request.url.path}"
        trace.write("api.http_error", status=status, code=code,
                    method=request.method, path=request.url.path)
        return JSONResponse(status_code=status, content=envelope(code, message, {}))

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        _note(500, request, f"unexpected {type(exc).__name__}, traceback below")
        safe = RuntimeError("Unexpected internal failure").with_traceback(exc.__traceback__)
        trace.failure("api.unhandled", safe, method=request.method,
                      path=request.url.path, error_type=type(exc).__name__)
        return JSONResponse(
            status_code=500,
            content=envelope(
                "internal_error",
                "Castmaker encountered an unexpected error. Reconnect to check the outcome before trying again.",
                {},
            ),
        )

    app.include_router(routes.router, prefix="/api")

    from server import readiness_routes

    app.include_router(readiness_routes.router, prefix="/api")

    from server import documentation

    app.include_router(documentation.router)

    from server.studio_host import attach
    app.state.studio = attach(app)

    @app.get("/assets/{file:path}")
    async def asset(file: str) -> FileResponse:
        root = (WEB_DIST / "assets").resolve()
        target = (root / file).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise ApiError(
                "not_found",
                f"The interface has not been built, or it holds no {file!r}. "
                f"Bundle files are served out of {root}. Run `npm run build` "
                f"in {ROOT / 'web'}.",
                detail={"file": file},
            )
        return FileResponse(target)

    @app.get("/media/{path:path}")
    async def media(path: str) -> FileResponse:
        root = frames_directory()
        target = (root / path).resolve()

        if not target.is_relative_to(root) or not target.is_file():
            raise ApiError(
                "not_found",
                f"No frame is stored at {path!r}. Frames are served out of "
                f"{root}, and a path resolving anywhere else is refused.",
                detail={"path": path},
            )
        return FileResponse(target)

    @app.get("/")
    async def interface() -> FileResponse:
        index = WEB_DIST / "index.html"
        if not index.is_file():
            raise ApiError(
                "not_found",
                f"The interface has not been built, so there is nothing at "
                f"{index}. Run `npm run build` in {ROOT / 'web'}, or run "
                f"`npm run dev` there and open the interface on its own port.",
                detail={"expected": str(index)},
            )
        return FileResponse(index)

    return app

def serve(port: int = PORT, *, reload: bool = False) -> None:
    """"""
    faulthandler.enable()
    refusal = startup_refusal(environment.load())
    if refusal:
        raise SystemExit(f"\n  {refusal}\n")

    print(f"\n  Castmaker -- starting on http://{HOST}:{port}\n")
    trace.announce()

    if reload:

        uvicorn.run("server.app:create_app", factory=True, host=HOST,
                    port=port, reload=True, reload_dirs=[str(ROOT / "server"),
                                                         str(ROOT / "farm"),
                                                         str(ROOT / "installer")])
        return
    global _SERVER
    _SERVER = uvicorn.Server(uvicorn.Config(create_app(), host=HOST, port=port))
    _SERVER.run()
    if _RESTART.is_set():
        raise SystemExit(RESTART_CODE)

RESTART_CODE = 75
_SERVER: Any = None
_RESTART = threading.Event()

def request_restart(delay: float = 0.4) -> bool:
    """"""
    server = _SERVER
    if server is None:
        return False
    _RESTART.set()
    threading.Timer(delay, lambda: setattr(server, "should_exit", True)).start()
    return True
