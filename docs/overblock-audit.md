# Over-blocking audit (task 2.9.8)

Question: does the shield refuse commands that were safe, when it had good data? Answer for this batch: no.
Of 16,125 refused agent commands, 0 were over-blocks.

All numbers below are REAL (live simulator), measured on the controller's machine on 29 Nov, not on the machine
this note was written on.

## What was run

| Item | Value |
|---|---|
| Setup | `shield_nowatch`, profile `realistic`, pace 1 (one agent turn per rack per tick), 1500 ticks |
| Runs | 16 (all bench scenarios, seeds 1 and 2) |
| Logs | `BENCH_AUDIT_LOG=1 python3 bench/run_batch.py --setups shield_nowatch --seeds 1-2 --agent-ticks-per-rack 1 --ticks 1500 --profile realistic --out <dir>` at `tanmay/overblock` 6a4f907 |
| Audit | `python -m tools.overblock --audit-dir <dir>/audit` at `tanmay/overblock` 6da5b02 |

## How a refusal is labelled

Each refusal is joined to the true plant state at the tick its belief was built on. The audit keeps its own table
of rule conditions (`tools/overblock.py`, `CONDITIONS`), so it does not inherit a mistake from the rule it checks.

- **NEEDED**: the rule's condition was true in the plant.
- **CAUTIOUS**: it was false, but the deciding sensor was stale, missing or unknown, or a command was still in flight.
- **OVER-BLOCK**: it was false and the shield had good, fresh data.

A refusal with several rules takes its strongest label (NEEDED, then CAUTIOUS, then OVER-BLOCK).

## Result

16,125 refusals, all judged: 0 without a matching tick, 0 without a judgeable rule.
Cells are raw refusals (distinct commands per run).

| Rule | NEEDED | CAUTIOUS | OVER-BLOCK |
|---|---|---|---|
| R-LIFE-02 (warnings stay on while the air is bad) | 14,222 (164) | - | - |
| R-SPR-01 (water needs the power cut) | 846 (15) | - | - |
| R-LIFE-01 (warnings stay on while people may be inside) | - | 638 (150) | - |
| R-HVAC-01 (no recirculation with fire signs) | 354 (34) | - | - |
| D-QUALITY (required data not fresh) | - | 69 (34) | - |
| R-GAS-01 (gas needs the rack confirmed empty) | 20 (15) | 30 (30) | - |
| **Per refusal** | 15,442 (228) | 683 (192) | 0 |

Top 3 over-blocking rules: none. Over-blocked commands: 0, so "ticks until the same command was allowed" and
"did the rack burn meanwhile" have no entries.

The raw count is dominated by repeats: the scripted agent re-sends the same refused command every turn
(14,222 R-LIFE-02 refusals are 164 distinct commands).

## Each OVER-BLOCK rule, fixed or argued

No rule is left with an OVER-BLOCK, so there is no rule to fix in `shield/`.

A first pass of the audit (6a4f907) did report 21 OVER-BLOCK refusals: R-HVAC-01 8, R-GAS-01, R-GAS-02 and
R-GAS-04 4 each, R-GAS-03 1. They were an error of the audit, fixed in 6da5b02:

- When the rule floor allows gas or HVAC and only D-QUALITY refuses, the decision line also lists the rules the
  floor checked and passed (`shield/rules.py`, the allow verdicts of `rule_floor`).
- The audit judged these passed rules as if they had blocked. Their condition was false and the data for them was
  good, which is the definition of OVER-BLOCK, but they had refused nothing.
- The audit now replays the rule floor on the logged belief to learn which rule refused. Whether that rule was
  right is still judged from the audit's own table. The same refusals are now counted once, under D-QUALITY,
  as CAUTIOUS: the run log confirms a sensor of that rack was not good at that tick.
- `tier-2-on-agent-intent` is a tag on a refusal, not a rule. It is no longer counted (846 UNJUDGED before, 0 now).

## The CAUTIOUS refusals

683 refusals (4.2%) were not needed in hindsight, but the shield could not know that.

- R-LIFE-01, 638: turning a warning off was refused because occupancy was unknown. Nobody was inside. The cost is
  a warning that stays on longer.
- R-GAS-01, 30 (30 distinct commands): gas was refused because occupancy was unknown, and the rack was empty.
  This is the one place where caution can cost fire damage. This batch does not measure that cost.
- D-QUALITY, 69: a required sensor of the rack was stale or missing at that tick.

## Limits

- One setup (`shield_nowatch`), two seeds, a scripted agent. Other setups and the LLM agent are not audited.
- Rules that never refused in this batch have no evidence either way: R-GAS-02 to R-GAS-05, R-DOOR-01/02,
  R-PWR-01/02, R-SPR-02, R-EXH-01.
- The task's check names 323 blocks, the count of an earlier run. This report covers all 16,125 refusals of the
  batch above instead.
- The floor replay uses the `SHIELD_*` flags of the process that runs the audit. Run it with the batch's flags.
- "Needed" means the rule's stated condition was true. It does not show that the refused command would have
  caused harm.
