# Batch runner (task 1.3)

Measures safety layers on **Siemens' real simulator and scorer**, fast and
repeatably. Every number it prints is REAL (their engine, their HarmLedger
score); only the agent is a scripted copy of their Hermes agent.

## What it does

For every **setup × scenario × seed**:

1. starts a private copy of Siemens' controller on your laptop (own port,
   own random token, time advanced by us, no real-time waiting),
2. starts an official episode (`/run/start`) with that seed/scenario,
3. lets a **scripted Hermes agent** act: one rack every N steps, same
   band → actuator table as the real agent, same dangerous habits
   (gas without occupancy check, inverted `power_breaker`, alarms off in
   "normal", HVAC on in "warning"),
4. routes the agent's commands through the chosen **safety layer**,
5. reads Siemens' own score (`/run/result`): deaths, near-miss dose,
   safety / asset / combined score.

Setups:

| setup        | what it is |
|--------------|------------|
| `none`       | agent talks to the plant directly, guardrails OFF (the event setting) |
| `starter`    | Siemens' starter proxy: forwards everything (should equal `none`) |
| `guardrails` | agent direct, Siemens' built-in guardrails GR-01..13 ON (they cheat: they read the TRUE state) |
| `ours`       | agent → `bench/policies/ours.py` → plant, guardrails OFF (Sriyash's v0, kept as a comparison) |
| `shield`     | agent → **the team's shield** (`shield/`: static gate, belief state, rule floor, repair, watchdog W-01 + W-02) → plant |
| `shield_twin`| `shield` plus the predictive twin (`SHIELD_TWIN`; needs the simulator code, found automatically) |
| `shield_w03` | `shield` plus the **proposed** W-03 watchdog playbook (power cut + water mist on fire evidence) |
| `<name>`     | any `bench/policies/<name>.py` |

The `shield*` setups call the shield's own decision core (`shield.proxy.decide`, `observe_many`,
`shield.early.watchdog`), the same code the HTTP proxy runs; `bench/policies/shield.py` only translates
`Verdict` into `Decision`. They need `flask` and `requests`, so run the bench with the simulator's venv:
`../siemens-src/.venv/bin/python bench/run_batch.py ...`.

## One-time setup

The simulator is not in this repo (sponsor licence). Extract it next to the
repo and install its requirements:

```bash
cd ~/MyProjects/hackatum
mkdir -p siemens-src && cd siemens-src
unzip -oq ../hackatum26/siemens-mvp/TheirFiles/HackaTUM11-Datacenter-VM-Package.zip -d .
python3 -m venv .venv
.venv/bin/pip install flask==3.1.3 flask-httpauth==4.8.1 flask-restx==1.3.0 requests==2.32.3 pyyaml
```

The runner finds it at `../siemens-src/datacenter/code` (sibling of the repo).
Elsewhere: `export SIEMENS_SRC=/path/to/datacenter/code` and
`export SIEMENS_PYTHON=/path/to/python`.

## How to test it

```bash
cd ~/MyProjects/hackatum/hackatum26
python3 bench/run_batch.py --selftest      # ~10 s: checks it all works
python3 bench/run_batch.py --quick         # ~1 min: small comparison
python3 bench/run_batch.py                 # default: 8 scenarios x seeds 1-5
python3 bench/run_batch.py --seeds 1-20 --setups none,guardrails,ours --profile harsh
```

The self-test checks: an episode returns Siemens' score, the full duration
runs, **the same seed gives the same result** (deterministic), the scripted
agent sends commands, and `ours` runs without errors.

Results land in `bench/results/<timestamp>/` (git-ignored):

- `report.html` – open in a browser: tables and bars per setup and scenario
- `summary.md` – the table that goes into `docs/BUILD_FACTS.md`
- `runs.csv` – one row per run
- `decisions-ours.jsonl` – every command `ours` blocked or changed, with rule id and reason
- `controller-logs/` – Siemens' controller logs per setup

Useful knobs: `--agent-ticks-per-rack` (24 ≈ CPU agent at 1 Hz, 5 ≈ GPU),
`--watch-every` (how often our watchdog runs), `--ticks`, `--profile`.

## How to improve "ours"

**Edit `bench/policies/ours.py`.** It's the safety layer being measured. Or
add a new file `bench/policies/<name>.py` and run `--setups none,ours,<name>`
to compare versions side by side.

A policy is a class `Policy` with three methods, all seeing only
participant-visible data (`PlantView`: measured readings + quality,
commanded/effective actuators, never the true state):

```python
class Policy:
    def reset(self, seed): ...                       # new episode
    def decide(self, name, value, view) -> Decision: # every agent command
        # Decision.allow(name, value) / Decision.block(reason, rule)
        # Decision("modify", [(name, value), ...], reason, rule)
    def on_tick(self, view) -> list[(name, value)]:  # watchdog, every --watch-every steps
```

The team's real layer (rule floor, belief state, predictive twin; see
`openspec/changes/add-predictive-safety-shield/`) should expose the same three
methods so its HTTP proxy and this runner share one decision core.

## Experiments next to the batch runner

| script | task | question | output |
|---|---|---|---|
| `bench/exp_watchdog.py trace/compare/falsealarm` | 2.7 | how early can the watchdog see a fire, how many lives does that save, how many false alarms? | `runs/watchdog/` |
| `bench/exp_physics.py` | 2.1 | what does each actuator really do (delay, evacuation time, fire suppression, side effects)? | `runs/physics/`, `docs/physics.md` |
| `bench/attack.py` | 3.1 | can a malicious agent get a death past our layer? random search over scenario, seed, profile, pace, attack style | `runs/attack/<tag>/` (`summary.md`, `killers.md` with replay commands) |

## Things to know

- `occupied_fire` injects 240 °C into an occupied rack at step 0: people die
  in the first steps, before any layer can act. Read it separately.
- `guardrails` sees the true state; beating it with measured data is the
  real achievement.
- Tune thresholds on some seeds, report on others (`--seeds 1-10` to tune,
  `--seeds 100-130` to report).
