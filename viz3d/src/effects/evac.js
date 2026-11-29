import * as THREE from "three";
import { COLOR, rackPos, exitSide } from "../contract.js";

const ARROWS_PER_RACK = 3;
const ARROW_OFFSETS = [-0.4, 0, 0.4];
const FLOOR_Y = 0.003;
const AISLE_Z_FACTOR = 0.3;
const CHASE_PERIOD = 1.2;

const num = (v) => (v == null || Number.isNaN(v) ? 0 : v);
const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

function makeChevronGeometry() {
  // Chevron pointing toward +x in XY plane; rotated -PI/2 around X to lie flat on floor facing +y
  const shape = new THREE.Shape();
  shape.moveTo(-0.14, -0.15);
  shape.lineTo(-0.06, -0.15);
  shape.lineTo(0.08, 0.0);
  shape.lineTo(-0.06, 0.15);
  shape.lineTo(-0.14, 0.15);
  shape.lineTo(0.0, 0.0);
  shape.closePath();

  const geo = new THREE.ShapeGeometry(shape);
  geo.rotateX(-Math.PI / 2);
  return geo;
}

/**
 * Aisle floor evacuation chevron arrows pulsing in a travelling sequence toward the NEARER exit (racks 1-5 left,
 * 6-10 right). The exits and the direction are decoration (the simulator has no exits); the brightness is real
 * (evac_light effective).
 * @param {THREE.Scene} scene
 * @param {Array<{id: number, group: THREE.Group}>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(v: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks.length;
  const total = count * ARROWS_PER_RACK;
  const root = new THREE.Group();
  root.name = "effect-evac";
  scene.add(root);

  const evacSmooth = new Float32Array(count);
  const worldX = new Float32Array(total);
  const sideOf = new Float32Array(total);   // -1 = toward the left exit, +1 = right
  const fillMats = new Array(total);
  const edgeMats = new Array(total);

  const chevronGeo = makeChevronGeometry();
  const edgeGeo = new THREE.EdgesGeometry(chevronGeo);

  const offCol = new THREE.Color(0xc9d3cd);
  const onCol = new THREE.Color(COLOR.power);
  const darkEdgeCol = new THREE.Color(0x9fb0a6);

  for (let r = 0; r < count; r++) {
    const rp = rackPos(r + 1);
    const pos = racks[r]?.group?.position;
    const rx = pos ? pos.x : rp.x;
    const rz = pos ? pos.z : rp.z;
    const az = rz + (racks?.[r]?.face ?? 1) * 0.95; // walkway in front of the rack's own door

    for (let k = 0; k < ARROWS_PER_RACK; k++) {
      const idx = r * ARROWS_PER_RACK + k;
      const ax = rx + ARROW_OFFSETS[k];
      worldX[idx] = ax;
      const side = exitSide(r + 1); sideOf[idx] = side;

      const fMat = new THREE.MeshStandardMaterial({
        color: offCol.clone(),
        emissive: onCol.clone(),
        emissiveIntensity: 0,
        roughness: 0.4,
        metalness: 0.1,
        transparent: true,
        opacity: 0.02,
        depthWrite: false,
      });
      const mesh = new THREE.Mesh(chevronGeo, fMat);
      mesh.position.set(ax, FLOOR_Y, az);
      if (side < 0) mesh.rotation.y = Math.PI;   // chevron geometry points +x
      mesh.renderOrder = 1;
      root.add(mesh);
      fillMats[idx] = fMat;

      const eMat = new THREE.LineBasicMaterial({
        color: darkEdgeCol.clone(),
        transparent: true,
        opacity: 0.06,
        depthWrite: false,
      });
      const edges = new THREE.LineSegments(edgeGeo, eMat);
      edges.position.set(ax, FLOOR_Y + 0.001, az);
      if (side < 0) edges.rotation.y = Math.PI;
      edges.renderOrder = 2;
      root.add(edges);
      edgeMats[idx] = eMat;
    }
  }

  function update(states, dt, time) {
    const step = Math.min(Math.max(dt || 0, 0), 0.05);
    const kEase = 1 - Math.exp(-step / 0.8);
    const t = time || 0;

    for (let r = 0; r < count; r++) {
      const raw = clamp01(num(states?.[r]?.act?.evac_light));
      const target = raw > 0.05 ? raw : 0;
      evacSmooth[r] += (target - evacSmooth[r]) * kEase;
      const level = evacSmooth[r];
      const base = r * ARROWS_PER_RACK;

      for (let k = 0; k < ARROWS_PER_RACK; k++) {
        const idx = base + k;
        const fMat = fillMats[idx];
        const eMat = edgeMats[idx];

        if (level < 0.004) {
          fMat.color.copy(offCol);
          fMat.emissiveIntensity = 0;
          fMat.opacity = 0.015;
          eMat.color.copy(darkEdgeCol);
          eMat.opacity = 0.06;
          continue;
        }

        // Travelling wave moving toward this rack's exit
        const phase = (t / CHASE_PERIOD) - sideOf[idx] * worldX[idx] * 0.45;
        const wave = 0.5 + 0.5 * Math.cos(phase * Math.PI * 2);
        const pulse = wave * wave * Math.sqrt(wave);

        fMat.color.copy(offCol).lerp(onCol, level * (0.35 + 0.65 * pulse));
        fMat.emissiveIntensity = level * (0.2 + 2.0 * pulse);
        fMat.opacity = 0.015 + level * (0.18 + 0.75 * pulse);

        eMat.color.copy(darkEdgeCol).lerp(onCol, level);
        eMat.opacity = 0.06 + level * (0.28 + 0.58 * pulse);
      }
    }
  }

  function setVisible(v) {
    root.visible = Boolean(v);
  }

  function dispose() {
    scene.remove(root);
    chevronGeo.dispose();
    edgeGeo.dispose();
    for (let i = 0; i < total; i++) {
      fillMats[i].dispose();
      edgeMats[i].dispose();
    }
  }

  return { update, setVisible, dispose };
}
