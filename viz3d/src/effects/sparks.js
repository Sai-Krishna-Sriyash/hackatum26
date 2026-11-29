import * as THREE from "three";
import { ParticlePool, rng } from "./particles.js";
import { COLOR, RACK, rackPos } from "../contract.js";

const SPARKS_PER_RACK = 60;
const TAU = 1.5;
const GRAVITY = -9.2;

const C_BLUE = new THREE.Color(0x60a5fa); // electric blue arcs (reads on the light floor)
const C_YELLOW = new THREE.Color(0xf59e0b);
const C_EMBER = new THREE.Color(COLOR.ember);

/**
 * Create the electrical short-circuit spark bursts and arc-flash lights (sprinkler + live power).
 * @param {THREE.Scene} scene
 * @param {Array<{ id: number, group: THREE.Group }>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(visible: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks?.length || RACK.count;
  const total = count * SPARKS_PER_RACK;
  const pool = new ParticlePool(total, { additive: false });
  scene.add(pool.points);

  const rand = rng(0x5ba8c03);
  const level = new Float32Array(count);
  const cooldown = new Float32Array(count);
  const flashIntensity = new Float32Array(count);
  const cursor = new Uint16Array(count);
  const lights = new Array(count);
  const fbX = new Float32Array(count);
  const fbZ = new Float32Array(count);
  const fbFace = new Int8Array(count);

  for (let r = 0; r < count; r++) {
    cooldown[r] = 0.05 + rand() * 0.25;
    const rp = rackPos(r + 1);
    fbX[r] = rp.x;
    fbZ[r] = rp.z;
    fbFace[r] = rp.face;
    const rack = racks?.[r];
    const p = rack?.group?.position;
    const f = rack ? (rack.face ?? 1) : rp.face;
    const light = new THREE.PointLight(0xd6ecff, 0, 4.5, 2);
    light.castShadow = false;
    light.visible = false;
    light.position.set(p ? p.x : rp.x, (p ? p.y : 0) + RACK.h * 0.6, (p ? p.z : rp.z) + f * (RACK.d * 0.5 + 0.15));
    scene.add(light);
    lights[r] = light;
  }

  // Per-spark simulation arrays (fixed allocation, zero per-frame allocations)
  const px = new Float32Array(total);
  const py = new Float32Array(total);
  const pz = new Float32Array(total);
  const vx = new Float32Array(total);
  const vy = new Float32Array(total);
  const vz = new Float32Array(total);
  const age = new Float32Array(total);
  const life = new Float32Array(total);
  const baseSize = new Float32Array(total);
  const tint = new Float32Array(total); // 0 = white-blue, 1 = yellow-ember
  const isFlash = new Uint8Array(total);
  const alive = new Uint8Array(total);

  let visible = true;

  function triggerBurst(r, rx, ry, rz, f, intensityScale) {
    const ox = rx + (rand() * 2 - 1) * (RACK.w * 0.36);
    const oy = ry + 0.28 + rand() * (RACK.h - 0.45);
    const oz = rz + f * (RACK.d * 0.5 + 0.025);

    const base = r * SPARKS_PER_RACK;
    const burstCount = 10 + Math.floor(rand() * 9); // 10..18 sparks per burst

    // One tiny hot arc-core flash sprite at the short-circuit origin
    let slot = cursor[r];
    let idx = base + slot;
    cursor[r] = (slot + 1) % SPARKS_PER_RACK;
    px[idx] = ox; py[idx] = oy; pz[idx] = oz + f * 0.01;
    vx[idx] = 0; vy[idx] = 0; vz[idx] = 0;
    age[idx] = 0;
    life[idx] = 0.07 + rand() * 0.04;
    baseSize[idx] = 0.22 + rand() * 0.14;
    tint[idx] = 0;
    isFlash[idx] = 1;
    alive[idx] = 1;

    for (let b = 0; b < burstCount; b++) {
      slot = cursor[r];
      idx = base + slot;
      cursor[r] = (slot + 1) % SPARKS_PER_RACK;

      px[idx] = ox + (rand() - 0.5) * 0.04;
      py[idx] = oy + (rand() - 0.5) * 0.04;
      pz[idx] = oz;

      const spread = 0.9 + rand() * 1.4;
      vx[idx] = (rand() * 2 - 1) * spread;
      vy[idx] = 0.5 + rand() * 2.4;
      vz[idx] = f * (0.65 + rand() * 1.85);

      age[idx] = 0;
      life[idx] = 0.3 + rand() * 0.4; // 0.3-0.7 s
      baseSize[idx] = 0.045 + rand() * 0.045;
      tint[idx] = rand();
      isFlash[idx] = 0;
      alive[idx] = 1;
    }

    const light = lights[r];
    light.position.set(ox, oy, oz + f * 0.14);
    flashIntensity[r] = (4.8 + rand() * 3.2) * intensityScale;
  }

  function update(states, dt) {
    const h = Math.min(0.05, Math.max(0, dt || 0));
    const ease = 1 - Math.exp(-h / TAU);

    for (let r = 0; r < count; r++) {
      const active = Boolean(states?.[r]?.sparks);
      const target = active ? 1 : 0;
      level[r] += (target - level[r]) * ease;
      if (!active && level[r] < 0.002) level[r] = 0;

      const rack = racks?.[r];
      const pos = rack?.group?.position;
      const rx = pos ? pos.x : fbX[r];
      const ry = pos ? pos.y : 0;
      const rz = pos ? pos.z : fbZ[r];
      const f = rack ? (rack.face ?? 1) : fbFace[r];

      if (active) {
        cooldown[r] -= h;
        if (cooldown[r] <= 0) {
          triggerBurst(r, rx, ry, rz, f, 0.45 + 0.55 * level[r]);
          cooldown[r] = 0.2 + rand() * 0.4; // burst every 0.2-0.6 s
        }
      } else {
        // Keep ready for a crisp first burst next time sparks turn true
        if (cooldown[r] > 0.12) cooldown[r] = 0.06 + rand() * 0.06;
      }

      // Fast exponential decay for the blue-white arc flash PointLight
      const light = lights[r];
      if (flashIntensity[r] > 0.02) {
        flashIntensity[r] *= Math.exp(-h * 26);
        light.intensity = flashIntensity[r];
        light.visible = false; // no per-rack flash lights: particles + bloom carry the flash (light budget)
      } else {
        flashIntensity[r] = 0;
        light.intensity = 0;
        light.visible = false;
      }

      const base = r * SPARKS_PER_RACK;
      const floorY = ry + 0.015;
      const airDrag = Math.exp(-h * 1.6);

      for (let k = 0; k < SPARKS_PER_RACK; k++) {
        const idx = base + k;
        if (!alive[idx]) {
          pool.hide(idx);
          continue;
        }

        age[idx] += h;
        if (age[idx] >= life[idx]) {
          alive[idx] = 0;
          pool.hide(idx);
          continue;
        }

        const u = age[idx] / life[idx];

        if (isFlash[idx]) {
          const alpha = (1 - u) * (1 - u) * 0.9;
          const size = baseSize[idx] * (0.7 + 0.6 * u);
          pool.set(idx, px[idx], py[idx], pz[idx], size, alpha, C_BLUE.r, C_BLUE.g, C_BLUE.b, 0.9);
          continue;
        }

        vy[idx] += GRAVITY * h;
        vx[idx] *= airDrag;
        vz[idx] *= airDrag;
        px[idx] += vx[idx] * h;
        py[idx] += vy[idx] * h;
        pz[idx] += vz[idx] * h;

        if (py[idx] < floorY) {
          py[idx] = floorY;
          vy[idx] = Math.abs(vy[idx]) * 0.34;
          vx[idx] *= 0.65;
          vz[idx] *= 0.65;
        }

        // White-blue hot launch cooling toward bright yellow / ember
        const cool = Math.min(1, u * 1.15 + tint[idx] * 0.35);
        let cr, cg, cb;
        if (cool < 0.65) {
          const t = cool / 0.65;
          cr = C_BLUE.r + (C_YELLOW.r - C_BLUE.r) * t;
          cg = C_BLUE.g + (C_YELLOW.g - C_BLUE.g) * t;
          cb = C_BLUE.b + (C_YELLOW.b - C_BLUE.b) * t;
        } else {
          const t = (cool - 0.65) / 0.35;
          cr = C_YELLOW.r + (C_EMBER.r - C_YELLOW.r) * t;
          cg = C_YELLOW.g + (C_EMBER.g - C_YELLOW.g) * t;
          cb = C_YELLOW.b + (C_EMBER.b - C_YELLOW.b) * t;
        }

        const alpha = Math.pow(1 - u, 1.35) * 0.95;
        const size = baseSize[idx] * (1 - 0.5 * u);
        pool.set(idx, px[idx], py[idx], pz[idx], size, alpha, cr, cg, cb, 0.15);
      }
    }

    pool.commit(typeof window !== "undefined" ? window.innerHeight : 900);
  }

  function setVisible(v) {
    visible = Boolean(v);
    pool.points.visible = visible;
    for (let r = 0; r < count; r++) {
      lights[r].visible = false;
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
