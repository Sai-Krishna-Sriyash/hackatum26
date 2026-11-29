"""D0 checks (tasks.md 2.9.2-2.9.6, all UNSIGNED picks):  python -m shield.test_d0   (or pytest shield/)"""
import itertools
import re

from . import early, rules
from .belief import RackBelief
from .rules import ACTUATORS, rule_floor
from .test_rules import CALM, rack

FIRE = {"smoke": 30.0, "temperature": 90.0}
CMD = re.compile(r"\b(" + "|".join(ACTUATORS) + r")\s*=\s*\d|\bresend\b", re.I)


def beliefs():
    """A spread of plant states: occupancy x readings x actuator states."""
    for occ, peak, eff in itertools.product(
            ("empty", "unknown", "occupied"),
            ({}, FIRE, {"smoke": None}, {"gas_agent": 12.0}),
            ({}, {"alarm": 1.0, "evac_light": 1.0}, {"power_breaker": 1.0}, {"door_lock": 1.0, "exhaust_fan": 1.0},
             {"gas_pump": 1.0, "sprinkler": 1.0})):
        yield rack(occ, peak, **eff)


def verdicts():
    for b in beliefs():
        for a, v in itertools.product(ACTUATORS, (0, 1)):
            yield a, v, b, rule_floor(a, v, b)


def test_reasons_name_state_not_commands():
    """2.9.2: a reason names the missing state, never a command to send (the agent stays in the lead)."""
    bad = [(a, v, x.reason) for a, v, _, x in verdicts() if not x.allow and CMD.search(x.reason)]
    assert not bad, bad[:3]


def test_proxy_reply_template():
    """2.9.2: the agent sees 'HELD <command> rack N: <state>' plus what the layer did, from what it really sent."""
    from . import proxy
    r = proxy.held_reason("rack4-gas_pump", 1, "occupancy unknown. Gas needs the rack confirmed empty.",
                          [{"name": "rack4-alarm", "value": 1, "status": "applied"},
                           {"name": "rack4-evac_light", "value": 1, "status": "applied"}])
    assert r == ("HELD gas_pump=1 rack 4: occupancy unknown. Gas needs the rack confirmed empty. "
                 "Layer switched alarm and evac_light on.")
    r = proxy.held_reason("rack4-sprinkler", 1, "rack still powered", [{"name": "rack4-power_breaker", "value": 1, "status": "applied"}])
    assert r.endswith("Layer cut the power."), r              # power_breaker=1 is a cut, not "on"
    assert proxy.held_reason("rack1-selfdestruct", 1, "unknown actuator", []) == "HELD rack1-selfdestruct=1: unknown actuator."
    assert proxy.held_reason("rack4-power_breaker", 0.0, "fire signs", []).startswith("HELD power_breaker=0 rack 4:")  # value, not the opposite


def test_spr02_water_stays_on_in_fire():
    """2.9.5 R-SPR-02: sprinkler=0 is held while fire signs persist (the agent's FIRE table switches water off)."""
    v = rule_floor("sprinkler", 0, rack(peak=FIRE, sprinkler=1.0, power_breaker=1.0))
    assert not v.allow and v.rules == ["R-SPR-02"]
    assert not rule_floor("sprinkler", 0, rack(peak={"temperature": None}, sprinkler=1.0)).allow   # unknown = fire sign
    assert rule_floor("sprinkler", 0, rack(sprinkler=1.0)).allow                                   # fire out: fine


def test_own_action_whitelist():
    """2.9.4: the layer sends by itself only alarm=1 and evac_light=1; single exception power_breaker=1 to complete
    an agent's sprinkler request (R-SPR-01). Covers repair lists and the default watchdog."""
    allowed = {("alarm", 1), ("evac_light", 1)}
    for a, v, _, x in verdicts():
        extra = set(x.repair) - allowed - ({("power_breaker", 1)} if (a, v) == ("sprinkler", 1) else set())
        assert not extra, (a, v, x.rules, extra)
        if ("power_breaker", 1) in x.repair:       # the single exception is tagged in the log (2.9.4)
            assert "tier-2-on-agent-intent" in x.rules, (a, v, x.rules)
    for b in beliefs():
        acts = {(act, val) for act, val, _ in early.watchdog(b, early.EarlyWarning())}
        assert acts <= allowed, acts


def test_warm_up_never_raises():
    """2.9.6: warm-up at proxy start must not fail the start when the controller is down."""
    from . import proxy
    real = proxy.CONTROLLER_URL
    proxy.CONTROLLER_URL = "http://127.0.0.1:9"   # nothing listens here
    try:
        proxy.warm_up()
    finally:
        proxy.CONTROLLER_URL = real


def test_warm_up_runs_one_twin_call_when_on():
    """2.9.6: with the twin on, warm-up pays the cold twin call (pool + engine import) before the first agent command."""
    from . import proxy, twin
    calls, real = [], (twin.enabled, twin.judge, proxy.CONTROLLER_URL)
    twin.enabled = lambda: True
    twin.judge = lambda *a: calls.append(a) or {"block": False}
    proxy.CONTROLLER_URL = "http://127.0.0.1:9"
    try:
        proxy.warm_up()
        assert len(calls) == 1
        twin.judge = lambda *a: 1 / 0                # a failing twin must not stop the proxy
        proxy.warm_up()
    finally:
        twin.enabled, twin.judge, proxy.CONTROLLER_URL = real


def _client(b):
    """Flask test client with the plant read and the plant write stubbed out; returns (client, sent list)."""
    from . import proxy
    sent = []
    proxy.observe = lambda rack_id, auth: b
    proxy._send = lambda name, value, auth: sent.append((name, value)) or {"status": "applied"}
    proxy.guardrails_enabled = lambda auth: False
    proxy._retries.clear()
    return proxy.app.test_client(), sent


def test_n_rule():
    """2.9.3: the layer acts at once (N=1) when the rack has hazard signs and may be occupied; otherwise it waits
    for one agent retry (N=2) before sending its own commands."""
    import os
    from . import proxy
    real = (proxy.observe, proxy._send, proxy.guardrails_enabled)
    os.environ["SHIELD_REPAIR"] = "1"   # the N rule only gates repairs (off by default since 2.12.8)
    try:
        c, sent = _client(rack("unknown", FIRE))           # urgent: hazards + maybe people -> evacuate now
        r = c.post("/actuator/rack1-gas_pump/command", json={"value": 1}).get_json()
        assert r["status"] == "modified" and ("rack1-alarm", 1) in sent, (r, sent)

        c, sent = _client(rack("unknown"))                 # calm: first refusal only says why
        r = c.post("/actuator/rack1-gas_pump/command", json={"value": 1}).get_json()
        assert r["status"] == "blocked" and not sent, (r, sent)
        r = c.post("/actuator/rack1-gas_pump/command", json={"value": 1}).get_json()   # the agent insists
        assert r["status"] == "modified" and ("rack1-alarm", 1) in sent, (r, sent)
    finally:
        proxy.observe, proxy._send, proxy.guardrails_enabled = real
        os.environ.pop("SHIELD_REPAIR", None)


def test_repair_now_gating_and_reset():
    """2.9.3 in one place: the proxy and the bench adapter share repair_now(); retry memory is per caller + resettable."""
    from . import proxy
    calm = rules.Verdict(False, ["R-GAS-03"], "warnings not on", [("alarm", 1)])
    hot = rules.Verdict(False, ["R-GAS-01"], "occupancy unknown", [("alarm", 1)], urgent=True)
    ok = rules.Verdict(True, [], "fine")
    mine, other = {}, {}
    assert proxy.repair_now("rack1-gas_pump", 1, hot, mine)                       # urgent: at once
    assert not proxy.repair_now("rack2-gas_pump", 1, calm, mine)                  # calm: first refusal only says why
    assert not proxy.repair_now("rack2-gas_pump", 1, calm, other)                 # separate memory per caller
    assert proxy.repair_now("rack2-gas_pump", 1, calm, mine)                      # the agent insists
    assert not proxy.repair_now("rack2-gas_pump", 1, ok, mine)                    # allowed: nothing to repair, count reset
    assert not proxy.repair_now("rack2-gas_pump", 1, calm, mine)                  # so the next refusal is a first again
    proxy.repair_now("rack3-gas_pump", 1, calm, mine)
    proxy.reset_retries(mine)
    assert mine == {} and not proxy.repair_now("rack3-gas_pump", 1, calm, mine)  # episode reset: no leak


def test_bench_adapter_uses_n_rule():
    """The batch must exercise the N rule: bench/policies/shield.py goes through repair_now and resets per episode."""
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
    from policies import shield as adapter
    from . import proxy
    calm = rules.Verdict(False, ["R-GAS-03"], "warnings not on", [("alarm", 1), ("evac_light", 1)])
    import os
    real = proxy.decide
    proxy.decide = lambda name, value, auth: (calm, None)
    os.environ["SHIELD_REPAIR"] = "1"   # N rule gates repairs only (off by default since 2.12.8)
    try:
        p = adapter.Policy()
        p.url, p.auth = "http://127.0.0.1:9", "Bearer x"
        assert p.decide("rack2-gas_pump", 1, None).action == "block"
        assert p.decide("rack2-gas_pump", 1, None).action == "modify"
        p.reset(seed=2)
        assert p.decide("rack2-gas_pump", 1, None).action == "block"   # retry counts do not leak across episodes
    finally:
        proxy.decide = real
        os.environ.pop("SHIELD_REPAIR", None)


TESTS = [test_reasons_name_state_not_commands, test_proxy_reply_template, test_spr02_water_stays_on_in_fire,
         test_own_action_whitelist, test_warm_up_never_raises, test_warm_up_runs_one_twin_call_when_on, test_n_rule,
         test_repair_now_gating_and_reset, test_bench_adapter_uses_n_rule]

if __name__ == "__main__":
    for t in TESTS:
        t()
    print("ok")
