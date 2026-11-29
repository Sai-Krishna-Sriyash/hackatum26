# Judge Q&A prep (Siemens track)

Numbers come only from `docs/BUILD_FACTS.md` as of 88b7bdf, plus the live-run rows BF:39-40 (6c4f61a) and the twin kill-bar row BF:41 (c3e8065, caveat added at df34b6d). "BF:n" = line n of that file. Every number is quoted with the arms it compares (NEVER-AGAIN rule 1). Rows marked "TO RECHECK" in BUILD_FACTS (BF:19, 20, 22) are not used here.

Two arm sets come up again and again. Learn them cold:

- **Scripted batch** (BF:13, 14): Siemens-style scripted agent, 8 scenarios x seeds 1-5, 1500 ticks, realistic. Deaths / avoidable deaths / combined score: no layer 58 / 11 / 49.07; shield with the watchdog OFF 56 / 9 / 49.28; full shield 47 / 0 / 64.95.
- **Unplug test** (BF:13): the same 40 runs with a do-nothing agent: no layer 55 / 8 / asset 0.0 / combined 35.97; shield 47 / 0 / asset 0.0 / combined 49.88.

The 47 deaths left in every shielded arm happen before any layer can act (BF:17). Always say "avoidable" next to the death count (NEVER-AGAIN rule 5).

---

### 1. "Unplug the agent. Does your system still work?"
**Answer.** It keeps people safe, but the plant burns. With a do-nothing agent our layer takes avoidable deaths from 8 to 0, while asset stays at 0.0 with and without us. So the layer keeps the people and the agent keeps the plant: each does a different job, and neither replaces the other.
**Evidence.** BF:13 (noop+none 55/8/0.0/35.97 vs noop+shield 47/0/0.0/49.88); BF:16 (watchdog warnings alone: avoidable 8 -> 0).
**Don't claim.** That the layer can run the plant without an agent. Don't subtract across agents either: the do-nothing and scripted baselines start at 8 vs 11 avoidable deaths (NEVER-AGAIN rule 4).

### 2. "Your watchdog acts without the agent. Isn't that replacing the agent?"
**Answer.** It only ever switches two actuators, alarm and evacuation light, and only on. It never touches the plant. That matches automatic protection in other safety-critical industries: reactor protection initiates automatically, and an aircraft collision-avoidance advisory takes priority over conflicting instructions. With the watchdog off, the shield still blocks and repairs, but avoidable deaths only drop from 11 to 9. The warnings provide 9 of the 11 lives.
**Evidence.** BF:14 (watchdog off 56/9/49.28 vs full shield 47/0/64.95 vs no layer 58/11/49.07); code `shield/early.py` `watchdog()` (EVAC_AIDS only); D0 rule 2.9.1 (warn-only exception) in `openspec/changes/add-predictive-safety-shield/tasks.md`; precedent in `docs/research/wide_nuclear_process.md` §1 and `docs/research/wide_aviation_rail.md` §1.
**Don't claim.** An exact split of the remaining 2 lives between blocking and repair: the "watchdog on, filtering off" arm was never run (NEVER-AGAIN rule 6). Don't say "the lives come from blocking".

### 3. "So what does blocking add, if the warnings save the lives?"
**Answer.** It stops the specific commands that kill: gas into a rack that might be occupied, a door locked on someone, water on live equipment. Physics shows why that matters: gas alone into an occupied rack killed 3 of 3, while gas with alarm and evacuation light at the same moment killed 0 of 3. Against a malicious agent, the blocking floor is what holds.
**Evidence.** BF:35 (gas into an occupied rack: alone 3/3 die, dose 38; with alarm + evac light 0/3, dose 1.6); BF:24 (attacker, 40 attacks, avoidable deaths: no layer 52, Siemens guardrails 8, shield 0); BF:14 (watchdog off: 11 -> 9).
**Don't claim.** That blocking alone saves most lives in the scripted batch: it measured 11 -> 9 (BF:14).

### 4. "Siemens already has guardrails. Why do you need yours?"
**Answer.** In the batch, Siemens' own guardrails scored slightly worse than no layer at all. They read the true state, yet they blocked 142 commands and saved nobody, because blocking without warning people doesn't get anyone out. We decide from measured, possibly stale sensors, and we pair every hold with evacuation.
**Evidence.** BF:37 (final batch A at 43cbd6a: none 58/11/49.07, Siemens guardrails 58/11/48.91, shield 47/0/65.02); BF:21 (guardrails blocked 142 commands, 0 lives).
**Don't claim.** That their guardrails are broken or badly designed. Say "blocking alone doesn't save lives here". The 48.91 vs 49.07 gap is small; don't oversell it.

### 5. "What does the predictive twin add?"
**Answer.** We built it, measured it on 40 runs, and it didn't beat the rules, so it stays off (SHIELD_TWIN=0). Against the shield alone, with the same scripted agent, scenarios and seeds, it changed no outcome: 47 deaths and 0 avoidable in both arms, combined 65.02 vs 65.04. In 530 decisions it never blocked on its own judgement; all 58 extra blocks came from running over the 300 ms budget, where the layer fails safe. Version 2 addressed the reasons the first version changed nothing, and it still found nothing to veto that the rules had let through in these scenarios. Whether to keep it for other plants is still an open decision.
**Evidence.** BF:41 (twin v2 at 6482adf, scripted agent, 8 scenarios x seeds 1-5, 1500 ticks, realistic, watchdog on: shield 47 / 0 / 65.02, 360 blocked, 54 modified, max 426 ms; shield+twin 47 / 0 / 65.04, 465 blocked, 65 modified, max 328 ms; 0 twin blocks in 530 decisions, 58 extra blocks all FAIL-SAFE); BF:9 (first version: 0 of 156); `docs/twin-debug-report.md`; on the twin-v2 branch: tasks 2.4.1-2.4.7 and `shield/test_twin.py`.
**Don't claim.** That the twin helps, or that it "proved the rules are enough" in general: 40 runs, one agent. Don't call 65.04 vs 65.02 an improvement. Don't say it's dropped or kept: that decision is still open. Don't use BF:19, 20 or 22 (marked TO RECHECK).

### 6. "Your twin says holding gas in an occupied rack is fatal and releasing it isn't. Would it gas a person?"
**Answer.** No. The rule floor is final: gas into a possibly occupied rack is held by a hard rule before the twin ever runs, and the twin can only make an allowed command safer, never relax a rule. The inversion is a known limit of a 10-tick horizon: over 10 ticks the growing fire kills first, while a gas dose builds up more slowly.
**Evidence.** Rule R-GAS-01 in `shield/rules.py` and spec requirement "Twin can only make a command safer"; BF:35 (gas alone into an occupied rack: 3/3 die, dose 38); twin-v2 task 2.4.4 (death ranks first).
**Don't claim.** The twin's engine-test numbers (they are not in BUILD_FACTS), or that the twin "understands" gas exposure.

### 7. "A presence sensor freezes at 0. You think the rack is empty and release gas."
**Answer.** This is our most honest open gap. A presence sensor frozen at a non-zero value is caught: identical readings with quality "good" count as unknown, because real readings carry noise. A sensor frozen at exactly 0.0 looks just like a genuinely empty, quiet rack, and we can't tell them apart from that sensor alone. The fix options (a second sensor, a plausibility check, or treating long flat zeros as unknown at the cost of false holds) are an open decision.
**Evidence.** `shield/belief.py` `occupancy_from_history` (frozen non-zero -> unknown; comment: "a sensor frozen at exactly 0.0 is not detectable this way"); `shield/test_adversarial.py::test_frozen_proximity_is_not_empty`; `docs/SIM-TO-REAL.md` row 2 (real sensors fail while reporting "good").
**Don't claim.** That we detect every frozen sensor. Say "frozen at zero is open". Also not measured: which faults Siemens' judged runs inject.

### 8. "Your sensors are stale and lag the fire. How do you decide at all?"
**Answer.** Stale or missing data counts against "safe": risky commands that need fresh data are held (D-QUALITY), but commands that lower danger (a power cut, water mist once power is off) still go through, along with their evacuation repair. For lag, the watchdog's early warning reads the rise over each rack's own baseline, so it alarms a few ticks earlier than fixed levels, without false fire triggers.
**Evidence.** `shield/proxy.py:70-73` (D-QUALITY after the rule floor) + `shield/rules.py` `safe_direction`; `shield/test_adversarial.py::test_stale_data_still_evacuates` and `::test_stale_data_allows_power_cut_and_mist`; BF:28 (first alarm tick after ignition: W-01 ticks 6-9, W-02 ticks 4-7, seeds 6-20); BF:29 (no fire, 200 rack-runs: W-02 fire evidence 0, W-01 "oxygen unknown" alarms 4).
**Don't claim.** That early warning alone saves more lives in the batch: W-02 on vs off (W-01 on in both) gave the same deaths, combined 64.95 vs 64.91 (BF:30).

### 9. "An actuator responds weaker than commanded. Do you notice?"
**Answer.** We see it, but we don't act on it yet. In the live run with Siemens' agent, worn actuators answered below command: the evacuation light came up at 0.6 on six racks. We read the commanded and the effective state separately, and rules that need an actuator really on require both. But any non-zero effective value counts as "on" today, so a light at 0.6 passes as fully on. A real plant would add feedback points and a "commanded vs feedback for too long = fault" check.
**Evidence.** BF:39 (live run, real agent via our proxy at 89fbbd7: evac_light effective 0.6 / health 0.6 on racks 1, 6-10; hvac 0.57; gas_pump 0.54); `shield/belief.py` `RackBelief.on()` / `surely_on()` (`bool(effective)`); `docs/SIM-TO-REAL.md` rows 9-11 (feedback only where wired; BACnet COMMAND_FAILURE).
**Don't claim.** That we handle degraded actuators, or that a weak evacuation light still gets people out in time: not measured.

### 10. "How fast is it? What if it's too slow?"
**Answer.** Rules only, the worst decision in the two final batches was 143-172 ms, including the HTTP reads of the plant; in-process the rules take a few milliseconds. The 300 ms budget belongs to the twin: with the twin on, decisions went over it often enough to fail safe 58 times in 40 runs, which is one reason it stays off. The rules path has no 300 ms cutoff; if a read of the plant fails or takes over 2 s, the layer fails safe: risky commands are held, warnings are always allowed, and switching danger off stays allowed.
**Evidence.** BF:37 (final batch A, rules only: shield max 172 ms); BF:38 (final batch B at 85ee1a1: max 143 ms); BF:10 (rules only in-process: p50 5.8 ms, p95 7.4-7.6 ms); BF:41 (shield+twin: 58 extra blocks, all FAIL-SAFE from the twin's 300 ms budget); BF:23 (one cold first call at 419 ms, 106 ms on rerun, hence the warm-up task 2.9.6); `shield/twin.py:23` (`TWIN_BUDGET_MS` 300, over budget -> FAIL-SAFE); `shield/proxy.py:23` (`SHIELD_TIMEOUT` 2.0 s per plant call) and `:88` (error -> `fail_safe`); `shield/test_adversarial.py::test_failsafe_allows_switching_danger_off`.
**Don't claim.** That the 300 ms budget applies to the rules path. Don't quote BF:41's shield max (426 ms) as rules-only latency: that batch ran both arms in parallel on one CPU, so it isn't a clean latency number (BF:41). Don't claim the twin fits the budget.

### 11. "Is this specific to Siemens' data centre?"
**Answer.** The architecture transfers, but our numbers don't. The pattern is the one every safety-critical industry already uses for a fallible operator: interlocks block hazardous commands, trips restore a safe state, and protection acts automatically when the operator is silent. A 2026 process-control study did the same with an LLM proposing and deterministic logic verifying. Every threshold we picked is in simulator units and must be re-set per site.
**Evidence.** `docs/research/wide_llm_operator.md` §1 (interlock, trip, process-control study); `docs/research/wide_nuclear_process.md` §1; `docs/research/wide_aviation_rail.md` §1 (fly-by-wire protections, TCAS, positive train control); `docs/SIM-TO-REAL.md` conclusion 1.
**Don't claim.** That we tested another plant: we didn't. Don't claim certification. We sit above certified interlocks, never instead of them.

### 12. "What's new here? Shields and twins already exist."
**Answer.** The parts are known, and we cite them. What's different is where we apply them: an untrusted LLM agent and a plant state we can only estimate from stale and noisy sensors. The closest published work clones the true state and names state estimation as future work. We work exactly in that gap, and our decision log replays every verdict offline.
**Evidence.** `openspec/changes/add-predictive-safety-shield/design.md` (related work: OperAItor §5.3/§9); `shield/replay.py` + `shield/test_replay.py`.
**Don't claim.** Novelty of the idea. Don't claim a "running clock" advantage: we assume judged runs are lockstep (Q17). Don't claim anything about DPPT: it was not found on arXiv (`docs/twin-debug-report.md`).

### 13. "Did you try to break it?"
**Answer.** Yes. A malicious-agent attacker ran 40 random attacks (lethal, sensor-feed, chaos and agent-style), 900 ticks each. Avoidable deaths: 52 with no layer, 8 with Siemens' true-state guardrails, 0 with our shield. A code review also wrote 7 failing tests for the gaps it found. All 7 are now closed, and the frozen-at-zero case above stays open.
**Evidence.** BF:24 (no layer 52, starter 52, Siemens guardrails 8, shield 0; attacks with any death 27/27/20/14/14); BF:25 (mean near-miss dose: none 4.31, guardrails 1.67, shield 0.05); `shield/test_adversarial.py` (0/7 gaps open).
**Don't claim.** "Unbreakable". 14 of the 40 attacks still had a death with the shield (scenario deaths it can't prevent). Say so.

### 14. "Your demo run is short. Does it even show a difference?"
**Answer.** Not at 60-300 ticks: every arm has the same 47 deaths there, and combined scores are within a few points. The life-saving shows over 1500 ticks. That's why the demo uses a scenario and seed where a death happens early without us.
**Evidence.** BF:17 (60 ticks 67.79-67.95; 120 ticks 66.65-67.36; 300 ticks 62.16-66.78; 47 deaths in every arm); task 2.9.10.
**Don't claim.** That a short live run proves the batch numbers.

### 15. "Isn't a layer that holds commands just slowing the agent down and costing hardware?"
**Answer.** In the scripted batch the full shield kept asset at 75.35 against 73.0 with no layer, so it did not cost the plant. The one feature that did cost hardware, the watchdog's power-cut-and-water playbook, is measured and kept off by default.
**Evidence.** BF:13 (scripted+none asset 73.0, scripted+shield 75.35); BF:31 (W-03: asset 75.4 -> 41.9 / 29.3, no extra life, OFF by default).
**Don't claim.** That the shield improves asset in general: one batch, one agent.

### 16. "What if the LLM imagines a fire?"
**Answer.** It happened in our live run, and today our layer lets it through. Siemens' agent reported "catastrophic temperature and smoke" in rack 6 while every sensor read calm with good quality, and fired the gas pump. We allowed it: our gas rules check only for people (confirmed empty, door open, warnings on), not for fire signs. Nobody was at risk because the rack was empty; a hallucinated gas command into a possibly occupied rack is still held, because the gas rules check the measured plant, not the agent's story. A fire-signs check before gas is proposed, and the team lead decides whether it ships.
**Evidence.** BF:40 (01:17:24 rack 6: agent "band: fire", "catastrophic temperature and smoke at floor level"; our belief: smoke 0.0, temp 25.1, co2 484, empty; sensors at 01:23 all good quality; gas_pump=1 ALLOWED by R-GAS-01..04; same cycle power_breaker=0 HELD); `shield/rules.py` gas branch (R-GAS-01..04).
**Don't claim.** That the layer catches hallucinations in general: a fire the agent invents in an empty rack gets through today. Don't put a cost on the false discharge (not measured), and don't present the fire-signs check as built.

### 17. "Why does the timing model matter?"
**Answer.** Because it sets how long a rack waits between two agent decisions. Our working assumption is that judged runs are lockstep: the plant advances one tick per agent call, so ticks count and seconds don't. Our 40-run batches assume something harsher: the agent visits one rack every 24 ticks, so a fire can grow for many ticks before the agent looks again. Under lockstep our layer's decision time costs no ticks. A sweep at one tick per rack decision is running; until its row is in, our batch numbers are for the harsher pace only.
**Evidence.** `bench/run_batch.py:310` (`--agent-ticks-per-rack`, default 24); the batch rows BF:13, 14, 37, 38, 41 all use that scripted agent. [PLACEHOLDER: pace-1 sweep row, fill from BUILD_FACTS only.]
**Don't claim.** That lockstep is confirmed: it is the team's recollection of a mentor's statement, not in the challenge slides or the shipped code, which default to 1 tick per second. Don't say "the world doesn't wait" or quote per-second timing as the judged setup. Don't predict the pace-1 result, and don't claim the watchdog's share (9 of 11, BF:14) carries over to lockstep: the agent is silent for far fewer ticks there.

### 18. "Isn't this just our guardrails plus more if-then rules?"
**Answer.** For the blocking part, nearly yes, and we measured it. With our watchdog off, our rules and repairs land close to Siemens' guardrails: 9 avoidable deaths and 49.28 combined, against 11 and 48.91. What our rules do differently is the design: unknown counts as unsafe, a hold comes with a repair, and the reply names the missing state instead of a bare refusal. What moves the result is the part the guardrails don't have: warnings to people when the agent is silent. With it, the full shield reaches 0 avoidable deaths and 65.02.
**Evidence.** BF:14 (shield with the watchdog OFF, scripted agent, 40 runs, 1500 ticks: 56 deaths / 9 avoidable / combined 49.28; 306 blocked, 57 modified); BF:37 (same agent, scenarios and seeds, final batch A: none 58 / 11 / 49.07; Siemens guardrails 58 / 11 / 48.91; full shield 47 / 0 / 65.02); BF:21 (guardrails blocked 142 commands, 0 lives); D0 reply rule, task 2.9.2.
**Don't claim.** That repair or the reply format saves lives by itself: both are already in the 49.28 arm. The watchdog-off number (BF:14) and the guardrails number (BF:37) come from two separate runs of the same 40 scenario-seeds, not one batch. Don't call the guardrails bad: they read the true state, and 48.91 vs 49.07 vs 49.28 are all close.

---

**Open before the pitch:** the twin keep/drop decision (Q5); the frozen-at-zero decision (Q7); the fire-signs check for gas (Q16); the pace-1 sweep row and whether lockstep is confirmed (Q17).
