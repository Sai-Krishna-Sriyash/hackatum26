// Loads ?fixture=demo in headless Chromium and checks what the demo relies on.
//   npm test                         checks only
//   npm run screenshots [-- <dir>]   checks, then screenshots in both themes at 1440x900 and 1280x720
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { mkdirSync } from "node:fs";
import { extname, join, normalize, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".jsonl": "text/plain", ".json": "application/json" };
const shots = process.argv.includes("--screenshots");
const shotDir = process.argv.filter((a) => !a.startsWith("--")).slice(2)[0] || join(ROOT, "test", "screenshots");

// Tiny static server for dashboard/ (fetch() of fixtures needs http, not file://).
const server = createServer(async (req, res) => {
  let path = normalize(decodeURIComponent(new URL(req.url, "http://x").pathname)).replace(/^(\.\.[/\\])+/, "");
  if (path === "/") path = "/index.html";
  try {
    const body = await readFile(join(ROOT, path));
    res.writeHead(200, { "content-type": TYPES[extname(path)] || "application/octet-stream" }).end(body);
  } catch { res.writeHead(404).end("not found"); }
});
await new Promise((r) => server.listen(0, "127.0.0.1", r));
const base = `http://127.0.0.1:${server.address().port}/`;

let failed = 0;
const check = (name, ok, detail = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? "  " + detail : ""}`); if (!ok) failed++; };

// Today's proxy format with the twin (2.4) and belief ticks/ages (2.3) maps onto the record.
{
  const vm = await import("node:vm");
  const sandbox = { module: { exports: {} } };
  vm.runInNewContext(await readFile(join(ROOT, "records.js"), "utf8"), sandbox);
  const R = sandbox.module.exports;
  const line = { t: 1, by: "agent", name: "rack3-gas_pump", value: 1, allow: false, rules: ["R-GAS-01", "R-GAS-02", "T-TWIN"],
    reason: "twin ...", repair: [], latency_ms: 210,
    twin: { allowed: [{ combined: 19.6, fatality: true, dose: 0, hw_loss: 0.2 }, { combined: 80, fatality: false, dose: 0, hw_loss: 0 }],
      blocked: [{ combined: 92, fatality: false, dose: 0, hw_loss: 1.1 }], block: true, rule: "A", ms: 210 },
    belief: { rack: 3, occupancy: "unknown", peak: { smoke: null, temperature: 60 }, data_ok: false,
      stale: ["rack3-top-smoke"], ages: { "rack3-top-smoke": 41 }, tick: 1842 } };
  const r = R.parseJsonl(JSON.stringify(line)).records[0];
  check("proxy line: tick from belief", r.tick === 1842 && !r.tick_observed);
  check("proxy line: stale age from belief", r.evidence.find((e) => e.sensor === "smoke").age_s === 41);
  check("proxy line: twin → futures, worst allowed is fatal", r.futures.allowed.outcome === "fatal" && r.futures.allowed.harm
    && r.futures.blocked.outcome === "0 harm" && /Worst of 2 plausible states/.test(r.futures.allowed.detail));
  const runs = R.newestFirst([{ run: 1, tick: 1294, line: 1 }, { run: 2, tick: 20, line: 2 }, { run: 2, tick: 5, line: 3 }]);
  check("timeline: a newer simulator run sorts above an older one with higher ticks", runs[0].tick === 20 && runs[2].tick === 1294);
  check("proxy line: T-TWIN fails, rule-floor rules pass", r.rules.find((x) => x.id === "T-TWIN").verdict === "fail"
    && r.rules.find((x) => x.id === "R-GAS-01").verdict === "pass");
}

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.(googleapis|gstatic)/.test(m.text())) errors.push(m.text()); });
  await page.goto(base + "?fixture=demo");
  await page.waitForSelector("[data-testid=detail]");

  check("no page errors", errors.length === 0, errors.join(" | "));
  check("10 rack tiles", (await page.locator(".sh-rack").count()) === 10, `got ${await page.locator(".sh-rack").count()}`);
  check("all 9 fixture records in the timeline", (await page.locator(".rows .sh-row").count()) === 9);
  check("connection says replay", /Replay: demo\.jsonl/.test(await page.locator("[data-testid=conn]").innerText()));
  check("sim time is the newest tick", (await page.locator("[data-testid=simtime]").innerText()) === "t=1871");

  // The modify row is selected by default and shows the ghost future.
  const sel = page.locator('.sh-row[aria-selected="true"]');
  check("one row selected", (await sel.count()) === 1);
  check("selected row is the Modify gas_pump at t=1842", (await sel.locator(".sh-badge").getAttribute("data-d")) === "modify"
    && /t=1842/.test(await sel.innerText()) && /gas_pump=1/.test(await sel.innerText()));
  const ghost = page.locator("[data-testid=futures] .f.ghost");
  check("ghost future drawn", (await ghost.count()) === 1);
  check("ghost is the allowed branch, lethal", /If allowed/.test(await ghost.innerText()) && /lethal in 12 s/.test(await ghost.innerText()));
  check("ghost trace drawn in the gas_agent chart", (await page.locator("[data-testid=chart-gas_agent] path.c-ghost").count()) === 1);
  check("true channel shown in replay", (await page.locator("[data-testid=chart-smoke] path.c-true").count()) === 1);

  // Missing data renders as a gap, not zero.
  const chart = page.locator("[data-testid=chart-presence]");
  const gapW = await chart.locator("rect.gap").first().getAttribute("width");
  check("presence chart has a gap band", gapW != null && +gapW > 0, `width ${gapW}`);
  const d = await chart.locator("path.c-measured").getAttribute("d");
  const ys = [...d.matchAll(/[ML]([\d.]+) ([\d.]+)/g)].map((m) => +m[2]);
  const baseline = 120 - 20; // ChannelChart: H - pad, i.e. where 0 is drawn
  check("measured presence has readings before the gap", ys.length >= 2, `${ys.length} points`);
  check("no zero drawn where the sensor was stale", ys.every((y) => Math.abs(y - baseline) > 1), `ys ${[...new Set(ys)].join(",")}`);
  const oxy = page.locator('[data-testid=evidence] .sh-q[data-q="missing"]');
  check("missing oxygen shows as missing, with no value", (await oxy.count()) === 1 && /missing/.test(await oxy.innerText()) && !/\d/.test(await oxy.innerText()));

  // Keyboard: Down then Enter selects the next row (t=1842 → t=1831).
  await sel.focus();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  check("keyboard Down + Enter selects the next row", /t=1831/.test(await page.locator('.sh-row[aria-selected="true"]').innerText()));
  check("allow without futures says no prediction", (await page.locator("[data-testid=no-futures]").count()) === 1);

  // Filters: Block chip leaves only block rows.
  await page.getByRole("button", { name: "Block", exact: true }).click();
  const badges = await page.locator(".rows .sh-row .sh-badge").evaluateAll((els) => els.map((e) => e.dataset.d));
  check("Block filter shows only block rows", badges.length === 1 && badges[0] === "block", badges.join(","));
  await page.getByRole("button", { name: "Block", exact: true }).click();

  // Live mode drops `true`: serve the fixture as the API and check the smoke chart has no true line.
  const live = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await live.route("**/decisions*", async (r) => r.fulfill({ body: await readFile(join(ROOT, "fixtures/demo.jsonl"), "utf8") }));
  await live.goto(base + "?api=" + encodeURIComponent(base.replace(/\/$/, "")));
  await live.waitForSelector("[data-testid=chart-smoke]");
  check("live mode never shows true state", (await live.locator("path.c-true").count()) === 0);
  check("connection says live", /Live/.test(await live.locator("[data-testid=conn]").innerText()));
  await live.close();

  // Results tab: offline experiment results from /api/results (served here by a stub).
  const res = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const rerr = []; res.on("pageerror", (e) => rerr.push(String(e)));
  await res.route("**/api/results", (r) => r.fulfill({ contentType: "application/json", body: JSON.stringify({
    batch: [{ id: "t1", args: { seeds: "1-2", ticks: 600, profile: "realistic" },
      summary: [{ setup: "none", runs: 2, deaths_total: 3, avoidable_deaths: 1, runs_with_death: 2, near_miss_dose_mean: 0, safety_mean: 0, asset_mean: 90, combined_mean: 18, agent_blocked: 0, agent_modified: 0, layer_ms_max: "" },
                { setup: "ours", runs: 2, deaths_total: 1, avoidable_deaths: 0, runs_with_death: 1, near_miss_dose_mean: 0, safety_mean: 50, asset_mean: 85, combined_mean: 57, agent_blocked: 4, agent_modified: 2, layer_ms_max: 1.2 }],
      runs: [{ setup: "none", scenario: "early_fire", seed: "1", fatalities: "3", combined_score: "18", error: "" },
             { setup: "ours", scenario: "early_fire", seed: "1", fatalities: "1", combined_score: "57", error: "" }] }],
    ab: { mtime: 0, rows: [{ arm: "off-none", scenario: "gas_occupied", seed: 1, deaths: 1, combined: 19.6 },
                           { arm: "off-rules", scenario: "gas_occupied", seed: 1, deaths: 0, combined: 98 }] },
    search: { tag: "t", intro: "40 attacks.", killers: "None.", styles_head: ["style", "none", "shield"],
      styles: [{ style: "lethal", none: "27 in 8", shield: "0 in 8" }],
      setups: [{ setup: "none", attacks: 40, "attacks with a death": 27, deaths: 91, "avoidable deaths": 52, "mean near-miss dose": 4.31, "mean combined": 36.6 },
               { setup: "shield", attacks: 40, "attacks with a death": 14, deaths: 39, "avoidable deaths": 0, "mean near-miss dose": 0.05, "mean combined": 60.7 }] },
    watchdog: [{ file: "runs/watchdog/compare-seeds1-5.json", seeds: "seeds1-5",
      variants: [{ variant: "no_action", runs: 5, died: 5 }, { variant: "early_cool", runs: 5, died: 0 }] }],
    attack: { tried: 40, deaths: 0, kind: "search", total_deaths: 39, baseline_deaths: 52, baseline_tried: 40, source: "runs/attack/t/summary.md" } }) }));
  await res.goto(base + "?fixture=demo");
  await res.locator("[data-testid=tab-results]").click();
  await res.waitForSelector("[data-testid=batch-summary]");
  check("results tab: batch summary has one row per setup", (await res.locator("[data-testid=batch-summary] tbody tr").count()) === 2);
  check("results tab: says the bench layer is not shield/", /not the shield\/ layer/.test(await res.locator("[data-testid=bench-caveat]").innerText()));
  check("results tab: A/B table has a row per scenario plus All", (await res.locator("[data-testid=ab-table] tbody tr").count()) === 2);
  check("results tab: attacker search table, one row per setup", (await res.locator("[data-testid=attack-table] tbody tr").count()) === 2);
  check("results tab: watchdog bars drawn", (await res.locator("[data-testid=bars-wd-seeds1-5] .barrow").count()) === 2);
  check("results tab: no page errors", rerr.length === 0, rerr.join(" | "));
  await res.close();

  // Theme toggle sets data-theme on <html>.
  await page.locator("[data-testid=theme]").click();
  check("theme toggle sets data-theme=light", (await page.evaluate(() => document.documentElement.dataset.theme)) === "light");

  if (shots) {
    mkdirSync(shotDir, { recursive: true });
    for (const [w, hgt] of [[1440, 900], [1280, 720]]) {
      for (const theme of ["dark", "light"]) {
        const p = await browser.newPage({ viewport: { width: w, height: hgt } });
        await p.goto(`${base}?fixture=demo&theme=${theme}`);
        await p.waitForSelector("[data-testid=futures]");
        await p.evaluate(() => document.fonts.ready);
        const file = join(shotDir, `demo-${theme}-${w}x${hgt}.png`);
        await p.screenshot({ path: file });
        console.log("screenshot", file);
        await p.close();
      }
    }
  }
} finally {
  await browser.close();
  server.close();
}
console.log(failed ? `${failed} check(s) failed` : "all checks passed");
process.exit(failed ? 1 : 0);
