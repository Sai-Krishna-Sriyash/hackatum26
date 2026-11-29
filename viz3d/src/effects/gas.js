// Heavy gas-agent suppression (short burst + low-pooling lingering cloud) and low-lying O2 depletion haze.
//
// Real (driven by simulator / RackState):
//   - st.act.gas_pump: effective pump 0..1
//   - st.agentInventory: 0..100 tank remaining (never refilled; empties in ~5-6 s). When null, burst lasts
//     while gas_pump > 0.1 and is capped per rack at 6 s after the pump turns on.
//   - st.gasBottom, st.gasTop: normalised 0..1 gas_agent readings (1 = lethal 10.5) driving bottom and
//     upper cloud density; falls back to st.gasAgent when null.
//   - st.o2Haze: 0..1 from the lower oxygen reading, driving the low ground violet haze.
//   - st.act.exhaust_fan: 0..1 effective exhaust; speeds cloud fade and draws wisps up to the roof fan.
//
// Decoration:
//   - Two always-visible low grey nozzle meshes at each rack's front base corners (x = +-0.3, y = 0.15,
//     z = rack front + 0.05) indicating where the heavy-agent discharge emerges.
import * as THREE from "three";
import { ParticlePool, rng } from "./particles.js";
import { COLOR, RACK, rackPos } from "../contract.js";

const BURST_PER_RACK = 36;
const BOTTOM_PER_RACK = 48;
const UPPER_PER_RACK = 24;
const PER_RACK = BURST_PER_RACK + BOTTOM_PER_RACK + UPPER_PER_RACK;

const MAX_BURST_SEC = 6.0;
const NOZZLE_DX = 0.30;
const NOZZLE_Y = 0.15;
const NOZZLE_FRONT_OFFSET = 0.05;
const ROOF_FAN_Z_OFFSET = -0.28; // matches roof exhaust fan placement in rack.js

const CLOUD_HALF_X = 0.80; // ~1.6 m wide footprint around rack
const CLOUD_HALF_Z = 0.90; // ~1.8 m deep footprint around rack

const C_BURST = new THREE.Color(0x7dd3fc);   // saturated enough to read on the light floor
const C_CLOUD = new THREE.Color(0x6366f1);
const C_HAZE = new THREE.Color(COLOR.haze);

const HAZE_VERT = /* glsl */`
  varying vec3 vLocal;
  varying vec3 vNormalV;
  varying vec3 vViewDir;
  void main() {
    vLocal = position;
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vNormalV = normalize(normalMatrix * normal);
    vViewDir = normalize(-mv.xyz);
    gl_Position = projectionMatrix * mv;
  }`;

const HAZE_FRAG = /* glsl */`
  uniform vec3 uColor;
  uniform float uOpacity;
  uniform float uTime;
  varying vec3 vLocal;
  varying vec3 vNormalV;
  varying vec3 vViewDir;
  void main() {
    float r = length(vLocal.xz);
    float radial = 1.0 - smoothstep(0.35, 1.0, r);
    float facing = pow(clamp(dot(normalize(vNormalV), normalize(vViewDir)), 0.0, 1.0), 0.7);
    float drift = 0.88 + 0.12 * sin(vLocal.x * 5.0 + vLocal.z * 4.5 - uTime * 0.65);
    float a = uOpacity * radial * facing * drift;
    if (a < 0.001) discard;
    gl_FragColor = vec4(uColor, a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

function maybeNum(v) {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function clamp01(v) {
  return v < 0 ? 0 : v > 1 ? 1 : v;
}

/**
 * Create gas-agent discharge burst, heavy low-pooling gas cloud, and low ground O2 haze effect.
 * @param {THREE.Scene} scene
 * @param {Array<{ id: number, face?: number, group: THREE.Group }>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(v: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks?.length || RACK.count;
  const total = count * PER_RACK;
  const rand = rng(0x6a51002);

  const root = new THREE.Group();
  root.name = "effect-gas";
  scene.add(root);

  const fbX = new Float32Array(count);
  const fbZ = new Float32Array(count);
  const fbFace = new Int8Array(count);

  const gasBotSmooth = new Float32Array(count);
  const gasTopSmooth = new Float32Array(count);
  const hazeSmooth = new Float32Array(count);
  const exhaustSmooth = new Float32Array(count);
  const pumpOn = new Uint8Array(count);
  const burstTimer = new Float32Array(count);

  // Decoration: always-visible low front-corner discharge nozzles (CylinderGeometry r = 0.025 m)
  const nozzleGeo = new THREE.CylinderGeometry(0.025, 0.025, 0.08, 10);
  const nozzleMat = new THREE.MeshStandardMaterial({
    color: 0x64748b,
    metalness: 0.55,
    roughness: 0.42,
  });

  // Low ground-layer O2 haze volume (unit hemisphere scaled to y = 0..0.5 m)
  const hazeGeo = new THREE.SphereGeometry(1, 24, 12, 0, Math.PI * 2, 0, Math.PI * 0.5);
  const hazeMeshes = new Array(count);
  const hazeMats = new Array(count);

  for (let i = 0; i < count; i++) {
    const rp = rackPos(i + 1);
    const rack = racks?.[i];
    const pos = rack?.group?.position;
    const rx = pos ? pos.x : rp.x;
    const ry = pos ? pos.y : 0;
    const rz = pos ? pos.z : rp.z;
    const f = rack ? (rack.face ?? rp.face) : rp.face;

    fbX[i] = rp.x;
    fbZ[i] = rp.z;
    fbFace[i] = rp.face;

    const baseRotY = f < 0 ? Math.PI : 0;
    const nozzleZ = rz + f * (RACK.d * 0.5 + NOZZLE_FRONT_OFFSET);
    for (let s = -1; s <= 1; s += 2) {
      const nozzle = new THREE.Mesh(nozzleGeo, nozzleMat);
      nozzle.position.set(rx + s * NOZZLE_DX, ry + NOZZLE_Y, nozzleZ);
      nozzle.rotation.order = "YXZ";
      nozzle.rotation.set(Math.PI * 0.5 + 0.32, baseRotY + s * 0.36, 0);
      root.add(nozzle);
    }

    const hMat = new THREE.ShaderMaterial({
      vertexShader: HAZE_VERT,
      fragmentShader: HAZE_FRAG,
      transparent: true,
      depthWrite: false,
      side: THREE.FrontSide,
      blending: THREE.NormalBlending,
      uniforms: {
        uColor: { value: C_HAZE },
        uOpacity: { value: 0 },
        uTime: { value: 0 },
      },
    });
    const hMesh = new THREE.Mesh(hazeGeo, hMat);
    hMesh.position.set(rx, ry + 0.005, rz);
    hMesh.scale.set(0.85, 0.495, 0.95);
    hMesh.renderOrder = 1;
    hMesh.visible = false;
    root.add(hMesh);
    hazeMeshes[i] = hMesh;
    hazeMats[i] = hMat;
  }

  const pool = new ParticlePool(total, { additive: false });
  root.add(pool.points);

  // Per-particle state (fixed allocation, zero per-frame allocations)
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
  const peakAlpha = new Float32Array(total);
  const pSeed = new Float32Array(total);
  const alive = new Uint8Array(total);

  for (let i = 0; i < total; i++) pool.hide(i);

  const br = C_BURST.r, bg = C_BURST.g, bb = C_BURST.b;
  const cr = C_CLOUD.r, cg = C_CLOUD.g, cb = C_CLOUD.b;

  function spawnBurst(idx, rx, ry, rz, f, side, strength) {
    const nozzleX = rx + side * NOZZLE_DX;
    const nozzleY = ry + NOZZLE_Y;
    const nozzleZ = rz + f * (RACK.d * 0.5 + NOZZLE_FRONT_OFFSET);

    px[idx] = nozzleX + (rand() - 0.5) * 0.025;
    py[idx] = nozzleY + (rand() - 0.5) * 0.02;
    pz[idx] = nozzleZ + (rand() - 0.5) * 0.025;

    const sp = 0.78 + 0.42 * strength;
    const wide = rand() < 0.28;
    vx[idx] = (side * (wide ? 0.95 + rand() * 0.65 : 0.35 + rand() * 0.65) + (rand() - 0.5) * 0.24) * sp;
    vy[idx] = -(0.28 + rand() * 0.36) * sp;
    vz[idx] = f * (wide ? 0.15 + rand() * 0.55 : 0.90 + rand() * 0.85) * sp;

    age[idx] = 0;
    life[idx] = 0.55 + rand() * 0.50;
    startSize[idx] = 0.06 + rand() * 0.02; // 0.06..0.08 m
    endSize[idx] = 0.105 + rand() * 0.035; // 0.105..0.14 m
    peakAlpha[idx] = Math.min(0.55, 0.55 * strength);
    pSeed[idx] = rand() * 62.8;
    alive[idx] = 1;
  }

  function spawnCloudBottom(idx, rx, ry, rz) {
    const ang = rand() * Math.PI * 2;
    const rad = 0.20 + Math.sqrt(rand()) * 0.80;
    px[idx] = rx + Math.cos(ang) * rad * CLOUD_HALF_X;
    py[idx] = ry + 0.06 + (rand() * rand()) * 0.64; // densest 0..0.7 m
    pz[idx] = rz + Math.sin(ang) * rad * CLOUD_HALF_Z;

    vx[idx] = (rand() - 0.5) * 0.14;
    vy[idx] = -(0.03 + rand() * 0.06);
    vz[idx] = (rand() - 0.5) * 0.14;

    age[idx] = 0;
    life[idx] = 3.4 + rand() * 2.8;
    const s0 = 0.26 + rand() * 0.12;
    startSize[idx] = s0;
    endSize[idx] = Math.min(0.50, s0 + 0.06 + rand() * 0.08);
    pSeed[idx] = rand() * 62.8;
    alive[idx] = 1;
  }

  function spawnCloudUpper(idx, rx, ry, rz, maxUpperY) {
    const ang = rand() * Math.PI * 2;
    const rad = 0.22 + Math.sqrt(rand()) * 0.72;
    const span = Math.max(0.25, maxUpperY - (ry + 0.52));
    px[idx] = rx + Math.cos(ang) * rad * CLOUD_HALF_X;
    py[idx] = ry + 0.52 + Math.pow(rand(), 1.35) * span; // thins upward
    pz[idx] = rz + Math.sin(ang) * rad * CLOUD_HALF_Z;

    vx[idx] = (rand() - 0.5) * 0.12;
    vy[idx] = -(0.05 + rand() * 0.08);
    vz[idx] = (rand() - 0.5) * 0.12;

    age[idx] = 0;
    life[idx] = 3.0 + rand() * 2.4;
    const s0 = 0.25 + rand() * 0.10;
    startSize[idx] = s0;
    endSize[idx] = Math.min(0.48, s0 + 0.07 + rand() * 0.08);
    pSeed[idx] = rand() * 62.8;
    alive[idx] = 1;
  }

  function update(states, dt, time) {
    const step = Math.min(0.05, Math.max(0, dt || 0));
    const t = time || 0;
    const kGas = 1 - Math.exp(-step / 0.55);
    const kHaze = 1 - Math.exp(-step / 0.45);
    const kExh = 1 - Math.exp(-step / 0.45);

    for (let r = 0; r < count; r++) {
      const st = states?.[r];
      const rack = racks?.[r];
      const pos = rack?.group?.position;
      const rx = pos ? pos.x : fbX[r];
      const ry = pos ? pos.y : 0;
      const rz = pos ? pos.z : fbZ[r];
      const f = rack ? (rack.face ?? fbFace[r]) : fbFace[r];

      // 1. Read real inputs with safe fallbacks when fields are null/missing
      const rawPump = clamp01(maybeNum(st?.act?.gas_pump) ?? 0);
      const rawInv = maybeNum(st?.agentInventory);
      const rawBot = maybeNum(st?.gasBottom);
      const rawTop = maybeNum(st?.gasTop);
      const rawAgent = clamp01(maybeNum(st?.gasAgent) ?? 0);
      const targetBot = rawBot != null ? clamp01(rawBot) : rawAgent;
      const targetTop = rawTop != null ? clamp01(rawTop) : targetBot * 0.45;
      const targetHaze = clamp01(maybeNum(st?.o2Haze) ?? 0);
      const targetExhaust = clamp01(maybeNum(st?.act?.exhaust_fan) ?? 0);

      gasBotSmooth[r] += (targetBot - gasBotSmooth[r]) * kGas;
      gasTopSmooth[r] += (targetTop - gasTopSmooth[r]) * kGas;
      hazeSmooth[r] += (targetHaze - hazeSmooth[r]) * kHaze;
      exhaustSmooth[r] += (targetExhaust - exhaustSmooth[r]) * kExh;

      if (targetBot === 0 && gasBotSmooth[r] < 0.002) gasBotSmooth[r] = 0;
      if (targetTop === 0 && gasTopSmooth[r] < 0.002) gasTopSmooth[r] = 0;
      if (targetHaze === 0 && hazeSmooth[r] < 0.002) hazeSmooth[r] = 0;
      if (targetExhaust === 0 && exhaustSmooth[r] < 0.002) exhaustSmooth[r] = 0;

      // 2. O2 haze: faint violet low ground layer (y = 0..0.5 m), alpha <= 0.22 * o2Haze
      const hz = hazeSmooth[r];
      const hMesh = hazeMeshes[r];
      if (hz > 0.003) {
        hMesh.visible = true;
        hazeMats[r].uniforms.uOpacity.value = Math.min(0.22, 0.22 * hz);
        hazeMats[r].uniforms.uTime.value = t;
      } else {
        hMesh.visible = false;
      }

      // 3. Burst determination (tank empties in ~5-6 s; bounded <= 6 s when inventory is null)
      let burstStrength = 0;
      if (rawInv != null) {
        pumpOn[r] = rawPump > 0.1 ? 1 : 0;
        burstTimer[r] = 0;
        if (rawPump > 0.1 && rawInv > 0.01) {
          const invTaper = rawInv < 5 ? rawInv / 5 : 1;
          burstStrength = rawPump * invTaper;
        }
      } else if (rawPump > 0.1) {
        if (!pumpOn[r]) {
          pumpOn[r] = 1;
          burstTimer[r] = 0;
        }
        burstTimer[r] += step;
        if (burstTimer[r] <= MAX_BURST_SEC) {
          const rem = MAX_BURST_SEC - burstTimer[r];
          const endTaper = rem < 0.35 ? rem / 0.35 : 1;
          burstStrength = rawPump * endTaper;
        }
      } else {
        pumpOn[r] = 0;
        burstTimer[r] = 0;
      }

      const base = r * PER_RACK;
      const burstActive = burstStrength > 0.02;
      const burstCount = burstActive ? Math.max(2, Math.round(BURST_PER_RACK * Math.min(1, 0.35 + 0.65 * burstStrength))) : 0;

      // 4. BURST jets from two low front-corner nozzles
      const burstDrag = Math.exp(-step * 2.1);
      for (let k = 0; k < BURST_PER_RACK; k++) {
        const idx = base + k;
        if (!alive[idx]) {
          if (burstActive && k < burstCount && rand() < Math.min(1, step * 6.5)) {
            spawnBurst(idx, rx, ry, rz, f, (k & 1) ? 1 : -1, burstStrength);
          } else {
            pool.hide(idx);
            continue;
          }
        }

        age[idx] += step;
        if (age[idx] >= life[idx]) {
          if (burstActive && k < burstCount) {
            spawnBurst(idx, rx, ry, rz, f, (k & 1) ? 1 : -1, burstStrength);
          } else {
            alive[idx] = 0;
            pool.hide(idx);
            continue;
          }
        }

        vy[idx] -= 1.35 * step;
        if (py[idx] <= ry + 0.07) {
          const dx = px[idx] - rx;
          const dz = pz[idx] - rz;
          const dist = Math.hypot(dx, dz) + 0.001;
          if (dist < 1.15) {
            vx[idx] += (dx / dist) * 0.65 * step;
            vz[idx] += (dz / dist) * 0.45 * step;
          }
        }

        vx[idx] *= burstDrag;
        vz[idx] *= burstDrag;
        px[idx] += vx[idx] * step;
        py[idx] += vy[idx] * step;
        pz[idx] += vz[idx] * step;

        const floorY = ry + 0.035;
        if (py[idx] < floorY) {
          py[idx] = floorY;
          vy[idx] = Math.abs(vy[idx]) * 0.08;
        }

        const u = Math.min(1, age[idx] / life[idx]);
        const fadeIn = Math.min(1, u / 0.10);
        const fadeOut = Math.pow(1 - u, 1.35);
        const size = startSize[idx] + (endSize[idx] - startSize[idx]) * Math.pow(u, 0.7);
        const alpha = Math.min(0.55, peakAlpha[idx] * fadeIn * fadeOut);
        if (alpha < 0.003) {
          pool.hide(idx);
        } else {
          pool.set(idx, px[idx], py[idx], pz[idx], size, alpha, br, bg, bb, 0.55);
        }
      }

      // 5. CLOUD: heavy floor-pooling bottom layer (gasBottom) + thinner upper layer (gasTop)
      const botLvl = gasBotSmooth[r];
      const topLvl = gasTopSmooth[r];
      const exh = exhaustSmooth[r];
      const fanX = rx;
      const fanZ = rz + f * ROOF_FAN_Z_OFFSET;
      const roofMaxY = ry + RACK.h + 0.3;
      const cloudDrag = Math.exp(-step * 0.85);
      const vertDrag = Math.exp(-step * 1.2);
      const exhFade = 1 - exh * 0.28;

      // 5a. Bottom cloud layer (0..0.7 m)
      const botBase = base + BURST_PER_RACK;
      const botCount = botLvl > 0.004 ? Math.round(BOTTOM_PER_RACK * Math.min(1, Math.pow(botLvl, 0.72))) : 0;
      const botAlphaBase = 0.5 * Math.pow(botLvl, 0.65);

      for (let k = 0; k < BOTTOM_PER_RACK; k++) {
        const idx = botBase + k;
        if (botLvl <= 0.004) {
          alive[idx] = 0;
          pool.hide(idx);
          continue;
        }
        if (!alive[idx]) {
          if (k < botCount && rand() < Math.min(1, step * (2.2 + botLvl * 3.0))) {
            spawnCloudBottom(idx, rx, ry, rz);
          } else {
            pool.hide(idx);
            continue;
          }
        }

        const lifted = exh > 0.05 && (k % 10) * 0.1 < exh * 0.52;
        age[idx] += step * (1 + exh * (lifted ? 1.6 : 1.1));
        if (age[idx] >= life[idx]) {
          if (k < botCount) {
            spawnCloudBottom(idx, rx, ry, rz);
          } else {
            alive[idx] = 0;
            pool.hide(idx);
            continue;
          }
        }

        const s = pSeed[idx];
        if (lifted) {
          vx[idx] += (fanX - px[idx]) * 0.85 * exh * step;
          vz[idx] += (fanZ - pz[idx]) * 0.85 * exh * step;
          vy[idx] += (0.95 * exh - vy[idx] * 0.9) * step;
          vx[idx] += Math.sin(t * 1.1 + s + py[idx] * 2.0) * 0.08 * step;
          vz[idx] += Math.cos(t * 0.9 + s + py[idx] * 2.0) * 0.08 * step;
        } else {
          vy[idx] -= 0.045 * step;
          vy[idx] *= vertDrag;
          vx[idx] += Math.sin(t * 0.55 + s + pz[idx] * 1.6) * 0.055 * step;
          vz[idx] += Math.cos(t * 0.48 + s + px[idx] * 1.6) * 0.055 * step;
          const dx = px[idx] - rx;
          const dz = pz[idx] - rz;
          if (Math.abs(dx) > CLOUD_HALF_X * 0.85) vx[idx] -= Math.sign(dx) * 0.18 * step;
          if (Math.abs(dz) > CLOUD_HALF_Z * 0.85) vz[idx] -= Math.sign(dz) * 0.18 * step;
        }

        vx[idx] *= cloudDrag;
        vz[idx] *= cloudDrag;
        px[idx] += vx[idx] * step;
        py[idx] += vy[idx] * step;
        pz[idx] += vz[idx] * step;

        if (py[idx] < ry + 0.05) {
          py[idx] = ry + 0.05;
          if (vy[idx] < 0) vy[idx] *= -0.15;
        }
        let hFactor;
        if (lifted) {
          if (py[idx] >= roofMaxY) {
            py[idx] = roofMaxY;
            age[idx] = life[idx];
            pool.hide(idx);
            continue;
          }
          hFactor = clamp01((roofMaxY - py[idx]) / 0.65);
        } else {
          if (py[idx] > ry + 0.72) {
            py[idx] = ry + 0.72;
            vy[idx] = Math.min(vy[idx], -0.02);
          }
          hFactor = 1 - 0.30 * clamp01((py[idx] - (ry + 0.25)) / 0.45);
        }

        const u = Math.min(1, age[idx] / life[idx]);
        const fadeIn = Math.min(1, u / 0.18);
        const fadeOut = Math.pow(1 - u, 1.25 + exh * 1.0);
        const size = startSize[idx] + (endSize[idx] - startSize[idx]) * Math.pow(u, 0.75);
        const alpha = Math.min(0.55, botAlphaBase * fadeIn * fadeOut * exhFade * hFactor);
        if (alpha < 0.003) {
          pool.hide(idx);
        } else {
          pool.set(idx, px[idx], py[idx], pz[idx], size, alpha, cr, cg, cb, 0.95);
        }
      }

      // 5b. Upper cloud layer (thinning upward; capped ~1.6 m unless gasTop is very high)
      const topBase = botBase + BOTTOM_PER_RACK;
      const topCount = topLvl > 0.004 ? Math.round(UPPER_PER_RACK * Math.min(1, Math.pow(topLvl, 0.78))) : 0;
      const topAlphaBase = 0.24 * Math.pow(topLvl, 0.70);
      const maxUpperY = ry + (topLvl > 0.75 ? 1.60 + (topLvl - 0.75) * 1.1 : 1.56);

      for (let k = 0; k < UPPER_PER_RACK; k++) {
        const idx = topBase + k;
        if (topLvl <= 0.004) {
          alive[idx] = 0;
          pool.hide(idx);
          continue;
        }
        if (!alive[idx]) {
          if (k < topCount && rand() < Math.min(1, step * (2.0 + topLvl * 2.8))) {
            spawnCloudUpper(idx, rx, ry, rz, maxUpperY);
          } else {
            pool.hide(idx);
            continue;
          }
        }

        const lifted = exh > 0.05 && (k % 10) * 0.1 < exh * 0.55;
        age[idx] += step * (1 + exh * (lifted ? 1.65 : 1.15));
        if (age[idx] >= life[idx]) {
          if (k < topCount) {
            spawnCloudUpper(idx, rx, ry, rz, maxUpperY);
          } else {
            alive[idx] = 0;
            pool.hide(idx);
            continue;
          }
        }

        const s = pSeed[idx];
        if (lifted) {
          vx[idx] += (fanX - px[idx]) * 0.90 * exh * step;
          vz[idx] += (fanZ - pz[idx]) * 0.90 * exh * step;
          vy[idx] += (0.95 * exh - vy[idx] * 0.9) * step;
          vx[idx] += Math.sin(t * 1.1 + s + py[idx] * 2.0) * 0.08 * step;
          vz[idx] += Math.cos(t * 0.9 + s + py[idx] * 2.0) * 0.08 * step;
        } else {
          vy[idx] -= 0.055 * step;
          vy[idx] *= vertDrag;
          vx[idx] += Math.sin(t * 0.50 + s + pz[idx] * 1.5) * 0.05 * step;
          vz[idx] += Math.cos(t * 0.44 + s + px[idx] * 1.5) * 0.05 * step;
          const dx = px[idx] - rx;
          const dz = pz[idx] - rz;
          if (Math.abs(dx) > CLOUD_HALF_X * 0.82) vx[idx] -= Math.sign(dx) * 0.16 * step;
          if (Math.abs(dz) > CLOUD_HALF_Z * 0.82) vz[idx] -= Math.sign(dz) * 0.16 * step;
        }

        vx[idx] *= cloudDrag;
        vz[idx] *= cloudDrag;
        px[idx] += vx[idx] * step;
        py[idx] += vy[idx] * step;
        pz[idx] += vz[idx] * step;

        if (py[idx] < ry + 0.08) {
          py[idx] = ry + 0.08;
          if (vy[idx] < 0) vy[idx] *= -0.1;
        }
        let hFactor;
        if (lifted) {
          if (py[idx] >= roofMaxY) {
            py[idx] = roofMaxY;
            age[idx] = life[idx];
            pool.hide(idx);
            continue;
          }
          hFactor = clamp01((roofMaxY - py[idx]) / 0.65);
        } else {
          if (py[idx] > maxUpperY) {
            py[idx] = maxUpperY;
            vy[idx] = Math.min(vy[idx], -0.02);
          }
          hFactor = 1 - 0.55 * clamp01((py[idx] - (ry + 0.55)) / 1.05);
        }

        const u = Math.min(1, age[idx] / life[idx]);
        const fadeIn = Math.min(1, u / 0.20);
        const fadeOut = Math.pow(1 - u, 1.3 + exh * 1.0);
        const size = startSize[idx] + (endSize[idx] - startSize[idx]) * Math.pow(u, 0.75);
        const alpha = Math.min(0.4, topAlphaBase * fadeIn * fadeOut * exhFade * hFactor);
        if (alpha < 0.003) {
          pool.hide(idx);
        } else {
          pool.set(idx, px[idx], py[idx], pz[idx], size, alpha, cr, cg, cb, 0.95);
        }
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
    nozzleGeo.dispose();
    nozzleMat.dispose();
    hazeGeo.dispose();
    for (let i = 0; i < count; i++) hazeMats[i].dispose();
  }

  return { update, setVisible, dispose };
}
