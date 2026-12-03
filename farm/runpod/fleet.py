""""""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Callable, Mapping

from farm.runpod import fetch

from farm.runpod import client as _client
from farm.runpod.client import Rented, RentedError

from farm.state.destroy import end_pod

KIND = "provision"

NAME = "castden"

def pod_name(settings: Mapping[str, str]) -> str:
    """"""
    import socket

    named = str(settings.get("SETUP_CONFIG_HOST") or "").strip()
    host = named or socket.gethostname()
    kept = "".join(one if one.isalnum() else "-" for one in host.lower())
    kept = "-".join(part for part in kept.split("-") if part)[:30]
    return f"{NAME}-{kept}" if kept else NAME

def ours(name: str) -> bool:
    """"""
    return name == NAME or name.startswith(f"{NAME}-")

IMAGE = "ls250824/run-comfyui-image:20072026"

MOUNT = "/workspace"

WORK = f"{MOUNT}/castden"
COMFY = f"{MOUNT}/ComfyUI"
MODELS = f"{COMFY}/models"
PASSWORD_FILE = f"{COMFY}/login/PASSWORD"
RENDERER_LOG = f"{WORK}/renderer.log"

COMFY_PORT = 8188

CONTAINER_DISK_GB = 20

STOCK_FLAVOURS = ("cpu3c", "cpu5c", "cpu3g", "cpu5g", "cpu3m", "cpu5m")
STOCK_VCPU = 2

VOLUME_GB = 50

VOLUME_TYPE = "STANDARD"

MEMORY_FLOOR_GB = 24

CEILING = 1.50

CLOUD = "SECURE"

SERVING_BUDGET_SECONDS = 600.0
SERVING_POLL_SECONDS = 10.0
ENDING_BUDGET_SECONDS = 180.0
ENDING_POLL_SECONDS = 5.0

ABANDON_BUDGET_SECONDS = 30.0

IDLE_MINUTES = 20.0
IDLE_POLL_SECONDS = 30.0

NEVER_USED_MINUTES = 45.0

UNREACHABLE_SECONDS = 1500.0

KEY_PAGE = "https://console.runpod.io/user/credentials?tab=api-key"
VOLUME_PAGE = "https://console.runpod.io/user/storage"

RUNNING = "RUNNING"
EXITED = "EXITED"
TERMINATED = "TERMINATED"

SAID_SERVING = "castden-serving"

class ProvisionError(RuntimeError):
    """"""

class RendererRefused(ProvisionError):
    """"""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status

@dataclass(frozen=True)
class Candidate:
    """"""

    datacenter: str
    gpu: str
    label: str
    memory_gb: int
    hourly: float
    cloud: str
    availability: str

    is_cpu: bool = False

@dataclass(frozen=True)
class Plan:
    """"""

    candidates: tuple[Candidate, ...] = ()
    volume_id: str = ""
    volume_gb: int = 0
    datacenter: str = ""
    files: tuple[str, ...] = ()
    bytes_to_move: int = 0
    later: tuple[str, ...] = ()
    unknown: tuple[str, ...] = ()
    licences: tuple[str, ...] = ()
    refusal: str = ""

    @property
    def ready(self) -> bool:
        return not self.refusal

    @property
    def hourly_low(self) -> float:
        return self.candidates[0].hourly if self.candidates else 0.0

    @property
    def hourly_high(self) -> float:
        return max((one.hourly for one in self.candidates), default=0.0)

    @property
    def cost_sentence(self) -> str:
        """"""
        if not self.candidates:
            return "Nothing can be rented right now."
        first = self.candidates[0]
        if len(self.candidates) == 1 or self.hourly_high <= self.hourly_low:
            return (f"{first.label}, {first.memory_gb}GB, at "
                    f"${first.hourly:.2f} an hour while it runs.")
        return (f"Between ${self.hourly_low:.2f} and ${self.hourly_high:.2f} "
                f"an hour while it runs, starting with a {first.label} at "
                f"${first.hourly:.2f}. Nothing dearer than ${CEILING:.2f} an "
                f"hour will be taken.")

@dataclass(frozen=True)
class Machine:
    """"""

    asked: bool = False
    volume_id: str = ""
    volume_gb: int = 0
    datacenter: str = ""
    pod_id: str = ""
    status: str = ""
    gpu: str = ""
    hourly: float = 0.0
    address: str = ""
    anomaly: str = ""

    @property
    def running(self) -> bool:
        return self.status == RUNNING

    @property
    def billing(self) -> bool:
        """"""
        return self.running and self.hourly > 0

@dataclass(frozen=True)
class Ended:
    """"""

    did: str
    pod_id: str
    now_hourly: float
    said: str

def _listed(answer: Any, key: str) -> list[dict[str, Any]]:
    """"""
    if not isinstance(answer, dict):
        return []
    rows = answer.get(key)
    if not isinstance(rows, list):
        rows = answer.get("items")
    return [row for row in rows or [] if isinstance(row, dict)]

class Provider(Rented):
    """"""

    def datacenters(self) -> list[dict[str, Any]]:
        """"""
        answer = self._call(
            f"{_client.REST}/catalog/datacenters"
            f"?include=GPU_AVAILABILITY&networkVolumeTypes={VOLUME_TYPE}")
        return _listed(answer, "dataCenters")

    def cpus(self) -> list[dict[str, Any]]:
        """"""
        return _listed(self._call(f"{_client.REST}/catalog/cpus"), "cpus")

    def catalogue(self) -> list[dict[str, Any]]:
        """"""
        answer = self._call(f"{_client.REST}/catalog/gpus?include=AVAILABILITY&product=POD")
        return _listed(answer, "gpus")

    def volumes(self) -> list[dict[str, Any]]:
        return _listed(self._call(f"{_client.REST}/network-volumes"), "networkVolumes")

    def create_volume(self, *, name: str, size_gb: int,
                      datacenter: str) -> dict[str, Any]:
        """"""
        answer = self._call(f"{_client.REST}/network-volumes", body={
            "name": name, "size": int(size_gb),
            "dataCenter": datacenter, "type": VOLUME_TYPE,
        })
        return answer if isinstance(answer, dict) else {}

    def machines(self) -> list[dict[str, Any]]:
        """"""
        return _listed(self._call(f"{_client.REST}/pods"), "pods")

    def machine(self, pod_id: str) -> dict[str, Any]:
        return self.pod(pod_id)

def _provider(settings: Mapping[str, str],
              given: Provider | None = None) -> Provider:
    """"""
    if given is not None:
        return given
    key = str(settings.get("RUNPOD_API_KEY") or "").strip()
    if not key:
        raise ProvisionError(
            "There is no RunPod API key yet, so nothing can be asked about "
            f"this account. One can be made at {KEY_PAGE} ."
        )
    try:
        return Provider(key)
    except RentedError as exc:
        raise ProvisionError(str(exc)) from None

def address_of(pod_id: str) -> str:
    """"""
    return f"https://{pod_id}-{COMFY_PORT}.proxy.runpod.net"

def pod_behind(url: str) -> str:
    """"""
    import re as _re

    found = _re.fullmatch(
        r"https://([a-z0-9]+)-\d+\.proxy\.runpod\.net/?", url.strip())
    return found.group(1) if found else ""

def _ask(base_url: str, path: str, *, token: str = "",
         timeout: float = 30.0) -> dict[str, Any]:
    """"""
    import httpx

    headers = {"User-Agent": "castden-farm/0.1"}
    if token.strip():
        headers["Authorization"] = f"Bearer {token.strip()}"
    try:
        with httpx.Client(base_url=base_url.rstrip("/"), headers=headers,
                          timeout=timeout) as http:
            answer = http.get(path)
    except httpx.HTTPError as exc:
        raise RendererRefused(0, (
            f"The renderer at {base_url} could not be reached: {exc}"
        )) from None
    if answer.status_code >= 400:
        raise RendererRefused(answer.status_code, (
            f"The renderer at {base_url} answered {answer.status_code}."
        ))
    try:
        body = answer.json()
    except ValueError:
        raise RendererRefused(answer.status_code, (
            f"Something is answering at {base_url} and it is not a renderer."
        )) from None
    return body if isinstance(body, dict) else {}

def _size(count: int) -> str:
    """"""
    if count >= 1_000_000_000:
        return f"{count / 1_000_000_000:.1f} GB"
    if count >= 1_000_000:
        return f"{count / 1_000_000:.0f} MB"
    if count >= 1_000:
        return f"{count / 1_000:.0f} KB"
    return f"{count} bytes"

def _spell(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"

def _scrub(text: str, *secrets_seen: str) -> str:
    """"""
    out = text
    for one in secrets_seen:
        if one and len(one) >= 8:
            out = out.replace(one, "(hidden)")
    return out

def _one_line(text: str, limit: int = 200) -> str:
    return " ".join(text.split())[:limit]

def stocked(settings: Mapping[str, str], *,
            provider: Provider | None = None) -> bool:
    """"""
    try:
        account = _provider(settings, provider)
    except ProvisionError:
        return False
    volume_id, _size, _where, trouble = _find_volume(account, settings)
    return bool(volume_id) and not trouble

def _find_volume(account: Provider,
                 settings: Mapping[str, str]) -> tuple[str, int, str, str]:
    """"""
    volumes = account.volumes()
    hint = str(settings.get("RUNPOD_VOLUME_ID") or "").strip()
    if hint:
        for row in volumes:
            if str(row.get("id") or "") == hint:
                return (hint, int(row.get("size") or 0),
                        _datacenter_of(row), "")
    ours = [row for row in volumes if str(row.get("name") or "") == NAME]
    if len(ours) > 1:
        where = ", ".join(sorted(str(row.get("id") or "?") for row in ours))
        return "", 0, "", (
            f"This account has more than one disk called {NAME} ({where}), and "
            "Castmaker will not guess which one holds your model files. Delete "
            f"the ones you do not want at {VOLUME_PAGE} , or set "
            "RUNPOD_VOLUME_ID to the one to use."
        )
    if ours:
        row = ours[0]
        return (str(row.get("id") or ""), int(row.get("size") or 0),
                _datacenter_of(row), "")
    return "", 0, "", ""

def _datacenter_of(row: Mapping[str, Any]) -> str:
    """"""
    for key in ("dataCenterId", "dataCenter", "datacenterId"):
        found = row.get(key)
        if isinstance(found, str) and found.strip():
            return found.strip()
        if isinstance(found, Mapping):
            named = str(found.get("id") or "").strip()
            if named:
                return named
    return ""

def _candidates(account: Provider, *, pinned: str = "") -> tuple[Candidate, ...]:
    """"""
    priced: dict[str, dict[str, Any]] = {}
    for row in account.catalogue():
        gpu_id = str(row.get("id") or "")
        if gpu_id:
            priced[gpu_id] = row

    rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    found: list[Candidate] = []
    for centre in account.datacenters():
        where = str(centre.get("id") or "")
        if not where or (pinned and where != pinned):
            continue
        for offer in centre.get("gpuAvailability") or []:
            if not isinstance(offer, dict):
                continue
            gpu_id = str(offer.get("id") or "")
            stock = str(offer.get("availability") or "NONE").upper()
            card = priced.get(gpu_id)
            if card is None or stock == "NONE":
                continue
            if int(card.get("memory") or 0) < MEMORY_FLOOR_GB:
                continue
            price = card.get("price") or {}
            hourly = float(price.get(CLOUD.lower()) or 0.0)

            if hourly <= 0 or hourly > CEILING:
                continue
            found.append(Candidate(
                datacenter=where, gpu=gpu_id,
                label=str(card.get("name") or gpu_id),
                memory_gb=int(card.get("memory") or 0),
                hourly=hourly, cloud=CLOUD, availability=stock,
            ))
    found.sort(key=lambda one: (one.hourly, rank.get(one.availability, 3),
                                one.datacenter, one.gpu))
    return tuple(found)

def _no_candidate_refusal(datacenter: str, volume_id: str,
                          bytes_to_move: int) -> str:
    if datacenter and volume_id:
        return (
            f"The disk this account already has lives in {datacenter}, and "
            f"{datacenter} has no card with at least {MEMORY_FLOOR_GB}GB free "
            f"right now under ${CEILING:.2f} an hour. A disk cannot move "
            "between locations. Either try again shortly, or delete that disk "
            f"at {VOLUME_PAGE} and let Castmaker choose again -- which means "
            f"fetching about {_size(bytes_to_move)} of model files from "
            "scratch."
        )
    return (
        f"No location has a card with at least {MEMORY_FLOOR_GB}GB free right "
        f"now under ${CEILING:.2f} an hour, in the cloud a network disk can be "
        "mounted in. This happens: the cheap cards are the ones that run out. "
        "Try again shortly."
    )

def _decide(settings: Mapping[str, str], *, quota_bytes: int = 0) -> fetch.Plan:
    """"""
    return fetch.plan(MODELS, settings=settings, quota_bytes=max(0, quota_bytes),
                      on_this_machine=False)

def _quota_of(volume_gb: int) -> int:
    """"""
    return max(0, int(volume_gb)) * 1_000_000_000

def _plan_bytes(script_ready: fetch.Plan) -> int:
    return int(script_ready.bytes_to_move)

def plan(settings: Mapping[str, str], *,
         provider: Provider | None = None) -> Plan:
    """"""
    account = _provider(settings, provider)
    try:
        decided = _decide(settings)
    except fetch.FetchError as exc:
        return Plan(refusal=str(exc))

    found = Plan(
        files=tuple(one.filename for one in decided.moving),
        bytes_to_move=_plan_bytes(decided),
        later=tuple(one.filename for one in decided.refusals),
        unknown=tuple(decided.unresolved),
        licences=tuple(one.sentence for one in decided.licences),
    )

    try:
        volume_id, volume_gb, datacenter, trouble = _find_volume(
            account, settings)
    except RentedError as exc:
        return replace(found, refusal=str(exc))
    if trouble:
        return replace(found, refusal=trouble)
    found = replace(found, volume_id=volume_id, volume_gb=volume_gb,
                    datacenter=datacenter)

    try:
        candidates = _candidates(account, pinned=datacenter)
    except RentedError as exc:
        return replace(found, refusal=str(exc))
    if not candidates:
        return replace(found, refusal=_no_candidate_refusal(
            datacenter, volume_id, found.bytes_to_move))
    return replace(found, candidates=candidates,
                   datacenter=datacenter or candidates[0].datacenter)

def cheapest(settings: Mapping[str, str], *,
             provider: Provider | None = None) -> Candidate | None:
    """"""
    account = _provider(settings, provider)
    _volume_id, _size_gb, datacenter, trouble = _find_volume(account, settings)
    if trouble:
        return None
    found = _candidates(account, pinned=datacenter)
    return found[0] if found else None

def state(settings: Mapping[str, str], *,
          provider: Provider | None = None) -> Machine:
    """"""

    if provider is None and not str(settings.get("RUNPOD_API_KEY") or "").strip():
        return Machine(asked=False)
    try:
        account = _provider(settings, provider)
    except ProvisionError as exc:
        return Machine(asked=False, anomaly=str(exc))
    try:
        volume_id, volume_gb, datacenter, trouble = _find_volume(
            account, settings)
        pods = account.machines()
    except RentedError as exc:
        return Machine(asked=False, anomaly=str(exc))

    mine = pod_name(settings)
    live = [row for row in pods
            if ours(str(row.get("name") or ""))
            and _status_of(row) != TERMINATED]
    elsewhere = [row for row in live
                 if str(row.get("name") or "") != mine]

    others = "" if not elsewhere else (
        "Another computer has a machine on this account: "
        + ", ".join(sorted(str(row.get("name") or "?") for row in elsewhere))
        + ". It is billing, and it is not stopped from here."
    )
    ours_live = [row for row in live if str(row.get("name") or "") == mine]
    if not ours_live:
        return Machine(asked=True, volume_id=volume_id, volume_gb=volume_gb,
                       datacenter=datacenter,
                       anomaly="  ".join(one for one in (trouble, others) if one))
    
    ours_live.sort(key=lambda row: 0 if _status_of(row) == RUNNING else 1)
    pod = ours_live[0]
    pod_id = str(pod.get("id") or "")
    status = _status_of(pod)
    extra = others
    if len(ours_live) > 1:
        extra = ((f"There are {len(ours_live)} machines called {mine} on this "
                  f"account. Only the one shown here is being used. ")
                 + others).strip()
    return Machine(
        asked=True,
        volume_id=volume_id, volume_gb=volume_gb,
        datacenter=_datacenter_of(pod) or datacenter,
        pod_id=pod_id, status=status, gpu=_gpu_of(pod),

        hourly=_hourly_of(pod),
        address=address_of(pod_id) if status == RUNNING else "",
        anomaly=trouble or extra,
    )

def _status_of(pod: Mapping[str, Any]) -> str:
    """"""
    for key in ("status", "desiredStatus"):
        found = pod.get(key)
        if isinstance(found, str) and found.strip():
            return found.strip().upper()
    return ""

def _gpu_of(pod: Mapping[str, Any]) -> str:
    block = pod.get("gpu")
    if isinstance(block, Mapping):
        named = str(block.get("id") or block.get("name") or "").strip()
        if named:
            return named
    machine = pod.get("machine")
    if isinstance(machine, Mapping):
        return str(machine.get("gpuTypeId") or "").strip()
    return ""

def _hourly_of(pod: Mapping[str, Any]) -> float:
    for key in ("costPerHr", "cost"):
        found = pod.get(key)
        if found is None:
            continue
        try:
            price = float(found)
        except (TypeError, ValueError):
            continue
        if price > 0:
            return price
    return 0.0

_cancelled = threading.Event()

def cancel() -> None:
    """"""
    _cancelled.set()

def cancelled() -> bool:
    return _cancelled.is_set()

def stop(settings: Mapping[str, str], *,
         provider: Provider | None = None,
         sleep: Callable[[float], None] | None = None) -> Ended:
    """"""
    account = _provider(settings, provider)
    machine = state(settings, provider=account)
    if not machine.pod_id:
        return Ended("nothing", "", 0.0,
                     "There is no machine on this account to stop.")
    if machine.status == EXITED:
        return Ended("already stopped", machine.pod_id, 0.0, _stopped_sentence())
    account.stop_pod(machine.pod_id)
    settled = _wait_for_status(account, machine.pod_id, {EXITED, TERMINATED},
                               sleep=sleep)
    if not settled.confirmed:

        return Ended("asked to stop", machine.pod_id,
                     _hourly_of(settled.row) or machine.hourly,
                     _unconfirmed_sentence("stop", machine, settled))
    return Ended("stopped", machine.pod_id, _hourly_of(settled.row),
                 _stopped_sentence())

def _stopped_sentence() -> str:
    return (
        "The card is no longer charging. The disk still is, which is what "
        "lets a new machine pick up everything already on it. Be aware that "
        "a stopped machine is held "
        "on one particular host and does not reserve its card: if that host "
        "fills up, it cannot be started again and has to be replaced. For "
        "anything longer than a short pause, destroying it is safer and costs "
        "the same, because everything is on the disk."
    )

def terminate(settings: Mapping[str, str], *,
              provider: Provider | None = None,
              sleep: Callable[[float], None] | None = None) -> Ended:
    """"""
    account = _provider(settings, provider)
    machine = state(settings, provider=account)
    if not machine.pod_id:
        return Ended("nothing", "", 0.0,
                     "There is no machine on this account to destroy.")
    account.terminate_pod(machine.pod_id)
    settled = _wait_for_status(account, machine.pod_id, {TERMINATED},
                               sleep=sleep)
    if not settled.confirmed:

        return Ended("asked to destroy", machine.pod_id,
                     _hourly_of(settled.row) or machine.hourly,
                     _unconfirmed_sentence("destroy", machine, settled))
    return Ended("terminated", machine.pod_id, 0.0, (
        "The machine is gone and nothing is charging by the hour. The disk "
        "and everything on it are untouched, so starting again does not "
        "repeat the setup, and the address will be a new one."
    ))

def _unconfirmed_sentence(verb: str, machine: Machine,
                          settled: _Settled) -> str:
    """"""
    rate = (f" It was charging ${machine.hourly:.2f} an hour"
            if machine.hourly > 0 else " It may still be charging")
    return (
        f"The provider was asked to {verb} the machine and has not yet agreed "
        f"that it did.{rate}, so check it at https://console.runpod.io/pods "
        "rather than take this as done."
        + (f" The last thing the provider said was: {settled.said}"
           if settled.said else "")
    )

@dataclass(frozen=True)
class _Settled:
    """"""

    row: dict[str, Any]
    confirmed: bool
    answered: bool = False
    said: str = ""

def _wait_for_status(account: Provider, pod_id: str, wanted: set[str], *,
                     sleep: Callable[[float], None] | None = None,
                     budget: float = ENDING_BUDGET_SECONDS) -> _Settled:
    """"""
    rest = sleep or time.sleep
    attempts = max(1, int(budget / ENDING_POLL_SECONDS))
    last: dict[str, Any] = {}
    answered = False
    trouble = ""
    for turn in range(attempts):
        try:
            rows = account.machines()
        except RentedError as exc:
            trouble = str(exc)
        else:
            answered, trouble = True, ""
            found = [row for row in rows
                     if str(row.get("id") or "") == pod_id]
            if not found:
                
                return _Settled({"id": pod_id, "status": TERMINATED,
                                 "costPerHr": 0.0}, True, True)
            last = dict(found[0])
            if _status_of(last) in wanted:
                return _Settled(last, True, True)
        if turn + 1 < attempts:
            rest(ENDING_POLL_SECONDS)
    return _Settled(last, False, answered, trouble)

def _places_a_card_could_follow(account: Provider) -> list[str]:
    """"""
    seen: list[str] = []
    for one in _candidates(account, pinned=""):
        if one.datacenter not in seen:
            seen.append(one.datacenter)
    return seen

def _cpu_candidates(account: Provider, datacenter: str) -> tuple[Candidate, ...]:
    """"""
    places = ([datacenter] if datacenter
              else _places_a_card_could_follow(account))
    if not places:
        return ()

    priced: dict[str, dict[str, Any]] = {}
    for row in account.cpus():
        flavour = str(row.get("id") or "")
        if flavour:
            priced[flavour] = row

    found: list[Candidate] = []
    for where, flavour in ((one, f) for one in places for f in STOCK_FLAVOURS):
        row = priced.get(flavour)
        if row is None:
            continue
        per_vcpu = float((row.get("price") or {}).get("securePerVcpu") or 0.0)
        if per_vcpu <= 0:
            continue
        found.append(Candidate(
            datacenter=where,
            gpu=flavour,
            is_cpu=True,
            label=f"{row.get('name') or flavour}, {STOCK_VCPU} vCPU",

            memory_gb=0,
            hourly=round(per_vcpu * STOCK_VCPU, 4),
            cloud=CLOUD,
            availability=str(row.get("availability") or "UNKNOWN"),
        ))
    return tuple(found)

def _stock_candidates(account: Provider, datacenter: str) -> tuple[Candidate, ...]:
    """"""
    return _cpu_candidates(account, datacenter) + _candidates(
        account, pinned=datacenter)

def _credentials(settings: Mapping[str, str]) -> tuple[str, ...]:
    """"""
    return tuple(
        str(value) for name, value in settings.items()
        if str(value).strip()
        and name.rsplit("_", 1)[-1] in ("KEY", "TOKEN", "SECRET", "PASSWORD"))

class Guard:
    """"""

    def __init__(self, settings: Mapping[str, str], *,
                 account: Provider,
                 ask: Callable[..., dict[str, Any]],
                 token: str,
                 idle_minutes: float,
                 poll_seconds: float,
                 never_used_minutes: float,
                 unreachable_seconds: float,
                 clock: Callable[[], float] | None = None) -> None:
        self._settings = dict(settings)
        self._account = account
        self._ask = ask
        self._token = token
        self._idle = max(0.0, idle_minutes) * 60.0
        self._poll = max(1.0, poll_seconds)
        self._unused = max(0.0, never_used_minutes) * 60.0
        self._unreachable_timeout = max(0.0, unreachable_seconds)
        self._clock = clock or time.monotonic
        self._stop = threading.Event()
        self._empty_since = 0.0
        self._seen_busy = False

        self._unreachable_since = 0.0
        self._began = self._clock()

        self.ended = ""
        self.trouble = ""
        self._thread = threading.Thread(target=self._watch,
                                        name="castden-idle-guard", daemon=True)

    def start(self) -> None:
        self._began = self._clock()
        self._thread.start()

    def disarm(self) -> None:
        self._stop.set()

    @property
    def watching(self) -> bool:
        return self._thread.is_alive()

    def _watch(self) -> None:
        """"""
        while not self._stop.wait(self._poll):

            self.trouble = ""
            try:
                verdict = self.look()
            except Exception as exc:  # noqa: BLE001 -- see below

                self.trouble = str(exc) or exc.__class__.__name__
                continue
            if verdict == "ended":
                return

    def look(self) -> str:
        """"""
        machine = state(self._settings, provider=self._account)
        if not machine.asked:

            return "unanswerable"
        if not machine.running or not machine.address:

            self._empty_since = 0.0
            self._unreachable_since = 0.0
            return "nothing"
        try:
            body = self._ask(machine.address, "/prompt", token=self._token)
        except ProvisionError:

            now = self._clock()
            if not self._unreachable_since:
                self._unreachable_since = now
            elif (self._unreachable_timeout
                    and now - self._unreachable_since >= self._unreachable_timeout):
                return self._end(machine, (
                    f"The rented machine was destroyed after answering "
                    f"nothing for {self._unreachable_timeout / 60:.0f} "
                    f"minutes. It was costing ${machine.hourly:.2f} an hour. "
                    "The disk and everything on it are untouched."))
            return "unreachable"
        self._unreachable_since = 0.0

        waiting = 0
        info = body.get("exec_info") if isinstance(body, dict) else None
        if isinstance(info, dict):
            waiting = int(info.get("queue_remaining") or 0)
        now = self._clock()
        if waiting > 0:
            self._seen_busy = True
            self._empty_since = 0.0
            return "busy"
        if not self._seen_busy:

            self._empty_since = 0.0
            if self._unused and now - self._began >= self._unused:
                return self._end(machine, (
                    f"The rented machine was destroyed after "
                    f"{self._unused / 60:.0f} minutes without a single render "
                    f"reaching it. It was costing ${machine.hourly:.2f} an "
                    "hour. The disk and everything on it are untouched."))
            return "waiting"
        if not self._empty_since:
            self._empty_since = now
            return "idle"
        if now - self._empty_since < self._idle:
            return "idle"
        return self._end(machine, (
            f"The rented machine was destroyed after {self._idle / 60:.0f} "
            f"minutes with nothing to render. It was costing "
            f"${machine.hourly:.2f} an hour. The disk and everything on it "
            "are untouched."))

    def _end(self, machine: Machine, said: str) -> str:
        """"""
        result = end_pod(self._account, machine.pod_id, pod_name(self._settings))
        if result.outcome != "gone":
            self.trouble = result.said or (
                f"ending the machine was not confirmed ({result.outcome})")
            return "unreachable"
        self.ended = said
        self.trouble = ""
        return "ended"

_guard: Guard | None = None

def guard(settings: Mapping[str, str], *,
          provider: Provider | None = None,
          ask: Callable[..., dict[str, Any]] | None = None,
          token: str = "",
          idle_minutes: float = IDLE_MINUTES,
          poll_seconds: float = IDLE_POLL_SECONDS,
          never_used_minutes: float = NEVER_USED_MINUTES,
          unreachable_seconds: float = UNREACHABLE_SECONDS,
          clock: Callable[[], float] | None = None,
          begin: bool = True) -> Guard:
    """"""
    global _guard
    if not str(token).strip():
        raise ProvisionError(
            "The idle guard was not given the renderer's password, so it could "
            "not read the queue and would never end an idle machine. Nothing "
            "is watching a machine that this cannot see into."
        )
    disarm()
    made = Guard(settings, account=_provider(settings, provider),
                 ask=ask or _ask, token=str(token).strip(),
                 idle_minutes=idle_minutes, poll_seconds=poll_seconds,
                 never_used_minutes=never_used_minutes,
                 unreachable_seconds=unreachable_seconds, clock=clock)
    _guard = made
    if begin:
        made.start()
    return made

def disarm() -> None:
    """"""
    global _guard
    if _guard is not None:
        _guard.disarm()
    _guard = None

def watching() -> bool:
    return _guard is not None and _guard.watching

