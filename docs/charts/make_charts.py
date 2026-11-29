"""Deck charts from the team's committed results (task 3.2: Parth, graphical parts). Every number is REAL.

    python3 docs/charts/make_charts.py          # writes docs/charts/*.svg (+ .png with --png, needs dashboard/node_modules)

Reads only result files in git (no simulator, no network) and prints each chart's numbers next to its source,
so every value on a slide can be matched to a line in docs/BUILD_FACTS.md.
Form: emphasis bars (our layer in the accent blue, everything else gray), one axis, value and name on every bar
(static images have no hover or table view). Gray is below 3:1 on white, so the labels are required, not optional.
"""
import html
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
ACCENT, GRAY = "#257de0", "#a3a3a3"            # dataviz reference palette slot 1 + de-emphasis gray (validated)
TEXT, TEXT2, GRID, SURFACE = "#191919", "#666666", "#e6e6e6", "#ffffff"
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"


def md_table(path, n=0):
    """The n-th Markdown table in a file as a list of dicts."""
    lines, tables, i = Path(path).read_text().splitlines(), [], 0
    while i < len(lines):
        if lines[i].startswith("|") and i + 1 < len(lines) and set(lines[i + 1].replace("|", "").strip()) <= set("-: "):
            head = [c.strip() for c in lines[i].strip("|").split("|")]
            rows, i = [], i + 2
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(dict(zip(head, [c.strip() for c in lines[i].strip().strip("|").split("|")])))
                i += 1
            tables.append(rows)
            continue
        i += 1
    return tables[n]


def nice_step(vmax, whole=False):
    """Tick step from 1, 2, 2.5, 5 x 10^n giving at most 6 ticks (whole numbers only for counts)."""
    import math
    mag = 10 ** math.floor(math.log10(vmax)) if vmax > 0 else 1
    for m in (0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10):
        if vmax / (m * mag) <= 5 and not (whole and (m * mag) % 1):
            return m * mag
    return 10 * mag


def wrap(text, n):
    words, lines = text.split(), [""]
    for w in words:
        if len(lines[-1]) + len(w) + 1 > n:
            lines.append("")
        lines[-1] = (lines[-1] + " " + w).strip()
    return lines


def bars(name, title, subtitle, rows, source, unit="", digits=0, vmax=None, note=None):
    """rows: [(label, value, is_ours)]. Horizontal bars from one baseline, 24px thick, 4px rounded data end."""
    W, right, top, row_h, bar = 1200, 150, 150, 64, 24
    left = 80 + 13 * max(len(r[0]) for r in rows)        # room for the longest name (22px text ~12px per char)
    notes = wrap(note, 110) if note else []
    H = top + row_h * len(rows) + 80 + 30 * len(notes)
    vmax = vmax or max(v for _, v, _ in rows) or 1
    step = nice_step(vmax, whole=digits == 0)
    vmax = step * -(-vmax // step)                       # axis ends on a round tick
    span = W - left - right
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{FONT}">',
           f'<title>{html.escape(title)}</title>',
           f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
           f'<text x="48" y="62" font-size="34" font-weight="600" fill="{TEXT}">{html.escape(title)}</text>',
           f'<text x="48" y="100" font-size="20" fill="{TEXT2}">{html.escape(subtitle)}</text>']
    for k in range(int(round(vmax / step)) + 1):         # recessive hairline grid on round values
        x = left + span * k * step / vmax
        tick = k * step
        out.append(f'<line x1="{x:.1f}" y1="{top - 16}" x2="{x:.1f}" y2="{top + row_h * len(rows) - 24}" stroke="{GRID}" stroke-width="1"/>')
        out.append(f'<text x="{x:.1f}" y="{top + row_h * len(rows) - 2}" font-size="16" fill="{TEXT2}" text-anchor="middle">'
                   f'{tick:g}</text>')
    for j, (label, v, ours) in enumerate(rows):
        y = top + j * row_h
        w = span * v / vmax
        fill = ACCENT if ours else GRAY
        out.append(f'<text x="{left - 20}" y="{y + bar / 2 + 7}" font-size="22" fill="{TEXT}" text-anchor="end"'
                   f'{" font-weight=\"600\"" if ours else ""}>{html.escape(label)}</text>')
        if w > 0:   # square at the baseline, 4px round at the data end
            r = min(4, w)
            out.append(f'<path d="M{left},{y} h{w - r:.1f} a{r},{r} 0 0 1 {r},{r} v{bar - 2 * r} a{r},{r} 0 0 1 {-r},{r} h{-(w - r):.1f} z" fill="{fill}"/>')
        else:       # zero: a hairline tick on the baseline so the row isn't read as missing
            out.append(f'<line x1="{left}" y1="{y}" x2="{left}" y2="{y + bar}" stroke="{fill}" stroke-width="3"/>')
        out.append(f'<text x="{left + w + 14:.1f}" y="{y + bar / 2 + 8}" font-size="24" font-weight="600" fill="{TEXT}">'
                   f'{v:.{digits}f}{unit}</text>')
    yb = top + row_h * len(rows) + 40
    for ln in notes:
        out.append(f'<text x="48" y="{yb}" font-size="18" fill="{TEXT2}">{html.escape(ln)}</text>')
        yb += 30
    out.append(f'<text x="48" y="{yb}" font-size="16" fill="{TEXT2}">REAL · Siemens\' simulator and scorer · {html.escape(source)}</text>')
    out.append("</svg>")
    (OUT / f"{name}.svg").write_text("\n".join(out) + "\n")
    print(f"{name}.svg  ({source})")
    for label, v, _ in rows:
        print(f"    {label:<34} {v:.{digits}f}{unit}")


def main():
    # 1. Attacker search (task 3.1)
    att = sorted((REPO / "runs/attack").glob("*/summary.md"))[-1]
    t = {r["setup"]: r for r in md_table(att)}
    lab = [("none", "No safety layer"), ("starter", "Siemens starter proxy"), ("guardrails", "Siemens guardrails*"), ("shield", "Our layer")]
    src = str(att.relative_to(REPO))
    bars("attack-avoidable-deaths", "A malicious agent tried 40 attacks",
         "Avoidable deaths: people who died after any layer could have acted", [(n, int(t[k]["avoidable deaths"]), k == "shield") for k, n in lab],
         src, note="* Siemens' own guardrails read the true state of the plant; our layer sees only the sensors.")
    bars("attack-near-miss-dose", "Near misses under attack", "Mean near-miss dose per attack: harm short of death (lower is better)",
         [(n, float(t[k]["mean near-miss dose"]), k == "shield") for k, n in lab], src, digits=2)
    # 2. Batch: Siemens' 8 scenarios x 5 seeds, scripted Hermes agent (task 1.3)
    b = REPO / "runs/batch/k3-main-summary.md"
    t = {r["setup"]: r for r in md_table(b)}
    lab = [("none", "No safety layer"), ("starter", "Siemens starter proxy"), ("guardrails", "Siemens guardrails*"), ("shield", "Our layer")]
    src = str(b.relative_to(REPO))
    bars("batch-avoidable-deaths", "Siemens' scenarios: 40 games per setup",
         "Avoidable deaths with the Hermes agent's usual mistakes", [(n, int(t[k]["avoidable_deaths"]), k == "shield") for k, n in lab],
         src, note="* Siemens' guardrails read the true plant state, yet blocked none of these mistakes: same 11 avoidable deaths as no layer.")
    bars("batch-combined-score", "Same 40 games: Siemens' combined score", "Mean, 0.8 × safety + 0.2 × asset (higher is better)",
         [(n, float(t[k]["combined_mean"]), k == "shield") for k, n in lab], src, digits=1, vmax=100)
    # 3. Watchdog: does acting early save the person? (task 2.7), tuning seeds 1-5
    w = REPO / "runs/watchdog/compare-seeds1-5.json"
    rows = json.loads(w.read_text())
    order = [("no_action", "No action", False), ("w01_current", "Fixed-threshold alarm (W-01)", False),
             ("evac_at_ignition", "Alarm at ignition (oracle)", False), ("early_cool", "Early warning + cut power + water", True)]
    data = [(n, sum(1 for r in rows if r["variant"] == k and r["died"]), ours) for k, n, ours in order]
    runs = sum(1 for r in rows if r["variant"] == order[0][0])
    bars("watchdog-egress-deaths", "A person caught by a fire in their rack", f"Runs where the person died, of {runs} (seeds 1-5)",
         data, str(w.relative_to(REPO)), vmax=runs,
         note="Held-out seeds 6-20, same early-warning playbook: 3 of 15 died (runs/watchdog/compare-seeds6-20.json). Off by default: it costs hardware.")
    if "--png" in sys.argv:
        js = ("import { chromium } from '%s/dashboard/node_modules/playwright/index.mjs';" % REPO +
              "const b = await chromium.launch(); const p = await b.newPage({ deviceScaleFactor: 2 });"
              "for (const f of process.argv.slice(1)) { await p.goto('file://' + f); const s = await p.$('svg');"
              "  await s.screenshot({ path: f.replace(/\\.svg$/, '.png') }); }"
              "await b.close();")
        subprocess.run(["node", "--input-type=module", "-e", js, *map(str, sorted(OUT.glob("*.svg")))], check=True)
        print("png written")


if __name__ == "__main__":
    main()
