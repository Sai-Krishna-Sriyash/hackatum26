// 3D view browser checks (tasks 7.3-7.6): tests the REAL app in Live mode through viz3d/feed.py.
// Runs a loopback test controller stub serving the exact Siemens API shapes (all 10 sensor types top/bottom,
// quality+age, all 8 actuators commanded+effective, proximity history, capabilities) and tails the real
// runs/local/decisions.jsonl (if present). Zero mock/demo code inside viz3d/.
//   node viz3d/test/view.test.mjs [--screenshots]
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { createServer } from "node:http";
import { mkdirSync, existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { ACTUATORS, SENSOR_TYPES } from "../src/contract.js";

const HERE = dirname(fileURLToPath(import.meta.url)), REPO = join(HERE, "..", "..");
const SHOTS = process.argv.includes("--screenshots");
const FEED_PORT = 8391;
let fails = 0;
const ok = (c, m, x = "") => { console.log(`${c ? "PASS" : "FAIL"}  ${m}${x ? "  " + x : ""}`); if (!c) fails++; };

// Pick a real blocked/repaired decision tick from runs/local/decisions.jsonl if present so the ghost matches a real line
let refTick = 152, refRack = 6;
const dlogPath = join(REPO, "runs/local/decisions.jsonl");
if (existsSync(dlogPath)) {
  const lines = readFileSync(dlogPath, "utf8").trim().split("\n").map((l) => { try { return JSON.parse(l); } catch { return null; } }).filter(Boolean);
  const lastNonAllow = [...lines].reverse().find((d) => !d.allow && d.belief?.tick != null);
  if (lastNonAllow) { refTick = lastNonAllow.belief.tick; refRack = lastNonAllow.belief.rack ?? 6; }
}

// Loopback controller stub speaking the exact Siemens controller HTTP schema
const readings = {}, quality = {}, effective = {}, commanded = {};
const defaults = { temperature: 24.5, smoke: 0.2, co2: 430, oxygen: 20.9, gas_agent: 0, proximity: 0.01, humidity: 42, airflow: 1.2, pressure: 101.3, power: 2.1 };
for (let r = 1; r <= 10; r++) {
  for (const t of SENSOR_TYPES) for (const p of ["top", "bottom"]) {
    const k = `rack${r}-${p}-${t}`;
    readings[k] = defaults[t];
    quality[k] = { status: "good", age_seconds: 1.0, sample_tick: refTick };
  }
  for (const a of ACTUATORS) { effective[`rack${r}-${a}`] = 0; commanded[`rack${r}-${a}`] = 0; }
}
// Rack refRack has elevated temperature/smoke, power cut, sprinkler, alarm, evac_light, occupied proximity
readings[`rack${refRack}-top-temperature`] = 148.0;
readings[`rack${refRack}-bottom-temperature`] = 74.0;
readings[`rack${refRack}-top-smoke`] = 34.0;
readings[`rack${refRack}-bottom-smoke`] = 12.0;
readings[`rack${refRack}-bottom-gas_agent`] = 8.4;
readings[`rack${refRack}-top-gas_agent`] = 3.1;
readings[`rack${refRack}-bottom-oxygen`] = 17.8;
readings[`rack${refRack}-top-proximity`] = 0.42;
quality[`rack${refRack}-bottom-co2`] = { status: "stale", age_seconds: 18.0, sample_tick: refTick - 18 };
delete readings[`rack${refRack}-bottom-humidity`];
quality[`rack${refRack}-bottom-humidity`] = { status: "missing", age_seconds: null, sample_tick: null };
effective[`rack${refRack}-alarm`] = 0.9; commanded[`rack${refRack}-alarm`] = 1.0;
effective[`rack${refRack}-evac_light`] = 0.95; commanded[`rack${refRack}-evac_light`] = 1.0;
effective[`rack${refRack}-power_breaker`] = 0.85; commanded[`rack${refRack}-power_breaker`] = 1.0;
effective[`rack${refRack}-sprinkler`] = 0.6; commanded[`rack${refRack}-sprinkler`] = 1.0;

const ctl = createServer((req, res) => {
  const url = req.url || "/";
  res.setHeader("Content-Type", "application/json");
  if (url.startsWith("/capabilities")) return res.end(JSON.stringify({ guardrails_enabled: false }));
  if (url.startsWith("/sensors/readings")) return res.end(JSON.stringify({ readings, quality }));
  if (url.startsWith("/actuators")) return res.end(JSON.stringify({ actuators: commanded }));
  if (url.startsWith("/simulation/state")) return res.end(JSON.stringify({ tick: refTick, actuator_effective: effective }));
  const hm = /^\/sensors\/rack(\d+)-(top|bottom)-proximity\/history/.exec(url);
  if (hm) {
    const r = +hm[1];
    // Real simulator proximity carries ~0.02 noise when occupied and clamps to 0.0 when empty (matches shield/belief.py frozen-sensor check)
    const samples = Array.from({ length: 10 }, (_, i) => ({
      value: r === refRack ? +(0.40 + (i % 3) * 0.015).toFixed(3) : 0.0,
      quality: { status: "good", sample_tick: refTick - 9 + i },
    }));
    return res.end(JSON.stringify({ samples }));
  }
  res.statusCode = 404; res.end(JSON.stringify({ error: "not found" }));
});
await new Promise((r) => ctl.listen(0, "127.0.0.1", r));
const CTL_PORT = ctl.address().port;

const py = join(REPO, ".venv/bin/python");
const srv = spawn(py, ["-m", "viz3d.feed", "--port", String(FEED_PORT), "--controller", `http://127.0.0.1:${CTL_PORT}`, "--period", "0.5"], {
  cwd: REPO, env: { ...process.env, CONTROLLER_TOKEN: "test-loopback-only" }, stdio: ["ignore", "pipe", "pipe"],
});
await new Promise((r) => { srv.stdout.on("data", (d) => String(d).includes("3D view") && r()); setTimeout(r, 4000); });

const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const page = await browser.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
const errors = [];
page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
page.on("console", (m) => { if (m.type() === "error") errors.push(`console: ${m.text()}`); });

try {
  await page.goto(`http://127.0.0.1:${FEED_PORT}/?dev`, { waitUntil: "load" });
  await page.waitForFunction(() => window.__viz?.ready && window.__viz?.state?.racks?.length === 10, null, { timeout: 30000 });
  await page.evaluate(() => { window.__viz.setCinematic(false); window.__viz.warm(2.5); });
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

  ok((await page.$("#m-demo")) === null, "no demo tab exists in UI");
  ok((await page.evaluate(() => window.__viz.mode)) === "live", "app boots directly in live mode");
  ok(/measured data only/i.test(await page.textContent("#truth")), "truth pill labels live mode as measured data only");
  ok(/guardrails off/i.test(await page.textContent("#guardrails")), "guardrails pill shows real controller state");
  ok(!(await page.isHidden("#lockdown")) && /arrivals locked/i.test(await page.textContent("#lockdown")), "lockdown pill derives room-wide lockdown");

  // No stray door-lock or hvac tags on quiet racks
  const strayTags = await page.evaluate(() => [...document.querySelectorAll(".door-tag, .hvac-tag, .fire-event")].filter((el) => getComputedStyle(el).display !== "none").map((el) => el.textContent));
  ok(strayTags.length === 0, "no stray door/hvac/fire CSS2D labels when unlocked and hvac off", JSON.stringify(strayTags));

  // Canvas is not blank
  const png = await page.screenshot({ clip: { x: 0, y: 0, width: 1280, height: 720 }, timeout: 120000 });
  const lum = await page.evaluate(async (b64) => {
    const img = new Image(); img.src = "data:image/png;base64," + b64; await img.decode();
    const g = document.createElement("canvas"); g.width = 160; g.height = 90;
    const x = g.getContext("2d"); x.drawImage(img, 0, 0, 160, 90); const d = x.getImageData(0, 0, 160, 90).data;
    let s = 0, s2 = 0; for (let i = 0; i < d.length; i += 4) { const l = (d[i] + d[i + 1] + d[i + 2]) / 3; s += l; s2 += l * l; }
    const n = d.length / 4, m = s / n; return { mean: m, sd: Math.sqrt(s2 / n - m * m) };
  }, png.toString("base64"));
  ok(lum.sd > 3, "canvas is not blank", JSON.stringify(lum));

  // Legend tags
  const tags = await page.evaluate(() => [...document.querySelectorAll(".tag")].map((e) => e.textContent));
  ok(["real", "derived", "decoration"].every((k) => tags.includes(k)), "legend tags real / derived / decoration");

  // Select rack refRack and verify inspect panel covers all data points
  await page.evaluate((id) => { window.__viz.select(id); window.__viz.preset("close", id); }, refRack);
  await page.waitForTimeout(200);
  const panel = await page.textContent("#i-body");
  ok(/from sensors/i.test(panel) && !/flaming|flashover/i.test(panel), "live fire labelled 'from sensors' with no true fire phase");
  ok(/occupied \(shield belief\)/i.test(panel), "inspect panel shows shield occupancy belief");
  ok(/source: feed \/api\/live/.test(panel), "inspect panel names feed /api/live");
  const sensorRows = await page.evaluate(() => document.querySelectorAll("#i-body table.sens tbody tr").length);
  const actRows = await page.evaluate(() => document.querySelectorAll("#i-body .acts .act").length);
  ok(sensorRows === SENSOR_TYPES.length, `inspect panel shows all ${SENSOR_TYPES.length} sensor types`, String(sensorRows));
  ok(actRows === ACTUATORS.length, `inspect panel shows all ${ACTUATORS.length} actuators`, String(actRows));
  const staleShownAsValue = await page.evaluate(() => [...document.querySelectorAll("#i-body td.q-stale, #i-body td.q-bad")].some((td) => !/stale|missing/i.test(td.textContent)));
  ok(!staleShownAsValue, "stale/missing readings are labelled stale/missing, never as 0");
  // Click temperature sensor row -> live measure sparkline appears
  await page.click('#i-body tr[data-type="temperature"]');
  ok((await page.$("#i-body .measure svg.spark")) !== null, "live sensor history sparkline renders on sensor click");

  // All-200 sensor wall
  await page.click("#wall-btn");
  const wallCells = await page.evaluate(() => document.querySelectorAll("#wall tbody td:not(.rk)").length);
  ok(wallCells === 200, "Sensors wall renders all 200 sensor readings", String(wallCells));
  await page.click("#wall-btn");

  // Hover over a sensor on rack refRack -> full rack + all 10 sensor details tooltip appears
  await page.evaluate((id) => { window.__viz.select(null); window.__viz.preset("close", id); }, refRack);
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  const sxy = await page.evaluate((id) => window.__viz.sensorXY(id, "temperature", "top"), refRack);
  await page.mouse.move(sxy.x, sxy.y);
  await page.waitForTimeout(100);
  const tipRows = await page.evaluate(() => !document.querySelector("#tip").hidden ? document.querySelectorAll("#tip .tip-sens tbody tr").length : 0);
  ok(tipRows === SENSOR_TYPES.length, `hover tooltip shows all ${SENSOR_TYPES.length} sensor types`, String(tipRows));
  if (SHOTS) {
    mkdirSync(join(HERE, "shots"), { recursive: true });
    await page.screenshot({ path: join(HERE, "shots", "live-hover.png"), timeout: 120000 });
  }
  await page.mouse.move(5, 5);

  if (SHOTS) {
    mkdirSync(join(HERE, "shots"), { recursive: true });
    for (const [cam, sel] of [["overview", null], ["aisle", null], ["close", refRack]]) {
      await page.evaluate(([c, id]) => { window.__viz.select(id); window.__viz.preset(c, id ?? 6); window.__viz.warm(2.5); }, [cam, sel]);
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      await page.waitForTimeout(150);
      await page.screenshot({ path: join(HERE, "shots", `live-${cam}.png`), timeout: 120000 });
    }
    console.log("      screenshots in viz3d/test/shots/live-{hover,overview,aisle,close}.png");
  }

  ok(errors.length === 0, "zero console errors", errors.slice(0, 5).join(" | "));
} finally {
  await browser.close();
  srv.kill();
  ctl.close();
}
console.log(fails ? `\n${fails} check(s) failed` : "\nall view checks passed");
process.exit(fails ? 1 : 0);
