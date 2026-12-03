""""""
from __future__ import annotations

import pytest

from farm import config

GATE = "FARM_TOKEN"
CONFIGURED = "a-real-looking-token-value"

@pytest.fixture()
def unset(monkeypatch):
    monkeypatch.delenv(GATE, raising=False)

@pytest.fixture()
def configured(monkeypatch):
    monkeypatch.setenv(GATE, CONFIGURED)

class TestAnUnconfiguredFarmIsClosed:
    """"""

    def test_an_unset_gate_denies_a_correct_looking_token(self, unset):
        assert config.authorise(GATE, CONFIGURED) is False

    def test_an_unset_gate_denies_an_empty_bearer(self, unset):
        """"""
        assert config.authorise(GATE, "") is False

    @pytest.mark.parametrize("value", ["", "   ", "\t\n"])
    def test_a_gate_set_to_nothing_is_a_gate_that_is_not_set(
            self, monkeypatch, value):
        """"""
        monkeypatch.setenv(GATE, value)
        assert config.authorise(GATE, CONFIGURED) is False
        assert config.authorise(GATE, value) is False
        assert config.present(GATE) is False

    @pytest.mark.parametrize("presented", ["", "   "])
    def test_an_empty_presentation_is_denied_against_a_real_token(
            self, configured, presented):
        assert config.authorise(GATE, presented) is False

    @pytest.mark.parametrize("presented", [
        "wrong", CONFIGURED + "x", CONFIGURED[:-1], CONFIGURED.upper(),
    ])
    def test_anything_but_the_token_is_denied(self, configured, presented):
        assert config.authorise(GATE, presented) is False

    def test_the_token_itself_is_allowed(self, configured):
        assert config.authorise(GATE, CONFIGURED) is True

    def test_surrounding_whitespace_is_not_a_different_token(self, configured):
        """"""
        assert config.authorise(GATE, f"  {CONFIGURED}  ") is True

    def test_present_says_whether_one_is_configured_at_all(
            self, monkeypatch, unset):
        assert config.present(GATE) is False
        monkeypatch.setenv(GATE, CONFIGURED)
        assert config.present(GATE) is True

class TestAGateCannotBeReadAsAString:
    """"""

    def test_optional_refuses_the_gate_by_name(self, configured):
        with pytest.raises(config.ConfigError, match="authorise"):
            config.optional(GATE)

    def test_require_refuses_the_gate_by_name(self, configured):
        with pytest.raises(config.ConfigError, match="authorise"):
            config.require(GATE)

    def test_it_refuses_even_when_the_gate_is_unset(self, unset):
        """"""
        with pytest.raises(config.ConfigError, match="authorise"):
            config.optional(GATE)

    def test_the_error_names_both_functions_a_caller_should_use(self, unset):
        with pytest.raises(config.ConfigError) as raised:
            config.optional(GATE)
        message = str(raised.value)
        assert "config.authorise" in message
        assert "config.present" in message
        assert "empty bearer" in message, (
            "an error that does not say what goes wrong teaches nothing, and "
            "the next reader adds the variable to the allowed list"
        )

class TestACredentialWePresentIsNotAGate:
    """"""

    def test_a_presented_credential_is_readable(self, monkeypatch):
        monkeypatch.setenv("COMFY_TOKEN", "abc")
        assert config.comfy_token() == "abc"

    def test_no_token_on_a_lan_box_is_a_legitimate_state(self, monkeypatch):
        monkeypatch.delenv("COMFY_TOKEN", raising=False)
        assert config.comfy_token() == ""

    def test_only_credentials_this_process_checks_are_gated(self):
        assert GATE in config.GATES
        assert "COMFY_TOKEN" not in config.GATES

class TestTheKnobsAreNotCredentials:
    """"""

    def test_an_unparseable_boolean_stops_the_process(self, monkeypatch):
        monkeypatch.setenv("FARM_STATS_PROMPTS", "flase")
        with pytest.raises(config.ConfigError, match="not a boolean"):
            config.flag("FARM_STATS_PROMPTS", True)

    def test_an_unparseable_integer_stops_the_process(self, monkeypatch):
        monkeypatch.setenv("FARM_BUFFER", "two")
        with pytest.raises(config.ConfigError, match="not an integer"):
            config.buffer_depth()

    @pytest.mark.parametrize("value,message", [("0", "below the minimum"),
                                               ("99", "above the maximum")])
    def test_an_out_of_range_knob_stops_the_process(
            self, monkeypatch, value, message):
        monkeypatch.setenv("FARM_BUFFER", value)
        with pytest.raises(config.ConfigError, match=message):
            config.buffer_depth()

    def test_an_absent_knob_falls_back_without_raising(self, monkeypatch):
        for name in ("FARM_BUFFER", "FARM_LEASE_SECONDS", "FARM_MAX_ATTEMPTS"):
            monkeypatch.delenv(name, raising=False)
        assert config.buffer_depth() == 2
        assert config.lease_seconds() == 300
        assert config.max_attempts() == 5
