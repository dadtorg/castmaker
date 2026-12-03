""""""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Callable, Sequence

from farm.state import lease, names
from farm.state.facts import Verdict

if TYPE_CHECKING:  
    from farm.state.observe import Observation

TRUE, FALSE, UNKNOWN = Verdict.TRUE, Verdict.FALSE, Verdict.UNKNOWN

ANSWERS: tuple[str, ...] = ("D3", "D4", "D5", "D6", "M5", "M6", "M7")

FROM_THE_PROBE: tuple[str, ...] = ("D3", "D4", "D5", "D6", "M5")
ABOUT_THE_DISK: tuple[str, ...] = ("D3", "D4", "D5", "D6")
FROM_THE_AGENT: tuple[str, ...] = ("M6", "M7")

MIN_FILE_BYTES = 1_000_000

WHOLE_AT_PERCENT = 95

SAID_MOUNTED = "castden-mounted"
SAID_USED = "castden-used"
SAID_FILE = "castden-file"
SAID_FILES_DONE = "castden-files-done"

SAID_PASSWORD = "castden-pass"
SAID_GUEST = "castden-guest"

WHOLE = "whole"
SHORT = "short"
PLACEHOLDER = "placeholder"
MISSING = "missing"
FILE_STATES: tuple[str, ...] = (WHOLE, SHORT, PLACEHOLDER, MISSING)

_ROWS_END = "CASTDEN_FILE_LIST"

GUEST_MARKER = "GUEST_MODE"

TOKEN_SETTING = "COMFY_TOKEN"

SECRET_WORDS: tuple[str, ...] = (
    "KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "BEARER")
HIDDEN = "(hidden)"

MIN_REDACTABLE = 4

QUOTED_LINES = 6
LINE_LIMIT = 200

@dataclass(frozen=True)
class _Where:
    """"""

    mount: str
    models: str
    password: str
    guest: str

@dataclass(frozen=True)
class _Lease:
    """"""

    answered: bool
    said: str = ""
    remaining: float | None = None
    accepted: bool | None = None
    proven: bool | None = None

def read(seen: "Observation", settings: dict[str, str], *,
         provider: Any = None,
         shell: Any = None,
         agent: Callable[[str, str], Any] | None = None) -> None:
    """"""

    for one in ANSWERS:
        seen.note(one, UNKNOWN, "the machine has not been asked yet")

    substituted = provider is not None or shell is not None

    try:
        _on_the_machine(seen, settings, provider, shell)
    except Exception as exc:  # noqa: BLE001 -- a sweep that raises is a blank screen

        _all_unknown(seen, _still_open(seen, FROM_THE_PROBE),
                     f"the machine could not be asked: {_short(exc, settings)}")
    try:
        _the_lease(seen, settings, agent, substituted)
    except Exception as exc:  # noqa: BLE001

        _all_unknown(seen, _still_open(seen, FROM_THE_AGENT),
                     f"the machine's agent could not be asked: "
                     f"{_short(exc, settings)}")

def _on_the_machine(seen: "Observation", settings: dict[str, str],
                    provider: Any, shell: Any) -> None:
    if not seen.pod_id:
        _all_unknown(seen, FROM_THE_PROBE,
                     "no machine of ours was observed, so there is nothing "
                     "with the disk mounted to ask")
        return

    where, lost = _where(settings)
    if where is None:
        _all_unknown(seen, FROM_THE_PROBE, lost)
        return

    wanted, refused, trouble = _declared(where.models, settings)
    if trouble:
        _all_unknown(seen, ("D3", "D4"), trouble)
    elif refused:

        _all_unknown(seen, ("D3", "D4"),
                     f"{len(refused)} of the model files this build names "
                     f"cannot be asked about, because a line break in a name "
                     f"would break the list the machine reads "
                     f"({_few(refused)}). That is a pack to fix rather than a "
                     f"fact about the disk, and nothing is claimed about any "
                     f"of the files while one is unmeasurable")

    if shell is None:
        try:
            shell = _agent_onto(seen, settings)
        except Exception as exc:  # noqa: BLE001 -- reported, never raised
            _all_unknown(seen, FROM_THE_PROBE,
                         f"the machine could not be asked about its disk: "
                         f"{_short(exc, settings)}")
            return
    try:
        ran = _survey(shell, wanted, where)
    except Exception as exc:  # noqa: BLE001 -- reported, never raised
        _all_unknown(seen, FROM_THE_PROBE,
                     f"the machine did not answer a read of its disk, so "
                     f"nothing about it is known: {_short(exc, settings)}")
        return

    seen.note("M5", TRUE,
              f"{seen.pod_name or seen.pod_id} answered its own agent over an "
              f"authenticated connection, so a process is running on it")

    mounted = _first(ran, SAID_MOUNTED)
    if mounted == "no":
        _all_unknown(seen, ABOUT_THE_DISK,
                     f"the machine answered and says nothing is mounted "
                     f"at {where.mount}, so nothing about the disk could be "
                     f"measured")
        return
    if mounted != "yes":
        _all_unknown(seen, ABOUT_THE_DISK,
                     f"the machine answered and did not say whether "
                     f"anything is mounted at {where.mount}, so nothing about "
                     f"the disk could be measured. A line that did not arrive "
                     f"is not a disk that is not there")
        return

    _note_password(seen, ran)
    _note_guest(seen, ran)

    if not trouble and not refused:

        measured, gap = _measured(ran, wanted)
        if gap:
            _all_unknown(seen, ("D3", "D4"), gap)
        else:
            _note_files(seen, wanted, measured)
            _note_room(seen, wanted, measured, ran, where)

def _where(settings: dict[str, str]) -> tuple[_Where | None, str]:
    """"""
    try:
        from farm.runpod import fleet

        return _Where(mount=str(fleet.MOUNT),
                      models=str(fleet.MODELS),
                      password=str(fleet.PASSWORD_FILE),
                      guest=f"{fleet.COMFY}/login/{GUEST_MARKER}"), ""
    except Exception as exc:  # noqa: BLE001
        return None, (f"where the machine keeps the disk could not be worked "
                      f"out on this computer, so nothing was asked of it: "
                      f"{_short(exc, settings)}")

class _Answered:
    """"""

    __slots__ = ("out", "code")

    def __init__(self, out: str, code: int = 0) -> None:
        self.out = out
        self.code = code

def _agent_onto(seen: "Observation", settings: dict[str, str]) -> Any:
    """"""
    from installer.managed.agent import Agent

    from farm.state.work import agent_credential

    return Agent(str(seen.pod_id), agent_credential())

def _state_of(have: int, want: int) -> str:
    """"""
    if have <= MIN_FILE_BYTES:
        return PLACEHOLDER if have else MISSING
    if want > 0 and have * 100 < want * WHOLE_AT_PERCENT:
        return SHORT
    return WHOLE

def _survey(agent: Any, wanted: "Sequence[tuple[str, int, str]]",
            where: _Where) -> _Answered:
    """"""
    mount = where.mount.rstrip("/")

    def under(path: str) -> str:
        return path[len(mount) + 1:] if path.startswith(mount + "/") else ""

    asked: list[str] = []
    back: dict[str, str] = {}
    declared: dict[str, int] = {}
    for _name, size, path in wanted:
        relative = under(path)
        if not relative:
            continue
        asked.append(relative)
        back[relative] = path
        declared[path] = int(size)

    login = {under(where.password): "password", under(where.guest): "guest"}
    login.pop("", None)
    asked.extend(login)

    answer = agent.survey(asked)
    said: list[str] = []

    mounted = answer.get("mounted")
    if isinstance(mounted, bool):
        said.append(f"{SAID_MOUNTED} {'yes' if mounted else 'no'}")

    if "used_bytes" in answer:
        used = answer["used_bytes"]
        if isinstance(used, (int, float)) and not isinstance(used, bool) and used >= 0:

            said.append(f"{SAID_USED} {int(used) // 1024}")
        else:
            said.append(f"{SAID_USED} unmeasured")
    reported = 0
    for row in answer.get("files", []):
        if not isinstance(row, dict):
            continue
        name = str(row.get("path") or "")
        size = row.get("bytes")
        sized = isinstance(size, (int, float)) and not isinstance(size, bool)
        which = login.get(name)
        if which == "password":

            said.append(f"{SAID_PASSWORD} " + (
                "present" if sized and int(size) > 0
                else "empty" if sized else "absent"))
            continue
        if which == "guest":
            said.append(f"{SAID_GUEST} " + (
                "present" if row.get("present") else "absent"))
            continue
        path = back.get(name)
        if path is None:
            continue
        if not sized and row.get("present") is not False:

            continue
        have = int(size) if sized else 0
        want = declared.get(path, 0)
        said.append(f"{SAID_FILE} {_state_of(have, want)} {have} {want} {path}")
        reported += 1

    if reported == len(wanted):
        said.append(f"{SAID_FILES_DONE} {reported}")
    return _Answered("\n".join(said) + "\n")

def _declared(models: str, settings: dict[str, str]
              ) -> tuple[tuple[tuple[str, int, str], ...],
                         tuple[str, ...], str]:
    """"""
    rows: list[tuple[str, int, str]] = []
    refused: list[str] = []
    try:
        from farm.runpod import fetch

        known = fetch.catalogue()
        wants = fetch.wanted()
        for want in wants:
            name = str(getattr(want, "filename", "") or "").strip()
            if not name:

                refused.append("a want with no filename")
                continue
            source = known.sources.get(name)
            declared = int(getattr(source, "bytes_expected", 0) or 0)
            path = f"{models}/{want.lands_in}/{name}"
            if not _crosses(path):
                refused.append(name)
                continue
            rows.append((name, max(0, declared), path))
    except Exception as exc:  # noqa: BLE001
        return (), (), (f"what the recipes need could not be worked out on "
                        f"this computer, so nothing was asked of the disk: "
                        f"{_short(exc, settings)}")
    if not rows and not refused:
        return (), (), ("this build names no model files at all, which is a "
                        "fault in the build rather than a fact about the disk")
    return tuple(rows), tuple(refused), ""

def _crosses(path: str) -> bool:
    """"""
    if "\n" in path or "\r" in path:
        return False
    return path.strip() != _ROWS_END

def _measured(ran: Any, wanted: Sequence[tuple[str, int, str]]
              ) -> tuple[dict[str, tuple[str, int, int]], str]:
    """"""
    found = _files(ran)
    if not _told(ran, SAID_FILES_DONE):
        return found, ("the machine stopped part-way through listing the "
                       "model files, and a truncated list looks exactly like "
                       "a disk missing its last few")
    unreported = [name for name, _declared, path in wanted
                  if path not in found]
    if unreported:
        return found, (f"the machine did not report on {len(unreported)} of "
                       f"{len(wanted)} model files ({_few(unreported)}), so "
                       f"what is on the disk is not decided")
    return found, ""

def _note_files(seen: "Observation", wanted: Sequence[tuple[str, int, str]],
                measured: dict[str, tuple[str, int, int]]) -> None:
    """"""
    whole: list[str] = []
    short: list[str] = []
    placeholder: list[str] = []
    absent: list[str] = []
    unreadable: list[str] = []
    for name, _declared, path in wanted:
        state = measured[path][0]
        if state == WHOLE:
            whole.append(name)
        elif state == SHORT:
            short.append(name)
        elif state == PLACEHOLDER:
            placeholder.append(name)
        elif state == MISSING:
            absent.append(name)
        else:
            unreadable.append(name)

    if unreadable:

        seen.note("D4", UNKNOWN,
                  f"the machine answered about {len(unreadable)} of "
                  f"{len(wanted)} model files in words this could not read "
                  f"({_few(unreadable)}), so what is on the disk is not "
                  f"decided")
        return

    if len(whole) == len(wanted):
        seen.note("D4", TRUE,
                  f"all {len(wanted)} model files are on the disk, whole")
        return
    trouble: list[str] = []
    if absent:
        trouble.append(f"{len(absent)} not there ({_few(absent)})")
    if short:
        trouble.append(f"{len(short)} under {WHOLE_AT_PERCENT}% of their "
                       f"declared size ({_few(short)})")
    if placeholder:
        trouble.append(f"{len(placeholder)} under a megabyte, which is a "
                       f"placeholder whatever the manifest claims "
                       f"({_few(placeholder)})")
    seen.note("D4", FALSE,
              f"{len(whole)} of {len(wanted)} model files are whole: "
              + "; ".join(trouble))

def _note_room(seen: "Observation", wanted: Sequence[tuple[str, int, str]],
               measured: dict[str, tuple[str, int, int]], ran: Any,
               where: _Where) -> None:
    """"""
    if not _told(ran, SAID_USED):
        seen.note("D3", UNKNOWN,
                  f"the machine never reported a measurement of {where.mount} "
                  f"at all, so how much room is left is not known and no "
                  f"claim is made about it")
        return
    try:
        used_bytes = int(float(_first(ran, SAID_USED))) * 1024
    except (TypeError, ValueError):
        used_bytes = -1
    if used_bytes < 0:
        seen.note("D3", UNKNOWN,
                  f"`du` on {where.mount} gave no answer, so how much room is "
                  f"left could not be measured and no claim is made about it")
        return

    left = 0
    unsized = 0
    for _name, declared, path in wanted:

        state, have, _want = measured[path]
        if state == WHOLE:
            continue
        if declared <= 0:
            unsized += 1
            continue
        if state == SHORT:
            left += max(0, declared - max(0, have))
        else:
            left += declared

    if seen.volume_gb <= 0:
        seen.note("D3", UNKNOWN,
                  f"the disk holds {_size(used_bytes)}, and how large it was "
                  f"bought is not known, so there is nothing to subtract from")
        return

    quota = int(seen.volume_gb) * 1_000_000_000
    free = max(0, quota - used_bytes)
    caveat = (f"; {unsized} file(s) have no declared size, so this is a lower "
              f"bound" if unsized else "")
    if left <= free:
        seen.note("D3", TRUE,
                  f"{_size(free)} free of {seen.volume_gb} GB, and "
                  f"{_size(left)} still to move{caveat}")
    else:
        seen.note("D3", FALSE,
                  f"{_size(left)} still to move and only {_size(free)} free "
                  f"of the {seen.volume_gb} GB the disk was made at{caveat}")

def _note_password(seen: "Observation", ran: Any) -> None:
    """"""
    said = _first(ran, SAID_PASSWORD)
    if said == "present":

        seen.note("D5", TRUE,
                  "the renderer's password file is there and not empty "
                  "(whether it holds the same word this computer does is not "
                  "asked here)")
    elif said == "absent":
        seen.note("D5", FALSE,
                  "the renderer has no password file, and an unconfigured "
                  "login is not a locked renderer, it is an open one")
    elif said == "empty":
        seen.note("D5", FALSE,
                  "the renderer's password file is there and empty, which the "
                  "renderer reads exactly as no password at all")
    else:
        seen.note("D5", UNKNOWN,
                  "the machine did not say whether a password file is there")

def _note_guest(seen: "Observation", ran: Any) -> None:
    """"""
    said = _first(ran, SAID_GUEST)
    if said == "absent":
        seen.note("D6", TRUE, "no guest-mode marker on the disk")
    elif said == "present":
        seen.note("D6", FALSE,
                  "a guest-mode marker is on the disk, which lets anyone "
                  "through to the renderer. It lives on the volume, so it "
                  "outlives every machine that mounts it")
    else:
        seen.note("D6", UNKNOWN,
                  "the machine did not say whether a guest-mode marker is "
                  "there, and its absence is not something to assume")

def _the_lease(seen: "Observation", settings: dict[str, str],
               agent: Callable[[str, str], Any] | None,
               substituted: bool) -> None:
    """"""
    if not seen.pod_id:
        _all_unknown(seen, FROM_THE_AGENT,
                     "no machine of ours was observed, so there is no agent "
                     "holding a deadline")
        return

    if agent is None and substituted:
        _all_unknown(seen, FROM_THE_AGENT,
                     "the machine and the disk were read through a substituted "
                     "seam, and no way to ask an agent was given with it, so "
                     "no agent was asked. A pod id that did not come from the "
                     "provider still derives an address that answers")
        return

    token = str(settings.get(TOKEN_SETTING) or "").strip()
    if not token:
        _all_unknown(seen, FROM_THE_AGENT,
                     f"{TOKEN_SETTING} is not set, and the machine's agent "
                     f"refuses every request without it, so it was not asked")
        return

    ask = agent if agent is not None else lease.read
    held = _lease_facts(ask(names.address_of(seen.pod_id), token))

    if not held.answered:

        said = _hide(held.said, settings) or "it did not answer"
        if _was_refused(said):

            _all_unknown(seen, FROM_THE_AGENT,
                         f"the machine's agent answered and refused the "
                         f"credential this computer holds, so its deadline is "
                         f"not known. That is a {TOKEN_SETTING} that does not "
                         f"match the machine's, rather than a machine that is "
                         f"down: {said}")
        else:
            _all_unknown(seen, FROM_THE_AGENT,
                         f"the machine's agent gave no answer this could read, "
                         f"so its deadline is not known: {said}")
        return

    if held.remaining is None:
        seen.note("M6", UNKNOWN,
                  "the machine's agent answered and said nothing this could "
                  "read about a deadline, so whether it holds one is not "
                  "known. A field that was not sent is not a deadline that has "
                  "passed")
    elif held.remaining > 0:
        seen.note("M6", TRUE,
                  f"the machine ends itself in {_minutes(held.remaining)} "
                  f"unless it is renewed")
    else:
        seen.note("M6", FALSE,
                  "the machine's deadline has passed and it has not renewed; "
                  "it is ending itself")

    aside = ("and ending it has been proven to work" if held.proven is True
             else "and an end attempt has been REFUSED" if held.proven is False
             else "and whether ending it would work is not proven, because no "
                  "expiry has tested it yet")
    if held.accepted is True:
        seen.note("M7", TRUE,
                  f"the machine's own credential was accepted on a read, "
                  f"{aside}")
    elif held.accepted is False:
        seen.note("M7", FALSE,
                  f"the machine's own credential was refused on a read, so it "
                  f"cannot end itself through the provider, {aside}")
    else:

        seen.note("M7", UNKNOWN,
                  f"the machine's agent answered and did not say whether its "
                  f"own credential was accepted, so nothing is claimed either "
                  f"way, {aside}")

def _lease_facts(answer: Any) -> _Lease:
    """"""
    if isinstance(answer, Mapping):
        return _from_document(answer)
    if getattr(answer, "answered", None) is None:
        return _Lease(answered=False,
                      said="the agent seam returned something this could not "
                           "read")
    if not getattr(answer, "answered", False):
        return _Lease(answered=False, said=str(getattr(answer, "said", "")))

    raw_remaining = getattr(answer, "remaining", 0.0)
    try:
        remaining: float | None = float(raw_remaining)
    except (TypeError, ValueError):
        remaining = None

    if remaining == 0.0:
        remaining = None

    return _Lease(
        answered=True,
        
        accepted=True if getattr(answer, "credential_accepted", False) else None,
        remaining=remaining,
        proven=_tristate(getattr(answer, "terminate_proven", None)),
    )

def _from_document(held: Mapping[str, Any]) -> _Lease:
    """"""
    block = held.get("lease")
    block = block if isinstance(block, Mapping) else {}

    remaining: float | None = None
    if "remaining_seconds" in block:
        try:
            remaining = float(block.get("remaining_seconds"))  # type: ignore[arg-type]
        except (TypeError, ValueError):
            remaining = None

    accepted: bool | None = None
    if "credential_accepted" in block:
        accepted = bool(block.get("credential_accepted"))

    return _Lease(answered=True, remaining=remaining, accepted=accepted,
                  proven=_tristate(block.get("terminate_proven")))

def _tristate(value: Any) -> bool | None:
    """"""
    return value if isinstance(value, bool) else None

def _was_refused(said: str) -> bool:
    """"""
    return "HTTP 401" in said or "HTTP 403" in said

def _first(ran: Any, marker: str) -> str:
    """"""
    for line in _printed(ran).splitlines():
        parts = line.strip().split(None, 1)
        if parts and parts[0] == marker:
            return parts[1].strip() if len(parts) > 1 else ""
    return ""

def _told(ran: Any, marker: str) -> bool:
    """"""
    for line in _printed(ran).splitlines():
        parts = line.strip().split(None, 1)
        if parts and parts[0] == marker:
            return True
    return False

def _files(ran: Any) -> dict[str, tuple[str, int, int]]:
    """"""
    found: dict[str, tuple[str, int, int]] = {}
    for line in _printed(ran).splitlines():
        parts = line.strip().split(None, 4)
        if len(parts) < 5 or parts[0] != SAID_FILE:
            continue
        state, have, want, path = parts[1], parts[2], parts[3], parts[4]
        if state not in FILE_STATES:

            continue
        try:
            found[path] = (state, int(have), int(want))
        except (TypeError, ValueError):

            continue
    return found

def _printed(ran: Any) -> str:
    """"""
    try:
        return str(getattr(ran, "out", "") or "")
    except Exception:  # noqa: BLE001 -- an object whose attribute access raises
        return ""

def _code(ran: Any) -> int | None:
    """"""
    try:
        held = getattr(ran, "code", None)
        return int(held) if held is not None else None
    except (TypeError, ValueError):
        return None

def _hide(text: str, settings: dict[str, str]) -> str:
    """"""
    if not text:
        return ""
    out = str(text)
    for one in _secrets(settings):
        if len(one) < MIN_REDACTABLE:
            if one in out:
                return ""
            continue
        out = out.replace(one, HIDDEN)
    try:
        from farm.runpod import fleet

        out = fleet._scrub(out, *fleet._credentials(settings))
    except Exception:  # noqa: BLE001 -- the wider pass above has already run
        pass
    return out

def _secrets(settings: dict[str, str]) -> tuple[str, ...]:
    """"""
    kept: list[str] = []
    try:
        items = list((settings or {}).items())
    except Exception:  # noqa: BLE001 -- a mapping that will not iterate
        return ()
    for name, value in items:
        try:
            said = str(value or "").strip()
            called = str(name or "").upper()
        except Exception:  # noqa: BLE001
            continue
        if said and any(word in called for word in SECRET_WORDS):
            kept.append(said)

    return tuple(sorted(kept, key=len, reverse=True))

def _all_unknown(seen: "Observation", which: Sequence[str], why: str) -> None:
    for one in which:
        seen.note(one, UNKNOWN, why)

def _still_open(seen: "Observation", which: Sequence[str]) -> tuple[str, ...]:
    """"""
    return tuple(one for one in which if not seen.verdict(one).settled)

def _few(names_: Sequence[str], limit: int = 3) -> str:
    kept = list(names_)[:limit]
    rest = len(names_) - len(kept)
    return ", ".join(kept) + (f" and {rest} more" if rest > 0 else "")

def _one_line(text: str, limit: int = LINE_LIMIT) -> str:
    """"""
    return " ".join(str(text).split())[:limit]

def _size(count: int) -> str:
    """"""
    if count >= 1_000_000_000:
        return f"{count / 1_000_000_000:.1f} GB"
    if count >= 1_000_000:
        return f"{count / 1_000_000:.0f} MB"
    if count >= 1_000:
        return f"{count / 1_000:.0f} KB"
    return f"{int(count)} bytes"

def _minutes(seconds: float) -> str:
    count = int(max(0.0, seconds) // 60)
    if count >= 1:
        return f"{count} minute" if count == 1 else f"{count} minutes"
    return f"{int(max(0.0, seconds))} seconds"

def _short(exc: Exception, settings: dict[str, str]) -> str:
    """"""
    try:
        said = " ".join(str(exc).split())
    except Exception:  # noqa: BLE001 -- an object whose __str__ raises
        return exc.__class__.__name__
    if not said:
        return exc.__class__.__name__
    safe = _hide(said, settings)
    if not safe.strip():
        return exc.__class__.__name__
    return _one_line(safe)
