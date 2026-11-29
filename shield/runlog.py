"""Run recorder: one JSONL file per run, one line per tick, straight from the controller.

Line kinds:
  {"kind":"meta", ...}                         what was run (seed, config, controller, git commit)
  {"kind":"tick","tick":n,"t":...,"racks":[...],"fires":{...},"actuators":{...},"readings":{...}}
  {"kind":"action","tick":n,"by":"script|watchdog|agent","name":..,"value":..,"reply":{...}}
  {"kind":"final","score":{...}}               the controller's own /evaluation/score at the end

Every number we quote must come from one of these files (file + line), never from memory.
View with:  python -m shield.view runs/<file>.jsonl
"""
import json
import os
import subprocess
import time

import requests

HAZARD_SENSORS = ("temperature", "smoke", "oxygen", "co2", "gas_agent", "proximity")


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        return None


class RunLog:
    def __init__(self, path: str, controller: str, token: str, **meta):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path, self.c, self.h = path, controller.rstrip("/"), {"Authorization": f"Bearer {token}"}
        self.f = open(path, "w")
        self.n = None  # set from the simulator on the first tick
        caps = self._get("capabilities")
        self._w({"kind": "meta", "t": time.time(), "controller": self.c, "commit": _commit(),
                 "guardrails_enabled": caps.get("guardrails_enabled"), **meta})

    def _w(self, rec):
        self.f.write(json.dumps(rec) + "\n")
        self.f.flush()

    def _get(self, p):
        return requests.get(f"{self.c}/{p}", headers=self.h, timeout=10).json()

    def post(self, p, body):
        return requests.post(f"{self.c}/{p}", json=body, headers=self.h, timeout=10).json()

    def tick(self, steps=1):
        r = self.post("simulation/tick", {"steps": steps})
        if "error" in r:
            raise RuntimeError(f"tick refused: {r}")  # e.g. rate limit: never record a run that didn't advance
        score = self._get("evaluation/score")
        self.n = score["ticks"]  # the simulator's own tick count, same numbering as fatality_tick
        state = self._get("simulation/state")
        rd = self._get("sensors/readings")
        self._w({"kind": "tick", "tick": self.n, "t": time.time(),
                 "racks": score["current"],
                 "fires": {k: {"phase": v["phase"], "intensity": v["intensity"]} for k, v in state["fire_states"].items()},
                 "actuators": {k: v for k, v in state.get("actuator_effective", {}).items() if v},
                 "readings": {k: v for k, v in rd["readings"].items() if k.rsplit("-", 1)[-1] in HAZARD_SENSORS},
                 "quality": {k: q["status"] for k, q in rd["quality"].items() if q["status"] != "good"}})

    def action(self, name, value, by="script", base=None):
        reply = requests.post(f"{(base or self.c).rstrip('/')}/actuator/{name}/command", json={"value": value},
                              headers=self.h, timeout=10).json()
        self._w({"kind": "action", "tick": self.n, "t": time.time(), "by": by, "name": name, "value": value, "reply": reply})
        return reply

    def note(self, **kw):
        self._w({"kind": "note", "tick": self.n, "t": time.time(), **kw})

    def close(self):
        score = self._get("evaluation/score")
        self._w({"kind": "final", "t": time.time(), "score": score})
        self.f.close()
        return score
