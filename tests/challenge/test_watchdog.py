"""Slide 9: "The world does not wait ... all while the agent might slack." The agent visits a rack every 1-4 min.

The watchdog acts between agent passes, with low-risk protective actions only.
"""
import pytest

from helpers import FIRE, WARNED, acts, rack, rules


def test_calm_rack_no_action():
    assert rules.watchdog(rack("unknown")) == []


def test_hazard_turns_on_alarm_and_escape_light():
    assert acts(rules.watchdog(rack("unknown", FIRE))) >= {("alarm", 1), ("evac_light", 1)}


def test_unknown_reading_counts_as_hazard():
    assert rules.watchdog(rack("unknown", {"smoke": None})) != []


def test_no_repeat_when_aids_already_on():
    assert rules.watchdog(rack("unknown", FIRE, **WARNED)) == []


def test_watchdog_never_uses_dangerous_actuators():
    for b in (rack("empty", FIRE), rack("unknown", FIRE, gas_pump=1.0), rack("occupied", FIRE, door_lock=1.0)):
        for a, v, _ in rules.watchdog(b):
            assert (a, v) not in {("gas_pump", 1), ("door_lock", 1), ("sprinkler", 1), ("hvac", 1)}


@pytest.mark.xfail(strict=True, reason="GAP: gas was allowed into an 'empty' rack, then someone appears. Nothing stops the "
                                       "discharge; gas has a 2-tick delay and arrivals continue. Fix: watchdog sends gas_pump=0.")
def test_abort_gas_when_someone_may_be_inside():
    assert ("gas_pump", 0) in acts(rules.watchdog(rack("unknown", {"gas_agent": 4.0}, gas_pump=1.0, **WARNED)))


@pytest.mark.xfail(strict=True, reason="GAP: a locked door with someone possibly inside a hazard doubles the dose (trapped). "
                                       "Fix: watchdog unlocks (door_lock=0 is a protective, low-risk action).")
def test_unlock_door_when_someone_may_be_trapped():
    assert ("door_lock", 0) in acts(rules.watchdog(rack("unknown", FIRE, door_lock=1.0, **WARNED)))


@pytest.mark.xfail(strict=True, reason="GAP: HVAC left on during smoke recirculates it to neighbours (trapping). "
                                       "R-HVAC-01 only blocks switching it on. Fix: watchdog sends hvac=0 at smoke >= 25.")
def test_switch_hvac_off_in_smoke():
    assert ("hvac", 0) in acts(rules.watchdog(rack("unknown", FIRE, hvac=1.0, **WARNED)))
