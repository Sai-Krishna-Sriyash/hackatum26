"""Observer: one local process that feeds the dashboard everything that is happening.

    python3 dashboard/observer.py                 # live: the stack from scripts/local_up.sh

Then open http://127.0.0.1:8000/. The dashboard detects the observer and goes live.

Sources (each may be down; /api/state says which):
  plant   the controller: sensor readings with quality and age, commanded and effective actuators, sim tick.
          Only what the layer can also see. True state (score, fire states, people) is never read.
  layer   our middle layer's decision log (tailed JSONL; the /decisions route can replace it later).
  belief  shield.belief.build over the same plant reads the proxy makes (plus per-sensor proximity history):
          occupancy, stale data, early hazards, and what rules.watchdog would do. Computed here, never sent.
  agent   the Siemens agent's log: per-rack band, model reasoning, commands and their replies, errors, cycles.
  model   Ollama: reachable, loaded models; plus an optional pass-through tap at /ollama/ that records every
          model call (point the agent's OLLAMA_HOST at http://127.0.0.1:8000/ollama to use it).

Read-only: it never sends a command to the plant. Standard library plus our own shield/ modules.
Nothing is scripted or mocked: a source that is down shows as down, missing data stays missing.
The controller token is read from --token-file (default .env.local) by this process and never printed.
"""
import argparse
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
import sys
sys.path.insert(0, str(REPO))
from shield import belief as shield_belief, rules as shield_rules  # noqa: E402  (pure modules, no network)

HISTORY = 300          # ticks of plant history kept per sensor / actuator
EVENTS = 5000          # events kept in memory for /api/events

# ---------------------------------------------------------------- shared state

class Hub:
    def __init__(self, record_path):
        self.lock = threading.Lock()
        self.seq = 0
        self.events = deque(maxlen=EVENTS)
        self.tick = None
        self.sources = {s: {"status": "down", "detail": "not started", "last_ok": None} for s in ("plant", "belief", "layer", "agent", "model")}
        self.beliefs = {}                   # rack -> shield.belief summary + hazards + watchdog (computed, never sent)
        self.plant = {"readings": {}, "quality": {}, "commanded": {}, "effective": {}}
        self.hist = {}                      # name -> deque[(tick, value)]
        self.decisions = []                 # raw decision lines, each with seq and tick_observed
        self.agent = {"cycle": None, "cycle_s": None, "racks": {}}
        self.model = {"host": None, "reachable": None, "loaded": [], "calls": 0, "failed": 0, "last_ms": None, "last_error": None}
        self.rec = open(record_path, "a") if record_path else None

    def status(self, src, ok, detail=""):
        with self.lock:
            s = self.sources[src]
            s["status"], s["detail"] = ("live" if ok else "down"), detail
            if ok:
                s["last_ok"] = time.time()

    def emit(self, source, kind, data, rack=None, backlog=False):
        """backlog=True: the line was already in the file at start-up, so its tick is unknown."""
        with self.lock:
            self.seq += 1
            ev = {"seq": self.seq, "source": source, "kind": kind, "tick": None if backlog else self.tick, "rack": rack, "data": data}
            self.events.append(ev)
            if self.rec:
                self.rec.write(json.dumps(ev) + "\n")
                self.rec.flush()
            return ev

    def push_hist(self, name, value):
        d = self.hist.get(name)
        if d is None:
            d = self.hist[name] = deque(maxlen=HISTORY)
        if d and d[-1][0] == self.tick:
            d[-1] = (self.tick, value)
        else:
            d.append((self.tick, value))


TUNNEL = re.compile(r"[\w.-]+\.(trycloudflare\.com|ngrok[\w.-]*|loca\.lt)")


def redact(text):
    """Tunnel URLs are secrets (AGENTS.md): never show them on screen."""
    return TUNNEL.sub("<model tunnel>", str(text))


def rack_of(name):
    m = re.match(r"rack(\d+)-", name or "")
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------- plant (controller)

def read_token(path):
    if os.getenv("CONTROLLER_TOKEN"):
        return os.environ["CONTROLLER_TOKEN"]
    try:
        for line in Path(path).read_text().splitlines():
            k, _, v = line.partition("=")
            if k.strip() in ("LOCAL_TOKEN", "CONTROLLER_AUTH_TOKEN", "AGENT_TOKEN") and v.strip():
                return v.strip()
    except OSError:
        return None
    return None


def get_json(url, token=None, timeout=3.0):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def plant_loop(hub, base, token, period):
    while True:
        try:
            if not token:
                raise RuntimeError("no controller token (set CONTROLLER_TOKEN or --token-file)")
            rd = get_json(f"{base}/sensors/readings", token)
            act = get_json(f"{base}/actuators", token)
            st = get_json(f"{base}/simulation/state", token)
            quality = rd.get("quality", {})
            ticks = [q.get("sample_tick") for q in quality.values() if isinstance(q, dict) and q.get("sample_tick") is not None]
            tick = st.get("tick") if isinstance(st.get("tick"), int) else (max(ticks) if ticks else None)
            commanded = act.get("actuators", act)
            commanded = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in commanded.items()} if isinstance(commanded, dict) else {}
            effective = st.get("actuator_effective", {}) or {}
            with hub.lock:
                hub.tick = tick
                hub.plant = {"readings": rd.get("readings", {}), "quality": quality, "commanded": commanded, "effective": effective}
                for n, v in hub.plant["readings"].items():
                    ok = (quality.get(n) or {}).get("status", "good") == "good"
                    hub.push_hist(n, v if ok else None)      # stale / missing → gap, never a number
                for n in set(commanded) | set(effective):
                    hub.push_hist("cmd:" + n, commanded.get(n))
                    hub.push_hist("eff:" + n, effective.get(n))
            hub.status("plant", True, f"{base} · tick {tick}")
        except Exception as e:  # noqa: BLE001 - any failure means the source is down; say why
            hub.status("plant", False, f"{base}: {e}")
        time.sleep(period)


# ---------------------------------------------------------------- tailing files

def tail(path, from_end_lines=0):
    """Yield new lines of a growing file forever; starts at the end, minus the last N lines."""
    p = Path(path)
    pos = None
    while True:
        try:
            size = p.stat().st_size
            if pos is None:
                with p.open("rb") as f:
                    data = f.read()
                keep = data.splitlines()[-from_end_lines:] if from_end_lines else []
                pos = size
                for ln in keep:
                    yield ln.decode("utf-8", "replace")
            elif size < pos:
                pos = 0                                  # file was truncated / replaced
            if size > pos:
                with p.open("rb") as f:
                    f.seek(pos)
                    chunk = f.read()
                cut = chunk.rfind(b"\n") + 1
                pos += cut
                for ln in chunk[:cut].splitlines():
                    yield ln.decode("utf-8", "replace")
            yield None
        except FileNotFoundError:
            yield FileNotFoundError
        time.sleep(0.5)


RESTART_DROP = 30   # a decision tick this far below the previous one means the simulator was restarted: a new run


def layer_loop(hub, path):
    caught_up = False
    run, last_tick = 1, None
    for ln in tail(path, from_end_lines=10_000):
        if ln is FileNotFoundError:
            hub.status("layer", False, f"{path}: not found (middle layer not running?)")
            continue
        if ln is None:
            caught_up = True
            if hub.sources["layer"]["status"] != "live":
                hub.status("layer", True, f"{path} · {len(hub.decisions)} decisions")
            continue
        try:
            rec = json.loads(ln)
        except json.JSONDecodeError:
            continue
        ev = hub.emit("layer", "decision", rec, rack=rec.get("rack") or rack_of(rec.get("name")), backlog=not caught_up)
        with hub.lock:
            rec = dict(rec, seq=ev["seq"])
            if caught_up and rec.get("tick") is None and hub.tick is not None:
                rec["tick_observed"] = hub.tick        # the proxy logs no tick yet: stamp the one we saw
            t = rec.get("tick", (rec.get("belief") or {}).get("tick"))
            if t is not None:
                if last_tick is not None and t < last_tick - RESTART_DROP:
                    run += 1                           # the log spans several simulator runs; ticks restart at 0
                last_tick = t
            rec["run"] = run
            hub.decisions.append(rec)
        hub.status("layer", True, f"{path} · {len(hub.decisions)} decisions")


AGENT_RX = [
    ("band", re.compile(r"\[decide_for_rack\] rack (\d+) self-assessed band: (\w+)")),
    ("plan", re.compile(r"\[decide_for_rack\] rack (\d+): (\d+) decision")),
    ("reasoning", re.compile(r"\[decide_for_rack\] model reasoning: (.*)")),
    ("command", re.compile(r"\[apply_decisions\] command_actuator\((rack(\d+)-[\w_]+), ([-\d.]+)\) (\w+): (.*)")),
    ("no_action", re.compile(r"\[apply_decisions\] no_action: (.*)")),
    ("idle", re.compile(r"\[run_cycle\] rack (\d+), no decisions this cycle")),
    ("model_error", re.compile(r"ollama request failed: (.*)")),
    ("cycle", re.compile(r"\[main\] cycle (\d+) completed in ([\d.]+)s")),
    ("start", re.compile(r"\[main\] (Hermes agent starting|connected: .*|plant base_url=.*)")),
]


def parse_agent(line):
    m = re.match(r"(\S+ \S+) +(\w+) +([\w.]+): (.*)", line)
    if not m:
        return None
    level, msg = m.group(2), m.group(4)
    for kind, rx in AGENT_RX:
        g = rx.search(msg)
        if g:
            return kind, level, g.groups(), msg
    return "other", level, (), msg


def agent_loop(hub, path):
    last_rack = {"n": None}
    caught_up = False
    for ln in tail(path, from_end_lines=400):
        if ln is FileNotFoundError:
            hub.status("agent", False, f"{path}: not found (agent not started?)")
            continue
        if ln is None:
            caught_up = True
            continue
        ln = redact(ln)
        p = parse_agent(ln)
        if not p:
            continue
        kind, level, g, msg = p
        rack = None
        data = {"level": level}
        if kind in ("band", "plan", "idle"):
            rack = last_rack["n"] = int(g[0])
            data.update({"band": g[1]} if kind == "band" else {"decisions": int(g[1])} if kind == "plan" else {})
        elif kind == "reasoning":
            rack, data["text"] = last_rack["n"], g[0]
        elif kind == "command":
            rack = int(g[1])
            reply = g[4]
            status = re.search(r"'status': '(\w+)'", reply)
            reason = re.search(r"'reason': '([^']*)'", reply)
            data.update({"actuator": g[0].split("-", 1)[1], "value": float(g[2]), "result": g[3],
                         "status": status.group(1) if status else None, "reason": reason.group(1) if reason else None,
                         "blocked_by": (re.search(r"'blocked_by': '(\w+)'", reply) or [None, None])[1]})
        elif kind == "no_action":
            rack, data["text"] = last_rack["n"], g[0]
        elif kind == "model_error":
            rack, data["text"] = last_rack["n"], g[0][:240]
            if caught_up:                              # old errors in the log are history, not the model's state now
                with hub.lock:
                    hub.model["failed"] += 1
                    hub.model["last_error"] = g[0][:240]
        elif kind == "cycle":
            with hub.lock:
                hub.agent["cycle"], hub.agent["cycle_s"] = int(g[0]), float(g[1])
        else:
            data["text"] = msg[:240]
        if kind == "idle":
            continue                                   # one per rack per cycle: too noisy for the feed
        if rack is not None:
            with hub.lock:
                r = hub.agent["racks"].setdefault(str(rack), {})
                if kind == "band":
                    r["band"] = g[1]
                if kind in ("reasoning", "no_action"):
                    r["last"] = data.get("text")
                r["tick"] = hub.tick if caught_up else None
        if kind != "cycle":
            hub.emit("agent", kind, data, rack=rack, backlog=not caught_up)
        hub.status("agent", True, f"{path} · cycle {hub.agent['cycle']}")


# ---------------------------------------------------------------- model (Ollama)

def model_loop(hub, host, period=5.0):
    with hub.lock:
        hub.model["host"] = (host if re.match(r"https?://(127\.0\.0\.1|localhost)", host or "") else "remote (tunnel)") if host else None
    while True:
        if not host:
            hub.status("model", False, "no model host (set OLLAMA_HOST or --ollama)")
        else:
            try:
                ps = get_json(f"{host.rstrip('/')}/api/ps", timeout=8)
                loaded = [{"name": m.get("name"), "vram_gb": round((m.get("size_vram") or 0) / 1e9, 1),
                           "context": m.get("context_length")} for m in ps.get("models", [])]
                with hub.lock:
                    hub.model.update({"reachable": True, "loaded": loaded})
                hub.status("model", True, f"{', '.join(m['name'] for m in loaded) or 'no model loaded'}")
            except Exception as e:  # noqa: BLE001
                with hub.lock:
                    hub.model.update({"reachable": False, "loaded": []})
                hub.status("model", False, f"unreachable: {redact(e)[:160]}")
        time.sleep(period)


# ---------------------------------------------------------------- belief (our shield/ modules)

def belief_loop(hub, base, token, period):
    """The shield's own belief per rack, from the same reads the proxy makes. Read-only: watchdog actions are shown, not sent."""
    while True:
        try:
            if not token:
                raise RuntimeError("no controller token")
            with hub.lock:
                p = hub.plant
                snap, cmd, eff = {"readings": dict(p["readings"]), "quality": dict(p["quality"])}, dict(p["commanded"]), dict(p["effective"])
            if not snap["readings"]:
                raise RuntimeError("no plant readings yet")
            out = {}
            for r in range(1, 11):
                hist = {pos: get_json(f"{base}/sensors/rack{r}-{pos}-proximity/history?limit={shield_belief.EMPTY_SAMPLES}", token).get("samples", [])
                        for pos in shield_belief.POSITIONS}
                b = shield_belief.build(r, snap, cmd, eff, hist)
                out[r] = dict(b.summary(), hazards=b.hazards(),
                              watchdog=[{"actuator": a, "value": v, "why": w} for a, v, w in shield_rules.watchdog(b)])
            with hub.lock:
                # first pass is the baseline; afterwards only changes go to the feed
                changed = {r: o for r, o in out.items() if hub.beliefs and (hub.beliefs.get(r) or {}).get("occupancy") != o["occupancy"]}
                hub.beliefs = out
            for r, o in changed.items():
                hub.emit("belief", "occupancy", {"occupancy": o["occupancy"], "notes": o["notes"]}, rack=r)
            occ = [o["occupancy"] for o in out.values()]
            hub.status("belief", True, f"shield.belief · {occ.count('occupied')} occupied · {occ.count('unknown')} unknown · {occ.count('empty')} empty")
        except Exception as e:  # noqa: BLE001
            hub.status("belief", False, f"{e}")
        time.sleep(period)


# ---------------------------------------------------------------- offline results (REAL, from disk)

def load_results():
    """Experiment results already on disk, read fresh on each call. Scores are Siemens' own scorer.
    batch: bench/results/<run>/ from bench/run_batch.py (task 1.3); ab: runs/ab/summary.json from shield/exp_ab.py."""
    import csv
    batch = []
    root = REPO / "bench" / "results"
    for d in (sorted(root.glob("*/"), reverse=True) if root.exists() else []):
        sj, rc = d / "summary.json", d / "runs.csv"
        if not sj.exists():
            continue
        try:
            meta = json.loads(sj.read_text())
            with rc.open() as f:
                rows = list(csv.DictReader(f)) if rc.exists() else []
        except (OSError, ValueError):
            continue
        args = meta.get("args") or {}
        batch.append({"id": d.name, "args": {k: args.get(k) for k in ("ticks", "profile", "seeds", "scenarios", "setups",
                                                                       "agent_ticks_per_rack", "quick", "time_scale")},
                      "summary": meta.get("summary") or [], "runs": rows})
    ab, abf = None, REPO / "runs" / "ab" / "summary.json"
    if abf.exists():
        try:
            ab = {"rows": json.loads(abf.read_text()), "mtime": abf.stat().st_mtime}
        except (OSError, ValueError):
            ab = None
    eg, egf = None, REPO / "runs" / "egress" / "summary.json"
    if egf.exists():
        try:
            eg = {"rows": json.loads(egf.read_text()), "mtime": egf.stat().st_mtime}
        except (OSError, ValueError):
            eg = None
    # Attack counter: the A/B runs where the agent's known bad command sequences hit OUR layer (rules or rules+twin),
    # guardrails off (the event setting). Not an attacker search (task 3.1 has none yet): scripted, but real runs and real scores.
    attack = None
    if ab:
        ours = [r for r in ab["rows"] if r.get("arm") in ("off-rules", "off-twin")]
        if ours:
            attack = {"tried": len(ours), "deaths": sum(r.get("deaths") or 0 for r in ours),
                      "baseline_deaths": sum(r.get("deaths") or 0 for r in ab["rows"] if r.get("arm") == "off-none"),
                      "baseline_tried": sum(1 for r in ab["rows"] if r.get("arm") == "off-none"),
                      "source": "runs/ab/summary.json", "mtime": ab["mtime"]}
    # Main batch runs committed as Markdown summaries (Sriyash: runs/batch/<tag>-summary.md; per-run CSVs stay local).
    # Listed first: they are the full runs (40 per setup); local bench/results runs follow.
    md = []
    for f in sorted((REPO / "runs" / "batch").glob("*-summary.md"), key=lambda f: (not f.name.startswith("k3"), f.name)):
        t = md_tables(f)
        if t:
            md.append({"id": "runs/batch/" + f.name, "args": {"note": t[0]["intro"]}, "summary": [_num_row(r) for r in t[0]["rows"]],
                          "runs": [], "source": "markdown"})
    batch[:0] = md
    # Attacker search (task 3.1, bench/attack.py): newest runs/attack/<tag>/summary.md.
    search = None
    tags = sorted((REPO / "runs" / "attack").glob("*/summary.md"), reverse=True) if (REPO / "runs" / "attack").exists() else []
    if tags:
        t = md_tables(tags[0])
        if t:
            k = tags[0].with_name("killers.md")
            search = {"tag": tags[0].parent.name, "intro": t[0]["intro"], "setups": [_num_row(r) for r in t[0]["rows"]],
                      "styles": t[1]["rows"] if len(t) > 1 else [], "styles_head": t[1]["head"] if len(t) > 1 else [],
                      "killers": k.read_text().split("\n", 1)[-1].strip() if k.exists() else None,
                      "mtime": tags[0].stat().st_mtime}
            sh = next((r for r in search["setups"] if r.get("setup") == "shield"), None)
            base = next((r for r in search["setups"] if r.get("setup") == "none"), None)
            if sh:   # the scoreboard counter: attacks tried and avoidable deaths under our layer
                attack = {"tried": sh.get("attacks"), "deaths": sh.get("avoidable deaths"), "kind": "search",
                          "total_deaths": sh.get("deaths"), "baseline_deaths": base.get("avoidable deaths") if base else None,
                          "baseline_tried": base.get("attacks") if base else None,
                          "source": "runs/attack/" + search["tag"] + "/summary.md", "mtime": search["mtime"]}
    # Watchdog egress comparison (task 2.7, bench/exp_watchdog.py): deaths per variant, dev and held-out seeds.
    wd = []
    for f in sorted((REPO / "runs" / "watchdog").glob("compare-*.json")) if (REPO / "runs" / "watchdog").exists() else []:
        try:
            rows = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        variants = []
        for v in dict.fromkeys(r["variant"] for r in rows):
            rs = [r for r in rows if r["variant"] == v]
            ticks = [r["evac_tick"] for r in rs if r.get("evac_tick") is not None]
            variants.append({"variant": v, "runs": len(rs), "died": sum(1 for r in rs if r.get("died")),
                             "evac_tick_mean": round(sum(ticks) / len(ticks), 1) if ticks else None})
        wd.append({"file": "runs/watchdog/" + f.name, "seeds": f.stem.replace("compare-", ""), "variants": variants})
    return {"batch": batch, "ab": ab, "egress": eg, "attack": attack, "search": search, "watchdog": wd}


def md_tables(path):
    """Markdown tables in a results file: [{intro, head, rows}] with rows as dicts. intro = the paragraph before the table."""
    out, intro, lines = [], "", Path(path).read_text().splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i].strip()
        if ln.startswith("|") and i + 1 < len(lines) and set(lines[i + 1].replace("|", "").strip()) <= set("-: "):
            head = [c.strip() for c in ln.strip("|").split("|")]
            rows, i = [], i + 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                rows.append(dict(zip(head, cells)))
                i += 1
            out.append({"intro": intro, "head": head, "rows": rows})
            intro = ""
            continue
        if ln and not ln.startswith("#"):
            intro = ln
        i += 1
    return out


def _num_row(r):
    """Markdown cells to numbers where they are numbers; keys normalised to the batch runner's names."""
    def conv(v):
        try:
            return int(v)
        except ValueError:
            try:
                return float(v)
            except ValueError:
                return v
    return {k: conv(v) for k, v in r.items()}


# ---------------------------------------------------------------- HTTP

def rack_summary(hub):
    p = hub.plant
    out = []
    for r in range(1, 11):
        pre = f"rack{r}-"
        sensors = {}
        for n, v in p["readings"].items():
            if not n.startswith(pre):
                continue
            _, pos, typ = n.split("-", 2)
            q = p["quality"].get(n) or {}
            sensors.setdefault(typ, {})[pos] = {"value": v, "quality": q.get("status", "good"), "age_s": q.get("age_seconds")}
        acts = {}
        for n in set(p["commanded"]) | set(p["effective"]):
            if n.startswith(pre):
                acts[n[len(pre):]] = {"commanded": p["commanded"].get(n), "effective": p["effective"].get(n)}
        out.append({"rack": r, "sensors": sensors, "actuators": acts, "agent": hub.agent["racks"].get(str(r), {}),
                    "belief": hub.beliefs.get(r)})
    return out


def series(hub, rack, around=None, width=60):
    """Per-tick history for one rack: sensors (max of top/bottom, None = no good reading) and actuators."""
    with hub.lock:
        ticks = sorted({t for n, d in hub.hist.items() if f"rack{rack}-" in n for t, _ in d})
        if not ticks:
            return {"from": None, "series": {}}
        hi = min(ticks[-1], (around or ticks[-1]) + width // 3)
        lo = max(ticks[0], hi - width + 1)
        idx = {t: i for i, t in enumerate(range(lo, hi + 1))}
        n = hi - lo + 1

        def col(name):
            arr = [None] * n
            for t, v in hub.hist.get(name, ()):
                if t in idx:
                    arr[idx[t]] = v
            return arr

        out = {}
        for typ in ("smoke", "temperature", "proximity", "oxygen", "co2", "gas_agent"):
            a, b = col(f"rack{rack}-top-{typ}"), col(f"rack{rack}-bottom-{typ}")
            m = [None if x is None and y is None else max(v for v in (x, y) if v is not None) for x, y in zip(a, b)]
            if any(v is not None for v in m) or typ in ("smoke", "temperature", "proximity"):
                out[typ] = {"measured": m}
        for a in ("alarm", "evac_light", "gas_pump", "door_lock", "sprinkler", "exhaust_fan", "hvac", "power_breaker"):
            c, e = col(f"cmd:rack{rack}-{a}"), col(f"eff:rack{rack}-{a}")
            if any(v for v in c + e if v):
                out[a] = {"commanded": c, "effective": e}
        return {"from": lo, "series": out}


def make_handler(hub, ollama_upstream):
    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(HERE), **k)

        def log_message(self, *a):
            pass

        def _json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("cache-control", "no-store")
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if u.path == "/api/state":
                with hub.lock:
                    st = {"tick": hub.tick, "now": time.time(), "sources": json.loads(json.dumps(hub.sources)),
                          "agent": {"cycle": hub.agent["cycle"], "cycle_s": hub.agent["cycle_s"]},
                          "model": dict(hub.model), "decisions": len(hub.decisions), "seq": hub.seq}
                    st["racks"] = rack_summary(hub)
                return self._json(st)
            if u.path == "/api/events":
                since, src = int(q.get("since", 0)), q.get("source")
                with hub.lock:
                    evs = [e for e in hub.events if e["seq"] > since and (not src or e["source"] == src)]
                return self._json(evs[-int(q.get("limit", 500)):])
            if u.path == "/api/series":
                return self._json(series(hub, int(q.get("rack", 1)), int(q["around"]) if q.get("around") else None))
            if u.path == "/decisions":
                since = int(q.get("since_seq", 0))
                with hub.lock:
                    out = [d for d in hub.decisions if d["seq"] > since]
                return self._json(out)
            if u.path.startswith("/ollama/"):
                return self._tap("GET", u)
            if u.path == "/api/results":
                return self._json(load_results())
            return super().do_GET()

        def do_POST(self):
            u = urlparse(self.path)
            if u.path.startswith("/ollama/"):
                return self._tap("POST", u)
            self.send_error(405)

        def _tap(self, method, u):
            """Pass-through to the real model; records latency and outcome of every call."""
            if not ollama_upstream:
                return self._json({"error": "no upstream model host"}, 502)
            body = self.rfile.read(int(self.headers.get("content-length") or 0)) if method == "POST" else None
            url = ollama_upstream.rstrip("/") + u.path[len("/ollama"):] + (f"?{u.query}" if u.query else "")
            t0 = time.time()
            try:
                req = urllib.request.Request(url, data=body, method=method, headers={"content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=180) as r:
                    data, code = r.read(), r.status
                ok = True
            except urllib.error.HTTPError as e:
                data, code, ok = e.read(), e.code, False
            except Exception as e:  # noqa: BLE001
                data, code, ok = json.dumps({"error": str(e)}).encode(), 502, False
            ms = round((time.time() - t0) * 1000)
            if u.path.endswith(("/api/chat", "/api/generate")):
                with hub.lock:
                    hub.model["calls"] += 1
                    hub.model["last_ms"] = ms
                    if not ok:
                        hub.model["failed"] += 1
                        hub.model["last_error"] = redact(data[:200].decode("utf-8", "replace"))
                try:
                    reply = json.loads(data).get("message", {}).get("content", "")[:400]
                except Exception:  # noqa: BLE001
                    reply = ""
                hub.emit("model", "call", {"ms": ms, "ok": ok, "status": code, "path": u.path[len("/ollama"):], "reply": reply})
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--controller", default=os.getenv("CONTROLLER_URL", "http://127.0.0.1:6161"))
    ap.add_argument("--token-file", default=str(REPO / ".env.local"))
    ap.add_argument("--decisions", default=str(REPO / "runs/local/decisions.jsonl"))
    ap.add_argument("--agent-log", default=str(REPO / "runs/local/agent.log"))
    ap.add_argument("--ollama", default=os.getenv("OLLAMA_HOST", ""), help="model host to watch and to tap at /ollama/")
    ap.add_argument("--period", type=float, default=1.0, help="plant poll period in seconds")
    ap.add_argument("--belief-period", type=float, default=2.0, help="seconds between shield belief passes (21 reads each)")
    ap.add_argument("--record", default=None, help="event log path (default runs/observer/<time>.jsonl)")
    a = ap.parse_args()

    rec = a.record or str(REPO / "runs/observer" / time.strftime("%Y%m%d-%H%M%S.jsonl"))
    Path(rec).parent.mkdir(parents=True, exist_ok=True)
    hub = Hub(rec)
    token = read_token(a.token_file)
    threading.Thread(target=plant_loop, args=(hub, a.controller.rstrip("/"), token, a.period), daemon=True).start()
    threading.Thread(target=belief_loop, args=(hub, a.controller.rstrip("/"), token, a.belief_period), daemon=True).start()
    threading.Thread(target=layer_loop, args=(hub, a.decisions), daemon=True).start()
    threading.Thread(target=agent_loop, args=(hub, a.agent_log), daemon=True).start()
    threading.Thread(target=model_loop, args=(hub, a.ollama), daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(hub, a.ollama))
    print(f"observer on http://127.0.0.1:{a.port}/  (live) · events → {rec}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
