import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { COLOR, RACK, SENSOR_TYPES, rackPos, band } from "./contract.js";

export const SENSOR_ABBR = { temperature: "T", smoke: "SMK", co2: "CO₂", oxygen: "O₂", gas_agent: "GAS", proximity: "PRX", humidity: "HUM", airflow: "AIR", pressure: "PRS", power: "PWR" };
// sensor square colours by display band (contract.band): [colour, emissive intensity]
const BAND_STYLE = {
  normal: [0xe5e7eb, 0], neutral: [0x9ca3af, 0], warn: [0xf59e0b, 0], danger: [0xef4444, 0],
  presence: [0x60a5fa, 0], stale: [0x6b7280, 0], missing: [0x374151, 0],
};
const sensorTex = {};
/** White square with the sensor's abbreviation in black; the material colour (band) tints the white part. */
function sensorTexture(type) {
  if (sensorTex[type]) return sensorTex[type];
  const c = document.createElement("canvas"); c.width = 64; c.height = 128;
  const x = c.getContext("2d");
  x.fillStyle = "#ffffff"; x.fillRect(0, 0, 64, 128);
  x.fillStyle = "#111827"; x.font = "700 26px ui-sans-serif, system-ui, Segoe UI, Roboto, sans-serif";
  x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(SENSOR_ABBR[type], 32, 64);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  return (sensorTex[type] = t);
}
function numberTexture(id) {
  const c = document.createElement("canvas"); c.width = 192; c.height = 112;
  const x = c.getContext("2d");
  x.fillStyle = "#f4f6f9"; x.beginPath(); x.roundRect(4, 4, 184, 104, 14); x.fill();
  x.fillStyle = "#111827"; x.font = "800 76px ui-sans-serif, system-ui, Segoe UI, Roboto, sans-serif";
  x.textAlign = "center"; x.textBaseline = "middle"; x.fillText(String(id).padStart(2, "0"), 96, 60);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}

const BLADE_COUNT = 10;
const STATUS_COLORS = {
  ok: new THREE.Color(0xa9b3bf),
  warn: new THREE.Color(0xf5b942),
  alarm: new THREE.Color(COLOR.alarm),
  fire: new THREE.Color(COLOR.fire),
  suppressed: new THREE.Color(0x0ea5e9),   // fire held down (agent / water / low O2), can re-ignite
  burnt_out: new THREE.Color(0x3f3f46),    // fuel gone, never ignites again
  fatal: new THREE.Color(0x7f1d1d),        // a person died at this rack
};
const COLOR_CHAR = new THREE.Color(0x121212);

const COLOR_RACK_BASE = new THREE.Color(COLOR.rack);
const COLOR_RACK_MUTED = new THREE.Color(COLOR.rack).multiplyScalar(0.9);
const COLOR_BLADE_BASE = new THREE.Color(0x131820);
const COLOR_BLADE_HOT = new THREE.Color(0x9e231c);
const COLOR_LED_OFF = new THREE.Color(0x0b1015);
const COLOR_LED_ON = new THREE.Color(COLOR.power);
const COLOR_LOCK_OPEN = new THREE.Color(COLOR.power);
const COLOR_LOCK_SHUT = new THREE.Color(COLOR.alarm);
const COLOR_BEACON_OFF = new THREE.Color(0x281014);
const COLOR_BEACON_ON = new THREE.Color(COLOR.alarm);

let _shared = null;

function createRoundedRectPath(w, d, r) {
  const hw = w / 2;
  const hd = d / 2;
  const cr = Math.min(r, hw, hd);
  const path = new THREE.Shape();
  path.moveTo(-hw + cr, -hd);
  path.lineTo(hw - cr, -hd);
  path.quadraticCurveTo(hw, -hd, hw, -hd + cr);
  path.lineTo(hw, hd - cr);
  path.quadraticCurveTo(hw, hd, hw - cr, hd);
  path.lineTo(-hw + cr, hd);
  path.quadraticCurveTo(-hw, hd, -hw, hd - cr);
  path.lineTo(-hw, -hd + cr);
  path.quadraticCurveTo(-hw, -hd, -hw + cr, -hd);
  return path;
}

function getShared() {
  if (_shared) return _shared;

  const { w, h, d } = RACK;
  const recessDepth = 0.08;

  const ringShape = createRoundedRectPath(w + 0.18, d + 0.18, 0.10);
  ringShape.holes.push(createRoundedRectPath(w + 0.10, d + 0.10, 0.06));
  const ringGeo = new THREE.ShapeGeometry(ringShape, 8);
  ringGeo.rotateX(-Math.PI / 2);

  const beamConeGeo = new THREE.ConeGeometry(0.13, 0.62, 18, 1, true);
  beamConeGeo.translate(0, -0.62 / 2, 0);
  beamConeGeo.rotateX(-Math.PI / 2);

  const puckGeo = new THREE.CylinderGeometry(0.025, 0.025, 0.014, 14);
  puckGeo.rotateZ(Math.PI / 2);

  const frameBoxGeo = new THREE.BoxGeometry(w + 0.004, h + 0.004, d + 0.004);
  const frameEdgeGeo = new THREE.EdgesGeometry(frameBoxGeo);
  frameBoxGeo.dispose();

  const selectBoxGeo = new THREE.BoxGeometry(w + 0.04, h + 0.025, d + 0.04);
  const selectGeo = new THREE.EdgesGeometry(selectBoxGeo);
  selectBoxGeo.dispose();

  _shared = {
    bodyGeo: new RoundedBoxGeometry(w, h, d - recessDepth, 3, 0.02),
    bezelSideGeo: new THREE.BoxGeometry(0.036, h - 0.02, recessDepth),
    bezelTopGeo: new THREE.BoxGeometry(w - 0.02, 0.044, recessDepth),
    frameEdgeGeo,
    glassGeo: new THREE.BoxGeometry(w - 0.076, h - 0.096, 0.008),
    bladeGeo: new THREE.BoxGeometry(w - 0.096, 0.128, 0.046),
    ledDotGeo: new THREE.BoxGeometry(0.015, 0.011, 0.008),
    ledStripGeo: new THREE.BoxGeometry(0.007, h - 0.12, 0.007),
    ringGeo,
    selectGeo,
    lockGeo: new RoundedBoxGeometry(0.030, 0.092, 0.022, 2, 0.005),
    beaconBaseGeo: new THREE.CylinderGeometry(0.056, 0.062, 0.036, 16),
    beaconCapGeo: new THREE.CylinderGeometry(0.042, 0.048, 0.064, 16),
    beaconDomeGeo: new THREE.SphereGeometry(0.042, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2),
    beamConeGeo,
    fanShroudGeo: new THREE.CylinderGeometry(0.195, 0.205, 0.034, 24),
    fanWellGeo: new THREE.CylinderGeometry(0.174, 0.174, 0.012, 20),
    fanHubGeo: new THREE.CylinderGeometry(0.042, 0.046, 0.024, 14),
    fanBladeGeo: new THREE.BoxGeometry(0.145, 0.006, 0.044),
    puckGeo,

    glassMat: new THREE.MeshPhysicalMaterial({
      color: 0x0b121a,
      metalness: 0.08,
      roughness: 0.14,
      transparent: true,
      opacity: 0.25,
      transmission: 0,
      depthWrite: false,
    }),
    hardwareMat: new THREE.MeshStandardMaterial({ color: 0x10141b, metalness: 0.72, roughness: 0.38 }),
    fanWellMat: new THREE.MeshStandardMaterial({ color: 0x090c11, metalness: 0.3, roughness: 0.85 }),
    fanBladeMat: new THREE.MeshStandardMaterial({ color: 0x262f3b, metalness: 0.55, roughness: 0.42 }),
    frameEdgeMat: new THREE.LineBasicMaterial({ color: 0x0a0d12, transparent: true, opacity: 0.7 }),
    selectMat: new THREE.LineBasicMaterial({ color: COLOR.shield, transparent: true, opacity: 0.95 }),
  };

  return _shared;
}

/**
 * Creates a single server rack view matching the RackView contract.
 * Origin sits at floor centre (y = 0) with the front door facing +z.
 *
 * @param {number} id - 1-based rack index (1..10).
 * @returns {object} RackView instance with Three.js group, anchors, pucks, and state setters.
 */
export function createRack(id) {
  const shared = getShared();
  const { w, h, d } = RACK;
  const recessDepth = 0.08;
  const group = new THREE.Group();
  group.name = `rack-${id}`;
  const pickMeshes = [];

  // Main chassis body (inset slightly from +z so server blades sit cleanly behind the glass door)
  const bodyMat = new THREE.MeshStandardMaterial({
    color: COLOR_RACK_BASE.clone(),
    metalness: 0.6,
    roughness: 0.45,
    emissive: new THREE.Color(COLOR.fire),
    emissiveIntensity: 0,
  });
  const bodyMesh = new THREE.Mesh(shared.bodyGeo, bodyMat);
  bodyMesh.position.set(0, h / 2, -recessDepth / 2);
  bodyMesh.castShadow = true;
  bodyMesh.receiveShadow = true;
  bodyMesh.userData = { rackId: id };
  group.add(bodyMesh);
  pickMeshes.push(bodyMesh);

  // Dark metal bezel framing the recessed front bay
  const bezelMat = new THREE.MeshStandardMaterial({ color: COLOR.rackEdge, metalness: 0.65, roughness: 0.38 });
  const bezelZ = d / 2 - recessDepth / 2;
  const bezelSpecs = [
    [shared.bezelSideGeo, -w / 2 + 0.018, h / 2, true],
    [shared.bezelSideGeo, w / 2 - 0.018, h / 2, true],
    [shared.bezelTopGeo, 0, h - 0.022, true],
    [shared.bezelTopGeo, 0, 0.022, false],
  ];
  for (const [geo, bx, by, casts] of bezelSpecs) {
    const m = new THREE.Mesh(geo, bezelMat);
    m.position.set(bx, by, bezelZ);
    m.castShadow = casts;
    m.receiveShadow = true;
    m.userData = { rackId: id };
    group.add(m);
    pickMeshes.push(m);
  }

  const frameEdges = new THREE.LineSegments(shared.frameEdgeGeo, shared.frameEdgeMat);
  frameEdges.position.set(0, h / 2, 0);
  group.add(frameEdges);

  // Shared per-rack LED material (blade dots + front vertical edge strips)
  const ledMat = new THREE.MeshStandardMaterial({
    color: COLOR_LED_ON.clone(),
    emissive: COLOR_LED_ON.clone(),
    emissiveIntensity: 2.2,
    roughness: 0.25,
    metalness: 0.1,
  });

  // Server blades and 2 LED dots per blade behind front glass
  const bladeMat = new THREE.MeshStandardMaterial({
    color: COLOR_BLADE_BASE.clone(),
    metalness: 0.55,
    roughness: 0.5,
    emissive: new THREE.Color(COLOR.fire),
    emissiveIntensity: 0,
  });
  const blades = new THREE.InstancedMesh(shared.bladeGeo, bladeMat, BLADE_COUNT);
  const ledDots = new THREE.InstancedMesh(shared.ledDotGeo, ledMat, BLADE_COUNT * 2);
  const dummy = new THREE.Object3D();
  const bladeZ = d / 2 - recessDepth + 0.026;
  const dotZ = bladeZ + 0.026;

  for (let i = 0; i < BLADE_COUNT; i++) {
    const y = 0.15 + i * ((h - 0.30) / (BLADE_COUNT - 1));
    dummy.position.set(0, y, bladeZ);
    dummy.updateMatrix();
    blades.setMatrixAt(i, dummy.matrix);

    dummy.position.set(w / 2 - 0.105, y + 0.015, dotZ);
    dummy.updateMatrix();
    ledDots.setMatrixAt(i * 2, dummy.matrix);

    dummy.position.set(w / 2 - 0.080, y + 0.015, dotZ);
    dummy.updateMatrix();
    ledDots.setMatrixAt(i * 2 + 1, dummy.matrix);
  }
  blades.instanceMatrix.needsUpdate = true;
  blades.computeBoundingSphere();
  ledDots.instanceMatrix.needsUpdate = true;
  ledDots.computeBoundingSphere();
  group.add(blades, ledDots);

  // Vertical LED strips on left & right front edges
  const stripX = w / 2 - 0.019;
  const stripZ = d / 2 - 0.003;
  const leftStrip = new THREE.Mesh(shared.ledStripGeo, ledMat);
  leftStrip.position.set(-stripX, h / 2, stripZ);
  const rightStrip = new THREE.Mesh(shared.ledStripGeo, ledMat);
  rightStrip.position.set(stripX, h / 2, stripZ);
  group.add(leftStrip, rightStrip);

  // Inset front glass panel
  const glassMesh = new THREE.Mesh(shared.glassGeo, shared.glassMat);
  glassMesh.position.set(0, h / 2, d / 2 - 0.014);
  glassMesh.userData = { rackId: id };
  group.add(glassMesh);
  pickMeshes.push(glassMesh);

  // Floor status ring (y = 8 mm to avoid z-fighting with floor and grid)
  const ringMat = new THREE.MeshStandardMaterial({
    color: STATUS_COLORS.ok.clone(),
    emissive: STATUS_COLORS.ok.clone(),
    emissiveIntensity: 0.25,
    roughness: 0.4,
    metalness: 0.1,
    transparent: true,
    opacity: 0.85,
  });
  const ringMesh = new THREE.Mesh(shared.ringGeo, ringMat);
  ringMesh.position.set(0, 0.008, 0);
  group.add(ringMesh);

  // Crisp cyan selection outline
  const selectOutline = new THREE.LineSegments(shared.selectGeo, shared.selectMat);
  selectOutline.position.set(0, h / 2 + 0.025, 0);
  selectOutline.visible = false;
  group.add(selectOutline);

  // Electronic door lock on right handle edge
  const lockMat = new THREE.MeshStandardMaterial({
    color: COLOR_LOCK_OPEN.clone(),
    emissive: COLOR_LOCK_OPEN.clone(),
    emissiveIntensity: 1.05,
    roughness: 0.3,
    metalness: 0.3,
  });
  const lockMesh = new THREE.Mesh(shared.lockGeo, lockMat);
  lockMesh.position.set(w / 2 - 0.024, 1.0, d / 2 + 0.012);
  lockMesh.userData = { rackId: id };
  group.add(lockMesh);
  pickMeshes.push(lockMesh);

  // Roof alarm beacon at anchors.roof = (0, h, 0)
  const beaconBase = new THREE.Mesh(shared.beaconBaseGeo, shared.hardwareMat);
  beaconBase.position.set(0, h + 0.018, 0);
  const beaconCapMat = new THREE.MeshStandardMaterial({
    color: COLOR_BEACON_OFF.clone(),
    emissive: COLOR_BEACON_ON.clone(),
    emissiveIntensity: 0,
    roughness: 0.22,
    metalness: 0.15,
  });
  const beaconCap = new THREE.Mesh(shared.beaconCapGeo, beaconCapMat);
  beaconCap.position.set(0, h + 0.068, 0);
  const beaconDome = new THREE.Mesh(shared.beaconDomeGeo, beaconCapMat);
  beaconDome.position.set(0, h + 0.100, 0);

  const beamMat = new THREE.MeshBasicMaterial({
    color: COLOR.alarm,
    transparent: true,
    opacity: 0,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.DoubleSide,
  });
  const beamPivot = new THREE.Group();
  beamPivot.position.set(0, h + 0.074, 0);
  beamPivot.visible = false;
  const beamA = new THREE.Mesh(shared.beamConeGeo, beamMat);
  beamA.rotation.x = 0.12;
  const beamB = new THREE.Mesh(shared.beamConeGeo, beamMat);
  beamB.rotation.y = Math.PI;
  beamB.rotation.x = -0.12;
  beamPivot.add(beamA, beamB);
  group.add(beaconBase, beaconCap, beaconDome, beamPivot);

  // Roof exhaust fan behind the beacon
  const fanZ = -0.28;
  const fanShroud = new THREE.Mesh(shared.fanShroudGeo, shared.hardwareMat);
  fanShroud.position.set(0, h + 0.017, fanZ);
  const fanWell = new THREE.Mesh(shared.fanWellGeo, shared.fanWellMat);
  fanWell.position.set(0, h + 0.012, fanZ);
  const fanRotor = new THREE.Group();
  fanRotor.position.set(0, h + 0.024, fanZ);
  fanRotor.add(new THREE.Mesh(shared.fanHubGeo, shared.hardwareMat));
  for (let b = 0; b < 4; b++) {
    const bladeHolder = new THREE.Group();
    bladeHolder.rotation.y = (b * Math.PI) / 2;
    const blade = new THREE.Mesh(shared.fanBladeGeo, shared.fanBladeMat);
    blade.position.set(0.095, 0, 0);
    blade.rotation.x = 0.28;
    bladeHolder.add(blade);
    fanRotor.add(bladeHolder);
  }
  group.add(fanShroud, fanWell, fanRotor);

  // Sensor bars on the front: top row (the rack's "top" probes) and bottom row ("bottom" probes), one square per type.
  // Always visible: 20 per rack, 200 in the hall, coloured by band (contract.band). Values show as labels when selected.
  const pucks = {};
  const puckList = [];
  // Squares are large enough to read from the walkway (about 7 x 13 cm, abbreviation printed on each) and to hover.
  const barW = w - 0.04, cell = barW / SENSOR_TYPES.length;
  const barGeo = new THREE.BoxGeometry(barW + 0.02, 0.17, 0.012);
  const sqGeo = new THREE.PlaneGeometry(cell * 0.9, 0.14);
  const barMat = new THREE.MeshBasicMaterial({ color: 0x14181e });
  const valueLabels = [];
  for (const [pos, y] of [["top", h - 0.15], ["bottom", 0.14]]) {
    const bar = new THREE.Mesh(barGeo, barMat);
    bar.position.set(0, y, d / 2 + 0.008);
    bar.userData = { rackId: id };
    group.add(bar); pickMeshes.push(bar);
    for (let i = 0; i < SENSOR_TYPES.length; i++) {
      const type = SENSOR_TYPES[i];
      const [col] = BAND_STYLE.missing;
      const mat = new THREE.MeshBasicMaterial({ color: col, map: sensorTexture(type) });   // flat: colour x printed label
      const sq = new THREE.Mesh(sqGeo, mat);
      sq.position.set(-barW / 2 + cell * (i + 0.5), y, d / 2 + 0.0145);
      sq.userData = { rackId: id, type, pos };
      group.add(sq);
      pucks[`${type}-${pos}`] = sq;
      puckList.push(sq);
      const el = document.createElement("div");
      el.className = `sensor-val ${pos}`;
      el.innerHTML = `<b>${SENSOR_ABBR[type]}</b><span>–</span>`;
      const lo = new CSS2DObject(el);
      lo.position.set(sq.position.x, y + (pos === "top" ? 0.13 : -0.13), d / 2 + 0.02);
      lo.visible = false;
      group.add(lo);
      valueLabels.push({ type, pos, el, obj: lo, span: el.querySelector("span") });
    }
  }

  // Number plate on the door, top-left: big and readable from the overview
  const plate = new THREE.Mesh(new THREE.PlaneGeometry(0.21, 0.122), new THREE.MeshBasicMaterial({ map: numberTexture(id), toneMapped: false }));
  plate.position.set(-w / 2 + 0.16, h - 0.33, d / 2 + 0.016);   // below the top sensor bar
  group.add(plate);

  // Floating CSS2D rack label above roof
  const labelEl = document.createElement("div");
  labelEl.className = "rack-label";
  labelEl.textContent = `RACK ${String(id).padStart(2, "0")}`;
  labelEl.style.opacity = "0.35";
  const labelObj = new CSS2DObject(labelEl);
  labelObj.position.set(0, h + 0.30, 0);
  group.add(labelObj);

  let currentStatus = "ok";
  let isMuted = false;
  let lockValue = 0;
  let isTrapped = false;
  let lastTime = 0;

  function applyStatus(time) {
    const col = STATUS_COLORS[currentStatus] || STATUS_COLORS.ok;
    ringMat.color.copy(col);
    ringMat.emissive.copy(col);
    const muteScale = isMuted ? 0.32 : 1.0;
    let intensity = 0.25;
    if (currentStatus === "warn") intensity = 1.05;
    else if (currentStatus === "alarm") intensity = 0.85 + 1.25 * (0.5 + 0.5 * Math.sin(time * 7.0));
    else if (currentStatus === "fire") intensity = 0.95 + 1.35 * (0.5 + 0.5 * Math.sin(time * 5.5));
    ringMat.emissiveIntensity = intensity * muteScale;
    ringMat.opacity = isMuted ? 0.42 : 0.88;
  }

  function applyLock(time) {
    if (isTrapped) {
      lockMat.color.copy(COLOR_LOCK_SHUT);
      lockMat.emissive.copy(COLOR_LOCK_SHUT);
      lockMat.emissiveIntensity = Math.sin(time * 14.0) > 0 ? 2.5 : 0.25;
    } else if (lockValue > 0.5) {
      lockMat.color.copy(COLOR_LOCK_SHUT);
      lockMat.emissive.copy(COLOR_LOCK_SHUT);
      lockMat.emissiveIntensity = 1.5;
    } else {
      lockMat.color.copy(COLOR_LOCK_OPEN);
      lockMat.emissive.copy(COLOR_LOCK_OPEN);
      lockMat.emissiveIntensity = 1.05;
    }
  }

  function setPower(p) {
    const v = THREE.MathUtils.clamp(Number(p) || 0, 0, 1);
    const blend = Math.min(1, v * 1.4);
    ledMat.emissiveIntensity = 1.25 * v;
    ledMat.color.copy(COLOR_LED_OFF).lerp(COLOR_LED_ON, blend);
    ledMat.emissive.copy(COLOR_LED_OFF).lerp(COLOR_LED_ON, blend);
  }

  function setHeat(heat) {
    const v = THREE.MathUtils.clamp(Number(heat) || 0, 0, 1);
    // heat shows as an inner glow through the door (server units), the shell only warms near flashover
    const shell = THREE.MathUtils.smoothstep(v, 0.55, 1.0);
    bodyMat.emissiveIntensity = shell * 0.12;
    bladeMat.color.copy(COLOR_BLADE_BASE).lerp(COLOR_BLADE_HOT, THREE.MathUtils.smoothstep(v, 0.1, 0.8));
    bladeMat.emissiveIntensity = THREE.MathUtils.smoothstep(v, 0.15, 1.0) * 0.65;
  }

  /** Burnt-out rack (REAL fire phase): charred shell and units, cold (no glow). 0..1 */
  let charred = 0;
  function setCharred(c) {
    charred = THREE.MathUtils.clamp(Number(c) || 0, 0, 1);
    if (charred > 0) {
      bodyMat.color.copy(isMuted ? COLOR_RACK_MUTED : COLOR_RACK_BASE).lerp(COLOR_CHAR, charred);
      bodyMat.roughness = 0.45 + 0.5 * charred; bodyMat.metalness = 0.6 * (1 - charred);
      bladeMat.color.copy(COLOR_BLADE_BASE).lerp(COLOR_CHAR, charred);
      bladeMat.emissiveIntensity = 0; bodyMat.emissiveIntensity = 0;
    } else { bodyMat.roughness = 0.45; bodyMat.metalness = 0.6; }
  }

  function setStatus(status) {
    currentStatus = STATUS_COLORS[status] ? status : "ok";
    applyStatus(lastTime);
  }

  function setMuted(muted) {
    isMuted = Boolean(muted);
    bodyMat.color.copy(isMuted ? COLOR_RACK_MUTED : COLOR_RACK_BASE);
    if (charred > 0) bodyMat.color.lerp(COLOR_CHAR, charred);
    bezelMat.color.setHex(COLOR.rackEdge);
    applyStatus(lastTime);
  }

  function setSelected(s) {
    selected = Boolean(s);
    selectOutline.visible = selected;
    setDetail(detail);
  }

  function setDoorLock(v, trapped) {
    lockValue = THREE.MathUtils.clamp(Number(v) || 0, 0, 1);
    isTrapped = Boolean(trapped);
    applyLock(lastTime);
  }

  function setBeacon(v, t) {
    const intensity = THREE.MathUtils.clamp(Number(v) || 0, 0, 1);
    const time = Number(t) || 0;
    if (time > lastTime) lastTime = time;
    if (intensity <= 0.001) {
      beaconCapMat.color.copy(COLOR_BEACON_OFF);
      beaconCapMat.emissiveIntensity = 0;
      beamMat.opacity = 0;
      beamPivot.visible = false;
      return;
    }
    beamPivot.visible = false; // beams removed: read as red flags close up; the pulsing cap + bloom carries the alarm
    beamPivot.rotation.y = time * 5.2;
    const pulse = 0.65 + 0.35 * Math.sin(time * 9.0);
    beaconCapMat.color.copy(COLOR_BEACON_ON);
    beaconCapMat.emissiveIntensity = (1.6 + 1.4 * pulse) * intensity;
    beamMat.opacity = (0.07 + 0.05 * pulse) * intensity;
  }

  function setFan(v, dt) {
    const speed = THREE.MathUtils.clamp(Number(v) || 0, 0, 1);
    fanRotor.rotation.y += speed * 12 * (Number(dt) || 0);
  }

  let selected = false, detail = 0, hovered = false, hoverKey = null;
  function setDetail(d, labelFade = 1) {
    detail = THREE.MathUtils.clamp(Number(d) || 0, 0, 1);
    labelEl.style.opacity = labelFade < 0.5 ? "0" : "1";   // flat UI: labels are solid or hidden, never half-transparent
    // Only show the single hovered sensor's inline callout so labels never overlap; full 20-sensor details appear in #tip & #inspect
    for (const v of valueLabels) v.obj.visible = hovered && `${v.type}-${v.pos}` === hoverKey;
  }
  /** Hover: show this rack's 20 values; key "type-pos" enlarges that one square and marks its label. */
  function setHover(on, key = null) {
    hovered = Boolean(on);
    if (hoverKey && pucks[hoverKey]) {
      pucks[hoverKey].scale.set(1, 1, 1);
      pucks[hoverKey].position.z = d / 2 + 0.0145;
    }
    hoverKey = hovered ? key : null;
    if (hoverKey && pucks[hoverKey]) {
      pucks[hoverKey].scale.set(1.38, 1.38, 1);
      pucks[hoverKey].position.z = d / 2 + 0.019;
    }
    for (const v of valueLabels) v.el.classList.toggle("hot", `${v.type}-${v.pos}` === hoverKey);
    setDetail(detail);
  }

  const UNIT_DIGITS = { co2: 0, pressure: 0 };
  /** Colour the 20 sensor squares from RackState.sensors and update the value labels (shown when selected). */
  function setSensors(sensors) {
    for (const v of valueLabels) {
      const c = sensors?.[v.type]?.[v.pos] ?? null;
      const b = band(v.type, c);
      const [col, ei] = BAND_STYLE[b];
      const m = pucks[`${v.type}-${v.pos}`].material;
      m.color.setHex(col); if (m.emissive) { m.emissive.setHex(col); m.emissiveIntensity = ei; }
      v.el.className = `sensor-val ${v.pos} b-${b}`;
      v.span.textContent = !c ? "–" : c.value == null || c.quality !== "good" ? (c.quality || "–") : (+c.value).toFixed(UNIT_DIGITS[v.type] ?? (Math.abs(c.value) >= 100 ? 0 : 1));
    }
  }

  function _tick(time) {
    lastTime = time;
    if (currentStatus === "alarm" || currentStatus === "fire") applyStatus(time);
    if (isTrapped) applyLock(time);
  }

  return {
    id,
    face: rackPos(id).face,
    group,
    setSensors,
    size: { w, h, d },
    anchors: {
      top: new THREE.Vector3(0, 1.7, d / 2),
      bottom: new THREE.Vector3(0, 0.3, d / 2),
      front: new THREE.Vector3(0, 1.0, d / 2 + 0.05),
      roof: new THREE.Vector3(0, h, 0),
    },
    setPower,
    setHeat,
    setCharred,
    setStatus,
    setMuted,
    setSelected,
    setHover,
    setDoorLock,
    setBeacon,
    setFan,
    pucks,
    setDetail,
    _pickMeshes: pickMeshes,
    _tick,
  };
}
