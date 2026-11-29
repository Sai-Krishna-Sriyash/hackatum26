import * as THREE from "three";
import CameraControls from "camera-controls";
import { EffectComposer } from "three/addons/postprocessing/EffectComposer.js";
import { RenderPass } from "three/addons/postprocessing/RenderPass.js";
import { UnrealBloomPass } from "three/addons/postprocessing/UnrealBloomPass.js";
import { OutputPass } from "three/addons/postprocessing/OutputPass.js";
import { SMAAPass } from "three/addons/postprocessing/SMAAPass.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { CSS2DRenderer } from "three/addons/renderers/CSS2DRenderer.js";
import { COLOR, RACK, EXITS, ROW_Z, WALK_Z, ROW_HALF, rackPos } from "./contract.js";
import { createRack } from "./rack.js";

let _controlsInstalled = false;
const HALL_BOUNDS = { minX: -(ROW_HALF + 2.5), maxX: ROW_HALF + 2.5, minZ: ROW_Z - 1.5, maxZ: ROW_Z + 4.5, ceiling: 3.5 };   // the look-at point stays near the row

function createFloorNumberTexture(num) {
  const size = 128;
  const cvs = document.createElement("canvas");
  cvs.width = size;
  cvs.height = size;
  const ctx = cvs.getContext("2d");

  ctx.clearRect(0, 0, size, size);
  ctx.strokeStyle = "rgba(30, 41, 59, 0.35)";
  ctx.lineWidth = 4;
  ctx.strokeRect(10, 10, size - 20, size - 20);

  ctx.fillStyle = "#1e293b";
  ctx.font = "800 64px ui-sans-serif, system-ui, Segoe UI, Roboto, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(String(num), size / 2, size / 2 + 2);

  const tex = new THREE.CanvasTexture(cvs);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

function createExitSignTexture() {
  const cvs = document.createElement("canvas");
  cvs.width = 256;
  cvs.height = 96;
  const ctx = cvs.getContext("2d");

  ctx.fillStyle = "#15803d";
  ctx.fillRect(0, 0, cvs.width, cvs.height);
  ctx.strokeStyle = "#dcfce7";
  ctx.lineWidth = 6;
  ctx.strokeRect(6, 6, cvs.width - 12, cvs.height - 12);

  ctx.fillStyle = "#ffffff";
  ctx.font = "700 54px ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("EXIT", cvs.width / 2, cvs.height / 2 + 2);

  const tex = new THREE.CanvasTexture(cvs);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}


function createGrilleTexture() {
  const cvs = document.createElement("canvas"); cvs.width = 256; cvs.height = 160;
  const ctx = cvs.getContext("2d");
  ctx.fillStyle = "#d5dbe2"; ctx.fillRect(0, 0, 256, 160);
  ctx.fillStyle = "#8a95a3";
  for (let y = 10; y < 152; y += 9) ctx.fillRect(10, y, 236, 4);
  const t = new THREE.CanvasTexture(cvs); t.colorSpace = THREE.SRGBColorSpace; return t;
}



function buildFloorGrid(minX, maxX, minZ, maxZ, step) {
  const verts = [];
  for (let x = minX; x <= maxX + 1e-4; x += step) verts.push(x, 0, minZ, x, 0, maxZ);
  for (let z = minZ; z <= maxZ + 1e-4; z += step) verts.push(minX, 0, z, maxX, 0, z);
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(verts, 3));
  const mat = new THREE.LineBasicMaterial({
    color: 0x64748b,
    transparent: true,
    opacity: 0.16,
    depthWrite: false,
  });
  const grid = new THREE.LineSegments(geo, mat);
  grid.position.y = 0.005;
  return grid;
}

function buildEnvironment(scene) {
  const envGroup = new THREE.Group();
  envGroup.name = "hall-environment";

  // Floor (y = 0): light epoxy
  const floorGeo = new THREE.PlaneGeometry(60, 50);
  floorGeo.rotateX(-Math.PI / 2);
  const floorMesh = new THREE.Mesh(floorGeo, new THREE.MeshStandardMaterial({ color: COLOR.floor, roughness: 0.78, metalness: 0.02 }));
  floorMesh.receiveShadow = true;
  envGroup.add(floorMesh);

  // One walkway in front of the row, running from the left exit to the right exit, with yellow safety lines
  const exitX = EXITS[1].x;
  const aisleLen = exitX * 2;
  const aisleGeo = new THREE.PlaneGeometry(aisleLen, 1.5);
  aisleGeo.rotateX(-Math.PI / 2);
  const aisleMat = new THREE.MeshStandardMaterial({ color: COLOR.aisle, roughness: 0.7, metalness: 0.02 });
  const stripeGeo = new THREE.PlaneGeometry(aisleLen, 0.045);
  stripeGeo.rotateX(-Math.PI / 2);
  const stripeMat = new THREE.MeshBasicMaterial({ color: 0xeab308, transparent: true, opacity: 0.85, depthWrite: false });
  {
    const aisleMesh = new THREE.Mesh(aisleGeo, aisleMat);
    aisleMesh.position.set(0, 0.0025, WALK_Z);
    aisleMesh.receiveShadow = true;
    envGroup.add(aisleMesh);
    for (const dz of [-0.73, 0.73]) {
      const stripe = new THREE.Mesh(stripeGeo, stripeMat);
      stripe.position.set(0, 0.0045, WALK_Z + dz);
      envGroup.add(stripe);
    }
  }

  // Walls: back wall behind the row and the two end walls that hold the exits. No shared cooling units: the
  // Siemens model has no room-level cooling, only each rack's own HVAC (drawn by effects/vent.js).
  const wallMat = new THREE.MeshStandardMaterial({ color: 0xf4f6f9, roughness: 0.92, metalness: 0 });
  const wallH = 3.4, backZ = ROW_Z - RACK.d / 2 - 1.3;
  const hallW = exitX * 2 + 0.12;
  const backWall = new THREE.Mesh(new THREE.BoxGeometry(hallW, wallH, 0.12), wallMat);
  backWall.position.set(0, wallH / 2, backZ - 0.06); backWall.receiveShadow = true;
  const skirtMat = new THREE.MeshStandardMaterial({ color: 0xcbd2db, roughness: 0.8 });
  const backSkirt = new THREE.Mesh(new THREE.BoxGeometry(hallW, 0.12, 0.02), skirtMat);
  backSkirt.position.set(0, 0.06, backZ + 0.01);
  envGroup.add(backWall, backSkirt);
  // end walls from the back wall up to the exit opening (the exit groups below carry the wall around the door)
  const doorW = 1.4, stubEnd = doorW / 2 + 0.1;                    // exit stubs start here (see exit group)
  const endLen = (WALK_Z - stubEnd) - backZ;
  for (const ex of EXITS) {
    const endWall = new THREE.Mesh(new THREE.BoxGeometry(0.12, wallH, endLen), wallMat);
    endWall.position.set(ex.x + ex.side * 0.02, wallH / 2, backZ + endLen / 2); endWall.receiveShadow = true;
    envGroup.add(endWall);
  }
  // ceiling light strips implied by soft panels high on the back wall
  const lampMat = new THREE.MeshBasicMaterial({ color: 0xffffff });
  for (let lx = -ROW_HALF + 1.2; lx <= ROW_HALF - 1.2 + 1e-6; lx += (ROW_HALF * 2 - 2.4) / 4) {
    const lamp = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.05, 0.12), lampMat);
    lamp.position.set(lx, wallH - 0.25, backZ + 0.07);
    envGroup.add(lamp);
  }

  // Sprinkler main: one red pipe above the rack fronts (the heads hang from it, see effects/water.js)
  const pipeMat = new THREE.MeshStandardMaterial({ color: 0xd98282, roughness: 0.5, metalness: 0.2 });
  const hangerMat = new THREE.MeshStandardMaterial({ color: 0x9aa5b1, roughness: 0.5, metalness: 0.5 });
  const rowLen = ROW_HALF * 2 + 1.6;
  const pipeGeo = new THREE.CylinderGeometry(0.016, 0.016, rowLen, 8); pipeGeo.rotateZ(Math.PI / 2);
  const hangerGeo = new THREE.CylinderGeometry(0.007, 0.007, 1.2, 6);
  {
    const pipe = new THREE.Mesh(pipeGeo, pipeMat);
    pipe.position.set(0, 3.1, ROW_Z + RACK.d / 2); pipe.castShadow = true;
    envGroup.add(pipe);
    for (let i = 0; i <= 6; i++) {
      const hg = new THREE.Mesh(hangerGeo, hangerMat);
      hg.position.set(-rowLen / 2 + 0.3 + i * (rowLen - 0.6) / 6, 3.1 + 0.6, ROW_Z + RACK.d / 2);
      envGroup.add(hg);
    }
  }

  // Raised-floor tile grid (0.6 m tiles)
  envGroup.add(buildFloorGrid(-15, 15, -12, 12, 0.6));

  // Rack numbers painted in the aisle in front of each rack
  const numGeo = new THREE.PlaneGeometry(0.46, 0.46);
  numGeo.rotateX(-Math.PI / 2);
  for (let id = 1; id <= RACK.count; id++) {
    const p = rackPos(id);
    const numMesh = new THREE.Mesh(numGeo, new THREE.MeshBasicMaterial({ map: createFloorNumberTexture(id), transparent: true, opacity: 0.8, depthWrite: false }));
    numMesh.position.set(p.x - 0.22, 0.008, p.z + RACK.d / 2 + 0.42);
    envGroup.add(numMesh);
  }

  // Exit door frames in both end walls, across the walkway (decoration: the simulator has no exits).
  // Built for the +x end; the -x exit is the same group turned 180 degrees so its sign faces into the hall.
  for (const ex of EXITS) {
  const exitGroup = new THREE.Group();
  exitGroup.position.set(ex.x, 0, ex.z);
  exitGroup.rotation.y = ex.side < 0 ? Math.PI : 0;
  const frameMat = new THREE.MeshStandardMaterial({ color: 0x9aa5b1, metalness: 0.5, roughness: 0.4 });
  const doorH = 2.3, doorW = 1.4;
  const jambGeo = new THREE.BoxGeometry(0.1, doorH, 0.1);
  for (const sign of [-1, 1]) {
    const jamb = new THREE.Mesh(jambGeo, frameMat);
    jamb.position.set(0, doorH / 2, sign * (doorW / 2 + 0.05));
    jamb.castShadow = true;
    exitGroup.add(jamb);
  }
  const stubMat = new THREE.MeshStandardMaterial({ color: 0xf4f6f9, roughness: 0.92 });
  for (const sign of [-1, 1]) {
    const stub = new THREE.Mesh(new THREE.BoxGeometry(0.12, 3.4, 1.6), stubMat);
    stub.position.set(0.02, 1.7, sign * (doorW / 2 + 0.1 + 0.8)); stub.receiveShadow = true; stub.castShadow = true;
    exitGroup.add(stub);
  }
  const lintel = new THREE.Mesh(new THREE.BoxGeometry(0.12, 3.4 - doorH - 0.1, doorW + 0.2), stubMat);
  lintel.position.set(0.02, doorH + 0.1 + (3.4 - doorH - 0.1) / 2, 0);
  const door = new THREE.Mesh(new THREE.PlaneGeometry(doorW, doorH), new THREE.MeshStandardMaterial({ color: 0xd1fae5, roughness: 0.6, transparent: true, opacity: 0.55 }));
  door.rotation.y = -Math.PI / 2; door.position.set(0.04, doorH / 2, 0);
  exitGroup.add(lintel, door);
  const header = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, doorW + 0.2), frameMat);
  header.position.set(0, doorH + 0.05, 0);
  const threshold = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.008, doorW),
    new THREE.MeshStandardMaterial({ color: 0x22c55e, emissive: new THREE.Color(COLOR.power), emissiveIntensity: 0.5, roughness: 0.5 }));
  threshold.position.set(0, 0.006, 0);
  const signY = doorH + 0.32;
  const exitTex = createExitSignTexture();
  const signFaceMat = new THREE.MeshStandardMaterial({ map: exitTex, emissive: new THREE.Color(0xffffff), emissiveMap: exitTex, emissiveIntensity: 1.2, roughness: 0.35 });
  const signFaceGeo = new THREE.PlaneGeometry(0.58, 0.2);
  const signFront = new THREE.Mesh(signFaceGeo, signFaceMat);
  signFront.rotation.y = -Math.PI / 2;
  signFront.position.set(-0.06, signY, 0);
  exitGroup.add(header, threshold, signFront);
  envGroup.add(exitGroup);
  }
  scene.add(envGroup);
}

/**
 * Initializes the Three.js data-hall scene, lighting, post-processing pipeline,
 * camera controls, CSS2D label overlay, and 10 server racks.
 *
 * @param {HTMLCanvasElement} canvas - Target WebGL canvas inside a sized stage container.
 * @returns {object} Scene API matching contract.js, plus hallBounds for effects.
 */
export function createScene(canvas) {
  if (!_controlsInstalled) {
    CameraControls.install({ THREE });
    _controlsInstalled = true;
  }

  const parent = canvas.parentElement;
  const getSize = () => ({
    w: Math.max(1, (parent ? parent.clientWidth : canvas.clientWidth) || window.innerWidth || 1280),
    h: Math.max(1, (parent ? parent.clientHeight : canvas.clientHeight) || window.innerHeight || 720),
  });

  const { w: initW, h: initH } = getSize();
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);

  const renderer = new THREE.WebGLRenderer({
    canvas,
    antialias: false,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(pixelRatio);
  renderer.setSize(initW, initH, false);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.setClearColor(COLOR.bg, 1);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(COLOR.bg);
  scene.fog = new THREE.FogExp2(COLOR.bg, 0.022);

  // Subtle PMREM RoomEnvironment so dark metal bevels catch light
  const pmrem = new THREE.PMREMGenerator(renderer);
  const roomEnv = new RoomEnvironment();
  scene.environment = pmrem.fromScene(roomEnv, 0.04).texture;
  scene.environmentIntensity = 0.4;
  roomEnv.dispose();
  pmrem.dispose();

  const camera = new THREE.PerspectiveCamera(42, initW / initH, 0.1, 80);

  // Lights: low hemisphere fill, front-left-above shadow key, cool rear rim
  scene.add(new THREE.HemisphereLight(0xffffff, 0xc9d1da, 0.75));

  const keyLight = new THREE.DirectionalLight(0xfff8ef, 1.5);
  keyLight.position.set(-6.5, 11, 6.5);
  keyLight.target.position.set(0, 0.8, 0);
  keyLight.castShadow = true;
  keyLight.shadow.mapSize.set(2048, 2048);
  keyLight.shadow.camera.left = -(ROW_HALF + 4);
  keyLight.shadow.camera.right = ROW_HALF + 4;
  keyLight.shadow.camera.top = 9;
  keyLight.shadow.camera.bottom = -9;
  keyLight.shadow.camera.near = 2.0;
  keyLight.shadow.camera.far = 26.0;
  keyLight.shadow.bias = -0.0005;
  keyLight.shadow.normalBias = 0.02;
  keyLight.shadow.radius = 4;
  scene.add(keyLight, keyLight.target);

  const rimLight = new THREE.DirectionalLight(0xdbe7f5, 0.55);
  rimLight.position.set(4.0, 5.5, -8.0);
  rimLight.target.position.set(0, 1.0, 0);
  rimLight.castShadow = false;
  scene.add(rimLight, rimLight.target);

  buildEnvironment(scene);


  // Place 10 racks in one row, 1 (left) to 10 (right) (contract.rackPos)
  const racks = [];
  const allPucks = [];
  const rackPickMeshes = [];
  for (let id = 1; id <= RACK.count; id++) {
    const rack = createRack(id);
    const p = rackPos(id);
    rack.group.position.set(p.x, 0, p.z);
    rack.group.rotation.y = p.rotY;
    scene.add(rack.group);
    racks.push(rack);
    for (const puck of Object.values(rack.pucks)) allPucks.push(puck);
    for (const mesh of rack._pickMeshes) rackPickMeshes.push(mesh);
  }

  // CSS2DRenderer overlay sized to canvas parent, pointer-events none
  const existingLabels = parent ? parent.querySelector("#labels") : null;
  const css2d = new CSS2DRenderer(existingLabels ? { element: existingLabels } : undefined);
  css2d.setSize(initW, initH);
  css2d.domElement.style.pointerEvents = "none";
  if (!existingLabels && parent) {
    css2d.domElement.style.position = "absolute";
    css2d.domElement.style.top = "0";
    css2d.domElement.style.left = "0";
    parent.appendChild(css2d.domElement);
  }

  // Post-processing: RenderPass -> UnrealBloomPass -> OutputPass -> SMAAPass
  const composer = new EffectComposer(renderer);
  composer.setPixelRatio(pixelRatio);
  composer.setSize(initW, initH);
  composer.addPass(new RenderPass(scene, camera));
  composer.addPass(new UnrealBloomPass(new THREE.Vector2(initW, initH), 0.3, 0.3, 1.6));
  composer.addPass(new OutputPass());
  composer.addPass(new SMAAPass());
  composer.setSize(initW, initH);

  // CameraControls with smooth damping, distance/polar limits, and hall boundary
  const controls = new CameraControls(camera, canvas);
  // Navigation: left-drag orbits, right-drag pans, wheel zooms toward the cursor (slower, smoother than the default).
  // The camera can't go under the floor or flip over the top; the point it looks at stays inside the hall.
  controls.smoothTime = 0.25;
  controls.draggingSmoothTime = 0.12;
  controls.dollySpeed = 0.6;
  controls.truckSpeed = 1.6;
  controls.azimuthRotateSpeed = 0.7;
  controls.polarRotateSpeed = 0.7;
  controls.minDistance = 0.6;
  controls.dollyToCursor = true;
  controls.infinityDolly = false;
  controls.maxDistance = 19.5;   // just enough for the overview preset (~19.1 m); no zooming out into empty floor
  controls.minPolarAngle = THREE.MathUtils.degToRad(10);
  controls.maxPolarAngle = THREE.MathUtils.degToRad(85);
  controls.boundaryEnclosesCamera = false;   // the boundary limits the look-at point; the overview camera stands outside the hall
  controls.mouseButtons.left = CameraControls.ACTION.ROTATE;
  controls.mouseButtons.right = CameraControls.ACTION.TRUCK;
  controls.mouseButtons.middle = CameraControls.ACTION.DOLLY;
  controls.mouseButtons.wheel = CameraControls.ACTION.DOLLY;
  controls.setBoundary(
    new THREE.Box3(
      new THREE.Vector3(HALL_BOUNDS.minX, 0.1, HALL_BOUNDS.minZ),
      new THREE.Vector3(HALL_BOUNDS.maxX, HALL_BOUNDS.ceiling, HALL_BOUNDS.maxZ)
    )
  );

  let lastRackId = 5;
  let currentDetail = 0;
  let elapsed = 0;

  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const camPos = new THREE.Vector3();
  const camTarget = new THREE.Vector3();

  const EYE = 1.62; // standing eye height (m)
  function setPreset(name, rackId, smooth = true) {
    if (name === "overview") {
      controls.setLookAt(-1.9, 7.8, ROW_Z + 17.5, -1.9, 0.5, ROW_Z - 0.2, smooth); // whole row + both exits, clear of the left feed panel
      return;
    }
    if (name === "aisle") { // standing inside the right exit, looking down the walkway toward the left exit
      controls.setLookAt(EXITS[1].x - 0.9, EYE, WALK_Z + 0.2, EXITS[0].x + 2, 1.0, ROW_Z + 0.2, smooth);
      return;
    }
    const targetId = THREE.MathUtils.clamp(Math.round(rackId != null ? rackId : lastRackId), 1, RACK.count);
    lastRackId = targetId;
    const p = rackPos(targetId);
    const front = p.z + RACK.d / 2;
    if (name === "close") { // standing in the walkway in front of the rack, slightly to its right
      controls.setLookAt(p.x - 1.05, 1.65, front + 3.6, p.x, 1.05, front, smooth); // people stand at the door's right
    }
  }

  function focusRack(id, smooth = true) {
    setPreset("close", id, smooth);
  }

  /** Fly to 0.8 m in front of a rack's top or bottom sensor bar, as if holding up a meter to it. */
  function lookAtSensor(rackId, pos, smooth = true) {
    const p = rackPos(rackId); lastRackId = rackId;
    const y = pos === "bottom" ? 0.10 : RACK.h - 0.10;
    const front = p.z + RACK.d / 2;
    controls.setLookAt(p.x + 0.12, Math.max(0.45, y + 0.2), front + 0.85, p.x, y, front, smooth);
  }

  const _wp = new THREE.Vector3(), _wt = new THREE.Vector3(), _wd = new THREE.Vector3();
  /** Walk on the floor plane: forward/back along the view direction, strafe left/right. Height is kept. */
  function walk(forward, strafe) {
    controls.getPosition(_wp); controls.getTarget(_wt);
    _wd.subVectors(_wt, _wp); _wd.y = 0;
    if (_wd.lengthSq() < 1e-6) return;
    _wd.normalize();
    const dx = _wd.x * forward - _wd.z * strafe, dz = _wd.z * forward + _wd.x * strafe;
    controls.setLookAt(_wp.x + dx, _wp.y, _wp.z + dz, _wt.x + dx, _wt.y, _wt.z + dz, true);
  }

  function pick(clientX, clientY) {
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) return null;
    ndc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    ndc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(ndc, camera);

    const puckHits = raycaster.intersectObjects(allPucks, false);
    for (let i = 0; i < puckHits.length; i++) {
      const hitObj = puckHits[i].object;
      if (!hitObj.visible) continue;
      const { rackId, type, pos } = hitObj.userData;
      return { rackId, sensor: { type, pos } };
    }

    const rackHits = raycaster.intersectObjects(rackPickMeshes, false);
    if (rackHits.length > 0) {
      const { rackId } = rackHits[0].object.userData;
      return { rackId };
    }
    return null;
  }

  function onResize() {
    const { w, h } = getSize();
    const pr = Math.min(window.devicePixelRatio || 1, 2);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(pr);
    renderer.setSize(w, h, false);
    composer.setPixelRatio(pr);
    composer.setSize(w, h);
    css2d.setSize(w, h);
  }

  function render(dt) {
    const safeDt = Math.min(Math.max(Number(dt) || 0, 0), 0.1);
    elapsed += safeDt;

    controls.update(safeDt);
    controls.getPosition(camPos);
    controls.getTarget(camTarget);

    const dist = camPos.distanceTo(camTarget);
    const t = THREE.MathUtils.clamp((12 - dist) / 8, 0, 1);
    currentDetail = t * t * (3 - 2 * t);

    for (let i = 0; i < racks.length; i++) {
      // labels of racks far from the camera fade out so they never pile up (aisle view)
      const far = camPos.distanceTo(racks[i].group.position);
      racks[i].setDetail(currentDetail, THREE.MathUtils.clamp((13 - far) / 4, 0, 1));
      racks[i]._tick(elapsed);
    }

    composer.render();
    css2d.render(scene, camera);
  }

  setPreset("overview", undefined, false);
  controls.update(0);

  return {
    renderer,
    scene,
    camera,
    controls,
    racks,
    render,
    setPreset,
    focusRack,
    walk,
    lookAtSensor,
    pick,
    onResize,
    get detail() {
      return currentDetail;
    },
    hallBounds: { ...HALL_BOUNDS },
  };
}
