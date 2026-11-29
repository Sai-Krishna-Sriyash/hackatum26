// Rack occupant effect: occupancy, dose, fatality, and trapped are real simulator fields;
// the technician figure's shape and placement beside the rack door are decoration.
// Simulator semantics: occupancy is a continuous 0..1 value per rack (not a head count or position);
// >= 0.05 starts accumulating dose (fatal at 20), >= 0.6 counts as "human present" (guardrail and
// trapped threshold). Leaving means occupancy falls — any walking to an exit would be decoration
// and is deliberately not drawn.

import * as THREE from "three";
import { COLOR, rackPos } from "../contract.js";

const AISLE_Z = 0.85;
const FADE_TIME = 0.5;          // 0.5 s ease settling window
const FADE_TAU = FADE_TIME / 3; // 95% settled in FADE_TIME
const OCC_GHOST = 0.05;
const OCC_PRESENT = 0.6;
const FATAL_DOSE = 20;
const DOSE_WARN = 5;
const DOSE_HIGH = 15;
const METER_Y = 2.25;
const METER_W = 0.5;
const METER_H = 0.05;

function makeMarkerGeometry() {
  const shape = new THREE.Shape();
  shape.moveTo(-0.085, 0.075);
  shape.lineTo(0.085, 0.075);
  shape.lineTo(0.0, -0.075);
  shape.closePath();
  return new THREE.ShapeGeometry(shape);
}

function makeCrossGeometry() {
  const a = 0.075;
  const t = 0.018;
  const shape = new THREE.Shape();
  shape.moveTo(-t, a);
  shape.lineTo(-t, t);
  shape.lineTo(-a, t);
  shape.lineTo(-a, -t);
  shape.lineTo(-t, -t);
  shape.lineTo(-t, -a);
  shape.lineTo(t, -a);
  shape.lineTo(t, -t);
  shape.lineTo(a, -t);
  shape.lineTo(a, t);
  shape.lineTo(t, t);
  shape.lineTo(t, a);
  shape.closePath();
  return new THREE.ShapeGeometry(shape);
}

function targetFigureOpacity(occ) {
  if (occ < OCC_GHOST) return 0;
  if (occ >= OCC_PRESENT) return 1;
  const u = (occ - OCC_GHOST) / (OCC_PRESENT - OCC_GHOST);
  return 0.15 + u * (0.55 - 0.15);
}

/**
 * Stylised occupant standing beside each rack with occupancy opacity, overhead present chevron,
 * dose meter, fatality mark, and trapped indicator ring.
 * @param {THREE.Scene} scene
 * @param {Array<{id: number, group: THREE.Group, face?: number}>} racks
 * @returns {{ update(states: Array<object>, dt: number, time: number): void, setVisible(v: boolean): void, dispose(): void }}
 */
export function create(scene, racks) {
  const count = racks.length;
  const root = new THREE.Group();
  root.name = "effect-people";
  scene.add(root);

  const figOpacity = new Float32Array(count);
  const trappedSmooth = new Float32Array(count);

  // A technician, ~1.76 m: legs, torso in a hi-vis vest, arms, head and a white helmet. Stands at the right of the
  // rack door (not in front of it) so the rack front and its sensor bars stay visible.
  const legGeo = new THREE.CapsuleGeometry(0.065, 0.72, 4, 10);
  const torsoGeo = new THREE.CapsuleGeometry(0.17, 0.42, 6, 14);
  const armGeo = new THREE.CapsuleGeometry(0.048, 0.56, 4, 10);
  const headGeo = new THREE.SphereGeometry(0.105, 16, 12);
  const helmetGeo = new THREE.SphereGeometry(0.122, 16, 8, 0, Math.PI * 2, 0, Math.PI / 2);
  const stripeGeo = new THREE.CylinderGeometry(0.176, 0.176, 0.035, 18, 1, true);

  const ringGeo = new THREE.RingGeometry(0.28, 0.37, 32);
  ringGeo.rotateX(-Math.PI / 2);

  const fatalRingGeo = new THREE.RingGeometry(0.3, 0.4, 32);
  fatalRingGeo.rotateX(-Math.PI / 2);

  const markerGeo = makeMarkerGeometry();
  const crossGeo = makeCrossGeometry();

  const trackGeo = new THREE.PlaneGeometry(METER_W, METER_H);
  const fillGeo = new THREE.PlaneGeometry(METER_W, METER_H);
  fillGeo.translate(METER_W / 2, 0, 0); // anchored at the left edge for x-scaling

  const baseColor = new THREE.Color(0xf97316);       // hi-vis orange vest
  const trappedColor = new THREE.Color(0xe11d48);
  const baseEmissive = new THREE.Color(0x000000);
  const alarmColor = new THREE.Color(COLOR.alarm);
  const whiteColor = new THREE.Color(0xffffff);
  const fatalGrey = new THREE.Color(0x64748b);
  const doseGreen = new THREE.Color(0x22c55e);
  const doseAmber = new THREE.Color(0xf59e0b);
  const doseRed = new THREE.Color(0xef4444);

  const PART = { pants: 0x334155, skin: 0xd6a98a, helmet: 0xf8fafc, stripe: 0xe5e7eb, shirt: 0x1e3a5f };
  const partBaseColors = [
    new THREE.Color(PART.pants),
    new THREE.Color(PART.skin),
    new THREE.Color(PART.helmet),
    new THREE.Color(PART.stripe),
    new THREE.Color(PART.shirt),
  ];

  const trackMat = new THREE.MeshBasicMaterial({
    color: 0xe2e8f0,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const fatalRingMat = new THREE.MeshBasicMaterial({
    color: 0x7f1d1d,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const fatalCrossMat = new THREE.MeshBasicMaterial({
    color: 0x7f1d1d,
    side: THREE.DoubleSide,
    depthWrite: false,
  });

  const holders = new Array(count);
  const figures = new Array(count);
  const bodies = new Array(count);
  const heads = new Array(count);
  const bodyMats = new Array(count);
  const partMats = new Array(count);
  const rings = new Array(count);
  const ringMats = new Array(count);
  const markers = new Array(count);
  const markerMats = new Array(count);
  const meters = new Array(count);
  const fillMeshes = new Array(count);
  const fillMats = new Array(count);
  const fatalRings = new Array(count);
  const fatalCrosses = new Array(count);

  for (let i = 0; i < count; i++) {
    const rp = rackPos(i + 1);
    const rack = racks[i];
    const pos = rack?.group?.position;
    const rx = pos ? pos.x : rp.x;
    const rz = pos ? pos.z : rp.z;
    const f = rack ? (rack.face ?? 1) : rp.face;
    const rotY = rack?.group?.rotation?.y || (f < 0 ? Math.PI : 0);

    const holder = new THREE.Group();
    holder.position.set(rx + f * 0.52, 0, rz + f * AISLE_Z);
    holder.visible = false;
    root.add(holder);

    // Figure group is rotated to face the rack door; holder stays aligned to world +z for flat indicators.
    const figure = new THREE.Group();
    figure.rotation.y = rotY + Math.PI + 0.55; // facing the rack door, turned slightly toward its centre
    figure.visible = false;
    holder.add(figure);

    const mk = (c, extra = {}) =>
      new THREE.MeshStandardMaterial({ color: c, roughness: 0.75, metalness: 0.04, transparent: true, opacity: 0, ...extra });
    const bMat = mk(baseColor.clone(), { emissive: baseEmissive.clone(), emissiveIntensity: 0 });
    const pantsMat = mk(PART.pants);
    const skinMat = mk(PART.skin);
    const helmetMat = mk(PART.helmet, { roughness: 0.35 });
    const stripeMat = mk(PART.stripe, { roughness: 0.3, metalness: 0.4 });
    const shirtMat = mk(PART.shirt);

    const body = new THREE.Group();
    figure.add(body);
    for (const sx of [-0.085, 0.085]) {
      const leg = new THREE.Mesh(legGeo, pantsMat);
      leg.position.set(sx, 0.43, 0);
      leg.castShadow = true;
      body.add(leg);
    }
    const torso = new THREE.Mesh(torsoGeo, bMat);
    torso.position.set(0, 1.12, 0);
    torso.scale.set(1, 1, 0.66);
    torso.castShadow = true;
    body.add(torso);
    for (const sy of [1.0, 1.2]) {
      const st = new THREE.Mesh(stripeGeo, stripeMat);
      st.position.set(0, sy, 0);
      st.scale.set(1.01, 1, 0.68);
      body.add(st);
    }
    for (const sx of [-1, 1]) {
      const arm = new THREE.Mesh(armGeo, shirtMat);
      arm.position.set(sx * 0.225, 1.08, 0.02);
      arm.rotation.z = sx * 0.09;
      arm.castShadow = true;
      body.add(arm);
    }
    const head = new THREE.Group();
    head.position.set(0, 1.56, 0);
    body.add(head);
    const face = new THREE.Mesh(headGeo, skinMat);
    head.add(face);
    const helmet = new THREE.Mesh(helmetGeo, helmetMat);
    helmet.position.y = 0.02;
    head.add(helmet);

    const rMat = new THREE.MeshStandardMaterial({
      color: alarmColor.clone(),
      emissive: alarmColor.clone(),
      emissiveIntensity: 1.6,
      roughness: 0.3,
      metalness: 0.0,
      transparent: true,
      opacity: 0,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const ring = new THREE.Mesh(ringGeo, rMat);
    ring.position.set(0, 0.006, 0);
    ring.renderOrder = 2;
    ring.visible = false;
    holder.add(ring);

    const mMat = new THREE.MeshStandardMaterial({
      color: whiteColor.clone(),
      emissive: whiteColor.clone(),
      emissiveIntensity: 0.9,
      roughness: 0.3,
      metalness: 0.0,
      transparent: true,
      opacity: 0,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const marker = new THREE.Mesh(markerGeo, mMat);
    marker.position.set(0, 2.06, 0);
    marker.renderOrder = 3;
    marker.visible = false;
    holder.add(marker);

    // Dose meter facing +z at y = 2.25; fill scales on x from the left edge.
    const meter = new THREE.Group();
    meter.position.set(0, METER_Y, 0);
    meter.visible = false;
    holder.add(meter);

    const track = new THREE.Mesh(trackGeo, trackMat);
    track.renderOrder = 4;
    meter.add(track);

    const fMat = new THREE.MeshBasicMaterial({
      color: doseGreen.clone(),
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const fill = new THREE.Mesh(fillGeo, fMat);
    fill.position.set(-METER_W / 2, 0, 0.002);
    fill.renderOrder = 5;
    fill.visible = false;
    meter.add(fill);

    // Fatality indicators: dark red floor ring + dark cross at y = 2.25 facing +z.
    const fatalRing = new THREE.Mesh(fatalRingGeo, fatalRingMat);
    fatalRing.position.set(0, 0.008, 0);
    fatalRing.renderOrder = 2;
    fatalRing.visible = false;
    holder.add(fatalRing);

    const fatalCross = new THREE.Mesh(crossGeo, fatalCrossMat);
    fatalCross.position.set(0, METER_Y, 0);
    fatalCross.renderOrder = 5;
    fatalCross.visible = false;
    holder.add(fatalCross);

    partMats[i] = [pantsMat, skinMat, helmetMat, stripeMat, shirtMat];
    holders[i] = holder;
    figures[i] = figure;
    bodies[i] = body;
    heads[i] = head;
    bodyMats[i] = bMat;
    rings[i] = ring;
    ringMats[i] = rMat;
    markers[i] = marker;
    markerMats[i] = mMat;
    meters[i] = meter;
    fillMeshes[i] = fill;
    fillMats[i] = fMat;
    fatalRings[i] = fatalRing;
    fatalCrosses[i] = fatalCross;
  }

  function update(states, dt, time) {
    const step = Number.isFinite(dt) ? Math.min(Math.max(dt, 0), 0.05) : 0;
    const kFade = 1 - Math.exp(-step / FADE_TAU);
    const kTrap = 1 - Math.exp(-step / 0.45);
    const t = Number.isFinite(time) ? time : 0;

    for (let r = 0; r < count; r++) {
      const st = states?.[r];
      const rawOcc = st?.occupancy;
      const occ =
        typeof rawOcc === "number" && Number.isFinite(rawOcc)
          ? Math.max(0, Math.min(1, rawOcc))
          : st?.person
            ? 1
            : 0;
      const isPresent = occ >= OCC_PRESENT;
      const isTrapped = Boolean(st?.trapped);
      const isFatal = Boolean(st?.fatality);
      const rawDose = st?.dose;
      const hasDose = typeof rawDose === "number" && Number.isFinite(rawDose);
      const dose = hasDose ? Math.max(0, rawDose) : 0;

      // Smoothly ease figure opacity toward the occupancy target (0.5 s settling).
      // Leaving lowers occupancy in place — any walking to an exit would be decoration and is deliberately not drawn.
      const targetAlpha = targetFigureOpacity(occ);
      let alpha = figOpacity[r] + (targetAlpha - figOpacity[r]) * kFade;
      if (Math.abs(targetAlpha - alpha) < 0.002) alpha = targetAlpha;
      figOpacity[r] = alpha;

      trappedSmooth[r] += ((isTrapped ? 1 : 0) - trappedSmooth[r]) * kTrap;
      const trap = trappedSmooth[r];
      const pulse = 0.5 + 0.5 * Math.sin(t * 5.2 + r * 0.7);

      const figVisible = alpha > 0.002;
      const markerVisible = isPresent && figVisible;
      const meterVisible = !isFatal && hasDose && (dose > 0.01 || occ >= OCC_GHOST);
      const trapRingVisible = trap > 0.01;
      const anyVisible = figVisible || markerVisible || meterVisible || isFatal || trapRingVisible;

      const holder = holders[r];
      if (!anyVisible) {
        holder.visible = false;
        continue;
      }
      holder.visible = true;

      // 1. Technician figure (faint ghost 0.05..0.6, solid >= 0.6, tinted grey on fatality)
      const figure = figures[r];
      figure.visible = figVisible;
      if (figVisible) {
        if (isFatal) {
          bodies[r].scale.set(1, 1, 1);
          heads[r].position.y = 1.56;
        } else {
          const breath = Math.sin(t * 2.1 + r * 1.3);
          bodies[r].scale.set(1, 1.0 + 0.006 * breath, 1);
          heads[r].position.y = 1.56 + 0.004 * breath;
        }

        const isOpaque = alpha >= 0.999;
        const pMats = partMats[r];
        for (let j = 0; j < pMats.length; j++) {
          const m = pMats[j];
          m.opacity = alpha;
          m.transparent = !isOpaque;
          m.depthWrite = isOpaque;
          m.color.copy(isFatal ? fatalGrey : partBaseColors[j]);
        }

        const bMat = bodyMats[r];
        bMat.opacity = alpha;
        bMat.transparent = !isOpaque;
        bMat.depthWrite = isOpaque;
        if (isFatal) {
          bMat.color.copy(fatalGrey);
          bMat.emissive.copy(baseEmissive);
          bMat.emissiveIntensity = 0;
        } else {
          bMat.color.copy(baseColor).lerp(trappedColor, trap * 0.5);
          bMat.emissive.copy(baseEmissive).lerp(alarmColor, trap);
          bMat.emissiveIntensity = trap * (0.25 + 0.35 * pulse);
        }
      }

      // 2. Present marker (floating chevron only when occupancy >= 0.6)
      const marker = markers[r];
      marker.visible = markerVisible;
      if (markerVisible) {
        const mMat = markerMats[r];
        marker.position.y = 2.06 + 0.03 * Math.sin(t * 2.6 + r * 0.9);
        mMat.color.copy(whiteColor).lerp(alarmColor, trap * 0.85);
        mMat.emissive.copy(whiteColor).lerp(alarmColor, trap * 0.85);
        mMat.opacity = 0.8 * alpha;
      }

      // 3. Dose meter (flat planes facing +z at y = 2.25, left-anchored fill)
      const meter = meters[r];
      meter.visible = meterVisible;
      if (meterVisible) {
        const frac = Math.max(0, Math.min(1, dose / FATAL_DOSE));
        const fill = fillMeshes[r];
        if (frac > 0.0005) {
          fill.visible = true;
          fill.scale.set(frac, 1, 1);
          fillMats[r].color.copy(dose < DOSE_WARN ? doseGreen : dose < DOSE_HIGH ? doseAmber : doseRed);
        } else {
          fill.visible = false;
        }
      }

      // 4. Fatality mark (dark red floor ring + dark cross at y = 2.25 regardless of occupancy)
      fatalRings[r].visible = isFatal;
      fatalCrosses[r].visible = isFatal;

      // 5. Trapped pulsing floor ring
      const ring = rings[r];
      ring.visible = trapRingVisible;
      if (trapRingVisible) {
        const rScale = 0.94 + 0.12 * pulse;
        ring.scale.set(rScale, 1, rScale);
        const ringAlpha = isTrapped ? Math.max(alpha, 0.5) : alpha;
        ringMats[r].opacity = ringAlpha * trap * (0.42 + 0.5 * pulse);
      }
    }
  }

  function setVisible(v) {
    root.visible = Boolean(v);
  }

  function dispose() {
    scene.remove(root);
    for (const g of [legGeo, torsoGeo, armGeo, headGeo, helmetGeo, stripeGeo]) g.dispose();
    ringGeo.dispose();
    fatalRingGeo.dispose();
    markerGeo.dispose();
    crossGeo.dispose();
    trackGeo.dispose();
    fillGeo.dispose();
    trackMat.dispose();
    fatalRingMat.dispose();
    fatalCrossMat.dispose();
    for (let i = 0; i < count; i++) {
      bodyMats[i].dispose();
      for (const m of partMats[i]) m.dispose();
      ringMats[i].dispose();
      markerMats[i].dispose();
      fillMats[i].dispose();
    }
  }

  return { update, setVisible, dispose };
}
