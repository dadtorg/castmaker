""""""
from __future__ import annotations

import json
import math
import re
import time
from typing import Any

import httpx

REST = "https://api.runpod.io/v2"
GRAPHQL = "https://api.runpod.io/graphql"
MAX_RESPONSE_BYTES = 4_000_000
MAX_REQUEST_BYTES = 64_000

CAPACITY_WORDS = ("no longer any instances", "no instances currently", "does not have the resources")

RECENT_LIMIT = 24
RECENT: list[dict[str, Any]] = []


def _remember(method: str, path: str, answer: str, began: float) -> None:
    RECENT.append({"method": method, "path": path, "answer": answer,
                   "ms": int((time.monotonic() - began) * 1000)})
    del RECENT[:-RECENT_LIMIT]


def says_no_capacity(text: str) -> bool:
    lowered = text.lower()
    return any(words in lowered for words in CAPACITY_WORDS)


class ProviderError(RuntimeError):
    def __init__(self, code: str, message: str, *, status: int | None = None,
                 retryable: bool = False, ambiguous: bool = False, said: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.retryable = retryable
        self.ambiguous = ambiguous
        self.said = said

    @property
    def capacity(self) -> bool:
        return says_no_capacity(str(self))

def _invalid() -> ProviderError:
    return ProviderError("invalid_request", "Check the requested RunPod resource settings.")

def _text(value: Any, *, maximum: int = 200) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
        raise _invalid()
    return value

def _identifier(value: Any) -> str:
    value = _text(value)
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise _invalid()
    return value

def _integer(value: Any, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise _invalid()
    return value

def _scrub_provider_text(value: str, *, secret: str = "") -> str:
    """"""
    if secret:
        value = value.replace(secret, "[redacted]")
    value = re.sub(r"(?i)(bearer\s+)\S+", r"\1[redacted]", value)
    value = re.sub(r"(?i)((?:api[_-]?key|token|password|secret)\s*[=:]\s*)\S+", r"\1[redacted]", value)
    return "".join(c for c in value if ord(c) >= 32 or c in "\n\t")

class RunPod:
    """"""

    def __init__(self, key: str, *, transport: httpx.BaseTransport | None = None,
                 timeout: float = 20.0) -> None:
        if not isinstance(key, str) or not key.strip() or len(key) > 4096 or any(not 33 <= ord(c) <= 126 for c in key.strip()):
            raise ProviderError("missing_key", "Enter a valid RunPod API key to continue.")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or not 0 < timeout <= 60:
            raise _invalid()
        self._key = key.strip()
        self._transport = transport
        self._timeout = float(timeout)

    def __repr__(self) -> str:
        return "RunPod(credential_set=True)"

    def _shape_error(self, mutation: bool) -> ProviderError:
        return ProviderError("invalid_response", "RunPod returned an incomplete response. Reconnect to reconcile saved resources.",
                             retryable=not mutation, ambiguous=mutation)

    def _error_detail(self, response: httpx.Response) -> str:
        """"""
        try:
            raw = bytearray()
            for chunk in response.iter_bytes():
                if len(raw) + len(chunk) > MAX_RESPONSE_BYTES:
                    return ""
                raw.extend(chunk)
            parsed = json.loads(raw) if raw else None
        except Exception:
            return ""
        if not isinstance(parsed, dict):
            return ""
        text = parsed.get("error")
        if text is None:
            text = parsed.get("message")
        if text is None:
            text = parsed.get("detail")
        if isinstance(text, list):
            text = "; ".join(str(item) for item in text if isinstance(item, (str, int, float)))
        if not isinstance(text, str) or not text.strip():
            return ""
        return _scrub_provider_text(text.strip(), secret=self._key)[:300]

    def _request(self, method: str, path: str, **options: Any) -> Any:
        began = time.monotonic()
        where = "/graphql" if options.get("graphql") else path
        try:
            answer = self._ask(method, path, **options)
        except ProviderError as error:
            _remember(method, where, " ".join(str(part) for part in (error.status, error.code) if part), began)
            raise
        _remember(method, where, "ok", began)
        return answer

    def _ask(self, method: str, path: str, *, body: Any = None,
             params: dict[str, Any] | None = None, mutation: bool = False,
             graphql: bool = False, empty: bool = False) -> Any:
        url = GRAPHQL if graphql else REST + path
        try:
            encoded = None if body is None else json.dumps(body, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError):
            raise _invalid() from None
        if encoded is not None and len(encoded) > MAX_REQUEST_BYTES:
            raise _invalid()
        headers = {"Authorization": f"Bearer {self._key}", "User-Agent": "Castden/0.1", "Accept": "application/json"}
        if encoded is not None:
            headers["Content-Type"] = "application/json"
        deadline = time.monotonic() + self._timeout
        try:
            with httpx.Client(transport=self._transport, timeout=self._timeout, follow_redirects=False, trust_env=False) as client:
                with client.stream(method, url, headers=headers, content=encoded, params=params) as response:
                    status = response.status_code
                    if not 200 <= status < 300:
                        detail = self._error_detail(response)
                        uncertain = (mutation and (status >= 500 or status == 408 or 300 <= status < 400)
                                     and not says_no_capacity(detail))
                        code = {401: "unauthorized", 403: "forbidden", 404: "not_found", 409: "conflict", 429: "rate_limited"}.get(status, "provider_refused")
                        message = {401: "RunPod did not accept this API key.",
                                   403: "This RunPod key does not have access to that operation.",
                                   404: "This RunPod resource is no longer available.",
                                   409: "RunPod cannot apply that action in the resource's current state.",
                                   429: "RunPod is limiting requests. Wait briefly, then reconnect."}.get(status,
                                   f"RunPod could not complete the request (HTTP {status}). Reconnect to check its outcome.")
                        if detail:
                            message += " RunPod said: " + detail
                        raise ProviderError(code, message, status=status, retryable=(not mutation and (status >= 500 or status in {408, 429})), ambiguous=uncertain, said=detail)
                    if empty and status == 204:
                        return None
                    chunks = bytearray()
                    for chunk in response.iter_bytes():
                        if len(chunks) + len(chunk) > MAX_RESPONSE_BYTES or time.monotonic() > deadline:
                            raise self._shape_error(mutation)
                        chunks.extend(chunk)
        except ProviderError:
            raise
        except (httpx.HTTPError, OSError, TimeoutError):
            raise ProviderError("connection_lost", "RunPod did not return a complete response. Reconnect to check the saved operation before trying again.",
                                retryable=not mutation, ambiguous=mutation) from None
        if empty and not chunks:
            return None
        try:
            return json.loads(chunks, parse_constant=lambda _value: (_ for _ in ()).throw(ValueError()))
        except (ValueError, UnicodeError):
            raise self._shape_error(mutation) from None

    def _rows(self, path: str, field: str, *, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        answer = self._request("GET", path, params=params)
        if not isinstance(answer, dict) or not isinstance(answer.get(field), list):
            raise self._shape_error(False)
        rows = answer[field]
        if len(rows) > 10_000 or any(not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"] for row in rows):
            raise self._shape_error(False)
        return rows

    def _resource(self, method: str, path: str, *, body: Any = None, mutation: bool = False) -> dict[str, Any]:
        answer = self._request(method, path, body=body, mutation=mutation)
        if mutation:
            row = answer[0] if isinstance(answer, list) and answer else answer
            text = row.get("error") if isinstance(row, dict) else None
            if isinstance(text, str) and text.strip():
                said = _scrub_provider_text(text.strip(), secret=self._key)[:300]
                raise ProviderError("provider_refused", "RunPod could not complete the request. RunPod said: " + said,
                                    ambiguous=not says_no_capacity(said), said=said)
        if not isinstance(answer, dict) or not isinstance(answer.get("id"), str) or not answer["id"]:
            raise self._shape_error(mutation)
        if method == "GET" and answer["id"] != path.rsplit("/", 1)[-1]:
            raise self._shape_error(False)
        if mutation and body and "name" in body and answer.get("name") != body["name"]:
            raise self._shape_error(True)
        return answer

    def account(self) -> dict[str, Any]:
        answer = self._request("POST", "", body={"query": "query { myself { id clientBalance } }"}, graphql=True)
        try:
            account = answer["data"]["myself"]
            balance = account["clientBalance"]
            if answer.get("errors") or not isinstance(account["id"], str) or not account["id"]:
                raise ValueError
            if type(balance) not in {float, int} or not math.isfinite(balance):
                raise ValueError
            return {"id": account["id"], "balance": float(balance)}
        except (TypeError, KeyError, ValueError):
            raise self._shape_error(False) from None

    def balance(self) -> float:
        return self.account()["balance"]

    def gpus(self) -> list[dict[str, Any]]:
        return self._rows("/catalog/gpus", "gpus", params={"include": "AVAILABILITY", "product": "POD", "cloud": "SECURE", "count": 1})

    def datacenters(self) -> list[dict[str, Any]]:
        return self._rows("/catalog/datacenters", "dataCenters", params={"include": "GPU_AVAILABILITY,CPU_AVAILABILITY", "networkVolumeTypes": "STANDARD"})

    def cpus(self) -> list[dict[str, Any]]:
        return self._rows("/catalog/cpus", "cpus")

    def availability(self, data_center_id: str, gpu_id: str | None = None) -> list[dict[str, Any]]:
        center = _identifier(data_center_id)
        if gpu_id is not None:
            _text(gpu_id)
        catalog = {row["id"]: row for row in self.gpus()}
        centers = self.datacenters()
        selected = next((row for row in centers if row["id"] == center), None)
        if selected is None:
            return []
        stock_rows = selected.get("gpuAvailability", [])
        if not isinstance(stock_rows, list) or any(not isinstance(item, dict) for item in stock_rows):
            raise self._shape_error(False)
        found = []
        for item in stock_rows:
            if gpu_id is not None and item.get("id") != gpu_id:
                continue
            if not isinstance(item.get("id"), str):
                raise self._shape_error(False)
            gpu = catalog.get(item["id"])
            stock = item.get("availability")
            if gpu is None or stock not in {"HIGH", "MEDIUM", "LOW", "NONE"}:
                raise self._shape_error(False)
            found.append({"id": gpu["id"], "dataCenterId": center, "availability": stock,
                          "price": gpu.get("price"), "memory": gpu.get("memory"),
                          "manufacturer": gpu.get("manufacturer")})
        return found

    def cpu_availability(self, data_center_id: str) -> list[dict[str, Any]]:
        center = _identifier(data_center_id)
        catalog = {row["id"]: row for row in self.cpus()}
        selected = next((row for row in self.datacenters() if row["id"] == center), None)
        if selected is None:
            return []
        stock_rows = selected.get("cpuAvailability", [])
        if not isinstance(stock_rows, list) or any(not isinstance(item, dict) for item in stock_rows):
            raise self._shape_error(False)
        found = []
        for item in stock_rows:
            if not isinstance(item.get("id"), str):
                raise self._shape_error(False)
            cpu = catalog.get(item["id"])
            if cpu is None or item.get("availability") not in {"HIGH", "MEDIUM", "LOW", "NONE"}:
                raise self._shape_error(False)
            found.append({**cpu, "dataCenterId": center, "availability": item["availability"]})
        return found

    def volumes(self) -> list[dict[str, Any]]:
        return self._rows("/network-volumes", "networkVolumes")

    def volume(self, volume_id: str) -> dict[str, Any]:
        return self._resource("GET", f"/network-volumes/{_identifier(volume_id)}")

    def create_volume(self, *, name: str, size_gb: int, datacenter: str) -> dict[str, Any]:
        body = {"name": _text(name), "size": _integer(size_gb, 10, 4096), "dataCenter": _identifier(datacenter), "type": "STANDARD"}
        return self._resource("POST", "/network-volumes", body=body, mutation=True)

    def grow_volume(self, volume_id: str, size_gb: int) -> dict[str, Any]:
        """"""
        return self._resource("PATCH", f"/network-volumes/{_identifier(volume_id)}",
                              body={"size": _integer(size_gb, 10, 4096)}, mutation=True)

    def pods(self) -> list[dict[str, Any]]:
        return self._rows("/pods", "pods")

    def pod(self, pod_id: str) -> dict[str, Any]:
        return self._resource("GET", f"/pods/{_identifier(pod_id)}")

    def create_pod(self, body: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict) or set(body) - {"name", "image", "templateId", "cloud", "gpu", "cpu", "disk", "mounts", "ports", "env", "args", "registry", "dataCenterIds", "globalNetworking", "startSsh", "startJupyter"}:
            raise _invalid()
        _text(body.get("name"))
        if not body.get("image") and not body.get("templateId"):
            raise _invalid()
        if body.get("image"):
            _text(body["image"], maximum=1000)
        if body.get("templateId"):
            _identifier(body["templateId"])
        if ("gpu" in body) == ("cpu" in body):
            raise _invalid()
        if body.get("cloud", "SECURE") not in {"SECURE", "COMMUNITY"}:
            raise _invalid()
        if "gpu" in body:
            gpu = body["gpu"]
            if not isinstance(gpu, dict) or set(gpu) - {"id", "count", "allowedCudaVersions", "minCudaVersion", "minRamPerGpu", "minVcpuCountPerGpu"}:
                raise _invalid()
            _text(gpu.get("id"))
            _integer(gpu.get("count", 1), 1, 32)
        else:
            cpu = body["cpu"]
            if not isinstance(cpu, dict) or set(cpu) != {"id", "vcpuCount"}:
                raise _invalid()
            _text(cpu["id"])
            count = _integer(cpu["vcpuCount"], 2, 1024)
            if count & (count - 1):
                raise _invalid()
        if "dataCenterIds" in body and (not isinstance(body["dataCenterIds"], list) or not body["dataCenterIds"]):
            raise _invalid()
        for center in body.get("dataCenterIds", []):
            _identifier(center)
        if "disk" in body:
            _integer(body["disk"], 1, 10000)
        for field in ("startSsh", "startJupyter", "globalNetworking"):
            if field in body and type(body[field]) is not bool:
                raise _invalid()
        if "env" in body and (not isinstance(body["env"], dict) or any(not isinstance(k, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", k) or not isinstance(v, str) for k, v in body["env"].items())):
            raise _invalid()
        if "ports" in body:
            if not isinstance(body["ports"], list) or any(not isinstance(port, str) or not re.fullmatch(r"\d{1,5}/(?:http|tcp)", port) or not 1 <= int(port.split("/")[0]) <= 65535 for port in body["ports"]):
                raise _invalid()
        if "mounts" in body:
            mounts = body["mounts"]
            if not isinstance(mounts, dict) or len(mounts) != 1 or set(mounts) - {"network", "persistent"}:
                raise _invalid()
            if "network" in mounts:
                network = mounts["network"]
                if not isinstance(network, list) or len(network) != 1 or not isinstance(network[0], dict) or set(network[0]) != {"volumeId", "path"}:
                    raise _invalid()
                _identifier(network[0]["volumeId"])
                mount_path = network[0]["path"]
            else:
                persistent = mounts["persistent"]
                if "cpu" in body or not isinstance(persistent, dict) or set(persistent) != {"size", "path"}:
                    raise _invalid()
                _integer(persistent["size"], 10, 10000)
                mount_path = persistent["path"]
            if not isinstance(mount_path, str) or not mount_path.startswith("/") or ".." in mount_path.split("/"):
                raise _invalid()
        return self._resource("POST", "/pods", body=body, mutation=True)

    def stop_pod(self, pod_id: str) -> dict[str, Any]:
        return self._resource("POST", f"/pods/{_identifier(pod_id)}/action", body={"action": "stop"}, mutation=True)

    def terminate_pod(self, pod_id: str) -> None:
        self._request("DELETE", f"/pods/{_identifier(pod_id)}", mutation=True, empty=True)


SETTLED_SECONDS = 300
_ABSENT: set[str] = set()


def look(provider: Any, pod_id: str, *, settled: bool) -> dict[str, Any] | None:
    """"""
    if pod_id in _ABSENT:
        return None
    try:
        return provider.pod(pod_id)
    except ProviderError as error:
        if error.status != 404:
            raise
        if settled:
            _ABSENT.add(pod_id)
        return None


def settled(intent: dict[str, Any], now: float | None = None) -> bool:
    """"""
    bound = intent.get("updated_at")
    if not isinstance(bound, (int, float)) or isinstance(bound, bool):
        return False
    return (time.time() if now is None else now) - bound >= SETTLED_SECONDS
