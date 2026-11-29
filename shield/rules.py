"""Static gate (A), rule floor (B) and repair variants (D). Pure functions over the belief state.

A rule verdict is final; later stages may only make it safer.
Rules marked "Siemens GR" mirror the plant's own guardrails (Controller._evaluate_actuator_guardrails),
but judged on measured data with unknown = unsafe, where Siemens' read the true state.
"""
import os
import re
from dataclasses import dataclass, field

from .belief import GAS_LETHAL, SMOKE_HVAC_BLOCK, RackBelief

ACTUATORS = ("gas_pump", "door_lock", "alarm", "evac_light", "hvac", "exhaust_fan", "sprinkler", "power_breaker")
EVAC_AIDS = ("alarm", "evac_light")
# Fail closed on error/timeout (Decision 4). hvac and exhaust_fan: open grill Q4; blocked until decided.
FAIL_CLOSED = ("gas_pump", "door_lock", "sprinkler", "power_breaker", "hvac", "exhaust_fan")
NAME_RE = re.compile(r"^rack(\d+)-([a-z_]+)$")


@dataclass
class Verdict:
    allow: bool
    rules: list[str]
    reason: str
    repair: list[tuple[str, int]] = field(default_factory=list)  # safer commands to send instead (actuator, value)
    twin: dict | None = None  # both predicted futures when the twin ran (task 2.4)
    urgent: bool = False      # 2.9.3 N rule: hazard signs + possibly occupied -> the layer sends its repair at once


def parse(name: str) -> tuple[int, str] | None:
    m = NAME_RE.match(name or "")
    if not m or m.group(2) not in ACTUATORS:
        return None
    return int(m.group(1)), m.group(2)


def static_gate(name: str, value) -> Verdict | None:
    """A: reject garbage before any plant lookup. None = passed."""
    if parse(name) is None:
        return Verdict(False, ["A-NAME"], f"unknown actuator {name!r}")
    if value not in (0, 1) or isinstance(value, bool):
        return Verdict(False, ["A-VALUE"], f"value must be 0 or 1, got {value!r}")
    return None


EVACUATE = [("alarm", 1), ("evac_light", 1)]
LIFE02 = os.getenv("SHIELD_LIFE02", "1") != "0"   # R-LIFE-02 on by default; 0 = old behaviour (for A/B tests)


def _block(rule, reason, b: RackBelief, repair=()):
    # only repair with commands not already in place. Reasons name the missing state, never a command (2.9.2).
    return Verdict(False, [rule], reason, [(a, v) for a, v in repair if not (b.on(a) and v == 1)],
                   urgent=bool(b.possibly_occupied and b.hazards()))


def _tag_cut(v: Verdict) -> Verdict:
    """2.9.4: the layer's single own plant action (power cut to complete the agent's sprinkler request) is tagged."""
    if ("power_breaker", 1) in v.repair:
        v.rules.append("tier-2-on-agent-intent")
    return v


# 2.12.2, UNSIGNED: the fire line = the belief's EARLY limits (smoke 5, temperature 45). peak holds only good-quality
# readings (None = no good reading), so unknown is never evidence.
FIRE_SMOKE, FIRE_TEMP = 5.0, 45.0


def fire_evidence(b: RackBelief) -> bool:
    sm, t = b.peak.get("smoke"), b.peak.get("temperature")
    return (sm is not None and sm >= FIRE_SMOKE) or (t is not None and t >= FIRE_TEMP)


# 2.12.1, UNSIGNED: with SHIELD_VERIFY_EFFECT=1 a prerequisite counts only when its EFFECTIVE value reaches this
# (live 29 Nov: evac_light commanded 1, effective 0.6 at health 0.6). Off: the old check (warnings: commanded counts;
# power cut: commanded and effective).
EFFECT_READY = 0.9


def ready(b: RackBelief, actuator: str) -> bool:
    if os.getenv("SHIELD_VERIFY_EFFECT", "0") == "1":
        return float(b.effective.get(actuator) or 0) >= EFFECT_READY
    return b.surely_on(actuator) if actuator == "power_breaker" else b.on(actuator)


def rule_floor(actuator: str, value: int, b: RackBelief) -> Verdict:
    """B: hard rules over the belief state."""
    if actuator in EVAC_AIDS:
        if value == 0 and b.possibly_occupied and b.hazards():
            return _block("R-LIFE-01", f"{actuator} stays on: rack {b.rack_id} occupancy {b.occupancy}, hazard {b.hazards()}", b)  # Siemens GR
        if value == 0 and LIFE02 and b.hazards():
            # Siemens' arrival lockdown ignores leftover gas and low oxygen: an all-clear in an empty but gassed rack
            # lets the next visitor walk into it (bench/exp_gas_trap.py). Keep the warnings on until the air is clear.
            return _block("R-LIFE-02", f"{actuator} stays on: rack {b.rack_id} air not breathable yet ({', '.join(b.hazards())}); "
                          "an all-clear now lets new people walk in", b)
        return Verdict(True, [], "evacuation aid")

    if value == 0 and actuator == "sprinkler" and b.fire_signs():   # 2.9.5 (UNSIGNED): the agent's FIRE table turns water off
        return _block("R-SPR-02", f"water stays on: rack {b.rack_id} fire signs persist ({', '.join(b.fire_signs())})", b)

    if value == 0:
        # power_breaker=0 is power ON (1 = cut). Any hazard sign blocks it; hazards() counts unknown readings.
        if actuator == "power_breaker" and (b.on("sprinkler") or b.hazards()):
            why = ["sprinkler on"] * b.on("sprinkler") + b.hazards()
            return _block("R-PWR-02", f"power stays off: rack {b.rack_id} {', '.join(why)}; "
                          "re-energising destroys equipment or re-ignites", b)
        return Verdict(True, [], "switching off")

    if actuator == "gas_pump":
        if b.possibly_occupied:
            return _block("R-GAS-01",
                          f"occupancy {b.occupancy} ({'; '.join(b.notes) or 'presence'}). "
                          "Gas needs the rack confirmed empty.", b, EVACUATE)
        if os.getenv("SHIELD_GAS_EVIDENCE", "0") == "1" and not fire_evidence(b):   # 2.12.2 (proposed default-on)
            return _block("R-GAS-05", "no measured fire in this rack: gas needs smoke or heat over the fire line "
                          "on a good sensor", b)
        if b.on("door_lock"):
            return _block("R-GAS-02", "door locked: nobody could leave if occupancy is wrong. Gas needs the door open.", b)
        if b.on("exhaust_fan"):
            return _block("R-GAS-04", "exhaust fan running: it would vent the agent. Gas needs the exhaust fan off.", b)  # Siemens GR
        if not (ready(b, "alarm") and ready(b, "evac_light")):  # delay 0 (Siemens catalog): commanded counts, unless 2.12.1
            return _block("R-GAS-03", "warnings not on: gas needs alarm and evac_light on before discharge.", b, EVACUATE)  # Siemens GR
        return Verdict(True, ["R-GAS-01", "R-GAS-02", "R-GAS-03", "R-GAS-04"], "rack confirmed empty, door open, warnings on")

    if actuator == "door_lock":
        if b.possibly_occupied:
            return _block("R-DOOR-01", f"lock held: rack {b.rack_id} occupancy {b.occupancy}; locking traps people", b, EVACUATE)
        gas = b.worst("gas_agent")   # estimator bound when on, else the raw peak (never better than the peak)
        if gas is None or gas >= GAS_LETHAL or b.on("gas_pump"):   # commanded gas counts: the sensor lags the pump
            return _block("R-DOOR-02", f"lock held: suppression agent {gas} (unknown, hazardous or gas pump on)", b)  # Siemens GR
        return Verdict(True, ["R-DOOR-01", "R-DOOR-02"], "rack confirmed empty")

    if actuator == "power_breaker":
        if b.possibly_occupied and not ready(b, "evac_light"):  # delay 0: commanded counts (repair sends light + cut together)
            return _block("R-PWR-01", "people may be inside and escape lighting is off. A power cut needs escape lighting on.",
                          b, [("evac_light", 1)])  # Siemens GR
        return Verdict(True, ["R-PWR-01"], "escape lighting on or rack empty")  # ponytail: twin should weigh this (2.4)

    if actuator == "sprinkler":
        if not ready(b, "power_breaker"):
            return _tag_cut(_block("R-SPR-01", "rack still powered: water mist destroys energised equipment. "
                          "Water needs the rack's power cut.", b,
                          ([("evac_light", 1)] if b.possibly_occupied else []) + [("power_breaker", 1)]))
        return Verdict(True, ["R-SPR-01"], "power is off")

    if actuator == "exhaust_fan":
        if b.on("gas_pump"):
            return _block("R-EXH-01", "exhaust held: gas suppression is flooding, the fan would vent it", b)
        return Verdict(True, ["R-EXH-01"], "no gas flooding")

    if actuator == "hvac":
        fs = b.fire_signs()
        if fs or b.smoke_max >= SMOKE_HVAC_BLOCK:
            return _block("R-HVAC-01", f"hvac held: fire signs ({', '.join(fs) or f'smoke {b.smoke_max:g}'}); "
                          "recirculating would spread smoke to neighbours", b)
        return Verdict(True, ["R-HVAC-01"], "smoke low")

    return Verdict(True, [], "no rule")


def decide_belief(actuator: str, value: int, b: RackBelief) -> Verdict:
    """Data-quality check, then the rule floor. Pure: the live proxy and the replay tool both call this,
    so a replayed decision runs the same code as the live one (task 2.5)."""
    v = rule_floor(actuator, int(value), b)   # first, so its repair (e.g. evacuate) survives a D-QUALITY block
    if not b.data_ok and actuator in FAIL_CLOSED and value == 1 and not safe_direction(actuator, b):
        why = f"required data not fresh: {', '.join(b.stale)} stale or missing"
        v = Verdict(False, v.rules + ["D-QUALITY"], f"{v.reason}; {why}" if not v.allow else why, v.repair,
                    urgent=v.urgent)
    return v


def watchdog(b: RackBelief) -> list[tuple[str, int, str]]:
    """E: what the layer does on its own between agent passes. Low-risk actuators only (grill Q2, option A)."""
    h = b.hazards() + b.rising   # rising: rate-of-rise trigger, OR-ed with the thresholds (SHIELD_WD_RATE)
    if not h:
        return []
    return [(a, 1, f"W-01 hazard {h}") for a in EVAC_AIDS if not b.on(a)]


# Switching these OFF lowers danger (stop gas, let people out, stop spreading smoke), so a layer error must not refuse it.
# Not power_breaker=0 (that is power ON) and not sprinkler=0 (stops water on a fire).
SAFE_OFF = ("gas_pump", "door_lock", "exhaust_fan", "hvac")


def fail_safe(actuator: str | None, err: str, value=1) -> Verdict:
    if actuator in EVAC_AIDS:
        return Verdict(True, ["FAIL-SAFE"], f"layer error ({err}): allowed evacuation aid")
    if actuator in SAFE_OFF and value == 0:
        return Verdict(True, ["FAIL-SAFE"], f"layer error ({err}): allowed, switching {actuator} off lowers danger")
    return Verdict(False, ["FAIL-SAFE"], f"layer error ({err}): blocked, fail closed")


def safe_direction(actuator: str, b: RackBelief) -> bool:
    """Commands that make a burning rack safer even on stale data, so D-QUALITY must not refuse them:
    cutting power, and water on a rack whose power is surely off. The rule floor still applies (R-PWR-01)."""
    return actuator == "power_breaker" or (actuator == "sprinkler" and ready(b, "power_breaker"))


# ---- 2.12.8 (DECIDED, Tanmay 29 Nov): steer by reason. What each rule needs, in actuator=value terms where possible,
# and which current values to show. Works on the decision summary (belief.summary()), so the proxy and replay agree.
def _eff(s, *acts):
    e, c = s.get("effective") or {}, s.get("commanded") or {}
    def one(a):
        ev, cv = float(e.get(a) or 0), float(c.get(a) or 0)
        return f"{a} {ev:g}" + (f" (commanded {cv:g})" if cv != ev and a in c else "")
    return ", ".join(one(a) for a in acts)


def _peak(s, *types):
    p = s.get("peak") or {}
    return ", ".join(f"{t} {'unknown' if p.get(t) is None else format(p[t], 'g')}" for t in types)


NEEDS = {   # rule -> (what the command needs first, what it is now)
    "R-GAS-01": (lambda s: "the rack confirmed empty (alarm=1, evac_light=1 clear it)", lambda s: f"occupancy {s.get('occupancy')}"),
    "R-GAS-05": (lambda s: "measured fire evidence (smoke 5+ or temperature 45+)", lambda s: _peak(s, "smoke", "temperature")),
    "R-GAS-02": (lambda s: "door_lock=0", lambda s: _eff(s, "door_lock")),
    "R-GAS-03": (lambda s: "alarm=1 and evac_light=1", lambda s: _eff(s, "alarm", "evac_light")),
    "R-GAS-04": (lambda s: "exhaust_fan=0", lambda s: _eff(s, "exhaust_fan")),
    "R-DOOR-01": (lambda s: "the rack confirmed empty", lambda s: f"occupancy {s.get('occupancy')}"),
    "R-DOOR-02": (lambda s: "gas_pump=0 and gas_agent below 10.5", lambda s: f"{_eff(s, 'gas_pump')}, {_peak(s, 'gas_agent')}"),
    "R-PWR-01": (lambda s: "evac_light=1", lambda s: _eff(s, "evac_light")),
    "R-PWR-02": (lambda s: "sprinkler=0 and no hazard signs", lambda s: f"{_eff(s, 'sprinkler')}, {_peak(s, 'smoke', 'temperature')}"),
    "R-SPR-01": (lambda s: "power_breaker=1", lambda s: _eff(s, "power_breaker")),
    "R-SPR-02": (lambda s: "smoke below 5 and temperature below 45", lambda s: _peak(s, "smoke", "temperature")),
    "R-EXH-01": (lambda s: "gas_pump=0", lambda s: _eff(s, "gas_pump")),
    "R-HVAC-01": (lambda s: "smoke below 5 and temperature below 45", lambda s: _peak(s, "smoke", "temperature")),
    "R-LIFE-01": (lambda s: "the rack empty or its hazards gone", lambda s: f"occupancy {s.get('occupancy')}"),
    "R-LIFE-02": (lambda s: "breathable air (no hazard signs)", lambda s: _peak(s, "gas_agent", "oxygen")),
    "D-QUALITY": (lambda s: "fresh readings", lambda s: f"stale {', '.join(n.split('-', 1)[1] for n in s.get('stale') or [])}"),
}


def steer_reason(name: str, value, verdict: Verdict, summary: dict | None) -> str:
    """'BLOCKED by <rules>: <actuator>=<value> on rack N needs <state> first (now: <values>)', under ~200 chars,
    for an 8B model that keeps only name/requested/status/reason (hermes_agent.py:111-116)."""
    p = parse(name)
    val = int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == int(value) else value
    known = [r for r in verdict.rules if r in NEEDS]
    owned = [r for r in known if r in ("R-LIFE-01", "R-LIFE-02")]
    if p and summary and owned and os.getenv("SHIELD_WARN_OWNER", "0") == "1":   # 2.12.4: say who holds the warning
        why, clear = {"R-LIFE-01": ("people may be inside with hazards", "the rack is empty or hazards are gone"),
                      "R-LIFE-02": ("the air is not breathable yet", "gas and oxygen are back to normal")}[owned[0]]
        return (f"HELD ON by the safety layer ({owned[0]}): {p[1]} stays 1 on rack {p[0]} because {why}; "
                f"clears when {clear} (now: {NEEDS[owned[0]][1](summary)})")[:200]
    if not p or not summary or not known:          # static gate, layer error, twin: the rule's own words
        return f"BLOCKED by {', '.join(verdict.rules) or 'shield'}: {name}={val}: {verdict.reason}"[:200]
    need = " and ".join(dict.fromkeys(NEEDS[r][0](summary) for r in known))
    now = "; ".join(dict.fromkeys(NEEDS[r][1](summary) for r in known))
    head = f"BLOCKED by {', '.join(known)}: {p[1]}={val} on rack {p[0]} needs "
    tail = f" first (now: {now})"
    room = 200 - len(head) - len(tail)
    return head + (need if len(need) <= room else need[:max(room - 3, 0)] + "...") + tail


# ---- 2.12.3: degraded permissions visible (flag SHIELD_DEGRADED). Works on the decision summary, like steer_reason.
_OCC_BAD = ("stale", "missing", "only ", "frozen")


def degraded(s: dict | None) -> dict | None:
    """Which actions this rack has lost, which sensor caused it, what restores it, and what still works. None if nothing."""
    if not s:
        return None
    unavailable, cause, restores, still = [], [], [], ["alarm", "evac_light"]
    occ_notes = [n for n in s.get("notes") or [] if "proximity" in n and any(k in n for k in _OCC_BAD)]
    if s.get("occupancy") == "unknown" and occ_notes:
        unavailable += ["gas_pump", "door_lock"]
        cause += occ_notes
        restores.append("fresh proximity readings showing the rack empty")
    if s.get("stale"):
        unavailable += [a for a in FAIL_CLOSED if a != "power_breaker" and a not in unavailable]
        cause.append("stale: " + ", ".join(n.split("-", 1)[1] for n in s["stale"]))
        restores.append("fresh readings from those sensors")
        still.append("power_breaker=1")
    if not unavailable:
        return None
    return {"unavailable": unavailable, "cause": "; ".join(cause), "restores": " and ".join(restores), "still_available": still}


# ---- 2.13.1: repeat monitor text (flag SHIELD_REPEAT). Reply only: it never sends anything.
def repeat_reason(name: str, value, verdict: Verdict, summary: dict | None, n: int, base: str) -> str:
    """2nd refusal of the same command: 'REPEATED: <base>'. 3rd+: say it will stay refused and name what to send."""
    if n < 2:
        return base
    p, known = parse(name), [r for r in verdict.rules if r in NEEDS]
    if n == 2 or not p or not summary or not known:
        return (f"REPEATED{'' if n == 2 else f' x{n}'}: " + base)[:200]
    val = int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == int(value) else value
    need = " and ".join(dict.fromkeys(NEEDS[r][0](summary) for r in known))
    send = ", ".join(f"{a}={v}" for a, v in verdict.repair) or need
    return f"REPEATED x{n}: {p[1]}={val} on rack {p[0]} stays refused until {need}; send {send} instead"[:200]
