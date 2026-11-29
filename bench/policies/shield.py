"""The team's shield (shield/), measured by the batch runner with its OWN decision core.

No logic lives here: every command goes through shield.proxy.decide() (static gate,
belief state, D-QUALITY, rule floor, optional twin) and every watchdog pass through
shield.proxy.observe_many() + shield.rules.watchdog(), exactly as the HTTP proxy does.
This file only translates between the two interfaces:

    shield Verdict(allow, rules, reason, repair)  ->  bench Decision(allow | block | modify)

The shield reads the plant over HTTP (readings, actuators, simulation/state, proximity
history) with the private controller's token, like the proxy does with the agent's.

Variants:
    shield        rule floor + belief state (twin off)
    shield_twin   the same plus the predictive twin (needs SIEMENS_CODE, see bench/README.md)
    shield_w03    the same plus the proposed W-03 playbook (power cut + water mist on fire evidence)
"""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from plant import RACKS  # noqa: E402
from policies import Decision  # noqa: E402

TWIN = False
# shield.proxy keeps the controller URL in a module global and the twin reads SHIELD_TWIN from the
# environment; the runner measures setups in parallel threads, so every shield call holds this lock.
_LOCK = threading.Lock()


def _load_shield(twin: bool):
    if twin and not os.environ.get("SIEMENS_CODE"):
        default = ROOT.parent / "siemens-src" / "datacenter" / "code"
        os.environ["SIEMENS_CODE"] = os.environ.get("SIEMENS_SRC", str(default))
    from shield import early, proxy, rules
    return proxy, rules, early


class Policy:
    twin = TWIN
    w03 = False        # watchdog W-03 playbook (power cut + water) on fire evidence
    w03_hold = False   # refuse agent commands that undo W-03 (sprinkler off, power on, hvac/exhaust on)
    w03_gas = False    # switch to gas once the rack is confirmed empty
    w03_life = False   # people first: water any possibly-occupied rack with evidence, gas only the empty source
    w03_pos = False    # W-03P brake: positively occupied + life evidence + not instant-fatal (shield/early.py)
    prewarn = "off"    # W-00 presence warning: "off" | "light" | "both" (shield/prewarn.py)

    def __init__(self):
        self.proxy, self.rules, self.early = _load_shield(self.twin)
        self.auth = ""
        self.dets = {}
        self.retries = {}   # N rule memory (2.9.3), own per policy: setups run in parallel threads
        self.window = {}    # 2.12.5 response-window state (per policy: setups run in parallel threads)

    def attach(self, ctl) -> None:
        self.url = ctl.base_url
        self.auth = f"Bearer {ctl.token}"

    def _bind(self):
        self.proxy.CONTROLLER_URL = self.url
        os.environ["SHIELD_TWIN"] = "1" if self.twin else "0"

    def reset(self, seed: int) -> None:
        self.dets = {}  # belief is rebuilt every time; the watchdog's baselines and the N rule's retry counts reset
        self.proxy.reset_retries(self.retries)
        self.window = {}   # 2.12.5 response-window state, per episode
        self._braking = set()   # W-03P racks the brake is running on, per episode

    def decide(self, name: str, value: int, view) -> Decision:
        if self.w03_hold:
            try:
                rack_id, actuator = int(name.split("-", 1)[0][4:]), name.split("-", 1)[1]
                why = self.early.w03_hold(actuator, value, self.dets.get(rack_id))
            except ValueError:
                why = None
            if why:
                return Decision.block(why, "W-03-HOLD")
        with _LOCK:
            self._bind()
            verdict, summary = self.proxy.decide(name, value, self.auth)
        rule = ",".join(verdict.rules)
        if verdict.allow:
            self.proxy.repair_now(name, value, verdict, self.retries)   # resets the N-rule count on allow
            return Decision("allow", [(name, value)], verdict.reason, rule)
        if os.getenv("SHIELD_REPAIR", "0") != "1":   # 2.12.8 (DECIDED): same as the proxy, nothing sent, steer by reason
            return Decision.block(self.rules.steer_reason(name, value, verdict, summary), rule)
        now = self.proxy.repair_now(name, value, verdict, self.retries)   # same N rule as the HTTP proxy
        rack = name.split("-", 1)[0]
        repair = [(f"{rack}-{a}", v) for a, v in verdict.repair]
        if now:
            return Decision("modify", repair, verdict.reason, rule)
        return Decision.block(verdict.reason, rule)

    def on_tick(self, view) -> list[tuple[str, int]]:
        try:
            with _LOCK:
                self._bind()
                beliefs = self.proxy.observe_many(RACKS, self.auth)
        except Exception:
            return []
        out, acts = [], {}
        for rack_id, b in beliefs.items():                 # pass 1: every detector gets this reading once
            det = self.dets.setdefault(rack_id, self.early.EarlyWarning())
            acts[rack_id] = self.early.watchdog(b, det)    # W-01 + W-02: alarm and evac light (cheap, everywhere)
        if self.w03_pos:
            braking = getattr(self, "_braking", set())
            for rack_id, b in beliefs.items():
                extra = self.early.playbook_positive(rack_id, b, self.dets[rack_id], braking)
                acts[rack_id] += [a for a in extra if a[0] not in {x[0] for x in acts[rack_id]}]
        if self.prewarn != "off":
            from shield import prewarn as _pw
            for rack_id, b in beliefs.items():
                extra = _pw.presence_warning(b, self.prewarn)
                acts[rack_id] += [a for a in extra if a[0] not in {x[0] for x in acts[rack_id]}]
        if self.w03_life:
            gas_ok = lambda bb: self.rules.rule_floor("gas_pump", 1, bb).allow
            for rack_id, b in beliefs.items():
                extra = self.early.playbook_life_first(rack_id, b, self.dets[rack_id], self.dets, gas_ok)
                acts[rack_id] += [a for a in extra if a[0] not in {x[0] for x in acts[rack_id]}]
        elif self.w03 or self.w03_gas:                     # pass 2: costly steps only in the rack that is burning
            gas_ok = lambda bb: self.rules.rule_floor("gas_pump", 1, bb).allow
            for rack_id, b in beliefs.items():
                if not self.early.is_source(rack_id, self.dets):
                    continue
                det = self.dets[rack_id]
                extra = (self.early.playbook_w03_gas(b, det, gas_ok) if self.w03_gas
                         else self.early.playbook_w03(b, det))
                acts[rack_id] += [a for a in extra if a[0] not in {x[0] for x in acts[rack_id]}]
        for rack_id, a in acts.items():
            b = beliefs[rack_id]   # 2.12.5: same response window as the HTTP proxy (no-op unless SHIELD_WINDOW_TICKS > 0)
            a, _event = self.proxy.window_gate(rack_id, b.tick, a, bool(a or b.hazards()), self.window)
            out += [(f"rack{rack_id}-{x}", v) for x, v, _why in a]
        return out
