/* The vehicle in 3D inside the pages (REQ-VEH-087…091, REQ-GEN-078/079): the vehicle type picker, the live twin and
   the livery of Vehicle → Layout, the pictures of the start screen, of recent projects and of report covers.
   The 3D engine is js/train3d.js (T3D); where WebGL is missing every place keeps its 2D drawing. */
"use strict";

let VTYPES = null;                      // the types of /api/vehicle/types (family, variant, text, typical layout)
async function vehicleTypes() {
  if (!VTYPES) VTYPES = await api("/api/vehicle/types", { project: S.project });
  return VTYPES;
}
const typeName = (key) => (T3D.TYPE_NAMES[key] ? T3D.TYPE_NAMES[key].join(" · ") : "Type not set");

/* vehicle_info-like cars from a bare layout (pictures of the type picker and of projects not loaded) */
function infoFromLayout(layout, motored = true) {
  return { cars: (layout.cars || []).map((c, i) => ({ index: i + 1, name: c.name, shared_next: !!c.shared_next, components: [],
    bogies: (c.bogies || []).map((n, k) => ({ id: `${i + 1}.${k + 1}`, axles: Array.from({ length: Number(n) }, (_, a) => ({ id: `${i + 1}.${k + 1}.${a + 1}`,
      motor: motored && (i === 0 || i === layout.cars.length - 1 || layout.cars.length === 1) ? "m" : null })) })) })) };
}

/* Pictures are kept while what they show does not change (REQ-GEN-078). */
const SHOTS = new Map();
async function shot(sp, w, h, opts = {}) {
  if (!T3D.supported()) return null;
  const key = JSON.stringify([sp, w, h, opts]);
  if (SHOTS.has(key)) return SHOTS.get(key);
  let ls = null;
  try { ls = opts.keep ? localStorage.getItem("t3d:" + hashStr(key)) : null; } catch (_) { ls = null; }
  if (ls) { SHOTS.set(key, ls); return ls; }
  const url = await T3D.snapshot(sp, w, h, opts);
  if (SHOTS.size > 60) SHOTS.delete(SHOTS.keys().next().value);
  SHOTS.set(key, url);
  if (opts.keep) try { localStorage.setItem("t3d:" + hashStr(key), url); } catch (_) { /* full: kept in memory only */ }
  return url;
}
function hashStr(s) { let h = 5381; for (let i = 0; i < s.length; i++) h = ((h << 5) + h + s.charCodeAt(i)) | 0; return (h >>> 0).toString(36); }

/* The picture of the vehicle of the open project as a PNG data URL (report covers, REQ-GEN-079); null without 3D. */
async function vehicleRender(w = 1400, h = 520) {
  if (!S.project || !T3D.supported()) return null;
  const info = await vehicleInfo();
  if (!info || !info.cars.length) return null;
  try { return await shot(T3D.spec(info, S.project.vehicle), w, h, { transparent: true }); } catch (_) { return null; }
}

/* ------------------------------------------------------------------ vehicle type picker (REQ-VEH-087) */
async function pickVehicleType(current, title = "Vehicle type", note = "") {
  let types;
  try { types = (await vehicleTypes()).types; } catch (e) { toast(e.message, true); return null; }
  return new Promise((res) => {
    const m = document.createElement("div");
    m.className = "modal-back";
    const fams = [...new Set(types.map((t) => t.family))];
    m.innerHTML = `<div class="modal type-dlg" role="dialog" aria-modal="true" aria-labelledby="typeTitle"><h2 id="typeTitle">${esc(title)}</h2>
      <div class="modal-body">${note ? `<p>${note}</p>` : '<p class="muted">The type gives the starting layout and the 3D shape of the vehicle. It can be changed later in Vehicle → Layout.</p>'}
      ${fams.map((f) => `<div class="type-fam">${esc(f)}</div><div class="type-grid">${types.filter((t) => t.family === f).map((t) => `
        <button type="button" class="type-card${t.key === current ? " on" : ""}" data-type="${esc(t.key)}"><span class="pic" data-pic="${esc(t.key)}">${trainThumb(thumbOfLayout(t.layout))}</span>
          <span class="txt"><b>${esc(t.variant)}</b><span>${esc(t.text)} · ${t.layout.cars.length} ${t.layout.cars.length === 1 ? "car" : "cars"}</span></span></button>`).join("")}</div>`).join("")}</div>
      <div class="row end"><button type="button" class="btn ghost" data-v="cancel">Cancel</button></div></div>`;
    const done = (v) => { m.remove(); res(v); };
    m.querySelectorAll("[data-type]").forEach((b) => b.onclick = () => done(b.dataset.type));
    m.querySelector('[data-v="cancel"]').onclick = () => done(null);
    m.addEventListener("keydown", (ev) => { if (ev.key === "Escape") done(null); });
    document.body.appendChild(m);
    (m.querySelector(".type-card.on") || m.querySelector(".type-card")).focus();
    if (T3D.supported()) {
      (async () => {
        for (const t of types) {
          const el = m.querySelector(`[data-pic="${t.key}"]`);
          if (!el || !m.isConnected) return;
          try {
            const sp = T3D.spec(infoFromLayout(t.layout), { type: t.key });
            const url = await shot(sp, 560, 236, { front: true, near: true, keep: true });
            if (url && el.isConnected) el.innerHTML = `<img src="${url}" alt="">`;
          } catch (_) { return; }
        }
      })();
    }
  });
}
const thumbOfLayout = (layout) => ({ axles: (layout.cars || []).map((c) => (c.bogies || []).map((n) => Array(Number(n)).fill(0))) });

/* Change the type of the open project (REQ-VEH-087/088): says first what it does; the layout is replaced only when
   asked; undo restores everything. */
async function changeVehicleType(note) {
  const v = S.project.vehicle;
  const key = await pickVehicleType(v.type, v.type ? "Change the vehicle type" : "Choose the vehicle type", note);
  if (!key || key === v.type) return;
  const t = (await vehicleTypes()).types.find((x) => x.key === key);
  const same = JSON.stringify((v.layout.cars || []).map((c) => [c.bogies, !!c.shared_next])) === JSON.stringify(t.layout.cars.map((c) => [c.bogies, !!c.shared_next]));
  let take = "keep";
  if (!same) {
    take = await modal(`${typeName(key)}`, `<p>The type changes the 3D shape of the vehicle and what the pages offer first. Your data (masses, architecture, modes, cases) is kept.</p>
      <p>Do you also want the typical layout of this type (<b>${t.layout.cars.length} ${t.layout.cars.length === 1 ? "car" : "cars"}</b>: ${esc(t.layout.cars.map((c) => c.bogies.length ? c.bogies.join("+") : "no bogie").join(" · "))})? It replaces the cars of the layout; the axle masses follow it. It can be undone.</p>`,
    [["cancel", "Cancel", "ghost"], ["keep", "Keep my layout"], ["layout", "Use the typical layout", "primary"]]);
    if (take === "cancel") return;
  }
  histNext(`vehicle type ${typeName(key)}`);
  v.type = key;
  if (take === "layout") { v.layout = clone(t.layout); syncAxles(v); markDirty("veh"); } else markDirty("veh.type");
  S.cache["veh.info"] && (S.cache["veh.info"].stale = true);
  refresh();
  toast(`Vehicle type: ${typeName(key)}`, "ok");
}

/* ------------------------------------------------------------------ Layout: the live twin (REQ-VEH-091) */
const TWIN = { el: null, view: null };
function layoutTwin(box, info, opts) {
  if (!T3D.supported()) { box.innerHTML = `<div class="t3d-none">3D is not available on this computer (no WebGL): the drawing is shown instead.</div>${trainSvg(info)}`; return; }
  if (!TWIN.el || !TWIN.view || TWIN.view.disposed) {
    TWIN.el = document.createElement("div");
    TWIN.view = T3D.viewer(TWIN.el, { onPick: opts.onPick });
    TWIN.first = true;
  } else TWIN.first = false;
  TWIN.el.classList.toggle("tall", !!S.ui.layoutTall);
  box.innerHTML = "";
  box.appendChild(TWIN.el);
  const sp = T3D.spec(info, S.project.vehicle, { mode: S.ui.layoutMode || "" });
  TWIN.view.ready.then(() => {
    TWIN.view.setSpec(sp, !TWIN.first && TWIN.key === sp.type + sp.cars.length).then(() => {
      TWIN.key = sp.type + sp.cars.length;
      if (S.ui.layoutExplode) TWIN.view.setExplode(true);
      if (S.ui.layoutCar >= 0) TWIN.view.select(S.ui.layoutCar);
    });
  }).catch((e) => { box.innerHTML = `<div class="t3d-none">${esc(e.message)}: the drawing is shown instead.</div>${trainSvg(info)}`; });
}

/* The bar of the side view: 3D | Drawing, mode shown, exploded, type. */
function layoutBar(info) {
  const v = S.project.vehicle, is3d = (S.ui.layoutView || "3d") === "3d";
  return `<div class="t3d-bar"><span class="seg" role="tablist"><button type="button" class="${is3d ? "on" : ""}" data-lv="3d" role="tab" aria-selected="${is3d}">3D</button><button type="button" class="${is3d ? "" : "on"}" data-lv="2d" role="tab" aria-selected="${!is3d}">Drawing</button></span>
    ${is3d ? `<label>Show mode <select id="lvMode">${[{ id: "", name: "Normal" }, ...(info.modes || []).filter((m) => (info.modes_off[m.id] || []).length)].map((m) => `<option value="${esc(m.id)}" ${String(S.ui.layoutMode || "") === String(m.id) ? "selected" : ""}>${esc(m.name)}${m.id ? ` (${info.modes_off[m.id].length} motors isolated)` : ""}</option>`).join("")}</select></label>
      <label><input type="checkbox" id="lvExplode" ${S.ui.layoutExplode ? "checked" : ""}> Exploded</label>
      <label><input type="checkbox" id="lvTall" ${S.ui.layoutTall ? "checked" : ""}> Larger</label>` : ""}
    <span class="grow"></span><span class="type-chip">${v.type ? `<b>${esc(typeName(v.type))}</b>` : '<span class="muted">Type not set</span>'}<button type="button" id="lvType">${v.type ? "Change…" : "Choose…"}</button></span></div>`;
}
function layoutBarWire(info) {
  document.querySelectorAll("[data-lv]").forEach((b) => b.onclick = () => { S.ui.layoutView = b.dataset.lv; refresh(); });
  if ($("lvMode")) $("lvMode").onchange = () => { S.ui.layoutMode = $("lvMode").value; refresh(); };
  if ($("lvExplode")) $("lvExplode").onchange = () => { S.ui.layoutExplode = $("lvExplode").checked; TWIN.view && TWIN.view.setExplode(S.ui.layoutExplode); };
  if ($("lvTall")) $("lvTall").onchange = () => { S.ui.layoutTall = $("lvTall").checked; TWIN.el && TWIN.el.classList.toggle("tall", S.ui.layoutTall); };
  $("lvType").onclick = () => changeVehicleType();
  void info;
}

/* ------------------------------------------------------------------ livery (REQ-VEH-090) */
function liveryCard() {
  const l = { ...T3D.LIVERY, ...(S.project.vehicle.livery || {}) };
  return `<div class="card"><div class="card-head"><span class="card-title">Colours of the vehicle</span>${helpBtn("Only for the 3D pictures (this page, the start screen, recent projects and report covers); no calculation uses them. «From a side photo» finds the colours of a picture of the side of the vehicle on this computer: nothing is sent anywhere and the photo is not kept.")}<span class="grow"></span>
      <button type="button" class="btn small" data-liv="photo">From a side photo…</button><button type="button" class="btn small ghost" data-liv="reset">Company colours</button></div>
    <div class="card-body"><div class="livery">${T3D.ZONES.map(([k, n]) => `<label>${esc(n)}<input type="color" data-livc="${k}" value="${esc(l[k])}" aria-label="${esc(n)} colour"></label>`).join("")}</div>
      <div class="livery-presets">${Object.entries(T3D.PRESETS).map(([n, p]) => `<button type="button" data-livp="${esc(n)}"><i>${["body", "stripe", "skirt"].map((k) => `<b style="background:${p[k]}"></b>`).join("")}</i>${esc(n)}</button>`).join("")}</div>
      <div id="photoRes"></div></div></div>`;
}
function liveryWire() {
  const v = S.project.vehicle;
  const set = (l, label) => {
    histNext(label);
    v.livery = { ...T3D.LIVERY, ...(v.livery || {}), ...l };
    markDirty("veh.livery");                         // only looks: no result goes stale
    document.querySelectorAll("[data-livc]").forEach((i) => { i.value = v.livery[i.dataset.livc]; });
    if (TWIN.view) TWIN.view.setLivery(v.livery);
  };
  document.querySelectorAll("[data-livc]").forEach((i) => {
    i.oninput = () => TWIN.view && TWIN.view.setLivery({ ...(v.livery || {}), [i.dataset.livc]: i.value });
    i.onchange = () => set({ [i.dataset.livc]: i.value }, "vehicle colour");
  });
  document.querySelectorAll("[data-livp]").forEach((b) => b.onclick = () => set(T3D.PRESETS[b.dataset.livp], `colours ${b.dataset.livp}`));
  document.querySelector('[data-liv="reset"]').onclick = () => { histNext("company colours"); v.livery = {}; markDirty("veh.livery"); if (TWIN.view) TWIN.view.setLivery({}); document.querySelectorAll("[data-livc]").forEach((i) => { i.value = T3D.LIVERY[i.dataset.livc]; }); };
  document.querySelector('[data-liv="photo"]').onclick = async () => {
    const f = await pickFile("image/png,image/jpeg,image/webp,image/bmp", true);
    if (!f) return;
    const img = new Image();
    img.onload = () => {
      let r;
      try { r = T3D.analysePhoto(img); } catch (e) { toast("The colours could not be found in this picture", true); return; }
      set(r.livery, "colours from a photo");
      const el = $("photoRes");
      if (el) el.innerHTML = `<div class="photo-res"><div class="ph"><img src="${img.src}" alt="Photo of the side of the vehicle"><div class="bx" style="top:${(r.box[0] * 100).toFixed(1)}%;height:${((r.box[1] - r.box[0]) * 100).toFixed(1)}%"></div></div>
        <div><div class="det">${T3D.ZONES.map(([k, n]) => `<span><i style="background:${r.livery[k]}"></i>${esc(n)}</span>`).join("")}</div>
        <p class="hint">Colours found in «${esc(f.name)}» (the dashed box is the vehicle). Correct any of them above. The photo is not kept.</p></div></div>`;
      toast("Colours taken from the photo", "ok");
    };
    img.onerror = () => toast("This picture could not be read", true);
    img.src = f.data;
  };
}

/* ------------------------------------------------------------------ start screen and recent projects (REQ-GEN-078) */
async function homeTrain3d(box, info) {
  if (!T3D.supported() || !info || !info.cars.length) return false;
  try {
    const url = await shot(T3D.spec(info, S.project.vehicle), 1100, 400, { transparent: true });
    if (!url || !box.isConnected) return false;
    box.innerHTML = `<img class="t3d-shot no-invert" src="${url}" alt="The vehicle of the project">`;
    return true;
  } catch (_) { return false; }
}
/* Welcome screen without images (REQ-GEN-082): the 3D picture of the last recent project's vehicle, or of a generic
   regional unit in the company livery when there is none; nothing (the gradient alone) without 3D. */
async function welcomeTrain3d(box, list) {
  if (!T3D.supported() || !box) return;
  const last = list.find((x) => x.thumb && Array.isArray(x.thumb.axles) && x.thumb.axles.length);
  const th = last ? last.thumb : { axles: [[[1, 1]], [[0, 0]], [[1, 1]]], type: "emu-single" };
  try {
    const url = await shot(T3D.specFromThumb(th), 1500, 560, { transparent: true, keep: true });
    if (!url || !box.isConnected || box.querySelector(".wl-photo")) return;
    box.innerHTML = `<img class="wl-train" src="${url}" alt="">`;
    if (last) box.insertAdjacentHTML("beforeend", `<span class="wl-cap">${esc(last.name)}</span>`);
  } catch (_) { /* the gradient alone */ }
}
async function recentThumbs3d(box, list) {
  if (!T3D.supported()) return;
  for (const x of list) {
    if (!x.thumb || !Array.isArray(x.thumb.axles) || !x.thumb.axles.length) continue;
    const btn = box.querySelector(`[data-recent="${CSS.escape(x.file)}"]`);
    const old = btn && btn.querySelector(".r-thumb");
    if (!old) continue;
    try {
      const url = await shot(T3D.specFromThumb(x.thumb), 276, 102, { front: true, near: true, keep: true, transparent: true });
      if (url && old.isConnected) old.outerHTML = `<img class="r-thumb shot no-invert" src="${url}" alt="">`;
    } catch (_) { return; }
  }
}

/* ------------------------------------------------------------------ Performance: 3D playback of a case (REQ-PERF-084)
   Only results already calculated are shown: the series of the case (time, distance, speed, limit, power, energy),
   its stops, the mode of the case (isolated motors), the winding temperature of Thermal when that case was run there,
   and another case of the same run to compare. */
const PB = { el: null, view: null, key: null, state: null };
function pbRun(d) {
  const s = d.series, line = d.case.line !== false;
  const P = (line ? s.P_line : s.P_sources || s.P_line).map((x) => Number(x) || 0);
  const x = s.x.map((k) => k * 1000), g = (s.grad || []).map((k) => Number(k) || 0), z = [0];
  for (let i = 1; i < x.length; i++) z.push(z[i - 1] + (g[i - 1] || 0) / 1000 * (x[i] - x[i - 1]));   // REQ-PERF-085: elevation
  return { t: s.t, x, v: s.v, vlim: s.vlim, P, E: s.E, Ft: s.F_trac, Fe: s.F_el, Ff: s.F_fric, line, grad: g, z };
}
function pbTemps(caseId) {
  /* REQ-PERF-084/090: the temperatures of Case analysis (calculated by themselves), or those of a full thermal run */
  const tc = typeof TEMP_CASE !== "undefined" && TEMP_CASE[caseId], th = S.cache["thermal.run"];
  const det = tc && tc.rev === S.rev && tc.motor ? { id: caseId, ...tc.motor } : th && !th.stale && th.data && th.data.detail;
  if (!det || det.id !== caseId || !det.series || !det.series.results || !det.series.results.winding) return null;
  return { t: det.series.t_min.map((m) => m * 60), T: det.series.results.winding };
}
/* REQ-PERF-101: the cell temperature of the traction battery in the case (Case analysis or a full battery thermal run) */
function pbBatTemps(caseId) {
  const tc = typeof TEMP_CASE !== "undefined" && TEMP_CASE[caseId], th = S.cache["thermal.battery"];
  const det = tc && tc.rev === S.rev && tc.battery ? tc.battery : th && !th.stale && th.data && th.data.detail;
  if (!det || !det.summary || det.summary.id !== caseId || !det.series || !det.series.T) return null;
  return { t: det.series.t_min.map((m) => m * 60), T: det.series.T, name: det.summary.battery };
}
/* REQ-PERF-086: the route and the part of it (m, along the route) that a case runs: «From»/«To» stations. */
function pbSpan(caseId) {
  const pc = perfCases().find((x) => x.id === caseId) || {}, tracks = S.project.performance.tracks || [];
  const tr = tracks.find((x) => x.id === pc.track) || (pc.track ? null : tracks[0]);
  if (!tr || !(tr.stops || []).length) return null;
  const st = tr.stops, pos = (name, dflt) => { const s = name ? st.find((x) => x[2] === "station" && String(x[1]) === String(name)) : null; return s ? Number(s[0]) : dflt; };
  return { track: tr.id, a: pos(pc.from_station, Number(st[0][0])), b: pos(pc.to_station, Number(st.at(-1)[0])) };
}
function pbCommon(id1, id2) {
  const s1 = pbSpan(id1), s2 = pbSpan(id2);
  if (!s1 || !s2 || s1.track !== s2.track) return null;
  const a = Math.max(s1.a, s2.a), b = Math.min(s1.b, s2.b);
  return b - a > 1 ? [a, b] : null;
}
/* A run cut to [a, b] (m), its time and energy counted from the start of the cut. */
function pbCrop(run, a, b) {
  let i0 = 0, i1 = run.x.length - 1;
  while (i0 < i1 && run.x[i0] < a - 0.5) i0++;
  while (i1 > i0 && run.x[i1] > b + 0.5) i1--;
  // standing at the start of the common part: start when the train leaves it
  while (i0 < i1 - 1 && run.x[i0 + 1] - run.x[i0] < 0.01) i0++;
  while (i1 > i0 + 1 && run.x[i1] - run.x[i1 - 1] < 0.01) i1--;          // and end at the arrival, without the dwell
  const cut = (arr) => (arr || []).slice(i0, i1 + 1), t0 = run.t[i0], e0 = (run.E || [])[i0] || 0;
  return { ...run, t: cut(run.t).map((v) => v - t0), x: cut(run.x), v: cut(run.v), vlim: cut(run.vlim), P: cut(run.P), E: cut(run.E).map((v) => v - e0),
    Ft: cut(run.Ft), Fe: cut(run.Fe), Ff: cut(run.Ff), grad: cut(run.grad), z: cut(run.z), t0 };
}
function perfPlaybackHtml(r) {
  const d = r.detail, others = r.cases.filter((c) => !c.error && c.id !== d.case.id);
  const ok = others.filter((c) => pbCommon(d.case.id, c.id));                     // REQ-PERF-086: same route, overlapping
  if (S.ui.pb && S.ui.pb.cmp && !ok.some((c) => c.id === S.ui.pb.cmp)) S.ui.pb.cmp = "";
  const temps = pbTemps(d.case.id) || pbBatTemps(d.case.id), u = S.ui.pb || (S.ui.pb = { speed: 10, flow: true, colour: "load", cmp: "", vscale: 5 });
  if (!u.vscale) u.vscale = 5;
  if (!T3D.supported()) return `<div class="card"><div class="card-head"><span class="card-title">3D playback</span></div><div class="t3d-none">3D is not available on this computer (no WebGL).</div></div>`;
  return `<div class="card" id="pbCard"><div class="card-head"><span class="card-title">3D playback</span>${helpBtn("The train of this project runs the case from its results: wheels at the speed, pantograph up, masts and stations passing. Particles show the energy: from the line to the motors in traction (blue), back to the line when braking electrically (green). Motors and traction batteries are coloured by their load, or by temperature (motor winding, battery cell) when the temperatures of this case have been calculated. Motors out of traction in the mode of the case are shown «isolated». «Compare with» runs another case on the next track. Nothing is calculated here.")}<span class="muted">${esc(d.case.mode)}${d.case.n_motors_traction < d.case.n_motors ? ` · ${d.case.n_motors - d.case.n_motors_traction} motors isolated` : ""}</span></div>
    <div class="card-body">
    ${S.ui.pbOpen === d.case.id ? `<div class="t3d-bar"><button type="button" class="btn small primary" id="pbPlay">Pause</button>
      <span class="seg">${[5, 10, 30].map((k) => `<button type="button" data-pbs="${k}" class="${u.speed === k ? "on" : ""}">×${k}</button>`).join("")}</span>
      <label><input type="checkbox" id="pbFlow" ${u.flow ? "checked" : ""}> Energy flow</label>
      <label>Colour <select id="pbCol"><option value="load">by load</option><option value="temp" ${temps ? "" : "disabled"} ${temps && u.colour === "temp" ? "selected" : ""}>by temperature${temps ? "" : " (calculate the temperatures of this case)"}</option></select></label>
      <label>Vertical scale <select id="pbVs">${[1, 5, 10].map((k) => `<option value="${k}" ${u.vscale === k ? "selected" : ""}>×${k}${k === 1 ? " (true)" : ""}</option>`).join("")}</select></label>
      <label>Compare with <select id="pbCmp"><option value="">${ok.length ? "—" : "no other case on this route"}</option>${ok.map((c) => `<option value="${esc(c.id)}" ${u.cmp === c.id ? "selected" : ""}>${esc(c.id)} · ${esc(c.name || "")}${c.range ? ` (${esc(c.range)})` : ""}</option>`).join("")}</select>${helpBtn("Only cases on the same route whose part of the route overlaps this one; both are shown on the common part only, starting together at its beginning.")}</label>
      <span class="grow"></span><span class="muted" id="pbCmpTxt"></span></div>
      <div id="pbBox"></div>
      <div class="pb-hud" id="pbHud"></div>
      <div class="pb-chart"><canvas id="pbChart" aria-label="Speed against distance; click to jump"></canvas></div>
      <div class="t3d-legend"><span><i style="background:#4FA3FF"></i>traction from the line</span><span><i style="background:#3DDC84"></i>electric braking back to the line</span><span><i style="background:#3E434B"></i>isolated motor</span><span><i style="background:#12866B"></i>traction battery</span><span><i style="background:#D92D20"></i>hot / high load</span></div>`
    : `<div class="row"><button type="button" class="btn primary" id="pbOpen">Play this case in 3D</button><span class="hint">The train of the vehicle runs the case from its results${temps ? ", with the temperatures of the motors and batteries" : ""}.</span></div>`}
    </div></div>`;
}
function perfPlaybackBind(r) {
  const d = r.detail;
  if ($("pbOpen")) { $("pbOpen").onclick = () => { S.ui.pbOpen = d.case.id; $("prCase").innerHTML = perfCaseHtml(r); perfCaseBind(); }; return; }
  if (!$("pbBox")) return;
  const u = S.ui.pb, temps = pbTemps(d.case.id), batTemps = pbBatTemps(d.case.id);
  if (u.colour === "temp" && !temps && !batTemps) u.colour = "load";
  const mount = async () => {
    const info = await vehicleInfo();
    if (!info || !$("pbBox")) return;
    let cmp = null;
    if (u.cmp) {
      try { const c2 = (await api("/api/perf/case", { project: S.project, id: u.cmp })).detail; cmp = { run: pbRun(c2), label: `${c2.case.id}`, d: c2 }; } catch (e) { toast(e.message, true); }
    }
    let run = pbRun(d);
    const common = cmp ? pbCommon(d.case.id, cmp.d.case.id) : null;
    if (cmp && common) { run = pbCrop(run, ...common); cmp.run = pbCrop(cmp.run, ...common); cmp.common = common; } else cmp = null;
    PB.run = run;
    const pc = perfCases().find((x) => x.id === d.case.id) || {};
    const key = JSON.stringify([d.case.id, u.cmp, S.rev, !!temps, !!batTemps]);
    if (PB.view && !PB.view.disposed && PB.key === key) { $("pbBox").appendChild(PB.el); pbWire(d, cmp); return; }
    if (PB.view && !PB.view.disposed) PB.view.dispose();
    PB.el = document.createElement("div"); PB.el.classList.add("tall");
    $("pbBox").appendChild(PB.el);
    PB.view = T3D.viewer(PB.el, { noHover: true, bg: 0xEEF1F5 });
    PB.key = key;
    await PB.view.setSpec(T3D.spec(info, S.project.vehicle, { mode: pc.mode || "" }));
    const full = pbRun(d);
    const stops = (d.stops || []).map((st) => ({ x: pbAt(full.t, full.x, st[0]), name: st[1], type: st[2] }))
      .filter((s) => s.x >= run.x[0] - 1 && s.x <= run.x.at(-1) + 1);
    PB.stops = stops;
    PB.state = T3D.playback(PB.view, { run, stops, temps, batTemps, profile: { x: run.x, z: run.z }, vscale: S.ui.pb.vscale, compare: cmp, label: d.case.id, onFrame: (S2, now) => pbFrame(d, run, cmp, S2, now) });
    pbWire(d, cmp);
  };
  mount();
}
function pbAt(ts, ys, t) { let i = 0; while (i < ts.length - 1 && ts[i + 1] <= t) i++; return ys[i]; }
function pbWire(d, cmp) {
  const st = PB.state, u = S.ui.pb;
  if (!st) return;
  st.speed = u.speed; st.flow = u.flow; st.colour = u.colour; st.vscale = u.vscale;
  $("pbVs").onchange = () => { u.vscale = st.vscale = Number($("pbVs").value); };
  $("pbPlay").textContent = st.playing ? "Pause" : "Play";
  $("pbPlay").onclick = () => { st.playing = !st.playing; $("pbPlay").textContent = st.playing ? "Pause" : "Play"; };
  document.querySelectorAll("[data-pbs]").forEach((b) => b.onclick = () => { u.speed = st.speed = Number(b.dataset.pbs); document.querySelectorAll("[data-pbs]").forEach((x) => x.classList.toggle("on", x === b)); });
  $("pbFlow").onchange = () => { u.flow = st.flow = $("pbFlow").checked; };
  $("pbCol").onchange = () => { u.colour = st.colour = $("pbCol").value; };
  $("pbCmp").onchange = () => { u.cmp = $("pbCmp").value; const c = S.cache["perf.results"]; $("prCase").innerHTML = perfCaseHtml(c.data); perfCaseBind(); };
  const cv = $("pbChart"), run = PB.run || pbRun(d);
  cv.onclick = (ev) => {
    const r = cv.getBoundingClientRect(), xm = run.x[0] + (run.x.at(-1) - run.x[0]) * ((ev.clientX - r.left - 40) / (r.width - 50));
    let i = 0; while (i < run.x.length - 1 && run.x[i] < xm) i++;
    st.t = run.t[i]; st.lastX = run.x[i];
  };
  if (cmp) {
    const dt = cmp.run.t.at(-1) - run.t.at(-1), dE = (cmp.run.E.at(-1) || 0) - (run.E.at(-1) || 0);
    $("pbCmpTxt").dataset.base = $("pbCmpTxt").textContent = `Common part ${fmt(cmp.common[0] / 1000, 2)}–${fmt(cmp.common[1] / 1000, 2)} km · ${cmp.d.case.id}: running time ${dt >= 0 ? "+" : "−"}${mmss(Math.abs(dt))}, net energy ${dE >= 0 ? "+" : "−"}${fmt(Math.abs(dE), 1)} kWh`;
  }
}
function pbFrame(d, run, cmp, st, now) {
  const hud = $("pbHud");
  if (!hud) return;
  const i = now.i, v = run.v[i], ft = Number(run.Ft[i] || 0), fe = Number(run.Fe[i] || 0), ff = Number(run.Ff[i] || 0);
  const phase = v < 0.5 ? "Stopped" : ft > 0.5 ? "Traction" : fe < -0.5 ? "Braking, regenerating" : ff > 0.5 ? "Braking, friction" : "Coasting";
  hud.innerHTML = `<div><span>Speed</span><b>${fmt(v, 0)} km/h</b></div><div><span>Phase</span><b style="font-family:inherit;font-size:13.5px">${phase}</b></div>
    <div><span>Distance · time</span><b>${fmt(run.x[i] / 1000, 2)} km · ${mmss(run.t[i])}</b></div><div><span>${run.line ? "Line power" : "Power of the sources"}</span><b>${fmt(now.P, 0)} kW</b></div>
    <div><span>Gradient · elevation</span><b>${(run.grad[i] || 0) > 0 ? "+" : ""}${fmt(run.grad[i] || 0, 1)} ‰ · ${fmt(run.z[i], 1)} m</b></div>
    <div><span>${st.colour === "temp" && st.temp != null ? "Winding" : "Net energy"}</span><b>${st.colour === "temp" && st.temp != null ? fmt(st.temp, 0) + " °C" : fmt(run.E[i], 1) + " kWh"}</b></div>`;
  if (cmp && st.cmp && $("pbCmpTxt")) {
    const dx = st.cmp.dx;
    $("pbCmpTxt").textContent = `${$("pbCmpTxt").dataset.base || ""} · now ${Math.abs(dx) < 5 ? "level" : `${fmt(Math.abs(dx), 0)} m ${dx > 0 ? "behind" : "ahead"}`}`;
  }
  pbChart(run, cmp, i, st);
}
function pbChart(run, cmp, i, st) {
  const cv = $("pbChart");
  if (!cv) return;
  const W = cv.clientWidth, H = cv.clientHeight, dpr = Math.min(devicePixelRatio || 1, 2);
  if (cv.width !== W * dpr) { cv.width = W * dpr; cv.height = H * dpr; }
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, W, H);
  const X0 = run.x[0] || 0, X = Math.max(1, run.x.at(-1) - X0), V = Math.max(10, ...run.vlim, ...run.v) * 1.08, L = 40, B = 16;
  const px = (x) => L + ((x - X0) / X) * (W - L - 10), py = (v) => H - B - (v / V) * (H - B - 6);
  g.font = "10px sans-serif"; g.fillStyle = "#57606A";
  g.fillText("km/h", 4, 12); g.textAlign = "end"; g.fillText(`${fmt(X0 / 1000, 1)}–${fmt((X0 + X) / 1000, 1)} km`, W - 10, 12); g.textAlign = "start"; g.fillText(String(Math.round(V)), 8, 26);
  g.strokeStyle = "#E1E5EA"; g.beginPath(); g.moveTo(L, H - B); g.lineTo(W - 10, H - B); g.stroke();
  const line = (xs, ys, col, dash, w) => { g.setLineDash(dash || []); g.strokeStyle = col; g.lineWidth = w; g.beginPath(); xs.forEach((x, k) => (k ? g.lineTo(px(x), py(ys[k])) : g.moveTo(px(x), py(ys[k])))); g.stroke(); g.setLineDash([]); };
  // REQ-PERF-085: elevation profile at the bottom, stops marked by name
  const zmin = Math.min(...run.z), zmax = Math.max(...run.z), zr = Math.max(1, zmax - zmin), pz = (z) => H - B - 2 - ((z - zmin) / zr) * (H - B) * 0.32;
  g.fillStyle = "rgba(140,149,159,.18)"; g.beginPath(); g.moveTo(px(run.x[0]), H - B);
  for (let k = 0; k < run.x.length; k += Math.max(1, Math.floor(run.x.length / 600))) g.lineTo(px(run.x[k]), pz(run.z[k]));
  g.lineTo(px(run.x.at(-1)), pz(run.z.at(-1))); g.lineTo(px(run.x.at(-1)), H - B); g.closePath(); g.fill();
  g.fillStyle = "#57606A"; g.fillText(`elevation ${fmt(zmin, 0)}…${fmt(zmax, 0)} m`, L + 4, H - B - 4);
  let lastLab = -1e9;
  (PB.stops || []).forEach((s) => {
    const sx = px(s.x), stn = !s.type || s.type === "station";
    g.strokeStyle = stn ? "#0B3F75" : "#D92D20"; g.globalAlpha = 0.5; g.beginPath(); g.moveTo(sx, H - B); g.lineTo(sx, H - B - 7); g.stroke(); g.globalAlpha = 1;
    if (stn && sx - lastLab > 70) { g.fillStyle = "#3B4250"; g.textAlign = "center"; g.fillText(s.name, Math.min(W - 40, Math.max(L + 20, sx)), H - 3); g.textAlign = "start"; lastLab = sx; }
  });
  line(run.x, run.vlim, "#8C959F", [5, 4], 1.2);
  if (cmp) line(cmp.run.x, cmp.run.v, "#6B7380", [3, 3], 1.4);
  line(run.x, run.v, getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() || "#0B3F75", null, 1.8);
  const cx = px(run.x[i]);
  g.strokeStyle = "#D92D20"; g.lineWidth = 1; g.beginPath(); g.moveTo(cx, 4); g.lineTo(cx, H - B); g.stroke();
  g.fillStyle = "#D92D20"; g.beginPath(); g.arc(cx, py(run.v[i]), 3.5, 0, 7); g.fill();
  if (cmp && st.cmp) { const j = st.cmp.i; g.fillStyle = "#6B7380"; g.beginPath(); g.arc(px(cmp.run.x[j]), py(cmp.run.v[j]), 3.5, 0, 7); g.fill(); }
}
