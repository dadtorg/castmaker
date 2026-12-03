""""""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

class Verdict(str, Enum):
    """"""

    TRUE = "true"
    FALSE = "false"
    UNKNOWN = "unknown"

    @property
    def settled(self) -> bool:
        """"""
        return self is not Verdict.UNKNOWN

class Cost(str, Enum):
    """"""

    FREE = "free"
    
    BYTES = "bytes"
    
    SPENDS = "spends"
    
    DESTROYS = "destroys"

@dataclass(frozen=True)
class Fact:
    """"""

    id: str
    group: str
    
    question: str

    because: str

    needs: tuple[str, ...] = ()

    action: str = ""

    todo: str = ""
    cost: Cost = Cost.FREE
    
    why: dict[str, str] = field(default_factory=dict)

def _f(**kw) -> Fact:
    return Fact(**kw)

COMPUTER = (
    _f(id="C1", group="COMPUTER", action="install_python", cost=Cost.FREE,
       todo="Install Python 3.11 or newer, then start this again.",
       question="Python is 3.11 or newer",
       because="Asked of the interpreter that is answering, never of a version "
               "string on disk: the two disagree on any machine with more than "
               "one Python, and the one that answers is the one that will run."),
    _f(id="C2", group="COMPUTER", needs=("C1",), action="install_deps",
       why={"C1": "an import proves nothing about an interpreter that will not "
                  "be the one running the server"},
       todo="Install the dependencies this build declares.",
       question="every declared dependency imports here",
       because="`pip says installed` is a different claim from `it imports`, "
               "and a native wheel built for another architecture satisfies "
               "the first while failing the second."),
    _f(id="C3", group="COMPUTER", action="install_node",
       todo="Install node and npm.",
       question="node and npm are on PATH, at a supported version",
       because="Only the browser half needs them. The server and the checks "
               "run on Python alone."),
    _f(id="C4", group="COMPUTER", needs=("C3",), action="repair_toolchain",
       why={"C3": "npm is what rebuilds it"},
       todo="Rebuild the browser toolchain for this machine.",
       question="the browser toolchain is present, built for this machine, and "
                "runnable",
       because="A file-sync client replicates node_modules between computers "
               "without the executable bit and with another platform's "
               "compiled packages. Both produce failures that name no cause."),
    _f(id="C5", group="COMPUTER", action="make_runtime_dir",
       todo="Create the runtime directory.",
       question="the runtime directory resolves outside the checkout and takes "
                "a write",
       because="A live database inside a synced folder is three files "
               "replicated independently under locks meaning something to one "
               "kernel only. That combination corrupts databases. Proved by a "
               "real write, never by asking the filesystem's opinion."),
    _f(id="C6", group="COMPUTER", needs=("C5",), action="migrate",
       why={"C5": "the database lives in the runtime directory"},
       todo="Apply the migrations this build ships.",
       question="the library database opens and matches the shipped migrations",
       because="A database whose schema version disagrees with this build is "
               "not a database this build may write to."),
    _f(id="C7", group="COMPUTER", action="fix_env_encoding",
       todo="Rewrite the settings file so every line decodes.",
       question="the settings file decoded whole",
       because="A line that could not be decoded is a line that was dropped, "
               "and every check below is then measuring settings that are not "
               "the ones on disk."),
    _f(id="C8", group="COMPUTER",
       question="no shell export shadows a managed setting",
       because="An exported value outranks the file, silently. A stale key in "
               "a shell profile beats the one the walk just wrote, and the "
               "screen says `Stored.` about the file while the product uses "
               "the other one."),
    _f(id="C9", group="COMPUTER",
       question="this computer owns the configuration, or nobody does",
       because="Two computers writing one synced settings file overwrite each "
               "other's credentials."),
)

ACCOUNT = (
    _f(id="A1", group="ACCOUNT", action="set_runpod_key",
       todo="Set a RunPod API key.",
       question="a RunPod API key is set",
       because="Fail closed: with no key nothing is asked of the provider at "
               "all, rather than asking anyway and reading the refusal as a "
               "network problem."),
    _f(id="A2", group="ACCOUNT", needs=("A1",), action="replace_runpod_key",
       why={"A1": "there is nothing to test the scope of"},
       todo="Replace the RunPod key with one that can read this account.",
       question="the key reads both the GPU catalogue and this account's pods",
       because="One of the two means a scope-limited key. It will pass every "
               "check here and then fail at the moment it is asked to rent."),
    _f(id="A3", group="ACCOUNT", needs=("A2",), action="add_credit",
       why={"A2": "the balance cannot be read without a key that reads the "
                  "account"},
       todo="Add credit to the account.",
       question="the account holds at least $2.00",
       because="Below that a pod stops part-way through provisioning, bills "
               "for what it did, and leaves nothing behind."),

    _f(id="A5", group="ACCOUNT", action="set_civitai_token",
       todo="Set a Civitai token.",
       question="a Civitai token is set",
       because="Four of the five shipped recipes name files behind it. Without "
               "one they never arrive, and the disk finishes stocking with a "
               "gap nothing reports."),
    _f(id="A6", group="ACCOUNT", needs=("A2",),
       why={"A2": "the pod list is an account read"},
       question="no machine of ours belongs to another computer",
       because="Another of your computers may be rendering on it right now. It "
               "is reported so you can see what you are paying for, and never "
               "adopted or ended from here."),
)

DISK = (
    _f(id="D1", group="DISK", needs=("A2", "A3"), action="create_volume",
       cost=Cost.SPENDS,
       why={"A2": "the volume list is an account read",
            "A3": "a volume bills from the moment it exists"},
       todo="Create the castden disk.",
       question="exactly one disk named castden exists",
       because="Two is a refusal, never a guess: choosing wrong sends twenty "
               "gigabytes to the disk nobody is using."),
    _f(id="D2", group="DISK", needs=("D1",),
       why={"D1": "a datacenter is a property of a disk"},
       question="its datacenter is known",
       because="An unreadable datacenter reads as `no constraint` to the "
               "machine search, which then rents a card that cannot see the "
               "disk at all."),
    _f(id="D3", group="DISK", needs=("D2", "M1"), action="free_space",
       why={"D2": "there is nothing to measure yet",
            "M1": "only a machine with the disk mounted can measure it"},
       todo="Free room on the disk.",
       question="the disk has room for what is left to move",
       because="Measured as quota minus usage on the mount. Never with `df`, "
               "which reports the whole storage cluster and waves everything "
               "through."),
    _f(id="D4", group="DISK", needs=("D3", "A5"), action="stock_disk",
       cost=Cost.BYTES,
       why={"D3": "filling a disk with no room fails part-way and keeps the "
                  "bill",
            "A5": "three of the seven files are behind a token"},
       todo="Copy every model the recipes name onto the disk.",
       question="every model file the recipes name is on the disk, whole",
       because="Present is not enough: a file is complete at 95% of its "
               "declared size, and anything under a megabyte is a placeholder "
               "whatever the manifest claims. Measured on the machine, because "
               "this computer cannot see that disk."),
    _f(id="D5", group="DISK", needs=("M1",), action="set_renderer_password",
       why={"M1": "the password file lives on the disk"},
       todo="Write the renderer's password file.",
       question="the renderer's password file is present and not empty",
       because="The renderer refuses to open its port without one. An "
               "unconfigured login is not a locked renderer, it is an open "
               "one."),
    _f(id="D6", group="DISK", needs=("M1",), action="remove_guest_mode",
       why={"M1": "the marker lives on the disk"},
       todo="Remove the guest-mode marker.",
       question="the guest-mode marker is absent",
       because="Its presence lets anyone through. It lives on the volume, so "
               "one stray file outlives every machine that ever mounts it."),
)

MACHINE = (
    _f(id="M1", group="MACHINE", needs=("D1", "D2", "A3"),
       action="rent_pod", cost=Cost.SPENDS,
       why={"D1": "a machine is rented onto a disk",
            "D2": "the card must be in the disk's datacenter",
            "A3": "renting with no credit stops part-way and still bills",
},
       todo="Rent a machine.",
       question="a machine of ours is running",
       because="Found by listing and matching the name, never by asking after "
               "an id: a 404 and a rate-limit are indistinguishable, and one of "
               "them means `it is gone` while the other means `ask again`."),
    _f(id="M2", group="MACHINE", needs=("M1",), action="replace_pod",
       cost=Cost.DESTROYS,
       why={"M1": "there is no machine to inspect"},
       todo="Replace the machine with one that has the disk mounted.",
       question="the machine has the disk actually mounted",
       because="Re-read off the machine after it is made, because the answer "
               "that creates it does not carry the mount. A machine that "
               "mounted nothing looks completely healthy and dies with "
               "everything that was done on it."),
    _f(id="M3", group="MACHINE", needs=("M1",), action="replace_pod",
       cost=Cost.DESTROYS,
       why={"M1": "there is no machine to inspect"},
       todo="Replace the machine with one running the image this build pins.",
       question="it is running the image this build pins",
       because="Sent by digest and read back. A date tag looks immutable and "
               "is not."),
    _f(id="M4", group="MACHINE", needs=("M1",),
       why={"M1": "there is no machine to inspect"},
       question="its card is big enough, priced sanely, and beside the disk",
       because="A disk cannot move, so a card in another datacenter cannot "
               "reach it."),
    _f(id="M5", group="MACHINE", needs=("M1",), action="wait_for_login",
       why={"M1": "there is nothing to log in to",
},
       todo="Wait for the machine to accept a login.",
       question="a command runs on it and its effect is visible",
       because="The effect, never the exit code: a shell that could not start "
               "the thing it was asked to start still exits zero."),
    _f(id="M6", group="MACHINE", needs=("M1",), action="arm_lease",
       why={"M1": "a lease is held by a machine"},
       todo="Give the machine a deadline it will end itself at.",
       question="the machine holds a deadline it will end itself at",
       because="This is the whole answer to a rented machine outliving the "
               "process that rented it. Contact extends the deadline; absence "
               "of contact is denial, never permission."),
    _f(id="M7", group="MACHINE", needs=("M6",),
       why={"M6": "there is no lease to test"},
       question="the machine's own credential was accepted",
       because="A probed read, kept strictly apart from proof that ending it "
               "would work. A field named after the switch once read true on a "
               "machine whose key was refused when it mattered."),
    _f(id="M8", group="MACHINE", needs=("M1",),
       why={"M1": "there is no machine to inspect"},
       question="its container disk is at least 50 GB",
       because="The image alone is over nine gigabytes decompressed."),
)

RENDERER = (
    _f(id="R3c", group="RENDERER", needs=("D4", "M5"), action="survey_on_stock",
       why={"D4": "a graph cannot be proven against files that are not there",
            "M5": "the survey runs on the machine"},
       todo="Check every recipe against a real renderer.",
       question="every recipe builds against a real renderer",
       because="THE STRUCTURAL CHANGE. Proving a graph needs a node table and "
               "a directory listing, not a graphics card. Asked on the cheap "
               "machine that already has the disk, before an expensive one is "
               "ever requested -- because the alternative, discovering a wrong "
               "option value last, destroys a machine that has just been paid "
               "for."),
    _f(id="R1", group="RENDERER", needs=("M1", "D5", "D6"), action="start_comfy",
       why={"M1": "the renderer runs on the machine",
            "D5": "it refuses to open its port without a password",
            "D6": "the marker would open it to anyone"},
       todo="Start the renderer.",
       question="the renderer answers with our credential",
       because="Both the credential and a real user agent are load-bearing: "
               "without the first it is a permanent refusal, without the "
               "second the provider's edge refuses before the renderer ever "
               "sees the request."),
    _f(id="R2", group="RENDERER", needs=("R1",),
       why={"R1": "there is nothing listening to probe"},
       question="the public address refuses anyone without our credential",
       because="Asked from outside, with no credential. Unreachable is "
               "unmeasured rather than safe, and no setting turns this off."),
    _f(id="R3", group="RENDERER", needs=("R1", "R3c"),
       why={"R1": "the node table comes from the renderer",
            "R3c": "the same proof, already passed on the cheap machine"},
       question="every recipe's nodes and options are offered by this renderer",
       because="Including the closed option values, which is where a version "
               "difference actually bites. This replaces a hand-maintained "
               "list that never checked the encoder or the decoder."),
    _f(id="R4", group="RENDERER", needs=("R3",),
       why={"R3": "renderable is what the survey computes"},
       question="at least one recipe can be rendered",
       because="A renderer that can run nothing is not a renderer."),
    _f(id="R5", group="RENDERER", needs=("R4",),
       why={"R4": "there has to be something to choose from"},
       question="the recipe the proof will use is one of them",
       because="Chosen from what is renderable, rather than a hardcoded first "
               "entry that may be the one file that did not arrive."),
    _f(id="R6", group="RENDERER", needs=("R1",),
       why={"R1": "the queue is read from the renderer"},
       question="the queue is moving, or empty",
       because="Reachable is not working. A permanently stuck queue reads as "
               "busy, and a guard that renews on busy renews for ever."),
    _f(id="R7", group="RENDERER", needs=("M6",),
       why={"M6": "the agent reports it"},
       question="nothing on the machine is degraded or restarting",
       because="A renderer that keeps restarting answers every probe and "
               "finishes nothing."),
)

PROOF = (
    _f(id="P1", group="PROOF", needs=("C5",), action="make_frames_dir",
       why={"C5": "frames live in the runtime directory"},
       todo="Create the frames directory.",
       question="the frames directory exists and is writable",
       because="There is nowhere to put a picture. Proved by a write rather "
               "than by asking the filesystem's opinion, because a directory "
               "that reports itself writable and is not is the failure that "
               "only shows up at the end of a render."),
    _f(id="P2", group="PROOF", needs=("P1", "R5"), action="proof_render",
       cost=Cost.BYTES,
       why={"P1": "there is nowhere to write it",
            "R5": "there is nothing that can render it"},
       todo="Render one frame.",
       question="at least one frame has come out of this installation",
       because="A count of files. An unreadable directory counts zero, which "
               "can only under-report."),
    _f(id="P3", group="PROOF", needs=("P2",),
       why={"P2": "there is no frame to describe"},
       question="the newest frame records how it was made",
       because="Recipe, prompt, seed, size, machine, image and seconds. The "
               "one thing in this product legitimately written down, because "
               "none of it is recoverable once the machine is gone."),
    _f(id="P4", group="PROOF", needs=("P2",),
       why={"P2": "there is no frame to open"},
       question="those bytes open as a picture of the size asked for",
       because="A file of the right name and the wrong contents is the failure "
               "a count cannot see."),
)

ALL: tuple[Fact, ...] = COMPUTER + ACCOUNT + DISK + MACHINE + RENDERER + PROOF

GROUPS: tuple[str, ...] = (
    "COMPUTER", "ACCOUNT", "DISK", "MACHINE", "RENDERER", "PROOF")

_BY_ID = {one.id: one for one in ALL}

def by_id(fact_id: str) -> Fact:
    try:
        return _BY_ID[fact_id]
    except KeyError:
        raise KeyError(
            f"{fact_id!r} is not a goal fact. The registry is "
            f"farm/state/facts.py and it is the only place they are named."
        ) from None

def ids() -> tuple[str, ...]:
    return tuple(one.id for one in ALL)

def ordered() -> tuple[Fact, ...]:
    """"""
    done: list[Fact] = []
    seen: set[str] = set()
    marking: set[str] = set()

    def visit(one: Fact) -> None:
        if one.id in seen:
            return
        if one.id in marking:
            raise ValueError(
                f"the goal facts contain a cycle through {one.id!r}; a fact "
                f"cannot be its own precondition")
        marking.add(one.id)
        for need in one.needs:
            visit(by_id(need))
        marking.discard(one.id)
        seen.add(one.id)
        done.append(one)

    for one in ALL:
        visit(one)
    return tuple(done)

def unmet_because(fact_id: str, verdicts: dict[str, Verdict]) -> str:
    """"""
    one = by_id(fact_id)
    for need in one.needs:
        held = verdicts.get(need, Verdict.UNKNOWN)
        if held is Verdict.TRUE:
            continue
        reason = one.why.get(need, "")
        state = "is not known" if held is Verdict.UNKNOWN else "is not true"
        said = f"{need} {state}"
        return f"{said} -- {reason}" if reason else said
    return ""

for _one in ALL:

    if _one.action and not _one.todo:
        raise ValueError(
            f"{_one.id} names the action {_one.action!r} and does not say what "
            f"pressing it does. Add todo=... -- an instruction in the "
            f"imperative, not a restatement of the question, which is a "
            f"predicate and reads as a statement of fact under NEXT.")
    for _need in _one.needs:
        if _need not in _BY_ID:
            raise ValueError(
                f"{_one.id} needs {_need!r}, which is not a fact")
        if not _one.why.get(_need):
            raise ValueError(
                f"{_one.id} needs {_need} and does not say why. Every edge "
                f"carries its reason, or the next reader removes it.")
ordered()
