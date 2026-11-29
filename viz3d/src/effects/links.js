// Corridor links N <-> N+1 as DIRECTIONAL flow (DERIVED from real fields; Siemens model, source read 28 Nov).
// The simulator couples only neighbouring racks: air moves N -> N+1 with weight 0.11 and N+1 -> N with 0.06, and
// every link touching a rack runs (1 + hvac) faster. Nothing jumps a rack, and there is no 10 -> 1 link.
// Drawn per link: a wide forward strip (N -> N+1) and a thin back strip (N+1 -> N), each with chevrons that scroll in
// the flow direction. Flow strength = weight x (1 + max hvac of the two racks) x the SOURCE rack's excess
// (max of heat and smoke, 0..1). Colour goes grey -> amber -> red with the source's excess. Floor strips themselves
// are where the link is drawn (decoration); their direction, speed and colour are the derived part.
import * as THREE from "three";
import { RACK, SIM, rackPos } from "../contract.js";

function chevronTexture() {
  const c = document.createElement("canvas"); c.width = 128; c.height = 32;
  const g = c.getContext("2d");
  g.clearRect(0, 0, 128, 32);
  g.strokeStyle = "#ffffff"; g.lineWidth = 6; g.lineCap = "round"; g.lineJoin = "round";
  for (const x of [20, 84]) { g.beginPath(); g.moveTo(x, 6); g.lineTo(x + 18, 16); g.lineTo(x, 26); g.stroke(); }
  const t = new THREE.CanvasTexture(c); t.wrapS = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace;
  return t;
}

export function create(scene, racks) {
  const root = new THREE.Group(); root.name = "effect-links"; scene.add(root);
  const base = chevronTexture();
  const cGrey = new THREE.Color(0x94a3b8), cAmber = new THREE.Color(0xf59e0b), cRed = new THREE.Color(0xef4444);
  const links = [];
  for (let id = 1; id < RACK.count; id++) {
    const a = rackPos(id), b = rackPos(id + 1);
    const g = new THREE.Group();
    let len;
    if (a.z === b.z) { len = Math.abs(b.x - a.x) - RACK.w - 0.16; g.position.set((a.x + b.x) / 2, 0.01, a.z); g.rotation.y = b.x > a.x ? 0 : Math.PI; }
    else { len = Math.abs(b.z - a.z) - RACK.d - 0.3; g.position.set(a.x + RACK.w / 2 + 0.3, 0.01, (a.z + b.z) / 2); g.rotation.y = b.z > a.z ? -Math.PI / 2 : Math.PI / 2; }
    root.add(g);
    // local +x = direction N -> N+1
    const mk = (width, dz, dirSign) => {
      const tex = base.clone(); tex.needsUpdate = true; tex.repeat.set(Math.max(1, len / 0.5), 1);
      if (dirSign < 0) { tex.repeat.x *= -1; }
      const geo = new THREE.PlaneGeometry(len, width); geo.rotateX(-Math.PI / 2);
      const mat = new THREE.MeshBasicMaterial({ map: tex, color: cGrey.clone(), transparent: true, opacity: 0.3, depthWrite: false });
      const m = new THREE.Mesh(geo, mat); m.position.z = dz; m.renderOrder = 1; g.add(m);
      return { mat, tex, geo };
    };
    links.push({ a: id, b: id + 1, fwd: mk(0.2, -0.07, 1), back: mk(0.09, 0.1, -1), fl: 0, bl: 0 });
  }
  const excess = (st) => (st ? Math.max(st.heat ?? 0, st.smoke ?? 0) : 0);

  function paint(part, strength, src, dt, dir) {
    const k = Math.min(1, strength);
    part.mat.opacity = 0.22 + 0.7 * k;
    part.mat.color.copy(cGrey).lerp(src > 0.5 ? cRed : cAmber, Math.min(1, src * 1.6));
    part.tex.offset.x -= dir * dt * (0.15 + 2.2 * k);
  }

  function update(states, dt) {
    const h = Math.min(0.05, Math.max(0, dt || 0));
    for (const L of links) {
      const A = states?.[L.a - 1], B = states?.[L.b - 1];
      const hvA = (A?.powered ?? 1) >= 0.5 ? (A?.act?.hvac ?? 0) : 0;
      const hvB = (B?.powered ?? 1) >= 0.5 ? (B?.act?.hvac ?? 0) : 0;
      const boost = 1 + Math.max(hvA, hvB);
      const ea = excess(A), eb = excess(B);
      // strength normalised so a fully hot source on a forward link with hvac on reaches ~1
      const fwd = (SIM.link.forward / 0.11) * boost * 0.5 * ea;
      const back = (SIM.link.back / 0.11) * boost * 0.5 * eb;
      L.fl += (fwd - L.fl) * Math.min(1, h * 3); L.bl += (back - L.bl) * Math.min(1, h * 3);
      paint(L.fwd, L.fl, ea, h, 1);
      paint(L.back, L.bl, eb, h, -1);
    }
  }
  function setVisible(v) { root.visible = !!v; }
  function dispose() { scene.remove(root); for (const L of links) for (const p of [L.fwd, L.back]) { p.geo.dispose(); p.mat.dispose(); p.tex.dispose(); } base.dispose(); }
  return { update, setVisible, dispose };
}
