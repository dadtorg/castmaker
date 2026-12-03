""""""
from __future__ import annotations

from pathlib import Path

import pytest

from server.worlds import Subject, compose_identity, load_world

WORLDS_ROOT = Path(__file__).resolve().parents[2] / "worlds"

NEGATIONS = (
    " no ",
    " not ",
    "without",
    "never",
    "rather than",
    "instead of",
    "absent",
    "lacking",
)

QUALITY_TAIL = (
    "photorealistic",
    "masterpiece",
    "8k",
    "4k",
    "ultra-detailed",
    "highly detailed",
    "trending",
    "artstation",
    "award-winning",
    "best quality",
)

MEDIUM_WORDS = (
    "photograph",
    "a painting",
    "painted key",
    "illustration",
    "key art",
    "concept art",
    "3d render",
    "cgi",
    "anime",
    "watercolour",
    "oil on",
    "digital painting",
)

@pytest.fixture(scope="module")
def rpg():
    return load_world(WORLDS_ROOT / "rpg", root=WORLDS_ROOT)

def every_clause(world):
    """"""
    for axis_key, entries in world.grammar.prose.items():
        for value, clause in entries.items():
            yield f"grammar.prose.{axis_key}.{value}", clause
    for axis in world.form.axes:
        for option in axis.options:
            yield f"form.{axis.key}.{option.key}", option.value

class TestTheShippedWorldObeysTheLaws:
    """"""

    def test_no_clause_carries_a_negation(self, rpg):
        """"""
        for where, clause in every_clause(rpg):
            lowered = f" {clause.lower()} "
            for negation in NEGATIONS:
                assert negation not in lowered, (
                    f"{where} reads {clause!r}, which names something in order "
                    f"to rule it out. A diffusion model raises the probability "
                    f"of whatever the sentence names. State what IS there."
                )

    def test_no_clause_carries_a_quality_tail(self, rpg):
        for where, clause in every_clause(rpg):
            for tail in QUALITY_TAIL:
                assert tail not in clause.lower(), (
                    f"{where} reads {clause!r}. A quality word averages across "
                    f"everything ever tagged with it and dilutes the specific "
                    f"scene the rest of the sentence described, for free."
                )

    def test_no_clause_reaches_a_prompt_carrying_an_underscore(self, rpg):
        """"""
        for where, clause in every_clause(rpg):
            assert "_" not in clause, f"{where} reads {clause!r}"

    def test_every_option_in_the_world_composes_a_clean_sentence(self, rpg):
        """"""
        for axis in rpg.form.axes:
            for option in axis.options:
                subject = Subject(apparent_age=30, values={axis.key: option.key})
                sentence = compose_identity(subject, rpg)

                assert sentence.startswith("A 30-year-old adult hero")
                assert sentence.endswith(".")
                assert "_" not in sentence, f"{axis.key}={option.key}: {sentence}"
                assert ", ," not in sentence, f"{axis.key}={option.key}: {sentence}"
                assert ".." not in sentence, f"{axis.key}={option.key}: {sentence}"
                assert "  " not in sentence, f"{axis.key}={option.key}: {sentence}"

class TestTheProseMapIsActuallyReached:
    """"""

    def test_every_prose_key_names_a_value_this_world_offers(self, rpg):
        """"""
        for axis_key, entries in rpg.grammar.prose.items():
            axis = rpg.form.axis(axis_key)
            if axis is None:
                continue        
            offered = {o.value for o in axis.options}
            unreachable = sorted(set(entries) - offered)
            assert not unreachable, (
                f"grammar.prose.{axis_key} maps {unreachable}, which "
                f"form.yaml's {axis_key} axis does not offer as a `value`. "
                f"Values it does offer: {sorted(offered)}. An entry keyed to "
                f"an option's `key` instead of its `value` is never read."
            )

    def test_the_hair_length_map_covers_every_length_offered(self, rpg):
        """"""
        offered = {o.value for o in rpg.form.axis("hair_length").options}
        assert offered == set(rpg.grammar.prose["hair_length"])

class TestTheOpenerIsNotThisWorldsToRewrite:
    """"""

    def test_the_presentation_block_names_no_medium(self, rpg):
        presentation = rpg.doctrine.presentation
        assert presentation, "worlds/rpg/ ships a presentation block"

        instruction = presentation.split("WHAT THIS BLOCK DOES NOT DO")[0]

        for word in MEDIUM_WORDS:
            assert word not in instruction.lower(), (
                f"worlds/rpg/doctrine.yaml presentation names the medium "
                f"({word!r}). The medium is the engine's opener, shared by "
                f"every world and measured; a world naming its own either "
                f"duplicates it or contradicts it."
            )

    def test_the_presentation_block_says_why_it_names_no_medium(self, rpg):
        """"""
        presentation = rpg.doctrine.presentation.lower()
        assert "does not do" in presentation
        assert "opener" in presentation

class TestItDoesNotCryWolf:
    """"""

    @pytest.mark.parametrize(
        "clause",
        [
            "of half-elven descent",
            "long dead and still walking",
            "battle-worn and carrying it",
            "broad through the shoulder and stone-slow with it",
            "bound up in a warrior's knot",
            "shaved close at both sides",
            "mid-back length",
        ],
    )
    def test_a_real_shipped_clause_trips_nothing(self, clause):
        lowered = f" {clause.lower()} "
        assert not any(n in lowered for n in NEGATIONS)
        assert not any(t in lowered for t in QUALITY_TAIL)
        assert "_" not in clause

    def test_a_hero_with_every_axis_filled_composes_one_clean_sentence(self, rpg):
        """"""
        sentence = compose_identity(
            Subject(
                apparent_age=34,
                values={
                    "look": "half_elf",
                    "char_class": "warden",
                    "build": "lean_scarred",
                    "hair_color": "jet_black",
                    "hair_length": "waist_length",
                    "hair_cut": "warrior_knot",
                },
                anchor="a burn scar crossing the left cheekbone",
            ),
            rpg,
        )
        assert sentence == (
            "A 34-year-old adult hero of half-elven descent, a warden, "
            "lean and scarred, jet black hair waist-length, "
            "bound up in a warrior's knot, "
            "a burn scar crossing the left cheekbone."
        )
