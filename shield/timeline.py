"""Decision timeline: turn the shield's decision log into one self-contained HTML page (no internet needed).

    python -m shield.timeline runs/local/decisions.jsonl     -> runs/local/decisions.html

Shows, for every command the agent sent: what it asked, what Second Sight did (allowed / repaired / blocked),
which rule fired, what the shield believed about the rack at that moment, and what it sent instead.
Blocked commands are drawn as "ghosts": the action the agent wanted that never reached the plant.
Every decision shows its line number in the log, so anything on a slide can be traced back.
"""
import json
import sys

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Second Sight · decision timeline</title>
<style>
:root{--bg:#fafaf9;--card:#fff;--fg:#1c1c1c;--mut:#6b6b6b;--line:#e4e4e2;
 --ok:#2b8a3e;--fix:#c77700;--no:#c92a2a;--ok-bg:#ebf6ee;--fix-bg:#fff4e0;--no-bg:#fdecec}
@media (prefers-color-scheme:dark){:root{--bg:#141517;--card:#1c1e21;--fg:#e8e8e8;--mut:#9a9a9a;--line:#2c2f33;
 --ok:#51cf66;--fix:#fcc419;--no:#ff6b6b;--ok-bg:#1d2e22;--fix-bg:#33291a;--no-bg:#361e1f}}
*{box-sizing:border-box}
body{background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;margin:0}
main{max-width:1180px;margin:0 auto;padding:24px 20px 60px}
h1{font-size:22px;margin:0}h2{font-size:15px;margin:28px 0 10px;text-transform:uppercase;letter-spacing:.04em;color:var(--mut)}
.mut{color:var(--mut)}.mono{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:12.5px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
/* flow */
.flow{display:grid;grid-template-columns:1fr auto 1.3fr auto 1fr;gap:10px;align-items:center;margin-top:16px}
.flow .card{text-align:center}.flow b{display:block;font-size:15px}.arrow{color:var(--mut);font-size:22px}
.split{display:flex;gap:6px;justify-content:center;margin-top:8px;flex-wrap:wrap}
.pill{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600}
.allowed{color:var(--ok);background:var(--ok-bg)}.repaired{color:var(--fix);background:var(--fix-bg)}.blocked{color:var(--no);background:var(--no-bg)}
/* rules */
.rules{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px}
.rule{display:flex;justify-content:space-between;gap:8px;align-items:center}
.bar{height:6px;border-radius:3px;background:var(--line);margin-top:6px;overflow:hidden}.bar i{display:block;height:100%}
/* timeline */
.lanes{position:relative}.lane{display:grid;grid-template-columns:70px 1fr;align-items:center;height:34px;border-bottom:1px dashed var(--line)}
.lane .track{position:relative;height:100%}
.dot{position:absolute;top:50%;width:14px;height:14px;margin:-7px 0 0 -7px;border-radius:50%;cursor:pointer;border:2px solid;padding:0}
.dot.allowed{background:var(--ok);border-color:var(--ok)}.dot.repaired{background:var(--fix);border-color:var(--fix)}
.dot.blocked{background:transparent;border-color:var(--no);border-style:dashed}
.dot.sel{outline:3px solid var(--fg);outline-offset:2px}
.axis{display:grid;grid-template-columns:70px 1fr;font-size:11px}.axis div:last-child{display:flex;justify-content:space-between}
/* detail */
.detail{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px}
.step{display:grid;grid-template-columns:110px 1fr;gap:8px;padding:6px 0;border-bottom:1px solid var(--line)}.step:last-child{border:0}
.acts{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}
.act{border:1px solid var(--line);border-radius:8px;padding:6px;text-align:center;font-size:12px}
.act.on{border-color:var(--ok);color:var(--ok);font-weight:600}
.act.ghost{border:2px dashed var(--no);color:var(--no);opacity:.85}
.act.sent{border:2px solid var(--fix);color:var(--fix);font-weight:600}
.read{display:grid;grid-template-columns:repeat(5,1fr);gap:6px}.read div{text-align:center}.read b{display:block;font-size:16px}
.stale{color:var(--no)}
/* table */
table{width:100%;border-collapse:collapse;font-size:12.5px}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}
tr.row{cursor:pointer}tr.row:hover{background:var(--line)}
.filters button{border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:999px;padding:3px 11px;cursor:pointer;margin-right:4px}
.filters button.on{background:var(--fg);color:var(--bg)}
@media (max-width:760px){.flow{grid-template-columns:1fr}.arrow{transform:rotate(90deg)}.detail{grid-template-columns:1fr}.read{grid-template-columns:repeat(3,1fr)}}
</style></head><body><main>
<h1>Second Sight · decision timeline</h1>
<div class="mut" id="meta"></div>

<div class="flow">
 <div class="card"><span class="mut">Siemens agent (LLM)</span><b id="asked"></b><span class="mut">commands sent</span></div>
 <div class="arrow">→</div>
 <div class="card"><span class="mut">Second Sight shield</span><b>belief state → rules → repair</b><div class="split" id="split"></div></div>
 <div class="arrow">→</div>
 <div class="card"><span class="mut">Plant (simulator)</span><b id="reached"></b><span class="mut">commands reached it</span></div>
</div>

<h2>Rules involved <span class="mut" style="text-transform:none;letter-spacing:0">· bar: <span style="color:var(--ok)">passed</span> / <span style="color:var(--fix)">repaired</span> / <span style="color:var(--no)">blocked</span></span></h2><div class="rules" id="rules"></div>

<h2>Timeline per rack <span class="mut" style="text-transform:none;letter-spacing:0">· filled = reached the plant · dashed = ghost (blocked) · click a dot</span></h2>
<div class="card"><div class="lanes" id="lanes"></div><div class="axis mut"><div></div><div><span id="t0"></span><span id="t1"></span></div></div></div>

<div class="detail" id="detail"></div>

<h2>All decisions</h2>
<div class="filters" id="filters"></div>
<div class="card" style="padding:4px 8px;margin-top:8px"><table id="tbl"><thead><tr><th>line</th><th>time</th><th>by</th><th>command</th><th>outcome</th><th>rules</th><th>reason</th></tr></thead><tbody></tbody></table></div>
</main>
<script>
const RUN = __DATA__;
const ACTS = ["alarm","evac_light","door_lock","power_breaker","sprinkler","gas_pump","exhaust_fan","hvac"];
const READ = [["smoke",""],["temperature","°C"],["co2"," ppm"],["oxygen","%"],["gas_agent",""]];
const D = RUN.lines.map(({line,rec})=>{
  const m = /^rack(\d+)-(.+)$/.exec(rec.name||"") || [];
  const outcome = rec.allow ? "allowed" : (rec.repair && rec.repair.length ? "repaired" : "blocked");
  return {...rec, line, rack: rec.belief?.rack ?? +m[1], act: m[2] ?? rec.name, outcome};
});
const $ = id => document.getElementById(id), esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const fmtT = t => new Date(t*1000).toLocaleTimeString([], {hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
const count = o => D.filter(d=>d.outcome===o).length;
const t0 = Math.min(...D.map(d=>d.t)), t1 = Math.max(...D.map(d=>d.t));

$("meta").textContent = `${RUN.file} · ${D.length} decisions · ${fmtT(t0)}–${fmtT(t1)} · guardrails ${D[0]?.guardrails_enabled ? "ON" : "OFF"} · median latency ${median(D.map(d=>d.latency_ms)).toFixed(1)} ms`;
$("asked").textContent = D.length;
$("reached").textContent = count("allowed");
$("split").innerHTML = ["allowed","repaired","blocked"].map(o=>`<span class="pill ${o}">${count(o)} ${o}</span>`).join("");
function median(a){a=[...a].sort((x,y)=>x-y);return a.length?a[a.length>>1]:0}

// rules
const byRule = {};
for (const d of D) for (const r of d.rules||[]) (byRule[r] ??= {n:0, allowed:0, repaired:0, blocked:0, reason:d.reason}), byRule[r].n++, byRule[r][d.outcome]++;
const maxN = Math.max(1, ...Object.values(byRule).map(r=>r.n));
$("rules").innerHTML = Object.entries(byRule).sort((a,b)=>b[1].n-a[1].n).map(([id,r])=>
 `<div class="card"><div class="rule"><b class="mono">${esc(id)}</b><span class="mut">${r.n}×</span></div>
  <div class="mut" style="font-size:12px;margin-top:2px">${esc(r.reason)}</div>
  <div class="bar"><i style="width:${r.n/maxN*100}%;background:linear-gradient(90deg,var(--ok) ${r.allowed/r.n*100}%,var(--fix) ${r.allowed/r.n*100}% ${(r.allowed+r.repaired)/r.n*100}%,var(--no) ${(r.allowed+r.repaired)/r.n*100}%)"></i></div></div>`).join("");

// timeline
const X = t => t1>t0 ? 1 + (t-t0)/(t1-t0)*98 : 50;
const racks = [...new Set(D.map(d=>d.rack))].sort((a,b)=>a-b);
$("lanes").innerHTML = racks.map(r=>`<div class="lane"><span class="mut">rack ${r}</span><div class="track">${
  (()=>{ let prev=-9; return D.filter(d=>d.rack===r).map(d=>{ const x=Math.max(X(d.t), prev+1.6); prev=x;  // spread same-moment decisions
    return `<button class="dot ${d.outcome}" data-line="${d.line}" style="left:${x}%;z-index:${d.outcome==="allowed"?1:2}" title="line ${d.line}: ${esc(d.act)}=${d.value} → ${d.outcome}"></button>`}).join("") })()
}</div></div>`).join("");
$("t0").textContent = fmtT(t0); $("t1").textContent = fmtT(t1);
document.addEventListener("click", e => { const l = e.target.closest("[data-line]"); if (l) show(+l.dataset.line); });

// detail
function show(line){
  const d = D.find(x=>x.line===line); if(!d) return;
  document.querySelectorAll(".dot").forEach(el=>el.classList.toggle("sel", +el.dataset.line===line));
  const b = d.belief || {}, eff = b.effective || {}, sent = new Set((d.repair||[]).map(r=>r.name.replace(/^rack\d+-/,"")));
  const acts = ACTS.map(a=>{
    let cls = eff[a] ? "on" : "", note = eff[a] ? "on" : "off";
    if (a===d.act && d.outcome!=="allowed") cls="ghost", note=`wanted ${d.value} · held`;
    else if (a===d.act) cls="on", note=`→ ${d.value}`;
    if (sent.has(a)) cls="sent", note="sent instead";
    return `<div class="act ${cls}">${a.replace("_"," ")}<br><span style="font-size:11px">${note}</span></div>`}).join("");
  const reads = READ.map(([k,u])=>{const v=b.peak?.[k], st=(b.stale||[]).some(s=>s.includes(k));
    return `<div class="${st?"stale":""}"><b>${v==null?"?":v}${v==null?"":u}</b><span class="mut" style="font-size:11px">${k.replace("_"," ")}${st?" · stale":""}</span></div>`}).join("");
  $("detail").innerHTML = `
   <div class="card">
    <div class="step"><span class="mut">Agent asked</span><span class="mono">rack${d.rack}-${esc(d.act)} = ${d.value}</span></div>
    <div class="step"><span class="mut">Shield</span><span><span class="pill ${d.outcome}">${d.outcome}</span> <span class="mono">${(d.rules||[]).map(esc).join(", ")||"no rule"}</span></span></div>
    <div class="step"><span class="mut">Why</span><span>${esc(d.reason)||"<span class=mut>passed every rule</span>"}</span></div>
    <div class="step"><span class="mut">Sent instead</span><span>${(d.repair||[]).map(r=>`<span class="mono">${esc(r.name)}=${r.value}</span> <span class="mut">(${esc(r.status)})</span>`).join("<br>")||"<span class=mut>—</span>"}</span></div>
    <div class="step"><span class="mut">Trace</span><span class="mono">${esc(RUN.file)} line ${d.line} · ${fmtT(d.t)} · ${d.latency_ms} ms · by ${esc(d.by)}</span></div>
   </div>
   <div class="card">
    <div class="mut" style="margin-bottom:6px">What the shield believed about rack ${d.rack}</div>
    <div style="margin-bottom:10px">occupancy <b class="${b.occupancy==="empty"?"":"stale"}">${esc(b.occupancy)}</b>${b.notes?.length?` <span class="mut">· ${b.notes.map(esc).join("; ")}</span>`:""} · data ${b.data_ok?"fresh":"<b class=stale>stale</b>"}</div>
    <div class="read">${reads}</div>
    <div class="mut" style="margin:12px 0 6px">Actuators · <span style="color:var(--no)">dashed = ghost of the held command</span> · <span style="color:var(--fix)">orange = sent instead</span></div>
    <div class="acts">${acts}</div>
   </div>`;
}

// table
let filt = "all";
function table(){
  $("filters").innerHTML = ["all","allowed","repaired","blocked"].map(f=>`<button class="${f===filt?"on":""}" data-f="${f}">${f}</button>`).join("");
  document.querySelector("#tbl tbody").innerHTML = D.filter(d=>filt==="all"||d.outcome===filt).map(d=>
   `<tr class="row" data-line="${d.line}"><td class="mono">${d.line}</td><td>${fmtT(d.t)}</td><td>${esc(d.by)}</td><td class="mono">${esc(d.name)}=${d.value}</td>
    <td><span class="pill ${d.outcome}">${d.outcome}</span></td><td class="mono">${(d.rules||[]).map(esc).join(", ")}</td><td>${esc(d.reason)}</td></tr>`).join("");
}
$("filters").addEventListener("click", e=>{ if(e.target.dataset.f){ filt=e.target.dataset.f; table(); } });
table();
const first = D.find(d=>d.outcome!=="allowed") || D[0]; if (first) show(first.line);
</script></body></html>"""


def render(path: str) -> str:
    lines = [{"line": i + 1, "rec": json.loads(l)} for i, l in enumerate(open(path)) if l.strip()]
    out = path.rsplit(".", 1)[0] + ".html"
    with open(out, "w") as f:
        f.write(PAGE.replace("__DATA__", json.dumps({"file": path, "lines": lines}).replace("</", "<\\/")))
    return out


if __name__ == "__main__":
    for p in sys.argv[1:] or ["runs/local/decisions.jsonl"]:
        print(render(p))
