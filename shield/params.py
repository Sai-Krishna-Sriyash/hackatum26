"""Every tunable number of the estimation add-ons in one place (docs/improvements/INTEGRATION.md §3).

Each value carries where it came from and whether anyone has checked it:
  status "unsigned" = a first pick, not yet measured; "rule" = fixed by a safety rule, not tuned.
Flags pick which add-ons run. All flags at their defaults = the spike's behaviour, unchanged.
"""
import os


def _env(name, default):
    return os.getenv(name, default)


# ---- flags (all off by default) ----
def flags() -> dict:
    """Read on each call so tests and experiments can switch pieces per run."""
    return {
        "est": _env("SHIELD_EST", "off"),             # off | interval | kf
        "occ": _env("SHIELD_OCC", "off"),             # off | bayes
        "act": _env("SHIELD_ACT", "off"),             # off | on
        "wd_rate": _env("SHIELD_WD_RATE", "0") == "1",
        "modes": _env("SHIELD_MODES", "0") == "1",
        "twin_start": _env("TWIN_START", "fixed"),    # fixed | belief
    }


def any_on() -> bool:
    f = flags()
    return f["est"] != "off" or f["occ"] != "off" or f["act"] != "off" or f["wd_rate"] or f["modes"]


# ---- estimator (PX4 §2-8) ----
# R: measurement noise variance per sensor type = sigma_noise^2 + resolution^2 / 12.
# sigma_noise and resolution are first picks in sensor units, NOT read from Siemens' catalog (unsigned).
NOISE = {  # type: (sigma_noise, resolution)
    "smoke": (0.5, 0.1), "temperature": (0.5, 0.1), "co2": (25.0, 1.0), "gas_agent": (0.1, 0.01), "oxygen": (0.1, 0.01),
}
R = {t: s * s + d * d / 12.0 for t, (s, d) in NOISE.items()}
# q: how fast a rate may change per tick (white-noise acceleration). Pick from the worst fire phase (unsigned).
Q = {"smoke": 4.0, "temperature": 9.0, "co2": 4.0e4, "gas_agent": 1.0, "oxygen": 0.05}
# interval mode: variance added per tick of age without a fresh reading (random walk, PX4 §5).
Q_INTERVAL = {"smoke": 4.0, "temperature": 9.0, "co2": 4.0e4, "gas_agent": 1.0, "oxygen": 0.05}
K_SIGMA = 3.0          # plausible range x +- k*sigma (unsigned; Bonferroni for 50 checks would be ~3.7)
GATE = 4.0             # innovation gate in sigma (PX4 range 3-5, unsigned)
N_RESET = 3            # consecutive rejections before resetting to the reading (unsigned)
STUCK_TICKS = 5        # a "good" reading whose sample_tick has not moved for this many ticks is treated as stale (unsigned)
MAX_DT = 30            # predict at most this many ticks at once (a long gap re-initialises instead)
INIT_RATE_VAR = 1.0    # initial rate variance, in (unit/tick)^2 (unsigned)

# ---- rate-of-rise watchdog trigger (PX4 §4, §8) ----
# per tick, in sensor units; above this the hazard is "rising". Oxygen: falling faster than this.
RISE = {"smoke": 0.5, "temperature": 0.5, "co2": 200.0, "gas_agent": 0.2, "oxygen": 0.05}  # unsigned

# ---- occupancy Bayes filter (PX4 §11) ----
OCC_A = 0.02           # chance per tick that someone arrives (pessimistic, unsigned)
OCC_B = 0.02           # chance per tick that someone leaves (unsigned); p* = a/(a+b) = 0.5, far above EPS
OCC_P0 = 0.5           # prior before any evidence
OCC_LR_PRESENT = 9.0   # likelihood ratio of a proximity reading >= EMPTY_BELOW (unsigned)
OCC_LR_ABSENT = 1 / 3  # likelihood ratio of a good reading < EMPTY_BELOW (unsigned)
OCC_CLAMP = 1.0        # max drop of log-odds per tick toward "empty" (rule: one reading can never confirm empty)
OCC_EPS = 0.02         # confirmed empty needs p < EPS ...
OCC_K = 10             # ... for this many consecutive ticks with fresh, good readings on both probes (= today's 10 samples)
OCC_HISTORY = 24       # proximity samples fetched per probe when the filter is on (needs > K + ticks to reach EPS)

# ---- actuators (PX4 §12) ----
# effect delay + ramp in ticks per actuator: first picks, NOT Siemens' DeviceCatalog values (unsigned).
ACT_DELAY = {"gas_pump": 3, "sprinkler": 2, "power_breaker": 1, "hvac": 2, "exhaust_fan": 2,
             "door_lock": 1, "alarm": 0, "evac_light": 0}
ACT_SLACK = 2          # extra ticks before "commanded but not effective" counts as suspect stuck (unsigned)

# ---- modes / hysteresis (PX4 §13) ----
T_ON = 1               # ticks a hazard must hold to enter PROTECT (fast in)
T_OFF = 10             # ticks without any hazard before leaving PROTECT (slow out) (unsigned)
