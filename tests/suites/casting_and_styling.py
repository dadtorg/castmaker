""""""
from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from server.worlds import BLOCKS, Subject, compose_identity, load_world

ACTOR = Subject(
    apparent_age=34,
    values={
        "look": "half_elf",
        "char_class": "warden",
        "build": "lean",
        "hair_color": "jet_black",
        "hair_length": "waist",
        "hair_cut": "warrior_knot",
    },
    anchor="a burn scar crossing the left cheekbone",
)

_IDENTITY = {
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
}

_DOCTRINE = {
    "register": "Cinematic fantasy, stated as material fact.",
    "boundary": "Restrained fantasy violence. Every combatant is 21 or older.",
    "subject_grammar": {"noun": "subject_noun"},
}

_LADDER = {
    "name": "LADDER_NAME",
    "rungs": [
        {
            "level": 1,
            "label": "THE WATCH",
            "wardrobe": "the armor complete and closed",
            "hands": "one hand closed over a sheathed hilt",
            "camera": "slightly below eye level, full length",
            "light": "low side light tracing every buckle",
            "presence_face": "eyes on the middle distance",
            "presence_body": "weight even through both feet",
        }
    ],
}

_GATES = {"gates": [{"id": "minimum_age", "floor": 21}]}

def _axis(key, label, *options):
    return {
        "key": key,
        "label": label,
        "options": [
            {"key": k, "value": v, "label": lbl} for k, v, lbl in options
        ],
    }

FANTASY = {
    "identity": _IDENTITY,
    "form": {
        "axes": [
            _axis("look", "RACE_LABEL", ("half_elf", "Half-elf", "RACE_HALF_ELF")),
            _axis(
                "char_class",
                "CLASS_LABEL",
                ("warden", "Warden", "CLASS_WARDEN"),
            ),
            _axis("build", "BUILD_LABEL", ("lean", "lean", "BUILD_LEAN")),
            _axis(
                "hair_color",
                "HAIR_COLOR_LABEL",
                ("jet_black", "Jet black", "HAIR_COLOR_JET_BLACK"),
            ),
            _axis(
                "hair_length",
                "HAIR_LENGTH_LABEL",
                ("waist", "Waist-length", "HAIR_LENGTH_WAIST"),
            ),
            _axis(
                "hair_cut",
                "HAIR_CUT_LABEL",
                ("warrior_knot", "Warrior knot", "HAIR_CUT_WARRIOR_KNOT"),
            ),
        ]
    },
    "grammar": {
        "identity_sentence": {
            "slots": ["subject", "origin", "char_class", "build", "hair", "anchor"],
            "prose": {

                "look": {"Half-elf": "of half-elven descent"},
                "build": {"lean": "lean and hard-used"},
                "hair_color": {"Jet black": "jet black"},
                "hair_length": {"Waist-length": "waist-length"},
                "hair_cut": {"Warrior knot": "worn in a warrior's knot"},
            },
        }
    },
    "doctrine": _DOCTRINE,
    "ladder": _LADDER,
    "gates": _GATES,
}

FANTASY_LOCALE = {
    "RACE_LABEL": "Race",
    "RACE_HALF_ELF": "Half-elf",
    "CLASS_LABEL": "Class",
    "CLASS_WARDEN": "Warden",
    "BUILD_LABEL": "Build",
    "BUILD_LEAN": "Lean",
    "HAIR_COLOR_LABEL": "Hair colour",
    "HAIR_COLOR_JET_BLACK": "Jet black",
    "HAIR_LENGTH_LABEL": "Hair length",
    "HAIR_LENGTH_WAIST": "Waist-length",
    "HAIR_CUT_LABEL": "Hair cut",
    "HAIR_CUT_WARRIOR_KNOT": "Warrior knot",
    "LADDER_NAME": "Peril",
}

def _newsroom() -> dict:
    """"""
    world = copy.deepcopy(FANTASY)
    world["identity"] = dict(
        _IDENTITY,
        noun="Character",
        noun_plural="Characters",
        wall_title="The Line-up",
        page_label="CHARACTERS",
        wardrobe_label="LOOKS",
        outfit_noun="suit",
        scene_word="issue",
        look_label="ORIGIN",
        subject_noun="person",
        subject_noun_plural="people",
    )

    world["form"] = {
        "axes": [
            _axis("build", "BUILD_LABEL", ("lean", "wiry", "BUILD_LEAN")),
            _axis(
                "hair_color",
                "HAIR_COLOR_LABEL",
                ("jet_black", "Black", "HAIR_COLOR_JET_BLACK"),
            ),
            _axis(
                "hair_length",
                "HAIR_LENGTH_LABEL",
                ("waist", "Long", "HAIR_LENGTH_WAIST"),
            ),
        ]
    }
    world["grammar"] = {
        "identity_sentence": {
            "slots": ["subject", "build", "hair", "anchor"],
            "prose": {
                "build": {"wiry": "wiry, built for a fire escape"},
                "hair_color": {"Black": "ink-black"},
                "hair_length": {"Long": "long enough to be tied back in a hurry"},
            },
        }
    }
    world["doctrine"] = dict(
        _DOCTRINE,
        register="Inked panel art, hard shadow and flat colour.",
        boundary="Serial adventure. Every character is 21 or older.",
    )
    return world

NEWSROOM_LOCALE = {
    "BUILD_LABEL": "Build",
    "BUILD_LEAN": "Wiry",
    "HAIR_COLOR_LABEL": "Hair",
    "HAIR_COLOR_JET_BLACK": "Black",
    "HAIR_LENGTH_LABEL": "Length",
    "HAIR_LENGTH_WAIST": "Long",
    "LADDER_NAME": "Jeopardy",
}

def write_world(root: Path, name: str, blocks: dict, locale: dict) -> Path:
    directory = root / name
    (directory / "locale").mkdir(parents=True)
    for block in BLOCKS:
        (directory / f"{block}.yaml").write_text(
            yaml.safe_dump(blocks[block], sort_keys=False), encoding="utf-8"
        )
    (directory / "locale" / "en.yaml").write_text(
        yaml.safe_dump(locale, sort_keys=False), encoding="utf-8"
    )
    return directory

@pytest.fixture
def fantasy(tmp_path):
    return load_world(write_world(tmp_path, "fantasy", FANTASY, FANTASY_LOCALE))

@pytest.fixture
def newsroom(tmp_path):
    return load_world(write_world(tmp_path, "panel", _newsroom(), NEWSROOM_LOCALE))

class TestASecondSettingCostsNoCode:
    """"""

    def test_one_actor_two_worlds_two_sentences(self, fantasy, newsroom):
        """"""
        assert compose_identity(ACTOR, fantasy) == (
            "A 34-year-old adult hero of half-elven descent, a warden, "
            "lean and hard-used, "
            "jet black hair waist-length, worn in a warrior's knot, "
            "a burn scar crossing the left cheekbone."
        )
        assert compose_identity(ACTOR, newsroom) == (
            "A 34-year-old adult person, wiry, built for a fire escape, "
            "ink-black hair long enough to be tied back in a hurry, "
            "a burn scar crossing the left cheekbone."
        )

    def test_a_value_from_an_axis_this_world_lacks_never_reaches_the_prompt(
        self, newsroom
    ):
        """"""
        assert "warrior_knot" not in compose_identity(ACTOR, newsroom)
        assert "knot" not in compose_identity(ACTOR, newsroom)

    def test_the_two_sentences_share_no_clause_but_the_anchor(
        self, fantasy, newsroom
    ):
        """"""
        one = set(compose_identity(ACTOR, fantasy).rstrip(".").split(", "))
        two = set(compose_identity(ACTOR, newsroom).rstrip(".").split(", "))
        assert one & two == {"a burn scar crossing the left cheekbone"}

    def test_the_sentence_does_not_depend_on_the_world_s_name(self, fantasy):
        """"""
        renamed = replace(fantasy, id="not-a-world-anyone-has-heard-of")
        assert compose_identity(ACTOR, renamed) == compose_identity(ACTOR, fantasy)

    def test_a_world_choosing_fewer_slots_simply_writes_less(
        self, fantasy, newsroom
    ):
        """"""
        assert "descent" in compose_identity(ACTOR, fantasy)
        assert "descent" not in compose_identity(ACTOR, newsroom)

class TestTheSentenceIsAssembledNeverGenerated:
    """"""

    def test_the_same_actor_composes_identically_every_time(self, fantasy):
        first = compose_identity(ACTOR, fantasy)
        assert all(compose_identity(ACTOR, fantasy) == first for _ in range(5))

    def test_two_actors_who_differ_compose_differently(self, fantasy):
        """"""
        other = replace(ACTOR, values=dict(ACTOR.values, build="massive"))
        assert compose_identity(other, fantasy) != compose_identity(ACTOR, fantasy)

class TestTheThreeStepLookup:
    """"""

    def test_no_stored_key_ever_reaches_the_prompt(self, fantasy):
        """"""
        sentence = compose_identity(ACTOR, fantasy)
        underscored = [v for v in ACTOR.values.values() if "_" in v]
        assert underscored, "the fixture should exercise at least one"
        for stored in underscored:
            assert stored not in sentence
        assert "_" not in sentence

    def test_a_value_with_no_prose_entry_falls_back_to_itself(self, fantasy):
        """"""
        world = replace(
            fantasy,
            grammar=replace(
                fantasy.grammar,
                prose={k: v for k, v in fantasy.grammar.prose.items() if k != "build"},
            ),
        )
        assert "lean," in compose_identity(ACTOR, world)

    def test_free_text_beneath_a_dropdown_reaches_the_sentence(self, fantasy):
        """"""
        typed = replace(
            ACTOR, values=dict(ACTOR.values, build="stooped from an old break")
        )
        assert "stooped from an old break" in compose_identity(typed, fantasy)

class TestAnEmptyFieldNeverBreaksTheSentence:
    """"""

    def test_a_missing_axis_value_drops_its_clause_and_no_comma(self, fantasy):
        """"""
        bare = replace(ACTOR, values={"build": "lean"})
        sentence = compose_identity(bare, fantasy)
        assert sentence == (
            "A 34-year-old adult hero, lean and hard-used, "
            "a burn scar crossing the left cheekbone."
        )
        assert "of  descent" not in sentence
        assert ", ," not in sentence

    def test_an_actor_with_nothing_but_an_age_still_composes(self, fantasy):
        assert compose_identity(Subject(apparent_age=41), fantasy) == (
            "A 41-year-old adult hero."
        )

    def test_an_actor_with_no_age_opens_on_the_adult_noun(self, fantasy):
        """"""
        assert compose_identity(Subject(), fantasy) == "An adult hero."

class TestHairIsOneClause:
    """"""

    def test_the_hair_axes_compose_as_a_single_run(self, fantasy):
        sentence = compose_identity(ACTOR, fantasy)
        hair = sentence.split("lean and hard-used, ")[1].rsplit(", a burn", 1)[0]
        assert hair == "jet black hair waist-length, worn in a warrior's knot"

    def test_hair_with_no_colour_still_names_itself_as_hair(self, fantasy):
        """"""
        no_colour = replace(
            ACTOR,
            values={k: v for k, v in ACTOR.values.items() if k != "hair_color"},
        )
        assert "hair waist-length" in compose_identity(no_colour, fantasy)

    def test_no_hair_at_all_writes_no_hair_clause(self, fantasy):
        bald = replace(
            ACTOR,
            values={
                k: v for k, v in ACTOR.values.items() if not k.startswith("hair")
            },
        )
        assert "hair" not in compose_identity(bald, fantasy)

class TestTheShippedWorldsHairCannotNameTwoArrangements:
    """"""

    def test_a_length_clause_makes_no_claim_about_where_the_hair_hangs(
        self, fantasy
    ):
        sentence = compose_identity(ACTOR, fantasy)
        assert "waist-length" in sentence
        for positional in ("falling to", "hanging", "spilling", "down the back"):
            assert positional not in sentence, (
                f"{positional!r} states where the hair IS, and the cut clause "
                f"in this same sentence coils it somewhere else. See "
                f"server/worlds/grammar.py on the gathered-hair switch."
            )
