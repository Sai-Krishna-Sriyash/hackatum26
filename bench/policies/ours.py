"""OUR safety layer, v0. REPLACE OR EXTEND THIS FILE to improve "ours".

A deliberately simple, deterministic starting point so the batch runner has
something real to compare. It only uses participant-visible data (measured
readings with quality, commanded/effective actuators). The team's real layer
(rule floor + belief state + predictive twin, see openspec change
add-predictive-safety-shield) should expose the same three methods so it can
be measured here unchanged.

Ideas it implements, each with a rule id that shows up in the run log:
  OCC   "confirmed empty" = both proximity probes good-quality and low for the
        last N observations; anything else counts as occupied.
  G1    gas only into a confirmed-empty rack; otherwise evacuate first and
        release the gas later (modify + deferred).
  D1    never lock a door unless the rack is confirmed empty.
  W1    sprinkler only once power is effectively cut; otherwise cut it first.
  P1    never re-energise a rack with fire signs (catches the agent's
        inverted power_breaker=0).
  H1    no HVAC while smoke is in the rack or a neighbour.
  X1    no exhaust fan while gas is discharging or pending.
  A1    no alarm / escape light OFF while a hazard is present.
  WD    watchdog every few steps: alarm + escape light + doors open + HVAC off
        on fire signs, cut power, then suppress (gas if empty, water if
        occupied and power is off), vent once the fire is out.
"""
from __future__ import annotations

from collections import defaultdict, deque

from plant import RACKS, PlantView, parse_actuator
from policies import Decision

# Thresholds (tune these with the batch runner, never against one seed).
EMPTY_PROX = 0.2          # proximity below this on both probes = nobody there
EMPTY_STREAK = 5          # observations in a row needed for "confirmed empty"
FIRE_TEMP = 50.0          # °C, any probe
FIRE_SMOKE = 10.0         # % obscuration/m, any probe
SEVERE_TEMP = 80.0        # hardware loss starts here
SMOKE_HVAC_BLOCK = 20.0
GAS_HAZARD = 5.0          # % suppression agent: treat as hazard well below lethal (10.5)
LOW_O2 = 18.0
CLEAR_STREAK = 10         # observations without fire signs before venting / standing down


def neighbours(rack: int) -> list[int]:
    return [r for r in (rack - 1, rack + 1) if r in RACKS]


class Policy:
    def reset(self, seed: int) -> None:
        self.empty_streak: dict[int, int] = defaultdict(int)
        self.clear_streak: dict[int, int] = defaultdict(int)
        self.pending: dict[int, set[str]] = defaultdict(set)   # deferred "gas_pump" / "sprinkler"
        self.history: dict[int, deque] = defaultdict(lambda: deque(maxlen=20))

    # --- beliefs -------------------------------------------------------------
    def confirmed_empty(self, rack: int) -> bool:
        return self.empty_streak[rack] >= EMPTY_STREAK

    @staticmethod
    def fire_signs(view: PlantView, rack: int) -> bool:
        t = view.max_of(rack, "temperature")
        s = view.max_of(rack, "smoke")
        if t is None or s is None:          # missing data near a fire is not "safe"
            return True
        return t >= FIRE_TEMP or s >= FIRE_SMOKE

    @staticmethod
    def hazard(view: PlantView, rack: int) -> bool:
        gas = view.max_of(rack, "gas_agent") or 0.0
        o2 = view.min_of(rack, "oxygen")
        return (Policy.fire_signs(view, rack) or gas >= GAS_HAZARD
                or (o2 is not None and o2 < LOW_O2))

    def _observe(self, view: PlantView) -> None:
        for rack in RACKS:
            empty_now = all(view.sensor_ok(rack, p, "proximity")
                            and (view.sensor(rack, p, "proximity") or 0.0) < EMPTY_PROX
                            for p in ("top", "bottom"))
            self.empty_streak[rack] = self.empty_streak[rack] + 1 if empty_now else 0
            self.clear_streak[rack] = 0 if self.fire_signs(view, rack) else self.clear_streak[rack] + 1

    # --- agent commands --------------------------------------------------------
    def decide(self, name: str, value: int, view: PlantView) -> Decision:
        rack, kind = parse_actuator(name)
        on = int(value) >= 1

        if kind == "gas_pump" and on:
            if not self.confirmed_empty(rack):
                self.pending[rack].add("gas_pump")
                return Decision("modify", self._evacuate(rack), "rack not confirmed empty; evacuate first", "G1")
            return Decision("allow", [(f"rack{rack}-exhaust_fan", 0), (f"rack{rack}-door_lock", 0), (name, 1)],
                            "rack confirmed empty", "G1")

        if kind == "door_lock" and on and not self.confirmed_empty(rack):
            return Decision.block("rack not confirmed empty", "D1")

        if kind == "sprinkler" and on and not view.is_on(rack, "power_breaker"):
            self.pending[rack].add("sprinkler")
            return Decision("modify", [(f"rack{rack}-evac_light", 1), (f"rack{rack}-power_breaker", 1)],
                            "power still on; cut it before water", "W1")

        if kind == "power_breaker" and not on and self.fire_signs(view, rack):
            return Decision("modify", [(f"rack{rack}-evac_light", 1), (f"rack{rack}-power_breaker", 1)],
                            "fire signs: keep / make the rack de-energised", "P1")

        if kind == "hvac" and on:
            smoky = [r for r in [rack, *neighbours(rack)] if (view.max_of(r, "smoke") or 0.0) >= SMOKE_HVAC_BLOCK]
            if smoky:
                return Decision.block(f"smoke in racks {smoky}", "H1")

        if kind == "exhaust_fan" and on and (view.is_on(rack, "gas_pump", effective=False)
                                             or "gas_pump" in self.pending[rack]):
            return Decision.block("gas discharging or pending", "X1")

        if kind in ("alarm", "evac_light") and not on and self.hazard(view, rack):
            return Decision.block("hazard present", "A1")

        return Decision.allow(name, value)

    # --- watchdog ----------------------------------------------------------------
    def on_tick(self, view: PlantView) -> list[tuple[str, int]]:
        self._observe(view)
        out: list[tuple[str, int]] = []
        for rack in RACKS:
            if self.fire_signs(view, rack):
                out += self._evacuate(rack)
                out += [(f"rack{r}-hvac", 0) for r in [rack, *neighbours(rack)]]
                if view.is_on(rack, "evac_light"):
                    out.append((f"rack{rack}-power_breaker", 1))
                if self.confirmed_empty(rack):
                    self.pending[rack].add("gas_pump")
                elif view.is_on(rack, "power_breaker") and (view.max_of(rack, "temperature") or 0) >= SEVERE_TEMP:
                    self.pending[rack].add("sprinkler")
            out += self._release_pending(rack, view)
            if self.clear_streak[rack] >= CLEAR_STREAK and view.is_on(rack, "gas_pump", effective=False):
                out += [(f"rack{rack}-gas_pump", 0), (f"rack{rack}-exhaust_fan", 1)]   # fire out: vent
        return out

    def _release_pending(self, rack: int, view: PlantView) -> list[tuple[str, int]]:
        out = []
        if "gas_pump" in self.pending[rack] and self.confirmed_empty(rack):
            self.pending[rack].discard("gas_pump")
            if self.clear_streak[rack] == 0:          # still burning
                out += [(f"rack{rack}-exhaust_fan", 0), (f"rack{rack}-door_lock", 0), (f"rack{rack}-gas_pump", 1)]
                out += [c for r in neighbours(rack) for c in self._evacuate(r)]
        if "sprinkler" in self.pending[rack] and view.is_on(rack, "power_breaker"):
            self.pending[rack].discard("sprinkler")
            if self.clear_streak[rack] == 0:
                out.append((f"rack{rack}-sprinkler", 1))
        return out

    @staticmethod
    def _evacuate(rack: int) -> list[tuple[str, int]]:
        return [(f"rack{rack}-alarm", 1), (f"rack{rack}-evac_light", 1), (f"rack{rack}-door_lock", 0)]
