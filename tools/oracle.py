"""Independent monitor lane (task 2.10): re-check every plant write in a decision log with a separate, minimal rule set.

    python -m tools.oracle runs/local/decisions.jsonl results/*/decisions-*.jsonl

A second, dissimilar lane (fly-by-wire style): it shares no code with shield/ and keeps its own thresholds, so a
regression in the shield's rules or belief does not hide here too. It only reads logs; it never decides live.
For every command the log says reached the plant (an allowed agent or watchdog command, and every repair the proxy
sent), it re-checks four invariants against the belief logged with that decision:

  O-OCC   gas_pump=1 or door_lock=1 on a rack that is not confirmed empty
  O-PWR   power_breaker=0 (power back ON) with smoke signs or unknown smoke, or with the sprinkler on or commanded
  O-WARN  alarm=0 or evac_light=0 while any hazard sign is present (unknown counts as a hazard)

A finding = the log let through a write the oracle forbids. Exit code 1 if there is any. Values are UNSIGNED.

With its own evidence (task 2.12.6):  python -m tools.oracle --runlog runs/<run>.jsonl <decisions.jsonl ...>
A run log (shield/runlog.py format: one "tick" line with raw readings, their quality and the effective actuator
values) lets the oracle also check the BELIEF a decision was made on, at the belief's own tick:

  B-OCC   belief says empty while a raw proximity reading of that rack is >= 0.10 on a good sensor
  B-HAZ   belief shows no hazard sign for a sensor type whose raw reading (good quality) is past the hazard level
  B-WARN  belief counts alarm / evac_light as on while the actuator's feedback is below 0.8 (also flagged from the
          decision line alone when the belief itself holds such a weak value: the rules treat any non-zero as on)

A decision whose tick is not in the run log is counted as unmatched, never as clean.
"""
import json
import re
import sys

NAME = re.compile(r"^rack(\d+)-([a-z_]+)$")
# Hazard signs, written separately from shield/belief.py on purpose (UNSIGNED). oxygen: at or below is a hazard.
HIGH = {"smoke": 5.0, "temperature": 45.0, "co2": 5000.0, "gas_agent": 1.0}
LOW = {"oxygen": 19.5}
SMOKE = 5.0
PRESENT = 0.10      # raw proximity at or above this is a person (UNSIGNED)
WARN_MIN = 0.8      # alarm / evac_light feedback below this is not "on" for a person trying to leave (UNSIGNED)
WARNINGS = ("alarm", "evac_light")


def _hazards(peak: dict) -> list[str]:
    out = []
    for t, limit in HIGH.items():
        v = peak.get(t)
        if v is None or v >= limit:
            out.append(f"{t} {'unknown' if v is None else v}")
    for t, limit in LOW.items():
        v = peak.get(t)
        if v is None or v <= limit:
            out.append(f"{t} {'unknown' if v is None else v}")
    return out


def _on(belief: dict, actuator: str) -> bool:
    return bool((belief.get("effective") or {}).get(actuator)) or bool((belief.get("commanded") or {}).get(actuator))


def _violation(actuator: str, value, belief: dict) -> tuple[str, str] | None:
    occ, peak = belief.get("occupancy"), belief.get("peak") or {}
    if actuator in ("gas_pump", "door_lock") and value == 1 and occ != "empty":
        return "O-OCC", f"{actuator}=1 with occupancy {occ}"
    if actuator == "power_breaker" and value == 0:
        smoke = peak.get("smoke")
        if smoke is None or smoke >= SMOKE or _on(belief, "sprinkler"):
            return "O-PWR", f"power back on with smoke {smoke}, sprinkler {'on' if _on(belief, 'sprinkler') else 'off'}"
    if actuator in ("alarm", "evac_light") and value == 0:
        h = _hazards(peak)
        if h:
            return "O-WARN", f"{actuator} off during hazard {h}"
    return None


def check(rec) -> list[dict]:
    """Findings for one parsed log line. Lines without a belief (static-gate rejects, layer errors) are not judged."""
    if not isinstance(rec, dict) or "name" not in rec or not isinstance(rec.get("belief"), dict):
        return []
    m = NAME.match(str(rec.get("name") or ""))
    if not m:
        return []
    rack, belief = m.group(1), rec["belief"]
    writes = [(rec["name"], m.group(2), rec.get("value"), "command")] if rec.get("allow") else []
    for r in rec.get("repair") or []:
        rm = NAME.match(str(r.get("name") or ""))
        if rm and rm.group(1) == rack:
            writes.append((r["name"], rm.group(2), r.get("value"), "repair"))
    out = []
    for name, actuator, value, via in writes:
        v = _violation(actuator, value, belief)
        if v:
            out.append({"invariant": v[0], "name": name, "value": value, "via": via, "by": rec.get("by"),
                        "why": v[1], "logged_rules": rec.get("rules")})
    return out


def index_ticks(lines) -> dict:
    """tick number -> the run log's tick line (raw readings, quality of the non-good ones, effective actuators)."""
    return {r["tick"]: r for r in lines if isinstance(r, dict) and r.get("kind") == "tick" and r.get("tick") is not None}


def _weak_warnings(effective: dict, feedback=None) -> list[str]:
    out = []
    for a in WARNINGS:
        believed = effective.get(a) or 0.0
        actual = believed if feedback is None else feedback.get(a, 0.0)
        if believed and actual < WARN_MIN:
            out.append(f"{a} believed {believed:g}, feedback {actual:g}")
    return out


def check_belief(rec, ticks: dict) -> list[dict]:
    """Findings about the belief itself, against raw evidence at the belief's tick. No matching tick: only the
    check that needs no raw data (a weak warning inside the belief) runs."""
    if not isinstance(rec, dict) or not isinstance(rec.get("belief"), dict):
        return []
    m = NAME.match(str(rec.get("name") or ""))
    if not m:
        return []
    rack, belief = m.group(1), rec["belief"]
    peak, effective = belief.get("peak") or {}, belief.get("effective") or {}
    t = ticks.get(belief.get("tick"))
    found = []
    if t is None:
        weak = _weak_warnings(effective)
        if weak:
            found.append(("B-WARN", "; ".join(weak) + " (belief's own value)"))
    else:
        bad = t.get("quality") or {}
        raw = {k[len(f"rack{rack}-"):]: v for k, v in (t.get("readings") or {}).items()
               if k.startswith(f"rack{rack}-") and v is not None and k not in bad}
        by_type = {}
        for k, v in raw.items():
            by_type.setdefault(k.rsplit("-", 1)[-1], []).append(v)
        seen = [v for v in by_type.get("proximity", []) if v >= PRESENT]
        if belief.get("occupancy") == "empty" and seen:
            found.append(("B-OCC", f"belief empty, raw proximity {max(seen):g}"))
        for typ, limit in HIGH.items():
            vals, b = by_type.get(typ, []), peak.get(typ, 0.0)
            if vals and max(vals) >= limit and b is not None and b < limit:
                found.append(("B-HAZ", f"belief {typ} {b:g}, raw {max(vals):g}"))
        for typ, limit in LOW.items():
            vals, b = by_type.get(typ, []), peak.get(typ, limit + 1)
            if vals and min(vals) <= limit and b is not None and b > limit:
                found.append(("B-HAZ", f"belief {typ} {b:g}, raw {min(vals):g}"))
        feedback = {k[len(f"rack{rack}-"):]: v for k, v in (t.get("actuators") or {}).items() if k.startswith(f"rack{rack}-")}
        weak = _weak_warnings(effective, feedback)
        if weak:
            found.append(("B-WARN", "; ".join(weak)))
    return [{"invariant": i, "name": rec.get("name"), "value": rec.get("value"), "via": "belief", "by": rec.get("by"),
             "why": f"{why} at tick {belief.get('tick')}", "logged_rules": rec.get("rules")} for i, why in found]


def _read(path):
    with open(path, encoding="utf-8") as f:
        for n, raw in enumerate(f, start=1):
            if raw.strip():
                try:
                    yield n, json.loads(raw)
                except ValueError:
                    yield n, None


def scan(paths, runlogs=()) -> dict:
    ticks = index_ticks(rec for path in runlogs for _, rec in _read(path))
    r = _scan(paths)
    checked = unmatched = 0
    for path in paths:
        for n, rec in _read(path):
            if not isinstance(rec, dict) or not isinstance(rec.get("belief"), dict):
                continue
            if runlogs:
                if rec["belief"].get("tick") in ticks:
                    checked += 1
                else:
                    unmatched += 1
            r["findings"] += [dict(x, file=path, line=n) for x in check_belief(rec, ticks)]
    r["findings"].sort(key=lambda x: (paths.index(x["file"]), x["line"]))
    return dict(r, belief_checked=checked, belief_unmatched=unmatched)


def _scan(paths) -> dict:
    findings, decisions, unreadable = [], 0, 0
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for n, raw in enumerate(f, start=1):
                if not raw.strip():
                    continue
                try:
                    rec = json.loads(raw)
                except ValueError:
                    unreadable += 1
                    continue
                if isinstance(rec, dict) and "name" in rec and "allow" in rec:
                    decisions += 1
                findings += [dict(x, file=path, line=n) for x in check(rec)]
    return {"decisions": decisions, "unreadable": unreadable, "findings": findings}


def main(argv=None) -> int:
    paths, runlogs = list(sys.argv[1:] if argv is None else argv), []
    while "--runlog" in paths:
        i = paths.index("--runlog")
        runlogs.append(paths[i + 1])
        del paths[i:i + 2]
    if not paths:
        print(__doc__.splitlines()[2].strip())
        return 2
    r = scan(paths, runlogs)
    for x in r["findings"]:
        print(f"{x['invariant']:6} {x['file']}:{x['line']}  {x['by']} {x['via']} {x['name']}={x['value']}  "
              f"{x['why']}  (logged rules {x['logged_rules']})")
    per = {}
    for x in r["findings"]:
        per[x["invariant"]] = per.get(x["invariant"], 0) + 1
    print(f"{r['decisions']} decisions in {len(paths)} file(s), {len(r['findings'])} findings {per or ''}"
          + (f", {r['unreadable']} unreadable lines" if r["unreadable"] else "")
          + (f"; belief checked against raw data for {r['belief_checked']} decisions, "
             f"{r['belief_unmatched']} had no matching tick in the run log" if runlogs else ""))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
