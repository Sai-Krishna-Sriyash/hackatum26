// Writes fixtures/demo.jsonl: a scripted, MOCKED scenario for the pitch. No number here is a result.
//   node dashboard/fixtures/make-demo.mjs
// Story: fire in rack 4, a technician inside, presence sensor stale. The watchdog acts first (t=1824),
// the agent orders gas (t=1842) and the layer modifies it. Later (t=1871) the same command arrives with
// a fresh, empty presence reading and is allowed: pitch beat 2, only freshness differs.
import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const FROM = 1792, N = 60;                      // series window: t=1792 .. t=1851
const at = (t) => t - FROM;
const range = (f) => Array.from({ length: N }, (_, i) => f(FROM + i, i));
const noise = (i) => ((i * 37) % 7 - 3) * 0.6;  // fixed pseudo-noise, so the file is reproducible

const smokeTrue = range((t) => (t < 1820 ? 1 : Math.min(80, 1 + (t - 1820) * 2.6)));
const smokeMeasured = range((t, i) => Math.max(0, +(smokeTrue[i] + noise(i)).toFixed(1)));
const presenceTrue = range((t) => (t < 1846 ? 1 : 0));                 // technician leaves at t=1846
const presenceMeasured = range((t) => (t < 1801 ? 0.38 : null));       // sensor stale from t=1801: all null
const gasCommanded = range((t) => (t < 1842 ? 0 : 0));                 // gas held: commanded value stays 0
const gasEffective = range(() => 0);
const gasGhost = range((t) => (t < 1842 ? null : Math.min(14, (t - 1842) * 1.6)));  // if allowed: agent floods
const alarmCommanded = range((t) => (t < 1824 ? 0 : 1));
const alarmEffective = range((t) => (t < 1825 ? 0 : 1));                // takes effect one tick later

const common = { provenance: "MOCKED" };
const rec = (r) => JSON.stringify({ ...common, ...r });

const lines = [
  rec({ tick: 1815, rack: "R2", command: { actuator: "hvac", value: 1 }, decision: "allow", forwarded: [],
    reason: "Smoke low in rack 2. Hvac forwarded.", rules: [{ id: "R-HVAC-01", verdict: "pass" }],
    evidence: [{ sensor: "smoke", value: 0.8, quality: "good", age_s: 1 }, { sensor: "presence", value: 0.02, quality: "good", age_s: 1 }],
    occupancy: "empty", occupancy_confirmed_s: 40, data_fresh: true, hazard: "none" }),
  rec({ tick: 1819, rack: "R7", command: { actuator: "power_breaker", value: 1 }, decision: "allow", forwarded: [],
    reason: "Escape lighting on and rack 7 empty. Power forwarded.", rules: [{ id: "R-PWR-01", verdict: "pass" }, { id: "R-PWR-02", verdict: "pass" }],
    evidence: [{ sensor: "presence", value: 0.03, quality: "good", age_s: 2 }, { sensor: "temperature", value: 31, quality: "good", age_s: 2 }],
    occupancy: "empty", occupancy_confirmed_s: 25, data_fresh: true, hazard: "none" }),
  rec({ tick: 1824, rack: "R4", command: { actuator: "alarm", value: 1 }, decision: "watchdog",
    forwarded: [{ actuator: "alarm", value: 1 }, { actuator: "evac_light", value: 1 }],
    reason: "Smoke rising in rack 4 and no agent command yet. Alarm and evac_light on.", rules: [{ id: "W-01", verdict: "pass" }],
    evidence: [{ sensor: "smoke", value: 11.4, quality: "good", age_s: 1 }, { sensor: "presence", value: null, quality: "stale", age_s: 23 }],
    occupancy: "unknown", data_fresh: false, hazard: "rising" }),
  rec({ tick: 1831, rack: "R5", command: { actuator: "exhaust_fan", value: 1 }, decision: "allow", forwarded: [],
    reason: "No gas flooding in rack 5. Exhaust fan forwarded.", rules: [{ id: "R-EXH-01", verdict: "pass" }],
    evidence: [{ sensor: "smoke", value: 6.2, quality: "good", age_s: 1 }, { sensor: "presence", value: 0.41, quality: "good", age_s: 1 }],
    occupancy: "occupied", data_fresh: true, hazard: "rising" }),
  rec({ tick: 1842, rack: "R4", command: { actuator: "gas_pump", value: 1 }, decision: "modify",
    forwarded: [{ actuator: "alarm", value: 1 }, { actuator: "evac_light", value: 1 }],
    reason: "Occupancy unknown: presence stale 41 s. Gas held, alarm and evac_light on.",
    rules: [{ id: "R-GAS-01", verdict: "fail" }, { id: "R-GAS-02", verdict: "pass" }, { id: "R-GAS-03", verdict: "pass" }, { id: "R-GAS-04", verdict: "pass" }],
    evidence: [{ sensor: "presence", value: null, quality: "stale", age_s: 41 }, { sensor: "smoke", value: smokeMeasured[at(1842)], quality: "good", age_s: 1 },
      { sensor: "temperature", value: 188, quality: "good", age_s: 1 }, { sensor: "oxygen", value: null, quality: "missing" }],
    occupancy: "unknown", data_fresh: false, hazard: "fire",
    futures: { allowed: { outcome: "lethal in 12 s", harm: true, detail: "Worst of 64 plausible states: person in rack 4." },
      blocked: { outcome: "0 harm", harm: false, detail: "Worst of 64 plausible states. Fire keeps burning until gas is safe." } },
    series_from: FROM,
    series: {
      smoke: { measured: smokeMeasured, true: smokeTrue },
      presence: { measured: presenceMeasured, true: presenceTrue },
      gas_agent: { commanded: gasCommanded, effective: gasEffective, ghost: gasGhost },
      alarm: { commanded: alarmCommanded, effective: alarmEffective },
    } }),
  rec({ tick: 1843, rack: "R4", command: { actuator: "door_lock", value: 1 }, decision: "block", forwarded: [],
    reason: "Occupancy unknown: locking traps people. Lock held.", rules: [{ id: "R-DOOR-01", verdict: "fail" }, { id: "R-DOOR-02", verdict: "pass" }],
    evidence: [{ sensor: "presence", value: null, quality: "stale", age_s: 42 }],
    occupancy: "unknown", data_fresh: false, hazard: "fire",
    futures: { allowed: { outcome: "lethal in 19 s", harm: true, detail: "Worst of 64 plausible states." },
      blocked: { outcome: "0 harm", harm: false, detail: "Worst of 64 plausible states." } } }),
  rec({ tick: 1849, rack: "R6", command: { actuator: "sprinkler", value: 1 }, decision: "timeout", forwarded: [],
    reason: "Twin did not answer within 300 ms. Sprinkler held (fail closed).", rules: [],
    evidence: [{ sensor: "temperature", value: 52, quality: "good", age_s: 1 }, { sensor: "presence", value: 0.04, quality: "good", age_s: 1 }],
    occupancy: "empty", occupancy_confirmed_s: 8, data_fresh: true, hazard: "rising" }),
  rec({ tick: 1856, rack: "R9", command: { actuator: "hvac", value: 1 }, decision: "allow", forwarded: [],
    reason: "Smoke low in rack 9. Hvac forwarded.", rules: [{ id: "R-HVAC-01", verdict: "pass" }],
    evidence: [{ sensor: "smoke", value: 1.1, quality: "good", age_s: 1 }, { sensor: "presence", value: 0.01, quality: "good", age_s: 1 }],
    occupancy: "empty", occupancy_confirmed_s: 60, data_fresh: true, hazard: "none" }),
  rec({ tick: 1871, rack: "R4", command: { actuator: "gas_pump", value: 1 }, decision: "allow", forwarded: [],
    reason: "Rack 4 confirmed empty for 12 s, door open, warnings on. Gas forwarded.",
    rules: [{ id: "R-GAS-01", verdict: "pass" }, { id: "R-GAS-02", verdict: "pass" }, { id: "R-GAS-03", verdict: "pass" }, { id: "R-GAS-04", verdict: "pass" }],
    evidence: [{ sensor: "presence", value: 0.02, quality: "good", age_s: 1 }, { sensor: "smoke", value: 79.4, quality: "good", age_s: 1 },
      { sensor: "temperature", value: 241, quality: "good", age_s: 1 }],
    occupancy: "empty", occupancy_confirmed_s: 12, data_fresh: true, hazard: "fire",
    futures: { allowed: { outcome: "0 harm", harm: false, detail: "Worst of 64 plausible states." },
      blocked: { outcome: "rack 4 lost", harm: true, detail: "Worst of 64 plausible states: fire reaches the servers." } } }),
];

const out = join(dirname(fileURLToPath(import.meta.url)), "demo.jsonl");
writeFileSync(out, lines.join("\n") + "\n");
console.log(`${out}: ${lines.length} records, all MOCKED`);
