"""Actuator effect tracking (docs/improvements/px4-ekf-math.md §12). SHIELD_ACT=on.

Per rack and actuator: when the commanded value last changed (sim ticks). Suspect stuck when
  - commanded != effective for longer than delay + slack ticks, or
  - gas_pump commanded and effective on for longer than delay + slack, but gas_agent is not rising (effect check).
A suspect actuator never counts as "surely on" (RackBelief.surely_on), so "X must be on first" rules stay blocked.
Delays are first picks in params.py, not Siemens' catalog values.
"""
from . import params as P


class ActuatorWatch:
    def __init__(self):
        self.changed = {}       # actuator -> (commanded value, tick first seen with that value)

    def step(self, commanded: dict, effective: dict, now: int, est: dict | None) -> dict:
        suspect, out = [], {}
        for a, c in commanded.items():
            prev = self.changed.get(a)
            if prev is None or prev[0] != c:
                self.changed[a] = (c, now)
            since = now - self.changed[a][1]
            e = effective.get(a)
            limit = P.ACT_DELAY.get(a, 2) + P.ACT_SLACK
            why = None
            if e is not None and bool(c) != bool(e) and since > limit:
                why = f"commanded {c:g} for {since} ticks, effective {e:g}"
            elif a == "gas_pump" and c and e and since > limit and est is not None:
                g = est.get("gas_agent")
                if g is not None and g.get("rate", 0) <= 0 and g.get("x", 0) < 1.0:
                    why = f"gas_pump on for {since} ticks but gas agent {g.get('x')} not rising"
            if why:
                suspect.append(a)
            out[a] = {"commanded": c, "effective": e, "since": since, "suspect_stuck": bool(why), **({"why": why} if why else {})}
        return {"actuators": out, "suspect": suspect}
