# Spec Delta

## Purpose

Shows people (the jury, the team) what the safety shield decided and why, built only from the shield's own decision log and run files, so any decision can be understood in about 10 seconds and traced to its file and line.

## ADDED Requirements

### Requirement: Page from a decision log

Given a decision log file, the dashboard SHALL produce one HTML page that opens offline in a normal browser, with no network access and no build step.

#### Scenario: Render a log
- **WHEN** the user renders `runs/local/decisions.jsonl`
- **THEN** an HTML page is written next to it and opens with all decisions shown, with no network requests

#### Scenario: Empty or missing log
- **WHEN** the log file is empty or does not exist
- **THEN** the dashboard says so plainly and writes no misleading page

### Requirement: Three outcomes

The dashboard SHALL classify every decision as exactly one of: allowed (the command reached the plant unchanged), repaired (held, with safer commands sent instead) or blocked (held, nothing sent), and SHALL use the same colour and word for each outcome everywhere on the page.

#### Scenario: Repaired gas command
- **WHEN** a decision has allow false and a non-empty repair list
- **THEN** it is shown as repaired, in the repaired colour, in the summary, the timeline and the table

### Requirement: Flow summary

The dashboard SHALL show how many commands the agent sent, how many of each outcome the shield produced, and how many reached the plant.

#### Scenario: Counts add up
- **WHEN** a log holds 30 decisions: 19 allowed, 4 repaired, 7 blocked
- **THEN** the summary shows 30 sent, those three counts, and 19 reached the plant

### Requirement: Blocked commands are shown as ghosts

On a per-rack timeline, commands that reached the plant SHALL be drawn solid, and held commands SHALL be drawn as dashed ghosts at the time they were asked. Decisions at the same moment SHALL stay individually visible and clickable.

#### Scenario: Several decisions in one second
- **WHEN** four decisions for rack 6 share the same timestamp
- **THEN** four separate markers appear on rack 6's lane, none hidden behind another

### Requirement: Decision detail

Selecting a decision SHALL show what the agent asked, the outcome, the rule IDs, the reason, the commands sent instead with their replies, and what the shield believed about the rack (occupancy, readings, stale sensors, actuator states).

#### Scenario: Gas held for an occupied rack
- **WHEN** the user selects a repaired `rack6-gas_pump=1` decision
- **THEN** the panel shows rule R-GAS-01, occupancy occupied with the proximity evidence, the gas pump as a ghost, and alarm and evacuation light as sent instead

#### Scenario: Stale reading
- **WHEN** the belief state lists a sensor as stale
- **THEN** that reading is marked stale in the detail panel

### Requirement: Every shown fact traces to a line

Every decision on the page SHALL show its log file name and line number. The dashboard SHALL NOT show any number it can't derive from the files it read. A field missing from the log SHALL be shown as "not recorded".

#### Scenario: Field missing from an older log
- **WHEN** a decision line has no belief state
- **THEN** the detail panel shows "not recorded" for it instead of empty or invented values

### Requirement: Filterable decision table

The page SHALL list all decisions in log order with line number, time, sender, command, outcome, rules and reason, and SHALL let the user filter by outcome.

#### Scenario: Only blocked
- **WHEN** the user picks the blocked filter
- **THEN** only blocked decisions are listed, still with their original line numbers

### Requirement: Live mode

The dashboard SHALL offer a local live mode that shows new decisions from a growing log within 5 seconds, without a manual reload, and SHALL bind to the local machine only.

#### Scenario: Agent running
- **WHEN** live mode is open and the proxy appends a decision to the log
- **THEN** the new decision appears on the page within 5 seconds and the selected decision stays selected

#### Scenario: Not reachable from outside
- **WHEN** live mode starts
- **THEN** it listens on 127.0.0.1 only

### Requirement: Both futures when predicted

When a decision line carries predicted outcomes for allow and block, the detail panel SHALL show both side by side. When it carries none, the panel SHALL say no prediction was recorded and SHALL NOT invent one.

#### Scenario: Twin prediction present
- **WHEN** a blocked decision records "if allowed: lethal dose in 12 s" and "if blocked: no dose"
- **THEN** the panel shows both futures next to the decision

#### Scenario: No twin yet
- **WHEN** a decision has no predicted outcomes
- **THEN** the panel shows "no prediction recorded"

### Requirement: What really happened

When a run file covers the same period as the decision log, the dashboard SHALL show, per rack, the true outcome from the run file (deaths, dose, fire) next to the decisions, and SHALL name the run file and line for each.

#### Scenario: Death after a held command
- **WHEN** a run file records a fatality in rack 3 at a time covered by the log
- **THEN** rack 3's lane shows the death, with its run file and line, on the same time axis as the decisions

### Requirement: Slide view

The dashboard SHALL offer a view of one decision with large type, sized for a 16:9 slide, that still shows the file name and line.

#### Scenario: Screenshot for the deck
- **WHEN** the user opens the slide view for one decision
- **THEN** a 16:9 view shows the command, the outcome, the rule, the reason, what was sent instead and the trace, readable from the back of a room

### Requirement: 3D data-hall view

A standalone site (`viz3d/`) SHALL show the 10 racks in 3D in order 1 to 10 and draw each visual effect from one named data field (fire phase or readings, smoke, gas_pump, oxygen, sprinkler, power_breaker, alarm, evac_light, door_lock, hvac, occupancy as opacity), listed in `design.md` decision 8. Sparks SHALL appear when `sprinkler` is on while the rack is powered (`power_breaker` effective below 0.5; 1 means cut).

#### Scenario: Power cut
- **WHEN** a rack's effective `power_breaker` is 1 (power cut)
- **THEN** its LED strips are dark

#### Scenario: Trapped follows the simulator's rule
- **WHEN** occupancy is at least 0.6 and the door is unlocked, and both neighbours of rack 5 are burning or have smoke ≥ 25
- **THEN** rack 5 is drawn trapped, while racks 1 and 10 are drawn trapped only when their own door is locked

### Requirement: Honest visuals in 3D

The 3D layer legend SHALL tag each visual as real (a recorded field), derived (a stated formula over real fields) or decoration. A field the run does not carry SHALL be shown as "not recorded", never invented.

#### Scenario: Run without hardware loss
- **WHEN** a replayed run has no hardware-loss ledger and no true temperature
- **THEN** the inspect panel shows hardware loss as "not recorded"

### Requirement: Blocked commands in 3D

A blocked command SHALL be drawn as a red ghost of the wanted actuator under a cyan dome over its rack, with its reason and decision log line in a side feed.

#### Scenario: Blocked gas in replay
- **WHEN** the replay reaches the tick of a decision with `allow: false` and an empty `repair` for `rack6-gas_pump`
- **THEN** rack 6 shows a red ghost gas nozzle and a cyan dome, and the feed shows the reason with its decision log line

### Requirement: Inspect a rack or sensor in 3D

Clicking a rack or sensor SHALL open a panel with every sensor type at top and bottom, each with value, quality and age, plus each actuator's commanded and effective value. A stale or missing reading SHALL be shown as stale or missing, never as 0. Each value SHALL name its source file and line (replay) or its feed route (live).

#### Scenario: Stale proximity
- **WHEN** a reading has quality `stale`
- **THEN** the panel shows it greyed and labelled stale, with no number drawn as current

### Requirement: Live 3D shows measured data only

In live mode the 3D view SHALL use only what the layer can see (readings, quality, effective and commanded actuators, decisions) and SHALL NOT draw true fire state or true occupancy.

#### Scenario: Live fire
- **WHEN** the 3D view runs live and a rack's temperature reading rises
- **THEN** flames are drawn from the reading and labelled "from sensors", and no fire phase is shown
