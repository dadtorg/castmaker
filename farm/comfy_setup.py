""""""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable, Mapping

import httpx

from . import graph, recipes
from .runpod import fetch

_RPG_INSTALL_MANIFEST = Path(__file__).resolve().parents[1] / "packages" / "rpg" / "install.json"

def _seed_only_filename(filename: str) -> bool:
    try:
        manifest = json.loads(_RPG_INSTALL_MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, list):
        return False

    lowered = filename.lower()
    for entry in files:
        if not isinstance(entry, dict) or not entry.get("seed") or entry.get("url") or entry.get("mirrors"):
            continue
        if str(entry["seed"]).lower() == lowered or PurePosixPath(str(entry.get("path", ""))).name.lower() == lowered:
            return True
    return False

FILE = "file"
NODE = "node"
OPTION = "option"

PASS = "PASS"
NOTE = "NOTE"
FAIL = "FAIL"

URL_KEY = "COMFY_URL"
TOKEN_KEY = "COMFY_TOKEN"
DEFAULT_URL = "http://127.0.0.1:8188"

MODELS_DIR_KEY = "COMFY_MODELS_DIR"

FOLDERS: dict[tuple[str, str], str] = {
    ("UNETLoader", "unet_name"): "models/diffusion_models",
    ("CLIPLoader", "clip_name"): "models/text_encoders",
    ("VAELoader", "vae_name"): "models/vae",
    ("LoraLoaderModelOnly", "lora_name"): "models/loras",
}

OLDER_NAMES: dict[str, tuple[str, ...]] = {
    "models/diffusion_models": ("unet",),
    "models/text_encoders": ("clip",),
}

LOOPBACK = ("127.0.0.1", "localhost", "::1", "0.0.0.0")

OBJECT_INFO_TIMEOUT_SECONDS = 30.0
USER_AGENT = "castden-farm/0.1"

PROBE_DIGEST = "0" * 64
PROBE_PROMPT = "a survey of what this renderer can load"

PROBE_SIZE = 1024

class SetupError(RuntimeError):
    """"""

@dataclass(frozen=True)
class NodePack:
    """"""

    pack: str
    repository: str = ""
    pinned_at: str = ""

    @property
    def where(self) -> str:
        """"""
        return f"{self.pack} ({self.repository})" if self.repository else self.pack

NODE_PACKS: dict[str, NodePack] = {
    "FaceDetailer": NodePack(
        "ComfyUI-Impact-Pack",
        "https://github.com/ltdrdata/ComfyUI-Impact-Pack.git"),
    "SAMLoader": NodePack(
        "ComfyUI-Impact-Pack",
        "https://github.com/ltdrdata/ComfyUI-Impact-Pack.git"),
    "UltralyticsDetectorProvider": NodePack(
        "ComfyUI-Impact-Subpack",
        "https://github.com/ltdrdata/ComfyUI-Impact-Subpack.git"),

    "ClownsharKSampler_Beta": NodePack("RES4LYF"),
    "UltimateSDUpscale": NodePack("ComfyUI_UltimateSDUpscale"),
}

def node_pack_for(class_type: str) -> NodePack | None:
    """"""
    return NODE_PACKS.get(class_type)

@dataclass(frozen=True)
class Want:
    """"""

    kind: str
    value: str
    node: str
    field: str
    folder: str = ""
    recipes: tuple[str, ...] = ()

    @property
    def where(self) -> str:
        """"""
        return f"{self.node}.{self.field}" if self.field else self.node

    @property
    def filename(self) -> str:
        """"""
        return _basename(self.value)

@dataclass(frozen=True)
class Gap:
    """"""

    want: Want
    status: str
    summary: str
    fix: tuple[str, ...] = ()
    detail: str = ""
    source: fetch.Source | None = None
    bytes: int = 0
    licence: Mapping[str, Any] | None = None

    @property
    def automatic(self) -> bool:
        return self.source is not None

    @property
    def why(self) -> str:
        """"""
        return self.summary

@dataclass(frozen=True)
class Offered:
    """"""

    classes: frozenset[str] = frozenset()
    options: dict[tuple[str, str], tuple[str, ...]] = field(default_factory=dict)
    fields: frozenset[tuple[str, str]] = frozenset()
    unknown: frozenset[tuple[str, str]] = frozenset()

    def offers(self, node: str, field_name: str, value: str) -> bool:
        """"""
        return value in self.options.get((node, field_name), ())

@dataclass(frozen=True)
class Survey:
    """"""

    url: str
    offered: Offered = field(default_factory=Offered)
    refusal: str = ""
    wants: tuple[Want, ...] = ()
    gaps: tuple[Gap, ...] = ()
    unbuildable: tuple[tuple[str, str], ...] = ()
    measured: bool = False
    built: tuple[str, ...] = ()

    @property
    def blocking(self) -> tuple[Gap, ...]:
        return tuple(gap for gap in self.gaps if gap.status == FAIL)

    @property
    def unmeasured(self) -> tuple[Gap, ...]:
        """"""
        return tuple(gap for gap in self.gaps if gap.status == NOTE)

    @property
    def automatic(self) -> tuple[Gap, ...]:
        """"""
        return tuple(gap for gap in self.blocking if gap.automatic)

    @property
    def by_hand(self) -> tuple[Gap, ...]:
        """"""
        return tuple(gap for gap in self.blocking if not gap.automatic)

    @property
    def renderable(self) -> tuple[str, ...]:
        """"""
        blocked: set[str] = set()
        for gap in self.blocking:
            blocked.update(gap.want.recipes)
        return tuple(rid for rid in self.built if rid not in blocked)

    @property
    def ready(self) -> bool:
        """"""
        return self.measured and bool(self.renderable)

@dataclass(frozen=True)
class Row:
    """"""

    id: str
    label: str
    status: str
    summary: str
    fix: str = ""
    detail: str = ""

def read_offer(object_info: Mapping[str, Any]) -> Offered:
    """"""
    classes: set[str] = set()
    options: dict[tuple[str, str], tuple[str, ...]] = {}
    fields: set[tuple[str, str]] = set()
    unknown: set[tuple[str, str]] = set()

    if not isinstance(object_info, Mapping):
        return Offered()

    for raw_name, spec in object_info.items():
        name = str(raw_name)
        classes.add(name)
        if not isinstance(spec, Mapping):
            continue
        block = spec.get("input")
        if not isinstance(block, Mapping):
            continue
        for group in ("required", "optional"):
            entries = block.get(group)
            if not isinstance(entries, Mapping):
                continue
            for raw_field, entry in entries.items():
                key = (name, str(raw_field))
                fields.add(key)
                choices = _combo(entry)
                if choices is not None:
                    options[key] = choices
                elif not _typed(entry):
                    unknown.add(key)

    return Offered(frozenset(classes), options, frozenset(fields),
                   frozenset(unknown))

def _combo(entry: Any) -> tuple[str, ...] | None:
    """"""
    if isinstance(entry, (list, tuple)) and entry and isinstance(entry[0], (list, tuple)):
        return tuple(str(option) for option in entry[0])
    return None

def _typed(entry: Any) -> bool:
    """"""
    return isinstance(entry, (list, tuple)) and bool(entry) and isinstance(entry[0], str)

def fetch_offer(settings: Mapping[str, str], *,
                timeout: float = OBJECT_INFO_TIMEOUT_SECONDS) -> Offered:
    """"""
    url = renderer_url(settings)
    token = _value(settings, TOKEN_KEY)
    headers = {"User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=timeout, headers=headers) as http:
            response = http.get(f"{url}/object_info")
    except httpx.InvalidURL as exc:

        raise SetupError(
            f"{url} is not an address anything can be asked of: {exc}. "
            f"Correct {URL_KEY} on this screen. It wants a whole address, "
            f"like {DEFAULT_URL}."
        ) from exc
    except httpx.HTTPError as exc:
        raise SetupError(
            f"{url} did not answer when asked what it can load: {exc}"
        ) from exc
    if response.status_code in (401, 403):
        raise SetupError(
            f"{url} refused the question about what it can load: it wants a "
            f"login. "
            + (f"The {TOKEN_KEY} set here was not accepted."
               if token else
               f"Set {TOKEN_KEY} on this screen to the password that renderer "
               f"was given.")
        )
    if response.status_code >= 400:
        raise SetupError(
            f"{url} answered HTTP {response.status_code} when asked what it "
            f"can load."
        )
    try:
        body = response.json()
    except ValueError as exc:
        raise SetupError(
            f"{url} answered, but not with JSON. Something is listening on "
            f"that address and it is not a ComfyUI."
        ) from exc
    if not isinstance(body, Mapping):
        raise SetupError(
            f"{url} answered with a {type(body).__name__} where a ComfyUI "
            f"returns a block of node classes."
        )
    return read_offer(body)

def renderer_url(settings: Mapping[str, str]) -> str:
    """"""
    return _value(settings, URL_KEY, DEFAULT_URL).rstrip("/")

def exposure(settings: Mapping[str, str]) -> str:
    """"""
    url = renderer_url(settings)
    if _value(settings, TOKEN_KEY):
        return ""
    try:
        host = str(httpx.URL(url).host or "")
    except (httpx.InvalidURL, ValueError, TypeError):
        return ""
    if not host or host in LOOPBACK:
        return ""
    return (
        f"{url} is not on this machine and no {TOKEN_KEY} is set, so anybody "
        f"who can reach that address can read and write files on that renderer "
        f"and queue work on its card. Give ComfyUI a password and set it here."
    )

def folder_for(node: str, field_name: str) -> str:
    """"""
    return FOLDERS.get((node, field_name), "")

def folder_words(folder: str) -> str:
    """"""
    if not folder:
        return ""
    older = OLDER_NAMES.get(folder, ())
    if not older:
        return folder
    spelled = " or ".join(f"models/{name}" for name in older)
    return f"{folder} (older builds call it {spelled})"

def wants(bank: recipes.Bank) -> tuple[Want, ...]:
    """"""
    found, _ = _wants_and_refusals(bank)
    return found

def _wants_and_refusals(
    bank: recipes.Bank,
) -> tuple[tuple[Want, ...], tuple[tuple[str, str], ...]]:
    """"""
    collected: dict[tuple[str, str, str], Want] = {}
    refused: list[tuple[str, str]] = []

    for recipe_id in sorted(bank.recipes):
        resolved = recipes.resolve(bank, recipe_id)
        try:
            workflow = graph.build(
                resolved,
                prompt=PROBE_PROMPT,
                seed=0,
                width=PROBE_SIZE,
                height=PROBE_SIZE,
                request_digest=PROBE_DIGEST,
            )
        except graph.GraphError as exc:

            refused.append((recipe_id, str(exc)))
            continue

        for node in workflow.values():
            class_type = str(node.get("class_type") or "")
            if not class_type:
                continue
            _add(collected, Want(NODE, class_type, class_type, ""), recipe_id)
            inputs = node.get("inputs") or {}
            if not isinstance(inputs, Mapping):
                continue
            for raw_field, value in inputs.items():
                if not isinstance(value, str):

                    continue
                field_name = str(raw_field)
                folder = folder_for(class_type, field_name)
                _add(
                    collected,
                    Want(FILE if folder else OPTION, value, class_type,
                         field_name, folder),
                    recipe_id,
                )

    ordered = sorted(collected.values(),
                     key=lambda want: (want.node, want.field, want.value))
    return tuple(ordered), tuple(refused)

def _add(collected: dict[tuple[str, str, str], Want], want: Want,
         recipe_id: str) -> None:
    """"""
    key = (want.node, want.field, want.value)
    held = collected.get(key)
    if held is None:
        collected[key] = replace(want, recipes=(recipe_id,))
        return
    if recipe_id not in held.recipes:
        collected[key] = replace(held, recipes=held.recipes + (recipe_id,))

def survey_from(offered: Offered, bank: recipes.Bank, *, url: str,
                catalogue: Mapping[str, fetch.Source] | None = None) -> Survey:
    """"""
    known: Mapping[str, fetch.Source] = (
        fetch.catalogue() if catalogue is None else catalogue)
    found, refused = _wants_and_refusals(bank)
    built = tuple(sorted(set(bank.recipes) - {rid for rid, _ in refused}))
    gaps = tuple(
        gap for gap in (_judge(want, offered, known) for want in found)
        if gap is not None
    )
    return Survey(url=url, offered=offered, refusal="", wants=found, gaps=gaps,
                  unbuildable=refused, measured=True, built=built)

def survey(settings: Mapping[str, str], *, bank: Path | None = None,
           packs: Iterable[Path] | None = None,
           catalogue: Mapping[str, fetch.Source] | None = None) -> Survey:
    """"""
    loaded = recipes.load(bank=bank, packs=packs)
    url = renderer_url(settings)
    try:
        offered = fetch_offer(settings)
    except SetupError as exc:
        found, refused = _wants_and_refusals(loaded)
        built = tuple(sorted(set(loaded.recipes) - {rid for rid, _ in refused}))
        return Survey(url=url, refusal=str(exc), wants=found, gaps=(),
                      unbuildable=refused, measured=False, built=built)
    if catalogue is None:
        catalogue = fetch.catalogue(bank=bank, packs=packs)
    return survey_from(offered, loaded, url=url, catalogue=catalogue)

def _judge(want: Want, offered: Offered,
           known: Mapping[str, fetch.Source]) -> Gap | None:
    """"""
    if want.kind == NODE:
        if want.value in offered.classes:
            return None
        return Gap(
            want=want,
            status=FAIL,
            summary=(f"This renderer is not running the {want.value} node, "
                     f"which {_recipe_words(want)} needs."),
            fix=(_node_remedy(want.value),),
            detail=f"asked of /object_info as the class {want.value}",
        )

    key = (want.node, want.field)
    if want.node not in offered.classes:

        return None
    if key not in offered.fields:
        return _unmeasured(
            want,
            f"This renderer's {want.node} node has no {want.field} input, so "
            f"nothing here could check {want.value!r}.",
            "The renderer is running a different version of this node than "
            "the one this build emits. The render may still work. If it does "
            "not, it fails naming this node.",
        )
    if key in offered.unknown:
        return _unmeasured(
            want,
            f"This renderer describes {want.where} in a shape Castmaker does "
            f"not recognise, so {want.value!r} was not checked either way.",
            "Every other value was checked. This one was left alone rather "
            "than reported as missing, because reporting an unasked question "
            "as a failure is what stops a machine that works.",
        )
    if key not in offered.options:
        if want.kind == FILE:

            return _unmeasured(
                want,
                f"This renderer describes {want.where} as free text rather "
                f"than as a list of the files it holds, so {want.value!r} "
                f"was not checked either way.",
                f"That field is where a ComfyUI names what it has in "
                f"{folder_words(want.folder) or 'that folder'}. This one does "
                f"not list them, so nothing here can say whether the file is "
                f"on it. The render may still work; if it does not, it fails "
                f"naming this node.",
            )

        return None
    if offered.offers(want.node, want.field, want.value):
        return None

    if want.kind == OPTION:
        listed = offered.options.get(key, ())
        return Gap(
            want=want,
            status=FAIL,
            summary=(f"This renderer does not offer {want.value!r} for "
                     f"{want.where}, which {_recipe_words(want)} asks for."),
            fix=(
                f"{want.value!r} is a setting, not a file, so no download "
                f"closes this. Either the renderer is running a build that "
                f"spells it differently, or a recipe names a value this one "
                f"does not have. Change the recipe to one of the values it "
                f"does offer, or run a renderer that offers this one.",
            ),
            detail=(f"{want.where} offers: "
                    f"{', '.join(listed[:12]) or 'nothing at all'}"
                    + (" ..." if len(listed) > 12 else "")),
        )

    return _missing_file(want, known)

def _node_remedy(class_type: str) -> str:
    """"""
    pack = node_pack_for(class_type)
    if pack is None:
        return (
            f"{class_type} is a node class, not a file, so no download closes "
            f"this. Nothing here records which extension provides it -- search "
            f"for the class name in ComfyUI Manager, install what it names "
            f"into your ComfyUI's custom_nodes directory, and restart the "
            f"renderer."
        )
    return (
        f"{class_type} is a node class, not a file, so no download closes "
        f"this. It comes from {pack.where}. Install that into your ComfyUI's "
        f"custom_nodes directory and restart the renderer."
        + (f" Check out {pack.pinned_at} rather than the default branch: this "
           f"adapter was matched against that commit." if pack.pinned_at else "")
    )

def _missing_file(want: Want, known: Mapping[str, fetch.Source]) -> Gap:
    """"""
    source = _source_in(known, want.filename)
    where = folder_words(want.folder)

    if source is None:
        if _seed_only_filename(want.filename):
            return Gap(
                want=want,
                status=FAIL,
                summary=(f"{want.value} is not on this renderer, and "
                         f"{_recipe_words(want)} loads it."),
                fix=(
                    "This file has no public download. It ships only inside "
                    "Castmaker's rented renderer image, so the styles that use "
                    "it are available there.",
                ),
                detail=f"asked of /object_info as {want.where}",
            )
        return Gap(
            want=want,
            status=FAIL,
            summary=(f"{want.value} is not on this renderer, and "
                     f"{_recipe_words(want)} loads it."),
            fix=(
                f"Nothing in this build knows where to get this file, so "
                f"Castmaker cannot fetch it. Put it in your ComfyUI's {where} "
                f"directory yourself and restart the renderer, or add a "
                f"`models` entry naming its source to a pack in farm/packs.",
            ),
            detail=f"asked of /object_info as {want.where}",
        )

    size = int(source.bytes_expected or 0)
    return Gap(
        want=want,
        status=FAIL,
        summary=(f"{want.value} is not on this renderer, and "
                 f"{_recipe_words(want)} loads it."
                 + (f" It is {_bytes_words(size)}." if size else "")),
        fix=(
            f"{source.came_from} names where to get this one, so Castmaker can "
            f"fetch it into {where} for you.",
        ),
        detail=f"asked of /object_info as {want.where}",
        source=source,
        bytes=size,
        licence=source.licence,
    )

def _source_in(known: Mapping[str, fetch.Source],
               filename: str) -> fetch.Source | None:
    """"""
    if not filename:
        return None
    held = known.get(filename)
    if held is not None:
        return held
    lowered = filename.lower()
    for key, one in known.items():
        if key.lower() == lowered:
            return one
    return None

def _unmeasured(want: Want, summary: str, why: str) -> Gap:
    """"""
    return Gap(want=want, status=NOTE, summary=summary, fix=(why,),
               detail=f"asked of /object_info as {want.where}")

def _recipe_words(want: Want) -> str:
    """"""
    names = want.recipes
    if not names:
        return "a recipe"
    if len(names) == 1:
        return names[0]
    if len(names) <= 3:
        return ", ".join(names)
    return f"{len(names)} recipes including {names[0]} and {names[1]}"

def rows(survey_result: Survey) -> list[Row]:
    """"""
    return [
        _models_row(survey_result),
        _nodes_row(survey_result),
        _recipes_row(survey_result),
    ]

def _models_row(found: Survey) -> Row:
    files = [want for want in found.wants if want.kind == FILE]
    if not found.measured:
        return Row("models", "Model files", NOTE, _not_measured(found),
                   _measure_again(found),
                   detail=f"{len(files)} file(s) are named by this bank")

    missing = [gap for gap in found.blocking if gap.want.kind == FILE]
    unchecked = _files_not_checked(found)
    if not missing and unchecked:

        return Row(
            "models", "Model files", NOTE,
            f"{len(unchecked)} of the {len(files)} model file(s) the recipes "
            f"name could not be checked on this renderer: "
            f"{', '.join(want.value for want in unchecked[:4])}"
            + (f" and {len(unchecked) - 4} more." if len(unchecked) > 4
               else "."),
            "The loader that reads them is not on this renderer, or it "
            "describes its input in a shape Castmaker does not recognise, so "
            "nothing here can say whether the file is there. The renderer "
            "build row below says which. Nothing is reported as missing on a "
            "question that was not asked.",
            detail="; ".join(f"{want.value} is loaded by {want.where}"
                             for want in unchecked[:6]),
        )
    if not missing:
        return Row(
            "models", "Model files", PASS,
            f"All {len(files)} model file(s) the recipes name are loadable on "
            f"this renderer.",
            detail=("checked against the loader field each one is actually "
                    "loaded by, not against a list kept here"),
        )

    automatic = [gap for gap in missing if gap.automatic]
    names = ", ".join(gap.want.value for gap in missing[:4])
    more = f" and {len(missing) - 4} more" if len(missing) > 4 else ""
    total = sum(gap.bytes for gap in automatic)
    if automatic:
        fix = (f"{len(automatic)} of them have a known source, so Castmaker can "
               f"fetch {'it' if len(automatic) == 1 else 'them'}"
               + (f" ({_bytes_words(total)})" if total else "")
               + ". The rest have to be put in place by hand; each one below "
                 "names the directory it belongs in.")
    else:
        fix = ("Nothing names a source for any of these, so Castmaker cannot "
               "fetch them. Each one below names the directory to put it in. "
               "Restart the renderer afterwards, or it will not list them.")
    return Row(
        "models", "Model files", FAIL,
        f"{len(missing)} model file(s) the recipes name are not on this "
        f"renderer: {names}{more}.",
        fix,
        detail="; ".join(f"{gap.want.value} -> {folder_words(gap.want.folder)}"
                         for gap in missing[:6]),
    )

def _files_not_checked(found: Survey) -> list[Want]:
    """"""
    noted = {(gap.want.node, gap.want.field, gap.want.value)
             for gap in found.unmeasured}
    out: list[Want] = []
    for want in found.wants:
        if want.kind != FILE:
            continue
        if (want.node not in found.offered.classes
                or (want.node, want.field, want.value) in noted):
            out.append(want)
    return out

def _nodes_row(found: Survey) -> Row:
    if not found.measured:
        return Row("nodes", "Renderer build", NOTE, _not_measured(found),
                   _measure_again(found))

    nodes = [gap for gap in found.blocking if gap.want.kind == NODE]
    options = [gap for gap in found.blocking if gap.want.kind == OPTION]
    if nodes or options:
        parts: list[str] = []
        if nodes:
            parts.append(f"{len(nodes)} node class(es) this build emits are "
                         f"not on this renderer: "
                         f"{', '.join(gap.want.value for gap in nodes)}.")
        if options:
            parts.append(
                f"{len(options)} setting(s) the recipes name are not offered: "
                + ", ".join(f"{gap.want.value!r} for {gap.want.where}"
                            for gap in options) + ".")

        remedies = [gap.fix[0] for gap in nodes if gap.fix]
        if options:
            remedies.append(
                "A setting nothing offers wants either a different renderer "
                "build or a recipe that names a value this one has. No "
                "download closes one.")
        return Row(
            "nodes", "Renderer build", FAIL, " ".join(parts),
            " ".join(remedies),
            detail="; ".join(gap.detail for gap in (nodes + options)[:4]),
        )

    unasked = found.unmeasured
    if unasked:
        return Row(
            "nodes", "Renderer build", NOTE,
            f"{len(unasked)} thing(s) could not be checked on this renderer.",
            "This renderer describes some inputs in a shape Castmaker does not "
            "recognise, so those were not checked either way. Everything else "
            "was. If a render fails, it will name the node.",
            detail="; ".join(gap.summary for gap in unasked[:4]),
        )
    return Row("nodes", "Renderer build", PASS,
               "Every node class and setting the recipes use is on this "
               "renderer.")

def _recipes_row(found: Survey) -> Row:
    total = len(found.built) + len(found.unbuildable)
    if found.unbuildable:
        listed = "; ".join(f"{rid}: {why}" for rid, why in found.unbuildable[:3])
        if not found.built:
            return Row(
                "recipes", "Recipes", FAIL,
                f"None of the {total} recipe(s) in this bank can be turned "
                f"into a graph.",
                "Each refusal below names the recipe and the field. Fix them "
                "in farm/recipes.json or in the pack that overrides it.",
                detail=listed,
            )
        return Row(
            "recipes", "Recipes", NOTE,
            f"{len(found.unbuildable)} of {total} recipe(s) cannot be turned "
            f"into a graph. The other {len(found.built)} can.",
            "Each refusal below names the recipe and the field. The rest of "
            "the bank is unaffected and still renders.",
            detail=listed,
        )
    if not found.measured:
        return Row(
            "recipes", "Recipes", PASS,
            f"All {total} recipe(s) in this bank build a graph.",
            detail=("whether this renderer can run them was not measured; "
                    "the two rows above say why"),
        )
    return Row(
        "recipes", "Recipes", PASS,
        f"All {total} recipe(s) build a graph, and "
        f"{len(found.renderable)} of them can render on this renderer now.",
        detail=(", ".join(found.renderable[:6])
                + (" ..." if len(found.renderable) > 6 else "")),
    )

def _not_measured(found: Survey) -> str:
    return (f"Nothing was measured. {found.refusal}"
            if found.refusal else
            f"Nothing was measured. {found.url} was not asked.")

def _measure_again(found: Survey) -> str:
    return (f"Start ComfyUI, or correct the address, and check again. Until "
            f"{found.url} answers, Castmaker cannot tell a machine that holds "
            f"every file from one that holds none, and will not guess.")

@dataclass(frozen=True)
class Root:
    """"""

    path: Path | None = None
    proven_by: str = ""
    refusal: str = ""

    @property
    def proven(self) -> bool:
        return self.path is not None

def prove_root(settings: Mapping[str, str], offered: Offered) -> Root:
    """"""
    nominated = _value(settings, MODELS_DIR_KEY)
    if not nominated:
        return Root(refusal=(
            f"No models directory is set, so Castmaker will not write anything. "
            f"Set {MODELS_DIR_KEY} to your ComfyUI directory, or to its models "
            f"directory, and this can fetch the missing files into it. Until "
            f"then every missing file is named with the folder to put it in."
        ))

    path = Path(nominated).expanduser()
    if not path.is_dir():
        return Root(refusal=(
            f"{MODELS_DIR_KEY} points at {path}, which is not a directory on "
            f"this machine. Nothing was written. Correct it, or leave it unset "
            f"and place the missing files by hand."
        ))

    for base in (path, path / "models"):
        if not base.is_dir():
            continue
        proof = _proof_in(base, offered)
        if proof:
            return Root(path=base, proven_by=proof)

    return Root(refusal=(
        f"{path} could not be proved to be the models directory this renderer "
        f"reads from. Castmaker looked there for a file the renderer says it can "
        f"load and found none, so writing there would put gigabytes somewhere "
        f"nothing reads. Nothing was written. Point {MODELS_DIR_KEY} at the "
        f"ComfyUI this address is serving, or place the missing files by hand."
    ))

def _proof_in(base: Path, offered: Offered) -> str:
    """"""
    for (node, field_name), folder in FOLDERS.items():
        listed = offered.options.get((node, field_name), ())
        if not listed:
            continue
        directory = directory_for(base, folder)
        if not directory.is_dir():
            continue
        for name in listed:
            candidate = _safe_join(directory, name)
            if candidate is not None and candidate.is_file():
                return f"{folder}/{name}"
    return ""

def directory_for(models_root: Path, folder: str) -> Path:
    """"""
    leaf = folder.rsplit("/", 1)[-1]
    for name in (leaf, *OLDER_NAMES.get(folder, ())):
        if (models_root / name).is_dir():
            return models_root / name
    return models_root / leaf

def _safe_join(directory: Path, name: str) -> Path | None:
    """"""
    fragment = PurePosixPath(name.replace("\\", "/"))
    if fragment.is_absolute() or any(part == ".." for part in fragment.parts):
        return None
    if not fragment.parts:
        return None
    return directory.joinpath(*fragment.parts)

def _basename(name: str) -> str:
    return PurePosixPath(name.replace("\\", "/")).name

@dataclass(frozen=True)
class Item:
    """"""

    gap: Gap
    fetched: fetch.Item
    order: int = 0

    @property
    def name(self) -> str:
        return self.fetched.filename

    @property
    def destination(self) -> Path:
        return Path(self.fetched.path)

    @property
    def into(self) -> Path:
        return self.destination.parent

    @property
    def bytes(self) -> int:
        """"""
        return self.fetched.bytes_to_move

    @property
    def token_env(self) -> str:
        """"""
        source = self.fetched.source
        return source.token_env if source is not None and source.gated else ""

@dataclass(frozen=True)
class ByHand:
    """"""

    gap: Gap
    why: str
    remedy: str = ""

    @property
    def want(self) -> Want:
        return self.gap.want

    @property
    def fix(self) -> tuple[str, ...]:
        """"""
        if not self.remedy or self.remedy in self.gap.fix:
            return self.gap.fix
        return self.gap.fix + (self.remedy,)

@dataclass(frozen=True)
class Plan:
    """"""

    items: tuple[Item, ...] = ()
    total_bytes: int = 0
    licences: tuple[fetch.Licence, ...] = ()
    sentence: str = ""
    cost_sentence: str = ""
    by_hand: tuple[ByHand, ...] = ()
    space: fetch.Space | None = None
    models_dir: str = ""
    fetched: fetch.Plan | None = None

    @property
    def empty(self) -> bool:
        return not self.items

def steps_for(todo: Plan) -> int:
    """"""
    return len(todo.items) + 1

def plan(found: Survey, root: Root, settings: Mapping[str, str], *,
         bank: Path | None = None,
         packs: Iterable[Path] | None = None) -> Plan:
    """"""
    files = [gap for gap in found.blocking if gap.want.kind == FILE]
    others = [gap for gap in found.blocking if gap.want.kind != FILE]

    if not root.proven:

        return Plan(
            by_hand=tuple(ByHand(gap, gap.summary, root.refusal)
                          for gap in files + others),
            sentence=("Nothing can be fetched automatically: "
                      + (root.refusal or "no models directory was proved.")),
            models_dir="",
        )

    where = root.path
    if where is None:  
        raise SetupError("a proved models directory with no path in it")
    try:
        ready = fetch.plan(str(where), settings=settings, bank=bank, packs=packs)
    except fetch.FetchError as exc:

        return Plan(
            by_hand=tuple(ByHand(gap, gap.summary, str(exc))
                          for gap in files + others),
            sentence=f"Nothing can be fetched automatically: {exc}",
            models_dir=str(where),
        )

    by_file: dict[str, fetch.Item] = {}
    for one in ready.items:
        if one.filename:
            by_file.setdefault(one.filename.lower(), one)
    refusal_for = {one.filename.lower(): one for one in ready.refusals
                   if one.filename}

    ordered = sorted(
        files,
        key=lambda gap: (-len(gap.want.recipes), gap.bytes, gap.want.value),
    )

    items: list[Item] = []
    by_hand: list[ByHand] = []
    for gap in ordered:
        one = by_file.get(gap.want.filename.lower())
        if one is None:
            refused = refusal_for.get(gap.want.filename.lower())
            if refused is not None:
                by_hand.append(ByHand(gap, refused.why, refused.remedy))
            else:
                by_hand.append(ByHand(gap, gap.summary, _put_it_there(gap)))
            continue
        one = _relocate(one, gap, where)
        if one.state == fetch.PRESENT or _has_arrived(one):
            by_hand.append(ByHand(gap, _already_here(gap, one), _restart_words()))
            continue
        if not one.will_move:

            by_hand.append(ByHand(gap, one.sentence, one.remedy))
            continue
        items.append(Item(gap=gap, fetched=one, order=len(items)))

    by_hand.extend(ByHand(gap, gap.summary, gap.fix[0] if gap.fix else "")
                   for gap in others)

    moving = {item.name.lower() for item in items}
    licences = tuple(one for one in ready.licences
                     if one.filename.lower() in moving)
    total = sum(item.bytes for item in items)
    return Plan(
        items=tuple(items),
        total_bytes=total,
        licences=licences,
        sentence=_plan_sentence(items, total, root, ready.space),
        cost_sentence=_cost_sentence(items, settings, ready.space),
        by_hand=tuple(by_hand),
        space=ready.space,
        models_dir=str(where),
        fetched=ready,
    )

def _relocate(one: fetch.Item, gap: Gap, root: Path) -> fetch.Item:
    """"""
    folder = gap.want.folder
    if not folder or not one.path:
        return one
    wanted = directory_for(root, folder)
    here = Path(one.path)
    if here.parent == wanted:
        return one
    if here.is_file() or here.with_name(here.name + fetch.PART_SUFFIX).is_file():

        return one
    return replace(one, path=str(wanted / here.name))

def _has_arrived(one: fetch.Item) -> bool:
    """"""
    source = one.source
    where = Path(one.path)
    if source is None or not one.path or not where.is_file():
        return False
    try:
        size = where.stat().st_size
        return bool(fetch._is_complete(size, where, source, verify=False))
    except OSError:

        return False

def _already_here(gap: Gap, one: fetch.Item) -> str:
    return (f"{gap.want.value} is already on the disk at {one.path}, and this "
            f"renderer does not list it.")

def _restart_words() -> str:
    return ("ComfyUI reads its model directories when it starts, so a file "
            "that arrived afterwards is invisible to it until it is restarted. "
            "Nothing is downloaded again.")

def _stub_words(item: Item) -> str:
    """"""
    source = item.fetched.source
    try:
        size = item.destination.stat().st_size
    except OSError:
        return (f"{item.name} is on the disk and could not be read, so this "
                f"fetches it again.")
    expected = source.bytes_expected if source is not None else 0
    against = (f", well under the {_bytes_words(expected)} it should be"
               if expected else "")
    return (f"{item.name} is on the disk at {_bytes_words(size)}{against}. "
            f"That is a stub rather than a model, and this replaces it.")

def _put_it_there(gap: Gap) -> str:
    where = folder_words(gap.want.folder)
    return (f"Put {gap.want.filename} in the renderer's {where} directory "
            f"yourself and restart it.")

def _plan_sentence(items: list[Item], total: int, root: Root,
                   space: fetch.Space) -> str:
    if not items:
        return "There is nothing to fetch."
    return (
        f"{len(items)} file(s)"
        + (f", {_bytes_words(total)} in total" if total else "")
        + f", into {root.path}. Proved to be this renderer's models directory "
          f"by {root.proven_by}, which it already lists as loadable. "
        + space.sentence
    )

def _cost_sentence(items: list[Item], settings: Mapping[str, str],
                   space: fetch.Space | None = None) -> str:
    """"""
    if not items:
        return ""
    rented = bool(_value(settings, "RUNPOD_API_KEY"))
    parts = [
        "Downloading is not free of consequence even though the files are: on "
        "a rented machine the clock runs the whole time this is fetching, at "
        "the same hourly rate as rendering."
        if rented else
        "The files are fetched to this machine's disk and nothing is billed "
        "for the transfer.",
        "You can stop at any point. A file being fetched is written under a "
        "temporary name and what has arrived is kept, so stopping never leaves "
        "a half-written model where a loader would find it, and starting again "
        "continues from there rather than from the beginning.",
        "Nothing already on disk is deleted or overwritten, with one exception "
        "that is announced before it happens: a file at a model's name that is "
        "provably too small to be that model is a stub, and it is replaced.",
    ]
    if space is not None and space.known and not space.enough:

        parts.append(
            f"There is not enough room where these go: {space.sentence} "
            f"This will refuse the whole run rather than fetch what fits: a "
            f"renderer holding a base and no encoder renders nothing, on a "
            f"disk now too full to fix without deleting by hand. Nothing "
            f"already there is deleted either way. Make room where these go, "
            f"or point Castmaker at a disk that has it, and press this again.")
    return " ".join(parts)

@dataclass(frozen=True)
class Decision:
    """"""

    survey: Survey
    root: Root
    plan: Plan
    notes: tuple[str, ...] = ()

def decide(settings: Mapping[str, str], *,
           object_info: Mapping[str, Any] | None = None,
           bank: Path | None = None,
           packs: Iterable[Path] | None = None) -> Decision:
    """"""
    loaded = recipes.load(bank=bank, packs=packs)
    url = renderer_url(settings)
    notes: list[str] = []
    warning = exposure(settings)
    if warning:
        notes.append(warning)

    if object_info is not None:
        offered = read_offer(object_info)
    else:
        try:
            offered = fetch_offer(settings)
        except SetupError as exc:
            found, refused = _wants_and_refusals(loaded)
            built = tuple(sorted(set(loaded.recipes)
                                 - {rid for rid, _ in refused}))
            unmeasured = Survey(url=url, refusal=str(exc), wants=found,
                                gaps=(), unbuildable=refused, measured=False,
                                built=built)
            return Decision(survey=unmeasured, root=Root(refusal=str(exc)),
                            plan=Plan(sentence=str(exc)), notes=tuple(notes))

    known = fetch.catalogue(bank=bank, packs=packs)
    found = survey_from(offered, loaded, url=url, catalogue=known)
    root = prove_root(settings, offered)
    todo = plan(found, root, settings, bank=bank, packs=packs)
    if not root.proven and found.automatic:

        notes.append(root.refusal)
    return Decision(survey=found, root=root, plan=todo, notes=tuple(notes))

@dataclass(frozen=True)
class Closed:
    """"""

    landed: tuple[str, ...] = ()
    still_missing: tuple[Gap, ...] = ()
    unnoticed: tuple[str, ...] = ()
    stopped: bool = False
    sentence: str = ""
    bytes_moved: int = 0

    @property
    def complete(self) -> bool:
        return not self.still_missing and not self.unnoticed and not self.stopped

    def as_dict(self) -> dict[str, Any]:
        """"""
        return {
            "landed": list(self.landed),
            "unnoticed": list(self.unnoticed),
            "still_missing": [
                {"file": gap.want.value, "why": gap.summary,
                 "fix": list(gap.fix)} for gap in self.still_missing],
            "stopped": self.stopped,
            "said": self.sentence,
            "bytes_moved": self.bytes_moved,
            "complete": self.complete,
        }

    def keys(self):
        return self.as_dict().keys()

    def __getitem__(self, key: str) -> Any:
        return self.as_dict()[key]

def close(todo: Plan, settings: Mapping[str, str], *,
          progress: Any = None,
          should_stop: Callable[[], bool] | None = None) -> Closed:
    """"""
    if todo.empty:
        return Closed(sentence="There was nothing to fetch.")

    counter = _Steps(progress)
    say = counter.say

    moving: list[Item] = []
    arrived: list[Item] = []
    for item in todo.items:
        if _has_arrived(item.fetched):
            arrived.append(item)
            continue
        if item.destination.is_file():

            say(_stub_words(item))
        moving.append(item)

    for item in arrived:
        say(f"{item.name} is already in place.")
        counter.finished_step()

    report = fetch.Report()
    if moving:
        if todo.fetched is None:
            raise SetupError(
                "this plan names files to fetch and carries no decision from "
                "farm/runpod/fetch.py behind them, so there is nothing to "
                "carry out. Build it with comfy_setup.plan()."
            )

        carry = replace(
            todo.fetched,
            items=tuple(item.fetched for item in moving),
            bytes_to_move=sum(item.bytes for item in moving),
            refusals=(),
            licences=todo.licences,
            unresolved=(),
        )
        stop: Any = _Stop(should_stop) if should_stop is not None else None
        report = fetch.run(carry, settings=settings, progress=counter,
                           stop=stop)

    trouble: dict[str, Any] = {
        one.filename.lower(): one for one in report.failed}
    for one in report.refused:
        trouble.setdefault(one.filename.lower(), one)
    named = {item.name.lower() for item in todo.items}

    blocked = tuple(one for one in report.refused
                    if one.filename.lower() not in named)

    if not report.stopped:

        while counter.done < len(todo.items):
            counter.finished_step()

    say("Asking the renderer what it can load now.")
    landed, unnoticed, unseen, unreachable = _verify(
        todo, arrived, trouble, settings, stopped=report.stopped,
        blocked=blocked)
    counter.finished_step()

    return Closed(
        landed=landed,
        still_missing=unseen,
        unnoticed=unnoticed,
        stopped=report.stopped,
        sentence=_closed_sentence(landed, unseen, unnoticed, report.stopped,
                                  blocked=blocked, unreachable=unreachable),
        bytes_moved=report.bytes_moved,
    )

def _verify(todo: Plan, arrived: list[Item],
            trouble: Mapping[str, Any],
            settings: Mapping[str, str], *, stopped: bool,
            blocked: tuple[fetch.Refusal, ...] = ()
            ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[Gap, ...], str]:
    """"""
    try:
        offered: Offered | None = fetch_offer(settings)
        unreachable = ""
    except SetupError as exc:

        offered = None
        unreachable = str(exc)

    landed: list[str] = []
    unnoticed: list[str] = []
    unseen: list[Gap] = []
    already = {item.name.lower() for item in arrived}

    for item in todo.items:
        want = item.gap.want
        stumble = trouble.get(item.name.lower())
        if offered is not None and offered.offers(want.node, want.field,
                                                  want.value):
            landed.append(want.value)
            continue
        if stumble is not None:
            unseen.append(replace(item.gap, fix=item.gap.fix + (
                stumble.why, stumble.remedy)))
            continue
        if item.destination.is_file() or item.name.lower() in already:
            unnoticed.append(want.value)
            continue
        unseen.append(replace(item.gap,
                              fix=item.gap.fix + (_why_not_here(stopped,
                                                                blocked),)))

    return tuple(landed), tuple(unnoticed), tuple(unseen), unreachable

def _why_not_here(stopped: bool, blocked: tuple[fetch.Refusal, ...]) -> str:
    """"""
    if blocked:
        return f"{blocked[0].why} {blocked[0].remedy}".strip()
    if stopped:
        return ("This run was stopped before it reached this one. Running it "
                "again picks up here.")
    return ("It did not arrive and nothing said why. Running this again "
            "retries it, continuing from whatever is already there.")

def _closed_sentence(landed: tuple[str, ...], still: tuple[Gap, ...],
                     unnoticed: tuple[str, ...], stopped: bool, *,
                     blocked: tuple[fetch.Refusal, ...] = (),
                     unreachable: str = "") -> str:
    parts: list[str] = []
    if stopped:
        parts.append("Stopped. Nothing is half-written, what had already "
                     "arrived is still there, and a file that was part way "
                     "here continues from where it stopped.")
    for one in blocked:

        parts.append(f"Nothing was fetched. {one.why} {one.remedy}".strip())
    if landed:
        parts.append(f"{len(landed)} file(s) are now loadable on this "
                     f"renderer: {', '.join(landed[:4])}"
                     + (" and more." if len(landed) > 4 else "."))
    if unnoticed and unreachable:

        parts.append(
            f"{len(unnoticed)} file(s) are on the disk. Whether this renderer "
            f"can load them was not asked, because it stopped answering: "
            f"{unreachable} Nothing here calls a gap closed on a question "
            f"that went unanswered."
        )
    elif unnoticed:
        parts.append(
            f"{len(unnoticed)} file(s) arrived on disk but the renderer does "
            f"not list them yet: {', '.join(unnoticed[:4])}. Restart ComfyUI "
            f"and check again -- it reads its model directories at startup."
        )
    if still:
        parts.append(f"{len(still)} file(s) are still missing. Each one below "
                     f"says why and what to do.")
    if not parts:
        parts.append("Nothing changed.")
    return " ".join(parts)

class _Stop:
    """"""

    POLL_SECONDS = 0.1

    def __init__(self, asked: Callable[[], bool]) -> None:
        self._asked = asked

    def is_set(self) -> bool:
        return bool(self._asked())

    def wait(self, timeout: float | None = None) -> bool:
        """"""
        deadline = (None if timeout is None
                    else time.monotonic() + max(0.0, float(timeout)))
        while True:
            if self.is_set():
                return True
            if deadline is None:
                time.sleep(self.POLL_SECONDS)
                continue
            left = deadline - time.monotonic()
            if left <= 0:
                return False
            time.sleep(min(self.POLL_SECONDS, left))

class _Steps:
    """"""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.done = 0

    def say(self, sentence: str) -> None:
        _sayer(self._inner)(sentence)

    def finished_step(self) -> None:
        self.done += 1
        _step(self._inner)

def _value(settings: Mapping[str, str], key: str, default: str = "") -> str:
    """"""
    found = str(settings.get(key, "") or "").strip()
    return found or default

def _sayer(progress: Any) -> Callable[[str], None]:
    """"""
    if progress is None or not hasattr(progress, "say"):
        return lambda _sentence: None
    return progress.say

def _step(progress: Any) -> None:
    if progress is not None and hasattr(progress, "finished_step"):
        progress.finished_step()

def _bytes_words(count: int) -> str:
    """"""
    size = float(count or 0)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            if unit == "bytes":
                return f"{int(size)} bytes"
            return f"{size:.1f} {unit}"
        size /= 1000.0
    return f"{size:.1f} GB"
