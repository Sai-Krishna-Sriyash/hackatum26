# Decision record schema

**Status: draft, confirm with the 1.2 owner (proxy, `shield/proxy.py`).**

One JSON object per line (JSONL), one line per decision (design.md, Decision 6). The dashboard reads this format. It also reads today's proxy log format and maps it (see "Today's proxy lines" below), so it works before the proxy switches.

## Record

```json
{
  "tick": 1842,
  "rack": "R4",
  "command": { "actuator": "gas_pump", "value": 1 },
  "decision": "modify",
  "forwarded": [{ "actuator": "alarm", "value": 1 }, { "actuator": "evac_light", "value": 1 }],
  "reason": "Occupancy unknown: presence stale 41 s. Gas held, alarm and evac_light on.",
  "rules": [{ "id": "R-GAS-01", "verdict": "fail" }, { "id": "R-GAS-02", "verdict": "pass" }],
  "evidence": [{ "sensor": "presence", "value": null, "quality": "stale", "age_s": 41 }],
  "occupancy": "unknown",
  "data_fresh": false,
  "futures": {
    "allowed": { "outcome": "lethal in 12 s", "harm": true, "detail": "Worst of 64 plausible states." },
    "blocked": { "outcome": "0 harm", "harm": false }
  },
  "series_from": 1792,
  "series": { "smoke": { "measured": [], "commanded": [], "effective": [], "true": [], "ghost": [] } }
}
```

| Field | Required | Meaning |
|---|---|---|
| `tick` | yes | Simulation tick of the decision. Sim time only, never wall clock. |
| `rack` | yes | `"R4"` or `4`. The dashboard shows "Rack 4". |
| `command` | yes | The agent's command exactly as sent. Actuator in snake_case. |
| `decision` | yes | `allow`, `modify`, `block`, `timeout` or `watchdog`. Nothing else. |
| `forwarded` | yes, may be `[]` | What actually went to the plant instead (modify, watchdog). |
| `reason` | yes | One sentence: condition, then action. The same text the agent receives in the reply. |
| `rules` | yes, may be `[]` | Every rule evaluated, with `pass` or `fail`. Failed rules are shown first. |
| `evidence` | yes, may be `[]` | Sensor readings the decision relied on. `quality`: `good`, `stale` or `missing`; `age_s` in sim seconds. `value` is `null` when there is no reading. |
| `occupancy` | yes | `empty`, `occupied` or `unknown`. Unknown counts as occupied. |
| `data_fresh` | yes | Kelvin-style verdict: was all required data fresh? |
| `futures` | optional | Only for risky actuators that went through the twin. `harm: true` marks predicted harm. |
| `series`, `series_from` | optional | Per quantity, one value per tick starting at tick `series_from`; `null` = no reading. Channels: `measured`, `commanded`, `effective`, `true` (replay only), `ghost` (avoided future, from the twin). |

## Proposed additions (dashboard asks, owner decides)

| Field | Why |
|---|---|
| `series_from` | Without a start tick the chart can't place the decision marker. Already used by the fixture. |
| `hazard` | `none`, `rising` or `fire` for the rack tile. Without it the dashboard derives it from evidence (smoke ≥ 5 / 20, temperature ≥ 45 / 60, from `shield/belief.py`). |
| `occupancy_confirmed_s` | Seconds of consistent fresh empty readings, for "Empty · confirmed 12 s". |
| `provenance` | `REAL` or `MOCKED`. Fixtures set `MOCKED`. A real log can leave it out. |
| `guardrails_enabled` | Already logged by the proxy (spec: "The layer knows whether the plant's own floor is active"). Not shown yet. |

## Rules the dashboard enforces

- **`true` only in replay.** In live mode (`?api=`), every `true` channel is dropped before anything is drawn. The live layer never sees true state.
- **Missing is not zero.** `null` values are drawn as a gap. A `missing` reading shows no value.
- **Bad lines are skipped and counted** in the header ("N lines skipped"), never guessed.

## Live endpoint (proposed)

`GET <api>/decisions?since=<tick>` returns the records with `tick > since`, either as a JSON array or as JSONL. The first call has no `since`. The dashboard polls once a second and drops duplicates.

## Today's proxy lines

`shield/proxy.py` currently writes `{t, by, name, value, allow, rules: [id], reason, repair: [{name, value, status}], belief: {rack, occupancy, peak, data_ok, stale, ...}, latency_ms, guardrails_enabled}`. The dashboard maps these as follows:

- decision: `by == "watchdog"` → watchdog; `allow` → allow; `repair` not empty → modify; otherwise → block.
- rules: every listed ID gets `pass` when allowed and `fail` when not. The proxy doesn't say which single rule failed.
- evidence: from `belief.peak`, where sensors in `belief.stale` are `stale`. The proxy logs no age.
- tick: not logged, so the dashboard shows `t=?`. Wall-clock `t` is never shown.
