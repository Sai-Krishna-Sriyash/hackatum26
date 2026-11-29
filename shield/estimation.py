"""The one seam (docs/improvements/INTEGRATION.md §1-2): keeps per-rack state across observations and adds the
estimation add-ons to the RackBelief that belief.build() returned. The proxy calls enrich() right after build().

With every flag off, enrich() returns at once and the belief is untouched (byte-for-byte today's behaviour).
State is kept across calls, so every observation (agent command or watchdog pass) advances the filters by the
ticks that passed in the simulation, never by wall time.
"""
import threading

from . import params as P
from .actuators import ActuatorWatch
from .estimator import RackHazards
from .modes import RackMode
from .occupancy import OccupancyFilter, combine


def sim_now(quality: dict) -> int | None:
    """Current sensor tick from the snapshot: sample_tick + age_seconds (= the plant tick when the reading was taken)."""
    ticks = [q["sample_tick"] + (q.get("age_seconds") or 0) for q in quality.values()
             if q and q.get("sample_tick") is not None]
    return max(ticks, default=None)


class Estimation:
    def __init__(self):
        self.lock = threading.Lock()
        self.hz, self.occ, self.act, self.mode = {}, {}, {}, {}

    def reset(self):
        with self.lock:
            self.hz, self.occ, self.act, self.mode = {}, {}, {}, {}

    def enrich(self, beliefs: dict, readings_snapshot: dict, histories: dict | None = None) -> dict:
        """beliefs: rack -> RackBelief (changed in place). histories: rack -> {position: samples}."""
        f = P.flags()
        if not P.any_on():
            return beliefs
        r, q = readings_snapshot.get("readings", {}), readings_snapshot.get("quality", {})
        now = sim_now(q)
        if now is None:
            return beliefs
        with self.lock:
            for rid, b in beliefs.items():
                est = {"snapshot_tick": now, "flags": {k: v for k, v in f.items() if v not in ("off", False, "fixed")}}
                hz = None
                if f["est"] != "off":
                    hz = self.hz.setdefault(rid, RackHazards(rid)).step(r, q, now, f["est"])
                    est["mode"] = f["est"]
                    est["hazards"] = hz
                    stuck = self.hz[rid].stuck
                    b.bound = {t: v["bound"] for t, v in hz.items()}
                    b.rate = {t: v["rate"] for t, v in hz.items()}
                    if stuck:
                        est["stuck_sensors"] = stuck
                        b.notes = b.notes + [f"frozen reading: {', '.join(stuck)}"]
                if f["wd_rate"] and hz:
                    b.rising = [f"{t} rising {v['rate']:+g}/tick" for t, v in hz.items()
                                if v["rate"] * (-1 if t == "oxygen" else 1) > P.RISE[t]]
                if f["occ"] == "bayes" and histories is not None:
                    flt = self.occ.setdefault(rid, OccupancyFilter())
                    est["occupancy"] = flt.step(histories.get(rid) or {})
                    before = b.occupancy
                    b.occupancy = combine(before, flt)
                    if b.occupancy != before:
                        b.notes = b.notes + [f"occupancy filter p={flt.p:.3f}, not confirmed empty"]
                if f["act"] == "on":
                    a = self.act.setdefault(rid, ActuatorWatch()).step(b.commanded, b.effective, now, hz)
                    est["actuators"] = a["actuators"]
                    b.suspect = a["suspect"]
                    if a["suspect"]:
                        b.notes = b.notes + [f"suspect stuck: {', '.join(a['suspect'])}"]
                if f["modes"]:
                    m = self.mode.setdefault(rid, RackMode())
                    b.hold = None
                    est["modes"] = m.step(b.hazards() + b.rising, now)
                    b.hold = m.holding(now)
                b.est = est
        return beliefs


STATE = Estimation()   # one per proxy process
