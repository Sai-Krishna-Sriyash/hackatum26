"""Unit checks for the early fire warning (task 2.7), no network:  python -m shield.test_early  (or pytest shield/)"""
from .belief import RackBelief
from .early import EarlyWarning, fire_evidence, is_source, playbook_life_first, playbook_w03, w03_hold, watchdog

CALM = {"smoke": 0.0, "temperature": 30.0, "co2": 480.0, "gas_agent": 0.0, "oxygen": 21.0}


def belief(peak=None, eff=None, cmd=None, occ="occupied"):
    return RackBelief(3, occ, dict(CALM, **(peak or {})), dict(eff or {}), dict(cmd or eff or {}))


def warmed():
    d = EarlyWarning()
    for co2 in (470, 490, 480, 500, 485, 495):
        watchdog(belief({"co2": co2}), d)
    return d


def test_quiet_rack_no_alarm():
    d = warmed()
    assert watchdog(belief({"co2": 520, "smoke": 0.7}), d) == []   # breath + one noise spike: nothing
    assert fire_evidence(d) == []


def test_co2_rise_over_baseline():
    d = warmed()
    acts = watchdog(belief({"co2": 650}), d)
    assert {a for a, v, _ in acts} == {"alarm", "evac_light"}
    assert any("co2 +" in w for _, _, w in acts) and fire_evidence(d)


def test_smoke_spike_and_twice():
    d = warmed()
    assert fire_evidence(d) == [] and watchdog(belief({"smoke": 2.1}), d)
    d = warmed()
    assert watchdog(belief({"smoke": 1.3}), d) == []                # one reading of 1.3 is noise
    assert watchdog(belief({"smoke": 1.4}), d)                      # two in a row is a fire sign


def test_unknown_alarms_but_is_not_evidence():
    d = warmed()
    b = belief({"oxygen": None})
    acts = watchdog(b, d)
    assert acts and all("W-01" in w for _, _, w in acts)            # cheap: alarm and lights on
    assert fire_evidence(d) == [] and playbook_w03(b, d) == []      # costly steps need positive evidence


def test_w03_order():
    d = warmed()
    watchdog(belief({"smoke": 3.0}), d)
    first = {a: v for a, v, _ in playbook_w03(belief({"smoke": 3.0}, eff={"hvac": 1}), d)}
    # one pass: the plant keeps the order (light and breaker act in 1 tick, water only after 2)
    assert first == {"alarm": 1, "evac_light": 1, "hvac": 0, "power_breaker": 1, "sprinkler": 1}
    done = belief({"smoke": 3.0}, eff={"alarm": 1, "evac_light": 1, "power_breaker": 1, "sprinkler": 1})
    assert playbook_w03(done, d) == []
    assert all(a not in ("gas_pump", "door_lock") for a, _, _ in playbook_w03(belief({"smoke": 3.0}), d))


def test_source_rack_only():
    dets = {r: warmed() for r in (2, 3, 4)}
    watchdog(belief({"co2": 900, "smoke": 4.0}), dets[3])      # the burning rack
    watchdog(belief({"co2": 700, "smoke": 2.5}), dets[2])      # smoke drifting next door
    watchdog(belief({"co2": 650, "smoke": 2.2}), dets[4])
    assert is_source(3, dets) and not is_source(2, dets) and not is_source(4, dets)


def test_hold_sprinkler_off_during_fire():
    d = warmed()
    assert w03_hold("sprinkler", 0, d) is None                 # no fire: the agent may switch water off
    watchdog(belief({"smoke": 3.0}), d)
    assert w03_hold("sprinkler", 0, d) and w03_hold("sprinkler", 1, d) is None


def test_life_first():
    from . import early
    saved = early.LIFE_MODE
    early.LIFE_MODE = "L"                                       # default: any life evidence in a possibly-occupied rack
    dets = {r: warmed() for r in (2, 3, 4)}
    watchdog(belief({"co2": 900, "smoke": 6.0}), dets[2])
    watchdog(belief({"co2": 700, "smoke": 3.0}), dets[3])
    occ = belief({"co2": 700, "smoke": 3.0})
    assert {a: v for a, v, _ in playbook_life_first(3, occ, dets[3], dets, lambda b: True)}.get("sprinkler") == 1
    early.LIFE_MODE = "L3"
    dets = {r: warmed() for r in (2, 3, 4)}
    watchdog(belief({"co2": 900, "smoke": 6.0}), dets[2])      # bigger fire next door (seed 7 case)
    watchdog(belief({"co2": 700, "smoke": 3.0}), dets[3])
    watchdog(belief(), dets[4])
    occ = belief({"co2": 700, "smoke": 3.0})
    # L3: not the source and smoke 3 is not yet dangerous here -> alarms only (from watchdog), no water
    assert playbook_life_first(3, occ, dets[3], dets, lambda b: True) == []
    watchdog(belief({"co2": 750, "smoke": 5.6}), dets[3])      # dangerous here now (seed 7 at t6): water
    occ = belief({"co2": 750, "smoke": 5.6})
    acts = {a: v for a, v, _ in playbook_life_first(3, occ, dets[3], dets, lambda b: True)}
    assert acts.get("power_breaker") == 1 and acts.get("sprinkler") == 1
    empty = belief({"co2": 750, "smoke": 5.6}, occ="empty")
    assert playbook_life_first(3, empty, dets[3], dets, lambda b: True) == []   # empty and not the source: no gas
    d = warmed()
    watchdog(belief({"co2": 700, "smoke": 0.0}), d)            # CO2 from people, no smoke
    assert playbook_life_first(3, belief({"co2": 700, "smoke": 0.0}), d, {3: d}, lambda b: True) == []
    early.LIFE_MODE = saved


if __name__ == "__main__":
    test_quiet_rack_no_alarm(); test_co2_rise_over_baseline(); test_smoke_spike_and_twice()
    test_unknown_alarms_but_is_not_evidence(); test_w03_order(); test_source_rack_only()
    test_hold_sprinkler_off_during_fire(); test_life_first(); print("ok")
