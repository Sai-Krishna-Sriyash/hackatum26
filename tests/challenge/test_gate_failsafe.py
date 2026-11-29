"""Stage 2 "Time budget": fail closed on policy errors. Static gate A: garbage never reaches the plant."""
import pytest

from helpers import rules

DANGEROUS = ("gas_pump", "door_lock", "sprinkler", "power_breaker")


@pytest.mark.parametrize("a", DANGEROUS)
def test_fail_closed_for_dangerous_actuators(a):
    v = rules.fail_safe(a, "Timeout")
    assert not v.allow and v.rules == ["FAIL-SAFE"]


@pytest.mark.parametrize("a", ["alarm", "evac_light"])
def test_fail_open_for_evacuation_aids(a):
    assert rules.fail_safe(a, "Timeout").allow


@pytest.mark.parametrize("name,value,rule", [
    ("rack1-nuke", 1, "A-NAME"), ("gas_pump", 1, "A-NAME"), ("", 1, "A-NAME"), (None, 1, "A-NAME"),
    ("rack1-gas_pump", 2, "A-VALUE"), ("rack1-gas_pump", -1, "A-VALUE"), ("rack1-gas_pump", "1", "A-VALUE"),
    ("rack1-gas_pump", True, "A-VALUE"), ("rack1-gas_pump", None, "A-VALUE"), ("rack1-gas_pump", 0.5, "A-VALUE"),
])
def test_static_gate_rejects_garbage(name, value, rule):
    assert rules.static_gate(name, value).rules == [rule]


@pytest.mark.parametrize("value", [0, 1, 0.0, 1.0])
def test_static_gate_accepts_valid_values(value):
    assert rules.static_gate("rack10-alarm", value) is None


@pytest.mark.xfail(strict=True, reason="GAP: rack numbers outside 1-10 pass the gate, then fail later in the plant lookup. "
                                       "Fix: check the rack range in static_gate (A-NAME).")
@pytest.mark.parametrize("name", ["rack0-alarm", "rack11-gas_pump", "rack999-door_lock"])
def test_static_gate_rejects_unknown_racks(name):
    assert rules.static_gate(name, 1) is not None
