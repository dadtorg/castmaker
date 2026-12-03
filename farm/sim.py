""""""
from __future__ import annotations

import argparse
import hashlib
import heapq
import itertools
import json
import random
import struct
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

DEFAULT_RENDER_SECONDS = 0.05

def _png(colour: tuple[int, int, int], size: int = 48) -> bytes:
    """"""
    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (struct.pack(">I", len(payload)) + tag + payload
                + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    row = bytes(colour) * size
    raw = bytearray()
    for _ in range(size):
        raw.append(0)   
        raw += row
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))

def _colour_for(prompt_id: str) -> tuple[int, int, int]:
    digest = hashlib.sha256(prompt_id.encode("utf-8")).digest()
    return digest[0], digest[1], digest[2]

class Simulator:
    """"""

    def __init__(self, *, render_seconds: float = DEFAULT_RENDER_SECONDS,
                 fail_rate: float = 0.0, wedge_after: int = 0,
                 seed: int = 1, port: int = 0) -> None:
        self.render_seconds = max(0.0, render_seconds)
        self.fail_rate = min(1.0, max(0.0, fail_rate))
        self.wedge_after = wedge_after

        self._lock = threading.Lock()
        self._work = threading.Condition(self._lock)
        self._stopping = threading.Event()
        self._random = random.Random(seed)

        self._pending: list[tuple[int, int, str]] = []
        self._sequence = itertools.count()

        self._history: dict[str, dict[str, Any]] = {}
        self._files: dict[str, bytes] = {}
        self._requests = 0
        self._executing = 0
        self.executed = 0
        self.peak_concurrent = 0
        self.free_calls = 0

        self.user_agents: set[str] = set()

        handler = type("BoundHandler", (_Handler,), {"simulator": self})
        self._server = ThreadingHTTPServer(("127.0.0.1", port), handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"

        self._gpu = threading.Thread(target=self._gpu_loop, name="sim-gpu",
                                     daemon=True)
        self._gpu.start()
        self._serving = threading.Thread(target=self._server.serve_forever,
                                         name="sim-http", daemon=True)
        self._serving.start()

    def __enter__(self) -> Simulator:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        """"""
        self._stopping.set()
        with self._work:
            self._work.notify_all()
        self._server.shutdown()
        self._server.server_close()
        self._gpu.join(timeout=5)
        self._serving.join(timeout=5)

    def _submit(self, prompt_id: str, *, front: bool) -> None:
        with self._work:
            heapq.heappush(self._pending,
                           (0 if front else 1, next(self._sequence), prompt_id))
            self._history[prompt_id] = {
                "status": {"status_str": "pending", "completed": False,
                           "messages": []},
                "outputs": {},
            }
            self._work.notify()

    def _saw(self, user_agent: str) -> bool:
        """"""
        with self._lock:
            self.user_agents.add(user_agent)
            self._requests += 1
            return 0 < self.wedge_after < self._requests

    def _gpu_loop(self) -> None:
        while True:
            with self._work:
                while not self._pending and not self._stopping.is_set():
                    self._work.wait()
                if self._stopping.is_set():
                    return
                _rank, _sequence, prompt_id = heapq.heappop(self._pending)
                self._executing += 1
                self.peak_concurrent = max(self.peak_concurrent,
                                           self._executing)

            time.sleep(self.render_seconds)

            with self._lock:

                failed = self._random.random() < self.fail_rate
                self._executing -= 1
                self.executed += 1
                self._history[prompt_id] = (
                    _failed_entry(prompt_id) if failed
                    else self._succeeded_entry(prompt_id)
                )

    def _succeeded_entry(self, prompt_id: str) -> dict[str, Any]:
        filename = f"{prompt_id}.png"
        self._files[filename] = _png(_colour_for(prompt_id))
        return {
            "status": {"status_str": "success", "completed": True,
                       "messages": []},
            "outputs": {"9": {"images": [{"filename": filename,
                                          "subfolder": "",
                                          "type": "output"}]}},
        }

    def _history_for(self, prompt_id: str) -> dict[str, Any]:
        with self._lock:
            entry = self._history.get(prompt_id)

        if entry is None or entry["status"].get("status_str") == "pending":
            return {}
        return {prompt_id: entry}

    def _file(self, filename: str) -> bytes | None:
        with self._lock:
            return self._files.get(filename)

    def _freed(self) -> None:
        with self._lock:
            self.free_calls += 1

    def _bank_files(self) -> tuple[list[str], list[str]]:
        """"""
        try:
            from farm import recipes
        except Exception:

            return [], []

        checkpoints: list[str] = []
        adapters: list[str] = []
        try:
            bank = recipes.load()
        except Exception:
            return [], []
        for recipe in bank.recipes.values():
            base = getattr(recipe, "base", "")
            if base and base not in checkpoints:
                checkpoints.append(base)
            for name, _strength in getattr(recipe, "loras", ()):
                if name.startswith(recipes.SLOT_PREFIX):
                    continue
                if name not in adapters:
                    adapters.append(name)
        return sorted(checkpoints), sorted(adapters)

    def _system_stats(self) -> dict[str, Any]:
        """"""
        with self._lock:
            queued = len(self._pending)
            running = 1 if self._executing else 0
        return {
            "system": {
                "comfyui_version": "simulated",
                "python_version": "simulated",
                "simulated": True,
            },
            "devices": [{
                "name": "castden simulator",
                "type": "sim",
                "index": 0,
                "vram_total": 0,
                "vram_free": 0,
                "torch_vram_total": 0,
                "torch_vram_free": 0,
            }],
            "queue": {"pending": queued, "running": running},
        }

    def _object_info(self) -> dict[str, Any]:
        """"""
        checkpoints, adapters = self._bank_files()
        return {
            "CheckpointLoaderSimple": {
                "input": {"required": {"ckpt_name": [checkpoints, {}]}},
                "output": ["MODEL", "CLIP", "VAE"],
                "category": "loaders",
            },
            "LoraLoader": {
                "input": {"required": {"lora_name": [adapters, {}]}},
                "output": ["MODEL", "CLIP"],
                "category": "loaders",
            },
        }

def _failed_entry(prompt_id: str) -> dict[str, Any]:
    return {
        "status": {"status_str": "error", "completed": False,
                   "messages": [["execution_error",
                                 f"simulated failure for {prompt_id}"]]},
        "outputs": {},
    }

class _Handler(BaseHTTPRequestHandler):
    simulator: Simulator     

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """"""

    def do_POST(self) -> None:
        self._answer_or_wedge(self._post)

    def do_GET(self) -> None:
        self._answer_or_wedge(self._get)

    def _answer_or_wedge(self, answer) -> None:
        if self.simulator._saw(self.headers.get("User-Agent") or ""):

            self.simulator._stopping.wait()
            return
        answer()

    def _post(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""

        if parsed.path == "/prompt":
            try:
                payload = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                self._json(400, {"error": "invalid JSON"})
                return
            if "prompt" not in payload:
                self._json(400, {"error": "missing 'prompt'"})
                return
            prompt_id = str(payload.get("prompt_id") or "")
            if not prompt_id:
                self._json(400, {"error": "missing 'prompt_id'"})
                return
            self.simulator._submit(prompt_id, front=bool(payload.get("front")))
            self._json(200, {"prompt_id": prompt_id, "number": 0,
                             "node_errors": {}})
            return

        if parsed.path == "/free":
            self.simulator._freed()
            self._json(200, {})
            return

        self._json(404, {"error": f"unknown path {parsed.path}"})

    def _get(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path == "/system_stats":
            self._json(200, self.simulator._system_stats())
            return

        if parsed.path == "/object_info":
            self._json(200, self.simulator._object_info())
            return

        if parsed.path.startswith("/history/"):
            self._json(200, self.simulator._history_for(
                parsed.path[len("/history/"):]))
            return

        if parsed.path == "/view":
            filename = (parse_qs(parsed.query).get("filename") or [""])[0]
            pixels = self.simulator._file(filename)
            if pixels is None:
                self._json(404, {"error": f"no such file {filename}"})
                return
            self._send(200, "image/png", pixels)
            return

        self._json(404, {"error": f"unknown path {parsed.path}"})

    def _json(self, code: int, payload: dict) -> None:
        self._send(code, "application/json", json.dumps(payload).encode())

    def _send(self, code: int, content_type: str, body: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

def main() -> None:
    parser = argparse.ArgumentParser(
        description="A fake ComfyUI: four endpoints, one serial GPU thread.")
    parser.add_argument("--port", type=int, default=8188)
    parser.add_argument("--render-seconds", type=float,
                        default=DEFAULT_RENDER_SECONDS,
                        help="how long one fake render takes")
    parser.add_argument("--fail-rate", type=float, default=0.0,
                        help="fraction of renders that report an error")
    parser.add_argument("--wedge-after", type=int, default=0,
                        help="stop answering after N requests (0 = never)")
    parser.add_argument("--seed", type=int, default=1,
                        help="fixes the failure draw, so a run is repeatable")
    args = parser.parse_args()

    fake = Simulator(port=args.port, render_seconds=args.render_seconds,
                     fail_rate=args.fail_rate, wedge_after=args.wedge_after,
                     seed=args.seed)
    print(f"fake ComfyUI on {fake.url} — one serial GPU thread, "
          f"{args.render_seconds}s per render, fail_rate={args.fail_rate}, "
          f"wedge_after={args.wedge_after or 'never'}", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print()
    finally:
        fake.close()

if __name__ == "__main__":
    main()
