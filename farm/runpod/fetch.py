""""""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import signal
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

USER_AGENT = "castden-farm/0.1"

HUGGINGFACE = "huggingface"
CIVITAI = "civitai"
HOSTS = (HUGGINGFACE, CIVITAI)

HOST_ADDRESS = {
    HUGGINGFACE: "https://huggingface.co",
    CIVITAI: "https://civitai.com",
}

TOKEN_ENV = {CIVITAI: "CIVITAI_TOKEN", HUGGINGFACE: "HUGGINGFACE_TOKEN"}

CIVITAI_PAGE = "https://civitai.com/user/account"
HUGGINGFACE_PAGE = "https://huggingface.co/settings/tokens"

LANDS_IN = {
    "unet": "diffusion_models",
    "clip": "text_encoders",
    "vae": "vae",
    "lora": "loras",
}

LOADERS = {
    "unet": (("UNETLoader", "unet_name"),),
    "clip": (("CLIPLoader", "clip_name"),),
    "vae": (("VAELoader", "vae_name"),),
    "lora": (("LoraLoaderModelOnly", "lora_name"), ("LoraLoader", "lora_name")),
}

PART_SUFFIX = ".part"
SIDECAR_SUFFIX = ".castden.json"

VOLUME_MOUNT = "workspace"

SHORT_FLOOR = 0.95

DUD_BYTES = 1_000_000

CHUNK_BYTES = 1 << 20

RETRY_CODES = (400, 408, 429, 500, 502, 503, 504)
ATTEMPTS = 4
BACKOFF_SECONDS = 10
TIMEOUT_SECONDS = 600

PRESENT = "present"
PARTIAL = "partial"
ABSENT = "absent"
UNDERSIZE = "undersize"
OVERSIZE = "oversize"
UNRESOLVED = "unresolved"
REFUSED = "refused"

THERE = "there"
NOT_THERE = "not there"
CANNOT_TELL = "cannot tell"

class FetchError(RuntimeError):
    """"""

SHIPPED: tuple[dict[str, Any], ...] = (
    {"source": HUGGINGFACE, "repo": "Comfy-Org/Krea-2", "revision": "main",
     "file": "diffusion_models/krea2_turbo_fp8_scaled.safetensors",
     "dest": "models/diffusion_models", "bytes": 13_000_000_000},
    {"source": HUGGINGFACE, "repo": "Comfy-Org/Krea-2", "revision": "main",
     "file": "text_encoders/qwen3vl_4b_fp8_scaled.safetensors",
     "dest": "models/text_encoders", "bytes": 4_900_000_000},
    {"source": HUGGINGFACE, "repo": "Comfy-Org/Krea-2", "revision": "main",
     "file": "vae/qwen_image_vae.safetensors",
     "dest": "models/vae", "bytes": 243_000_000},
    {"source": HUGGINGFACE, "repo": "Comfy-Org/Krea-2", "revision": "main",
     "file": "loras/krea2_darkbrush.safetensors",
     "dest": "models/loras", "bytes": 469_291_992},
    {"source": CIVITAI, "version_id": 3107682,
     "file": "DarkestDnDKrea2Raw.safetensors",
     "dest": "models/loras", "bytes": 228_587_736},
)

@dataclass(frozen=True)
class Want:
    """"""

    filename: str
    kind: str
    wanted_by: tuple[str, ...] = ()

    @property
    def lands_in(self) -> str:
        return LANDS_IN[self.kind]

@dataclass(frozen=True)
class Source:
    """"""

    filename: str
    host: str
    url: str
    dest: str
    bytes_expected: int = 0
    exact: bool = False
    sha256: str = ""
    token_env: str = ""
    gated: bool = False
    licence: Mapping[str, Any] | None = None
    version_id: int = 0
    came_from: str = "the shipped catalogue"
    entry: Mapping[str, Any] = field(default_factory=dict)

    @property
    def id_pinned(self) -> bool:
        """"""
        return not self.filename and self.host == CIVITAI and self.version_id > 0

@dataclass(frozen=True)
class Licence:
    """"""

    filename: str
    terms: Mapping[str, Any]
    sentence: str

@dataclass(frozen=True)
class Item:
    """"""

    want: Want
    source: Source | None
    state: str
    have_bytes: int
    path: str
    sentence: str
    remedy: str = ""

    @property
    def filename(self) -> str:
        return self.want.filename or (self.source.filename if self.source else "")

    @property
    def will_move(self) -> bool:
        return self.state in (ABSENT, PARTIAL, UNDERSIZE)

    @property
    def bytes_to_move(self) -> int:
        if not self.will_move or self.source is None:
            return 0
        if self.state == PARTIAL:
            return max(0, self.source.bytes_expected - self.have_bytes)
        return self.source.bytes_expected

@dataclass(frozen=True)
class Space:
    """"""

    known: bool
    free_bytes: int
    needed_bytes: int
    measured_by: str
    sentence: str

    @property
    def enough(self) -> bool:
        """"""
        return (not self.known) or self.free_bytes >= self.needed_bytes

@dataclass(frozen=True)
class Refusal:
    """"""

    filename: str
    why: str
    remedy: str

@dataclass(frozen=True)
class Plan:
    """"""

    items: tuple[Item, ...]
    models_dir: str
    bytes_to_move: int
    refusals: tuple[Refusal, ...]
    licences: tuple[Licence, ...]
    unresolved: tuple[str, ...]
    space: Space
    digest: str
    on_this_machine: bool = True
    quota_bytes: int = 0

    @property
    def moving(self) -> tuple[Item, ...]:
        return tuple(one for one in self.items if one.will_move)

    @property
    def ready(self) -> bool:
        """"""
        return (self.on_this_machine and not self.moving
                and not self.unresolved and not self.refusals)

    @property
    def blocked(self) -> bool:
        """"""
        return bool(self.moving) and (bool(self.refusals) or not self.space.enough)

@dataclass(frozen=True)
class Placed:
    """"""

    filename: str
    bytes_moved: int
    bytes_total: int
    sha256: str
    resumed: bool
    seconds: float
    sentence: str

@dataclass(frozen=True)
class Failure:
    """"""

    filename: str
    why: str
    remedy: str

@dataclass(frozen=True)
class Report:
    """"""

    placed: tuple[Placed, ...] = ()
    already_there: tuple[str, ...] = ()
    unresolved: tuple[str, ...] = ()
    refused: tuple[Refusal, ...] = ()
    failed: tuple[Failure, ...] = ()
    stopped: bool = False
    bytes_moved: int = 0
    seconds: float = 0.0

    @property
    def complete(self) -> bool:
        """"""
        return not (self.unresolved or self.refused or self.failed or self.stopped)

    def as_dict(self) -> dict[str, Any]:
        """"""
        return {
            "placed": [{"file": one.filename, "bytes": one.bytes_moved,
                        "seconds": round(one.seconds, 1), "resumed": one.resumed,
                        "said": one.sentence} for one in self.placed],
            "already_there": list(self.already_there),
            "unresolved": list(self.unresolved),
            "refused": [{"file": one.filename, "why": one.why,
                         "fix": one.remedy} for one in self.refused],
            "failed": [{"file": one.filename, "why": one.why,
                        "fix": one.remedy} for one in self.failed],
            "stopped": self.stopped,
            "bytes_moved": self.bytes_moved,
            "seconds": round(self.seconds, 1),
            "complete": self.complete,
        }

@dataclass(frozen=True)
class Confirmation:
    """"""

    filename: str
    kind: str
    state: str
    node: str
    sentence: str

class Catalogue(Mapping):
    """"""

    def __init__(self, sources: dict[str, Source],
                 refusals: Sequence[Refusal] = ()) -> None:
        self.sources = sources
        self.refusals = tuple(refusals)

    def __getitem__(self, key: str) -> Source:
        return self.sources[key]

    def __iter__(self):
        return iter(self.sources)

    def __len__(self) -> int:
        return len(self.sources)

def wanted(bank: Path | None = None, *,
           packs: Iterable[Path] | None = None) -> tuple[Want, ...]:
    """"""
    from farm import graph, recipes

    loaded = recipes.load(bank=bank, packs=packs)
    by_name: dict[str, tuple[str, list[str]]] = {}

    def note(filename: str, kind: str, recipe_id: str) -> None:
        name = str(filename or "").strip()
        if not name:
            return
        if kind not in LANDS_IN:
            raise FetchError(
                f"{name} was asked for as a {kind!r}, and this build has no "
                f"directory for that. A file goes where its loader reads from, "
                f"and the kinds with a directory are: "
                f"{', '.join(sorted(LANDS_IN))}."
            )
        held = by_name.setdefault(name, (kind, []))
        if recipe_id and recipe_id not in held[1]:
            held[1].append(recipe_id)

    for recipe_id in sorted(loaded.recipes):
        ready = recipes.resolve(loaded, recipe_id)
        note(ready.recipe.base, "unet", recipe_id)
        for adapter, _strength in ready.loras:
            note(adapter, "lora", recipe_id)

    note(graph.CLIP_NAME, "clip", "")
    note(graph.VAE_NAME, "vae", "")

    return tuple(Want(name, kind, tuple(users))
                 for name, (kind, users) in sorted(by_name.items()))

def catalogue(bank: Path | None = None, *,
              packs: Iterable[Path] | None = None) -> Catalogue:
    """"""
    from farm import dropin, recipes

    bank_path = recipes.SHIPPED_BANK if bank is None else Path(bank)
    paths = (sorted(recipes.PACKS_DIR.glob(recipes.PACK_GLOB)) if packs is None
             else [Path(one) for one in packs])

    found: dict[str, Source] = {}
    refusals: list[Refusal] = []
    conflicted: set[str] = set()

    for raw in SHIPPED:
        _admit(found, refusals, conflicted, raw, "the shipped catalogue")

    for path in [bank_path, *paths]:
        if not path.is_file():
            continue
        loaded = dropin.read(path.read_text(encoding="utf-8"))
        for raw in loaded.doc.get("models") or []:
            _admit(found, refusals, conflicted, raw, path.name)

    return Catalogue(found, refusals)

def _admit(found: dict[str, Source], refusals: list[Refusal],
           conflicted: set[str], raw: Mapping[str, Any],
           came_from: str) -> None:
    """"""
    made = _source_from(raw, came_from)
    if isinstance(made, Refusal):
        refusals.append(made)
        return
    key = made.filename or f"{CIVITAI}:{made.version_id}"
    if key in conflicted:
        return
    held = found.get(key)
    if held is not None:

        found.pop(key, None)
        conflicted.add(key)
        refusals.append(Refusal(
            key,
            f"two catalogues name {key}: {held.came_from} and {came_from}. "
            f"They may be different files under one name, and quietly taking "
            f"either would put a model on the disk that nobody picked.",
            f"Remove the entry from one of them, or rename one of the files. "
            f"Nothing for {key} is fetched until they agree.",
        ))
        return
    found[key] = made

def _source_from(raw: Mapping[str, Any], came_from: str) -> Source | Refusal:
    """"""
    host = str(raw.get("source") or "").strip().lower()
    filename = os.path.basename(str(raw.get("file") or "").strip())
    version_id = int(raw.get("version_id") or 0)
    named = filename or (f"{CIVITAI} version {version_id}" if version_id
                         else "an entry naming no file")

    if host not in HOSTS:
        return Refusal(
            named,
            f"{came_from} names {host or 'no host'} as a source, and this build "
            f"fetches from {' and '.join(HOSTS)} only.",
            "Rewrite the entry with one of those two, or put the file on the "
            "renderer yourself.",
        )

    repo_path = str(raw.get("file") or "").strip().lstrip("/")
    if ".." in repo_path.split("/") or repo_path.startswith("\\"):
        return Refusal(named, f"{came_from} carries a file path that climbs out "
                       f"of the repository it names.",
                       "Name the file as it sits inside the repository.")

    dest = _dest_under_models(str(raw.get("dest") or ""))
    if dest is None:
        return Refusal(
            named,
            f"{came_from} wants {named} written to {raw.get('dest')!r}, which "
            f"is not a directory under the renderer's models folder.",
            f"Use one of: {', '.join('models/' + one for one in sorted(set(LANDS_IN.values())))}.",
        )

    sha256 = str(raw.get("sha256") or "").strip().lower()
    if sha256 and (len(sha256) != 64 or not all(c in "0123456789abcdef" for c in sha256)):
        return Refusal(named, f"{came_from} carries something in `sha256` that "
                       f"is not a sha256 digest.",
                       "Remove it, or paste the 64-character digest the host "
                       "publishes.")

    expected = int(raw.get("bytes") or 0)
    if expected <= 0 and not sha256:
        return Refusal(
            named,
            f"{came_from} gives {named} neither a size nor a digest, so there "
            f"would be no way to tell a finished download from a truncated "
            f"one. A one-kilobyte placeholder served under the right name is "
            f"how a whole day was lost once.",
            "Add `bytes` (the file's size) or `sha256` to the entry.",
        )

    if host == HUGGINGFACE:
        repo = str(raw.get("repo") or "").strip().strip("/")
        revision = str(raw.get("revision") or "main").strip().strip("/")
        if not repo or not repo_path:
            return Refusal(named, f"{came_from} names a HuggingFace source with "
                           f"no repository or no file inside it.",
                           "Give the entry both `repo` and `file`.")
        url = (f"{HOST_ADDRESS[HUGGINGFACE]}/{repo}/resolve/{revision}/"
               f"{urllib.parse.quote(repo_path)}")
    else:
        if version_id <= 0:
            return Refusal(named, f"{came_from} names a CivitAI source with no "
                           f"`version_id`.",
                           "A version id is stable and a filename is not, so "
                           "the entry is pinned by id. Add `version_id`.")
        url = f"{HOST_ADDRESS[CIVITAI]}/api/download/models/{version_id}"

    token_env = str(raw.get("token_env") or "").strip() or TOKEN_ENV[host]

    gated = host == CIVITAI or bool(str(raw.get("token_env") or "").strip())

    licence = raw.get("licence") if isinstance(raw.get("licence"), Mapping) else None
    return Source(
        filename=filename, host=host, url=url, dest=dest,
        bytes_expected=expected, exact=bool(raw.get("exact")),
        sha256=sha256, token_env=token_env, gated=gated, licence=licence,
        version_id=version_id, came_from=came_from, entry=dict(raw),
    )

def _dest_under_models(written: str) -> str | None:
    """"""
    text = str(written or "").strip().replace("\\", "/").strip("/")
    if not text:
        return None
    if os.path.isabs(written) or ".." in text.split("/"):
        return None
    if text == "models":
        return None
    if text.startswith("models/"):
        text = text[len("models/"):]
    return text or None

def plan(models_dir: str | Path, *, settings: Mapping[str, str],
         bank: Path | None = None, packs: Iterable[Path] | None = None,
         quota_bytes: int = 0, used_bytes: int = -1, verify: bool = False,
         on_this_machine: bool = True) -> Plan:
    """"""
    root = Path(models_dir)
    if on_this_machine:
        _usable_root(root)

    known = catalogue(bank=bank, packs=packs)
    sources = known.sources
    wants = wanted(bank=bank, packs=packs)
    refusals = list(known.refusals)

    items: list[Item] = []
    for want in wants:
        source = sources.get(want.filename)
        items.append(_look(root, want, source, verify=verify,
                           on_disk=on_this_machine))

    unknown = [one for one in items if one.state == UNRESOLVED]
    if unknown:
        _resolve_pinned(sources, settings)
        items = [_look(root, one.want, sources.get(one.want.filename),
                       verify=verify, on_disk=on_this_machine)
                 if one.state == UNRESOLVED else one for one in items]

    items = [_gate(one, settings) for one in items]
    for one in items:
        if one.state == REFUSED:
            refusals.append(Refusal(one.filename, one.sentence, one.remedy))
        if one.state == OVERSIZE:
            refusals.append(Refusal(one.filename, one.sentence, one.remedy))

    needed = sum(one.bytes_to_move for one in items)
    licences = tuple(
        Licence(one.filename, dict(one.source.licence),
                _licence_sentence(one, one.source))
        for one in items
        if one.source is not None and one.source.licence and one.will_move
    )
    return Plan(
        items=tuple(items),
        models_dir=str(root),
        bytes_to_move=needed,
        refusals=tuple(refusals),
        licences=licences,
        unresolved=tuple(one.filename for one in items if one.state == UNRESOLVED),
        space=_space(root, needed, quota_bytes, used_bytes=used_bytes,
                     on_this_machine=on_this_machine),
        digest=_digest(items),
        on_this_machine=on_this_machine,
        quota_bytes=max(0, int(quota_bytes)),
    )

def _usable_root(root: Path) -> None:
    """"""
    if _looks_like_a_network_volume(root) and not Path("/", VOLUME_MOUNT).is_dir():

        raise FetchError(
            f"{root} is a directory on a rented pod's network volume, and "
            f"/{VOLUME_MOUNT} does not exist on this machine. Deciding what it "
            f"holds from here would be describing somebody else's disk, and "
            f"fetching into it would fill this one. Plan it with "
            f"on_this_machine=False, hand the plan over with plan_document(), "
            f"and let the copy of this file that runs there carry it out."
        )

    try:
        held = root.stat()
    except FileNotFoundError:
        return
    except OSError as exc:
        raise FetchError(
            f"the renderer's models directory at {root} cannot be read: "
            f"{exc.strerror or exc}. Point Castmaker at the folder ComfyUI reads "
            f"models from, or fix the permissions on that one."
        ) from exc

    if not root.is_dir():
        raise FetchError(
            f"{root} is a file, and it is where the renderer's models folder "
            f"should be. Nothing was read and nothing was changed. Point "
            f"Castmaker at the folder ComfyUI reads models from."
        )
    del held

    try:
        with os.scandir(root) as entries:
            next(iter(entries), None)
    except OSError as exc:
        raise FetchError(
            f"the renderer's models directory at {root} cannot be listed: "
            f"{exc.strerror or exc}. Until that is fixed there is no way to "
            f"tell a file that is missing from one this process may not see, "
            f"so nothing is fetched."
        ) from exc

def _look(root: Path, want: Want, source: Source | None, *,
          verify: bool, on_disk: bool = True) -> Item:
    """"""
    if source is None:
        users = ", ".join(want.wanted_by) or "the render graph"
        return Item(
            want, None, UNRESOLVED, 0, "",
            f"Nothing in this build knows where to get {want.filename}. "
            f"It is named by: {users}.",
            f"Put the file in the renderer's {want.lands_in} folder yourself, "
            f"or add a pack naming a source for it. Renders that do not use it "
            f"are unaffected.",
        )

    if source.dest != want.lands_in:

        reader = LOADERS.get(want.kind, (("the node that loads it", ""),))[0][0]
        return Item(
            want, source, REFUSED, 0, str(root / source.dest / want.filename),
            f"{source.came_from} sends {want.filename} to the renderer's "
            f"{source.dest} folder, and {reader} reads {want.lands_in}. A "
            f"model in the wrong one downloads perfectly and is then offered "
            f"to nothing, so the render stops on a file that is already "
            f"there.",
            f"Set `dest` to models/{want.lands_in} on that entry. Nothing is "
            f"fetched for {want.filename} until the entry says where the file "
            f"goes.",
        )

    where = root / source.dest / want.filename
    if not on_disk:
        return Item(
            want, source, ABSENT, 0, str(where),
            f"{want.filename} comes from {source.host} into the renderer's "
            f"{source.dest} folder, {_human(source.bytes_expected)}. Whether "
            f"it is already there is decided on that machine, by the copy of "
            f"this that runs on it.")

    part = where.with_name(where.name + PART_SUFFIX)
    try:
        have = where.stat().st_size if where.is_file() else 0
        held = part.stat().st_size if part.is_file() else 0
    except OSError as exc:
        raise FetchError(
            f"{where} cannot be read: {exc.strerror or exc}. That is a fault in "
            f"the machine rather than a missing model, and nothing is fetched "
            f"until it is fixed."
        ) from exc

    size = _human(source.bytes_expected)
    if have and _is_complete(have, where, source, verify=verify):
        return Item(want, source, PRESENT, have, str(where),
                    f"{want.filename} is already on this machine "
                    f"({_human(have)}).")

    if (have and source.exact and source.bytes_expected > 0
            and have > source.bytes_expected):

        return Item(
            want, source, OVERSIZE, have, str(where),
            f"{want.filename} is on this machine at {_human(have)}, larger "
            f"than the {size} this build expects. It is either somebody "
            f"else's file or a different build of the same model.",
            f"Nothing here will touch it. Move it out of "
            f"{source.dest} yourself if you want this build's copy instead.",
        )

    if have:
        return Item(
            want, source, UNDERSIZE, have, str(where),
            _why_it_is_not_the_file(want.filename, have, source),
            f"It will be deleted and fetched again. Nothing else in "
            f"{source.dest} is touched.",
        )

    if held:
        return Item(
            want, source, PARTIAL, held, str(where),
            f"{want.filename} is part way here: {_human(held)} of {size}. "
            f"This continues from there rather than starting over.")

    return Item(want, source, ABSENT, 0, str(where),
                f"{want.filename} has to be fetched: {size} from "
                f"{source.host}, into {source.dest}.")

def _why_it_is_not_the_file(name: str, have: int, source: Source) -> str:
    """"""
    if source.bytes_expected > 0 and have < source.bytes_expected:
        return (f"{name} is on this machine at {_human(have)}, well under the "
                f"{_human(source.bytes_expected)} it should be. That is what a "
                f"refused download looks like when it lands as a file, and it "
                f"loads without rendering anything.")
    if source.bytes_expected > 0:
        return (f"{name} is on this machine at {_human(have)}, which is the "
                f"length it should be, and its contents are not the file the "
                f"catalogue publishes a digest for. Right length and wrong "
                f"bytes is the one kind of broken model that loads.")
    return (f"{name} is on this machine at {_human(have)} and its contents do "
            f"not match the digest the catalogue publishes. Nothing says how "
            f"large it should be, so the digest is the whole of the test.")

def _is_complete(have: int, where: Path, source: Source, *, verify: bool) -> bool:
    """"""
    if have < DUD_BYTES and source.bytes_expected >= DUD_BYTES:
        return False
    recorded = _sidecar_read(where)
    digest = source.sha256 or str(recorded.get("sha256") or "")
    if digest and verify:
        return _digest_of_file(where) == digest

    written = recorded.get("bytes")
    if isinstance(written, int) and not isinstance(written, bool) and written == have:

        return True
    if source.bytes_expected <= 0:

        return bool(digest) and _digest_of_file(where) == digest
    if source.exact:
        return have == source.bytes_expected
    return have >= int(source.bytes_expected * SHORT_FLOOR)

def _gate(item: Item, settings: Mapping[str, str]) -> Item:
    """"""
    if not item.will_move or item.source is None:
        return item
    source = item.source
    if not source.gated:
        return item
    token = str(settings.get(source.token_env, "") or "").strip()
    if token:
        return item
    page = CIVITAI_PAGE if source.host == CIVITAI else HUGGINGFACE_PAGE
    reason = (
        f"{item.filename} comes from {source.host}, which will not serve it "
        f"without a token. {source.host.title()} answers some tokenless "
        f"requests with a login page rather than a refusal, and that page "
        f"lands on the disk as a corrupt model file, so this refuses instead "
        f"of finding out."
        if source.host == CIVITAI else
        f"{item.filename} comes from a gated repository on {source.host}, "
        f"which refuses an anonymous download."
    )
    return Item(item.want, source, REFUSED, item.have_bytes, item.path, reason,
                f"Set {source.token_env} on the Stocked step. Create one at "
                f"{page}. Nothing is fetched for this file until it is set.")

def _resolve_pinned(sources: dict[str, Source], settings: Mapping[str, str]) -> None:
    """"""
    pinned = [one for one in list(sources.values()) if one.id_pinned]
    for source in pinned:
        token = str(settings.get(source.token_env, "") or "").strip()
        if not token:
            continue
        try:
            answer = _ask_json(
                f"{HOST_ADDRESS[CIVITAI]}/api/v1/model-versions/{source.version_id}",
                token=token)
        except FetchError:
            continue
        files = answer.get("files") if isinstance(answer, Mapping) else None
        chosen = None
        for one in files or []:
            if isinstance(one, Mapping) and str(one.get("name") or "").strip():
                chosen = one
                break
        if chosen is None:
            continue
        name = os.path.basename(str(chosen.get("name")).strip())

        published = chosen.get("hashes")
        hashes: Mapping[str, Any] = (published
                                     if isinstance(published, Mapping) else {})
        size_kb = float(chosen.get("sizeKB") or 0.0)
        resolved = Source(
            filename=name, host=source.host, url=source.url, dest=source.dest,
            bytes_expected=int(round(size_kb * 1024)),
            exact=False,
            sha256=str(hashes.get("SHA256") or "").strip().lower(),
            token_env=source.token_env, gated=source.gated,
            licence=source.licence, version_id=source.version_id,
            came_from=source.came_from, entry=source.entry,
        )
        if resolved.filename and resolved.filename not in sources:
            sources[resolved.filename] = resolved

def _licence_sentence(item: Item, source: Source) -> str:
    """"""
    terms = dict(source.licence or {})
    said = ", ".join(f"{key.replace('_', ' ')}: {value}"
                     for key, value in sorted(terms.items())
                     if not key.startswith("_"))
    return (f"{item.filename} carries terms from {source.came_from}: "
            f"{said or 'a licence block with nothing in it'}. Better read now "
            f"than after you ship.")

def _space(root: Path, needed: int, quota_bytes: int, *,
           used_bytes: int = -1, on_this_machine: bool = True) -> Space:
    """"""
    quota = max(0, int(quota_bytes))
    if quota > 0:
        used = int(used_bytes)
        if used < 0 and on_this_machine:

            used = _used_bytes(_volume_root(root))
        if used >= 0:
            free = max(0, quota - used)
            return Space(
                True, free, needed, "a volume size and a measurement of it",
                f"The volume holds {_human(quota)} and {_human(used)} of it is "
                f"in use, so {_human(free)} is free. This run wants "
                f"{_human(needed)}.")
        if needed > quota:

            return Space(
                True, quota, needed,
                "the volume size alone, with nothing known about its contents",
                f"This run wants {_human(needed)} and the whole volume is "
                f"{_human(quota)}, so it cannot fit even on an empty one.")
        return Space(
            False, 0, needed,
            "the volume size alone, with nothing known about its contents",
            f"This run wants {_human(needed)} and the volume is "
            f"{_human(quota)}, which is large enough only if little of it is "
            f"in use. Nothing has measured that from here, so no claim is "
            f"made about the room left on it.")
    if not on_this_machine:
        return Space(
            False, 0, needed, "nothing",
            f"This run wants {_human(needed)}. The disk it goes on belongs to "
            f"another machine and nobody has said how large it is, so no "
            f"claim is made about the room on it.")
    if _looks_like_a_network_volume(root):

        return Space(
            False, 0, needed, "nothing",
            f"This run wants {_human(needed)}. How much room the volume has is "
            f"not something the filesystem can be asked here -- it reports the "
            f"whole storage cluster rather than this volume's own size -- so "
            f"no claim is made about it.")
    try:
        usage = shutil.disk_usage(_nearest_existing(root))
    except OSError:
        return Space(False, 0, needed, "nothing",
                     f"How much room this machine has could not be read. This "
                     f"run wants {_human(needed)}.")
    return Space(
        True, usage.free, needed, "the filesystem",
        f"{_human(usage.free)} free where the models go. This run wants "
        f"{_human(needed)}.")

def _volume_root(root: Path) -> Path:
    """"""
    if _looks_like_a_network_volume(root):
        mount = Path("/", VOLUME_MOUNT)
        if mount.is_dir():
            return mount
    return Path(root)

def _nearest_existing(root: Path) -> Path:
    """"""
    here = Path(root)
    while not here.exists():
        parent = here.parent
        if parent == here:
            break
        here = parent
    return here

def _looks_like_a_network_volume(root: Path) -> bool:
    """"""
    try:
        parts = Path(root).resolve().parts
    except OSError:
        return False
    return len(parts) > 1 and parts[1] == VOLUME_MOUNT

def _used_bytes(root: Path) -> int:
    total = 0
    for here, _dirs, files in os.walk(root):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(here, name))
            except OSError:
                continue
    return total

def _digest(items: Sequence[Item]) -> str:
    """"""
    parts: list[str] = []
    for one in sorted(items, key=lambda i: i.filename):
        if not one.will_move or one.source is None:
            continue
        parts.append("\x1e".join([one.filename, one.source.url, one.source.dest,
                                  str(one.source.bytes_expected),
                                  one.source.sha256]))
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()

def plan_document(ready: Plan) -> dict[str, Any]:
    """"""
    return {
        "kind": "fetch_plan",
        "format": 1,
        "digest": ready.digest,
        "bytes_to_move": ready.bytes_to_move,

        "quota_bytes": ready.quota_bytes,
        "items": [{
            "file": one.filename,
            "kind": one.want.kind,
            "dest": one.source.dest,
            "url": one.source.url,
            "host": one.source.host,
            "bytes": one.source.bytes_expected,
            "exact": one.source.exact,
            "sha256": one.source.sha256,
            "token_env": one.source.token_env if one.source.gated else "",
        } for one in ready.moving if one.source is not None],
    }

def plan_from(doc: Mapping[str, Any], *, models_dir: str | Path,
              quota_bytes: int = -1) -> Plan:
    """"""
    if str(doc.get("kind") or "") != "fetch_plan":
        raise FetchError(
            "that file is not a fetch plan. A plan is written by the server "
            "that decided it; this is the copy that carries it out.")
    root = Path(models_dir)
    _usable_root(root)
    items: list[Item] = []
    for raw in _entries(doc):
        name = os.path.basename(str(raw.get("file") or "").strip())
        kind = str(raw.get("kind") or "lora")
        dest = _dest_under_models(str(raw.get("dest") or ""))
        host = str(raw.get("host") or "")
        if not name or dest is None or host not in HOSTS or kind not in LANDS_IN:
            raise FetchError(
                f"the plan has an entry this build cannot carry out: "
                f"{raw.get('file')!r} into {raw.get('dest')!r} from "
                f"{raw.get('host')!r}. Nothing was fetched.")

        carried = str(raw.get("token_env") or "").strip()
        source = Source(
            filename=name, host=host, url=str(raw.get("url") or ""), dest=dest,
            bytes_expected=_whole(raw.get("bytes"), called="bytes", of=name),
            exact=bool(raw.get("exact")),
            sha256=str(raw.get("sha256") or "").lower(),
            token_env=carried or TOKEN_ENV.get(host, ""),
            gated=host == CIVITAI or bool(carried),
            came_from="the plan this machine was handed",
        )
        want = Want(name, kind, ())
        items.append(_look(root, want, source, verify=False))

    quota = (_whole(doc.get("quota_bytes"), called="quota_bytes",
                    of="the volume") if quota_bytes < 0 else quota_bytes)
    quota = max(0, quota)
    needed = sum(one.bytes_to_move for one in items)

    return Plan(items=tuple(items), models_dir=str(root),
                bytes_to_move=needed,
                refusals=tuple(Refusal(one.filename, one.sentence, one.remedy)
                               for one in items
                               if one.state in (REFUSED, OVERSIZE)),
                licences=(), unresolved=(),
                space=_space(root, needed, quota),
                digest=str(doc.get("digest") or ""),
                quota_bytes=quota)

def _entries(doc: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """"""
    carried = doc.get("items")
    if carried is None:
        return []
    if isinstance(carried, (str, bytes)) or not isinstance(carried, Sequence):
        raise FetchError(
            "the plan's list of files is not a list. Nothing was fetched.")
    for one in carried:
        if not isinstance(one, Mapping):

            raise FetchError(
                f"the plan lists a {type(one).__name__} where an entry naming "
                f"a file should be. Nothing was fetched.")
    return list(carried)

def _whole(value: Any, *, called: str, of: str) -> int:
    """"""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        raise FetchError(
            f"the plan gives `{called}` for {of} as {value!r}, which is not a "
            f"number of bytes. Nothing was fetched.") from None

def run(ready: Plan, *, settings: Mapping[str, str], progress: Any = None,
        stop: threading.Event | None = None, verify: bool = False,
        events: Callable[[dict[str, Any]], None] | None = None) -> Report:
    """"""
    started = time.monotonic()
    placed: list[Placed] = []
    failed: list[Failure] = []
    already = [one.filename for one in ready.items if one.state == PRESENT]
    moving = ready.moving
    was_stopped = False

    if not ready.on_this_machine:

        raise FetchError(
            f"this plan is for the models directory at {ready.models_dir} on "
            f"another machine, and running it here would put those files on "
            f"this one. Send it over with plan_document() and let the copy of "
            f"this file that runs there carry it out, or hand the operator "
            f"instructions() if that machine is theirs to stock by hand.")

    if moving and ready.space.known and not ready.space.enough:

        _say(progress, ready.space.sentence)
        _emit(events, {"event": "no_room", "free_bytes": ready.space.free_bytes,
                       "needed_bytes": ready.space.needed_bytes,
                       "measured_by": ready.space.measured_by})
        short = Refusal(
            "the volume", ready.space.sentence,
            f"Nothing was fetched and nothing was deleted. Make room where "
            f"{ready.models_dir} lives, or rent a larger volume, and run this "
            f"again; whatever is already there will be kept.")
        return Report(
            placed=(), already_there=tuple(already),
            unresolved=ready.unresolved,
            refused=ready.refusals + (short,), failed=(), stopped=False,
            bytes_moved=0, seconds=time.monotonic() - started)

    if verify:
        for one in ready.items:
            if stop is not None and stop.is_set():

                was_stopped = True
                break
            if one.state != PRESENT or one.source is None:
                continue
            recorded = _sidecar_read(Path(one.path))
            digest = one.source.sha256 or str(recorded.get("sha256") or "")
            if not digest:
                continue
            _say(progress, f"Checking {one.filename} is intact")
            if _digest_of_file(Path(one.path)) != digest:
                already = [name for name in already if name != one.filename]
                failed.append(Failure(
                    one.filename,
                    f"{one.filename} is on the disk but its contents no longer "
                    f"match what was recorded when it arrived.",
                    f"Delete it from {one.source.dest} and run this again; it "
                    f"will be fetched fresh."))

    for index, item in enumerate(moving, 1):
        if stop is not None and stop.is_set():
            was_stopped = True
            break
        if item.source is None:
            continue
        _say(progress, f"Fetching {item.filename} ({index} of {len(moving)}), "
                       f"{_human(item.source.bytes_expected)}")
        _emit(events, {"event": "start", "file": item.filename,
                       "index": index, "of": len(moving),
                       "bytes_expected": item.source.bytes_expected,
                       "resuming_at": item.have_bytes})
        try:
            done = _pull(item, settings=settings, stop=stop, progress=progress,
                         events=events, index=index, of=len(moving))
        except _Stopped:
            was_stopped = True
            _emit(events, {"event": "stopped", "file": item.filename})
            break
        except FetchError as exc:
            failed.append(Failure(item.filename, str(exc), _remedy_for(item)))
            _emit(events, {"event": "failed", "file": item.filename,
                           "why": str(exc)})
            continue
        except OSError as exc:

            why = (f"{item.filename} could not be written into "
                   f"{item.source.dest}: {exc.strerror or exc}.")
            failed.append(Failure(
                item.filename, why,
                "Check there is room on the disk the renderer reads models "
                "from, and that this process may write to it."))
            _emit(events, {"event": "failed", "file": item.filename,
                           "why": why})
            continue
        placed.append(done)
        _emit(events, {"event": "placed", "file": done.filename,
                       "bytes_moved": done.bytes_moved,
                       "seconds": round(done.seconds, 1),
                       "resumed": done.resumed})
        if progress is not None and hasattr(progress, "finished_step"):
            progress.finished_step()

    return Report(
        placed=tuple(placed),
        already_there=tuple(already),
        unresolved=ready.unresolved,
        refused=ready.refusals,
        failed=tuple(failed),
        stopped=was_stopped,
        bytes_moved=sum(one.bytes_moved for one in placed),
        seconds=time.monotonic() - started,
    )

class _Stopped(Exception):
    """"""

class _StripAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        made = super().redirect_request(req, fp, code, msg, headers, newurl)
        if made is not None and _host_of(newurl) != _host_of(req.full_url):
            made.remove_header("Authorization")
        return made

def _host_of(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc.lower()

@dataclass(frozen=True)
class Reach:
    """"""

    why: str = ""
    certain: bool = False

def reach(source: Source, token: str = "", *,
          timeout: float = 6.0) -> Reach:
    """"""
    if source.gated and not token:
        return Reach(
            f"no {source.token_env} is set, and this file is behind one",
            certain=True)
    request = urllib.request.Request(source.url)

    request.add_header("User-Agent", USER_AGENT)
    request.add_header("Range", "bytes=0-0")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout):
            return Reach()
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            return Reach()    
        if exc.code in (401, 403):
            return Reach(
                f"the {source.token_env or 'account'} was refused"
                f" by {source.host}", certain=True)
        if exc.code == 404:
            return Reach("the source no longer has this file", certain=True)
        if exc.code == 416:
            return Reach()    

        return Reach(f"the source answered HTTP {exc.code}")
    except urllib.error.URLError as exc:
        return Reach(f"could not be reached: {exc.reason}")
    except (TimeoutError, OSError) as exc:
        return Reach(f"could not be reached: {exc}")

def reachable(source: Source, token: str = "", *, timeout: float = 6.0) -> str:
    """"""
    return reach(source, token, timeout=timeout).why

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201, D102
        return None

def _opener() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(_StripAuthOnRedirect)

def _pull(item: Item, *, settings: Mapping[str, str],
          stop: threading.Event | None, progress: Any,
          events: Callable[[dict[str, Any]], None] | None,
          index: int, of: int) -> Placed:
    """"""
    source = item.source
    assert source is not None
    where = Path(item.path)
    part = where.with_name(where.name + PART_SUFFIX)
    where.parent.mkdir(parents=True, exist_ok=True)

    if item.state == UNDERSIZE:

        _say(progress, f"Removing the {_human(item.have_bytes)} stub of "
                       f"{item.filename} and fetching it again")
        _emit(events, {"event": "deleted_stub", "file": item.filename,
                       "bytes": item.have_bytes})
        where.unlink(missing_ok=True)

    token = ""
    if source.gated:
        token = str(settings.get(source.token_env, "") or "").strip()
        if not token:
            raise FetchError(
                f"{source.token_env} is not set, and {source.host} will not "
                f"serve {item.filename} without it.")

    started = time.monotonic()
    last = ""
    for attempt in range(1, ATTEMPTS + 1):
        have = part.stat().st_size if part.is_file() else 0
        try:
            moved, digest, resumed = _stream(
                source, part, have, token=token, stop=stop, progress=progress,
                events=events, item=item, index=index, of=of)
        except _Stopped:
            raise
        except FetchError as exc:
            last = str(exc)
            if not _worth_retrying(exc):
                raise
        else:
            total = part.stat().st_size
            trouble, keep = _why_not_finished(total, digest, source)
            if trouble is None:
                _sidecar_write(where, source, total, digest)
                os.replace(part, where)
                seconds = time.monotonic() - started
                return Placed(
                    filename=item.filename, bytes_moved=moved, bytes_total=total,
                    sha256=digest, resumed=resumed, seconds=seconds,
                    sentence=_placed_sentence(item.filename, moved, total,
                                              resumed, seconds))
            if not keep:

                part.unlink(missing_ok=True)
                raise FetchError(trouble)

            last = trouble
        if attempt < ATTEMPTS:
            _say(progress, f"{item.filename} did not come through; trying again "
                           f"({attempt + 1} of {ATTEMPTS})")
            if _waited(stop, BACKOFF_SECONDS * attempt):
                raise _Stopped()
    raise FetchError(
        f"{item.filename} did not come through after {ATTEMPTS} attempts. "
        f"The last thing that happened was: {last}")

def _worth_retrying(exc: FetchError) -> bool:
    return getattr(exc, "transient", False) is True

def _waited(stop: threading.Event | None, seconds: int) -> bool:
    """"""
    if stop is None:
        time.sleep(seconds)
        return False
    return stop.wait(seconds)

def _stream(source: Source, part: Path, have: int, *, token: str,
            stop: threading.Event | None, progress: Any,
            events: Callable[[dict[str, Any]], None] | None,
            item: Item, index: int, of: int) -> tuple[int, str, bool]:
    """"""
    request = urllib.request.Request(source.url)
    request.add_header("User-Agent", USER_AGENT)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if have > 0:
        request.add_header("Range", f"bytes={have}-")

    hasher = hashlib.sha256()
    try:
        with _opener().open(request, timeout=TIMEOUT_SECONDS) as answer:
            kind = str(answer.headers.get("Content-Type") or "").lower()
            if "text/html" in kind:

                raise FetchError(
                    f"{source.host} answered with a web page rather than a "
                    f"file. That is what a refused download looks like, and "
                    f"the usual cause is a token that is missing or expired.")
            resumed = have > 0 and getattr(answer, "status", 200) == 206
            if have > 0 and not resumed:

                have = 0
            if resumed:
                hasher = _hash_of_file(part)
            moved = 0
            report_at = 64 * CHUNK_BYTES
            with open(part, "ab" if resumed else "wb") as sink:
                while True:
                    if stop is not None and stop.is_set():
                        sink.flush()
                        raise _Stopped()
                    chunk = answer.read(CHUNK_BYTES)
                    if not chunk:
                        break
                    sink.write(chunk)
                    hasher.update(chunk)
                    moved += len(chunk)
                    if moved >= report_at:

                        report_at += 64 * CHUNK_BYTES
                        _progress(progress, events, item, have + moved,
                                  index, of)
            return moved, hasher.hexdigest(), resumed
    except urllib.error.HTTPError as exc:
        raised = FetchError(
            f"{source.host} refused {item.filename}: HTTP {exc.code} "
            f"{exc.reason}.")
        raised.transient = exc.code in RETRY_CODES  # type: ignore[attr-defined]
        raise raised from exc
    except _Stopped:
        raise
    except FetchError:
        raise
    except OSError as exc:
        raised = FetchError(
            f"{item.filename} could not be fetched from {source.host}: "
            f"{exc.strerror or exc}.")
        raised.transient = True  # type: ignore[attr-defined]
        raise raised from exc

def _why_not_finished(total: int, digest: str,
                      source: Source) -> tuple[str | None, bool]:
    """"""
    if source.sha256 and digest != source.sha256:
        return ("what arrived is not the file that was asked for: its contents "
                "do not match the digest the catalogue publishes.", False)
    if source.sha256:
        return None, True
    if total < DUD_BYTES and source.bytes_expected >= DUD_BYTES:
        return (f"what arrived is {_human(total)}, which is a placeholder "
                f"rather than a model. The host served a stub under the right "
                f"name, and it has not been kept.", False)
    if source.exact and total != source.bytes_expected:
        return (f"the transfer stopped at {_human(total)} of "
                f"{_human(source.bytes_expected)}.", True)
    if not source.exact and total < int(source.bytes_expected * SHORT_FLOOR):
        return (f"the transfer stopped at {_human(total)}, against about "
                f"{_human(source.bytes_expected)} expected.", True)
    return None, True

def _placed_sentence(name: str, moved: int, total: int, resumed: bool,
                     seconds: float) -> str:
    how = (f"resumed and finished, {_human(moved)} of {_human(total)} moved"
           if resumed else f"{_human(total)} moved")

    return f"{name} is on the renderer: {how} in {seconds:.0f} seconds."

def _remedy_for(item: Item) -> str:
    source = item.source
    if source is None:
        return "Put the file where the renderer reads models from."
    return (f"The partial has been kept where it is, so running this again "
            f"continues from there rather than starting over. If it keeps "
            f"failing, put {item.filename} in the renderer's {source.dest} "
            f"folder yourself.")

def _say(progress: Any, sentence: str) -> None:
    if progress is not None and hasattr(progress, "say"):
        progress.say(sentence)

def _emit(events: Callable[[dict[str, Any]], None] | None,
          facts: dict[str, Any]) -> None:
    """"""
    if events is None:
        return
    try:
        events(dict(facts))
    except Exception:  # noqa: BLE001 -- a broken listener must not lose a download
        pass

def _progress(progress: Any, events: Callable[[dict[str, Any]], None] | None,
              item: Item, done: int, index: int, of: int) -> None:
    total = item.source.bytes_expected if item.source else 0
    _say(progress, f"Fetching {item.filename} ({index} of {of}): "
                   f"{_human(done)} of {_human(total)}")
    _emit(events, {"event": "moving", "file": item.filename, "index": index,
                   "of": of, "bytes_done": done, "bytes_expected": total})

def instructions(ready: Plan) -> tuple[str, ...]:
    """"""
    lines: list[str] = []
    for item in ready.items:
        if item.state == PRESENT:
            continue
        if item.source is None:
            lines.append(
                f"{item.filename} -- no source is known for this one. It goes "
                f"in {item.want.lands_in}, and it is named by "
                f"{', '.join(item.want.wanted_by) or 'the render graph'}.")
            continue
        lines.append(
            f"{item.filename} -- {_human(item.source.bytes_expected)}, from "
            f"{item.source.host}, into the renderer's {item.source.dest} "
            f"folder. {item.source.url}")
    if not lines:
        return ("Every file the recipes name is already on the renderer.",)
    return tuple(lines)

def confirm(names: Iterable[Any], *,
            renderer: Callable[[], Any]) -> tuple[Confirmation, ...]:
    """"""
    pairs = tuple(_as_pair(one) for one in names)
    try:
        info = renderer()
    except Exception as exc:  # noqa: BLE001 -- the reason is the product here
        why = str(exc) or exc.__class__.__name__
        return tuple(Confirmation(
            name, kind, CANNOT_TELL, "",
            f"The renderer did not answer, so whether it holds {name} is not "
            f"known: {why}") for name, kind in pairs)

    out: list[Confirmation] = []
    for name, kind in pairs:
        node, options = _loader_options(info, kind)
        if node == "":
            looked = " or ".join(one for one, _f in LOADERS.get(kind, ()))
            out.append(Confirmation(
                name, kind, CANNOT_TELL, "",
                f"This renderer has no {looked} node, so it cannot be asked "
                f"whether it holds {name}. That is a renderer built without "
                f"the loader this render needs, not a missing file."))
            continue
        if name in options:
            out.append(Confirmation(name, kind, THERE, node,
                                    f"The renderer offers {name} to {node}."))
            continue
        out.append(Confirmation(
            name, kind, NOT_THERE, node,
            f"The renderer does not offer {name} to {node}, so a render that "
            f"names it will stop there."))
    return tuple(out)

def _as_pair(one: Any) -> tuple[str, str]:
    if isinstance(one, Want):
        return one.filename, one.kind
    if isinstance(one, (tuple, list)) and len(one) == 2:
        return str(one[0]), str(one[1])
    raise FetchError(
        "confirm() is given wants, or (filename, kind) pairs. A filename on "
        "its own does not say which loader field to ask, and the same file "
        "extension is read by four different ones.")

def _loader_options(info: Any, kind: str) -> tuple[str, list[str]]:
    """"""
    if not isinstance(info, Mapping):
        return "", []
    for node, field_name in LOADERS.get(kind, ()):
        spec = info.get(node)
        if not isinstance(spec, Mapping):
            continue
        required = (spec.get("input") or {}).get("required") or {}
        entry = required.get(field_name) if isinstance(required, Mapping) else None
        if isinstance(entry, list) and entry and isinstance(entry[0], list):
            return node, [str(option) for option in entry[0]]
        return node, []
    return "", []

def _ask_json(url: str, *, token: str) -> Mapping[str, Any]:
    request = urllib.request.Request(url)
    request.add_header("User-Agent", USER_AGENT)
    request.add_header("Accept", "application/json")
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with _opener().open(request, timeout=30) as answer:
            body = answer.read(4 << 20)
    except Exception as exc:  # noqa: BLE001 -- one reason, no traceback
        raise FetchError(f"{url} could not be read: {exc}") from exc
    try:
        loaded = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FetchError(f"{url} did not answer with JSON.") from exc
    if not isinstance(loaded, Mapping):
        raise FetchError(f"{url} answered with something that is not a record.")
    return loaded

def _hash_of_file(path: Path) -> Any:
    hasher = hashlib.sha256()
    with open(path, "rb") as source:
        while chunk := source.read(CHUNK_BYTES):
            hasher.update(chunk)
    return hasher

def _digest_of_file(path: Path) -> str:
    try:
        return _hash_of_file(path).hexdigest()
    except OSError:
        return ""

def _sidecar_write(where: Path, source: Source, total: int, digest: str) -> None:
    """"""
    record = {
        "file": where.name,
        "bytes": total,
        "sha256": digest,
        "host": source.host,
        "url": source.url,
        "from": source.came_from,
    }
    try:
        where.with_name(where.name + SIDECAR_SUFFIX).write_text(
            json.dumps(record, indent=1) + "\n", encoding="utf-8")
    except OSError:

        pass

def _sidecar_read(where: Path) -> Mapping[str, Any]:
    try:
        loaded = json.loads(
            where.with_name(where.name + SIDECAR_SUFFIX).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return loaded if isinstance(loaded, Mapping) else {}

def _human(count: int) -> str:
    """"""
    size = float(count or 0)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            if unit == "bytes":
                return f"{int(size)} bytes"
            return f"{size:.1f} {unit}"
        size /= 1000.0
    return f"{size:.1f} GB"

def main(argv: Sequence[str] | None = None) -> int:
    """"""
    parser = argparse.ArgumentParser(
        description="Put the model files a plan names onto this machine.")
    parser.add_argument("--plan", required=True,
                        help="the plan file the server wrote")
    parser.add_argument("--models-dir", required=True,
                        help="the directory ComfyUI reads models from")
    parser.add_argument("--events", default="",
                        help="where to write one JSON fact per line; - is stdout")
    parser.add_argument("--verify", action="store_true",
                        help="re-read files already present and check them")
    parser.add_argument("--quota-bytes", type=int, default=-1,
                        help="the size of the volume the models go on, when "
                             "it is known better here than in the plan")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        doc = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        ready = plan_from(doc, models_dir=args.models_dir,
                          quota_bytes=args.quota_bytes)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"the plan at {args.plan} could not be read: {exc}",
              file=sys.stderr)
        return 2
    except FetchError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        sink = _events_sink(args.events)
    except OSError as exc:
        print(f"the file this was told to write its progress into, "
              f"{args.events}, could not be opened: {exc.strerror or exc}. "
              f"Nothing was fetched.", file=sys.stderr)
        return 2

    stop = threading.Event()
    for one in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(one, lambda *_a: stop.set())
        except (ValueError, OSError):

            pass

    report = run(ready, settings=dict(os.environ), stop=stop,
                 verify=args.verify, events=sink)
    _emit(sink, {"event": "finished", **report.as_dict()})
    return 0 if report.complete else 1

def _events_sink(where: str) -> Callable[[dict[str, Any]], None] | None:
    if not where:
        return None
    stream = sys.stdout if where == "-" else open(where, "a", encoding="utf-8")

    def write(facts: dict[str, Any]) -> None:
        stream.write(json.dumps(facts) + "\n")
        stream.flush()

    return write

if __name__ == "__main__":
    raise SystemExit(main())
