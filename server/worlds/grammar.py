""""""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from server.worlds.schema import Form, Grammar, World, WorldValidationError

LOOK_AXIS = "look"

@dataclass(frozen=True)
class Subject:
    """"""

    apparent_age: int | None = None
    values: dict[str, str] = field(default_factory=dict)
    anchor: str = ""

    def stored(self, key: str) -> str:
        return (self.values.get(key) or "").strip()

@dataclass(frozen=True)
class Composer:
    """"""

    name: str
    reads: tuple[str, ...]
    write: Callable[["Subject", "World"], str]
    continues: bool = False

def english(form: Form, key: str, stored: str) -> str:
    """"""
    if not stored:
        return ""
    axis = form.axis(key)
    if axis is None:
        return stored if key in form.detail_keys else ""
    for option in axis.options:
        if option.key == stored:
            return option.value
    return stored

def clause(world: World, key: str, stored: str) -> str:
    """"""
    value = english(world.form, key, stored)
    if not value:
        return ""
    mapped = world.grammar.prose.get(key, {}).get(value)
    if mapped:
        return mapped
    return value[0].lower() + value[1:]

def _subject(subject: Subject, world: World) -> str:
    """"""
    noun = world.identity.subject_noun
    if subject.apparent_age is None:
        return f"An adult {noun}"
    return f"A {subject.apparent_age}-year-old adult {noun}"

def _origin(subject: Subject, world: World) -> str:
    """"""
    stored = subject.stored(LOOK_AXIS)
    value = english(world.form, LOOK_AXIS, stored)
    if not value:
        return ""
    worded = world.grammar.prose.get(LOOK_AXIS, {}).get(value)
    if worded:
        return worded
    return f"of {value[0].lower() + value[1:]} descent"

def _plain(key: str) -> Callable[[Subject, World], str]:
    """"""

    def write(subject: Subject, world: World) -> str:
        return clause(world, key, subject.stored(key))

    return write

def _article(phrase: str) -> str:
    """"""
    return "an" if phrase[:1].lower() in "aeiou" else "a"

def _bust(subject: Subject, world: World) -> str:
    """"""
    value = clause(world, "bust", subject.stored("bust"))
    return f"{_article(value)} {value} bust" if value else ""

def _char_class(subject: Subject, world: World) -> str:
    """"""
    value = clause(world, "char_class", subject.stored("char_class"))
    return f"{_article(value)} {value}" if value else ""

HAIR_KEYS = (
    "hair_color",
    "hair_length",
    "hair_texture",
    "hair_cut",
    "hair_fringe",
    "hair_worn",
    "hair",
)

def _hair(subject: Subject, world: World) -> str:
    """"""
    colour = clause(world, "hair_color", subject.stored("hair_color"))
    length = clause(world, "hair_length", subject.stored("hair_length"))
    rest = [
        clause(world, key, subject.stored(key))
        for key in HAIR_KEYS
        if key not in ("hair_color", "hair_length", "hair")
    ]
    detail = english(world.form, "hair", subject.stored("hair")).rstrip(".")
    parts = [p for p in rest if p]
    if detail:
        parts.append(detail)
    if not (colour or length or parts):
        return ""
    head = f"{colour} hair" if colour else "hair"

    if length:
        head = f"{head} {length}"
    return ", ".join([head, *parts])

def _anchor(subject: Subject, _world: World) -> str:
    """"""
    return subject.anchor.strip().rstrip(".")

COMPOSERS: dict[str, Composer] = {
    "subject": Composer("subject", (), _subject),
    "origin": Composer("origin", (LOOK_AXIS,), _origin, continues=True),
    "char_class": Composer("char_class", ("char_class",), _char_class),
    "build": Composer("build", ("build",), _plain("build")),
    "bust": Composer("bust", ("bust",), _bust),
    "hair": Composer("hair", HAIR_KEYS, _hair),
    "anchor": Composer("anchor", (), _anchor),
}

def validate_slots(grammar: Grammar, form: Form, *, where: str) -> None:
    """"""
    form_keys = form.axis_keys | form.detail_keys
    for slot in grammar.slots:
        composer = COMPOSERS.get(slot)
        if composer is None:
            raise WorldValidationError(
                f"{where}: identity_sentence.slots names {slot!r}, and no "
                f"composer by that name exists. Known slots: "
                f"{sorted(COMPOSERS)}. A slot names an engine composer rather "
                f"than an axis, so adding one is an engine change every world "
                f"reads at once."
            )
        if composer.reads and not (set(composer.reads) & form_keys):
            raise WorldValidationError(
                f"{where}: slot {slot!r} reads {sorted(composer.reads)} and "
                f"form.yaml defines none of them. The slot would open a "
                f"position in the sentence with nothing behind it, which is "
                f"discovered only when an actor renders a sentence with a hole "
                f"in it. Define one of those keys or drop the slot."
            )
    if "subject" not in grammar.slots:
        raise WorldValidationError(
            f"{where}: identity_sentence.slots does not include 'subject'. "
            f"Every prompt opens on a stated adult age paired with a plain "
            f"adult noun, and that pairing is what the 'subject' slot writes. "
            f"A sentence without it opens on an attribute instead, which is "
            f"the one opener docs/10-safety/prompt-laws.md rules out."
        )

def validate_prose(grammar: Grammar, form: Form, *, where: str) -> None:
    """"""
    known = form.axis_keys | form.detail_keys
    for axis_key in grammar.prose:
        if axis_key not in known:
            raise WorldValidationError(
                f"{where}: identity_sentence.prose names {axis_key!r}, and "
                f"form.yaml defines no axis or detail field by that name. "
                f"Known: {sorted(known)}. Every clause under an unknown axis is "
                f"unreachable, so the values it maps would render as their "
                f"stored words with nothing to say the map was never read."
            )

def compose_identity(subject: Subject, world: World) -> str:
    """"""
    sentence = ""
    for slot in world.grammar.slots:
        composer = COMPOSERS.get(slot)
        if composer is None:
            continue
        piece = composer.write(subject, world)
        if not piece:
            continue
        if not sentence:
            sentence = piece
        else:
            sentence += (" " if composer.continues else ", ") + piece

    return f"{sentence}." if sentence else ""
