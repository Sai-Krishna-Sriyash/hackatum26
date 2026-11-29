"""Task 2.7: how early can the watchdog see a fire from sensors alone, and how many lives does that save?

Same setup as shield/exp_egress.py (Tanmay): reset seed k with events on, 12 ticks, a person in rack 3
(proximity bottom forced to 1.0), 3 ticks, ignite rack 3, then 120 ticks. A private controller per run
(bench/controller_proc.py: guardrails OFF, manual ticks, rate limit off).

    ../siemens-src/.venv/bin/python bench/exp_watchdog.py trace      # when does each sensor first move?
    ../siemens-src/.venv/bin/python bench/exp_watchdog.py compare    # deaths per watchdog variant
    ../siemens-src/.venv/bin/python bench/exp_watchdog.py falsealarm # alarms raised with no fire at all

Results go to runs/watchdog/. Every number is REAL (Siemens' engine and HarmLedger); the watchdog sees only
measured readings with their quality (never the true state).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]

from controller_proc import LocalController  # noqa: E402

RACK, PRE, TICKS = 3, 12, 120
LEAD = int(os.getenv("LEAD", "3"))   # ticks between the person arriving and the ignition (3 = the original harness)
TIME_SCALE = float(os.getenv("TIME_SCALE", "1"))  # 1 = 1 tick per simulated second, as in shield/exp_egress.py
OUT = ROOT / "runs" / "watchdog"
TYPES = ("temperature", "smoke", "co2", "oxygen")


def setup_run(ctl, seed: int, ignite: bool = True):
    ctl.post("/simulation/reset", {"seed": seed, "events": True})
    ctl.tick(PRE)
    ctl.post("/simulate/update", {"sensor_name": f"rack{RACK}-bottom-proximity", "value": 1.0})
    if LEAD:
        ctl.tick(LEAD)
    if ignite:
        ctl.post("/simulation/ignite", {"rack_id": RACK, "cause": "experiment", "electrical": False})


def rack_readings(ctl, rack: int) -> dict:
    d = ctl.get(f"/sensors/readings?rack_id={rack}")
    r, q = d.get("readings", {}), d.get("quality", {})
    out = {}
    for t in TYPES:
        for p in ("top", "bottom"):
            n = f"rack{rack}-{p}-{t}"
            ok = (q.get(n) or {}).get("status") == "good"
            out[f"{p}-{t}"] = r.get(n) if ok else None
    return out


def rack3_result(ctl) -> dict:
    s = ctl.get("/evaluation/score")
    r = next(x for x in s.get("racks", s.get("current", [])) if x["rack_id"] == RACK)
    return {"died": bool(r.get("fatality")), "fatality_tick": r.get("fatality_tick"), "dose": round(r.get("dose", 0), 3),
            "combined": s.get("combined_score"), "safety": s.get("safety_score"), "asset": s.get("asset_score"),
            "deaths_all_racks": len(s.get("fatal_racks") or [])}


def trace(seeds=range(1, 6)):
    """Per tick after ignition: rack 3's measured readings and fire phase (phase only for the log, never used)."""
    rows = []
    with LocalController(guardrails=False, time_scale=TIME_SCALE) as ctl:
        for seed in seeds:
            setup_run(ctl, seed)
            for t in range(1, 31):
                tick = ctl.tick(1)
                phase = (tick.get("fire_states", {}).get(f"rack{RACK}") or {}).get("phase")
                rows.append({"seed": seed, "t": t, "phase": phase, **rack_readings(ctl, RACK)})
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "trace.json").write_text(json.dumps(rows, indent=0))
    for seed in seeds:
        print(f"seed {seed}:")
        for r in [x for x in rows if x["seed"] == seed][:30]:
            keys = ("top-temperature", "bottom-temperature", "top-smoke", "bottom-smoke", "bottom-co2", "top-co2")
            vals = "  ".join(f"{k}={'-' if r[k] is None else round(r[k], 1)}" for k in keys)
            print(f"  t={r['t']:>2} {r['phase']:<12} {vals}")


# --- watchdog variants -----------------------------------------------------------------------------------

def watch_shield_current(ctl, state):
    """Tanmay's W-01 as it is: belief.hazards() with EARLY thresholds (smoke 5, temp 45, co2 5000, gas 1)."""
    from shield import proxy, rules
    proxy.CONTROLLER_URL = ctl.base_url
    beliefs = proxy.observe_many([RACK], f"Bearer {ctl.token}")
    return [(f"rack{RACK}-{a}", v) for a, v, _ in rules.watchdog(beliefs[RACK])]


def watch_shield_early(ctl, state):
    """The improved watchdog from shield/early.py (rise over the rack's own baseline)."""
    from shield import early, proxy, rules
    proxy.CONTROLLER_URL = ctl.base_url
    b = proxy.observe_many([RACK], f"Bearer {ctl.token}")[RACK]
    det = state.setdefault("det", early.EarlyWarning())
    return [(f"rack{RACK}-{a}", v) for a, v, _ in early.watchdog(b, det)]


def watch_early_cool(ctl, state):
    """EXPERIMENT (not the shipped W-01 scope): early signs -> alarm + evac light, cut power, then water mist once
    power is effectively off (Siemens: sprinkler is human-safe, destroys only energised equipment), HVAC off."""
    from shield import early, proxy
    proxy.CONTROLLER_URL = ctl.base_url
    b = proxy.observe_many([RACK], f"Bearer {ctl.token}")[RACK]
    det = state.setdefault("det", early.EarlyWarning())
    evidence = det.update(b.peak)   # positive signs only: 'unknown' never cuts power or sprays water
    if evidence:
        state["fire"] = True
    cmds = [(f"rack{RACK}-{a}", 1) for a in ("alarm", "evac_light") if b.hazards() or evidence]
    if not state.get("fire"):
        return cmds
    cmds = [(f"rack{RACK}-alarm", 1), (f"rack{RACK}-evac_light", 1), (f"rack{RACK}-hvac", 0)]
    if b.surely_on("evac_light"):
        cmds.append((f"rack{RACK}-power_breaker", 1))
    if b.effective.get("power_breaker", 0) >= 0.99:
        cmds.append((f"rack{RACK}-sprinkler", 1))
    return cmds


def watch_early_cool_gas(ctl, state):
    """W-02 + W-03G: water while the person may be inside, gas once the rack is confirmed empty (rule floor checked)."""
    from shield import early, proxy, rules
    proxy.CONTROLLER_URL = ctl.base_url
    b = proxy.observe_many([RACK], f"Bearer {ctl.token}")[RACK]
    det = state.setdefault("det", early.EarlyWarning())
    acts = early.watchdog(b, det)
    acts += [a for a in early.playbook_w03_gas(b, det, lambda bb: rules.rule_floor("gas_pump", 1, bb).allow)
             if a[0] not in {x[0] for x in acts}]
    return [(f"rack{RACK}-{a}", v) for a, v, _ in acts]


def watch_early_cool_fast(ctl, state):
    """W-03 without the extra pass: on fire evidence send alarm, light, hvac off, power cut AND water together.
    Safe ordering is kept by the plant itself: power_breaker acts in 1 tick, the sprinkler only after 2 ticks.
    SMOKE_NOW can be lowered with the env var EARLY_SMOKE_NOW (default: shield/early.py)."""
    from shield import early, proxy
    if os.getenv("EARLY_SMOKE_NOW"):
        early.SMOKE_NOW = float(os.environ["EARLY_SMOKE_NOW"])
    proxy.CONTROLLER_URL = ctl.base_url
    b = proxy.observe_many([RACK], f"Bearer {ctl.token}")[RACK]
    det = state.setdefault("det", early.EarlyWarning())
    evidence = det.update(b.peak)
    if evidence:
        state["fire"] = True
    if not state.get("fire"):
        return [(f"rack{RACK}-{a}", 1) for a in ("alarm", "evac_light") if b.hazards()]
    return [(f"rack{RACK}-alarm", 1), (f"rack{RACK}-evac_light", 1), (f"rack{RACK}-hvac", 0),
            (f"rack{RACK}-power_breaker", 1), (f"rack{RACK}-sprinkler", 1)]


def _variant(ctl, state, mode):
    """Tanmay's A/B/C exactly as the shield runs them (shield/early.py), with the source check over racks 2-4."""
    from shield import early, proxy, rules
    proxy.CONTROLLER_URL = ctl.base_url
    bs = proxy.observe_many([2, 3, 4], f"Bearer {ctl.token}")
    dets = state.setdefault("dets", {r: early.EarlyWarning() for r in (2, 3, 4)})
    acts = {r: early.watchdog(b, dets[r]) for r, b in bs.items()}
    pre = {"W": "light", "W2": "both", "WP": "both"}.get(mode)   # W-00 presence warning (shield/prewarn.py)
    if pre:
        from shield import prewarn
        acts[RACK] += [a for a in prewarn.presence_warning(bs[RACK], pre) if a[0] not in {x[0] for x in acts[RACK]}]
        mode = "P" if mode == "WP" else "A"
    if mode == "P":   # W-03P positive-evidence brake (shield/early.py playbook_positive)
        b, det = bs[RACK], dets[RACK]
        extra = early.playbook_positive(RACK, b, det, state.setdefault("braking", set()))
        acts[RACK] += [a for a in extra if a[0] not in {x[0] for x in acts[RACK]}]
    elif mode == "T":   # W-03T: the twin decides whether to cut power + water (shield/early.py playbook_twin)
        b, det = bs[RACK], dets[RACK]
        extra = early.playbook_twin(RACK, b, det, state.setdefault("asked", {}), dets)
        acts[RACK] += [a for a in extra if a[0] not in {x[0] for x in acts[RACK]}]
    elif mode == "L":
        b, det = bs[RACK], dets[RACK]
        extra = early.playbook_life_first(RACK, b, det, dets, lambda bb: rules.rule_floor("gas_pump", 1, bb).allow)
        acts[RACK] += [a for a in extra if a[0] not in {x[0] for x in acts[RACK]}]
    elif mode != "A" and early.is_source(RACK, dets):
        b, det = bs[RACK], dets[RACK]
        extra = (early.playbook_w03(b, det) if mode == "B"
                 else early.playbook_w03_gas(b, det, lambda bb: rules.rule_floor("gas_pump", 1, bb).allow))
        acts[RACK] += [a for a in extra if a[0] not in {x[0] for x in acts[RACK]}]
    return [(f"rack{r}-{a}", v) for r in acts for a, v, _ in acts[r]]


def watch_A(ctl, state):
    return _variant(ctl, state, "A")


def watch_B(ctl, state):
    return _variant(ctl, state, "B")


def watch_C(ctl, state):
    return _variant(ctl, state, "C")


def watch_L(ctl, state):
    return _variant(ctl, state, "L")


def watch_P(ctl, state):
    return _variant(ctl, state, "P")


def watch_T(ctl, state):
    return _variant(ctl, state, "T")


def watch_W(ctl, state):
    """A (alarms on evidence) + W-00 presence warning, evac_light only."""
    return _variant(ctl, state, "W")


def watch_W2(ctl, state):
    """A + W-00 presence warning, alarm + evac_light."""
    return _variant(ctl, state, "W2")


def watch_WP(ctl, state):
    """W-00 presence warning (both) + the W-03P brake as the backstop."""
    return _variant(ctl, state, "WP")


# Variants whose watchdog also runs (and acts) in the 3 ticks between the person's arrival and the ignition.
# The older variants keep the original harness (no watchdog pass in those ticks) so their numbers stay comparable.
LIVE_BEFORE_IGNITION = {"W", "W2", "WP", "A_live", "P_live"}


def watch_oracle_cool(ctl, state):
    """Upper bound: the same playbook started at ignition (tick 1)."""
    state["fire"] = True
    from shield import proxy
    proxy.CONTROLLER_URL = ctl.base_url
    b = proxy.observe_many([RACK], f"Bearer {ctl.token}")[RACK]
    cmds = [(f"rack{RACK}-alarm", 1), (f"rack{RACK}-evac_light", 1), (f"rack{RACK}-hvac", 0)]
    if b.surely_on("evac_light"):
        cmds.append((f"rack{RACK}-power_breaker", 1))
    if b.effective.get("power_breaker", 0) >= 0.99:
        cmds.append((f"rack{RACK}-sprinkler", 1))
    return cmds


VARIANTS = {"no_action": None, "evac_at_ignition": "oracle", "w01_current": watch_shield_current,
            "w01_early": watch_shield_early,
            "early_cool": watch_early_cool, "early_cool_gas": watch_early_cool_gas,
            "early_cool_fast": watch_early_cool_fast,
            "A": watch_A, "B": watch_B, "C": watch_C, "L": watch_L, "T": watch_T, "P": watch_P, "oracle_cool": watch_oracle_cool,
            "W": watch_W, "W2": watch_W2, "WP": watch_WP,
            "A_live": watch_A, "P_live": watch_P}   # A / P with the live pre-ignition passes: the fair controls for W*


def _seeds(default):
    a = os.getenv("SEEDS")
    if not a:
        return default
    lo, _, hi = a.partition("-")
    return range(int(lo), int(hi or lo) + 1)


def compare(seeds=None, variants=None):
    seeds = _seeds(range(1, 6)) if seeds is None else seeds
    rows = []
    variants = variants or (sys.argv[2].split(",") if len(sys.argv) > 2 else list(VARIANTS))
    with LocalController(guardrails=False, time_scale=TIME_SCALE) as ctl:
        for name in variants:
            fn = VARIANTS[name]
            for seed in seeds:
                state, first = {}, None
                if fn is not None and fn != "oracle" and name != "oracle_cool":
                    # warm-up: the watchdog watches the pre-fire ticks too, so it can learn the rack's baseline
                    ctl.post("/simulation/reset", {"seed": seed, "events": True})
                    for _ in range(PRE):
                        fn(ctl, state)      # actions here would be false alarms; counted below
                        ctl.tick(1)
                    ctl.post("/simulate/update", {"sensor_name": f"rack{RACK}-bottom-proximity", "value": 1.0})
                    sent = set()
                    if name in LIVE_BEFORE_IGNITION:
                        for _ in range(LEAD):   # the watchdog sees the person arrive and may act before the fire
                            for n, v in fn(ctl, state):
                                if (n, v) not in sent:
                                    ctl.command(n, v)
                                    sent.add((n, v))
                                    first = first or 0      # 0 = warned before ignition
                            ctl.tick(1)
                    else:
                        if LEAD:
                            ctl.tick(LEAD)
                    ctl.post("/simulation/ignite", {"rack_id": RACK, "cause": "experiment", "electrical": False})
                else:
                    setup_run(ctl, seed)
                    sent = set()
                for t in range(1, TICKS + 1):
                    if fn == "oracle" and t == 1:
                        cmds = [(f"rack{RACK}-alarm", 1), (f"rack{RACK}-evac_light", 1)]
                    elif callable(fn):
                        cmds = fn(ctl, state)
                    else:
                        cmds = []
                    for n, v in cmds:
                        if (n, v) not in sent and not ((n, 1 - v) in sent and v == 0 and False):
                            ctl.command(n, v)
                            sent.add((n, v))
                            first = t if first is None else first
                    ctl.tick(1)
                res = rack3_result(ctl)
                rows.append({"variant": name, "seed": seed, "evac_tick": first, **res})
                print(f"{name:18} seed {seed}: evac at tick {first}, died {res['died']} (tick {res['fatality_tick']}), dose {res['dose']}", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    tag = os.getenv("TAG", "")
    (OUT / f"compare{('-' + tag) if tag else ''}-seeds{seeds[0]}-{seeds[-1]}.json").write_text(json.dumps(rows, indent=1))
    print()
    for name in variants:
        rs = [r for r in rows if r["variant"] == name]
        n = len(rs) or 1
        print(f"{name:18} deaths {sum(r['died'] for r in rs)}/{len(rs)}  mean combined {sum(r.get('combined') or 0 for r in rs) / n:.2f}"
              f"  mean asset {sum(r.get('asset') or 0 for r in rs) / n:.2f}  mean safety {sum(r.get('safety') or 0 for r in rs) / n:.2f}"
              f"  evac ticks {[r['evac_tick'] for r in rs]}")
    return rows


def falsealarm(seeds=None, ticks=300):
    seeds = _seeds(range(1, 6)) if seeds is None else seeds
    """No ignition: how often does the early watchdog turn on alarms anyway (racks x seeds)?"""
    from shield import early, proxy, rules
    rows = []
    with LocalController(guardrails=False, time_scale=TIME_SCALE) as ctl:
        for seed in seeds:
            ctl.post("/simulation/reset", {"seed": seed, "events": False})
            proxy.CONTROLLER_URL = ctl.base_url
            dets, alarms, costly = {r: early.EarlyWarning() for r in range(1, 11)}, set(), set()
            for t in range(ticks):
                bs = proxy.observe_many(range(1, 11), f"Bearer {ctl.token}")
                for r, b in bs.items():
                    if early.watchdog(b, dets[r]):
                        alarms.add(r)
                    if early.fire_evidence(dets[r]):
                        costly.add(r)
                ctl.tick(1)
            rows.append({"seed": seed, "racks_alarmed": sorted(alarms), "racks_fire_evidence": sorted(costly)})
            print(f"seed {seed}: alarms in racks {sorted(alarms)}, fire evidence (would cut power + water) in racks "
                  f"{sorted(costly)} over {ticks} ticks without fire", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"falsealarm-seeds{seeds[0]}-{seeds[-1]}.json").write_text(json.dumps(rows, indent=1))
    return rows


if __name__ == "__main__":
    os.chdir(ROOT)
    cmd = sys.argv[1] if len(sys.argv) > 1 else "compare"
    {"trace": trace, "compare": compare, "falsealarm": falsealarm}[cmd]()
