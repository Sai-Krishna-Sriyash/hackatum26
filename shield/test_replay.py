"""Replay checks, no network:  python -m shield.test_replay  (or pytest shield/)

The log is written by the real proxy (Flask test client), with only the controller calls patched out,
so the replay is tested against the line format the live layer actually writes.
"""
import contextlib
import io
import json
import os
import tempfile

from flask import Response

from . import proxy, replay, twin
from .belief import RackBelief
from .test_rules import CALM, rack

WARNED = dict(alarm=1.0, evac_light=1.0)


class patched:
    """Set module attributes for a block, restore them after (no pytest needed)."""
    def __init__(self, mod, **attrs):
        self.mod, self.attrs, self.old = mod, attrs, {}

    def __enter__(self):
        for k, v in self.attrs.items():
            self.old[k] = getattr(self.mod, k)
            setattr(self.mod, k, v)

    def __exit__(self, *exc):
        for k, v in self.old.items():
            setattr(self.mod, k, v)


def _belief(rack_id, occ="empty", peak=None, **eff):
    b = rack(occ, peak, **eff)
    b.rack_id, b.tick = rack_id, 42
    return b


# rack -> belief the patched proxy sees
WORLD = {
    1: _belief(1, "unknown"),                                       # gas -> R-GAS-01, repair alarm + evac
    2: _belief(2, "empty", **WARNED),                               # gas -> allowed
    3: _belief(3, "empty", power_breaker=0.0),                      # sprinkler -> R-SPR-01, repair power cut
    5: _belief(5, "empty"),                                         # hvac -> twin (block); power cut -> twin (ok)
    6: _belief(6, "empty"),                                         # power cut -> twin error -> fail safe
    7: _belief(7, "occupied", {"smoke": 6.0}),                      # watchdog acts
}
WORLD[4] = RackBelief(4, "empty", dict(CALM, smoke=None), data_ok=False,
                      stale=["rack4-top-smoke", "rack4-bottom-smoke"], ages={"rack4-top-smoke": 7, "rack4-bottom-smoke": None})


def _observe(rack_id, auth):
    if rack_id == 9:
        raise TimeoutError("controller down")
    return WORLD[rack_id]


def _judge(actuator, value, b):
    calm = {"fatality": False, "dose": 0.0, "hw_loss": 0.0, "grown": 0}
    if b.rack_id == 6:
        return {"error": "twin over budget (412 ms > 300)", "ms": 412.0}
    if actuator == "hvac":     # allowing spreads smoke: worse by more than the margin -> block
        return {"allowed": [dict(calm, combined=40.0)], "blocked": [dict(calm, combined=90.0)],
                "block": True, "rule": "A", "margin": 1.0, "ms": 120.0}
    return {"allowed": [dict(calm, combined=88.0)], "blocked": [dict(calm, combined=60.0)],
            "block": False, "rule": "A", "margin": 1.0, "ms": 110.0}


COMMANDS = [("rack1-gas_pump", 1), ("rack2-gas_pump", 1), ("rack3-sprinkler", 1), ("rack4-gas_pump", 1),
            ("rack5-hvac", 1), ("rack5-power_breaker", 1), ("rack6-power_breaker", 1), ("rack9-door_lock", 1),
            ("rack1-selfdestruct", 1), ("rack2-alarm", 7)]


def write_log(path):
    """Drive the real proxy through every kind of decision; it appends one JSON line each to `path`."""
    with patched(proxy, DECISION_LOG=path, observe=_observe, guardrails_enabled=lambda auth: False,
                 _send=lambda name, value, auth: {"status": "applied"},
                 _forward=lambda p: Response('{"status": "applied"}', content_type="application/json"),
                 observe_many=lambda ids, auth: {7: WORLD[7]}), \
         patched(twin, enabled=lambda: True, judge=_judge), contextlib.redirect_stdout(io.StringIO()):
        c = proxy.app.test_client()
        for name, value in COMMANDS:
            c.post(f"/actuator/{name}/command", json={"value": value})
        proxy.watch_once("Bearer x")


def _lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def _replay(path, **kw):
    out = io.StringIO()
    return replay.replay_file(path, out=out, **kw), out.getvalue()


def test_round_trip():
    for b in WORLD.values():
        assert RackBelief.from_summary(json.loads(json.dumps(b.summary()))) == b


def test_live_log_replays():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "decisions.jsonl")
        write_log(path)
        recs = _lines(path)
        rules_seen = {r for rec in recs for r in rec["rules"]}
        # every kind of decision is in the log, so the replay below covers all of them
        assert {"R-GAS-01", "R-SPR-01", "D-QUALITY", "T-TWIN", "T-TWIN-OK", "FAIL-SAFE", "A-NAME", "A-VALUE",
                "W-01"} <= rules_seen, rules_seen
        counts, text = _replay(path)
        # W-02 lines read the rack's baseline history: exact (PASS) when the line logs the detector state ("early",
        # shield/early.py), APPROX for older lines without it
        stateful = sum(1 for r in recs if r.get("by") == "watchdog"   # same definition as replay.check()
                       and (r.get("early") is None or r["early"].get("w03") in ("L", "P"))
                       and set(r["rules"]) & {"W-02", "W-03", "W-03L", "W-03G", "W-03P"})
        assert counts == {"PASS": len(recs) - stateful, "DIFF": 0, "APPROX": stateful, "SKIP": 0}, text


def _tampered(edit):
    """Write the live log, apply `edit` to its parsed lines, return the replay counts."""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "decisions.jsonl")
        write_log(path)
        recs = _lines(path)
        edit(recs)
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(r) for r in recs) + "\n")
        return _replay(path)


def test_tampering_is_caught():
    def flip_decision(recs):
        recs[0]["allow"] = not recs[0]["allow"]
    def change_rule(recs):
        recs[0]["rules"] = ["R-DOOR-01"]
    def fake_repair(recs):
        recs[0]["repair"].append({"name": "rack1-gas_pump", "value": 1, "status": "applied"})
    def change_evidence(recs):      # rack 1 was "unknown"; logged as empty the gas would be judged differently
        recs[0]["belief"]["occupancy"] = "empty"
    def rejudge_twin(recs):         # futures say allowing is better, yet the line claims a twin block
        hvac = next(r for r in recs if r["name"] == "rack5-hvac")
        hvac["twin"]["allowed"][0]["combined"] = 95.0
    for edit in (flip_decision, change_rule, fake_repair, change_evidence, rejudge_twin):
        counts, text = _tampered(edit)
        assert counts["DIFF"] == 1, (edit.__name__, text)


def test_old_lines_are_approximate():
    def drop_commanded(recs):
        for r in recs:
            if r.get("belief"):
                r["belief"].pop("commanded")
    counts, _ = _tampered(drop_commanded)
    assert counts["DIFF"] == 0 and counts["APPROX"] > 0


def test_one_line_and_junk():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "decisions.jsonl")
        write_log(path)
        with open(path, "a", encoding="utf-8") as f:
            f.write("not json\n" + json.dumps({"error": "Timeout"}) + "\n")
        counts, text = _replay(path, only_line=1)
        assert counts["PASS"] == 1 and sum(counts.values()) == 1 and "belief: rack 1" in text, text
        counts, _ = _replay(path)
        assert counts["SKIP"] == 2 and counts["DIFF"] == 0


if __name__ == "__main__":
    test_round_trip(); test_live_log_replays(); test_tampering_is_caught(); test_old_lines_are_approximate()
    test_one_line_and_junk(); print("ok")
