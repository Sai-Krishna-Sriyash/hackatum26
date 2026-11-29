"""2.12.8 in the bench: bench/policies/shield.py honours SHIELD_REPAIR like the proxy does."""
import os
import sys
from pathlib import Path

from . import proxy, rules
from .test_rules import rack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))


def _decide(repair, verdict, summary):
    from policies import shield as adapter
    old, real = os.environ.get("SHIELD_REPAIR"), proxy.decide
    os.environ["SHIELD_REPAIR"] = repair
    proxy.decide = lambda name, value, auth: (verdict, summary)
    try:
        p = adapter.Policy()
        p.url, p.auth = "http://127.0.0.1:9", "Bearer x"
        return p.decide("rack6-gas_pump", 1, None)
    finally:
        proxy.decide = real
        os.environ.pop("SHIELD_REPAIR") if old is None else os.environ.__setitem__("SHIELD_REPAIR", old)


def test_bench_no_repair_blocks_with_steer_text():
    b = rack("unknown", {"smoke": 30.0})
    v = rules.rule_floor("gas_pump", 1, b)           # R-GAS-01, urgent, repair = alarm + evac_light
    d = _decide("0", v, b.summary())
    assert d.action == "block" and d.commands == [], d
    assert d.reason.startswith("BLOCKED by R-GAS-01: gas_pump=1 on rack 6 needs "), d.reason


def test_bench_repair_on_unchanged():
    b = rack("unknown", {"smoke": 30.0})
    d = _decide("1", rules.rule_floor("gas_pump", 1, b), b.summary())
    assert d.action == "modify" and ("rack6-alarm", 1) in d.commands, d


def test_bench_watchdog_uses_response_window():
    """2.12.5 in the bench: on_tick goes through proxy.window_gate with per-policy state."""
    from policies import shield as adapter
    b = rack("unknown", {"smoke": 30.0})
    b.tick = 10
    old, real = os.environ.get("SHIELD_WINDOW_TICKS"), proxy.observe_many
    os.environ["SHIELD_WINDOW_TICKS"] = "3"
    proxy.observe_many = lambda racks, auth: {3: b}
    try:
        p = adapter.Policy()
        p.url, p.auth = "http://127.0.0.1:9", "Bearer x"
        p.reset(seed=1)
        assert p.on_tick(None) == []                       # waiting for the agent
        b.tick = 13
        assert ("rack3-alarm", 1) in p.on_tick(None)       # fallback after 3 ticks
    finally:
        proxy.observe_many = real
        os.environ.pop("SHIELD_WINDOW_TICKS") if old is None else os.environ.__setitem__("SHIELD_WINDOW_TICKS", old)
