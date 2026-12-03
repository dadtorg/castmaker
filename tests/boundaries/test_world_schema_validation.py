""""""
from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml

from server.worlds import BLOCKS, WorldValidationError, load_registry, load_world
from server.worlds import schema

MINIMAL: dict[str, dict] = {
    "identity": {
        "noun": "Hero",
        "noun_plural": "Heroes",
        "wall_title": "The Roster",
        "page_label": "HEROES",
        "wardrobe_label": "ARMORY",
        "outfit_noun": "armor",
        "scene_word": "scene",
        "age_label": "AGE",
        "look_label": "RACE",
        "subject_noun": "hero",
        "subject_noun_plural": "heroes",
    },
    "form": {
        "axes": [
            {
                "key": "build",
                "label": "BUILD_LABEL",
                "options": [
                    {"key": "lean", "value": "lean", "label": "BUILD_LEAN"},
                ],
            }
        ]
    },
    "grammar": {
        "identity_sentence": {
            "slots": ["subject", "build"],
            "prose": {"build": {"lean": "lean and hard-used"}},
        }
    },
    "doctrine": {
        "register": "Cinematic fantasy.",
        "boundary": "Restrained fantasy violence. Every combatant is 21 or older.",
        "subject_grammar": {"noun": "subject_noun"},
    },
    "ladder": {
        "name": "LADDER_NAME",
        "rungs": [
            {
                "level": 1,
                "label": "THE WATCH",
                "wardrobe": "the armor complete and closed",
                "hands": "one hand resting closed over a sheathed hilt",
                "camera": "slightly below eye level, full length",
                "light": "low side light tracing every buckle",
                "presence_face": "eyes on the middle distance",
                "presence_body": "weight even through both feet",
            }
        ],
    },
    "gates": {"gates": [{"id": "minimum_age", "floor": 21}]},
}

MINIMAL_LOCALE = {
    "BUILD_LABEL": "Build",
    "BUILD_LEAN": "Lean",
    "LADDER_NAME": "Peril",
}

def minimal_world(root: Path, name: str = "testworld", **blocks) -> Path:
    """"""
    directory = root / name
    (directory / "locale").mkdir(parents=True)
    for block in BLOCKS:
        doc = blocks.get(block, copy.deepcopy(MINIMAL[block]))
        (directory / f"{block}.yaml").write_text(
            yaml.safe_dump(doc, sort_keys=False), encoding="utf-8"
        )
    (directory / "locale" / "en.yaml").write_text(
        yaml.safe_dump(blocks.get("locale", MINIMAL_LOCALE), sort_keys=False),
        encoding="utf-8",
    )
    return directory

def broken_world(root: Path, block: str, mutate, name: str = "testworld") -> Path:
    """"""
    doc = copy.deepcopy(MINIMAL[block])
    mutate(doc)
    return minimal_world(root, name=name, **{block: doc})

class TestTheShapeHolds:
    """"""

    def test_the_format_is_closed_at_six_blocks(self):
        """"""
        assert len(BLOCKS) == 6
        assert set(BLOCKS) == {
            "identity",
            "form",
            "grammar",
            "doctrine",
            "ladder",
            "gates",
        }

    @pytest.mark.parametrize("block", BLOCKS)
    def test_every_block_refuses_a_key_it_does_not_know(self, tmp_path, block):
        """"""
        world = broken_world(
            tmp_path, block, lambda doc: doc.update({"unheard_of": "x"})
        )
        with pytest.raises(WorldValidationError, match="unheard_of"):
            load_world(world)

    def test_an_unknown_block_publishes_no_schema(self):
        """"""
        with pytest.raises(WorldValidationError, match="no compiled schema"):
            schema.load_json_schema("identtiy")

class TestAWorldIsRefusedWhole:
    """"""

    def test_a_valid_world_compiles(self, tmp_path):
        world = load_world(minimal_world(tmp_path))
        assert world.id == "testworld"
        assert world.identity.subject_noun == "hero"
        assert world.form.axis("build") is not None

    @pytest.mark.parametrize("block", BLOCKS)
    def test_a_missing_block_refuses_the_world(self, tmp_path, block):
        world = minimal_world(tmp_path)
        (world / f"{block}.yaml").unlink()
        with pytest.raises(WorldValidationError, match=f"{block}.yaml"):
            load_world(world)

    def test_a_file_that_will_not_parse_names_itself(self, tmp_path):
        world = minimal_world(tmp_path)
        (world / "form.yaml").write_text("axes: [ unclosed\n", encoding="utf-8")
        with pytest.raises(WorldValidationError, match="form.yaml"):
            load_world(world)

    def test_a_key_written_twice_is_refused_rather_than_silently_last(self, tmp_path):
        """"""
        world = minimal_world(tmp_path)
        (world / "identity.yaml").write_text(
            (world / "identity.yaml").read_text(encoding="utf-8") + "\nnoun: Rival\n",
            encoding="utf-8",
        )
        with pytest.raises(WorldValidationError, match="set twice"):
            load_world(world)

    def test_a_file_that_is_not_utf8_is_refused_rather_than_skipped(self, tmp_path):
        """"""
        world = minimal_world(tmp_path)
        (world / "doctrine.yaml").write_bytes(
            "register: caf\xe9 lighting\n".encode("latin-1")
        )
        with pytest.raises(WorldValidationError, match="not valid UTF-8"):
            load_world(world)

    def test_a_seventh_file_is_refused_by_name(self, tmp_path):
        world = minimal_world(tmp_path)
        (world / "soul.yaml").write_text("mood: grim\n", encoding="utf-8")
        with pytest.raises(WorldValidationError, match="soul.yaml"):
            load_world(world)

    def test_a_dotfile_beside_the_blocks_is_not_a_seventh_file(self, tmp_path):
        """"""
        world = minimal_world(tmp_path)
        (world / ".DS_Store").write_bytes(b"\x00\x01")
        assert load_world(world).id == "testworld"

class TestGrammarCannotOpenAHoleInTheSentence:
    """"""

    def test_a_slot_naming_no_composer_is_refused(self, tmp_path):
        world = broken_world(
            tmp_path,
            "grammar",
            lambda doc: doc["identity_sentence"]["slots"].append("swagger"),
        )
        with pytest.raises(WorldValidationError, match="swagger"):
            load_world(world)

    def test_a_slot_whose_axes_the_form_never_defines_is_refused(self, tmp_path):
        """"""
        world = broken_world(
            tmp_path,
            "grammar",
            lambda doc: doc["identity_sentence"]["slots"].insert(1, "bust"),
        )
        with pytest.raises(WorldValidationError, match="bust"):
            load_world(world)

    def test_a_prose_map_for_an_axis_the_form_never_defines_is_refused(self, tmp_path):
        """"""
        world = broken_world(
            tmp_path,
            "grammar",
            lambda doc: doc["identity_sentence"]["prose"].update(
                {"hair_length": {"waist-length": "falling to the waist"}}
            ),
        )
        with pytest.raises(WorldValidationError, match="hair_length"):
            load_world(world)

    def test_a_sentence_without_the_subject_slot_is_refused(self, tmp_path):
        """"""
        world = broken_world(
            tmp_path,
            "grammar",
            lambda doc: doc["identity_sentence"].update({"slots": ["build"]}),
        )
        with pytest.raises(WorldValidationError, match="subject"):
            load_world(world)

class TestReferencesResolveOrTheWorldDoesNot:
    """"""

    def _with_bank(self, tmp_path, reference: str) -> Path:
        form = copy.deepcopy(MINIMAL["form"])
        form["axes"][0] = {
            "key": "build",
            "label": "BUILD_LABEL",
            "bank": reference,
        }

        locale = dict(MINIMAL_LOCALE, BUILD_MASSIVE="Massive")
        return minimal_world(tmp_path, form=form, locale=locale)

    def test_a_bank_reference_that_resolves_is_loaded(self, tmp_path):
        banks = tmp_path / "banks"
        banks.mkdir()
        (banks / "build.yaml").write_text(
            yaml.safe_dump(
                {
                    "options": [
                        {"key": "lean", "value": "lean", "label": "BUILD_LEAN"},
                        {
                            "key": "massive",
                            "value": "massive",
                            "label": "BUILD_MASSIVE",
                        },
                    ]
                }
            ),
            encoding="utf-8",
        )
        world = self._with_bank(tmp_path, "banks/build.yaml")
        loaded = load_world(
            world,
            root=tmp_path,
        )
        axis = loaded.form.axis("build")
        assert axis is not None
        assert [o.key for o in axis.options] == ["lean", "massive"]

    def test_a_missing_bank_file_refuses_the_world(self, tmp_path):
        world = self._with_bank(tmp_path, "banks/nowhere.yaml")
        with pytest.raises(WorldValidationError, match="nowhere.yaml"):
            load_world(world, root=tmp_path)

    def test_a_bank_reference_cannot_climb_out_of_the_worlds_root(self, tmp_path):
        """"""
        outside = tmp_path.parent / "escaped.yaml"
        outside.write_text(
            yaml.safe_dump(
                {"options": [{"key": "x", "value": "x", "label": "BUILD_LEAN"}]}
            ),
            encoding="utf-8",
        )
        world = self._with_bank(tmp_path, "../escaped.yaml")
        with pytest.raises(WorldValidationError, match="outside the worlds root"):
            load_world(world, root=tmp_path)

    def test_a_locale_key_that_resolves_nowhere_refuses_the_world(self, tmp_path):
        """"""
        world = minimal_world(
            tmp_path, locale={"BUILD_LABEL": "Build", "LADDER_NAME": "Peril"}
        )
        with pytest.raises(WorldValidationError, match="BUILD_LEAN"):
            load_world(world)

class TestTheRegistryNeverLosesAWorldQuietly:
    """"""

    def test_a_refused_world_is_named_with_its_reason(self, tmp_path):
        minimal_world(tmp_path, name="good")
        bad = minimal_world(tmp_path, name="bad")
        (bad / "ladder.yaml").unlink()

        registry = load_registry(tmp_path)

        assert sorted(registry.worlds) == ["good"]
        assert "bad" in registry.refused
        assert "ladder.yaml" in registry.refused["bad"]

    def test_the_summary_line_never_claims_more_than_the_run_covered(self, tmp_path):
        """"""
        minimal_world(tmp_path, name="good")
        (minimal_world(tmp_path, name="bad") / "gates.yaml").unlink()

        summary = load_registry(tmp_path).summary()

        assert "REFUSED" in summary
        assert "bad" in summary

    def test_a_clean_run_says_so_without_the_refusal_language(self, tmp_path):
        minimal_world(tmp_path, name="good")
        summary = load_registry(tmp_path).summary()
        assert "REFUSED" not in summary
        assert "good" in summary

class TestItDoesNotCryWolf:
    """"""

    def test_a_locale_file_may_carry_keys_this_world_never_references(self, tmp_path):
        """"""
        locale = dict(MINIMAL_LOCALE, HAIR_LENGTH_WAIST="Waist-length")
        assert load_world(minimal_world(tmp_path, locale=locale)).id == "testworld"

    def test_an_empty_gates_list_loads(self, tmp_path):
        """"""
        world = broken_world(tmp_path, "gates", lambda doc: doc.update({"gates": []}))
        assert load_world(world).gates["minimum_age"] == 21

    def test_a_world_with_no_detail_fields_loads(self, tmp_path):
        """"""
        assert load_world(minimal_world(tmp_path)).form.detail_fields == ()

    def test_a_prose_map_may_leave_a_value_unmapped(self, tmp_path):
        """"""
        form = copy.deepcopy(MINIMAL["form"])
        form["axes"][0]["options"].append(
            {"key": "massive", "value": "massive", "label": "BUILD_LEAN"}
        )
        assert load_world(minimal_world(tmp_path, form=form)).id == "testworld"

    def test_a_grammar_with_no_prose_map_at_all_loads(self, tmp_path):
        """"""
        world = broken_world(
            tmp_path,
            "grammar",
            lambda doc: doc["identity_sentence"].pop("prose"),
        )
        assert load_world(world).grammar.prose == {}
