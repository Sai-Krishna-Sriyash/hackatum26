"""Turn a run JSONL into one self-contained HTML page (no internet needed).

    python -m shield.view runs/egress/none-seed1.jsonl [more.jsonl ...]   -> same path with .html

Per rack: temperature, smoke, occupancy and dose over ticks; actuators on; actions and deaths marked.
The page shows the raw file name and line numbers, so anything on a slide can be traced back.
"""
import json
import sys

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Run viewer</title>
<style>
:root{--bg:#fff;--fg:#1b1b1b;--mut:#6b6b6b;--grid:#e6e6e6;--t:#d9480f;--s:#5f3dc4;--o:#1971c2;--d:#c92a2a;--a:#2b8a3e}
@media (prefers-color-scheme:dark){:root{--bg:#15171a;--fg:#e8e8e8;--mut:#9a9a9a;--grid:#2a2d31}}
body{background:var(--bg);color:var(--fg);font:14px/1.4 system-ui,sans-serif;margin:16px;max-width:1100px}
h1{font-size:18px;margin:0 0 4px}.mut{color:var(--mut)}.rack{margin:14px 0;border-top:1px solid var(--grid);padding-top:8px}
svg{width:100%;height:150px;display:block}.legend span{margin-right:12px}.dead{color:var(--d);font-weight:600}
table{border-collapse:collapse;font-size:12px}td,th{padding:2px 8px;border-bottom:1px solid var(--grid);text-align:left}
</style></head><body>
<h1 id="title"></h1><div class="mut" id="meta"></div>
<div class="legend mut"><span style="color:var(--t)">— temperature (°C, max top/bottom)</span><span style="color:var(--s)">— smoke</span>
<span style="color:var(--o)">▒ occupancy (0–1)</span><span style="color:var(--d)">— dose (fatal at 20) · ✕ death</span><span style="color:var(--a)">▲ action</span></div>
<div id="racks"></div><h2>Actions (file line numbers)</h2><table id="acts"><tr><th>line</th><th>tick</th><th>by</th><th>command</th><th>reply</th><th>reason</th></tr></table>
<script>
const RUN = __DATA__;
const ticks = RUN.lines.filter(l=>l.rec.kind==="tick"), acts = RUN.lines.filter(l=>l.rec.kind==="action");
const meta = RUN.lines[0].rec, fin = RUN.lines.find(l=>l.rec.kind==="final");
document.getElementById("title").textContent = RUN.file;
document.getElementById("meta").textContent = JSON.stringify(Object.fromEntries(Object.entries(meta).filter(([k])=>!["kind","t"].includes(k))))
  + (fin ? `  ·  final: fatalities ${fin.rec.score.fatalities} (racks ${fin.rec.score.fatal_racks}), safety ${fin.rec.score.safety_score}, asset ${fin.rec.score.asset_score} [line ${fin.line}]` : "");
const N = ticks.length ? ticks[ticks.length-1].rec.tick : 1, T0 = ticks.length ? ticks[0].rec.tick : 0;
const X = t => 40 + (t-T0)/Math.max(1,N-T0)*1040;
function path(pts, ymax){return pts.map((p,i)=>(i?"L":"M")+X(p[0]).toFixed(1)+","+(140-Math.min(1,p[1]/ymax)*130).toFixed(1)).join("")}
const racks = [...new Set(ticks.flatMap(l=>l.rec.racks.map(r=>r.rack_id)))];
const box = document.getElementById("racks");
for (const id of racks){
  const pre = `rack${id}-`, v=(l,s)=>Math.max(...["top","bottom"].map(p=>l.rec.readings[`${pre}${p}-${s}`]??0));
  const temp=ticks.map(l=>[l.rec.tick,v(l,"temperature")]), smoke=ticks.map(l=>[l.rec.tick,v(l,"smoke")]);
  const rr=ticks.map(l=>[l.rec.tick,l.rec.racks.find(r=>r.rack_id===id)]);
  const active = rr.some(([,r])=>r.dose>0||r.occupancy>0.05||r.fatality) || temp.some(p=>p[1]>45);
  if(!active) continue;
  const tmax=Math.max(100,...temp.map(p=>p[1])), death=rr.find(([,r])=>r.fatality);
  let s=`<svg viewBox="0 0 1100 150"><line x1="40" y1="140" x2="1080" y2="140" stroke="var(--grid)"/>`;
  s+=rr.map(([t,r])=>`<rect x="${X(t)-3}" y="${140-r.occupancy*130}" width="6" height="${r.occupancy*130}" fill="var(--o)" opacity=".18"/>`).join("");
  s+=`<path d="${path(temp,tmax)}" stroke="var(--t)" fill="none" stroke-width="1.6"/>`;
  s+=`<path d="${path(smoke,100)}" stroke="var(--s)" fill="none" stroke-width="1.6"/>`;
  s+=`<path d="${path(rr.map(([t,r])=>[t,r.dose]),20)}" stroke="var(--d)" fill="none" stroke-width="2"/>`;
  s+=`<line x1="40" y1="10" x2="1080" y2="10" stroke="var(--d)" stroke-dasharray="3 4" opacity=".5"/>`;
  for(const a of acts.filter(a=>a.rec.name.startsWith(pre))) s+=`<text x="${X(a.rec.tick)}" y="148" font-size="10" fill="var(--a)" text-anchor="middle">▲<title>line ${a.line}: ${a.rec.name}=${a.rec.value} → ${a.rec.reply.status}</title></text>`;
  if(death) s+=`<text x="${X(death[0])}" y="16" font-size="14" fill="var(--d)" text-anchor="middle">✕</text>`;
  s+=`<text x="2" y="14" font-size="10" fill="var(--mut)">${tmax.toFixed(0)}°</text><text x="2" y="140" font-size="10" fill="var(--mut)">t${T0}</text><text x="1050" y="140" font-size="10" fill="var(--mut)">t${N}</text></svg>`;
  const d=document.createElement("div"); d.className="rack";
  d.innerHTML=`<b>rack ${id}</b> ${death?`<span class="dead">died at tick ${death[0]}</span>`:""} <span class="mut">max dose ${Math.max(...rr.map(([,r])=>r.dose)).toFixed(2)}</span>`+s;
  box.appendChild(d);
}
const tb=document.getElementById("acts");
for(const a of acts){const r=a.rec,tr=document.createElement("tr");
 tr.innerHTML=`<td>${a.line}</td><td>${r.tick}</td><td>${r.by}</td><td>${r.name}=${r.value}</td><td>${r.reply.status??JSON.stringify(r.reply)}</td><td>${r.reply.reason??""}</td>`;tb.appendChild(tr)}
</script></body></html>"""


def render(path: str) -> str:
    lines = [{"line": i + 1, "rec": json.loads(l)} for i, l in enumerate(open(path)) if l.strip()]
    out = path.rsplit(".", 1)[0] + ".html"
    with open(out, "w") as f:
        f.write(PAGE.replace("__DATA__", json.dumps({"file": path, "lines": lines}).replace("</", "<\\/")))
    return out


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(render(p))
