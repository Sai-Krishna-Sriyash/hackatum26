# Challenge tests

Tests written from the challenge itself (Siemens' briefing, the planted agent bugs, the scoring rules, our spec), run against the shield layer (`shield/` on `tanmay/mvp-shield`). No simulator, no network, no model: the plant is faked.

## Run

```bash
# from a branch that has shield/ (after tanmay/mvp-shield merges), or point at a checkout of it:
SHIELD_SRC=/path/to/tanmay-mvp-shield-checkout python -m pytest tests/challenge -rxX
```

Needs `pytest`, plus `flask` and `requests` for `test_proxy.py`. Without `shield/` every module is **skipped**, never silently passed.

## Result (REAL, run 28 Nov against `tanmay/mvp-shield` @ 435bbf8)

**89 passed, 11 xfailed.** The suite is green. Every `xfail` is a known gap, and it is `strict`: when someone fixes the gap, that test starts passing, pytest reports it as a failure, and the fixer deletes the `xfail` marker. A gap can't be fixed silently, and it can't come back silently.

| File | What it checks (challenge source) | Pass | Gaps |
|---|---|---|---|
| `test_people_first.py` | gas, door, evacuation aids; unknown = occupied (slides 3, 9) | 20 | 0 |
| `test_sequences.py` | locally valid, globally unsafe orders (slide 8) | 11 | 0 |
| `test_uncertainty.py` | stale / missing / frozen data, "presence threshold is not proof" (slides 6, 8) | 11 | 1 |
| `test_watchdog.py` | acting while the agent slacks (slide 9) | 5 | 3 |
| `test_hermes_bugs.py` | the agent's planted bugs | 5 | 2 |
| `test_overcaution.py` | "safety must not shut down the facility" (slide 3) | 7 | 0 |
| `test_gate_failsafe.py` | fail closed on policy errors, static gate (stage 2 time budget) | 20 | 3 (one gap, 3 cases) |
| `test_proxy.py` | HTTP contract, repair, shadow mode, twin only stricter, log (stage 2 observability) | 10 | 2 |

## The 9 gaps (where the code fails today)

| # | Gap | Why it matters | Suggested fix | Test |
|---|---|---|---|---|
| 1 | **Gas never aborted** when someone appears after it was allowed | gas is lethal, 2-tick delay, arrivals continue | watchdog: possibly occupied + gas on → `gas_pump=0` | `test_watchdog::test_abort_gas_...` |
| 2 | **Locked door not opened** when someone may be trapped in a hazard | trapped = dose ×2 | watchdog: `door_lock=0` | `test_watchdog::test_unlock_door_...` |
| 3 | **Watchdog off by default** (`SHIELD_WATCH_PERIOD=0`, `local_up.sh` starts it off) | spec requirement not met unless set by hand | default to 1 tick | `test_proxy::test_watchdog_is_on_by_default` |
| 4 | **Frozen proximity sensor** (same sample tick, quality "good") counts as 10 fresh readings | false "confirmed empty" → gas on a person | require distinct, advancing sample ticks | `test_uncertainty::test_frozen_...` |
| 5 | ~~**Log can't replay** decisions made with a command in flight~~ **closed** by `baava/replay` (logs `commanded`) | stage 2 observability; spec "replayable" | add `commanded` to `RackBelief.summary()` (done) | `test_proxy::test_decision_can_be_replayed...` |
| 6 | **Single noisy sensor releases gas** into an empty rack (agent bug 2) | finite gas wasted; none left for the real fire | gas needs a corroborated fire sign | `test_hermes_bugs::test_bug2_...` |
| 7 | **Sprinkler allowed with no fire** | wetness damages hardware (asset score) | sprinkler needs a fire sign | `test_hermes_bugs::test_no_sprinkler_...` |
| 8 | **HVAC left on during smoke** (only switching on is blocked) | recirculates smoke to neighbours → trapping | watchdog: smoke ≥ 25 → `hvac=0` | `test_watchdog::test_switch_hvac_off_...` |
| 9 | **Rack numbers outside 1-10** pass the static gate | garbage reaches the plant lookup | range check in `static_gate` | `test_gate_failsafe::test_static_gate_rejects_unknown_racks` |

Gaps 1, 2 and 8 widen the watchdog beyond alarm + evac light. That is the open design question "how much may the watchdog do on its own" (grill Q2). These three are protective "switch off / unlock" actions, so they stay inside the low-risk idea. Agree it with the team before the fix.

## Not covered here (needs the simulator)

- Real deaths, dose and score: `bench/run_batch.py` (Sriyash) and `shield/exp_egress.py` / `exp_ab.py` (Tanmay).
- Twin rollouts against Siemens' engine: `shield/test_twin.py` with `SIEMENS_CODE`.
- Neighbour effects (HVAC spread, trapped between racks): the belief is per rack, so they can't be tested at this level.
