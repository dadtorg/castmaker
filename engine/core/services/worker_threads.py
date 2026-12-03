from __future__ import annotations
import asyncio
import concurrent.futures
import inspect
import threading
from typing import Any, Awaitable, Callable

class OwnerLoopProxy:

    def __init__(self, target: Any, loop: asyncio.AbstractEventLoop):
        self.target, self.loop = (target, loop)

    def __getattr__(self, name: str):
        value = getattr(self.target, name)
        if not callable(value):
            return value
        if inspect.iscoroutinefunction(value):

            async def call(*args, **kwargs):
                if asyncio.get_running_loop() is self.loop:
                    return await value(*args, **kwargs)
                future = asyncio.run_coroutine_threadsafe(value(*args, **kwargs), self.loop)
                return await asyncio.wrap_future(future)
            return call

        def call(*args, **kwargs):
            try:
                current = asyncio.get_running_loop()
            except RuntimeError:
                current = None
            if current is self.loop:
                return value(*args, **kwargs)
            result: concurrent.futures.Future = concurrent.futures.Future()

            def invoke():
                if result.cancelled():
                    return
                try:
                    result.set_result(value(*args, **kwargs))
                except BaseException as exc:
                    result.set_exception(exc)
            self.loop.call_soon_threadsafe(invoke)
            return result.result()
        return call

def proxy(target: Any, loop: asyncio.AbstractEventLoop | None) -> Any:
    if loop is None:
        return target
    if isinstance(target, OwnerLoopProxy):
        if target.loop is loop:
            return target
        target = target.target
    return OwnerLoopProxy(target, loop)

async def run_worker(body: Callable[[], Awaitable[None]], *, name: str) -> None:
    ready: concurrent.futures.Future = concurrent.futures.Future()
    finished: concurrent.futures.Future = concurrent.futures.Future()
    state: dict[str, Any] = {}

    def thread_main():

        async def main():
            state['loop'] = asyncio.get_running_loop()
            state['task'] = asyncio.current_task()
            ready.set_result(None)
            await body()
        try:
            asyncio.run(main())
        except BaseException as exc:
            if not ready.done():
                ready.set_exception(exc)
            if not finished.done():
                finished.set_exception(exc)
        else:
            if not finished.done():
                finished.set_result(None)
    thread = threading.Thread(target=thread_main, name=name, daemon=True)
    ready_wait = asyncio.wrap_future(ready)
    finished_wait = asyncio.wrap_future(finished)

    async def settled(future: asyncio.Future) -> BaseException | None:
        while not future.done():
            try:
                await asyncio.shield(future)
            except asyncio.CancelledError:
                continue
            except BaseException:
                break
        return asyncio.CancelledError() if future.cancelled() else future.exception()
    thread.start()
    try:
        await asyncio.shield(ready_wait)
        await asyncio.shield(finished_wait)
    except asyncio.CancelledError:
        startup_error = await settled(ready_wait)
        if startup_error is None and (not finished.done()):
            worker_loop = state['loop']
            try:
                worker_loop.call_soon_threadsafe(state['task'].cancel)
            except RuntimeError:
                if not worker_loop.is_closed():
                    raise
        await settled(finished_wait)
        raise
    except BaseException:
        await settled(finished_wait)
        raise
