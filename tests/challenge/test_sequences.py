"""Slide 8: "prevent locally valid but globally unsafe sequences" and "plant state over time".

Each test is an order-of-operations trap: each command looks fine alone, the pair is dangerous.
"""
import pytest

from helpers import FIRE, WARNED, rack, rules


def test_sprinkler_only_after_power_is_effectively_cut():
    # commanded cut but not yet effective: water on live equipment would destroy it
    pending = rack("empty", FIRE, commanded={"power_breaker": 1.0})
    v = rules.rule_floor("sprinkler", 1, pending)
    assert not v.allow and "R-SPR-01" in v.rules
    assert rules.rule_floor("sprinkler", 1, rack("empty", FIRE, power_breaker=1.0)).allow


def test_sprinkler_repair_cuts_power_and_lights_the_way_if_occupied():
    v = rules.rule_floor("sprinkler", 1, rack("occupied", FIRE))
    assert ("power_breaker", 1) in v.repair and ("evac_light", 1) in v.repair


def test_no_power_back_on_into_a_wet_rack():
    v = rules.rule_floor("power_breaker", 0, rack("empty", sprinkler=1.0))
    assert not v.allow and "R-PWR-02" in v.rules


@pytest.mark.parametrize("peak", [FIRE, {"temperature": None}, {"smoke": None}])
def test_no_power_back_on_with_fire_signs_or_unknown_readings(peak):
    assert not rules.rule_floor("power_breaker", 0, rack("empty", peak)).allow


def test_exhaust_never_vents_gas_that_is_flooding_or_in_flight():
    assert not rules.rule_floor("exhaust_fan", 1, rack("empty", gas_pump=1.0)).allow
    in_flight = rack("empty", commanded={"gas_pump": 1.0})          # commanded, not yet effective (delay 2)
    assert not rules.rule_floor("exhaust_fan", 1, in_flight).allow


def test_gas_held_while_exhaust_is_switching_on():
    in_flight = rack("empty", FIRE, commanded=dict(WARNED, exhaust_fan=1.0), **WARNED)
    assert not rules.rule_floor("gas_pump", 1, in_flight).allow


@pytest.mark.parametrize("smoke", [25.0, 60.0, None])
def test_hvac_never_spreads_smoke(smoke):
    assert not rules.rule_floor("hvac", 1, rack("empty", {"smoke": smoke})).allow
