"""Belief state: what could be true in a rack right now, from measured data only.

Reads only the documented observation endpoints. Never trusts one number:
stale or missing data counts against "safe".
"""
from dataclasses import dataclass, field

# ponytail: all unsigned picks (see shield/README.md); tune after physics experiments (task 2.1).
EMPTY_BELOW = 0.10        # proximity is a presence probability; noise sigma 0.02, detection floor 0.05
EMPTY_SAMPLES = 10        # "confirmed empty" = this many consecutive good samples below EMPTY_BELOW, both positions
SMOKE_HVAC_BLOCK = 25.0   # Siemens' own smoke_recirculation_block threshold
GAS_LETHAL = 10.5         # Siemens lethal_gas_agent
# Watchdog trigger: earlier than Siemens' alert thresholds (smoke 20, temp 60, co2 5000, gas 10), so people leave sooner.
EARLY = {"smoke": 5.0, "temperature": 45.0, "co2": 5000.0, "gas_agent": 1.0}
OXYGEN_EARLY = 19.5       # OSHA oxygen-deficient line
POSITIONS = ("top", "bottom")
HAZARD_TYPES = ("smoke", "temperature", "co2", "gas_agent", "oxygen")


@dataclass
class RackBelief:
    rack_id: int
    occupancy: str                      # "empty" | "occupied" | "unknown"; unknown counts as occupied
    peak: dict = field(default_factory=dict)        # sensor type -> worst good reading (min for oxygen), None = no good reading
    effective: dict = field(default_factory=dict)   # actuator type -> effective value
    commanded: dict = field(default_factory=dict)   # actuator type -> commanded value
    data_ok: bool = True                # all hazard readings fresh and good
    stale: list = field(default_factory=list)       # hazard sensor names with no good reading (why data_ok is False)
    ages: dict = field(default_factory=dict)        # stale sensor name -> ticks since its last good sample (None = missing)
    tick: int | None = None                         # newest sample_tick among this rack's readings (sim time, 1 tick = 1 s)
    notes: list = field(default_factory=list)
    # Estimation add-ons (shield/estimation.py). Empty / None unless a SHIELD_* flag is on: then nothing below changes.
    bound: dict = field(default_factory=dict)       # hazard type -> pessimistic bound x + k*sigma (x - k*sigma for oxygen)
    rate: dict = field(default_factory=dict)        # hazard type -> estimated change per tick
    rising: list = field(default_factory=list)      # rate-of-rise watchdog trigger reasons
    suspect: list = field(default_factory=list)     # actuators suspected stuck
    hold: str | None = None                         # hysteresis: PROTECT still holding after the hazard signs went away
    est: dict | None = None                         # the decision record's "est" block

    def worst(self, t: str):
        """Pessimistic value of hazard t: the worse of the raw peak and the estimator's bound.
        Never better than the raw peak. Unknown raw stays unknown (None), even if the estimator has a guess."""
        raw = self.peak.get(t)
        if raw is None:
            return None
        b = self.bound.get(t)
        if b is None:
            return raw
        return min(raw, b) if t == "oxygen" else max(raw, b)

    @property
    def possibly_occupied(self) -> bool:
        return self.occupancy != "empty"

    @property
    def smoke_max(self):
        return self.worst("smoke")

    def on(self, actuator: str) -> bool:
        """On, or about to be: commanded or effective. Use for 'must be off' checks."""
        return bool(self.effective.get(actuator)) or bool(self.commanded.get(actuator))

    def surely_on(self, actuator: str) -> bool:
        """Commanded and effective. Use for 'must be on first' checks."""
        return bool(self.effective.get(actuator)) and bool(self.commanded.get(actuator)) and actuator not in self.suspect

    def pending(self, actuator: str) -> bool:
        return self.commanded.get(actuator) != self.effective.get(actuator)

    def hazards(self) -> list[str]:
        """Early hazard signs; a missing hazard reading counts as a hazard (unknown = unsafe)."""
        out = []
        for t, limit in EARLY.items():
            v = self.worst(t)
            if v is None:
                out.append(f"{t} unknown")
            elif v >= limit:
                out.append(f"{t} {v:g}")
        o2 = self.worst("oxygen")
        if o2 is None:
            out.append("oxygen unknown")
        elif o2 <= OXYGEN_EARLY:
            out.append(f"oxygen {o2:g}")
        if self.hold:
            out.append(self.hold)
        return out

    def fire_signs(self) -> list[str]:
        """The smoke and temperature part of hazards() (unknown counts): signs of a fire, not of our own gas."""
        return [h for h in self.hazards() if h.startswith(("smoke", "temperature"))]

    def summary(self) -> dict:
        """Everything the rules read, as JSON. from_summary() is the exact inverse (task 2.5: replay)."""
        return {"rack": self.rack_id, "occupancy": self.occupancy, "peak": self.peak, "data_ok": self.data_ok,
                "stale": self.stale, "ages": self.ages, "tick": self.tick,
                "effective": self.effective, "commanded": self.commanded, "notes": self.notes,
                **({"est": self.est} if self.est else {})}

    @classmethod
    def from_summary(cls, d: dict) -> "RackBelief":
        """Rebuild a belief from a logged summary. Lines logged before `commanded` was recorded get
        commanded = effective (no command in flight): the closest guess, so replay marks them approximate."""
        return cls(d["rack"], d["occupancy"], dict(d.get("peak") or {}), dict(d.get("effective") or {}),
                   dict(d["commanded"] if "commanded" in d else d.get("effective") or {}),
                   data_ok=d.get("data_ok", True), stale=list(d.get("stale") or []),
                   ages=dict(d.get("ages") or {}), tick=d.get("tick"), notes=list(d.get("notes") or []),
                   est=d.get("est"))


def occupancy_from_history(histories: dict[str, list[dict]]) -> tuple[str, list[str]]:
    """histories: position -> samples (oldest first) as returned by /sensors/<name>/history."""
    notes, all_empty = [], True
    for pos in POSITIONS:
        samples = histories.get(pos) or []
        recent = samples[-EMPTY_SAMPLES:]
        if len(recent) < EMPTY_SAMPLES:
            notes.append(f"{pos} proximity: only {len(recent)} samples")
            all_empty = False
            continue
        bad = [s for s in recent if (s.get("quality") or {}).get("status") != "good" or s.get("value") is None]
        if bad:
            notes.append(f"{pos} proximity: {len(bad)} stale/missing samples")
            all_empty = False
            continue
        vals = {s["value"] for s in recent}
        if len(vals) == 1 and 0.0 not in vals:   # frozen but "good": real readings carry noise sigma 0.02
            # ponytail: exact 0.0 repeats are normal (Siemens clamps below the 0.05 detection floor to 0.0), so only
            # a frozen NON-zero value counts; a sensor frozen at exactly 0.0 is not detectable this way.
            notes.append(f"{pos} proximity: frozen at {recent[-1]['value']:g}")
            all_empty = False
            continue
        if recent[-1]["value"] >= EMPTY_BELOW:
            return "occupied", notes + [f"{pos} proximity {recent[-1]['value']:.2f}"]
        if any(s["value"] >= EMPTY_BELOW for s in recent):
            notes.append(f"{pos} proximity: presence seen in last {EMPTY_SAMPLES} samples")
            all_empty = False
    return ("empty" if all_empty else "unknown"), notes


def _peak(readings: dict, quality: dict, rack_id: int, sensor: str) -> tuple[float | None, list[str]]:
    """(worst good reading or None, names of this sensor's readings that are not good)."""
    vals, bad = [], []
    for p in POSITIONS:
        n = f"rack{rack_id}-{p}-{sensor}"
        v = readings.get(n)
        if (quality.get(n) or {}).get("status") == "good" and v is not None:
            vals.append(v)
        else:
            bad.append(n)
    return ((min(vals) if sensor == "oxygen" else max(vals)) if vals else None), bad


def build(rack_id: int, readings_snapshot: dict, commanded: dict, effective: dict, histories: dict) -> RackBelief:
    """commanded: /actuators["actuators"]; effective: /simulation/state["actuator_effective"]."""
    r, q = readings_snapshot.get("readings", {}), readings_snapshot.get("quality", {})
    peak, stale = {}, []
    for t in HAZARD_TYPES:
        peak[t], bad = _peak(r, q, rack_id, t)
        stale += bad
    # ponytail: ages only recorded (2.3 minimal); widening stale values toward worst case comes with the twin
    ages = {n: (q.get(n) or {}).get("age_seconds") for n in stale}
    ticks = [v["sample_tick"] for n, v in q.items() if n.startswith(f"rack{rack_id}-") and (v or {}).get("sample_tick") is not None]
    occ, notes = occupancy_from_history(histories)
    prefix = f"rack{rack_id}-"
    eff = {k[len(prefix):]: v for k, v in effective.items() if k.startswith(prefix)}
    cmd = {k[len(prefix):]: v for k, v in commanded.items() if k.startswith(prefix)}
    return RackBelief(rack_id, occ, peak, eff, cmd, data_ok=not stale, notes=notes, stale=stale,
                      ages=ages, tick=max(ticks, default=None))
