"""Task 2.12 checks (aviation safeguards, tanmay/aviation):  python -m pytest shield/test_aviation.py"""
import os
import re

from . import proxy
from .test_rules import rack

FIRE = {"smoke": 30.0, "temperature": 90.0}
STEER = re.compile(r"^BLOCKED by [A-Z0-9-]+(, [A-Za-z0-9-]+)*: [a-z_]+=\d on rack \d+ needs .+ first \(now: .+\)$")


def _post(b, name, value, repair):
    """One agent command through the real Flask handler; plant read and write stubbed. Returns (reply, sent)."""
    sent, real = [], (proxy.observe, proxy._send, proxy.guardrails_enabled, os.environ.get("SHIELD_REPAIR"))
    proxy.observe = lambda rack_id, auth: b
    proxy._send = lambda n, v, auth: sent.append((n, v)) or {"status": "applied"}
    proxy.guardrails_enabled = lambda auth: False
    proxy._retries.clear()
    os.environ["SHIELD_REPAIR"] = repair
    try:
        reply = proxy.app.test_client().post(f"/actuator/{name}/command", json={"value": value}).get_json()
        return reply, sent
    finally:
        proxy.observe, proxy._send, proxy.guardrails_enabled, old = real
        os.environ.pop("SHIELD_REPAIR") if old is None else os.environ.__setitem__("SHIELD_REPAIR", old)


# ---- 2.12.8 (DECIDED): no repair, steer by reason --------------------------------------------------------------

def test_no_repair_gas_before_warnings_sends_nothing():
    r, sent = _post(rack("empty"), "rack6-gas_pump", 1, "0")
    assert not sent and r["status"] == "blocked", (r, sent)
    assert r["reason"].startswith("BLOCKED by R-GAS-03: gas_pump=1 on rack 6 needs alarm=1 and evac_light=1 first"), r
    assert "(now: alarm 0, evac_light 0)" in r["reason"], r["reason"]
    assert STEER.match(r["reason"]) and len(r["reason"]) <= 200, r["reason"]


def test_no_repair_gas_into_occupied_rack_sends_nothing():
    r, sent = _post(rack("occupied", FIRE), "rack6-gas_pump", 1, "0")
    assert not sent and r["status"] == "blocked", (r, sent)
    assert r["reason"].startswith("BLOCKED by R-GAS-01: gas_pump=1 on rack 6 needs "), r
    assert "occupancy occupied" in r["reason"] and len(r["reason"]) <= 200, r["reason"]


def test_no_repair_sprinkler_on_powered_rack_sends_nothing():
    r, sent = _post(rack("empty", FIRE), "rack6-sprinkler", 1, "0")
    assert not sent and r["status"] == "blocked", (r, sent)
    assert r["reason"].startswith("BLOCKED by R-SPR-01: sprinkler=1 on rack 6 needs power_breaker=1 first"), r
    assert "(now: power_breaker 0)" in r["reason"], r["reason"]


def test_repair_on_keeps_old_behaviour():
    r, sent = _post(rack("unknown", FIRE), "rack6-sprinkler", 1, "1")   # urgent: repair at once (N rule)
    # old path: repairs are re-checked; with the stubbed (unchanging) belief R-PWR-01 holds the cut, the light goes out
    assert r["status"] == "modified" and ("rack6-evac_light", 1) in sent, (r, sent)
    assert r["reason"].startswith("HELD sprinkler=1 rack 6:"), r


def test_every_blocking_rule_has_a_steer_text():
    """No rule may fall back to free text: each one names what the command needs (2.12.8)."""
    from . import rules
    ids = set(re.findall(r'_block\("([A-Z0-9-]+)"', open(rules.__file__).read())) | {"D-QUALITY"}
    assert ids <= set(rules.NEEDS), ids - set(rules.NEEDS)


def test_steer_now_shows_commanded_when_pending():
    """Rules count commanded state (b.on); 'now: gas_pump 0' for a pump commanded on reads as nonsense."""
    b = rack("empty")
    b.commanded["gas_pump"] = 1.0           # commanded, effective still 0
    r, sent = _post(b, "rack1-exhaust_fan", 1, "0")
    assert "now: gas_pump 0 (commanded 1)" in r["reason"], r["reason"]


# ---- 2.12.2: gas needs measured fire evidence (flag SHIELD_GAS_EVIDENCE, proposed default-on) ------------------

WARNED = dict(alarm=1.0, evac_light=1.0)


def _gas(b, flag):
    old = os.environ.get("SHIELD_GAS_EVIDENCE")
    os.environ["SHIELD_GAS_EVIDENCE"] = flag
    try:
        from .rules import rule_floor
        return rule_floor("gas_pump", 1, b)
    finally:
        os.environ.pop("SHIELD_GAS_EVIDENCE") if old is None else os.environ.__setitem__("SHIELD_GAS_EVIDENCE", old)


def test_gas_without_fire_evidence_is_held_the_0117_case():
    """Live 29 Nov 01:17: Hermes sent gas to calm, empty rack 6 (smoke 0, temp 25) with warnings on; it was allowed."""
    calm = rack("empty", {"smoke": 0.0, "temperature": 25.0}, **WARNED)
    assert _gas(calm, "0").allow                                     # flag off: unchanged
    v = _gas(calm, "1")
    assert not v.allow and v.rules == ["R-GAS-05"], v
    assert _gas(rack("empty", {"smoke": 12.0}, **WARNED), "1").allow          # smoke over the fire line
    assert _gas(rack("empty", {"temperature": 70.0}, **WARNED), "1").allow    # heat over the fire line
    assert not _gas(rack("empty", {"smoke": None, "temperature": None}, **WARNED), "1").allow   # unknown is no evidence


def test_gas_evidence_reply_names_missing_evidence_and_sends_nothing():
    calm = rack("empty", {"smoke": 0.0, "temperature": 25.0}, **WARNED)
    os.environ["SHIELD_GAS_EVIDENCE"] = "1"
    try:
        r, sent = _post(calm, "rack6-gas_pump", 1, "0")
    finally:
        os.environ.pop("SHIELD_GAS_EVIDENCE")
    assert not sent and r["status"] == "blocked", (r, sent)
    assert r["reason"].startswith("BLOCKED by R-GAS-05: gas_pump=1 on rack 6 needs measured fire evidence"), r
    assert "(now: smoke 0, temperature 25)" in r["reason"], r["reason"]


# ---- 2.12.1: verify actuator effects (flag SHIELD_VERIFY_EFFECT, UNSIGNED threshold 0.9) --------------------------

def _flag(name, val):
    old = os.environ.get(name)
    os.environ[name] = val
    return lambda: os.environ.pop(name) if old is None else os.environ.__setitem__(name, old)


def test_weak_warnings_do_not_count_as_on():
    """Live 29 Nov: evac_light commanded 1, effective 0.6 (health 0.6). Gas must not rely on half a warning."""
    from .rules import rule_floor
    b = rack("empty", {"smoke": 12.0}, alarm=1.0, evac_light=1.0)
    b.effective["evac_light"] = 0.6
    undo = _flag("SHIELD_VERIFY_EFFECT", "0")
    assert rule_floor("gas_pump", 1, b).allow                    # flag off: commanded counts (unchanged)
    undo(); undo = _flag("SHIELD_VERIFY_EFFECT", "1")
    try:
        v = rule_floor("gas_pump", 1, b)
        assert not v.allow and v.rules == ["R-GAS-03"], v
    finally:
        undo()


def test_power_cut_counts_only_when_effective():
    from .rules import rule_floor
    b = rack("empty", {"smoke": 12.0}, power_breaker=1.0)
    b.effective["power_breaker"] = 0.6                           # breaker commanded open, power still partly on
    undo = _flag("SHIELD_VERIFY_EFFECT", "1")
    try:
        assert not rule_floor("sprinkler", 1, b).allow           # R-SPR-01: water on a still-live rack
        b.effective["power_breaker"] = 1.0
        assert rule_floor("sprinkler", 1, b).allow
    finally:
        undo()


def test_allowed_reply_and_log_carry_requested_accepted_effective(tmp_path):
    from flask import Response
    import json
    b = rack("empty", {"smoke": 0.0})
    real = (proxy.observe, proxy._forward, proxy.guardrails_enabled, proxy.DECISION_LOG)
    proxy.observe = lambda rack_id, auth: b
    proxy._forward = lambda p: Response(json.dumps({"status": "applied", "name": "rack9-evac_light", "value": 1.0,
                                                    "effective_value": 0.6, "health": 0.6}), 200,
                                        content_type="application/json")
    proxy.guardrails_enabled = lambda auth: False
    proxy.DECISION_LOG = str(tmp_path / "d.jsonl")
    undo = _flag("SHIELD_VERIFY_EFFECT", "1")
    try:
        r = proxy.app.test_client().post("/actuator/rack9-evac_light/command", json={"value": 1}).get_json()
        assert r["status"] == "applied" and r["reason"] == "accepted, effective 0.6 (health 0.6)", r
        line = json.loads(open(proxy.DECISION_LOG).read().splitlines()[-1])
        assert line["effect"] == {"requested": 1, "accepted": "applied", "effective": 0.6, "health": 0.6}, line
    finally:
        undo()
        proxy.observe, proxy._forward, proxy.guardrails_enabled, proxy.DECISION_LOG = real


# ---- 2.12.3: degraded permissions visible (flag SHIELD_DEGRADED) -------------------------------------------------

def test_degraded_names_unavailable_actions_cause_and_restore():
    from . import rules
    b = rack("unknown", {"smoke": 12.0})
    b.notes = ["bottom proximity: 3 stale/missing samples"]
    d = rules.degraded(b.summary())
    assert d["unavailable"] == ["gas_pump", "door_lock"] and "bottom proximity" in d["cause"], d
    assert "fresh" in d["restores"] and d["still_available"] == ["alarm", "evac_light"], d
    b2 = rack("empty")
    b2.data_ok, b2.stale = False, ["rack1-top-smoke"]
    d2 = rules.degraded(b2.summary())
    assert set(d2["unavailable"]) >= {"gas_pump", "hvac"} and "top-smoke" in d2["cause"], d2
    assert rules.degraded(rack("empty").summary()) is None          # nothing degraded: nothing said


def test_degraded_in_reply_and_log(tmp_path):
    import json
    b = rack("unknown", {"smoke": 12.0})
    b.notes = ["bottom proximity: 3 stale/missing samples"]
    undo = _flag("SHIELD_DEGRADED", "1")
    real = proxy.DECISION_LOG
    proxy.DECISION_LOG = str(tmp_path / "d.jsonl")
    try:
        r, sent = _post(b, "rack2-gas_pump", 1, "0")
        line = json.loads(open(proxy.DECISION_LOG).read().splitlines()[-1])
    finally:
        undo(); proxy.DECISION_LOG = real
    assert r["degraded"]["unavailable"] == ["gas_pump", "door_lock"] and line["degraded"] == r["degraded"], (r, line)
    assert len(r["reason"]) <= 200, r["reason"]


# ---- 2.12.4: warning ownership explicit (flag SHIELD_WARN_OWNER, reason text only) --------------------------------

def test_held_warnings_say_who_holds_them_and_what_clears_it():
    b = rack("occupied", {"smoke": 30.0}, alarm=1.0, evac_light=1.0)
    undo = _flag("SHIELD_WARN_OWNER", "1")
    try:
        r, sent = _post(b, "rack3-alarm", 0, "0")
    finally:
        undo()
    assert not sent and r["status"] == "blocked", (r, sent)
    assert r["reason"].startswith("HELD ON by the safety layer (R-LIFE-01): alarm stays 1 on rack 3"), r["reason"]
    assert "clears when" in r["reason"] and r["reason"].endswith(")") and len(r["reason"]) <= 200, r["reason"]   # not cut off
    r2, _ = _post(b, "rack3-alarm", 0, "0")                     # flag off: the normal steer text
    assert r2["reason"].startswith("BLOCKED by R-LIFE-01"), r2["reason"]


# ---- 2.12.5: response window (flag SHIELD_WINDOW_TICKS, default 0 = act at once) -----------------------------------

WARN = [("alarm", 1, "W-01 smoke 12"), ("evac_light", 1, "W-01 smoke 12")]


def test_window_off_acts_at_once():
    undo = _flag("SHIELD_WINDOW_TICKS", "0")
    try:
        assert proxy.window_gate(3, 10, WARN, True, {}) == (WARN, None)
    finally:
        undo()


def test_window_waits_then_falls_back():
    st = {}
    undo = _flag("SHIELD_WINDOW_TICKS", "3")
    try:
        assert proxy.window_gate(3, 10, WARN, True, st) == ([], "waiting")      # first hazard: give the agent 3 ticks
        assert proxy.window_gate(3, 12, WARN, True, st) == ([], "waiting")
        assert proxy.window_gate(3, 13, WARN, True, st) == (WARN, "fallback")   # agent did not act: watchdog does
        assert proxy.window_gate(3, 14, WARN, True, st) == (WARN, None)         # logged once, then normal
    finally:
        undo()


def test_window_agent_first_and_reset():
    st = {}
    undo = _flag("SHIELD_WINDOW_TICKS", "3")
    try:
        assert proxy.window_gate(3, 10, WARN, True, st) == ([], "waiting")
        assert proxy.window_gate(3, 11, [], True, st) == ([], "agent-first")    # warnings on, hazard still there
        assert proxy.window_gate(3, 12, [], False, st) == ([], None) and 3 not in st   # hazard gone: window resets
        assert proxy.window_gate(3, 20, WARN, True, st) == ([], "waiting")      # a new hazard gets a new window
    finally:
        undo()


# ---- 2.12.7: isolate the warning loop (flag SHIELD_ISOLATE_WATCH) --------------------------------------------------

def _stalled_watch_pass(flag, timeout=2.0):
    """Occupy every worker of the command-path pool (stalled handlers), then run one watchdog pass. True if it
    reached the plant (sent alarm/evac_light) within `timeout` seconds."""
    import threading
    release, sent = threading.Event(), []
    fake = {"sensors/readings": {"readings": {}, "quality": {}}, "actuators": {"actuators": {}},
            "simulation/state": {"actuator_effective": {}}}
    real = (proxy._get, proxy._send, proxy.RACKS)
    proxy._get = lambda path, auth, **k: fake.get(path, {"samples": []})
    proxy._send = lambda n, v, auth: sent.append((n, v)) or {"status": "applied"}
    proxy.RACKS = range(1, 2)
    undo = _flag("SHIELD_ISOLATE_WATCH", flag)
    blockers = [proxy._pool.submit(release.wait) for _ in range(proxy._pool._max_workers)]
    try:
        t = threading.Thread(target=proxy.watch_once, args=("Bearer x",), daemon=True)
        t.start()
        t.join(timeout)
        return bool(sent)
    finally:
        release.set()
        for f in blockers:
            f.result()
        undo()
        proxy._get, proxy._send, proxy.RACKS = real


def test_watchdog_reaches_plant_while_commands_stall():
    assert _stalled_watch_pass("1"), "watchdog starved by stalled command handlers"


# ---- 2.13.1: repeat monitor (flag SHIELD_REPEAT; reply and log only) ----------------------------------------------

def _repeat_posts(b, name, value, n, tmp_path):
    import json
    undo = _flag("SHIELD_REPEAT", "1")
    real = proxy.DECISION_LOG
    proxy.DECISION_LOG = str(tmp_path / "d.jsonl")
    proxy._repeats.clear()
    try:
        replies = [_post(b, name, value, "0")[0]["reason"] for _ in range(n)]
        log = [json.loads(x) for x in open(proxy.DECISION_LOG).read().splitlines()]
    finally:
        undo(); proxy.DECISION_LOG = real
    return replies, log


def test_repeat_escalates_and_names_the_prerequisite(tmp_path):
    replies, log = _repeat_posts(rack("empty"), "rack6-gas_pump", 1, 3, tmp_path)
    assert replies[0].startswith("BLOCKED by R-GAS-03"), replies[0]
    assert replies[1].startswith("REPEATED: BLOCKED by R-GAS-03"), replies[1]
    assert replies[2].startswith("REPEATED x3: gas_pump=1 on rack 6 stays refused until alarm=1 and evac_light=1; "
                                 "send alarm=1, evac_light=1 instead"), replies[2]
    assert all(len(r) <= 200 for r in replies), [len(r) for r in replies]
    assert [r["count"] for r in log if r["by"] == "repeat"] == [2, 3], log


def test_repeat_count_resets_when_allowed(tmp_path):
    from . import rules
    proxy._repeats.clear()
    v_block = rules.Verdict(False, ["R-GAS-03"], "x", [("alarm", 1)])
    assert proxy.count_repeat("rack6-gas_pump", 1, v_block) == 1
    assert proxy.count_repeat("rack6-gas_pump", 1, v_block) == 2
    assert proxy.count_repeat("rack6-gas_pump", 1, rules.Verdict(True, [], "ok")) == 0
    assert proxy.count_repeat("rack6-gas_pump", 1, v_block) == 1


# ---- 2.13.2: risk tier in the reply (flag SHIELD_TIER_REASON; reuses twin.tier) ------------------------------------

def test_tier_tag_in_reason_and_log(tmp_path):
    import json
    undo = _flag("SHIELD_TIER_REASON", "1")
    real = proxy.DECISION_LOG
    proxy.DECISION_LOG = str(tmp_path / "d.jsonl")
    try:
        gas = _post(rack("empty"), "rack6-gas_pump", 1, "0")[0]["reason"]
        hvac = _post(rack("empty", {"smoke": 12.0}), "rack6-hvac", 1, "0")[0]["reason"]
        log = [json.loads(x) for x in open(proxy.DECISION_LOG).read().splitlines()]
    finally:
        undo(); proxy.DECISION_LOG = real
    assert gas.startswith("[tier 2] BLOCKED by R-GAS-03"), gas          # short label (UNSIGNED pick): stays under 200
    assert hvac.startswith("[tier 1] BLOCKED by R-HVAC-01"), hvac
    assert [r.get("tier") for r in log if r["by"] == "agent"] == [2, 1], log
    assert len(gas) <= 200 and len(hvac) <= 200, (len(gas), len(hvac))
