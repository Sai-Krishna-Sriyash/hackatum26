import * as THREE from "three";
import { COLOR, RACK, rackPos } from "../contract.js";

const MAX_BADGES = 6;
const FRONT_Z = RACK.d * 0.5 + 0.25;
const DOME_SCALE = [1.0, 2.38, 1.08];

const DOME_VERT = /* glsl */`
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

const DOME_FRAG = /* glsl */`
  uniform vec3 uColor;
  uniform float uAlpha;
  uniform float uRipple;
  uniform float uTime;
  varying vec3 vLocal;
  varying vec3 vNormalV;
  varying vec3 vViewDir;

  float hexBorder(vec2 p) {
    vec2 r = vec2(1.0, 1.73205);
    vec2 h = r * 0.5;
    vec2 a = mod(p, r) - h;
    vec2 b = mod(p - h, r) - h;
    vec2 g = dot(a, a) < dot(b, b) ? a : b;
    float d = max(abs(g.x), abs(g.x) * 0.5 + abs(g.y) * 0.866025);
    return smoothstep(0.43, 0.495, d);
  }

  void main() {
    float ndv = max(0.0, dot(normalize(vNormalV), normalize(vViewDir)));
    float fresnel = pow(1.0 - ndv, 2.2);
    float az = (atan(vLocal.z, vLocal.x) / 6.2831853 + 0.5) * 18.0;
    float hex = hexBorder(vec2(az, vLocal.y * 10.0));
    float lat = smoothstep(0.92, 0.99, abs(sin(vLocal.y * 31.4159)));
    float baseGlow = smoothstep(0.08, 0.0, vLocal.y) * 0.7;
    float ripple = exp(-pow((vLocal.y - uRipple) * 12.0, 2.0)) * smoothstep(1.25, 0.92, uRipple);

    float pattern = hex * 0.24 + lat * 0.14;
    float energy = (0.14 + fresnel * 0.95 + pattern * (0.45 + 0.55 * fresnel) + baseGlow) * uAlpha;
    vec3 col = uColor * (0.9 + 0.45 * fresnel) + vec3(0.45, 0.9, 1.0) * ripple * 0.45;
    float a = clamp(energy + ripple * 0.4 * min(1.0, uAlpha * 2.2), 0.0, 0.8);
    if (a < 0.002) discard;
    gl_FragColor = vec4(col, a);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
function easeOutBack(t) {
  const c1 = 1.70158;
  const c3 = c1 + 1;
  const u = t - 1;
  return 1 + c3 * u * u * u + c1 * u * u;
}

const BADGE_POS = {
  alarm: [0, RACK.h + 0.18, 0.58],
  evac_light: [0, 0.14, 1.12],
  door_lock: [0.34, 1.05, 0.74],
  power_breaker: [-0.34, 1.08, 0.74],
  sprinkler: [0, RACK.h + 0.34, 0.38],
  gas_pump: [0.54, 0.34, 0.58],
  hvac: [-0.32, RACK.h + 0.16, 0.5],
  exhaust_fan: [0.32, RACK.h + 0.16, 0.5],
};
const DEFAULT_BADGE_POS = [0, 1.35, 0.88];

function makePart(geo, pos = [0, 0, 0], rot = [0, 0, 0]) {
  const edgeGeo = new THREE.EdgesGeometry(geo);
  // Precompute line distances once so reused dashed edges render cleanly
  const tmp = new THREE.LineSegments(edgeGeo);
  tmp.computeLineDistances();
  return { geo, edgeGeo, pos, rot };
}

function buildGhostTemplate(key) {
  if (key === "gas_pump") {
    return {
      offset: [0.52, 0.3, 0.72],
      parts: [
        makePart(new THREE.CylinderGeometry(0.09, 0.09, 0.5, 14), [0, 0, 0]),
        makePart(new THREE.CylinderGeometry(0.025, 0.028, 0.09, 10), [0, 0.29, 0]),
        makePart(new THREE.TorusGeometry(0.055, 0.012, 8, 16), [0, 0.34, 0], [Math.PI / 2, 0, 0]),
      ],
    };
  }
  if (key === "door_lock") {
    return {
      offset: [0, 1.05, FRONT_Z],
      parts: [
        makePart(new THREE.BoxGeometry(0.2, 0.21, 0.07), [0, -0.04, 0]),
        makePart(new THREE.TorusGeometry(0.072, 0.017, 8, 16, Math.PI), [0, 0.065, 0]),
      ],
    };
  }
  if (key === "sprinkler") {
    const dropGeo = new THREE.ConeGeometry(0.026, 0.08, 8);
    return {
      offset: [0, RACK.h + 0.22, FRONT_Z],
      parts: [
        makePart(new THREE.CylinderGeometry(0.02, 0.02, 0.09, 10), [0, 0.08, 0]),
        makePart(new THREE.CylinderGeometry(0.075, 0.075, 0.014, 12), [0, 0.03, 0]),
        makePart(dropGeo, [-0.07, -0.06, 0.02], [0, 0, -0.35]),
        makePart(dropGeo, [0.0, -0.08, -0.03], [0, 0, 0]),
        makePart(dropGeo, [0.07, -0.06, 0.02], [0, 0, 0.35]),
      ],
    };
  }
  if (key === "fan") {
    const bladeGeo = new THREE.BoxGeometry(0.11, 0.042, 0.012);
    return {
      offset: [0, RACK.h + 0.16, FRONT_Z],
      parts: [
        makePart(new THREE.TorusGeometry(0.16, 0.018, 8, 24), [0, 0, 0]),
        makePart(new THREE.CylinderGeometry(0.036, 0.036, 0.03, 10), [0, 0, 0], [Math.PI / 2, 0, 0]),
        makePart(bladeGeo, [0.07, 0.07, 0], [0.25, 0, Math.PI / 4]),
        makePart(bladeGeo, [-0.07, 0.07, 0], [0.25, 0, -Math.PI / 4]),
        makePart(bladeGeo, [-0.07, -0.07, 0], [0.25, 0, Math.PI / 4]),
        makePart(bladeGeo, [0.07, -0.07, 0], [0.25, 0, -Math.PI / 4]),
      ],
    };
  }
  if (key === "power_breaker") {
    const s = new THREE.Shape();
    s.moveTo(0.02, 0.19); s.lineTo(-0.09, 0.01); s.lineTo(-0.01, 0.01);
    s.lineTo(-0.05, -0.19); s.lineTo(0.09, 0.03); s.lineTo(0.01, 0.03);
    s.closePath();
    const geo = new THREE.ExtrudeGeometry(s, { depth: 0.035, bevelEnabled: false });
    geo.translate(0, 0, -0.0175);
    return { offset: [0, 1.05, FRONT_Z], parts: [makePart(geo)] };
  }
  const barGeo = new THREE.BoxGeometry(0.24, 0.024, 0.024);
  return {
    offset: [0, 1.15, FRONT_Z],
    parts: [
      makePart(new THREE.BoxGeometry(0.22, 0.22, 0.22)),
      makePart(barGeo, [0, 0, 0.12], [0, 0, Math.PI / 4]),
      makePart(barGeo, [0, 0, 0.12], [0, 0, -Math.PI / 4]),
    ],
  };
}

function normType(actuator) {
  if (actuator === "hvac" || actuator === "exhaust_fan") return "fan";
  if (actuator === "gas_pump" || actuator === "door_lock" || actuator === "sprinkler" || actuator === "power_breaker") {
    return actuator;
  }
  return "default";
}

/**
 * Safety-layer hero effect: cyan Fresnel shield dome, blocked/repaired red actuator ghost, and cyan repair badges.
 * @param {THREE.Scene} scene
 * @param {Array<{id: number, group: THREE.Group}>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(v: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks.length;
  const root = new THREE.Group();
  root.name = "effect-shield";
  scene.add(root);

  const shieldColor = new THREE.Color(COLOR.shield);
  const alarmColor = new THREE.Color(COLOR.alarm);
  const domeGeo = new THREE.SphereGeometry(1.0, 36, 20, 0, Math.PI * 2, 0, Math.PI / 2);
  const strikeGeo = new THREE.BoxGeometry(0.46, 0.026, 0.026);
  const badgeRingGeo = new THREE.TorusGeometry(0.105, 0.014, 10, 24);
  const badgeDotGeo = new THREE.CircleGeometry(0.036, 14);
  const ghostTemplates = new Map();

  function getTemplate(typeKey) {
    let tpl = ghostTemplates.get(typeKey);
    if (!tpl) {
      tpl = buildGhostTemplate(typeKey);
      ghostTemplates.set(typeKey, tpl);
    }
    return tpl;
  }

  const slots = new Array(count);
  for (let i = 0; i < count; i++) {
    const rp = rackPos(i + 1);
    const rack = racks[i];
    const pos = rack?.group?.position;
    const rx = pos ? pos.x : rp.x;
    const rz = pos ? pos.z : rp.z;
    const f = rack ? (rack.face ?? 1) : rp.face;
    const rotY = rack?.group?.rotation?.y || (f < 0 ? Math.PI : 0);

    const domeMat = new THREE.ShaderMaterial({
      vertexShader: DOME_VERT,
      fragmentShader: DOME_FRAG,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.FrontSide,
      uniforms: {
        uColor: { value: shieldColor },
        uAlpha: { value: 0 },
        uRipple: { value: 2 },
        uTime: { value: 0 },
      },
    });
    const dome = new THREE.Mesh(domeGeo, domeMat);
    dome.position.set(rx, 0, rz);
    dome.renderOrder = 4;
    dome.visible = false;
    root.add(dome);

    const ghostFillMat = new THREE.MeshBasicMaterial({
      color: alarmColor,
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });
    const ghostEdgeMat = new THREE.LineDashedMaterial({
      color: alarmColor,
      dashSize: 0.04,
      gapSize: 0.025,
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });
    const strikeMat = new THREE.MeshBasicMaterial({
      color: alarmColor,
      transparent: true,
      opacity: 0,
      depthWrite: false,
    });

    const ghostGroup = new THREE.Group();
    ghostGroup.rotation.y = rotY;
    ghostGroup.visible = false;
    root.add(ghostGroup);

    const ghostBody = new THREE.Group();
    ghostGroup.add(ghostBody);

    const strike = new THREE.Mesh(strikeGeo, strikeMat);
    strike.position.set(0, 0, 0.14);
    strike.rotation.z = Math.PI / 4;
    strike.renderOrder = 5;
    ghostGroup.add(strike);

    const badges = new Array(MAX_BADGES);
    for (let b = 0; b < MAX_BADGES; b++) {
      const bMat = new THREE.MeshBasicMaterial({
        color: shieldColor,
        transparent: true,
        opacity: 0,
        blending: THREE.AdditiveBlending,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      const bGroup = new THREE.Group();
      bGroup.rotation.y = rotY;
      bGroup.visible = false;
      const ring = new THREE.Mesh(badgeRingGeo, bMat);
      const dot = new THREE.Mesh(badgeDotGeo, bMat);
      ring.renderOrder = 5;
      dot.renderOrder = 5;
      bGroup.add(ring, dot);
      root.add(bGroup);
      badges[b] = { group: bGroup, mat: bMat, key: "", age: 0, fade: 0 };
    }

    slots[i] = {
      rx, rz, f, dome, domeMat,
      ghostGroup, ghostBody, ghostFillMat, ghostEdgeMat, strike, strikeMat,
      badges,
      fade: 0, appearT: 0, wasActive: false,
      ghostKey: "", ghostType: "", outcome: "blocked", offset: [0, 1.1, FRONT_Z],
    };
  }

  function mountGhost(slot, actuator) {
    const typeKey = normType(actuator);
    if (slot.ghostType === typeKey) return;
    slot.ghostType = typeKey;
    slot.ghostBody.clear();
    const tpl = getTemplate(typeKey);
    slot.offset = tpl.offset;
    for (let i = 0; i < tpl.parts.length; i++) {
      const p = tpl.parts[i];
      const mesh = new THREE.Mesh(p.geo, slot.ghostFillMat);
      mesh.position.set(p.pos[0], p.pos[1], p.pos[2]);
      mesh.rotation.set(p.rot[0], p.rot[1], p.rot[2]);
      mesh.renderOrder = 4;
      const lines = new THREE.LineSegments(p.edgeGeo, slot.ghostEdgeMat);
      lines.position.copy(mesh.position);
      lines.rotation.copy(mesh.rotation);
      lines.renderOrder = 5;
      slot.ghostBody.add(mesh, lines);
    }
  }

  function update(states, dt, time) {
    const step = Math.min(Math.max(dt || 0, 0), 0.05);
    const kFade = 1 - Math.exp(-step / 0.35);
    const t = time || 0;

    for (let r = 0; r < count; r++) {
      const slot = slots[r];
      const st = states?.[r];
      const ghost = st?.ghost || null;
      const active = Boolean(ghost && (ghost.outcome === "blocked" || ghost.outcome === "repaired"));

      if (active) {
        const key = `${ghost.actuator}|${ghost.outcome}`;
        if (!slot.wasActive || slot.ghostKey !== key) {
          slot.appearT = 0;
          slot.ghostKey = key;
          slot.outcome = ghost.outcome;
          mountGhost(slot, ghost.actuator);
        }
        slot.wasActive = true;
        slot.appearT += step;
        slot.fade += (1 - slot.fade) * kFade;
      } else {
        slot.wasActive = false;
        slot.fade += (0 - slot.fade) * kFade;
      }

      if (slot.fade > 0.004) {
        const appearFrac = clamp01(slot.appearT / 0.5);
        const s = 0.6 + 0.4 * easeOutBack(appearFrac);
        slot.dome.visible = true;
        slot.dome.scale.set(DOME_SCALE[0] * s, DOME_SCALE[1] * s, DOME_SCALE[2] * s);

        const pulse = 0.475 + 0.125 * Math.sin(Math.max(0, slot.appearT - 0.5) * (Math.PI * 2 / 1.5));
        slot.domeMat.uniforms.uAlpha.value = pulse * slot.fade;
        slot.domeMat.uniforms.uRipple.value = slot.appearT / 0.65;
        slot.domeMat.uniforms.uTime.value = t;

        const isRepaired = slot.outcome === "repaired";
        const dim = isRepaired ? 0.5 : 1.0;
        slot.ghostGroup.visible = true;
        slot.ghostGroup.position.set(
          slot.rx + slot.f * slot.offset[0],
          slot.offset[1] + 0.035 * Math.sin(t * 2.4 + r),
          slot.rz + slot.f * slot.offset[2],
        );
        slot.ghostFillMat.opacity = 0.35 * dim * slot.fade;
        slot.ghostEdgeMat.opacity = 0.9 * dim * slot.fade;
        slot.strike.visible = !isRepaired;
        slot.strikeMat.opacity = isRepaired ? 0 : 0.95 * slot.fade;
      } else {
        slot.dome.visible = false;
        slot.ghostGroup.visible = false;
      }

      const repaired = active && slot.outcome === "repaired" && Array.isArray(st?.repaired) ? st.repaired : null;
      const repLen = repaired ? Math.min(repaired.length, MAX_BADGES) : 0;

      for (let b = 0; b < MAX_BADGES; b++) {
        const badge = slot.badges[b];
        if (b < repLen) {
          const act = repaired[b];
          if (badge.key !== act) {
            badge.key = act;
            badge.age = 0;
          }
          badge.age += step;
          badge.fade += (1 - badge.fade) * kFade;
          const bp = BADGE_POS[act] || DEFAULT_BADGE_POS;
          badge.group.position.set(slot.rx + slot.f * bp[0], bp[1] + 0.02 * Math.sin(t * 2.2 + b), slot.rz + slot.f * bp[2]);
        } else {
          badge.fade += (0 - badge.fade) * kFade;
          if (badge.fade < 0.004) badge.key = "";
        }

        if (badge.fade > 0.004) {
          badge.group.visible = true;
          const p = clamp01(badge.age / 0.55);
          const pop = p < 1 ? 0.55 + 0.78 * Math.sin(p * Math.PI * 0.75) : 1.0;
          const sc = p < 1 ? (p < 0.5 ? pop : 1.0 + (pop - 1.0) * (1 - (p - 0.5) * 2)) : 1.0;
          badge.group.scale.setScalar(sc);
          badge.mat.opacity = badge.fade * (p < 0.6 ? 1.0 : 0.82);
        } else {
          badge.group.visible = false;
        }
      }
    }
  }

  function setVisible(v) {
    root.visible = Boolean(v);
  }

  function dispose() {
    scene.remove(root);
    domeGeo.dispose();
    strikeGeo.dispose();
    badgeRingGeo.dispose();
    badgeDotGeo.dispose();
    const disposedGeos = new Set();
    for (const tpl of ghostTemplates.values()) {
      for (const p of tpl.parts) {
        if (!disposedGeos.has(p.geo)) { p.geo.dispose(); disposedGeos.add(p.geo); }
        if (!disposedGeos.has(p.edgeGeo)) { p.edgeGeo.dispose(); disposedGeos.add(p.edgeGeo); }
      }
    }
    ghostTemplates.clear();
    for (let i = 0; i < count; i++) {
      const s = slots[i];
      s.domeMat.dispose();
      s.ghostFillMat.dispose();
      s.ghostEdgeMat.dispose();
      s.strikeMat.dispose();
      for (let b = 0; b < MAX_BADGES; b++) s.badges[b].mat.dispose();
    }
  }

  return { update, setVisible, dispose };
}
