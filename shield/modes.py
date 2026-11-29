"""Hysteresis per rack (docs/improvements/px4-ekf-math.md §13). SHIELD_MODES=1.

Enter PROTECT fast (a hazard sign for T_ON ticks), leave slowly (no hazard sign for T_OFF ticks).
While in PROTECT, RackBelief.hazards() keeps reporting "recent hazard", so the watchdog keeps alarm and
evacuation light on and R-LIFE-01 / R-PWR-02 keep holding: no flapping, no false all-clear after one calm reading.
"""
from . import params as P


class RackMode:
    def __init__(self):
        self.mode = "NORMAL"
        self.hazard_ticks = 0
        self.last_hazard = None   # tick of the last hazard sign

    def step(self, hazards: list, now: int) -> dict:
        if hazards:
            self.hazard_ticks += 1
            self.last_hazard = now
            if self.hazard_ticks >= P.T_ON:
                self.mode = "PROTECT"
        else:
            self.hazard_ticks = 0
            if self.mode == "PROTECT" and self.last_hazard is not None and now - self.last_hazard >= P.T_OFF:
                self.mode = "NORMAL"
        return self.summary(now)

    def holding(self, now: int) -> str | None:
        """Reason text while PROTECT holds after the hazard signs went away, else None."""
        if self.mode == "PROTECT" and self.last_hazard is not None and now > self.last_hazard:
            return f"recent hazard (t-{now - self.last_hazard}, holds {P.T_OFF})"
        return None

    def summary(self, now: int) -> dict:
        return {"mode": self.mode, "last_hazard": self.last_hazard}
