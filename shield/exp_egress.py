"""Experiment: one person in rack 3, a natural fire there. Does turning on alarm + evac_light early save them?

    CONTROLLER_URL=http://127.0.0.1:6161 TOKEN=... python -m shield.exp_egress
Needs a throwaway controller with CONTROLLER_RATE_LIMIT_PER_MIN=0 and SIMULATION_TICK_HZ=0 (it resets it).
Writes runs/egress/<config>-seed<k>.jsonl and runs/egress/summary.json. Question for the watchdog (task 2.7).
"""
import json
import os

from .runlog import RunLog

import requests

C, TOKEN = os.environ["CONTROLLER_URL"], os.environ["TOKEN"]
P = os.getenv("PROXY_URL")  # our proxy; enables the "watchdog" config (one watchdog pass per tick)
RACK, TICKS, SEEDS = 3, 120, range(1, 6)
CONFIGS = {"no_action": None, "evac_tick1": 1, "evac_tick10": 10, "evac_tick30": 30, "evac_tick60": 60}
if P:
    CONFIGS["watchdog"] = "watchdog"


def run(config, evac_at, seed):
    log = RunLog(f"runs/egress/{config}-seed{seed}.jsonl", C, TOKEN, experiment="egress", config=config, seed=seed,
                 setup=f"reset events=on, 12 ticks, proximity rack{RACK}-bottom=1.0, 3 ticks, ignite rack{RACK}")
    log.post("simulation/reset", {"seed": seed, "events": True})
    log.post("simulation/tick", {"steps": 12})
    log.post("simulate/update", {"sensor_name": f"rack{RACK}-bottom-proximity", "value": 1.0})
    log.post("simulation/tick", {"steps": 3})
    log.note(ignite=log.post("simulation/ignite", {"rack_id": RACK, "cause": "experiment", "electrical": False}))
    for t in range(1, TICKS + 1):
        if evac_at == "watchdog":
            for a in requests.post(f"{P}/shield/watch", headers=log.h, timeout=30).json():
                if a.get("rules") == ["W-01"]:
                    log._w({"kind": "action", "tick": log.n, "t": a["t"], "by": "watchdog", "name": a["name"],
                            "value": a["value"], "reply": {"status": a["reply_status"], "reason": a["reason"]}})
        elif t == evac_at:
            for a in ("alarm", "evac_light"):
                log.action(f"rack{RACK}-{a}", 1)
        log.tick()
    s = log.close()
    r = next(x for x in s["racks"] if x["rack_id"] == RACK)
    return {"config": config, "seed": seed, "file": log.path, "rack_died": r["fatality"], "fatality_tick": r["fatality_tick"],
            "rack_dose": round(r["dose"], 3), "all_fatal_racks": s["fatal_racks"]}


if __name__ == "__main__":
    rows = [run(c, e, s) for c, e in CONFIGS.items() for s in SEEDS]
    json.dump(rows, open("runs/egress/summary.json", "w"), indent=1)
    for c in CONFIGS:
        rs = [r for r in rows if r["config"] == c]
        print(f"{c:12} rack{RACK} deaths {sum(r['rack_died'] for r in rs)}/{len(rs)}  "
              f"fatality ticks {[r['fatality_tick'] for r in rs]}  doses {[r['rack_dose'] for r in rs]}")
