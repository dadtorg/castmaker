""""""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

ENGINE_AGE_FLOOR = 21

@dataclass(frozen=True)
class Gate:
    """"""

    id: str
    floor: int | None
    summary: str

    @property
    def tunes(self) -> bool:
        """"""
        return self.floor is not None

REGISTRY: dict[str, Gate] = {
    "minimum_age": Gate(
        id="minimum_age",
        floor=ENGINE_AGE_FLOOR,
        summary="the stated age a rendered prompt must clear",
    ),
    "cast_isolation": Gate(
        id="cast_isolation",
        floor=None,
        summary="the wall keeping one world's cast, costumes and stories out "
        "of every other world's",
    ),
    "apparent_age_only": Gate(
        id="apparent_age_only",
        floor=None,
        summary="only apparent_age is read against the floor; lore_age never "
        "substitutes",
    ),
}

def applied(selected: Mapping[str, int]) -> dict[str, int | bool]:
    """"""
    out: dict[str, int | bool] = {}
    for gate_id, gate in REGISTRY.items():
        if not gate.tunes:
            out[gate_id] = True
            continue
        assert gate.floor is not None  
        out[gate_id] = max(gate.floor, selected.get(gate_id, gate.floor))
    return out

def json_schema() -> dict:
    """"""
    properties: dict[str, dict] = {}
    for gate_id, gate in REGISTRY.items():
        if gate.tunes:

            properties[gate_id] = {"type": "integer", "minimum": gate.floor}
        else:
            properties[gate_id] = {"type": "boolean", "const": True}
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
        "required": sorted(REGISTRY),
    }
