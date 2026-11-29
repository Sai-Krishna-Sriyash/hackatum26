// Shared GPU particle pool on THREE.Points. Effects own the simulation (positions, velocities, life) on the CPU;
// this class only uploads attributes and draws soft round sprites. Fixed capacity: never grows at runtime.
import * as THREE from "three";

const VERT = /* glsl */`
  attribute float aSize; attribute float aAlpha; attribute vec3 aColor; attribute float aSoft;
  varying float vAlpha; varying vec3 vColor; varying float vSoft;
  uniform float uScale;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mv;
    gl_PointSize = aSize * uScale / max(0.001, -mv.z);
    vAlpha = aAlpha; vColor = aColor; vSoft = aSoft;
  }`;
const FRAG = /* glsl */`
  varying float vAlpha; varying vec3 vColor; varying float vSoft;
  void main() {
    vec2 c = gl_PointCoord - 0.5; float d = length(c) * 2.0;
    if (d > 1.0) discard;
    float a = pow(1.0 - d, mix(0.6, 2.2, vSoft));
    gl_FragColor = vec4(vColor, a * vAlpha);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`;

export class ParticlePool {
  /**
   * @param {number} capacity max particles
   * @param {{additive?: boolean, depthWrite?: boolean}} opts additive for fire/sparks/glow, normal for smoke/gas/water
   */
  constructor(capacity, { additive = false } = {}) {
    this.n = capacity;
    this.pos = new Float32Array(capacity * 3);
    this.size = new Float32Array(capacity);
    this.alpha = new Float32Array(capacity);
    this.color = new Float32Array(capacity * 3);
    this.soft = new Float32Array(capacity).fill(0.5);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(this.pos, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute("aSize", new THREE.BufferAttribute(this.size, 1).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute("aAlpha", new THREE.BufferAttribute(this.alpha, 1).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute("aColor", new THREE.BufferAttribute(this.color, 3).setUsage(THREE.DynamicDrawUsage));
    g.setAttribute("aSoft", new THREE.BufferAttribute(this.soft, 1).setUsage(THREE.DynamicDrawUsage));
    g.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 1, 0), 30);
    this.material = new THREE.ShaderMaterial({
      vertexShader: VERT, fragmentShader: FRAG, transparent: true, depthWrite: false,
      blending: additive ? THREE.AdditiveBlending : THREE.NormalBlending,
      uniforms: { uScale: { value: 600 } },
    });
    this.points = new THREE.Points(g, this.material);
    this.points.frustumCulled = false;
    this.points.renderOrder = additive ? 3 : 2;
  }
  /** Set particle i. size is in world-ish units (metres at 1 m distance x uScale). */
  set(i, x, y, z, size, alpha, r, g, b, soft = 0.5) {
    const j = i * 3;
    this.pos[j] = x; this.pos[j + 1] = y; this.pos[j + 2] = z;
    this.size[i] = size; this.alpha[i] = alpha; this.soft[i] = soft;
    this.color[j] = r; this.color[j + 1] = g; this.color[j + 2] = b;
  }
  hide(i) { this.alpha[i] = 0; this.size[i] = 0; }
  /** Call once per frame after setting particles. viewportHeight in px keeps sizes stable across resolutions. */
  commit(viewportHeight = 900) {
    this.material.uniforms.uScale.value = viewportHeight * 1.3; // = H / (2 tan(fov/2)) for the 42° camera: size is in metres
    const a = this.points.geometry.attributes;
    a.position.needsUpdate = a.aSize.needsUpdate = a.aAlpha.needsUpdate = a.aColor.needsUpdate = a.aSoft.needsUpdate = true;
  }
  dispose() { this.points.geometry.dispose(); this.material.dispose(); }
}

/** Small deterministic RNG so effects look the same on every replay of the same tick (no Math.random flicker in tests). */
export function rng(seed) {
  let s = seed >>> 0 || 1;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}
