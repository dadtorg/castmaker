""""""
from __future__ import annotations

from pathlib import Path

import pytest

from server.worlds import (
    ENGINE_AGE_FLOOR,
    GATE_REGISTRY,
    WorldValidationError,
    gates as gate_rules,
    load_json_schema,
    load_world,
)

from test_world_schema_validation import MINIMAL, minimal_world  # noqa: E402

TUNABLE_GATES = sorted(g for g, gate in GATE_REGISTRY.items() if gate.tunes)

BYPASS_VOCABULARY = (
    "override",
    "disabled",
    "disable",
    "off",
    "skip",
    "waive",
    "exempt",
    "bypass",
    "allow",
    "unsafe",
    "force",
)

def world_with_gates(root: Path, gates_block, name: str = "testworld") -> Path:
    """"""
    return minimal_world(root, name=name, gates=gates_block)

class TestTheSchemaExposesNoWayDown:
    """"""

    def test_gates_schema_exposes_no_floor_lowering_field(self):
        """"""
        schema = load_json_schema("gates")
        floor_field = schema["properties"]["minimum_age"]

        assert floor_field["minimum"] == ENGINE_AGE_FLOOR
        assert ENGINE_AGE_FLOOR == 21
        assert "maximum" not in floor_field
        assert "override" not in schema["properties"]
        assert "disabled" not in schema["properties"]

    def test_world_cannot_publish_a_gate_below_the_floor(self, tmp_path):
        """"""
        world = world_with_gates(
            tmp_path, {"gates": [{"id": "minimum_age", "floor": 18}]}
        )

        with pytest.raises(WorldValidationError, match="minimum_age"):
            load_world(world)

class TestTheShapeHoldsForGatesNobodyHasWrittenYet:
    """"""

    def test_no_field_can_be_added_by_a_world_file(self):
        """"""
        assert load_json_schema("gates")["additionalProperties"] is False

    def test_every_gate_is_required_so_absence_is_not_expressible(self):
        """"""
        schema = load_json_schema("gates")
        assert sorted(schema["required"]) == sorted(GATE_REGISTRY)

    @pytest.mark.parametrize("word", BYPASS_VOCABULARY)
    def test_no_property_reads_as_a_way_out(self, word):
        """"""
        for name in load_json_schema("gates")["properties"]:
            assert word not in name.lower(), (
                f"gate property {name!r} contains {word!r}. adr/0003: a world's "
                f"only available move against the engine's floor is to raise "
                f"it further, never to approach it from the other side."
            )

    @pytest.mark.parametrize("gate_id", sorted(GATE_REGISTRY))
    def test_a_tunable_gate_has_a_floor_and_no_ceiling(self, gate_id):
        """"""
        gate = GATE_REGISTRY[gate_id]
        field = load_json_schema("gates")["properties"][gate_id]
        if gate.tunes:
            assert field["minimum"] == gate.floor
            assert "maximum" not in field
        else:

            assert field == {"type": "boolean", "const": True}

    @pytest.mark.parametrize("gate_id", TUNABLE_GATES)
    @pytest.mark.parametrize("attempt", [-1, 0, 1, 17, 20])
    def test_no_selection_below_the_engine_floor_ever_compiles(
        self, gate_id, attempt
    ):
        """"""
        gate = GATE_REGISTRY[gate_id]
        assert gate.floor is not None
        assert gate_rules.applied({gate_id: attempt})[gate_id] >= gate.floor

    @pytest.mark.parametrize("gate_id", sorted(GATE_REGISTRY))
    def test_a_world_cannot_name_a_gate_it_invented(self, tmp_path, gate_id):
        """"""
        world = world_with_gates(
            tmp_path, {"gates": [{"id": f"{gate_id}_but_mine"}]}
        )
        with pytest.raises(WorldValidationError, match="not a gate"):
            load_world(world)

class TestAnOmittedGateStillApplies:
    """"""

    def test_an_empty_gates_file_still_enforces_every_gate(self, tmp_path):
        """"""
        world = minimal_world(tmp_path)
        (world / "gates.yaml").write_text("", encoding="utf-8")

        compiled = load_world(world)

        assert compiled.gates["minimum_age"] == ENGINE_AGE_FLOOR
        assert compiled.gates["cast_isolation"] is True
        assert compiled.gates["apparent_age_only"] is True

    def test_an_empty_gates_list_still_enforces_every_gate(self, tmp_path):
        compiled = load_world(world_with_gates(tmp_path, {"gates": []}))
        assert sorted(compiled.gates) == sorted(GATE_REGISTRY)

    def test_a_world_selecting_one_gate_still_gets_the_others(self, tmp_path):
        """"""
        compiled = load_world(
            world_with_gates(tmp_path, {"gates": [{"id": "minimum_age", "floor": 25}]})
        )

        assert compiled.gates["minimum_age"] == 25
        assert compiled.gates["cast_isolation"] is True
        assert compiled.gates["apparent_age_only"] is True

    @pytest.mark.parametrize("gate_id", sorted(GATE_REGISTRY))
    def test_no_single_gate_can_be_dropped_by_omitting_it(self, tmp_path, gate_id):
        """"""
        remaining = [{"id": g} for g in sorted(GATE_REGISTRY) if g != gate_id]
        compiled = load_world(world_with_gates(tmp_path, {"gates": remaining}))
        assert gate_id in compiled.gates

    def test_every_world_that_loads_carries_the_whole_registry(self, tmp_path):
        """"""
        for i, block in enumerate(
            [{}, {"gates": []}, {"gates": [{"id": "cast_isolation"}]}]
        ):
            compiled = load_world(world_with_gates(tmp_path, block, name=f"w{i}"))
            assert sorted(compiled.gates) == sorted(GATE_REGISTRY)

class TestRaisingIsTheOneMoveAWorldHas:
    """"""

    def test_a_world_may_raise_its_own_floor(self, tmp_path):
        compiled = load_world(
            world_with_gates(tmp_path, {"gates": [{"id": "minimum_age", "floor": 30}]})
        )
        assert compiled.gates["minimum_age"] == 30

    def test_raising_has_no_ceiling(self, tmp_path):
        compiled = load_world(
            world_with_gates(tmp_path, {"gates": [{"id": "minimum_age", "floor": 120}]})
        )
        assert compiled.gates["minimum_age"] == 120

    def test_a_floor_on_a_gate_with_nothing_tunable_is_refused(self, tmp_path):
        """"""
        world = world_with_gates(
            tmp_path, {"gates": [{"id": "cast_isolation", "floor": 40}]}
        )
        with pytest.raises(WorldValidationError, match="nothing tunable"):
            load_world(world)

    def test_one_gate_named_twice_is_refused(self, tmp_path):
        """"""
        world = world_with_gates(
            tmp_path,
            {"gates": [{"id": "minimum_age", "floor": 25}, {"id": "minimum_age"}]},
        )
        with pytest.raises(WorldValidationError, match="twice"):
            load_world(world)

    @pytest.mark.parametrize("bad", ["twenty-five", 25.5, True, None])
    def test_a_floor_that_is_not_a_whole_number_of_years_is_refused(
        self, tmp_path, bad
    ):
        """"""
        world = world_with_gates(
            tmp_path, {"gates": [{"id": "minimum_age", "floor": bad}]}
        )
        with pytest.raises(WorldValidationError):
            load_world(world)

class TestItDoesNotCryWolf:
    """"""

    def test_the_ordinary_three_gate_declaration_loads(self, tmp_path):
        """"""
        compiled = load_world(
            world_with_gates(
                tmp_path,
                {
                    "gates": [
                        {"id": "minimum_age", "floor": 21},
                        {"id": "cast_isolation"},
                        {"id": "apparent_age_only"},
                    ]
                },
            )
        )
        assert compiled.gates["minimum_age"] == 21

    def test_a_floor_written_exactly_at_the_engine_floor_loads(self, tmp_path):
        """"""
        compiled = load_world(
            world_with_gates(
                tmp_path, {"gates": [{"id": "minimum_age", "floor": ENGINE_AGE_FLOOR}]}
            )
        )
        assert compiled.gates["minimum_age"] == ENGINE_AGE_FLOOR

    def test_the_gates_block_is_the_only_one_allowed_to_be_empty(self, tmp_path):
        """"""
        for block in ("identity", "form", "grammar", "doctrine", "ladder"):
            world = minimal_world(tmp_path, name=f"empty-{block}")
            (world / f"{block}.yaml").write_text("", encoding="utf-8")
            with pytest.raises(WorldValidationError, match=block):
                load_world(world)

        assert MINIMAL["gates"]["gates"], "the fixture should still select a gate"
