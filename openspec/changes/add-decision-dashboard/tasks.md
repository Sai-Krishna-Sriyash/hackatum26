# Tasks

Owner: Parth, on branch `parth/ui`, unless a task names someone else. Times are Saturday 28 Nov → Sunday 29 Nov; feature freeze is Sunday 06:00. Requirements: `specs/decision-dashboard/spec.md`. How: `design.md`.

## 1. Static page: finish the prototype (Saturday 16:00-19:00)

- [ ] 1.1 Prototype `shield/timeline.py` meets "Page from a decision log", "Three outcomes", "Flow summary", "Blocked commands are shown as ghosts", "Decision detail" and "Filterable decision table". (Parth, 1 h) Verify: render `runs/local/decisions.jsonl`; a headless screenshot shows 30 decisions = 19 allowed / 4 repaired / 7 blocked, and rack 6's four same-second markers are all visible.
- [ ] 1.2 Empty or missing log gives a clear message and writes no page. Missing fields show "not recorded". (Parth, 1 h) Verify: `shield/test_timeline.py` renders an empty file, a missing file and a line with no `belief`; `python -m shield.test_timeline` passes.
- [ ] 1.3 Document the commands in `shield/README.md` (render, live, slide). (Parth, 0.5 h) Verify: each command in the README runs as written on a fresh clone.

## 2. Live mode for the demo (Saturday 19:00-22:00)

- [ ] 2.1 `python -m shield.timeline --live <log>` serves the page and `/data.json` on 127.0.0.1; the page polls every 2 s and appends new decisions without losing the selection. (Parth, 2 h) Verify: with `local_up.sh` running and the agent on, a new proxy decision shows up within 5 s; `ss -ltn` shows the port bound to 127.0.0.1 only.
- [ ] 2.2 Cap lanes at the latest 500 decisions in live mode; the table keeps all. (Parth, 0.5 h) Verify: a 5,000-line synthetic log loads in under 2 s in Edge.

## 3. What really happened: run file join (Saturday 22:00-Sunday 01:00)

- [ ] 3.1 Accept an optional run file (`--run runs/...jsonl`) and draw deaths, dose and fire per rack on the same time axis, each with run file and line. (Parth, 2.5 h) Verify: with an egress run plus its decisions, the death in rack 3 appears on rack 3's lane with the correct run line; `test_timeline` covers the join.

## 4. Both futures (Sunday 01:00-03:00)

- [ ] 4.1 Agree the `futures` field (design decision 4) with Tanmay before he builds the twin. (Parth + Tanmay, 0.25 h) Verify: the field is written down in `shield/README.md` and Tanmay says yes in the group.
- [ ] 4.2 The detail panel shows both futures side by side when present, and "no prediction recorded" when absent. (Parth, 1.5 h) Verify: `test_timeline` renders a hand-made line with `futures` and one without; a screenshot shows both cases.

## 5. Deck (Sunday 03:00-06:00)

- [ ] 5.1 Slide view (`#slide=<line>`): one decision at 16:9 in large type with its trace. (Parth, 1.5 h) Verify: a headless 1920×1080 screenshot of the rack 6 gas decision is readable at 25% zoom.
- [ ] 5.2 Charts and screenshots for the deck, each from a named log file and line, listed in `docs/BUILD_FACTS.md`. (Parth with Baava, 1.5 h) Verify: every image on a slide has a matching `BUILD_FACTS.md` row marked REAL.

## 6. Requests to other owners (not Parth's code)

- [ ] 6.1 Ask Tanmay to log `by: "script"` for `scenario_check` commands and to add `tick` to decision lines. (Parth asks, Tanmay decides, 0.25 h) Verify: answer recorded in the group chat; if yes, lines from a new `local_up.sh` session show both.

## 7. Standalone 3D data-hall view, `viz3d/` (Saturday 20:30 → Sunday 02:00)

Supersedes the `dashboard/3d/` location in `docs/3D_BRIEF.md`. Implementer for scene and effect modules: AGY (gemini-4-neon-high, headless); Parth's Claude session owns the data layer, integration, review and checks.

- [x] 7.1 Superseded (29 Nov): scripted recorder (`viz3d/record.py`) and synthetic demo (`viz3d/src/demo.js`) removed per owner request; `viz3d/` now connects directly to the live simulation (`viz3d/feed.py`) and replays any real `shield/runlog.py` file under `runs/`.
- [x] 7.2 Data layer: live adapter (`viz3d/feed.py`, read-only, 127.0.0.1, measured data + shield belief + guardrails + decision log only; unwraps actuator dicts and handles log resets) and replay adapter (`viz3d/src/data.js`, real `shield/runlog.py` + decision log joined by `belief.tick` else nearest `t`). (Claude/AGY, 1 h) Verify: `node viz3d/test/data.test.mjs` passed (40 checks covering all 10 sensor types, 8 actuators, belief, decisions and live-truth separation); `ss -ltn` confirmed 127.0.0.1 only.
- [x] 7.3 Scene: vendored Three.js + addons + camera-controls, light hall, fog, key and rim light, bloom, 10 racks 1-10 in one straight row with LED strips and 20 sensor squares, orbit/zoom limits, walk (WASD), three camera presets, click and double-click fly-to. (AGY, Claude reviews, 1 h) Verify: Playwright loaded the page with zero console errors; `live-overview`, `live-aisle`, `live-close` screenshots looked at.
- [x] 7.4 Effects, one module each with `update(state, dt)`: fire phases (and sensor-driven live flames), firestate, smoke, corridor links, gas mist, oxygen haze, sprinkler and sparks, alarm beacon, evac arrows, door lock enclosure, HVAC in-rack cooling and exhaust, people. (AGY, Claude reviews, 1.5 h) Verify: Playwright verified live effects and zero stray CSS2D labels; screenshots looked at.
- [x] 7.5 Inspect panel, hover card and side feed: all 10+ sensor types top and bottom with value, quality, age and source; commanded vs effective for all 8 actuators; shield belief (occupancy, data_ok, hazards, watchdog); decisions per rack with repair & twin summary; blocked → red ghost + cyan dome, repaired → cyan safer commands; full-rack hover card showing all 10 sensor types + active actuators; live & replay sensor sparkline; Sensors wall (all 200 readings). (Claude/AGY, 1 h) Verify: Playwright checked rack 6 inspect panel, hover card, live sparkline, 200-sensor wall, and stale/missing never shown as 0; `live-hover` and `live-close` screenshots looked at.
- [x] 7.6 Clean-up pass: level of detail by zoom, layer toggles with real/derived/decoration tags, muted healthy racks, synthetic demo & scripted recorder removed (exact simulation data only). (Claude/AGY, 0.5 h) Verify: `npm --prefix viz3d test` passed and `live-{hover,overview,aisle,close}` screenshots looked at.
- [x] 7.7 Hall layout and interaction (28 Nov, revised 29 Nov): one straight row 1→10 left to right (1.7 m spacing), light mode, walk (WASD) and live/replay measure sparkline (click a sensor square). Synthetic `demo.js` and `record.py` removed on 29 Nov per owner request so `viz3d/` shows exact simulation data only.
- [x] 7.8 3D accuracy: the view follows the Siemens model (facts in our own words in `docs/sim-model.md`; values in `contract.js` `SIM`/`BANDS`/`trappedRule`). The changes:
  - directional N→N+1 links (`effects/links.js`, power-gated HVAC boost)
  - top/bottom physics (heat and smoke at the top; gas burst, then a bottom-pooling cloud from the agent readings)
  - fire phases suppressed and burnt_out, plus re-ignition, with "ignited" event markers and no spread rule (`effects/firestate.js`, stale markers cleared on scrub)
  - HVAC stops when power is cut (`effects/vent.js`, `effects/smoke.js`, `effects/links.js`)
  - wetness sheen
  - people opacity follows occupancy (replay) or shield occupancy belief (live)
  - full trapped rule
  - room-wide "arrivals locked" pill
  - bands 60/110 °C and smoke 80
  - hardware-loss running max, or "not recorded" / "not shown live"
  - every legend item tagged real/derived/decoration
  - scrubber shows ticks and "1 tick = X s" in replay mode

  Verify: `npm test` in `viz3d/` passed (`data.test.mjs` + `view.test.mjs`, zero console errors).

## Kill criteria

- D1, Saturday 22:00: live mode doesn't show new decisions within 5 s on Parth's laptop → drop live mode and demo with the static page re-rendered between beats.
- D2, Sunday 03:00: no `futures` field logged by the twin → drop 4.2; the slide says "both futures: next step", and no futures are drawn.
- D4, Sunday 02:00: the 3D view can't replay a real run with zero console errors → stop 3D work; the 2D dashboard is the demo.
- D3, Sunday 06:00 (feature freeze): anything unfinished is cut; only the static page (group 1) is required for the demo.

## Workflow follow-up

- When this change is complete, tick task 3.2 in `add-predictive-safety-shield/tasks.md` through `/opsx:update`.
- Archive the change after the team review.
