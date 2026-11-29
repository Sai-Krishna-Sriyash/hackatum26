# Proposal

## Why

The shield makes good decisions, but nobody can see them. They sit in a JSONL file. The pitch is weighted most, and the jury has 5 minutes, so every decision has to be readable in about 10 seconds: what the agent asked, what we did, why, and what we sent instead. This is task 3.2 of `add-predictive-safety-shield` (card 6 in `docs/PARTS.md`). Parth owns it, on branch `parth/ui`.

Siemens' own dashboard can't carry this. It shows the plant, not our decisions, and its code is under the sponsor licence, so we can't commit changes to it. The UI has to be ours, built only from our own log files.

## What Changes

- **Decision timeline page** (`shield/timeline.py`, prototype exists): turns a decision log into one self-contained HTML file. No internet and no build step needed. It shows:
  - the agent → shield → plant flow with counts (allowed / repaired / blocked)
  - the rules involved
  - one lane per rack, where blocked commands are drawn as dashed ghosts
  - a detail panel per decision: belief state, repair commands, and a trace to file + line
  - a filterable table of every decision
- **Live mode**: a small local server that serves the page and refreshes it every few seconds while the agent runs, so the demo shows decisions as they happen.
- **Link to the run viewer**: when a run file (`shield/runlog.py`) exists for the same period, show what really happened: deaths, dose, and fire next to the decisions.
- **"If allowed" future**: when the twin (task 2.4) writes predicted futures into the log, show both futures in the detail panel, e.g. "if allowed: lethal dose in 12 s". Until then, the panel says that no prediction exists.
- **Deck export**: a slide mode with large type and a single decision, so a screenshot goes straight onto a slide with its file and line.
- **Standalone 3D data-hall view** (`viz3d/`, new site, separate from `dashboard/`): the 10 racks in 3D with fire, smoke, gas agent, sprinkler, power, alarm, evacuation light, door lock, HVAC and people drawn from real simulation data only; click a rack or sensor to read it; blocked commands appear as red ghosts under a cyan shield dome. Defaults to live mode via a read-only feed (`viz3d/feed.py`, measured data + shield belief + decision log only), and also supports replaying real `shield/runlog.py` run files. It replaces the `dashboard/3d/` plan in `docs/3D_BRIEF.md`. The view follows the simulator's model (`docs/sim-model.md`); no synthetic demo or scripted recorder is shipped.

Out of scope:
- Changing Siemens' dashboard or committing any of its code.
- Changing the decision log format. Fields the UI needs (tick, reading age, who sent the command) are requests to Tanmay, who owns `shield/proxy.py`.
- Building the twin, replay logic (Baava, 2.5) or the batch runner (Sriyash).
- Login, multi-user access, or hosting the page anywhere public.
- Any number on the page that doesn't come from a log line.

Demo moment: the agent orders gas into rack 6 while a technician is inside. In live mode a dashed red ghost appears on rack 6's lane. Click it: "gas held, R-GAS-01, top proximity 0.38", alarm and evacuation light marked "sent instead", trace `decisions.jsonl line 1`. Once the twin exists, the same panel says "if allowed: lethal dose in N s".

## Capabilities

### New Capabilities
- `decision-dashboard`: show the shield's decisions to people (jury, team) from the decision log and run files only. Covers the timeline page, live refresh, the run link, the both-futures view and slide export.

### Modified Capabilities
(none) `safety-shield` still lives inside the active change `add-predictive-safety-shield` and isn't archived yet. This change only reads its decision record and doesn't change its requirements.

## Impact

- New code: `shield/timeline.py` (page plus live server, Python standard library only). No new dependencies.
- New code: `viz3d/` (static page, Three.js and camera-controls vendored into the repo so the demo needs no internet; `viz3d/feed.py`, standard library only, read-only).
- Reads `runs/**/decisions.jsonl` and run files from `shield/runlog.py`. Generated HTML stays git-ignored (`runs/**/*.html`).
- Depends on the decision log fields written by `shield/proxy.py`. Missing fields are shown as "not recorded", never guessed.
- Task 3.2 in `add-predictive-safety-shield/tasks.md` is done through this change. Its checkbox is ticked there when this change is complete.
