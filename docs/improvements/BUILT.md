# Improvements: built and ready to integrate (Parth, 28 Nov)

The plan in `INTEGRATION.md`, built as code on `parth/improvemenets` on top of the shield/ spike (`tanmay/mvp-shield` merged in). **Not merged into `tanmay/mvp-shield` or `main`.** Every piece is behind its own flag; **all flags off = the spike's behaviour, unchanged** (checked below).

Before adopting any piece: fold it into the change with `/opsx:update` (tasks 2.3 / 2.4 / 2.7, the values from `shield/params.py`), then keep it only if `exp_egress` / `exp_ab` / the batch runner measure it better (K3).

## Switches

| Flag | Values | What it does | Code |
|---|---|---|---|
| `SHIELD_EST` | `off` / `interval` / `kf` | every hazard value as estimate ± σ; σ grows with age; stale and frozen readings skipped; `kf` adds a `[value, rate]` Kalman filter per probe with an innovation gate (a lone spike is gated, a corroborated one never), reset after N rejections. Rules see `worst(t) = max(raw, x + kσ)` (min for oxygen) | `estimator.py` |
| `SHIELD_WD_RATE` | `0` / `1` | watchdog also fires on a rising hazard (rate from the filter), OR-ed with the thresholds. Needs `SHIELD_EST` | `rules.watchdog` |
| `SHIELD_OCC` | `off` / `bayes` | occupancy as a log-odds Bayes filter: drifts toward occupied without evidence, clamp so one reading can't confirm empty, "empty" only if today's 10-sample rule AND the filter agree | `occupancy.py` |
| `SHIELD_ACT` | `off` / `on` | actuator watch: commanded ≠ effective after delay + slack, or gas pump on without the agent rising → suspect stuck; a suspect actuator is never "surely on" | `actuators.py` |
| `SHIELD_MODES` | `0` / `1` | hysteresis: enter PROTECT on the first hazard sign, leave only after `T_OFF` calm ticks; while holding, hazards() reports "recent hazard" (watchdog and R-LIFE-01 / R-PWR-02 keep holding) | `modes.py` |
| `TWIN_START` | `fixed` / `belief` | twin start points from the estimator: mean, worst-high, all-worst corner (person inside, flaming) instead of 3 fixed intensities. Needs `SHIELD_EST` | `twin.plan_from_belief` |

All tunable numbers, with their source and status (all **unsigned** first picks, not tuned yet): `shield/params.py`.

Example, everything on:

```
SHIELD_EST=kf SHIELD_OCC=bayes SHIELD_ACT=on SHIELD_WD_RATE=1 SHIELD_MODES=1 \
SHIELD_TWIN=1 TWIN_START=belief SIEMENS_CODE=... python -m shield.proxy
```

## How it plugs in (the one seam)

- `proxy.observe_many()` builds the beliefs as before, then calls `estimation.STATE.enrich(beliefs, readings, histories)`. With every flag off, `enrich` returns at once.
- `estimation.py` keeps per-rack state across observations, so filters advance by **simulation ticks** (`sample_tick + age_seconds`), never wall time.
- `RackBelief` gains `bound`, `rate`, `rising`, `suspect`, `hold`, `est` (all empty by default) and `worst(t)`. `hazards()`, `smoke_max`, `surely_on()` and R-DOOR-02 read `worst()` / `suspect`; the watchdog OR-s in `rising`.
- An unknown raw reading stays unknown: `worst()` returns `None` when the raw peak is `None`, even if the estimator has a guess. (The outline's sketch returned the bound there; that would have loosened the floor.)
- The decision line's `belief` gets an `est` block: per hazard `x, sigma, rate, bound, age, gated`, occupancy `p, logodds, empty_ticks, confirmed_empty`, actuator watch, mode, snapshot tick, active flags.
- With `SHIELD_OCC=bayes` the proxy fetches 24 proximity samples instead of 10 (each history route has its own rate budget).

Changed lines in existing files: `belief.py` (fields, `worst()`, 4 reads), `rules.py` (2 lines), `proxy.py` (4 lines), `twin.py` (`plan()` dispatches to `plan_fixed` / `plan_from_belief`).

## Checks (REAL, run 28 Nov on this branch)

| Check | Result |
|---|---|
| `python -m shield.test_estimation`: σ grows with age, Joseph form keeps P positive, stale and frozen readings skipped, rate estimated, lone spike gated / corroborated spike used, gated danger still in the raw peak, occupancy drift / clamp / confirm / reset, stuck actuator never surely on, rate watchdog fires below the threshold, hysteresis holds then releases, all off = identical summary | all pass |
| **`test_monotone`** (all flags on vs off, 150 random runs × 40 ticks with fires, sensor faults, people moving, lagging actuators) | **96,000 verdicts compared, none loosened**, 6,301 tightened; watchdog never does less |
| `python -m shield.test_rules`, `test_twin` | pass (unchanged) |
| `test_adversarial` (the second session's 7 gaps) | same 7 fail, flags off and on: those gaps need their own fixes |
| `scenario_check` on a private simulator through the real proxy: flags off / all on / all on + twin with belief start points | **9/9, 9/9, 9/9**; same score (18.58) |

Found and fixed while testing end to end: with 10 history samples the occupancy filter could never confirm "empty" on its first look (blocked gas on an empty rack: stricter, not unsafe); now 24 samples are fetched when it is on.

Not measured yet: the effect on deaths, dose and over-caution. That needs `exp_egress`, `exp_ab` and the batch runner with each flag on and off.

## Not built (outline step 7, only with numbers and time left)

- third twin branch (safe alternative) and `time_to_lethal`
- Version B shared state, full sigma point sets, sensor lanes, `.ulg` export
- NIS and coverage plots (offline, true state only in the batch runner)
- `test_monotone` replaying logged decisions from `runs/`: logged lines don't carry the full snapshots, so the test uses generated runs instead

## Integrating later

1. `/opsx:update` the change: requirements from `README.md` §5, tasks per flag, values from `params.py`.
2. Merge or cherry-pick the commit with the code; the hooks are small, conflicts would be in `belief.py` / `proxy.py` only.
3. Switch on one flag at a time, measure, write the numbers to `docs/BUILD_FACTS.md` as REAL, keep only what is better.
