// Data layer checks (task 7.2): rules, real decision log, full live-frame schema coverage, and optional replay.
//   node viz3d/test/data.test.mjs [runs/<file>.jsonl]
import { readFileSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { loadRun, replayFrame, liveFrame, liveDecisions, outcome, parseJsonl, fireEvent, instantHardwareLoss, lockdownReasons } from "../src/data.js";
import { ACTUATORS, SENSOR_TYPES, RACK, SIM, BANDS, rackPos, trappedRule, band } from "../src/contract.js";

const REPO = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
let fails = 0;
const ok = (cond, msg, extra = "") => { console.log(`${cond ? "PASS" : "FAIL"}  ${msg}${extra ? "  " + extra : ""}`); if (!cond) fails++; };

// 1. Outcome classification matches 2D dashboard and proxy reply status
ok(outcome({ allow: true }) === "allowed", "allow -> allowed");
ok(outcome({ allow: false, repair: [{ name: "rack6-alarm" }] }) === "repaired", "not allowed + repair -> repaired");
ok(outcome({ allow: false, repair: [] }) === "blocked", "not allowed + no repair -> blocked");

// 2. Simulator model rules (docs/sim-model.md) in contract.js / data.js
{
  const nb = (map) => (n) => map[n] || { burning: false, smoke: 0 };
  const hot = { burning: true, smoke: 0 }, smoky = { burning: false, smoke: 25 }, calm = { burning: false, smoke: 24.9 };
  ok(trappedRule(5, 0.6, 1, nb({})) === true, "trapped: rack 5, occupancy 0.6, door locked");
  ok(trappedRule(5, 0.59, 1, nb({})) === false, "trapped: occupancy below 0.6 is never trapped");
  ok(trappedRule(5, 0.9, 0, nb({ 4: hot, 6: smoky })) === true, "trapped: rack 5 with rack 4 burning and rack 6 smoke 25");
  ok(trappedRule(5, 0.9, 0, nb({ 4: hot, 6: calm })) === false, "trapped: rack 5 needs BOTH neighbours bad");
  ok(trappedRule(1, 0.9, 0, nb({ 2: hot })) === false, "trapped: rack 1 cannot be trapped by its one neighbour");
  ok(trappedRule(1, 0.9, 1, nb({})) === true, "trapped: rack 1 is trapped by its door");
  ok(trappedRule(10, 0.9, 0, nb({ 9: hot, 11: hot })) === false, "trapped: rack 10 cannot be trapped by neighbours");
  ok(trappedRule(10, 0.9, 0.5, nb({})) === true, "trapped: rack 10 door effective 0.5 counts as locked");
  ok(fireEvent("none", "ignition") === "ignited" && fireEvent("suppressed", "smouldering") === "reignited"
    && fireEvent("flaming", "suppressed") === "suppressed" && fireEvent("suppressed", "burnt_out") === "burnt_out"
    && fireEvent("flaming", "flaming") === null && fireEvent(null, "flaming") === null, "fire events from phase changes");
  const tr = (T, P = 4) => ({ "rack3-top-temperature": T, "rack3-bottom-temperature": T - 10, "rack3-top-power": P / 2, "rack3-bottom-power": P / 2 });
  ok(instantHardwareLoss(tr(79), {}, 3) === 0 && Math.abs(instantHardwareLoss(tr(280), {}, 3) - 0.5) < 1e-9, "hardware loss: 0 below 80 °C, (T-80)/400 above");
  ok(instantHardwareLoss(tr(25), { "rack3-sprinkler": 0.5 }, 3) === 1 && Math.abs(instantHardwareLoss(tr(25, 0), { "rack3-sprinkler": 0.5 }, 3) - 0.2) < 1e-9,
    "hardware loss: sprinkler >= 0.5 adds 1.0 powered, 0.2 unpowered");
  ok(instantHardwareLoss(undefined, {}, 3) === null, "hardware loss: no true state -> null (not recorded)");
  const val = (m) => (id, type) => m[`${id}-${type}`] ?? null;
  ok(lockdownReasons({}, {}, val({})).length === 0, "lockdown: quiet room -> no lockdown");
  ok(lockdownReasons({ rack4: { phase: "smouldering" } }, {}, val({})).length === 1, "lockdown: any burning rack");
  ok(lockdownReasons({ rack4: { phase: "suppressed" } }, {}, val({})).length === 0, "lockdown: a suppressed rack alone does not lock");
  ok(lockdownReasons({}, { "rack9-evac_light": 0.5 }, val({})).length === 1, "lockdown: evac_light effective 0.5");
  ok(lockdownReasons({}, {}, val({ "2-smoke": 25 })).length === 1 && lockdownReasons({}, {}, val({ "2-temperature": 69.9 })).length === 0, "lockdown: smoke 25 yes, T 69.9 no");
  ok(band("temperature", { value: 60, quality: "good" }) === "danger" && band("temperature", { value: 59, quality: "good" }) === "warn", "bands: temperature danger from 60 (dose)");
  ok(BANDS.temperature.lines.some(([v]) => v === 110) && BANDS.smoke.lines.some(([v]) => v === 80) && SIM.instantT === 110, "bands: instant-death lines 110 °C and smoke 80");
}

// 3. Layout: one straight row 1..10 left to right
ok([1, 2, 3, 4, 5, 6, 7, 8, 9].every((i) => rackPos(i).x < rackPos(i + 1).x), "one row runs 1..10 left to right");
ok(Array.from({ length: 10 }, (_, i) => rackPos(i + 1).z).every((z, _, all) => z === all[0]), "all racks share one z");
ok([1, 2, 3, 4, 5, 6, 7, 8, 9].every((i) => Math.abs(rackPos(i + 1).x - rackPos(i).x - RACK.spacing) < 1e-9), "neighbours N and N+1 are adjacent, equally spaced");

// 4. Real decision log parses cleanly (if present locally)
let realDecs = [];
const dlog = join(REPO, "runs/local/decisions.jsonl");
if (existsSync(dlog)) {
  const { rows, bad } = parseJsonl(readFileSync(dlog, "utf8"));
  ok(bad.length === 0 && rows.length > 0, "runs/local/decisions.jsonl parses", `${rows.length} lines, ${bad.length} bad`);
  realDecs = liveDecisions(rows.map((r) => ({ ...r.rec, _src: { file: "runs/local/decisions.jsonl", line: r.line } })));
  ok(realDecs.every((d) => d.rack >= 1 && d.rack <= 10), "every decision names a rack 1..10");
  ok(realDecs.every((d) => d.src.line >= 1), "every decision keeps its source line");
} else {
  console.log("SKIP  runs/local/decisions.jsonl not present on disk");
}

// 5. Live-frame contract coverage: all 10 sensor types (top+bottom, quality+age+sampleTick), all 8 actuators
//    (effective + commanded), belief, decisions, lockdown, and strict separation from true state.
{
  const readings = {}, quality = {}, effective = {}, commanded = {};
  const defaults = { temperature: 24, smoke: 0.2, co2: 430, oxygen: 20.9, gas_agent: 0, proximity: 0.01, humidity: 42, airflow: 1.2, pressure: 101.3, power: 2.1 };
  for (let r = 1; r <= 10; r++) {
    for (const t of SENSOR_TYPES) for (const p of ["top", "bottom"]) {
      const k = `rack${r}-${p}-${t}`;
      readings[k] = defaults[t];
      quality[k] = { status: "good", age_seconds: 1.0, sample_tick: 152 };
    }
    for (const a of ACTUATORS) { effective[`rack${r}-${a}`] = 0; commanded[`rack${r}-${a}`] = 0; }
  }
  // rack 6: hot + smoky + occupied belief + power cut + sprinkler; rack 3 top co2 stale; rack 8 bottom humidity missing
  readings["rack6-top-temperature"] = 140; readings["rack6-top-smoke"] = 32; readings["rack6-bottom-gas_agent"] = 8.2;
  readings["rack6-top-proximity"] = 0.42;
  quality["rack3-top-co2"] = { status: "stale", age_seconds: 19, sample_tick: 133 };
  delete readings["rack8-bottom-humidity"];
  quality["rack8-bottom-humidity"] = { status: "missing", age_seconds: null, sample_tick: null };
  effective["rack6-power_breaker"] = 1.0; commanded["rack6-power_breaker"] = { value: 1.0 };
  effective["rack6-sprinkler"] = 0.6; commanded["rack6-sprinkler"] = 1.0;
  effective["rack6-alarm"] = 1.0; commanded["rack6-alarm"] = 1.0;
  effective["rack6-door_lock"] = 1.0; commanded["rack6-door_lock"] = 1.0;
  const blockedDec = realDecs.find((d) => d.outcome !== "allowed" && d.tick != null) || {
    t: 1000, tick: 152, by: "agent", name: "rack6-power_breaker", rack: 6, actuator: "power_breaker",
    value: 0, allow: false, outcome: "blocked", rules: ["R-PWR-02"], reason: "power stays off", repair: [], src: { file: "decisions.jsonl", line: 1 },
  };
  const lf = liveFrame({
    frame: {
      tick: blockedDec.tick ?? 152, t: (blockedDec.t ?? 1000) + 1, guardrails_enabled: false,
      sensors: { readings, quality },
      actuators: { actuators: commanded },
      // include true fire_states & occupancy on purpose to verify liveFrame NEVER leaks them
      state: { actuator_effective: effective, fire_states: { rack6: { phase: "flaming", intensity: 0.9 } }, occupancy: { 6: 0.95 } },
      belief: { 6: { rack: 6, occupancy: "occupied", data_ok: true, stale: [], ages: {}, notes: ["top proximity 0.42"], hazards: ["temperature 140", "smoke 32"], watchdog: [] } },
    },
  }, [blockedDec]);

  ok(lf.racks.length === 10, "liveFrame produces all 10 racks");
  ok(lf.guardrailsEnabled === false, "liveFrame forwards guardrails_enabled");
  ok(lf.racks.every((r) => SENSOR_TYPES.every((t) => t in r.sensors)), "liveFrame covers all 10 sensor types on every rack");
  ok(lf.racks.every((r) => ACTUATORS.every((a) => a in r.act && a in r.cmd)), "liveFrame covers all 8 actuators (effective + commanded) on every rack");
  ok(lf.racks.every((r) => r.fire === null && r.flameSource !== "truth" && r.occupancy === null), "liveFrame never leaks true fire_states or true occupancy");
  const r6 = lf.racks[5];
  ok(r6.flame > 0 && r6.flameSource === "sensors", "liveFrame draws flames from measured sensors when hot", String(r6.flame.toFixed(2)));
  ok(r6.powered < 0.05 && r6.cmd.power_breaker === 1, "liveFrame unwraps {value} commanded dict and sets powered=0 when cut");
  ok(r6.person === true && r6.trapped === true, "liveFrame derives person & trapped from belief + door_lock");
  ok(r6.belief?.hazards?.length === 2, "liveFrame preserves belief hazards & notes");
  ok(lf.racks[2].sensors.co2.top.quality === "stale" && lf.racks[2].sensors.co2.top.age === 19, "liveFrame keeps stale quality and age");
  ok(lf.racks[7].sensors.humidity.bottom.quality === "missing" && lf.racks[7].sensors.humidity.bottom.value === null, "liveFrame keeps missing sensor as null, never 0");
  ok(lf.room.lockdown === true, "liveFrame derives room-wide lockdown from measured readings/alarm");
  const ghostRack = lf.racks[(blockedDec.rack ?? 6) - 1];
  ok(ghostRack.ghost && ghostRack.ghost.actuator === blockedDec.actuator, "liveFrame attaches active decision ghost by tick", `${blockedDec.name} (${blockedDec.outcome})`);
}

// 6. Optional real runlog replay check when a run path is passed
if (process.argv[2]) {
  const runPath = join(REPO, process.argv[2]);
  const decPath = runPath.replace(/\.jsonl$/, "-decisions.jsonl");
  const run = loadRun(readFileSync(runPath, "utf8"), existsSync(decPath) ? readFileSync(decPath, "utf8") : "",
    { run: runPath.split("/").pop(), decisions: existsSync(decPath) ? decPath.split("/").pop() : "none" });
  ok(run.meta && run.ticks.length > 0, "replay run loads cleanly", `${run.ticks.length} ticks`);
  const f0 = replayFrame(run, 0);
  ok(f0.racks.length === 10, "replayFrame produces 10 racks");
}

console.log(fails ? `\n${fails} check(s) failed` : "\nall data checks passed");
process.exit(fails ? 1 : 0);
