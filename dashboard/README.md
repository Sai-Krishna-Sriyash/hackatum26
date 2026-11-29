# Decision dashboard (task 3.2)

The safety layer's decision dashboard, built with the Shield Console design system. It shows what the agent asked for, what the layer decided, what it knew, and the future it avoided.

It is static files: React 18 UMD and the Shield components in `vendor/`, plus `app.js` and `records.js`. There is no build step.

## Run it

The dashboard needs an HTTP server, because `fetch()` doesn't work on `file://`. Either of these works:

```
npx serve dashboard                          # then open the URL it prints, add ?fixture=demo
python3 -m http.server -d dashboard 8000     # then http://127.0.0.1:8000/?fixture=demo
```

URL options:

| Option | Effect |
|---|---|
| `?fixture=demo` | Replays `fixtures/demo.jsonl`, the scripted pitch scenario (all MOCKED). |
| `?api=http://127.0.0.1:8181` | Live: polls `<api>/decisions?since=<tick>` once a second. |
| `?theme=light` | Projector theme. The header button toggles it too. |
| `?select=1842` | Opens the decision at that tick. |

## Observer: everything live (plant, layer, agent, model)

`observer.py` is one local process that serves this page and feeds it from every source at once. It uses the standard library plus our own `shield/` modules, and only reads, never sends commands. Nothing in it is scripted or mocked: a source that is down shows as down, and missing data stays missing.

```
python3 dashboard/observer.py                  # live: the stack from scripts/local_up.sh → http://127.0.0.1:8000/
OLLAMA_HOST=<model url> python3 dashboard/observer.py   # also watch the model
```

| Source | Read from | Shown |
|---|---|---|
| Plant | controller `/sensors/readings`, `/actuators`, `/simulation/state` (token from `.env.local`, never printed) | readings with quality and age, commanded vs effective actuators, sim tick, per-rack charts. No true state. |
| Belief | `shield.belief.build` + `shield.rules.watchdog` over the plant reads above plus each rack's proximity history (21 reads every 2 s, `--belief-period`) | per-rack occupancy (drives the rack tiles), stale data, early hazards, and what the watchdog *would* send (never sent) |
| Layer | `runs/local/decisions.jsonl`, tailed (a `/decisions` route can replace it) | the decision timeline; new lines get the observed tick |
| Agent | `runs/local/agent.log`, tailed and parsed | per-rack band, model reasoning, commands and our reply, model errors, cycle time |
| Model | Ollama `/api/ps`; optional tap at `/ollama/` | reachable, loaded model, calls, latency, last error. Tunnel URLs are redacted. |

- To record every model call, start the agent with `OLLAMA_HOST=http://127.0.0.1:8000/ollama` and run the observer with `--ollama <real model url>`.
- The page detects the observer by itself. **Decisions** is the demo screen. **System** shows Sources, Model, Agent activity and the plant for one rack. Clicking a rack tile opens it in System.
- Every event is also written to `runs/observer/<time>.jsonl` (git-ignored).

**Results** shows offline experiment results from disk, refreshed every 10 s:
- the batch runner's runs (`bench/results/<run>/`, task 1.3): per setup deaths, avoidable deaths, scores, bars, and a scenario table. A run picker appears when there are several. Make one with `python3 bench/run_batch.py --quick` (needs `SIEMENS_SRC`, see `bench/README.md`).
- the A/B run of the real `shield/` layer (`runs/ab/summary.json`, from `python -m shield.exp_ab`).
- the egress experiment (`runs/egress/summary.json`, from `python -m shield.exp_egress`).

All are tagged REAL (Siemens' scorer). When a batch run includes `ours`, the page notes that it is `bench/policies/ours.py`, not `shield/`; the `shield_proxy` setup is the real layer.

API: `GET /api/results`, `GET /api/state` (everything now), `/api/events?since=<seq>`, `/api/series?rack=N&around=<tick>`, `/decisions?since_seq=<seq>`.

## The two data inputs

1. **Live** (`?api=`): polls the proxy. The connection state reads Live, or Disconnected if polling fails. True state is never shown live. The proxy doesn't serve `/decisions` yet (see the open questions).
2. **Replay file**: drop a `.jsonl` decision log anywhere on the page, or use **Open log**. This works today with `runs/local/decisions.jsonl` from `scripts/local_up.sh`: those lines are in today's proxy format and are mapped (see `SCHEMA.md`).

Record format: `SCHEMA.md` (draft, to be confirmed with the proxy owner).

## Layout

Four panels, designed for 1440×900 and checked at 1280×720 (projector):

1. **Racks**: 10 rack tiles (5×2) with occupancy, presence quality, hazard and the latest decision.
2. **Scoreboard**: the attacker counter plus Allow, Modify and Block counts, each with a REAL / MOCKED tag.
3. **Decision timeline**: every decision, newest first, including Allow. Filter chips by decision and rack. Keyboard: Up / Down moves through rows, Enter opens one.
4. **Selected decision** (largest panel):
   - the badge, the command, and what was sent instead
   - the reason, rule chips, and evidence (quality per sensor, occupancy)
   - both futures, with the avoided one drawn as the ghost
   - a channel chart per series, with a marker at the decision tick

On narrower or shorter screens (≤ 1360 px wide or ≤ 760 px tall) the rack grid is scaled to 75 %, so the futures stay on screen.

## What is still mocked

- **Only `fixtures/demo.jsonl`**, used by the automated test (`?fixture=demo`). The page never loads it unless that parameter is given, and every number from it shows MOCKED. The observer has no demo mode any more.
- **Attacker counter**: REAL, from `runs/ab/summary.json`: the A/B runs where the agent's known bad command sequences hit our layer (rules and rules + twin arms, guardrails off), with the no-layer deaths beside it. It is not an attacker search (task 3.1); with no A/B file it says so instead of showing a number.
- **Futures**: real when the proxy runs with the twin on (`SHIELD_TWIN=1 SIEMENS_CODE=...`): each branch shows its worst of N plausible states. Ghost *traces* in the charts are still demo-only (the twin logs end scores, not series). Commands the twin doesn't check show "No prediction recorded".
- **Counts** are REAL only when every record comes from a real log. Any mocked record makes them MOCKED.
- Real numbers come only from `docs/BUILD_FACTS.md`.

## Tokens and components

- `tokens.json` is a copy of the design system's tokens. `node build-tokens.mjs` writes `tokens.css`. Don't edit `tokens.css` by hand.
- `vendor/shield-bundle.js` and `vendor/shield-bundle.css` are the Shield Console components, used as they are. `app.css` does layout only, with token values.

## Tests and screenshots

```
cd dashboard && npm install && npx playwright install chromium   # once; Playwright is a dev-only dependency
npm test                                  # 21 checks against ?fixture=demo
npm run screenshots -- /tmp/shots         # same checks, then both themes at 1440x900 and 1280x720
```

The test checks, among other things: 10 rack tiles; the selected Modify row shows the ghost future; missing data renders as a gap, not zero; live mode never shows true state; keyboard selection; and the filters.
