""""""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from server import trace

REST = "https://api.runpod.io/v2"

CREATE = "https://rest.runpod.io/v1"
GRAPHQL = "https://api.runpod.io/graphql"
USER_AGENT = "CastDen"

TIMEOUT = 20.0

class RentedError(RuntimeError):
    """"""

@dataclass(frozen=True)
class Gpu:
    """"""

    id: str
    name: str
    memory_gb: int
    secure_price: float
    community_price: float
    availability: str

    @property
    def cheapest(self) -> float:
        """"""
        offered = [p for p in (self.secure_price, self.community_price) if p > 0]
        return min(offered) if offered else 0.0

RECENT_LIMIT = 24
RECENT: list[dict[str, Any]] = []

def _remember(method: str, url: str, answer: str, began: float) -> None:
    path = urllib.parse.urlsplit(url).path or url
    RECENT.append({
        "method": method,

        "path": path,
        "answer": answer,
        "ms": int((time.monotonic() - began) * 1000),
    })
    del RECENT[:-RECENT_LIMIT]

    trace.write("runpod.call", method=method, path=path, answer=answer,
                ms=int((time.monotonic() - began) * 1000))

_SAME_THING = (
    ("status", "desiredStatus"),
    ("cost", "costPerHr"),
    ("image", "imageName"),
    ("disk", "containerDiskInGb"),
    ("template", "templateId"),
)

def _one_vocabulary(row: dict[str, Any]) -> dict[str, Any]:
    """"""
    held = dict(row)
    for said, wanted in _SAME_THING:
        if held.get(wanted) in (None, "") and held.get(said) not in (None, ""):
            held[wanted] = held[said]
        elif held.get(said) in (None, "") and held.get(wanted) not in (None, ""):
            held[said] = held[wanted]
    gpu = held.get("gpu")
    if isinstance(gpu, dict) and not held.get("gpuTypeIds"):
        named = str(gpu.get("id") or "")
        if named:
            held["gpuTypeIds"] = [named]
            held.setdefault("gpuTypeId", named)
    if not held.get("networkVolumeId"):
        for mount in (held.get("mounts") or {}).get("network") or []:
            if isinstance(mount, dict) and mount.get("volumeId"):
                held["networkVolumeId"] = str(mount["volumeId"])
                break
    return held

class Rented:
    """"""

    def __init__(self, key: str, *, timeout: float = TIMEOUT) -> None:

        if not key.strip():
            raise RentedError(
                "No RunPod API key. Nothing can be asked of the provider "
                "without one -- create one at "
                "https://console.runpod.io/user/credentials?tab=api-key"
            )
        self._key = key.strip()
        self._timeout = timeout

    def _call(self, url: str, *, body: Any = None, method: str = "") -> Any:
        payload = None if body is None else json.dumps(body).encode()
        began = time.monotonic()
        verb = method or ("POST" if payload else "GET")
        request = urllib.request.Request(
            url, data=payload, method=method or ("POST" if payload else "GET"))
        request.add_header("User-Agent", USER_AGENT)
        request.add_header("Authorization", f"Bearer {self._key}")
        if payload is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as answer:
                raw = answer.read()
                _remember(verb, url, f"{answer.status} ok", began)
        except urllib.error.HTTPError as exc:
            _remember(verb, url, f"{exc.code} refused", began)
            raise RentedError(self._refusal(exc)) from None
        except urllib.error.URLError as exc:
            _remember(verb, url, "unreachable", began)
            raise RentedError(
                f"RunPod could not be reached: {exc.reason}. That is this "
                f"machine's network rather than the key."
            ) from None
        except (TimeoutError, OSError) as exc:
            _remember(verb, url, "no answer in time", began)
            raise RentedError(f"RunPod did not answer in time: {exc}") from None
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise RentedError(
                "RunPod answered with something that is not JSON. That is "
                "usually a proxy or a captive network rather than the API."
            ) from None

    def _refusal(self, exc: urllib.error.HTTPError) -> str:
        """"""
        detail = ""
        try:
            body = exc.read().decode("utf-8", "replace")[:300]
            parsed = json.loads(body)
            if isinstance(parsed, dict):

                detail = str(parsed.get("detail") or parsed.get("error")
                             or parsed.get("message") or "")

                for key in ("errors", "problems"):
                    held = parsed.get(key)
                    if isinstance(held, list) and held:
                        said = "; ".join(str(one) for one in held)
                        detail = f"{detail} {said}".strip() if detail else said
                        break
        except Exception:  # noqa: BLE001 -- best effort, never the verdict
            detail = ""
        if exc.code == 401:

            return ("RunPod would not accept the key on that request"
                    + (f": {detail}. " if detail else ". ")
                    + "That is usually a key that was revoked or copied "
                    "short, and it is occasionally RunPod itself -- try once "
                    "more before replacing it.")
        if exc.code == 403:
            return ("RunPod accepted the key but refused the operation. That "
                    "is a restricted key: it can read, and this needs one that "
                    "can also create and stop machines.")
        if exc.code == 429:
            return "RunPod is rate-limiting this account. Wait, then try again."
        if 500 <= exc.code:
            return f"RunPod itself answered HTTP {exc.code}. Nothing here is wrong."
        return (f"RunPod refused the request (HTTP {exc.code})"
                + (f": {detail}" if detail else "."))

    def balance(self) -> float:
        """"""
        answer = self._call(GRAPHQL, body={"query": "query { myself { clientBalance } }"})
        if isinstance(answer, dict) and answer.get("errors"):
            first = answer["errors"][0] if answer["errors"] else {}
            raise RentedError(
                "RunPod refused the balance query: "
                + str(first.get("message") or "no reason given")
            )
        try:
            value = answer["data"]["myself"]["clientBalance"]
        except (TypeError, KeyError):
            raise RentedError(
                "RunPod answered the balance query without a balance in it."
            ) from None
        if value is None:
            raise RentedError("RunPod reported no balance for this account.")
        return float(value)

    def gpus(self) -> list[Gpu]:
        """"""
        answer = self._call(f"{REST}/catalog/gpus")
        items = answer.get("items", []) if isinstance(answer, dict) else []
        found: list[Gpu] = []
        for row in items:
            price = row.get("price") or {}
            found.append(Gpu(
                id=str(row.get("id") or ""),
                name=str(row.get("name") or row.get("id") or ""),
                memory_gb=int(row.get("memory") or 0),
                secure_price=float(price.get("secure") or 0.0),
                community_price=float(price.get("community") or 0.0),
                availability=str(row.get("availability") or "UNKNOWN"),
            ))
        return found

    def pods(self) -> list[dict[str, Any]]:
        """"""
        answer = self._call(f"{REST}/pods")
        rows: list[dict[str, Any]] = []
        if isinstance(answer, list):
            rows = [one for one in answer if isinstance(one, dict)]
        elif isinstance(answer, dict):
            for key in ("pods", "items", "data"):
                held = answer.get(key)
                if isinstance(held, list):
                    rows = [one for one in held if isinstance(one, dict)]
                    break
        return [_one_vocabulary(one) for one in rows]

    def pod(self, pod_id: str) -> dict[str, Any]:
        """"""
        answer = self._call(f"{REST}/pods/{pod_id}")
        return answer if isinstance(answer, dict) else {}

    def create_pod(self, request: dict[str, Any]) -> dict[str, Any]:
        """"""
        answer = self._call(f"{REST}/pods", body=request)
        return answer if isinstance(answer, dict) else {}

    def create_pod_from_template(self, request: dict[str, Any]) -> dict[str, Any]:
        """"""
        answer = self._call(f"{CREATE}/pods", body=request)
        return answer if isinstance(answer, dict) else {}

    def start_pod(self, pod_id: str) -> dict[str, Any]:
        """"""
        return self._action(pod_id, "start")

    def stop_pod(self, pod_id: str) -> dict[str, Any]:
        """"""
        return self._action(pod_id, "stop")

    def terminate_pod(self, pod_id: str) -> dict[str, Any]:
        """"""
        return self._action(pod_id, "terminate")

    def _action(self, pod_id: str, verb: str) -> dict[str, Any]:
        answer = self._call(f"{REST}/pods/{pod_id}/action", body={"action": verb})
        return answer if isinstance(answer, dict) else {}
