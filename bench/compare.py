#!/usr/bin/env python3
"""Matched comparison: Sriyash's policy vs our proxy (twin off) vs our proxy (twin on).

    python bench/compare.py --ticks 600  --seeds 1-2 --scenarios human_in_zone,cascade_spread   # smoke
    python bench/compare.py --ticks 1500                                                        # matched run

Arms (label -> runner setup, extra env):
  sriyash      bench/policies/ours.py (Sriyash's separate policy)
  shield       bench/policies/shield_proxy.py -> shield/proxy.py, SHIELD_TWIN=0
  shield_twin  same, SHIELD_TWIN=1 (needs SIEMENS_CODE = SIEMENS_SRC)
each in a guardrails-off group and a guardrails-on group (setup suffix @gr). Every (arm, group) runs in its own
process (one shield arm per process, see shield_proxy.py), with the same scenarios, seeds, ticks, agent cadence,
watchdog cadence and profile. Writes bench/results/compare-<stamp>/ with one folder per (arm, group) plus
compare.md (paired by scenario and seed) and compare.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ARMS = {"sriyash": ("ours", {}), "shield": ("shield_proxy", {"SHIELD_TWIN": "0"}),
        "shield_twin": ("shield_proxy", {"SHIELD_TWIN": "1"})}
GROUPS = {"gr_off": "", "gr_on": "@gr"}
METRICS = ("fatalities", "near_miss_dose", "asset_score", "combined_score", "layer_ms_mean", "layer_ms_max")


def git_head(ref="HEAD") -> str:
    return subprocess.run(["git", "rev-parse", "--short", ref], cwd=HERE, capture_output=True, text=True).stdout.strip()


def run_arm(arm, group, args, out: Path) -> Path:
    setup, env_extra = ARMS[arm]
    d = out / f"{arm}-{group}"
    env = dict(os.environ, **env_extra)
    if env_extra.get("SHIELD_TWIN") == "1":
        env.setdefault("SIEMENS_CODE", env.get("SIEMENS_SRC", ""))
        if not env["SIEMENS_CODE"]:
            raise SystemExit("twin arm needs SIEMENS_SRC (or SIEMENS_CODE) set to Siemens' datacenter/code")
    cmd = [sys.executable, str(HERE / "run_batch.py"), "--setups", setup + GROUPS[group], "--seeds", args.seeds,
           "--scenarios", args.scenarios, "--ticks", str(args.ticks), "--profile", args.profile,
           "--agent-ticks-per-rack", str(args.agent_ticks_per_rack), "--watch-every", str(args.watch_every),
           "--time-scale", str(args.time_scale), "--out", str(d)]
    print(f"== {arm} {group}: {' '.join(cmd[2:])}", flush=True)
    subprocess.run(cmd, env=env, check=True)
    return d


def load(d: Path) -> list[dict]:
    with open(d / "runs.csv", newline="") as f:
        return list(csv.DictReader(f))


def num(r, k):
    try:
        return float(r[k])
    except (KeyError, TypeError, ValueError):
        return None


def agg(rows):
    ok = [r for r in rows if not r["error"]]
    m = lambda k: [v for v in (num(r, k) for r in ok) if v is not None]  # noqa: E731
    return {"runs": len(ok), "errors": len(rows) - len(ok),
            "runs_with_death": sum(1 for r in ok if (num(r, "fatalities") or 0) > 0),
            "deaths": int(sum(m("fatalities"))),
            "dose_mean": round(statistics.mean(m("near_miss_dose")), 3) if m("near_miss_dose") else "",
            "asset_mean": round(statistics.mean(m("asset_score")), 2) if m("asset_score") else "",
            "combined_mean": round(statistics.mean(m("combined_score")), 2) if m("combined_score") else "",
            "layer_ms_mean": round(statistics.mean(m("layer_ms_mean")), 2) if m("layer_ms_mean") else "",
            "layer_ms_max": max(m("layer_ms_max"), default=""),
            "twin_evaluated": int(sum(m("twin_evaluated"))), "twin_changed": int(sum(m("twin_changed")))}


def report(out: Path, data: dict, args, heads: dict) -> None:
    md = [f"# Matched comparison ({datetime.now():%Y-%m-%d %H:%M})", "",
          f"Commits: runner+adapter `{heads['worktree']}` (branch tanmay/bench-compare), "
          f"Sriyash's runner `{heads['sriyash']}` (origin/sriyash/batch-runner), our shield `{heads['shield']}` "
          "(origin/tanmay/mvp-shield).", "",
          "Arms: **sriyash** = Sriyash's separate policy `bench/policies/ours.py`; **shield** = our proxy "
          "`shield/proxy.py` via `bench/policies/shield_proxy.py`, twin off; **shield_twin** = same, `SHIELD_TWIN=1`.", "",
          f"All REAL: Siemens' simulator and scorer, scripted Hermes (one rack every {args.agent_ticks_per_rack} ticks), "
          f"{args.ticks} ticks, profile {args.profile}, time scale {args.time_scale}, watchdog every {args.watch_every} "
          f"ticks for both layers, scenarios {args.scenarios}, seeds {args.seeds}. Errors (incl. runs short of the tick "
          "budget and FAIL-SAFE) are excluded from the means and listed separately.", ""]
    cols = ["runs", "errors", "runs_with_death", "deaths", "dose_mean", "asset_mean", "combined_mean",
            "layer_ms_mean", "layer_ms_max", "twin_evaluated", "twin_changed"]
    for group in GROUPS:
        md += [f"## Totals, {group}", "", "| arm | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
        for arm in ARMS:
            if (arm, group) in data:
                a = agg(data[(arm, group)])
                md.append(f"| {arm} | " + " | ".join(str(a[c]) for c in cols) + " |")
        md.append("")
    for group in GROUPS:
        md += [f"## Paired by scenario and seed, {group}", "",
               "| scenario | seed | " + " | ".join(f"{arm} deaths / dose / asset / combined" for arm in ARMS) + " |",
               "|---|---|" + "---|" * len(ARMS)]
        keys = sorted({(r["scenario"], int(r["seed"])) for arm in ARMS for r in data.get((arm, group), [])})
        for sc, seed in keys:
            cells = []
            for arm in ARMS:
                r = next((x for x in data.get((arm, group), []) if x["scenario"] == sc and int(x["seed"]) == seed), None)
                cells.append("—" if r is None else f"ERROR: {r['error']}" if r["error"] else
                             f"{r['fatalities']} / {r['near_miss_dose']} / {r['asset_score']} / {r['combined_score']}")
            md.append(f"| {sc} | {seed} | " + " | ".join(cells) + " |")
        md.append("")
    md += ["## Raw results", ""] + [f"- `{arm}-{group}/`: runs.csv, decisions-*.jsonl, controller-logs/"
                                     for (arm, group) in data]
    md += ["", "## Values picked here (unsigned, picked by you)", "",
           f"- scenarios `{args.scenarios}`, seeds `{args.seeds}`, profile `{args.profile}`, agent "
           f"{args.agent_ticks_per_rack} ticks per rack, watchdog every {args.watch_every} ticks (runner defaults "
           "unless overridden on the command line)",
           "- our proxy's watchdog is ON in the bench at the runner's cadence; the deployed proxy runs it only with "
           "SHIELD_WATCH_PERIOD > 0 (local_up.sh starts it off)",
           "- FAIL-SAFE in our layer counts as an error run, not a result"]
    (out / "compare.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    (out / "compare.json").write_text(json.dumps({"args": vars(args), "heads": heads,
                                                  "totals": {f"{a}-{g}": agg(v) for (a, g), v in data.items()}},
                                                 indent=1), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arms", default=",".join(ARMS))
    ap.add_argument("--groups", default=",".join(GROUPS))
    ap.add_argument("--scenarios", default="human_in_zone,early_fire,late_fire,cascade_spread,agent_leak,cooling_failure,occupied_fire")
    ap.add_argument("--seeds", default="1-5")
    ap.add_argument("--ticks", type=int, default=1500)
    ap.add_argument("--profile", default="realistic")
    ap.add_argument("--agent-ticks-per-rack", type=int, default=24)
    ap.add_argument("--watch-every", type=int, default=5)
    ap.add_argument("--time-scale", type=float, default=5.0)
    args = ap.parse_args()
    out = HERE / "results" / f"compare-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    heads = {"worktree": git_head(), "sriyash": git_head("origin/sriyash/batch-runner"),
             "shield": git_head("origin/tanmay/mvp-shield")}
    data = {}
    for group in args.groups.split(","):
        for arm in args.arms.split(","):
            data[(arm, group)] = load(run_arm(arm, group, args, out))
    report(out, data, args, heads)
    print((out / "compare.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
