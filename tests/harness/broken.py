""""""
from __future__ import annotations

import json
import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

@dataclass
class Stubbed:
    """"""

    calls: list[tuple[str, tuple[Any, ...]]] = field(default_factory=list)

class Broken:
    """"""

    def __init__(self, root: Path, data: Path, monkeypatch: Any) -> None:
        self.root = root
        self.data = data
        self.monkeypatch = monkeypatch
        self.settings: dict[str, str] = {}
        self.stub = Stubbed()
        self._build()

    def _build(self) -> None:
        """"""
        (self.root / "web").mkdir(parents=True, exist_ok=True)
        (self.root / "web" / "node_modules" / ".bin").mkdir(
            parents=True, exist_ok=True)
        (self.root / "web" / "node_modules" / "@esbuild").mkdir(
            parents=True, exist_ok=True)

        (self.root / "web" / "node_modules" / "@esbuild" / _npm_platform()).mkdir(
            parents=True, exist_ok=True)
        for name in ("vite", "tsc"):
            one = self.root / "web" / "node_modules" / ".bin" / name
            one.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            one.chmod(one.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
        (self.root / "web" / "package.json").write_text(
            '{"name":"castden-web"}', encoding="utf-8")
        (self.root / "web" / "package-lock.json").write_text(
            '{"lockfileVersion":3}\n', encoding="utf-8")
        (self.root / ".env.example").write_text(
            "RUNPOD_API_KEY=\nCIVITAI_TOKEN=\nCOMFY_URL=\n", encoding="utf-8")
        (self.root / ".env").write_text("", encoding="utf-8")
        (self.root / "server").mkdir(exist_ok=True)
        (self.root / "server" / "__init__.py").write_text("", encoding="utf-8")
        self.data.mkdir(parents=True, exist_ok=True)

    def no_env(self) -> "Broken":
        """"""
        (self.root / ".env").unlink(missing_ok=True)
        return self

    def env_not_utf8(self) -> "Broken":
        """"""
        (self.root / ".env").write_bytes(b"RUNPOD_API_KEY=abc\xff\xfedef\n")
        return self

    def env_key_without_value(self) -> "Broken":
        (self.root / ".env").write_text(
            "RUNPOD_API_KEY\nCIVITAI_TOKEN=\n", encoding="utf-8")
        return self

    def env_unreadable(self) -> "Broken":
        (self.root / ".env").write_text("RUNPOD_API_KEY=x\n", encoding="utf-8")
        (self.root / ".env").chmod(0o000)
        return self

    def setting(self, name: str, value: str) -> "Broken":
        self.settings[name] = value
        return self

    def runtime_directory_missing(self) -> "Broken":
        import shutil

        shutil.rmtree(self.data, ignore_errors=True)
        return self

    def runtime_directory_unwritable(self) -> "Broken":
        self.data.mkdir(parents=True, exist_ok=True)
        self.data.chmod(0o500)
        return self

    def runtime_directory_inside_the_checkout(self) -> "Broken":
        """"""
        inside = self.root / "runtime"
        inside.mkdir(exist_ok=True)
        self.settings["FARM_DATA"] = str(inside)
        return self

    def no_node_modules(self) -> "Broken":
        import shutil

        shutil.rmtree(self.root / "web" / "node_modules", ignore_errors=True)
        return self

    def node_modules_for(self, platform: str = "win32-x64") -> "Broken":
        """"""
        import shutil

        scope = self.root / "web" / "node_modules" / "@esbuild"
        shutil.rmtree(scope, ignore_errors=True)
        (scope / platform).mkdir(parents=True)
        rollup = self.root / "web" / "node_modules" / "@rollup"
        rollup.mkdir(exist_ok=True)
        (rollup / f"rollup-{platform}-gnu").mkdir(exist_ok=True)
        return self

    def bin_not_executable(self) -> "Broken":
        """"""
        for one in (self.root / "web" / "node_modules" / ".bin").iterdir():
            one.chmod(0o644)
        return self

    def lockfile_dirty(self) -> "Broken":
        """"""
        (self.root / "web" / "package-lock.json").write_text(
            '{"lockfileVersion":3,"peer":true}\n', encoding="utf-8")
        return self

    def ds_store(self) -> "Broken":
        """"""
        (self.root / ".DS_Store").write_bytes(b"\x00\x01Bud1\xff\xfe")
        return self

    def job_record(self, kind: str, state: str, *, boot: str = "a-dead-process",
                   step: str = "", error: str = "") -> "Broken":
        """"""
        target = self.data / "jobs-test.json"
        held = {}
        if target.exists():
            held = json.loads(target.read_text(encoding="utf-8"))
        held[kind] = {
            "kind": kind, "state": state, "step": step,
            "steps_done": 4, "steps_total": 9, "started": 0.0,
            "finished": 0.0, "error": error, "result": {},
            "budget": 300.0, "boot": boot, "seconds": 66.0,
        }
        target.write_text(json.dumps(held), encoding="utf-8")
        return self

    def job_record_of_an_unknown_kind(self) -> "Broken":
        """"""
        return self.job_record("teleport", "running")

    def job_file_corrupt(self) -> "Broken":
        (self.data / "jobs-test.json").write_text("{not json", encoding="utf-8")
        return self

    def provider(self, *, reachable: bool = True, status: int = 200,
                 pods: list[dict[str, Any]] | None = None,
                 volumes: list[dict[str, Any]] | None = None) -> "Broken":
        """"""
        from farm.runpod import client as real

        recorded = self.stub

        genuine = real.Rented

        class Stub:
            def __init__(self, key: str, **_: Any) -> None:

                if not key.strip():
                    raise real.RentedError("No RunPod API key.")

            def _answer(self, name: str, args: tuple[Any, ...]) -> Any:
                recorded.calls.append((name, args))
                if not reachable:
                    raise real.RentedError(
                        f"RunPod could not be reached: {_UNREACHABLE}. That is "
                        f"this machine's network rather than the key.")
                if status != 200:

                    raise real.RentedError(
                        genuine._refusal(self, _http_error(status)))
                return None

            def pods(self, *args: Any) -> Any:
                self._answer("pods", args)
                return list(pods or [])

            def volumes(self, *args: Any) -> Any:
                self._answer("volumes", args)
                return list(volumes or [])

            def __getattr__(self, name: str) -> Any:
                def call(*args: Any, **_: Any) -> Any:
                    return self._answer(name, args)
                return call

        self.monkeypatch.setattr(real, "Rented", Stub)
        return self

_UNREACHABLE = "[Errno 8] nodename nor servname provided"

def _http_error(status: int) -> Any:
    """"""
    import io
    import urllib.error

    return urllib.error.HTTPError(
        url="https://rest.runpod.io/v1/pods", code=status,
        msg="refused", hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b'{"detail":"a reason the provider gave"}'))

def _npm_platform() -> str:
    """"""
    machine = os.uname().machine if hasattr(os, "uname") else "x64"
    arch = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64"}.get(
        machine, machine)
    system = {"darwin": "darwin", "linux": "linux"}.get(sys.platform, sys.platform)
    return f"{system}-{arch}"
