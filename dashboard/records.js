/* Decision records: parse, normalise and summarise. No DOM, so tests can run it in Node too.
 * Schema: dashboard/SCHEMA.md (draft). Also reads the current shield/proxy.py log lines and maps them. */
(function (root) {
  "use strict";
  var DECISIONS = ["allow", "modify", "block", "timeout", "watchdog"];
  var RACKS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];
  // Hazard bands when a record carries no `hazard`: the watchdog's early thresholds and Siemens' alert
  // thresholds as used in shield/belief.py (EARLY, and smoke 20 / temp 60). Proxy lines only.
  var RISING = { smoke: 5, temperature: 45 }, FIRE = { smoke: 20, temperature: 60 };

  function rackNum(r) {
    if (typeof r === "number") return r;
    var m = /(\d+)/.exec(String(r == null ? "" : r));
    return m ? +m[1] : null;
  }

  /* Map one line of the current proxy log (shield/proxy.py) to the draft record. Fields the proxy
   * does not log yet (tick, evidence age, futures, series) stay absent and render as "not recorded". */
  function fromProxyLine(p) {
    var m = /^rack(\d+)-(.+)$/.exec(p.name || "") || [];
    var b = p.belief || {};
    var stale = b.stale || [];
    var decision = p.by === "watchdog" ? "watchdog" : p.allow ? "allow" : (p.repair && p.repair.length ? "modify" : "block");
    var ages = b.ages || {};
    var evidence = Object.keys(b.peak || {}).map(function (k) {
      var names = stale.filter(function (s) { return s.indexOf(k) >= 0; });
      var age = names.reduce(function (m, n) { return ages[n] != null && (m == null || ages[n] > m) ? ages[n] : m; }, null);
      var e = { sensor: k, value: b.peak[k], quality: b.peak[k] == null ? "missing" : names.length ? "stale" : "good" };
      if (age != null) e.age_s = age;
      return e;
    });
    return {
      // sim tick: the record's own, else the belief's newest sample tick (2.3), else the one the observer saw
      tick: p.tick != null ? p.tick : b.tick != null ? b.tick : (p.tick_observed != null ? p.tick_observed : null),
      tick_observed: p.tick == null && b.tick == null && typeof p.tick_observed === "number",
      rack: b.rack != null ? b.rack : (m[1] ? +m[1] : null),
      command: { actuator: m[2] || p.name, value: p.value },
      decision: decision,
      forwarded: (p.repair || []).map(function (r) {
        return { actuator: String(r.name).replace(/^rack\d+-/, ""), value: r.value, status: r.status };
      }),
      reason: p.reason || "",
      rules: (p.rules || []).map(function (id) {
        // T-TWIN-OK always passed; T-TWIN is the twin's block. Others: the proxy does not say which one failed.
        return { id: id, verdict: id === "T-TWIN-OK" ? "pass" : id === "T-TWIN" ? "fail" : p.allow ? "pass" : (p.rules.indexOf("T-TWIN") >= 0 ? "pass" : "fail") };
      }),
      futures: twinFutures(p.twin),
      evidence: evidence,
      occupancy: b.occupancy || "unknown",
      data_fresh: b.data_ok,
      by: p.by,
      source_format: "proxy",
      run: p.run,                                   // observer: which simulator run in a log that spans restarts
    };
  }

  /* The twin's rollouts (shield/twin.py judge) → the two futures. Each branch shows its worst sample:
   * lowest Siemens combined score. Harm = a fatality or any exposure dose. */
  function twinFutures(t) {
    if (!t || !t.allowed || !t.blocked || !t.allowed.length || !t.blocked.length) return undefined;
    function worst(list) { return list.reduce(function (w, x) { return !w || x.combined < w.combined ? x : w; }, null); }
    function fut(list) {
      var w = worst(list), harm = !!w.fatality || w.dose > 0;
      var outcome = w.fatality ? "fatal" : w.dose > 0 ? "dose " + w.dose : "0 harm";
      return { outcome: outcome, harm: harm,
        detail: "Worst of " + list.length + " plausible states · combined score " + w.combined +
          (w.hw_loss ? " · hardware loss " + w.hw_loss : "") };
    }
    return { allowed: fut(t.allowed), blocked: fut(t.blocked), twin_ms: t.ms, twin_rule: t.rule };
  }

  function normalise(rec) {
    var r = rec && rec.command === undefined && rec.name !== undefined ? fromProxyLine(rec) : Object.assign({}, rec);
    r.rack = rackNum(r.rack);
    if (r.tick == null && typeof r.tick_observed === "number") { r.tick = r.tick_observed; r.tick_observed = true; }
    if (DECISIONS.indexOf(r.decision) < 0) throw new Error("unknown decision " + JSON.stringify(r.decision));
    if (!r.command || !r.command.actuator) throw new Error("record without command.actuator");
    r.forwarded = r.forwarded || [];
    r.rules = (r.rules || []).slice().sort(function (a, b) { return (a.verdict === "fail" ? 0 : 1) - (b.verdict === "fail" ? 0 : 1); });
    r.evidence = r.evidence || [];
    r.occupancy = r.occupancy || "unknown";
    return r;
  }

  /* Parse JSONL text. Bad lines are skipped and counted, never guessed. Each record keeps its line number. */
  function parseJsonl(text) {
    var records = [], skipped = [];
    String(text || "").split(/\r?\n/).forEach(function (line, i) {
      if (!line.trim()) return;
      try { var r = normalise(JSON.parse(line)); r.line = i + 1; records.push(r); }
      catch (e) { skipped.push({ line: i + 1, error: String(e.message || e) }); }
    });
    return { records: records, skipped: skipped };
  }

  /* The live layer never sees true state: drop it from every series unless this is a replay. */
  function stripTrue(r) {
    if (!r.series) return r;
    var s = {};
    Object.keys(r.series).forEach(function (q) {
      var c = Object.assign({}, r.series[q]); delete c.true; s[q] = c;
    });
    return Object.assign({}, r, { series: s });
  }

  function cmdText(c) { return c ? c.actuator + "=" + c.value : ""; }

  function presenceOf(r) {
    for (var i = 0; i < r.evidence.length; i++) {
      var e = r.evidence[i];
      if (/presence|proximity|occupancy/.test(e.sensor)) return { quality: e.quality || "missing", age: e.age_s };
    }
    return null;
  }

  function hazardOf(r) {
    if (r.hazard) return r.hazard;
    var v = {};
    r.evidence.forEach(function (e) { if (e.value != null) v[e.sensor] = e.value; });
    if (v.smoke >= FIRE.smoke || v.temperature >= FIRE.temperature) return "fire";
    if (v.smoke >= RISING.smoke || v.temperature >= RISING.temperature) return "rising";
    return r.evidence.length ? "none" : null;
  }

  /* Latest known state per rack, from the newest record for that rack. A rack with no record is
   * unknown (counts as occupied) with a missing presence reading. */
  function rackStates(records) {
    return RACKS.map(function (n) {
      var last = null;
      records.forEach(function (r) { if (r.rack === n && (!last || order(r) >= order(last))) last = r; });
      if (!last) return { rack: n, occupancy: "unknown", hazard: "none", presence: { quality: "missing" }, lastDecision: null, known: false };
      return { rack: n, occupancy: last.occupancy, hazard: hazardOf(last) || "none", presence: presenceOf(last) || { quality: "missing" }, lastDecision: last.decision, known: true };
    });
  }

  // Run first (ticks restart at 0 when the simulator restarts), then tick.
  function order(r) { return (r.run || 0) * 1e7 + (r.tick != null ? r.tick : -1); }

  /* Newest first: by run (a log can span simulator restarts, where ticks start at 0 again), then tick,
   * then by line or arrival order for equal or missing ticks. */
  function newestFirst(records) {
    return records.slice().sort(function (a, b) {
      return (order(b) - order(a)) || ((b.line || b.seq || 0) - (a.line || a.seq || 0));
    });
  }

  function counts(records) {
    var c = { allow: 0, modify: 0, block: 0, timeout: 0, watchdog: 0 };
    records.forEach(function (r) { c[r.decision]++; });
    return c;
  }

  /* All records mocked → MOCKED; any unmocked record mixed in → still MOCKED (a mixed number is not real). */
  function provenance(records) {
    if (!records.length) return "MOCKED";
    return records.every(function (r) { return r.provenance === "REAL" || (r.provenance == null && r.source_format === "proxy"); }) ? "REAL" : "MOCKED";
  }

  /* [from, to] index ranges where the measured channel has no reading (null). */
  function gaps(arr) {
    var out = [], start = null;
    (arr || []).forEach(function (v, i) {
      if (v == null && start == null) start = i;
      if (v != null && start != null) { out.push([start - 0.5 < 0 ? 0 : start - 0.5, i - 0.5]); start = null; }
    });
    if (start != null) out.push([start - 0.5 < 0 ? 0 : start - 0.5, arr.length - 1]);
    return out;
  }

  function seriesMax(channels) {
    var m = 0;
    Object.keys(channels).forEach(function (k) { (channels[k] || []).forEach(function (v) { if (v != null && v > m) m = v; }); });
    return m > 0 ? m * 1.1 : 1;
  }

  /* Hazard from live plant readings (observer), same thresholds as hazardOf. */
  function plantHazard(sensors) {
    function mx(t) { var s = sensors && sensors[t]; if (!s) return null; var v = null;
      Object.keys(s).forEach(function (p) { if (s[p].quality === "good" && s[p].value != null && (v == null || s[p].value > v)) v = s[p].value; }); return v; }
    var sm = mx("smoke"), te = mx("temperature");
    if (sm >= FIRE.smoke || te >= FIRE.temperature) return "fire";
    if (sm >= RISING.smoke || te >= RISING.temperature) return "rising";
    return "none";
  }
  function plantPresence(sensors) {
    var s = sensors && (sensors.proximity || sensors.presence); if (!s) return { quality: "missing" };
    var worst = null; Object.keys(s).forEach(function (p) { var q = s[p];
      var rank = { missing: 2, stale: 1, good: 0 }[q.quality] || 0;
      if (!worst || rank > worst.rank || (rank === worst.rank && (q.age_s || 0) > (worst.age || 0))) worst = { rank: rank, quality: q.quality, age: q.age_s }; });
    return worst ? { quality: worst.quality, age: worst.age } : { quality: "missing" };
  }

  var api = { DECISIONS: DECISIONS, RACKS: RACKS, normalise: normalise, fromProxyLine: fromProxyLine, parseJsonl: parseJsonl,
    stripTrue: stripTrue, cmdText: cmdText, rackStates: rackStates, newestFirst: newestFirst, counts: counts,
    provenance: provenance, gaps: gaps, seriesMax: seriesMax, hazardOf: hazardOf, presenceOf: presenceOf,
    plantHazard: plantHazard, plantPresence: plantPresence, twinFutures: twinFutures };
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.Records = api;
})(this);
