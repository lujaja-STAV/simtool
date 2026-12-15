/* 3D views of the vehicle (REQ-VEH-090/091, REQ-PERF-084, REQ-GEN-078…080).
   The train is built from the vehicle type and the layout: cars, bogies (own or shared with the next car), axles,
   motored axles (from the architecture), pantographs, and the livery. three.js is bundled in vendor/three3d.js and
   loaded the first time a 3D view is needed; without WebGL every view says so and the 2D drawing stays.
   Public API: T3D.load(), T3D.supported(), T3D.spec(info, vehicle, opts), T3D.viewer(el, opts), T3D.snapshot(spec, w, h),
   T3D.analysePhoto(img), T3D.LIVERY, T3D.PRESETS, T3D.ZONES, T3D.TYPE_NAMES. */
"use strict";

const T3D = (() => {
  let loading = null;
  function load() {
    if (window.THREE) return Promise.resolve(window.THREE);
    if (!loading) loading = new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = "vendor/three3d.js";
      s.onload = () => (window.THREE ? res(window.THREE) : rej(new Error("The 3D library did not load")));
      s.onerror = () => { loading = null; rej(new Error("The 3D library is missing")); };
      document.head.appendChild(s);
    });
    return loading;
  }
  let SUPPORTED = null;
  function supported() {
    if (SUPPORTED === null) {
      try { const c = document.createElement("canvas"); SUPPORTED = !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (_) { SUPPORTED = false; }
    }
    return SUPPORTED;
  }

  /* ---------------------------------------------------------------- vehicle types, shapes and livery */
  const TYPE_NAMES = {
    "loco-single": ["Locomotive", "Single cab"], "loco-double": ["Locomotive", "Double cab"], "loco-central": ["Locomotive", "Central cab"],
    "emu-metro": ["EMU", "Metro"], "emu-single": ["EMU", "Single-deck regional"], "emu-double": ["EMU", "Double-deck regional"],
    "lrv-tramtrain": ["LRV", "Tram-train"], "lrv-tram": ["LRV", "Low-floor tram"],
  };
  // body shape: floor and roof height, nose profile [roof start, control, knee x, knee y, base x, base y], glazing
  const SHAPES = {
    loco: { yb: 1.25, yt: 4.15, nose: [2.2, 0.7, 0.45, 2.85, 0.1, 2.0], glass: "cab", louvre: true, wr: 0.6, skirt: 1.45, cab: 18.5, mid: 18.5 },
    shunter: { yb: 1.3, yt: 4.2, glass: "cab", wr: 0.5, skirt: 1.45, cab: 15.5, mid: 15.5 },
    metro: { yb: 1.05, yt: 3.75, nose: [1.0, 0.35, 0.18, 2.9, 0.05, 1.6], band: [2.05, 3.05], stripe: [1.35, 1.5], wr: 0.42, skirt: 1.2, doorW: 0.7, cab: 18.5, mid: 17.5, doors: 4, w: 3.0 },
    regional: { yb: 1.05, yt: 3.95, nose: [3.4, 1.0, 0.32, 2.75, 0.05, 1.75], band: [2.42, 3.28], stripe: [1.42, 1.62], wr: 0.43, skirt: 1.24, doorW: 0.68, cab: 20.5, mid: 16.5, doors: 2 },
    double: { yb: 0.95, yt: 4.6, nose: [5.6, 1.5, 0.32, 2.75, 0.05, 1.75], ws: [2.62, 4.05], mask: 4.6, noseD: 2.7, band: [3.15, 3.95], band2: [1.45, 2.25], stripe: [2.33, 2.47], wr: 0.42, skirt: 1.12, doorW: 0.7, cab: 25.5, mid: 24.5, doors: 2 },
    tram: { yb: 0.75, yt: 3.7, nose: [1.6, 0.5, 0.2, 2.4, 0.0, 1.1], band: [1.55, 3.05], stripe: [1.2, 1.38], wr: 0.36, skirt: 0.95, doorW: 0.65, cab: 14.5, mid: 8.0, doors: 2, w: 2.65 },
    lowtram: { yb: 0.35, yt: 3.45, nose: [1.5, 0.45, 0.2, 2.2, 0.0, 0.8], band: [1.3, 2.85], stripe: [0.95, 1.12], wr: 0.3, skirt: 0.6, doorW: 0.65, cab: 8.5, mid: 6.0, doors: 1, w: 2.4 },
  };
  const TYPE_SHAPE = { "loco-single": "loco", "loco-double": "loco", "loco-central": "shunter", "emu-metro": "metro", "emu-single": "regional",
    "emu-double": "double", "lrv-tramtrain": "tram", "lrv-tram": "lowtram" };
  const TYPE_PANTO = { "loco-single": [0], "loco-double": [0], "emu-single": [1], "emu-double": [1], "lrv-tramtrain": [1], "lrv-tram": [2] };
  const LIVERY = { body: "#F7F8FA", glass: "#22303F", stripe: "#A8AD00", skirt: "#0B3F75", roof: "#E9ECEF", door: "#CCD3DC" };
  const PRESETS = {
    "Company": { ...LIVERY },
    "Regional red": { body: "#C8102E", glass: "#1B2129", stripe: "#F2F2F2", skirt: "#3A3F47", roof: "#B9BEC5", door: "#9E0C24" },
    "Night blue": { body: "#14315C", glass: "#0E141B", stripe: "#E8B21F", skirt: "#0B1A30", roof: "#9AA3AE", door: "#1C3F73" },
    "Metro green": { body: "#E9EDE8", glass: "#1F2A26", stripe: "#2E8B57", skirt: "#2E8B57", roof: "#D3D8D2", door: "#2E8B57" },
  };
  const ZONES = [["roof", "Roof"], ["body", "Body"], ["glass", "Windows"], ["stripe", "Stripe"], ["door", "Doors"], ["skirt", "Skirt"]];
  const C = { motor: 0x1A5FA8, accent: 0xA8AD00, trailer: 0x9AA3AE, ok: 0x12723C, bad: 0xB42318 };
  const GAP = 0.9;

  /* The type that fits a layout without a type (same rules as vehicle/types.py guess). */
  function guessType(cars) {
    const n = cars.length;
    if (cars.some((c) => c.shared_next)) return "emu-single";
    if (cars.some((c) => !(c.bogies || []).length)) return "lrv-tram";
    if (n === 1) return (cars[0].bogies || []).some((b) => (b.axles ? b.axles.length : b) >= 3) ? "loco-double" : "loco-single";
    if (n >= 4) return "emu-metro";
    if (cars.every((c) => (c.bogies || []).length === 1)) return "lrv-tramtrain";
    return "emu-single";
  }

  /* Description of the train to draw, from the vehicle information of the server (api.vehicle_info) and the
     project's vehicle: opts.mode = id of a mode whose isolated motors are shown switched off. */
  function spec(info, vehicle, opts = {}) {
    vehicle = vehicle || {};
    const icars = (info && info.cars) || [];
    const type = vehicle.type || (info && info.type) || guessType(icars.map((c, i) => ({ ...((vehicle.layout || {}).cars || [])[i], bogies: c.bogies })));
    const shapeKey = TYPE_SHAPE[type] || "regional", S = SHAPES[shapeKey];
    const off = new Set(((info && info.modes_off) || {})[opts.mode] || []);
    const n = icars.length;
    const anyPanto = icars.some((c) => (c.components || []).some((x) => /pantograph/i.test(x)));
    const loads = vehicle.load_cases || [];
    const axMass = (id) => { const a = (vehicle.axles || {})[id]; return a && a.mass_t ? Number(a.mass_t[loads[0]] || 0) : 0; };
    const cars = icars.map((c, i) => {
      const cab = shapeKey === "shunter" ? "center" : type === "loco-double" ? "both" : n === 1 ? "start" : i === 0 ? "start" : i === n - 1 ? "end" : null;
      const shared = !!c.shared_next && i < n - 1, sharedPrev = i > 0 && !!icars[i - 1].shared_next;
      const own = shared ? c.bogies.slice(0, -1) : c.bogies.slice();
      const isCab = !!cab;
      let len = isCab ? S.cab : S.mid;
      if (shapeKey === "lowtram" && !isCab) len = own.length ? 5.0 : 6.0;
      const at = own.map((b, k) => {
        const m = own.length;
        if (m === 1) return n === 1 ? 0.5 : i === 0 ? (shared ? 0.12 : 0.25) : i === n - 1 ? (sharedPrev ? 0.88 : 0.75) : 0.5;
        const a = shapeKey === "loco" ? 0.2 : shapeKey === "metro" ? 0.17 : 0.14;
        return a + (k * (1 - 2 * a)) / (m - 1);
      });
      const bog = (b, f) => ({ f, n: b.axles.length, id: b.id, mot: b.axles.some((a) => a.motor), off: b.axles.some((a) => a.motor) && b.axles.filter((a) => a.motor).every((a) => off.has(a.id)) });
      const axles = c.bogies.reduce((s, b) => s + b.axles.length, 0), motN = c.bogies.reduce((s, b) => s + b.axles.filter((a) => a.motor).length, 0);
      let mass = 0;
      c.bogies.forEach((b, k) => b.axles.forEach((a) => { mass += axMass(a.id) * (shared && k === c.bogies.length - 1 ? 0.5 : 1); }));
      if (i > 0 && icars[i - 1].shared_next) { const pb = icars[i - 1].bogies.at(-1); if (pb) pb.axles.forEach((a) => { mass += axMass(a.id) * 0.5; }); }
      let doors = S.doors || 0;
      if (shapeKey === "tram" && !isCab) doors = 1;
      if (shapeKey === "lowtram") doors = isCab || !own.length ? 1 : 0;
      const panto = anyPanto ? (c.components || []).some((x) => /pantograph/i.test(x)) : (TYPE_PANTO[type] || []).includes(i) && i < n;
      return { name: c.name, index: i, len, cab, shape: shapeKey, doors, panto, bat: (c.batteries || []).map((b) => ({ id: b.id, name: b.name })), bogies: own.map((b, k) => bog(b, at[k])),
        shared: shared ? bog(c.bogies.at(-1), 1) : null, mass, axles, motN, offN: c.bogies.reduce((s, b) => s + b.axles.filter((a) => off.has(a.id)).length, 0) };
    });
    return { type, shape: shapeKey, cars, w: S.w || (shapeKey === "loco" || shapeKey === "shunter" ? 2.95 : 2.85), shoes: type === "emu-metro" && !anyPanto,
      livery: { ...LIVERY, ...(vehicle.livery || {}) } };
  }

  /* The same from the thumbnail of a recent project (api._thumb: axles per car and bogie, 1 = motored). */
  function specFromThumb(th) {
    const cars = (th.axles || []).map((c, i) => ({ index: i + 1, name: (th.names || [])[i] || `Car ${i + 1}`, shared_next: !!(th.shared || [])[i],
      bogies: c.map((b, k) => ({ id: `${i + 1}.${k + 1}`, axles: b.map((m, a) => ({ id: `${i + 1}.${k + 1}.${a + 1}`, motor: m ? "m" : null })) })), components: [] }));
    return spec({ cars, type: th.type }, { type: th.type, livery: th.livery });
  }

  /* ---------------------------------------------------------------- scene building */
  function makeKit(THREE) {
    const std = (color, o = {}) => new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.1, ...o });
    const M = {
      steel: std(0x6B7380, { metalness: 0.7, roughness: 0.35 }), dark: std(0x2A313B, { roughness: 0.7 }), frame: std(0x5A6472, { roughness: 0.6 }),
      rail: std(0x8C939D, { metalness: 0.8, roughness: 0.3 }), sleeper: std(0xB9BEC6, { roughness: 0.9 }), ballast: std(0xD3D7DD, { roughness: 1 }),
      accent: std(C.accent, { roughness: 0.45 }), wire: std(0x3A414C), light: std(0xD5DAE0), trailer: std(C.trailer), iso: std(0x3E434B, { roughness: 0.8 }),
      bad: std(C.bad, { emissive: C.bad, emissiveIntensity: 0.6 }), ins: std(0xA8432B),
    };
    return { THREE, std, M };
  }

  function bodyMaterial(K, LU, o) {
    const { THREE } = K;
    const m = K.std(0xffffff, { roughness: 0.35, metalness: 0.15 });
    const v2 = (a) => new THREE.Vector2(...(a || [-99, -99]));
    const U = {
      uDoors: { value: o.doors.concat(Array(8).fill(-99)).slice(0, 8) }, uDoorW: { value: o.doorW || 0.68 }, uLen: { value: o.len },
      uCabA: { value: o.cabA ? 1 : 0 }, uCabB: { value: o.cabB ? 1 : 0 }, uBand: { value: v2(o.band) }, uBand2: { value: v2(o.band2) },
      uStripe: { value: v2(o.stripe) }, uSkirtY: { value: o.skirt }, uRoofY: { value: o.yt - 0.3 }, uRibbon: { value: o.ribbon ? 1 : 0 },
      uLouvre: { value: o.louvre ? 1 : 0 }, uWs: { value: v2(o.ws) }, uYB: { value: o.yb }, uAll: { value: o.allGlass ? 1 : 0 },
      uMask: { value: o.mask || 0 }, uNoseD: { value: o.noseD || 1.2 },
    };
    m.onBeforeCompile = (sh) => {
      Object.assign(sh.uniforms, U, LU);
      sh.vertexShader = sh.vertexShader.replace("#include <common>", "#include <common>\nvarying vec3 vLoc;")
        .replace("#include <begin_vertex>", "#include <begin_vertex>\nvLoc = position;");
      sh.fragmentShader = sh.fragmentShader.replace("#include <common>", `#include <common>
        varying vec3 vLoc; uniform float uDoors[8]; uniform float uDoorW, uLen, uCabA, uCabB, uSkirtY, uRoofY, uRibbon, uLouvre, uYB, uAll, uMask, uNoseD;
        uniform vec2 uBand, uBand2, uStripe, uWs; uniform vec3 uL_body, uL_glass, uL_stripe, uL_skirt, uL_roof, uL_door;
        float inR(float y, vec2 r) { return step(r.x, y) * step(y, r.y); }`)
        .replace("#include <color_fragment>", `#include <color_fragment>
          float y = vLoc.y;
          float dA = vLoc.x + uLen * 0.5, dB = uLen * 0.5 - vLoc.x;
          float nose = max(uCabA * step(dA, uNoseD), uCabB * step(dB, uNoseD));
          float cabSide = step(1.5, uNoseD) * max(uCabA * step(uNoseD + 0.25, dA) * step(dA, uNoseD + 1.3), uCabB * step(uNoseD + 0.25, dB) * step(dB, uNoseD + 1.3)) * inR(y, vec2(uWs.x + 0.1, uWs.y - 0.35));
          float nearCab = max(uCabA * step(dA, 2.6), uCabB * step(dB, 2.6));
          float cabZone = max(uCabA * step(dA, uMask), uCabB * step(dB, uMask));
          float glass = (inR(y, uBand) * max(uRibbon, nearCab) + inR(y, uBand2) * uRibbon) * (1.0 - cabZone) + nose * inR(y, uWs) + cabSide + uAll * inR(y, uBand);
          glass = min(glass, 1.0);
          float stripe = inR(y, uStripe);
          float door = 0.0;
          for (int i = 0; i < 8; i++) { door = max(door, step(abs(vLoc.x - uDoors[i]), uDoorW) * step(uYB + 0.1, y) * step(y, max(uBand.y, uBand2.y) + 0.12)); }
          float louv = uLouvre * (1.0 - nearCab) * inR(y, vec2(uRoofY - 1.25, uRoofY - 0.35)) * step(0.55, fract(vLoc.x / 0.32)) * step(2.0, min(dA, dB) - 1.2);
          vec3 col = uL_body;
          col = mix(col, uL_roof, smoothstep(uRoofY - 0.08, uRoofY + 0.08, y));
          col = mix(col, uL_stripe, stripe);
          col = mix(col, uL_body * 0.62, louv);
          col = mix(col, uL_door, door);
          col = mix(col, uL_glass, glass * (1.0 - door * 0.15));
          col = mix(col, uL_skirt, step(y, uSkirtY));
          diffuseColor.rgb = col;`)
        .replace("#include <roughnessmap_fragment>", `#include <roughnessmap_fragment>
          roughnessFactor = mix(0.32, 0.06, min(1.0, inR(vLoc.y, uBand) + inR(vLoc.y, uBand2)));`)
        .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>
          { float dA = vLoc.x + uLen * 0.5, dB = uLen * 0.5 - vLoc.x; float nose = max(uCabA * step(dA, 0.9), uCabB * step(dB, 0.9));
            float ly = uSkirtY + 0.25; totalEmissiveRadiance += vec3(1.0, 0.95, 0.8) * 1.2 * nose * step(ly, vLoc.y) * step(vLoc.y, ly + 0.18) * step(0.7, abs(vLoc.z)); }`);
    };
    return m;
  }

  function sideProfile(THREE, len, cabStart, cabEnd, yb, yt, nose) {
    const s = new THREE.Shape(), r = 0.35;
    const [top, ctrl, kx, ky, bx, by] = nose || [0, 0, 0, 0, 0, 0];
    s.moveTo(cabStart ? 0.6 : r, yb);
    s.lineTo(cabEnd ? len - 0.6 : len - r, yb);
    if (cabEnd) { s.quadraticCurveTo(len - bx, yb, len - bx, by); s.lineTo(len - kx, ky); s.quadraticCurveTo(len - ctrl, yt, len - top, yt); }
    else { s.quadraticCurveTo(len, yb, len, yb + r); s.lineTo(len, yt - r); s.quadraticCurveTo(len, yt, len - r, yt); }
    if (cabStart) { s.lineTo(top, yt); s.quadraticCurveTo(ctrl, yt, kx, ky); s.lineTo(bx, by); s.quadraticCurveTo(bx, yb, 0.6, yb); }
    else { s.lineTo(r, yt); s.quadraticCurveTo(0, yt, 0, yt - r); s.lineTo(0, yb + r); s.quadraticCurveTo(0, yb, r, yb); }
    return s;
  }
  function bodyMesh(K, LU, o) {
    const { THREE } = K, bev = 0.22;
    const g = new THREE.ExtrudeGeometry(sideProfile(THREE, o.len, o.cabA, o.cabB, o.yb, o.yt, o.nose),
      { depth: o.w - 2 * bev, bevelEnabled: true, bevelSize: bev, bevelThickness: bev, bevelSegments: 4, curveSegments: 14 });
    g.translate(-o.len / 2, 0, -(o.w - 2 * bev) / 2);
    const mesh = new THREE.Mesh(g, bodyMaterial(K, LU, o));
    mesh.castShadow = true; mesh.receiveShadow = true;
    return mesh;
  }
  function bogie(K, b, wr, shoes) {
    const { THREE, M, std } = K, axles = b.n, wb = axles >= 3 ? 4.0 : 2.5, g = new THREE.Group(), spin = [];
    const wheelGeo = new THREE.CylinderGeometry(wr, wr, 0.13, 24).rotateX(Math.PI / 2);
    const hubGeo = new THREE.CylinderGeometry(0.2, 0.2, 0.05, 16).rotateX(Math.PI / 2);
    const axleGeo = new THREE.CylinderGeometry(0.08, 0.08, 1.7, 10).rotateX(Math.PI / 2);
    const fy = wr + 0.3;
    const frame = new THREE.Mesh(new THREE.BoxGeometry(0.7, 0.3, 2.0), M.frame); frame.position.y = fy; frame.castShadow = true; g.add(frame);
    for (const z of [-1.0, 1.0]) {
      const sf = new THREE.Mesh(new THREE.BoxGeometry(wb + 1.5, 0.36, 0.18), M.frame); sf.position.set(0, fy - 0.08, z); sf.castShadow = true; g.add(sf);
      for (const sx of [-0.5, 0.5]) { const spr = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.2, 0.25, 12), M.dark); spr.position.set(sx, fy + 0.23, z); g.add(spr); }
    }
    if (shoes) for (const z of [-1.25, 1.25]) { const sh = new THREE.Mesh(new THREE.BoxGeometry(0.5, 0.1, 0.35), M.accent); sh.position.set(0, 0.2, z); g.add(sh); }
    const hubMat = b.mot && !b.off ? std(C.motor, { emissive: C.motor, emissiveIntensity: 0.35 }) : b.off ? M.iso : M.trailer;
    if (b.off) for (const z of [-1.12, 1.12]) for (const r of [0.5, -0.5]) { const x = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.12, 0.04), M.bad); x.position.set(0, wr + 0.45, z); x.rotation.z = r; g.add(x); }
    for (let a = 0; a < axles; a++) {
      const x = axles === 1 ? 0 : -wb / 2 + (a * wb) / (axles - 1);
      const ax = new THREE.Group(); ax.position.set(x, wr, 0);
      ax.add(new THREE.Mesh(axleGeo, M.steel));
      for (const z of [-0.72, 0.72]) {
        const w = new THREE.Mesh(wheelGeo, M.steel); w.position.z = z; w.castShadow = true; ax.add(w);
        const h = new THREE.Mesh(hubGeo, hubMat); h.position.z = z + Math.sign(z) * 0.08; ax.add(h);
        const tick = new THREE.Mesh(new THREE.BoxGeometry(0.06, wr * 0.65, 0.06), hubMat); tick.position.set(0, wr * 0.55, z + Math.sign(z) * 0.07); ax.add(tick);
      }
      g.add(ax); spin.push({ ax, wr });
      if (b.mot) {
        const motor = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 0.9, 20).rotateX(Math.PI / 2), hubMat);
        motor.position.set(x + (axles === 3 && a === 1 ? 0 : a < axles / 2 ? 0.66 : -0.66), wr + 0.05, 0.1); motor.castShadow = true; g.add(motor);
      }
    }
    return { g, spin, mat: b.mot && !b.off ? hubMat : null };
  }
  function pantograph(K) {
    const { THREE, M } = K, g = new THREE.Group(), bar = () => new THREE.Mesh(new THREE.BoxGeometry(1, 0.06, 0.06), M.wire);
    g.add(new THREE.Mesh(new THREE.BoxGeometry(2.0, 0.14, 1.3), M.dark));
    for (const z of [-0.5, 0.5]) { const ins = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.3, 10), M.ins); ins.position.set(0, -0.1, z); g.add(ins); }
    const lower = bar(), upper = bar(); g.add(lower, upper);
    const head = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.06, 1.95), M.wire); g.add(head);
    [-1, 1].forEach((sg) => { const h = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.06, 0.35), M.wire); h.position.z = sg * 1.1; h.rotation.x = sg * 0.5; head.add(h); });
    g.userData.parts = { lower, upper, head };
    return g;
  }
  function setPanto(THREE, p, h) {
    const { lower, upper, head } = p.userData.parts, top = 0.25 + (p.userData.reach || 1.8) * h;
    const A = new THREE.Vector2(-0.8, 0.1), H = new THREE.Vector2(0.1, top), Kn = new THREE.Vector2(0.9, 0.1 + 0.55 * (top - 0.1));
    const seg = (m, a, b) => { const d = b.clone().sub(a); m.scale.x = d.length(); m.position.set((a.x + b.x) / 2, (a.y + b.y) / 2, 0); m.rotation.z = Math.atan2(d.y, d.x); };
    seg(lower, A, Kn); seg(upper, Kn, H); head.position.set(H.x, H.y, 0);
  }

  /* The train of a spec as a group; returns the parts the views animate. The first car (first row of the layout)
     is on the right (REQ-VEH-099): the cars are laid out along −x, each body turned round (bodyGrp, half a turn). */
  function buildTrain(K, LU, sp) {
    const { THREE, M, std } = K;
    const train = new THREE.Group(), cars = [], spin = [], motorMats = [], convMats = [], pantos = [], gangways = [], bogies = [], bats = [];
    const n = sp.cars.length, W = sp.w;
    const total = sp.cars.reduce((a, c) => a + c.len, 0) + GAP * Math.max(0, n - 1);
    let x = -total / 2, yt = 0, wr = 0.43;
    sp.cars.forEach((car, i) => {
      const S = SHAPES[car.shape], len = car.len, cx = x + len / 2;
      yt = Math.max(yt, S.yt); wr = S.wr;
      const grp = new THREE.Group(); grp.position.x = -cx; train.add(grp);
      const bodyGrp = new THREE.Group(); bodyGrp.rotation.y = Math.PI; grp.add(bodyGrp);
      const doors = [];
      for (let d = 0; d < car.doors; d++) doors.push(-len / 2 + (len * (d + 1)) / (car.doors + 1) + (car.cab === "start" && car.doors <= 2 ? 1 : car.cab === "end" && car.doors <= 2 ? -1 : 0));
      const cabA = car.cab === "start" || car.cab === "both", cabB = car.cab === "end" || car.cab === "both";
      let body;
      if (car.shape === "shunter") {
        const hoodL = (len - 3.6) / 2, deck = new THREE.Mesh(new THREE.BoxGeometry(len, 0.35, 3.0), M.dark); deck.position.y = S.yb - 0.05; deck.castShadow = true; bodyGrp.add(deck);
        const base = { doors: [], yb: S.yb + 0.1, skirt: S.yb + 0.15, stripe: [S.yb + 0.25, S.yb + 0.45] };
        for (const sgn of [-1, 1]) {
          const hood = bodyMesh(K, LU, { ...base, len: hoodL, w: 2.2, yt: 3.35, louvre: true, cabA: false, cabB: false });
          hood.position.x = sgn * (1.8 + hoodL / 2); hood.userData.car = i; bodyGrp.add(hood);
          for (const z of [-1.4, 1.4]) { const rail = new THREE.Mesh(new THREE.BoxGeometry(hoodL - 0.4, 0.05, 0.05), M.steel); rail.position.set(sgn * (1.8 + hoodL / 2), S.yb + 1.0, z); bodyGrp.add(rail); }
        }
        const stack = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.16, 0.5, 12), M.dark); stack.position.set(1.8 + hoodL * 0.6, 3.55, 0); bodyGrp.add(stack);
        body = bodyMesh(K, LU, { ...base, len: 3.6, w: 2.95, yt: S.yt, band: [S.yt - 1.6, S.yt - 0.45], allGlass: true, cabA: false, cabB: false });
      } else {
        body = bodyMesh(K, LU, { len, w: W, yb: S.yb, yt: S.yt, nose: S.nose, cabA, cabB, doors, doorW: S.doorW, band: S.band, band2: S.band2, stripe: S.stripe,
          skirt: S.skirt, ribbon: S.glass !== "cab", louvre: S.louvre, ws: S.ws || (S.nose ? [S.nose[3] - 0.05, S.yt - 0.25] : null), mask: S.mask || 0, noseD: S.noseD || 1.2 });
        if (S.yb > 0.6) { const sk = new THREE.Mesh(new THREE.BoxGeometry(len * 0.55, 0.45, W - 0.5), M.dark); sk.position.y = S.yb - 0.2; sk.castShadow = true; bodyGrp.add(sk); }
      }
      body.userData.car = i; bodyGrp.add(body);
      let convX = 0;
      if (car.motN && car.shape !== "shunter") {
        const cm = std(C.accent, { emissive: C.accent, emissiveIntensity: 0.05 });
        convX = car.cab === "start" ? len * 0.12 : car.cab === "end" ? -len * 0.12 : 0;
        const roof = new THREE.Mesh(new THREE.BoxGeometry(Math.min(4.2, len * 0.4), 0.42, Math.min(1.9, W - 0.8)), cm);
        roof.position.set(convX, S.yt + 0.2, 0); roof.castShadow = true; bodyGrp.add(roof);
        if (S.yb > 0.6) { const conv = new THREE.Mesh(new THREE.BoxGeometry(Math.min(3.6, len * 0.3), 0.6, W - 0.7), cm); conv.position.set(0, S.yb - 0.28, 0); conv.castShadow = true; bodyGrp.add(conv); }
        convMats.push(cm);
      } else if (car.shape === "lowtram" || car.shape === "tram") {
        const ac = new THREE.Mesh(new THREE.BoxGeometry(Math.min(3, len * 0.5), 0.35, 1.6), M.light); ac.position.set(0, S.yt + 0.17, 0); ac.castShadow = true; bodyGrp.add(ac);
      }
      (car.bat || []).forEach((bt, k) => {                // REQ-PERF-101: a box per traction battery, roof or underfloor
        const bm = std(0x12866B, { emissive: 0x12866B, emissiveIntensity: 0.05 }), under = S.yb > 0.6;
        const bl = Math.min(2.6, len * 0.22), sgn = car.cab === "end" ? -1 : 1, bx = sgn * (len * (under ? 0.3 : 0.3) - k * (bl + 0.3));
        const box = new THREE.Mesh(new THREE.BoxGeometry(bl, under ? 0.55 : 0.5, Math.min(1.7, W - 0.9)), bm);
        box.position.set(bx, under ? S.yb - 0.28 : S.yt + 0.25, 0); box.castShadow = true; bodyGrp.add(box);
        bats.push({ mesh: box, mat: bm, id: bt.id, name: bt.name, car: i });
      });
      if (car.panto) {
        const lift = car.shape === "lowtram" ? 0.3 : 0, base = S.yt + 0.08 + lift;
        const add = (px, rot) => { const p = pantograph(K); p.position.set(px, base, 0); p.rotation.y = rot; p.userData.reach = 6.15 - base - 0.25; bodyGrp.add(p); setPanto(THREE, p, 0.15); pantos.push({ p, car: i, x: -(cx + px) }); };
        if (lift) { const ped = new THREE.Mesh(new THREE.BoxGeometry(2.2, 0.3, 1.5), M.light); ped.position.set(0, S.yt + 0.15, 0); bodyGrp.add(ped); }
        if (car.shape === "loco") { add(-len * 0.3, 0); add(len * 0.3, Math.PI); } else add(len > 10 ? -len * 0.22 : 0, 0);
      }
      const addBogie = (b, bx, a, bb) => {
        const r = bogie(K, b, S.wr, sp.shoes); r.g.position.x = -bx; train.add(r.g);
        bogies.push({ g: r.g, x0: -bx, a, b: bb, B: b, conv: -(cx + convX), car: i }); spin.push(...r.spin); if (r.mat) motorMats.push(r.mat);
      };
      car.bogies.forEach((b) => addBogie(b, cx - len / 2 + b.f * len, i, i));
      if (car.shared) addBogie(car.shared, cx + len / 2 + GAP / 2, i, i + 1);
      if (i < n - 1) {
        const gh = Math.min(2.5, S.yt - S.yb - 0.4);
        const gw = new THREE.Mesh(new THREE.BoxGeometry(GAP + 0.3, gh, Math.min(1.7, W - 0.6)), M.dark); gw.position.set(len / 2 + GAP / 2, S.yb + 0.2 + gh / 2, 0); bodyGrp.add(gw); gangways.push(gw);
      }
      cars.push({ grp, bodyGrp, body, x0: -cx, car, convX: -(cx + convX) });
      x += len + GAP;
    });
    return { train, cars, spin, motorMats, convMats, pantos, gangways, bogies, bats, total, yt, wr };
  }

  function liveryUniforms(THREE, l) {
    return Object.fromEntries(Object.keys(LIVERY).map((k) => ["uL_" + k, { value: new THREE.Color(l[k] || LIVERY[k]) }]));
  }
  function setLiveryU(LU, l) { Object.keys(LIVERY).forEach((k) => LU["uL_" + k].value.set(l[k] || LIVERY[k])); }

  function disposeTree(o) {
    o.traverse((n) => {
      if (n.geometry) n.geometry.dispose();
      if (n.material && !n.material.userData.shared) (Array.isArray(n.material) ? n.material : [n.material]).forEach((m) => m.dispose());
    });
  }

  function radialTex(THREE, inner, outer) {
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const g = c.getContext("2d"), r = g.createRadialGradient(128, 128, 0, 128, 128, 128);
    r.addColorStop(0, inner); r.addColorStop(1, outer); g.fillStyle = r; g.fillRect(0, 0, 256, 256);
    return new THREE.CanvasTexture(c);
  }

  /* Studio: lights, soft floor, shadow catcher and a straight track. */
  function makeStage(K, renderer, bg) {
    const { THREE, M } = K;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(bg);
    scene.fog = new THREE.Fog(bg, 90, 260);
    const pm = new THREE.PMREMGenerator(renderer);
    scene.environment = pm.fromScene(new THREE.RoomEnvironment(), 0.04).texture; pm.dispose();
    scene.environmentIntensity = 0.55;
    scene.add(new THREE.HemisphereLight(0xffffff, 0xd9dde3, 1.6));
    const sun = new THREE.DirectionalLight(0xffffff, 2.4);
    sun.position.set(30, 50, 25); sun.castShadow = true; sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { left: -60, right: 60, top: 30, bottom: -30, near: 1, far: 160 });
    sun.shadow.bias = -0.0004; scene.add(sun);
    const floor = new THREE.Mesh(new THREE.CircleGeometry(400, 48), new THREE.MeshBasicMaterial({ map: radialTex(THREE, "#e4e7ec", "#" + new THREE.Color(bg).getHexString()), toneMapped: false, fog: false }));
    floor.rotation.x = -Math.PI / 2; scene.add(floor);
    const catcher = new THREE.Mesh(new THREE.PlaneGeometry(400, 400), new THREE.ShadowMaterial({ opacity: 0.16 }));
    catcher.rotation.x = -Math.PI / 2; catcher.position.y = 0.01; catcher.receiveShadow = true; scene.add(catcher);
    const track = makeTrack(K, 260); scene.add(track.g);
    return { scene, floor, track, catcher };
  }

  /* A track that follows the elevation of the route (REQ-PERF-085): short segments of rails, ballast, third rail
     and contact wire placed and tilted at each frame; sleepers on the profile. update(x, h): h(X) = height (m) of the
     track at the route position X relative to the train at x. */
  function makeProfTrack(K, len, wire, third) {
    const { THREE, M } = K, g = new THREE.Group(), SEG = 4, N = Math.round(len / SEG), segs = [];
    const railG = new THREE.BoxGeometry(SEG + 0.05, 0.16, 0.08), balG = new THREE.BoxGeometry(SEG + 0.05, 0.1, 3.4);
    const thG = new THREE.BoxGeometry(SEG + 0.05, 0.12, 0.14), wG = new THREE.BoxGeometry(SEG + 0.05, 0.03, 0.03);
    for (let k = 0; k < N; k++) {
      const s = new THREE.Group(); s.userData.x = -len / 2 + (k + 0.5) * SEG;
      for (const z of [-0.75, 0.75]) { const r = new THREE.Mesh(railG, M.rail); r.position.set(0, 0.08, z); r.receiveShadow = true; s.add(r); }
      const b = new THREE.Mesh(balG, M.ballast); b.position.y = -0.04; b.receiveShadow = true; s.add(b);
      if (third) { const th = new THREE.Mesh(thG, M.rail); th.position.set(0, 0.16, 1.55); s.add(th); }
      if (wire) for (const y of [6.0, 6.9]) { const w = new THREE.Mesh(wG, M.wire); w.position.y = y; s.add(w); }
      g.add(s); segs.push(s);
    }
    const SL = 0.65, NS = Math.floor(len / SL);
    const sl = new THREE.InstancedMesh(new THREE.BoxGeometry(0.24, 0.1, 2.5), M.sleeper, NS); sl.receiveShadow = true; sl.frustumCulled = false; g.add(sl);
    const tmp = new THREE.Object3D();
    function update(x, h) {
      for (const s of segs) {
        const a = h(s.userData.x - SEG / 2), b = h(s.userData.x + SEG / 2);
        s.position.set(s.userData.x, (a + b) / 2, 0); s.rotation.z = Math.atan2(b - a, SEG);
      }
      const off = ((x % SL) + SL) % SL;
      for (let i = 0; i < NS; i++) {
        const xs = -len / 2 + i * SL - off, a = h(xs - 0.5), b = h(xs + 0.5);
        tmp.position.set(xs, (a + b) / 2 + 0.02, 0); tmp.rotation.z = Math.atan2(b - a, 1); tmp.updateMatrix(); sl.setMatrixAt(i, tmp.matrix);
      }
      sl.instanceMatrix.needsUpdate = true;
    }
    return { g, update };
  }

  /* A sign with a name (stations of the playback). */
  function signMesh(THREE, text) {
    const c = document.createElement("canvas"); c.width = 512; c.height = 96;
    const g = c.getContext("2d");
    g.fillStyle = "#0B3F75"; g.fillRect(0, 0, 512, 96); g.fillStyle = "#fff"; g.font = "600 44px sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
    let fs = 44; while (g.measureText(text).width > 480 && fs > 20) { fs -= 2; g.font = `600 ${fs}px sans-serif`; }
    g.fillText(text, 256, 50);
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
    return new THREE.Mesh(new THREE.PlaneGeometry(6.4, 1.2), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false, side: THREE.DoubleSide }));
  }
  function makeTrack(K, len) {
    const { THREE, M } = K, g = new THREE.Group();
    for (const z of [-0.75, 0.75]) { const r = new THREE.Mesh(new THREE.BoxGeometry(len, 0.16, 0.08), M.rail); r.position.set(0, 0.08, z); r.receiveShadow = true; g.add(r); }
    const third = new THREE.Mesh(new THREE.BoxGeometry(len, 0.12, 0.14), M.rail); third.position.set(0, 0.16, 1.55); third.visible = false; g.add(third);
    const ballast = new THREE.Mesh(new THREE.BoxGeometry(len, 0.1, 3.4), M.ballast); ballast.position.y = -0.04; ballast.receiveShadow = true; g.add(ballast);
    const SL = 0.65, N = Math.floor(len / SL);
    const sl = new THREE.InstancedMesh(new THREE.BoxGeometry(0.24, 0.1, 2.5), M.sleeper, N); sl.receiveShadow = true; g.add(sl);
    const tmp = new THREE.Object3D();
    const place = (off) => { for (let i = 0; i < N; i++) { tmp.position.set(-len / 2 + i * SL - (((off % SL) + SL) % SL), 0.02, 0); tmp.updateMatrix(); sl.setMatrixAt(i, tmp.matrix); } sl.instanceMatrix.needsUpdate = true; };
    place(0);
    return { g, place, third };
  }

  /* Three-quarter view that fits a length L (m) in the width of the view, whatever its shape. */
  function camHero(cam, L, target, y = 1.9, H = 4.6) {
    const dir = [0.42, 0.24, 0.875], n = Math.hypot(...dir), tv = Math.tan((cam.fov * Math.PI) / 360);
    const th = tv * Math.max(0.3, cam.aspect || 2);
    const d = Math.max((L * 0.62) / th + L * 0.22, (H * 0.75) / tv, 12);
    target.set(0, y, 0);
    cam.position.set((dir[0] / n) * d, y + (dir[1] / n) * d, (dir[2] / n) * d);
  }

  /* ---------------------------------------------------------------- one picture (start screen, recents, reports) */
  let SNAP = null;
  async function snapshot(sp, w, h, opts = {}) {
    const THREE = await load();
    if (!SNAP) {
      const r = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: true });
      r.shadowMap.enabled = true; r.toneMapping = THREE.ACESFilmicToneMapping; r.toneMappingExposure = 1.05;
      SNAP = { r, K: makeKit(THREE) };
    }
    const { r, K } = SNAP;
    r.setPixelRatio(1); r.setSize(w, h, false);
    const st = makeStage(K, r, opts.bg || 0xF4F5F7);
    if (opts.transparent) { st.scene.background = null; st.floor.visible = false; }
    const LU = liveryUniforms(THREE, sp.livery || LIVERY);
    const T = buildTrain(K, LU, sp); st.scene.add(T.train);
    st.track.third.visible = !!sp.shoes;
    const cam = new THREE.PerspectiveCamera(opts.fov || 30, w / h, 0.1, 800), tgt = new THREE.Vector3();
    if (opts.front) {
      const L = Math.min(T.total, 32), x0 = T.total / 2 - L / 2, d = Math.max(opts.near ? 15 : 22, L * (opts.zoom || 0.62));
      cam.position.set(x0 + L * 0.48 + d * 0.42, d * 0.27, d * 0.86); tgt.set(x0 + L * 0.16, 2.0, 0);   // the first car, on the right
    } else camHero(cam, T.total, tgt, 1.9, 4.6);
    cam.lookAt(tgt);
    r.render(st.scene, cam);
    const url = r.domElement.toDataURL("image/png");
    disposeTree(st.scene); st.scene.environment && st.scene.environment.dispose();
    return url;
  }

  /* ---------------------------------------------------------------- photo → livery (everything on this computer) */
  /* Colours of a side photo: background = colours on the borders; k-means (k = 8) on the vehicle; zones by height
     like the 3D body (roof, windows, body, stripe, skirt); the stripe is the colour that fills whole rows. */
  function analysePhoto(img) {
    const Wd = 220, Hd = Math.max(20, Math.round((img.height / img.width) * Wd));
    const cv = document.createElement("canvas"); cv.width = Wd; cv.height = Hd;
    const g = cv.getContext("2d", { willReadFrequently: true }); g.drawImage(img, 0, 0, Wd, Hd);
    const d = g.getImageData(0, 0, Wd, Hd).data, px = (x, y) => { const i = (y * Wd + x) * 4; return [d[i], d[i + 1], d[i + 2]]; };
    const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
    // background model: colours sampled on the borders
    const bg = [];
    for (let y = 0; y < Hd; y += 2) { bg.push(px(0, y), px(1, y), px(Wd - 1, y), px(Wd - 2, y)); }
    for (let x = 0; x < Wd; x += 2) { bg.push(px(x, 0), px(x, 1), px(x, Hd - 1)); }
    const bgC = kmeans(bg, 4, 8).centers;
    const isBg = (c) => bgC.some((b) => dist(c, b) < 38);
    // vehicle rows: rows where most pixels are not background
    const rowFg = [];
    for (let y = 0; y < Hd; y++) { let n = 0; for (let x = 0; x < Wd; x++) if (!isBg(px(x, y))) n++; rowFg.push(n / Wd); }
    let y0 = rowFg.findIndex((f) => f > 0.45), y1 = Hd - 1 - [...rowFg].reverse().findIndex((f) => f > 0.45);
    if (y0 < 0 || y1 <= y0) { y0 = Math.round(Hd * 0.2); y1 = Math.round(Hd * 0.85); }
    const fg = [], fgY = [];
    for (let y = y0; y <= y1; y++) for (let x = 0; x < Wd; x++) { const c = px(x, y); if (!isBg(c)) { fg.push(c); fgY.push((y - y0) / Math.max(1, y1 - y0)); } }
    const { centers, labels } = kmeans(fg, 8, 12);
    const zone = (a, b) => { const n = new Array(centers.length).fill(0); labels.forEach((l, i) => { if (fgY[i] >= a && fgY[i] < b) n[l]++; }); return n; };
    const top = (n, skip = []) => n.map((v, i) => [v, i]).filter(([, i]) => !skip.includes(i)).sort((a, b) => b[0] - a[0])[0][1];
    const lum = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    const all = zone(0, 1.01);
    const winBand = zone(0.18, 0.55);
    const glass = winBand.map((v, i) => [v, i]).filter(([v]) => v > 0.06 * winBand.reduce((a, b) => a + b, 0)).sort((a, b) => lum(centers[a[1]]) - lum(centers[b[1]]))[0]?.[1] ?? top(winBand);
    const body = top(zone(0.55, 0.85), [glass]);
    const roof = top(zone(0, 0.12), [glass]);
    const skirt = top(zone(0.88, 1.01));
    // stripe: the cluster that fills whole rows of the lower body (a band along the vehicle), not body, windows or skirt
    const rows = new Map();
    for (let i = 0; i < labels.length; i++) { const r = Math.round(fgY[i] * 200); if (!rows.has(r)) rows.set(r, new Array(centers.length).fill(0)); rows.get(r)[labels[i]]++; }
    const votes = new Array(centers.length).fill(0);
    for (const [r, n] of rows) {
      const yy = r / 200, tot = n.reduce((a2, b2) => a2 + b2, 0), j = top(n);
      if (yy > 0.12 && yy < 0.86 && j !== body && j !== glass && j !== skirt && n[j] > 0.55 * tot) votes[j]++;
    }
    let stripe = votes.some((v) => v > 0) ? top(votes) : -1;
    if (stripe < 0) {
      const cand = all.map((v, i) => [v, i]).filter(([v, i]) => i !== body && i !== glass && v > 0.02 * fg.length);
      stripe = cand.sort((x, y) => dist(centers[y[1]], centers[body]) * Math.sqrt(y[0]) - dist(centers[x[1]], centers[body]) * Math.sqrt(x[0]))[0]?.[1] ?? body;
    }
    const toHex = (c) => "#" + c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("");
    const bodyC = centers[body];
    return { box: [y0 / Hd, y1 / Hd], livery: { body: toHex(bodyC), glass: toHex(centers[glass]), stripe: toHex(centers[stripe]), skirt: toHex(centers[skirt]),
      roof: toHex(centers[roof]), door: toHex(bodyC.map((v) => v * 0.86)) } };
  }
  function kmeans(pts, k, iters) {
    let centers = [];
    // k-means++ start, deterministic
    centers.push(pts[Math.floor(pts.length / 2)]);
    while (centers.length < Math.min(k, pts.length)) {
      let best = 0, bi = 0;
      for (let i = 0; i < pts.length; i += 3) { const dmin = Math.min(...centers.map((c) => (c[0] - pts[i][0]) ** 2 + (c[1] - pts[i][1]) ** 2 + (c[2] - pts[i][2]) ** 2)); if (dmin > best) { best = dmin; bi = i; } }
      centers.push(pts[bi]);
    }
    const labels = new Array(pts.length).fill(0);
    for (let it = 0; it < iters; it++) {
      const sum = centers.map(() => [0, 0, 0, 0]);
      pts.forEach((p, i) => { let bd = Infinity, bl = 0; centers.forEach((c, j) => { const dd = (c[0] - p[0]) ** 2 + (c[1] - p[1]) ** 2 + (c[2] - p[2]) ** 2; if (dd < bd) { bd = dd; bl = j; } }); labels[i] = bl; const s2 = sum[bl]; s2[0] += p[0]; s2[1] += p[1]; s2[2] += p[2]; s2[3]++; });
      centers = sum.map((s2, j) => (s2[3] ? [s2[0] / s2[3], s2[1] / s2[3], s2[2] / s2[3]] : centers[j]));
    }
    return { centers, labels };
  }

  /* ---------------------------------------------------------------- interactive view */
  const VIEWS = new Set();
  // a view whose element has left the page (another page, another case) frees its WebGL context
  setInterval(() => VIEWS.forEach((v) => { if (v.el.isConnected) v.gone = 0; else if (++v.gone > 1) v.dispose(); }), 2500);
  function viewer(el, opts = {}) {
    const self = { el, ready: null, disposed: false, gone: 0 };
    el.classList.add("t3d", "no-invert");
    el.innerHTML = `<canvas class="t3d-canvas"></canvas><div class="t3d-tip" hidden></div><div class="t3d-labels"></div>`;
    const canvas = el.querySelector("canvas"), tip = el.querySelector(".t3d-tip"), labelBox = el.querySelector(".t3d-labels");
    self.ready = load().then((THREE) => {
      const K = makeKit(THREE);
      const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: false });
      renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.5));
      renderer.shadowMap.enabled = true; renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
      const st = makeStage(K, renderer, opts.bg || 0xF4F5F7);
      const camera = new THREE.PerspectiveCamera(32, 2, 0.1, 1000);
      const controls = new THREE.OrbitControls(camera, canvas);
      controls.enableDamping = true; controls.maxPolarAngle = Math.PI * 0.48; controls.minDistance = 8; controls.maxDistance = 180;
      controls.addEventListener("change", () => need());
      const LU = liveryUniforms(THREE, LIVERY);
      Object.assign(self, { THREE, K, renderer, st, camera, controls, LU, T: null, explode: 0, explodeT: 0, sel: -1, hover: -1, labels: [] });
      const ro = new ResizeObserver(() => { resize(); need(); }); ro.observe(el); self.ro = ro;
      resize();
      VIEWS.add(self);
      return self;
    });
    let raf = 0, last = performance.now(), anim = 0;
    function need() { if (!raf && !self.disposed) raf = requestAnimationFrame(frame); }
    self.need = need;
    function resize() {
      if (!self.renderer) return;
      const w = Math.max(10, el.clientWidth), h = Math.max(10, el.clientHeight);
      self.renderer.setSize(w, h, false); self.camera.aspect = w / h; self.camera.updateProjectionMatrix();
    }
    function frame(now) {
      raf = 0;
      if (!el.isConnected) { dispose(); return; }
      const dt = Math.min((now - last) / 1000, 0.05); last = now;
      let moving = false;
      if (Math.abs(self.explodeT - self.explode) > 0.002) { self.explode += (self.explodeT - self.explode) * Math.min(1, dt * 4); moving = true; } else self.explode = self.explodeT;
      if (self.T) layoutExplode();
      if (self.tick) moving = self.tick(dt) || moving;
      if (self.controls.update()) moving = true;
      self.renderer.render(self.st.scene, self.camera);
      placeLabels();
      if (moving || anim) need();
    }
    function layoutExplode() {
      const T = self.T, e = self.explode, n = T.cars.length;
      const off = (i) => (i - (n - 1) / 2) * 6 * e;
      T.cars.forEach((c, i) => { c.grp.position.x = c.x0 - off(i); c.bodyGrp.position.y = 3.8 * e; });   // car 1 on the right
      T.bogies.forEach((b) => { b.g.position.x = b.x0 - (off(b.a) + off(b.b)) / 2; });
      T.gangways.forEach((g) => { g.visible = e < 0.08; });
    }
    function placeLabels() {
      const T = self.T; if (!T) return;
      const show = self.explode > 0.6;
      labelBox.hidden = !show && !self.extraLabels;
      const w = el.clientWidth, h = el.clientHeight, v = new self.THREE.Vector3();
      self.labels.forEach((lb, i) => {
        const c = T.cars[i]; if (!c) return;
        lb.style.opacity = show ? (self.explode - 0.6) / 0.4 : 0;
        if (!show) return;
        v.set(c.grp.position.x, T.yt + 4.0 * self.explode + 1.2, 0).project(self.camera);
        lb.style.left = ((v.x + 1) / 2) * w + "px"; lb.style.top = ((1 - v.y) / 2) * h + "px";
      });
      if (self.placeExtra) self.placeExtra(v, w, h);
    }
    self.project = (x, y, z) => { const v = new self.THREE.Vector3(x, y, z).project(self.camera); return [((v.x + 1) / 2) * el.clientWidth, ((1 - v.y) / 2) * el.clientHeight, v.z < 1]; };
    function dispose() {
      if (self.disposed) return;
      self.disposed = true; VIEWS.delete(self);
      if (self.ro) self.ro.disconnect();
      if (self.st) disposeTree(self.st.scene);
      if (self.renderer) { self.renderer.dispose(); self.renderer.forceContextLoss(); }
      if (self.onDispose) self.onDispose();
    }
    self.dispose = dispose;
    self.animate = (on) => { anim = on ? 1 : 0; need(); };

    self.setSpec = async (sp, keepCam) => {
      await self.ready;
      if (self.disposed) return;
      const { THREE, K, st } = self;
      if (self.T) { st.scene.remove(self.T.train); disposeTree(self.T.train); }
      setLiveryU(self.LU, sp.livery || LIVERY);
      self.sp = sp;
      self.T = buildTrain(K, self.LU, sp); st.scene.add(self.T.train);
      st.track.third.visible = !!sp.shoes;
      labelBox.innerHTML = ""; self.labels = sp.cars.map((c) => {
        const d = document.createElement("div"); d.className = "t3d-label";
        d.innerHTML = `<b>${escH(c.name)}</b><span>${c.axles ? `${c.axles} axles` : "no running gear"}${c.motN ? ` · <em>${c.motN - c.offN} motored</em>` : ""}${c.offN ? ` · <i>${c.offN} isolated</i>` : ""}</span>`;
        labelBox.appendChild(d); return d;
      });
      if (!keepCam) { camHero(self.camera, self.T.total, self.controls.target); self.camera.lookAt(self.controls.target); }
      highlight();
      need();
    };
    self.setLivery = (l) => { if (!self.LU) return; setLiveryU(self.LU, { ...LIVERY, ...(l || {}) }); need(); };
    self.setExplode = (on) => {
      self.explodeT = on ? 1 : 0;
      if (self.T) {
        const L = self.T.total + 6 * (self.T.cars.length - 1);
        if (on) camHero(self.camera, L, self.controls.target, 3.2, 9);
        else camHero(self.camera, self.T.total, self.controls.target);
      }
      need();
    };
    function highlight() {
      if (!self.T) return;
      self.T.cars.forEach((c, k) => {
        const on = k === self.sel ? 0.22 : k === self.hover ? 0.12 : 0;
        c.body.material.emissive.setHex(on ? 0x0B3F75 : 0); c.body.material.emissiveIntensity = on;
      });
      need();
    }
    self.select = (i) => { self.sel = i; highlight(); };
    function pick(e) {
      if (!self.T) return -1;
      const r = canvas.getBoundingClientRect(), m = new self.THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      const ray = new self.THREE.Raycaster(); ray.setFromCamera(m, self.camera);
      const objs = []; self.T.cars.forEach((c) => c.bodyGrp.traverse((o) => { if (o.isMesh && o.userData.car !== undefined) objs.push(o); }));
      const hit = ray.intersectObjects(objs)[0];
      return hit ? hit.object.userData.car : -1;
    }
    canvas.addEventListener("pointermove", (e) => {
      if (opts.noHover || self.playing) return;
      const i = pick(e);
      if (i !== self.hover) { self.hover = i; highlight(); }
      if (i < 0) { tip.hidden = true; return; }
      const c = self.sp.cars[i];
      tip.innerHTML = `<b>${escH(c.name)}</b><div class="row"><span>Mass</span><b>${c.mass ? c.mass.toFixed(1) + " t" : "—"}</b></div>
        <div class="row"><span>Axles</span><b>${c.axles || "none"}</b></div><div class="row"><span>Motored axles</span><b>${c.motN}</b></div>
        ${c.offN ? `<div class="row bad"><span>Isolated in this mode</span><b>${c.offN}</b></div>` : ""}${c.shared ? '<div class="row"><span>Bogie</span><b>shared with the next car</b></div>' : ""}
        ${opts.onPick ? '<div class="hint">Click to select it</div>' : ""}`;
      const r = el.getBoundingClientRect();
      tip.style.left = Math.min(e.clientX - r.left + 16, r.width - 240) + "px"; tip.style.top = (e.clientY - r.top + 16) + "px"; tip.hidden = false;
    });
    canvas.addEventListener("pointerleave", () => { tip.hidden = true; if (self.hover >= 0) { self.hover = -1; highlight(); } });
    let down = null;
    canvas.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
    canvas.addEventListener("pointerup", (e) => {
      if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4 || !opts.onPick || self.playing) return;
      const i = pick(e); if (i >= 0) opts.onPick(i);
    });
    return self;
  }
  function escH(s) { return String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

  /* ---------------------------------------------------------------- playback of a case (REQ-PERF-084) */
  /* run: {t[], x[] (m), v[] (km/h), P[] (kW, + traction), vlim[]?}, stops: [{x, name}], temps: {t[], T[]} | null,
     compare: {run, label} | null; hud: callbacks to draw the numbers. */
  function playback(V, data) {
    const { THREE, K, st } = V, { M } = K;
    const run = data.run, T = V.T;
    V.playing = true;
    st.floor.visible = false;
    st.scene.fog.near = 60; st.scene.fog.far = 210;
    const world = new THREE.Group(); st.scene.add(world);
    const LEN = 260, MAST = 55, NM = 12, masts = [];
    for (let i = 0; i < NM; i++) {
      const g = new THREE.Group();
      const m = new THREE.Mesh(new THREE.BoxGeometry(0.25, 6.6, 0.25), M.wire); m.position.set(0, 3.3, -2.9); m.castShadow = true; g.add(m);
      const a = new THREE.Mesh(new THREE.BoxGeometry(0.1, 0.1, 2.6), M.wire); a.position.set(0, 6.0, -1.7); g.add(a); world.add(g); masts.push(g);
    }
    const hasLine = T.pantos.length > 0;
    if (!hasLine) masts.forEach((m) => { m.visible = false; });
    // REQ-PERF-085: the track follows the elevation of the route (gradients of the case), scaled by S.vscale
    st.track.g.visible = false; st.catcher.visible = false;
    const ptrack = makeProfTrack(K, LEN, hasLine, !!V.sp.shoes); st.scene.add(ptrack.g);
    const prof = data.profile || { x: [0, 1], z: [0, 0] };
    const zAt = (X) => {
      const xs = prof.x; if (X <= xs[0]) return prof.z[0]; if (X >= xs.at(-1)) return prof.z.at(-1);
      let lo = 0, hi = xs.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (xs[m] <= X) lo = m; else hi = m; }
      return prof.z[lo] + (prof.z[hi] - prof.z[lo]) * (X - xs[lo]) / Math.max(1e-9, xs[hi] - xs[lo]);
    };
    let xNow = run.x[0] || 0;
    const h = (rel) => (zAt(xNow + rel) - zAt(xNow)) * (V.pb ? V.pb.vscale : 1);
    const tilt = (o, rel, half = 3) => { const a = h(rel - half), b = h(rel + half); o.position.y = (a + b) / 2; o.rotation.z = Math.atan2(b - a, 2 * half); };
    const platL = Math.max(60, T.total + 30);
    const plat = K.std(0xCDD2D9, { roughness: 0.9 }), platforms = (data.stops || []).map((s) => {
      const p = new THREE.Group(); p.userData.at = s.x; world.add(p);
      if (s.type && s.type !== "station") {                  // traffic light, crossing…: a signal by the track
        const pole = new THREE.Mesh(new THREE.BoxGeometry(0.18, 4.2, 0.18), M.wire); pole.position.set(T.total / 2 + 4, 2.1, 2.3); p.add(pole);
        const head = new THREE.Mesh(new THREE.BoxGeometry(0.5, 1.1, 0.4), M.dark); head.position.set(T.total / 2 + 4, 4.4, 2.3); p.add(head);
        const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.16, 12, 8), new THREE.MeshBasicMaterial({ color: 0xFF3B30, toneMapped: false })); lamp.position.set(T.total / 2 + 4, 4.65, 2.52); p.add(lamp);
        return p;
      }
      const deck = new THREE.Mesh(new THREE.BoxGeometry(platL, 1.0, 4), plat); deck.position.set(0, 0.5, 3.9); deck.receiveShadow = true; deck.castShadow = true; p.add(deck);
      const edge = new THREE.Mesh(new THREE.BoxGeometry(platL, 0.04, 0.35), M.accent); edge.position.set(0, 1.02, 2.1); p.add(edge);
      const roof = new THREE.Mesh(new THREE.BoxGeometry(Math.min(40, platL * 0.6), 0.15, 3.2), K.std(0xffffff)); roof.position.set(0, 3.9, 4.1); roof.castShadow = true; p.add(roof);
      for (const px of [-platL * 0.3, platL * 0.3]) {
        const sign = signMesh(THREE, s.name || "Station"); sign.position.set(px, 3.0, 5.85); p.add(sign);
        for (const dx of [-2.9, 2.9]) { const post = new THREE.Mesh(new THREE.BoxGeometry(0.1, 2.0, 0.1), M.wire); post.position.set(px + dx, 1.9, 5.85); p.add(post); }
      }
      return p;
    });
    T.pantos.forEach((p) => setPanto(THREE, p.p, 1));
    // energy flow: particles from the pantograph (or the battery box) to the motors of each motored bogie
    const NP = 240, flowMat = new THREE.MeshBasicMaterial({ color: 0x4FA3FF, toneMapped: false, transparent: true, opacity: 0.95 });
    const flow = new THREE.InstancedMesh(new THREE.SphereGeometry(0.15, 8, 6), flowMat, NP); flow.frustumCulled = false; flow.visible = false; st.scene.add(flow);
    const paths = [];
    const side = V.sp.w / 2 + 0.25;
    T.bogies.forEach((b) => {
      if (!b.B.mot || b.B.off) return;
      const car = T.cars[b.a], S = SHAPES[car.car.shape], low = Math.max(0.55, S.yb - 0.2), roofY = S.yt + 0.45;
      let pts;
      if (hasLine) {
        const p = T.pantos[0];
        pts = [[p.x, 6.05, 0], [p.x, T.cars[p.car] ? SHAPES[T.cars[p.car].car.shape].yt + 0.35 : roofY, 0], [car.convX, roofY, 0], [car.convX, roofY, side], { j: true, p: [car.convX, low, side] }];
      } else pts = [[T.cars[0].x0 + T.cars[0].car.len * 0.15, low, side], [car.convX, low, side]];
      pts.push([b.x0, low, side], [b.x0, b.B.n ? T.wr + 0.2 : 0.6, side - 0.3]);
      const P = pts.map((q) => (Array.isArray(q) ? { p: q, j: false } : q));
      let L = 0; const acc = [0];
      for (let i = 1; i < P.length; i++) { L += P[i].j ? 1e-4 : Math.hypot(...P[i].p.map((v, k) => v - P[i - 1].p[k])); acc.push(L); }
      paths.push({ P, acc, L });
    });
    const tmpM = new THREE.Matrix4(), tmpV = new THREE.Vector3();
    // comparison: a second train on the next track
    let ghost = null, track2 = null, cmp = data.compare;
    if (cmp) {
      ghost = T.train.clone(true); ghost.position.z = -5.4; st.scene.add(ghost);
      track2 = makeProfTrack(K, LEN, false, false); track2.g.position.z = -5.4; st.scene.add(track2.g);
    }
    const Pmax = Math.max(1, ...run.P.map((p) => Math.abs(p)));
    const S = { t: 0, i: 0, speed: 10, playing: true, flow: true, colour: data.temps || data.batTemps ? "temp" : "load", lastX: run.x[0] || 0, vscale: data.vscale || 5 };
    V.pb = S;
    const at = (r, t) => { let lo = 0, hi = r.t.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (r.t[m] <= t) lo = m; else hi = m; } return lo; };
    function heatColor(u) { const c = new THREE.Color(), a = new THREE.Color(0x1A5FA8), m = new THREE.Color(0xF0A020), r = new THREE.Color(0xD92D20); u = Math.min(1, Math.max(0, u)); return u < 0.5 ? c.lerpColors(a, m, u * 2) : c.lerpColors(m, r, (u - 0.5) * 2); }
    const tempRange = data.temps ? [Math.min(...data.temps.T), Math.max(...data.temps.T)] : null;
    const batRange = data.batTemps ? [Math.min(...data.batTemps.T), Math.max(...data.batTemps.T)] : null;
    const batTags = data.batTemps ? T.bats.map((b) => { const d = document.createElement("div"); d.className = "t3d-tag"; V.el.querySelector(".t3d-labels").appendChild(d); return { d, b }; }) : [];
    const wp = new THREE.Vector3();
    // tags over the motored bogies and over the trains in a comparison
    const tags = T.bogies.filter((b) => b.B.mot).map((b) => { const d = document.createElement("div"); d.className = "t3d-tag" + (b.B.off ? " iso" : ""); V.el.querySelector(".t3d-labels").appendChild(d); return { d, b }; });
    const ab = cmp ? ["A", "B"].map((k) => { const d = document.createElement("div"); d.className = "t3d-tag ab " + k.toLowerCase(); d.textContent = k === "A" ? data.label || "This case" : cmp.label; V.el.querySelector(".t3d-labels").appendChild(d); return d; }) : [];
    V.extraLabels = true;
    const L0 = T.total;
    camHero(V.camera, L0 + (cmp ? 34 : 12), V.controls.target, 1.6, 6);
    if (cmp) { V.controls.target.z -= 2.7; V.camera.position.z -= 2.7; }
    V.tick = (dt) => {
      if (S.playing) S.t += dt * S.speed;
      const tEnd = run.t.at(-1);
      if (S.t >= tEnd) S.t = 0;
      const i = at(run, S.t); S.i = i;
      const x = run.x[i], v = run.v[i], P = run.P[i];
      const dx = x - S.lastX; S.lastX = x;
      T.spin.forEach((s) => { s.ax.rotation.z -= dx / s.wr; });
      xNow = x;
      ptrack.update(x, h);
      if (track2) track2.update(x, h);
      masts.forEach((m, k) => { m.position.x = ((((k * MAST - x) % (NM * MAST)) + NM * MAST * 2) % (NM * MAST)) - (NM * MAST) / 2; m.position.y = h(m.position.x); });
      platforms.forEach((p) => { p.position.x = p.userData.at - x; p.visible = Math.abs(p.position.x) < 300; if (p.visible) tilt(p, p.position.x, 20); });
      // each car and bogie sits on the track and tilts with it
      T.cars.forEach((c) => tilt(c.grp, c.x0, Math.max(2, c.car.len / 2 - 2)));
      T.bogies.forEach((b) => tilt(b.g, b.x0, 1.5));
      const u = Math.abs(P) / Pmax, regen = P < -1;
      let col = null;
      if (S.colour === "temp" && data.temps) {
        const k = at(data.temps, S.t), Tm = data.temps.T[k];
        col = heatColor((Tm - tempRange[0]) / Math.max(1, tempRange[1] - tempRange[0]));
        S.temp = Tm;
      }
      T.motorMats.forEach((m) => {
        if (col) { m.color.copy(col); m.emissive.copy(col); m.emissiveIntensity = 0.9; }
        else { m.color.setHex(C.motor); m.emissive.setHex(regen ? C.ok : C.motor); m.emissiveIntensity = 0.15 + 1.6 * u; }
      });
      T.convMats.forEach((m) => { m.emissiveIntensity = 0.05 + 0.5 * u; });
      let bcol = null;                                       // REQ-PERF-101: battery boxes by cell temperature
      if (S.colour === "temp" && data.batTemps) {
        const k = at(data.batTemps, S.t), Tb = data.batTemps.T[k];
        bcol = heatColor((Tb - batRange[0]) / Math.max(1, batRange[1] - batRange[0]));
        S.btemp = Tb;
      }
      T.bats.forEach((b) => {
        if (bcol) { b.mat.color.copy(bcol); b.mat.emissive.copy(bcol); b.mat.emissiveIntensity = 0.9; }
        else { b.mat.color.setHex(0x12866B); b.mat.emissive.setHex(0x12866B); b.mat.emissiveIntensity = 0.05 + 0.6 * u; }
      });
      // particles
      const on = S.flow && paths.length && Math.abs(P) > 0.02 * Pmax;
      flow.visible = !!on;
      if (on) {
        flowMat.color.setHex(P >= 0 ? 0x4FA3FF : 0x3DDC84);
        const active = Math.round(NP * (0.2 + 0.8 * u)), tt = performance.now() / 1000;
        for (let k = 0; k < NP; k++) {
          const fp = paths[k % paths.length];
          if (k >= active) { tmpM.makeScale(0, 0, 0); flow.setMatrixAt(k, tmpM); continue; }
          let q = (tt * (0.35 + 0.5 * u) + (k / NP) * 7) % 1; if (P < 0) q = 1 - q;
          const d = q * fp.L; let j = 1; while (j < fp.acc.length - 1 && fp.acc[j] < d) j++;
          const a = fp.P[j - 1].p, b = fp.P[j].p, f = fp.P[j].j ? 1 : (d - fp.acc[j - 1]) / Math.max(1e-6, fp.acc[j] - fp.acc[j - 1]);
          tmpV.set(a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, a[2] + (b[2] - a[2]) * f);
          tmpV.y += h(tmpV.x);
          const sc = 0.7 + 0.5 * Math.sin(k * 1.7 + tt * 6) ** 2; tmpM.makeScale(sc, sc, sc).setPosition(tmpV); flow.setMatrixAt(k, tmpM);
        }
        flow.instanceMatrix.needsUpdate = true;
      }
      let xb = null;
      if (ghost) { const jb = at(cmp.run, S.t); xb = cmp.run.x[jb]; ghost.position.x = xb - x; tilt(ghost, xb - x, L0 / 2); S.cmp = { dx: x - xb, i: jb }; }
      V.placeExtra = () => {
        const w = V.el.clientWidth;
        tags.forEach(({ d, b }) => {
          const show = S.colour === "temp" || b.B.off || S.colour === "load";
          d.hidden = !show; if (!show) return;
          d.textContent = b.B.off ? "isolated" : S.colour === "temp" && data.temps ? `${Math.round(S.temp)} °C` : `${Math.round(u * 100)} %`;
          if (!b.B.off) d.style.background = "#" + (col || new THREE.Color(regen ? C.ok : C.motor)).getHexString();
          const [px, py, vis] = V.project(b.g.position.x, b.g.position.y + T.wr + 1.0, 1.6); d.style.left = px + "px"; d.style.top = py + "px"; d.hidden = !vis || px < 0 || px > w;
        });
        batTags.forEach(({ d, b }) => {
          const show = S.colour === "temp" && bcol;
          d.hidden = !show; if (!show) return;
          d.textContent = `Battery ${Math.round(S.btemp)} °C`; d.style.background = "#" + bcol.getHexString();
          b.mesh.getWorldPosition(wp);
          const [px, py, vis] = V.project(wp.x, wp.y + 1.1, wp.z); d.style.left = px + "px"; d.style.top = py + "px"; d.hidden = !vis || px < 0 || px > w;
        });
        if (ab.length) {
          let p = V.project(L0 / 2 - 6, T.yt + 2.2, 0); ab[0].style.left = p[0] + "px"; ab[0].style.top = p[1] + "px";
          p = V.project(xb - x + L0 / 2 - 6, h(xb - x + L0 / 2 - 6) + T.yt + 2.2, -5.4); ab[1].style.left = p[0] + "px"; ab[1].style.top = p[1] + "px";
        }
      };
      S.z = zAt(x);
      if (data.onFrame) data.onFrame(S, { x, v, P, i });
      return true;
    };
    V.animate(true);
    return S;
  }

  return { load, supported, spec, specFromThumb, viewer, snapshot, playback, analysePhoto, LIVERY, PRESETS, ZONES, TYPE_NAMES, SHAPES, guessType };
})();
