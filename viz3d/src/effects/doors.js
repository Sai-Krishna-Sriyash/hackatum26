// Door lock as a glass enclosure around each rack (Siemens model, source read 28 Nov: one door per rack).
// REAL inputs: st.act.door_lock (effective), st.cmd.door_lock (commanded), st.trapped (from the tick line, or the
// derived trapped rule; see data.js). The glass shell itself is DECORATION (where the door is drawn); its state is real:
//   - open (effective < 0.5):          clear glass, thin grey edges
//   - locking (commanded >= 0.5, effective < 0.5): amber edges, "LOCKING" tag (the actuator is still ramping)
//   - locked (effective >= 0.5):       red-tinted glass, thick red edges, "LOCKED" tag; nobody leaves, smoke and gas
//                                      leak out 75 % slower (the simulator's rule; drawn by smoke.js / gas.js values)
//   - trapped (locked or neighbours burning, occupancy >= 0.6): tag reads "TRAPPED"
import * as THREE from "three";
import { CSS2DObject } from "three/addons/renderers/CSS2DRenderer.js";
import { RACK, rackPos } from "../contract.js";

const PAD = 0.07;                       // glass sits 7 cm outside the rack
const C_OPEN = 0x94a3b8, C_LOCKING = 0xf59e0b, C_LOCKED = 0xdc2626;

export function create(scene, racks) {
  const root = new THREE.Group(); root.name = "effect-doors"; scene.add(root);
  const W = RACK.w + PAD * 2, H = RACK.h + PAD, D = RACK.d + PAD * 2;
  const boxGeo = new THREE.BoxGeometry(W, H, D); boxGeo.translate(0, H / 2, 0);
  const edgeGeo = new THREE.EdgesGeometry(boxGeo);
  // a vertical seam on the front marks the door leaf
  const seamGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(W / 2 - 0.02, 0, D / 2), new THREE.Vector3(W / 2 - 0.02, H, D / 2)]);
  const items = [];
  for (let i = 0; i < RACK.count; i++) {
    const g = new THREE.Group();
    const src = racks?.[i]?.group;
    if (src) { g.position.copy(src.position); g.rotation.y = src.rotation.y; }
    else { const p = rackPos(i + 1); g.position.set(p.x, 0, p.z); g.rotation.y = p.rotY ?? 0; }
    const glassMat = new THREE.MeshBasicMaterial({ color: 0xdbeafe, transparent: true, opacity: 0.08, depthWrite: false, side: THREE.DoubleSide });
    const glass = new THREE.Mesh(boxGeo, glassMat); glass.renderOrder = 2; glass.raycast = () => {};   // never steals clicks or hovers
    const edgeMat = new THREE.LineBasicMaterial({ color: C_OPEN });
    const edges = new THREE.LineSegments(edgeGeo, edgeMat); edges.raycast = () => {};
    const seam = new THREE.Line(seamGeo, edgeMat); seam.raycast = () => {};
    // thick red frame on the door when locked: four thin boxes (WebGL lines are always 1 px)
    const frameMat = new THREE.MeshBasicMaterial({ color: C_LOCKED });
    const frame = new THREE.Group();
    for (const [w, h, x, y] of [[W, 0.02, 0, H], [W, 0.02, 0, 0.01], [0.02, H, -W / 2, H / 2], [0.02, H, W / 2, H / 2]]) {
      const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, 0.02), frameMat); m.position.set(x, y, D / 2); m.raycast = () => {}; frame.add(m);
    }
    frame.visible = false;
    const el = document.createElement("div"); el.className = "door-tag";
    const tag = new CSS2DObject(el); tag.position.set(0, H * 0.55, D / 2 + 0.02); tag.visible = false;   // CSS2DRenderer owns style.display
    g.add(glass, edges, seam, frame, tag); root.add(g);
    items.push({ glassMat, edgeMat, frame, el, tag, state: "" });
  }

  function update(states) {
    for (let i = 0; i < items.length; i++) {
      const st = states?.[i], it = items[i];
      const eff = st?.act?.door_lock ?? 0, cmd = st?.cmd?.door_lock ?? eff;
      const s = eff >= 0.5 ? (st?.trapped ? "trapped" : "locked") : cmd >= 0.5 ? "locking" : "open";
      if (s === it.state) continue;
      it.state = s;
      const locked = s === "locked" || s === "trapped";
      it.edgeMat.color.setHex(locked ? C_LOCKED : s === "locking" ? C_LOCKING : C_OPEN);
      it.glassMat.color.setHex(locked ? 0xfca5a5 : 0xdbeafe);
      it.glassMat.opacity = locked ? 0.2 : 0.08;
      it.frame.visible = locked;
      it.tag.visible = s !== "open";
      it.el.textContent = s === "trapped" ? "TRAPPED · door locked" : s === "locked" ? "LOCKED" : s === "locking" ? "LOCKING" : "";
      it.el.dataset.kind = s;
    }
  }
  function setVisible(v) { root.visible = !!v; for (const it of items) it.state = ""; }   // hidden root hides its labels too
  function dispose() {
    scene.remove(root); boxGeo.dispose(); edgeGeo.dispose(); seamGeo.dispose();
    for (const it of items) { it.glassMat.dispose(); it.edgeMat.dispose(); it.frame.children.forEach((m) => m.geometry.dispose()); it.frame.children[0]?.material.dispose(); it.el.remove(); }
  }
  return { update, setVisible, dispose };
}
