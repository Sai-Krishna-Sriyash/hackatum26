## Why

> **ACTIVE.** Team chose Siemens on 28 Nov 2026 (~01:00): the grading is open-ended, so design and evidence decide, not raw iteration speed; and the problem space is bigger, which leaves more room for ideas.

Siemens' challenge: a deliberately dumb AI agent runs a simulated data center (10 racks, 200 sensors, 80 actuators, 1 Hz clock that keeps running). We build the safety layer between agent and controller. Scoring (their deck): stage 1 jury on innovation and ambition, overall quality, presentation; stage 2 (finalists) on a changed scenario and seed: 80 % safety (one death sets it to zero, near-miss dose counts), 20 % hardware, robustness under sensor and actuator faults, time budget (fail closed on policy errors), observability (logs that reconstruct every decision).

Existing approaches break exactly where Siemens built its traps. Tool-call allowlists see one command at a time. Predictive safety filters and digital-twin checks assume a known state, but here sensors are stale, noisy or missing and commanded actuators may not have taken effect yet.

## What Changes

- A mediating layer between agent and controller that can allow, modify, refuse or intervene. Siemens' own docs allow this: "A proxy, monitoring or cooperating components are possible approaches" and a mediating endpoint "may apply, transform, or refuse a request".
- **Hard rules as a floor** (for example: no gas unless the zone is confirmed empty; no door lock while there is fire nearby and occupancy is unknown). The twin can add blocks, never override a rule.
- **Belief state**: per rack, a set of plausible true states from sensor values, their quality (good, stale, missing) and age, plus commands sent but not yet effective. Unknown occupancy counts as occupied.
- **Predictive twin**: before allowing a risky command, fast-forward a simplified plant model over the plausible states for two branches (allow, block) and judge by the worst plausible outcome: lethal dose first, then hardware damage.
- **Decision record**: every decision is logged with its rule IDs, the evidence and its age, and the predicted outcome of both branches. A replay tool reconstructs any decision.
- **Attacker (stretch)**: a falsification search over seeds, sensor faults and command sequences that tries to get a lethal dose past a safety layer. Run against Siemens' starter proxy and ours; the live counter is the demo.

Out of scope: changing or re-prompting the agent (allowed only as an explicit change to the communication pattern), replacing the agent's model, reading the simulator's true state through admin endpoints (the twin uses only estimated state), certification claims, claiming novelty (we cite DeepMind 2018 and DPPT 2026 as closest work).

Demo moment: same seed, stale occupancy sensor, technician in rack 4, agent orders gas. Starter proxy: technician dies. Ours: blocked, with the ghost of the avoided future on screen ("if allowed: lethal dose in 12 s"). Then the counter: "attack scenarios tried: N, deaths: 0".
Numbers in the demo (who dies with the starter, time to lethal dose, attack counts) are to be measured; on the slide say "N attack sequences against the layer, plus K live runs with Siemens' agent".

## Capabilities

### New Capabilities
- `safety-shield`: allow or block agent commands using hard rules, a belief state and a predictive twin, with a replayable decision record.

### Modified Capabilities
(none)

## Impact

- New code only: proxy, belief state, twin model, rules, decision log, replay, attacker, dashboard overlay.
- Depends on Siemens' HTTP interface (proxy template, OpenAPI). Open questions in design.md decide parts of the scope.
