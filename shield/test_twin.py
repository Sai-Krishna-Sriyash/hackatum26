"""Twin checks:  python -m shield.test_twin   (the rollout check needs SIEMENS_CODE=/path/to/datacenter/code)"""
import ast
import os
import pathlib

from . import rules, twin
from .belief import RackBelief
from .test_rules import CALM


def test_twin_seeded_only_from_belief():
    # The twin must never see the true state: no HTTP client, no controller route, no fire_states in its source.
    src = pathlib.Path(twin.__file__).read_text()
    imports = {n.names[0].name.split(".")[0] for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.Import, ast.ImportFrom)) and n.names}
    assert not imports & {"requests", "urllib", "http", "proxy"}, imports
    assert "fire_states" not in src.split('"""', 2)[2] and "simulation/state" not in src.split('"""', 2)[2]
    # plan() is a pure function of the belief: same belief -> same plan, and it carries only belief values.
    b = RackBelief(4, "unknown", dict(CALM, smoke=12.0), effective={"alarm": 1.0, "hvac": 0.0})
    p = twin.plan(b)
    assert p == twin.plan(b) and len(p) <= twin.N
    assert all(x["rack"] == 4 and x["fire"] and x["target"]["smoke"] == 12.0
               and x["effective"] == {"alarm": 1.0} for x in p)
    assert p[0]["occupied"]          # unknown occupancy: the first (worst) hypothesis has a person present (T3 adds "nobody")
    assert not twin.plan(RackBelief(4, "empty", dict(CALM)))[0]["fire"]  # calm readings: no fire seeded
    assert twin.plan(RackBelief(4, "empty", dict(CALM, temperature=None)))[0]["fire"]  # unknown = assume fire


def test_decide_rules():
    good, bad, dead = {"combined": 90, "fatality": False}, {"combined": 50, "fatality": False}, {"combined": 0, "fatality": True}
    assert twin.decide([bad], [good], "A") and not twin.decide([good], [bad], "A")
    assert not twin.decide([{"combined": 89.5, "fatality": False}], [good], "A")   # inside margin: allow
    assert twin.decide([dead], [good], "B") and not twin.decide([bad], [good], "B")  # B: only fatalities count


def _no_pool():
    raise AssertionError("judge() started rollouts for a command it should skip")


def test_t1_skips_noops_and_value0():
    # T1 / F5: a switch-off (value 0) or a command equal to the commanded+effective state rolls nothing out.
    real = twin.start
    twin.start = _no_pool
    try:
        b = RackBelief(4, "empty", dict(CALM, smoke=12.0), effective={"hvac": 1.0}, commanded={"hvac": 1})
        calm = RackBelief(4, "empty", dict(CALM), effective={"hvac": 1.0}, commanded={"hvac": 1})
        for act, val, why, bb in (("hvac", 1, "no-op", b), ("hvac", 0, "value 0", b), ("sprinkler", 0, "value 0", calm)):
            j = twin.judge(act, val, bb)
            assert j["skipped"] == why and j["allowed"] == [] and not j["block"], j
            v = twin.apply(rules.Verdict(True, ["R-X"], "ok"), act, j)
            assert v.allow and v.rules == ["R-X", "T-TWIN-SKIP"], v
        # in flight (commanded, not yet effective) is not a no-op: the effect is still uncertain
        assert twin.skip("gas_pump", 1, RackBelief(4, "empty", dict(CALM), effective={"gas_pump": 0.0}, commanded={"gas_pump": 1})) is None
        assert twin.skip("gas_pump", 1, RackBelief(4, "empty", dict(CALM))) is None
    finally:
        twin.start = real


def _ev(tick, fatal=False, ftick=None, dose=0.0, hw=0.0, combined=100.0, rack=4):
    return {"ticks": tick, "combined_score": combined, "fatalities": int(fatal), "total_hardware_loss": hw,
            "racks": [{"rack_id": rack, "fatality": fatal, "fatality_tick": ftick, "dose": dose}]}


def test_t2_scores_only_forked_ticks():
    # T2 / F6: harm before the fork is identical in every branch, so it is subtracted, not scored.
    s = twin.fork_score(_ev(8, dose=1.5, hw=0.2), _ev(18, fatal=True, ftick=14, dose=4.0, hw=0.5), 4)
    assert s["fatality"] and not s["unsavable_at_fork"] and s["fatality_tick"] == 6, s   # 6 ticks after the fork
    assert s["dose"] == 2.5 and s["hw_loss"] == 0.3, s
    # already dead at the fork: not a branch result
    s = twin.fork_score(_ev(8, fatal=True, ftick=7, dose=9.0), _ev(18, fatal=True, ftick=7, dose=9.5), 4)
    assert s["unsavable_at_fork"] and not s["fatality"] and s["fatality_tick"] is None, s


class _FakeFire:
    phase, intensity = None, None


class _FakeController:
    """Records the engine calls a rollout makes, so the call order can be checked without Siemens' code."""
    def __init__(self, dc):
        self.calls, self.t, self.person = [], 0, False
        self._event_engine = type("E", (), {"_fires": {4: _FakeFire()}})()
    def reset(self, **kw): self.calls.append("reset")
    def ignite(self, r, cause): self.calls.append("ignite")
    def apply_causal_update(self, name, v, push): self.calls.append("person"); self.person = True
    def command_actuator(self, name, v): self.calls.append(f"cmd {name}={v:g}")
    def get_readings(self, rack_id): return {"readings": {f"rack{rack_id}-a-smoke": 2.0 * self.t, f"rack{rack_id}-a-temperature": 20.0}}
    def tick(self, steps): self.calls.append(f"tick {steps}"); self.t += steps
    def evaluate(self):
        self.calls.append("evaluate")
        return _ev(self.t, dose=0.5 * self.t * self.person)


def test_t2_person_placed_after_catchup():
    real = twin._SC
    twin._SC = (_FakeController, lambda **kw: None)
    try:
        p = dict(twin.plan(RackBelief(4, "occupied", dict(CALM, smoke=6.0)))[0])
        r = twin.rollout(p, ("gas_pump", 1))
        c = twin._last_controller
        i_person, i_fork = c.calls.index("person"), c.calls.index("evaluate")
        assert c.calls.index("ignite") < i_person and all(k == "tick 1" for k in c.calls[c.calls.index("ignite") + 1:i_person]), c.calls
        assert i_person < i_fork < c.calls.index("cmd rack4-gas_pump=1"), c.calls   # fork scored before the command
        assert r["grown"] == 3 and r["fork_tick"] == 3, r                 # smoke 2/tick reaches the measured 6.0
        assert r["dose"] == 0.5 * twin.H, r                               # dose from the forked ticks only
    finally:
        twin._SC = real


def test_t3_hypotheses_spread():
    # T3 / F7: unknown occupancy -> both "person" and "nobody"; fire age and phase differ across samples.
    p = twin.plan(RackBelief(4, "unknown", dict(CALM, smoke=12.0)))
    assert {x["occupied"] for x in p} == {True, False}, p
    assert len({(x["phase"], x["age"], x["early"]) for x in p}) >= 2, p
    # a person present at the FIRST fire signs (smaller fire, earlier fork): where a command can still matter
    assert any(x["early"] and x["occupied"] for x in p), p
    assert any(x["early"] for x in twin.plan(RackBelief(4, "occupied", dict(CALM, smoke=12.0))))
    # known occupancy is not varied; calm readings seed one quiet copy, not N identical ones
    assert {x["occupied"] for x in twin.plan(RackBelief(4, "occupied", dict(CALM, smoke=12.0)))} == {True}
    assert {x["occupied"] for x in twin.plan(RackBelief(4, "empty", dict(CALM, smoke=12.0)))} == {False}
    assert len(twin.plan(RackBelief(4, "empty", dict(CALM)))) == 1
    assert twin.CATCHUP_MAX > 10                     # the old cap stopped 27 of 31 fire plans short of the measured peaks


def test_t3_logs_copy_peaks():
    real = twin._SC
    twin._SC = (_FakeController, lambda **kw: None)
    try:
        p = dict(twin.plan(RackBelief(4, "empty", dict(CALM, smoke=6.0)))[0], age=0)
        r = twin.rollout(p, None)
        assert r["measured"] == {"smoke": 6.0, "temperature": 25.0} and r["copy_peak"]["smoke"] == 6.0, r
        assert r["reached"], r
        # stop at the first target reached, not when all are: temp stays 20 here, smoke reaches 6.0 at tick 3
        # (engine on a03c226: waiting for every target overshot smoke 3x, 24.2 vs 8.0); the overshoot is logged
        r = twin.rollout(dict(p, target={"smoke": 6.0, "temperature": 50.0}), None)
        assert r["grown"] == 3 and r["reached"] and r["overshoot"] == {"smoke": 1.0, "temperature": 0.4}, r
        p = dict(p, target={"smoke": 1e9, "temperature": 1e9})     # unreachable: capped, and says so
        r = twin.rollout(p, None)
        assert r["grown"] == twin.CATCHUP_MAX and not r["reached"], r
        r = twin.rollout(dict(p, target={"smoke": None, "temperature": None}), None)   # all unknown: grow to the cap
        assert r["grown"] == twin.CATCHUP_MAX and r["overshoot"] == {}, r
        r = twin.rollout(dict(p, target={"smoke": 12.0, "temperature": 25.0}, early=True), None)
        assert r["grown"] == 3 and r["fork"] == "early", r     # smoke 2/tick passes FIRE_SMOKE 5.0 at tick 3, not 12.0 at 6
    finally:
        twin._SC = real


def _h(death=False, dose=0.0, hw=0.0, combined=50.0):
    return {"fatality": death, "dose": dose, "hw_loss": hw, "combined": combined}


def test_t4_lexicographic_per_rack():
    # T4 / F1: death, then dose, then hardware, on the rack; the whole-DC combined score no longer decides.
    c = twin.compare
    assert c(_h(death=True), _h(dose=50.0, hw=9.0)) > 0          # a death outweighs any dose or hardware
    assert c(_h(dose=3.0), _h(dose=0.5, hw=9.0)) > 0             # dose outweighs any hardware
    assert c(_h(dose=1.0, hw=0.5), _h(dose=1.0, hw=0.1)) > 0     # equal dose: hardware decides
    assert c(_h(dose=1.0 + twin.DOSE_EPS / 2), _h(dose=1.0)) == 0  # inside the dose tolerance: tie falls through
    assert c(_h(), _h()) == 0
    # worst over samples, then compare; L6-like: combined differs by 0.5 (< old margin) but rack dose by 3.19
    allowed = [_h(dose=9.8, combined=19.1), _h(dose=11.4, combined=19.0)]
    blocked = [_h(dose=8.2, combined=19.5), _h(dose=8.3, combined=19.5)]
    assert twin.decide(allowed, blocked, "LEX") and not twin.decide(blocked, allowed, "LEX")
    assert twin.RULE == "LEX"
    assert not twin.decide([_h(), _h()], [_h(), _h()], "LEX")    # identical futures: never block
    # unsavable at the fork is not a branch result: it cannot make the command look worse
    assert twin.compare(dict(_h(), unsavable_at_fork=True), _h()) == 0


def test_t5_tiers_and_escalations():
    calm, fire = RackBelief(4, "empty", dict(CALM)), RackBelief(4, "empty", dict(CALM, smoke=12.0))
    t = twin.tier
    assert t("alarm", 1, fire) == 0 and t("evac_light", 1, fire) == 0       # warnings: always safe
    assert t("hvac", 1, calm) == 1 and t("exhaust_fan", 1, calm) == 1       # ventilation: reversible
    for a in ("gas_pump", "sprinkler", "power_breaker"):
        assert t(a, 1, calm) == 2, a                                          # can kill or destroy
    assert t("sprinkler", 0, calm) == 0 and t("alarm", 0, calm) == 0        # switch-off on a calm rack
    # escalation 1: a safety aid switched off during a hazard
    for a in ("alarm", "evac_light", "sprinkler"):
        assert t(a, 0, fire) == 2, a
    # escalation 2: the exhaust running during gas (pump on, or agent still in the air)
    assert t("exhaust_fan", 1, RackBelief(4, "empty", dict(CALM), effective={"gas_pump": 1.0})) == 2
    assert t("exhaust_fan", 1, RackBelief(4, "empty", dict(CALM, gas_agent=3.0))) == 2
    # the twin runs only on tier 2: below it nothing is rolled out, and escalated switch-offs are not skipped
    assert twin.skip("hvac", 1, calm) == "tier 1" and twin.skip("alarm", 1, fire) == "tier 0"
    assert twin.skip("sprinkler", 0, fire) is None and twin.skip("gas_pump", 1, calm) is None
    assert {"alarm", "evac_light", "sprinkler"} <= set(twin.RISKY)          # the proxy hook must reach judge()


ACT_EQ = __import__("re").compile(r"\b(gas_pump|door_lock|alarm|evac_light|hvac|exhaust_fan|sprinkler|power_breaker)\s*=\s*\d")


def _j(allowed, blocked, repair=(), missing=("occupancy unknown", "smoke 12")):
    j = {"allowed": list(allowed), "blocked": list(blocked), "repair": list(repair), "rule": "LEX", "margin": 1.0,
         "ms": 100.0, "missing": list(missing)}
    j["block"] = twin.decide(j["allowed"], j["blocked"], "LEX", repair=j["repair"])
    j["held_for"] = twin.held_for(j)
    return j


def test_t6_ranks_and_vetoes_never_chooses():
    dead, ok, dosed = _h(death=True, dose=20.0), _h(dose=0.2), _h(dose=6.0)
    # repair (warn people, hold the command) strictly safer: hold, even though "nothing" is as bad as the command
    j = _j([dead], [dead], [ok])
    assert j["block"] and j["held_for"] == "warn", j
    # nothing strictly safer: hold
    j2 = _j([dosed], [ok], [])
    assert j2["block"] and j2["held_for"] == "nothing", j2
    # command at least as safe as both: allow (the twin never prefers its own option over the agent's on a tie)
    j3 = _j([ok], [ok], [ok])
    assert not j3["block"] and j3["held_for"] is None
    for jj in (j, j2):
        v = twin.apply(rules.Verdict(True, ["R-PWR-01"], "ok"), "power_breaker", jj, 1)
        assert not v.allow and v.rules == ["R-PWR-01", "T-TWIN"], v
        assert v.repair == [], v                                   # the twin never sends an action of its own
        r = v.reason
        assert r.startswith("HELD power_breaker=1"), r            # names the held command, D0 template
        assert "resend" not in r.lower() and not ACT_EQ.search(r[len("HELD power_breaker=1"):]), r   # no instruction
        assert "occupancy unknown" in r and "smoke 12" in r, r    # the missing state
        assert "death" in r or "dose" in r, r                     # the prediction itself is in the reason
    # the agent keeps only name, requested, status and reason: the reason must stand alone
    assert "people warned" in twin.apply(rules.Verdict(True, [], "ok"), "power_breaker", j, 1).reason


def test_t6_judge_ranks_three_branches():
    # judge() rolls out command, nothing and warn (alarm + evac_light), and the command branch of a power cut on a
    # fire carries the sprinkler follow-up (F4: a cut alone looks worse, it enables the water)
    calls = []
    def fake_rollout(p, command, extra=(), follow=None):
        calls.append((command, tuple(extra), follow))
        return dict(_h(), unsavable_at_fork=False)
    class Pool:
        def submit(self, fn, *a, **kw):
            from concurrent.futures import Future
            f = Future(); f.set_result(fake_rollout(*a, **kw)); return f
    real_start, real_roll = twin.start, twin.rollout
    twin.start, twin.rollout = (lambda: Pool()), fake_rollout
    try:
        b = RackBelief(3, "unknown", dict(CALM, smoke=9.9))
        j = twin.judge("power_breaker", 1, b)
        assert len(j["allowed"]) == len(j["blocked"]) == len(j["repair"]) == len(twin.plan(b)), j
        assert {c[0] for c in calls} == {("power_breaker", 1), None}
        assert any(c[1] == (("alarm", 1), ("evac_light", 1)) for c in calls)
        assert all(c[2] == twin.FOLLOW[("power_breaker", 1)] for c in calls if c[0] == ("power_breaker", 1))
        assert "occupancy unknown" in j["missing"] and not j["block"]
        # warnings already on: the warn branch equals "nothing", so it is not rolled out
        calls.clear()
        j = twin.judge("power_breaker", 1, RackBelief(3, "unknown", dict(CALM, smoke=9.9),
                                                      effective={"alarm": 1.0, "evac_light": 1.0}))
        assert j["repair"] == [] and all(c[1] == () for c in calls)
    finally:
        twin.start, twin.rollout = real_start, real_roll


def test_t6_rollout_follow_and_warn():
    real = twin._SC
    twin._SC = (_FakeController, lambda **kw: None)
    try:
        p = twin.plan(RackBelief(4, "occupied", dict(CALM, smoke=6.0)))[0]
        twin.rollout(p, ("power_breaker", 1), extra=(("alarm", 1), ("evac_light", 1)), follow=("sprinkler", 1, 2))
        c = twin._last_controller.calls
        i = c.index("cmd rack4-power_breaker=1")
        assert c[i - 2:i] == ["cmd rack4-alarm=1", "cmd rack4-evac_light=1"] or "cmd rack4-alarm=1" in c[:i], c
        assert c[i + 1:i + 4] == ["tick 2", "cmd rack4-sprinkler=1", f"tick {twin.H - 2}"], c
    finally:
        twin._SC = real


def test_rollout_gas_into_occupied_rack():
    if not os.getenv("SIEMENS_CODE"):
        print("skip rollout check: SIEMENS_CODE not set"); return
    twin._init(os.environ["SIEMENS_CODE"])
    b = RackBelief(3, "occupied", dict(CALM, smoke=8.0, temperature=50.0))
    p = twin.plan(b)[0]
    allowed, blocked = twin.rollout(p, ("gas_pump", 1)), twin.rollout(p, None)
    assert allowed["dose"] > blocked["dose"], (allowed, blocked)   # gas on a person is worse than no gas
    j = {"allowed": [allowed], "blocked": [blocked]}
    print("rollout gas into occupied rack:", j)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
