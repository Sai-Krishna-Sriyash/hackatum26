// Fire phases beyond the four burning ones, and phase-change events (Siemens model, source read 28 Nov).
// REAL inputs: st.firePhase ("suppressed" | "burnt_out" | burning | "none"), st.wetness, st.act.sprinkler.
// DERIVED input: st.fireEvent ("ignited" | "reignited" | "suppressed" | "burnt_out"), the phase change vs the
// previous tick. The simulator has no spread rule: a neighbour ignites because heat flows along the link (drawn by
// links.js); here the neighbour only gets a clear "ignited" marker when its own phase changes. No flames jump racks.
//  - suppressed: a few glowing embers in the roof vent, no flame; steam rises while the rack is wet or sprayed.
//  - burnt_out: drawn by rack.setCharred (app.js); nothing here except the event marker.
import * as THREE from "three";
import { CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { RACK, rackPos } from "../contract.js";
import { ParticlePool } from "./particles.js";

const EMBERS = 14, STEAM = 40, PER = EMBERS + STEAM, EVENT_SECONDS = 4.5;
const LABEL = { ignited: "ignited", reignited: "re-ignited", suppressed: "suppressed", burnt_out: "burnt out" };
const RING = { ignited: 0xff5a1f, reignited: 0xff5a1f, suppressed: 0x0ea5e9, burnt_out: 0x3f3f46 };

function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

export function create(scene, racks) {
  const n = racks.length, rand = rng(0x51ee7);
  const root = new THREE.Group(); root.name = "effect-firestate"; scene.add(root);
  const pool = new ParticlePool(n * PER, { additive: false }); root.add(pool.points);
  const px = new Float32Array(n * PER), py = new Float32Array(n * PER), pz = new Float32Array(n * PER), life = new Float32Array(n * PER), age = new Float32Array(n * PER);
  const sup = new Float32Array(n), steam = new Float32Array(n), evT = new Float32Array(n);
  const rx = [], rz = [], rings = [], labels = [];
  const ringGeo = new THREE.RingGeometry(0.62, 0.72, 48); ringGeo.rotateX(-Math.PI / 2);
  for (let i = 0; i < n; i++) {
    const p = racks[i]?.group?.position ?? rackPos(i + 1); rx[i] = p.x; rz[i] = p.z;
    const m = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color: 0xff5a1f, transparent: true, opacity: 0, depthWrite: false, side: THREE.DoubleSide }));
    m.position.set(rx[i], 0.012, rz[i]); m.visible = false; root.add(m); rings.push(m);
    const el = document.createElement("div"); el.className = "fire-event";
    const lab = new CSS2DObject(el); lab.position.set(rx[i], RACK.h + 0.75, rz[i]); lab.visible = false; root.add(lab); labels.push({ lab, el, kind: null });   // CSS2DRenderer owns style.display
    for (let k = 0; k < PER; k++) { pool.hide(i * PER + k); life[i * PER + k] = 0; }
  }
  function spawn(idx, i, isSteam) {
    px[idx] = rx[i] + (rand() - 0.5) * RACK.w * 0.8; pz[idx] = rz[i] + (rand() - 0.5) * RACK.d * 0.8;
    py[idx] = RACK.h + 0.02; age[idx] = 0; life[idx] = isSteam ? 1.6 + rand() * 1.4 : 0.6 + rand() * 0.9;
  }
  function update(states, dt, time) {
    const h = Math.min(0.05, Math.max(0, dt || 0)), t = time || 0;
    for (let i = 0; i < n; i++) {
      const st = states?.[i];
      const isSup = st?.firePhase === "suppressed";
      const wet = Math.max(st?.wetness ?? 0, (st?.act?.sprinkler ?? 0) > 0.1 ? 0.6 : 0);
      sup[i] += ((isSup ? 1 : 0) - sup[i]) * Math.min(1, h * 2);
      steam[i] += ((isSup || (st?.heat ?? 0) > 0.2 ? Math.min(1, wet * 1.5) : 0) - steam[i]) * Math.min(1, h * 1.5);
      for (let k = 0; k < PER; k++) {
        const idx = i * PER + k, isSteam = k >= EMBERS, lvl = isSteam ? steam[i] : sup[i];
        if (lvl < 0.01) { pool.hide(idx); continue; }
        age[idx] += h;
        if (life[idx] <= 0 || age[idx] >= life[idx]) spawn(idx, i, isSteam);
        const u = age[idx] / life[idx];
        if (isSteam) {
          py[idx] += h * 0.55; px[idx] += Math.sin(t * 1.3 + k) * h * 0.08;
          pool.set(idx, px[idx], py[idx], pz[idx], 0.18 + u * 0.45, lvl * 0.32 * Math.sin(Math.PI * u), 0.93, 0.95, 0.97, 1.0);
        } else {
          const flick = 0.6 + 0.4 * Math.sin(t * 9 + k * 2.1);
          pool.set(idx, px[idx], py[idx] + u * 0.08, pz[idx], 0.05, lvl * 0.9 * flick * (1 - u), 1.0, 0.35 + 0.2 * flick, 0.05, 0.2);
        }
      }
      // event marker
      const ev = st?.fireEvent;
      const ph = st?.firePhase ?? "none";
      const L = labels[i];
      if (ev && LABEL[ev] && L.kind !== ev + ":" + ph) {
        L.kind = ev + ":" + ph; L.ev = ev; evT[i] = EVENT_SECONDS;
        L.el.textContent = `Rack ${String(i + 1).padStart(2, "0")} ${LABEL[ev]}`; L.el.dataset.kind = ev;
        rings[i].material.color.setHex(RING[ev]);
      } else if (evT[i] > 0) {
        // Clear stale event marker when scrubbing to a tick whose phase contradicts it
        const stale = ph === "none"
          || (L.ev === "suppressed" && ph !== "suppressed")
          || (L.ev === "burnt_out" && ph !== "burnt_out")
          || ((L.ev === "ignited" || L.ev === "reignited") && (ph === "suppressed" || ph === "burnt_out"));
        if (stale) { evT[i] = 0; L.kind = null; L.ev = null; }
      }
      if (!ev && evT[i] <= 0) { L.kind = null; L.ev = null; }
      if (evT[i] > 0) {
        evT[i] -= h;
        const u = 1 - evT[i] / EVENT_SECONDS;
        rings[i].visible = true; rings[i].scale.setScalar(1 + u * 0.8); rings[i].material.opacity = 0.85 * (1 - u);
        L.lab.visible = true;
      } else { rings[i].visible = false; L.lab.visible = false; }
    }
    pool.commit(typeof window !== "undefined" ? window.innerHeight : 900);
  }
  function setVisible(v) { root.visible = !!v; }
  function dispose() { scene.remove(root); pool.dispose(); ringGeo.dispose(); for (const r of rings) r.material.dispose(); for (const L of labels) L.el.remove(); }
  return { update, setVisible, dispose };
}
