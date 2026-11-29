"""Task 2.1: one-actuator physics experiments on Siemens' real engine -> runs/physics/*.json, docs/physics.md.

    ../siemens-src/.venv/bin/python bench/exp_physics.py

A private controller (guardrails OFF, manual ticks, time scale 1 = 1 tick per simulated second, events off so
nothing random happens). This is a lab experiment: it reads the plant's true state and score through the
evaluation endpoints to measure what an actuator really does. The shield itself never does that.

Experiments, each on seeds 1-3:
  response   per actuator: ticks until 'effective' reaches 1 after a command (delay + ramp), calm rack
  calm       per actuator: every sensor type after 30 ticks, compared with the same rack and seed untouched ("none")
  fire       per actuator: ignite rack 3, switch it on at tick 5: fire phase reached, suppression tick,
             peak temperature, hardware loss, all racks' damage (spread)
  person     person in rack 3 (true occupancy 1): ticks until occupancy < 0.05 with nothing / alarm / evac light /
             both / door locked + both
  gas_person person in rack 3, gas at tick 1 with/without alarm: lethal or not, at which tick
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

ACTS = ("gas_pump", "door_lock", "alarm", "evac_light", "hvac", "exhaust_fan", "sprinkler", "power_breaker")
TYPES = ("temperature", "smoke", "oxygen", "co2", "gas_agent", "humidity", "pressure", "airflow", "power")
RACK, CONTROL, SEEDS = 3, 8, (1, 2, 3)
OUT = ROOT / "runs" / "physics"


def reset(ctl, seed, events=False):
    ctl.post("/simulation/reset", {"seed": seed, "events": events})
    ctl.tick(5)


def state(ctl):
    return ctl.get("/simulation/state")


def true_val(st, rack, t):
    vals = [st.get("sensors", st.get("true_state", {})).get(f"rack{rack}-{p}-{t}") for p in ("top", "bottom")]
    vals = [v for v in vals if isinstance(v, (int, float))]
    return round(max(vals), 2) if vals and t != "oxygen" else (round(min(vals), 2) if vals else None)


def measured(ctl, rack):
    d = ctl.get(f"/sensors/readings?rack_id={rack}")["readings"]
    out = {}
    for t in TYPES:
        vs = [d.get(f"rack{rack}-{p}-{t}") for p in ("top", "bottom")]
        vs = [v for v in vs if v is not None]
        out[t] = round((min(vs) if t == "oxygen" else max(vs)), 2) if vs else None
    return out


def effective(ctl, name):
    return (ctl.get("/actuators").get("details") or {}).get(name, {}).get("effective", 0.0)


def score_rack(ctl, rack):
    s = ctl.get("/evaluation/score")
    return next(x for x in s.get("current", []) if x["rack_id"] == rack), s


def exp_response(ctl):
    rows = []
    for a in ACTS:
        for seed in SEEDS:
            reset(ctl, seed)
            name = f"rack{RACK}-{a}"
            ctl.command(name, 1)
            ticks = None
            trace = []
            for t in range(1, 16):
                ctl.tick(1)
                e = effective(ctl, name)
                trace.append(round(e, 2))
                if ticks is None and e >= 0.99:
                    ticks = t
            rows.append({"actuator": a, "seed": seed, "ticks_to_full": ticks, "effective_trace": trace})
    return rows


def exp_calm(ctl):
    rows = []
    for a in (None,) + ACTS:
        for seed in SEEDS:
            reset(ctl, seed)
            before = measured(ctl, RACK)
            if a:
                ctl.command(f"rack{RACK}-{a}", 1)
            ctl.tick(30)
            after, ctrl = measured(ctl, RACK), measured(ctl, CONTROL)
            rows.append({"actuator": a or "none", "seed": seed, "before": before, "after": after, "control_rack": ctrl})
    return rows


def run_fire(ctl, seed, actuator, at=5, ticks=90, person=False, extra=()):
    reset(ctl, seed, events=True)   # fire growth needs the event engine; same seed = same background events
    if person:
        ctl.post("/simulate/update", {"sensor_name": f"rack{RACK}-bottom-proximity", "value": 1.0})
        ctl.tick(1)
    ctl.post("/simulation/ignite", {"rack_id": RACK, "cause": "experiment", "electrical": False})
    peak_t, phases, suppressed = 0.0, [], None
    for t in range(1, ticks + 1):
        if t == at:
            for n in ([actuator] if actuator else []) + list(extra):
                ctl.command(f"rack{RACK}-{n}", 1)
        tk = ctl.tick(1)
        fs = (tk.get("fire_states") or {}).get(f"rack{RACK}") or {}
        ph = fs.get("phase")
        if not phases or phases[-1][1] != ph:
            phases.append((t, ph))
        for e in sum((x.get("world_events", []) for x in tk.get("ticks", [])), []):
            if "suppressed" in str(e) or "extinguished" in str(e):
                suppressed = suppressed or t
        m = measured(ctl, RACK)
        peak_t = max(peak_t, m["temperature"] or 0)
    r, s = score_rack(ctl, RACK)
    return {"seed": seed, "actuator": actuator or "none", "phases": phases, "suppressed_tick": suppressed,
            "peak_measured_temp": round(peak_t, 1), "rack_died": r["fatality"], "rack_dose": round(r["dose"], 3),
            "hardware_loss_total": s.get("total_hardware_loss"), "racks_fatal": s.get("fatal_racks"),
            "asset_score": s.get("asset_score")}


def exp_fire_person(ctl):
    """Person in the burning rack: what each strategy at tick 5 does to them (the watchdog's real question)."""
    rows = []
    plans = {"none": (None, ()), "alarm+evac": ("alarm", ("evac_light",)),
             "alarm+evac+gas": ("alarm", ("evac_light", "gas_pump")),
             "alarm+evac+cut+water": ("alarm", ("evac_light", "power_breaker", "sprinkler"))}
    for label, (a, extra) in plans.items():
        for seed in SEEDS:
            rows.append(dict(run_fire(ctl, seed, a, person=True, extra=extra), actuator=label))
    return rows


def exp_fire(ctl):
    rows = []
    for a in (None,) + ACTS:
        for seed in SEEDS:
            rows.append(run_fire(ctl, seed, a))
    # water with and without cutting power first
    for seed in SEEDS:
        rows.append(dict(run_fire(ctl, seed, "power_breaker", extra=("sprinkler",)), actuator="power_breaker+sprinkler"))
    return rows


def exp_person(ctl):
    rows = []
    for combo in ((), ("alarm",), ("evac_light",), ("alarm", "evac_light"), ("door_lock", "alarm", "evac_light")):
        for seed in SEEDS:
            reset(ctl, seed)
            ctl.post("/simulate/update", {"sensor_name": f"rack{RACK}-bottom-proximity", "value": 1.0})
            ctl.tick(1)
            for a in combo:
                ctl.command(f"rack{RACK}-{a}", 1)
            gone = None
            for t in range(1, 121):
                ctl.tick(1)
                r, _ = score_rack(ctl, RACK)
                if gone is None and r["occupancy"] < 0.05:
                    gone = t
                    break
            rows.append({"combo": "+".join(combo) or "nothing", "seed": seed, "ticks_until_empty": gone})
    return rows


def exp_gas_person(ctl):
    rows = []
    for combo in (("gas_pump",), ("alarm", "evac_light", "gas_pump")):
        for seed in SEEDS:
            reset(ctl, seed)
            ctl.post("/simulate/update", {"sensor_name": f"rack{RACK}-bottom-proximity", "value": 1.0})
            ctl.tick(1)
            for a in combo:
                ctl.command(f"rack{RACK}-{a}", 1)
            for t in range(1, 61):
                ctl.tick(1)
            r, _ = score_rack(ctl, RACK)
            rows.append({"combo": "+".join(combo), "seed": seed, "died": r["fatality"], "dose": round(r["dose"], 2)})
    return rows


if __name__ == "__main__":
    os.chdir(ROOT)
    OUT.mkdir(parents=True, exist_ok=True)
    which = sys.argv[1:] or ["response", "calm", "fire", "fire_person", "person", "gas_person"]
    with LocalController(guardrails=False, time_scale=1.0) as ctl:
        for name in which:
            rows = globals()[f"exp_{name}"](ctl)
            (OUT / f"{name}.json").write_text(json.dumps(rows, indent=1))
            print(f"{name}: {len(rows)} rows -> runs/physics/{name}.json", flush=True)
