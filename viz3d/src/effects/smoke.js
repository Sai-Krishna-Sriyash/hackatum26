import * as THREE from "three";
import { ParticlePool, rng } from "./particles.js";
import { COLOR, RACK, ROW_HALF, ROW_Z, rackPos } from "../contract.js";

const PUFFS_PER_RACK = 70;
const TAU = 1.5;
const CEIL_Y = 2.9;

const C_SMOKE = new THREE.Color(COLOR.smoke);
const C_WARM = new THREE.Color(COLOR.ember);

function clamp01(v) {
  return typeof v === "number" && Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0;
}

/**
 * Create the rising smoke plume and ceiling layer effect with HVAC drift and exhaust suction.
 * @param {THREE.Scene} scene
 * @param {Array<{ id: number, group: THREE.Group }>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(visible: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks?.length || RACK.count;
  const total = count * PUFFS_PER_RACK;
  const pool = new ParticlePool(total, { additive: false });
  scene.add(pool.points);

  const rand = rng(0x5a0ce02);
  const level = new Float32Array(count);
  const flameLvl = new Float32Array(count);
  const hvacLvl = new Float32Array(count);
  const exhaustLvl = new Float32Array(count);

  // Per-puff simulation arrays (fixed allocation, zero per-frame allocations)
  const px = new Float32Array(total);
  const py = new Float32Array(total);
  const pz = new Float32Array(total);
  const vx = new Float32Array(total);
  const vy = new Float32Array(total);
  const vz = new Float32Array(total);
  const age = new Float32Array(total);
  const life = new Float32Array(total);
  const startSize = new Float32Array(total);
  const endSize = new Float32Array(total);
  const driftDir = new Float32Array(total); // -1 or +1 for sideways HVAC/ceiling spread
  const pSeed = new Float32Array(total);
  const alive = new Uint8Array(total);

  const minHallX = -(ROW_HALF + 2.2);
  const maxHallX = ROW_HALF + 2.2;
  const minHallZ = ROW_Z - 1.8;
  const maxHallZ = ROW_Z + 3.5;

  const fbX = new Float32Array(count);
  const fbZ = new Float32Array(count);
  const fbFace = new Int8Array(count);
  for (let r = 0; r < count; r++) {
    const rp = rackPos(r + 1);
    fbX[r] = rp.x;
    fbZ[r] = rp.z;
    fbFace[r] = rp.face;
  }

  function spawn(idx, rx, ry, rz, f, exhaust) {
    const hw = RACK.w * 0.42;
    const hd = RACK.d * 0.42;
    px[idx] = rx + (rand() * 2 - 1) * hw;
    py[idx] = ry + RACK.h - 0.06 + rand() * 0.16;
    pz[idx] = rz + (rand() * 2 - 1) * hd;

    const dir = rand() < 0.5 ? -1 : 1;
    driftDir[idx] = dir;
    vx[idx] = dir * (0.04 + rand() * 0.10);
    vy[idx] = 0.38 + rand() * 0.34 + exhaust * 0.45;
    vz[idx] = f * (rand() - 0.45) * 0.14;

    age[idx] = 0;
    life[idx] = 3.2 + rand() * 2.6;
    startSize[idx] = 0.40 + rand() * 0.18;
    endSize[idx] = 0.90 + rand() * 0.32;
    pSeed[idx] = rand() * 62.8;
    alive[idx] = 1;
  }

  function update(states, dt, time) {
    const h = Math.min(0.05, Math.max(0, dt || 0));
    const ease = 1 - Math.exp(-h / TAU);
    const t = time || 0;

    for (let r = 0; r < count; r++) {
      const st = states?.[r];
      const targetSmoke = clamp01(st?.smoke);
      const targetFlame = clamp01(st?.flame);
      const targetHvac = (st?.powered ?? 1) >= 0.5 ? clamp01(st?.act?.hvac) : 0;
      const targetExhaust = clamp01(st?.act?.exhaust_fan);

      level[r] += (targetSmoke - level[r]) * ease;
      flameLvl[r] += (targetFlame - flameLvl[r]) * ease;
      hvacLvl[r] += (targetHvac - hvacLvl[r]) * ease;
      exhaustLvl[r] += (targetExhaust - exhaustLvl[r]) * ease;

      if (targetSmoke === 0 && level[r] < 0.002) level[r] = 0;

      const lvl = level[r];
      const flm = flameLvl[r];
      const hvacOn = hvacLvl[r] > 0.5 ? Math.min(1, (hvacLvl[r] - 0.5) * 2) : 0;
      const exhOn = exhaustLvl[r] > 0.5 ? Math.min(1, (exhaustLvl[r] - 0.5) * 2) : 0;

      const rack = racks?.[r];
      const pos = rack?.group?.position;
      const rx = pos ? pos.x : fbX[r];
      const ry = pos ? pos.y : 0;
      const rz = pos ? pos.z : fbZ[r];
      const f = rack ? (rack.face ?? 1) : fbFace[r];

      const hasPrev = r > 0;
      const hasNext = r < count - 1;
      const prevPos = hasPrev ? racks?.[r - 1]?.group?.position : null;
      const nextPos = hasNext ? racks?.[r + 1]?.group?.position : null;
      const prevX = hasPrev ? (prevPos ? prevPos.x : fbX[r - 1]) : rx;
      const prevZ = hasPrev ? (prevPos ? prevPos.z : fbZ[r - 1]) : rz;
      const nextX = hasNext ? (nextPos ? nextPos.x : fbX[r + 1]) : rx;
      const nextZ = hasNext ? (nextPos ? nextPos.z : fbZ[r + 1]) : rz;

      const vis = Math.sqrt(lvl); // perceptual: 10 smoke (0.2) already reads as a visible plume on the light floor
      const activeCount = lvl > 0.003 ? Math.round(PUFFS_PER_RACK * Math.min(1, vis * 1.1)) : 0;
      const base = r * PUFFS_PER_RACK;
      const warmStrength = flm > 0.2 ? Math.min(0.32, (flm - 0.2) * 0.42) : 0;

      for (let k = 0; k < PUFFS_PER_RACK; k++) {
        const idx = base + k;

        if (lvl <= 0.003) {
          alive[idx] = 0;
          pool.hide(idx);
          continue;
        }

        if (!alive[idx]) {
          if (k < activeCount && rand() < Math.min(1, h * (1.6 + lvl * 2.4))) {
            spawn(idx, rx, ry, rz, f, exhOn);
          } else {
            pool.hide(idx);
            continue;
          }
        }

        // Exhaust pulls smoke out faster and shortens puff lifetime
        age[idx] += h * (1 + exhOn * 1.45);
        if (age[idx] >= life[idx]) {
          if (k < activeCount) {
            spawn(idx, rx, ry, rz, f, exhOn);
          } else {
            alive[idx] = 0;
            pool.hide(idx);
            continue;
          }
        }

        const u = age[idx] / life[idx];
        const s = pSeed[idx];
        const ceilY = ry + CEIL_Y;
        const nearCeil = Math.max(0, Math.min(1, (py[idx] - (ceilY - 0.45)) / 0.45));

        if (exhOn > 0) {
          // Pull puffs upward into the ceiling exhaust and draw them gently inward
          vy[idx] += (1.15 * exhOn) * h;
          vx[idx] += (rx - px[idx]) * 0.55 * exhOn * h;
          vz[idx] += (rz - pz[idx]) * 0.45 * exhOn * h;
        } else {
          // Slow vertical rise near ceiling y ~ 2.9 and fan sideways into a horizontal layer
          if (nearCeil > 0) {
            vy[idx] *= Math.exp(-h * (2.6 + nearCeil * 4.0));
            if (py[idx] > ceilY + 0.14) vy[idx] -= (py[idx] - (ceilY + 0.14)) * 1.8 * h;
            vx[idx] += driftDir[idx] * (0.14 + nearCeil * 0.18) * h;
            vz[idx] += Math.cos(s + t * 0.6) * 0.14 * nearCeil * h;
          } else {
            vy[idx] += 0.06 * h;
          }
        }

        // HVAC spreads smoke visibly toward neighbouring racks (N-1 and N+1 by id)
        if (hvacOn > 0) {
          let tx, tz;
          if (driftDir[idx] < 0) {
            if (hasPrev) { tx = prevX; tz = prevZ; }
            else if (hasNext) { tx = nextX; tz = nextZ; }
            else { tx = rx - RACK.spacing; tz = rz; }
          } else {
            if (hasNext) { tx = nextX; tz = nextZ; }
            else if (hasPrev) { tx = prevX; tz = prevZ; }
            else { tx = rx + RACK.spacing; tz = rz; }
          }
          const dx = tx - px[idx];
          const dz = tz - pz[idx];
          const dist = Math.hypot(dx, dz);
          if (dist > 0.05) {
            const nx = dx / dist;
            const nz = dz / dist;
            const nbDist = Math.hypot(tx - rx, tz - rz);
            const speed = 0.48 * Math.min(2.2, Math.max(1, nbDist / RACK.spacing)) * hvacOn * Math.min(1, dist / 0.45);
            const kHvac = Math.min(1, h * 2.4);
            vx[idx] += (nx * speed - vx[idx]) * kHvac;
            vz[idx] += (nz * speed - vz[idx]) * kHvac;
            const wobble = Math.sin(t * 0.9 + s) * 0.16 * hvacOn * h;
            vx[idx] += -nz * wobble;
            vz[idx] += nx * wobble;
          }
        }

        // Gentle coherent curl
        vx[idx] += Math.sin(py[idx] * 1.8 + t * 0.8 + s) * 0.06 * h;
        vz[idx] += Math.cos(px[idx] * 1.5 - t * 0.7 + s) * 0.06 * h;

        const drag = Math.exp(-h * (hvacOn > 0 ? 0.55 : 0.95));
        vx[idx] *= drag;
        vz[idx] *= drag;

        px[idx] += vx[idx] * h;
        py[idx] += vy[idx] * h;
        pz[idx] += vz[idx] * h;

        if (px[idx] < minHallX) { px[idx] = minHallX; vx[idx] = Math.abs(vx[idx]) * 0.4; }
        if (px[idx] > maxHallX) { px[idx] = maxHallX; vx[idx] = -Math.abs(vx[idx]) * 0.4; }
        if (pz[idx] < minHallZ) { pz[idx] = minHallZ; vz[idx] = Math.abs(vz[idx]) * 0.4; }
        if (pz[idx] > maxHallZ) { pz[idx] = maxHallZ; vz[idx] = -Math.abs(vz[idx]) * 0.4; }

        const fadeIn = Math.min(1, u / 0.18);
        const fadeOut = Math.pow(1 - u, 1.35 + exhOn * 0.85);
        const maxAlpha = 0.68 * Math.sqrt(lvl) * (1 - exhOn * 0.25);
        const alpha = fadeIn * fadeOut * maxAlpha;
        const size = startSize[idx] + (endSize[idx] - startSize[idx]) * Math.pow(u, 0.72);

        // Subtle warm under-lighting closer to the burning rack roof
        const heightCool = Math.max(0, 1 - Math.max(0, py[idx] - (ry + RACK.h)) / 1.15);
        const w = warmStrength * (0.35 + 0.65 * heightCool);
        const cr = C_SMOKE.r + (C_WARM.r - C_SMOKE.r) * w;
        const cg = C_SMOKE.g + (C_WARM.g - C_SMOKE.g) * w;
        const cb = C_SMOKE.b + (C_WARM.b - C_SMOKE.b) * w;

        pool.set(idx, px[idx], py[idx], pz[idx], size, alpha, cr, cg, cb, 1.0);
      }
    }

    pool.commit(typeof window !== "undefined" ? window.innerHeight : 900);
  }

  function setVisible(v) {
    pool.points.visible = Boolean(v);
  }

  function dispose() {
    scene.remove(pool.points);
    pool.dispose();
  }

  return { update, setVisible, dispose };
}
