""""""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import dropin

HERE = Path(__file__).resolve().parent
SHIPPED_BANK = HERE / "recipes.json"
PACKS_DIR = HERE / "packs"

PACK_GLOB = "*.local.json"

SLOT_PREFIX = "@"

class RecipeError(RuntimeError):
    """"""

@dataclass(frozen=True)
class Note:
    """"""
    where: str
    what: str

    def __str__(self) -> str:
        return f"{self.where}: {self.what}"

@dataclass(frozen=True)
class Recipe:
    """"""
    id: str
    label: str
    base: str
    engine: str
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    loras: tuple[tuple[str, float], ...]
    source: str          

    @property
    def slots(self) -> tuple[str, ...]:
        """"""
        return tuple(name[len(SLOT_PREFIX):] for name, _ in self.loras
                     if name.startswith(SLOT_PREFIX))

@dataclass(frozen=True)
class Bank:
    """"""
    recipes: dict[str, Recipe]
    slots: dict[str, str]
    notes: tuple[Note, ...]

    def unfilled_slots(self) -> tuple[str, ...]:
        """"""
        wanted = {slot for recipe in self.recipes.values()
                  for slot in recipe.slots}
        return tuple(sorted(wanted - set(self.slots)))

@dataclass(frozen=True)
class Resolved:
    """"""
    recipe: Recipe
    loras: tuple[tuple[str, float], ...]
    unfilled: tuple[str, ...]
    digest: str
    note: str

def _recipe_from(repaired: dict[str, Any], source: str) -> Recipe:
    stack = tuple((str(name), float(strength))
                  for name, strength in repaired.get("loras") or [])
    return Recipe(
        id=str(repaired["id"]),
        label=str(repaired.get("label") or repaired["id"]),
        base=str(repaired.get("base") or ""),
        engine=str(repaired.get("engine") or ""),
        steps=int(repaired.get("steps") or 0),
        cfg=float(repaired.get("cfg") or 0.0),
        sampler=str(repaired.get("sampler") or ""),
        scheduler=str(repaired.get("scheduler") or ""),
        loras=stack,
        source=source,
    )

def _read_document(path: Path, notes: list[Note]) -> dict[str, Any]:
    """"""
    loaded = dropin.read(path.read_text(encoding="utf-8"))
    for repair in loaded.repairs:
        notes.append(Note(f"{path.name} {repair.where}",
                          str(repair).split(" — ", 1)[-1]))
    if loaded.kind != "recipe_pack":
        notes.append(Note(path.name,
                          f"is a {loaded.kind or 'document of no stated kind'} "
                          f"rather than a recipe pack; no recipes taken from it"))
        return {}
    return loaded.doc

def load(*, bank: Path | None = None,
         packs: Iterable[Path] | None = None) -> Bank:
    """"""
    bank_path = SHIPPED_BANK if bank is None else Path(bank)
    if not bank_path.is_file():
        raise RecipeError(
            f"the shipped recipe bank is missing from {bank_path}. It is "
            f"committed, so this is an incomplete checkout rather than "
            f"something to configure — restore the file."
        )

    notes: list[Note] = []
    known: dict[str, Recipe] = {}
    filled: dict[str, str] = {}

    shipped = _read_document(bank_path, notes)
    if shipped.get("slots"):
        
        notes.append(Note(
            bank_path.name,
            f"carries slot fillings ({', '.join(sorted(shipped['slots']))}) "
            f"and they were dropped. The committed bank declares slots; only "
            f"a {PACK_GLOB} pack fills them, because a filling names a real "
            f"adapter file and this file is in git."))
    for entry in shipped.get("recipes") or []:
        recipe = _recipe_from(entry, bank_path.name)
        known[recipe.id] = recipe

    pack_paths = (sorted(PACKS_DIR.glob(PACK_GLOB)) if packs is None
                  else [Path(p) for p in packs])
    for path in pack_paths:
        doc = _read_document(path, notes)
        filled.update(doc.get("slots") or {})
        for entry in doc.get("recipes") or []:
            recipe = _recipe_from(entry, path.name)
            known[recipe.id] = recipe

    return Bank(recipes=known, slots=filled, notes=tuple(notes))

def resolve(bank: Bank, recipe_id: str) -> Resolved:
    """"""
    recipe = bank.recipes.get(recipe_id)
    if recipe is None:
        raise RecipeError(
            f"no recipe {recipe_id!r}. This machine knows: "
            f"{', '.join(sorted(bank.recipes)) or 'none at all'}."
        )

    stack: list[tuple[str, float]] = []
    unfilled: list[str] = []
    for name, strength in recipe.loras:
        if not name.startswith(SLOT_PREFIX):
            stack.append((name, strength))
            continue
        slot = name[len(SLOT_PREFIX):]
        filling = bank.slots.get(slot)
        if filling is None:
            unfilled.append(slot)
            continue

        stack.append((filling, strength))

    return Resolved(
        recipe=recipe,
        loras=tuple(stack),
        unfilled=tuple(unfilled),
        digest=_digest_of(recipe, tuple(stack)),
        note=_note_for(recipe, unfilled, bank),
    )

def _note_for(recipe: Recipe, unfilled: list[str], bank: Bank) -> str:
    """"""
    if not unfilled:
        return ""
    empty = ", ".join(f"{SLOT_PREFIX}{slot}" for slot in unfilled)
    have = ", ".join(f"{SLOT_PREFIX}{slot}" for slot in sorted(bank.slots))
    return (
        f"{recipe.id} rendered without {empty}: no pack in farm/packs fills "
        f"{'that slot' if len(unfilled) == 1 else 'those slots'}. The render "
        f"is real and the rest of the stack is intact; it is untuned, not "
        f"broken. Filled here: {have or 'nothing yet'}."
    )

def _digest_of(recipe: Recipe,
               stack: tuple[tuple[str, float], ...]) -> str:
    """"""
    parts = [
        recipe.base,
        recipe.engine,
        str(int(recipe.steps)),
        repr(float(recipe.cfg)),
        recipe.sampler,
        recipe.scheduler,
        *(f"{name}\x1e{float(strength)!r}" for name, strength in stack),
    ]
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()
