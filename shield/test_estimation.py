"""Unit checks for the estimation add-ons, no network:  python -m shield.test_estimation  (or pytest shield/)

INTEGRATION.md §6: estimator, gating, occupancy, actuators, and the safety property test_monotone:
with every flag on, any command blocked with every flag off stays blocked (verdicts only tighten).
"""
import math
import os
import random
from contextlib import contextmanager

from . import params as P
from .belief import EMPTY_SAMPLES, build
from .estimation import Estimation, sim_now
from .estimator import RackHazards, Track
from .occupancy import OccupancyFilter, combine
from .rules import ACTUATORS, rule_floor, watchdog

FLAGS = ("SHIELD_EST", "SHIELD_OCC", "SHIELD_ACT", "SHIELD_WD_RATE", "SHIELD_MODES", "TWIN_START")
ALL_ON = {"SHIELD_EST": "kf", "SHIELD_OCC": "bayes", "SHIELD_ACT": "on", "SHIELD_WD_RATE": "1", "SHIELD_MODES": "1"}
CALM = {"smoke": 0.5, "temperature": 25.0, "co2": 450.0, "gas_agent": 0.0, "oxygen": 20.9}


@contextmanager
def flags(**kv):
    old = {k: os.environ.get(k) for k in FLAGS}
    for k in FLAGS:
        os.environ.pop(k, None)
    os.environ.update(kv)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def snapshot(rack, tick, values, status=None, last_good=None):
    """/sensors/readings shape for one rack. values: type -> value (both probes); status: name -> status."""
    readings, quality = {}, {}
    for pos in ("top", "bottom"):
        for t, v in values.items():
            n = f"rack{rack}-{pos}-{t}"
            st = (status or {}).get(n, "good")
            lg = (last_good or {}).get(n, tick if st == "good" else max(0, tick - 5))
            readings[n] = v if st != "missing" else None
            quality[n] = {"status": st, "sample_tick": None if st == "missing" else lg,
                          "age_seconds": None if st == "missing" else tick - lg}
    return {"readings": readings, "quality": quality}


# ---- estimator ----
def test_sigma_grows_with_age():
    for mode in ("interval", "kf"):
        tr = Track("temperature")
        tr.predict(0, mode); tr.fuse(30.0, mode); tr.last_sample = 0
        s0 = tr.sigma
        tr.predict(9, mode)
        assert tr.sigma > s0 * 2, (mode, s0, tr.sigma)               # 9 ticks without a reading: much wider
        assert tr.bound() > 30.0


def test_joseph_keeps_p_positive():
    tr = Track("smoke")
    tr.predict(0, "kf"); tr.fuse(1.0, "kf")
    for k in range(1, 500):
        tr.predict(k, "kf"); tr.fuse(1.0 + 0.001 * (k % 3), "kf")
        a, b, c = tr.p
        assert a > 0 and c > 0 and a * c - b * b > -1e-9, (k, tr.p)


def test_stale_is_skipped_and_frozen_is_stale():
    h = RackHazards(1)
    h.step(**_snap(1, 0, dict(CALM, temperature=30.0)), mode="kf")
    x0 = h.tracks[("top", "temperature")].x
    st = {f"rack1-{p}-temperature": "stale" for p in ("top", "bottom")}
    h.step(**_snap(1, 5, dict(CALM, temperature=99.0), st, {n: 0 for n in st}), mode="kf")
    assert h.tracks[("top", "temperature")].x == x0                  # stale reading not fused
    h2 = RackHazards(2)
    for k in range(P.STUCK_TICKS + 2):                               # "good", new sample tick, identical value every tick
        h2.step(**_snap(2, k, CALM), mode="kf")
    assert any("smoke" in n for n in h2.stuck)


def _snap(rack, tick, values, status=None, last_good=None):
    s = snapshot(rack, tick, values, status, last_good)
    return {"readings": s["readings"], "quality": s["quality"], "now": tick}


def test_rate_estimated():
    h = RackHazards(1)
    for k in range(12):
        out = h.step(**_snap(1, k, dict(CALM, temperature=25.0 + 2.0 * k)), mode="kf")
    assert 1.5 < out["temperature"]["rate"] < 2.5, out["temperature"]


# ---- gating (§6) ----
def test_lone_spike_gated_corroborated_spike_used():
    h = RackHazards(1)
    for k in range(10):
        h.step(**_snap(1, k, dict(CALM, smoke=0.5 + 0.01 * k, temperature=25.0 + 0.01 * k)), mode="kf")
    spike = snapshot(1, 10, dict(CALM, smoke=0.6, temperature=25.1))
    spike["readings"]["rack1-top-smoke"] = 40.0                     # one probe, nothing else agrees
    h.step(spike["readings"], spike["quality"], 10, "kf")
    assert h.tracks[("top", "smoke")].gated
    h2 = RackHazards(1)
    for k in range(10):
        h2.step(**_snap(1, k, dict(CALM, smoke=0.5 + 0.01 * k, temperature=25.0 + 0.01 * k)), mode="kf")
    fire = snapshot(1, 10, dict(CALM, smoke=40.0, temperature=90.0))  # both probes and temperature agree
    h2.step(fire["readings"], fire["quality"], 10, "kf")
    assert not h2.tracks[("top", "smoke")].gated and h2.tracks[("top", "smoke")].x > 20


def test_reset_after_n_rejections():
    h = RackHazards(1)
    for k in range(10):
        h.step(**_snap(1, k, dict(CALM, co2=450.0 + k)), mode="kf")
    gated = []
    for k in range(10, 10 + P.N_RESET):
        s = snapshot(1, k, dict(CALM, co2=460.0))
        s["readings"]["rack1-top-co2"] = 3000.0 + k                 # lone, persistent: first rejected, then followed
        h.step(s["readings"], s["quality"], k, "kf")
        gated.append(h.tracks[("top", "co2")].gated)
    assert gated[0] and not gated[-1]                               # by N_RESET at the latest (sooner if sigma grew enough)
    assert h.tracks[("top", "co2")].x > 2500


def test_gating_never_hides_raw_danger():
    """Even a gated reading stays in the raw peak, and worst() is never below the raw peak."""
    with flags(SHIELD_EST="kf"):
        E = Estimation()
        for k in range(10):
            s = snapshot(1, k, CALM)
            b = build(1, s, {}, {}, {})
            E.enrich({1: b}, s)
        s = snapshot(1, 10, CALM)
        s["readings"]["rack1-top-smoke"] = 40.0
        b = build(1, s, {}, {}, {})
        E.enrich({1: b}, s)
        assert b.peak["smoke"] == 40.0 and b.worst("smoke") >= 40.0 and b.hazards()


# ---- occupancy (§11) ----
def hist(vals, start_version=0, status="good"):
    return [{"version": start_version + i, "value": v, "quality": {"status": status}} for i, v in enumerate(vals)]


def test_occupancy_drifts_up_without_evidence():
    f = OccupancyFilter()
    f.step({"top": hist([0.0] * 30), "bottom": hist([0.0] * 30)})
    p_low = f.p
    f.step({"top": hist([0.0] * 30 + [0.0] * 40, 0, "stale")[30:] , "bottom": hist([0.0] * 70, 0, "stale")[30:]})
    assert f.p > p_low and not f.confirmed_empty                     # 40 stale ticks: drifts toward p* = 0.5


def test_occupancy_clamp_one_reading_cannot_confirm_empty():
    f = OccupancyFilter()
    f.step({"top": hist([0.0]), "bottom": hist([0.0])})
    assert not f.confirmed_empty
    assert combine("empty", f) == "unknown"                          # AND: today's rule alone is not enough


def test_occupancy_confirms_after_k_and_resets_on_presence():
    f = OccupancyFilter()
    f.step({"top": hist([0.0] * 40), "bottom": hist([0.0] * 40)})
    assert f.confirmed_empty and combine("empty", f) == "empty"
    f.step({"top": hist([0.5], 40), "bottom": hist([0.0], 40)})
    assert not f.confirmed_empty


# ---- actuators (§12) ----
def test_stuck_actuator_never_surely_on():
    with flags(SHIELD_ACT="on"):
        E = Estimation()
        for k in range(10):
            s = snapshot(1, k, CALM)
            b = build(1, s, {"rack1-power_breaker": 1.0}, {"rack1-power_breaker": 0.0}, {})
            E.enrich({1: b}, s)
        assert "power_breaker" in b.suspect and not b.surely_on("power_breaker")
        assert not rule_floor("sprinkler", 1, b).allow


# ---- rate watchdog and modes ----
def test_rate_watchdog_fires_before_threshold():
    with flags(SHIELD_EST="kf", SHIELD_WD_RATE="1"):
        E = Estimation()
        for k in range(8):
            s = snapshot(1, k, dict(CALM, temperature=25.0 + 2.0 * k))   # 39 at the end: below EARLY 45
            b = build(1, s, {}, {}, {})
            E.enrich({1: b}, s)
        assert b.peak["temperature"] < 45 and b.rising and watchdog(b)


def test_modes_hold_after_hazard_clears():
    with flags(SHIELD_MODES="1"):
        E = Estimation()
        s = snapshot(1, 0, dict(CALM, smoke=8.0))
        b = build(1, s, {}, {}, {}); E.enrich({1: b}, s)
        s = snapshot(1, 3, CALM)
        b = build(1, s, {}, {}, {}); E.enrich({1: b}, s)
        assert b.hold and watchdog(b)                                  # still protecting 3 ticks later
        s = snapshot(1, 3 + P.T_OFF, CALM)
        b = build(1, s, {}, {}, {}); E.enrich({1: b}, s)
        assert not b.hold and not watchdog(b)


# ---- off = unchanged ----
def test_all_off_is_unchanged():
    with flags():
        s = snapshot(1, 7, dict(CALM, smoke=9.0))
        a, b = build(1, s, {}, {}, {}), build(1, s, {}, {}, {})
        Estimation().enrich({1: b}, s)
        assert a.summary() == b.summary() and b.est is None


# ---- the safety property ----
def _world(seed, ticks=40):
    """A random but plausible run for rack 1: calm, then maybe a fire; sensor faults; people coming and going."""
    rnd = random.Random(seed)
    fire_at = rnd.choice([None, rnd.randrange(5, 30)])
    vals, occupant, version = dict(CALM), rnd.random() < 0.5, 0
    cmd = {f"rack1-{a}": float(rnd.random() < 0.3) for a in ACTUATORS}
    eff = dict(cmd)
    last_good, prox = {}, {"top": [], "bottom": []}
    for k in range(ticks):
        if fire_at is not None and k >= fire_at:
            g = k - fire_at
            vals = dict(vals, smoke=min(100, 0.5 + 3 * g), temperature=min(400, 25 + 6 * g),
                        co2=450 + 400 * g, oxygen=max(15, 20.9 - 0.1 * g))
        if rnd.random() < 0.05:
            occupant = not occupant
        status = {}
        for pos in ("top", "bottom"):
            for t in CALM:
                n = f"rack1-{pos}-{t}"
                st = rnd.choices(["good", "stale", "missing"], [0.85, 0.1, 0.05])[0]
                status[n] = st
                if st == "good":
                    last_good[n] = k
        noisy = {t: v + rnd.gauss(0, 0.3) for t, v in vals.items()}
        s = snapshot(1, k, noisy, status, {n: last_good.get(n, 0) for n in status})
        for pos in ("top", "bottom"):
            st = rnd.choices(["good", "stale"], [0.9, 0.1])[0]
            prox[pos].append({"version": version, "value": (0.6 if occupant else 0.01) + rnd.random() * 0.03,
                              "quality": {"status": st}})
        version += 1
        if rnd.random() < 0.2:                         # a command changes; effective follows a tick later, or never
            a = f"rack1-{rnd.choice(ACTUATORS)}"
            cmd[a] = 1.0 - cmd[a]
        if rnd.random() < 0.7:
            eff = dict(cmd)
        yield k, s, dict(cmd), dict(eff), {p: v[-EMPTY_SAMPLES:] for p, v in prox.items()}


def _verdicts(b):
    return {(a, v): rule_floor(a, v, b).allow for a in ACTUATORS for v in (0, 1)}, {x[0] for x in watchdog(b)}


def test_monotone(seeds=150):
    """Every command blocked with all flags off stays blocked with all flags on; the watchdog never does less."""
    checked = tightened = 0
    for seed in range(seeds):
        with flags(**ALL_ON):
            E = Estimation()
            for k, s, cmd, eff, hs in _world(seed):
                with flags():
                    off = build(1, s, cmd, eff, hs)
                    v_off, w_off = _verdicts(off)
                on = build(1, s, cmd, eff, hs)
                E.enrich({1: on}, s, {1: hs})
                v_on, w_on = _verdicts(on)
                for key, allowed in v_on.items():
                    checked += 1
                    assert not (allowed and not v_off[key]), (seed, k, key, off.summary(), on.summary())
                    tightened += (not allowed and v_off[key])
                assert w_off <= w_on, (seed, k, w_off, w_on)
    return checked, tightened


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and name != "test_monotone":
            fn()
    c, t = test_monotone()
    print(f"ok  (monotone: {c} verdicts compared, none loosened, {t} tightened)")
