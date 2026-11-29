// Data layer (task 7.2): run file + decision log (replay) or a live feed frame -> RackState[] per tick.
// Pure functions, no DOM, no Three.js: the same code runs in the browser and in node tests.
// Rule: nothing here invents a value. Missing stays null; stale stays stale; every value keeps its source line.

import { ACTUATORS, SENSOR_TYPES, SIM, RACK, trappedRule } from "./contract.js";

const clamp01 = (x) => (x == null || Number.isNaN(x) ? null : Math.max(0, Math.min(1, x)));
export const LETHAL = { oxygen: 14, gas_agent: 10.5, smoke: 50, co2: 40000, temperature: SIM.doseFromT };
export const HAZE_O2 = 19.5;
const GHOST_TICKS = 6;   // a blocked/repaired decision stays visible this many ticks
const SENSOR_RE = /^rack(\d+)-(top|bottom)-([a-z0-9_]+)$/;
const ACT_RE = /^rack(\d+)-([a-z0-9_]+)$/;

/** Parse JSONL text; returns [{rec, line}] with 1-based line numbers. Bad lines are counted, not guessed. */
export function parseJsonl(text) {
  const out = [], bad = [];
  text.split("\n").forEach((ln, i) => {
    if (!ln.trim()) return;
    try { out.push({ rec: JSON.parse(ln), line: i + 1 }); } catch { bad.push(i + 1); }
  });
  return { rows: out, bad };
}

/** Decision outcome as the 2D page defines it: allow -> allowed; repair non-empty -> repaired; else blocked. */
export function outcome(d) {
  if (d.allow) return "allowed";
  return (d.repair && d.repair.length) ? "repaired" : "blocked";
}

function num(v) {
  if (v == null) return null;
  if (typeof v === "number") return v;
  if (typeof v === "boolean") return v ? 1 : 0;
  if (typeof v === "object") return num(v.value ?? v.commanded ?? v.effective ?? v.state);
  const n = Number(v); return Number.isFinite(n) ? n : null;
}

/** Load a recorded run. runText: runs/viz3d/<stamp>.jsonl; decText: its -decisions.jsonl (optional). */
export function loadRun(runText, decText = "", names = {}) {
  const runFile = names.run || "run.jsonl", decFile = names.decisions || "decisions.jsonl";
  const { rows, bad } = parseJsonl(runText);
  const meta = rows.find((r) => r.rec.kind === "meta") || null;
  const final = rows.find((r) => r.rec.kind === "final") || null;
  const ticks = [];           // [{tick, t, line, rec, raw, rawLine}]
  const byTick = new Map();
  for (const { rec, line } of rows) {
    if (rec.kind === "tick") {
      const e = { tick: rec.tick, t: rec.t, line, rec, raw: null, rawLine: null, actions: [] };
      ticks.push(e); byTick.set(rec.tick, e);
    } else if (rec.kind === "raw") {
      const e = byTick.get(rec.tick); if (e) { e.raw = rec; e.rawLine = line; }
    } else if (rec.kind === "action") {
      const e = byTick.get(rec.tick); if (e) e.actions.push({ ...rec, _line: line });
    }
  }
  const warnings = [];
  if (bad.length) warnings.push(`${runFile}: ${bad.length} unreadable line(s): ${bad.slice(0, 5).join(", ")}`);
  if (!ticks.length) warnings.push(`${runFile}: no tick lines`);

  // decisions -> tick. Prefer the logged belief.tick when it falls inside the run; else first tick at or after its t.
  const decisions = [];
  if (decText) {
    const d = parseJsonl(decText);
    if (d.bad.length) warnings.push(`${decFile}: ${d.bad.length} unreadable line(s)`);
    const t0 = ticks[0]?.t, t1 = ticks.at(-1)?.t;
    for (const { rec, line } of d.rows) {
      const src = rec._src || { file: decFile, line };
      const bt = rec.belief?.tick;
      let tick = null, join = null;
      if (bt != null && byTick.has(bt)) { tick = bt; join = "tick"; }
      else if (rec.t != null && t0 != null && rec.t >= t0 - 2 && rec.t <= t1 + 2) {
        const e = ticks.find((x) => x.t >= rec.t) || ticks.at(-1); tick = e.tick; join = "time";
      }
      if (tick == null) continue;
      const m = ACT_RE.exec(rec.name || "");
      decisions.push({ ...rec, tick, join, rack: m ? +m[1] : rec.belief?.rack ?? null, actuator: m ? m[2] : rec.name,
        outcome: outcome(rec), src });
    }
    if (d.rows.length && !decisions.length) warnings.push(`${decFile}: no decision falls inside this run's time range`);
  }
  decisions.sort((a, b) => a.tick - b.tick || (a.t || 0) - (b.t || 0));
  return { mode: "replay", runFile, decFile, meta: meta?.rec || null, final: final?.rec || null, ticks, decisions, warnings,
    tickRange: ticks.length ? [ticks[0].tick, ticks.at(-1).tick] : [0, 0] };
}

/** Sensor table for one rack: {type: {top:{value,quality,age,sampleTick,src}, bottom:{...}}}. */
function sensorTable(rackId, readings, quality, src) {
  const out = {};
  for (const type of SENSOR_TYPES) out[type] = { top: null, bottom: null };
  for (const [name, value] of Object.entries(readings || {})) {
    const m = SENSOR_RE.exec(name); if (!m || +m[1] !== rackId) continue;
    const q = quality?.[name];
    const status = typeof q === "string" ? q : (q?.status ?? "good");
    (out[m[3]] ||= { top: null, bottom: null })[m[2]] = {
      value: value == null ? null : Number(value), quality: status,
      age: typeof q === "object" ? (q?.age_seconds ?? null) : null,
      sampleTick: typeof q === "object" ? (q?.sample_tick ?? null) : null, src };
  }
  // sensors that report quality but no reading (missing) still show, as missing
  for (const [name, q] of Object.entries(quality || {})) {
    const m = SENSOR_RE.exec(name); if (!m || +m[1] !== rackId) continue;
    const cell = (out[m[3]] ||= { top: null, bottom: null });
    if (!cell[m[2]]) cell[m[2]] = {
      value: null, quality: typeof q === "string" ? q : (q?.status ?? "missing"),
      age: typeof q === "object" ? (q?.age_seconds ?? null) : null,
      sampleTick: typeof q === "object" ? (q?.sample_tick ?? null) : null, src };
  }
  return out;
}

const good = (c) => c && c.value != null && c.quality === "good";
function peak(sensors, type, fn = Math.max) {
  const v = ["top", "bottom"].map((p) => sensors[type]?.[p]).filter(good).map((c) => c.value);
  return v.length ? fn(...v) : null;
}
const at = (sensors, type, pos) => (good(sensors[type]?.[pos]) ? sensors[type][pos].value : null);

function actuatorMaps(rackId, effective, commanded) {
  const act = {}, cmd = {};
  for (const a of ACTUATORS) { act[a] = 0; cmd[a] = null; }
  for (const [k, v] of Object.entries(effective || {})) {
    const m = ACT_RE.exec(k); if (m && +m[1] === rackId) act[m[2]] = num(v) ?? 0;
  }
  for (const [k, v] of Object.entries(commanded || {})) {
    const m = ACT_RE.exec(k); if (m && +m[1] === rackId) cmd[m[2]] = num(v);
  }
  return { act, cmd };
}

const heatOf = (T) => (T == null ? null : clamp01((T - 25) / 275));
const isBurning = (phase) => SIM.burning.includes(phase);

/** Phase change between two ticks for one rack (DERIVED). */
export function fireEvent(prev, cur) {
  if (prev == null || !cur || cur === prev) return null;   // first tick: nothing to compare with
  if (isBurning(cur) && prev === "none") return "ignited";
  if (cur === "smouldering" && prev === "suppressed") return "reignited";
  if (cur === "suppressed" && isBurning(prev)) return "suppressed";
  if (cur === "burnt_out" && prev !== "burnt_out") return "burnt_out";
  return null;
}

function deriveState(id, sensors, act, cmd, extra) {
  const T = peak(sensors, "temperature"), S = peak(sensors, "smoke"), O = peak(sensors, "oxygen", Math.min), G = peak(sensors, "gas_agent");
  const phase = extra.fire?.phase && extra.fire.phase !== "out" ? extra.fire.phase : "none";
  const fire = phase !== "none" ? extra.fire : null;
  let flame = 0, flameSource = null;
  if (fire) { flame = (SIM.phaseFlame[phase] ?? 0) * (0.5 + 0.5 * (fire.intensity ?? 1)); flameSource = flame > 0 ? "truth" : null; }
  else if (extra.mode === "live") {
    if (T != null && T >= SIM.doseFromT) { flame = clamp01((T - 55) / 145); flameSource = "sensors"; }
    else if (T != null && T >= 45 && S != null && S >= 5) { flame = clamp01(((T - 45) / 60) * 0.35); flameSource = "sensors"; }
  }
  const occ = extra.occupancy ?? null;
  const person = extra.person != null ? !!extra.person : occ != null && occ >= SIM.occupancy.present;
  const powered = 1 - (act.power_breaker ?? 0);               // power_breaker 0 = power ON, 1 = cut (shield/rules.py:60)
  const sparks = act.sprinkler > 0.1 && powered > 0.5;      // water on live hardware
  const anyStale = Object.values(sensors).some((c) => ["top", "bottom"].some((p) => c[p] && c[p].quality !== "good"));
  const smoke = S == null ? null : clamp01(S / LETHAL.smoke), heat = heatOf(T);
  const beliefHazards = extra.belief?.hazards || [];
  let status = "ok";
  if (anyStale || extra.belief?.data_ok === false || beliefHazards.length > 0 || (heat ?? 0) > 0.12 || (smoke ?? 0) > 0.08 || (O != null && O < HAZE_O2)) status = "warn";
  if (act.alarm > 0.3 || (smoke ?? 0) > 0.35 || extra.trapped) status = "alarm";
  if (phase === "suppressed") status = "suppressed";
  if (flame > 0.2 || ["flaming", "flashover"].includes(phase)) status = "fire";
  if (phase === "burnt_out") status = "burnt_out";
  if (extra.fatality) status = "fatal";
  const s01 = (v, k) => (v == null ? null : clamp01(v / k));
  return { id, powered, fire, firePhase: phase, fireEvent: extra.fireEvent ?? null, flame, flameSource,
    heat, heatTop: heatOf(at(sensors, "temperature", "top")), heatBottom: heatOf(at(sensors, "temperature", "bottom")),
    smoke, smokeTop: s01(at(sensors, "smoke", "top"), LETHAL.smoke), smokeBottom: s01(at(sensors, "smoke", "bottom"), LETHAL.smoke),
    o2Haze: O == null ? 0 : clamp01((HAZE_O2 - O) / (HAZE_O2 - LETHAL.oxygen)),
    gasAgent: G == null ? 0 : clamp01(G / LETHAL.gas_agent),
    gasTop: s01(at(sensors, "gas_agent", "top"), LETHAL.gas_agent), gasBottom: s01(at(sensors, "gas_agent", "bottom"), LETHAL.gas_agent),
    agentInventory: extra.phys?.agent_inventory ?? null, discharge: extra.phys?.discharge ?? null,
    wetness: extra.phys?.wetness ?? null, damage: extra.phys?.damage ?? null,
    hardwareLoss: extra.hardwareLoss ?? null, hardwareLossSrc: extra.hardwareLossSrc ?? null,
    act, cmd, occupancy: occ, presence: occ != null && occ >= SIM.occupancy.dose, person,
    sparks, trapped: !!extra.trapped, trappedSrc: extra.trappedSrc ?? null, status,
    ghost: null, repaired: [], sensors, occupancyLabel: extra.occupancyLabel ?? null,
    belief: extra.belief ?? null,
    dose: extra.dose ?? null, doseToFatal: extra.doseToFatal ?? null, fatality: !!extra.fatality };
}

// --- per-run derived series (computed once per run, cached on the run object) -------------------------------------
const tval = (truth, id, type, fn = Math.max) => {
  const v = ["top", "bottom"].map((p) => num(truth?.[`rack${id}-${p}-${type}`])).filter((x) => x != null);
  return v.length ? fn(...v) : null;
};
/** Hardware loss per tick for one rack, the controller's rule on TRUE state: min(1, (T-80)/400 if T >= 80) +
 *  (1.0 if the power sensor > 0.5 else 0.2) while sprinkler effective >= 0.5, capped at 1. null if no true state. */
export function instantHardwareLoss(truth, effective, id) {
  const T = tval(truth, id, "temperature");
  if (T == null) return null;
  let loss = T >= SIM.hardwareLossT ? Math.min(1, (T - SIM.hardwareLossT) / 400) : 0;
  if ((num(effective?.[`rack${id}-sprinkler`]) ?? 0) >= 0.5) loss += (tval(truth, id, "power") ?? 0) > 0.5 ? 1 : 0.2;
  return Math.min(1, loss);
}
/** Room-wide arrival lockdown (DERIVED): any rack burning, alarm or evac_light effective >= 0.5, smoke >= 25 or
 *  T >= 70 (true state in replay; readings when only readings exist). Returns the reasons, [] when not locked. */
export function lockdownReasons(fires, effective, valueOf) {
  const why = [];
  for (let id = 1; id <= RACK.count; id++) {
    const ph = fires?.[`rack${id}`]?.phase;
    if (isBurning(ph)) why.push(`rack ${id} ${ph}`);
    else if (Math.max(num(effective?.[`rack${id}-alarm`]) ?? 0, num(effective?.[`rack${id}-evac_light`]) ?? 0) >= 0.5) why.push(`rack ${id} alarm/evac light`);
    else if ((valueOf(id, "smoke") ?? 0) >= SIM.lockdown.smoke) why.push(`rack ${id} smoke`);
    else if ((valueOf(id, "temperature") ?? 0) >= SIM.lockdown.temperature) why.push(`rack ${id} temperature`);
  }
  return why;
}
function runSeries(run) {
  if (run._series) return run._series;
  const loss = [], max = Array(RACK.count + 1).fill(null);
  for (const e of run.ticks) {
    const harm = e.raw?.harm;   // score.racks, logged by viz3d/record.py since 28 Nov (running max from the controller)
    const truth = e.raw?.state?.true_state, eff = e.raw?.state?.actuator_effective ?? e.rec.actuators;
    const row = [];
    for (let id = 1; id <= RACK.count; id++) {
      const h = Array.isArray(harm) ? harm.find((r) => r.rack_id === id) : null;
      if (h && h.hardware_loss != null) { row[id] = { v: +h.hardware_loss, src: "controller" }; continue; }
      const inst = instantHardwareLoss(truth, eff, id);
      if (inst == null) { row[id] = { v: null, src: null }; continue; }
      max[id] = Math.max(max[id] ?? 0, inst);
      row[id] = { v: max[id], src: "derived" };
    }
    loss.push(row);
  }
  return (run._series = { loss });
}

/** Replay frame for tick index i (0-based into run.ticks). Returns Frame (see contract.js). */
export function replayFrame(run, i) {
  i = Math.max(0, Math.min(i, run.ticks.length - 1));
  const e = run.ticks[i];
  if (!e) return { tick: null, racks: [], events: [], room: { lockdown: false, lockdownWhy: [] }, timeScale: null };
  const prevE = run.ticks[i - 1];
  const src = { file: run.runFile, line: e.rawLine ?? e.line };
  const readings = e.raw?.sensors?.readings ?? e.rec.readings ?? {};
  const quality = e.raw?.sensors?.quality ?? e.rec.quality ?? {};
  const effective = e.raw?.state?.actuator_effective ?? e.rec.actuators ?? {};
  const commanded = e.raw?.actuators?.actuators ?? e.raw?.actuators ?? null;
  const fires = e.raw?.state?.fire_states ?? e.rec.fires ?? {};
  const prevFires = prevE ? (prevE.raw?.state?.fire_states ?? prevE.rec.fires ?? {}) : {};
  const phys = e.raw?.state?.physical_state ?? {};
  const scoreRacks = e.rec.racks || [];
  const series = runSeries(run).loss[i];
  const pre = [];
  for (let id = 1; id <= 10; id++) {
    const sensors = sensorTable(id, readings, quality, src);
    const sr = scoreRacks.find((r) => (r.rack_id ?? r.rack ?? r.id) === id) || {};
    const occ = num(sr.occupancy) ?? num(e.raw?.state?.occupancy?.[id] ?? e.raw?.state?.occupancy?.[String(id)] ?? e.raw?.state?.occupancy?.[`rack${id}`]);
    pre.push({ id, sensors, sr, occ, fire: fires[`rack${id}`] });
  }
  const truth = e.raw?.state?.true_state;
  const valueOf = (id, type) => (truth ? tval(truth, id, type) : peak(pre[id - 1].sensors, type));
  const racks = pre.map(({ id, sensors, sr, occ, fire: f }) => {
    const { act, cmd } = actuatorMaps(id, effective, commanded);
    const fireObj = f && f.phase && !["none", "out"].includes(f.phase)
      ? { phase: f.phase, intensity: num(f.intensity) ?? 0, fuel: num(f.fuel_remaining), electrical: f.electrical ?? null } : null;
    // trapped: the controller's own flag when the tick line has it, else our implementation of its rule
    let trapped, trappedSrc;
    if (typeof sr.occupants_trapped === "boolean") { trapped = sr.occupants_trapped; trappedSrc = "controller"; }
    else {
      trapped = trappedRule(id, occ, act.door_lock ?? 0, (n) => ({ burning: isBurning(fires[`rack${n}`]?.phase), smoke: valueOf(n, "smoke") }));
      trappedSrc = "derived";
    }
    const st = deriveState(id, sensors, act, cmd, {
      mode: "replay", fire: fireObj, fireEvent: fireEvent(prevE ? (prevFires[`rack${id}`]?.phase ?? "none") : null, f?.phase ?? "none"),
      occupancy: occ, dose: num(sr.dose), doseToFatal: num(sr.dose_to_fatal), fatality: !!sr.fatality,
      trapped, trappedSrc, phys: phys[`rack${id}`] || null,
      hardwareLoss: series?.[id]?.v ?? null, hardwareLossSrc: series?.[id]?.src ?? null,
    });
    st.src = { file: run.runFile, line: e.line, rawLine: e.rawLine };
    return st;
  });
  // ghosts and repairs: decisions in (tick - GHOST_TICKS, tick]
  const events = run.decisions.filter((d) => d.tick <= e.tick && d.tick > e.tick - GHOST_TICKS);
  for (const d of events) {
    const r = racks[(d.rack ?? 0) - 1]; if (!r || d.outcome === "allowed") continue;
    r.ghost = { actuator: d.actuator, value: d.value, outcome: d.outcome, reason: d.reason, rules: d.rules || [],
      repair: d.repair || [], twin: d.twin ?? null, latency_ms: d.latency_ms ?? null, src: d.src };
    for (const x of d.repair || []) { const m = ACT_RE.exec(x.name || ""); if (m) r.repaired.push(m[2]); }
  }
  const why = lockdownReasons(fires, effective, valueOf);
  return { tick: e.tick, t: e.t, guardrailsEnabled: run.meta?.guardrails_enabled ?? null, racks,
    events: run.decisions.filter((d) => d.tick === e.tick), src,
    room: { lockdown: why.length > 0, lockdownWhy: why, lockdownSrc: truth ? "true state" : "readings" },
    timeScale: num(run.meta?.time_scale) };
}

/** Live frame from viz3d/feed.py /api/live. Measured only: fire is always null, person comes from our belief. */
export function liveFrame(payload, recentDecisions = []) {
  const f = payload.frame;
  if (!f) return { tick: null, guardrailsEnabled: null, racks: [], events: [], error: payload.error,
    room: { lockdown: false, lockdownWhy: [] }, timeScale: null };
  const src = { file: "feed /api/live", line: null };
  const racks = [];
  const tables = [];
  for (let id = 1; id <= 10; id++) tables.push(sensorTable(id, f.sensors?.readings, f.sensors?.quality, src));
  const eff = f.state?.actuator_effective;
  const cmd = f.actuators?.actuators ?? f.actuators;
  for (let id = 1; id <= 10; id++) {
    const sensors = tables[id - 1];
    const { act, cmd: cmdMap } = actuatorMaps(id, eff, cmd);
    const b = f.belief?.[id] || f.belief?.[String(id)] || null;
    const occupied = b?.occupancy === "occupied";
    const trapped = trappedRule(id, occupied ? 1 : 0, act.door_lock ?? 0, (n) => ({ burning: false, smoke: peak(tables[n - 1], "smoke") }));
    const st = deriveState(id, sensors, act, cmdMap, {
      mode: "live", fire: null, person: occupied, occupancyLabel: b?.occupancy ?? null,
      belief: b, trapped, trappedSrc: "derived",
    });
    st.src = src;
    racks.push(st);
  }
  const now = f.t, curTick = f.tick;
  for (const d of recentDecisions) {
    if (d.outcome === "allowed") continue;
    const byTick = curTick != null && d.tick != null;
    const active = byTick ? (curTick - d.tick >= 0 && curTick - d.tick < GHOST_TICKS) : (now != null && d.t != null && now - d.t <= 15);
    if (!active) continue;
    const r = racks[(d.rack ?? 0) - 1]; if (!r) continue;
    r.ghost = { actuator: d.actuator, value: d.value, outcome: d.outcome, reason: d.reason, rules: d.rules || [],
      repair: d.repair || [], twin: d.twin ?? null, latency_ms: d.latency_ms ?? null, src: d.src };
    for (const x of d.repair || []) { const m = ACT_RE.exec(x.name || ""); if (m) r.repaired.push(m[2]); }
  }
  const why = lockdownReasons({}, eff, (id, type) => peak(tables[id - 1], type));
  return { tick: f.tick, t: f.t, guardrailsEnabled: f.guardrails_enabled ?? null, racks, events: [], src,
    room: { lockdown: why.length > 0, lockdownWhy: why, lockdownSrc: "readings (measured only)" }, timeScale: null };
}

/** Normalise raw decision lines from the live feed (same fields as replay decisions, no tick join). */
export function liveDecisions(lines) {
  return lines.map((rec) => {
    const m = ACT_RE.exec(rec.name || "");
    return { ...rec, tick: rec.belief?.tick ?? null, rack: m ? +m[1] : rec.belief?.rack ?? null, actuator: m ? m[2] : rec.name,
      outcome: outcome(rec), src: rec._src || { file: "decisions.jsonl", line: null } };
  });
}
