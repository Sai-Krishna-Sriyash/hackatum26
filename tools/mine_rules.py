"""Past runs -> candidate refusal rules (task 2.13.3). Offline, for human review only; never changes shield/.

    BENCH_LOG_ALLOWS=1 python bench/sweep.py ...        (audit mode: decision lines + one "result" line per episode)
    python -m tools.mine_rules [--window N] [--hw-loss X] [--top K] <out>/decisions-*.jsonl

For every command that reached the plant (result line, status in REACHED) it builds the rack's condition at that tick:
the agent's band (decision line for the same rack and tick, else "unknown") and whether alarm and evac_light were on
(from earlier reached commands on the same rack). Candidate rule = condition -> refuse actuator=value.
Harm = a death on that rack with fatality_tick in (t, t+WINDOW], or the rack's final hardware_loss >= HW_LOSS.
A death at tick 0 is "at start" and never counts. support = episodes where an instance preceded harm;
counter = episodes where it occurred and no instance preceded harm. Precedes, does not prove cause.

UNSIGNED values (picked by Claude, refine 2.13.3):
  WINDOW = 30 ticks          how long after a command a death still counts as following it
  HW_LOSS = 0.5              final hardware_loss at or above this counts as harm
  TOP = 10                   rows printed by default
  REACHED = applied/modified/ok   statuses that mean the plant took the command (same as death_audit.REACHED)
  SAFETY_AIDS_ON = alarm=1, evac_light=1   never emitted: these follow fire onset (switching them OFF stays minable)
  min support = 1            a rule that never preceded harm is not a candidate
"""
import argparse
import json
import sys
from collections import defaultdict

WINDOW, HW_LOSS, TOP = 30, 0.5, 10
REACHED = ("applied", "modified", "ok")
SAFETY_AIDS_ON = {("alarm", 1), ("evac_light", 1)}   # switched on after fire onset; never a refusal candidate
DISCLAIMER = "Precedes, does not prove cause. Human review only; nothing here changes shield/."


def _rack(actuator):
    head, _, kind = str(actuator).partition("-")
    return (int(head[4:]) if head[4:].isdigit() else head), kind


def mine(lines, window=WINDOW, hw_loss=HW_LOSS) -> list[dict]:
    # ponytail: decision lines carry no pace, so each is claimed by the next result line with the same
    # (setup, scenario, seed); breaks only if one file interleaves two paces of the same episode.
    pending = defaultdict(list)
    stats = defaultdict(lambda: {"support": set(), "counter": set()})
    for ln in lines:
        if not isinstance(ln, dict):
            continue
        key3 = (ln.get("setup"), ln.get("scenario"), ln.get("seed"))
        if ln.get("kind") != "result":
            if "agent" in ln:
                pending[key3].append(ln)
            continue
        ep = key3 + (ln.get("pace"),)
        band = {}
        for d in pending.pop(key3, []):
            band.setdefault((_rack(d["agent"][0])[0], d.get("tick") or 0), d.get("band") or "unknown")
        racks = {rk.get("rack_id"): rk for rk in ln.get("racks") or []}
        on = defaultdict(dict)                       # rack -> {"alarm": bool, "evac_light": bool}
        harmed = defaultdict(bool)                   # rule -> any instance in this episode preceded harm
        cmds = sorted((c for c in ln.get("commands") or [] if c.get("status") in REACHED),
                      key=lambda c: c.get("tick") or 0)
        for c in cmds:
            t = c.get("tick") or 0
            rack, kind = _rack(c.get("actuator"))
            value = int(round(c.get("requested") or 0))
            cond = (band.get((rack, t), "unknown"), on[rack].get("alarm", False), on[rack].get("evac_light", False))
            rk = racks.get(rack) or {}
            ft = rk.get("fatality_tick")
            died = bool(rk.get("fatality")) and bool(ft) and t < ft <= t + window     # ft 0 = at start, never harm
            rule = (cond, (kind, value))
            harmed[rule] |= died or (rk.get("hardware_loss") or 0) >= hw_loss
            if kind in ("alarm", "evac_light"):
                on[rack][kind] = value >= 1
        for rule, h in harmed.items():
            stats[rule]["support" if h else "counter"].add(ep)
    out = [{"condition": cond, "refuse": refuse, "support": len(s["support"]), "counter": len(s["counter"]),
            "examples": [_ep(e) for e in sorted(s["support"] or s["counter"], key=str)[:2]]}
           for (cond, refuse), s in stats.items() if s["support"] and refuse not in SAFETY_AIDS_ON]
    return sorted(out, key=lambda r: (-r["support"], r["counter"], str(r["condition"]), str(r["refuse"])))


def _ep(e):
    return f"{e[0]}/{e[1]} seed={e[2]} pace={e[3]}"


def _cond(c):
    return f"band={c[0]}, alarm {'on' if c[1] else 'off'}, evac {'on' if c[2] else 'off'}"


def table(rows, top=TOP) -> str:
    out = [DISCLAIMER, "", "| rank | condition | refuse | support | counter-examples | example episode(s) |",
           "|---|---|---|---|---|---|"]
    if not rows:
        return "\n".join([DISCLAIMER, "", "No candidate with support >= 1."])
    for i, r in enumerate(rows[:top], 1):
        out.append(f"| {i} | {_cond(r['condition'])} | {r['refuse'][0]}={r['refuse'][1]} | {r['support']} | "
                   f"{r['counter']} | {'; '.join(r['examples'])} |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.mine_rules", description=DISCLAIMER)
    ap.add_argument("--window", type=int, default=WINDOW)
    ap.add_argument("--hw-loss", type=float, default=HW_LOSS)
    ap.add_argument("--top", type=int, default=TOP)
    ap.add_argument("files", nargs="*")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    if not a.files:
        ap.print_usage()
        return 2
    lines = []
    for p in a.files:
        with open(p, encoding="utf-8") as f:
            for raw in f:
                try:
                    lines.append(json.loads(raw))
                except ValueError:
                    pass
    if not any(isinstance(x, dict) and x.get("kind") == "result" for x in lines):
        print("no result lines: rerun the batch with BENCH_LOG_ALLOWS=1")
        return 2
    print(table(mine(lines, a.window, a.hw_loss), a.top))
    return 0


if __name__ == "__main__":
    sys.exit(main())
