// App: real simulation data (live feed or real runlog replay) -> RackState[] -> rack views + effects + UI.
import { createScene } from "./scene.js";
import { loadRun, replayFrame, liveFrame, liveDecisions, LETHAL } from "./data.js";
import { ACTUATORS, SENSOR_TYPES, BANDS, band } from "./contract.js";
import { SENSOR_ABBR } from "./rack.js";

const $ = (s) => document.querySelector(s);
const qs = new URLSearchParams(location.search);
const DEV = qs.has("dev");
// Layers, each tagged by where it comes from: real = a field from the simulation / decision log;
// derived = computed from real fields (formula in contract.js / data.js); decoration = orientation only.
const EFFECTS = [
  ["fire", "Fire (phase x intensity)", "#ff6a2b", "real"], ["firestate", "Suppressed / burnt out / ignited", "#0ea5e9", "real"],
  ["smoke", "Smoke", "#59606b", "real"], ["links", "Corridor flow N\u2192N+1", "#f59e0b", "derived"],
  ["sparks", "Water on live power", "#60a5fa", "derived"], ["gas", "Gas agent & O\u2082 haze", "#93c5fd", "real"],
  ["water", "Sprinkler & wetness", "#7fb8ff", "real"], ["vent", "HVAC (in-rack cooling) & exhaust", "#38bdf8", "real"],
  ["evac", "Evacuation light", "#3ddc84", "real"], ["doors", "Door lock (glass enclosure)", "#dc2626", "real"],
  ["people", "Occupancy, dose, fatality", "#f97316", "real"], ["shield", "Our layer", "#22d3ee", "real"],
];
const STATIC_LEGEND = [
  ["Rack order 1\u219210 (one row)", "real"], ["Top / bottom sensor bars", "real"], ["Trapped, lockdown", "derived"],
  ["Spacing, walkway, exits at both ends, walls", "decoration"], ["Server units inside racks", "decoration"], ["Figure shape and position", "decoration"],
];
const UNITS = { temperature: "°C", smoke: "", co2: "ppm", oxygen: "%", gas_agent: "", proximity: "", humidity: "%", airflow: "", pressure: "kPa", power: "kW" };
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (v, d = 1) => (v == null ? "–" : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString("en") : (+v).toFixed(d));
const ageTag = (c) => (c?.age != null ? `<span class="age">${fmt(c.age, 0)}s</span>` : "");

const S = {
  mode: "live", run: null, idx: 0, play: false, speed: 1, playhead: 0, frame: null, selected: null, selSensor: null,
  effects: {}, visible: Object.fromEntries(EFFECTS.map(([k]) => [k, true])), cinematic: true, slowUntil: 0, lastHero: null,
  live: { since: 0, decisions: [], history: [], timer: null, ok: false, busy: false }, userMovedAt: 0, heroReturn: null,
  keys: new Set(),
};
let V; // scene

function showError(msg, where) {
  let el = document.getElementById("err-toast");
  if (!el) { el = document.createElement("div"); el.id = "err-toast"; el.className = "err-toast"; el.onclick = () => (el.hidden = true); document.body.append(el); }
  el.hidden = false; el.innerHTML = `<b>Runtime error</b> <span class="muted">(click to hide)</span><br>${esc(msg)}<br><span class="muted">${esc(where || "")}</span>`;
}
addEventListener("error", (e) => showError(e.message, e.filename ? `${e.filename.split("/").slice(-2).join("/")}:${e.lineno}:${e.colno}` : ""));
addEventListener("unhandledrejection", (e) => showError(e.reason?.message || String(e.reason), (e.reason?.stack || "").split("\n")[1]?.trim()));

function fatal(html) { const f = $("#fatal"); f.innerHTML = `<div>${html}</div>`; f.hidden = false; }

async function boot() {
  const probe = document.createElement("canvas");
  if (!(probe.getContext("webgl2") || probe.getContext("webgl"))) {
    return fatal(`<b>WebGL is not available in this browser.</b><br><br>Use the 2D dashboard instead: <a href="http://127.0.0.1:8000/">127.0.0.1:8000</a>`);
  }
  V = createScene($("#gl"));
  $("#gl").addEventListener("webglcontextlost", (e) => { e.preventDefault(); fatal("<b>The graphics context was lost.</b><br>Reload the page."); });
  for (const [key] of EFFECTS) {
    try { const m = await import(`./effects/${key}.js`); S.effects[key] = m.create(V.scene, V.racks); }
    catch (err) { console.warn(`effect ${key} not loaded:`, err.message); }
  }
  buildLayers(); wireUI();
  addEventListener("resize", () => V.onResize());
  V.onResize();
  if (qs.get("mode") === "replay" || qs.get("run")) setMode("replay");
  else setMode("live");
  requestAnimationFrame(loop);
  window.__viz = { // read-only / inspection hooks for tests (test/view.test.mjs)
    get mode() { return S.mode; },
    get state() { return S.frame; },
    get run() { return S.run && { ticks: S.run.ticks.length, decisions: S.run.decisions.length, warnings: S.run.warnings }; },
    get idx() { return S.idx; },
    seek: (i) => seek(i),
    select: (id) => select(id),
    preset: (p, id) => setCam(p, id ?? S.selected ?? 6, false),
    setCinematic: (v) => { S.cinematic = v; $("#cine").checked = v; },
    warm: (sec) => { const st = S.frame?.racks; if (!st?.length) return; for (let t = 0; t < sec; t += 0.05) for (const [k, fx] of Object.entries(S.effects)) if (S.visible[k]) fx.update(st, 0.05, performance.now() / 1000 + t); },
    get scene() { return V.scene; },
    camPos: () => V.camera.position.toArray().map((v) => +v.toFixed(3)),
    measure: (id, pos, type) => { select(id, false); S.selSensor = { type, pos }; V.lookAtSensor(id, pos, false); renderInspect(); },
    look: (...v) => V.controls.setLookAt(...v, false),
    pick: (x, y) => V.pick(x, y),
    sensorXY: (id, type, pos) => { const m = V.racks[id - 1].pucks[`${type}-${pos}`]; const v = m.getWorldPosition(m.position.clone()).project(V.camera);
      const r = $("#gl").getBoundingClientRect(); return { x: r.left + (v.x + 1) / 2 * r.width, y: r.top + (1 - v.y) / 2 * r.height }; },
    pollNow: () => pollLive(),
    ready: true,
  };
}

/* ---------------------------------------------------------------- replay (real shield/runlog.py files) */
async function initReplay() {
  let runs = [];
  try {
    const res = await fetch("/api/runs");
    if (res.ok) runs = await res.json();
  } catch { /* static hosting: only ?run= or drag-and-drop */ }
  const pick = $("#run-pick");
  pick.innerHTML = runs.map((r) => `<option value="${esc(r.run)}" data-dec="${esc(r.decisions || "")}">${esc(r.run.replace(".jsonl", ""))}${r.decisions ? "" : " (no decisions)"}</option>`).join("");
  pick.hidden = !runs.length;
  const want = qs.get("run");
  if (want) { await loadFromUrls(want, qs.get("decisions")); return true; }
  if (runs.length) { await loadFromUrls(`/runs/${runs[0].run}`, runs[0].decisions && `/runs/${runs[0].decisions}`); return true; }
  emptyState("No run files under <code>runs/</code>. Switch to <b>Live</b> to watch the simulator, or drop a <code>shield/runlog.py</code> .jsonl file here.");
  return false;
}

async function loadFromUrls(runUrl, decUrl) {
  try {
    const rRes = await fetch(runUrl);
    if (!rRes.ok) throw new Error(`HTTP ${rRes.status}`);
    const runText = await rRes.text();
    let decText = "", decName = "none";
    if (decUrl) {
      const dRes = await fetch(decUrl);
      if (dRes.ok) { decText = await dRes.text(); decName = decUrl.split("/").pop(); }
    }
    useRun(loadRun(runText, decText, { run: runUrl.split("/").pop(), decisions: decName }));
  } catch (err) { emptyState(`Could not load ${esc(runUrl)}: ${esc(err.message)}`); }
}

function useRun(run) {
  S.run = run; S.idx = 0; S.playhead = 0; S.lastHero = null;
  for (const w of run.warnings) console.warn(w);
  const meta = run.meta || {};
  const truth = $("#truth");
  truth.className = "pill truth";
  truth.textContent = "Replay · true state";
  truth.title = `${run.runFile}${meta.setup ? "\n" + meta.setup : ""}${run.warnings.length ? "\n⚠ " + run.warnings.join("\n⚠ ") : ""}`;
  const sc = $("#scrub"); sc.max = Math.max(0, run.ticks.length - 1); sc.value = 0;
  drawMarks(); renderFeed(); seek(0);
  $("#transport").hidden = false;
  document.body.classList.remove("mode-live");
}

function drawMarks() {
  const m = $("#marks"), n = Math.max(1, S.run.ticks.length - 1), pos = (tick) => {
    const i = S.run.ticks.findIndex((e) => e.tick >= tick); return `${(Math.max(0, i) / n) * 100}%`;
  };
  let html = "";
  for (const d of S.run.decisions) if (d.outcome !== "allowed" && d.by !== "watchdog") html += `<i class="${d.outcome}" style="left:${pos(d.tick)}" title="${esc(d.name)} ${d.outcome}"></i>`;
  const firstFire = S.run.ticks.find((e) => Object.values(e.rec.fires || {}).some((f) => f && !["none", "out"].includes(f.phase)));
  if (firstFire) html += `<i class="fire" style="left:${pos(firstFire.tick)};width:${100 - parseFloat(pos(firstFire.tick))}%" title="fire"></i>`;
  m.innerHTML = html;
}

function seek(i) {
  if (!S.run) return;
  S.idx = Math.max(0, Math.min(i, S.run.ticks.length - 1)); S.playhead = S.idx;
  applyFrame(replayFrame(S.run, S.idx));
}

/* ---------------------------------------------------------------- live (real controller + decision log) */
function setMode(m) {
  S.mode = m;
  for (const k of ["live", "replay"]) $(`#m-${k}`).classList.toggle("on", m === k);
  document.body.classList.toggle("mode-live", m === "live");
  $("#run-pick").hidden = m !== "replay" || !$("#run-pick").options.length;
  $("#transport").hidden = m === "live";
  $("#live-status").hidden = m !== "live";
  clearInterval(S.live.timer);
  if (m === "live") {
    S.play = false; S.run = null;
    S.live = { since: 0, decisions: [], history: [], timer: null, ok: false, busy: false };
    const truth = $("#truth");
    truth.className = "pill measured";
    truth.textContent = "Live · measured data only";
    truth.title = "All 200 sensors (quality + age), all 80 actuators (commanded + effective), shield belief and decision log. True fire state and true occupancy are never shown live.";
    pollLive();
    S.live.timer = setInterval(pollLive, 1000);
  } else {
    initReplay();
  }
}

function recordLiveHistory(rawFrame) {
  if (!rawFrame?.sensors?.readings) return;
  const h = S.live.history;
  const entry = { tick: rawFrame.tick, readings: rawFrame.sensors.readings, quality: rawFrame.sensors.quality || {} };
  if (h.length && entry.tick != null && h.at(-1).tick === entry.tick) h[h.length - 1] = entry;
  else h.push(entry);
  if (h.length > 60) h.splice(0, h.length - 60);
}

async function pollLive() {
  if (S.live.busy) return;
  S.live.busy = true;
  const st = $("#live-status");
  try {
    let p;
    try {
      const res = await fetch(`/api/live?since=${S.live.since}`);
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      p = await res.json();
    } catch (err) {
      st.className = "pill live-status down";
      st.textContent = `Feed not reachable (${err?.message || "offline"}) · run .venv/bin/python -m viz3d.feed`;
      return;
    }
    if (p.reset) S.live.decisions = [];
    if (p.decisions?.length) {
      const seen = new Set(S.live.decisions.map((d) => `${d.src?.file}:${d.src?.line}`));
      for (const d of liveDecisions(p.decisions)) {
        const k = `${d.src?.file}:${d.src?.line}`;
        if (!d.src?.line || !seen.has(k)) { seen.add(k); S.live.decisions.push(d); }
      }
      S.live.decisions = S.live.decisions.slice(-500);
    }
    S.live.since = p.decision_lines ?? S.live.since;
    if (!p.ok) {
      st.className = "pill live-status down";
      st.textContent = `Simulation disconnected · ${p.error || "waiting for controller"}`;
      renderFeed();
      return;
    }
    recordLiveHistory(p.frame);
    st.className = "pill live-status measured";
    st.textContent = `Live · tick ${p.frame.tick ?? "–"} · ${p.controller || ""}`;
    applyFrame(liveFrame(p, S.live.decisions));
    renderFeed();
  } finally {
    S.live.busy = false;
  }
}

/* ---------------------------------------------------------------- frame -> scene + UI */
function applyFrame(f) {
  const prev = S.frame; S.frame = f;
  const gr = $("#guardrails");
  if (f.guardrailsEnabled == null) { gr.hidden = true; }
  else {
    gr.hidden = false;
    gr.className = `pill ${f.guardrailsEnabled ? "measured" : "truth"}`;
    gr.textContent = `Siemens guardrails ${f.guardrailsEnabled ? "ON" : "OFF"}`;
  }
  if (!f.racks.length) return;
  for (const st of f.racks) {
    const r = V.racks[st.id - 1];
    r.setPower(st.powered ?? 1);
    r.setHeat(st.firePhase === "burnt_out" ? 0 : st.heat ?? 0);
    r.setStatus(st.status);
    r.setMuted(st.status === "ok");
    r.setCharred(st.firePhase === "burnt_out" ? 1 : 0);
    r.setDoorLock(st.act.door_lock ?? 0, st.trapped);
    r.setSensors(st.sensors);
  }
  if (!$("#wall").hidden) renderWall();
  $("#tick").textContent = f.tick ?? "–";
  const ld = $("#lockdown"), room = f.room || {};
  ld.hidden = !room.lockdown;
  if (room.lockdown) {
    ld.textContent = "Arrivals locked · room-wide";
    ld.title = `No new people enter any rack (derived from ${room.lockdownSrc}): ${room.lockdownWhy.join(", ")}`;
  }
  const ts = f.timeScale;
  $("#timescale").textContent = S.mode === "live" ? "" : ts == null ? "time scale: not recorded" : `1 tick = ${fmt(1 / ts, ts === 1 ? 0 : 2)} s`;
  $("#timescale").title = ts == null ? "This run line has no time_scale. Egress, ramps and sensor lag count per tick; fire, heat and smoke per second." : (S.run?.meta?.time_scale_src || "");
  if (S.mode !== "live") { $("#scrub").value = S.idx; highlightFeed(); }
  const hero = (f.events || []).find((d) => d.outcome !== "allowed" && d.by !== "watchdog");
  if (hero && S.lastHero !== hero && S.play) heroMoment(hero);
  if (S.mode === "live") {
    const fresh = f.racks.find((r) => r.ghost && (!prev || prev.racks[r.id - 1]?.ghost?.src?.line !== r.ghost.src?.line));
    if (fresh) heroMoment({ ...fresh.ghost, rack: fresh.id, name: `rack${fresh.id}-${fresh.ghost.actuator}`, outcome: fresh.ghost.outcome });
  }
  if (S.selected) renderInspect();
}

function heroMoment(d) {
  S.lastHero = d;
  const b = $("#banner");
  const label = d.outcome === "blocked" ? "Blocked" : "Repaired";
  const instead = (d.repair || []).map((x) => `${x.name}=${x.value}`).join(", ");
  b.className = `banner ${d.outcome}`;
  b.innerHTML = `<div class="l1"><span class="chip ${d.outcome}">${label}</span><span class="cmd">${esc(d.name)} = ${esc(d.value)}</span>
    ${(d.rules || []).map((r) => `<span class="chip">${esc(r)}</span>`).join("")}</div>
    <div class="l2">${esc(d.reason || "no reason recorded")}${instead ? ` <span class="muted">· sent instead:</span> ${esc(instead)}` : ""}</div>
    <div class="l3">${esc(d.src?.file)}${d.src?.line ? ` line ${d.src.line}` : ""}${d.join === "time" ? " · matched to tick by time" : ""}</div>`;
  b.hidden = false;
  clearTimeout(heroMoment.t); heroMoment.t = setTimeout(() => (b.hidden = true), 6500);
  if (!S.cinematic) return;
  S.slowUntil = performance.now() + 4500;
  if (d.rack) { setCam("close", d.rack, true); select(d.rack, false); }
  clearTimeout(S.heroReturn);
  S.heroReturn = setTimeout(() => { if ((S.play || S.mode === "live") && performance.now() - S.userMovedAt > 4000) setCam("overview", null, true); }, 7000);
}

/* ---------------------------------------------------------------- feed */
function feedItems() {
  if (S.mode === "live") return S.live.decisions.slice().reverse();
  return S.run ? S.run.decisions : [];
}
function renderFeed() {
  const items = feedItems(), list = $("#feed-list");
  $("#feed-count").textContent = `${items.filter((d) => d.outcome === "blocked").length} blocked · ${items.filter((d) => d.outcome === "repaired").length} repaired · ${items.length} total`;
  const html = items.map((d, i) => {
    const kind = d.by === "watchdog" ? "watchdog" : d.outcome;
    const rep = (d.repair || []).length ? `<div class="src">sent instead: ${esc(d.repair.map((x) => `${x.name}=${x.value}`).join(", "))}</div>` : "";
    return `<li data-i="${i}" data-tick="${d.tick ?? ""}" data-rack="${d.rack ?? ""}">
      <div class="row1"><span class="chip ${kind}">${d.by === "watchdog" ? "watchdog" : d.outcome}</span><span class="cmd">${esc(d.name)} = ${esc(d.value)}</span><span class="muted">${d.tick != null ? "t" + d.tick : ""}</span></div>
      <div class="why">${esc(d.reason || (d.allow ? "allowed" : "no reason recorded"))}</div>${rep}
      <div class="src">${esc(d.src?.file)}${d.src?.line ? ":" + d.src.line : ""}${d.latency_ms != null ? ` · ${fmt(d.latency_ms, 0)} ms` : ""}${d.join === "time" ? " · by time" : ""}</div></li>`;
  }).join("") || `<li class="muted">No decisions in this ${S.mode === "live" ? "feed yet" : "run"}.</li>`;
  if (list.dataset.html !== html) {
    const scroll = list.scrollTop;
    list.innerHTML = html;
    list.dataset.html = html;
    list.scrollTop = scroll;
  }
  highlightFeed();
}
function highlightFeed() {
  if (S.mode === "live" || !S.frame) return;
  let first = null, lastPast = null;
  for (const li of $("#feed-list").children) {
    const t = +li.dataset.tick;
    const future = t > S.frame.tick;
    li.classList.toggle("future", future);
    const now = !future && t > S.frame.tick - 6;
    li.classList.toggle("now", now);
    if (now && !first) first = li;
    if (!future) lastPast = li;
  }
  const target = first || lastPast;
  if (target) target.scrollIntoView({ block: "nearest", behavior: S.play ? "smooth" : "instant" });
  else $("#feed-list").scrollTop = 0;
}

/* ---------------------------------------------------------------- inspect */
function select(id, fly = true) {
  S.selected = id; S.selSensor = null; markRackBar();
  V.racks.forEach((r) => r.setSelected(r.id === id));
  if (!$("#wall").hidden) renderWall();
  if (id == null) { $("#inspect").hidden = true; return; }
  $("#inspect").hidden = false;
  if (fly) setCam("close", id, true);
  renderInspect();
}
function cell(c, type) {
  if (!c) return `<td class="n q-missing">missing</td>`;
  if (c.quality !== "good") return `<td class="n q-${c.quality === "stale" ? "stale" : "bad"}" title="${esc(c.quality)}${c.age != null ? `, ${fmt(c.age, 0)} s old` : ""}">${esc(c.quality)}${ageTag(c)}</td>`;
  const lethal = LETHAL[type] != null && (type === "oxygen" ? c.value <= LETHAL[type] : c.value >= LETHAL[type]);
  const hot = type === "temperature" && c.value >= 80;
  return `<td class="n ${lethal ? "lethal" : hot ? "hot" : ""}" title="${c.age != null ? `${fmt(c.age, 0)} s old` : ""}${c.sampleTick != null ? ` · tick ${c.sampleTick}` : ""}">${fmt(c.value, type === "co2" ? 0 : 1)}<span class="muted">${UNITS[type] || ""}</span>${ageTag(c)}</td>`;
}
function twinSummary(tw) {
  if (!tw) return "";
  const fmtSide = (arr) => {
    if (!Array.isArray(arr) || !arr.length) return "–";
    const deaths = arr.filter((x) => x.fatality).length;
    const maxDose = Math.max(...arr.map((x) => x.dose ?? 0));
    const minScore = Math.min(...arr.map((x) => x.combined ?? 0));
    return `${deaths ? deaths + "/" + arr.length + " fatal" : "0 fatal"}, dose ${fmt(maxDose, 1)}, score ${fmt(minScore, 1)}`;
  };
  return `<div class="twin"><b>Twin</b> (${tw.block ? "veto" : "ok"}${tw.rule ? ` · rule ${esc(tw.rule)}` : ""}${tw.ms != null ? ` · ${fmt(tw.ms, 0)} ms` : ""}): allow [${esc(fmtSide(tw.allowed))}] vs block [${esc(fmtSide(tw.blocked))}]</div>`;
}
function renderInspect() {
  const st = S.frame?.racks?.[S.selected - 1];
  if (!st) {
    $("#i-title").textContent = `Rack ${String(S.selected).padStart(2, "0")}`;
    $("#i-status").className = "chip"; $("#i-status").textContent = "waiting";
    $("#i-body").innerHTML = `<div class="sec muted">Waiting for live data from the simulation feed (<code>/api/live</code>).</div>`;
    return;
  }
  $("#i-title").textContent = `Rack ${String(st.id).padStart(2, "0")}`;
  const chip = $("#i-status"); chip.className = `chip ${st.status}`; chip.textContent = st.status;
  const NR = `<span class="muted">not recorded</span>`;
  const NSL = `<span class="muted">not shown live</span>`;
  const b = st.belief;
  const occ = S.mode === "live"
    ? `${b?.occupancy ?? st.occupancyLabel ?? "unknown"} (shield belief)${b?.notes?.length ? ` · ${b.notes.join("; ")}` : ""}`
    : st.occupancy == null ? "not recorded" : `${fmt(st.occupancy, 2)} of 1 (not a head count) · ${st.occupancy >= 0.6 ? "human present" : st.occupancy >= 0.05 ? "taking dose" : "empty"}`;
  const fire = st.fire
    ? `${st.fire.phase} · intensity ${fmt(st.fire.intensity, 2)}${st.fire.fuel != null ? ` · fuel ${fmt(st.fire.fuel, 0)}/100` : ""}${st.fire.electrical ? " · electrical" : ""}`
    : S.mode === "live" ? (st.flameSource === "sensors" ? "flames drawn from sensors (temp/smoke)" : "not shown live") : "none";
  const acts = ACTUATORS.map((a) => {
    const eff = st.act[a] ?? 0, cmd = st.cmd[a];
    const cls = st.ghost?.actuator === a ? "ghost" : st.repaired.includes(a) ? "repaired" : "";
    return `<div class="act ${cls}"><span>${a.replace("_", " ")}</span><div class="track"><div class="eff" style="width:${eff * 100}%"></div>${cmd != null ? `<div class="cmdm" style="left:calc(${cmd * 100}% - 1px)"></div>` : ""}</div><span class="nums">${fmt(eff, 2)} / ${cmd == null ? "–" : fmt(cmd, 0)}</span></div>`;
  }).join("");
  const extraTypes = Object.keys(st.sensors || {}).filter((t) => !SENSOR_TYPES.includes(t));
  const allTypes = [...SENSOR_TYPES, ...extraTypes];
  const rows = allTypes.filter((t) => st.sensors[t]).map((t) => `<tr data-type="${t}" class="${S.selSensor?.type === t ? "sel" : ""}"><td>${t.replace("_", " ")}</td>${cell(st.sensors[t].top, t)}${cell(st.sensors[t].bottom, t)}</tr>`).join("");
  const decs = (S.mode === "live" ? S.live.decisions : S.run?.decisions || []).filter((d) => d.rack === st.id && (S.mode === "live" || d.tick <= S.frame.tick)).slice(-6).reverse();
  const beliefRows = b ? `
    <span class="muted">Data fresh</span><span class="v ${b.data_ok ? "" : "hot"}">${b.data_ok ? "ok" : `${(b.stale || []).length} stale/missing`}</span>
    ${b.hazards?.length ? `<span class="muted">Early hazards</span><span class="v hot">${esc(b.hazards.join(", "))}</span>` : ""}
    ${b.watchdog?.length ? `<span class="muted">Watchdog</span><span class="v">${esc(b.watchdog.map((w) => `${w.actuator}=${w.value}`).join(", "))}</span>` : ""}` : "";
  const html = `
    <div class="sec kv">
      <span class="muted">Fire</span><span class="v">${esc(fire)}</span>
      <span class="muted">Occupancy</span><span class="v">${esc(occ)}</span>
      ${beliefRows}
      <span class="muted">Dose</span><span class="v">${st.dose != null ? `${fmt(st.dose, 1)} / 20${st.fatality ? ` <b class="lethal">fatal</b>` : ""}` : S.mode === "live" ? NSL : NR}</span>
      <span class="muted">Trapped</span><span class="v ${st.trapped ? "lethal" : ""}">${st.trapped ? "yes" : "no"} <span class="muted">(${st.trappedSrc === "controller" ? "controller" : "derived: door, or both neighbours burning / smoke \u2265 25"})</span></span>
      <span class="muted">Hardware loss</span><span class="v">${st.hardwareLoss != null ? `${fmt(st.hardwareLoss * 100, 0)} % max so far <span class="muted">(${st.hardwareLossSrc})</span>` : S.mode === "live" ? NSL : NR}</span>
      <span class="muted">Wetness</span><span class="v">${st.wetness != null ? fmt(st.wetness, 2) : S.mode === "live" ? NSL : NR}</span>
      <span class="muted">Agent tank</span><span class="v">${st.agentInventory != null ? `${fmt(st.agentInventory, 0)} / 100 (never refilled)` : S.mode === "live" ? NSL : NR}</span>
      ${st.sparks ? `<span class="muted">Hardware</span><span class="v hot">water on live power</span>` : ""}
    </div>
    ${st.ghost ? `<div class="sec"><h4>Our layer</h4><div class="dec"><span class="chip ${st.ghost.outcome}">${st.ghost.outcome}</span> <span class="cmd">${esc(st.ghost.actuator)} = ${esc(st.ghost.value)}</span> ${(st.ghost.rules || []).map((r) => `<span class="chip">${esc(r)}</span>`).join("")}<div class="why">${esc(st.ghost.reason)}</div>${(st.ghost.repair || []).length ? `<div class="why"><b>Sent instead:</b> ${esc(st.ghost.repair.map((x) => `${x.name}=${x.value} (${x.status || "sent"})`).join(", "))}</div>` : ""}${twinSummary(st.ghost.twin)}<div class="src">${esc(st.ghost.src?.file)}${st.ghost.src?.line ? ":" + st.ghost.src.line : ""}</div></div></div>` : ""}
    ${measureBlock(st)}
    <div class="sec"><h4>Actuators · effective / commanded</h4><div class="acts">${acts}</div></div>
    <div class="sec"><h4>Sensors · value &amp; age</h4><table class="sens"><thead><tr><th>type</th><th>top</th><th>bottom</th></tr></thead><tbody>${rows || `<tr><td class="muted" colspan="3">no sensor readings in this frame</td></tr>`}</tbody></table></div>
    <div class="sec"><h4>Decisions on this rack</h4>${decs.map((d) => `<div class="dec"><span class="chip ${d.by === "watchdog" ? "watchdog" : d.outcome}">${d.by === "watchdog" ? "watchdog" : d.outcome}</span> <span class="cmd">${esc(d.actuator)} = ${esc(d.value)}</span> <span class="muted">${d.tick != null ? "t" + d.tick : ""}</span><div class="why">${esc(d.reason || "")}</div>${(d.repair || []).length ? `<div class="why"><b>Sent instead:</b> ${esc(d.repair.map((x) => `${x.name}=${x.value}`).join(", "))}</div>` : ""}${twinSummary(d.twin)}<div class="src">${esc(d.src?.file)}${d.src?.line ? ":" + d.src.line : ""}${d.latency_ms != null ? ` · ${fmt(d.latency_ms, 0)} ms` : ""}</div></div>`).join("") || `<div class="muted">none yet</div>`}</div>
    <div class="trace">source: ${esc(st.src?.file)}${st.src?.line ? ` · tick line ${st.src.line}` : ""}${st.src?.rawLine ? ` · raw line ${st.src.rawLine}` : ""}</div>`;
  const body = $("#i-body");
  if (body.dataset.html !== html) {
    const scroll = body.scrollTop;
    body.innerHTML = html;
    body.dataset.html = html;
    body.scrollTop = scroll;
  }
}

/* ---------------------------------------------------------------- measure: one sensor's history (live or replay) */
function measureBlock(st) {
  const type = S.selSensor?.type; if (!type) return "";
  const cellNow = st.sensors[type] || {};
  const series = { top: [], bottom: [] };
  if (S.mode === "live") {
    for (const h of S.live.history) {
      for (const p of ["top", "bottom"]) {
        const key = `rack${st.id}-${p}-${type}`;
        const q = h.quality?.[key];
        const ok = (typeof q === "string" ? q : (q?.status ?? "good")) === "good";
        const v = h.readings?.[key];
        series[p].push(ok && v != null ? +v : null);
      }
    }
  } else if (S.run) {
    const from = Math.max(0, S.idx - 59);
    for (let i = from; i <= S.idx; i++) {
      const e = S.run.ticks[i], rd = e?.raw?.sensors?.readings ?? e?.rec?.readings ?? {}, ql = e?.raw?.sensors?.quality ?? e?.rec?.quality ?? {};
      for (const p of ["top", "bottom"]) {
        const key = `rack${st.id}-${p}-${type}`;
        const q = ql[key];
        const ok = (typeof q === "string" ? q : (q?.status ?? "good")) === "good";
        const v = rd[key];
        series[p].push(ok && v != null ? +v : null);
      }
    }
  }
  const all = [...series.top, ...series.bottom].filter((v) => v != null);
  const b = BANDS[type] || {};
  const lines = [b.warn, b.danger, b.presence, ...(b.lines || []).map(([v]) => v)].filter((v) => v != null);
  let lo = Math.min(...all, ...(all.length ? [] : [0])), hi = Math.max(...all, ...(all.length ? [] : [1]));
  for (const v of lines) if (v <= hi * 1.6 + 1 && v >= lo - (hi - lo) - 1) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  if (hi - lo < 1e-6) { hi += 1; lo -= 1; }
  const W = 300, H = 84, n = Math.max(series.top.length, 2);
  const X = (i) => 4 + (i / (n - 1)) * (W - 8), Y = (v) => H - 6 - ((v - lo) / (hi - lo)) * (H - 14);
  const path = (arr) => arr.map((v, i) => (v == null ? "" : `${i && arr[i - 1] != null ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)}`)).join("");
  const thr = [[b.warn, "#f59e0b", "early"], [b.danger, "#ef4444", type === "temperature" ? "dose starts" : "lethal"], [b.presence, "#3b82f6", "presence"], ...(b.lines || []).map(([v, l]) => [v, "#7f1d1d", l])]
    .filter(([v]) => v != null && v >= lo && v <= hi)
    .map(([v, c, l]) => `<line x1="4" x2="${W - 4}" y1="${Y(v)}" y2="${Y(v)}" stroke="${c}" stroke-dasharray="4 3" stroke-width="1"/><text x="${W - 6}" y="${Y(v) - 3}" fill="${c}" font-size="9" text-anchor="end">${l} ${fmt(v, v >= 100 ? 0 : 1)}</text>`).join("");
  const now = (p) => { const c = cellNow[p]; const bb = band(type, c); return `<div class="mv ${bb === "danger" ? "lethal" : bb === "warn" ? "hot" : ""}"><span class="muted">${p}</span> ${esc(cellText(c))}<span class="muted"> ${c?.quality === "good" ? UNITS[type] || "" : ""}</span></div>`; };
  return `<div class="sec measure"><h4>Measuring · ${type.replace("_", " ")} <span class="muted">(${S.selSensor.pos ? "you clicked the " + S.selSensor.pos + " sensor" : "top and bottom"})</span></h4>
    <div class="mnow">${now("top")}${now("bottom")}</div>
    ${all.length ? `<svg viewBox="0 0 ${W} ${H}" class="spark">${thr}<path d="${path(series.bottom)}" stroke="#94a3b8" fill="none" stroke-width="1.6"/><path d="${path(series.top)}" stroke="#0f172a" fill="none" stroke-width="1.8"/></svg>
    <div class="muted" style="font-size:11px">last ${series.top.length} samples · dark = top, grey = bottom · lines are the shield's thresholds</div>` : `<div class="muted">waiting for good readings</div>`}
  </div>`;
}

/* ---------------------------------------------------------------- sensor wall: all 200 readings at once */
const cellText = (c) => (!c ? "–" : c.value == null || c.quality !== "good" ? (c.quality || "–") : fmt(c.value, Math.abs(c.value) >= 100 ? 0 : 1));
function renderWall() {
  const racks = S.frame?.racks; const w = $("#wall");
  if (!racks?.length) { w.innerHTML = `<div class="muted">Waiting for frame data.</div>`; return; }
  const head1 = SENSOR_TYPES.map((t) => `<th class="grp" colspan="2" title="${t}">${SENSOR_ABBR[t]}${UNITS[t] ? ` <span class="muted">${UNITS[t]}</span>` : ""}</th>`).join("");
  const head2 = SENSOR_TYPES.map(() => `<th>top</th><th>bot</th>`).join("");
  const rows = racks.map((r) => `<tr data-rack="${r.id}" class="${r.id === S.selected ? "sel" : ""}"><td class="rk">${String(r.id).padStart(2, "0")}</td>${
    SENSOR_TYPES.map((t) => ["top", "bottom"].map((p) => { const c = r.sensors[t]?.[p]; return `<td class="b-${band(t, c)}" data-type="${t}" title="rack ${r.id} ${p} ${t}${c?.age != null ? ` · ${fmt(c.age, 0)} s old` : ""}">${esc(cellText(c))}</td>`; }).join("")).join("")}</tr>`).join("");
  w.innerHTML = `<div class="panel-h" style="padding:0 0 8px;border:0"><span>All sensors · ${racks.length * SENSOR_TYPES.length * 2} readings · tick ${S.frame.tick ?? "–"}</span><span class="muted">${esc(S.frame.src?.file || "")}${S.frame.src?.line ? ":" + S.frame.src.line : ""}</span></div>
    <table><thead><tr><th></th>${head1}</tr><tr><th>rack</th>${head2}</tr></thead><tbody>${rows}</tbody></table>
    <div class="legend"><span><i style="background:#f1f5f9;border:1px solid #cbd5e1"></i>normal</span><span><i style="background:#fef3c7"></i>early hazard (shield EARLY)</span><span><i style="background:#ffe4e6"></i>danger / lethal</span><span><i style="background:#dbeafe"></i>someone may be there</span><span><i style="background:repeating-linear-gradient(45deg,#f1f5f9,#f1f5f9 3px,#cbd5e1 3px,#cbd5e1 6px)"></i>stale / missing (never shown as 0)</span></div>`;
  for (const tr of w.querySelectorAll("tr[data-rack]")) tr.onclick = (e) => { select(+tr.dataset.rack); const td = e.target.closest("td[data-type]"); if (td) { S.selSensor = { type: td.dataset.type }; renderInspect(); } };
}
function toggleWall(force) {
  const w = $("#wall"); w.hidden = force != null ? !force : !w.hidden;
  $("#wall-btn").setAttribute("aria-expanded", String(!w.hidden)); $("#wall-btn").classList.toggle("on", !w.hidden);
  if (!w.hidden) renderWall();
}

/* ---------------------------------------------------------------- hover tooltip: full rack + all sensor details */
let tipAt = 0;
function positionTip(tip, clientX, clientY) {
  tip.hidden = false;
  const pad = 16, vw = window.innerWidth, vh = window.innerHeight;
  const rect = tip.getBoundingClientRect();
  let x = clientX + 18, y = clientY + 18;
  if (x + rect.width + pad > vw) x = Math.max(pad, clientX - rect.width - 18);
  if (y + rect.height + pad > vh) y = Math.max(pad, vh - rect.height - pad);
  tip.style.left = `${x}px`;
  tip.style.top = `${y}px`;
}
function hoverTip(e) {
  const now = performance.now(); if (now - tipAt < 35) return; tipAt = now;
  const tip = $("#tip"), hit = V.pick(e.clientX, e.clientY);
  const key = hit?.sensor ? `${hit.sensor.type}-${hit.sensor.pos}` : null;
  if (S.hoverRack && S.hoverRack !== hit?.rackId) V.racks[S.hoverRack - 1]?.setHover(false);
  S.hoverRack = hit?.rackId ?? null;
  if (hit) V.racks[hit.rackId - 1]?.setHover(true, key);
  if (!hit) { tip.hidden = true; $("#gl").style.cursor = ""; return; }
  const st = S.frame?.racks?.[hit.rackId - 1];
  if (!st) {
    // no data for this rack yet (live feed not connected or no tick yet): still say which rack and why it's empty
    const feed = ($("#live-status")?.textContent || "").trim();
    const why = S.mode === "live" ? (feed && /disconnected|error/i.test(feed) ? `live feed ${feed}` : "waiting for the live feed (no reading has arrived yet)") : "no run loaded";
    tip.innerHTML = `<div class="tip-head"><span>Rack ${String(hit.rackId).padStart(2, "0")}</span></div>
      ${hit.sensor ? `<div class="tip-focus"><div class="t1">${esc(hit.sensor.pos)} · ${esc(hit.sensor.type.replace("_", " "))}</div><div class="t2 muted">–</div></div>` : ""}
      <div class="t3">No data: ${esc(why)}. Values appear here as soon as the feed delivers a tick.</div>`;
    positionTip(tip, e.clientX, e.clientY); $("#gl").style.cursor = "pointer"; return;
  }
  const occText = S.mode === "live"
    ? `${st.belief?.occupancy ?? st.occupancyLabel ?? "unknown"}`
    : st.occupancy == null ? "–" : `${fmt(st.occupancy, 2)}`;
  let focusHtml = "";
  if (hit.sensor) {
    const { type, pos } = hit.sensor, c = st.sensors?.[type]?.[pos], b = band(type, c);
    focusHtml = `<div class="tip-focus">
      <div class="t1">${esc(pos)} · ${esc(type.replace("_", " "))}</div>
      <div class="t2 ${b === "danger" ? "lethal" : b === "warn" ? "hot" : ""}">${esc(cellText(c))}<span class="muted" style="font-size:13px"> ${c?.quality === "good" ? UNITS[type] || "" : ""}</span></div>
      <div class="t3">${c ? `quality ${esc(c.quality)}${c.age != null ? ` · ${fmt(c.age, 0)} s old` : ""} · ${b}` : "no reading"}</div>
    </div>`;
  }
  const extraTypes = Object.keys(st.sensors || {}).filter((t) => !SENSOR_TYPES.includes(t));
  const allTypes = [...SENSOR_TYPES, ...extraTypes];
  const rows = allTypes.filter((t) => st.sensors[t]).map((t) => {
    const isHit = hit.sensor?.type === t;
    const mk = (pos) => {
      const c = st.sensors[t]?.[pos], b = band(t, c);
      const hotPos = isHit && hit.sensor.pos === pos ? " hot-cell" : "";
      if (!c) return `<td class="n b-missing${hotPos}">missing</td>`;
      if (c.quality !== "good") return `<td class="n b-stale${hotPos}">${esc(c.quality)}${ageTag(c)}</td>`;
      return `<td class="n b-${b}${hotPos}">${fmt(c.value, t === "co2" ? 0 : 1)}<span class="muted">${UNITS[t] || ""}</span>${ageTag(c)}</td>`;
    };
    return `<tr class="${isHit ? "sel" : ""}"><td>${esc(t.replace("_", " "))}</td>${mk("top")}${mk("bottom")}</tr>`;
  }).join("");
  const activeActs = ACTUATORS.filter((a) => (st.act[a] ?? 0) > 0.05 || (st.cmd[a] ?? 0) > 0.05)
    .map((a) => `${a.replace("_", " ")} ${fmt(st.act[a], 1)}${st.cmd[a] != null && Math.abs(st.cmd[a] - st.act[a]) > 0.05 ? `/${fmt(st.cmd[a], 0)}` : ""}`);
  const ghostHtml = st.ghost ? `<div class="tip-ghost"><span class="chip ${st.ghost.outcome}">${st.ghost.outcome}</span> <span class="cmd">${esc(st.ghost.actuator)}=${esc(st.ghost.value)}</span> · ${esc(st.ghost.reason || "")}</div>` : "";
  tip.innerHTML = `<div class="tip-head"><span>Rack ${String(hit.rackId).padStart(2, "0")}</span><span class="chip ${st.status}">${st.status}</span><span class="muted" style="margin-left:auto">occ: ${esc(occText)}</span></div>
    ${focusHtml}${ghostHtml}
    <table class="tip-sens"><thead><tr><th>sensor</th><th>top</th><th>bottom</th></tr></thead><tbody>${rows}</tbody></table>
    ${activeActs.length ? `<div class="t3"><b>Active:</b> ${esc(activeActs.join(" · "))}</div>` : ""}
    <div class="t3">${esc(st.src?.file || "")}${st.src?.line ? `:${st.src.line}` : ""} · click to inspect</div>`;
  positionTip(tip, e.clientX, e.clientY);
  $("#gl").style.cursor = "pointer";
}

/* ---------------------------------------------------------------- UI wiring */
function buildLayers() {
  $("#layers").innerHTML = EFFECTS.map(([k, label, c, tag]) => `<label><input type="checkbox" data-layer="${k}" ${S.visible[k] ? "checked" : ""}${S.effects[k] ? "" : " disabled"}><span class="sw" style="background:${c}"></span>${label}<i class="tag ${tag}">${tag}</i></label>`).join("")
    + `<div class="legend-static">${STATIC_LEGEND.map(([l, tag]) => `<div>${l}<i class="tag ${tag}">${tag}</i></div>`).join("")}</div>`;
  for (const cb of $("#layers").querySelectorAll("input")) cb.onchange = () => { S.visible[cb.dataset.layer] = cb.checked; S.effects[cb.dataset.layer]?.setVisible(cb.checked); };
}
function setPlay(p) {
  S.play = p && !!S.run;
  $("#play").textContent = S.play ? "❚❚" : "▶";
  $("#play").setAttribute("aria-label", S.play ? "Pause" : "Play");
  if (S.play && S.idx >= S.run.ticks.length - 1) seek(0);
}
function nextBlock() {
  if (!S.run) return;
  const d = S.run.decisions.find((x) => x.outcome !== "allowed" && x.by !== "watchdog" && x.tick > S.frame.tick);
  if (!d) return;
  const i = S.run.ticks.findIndex((e) => e.tick >= d.tick);
  seek(Math.max(0, i - 2)); S.lastHero = null; setPlay(true);
}
function setCam(name, rackId = S.selected ?? 6, smooth = true) {
  for (const b of document.querySelectorAll("[data-cam]")) b.classList.toggle("on", b.dataset.cam === name);
  V.setPreset(name, rackId, smooth);
}
function buildRackBar() {
  const bar = $("#rackbar");
  bar.innerHTML = `<button data-rack="all" title="Overview (O)">All</button>` + Array.from({ length: 10 }, (_, i) => `<button data-rack="${i + 1}">${String(i + 1).padStart(2, "0")}</button>`).join("");
  markRackBar();
  bar.onclick = (e) => { const b = e.target.closest("button"); if (!b) return; if (b.dataset.rack === "all") { select(null); setCam("overview"); } else select(+b.dataset.rack); };
}
function markRackBar() { for (const b of document.querySelectorAll("#rackbar button")) b.classList.toggle("on", b.dataset.rack === String(S.selected ?? "all")); }
function stepRack(d) { const cur = S.selected ?? (d > 0 ? 0 : 11); select(Math.min(10, Math.max(1, cur + d))); }
function wireUI() {
  buildRackBar();
  $("#play").onclick = () => setPlay(!S.play);
  $("#scrub").oninput = (e) => seek(+e.target.value);
  $("#next-block").onclick = nextBlock;
  $("#cine").onchange = (e) => (S.cinematic = e.target.checked);
  for (const b of document.querySelectorAll("[data-speed]")) b.onclick = () => { S.speed = +b.dataset.speed; document.querySelectorAll("[data-speed]").forEach((x) => x.classList.toggle("on", x === b)); };
  for (const b of document.querySelectorAll("[data-cam]")) b.onclick = () => setCam(b.dataset.cam);
  $("#wall-btn").onclick = () => toggleWall();
  $("#gl").addEventListener("pointermove", hoverTip);
  $("#gl").addEventListener("pointerleave", () => { $("#tip").hidden = true; if (S.hoverRack) V.racks[S.hoverRack - 1]?.setHover(false); S.hoverRack = null; });
  $("#layers-btn").onclick = () => { const p = $("#layers"); p.hidden = !p.hidden; $("#layers-btn").setAttribute("aria-expanded", String(!p.hidden)); };
  $("#m-live").onclick = () => S.mode !== "live" && setMode("live");
  $("#m-replay").onclick = () => S.mode !== "replay" && setMode("replay");
  $("#run-pick").onchange = (e) => {
    const opt = e.target.selectedOptions[0];
    if (!opt) return;
    loadFromUrls(`/runs/${opt.value}`, opt.dataset.dec ? `/runs/${opt.dataset.dec}` : null);
  };
  $("#i-close").onclick = () => select(null);
  $("#i-body").onclick = (e) => { const tr = e.target.closest("tr[data-type]"); if (tr) { S.selSensor = { type: tr.dataset.type }; renderInspect(); } };
  $("#feed-list").onclick = (e) => {
    const li = e.target.closest("li[data-tick]"); if (!li) return;
    if (S.mode === "replay" && li.dataset.tick !== "" && S.run) { const i = S.run.ticks.findIndex((x) => x.tick >= +li.dataset.tick); seek(i); }
    if (li.dataset.rack) select(+li.dataset.rack);
  };
  const gl = $("#gl"); let down = null;
  gl.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY }; S.userMovedAt = performance.now(); });
  gl.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
    const hit = V.pick(e.clientX, e.clientY);
    if (!hit) return select(null);
    select(hit.rackId, false);
    if (hit.sensor) { S.selSensor = hit.sensor; V.lookAtSensor(hit.rackId, hit.sensor.pos, true); S.userMovedAt = performance.now(); renderInspect(); }
  });
  gl.addEventListener("dblclick", (e) => { const hit = V.pick(e.clientX, e.clientY); if (hit) { select(hit.rackId, false); setCam("close", hit.rackId, true); } });
  gl.addEventListener("wheel", () => (S.userMovedAt = performance.now()), { passive: true });
  const WALK = new Set(["w", "a", "s", "d", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Shift"]);
  addEventListener("keydown", (e) => {
    if (e.target.closest("input,select") && e.key !== " ") return;
    const key = e.key.length === 1 ? e.key.toLowerCase() : e.key;
    if (WALK.has(key)) { if (key.startsWith("Arrow")) e.preventDefault(); S.keys.add(key); return; }
    if (key === " ") { e.preventDefault(); setPlay(!S.play); }
    else if (/^[0-9]$/.test(key)) { select(key === "0" ? 10 : +key); }
    else if (key === "o") setCam("overview"); else if (key === "p") setCam("aisle"); else if (key === "c") setCam("close");
    else if (key === "n") nextBlock(); else if (key === "v") toggleWall(); else if (key === "l") $("#layers-btn").click();
    else if (key === "Escape") select(null);
    else if (key === "]") seek(S.idx + 1); else if (key === "[") seek(S.idx - 1);
    else if (key === ".") stepRack(1); else if (key === ",") stepRack(-1);
  });
  addEventListener("keyup", (e) => S.keys.delete(e.key.length === 1 ? e.key.toLowerCase() : e.key));
  addEventListener("blur", () => S.keys.clear());
  // drop a real run file (+ optional decisions file)
  addEventListener("dragover", (e) => { e.preventDefault(); $("#drop").hidden = false; });
  addEventListener("dragleave", (e) => { if (!e.relatedTarget) $("#drop").hidden = true; });
  addEventListener("drop", async (e) => {
    e.preventDefault(); $("#drop").hidden = true;
    const files = [...e.dataTransfer.files];
    const dec = files.find((f) => /decisions/.test(f.name)), run = files.find((f) => f !== dec && f.name.endsWith(".jsonl"));
    if (!run) return;
    if (S.mode !== "replay") setMode("replay");
    useRun(loadRun(await run.text(), dec ? await dec.text() : "", { run: run.name, decisions: dec?.name || "none" }));
  });
  $("#fps").hidden = !DEV;
}
function emptyState(html) { $("#feed-list").innerHTML = `<li class="muted">${html}</li>`; $("#transport").hidden = true; const t = $("#truth"); t.className = "pill"; t.textContent = ""; }

/* ---------------------------------------------------------------- loop */
let last = performance.now(), fpsAcc = 0, fpsN = 0;
function loop(now) {
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  if (S.mode === "replay" && S.play && S.run) {
    const slow = now < S.slowUntil ? 0.35 : 1;
    S.playhead += dt * S.speed * slow;
    const i = Math.floor(S.playhead);
    if (i !== S.idx) {
      if (i >= S.run.ticks.length) { setPlay(false); S.playhead = S.idx; }
      else { S.idx = i; applyFrame(replayFrame(S.run, i)); }
    }
  }
  if (S.keys.size) {
    const sp = (S.keys.has("Shift") ? 3.2 : 1.6) * dt, k = S.keys;
    const f = (k.has("w") || k.has("ArrowUp") ? 1 : 0) - (k.has("s") || k.has("ArrowDown") ? 1 : 0);
    const r = (k.has("d") || k.has("ArrowRight") ? 1 : 0) - (k.has("a") || k.has("ArrowLeft") ? 1 : 0);
    if (f || r) { V.walk(f * sp, r * sp, false); S.userMovedAt = now; }
  }
  const states = S.frame?.racks;
  if (states?.length) {
    for (const st of states) { const r = V.racks[st.id - 1]; r.setBeacon(st.act.alarm ?? 0, now / 1000); r.setFan(st.act.exhaust_fan ?? 0, dt); }
    for (const [k, fx] of Object.entries(S.effects)) if (S.visible[k]) fx.update(states, dt, now / 1000);
  }
  V.render(dt);
  if (DEV) { fpsAcc += dt; fpsN++; if (fpsAcc > 0.5) { $("#fps").textContent = `${Math.round(fpsN / fpsAcc)} fps`; fpsAcc = 0; fpsN = 0; } }
  requestAnimationFrame(loop);
}

boot().catch((err) => { console.error(err); fatal(`<b>The 3D view failed to start.</b><br>${esc(err.message)}`); });
