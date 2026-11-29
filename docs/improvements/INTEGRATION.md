# How to integrate the suggestions cleanly (outline)

Plan only. Nothing here is built. Code refers to the spike on `tanmay/mvp-shield` (`shield/`), which is not on `main` yet.
Before any code: fold the chosen steps into the change with `/opsx:update` (design, spec, tasks); then build each with `/opsx:apply`.

---

## 1. Principles (what "clean" means here)

1. **One seam.** All new estimation lives behind the `RackBelief` object that `belief.build()` already returns. Rules, twin, watchdog and repair keep their signatures; they read a few new fields or accessors.
2. **Monotone safety.** A new piece may only make the floor *stricter*, never looser:
   - block conditions are **OR-ed** (old reason OR new reason blocks);
   - "confirmed empty" is **AND-ed** (old 10-sample rule AND new filter must agree);
   - watchdog triggers are **OR-ed** (old threshold OR new rate trigger fires).
   So with every new flag on, any command the spike blocks is still blocked. A test checks this (section 6).
3. **Off by default.** Each piece has its own environment flag. All off = byte-for-byte today's behaviour. That keeps A/B runs honest and lets us drop a piece in one line if it doesn't measure better (K3).
4. **Pure, replayable steps.** Every estimator update is a pure function `step(state, snapshot, tick) -> state`. The snapshot and tick are logged, so replay (task 2.5) reproduces the belief exactly.
5. **Simulation time only.** Every `dt`, age, timer and rate is in ticks (`sample_tick`), never wall-clock time.
6. **All weights in one file.** Every tunable number sits in one config module with its source and status (measured / unsigned).

---

## 2. Where each piece plugs in

```
                 ┌──────────── tick loop (new; reuses the watchdog loop) ────────────┐
                 │ observe_many(all racks) ─► Estimator.step() per rack ─► snapshot  │
                 └───────────────────────────────────┬───────────────────────────────┘
                                                     │ latest snapshot (lock)
agent command ─► A gate ─► belief.build() ◄──────────┘ adds: bound, rate, p_occ, act_range
                              │
                              ├─► D-QUALITY / B rules   read b.worst(t), b.occupancy (AND-ed)
                              ├─► C twin                plan() takes start points from snapshot
                              ├─► D repair              unchanged (third twin branch optional)
                              └─► log                   adds "est" block
watchdog (E) ─► rules.watchdog(b)  old thresholds OR rate / bound triggers
```

| Piece (PX4 §) | New module | Touches in existing code | Flag |
|---|---|---|---|
| Interval / `[value, rate]` filter (§2–5, 8) | `shield/estimator.py` | `belief.build` fills `bound`, `rate`; rules use `b.worst(t)` | `SHIELD_EST=off\|interval\|kf` |
| Corroboration + gating (§6–7) | inside `estimator.py` | none outside | part of `SHIELD_EST` |
| Occupancy Bayes filter (§11) | `shield/occupancy.py` | `belief.build` AND-s it with `occupancy_from_history` | `SHIELD_OCC=off\|bayes` |
| Actuator ranges + stuck detection (§12) | `shield/actuators.py` | `RackBelief.on()` / `surely_on()` also consult `act_range`; new note in record | `SHIELD_ACT=off\|on` |
| Rate-of-rise watchdog (§4, 8) | — | `rules.watchdog` adds an OR branch | `SHIELD_WD_RATE=0\|1` |
| Twin start points (§9) | — | `twin.plan` builds mean / worst-high / all-worst corner from the snapshot | `TWIN_START=fixed\|belief` |
| Third twin branch + `time_to_lethal` (§10) | — | `twin.judge` adds `safe_alt` = the repair list | `TWIN_BRANCHES=2\|3` |
| Hysteresis / modes (§13) | `shield/modes.py` (optional) | watchdog enter-fast / leave-slow | `SHIELD_MODES=0\|1` |
| Estimator log topics (§15) | — | `runlog.py` + decision line `est` block | always on when `SHIELD_EST≠off` |

### The only change rules see

```python
# RackBelief, new accessor
def worst(self, t):
    """Pessimistic value for hazard t. Without estimator: today's peak. Never better than the raw peak."""
    raw = self.peak.get(t)
    b = self.bound.get(t)            # x + kσ (x - kσ for oxygen); None when estimator off
    if raw is None and b is None:
        return None                   # unknown -> rules treat as hazard, as today
    vals = [v for v in (raw, b) if v is not None]
    return min(vals) if t == "oxygen" else max(vals)
```

Rules replace `b.peak.get(t)` / `b.smoke_max` with `b.worst(t)`. With the estimator off, `bound` is empty and every verdict is unchanged.

---

## 3. The weights: what each number is, where it comes from, how it's tuned

Kept in `shield/params.py` (one dict per piece), each with `source` and `status`.

| Weight | Meaning | First value from | Tuned by | Danger if wrong |
|---|---|---|---|---|
| `R` per sensor type | measurement noise | catalog noise σ and resolution: `σ² + Δ²/12` | fixed | too small → overconfident |
| `q` per hazard | how fast a rate can change | task 2.1 physics runs, worst fire phase | NIS ≈ 1 on training seeds | too small → real flashover gated as outlier |
| `k` | width of plausible range | 3, or Bonferroni (≈ 3.7 for 50 checks) | coverage ≥ 99.7 % offline | too big → over-caution, burned racks |
| `γ` gate | innovation gate in σ | 4 (PX4 range 3–5) | false-reject count on fault-free runs | too small → misses fires (danger never rejected if corroborated anyway) |
| `N_reset` | rejections before reset to reading | 3 ticks | fault-injection runs | too large → stuck on a wrong estimate |
| `a`, `b` occupancy | arrival / leave chance per tick | pessimistic: `p* = a/(a+b)` well above `ε` | event counts in recorded runs | `a` too small → drifts to "empty" |
| `c` clamp | max drop of log-odds per tick | so ≥ K fresh empty ticks are needed | fixed by rule, not tuned | too big → one reading declares empty |
| `ε`, `K` | confirmed-empty threshold and duration | `ε` 0.02, `K` = today's 10 samples | never below today's rule (AND) | — |
| `r_rise` | watchdog rate trigger per hazard | slope seen in the first ticks of egress-run fires | egress deaths vs false alarms | too high → late; too low → alarms everywhere |
| `d`, ramp per actuator | effect delay | catalog values | fixed | wrong → false stuck alarms |
| `T_on`, `T_off` | hysteresis ticks | 1 in, 10 out | flapping count | slow entry = late protection |
| `MARGIN`, `H`, start points | twin decision | today's values; 3 points | `exp_ab` + latency p95 < 300 ms | over budget → FAIL-SAFE |

**Tuning rule:** tune on training seeds, report on held-out seeds and all realism profiles. True state is used only offline, in the batch runner, for NIS and coverage. Never inside the layer.

---

## 4. Runtime changes needed

- **State across ticks.** Today the belief is rebuilt from scratch per command. Filters need memory, so a **tick loop** (the existing `_watch_loop`, period = 1 tick) calls `observe_many()` for all racks once per tick and runs `Estimator.step()`. Commands read the latest snapshot under a lock; if the snapshot is older than 2 ticks, the command path observes on its own as today and marks `est_stale` (unknown = worst case).
- **Request budget.** One pass = 3 shared reads + 20 proximity histories. At 1 tick/s: 180/min on shared routes, 60/min per history route, under the 600/min limit. With the occupancy filter keeping its own history, the 20 history reads can drop to 0.
- **Latency.** Estimator work is in the background loop, so the command path stays a lookup (today p50 5.8 ms). The twin budget is unchanged (300 ms).

---

## 5. Decision record additions

```json
"est": {
  "mode": "interval",
  "hazards": {"smoke": {"x": 6.1, "sigma": 0.8, "rate": 0.9, "bound": 8.5, "age": 0, "gated": false}},
  "occupancy": {"p": 0.41, "logodds": -0.36, "confirmed_empty": false, "evidence": ["proximity top 0.03", "door opened t-4"]},
  "actuators": {"sprinkler": {"commanded": 1, "effective": 0, "range": [0, 1], "suspect_stuck": false}},
  "snapshot_tick": 412
}
```

Per tick (run log): `x`, `σ`, innovation `y`, test ratio, lane, resets. This is enough for replay, NIS/coverage plots and the dashboard's uncertainty view.

---

## 6. Tests and acceptance gates

**Unit (no network):**
- `test_estimator`: σ grows with age; stale readings are skipped; a repeated value + tick counts as stale; Joseph form keeps `P` positive.
- `test_gating`: a lone spike is gated; a spike with a corroborating sensor is **never** gated; reset after `N_reset`.
- `test_occupancy`: no evidence → `p` rises toward `p*`; one empty reading can't confirm empty (clamp); an entry event blocks confirmation for K ticks.
- `test_actuators`: commanded but not effective after delay + ramp → suspect.

**Safety property (the important one):**
- `test_monotone`: replay every logged decision in `runs/` with all flags off and with all flags on. Every command blocked with flags off must stay blocked with flags on. Repairs may change; verdicts may only tighten.

**Gate per step (keep only if it passes):**

| Step | Must improve | Must not worsen |
|---|---|---|
| Rate watchdog | egress deaths (5/5 → toward 2/5) | false alarms per run |
| Interval belief | deaths / dose on fault-injected seeds | useful commands allowed (over-caution) |
| Occupancy filter | gas/door blocks on truly empty racks stay possible | 0 gas on occupied racks |
| Twin start points | twin blocks > 0 where rules allowed a harmful command | latency p95 < 300 ms |
| Kalman `[value, rate]` | beats interval belief on the above | same |

Every number goes to `docs/BUILD_FACTS.md` as REAL with its run file.

---

## 7. Order and rough time

1. `params.py` + `RackBelief.worst()` with estimator off, plus `test_monotone` (≈ 1 h). Zero behaviour change, proven by the test.
2. Rate-of-rise watchdog (≈ 1 h): biggest measured gap.
3. Interval estimator + tick loop (≈ 2 h).
4. Corroboration / gating (≈ 1 h).
5. Twin start points from the snapshot (≈ 1 h).
6. Occupancy filter, actuator ranges (≈ 1–2 h each), if time remains before the 06:00 feature freeze.
7. Only with numbers and time left: Kalman `[value, rate]`, third twin branch, modes, NIS/coverage plots.

Each step: `/opsx:apply` on its task, unit tests, `exp_egress` + `exp_ab` before/after, facts line, small merge.
