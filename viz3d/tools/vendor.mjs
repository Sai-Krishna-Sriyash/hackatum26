// Copy the libraries the page uses into vendor/ so the demo works with no internet. Run: npm run vendor
import { cpSync, mkdirSync, rmSync } from "node:fs";
const out = "vendor";
rmSync(out, { recursive: true, force: true });
mkdirSync(`${out}/three/addons`, { recursive: true });
for (const f of ["three.module.js", "three.core.js"]) cpSync(`node_modules/three/build/${f}`, `${out}/three/${f}`);
const jsm = "node_modules/three/examples/jsm";
for (const d of ["postprocessing", "shaders", "geometries", "environments", "renderers", "math", "utils", "objects", "lines"])
  cpSync(`${jsm}/${d}`, `${out}/three/addons/${d}`, { recursive: true });
cpSync("node_modules/three/LICENSE", `${out}/three/LICENSE`);
mkdirSync(`${out}/camera-controls`, { recursive: true });
cpSync("node_modules/camera-controls/dist/camera-controls.module.js", `${out}/camera-controls/camera-controls.module.js`);
cpSync("node_modules/camera-controls/LICENSE", `${out}/camera-controls/LICENSE`);
console.log("vendored three + addons + camera-controls into vendor/");
