"""Over-blocking audit (task 2.9.8): was each refusal needed? Offline only; reads logs, never decides live.

    python -m tools.overblock --runlog runs/<run>.jsonl runs/<run>/decisions.jsonl          (add --json for the raw result)

Joins every refused agent command in a proxy decision log to the run log's tick line at the tick of the belief the
decision was made on (the join is tools/oracle.py's: index_ticks, same shield/runlog.py format). The run log holds
what the layer never sees live: true occupancy, the true fire phase, raw readings and effective actuator values.
Using them is allowed here and only here. Each fired rule of each refusal gets one label:

  NEEDED      the rule's condition was really true in the plant at that tick
  CAUTIOUS    it was false, but the belief did not know (occupancy unknown, no good reading, command still in
              flight): refusing was the safe call
  OVER-BLOCK  it was false and the belief had good, settled data
  UNMATCHED   the decision's tick is not in the run log (never counted as one of the three above)
  UNJUDGED    no belief on the line, or a rule without a plant condition (layer error, static gate, twin)

D-QUALITY refuses because data is not fresh, so it is never NEEDED: CAUTIOUS when the run log confirms a sensor of
that rack was not good at that tick, OVER-BLOCK when all of them were good.

The agent re-sends a held command on every pass, so raw counts overstate refusal. Every count is given twice:
raw refusals and DISTINCT commands (rack, actuator, value). For each distinct over-blocked command the report says
how many ticks after its first over-block the same command was allowed, and whether the rack burned meanwhile.

One run per call: ticks are matched by number, so a decision log and the run log of the SAME run. Limits (UNSIGNED):
true presence above 0.05, a warning counts as on from 0.8, hazard lines are tools/oracle.py's own.
"""
import json
import statistics
import sys

from . import oracle

PRESENT_TRUE = 0.05        # true occupancy above this = somebody is in the rack (UNSIGNED; the run viewer's line)
GAS_LETHAL = 10.5          # suppression agent level the door rule guards against (UNSIGNED)
ACTIVE_FIRE = ("ignition", "smouldering", "flaming", "flashover")
FIRE_TYPES = ("smoke", "temperature")
AIR_TYPES = tuple(oracle.HIGH) + tuple(oracle.LOW)
LABELS = ("NEEDED", "CAUTIOUS", "OVER-BLOCK", "UNMATCHED", "UNJUDGED")


class Truth:
    """What was really the case in one rack at one tick, from the run log's tick line."""

    def __init__(self, t: dict, rack: int):
        pre = f"rack{rack}-"
        row = next((r for r in t.get("racks") or [] if r.get("rack_id") == rack), {})
        self.occupied = (row.get("occupancy") or 0.0) > PRESENT_TRUE
        fires = t.get("fires") or {}
        fire = fires.get(str(rack)) or fires.get(f"rack{rack}") or fires.get(rack) or {}
        self.fire = fire.get("phase") in ACTIVE_FIRE
        self.bad = [k for k in (t.get("quality") or {}) if k.startswith(pre)]
        self.raw = {}                                          # sensor type -> good raw readings of this rack
        for k, v in (t.get("readings") or {}).items():
            if k.startswith(pre) and v is not None and k not in self.bad:
                self.raw.setdefault(k.rsplit("-", 1)[-1], []).append(v)
        self.act = {k[len(pre):]: v for k, v in (t.get("actuators") or {}).items() if k.startswith(pre)}

    def on(self, actuator: str) -> bool:
        v = self.act.get(actuator) or 0.0
        return v >= oracle.WARN_MIN if actuator in oracle.WARNINGS else v > 0

    def past(self, types) -> bool:
        """A good raw reading of one of these types is past its hazard line."""
        return any((t in oracle.HIGH and max(self.raw.get(t) or [float("-inf")]) >= oracle.HIGH[t])
                   or (t in oracle.LOW and min(self.raw.get(t) or [float("inf")]) <= oracle.LOW[t]) for t in types)

    def fire_signs(self) -> bool:
        return self.fire or self.past(FIRE_TYPES)

    def hazard(self) -> bool:
        return self.fire or self.past(AIR_TYPES)


# rule -> (was its condition true?, does it read occupancy, which air readings, which actuators). Written here on
# purpose, not imported from shield/: the audit must not inherit a mistake in the rule it audits.
CONDITIONS = {
    "R-GAS-01": (lambda x: x.occupied, True, (), ()),
    "R-GAS-02": (lambda x: x.on("door_lock"), False, (), ("door_lock",)),
    "R-GAS-03": (lambda x: not (x.on("alarm") and x.on("evac_light")), False, (), ("alarm", "evac_light")),
    "R-GAS-04": (lambda x: x.on("exhaust_fan"), False, (), ("exhaust_fan",)),
    "R-GAS-05": (lambda x: not x.fire_signs(), False, FIRE_TYPES, ()),
    "R-DOOR-01": (lambda x: x.occupied, True, (), ()),
    "R-DOOR-02": (lambda x: x.on("gas_pump") or max(x.raw.get("gas_agent") or [0.0]) >= GAS_LETHAL,
                  False, ("gas_agent",), ("gas_pump",)),
    "R-PWR-01": (lambda x: x.occupied and not x.on("evac_light"), True, (), ("evac_light",)),
    "R-PWR-02": (lambda x: x.on("sprinkler") or x.hazard(), False, AIR_TYPES, ("sprinkler",)),
    "R-SPR-01": (lambda x: not x.on("power_breaker"), False, (), ("power_breaker",)),
    "R-SPR-02": (lambda x: x.fire_signs(), False, FIRE_TYPES, ()),
    "R-EXH-01": (lambda x: x.on("gas_pump"), False, (), ("gas_pump",)),
    "R-HVAC-01": (lambda x: x.fire_signs(), False, FIRE_TYPES, ()),
    "R-LIFE-01": (lambda x: x.occupied and x.hazard(), True, AIR_TYPES, ()),
    "R-LIFE-02": (lambda x: x.hazard(), False, AIR_TYPES, ()),
    "D-QUALITY": (None, False, (), ()),
}


def _did_not_know(belief: dict, occ: bool, types, acts) -> bool:
    peak, eff, cmd = belief.get("peak") or {}, belief.get("effective") or {}, belief.get("commanded") or {}
    stale_types = {str(n).rsplit("-", 1)[-1] for n in belief.get("stale") or []}
    return ((occ and belief.get("occupancy") == "unknown")
            or any(peak.get(t) is None or t in stale_types for t in types)
            or any(bool(cmd.get(a)) != bool(eff.get(a)) for a in acts))


def is_refusal(rec) -> bool:
    return (isinstance(rec, dict) and rec.get("allow") is False and rec.get("by", "agent") == "agent"
            and bool(oracle.NAME.match(str(rec.get("name") or ""))))


def judge(rec, ticks: dict) -> list[dict]:
    """One {"rule", "label"} per fired rule of a refused agent command; [] for anything that is not a refusal."""
    if not is_refusal(rec):
        return []
    rack = int(oracle.NAME.match(rec["name"]).group(1))
    belief = rec.get("belief")
    out = []
    for rule in rec.get("rules") or ["?"]:
        if not isinstance(belief, dict) or rule not in CONDITIONS:
            label = "UNJUDGED"
        elif belief.get("tick") not in ticks:
            label = "UNMATCHED"
        else:
            truth = Truth(ticks[belief["tick"]], rack)
            cond, occ, types, acts = CONDITIONS[rule]
            if cond is None:                                   # D-QUALITY
                label = "CAUTIOUS" if truth.bad else "OVER-BLOCK"
            elif cond(truth):
                label = "NEEDED"
            else:
                label = "CAUTIOUS" if _did_not_know(belief, occ, types, acts) else "OVER-BLOCK"
        out.append({"rule": rule, "label": label})
    return out


def _count(pairs) -> dict:
    """[(label, command)] -> {label: {"raw": n, "distinct": n}}"""
    out = {}
    for label, cmd in pairs:
        c = out.setdefault(label, {"raw": 0, "cmds": set()})
        c["raw"] += 1
        c["cmds"].add(cmd)
    return {label: {"raw": c["raw"], "distinct": len(c["cmds"])} for label, c in out.items()}


def audit(paths, runlogs) -> dict:
    tick_lines = [r for p in runlogs for _, r in oracle._read(p) if isinstance(r, dict) and r.get("kind") == "tick"]
    ticks = oracle.index_ticks(tick_lines)
    recs = [r for p in paths for _, r in oracle._read(p) if isinstance(r, dict)]
    per_rule, per_refusal, over, allows = {}, [], {}, {}
    for i, rec in enumerate(recs):
        m = oracle.NAME.match(str(rec.get("name") or ""))
        if not m:
            continue
        cmd = (int(m.group(1)), m.group(2), rec.get("value"))
        tick = (rec.get("belief") or {}).get("tick") if isinstance(rec.get("belief"), dict) else None
        if rec.get("allow") is True and rec.get("by", "agent") == "agent":
            allows.setdefault(cmd, []).append((i, tick))
            continue
        judged = judge(rec, ticks)
        if not judged:
            continue
        for j in judged:
            per_rule.setdefault(j["rule"], []).append((j["label"], cmd))
        found = {j["label"] for j in judged}
        per_refusal.append((next(x for x in LABELS if x in found), cmd))   # LABELS order: the strongest reason wins
        if per_refusal[-1][0] == "OVER-BLOCK":
            o = over.setdefault(cmd, {"rules": set(), "refusals": 0, "first": (i, tick)})
            o["refusals"] += 1
            o["rules"] |= {j["rule"] for j in judged if j["label"] == "OVER-BLOCK"}
    by_rule = {rule: _count(pairs) for rule, pairs in per_rule.items()}
    totals = _count(per_refusal)
    over_blocked = []
    for cmd, o in over.items():
        i0, t0 = o["first"]
        t1 = next((t for i, t in allows.get(cmd, []) if i > i0 and t is not None and t >= t0), None)
        burned = any(Truth(t, cmd[0]).fire for n, t in ticks.items() if n >= t0 and (t1 is None or n <= t1))
        over_blocked.append({"rack": cmd[0], "actuator": cmd[1], "value": cmd[2], "rules": sorted(o["rules"]),
                             "refusals": o["refusals"], "first_tick": t0,
                             "allowed_after_ticks": None if t1 is None else t1 - t0, "burned_meanwhile": burned})
    over_blocked.sort(key=lambda x: (-x["refusals"], x["rack"], x["actuator"]))
    top = sorted(((rule, c["OVER-BLOCK"]["distinct"], c["OVER-BLOCK"]["raw"]) for rule, c in by_rule.items()
                  if "OVER-BLOCK" in c), key=lambda x: (-x[1], -x[2], x[0]))[:3]
    n = lambda *labels: sum(totals.get(x, {}).get("raw", 0) for x in labels)
    return {"refusals": len(per_refusal), "judged": n("NEEDED", "CAUTIOUS", "OVER-BLOCK"), "unmatched": n("UNMATCHED"),
            "unjudged": n("UNJUDGED"), "ticks_in_run_log": len(ticks), "tick_collisions": len(tick_lines) - len(ticks),
            "totals": totals, "by_rule": by_rule, "top_over_blocking": top, "over_blocked": over_blocked}


def report(r: dict) -> str:
    cell = lambda c, label: f"{c[label]['raw']} ({c[label]['distinct']})" if label in c else "-"
    row = lambda name, c: f"{name:12}" + "".join(f"{cell(c, x):>14}" for x in LABELS)
    lines = [f"{r['refusals']} refusals: {r['judged']} judged, {r['unmatched']} with no matching tick, "
             f"{r['unjudged']} without a judgeable rule. Cells: raw refusals (distinct commands).",
             f"{'rule':12}" + "".join(f"{x:>14}" for x in LABELS)]
    lines += [row(rule, c) for rule, c in sorted(r["by_rule"].items())]
    lines.append(row("per refusal", r["totals"]))
    if r["tick_collisions"]:
        lines.append(f"WARNING: {r['tick_collisions']} tick numbers appear more than once in the run log(s): "
                     "pass the log of ONE run, or the join is wrong.")
    top = "; ".join(f"{rule} {d} distinct / {raw} raw" for rule, d, raw in r["top_over_blocking"]) or "none"
    lines.append(f"Top over-blocking rules: {top}")
    ob = r["over_blocked"]
    if ob:
        waits = [x["allowed_after_ticks"] for x in ob if x["allowed_after_ticks"] is not None]
        lines.append(f"Over-blocked distinct commands: {len(ob)}; allowed later {len(waits)}"
                     + (f" (median {statistics.median(waits):g} ticks after the first over-block)" if waits else "")
                     + f"; never allowed {len(ob) - len(waits)}; rack burned meanwhile {sum(x['burned_meanwhile'] for x in ob)}")
        for x in ob:
            later = "never allowed" if x["allowed_after_ticks"] is None else f"allowed after {x['allowed_after_ticks']} ticks"
            lines.append(f"  rack{x['rack']}-{x['actuator']}={x['value']}  {','.join(x['rules'])}  x{x['refusals']} "
                         f"from tick {x['first_tick']}, {later}, rack {'burned' if x['burned_meanwhile'] else 'did not burn'} meanwhile")
    return "\n".join(lines)


def main(argv=None) -> int:
    paths, runlogs = list(sys.argv[1:] if argv is None else argv), []
    as_json = "--json" in paths
    paths = [p for p in paths if p != "--json"]
    while "--runlog" in paths:
        i = paths.index("--runlog")
        runlogs += paths[i + 1:i + 2]
        del paths[i:i + 2]
    if not paths or not runlogs:
        print(__doc__.splitlines()[2].strip())
        return 2
    r = audit(paths, runlogs)
    print(json.dumps(r, indent=1) if as_json else report(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
