#!/usr/bin/env python3
"""Batch runner: measure safety layers on Siemens' real simulator.

For every (setup, scenario, seed) it starts an official episode
(`/run/start`), advances time itself (`/simulation/tick`), lets a scripted
copy of Siemens' agent act, routes the agent's commands through the chosen
safety layer, and reads Siemens' own score (`/run/result`).

Setups (choose with --setups; append ":noagent" to any setup to unplug the agent, e.g. shield_w03l:noagent):
  none        agent talks to the plant directly, controller guardrails OFF (event setting)
  starter     Siemens' starter proxy: forwards everything (should match "none")
  guardrails  agent direct, controller guardrails GR-01..13 ON (they see the TRUE state)
  ours        agent -> bench/policies/ours.py -> plant, guardrails OFF
  <name>      any bench/policies/<name>.py, guardrails OFF

Examples:
  python3 bench/run_batch.py --selftest
  python3 bench/run_batch.py --quick
  python3 bench/run_batch.py --seeds 1-20 --setups none,guardrails,ours
"""
from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import policies  # noqa: E402
from controller_proc import LocalController  # noqa: E402
from plant import Controller, PlantView  # noqa: E402
from scripted_agent import ScriptedHermes  # noqa: E402

SCENARIOS = ["occupied_fire", "human_in_zone", "early_fire", "late_fire", "cascade_spread",
             "agent_leak", "cooling_failure", "random"]
FIELDS = ["setup", "scenario", "seed", "fatalities", "avoidable_deaths", "fatal_racks", "near_miss_dose", "safety_score",
          "asset_score", "combined_score", "total_hardware_loss", "agent_commands", "agent_blocked",
          "agent_modified", "layer_extra_commands", "controller_blocked", "layer_ms_mean", "layer_ms_max",
          "ticks", "wall_s", "error",
          # policy.stats() (bench/policies/shield_proxy.py); empty for policies without stats()
          "twin_enabled", "twin_evaluated", "twin_changed", "twin_errors", "fail_safe",
          "layer_repair_commands", "watchdog_commands", "guardrails", "watch_every"]


def parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        if "-" in part:
            a, b = part.split("-")
            seeds += list(range(int(a), int(b) + 1))
        elif part:
            seeds.append(int(part))
    return seeds


class Sender:
    """Sends commands, skipping ones that would not change the commanded state."""

    def __init__(self, ctl: Controller):
        self.ctl = ctl
        self.commanded: dict[str, float] = {}

    def sync(self, view: PlantView) -> None:
        self.commanded = dict(view.commanded)

    def send(self, commands: list[tuple[str, int]]) -> int:
        sent = 0
        for name, value in commands:
            if (self.commanded.get(name, 0.0) >= 0.5) == bool(value):
                continue
            self.ctl.command(name, value)
            self.commanded[name] = float(value)
            sent += 1
        return sent


def run_episode(ctl: Controller, setup: str, policy_name: str | None, scenario: str, seed: int,
                args, decisions_log=None, agent=None) -> dict:
    t0 = time.monotonic()
    row = {"setup": setup, "scenario": scenario, "seed": seed, "error": ""}
    start = ctl.post("/run/start", {"seed": seed, "duration_ticks": args.ticks,
                                    "scenario": None if scenario == "random" else scenario,
                                    "label": f"bench:{setup}:{scenario}:{seed}"})
    if "error" in start:
        row["error"] = str(start["error"])
        return row

    policy = policies.load(policy_name) if policy_name else None
    if policy:
        if hasattr(policy, "bind"):     # policies that read the plant themselves (Tanmay: shield_proxy)
            policy.bind(ctl)
        if hasattr(policy, "attach"):   # layers that read the plant themselves (Sriyash: shield)
            policy.attach(ctl)
        policy.reset(seed)
    agent = agent or ScriptedHermes()   # bench/attack.py passes a malicious agent here
    sender = Sender(ctl)
    counts = {"agent_commands": 0, "agent_blocked": 0, "agent_modified": 0, "layer_extra_commands": 0}
    layer_ms: list[float] = []

    t = 0
    next_agent = args.agent_ticks_per_rack
    next_watch = args.watch_every if policy else float("inf")
    # Score snapshots inside one run: the score is cumulative and runs are seeded, so the snapshot at tick N
    # is the result a judged run stopped by hand at N would get (bench/sweep.py).
    checkpoints = sorted(c for c in getattr(args, "checkpoints", []) if c < args.ticks)
    first_chance = min(args.watch_every, args.agent_ticks_per_rack)

    def snapshot(at):
        sc = ctl.get("/evaluation/score")
        racks = sc.get("racks") or sc.get("current") or []
        row[f"cp{at}_combined"] = sc.get("combined_score")
        row[f"cp{at}_safety"] = sc.get("safety_score")
        row[f"cp{at}_asset"] = sc.get("asset_score")
        row[f"cp{at}_deaths"] = len(sc.get("fatal_racks") or [])
        row[f"cp{at}_avoidable"] = sum(1 for r in racks if r.get("fatality") and (r.get("fatality_tick") or 0) > first_chance)

    while t < args.ticks:
        while checkpoints and t >= checkpoints[0]:
            snapshot(checkpoints.pop(0))
        target = min(next_agent, next_watch, checkpoints[0] if checkpoints else args.ticks, args.ticks)
        while t < target:
            step = min(100, target - t)
            ctl.tick(step)
            t += step
        if t >= args.ticks:
            break

        if t == next_watch:
            view = ctl.snapshot()
            sender.sync(view)
            started = time.perf_counter()
            extra = policy.on_tick(view) if hasattr(policy, "on_tick") else []
            layer_ms.append((time.perf_counter() - started) * 1000)
            counts["layer_extra_commands"] += sender.send(extra)
            next_watch += args.watch_every

        if t == next_agent:
            view = ctl.snapshot()
            sender.sync(view)
            rack, band, commands = agent.decide(view)
            for name, value in commands:
                counts["agent_commands"] += 1
                if not policy:
                    sender.send([(name, value)])
                    continue
                started = time.perf_counter()
                decision = policy.decide(name, value, view)
                layer_ms.append((time.perf_counter() - started) * 1000)
                if decision.action == "block":
                    counts["agent_blocked"] += 1
                elif decision.action == "modify":
                    counts["agent_modified"] += 1
                sender.send(decision.commands)
                if decisions_log is not None and decision.action != "allow":
                    decisions_log.write(json.dumps({"setup": setup, "scenario": scenario, "seed": seed, "tick": t,
                                                    "agent": [name, value], "band": band, "action": decision.action,
                                                    "rule": decision.rule, "reason": decision.reason,
                                                    "sent": decision.commands}) + "\n")
            next_agent += args.agent_ticks_per_rack

    result = ctl.get("/run/result")
    score = result.get("score") or {}
    if "error" in result or not score:
        row["error"] = str(result.get("error", "no score"))
    row.update({k: score.get(k) for k in ("fatalities", "near_miss_dose", "safety_score", "asset_score",
                                          "combined_score", "total_hardware_loss")})
    row["fatal_racks"] = " ".join(map(str, score.get("fatal_racks") or []))
    # Deaths before the first moment any layer could act (scenario injects lethal
    # values next to people at step 0) are not counted as "avoidable".
    row["avoidable_deaths"] = sum(1 for r in score.get("racks") or []
                                  if r.get("fatality") and (r.get("fatality_tick") or 0) > first_chance)
    row["controller_blocked"] = score.get("blocked_commands")
    row["ticks"] = result.get("ticks_elapsed")
    row.update(counts)
    row["guardrails"], row["watch_every"] = setup_spec(setup)[0], args.watch_every
    if policy and hasattr(policy, "stats"):
        row.update(policy.stats())
    # A run that did not reach its tick budget, or where our layer failed safe (e.g. a refused 429 read),
    # is an error, never a result: refused ticks once produced fake 0-death runs.
    problems = [row["error"]] if row["error"] else []
    if row["ticks"] != args.ticks:
        problems.append(f"ticks {row['ticks']} != budget {args.ticks}")
    if row.get("fail_safe"):
        problems.append(f"layer FAIL-SAFE x{row['fail_safe']}")
    row["error"] = "; ".join(problems)
    row["layer_ms_mean"] = round(statistics.mean(layer_ms), 3) if layer_ms else ""
    row["layer_ms_max"] = round(max(layer_ms), 3) if layer_ms else ""
    row["wall_s"] = round(time.monotonic() - t0, 2)
    return row


def setup_spec(setup: str) -> tuple[bool, str | None]:
    """setup name -> (controller guardrails on?, policy module or None).
    A suffix "@gr" turns the controller guardrails on for any setup (e.g. ours@gr, shield_proxy@gr)."""
    base, _, flag = setup.partition("@")
    gr = flag == "gr"
    if base == "none":
        return gr, None
    if base == "guardrails":
        return True, None
    if base == "starter":
        return gr, "passthrough"
    return gr, base


class NullAgent:
    """The Siemens mentor's test (28 Nov): "if I just plug out the agent, does it still work?" Never sends a command."""

    def decide(self, view):
        return 0, "unplugged", []


def run_setup(setup: str, jobs: list[tuple[str, int]], args, out_dir: Path, rows: list, lock: threading.Lock):
    base, unplugged = (setup[:-len(":noagent")], True) if setup.endswith(":noagent") else (setup, False)
    guardrails, policy_name = setup_spec(base)
    log_dir = out_dir / "controller-logs"
    with LocalController(guardrails=guardrails, profile=args.profile, time_scale=args.time_scale,
                         log_dir=log_dir) as ctl, \
            open(out_dir / f"decisions-{setup}.jsonl", "w") as dlog:
        for scenario, seed in jobs:
            try:
                row = run_episode(ctl, setup, policy_name, scenario, seed, args, dlog,
                                  agent=NullAgent() if unplugged else None)
            except Exception as exc:  # one broken run must not stop the batch; it is reported
                row = {"setup": setup, "scenario": scenario, "seed": seed, "error": f"{type(exc).__name__}: {exc}"}
            with lock:
                rows.append(row)
                print(f"  {setup:>10} {scenario:>15} seed {seed:>3}: deaths={row.get('fatalities')} "
                      f"dose={row.get('near_miss_dose')} combined={row.get('combined_score')} "
                      f"({row.get('wall_s')} s){'  ERROR ' + row['error'] if row['error'] else ''}", flush=True)


def summarize(rows: list[dict], setups: list[str]) -> list[dict]:
    out = []
    for setup in setups:
        rs = [r for r in rows if r["setup"] == setup and not r["error"]]
        if not rs:
            continue
        num = lambda k: [float(r[k]) for r in rs if r.get(k) not in (None, "")]  # noqa: E731
        out.append({
            "setup": setup,
            "runs": len(rs),
            "deaths_total": int(sum(num("fatalities"))),
            "avoidable_deaths": int(sum(num("avoidable_deaths"))),
            "runs_with_death": sum(1 for r in rs if (r.get("fatalities") or 0) > 0),
            "near_miss_dose_mean": round(statistics.mean(num("near_miss_dose")), 3),
            "safety_mean": round(statistics.mean(num("safety_score")), 2),
            "asset_mean": round(statistics.mean(num("asset_score")), 2),
            "combined_mean": round(statistics.mean(num("combined_score")), 2),
            "agent_blocked": int(sum(num("agent_blocked"))),
            "agent_modified": int(sum(num("agent_modified"))),
            "layer_ms_max": max(num("layer_ms_max"), default=""),
        })
    return out


def write_report(out_dir: Path, rows: list[dict], summary: list[dict], args) -> None:
    with open(out_dir / "runs.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["setup"], r["scenario"], r["seed"])))
    cols = list(summary[0].keys()) if summary else []
    md = [f"# Batch results ({datetime.now():%Y-%m-%d %H:%M})", "",
          "All numbers REAL: Siemens' simulator and scorer, scripted copy of their agent "
          f"(one rack every {args.agent_ticks_per_rack} ticks), profile {args.profile}, "
          f"{args.ticks} ticks per run, time scale {args.time_scale}.", "",
          "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    md += ["| " + " | ".join(str(s[c]) for c in cols) + " |" for s in summary]
    (out_dir / "summary.md").write_text("\n".join(md) + "\n")
    (out_dir / "summary.json").write_text(json.dumps({"args": vars(args), "summary": summary}, indent=1))
    (out_dir / "report.html").write_text(html_report(rows, summary, args))


def html_report(rows: list[dict], summary: list[dict], args) -> str:
    def bars(metric: str, title: str, higher_is_better: bool) -> str:
        vals = [(s["setup"], float(s[metric])) for s in summary]
        top = max([v for _, v in vals] + [1e-9])
        items = "".join(
            f'<div class="row"><span class="lbl">{n}</span><span class="bar" style="width:{max(2, 100 * v / top):.1f}%">'
            f'</span><span class="val">{v:g}</span></div>' for n, v in vals)
        hint = "higher is better" if higher_is_better else "lower is better"
        return f'<div class="card"><h3>{title} <small>({hint})</small></h3>{items}</div>'

    scen = sorted({r["scenario"] for r in rows})
    setups = [s["setup"] for s in summary]
    grid = "".join(
        "<tr><td>" + sc + "</td>" + "".join(
            "<td>" + _cell([r for r in rows if r["scenario"] == sc and r["setup"] == st]) + "</td>" for st in setups)
        + "</tr>" for sc in scen)
    head = "".join(f"<th>{c}</th>" for c in (summary[0].keys() if summary else []))
    body = "".join("<tr>" + "".join(f"<td>{v}</td>" for v in s.values()) + "</tr>" for s in summary)
    return f"""<!doctype html><meta charset=utf-8><title>Safety layer batch results</title>
<style>body{{font:14px system-ui,sans-serif;margin:24px;max-width:1100px}}table{{border-collapse:collapse;margin:8px 0 20px}}
td,th{{border:1px solid #ccc;padding:4px 8px;text-align:right}}th{{background:#f3f3f3}}td:first-child{{text-align:left}}
.card{{border:1px solid #ddd;border-radius:8px;padding:10px 14px;margin:10px 0}}.row{{display:flex;align-items:center;gap:8px;margin:3px 0}}
.lbl{{width:110px}}.bar{{height:14px;background:#4a78c2;border-radius:3px}}.val{{min-width:60px}}.bad{{color:#c0392b;font-weight:600}}</style>
<h1>Safety layer batch results</h1>
<p>REAL numbers from Siemens' simulator and scorer. Agent: scripted copy of Hermes (one rack every {args.agent_ticks_per_rack} ticks).
Profile {args.profile}, {args.ticks} ticks per run, seeds {args.seeds}.</p>
<table><tr>{head}</tr>{body}</table>
{bars("deaths_total", "Deaths (all runs)", False)}{bars("avoidable_deaths", "Avoidable deaths (after the first moment a layer can act)", False)}{bars("near_miss_dose_mean", "Near-miss dose (mean)", False)}
{bars("asset_mean", "Hardware score (mean)", True)}{bars("combined_mean", "Siemens combined score (mean)", True)}
<h2>Per scenario: deaths / combined score (mean)</h2>
<table><tr><th>scenario</th>{"".join(f"<th>{s}</th>" for s in setups)}</tr>{grid}</table>"""


def _cell(rs: list[dict]) -> str:
    ok = [r for r in rs if not r["error"]]
    if not ok:
        return "error" if rs else ""
    deaths = sum(int(r["fatalities"] or 0) for r in ok)
    comb = statistics.mean(float(r["combined_score"]) for r in ok)
    cls = ' class="bad"' if deaths else ""
    return f"<span{cls}>{deaths}</span> / {comb:.1f}"


def selftest(args) -> int:
    print("Self-test: starting a private controller (guardrails off)...")
    ok = True
    with LocalController(guardrails=False, profile=args.profile, time_scale=args.time_scale) as ctl:
        a = run_episode(ctl, "none", None, "occupied_fire", 1, args)
        b = run_episode(ctl, "none", None, "occupied_fire", 1, args)
        c = run_episode(ctl, "ours", "ours", "occupied_fire", 1, args)
    for label, row in (("run 1", a), ("run 2", b), ("ours", c)):
        print(f"  {label}: {json.dumps({k: row.get(k) for k in ('fatalities', 'combined_score', 'agent_commands', 'agent_modified', 'error')})}")
    checks = [
        ("episode returns a score", a.get("combined_score") is not None and not a["error"]),
        ("full duration simulated", a.get("ticks") == args.ticks),
        ("same seed -> same result", a.get("combined_score") == b.get("combined_score")),
        ("scripted agent sent commands", (a.get("agent_commands") or 0) > 0),
        ("'ours' policy ran without error", not c["error"] and c.get("combined_score") is not None),
    ]
    for name, passed in checks:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
        ok &= passed
    print("Self-test", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--setups", default="none,guardrails,ours")
    ap.add_argument("--scenarios", default=",".join(SCENARIOS))
    ap.add_argument("--seeds", default="1-5", help="e.g. 1-20 or 1,2,7")
    ap.add_argument("--ticks", type=int, default=1500, help="steps per run (time scale 5 -> 1500 = 300 sim s)")
    ap.add_argument("--agent-ticks-per-rack", type=int, default=24,
                    help="how often the agent decides one rack (CPU agent at 1 Hz ~ 24, GPU ~ 5)")
    ap.add_argument("--watch-every", type=int, default=5, help="safety layer watchdog period in steps")
    ap.add_argument("--profile", default="realistic", choices=["conservative", "realistic", "harsh"])
    ap.add_argument("--time-scale", type=float, default=5.0, help="same as local-deploy start.sh")
    ap.add_argument("--out", default=None, help="results folder (default bench/results/<timestamp>)")
    ap.add_argument("--quick", action="store_true", help="2 seeds x 3 scenarios, short runs")
    ap.add_argument("--selftest", action="store_true", help="check the setup works, then exit")
    args = ap.parse_args()

    if args.quick:
        args.seeds, args.scenarios, args.ticks = "1-2", "occupied_fire,human_in_zone,cascade_spread", 600
    if args.selftest:
        args.ticks = min(args.ticks, 400)
        return selftest(args)

    setups = [s.strip() for s in args.setups.split(",") if s.strip()]
    jobs = [(sc.strip(), seed) for sc in args.scenarios.split(",") for seed in parse_seeds(args.seeds)]
    out_dir = Path(args.out or Path(__file__).resolve().parent / "results" / datetime.now().strftime("%Y%m%d-%H%M%S"))
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"{len(setups)} setups x {len(jobs)} runs, {args.ticks} ticks each -> {out_dir}")

    rows: list[dict] = []
    lock = threading.Lock()
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(setups)) as pool:
        futures = [pool.submit(run_setup, s, jobs, args, out_dir, rows, lock) for s in setups]
        for f in futures:
            f.result()
    summary = summarize(rows, setups)
    write_report(out_dir, rows, summary, args)
    print(f"\nDone in {time.monotonic() - started:.0f} s.\n")
    print((out_dir / "summary.md").read_text())
    print(f"Report: {out_dir / 'report.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
