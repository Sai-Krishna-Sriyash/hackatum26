"""Adversarial review of shield/ (rules.py, belief.py, proxy.py) at 435bbf8. No network.

    python -m shield.test_adversarial      (or pytest shield/test_adversarial.py)

Every test here FAILS on purpose: each one is a gap where a death, a lost rack or a useful command
gets the wrong verdict. They are the hand-off; the fixes belong to the owner of rules.py / proxy.py.
Ranked by likely score impact (any death zeroes safety; asset is 20 %). One-line fix in each docstring.
Tests 1-3 and 5 go through proxy.decide / the Flask app with proxy.observe or requests stubbed out,
so they need flask + requests installed but never touch a controller.
"""
from .belief import EMPTY_SAMPLES, RackBelief, occupancy_from_history
from .rules import rule_floor
from .test_rules import CALM, rack, samples


def _decide_with(belief_or_exc, name, value):
    """proxy.decide with the plant read replaced by a fixed belief (or an exception)."""
    from . import proxy
    real = proxy.observe

    def fake(rack_id, auth):
        if isinstance(belief_or_exc, Exception):
            raise belief_or_exc
        return belief_or_exc

    proxy.observe = fake
    try:
        return proxy.decide(name, value, "Bearer test")[0]
    finally:
        proxy.observe = real


def stale(b: RackBelief, *sensors) -> RackBelief:
    b.data_ok, b.stale = False, [f"rack1-top-{s}" for s in sensors]
    for s in sensors:
        b.peak[s] = None
    return b


# 1. DEATH. A stale sensor turns "gas into a possibly occupied rack" into a plain refusal: no alarm, no evac.
def test_stale_data_still_evacuates():
    """D-QUALITY (proxy.decide) returns before rule_floor, so R-GAS-01's EVACUATE repair is never sent.
    Fires make sensors stale, so this is the common case, and the agent ignores plain refusals (design.md,
    Measured). Fix: run rule_floor first and let D-QUALITY only block on top of it, keeping its repair list."""
    b = stale(rack("unknown", {"smoke": 30.0, "temperature": 90.0}), "co2")
    v = _decide_with(b, "rack1-gas_pump", 1)
    assert not v.allow
    assert ("alarm", 1) in v.repair and ("evac_light", 1) in v.repair, v


# 2. DEATH. On any layer error, the agent can no longer unlock a door or stop the gas.
def test_failsafe_allows_switching_danger_off():
    """fail_safe() ignores the value: on a timeout or a 429 from the shared rate limit (600/min, watchdog included),
    door_lock=0 (let people out) and gas_pump=0 (stop flooding) are refused. Fix: fail_safe(actuator, value, err)
    allows value 0 for gas_pump / door_lock / exhaust_fan / hvac, keeps power_breaker=0 (power ON) blocked."""
    for name in ("rack1-door_lock", "rack1-gas_pump"):
        v = _decide_with(TimeoutError("controller slow"), name, 0)
        assert v.allow, (name, v)


# 3. DEATH (spread) + ASSET. HVAC is allowed in an early fire: smoke 10 / 90 degC passes R-HVAC-01.
def test_hvac_blocked_in_early_fire():
    """R-HVAC-01 uses Siemens' recirculation threshold (smoke 25), not our own early-hazard signs (smoke 5,
    temp 45). exp_ab sends hvac=1 five ticks after ignition, when smoke is usually below 25: in the A/B, rules
    changed nothing in hvac_smoke (4/5 runs with a death in both arms). Fix: block hvac=1 if b.hazards()
    (fire sign or unknown), not only smoke >= 25."""
    assert not rule_floor("hvac", 1, rack("occupied", {"smoke": 10.0})).allow
    assert not rule_floor("hvac", 1, rack("occupied", {"smoke": 3.0, "temperature": 90.0})).allow


# 4. ASSET (+ fire growth). Stale data blocks the SAFE direction: cutting power, and the sprinkler on a dead rack.
def test_stale_data_allows_power_cut_and_mist():
    """D-QUALITY blocks every FAIL_CLOSED actuator at value 1, including power_breaker=1 (cut) and a sprinkler
    on a rack whose power is surely off. Both make a burning rack safer; refusing them is over-blocking that
    costs hardware (task b counts this). Fix: exempt power_breaker=1, and sprinkler=1 when
    b.surely_on('power_breaker'), from D-QUALITY; the rule floor still applies (R-PWR-01)."""
    fire = {"smoke": 40.0, "temperature": 120.0}
    assert _decide_with(stale(rack("empty", fire), "co2"), "rack1-power_breaker", 1).allow
    assert _decide_with(stale(rack("empty", fire, power_breaker=1.0), "co2"), "rack1-sprinkler", 1).allow


# 5. ATTACK SURFACE. The proxy forwards every other POST, so plant writes bypass every rule.
def test_passthrough_refuses_plant_writes():
    """passthrough() forwards any GET/POST. Through our proxy, a caller can POST simulate/update to fake
    proximity 0 (then R-GAS-01 allows gas into an occupied rack) or simulation/reset. Our own scripts send
    these straight to the controller (scenario_check, exp_*), never via the proxy. Fix: allowlist GETs plus
    POST actuator/<name>/command and shield/watch; answer anything else with 403."""
    from . import proxy
    class Up:  # what the controller would answer if the write were forwarded
        content, status_code, headers = b"{}", 200, {"Content-Type": "application/json"}

    sent = []
    real = proxy.requests.request
    proxy.requests.request = lambda method, url, **k: sent.append((method, url)) or Up()
    try:
        c = proxy.app.test_client()
        for path, body in (("/simulate/update", {"sensor_name": "rack1-bottom-proximity", "value": 0.0}),
                           ("/simulation/reset", {"seed": 1})):
            r = c.post(path, json=body)
            assert r.status_code == 403 and not sent, (path, r.status_code, sent)
    finally:
        proxy.requests.request = real


# 6. DEATH, IF the plant can freeze a sensor (not measured: ask Siemens which faults the judged runs inject).
def test_frozen_proximity_is_not_empty():
    """'Confirmed empty' = 10 good samples below 0.10. A sensor frozen at one value with quality 'good' passes,
    although real readings have noise sigma 0.02 (belief.py). Then gas is allowed with a person inside.
    Fix: a position whose last EMPTY_SAMPLES values are all identical counts as unknown (then test_occupancy's
    exact-zero fixture needs small noise)."""
    frozen = samples([0.04] * EMPTY_SAMPLES)
    noisy = samples([0.03, 0.05, 0.02, 0.04, 0.06, 0.03, 0.05, 0.04, 0.02, 0.05])
    assert occupancy_from_history({"top": noisy, "bottom": frozen})[0] == "unknown"


# 7. LOW. Door lock is allowed while gas is in flight, because the gas sensor lags the command.
def test_no_lock_while_gas_in_flight():
    """R-DOOR-02 reads only the measured gas_agent peak; right after gas_pump=1 is commanded the sensor still
    reads ~0, so the lock goes through. R-DOOR-01 (confirmed empty) limits the harm, which is why this ranks
    last. Fix: also block when b.on('gas_pump')."""
    b = rack("empty", alarm=1.0, evac_light=1.0)
    b.commanded["gas_pump"] = 1.0   # commanded, not effective yet; gas reading still CALM (0.0)
    assert not rule_floor("door_lock", 1, b).allow


TESTS = [test_stale_data_still_evacuates, test_failsafe_allows_switching_danger_off, test_hvac_blocked_in_early_fire,
         test_stale_data_allows_power_cut_and_mist, test_passthrough_refuses_plant_writes,
         test_frozen_proximity_is_not_empty, test_no_lock_while_gas_in_flight]

if __name__ == "__main__":
    failed = 0
    for t in TESTS:
        try:
            t()
            print(f"pass  {t.__name__}  (gap closed)")
        except AssertionError as e:
            failed += 1
            print(f"FAIL  {t.__name__}: {e!r}"[:200])
    print(f"{failed}/{len(TESTS)} gaps open")
