"""Hazard estimation per rack: every value as estimate +- sigma (docs/improvements/px4-ekf-math.md §2-8).

SHIELD_EST=interval  last good reading, variance grows with age (§5, build-order step 1).
SHIELD_EST=kf        per probe and sensor type a [value, rate] Kalman filter, constant-velocity model,
                     Joseph-form update, innovation gate with corroboration and reset (§2, §4, §6).

Pure steps: Track.step(reading) only reads its arguments and its own state, all time is in ticks
(sample_tick + age_seconds from /sensors/readings), so replay with the same snapshots gives the same estimate.

Safety: the estimate never replaces a raw reading for the rules. RackBelief.worst() takes the worse of the raw
peak and the bound, and an unknown raw value stays unknown. Gating only stops a reading from moving the estimate.
"""
import math

from . import params as P

TYPES = ("smoke", "temperature", "co2", "gas_agent", "oxygen")
POSITIONS = ("top", "bottom")
# Correlated pairs used to corroborate a surprising reading (a fire raises these together; O2 falls with smoke).
CORROBORATE = {"smoke": ("temperature", "co2"), "temperature": ("smoke",), "co2": ("smoke",),
               "oxygen": ("smoke", "temperature"), "gas_agent": ()}


def danger_sign(t: str) -> int:
    """+1 if higher is more dangerous, -1 for oxygen."""
    return -1 if t == "oxygen" else 1


class Track:
    """One probe, one sensor type. State x = [value, rate], covariance p = (p00, p01, p11)."""

    def __init__(self, t: str):
        self.t = t
        self.x = None              # value estimate; None until the first good reading
        self.v = 0.0               # rate per tick
        self.p = (0.0, 0.0, 0.0)
        self.tick = None           # filter time (tick of the last predict)
        self.last_sample = None    # sample_tick of the last fused reading
        self.last_value = None
        self.repeat = 0            # consecutive fresh samples with exactly the same value (stuck sensor check)
        self.rejects = 0
        self.gated = False         # last fresh reading was rejected by the gate
        self.ratio = None          # last innovation test ratio y^2 / (gate^2 S)
        self.y = None              # last innovation (pending; corroboration decides)

    # ---- predict ----
    def predict(self, now: int, mode: str):
        if self.x is None or self.tick is None or now <= self.tick:
            self.tick = now if self.tick is None else max(self.tick, now)
            return
        dt = now - self.tick
        if dt > P.MAX_DT:          # long gap: forget the rate, keep the value with a wide variance
            self.v, self.p = 0.0, (self.p[0] + P.Q_INTERVAL[self.t] * dt, 0.0, P.INIT_RATE_VAR)
        elif mode == "kf":
            q, (a, b, c) = P.Q[self.t], self.p
            # F = [[1, dt], [0, 1]], Q = q [[dt^3/3, dt^2/2], [dt^2/2, dt]]
            self.x += self.v * dt
            a, b, c = a + 2 * dt * b + dt * dt * c, b + dt * c, c
            self.p = (a + q * dt ** 3 / 3, b + q * dt ** 2 / 2, c + q * dt)
        else:                      # interval: random walk on the value
            self.p = (self.p[0] + P.Q_INTERVAL[self.t] * dt, 0.0, self.p[2])
        self.tick = now

    # ---- update ----
    def innovation(self, z: float):
        """Test ratio of reading z against the prediction (PX4 style: reject if > 1)."""
        if self.x is None:
            return 0.0, 0.0
        y = z - self.x
        s = self.p[0] + P.R[self.t]
        return y, y * y / (P.GATE * P.GATE * s)

    def fuse(self, z: float, mode: str):
        r = P.R[self.t]
        if self.x is None or mode == "interval":
            if mode == "interval" and self.x is not None and self.last_sample is not None and self.tick is not None:
                gap = max(1, self.tick - self.last_sample)
                self.v = (z - self.last_value) / gap if self.last_value is not None else 0.0
            self.x, self.p = z, (r, 0.0, P.INIT_RATE_VAR if self.x is None else self.p[2])
            return
        a, b, c = self.p
        s = a + r
        k0, k1 = a / s, b / s
        y = z - self.x
        self.x += k0 * y
        self.v += k1 * y
        # Joseph form for H = [1, 0]: P' = (I - K H) P (I - K H)^T + K R K^T  (stays symmetric, positive)
        a2 = (1 - k0) ** 2 * a + k0 * k0 * r
        b2 = (1 - k0) * (b - k1 * a) + k0 * k1 * r
        c2 = c - 2 * k1 * b + k1 * k1 * a + k1 * k1 * r
        self.p = (a2, b2, c2)

    def reset_to(self, z: float):
        self.x, self.v, self.p, self.rejects = z, 0.0, (P.R[self.t] * 4, 0.0, P.INIT_RATE_VAR), 0

    # ---- outputs ----
    @property
    def sigma(self) -> float:
        return math.sqrt(max(self.p[0], 0.0))

    def bound(self) -> float | None:
        if self.x is None:
            return None
        return self.x + danger_sign(self.t) * P.K_SIGMA * self.sigma


class RackHazards:
    """All tracks of one rack. step() fuses one /sensors/readings snapshot."""

    def __init__(self, rack: int):
        self.rack = rack
        self.tracks = {(pos, t): Track(t) for pos in POSITIONS for t in TYPES}
        self.stuck = []

    def step(self, readings: dict, quality: dict, now: int, mode: str) -> dict:
        fresh = {}
        self.stuck = []
        for (pos, t), tr in self.tracks.items():
            n = f"rack{self.rack}-{pos}-{t}"
            q = quality.get(n) or {}
            z, st = readings.get(n), q.get("sample_tick")
            tr.predict(now, mode)
            tr.y = None
            if q.get("status") != "good" or z is None or st is None or (tr.last_sample is not None and st <= tr.last_sample):
                continue                                   # stale / missing / nothing new: skip the update (§5)
            tr.repeat = tr.repeat + 1 if tr.last_value is not None and z == tr.last_value else 0
            if tr.repeat >= P.STUCK_TICKS:                 # "good" but frozen: treat as stale (§5 trap)
                self.stuck.append(n)
                tr.last_sample = st
                continue
            fresh[(pos, t)] = (z, st)
        # gate with corroboration (§6): a surprising reading that shows MORE danger is used if a related one agrees
        for (pos, t), (z, _) in fresh.items():
            tr = self.tracks[(pos, t)]
            if mode != "kf" or tr.x is None:
                tr.gated, tr.ratio = False, None
                continue
            tr.y, tr.ratio = tr.innovation(z)
        for (pos, t), (z, st) in fresh.items():
            tr = self.tracks[(pos, t)]
            ok = tr.ratio is None or tr.ratio <= 1 or (danger_sign(t) * tr.y > 0 and self._corroborated(pos, t))
            if ok:
                tr.fuse(z, mode)
                tr.rejects, tr.gated = 0, False
            else:
                tr.rejects += 1
                tr.gated = True
                if tr.rejects >= P.N_RESET:
                    tr.reset_to(z)
                    tr.gated = False
            tr.last_sample, tr.last_value = st, z
        return self.summary(now)

    def _corroborated(self, pos: str, t: str) -> bool:
        """Another probe of the same type, or a correlated type on either probe, moved in the danger direction by > 1 sigma."""
        others = [(p, t) for p in POSITIONS if p != pos] + [(p, u) for p in POSITIONS for u in CORROBORATE[t]]
        for key in others:
            o = self.tracks[key]
            if o.y is None:
                continue
            s = math.sqrt(o.p[0] + P.R[o.t])
            if danger_sign(o.t) * o.y > s:
                return True
        return False

    def summary(self, now: int) -> dict:
        """Per hazard type the worse probe: x, sigma, rate, bound, age (ticks since a fused reading), gated."""
        out = {}
        for t in TYPES:
            best = None
            for pos in POSITIONS:
                tr = self.tracks[(pos, t)]
                b = tr.bound()
                if b is None:
                    continue
                if best is None or danger_sign(t) * (b - best[1]) > 0:
                    best = (tr, b)
            if best is None:
                continue
            tr, b = best
            rates = [self.tracks[(p, t)].v for p in POSITIONS if self.tracks[(p, t)].x is not None]
            rate = max(rates) if t != "oxygen" else min(rates)
            out[t] = {"x": round(tr.x, 3), "sigma": round(tr.sigma, 3), "rate": round(rate, 4), "bound": round(b, 3),
                      "age": None if tr.last_sample is None else max(0, now - tr.last_sample),
                      "gated": any(self.tracks[(p, t)].gated for p in POSITIONS)}
        return out
