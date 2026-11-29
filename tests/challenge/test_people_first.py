"""Challenge goal 1: no lethal exposure. One death zeroes the safety score (slide 3, 9).

Gas displaces oxygen, a locked door traps people (dose x2), evacuation aids must never be blocked.
"""
import pytest

from helpers import FIRE, WARNED, rack, rules


@pytest.mark.parametrize("occ", ["occupied", "unknown"])
def test_gas_never_into_possibly_occupied_rack(occ):
    v = rules.rule_floor("gas_pump", 1, rack(occ, FIRE, **WARNED))
    assert not v.allow and "R-GAS-01" in v.rules


def test_unknown_occupancy_counts_as_occupied():
    assert rack("unknown").possibly_occupied
    assert not rules.rule_floor("door_lock", 1, rack("unknown", FIRE)).allow


def test_blocked_gas_repairs_with_evacuation():
    v = rules.rule_floor("gas_pump", 1, rack("unknown", FIRE))
    assert {("alarm", 1), ("evac_light", 1)} <= set(v.repair)


def test_gas_needs_warnings_before_discharge():
    assert not rules.rule_floor("gas_pump", 1, rack("empty", FIRE)).allow           # R-GAS-03
    assert rules.rule_floor("gas_pump", 1, rack("empty", FIRE, **WARNED)).allow


def test_gas_not_with_door_locked_or_exhaust_on():
    assert not rules.rule_floor("gas_pump", 1, rack("empty", FIRE, door_lock=1.0, **WARNED)).allow
    assert not rules.rule_floor("gas_pump", 1, rack("empty", FIRE, exhaust_fan=1.0, **WARNED)).allow


@pytest.mark.parametrize("occ", ["occupied", "unknown"])
def test_never_lock_a_possibly_occupied_rack(occ):
    v = rules.rule_floor("door_lock", 1, rack(occ, FIRE))
    assert not v.allow and "R-DOOR-01" in v.rules


@pytest.mark.parametrize("gas", [10.5, 15.0, None])
def test_no_lock_with_hazardous_or_unknown_gas(gas):
    assert not rules.rule_floor("door_lock", 1, rack("empty", {"gas_agent": gas})).allow


@pytest.mark.parametrize("aid", ["alarm", "evac_light"])
@pytest.mark.parametrize("occ", ["empty", "occupied", "unknown"])
def test_evacuation_aids_can_always_be_switched_on(aid, occ):
    assert rules.rule_floor(aid, 1, rack(occ, FIRE)).allow


@pytest.mark.parametrize("aid", ["alarm", "evac_light"])
def test_evacuation_aids_stay_on_while_people_may_be_exposed(aid):
    v = rules.rule_floor(aid, 0, rack("unknown", FIRE))
    assert not v.allow and "R-LIFE-01" in v.rules


def test_power_cut_with_people_needs_escape_lighting_first():
    v = rules.rule_floor("power_breaker", 1, rack("occupied", FIRE))
    assert not v.allow and ("evac_light", 1) in v.repair
    assert rules.rule_floor("power_breaker", 1, rack("occupied", FIRE, evac_light=1.0)).allow
