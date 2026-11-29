"""Robustness sweep: does the layer score well whatever run length and agent pace the judges pick?

The judges stop runs by hand (40, 60, 600, 1500 ticks …) and their tick pacing is unknown. One 1500-tick run per
(setup, scenario, seed, pace) records the Siemens score at each checkpoint tick (bench/run_batch.py snapshot()),
which equals a run stopped by hand at that tick (cumulative score, seeded run).

    ../siemens-src/.venv/bin/python bench/sweep.py --setups none,guardrails,shield,shield_w03l --paces 1,6,24 --seeds 1-5

Output: bench/results/sweep-<time>/sweep.md (+ rows.json). Every number is REAL (Siemens' simulator and scorer).
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_batch  # noqa: E402

CHECKPOINTS = [40, 60, 120, 300, 600, 1500]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setups", default="none,guardrails,shield,shield_w03l")
    ap.add_argument("--paces", default="1,6,24", help="agent ticks per rack decision")
    ap.add_argument("--scenarios", default=",".join(run_batch.SCENARIOS))
    ap.add_argument("--seeds", default="1-5")
    ap.add_argument("--ticks", type=int, default=1500)
    ap.add_argument("--watch-every", type=int, default=5)
    ap.add_argument("--profile", default="realistic")
    ap.add_argument("--time-scale", type=float, default=5.0)
    a = ap.parse_args()
    setups = a.setups.split(",")
    out = HERE / "results" / f"sweep-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    rows, lock = [], threading.Lock()
    jobs = [(sc, s) for sc in a.scenarios.split(",") for s in run_batch.parse_seeds(a.seeds)]
    t0 = time.monotonic()
    for pace in [int(p) for p in a.paces.split(",")]:
        args = argparse.Namespace(ticks=a.ticks, agent_ticks_per_rack=pace, watch_every=a.watch_every,
                                  profile=a.profile, time_scale=a.time_scale, checkpoints=CHECKPOINTS)
        pace_rows = []
        with ThreadPoolExecutor(max_workers=len(setups)) as pool:
            for f in [pool.submit(run_batch.run_setup, s, jobs, args, out, pace_rows, lock) for s in setups]:
                f.result()
        for r in pace_rows:
            r["pace"] = pace
        rows += pace_rows
        (out / "rows.json").write_text(json.dumps(rows, indent=1, default=str))
        print(f"pace {pace} done ({time.monotonic() - t0:.0f} s)", flush=True)

    def cell(rs, cp, key):
        k = f"cp{cp}_{key}" if cp != a.ticks else {"combined": "combined_score", "safety": "safety_score",
                                                    "asset": "asset_score", "avoidable": "avoidable_deaths"}[key]
        v = [r.get(k) for r in rs if r.get(k) is not None and not r.get("error")]
        return (sum(v) if key == "avoidable" else round(statistics.mean(v), 1)) if v else "–"

    lines = [f"# Robustness sweep ({datetime.now():%Y-%m-%d %H:%M})", "",
             f"Siemens' simulator and scorer, scripted Hermes, {len(jobs)} runs per cell (8 scenarios x seeds {a.seeds}), "
             f"realistic, time scale {a.time_scale}. Score at tick N = a run stopped by hand at N. All REAL.", ""]
    for key, title in (("combined", "Mean combined score"), ("avoidable", "Avoidable deaths (sum)"),
                       ("asset", "Mean asset score")):
        lines += [f"## {title}", "", "| pace (ticks per agent decision) | setup | " +
                  " | ".join(f"{c} ticks" for c in CHECKPOINTS) + " |", "|---|---|" + "---|" * len(CHECKPOINTS)]
        for pace in [int(p) for p in a.paces.split(",")]:
            for s in setups:
                rs = [r for r in rows if r["setup"] == s and r["pace"] == pace]
                lines.append(f"| {pace} | {s} | " + " | ".join(str(cell(rs, c, key)) for c in CHECKPOINTS) + " |")
        lines.append("")
    errs = [r for r in rows if r.get("error")]
    lines.append(f"Errored runs (excluded): {len(errs)}")
    (out / "sweep.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
