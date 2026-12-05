""""""
from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

class AgentError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, uncertain: bool = False) -> None:
        super().__init__(message)
        self.status = status
        self.uncertain = uncertain

def proxy_url(pod_id: str, port: int) -> str:
    if not re.fullmatch(r"[a-zA-Z0-9]+", pod_id) or port not in {8188, 19124}:
        raise AgentError("The managed service identity is invalid.")
    return f"https://{pod_id}-{port}.proxy.runpod.net"

REFUSAL_BYTES = 4096
REFUSAL_CHARACTERS = 240

def _refusal(response: httpx.Response) -> str:
    """"""
    held = bytearray()
    try:
        for chunk in response.iter_bytes():
            held.extend(chunk)
            if len(held) > REFUSAL_BYTES:
                return ""
        answer = json.loads(held)
    except (httpx.HTTPError, OSError, ValueError, UnicodeError):
        return ""
    said = answer.get("error") if isinstance(answer, dict) else None
    if not isinstance(said, str):
        return ""
    return " ".join(said.split())[:REFUSAL_CHARACTERS]

class Agent:
    def __init__(self, pod_id: str, token: str, *, port: int = 19124,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.url = proxy_url(pod_id, port)
        self._token = token
        self._transport = transport

    def __repr__(self) -> str:
        return f"Agent(url={self.url!r}, credential_set=True)"

    def request(self, method: str, path: str, body: Any = None, *, limit: int = 4_000_000,
                timeout: float = 20, binary: bool = False) -> Any:
        if not path.startswith("/") or path.startswith("//") or "\r" in path or "\n" in path:
            raise AgentError("The managed service request is invalid.")
        payload = None if body is None else json.dumps(body, allow_nan=False).encode()
        if payload is not None and len(payload) > 1_000_000:
            raise AgentError("The installation request is too large.")
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        deadline = time.monotonic() + timeout
        try:
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False,
                              transport=self._transport) as client:
                with client.stream(method, self.url + path, content=payload, headers=headers) as response:
                    if not 200 <= response.status_code < 300:
                        said = _refusal(response)
                        raise AgentError(f"The managed service is not ready for this request (HTTP {response.status_code})."
                                         + (f" It said: {said}" if said else ""),
                                         status=response.status_code, uncertain=method != "GET" and response.status_code >= 500)
                    data = bytearray()
                    for chunk in response.iter_bytes():
                        if len(data) + len(chunk) > limit or time.monotonic() > deadline:
                            raise AgentError("The managed service response exceeded its limit.", uncertain=method != "GET")
                        data.extend(chunk)
        except AgentError:
            raise
        except (httpx.HTTPError, OSError, TimeoutError):
            raise AgentError("The managed service connection was interrupted. Saved work will be checked before continuing.",
                             uncertain=method != "GET") from None
        if binary:
            return bytes(data)
        try:
            answer = json.loads(data)
            if not isinstance(answer, dict):
                raise ValueError
            return answer
        except (ValueError, UnicodeError):
            raise AgentError("The managed service returned an incomplete result.", uncertain=method != "GET") from None

    def status(self) -> dict[str, Any]:
        return self.request("GET", "/v1/status")

    def task(self, identifier: str, *, wait: float | None = None) -> dict[str, Any]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", identifier):
            raise AgentError("The installation task identity is invalid.")
        path = "/v1/tasks/" + identifier
        if wait is None:
            return self.request("GET", path)

        if isinstance(wait, bool) or not isinstance(wait, (int, float)) or not 0 <= wait <= 30:
            raise AgentError("The installation task poll interval is invalid.")

        return self.request("GET", f"{path}?wait={int(wait)}", timeout=wait + 10)

    def install(self, identifier: str, manifest: dict[str, Any],
                accepted_origins: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
        body: dict[str, Any] = {"id": identifier, "kind": "install", "manifest": manifest}

        if accepted_origins:
            body["accepted_origins"] = sorted(set(accepted_origins))
        return self.request("POST", "/v1/tasks", body)

    def cancel(self, identifier: str) -> dict[str, Any]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", identifier):
            raise AgentError("The installation task identity is invalid.")
        return self.request("POST", "/v1/tasks/" + identifier + "/cancel", {})

    def survey(self, paths: list[str]) -> dict:
        """"""
        result = self.request("POST", "/v1/survey", {"paths": list(paths)}, timeout=150)
        if not isinstance(result, dict) or not isinstance(result.get("files"), list):
            raise AgentError("The instance did not answer with a readable survey.")
        return result

    def renderer_credential(self) -> str:
        result = self.request("POST", "/v1/renderer/credentials", {})
        token = result.get("comfy_api_token")
        if not isinstance(token, str) or not token:
            raise AgentError("The renderer has not prepared its private connection credential.")
        return token
