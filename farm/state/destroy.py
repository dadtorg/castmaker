""""""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from farm.state import ledger, names

CONFIRM_SECONDS = 90.0
CONFIRM_PAUSE = 5.0

@dataclass
class Ended:
    """"""

    pod_id: str
    name: str
    
    outcome: str
    said: str = ""

@dataclass
class Report:
    ended: list[Ended] = field(default_factory=list)
    refused: str = ""

    remaining: list[dict[str, Any]] = field(default_factory=list)

    @property
    def all_gone(self) -> bool:
        return bool(self.ended) and all(
            one.outcome == "gone" for one in self.ended)

    def text(self) -> str:
        if self.refused:
            return f"\n  Nothing was ended.\n  {self.refused}\n"
        lines = ["", "  Castmaker -- ending machines", ""]
        for one in self.ended:
            mark = {"gone": "gone     ",
                    "asked": "ASKED    ",
                    "unanswerable": "UNKNOWN  "}[one.outcome]
            lines.append(f"  {mark} {one.name} ({one.pod_id})")
            if one.said:
                lines.append(f"            {one.said}")
        if any(one.outcome != "gone" for one in self.ended):
            lines += ["",
                      "  Something did not confirm. It bills until it stops --",
                      "  check https://console.runpod.io/pods ."]
        if self.remaining:
            lines += ["", "  Still on the account:"]
            for one in self.remaining:
                lines.append(f"      {one.get('name')} "
                             f"${one.get('costPerHr') or 0}/hr")
        elif self.ended:
            lines += ["", "  Nothing of ours is left running."]
        lines.append("")
        return "\n".join(lines)

def machines(settings: dict[str, str], *, confirm: str = "",
             provider: Any = None, host: str = "") -> Report:
    """"""
    if confirm != "end_machines":
        return Report(refused=(
            "ending a machine cannot be undone, so this needs `confirm` to be "
            "exactly 'end_machines'."))

    from farm.state import observe

    seen = observe.sweep(settings, provider=provider, host=host, deep=False)

    from farm.state import lease

    lease.stop_renewing()

    if not seen.asked_provider:
        return Report(refused=(
            "the provider could not be asked which machines exist, and ending "
            "things by memory is how the wrong machine gets ended. The lease "
            "has been released, so anything of ours ends itself at its own "
            "deadline."))

    account = provider
    if account is None:
        from farm.runpod import fleet

        account = fleet._provider(settings)

    try:
        live = account.machines()
    except Exception as exc:  # noqa: BLE001
        return Report(refused=f"the machine list could not be read: {exc}")

    batch, foreign = [], []
    for one in live:
        name = str(one.get("name") or "")
        if not names.ours(name):
            continue                       
        if names.mine(name, seen.host):
            batch.append(one)
        else:
            foreign.append(name)

    if foreign:
        return Report(refused=(
            f"{', '.join(foreign)} belong to another of your computers and may "
            f"be rendering right now. Nothing was ended -- ending part of a "
            f"batch is worse than ending none of it."))

    if not batch:
        return Report(remaining=[], ended=[])

    report = Report()
    for one in batch:
        pod_id = str(one.get("id") or "")
        name = str(one.get("name") or "")

        ledger.spent(pod_id=pod_id, pod_name=name,
                     hourly=float(one.get("costPerHr") or 0.0),
                     gpu=str(one.get("gpuTypeId") or ""),
                     image=str(one.get("imageName") or ""))
        report.ended.append(end_pod(account, pod_id, name))

    try:
        after = account.machines()
        report.remaining = [one for one in after
                            if names.ours(str(one.get("name") or ""))]
    except Exception:  # noqa: BLE001
        report.remaining = []
    return report

def end_pod(account: Any, pod_id: str, name: str) -> Ended:
    """"""
    asked = False
    trouble = ""
    for call in ("terminate_pod", "delete_pod", "stop_pod"):
        fn = getattr(account, call, None)
        if fn is None:
            continue
        try:
            fn(pod_id)
            asked = True
            break
        except Exception as exc:  # noqa: BLE001
            trouble = str(exc)
            continue
    if not asked:
        return Ended(pod_id, name, "unanswerable",
                     trouble or "nothing on this client can end a machine")

    gave_up = time.monotonic() + CONFIRM_SECONDS
    while time.monotonic() < gave_up:
        try:
            live = account.machines()
        except Exception as exc:  # noqa: BLE001
            return Ended(pod_id, name, "asked",
                         f"asked, and the list could not be re-read: {exc}")
        if not any(str(one.get("id") or "") == pod_id for one in live):
            return Ended(pod_id, name, "gone", "confirmed by the account")
        time.sleep(CONFIRM_PAUSE)
    return Ended(pod_id, name, "asked",
                 "asked, and it was still listed when we stopped watching")

def disk(settings: dict[str, str], *, confirm: str = "",
         provider: Any = None) -> str:
    """"""
    if confirm != "delete_the_disk":
        return ("deleting the disk destroys about 21 GB of model files and "
                "stops about $3.50 a month. It needs `confirm` to be exactly "
                "'delete_the_disk'.")
    account = provider
    if account is None:
        from farm.runpod import fleet

        account = fleet._provider(settings)
    held = [one for one in account.volumes()
            if str(one.get("name") or "") == names.VOLUME]
    if not held:
        return "there is no disk of ours to delete"
    if len(held) > 1:
        return (f"this account has {len(held)} disks called {names.VOLUME} and "
                f"this will not guess which to destroy")
    one = held[0]
    ledger.spent(pod_id=str(one.get("id") or ""), pod_name=names.VOLUME,
                 hourly=0.0, ours=True)
    account.delete_volume(str(one.get("id") or ""))
    return (f"deleted {one.get('id')} -- about $3.50 a month stops, and the "
            f"next install downloads about 21 GB again")
