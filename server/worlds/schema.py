""""""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from server.worlds import gates as gate_registry

BLOCKS = ("identity", "form", "grammar", "doctrine", "ladder", "gates")

DEFAULT_LOCALE = "en"

IDENTITY_FIELDS = (
    "noun",
    "noun_plural",
    "wall_title",
    "page_label",
    "wardrobe_label",
    "outfit_noun",
    "scene_word",
    "age_label",
    "look_label",
    "subject_noun",
    "subject_noun_plural",
)

RUNG_FIELDS = (
    "label",
    "wardrobe",
    "hands",
    "camera",
    "light",
    "presence_face",
    "presence_body",
)

class WorldValidationError(Exception):
    """"""

@dataclass(frozen=True)
class Option:
    """"""

    key: str
    value: str
    label: str
    group: str | None = None

@dataclass(frozen=True)
class Axis:
    """"""

    key: str
    label: str
    options: tuple[Option, ...]
    bank: str | None = None

@dataclass(frozen=True)
class DetailField:
    """"""

    key: str
    label: str
    placeholder: str | None = None

@dataclass(frozen=True)
class Identity:
    """"""

    noun: str
    noun_plural: str
    wall_title: str
    page_label: str
    wardrobe_label: str
    outfit_noun: str
    scene_word: str
    age_label: str
    look_label: str
    subject_noun: str
    subject_noun_plural: str

@dataclass(frozen=True)
class Form:
    """"""

    axes: tuple[Axis, ...]
    detail_fields: tuple[DetailField, ...] = ()

    def axis(self, key: str) -> Axis | None:
        return next((a for a in self.axes if a.key == key), None)

    @property
    def axis_keys(self) -> frozenset[str]:
        return frozenset(a.key for a in self.axes)

    @property
    def detail_keys(self) -> frozenset[str]:
        return frozenset(d.key for d in self.detail_fields)

@dataclass(frozen=True)
class Grammar:
    """"""

    slots: tuple[str, ...]
    prose: dict[str, dict[str, str]] = field(default_factory=dict)

@dataclass(frozen=True)
class Doctrine:
    """"""

    register: str
    boundary: str
    subject_noun_ref: str
    presentation: str = ""

@dataclass(frozen=True)
class Rung:
    """"""

    level: int
    label: str
    wardrobe: str
    hands: str
    camera: str
    light: str
    presence_face: str
    presence_body: str

@dataclass(frozen=True)
class Ladder:
    """"""

    name: str
    rungs: tuple[Rung, ...]

@dataclass(frozen=True)
class World:
    """"""

    id: str
    identity: Identity
    form: Form
    grammar: Grammar
    doctrine: Doctrine
    ladder: Ladder
    gates: dict[str, int | bool]
    locales: dict[str, dict[str, str]] = field(default_factory=dict)

def load_json_schema(block: str) -> dict:
    """"""
    if block == "gates":
        return gate_registry.json_schema()
    raise WorldValidationError(
        f"load_json_schema({block!r}): no compiled schema is published for that "
        f"block. Published blocks: 'gates'. Every other block is checked by "
        f"schema.check_{block if block in BLOCKS else '<block>'}(), which names "
        f"the offending field directly."
    )

def check_identity(doc: Any, *, where: str) -> Identity:
    """"""
    mapping = _mapping(doc, where=where)
    _reject_unknown(mapping, IDENTITY_FIELDS, where=where)
    values = {f: _text(mapping, f, where=where) for f in IDENTITY_FIELDS}
    return Identity(**values)

def check_form(doc: Any, *, where: str) -> Form:
    """"""
    mapping = _mapping(doc, where=where)
    _reject_unknown(mapping, ("axes", "detail_fields"), where=where)
    raw_axes = _sequence(mapping, "axes", where=where, minimum=1)
    axes = tuple(
        _axis(entry, where=f"{where} axes[{i}]") for i, entry in enumerate(raw_axes)
    )
    _reject_duplicates(
        (a.key for a in axes), what="axis key", where=f"{where} axes"
    )
    raw_details = mapping.get("detail_fields") or []
    if not isinstance(raw_details, list):
        raise WorldValidationError(
            f"{where}: `detail_fields` is {type(raw_details).__name__}, and it "
            f"must be a list. Remove the key entirely if this world has no "
            f"free-text fields."
        )
    details = tuple(
        _detail_field(entry, where=f"{where} detail_fields[{i}]")
        for i, entry in enumerate(raw_details)
    )
    _reject_duplicates(
        (d.key for d in details),
        what="detail field key",
        where=f"{where} detail_fields",
    )
    collision = sorted(
        frozenset(d.key for d in details) & frozenset(a.key for a in axes)
    )
    if collision:
        raise WorldValidationError(
            f"{where}: {collision} name both an axis and a detail field. One "
            f"key stores one thing; a record cannot hold a dropdown value and "
            f"a free-text line under the same name. Rename one of them."
        )
    return Form(axes=axes, detail_fields=details)

def check_bank(doc: Any, *, where: str) -> tuple[Option, ...]:
    """"""
    mapping = _mapping(doc, where=where)
    _reject_unknown(mapping, ("options", "groups"), where=where)
    sources = [s for s in ("options", "groups") if s in mapping]
    if len(sources) != 1:
        raise WorldValidationError(
            f"{where}: this bank names {sorted(sources) or 'no'} option source, "
            f"and it must name exactly one of `options` or `groups`. A bank "
            f"with both leaves the dropdown's contents decided by which one the "
            f"loader happens to read first."
        )
    if "options" in mapping:
        raw = _sequence(mapping, "options", where=where, minimum=1)
        options = tuple(
            _option(o, where=f"{where} options[{i}]") for i, o in enumerate(raw)
        )
    else:
        options = _grouped_options(mapping["groups"], where=f"{where} groups")
    _reject_duplicates((o.key for o in options), what="option key", where=where)
    return options

def check_locale_table(doc: Any, *, where: str) -> dict[str, str]:
    """"""
    return _string_map(doc, where=where)

def check_grammar(doc: Any, *, where: str) -> Grammar:
    """"""
    mapping = _mapping(doc, where=where)
    _reject_unknown(mapping, ("identity_sentence",), where=where)
    sentence = _mapping(
        mapping.get("identity_sentence"), where=f"{where} identity_sentence"
    )
    _reject_unknown(sentence, ("slots", "prose"), where=f"{where} identity_sentence")
    raw_slots = _sequence(
        sentence, "slots", where=f"{where} identity_sentence", minimum=1
    )
    slots: list[str] = []
    for i, slot in enumerate(raw_slots):
        if not isinstance(slot, str) or not slot.strip():
            raise WorldValidationError(
                f"{where}: identity_sentence.slots[{i}] is {slot!r}, and every "
                f"slot must be a non-empty composer name. Write the list as "
                f"`slots: [subject, origin, build, hair, anchor]`."
            )
        slots.append(slot.strip())
    _reject_duplicates(
        slots, what="slot", where=f"{where} identity_sentence.slots"
    )
    prose = _prose(
        sentence.get("prose") or {}, where=f"{where} identity_sentence.prose"
    )
    return Grammar(slots=tuple(slots), prose=prose)

def check_doctrine(doc: Any, *, where: str) -> Doctrine:
    """"""
    mapping = _mapping(doc, where=where)
    _reject_unknown(
        mapping,
        ("register", "boundary", "subject_grammar", "presentation"),
        where=where,
    )
    register = _text(mapping, "register", where=where)
    boundary = _text(mapping, "boundary", where=where)
    subject_grammar = _mapping(
        mapping.get("subject_grammar"), where=f"{where} subject_grammar"
    )
    _reject_unknown(subject_grammar, ("noun",), where=f"{where} subject_grammar")
    noun_ref = _text(subject_grammar, "noun", where=f"{where} subject_grammar")
    if noun_ref != "subject_noun":
        raise WorldValidationError(
            f"{where}: subject_grammar.noun is {noun_ref!r}, and the only value "
            f"this field accepts is 'subject_noun'. It names Identity's field "
            f"rather than carrying a word of its own, because a doctrine able "
            f"to state its own noun could disagree with the noun every prompt "
            f"in this world opens on. Set the word in identity.yaml instead."
        )
    raw_presentation = mapping.get("presentation")
    if raw_presentation is not None and (
        not isinstance(raw_presentation, str) or not raw_presentation.strip()
    ):
        raise WorldValidationError(
            f"{where}: presentation is {type(raw_presentation).__name__}, and "
            f"it must be a non-empty block of prose written the way `register` "
            f"and `boundary` are. Remove the key entirely if this world has no "
            f"visual tradition to state yet; an empty one reaches the writer as "
            f"a heading with nothing under it."
        )
    return Doctrine(
        register=register,
        boundary=boundary,
        subject_noun_ref=noun_ref,
        presentation=raw_presentation.strip() if raw_presentation else "",
    )

def check_ladder(doc: Any, *, where: str) -> Ladder:
    """"""
    mapping = _mapping(doc, where=where)
    _reject_unknown(mapping, ("name", "rungs"), where=where)
    name = _text(mapping, "name", where=where)
    raw_rungs = _sequence(mapping, "rungs", where=where, minimum=1)
    rungs = tuple(
        _rung(entry, where=f"{where} rungs[{i}]") for i, entry in enumerate(raw_rungs)
    )
    levels = [r.level for r in rungs]
    if levels != list(range(1, len(levels) + 1)):
        raise WorldValidationError(
            f"{where}: rung levels are {levels}, and they must run 1 to "
            f"{len(levels)} in order with no gap and no repeat. A story's "
            f"ceiling is a rung number, so a gap makes the number an operator "
            f"asked for mean two different rungs."
        )
    return Ladder(name=name, rungs=rungs)

def check_gates(doc: Any, *, where: str) -> dict[str, int | bool]:
    """"""
    if doc is None:
        doc = {}
    mapping = _mapping(doc, where=where)
    _reject_unknown(mapping, ("gates",), where=where)
    raw = mapping.get("gates")
    if raw is None:
        raw = []
    if not isinstance(raw, list):
        raise WorldValidationError(
            f"{where}: `gates` is {type(raw).__name__}, and it must be a list "
            f"of entries such as `- id: minimum_age`. An empty list is valid "
            f"and selects nothing; every gate still applies at the engine's "
            f"own floor."
        )
    selected: dict[str, int] = {}
    for i, entry in enumerate(raw):
        gate_id, floor = _gate_entry(entry, where=f"{where} gates[{i}]")
        if gate_id in selected:
            raise WorldValidationError(
                f"{where}: gate {gate_id!r} is named twice. Two entries for one "
                f"gate leave which floor applies decided by list order, which "
                f"is not a thing a world file should be able to express."
            )
        if floor is not None:
            selected[gate_id] = floor
        else:
            selected.setdefault(gate_id, gate_registry.REGISTRY[gate_id].floor or 0)
    return gate_registry.applied(selected)

def _gate_entry(entry: Any, *, where: str) -> tuple[str, int | None]:
    """"""
    mapping = _mapping(entry, where=where)
    _reject_unknown(mapping, ("id", "floor"), where=where)
    gate_id = _text(mapping, "id", where=where)
    if gate_id not in gate_registry.REGISTRY:
        raise WorldValidationError(
            f"{where}: {gate_id!r} is not a gate this engine defines. Known "
            f"gates: {sorted(gate_registry.REGISTRY)}. A new safety property is "
            f"an engine change read by every world at once, never something a "
            f"world file can introduce on its own -- see adr/0003."
        )
    gate = gate_registry.REGISTRY[gate_id]
    if "floor" not in mapping:
        return gate_id, None
    if not gate.tunes:
        raise WorldValidationError(
            f"{where}: gate {gate_id!r} carries a `floor`, and it has nothing "
            f"tunable -- {gate.summary}. It is on for every world and there is "
            f"no number to move. Remove the `floor` line."
        )
    floor = mapping["floor"]
    if isinstance(floor, bool) or not isinstance(floor, int):
        raise WorldValidationError(
            f"{where}: floor is {floor!r}, and it must be a whole number of "
            f"years. Write `floor: {gate.floor}` or higher."
        )
    assert gate.floor is not None  
    if floor < gate.floor:
        raise WorldValidationError(
            f"{where}: floor is {floor}, below this engine's floor of "
            f"{gate.floor} for {gate_id!r}. The field raises a floor and never "
            f"lowers one, so there is no value under {gate.floor} that this "
            f"world could load with. Write {gate.floor} or higher."
        )
    return gate_id, floor

def _axis(entry: Any, *, where: str) -> Axis:
    """"""
    mapping = _mapping(entry, where=where)
    _reject_unknown(mapping, ("key", "label", "options", "groups", "bank"), where=where)
    key = _text(mapping, "key", where=where)
    label = _text(mapping, "label", where=where)
    sources = [s for s in ("options", "groups", "bank") if s in mapping]
    if len(sources) != 1:
        raise WorldValidationError(
            f"{where}: axis {key!r} names {sorted(sources) or 'no'} option "
            f"source, and it must name exactly one of `options`, `groups` or "
            f"`bank`. Two sources leave the dropdown's contents decided by "
            f"which one the loader happens to read first."
        )
    if "bank" in mapping:

        return Axis(
            key=key, label=label, options=(), bank=_text(mapping, "bank", where=where)
        )
    if "options" in mapping:
        raw = _sequence(mapping, "options", where=where, minimum=1)
        options = tuple(
            _option(o, where=f"{where} options[{i}]") for i, o in enumerate(raw)
        )
    else:
        options = _grouped_options(mapping["groups"], where=f"{where} groups")
    _reject_duplicates(
        (o.key for o in options), what="option key", where=f"{where} ({key})"
    )
    return Axis(key=key, label=label, options=options)

def _grouped_options(raw: Any, *, where: str) -> tuple[Option, ...]:
    """"""
    if not isinstance(raw, list) or not raw:
        raise WorldValidationError(
            f"{where}: `groups` is {raw!r}, and it must be a non-empty list of "
            f"`- label: ... options: [...]` entries."
        )
    options: list[Option] = []
    for i, group in enumerate(raw):
        mapping = _mapping(group, where=f"{where}[{i}]")
        _reject_unknown(mapping, ("label", "options"), where=f"{where}[{i}]")
        group_label = _text(mapping, "label", where=f"{where}[{i}]")
        inner = _sequence(mapping, "options", where=f"{where}[{i}]", minimum=1)
        options.extend(
            _option(o, where=f"{where}[{i}] options[{j}]", group=group_label)
            for j, o in enumerate(inner)
        )
    return tuple(options)

def _option(entry: Any, *, where: str, group: str | None = None) -> Option:
    """"""
    mapping = _mapping(entry, where=where)
    _reject_unknown(mapping, ("key", "value", "label"), where=where)
    return Option(
        key=_text(mapping, "key", where=where),
        value=_text(mapping, "value", where=where),
        label=_text(mapping, "label", where=where),
        group=group,
    )

def _detail_field(entry: Any, *, where: str) -> DetailField:
    mapping = _mapping(entry, where=where)
    _reject_unknown(mapping, ("key", "label", "placeholder"), where=where)
    placeholder = mapping.get("placeholder")
    if placeholder is not None and (
        not isinstance(placeholder, str) or not placeholder.strip()
    ):
        raise WorldValidationError(
            f"{where}: placeholder is {placeholder!r}. Give it a locale key or "
            f"remove the line; an empty placeholder renders as a blank hint "
            f"that looks like a missing translation."
        )
    return DetailField(
        key=_text(mapping, "key", where=where),
        label=_text(mapping, "label", where=where),
        placeholder=placeholder,
    )

def _rung(entry: Any, *, where: str) -> Rung:
    """"""
    mapping = _mapping(entry, where=where)
    _reject_unknown(mapping, ("level",) + RUNG_FIELDS, where=where)
    level = mapping.get("level")
    if isinstance(level, bool) or not isinstance(level, int) or level < 1:
        raise WorldValidationError(
            f"{where}: level is {level!r}, and it must be a whole number from 1 "
            f"upward. The dial is 1-based because rung 1 is the establishing "
            f"look every later beat is judged against."
        )
    return Rung(
        level=level, **{f: _text(mapping, f, where=where) for f in RUNG_FIELDS}
    )

def _prose(raw: Any, *, where: str) -> dict[str, dict[str, str]]:
    """"""
    mapping = _mapping(raw, where=where)
    out: dict[str, dict[str, str]] = {}
    for axis_key, entries in mapping.items():
        if not isinstance(axis_key, str) or not axis_key.strip():
            raise WorldValidationError(
                f"{where}: {axis_key!r} is not an axis name. Every key at this "
                f"level names an axis Form defines."
            )
        out[axis_key] = _string_map(entries, where=f"{where}.{axis_key}")
    return out

def _string_map(raw: Any, *, where: str) -> dict[str, str]:
    """"""
    mapping = _mapping(raw, where=where)
    out: dict[str, str] = {}
    for key, value in mapping.items():
        if not isinstance(key, str) or not key.strip():
            raise WorldValidationError(
                f"{where}: {key!r} is not usable as a key. Every key here is a "
                f"non-empty string."
            )
        if not isinstance(value, str) or not value.strip():
            raise WorldValidationError(
                f"{where}.{key}: the value is {value!r}, and it must be a "
                f"non-empty string. An entry mapping to nothing is worse than "
                f"an absent one, which falls back to the stored word."
            )
        out[key] = value.strip()
    return out

def _mapping(doc: Any, *, where: str) -> dict:
    if not isinstance(doc, dict):
        raise WorldValidationError(
            f"{where}: this is {type(doc).__name__}, and it must be a mapping "
            f"of `key: value` lines. An empty file parses as None, which is "
            f"the most common cause of this message."
        )
    return doc

def _sequence(mapping: dict, key: str, *, where: str, minimum: int) -> list:
    raw = mapping.get(key)
    if not isinstance(raw, list):
        raise WorldValidationError(
            f"{where}: `{key}` is {type(raw).__name__}, and it must be a list "
            f"of at least {minimum} entr{'y' if minimum == 1 else 'ies'}."
        )
    if len(raw) < minimum:
        raise WorldValidationError(
            f"{where}: `{key}` holds {len(raw)} entries and needs at least "
            f"{minimum}."
        )
    return raw

def _text(mapping: dict, key: str, *, where: str) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise WorldValidationError(
            f"{where}: `{key}` is {value!r}, and it must be a non-empty string. "
            f"Every field in this block is required; there is no default for a "
            f"world to fall back to, because a default would be this engine "
            f"inventing a word the genre never chose."
        )
    return value.strip()

def _reject_unknown(mapping: dict, allowed: Iterable[str], *, where: str) -> None:
    """"""
    unknown = sorted(k for k in mapping if k not in set(allowed))
    if unknown:
        raise WorldValidationError(
            f"{where}: unrecognised {'keys' if len(unknown) > 1 else 'key'} "
            f"{unknown}. Known here: {sorted(allowed)}. A key this build does "
            f"not know is either a typo, leaving the field you meant to set at "
            f"nothing, or a field from a newer engine this one cannot honour. "
            f"Neither is safe to ignore."
        )

def _reject_duplicates(values: Iterable[str], *, what: str, where: str) -> None:
    seen: set[str] = set()
    for value in values:
        if value in seen:
            raise WorldValidationError(
                f"{where}: {what} {value!r} appears twice. Which one wins would "
                f"be decided by file order, and a record stored against the "
                f"loser would resolve to the winner after the next edit."
            )
        seen.add(value)
