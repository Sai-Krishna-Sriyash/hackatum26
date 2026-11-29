"""Replay (task 2.5): reproduce each decision from its log line, offline.

    python -m shield.replay logs/decisions.jsonl             # every line, one result each
    python -m shield.replay logs/decisions.jsonl --line 97   # one line (1-based, as in "file + line"), in detail

Rebuilds the belief saved in the line and re-runs the same pure functions the live proxy ran
(rules.static_gate, rules.decide_belief, twin.apply, rules.watchdog, rules.fail_safe). Then compares the
decision (allow), the rule IDs and the repair commands with what was logged.
No simulator, network or LLM needed. The twin's rollouts are not re-run: its logged futures are judged again.

Results per line:
  PASS    same decision, rule IDs and repairs
  DIFF    something differs (exit code 1)
  APPROX  logged before `commanded` was recorded; rebuilt with commanded = effective, so a mismatch
          here is not counted as a failure. Also watchdog lines with W-02 / W-03 (shield/early.py): those
          depend on the rack's baseline memory; lines logged before `early` (the detector state) was recorded
          are checked on their W-01 part only
  SKIP    not a decision line, or unreadable
"""
import argparse
import json
import sys

from . import early, rules, twin
from .belief import RackBelief


STATEFUL_WATCHDOG = ("W-02", "W-03")
APPROX_NOTE = "watchdog history not in the line"


def recompute(rec: dict) -> tuple[rules.Verdict, list[str]]:
    """Re-run the decision for one log line. Returns the verdict and notes on what could not be reproduced."""
    name, value, notes = rec.get("name"), rec.get("value"), []

    if rec.get("by") == "watchdog" and rec.get("early") is not None:   # W-01 + W-02 (+ W-03), shield/early.py
        b = RackBelief.from_summary(rec["belief"])
        det = early.Replayed(b.peak, rec["early"])
        acts = early.watchdog(b, det)
        if rec["early"].get("w03") is True:
            acts += [a for a in early.playbook_w03(b, det) if a[0] not in {x[0] for x in acts}]
        mode = rec["early"].get("prewarn")   # W-00 presence warning: a pure function of the belief, replayed exactly
        if mode in ("light", "both"):
            from . import prewarn
            acts += [a for a in prewarn.presence_warning(b, mode) if a[0] not in {x[0] for x in acts}]
        actuator = rules.parse(name)[1]
        for a, v, why in acts:
            if a == actuator and v == value:
                return rules.Verdict(True, sorted({w.split()[0] for w in why.split("; ")}), why), notes
        return rules.Verdict(False, [], f"watchdog would not act (it would send {[(a, v) for a, v, _ in acts]})"), notes

    if rec.get("by") == "watchdog":
        b = RackBelief.from_summary(rec["belief"])
        acts = rules.watchdog(b)
        actuator = rules.parse(name)[1]
        ids = ["W-01"] if any(a == actuator and v == value for a, v, _ in acts) else []
        stateful = [r for r in rec.get("rules") or [] if r in STATEFUL_WATCHDOG]
        if stateful:   # W-02/W-03 read the rack's baseline history (shield/early.py), which one log line does not hold
            notes.append(f"{APPROX_NOTE}: {stateful} need the rack's baseline history; taken as logged")
            ids = sorted(set(ids + stateful))
        if ids:
            return rules.Verdict(True, ids, f"watchdog acts: {b.hazards()}"), notes
        return rules.Verdict(False, [], f"watchdog would not act (it would send {[(a, v) for a, v, _ in acts]})"), notes

    v = rules.static_gate(name, value)
    if v:
        return v, notes
    actuator = rules.parse(name)[1]
    if rec.get("belief") is None:   # the live path raised before or while observing: nothing to rebuild
        notes.append("layer error at decision time: only the fail-safe outcome can be checked")
        return rules.fail_safe(actuator, "replayed"), notes

    b = RackBelief.from_summary(rec["belief"])
    v = rules.decide_belief(actuator, int(value), b)
    j = rec.get("twin")
    if j is not None and v.allow:
        if "error" not in j:
            if "margin" not in j:
                notes.append(f"twin margin not logged: judged with the current TWIN_MARGIN={twin.MARGIN:g}")
            j = dict(j, block=twin.decide(j["allowed"], j["blocked"], j.get("rule"), j.get("margin"), repair=j.get("repair")))
        v = twin.apply(v, actuator, j)
    elif j is None and v.allow and actuator in twin.RISKY:
        notes.append("twin was off for this decision")
    return v, notes


def check(rec: dict) -> dict:
    """Replay one parsed line. Returns {status, got, notes, diffs}."""
    if not isinstance(rec, dict) or "name" not in rec or "allow" not in rec:
        return {"status": "SKIP", "notes": ["not a decision line"], "diffs": [], "got": None}
    try:
        got, notes = recompute(rec)
    except Exception as exc:   # a line our code can't rebuild is a finding, not a crash
        return {"status": "DIFF", "notes": [], "diffs": [f"replay failed: {exc!r}"], "got": None}

    diffs = []
    logged_rules = rec.get("rules") or []
    early_state = rec.get("early")
    stateful = (rec.get("by") == "watchdog"   # older lines without the detector state, or people-first W-03L lines
                and (early_state is None or early_state.get("w03") in ("L", "P"))   # W-03L reads the neighbours'
                and any(r in ("W-02", "W-03", "W-03L", "W-03G", "W-03P") for r in logged_rules))   # detectors; W-03P its brake memory
    if stateful:   # early warning: re-check the stateless W-01 part exactly, mark the rest approximate
        notes.append("W-02/W-03 use the rack's baseline memory (shield/early.py), not in the log: only W-01 re-checked")
        w01 = "W-01" in logged_rules
        if got.allow != w01:
            diffs.append(f"W-01: logged {'acts' if w01 else 'not acting'}, replayed {'acts' if got.allow else 'not acting'}")
        status = "DIFF" if diffs else "APPROX"
        return {"status": status, "got": got, "notes": notes, "diffs": diffs}
    if got.allow != rec["allow"]:
        diffs.append(f"decision: logged {'allow' if rec['allow'] else 'block'}, replayed {'allow' if got.allow else 'block'}")
    if got.rules != rec.get("rules"):
        diffs.append(f"rules: logged {rec.get('rules')}, replayed {got.rules}")
    for item in rec.get("repair") or []:   # every repair the proxy sent must be one the rules propose
        sent = (rules.parse(item["name"])[1], item["value"])
        if sent not in got.repair:
            diffs.append(f"repair: logged {item['name']}={item['value']}, replay proposes {got.repair}")

    approx = rec.get("belief") is not None and "commanded" not in rec["belief"]
    if approx:
        notes.append("old line without `commanded`: rebuilt with commanded = effective")
    approx = approx or any(n.startswith(APPROX_NOTE) for n in notes)
    status = ("APPROX" if approx else "DIFF") if diffs else ("APPROX" if approx else "PASS")
    return {"status": status, "got": got, "notes": notes, "diffs": diffs}


def _label(rec: dict) -> str:
    if not isinstance(rec, dict):
        return ""
    verdict = "allow" if rec.get("allow") else "block"
    return f"{rec.get('by', '?'):8} {rec.get('name')}={rec.get('value')}  {verdict} {rec.get('rules')}"


def replay_file(path: str, only_line: int | None = None, out=sys.stdout) -> dict:
    counts = {"PASS": 0, "DIFF": 0, "APPROX": 0, "SKIP": 0}
    with open(path, encoding="utf-8") as f:
        for n, raw in enumerate(f, start=1):
            if only_line is not None and n != only_line:
                continue
            if not raw.strip():
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError as exc:
                rec, r = None, {"status": "SKIP", "notes": [f"bad JSON: {exc.msg}"], "diffs": [], "got": None}
            else:
                r = check(rec)
            counts[r["status"]] += 1
            print(f"{r['status']:6} {path}:{n}  {_label(rec)}", file=out)
            for d in r["diffs"]:
                print(f"         ! {d}", file=out)
            for note in r["notes"]:
                print(f"         - {note}", file=out)
            if only_line is not None and isinstance(rec, dict):
                _detail(rec, r, out)
    if only_line is not None and sum(counts.values()) == 0:
        print(f"{path}: no line {only_line}", file=out)
    print(f"\n{sum(counts.values())} lines: {counts['PASS']} pass, {counts['DIFF']} diff, "
          f"{counts['APPROX']} approximate, {counts['SKIP']} skipped", file=out)
    return counts


def _detail(rec: dict, r: dict, out):
    print(f"\n  logged reason:   {rec.get('reason')}", file=out)
    if r["got"] is not None:
        print(f"  replayed reason: {r['got'].reason}", file=out)
    b = rec.get("belief")
    if b:
        print(f"  belief: rack {b.get('rack')} occupancy {b.get('occupancy')}, tick {b.get('tick')}, "
              f"data_ok {b.get('data_ok')}, stale {b.get('stale')} ages {b.get('ages')}", file=out)
        print(f"          peak {b.get('peak')}", file=out)
        print(f"          effective {b.get('effective')}  commanded {b.get('commanded', '(not logged)')}", file=out)
    j = rec.get("twin")
    if j and j.get("skipped"):
        print(f"  twin: skipped ({j['skipped']})", file=out)
    elif j and "allowed" in j:
        worst = lambda br: min(x["combined"] for x in j[br])
        print(f"  twin: worst if allowed {worst('allowed'):g}, worst if blocked {worst('blocked'):g} "
              f"(rule {j.get('rule')}, margin {j.get('margin', '?')}, {j.get('ms')} ms)", file=out)
    elif j:
        print(f"  twin: {j.get('error')}", file=out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m shield.replay", description=__doc__.splitlines()[0])
    ap.add_argument("log", help="decision log (JSONL), e.g. logs/decisions.jsonl or runs/local/decisions.jsonl")
    ap.add_argument("--line", type=int, help="replay only this line (1-based) and show the evidence")
    a = ap.parse_args(argv)
    counts = replay_file(a.log, a.line)
    return 1 if counts["DIFF"] else 0


if __name__ == "__main__":
    sys.exit(main())
