# Fly-by-wire view of the shield (suggestions only, 29 Nov)

**Nothing here changes the build.** Same rule as the rest of this folder: a piece goes in only through `/opsx:update` (plan) and `/opsx:apply` (code), mapped to an existing task, and stays only if it measures better (K3). **Idea lock:** this is a framing of what we already have plus small changes inside existing tasks. It is not a new concept. Items marked *needs team decision* are new enough that the team must agree before building them.

Feature freeze is Sunday 06:00. Section 5 lists what fits before then.

---

## 1. The analogy in one paragraph

In a fly-by-wire aircraft the pilot doesn't move the control surfaces. The pilot sends demands. Deterministic flight computers turn them into surface movements, but never outside a protected envelope (no stall, no overspeed, no over-bank). The computers degrade gracefully when sensors fail, run a command lane and an independent monitor lane, and a last-moment auto-recovery (Auto-GCAS, alpha floor) takes over only when a crash is otherwise certain. **Swap the pilot for the Hermes agent and that is our shield.** The agent has intent; the shield owns the envelope.

Pitch line option: *"Fly-by-wire for critical infrastructure: the LLM flies, the envelope protects."* It also answers the jury's "beyond data centers" criterion, because the pattern comes from aviation.

---

## 2. Mapping onto what we already have

| Aircraft | What it does there | Ours today (spike + this branch) | Status |
|---|---|---|---|
| Pilot | sends demands, can be wrong or slow | Hermes agent via `shield/proxy.py` | exists |
| Envelope protection (Airbus) | pilot can't push past hard limits; gets "as much as is safe" | rule floor R-GAS/DOOR/PWR/SPR/EXH/HVAC/LIFE (`rules.py`) + repair D (`modified`, `applied_instead`) | exists (2.2, 2.6) |
| Air data computers, voting | 3 independent air data units, no single probe trusted | belief (`belief.py`) + `SHIELD_EST` (`estimator.py`): `worst = max(raw, x + kσ)`, gating, frozen-sensor check | exists, flag-gated (2.3) |
| Control laws: normal → alternate → direct | fewer protections and permissions as sensors fail | D-QUALITY (stale data → block risky) is a crude "alternate law" | partial (2.2 / 2.3) |
| Command / monitor lanes | two channels compute the same thing; disagreement → more restrictive / self-disconnect | none at runtime | missing (*needs team decision*, section 4) |
| Auto-GCAS / alpha floor | takes over at the last moment, minimum action, hands back | watchdog W-01 (alarm + evac only); `SHIELD_WD_RATE` rate trigger | exists, too late (2.7; egress 5/5 vs 2/5) |
| ECAM fire procedure | fixed drill; each step confirmed before the next | repair chain gas → alarm + evac; R-SPR-01 needs power *effectively* off | partial (2.2 / 2.6) |
| Guarded switch (arm, then fire) | critical switch needs the cover lifted first | R-GAS-03 (alarm + evac first); no pre-discharge wait | partial (NEXT.md / README §8 "gas pre-discharge wait") |
| Minimum equipment list | broken instrument → restricted operation | D-QUALITY per actuator (README §8 "D-QUALITY scope") | partial (2.2) |
| Mode annunciator | the crew always sees the automation's mode | refusal `reason` to the agent; mode in the decision record; dashboard (3.2) | partial |
| Hysteresis helpers | debounce mode changes | `SHIELD_MODES` (`modes.py`): PROTECT in fast, out slow | exists, flag-gated |
| Partitioning (ARINC 653) | critical functions isolated, fixed schedule, bounded time | watchdog thread inside the proxy process; twin 300 ms budget → FAIL-SAFE | partial |
| Small certified core | only the kernel needs high assurance | floor + FAIL-SAFE bound the agent and the twin | exists (Decision 1, 4) |
| Flight data recorder | reconstruct any event | decision JSONL + run recorder `runlog.py` + replay (2.5) | exists / in progress |

**Reading of the table:** most of the architecture is already built. The aviation view adds three sharpened ideas (control laws, monitor lane, confirmed checklists) and a clear story for the deck.

---

## 3. Suggestions, ranked (each inside an existing task)

### F1. Per-rack control laws (task 2.2 / 2.3)

Generalise D-QUALITY into an explicit per-rack law, computed once per observation from the belief and logged in every decision:

- **NORMAL law:** hazard sensors good, occupancy evidence fresh. Agent has full authority within the floor; twin runs for risky commands.
- **ALTERNATE law:** any hazard or proximity sensor stale, frozen or gated for N ticks, or `σ` above a limit. Gas and door lock unavailable (block, repair to alarm + evac). Reversible, human-safe actions still pass.
- **DIRECT law:** both probes of a hazard type, or both proximity probes, unusable. The rack is treated as occupied + on fire: watchdog keeps alarm + evac on, refuses power restore, and (if the team agrees on the protective watchdog set in README §8) unlocks the door and turns HVAC off.

Rules:
- Laws only tighten (monotone safety, INTEGRATION.md §1.2): every law's block set ⊇ the law above it.
- Degrade fast, recover slow: reuse `modes.py` hysteresis (`T_ON` / `T_OFF`).
- The law name goes in the refusal reason ("rack 4 ALTERNATE law: stale rack4-top-proximity; gas unavailable") and in the decision record.
- Check: a test that, for every recorded decision, NORMAL-allowed ⊇ ALTERNATE-allowed ⊇ DIRECT-allowed.

Why: this turns "sensor faults" (stage-2 robustness) into a mechanism judges recognise in one sentence, and fixes README §8 "D-QUALITY scope" over-caution (a stale CO2 sensor shouldn't block a power cut).

### F2. Independent monitor lane as a test oracle (tests / 3.1)

Write a second, deliberately simple rule set (`tests/monitor_lane.py`): raw pessimistic readings only, no estimator, no twin, a handful of life rules (no gas unless both proximity probes good and < 0.10 for 10 samples; no lock if any proximity ≥ 0.10 or unknown; no sprinkler unless power effectively cut; no alarm/evac off with any hazard sign). Ideally written by someone other than the author of `rules.py` (dissimilar redundancy).

- **Now (inside the idea lock):** run it as an oracle over every decision line in `runs/` and over the challenge suite. Any command the shield allowed but the monitor would block is a bug or a documented exception. Cheap and finds real bugs.
- **Later (*needs team decision*):** run it at runtime as a veto: final = most restrictive of the two lanes, disagreement logged. Only if the oracle run shows it never blocks something useful.

### F3. Fire modes as confirmed checklists (task 2.6 / 2.7)

Write the suppression path like an ECAM drill. Each step waits for the **effective** state, with a timeout in ticks:

1. alarm + evac light effective;
2. occupancy: confirmed empty → gas path; else → water path;
3. water path: power cut effective (R-SPR-01 already requires this) → sprinkler;
4. gas path: HVAC off, exhaust off, door per R-GAS-02, pre-discharge wait N ticks with abort on any presence → gas;
5. step timeout or `SHIELD_ACT` suspect-stuck → escalate to the other path, log it.

This is the existing repair (2.6) plus the README §8 "gas pre-discharge wait" and "protective watchdog set", written as one ordered sequence instead of separate rules. Also closes challenge gap 1 (gas never aborted).

### F4. Auto-GCAS rules for the watchdog (task 2.7)

Auto-GCAS design principles, applied to W-01 and any protective action we add:

- **Last moment, but not too late:** trigger on predicted time-to-danger < the agent's reaction time (rate trigger `SHIELD_WD_RATE` is the first step), not on a fixed threshold.
- **Minimum action:** only the affected rack, only the actions that remove the danger.
- **Never from one sensor** (see section 6, MCAS).
- **Hand back:** after the danger clears and hysteresis expires, stop acting and say so in the record.

### F5. Annunciation (tasks 2.6 / 3.2)

Every refusal reason states law, mode, rule ID and the next allowed action. The dashboard shows each rack's law and mode like a flight mode annunciator. The agent reads the reason, so this also steers it (README §3 item 9).

### F6. Partitioning (task 1.2 / 2.7, after freeze only if cheap)

Run the watchdog loop as its own process (or at least isolate it from proxy request handling) so a crashed or blocked proxy can't stop protection. Lower priority: only if the batch runner shows proxy stalls.

---

## 4. What stays out (idea lock)

- Runtime monitor-lane veto (F2 "later"): *needs team decision*.
- Formal proof of the laws (Z3): out, as in README §2.
- Any LLM in the decision path: never.

---

## 5. What fits before the 06:00 freeze

1. **F2 oracle** (1 h): small file, runs over existing logs, finds bugs. No change to the shield.
2. **F1 laws, minimal version** (1–2 h): compute NORMAL / ALTERNATE / DIRECT from the existing `data_ok`, stale and frozen flags; log the law; ALTERNATE blocks gas and lock; reason names the law. Behind a flag `SHIELD_LAWS=1`, off by default like the others.
3. **F5 reasons** (30 min): law + mode + next allowed action in the reason text.
4. Deck slide (section 7), for 3.4.

F3, F4 and F6 only if a teammate is already in that code.

Each: `exp_egress` and `exp_ab` before and after, numbers to `docs/BUILD_FACTS.md` as REAL, keep only if better.

---

## 6. Lessons from aircraft accidents (for the deck)

- **Boeing 737 MAX / MCAS:** one angle-of-attack sensor could trigger repeated automatic nose-down commands, and pilots weren't told the system existed. Ours: no automatic action from a single sensor, limit how often the watchdog repeats an action, always tell the agent what was done and why.
- **Air France 447:** iced pitot probes gave bad airspeed, the autopilot disconnected, the flight computers dropped to a degraded law and the crew lost track of the situation. Ours: when a rack degrades, the reason says so plainly; degraded laws get simpler and more conservative, never more surprising.

Check facts against a source before they go on a slide (AGENTS.md: claims need a check). These two are well-documented accidents; cite the official investigation reports.

---

## 7. Deck slide sketch (3.4)

Title: *Fly-by-wire for critical infrastructure*

- Pilot = Hermes agent (intent, slow, sometimes wrong)
- Flight computers = our shield: envelope (rule floor), air data voting (belief ± σ), control laws (normal / alternate / direct), auto-recovery (watchdog)
- Flight recorder = decision log + replay
- One line: "The LLM flies. The envelope protects."

Every number on that slide must come from `docs/BUILD_FACTS.md`.
