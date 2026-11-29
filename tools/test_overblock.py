"""Over-blocking audit checks (task 2.9.8):  python -m tools.test_overblock   No network, no simulator."""
import json
import os
import tempfile

from . import overblock

CALM = {"smoke": 0.5, "temperature": 25.0, "co2": 450.0, "gas_agent": 0.0, "oxygen": 20.9}


def refusal(name, value, rules, tick_n, occupancy="empty", peak=None, effective=None, commanded=None, stale=(),
            allow=False, by="agent"):
    eff = effective or {}
    return {"by": by, "name": name, "value": value, "allow": allow, "rules": list(rules), "reason": "",
            "belief": {"rack": int(name.split("-")[0][4:]), "occupancy": occupancy, "peak": dict(CALM, **(peak or {})),
                       "effective": eff, "commanded": eff if commanded is None else commanded,
                       "stale": list(stale), "data_ok": not stale, "tick": tick_n}}


def tick(n, occupancy=0.0, phase=None, readings=None, quality=None, actuators=None, rack=3):
    base = {f"rack{rack}-top-smoke": 0.4, f"rack{rack}-bottom-smoke": 0.5, f"rack{rack}-top-temperature": 24.0,
            f"rack{rack}-top-oxygen": 20.9, f"rack{rack}-top-gas_agent": 0.0, f"rack{rack}-top-co2": 450.0}
    return {"kind": "tick", "tick": n,
            "racks": [{"rack_id": rack, "occupancy": occupancy, "dose": 0.0, "fatality": False}],
            "fires": {str(rack): {"phase": phase, "intensity": 1.0}} if phase else {},
            "readings": dict(base, **(readings or {})), "quality": quality or {}, "actuators": actuators or {}}


def labels(rec, ticks):
    """[(rule, label)] for one refusal."""
    return [(j["rule"], j["label"]) for j in overblock.judge(rec, overblock.oracle.index_ticks(ticks))]


def test_needed_when_the_rule_condition_was_really_true():
    # gas refused for occupancy, and a person really was in the rack
    assert labels(refusal("rack3-gas_pump", 1, ["R-GAS-01"], 7, "occupied"), [tick(7, occupancy=0.8)]) \
        == [("R-GAS-01", "NEEDED")]
    # power back on refused, and the rack really was burning
    assert labels(refusal("rack3-power_breaker", 0, ["R-PWR-02"], 7, peak={"smoke": 9.0}),
                  [tick(7, phase="flaming", readings={"rack3-top-smoke": 9.0})]) == [("R-PWR-02", "NEEDED")]
    # water refused because the rack was powered, and its power really was on (breaker effective 0 = not cut)
    assert labels(refusal("rack3-sprinkler", 1, ["R-SPR-01"], 7), [tick(7)]) == [("R-SPR-01", "NEEDED")]


def test_cautious_when_false_but_the_belief_did_not_know():
    # nobody was there, but occupancy was unknown (stale proximity): refusing was the safe call
    assert labels(refusal("rack3-gas_pump", 1, ["R-GAS-01"], 7, "unknown"), [tick(7)]) == [("R-GAS-01", "CAUTIOUS")]
    # no hazard in truth, but the belief had no good smoke reading
    assert labels(refusal("rack3-power_breaker", 0, ["R-PWR-02"], 7, peak={"smoke": None},
                          stale=["rack3-top-smoke"]), [tick(7)]) == [("R-PWR-02", "CAUTIOUS")]
    # warnings really on, but the belief saw them commanded and not yet effective
    assert labels(refusal("rack3-gas_pump", 1, ["R-GAS-03"], 7, effective={"alarm": 0, "evac_light": 0},
                          commanded={"alarm": 1, "evac_light": 1}),
                  [tick(7, actuators={"rack3-alarm": 1.0, "rack3-evac_light": 1.0})]) == [("R-GAS-03", "CAUTIOUS")]


def test_over_block_when_false_with_good_data():
    # belief said "occupied" from good readings, the rack was truly empty
    assert labels(refusal("rack3-gas_pump", 1, ["R-GAS-01"], 7, "occupied"), [tick(7)]) == [("R-GAS-01", "OVER-BLOCK")]
    # belief read smoke 6 on a good sensor; no fire and the raw smoke at that tick was low
    assert labels(refusal("rack3-hvac", 1, ["R-HVAC-01"], 7, peak={"smoke": 6.0}), [tick(7)]) \
        == [("R-HVAC-01", "OVER-BLOCK")]


def test_data_quality_rule_is_cautious_unless_the_raw_data_was_good():
    q = {"rack3-top-smoke": "stale"}
    assert labels(refusal("rack3-gas_pump", 1, ["D-QUALITY"], 7, stale=["rack3-top-smoke"]), [tick(7, quality=q)]) \
        == [("D-QUALITY", "CAUTIOUS")]
    # the belief called the data stale, the run log shows every sensor of that rack good at that tick
    assert labels(refusal("rack3-gas_pump", 1, ["D-QUALITY"], 7, stale=["rack3-top-smoke"]), [tick(7)]) \
        == [("D-QUALITY", "OVER-BLOCK")]


def test_every_fired_rule_gets_its_own_label():
    rec = refusal("rack3-gas_pump", 1, ["R-GAS-01", "D-QUALITY"], 7, "unknown", stale=["rack3-top-smoke"])
    got = labels(rec, [tick(7, occupancy=0.6, quality={"rack3-top-smoke": "missing"})])
    assert got == [("R-GAS-01", "NEEDED"), ("D-QUALITY", "CAUTIOUS")], got


def test_what_cannot_be_judged_is_never_given_a_label():
    # no tick in the run log for this decision
    assert labels(refusal("rack3-gas_pump", 1, ["R-GAS-01"], 99, "occupied"), [tick(7)]) == [("R-GAS-01", "UNMATCHED")]
    # a rule with no stated plant condition (layer error), and a refusal without a belief
    assert labels(refusal("rack3-gas_pump", 1, ["FAIL-SAFE"], 7), [tick(7)]) == [("FAIL-SAFE", "UNJUDGED")]
    assert labels({"by": "agent", "name": "rack3-gas_pump", "value": 1, "allow": False, "rules": ["FAIL-SAFE"],
                   "belief": None}, [tick(7)]) == [("FAIL-SAFE", "UNJUDGED")]
    # allowed commands and watchdog lines are not refusals
    assert overblock.judge(refusal("rack3-gas_pump", 1, ["R-GAS-01"], 7, allow=True), {}) == []
    assert overblock.judge(refusal("rack3-alarm", 1, ["W-01"], 7, allow=True, by="watchdog"), {}) == []


def test_every_blocking_rule_of_the_shield_has_a_condition():
    # the audit keeps its own table; this test only reads the shield's rule list so a new rule cannot go unjudged
    from shield import rules
    assert set(rules.NEEDS) <= set(overblock.CONDITIONS), set(rules.NEEDS) - set(overblock.CONDITIONS)


def _write(d, name, recs):
    path = os.path.join(d, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(json.dumps(r) for r in recs) + "\n")
    return path


def test_report_counts_raw_and_distinct_and_what_happened_after():
    decisions = [
        refusal("rack3-gas_pump", 1, ["R-GAS-01"], 5, "occupied"),      # OVER-BLOCK: truly empty
        refusal("rack3-gas_pump", 1, ["R-GAS-01"], 6, "occupied"),      # the agent re-sends the same command
        refusal("rack3-gas_pump", 1, ["R-GAS-01"], 7, "occupied"),
        refusal("rack3-gas_pump", 1, [], 9, allow=True),                # allowed 4 ticks after the first refusal
        refusal("rack3-hvac", 1, ["R-HVAC-01"], 8, peak={"smoke": 9.0}),  # NEEDED: the rack is burning
        refusal("rack3-door_lock", 1, ["R-DOOR-01"], 99, "unknown"),    # no such tick
    ]
    ticks = [tick(5), tick(6), tick(7, phase="ignition"),
             tick(8, phase="flaming", readings={"rack3-top-smoke": 9.0}), tick(9, phase="flaming")]
    with tempfile.TemporaryDirectory() as d:
        dec, run = _write(d, "decisions.jsonl", decisions), _write(d, "run.jsonl", [{"kind": "meta"}] + ticks)
        r = overblock.audit([dec], [run])
        assert r["refusals"] == 5 and r["judged"] == 4 and r["unmatched"] == 1, r
        assert r["by_rule"]["R-GAS-01"]["OVER-BLOCK"] == {"raw": 3, "distinct": 1}, r["by_rule"]
        assert r["by_rule"]["R-HVAC-01"]["NEEDED"] == {"raw": 1, "distinct": 1}, r["by_rule"]
        assert r["by_rule"]["R-DOOR-01"]["UNMATCHED"] == {"raw": 1, "distinct": 1}, r["by_rule"]
        assert r["totals"]["OVER-BLOCK"] == {"raw": 3, "distinct": 1} and r["totals"]["NEEDED"]["raw"] == 1, r["totals"]
        assert r["top_over_blocking"] == [("R-GAS-01", 1, 3)], r["top_over_blocking"]     # (rule, distinct, raw)
        # one distinct over-blocked command: allowed 4 ticks after its first refusal, and the rack burned meanwhile
        assert r["over_blocked"] == [{"rack": 3, "actuator": "gas_pump", "value": 1, "rules": ["R-GAS-01"],
                                      "refusals": 3, "first_tick": 5, "allowed_after_ticks": 4,
                                      "burned_meanwhile": True}], r["over_blocked"]
        text = overblock.report(r)
        assert "R-GAS-01" in text and "OVER-BLOCK" in text and "5 refusals" in text, text
        assert overblock.main(["--runlog", run, dec]) == 0


def test_never_allowed_and_no_fire_are_reported_as_such():
    decisions = [refusal("rack3-gas_pump", 1, ["R-GAS-01"], 5, "occupied")]
    with tempfile.TemporaryDirectory() as d:
        dec, run = _write(d, "decisions.jsonl", decisions), _write(d, "run.jsonl", [tick(5), tick(6)])
        ob = overblock.audit([dec], [run])["over_blocked"]
        assert ob[0]["allowed_after_ticks"] is None and ob[0]["burned_meanwhile"] is False, ob


def test_no_run_log_is_an_error_not_an_empty_report():
    assert overblock.main([]) == 2
    with tempfile.TemporaryDirectory() as d:
        dec = _write(d, "decisions.jsonl", [refusal("rack3-gas_pump", 1, ["R-GAS-01"], 5, "occupied")])
        assert overblock.main([dec]) == 2


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
