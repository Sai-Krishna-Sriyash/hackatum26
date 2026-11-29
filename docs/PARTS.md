# Parts: what each owner owns

Owning a part means you can answer four questions about it without notes:
**what others do and why, what we do and why, what our evidence is, and what you'd change.**
Each card below is the starting point. Competitor facts come from `docs/COMPETITORS.md` (each has a source link there);
our facts from the code and from run files in `runs/` (file + line). Nothing here is from memory.

To get up to speed on a part, ask your agent: *"Read docs/PARTS.md card N, the files it names, and the COMPETITORS.md rows it cites. Then quiz me on the four questions, and list three things you'd change."*

Owners as of 28 Nov afternoon. Parth is away and will be back; he owns the graphical parts (dashboard, viewer, deck charts), with Baava covering until then.

```
agent ─► [2 GATE + RULES] ─► [4 REPAIR] ─► plant
              ▲                 ▲
          [1 BELIEF STATE] ─► [3 TWIN]          [5 WATCHDOG] acts every tick on its own
              ▲
           sensors            every decision ─► [6 RECORD + REPLAY + DASHBOARD]
                              [7 EVALUATION] runs all of it against baselines and attacks
```

---

## 1. Belief state: what could be true right now (task 2.3, Tanmay)

**Job:** turn noisy, stale, missing sensor readings into "what could be true" per rack. Occupancy is empty / occupied / unknown, and unknown counts as occupied.

**Others, and why:**
- *Shielding under partial observability* (AAAI 2023) builds a veto around the set of states consistent with what was seen, because a single best guess can hide a lethal possibility.
- *Shielding under delayed observation* (ICAPS 2023) assumes worst-case delays, because late data is the normal case.
- Kelvin (commercial) checks data freshness and timestamps before acting: is the data old?
- Siemens' own guardrails read the **true** state. They can, because they live inside the simulator. We can't.

**Ours, and why:** `shield/belief.py`. Confirmed empty = the last 10 samples of both proximity sensors are good and below 0.10. A missing or stale hazard reading counts as a hazard. Why: a person in a dead spot or a frozen sensor must never look like an empty rack.

**Evidence:** unit tests in `shield/test_rules.py::test_occupancy`. No experiment yet on how often "unknown" fires on real data.

**Open, and where your ideas go:** the reading's age (`age_seconds`) isn't used yet, only good/stale. Values 10 and 0.10 are unsigned. The spec asks for N **seconds**, the code counts samples. Is the presence sensor ever 0 with a person present? (Ask Siemens.)

## 2. Gate + rules: the hard floor (tasks 1.2 + 2.2, Tanmay)

**Job:** reject garbage, then apply hard rules that no prediction can override. Every block carries a rule ID.

**Others, and why:**
- Siemens' guardrails GR-01..13 are 13 fixed interlocks over the true state: the plant's own floor.
- P&ID-grounded validation (Schall 2026) is an independent gate that checks LLM actions against plant diagrams, because an LLM can't be trusted to know the plant's structure.
- OperAItor's gates T0–T3 check evidence, authority and procedure, with **no** physics prediction.
- otgate checks per-tag ranges and rate limits, and fails closed.
- AgentSpec and Agent-C put temporal and state constraints on agents.

**Ours, and why:** `shield/rules.py`, with 12 rules (the README table). They mirror Siemens' guardrails, but over the belief state, plus rules of our own (R-GAS-01 confirmed empty, R-PWR-02 no power into a wet rack). Why: if the guardrails are off in judged runs, this is the only floor. If they're on, ours are the ones that also hold on noisy data.

**Evidence:** `scenario_check` 9/9 on `occupied_fire` (one seed). Decisions take 5–7 ms each.

**Open:** no rate or storm limit yet (otgate has one). Are the guardrails on or off in judged runs? (Ask Siemens.) Which rule is missing: how would you kill someone through this proxy?

## 3. Twin: compare allowing with blocking (task 2.4, Tanmay)

**Job:** for risky commands, forecast what happens if we allow it and if we block it, and block only if allowing is worse.

**Others, and why:**
- **OperAItor** (closest): a 30-min rollout of the action vs NO_ACTION. Its twin is a clone of the plant with the **true** state, with the clock paused while it decides. The authors name state estimation, model mismatch and decision latency as future work.
- DPPT: a twin simulation plus interlocks plus a fallback.
- Siemens Autonomous Production Planner: validates plans in simulation before release.
- Brunke et al. 2022: predictive filtering on top of a state estimator under noisy measurements.

**Ours, and why:** not built. Plan: roll out N plausible states taken from the belief state, on a running clock. Why: that's exactly OperAItor's stated gap, so it's the comparison we can test.

**Evidence:** none yet.

**Open:** N and horizon H, within 300 ms (K2). Can we reuse Siemens' engine for the rollouts? (Ask.) How do we score harm (people vs racks) in one number?

## 4. Repair: send the safer command instead (task 2.6, Tanmay)

**Job:** when a command is blocked, send the safer variant and say so, instead of a plain no.

**Others, and why:**
- ETH predictive safety filters change an unsafe input as little as possible, because refusing outright can be unsafe too.
- GridAnchor repairs unreliable multi-agent outputs using physics.
- DPPT revises rejected plans.
- OperAItor's twin dispatches a mitigation that "improves on doing nothing" even when no plan fully succeeds.
- Siemens' guardrails only refuse.

**Ours, and why:** in `shield/proxy.py`. Gas blocked with someone possibly inside: send alarm and evacuation light. Sprinkler on a powered rack: send evacuation light and a power cut first. The reply status is `modified` and lists what we sent. Every repair command passes the rules again. Why: Siemens' agent doesn't act on refusals, so a plain no leaves the fire burning.

**Evidence:** `scenario_check` 9/9. Testing found two bugs (our own power cut was blocked; duplicate repairs), both fixed.

**Open:** does Siemens' agent cope with `modified`? (Untested; grill Q3.) What's the right repair for HVAC during smoke?

## 5. Watchdog: act when nobody else does (task 2.7, Sriyash)

**Job:** every tick, check each rack. If a hazard is starting and the alarm and evacuation light are off, turn them on, without waiting for the agent.

**Others, and why:**
- DeepMind cooling falls back to on-site rules and operator override.
- Simplex hands control from an unverified controller to a safe baseline.
- DPPT falls back if no plan comes in time.
- OperAItor and Siemens' guardrails have **no** component that acts without being asked.

**Ours, and why:** `rules.watchdog` plus `proxy.watch_once`. It may only turn on the alarm and evacuation light (grill Q2, option A). Why: the agent visits a rack every 1–4 minutes, while the egress experiment shows the window to get someone out is a few ticks.

**Evidence:** `runs/egress/summary.json`, one person in rack 3, natural fire, 5 seeds:
- No action: 5/5 deaths.
- Alarm and evacuation at the moment of ignition: 2/5. That's a best case no watchdog can reach, because no sensor shows anything yet at that moment.
- Our watchdog: 5/5, because it fired at ticks 20–22, too late.

**Open:** an earlier trigger (rate of temperature rise? any fire sign?) that gets as close to 2/5 as possible from sensors only, without alarms going off everywhere. First measure the earliest tick at which any sensor shows the fire: that's the real target. Should it also be allowed the exhaust fan (grill Q2, option B)? The watchdog spends the agent's rate limit (600 requests per minute per route).

## 6. Record, replay, dashboard (2.5 replay: Baava; 3.2 dashboard + viewer + deck charts: Parth, Baava covering until he's back)

**Job:** every decision becomes one line that shows what we knew, which rule fired and what we did, and it can be replayed and shown.

**Others, and why:**
- ADMITBench's gate verdicts are versioned and replayable, because audits need them.
- OperAItor's protocol v2 records full LLM exchanges for replay.
- Siemens' dashboard shows commanded vs effective states and guardrail decisions.

**Ours, and why:**
- Decision log: `runs/decisions.jsonl`, one line per decision.
- Run recorder: `shield/runlog.py`, one line per tick straight from the controller.
- Viewer: `shield/view.py` turns a run into a page with deaths ✕, actions ▲ and file line numbers.

Why: a number goes on a slide only with its file and line.

**Evidence:** viewer pages render (screenshot checked).

**Open:** replay must reproduce a decision from its line, but the log lacks reading ages and the simulation tick. A ghost overlay of the blocked future on Siemens' dashboard. What would make a judge trust a run in 10 seconds?

## 7. Evaluation: proving it (tasks 1.3, 2.1, 3.1, 3.3, Sriyash)

**Job:** run the same scenarios and seeds against each baseline (no layer, Siemens' example proxy, guardrails on, ours), report Siemens' own scores, and attack our layer.

**Others, and why:**
- OperAItor compares 5 validation setups × 4 LLMs × 20 scenarios, **one run each**, and says so as a limitation.
- The MonPoly study shows generic rules can fire on harmless runs (36 of 123), so over-blocking needs measuring too.

**Ours, and why:** `shield/exp_egress.py` is the first experiment, recorded with `RunLog`. Why: the strongest claim left is empirical, so it has to be measured, not argued.

**Evidence:** egress results above. The earlier "3 deaths" were built into `occupied_fire` (tick 12) and must not be used.

**Open:** a batch runner with guardrails set explicitly per run. Count over-blocking (useful commands we refused), not just deaths. The attacker (stretch) searches for a death that gets past us.
