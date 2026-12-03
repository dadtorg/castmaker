""""""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any

from farm.state import image, names

class FakeRefused(Exception):
    """"""

@dataclass
class FakeProvider:
    """"""

    volumes_: list[dict[str, Any]] = field(default_factory=list)
    machines_: list[dict[str, Any]] = field(default_factory=list)
    balance_: float = 25.0

    no_mount: bool = False
    boot_delay: int = 0
    create_times_out: bool = False
    unreachable_after: int | None = None
    refuses_with: int = 0
    reads_one_surface: str = ""      
    wrong_image: str = ""

    creates: int = 0
    terminates: int = 0
    calls: list[str] = field(default_factory=list)

    _ids: Any = field(default_factory=lambda: itertools.count(1))
    _asked: int = 0

    def _tick(self, what: str) -> None:
        self.calls.append(what)
        self._asked += 1
        if (self.unreachable_after is not None
                and self._asked > self.unreachable_after):
            raise FakeRefused(
                "RunPod could not be reached: the network is down. That is "
                "this machine's network rather than the key.")
        if self.refuses_with == 401:
            raise FakeRefused(
                "RunPod would not accept the key on that request. That is "
                "usually a key that was revoked or copied short -- try once "
                "more before replacing it.")
        if self.refuses_with == 403:
            raise FakeRefused(
                "RunPod accepted the key but refused the operation. That is a "
                "restricted key: it can read, and this needs one that can also "
                "create and stop machines.")
        if self.refuses_with == 429:
            raise FakeRefused(
                "RunPod is rate-limiting this account. Wait, then try again.")

    def volumes(self) -> list[dict[str, Any]]:
        self._tick("volumes")
        if self.reads_one_surface == "pods":
            raise FakeRefused(
                "RunPod accepted the key but refused the operation. That is a "
                "restricted key.")
        return [dict(one) for one in self.volumes_]

    def machines(self) -> list[dict[str, Any]]:
        self._tick("machines")
        if self.reads_one_surface == "volumes":
            raise FakeRefused(
                "RunPod accepted the key but refused the operation. That is a "
                "restricted key.")
        return [dict(one) for one in self.machines_]

    def balance(self) -> float:
        self._tick("balance")
        return self.balance_

    def create_pod(self, body: dict[str, Any]) -> dict[str, Any]:
        """"""
        self.calls.append("create_pod")
        self.creates += 1
        if self.create_times_out:

            self.machines_.append(self._made(body))
            raise FakeRefused("RunPod did not answer in time")
        made = self._made(body)
        self.machines_.append(made)

        return {"id": made["id"], "name": made["name"],
                "desiredStatus": made["desiredStatus"]}

    def _made(self, body: dict[str, Any]) -> dict[str, Any]:
        pod_id = f"fake{next(self._ids):04d}"
        held: dict[str, Any] = {
            "id": pod_id,
            "name": str(body.get("name") or ""),
            "desiredStatus": "RUNNING",
            "costPerHr": 0.69,
            "gpuTypeId": (body.get("gpuTypeIds") or ["NVIDIA L4"])[0],
            "imageName": self.wrong_image or body.get("imageName")
            or image.pinned(),
            "templateId": body.get("templateId") or "",
            "containerDiskInGb": body.get("containerDiskInGb") or 0,
        }
        if not self.no_mount:
            held["mounts"] = {"network": [
                {"volumeId": body.get("networkVolumeId") or "", "path": "/workspace"}]}
        if self.boot_delay:
            held["runtime"] = None
        return held

    def pod(self, pod_id: str) -> dict[str, Any]:
        self._tick("pod")
        for one in self.machines_:
            if one.get("id") == pod_id:
                return dict(one)
        raise FakeRefused(f"no pod {pod_id}")

    def terminate_pod(self, pod_id: str) -> None:
        self.calls.append("terminate_pod")
        self.terminates += 1
        self.machines_ = [one for one in self.machines_
                          if one.get("id") != pod_id]

    def delete_volume(self, volume_id: str) -> None:
        self.calls.append("delete_volume")
        self.volumes_ = [one for one in self.volumes_
                         if one.get("id") != volume_id]

    def create_volume(self, *, name: str, size_gb: int,
                      datacenter: str) -> dict[str, Any]:
        self.calls.append("create_volume")
        made = {"id": f"vol{next(self._ids):04d}", "name": name,
                "size": size_gb, "dataCenterId": datacenter}
        self.volumes_.append(made)
        return made

def healthy(host: str = "testbox") -> FakeProvider:
    """"""
    return FakeProvider(
        volumes_=[{"id": "vol0001", "name": names.VOLUME, "size": 50,
                   "dataCenterId": "EU-RO-1"}],
    )

def with_machine(host: str = "testbox", **knobs: Any) -> FakeProvider:
    """"""
    account = healthy(host)
    for key, value in knobs.items():
        setattr(account, key, value)
    account.machines_.append({
        "id": "fake0001",
        "name": names.pod_name("render", host),
        "desiredStatus": "RUNNING",
        "costPerHr": 0.69,
        "gpuTypeId": "NVIDIA L4",
        "imageName": account.wrong_image or image.pinned(),
        "templateId": image.TEMPLATE_ID,
        "containerDiskInGb": image.CONTAINER_DISK_GB,
        **({} if account.no_mount else
           {"mounts": {"network": [{"volumeId": "vol0001"}]}}),
    })
    return account

def elsewhere(host: str = "testbox", other: str = "thinkpad") -> FakeProvider:
    """"""
    account = healthy(host)
    account.machines_.append({
        "id": "fake0002",
        "name": names.pod_name("render", other),
        "desiredStatus": "RUNNING",
        "costPerHr": 1.29,
        "imageName": image.pinned(),
    })
    return account

def stranger(host: str = "testbox") -> FakeProvider:
    """"""
    account = healthy(host)
    account.machines_.append({
        "id": "fake0003", "name": "someone-elses-training-run",
        "desiredStatus": "RUNNING", "costPerHr": 3.49,
    })
    return account
