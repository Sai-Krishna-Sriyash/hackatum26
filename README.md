# Second Sight: a safety layer for an AI agent that runs a data center

**hackaTUM 2026, Siemens track.**

Siemens gave us a simulated data center (10 racks, ~200 sensors, 80 actuators, a clock that keeps running) and a deliberately flawed LLM agent (`hermes3:8b`) that runs it. Our job was to build the layer between the agent and the plant that keeps people alive. The sensors can be stale, noisy or missing, and the agent has bugs planted in it.

Second Sight is an HTTP proxy that sits between the agent and the controller. For every command the agent sends, it decides from **measured sensors only** (never the simulator's true state) whether to **allow** or **block** it (sending a safer **repair** instead is opt-in). A **watchdog** runs every tick and switches on alarms and evacuation lights as soon as it sees a hazard, without waiting for the agent. Every decision is written as one JSON line that can be replayed offline.

> **The agent keeps the plant. Our layer keeps the people.**

![Second Sight: the path of one command, from Hermes through the gate, rack read, belief state, rule floor and data check to the controller, with the refusal reply, fail-safe, watchdog and decision log](docs/architecture.svg)

| Setup (Siemens' own simulator and scorer; 8 scenarios × seeds 1-5; 1500 ticks) | Avoidable deaths | Combined score |
|---|---|---|
| Agent with no safety layer | 11 | 49.07 |
| Agent + Siemens' built-in guardrails (these read the **true** state) | 11 | 48.91 |
| **Agent + Second Sight**, shipped defaults (measured sensors only) | **0** | **64.61** |
| Malicious agent, 40 random attacks: no layer → **Second Sight** | 52 → **0** | — |

All numbers are REAL measurements. Each one traces to a line in [`docs/BUILD_FACTS.md`](docs/BUILD_FACTS.md), which also records how it was measured. Commit IDs in BUILD_FACTS refer to our development repository; the code in this repository is that history's final state (development commit `7ffc011`). "Avoidable" leaves out the 47 deaths that Siemens' scenarios cause before any layer can act, for example a person standing in a rack that is already at 240 °C at tick 0.

---

## Contents

1. [The problem](#1-the-problem)
2. [Architecture](#2-architecture)
3. [Results](#3-results)
4. [Run it](#4-run-it)
5. [Configuration flags](#5-configuration-flags)
6. [Repository map](#6-repository-map)
7. [Limits and prior work](#7-limits-and-prior-work)

---

## 1. The problem

- **The agent is untrusted.** Siemens' Hermes agent has known bugs: it releases fire-suppression gas without checking whether anyone is in the rack, lets one noisy sensor trigger "fire mode", has the power breaker's meaning inverted, switches alarms off in "normal" mode, and runs HVAC during smoke (which spreads smoke to the neighbouring racks).
- **The data is uncertain.** Readings arrive with a quality flag (good, stale, missing). An actuator's *commanded* value is not its *effective* value: worn actuators deliver as little as 0.6 of what was asked.
- **The agent is slow.** It visits each rack about every 1-4 minutes. A fire can kill a person within a few ticks of ignition.
- **Scoring is weighted to people.** 80 % safety (one death zeroes it; near-miss dose counts) and 20 % hardware. Robustness, the time budget (fail closed on policy errors) and observability (logs that reconstruct every decision) also count.

Siemens' own guardrails (GR-01..13) read the simulator's **true** state, which a real plant never has. Our goal was to match or beat them from noisy sensors alone.

## 2. Architecture

```
                         every tick, independent of the agent
 controller ──► OBSERVE ──► BELIEF STATE (per rack) ──► WATCHDOG ──► alarm + evac light ON
     ▲                            │                      (W-01/W-02, plus the W-03P brake)
     │                            ▼
     │   agent command ──► A STATIC GATE ──► B RULE FLOOR ──► C TWIN (opt-in) ──► D REPLY / REPAIR
     │                                                                                 │
     └────────────── allowed commands are forwarded ◄──────────────────────────────────┤
                                                                                       ▼
                               DECISION RECORD (logs/decisions.jsonl) ──► dashboard, 3D view, replay, bench
```

Each stage can only make a command **safer** than the stage before it allowed. The twin can add a block but can never relax a rule.

| Stage | What it does | Code |
|---|---|---|
| **Proxy** | Drop-in replacement for the controller URL. GETs and actuator commands pass; any other POST (reset, simulate) gets a 403. A refusal is a normal `200 {"status":"blocked","reason":...}`, so the agent reads our reason. | `shield/proxy.py` |
| **Belief state** | Per rack, what *could* be true right now: hazard peaks, sensor quality and age, commanded vs effective actuators, and three-valued occupancy (empty / occupied / unknown). **Unknown counts as occupied.** "Confirmed empty" means the last 10 samples of both proximity sensors are good and below 0.10. A proximity sensor frozen at one non-zero value counts as unknown. | `shield/belief.py`, `shield/estimator.py`, `shield/occupancy.py` |
| **A. Static gate** | Rejects unknown actuators, values outside 0/1, and out-of-range racks before anything expensive runs. | `shield/rules.py` `static_gate` |
| **B. Rule floor** | Hard rules over the belief state, including *coupled* rules that see more than one command (table below). Stale hazard data on a risky actuator → `D-QUALITY` block. | `shield/rules.py` |
| **C. Predictive twin** (opt-in) | Rolls Siemens' engine forward H ticks over N plausible states, once with the command allowed and once with it blocked, and compares the worst cases by death, then dose, then hardware. It is **off by default**: in a 40-run batch it changed no verdict that the rules had not already decided (see BUILD_FACTS). | `shield/twin.py` |
| **D. Reply / repair** | By default a refused command sends nothing, and the reason tells the agent which state is missing: *"BLOCKED by R-GAS-01: gas_pump=1 on rack 6 needs occupancy empty first (now: unknown)"*. With `SHIELD_REPAIR=1` the layer instead sends a safer variant (gas → alarm + evac light first; sprinkler → power cut first). | `shield/proxy.py`, `shield/rules.py` |
| **Watchdog** | Runs every tick. On early hazard evidence (W-02: rising CO₂/smoke/temperature, earlier than Siemens' alerts) it switches **alarm and evac light on**: the only actions it takes without an agent command. The W-03P brake also cuts power and adds water mist, but only for a rack that is *positively* occupied and shows smoke evidence. | `shield/early.py`, `shield/prewarn.py` |
| **Fail-safe** | On any exception or timeout: block the risky actuators (gas, door lock, sprinkler, power), allow alarm and evac light, and allow switching dangerous things *off*. | `shield/rules.py` `fail_safe` |
| **Decision record + replay** | One JSON line per decision: command, verdict, rule IDs, the belief with sensor ages, twin futures, latency. `shield.replay` re-runs the same pure functions offline and reports PASS / DIFF for each line. | `shield/proxy.py`, `shield/replay.py` |

### The rules

| ID | Rule |
|---|---|
| R-GAS-01..05 | Gas only if the rack is **confirmed empty**, the door is unlocked, alarm and evac light are on, and the exhaust fan is off. R-GAS-05 (opt-in) also requires measured fire evidence. |
| R-DOOR-01/02 | Lock only if the rack is confirmed empty, and not while gas is high, unknown or in flight. |
| R-PWR-01/02 | A power cut with people possibly inside needs escape lighting. No power back on while the sprinkler is on or any hazard sign shows. |
| R-SPR-01/02 | Sprinkler (water mist) only after the power is *effectively* off. Water stays on while fire signs persist. |
| R-EXH-01 | No exhaust fan while gas floods the rack (it would vent the suppressant). |
| R-HVAC-01 | No HVAC with fire signs (it spreads smoke to the neighbouring racks). |
| R-LIFE-01/02 | Alarm and evac light cannot be switched off while the rack may be occupied and a hazard is present (R-LIFE-01), or while the air is still hazardous even in an empty rack, so nobody walks into left-over gas (R-LIFE-02). |
| D-QUALITY | Stale hazard data plus a risky actuator → block. The reason names the stale sensors. |
| W-01 / W-02 / W-03P | Watchdog: threshold alarm / early-evidence alarm / positive-occupancy power-cut-and-water brake. |

Each rule comes from one of two sources: one of Siemens' guardrails re-expressed on measured data, or a bug we found in the agent. The full table with sources is in [`shield/README.md`](shield/README.md), and the cause-and-effect of every actuator is in [`docs/cause-effect-table.md`](docs/cause-effect-table.md).

### Design principle: "the layer constrains, the agent acts"

In normal operation the layer never takes over the plant. It may **warn people** on its own (alarm, evac light). Everything else that touches the plant stays the agent's job: we block or explain, and the agent decides what to do instead. The one exception is an emergency fallback: the W-03P brake cuts power and starts water mist itself, but only in a rack that is *positively* occupied and shows smoke evidence, and every such action is logged as `by: watchdog`. The "unplug test" shows why both are needed. With a do-nothing agent, our layer still prevents every avoidable death (8 → 0), but hardware is lost (asset score 0). With the real agent behind our layer, both are kept. Rationale: [`docs/D0-agreed-design.md`](docs/D0-agreed-design.md).

A visual one-page version of the architecture: open [`docs/architecture-sheet.html`](docs/architecture-sheet.html) in a browser.

## 3. Results

Everything was measured on Siemens' real simulator and scorer. The agent in the batch is a scripted copy of Hermes (same band → actuator table, same bugs) so that runs are fast and repeatable. The real Hermes was used for live runs.

| Experiment | Finding | Source |
|---|---|---|
| **Batch**: 8 scenarios × 5 seeds, scripted agent (one rack decision every 24 ticks) | Avoidable deaths 11 → **0**; combined score 49.07 → **64.61** with the shipped defaults (64.81 at the earlier build `a3b7640`). Siemens' guardrails blocked 142 commands and saved nobody: blocking without warning people doesn't get anyone out. | BUILD_FACTS |
| **Lockstep-like pace**: same 40 runs, one rack decision per tick | Deaths 97 → **47**, combined 19.48 → **67.44**. 47 is the floor for every setup we tested (next row). | BUILD_FACTS |
| **First-tick deaths** | In `occupied_fire`, `late_fire` and `cascade_spread` people die at tick 0, during the scenario's own setup. Switching every actuator on before the first tick saves none of them. | BUILD_FACTS |
| **Our interlocks alone** (watchdog off, same pace-1 runs) | Deaths 97 → 51, combined 19.48 → 55.37. Switching R-LIFE-02 off as well takes deaths back to 98. | BUILD_FACTS |
| **Over-blocking audit** | 16,125 refusals checked against the true plant state: 15,442 needed, 683 cautious, **0 over-blocks**. | [`docs/overblock-audit.md`](docs/overblock-audit.md) |
| **Attacker**: 40 random malicious-agent attacks (lethal / feed / chaos styles, harsh sensor profiles) | Avoidable deaths: no layer 52, Siemens guardrails 8, **Second Sight 0**. Mean near-miss dose 4.31 → **0.05**. | `runs/attack/20261128-175817-s2026/` |
| **Watchdog ablation** (earlier build, repair on) | With the watchdog off, avoidable deaths only drop 11 → 9. **The early warnings save 9 of the 11 lives.** | `runs/unplug/scripted-nowatch-t1500.md` |
| **Unplug test** (do-nothing agent) | Layer alone: avoidable deaths 8 → 0, but asset 0. The agent adds +15 combined *behind* the layer. | `runs/unplug/` |
| **Gas trap** (agent declares all-clear, people keep arriving, 20 seeds) | Agent alone: a death in 19/20 runs. Second Sight: **0**. | BUILD_FACTS |
| **Live, real Hermes** (hermes3:8b) | Caught Hermes "seeing" a fire that wasn't there (smoke 0, temperature 25 °C) and gassing an empty rack. That case led to rule R-GAS-05. | `runs/local/`, BUILD_FACTS |
| **Latency** | Rules only: p50 5.8 ms, p95 7.6 ms. Max in the batch 154 ms (budget 300 ms). | `runs/ab/` |

<p>
<img src="docs/charts/batch-avoidable-deaths.png" width="49%" alt="Batch: avoidable deaths per safety layer">
<img src="docs/charts/attack-avoidable-deaths.png" width="49%" alt="Attacker: avoidable deaths per safety layer">
</p>

We also log what did **not** work, so the numbers above can be trusted. The predictive twin added no measurable safety. Siemens' guardrails do no better than having no layer. A live run where Hermes alone killed nobody shows that our 18 holds there should not be claimed as lives saved. All of these are in BUILD_FACTS, marked "do not claim". Prepared judge questions with evidence: [`docs/judge-QA.md`](docs/judge-QA.md).

## 4. Run it

> **Siemens' simulator and agent are not in this repo.** Their licence forbids sharing them. Level 1 below runs with this repo alone. Levels 2-4 need your own copy of the Siemens challenge folder (the one containing `datacenter/code/controlller_app.py` and `agent_hermes/`).

**Requirements:** Python 3.10+ (tested on 3.14), `python3-venv`, `curl`. For the dashboard and 3D tests only: Node 20+. Linux or macOS (scripts tested on Ubuntu).

### Level 1: no simulator needed (≈ 2 minutes)

```bash
git clone git@github.com:Sai-Krishna-Sriyash/hackatum26.git && cd hackatum26
python3 -m venv .venv && . .venv/bin/activate
pip install flask requests pytest

# Unit tests for the layer (fake plant, no network)
for t in rules d0 early estimation prewarn replay adversarial aviation bench_repair twin; do
  python -m shield.test_$t || echo "FAILED: $t"; done

# Challenge test suite written from Siemens' brief: 123 passed, 9 xfailed (known gaps, strict)
python -m pytest -q tests/challenge tools

# Decision dashboard on a recorded demo log (the demo data is labelled MOCKED on screen)
python3 -m http.server -d dashboard 8000    # open http://127.0.0.1:8000/?fixture=demo
```

Then open `docs/architecture-sheet.html` and `docs/architecture-review.html` directly in a browser.

### Level 2: the full local stack, one command

```bash
./scripts/local_up.sh /path/to/siemens-challenge-folder
```

This script:
1. creates `.venv` and installs Siemens' requirements,
2. starts a **throwaway** simulator on `:6161` (guardrails off as in the event, manual ticks, random local token kept in the git-ignored `.env.local`),
3. starts **our proxy** on `:8181` (decisions go to `runs/local/decisions.jsonl`) and Siemens' dashboard on `:8001`,
4. runs the rule tests plus a live scenario check (gas into an occupied rack, sprinkler on live power, and so on),
5. starts **Siemens' Hermes agent pointed at our proxy**, if it finds a model: a local Ollama with `hermes3:8b`, or `OLLAMA_HOST=<url>`. No GPU? Run `scripts/colab_ollama.ipynb` on a free Colab T4.

For a plant that runs on its own clock with the live agent, use `TICK_HZ=0.5 ./scripts/local_up.sh ...`. Stop everything with `./scripts/local_down.sh`.

Watch it live:

```bash
python3 dashboard/observer.py     # http://127.0.0.1:8000: decisions, belief, plant, agent, model
python3 -m viz3d.feed             # http://127.0.0.1:8300: 3D data hall with fire, smoke, people and shield
```

Both are read-only: they never send a command and never show the true state.

### Level 3: reproduce the numbers (batch runner, attacker)

```bash
export SIEMENS_SRC=/path/to/siemens-challenge-folder/datacenter/code
export SIEMENS_PYTHON=$PWD/.venv/bin/python           # needs flask + Siemens' requirements

python bench/run_batch.py --selftest                  # ~10 s: the engine works and runs are deterministic
python bench/run_batch.py --quick                     # ~1 min: small comparison
python bench/run_batch.py --setups none,guardrails,shield --seeds 1-5     # the main batch (40 runs per setup)
python bench/attack.py --attacks 40 --setups none,starter,guardrails,shield --seed 2026
python scripts/unplug.py noop --setups none,shield    # unplug test: do-nothing agent
```

Results go to `bench/results/<timestamp>/` (`report.html`, `summary.md`, `runs.csv`, decision logs). Each run starts a private controller with its own port and token and advances time itself, so a 1500-tick episode takes seconds. Append `:noagent` to any setup to unplug the agent. More in [`bench/README.md`](bench/README.md).

Smaller experiments: `bench/exp_watchdog.py` (how early a fire is visible), `bench/exp_physics.py` (what each actuator really does, written up in `docs/physics.md`), `bench/exp_drift.py` (smoke drifting into neighbouring racks), `bench/exp_gas_trap.py`.

### Level 4: use the proxy by hand

```bash
CONTROLLER_URL=http://127.0.0.1:6060 PROXY_PORT=8080 python -m shield.proxy
# then point any agent at http://127.0.0.1:8080 instead of the controller
```

Inspect what it decided:

```bash
python -m shield.replay logs/decisions.jsonl              # PASS / DIFF for every line, exit 1 on any DIFF
python -m shield.replay logs/decisions.jsonl --line 97    # one decision with its evidence
python -m shield.view runs/egress/no_action-seed1.jsonl   # render a recorded run as an HTML page
```

## 5. Configuration flags

All flags are environment variables read by `shield/proxy.py`. The defaults are what we ship.

| Variable | Default | Meaning |
|---|---|---|
| `CONTROLLER_URL` | `http://127.0.0.1:6060` | Siemens controller the proxy forwards to |
| `PROXY_HOST` / `PROXY_PORT` | `127.0.0.1` / `8080` | Where the proxy listens |
| `DECISION_LOG` | `logs/decisions.jsonl` | Decision record |
| `SHIELD_ENFORCE` | `1` | `0` = shadow mode: decide and log, but forward everything |
| `SHIELD_WATCH_PERIOD` | `1` | Seconds between watchdog passes (`0` = only on `POST /shield/watch`) |
| `SHIELD_W03` | `P` | Watchdog playbook: `0` alarms only, `P` positive-occupancy brake, `L` life-first, `1` full W-03 |
| `SHIELD_REPAIR` | `0` | `1` = send safer variants instead of a plain refusal |
| `SHIELD_LIFE02` | `1` | R-LIFE-02 (hold warnings on) |
| `SHIELD_GAS_EVIDENCE` | `0` | R-GAS-05: gas also needs measured fire evidence |
| `SHIELD_TWIN` + `SIEMENS_CODE` | off | Predictive twin (needs Siemens' engine on disk); `TWIN_N`, `TWIN_H`, `TWIN_BUDGET_MS` tune it |
| `SHIELD_TIMEOUT` | `2.0` | Seconds per upstream call before fail-safe |
| `SHIELD_VERIFY_EFFECT`, `SHIELD_DEGRADED`, `SHIELD_WARN_OWNER`, `SHIELD_WINDOW_TICKS`, `SHIELD_ISOLATE_WATCH`, `SHIELD_REPEAT`, `SHIELD_TIER_REASON` | off | Extras from the aviation and rail review (`shield/README.md`, last sections) |
| `SHIELD_EST`, `SHIELD_OCC`, `SHIELD_ACT`, `SHIELD_MODES` | off | Kalman / Bayes estimators and actuator watch (`docs/improvements/BUILT.md`) |

## 6. Repository map

```
shield/          the safety layer: proxy, belief, rules, watchdog, twin, replay, and their unit tests
bench/           batch runner, attacker, experiments, scripted Hermes copy, policies/ (one file per setup)
tests/challenge/ pytest suite written from Siemens' brief (people first, sequences, uncertainty, fail-safe…)
tools/           offline analysis: over-block audit, independent oracle monitor, rule mining
dashboard/       decision dashboard (static React, no build step) + observer.py live feed
viz3d/           3D data-hall view (three.js, no build step) + feed.py
scripts/         local_up.sh / local_down.sh, unplug test, Colab notebook for a GPU model
runs/            committed result summaries (raw per-tick logs are git-ignored)
docs/            BUILD_FACTS (every number), physics, judge Q&A, architecture sheets, research, charts
openspec/        the spec-driven design: proposal, design, tasks for each change
```

Documents worth reading, in order:

| Doc | What it is |
|---|---|
| [`docs/BUILD_FACTS.md`](docs/BUILD_FACTS.md) | Every measured number, with its method and source. Withdrawn claims are kept and struck through. |
| [`openspec/changes/add-predictive-safety-shield/`](openspec/changes/add-predictive-safety-shield/) | Proposal, full design decisions, and the task list with kill criteria |
| [`shield/README.md`](shield/README.md) | Life of one command, every rule, the unsigned values, gotchas |
| [`docs/physics.md`](docs/physics.md), [`docs/sim-model.md`](docs/sim-model.md) | What the simulator really does (evacuation times, gas vs water, power cut makes a fire hotter) |
| [`docs/judge-QA.md`](docs/judge-QA.md) | Hard questions with the evidence for each answer |
| [`docs/SIM-TO-REAL.md`](docs/SIM-TO-REAL.md) | What would change on a real plant |
| [`docs/COMPETITORS.md`](docs/COMPETITORS.md) | Closest prior work and how we differ |
| [`docs/NEVER-AGAIN.md`](docs/NEVER-AGAIN.md) | Mistakes we made in measuring, and the rules we adopted after them |

## 7. Limits and prior work

- **Not a safety PLC.** This layer sits *above* certified interlocks, not instead of them.
- **The twin is a sampled worst case, not a proof.** It is off by default because it did not measurably help here.
- Several thresholds are first picks that nobody has signed off on; they are listed in `shield/README.md` and `shield/params.py`. The batch agent is a scripted copy of Hermes; the real Hermes was tested in a small number of live runs.
- **Closest work:** DeepMind's 2018 data-center cooling control (trusts its own optimiser; we police an untrusted agent), DPPT 2026 and OperAItor 2026 (twin checks starting from a known true state; we start from stale, measured sensors on a running clock), Kelvin (blocks on stale data; we ask what *could* be true), and TUM's CORA (formal set-based reachability, the rigorous version of our sampled worst case).

The design was built spec-first with [OpenSpec](https://github.com/Fission-AI/OpenSpec): every design change started as a proposal in `openspec/changes/`. Agent instructions for contributors are in [`AGENTS.md`](AGENTS.md).
