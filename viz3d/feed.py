"""Feed + static server for the 3D view (task 7.2). Read-only: it never sends a command.

    .venv/bin/python -m viz3d.feed            # then open http://127.0.0.1:8300/

Serves:
  /                       the 3D page (viz3d/ static files)
  /api/live?since=<n>     live frame from the controller + decision log: all 200 sensor readings with quality
                          and age, all 80 commanded and effective actuators, controller guardrails_enabled,
                          shield.belief per rack (occupancy, data_ok, stale, ages, notes, hazards, watchdog),
                          and decision-log lines after line n. True fire state and true occupancy are NEVER sent.
  /api/runs               real shield/runlog.py run files under runs/ (optional replay)
  /runs/<relpath>         one of those real run/decision JSONL files

The controller token is read by this process from $CONTROLLER_TOKEN or .env.local (LOCAL_TOKEN,
CONTROLLER_AUTH_TOKEN, AGENT_TOKEN) and never sent to the browser or printed. Binds 127.0.0.1 only.
"""
import argparse
import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
RUNS = REPO / "runs"
sys.path.insert(0, str(REPO))
from shield import belief as shield_belief, rules as shield_rules  # noqa: E402  (pure modules, no network)


def read_token(path):
    if os.getenv("CONTROLLER_TOKEN"):
        return os.environ["CONTROLLER_TOKEN"]
    try:
        for ln in open(path):
            k, _, v = ln.partition("=")
            if k.strip() in ("LOCAL_TOKEN", "CONTROLLER_AUTH_TOKEN", "AGENT_TOKEN") and v.strip():
                return v.strip()
    except OSError:
        return None
    return None


def unwrap_actuators(raw):
    """Normalise /actuators payload: handles both {actuators: {k: float}} and {actuators: {k: {value: float}}}."""
    src = raw.get("actuators", raw) if isinstance(raw, dict) else {}
    if not isinstance(src, dict):
        return {}
    return {k: (v.get("value") if isinstance(v, dict) else v) for k, v in src.items()}


class Live:
    """Polls the controller once per period in the background; HTTP requests read the last snapshot."""

    def __init__(self, base, token, dlog, period):
        self.base, self.token, self.dlog, self.period = base.rstrip("/"), token, Path(dlog), period
        self.lock, self.snap, self.error = threading.Lock(), None, "not polled yet"
        self.guardrails_enabled = None
        self._pool = ThreadPoolExecutor(max_workers=8)

    def get(self, path):
        req = urllib.request.Request(f"{self.base}/{path}", headers={"Authorization": f"Bearer {self.token}"})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def poll_once(self):
        if self.guardrails_enabled is None:
            try:
                self.guardrails_enabled = self.get("capabilities").get("guardrails_enabled")
            except Exception:
                pass
        f_rd = self._pool.submit(self.get, "sensors/readings")
        f_act = self._pool.submit(self.get, "actuators")
        f_st = self._pool.submit(self.get, "simulation/state")
        f_hist = {
            (r, pos): self._pool.submit(
                self.get, f"sensors/rack{r}-{pos}-proximity/history?limit={shield_belief.EMPTY_SAMPLES}"
            )
            for r in range(1, 11) for pos in shield_belief.POSITIONS
        }
        rd, act, st = f_rd.result(), f_act.result(), f_st.result()
        quality = rd.get("quality", {}) or {}
        ticks = [q.get("sample_tick") for q in quality.values() if isinstance(q, dict) and q.get("sample_tick") is not None]
        tick = st.get("tick") if isinstance(st.get("tick"), int) else (max(ticks) if ticks else None)
        commanded = unwrap_actuators(act)
        effective = st.get("actuator_effective", {}) or {}       # the ONLY plant state taken from simulation/state
        snap = {"readings": rd.get("readings", {}) or {}, "quality": quality}
        beliefs = {}
        for r in range(1, 11):
            try:
                hist = {pos: (f_hist[(r, pos)].result() or {}).get("samples", []) for pos in shield_belief.POSITIONS}
                b = shield_belief.build(r, snap, commanded, effective, hist)
                summary = dict(b.summary())
                summary["hazards"] = b.hazards()
                summary["watchdog"] = [{"actuator": a, "value": v, "why": w} for a, v, w in shield_rules.watchdog(b)]
                beliefs[r] = summary
            except Exception as exc:   # belief down for one rack: say so, never guess
                beliefs[r] = {"rack": r, "occupancy": "unknown", "data_ok": False, "stale": [], "ages": {},
                              "notes": [f"belief error: {exc.__class__.__name__}"], "hazards": [], "watchdog": []}
        return {
            "tick": tick,
            "t": time.time(),
            "guardrails_enabled": self.guardrails_enabled,
            "sensors": snap,
            "actuators": {"actuators": commanded},
            "state": {"actuator_effective": effective},
            "belief": beliefs,
        }

    def loop(self):
        while True:
            try:
                if not self.token:
                    raise RuntimeError("no controller token (.env.local LOCAL_TOKEN or $CONTROLLER_TOKEN)")
                s = self.poll_once()
                with self.lock:
                    self.snap, self.error = s, None
            except Exception as exc:
                with self.lock:
                    self.error = f"{exc.__class__.__name__}: {exc}"[:200]
            time.sleep(self.period)

    def frame(self, since):
        with self.lock:
            snap, err = self.snap, self.error
        lines, n, reset = [], 0, False
        if self.dlog.exists():
            raw_lines = self.dlog.read_text(errors="replace").splitlines()
            n = len(raw_lines)
            if since > n:
                since, reset = 0, True
            rel = str(self.dlog.relative_to(REPO)) if self.dlog.is_relative_to(REPO) else str(self.dlog)
            for idx in range(since, n):
                ln = raw_lines[idx]
                if not ln.strip():
                    continue
                try:
                    rec = json.loads(ln)
                except ValueError:
                    continue
                rec["_src"] = {"file": rel, "line": idx + 1}
                lines.append(rec)
        return {
            "ok": snap is not None and err is None,
            "error": err,
            "frame": snap,
            "decisions": lines[-500:],
            "decision_lines": n,
            "reset": reset,
            "controller": self.base,
        }


def _is_runlog(path: Path) -> bool:
    try:
        with path.open() as f:
            first = f.readline()
        rec = json.loads(first)
        return isinstance(rec, dict) and rec.get("kind") == "meta"
    except (OSError, ValueError):
        return False


def list_runs():
    """Find real shield/runlog.py .jsonl runs under runs/ (never observer logs or decision logs)."""
    out = []
    if not RUNS.exists():
        return out
    for f in sorted(RUNS.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        rel = f.relative_to(RUNS).as_posix()
        if rel.startswith(("observer/", "local/")) or f.name == "decisions.jsonl" or f.name.endswith("-decisions.jsonl"):
            continue
        if not _is_runlog(f):
            continue
        d = f.with_name(f.stem + "-decisions.jsonl")
        if not d.exists():
            alt = f.with_name("decisions.jsonl")
            d = alt if alt.exists() else None
        out.append({
            "run": rel,
            "decisions": d.relative_to(RUNS).as_posix() if d else None,
            "bytes": f.stat().st_size,
        })
    return out


def make_handler(live):
    runs_root = RUNS.resolve()

    class H(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(HERE), **kw)

        def log_message(self, *a):
            pass

        def send_json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            u = urlparse(self.path)
            if u.path == "/api/runs":
                return self.send_json(list_runs())
            if u.path == "/api/live":
                since = int((parse_qs(u.query).get("since") or ["0"])[0] or 0)
                return self.send_json(live.frame(since))
            if u.path.startswith("/runs/"):
                rel = u.path[len("/runs/"):]
                f = (RUNS / rel).resolve()
                if not f.is_relative_to(runs_root) or not f.is_file() or f.suffix != ".jsonl":
                    return self.send_json({"error": "not found"}, 404)
                b = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            if u.path.endswith((".py", ".md")) or "/node_modules/" in u.path:
                return self.send_json({"error": "not found"}, 404)
            return super().do_GET()

        def end_headers(self):
            if self.path.endswith((".js", ".css", ".html")) or self.path == "/":
                self.send_header("Cache-Control", "no-cache")
            super().end_headers()
    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8300)
    ap.add_argument("--controller", default=os.getenv("CONTROLLER_URL", "http://127.0.0.1:6161"))
    ap.add_argument("--token-file", default=str(REPO / ".env.local"))
    ap.add_argument("--decisions", default=str(REPO / "runs" / "local" / "decisions.jsonl"))
    ap.add_argument("--period", type=float, default=1.0)
    a = ap.parse_args()
    live = Live(a.controller, read_token(a.token_file), a.decisions, a.period)
    threading.Thread(target=live.loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(live))
    print(f"3D view: http://127.0.0.1:{a.port}/   (live from {a.controller}; runs from {RUNS})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
