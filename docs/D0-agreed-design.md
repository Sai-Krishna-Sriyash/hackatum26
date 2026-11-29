# Agreed design proposal: D0 "the layer constrains, the agent acts"
Converged between Tanmay's session and the second Claude session, 28 Nov ~23:40, after a the-fool pass and three rounds.
Everything UNSIGNED until Tanmay decides. Paste into: /opsx:update add-predictive-safety-shield

2.9 Agent authority, D0: "the layer constrains, the agent acts" (UNSIGNED)
- 2.9.1 D0 principle: "The layer may warn people on its own. Everything that touches the plant is the agent's." Exception to (i): W-01/W-02 may switch alarm and evac_light ON without an agent command (unplug test: noop/shield avoidable deaths 8 -> 0, asset still 0). Otherwise the layer acts only (i) after an agent command, (ii) with prerequisites or warnings, never the agent's risky command, (iii) says so in the reply. Purpose: "controlling, not replacement" (mentor 21:13). Check: every layer-sent action in the logs cites an agent command ID or is a W-01/W-02 warning.
- 2.9.2 Reply rule: name the missing state and what the layer did; never name a command to send. Purpose: agent stays in the lead. Check: unit test finds no "resend" or actuator=value instruction in any reason. Templates:
  - "HELD gas_pump rack 4: occupancy unknown (presence stale 9 s). Gas needs the rack confirmed empty. Layer switched alarm and evac_light on."
  - "HELD power_breaker=0 rack 4: fire signs (smoke 6.2, 3 s old). Power stays cut while fire signs persist."
  - "HELD sprinkler=0 rack 4: fire signs present (temp 71 C). Water stays on while fire signs persist."
- 2.9.3 N rule: layer acts at once (N=1) when the rack has hazard signs and is possibly occupied; otherwise waits for one agent retry (N=2). Tier sets scrutiny depth only. Purpose: waiting 24 ticks can kill. Check: unit tests for both branches; batch deaths no higher than K3.
- 2.9.4 Own-action whitelist: the layer may send by itself only alarm=1, evac_light=1 and a hold. Single exception: R-SPR-01 power_breaker=1 to complete an agent's sprinkler request, logged "tier-2-on-agent-intent". Purpose: bound authority. Check: test fails on any other layer-sent actuator.
- 2.9.5 New rule R-SPR-02: hold sprinkler=0 while fire signs persist. Purpose: the agent's FIRE table switches water off again. Check: test first; batch deaths no higher.
- 2.9.6 Warm-up at proxy start. Purpose: cold first call 419 ms vs 300 ms budget fails closed. Check: first-call latency < 300 ms in the batch.
- 2.9.7 Relabel "oracle" as "alarm at ignition (best possible alarm)" in docs and deck. Check: grep.
- 2.9.8 Over-blocking audit (offline, true state allowed here only): join each block to the run's tick log; label NEEDED (rule condition true), CAUTIOUS (false, but deciding sensor stale/missing/unknown), OVER-BLOCK (false with good fresh sensors); record ticks until the same command was allowed and whether the rack burned meanwhile. Output counts per rule and label, top 3 over-blocking rules. Purpose: blocks must not erase the agent's value. Check: report covers all 323 blocks; each OVER-BLOCK rule fixed or argued.
- 2.9.9 Two values side by side (unplug test, 1500 ticks): agent value (agent − noop) +13.1 without layer, +15.1 with; layer value (shield − none) +15.9 with scripted agent, +13.9 with noop. Check: table in BUILD_FACTS with sources (bench/results/unplug/*-t1500).
- 2.9.10 Demo run with an early gap: pick the scenario+seed where arms differ most before 300 ticks (judged run is stopped by hand). Check: a named run with a visible gap before tick 300.
- OPEN pending the unplug numbers: D3 twin v2 build or drop (if built: ranks and vetoes only, prediction goes into the reason); D4 watchdog variant: A (alarm + light) is the default, now measured; B or C only if they keep the agent in charge of the plant.

Pitch sentence (proposed): "The agent keeps the plant (hardware 0 -> 75). Our layer keeps the people (11 -> 0 avoidable deaths)."
