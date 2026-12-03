""""""
from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

PREFIX = "scai1"
ALLOWED_HOSTS = ("huggingface", "civitai")
AGE_FLOOR = 21

MIN_DIM, MAX_DIM, DEFAULT_W, DEFAULT_H = 256, 4096, 1024, 1360
MAX_STEPS, DEFAULT_STEPS = 150, 20
MAX_CFG, DEFAULT_CFG = 30.0, 1.0
MAX_STRENGTH = 3.0

KINDS = ("recipe_pack", "cast_entry", "story", "world", "studio")

WORLD_PASSTHROUGH_KEYS = {
    "kind", "format", "name", "world", "identity", "form", "grammar",
    "doctrine", "ladder", "gates", "locale", "recipes", "defaults", "cast",
    "models", "meta",
}
SUBJECT_FORMS = ("person", "creature", "object")

@dataclass
class Repair:
    """"""
    where: str
    was: Any
    now: Any
    why: str

    def __str__(self) -> str:
        if self.now is None:
            return f"{self.where}: removed — {self.why}"

        return f"{self.where}: {self.was!r} -> {self.now!r} — {self.why}"

@dataclass
class Loaded:
    doc: dict
    repairs: list[Repair] = field(default_factory=list)
    damaged: bool = False   

    @property
    def kind(self) -> str:
        return str(self.doc.get("kind") or "")

    @property
    def usable(self) -> bool:
        """"""
        return bool(self.doc)

    def summary(self) -> str:
        """"""
        if not self.usable:
            return "nothing readable in that"
        bits = [self.kind or "unknown"]
        if self.kind == "recipe_pack":
            bits.append(f"{len(self.doc.get('recipes', []))} recipe(s)")
            if filled := self.doc.get("slots"):
                bits.append(f"{len(filled)} slot(s) filled")
        elif self.kind == "story":
            bits.append(f"{len(self.doc.get('shots', []))} shot(s)")
            bits.append(f"{len(self.doc.get('roles', []))} role(s) to fill")
        elif self.kind == "cast_entry":
            bits.append(str(self.doc.get("type") or "?"))
        if self.repairs:
            bits.append(f"{len(self.repairs)} repair(s)")
        if self.damaged:
            bits.append("DAMAGED IN TRANSIT")
        return " · ".join(bits)

def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:8]

def write(doc: dict) -> str:
    """"""
    raw = json.dumps(doc, separators=(",", ":"), sort_keys=True).encode("utf-8")
    packed = gzip.compress(raw, mtime=0)  
    payload = base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")
    return f"{PREFIX}.{payload}.{_digest(raw)}"

def _unwrap(text: str) -> tuple[dict, list[Repair], bool]:
    """"""
    repairs: list[Repair] = []
    
    cleaned = re.sub(r"\s+", "", text.strip())
    parts = cleaned.split(".")
    if len(parts) < 2:
        return {}, [Repair("envelope", text[:40], None, "not a drop-in line")], False

    prefix, payload = parts[0], parts[1]
    checksum = parts[2] if len(parts) > 2 else ""

    if prefix != PREFIX:
        
        repairs.append(Repair("envelope", prefix, PREFIX,
                              f"made by a different build ({prefix}); read anyway"))
    try:
        packed = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        raw = gzip.decompress(packed)
    except (binascii.Error, gzip.BadGzipFile, OSError, ValueError):
        return {}, repairs + [Repair(
            "payload", None, None,
            "could not be decoded — copy the whole line again")], True

    damaged = bool(checksum) and _digest(raw) != checksum
    if damaged:
        repairs.append(Repair("checksum", checksum, _digest(raw),
                              "damaged in transit — some fields may be wrong"))
    try:
        doc = json.loads(raw)
    except json.JSONDecodeError:
        return {}, repairs + [Repair("payload", None, None,
                                     "decoded but is not readable")], damaged
    if not isinstance(doc, dict):
        return {}, repairs + [Repair("payload", type(doc).__name__, None,
                                     "is not a drop-in document")], damaged
    return doc, repairs, damaged

def _text(doc: dict, key: str, default: str, out: list[Repair], where: str) -> str:
    v = doc.get(key)
    if isinstance(v, str) and v.strip():
        return v.strip()
    if isinstance(v, str):

        if default:
            out.append(Repair(_at(where, key), v, default, "was empty"))
        return default
    if v is None:
        if default:
            out.append(Repair(_at(where, key), None, default, "was missing"))
        return default
    coerced = str(v).strip() or default
    out.append(Repair(_at(where, key), v, coerced, "was not text"))
    return coerced

def _number(doc: dict, key: str, default, lo, hi, out: list[Repair],
            where: str, cast: Any = int):
    v = doc.get(key)
    if v is None:
        out.append(Repair(_at(where, key), None, default, "was missing"))
        return default
    try:
        n = cast(v)
    except (TypeError, ValueError):
        out.append(Repair(_at(where, key), v, default, "was not a number"))
        return default
    if n < lo or n > hi:
        clamped = min(max(n, lo), hi)
        out.append(Repair(_at(where, key), n, clamped, f"outside {lo}–{hi}"))
        return clamped
    return n

def _at(where: str, key: str) -> str:
    """"""
    return f"{where}.{key}" if where else key

def _map(doc: dict, key: str, out: list[Repair], where: str) -> dict:
    """"""
    v = doc.get(key)
    if isinstance(v, dict):
        return v
    if v is not None:
        out.append(Repair(_at(where, key), f"<{type(v).__name__}>", {},
                          "was not a map"))
    return {}

def _drop_unknown(doc: dict, allowed: set[str], out: list[Repair], where: str) -> dict:
    """"""
    kept = {}
    for k, v in doc.items():
        if k in allowed or k.startswith("_"):   
            kept[k] = v
        else:
            out.append(Repair(_at(where, k), v if not isinstance(v, (dict, list))
                              else f"<{type(v).__name__}>", None,
                              "not a field this build knows; dropped"))
    return kept

RECIPE_KEYS = {"id", "label", "base", "engine", "steps", "cfg", "sampler",
               "scheduler", "loras"}
MODEL_KEYS = {"source", "model_id", "version_id", "repo", "revision", "file",
              "dest", "sha256", "bytes", "licence", "license", "token_env"}

SLOT_NAME = re.compile(r"^[a-z][a-z0-9_-]*$")
ADAPTER_SUFFIX = ".safetensors"

def _carry_comments(src: dict, dst: dict) -> dict:
    """"""
    for k, v in src.items():
        if k.startswith("_") and k not in dst:
            dst[k] = v
    return dst

def _repair_recipe(r: Any, i: int, out: list[Repair]) -> dict | None:
    where = f"recipes[{i}]"
    if not isinstance(r, dict):
        out.append(Repair(where, f"<{type(r).__name__}>", None, "is not a recipe"))
        return None
    r = _drop_unknown(r, RECIPE_KEYS, out, where)
    rid = _text(r, "id", f"recipe-{i + 1}", out, where)
    recipe = {
        "id": re.sub(r"[^a-z0-9._-]+", "-", rid.lower()).strip("-") or f"recipe-{i + 1}",
        "label": _text(r, "label", rid, out, where),

        "base": _text(r, "base", "", out, where),
        "engine": _text(r, "engine", "ksampler", out, where),
        "steps": _number(r, "steps", DEFAULT_STEPS, 1, MAX_STEPS, out, where),
        "cfg": _number(r, "cfg", DEFAULT_CFG, 0.0, MAX_CFG, out, where, float),
        "sampler": _text(r, "sampler", "euler", out, where),
        "scheduler": _text(r, "scheduler", "simple", out, where),
        "loras": [],
    }
    if recipe["id"] != rid:
        out.append(Repair(f"{where}.id", rid, recipe["id"], "made filename-safe"))
    if not recipe["base"]:
        out.append(Repair(f"{where}.base", r.get("base"), None,
                          "names no checkpoint — this recipe cannot render until "
                          "you set one"))

    raw_loras = r.get("loras")
    if raw_loras is not None and not isinstance(raw_loras, list):
        out.append(Repair(f"{where}.loras", f"<{type(raw_loras).__name__}>", [],
                          "was not a list"))
        raw_loras = []
    for j, entry in enumerate(raw_loras or []):
        spot = f"{where}.loras[{j}]"

        if isinstance(entry, str):
            out.append(Repair(spot, entry, [entry, 1.0], "had no strength"))
            recipe["loras"].append([entry, 1.0])
            continue
        if not isinstance(entry, (list, tuple)) or not entry:
            out.append(Repair(spot, f"<{type(entry).__name__}>", None, "is not an adapter"))
            continue
        name = str(entry[0]).strip()
        if not name:
            out.append(Repair(spot, entry, None, "names no adapter"))
            continue
        parts = list(entry)
        raw_strength = parts[1] if len(parts) > 1 else 1.0
        try:
            strength = float(raw_strength)
        except (TypeError, ValueError):
            out.append(Repair(f"{spot}[1]", raw_strength, 1.0, "was not a number"))
            strength = 1.0
        if abs(strength) > MAX_STRENGTH:
            clamped = MAX_STRENGTH if strength > 0 else -MAX_STRENGTH
            out.append(Repair(f"{spot}[1]", strength, clamped, "beyond a usable range"))
            strength = clamped
        recipe["loras"].append([name, strength])
    return _carry_comments(r, recipe)

def _repair_model(m: Any, i: int, out: list[Repair]) -> dict | None:
    where = f"models[{i}]"
    if not isinstance(m, dict):
        out.append(Repair(where, f"<{type(m).__name__}>", None, "is not a model entry"))
        return None
    m = _drop_unknown(m, MODEL_KEYS, out, where)
    source = str(m.get("source") or "").strip().lower()
    if source not in ALLOWED_HOSTS:
        
        out.append(Repair(f"{where}.source", m.get("source"), None,
                          f"only {' and '.join(ALLOWED_HOSTS)} are fetched; entry dropped"))
        return None
    entry: dict[str, Any] = {"source": source,
                             "dest": _text(m, "dest", "models/loras", out, where)}
    for k in ("model_id", "version_id", "bytes"):
        if m.get(k) is not None:
            entry[k] = _number(m, k, 0, 0, 2**63, out, where)
    for k in ("repo", "revision", "file", "sha256", "token_env"):
        if m.get(k) is not None:
            entry[k] = _text(m, k, "", out, where)
    if m.get("license") is not None and m.get("licence") is None:

        out.append(Repair(f"{where}.license", "license", "licence",
                          "spelled the US way; read as `licence`"))
    lic = m.get("licence") or m.get("license")
    if isinstance(lic, dict):
        entry["licence"] = lic
    elif lic is not None:

        out.append(Repair(f"{where}.licence", lic, None,
                          "is not a licence block; dropped"))
    return _carry_comments(m, entry)

def _repair_cast_entry(doc: dict, out: list[Repair]) -> dict:
    kind_type = str(doc.get("type") or "").strip().lower()
    if kind_type not in ("actor", "costume"):
        guess = "costume" if doc.get("pieces") else "actor"
        out.append(Repair("type", doc.get("type"), guess, "was not actor or costume"))
        kind_type = guess

    fixed: dict[str, Any] = {"kind": "cast_entry", "type": kind_type,
                             "world": _text(doc, "world", "rpg", out, "cast_entry")}

    if kind_type == "costume":
        allowed = {"kind", "format", "type", "world", "label", "pieces", "wear"}
        doc = _drop_unknown(doc, allowed, out, "")
        fixed["label"] = _text(doc, "label", "Untitled costume", out, "")
        fixed["pieces"] = []
        for i, p in enumerate(doc.get("pieces") or []):
            if not isinstance(p, dict) or not str(p.get("garment") or "").strip():
                out.append(Repair(f"pieces[{i}]", p if not isinstance(p, dict) else "<dict>",
                                  None, "names no garment"))
                continue
            fixed["pieces"].append({
                "garment": str(p["garment"]).strip(),
                "colour": str(p.get("colour") or p.get("color") or "").strip(),
                "material": str(p.get("material") or "").strip(),
            })
        if not fixed["pieces"]:
            out.append(Repair("pieces", [], [], "is empty — nothing will be worn"))
        if doc.get("wear"):
            fixed["wear"] = str(doc["wear"]).strip()
        return _carry_comments(doc, fixed)

    allowed = {"kind", "format", "type", "world", "subject_form", "apparent_age",
               "lore_age", "attributes", "identity_sentence", "soul"}
    doc = _drop_unknown(doc, allowed, out, "")

    form = str(doc.get("subject_form") or "").strip().lower()
    if form not in SUBJECT_FORMS:
        if doc.get("subject_form") is not None:
            out.append(Repair("subject_form", doc.get("subject_form"), "person",
                              "was not person, creature or object"))
        form = "person"   
    fixed["subject_form"] = form

    if form == "person":
        age = doc.get("apparent_age")
        stated = age if isinstance(age, (int, float)) and not isinstance(age, bool) else None
        if stated is not None and int(stated) >= AGE_FLOOR:
            fixed["apparent_age"] = int(stated)
        else:
            out.append(Repair(
                "apparent_age", age, None,
                f"no age at or above {AGE_FLOOR} was stated — left unset, so this "
                f"actor cannot render until you set one"))
    elif doc.get("apparent_age") is not None:
        out.append(Repair("apparent_age", doc.get("apparent_age"), None,
                          f"a {form} has no apparent age; removed"))

    lore = doc.get("lore_age")
    if isinstance(lore, (int, float)) and not isinstance(lore, bool):
        fixed["lore_age"] = int(lore)
    elif lore is not None:

        out.append(Repair("lore_age", lore, None, "is not a number; removed"))
    attrs = doc.get("attributes")
    fixed["attributes"] = ({str(k): str(v) for k, v in attrs.items()}
                           if isinstance(attrs, dict) else {})
    if not isinstance(attrs, dict) and attrs is not None:
        out.append(Repair("attributes", f"<{type(attrs).__name__}>", {}, "was not a map"))
    fixed["identity_sentence"] = _text(doc, "identity_sentence", "", out, "")
    fixed["soul"] = _text(doc, "soul", "", out, "")
    return _carry_comments(doc, fixed)

def _repair_story(doc: dict, out: list[Repair]) -> dict:
    allowed = {"kind", "format", "world", "meta", "roles", "setting", "shots", "defaults"}
    doc = _drop_unknown(doc, allowed, out, "")
    fixed: dict[str, Any] = {
        "kind": "story",
        "world": _text(doc, "world", "rpg", out, ""),
        "meta": _map(doc, "meta", out, ""),
        "roles": [],
        "setting": _map(doc, "setting", out, ""),
        "shots": [],
    }
    seen: set[str] = set()
    for i, r in enumerate(doc.get("roles") or []):
        if not isinstance(r, dict):
            out.append(Repair(f"roles[{i}]", f"<{type(r).__name__}>", None, "is not a role"))
            continue
        key = re.sub(r"[^a-z0-9_]+", "_", str(r.get("key") or f"role_{i+1}").lower())
        if key in seen:
            key = f"{key}_{i+1}"
            out.append(Repair(f"roles[{i}].key", r.get("key"), key, "was already used"))
        seen.add(key)
        needs = str(r.get("needs") or "actor").lower()
        if needs not in ("actor", "costume"):
            out.append(Repair(f"roles[{i}].needs", r.get("needs"), "actor",
                              "was not actor or costume"))
            needs = "actor"
        fixed["roles"].append({"key": key, "needs": needs,
                               "hint": str(r.get("hint") or "").strip()})

    for i, s in enumerate(doc.get("shots") or []):
        where = f"shots[{i}]"
        if not isinstance(s, dict):
            out.append(Repair(where, f"<{type(s).__name__}>", None, "is not a shot"))
            continue
        beat = str(s.get("beat") or "").strip()
        if not beat:
            out.append(Repair(where, "<no beat>", None, "says nothing to render"))
            continue
        role = str(s.get("role") or "").strip()
        if role and role not in seen:
            out.append(Repair(f"{where}.role", role, None,
                              "names a role this story never declared; unbound"))
            role = ""
        fixed["shots"].append({
            "beat": beat,
            "camera": str(s.get("camera") or "").strip(),
            "framing": str(s.get("framing") or "9:16").strip(),
            "role": role,
        })
    if not fixed["shots"]:
        out.append(Repair("shots", [], [], "is empty — this story renders nothing"))

    d = _map(doc, "defaults", out, "")
    fixed["defaults"] = {
        "recipe": str(d.get("recipe") or "").strip(),
        "width": _number(d, "width", DEFAULT_W, MIN_DIM, MAX_DIM, out, "defaults"),
        "height": _number(d, "height", DEFAULT_H, MIN_DIM, MAX_DIM, out, "defaults"),
    }
    return _carry_comments(doc, fixed)

def _repair_slots(raw: Any, out: list[Repair]) -> dict:
    """"""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        out.append(Repair("slots", f"<{type(raw).__name__}>", {},
                          "is not a map of slot name to filename"))
        return {}

    filled: dict[str, str] = {}
    for name, value in raw.items():
        where = f"slots.{name}"
        if name.startswith("_"):
            continue
        if not SLOT_NAME.match(str(name)):
            out.append(Repair(where, value, None,
                              "is not a slot name; use lower-case letters, "
                              "digits, - and _, starting with a letter"))
            continue
        if isinstance(value, (list, tuple)):
            
            out.append(Repair(where, list(value), None,
                              "carries a strength; a pack fills a slot with a "
                              "filename and nothing else, because the weight "
                              "beside it was measured and shipped"))
            continue
        filename = str(value or "").strip()
        if not filename.endswith(ADAPTER_SUFFIX):
            out.append(Repair(where, value, None,
                              f"does not end in {ADAPTER_SUFFIX}, so it names "
                              f"no adapter file"))
            continue
        if filename.startswith(("/", "\\")) or ".." in filename:
            out.append(Repair(where, value, None,
                              "is a path rather than a filename; an adapter is "
                              "named as the engine already sees it"))
            continue
        filled[str(name)] = filename
    return filled

def _repair_recipe_pack(doc: dict, out: list[Repair]) -> dict:
    allowed = {"kind", "format", "meta", "recipes", "models", "slots"}
    doc = _drop_unknown(doc, allowed, out, "")
    fixed: dict[str, Any] = {
        "kind": "recipe_pack",
        "meta": _map(doc, "meta", out, ""),
        "recipes": [], "models": [], "slots": _repair_slots(doc.get("slots"), out),
    }
    for i, r in enumerate(doc.get("recipes") or []):
        got = _repair_recipe(r, i, out)
        if got:
            fixed["recipes"].append(got)
    if not fixed["recipes"]:
        out.append(Repair("recipes", [], [], "is empty — nothing to render with"))
    for i, m in enumerate(doc.get("models") or []):
        got = _repair_model(m, i, out)
        if got:
            fixed["models"].append(got)
    return _carry_comments(doc, fixed)

def read(text: str) -> Loaded:
    """"""
    if not text or not text.strip():
        return Loaded({}, [Repair("input", None, None, "was empty")])

    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            doc = json.loads(stripped)
            repairs: list[Repair] = []
            damaged = False
        except json.JSONDecodeError as exc:
            return Loaded({}, [Repair(
                "input", None, None,
                f"is not readable JSON — {exc.msg} at line {exc.lineno}")])
        if not isinstance(doc, dict):
            return Loaded({}, [Repair("input", type(doc).__name__, None,
                                      "is not a drop-in document")])
    else:
        doc, repairs, damaged = _unwrap(stripped)
        if not doc:
            return Loaded({}, repairs, damaged)

    kind = str(doc.get("kind") or "").strip().lower()
    if kind not in KINDS:
        guess = ("recipe_pack" if doc.get("recipes") else
                 "story" if doc.get("shots") else
                 "cast_entry" if (doc.get("attributes") or doc.get("pieces")) else "")
        if guess:
            repairs.append(Repair("kind", doc.get("kind"), guess,
                                  "was missing or unknown; inferred from its fields"))
            kind = guess
        else:
            repairs.append(Repair("kind", doc.get("kind"), None,
                                  "is not a kind this build knows"))
            return Loaded({}, repairs, damaged)

    handler = {"recipe_pack": _repair_recipe_pack,
               "cast_entry": _repair_cast_entry,
               "story": _repair_story}.get(kind)
    if handler is None:

        doc = _drop_unknown(doc, WORLD_PASSTHROUGH_KEYS, repairs, "")
        if isinstance(doc.get("models"), list):
            kept = []
            for i, m in enumerate(doc["models"]):
                got = _repair_model(m, i, repairs)
                if got:
                    kept.append(got)
            doc["models"] = kept
        if isinstance(doc.get("cast"), list):
            doc["cast"] = [_repair_cast_entry(c, repairs)
                           for c in doc["cast"] if isinstance(c, dict)]
        return Loaded(doc, repairs, damaged)

    fixed = handler(doc, repairs)
    fixed["format"] = 1
    return Loaded(fixed, repairs, damaged)
