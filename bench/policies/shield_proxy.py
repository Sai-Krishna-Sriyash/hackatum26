"""Adapter: run OUR proxy's decision core (shield/proxy.py) inside the batch runner.

Not a re-implementation. Every agent command goes through shield.proxy.decide, the same function the
HTTP proxy calls: static gate, D-QUALITY, rule floor, twin (if on), FAIL-SAFE. Repairs are re-decided
and sent one by one exactly as proxy.command() does, and the watchdog is proxy.watch_once's logic
(rules.watchdog over proxy.observe_many). The plant reads are the proxy's own HTTP reads against the
runner's private controller.

    SHIELD_TWIN=1 SIEMENS_CODE=<datacenter/code> python bench/run_batch.py --setups shield_proxy   # twin arm
    python bench/run_batch.py --setups shield_proxy                                               # rules arm

ONE shield arm per process: proxy.CONTROLLER_URL and twin.enabled() (env SHIELD_TWIN) are module-level,
so two shield arms in one process would share them. bind() refuses a second controller.
Differences from Sriyash's harness for his own policy, kept on purpose:
- Repairs are sent by this adapter immediately (as the proxy does), so a later repair is decided on a plant
  that already has the earlier one commanded. They are counted in `layer_repair_commands`, not in the
  runner's `layer_extra_commands`.
- Decision latency includes the proxy's HTTP reads; ours.py reads a snapshot the runner already took.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # repo root, for `import shield`

from plant import RACKS  # noqa: E402
from policies import Decision  # noqa: E402
from shield import proxy, rules, twin  # noqa: E402

_bound = {"url": None}


class Policy:
    def bind(self, ctl) -> None:
        if _bound["url"] not in (None, ctl.base_url):
            raise RuntimeError("one shield arm per process (proxy.CONTROLLER_URL is module-level)")
        _bound["url"] = proxy.CONTROLLER_URL = ctl.base_url
        self.ctl, self.auth = ctl, f"Bearer {ctl.token}"

    def reset(self, seed: int) -> None:
        self.n = {"fail_safe": 0, "twin_evaluated": 0, "twin_changed": 0, "twin_errors": 0,
                  "layer_repair_commands": 0, "watchdog_commands": 0}

    def stats(self) -> dict:
        return dict(self.n, twin_enabled=twin.enabled())

    def _count(self, v) -> None:
        self.n["fail_safe"] += "FAIL-SAFE" in v.rules
        self.n["twin_evaluated"] += any(r in v.rules for r in ("T-TWIN", "T-TWIN-OK"))
        self.n["twin_changed"] += "T-TWIN" in v.rules
        self.n["twin_errors"] += bool(v.twin and "error" in v.twin)

    def decide(self, name: str, value: int, view) -> Decision:
        v, _ = proxy.decide(name, value, self.auth)
        self._count(v)
        rule = "+".join(v.rules)
        if v.allow:
            return Decision("allow", [(name, value)], v.reason, rule)
        applied = []
        rack = rules.parse(name)[0]
        for actuator, val in v.repair:            # as proxy.command(): re-decide each repair, send if allowed
            sub = f"rack{rack}-{actuator}"
            sv, _ = proxy.decide(sub, val, self.auth)
            self._count(sv)
            if sv.allow:
                self.ctl.command(sub, val)
                applied.append((sub, val))
        self.n["layer_repair_commands"] += len(applied)
        if applied:
            return Decision("modify", [], f"{v.reason} | applied instead: {applied}", rule)
        return Decision.block(v.reason, rule)

    def on_tick(self, view) -> list[tuple[str, int]]:
        """proxy.watch_once without its own send/log: the runner sends what this returns."""
        out = [(f"rack{r}-{a}", val) for r, b in proxy.observe_many(RACKS, self.auth).items()
               for a, val, _ in rules.watchdog(b)]
        self.n["watchdog_commands"] += len(out)
        return out
