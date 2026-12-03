""""""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable

from farm.state import image, lease as leases, names, receipts

if TYPE_CHECKING:  # pragma: no cover -- typing only, and it avoids a cycle
    from farm.state.plan import Plan

KIND_STOCK = "stock_disk"
KIND_SERVE = "start_comfy"
KIND_PROOF = "proof_render"

PROOF_PROMPT = "a single ripe pear on a plain grey table, soft daylight"
PROOF_SIZE = 1024

POD_SETTLE_SECONDS = 120.0
POD_SETTLE_POLL = 5.0
RENDER_BUDGET_SECONDS = 900.0
RENDER_POLL_SECONDS = 5.0

POD_PAGE = "https://console.runpod.io/pods"

MOUNT_REREADS = 3
MOUNT_REREAD_POLL = 5.0

BUGS = (AttributeError, TypeError, NameError)

class WorkError(RuntimeError):
    """"""

def _said(exc: Any, *secrets_seen: str) -> str:
    """"""
    from farm.runpod import fleet

    out = fleet._scrub(str(exc), *secrets_seen)
    out = re.sub(r"(?i)bearer\s+\S+", "Bearer (hidden)", out)
    out = re.sub(r"rpa_[A-Za-z0-9_-]{8,}", "(hidden)", out)
    plain = fleet._one_line(out)
    if plain:
        return plain

    return (type(exc).__name__ if isinstance(exc, BaseException)
            else "it did not say")

def _account(settings: dict[str, str], given: Any = None) -> Any:
    """"""
    from farm.runpod import fleet

    return fleet._provider(settings, given)

def _live_rows(account: Any) -> list[dict[str, Any]]:
    """"""
    from farm.runpod import fleet

    return [row for row in account.machines()
            if fleet._status_of(row) != fleet.TERMINATED]

def _named(account: Any, wanted: str) -> dict[str, Any] | None:
    """"""
    for row in _live_rows(account):
        if str(row.get("name") or "") == wanted:
            return dict(row)
    return None

def _maybe_named(account: Any, wanted: str) -> tuple[dict[str, Any] | None, bool]:
    """"""
    try:
        return _named(account, wanted), True
    except BUGS:
        raise
    except Exception:  # noqa: BLE001 -- the caller says what it could not learn
        return None, False

def _our_volumes(account: Any) -> list[dict[str, Any]]:
    """"""
    return [dict(row) for row in account.volumes()
            if str(row.get("name") or "") == names.VOLUME]

def _maybe_volumes(account: Any) -> tuple[list[dict[str, Any]], bool]:
    """"""
    try:
        return _our_volumes(account), True
    except BUGS:
        raise
    except Exception:  # noqa: BLE001 -- the caller says what it could not learn
        return [], False

def _mount_of(pod: dict[str, Any]) -> tuple[str, bool]:
    """"""
    block = pod.get("mounts")
    if isinstance(block, dict):
        network = block.get("network")
        if isinstance(network, list):
            for held in network:
                if isinstance(held, dict) and held.get("volumeId"):
                    return str(held["volumeId"]), True

            return "", True
    if "networkVolumeId" in pod:
        return str(pod.get("networkVolumeId") or ""), True
    return "", False

def _renderer_password(volume_id: str) -> str:
    """"""
    held = receipts.recall_token(volume_id)
    if held:
        return held
    made = secrets.token_urlsafe(24)
    receipts.remember_token(volume_id, made)
    return made

def _token_or_refuse(volume_id: str, what: str) -> str:
    """"""
    from farm.runpod import fleet

    held = receipts.recall_token(volume_id)
    if not held:
        where = f"the disk {volume_id}" if volume_id else "any disk of ours"
        raise WorkError(
            f"No password is held for {where}, so {what} was not attempted. "
            f"The renderer's password is the first line of "
            f"{fleet.PASSWORD_FILE} on the disk, put there when a machine "
            f"is rented onto it; nothing here reads that file back and nothing "
            f"here will contact a renderer without a password.")
    return held

def _ask(address: str, path: str, token: str, *,
         ask: Callable[..., dict[str, Any]] | None = None) -> dict[str, Any]:
    """"""
    from farm.runpod import fleet

    return (ask or fleet._ask)(address, path, token=token)

def _survey_at(address: str, token: str, *,
               ask: Callable[..., dict[str, Any]] | None = None):
    """"""
    from farm import comfy_setup, recipes

    offered = comfy_setup.read_offer(_ask(address, "/object_info", token,
                                          ask=ask))
    bank = recipes.load()
    return bank, comfy_setup.survey_from(offered, bank, url=address)

def _already(kind: str) -> str:
    """"""
    from farm.runpod import jobs

    held = jobs.read(kind)
    if held is None or held.state != jobs.RUNNING:
        return ""
    return (f"A {kind} is already running and has been going for "
            f"{held.seconds:.0f} seconds, at: {held.step}. A second one was "
            f"not started.")

def _begin(kind: str, work: Callable[[Any], dict], *, steps: int,
           background: bool, starting: str) -> str:
    """"""
    from farm.runpod import jobs

    said = _already(kind)
    if said:
        return said
    if not background:
        held = work(jobs.Progress(kind, steps)) or {}
        return str(held.get("said") or f"the {kind} finished")
    try:
        jobs.start(kind, work, steps=steps)
    except jobs.JobError as exc:

        raise WorkError(str(exc)) from None
    return starting

def create_volume(settings: dict[str, str], todo: "Plan", *,
                  account: Any = None, where: str = "") -> str:
    """"""
    from farm.runpod import fleet

    account = _account(settings, account)

    held, answered = _maybe_volumes(account)
    if not answered:

        raise WorkError(
            f"The disks on this account could not be listed, so nothing was "
            f"made. Whether {names.VOLUME} already exists is the one thing "
            f"that decides whether making one is free or is a second monthly "
            f"charge, and it is not known. The disks are at "
            f"{fleet.VOLUME_PAGE} .")
    if len(held) > 1:
        where_ids = ", ".join(sorted(str(row.get("id") or "?") for row in held))
        raise WorkError(
            f"This account already has more than one disk called "
            f"{names.VOLUME} ({where_ids}). Two is a refusal rather than a "
            f"guess: choosing wrong sends twenty gigabytes to the one nobody "
            f"is using. Delete the ones you do not want and ask again.")
    if held:
        row = held[0]
        where_it_is = (fleet._datacenter_of(row)
                       or "a location it would not name")
        return (f"The disk {names.VOLUME} already exists "
                f"({row.get('id')}, {row.get('size')} GB in {where_it_is}), so "
                f"nothing was made and nothing new is being charged for.")

    if not where:
        try:
            places = fleet._places_a_card_could_follow(account)
        except BUGS:

            raise
        except Exception as exc:  # noqa: BLE001 -- the reason is the product
            raise WorkError(
                f"Where a card could later be rented could not be read from "
                f"the provider, so no disk was made: {_said(exc)} A disk is "
                f"tied to its location for life, and making one where no card "
                f"can be had is a monthly charge for something that can never "
                f"render.") from None
        where = places[0] if places else ""
    if not where:

        raise WorkError(
            "No location has a card this build would rent, so a disk made now "
            "would be one nothing can ever be rented beside. This happens: the "
            "cheap cards are the ones that run out. Ask again shortly.")

    try:
        account.create_volume(name=names.VOLUME, size_gb=fleet.VOLUME_GB,
                              datacenter=where)
    except BUGS:
        raise
    except Exception as exc:  # noqa: BLE001

        made, answered = _maybe_volumes(account)
        if not answered:
            raise WorkError(
                f"The request to make a disk in {where} did not answer "
                f"({_said(exc)}) and the account could not then be listed, so "
                f"whether a disk was made is NOT known. Nothing was asked for "
                f"twice. Look at {fleet.VOLUME_PAGE} before pressing "
                f"again: a disk that request created is charged for every "
                f"month it exists, whether or not anything ever mounts it.")
        if len(made) == 1:
            return (f"The disk was made after all: the request did not answer "
                    f"({_said(exc)}), and a disk called {names.VOLUME} "
                    f"({made[0].get('id')}) is on the account. Nothing was "
                    f"asked for twice.")
        if len(made) > 1:
            where_ids = ", ".join(sorted(str(row.get("id") or "?")
                                         for row in made))
            raise WorkError(
                f"The request to make a disk in {where} did not answer "
                f"({_said(exc)}), and the account now lists more than one disk "
                f"called {names.VOLUME} ({where_ids}). Nothing was asked for "
                f"twice from here. Each of them is charged for monthly: delete "
                f"the ones you do not want at {fleet.VOLUME_PAGE} .")
        raise WorkError(
            f"The disk could not be made in {where}: {_said(exc)} The account "
            f"was listed afterwards and no disk of that name is on it, so "
            f"nothing new is being charged for and no machine is charging by "
            f"the hour.") from None

    made, answered = _maybe_volumes(account)
    if not answered:
        raise WorkError(
            f"The provider accepted a request for a disk in {where} and the "
            f"account could not then be listed, so what is now on it is not "
            f"known. Nothing was asked for twice. Look at "
            f"{fleet.VOLUME_PAGE} before pressing again: a disk called "
            f"{names.VOLUME} that this made is charged for every month it "
            f"exists.")
    if not made:
        raise WorkError(
            f"The provider accepted a request for a disk in {where} and then "
            f"did not list one called {names.VOLUME}. Nothing was asked for "
            f"twice. Look at the account before pressing again, because a "
            f"second disk of this name would have to be deleted by hand.")
    if len(made) > 1:

        where_ids = ", ".join(sorted(str(row.get("id") or "?") for row in made))
        raise WorkError(
            f"A disk was made in {where}, and the account now lists more than "
            f"one called {names.VOLUME} ({where_ids}). Nothing was asked for "
            f"twice from here. Each is charged for monthly and two is a refusal "
            f"from now on: delete the ones you do not want at "
            f"{fleet.VOLUME_PAGE} .")
    row = made[0]
    return (f"Made a {row.get('size')} GB disk called {names.VOLUME} "
            f"({row.get('id')}) in {fleet._datacenter_of(row) or where}. It "
            f"outlives every machine rented against it, which is what lets a "
            f"later machine start from what is already on it, and it is charged "
            f"for continuously whether a machine is running or not.")

def rent_pod(settings: dict[str, str], todo: "Plan", *,
             account: Any = None, candidates: Any = None,
             sleep: Callable[[float], None] | None = None) -> str:
    """"""
    seen = todo.seen
    account = _account(settings, account)
    wanted = names.pod_name("render", seen.host)

    standing = _named(account, wanted)
    if standing is not None:
        return _adopted(standing, seen.volume_id)

    volume_id = str(seen.volume_id or "")
    if not volume_id:
        raise WorkError(
            "No disk of ours was observed on this account, so nothing was "
            "rented. A machine is rented ONTO a disk; renting one with no disk "
            "produces a pod that looks completely healthy and loses everything "
            "done on it when it ends.")
    datacenter = str(seen.datacenter or "")
    if not datacenter:
        raise WorkError(
            f"The disk {volume_id} would not say which location it is in, so "
            f"nothing was rented. An unreadable location reads as `no "
            f"constraint` to the machine search, which then rents a card that "
            f"cannot see the disk at all.")

    password = _renderer_password(volume_id)

    offers = candidates if candidates is not None else _cards(account, datacenter)
    if not offers:
        raise WorkError(
            f"No card in {datacenter} is free right now within what this build "
            f"will pay, and a disk cannot move between locations. Nothing is "
            f"charging. This happens: the cheap cards are the ones that run "
            f"out. Ask again shortly.")
    chosen = offers[0]

    body = image.create_body(
        name=wanted, gpu_type=chosen.gpu, volume_id=volume_id,
        datacenter=datacenter, renderer_password=password,

        agent_token=agent_credential())

    try:

        maker = getattr(account, "create_pod_from_template", None)
        (maker or account.create_pod)(body)
    except BUGS:
        raise
    except Exception as exc:  # noqa: BLE001 -- the reason is the product here
        found, answered = _maybe_named(account, wanted)
        if found is not None:
            return _verify(account, found, volume_id, chosen, made_here=True,
                           sleep=sleep,
                           preface=(f"The request to rent did not answer "
                                    f"({_said(exc)}), and a machine called "
                                    f"{wanted} is on the account, so it was "
                                    f"NOT asked for twice. "))
        if not answered:
            raise WorkError(
                f"The request to rent did not answer ({_said(exc)}) and the "
                f"account could not then be listed, so whether a machine was "
                f"rented is not known and nothing was asked for twice. Look at "
                f"{POD_PAGE} before pressing again -- a machine created by that "
                f"request would be charging by the hour.") from None
        raise WorkError(
            f"The provider refused to rent a {chosen.label} in {datacenter}: "
            f"{_said(exc)} No machine called {wanted} is on the account, so "
            f"nothing is charging.") from None

    row, answered = _settle(account, wanted, sleep=sleep)
    if row is None:
        raise WorkError(
            f"The provider accepted a request for a {chosen.label} in "
            f"{datacenter} and has not listed a machine called {wanted} since. "
            f"Nothing was asked for twice."
            + ("" if answered else " The account also stopped answering.")
            + f" Look at {POD_PAGE} before pressing again: a machine that "
              f"request created would be charging by the hour.")
    return _verify(account, row, volume_id, chosen, made_here=True, sleep=sleep)

def _cards(account: Any, datacenter: str) -> tuple:
    """"""
    from farm.runpod import fleet

    try:
        return fleet._candidates(account, pinned=datacenter)
    except BUGS:

        raise
    except Exception as exc:  # noqa: BLE001

        raise WorkError(
            f"What a machine would cost in {datacenter} could not be read from "
            f"the provider, so nothing was rented: {_said(exc)}") from None

def _settle(account: Any, wanted: str, *,
            sleep: Callable[[float], None] | None = None
            ) -> tuple[dict[str, Any] | None, bool]:
    """"""
    rest = sleep or time.sleep
    attempts = max(1, int(POD_SETTLE_SECONDS / POD_SETTLE_POLL))
    answered = False
    for turn in range(attempts):
        try:
            found = _named(account, wanted)
        except BUGS:
            raise
        except Exception:  # noqa: BLE001 -- unasked is not unfound
            found = None
        else:
            answered = True
            if found is not None:
                return found, True
        if turn + 1 < attempts:
            rest(POD_SETTLE_POLL)
    return None, answered

def _reread_mount(account: Any, row: dict[str, Any], *,
                  sleep: Callable[[float], None] | None = None
                  ) -> tuple[dict[str, Any], str, bool]:
    """"""
    rest = sleep or time.sleep
    wanted = str(row.get("name") or "")
    attached, answered = _mount_of(row)
    for _turn in range(MOUNT_REREADS):
        if answered or not wanted:
            break
        rest(MOUNT_REREAD_POLL)
        try:
            found = _named(account, wanted)
        except BUGS:
            raise
        except Exception:  # noqa: BLE001 -- unasked is not unanswered
            continue
        if found is None:
            continue
        row = found
        attached, answered = _mount_of(found)
    return row, attached, answered

def _verify(account: Any, row: dict[str, Any], volume_id: str, chosen: Any, *,
            made_here: bool, preface: str = "",
            sleep: Callable[[float], None] | None = None) -> str:
    """"""
    pod_id = str(row.get("id") or "")
    attached, answered = _mount_of(row)
    if not answered:
        row, attached, answered = _reread_mount(account, row, sleep=sleep)
        pod_id = str(row.get("id") or "") or pod_id
    if not answered:
        whose = ("The machine just rented" if made_here
                 else f"The machine {row.get('name')}")
        raise WorkError(
            f"{preface}{whose} ({pod_id}) has not said whether the disk "
            f"{volume_id} is attached: its row carries no mount field at all, "
            f"and it still carried none after being read back {MOUNT_REREADS} "
            f"more times. It was NOT ended, because that is an unanswered "
            f"question rather than a machine with no disk, and a machine "
            f"destroyed over a missing field is a rental paid for and thrown "
            f"away. It is running and charging by the hour: look at "
            f"{POD_PAGE} . If it really did come up with no disk, ending it is "
            f"`destroy.py`, behind its own confirmation.")

    if attached != volume_id:
        held = (f"has {attached} attached, not {volume_id}" if attached
                else "reports no disk attached at all")
        if not made_here:
            return (f"{preface}The machine {row.get('name')} ({pod_id}) {held}. "
                    f"Everything done on it would be lost when it ends. It was "
                    f"NOT ended from here, because it was already running when "
                    f"this looked and may be somebody's: replacing it is its "
                    f"own change, with its own confirmation.")
        try:
            account.terminate_pod(pod_id)
        except BUGS:
            raise
        except Exception as exc:  # noqa: BLE001
            raise WorkError(
                f"{preface}The machine just rented ({pod_id}) {held}, so it "
                f"cannot keep anything and was asked to end. The provider "
                f"refused: {_said(exc)} It is charging until it stops -- end it "
                f"at {POD_PAGE} .") from None
        raise WorkError(
            f"{preface}The machine just rented ({pod_id}) {held}, so it was "
            f"destroyed on sight rather than left to look healthy and lose "
            f"everything put on it. Nothing else was rented. This is the "
            f"provider accepting a disk and ignoring it -- the machine's own "
            f"row said so, in the field a mount is reported in, which the "
            f"create call's own answer never carries.")

    from farm.runpod import fleet

    hourly = fleet._hourly_of(row) or float(getattr(chosen, "hourly", 0.0)
                                                or 0.0)
    gpu = fleet._gpu_of(row) or getattr(chosen, "gpu", "")
    label = getattr(chosen, "label", "") or gpu or "a card"
    right_image, image_said = image.read_back(row)
    disk = int(row.get("containerDiskInGb") or 0)

    price = (f"at ${hourly:.2f} an hour" if hourly > 0 else
             "at a price neither the machine nor the offer would name, which "
             "is not the same as free")
    lines = [
        f"{preface}Rented {label} as {row.get('name')} ({pod_id}) {price}.",
        f"The disk {volume_id} is attached, confirmed by re-reading the machine "
        f"rather than by trusting the answer that created it.",
    ]
    lines.append(
        f"It is {image_said}." if right_image
        else f"It came up on the wrong image: {image_said}. Nothing on it can "
             f"be reasoned about until that is replaced.")
    if not disk:

        lines.append(
            f"It did not say how big its container disk is, so whether it has "
            f"room for the image is not known; this build asks for "
            f"{image.CONTAINER_DISK_GB} GB.")
    elif disk < image.CONTAINER_DISK_GB:
        lines.append(
            f"Its container disk is {disk} GB, under the "
            f"{image.CONTAINER_DISK_GB} GB this image needs; the image alone is "
            f"over nine gigabytes decompressed.")
    lines.append(
        f"It holds a deadline of {image.LEASE_TTL_SECONDS // 60} minutes that "
        f"it will end itself at unless something keeps renewing it.")
    return " ".join(lines)

def _adopted(row: dict[str, Any], volume_id: str) -> str:
    """"""
    from farm.runpod import fleet

    status = fleet._status_of(row)
    attached, answered = _mount_of(row)
    hourly = fleet._hourly_of(row)
    price = (f"It costs ${hourly:.2f} an hour."
             if hourly > 0 else
             "It does not say what it costs an hour, which is not the same as "
             "costing nothing.")
    said = (f"A machine called {row.get('name')} ({row.get('id')}) is already "
            f"rented and is {status or 'in a state it would not name'}, so a "
            f"second one was NOT rented. {price}")
    if not answered:
        return (f"{said} Whether a disk is attached to it is not known: its row "
                f"carries no mount field at all. Nothing was ended and nothing "
                f"was rented on the strength of that.")
    if not attached:
        return (f"{said} It reports no disk attached, so everything done on it "
                f"would be lost when it ends. It was not ended from here: "
                f"replacing it is its own change, with its own confirmation.")
    if volume_id and attached != volume_id:
        return (f"{said} It has {attached} attached, not {volume_id}, so "
                f"everything done on it would be lost when it ends. It was not "
                f"ended from here: replacing it is its own change, with its own "
                f"confirmation.")
    return f"{said} The disk {attached} is attached."

def stock_disk(settings: dict[str, str], todo: "Plan", *,
               account: Any = None, background: bool = True,
               store: Any = None,
               make_shell: Callable[..., Any] | None = None,
               ask: Callable[..., dict[str, Any]] | None = None,
               sleep: Callable[[float], None] | None = None,
               clock: Callable[[], float] | None = None) -> str:
    """"""
    from farm.runpod import managed_walk

    held = dict(settings)

    def work(progress: Any) -> dict:
        report = managed_walk.stock(held, progress,
                                    provider=account, store=store)
        return {**report, "said": str(report.get("said") or
                                      "The disk is stocked.")}

    return _begin(
        KIND_STOCK, work, steps=managed_walk.stock_steps(),
        background=background,
        starting=(
            "Filling the disk has started, on a machine with no graphics card "
            "because every part of it is a download. It moves roughly twenty "
            "gigabytes and gives the machine back when it is done; the disk "
            "keeps everything. Anything already on the disk is not fetched "
            "again, so this carries on rather than starting over."))

def _refused_credential(said: str) -> bool:
    """"""
    text = said or ""
    if re.search(r"(?<![0-9A-Za-z])(401|403)(?![0-9A-Za-z])", text):
        return True
    return bool(re.search(r"(?i)\b(unauthorized|forbidden)\b", text))

def arm_lease(settings: dict[str, str], todo: "Plan", *,
              renew: Callable[..., Any] | None = None) -> str:
    """"""
    from farm.runpod import fleet

    seen = todo.seen
    pod_id = str(seen.pod_id or "")
    if not pod_id:
        raise WorkError(
            "No machine of ours was observed, so there is no deadline to "
            "extend. A lease is held by a machine.")

    if leases.released():

        raise WorkError(
            "This process has released its machines, so nothing was renewed. "
            "The machine ends itself at its own deadline, which is the one "
            "step that still works when the provider refuses every call.")

    token = _token_or_refuse(seen.volume_id, "arming the lease")
    address = names.address_of(pod_id)
    held = (renew or leases.renew)(address, token)
    if not held.answered:
        if _refused_credential(held.said):

            receipts.forget_token(seen.volume_id)
            raise WorkError(
                f"The machine's agent refused the password held for this disk, "
                f"so nothing was renewed and the cached password has been "
                f"dropped. If the machine was set up by something else and "
                f"given a different one, delete {fleet.PASSWORD_FILE} on "
                f"the machine and rent again. The agent said: "
                f"{_said(held.said, token)}")
        raise WorkError(
            f"The machine's own agent was not reached, so its deadline was NOT "
            f"extended -- and deliberately so, because renewing through a "
            f"failure is how thirty minutes becomes overnight. It ends itself "
            f"at its existing deadline. The agent said: "
            f"{_said(held.said, token)}")

    minutes = int(held.remaining // 60)
    said = [f"The machine holds a deadline it ends itself at, now "
            f"{minutes} minute{'' if minutes == 1 else 's'} away."]
    said.append(
        "Its own credential for ending itself was accepted on a read probe."
        if held.credential_accepted else
        "Its own credential for ending itself has not been accepted, so the "
        f"deadline may pass without the machine being able to end itself; watch "
        f"{POD_PAGE} .")
    if held.terminate_proven is None:
        
        said.append("No expiry has been observed to end a machine yet, so the "
                    "switch is untested rather than proven.")
    if held.restarts:
        said.append(f"The renderer on it has restarted {held.restarts} time"
                    f"{'' if held.restarts == 1 else 's'}.")
    if held.degraded:
        said.append(f"Degraded: {', '.join(held.degraded)}.")
    return " ".join(said)

def start_comfy(settings: dict[str, str], todo: "Plan", *,
                account: Any = None, background: bool = True,
                ask: Callable[..., dict[str, Any]] | None = None,
                sleep: Callable[[float], None] | None = None,
                agent_factory: Callable[..., Any] | None = None,
                make_shell: Callable[..., Any] | None = None) -> str:
    """"""
    from farm.runpod import fleet

    seen = todo.seen
    pod_id = str(seen.pod_id or "")
    if not pod_id:
        raise WorkError(
            "No machine of ours was observed, so there is nothing to start a "
            "renderer on.")
    token = _token_or_refuse(seen.volume_id, "starting the renderer")
    address = names.address_of(pod_id)
    settings_held = dict(settings)
    volume_id = str(seen.volume_id or "")
    rest = sleep or time.sleep

    def work(progress: Any) -> dict:
        progress.say("Asking the renderer whether it is already answering")
        try:
            _ask(address, "/object_info", token, ask=ask)
        except fleet.RendererRefused as exc:
            if exc.status in (401, 403):
                receipts.forget_token(volume_id)
                raise WorkError(
                    f"The renderer at {address} is answering and refusing the "
                    f"password held for this disk. Nothing was started. The "
                    f"cached password has been dropped; what refills it is a "
                    f"machine rented onto this disk, so if this one was set up "
                    f"by something else and given a different password, delete "
                    f"{fleet.PASSWORD_FILE} on it and ask again.") from None
        else:
            return {"said": (f"The renderer at {address} was already answering "
                             f"with our credential, so nothing was started.")}

        progress.say("Asking the machine's agent for the renderer")
        try:
            fresh = _renderer_token(settings_held, pod_id,
                                    agent_factory=agent_factory)
        except WorkError:
            raise
        except Exception as exc:  # noqa: BLE001 -- reported, never raised raw
            raise WorkError(
                f"The machine's agent did not hand over a renderer "
                f"credential: {_said(exc, token)}") from None

        if fresh and fresh != token:
            receipts.remember_token(volume_id, fresh)
        probe_with = fresh or token

        progress.allow(fleet.SERVING_BUDGET_SECONDS)
        attempts = max(1, int(fleet.SERVING_BUDGET_SECONDS
                              / fleet.SERVING_POLL_SECONDS))
        trouble = ""
        for turn in range(attempts):
            try:
                _ask(address, "/object_info", probe_with, ask=ask)
            except fleet.RendererRefused as exc:
                trouble = _said(exc, probe_with)
                if exc.status in (401, 403):
                    receipts.forget_token(volume_id)
                    raise WorkError(
                        f"The renderer at {address} opened its port and "
                        f"refuses the password held for this disk. The cached "
                        f"password has been dropped; what refills it is a "
                        f"machine rented onto this disk.") from None
            else:
                return {"said": (
                    f"The renderer at {address} was started and now answers "
                    f"with our credential. It refuses anyone without one, "
                    f"which is checked separately and from outside.")}
            if turn + 1 < attempts:
                waited = int((turn + 1) * fleet.SERVING_POLL_SECONDS)
                progress.say(f"Waiting for the renderer to answer at its "
                             f"address. Still waiting after {waited} seconds.")
                rest(fleet.SERVING_POLL_SECONDS)
        raise WorkError(
            f"The renderer never answered at {address}. "
            + (trouble or "It was started and did not open its port.")
            + f" There is a log on the machine at {fleet.RENDERER_LOG} .")

    return _begin(
        KIND_SERVE, work, steps=3, background=background,
        starting=(f"Starting the renderer on {seen.pod_name or pod_id} has "
                  f"begun. It answers at {address} when it is up, and it "
                  f"refuses anyone without the password."))

def agent_credential() -> str:
    """"""
    import os

    from installer.managed.store import ManagedStore
    from installer.runtime import data_directory

    return ManagedStore(data_directory(dict(os.environ))).agent_credential()

def _renderer_token(settings: dict[str, str], pod_id: str, *,
                    agent_factory: Callable[..., Any] | None = None) -> str:
    """"""
    from installer.managed.agent import Agent

    build = agent_factory or Agent
    return str(build(pod_id, agent_credential()).renderer_credential() or "")

def survey_on_stock(settings: dict[str, str], todo: "Plan", *,
                    account: Any = None,
                    ask: Callable[..., dict[str, Any]] | None = None) -> str:
    """"""
    from farm.runpod import fleet

    account = _account(settings, account)

    wanted = (names.pod_name("stock", todo.seen.host),
              fleet.pod_name(settings))

    try:
        rows = _live_rows(account)
    except BUGS:
        raise
    except Exception as exc:  # noqa: BLE001 -- the reason is the product here
        raise WorkError(
            f"The machines on this account could not be listed, so which of "
            f"them has the disk is not known and nothing was surveyed: "
            f"{_said(exc)} Nothing was proved either way, which is not the "
            f"same as proving nothing can render.") from None
    row = next((dict(one) for name in wanted for one in rows
                if str(one.get("name") or "") == name), None)
    if row is None:

        row = next((dict(one) for one in rows
                    if names.mine(str(one.get("name") or ""), todo.seen.host)),
                   None)
    if row is None:
        raise WorkError(
            "No machine of ours is on the account, so there is no renderer to "
            "prove the recipes against. This is asked on the cheap machine "
            "that already has the disk, before a card is rented.")

    pod_id = str(row.get("id") or "")
    token = _token_or_refuse(todo.seen.volume_id, "surveying the recipes")
    address = names.address_of(pod_id)
    try:
        bank, found = _survey_at(address, token, ask=ask)
    except fleet.RendererRefused as exc:
        if exc.status in (401, 403):
            receipts.forget_token(todo.seen.volume_id)
            raise WorkError(
                f"The renderer on {row.get('name')} refused the password held "
                f"for this disk, so nothing was surveyed. The cached password "
                f"has been dropped; what refills it is a machine rented onto "
                f"this disk.") from None
        raise WorkError(
            f"The renderer on {row.get('name')} at {address} could not be "
            f"asked what it can load: {_said(exc, token)} Nothing was proved "
            f"either way, which is not the same as proving nothing can "
            f"render.") from None

    if not found.measured:

        raise WorkError(
            f"The renderer on {row.get('name')} at {address} was not measured, "
            f"so nothing is known about what it can render"
            + (f": {found.refusal}" if found.refusal else ".")
            + " That is an unanswered question rather than a machine that can "
              "render nothing. Nothing was rented.")

    if found.unbuildable:
        first = "; ".join(f"{rid}: {why}" for rid, why in found.unbuildable[:2])
    else:
        first = ""
    if not found.renderable:
        raise WorkError(
            f"The renderer on {row.get('name')} can render none of the "
            f"{len(bank.recipes)} recipes yet. "
            + " ".join(gap.summary for gap in found.blocking[:3])
            + (f" {first}" if first else "")
            + " Nothing was rented; everything already on the disk stays there.")

    blocked = len(bank.recipes) - len(found.renderable)
    said = [f"Proved on {row.get('name')}, which has the disk and no graphics "
            f"card: {len(found.renderable)} of {len(bank.recipes)} recipes "
            f"build and every node and option they name is offered by the "
            f"renderer there ({', '.join(found.renderable)})."]
    if blocked > 0:
        said.append(f"{blocked} more need something that is not on it yet: "
                    + " ".join(gap.summary for gap in found.blocking[:2]))
    if found.unmeasured:
        said.append(f"{len(found.unmeasured)} question(s) the renderer did not "
                    f"answer are reported as unmeasured rather than counted as "
                    f"failures.")
    return " ".join(said)

def _renderer(address: str, token: str) -> Any:
    """"""
    from farm import comfy

    return comfy.Client(base_url=address, token=token)

def proof_render(settings: dict[str, str], todo: "Plan", *,
                 account: Any = None, background: bool = True,
                 ask: Callable[..., dict[str, Any]] | None = None,
                 client: Callable[[str, str], Any] | None = None,
                 sleep: Callable[[float], None] | None = None) -> str:
    """"""
    from farm import comfy, config, graph, recipes

    seen = todo.seen
    pod_id = str(seen.pod_id or "")
    if not pod_id:
        raise WorkError(
            "No machine of ours was observed, so there is nothing to render "
            "on.")
    token = _token_or_refuse(seen.volume_id, "the proof render")
    address = names.address_of(pod_id)
    frames = Path(config.data_dir()) / "frames"
    if not frames.is_dir():
        raise WorkError(
            f"There is nowhere to put a picture: {frames} is not there. The "
            f"frames directory is its own change and it costs nothing.")
    gpu = seen.pod_gpu
    volume_id = str(seen.volume_id or "")
    settings_held = dict(settings)

    def work(progress: Any) -> dict:
        progress.say("Asking the renderer what it can render")
        bank, found = _survey_at(address, token, ask=ask)
        if not found.measured:

            raise WorkError(
                "The renderer was not measured, so nothing is known about what "
                "it can render and nothing was submitted"
                + (f": {found.refusal}" if found.refusal else "."))
        if not found.renderable:
            raise WorkError(
                "The renderer answers and can render none of the recipes, so "
                "nothing was submitted. "
                + " ".join(gap.summary for gap in found.blocking[:3]))

        chosen = found.renderable[0]
        resolved = recipes.resolve(bank, chosen)
        seed = secrets.randbelow(2 ** 31)
        digest = _digest(chosen, PROOF_PROMPT, seed, PROOF_SIZE, pod_id)
        workflow = graph.build(resolved, prompt=PROOF_PROMPT, seed=seed,
                               width=PROOF_SIZE, height=PROOF_SIZE,
                               request_digest=digest)

        progress.say(f"Rendering one frame with {chosen}")
        progress.allow(RENDER_BUDGET_SECONDS)
        began = time.monotonic()
        with (client or _renderer)(address, token) as talking:

            prompt_id = talking.submit(workflow,
                                       prompt_id=comfy.prompt_id_for(digest))
            held = _await(talking, prompt_id, progress, address, token,
                          sleep=sleep)
            if held.state == comfy.FAILED:
                raise WorkError(
                    f"The renderer took the work and could not finish it: "
                    f"{_said(held.error or 'it did not say why', token)}. The "
                    f"recipe was {chosen}, seed {seed}.")
            if not held.images:
                raise WorkError(
                    f"The renderer reported the work finished and named no "
                    f"picture. The recipe was {chosen}, seed {seed}.")
            raw = talking.download(held.images[0])
        seconds = round(time.monotonic() - began, 1)

        target = frames / f"{_safe(chosen)}-{seed}-{digest[:8]}.png"
        target.write_bytes(raw)
        kind, width, height = _picture(raw)

        receipts.write(
            target, recipe=chosen, prompt=PROOF_PROMPT, seed=seed,
            size=f"{PROOF_SIZE}x{PROOF_SIZE}", pod=pod_id,
            image=_image_on(settings_held, account, seen.pod_name, pod_id),
            gpu=gpu or "a card the account would not name",
            seconds=seconds, bytes=len(raw), digest=digest,
            address=address, volume=volume_id)

        said = (f"Rendered one frame with {chosen} in {seconds:.0f} seconds on "
                f"{gpu or 'the rented card'}, and wrote it to {target.name} "
                f"with a record of the recipe, prompt, seed, size, machine, "
                f"image and card beside it.")
        if kind:
            said += f" It opens as a {kind} {width}x{height}."
        else:
            said += (" It does NOT open as a picture, so what came back is a "
                     "file of the right name and the wrong contents.")
        if resolved.note:
            said += f" {resolved.note}"
        return {"said": said, "frame": str(target), "recipe": chosen,
                "seed": seed, "seconds": seconds}

    return _begin(
        KIND_PROOF, work, steps=2, background=background,
        starting=(f"A proof render has started on {seen.pod_name or pod_id}. "
                  f"It picks a recipe the renderer has said it can actually "
                  f"render, submits one frame, and writes down how it was made "
                  f"-- none of which is recoverable once the machine is gone."))

def _await(client: Any, prompt_id: str, progress: Any, address: str,
           token: str, *, sleep: Callable[[float], None] | None = None) -> Any:
    """"""
    from farm import comfy

    rest = sleep or time.sleep
    attempts = max(1, int(RENDER_BUDGET_SECONDS / RENDER_POLL_SECONDS))
    trouble = ""
    for turn in range(attempts):
        try:
            held = client.poll(prompt_id)
        except BUGS:
            raise
        except Exception as exc:  # noqa: BLE001 -- unanswered is not failed
            trouble = _said(exc, token)
        else:
            trouble = ""
            if held.state != comfy.PENDING:
                return held
        if turn and turn % 12 == 0:
            leases.renew(address, token)
            progress.say(f"Still rendering after "
                         f"{int(turn * RENDER_POLL_SECONDS)} seconds."
                         + (f" The renderer last said: {trouble}"
                            if trouble else ""))
        rest(RENDER_POLL_SECONDS)
    raise WorkError(
        f"The renderer took the work and had not finished it after "
        f"{int(RENDER_BUDGET_SECONDS)} seconds. It may still be going; nothing "
        f"was submitted twice."
        + (f" The last thing asking it produced was: {trouble}"
           if trouble else ""))

def _image_on(settings: dict[str, str], account: Any, pod_name: str,
              pod_id: str) -> str:
    """"""
    try:
        account = _account(settings, account)
        for row in _live_rows(account):
            if str(row.get("id") or "") == pod_id or (
                    pod_name and str(row.get("name") or "") == pod_name):
                running = str(row.get("imageName") or "")
                if running:
                    return running
    except Exception:  # noqa: BLE001 -- a receipt never fails the work
        pass
    return f"{image.pinned()} (asked for; the machine was not re-read)"

def _digest(recipe: str, prompt: str, seed: int, size: int,
            pod_id: str) -> str:
    """"""
    parts = [recipe, prompt, str(seed), str(size), pod_id]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()

def _safe(name: str) -> str:
    """"""
    kept = "".join(one if one.isalnum() else "-" for one in (name or "frame"))
    return "-".join(part for part in kept.split("-") if part)[:40] or "frame"

def _picture(raw: bytes) -> tuple[str, int, int]:
    """"""
    head = raw[:32]
    if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
        return ("PNG",
                int.from_bytes(head[16:20], "big"),
                int.from_bytes(head[20:24], "big"))
    return "", 0, 0

ACTIONS: dict[str, Callable[[dict, Any], str]] = {
    "create_volume": create_volume,
    "rent_pod": rent_pod,
    "stock_disk": stock_disk,
    "arm_lease": arm_lease,
    "start_comfy": start_comfy,
    "survey_on_stock": survey_on_stock,
    "proof_render": proof_render,
}

assert not any(one in ACTIONS for one in ("terminate", "delete_volume",
                                          "destroy", "stop_pod"))
for _id, _fn in ACTIONS.items():
    assert callable(_fn), _id
