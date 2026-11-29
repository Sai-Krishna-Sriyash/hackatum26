/* Second Sight decision dashboard. React 18 UMD + Shield Console components (window.Shield). No build step.
 * Inputs:
 *   served by dashboard/observer.py → live: plant, layer, agent and model, all at once (auto-detected)
 *   ?fixture=<name> → replay of fixtures/<name>.jsonl (automated tests only; scripted, shows MOCKED)
 *   ?api=<url>    → live decisions only: polls <url>/decisions
 *   a .jsonl dropped on the page or picked with "Open log" → replay
 * Also: ?theme=light, ?select=<tick>, ?view=system. */
(function () {
  "use strict";
  var React = window.React, h = React.createElement, S = window.Shield, R = window.Records;
  var useState = React.useState, useEffect = React.useEffect, useMemo = React.useMemo, useRef = React.useRef, useCallback = React.useCallback;
  var WORD = { allow: "Allow", modify: "Modify", block: "Block", timeout: "Timeout", watchdog: "Watchdog" };
  var SOURCES = [["plant", "Plant"], ["belief", "Belief"], ["layer", "Layer"], ["agent", "Agent"], ["model", "Model"]];
  var REPLY = { applied: "allow", modified: "modify", blocked: "block" };   // agent's view of our reply
  var POLL_MS = 1000;
  var q = new URLSearchParams(location.search);

  function rackName(n) { return n == null ? "Rack ?" : "Rack " + n; }
  function tickText(t) { return t == null ? "t=?" : "t=" + t; }
  function keyOf(r) { return (r.source || "") + ":" + (r.seq || r.line) + ":" + r.tick; }
  function getJSON(url) { return fetch(url, { cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error(url + ": HTTP " + r.status); return r.json(); }); }

  /* ---------- data sources ---------- */
  var EMPTY = { mode: "none", label: "", records: [], skipped: [], error: null, obs: null, events: [] };
  function useSource() {
    var st = useState(EMPTY), state = st[0], set = st[1];
    var stopRef = useRef(null);

    var load = useCallback(function (text, label) {
      if (stopRef.current) stopRef.current();
      var p = R.parseJsonl(text);
      p.records.forEach(function (r) { r.source = label; });
      set(Object.assign({}, EMPTY, { mode: "replay", label: label, records: p.records, skipped: p.skipped }));
    }, []);

    useEffect(function () {
      var fixture = q.get("fixture"), api = q.get("api"), stopped = false, timer;
      function stop() { stopped = true; clearTimeout(timer); }
      stopRef.current = stop;
      if (fixture) {
        if (!/^[a-z0-9-]+$/.test(fixture)) { set(Object.assign({}, EMPTY, { mode: "disconnected", error: "Bad fixture name." })); return stop; }
        fetch("fixtures/" + fixture + ".jsonl").then(function (r) {
          if (!r.ok) throw new Error("fixtures/" + fixture + ".jsonl: HTTP " + r.status); return r.text();
        }).then(function (t) { load(t, fixture + ".jsonl"); })
          .catch(function (e) { set(Object.assign({}, EMPTY, { mode: "disconnected", error: String(e.message || e) })); });
        return stop;
      }
      var all = [], seen = {}, events = [], sinceSeq = 0, sinceEv = 0;
      function addDecisions(list) {
        list.forEach(function (raw) {
          var p = R.parseJsonl(JSON.stringify(raw));
          p.records.forEach(function (r) {
            r = R.stripTrue(r); r.source = "live"; r.seq = raw.seq;
            var k = raw.seq != null ? "s" + raw.seq : JSON.stringify([r.tick, r.rack, r.command, r.decision]);
            if (seen[k]) return; seen[k] = 1; r.line = all.length + 1; all.push(r);
          });
          if (raw.seq > sinceSeq) sinceSeq = raw.seq;
        });
      }
      if (api) {
        // Decisions only, from any server with a /decisions route. Live never shows true state.
        (function poll() {
          fetch(api.replace(/\/$/, "") + "/decisions", { cache: "no-store" }).then(function (r) {
            if (!r.ok) throw new Error("HTTP " + r.status); return r.text();
          }).then(function (text) {
            // JSON array or JSONL, both accepted
            var t = text.trim(), list = t.charAt(0) === "[" ? JSON.parse(t) : t.split(/\r?\n/).filter(Boolean).map(function (l) { return JSON.parse(l); });
            addDecisions(list);
            if (!stopped) set(Object.assign({}, EMPTY, { mode: "live", label: api, records: all.slice() }));
          }).catch(function (e) { if (!stopped) set(function (s) { return Object.assign({}, s, { mode: "disconnected", label: api, error: String(e.message || e) }); }); })
            .then(function () { if (!stopped) timer = setTimeout(poll, POLL_MS); });
        })();
        return stop;
      }
      // No parameter: try the observer that serves this page.
      (function poll() {
        Promise.all([getJSON("api/state"), getJSON("decisions?since_seq=" + sinceSeq), getJSON("api/events?limit=300&since=" + sinceEv)])
          .then(function (res) {
            var obs = res[0];
            if (obs.seq < sinceEv) { all = []; seen = {}; events = []; sinceSeq = 0; sinceEv = 0; }  // observer restarted
            addDecisions(res[1]);
            res[2].forEach(function (e) { if (e.seq > sinceEv) sinceEv = e.seq; if (e.source !== "layer") events.push(e); });
            if (events.length > 600) events = events.slice(-600);
            if (!stopped) set({ mode: "live", label: "observer", records: all.slice(), skipped: [], error: null, obs: obs, events: events.slice() });
          })
          .catch(function (e) {
            if (stopped) return;
            set(function (s) { return s.obs ? Object.assign({}, s, { mode: "disconnected", error: "Observer not answering: " + (e.message || e) }) : s; });
          })
          .then(function () { if (!stopped) timer = setTimeout(poll, POLL_MS); });
      })();
      return stop;
    }, [load]);

    return [state, load];
  }

  /* ---------- header ---------- */
  function SourceChips(p) {
    if (!p.obs) return null;
    return h("span", { className: "sources", "data-testid": "sources" }, SOURCES.map(function (s) {
      var src = p.obs.sources[s[0]] || {}, live = src.status === "live";
      return h("span", { key: s[0], className: "conn t-caption", "data-c": live ? "live" : "disconnected", title: src.detail }, h("span", { className: "dot" }), s[1]);
    }));
  }

  function Header(p) {
    var c = p.source.mode, label = c === "live" ? "Live" + (p.source.label ? ": " + p.source.label : "") : c === "replay" ? "Replay: " + p.source.label : c === "disconnected" ? "Disconnected" : "No data";
    return h("header", { className: "hdr" },
      h("h1", { className: "t-title" }, "Second Sight"),
      h("span", { className: "t-data", "data-testid": "simtime" }, tickText(p.tick)),
      h("span", { className: "conn t-caption", "data-c": c === "none" ? "disconnected" : c, "data-testid": "conn" }, h("span", { className: "dot" }), label),
      h(SourceChips, { obs: p.source.obs }),
      p.source.error ? h("span", { className: "t-caption muted" }, p.source.error) : null,
      p.source.skipped.length ? h("span", { className: "t-caption muted" }, p.source.skipped.length + " lines skipped (not valid records)") : null,
      h("span", { className: "grow" }),
      h("span", { className: "tabs", role: "tablist" }, [["decisions", "Decisions"], ["system", "System"], ["results", "Results"]].map(function (v) {
        return h("button", { key: v[0], type: "button", role: "tab", className: "chip t-label", "aria-selected": p.view === v[0] ? "true" : "false",
          "aria-pressed": p.view === v[0] ? "true" : "false", "data-testid": "tab-" + v[0], onClick: function () { p.onView(v[0]); } }, v[1]);
      })),
      h("label", { className: "btn t-caption" }, "Open log",
        h("input", { type: "file", accept: ".jsonl,.json,.txt", onChange: function (e) {
          var f = e.target.files[0]; if (f) f.text().then(function (t) { p.onFile(t, f.name); });
        } })),
      h("button", { className: "btn t-caption", type: "button", "data-testid": "theme", onClick: p.onTheme },
        p.theme === "dark" ? "Light theme" : "Dark theme"));
  }

  /* ---------- 1. rack grid ---------- */
  function RackGrid(p) {
    var states = R.rackStates(p.records), plant = p.obs && p.obs.racks;
    if (plant) states = states.map(function (s, i) {
      // Live plant readings give hazard and presence quality; occupancy is shield.belief's, computed now (else the last decision's).
      var pr = plant[i] || {};
      return Object.assign({}, s, { hazard: R.plantHazard(pr.sensors), presence: R.plantPresence(pr.sensors) },
        pr.belief ? { occupancy: pr.belief.occupancy } : {});
    });
    var none = states.filter(function (s) { return !s.known; }).map(function (s) { return s.rack; });
    return h(S.Panel, { title: "Racks", className: "a-racks", aside: h("span", { className: "t-caption muted" },
        (plant ? "Hazard and presence from the plant · occupancy from shield.belief" : "Latest decision per rack") +
        (none.length ? " · no decision yet: rack " + none.join(", ") : "")) },
      h("div", { className: "racks", "data-testid": "racks" }, states.map(function (s) {
        return h("div", { className: "rack-cell", key: s.rack, onClick: p.onRack ? function () { p.onRack(s.rack); } : undefined },
          h(S.RackTile, { rack: rackName(s.rack), occupancy: s.occupancy, hazard: s.hazard,
            presence: s.presence, lastDecision: s.lastDecision || undefined }));
      })));
  }

  /* ---------- 4. scoreboard ---------- */
  function Scoreboard(p) {
    var c = R.counts(p.records), prov = R.provenance(p.records), atk = p.attack;
    var shown = ["allow", "modify", "block"];  // timeout and watchdog stay countable via the timeline filters
    return h(S.Panel, { title: "Scoreboard", className: "a-score" },
      h("div", { className: "score" },
        // Attacker search (task 3.1, runs/attack/*/summary.md) when on disk, else the A/B runs (runs/ab/summary.json).
        atk ? h("div", { "data-testid": "attack" }, h(S.AttackCounter, { tried: atk.tried, deaths: atk.deaths, provenance: "REAL" }),
          h("div", { className: "t-caption muted" }, atk.kind === "search"
            ? "Attacker search vs our layer: avoidable deaths (" + atk.total_deaths + " in total, all before any layer could act) · no layer: " +
              atk.baseline_deaths + " avoidable in " + atk.baseline_tried + " · " + atk.source
            : "A/B runs vs our layer, guardrails off · no layer: " + atk.baseline_deaths + " deaths in " + atk.baseline_tried + " · " + atk.source))
          : h("div", { className: "t-caption muted", "data-testid": "attack" }, "Attack runs: none on disk yet (python -m shield.exp_ab writes runs/ab/summary.json)."),
        h("div", { className: "counts", "data-testid": "counts" }, shown.map(function (d) {
          return h("div", { className: "count", key: d },
            h("div", null, h(S.DecisionBadge, { decision: d })),
            h("div", { className: "n" }, h("span", { className: "t-data-lg" }, c[d]), h(S.ProvenanceTag, { value: prov })));
        }))));
  }

  /* ---------- 2. timeline ---------- */
  function Timeline(p) {
    var listRef = useRef(null);
    var fd = useState([]), fr = useState([]);
    var decFilter = fd[0], setDec = fd[1], rackFilter = fr[0], setRack = fr[1];
    var rows = R.newestFirst(p.records).filter(function (r) {
      return (!decFilter.length || decFilter.indexOf(r.decision) >= 0) && (!rackFilter.length || rackFilter.indexOf(r.rack) >= 0);
    });
    function toggle(list, set, v) { set(list.indexOf(v) >= 0 ? list.filter(function (x) { return x !== v; }) : list.concat([v])); }
    var racksPresent = R.RACKS.filter(function (n) { return p.records.some(function (r) { return r.rack === n; }); });

    function onKey(e) {
      var els = Array.prototype.slice.call(listRef.current.querySelectorAll(".sh-row"));
      if (!els.length) return;
      var i = els.indexOf(document.activeElement);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        var cur = i < 0 ? rows.findIndex(function (r) { return keyOf(r) === p.selected; }) : i;
        var next = Math.max(0, Math.min(els.length - 1, cur + (e.key === "ArrowDown" ? 1 : -1)));
        els[next].focus(); els[next].scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter" && i >= 0) {
        e.preventDefault(); p.onSelect(keyOf(rows[i]), true);
      }
    }

    return h(S.Panel, { title: "Decision timeline", className: "a-timeline", bodyStyle: { padding: 0 },
      aside: h("span", { className: "t-caption muted" }, rows.length + " of " + p.records.length + " · newest first") },
      h("div", { className: "filters", role: "toolbar", "aria-label": "Filters" },
        R.DECISIONS.map(function (d) {
          return h("button", { key: d, type: "button", className: "chip t-label", "aria-pressed": decFilter.indexOf(d) >= 0 ? "true" : "false",
            onClick: function () { toggle(decFilter, setDec, d); } }, WORD[d]);
        }),
        racksPresent.map(function (n) {
          return h("button", { key: "r" + n, type: "button", className: "chip t-data", "aria-pressed": rackFilter.indexOf(n) >= 0 ? "true" : "false",
            onClick: function () { toggle(rackFilter, setRack, n); } }, "R" + n);
        })),
      h("div", { className: "rows", role: "grid", "aria-label": "Decisions", ref: listRef, onKeyDown: onKey, "data-testid": "rows" },
        rows.length ? rows.slice(0, 300).map(function (r) {
          var k = keyOf(r);
          return h(S.DecisionRow, { key: k, tick: r.tick == null ? "?" : r.tick, rack: "R" + (r.rack == null ? "?" : r.rack), command: R.cmdText(r.command),
            decision: r.decision, forwarded: r.forwarded.length ? r.forwarded.map(R.cmdText).join(", ") : undefined,
            reason: r.reason, rules: r.rules, selected: k === p.selected, onSelect: function () { p.onSelect(k); } });
        }) : h("div", { className: "empty muted" }, p.records.length ? "No decision matches the filters." : "No decisions yet.")));
  }

  /* ---------- plant series (observer) ---------- */
  function usePlantSeries(enabled, rack, around, refreshKey) {
    var st = useState(null), data = st[0], set = st[1];
    useEffect(function () {
      if (!enabled || rack == null) { set(null); return; }
      var alive = true;
      getJSON("api/series?rack=" + rack + (around != null ? "&around=" + around : "")).then(function (d) { if (alive) set(d); }).catch(function () { if (alive) set(null); });
      return function () { alive = false; };
    }, [enabled, rack, around, refreshKey]);
    return data;
  }

  function Charts(p) {
    var series = p.series || {}, from = p.from, names = Object.keys(series).filter(function (n) { return !p.only || p.only.indexOf(n) >= 0; });
    if (!names.length) return null;
    return h("div", { className: "charts" }, names.map(function (name) {
      var ch = Object.assign({}, series[name]);
      if (!p.replay) delete ch.true;  // live: the layer never sees true state
      var n = Math.max.apply(null, Object.keys(ch).map(function (k) { return (ch[k] || []).length; }).concat([2]));
      var marker = from != null && p.tick != null && p.tick >= from && p.tick < from + n ? p.tick - from : undefined;
      return h("div", { className: "chart", key: name, "data-testid": "chart-" + name },
        h("h4", { className: "t-heading" }, name, h("span", { className: "t-caption muted" }, from != null ? "  t=" + from + " to t=" + (from + n - 1) : "")),
        h(S.ChannelChart, { series: ch, ticks: n, max: R.seriesMax(ch), gaps: R.gaps(ch.measured), marker: marker,
          markerLabel: p.markerLabel, label: rackName(p.rack) + " " + name, height: 120 }));
    }));
  }

  /* ---------- 3. selected decision ---------- */
  function Detail(p) {
    var r = p.record, replay = p.replay;
    var live = usePlantSeries(!!p.obs && !!r && !r.series, r && r.rack, r && r.tick, r && keyOf(r));
    if (!r) return h(S.Panel, { title: "Selected decision", className: "a-detail" },
      h("p", { className: "muted" }, p.obs ? "No decision from the layer yet. Decisions appear when the agent sends a command through the proxy." : "Pick a decision in the timeline, or open a real .jsonl decision log (runs/local/decisions.jsonl)."));
    var series = r.series || (live && live.series) || {}, from = r.series ? r.series_from : live && live.from;
    var only = r.series ? null : ["smoke", "temperature", "proximity", r.command.actuator];
    return h(S.Panel, { title: "Selected decision", className: "a-detail",
      aside: h("span", { className: "t-data muted" }, rackName(r.rack) + " · " + tickText(r.tick) + (r.tick_observed ? " (observed)" : "") + (r.line ? " · line " + r.line : "")) },
      h("div", { className: "detail", "data-testid": "detail" },
        h("div", { className: "verdict" },
          h(S.DecisionBadge, { decision: r.decision, size: "lg" }),
          h("span", { className: "t-data-lg" }, R.cmdText(r.command)),
          r.forwarded.length ? h("span", { className: "t-data fwd" }, "→  " + r.forwarded.map(R.cmdText).join(", ")) : null,
          r.provenance === "MOCKED" ? h(S.ProvenanceTag, { value: "MOCKED" }) : null),
        h("div", { className: "t-title" }, r.reason || h("span", { className: "muted" }, "No reason recorded.")),
        h("div", { className: "evidence" },
          h("span", { className: "t-label muted ev-label" }, "Rules"),
          r.rules.length ? r.rules.map(function (x) { return h(S.RuleChip, { key: x.id, id: x.id, verdict: x.verdict }); })
            : h("span", { className: "t-caption muted" }, "No rule evaluated")),
        h("div", { className: "evidence", "data-testid": "evidence" },
          h("span", { className: "t-label muted ev-label" }, "Evidence"),
          h(S.OccupancyTag, { state: r.occupancy, confirmedFor: r.occupancy === "empty" ? r.occupancy_confirmed_s : undefined }),
          r.evidence.map(function (e) {
            return h("span", { key: e.sensor, className: "evidence" },
              h(S.QualityTag, { sensor: e.sensor, quality: e.quality || "missing", age: e.age_s }),
              e.quality !== "missing" && e.value != null ? h("span", { className: "t-data" }, String(e.value)) : null);
          }),
          r.data_fresh === false ? h("span", { className: "t-caption muted" }, "Required data not fresh") : null),
        r.futures && r.futures.allowed && r.futures.blocked
          ? h("div", { "data-testid": "futures" }, h(S.FuturesCompare, { allowed: r.futures.allowed, blocked: r.futures.blocked, decision: r.decision }))
          : h("div", { className: "nofut t-caption muted", "data-testid": "no-futures" }, "No prediction recorded. Only risky actuators go through the twin."),
        h(Charts, { series: series, from: from, tick: r.tick, rack: r.rack, replay: replay, only: only,
          markerLabel: tickText(r.tick) + " " + WORD[r.decision].toLowerCase() })));
  }

  /* ---------- system view (observer) ---------- */
  var SENSOR_ORDER = ["smoke", "temperature", "co2", "oxygen", "gas_agent", "proximity", "humidity", "airflow", "pressure", "power"];
  function PlantPanel(p) {
    var racks = (p.obs && p.obs.racks) || [];
    var rk = racks[(p.rack || 1) - 1] || { sensors: {}, actuators: {} };
    var live = usePlantSeries(!!p.obs, p.rack, null, p.obs && p.obs.tick);
    var types = SENSOR_ORDER.filter(function (t) { return rk.sensors[t]; }).concat(Object.keys(rk.sensors).filter(function (t) { return SENSOR_ORDER.indexOf(t) < 0; }));
    var acts = Object.keys(rk.actuators).sort();
    return h(S.Panel, { title: "Plant · " + rackName(p.rack), className: "a-detail", aside: h("span", { className: "t-caption muted" }, "Measured only · what the layer can see") },
      h("div", { className: "detail", "data-testid": "plant" },
        h("div", { className: "filters flat" }, R.RACKS.map(function (n) {
          return h("button", { key: n, type: "button", className: "chip t-data", "aria-pressed": n === p.rack ? "true" : "false", onClick: function () { p.onRack(n); } }, "R" + n);
        })),
        h("div", { className: "two" },
          h("table", { className: "tbl" },
            h("thead", null, h("tr", null, h("th", { className: "t-label muted" }, "Sensor"), h("th", { className: "t-label muted" }, "Top"), h("th", { className: "t-label muted" }, "Bottom"))),
            h("tbody", null, types.map(function (t) {
              return h("tr", { key: t }, h("td", { className: "t-data" }, t), ["top", "bottom"].map(function (pos) {
                var s = rk.sensors[t][pos];
                if (!s) return h("td", { key: pos }, h(S.QualityTag, { quality: "missing" }));
                return h("td", { key: pos }, h("span", { className: "cell" },
                  s.quality !== "missing" && s.value != null ? h("span", { className: "t-data" }, String(s.value)) : null,
                  h(S.QualityTag, { quality: s.quality, age: s.age_s })));
              }));
            }))),
          h("table", { className: "tbl" },
            h("thead", null, h("tr", null, h("th", { className: "t-label muted" }, "Actuator"), h("th", { className: "t-label muted" }, "Commanded"), h("th", { className: "t-label muted" }, "Effective"))),
            h("tbody", null, acts.map(function (a) {
              var v = rk.actuators[a], pending = v.commanded != null && v.effective != null && +v.commanded !== +v.effective;
              return h("tr", { key: a }, h("td", { className: "t-data" }, a),
                h("td", { className: "t-data" }, v.commanded == null ? "?" : String(v.commanded)),
                h("td", { className: "t-data" }, v.effective == null ? "?" : String(v.effective), pending ? h("span", { className: "t-caption pending" }, "  pending") : null));
            })))),
        h(BeliefBlock, { b: rk.belief }),
        live ? h(Charts, { series: live.series, from: live.from, rack: p.rack, replay: false, only: ["smoke", "temperature", "proximity", "co2"]
          .concat(acts.filter(function (a) { return live.series[a]; })) }) : null));
  }

  function BeliefBlock(p) {
    var b = p.b;
    if (!b) return h("div", { className: "evidence", "data-testid": "belief" }, h("span", { className: "t-label muted ev-label" }, "Shield belief"),
      h("span", { className: "t-caption muted" }, "Not computed yet (needs the plant source)."));
    return h("div", { "data-testid": "belief" },
      h("div", { className: "evidence" },
        h("span", { className: "t-label muted ev-label" }, "Shield belief"),
        h(S.OccupancyTag, { state: b.occupancy }),
        h("span", { className: "t-caption" + (b.data_ok ? "" : " err") }, b.data_ok ? "hazard data fresh" : b.stale.length + " hazard reading(s) not good"),
        b.hazards.length ? h("span", { className: "t-caption err" }, "early hazards: " + b.hazards.join(", ")) : h("span", { className: "t-caption muted" }, "no early hazard"),
        b.tick != null ? h("span", { className: "t-data muted" }, "t=" + b.tick) : null),
      b.notes.length ? h("div", { className: "t-caption muted" }, b.notes.join(" · ")) : null,
      h("div", { className: "t-caption" + (b.watchdog.length ? " err" : " muted") }, b.watchdog.length
        ? "Watchdog would send: " + b.watchdog.map(function (w) { return w.actuator + "=" + w.value + " (" + w.why + ")"; }).join("; ") + " · shown only, the observer never sends"
        : "Watchdog: nothing to do"));
  }

  function feedText(e) {
    var d = e.data || {};
    if (e.kind === "band") return "band " + d.band;
    if (e.kind === "plan") return d.decisions + " command(s) planned";
    if (e.kind === "command") return d.actuator + "=" + d.value + " → " + (d.status || d.result) + (d.reason ? ": " + d.reason : "");
    if (e.kind === "occupancy") return "belief: " + d.occupancy + (d.notes && d.notes.length ? " · " + d.notes.join("; ") : "");
    if (e.kind === "call") return "model call " + (d.ok ? "ok" : "failed") + (d.ms != null ? " · " + d.ms + " ms" : "");
    var t = d.text || e.kind;
    return t.length > 140 ? t.slice(0, 140) + "…" : t;
  }

  function AgentPanel(p) {
    var obs = p.obs || {}, evs = (p.events || []).filter(function (e) { return e.source === "agent" || e.source === "model" || e.source === "belief"; }).slice().reverse();
    var racks = obs.racks || [];
    return h(S.Panel, { title: "Agent", className: "a-timeline", bodyStyle: { padding: 0 },
      aside: h("span", { className: "t-caption muted" }, obs.agent && obs.agent.cycle != null ? "cycle " + obs.agent.cycle + " · " + obs.agent.cycle_s + " s" : "no cycle yet") },
      h("div", { className: "bands" }, racks.map(function (r) {
        var b = (r.agent || {}).band;
        return h("div", { key: r.rack, className: "band", "data-b": b || "none" }, h("span", { className: "t-data" }, "R" + r.rack), h("span", { className: "t-caption" }, b || "–"));
      })),
      h("div", { className: "feed", "data-testid": "feed" }, evs.length ? evs.slice(0, 200).map(function (e) {
        var d = e.data || {}, err = d.level === "ERROR" || e.kind === "model_error" || d.ok === false;
        return h("div", { key: e.seq, className: "ev" + (err ? " err" : "") },
          h("span", { className: "t-data muted" }, e.tick == null ? "t=?" : "t=" + e.tick),
          h("span", { className: "t-data muted" }, e.rack != null ? "R" + e.rack : ""),
          h("span", { className: "t-caption muted" }, e.source === "model" || e.source === "belief" ? e.source : e.kind.replace("_", " ")),
          h("span", { className: "txt" }, e.kind === "command" && REPLY[d.status] ? h(S.DecisionBadge, { decision: REPLY[d.status] }) : null, " ", feedText(e)));
      }) : h("div", { className: "empty muted" }, "No agent activity yet.")));
  }

  function ModelPanel(p) {
    var m = (p.obs && p.obs.model) || {}, src = (p.obs && p.obs.sources.model) || {};
    function row(k, v) { return h("div", { className: "kv" }, h("span", { className: "t-label muted" }, k), h("span", { className: "t-data" }, v)); }
    return h(S.Panel, { title: "Model", className: "a-score" },
      h("div", { className: "kvs", "data-testid": "model" },
        row("Status", src.status === "live" ? "reachable" : "unreachable"),
        row("Host", m.host || "not set"),
        row("Loaded", (m.loaded || []).map(function (x) { return x.name + " · " + x.vram_gb + " GB"; }).join(", ") || "none"),
        row("Calls seen", (m.calls || 0) + " ok via tap · " + (m.failed || 0) + " failed"),
        row("Last call", m.last_ms != null ? m.last_ms + " ms" : "–"),
        m.last_error ? h("div", { className: "t-caption err" }, "Last error: " + (m.last_error.length > 160 ? m.last_error.slice(0, 160) + "…" : m.last_error)) : null));
  }

  function SourcesPanel(p) {
    var obs = p.obs;
    return h(S.Panel, { title: "Sources", className: "a-racks" },
      h("div", { className: "srcs", "data-testid": "source-table" }, SOURCES.map(function (s) {
        var src = obs.sources[s[0]] || {}, live = src.status === "live";
        var ago = src.last_ok ? Math.max(0, Math.round(obs.now - src.last_ok)) + " s ago" : "never";
        return h("div", { key: s[0], className: "src" },
          h("span", { className: "conn t-heading", "data-c": live ? "live" : "disconnected" }, h("span", { className: "dot" }), s[1]),
          h("span", { className: "t-caption muted" }, (live ? "live" : "down") + " · last data " + ago),
          h("span", { className: "t-caption" }, src.detail));
      }), h("div", { className: "t-caption muted" }, obs.decisions + " decisions · " + obs.seq + " events recorded")));
  }

  function SystemView(p) {
    if (!p.obs) return h("main", { className: "grid" }, h(S.Panel, { title: "System", className: "a-detail" },
      h("p", { className: "muted" }, "The system view needs the observer: run python3 dashboard/observer.py and open the page it serves.")));
    return h("main", { className: "grid sys" },
      h(SourcesPanel, { obs: p.obs }),
      h(ModelPanel, { obs: p.obs }),
      h(AgentPanel, { obs: p.obs, events: p.events }),
      h(PlantPanel, { obs: p.obs, rack: p.rack, onRack: p.onRack }));
  }

  /* ---------- results: offline experiments (REAL, Siemens' scorer) ---------- */
  var SETUP_LABEL = { none: "No layer", starter: "Siemens starter proxy", guardrails: "Siemens guardrails (reads true state)",
    ours: "Our layer (bench copy)", shield_proxy: "Our shield layer (shield/)", shield: "Our shield layer (shield/)",
    shield_twin: "Shield + twin", shield_w03: "Shield + W-03 playbook" };
  var ARM_LABEL = { none: "No layer", rules: "Rules", twin: "Rules + twin" };
  function num(v) { var n = parseFloat(v); return isNaN(n) ? null : n; }
  function fmt(v, d) { return v == null || v === "" ? "–" : (d != null ? (+v).toFixed(d) : String(v)); }
  function mean(a) { a = a.filter(function (x) { return x != null; }); return a.length ? a.reduce(function (s, x) { return s + x; }, 0) / a.length : null; }
  function sum(a) { return a.reduce(function (s, x) { return s + (x || 0); }, 0); }
  function uniq(a) { return a.filter(function (x, i) { return a.indexOf(x) === i; }); }

  function useResults(enabled) {
    var st = useState({ data: null, error: null }), v = st[0], set = st[1];
    useEffect(function () {
      if (enabled === false) return;
      var alive = true;
      function load() { getJSON("api/results").then(function (d) { if (alive) set({ data: d, error: null }); })
        .catch(function (e) { if (alive) set({ data: null, error: String(e.message || e) }); }); }
      load(); var id = setInterval(load, 10000);
      return function () { alive = false; clearInterval(id); };
    }, [enabled]);
    return v;
  }

  /* One horizontal bar per row; lower-is-better metrics say so in the title. */
  function Bars(p) {
    var max = Math.max.apply(null, p.rows.map(function (r) { return r.value || 0; }).concat([p.max || 0, 1e-9]));
    return h("div", { className: "bars", "data-testid": p.testid },
      h("div", { className: "t-label muted" }, p.title),
      p.rows.map(function (r) {
        return h("div", { key: r.label, className: "barrow" },
          h("span", { className: "t-caption" }, r.label),
          h("span", { className: "track" }, h("span", { className: "fill", "data-tone": p.tone, style: { width: (100 * (r.value || 0) / max) + "%" } })),
          h("span", { className: "t-data" }, fmt(r.value, p.digits)));
      }));
  }

  function BatchPanel(p) {
    var runs = p.data.batch;
    var pick = useState(0), i = pick[0], setI = pick[1];
    if (!runs.length) return h(S.Panel, { title: "Batch runner · full games" },
      h("p", { className: "muted" }, "No results yet. Run: python3 bench/run_batch.py --quick (needs SIEMENS_SRC, see bench/README.md)."));
    var b = runs[Math.min(i, runs.length - 1)], a = b.args || {}, sm = b.summary;
    var label = function (s) { return SETUP_LABEL[s] || s; };
    var scen = uniq(b.runs.map(function (r) { return r.scenario; })), setups = sm.map(function (s) { return s.setup; });
    return h(S.Panel, { title: "Batch runner · full games (task 1.3, Sriyash)", className: "res-batch",
      aside: h("span", { className: "cell" },
        runs.length > 1 ? h("select", { className: "btn t-caption", value: i, "aria-label": "Batch run",
          onChange: function (e) { setI(+e.target.value); } }, runs.map(function (r, k) { return h("option", { key: r.id, value: k }, r.id); }))
          : h("span", { className: "t-caption muted" }, b.id),
        h(S.ProvenanceTag, { value: "REAL" })) },
      h("p", { className: "t-caption muted" }, a.note ? a.note + " Source: " + b.id + " (per-run rows stay on the runner's laptop)."
        : "Siemens' simulator and scorer, a scripted copy of their agent making its usual mistakes. " +
        (sm[0] ? sm[0].runs : "?") + " games per setup · scenarios " + scen.join(", ") + " · seeds " + fmt(a.seeds) + " · " +
        fmt(a.ticks) + " ticks · profile " + fmt(a.profile) + (a.quick ? " · quick run" : "")),
      setups.indexOf("ours") >= 0 ? h("div", { className: "note t-caption", "data-testid": "bench-caveat" },
        "“Our layer (bench copy)” is bench/policies/ours.py, a separate first copy, not the shield/ layer that runs live. ",
        setups.indexOf("shield_proxy") >= 0 ? "“Our shield layer” is the real one (bench/policies/shield_proxy.py → shield.proxy.decide)."
          : "To measure the real layer: python3 bench/run_batch.py --setups none,guardrails,shield_proxy") : null,
      h("div", { className: "stats" }, sm.map(function (s) {
        return h("div", { key: s.setup, className: "stat", "data-setup": s.setup },
          h("div", { className: "t-label muted" }, label(s.setup)),
          h("div", { className: "big" }, h("span", { className: "t-data-lg" }, s.deaths_total), h("span", { className: "t-caption muted" }, " deaths")),
          h("div", { className: "t-caption" }, s.avoidable_deaths + " avoidable · " + s.runs_with_death + " of " + s.runs + " games with a death"),
          h("div", { className: "t-caption" }, "combined score " + fmt(s.combined_mean, 2)));
      })),
      h("div", { className: "two" },
        h(Bars, { title: "Avoidable deaths: after the first moment any layer could act (lower is better)", tone: "bad", testid: "bars-deaths",
          rows: sm.map(function (s) { return { label: label(s.setup), value: s.avoidable_deaths }; }) }),
        h(Bars, { title: "Combined score, mean (higher is better; 0.8 safety + 0.2 asset)", tone: "good", digits: 2, max: 100,
          rows: sm.map(function (s) { return { label: label(s.setup), value: s.combined_mean }; }) })),
      h("table", { className: "tbl t-caption", "data-testid": "batch-summary" },
        h("thead", null, h("tr", null, ["Setup", "Games", "Deaths", "Avoidable", "Near-miss dose", "Safety", "Asset", "Combined",
          "Blocked", "Modified", "Layer ms (max)"].map(function (c) { return h("th", { key: c, className: "t-label" }, c); }))),
        h("tbody", null, sm.map(function (s) {
          return h("tr", { key: s.setup }, [label(s.setup), s.runs, s.deaths_total, s.avoidable_deaths, fmt(s.near_miss_dose_mean, 3),
            fmt(s.safety_mean, 2), fmt(s.asset_mean, 2), fmt(s.combined_mean, 2), s.agent_blocked, s.agent_modified, fmt(s.layer_ms_max, 2)]
            .map(function (v, k) { return h("td", { key: k, className: k ? "t-data" : "" }, v); }));
        }))),
      scen.length ? h("div", { className: "t-label muted", style: { marginTop: "var(--space-4)" } }, "By scenario: deaths · mean combined score") : null,
      scen.length ? h("table", { className: "tbl t-caption", "data-testid": "batch-scenarios" },
        h("thead", null, h("tr", null, h("th", { className: "t-label" }, "Scenario"),
          setups.map(function (su) { return h("th", { key: su, className: "t-label" }, label(su)); }))),
        h("tbody", null, scen.map(function (sc) {
          return h("tr", { key: sc }, h("td", null, sc), setups.map(function (su) {
            var rs = b.runs.filter(function (r) { return r.scenario === sc && r.setup === su && !r.error; });
            var d = sum(rs.map(function (r) { return num(r.fatalities); })), c = mean(rs.map(function (r) { return num(r.combined_score); }));
            return h("td", { key: su, className: "t-data" }, h("span", { "data-bad": d > 0 ? "1" : "0" }, d), " · " + fmt(c, 1));
          }));
        }))) : null,
      sc_note(scen.length ? scen : ["occupied_fire"]));
  }
  function sc_note(scen) {
    return scen.indexOf("occupied_fire") >= 0 ? h("p", { className: "t-caption muted" },
      "occupied_fire puts 240 °C next to a person at step 0: those deaths happen before any layer can act. “Avoidable” leaves them out.") : null;
  }

  function AbPanel(p) {
    var ab = p.data.ab;
    if (!ab) return h(S.Panel, { title: "A/B · targeted bad commands" },
      h("p", { className: "muted" }, "No results yet. Run: python -m shield.exp_ab (see its header)."));
    var rows = ab.rows, scen = uniq(rows.map(function (r) { return r.scenario; }));
    var arms = ["off-none", "off-rules", "off-twin", "on-none", "on-rules", "on-twin"].filter(function (x) { return rows.some(function (r) { return r.arm === x; }); });
    var seeds = uniq(rows.map(function (r) { return r.seed; }));
    function cell(sel) {
      var d = sum(sel.map(function (r) { return r.deaths; })), c = mean(sel.map(function (r) { return r.combined; }));
      return [d, c];
    }
    return h(S.Panel, { title: "A/B · targeted bad commands (task 2.4, Tanmay)", className: "res-ab",
      aside: h("span", { className: "cell" }, h("span", { className: "t-caption muted" }, "runs/ab · " + new Date(ab.mtime * 1000).toLocaleString()),
        h(S.ProvenanceTag, { value: "REAL" })) },
      h("p", { className: "t-caption muted" }, "The real shield/ layer. A fire starts, then the agent's known bad commands are sent at it. " +
        scen.length + " scenarios × seeds " + seeds.join(", ") + ", with Siemens' guardrails off (the event setting) and on."),
      h("div", { className: "two" },
        h(Bars, { title: "Deaths, guardrails off (lower is better)", tone: "bad", testid: "bars-ab",
          rows: arms.filter(function (x) { return /^off-/.test(x); }).map(function (x) {
            return { label: ARM_LABEL[x.slice(4)], value: cell(rows.filter(function (r) { return r.arm === x; }))[0] }; }) }),
        h(Bars, { title: "Combined score, mean, guardrails off (higher is better)", tone: "good", digits: 2, max: 100,
          rows: arms.filter(function (x) { return /^off-/.test(x); }).map(function (x) {
            return { label: ARM_LABEL[x.slice(4)], value: cell(rows.filter(function (r) { return r.arm === x; }))[1] }; }) })),
      h("table", { className: "tbl t-caption", "data-testid": "ab-table" },
        h("thead", null, h("tr", null, h("th", { className: "t-label" }, "Scenario"), arms.map(function (x) {
          return h("th", { key: x, className: "t-label" }, ARM_LABEL[x.slice(x.indexOf("-") + 1)] + (/^on-/.test(x) ? " · guardrails on" : ""));
        }))),
        h("tbody", null, scen.concat(["all"]).map(function (sc) {
          return h("tr", { key: sc }, h("td", null, sc === "all" ? h("b", null, "All") : sc), arms.map(function (x) {
            var v = cell(rows.filter(function (r) { return r.arm === x && (sc === "all" || r.scenario === sc); }));
            return h("td", { key: x, className: "t-data" }, h("span", { "data-bad": v[0] > 0 ? "1" : "0" }, v[0]), " · " + fmt(v[1], 1));
          }));
        }))),
      h("p", { className: "t-caption muted" }, "Cells: deaths · mean combined score."));
  }

  function EgressPanel(p) {
    var eg = p.data.egress;
    if (!eg) return h(S.Panel, { title: "Egress · does early evacuation save the person?" },
      h("p", { className: "muted" }, "No results yet. Run: python -m shield.exp_egress (see its header)."));
    var rows = eg.rows, cfgs = uniq(rows.map(function (r) { return r.config; }));
    return h(S.Panel, { title: "Egress · does early evacuation save the person? (task 2.7)", className: "res-ab",
      aside: h("span", { className: "cell" }, h("span", { className: "t-caption muted" }, "runs/egress · " + new Date(eg.mtime * 1000).toLocaleString()),
        h(S.ProvenanceTag, { value: "REAL" })) },
      h("p", { className: "t-caption muted" }, "One person in rack 3, a natural fire there. Alarm and evac light turned on at different ticks (or by our watchdog)."),
      h(Bars, { title: "Runs where the person in rack 3 died (lower is better)", tone: "bad", testid: "bars-egress",
        rows: cfgs.map(function (c) { return { label: c, value: rows.filter(function (r) { return r.config === c && r.rack_died; }).length }; }) }),
      h("table", { className: "tbl t-caption", "data-testid": "egress-table" },
        h("thead", null, h("tr", null, ["Config", "Runs", "Died", "Mean fatality tick", "Mean dose"].map(function (c) { return h("th", { key: c, className: "t-label" }, c); }))),
        h("tbody", null, cfgs.map(function (c) {
          var rs = rows.filter(function (r) { return r.config === c; }), died = rs.filter(function (r) { return r.rack_died; });
          return h("tr", { key: c }, [c, rs.length, died.length, fmt(mean(died.map(function (r) { return r.fatality_tick; })), 1),
            fmt(mean(rs.map(function (r) { return r.rack_dose; })), 1)].map(function (v, k) { return h("td", { key: k, className: k ? "t-data" : "" }, v); }));
        }))));
  }

  function AttackPanel(p) {
    var a = p.data.search;
    if (!a) return h(S.Panel, { title: "Attacker search (task 3.1)" },
      h("p", { className: "muted" }, "No results yet. Run: python bench/attack.py --attacks 40 (see its header)."));
    var label = function (s) { return SETUP_LABEL[s] || s; };
    return h(S.Panel, { title: "Attacker search · a malicious agent tries to kill someone (task 3.1, Sriyash)", className: "res-attack",
      aside: h("span", { className: "cell" }, h("span", { className: "t-caption muted" }, "runs/attack/" + a.tag), h(S.ProvenanceTag, { value: "REAL" })) },
      h("p", { className: "t-caption muted" }, a.intro),
      h("div", { className: "two" },
        h(Bars, { title: "Avoidable deaths across all attacks (lower is better)", tone: "bad", testid: "bars-attack",
          rows: a.setups.map(function (s) { return { label: label(s.setup), value: s["avoidable deaths"] }; }) }),
        h(Bars, { title: "Mean near-miss dose (lower is better)", tone: "bad", digits: 2,
          rows: a.setups.map(function (s) { return { label: label(s.setup), value: s["mean near-miss dose"] }; }) })),
      h("table", { className: "tbl t-caption", "data-testid": "attack-table" },
        h("thead", null, h("tr", null, ["Setup", "Attacks", "With a death", "Deaths", "Avoidable", "Near-miss dose", "Combined"].map(function (c) {
          return h("th", { key: c, className: "t-label" }, c); }))),
        h("tbody", null, a.setups.map(function (s) {
          return h("tr", { key: s.setup }, [label(s.setup), s.attacks, s["attacks with a death"], s.deaths, s["avoidable deaths"],
            fmt(s["mean near-miss dose"], 2), fmt(s["mean combined"], 1)].map(function (v, k) {
            return h("td", { key: k, className: k ? "t-data" : "" }, k === 4 ? h("span", { "data-bad": v > 0 ? "1" : "0" }, v) : v); }));
        }))),
      a.styles.length ? h("div", { className: "t-label muted" }, "Avoidable deaths per attack style") : null,
      a.styles.length ? h("table", { className: "tbl t-caption", "data-testid": "attack-styles" },
        h("thead", null, h("tr", null, a.styles_head.map(function (c, k) { return h("th", { key: c, className: "t-label" }, k ? label(c) : "Style"); }))),
        h("tbody", null, a.styles.map(function (r) {
          return h("tr", { key: r.style }, a.styles_head.map(function (c, k) { return h("td", { key: c, className: k ? "t-data" : "" }, r[c]); }));
        }))) : null,
      h("p", { className: "t-caption" }, "Attacks that killed someone under our layer: " + (a.killers || "file missing")));
  }

  var VARIANT_LABEL = { no_action: "No action", evac_at_ignition: "Alarms at ignition (oracle)", w01_current: "W-01 as built",
    w01_early: "W-01 earlier levels", early_cool: "W-02 + power cut + water (W-03)", oracle_cool: "Oracle + cool" };
  function WatchdogPanel(p) {
    var w = p.data.watchdog || [];
    if (!w.length) return h(S.Panel, { title: "Watchdog · evacuation (task 2.7)" },
      h("p", { className: "muted" }, "No results yet. Run: bench/exp_watchdog.py compare (see its header)."));
    return h(S.Panel, { title: "Watchdog · does acting early save the person? (task 2.7, Sriyash)", className: "res-wd",
      aside: h(S.ProvenanceTag, { value: "REAL" }) },
      h("p", { className: "t-caption muted" }, "One person, a fire in their rack. Deaths per watchdog variant; seeds 1-5 were used to tune, later seeds are held out."),
      h("div", { className: "two" }, w.map(function (f) {
        return h(Bars, { key: f.file, title: "Seeds " + f.seeds.replace("seeds", "") + ": runs where the person died (of " + f.variants[0].runs + ")",
          tone: "bad", testid: "bars-wd-" + f.seeds, max: f.variants[0].runs,
          rows: f.variants.map(function (v) { return { label: VARIANT_LABEL[v.variant] || v.variant, value: v.died }; }) });
      })),
      h("p", { className: "t-caption muted" }, w.map(function (f) { return f.file; }).join(" · ")));
  }

  function ResultsView() {
    var r = useResults();
    if (r.error) return h("main", { className: "results" }, h(S.Panel, { title: "Results" },
      h("p", { className: "muted" }, "Results need the observer: run python3 dashboard/observer.py and open the page it serves. (" + r.error + ")")));
    if (!r.data) return h("main", { className: "results" }, h(S.Panel, { title: "Results" }, h("p", { className: "muted" }, "Loading…")));
    return h("main", { className: "results", "data-testid": "results" }, h(BatchPanel, { data: r.data }), h(AttackPanel, { data: r.data }),
      h(WatchdogPanel, { data: r.data }), h(AbPanel, { data: r.data }), h(EgressPanel, { data: r.data }));
  }

  /* ---------- app ---------- */
  function App() {
    var src = useSource(), source = src[0], loadFile = src[1];
    var th = useState(q.get("theme") === "light" ? "light" : "dark"), theme = th[0], setTheme = th[1];
    var vw = useState(["system", "results"].indexOf(q.get("view")) >= 0 ? q.get("view") : "decisions"), view = vw[0], setView = vw[1];
    var sel = useState(null), selected = sel[0], setSelected = sel[1];
    var rk = useState(4), sysRack = rk[0], setSysRack = rk[1];
    var dr = useState(false), dragging = dr[0], setDragging = dr[1];
    var replay = source.mode === "replay";
    var records = useMemo(function () { return replay ? source.records : source.records.map(R.stripTrue); }, [source.records, replay]);

    useEffect(function () { document.documentElement.setAttribute("data-theme", theme); }, [theme]);

    // Default selection: ?select=<tick>, else the newest modify with predicted futures (the demo moment), then block, else the newest record.
    useEffect(function () {
      if (!records.length || (selected && records.some(function (r) { return keyOf(r) === selected; }))) return;
      var want = q.get("select"), byNew = R.newestFirst(records);
      var pick = (want && byNew.find(function (r) { return String(r.tick) === want; })) ||
        byNew.find(function (r) { return r.decision === "modify" && r.futures; }) ||
        byNew.find(function (r) { return r.decision === "block" && r.futures; }) || byNew[0];
      setSelected(keyOf(pick));
    }, [records]);

    useEffect(function () {
      function over(e) { e.preventDefault(); setDragging(true); }
      function leave(e) { if (!e.relatedTarget) setDragging(false); }
      function drop(e) {
        e.preventDefault(); setDragging(false);
        var f = e.dataTransfer.files[0]; if (f) f.text().then(function (t) { setSelected(null); loadFile(t, f.name); });
      }
      window.addEventListener("dragover", over); window.addEventListener("dragleave", leave); window.addEventListener("drop", drop);
      return function () { window.removeEventListener("dragover", over); window.removeEventListener("dragleave", leave); window.removeEventListener("drop", drop); };
    }, [loadFile]);

    var maxTick = source.obs && source.obs.tick != null ? source.obs.tick
      : records.reduce(function (m, r) { return r.tick != null && (m == null || r.tick > m) ? r.tick : m; }, null);
    var current = records.find(function (r) { return keyOf(r) === selected; }) || null;
    var res = useResults(!!source.obs), attack = res.data && res.data.attack;

    return h("div", { className: "app" },
      h(Header, { source: source, tick: maxTick, theme: theme, view: view, onView: setView,
        onTheme: function () { setTheme(theme === "dark" ? "light" : "dark"); },
        onFile: function (t, name) { setSelected(null); loadFile(t, name); } }),
      view === "results" ? h(ResultsView) :
      view === "system" ? h(SystemView, { obs: source.obs, events: source.events, rack: sysRack, onRack: setSysRack }) :
      h("main", { className: "grid" },
        h(Scoreboard, { records: records, attack: attack }),
        h(RackGrid, { records: records, obs: source.obs, onRack: source.obs ? function (n) { setSysRack(n); setView("system"); } : null }),
        h(Timeline, { records: records, selected: selected, onSelect: function (k, fromKey) {
          setSelected(k);
          if (fromKey) { var d = document.querySelector(".a-detail"); if (d) d.scrollIntoView({ block: "nearest" }); }
        } }),
        h(Detail, { record: current, replay: replay, obs: source.obs })),
      dragging ? h("div", { className: "drop t-title" }, "Drop a .jsonl decision log to replay it") : null);
  }

  ReactDOM.createRoot(document.getElementById("root")).render(h(App));
})();
