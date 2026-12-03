""""""
from __future__ import annotations

import json
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import jsonschema
import pytest

from farm.runpod import client, jobs, fleet

CONTRACT = json.loads(
    (Path(__file__).resolve().parent.parent / "contracts"
     / "runpod_v2_requests.json").read_text(encoding="utf-8"))

GPUS = {"gpus": [{"id": "NVIDIA L4", "displayName": "L4", "memory": 24,
                  "availability": "HIGH",
                  "price": {"secure": 0.49, "community": 0.0}}]}
CPUS = {"cpus": [{"id": "cpu3c", "name": "Compute-Optimized",
                  "price": {"securePerVcpu": 0.03}, "availability": "HIGH"}]}
CENTRES = {"dataCenters": [{"id": "EU-RO-1", "name": "EU-RO-1",
                            "gpuAvailability": [{"id": "NVIDIA L4",
                                                 "availability": "HIGH"}]}]}

def _template(path: str) -> str | None:
    for one in CONTRACT["paths"]:
        if re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", one), path):
            return one
    return None

def _schema(template: str, verb: str) -> dict | None:
    op = CONTRACT["paths"][template].get(verb)
    if not op:
        return None
    return (op.get("requestBody", {}).get("content", {})
            .get("application/json", {}).get("schema"))

def _validate(body: object, schema: dict) -> None:
    """"""
    whole = dict(schema)
    whole["components"] = CONTRACT["components"]
    jsonschema.Draft202012Validator(whole).validate(body)

class Refused(Exception):
    """"""

@pytest.fixture
def runpod(monkeypatch, tmp_path):
    """"""
    private = tmp_path / "runpod"
    subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C", "castden",
                    "-f", str(private)], capture_output=True, check=True)
    public = private.with_name("runpod.pub").read_text(encoding="utf-8").strip()

    state = {"keys": [public], "volumes": [], "pods": [], "refused": []}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # noqa: ANN002, ANN003
            pass

        def _send(self, code, body):
            raw = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        @property
        def _at(self):
            return self.path.split("?")[0]

        def do_GET(self):  # noqa: N802
            answer = {
                "/v2/catalog/gpus": GPUS,
                "/v2/catalog/cpus": CPUS,
                "/v2/catalog/datacenters": CENTRES,
                "/v2/account/ssh-keys": {"keys": state["keys"]},
                "/v2/network-volumes": {"networkVolumes": state["volumes"]},
                "/v2/pods": {"pods": state["pods"]},
            }.get(self._at)
            if answer is not None:
                return self._send(200, answer)
            if self._at.startswith("/v2/pods/"):
                return self._send(200, state["pods"][-1] if state["pods"] else {})
            return self._send(404, {"error": "no such path: " + self._at})

        def _body(self, verb):
            length = int(self.headers.get("content-length") or 0)
            raw = self.rfile.read(length) if length else b""
            body = json.loads(raw) if raw else {}
            template = _template(self._at)
            if template is None:
                state["refused"].append((self._at, body, "no such path"))
                self._send(404, {"error": "no such path"})
                return None
            schema = _schema(template, verb)
            if schema is not None:
                try:
                    _validate(body, schema)
                except jsonschema.ValidationError as exc:
                    where = "/".join(str(one) for one in exc.absolute_path)
                    state["refused"].append(
                        (f"{verb.upper()} {template}", body,
                         f"{where or '(root)'}: {exc.message}"))
                    self._send(422, {"error": exc.message})
                    return None
            return body

        def do_POST(self):  # noqa: N802
            if self._at == "/graphql":
                length = int(self.headers.get("content-length") or 0)
                self.rfile.read(length)
                return self._send(
                    200, {"data": {"myself": {"clientBalance": 20.0}}})
            body = self._body("post")
            if body is None:
                return
            if self._at == "/v2/network-volumes":
                state["volumes"].append({
                    "id": "vol_1", "name": body["name"], "size": body["size"],
                    "dataCenter": body["dataCenter"]})
                return self._send(200, state["volumes"][-1])
            if self._at == "/v2/pods":
                state["pods"].append({
                    "id": "pod_1", "name": body.get("name", ""),
                    "desiredStatus": "RUNNING", "costPerHr": 0.06,
                    "networkVolumeId": "vol_1", "machine": {}})
                return self._send(200, state["pods"][-1])
            return self._send(200, {})

        def do_PUT(self):  # noqa: N802
            body = self._body("put")
            if body is None:
                return
            state["keys"] = list(body.get("keys", []))
            return self._send(200, {"keys": state["keys"]})

        def do_DELETE(self):  # noqa: N802
            return self._send(200, {})

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    monkeypatch.setattr(client, "REST", f"http://127.0.0.1:{port}/v2")
    monkeypatch.setattr(client, "GRAPHQL", f"http://127.0.0.1:{port}/graphql")
    state["private"] = str(private)
    yield state
    server.shutdown()
    server.server_close()

class _Say:
    """"""

    def __init__(self) -> None:
        self.steps: list[str] = []

    def say(self, line: str) -> None:
        self.steps.append(line)

    def finished_step(self) -> None:
        pass

    def note(self, *a, **k) -> None:  # noqa: ANN002, ANN003
        pass

class TestTheDoubleIsStrictEnoughToBeWorthHaving:
    """"""

    def test_an_empty_datacentre_is_refused(self) -> None:
        schema = _schema("/v2/network-volumes", "post")
        assert schema is not None
        with pytest.raises(jsonschema.ValidationError):
            _validate({"name": "castden", "size": 50, "dataCenter": ""}, schema)
        _validate({"name": "castden", "size": 50, "dataCenter": "EU-RO-1"},
                  schema)

class TestTheRentedBodyIsOneTheLiveApiAccepted:
    """"""

    def test_no_startSsh(self) -> None:
        """"""
        from farm.state import image

        body = image.create_body(
            name="castden-render-x", gpu_type="NVIDIA L4", volume_id="v",
            datacenter="EU-RO-1",
            renderer_password="p")
        assert "startSsh" not in body, (
            "startSsh is back, and the live API answers 400 to it")

    def test_the_template_and_the_image_are_both_named(self) -> None:
        """"""
        from farm.state import image

        body = image.create_body(
            name="castden-render-x", gpu_type="NVIDIA L4", volume_id="v",
            datacenter="EU-RO-1",
            renderer_password="p")
        assert body.get("templateId"), "no templateId -- the rental earns nothing"
        assert body.get("imageName"), "no imageName -- the build is not pinned"

    def test_that_pair_goes_to_the_api_version_that_accepts_it(self) -> None:
        """"""
        from farm.runpod import client

        assert client.CREATE.endswith("/v1"), client.CREATE
        assert client.REST.endswith("/v2"), client.REST
        assert hasattr(client.Rented, "create_pod_from_template")

    def test_renting_calls_the_one_that_takes_a_template(self) -> None:
        """"""
        import inspect

        from farm.state import work

        source = inspect.getsource(work.rent_pod)
        assert "create_pod_from_template" in source, (
            "rent_pod builds a template body and posts it to the version that "
            "refuses one")

class TestTheCallerHoldsTheAgentsBearer:
    """"""

    def _body(self, **over):
        from farm.state import image

        return image.create_body(
            name="castden-render-x", gpu_type="NVIDIA L4", volume_id="v",
            datacenter="EU-RO-1",
            renderer_password="pw", **over)

    def test_the_token_is_named_at_creation(self):
        body = self._body(agent_token="chosen-by-us")
        assert body["env"]["CASTDEN_AGENT_TOKEN"] == "chosen-by-us"

    def test_comfyui_login_is_left_alone(self):
        """"""
        body = self._body(agent_token="chosen-by-us")
        assert body["env"]["COMFYUI_LOGIN_PASSWORD"] == "pw"

    def test_naming_none_still_names_something(self):
        """"""
        body = self._body()
        assert body["env"]["CASTDEN_AGENT_TOKEN"] == "pw"
