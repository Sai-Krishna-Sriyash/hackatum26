// Shared contract for the 3D view. Every module builds against these shapes. Units: metres, seconds.
//
// DATA (produced by src/data.js, consumed by everything else):
//
// Every field is tagged REAL (copied from a run line), DERIVED (computed from real fields, formula given) or null
// when the run line does not carry it (the UI then says "not recorded"; nothing is ever invented).
// Facts about the simulator are from "Siemens model (source read 28 Nov)", in our own words: see docs/sim-model.md.
//
// RackState = {
//   id: 1..10,
//   fire: { phase, intensity 0..1, fuel 0..100|null, electrical bool|null } | null      REAL (replay; live: null)
//         phase: "ignition"|"smouldering"|"flaming"|"flashover"|"suppressed"|"burnt_out" ("none" -> fire = null)
//   firePhase: same phase string or "none"                                              REAL
//   fireEvent: "ignited"|"reignited"|"suppressed"|"burnt_out"|null  phase change vs previous tick   DERIVED
//   flame: 0..1  draw size = phase weight x intensity (flashover only fills the rack; suppressed/burnt_out 0)  DERIVED
//   flameSource: "truth"|"sensors"|null   // live flames come from temperature and are labelled "from sensors"
//   heat:  0..1  (max(top,bottom) T - 25) / 275                                        DERIVED from readings
//   heatTop, heatBottom: same per position (heat collects at the top)                   DERIVED
//   smoke: 0..1  max smoke / 50 ; smokeTop, smokeBottom per position                    DERIVED
//   o2Haze: 0..1 from the LOWER oxygen reading: (19.5 - min O2) / 5.5                  DERIVED
//   gasAgent: 0..1 max / 10.5 ; gasTop, gasBottom per position (agent sinks: bottom > top)   DERIVED
//   agentInventory: 0..100 tank left (never refilled) | null ; discharge: per-second release | null   REAL (raw)
//   wetness: 0..1 | null ; damage: 0..1 | null                                         REAL (raw physical_state)
//   hardwareLoss: running max 0..1 ; hardwareLossSrc: "controller"|"derived"|null       REAL or DERIVED
//   act: { alarm, evac_light, power_breaker, sprinkler, gas_pump, door_lock, hvac, exhaust_fan }  effective 0..1  REAL
//   cmd: { ...same keys }   // commanded 0..1 (null where unknown)                      REAL
//   occupancy: 0..1 | null  // NOT a head count, no position                            REAL (replay)
//   presence: occupancy >= 0.05 (dose starts) ; person: occupancy >= 0.6 (human present)   DERIVED
//   dose, doseToFatal: number | null (fatal at 20) ; fatality: boolean                  REAL
//   powered: 0..1            // 1 - act.power_breaker. power_breaker 0 = power ON, 1 = power CUT
//   sparks: boolean          // sprinkler > 0.1 while powered > 0.5 (water on live hardware)   DERIVED
//   trapped: boolean ; trappedSrc: "controller"|"derived"                               REAL (tick line) or DERIVED (SIM.trapped rule)
//   status: "ok"|"warn"|"alarm"|"fire"|"suppressed"|"burnt_out"|"fatal"
//   ghost / repaired: our layer's blocked/repaired decision on this rack, ~6 ticks
// }
// Frame = { tick, t, racks: RackState[], events, room: { lockdown: bool, lockdownWhy: string[] }, timeScale: number|null }
//
// SCENE API (produced by src/scene.js):
//
// createScene(canvas) -> {
//   renderer, scene, camera, controls,           // controls = camera-controls instance
//   racks: RackView[10],                         // index 0 = rack 1
//   render(dt),                                  // composer render (bloom etc.)
//   setPreset(name: "overview"|"aisle"|"close", rackId?: number, smooth=true),
//   focusRack(id, smooth=true),
//   pick(clientX, clientY) -> { rackId, sensor?: { type: string, pos: "top"|"bottom" } } | null,
//   onResize(),
//   detail: 0..1                                 // level of detail from camera distance (1 = close)
// }
//
// RackView (produced by src/rack.js, one per rack) = {
//   id, face: +1|-1, group: THREE.Group (origin at floor centre, rotated by rackPos(id).rotY; in LOCAL space the front
//   faces +z, in WORLD space the front faces face*z, i.e. always toward the aisle at z = 0),
//   size: { w: 0.8, h: 2.0, d: 1.1 },
//   anchors: { top: Vector3, bottom: Vector3, front: Vector3, roof: Vector3 },  // local positions
//   setPower(0..1), setHeat(0..1), setStatus(status), setMuted(bool), setSelected(bool),
//   setDoorLock(0..1, trapped: bool), setBeacon(0..1, t), setFan(0..1, dt),
//   pucks: { [`${type}-${pos}`]: THREE.Mesh },   // clickable sensor pucks, userData = { rackId, type, pos }
//   setDetail(0..1)                              // fades labels and pucks in when close
// }
//
// EFFECT MODULE (src/effects/*.js):
//   export function create(scene, racks) -> { update(states: RackState[], dt, time), setVisible(bool), dispose() }
//   One module per effect. Never reads data files; only RackState. Fixed particle budget per rack.

export const ACTUATORS = ["alarm", "evac_light", "power_breaker", "sprinkler", "gas_pump", "door_lock", "hvac", "exhaust_fan"];
export const SENSOR_TYPES = ["temperature", "smoke", "co2", "oxygen", "gas_agent", "proximity", "humidity", "airflow", "pressure", "power"];
export const RACK = { w: 0.8, h: 2.0, d: 1.1, spacing: 1.7, count: 10 };
// Layout follows the Siemens model: ONE air corridor 1-2-3-...-10 (each rack exchanges air only with N-1 and N+1;
// racks 1 and 10 are the ends). Drawn as ONE straight row, rack 1 at the left (-x) to rack 10 at the right (+x),
// all facing the viewer (+z), with one walkway in front. Spacing, walkway and walls are decoration.
// Exits: one in each end wall (decoration: the simulator has no exits; people just leave their rack). Evacuation
// arrows point to the nearer exit: racks 1-5 left, 6-10 right.
export const ROW_Z = -0.6;                                      // rack centres
export const WALK_Z = ROW_Z + RACK.d / 2 + 0.75;                // walkway centre line in front of the row
export const ROW_HALF = (RACK.count - 1) / 2 * RACK.spacing;    // x of rack 10's centre (rack 1 at -ROW_HALF)
export const EXITS = [{ side: -1, x: -(ROW_HALF + 2.25), z: WALK_Z }, { side: 1, x: ROW_HALF + 2.25, z: WALK_Z }];
/** Which exit (-1 left, +1 right) is nearer to rack id. Decoration: only used for arrows and the walkway. */
export const exitSide = (id) => (id <= RACK.count / 2 ? -1 : 1);
/** World placement of rack id (1..10): { x, z, face, rotY }. One row, all facing +z (face = +1). */
export function rackPos(id) {
  return { x: (id - 1) * RACK.spacing - ROW_HALF, z: ROW_Z, face: 1, rotY: 0 };
}
/** Air-corridor neighbours of rack id in the Siemens model (N-1, N+1 within 1..10). */
export const corridorNeighbours = (id) => [id - 1, id + 1].filter((n) => n >= 1 && n <= RACK.count);
export const rackX = (id) => rackPos(id).x;

// What the simulator models (Siemens model, source read 28 Nov; our words, see docs/sim-model.md).
export const SIM = {
  // directional corridor: air moves N -> N+1 with weight 0.11, N+1 -> N with 0.06, plus symmetric diffusion 0.7;
  // every link touching a rack is multiplied by (1 + hvac) of that rack. Nothing skips a rack.
  link: { forward: 0.11, back: 0.06, diffusion: 0.7 },
  burning: ["ignition", "smouldering", "flaming", "flashover"],
  phaseFlame: { ignition: 0.15, smouldering: 0.3, flaming: 0.75, flashover: 1, suppressed: 0, burnt_out: 0 },
  suppress: { agent: 8, sprinkler: 0.5, o2: 12 },       // agent uses the LOWER of top/bottom
  occupancy: { dose: 0.05, present: 0.6 },
  fatalDose: 20, doseFromT: 60, instantT: 110, instantSmoke: 80,
  trappedNeighbourSmoke: 25,
  lockdown: { smoke: 25, temperature: 70 },             // room-wide: no new arrivals in any rack
  hardwareLossT: 80,                                     // loss = min(1, (T-80)/400) + sprinkler term, running max
};

/** Trapped rule: occupancy >= 0.6 AND (door locked OR both neighbours burning or smoke >= 25). End racks (1, 10)
 *  have only one neighbour, so only the door can trap them. neighbour(id) -> { burning: bool, smoke: number|null } */
export function trappedRule(id, occupancy, doorEffective, neighbour) {
  if (occupancy == null || occupancy < SIM.occupancy.present) return false;
  if (doorEffective >= 0.5) return true;
  if (id <= 1 || id >= RACK.count) return false;
  const bad = (n) => { const s = neighbour(n); return !!s && (s.burning || (s.smoke ?? 0) >= SIM.trappedNeighbourSmoke); };
  return bad(id - 1) && bad(id + 1);
}

// Sensor display bands. warn = the shield's early-hazard lines (shield/belief.py:14-15), danger = dose starts (60 °C)
// or the lethal limits (oxygen 14, gas_agent 10.5, smoke 50, co2 40000). Proximity >= 0.10 = someone
// may be there (shield/belief.py:9). Other types have no hazard meaning and are drawn neutral.
// Extra reference lines (drawn on the measure chart): temperature 60 dose starts, 80 hardware loss, 110 instant death;
// smoke 80 instant death.
export const BANDS = {
  temperature: { warn: 45, danger: 60, lines: [[80, "hardware loss"], [110, "instant death"]] },
  smoke: { warn: 5, danger: 50, lines: [[80, "instant death"]] }, co2: { warn: 5000, danger: 40000 },
  gas_agent: { warn: 1, danger: 10.5 }, oxygen: { warn: 19.5, danger: 14, low: true }, proximity: { presence: 0.10 },
};
/** "normal" | "warn" | "danger" | "presence" | "neutral" | "stale" | "missing" for one reading cell from data.js. */
export function band(type, cell) {
  if (!cell || cell.value == null) return cell && cell.quality && cell.quality !== "good" ? "stale" : "missing";
  if (cell.quality !== "good") return "stale";
  const b = BANDS[type], v = cell.value;
  if (!b) return "neutral";
  if (b.presence != null) return v >= b.presence ? "presence" : "normal";
  if (b.low) return v <= b.danger ? "danger" : v <= b.warn ? "warn" : "normal";
  return v >= b.danger ? "danger" : v >= b.warn ? "warn" : "normal";
}

// Palette: one meaning per colour. Healthy is muted; only abnormal things get colour.
export const COLOR = {
  bg: 0xeef1f5, floor: 0xe4e8ed, aisle: 0xd8dee5, rack: 0x262b33, rackEdge: 0x343b45,
  power: 0x22c55e,      // green LEDs, evac arrows
  fire: 0xff5a1f, ember: 0xffa53d,
  alarm: 0xe11d48,      // red: alarm beacon, blocked ghost
  shield: 0x0891b2,     // cyan: our layer (dome, repairs) - deeper cyan so it reads on a light background
  gas: 0x7fb3ff, water: 0x2f7de1, smoke: 0x4b5260, haze: 0x8b5cf6,
  text: 0x0f172a, dim: 0x64748b,
};
