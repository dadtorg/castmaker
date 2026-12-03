""""""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from server.worlds import grammar as grammar_rules
from server.worlds import schema
from server.worlds.schema import (
    Axis,
    Form,
    Option,
    World,
    WorldValidationError,
)

try:
    import yaml
except ModuleNotFoundError as exc:  # pragma: no cover - depends on the install
    raise ModuleNotFoundError(
        "PyYAML is not installed, and worlds are authored as YAML (adr/0005), "
        "so no world can load without it. Install it with `pip install "
        "'pyyaml>=6.0'`."
    ) from exc

BANKS_DIR = "banks"

@dataclass(frozen=True)
class Registry:
    """"""

    worlds: dict[str, World] = field(default_factory=dict)
    refused: dict[str, str] = field(default_factory=dict)

    def summary(self) -> str:
        """"""
        loaded = ", ".join(sorted(self.worlds)) or "none"
        if not self.refused:
            return f"{len(self.worlds)} worlds loaded: {loaded}."
        return (
            f"{len(self.worlds)} worlds loaded: {loaded}. "
            f"{len(self.refused)} REFUSED: {', '.join(sorted(self.refused))}."
        )

class _StrictLoader(yaml.SafeLoader):
    """"""

def _no_duplicate_keys(loader: _StrictLoader, node: Any) -> dict:
    mapping: dict = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in mapping:
            raise WorldValidationError(
                f"line {key_node.start_mark.line + 1}: `{key}` is set twice in "
                f"the same block. YAML keeps the last one silently, so the "
                f"value you are reading may not be the value that loads. "
                f"Delete one of them."
            )
        mapping[key] = loader.construct_object(value_node, deep=True)
    return mapping

_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicate_keys
)

def load_world(directory: Path, *, root: Path | None = None) -> World:
    """"""
    directory = Path(directory)
    root = Path(root) if root is not None else directory.parent
    where = str(directory)
    if not directory.is_dir():
        raise WorldValidationError(
            f"{where}: there is no directory here. A world is a directory of "
            f"six YAML files under the worlds root."
        )
    _reject_seventh_file(directory, where=where)

    blocks = {
        name: _read_block(directory / f"{name}.yaml")
        for name in schema.BLOCKS
    }
    identity = schema.check_identity(
        blocks["identity"], where=f"{where}/identity.yaml"
    )
    form = schema.check_form(blocks["form"], where=f"{where}/form.yaml")
    form = _resolve_banks(form, root=root, where=f"{where}/form.yaml")
    grammar = schema.check_grammar(blocks["grammar"], where=f"{where}/grammar.yaml")
    doctrine = schema.check_doctrine(blocks["doctrine"], where=f"{where}/doctrine.yaml")
    ladder = schema.check_ladder(blocks["ladder"], where=f"{where}/ladder.yaml")
    gates = schema.check_gates(blocks["gates"], where=f"{where}/gates.yaml")

    grammar_rules.validate_slots(grammar, form, where=f"{where}/grammar.yaml")
    grammar_rules.validate_prose(grammar, form, where=f"{where}/grammar.yaml")

    locales = _read_locales(directory / "locale", where=where)
    world = World(
        id=directory.name,
        identity=identity,
        form=form,
        grammar=grammar,
        doctrine=doctrine,
        ladder=ladder,
        gates=gates,
        locales=locales,
    )
    _check_locale_keys(world, where=where)
    return world

def load_registry(root: Path) -> Registry:
    """"""
    root = Path(root)
    if not root.is_dir():
        raise WorldValidationError(
            f"{root}: there is no worlds root here. Every world is a "
            f"subdirectory of it, and a server with no worlds root has no "
            f"vocabulary to serve any screen with."
        )
    registry = Registry()
    for directory in sorted(p for p in root.iterdir() if p.is_dir()):
        if directory.name == BANKS_DIR or directory.name.startswith("."):
            continue
        try:
            world = load_world(directory, root=root)
        except WorldValidationError as exc:
            registry.refused[directory.name] = str(exc)
            continue
        registry.worlds[world.id] = world
    return registry

def _reject_seventh_file(directory: Path, *, where: str) -> None:
    """"""
    allowed_files = {f"{name}.yaml" for name in schema.BLOCKS}
    missing = sorted(f for f in allowed_files if not (directory / f).is_file())
    if missing:
        raise WorldValidationError(
            f"{where}: missing {missing}. A world is all six blocks or it is "
            f"not a world -- there is no default for a block, because a "
            f"defaulted doctrine would be this engine writing a genre's "
            f"boundary on its author's behalf."
        )
    for entry in sorted(directory.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            if entry.name != "locale":
                raise WorldValidationError(
                    f"{where}: unexpected directory {entry.name!r}. A world "
                    f"holds its six blocks and an optional `locale/`, and "
                    f"nothing here reads anything else."
                )
            continue
        if entry.name not in allowed_files:
            raise WorldValidationError(
                f"{where}: {entry.name!r} is not one of the six blocks. The "
                f"format is closed at {sorted(allowed_files)} -- see "
                f"docs/10-safety/world-limits.md. Nothing loads this file, so "
                f"whatever it says is not in effect; move it out of the world "
                f"directory or fold its contents into a block that exists."
            )

def _read_block(path: Path) -> Any:
    """"""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise WorldValidationError(
            f"{path}: this file is not valid UTF-8 ({exc.reason} at byte "
            f"{exc.start}). It has not been read, so nothing in it has been "
            f"checked and the world is refused rather than loaded without it. "
            f"Re-save the file as UTF-8."
        ) from exc
    except OSError as exc:
        raise WorldValidationError(f"{path}: cannot be read -- {exc}.") from exc
    try:
        return yaml.load(text, Loader=_StrictLoader)
    except WorldValidationError as exc:

        raise WorldValidationError(f"{path}: {exc}") from exc
    except yaml.YAMLError as exc:
        raise WorldValidationError(
            f"{path}: this file is not valid YAML -- {exc}. The world is "
            f"refused; nothing in it has been applied."
        ) from exc

def _resolve_banks(form: Form, *, root: Path, where: str) -> Form:
    """"""
    resolved: list[Axis] = []
    for axis in form.axes:
        if axis.bank is None:
            resolved.append(axis)
            continue
        options = _read_bank(axis.bank, root=root, where=f"{where} axes ({axis.key})")
        resolved.append(
            Axis(key=axis.key, label=axis.label, options=options, bank=axis.bank)
        )
    return Form(axes=tuple(resolved), detail_fields=form.detail_fields)

def _read_bank(reference: str, *, root: Path, where: str) -> tuple[Option, ...]:
    """"""
    root = root.resolve()
    candidate = (root / reference).resolve()
    if root not in candidate.parents:
        raise WorldValidationError(
            f"{where}: bank {reference!r} resolves to {candidate}, which is "
            f"outside the worlds root at {root}. A bank is a shared option "
            f"list inside `{BANKS_DIR}/`; it is the only path a world file "
            f"names, and it does not reach past the root."
        )
    if not candidate.is_file():
        raise WorldValidationError(
            f"{where}: bank {reference!r} names {candidate}, and there is no "
            f"file there. An axis pointing at a missing bank has no options at "
            f"all, so its dropdown would render empty with nothing to say why."
        )
    return schema.check_bank(_read_block(candidate), where=str(candidate))

def _read_locales(directory: Path, *, where: str) -> dict[str, dict[str, str]]:
    """"""
    if not directory.is_dir():
        return {}
    locales: dict[str, dict[str, str]] = {}
    for path in sorted(directory.iterdir()):
        if path.name.startswith(".") or path.suffix not in (".yaml", ".yml"):
            continue
        doc = _read_block(path)
        locales[path.stem] = schema.check_locale_table(doc, where=str(path))
    return locales

def _check_locale_keys(world: World, *, where: str) -> None:
    """"""
    referenced = _locale_keys(world)
    if not referenced:
        return
    table = world.locales.get(schema.DEFAULT_LOCALE)
    if table is None:
        raise WorldValidationError(
            f"{where}: this world references {len(referenced)} locale keys and "
            f"has no `locale/{schema.DEFAULT_LOCALE}.yaml`. Every label would "
            f"render as its own key, which reads to an operator as a broken "
            f"install rather than as a missing translation."
        )
    missing = sorted(k for k in referenced if k not in table)
    if missing:
        raise WorldValidationError(
            f"{where}/locale/{schema.DEFAULT_LOCALE}.yaml: {len(missing)} keys "
            f"this world references are not defined here: {missing[:8]}"
            f"{' ...' if len(missing) > 8 else ''}. A key that resolves nowhere "
            f"renders as itself, so the dropdown reads HAIR_LENGTH_WAIST where "
            f"it should read Waist-length."
        )

def _locale_keys(world: World) -> set[str]:
    """"""
    keys: set[str] = {world.ladder.name}
    for axis in world.form.axes:
        keys.add(axis.label)
        for option in axis.options:
            keys.add(option.label)
            if option.group:
                keys.add(option.group)
    for detail in world.form.detail_fields:
        keys.add(detail.label)
        if detail.placeholder:
            keys.add(detail.placeholder)
    return keys
