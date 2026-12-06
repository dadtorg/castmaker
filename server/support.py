""""""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
FOLDER = "bug-reports"
PNG = b"\x89PNG\r\n\x1a\n"
MOST_BYTES = 25 * 1024 * 1024
MOST_COMMENT = 8000

_REQUEST = re.compile(r'^(?P<head>.*?)"(?P<method>[A-Z]+) (?P<path>\S+) (?P<version>HTTP/[\d.]+)" (?P<status>\d{3})(?P<tail>.*)$')
_ADDRESS = re.compile(r"\b(?!127\.0\.0\.1\b)\d{1,3}(?:\.\d{1,3}){3}\b")
_IMAGE = re.compile(r"[\w%.~/\\-]*\.(?:png|jpe?g|webp|gif)\b", re.IGNORECASE)
_REMOTE = re.compile(r"^(?:[a-z+]+://)?(?:[^@/\s]+@)?(?P<host>[^/:\s]*github[^/:\s]*)(?::\d+)?[:/]"
                     r"(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$", re.IGNORECASE)
_QUOTED = re.compile(r"'[^'\n]{1,600}'|\"[^\"\n]{1,600}\"|“[^”\n]{1,600}”|‘[^’\n]{1,600}’")


def folder(settings: dict[str, str]) -> Path:
    """"""
    from installer.runtime import data_directory

    return data_directory(settings) / FOLDER


def save_screenshot(settings: dict[str, str], data: bytes, now: float | None = None) -> str:
    """"""
    if not data.startswith(PNG):
        raise ValueError("The screenshot must be a PNG image.")
    if len(data) > MOST_BYTES:
        raise ValueError("The screenshot is larger than 25 MB. Capture a smaller area.")
    where = folder(settings)
    where.mkdir(parents=True, exist_ok=True)
    stem = "castmaker-" + time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() if now is None else now))
    name = f"{stem}.png"
    count = 1
    while (where / name).exists():
        count += 1
        name = f"{stem}-{count}.png"
    (where / name).write_bytes(data)
    return name


def _is_image(path: str) -> bool:
    bare = path.split("?", 1)[0].lower()
    return "/media/" in bare or bare.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif"))


def private(lines: list[str]) -> list[str]:
    """"""
    out: list[str] = []
    missing: Counter[str] = Counter()
    others: Counter[str] = Counter()
    first_at: dict[str, int] = {}
    for line in lines:
        line = _ADDRESS.sub("<address>", line)
        request = _REQUEST.match(line)
        if request is not None and _is_image(request.group("path")):
            status = request.group("status")
            bucket = missing if status == "404" else others
            key = request.group("path").split("?", 1)[0] if status == "404" else status
            if not bucket:
                first_at["404" if status == "404" else "image"] = len(out)
                out.append("")
            bucket[key] += 1
            continue
        if request is not None:
            path = _IMAGE.sub("<image>", request.group("path").split("?", 1)[0])
            out.append(f'{request.group("head")}"{request.group("method")} {path} {request.group("version")}" '
                       f'{request.group("status")}{request.group("tail")}')
            continue
        if line.lstrip().startswith('File "'):
            out.append(_IMAGE.sub("<image>", line))
            continue
        out.append(_QUOTED.sub("'…'", _IMAGE.sub("<image>", line)))
    if missing:
        total, images = sum(missing.values()), len(missing)
        out[first_at["404"]] = (f"{total} {'request' if total == 1 else 'requests'} for "
                                f"{'one missing image' if images == 1 else f'{images} missing images'}")
    if others:
        total = sum(others.values())
        out[first_at["image"]] = f"{total} other {'request' if total == 1 else 'requests'} for images"
    return out


_TOKEN = re.compile(r"[\w./:@#=+-]{0,120}")


def traced(lines: list[str]) -> list[str]:
    """"""
    out: list[str] = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            out += private([line])
            continue
        if not isinstance(record, dict):
            continue
        kept: dict[str, Any] = {}
        for key, value in record.items():
            if key == "traceback":
                continue
            if isinstance(value, str):
                if key == "error":
                    value = private([value.splitlines()[0] if value else ""])[0][:300]
                elif _TOKEN.fullmatch(value):
                    value = _IMAGE.sub("<image>", _ADDRESS.sub("<address>", value))
                else:
                    value = "…"
            elif isinstance(value, (dict, list)):
                value = "…"
            kept[key] = value
        out.append(json.dumps(kept, ensure_ascii=False))
    return out


def _block(title: str, lines: list[str]) -> str:
    body = "\n".join(lines).replace("```", "'''")
    return f"<details><summary>{title}</summary>\n\n```text\n{body}\n```\n\n</details>"


def issues_page(remote: str) -> str:
    """"""
    found = _REMOTE.match(remote.strip())
    if found is None:
        return ""
    return f"https://github.com/{found['owner']}/{found['repo']}/issues/new"


def repository_issues(root: Path = ROOT, run: Callable[..., Any] = subprocess.run) -> str:
    """"""
    try:
        done = run(["git", "-C", str(root), "remote", "get-url", "origin"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return issues_page(done.stdout) if done.returncode == 0 else ""


def title_of(comment: str) -> str:
    """"""
    first = next((line.strip() for line in comment.splitlines() if line.strip()), "")
    if not first:
        return "Bug report"
    return "Bug: " + (first if len(first) <= 70 else first[:69].rstrip() + "…")


def build(comment: str, screenshot: str, screen: str, errors: list[str],
          blocks: list[tuple[str, list[str]]], trail: list[str], redact: Callable[[str], str],
          issues: str = "") -> dict[str, Any]:
    """"""
    said = redact(comment.strip()[:MOST_COMMENT])
    head = ["### What went wrong", "", said if said else "_No comment._", ""]
    if screenshot:
        head.append(f"**Screenshot:** `{screenshot}`. Attach it here from the screenshot folder.")
    if screen:
        head.append(f"**Screen:** `{_IMAGE.sub('<image>', screen.split('?', 1)[0])[:200]}`")
    parts = ["\n".join(head).rstrip()]
    shown = [line for line in (str(one).strip() for one in errors[:20]) if line]
    if shown:
        parts.append(_block("Errors on screen", [redact(line) for line in private(shown)]))
    for name, lines in blocks:
        parts.append(_block(name.capitalize(), [redact(line) for line in private(lines)]))
    if trail:
        parts.append(_block("Last trace", [redact(line) for line in traced(trail)]))
    title = title_of(said)
    return {
        "text": "\n\n".join(parts) + "\n",
        "title": title,
        "issue_url": f"{issues}?{urlencode({'title': title})}" if issues else "",
    }


def _wsl() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False


def open_folder(path: Path, *, platform: str | None = None,
                spawn: Callable[..., Any] = subprocess.Popen,
                start: Callable[[str], None] | None = None,
                wsl: Callable[[], bool] = _wsl) -> bool:
    """"""
    platform = sys.platform if platform is None else platform
    path.mkdir(parents=True, exist_ok=True)
    try:
        if platform == "win32":
            (start or getattr(os, "startfile"))(str(path))
            return True
        if platform == "darwin":
            command = ["open", str(path)]
        elif wsl():
            windows = subprocess.run(["wslpath", "-w", str(path)], capture_output=True, text=True, timeout=10, check=True)
            command = ["explorer.exe", windows.stdout.strip()]
        else:
            command = ["xdg-open", str(path)]
        spawn(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError, AttributeError):
        return False
