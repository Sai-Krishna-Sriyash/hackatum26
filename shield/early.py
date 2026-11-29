"""Early fire warning for the watchdog (task 2.7): rise over the rack's own baseline, from measured data only.

Why: the person in the egress experiment lives or dies in the first ticks after ignition (shield/exp_egress.py:
alarms at ignition -> 2/5 deaths, at tick 10 -> 5/5). W-01 waits for fixed levels (smoke 5, temp 45, CO2 5000)
that a smouldering fire reaches late. Every rack has its own normal level (inlet temperature, people breathing),
so a rise over that rack's baseline shows a fire earlier than any fixed level, with few false alarms.

What it sees: belief.peak (worst good reading of top/bottom), never the true state or fire_states.
Measured with bench/exp_watchdog.py (deaths per variant, false alarms without fire); see docs/BUILD_FACTS.md.
Values are unsigned picks from the trace in runs/watchdog/trace.json (noise: smoke spikes up to ~1.0,
CO2 +-30 ppm, one person adds ~60 ppm CO2).
"""
from __future__ import annotations

import os as _os
from collections import deque

WINDOW = 200            # samples kept per sensor for the baseline
LOW_PCT = 0.10          # baseline = 10th percentile of the window: a rising fire cannot drag it up
MIN_SAMPLES = 5         # before this, only the fixed levels below apply
RISE = {"co2": 150.0}  # rise over baseline that means fire (> 2 people's breath). Temperature dropped: a rack warming
                       # up after a reset gave a +9 C false alarm (falsealarm seed 5), and smoke/CO2 show a fire first
SMOKE_NOW = 2.0         # one smoke reading this high is a fire sign (noise spikes stay below ~1.0)
SMOKE_TWICE = 1.2       # or two readings in a row above this
ABSOLUTE = {"co2": 1500.0, "temperature": 45.0, "smoke": 5.0}   # fixed fallback levels (no baseline yet)
TYPES = ("co2", "temperature", "smoke")


class EarlyWarning:
    """Per-rack memory of recent readings. One instance per rack; feed it every watchdog pass."""

    def __init__(self):
        self.hist = {t: deque(maxlen=WINDOW) for t in TYPES}
        self.last_smoke = None
        self.current: list[str] = []   # fire signs of the latest update()
        self.rise: dict = {}           # latest rise over baseline per type (co2, smoke) for the source check
        self.since_fire = None         # passes since the last fire evidence (None = never)

    def baseline(self, t: str) -> float | None:
        h = self.hist[t]
        if len(h) < MIN_SAMPLES:
            return None
        s = sorted(h)
        return s[int(LOW_PCT * (len(s) - 1))]

    def update(self, peak: dict) -> list[str]:
        """Feed ONE new reading (call once per watchdog pass); returns and keeps its fire signs in .current."""
        self.current = self._signs(peak)
        if self.current:
            self.since_fire = 0
        elif self.since_fire is not None:
            self.since_fire += 1
        return self.current

    def state(self) -> dict:
        """What the next update() will compare against. Logged with each watchdog action so replay can redo W-02."""
        return {"baseline": {t: self.baseline(t) for t in TYPES}, "last_smoke": self.last_smoke}

    def active(self, passes: int = 12) -> bool:
        """Fire evidence seen within the last `passes` watchdog passes (W-03 is fighting this rack)."""
        return self.since_fire is not None and self.since_fire <= passes

    def _signs(self, peak: dict) -> list[str]:
        """Fire signs in this reading, then remember it. peak: sensor type -> value or None."""
        out = signs(peak, self.state())
        for t in ("co2", "smoke"):     # rise over this rack's baseline, for the source-rack check (W-03L)
            v, base = peak.get(t), self.baseline(t)
            self.rise[t] = (v - base) if (v is not None and base is not None) else (v if v is not None else None)
        sm = peak.get("smoke")
        for t in TYPES:
            if peak.get(t) is not None:
                self.hist[t].append(peak[t])
        self.last_smoke = sm
        return out


def signs(peak: dict, state: dict) -> list[str]:
    """Pure: fire signs of one reading against a detector state (baseline per type, last smoke reading)."""
    out, base_of, last_smoke = [], state.get("baseline") or {}, state.get("last_smoke")
    for t in ("co2",):
        v, base = peak.get(t), base_of.get(t)
        if v is None:
            continue
        if base is not None and v - base >= RISE[t]:
            out.append(f"{t} +{v - base:.0f} over baseline {base:.0f}")
        elif v >= ABSOLUTE[t]:
            out.append(f"{t} {v:g}")
    sm = peak.get("smoke")
    if sm is not None:
        if sm >= SMOKE_NOW or sm >= ABSOLUTE["smoke"]:
            out.append(f"smoke {sm:g}")
        elif sm >= SMOKE_TWICE and last_smoke is not None and last_smoke >= SMOKE_TWICE:
            out.append(f"smoke {last_smoke:g},{sm:g}")
    return out


class Replayed:
    """A detector stand-in for replay: its fire signs come from a logged state, not from memory."""

    def __init__(self, peak: dict, state: dict):
        self.current = signs(peak, state)

    def update(self, peak: dict) -> list[str]:
        return self.current


def fire_evidence(det: EarlyWarning) -> list[str]:
    """Positive fire signs of the latest update() (W-02), never 'unknown'. Use this, not hazards(), before
    anything costly (power cut, water)."""
    return det.current


def watchdog(b, det: EarlyWarning) -> list[tuple[str, int, str]]:
    """W-01 (hazards(): fixed early levels, unknown = hazard) OR W-02 (rise over baseline). Alarm + evac light only.
    Feeds the detector: call exactly once per pass and rack."""
    from .rules import EVAC_AIDS
    why = [f"W-01 {h}" for h in b.hazards()] + [f"W-02 {s}" for s in det.update(b.peak)]
    if not why:
        return []
    return [(a, 1, "; ".join(why)) for a in EVAC_AIDS if not b.on(a)]


def playbook_w03(b, det: EarlyWarning) -> list[tuple[str, int, str]]:
    """W-03 (PROPOSED, off unless SHIELD_W03=1): on positive fire evidence slow the fire while people leave.
    Alarm + evac light, HVAC off, cut power once escape lighting is on (R-PWR-01), water mist once power is
    effectively off (R-SPR-01: mist is human-safe, destroys only energised equipment). Never gas, never doors.
    Call AFTER watchdog() in the same pass (it reads det.current, it does not feed the detector).
    Evidence: bench/exp_watchdog.py, docs/BUILD_FACTS.md (deaths 12/15 -> 3/15 on held-out seeds, 0 false triggers)."""
    if not det.current:
        return []
    # Measured trade-off (docs/BUILD_FACTS.md): saves lives when a person is caught by a growing fire
    # (egress held-out 12/15 -> 3/15 deaths), but in the batch it cost hardware (asset 75 -> 42, no life saved
    # there): the agent's FIRE table switches the sprinkler off again and water damages more than gas.
    # Limiting it to possibly-occupied racks made the batch worse (asset 29). Open: block agent sprinkler=0
    # while W-03 runs, prefer gas once the rack is confirmed empty. Hence off by default.
    why = "W-03 " + "; ".join(det.current)
    out = [(a, 1, why) for a in ("alarm", "evac_light") if not b.on(a)]
    if b.on("hvac"):
        out.append(("hvac", 0, why))
    # Same pass, on purpose (measured: waiting one pass for the light and one for the power cost 3/15 lives in the
    # egress test, 0/15 with this). The plant keeps the order: evac_light and power_breaker act within 1 tick,
    # the sprinkler only after a 2-tick delay (docs/physics.md 1), so water never reaches a powered rack.
    if not b.on("power_breaker"):
        out.append(("power_breaker", 1, why))
    if not b.on("sprinkler"):
        out.append(("sprinkler", 1, why))
    return out


# Agent commands that undo W-03 while it is fighting a fire (the agent's FIRE table switches the sprinkler off,
# and its inverted power_breaker=0 powers the rack back on). Measured: without this hold W-03 cost hardware.
W03_UNDO = {("sprinkler", 0), ("power_breaker", 0), ("hvac", 1), ("exhaust_fan", 1)}


def w03_hold(actuator: str, value: int, det: EarlyWarning) -> str | None:
    """Reason to refuse an agent command that would undo W-03 in this rack, or None."""
    if det is not None and det.active() and (actuator, int(value)) in W03_UNDO:
        return f"W-03-HOLD {actuator}={value} refused: watchdog is fighting a fire here ({'; '.join(det.current) or 'recent evidence'})"
    return None


def playbook_w03_gas(b, det: EarlyWarning, gas_allowed) -> list[tuple[str, int, str]]:
    """W-03 variant: water while people may be inside; once the rack is CONFIRMED empty and the rule floor allows
    gas (gas_allowed(b) -> bool, e.g. lambda b: rules.rule_floor('gas_pump', 1, b).allow), switch to gas (far less
    hardware loss, docs/physics.md) and stop the water. Call after watchdog() in the same pass."""
    if not det.active():
        return []
    why = "W-03G " + ("; ".join(det.current) or "recent fire evidence")
    if b.occupancy == "empty":
        out = []
        if gas_allowed(b) and not b.on("gas_pump"):
            out.append(("gas_pump", 1, why))
        if b.on("sprinkler") and (b.on("gas_pump") or out):
            out.append(("sprinkler", 0, why))
        return out
    return playbook_w03(b, det) if det.current else []


SOURCE_MARGIN = {"co2": 100.0, "smoke": 1.0}   # how much more than either neighbour the source rack must show


def neighbours(rack_id: int, racks=range(1, 11)) -> list[int]:
    return [r for r in (rack_id - 1, rack_id + 1) if r in racks]


def is_source(rack_id: int, dets: dict) -> bool:
    """Is this rack where the fire is, not just downwind of it? CO2 and smoke drift from a burning rack into its
    neighbours (measured: one fire gave W-02 evidence in 8-10 racks within ~300 ticks), so costly actions
    (power cut, water, gas) need this rack's rise to beat both neighbours' by SOURCE_MARGIN."""
    me = dets.get(rack_id)
    if me is None:
        return False
    for t, margin in SOURCE_MARGIN.items():
        mine = me.rise.get(t)
        if mine is None:
            continue
        others = [dets[n].rise.get(t) for n in neighbours(rack_id) if n in dets]
        others = [o for o in others if o is not None]
        if all(mine >= o + margin for o in others):
            return True
    return False


LIFE_MODE = _os.getenv("W03L_MODE", "L")    # "L" (default, measured 0/45 deaths): water every possibly-occupied rack with evidence;
                                            # "L3": only source or danger here (1/45 died, seed 35, but batch asset 40 -> 56)
DANGER = {"smoke": 5.0, "co2": 600.0}        # own level that is dangerous whoever caused it (deadly seeds: smoke 6-8 before flashover;
                                             # smoke drifted into neighbours reached 5 only ~16 ticks in, bench/exp_drift.py)


def danger_here(det, peak) -> bool:
    sm = peak.get("smoke")
    return (sm is not None and sm >= DANGER["smoke"]) or ((det.rise.get("co2") or 0) >= DANGER["co2"])
WATER_OFF_WHEN_EMPTY = _os.getenv("W03L_WATER_OFF", "1") == "1"   # L2: measured against L (=0)
SMOKE_WITH_CO2 = 0.8   # in an occupied rack a CO2 rise alone may just be people breathing; a fire also makes smoke


def life_evidence(det: EarlyWarning, peak: dict) -> bool:
    """Fire evidence strong enough to water a rack where people may be: a smoke sign, or a CO2 sign with some smoke.
    (People raise CO2, about +60 ppm each, but make no smoke.)"""
    if any(s.startswith("smoke") for s in det.current):
        return True
    sm = peak.get("smoke")
    return any(s.startswith("co2") for s in det.current) and sm is not None and sm >= SMOKE_WITH_CO2


def playbook_life_first(rack_id: int, b, det: EarlyWarning, dets: dict, gas_allowed) -> list[tuple[str, int, str]]:
    """W-03L (people first, Siemens weighs safety 0.8 and any death zeroes it):
      - rack possibly occupied + life evidence -> power cut + water NOW, no source check. Smoke drifting in from
        next door also endangers the people here; water mist is human-safe; hardware is the cheaper loss.
      - rack confirmed empty + it is the source of the fire -> gas (far less hardware loss than water), water off.
      - confirmed empty and not the source -> nothing costly (gas on drifted smoke could kill people arriving later).
    Measured with bench/exp_watchdog.py (variant L) and the batch (shield_w03l)."""
    if b.possibly_occupied:
        if not (det.current and life_evidence(det, b.peak)):
            return []
        if LIFE_MODE == "L3" and not (is_source(rack_id, dets) or danger_here(det, b.peak)):
            return []          # drifted smoke, not dangerous here yet: alarms only (W-01/W-02 already on)
        return playbook_w03(b, det)
    if is_source(rack_id, dets):
        return playbook_w03_gas(b, det, gas_allowed)
    if WATER_OFF_WHEN_EMPTY and b.on("sprinkler"):
        # people are out and this is not the fire's source (drifted smoke): stop the water, it only costs hardware
        return [("sprinkler", 0, "W-03L water off: rack confirmed empty, not the fire's source")]
    return []


# ---- W-03P: positive-evidence brake (design: the second session, 29 Nov; opt-in SHIELD_W03=P) --------------------
# The twin cannot tell a fire HERE from smoke drifting in (a forced early fire predicts a death in any occupied rack),
# so the trigger is evidence, not prediction: brake iff the rack is POSITIVELY occupied (proximity, not unknown) AND
# this rack has smoke evidence (W-02 smoke, not CO2 alone: people breathe) AND it does not already read instant-fatal
# (T >= 110 or smoke >= 80: nothing saves that person, water only costs asset). Two steps: power cut + alarms now,
# sprinkler on the first pass the cut is effective (R-SPR-01 order), no re-ask, no throttle.
INSTANT_T, INSTANT_SMOKE = 110.0, 80.0   # Siemens collapse_temperature / poisoning_smoke


def playbook_positive(rack_id: int, b, det: EarlyWarning, braking: set) -> list[tuple[str, int, str]]:
    t, sm = b.peak.get("temperature"), b.peak.get("smoke")
    instant = (t is not None and t >= INSTANT_T) or (sm is not None and sm >= INSTANT_SMOKE)
    # life_evidence = a W-02 smoke sign, or a CO2 sign with smoke >= 0.8 (W-03L's trigger, 0/45 egress deaths).
    # Smoke >= 2.0 alone came one pass too late in seed 35 (smoke 1.9 at the first pass, death 6 ticks after ignition).
    smoky = life_evidence(det, b.peak)
    if rack_id not in braking:
        if not (b.occupancy == "occupied" and smoky and not instant):
            return []
        braking.add(rack_id)
    why = "W-03P brake: rack occupied + smoke evidence (" + "; ".join(det.current or ["brake running"]) + ")"
    out = [(x, 1, why) for x in ("alarm", "evac_light") if not b.on(x)]
    if b.on("hvac"):
        out.append(("hvac", 0, why))
    # Same pass, on purpose: the plant keeps the order itself (breaker acts within 1 tick, sprinkler delay 2), so water
    # never reaches a powered rack; waiting one pass for the cut to show effective lost egress seed 6 (death 7 ticks in).
    if not b.on("power_breaker"):
        out.append(("power_breaker", 1, why))
    if not b.on("sprinkler"):
        out.append(("sprinkler", 1, why))
    return out
