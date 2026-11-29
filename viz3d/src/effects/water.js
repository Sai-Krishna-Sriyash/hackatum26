import * as THREE from "three";
import { ParticlePool, rng } from "./particles.js";
import { COLOR, RACK, rackPos } from "../contract.js";

const STREAKS_PER_RACK = 200;
const SPLASH_PER_RACK = 28;
const PER_RACK = STREAKS_PER_RACK + SPLASH_PER_RACK;
const HEAD_Y = 3.0; // ceiling sprinkler head above the rack's front edge: the spray covers the roof and runs down the door face

const num = (v) => (v == null || Number.isNaN(v) ? 0 : v);
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

function makeRadialAlphaTexture() {
  const size = 64;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = (x + 0.5) / size * 2 - 1;
      const v = (y + 0.5) / size * 2 - 1;
      const d = Math.hypot(u, v);
      const t = clamp01((1.0 - d) / 0.65);
      const a = Math.round(t * t * (3 - 2 * t) * 255);
      const idx = (y * size + x) * 4;
      data[idx] = a;
      data[idx + 1] = a;
      data[idx + 2] = a;
      data[idx + 3] = 255;
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat);
  tex.needsUpdate = true;
  return tex;
}

/**
 * Overhead sprinkler water cone, roof/floor splashes, and slowly accumulating wet floor sheen.
 * @param {THREE.Scene} scene
 * @param {Array<{id: number, group: THREE.Group}>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(v: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks.length;
  const total = count * PER_RACK;
  const rand = rng(0x5a7e202);
  const root = new THREE.Group();
  root.name = "effect-water";
  scene.add(root);

  const rx = new Float32Array(count);
  const rz = new Float32Array(count);
  const flowSmooth = new Float32Array(count);
  const wetness = new Float32Array(count);

  const stemGeo = new THREE.CylinderGeometry(0.016, 0.016, 0.09, 10);
  const discGeo = new THREE.CylinderGeometry(0.044, 0.044, 0.008, 12);
  const headMat = new THREE.MeshStandardMaterial({ color: 0x5c6674, metalness: 0.78, roughness: 0.28 });

  const sheenGeo = new THREE.CircleGeometry(1.08, 32);
  sheenGeo.rotateX(-Math.PI / 2);
  const sheenAlpha = makeRadialAlphaTexture();
  const sheenMeshes = new Array(count);
  const sheenMats = new Array(count);

  for (let i = 0; i < count; i++) {
    const rp = rackPos(i + 1);
    const pos = racks[i]?.group?.position;
    rx[i] = pos ? pos.x : rp.x;
    rz[i] = pos ? pos.z : rp.z;

    const stem = new THREE.Mesh(stemGeo, headMat);
    stem.position.set(rx[i], HEAD_Y + 0.04, rz[i] + RACK.d * 0.5);
    root.add(stem);

    const disc = new THREE.Mesh(discGeo, headMat);
    disc.position.set(rx[i], HEAD_Y - 0.006, rz[i] + RACK.d * 0.5);
    root.add(disc);

    const sMat = new THREE.MeshStandardMaterial({
      color: 0x1a2c44,
      roughness: 0.1,
      metalness: 0.6,
      transparent: true,
      opacity: 0,
      alphaMap: sheenAlpha,
      depthWrite: false,
    });
    const sheen = new THREE.Mesh(sheenGeo, sMat);
    sheen.position.set(rx[i], 0.002, rz[i]);
    sheen.renderOrder = 1;
    sheen.visible = false;
    root.add(sheen);
    sheenMeshes[i] = sheen;
    sheenMats[i] = sMat;
  }

  const pool = new ParticlePool(total, { additive: false });
  root.add(pool.points);

  const px = new Float32Array(total);
  const py = new Float32Array(total);
  const pz = new Float32Array(total);
  const vx = new Float32Array(total);
  const vy = new Float32Array(total);
  const vz = new Float32Array(total);
  const age = new Float32Array(total);
  const life = new Float32Array(total);
  const pSize = new Float32Array(total);

  const wCol = new THREE.Color(COLOR.water);
  const wr = wCol.r, wg = wCol.g, wb = wCol.b;
  const sr = Math.min(1, wr * 1.15), sg = Math.min(1, wg * 1.12), sb = Math.min(1, wb * 1.08);
  const halfW = RACK.w * 0.5;
  const halfD = RACK.d * 0.5;

  function respawnStreak(idx, r, stagger) {
    const ang = rand() * Math.PI * 2;
    const cone = Math.sqrt(rand()) * 0.62;
    const speedY = 4.6 + rand() * 2.2;
    px[idx] = rx[r] + (rand() - 0.5) * 0.04;
    py[idx] = HEAD_Y - 0.02;
    pz[idx] = rz[r] + halfD + (rand() - 0.5) * 0.04;
    vx[idx] = Math.cos(ang) * cone * 1.9;
    vy[idx] = -speedY;
    vz[idx] = Math.sin(ang) * cone * 1.9;
    life[idx] = 0.55 + rand() * 0.25;
    age[idx] = stagger ? rand() * life[idx] : 0;
    pSize[idx] = 0.032 + rand() * 0.022;
    if (stagger) {
      px[idx] += vx[idx] * age[idx];
      py[idx] += vy[idx] * age[idx];
      pz[idx] += vz[idx] * age[idx];
    }
  }

  function respawnSplash(idx, r, onRoof, stagger) {
    const ang = rand() * Math.PI * 2;
    if (onRoof) {
      px[idx] = rx[r] + (rand() * 2 - 1) * halfW * 0.92;
      py[idx] = RACK.h + 0.015;
      pz[idx] = rz[r] + (rand() * 2 - 1) * halfD * 0.92;
    } else {
      const rad = 0.48 + rand() * 0.52;
      px[idx] = rx[r] + Math.cos(ang) * rad;
      py[idx] = 0.015;
      pz[idx] = rz[r] + halfD + 0.25 + Math.abs(Math.sin(ang)) * rad * 0.7;
    }
    const radial = 0.3 + rand() * 0.5;
    vx[idx] = Math.cos(ang) * radial;
    vy[idx] = 0.45 + rand() * 0.65;
    vz[idx] = Math.sin(ang) * radial;
    life[idx] = 0.18 + rand() * 0.16;
    age[idx] = stagger ? rand() * life[idx] : 0;
    pSize[idx] = 0.028 + rand() * 0.022;
  }

  for (let r = 0; r < count; r++) {
    const base = r * PER_RACK;
    for (let k = 0; k < STREAKS_PER_RACK; k++) respawnStreak(base + k, r, true);
    for (let k = 0; k < SPLASH_PER_RACK; k++) respawnSplash(base + STREAKS_PER_RACK + k, r, k < SPLASH_PER_RACK / 2, true);
    for (let k = 0; k < PER_RACK; k++) pool.hide(base + k);
  }

  function update(states, dt) {
    const step = Math.min(Math.max(dt || 0, 0), 0.05);
    const kFlow = 1 - Math.exp(-step / 0.65);
    const kWet = 1 - Math.exp(-step / 4.5);
    const kDry = 1 - Math.exp(-step / 14.0);

    for (let r = 0; r < count; r++) {
      const target = clamp01(num(states?.[r]?.act?.sprinkler));
      flowSmooth[r] += (target - flowSmooth[r]) * kFlow;
      const flow = flowSmooth[r];

      const realWet = states?.[r]?.wetness;   // REAL physical_state.wetness when the run carries it
      if (realWet != null) {
        wetness[r] += (clamp01(realWet) - wetness[r]) * kWet;
      } else if (flow > 0.05) {   // not recorded: approximate (builds while spraying, dries slowly)
        wetness[r] += (flow - wetness[r]) * kWet;
      } else {
        wetness[r] += (0 - wetness[r]) * kDry;
      }

      const w = wetness[r];
      const sheen = sheenMeshes[r];
      if (w > 0.004) {
        sheen.visible = true;
        sheenMats[r].opacity = 0.42 * w;
      } else {
        sheen.visible = false;
      }

      const base = r * PER_RACK;
      if (flow < 0.005) {
        for (let k = 0; k < PER_RACK; k++) pool.hide(base + k);
        continue;
      }

      const dropAlpha = 0.5 * flow;
      for (let k = 0; k < STREAKS_PER_RACK; k++) {
        const idx = base + k;
        age[idx] += step;
        px[idx] += vx[idx] * step;
        py[idx] += vy[idx] * step;
        pz[idx] += vz[idx] * step;
        vy[idx] -= 5.2 * step;

        const onRoofX = Math.abs(px[idx] - rx[r]) < halfW;
        const onRoofZ = Math.abs(pz[idx] - rz[r]) < halfD;
        const hitRoof = py[idx] <= RACK.h && onRoofX && onRoofZ;
        if (age[idx] >= life[idx] || py[idx] <= 0.02 || hitRoof) {
          respawnStreak(idx, r, false);
        }

        const fadeTop = clamp01((HEAD_Y - py[idx]) / 0.12);
        pool.set(idx, px[idx], py[idx], pz[idx], pSize[idx] * 0.95, Math.min(0.6, dropAlpha * fadeTop * 1.15), wr, wg, wb, 0.6);
      }

      for (let k = 0; k < SPLASH_PER_RACK; k++) {
        const idx = base + STREAKS_PER_RACK + k;
        const onRoof = k < SPLASH_PER_RACK / 2;
        age[idx] += step;
        if (age[idx] >= life[idx]) {
          respawnSplash(idx, r, onRoof, false);
        }
        px[idx] += vx[idx] * step;
        py[idx] += vy[idx] * step;
        pz[idx] += vz[idx] * step;
        vy[idx] -= 6.5 * step;

        const floorY = onRoof ? RACK.h + 0.01 : 0.01;
        if (py[idx] < floorY) py[idx] = floorY;

        const env = 1 - age[idx] / life[idx];
        pool.set(idx, px[idx], py[idx], pz[idx], pSize[idx] * (0.7 + 0.5 * env), 0.44 * flow * env, sr, sg, sb, 0.35);
      }
    }

    pool.commit(typeof window !== "undefined" ? window.innerHeight : 900);
  }

  function setVisible(v) {
    root.visible = Boolean(v);
  }

  function dispose() {
    scene.remove(root);
    pool.dispose();
    stemGeo.dispose();
    discGeo.dispose();
    headMat.dispose();
    sheenGeo.dispose();
    sheenAlpha.dispose();
    for (let i = 0; i < count; i++) sheenMats[i].dispose();
  }

  return { update, setVisible, dispose };
}
