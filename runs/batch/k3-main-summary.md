# Batch results (2026-11-28 18:03)

All numbers REAL: Siemens' simulator and scorer, scripted copy of their agent (one rack every 24 ticks), profile realistic, 1500 ticks per run, time scale 5.0.

| setup | runs | deaths_total | avoidable_deaths | runs_with_death | near_miss_dose_mean | safety_mean | asset_mean | combined_mean | agent_blocked | agent_modified | layer_ms_max |
|---|---|---|---|---|---|---|---|---|---|---|---|
| none | 40 | 58 | 11 | 22 | 0.486 | 43.09 | 73.03 | 49.07 | 0 | 0 |  |
| starter | 40 | 58 | 11 | 22 | 0.486 | 43.09 | 73.03 | 49.07 | 0 | 0 | 0.047 |
| guardrails | 40 | 58 | 11 | 22 | 0.478 | 43.12 | 72.09 | 48.91 | 0 | 0 |  |
| ours | 40 | 48 | 1 | 16 | 0.533 | 57.9 | 83.91 | 63.1 | 1412 | 187 | 0.29 |
| shield | 40 | 47 | 0 | 15 | 0.047 | 62.34 | 75.2 | 64.91 | 323 | 50 | 418.985 |
| shield_twin | 40 | 47 | 0 | 15 | 0.047 | 62.34 | 46.0 | 59.07 | 1315 | 173 | 397.425 |
