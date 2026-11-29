# What the Siemens simulator models, for the 3D view

Source: Siemens model (source read 28 Nov). Written in our own words. The simulator's code is not in this repo and
must not be. Numbers are the ones the 3D view (`viz3d/`) relies on; `viz3d/src/contract.js` (`SIM`, `BANDS`,
`trappedRule`) holds the same values in code.

## Layout
- 10 racks in one chain 1-2-…-10. No coordinates, aisles, floors, exits or vents. Racks 1 and 10 have one neighbour;
  nothing wraps.
- Links are directional: air moves N→N+1 with weight 0.11, N+1→N with 0.06, plus a symmetric diffusion (0.7)
  between neighbours. Nothing jumps a rack: N+2 is reached only through N+1.
- Each rack has two sensor positions, top and bottom, that differ in physics. Up-exchange 0.14, down 0.07: heat and
  smoke collect at the top. Fire heat and smoke enter at the top; fire CO₂ in and O₂ out at the bottom. Gas agent is
  discharged 1.3× at the bottom and 0.7× at the top, and sinks.
- The 20 "servers" in a rack have no physics.

**View:** one straight row, 1 at the left to 10 at the right, so N and N+1 are always adjacent. Spacing, walkway, exits at both ends, walls, CRAC
units, floor tiles and pipes are decoration.

## Fire
- Phases: none → ignition → smouldering → flaming → flashover. Any burning phase can become suppressed. Suppressed or
  burning can end burnt_out. Suppressed can re-ignite to smouldering. burnt_out never ignites again.
- Suppressed when the **lower** agent reading ≥ 8, or sprinkler effective ≥ 0.5, or O₂ < 12.
- Smouldering → flaming needs O₂ ≥ 16. Flashover needs O₂ ≥ 16 and T ≥ 400 °C.
- Intensity starts at 0.2 and grows 0.08/s to 1.0. An electrical fire on a cut rack is capped at 0.45. Fuel 100,
  burns 0.2·intensity per second.
- **No spread rule.** A neighbour ignites because heat flowed to it: the chance rises from 45 °C and is certain at
  160 °C. Spread is easier toward higher rack numbers.

## Actuators (per rack, nothing shared)
- hvac: in-rack cooling plus ×(1+hvac) on every link touching the rack.
- exhaust_fan: vents to an implicit outside (smoke, CO₂ and agent decay faster, O₂ goes back toward 21). Raises
  airflow; can turn a smouldering fire into flaming by restoring O₂.
- power_breaker effective 1 = power **cut**. Airflow goes to 0 and HVAC cooling stops, so a cut rack keeps its heat.
- gas_pump: tank of 100 per rack, never refilled. It empties in about 5–6 s at full flow. The cloud then fades only
  by leakage or exhaust.
- door_lock: locked (≥ 0.5) means nobody leaves, and smoke and gas leak out 75 % slower.
- sprinkler: wetness builds up and dries slowly, which blocks re-ignition. Hardware loss 1.0 if the rack is powered,
  0.2 if cut.
- Actuators ramp toward the command. Some plateau below 1 (effectiveness × health); random faults drop them to 0
  for a few ticks. The view draws **effective** and shows commanded vs effective on inspect.

## People
- Occupancy is 0..1 per rack. It is not a head count, and there are no positions. ≥ 0.6 counts as present
  (guardrail and trapped threshold). ≥ 0.05 takes a dose.
- Egress per tick: the target falls by 0.18·alarm + 0.30·evac_light (not while the door is locked). Occupancy then
  moves 25 % toward the target. Smoke and heat do not slow people down.
- Trapped = occupancy ≥ 0.6 AND (door locked OR both neighbours burning or smoke ≥ 25). End racks are trapped only
  by their door. Trapped doubles the dose.
- Dose is fatal at 20. Instant death with anyone present at T ≥ 110 °C or smoke ≥ 80. Dose counts from 60 °C.
- Room-wide lockdown, the only room-level effect: nobody enters any rack while any rack is burning, alarm or
  evac_light ≥ 0.5, smoke ≥ 25 or T ≥ 70.

## Thresholds
- Lethal: O₂ 14, agent 10.5, smoke 50, CO₂ 40000, temperature 60 (dose) / 110 (instant).
- Hardware loss from 80 °C: min(1, (T−80)/400) plus the sprinkler term. The running maximum is kept.

## Time
- One tick = 1/time_scale seconds. Egress, ramps and sensor lag count per tick; fire, heat and smoke count per
  second. The API does not expose the time scale; if a replayed run's `meta` line has `time_scale`, it is shown,
  otherwise the UI says "not recorded".

## What the live feed and real runs carry
| Field | Live (`viz3d/feed.py`) | Replay (`shield/runlog.py`) | View |
|---|---|---|---|
| top/bottom readings + quality + age (all 10 types) | `sensors/readings` | `readings` / `quality` (or `raw.sensors`) | real |
| commanded vs effective actuators (all 8) | `actuators` / `simulation/state.actuator_effective` | `actuators` (or `raw.actuators` / `raw.state`) | real |
| guardrails_enabled | `capabilities` | `meta.guardrails_enabled` | real |
| occupancy / belief (`empty`/`occupied`/`unknown`, stale, hazards, watchdog) | `shield.belief.build` over proximity history | tick `racks[].occupancy` | real (belief live / true replay) |
| fire phase, intensity | never sent live (flames drawn from temp/smoke, labelled "from sensors") | `fires` / `raw.state.fire_states` | derived live / real replay |
| dose, fatality, trapped, door locked | dose not shown live; trapped derived from belief + door + neighbour smoke | tick `racks[]` | derived live / real replay |
| hardware loss, wetness, agent tank | not shown live | `raw.harm` / `raw.state.physical_state` (else "not recorded") | real if recorded |
| decisions (allow/repaired/blocked, rules, reason, repair, twin, latency) | `runs/local/decisions.jsonl` | paired decision log | real |
| lockdown | derived from measured readings + alarm/evac | derived with the rule above | derived |
