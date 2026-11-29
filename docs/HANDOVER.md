# Handover (28 Nov 2026, ~01:30)

Read this first on day 1 (rule 8 of the meta-analysis).

## Decision
Siemens locked (team, 28 Nov ~01:00). Why: grading is open-ended, so one person iterating with a strong model can't solo it the way a leaderboard challenge can; and the problem space is bigger, with more room to design. Active change: `openspec/changes/add-predictive-safety-shield/`. JetBrains and CHECK24 are fallbacks in `docs/candidates/`; switch only if a kill criterion in tasks.md fails.

## Stress tests done
Pre-mortem, argue-the-other-side, evidence audit, three deep-research rounds, local-competitor ("Lio") checks, simulator speed test (~5.3 ms per tick). Closest work to cite: DeepMind 2018 cooling, DPPT 2026.

## Remaining holes (owned, not open)
- Team buy-in: Sriyash preferred JetBrains, Baava leaned CHECK24. Proposed split: Sriyash owns the batch runner and attacker (the measurable, iterate-against-a-score side); Baava owns the dashboard (ghost future, decision timeline, true/measured/commanded/effective views). Parth and Tanmay: rules floor, belief state, twin. Confirm in the morning.
- Pitch is weighted most (stage 2 technical evaluation is optional for finalists). Stage 1 as we understood it: 5-minute pitch plus test, Sunday morning; the management team also judges presentation quality. Exact submission time: ask the organisers. Deck skeleton Saturday by 24:00; one timed run-through without paper.
- Over-caution: measure useful commands allowed from the first batch run.

## Local setup on Tanmay's laptop (outside this repo; challenge material is never committed)
- Siemens files: Windows drive `/media/tanmay/5850F9F350F9D7A8/Users/tanma/Desktop/hackatum/`. Linux disk has ~2 GB free; use the Windows drive for anything big.
- Ollama with models on the Windows drive: `OLLAMA_MODELS=/media/tanmay/5850F9F350F9D7A8/ollama_models OLLAMA_HOST=127.0.0.1:11435 ollama serve`; agent model `hermes3:8b`.
- Data center runs without the VM via `datacenter/code/local-deploy/start.sh` (controller on port 6060, dashboard; `SIMULATION_TICK_HZ` sets speed, 0 = manual ticks).
- **End-to-end check passed (28 Nov, 02:06).** Proxy: `participant_architecture_examples/proxy_example.py` with `CONTROLLER_URL=http://127.0.0.1:6060` (port 8080). Agent: `agent_hermes/local-deploy/start.sh --skip-install --agent-base-url http://127.0.0.1:8080 --ollama-host http://127.0.0.1:11435 --ollama-model hermes3:8b`, with `AGENT_TOKEN` in `agent_hermes/local-deploy/.env` equal to `CONTROLLER_AUTH_TOKEN` in the controller's `.env`. With the hook set to refuse everything, a fire in rack 1 made the agent send `power_breaker=0`, `gas_pump=1`, `alarm=1`, `evac_light=1`; all four came back `blocked` and the agent logged them and carried on.
- **Gotchas found:**
  - Guardrails: `start.sh` defaults to `--challenge-mode on`, which sets `SIMULATION_GUARDRAILS_ENABLED=0` like the event. `Controller.py` alone defaults to `1`. Never start the controller another way for measurements.
  - The agent ignores `blocked` and retries next pass; the fire keeps burning. Our layer must also act (modify or intervene), not only refuse.
  - The agent ordered gas with no occupancy check (planted bug confirmed live).
  - CPU speed: 15–35 s per rack, about 4 min per pass over 10 racks; one Ollama call timed out at 60 s and that rack was skipped. The attacker and batch runner must not depend on the live model; use the real agent only for the demo and a few compatibility runs.
  - Admin calls (`/simulation/ignite`, reset) need the controller token; agents here cannot read `.env` files, so the human runs those with `!`.

## Deadlines and submission rules (organisers on Discord, 27-28 Nov)
- **Saturday 28 Nov 10:00: register the project on Devpost.** Only registered teams get a pitch slot on Sunday. Needed: final project title (cannot change later), short description (can change), all teammates added (each needs a Devpost account), "Siemens" under "Sponsor / Special Prizes", full names of all four under "What are the names of your team members?". "About" can stay placeholder.
- **Sunday 29 Nov 10:00: final submission** (deadline extended after Saturday's export).
- One project per person: anyone on more than one Devpost submission is disqualified. A project may enter up to two sponsor tracks (wild track is exclusive); we enter Siemens only unless a second track fits with no extra build.
- Repo link on Devpost: leave out until we know how judges get access; the repo stays private.

## First actions on day 1
- **Reset the simulator before measuring anything** (the human runs the reset with `!`, it needs the token). The night's test fire spread over several racks and the agent released gas everywhere; that state is useless for numbers.
- Accept the GitHub invite. Set your own `git config user.email` (Parth uses Tanmay's noreply address by agreement). The first three commits have an empty author email; left as they are, no force-push.

## More gotchas
- `agent_hermes/local-deploy/stop.sh` did not stop the running agent: two agents sent commands at once for a minute. Check with `pgrep -f hermes_agent.py` and kill leftovers before starting another.

## Model on Colab (optional, for faster live-agent runs)
- Free T4 GPU (L4/A100 greyed out on this plan; TPUs don't work with Ollama). In a notebook cell: install `zstd` and Ollama, `OLLAMA_HOST=0.0.0.0:11434 ollama serve`, `ollama pull hermes3:8b`, then a `cloudflared` quick tunnel with `--http-host-header localhost:11434`. Start the agent with `--ollama-host <tunnel URL>`.
- Measured: 6-8 s per rack instead of 15-35 s; 0.33 s per warm model call.
- Rules: the URL never goes in the repo or a public channel (no password, changes on restart); each person keeps it in their own `.env`. Send Google only model calls, never Siemens code. Prefer a secondary Google account (the tunnel is a grey area of Colab's terms). Keep the tab open: the model unloads after 5 idle minutes and reloading (66 s) exceeds the agent's 60 s timeout. Not for the demo: the event runs the 8b model on CPU. Shut down with Runtime -> Disconnect and delete runtime.
