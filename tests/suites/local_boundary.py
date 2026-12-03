""""""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server.app import create_app

@pytest.mark.parametrize("base_url,headers", [
    ("http://untrusted.example", {}),
    ("http://127.0.0.1", {"Origin": "https://untrusted.example"}),
    ("http://127.0.0.1", {"Origin": "null"}),
    ("http://127.0.0.1", {"Origin": "http://127.0.0.1:9999"}),
    ("http://127.0.0.1", {"Sec-Fetch-Site": "cross-site"}),
])
def test_untrusted_requests_cannot_reach_configuration(base_url, headers):
    client = TestClient(create_app(), base_url=base_url)
    response = client.post("/api/readiness/configure", headers=headers,
                           json={"renderer_mode": "local"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"

def test_same_origin_and_health_identity_are_available(monkeypatch):
    monkeypatch.setenv("CASTDEN_INSTANCE_ID", "example-instance")
    client = TestClient(create_app(), base_url="http://127.0.0.1:8421")
    response = client.get("/api/health", headers={"Origin": "http://127.0.0.1:8421"})
    assert response.status_code == 200
    assert response.json()["product"] == "castden"
    assert response.json()["instance_id"] == "example-instance"

def test_forwarded_host_cannot_grant_trust():
    client = TestClient(create_app(), base_url="http://untrusted.example")
    assert client.get("/api/health", headers={"X-Forwarded-Host": "localhost"}).status_code == 403
