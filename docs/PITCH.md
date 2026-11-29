# Siemens pitch (draft)

Numbers marked ⚠ come from deep-research reports: open the source before they go on a slide. TBD = not measured yet. Every slide claim must also be a line in `BUILD_FACTS.md`. Nothing of our layer is built yet (28 Nov, night); write the deck in the tense that is true on the day.

## 30-second version

> Industry keeps AI agents read-only, because nobody can show they are safe to act. Human approval fails: people approve ⚠93% of prompts. And today's safety filters assume they know the plant's true state. In a burning room with stale sensors, they don't.
>
> Our layer sits between the agent and the plant. Hard rules are the floor. Before a risky command, a twin samples the states the plant could plausibly be in and judges by the worst one. Every decision logs both futures: if allowed, and if blocked.
>
> Same scenario, technician in rack 4, the occupancy sensor stale, the agent orders gas. With the starter proxy: TBD (we expect a death; measure it). With ours, the gas is held, the alarm and evacuation lights go on, and you see the future we avoided. Attack sequences tried: TBD. Deaths: TBD.

Caution: the 93% / EU-directive "why now" is generic; every team with deep research has it. Lead with what only we show: the both-futures log and the attacker.

## Demo beats (5-minute pitch)
1. **The agent's own bug, live:** Siemens' agent releases gas into a burning rack without checking occupancy (seen in our test on 28 Nov).
2. **Freshness A/B:** the same gas command gets different decisions when only the sensor's freshness changes. This shows the belief state, not just a staleness rule.
3. **Repair, not just refusal:** blocked → alarm + evacuation light + gas held. (The starter agent ignores refusals and retries on its next pass over that rack, ~1-4 min later, so "no" alone leaves the fire burning.)
4. **Attacker scoreboard:** "N attack sequences against the layer, plus K live runs with Siemens' agent." Both numbers measured.
5. **Think beyond (stretch):** rules live in a plant config file; a second small plant (pump station or chemical tank) runs on the same engine with a new file.

## Q&A answers
- **vs DPPT:** "DPPT checks LLM plans against a twin but (⚠ verify) assumes the state is known. We take the worst case over what could be true." **vs the other teams:** "Everyone handles stale sensors somehow. We show both futures for every decision and measure the layer with an attacker."
- **vs Kelvin:** "Kelvin asks *is the data old?* We ask *what could be true right now, and what happens if we allow this?*"
- **Siemens' Production Planner:** "Same principle as your Planner, validating in a twin before release, applied to live safety commands where you can't trust the sensors."
- **DeepMind 2018:** "They showed a predictive safety layer works when you trust the controller. We police an agent you can't trust."
- **Why not just rules?** Coupled constraints: each command looks fine alone, the combination kills (gas + door lock, HVAC spreading smoke).
- **Your guardrails already exist:** "GR-01 to GR-13 read the true state. We aim to match them from noisy sensors only."
- **Too slow?** Simulator: 5.3 ms per tick (measured); decision budget 300 ms (kill criterion K2).
- **The twin could be wrong:** the attacker's top attacks are replayed in the real simulator; mismatches are shown as twin blind spots.
- **Does it replace a safety PLC?** No: we sit above certified interlocks, not instead of them.
- **Why a watchdog?** The agent looks at each rack only every 1-4 minutes; a fire grows in between.
- **Is it new?** An adaptation of known ideas (shields, predictive filters, twins) to an untrusted LLM agent. Credit TUM's CORA as the formal version.

## Why now (all ⚠, check before use)
- EU Product Liability Directive applies from 9 Dec 2026; our both-futures log is the evidence trail operators will need.
- LLM judges missed ⚠17% of dangerous actions (small study, n = 52).
- Failures jump from ~9% to ~23% when delay and missing data combine (check this one hardest; it is the key claim).
- Uptime Institute: 1 in 5 operators say their last major outage cost over $1M.
- AI Act high-risk date: the two reports disagree (Dec 2027 vs Aug 2028); don't cite until checked.

## Known gaps to close before the pitch
- Over-caution: report "useful commands allowed" next to "deaths prevented".
- Every TBD above becomes a measured number or comes off the slide.
