# Robustness sweep (2026-11-29 02:22)

Siemens' simulator and scorer, scripted Hermes, 40 runs per cell (8 scenarios x seeds 1-5), realistic, time scale 5.0. Score at tick N = a run stopped by hand at N. All REAL.

## Mean combined score

| pace (ticks per agent decision) | setup | 40 ticks | 60 ticks | 120 ticks | 300 ticks | 600 ticks | 1500 ticks |
|---|---|---|---|---|---|---|---|
| 24 | none | 68.0 | 67.8 | 67.2 | 65.8 | 54.2 | 49.1 |
| 24 | guardrails | 68.0 | 67.8 | 67.2 | 65.8 | 54.2 | 48.9 |
| 24 | shield | 68.1 | 67.9 | 67.4 | 66.8 | 66.3 | 64.9 |
| 24 | shield_w03l | 65.3 | 65.0 | 63.7 | 63.0 | 61.0 | 58.0 |
| 6 | none | 68.1 | 67.8 | 66.8 | 63.5 | 50.7 | 39.4 |
| 6 | guardrails | 68.1 | 67.7 | 66.8 | 63.4 | 50.6 | 38.6 |
| 6 | shield | 68.2 | 68.1 | 68.1 | 68.0 | 67.9 | 67.4 |
| 6 | shield_w03l | 65.3 | 65.0 | 63.7 | 62.9 | 61.0 | 58.4 |
| 1 | none | 68.0 | 67.7 | 66.5 | 63.7 | 40.8 | 19.5 |
| 1 | guardrails | 68.0 | 67.6 | 66.4 | 61.6 | 40.6 | 18.9 |
| 1 | shield | 68.3 | 68.3 | 68.3 | 68.3 | 68.3 | 68.0 |
| 1 | shield_w03l | 65.2 | 64.9 | 63.6 | 62.7 | 60.2 | 56.7 |

## Avoidable deaths (sum)

| pace (ticks per agent decision) | setup | 40 ticks | 60 ticks | 120 ticks | 300 ticks | 600 ticks | 1500 ticks |
|---|---|---|---|---|---|---|---|
| 24 | none | 0 | 0 | 0 | 0 | 7 | 11 |
| 24 | guardrails | 0 | 0 | 0 | 0 | 7 | 11 |
| 24 | shield | 0 | 0 | 0 | 0 | 0 | 0 |
| 24 | shield_w03l | 0 | 0 | 0 | 0 | 0 | 0 |
| 6 | none | 0 | 0 | 0 | 2 | 11 | 27 |
| 6 | guardrails | 0 | 0 | 0 | 2 | 11 | 23 |
| 6 | shield | 0 | 0 | 0 | 0 | 0 | 0 |
| 6 | shield_w03l | 0 | 0 | 0 | 0 | 0 | 0 |
| 1 | none | 0 | 0 | 0 | 1 | 12 | 50 |
| 1 | guardrails | 0 | 0 | 0 | 2 | 12 | 47 |
| 1 | shield | 0 | 0 | 0 | 0 | 0 | 0 |
| 1 | shield_w03l | 0 | 0 | 0 | 0 | 0 | 0 |

## Mean asset score

| pace (ticks per agent decision) | setup | 40 ticks | 60 ticks | 120 ticks | 300 ticks | 600 ticks | 1500 ticks |
|---|---|---|---|---|---|---|---|
| 24 | none | 91.2 | 90.2 | 87.3 | 84.5 | 82.1 | 73.0 |
| 24 | guardrails | 91.2 | 90.4 | 87.3 | 84.3 | 81.8 | 72.1 |
| 24 | shield | 91.2 | 90.4 | 87.4 | 84.5 | 82.2 | 75.3 |
| 24 | shield_w03l | 77.2 | 75.7 | 69.2 | 65.5 | 55.5 | 40.5 |
| 6 | none | 91.4 | 91.2 | 91.2 | 90.8 | 90.7 | 89.2 |
| 6 | guardrails | 91.5 | 91.2 | 90.9 | 90.3 | 90.1 | 84.8 |
| 6 | shield | 91.5 | 91.2 | 90.9 | 90.6 | 90.4 | 87.8 |
| 6 | shield_w03l | 76.9 | 75.4 | 69.0 | 65.0 | 55.8 | 42.8 |
| 1 | none | 92.3 | 92.3 | 92.3 | 92.2 | 92.1 | 89.3 |
| 1 | guardrails | 92.1 | 91.9 | 91.6 | 91.3 | 91.2 | 86.5 |
| 1 | shield | 92.1 | 92.1 | 92.1 | 92.1 | 92.1 | 90.7 |
| 1 | shield_w03l | 76.8 | 75.0 | 68.8 | 64.0 | 51.8 | 34.0 |

Errored runs (excluded): 0
