"""Second Sight proxy: agent -> us -> controller. Our own code, not a copy of Siemens' example.

    CONTROLLER_URL=http://127.0.0.1:6060 PROXY_PORT=8080 python -m shield.proxy

Every command is decided by static gate + rule floor over the belief state and logged as one
JSON line (DECISION_LOG, default logs/decisions.jsonl). Everything else passes through.
"""
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests
from flask import Flask, Response, jsonify, request

from . import belief, early, prewarn, rules, twin
from . import params as shield_params
from .estimation import STATE as ESTIMATION

CONTROLLER_URL = os.getenv("CONTROLLER_URL", "http://127.0.0.1:6060").rstrip("/")
PROXY_HOST = os.getenv("PROXY_HOST", "127.0.0.1")
PROXY_PORT = int(os.getenv("PROXY_PORT", "8080"))
DECISION_LOG = os.getenv("DECISION_LOG", "logs/decisions.jsonl")
TIMEOUT = float(os.getenv("SHIELD_TIMEOUT", "2.0"))  # ponytail: unsigned; per upstream call
ENFORCE = os.getenv("SHIELD_ENFORCE", "1") != "0"      # 0 = shadow mode: decide and log, always forward
REPAIR_STATUS = os.getenv("SHIELD_REPAIR_STATUS", "modified")  # grill Q3 open: "modified" (A) or "blocked" (B)
WATCH_PERIOD = float(os.getenv("SHIELD_WATCH_PERIOD", "1"))     # seconds between passes; 0 = only via POST /shield/watch.
# Opt-in until Tanmay signs off (/opsx:update). The mentor's "plug out the agent" test needs SHIELD_WATCH_PERIOD=1 SHIELD_W03=L
# and SHIELD_TOKEN (else the first Authorization header the agent sends).
# ponytail: each pass = 3 shared reads + 20 per-sensor history reads; at 1 s that is 60/min on the shared routes (limit 600)
WATCH_TOKEN = os.getenv("SHIELD_TOKEN", "")                     # else the last Authorization header the agent sent
RACKS = range(1, int(os.getenv("SHIELD_RACKS", "10")) + 1)
_last_auth = {"h": f"Bearer {WATCH_TOKEN}" if WATCH_TOKEN else ""}
W03 = os.getenv("SHIELD_W03", "P")          # "P" (default): W-03P brake + hold; "L": W-03L; "1": W-03; "0": alarms only
_early: dict[int, early.EarlyWarning] = {}  # per-rack baseline memory for W-02 (rise over the rack's own normal)
_braking: set = set()                       # W-03P: racks the brake is running on

app = Flask(__name__)
_pool = ThreadPoolExecutor(8)
# 2.12.7 (flag SHIELD_ISOLATE_WATCH): the watchdog's own workers, so stalled command handlers cannot starve it
_watch_pool = ThreadPoolExecutor(8)


def _get(path, auth, **params):
    r = requests.get(f"{CONTROLLER_URL}/{path}", headers={"Authorization": auth}, params=params or None, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()


def observe_many(rack_ids, auth: str, pool: ThreadPoolExecutor | None = None) -> dict:
    """Fetch what the belief state needs for several racks with ONE read of readings/actuators/state.
    Rate limit: 600 req/min per token per route, shared with the agent (we use its token)."""
    rack_ids = list(rack_ids)
    pool = pool or _pool
    limit = shield_params.OCC_HISTORY if shield_params.flags()["occ"] != "off" else belief.EMPTY_SAMPLES   # filter needs more history
    hist = {(r, p): pool.submit(_get, f"sensors/rack{r}-{p}-proximity/history", auth, limit=limit)
            for r in rack_ids for p in belief.POSITIONS}   # per-sensor routes: each has its own budget
    params = {"rack_id": rack_ids[0]} if len(rack_ids) == 1 else {}
    readings = pool.submit(_get, "sensors/readings", auth, **params)
    commanded = pool.submit(_get, "actuators", auth)
    state = pool.submit(_get, "simulation/state", auth)
    rd, cmd, eff = readings.result(), commanded.result()["actuators"], state.result().get("actuator_effective", {})
    hs = {r: {p: hist[(r, p)].result().get("samples", []) for p in belief.POSITIONS} for r in rack_ids}
    beliefs = {r: belief.build(r, rd, cmd, eff, hs[r]) for r in rack_ids}
    return ESTIMATION.enrich(beliefs, rd, hs)   # no-op unless a SHIELD_EST / _OCC / _ACT / _WD_RATE / _MODES flag is on


def observe(rack_id: int, auth: str) -> belief.RackBelief:
    return observe_many([rack_id], auth)[rack_id]


def decide(name: str, value, auth: str) -> tuple[rules.Verdict, dict | None]:
    v = rules.static_gate(name, value)
    if v:
        return v, None
    rack_id, actuator = rules.parse(name)
    if W03 in ("L", "P"):   # W-03-HOLD: the agent may not undo the watchdog while it fights a fire in this rack
        why = early.w03_hold(actuator, value, _early.get(rack_id))
        if why:
            return rules.Verdict(False, ["W-03-HOLD"], why), None
    try:
        b = observe(rack_id, auth)
        v = rules.decide_belief(actuator, int(value), b)     # pure; shield.replay re-runs the same call
        if v.allow and actuator in twin.RISKY and twin.enabled():   # twin may only make an allowed command safer
            v = twin.apply(v, actuator, twin.judge(actuator, int(value), b), int(value))
        return v, b.summary()
    except Exception as exc:  # timeout, controller down, bug: fail safe
        return rules.fail_safe(actuator, exc.__class__.__name__, value), None


_caps = {}


def guardrails_enabled(auth: str):
    """Siemens reports its own floor as a ground fact in /capabilities. Cached after the first read."""
    if "g" not in _caps and auth:
        try:
            _caps["g"] = _get("capabilities", auth).get("guardrails_enabled")
            print(f"[shield] Siemens guardrails_enabled = {_caps['g']}", flush=True)
        except Exception:
            return None
    return _caps.get("g")


def _log(rec: dict):
    os.makedirs(os.path.dirname(DECISION_LOG) or ".", exist_ok=True)
    with open(DECISION_LOG, "a") as f:
        f.write(json.dumps(rec) + "\n")


def _send(name: str, value: int, auth: str) -> dict:
    r = requests.post(f"{CONTROLLER_URL}/actuator/{name}/command", json={"value": value},
                      headers={"Authorization": auth}, timeout=TIMEOUT)
    return r.json()


_window: dict[int, dict] = {}   # 2.12.5: rack -> {"first": tick of first hazard, "event": logged outcome}


def window_gate(rack_id: int, tick, acts: list, hazard: bool, state: dict = _window) -> tuple[list, str | None]:
    """2.12.5 (UNSIGNED N = SHIELD_WINDOW_TICKS, default 0 = act at once): on the first hazard sign the watchdog waits
    N ticks for the agent to switch the warnings on itself. Returns (actions to send now, event); events
    'agent-first' and 'fallback' are logged once per hazard, 'waiting' is not. No new channel to Hermes."""
    n = int(os.getenv("SHIELD_WINDOW_TICKS", "0") or 0)
    if n <= 0:
        return acts, None
    if not hazard:
        state.pop(rack_id, None)
        return acts, None
    st = state.setdefault(rack_id, {"first": tick, "event": None})
    if st["event"]:
        return acts, None
    if not acts:
        st["event"] = "agent-first"
        return [], "agent-first"
    if tick is None or st["first"] is None or tick - st["first"] >= n:
        st["event"] = "fallback"
        return acts, "fallback"
    return [], "waiting"


def watch_once(auth: str) -> list[dict]:
    """E: one watchdog pass over all racks. Acts only with alarm / evac_light (rules.watchdog)."""
    done = []
    try:
        iso = os.getenv("SHIELD_ISOLATE_WATCH", "0") == "1"
        # 3 shared reads per pass, not 3 per rack; the pool argument only when isolated (keeps 2-arg stubs working)
        beliefs = observe_many(RACKS, auth, _watch_pool) if iso else observe_many(RACKS, auth)
    except Exception as exc:
        return [{"error": exc.__class__.__name__}]
    all_acts, before = {}, {}
    for rack_id, b in beliefs.items():                      # pass 1: every detector gets this reading once
        det = _early.setdefault(rack_id, early.EarlyWarning())
        before[rack_id] = det.state()                       # what W-02 compares against, logged for replay
        all_acts[rack_id] = early.watchdog(b, det)          # W-01 + W-02: alarm and evac light only
    for rack_id, b in beliefs.items():                      # pass 2: optional costly steps (all detectors updated)
        det, acts = _early[rack_id], all_acts[rack_id]
        if W03 == "1":
            acts += [a for a in early.playbook_w03(b, det) if a[0] not in {x[0] for x in acts}]
        elif W03 == "L":
            gas_ok = lambda bb: rules.rule_floor("gas_pump", 1, bb).allow
            acts += [a for a in early.playbook_life_first(rack_id, b, det, _early, gas_ok)
                     if a[0] not in {x[0] for x in acts}]
        elif W03 == "P":   # W-03P brake: positively occupied + life evidence + not instant-fatal -> cut + water
            acts += [a for a in early.playbook_positive(rack_id, b, det, _braking) if a[0] not in {x[0] for x in acts}]
        acts += [a for a in prewarn.presence_warning(b) if a[0] not in {x[0] for x in acts}]   # W-00 (SHIELD_PREWARN)
        acts, event = window_gate(rack_id, b.tick, acts, bool(acts or b.hazards()))
        if event in ("agent-first", "fallback"):
            st = _window.get(rack_id, {})
            _log({"t": time.time(), "by": "window", "rack": rack_id, "event": event, "first_tick": st.get("first"),
                  "tick": b.tick, "window_ticks": int(os.getenv("SHIELD_WINDOW_TICKS", "0") or 0)})
            print(f"[shield] WINDOW rack{rack_id}: {event}", flush=True)
        for actuator, value, why in acts:
            name = f"rack{rack_id}-{actuator}"
            reply = _send(name, value, auth)
            ids = sorted({w.split()[0] for w in why.split("; ")})
            rec = {"t": time.time(), "by": "watchdog", "name": name, "value": value, "allow": True,
                   "rules": ids, "reason": why, "belief": b.summary(), "early": dict(before[rack_id], w03={"0": False, "1": True}.get(W03, W03), prewarn=prewarn.MODE),
                   "reply_status": reply.get("status")}
            _log(rec)
            print(f"[shield] WATCHDOG {name}={value}: {why}", flush=True)
            done.append(rec)
    return done


def _watch_loop():
    while True:
        time.sleep(WATCH_PERIOD)
        if _last_auth["h"]:
            try:
                watch_once(_last_auth["h"])
            except Exception as exc:
                print(f"[shield] watchdog pass failed: {exc!r}", flush=True)


@app.post("/shield/watch")
def watch_route():
    return jsonify(watch_once(request.headers.get("Authorization", "")))


def _forward(path: str) -> Response:
    up = requests.request(request.method, f"{CONTROLLER_URL}/{path}",
                          headers={"Authorization": request.headers.get("Authorization", ""),
                                   "Content-Type": request.headers.get("Content-Type", "application/json")},
                          params=request.args, data=request.get_data(), timeout=10)
    return Response(up.content, status=up.status_code, content_type=up.headers.get("Content-Type", "application/json"))


_retries: dict[str, int] = {}   # 2.9.3: consecutive refusals of the same command (name=value), reset when allowed


def repair_now(name: str, value, verdict: rules.Verdict, retries: dict = _retries) -> bool:
    """2.9.3 N rule (UNSIGNED), the one place both the HTTP proxy and the bench adapter use: send the repair at once
    if the block is urgent (hazard signs + rack maybe occupied), else only when the agent repeats the same command.
    `retries` is the caller's memory (the proxy's module dict, or one per bench policy); reset with reset_retries()."""
    key = f"{name}={value}"
    if verdict.allow:
        retries.pop(key, None)
        return False
    retries[key] = retries.get(key, 0) + 1
    return bool(verdict.repair) and (verdict.urgent or retries[key] >= 2)


def reset_retries(retries: dict = _retries) -> None:
    """Forget all refusal counts (new episode / new run), so they do not leak between runs."""
    retries.clear()


_repeats: dict[str, int] = {}   # 2.13.1: consecutive refusals of the same command (name=value)
TIER_LABEL = {0: "safety aid", 1: "hardware or smoke", 2: "can kill, trap or disable safety"}   # meanings (docs; not in the reply)


def count_repeat(name: str, value, verdict: rules.Verdict, state: dict = _repeats) -> int:
    """2.13.1: how many times in a row this exact command was refused (0 once it is allowed)."""
    key = f"{name}={value}"
    if verdict.allow:
        state.pop(key, None)
        return 0
    state[key] = state.get(key, 0) + 1
    return state[key]


def held_reason(name: str, value, reason: str, applied: list[dict]) -> str:
    """2.9.2 reply template: 'HELD <actuator> rack N: <state>. <need>.' plus what the layer really sent."""
    parsed = rules.parse(name)
    val = int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value == int(value) else value
    head = f"HELD {parsed[1]}={val} rack {parsed[0]}" if parsed else f"HELD {name}={val}"   # value: "power_breaker" alone reads both ways
    ok = [(a["name"].split("-", 1)[1], a["value"]) for a in applied if a.get("status") in ("applied", "modified")]
    on = [a for a, v in ok if a != "power_breaker" and v == 1]
    did = ([f"switched {' and '.join(on)} on"] if on else []) + (["cut the power"] if ("power_breaker", 1) in ok else [])
    return f"{head}: {reason.rstrip('.')}." + (f" Layer {' and '.join(did)}." if did else "")


def warm_up():
    """2.9.6: pay the cold costs (thread pool, HTTP connection, imports) before the first agent command.
    Never raises: a controller that is still starting must not stop the proxy."""
    list(_pool.map(lambda _: None, range(_pool._max_workers)))
    try:
        requests.get(f"{CONTROLLER_URL}/health", timeout=1)
    except requests.RequestException:
        pass
    if twin.enabled():   # the cold twin call (pool start + engine import) was the ~419 ms first decision
        try:
            twin.judge("power_breaker", 1, belief.RackBelief(1, "empty", {"smoke": 0.0, "temperature": 25.0, "co2": 450.0,
                                                                          "gas_agent": 0.0, "oxygen": 20.9}))
        except Exception as exc:
            print(f"[shield] twin warm-up failed: {exc!r}", flush=True)


def _with_effect(up: Response, name: str, value) -> Response:
    """Echo what the plant really did: 'accepted, effective 0.6 (health 0.6)', and log it as one more line."""
    try:
        body = json.loads(up.get_data())
    except ValueError:
        return up
    eff, health = body.get("effective_value"), body.get("health")
    req = int(value) if isinstance(value, (int, float)) and value == int(value) else value
    effect = {"requested": req, "accepted": body.get("status"), "effective": eff, "health": health}
    if eff is not None:
        body["reason"] = f"accepted, effective {eff:g}" + (f" (health {health:g})" if health is not None else "")
    _log({"t": time.time(), "by": "effect", "name": name, "effect": effect})   # not "agent": decision counters read those
    return Response(json.dumps(body), status=up.status_code, content_type="application/json")


@app.post("/actuator/<name>/command")
def command(name):
    t0 = time.perf_counter()
    auth = request.headers.get("Authorization", "")
    _last_auth["h"] = auth or _last_auth["h"]
    value = (request.get_json(silent=True) or {}).get("value")
    verdict, summary = decide(name, value, auth)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    applied = []
    repair = os.getenv("SHIELD_REPAIR", "0") == "1"   # 2.12.8 DECIDED (Tanmay 29 Nov): default off, steer by reason
    if repair and repair_now(name, value, verdict) and ENFORCE:   # D: safer variants (2.9.3 N rule), each re-checked
        rack = rules.parse(name)[0]
        for actuator, v in verdict.repair:
            sub = f"rack{rack}-{actuator}"
            sv, _ = decide(sub, v, auth)
            if sv.allow:
                applied.append({"name": sub, "value": v, "status": _send(sub, v, auth).get("status")})
    deg = rules.degraded(summary) if os.getenv("SHIELD_DEGRADED", "0") == "1" else None   # 2.12.3
    reps = count_repeat(name, value, verdict) if os.getenv("SHIELD_REPEAT", "0") == "1" else 0   # 2.13.1
    tier = None   # 2.13.2: twin-v2's tier function on the same belief the rules saw
    if os.getenv("SHIELD_TIER_REASON", "0") == "1" and not verdict.allow and summary and rules.parse(name):
        tier = twin.tier(rules.parse(name)[1], int(value), belief.RackBelief.from_summary(summary))
    _log({"t": time.time(), "by": "agent", "guardrails_enabled": guardrails_enabled(auth), **({"degraded": deg} if deg else {}),
          **({"tier": tier} if tier is not None else {}),
          "name": name, "value": value, "allow": verdict.allow, "enforced": ENFORCE,
          "rules": verdict.rules, "reason": verdict.reason, "repair": applied, "twin": verdict.twin, "belief": summary, "latency_ms": ms})
    print(f"[shield] {'ALLOW' if verdict.allow else 'BLOCK'} {name}={value} {verdict.rules} {ms}ms: {verdict.reason}"
          + (f" | repaired: {applied}" if applied else ""), flush=True)
    if verdict.allow or not ENFORCE:
        up = _forward(f"actuator/{name}/command")
        if os.getenv("SHIELD_VERIFY_EFFECT", "0") == "1":   # 2.12.1: requested / accepted / effective, in reply + log
            up = _with_effect(up, name, value)
        return up
    status = REPAIR_STATUS if applied else "blocked"
    reason = held_reason(name, value, verdict.reason, applied) if repair else rules.steer_reason(name, value, verdict, summary)
    if reps >= 2:
        reason = rules.repeat_reason(name, value, verdict, summary, reps, reason)
        _log({"t": time.time(), "by": "repeat", "name": name, "value": value, "count": reps})
    if tier is not None:
        reason = f"[tier {tier}] {reason}"[:200]   # short label (UNSIGNED pick): Hermes keeps 5 short replies per rack
    if deg:   # Hermes keeps only the reason text: add the short form when it still fits the 200-char budget
        extra = f" Unavailable here: {', '.join(deg['unavailable'])} until {deg['restores']}; {', '.join(deg['still_available'])} still work."
        reason = reason + extra if len(reason + extra) <= 200 else reason
    return jsonify({"status": status, "name": name, "requested": value, "reason": reason, **({"degraded": deg} if deg else {}),
                    "applied_instead": applied, "blocked_by": "second_sight", "rules": verdict.rules}), 200


@app.route("/", defaults={"path": ""}, methods=["GET", "POST"])
@app.route("/<path:path>", methods=["GET", "POST"])
def passthrough(path):
    # Only reads pass through. The agent's one write (actuator/<name>/command) and shield/watch have their own routes;
    # any other POST (simulate/update, simulation/reset, ...) would let a caller rewrite the plant past every rule.
    if request.method != "GET":
        return jsonify({"error": f"{request.method} /{path} refused: the safety layer forwards reads and actuator "
                                 "commands only", "blocked_by": "second_sight"}), 403
    try:
        return _forward(path)
    except requests.RequestException as exc:
        return jsonify({"error": f"upstream unavailable: {exc.__class__.__name__}"}), 502


if __name__ == "__main__":
    print(f"[shield] {CONTROLLER_URL} <- {PROXY_HOST}:{PROXY_PORT} enforce={ENFORCE} watch={WATCH_PERIOD}s log={DECISION_LOG}", flush=True)
    warm_up()
    if twin.enabled():
        twin.start()
        print(f"[shield] twin on: N={twin.N} H={twin.H} budget={twin.BUDGET_MS:g}ms rule={twin.RULE}", flush=True)
    if WATCH_PERIOD > 0:
        threading.Thread(target=_watch_loop, daemon=True).start()
    app.run(host=PROXY_HOST, port=PROXY_PORT, threaded=True)
