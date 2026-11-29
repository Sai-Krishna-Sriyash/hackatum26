import * as THREE from "three";
import { ParticlePool, rng } from "./particles.js";
import { COLOR, RACK, rackPos } from "../contract.js";

const FLAMES_PER_RACK = 90;
const SLOTS_PER_RACK = FLAMES_PER_RACK + 1; // +1 soft additive roof glow sprite
const TAU = 1.5;

const C_CORE = new THREE.Color(0xffbe2e); // saturated amber core: a pale cream core disappears on the light floor
const C_EMBER = new THREE.Color(COLOR.ember);
const C_FIRE = new THREE.Color(COLOR.fire);
const C_DEEP = new THREE.Color(0x5c0c06);

const PHASE_TARGET = { ignition: 0.14, smouldering: 0.36, flaming: 0.72, flashover: 1.0 };

function clamp01(v) {
  return typeof v === "number" && Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0;
}

/**
 * Create the volumetric rack fire, ember, roof glow, and flickering light effect.
 * @param {THREE.Scene} scene
 * @param {Array<{ id: number, group: THREE.Group }>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(visible: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks?.length || RACK.count;
  const totalFlames = count * FLAMES_PER_RACK;
  const pool = new ParticlePool(count * SLOTS_PER_RACK, { additive: false }); // normal blending: additive orange washes out to white on the light floor
  scene.add(pool.points);

  const rand = rng(0x51f1e01);
  const level = new Float32Array(count);
  const phaseMix = new Float32Array(count);
  const rackSeed = new Float32Array(count);
  const lights = new Array(count);
  const fbX = new Float32Array(count);
  const fbZ = new Float32Array(count);
  const fbFace = new Int8Array(count);

  for (let r = 0; r < count; r++) {
    rackSeed[r] = rand() * 40;
    const rp = rackPos(r + 1);
    fbX[r] = rp.x;
    fbZ[r] = rp.z;
    fbFace[r] = rp.face;
    const rack = racks?.[r];
    const p = rack?.group?.position;
    const f = rack ? (rack.face ?? 1) : rp.face;
    const light = new THREE.PointLight(COLOR.fire, 0, 5, 2);
    light.castShadow = false;
    light.visible = true; // always on (intensity 0 when idle): toggling visible recompiles shaders and stutters
    light.position.set(p ? p.x : rp.x, (p ? p.y : 0) + RACK.h + 0.4, (p ? p.z : rp.z) + f * 0.25);
    scene.add(light);
    lights[r] = light;
  }

  // Per-flame simulation arrays (fixed allocation, zero per-frame allocations)
  const px = new Float32Array(totalFlames);
  const py = new Float32Array(totalFlames);
  const pz = new Float32Array(totalFlames);
  const vx = new Float32Array(totalFlames);
  const vy = new Float32Array(totalFlames);
  const vz = new Float32Array(totalFlames);
  const age = new Float32Array(totalFlames);
  const life = new Float32Array(totalFlames);
  const baseSize = new Float32Array(totalFlames);
  const pSeed = new Float32Array(totalFlames);
  const kind = new Uint8Array(totalFlames); // 0 = roof/cabinet plume, 1 = door tongue, 2 = ember
  const alive = new Uint8Array(totalFlames);

  let visible = true;

  function spawn(idx, rx, ry, rz, f, lvl, flash) {
    const hw = RACK.w * 0.42;
    const hd = RACK.d * 0.46;
    const u = rand();
    // Ignition: mostly embers; higher levels: roof/interior plumes + door tongues
    const isEmber = lvl < 0.22 ? u < 0.72 : u < 0.14;
    const isDoor = !isEmber && lvl > 0.25 && rand() < 0.4 + flash * 0.3; // flames lick out of the door gap: the visible tell of a cabinet fire
    kind[idx] = isEmber ? 2 : isDoor ? 1 : 0;

    if (isDoor) {
      // Emit out of front door gap; wraps lower cabinet as flashover rises
      const yMin = RACK.h * (0.58 - flash * 0.46);
      const yMax = RACK.h * 0.97;
      px[idx] = rx + (rand() * 2 - 1) * hw * (0.85 + flash * 0.25);
      py[idx] = ry + yMin + rand() * (yMax - yMin);
      pz[idx] = rz + f * (RACK.d * 0.5 + 0.02 + rand() * 0.08);
      vx[idx] = (rand() - 0.5) * 0.22;
      vy[idx] = 0.55 + rand() * (0.65 + lvl * 0.85);
      vz[idx] = f * (0.18 + rand() * (0.28 + flash * 0.35));
      life[idx] = 0.36 + rand() * (0.34 + lvl * 0.32);
      baseSize[idx] = 0.24 + rand() * (0.22 + lvl * 0.3);
    } else if (isEmber) {
      px[idx] = rx + (rand() * 2 - 1) * hw * 0.9;
      py[idx] = ry + RACK.h * (0.72 + rand() * 0.30);
      pz[idx] = rz + (rand() * 2 - 1) * hd * 0.85;
      vx[idx] = (rand() - 0.5) * 0.25;
      vy[idx] = 0.45 + rand() * (0.65 + lvl * 1.1);
      vz[idx] = (rand() - 0.5) * 0.22;
      life[idx] = 0.55 + rand() * 0.75;
      baseSize[idx] = 0.045 + rand() * 0.05;
    } else {
      // Inside upper cabinet and spilling out roof vents/edges
      const edgeBias = lvl < 0.45 ? 0.85 : 0.72;
      px[idx] = rx + (rand() * 2 - 1) * hw * (edgeBias + flash * 0.32);
      py[idx] = ry + RACK.h * (0.68 + rand() * 0.34) - flash * 0.25 * rand();
      pz[idx] = rz + (rand() * 2 - 1) * hd * (0.78 + flash * 0.28);
      vx[idx] = (rand() - 0.5) * 0.16;
      vy[idx] = 0.35 + lvl * 0.95 + flash * 0.55 + rand() * (0.3 + lvl * 0.45);
      vz[idx] = (rand() - 0.5) * 0.16;
      life[idx] = 0.32 + lvl * 0.48 + flash * 0.24 + rand() * 0.28;
      baseSize[idx] = 0.22 + lvl * 0.4 + flash * 0.2 + rand() * 0.18;
    }
    age[idx] = 0;
    pSeed[idx] = rand() * 62.8;
    alive[idx] = 1;
  }

  function sampleColor(u, lvl, isEmber, out) {
    if (isEmber) {
      const t = Math.min(1, u * 1.3);
      out[0] = C_CORE.r + (C_FIRE.r - C_CORE.r) * t;
      out[1] = C_CORE.g + (C_FIRE.g - C_CORE.g) * t;
      out[2] = C_CORE.b + (C_FIRE.b - C_CORE.b) * t;
      return;
    }
    // Lower flame levels start warmer (ember) rather than hot white-yellow
    const coreMix = Math.max(0, Math.min(1, (lvl - 0.2) * 1.6));
    const r0 = C_EMBER.r + (C_CORE.r - C_EMBER.r) * coreMix;
    const g0 = C_EMBER.g + (C_CORE.g - C_EMBER.g) * coreMix;
    const b0 = C_EMBER.b + (C_CORE.b - C_EMBER.b) * coreMix;

    if (u < 0.22) {
      const t = u / 0.22;
      out[0] = r0 + (C_EMBER.r - r0) * t;
      out[1] = g0 + (C_EMBER.g - g0) * t;
      out[2] = b0 + (C_EMBER.b - b0) * t;
    } else if (u < 0.62) {
      const t = (u - 0.22) / 0.40;
      out[0] = C_EMBER.r + (C_FIRE.r - C_EMBER.r) * t;
      out[1] = C_EMBER.g + (C_FIRE.g - C_EMBER.g) * t;
      out[2] = C_EMBER.b + (C_FIRE.b - C_EMBER.b) * t;
    } else {
      const t = (u - 0.62) / 0.38;
      out[0] = C_FIRE.r + (C_DEEP.r - C_FIRE.r) * t;
      out[1] = C_FIRE.g + (C_DEEP.g - C_FIRE.g) * t;
      out[2] = C_FIRE.b + (C_DEEP.b - C_FIRE.b) * t;
    }
  }

  const rgb = [0, 0, 0];

  function update(states, dt, time) {
    const h = Math.min(0.05, Math.max(0, dt || 0));
    const ease = 1 - Math.exp(-h / TAU);
    const t = time || 0;

    for (let r = 0; r < count; r++) {
      const st = states?.[r];
      const target = clamp01(st?.flame);
      const pName = st?.fire?.phase;
      const targetPhase = pName && PHASE_TARGET[pName] !== undefined ? PHASE_TARGET[pName] : target;

      level[r] += (target - level[r]) * ease;
      phaseMix[r] += (targetPhase - phaseMix[r]) * ease;
      if (target === 0 && level[r] < 0.002) level[r] = 0;

      const lvl = level[r];
      const flash = Math.max(0, (Math.max(lvl, phaseMix[r]) - 0.72) / 0.28);
      const rack = racks?.[r];
      const pos = rack?.group?.position;
      const rx = pos ? pos.x : fbX[r];
      const ry = pos ? pos.y : 0;
      const rz = pos ? pos.z : fbZ[r];
      const f = rack ? (rack.face ?? 1) : fbFace[r];

      // Active fraction scales cleanly with flame level: ignition sparse -> flashover full
      const activeCount = lvl > 0.005 ? Math.max(4, Math.round(FLAMES_PER_RACK * Math.pow(lvl, 0.85))) : 0;
      const basePool = r * SLOTS_PER_RACK;
      const baseSim = r * FLAMES_PER_RACK;

      for (let k = 0; k < FLAMES_PER_RACK; k++) {
        const si = baseSim + k;
        const pi = basePool + k;

        if (!alive[si]) {
          if (k < activeCount && rand() < Math.min(1, h * (3.5 + lvl * 5))) {
            spawn(si, rx, ry, rz, f, lvl, flash);
          } else {
            pool.hide(pi);
            continue;
          }
        }

        age[si] += h;
        if (age[si] >= life[si]) {
          if (k < activeCount) {
            spawn(si, rx, ry, rz, f, lvl, flash);
          } else {
            alive[si] = 0;
            pool.hide(pi);
            continue;
          }
        }

        const u = age[si] / life[si];
        const isEmber = kind[si] === 2;
        const s = pSeed[si];
        const curlX = Math.sin(py[si] * 3.8 + t * 4.4 + s) * (isEmber ? 0.55 : 0.36);
        const curlZ = Math.cos(py[si] * 3.2 - t * 3.9 + s * 1.4) * (isEmber ? 0.55 : 0.32);
        // Gentle inward taper above the roof so tongues stay cohesive, never confetti
        const aboveRoof = Math.max(0, py[si] - (ry + RACK.h));
        const taper = isEmber ? 0 : Math.min(1.4, aboveRoof * 0.95);

        vx[si] += (curlX - (px[si] - rx) * taper) * h;
        vz[si] += (curlZ - (pz[si] - rz) * taper * 0.7) * h;
        vy[si] += (isEmber ? 0.15 : 0.45 + lvl * 0.55) * h;

        const damp = Math.exp(-h * (isEmber ? 1.4 : 2.2));
        vx[si] *= damp;
        vz[si] *= damp;

        px[si] += vx[si] * h;
        py[si] += vy[si] * h;
        pz[si] += vz[si] * h;

        // Height cap scaled by flame: ~0.3m ignition -> ~0.8m flaming -> ~1.5m flashover
        const maxY = ry + RACK.h + 0.25 + lvl * 1.05 + flash * 0.6;
        if (py[si] > maxY && !isEmber) {
          py[si] = maxY;
          vy[si] *= 0.5;
        }

        const fadeIn = Math.min(1, u / 0.14);
        const fadeOut = Math.pow(1 - u, isEmber ? 1.2 : 1.65);
        const levelFade = Math.min(1, lvl * 3.5);
        const alpha = fadeIn * fadeOut * levelFade * (isEmber ? 0.95 : Math.min(0.92, 0.62 + lvl * 0.3));
        const size = 1.35 * baseSize[si] * (0.5 + 0.5 * fadeIn) * (1 - 0.55 * u);

        sampleColor(u, lvl, isEmber, rgb);
        pool.set(pi, px[si], py[si], pz[si], size, alpha, rgb[0], rgb[1], rgb[2], isEmber ? 0.2 : 0.5);
      }

      // Soft additive roof glow sprite + flickering PointLight
      const glowIdx = basePool + FLAMES_PER_RACK;
      const light = lights[r];
      if (lvl > 0.008) {
        const rs = rackSeed[r];
        const flicker = Math.max(
          0.55,
          0.86 + 0.10 * Math.sin(t * 13.7 + rs) + 0.06 * Math.sin(t * 23.1 + rs * 1.7)
            + 0.04 * Math.sin(t * 37.3 + rs * 0.6) + (rand() - 0.5) * 0.08
        );
        const glowY = ry + RACK.h + 0.14 + lvl * 0.28 + flash * 0.12;
        const glowSize = 0.5 + lvl * 1.15 + flash * 0.35;
        const glowAlpha = Math.min(0.32, lvl * 0.28 * flicker);
        pool.set(glowIdx, rx, glowY, rz + f * 0.12, glowSize, glowAlpha, C_EMBER.r, C_EMBER.g, C_EMBER.b, 1.0);

        light.position.set(rx, ry + RACK.h + 0.32 + lvl * 0.45, rz + f * 0.25);
        light.intensity = lvl * 6.0 * flicker;
      } else {
        pool.hide(glowIdx);
        light.intensity = 0;
      }
    }

    pool.commit(typeof window !== "undefined" ? window.innerHeight : 900);
  }

  function setVisible(v) {
    visible = Boolean(v);
    pool.points.visible = visible;
    for (let r = 0; r < count; r++) {
      if (!visible) lights[r].intensity = 0;
    }
  }

  function dispose() {
    scene.remove(pool.points);
    pool.dispose();
    for (let r = 0; r < count; r++) {
      scene.remove(lights[r]);
      lights[r].dispose?.();
    }
  }

  return { update, setVisible, dispose };
}
