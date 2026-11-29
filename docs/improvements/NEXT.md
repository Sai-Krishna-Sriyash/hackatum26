# Next improvements (Parth, 28 Nov, after building BUILT.md)

Suggestions only, not built. Each one is backed by something we measured or saw today, and maps to an existing task (idea lock: no new concepts). Same rule as before: `/opsx:update` first, keep only what measures better.

## A. Gaps we know about (evidence in hand)

| # | Problem (evidence) | Suggestion | Task | Effort |
|---|---|---|---|---|
| A1 | **The estimator only moves when someone asks.** The proxy runs the filters on each agent command; the watchdog loop is off by default (`SHIELD_WATCH_PERIOD=0`). With the local model the agent sends a command every ~90 s, so filters skip ~90 ticks and the rate estimate is blind in between. | Turn on a 1-tick background loop when any estimation flag is on (INTEGRATION.md §4): `observe_many` all racks once per tick, commands read the latest snapshot, and observe on their own if it is older than 2 ticks. | 2.3 / 2.7 | 1 h |
| A2 | **Stale data skips the evacuation repair** (the second session's test 1): D-QUALITY returns before the rule floor, so gas on a rack with a stale sensor is blocked without turning on alarm + evac light. | Run the rule floor first and take its repair; D-QUALITY only decides allow / block. | 2.2 | 20 min |
| A3 | **Fail-safe refuses safe commands** (the second session 2 and 4): on timeout or 429, door unlock and gas stop are refused; with stale data, power cut and mist on a dead rack are blocked. | Fail closed only in the dangerous direction: value 0 for gas / lock / hvac / exhaust is always safe to forward; power cut (power_breaker=1) is the safe direction. | 2.2 | 30 min |
| A4 | **HVAC passes in an early fire** (the second session 3): R-HVAC-01 uses smoke 25. | Use the EARLY smoke threshold (5) or `worst("smoke")` with the rate trigger. | 2.2 | 10 min |
| A5 | **Pass-through forwards plant writes** (the second session 5): `simulate/update`, `simulation/reset` go through untouched. | Allow-list: only read routes and `actuator/<name>/command` pass. | 1.2 | 15 min |
| A6 | **A frozen "good" proximity sensor reads as confirmed empty** (the second session 6). Our estimator catches frozen *hazard* sensors (`STUCK_TICKS`), the occupancy rule doesn't. | Same repeated-value check on proximity histories; a frozen probe = not good. | 2.3 | 20 min |
| A7 | **Door lock allowed while gas is commanded but not yet measured** (the second session 7). | R-DOOR-02 also blocks when `on("gas_pump")` (in flight counts). | 2.2 | 10 min |
| A8 | **The twin never changes a decision** (0 of 156 in `exp_ab`). Its start states are crude and it only judges the 5 risky actuators after the rules allowed them. | `TWIN_START=belief` is built; next: measure it in `exp_ab`, then add the third branch (the repair) so the twin can pick the least harmful action instead of only saying yes / no. | 2.4 | 1–2 h |
| A9 | **The twin is too slow on a laptop**: 300–700 ms per check against a 300 ms budget → FAIL-SAFE blocked safe commands (3 of 9 scenario checks failed until the budget was raised to 1.5 s). | Measure on the event machine; if still slow: roll only the affected rack (+1 neighbour), H = 6 instead of 10, or cache identical start points. Kill criterion K2 if p95 stays > 300 ms. | 2.4 | 1 h |
| A10 | **The watchdog is too late** (egress: 5 of 5 die with the watchdog, 2 best case). | `SHIELD_WD_RATE` is built; next: measure it in `exp_egress` and tune `RISE` on training seeds. | 2.7 | 30 min + runs |
| A11 | **The batch runner measures a different layer**: its `ours` is `bench/policies/ours.py`, not `shield/`. (`tanmay/bench-compare` starts fixing this.) | One decision core: `shield` exposes `decide(name, value, view)` + `on_tick(view)` so the proxy and the runner call the same code. | 1.3 | 1 h |

## B. Make the new estimation pieces honest

| # | Suggestion | Why | Task |
|---|---|---|---|
| B1 | **Tune `params.py` on training seeds, report on held-out seeds**, per realism profile. Every value is "unsigned" today. | Untuned R / q / k can be overconfident (dangerous) or so wide that everything is blocked (racks burn). | 2.3 |
| B2 | **Coverage + NIS check in the batch runner** (true state offline only): how often is the true value inside `x ± kσ`? Target ≈ 99.7 % for k = 3; NIS ≈ 1. | The only real proof that "we see what the agent can't" is not just huge error bars. | 1.3 / 3.3 |
| B3 | **Over-caution as a number next to deaths**: useful commands refused, hardware lost, time to suppression, with each flag on vs off. | The new pieces only tighten; we must show they don't freeze the plant. | 3.3 |
| B4 | **Replay with estimation state**: log the snapshot + tick per decision so `shield/replay.py` (Baava, 2.5) can re-run the filters and reproduce `est` exactly. | Today the `est` block is logged but can't be re-derived from the log. | 2.5 |
| B5 | **Per-flag A/B in one command**: `exp_ab` and `exp_egress` take a list of flag sets and print one row each. | Makes "keep only what measures better" a 5-minute job. | 2.4 / 2.7 |

## C. Make it visible (demo and pitch)

| # | Suggestion | Task |
|---|---|---|
| C1 | Dashboard: show the `est` block in the selected decision: value ± σ bands in the charts, occupancy probability, "frozen sensor" and "suspect stuck" tags, the mode (PROTECT holding). | 3.2 |
| C2 | Results tab: one row per flag set from B5, so the effect of each piece is on screen. | 3.2 / 3.3 |
| C3 | "Closest call" next to "deaths: 0" from the attacker (robustness ρ, px4-ekf-math.md §16). | 3.1 |

## Suggested order

A2–A7 first (small, each closes a failing test), then A1 (makes every estimation flag meaningful live), then A10 and A8 with B5 (measure before keeping), then B1–B3. C1 once any flag is kept.
