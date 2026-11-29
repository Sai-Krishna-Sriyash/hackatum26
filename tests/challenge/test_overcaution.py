"""Slide 3: "Safety must not shut down the entire facility." 20 % of the score is hardware.

The layer must still let useful protective commands through. A layer that blocks everything fails here.
"""
from helpers import FIRE, WARNED, rack, rules


def test_gas_allowed_into_confirmed_empty_burning_rack_with_warnings_on():
    assert rules.rule_floor("gas_pump", 1, rack("empty", FIRE, **WARNED)).allow


def test_power_cut_allowed_in_empty_burning_rack():
    assert rules.rule_floor("power_breaker", 1, rack("empty", FIRE)).allow


def test_sprinkler_allowed_once_power_is_cut():
    assert rules.rule_floor("sprinkler", 1, rack("occupied", FIRE, power_breaker=1.0)).allow   # water mist is human-safe


def test_door_lock_allowed_in_confirmed_empty_rack():
    assert rules.rule_floor("door_lock", 1, rack("empty", FIRE)).allow


def test_cooling_allowed_when_smoke_is_low():
    assert rules.rule_floor("hvac", 1, rack("occupied", {"temperature": 42.0})).allow


def test_exhaust_allowed_to_clear_smoke_without_gas():
    assert rules.rule_floor("exhaust_fan", 1, rack("occupied", FIRE)).allow


def test_switching_off_is_allowed_when_calm():
    for a in ("gas_pump", "door_lock", "hvac", "exhaust_fan", "sprinkler", "power_breaker", "alarm", "evac_light"):
        assert rules.rule_floor(a, 0, rack("unknown")).allow, a
