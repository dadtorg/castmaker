from __future__ import annotations

import json
import platform
import re
import socket
import sqlite3
import time
import sys
from pathlib import Path
from typing import Any

from installer import environment
from installer.runtime import data_directory
from server import report

KEYS = ("RUNPOD_API_KEY", "CIVITAI_TOKEN", "WRITER_API_KEY", "COMFY_URL", "COMFY_TOKEN", "HUGGINGFACE_TOKEN")
LOOPBACK = {"127.0.0.1"}
EXTRA = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "sk-<redacted>"),
    (re.compile(r"\buser_[A-Za-z0-9]{12,}"), "user_<redacted>"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "<email>"),
    (re.compile(r"(?i)\b[A-Z]:\\Users\\[^\\\s\"']+"), "~"),
    (re.compile(r"/(?:U)sers/[^/\s\"']+|/(?:h)ome/[^/\s\"']+"), "~"),
)
_ADDRESS = re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])")

def _hosts() -> set[str]:
    names = {platform.node(), socket.gethostname()}
    names |= {name.split(".")[0] for name in list(names)}
    return {name for name in names if name and len(name) > 2 and name.lower() not in {"localhost", "local"}}

def redact(text: str) -> str:
    text = report.redact(text)
    for pattern, replacement in EXTRA:
        text = pattern.sub(replacement, text)
    text = _ADDRESS.sub(lambda m: m.group(0) if m.group(0) in LOOPBACK else "<address>", text)
    for host in sorted(_hosts(), key=len, reverse=True):
        text = re.sub(re.escape(host), "<this computer>", text, flags=re.I)
    return text

def _read_only(path: Path) -> sqlite3.Connection | None:
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        connection.row_factory = sqlite3.Row
        return connection
    except sqlite3.Error:
        return None

def failed_jobs(data: Path, limit: int = 10) -> list[dict[str, Any]]:
    connection = _read_only(data / "studio" / "catalog.db")
    if connection is None:
        return []
    try:
        rows = connection.execute(
            "SELECT kind, label, error, COALESCE(finished_at, created_at) AS at FROM jobs "
            "WHERE state = 'error' ORDER BY COALESCE(finished_at, created_at) DESC LIMIT ?", (limit,)).fetchall()
        return [{"kind": r["kind"], "label": r["label"] or "", "error": (r["error"] or "")[:400], "at": r["at"] or ""} for r in rows]
    except sqlite3.Error:
        return []
    finally:
        connection.close()

def rentals(data: Path, limit: int = 5) -> list[dict[str, Any]]:
    connection = _read_only(data / "managed" / "installer.db")
    if connection is None:
        return []
    try:
        rows = connection.execute(
            "SELECT id, kind, status, stage, message FROM runs ORDER BY rowid DESC LIMIT ?", (limit,)).fetchall()
        out = [{"run": r["id"][-8:], "kind": r["kind"], "status": r["status"], "stage": r["stage"],
                "message": (r["message"] or "")[:300], "events": []} for r in rows]
        for row, held in zip(rows[:2], out):
            try:
                seen = connection.execute(
                    "SELECT kind, message, created_at FROM events WHERE run_id=? ORDER BY sequence DESC LIMIT 20",
                    (row["id"],)).fetchall()
            except sqlite3.Error:
                seen = []
            held["events"] = [{"at": time.strftime("%H:%M:%S", time.gmtime(e["created_at"])), "kind": e["kind"],
                               "message": (e["message"] or "")[:240]} for e in reversed(seen)]
        return out
    except sqlite3.Error:
        return []
    finally:
        connection.close()

def watchdog(data: Path, lines: int = 12) -> list[str]:
    logs = sorted((data / "managed" / "runs").glob("*/watchdog.log"), key=lambda p: p.stat().st_mtime)
    if not logs:
        return []
    try:
        return logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()[-lines:]
    except OSError:
        return []

def setup_jobs(data: Path) -> list[dict[str, Any]]:
    out = []
    for path in sorted(data.glob("jobs-*.json")):
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for kind, job in (held.items() if isinstance(held, dict) else []):
            if isinstance(job, dict) and job.get("error"):
                out.append({"kind": kind, "state": job.get("state", ""), "step": job.get("step", ""), "error": str(job["error"])[:400]})
    return out

def keys(settings: dict[str, str]) -> dict[str, bool]:
    return {name: bool(str(settings.get(name, "")).strip()) for name in KEYS}

def node_findings(node: dict[str, Any]) -> list[str]:
    out = []
    major = int(str(node.get("node", "0")).split(".")[0] or 0)
    if major and major < 20:
        out.append(f"Node.js {node['node']} is too old. Install Node.js 22 from https://nodejs.org/en/download, then run npm run setup.")
    if node.get("setup") == "never ran":
        out.append("Setup has not run in this folder yet. Run npm run setup.")
    elif node.get("setup") == "out of date":
        out.append("Castmaker changed since setup last ran (an update or a repair). The next npm start rebuilds it.")
    if node.get("env_file") is False:
        out.append("The .env file is missing. npm run setup creates it.")
    if node.get("disk_free_gb") is not None and node["disk_free_gb"] < 5:
        out.append(f"Only {node['disk_free_gb']} GB is free on this disk. Free some space for the library.")
    return out

def output_findings(printed: list[str]) -> list[str]:
    broken = [line for line in printed if line.startswith("[castmaker] 5")]
    refused = [line for line in printed if line.startswith("[castmaker] 4")]
    out = []
    if broken:
        out.append(f"The server hit {len(broken)} internal error(s). The newest: {broken[-1]}")
    if refused:
        out.append(f"The server refused {len(refused)} recent request(s). The newest: {refused[-1]}")
    return out


def stage_findings(stages: list[dict[str, Any]]) -> list[str]:
    return [f"Setup stage '{s['label']}' is {s['state']}: {s['headline']}" for s in stages
            if s["state"] != "done" and s["headline"]]

def findings(settings: dict[str, str], data: Path, errors: list[dict], runs: list[dict], jobs: list[dict]) -> list[str]:
    out = []
    held = keys(settings)
    local = held["COMFY_URL"]
    if not local:
        for name, where in (("RUNPOD_API_KEY", "a RunPod API key"), ("CIVITAI_TOKEN", "a Civitai API key")):
            if not held[name]:
                out.append(f"{name} is not set. Setup asks for {where}; Before you start lists where to get it.")
    if not held["WRITER_API_KEY"]:
        out.append("WRITER_API_KEY is not set. Setup asks for an OpenRouter key after the first picture.")
    if not (data / "studio" / "catalog.db").is_file():
        out.append("The library has not been created yet. Finish setup and choose OPEN STUDIO.")
    for run in runs[:1]:
        if run["status"] not in ("succeeded", "running"):
            out.append(f"The last rental run ended as {run['status']} at {run['stage']}: {run['message']}")
    for job in jobs[:2]:
        out.append(f"The setup step {job['kind']} reported: {job['error']}")
    if errors:
        out.append(f"{len(errors)} recent job(s) failed. The newest, {errors[0]['kind']}, says: {errors[0]['error']}")
    return out

def build(node: dict[str, Any] | None = None) -> dict[str, Any]:
    from server.build import version
    settings = environment.load()
    data = data_directory(settings)
    stages: list[dict[str, Any]] = []
    try:
        from server import ladder
        from server.routes import _this_host
        document = ladder.build(settings, this_host=_this_host())
        stages = [{"label": str(s.get("label") or s.get("id")), "state": str(s.get("state")), "headline": str(s.get("headline") or "")}
                  for s in document.get("stages", [])]
        setup_report = report.build(document, standalone=True)
    except Exception as exc:
        setup_report = f"The setup report could not be built: {type(exc).__name__}: {exc}"
    errors, runs, jobs = failed_jobs(data), rentals(data), setup_jobs(data)
    printed = report.server_output()
    node = node or {}
    result = {
        "castmaker": version(),
        "node": node,
        "python": sys.version.split()[0],
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "data": str(data),
        "library": (data / "studio" / "catalog.db").is_file(),
        "keys": keys(settings),
        "findings": node_findings(node) + stage_findings(stages) + findings(settings, data, errors, runs, jobs) + output_findings(printed),
        "failed_jobs": errors,
        "rentals": runs,
        "setup_jobs": jobs,
        "watchdog": watchdog(data),
        "server_output": printed,
        "setup_report": setup_report,
    }
    return json.loads(redact(json.dumps(result)))

def markdown(result: dict[str, Any] | None = None) -> str:
    result = result or build()
    lines = ["### Castmaker diagnostic report", ""]
    found = result["findings"]
    lines += ["**What looks wrong**", ""] + ([f"- {one}" for one in found] or ["- Nothing obvious. The details below show what was checked."]) + [""]
    node = result.get("node") or {}
    lines += ["<details><summary>Details</summary>", "", "| Check | Result |", "| --- | --- |",
              f"| Castmaker | {node.get('castmaker') or result['castmaker']}{' (' + node['commit'] + ')' if node.get('commit') else ''} |"]
    if node:
        lines += [f"| Node.js | {node.get('node', '?')} |", f"| npm | {node.get('npm') or 'not found'} |",
                  f"| Setup | {node.get('setup', '?')} |", f"| .env | {'present' if node.get('env_file') else 'missing'} |",
                  f"| Running | {node.get('running') or 'no'} |", f"| Files changed since download | {node.get('changed_files', '?')} |"]
        if node.get("last_setup_failure"):
            lines.append(f"| Last setup failure | {str(node['last_setup_failure']).replace('|', '/')} |")
    lines += [f"| Python | {result['python']} |", f"| Platform | {result['platform']} |",
              f"| Library folder | {result['data']} |", f"| Library created | {'yes' if result['library'] else 'no'} |"]
    lines += [f"| {name} | {'set' if present else 'not set'} |" for name, present in result["keys"].items()]
    lines.append("")
    if result["failed_jobs"]:
        lines += ["**Recent failed jobs**", "", "| When | Job | Error |", "| --- | --- | --- |"]
        lines += [f"| {e['at'][:19]} | {e['kind']} | {e['error'].replace('|', '/').replace(chr(10), ' ')} |" for e in result["failed_jobs"]]
        lines.append("")
    if result["rentals"]:
        lines += ["**Rental runs**", "", "| Run | Kind | Status | Stage | Message |", "| --- | --- | --- | --- | --- |"]
        lines += [f"| {r['run']} | {r['kind']} | {r['status']} | {r['stage']} | {r['message'].replace('|', '/')} |" for r in result["rentals"]]
        lines.append("")
        for r in result["rentals"]:
            if r.get("events"):
                lines += [f"**What run {r['run']} did (UTC)**", "", "```text",
                          *[f"{e['at']}  {e['kind']:<22} {e['message']}" for e in r["events"]], "```", ""]
    for title, key in (("Watchdog log (last lines)", "watchdog"), ("Server output (last lines)", "server_output")):
        if result[key]:
            lines += [f"**{title}**", "", "```text", *result[key], "```", ""]
    lines += ["**Setup report**", "", "```text", result["setup_report"].rstrip(), "```", "", "</details>", ""]
    return "\n".join(lines)

def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    node = {}
    if "--node" in args:
        try:
            node = json.loads(Path(args[args.index("--node") + 1]).read_text(encoding="utf-8"))
        except (OSError, ValueError, IndexError):
            node = {}
    result = build(node)
    print(json.dumps(result) if "--json" in args else markdown(result))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
