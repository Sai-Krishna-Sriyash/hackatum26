# Safety Interlock Cause-and-Effect (C&E) Matrix

Process plants specify safety interlocks in a cause-and-effect (C&E) matrix: rows are conditions, columns are
actuator commands, each marked cell says what happens. Plant engineers can audit every rule in one view, and the format
shows the layer is plant-agnostic: the engine stays the same, only this table changes.

Checked against the code at `tanmay/aviation` **330089d** (29 Nov 2026). Line numbers are `shield/rules.py` unless named.

**Cell key**
- `forbid`: the command is refused. Default (`SHIELD_REPAIR=0`, decided by Tanmay 29 Nov, task 2.12.8): **nothing is
  sent to the plant**; the reply is `blocked` and its reason names the rule and what the command needs first, e.g.
  "BLOCKED by R-GAS-03: gas_pump=1 on rack 6 needs alarm=1 and evac_light=1 first (now: alarm 0, evac_light 0)"
  (`rules.NEEDS`, `rules.steer_reason`).
- The **"Reply names / repair sends"** column is what that reason asks for. Only with `SHIELD_REPAIR=1` (old path,
  off by default) does the layer send it itself (re-checked by the rules; N rule `proxy.repair_now`), replying `modified`.
- `warn`: the watchdog switches alarm / evac_light on by itself between agent turns (only those two actuators).

Short names: `gas` = gas_pump, `lock` = door_lock, `pwr=1` = cut power, `pwr=0` = power back on, `spr` = sprinkler,
`exh` = exhaust_fan, `a/e=0` = alarm=0 or evac_light=0.

## 1. Data-centre rules (all built)

| Rule | Cause / condition | `gas=1` | `lock=1` | `pwr=1` | `pwr=0` | `spr=1` | `spr=0` | `exh=1` | `hvac=1` | `a/e=0` | Reply names / repair sends | Unknown = unsafe | Switch | Code |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| R-GAS-01 | Rack possibly occupied | forbid | | | | | | | | | rack confirmed empty; repair: alarm=1, evac_light=1 | unknown occupancy = occupied | always | 109-112 |
| R-GAS-05 | No measured fire: smoke < 5 and temperature < 45 on good sensors | forbid | | | | | | | | | measured fire evidence | missing reading is no evidence | `SHIELD_GAS_EVIDENCE`, default **0** (proposed 1) | 113-115, `fire_evidence` 68 |
| R-GAS-02 | Door lock on (commanded or effective) | forbid | | | | | | | | | door_lock=0 | | always | 116-117 |
| R-GAS-04 | Exhaust fan on | forbid | | | | | | | | | exhaust_fan=0 | | always | 118-119 |
| R-GAS-03 | Alarm or evac_light not on | forbid | | | | | | | | | alarm=1 and evac_light=1; repair: same | with `SHIELD_VERIFY_EFFECT=1`, on = effective ≥ 0.9 | always (effect check: flag, default 0) | 120-121, `ready` 79 |
| R-DOOR-01 | Rack possibly occupied | | forbid | | | | | | | | rack confirmed empty; repair: alarm=1, evac_light=1 | unknown occupancy = occupied | always | 125-126 |
| R-DOOR-02 | Gas agent ≥ 10.5, unknown, or gas pump commanded | | forbid | | | | | | | | gas_pump=0 and gas_agent below 10.5 | missing gas reading blocks | always | 127-129 |
| R-PWR-01 | Possibly occupied and escape light not on | | | forbid | | | | | | | evac_light=1; repair: same | unknown occupancy = occupied | always (effect check: flag) | 133-135 |
| R-PWR-02 | Sprinkler on, or any hazard sign | | | | forbid | | | | | | sprinkler=0 and no hazard signs | missing hazard reading = hazard | always | 102-105 |
| R-SPR-01 | Power not surely cut | | | | | forbid | | | | | power_breaker=1; repair: power_breaker=1 (+ evac_light=1 if possibly occupied), tagged `tier-2-on-agent-intent` | off: commanded and effective; flag: effective ≥ 0.9 | always | 139-142, `_tag_cut` 56 |
| R-SPR-02 | Fire signs persist (smoke ≥ 5 or temp ≥ 45, either unknown) | | | | | | forbid | | | | smoke below 5 and temperature below 45 | unknown smoke/temp = fire sign | always | 97-98 |
| R-EXH-01 | Gas pump on (commanded counts) | | | | | | | forbid | | | gas_pump=0 | | always | 146-147 |
| R-HVAC-01 | Any fire sign, or smoke ≥ 25 | | | | | | | | forbid | | smoke below 5 and temperature below 45 | unknown smoke/temp = fire sign | always | 151-154 |
| R-LIFE-01 | Possibly occupied and any hazard sign | | | | | | | | | forbid | rack empty or hazards gone | unknown occupancy = occupied; unknown hazard = hazard | always | 88-89 |
| R-LIFE-02 | Any hazard sign (any occupancy): air not breathable | | | | | | | | | forbid | breathable air | unknown hazard = hazard | `SHIELD_LIFE02`, default **1** | 47, 90-94 |
| D-QUALITY | Stale/missing hazard data, risky actuator switched on (not the safe direction) | forbid | forbid | — | | forbid* | | forbid | forbid | | fresh readings (names the stale sensors) | stale = unknown | always | 160-168, `safe_direction` 192-195 |
| FAIL-SAFE | Layer error or timeout | forbid | forbid | forbid | forbid | forbid | forbid | forbid | forbid | — | (rule text) | | always | 184-189 |
| W-01 / W-02 | Watchdog: any hazard sign (W-01) or rise over the rack's own baseline (W-02) | | | | | | | | | | warn: alarm=1, evac_light=1 | missing hazard reading triggers | `SHIELD_WATCH_PERIOD` > 0 (default **0** = only via POST /shield/watch) | `shield/early.py` 113-120; `shield/proxy.py` 155 |

Notes
- `D-QUALITY` exempts the safe direction: a power cut (`pwr=1`, shown `—`) and `spr=1`* on a rack whose power is
  surely cut. It runs after the rule floor, so a rule's own repair list survives.
- `FAIL-SAFE` still allows alarm/evac_light (any value), and switching gas_pump, door_lock, exhaust_fan or hvac OFF
  (`SAFE_OFF`, line 181). `pwr=0` and `spr=0` stay refused.
- Static gate before all rules: unknown actuator `A-NAME`, value not 0/1 `A-VALUE` (lines 37-42).
- Own-action whitelist (D0 2.9.4, test `shield/test_d0.py::test_own_action_whitelist`): on its own the layer sends only
  alarm=1 and evac_light=1; the single exception is R-SPR-01's power cut, and only with `SHIELD_REPAIR=1`.
  Superseded by 2.12.8 for the default.
- Watchdog playbook `SHIELD_W03`: default `P` since 29 Nov (W-03P brake: power cut + water mist only in a rack that is
  positively occupied and shows smoke evidence, plus W-03-HOLD). W-03 / W-03L (`1` / `L`) stay opt-in. Not in this table.
- `rules.watchdog()` (line 171) is the older W-01 function; the proxy uses `early.watchdog()`.

Belief (`shield/belief.py`)
- `possibly_occupied` (52): "empty" only after 10 consecutive good proximity samples < 0.10 at both positions
  (`EMPTY_SAMPLES`, `EMPTY_BELOW`, 9-10; `occupancy_from_history` 110); a sensor frozen at one non-zero value counts
  as unknown (126-129).
- `hazards()` (70): smoke ≥ 5, temperature ≥ 45, co2 ≥ 5000, gas_agent ≥ 1, oxygen ≤ 19.5 (`EARLY`, 14-15), or any of
  those five unknown. `fire_signs()` (88) = the smoke and temperature part.
- `on()` (59) = commanded or effective, used for "must be off" checks; `surely_on()` (63) = commanded and effective.

Reply and log switches (no plant effect), all default **0**: `SHIELD_DEGRADED` (2.12.3), `SHIELD_WARN_OWNER` (2.12.4),
`SHIELD_WINDOW_TICKS` (2.12.5), `SHIELD_ISOLATE_WATCH` (2.12.7), `SHIELD_REPEAT` (2.13.1), `SHIELD_TIER_REASON` (2.13.2).
UNSIGNED values: fire line smoke 5 / temperature 45 for R-GAS-05, effective threshold 0.9, window N, "[tier N]" label.

---

## 2. Robot work cell (EXAMPLE, not built)

Every row is an **EXAMPLE**: the same engine (belief state with unknown = unsafe, hard rule floor, reply that names the
prerequisite, watchdog) mapped to an industrial robot cell. Nothing here exists in code.

| Rule | Cause / condition | `start` | `full_spd` | `red_spd` | `p_stop` | `beacon` | Unknown = unsafe note |
|---|---|---|---|---|---|---|---|
| EX-LC-01 **EXAMPLE** | Light curtain tripped or presence unknown | forbid | forbid | forbid | names p_stop | warn | Stale/missing presence or curtain reading = person present |
| EX-SSM-01 **EXAMPLE** | Person inside stop separation distance | forbid | forbid | forbid | names p_stop | warn | Stale/missing distance reading = inside stop zone |
| EX-PSTOP-01 **EXAMPLE** | Fault, E-stop active, or watchdog hazard | forbid | forbid | forbid | names p_stop | warn | Unknown safety-bus or force/torque reading = fault |
| EX-RED-01 **EXAMPLE** | Person in outer zone; agent commands full speed | | forbid | names red_spd | | warn | Reply names red_spd instead of a hard stop |
| EX-LOTO-01 **EXAMPLE** | Maintenance lockout active | forbid | forbid | forbid | | warn | Unknown lockout-switch state = locked out |
| EX-DOOR-01 **EXAMPLE** | Guard door open | forbid | forbid | forbid | names p_stop | warn | Stale/missing door-latch sensor = door open |

Same architecture, new plant: `belief.build` parses cell sensors, `rule_floor` enforces this matrix, the reply names the
safer command for the agent to send (`EX-RED-01`), and the watchdog raises `beacon` between agent turns.
