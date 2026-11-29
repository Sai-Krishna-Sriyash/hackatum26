// HVAC and exhaust, drawn the way the Siemens model has them (source read 28 Nov; docs/sim-model.md).
// REAL inputs: st.act.hvac, st.cmd.hvac, st.act.exhaust_fan (effective / commanded), st.powered (1 - power_breaker),
// st.smoke (0..1, tints the exhaust plume).
//  - HVAC is the rack's OWN cooling unit. It has no floor vent and no duct. Drawn as cold air circulating inside the
//    rack: down behind the door, back along the floor, up the rear, forward under the roof. Its strength is
//    effective hvac x powered: a power cut stops the airflow and the cooling.
//    Its second effect, every link touching the rack running (1 + hvac) faster, is drawn by links.js.
//    The tag shows "HVAC 0.80", or "HVAC off · power cut" when it is commanded but the rack is cut.
//  - Exhaust vents to an implicit outside: a plume leaving the roof fan, tinted by smoke. It keeps working with the
//    power cut. The roof fan spins with exhaust only (app.js).
// The loop path and the plume position are DECORATION. Their strength, on/off state and colour are REAL.
import * as THREE from "three";
import { CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { ParticlePool } from "./particles.js";
import { RACK, rackPos } from "../contract.js";

const LOOP = 42, PLUME = 26, PER = LOOP + PLUME;
const FAN_Z = -0.28;
const C_COLD = [0.15, 0.55, 0.95], C_CLEAN = [0.55, 0.6, 0.66], C_SMOKE = [0.3, 0.32, 0.36];

export function create(scene, racks) {
  const n = RACK.count, root = new THREE.Group(); root.name = "effect-vent"; scene.add(root);
  const pool = new ParticlePool(n * PER, { additive: false }); root.add(pool.points);
  const ox = new Float32Array(n), oz = new Float32Array(n), hv = new Float32Array(n), ex = new Float32Array(n);
  const phase = new Float32Array(n * PER);
  const tags = [];
  for (let i = 0; i < n; i++) {
    const p = racks?.[i]?.group?.position ?? rackPos(i + 1); ox[i] = p.x; oz[i] = p.z;
    for (let k = 0; k < PER; k++) { phase[i * PER + k] = (k * 0.6180339) % 1; pool.hide(i * PER + k); }
    const el = document.createElement("div"); el.className = "hvac-tag";
    const o = new CSS2DObject(el); o.position.set(p.x, RACK.h * 0.4, p.z + RACK.d / 2 + 0.05); o.visible = false; root.add(o);   // front, below the lock tag
    tags.push({ el, o, txt: "" });
  }
  // rectangular loop in the rack's side plane (local y, z); u in [0,1)
  const hy0 = 0.18, hy1 = RACK.h - 0.22, fz = RACK.d / 2 - 0.08, bz = -RACK.d / 2 + 0.08;
  const legV = hy1 - hy0, legH = fz - bz, perim = 2 * (legV + legH);
  function loopAt(u, out) {
    let s = u * perim;
    if (s < legV) { out.y = hy1 - s; out.z = fz; return; }                 // down behind the door (cold supply)
    s -= legV; if (s < legH) { out.y = hy0; out.z = fz - s; return; }      // back along the floor
    s -= legH; if (s < legV) { out.y = hy0 + s; out.z = bz; return; }      // up the rear (warmed)
    s -= legV; out.y = hy1; out.z = bz + s;                                // forward under the roof to the cooler
  }
  const tmp = { y: 0, z: 0 };

  function update(states, dt, time) {
    const h = Math.min(0.05, Math.max(0, dt || 0)), t = time || 0;
    for (let i = 0; i < n; i++) {
      const st = states?.[i];
      const powered = st?.powered ?? 1, hvEff = st?.act?.hvac ?? 0, hvCmd = st?.cmd?.hvac ?? hvEff;
      hv[i] += ((powered >= 0.5 ? hvEff : 0) - hv[i]) * Math.min(1, h * 3);
      ex[i] += ((st?.act?.exhaust_fan ?? 0) - ex[i]) * Math.min(1, h * 3);
      const smoke = Math.min(1, st?.smoke ?? 0);
      // tag
      const txt = hvCmd >= 0.1 && powered < 0.5 ? "HVAC off · power cut" : hvEff >= 0.05 ? `HVAC ${hvEff.toFixed(2)}` : "";
      const T = tags[i];
      if (txt !== T.txt) { T.txt = txt; T.el.textContent = txt; T.o.visible = !!txt; T.el.dataset.kind = txt.includes("off") ? "off" : "on"; }
      for (let k = 0; k < PER; k++) {
        const idx = i * PER + k;
        if (k < LOOP) {
          if (hv[i] < 0.02) { pool.hide(idx); continue; }
          phase[idx] = (phase[idx] + h * (0.12 + 0.28 * hv[i])) % 1;
          loopAt(phase[idx], tmp);
          const lane = ((k % 3) - 1) * 0.22;
          // colour: cold blue on the supply side, paler on the warm return
          const warm = phase[idx] > 0.5 ? 0.45 : 0;
          pool.set(idx, ox[i] + lane, tmp.y, oz[i] + tmp.z, 0.07, 0.75 * hv[i],
            C_COLD[0] + warm * 0.6, C_COLD[1] + warm * 0.25, C_COLD[2] - warm * 0.2, 0.4);
        } else {
          if (ex[i] < 0.02) { pool.hide(idx); continue; }
          phase[idx] = (phase[idx] + h * (0.35 + 0.5 * ex[i])) % 1;
          const u = phase[idx], a = (k * 2.39996) + t * 2.2;
          const r = 0.16 * (1 - u * 0.4);
          const c0 = C_CLEAN[0] + (C_SMOKE[0] - C_CLEAN[0]) * smoke, c1 = C_CLEAN[1] + (C_SMOKE[1] - C_CLEAN[1]) * smoke, c2 = C_CLEAN[2] + (C_SMOKE[2] - C_CLEAN[2]) * smoke;
          pool.set(idx, ox[i] + Math.cos(a) * r, RACK.h + 0.05 + u * 1.1, oz[i] + FAN_Z + Math.sin(a) * r, 0.09 + u * 0.12,
            0.6 * ex[i] * (1 - u), c0, c1, c2, 0.6);
        }
      }
    }
    pool.commit(typeof window !== "undefined" ? window.innerHeight : 900);
  }
  function setVisible(v) { root.visible = !!v; }   // hidden root hides its labels too
  function dispose() { scene.remove(root); pool.dispose(); for (const T of tags) T.el.remove(); }
  return { update, setVisible, dispose };
}
