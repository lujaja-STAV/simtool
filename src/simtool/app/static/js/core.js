/* simtool — UI core: state, API, helpers, navigation and bound forms. */
"use strict";

const S = {
  info: null, lib: null, theme: null,
  project: null, filename: null, dirty: false,
  path: null, handle: null,   // the project's own file: a path (desktop/server) or a browser file handle (REQ-GEN-036)
  rev: 0, savedAt: null, saveKind: "", autoErr: null, saving: false, dialogOpen: false, opening: false, recoveryAt: null,
  route: "home",
  cache: {},            // results per page: {data, stale}
  ui: {},               // UI state per page (selections, etc.)
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const NUM = /^\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?\s*$/;
const fmt = (v, d = 1) => (v === null || v === undefined || Number.isNaN(Number(v))) ? "—" :
  Number(v).toLocaleString("en-GB", { minimumFractionDigits: d, maximumFractionDigits: d });
const clone = (o) => JSON.parse(JSON.stringify(o));
/* Own extensions of simtool files (REQ-GEN-044): what each dialog accepts (the .yaml of earlier versions too) and the
   extension of what is written. The type is always checked from the content by the server. */
const FT = { project: [".simtool", ".yaml", ".yml"], motor: [".simmot", ".yaml", ".yml"], battery: [".simbat", ".yaml", ".yml"],
  strategy: [".simsys", ".yaml", ".yml"], converter: [".simconv", ".yaml", ".yml"] };
const ftAccept = (k) => FT[k].join(",");
const ftName = (name, k) => String(name || (k === "project" ? "project" : k)).replace(/\.(ya?ml|simtool|simmot|simbat|simsys|simconv)$/i, "") + FT[k][0];

function qty(v) {             // "500 m", "4 mH" → SI number (approximate, for drawing)
  if (typeof v === "number") return v;
  const m = String(v ?? "").match(/^\s*([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*([a-zA-Zµ]*)/);
  if (!m) return NaN;
  const pre = { k: 1e3, M: 1e6, m: 1e-3, u: 1e-6, "µ": 1e-6, n: 1e-9 };
  const unit = m[2];
  if (!unit || unit === "m") return parseFloat(m[1]);
  const p = unit.length > 1 ? pre[unit[0]] : undefined;
  return parseFloat(m[1]) * (p ?? 1);
}

function scalar(raw, old) {
  if (raw === "") return old === undefined ? undefined : "";
  if (raw === "true" || raw === "false") return raw === "true";
  return NUM.test(raw) ? Number(raw) : raw;
}

/* ------------------------------------------------------------------ API */
/* Routes that make a report: the project they send carries the 3D picture of the vehicle for the cover and the
   title slide (REQ-GEN-079), drawn here; without 3D the report is as before. */
const RENDER_ROUTES = new Set(["/api/perf/pdf", "/api/perf/pptx", "/api/aux/pdf", "/api/sch/pdf", "/api/line/pdf",
  "/api/perf/revision_create", "/api/perf/revision_preview", "/api/thermal/pdf"]);
async function withRender(path, body) {
  const inner = path === "/api/job/start" && body && body.body ? body.body : body;
  const route = path === "/api/job/start" && body ? body.path : path;
  if (!RENDER_ROUTES.has(route) || !inner || !inner.project || typeof vehicleRender !== "function") return body;
  let png = null;
  try { png = await vehicleRender(1400, 520); } catch (_) { png = null; }
  if (!png) return body;
  const p2 = { ...inner, project: { ...inner.project, _render_png: png } };
  return inner === body ? p2 : { ...body, body: p2 };
}

async function api(path, body) {
  body = await withRender(path, body);
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).error || msg; } catch (_) { /* no body */ }
    throw new Error(msg);
  }
  return (r.headers.get("Content-Type") || "").includes("json") ? r.json() : r.blob();
}

/* Notices by kind (REQ-GEN-051): "info", "ok", "warn" or "error" (true = "error", false = "info"); a light card
   with a coloured mark and an icon, so the kind is seen at a glance. */
const NOTE_ICON = {
  info: '<path d="M12 16v-4M12 8h.01"/><circle cx="12" cy="12" r="9"/>',
  ok: '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.7 2.7L16 9.8"/>',
  warn: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
  error: '<circle cx="12" cy="12" r="9"/><path d="M15 9l-6 6M9 9l6 6"/>',
};
const noteKind = (k) => (k === true ? "error" : !k ? "info" : NOTE_ICON[k] ? k : "info");
const noteIcon = (k) => `<svg class="note-ic" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${NOTE_ICON[k]}</svg>`;

function toast(msg, kind = false, ms = 0, action = null) {      // action: { label, fn }, e.g. «Undo»
  const t = $("toast");
  let k = noteKind(kind);
  if (kind === false && /^(Saved|Loaded|Imported|Exported|Created)\b|\b(saved|loaded|imported|exported|created)$/.test(msg)) k = "ok";
  t.className = "toast note-" + k;
  t.innerHTML = `${noteIcon(k)}<span class="note-msg"></span>${action ? '<button type="button" class="btn small note-act"></button>' : ""}<button type="button" class="note-x" aria-label="Close">×</button>`;
  t.querySelector(".note-msg").textContent = msg;
  if (action) { const b = t.querySelector(".note-act"); b.textContent = action.label; b.onclick = () => { t.hidden = true; action.fn(); }; }
  t.querySelector(".note-x").onclick = () => { t.hidden = true; };
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { t.hidden = true; }, ms || (k === "error" ? 9000 : k === "warn" ? 7000 : 3500));
}

async function busy(text, fn) {
  $("busyText").textContent = text;
  $("busy").hidden = false;
  try { return await fn(); } catch (e) { toast(e.message, true); return null; } finally { $("busy").hidden = true; }
}

/* ------------------------------------------------------------------ long calculations (REQ-GEN-049)
   job(text, path, body) is used like api(path, body) for a calculation that can take long: it runs in the background
   on the server, a panel shows what it is doing, how far it is and the time left, with «Cancel»; the interface stays
   usable meanwhile. Cancelled: the result keeps what was finished (marked «cancelled») or, for a report or an export,
   nothing is written. At the end a short notice says what was calculated and how many items have errors. */
const JOBS = {};
/* The same task (text, route and data other than the project) is never started twice at once (REQ-GEN-075): a second
   call gets the result of the one already running. */
const JOB_SAME = {};
function job(text, path, body, opts = {}) {
  let key;
  try { key = text + "\u0000" + path + "\u0000" + JSON.stringify({ ...(body || {}), project: undefined, data: undefined }); } catch (_) { key = null; }
  if (key && JOB_SAME[key]) return JOB_SAME[key];
  const pr = jobRun(text, path, body, opts);
  if (key) { JOB_SAME[key] = pr; pr.finally(() => { delete JOB_SAME[key]; }).catch(() => {}); }
  return pr;
}

async function jobRun(text, path, body, opts = {}) {
  let id;
  if (!opts.quiet && typeof fvBeforeRun === "function") fvBeforeRun(path);     // REQ-GEN-062
  try { id = (await api("/api/job/start", { path, body, label: text })).id; } catch (e) { toast(e.message, true); return null; }
  JOBS[id] = { id, label: text, st: { done: 0, total: 0, text: "", elapsed_s: 0 } };
  jobsRender();
  try {
    for (;;) {
      await new Promise((r) => setTimeout(r, 350));
      let st;
      try { st = await api("/api/job/status", { id }); } catch (_) { continue; }
      JOBS[id].st = st;
      jobsRender();
      if (st.state === "running") continue;
      if (st.state === "error") {
        if (/^Cancelled/.test(st.error || "")) { toast(`${text.replace(/…$/, "")}: cancelled, nothing was written`); return null; }
        toast(st.error, true); return null;
      }
      if (st.cancelled && !(st.result && st.result.cancelled)) {     // a calculation without steps: its result is dropped
        toast(`${text.replace(/…$/, "")}: cancelled, nothing was changed`); return null;
      }
      let out = st.result;
      if (st.file) out = await api("/api/job/file", { id });
      if (!opts.quiet) jobNotice(text, st, out, opts);   // quiet: the page itself shows the result at once
      return out;
    }
  } finally { delete JOBS[id]; jobsRender(); setTimeout(renderHeader, 0); }   // the state dots of the tabs (REQ-GEN-060)
}

function jobsRender() {
  let d = $("jobs");
  if (!d) { d = document.createElement("div"); d.id = "jobs"; d.className = "jobs"; d.setAttribute("role", "status"); document.body.appendChild(d); }
  const list = Object.values(JOBS);
  d.hidden = !list.length;
  const t = (s) => s == null ? "" : s >= 60 ? `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, "0")} s` : `${Math.round(s)} s`;
  d.innerHTML = list.map(({ id, label, st }) => `<div class="job"><div class="job-head"><b>${esc(label.replace(/…$/, ""))}</b>
      <button type="button" class="btn small ghost" data-jobcancel="${id}" ${st.cancelled ? "disabled" : ""}>${st.cancelled ? "Cancelling…" : "Cancel"}</button></div>
    <div class="job-text">${esc(st.text || "Starting…")}</div>
    <div class="job-bar ${st.pct == null ? "busy" : ""}"><span style="width:${st.pct == null ? 100 : st.pct}%"></span></div>
    <div class="job-time muted">${st.pct != null ? `${Math.round(st.pct)} % · ` : ""}${t(st.elapsed_s)}${st.eta_s != null ? ` · about ${t(st.eta_s)} left` : ""}</div></div>`).join("");
  d.querySelectorAll("[data-jobcancel]").forEach((b) => b.onclick = () => { api("/api/job/cancel", { id: b.dataset.jobcancel }).catch(() => {}); b.disabled = true; b.textContent = "Cancelling…"; });
}

/* The notice at the end of a calculation: what was calculated, the items with errors, a link to see them. */
function jobNotice(text, st, out, opts) {
  const what = text.replace(/…$/, "");
  const rows = out && !(out instanceof Blob) ? (out.cases || out.results || out.rows || null) : null;
  const bad = Array.isArray(rows) ? rows.filter((r) => r && (r.error || r.pass === false)).length : 0;
  const n = Array.isArray(rows) ? rows.length : 0;
  const secs = `${Math.max(1, Math.round(st.elapsed_s))} s`, items = `${n} item${n === 1 ? "" : "s"}`;
  const msg = out && out.cancelled
    ? `${what}: cancelled after ${secs}; ${n ? `the ${items} already finished are kept` : "nothing was finished"}${bad ? ` (${bad} with errors or not passed)` : ""}`
    : `${what}: done in ${secs}${n ? ` · ${items}${bad ? `, ${bad} with errors or not passed` : ""}` : ""}${out && out.reused ? ` · ${out.run} simulated, ${out.reused} unchanged and reused` : ""}`;
  noticeShow(msg, bad ? "warn" : out && out.cancelled ? "info" : "ok", opts.route && S.route !== opts.route ? opts.route : null);
}

function noticeShow(msg, kind, route) {
  let n = $("notice");
  if (!n) { n = document.createElement("div"); n.id = "notice"; n.className = "notice"; n.setAttribute("role", "status"); document.body.appendChild(n); }
  const k = noteKind(kind === true ? "warn" : kind);
  n.className = "notice note-" + k;
  n.innerHTML = `${noteIcon(k)}<span class="note-msg">${esc(msg)}</span>${route ? `<button type="button" class="btn small" data-notice-go="${esc(route)}">Show</button>` : ""}<button type="button" class="note-x" data-notice-x aria-label="Close">×</button>`;
  n.hidden = false;
  n.querySelector("[data-notice-x]").onclick = () => { n.hidden = true; };
  const g = n.querySelector("[data-notice-go]");
  if (g) g.onclick = () => { n.hidden = true; go(g.dataset.noticeGo); };
  clearTimeout(noticeShow._t);
  noticeShow._t = setTimeout(() => { n.hidden = true; }, k === "warn" || k === "error" ? 15000 : 7000);
}

/* A PDF shown inside the application (REQ-PERF-069), with «Download» and the extra actions given:
   [[id, label, class, fn]]. */
function pdfViewer(blob, title, filename, actions = []) {
  const url = URL.createObjectURL(blob);
  const back = document.createElement("div");
  back.className = "pdfv-back";
  back.innerHTML = `<div class="pdfv" role="dialog" aria-modal="true" aria-label="${esc(title)}">
      <div class="pdfv-head"><b>${esc(title)}</b><span class="muted">${fmtBytes(blob.size)} · nothing has been stored</span><span class="grow"></span>
        <button type="button" class="btn" data-pv="dl">Download draft</button>${actions.map(([id, l, c]) => `<button type="button" class="btn ${c || ""}" data-pv="${esc(id)}">${esc(l)}</button>`).join("")}
        <button type="button" class="note-x" data-pv="close" aria-label="Close">×</button></div>
      <iframe class="pdfv-frame" src="${url}#view=FitH" title="${esc(title)}"></iframe></div>`;
  document.body.appendChild(back);
  const close = () => { back.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); document.removeEventListener("keydown", onKey, true); };
  const onKey = (ev) => { if (ev.key === "Escape") { ev.stopPropagation(); close(); } };
  document.addEventListener("keydown", onKey, true);
  back.addEventListener("click", (ev) => {
    if (ev.target === back) return close();
    const b = ev.target.closest("[data-pv]");
    if (!b) return;
    if (b.dataset.pv === "close") return close();
    if (b.dataset.pv === "dl") return download(blob, filename);
    const a = actions.find(([id]) => id === b.dataset.pv);
    if (a) { close(); a[3](); }
  });
}

function download(blob, name) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
}

function readFile(file, asBase64) {
  return new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(r.result);
    r.onerror = () => rej(new Error("The file could not be read"));
    if (asBase64) r.readAsDataURL(file); else r.readAsText(file);
  });
}

function pickRawFile(accept) {
  return new Promise((res) => {
    const inp = document.createElement("input");
    inp.type = "file";
    inp.accept = accept;
    inp.onchange = () => res(inp.files[0] || null);
    inp.click();
  });
}

/* Sends a file once as raw binary (no base64, no size limit), with upload progress 0…1. */
function uploadFile(url, file, onProgress) {
  return new Promise((res, rej) => {
    const x = new XMLHttpRequest();
    x.open("POST", url);
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.setRequestHeader("X-File-Name", encodeURIComponent(file.name));
    x.upload.onprogress = (e) => { if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total); };
    x.upload.onload = () => onProgress && onProgress(1);
    x.onload = () => {
      let j = null;
      try { j = JSON.parse(x.responseText); } catch (_) { /* not JSON */ }
      if (x.status >= 200 && x.status < 300 && j) res(j);
      else rej(new Error((j && j.error) || `The file could not be loaded (HTTP ${x.status})`));
    };
    x.onerror = () => rej(new Error(`The file «${file.name}» could not be sent to the application`));
    x.send(file);
  });
}

function fmtBytes(n) {
  const u = "bytes kB MB GB".split(" ");
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return i ? `${n.toFixed(1)} ${u[i]}` : `${n} ${u[i]}`;
}

/* A file dropped on the window (REQ-GEN-061) answers the next pickFile() instead of the file dialog. */
let PICK_DROPPED = null;
function pickFile(accept, asBase64) {
  if (PICK_DROPPED) {
    const f = PICK_DROPPED;
    PICK_DROPPED = null;
    return readFile(f, asBase64).then((data) => ({ name: f.name, data }));
  }
  return new Promise((res) => {
    const inp = document.createElement("input");
    inp.type = "file";
    inp.accept = accept;
    inp.onchange = async () => {
      const f = inp.files[0];
      if (!f) return res(null);
      res({ name: f.name, data: await readFile(f, asBase64) });
    };
    inp.click();
  });
}

/* ------------------------------------------------------------------ navigation */
const PAGES = {};   // route → {title, render(el), layout}

/* Modules of the start screen; inside a module its pages are tabs in the top bar (REQ-GEN-014). */
const MODULES = [
  { id: "vehicle", name: "Vehicle", long: "Vehicle and power architecture", text: "Layout, axle masses, motors, brakes, modes",
    pages: [["veh.layout", "Layout"], ["arch", "Power architecture"], ["veh.masses", "Axles and masses"], ["veh.modes", "Modes"], ["veh.energy", "Energy management"], ["veh.linevoltage", "Line voltage"]] },
  { id: "perf", name: "Performance", long: "Performance and route simulation", text: "Routes, batch of cases, energy, temperatures, PDF report",
    /* [route, label, hidden, tab]: pages with the same tab are its sub-tabs (REQ-GEN-083, REQ-PERF-087); Thermal is a tab (REQ-PERF-088) */
    pages: [["perf.static", "Requirements", false, "Static requirements"], ["perf.curves", "Effort curves", false, "Static requirements"],
      ["perf.stopping", "Stopping distances", false, "Static requirements"],
      ["perf.lines", "Routes", false, "Simulations"], ["perf.cases", "Simulation cases", false, "Simulations"], ["perf.results", "Summary", false, "Simulations"],
      ["perf.case", "Case analysis", false, "Simulations"], ["perf.compare", "Compare", false, "Simulations"], ["perf.report", "Report", false, "Simulations"],
      ["perf.sweep", "Sweeps"],
      ["thermal.run", "Settings", false, "Thermal"], ["thermal.profile", "External profile", false, "Thermal"], ["thermal.advanced", "Network parameters", true, "Thermal"]] },
  { id: "aux", later: true, name: "Auxiliaries", long: "Auxiliary balance", text: "Loads per converter, modes × cases",
    pages: [["aux.diagram", "Diagram"], ["aux.table", "Load table"], ["aux.modes", "Modes and cases"], ["aux.results", "Results"]] },
  { id: "harm", later: true, name: "Harmonics & EMC", long: "Harmonics, network and EMC", text: "DC network, spectra, requirement sets, FFT",
    pages: [["harm.network", "Network"], ["harm.vehicle", "Vehicle impedance"], ["harm.emc", "EMC requirements"], ["harm.meas", "Measurements"], ["harm.results", "Results"], ["harm.line", "Line Harmonics Report"]] },
  { id: "sch", later: true, name: "Schematics", long: "Schematics", text: "Device and wire lists, low-voltage DC network",
    pages: [["sch.import", "Import"], ["sch.complete", "Complete the network"], ["sch.view", "Network"], ["sch.warnings", "Warnings"], ["sch.data", "Data"], ["sch.settings", "Settings"], ["sch.loads", "Sources and loads"], ["sch.results", "Results"], ["sch.links", "Vehicle links"], ["sch.model", "Network model"]] },
  { id: "battery", later: true, name: "Battery", long: "Battery balance", text: "LV network and autonomy", hold: "On hold", pages: [["battery", "Battery balance"]] },
  { id: "settings", name: "Settings", long: "Settings", text: "Company theme, language and about", pages: [["settings", "Company theme"], ["settings.lang", "Language"], ["settings.chat", "Team chat"], ["about", "About"]], hidden: true },
];
const moduleOf = (route) => MODULES.find((m) => m.pages.some(([r]) => r === route));

/* Tabs and sub-tabs of a module (REQ-GEN-083): the pages that name the same tab are its sub-tabs. */
const tabOf = (p) => p[3] || p[1];
function moduleTabs(m) {
  const out = [];
  for (const p of m.pages) {
    let t = out.find((x) => x.name === tabOf(p));
    if (!t) out.push(t = { name: tabOf(p), pages: [] });
    t.pages.push(p);
  }
  return out;
}
const TAB_LAST = {};                              // tab → its sub-tab used last in this session
function tabRoute(m, t) {
  const last = TAB_LAST[m.id + "|" + t.name], vis = t.pages.filter((p) => !p[2]);
  return (last && t.pages.some((p) => p[0] === last) ? last : (vis[0] || t.pages[0])[0]);
}
function worstState(routes) {
  const sts = routes.map((r) => pageState(r)).filter(Boolean);
  const k = ["error", "stale", "ok"].find((x) => sts.some((y) => y.k === x));
  return k ? sts.find((y) => y.k === k) : null;
}

/* Modules of later versions (REQ-GEN-042): inhibited unless «Show modules in development» is on (this computer). */
function devModules() { try { return localStorage.getItem("simtool.devModules") === "on"; } catch (_) { return false; } }
const moduleOpen = (m) => !!m && (!m.later || devModules());

function page(route, def) { PAGES[route] = def; }

/* One folded/unfolded state of the guide for the whole application, kept on this computer (REQ-GEN-081): changing
   page or tab never opens it; it is open only the very first time simtool is used, until the user folds it.
   «? Guide» or View → «Show the guide» unfolds it again, on every page, until it is folded (replaces REQ-GEN-055). */
function guideOpen() {
  try { return (localStorage.getItem("simtool.guide") || "open") === "open"; } catch (_) { return false; }
}
function setGuide(open) {
  try { localStorage.setItem("simtool.guide", open ? "open" : "closed"); } catch (_) { /* no storage */ }
}

function renderGuide() {
  const g = (typeof GUIDES !== "undefined" && GUIDES[S.ui.thFam === "battery" && S.route === "thermal.profile" && GUIDES["thermal.battery"] ? "thermal.battery" : S.route]) || null;
  const box = $("guide");
  const split = typeof splitPrefs === "function" && splitPrefs().open && S.project && S.route !== "welcome";   // REQ-GEN-066
  document.body.classList.toggle("has-guide", !!g && guideOpen() && !split);
  if (!g || !guideOpen() || split) { box.hidden = true; box.innerHTML = ""; return; }
  box.hidden = false;
  box.innerHTML = `<div class="guide-head"><span class="guide-icon" aria-hidden="true"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 16v-4M12 8h.01"/></svg></span>
      <b>Guide</b><span class="grow"></span><button type="button" class="icon-btn" id="guideClose" aria-label="Hide the guide">×</button></div>
    <p>${g.intro}</p>
    ${g.steps ? `<ol class="guide-steps">${g.steps.map(([t, x], i) => `<li><span class="n">${i + 1}</span><span><b>${esc(t)}</b><br>${x}</span></li>`).join("")}</ol>` : ""}
    ${g.needs || g.produces ? `<div class="guide-box">${g.needs ? `<b>Needs</b> · ${g.needs}<br>` : ""}${g.produces ? `<b>Produces</b> · ${g.produces}` : ""}</div>` : ""}
    ${g.more ? `<details class="guide-more"><summary>How it works</summary><p>${g.more}</p></details>` : ""}
    <details class="guide-more"><summary>Working faster</summary>${GUIDE_COMMON.map(([t, x]) => `<p><b>${esc(t)}</b> · ${x}</p>`).join("")}</details>`;
  $("guideClose").onclick = () => { setGuide(false); renderGuide(); renderHeader(); };
}

function go(route) {
  editClose();
  if (!PAGES[route]) route = "home";
  const mod = moduleOf(route);
  if (mod && !moduleOpen(mod)) route = "home";       // inhibited in this version (REQ-GEN-042)
  if (!S.project) route = "welcome";          // no project chosen yet: the welcome screen (REQ-GEN-039)
  const moved = S.route !== route;            // a new page slides in (REQ-GEN-069); a refresh of the same page does not
  S.route = route;
  renderHeader();
  const p = PAGES[route];
  /* a fresh container at each display (REQ-GEN-075): handlers a page added to it before never fire twice */
  const old = $("page"), el = old.cloneNode(false);
  old.replaceWith(el);
  el.className = "page " + (p.layout || "") + (route === "home" ? " home" : "") + (route === "welcome" ? " welcome" : "");
  el.innerHTML = "";
  hideHelp();
  try {
    p.render(el);
  } catch (e) {                                // a page that fails to draw says so (REQ-GEN-072)
    console.error(e);
    el.innerHTML = pageFailed(route, e);
  }
  if (moved) { el.classList.remove("pg-enter"); void el.offsetWidth; el.classList.add("pg-enter"); }
  renderGuide();
  el.scrollTop = 0;
  window.scrollTo(0, 0);
  try {
    localStorage.setItem("simtool.route", route);
    if (CALC_PAGES[route] || (mod && !mod.hidden)) localStorage.setItem("simtool.last", route);   // «Continue» on the start screen
  } catch (_) { /* no storage */ }
}

function refresh() { go(S.route); }

/* What failed when a page could not be drawn, or a script error happened (REQ-GEN-072): never a blank window. */
function errWhere(e) {
  const st = String((e && e.stack) || "").split("\n").find((l) => /\.js:\d+/.test(l)) || "";
  const m = st.match(/([\w.-]+\.js):(\d+)/);
  return m ? `${m[1]} line ${m[2]}` : "";
}
function pageFailed(route, e) {
  const msg = (e && e.message) || String(e), where = errWhere(e);
  return `<div class="card" style="max-width:760px;margin:40px auto"><div class="card-head"><span class="card-title">This page could not be shown</span></div>
    <div class="card-body"><div class="banner error"><b>${esc(msg)}</b>${where ? `<br><span class="mono">${esc(where)} · page ${esc(route)}</span>` : ""}</div>
    <p class="hint">Your project is not affected. Send this message to the developers of simtool.</p>
    ${route !== "home" && route !== "welcome" ? '<p><button type="button" class="btn primary" data-route="home" style="width:auto">Go to the start screen</button></p>' : ""}</div></div>`;
}
window.addEventListener("error", (ev) => {
  if (!ev.error && !ev.message) return;
  const where = errWhere(ev.error) || (ev.filename ? `${ev.filename.split("/").pop()} line ${ev.lineno}` : "");
  try { toast(`Error of the application: ${ev.message}${where ? ` (${where})` : ""}`, "error"); } catch (_) { /* before the shell exists */ }
});
window.addEventListener("unhandledrejection", (ev) => {
  const e = ev.reason;
  if (!(e instanceof TypeError || e instanceof ReferenceError || e instanceof SyntaxError)) return;   // programming errors only
  try { toast(`Error of the application: ${e.message}${errWhere(e) ? ` (${errWhere(e)})` : ""}`, "error"); } catch (_) { /* before the shell exists */ }
});

/* ------------------------------------------------------------------ project */
function setProject(p, filename, path = null, handle = null) {
  clearTimeout(S.autoT);
  S.project = p;
  S.filename = filename || "project.simtool";
  S.path = path || null;
  S.handle = handle || null;
  S.dirty = false;
  S.rev = 0;
  S.savedAt = null;
  S.autoErr = null;
  S.recoveryAt = null;
  S.cache = {};
  S.ui = {};
  histReset();                                   // the steps of the previous project are not kept (REQ-GEN-047)
  // History of the changes (REQ-GEN-063): what was opened is the base of the first entry; a new project has none
  const opened = path || handle || ((p && p.history) || []).length ? JSON.stringify(p) : null;
  S.chg = { base: opened, saved: opened, session: null };
  if (S.route === "welcome") S.route = "home";   // a project was chosen on the welcome screen: go to Home
  renderHeader();
  refresh();
}

/* «Close project»: back to the welcome screen to choose another one (REQ-GEN-039). */
function closeProject() {
  if (!confirmDiscard()) return;
  clearTimeout(S.autoT);
  Object.assign(S, { project: null, filename: null, path: null, handle: null, dirty: false, rev: 0, savedAt: null, autoErr: null, recoveryAt: null, cache: {}, ui: {} });
  histReset();
  go("welcome");
}

function showNotes(notes, okMsg) {
  if (notes && notes.length) toast("Project converted from an earlier simtool version: " + notes.join(" "), false, 15000);
  else if (okMsg) toast(okMsg);
}

/* ------------------------------------------------------------------ undo and redo (REQ-GEN-047)
   Every change of the project is a step: the state before it is kept (as text) with a short description of what
   changed and the page where it was made. A burst of changes of the same field (typing) is one step. Undo and redo
   never write files; they change the project like any edit, so it is marked as changed and the results go out of
   date. Opening or closing a project clears the steps. */
const HIST = { past: [], future: [], base: null, t: 0, lab: "", next: null, applying: false, max: 100 };

function histReset() {
  HIST.past = []; HIST.future = []; HIST.next = null; HIST.lab = ""; HIST.t = 0;
  HIST.base = S.project ? JSON.stringify(S.project) : null;
}

/* The description of the next step, given by the action that makes it (e.g. «delete Motor 2»). */
function histNext(label) { HIST.next = label; }

function pageLabel(route = S.route) {
  for (const m of MODULES) for (const p of m.pages) if (p[0] === route) return `${m.name} → ${p[3] ? `${p[3]} › ${p[1]}` : p[1]}`;
  return (PAGES[route] && PAGES[route].title) || route;
}

function histFieldLabel() {
  const a = document.activeElement;
  if (!a || a === document.body) return "";
  const lab = a.getAttribute("aria-label") || (a.closest("label") && (a.closest("label").querySelector("span") || {}).textContent) || "";
  return lab.replace(/\s*\?\s*$/, "").replace(/\s+/g, " ").trim().slice(0, 60);
}

function histCommit() {
  if (!S.project || HIST.applying || HIST.base === null) return;
  const cur = JSON.stringify(S.project);
  if (cur === HIST.base) { HIST.next = null; return; }
  const field = histFieldLabel();
  const lab = HIST.next || (field ? `change «${field}»` : `change in ${pageLabel()}`);
  HIST.next = null;
  const now = Date.now();
  if (HIST.past.length && !HIST.future.length && lab === HIST.lab && now - HIST.t < 1500 && field) {
    HIST.base = cur; HIST.t = now; return;                 // the same field again at once: one step (typing)
  }
  HIST.past.push({ json: HIST.base, label: lab, route: S.route });
  if (HIST.past.length > HIST.max) HIST.past.shift();
  HIST.future = []; HIST.base = cur; HIST.t = now; HIST.lab = lab;
}

function histApply(entry, other, verb) {
  if (typeof editClose === "function") editClose();
  other.push({ json: HIST.base, label: entry.label, route: entry.route });
  HIST.applying = true;
  try {
    const keep = S.project && S.project.history;           // the history of the changes is not undone (REQ-GEN-063)
    S.project = JSON.parse(entry.json);
    if (keep) S.project.history = keep;
    HIST.base = JSON.stringify(S.project);
    markDirty("");                                         // marked as changed, results out of date, shared with Claude
  } finally { HIST.applying = false; }
  HIST.lab = ""; HIST.t = 0;
  const sc = ($("page") || {}).scrollTop || 0;
  if (entry.route && entry.route !== S.route && PAGES[entry.route]) go(entry.route);
  else { refresh(); if ($("page")) $("page").scrollTop = sc; }
  toast(`${verb}: ${entry.label}`);
}

/* History of the changes of the project (REQ-GEN-063): each save sends the project as it was when the entry of this
   working session started and as it was last saved; the server writes the entry into the project's history. */
function histSaveInfo() {
  if (!S.chg) S.chg = { base: null, saved: null, session: null };
  return { base: S.chg.base, saved: S.chg.saved, session: S.chg.session };
}
function histSaved(r, sent) {
  if (!r || !Array.isArray(r.history) || !S.project) return;
  S.project.history = r.history;
  if (r.session !== sent.session && r.session) S.chg.base = sent.saved;   // a new entry: it starts from the last save
  S.chg.session = r.session || S.chg.session;
  S.chg.saved = JSON.stringify(S.project);
  if (!HIST.applying) { try { const b = JSON.parse(HIST.base || "null"); if (b) { b.history = r.history; HIST.base = JSON.stringify(b); } } catch (_) { /* keep */ } }
}

function undo() { if (S.project && HIST.past.length) histApply(HIST.past.pop(), HIST.future, "Undone"); }
function redo() { if (S.project && HIST.future.length) histApply(HIST.future.pop(), HIST.past, "Redone"); }

function markDirty(module) {
  histCommit();
  S.dirty = true;
  S.rev++;
  for (const [k, c] of Object.entries(S.cache)) if (!module || k.startsWith(module) || (module === "perf" && k.startsWith("thermal"))) c.stale = true;
  renderHeader();
  scheduleAutosave();
}

const ICON_UNDO = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/></svg>';
const ICON_REDO = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 14l5-5-5-5"/><path d="M20 9H9a5 5 0 0 0 0 10h3"/></svg>';
const ICON_HOME = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11l9-7 9 7M5 10v10h14V10"/></svg>';
const ICON_MARK = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><path d="M3 6h18M3 13h18M3 17h18M7 6v7M17 6v7"/></svg>';

function logoHtml(cls = "") {
  return S.hasLogo ? `<img class="co-logo ${cls}" src="/branding/logo?v=${S.logoV || 0}" alt="${esc((S.theme && S.theme.company) || "Company logo")}">` : "";
}

const hhmm = (t) => new Date(t).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

function renderStatus() {
  const sb = $("statusbar");
  if (!sb || !S.info) return;
  const P = S.project;
  const hasFile = !!(S.path || S.handle);
  // One save state with a coloured dot (REQ-GEN-054)
  let cls, txt, tip = S.path || "";
  if (!P) { cls = "idle"; txt = "No project open"; }
  else if (S.saving) { cls = "idle"; txt = "Saving…"; }
  else if (S.autoErr) { cls = "bad"; txt = "Autosave failed"; tip = S.autoErr; }
  else if (!hasFile) { cls = "warn"; txt = `Not saved to a file yet${S.recoveryAt ? ` · recovery copy ${hhmm(S.recoveryAt)}` : ""}`; tip = "Save chooses where the project file goes"; }
  else if (S.dirty) { cls = "warn"; txt = "Unsaved changes"; }
  else { cls = "ok"; txt = S.savedAt ? `${S.saveKind === "autosaved" ? "Autosaved" : "Saved"} ${hhmm(S.savedAt)}` : "Saved"; }
  const state = `<span class="save-state ${cls}" title="${esc(tip)}"><i aria-hidden="true"></i>${esc(txt)}${P && (!hasFile || S.autoErr) ? ' <button type="button" class="sb-link" data-act="save">Save…</button>' : ""}</span>`;
  sb.innerHTML = `${state}<span class="sb-file" title="${esc(S.path || S.filename || "")}">${esc(S.filename || "")}</span>
    <label class="auto" title="Saves the project to its own file a few seconds after each change (REQ-GEN-037)"><input type="checkbox" id="autoSave" ${autosaveOn() ? "checked" : ""}> Autosave</label>
    ${P && typeof fvStatus === "function" ? fvStatus() : ""}<span class="grow"></span>${typeof chatStatusbar === "function" ? chatStatusbar() : ""}${typeof claudeStatusbar === "function" ? claudeStatusbar() : ""}${S.instance && S.instance !== "default" ? `<span title="Several simtool instances can run at the same time, one project each">Instance ${esc(S.instance)}</span>` : ""}<span>Format ${esc(S.info.format_version)}</span><span>simtool ${esc(S.info.version)}</span>`;
  $("autoSave").onchange = (ev) => setAutosave(ev.target.checked);
  if ($("fvBtn")) $("fvBtn").onclick = fvList;
}

/* State of the calculation of a page (REQ-GEN-060): ok, stale, error or none. */
const CALC_PAGES = { "perf.static": "perf.static", "perf.stopping": "perf.stopping", "perf.sweep": "perf.sweep", "perf.cases": "perf.results", "perf.results": "perf.results", "perf.case": "perf.results",
  "thermal.profile": "thermal.profile", "harm.results": "harm.results", "harm.vehicle": "harm.vehicle", "harm.line": "harm.line",
  "harm.meas": "harm.meas", "sch.results": "sch.results" };
function pageState(route) {
  /* the Thermal tabs show the family chosen with the switch (REQ-THERM-044) */
  const key = S.ui.thFam === "battery" && route.startsWith("thermal.") ? { "thermal.profile": "thermal.battery.profile" }[route] || CALC_PAGES[route] : CALC_PAGES[route];
  const c = S.cache[key];
  if (!c || !c.data) return null;
  const d = c.data, list = [d.cases, d.results, d.rows].find(Array.isArray) || [];
  const bad = list.filter((x) => x && x.error).length;
  if (bad || d.error) return { k: "error", tip: `Calculated, ${bad || 1} with errors${c.stale ? " · out of date: the data changed since" : ""}` };
  if (c.stale || d.cancelled) return { k: "stale", tip: d.cancelled ? "Partly calculated: the last run was cancelled" : "Out of date: the data changed since the last calculation" };
  return { k: "ok", tip: "Calculated with the current data" };
}
function stateDot(st) { return st ? `<i class="sdot ${st.k}" title="${esc(st.tip)}" aria-label="${esc(st.tip)}"></i>` : ""; }
function moduleState(m) { return worstState(m.pages.map(([r]) => r)); }

function renderHeader() {
  renderStatus();
  if (typeof renderMenubar === "function") renderMenubar();     // menu bar (REQ-GEN-058)
  const bar = $("topbar");
  if (!bar || !S.info) return;
  bar.hidden = S.route === "welcome";
  if (bar.hidden) $("subtabs").hidden = true;
  if (bar.hidden) { document.title = `${(S.theme && S.theme.product_name) || "SimTool"} ${S.info.version}`; return; }
  const prod = `${(S.theme && S.theme.product_name) || "simtool"} ${S.info.version}`;
  document.title = S.project && S.project.project.name ? `${S.project.project.name} · ${prod}` : prod;
  const m = moduleOf(S.route);
  const file = `<span class="file" title="${esc(S.filename || "")}">${esc(S.filename || "no project")}${S.dirty ? ' <span class="dot-dirty" title="Unsaved changes">●</span>' : ""}</span>`;
  const u = HIST.past[HIST.past.length - 1], r = HIST.future[HIST.future.length - 1];
  const undoRedo = S.project ? `<span class="undo-redo"><button type="button" class="btn ghost icon" data-act="undo" ${u ? "" : "disabled"} title="${esc(u ? `Undo: ${u.label} (Ctrl+Z)` : "Nothing to undo (Ctrl+Z)")}" aria-label="Undo">${ICON_UNDO}</button><button type="button" class="btn ghost icon" data-act="redo" ${r ? "" : "disabled"} title="${esc(r ? `Redo: ${r.label} (Ctrl+Y)` : "Nothing to redo (Ctrl+Y)")}" aria-label="Redo">${ICON_REDO}</button></span>` : "";
  const actions = `${undoRedo}<button type="button" class="btn primary" data-act="save" title="Save (Ctrl+S)">Save</button>`;
  const sub = $("subtabs");
  if (!m) {
    sub.hidden = true; sub.innerHTML = "";
    bar.className = "topbar is-hub";
    bar.innerHTML = `<button type="button" class="home-btn on" data-route="home" aria-label="Start screen" aria-current="page">${ICON_HOME}</button><span class="nav-title">Start screen</span>
      <span class="grow"></span>${S.project ? file : ""}${typeof chatButton === "function" ? chatButton() : ""}${actions}${typeof claudeButton === "function" ? claudeButton() : ""}${S.hasLogo ? `<span class="logo-slot">${logoHtml()}</span>` : ""}`;
  } else {
    bar.className = "topbar is-module";
    const tabs = moduleTabs(m), cur = tabs.find((t) => t.pages.some(([r]) => r === S.route));
    TAB_LAST[m.id + "|" + cur.name] = S.route;
    const subs = cur.pages.filter(([r, , hidden]) => !hidden || r === S.route);
    sub.hidden = subs.length < 2;                 // a tab with one page has no second row (REQ-GEN-083)
    sub.setAttribute("aria-label", `${cur.name} pages`);
    sub.innerHTML = sub.hidden ? "" : subs.map(([r, l]) => `<button type="button" data-route="${r}" class="${r === S.route ? "on" : ""}" ${r === S.route ? 'aria-current="page"' : ""}>${esc(l)}${stateDot(pageState(r))}</button>`).join("");
    const hasGuide = typeof GUIDES !== "undefined" && GUIDES[S.route];
    bar.innerHTML = `<button type="button" class="home-btn" data-route="home" aria-label="Start screen">${ICON_HOME}</button>
      <label class="mod-switch"><span class="sr-only">Module</span><select id="modSwitch">${MODULES.filter((x) => (!x.hidden && moduleOpen(x)) || x === m).map((x) =>
        `<option value="${x.pages[0][0]}" ${x === m ? "selected" : ""}>${esc(x.name)}${x.later ? " (preview)" : ""}</option>`).join("")}</select></label>
      <nav class="tabs-pill" aria-label="${esc(m.name)} pages">${tabs.filter((t) => t.pages.some(([r, , hidden]) => !hidden || r === S.route)).map((t) => {
        const on = t === cur;
        return `<button type="button" data-route="${on ? S.route : tabRoute(m, t)}" class="${on ? "on" : ""}" ${on ? 'aria-current="page"' : ""}>${esc(t.name)}${stateDot(worstState(t.pages.map(([r]) => r)))}</button>`; }).join("")}</nav>
      <span class="grow"></span>${file}
      ${hasGuide && !guideOpen() ? '<button type="button" class="btn ghost" data-act="guide">? Guide</button>' : ""}${typeof chatButton === "function" ? chatButton() : ""}${actions}${S.hasLogo ? `<span class="logo-slot">${logoHtml("small")}</span>` : ""}`;
    $("modSwitch").onchange = (ev) => go(ev.target.value);
  }
  if (typeof splitRender === "function") splitRender();          // the split view follows every change (REQ-GEN-066)
  if (typeof chatPlace === "function") chatPlace();              // the chat panel sits under the bars (REQ-GEN-087)
}

/* ------------------------------------------------------------------ read-only side panels (REQ-GEN-040)
   The right panel of a diagram shows the selection as text with an «Edit» button; the editable panel itself (the
   element with the given id, filled by the page as before) lives hidden next to it and is moved into a modal window
   while editing, so every handler of the page keeps working. */
const EDIT = { box: null, back: null, view: null };

function propsPanel(id, dblTarget = null) {
  const box = $(id);
  if (!box || box.dataset.ro) return;
  box.dataset.ro = "1";
  const view = document.createElement("aside");
  view.className = box.className + " ro-panel";
  view.setAttribute("aria-label", "Selection");
  box.classList.add("ro-source");
  box.after(view);
  const build = () => { if (EDIT.box !== box) roView(box, view); };
  new MutationObserver(build).observe(box, { childList: true, subtree: true, attributes: true, attributeFilter: ["value", "checked", "selected", "hidden"] });
  box.addEventListener("change", build);
  build();
  if (dblTarget) dblTarget.addEventListener("dblclick", (ev) => {
    if (ev.target.closest("input, textarea, select")) return;
    setTimeout(() => { if (box.querySelector("input, select, textarea, button:not(.help)")) editOpen(box, view); }, 30);
  });
}

function roValue(x) {
  if (x.tagName === "SELECT") return [...x.selectedOptions].map((o) => o.textContent.trim()).join(", ") || "—";
  if (x.type === "checkbox" || x.type === "radio") return x.checked ? "Yes" : "No";
  if (x.type === "color") return x.value;
  return String(x.value ?? "").trim() || "—";
}

function roView(box, view) {
  const editable = box.querySelector("input:not([type=hidden]), select, textarea, button:not(.help)");
  const c = box.cloneNode(true);
  const src = [...box.querySelectorAll("input, select, textarea")], dst = [...c.querySelectorAll("input, select, textarea")];
  dst.forEach((x, i) => {
    const o = src[i];
    if (o.type === "hidden") { x.remove(); return; }
    const sp = document.createElement("span");
    sp.className = "ro-val" + (o.type === "checkbox" ? " ro-check" : "");
    sp.textContent = roValue(o);
    if (o.type === "checkbox" && x.closest("label.check")) {        // «☑ Label» → «Label: Yes»
      const lab = x.closest("label.check");
      x.remove();
      lab.classList.add("ro-checkline");
      lab.appendChild(sp);
      return;
    }
    x.replaceWith(sp);
  });
  c.querySelectorAll("button:not(.help), form [type=submit], .ro-hide-view").forEach((b) => b.remove());
  c.querySelectorAll("[id]").forEach((x) => x.removeAttribute("id"));
  c.querySelectorAll("label[for]").forEach((x) => x.removeAttribute("for"));
  c.querySelectorAll("form").forEach((f) => f.addEventListener("submit", (ev) => ev.preventDefault()));
  view.innerHTML = "";
  if (editable) {
    const head = document.createElement("div");
    head.className = "ro-head";
    head.innerHTML = '<button type="button" class="btn primary small" title="Edit the selection in a window (or double-click it in the diagram)">Edit</button>';
    head.querySelector("button").onclick = () => editOpen(box, view);
    view.appendChild(head);
  }
  while (c.firstChild) view.appendChild(c.firstChild);
}

function editOpen(box, view) {
  if (EDIT.box) return;
  const title = (box.querySelector("h2, h3, .label")?.textContent || "").trim();
  const back = document.createElement("div");
  back.className = "modal-back edit-back";
  back.innerHTML = `<div class="modal edit-dlg" role="dialog" aria-modal="true" aria-labelledby="editTitle">
      <div class="edit-head"><h2 id="editTitle">Edit${title ? " " + esc(title) : ""}</h2><span class="grow"></span><button type="button" class="btn primary" data-edit-done>Done</button></div>
      <div class="edit-host"></div></div>`;
  Object.assign(EDIT, { box, back, view });
  view.innerHTML = '<p class="hint">Editing in the window…</p>';
  back.querySelector(".edit-host").appendChild(box);
  box.classList.remove("ro-source");
  document.body.appendChild(back);
  back.querySelector("[data-edit-done]").onclick = editClose;
  back.addEventListener("mousedown", (ev) => { if (ev.target === back) editClose(); });
  const first = box.querySelector("input:not([type=hidden]), select, textarea");
  if (first) first.focus();
}

function editClose() {
  const { box, back, view } = EDIT;
  if (!box) return;
  Object.assign(EDIT, { box: null, back: null, view: null });
  if (document.activeElement && box.contains(document.activeElement)) document.activeElement.blur();   // commits a pending «change»
  back.remove();
  if (view.isConnected) {
    box.classList.add("ro-source");
    view.before(box);
    roView(box, view);
  }
  hideHelp();
}

document.addEventListener("keydown", (ev) => { if (ev.key === "Escape" && EDIT.box && !$("helpPop")?.offsetParent && !document.querySelector(".lp-panel")) { ev.stopPropagation(); editClose(); } }, true);

/* ------------------------------------------------------------------ bound forms
   <input data-bind="veh|davis.A_kN">: the prefix picks the root object and the rest is the path. */
const ROOTS = {
  project: () => S.project.project,
  perf: () => S.project.performance,
  veh: () => S.project.vehicle,
  harm: () => S.project.harmonics,
  line: () => S.project.emc.line_report || (S.project.emc.line_report = {}),
  thermal: () => S.project.thermal || (S.project.thermal = {}),
};
const ON_BIND = {};   // prefix → function called after each change

function getPath(obj, path) { return path.split(".").reduce((o, k) => (o == null ? undefined : o[k]), obj); }
function setPath(obj, path, val) {
  const ks = path.split(".");
  let o = obj;
  for (const k of ks.slice(0, -1)) { if (o[k] == null || typeof o[k] !== "object") o[k] = {}; o = o[k]; }
  const last = ks[ks.length - 1];
  if (val === undefined) delete o[last]; else o[last] = val;
}

function bound(prefix, path, label, unit = "", opts = {}) {
  const root = ROOTS[prefix]();
  const v = getPath(root, path);
  const id = `f_${prefix}_${path.replace(/\W/g, "_")}`;
  let input;
  if (opts.options) {
    input = `<select id="${id}" data-bind="${prefix}|${path}">${opts.options.map((o) => {
      const [val, lab] = Array.isArray(o) ? o : [o, o];
      return `<option value="${esc(val)}" ${String(v) === String(val) ? "selected" : ""}>${esc(lab)}</option>`;
    }).join("")}</select>`;
  } else {
    input = `<input id="${id}" type="text" data-bind="${prefix}|${path}" value="${esc(v ?? "")}" ${opts.placeholder ? `placeholder="${esc(opts.placeholder)}"` : ""}>`;
  }
  return `<label class="field" for="${id}"><span>${esc(label)}${unit ? ` <em>${esc(unit)}</em>` : ""}${helpBtn(opts.help)}</span>${input}</label>`;
}

/* ------------------------------------------------------------------ field help: a «?» next to the label (REQ-GEN-013) */
function helpBtn(text) {
  return text ? ` <button type="button" class="help" data-help="${esc(text)}" aria-label="Help">?</button>` : "";
}
function hideHelp() { const p = $("helpPop"); if (p) p.hidden = true; }
document.addEventListener("click", (ev) => {
  const h = ev.target.closest(".help");
  const pop = $("helpPop");
  if (!h) { if (pop && !ev.target.closest("#helpPop")) pop.hidden = true; return; }
  ev.preventDefault();
  ev.stopPropagation();
  const r = h.getBoundingClientRect();
  pop.innerHTML = esc(h.dataset.help);
  pop.hidden = false;
  const w = Math.min(340, window.innerWidth - 24);
  pop.style.width = w + "px";
  pop.style.left = Math.max(12, Math.min(window.innerWidth - w - 12, r.left - 20)) + "px";
  pop.style.top = (r.bottom + 8 + window.scrollY) + "px";
}, true);

document.addEventListener("change", (ev) => {
  const b = ev.target.dataset && ev.target.dataset.bind;
  if (!b || !S.project) return;
  const [prefix, path] = b.split("|");
  const root = ROOTS[prefix]();
  const old = getPath(root, path);
  setPath(root, path, scalar(ev.target.value, old));
  markDirty(prefix === "veh" ? "" : prefix === "perf" ? "perf" : prefix === "harm" ? "harm" : prefix === "line" ? "harm.line" : prefix === "thermal" ? "thermal" : "");
  if (prefix === "project") renderHeader();
  if (ON_BIND[prefix]) ON_BIND[prefix](path);
});

/* Project name and description update the headings while typing (REQ-GEN-030). */
document.addEventListener("input", (ev) => {
  const b = ev.target.dataset && ev.target.dataset.bind;
  if (!b || !S.project || !b.startsWith("project|")) return;
  const path = b.split("|")[1];
  S.project.project[path] = ev.target.value;
  histCommit();                                  // typing in the field is one step (REQ-GEN-047)
  S.dirty = true;
  S.rev++;
  scheduleAutosave();
  if (path === "name" && $("projName")) $("projName").textContent = ev.target.value || "Untitled project";
  if (path === "description" && $("projDesc")) { $("projDesc").textContent = ev.target.value; $("projDesc").hidden = !ev.target.value; }
  renderHeader();
});

/* ------------------------------------------------------------------ common pieces */
function figHtml(f) {
  return `<div class="fig"><div class="fig-head"><span>${esc(f.title)}</span><span class="dl">
    <button type="button" class="btn small" data-svg="${esc(f.id)}" title="Download as SVG (vector)">SVG</button>
    <button type="button" class="btn small" data-png="${esc(f.id)}" title="Download as PNG (high resolution)">PNG</button>
    <button type="button" class="btn small" data-figcopy="${esc(f.id)}" title="Copy the plot as an image, to paste into Word or PowerPoint">Copy</button></span></div>${f.svg}</div>`;
}

function figName(f, ext) { return `${String(f.title || f.id).replace(/[^\w.-]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 80) || f.id}.${ext}`; }

/* PNG of a figure at 3× its size, rendered from the same SVG (REQ-GEN-016). */
function svgToPngBlob(svgText, scale = 3) {
  return new Promise((res, rej) => {
    const doc = new DOMParser().parseFromString(svgText, "image/svg+xml").documentElement;
    const vb = (doc.getAttribute("viewBox") || "").split(/[\s,]+/).map(Number);
    const w = parseFloat(doc.getAttribute("width")) * (/pt$/.test(doc.getAttribute("width") || "") ? 4 / 3 : 1) || vb[2] || 800;
    const h = parseFloat(doc.getAttribute("height")) * (/pt$/.test(doc.getAttribute("height") || "") ? 4 / 3 : 1) || vb[3] || 500;
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = Math.round(w * scale);
      c.height = Math.round(h * scale);
      const g = c.getContext("2d");
      g.fillStyle = "#fff";
      g.fillRect(0, 0, c.width, c.height);
      g.drawImage(img, 0, 0, c.width, c.height);
      c.toBlob((b) => (b ? res(b) : rej(new Error("The PNG could not be created"))), "image/png");
    };
    img.onerror = () => rej(new Error("The figure could not be converted to PNG"));
    img.src = "data:image/svg+xml;base64," + btoa(unescape(encodeURIComponent(svgText)));
  });
}
/* ------------------------------------------------------------------ diagrams for reports (REQ-PERF-030, REQ-AUX-031)
   A clean, standalone copy of an SVG drawn on screen: computed styles inlined, the bundled font embedded, background
   grid, hit areas and selection removed, cropped to its content; then a PNG for the PDF template. */
const REPORT_FONTS = {};
async function reportFontCss() {
  const faces = [["400", "IBMPlexSans-400.woff2"], ["500", "IBMPlexSans-500.woff2"], ["600 800", "IBMPlexSans-600.woff2"]];
  const out = [];
  for (const [w, f] of faces) {
    if (!REPORT_FONTS[f]) {
      try {
        const b = await (await fetch(`fonts/${f}`)).blob();
        REPORT_FONTS[f] = await new Promise((res) => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(b); });
      } catch (_) { REPORT_FONTS[f] = ""; }
    }
    if (REPORT_FONTS[f]) out.push(`@font-face{font-family:"IBM Plex Sans";src:url(${REPORT_FONTS[f]}) format("woff2");font-weight:${w};}`);
  }
  return out.join("");
}
async function reportSvg(svg, pad = 18) {
  const props = ("fill fill-opacity stroke stroke-width stroke-dasharray stroke-linecap stroke-linejoin stroke-opacity " +
    "opacity font-family font-size font-weight font-style text-anchor dominant-baseline").split(" ");
  const kids = [...svg.children].filter((e) => !e.matches("defs, .bg, .ghost"));
  const boxes = kids.map((e) => { try { return e.getBBox(); } catch (_) { return null; } }).filter((b) => b && (b.width || b.height));
  const x0 = Math.min(...boxes.map((b) => b.x)) - pad, y0 = Math.min(...boxes.map((b) => b.y)) - pad;
  const x1 = Math.max(...boxes.map((b) => b.x + b.width)) + pad, y1 = Math.max(...boxes.map((b) => b.y + b.height)) + pad;
  const clone = svg.cloneNode(true);
  const src = svg.querySelectorAll("*"), dst = clone.querySelectorAll("*");
  src.forEach((el, i) => {
    const cs = getComputedStyle(el);
    dst[i].setAttribute("style", props.map((p) => `${p}:${cs.getPropertyValue(p)}`).join(";"));
  });
  clone.querySelectorAll(".bg, .ghost, .hit, title").forEach((e) => e.remove());
  clone.removeAttribute("class");
  clone.removeAttribute("style");
  clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  clone.setAttribute("viewBox", `${x0} ${y0} ${x1 - x0} ${y1 - y0}`);
  clone.setAttribute("width", Math.round(x1 - x0));
  clone.setAttribute("height", Math.round(y1 - y0));
  const st = document.createElementNS("http://www.w3.org/2000/svg", "style");
  st.textContent = await reportFontCss();
  clone.insertBefore(st, clone.firstChild);
  return new XMLSerializer().serializeToString(clone);
}
async function reportPngDataUrl(svgText, scale = 3) {
  const b = await svgToPngBlob(svgText, scale);
  return new Promise((res) => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(b); });
}
/* The power architecture as drawn in the editor, rendered off-screen for a report (REQ-PERF-030). */
async function archReportPng() {
  const arch = S.project.architecture;
  if (!arch || !(arch.nodes || []).length) return null;
  const host = document.createElement("div");
  host.style.cssText = "position:absolute;left:-20000px;top:0;width:2400px;height:1600px;";
  document.body.appendChild(host);
  try {
    const types = Object.fromEntries(S.lib.architecture.map((t) => [t.type, t]));
    const d = new Diagram(host, { types, model: JSON.parse(JSON.stringify(arch)), vertical: true, report: true });
    d.spread();
    d.render();
    return await reportPngDataUrl(await reportSvg(d.svg));
  } finally { host.remove(); }
}

const FIG_POOL = {};
function figuresHtml(figs, grouped = true) {
  for (const f of figs) FIG_POOL[f.id] = f;
  if (!grouped) return `<div class="fig-grid">${figs.map(figHtml).join("")}</div>`;
  const groups = [...new Set(figs.map((f) => f.group))];
  return groups.map((g) => `${g ? `<h2 class="group-title">${esc(g)}</h2>` : ""}<div class="card"><div class="fig-grid">${figs.filter((f) => f.group === g).map(figHtml).join("")}</div></div>`).join("");
}
document.addEventListener("click", (ev) => {
  const sv = ev.target.closest("[data-svg]");
  if (sv && FIG_POOL[sv.dataset.svg]) {
    const f = FIG_POOL[sv.dataset.svg];
    download(new Blob([f.svg], { type: "image/svg+xml" }), figName(f, "svg"));
  }
  const pn = ev.target.closest("[data-png]");
  if (pn && FIG_POOL[pn.dataset.png]) {
    const f = FIG_POOL[pn.dataset.png];
    svgToPngBlob(f.svg).then((b) => download(b, figName(f, "png"))).catch((e) => toast(e.message, true));
  }
  const cp = ev.target.closest("[data-figcopy]");
  if (cp && FIG_POOL[cp.dataset.figcopy]) copyImage(svgToPngBlob(FIG_POOL[cp.dataset.figcopy].svg), FIG_POOL[cp.dataset.figcopy].title);
  const nav = ev.target.closest("[data-route]");
  if (nav) go(nav.dataset.route);
});

/* ------------------------------------------------------------------ copy to Excel, Word and PowerPoint (REQ-GEN-059)
   A table goes to the clipboard as tab-separated text (Excel: one value per cell) and as an HTML table (Word,
   PowerPoint); a plot as a PNG image. «Copy» appears on a table under the mouse; Ctrl+C copies it when no text is
   selected. */
async function copyImage(blobPromise, what) {
  try {
    await navigator.clipboard.write([new ClipboardItem({ "image/png": Promise.resolve(blobPromise) })]);   // keeps the click's permission
    toast(`Plot copied${what ? `: ${what}` : ""}. Paste it into Word or PowerPoint`, "ok");
  } catch (e) { toast(`The plot could not be copied (${e.message}); use PNG to download it`, "warn"); }
}

function cellText(td) {
  const f = td.querySelector("input, select, textarea");
  if (f) {
    if (f.type === "checkbox") return f.checked ? "yes" : "no";
    if (f.tagName === "SELECT") return f.selectedIndex >= 0 ? f.options[f.selectedIndex].text : "";
    return f.value;
  }
  const c = td.cloneNode(true);
  c.querySelectorAll("button, .help, .sr-only, svg").forEach((x) => x.remove());
  c.querySelectorAll("br").forEach((x) => x.replaceWith(" "));
  return c.innerText.replace(/\s*\n\s*/g, " ").replace(/\s+/g, " ").trim();
}

function tableData(table) {
  const rows = [...table.rows].filter((r) => !r.closest("[hidden]") && r.offsetParent !== null && !r.classList.contains("ps-edit"))
    .map((r) => [...r.cells].flatMap((c) => [cellText(c), ...Array(Math.max(0, (c.colSpan || 1) - 1)).fill("")]));
  const n = Math.max(0, ...rows.map((r) => r.length));
  const keep = [...Array(n).keys()].filter((j) => rows.some((r) => (r[j] || "") !== ""));   // no empty columns (buttons)
  return rows.map((r) => keep.map((j) => r[j] || "")).filter((r) => r.some((x) => x !== ""));
}

async function copyTable(table) {
  const data = tableData(table);
  if (!data.length) return;
  const num = (x) => /^[-+]?[\d,]*\.?\d+(e[-+]?\d+)?$/i.test(x) ? x.replace(/,/g, "") : x;     // 1,100 → 1100 for Excel
  const tsv = data.map((r) => r.map((x) => num(x).replace(/\t/g, " ")).join("\t")).join("\r\n");
  const html = `<table border="1" style="border-collapse:collapse;font-family:Calibri,Arial,sans-serif;font-size:10pt">${data.map((r, i) =>
    `<tr>${r.map((x) => i === 0 ? `<th style="background:#E9EDF2;text-align:left;padding:2px 6px">${esc(x)}</th>` : `<td style="padding:2px 6px">${esc(x)}</td>`).join("")}</tr>`).join("")}</table>`;
  try {
    await navigator.clipboard.write([new ClipboardItem({ "text/plain": new Blob([tsv], { type: "text/plain" }), "text/html": new Blob([html], { type: "text/html" }) })]);
  } catch (_) {
    try { await navigator.clipboard.writeText(tsv); } catch (e) { toast(`The table could not be copied (${e.message})`, "warn"); return; }
  }
  toast(`Table copied: ${data.length - 1} row${data.length === 2 ? "" : "s"} × ${data[0].length} columns. Paste it into Excel or Word`, "ok");
}

const TCOPY = { table: null, btn: null, t: 0 };
function tcopyPlace(table) {
  if (!TCOPY.btn) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "tcopy"; b.title = "Copy the table (Ctrl+C) to paste into Excel or Word";
    b.innerHTML = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>Copy';
    b.addEventListener("click", (ev) => { ev.stopPropagation(); if (TCOPY.table) copyTable(TCOPY.table); });
    b.addEventListener("mouseenter", () => clearTimeout(TCOPY.t));
    b.addEventListener("mouseleave", () => tcopyHide());
    document.body.appendChild(b);
    TCOPY.btn = b;
  }
  TCOPY.table = table;
  const host = table.closest(".table-wrap") || table;
  const r = host.getBoundingClientRect(), h = table.tHead ? table.tHead.getBoundingClientRect() : r;
  TCOPY.btn.style.top = `${Math.max(r.top, 0) + Math.min(h.height, 40) / 2 - 11}px`;
  TCOPY.btn.style.left = `${Math.min(r.right, window.innerWidth) - 70}px`;
  TCOPY.btn.hidden = false;
}
function tcopyHide() { clearTimeout(TCOPY.t); TCOPY.t = setTimeout(() => { if (TCOPY.btn) TCOPY.btn.hidden = true; TCOPY.table = null; }, 250); }
document.addEventListener("mouseover", (ev) => {
  const t = ev.target.closest && ev.target.closest("table.table");
  if (t && t.rows.length > 1 && !t.closest(".modal, .pal, .mb-pop")) { clearTimeout(TCOPY.t); if (TCOPY.table !== t || (TCOPY.btn && TCOPY.btn.hidden)) tcopyPlace(t); }
  else if (TCOPY.table && !(ev.target.closest && ev.target.closest(".tcopy"))) tcopyHide();
});
document.addEventListener("scroll", () => { if (TCOPY.btn && !TCOPY.btn.hidden) TCOPY.btn.hidden = true; }, true);
document.addEventListener("keydown", (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "c" && TCOPY.table && TCOPY.btn && !TCOPY.btn.hidden
      && !String(window.getSelection() || "") && !(document.activeElement && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName))) {
    ev.preventDefault(); copyTable(TCOPY.table);
  }
});

function badge(ok) {
  return ok === undefined || ok === null ? '<span class="tag">—</span>'
    : ok ? '<span class="tag ok">Pass</span>' : '<span class="tag bad">Fail</span>';
}

function pageHead(title, sub, actions = "") {
  return `<div class="page-head"><div><h1>${esc(title)}</h1>${sub ? `<p class="muted">${sub}</p>` : ""}</div><div class="row">${actions}</div></div>`;
}

function emptyState(title, text, actions = "") {
  return `<div class="empty-state"><svg width="200" height="80" viewBox="0 0 220 90" aria-hidden="true"><rect x="10" y="10" width="200" height="46" rx="16" fill="none" stroke="#C9CFD8" stroke-width="2" stroke-dasharray="6 5"/>
    <circle cx="60" cy="68" r="12" fill="none" stroke="#C9CFD8" stroke-width="2"/><circle cx="90" cy="68" r="12" fill="none" stroke="#C9CFD8" stroke-width="2"/><circle cx="130" cy="68" r="12" fill="none" stroke="#C9CFD8" stroke-width="2"/><circle cx="160" cy="68" r="12" fill="none" stroke="#C9CFD8" stroke-width="2"/></svg>
    <h2>${esc(title)}</h2><p>${text}</p><div class="row center">${actions}</div></div>`;
}

function staleBanner(key, label = "Calculate again") {
  const c = S.cache[key];
  return c && c.stale ? `<div class="banner">The data have changed since the last calculation.
    <button type="button" class="btn primary small" data-recalc="${key}">${esc(label)}</button></div>` : "";
}

function onHoldCard(title, items) {
  return `<div class="card onhold"><div class="card-head"><span class="card-title">${esc(title)}</span><span class="hold big">On hold</span></div>
    <div class="onhold-body"><p>This module is reserved in the platform and will be defined in a coming version.</p>
    ${items && items.length ? `<p class="muted">Ideas to confirm when the requirements are defined:</p><ul class="chips">${items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}</div></div>`;
}

/* ------------------------------------------------------------------ project files (REQ-GEN-036, REQ-GEN-037)
   A project opened from or saved to a file is saved back to that file. Desktop: the native dialog gives a path and
   the local server writes it (atomic, one .bak). Browser: a file handle where the browser offers one, otherwise a
   download as before. Autosave writes the project's own file a few seconds after a change; a project without a file
   only gets a recovery copy in the user folder, offered at the next start. */
const AUTOSAVE_DELAY = 2500, AUTOSAVE_MIN_GAP = 5000;
const desktop = () => !!(window.pywebview && window.pywebview.api && window.pywebview.api.pick_project_save);

function autosaveOn() { try { return localStorage.getItem("simtool.autosave") !== "off"; } catch (_) { return true; } }
function setAutosave(on) {
  try { localStorage.setItem("simtool.autosave", on ? "on" : "off"); } catch (_) { /* per-computer convenience */ }
  renderStatus();
  if (on) scheduleAutosave();
}

function projectSummary() {
  const p = S.project || {};
  return `${((p.vehicle || {}).layout || {}).cars ? p.vehicle.layout.cars.length : 0} cars · ${((p.performance || {}).cases || []).length} cases · ${((p.auxiliaries || {}).loads || []).length} loads`;
}

async function rememberProject(text) {
  try {
    await api("/api/recent/remember", { name: S.filename || "project.simtool", text, summary: projectSummary(), path: S.path });
  } catch (_) { /* the list of recent projects is a convenience */ }
}

async function chooseSaveTarget() {
  const name = S.filename || "project.simtool";
  S.dialogOpen = true;
  try {
    if (desktop()) {
      const folder = S.path ? S.path.replace(/[\\/][^\\/]*$/, "") : "";
      const p = await window.pywebview.api.pick_project_save(name, folder);
      return p ? { path: p } : null;
    }
    if (window.showSaveFilePicker) {
      try {
        const h = await window.showSaveFilePicker({ suggestedName: ftName(name, "project"), types: [{ description: "simtool project", accept: { "application/x-simtool": [".simtool"] } }] });
        return { handle: h };
      } catch (e) { if (e.name === "AbortError") return null; return { download: true }; }
    }
    return { download: true };
  } finally { S.dialogOpen = false; }
}

async function writeProject(target, auto) {
  const rev = S.rev;
  S.saving = true;
  renderStatus();
  try {
    const hist = histSaveInfo();
    if (target.path) {
      const r = await api("/api/file/save", { obj: S.project, path: target.path, summary: projectSummary(), history: hist });
      S.path = r.path; S.handle = null; S.filename = r.name;
      histSaved(r, hist);
    } else {
      const r = await api("/api/dump", { obj: S.project, history: hist });
      const text = r.text;
      histSaved(r, hist);
      if (target.handle) {
        const w = await target.handle.createWritable();
        await w.write(text);
        await w.close();
        S.handle = target.handle; S.path = null; S.filename = target.handle.name;
      } else download(new Blob([text], { type: "text/yaml" }), ftName(S.filename, "project"));
      rememberProject(text);
      api("/api/recovery/clear").catch(() => {});
    }
    S.savedAt = Date.now();
    S.saveKind = auto ? "autosaved" : (target.download ? "downloaded" : "saved");
    S.autoErr = null;
    S.recoveryAt = null;
    if (S.rev === rev) S.dirty = false;
    return true;
  } catch (e) {
    if (auto) { if (!S.autoErr) toast("Autosave failed: " + e.message, true); S.autoErr = e.message; }
    else toast(e.message, true);
    return false;
  } finally {
    S.saving = false;
    renderHeader();
    if (S.dirty) scheduleAutosave();
  }
}

async function saveProject(as = false) {
  if (!S.project || S.saving || S.dialogOpen) return;
  clearTimeout(S.autoT);
  let target = !as && (S.path ? { path: S.path } : S.handle ? { handle: S.handle } : null);
  if (!target) target = await chooseSaveTarget();
  if (!target) { scheduleAutosave(); return; }
  if (await writeProject(target, false) && !target.download) toast(`Saved to ${S.path || S.filename}`);
}

function scheduleAutosave() {
  clearTimeout(S.autoT);
  if (!S.project || !S.dirty) return;
  const wait = Math.max(AUTOSAVE_DELAY, AUTOSAVE_MIN_GAP - (Date.now() - (S.lastAuto || 0)));
  S.autoT = setTimeout(autosaveNow, wait);
}

async function autosaveNow() {
  if (!S.project || !S.dirty) return;
  if (S.saving || S.dialogOpen || S.opening) { scheduleAutosave(); return; }
  S.lastAuto = Date.now();
  if (autosaveOn() && (S.path || S.handle)) { await writeProject(S.path ? { path: S.path } : { handle: S.handle }, true); return; }
  const rev = S.rev;                      // no file yet (or autosave off): only the recovery copy in the user folder
  S.saving = true;
  try {
    await api("/api/recovery/save", { obj: S.project, name: S.filename, path: S.path });
    S.recoveryAt = Date.now();
  } catch (_) { /* best effort */ } finally {
    S.saving = false;
    renderStatus();
    if (S.rev !== rev) scheduleAutosave();
  }
}

function modal(title, bodyHtml, buttons) {
  return new Promise((res) => {
    const m = document.createElement("div");
    m.className = "modal-back";
    m.innerHTML = `<div class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle"><h2 id="modalTitle">${esc(title)}</h2><div class="modal-body">${bodyHtml}</div>
      <div class="row end">${buttons.map(([v, l, cls]) => `<button type="button" class="btn ${cls || ""}" data-v="${esc(v)}">${esc(l)}</button>`).join("")}</div></div>`;
    m.querySelectorAll("[data-v]").forEach((b) => b.onclick = () => {
      modal.values = Object.fromEntries([...m.querySelectorAll("input[id], select[id], textarea[id]")].map((x) => [x.id, x.type === "checkbox" ? x.checked : x.value]));
      m.remove();
      res(b.dataset.v);
    });
    m.addEventListener("keydown", (ev) => { if (ev.key === "Escape") m.querySelector('[data-v="cancel"]')?.click(); if (ev.key === "Enter" && ev.target.tagName === "INPUT") m.querySelector(".btn.primary")?.click(); });
    document.body.appendChild(m);
    const first = m.querySelector("input, select, textarea") || m.querySelector(".btn.primary");
    if (first) first.focus();
  });
}

async function offerRecovery() {
  let r = null;
  try { r = (await api("/api/recovery")).recovery; } catch (_) { return false; }
  if (!r) return false;
  const when = new Date(r.time * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  const v = await modal("Recover unsaved work?", `<p>simtool was closed with unsaved changes in <b>${esc(r.project_name || r.name)}</b>.
    A recovery copy from <b>${esc(when)}</b> is available.</p>${r.path ? `<p class="hint">Its file: ${esc(r.path)}. The file is not changed until you save.</p>` : '<p class="hint">This project was not saved to a file yet.</p>'}`,
  [["discard", "Discard the copy", "ghost"], ["restore", "Restore", "primary"]]);
  if (v !== "restore") { api("/api/recovery/clear").catch(() => {}); return false; }
  setProject(r.project, r.name, r.path);
  S.dirty = true;
  S.rev = 1;
  renderHeader();
  showNotes(r.notes, "Unsaved work restored: save it to keep it");
  return true;
}

function confirmDiscard() { return !S.dirty || confirm("There are unsaved changes. Continue anyway?"); }

function applyTheme(t) {
  const c = t.colors || {};
  const map = { primary: "--primary", accent: "--accent", surface: "--surface", background: "--background", ink: "--ink" };
  const dark = document.documentElement.dataset.theme === "dark";            // REQ-GEN-064: the dark theme keeps its own
  for (const [k, v] of Object.entries(map)) {
    if (dark && k !== "primary" && k !== "accent") document.documentElement.style.removeProperty(v);
    else if (c[k]) document.documentElement.style.setProperty(v, c[k]);
  }
  document.title = `${t.product_name || "simtool"} ${S.info.version}`;
  try { window.pywebview && window.pywebview.api && window.pywebview.api.paint_frame && window.pywebview.api.paint_frame(); }
  catch (_) { /* browser mode or old window: the frame stays as it is */ }     // REQ-GEN-050
}

async function loadSettings() {
  const s = await api("/api/settings");
  S.theme = s.theme;
  S.hasLogo = s.has_logo;
  S.welcome = s.welcome || [];
  S.font = s.font || {};
  S.userName = s.user_name || ""; S.computerUser = s.computer_user || "";
  S.logoV = Date.now();
  let fav = document.querySelector("link[rel='icon']");          // the company logo as icon of the page
  if (S.hasLogo) {
    if (!fav) { fav = document.createElement("link"); fav.rel = "icon"; document.head.appendChild(fav); }
    fav.href = `/branding/logo?v=${S.logoV}`;
  } else if (fav) fav.remove();
  S.defaults = s.defaults;
  S.defaultSeries = s.default_series;
  applyTheme(s.theme);
  return s;
}

async function openFile() {
  if (!confirmDiscard()) return;
  S.opening = true;
  try {
    if (desktop()) {
      S.dialogOpen = true;
      let p = null;
      try { p = await window.pywebview.api.pick_project_open(); } finally { S.dialogOpen = false; }
      if (!p) return;
      const r = await busy("Opening…", () => api("/api/file/open", { path: p }));
      if (r) { setProject(r.project, r.filename, r.path); showNotes(r.notes, `Opened ${r.path}`); rememberProject(r.text); }
      return;
    }
    let f = null, handle = null;
    if (window.showOpenFilePicker) {
      try {
        [handle] = await window.showOpenFilePicker({ types: [{ description: "simtool project", accept: { "application/x-simtool": FT.project } }] });
        const file = await handle.getFile();
        f = { name: file.name, data: await file.text() };
      } catch (e) { if (e.name === "AbortError") return; handle = null; f = await pickFile(ftAccept("project"), false); }
    } else f = await pickFile(ftAccept("project"), false);
    if (!f) return;
    const r = await busy("Opening…", () => api("/api/open", { text: f.data }));
    if (r) { setProject(r.project, f.name, null, handle); showNotes(r.notes, `Opened ${f.name}`); rememberProject(f.data); }
  } finally {
    S.opening = false;
    if (S.route === "home") refresh();
  }
}

async function newProject() {
  if (!confirmDiscard()) return;
  const type = await pickVehicleType(null, "New project: choose the vehicle");     // REQ-VEH-087
  if (!type) return;
  const r = await busy("Creating project…", () => api("/api/new", { type }));
  if (r) { setProject(r.project, r.filename); go("veh.layout"); }
}

async function openExample(file = "example_project.yaml") {
  if (!confirmDiscard()) return;
  const r = await busy("Loading example…", () => api("/api/example", { file }));
  if (r) { setProject(r.project, r.filename); showNotes(r.notes); }
}

/* ------------------------------------------------------------------ keyboard shortcuts (REQ-GEN-048)
   They never act while typing in a field, except save, undo and redo; undo and redo inside a field that is being
   edited undo the typing first (the field's own undo). */
const SHORTCUTS = [
  ["Alt+F · Alt+E · Alt+V · Alt+R · Alt+H", "Open the File, Edit, View, Run or Help menu (arrows move, Enter runs, Esc closes)"],
  ["Ctrl+K", "Find a page, an object or an action"], ["Ctrl+C", "Copy the table under the mouse (when no text is selected), to paste into Excel or Word"], ["Ctrl+S", "Save"], ["Ctrl+Shift+S", "Save as another file"],
  ["Ctrl+O", "Open a project"], ["Ctrl+Z", "Undo"], ["Ctrl+Y · Ctrl+Shift+Z", "Redo"],
  ["Ctrl+Enter", "Run the calculation of this page"], ["Delete", "Delete the selected component or link (diagrams)"],
  ["R · Shift+R", "Rotate the selected component 90° (power architecture)"], ["? · Ctrl+/", "This list of shortcuts"],
  ["Ctrl+\\", "Open or close the split view (data and results side by side)"],
  ["Ctrl+M", "Open or close the team chat (bugs, improvements, new functionality)"],
  ["Ctrl+= · Ctrl+− · Ctrl+0", "Zoom in, zoom out, actual size (also Ctrl + mouse wheel)"],
  ["Ctrl+click · Shift+click · Ctrl+A", "Select several simulation cases (or all) to change them at once"],
  ["Esc", "Close a window, the search or a help; back to one simulation case"],
];
const RUN_BUTTONS = ["swRun", "csRun", "prRun", "trRun", "hrRun", "srRun", "lnRun", "msRun"];

function typing() {
  const a = document.activeElement;
  return !!a && (a.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(a.tagName));
}

function fieldEdited() {               // a text field with typing not yet committed: its own undo first
  const a = document.activeElement;
  return !!a && ["INPUT", "TEXTAREA"].includes(a.tagName) && a.value !== a.defaultValue;
}

function onShortcut(ev) {
  const k = ev.key.toLowerCase(), mod = ev.ctrlKey || ev.metaKey;
  if (mod && k === "s") { ev.preventDefault(); saveProject(ev.shiftKey); return; }
  if (mod && !ev.shiftKey && k === "z") { if (fieldEdited()) return; ev.preventDefault(); undo(); return; }
  if (mod && (k === "y" || (ev.shiftKey && k === "z"))) { if (fieldEdited()) return; ev.preventDefault(); redo(); return; }
  if (ev.key === "Escape") { hideHelp(); paletteClose(); if (S.route === "perf.cases" && typeof csMultiClear === "function") csMultiClear(); return; }
  if (typing() || document.querySelector(".modal-back")) return;
  if (mod && k === "a" && S.route === "perf.cases" && typeof csSelectAll === "function") { ev.preventDefault(); csSelectAll(); return; }   // REQ-PERF-097
  if (mod && k === "k") { ev.preventDefault(); paletteOpen(); return; }
  if (mod && k === "o") { ev.preventDefault(); openFile(); return; }
  if ((mod && k === "/") || (!mod && ev.key === "?")) { ev.preventDefault(); shortcutsShow(); return; }
  if (mod && ev.key === "Enter") {
    const b = RUN_BUTTONS.map((id) => $(id)).find((x) => x && !x.disabled);
    if (b) { ev.preventDefault(); b.click(); }
  }
}

function shortcutsShow() {
  modal("Keyboard shortcuts", `<table class="table compact keys">${SHORTCUTS.map(([k, w]) => `<tr><td class="nowrap">${k.split(" · ").map((x) => `<kbd>${esc(x)}</kbd>`).join(" ")}</td><td>${esc(w)}</td></tr>`).join("")}</table>`,
    [["cancel", "Close", "primary"]]);
}

function initShell() {
  if (typeof initMenubar === "function") initMenubar();
  document.addEventListener("click", (ev) => {
    const a = ev.target.closest("[data-act]");
    if (!a) return;
    if (a.dataset.act === "open") openFile();
    if (a.dataset.act === "save") saveProject();
    if (a.dataset.act === "saveas") saveProject(true);
    if (a.dataset.act === "new") newProject();
    if (a.dataset.act === "close") closeProject();
    if (a.dataset.act === "example") openExample();
    if (a.dataset.act === "tour") tourStart();                                       // REQ-GEN-067
    if (a.dataset.act === "tour-no") { tourDone(); refresh(); }
    if (a.dataset.act === "guide") { setGuide(true); renderGuide(); renderHeader(); }
    if (a.dataset.act === "undo") undo();
    if (a.dataset.act === "redo") redo();
    if (a.dataset.act === "palette") paletteOpen();
    if (a.dataset.act === "keys") shortcutsShow();
  });
  document.addEventListener("keydown", onShortcut);
  window.addEventListener("beforeunload", (ev) => { if (S.dirty) { ev.preventDefault(); ev.returnValue = ""; } });
}

async function init() {
  initShell();
  const [info, lib] = await Promise.all([fetch("/api/info").then((r) => r.json()), fetch("/api/library").then((r) => r.json())]);
  S.info = info;
  S.lib = lib;
  await loadSettings();
  let r = null;
  try {                                    // an instance that already holds a project (REQ-AST-018/020): show it
    const st = await api("/api/live/state");
    S.instance = st.instance;
    if (st.project) {
      S.route = "home";
      setProject(st.project, st.name || "project.simtool", st.path);
      if (st.rev > st.saved_rev) { S.dirty = true; S.rev = 1; renderHeader(); }
      return;
    }
  } catch (_) { /* older server or no instance data */ }
  // No project is opened on its own: the welcome screen lets the user choose one (REQ-GEN-039)
  S.project = null;
  go("welcome");
  await offerRecovery();
}
window.addEventListener("DOMContentLoaded", init);
