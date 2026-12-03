""""""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable

from farm.state import names
from farm.state.facts import Verdict

if TYPE_CHECKING:  
    from farm.state.observe import Observation

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

OBJECT_INFO_TIMEOUT_SECONDS = 30.0

ANONYMOUS_TIMEOUT_SECONDS = 20.0

QUEUE_TIMEOUT_SECONDS = 15.0

QUEUE_PAUSE_SECONDS = 2.0

ANSWERS: tuple[str, ...] = ("R1", "R2", "R3", "R4", "R5", "R6", "R7")

NO_TRANSPORT = (
    "this tier was not handed anything to reach the renderer with, so it asked "
    "nothing. Every fake pod id resolves at the provider's wildcard proxy, so "
    "a tier that reached for a client of its own would send a real request "
    "carrying a real password for a machine that may never have existed. A "
    "caller that means to ask passes transport=renderer.network()")

NOTHING_SAID = (
    "the renderer was not asked, and this sweep did not record why. That is a "
    "defect in Castmaker rather than a fact about the machine")

_BEARER = re.compile(r"(?i)\bbearer[ \t]+\S+")

_HEADER_LOW, _HEADER_HIGH = " ", "~"

EVIDENCE_LIMIT = 400

@dataclass(frozen=True)
class Transport:
    """"""

    ask: Callable[..., dict[str, Any]]
    agent: Callable[[str, str], Any]
    pause: Callable[[float], None] = time.sleep

def network() -> Transport:
    """"""
    return Transport(ask=_ask_over_http, agent=_agent_over_http)

def _ask_over_http(address: str, path: str, *, token: str = "",
                   timeout: float = 30.0) -> dict[str, Any]:
    """"""
    from farm.runpod import fleet

    return fleet._ask(address, path, token=token, timeout=timeout)

def _agent_over_http(address: str, token: str) -> Any:
    """"""
    from farm.state import lease

    return lease.read(address, token)

@dataclass(frozen=True)
class _Credential:
    """"""

    value: str = ""
    source: str = ""       
    trouble: str = ""

@dataclass(frozen=True)
class _Probe:
    """"""

    transport: Transport
    address: str
    cred: _Credential = _Credential()
    secrets: tuple[str, ...] = ()

def read(seen: "Observation", settings: dict[str, str], *,
         transport: Transport | None = None) -> None:
    """"""
    try:
        _note_not_ours(seen)
    except Exception:  # noqa: BLE001 -- a sweep never raises
        pass

    if transport is None:
        _all_unknown(seen, NO_TRANSPORT)
        return

    try:
        secrets = _secrets_in(settings)
    except Exception:  # noqa: BLE001
        secrets = ()

    try:
        address, why = _address(seen, settings)
    except Exception as exc:  # noqa: BLE001
        _all_unknown(seen, _safe(
            f"the renderer's address could not be worked out: {exc}", *secrets))
        return
    if not address:
        _all_unknown(seen, why)
        return

    cred = _Credential()
    try:
        cred = _credential(seen, settings)
    except Exception as exc:  # noqa: BLE001
        seen.note("R1", UNKNOWN, _safe(
            f"the renderer's password could not be looked up: {exc}", *secrets))
    if cred.value:
        secrets = secrets + (cred.value,)

    probe = _Probe(transport=transport, address=address, cred=cred,
                   secrets=secrets)

    offer: dict[str, Any] | None = None
    reached = True
    try:
        offer, reached = _r1(seen, probe)
    except Exception as exc:  # noqa: BLE001
        seen.note("R1", UNKNOWN,
                  _safe(f"the renderer could not be asked: {exc}", *secrets))

    try:
        _r2(seen, probe)
    except Exception as exc:  # noqa: BLE001
        seen.note("R2", UNKNOWN,
                  _safe(f"whether the renderer refuses strangers could not be "
                        f"checked: {exc}", *secrets))

    try:
        _survey(seen, probe, offer, settings)
    except Exception as exc:  # noqa: BLE001
        for one in ("R3", "R4", "R5"):
            seen.note(one, UNKNOWN,
                      _safe(f"what this renderer can load could not be judged: "
                            f"{exc}", *secrets))

    try:
        _r6(seen, probe, reached)
    except Exception as exc:  # noqa: BLE001
        seen.note("R6", UNKNOWN,
                  _safe(f"the queue could not be read: {exc}", *secrets))

    try:
        _r7(seen, probe)
    except Exception as exc:  # noqa: BLE001
        seen.note("R7", UNKNOWN,
                  _safe(f"the machine's agent could not be asked: {exc}",
                        *secrets))

def _safe(text: Any, *secrets: str) -> str:
    """"""
    out = str(text)
    forms: list[str] = []
    for one in secrets:
        forms.extend(_forms(one))
    try:
        from farm.runpod import fleet

        out = fleet._scrub(out, *forms)
    except Exception:  # noqa: BLE001 -- a guard that can fail is not a guard
        pass
    try:
        from server import trace

        out = trace.scrub(out)
    except Exception:  # noqa: BLE001
        pass
    try:
        out = _BEARER.sub("Bearer (hidden)", out)
    except Exception:  # noqa: BLE001
        pass
    return _no_pieces(out, frozenset(forms))[:EVIDENCE_LIMIT]

def _forms(secret: str) -> tuple[str, ...]:
    """"""
    said = str(secret or "")
    if not said:
        return ()
    out = [said, said.strip()]
    try:
        out.append(repr(said)[1:-1])
        out.append(repr(said.encode("utf-8", "backslashreplace"))[2:-1])
    except Exception:  # noqa: BLE001
        pass
    out.extend(said.split())
    return tuple(sorted({one for one in out if one}, key=len, reverse=True))

def _no_pieces(text: str, forms: frozenset[str]) -> str:
    """"""
    if not forms:
        return " ".join(text.split())
    kept: list[str] = []
    for word in text.split():
        bare = word.strip("'\"`,.;:()[]{}<>")
        kept.append("(hidden)" if bare and bare in forms else word)
    return " ".join(kept)

def _secrets_in(settings: dict[str, str]) -> tuple[str, ...]:
    """"""
    held: list[str] = []
    try:
        from server import ladder

        for one in ladder.SETTINGS:
            if not getattr(one, "secret", False):
                continue
            value = str(settings.get(getattr(one, "key", ""), "") or "").strip()
            if value:
                held.append(value)
    except Exception:  # noqa: BLE001
        pass
    try:
        from farm import comfy_setup

        typed = str(settings.get(comfy_setup.TOKEN_KEY, "") or "").strip()
        if typed:
            held.append(typed)
    except Exception:  # noqa: BLE001
        pass
    return tuple(sorted(set(held), key=len, reverse=True))

def _address(seen: "Observation", settings: dict[str, str]) -> tuple[str, str]:
    """"""
    if seen.pod_id:
        derived = names.address_of(seen.pod_id)
        if derived:
            return derived, ""

        return "", ("the machine this sweep found reported no usable id, so "
                    "there is no address to ask its renderer at")

    from farm import comfy_setup
    from farm.runpod import fleet

    stored = str(settings.get(comfy_setup.URL_KEY) or "").strip().rstrip("/")
    if not stored:
        return "", ("there is no machine of ours running, so there is no "
                    "renderer to ask")
    behind = fleet.pod_behind(stored)
    if behind:
        return "", (
            f"{comfy_setup.URL_KEY} holds {stored}, which is the address of "
            f"machine {behind} rather than a renderer of your own. That "
            f"address belongs to exactly one machine and answers nothing once "
            f"it ends, so it is not asked. Clear it: a rented renderer's "
            f"address is worked out from the machine that is running now.")
    return stored, ""

def _credential(seen: "Observation", settings: dict[str, str]) -> _Credential:
    """"""
    from farm import comfy_setup

    typed = str(settings.get(comfy_setup.TOKEN_KEY) or "").strip()
    if typed:
        return _checked(typed, "typed", comfy_setup.TOKEN_KEY)
    if not seen.volume_id:
        return _Credential()
    from farm.state import receipts

    cached = str(receipts.recall_token(seen.volume_id) or "").strip()
    if not cached:
        return _Credential()
    return _checked(cached, "cached", comfy_setup.TOKEN_KEY)

def _checked(value: str, source: str, key: str) -> _Credential:
    """"""
    bad = sum(1 for one in value if not _HEADER_LOW <= one <= _HEADER_HIGH)
    if not bad:
        return _Credential(value=value, source=source)
    return _Credential(source=source, trouble=(
        f"a renderer password is held on this computer and {bad} of its "
        f"characters cannot travel in an HTTP header -- a line break, or a "
        f"character from outside plain ASCII, which is what a password file "
        f"with a second line and a quote pasted from a document both hold. It "
        f"was not sent, because the clients that cannot send it report the "
        f"whole header including the password. Retype {key} as one line of "
        f"plain text"))

def _no_password(cred: _Credential, tail: str) -> str:
    """"""
    if cred.trouble:
        return f"{cred.trouble}. Meanwhile {tail}"
    return (f"no renderer password is held on this computer, so {tail}. It "
            f"lives on the disk, which is why D5 is the fact that answers this")

def _forget(seen: "Observation") -> None:
    """"""
    try:
        from farm.state import receipts

        receipts.forget_token(seen.volume_id)
    except Exception:  # noqa: BLE001 -- an observation never raises
        pass

def _all_unknown(seen: "Observation", why: str) -> None:
    for one in ANSWERS:
        seen.note(one, UNKNOWN, str(why or "").strip() or NOTHING_SAID)

def _note_not_ours(seen: "Observation") -> None:
    """"""
    if seen.verdict("R3c") is UNKNOWN:
        seen.note("R3c", UNKNOWN,
                  "answered on the cheap stocking machine, before a card is "
                  "requested; not this tier's question")

def _get(probe: _Probe, path: str, *, token: str,
         timeout: float) -> tuple[dict[str, Any] | None, int, str]:
    """"""
    try:
        body = probe.transport.ask(probe.address, path, token=token,
                                   timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        held = getattr(exc, "status", 0)
        status = held if isinstance(held, int) and not isinstance(held, bool) else 0
        said = _safe(str(exc), *probe.secrets)
        return None, status, (
            said or _safe(f"{probe.address}{path} could not be asked",
                          *probe.secrets))
    if isinstance(body, dict) and body:
        return body, 200, ""
    return None, 200, ("it answered with nothing this build can read, where a "
                       "renderer returns a block of JSON")

def _r1(seen: "Observation", probe: _Probe) -> tuple[dict[str, Any] | None, bool]:
    """"""
    cred = probe.cred
    if not cred.value:

        seen.note("R1", UNKNOWN,
                  _no_password(cred, "the renderer was never asked with one"))
        return None, True

    body, status, said = _get(probe, "/object_info", token=cred.value,
                              timeout=OBJECT_INFO_TIMEOUT_SECONDS)
    if status == 200 and body:
        seen.note("R1", TRUE,
                  f"{probe.address} answered /object_info with {len(body)} "
                  f"node classes, asked with the password this computer holds "
                  f"({len(cred.value)} characters) and a real user agent")
        return body, True
    if status == 200:

        seen.note("R1", UNKNOWN,
                  f"{probe.address} answered the node table request and the "
                  f"answer named no node classes at all, which is not a node "
                  f"table and is not a refusal either: {said}")
        return None, True
    if status == 0:
        seen.note("R1", UNKNOWN,
                  f"the renderer at {probe.address} could not be reached at "
                  f"all, which is not the same as refusing: {said}")
        return None, False
    if status in (401, 403):
        _r1_refused(seen, probe)
        return None, True
    if 200 <= status < 300:
        seen.note("R1", FALSE,
                  f"something is answering at {probe.address} and it is not a "
                  f"renderer: {said}")
        return None, True
    if status < 400:

        seen.note("R1", UNKNOWN,
                  f"{probe.address} answered HTTP {status} to the node table "
                  f"request, which sends the caller somewhere else rather than "
                  f"answering. Nothing reached the renderer, so nothing is "
                  f"claimed about it: {said}")
        return None, True
    seen.note("R1", FALSE, f"{probe.address} answered HTTP {status} to the "
                           f"node table request")
    return None, True

def _r1_refused(seen: "Observation", probe: _Probe) -> None:
    """"""
    cred = probe.cred
    length = len(cred.value)
    if cred.source == "cached":
        _forget(seen)
        seen.note("R1", UNKNOWN,
                  f"{probe.address} refused the password this computer had "
                  f"cached for that disk ({length} characters), so the cache "
                  f"has been dropped rather than believed. The renderer has "
                  f"not yet been asked with the password that is actually on "
                  f"the disk, so nothing is claimed about it: D5 is the fact "
                  f"that reads that file")
        return
    seen.note("R1", FALSE,
              f"{probe.address} refused the password this computer holds "
              f"({length} characters). That happens when the machine was set "
              f"up by something else and given a different one; the one it "
              f"will accept is the first line of the password file on the disk")

def _r2(seen: "Observation", probe: _Probe) -> None:
    """"""
    body, status, said = _get(probe, "/system_stats", token="",
                              timeout=ANONYMOUS_TIMEOUT_SECONDS)

    if status in (401, 403):
        if seen.verdict("R1") is TRUE:
            seen.note("R2", TRUE,
                      f"{probe.address} answered {status} to a request "
                      f"carrying no password, and answered the same address "
                      f"with ours, so the thing turning strangers away is the "
                      f"renderer")
            return

        seen.note("R2", UNKNOWN,
                  f"something in front of {probe.address} answered {status} to "
                  f"a request carrying no password, and nothing has "
                  f"established that a renderer is behind that address at all "
                  f"-- the provider's own edge answers the same {status} for a "
                  f"machine that has ended. R1 has not said yes, so this "
                  f"claims nothing either way")
        return
    if status == 0:

        seen.note("R2", UNKNOWN,
                  f"whether {probe.address} refuses a caller with no password "
                  f"could not be measured, because it could not be reached "
                  f"with no password either: {said}")
        return
    if status == 200 and body:
        _r2_open(seen, probe, body)
        return
    seen.note("R2", UNKNOWN,
              f"{probe.address} answered HTTP {status} to a request carrying "
              f"no password. That is neither a refusal nor a renderer serving "
              f"a stranger -- only a renderer's own answer proves the second, "
              f"and this was not one. Nothing is claimed either way: {said}")

def _r2_open(seen: "Observation", probe: _Probe,
             body: dict[str, Any]) -> None:
    """"""
    served = f"its own status document ({len(body)} fields)"
    if _public(probe.address):
        seen.note("R2", FALSE,
                  f"{probe.address} answered {served} to a request carrying NO "
                  f"password. That address is on the public internet and the "
                  f"machine behind it is a graphics card billing by the hour, "
                  f"so anyone who guesses it can use it. The machine image is "
                  f"meant to ship the login node that closes this")
        return
    seen.note("R2", FALSE,
              f"{probe.address} answered {served} to a request carrying no "
              f"password. It is on this computer rather than the public "
              f"internet, so the exposure is whatever else can reach this "
              f"machine -- but the renderer itself is not asking anybody for a "
              f"password")

def _public(address: str) -> bool:
    """"""
    try:
        import httpx

        from farm import comfy_setup

        host = str(httpx.URL(address).host or "")
        return bool(host) and host.lower() not in comfy_setup.LOOPBACK
    except Exception:  # noqa: BLE001
        return True

def _survey(seen: "Observation", probe: _Probe, offer: dict[str, Any] | None,
            settings: dict[str, str]) -> None:
    """"""
    if not offer:
        for one in ("R3", "R4", "R5"):
            seen.note(one, UNKNOWN,
                      "the renderer did not give up its node table, so no "
                      "recipe was judged against it. R1 says why")
        return

    from farm import comfy_setup, recipes

    offered = comfy_setup.read_offer(offer)
    bank = recipes.load()
    found = comfy_setup.survey_from(offered, bank, url=probe.address)

    waiting: list[Any] = []
    unexplained: list[Any] = []
    for gap in found.blocking:
        held = waiting if _waiting_on_a_token(gap, settings) else unexplained
        held.append(gap)

    _r3(seen, found, tuple(waiting), tuple(unexplained))
    _r4(seen, found, tuple(waiting), tuple(unexplained))
    _r5(seen, bank, found, tuple(waiting), tuple(unexplained))

def _waiting_on_a_token(gap: Any, settings: dict[str, str]) -> bool:
    """"""
    try:
        from farm import comfy_setup

        if gap.want.kind != comfy_setup.FILE:
            return False
        source = gap.source
        if source is None or not getattr(source, "gated", False):
            return False
        key = str(getattr(source, "token_env", "") or "")
        if not key:
            return False
        return not str(settings.get(key) or "").strip()
    except Exception:  # noqa: BLE001 -- an unreadable gap is not a waiting one
        return False

def _r3(seen: "Observation", found: Any, waiting: tuple[Any, ...],
        unexplained: tuple[Any, ...]) -> None:
    if not found.wants:
        said = (f"no recipe in this build produced a graph, so nothing was "
                f"asked of {found.url} and nothing is claimed about it")
        seen.note("R3", UNKNOWN, _and_then(said, _unbuildable_words(found)))
        return

    if not unexplained:

        said = (f"every node and option value the {len(found.built)} recipe(s) "
                f"that build here name is offered by {found.url}")
        notes = []
        if waiting:
            notes.append(
                f"{len(waiting)} file(s) have not been fetched because the "
                f"download needs a token that is not set, which is A5's "
                f"question and D4's measurement rather than a fault here")
        if found.unmeasured:
            notes.append(
                f"{len(found.unmeasured)} value(s) this renderer describes in "
                f"a shape Castmaker does not recognise were left unchecked "
                f"rather than reported missing")
        if found.unbuildable:
            notes.append(_unbuildable_words(found))
        if notes:
            said += " (" + "; ".join(notes) + ")"
        seen.note("R3", TRUE, said)
        return

    by_kind = {kind: len([one for one in unexplained if one.want.kind == kind])
               for kind in _kinds()}
    counted = ", ".join(f"{count} {kind}" for kind, count in by_kind.items()
                        if count)
    said = (f"{len(unexplained)} unsatisfied want(s) ({counted}): "
            + " ".join(one.summary for one in unexplained[:3]))
    if waiting:
        said += (f" A further {len(waiting)} file(s) are waiting on a download "
                 f"token and are not counted here")
    seen.note("R3", FALSE, said)

def _and_then(said: str, more: str) -> str:
    """"""
    return f"{said}. {more}" if more else said

def _unbuildable_words(found: Any) -> str:
    """"""
    if not found.unbuildable:
        return ""
    named = "; ".join(f"{rid}: {why}" for rid, why in found.unbuildable[:2])
    return (f"{len(found.unbuildable)} recipe(s) did not build on this "
            f"computer, which is a fact about this build's own recipe files "
            f"decided before any renderer was asked anything: {named}")

def _kinds() -> tuple[str, ...]:
    from farm import comfy_setup

    return (comfy_setup.NODE, comfy_setup.OPTION, comfy_setup.FILE)

def _r4(seen: "Observation", found: Any, waiting: tuple[Any, ...],
        unexplained: tuple[Any, ...]) -> None:
    renderable = found.renderable
    if renderable:
        seen.note("R4", TRUE,
                  f"{len(renderable)} of {len(found.built)} recipe(s) can be "
                  f"rendered here: {', '.join(renderable)}")
        return
    if not found.built:
        said = (f"no recipe this build ships could be built on this computer, "
                f"so there was nothing to ask {found.url} for")
        seen.note("R4", FALSE, _and_then(said, _unbuildable_words(found)))
        return
    if unexplained:
        seen.note("R4", FALSE,
                  f"{found.url} answered and can render none of the "
                  f"{len(found.built)} recipe(s) that build here: "
                  + " ".join(one.summary for one in unexplained[:2]))
        return
    seen.note("R4", UNKNOWN,
              f"nothing can be rendered on {found.url} yet, and the only thing "
              f"standing in the way is {len(waiting)} file(s) whose download "
              f"needs a token nobody has set. Whether this renderer can load "
              f"them has not been established, because they have not arrived: "
              f"A5 holds the token and D4 measures the files")

def _r5(seen: "Observation", bank: Any, found: Any, waiting: tuple[Any, ...],
        unexplained: tuple[Any, ...]) -> None:
    """"""
    known = sorted(bank.recipes)
    if not known:
        seen.note("R5", FALSE,
                  "this machine knows no recipes, so there is no stack to "
                  "prove anything with")
        return

    renderable = found.renderable
    if not renderable:
        if unexplained or not found.built:
            seen.note("R5", FALSE,
                      "there is nothing renderable to choose a proof recipe "
                      "from")
            return
        seen.note("R5", UNKNOWN,
                  f"there is nothing renderable to choose a proof recipe from "
                  f"yet, and the only thing standing in the way is "
                  f"{len(waiting)} file(s) waiting on a download token. R4 "
                  f"says the same thing about the same files")
        return

    fixed = known[0]
    if fixed in renderable:
        seen.note("R5", TRUE,
                  f"the proof would submit {fixed}, which this renderer can "
                  f"render")
        return
    seen.note("R5", FALSE,
              f"the proof would submit {fixed}, which this renderer cannot "
              f"render, while {renderable[0]} can be. The recipe must be "
              f"chosen from what is renderable rather than from the first "
              f"entry in the bank")

def _r6(seen: "Observation", probe: _Probe, reached: bool) -> None:
    """"""
    cred = probe.cred
    if not cred.value:
        seen.note("R6", UNKNOWN,
                  _no_password(cred, "the queue was never asked for"))
        return
    if not reached:

        seen.note("R6", UNKNOWN,
                  f"{probe.address} could not be reached at all a moment ago, "
                  f"so the queue was not asked for a second time. R1 says what "
                  f"happened")
        return

    first, said = _queue(probe)
    if first is None:
        seen.note("R6", UNKNOWN, f"the queue could not be read: {said}")
        return

    running, pending = first
    if not running and not pending:

        seen.note("R6", TRUE, "the queue is empty")
        return

    probe.transport.pause(QUEUE_PAUSE_SECONDS)
    second, said = _queue(probe)
    if second is None:
        seen.note("R6", UNKNOWN,
                  f"the queue held {_held(running, pending)} and the second "
                  f"look could not be taken, so one sample is all there was "
                  f"and nothing about movement was measured: {said}")
        return

    if second == ((), ()):
        seen.note("R6", TRUE,
                  f"the queue held {_held(running, pending)} and was empty "
                  f"{QUEUE_PAUSE_SECONDS:.0f} seconds later")
        return
    if second != first:
        seen.note("R6", TRUE,
                  f"the queue moved: {_held(running, pending)} became "
                  f"{_held(*second)} in {QUEUE_PAUSE_SECONDS:.0f} seconds")
        return

    seen.note("R6", UNKNOWN,
              f"the queue held exactly {_held(running, pending)} across both "
              f"looks {QUEUE_PAUSE_SECONDS:.0f} seconds apart. That is not "
              f"movement, and one sweep cannot tell a stuck queue from a job "
              f"that takes longer than the pause, so it is not reported as "
              f"working either")

def _queue(probe: _Probe) -> tuple[
        tuple[tuple[str, ...], tuple[str, ...]] | None, str]:
    """"""
    body, status, said = _get(probe, "/queue", token=probe.cred.value,
                              timeout=QUEUE_TIMEOUT_SECONDS)
    if body is None:
        return None, said or f"the renderer answered HTTP {status}"
    running = body.get("queue_running")
    pending = body.get("queue_pending")
    if not isinstance(running, list) or not isinstance(pending, list):
        return None, ("this renderer's /queue does not name what is running "
                      "and what is pending, so there is no signature to "
                      "compare")
    return (tuple(_entry(one) for one in running),
            tuple(_entry(one) for one in pending)), ""

def _entry(one: Any) -> str:
    """"""
    if isinstance(one, (list, tuple)):
        for part in one[:2]:
            if isinstance(part, str) and part.strip():
                return part.strip()
        return str(one[0]) if one else "?"
    if isinstance(one, dict):
        for key in ("prompt_id", "id"):
            held = one.get(key)
            if isinstance(held, str) and held.strip():
                return held.strip()
    return "?"

def _held(running: tuple[str, ...], pending: tuple[str, ...]) -> str:
    if not running and not pending:
        return "nothing"
    return (f"{len(running)} running and {len(pending)} pending")

def _r7(seen: "Observation", probe: _Probe) -> None:
    """"""
    cred = probe.cred
    if not cred.value:
        seen.note("R7", UNKNOWN,
                  _no_password(cred, "the machine's own agent was never asked"))
        return

    try:
        held = probe.transport.agent(probe.address, cred.value)
    except Exception as exc:  # noqa: BLE001
        seen.note("R7", UNKNOWN,
                  _safe(f"the machine's agent could not be asked: {exc}",
                        *probe.secrets))
        return

    if not getattr(held, "answered", False):
        why = _safe(getattr(held, "said", "") or "no reason given",
                    *probe.secrets)
        seen.note("R7", UNKNOWN, f"the machine's agent did not say: {why}")
        return

    degraded = getattr(held, "degraded", ())
    if degraded:
        named = _named(degraded)
        seen.note("R7", FALSE,
                  f"{len(named) or 'some'} model file(s) on the disk read "
                  f"correctly at the start and stall later: "
                  + (", ".join(named[:3]) if named
                     else "the agent named them in a shape this build could "
                          "not read")
                  + ". A render that loads one of them hangs with no error and "
                    "no sign of work")
        return

    restarts = getattr(held, "restarts", 0)
    if restarts:
        seen.note("R7", FALSE,
                  f"the renderer on this machine has restarted "
                  f"{_count(restarts)} time(s). One that keeps restarting "
                  f"answers every probe and finishes nothing")
        return

    seen.note("R7", TRUE,
              "the machine's agent reports no degraded model file and no "
              "renderer restart")

def _named(held: Any) -> tuple[str, ...]:
    """"""
    try:
        return tuple(str(one) for one in held)
    except Exception:  # noqa: BLE001
        return ()

def _count(held: Any) -> str:
    """"""
    try:
        return str(int(held))
    except Exception:  # noqa: BLE001
        return "an unreadable number of"
