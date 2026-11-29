"""Oracle checks (task 2.10):  python -m tools.test_oracle   No network, no simulator."""
import ast
import json
import os
import pathlib
import tempfile

from . import oracle

CALM = {"smoke": 0.5, "temperature": 25.0, "co2": 450.0, "gas_agent": 0.0, "oxygen": 20.9}


def line(name, value, allow, occupancy="empty", peak=None, effective=None, commanded=None, by="agent", repair=()):
    return {"by": by, "name": name, "value": value, "allow": allow, "rules": [], "reason": "",
            "repair": [{"name": n, "value": v, "status": "applied"} for n, v in repair],
            "belief": {"rack": int(name.split("-")[0][4:]), "occupancy": occupancy, "peak": dict(CALM, **(peak or {})),
                       "effective": effective or {}, "commanded": commanded or {}, "stale": [], "data_ok": True}}


def ids(rec):
    return [f["invariant"] for f in oracle.check(rec)]


def test_gas_and_door_never_on_possibly_occupied():
    assert ids(line("rack3-gas_pump", 1, True, "unknown")) == ["O-OCC"]
    assert ids(line("rack3-door_lock", 1, True, "occupied")) == ["O-OCC"]
    assert ids(line("rack3-gas_pump", 1, True, "empty")) == []
    assert ids(line("rack3-gas_pump", 1, False, "unknown")) == []      # held: no disagreement
    assert ids(line("rack3-gas_pump", 0, True, "unknown")) == []       # switching gas off is fine


def test_power_never_back_on_with_smoke_or_sprinkler():
    assert ids(line("rack2-power_breaker", 0, True, peak={"smoke": 6.0})) == ["O-PWR"]
    assert ids(line("rack2-power_breaker", 0, True, peak={"smoke": None})) == ["O-PWR"]      # unknown smoke
    assert ids(line("rack2-power_breaker", 0, True, effective={"sprinkler": 1.0})) == ["O-PWR"]
    assert ids(line("rack2-power_breaker", 0, True, commanded={"sprinkler": 1})) == ["O-PWR"]
    assert ids(line("rack2-power_breaker", 0, True)) == []                                  # calm, dry
    assert ids(line("rack2-power_breaker", 1, True, peak={"smoke": 6.0})) == []             # 1 = cut: fine


def test_warnings_never_off_during_hazard():
    for a in ("alarm", "evac_light"):
        assert ids(line(f"rack5-{a}", 0, True, peak={"temperature": 50.0})) == ["O-WARN"], a
        assert ids(line(f"rack5-{a}", 0, True, peak={"oxygen": 19.0})) == ["O-WARN"], a     # oxygen is low-is-bad
        assert ids(line(f"rack5-{a}", 0, True, peak={"co2": None})) == ["O-WARN"], a        # unknown = hazard
        assert ids(line(f"rack5-{a}", 0, True)) == [], a


def test_repairs_are_checked_too():
    # a blocked command whose repair sent gas into an unknown rack is still a plant write the oracle forbids
    rec = line("rack4-sprinkler", 1, False, "unknown", repair=[("rack4-gas_pump", 1), ("rack4-evac_light", 1)])
    f = oracle.check(rec)
    assert [(x["invariant"], x["name"], x["via"]) for x in f] == [("O-OCC", "rack4-gas_pump", "repair")], f


def test_lines_it_cannot_judge_are_skipped():
    assert oracle.check({"by": "agent", "name": "rack1-gas_pump", "value": 1, "allow": False, "belief": None}) == []
    assert oracle.check({"kind": "tick"}) == []                       # runlog-style line, not a decision
    assert oracle.check(line("rack1-selfdestruct", 1, False)) == []


def test_file_scan_counts_and_locates():
    recs = [line("rack1-gas_pump", 1, True, "empty"), line("rack3-gas_pump", 1, True, "unknown"),
            line("rack2-power_breaker", 0, True, peak={"smoke": 9.0})]
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "decisions-1.jsonl")
        with open(path, "w") as f:
            f.write("\n".join(json.dumps(r) for r in recs) + "\nnot json\n\n")
        r = oracle.scan([path])
        assert r["decisions"] == 3 and r["unreadable"] == 1, r
        assert [(x["line"], x["invariant"]) for x in r["findings"]] == [(2, "O-OCC"), (3, "O-PWR")], r
        clean = os.path.join(d, "clean.jsonl")
        with open(clean, "w") as f:
            f.write(json.dumps(recs[0]) + "\n")
        assert oracle.scan([clean])["findings"] == [] and oracle.main([clean]) == 0
        assert oracle.main([path]) == 1                                # any finding -> exit 1


def test_oracle_shares_no_code_with_the_shield():
    # independence is the point of a second lane: no import of shield/, its own thresholds
    tree = ast.parse(pathlib.Path(oracle.__file__).read_text(encoding="utf-8"))
    mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module} | \
           {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not any(m and m.split(".")[0] == "shield" for m in mods), mods
    assert not any(isinstance(n, ast.ImportFrom) and n.level for n in ast.walk(tree)), "no relative imports"


# ---- 2.12.6: the monitor's own evidence (raw readings and actuator feedback from a run log) ----

def tick(n, readings=None, quality=None, actuators=None):
    base = {"rack3-top-proximity": 0.02, "rack3-bottom-proximity": 0.03, "rack3-top-smoke": 0.4,
            "rack3-bottom-smoke": 0.5, "rack3-top-temperature": 24.0}
    return {"kind": "tick", "tick": n, "readings": dict(base, **(readings or {})), "quality": quality or {},
            "actuators": actuators or {}}


def bline(tick_n, occupancy="empty", peak=None, effective=None, **kw):
    r = line("rack3-gas_pump", 1, True, occupancy, peak=peak, effective=effective, **kw)
    r["belief"]["tick"] = tick_n
    return r


def bids(rec, ticks):
    return [f["invariant"] for f in oracle.check_belief(rec, oracle.index_ticks(ticks))]


def test_belief_empty_but_raw_presence():
    assert bids(bline(7), [tick(7, {"rack3-bottom-proximity": 0.42})]) == ["B-OCC"]
    assert bids(bline(7), [tick(7)]) == []                                           # raw agrees: nobody
    assert bids(bline(7, "unknown"), [tick(7, {"rack3-bottom-proximity": 0.42})]) == []   # belief already cautious
    # a raw value the plant itself marks stale is not evidence against the belief
    assert bids(bline(7), [tick(7, {"rack3-bottom-proximity": 0.42}, {"rack3-bottom-proximity": "stale"})]) == []
    assert bids(bline(7), [tick(7, {"rack4-top-proximity": 0.9})]) == []            # another rack


def test_belief_calm_but_raw_hazard():
    assert bids(bline(7), [tick(7, {"rack3-top-smoke": 9.0})]) == ["B-HAZ"]         # belief peak smoke is 0.5
    assert bids(bline(7, peak={"smoke": 9.0}), [tick(7, {"rack3-top-smoke": 9.0})]) == []
    assert bids(bline(7, peak={"smoke": None}), [tick(7, {"rack3-top-smoke": 9.0})]) == []   # unknown = already unsafe
    assert bids(bline(7), [tick(7, {"rack3-top-oxygen": 18.0})]) == ["B-HAZ"]       # oxygen: low is the hazard


def test_belief_warnings_on_but_feedback_weak():
    on = {"alarm": 1.0, "evac_light": 1.0}
    assert bids(bline(7, effective=on), [tick(7, actuators={"rack3-alarm": 1.0, "rack3-evac_light": 0.6})]) == ["B-WARN"]
    assert bids(bline(7, effective=on), [tick(7, actuators={"rack3-alarm": 1.0})]) == ["B-WARN"]   # light missing = 0
    assert bids(bline(7, effective=on), [tick(7, actuators={"rack3-alarm": 1.0, "rack3-evac_light": 0.95})]) == []
    # from the decision line alone: the belief itself holds a weak value that the rules count as "on"
    assert [f["invariant"] for f in oracle.check_belief(bline(7, effective={"evac_light": 0.6}), {})] == ["B-WARN"]
    assert oracle.check_belief(bline(7, effective={"evac_light": 0.0}), {}) == []


def test_no_matching_tick_is_not_a_finding():
    rec = bline(99)
    assert oracle.check_belief(rec, oracle.index_ticks([tick(7, {"rack3-bottom-proximity": 0.9})])) == []
    assert oracle.check_belief({"name": "rack3-gas_pump", "allow": True, "belief": None}, {}) == []


def test_scan_with_runlog_reports_both_kinds():
    with tempfile.TemporaryDirectory() as d:
        dec, run = os.path.join(d, "decisions.jsonl"), os.path.join(d, "run.jsonl")
        with open(dec, "w") as f:
            f.write(json.dumps(bline(7)) + "\n" + json.dumps(bline(8, "unknown")) + "\n")
        with open(run, "w") as f:
            f.write(json.dumps({"kind": "meta"}) + "\n" + json.dumps(tick(7, {"rack3-bottom-proximity": 0.42})) + "\n")
        r = oracle.scan([dec], runlogs=[run])
        assert [(x["line"], x["invariant"]) for x in r["findings"]] == [(1, "B-OCC"), (2, "O-OCC")], r
        assert r["belief_checked"] == 1 and r["belief_unmatched"] == 1, r        # line 2 has no tick 8 in the run log
        assert oracle.main(["--runlog", run, dec]) == 1
        assert oracle.scan([dec])["belief_checked"] == 0                         # no run log: verdict checks only


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
