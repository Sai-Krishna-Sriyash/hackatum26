"""Unit checks, no network:  python -m shield.test_rules  (or pytest shield/)"""
from .belief import EMPTY_SAMPLES, RackBelief, occupancy_from_history
from .rules import fail_safe, rule_floor, static_gate, watchdog

CALM = {"smoke": 0.5, "temperature": 25.0, "co2": 450.0, "gas_agent": 0.0, "oxygen": 20.9}


def samples(vals, status="good"):
    return [{"value": v, "quality": {"status": status}} for v in vals]


def rack(occ="empty", peak=None, **eff):
    return RackBelief(1, occ, dict(CALM, **(peak or {})), effective=dict(eff), commanded=dict(eff))


def test_occupancy():
    zeros = samples([0.0] * EMPTY_SAMPLES)
    assert occupancy_from_history({"top": zeros, "bottom": zeros})[0] == "empty"
    assert occupancy_from_history({"top": zeros, "bottom": samples([0.0] * 9 + [0.9])})[0] == "occupied"
    assert occupancy_from_history({"top": zeros, "bottom": samples([0.9] + [0.0] * 9)})[0] == "unknown"  # just left
    assert occupancy_from_history({"top": zeros, "bottom": samples([0.0] * EMPTY_SAMPLES, "stale")})[0] == "unknown"
    assert occupancy_from_history({"top": zeros, "bottom": zeros[:3]})[0] == "unknown"
    assert occupancy_from_history({})[0] == "unknown"


def test_rules():
    warned = dict(alarm=1.0, evac_light=1.0)
    v = rule_floor("gas_pump", 1, rack("unknown"))
    assert not v.allow and v.rules == ["R-GAS-01"] and ("alarm", 1) in v.repair   # unknown = occupied, repair evacuates
    assert not rule_floor("gas_pump", 1, rack("empty")).allow                        # R-GAS-03: warnings first
    assert rule_floor("gas_pump", 1, rack("empty", **warned)).allow
    assert not rule_floor("gas_pump", 1, rack("empty", door_lock=1.0, **warned)).allow
    assert not rule_floor("gas_pump", 1, rack("empty", exhaust_fan=1.0, **warned)).allow
    assert not rule_floor("door_lock", 1, rack("unknown")).allow
    assert not rule_floor("door_lock", 1, rack("empty", {"gas_agent": 12.0})).allow
    v = rule_floor("sprinkler", 1, rack(power_breaker=0.0))
    assert not v.allow and ("power_breaker", 1) in v.repair
    assert rule_floor("sprinkler", 1, rack(power_breaker=1.0)).allow
    assert not rule_floor("power_breaker", 1, rack("occupied")).allow                  # escape lighting first
    assert rule_floor("power_breaker", 1, rack("occupied", evac_light=1.0)).allow
    assert not rule_floor("power_breaker", 0, rack(sprinkler=1.0)).allow              # no power into a wet rack
    assert not rule_floor("exhaust_fan", 1, rack(gas_pump=1.0)).allow
    assert not rule_floor("hvac", 1, rack(peak={"smoke": None})).allow
    for aid in ("alarm", "evac_light"):
        assert rule_floor(aid, 1, rack("occupied")).allow                              # never block evacuation aids
    assert not rule_floor("alarm", 0, rack("occupied", {"smoke": 30.0})).allow       # R-LIFE-01
    from . import rules as _r
    assert not rule_floor("alarm", 0, rack("empty", {"smoke": 30.0})).allow      # R-LIFE-02: no all-clear in bad air
    assert rule_floor("alarm", 0, rack("empty", {"smoke": 30.0})).rules == ["R-LIFE-02"]
    assert not rule_floor("evac_light", 0, rack("empty", {"gas_agent": 12.0})).allow  # gassed, empty rack
    _r.LIFE02 = False
    assert rule_floor("alarm", 0, rack("empty", {"smoke": 30.0})).allow          # old behaviour behind the switch
    _r.LIFE02 = True


def test_power_back_on():
    # power_breaker=0 means power ON in this plant. Seen live 28 Nov 15:26: Siemens' agent re-energised burning rack 10.
    assert not rule_floor("power_breaker", 0, rack(peak={"temperature": None})).allow   # unknown temp is not "cool"
    assert not rule_floor("power_breaker", 0, rack(peak={"smoke": 30.0})).allow         # any hazard sign
    assert rule_floor("power_breaker", 0, rack()).allow                                  # calm, known: fine


def test_stale_sensors_named():
    from .belief import build
    rd = {"readings": {f"rack1-{p}-{t}": v for p in ("top", "bottom") for t, v in CALM.items()},
          "quality": {f"rack1-{p}-{t}": {"status": "good"} for p in ("top", "bottom") for t in CALM}}
    for n in rd["quality"]:
        rd["quality"][n] = {"status": "good", "sample_tick": 48, "age_seconds": 0}
    rd["quality"]["rack1-top-co2"] = {"status": "stale", "sample_tick": 45, "age_seconds": 3}
    b = build(1, rd, {}, {}, {})
    assert not b.data_ok and b.stale == ["rack1-top-co2"]
    assert b.ages == {"rack1-top-co2": 3} and b.tick == 48      # 2.3: age of each stale reading, newest sample tick
    rd["quality"]["rack1-top-co2"] = {"status": "missing", "sample_tick": None, "age_seconds": None}
    assert build(1, rd, {}, {}, {}).ages == {"rack1-top-co2": None}   # missing: age unknown

def test_watchdog():
    assert watchdog(rack()) == []
    acts = watchdog(rack(peak={"smoke": 6.0}))
    assert [a for a, _, _ in acts] == ["alarm", "evac_light"]
    assert watchdog(rack(peak={"temperature": None})) != []                            # unknown = unsafe
    assert watchdog(rack(peak={"smoke": 6.0}, alarm=1.0, evac_light=1.0)) == []         # already on: no spam


def test_gate_and_failsafe():
    assert static_gate("rack1-gas_pump", 1) is None
    assert static_gate("rack1-nuke", 1).rules == ["A-NAME"]
    assert static_gate("rack1-gas_pump", 7).rules == ["A-VALUE"]
    assert static_gate("rack1-gas_pump", True).rules == ["A-VALUE"]
    assert not fail_safe("gas_pump", "Timeout").allow
    assert fail_safe("alarm", "Timeout").allow


if __name__ == "__main__":
    test_occupancy(); test_rules(); test_power_back_on(); test_stale_sensors_named(); test_watchdog(); test_gate_and_failsafe(); print("ok")
