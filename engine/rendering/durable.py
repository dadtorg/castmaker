""""""
from __future__ import annotations
from contextlib import contextmanager
import copy
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import warnings

from .config import RenderFailed, http_headers
from .transport import open_request
from installer.runtime import replace_file

MAX_JSON = 16_000_000
MAX_PNG = 40_000_000
MAX_PIXELS = 16_777_216

class DurableRenderUnresolved(RenderFailed):
    """"""
    ambiguous = True

def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()).hexdigest()

def recovery_workflow(workflow: dict, operation_id: str) -> tuple[dict, list[str]]:
    graph = copy.deepcopy(workflow)
    prefix = "castden-recovery/" + hashlib.sha256(operation_id.encode()).hexdigest()
    outputs = []
    next_id = max([int(k) for k in graph if str(k).isdigit()] + [0]) + 1
    for key, node in list(graph.items()):
        if node.get("class_type") != "SaveImageWebsocket":
            continue
        nid = str(next_id); next_id += 1
        while nid in graph:
            nid = str(next_id); next_id += 1
        graph[nid] = {"class_type": "SaveImage", "inputs": {
            "images": copy.deepcopy(node["inputs"]["images"]),
            "filename_prefix": prefix + "/artifact-" + str(len(outputs) + 1)}}
        outputs.append(nid)
    if not outputs or len(outputs) > 16:
        raise RenderFailed("Durable rendering requires between one and sixteen final image outputs")
    return graph, outputs

def regular(path: Path, *, directory=False):
    if not path.is_absolute():
        raise RenderFailed("Render operation storage requires an absolute path")
    for part in [*path.parents, path]:
        if part.is_symlink() or (hasattr(part, "is_junction") and part.is_junction()):
            raise RenderFailed("Render operation storage contains a link; preserve it and choose regular storage")
    if path.exists() and not (path.is_dir() if directory else path.is_file()):
        raise RenderFailed("Render operation storage has an unexpected file type")

def atomic(path: Path, data: bytes):
    regular(path)
    fd, temporary = tempfile.mkstemp(prefix=".render-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.chmod(temporary, 0o600)
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        replace_file(temporary, path)
        if os.name != "nt":
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        Path(temporary).unlink(missing_ok=True)

def save(path: Path, value: dict):
    atomic(path, json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode())

def read(path: Path):
    regular(path)
    if not path.exists():
        return None
    try:
        if path.stat().st_size > MAX_JSON:
            raise ValueError
        value = json.loads(path.read_bytes())
        if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1:
            raise ValueError
        return value
    except (OSError, ValueError):
        raise DurableRenderUnresolved("The saved render record is damaged. Preserve it and reconcile the original request") from None

@contextmanager
def locked(directory: Path):
    regular(directory, directory=True)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / ".lock"
    regular(path)
    with path.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0); stream.write(b"\0"); stream.flush(); stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise DurableRenderUnresolved("This render operation is already running; wait for its result") from None
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0); msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

def png_info(data: bytes) -> dict:
    from PIL import Image
    if not data.startswith(b"\x89PNG\r\n\x1a\n") or len(data) > MAX_PNG:
        raise DurableRenderUnresolved("The saved render output is not a bounded PNG; preserve the operation and retrieve it again")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                width, height = image.size
                if width <= 0 or height <= 0 or width * height > MAX_PIXELS:
                    raise ValueError
                image.verify()
            with Image.open(io.BytesIO(data)) as image:
                image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise DurableRenderUnresolved("The saved render output failed PNG verification; preserve the operation and retrieve it again") from None
    return {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "width": width, "height": height}

def request(base: str, path: str, token: str | None, remaining, *, body=None, binary=False):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={**http_headers(token), **({"Content-Type": "application/json"} if body is not None else {})})
    limit = MAX_PNG if binary else MAX_JSON
    with open_request(req, timeout=remaining()) as response:
        chunks, count = [], 0
        read_chunk = getattr(response, "read1", response.read)
        while True:
            remaining()
            chunk = read_chunk(min(65536, limit + 1 - count))
            if not chunk:
                break
            chunks.append(chunk); count += len(chunk)
            if count > limit:
                raise DurableRenderUnresolved("The renderer returned an oversized response; preserve the operation and reconnect")
        data = b"".join(chunks)
    return data if binary else json.loads(data)

def matching(row, record) -> str | None:
    if not isinstance(row, (list, tuple)) or len(row) < 4:
        return None
    identifier, graph, extra = row[1:4]
    if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", identifier) or not isinstance(extra, dict):
        return None
    if any(extra.get(k) != v for k, v in record["extra_data"].items()):
        return None
    if fingerprint(graph) != record["submitted_workflow_sha256"]:
        raise DurableRenderUnresolved("The renderer's operation tag belongs to a different workflow; preserve both records")
    return identifier

def reconcile(base, token, record, remaining):
    try:
        queue = request(base, "/queue", token, remaining)
        history = request(base, "/history?max_items=200", token, remaining)
        if not isinstance(queue, dict) or not isinstance(history, dict):
            raise ValueError
        candidates = set()
        for key in ("queue_running", "queue_pending"):
            rows = queue.get(key)
            if not isinstance(rows, list):
                raise ValueError
            for row in rows:
                identifier = matching(row, record)
                if identifier:
                    candidates.add(identifier)
        for row in history.values():
            if not isinstance(row, dict):
                raise ValueError
            identifier = matching(row.get("prompt"), record)
            if identifier:
                candidates.add(identifier)
    except DurableRenderUnresolved:
        raise
    except Exception:
        raise DurableRenderUnresolved("The original submission could not be reconciled. Reconnect and retry this same task; no replacement was submitted") from None
    if len(candidates) != 1:
        raise DurableRenderUnresolved("The renderer has no unique record of this submission. Preserve the task and inspect its queue/history before starting a separate render")
    return candidates.pop()

def submit_durable(url: str, workflow: dict, *, operation_id: str, directory: Path,
                   timeout: float, token: str | None = None, receipt: dict | None = None):
    if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", operation_id):
        raise RenderFailed("Durable rendering requires a stable job identifier")
    if type(timeout) not in {int, float} or not math.isfinite(timeout) or not 0 < timeout <= 7200:
        raise RenderFailed("Choose a render timeout between zero and two hours")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RenderFailed("Use a direct renderer address without embedded credentials")
    base = url.rstrip("/")
    converted, output_nodes = recovery_workflow(workflow, operation_id)
    identity = {"operation_id": operation_id, "endpoint_sha256": hashlib.sha256(base.encode()).hexdigest(),
                "workflow_sha256": fingerprint(workflow), "submitted_workflow_sha256": fingerprint(converted)}
    directory = Path(directory).absolute() / hashlib.sha256(operation_id.encode()).hexdigest()
    deadline = time.monotonic() + timeout
    started = time.monotonic()
    def remaining():
        left = deadline - time.monotonic()
        if left <= 0:
            raise DurableRenderUnresolved("Rendering reached its deadline. The original request is preserved; retry this same task to retrieve its result")
        return min(20.0, left)
    def result_from(record, images):
        if receipt is not None:
            receipt.update({**identity, "prompt_id": record["prompt_id"], "output_recovery": "history",
                            "operation_status": "succeeded", "submitted_workflow": converted})
        return images, round(time.monotonic() - started, 1)
    try:
        with locked(directory):
            record_path = directory / "intent.json"
            complete_path = directory / "complete.json"
            record, complete = read(record_path), read(complete_path)
            for item in (record, complete):
                if item and any(item.get(k) != value for k, value in identity.items()):
                    raise DurableRenderUnresolved("This job belongs to a different workflow or renderer. Preserve its original record before planning a separate render")
            if complete:
                images = []
                if complete.get("status") != "succeeded" or not isinstance(complete.get("artifacts"), list) or not 1 <= len(complete["artifacts"]) <= 256:
                    raise DurableRenderUnresolved("The completed render receipt is damaged; preserve it for reconciliation")
                for index, artifact in enumerate(complete["artifacts"]):
                    path = directory / ("output-" + str(index) + ".png")
                    regular(path)
                    if not path.is_file() or path.stat().st_size > MAX_PNG:
                        raise DurableRenderUnresolved("A completed render artifact is missing. Preserve its receipt before recovery")
                    data = path.read_bytes()
                    if png_info(data) != artifact:
                        raise DurableRenderUnresolved("A completed render artifact changed. Preserve its receipt before recovery")
                    images.append(data)
                return result_from(complete, images)
            if record is None:
                client_id = uuid.uuid4().hex
                record = {"schema": 1, **identity, "status": "submitted", "prompt_id": None,
                          "client_id": client_id, "created_at": time.time(),
                          "extra_data": {"castden_operation_id": operation_id, "castden_workflow_sha256": identity["submitted_workflow_sha256"], "client_id": client_id}}
                save(record_path, record)
                try:
                    response = request(base, "/prompt", token, remaining, body={"prompt": converted, "client_id": client_id, "extra_data": record["extra_data"]})
                    identifier = response.get("prompt_id") if isinstance(response, dict) else None
                    if isinstance(identifier, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,160}", identifier):
                        record.update(prompt_id=identifier, status="accepted")
                        save(record_path, record)
                except urllib.error.HTTPError as error:
                    if 400 <= error.code < 500 and error.code != 408:
                        record.update(status="refused", refusal_status=error.code)
                        save(record_path, record)
                except Exception:

                    pass
            if record.get("status") in {"refused", "error"}:
                raise RenderFailed("This render has a recorded failure. Repair its cause, then explicitly create a new render")
            if (not isinstance(record.get("client_id"), str) or not re.fullmatch(r"[a-f0-9]{32}", record["client_id"])
                    or record.get("extra_data") != {"castden_operation_id": operation_id, "castden_workflow_sha256": identity["submitted_workflow_sha256"], "client_id": record["client_id"]}):
                raise DurableRenderUnresolved("The saved render ownership record is damaged. Preserve it and reconcile the original request")
            if record.get("prompt_id") is None:
                record.update(prompt_id=reconcile(base, token, record, remaining), status="accepted")
                save(record_path, record)
            identifier = record["prompt_id"]
            if not isinstance(identifier, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", identifier):
                raise DurableRenderUnresolved("The saved renderer prompt identifier is invalid; preserve its operation record")
            while True:
                remaining()
                payload = request(base, "/history/" + identifier, token, remaining)
                if not isinstance(payload, dict):
                    raise DurableRenderUnresolved("The renderer history is invalid; preserve the original request")
                row = payload.get(identifier)
                if row is not None:
                    if not isinstance(row, dict) or matching(row.get("prompt"), record) != identifier:
                        raise DurableRenderUnresolved("The returned render history differs from the saved operation")
                    status = row.get("status", {})
                    if status.get("status_str") == "error":
                        record["status"] = "error"; save(record_path, record)
                        raise RenderFailed("ComfyUI could not execute this saved workflow. Repair its models or nodes before requesting another render")
                    if status.get("completed") is True and status.get("status_str") == "success":
                        images, artifacts = [], []
                        for index, node in enumerate(output_nodes):
                            output = row.get("outputs", {}).get(node, {}).get("images", [])
                            if not isinstance(output, list) or not 1 <= len(output) <= 16:
                                raise DurableRenderUnresolved("The completed workflow has no recoverable saved output; preserve the original request")
                            expected_folder = "castden-recovery/" + hashlib.sha256(operation_id.encode()).hexdigest()
                            for descriptor in output:
                                if (not isinstance(descriptor, dict) or descriptor.get("type") != "output" or not isinstance(descriptor.get("subfolder"), str) or descriptor["subfolder"].replace("\\", "/") != expected_folder
                                        or not isinstance(descriptor.get("filename"), str) or not re.fullmatch(r"artifact-" + str(index + 1) + r"_[A-Za-z0-9_-]+\.png", descriptor["filename"])):
                                    raise DurableRenderUnresolved("The renderer returned an unexpected output location; preserve its original request")
                                path = "/view?" + urllib.parse.urlencode({k: descriptor[k] for k in ("filename", "subfolder", "type")})
                                data = request(base, path, token, remaining, binary=True)
                                artifact = png_info(data)
                                atomic(directory / ("output-" + str(len(images)) + ".png"), data)
                                images.append(data); artifacts.append(artifact)
                        complete = {"schema": 1, **identity, "status": "succeeded", "prompt_id": identifier, "artifacts": artifacts, "completed_at": time.time()}
                        save(complete_path, complete)
                        return result_from(complete, images)
                time.sleep(min(1.0, remaining()))
    except RenderFailed:
        raise
    except Exception:
        raise DurableRenderUnresolved("Rendering could not finish retrieving its saved output. Reconnect and retry this same task; no replacement was submitted") from None
