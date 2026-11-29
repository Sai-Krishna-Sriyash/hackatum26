# Design

## Context

- The prototype exists: `shield/timeline.py` on branch `parth/ui`, about 200 lines. It does the flow summary, rule cards, rack lanes with ghosts, detail panel and filterable table. It follows the same pattern as `shield/view.py`: a Python string holds the page, and the log is inlined as JSON. It was checked with a headless Edge screenshot against the 30 real decisions from 28 Nov.
- Decision log (`shield/proxy.py`, one JSON line per decision): `t` (wall time), `by`, `name`, `value`, `allow`, `enforced`, `rules`, `reason`, `repair[{name,value,status}]`, `belief{rack, occupancy, peak, data_ok, stale, effective, notes}`, `latency_ms`, `guardrails_enabled`. It has no simulation tick, no reading age and no predicted futures yet.
- Run file (`shield/runlog.py`): `meta`, `tick{tick,t,racks,readings,...}`, `action`, `final` lines, with wall time `t` on every line.
- Known log issue: `scenario_check` commands are logged with `by: "agent"`, so the first 9 lines of a `local_up.sh` session aren't the real agent.
- See proposal.md for why, and `specs/decision-dashboard/spec.md` for the requirements.

## Goals / Non-Goals

**Goals:**
- One file and one command, standard library only, so every teammate's machine can run it with no setup.
- The page reads like a story: asked → decided → why → sent instead → evidence → trace.

**Non-Goals:**
- No JavaScript framework, bundler or CDN. The page must work with Wi-Fi down on stage.
- No writes to the log, the proxy or the simulator. The dashboard only reads.

## Decisions

1. **Static page first, live mode on top of the same page.** `python -m shield.timeline <log>` writes HTML with the data inlined, which is good for sharing and screenshots. `python -m shield.timeline --live <log>` starts `http.server` on 127.0.0.1 and serves the same page, plus `/data.json`, which the page polls every 2 s. Only new lines are appended, so the selection stays.
   *Alternative:* a route inside the proxy. Rejected because the proxy is Tanmay's file, sits on the safety path, and a UI bug must never slow a decision. *Alternative:* Flask. Rejected because the standard library is enough and adds no dependency.
2. **Outcome is derived, not stored**: `allow` → allowed; not allowed with a non-empty `repair` → repaired; otherwise → blocked. This matches the proxy's reply status (`applied` / `modified` / `blocked`) without a new field.
3. **Join runs by wall time.** Both files carry `t`, so death and dose markers from a run file go on the same time axis, and the run's `tick` is shown next to them. Once the proxy logs the tick, switch to joining by tick. *Alternative:* wait for the tick field. Rejected, because the demo can't wait.
4. **Futures contract, proposed to Tanmay:** an optional `futures: {"allow": {"summary": str, "deaths": int, "max_dose": float}, "block": {...}}` field on a decision line. The page shows it if present and says "no prediction recorded" if absent (spec: Both futures when predicted). The field names get agreed before the twin is built, so the twin and the UI can be written in parallel.
5. **Ghost = the held command drawn in the actuator grid and on the lane, dashed red.** Repairs are drawn solid orange. This is the "ghost overlay" from task 3.2, done on our page instead of Siemens' dashboard (licence).
6. **Slide view = a URL flag** (`#slide=<line>`): the same page with one decision full-screen at 16:9, so a screenshot from it carries the trace.
7. **Colours:** green, orange and red for allowed, repaired and blocked, each paired with a word and a shape (filled vs dashed), so the meaning survives colour blindness and greyscale projectors. Light and dark themes both supported.

8. **3D view is its own site, `viz3d/`, built on existing libraries.** Three.js plus its addons (EffectComposer with UnrealBloomPass, RoundedBoxGeometry, CSS2DRenderer for labels) and `camera-controls` for smooth fly-to, vendored into `viz3d/vendor/` so the venue's network can't break the demo. No hand-written engine, no model files, and no synthetic demo or scripted recorder: racks and props are library geometry driven solely by real simulation data. Two adapters produce one per-rack state per tick: *live* (default: `viz3d/feed.py` polls the controller's `/sensors/readings`, `/actuators`, `/simulation/state` `actuator_effective`/`tick`, `/capabilities` `guardrails_enabled`, and proximity histories for `shield.belief.build`, and tails the decision log; measured readings, effective/commanded actuators, belief and decisions only, never true fire or occupancy) and *replay* (any real run file from `shield/runlog.py` + optional decision log, joined by `belief.tick`, else nearest tick by `t`, marked "matched by time"). Effects are separate modules with one `update(state, dt)` interface, each driven by one field: fire from the fire phase (replay) or temperature and smoke readings (live, labelled "from sensors"), smoke from smoke readings, gas as a burst while `gas_pump` is effective and the tank (`agent_inventory`) lasts, then a cloud whose density comes from the bottom/top `gas_agent` readings, oxygen haze from the lower oxygen reading, water from `sprinkler`, sparks from `sprinkler` with `power_breaker` on, LED strips from `power_breaker`, beacon from `alarm`, floor arrows from `evac_light`, lock from `door_lock`, fan from `exhaust_fan` and in-rack loop from `hvac` (stops when power is cut), people with opacity following occupancy (replay) or shield occupancy belief (live). Model facts (Siemens model, source read 28 Nov) are in `docs/sim-model.md`: one straight row 1→10 left to right, directional links N→N+1 0.11 / back 0.06, top/bottom physics, phases including suppressed and burnt_out, no spread rule. Trapped, lockdown and link flow are derived with stated formulas. Every visual is tagged real, derived or decoration in the layer legend; walls, walkway, exits, pipes and servers are decoration. Clutter control: level of detail by camera distance, muted healthy racks, layer toggles.
   *Alternative:* `dashboard/3d/` as the brief said. Rejected at the owner's request: the 3D view must stand alone and not depend on the 2D dashboard. *Alternative:* a full engine (Babylon, A-Frame). Rejected: heavier and nothing we need beyond Three.js.

## Risks / Trade-offs

- [The log format changes under us] → the page reads fields defensively and shows "not recorded"; one test renders an old log and a current one.
- [Big logs make the inlined page slow] → the batch runner may write thousands of lines. Lanes are capped at the most recent 500 decisions in live mode, while the table keeps all lines, filtered.
- [Wall-time join is off by up to one tick] → acceptable for display; the run file line is always shown so the exact value can be checked.
- [Test commands look like agent commands] → ask Tanmay for `by: "script"` in `scenario_check`. Until then, the page offers a "hide first N lines" option.
- [Live mode exposes logs on the network] → bind 127.0.0.1 only.
- [3D looks impressive but shows invented state] → every effect is driven by one named field; the inspect panel shows file/line or `feed /api/live`; live mode never draws true state; synthetic demo and recorder removed (real simulation data only).
- [3D too slow on the demo laptop] → GPU particles with fixed budgets, instancing, capped pixel ratio, fps counter during development.

## Open Questions

- Does Baava's replay tool (2.5) output anything the detail panel should link to, or does the trace (file + line) suffice?
