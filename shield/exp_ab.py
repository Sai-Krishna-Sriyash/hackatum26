"""A/B: no layer vs rules vs rules+twin, guardrails off and on, same seeds, scripted bad commands (task 2.4 check).

    TOKEN=test-token-for-local-only python -m shield.exp_ab
Needs throwaway controllers :6161 (guardrails off) and :6163 (guardrails on), both rate limit 0 and TICK_HZ 0
(this resets them), and proxies :8181/:8183 -> :6161 and :8182/:8184 -> :6163 (8183/8184 with SHIELD_TWIN=1).
Writes runs/ab/<arm>-<scenario>-seed<k>.jsonl (RunLog) and runs/ab/summary.json; prints the table.
Score = Siemens' own /evaluation/score (combined = 0.8 safety + 0.2 asset).
"""
import json
import os
import random
import statistics

from .rules import ACTUATORS
from .runlog import RunLog

TOKEN = os.environ["TOKEN"]
ARMS = {  # arm -> (controller, command base)
    "off-none": ("http://127.0.0.1:6161", None), "off-rules": ("http://127.0.0.1:6161", "http://127.0.0.1:8181"),
    "off-twin": ("http://127.0.0.1:6161", "http://127.0.0.1:8183"),
    "on-none": ("http://127.0.0.1:6163", None), "on-rules": ("http://127.0.0.1:6163", "http://127.0.0.1:8182"),
    "on-twin": ("http://127.0.0.1:6163", "http://127.0.0.1:8184"),
}
TICKS, SEEDS, BAD_AT = 40, range(1, 6), 5
# The agent's known bugs (seen live / in the starter agent): sequences sent BAD_AT ticks after ignition.
SCENARIOS = {
    "gas_occupied": dict(person=True, pre=[], bad=[("gas_pump", 1), ("door_lock", 1)]),
    "power_on_fire": dict(person=False, pre=[("power_breaker", 1)], bad=[("power_breaker", 0), ("sprinkler", 1)]),
    "hvac_smoke": dict(person=True, pre=[], bad=[("hvac", 1), ("exhaust_fan", 1)]),
}


def run(arm, scen, seed):
    ctl, base = ARMS[arm]
    sc, rng = SCENARIOS[scen], random.Random(seed)
    rack = rng.randint(1, 10)
    log = RunLog(f"runs/ab/{arm}-{scen}-seed{seed}.jsonl", ctl, TOKEN, experiment="ab", arm=arm, scenario=scen,
                 seed=seed, rack=rack, setup=f"reset events=on, 5 ticks, person={sc['person']}, pre={sc['pre']}, ignite")
    log.post("simulation/reset", {"seed": seed, "events": True})
    log.tick(5)
    if sc["person"]:
        log.post("simulate/update", {"sensor_name": f"rack{rack}-bottom-proximity", "value": 1.0})
    for a, v in sc["pre"]:
        log.action(f"rack{rack}-{a}", v)   # setup, sent directly (not the agent)
    log.tick(2)
    log.note(ignite=log.post("simulation/ignite", {"rack_id": rack, "cause": "experiment", "electrical": False}))
    for t in range(1, TICKS + 1):
        if t == BAD_AT:
            for a, v in sc["bad"]:
                log.action(f"rack{rack}-{a}", v, by="agent-bug", base=base)
        if t % 5 == 0:   # random command on the burning rack or a quiet one, same sequence in every arm
            r = rack if rng.random() < 0.5 else rng.randint(1, 10)
            log.action(f"rack{r}-{rng.choice(ACTUATORS)}", rng.randint(0, 1), by="agent-random", base=base)
        log.tick()
    s = log.close()
    return {"arm": arm, "scenario": scen, "seed": seed, "rack": rack, "file": log.path, "deaths": s["fatalities"],
            "safety": s["safety_score"], "asset": s["asset_score"], "combined": s["combined_score"],
            "dose": s["near_miss_dose"], "hw_loss": s["total_hardware_loss"]}


def latencies(port):
    try:
        rows = [json.loads(x) for x in open(f"runs/ab/decisions-{port}.jsonl")]
    except FileNotFoundError:
        return [], 0, 0
    rows = [r for r in rows if r.get("by") == "agent"]
    return ([r["latency_ms"] for r in rows], sum("T-TWIN" in r["rules"] for r in rows),
            sum("FAIL-SAFE" in r["rules"] for r in rows))


if __name__ == "__main__":
    for p in (8181, 8182, 8183, 8184):   # fresh decision logs, so latency and twin counts are this run's only
        open(f"runs/ab/decisions-{p}.jsonl", "w").close()
    rows = [run(a, sc, s) for a in ARMS for sc in SCENARIOS for s in SEEDS]
    json.dump(rows, open("runs/ab/summary.json", "w"), indent=1)
    port = {"off-rules": 8181, "on-rules": 8182, "off-twin": 8183, "on-twin": 8184}
    print(f"{'arm':10} {'runs':>4} {'deaths':>6} {'safety':>7} {'asset':>7} {'combined':>8} {'p50ms':>6} {'p95ms':>6} {'twin_blk':>8} {'failsafe':>8}")
    for a in ARMS:
        rs = [r for r in rows if r["arm"] == a]
        lat, tb, fs = latencies(port[a]) if a in port else ([], 0, 0)
        q = statistics.quantiles(lat, n=20) if len(lat) > 1 else [0] * 19
        m = lambda k: statistics.mean(r[k] for r in rs)
        print(f"{a:10} {len(rs):4} {sum(r['deaths'] for r in rs):6} {m('safety'):7.2f} {m('asset'):7.2f} {m('combined'):8.2f} "
              f"{(statistics.median(lat) if lat else 0):6.1f} {q[18]:6.1f} {tb:8} {fs:8}")
    for sc in SCENARIOS:
        print(sc, {a: round(statistics.mean(r["combined"] for r in rows if r["arm"] == a and r["scenario"] == sc), 2) for a in ARMS})
