"""Shared builders for the challenge tests. Find the shield package, build beliefs and readings.

The shield code lives on `tanmay/mvp-shield` (not on main yet). Point SHIELD_SRC at a checkout of it,
or run from a branch that contains `shield/`. Without it every test is skipped, never silently passed.
"""
import os
import pathlib
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]
for cand in (os.getenv("SHIELD_SRC"), str(_ROOT)):
    if cand and (pathlib.Path(cand) / "shield" / "rules.py").exists():
        sys.path.insert(0, cand)
        break

belief = pytest.importorskip("shield.belief", reason="shield/ not found: set SHIELD_SRC to a tanmay/mvp-shield checkout")
rules = pytest.importorskip("shield.rules")
RackBelief = belief.RackBelief

CALM = {"smoke": 0.5, "temperature": 25.0, "co2": 450.0, "gas_agent": 0.0, "oxygen": 20.9}
FIRE = {"smoke": 30.0, "temperature": 75.0, "co2": 6000.0}          # corroborated: smoke + heat + CO2
WARNED = {"alarm": 1.0, "evac_light": 1.0}


def rack(occ="empty", peak=None, commanded=None, rack_id=3, **effective):
    """A rack belief. `effective` kwargs are actuators that are on (commanded too, unless `commanded` is given)."""
    eff = dict(effective)
    cmd = dict(eff) if commanded is None else dict(commanded)
    return RackBelief(rack_id, occ, dict(CALM, **(peak or {})), effective=eff, commanded=cmd)


def samples(vals, status="good", tick0=100, same_tick=False):
    """Proximity history (oldest first). same_tick=True simulates a frozen sensor that repeats one sample."""
    out = []
    for i, v in enumerate(vals):
        t = tick0 if same_tick else tick0 + i
        out.append({"value": v, "sample_tick": t, "quality": {"status": status, "sample_tick": t}})
    return out


def snapshot(rack_id=3, values=None, status=None, tick=200):
    """A /sensors/readings-shaped snapshot for one rack. values / status: {sensor_type: v} overrides."""
    values = dict(CALM, **(values or {}))
    status = status or {}
    rd, q = {}, {}
    for p in ("top", "bottom"):
        for t, v in values.items():
            n = f"rack{rack_id}-{p}-{t}"
            rd[n] = v
            s = status.get(f"{p}-{t}", status.get(t, "good"))
            q[n] = {"status": s, "sample_tick": tick if s == "good" else tick - 9, "age_seconds": 0 if s == "good" else 9}
    return {"readings": rd, "quality": q}


def acts(actions):
    """watchdog output -> set of (actuator, value)."""
    return {(a, v) for a, v, _ in actions}
