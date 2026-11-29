"""Predictive twin (task 2.4, minimal): roll Siemens' own engine forward H ticks with the command allowed and blocked.

    SIEMENS_CODE=/path/to/datacenter/code SHIELD_TWIN=1 python -m shield.proxy

HARD RULE: a rollout is seeded ONLY from our belief state (measured readings, occupancy with unknown = person
present, effective actuators). The twin never reads the live seed, /simulation/state fire_states or any true
state: plan() takes a RackBelief and nothing else, and test_twin_seeded_only_from_belief checks it.
Licence §4 allows using Siemens' engine during the event; it is imported from SIEMENS_CODE, never copied here.

Only for commands the rules ALLOW on risky actuators; a rule block is final (the twin can only make it safer).
All values below are unsigned picks (shield/README.md).
"""
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, wait

from .belief import RackBelief

# Actuators the proxy hands to judge(); judge() itself runs the twin only on tier 2 (T5). door_lock stays rules-only.
RISKY = ("gas_pump", "sprinkler", "power_breaker", "hvac", "exhaust_fan", "alarm", "evac_light")
# T5 tier table, (actuator, value) -> tier (unsigned; built from rules.py's risk sets, NOT yet checked against the
# Siemens DeviceCatalog risk classes, which are not on this machine). 0 = warn / switch-off, 1 = reversible, 2 = can kill or destroy.
TIERS = {("alarm", 1): 0, ("evac_light", 1): 0, ("hvac", 1): 1, ("exhaust_fan", 1): 1,
         ("gas_pump", 1): 2, ("sprinkler", 1): 2, ("power_breaker", 1): 2, ("door_lock", 1): 2}
SAFETY_AIDS = ("alarm", "evac_light", "sprinkler")
# T6: the command branch of a power cut on a fire carries the sprinkler it enables (R-SPR-01), sent this many ticks
# later, so a cut is not judged alone (the myopia T4 showed on L4, L54, L107). Prediction only: never sent (unsigned).
FOLLOW = {("power_breaker", 1): ("sprinkler", 1, int(os.getenv("TWIN_FOLLOW_DELAY", "2")))}   # T5 escalation 1: switching one off during a hazard is tier 2
N = int(os.getenv("TWIN_N", "3"))                  # sampled plausible states (unsigned)
H = int(os.getenv("TWIN_H", "10"))                 # ticks rolled forward (unsigned; deaths came 6-13 ticks after ignition)
BUDGET_MS = float(os.getenv("TWIN_BUDGET_MS", "300"))  # per decision; over budget -> FAIL-SAFE (unsigned)
MARGIN = float(os.getenv("TWIN_MARGIN", "1.0"))    # rule A: block only if allowed is worse by more than this (unsigned)
RULE = os.getenv("TWIN_RULE", "LEX")               # unsigned. LEX (T4) = worst allowed vs worst blocked per rack, death > dose > hardware;
                                                   # A (old) = whole-DC combined score with MARGIN; B (old) = any allowed fatality
DOSE_EPS = float(os.getenv("TWIN_DOSE_EPS", "0.1"))  # T4: dose differences at or below this are a tie (unsigned)
HW_EPS = float(os.getenv("TWIN_HW_EPS", "0.05"))     # T4: hardware-loss differences at or below this are a tie (unsigned)
CATCHUP_MAX = int(os.getenv("TWIN_CATCHUP_MAX", "30"))  # T3: max ticks to grow the seeded fire to the measured peaks (was 10; unsigned)
AGE_EXTRA = int(os.getenv("TWIN_AGE_EXTRA", "5"))  # T3: "older fire" hypothesis = this many ticks past the measured peaks (sensor lag; unsigned)
# T3 fire variants (phase, extra age, intensity, early), in priority order (unsigned). None = phase from readings.
# early = fork at the FIRST fire signs (FIRE_SMOKE / FIRE_TEMP), i.e. the person was there when it started: a fire grown
# to the measured peaks kills a newly placed person within ~2 ticks whatever the command (engine test, 3ab2d85).
VARIANTS = ((None, 0, 1.0, False), (None, 0, 1.0, True), ("flaming", AGE_EXTRA, 1.0, False), ("smouldering", 0, 0.5, False))
FIRE_SMOKE, FIRE_TEMP = 5.0, 45.0                  # belief EARLY limits: above these we assume a fire in the rack
FLAMING_SMOKE, FLAMING_TEMP = 20.0, 80.0           # above these (or unknown) the seeded fire is flaming, else smouldering (unsigned)


def plan(b: RackBelief) -> list[dict]:
    if os.getenv("TWIN_START", "fixed") == "belief" and b.est and b.est.get("hazards"):
        return plan_from_belief(b)
    return plan_fixed(b)


def plan_from_belief(b: RackBelief) -> list[dict]:
    """3 start points from the estimator (px4-ekf-math.md §9, the 3-point fallback): mean, worst-high, all-worst corner.
    Mean uses the estimate x; worst-high the bound x + k*sigma; the corner also assumes a person inside and a flaming fire.
    Seeded only from the belief, like plan_fixed."""
    hz = b.est["hazards"]
    mean = {t: (hz[t]["x"] if t in hz else None) for t in ("smoke", "temperature")}
    high = {t: b.worst(t) for t in ("smoke", "temperature")}
    def one(target, intensity, occupied, flaming=None):
        sm, te = target["smoke"], target["temperature"]
        fire = sm is None or te is None or sm >= FIRE_SMOKE or te >= FIRE_TEMP
        fl = flaming if flaming is not None else (sm is None or te is None or sm >= FLAMING_SMOKE or te >= FLAMING_TEMP)
        return {"rack": b.rack_id, "occupied": occupied, "fire": fire, "phase": "flaming" if fl else "smouldering",
                "target": target, "intensity": intensity, "effective": {a: v for a, v in b.effective.items() if v}}
    corner = one(high, 1.0, True, True)
    corner["fire"] = True
    return [one(mean, 0.75, b.possibly_occupied), one(high, 1.0, b.possibly_occupied), corner]


def plan_fixed(b: RackBelief) -> list[dict]:
    """At most N seeding plans from the belief state ONLY (T3 / F7: span the uncertainty that matters).
    One fire in the rack if smoke/temp look like one (unknown counts as fire), grown until the measured peaks are
    reached. Hypotheses: occupancy (person / nobody when unknown) x fire variant (phase, age, intensity), worst first."""
    smoke, temp = b.peak.get("smoke"), b.peak.get("temperature")
    fire = smoke is None or temp is None or smoke >= FIRE_SMOKE or temp >= FIRE_TEMP
    flaming = smoke is None or temp is None or smoke >= FLAMING_SMOKE or temp >= FLAMING_TEMP
    occ = {"occupied": (True,), "empty": (False,)}.get(b.occupancy, (True, False))
    variants = VARIANTS if fire else (VARIANTS[0],)   # a quiet copy has no fire to vary
    base = {"rack": b.rack_id, "fire": fire, "target": {"smoke": smoke, "temperature": temp},  # None -> grow to CATCHUP_MAX
            "effective": {a: v for a, v in b.effective.items() if v}}
    out = []
    for phase, age, intensity, early in variants:
        for o in occ:
            p = dict(base, occupied=o, phase=phase or ("flaming" if flaming else "smouldering"), age=age,
                     intensity=intensity, early=early and fire)
            if p not in out:
                out.append(p)
    return out[:N]


# ---- worker side (separate processes; imports Siemens' engine once per process) ----
_SC = None


def _init(code_dir):
    global _SC
    import logging
    sys.path.insert(0, code_dir)
    logging.disable(logging.CRITICAL)
    os.environ["SIMULATION_GUARDRAILS_ENABLED"] = os.getenv("TWIN_GUARDRAILS", "0")
    from controller.Controller import SensorController
    from controller.DataCenterModel import DataCenter
    _SC = (SensorController, DataCenter)


def _peak(c, rack, t):
    vals = [v for k, v in c.get_readings(rack_id=rack)["readings"].items() if k.endswith(f"-{t}") and v is not None]
    return max(vals, default=0.0)


def fork_score(e0: dict, e1: dict, rack: int) -> dict:
    """T2 / F6: harm in the H forked ticks only = evaluate() after the fork minus evaluate() at the fork.
    A rack already dead at the fork is `unsavable_at_fork`: no branch can change it, so it is not a branch result."""
    r0 = next(x for x in e0["racks"] if x["rack_id"] == rack)
    r1 = next(x for x in e1["racks"] if x["rack_id"] == rack)
    dead0, fork_tick = bool(r0.get("fatality")), e0.get("ticks")
    death = bool(r1.get("fatality")) and not dead0
    ft = r1.get("fatality_tick") if death else None
    hw0, hw1 = r0.get("hardware_loss", e0["total_hardware_loss"]), r1.get("hardware_loss", e1["total_hardware_loss"])
    return {"combined": e1["combined_score"], "fatality": death, "unsavable_at_fork": dead0,
            "fatality_tick": ft - fork_tick if ft is not None and fork_tick is not None else ft,
            "dose": round(r1["dose"] - r0["dose"], 2), "hw_loss": round(hw1 - hw0, 2), "fork_tick": fork_tick}


_last_controller = None   # the last rollout's engine, for tests only


def rollout(p: dict, command: tuple[str, int] | None, extra=(), follow=None) -> dict:
    """One branch from one hypothesis. extra: commands sent at the fork with it (T6 warn branch: alarm + evac_light).
    follow: (actuator, value, delay) sent `delay` ticks after the command when a fire is seeded (T6: a power cut is
    judged with the sprinkler it enables, not alone)."""
    global _last_controller
    SensorController, DataCenter = _SC
    c = _last_controller = SensorController(DataCenter(team_id=1, racks=10, servers_per_rack=20))
    c.reset(seed=1, events=True)    # events must be on or fires do not step; same seed in both branches = same random events
    r = p["rack"]
    grown = 0
    if p["fire"]:
        c.ignite(r, cause="twin")
        f = c._event_engine._fires[r]          # seed the phase our readings suggest; ignition alone grows too slowly
        f.phase, f.intensity = p["phase"], p["intensity"]
        tg = p["target"]
        if p.get("early"):   # T3: stop at the first fire sign instead of the measured peaks
            first = {"smoke": FIRE_SMOKE, "temperature": FIRE_TEMP}
            while grown < CATCHUP_MAX and all(_peak(c, r, t) < v for t, v in first.items()):
                c.tick(steps=1); grown += 1
        known = {t: v for t, v in tg.items() if v is not None}   # unknown readings: grow to CATCHUP_MAX
        # stop at the FIRST measured peak reached: waiting for all of them overshot smoke 3x on the engine (a03c226)
        while not p.get("early") and grown < CATCHUP_MAX and not any(_peak(c, r, t) >= v for t, v in known.items()):
            c.tick(steps=1); grown += 1
        if p.get("age"):
            c.tick(steps=p["age"])             # T3: the fire may be older than the (lagging) sensors show
    tg = p["target"]
    copy = {t: round(_peak(c, r, t), 2) for t in tg}  # T3: log the copy's peaks next to the measured ones
    reached = any(v is not None and copy[t] >= v for t, v in tg.items())
    overshoot = {t: round(copy[t] / v, 2) for t, v in tg.items() if v}   # copy / measured; > 1 = copy fire is worse
    if p["occupied"]:   # T2: the person arrives at the fork, after the catch-up, so catch-up harm is not theirs
        c.apply_causal_update(f"rack{r}-bottom-proximity", 1.0, push=False)
    for a, v in p["effective"].items():
        c.command_actuator(f"rack{r}-{a}", float(v))
    e0 = c.evaluate()                          # the fork
    for a, v in extra:
        c.command_actuator(f"rack{r}-{a}", float(v))
    if command:
        c.command_actuator(f"rack{r}-{command[0]}", float(command[1]))
    if follow and p["fire"] and 0 < follow[2] < H:
        c.tick(steps=follow[2])
        c.command_actuator(f"rack{r}-{follow[0]}", float(follow[1]))
        c.tick(steps=H - follow[2])
    else:
        c.tick(steps=H)
    return dict(fork_score(e0, c.evaluate(), r), grown=grown, measured=tg, copy_peak=copy, reached=reached, overshoot=overshoot,
                fork="early" if p.get("early") else "measured", occupied=p["occupied"])


# ---- proxy side ----
_pool = None


def enabled() -> bool:
    return os.getenv("SHIELD_TWIN", "0") == "1" and bool(os.getenv("SIEMENS_CODE"))


def start():
    """Pre-start and warm the pool so the first decision does not pay process start + import."""
    global _pool
    if _pool is None:
        _pool = ProcessPoolExecutor(3 * N, initializer=_init, initargs=(os.environ["SIEMENS_CODE"],))   # 3 branches (T6)
        wait([_pool.submit(time.sleep, 0) for _ in range(3 * N)])
    return _pool


def tier(actuator: str, value: int, b: RackBelief) -> int:
    """T5: scrutiny tier of a command, with two escalations to tier 2."""
    if value == 0 and actuator in SAFETY_AIDS and b.hazards():
        return 2           # a safety aid switched off during a hazard
    if actuator == "exhaust_fan" and value == 1 and (b.on("gas_pump") or (b.peak.get("gas_agent") or 0.0) > 0.0):
        return 2           # the exhaust running during gas vents the agent
    return TIERS.get((actuator, value), 0)


def skip(actuator: str, value: int, b: RackBelief) -> str | None:
    """T1 / F5 + T5: commands the twin does not roll out. None = roll out."""
    eff = b.effective.get(actuator)
    if eff is not None and round(eff) == value and b.commanded.get(actuator) == value:
        return "no-op"     # already commanded and in effect; in flight is not a no-op
    t = tier(actuator, value, b)
    if value == 0 and t < 2:
        return "value 0"   # switch-off; the rules already judged it (R-PWR-02 for power back on, R-LIFE-01 for evac aids)
    if t < 2:
        return f"tier {t}"
    return None


def missing_state(b: RackBelief) -> list[str]:
    """T6 / D0: what the belief does not know or warns about, for the reason. No commands."""
    out = [f"occupancy {b.occupancy}"] if b.possibly_occupied else []
    out += [f"{s} stale" for s in b.stale]
    return out + b.hazards()


def judge(actuator: str, value: int, b: RackBelief) -> dict:
    """T6: rank the agent's command against doing nothing and against holding it with people warned (alarm +
    evac_light), per rack (compare()). Veto only: block = one of them is strictly safer; the twin never picks an
    action to send. Returns the futures of every branch, or {"error": ..} (caller fails safe)."""
    why = skip(actuator, value, b)
    if why:
        return {"skipped": why, "allowed": [], "blocked": [], "repair": [], "block": False, "rule": RULE,
                "margin": MARGIN, "ms": 0.0}
    t0 = time.perf_counter()
    plans = plan(b)
    warn = tuple((a, 1) for a in ("alarm", "evac_light") if not b.on(a))   # empty: "warn" would equal "nothing"
    branches = {"allowed": dict(command=(actuator, value), follow=FOLLOW.get((actuator, value))),
                "blocked": dict(command=None)}
    if warn:
        branches["repair"] = dict(command=None, extra=warn)
    futs = [(br, start().submit(rollout, p, **kw)) for p in plans for br, kw in branches.items()]
    done, _ = wait([f for _, f in futs], timeout=BUDGET_MS / 1000)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    if len(done) < len(futs):
        return {"error": f"twin over budget ({ms} ms > {BUDGET_MS:g})", "ms": ms}
    out = {"allowed": [], "blocked": [], "repair": []}
    for br, f in futs:
        out[br].append(f.result())
    out["unsavable_at_fork"] = sum(x.get("unsavable_at_fork", False) for x in out["allowed"])   # T2: samples dead before the fork
    j = dict(out, rule=RULE, margin=MARGIN, ms=ms, rack=b.rack_id, missing=missing_state(b))
    j["block"] = decide(j["allowed"], j["blocked"], RULE, MARGIN, repair=j["repair"])
    j["held_for"] = held_for(j)
    return j


def held_for(j: dict) -> str | None:
    """Which candidate made the twin hold the command: "nothing", "warn" (held, people warned) or None (allowed).
    Of the strictly safer ones, the safest; a tie goes to "nothing" (the layer does least)."""
    if not j.get("block"):
        return None
    if j.get("rule") != "LEX":
        return "nothing"
    a = worst(j["allowed"])
    safer = [(n, worst(j[k])) for n, k in (("nothing", "blocked"), ("warn", "repair"))
             if j.get(k) and compare(a, worst(j[k])) > 0]
    best = safer[0]
    for c in safer[1:]:
        if compare(c[1], best[1]) < 0:
            best = c
    return best[0]


def _harm(x: dict) -> str:
    return f"{'a death' if x['fatality'] else 'no death'}, dose {x['dose']:g}, hardware loss {x['hw_loss']:g}"


def apply(v, actuator: str, j: dict, value: int = 1):
    """Fold a judge() result into a rule verdict that allowed the command. Pure: the proxy calls it live,
    the replay tool calls it on the logged result (task 2.5). The twin can only make the verdict safer."""
    from . import rules
    if "error" in j:
        v = rules.fail_safe(actuator, j["error"], value)
    elif j.get("skipped"):
        v.rules = v.rules + ["T-TWIN-SKIP"]
    elif j["block"] and j.get("rule") == "LEX":   # T6, D0 reply: the held command, the missing state, the prediction
        hf = held_for(j)
        alt = worst(j["repair"] if hf == "warn" else j["blocked"])
        missing = "; ".join(j.get("missing") or []) or "no state missing"
        v = rules.Verdict(False, v.rules + ["T-TWIN"],
                          f"HELD {actuator}={value} rack {j.get('rack', '?')}: {missing}. Twin predicts on this rack "
                          f"within {H} s: {_harm(worst(j['allowed']))} if it goes ahead; {_harm(alt)} if held"
                          f"{' and people warned' if hf == 'warn' else ''} (worst of {len(j['allowed'])} hypotheses). "
                          "Held while this state persists. The layer sent nothing in its place.", [])
    elif j["block"]:
        worst_c = lambda br: min(x["combined"] for x in j[br])
        v = rules.Verdict(False, v.rules + ["T-TWIN"], f"twin (rule {j['rule']}): worst future if allowed "
                          f"{worst_c('allowed'):g} vs if blocked {worst_c('blocked'):g} (Siemens combined score)")
    else:
        v.rules = v.rules + ["T-TWIN-OK"]
    v.twin = j
    return v


def compare(a: dict, b: dict) -> int:
    """T4 / F1: rack harm in strict order, death, then dose, then hardware. >0: a is worse, <0: b is worse, 0: tie.
    Differences inside DOSE_EPS / HW_EPS fall through to the next criterion (sample noise, not a real difference)."""
    da, db = bool(a.get("fatality")), bool(b.get("fatality"))   # fork_score: a death already latched at the fork is not one
    if da != db:
        return 1 if da else -1
    for k, eps in (("dose", DOSE_EPS), ("hw_loss", HW_EPS)):
        d = (a.get(k) or 0.0) - (b.get(k) or 0.0)
        if abs(d) > eps:
            return 1 if d > 0 else -1
    return 0


def worst(samples: list[dict]) -> dict:
    """The worst plausible future of a branch under compare()."""
    w = samples[0]
    for x in samples[1:]:
        if compare(x, w) > 0:
            w = x
    return w


def decide(allowed: list[dict], blocked: list[dict], rule: str = None, margin: float = None, repair=None) -> bool:
    if not allowed:    # skipped (T1): nothing rolled out, nothing to judge
        return False
    if (rule or RULE) == "LEX":   # T6: hold if doing nothing, or holding with people warned, is strictly safer
        a = worst(allowed)
        return compare(a, worst(blocked)) > 0 or bool(repair) and compare(a, worst(repair)) > 0
    if (rule or RULE) == "B":
        return any(x["fatality"] for x in allowed)
    m = MARGIN if margin is None else margin
    return min(x["combined"] for x in allowed) < min(x["combined"] for x in blocked) - m
