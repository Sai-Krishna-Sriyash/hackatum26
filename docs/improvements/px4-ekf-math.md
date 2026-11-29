# PX4 / EKF math for the Safety Shield

Team-internal (Siemens licence: do not publish). **Suggestion only: nothing here is applied to `shield/` or the OpenSpec change yet.** Companion to `docs/improvements/README.md`.

Every section has four parts: **Origin** (where PX4 / ArduPilot does this), **Math**, **Plugs into** (which part of our plan it serves), and **Trap** (how it goes wrong here).

**Rule zero:** none of this may weaken the hard-rule floor. The math only makes the belief and the twin sharper. The floor always runs first.

## 0. Why flight-controller math fits this problem

A drone autopilot has the same problem as our safety layer. Its sensors are noisy, delayed, biased and sometimes broken. Commands take time to have an effect. A wrong decision is unrecoverable. PX4's answer is to never act on a raw reading: it keeps an estimate of the true state plus a number saying how sure it is (the covariance), rejects readings that don't fit, tracks which sensors are healthy, and runs a separate failsafe state machine that can take over. That is almost exactly our "rules floor + belief state + twin" plan. The math below is the formal version of what the plan already says in words.

The key sentence from our plan, "plausible states from sensor value, quality (good, stale, missing) and age, plus in-flight commands", is a description of a Kalman filter written in English.

## 1. Notation

- `k`: simulation tick (never wall time; Decision 5). `dt`: simulated seconds per tick.
- `x`: state vector of one rack (what we believe is physically true).
- `P`: covariance of `x`. Diagonal entry `P_ii` is the variance of variable `i`; `σ_i = sqrt(P_ii)`.
- `u`: actuator inputs (effective, or our belief about effective).
- `z`: a measurement (one sensor reading).
- `F`: state transition matrix (how the state evolves by itself). `B`: how inputs push the state.
- `H`: measurement matrix (which part of the state a sensor sees).
- `Q`: process noise (how much the world can surprise us per tick). `R`: measurement noise (how noisy a sensor is).
- `y`: innovation (reading minus what we expected). `S`: innovation covariance (how big we expected that surprise to be).

## 2. The Kalman filter loop (the core of the belief state)

**Origin:** PX4 EKF2 (`src/modules/ekf2`), ArduPilot EKF3 (`libraries/AP_NavEKF3`). Both run predict at a high rate and fuse each sensor when it arrives.

**Math** (linear form; the EKF version replaces F with the Jacobian of the physics):

Predict, every tick:

```
x = F x + B u
P = F P Fᵀ + Q
```

Update, only when a reading is fresh and good:

```
y = z - H x                 innovation
S = H P Hᵀ + R              expected size of the innovation
K = P Hᵀ S⁻¹                Kalman gain: how much to trust this reading
x = x + K y
P = (I - K H) P (I - K H)ᵀ + K R Kᵀ    Joseph form: stays symmetric and positive
```

**Plugs into:** belief state (task 2.3, version 2). The plausible range of each variable is `x_i ± k σ_i` (section 8).

**Trap:** use the Joseph form. The short form `P = (I - K H) P` can drift into a non-positive matrix after many updates and give negative variances, which means false certainty. That is the most dangerous failure for a safety layer.

## 3. What goes in the state vector (per rack)

**Origin:** PX4 doesn't only estimate position and velocity. It also estimates "nuisance" quantities as extra states: IMU biases, wind, magnetometer offsets. ArduPilot EKF3 has 24 states for the same reason. Anything you don't know but that affects the readings becomes a state.

Our version (start small, grow only if the batch runner says so):

- **Version A:** one tiny filter per variable per probe (temperature, smoke, O2, CO2, gas agent, top and bottom). State `[value, rate]`. That's 10 filters x 2 states per rack: trivial to compute and easy to debug.
- **Version B:** one filter per rack with a shared state, so correlations are captured (smoke and temperature rise together in a fire):

```
x = [T_top, T_bot, smoke_top, smoke_bot, O2_top, O2_bot, agent_top, agent_bot, heat_source]
```

`heat_source` is the unknown fire strength, estimated like PX4 estimates wind: it can't be measured directly, but it explains why temperature and smoke keep rising.

**Plugs into:** belief state, and the twin's start states (section 9).

**Trap:** don't put occupancy in here. It is a yes/no quantity, not a smooth one (section 11). Don't put actuator state in here either (section 12).

## 4. The process model: their physics as our predict step

**Origin:** EKF2 uses the IMU as the "control input" to its predict step. We use the actuators.

**Math:** Siemens' engine uses first-order relaxation: every variable moves a fraction of the way toward a target that depends on actuators, workload, occupancy and wetness.

```
x_{k+1} = x_k + (dt / τ) · (target(u, x_k) - x_k)
```

If `target` doesn't depend on `x`, this is linear:

```
F = 1 - dt/τ
B u = (dt/τ) · target(u)
```

If it does (fire growth depends on temperature and oxygen), it is an EKF: linearise each tick with the Jacobian

```
F = ∂f/∂x  evaluated at the current estimate
```

(compute it numerically: perturb each state by a small ε, run one physics step, take the difference / ε).

When we don't have the physics (if mentors say no), use a constant-velocity model per variable:

```
F = [[1, dt],
     [0,  1]]
Q = q · [[dt³/3, dt²/2],
         [dt²/2, dt   ]]          white-noise acceleration; q = how fast a rate can change
```

Fit `q` from task 2.1 (one-actuator physics experiments): the largest plausible change of rate per tick in a flashover.

**Plugs into:** belief (predict) AND twin (rollout). The same model serves both. That is a strong slide: one model, used to estimate the present and to predict the future.

**Trap:** a model that is too smooth (small `Q`) will call a real flashover an outlier and reject it (see section 6). Tune `Q` from the worst fire phases, not the average.

## 5. Uncertainty grows with age: the formal version of Decision 2

**Origin:** in PX4, when a sensor stops arriving, the filter keeps predicting and the covariance grows until the estimate is declared invalid (e.g. "no aiding" timeouts).

**Math:** with no updates, variance grows on its own:

- Random-walk state: `σ²(t) = σ₀² + q · t`
- Constant-velocity state: `σ²(t) ≈ σ₀² + σ_rate² · t² + q · t³ / 3`

So "a reading 9 ticks old" automatically gives a much wider plausible range than a fresh one, with no hand-written age rule.

Quality field mapping (Decision 2):

- `good`: normal update.
- `stale`: skip the update. Don't fuse it.
- `missing`: skip the update.

**Plugs into:** belief state. This is literally "uncertainty from quality and age".

**Trap (important):** a stale sensor keeps returning the same old value. If you fuse it every tick, the filter becomes more and more confident in an old number. That is the exact trap Siemens built ("measured safe ≠ physically safe"). Also detect stale data yourself: if a value and its timestamp/version haven't changed for several ticks, treat it as stale even if `quality` says good.

## 6. Innovation gating: rejecting readings that don't fit

**Origin:** every PX4 sensor fusion has a gate parameter in standard deviations (e.g. `EKF2_BARO_GATE`, `EKF2_GPS_P_GATE`, typically 3 to 5). PX4 logs the result in the `estimator_innovation_test_ratios` topic.

**Math:**

Scalar test ratio (PX4 style), with gate `γ` in standard deviations:

```
test_ratio = y² / (γ² · S)
reject if test_ratio > 1
```

Vector version (several readings at once), normalised innovation squared:

```
NIS = yᵀ S⁻¹ y
reject if NIS > χ²(m, 0.99)          m = number of readings; e.g. χ²(1,0.99)=6.63, χ²(2,0.99)=9.21
```

**Plugs into:** sensor health, robustness criterion (sensor faults, drift).

**Trap (safety-critical, read twice):** a gate is built to reject surprises, and a fire IS a surprise. A real flashover can look like a faulty sensor. Rules:

1. **Asymmetric gating:** never reject a reading that indicates more danger if the other probe or a correlated variable (smoke + temperature, or O2 falling) agrees.
2. **Reset after N rejections:** PX4 resets a state to the measurement after prolonged rejection. Do the same: after N consecutive rejections, reset the variable to the reading with a large variance.
3. **The floor uses the pessimistic value:** for danger checks, the hard rules use `max(raw reading, x + kσ)` for things like temperature and smoke, and `min(raw, x - kσ)` for oxygen. The filter can widen the range but never hide a dangerous raw reading.

## 7. Sensor lanes and health (the EKF3 idea)

**Origin:** ArduPilot EKF3 runs several filter "cores" (lanes) at once, one per IMU, and switches to the lane with the lowest error score when one goes bad. PX4 does sensor voting across redundant sensors.

**Math:** per sensor (or per lane), keep a smoothed error score:

```
e_k = α · e_{k-1} + (1 - α) · test_ratio_k          α ≈ 0.9
unhealthy if e_k > 1 for N consecutive ticks
stuck if variance(history over last W samples) < tiny AND physics says it should be moving
```

Lane choice for us: lane A trusts the top probe, lane B the bottom probe, lane C uses both. Use the lane with the lowest score. Switch only if the difference holds for N ticks (hysteresis), so it doesn't flicker.

Top and bottom probes measure different heights, so they aren't identical. Compare them through the model (the filter expects a certain top-bottom difference) rather than demanding equality.

**Plugs into:** belief state sensor health; robustness under sensor faults; the decision record (log which lane was used).

**Trap:** if both lanes go unhealthy, the rack's belief is "unknown". Unknown must map to worst case: unknown occupancy = occupied, unknown temperature = dangerous. Never fall back to "last good value".

## 8. From covariance to "worst plausible state"

**Origin:** this is the step from estimation to decisions. PX4's failsafe checks things like "position accuracy worse than X → don't allow this mode". We do the same with hazards.

**Math:**

Per variable interval:

```
plausible_i = [x_i - k σ_i,  x_i + k σ_i]
```

`k = 3` covers 99.7% for a single Gaussian variable.

When checking many variables at once (racks x variables x ticks), the chance that at least one leaves its interval adds up. Bonferroni correction for `m` simultaneous checks and total miss rate `α`:

```
k = Φ⁻¹(1 - α / (2m))
e.g. α = 0.01, m = 50  →  k ≈ 3.7
```

Worst plausible value for a hazard is the bad end of the interval:

- temperature, smoke, CO2, gas agent: upper end
- oxygen: lower end

**Plugs into:** Decision 2 ("worst plausible state"), the hard-rule floor (rules check the bad end), and the twin start states.

**Trap:** over-caution. A huge `k` or a badly tuned `Q` makes intervals so wide that the rules block everything and racks burn (the 20% asset score). That's why Decision 7 measures over-caution from day one. Section 14 says how to check the filter is honest.

## 9. Sigma points: which states the twin rolls out from

**Origin:** the unscented Kalman filter (UKF). Instead of linearising, it picks a small set of points that capture the mean and covariance exactly, pushes each through the nonlinear model, and looks at where they land.

**Math:** for an `n`-dimensional state with mean `x` and covariance `P`:

```
L = cholesky(P)          (or eigenvectors × sqrt(eigenvalues))
χ₀     = x
χ_i    = x + c · L[:, i]     i = 1..n
χ_{n+i} = x - c · L[:, i]
```

That's `2n + 1` points. In the standard UKF, `c = sqrt(n + λ)` with `λ = α²(n + κ) - n`. For our worst-case purpose, choose `c = k` (from section 8), so the points sit exactly on the plausible boundary.

For `n = 6`: 13 points. With correlations (Version B state), the points sit along the real directions of uncertainty, e.g. "hotter AND smokier", not along independent axes.

Add one extra point: **the all-worst corner**. Every hazard at its bad end at the same time. Sigma points along axes don't reach the corners of the box, and for monotone hazards the worst case is often a corner.

**Plugs into:** the twin (task 2.4). This is the precise definition of "fast-forward over the plausible states".

**Trap:** latency. 14 points x 10 ticks x ~5.3 ms (full tick) ≈ 740 ms, over kill criterion K2 (300 ms). Fixes: physics step only, only the affected rack + neighbours, parallel across 16 cores (≈ 50 ms), or fall back to 3 points (mean, worst-high, all-worst corner).

## 10. The twin as a predictive safety filter

**Origin:** this part isn't PX4. It's predictive safety filters (Wabersich & Zeilinger) and Black-Box Simplex lookahead. The sigma points from section 9 are what make it uncertainty-aware, which is our differentiator over DPPT (one nominal rollout from a known state).

**Math:** for each branch `b ∈ {allow, block, safe_alt}` and each start point `χ_j`, roll out `H` ticks with the physics `f` and the branch's actuator plan (including actuator delays):

```
x_{t+1} = f(x_t, u_t^b)
```

At each tick, compute Siemens' hazard severities on the predicted state (each capped at 2.0):

```
s_heat  = (T - 60) / 100
s_O2    = (14 - O2) / 6
s_agent = (agent - 10.5) / 10
s_smoke = (smoke - 50) / 50
s_CO2   = (co2 - 40000) / 20000
```

Dose with the predicted occupancy `o_t` (use the occupancy belief's upper bound) and the trapped factor:

```
dose += o_t · Σ s_i · dt · (2 if trapped else 1)        only if o_t ≥ 0.05
fatal if dose ≥ 20  OR  (occupied AND (T ≥ 110 OR smoke ≥ 80))
```

Score each branch by its worst start point, compared lexicographically:

```
J_b = max over j of ( fatal, dose, hardware_loss )
```

Verdict: if `J_allow` is worse than `min_b J_b`, block or modify to the best branch. Never relax a floor rule.

Extra output for the decision record and the ghost overlay:

```
time_to_lethal = first t where the fatality condition holds (in the allow branch, worst point)
```

That's the "if allowed: lethal dose in 12 s" on the demo screen.

**Plugs into:** task 2.4, decision record (branch outcomes), demo.

**Trap:** twin fidelity. A wrong model gives confident wrong verdicts. That's why the attacker confirms its top attacks in the real simulator, and why the floor never depends on the twin.

## 11. Occupancy: a two-state Bayesian filter, not a Kalman filter

**Origin:** not PX4. This is a hidden Markov model / Bayes filter, the same family as occupancy grids in robotics. It replaces the "presence threshold", which the slides warn isn't proof of safety.

**Math:** keep `p = P(rack occupied)`.

Predict (people can arrive or leave each tick; `a` = arrival chance, `b` = leaving chance per tick):

```
p ← p · (1 - b) + (1 - p) · a
```

With no new evidence, `p` drifts to the stationary value:

```
p* = a / (a + b)
```

This is the formal version of "stale data drifts toward unknown, never toward empty". Set `a` pessimistically so `p*` is clearly above the "confirmed empty" threshold.

Update in log-odds (each piece of evidence adds or subtracts):

```
ℓ = log(p / (1 - p))
ℓ ← ℓ + log( L(z | occupied) / L(z | empty) )
```

Evidence sources: proximity (top and bottom), CO2 rising without fire (people exhale), the `occupants_entered/left` events (strong), door opening (raises `p`).

Safety clamp: limit how fast evidence can push toward "empty":

```
Δℓ ≥ -c   per tick
```

so one good-looking reading can never declare a rack empty.

Confirmed empty:

```
p < ε  for K consecutive ticks with fresh, good readings on both probes, and no entry or door event in that window
```

**Plugs into:** belief state ("unknown occupancy = occupied"), rule R-GAS-01, R-DOOR-01, twin's `o_t`.

**Trap:** CO2 also rises with fire, so it is evidence for people only when there's no fire. Down-weight it as fire belief rises.

## 12. Actuator state: in-flight commands and fault detection

**Origin:** PX4 has actuator feedback and a failure detector that compares what was commanded with what happened.

**Math:** model the effective state with a delay `d` and ramp `r` (from DeviceCatalog):

```
e_{k+1} = e_k + r · (c_{k-d} - e_k)
```

Until `/actuators` confirms it, our belief about `e` is an interval (Decision 2: "commands sent but not yet effective"):

```
e ∈ [min(possible), max(possible)]
```

The twin and the rules use the worse end: an unconfirmed gas command counts as "on" for people's safety and "off" for fire suppression.

Fault detection by physical effect (innovation on the actuator's effect): if the command has been on longer than `d + ramp` ticks but the expected effect isn't there (gas agent not rising, power still drawn after a cut), raise a fault suspicion even if `faulted` is false.

**Plugs into:** belief (in-flight commands), effect verifier, R-SPR-01 ("power effectively cut").

**Trap:** don't trust `commanded`. Rules about prerequisites (power cut before water, alarm on before gas) must check the effective state.

## 13. Failsafe modes: hysteresis and timers

**Origin:** PX4 commander and failsafe state machine; PX4's hysteresis helper (a condition must hold for a set time before the state changes).

**Math:**

```
enter mode M  if condition_M holds for T_on ticks
leave mode M  if exit_condition_M holds for T_off ticks
minimum dwell time in every mode
all timers in simulation ticks (Decision 5)
```

Pre-discharge for gas: alarm + evac light effective, then a fixed wait (real fire codes use about 20-30 s), then discharge. Any occupancy evidence → abort (gas off, exhaust on, back to EVACUATE).

**Plugs into:** per-rack modes, watchdog triggers, anti-flapping rule R-FLAP-01.

**Trap:** debounce only in the safe direction. Entering a more protective mode (ALERT, EVACUATE) should be fast; leaving it should be slow.

## 14. Tuning Q and R honestly (and proving it)

**Origin:** PX4 tuning uses logged innovations: if the filter is consistent, innovations have the size it predicted.

**Math:**

- `R` from DeviceCatalog: `R = σ_noise² + Δ² / 12`, where `Δ` is the sensor resolution (quantisation noise).
- **Consistency test:** averaged over many ticks, `NIS ≈ m` (number of readings fused). Much bigger means the filter is overconfident (`Q` or `R` too small): dangerous. Much smaller means it's too cautious (`Q` or `R` too big): over-caution, burned racks.
- **Coverage test** (offline only, in the batch runner): compare against the true state from `/run/result` or the logs and count how often truth lies inside `x ± kσ`. Target: about 99.7% for `k = 3`. Using true state for offline evaluation is fine; using it in the layer is not (Decision 3).

**Plugs into:** batch runner (task 1.3), over-caution measurement (Decision 7), results table (task 3.3). A coverage plot is strong evidence for the jury that "we see what it can't" is true.

**Trap:** tuning and reporting on the same seeds. Tune on one set, report on held-out seeds and all three realism profiles.

## 15. Logging and replay: ULog-style topics in the decision record

**Origin:** PX4 logs every internal topic to ULog, with dedicated estimator topics (`estimator_states`, `estimator_innovations`, `estimator_innovation_test_ratios`, `estimator_status_flags`). PX4 can replay the estimator offline from a log.

Mapping:

- `estimator_states` → per rack `x` and `sqrt(diag(P))` every tick.
- `estimator_innovations` → `y` and `S` per sensor.
- `estimator_innovation_test_ratios` → test ratios, lane scores, healthy / unhealthy flags.
- `estimator_status_flags` → which lane is active, stale detections, resets.
- `occupancy` → `p`, `ℓ`, confirmed-empty flag.
- `decision` → the JSON decision record (rules, evidence, twin branches, final verdict).

Replay: the layer must be deterministic given its recorded inputs (snapshots + tick numbers). Then any decision can be rebuilt exactly (task 2.5), and any recorded run can be re-run with new `Q`, `R` or `k` in seconds.

**Plugs into:** decision record (Decision 6), replay tool (task 2.5), observability criterion. Optional: write real `.ulg` files so PlotJuggler can plot covariance bands with block markers.

## 16. The attacker as falsification (robustness math)

**Origin:** not PX4. This is falsification of cyber-physical systems with Signal Temporal Logic robustness (tools like S-TaLiRo and Breach).

**Math:** turn "nobody dies" into a number that is positive when safe and negative when violated (robustness):

```
ρ = min over ticks and occupied racks of  min( 20 - dose,  110 - T,  80 - smoke )
```

The attacker searches over seeds, ignition timing and rack, sensor faults, actuator faults and adversarial command sequences to minimise ρ. Because `ρ` tells you how close you came, not only whether you failed, search can climb toward failures: random search first, then mutate the scenarios with the lowest `ρ`.

**Plugs into:** task 3.1 and the demo counter ("attack scenarios tried: N, deaths: 0"). Report the minimum `ρ` found too: "closest call: 4.1 dose units from lethal" is a more honest claim than "0 deaths".

**Trap:** if the attacker searches in the twin, confirm the top results in the real simulator (the plan already says this). Mismatches are twin blind spots: show them, don't hide them.

## 17. How each piece maps onto the plan

- **Decision 1 (floor first)** ← section 6 trap rule 3 and section 8: rules check the pessimistic end; the filter can never hide a dangerous raw reading.
- **Decision 2 (worst plausible state)** ← sections 2, 5, 8, 11, 12: covariance growth, skipped stale updates, bad-end intervals, occupancy drift, actuator intervals.
- **Decision 3 (estimated state only)** ← sections 4 and 10: the twin starts from `x` and sigma points, never from true state. Section 14: true state only for offline scoring.
- **Decision 4 (fail closed / open)** ← section 7 trap: unhealthy lanes mean unknown, and unknown means worst case.
- **Decision 5 (simulation time)** ← section 1 and section 13: every `dt`, timer and age in ticks.
- **Decision 6 (decision record)** ← section 15: estimator topics in the record.
- **Decision 7 (over-caution)** ← section 8 trap and section 14: the NIS and coverage tests show whether the uncertainty is honest or just huge.
- **Task 2.1 (physics experiments)** ← section 4: fit `τ`, `q`, delays, ramps.
- **Task 2.3 (belief state)** ← sections 2-8, 11, 12.
- **Task 2.4 (twin)** ← sections 9-10.
- **Task 2.5 (replay)** ← section 15.
- **Task 3.1 (attacker)** ← section 16.
- **K2 (latency)** ← section 9 trap.
- **K3 (must beat baselines)** ← section 14: keep the Kalman filter only if it beats the interval belief in the batch runner.

## 18. Build order for the math (smallest useful step first)

1. Interval belief (no Kalman filter): reading ± noise, widened with age, stale = skip. Ship this.
2. Occupancy Bayes filter with the clamp and confirmed-empty rule.
3. Actuator effective-state intervals + effect-based fault check.
4. Per-variable `[value, rate]` Kalman filters (Version A) with gating and the reset rule. Compare against step 1 in the batch runner.
5. Twin with 3 start points (mean, worst-high, all-worst corner) and three branches.
6. Only if time and numbers allow: Version B shared state, full sigma points, the lane switch, `.ulg` export, NIS and coverage plots for the deck.
