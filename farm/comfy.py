""""""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

import httpx

USER_AGENT = "castden-farm/0.1"

PENDING, DONE, FAILED = "pending", "done", "failed"

GATEWAY_ERRORS = (502, 503, 504)
GATEWAY_RETRIES = 3
GATEWAY_BACKOFF_SECONDS = 1.5

DEFAULT_TIMEOUT_SECONDS = 20.0

class Gone(RuntimeError):
    """"""

class EngineError(RuntimeError):
    """"""

@dataclass(frozen=True)
class Progress:
    """"""
    state: str
    images: tuple[Mapping[str, Any], ...] = ()
    error: str = ""

def prompt_id_for(request_digest: str) -> str:
    """"""
    if len(request_digest) < 32:
        raise ValueError(
            f"request_digest {request_digest!r} is {len(request_digest)} "
            f"characters; a prompt id needs at least 32. It should be the "
            f"sha256 hex `queue.request_digest()` returns."
        )
    try:
        return str(uuid.UUID(hex=request_digest[:32]))
    except ValueError as exc:

        raise ValueError(
            f"request_digest {request_digest[:32]!r} is not hexadecimal, so "
            f"it cannot become a prompt id. It should be the sha256 hex "
            f"`queue.request_digest()` returns, not a ticket id or a label."
        ) from exc

class Client:
    """"""

    def __init__(self, *, base_url: str, token: str = "",
                 timeout: float = DEFAULT_TIMEOUT_SECONDS) -> None:
        if not base_url.strip():
            raise ValueError(
                "base_url is empty. It should be a ComfyUI's address, such as "
                "http://127.0.0.1:8188 for a local box or a proxy URL for a "
                "rented one. Set COMFY_URL, or pass one."
            )
        headers = {"User-Agent": USER_AGENT}
        if token.strip():
            headers["Authorization"] = f"Bearer {token.strip()}"
        self._http = httpx.Client(base_url=base_url.rstrip("/"),
                                  headers=headers, timeout=timeout)

    def __enter__(self) -> Client:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    def submit(self, workflow: Mapping[str, Any], *, prompt_id: str,
               front: bool = False) -> str:
        """"""
        response = self._http.post(
            "/prompt",
            json={"prompt": dict(workflow), "prompt_id": prompt_id,
                  "front": front},
        )
        self._raise_for("POST", "/prompt", response)
        returned = str(response.json().get("prompt_id") or "")
        if returned and returned != prompt_id:

            return returned
        return prompt_id

    def poll(self, prompt_id: str) -> Progress:
        """"""
        body = self._get_json(f"/history/{prompt_id}")
        entry = body.get(prompt_id)
        if not entry:
            
            return Progress(PENDING)

        status = entry.get("status") or {}
        if not status.get("completed"):
            if str(status.get("status_str") or "") == "error":
                return Progress(FAILED, error=_message_of(status))
            return Progress(PENDING)

        images = tuple(_images_of(entry.get("outputs") or {}))
        if not images:

            return Progress(
                FAILED,
                error="the engine reported success but produced no image",
            )
        return Progress(DONE, images=images)

    def download(self, image: Mapping[str, Any]) -> bytes:
        """"""
        filename = str(image.get("filename") or "")
        if not filename:
            raise EngineError(
                f"image descriptor {dict(image)!r} names no filename, so "
                f"there is nothing to fetch. It should be an entry from a "
                f"/history outputs block."
            )
        params = {
            "filename": filename,
            "subfolder": str(image.get("subfolder") or ""),
            "type": str(image.get("type") or "output"),
        }
        return self._get_bytes("/view", params)

    def free_memory(self) -> bool:
        """"""
        try:
            response = self._http.post("/free", json={"free_memory": True})
        except httpx.HTTPError:
            return False
        return response.status_code < 400

    def _get_json(self, url: str) -> dict[str, Any]:
        response = self._get_with_retry(url, None)
        try:
            body = response.json()
        except ValueError as exc:
            raise EngineError(
                f"GET {url} answered {response.status_code} with a body that "
                f"is not JSON: {response.text[:200]!r}"
            ) from exc
        return body if isinstance(body, dict) else {}

    def _get_bytes(self, url: str, params: Mapping[str, str]) -> bytes:
        return self._get_with_retry(url, params).content

    def _get_with_retry(self, url: str,
                        params: Mapping[str, str] | None) -> httpx.Response:
        last: Exception | None = None
        for attempt in range(GATEWAY_RETRIES + 1):
            try:
                response = self._http.get(url, params=params)
            except httpx.HTTPError as exc:
                last = exc
            else:
                if response.status_code not in GATEWAY_ERRORS:
                    self._raise_for("GET", url, response)
                    return response
                last = EngineError(
                    f"GET {url} -> HTTP {response.status_code} from the proxy"
                )
            if attempt < GATEWAY_RETRIES:
                time.sleep(GATEWAY_BACKOFF_SECONDS * (attempt + 1))
        assert last is not None
        raise last

    @staticmethod
    def _raise_for(method: str, url: str, response: httpx.Response) -> None:
        if response.status_code < 400:
            return
        if response.status_code == 404:
            raise Gone(
                f"{method} {url} -> 404. A proxy answers 404 on every path "
                f"for a machine that no longer exists, so this is the engine "
                f"being gone rather than one missing route. Release the "
                f"ticket; do not fail it."
            )
        raise EngineError(
            f"{method} {url} -> HTTP {response.status_code} "
            f"{response.reason_phrase} :: {response.text[:200]}"
        )

def _message_of(status: Mapping[str, Any]) -> str:
    """"""
    messages = status.get("messages") or []
    for entry in messages:
        if isinstance(entry, (list, tuple)) and entry:
            return " ".join(str(part) for part in entry)
    return str(status.get("status_str") or "the engine reported an error")

def _images_of(outputs: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """"""
    found: list[Mapping[str, Any]] = []
    for node_id in sorted(outputs):
        node = outputs[node_id]
        if not isinstance(node, Mapping):
            continue
        for image in node.get("images") or []:
            if isinstance(image, Mapping) and image.get("filename"):
                found.append(image)
    return found
