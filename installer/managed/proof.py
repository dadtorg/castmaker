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
import stat
import tempfile
import time
from typing import Any, Callable, Iterator
from urllib.parse import urlencode
import uuid
import warnings

from PIL import Image

from .agent import AgentError
from installer.runtime import replace_file

MAX_PNG_BYTES = 40_000_000
MAX_PIXELS = 16_777_216
MAX_HISTORY_BYTES = 8_000_000

class ProofError(RuntimeError):
    def __init__(self, code: str, message: str, *, ambiguous: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.ambiguous = ambiguous

def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()
    except (ValueError, TypeError):
        raise ProofError("invalid_workflow", "The qualification workflow must contain ordinary JSON values.") from None

def _regular(path: Path) -> None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ProofError("unsafe_storage", "Qualification storage contains an unsafe file. Preserve it and restore a regular file.")
    if path.exists() and os.name != "nt" and stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ProofError("unsafe_storage", "Restore owner-only permissions on the qualification files before continuing.")

def _atomic(path: Path, content: bytes) -> None:
    _regular(path)
    fd, name = tempfile.mkstemp(prefix=".qualification-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.chmod(name, 0o600)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        replace_file(name, path)
        if os.name != "nt":
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    finally:
        Path(name).unlink(missing_ok=True)

def _read(path: Path) -> dict[str, Any] | None:
    _regular(path)
    if not path.exists():
        return None
    try:
        if path.stat().st_size > 1_000_000:
            raise ValueError
        value = json.loads(path.read_bytes())
        if not isinstance(value, dict) or type(value.get("schema")) is not int or value["schema"] != 1:
            raise ValueError
        return value
    except (ValueError, OSError):
        raise ProofError("damaged_record", "Saved qualification progress is damaged. Preserve the original; do not submit a replacement blindly.", ambiguous=True) from None

@contextmanager
def _lock(directory: Path, operation: str) -> Iterator[None]:
    path = directory / ("." + operation + ".lock")
    _regular(path)
    fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as held:
        try:
            if os.name == "nt":
                import msvcrt
                if path.stat().st_size == 0:
                    held.write(b"\0")
                    held.flush()
                held.seek(0)
                msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(held.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ProofError("already_running", "Another installer is checking this qualification. Reconnect to its saved progress.", ambiguous=True) from None
        yield

def _workflow(workflow: dict[str, Any], operation: str) -> tuple[dict[str, Any], str, str]:
    if not isinstance(workflow, dict) or not workflow or len(_canonical(workflow)) > 500_000:
        raise ProofError("invalid_workflow", "The qualification workflow is missing or too large.")
    for identifier, node in workflow.items():
        if not isinstance(identifier, str) or not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            raise ProofError("invalid_workflow", "Check the qualification workflow's node definitions.")
    referenced = set()
    for node in workflow.values():
        for value in node["inputs"].values():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[0], str) and type(value[1]) is int:
                referenced.add(value[0])
    saves = [identifier for identifier, node in workflow.items() if node.get("class_type") == "SaveImageWebsocket" and identifier not in referenced]
    if len(saves) != 1 or set(workflow[saves[0]]["inputs"]) != {"images"}:
        raise ProofError("invalid_workflow", "Qualification needs one final SaveImageWebsocket output.")
    converted = copy.deepcopy(workflow)
    converted[saves[0]]["class_type"] = "SaveImage"
    converted[saves[0]]["inputs"]["filename_prefix"] = "castden-qualified/" + operation
    return converted, saves[0], hashlib.sha256(_canonical(workflow)).hexdigest()

def _prompt_id(value: Any) -> str | None:
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,120}", value) else None

def _matching_prompt(value: Any, saved: dict[str, Any]) -> str | None:
    if not isinstance(value, (list, tuple)) or len(value) < 4 or not isinstance(value[3], dict):
        return None
    extra = value[3]
    if any(extra.get(key) != expected for key, expected in saved["extra_data"].items()):
        return None
    return _prompt_id(value[1])

def _get(agent: Any, path: str, timeout: Callable[[], float], *,
         progress: Callable[[str], None] | None = None, **options) -> Any:
    """"""
    next_notice = 0.0
    while True:
        try:
            return agent.request("GET", path, timeout=timeout(), **options)
        except AgentError as error:
            if error.status in {401, 403}:
                raise ProofError("authentication_failed", "The renderer rejected its private connection credential. Reconnect before continuing the saved qualification.", ambiguous=True) from None
            if error.status is not None and error.status < 500 and error.status not in {408, 425, 429}:
                raise ProofError("read_refused", f"The renderer refused the saved qualification read (HTTP {error.status}). Reconnect to verify the saved result.", ambiguous=True) from None
            if progress is not None and time.monotonic() >= next_notice:
                progress("Reconnecting to the saved renderer result; no new render was submitted.")
                next_notice = time.monotonic() + 15
            time.sleep(min(3.0, timeout()))

def _recover(agent: Any, saved: dict[str, Any], timeout: Callable[[], float],
             progress: Callable[[str], None] | None = None) -> str:
    candidates = set()
    queue = _get(agent, "/queue", timeout, limit=MAX_HISTORY_BYTES, progress=progress)
    if not isinstance(queue, dict) or any(not isinstance(queue.get(key), list) for key in ("queue_running", "queue_pending")):
        raise ProofError("unknown_submission", "The renderer did not provide enough queue information to reconcile the saved submission.", ambiguous=True)
    for row in queue["queue_running"] + queue["queue_pending"]:
        identifier = _matching_prompt(row, saved)
        if identifier:
            candidates.add(identifier)
    history = _get(agent, "/history?max_items=200", timeout, limit=MAX_HISTORY_BYTES, progress=progress)
    if not isinstance(history, dict) or len(history) > 200:
        raise ProofError("unknown_submission", "The renderer's recent history could not be reconciled safely.", ambiguous=True)
    for identifier, row in history.items():
        if isinstance(row, dict) and _matching_prompt(row.get("prompt"), saved) == identifier:
            candidates.add(identifier)
    if len(candidates) != 1:
        raise ProofError("unknown_submission", "The previous qualification has an unresolved outcome. Keep its saved intent and reconnect; no replacement was submitted.", ambiguous=True)
    return candidates.pop()

def _png(data: bytes) -> dict[str, Any]:
    if not isinstance(data, bytes) or not data.startswith(b"\x89PNG\r\n\x1a\n") or not 0 < len(data) <= MAX_PNG_BYTES:
        raise ProofError("invalid_png", "The renderer did not return a valid bounded PNG file.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as opened:
                width, height = opened.size
                if opened.format != "PNG" or not 0 < width * height <= MAX_PIXELS:
                    raise ValueError
                opened.verify()
            with Image.open(io.BytesIO(data)) as opened:
                opened.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ProofError("invalid_png", "The renderer's PNG could not be verified. Keep the saved prompt and reconnect to download it again.") from None
    return {"sha256": hashlib.sha256(data).hexdigest(), "width": width, "height": height, "bytes": len(data)}

def qualify(agent: Any, workflow: dict[str, Any], operation_id: str, directory: Path, *, timeout: float = 900,
            progress: Callable[[str], None] | None = None,
            check: Callable[[], None] | None = None) -> dict[str, Any]:
    """"""
    if not isinstance(operation_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", operation_id):
        raise ProofError("invalid_operation", "Choose a valid qualification operation identifier.")
    if type(timeout) not in {int, float} or not math.isfinite(timeout) or not 0 < timeout <= 3600:
        raise ProofError("invalid_timeout", "Choose a bounded qualification timeout.")
    target = getattr(agent, "url", "")
    if not isinstance(target, str) or not re.fullmatch(r"https://[A-Za-z0-9]+-8188\.proxy\.runpod\.net", target):
        raise ProofError("invalid_target", "Qualification requires the selected managed renderer endpoint.")
    supplied = Path(directory).expanduser()
    if supplied.is_symlink():
        raise ProofError("unsafe_storage", "Qualification storage must be a regular directory.")
    directory = supplied.resolve()
    if directory.is_relative_to(Path(__file__).resolve().parents[2]):
        raise ProofError("unsafe_storage", "Save qualification results outside the application folder.")
    converted, output_node, workflow_hash = _workflow(workflow, operation_id)
    submitted_hash = hashlib.sha256(_canonical(converted)).hexdigest()
    identity = {"operation_id": operation_id, "target_url": target, "workflow_sha256": workflow_hash,
                "submitted_workflow_sha256": submitted_hash}
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    intent_file = directory / f"{operation_id}.intent.json"
    receipt_file = directory / f"{operation_id}.receipt.json"
    png_file = directory / f"{operation_id}.png"
    notify = progress or (lambda _message: None)
    deadline = time.monotonic() + timeout
    def request_timeout() -> float:
        if check is not None:
            check()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProofError("timeout", "Qualification is still unresolved at its deadline. Saved progress is kept; reconnect before requesting another render.", ambiguous=True)
        return min(20.0, remaining)
    try:
        with _lock(directory, operation_id):
            receipt = _read(receipt_file)
            saved = _read(intent_file)
            for existing in (saved, receipt):
                if existing is not None and any(existing.get(key) != value for key, value in identity.items()):
                    raise ProofError("identity_mismatch", "This qualification belongs to a different renderer or workflow. Its saved target cannot change.")
            if receipt is not None:
                _regular(png_file)
                if receipt.get("status") != "succeeded" or receipt.get("png") != str(png_file) or not png_file.exists() or png_file.stat().st_size > MAX_PNG_BYTES:
                    raise ProofError("damaged_receipt", "The saved qualification artifact is missing or changed. Preserve the receipt and restore the verified file.")
                verified = _png(png_file.read_bytes())
                if any(receipt.get(key) != value for key, value in verified.items()):
                    raise ProofError("damaged_receipt", "The saved qualification artifact no longer matches its receipt.")
                return receipt
            if saved is None:
                client_id = uuid.uuid4().hex
                saved = {"schema": 1, **identity, "client_id": client_id, "status": "submitted", "prompt_id": None,
                         "started_at": time.time(), "output_node": output_node,
                         "extra_data": {"castden_operation_id": operation_id, "castden_workflow_sha256": workflow_hash, "client_id": client_id}}
                _atomic(intent_file, _canonical(saved))
                notify("Submitting the saved renderer qualification.")
                try:
                    answer = agent.request("POST", "/prompt", {"prompt": converted, "client_id": client_id, "extra_data": saved["extra_data"]}, timeout=request_timeout())
                    identifier = _prompt_id(answer.get("prompt_id")) if isinstance(answer, dict) else None
                    if identifier:
                        saved.update(prompt_id=identifier, status="accepted")
                        _atomic(intent_file, _canonical(saved))
                except AgentError as error:
                    if not error.uncertain and error.status is not None and 400 <= error.status < 500 and error.status != 408:
                        saved.update(status="refused", refusal_status=error.status)
                        _atomic(intent_file, _canonical(saved))
                        raise ProofError("submission_refused", f"The renderer refused the qualification (HTTP {error.status}). Repair the workflow or service before planning another operation.") from None
            if saved.get("status") in {"refused", "error"}:
                raise ProofError("execution_failed", "This qualification has a recorded failure. Review and repair it before planning a separate operation.")
            if (not isinstance(saved.get("client_id"), str) or not re.fullmatch(r"[a-f0-9]{32}", saved["client_id"])
                    or saved.get("extra_data") != {"castden_operation_id": operation_id, "castden_workflow_sha256": workflow_hash, "client_id": saved["client_id"]}
                    or type(saved.get("started_at")) not in {int, float} or not math.isfinite(saved["started_at"])
                    or saved.get("output_node") != output_node):
                raise ProofError("damaged_record", "Saved qualification ownership is incomplete. Preserve it and reconcile manually.", ambiguous=True)
            if not saved.get("prompt_id"):
                notify("Reconnecting to the saved qualification without resubmitting it.")
                saved.update(prompt_id=_recover(agent, saved, request_timeout, notify), status="accepted")
                _atomic(intent_file, _canonical(saved))
            identifier = _prompt_id(saved["prompt_id"])
            if identifier is None:
                raise ProofError("damaged_record", "The saved renderer prompt identity is invalid.", ambiguous=True)
            next_notice = 0.0
            while True:
                if time.monotonic() >= next_notice:
                    notify("Waiting for the renderer qualification to finish.")
                    next_notice = time.monotonic() + 15
                history = _get(agent, "/history/" + identifier, request_timeout,
                               limit=MAX_HISTORY_BYTES, progress=notify)
                row = history.get(identifier) if isinstance(history, dict) else None
                if row is not None:
                    if not isinstance(row, dict) or _matching_prompt(row.get("prompt"), saved) != identifier:
                        raise ProofError("identity_mismatch", "The renderer returned history that does not match this saved qualification.", ambiguous=True)
                    status = row.get("status")
                    if isinstance(status, dict) and status.get("status_str") == "error":
                        saved["status"] = "error"
                        _atomic(intent_file, _canonical(saved))
                        raise ProofError("execution_failed", "The renderer reported a qualification error. Its prompt is saved; repair the renderer before planning another operation.")
                    if isinstance(status, dict) and status.get("completed") is True and status.get("status_str") == "success":
                        outputs = row.get("outputs")
                        selected = outputs.get(output_node) if isinstance(outputs, dict) else None
                        images = selected.get("images") if isinstance(selected, dict) else None
                        if not isinstance(images, list) or len(images) != 1 or not isinstance(images[0], dict):
                            raise ProofError("missing_output", "The qualification completed without one saved PNG output.")
                        descriptor = images[0]
                        name = descriptor.get("filename")
                        if not isinstance(name, str) or not re.fullmatch(re.escape(operation_id) + r"_[A-Za-z0-9_.-]+\.png", name) or descriptor.get("subfolder") != "castden-qualified" or descriptor.get("type") != "output":
                            raise ProofError("invalid_output", "The renderer output does not belong to the saved qualification.")
                        notify("Verifying the generated PNG file and saving its receipt.")
                        data = _get(agent, "/view?" + urlencode({"filename": name, "subfolder": "castden-qualified", "type": "output"}),
                                    request_timeout, limit=MAX_PNG_BYTES, binary=True, progress=notify)
                        verified = _png(data)
                        _atomic(png_file, data)
                        receipt = {"schema": 1, **identity, "status": "succeeded", "client_id": saved["client_id"],
                                   "prompt_id": identifier, "png": str(png_file), **verified,
                                   "elapsed_seconds": max(0.0, time.time() - saved["started_at"]), "qualified_at": time.time()}
                        _atomic(receipt_file, _canonical(receipt))
                        saved["status"] = "succeeded"
                        _atomic(intent_file, _canonical(saved))
                        return receipt
                time.sleep(min(3.0, request_timeout()))
    except ProofError:
        raise
    except AgentError:
        raise ProofError("connection_lost", "The qualification connection was interrupted. Its saved intent is kept; reconnect before requesting another render.", ambiguous=True) from None
    except OSError:
        raise ProofError("storage_failed", "Qualification progress could not be saved safely. Keep the existing files and reconnect before requesting another render.", ambiguous=True) from None
