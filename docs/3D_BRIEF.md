# 3D replay view: brief for a fresh session (branch `parth/ui-3d`)

Start a new Claude session in the repo root on `parth/ui-3d` and say: "Read docs/3D_BRIEF.md and AGENTS.md, then build it."

## Goal

One beautiful, simple 3D replay of a real run: 10 racks, fire and smoke, people, and a glowing shield where our layer blocked or repaired a command. It's the ghost overlay from task 3.2 in 3D, for the pitch.

- **Time box: 4 h, replay only.** No live control in 3D. Feature freeze is Sunday 06:00. The 2D dashboard (`dashboard/`) is the fallback, so don't break it.
- Process: AGENTS.md wants an OpenSpec task first. Add one with `/opsx:update` on `openspec/changes/add-decision-dashboard/`, e.g. "6.x 3D replay view".

## Corrections to the original idea prompt (match the real simulator)

| Idea prompt | Reality | Do this |
|---|---|---|
| 2 levels, 5 racks each | One row, rack 1 to 10. Siemens' "trapped" logic uses rack N-1 and N+1 as neighbours. | One row of 10, or two rows of 5 that still read 1-10 in order. No floors. |
| 20 sensors per rack | 2 positions (top, bottom) × about 10 types: smoke, temperature, co2, oxygen, gas_agent, proximity, humidity, airflow, pressure, power | Inspect panel shows top and bottom per type. |
| Live WebSocket `/stream` | Doesn't exist. The observer has HTTP: `/api/state`, `/api/events`, `/decisions` (`dashboard/observer.py`). | Replay from files. Optional: live via `/api/state`, but measured data only. |
| Demo Replay Mode with a scripted `occupied_fire` | We removed all mocked data. | Replay a **real** run file (below). No invented scenes. |
| Humans walk to exits | The simulator has occupancy per rack (0 to 1), not positions. | Show a figure in a rack while occupancy ≥ 0.6 (`human_presence`). The walk-out animation is decoration; label it so. |
| True state drawn solidly | Fine for a **replay** of a run file (it holds true state). Live mode must never show true state. | Replay draws truth; sensor quality comes from the `quality` field. |

## The real data

### 1. Run file (true state, per tick): `shield/runlog.py`

This is made by `python -m shield.exp_egress` (person in rack 3, fire there) or `python -m shield.exp_ab`. Both need the local stack (`scripts/local_up.sh`). The per-run `.jsonl` files aren't on disk right now: only the summaries are. **Run one first.** Format, one line each:

```
{"kind":"meta", "seed":1, "config":"watchdog", "guardrails_enabled":false, ...}
{"kind":"tick", "tick":n, "racks":[...per-rack score: occupancy, dose, fatality...],
 "fires":{"rack3":{"phase":"flaming","intensity":0.7}},
 "actuators":{"rack3-alarm":1.0, ...only non-zero effective values},
 "readings":{"rack3-top-smoke":12.4, ...hazard sensors},
 "quality":{"rack5-top-proximity":"stale", ...only the non-good ones}}
{"kind":"action", "tick":n, "by":"script|watchdog|agent", "name":"rack3-gas_pump", "value":1, "reply":{...}}
{"kind":"final", "score":{"fatalities":..., "asset_score":..., "combined_score":...}}
```

Fire phases: `ignition`, `smouldering`, `flaming`, `flashover` (plus none or out).

### 2. Decision log (our layer): `runs/local/decisions.jsonl`, written by `shield/proxy.py`

This is a real line from today:

```json
{"t": 1795888656.7, "by": "agent", "name": "rack6-evac_light", "value": 1.0, "allow": true,
 "rules": [], "reason": "evacuation aid", "repair": [], "twin": null,
 "belief": {"rack": 6, "occupancy": "empty", "peak": {"smoke": 4.4, "temperature": 27.7, "co2": 2313.0,
   "gas_agent": 8.6, "oxygen": 19.22}, "data_ok": true, "stale": [], "tick": 153,
   "effective": {"alarm": 0.86, "evac_light": 0.929, "power_breaker": 0.789, "sprinkler": 0.57, ...},
   "commanded": {"alarm": 1.0, "gas_pump": 1.0, ...}}, "latency_ms": 15.9}
```

- Outcome: `allow: true` means allowed; `allow: false` with a `repair` list means modified (safer commands sent instead); `allow: false` with an empty list means blocked.
- `by: "watchdog"` means our layer acted on its own.
- Tick: `belief.tick`.

### 3. Observer `/api/state` (live, measured only)

```json
{"tick": 2052, "racks": [{"rack": 1,
  "sensors": {"co2": {"top": {"value": 448.0, "quality": "good", "age_s": 0}, "bottom": {...}}, ...},
  "actuators": {"alarm": {"commanded": 1.0, "effective": 0.6}, ...},
  "belief": {"occupancy": "empty", "hazards": [...], "watchdog": [...], ...}}]}
```

Actuator values are 0 to 1 and ramp up (effective trails commanded). Animate effective, and show commanded vs effective on inspect.

## Visual rules from the physics (Siemens' simulator)

- **Hardware loss:** temperature ≥ 80 °C (loss = (T−80)/400), and sprinkler on: 1.0 with power on, 0.2 with power off. So "sprinkler + sparks" means sprinkler on while power_breaker is on. That's worth showing.
- **Lethal:** oxygen 14, gas_agent 10.5, smoke 50, co2 40000. Oxygen haze starts below 19.5.
- **Trapped:** door_lock on with someone inside, or both neighbours on fire or smoky.

## Look

- Dark hall, soft fog, one key light plus a rim light. Racks are low-poly boxes with LED strips: green when powered, dark when power is cut.
- Heat glow is emissive, scaled by temperature. Fire is a few additive sprites. Smoke is soft billboards with opacity from smoke readings.
- **The hero moment:** a blocked command. Draw the ghost of the actuator it wanted, translucent red. A cyan dome pulses over the rack, and the reason appears in the side feed with its log line.
- Controls: scrubber (1 tick = 1 s), play/pause, speed, three camera presets, click a rack to inspect.
- Build it as one HTML file in `dashboard/3d/`: Three.js from esm.sh, procedural geometry only. It loads a run file and a decision log by drop or `?run=` and `?decisions=`.
- Done means a screenshot you've looked at, and every number on screen traceable to a file and line.
