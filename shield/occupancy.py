"""Occupancy as a two-state Bayes filter in log-odds (docs/improvements/px4-ekf-math.md §11). SHIELD_OCC=bayes.

p = P(rack occupied). Each history sample = one tick:
  predict   p <- p (1 - b) + (1 - p) a        drifts to p* = a / (a + b) without evidence (never toward "empty")
  update    l <- l + log LR(reading)           only good samples; stale / missing add nothing
  clamp     the update may lower l by at most OCC_CLAMP per tick, so one reading can never confirm empty
Confirmed empty: p < OCC_EPS for OCC_K consecutive ticks with good samples on both probes.

The proxy AND-s this with today's 10-sample rule: a rack is "empty" only if both agree.
"""
import math

from . import params as P
from .belief import EMPTY_BELOW, POSITIONS


def _logit(p):
    return math.log(p / (1 - p))


def _sig(l):
    return 1 / (1 + math.exp(-l))


class OccupancyFilter:
    def __init__(self):
        self.l = _logit(P.OCC_P0)
        self.seen = {pos: None for pos in POSITIONS}   # newest history "version" processed per probe
        self.empty_ticks = 0
        self.evidence = []

    @property
    def p(self) -> float:
        return _sig(self.l)

    def _new(self, pos, samples):
        last = self.seen[pos]
        out = [s for s in samples if last is None or (s.get("version") or 0) > last] if any("version" in s for s in samples) else samples[-1:]
        if out:
            self.seen[pos] = max((s.get("version") or 0) for s in out)
        return out

    def step(self, histories: dict) -> dict:
        """histories: position -> samples oldest first, as from /sensors/<name>/history."""
        new = {pos: self._new(pos, histories.get(pos) or []) for pos in POSITIONS}
        n = max((len(v) for v in new.values()), default=0)
        self.evidence = []
        for i in range(n):                              # align from the newest end: sample i of n
            p = self.p
            p = p * (1 - P.OCC_B) + (1 - p) * P.OCC_A
            l, d, good_both = _logit(min(max(p, 1e-9), 1 - 1e-9)), 0.0, True
            for pos in POSITIONS:
                s = new[pos][i - n + len(new[pos])] if i >= n - len(new[pos]) else None
                ok = s is not None and (s.get("quality") or {}).get("status") == "good" and s.get("value") is not None
                if not ok:
                    good_both = False
                    continue
                present = s["value"] >= EMPTY_BELOW
                d += math.log(P.OCC_LR_PRESENT if present else P.OCC_LR_ABSENT)
                if present:
                    self.evidence.append(f"{pos} proximity {s['value']:.2f}")
            self.l = l + max(d, -P.OCC_CLAMP)
            self.empty_ticks = self.empty_ticks + 1 if good_both and self.p < P.OCC_EPS else 0
        return self.summary()

    @property
    def confirmed_empty(self) -> bool:
        return self.empty_ticks >= P.OCC_K

    def summary(self) -> dict:
        return {"p": round(self.p, 4), "logodds": round(self.l, 3), "empty_ticks": self.empty_ticks,
                "confirmed_empty": self.confirmed_empty, "evidence": self.evidence[-3:]}


def combine(rule_occupancy: str, f: OccupancyFilter) -> str:
    """AND for "empty", never looser than today's rule: empty only if the rule AND the filter say so."""
    if rule_occupancy == "empty" and not f.confirmed_empty:
        return "unknown"
    return rule_occupancy
