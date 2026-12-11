/* Energy management strategies (REQ-VEH-052…054, REQ-VEH-079…086): state machines of the vehicle control unit, kept in
   the project (vehicle.energy_strategies) and edited with forms in four steps (states, conditions, transitions, diagram &
   check); the file text is only shown on request. Each Performance case chooses one strategy. */

const ST_COLORS = ["#12866B", "#C77D12", "#0B5CAD", "#8250DF", "#B3392F", "#1B7C83", "#9A6700", "#BF3989"];

function vehStrategies() {
  const v = S.project.vehicle;
  if (!Array.isArray(v.energy_strategies)) v.energy_strategies = [];
  return v.energy_strategies;
}
const stColor = (i) => ST_COLORS[i % ST_COLORS.length];
const stCases = (name) => (S.project.performance.cases || []).filter((c) => (c.energy_strategy || "") === name);
const stFile = (s, ext) => `${(s.name || "strategy").replace(/[^A-Za-z0-9_.-]+/g, "_")}${ext}`;
const stNodes = () => ((S.project.architecture || {}).nodes || []);
const stBats = () => stNodes().filter((n) => n.type === "traction_battery").map((n) => ({ id: n.id, name: n.name || n.id }));
const stBatMap = () => Object.fromEntries(stBats().map((b) => [b.id, b.name]));
const stSources = () => ({ line: stNodes().some((n) => n.type === "pantograph"), battery: stBats().length > 0,
  diesel: stNodes().some((n) => n.type === "diesel_engine") });
const stStateColor = (s, name) => stColor(Object.keys(s.states).indexOf(name));
const stIsProt = (t) => Number(t.priority) < 10;
const stParVal = (s, v) => (typeof v === "string" && s.parameters[v]) ? s.parameters[v].value : v;

/* Signals for people (REQ-VEH-081): grouped by component; the battery ones can point to one battery. */
const ST_SIG = {
  soc: ["SOC", "%"], t_batt: ["Cell temperature", "°C"], p_batt: ["Power", "kW"], line_available: ["Catenary available", ""],
  u_line: ["Line voltage", "V"], diesel_on: ["Diesel running", ""], notch: ["Notch", ""], p_diesel: ["Diesel power", "kW"],
  fuel_l: ["Fuel used", "L"], p_demand: ["Power demand", "kW"], p_aux: ["Auxiliary power", "kW"], v_kmh: ["Speed", "km/h"],
  x_km: ["Position", "km"], t_s: ["Time from the start", "s"], time_in_state_s: ["Time in the state", "s"],
};
const ST_BOOL = ["line_available", "diesel_on"];
const ST_ALL = { soc: "Lowest SOC", t_batt: "Highest cell temperature", p_batt: "Power of the batteries" };
const ST_OPS = [["<", "is below"], ["<=", "is at most"], [">", "is above"], [">=", "is at least"], ["==", "is"], ["!=", "is not"]];
const ST_OPW = { "<": "below", "<=": "at most", ">": "above", ">=": "at least", "==": "is", "!=": "is not" };
const ST_REGEN = [["battery_then_line", "Battery, then line"], ["line_then_battery", "Line, then battery"], ["battery", "Battery (rest to rheostat)"],
  ["line", "Line"], ["none", "Rheostat"]];
const ST_AUX = [["traction", "With traction"], ["line", "Line"], ["battery", "Battery"], ["diesel", "Diesel"]];

function stSignalGroups() {
  const g = [];
  for (const b of stBats()) g.push([`🔋 ${b.name}`, ["soc", "t_batt", "p_batt"].map((k) => [`${k}@${b.id}`, ST_SIG[k][0]])]);
  if (stBats().length) g.push(["🔋 All batteries", Object.entries(ST_ALL).map(([k, l]) => [k, l])]);
  g.push(["⚡ Line", [["line_available", ST_SIG.line_available[0]], ["u_line", ST_SIG.u_line[0]]]]);
  if (stSources().diesel) g.push(["⛽ Diesel", ["diesel_on", "notch", "p_diesel", "fuel_l"].map((k) => [k, ST_SIG[k][0]])]);
  g.push(["🚆 Train and run", ["p_demand", "p_aux", "v_kmh", "x_km", "t_s", "time_in_state_s"].map((k) => [k, ST_SIG[k][0]])]);
  return g;
}

function stItemText(s, it) {
  const names = stBatMap();
  let lab = it.of ? `${ST_SIG[it.signal] ? ST_SIG[it.signal][0] : it.signal} of ${names[it.of] || it.of + " (missing)"}`
    : (stBats().length > 1 && ST_ALL[it.signal]) ? ST_ALL[it.signal] : (ST_SIG[it.signal] || [it.signal])[0];
  if (ST_BOOL.includes(it.signal)) return `<b>${esc(lab)}</b>: ${(it.value === true) === (it.op === "==") ? "yes" : "no"}`;
  const unit = (ST_SIG[it.signal] || ["", ""])[1];
  const v = typeof it.value === "string" ? `${esc(it.value)} (${fmt(stParVal(s, it.value), 0)} ${esc(unit)})` : `${fmt(it.value, 2).replace(/\.?0+$/, "")} ${esc(unit)}`;
  return `<b>${esc(lab)}</b> ${ST_OPW[it.op] || esc(it.op)} ${v}`;
}
function stCondText(s, c) {
  const t = (c.items || []).map((it) => stItemText(s, it)).join(c.match === "any" ? " <i>or</i> " : " <i>and</i> ");
  return t + (c.hold_s ? `, held for ${fmt(c.hold_s, 0)} s` : "");
}

/* A formula made only of conditions joined by «and» (each one or «not»): its parts, or null. */
function stWhenParts(s, when) {
  const w = String(when || "").trim().split(/\s+/).filter(Boolean);
  const out = [];
  for (let i = 0; i < w.length;) {
    let neg = false;
    if (w[i] === "not") { neg = true; i++; }
    if (!(w[i] in (s.conditions || {}))) return null;
    out.push({ c: w[i], neg }); i++;
    if (i < w.length) { if (w[i] !== "and") return null; i++; if (i >= w.length) return null; }
  }
  return out.length ? out : null;
}
function stWhenHtml(s, when) {           // conditions as chips, the rest of a formula as it is written
  const conds = s.conditions || {};
  return String(when || "").replace(/\(/g, " ( ").replace(/\)/g, " ) ").split(/\s+/).filter(Boolean).map((w) =>
    conds[w] ? `<span class="st-chip" title="${esc(w)}">${esc(conds[w].name)}</span>`
      : ["and", "or", "not"].includes(w) ? `<span class="muted">${w}</span>` : `<span class="mono">${esc(w)}</span>`).join(" ");
}

/* Every change goes through here: undo step, project marked, page drawn again (the check follows by itself). */
function stChange(label, fn) {
  histNext(label);
  fn();
  markDirty("perf");
  refresh();
}
function stCur() { const ss = vehStrategies(); return ss[S.ui.stSel]; }
function stNorm(s) {                     // keys the forms rely on
  s.parameters = s.parameters || {}; s.states = s.states || {}; s.transitions = s.transitions || [];
  s.conditions = s.conditions || {}; s.layout = s.layout || {}; s.sysfd = s.sysfd || { document: "", version: "" };
  for (const t of s.transitions) { if (!Array.isArray(t.from)) t.from = t.from === "*" ? ["*"] : [t.from]; if (t.priority === undefined) t.priority = 10; }
  return s;
}
function stRenumber(s) {                 // the order of the rows is the priority; protections always first (REQ-VEH-082)
  const ord = [...s.transitions].sort((a, b) => a.priority - b.priority);
  const prot = ord.filter(stIsProt), norm = ord.filter((t) => !stIsProt(t));
  prot.forEach((t, i) => { t.priority = Math.min(i, 9); });
  norm.forEach((t, i) => { t.priority = 10 + i; });
  s.transitions = [...prot, ...norm];
}
const stNewId = (taken, pre) => { let i = 1; while (taken.includes(`${pre}${i}`) || taken.includes(`${pre}${String(i).padStart(2, "0")}`)) i++; return pre === "T" ? `T${String(i).padStart(2, "0")}` : `${pre}${i}`; };

/* A value typed as a number or chosen among the parameters (REQ-VEH-080): number → number, name → name, empty → null. */
function stValIn(s, attr, v, label, width = 110, unit = "") {
  const hint = typeof v === "string" && s.parameters[v] ? `<span class="muted st-hint">= ${fmt(s.parameters[v].value, 0)} ${esc(s.parameters[v].unit || unit)}</span>` : unit ? `<span class="muted">${esc(unit)}</span>` : "";
  return `<input type="text" class="st-val${typeof v === "string" ? " par" : ""}" ${attr} value="${esc(v ?? "")}" list="stPars" placeholder="no limit" aria-label="${esc(label)}" style="width:${width}px">${hint}`;
}
function stParse(s, raw) {
  const t = String(raw || "").trim();
  if (!t) return null;
  if (t in s.parameters) return t;
  const n = Number(t.replace(",", "."));
  if (Number.isFinite(n)) return n;
  toast(`«${t}» is not a number or a parameter of the strategy`, "warn");
  return undefined;
}

/* --------------------------------------------------------------------------- page */
page("veh.energy", {
  render(el) {
    const ss = vehStrategies();
    if (S.ui.stSel === undefined || S.ui.stSel >= ss.length) S.ui.stSel = ss.length ? 0 : -1;
    S.ui.stStep = S.ui.stStep || 1;
    if (!ss.length || S.ui.stTpl) { stTemplatesPage(el); return; }
    const s = stNorm(ss[S.ui.stSel]);
    const rev = stReviewOf(s);
    const nStates = Object.keys(s.states).length, nCond = Object.keys(s.conditions).length;
    const badge = (n, bad) => `<span class="tag ${bad ? "bad" : "ok"}">${bad ? "!" : "✓"} ${n}</span>`;
    const err = rev ? rev.errors.length : 0, warn = rev ? rev.warnings.length : 0;
    const stepsHtml = [["States", "Who feeds traction and auxiliaries", badge(nStates, false)],
      ["Conditions", "Readable checks on the signals", badge(nCond, false)],
      ["Transitions", "When the state changes", `<span class="tag">${s.transitions.length}</span>`],
      ["Diagram & check", "See it and try it", !rev ? '<span class="tag">…</span>' : err ? `<span class="tag bad">${err} problem${err > 1 ? "s" : ""}</span>` : warn ? `<span class="tag warn">${warn} warning${warn > 1 ? "s" : ""}</span>` : '<span class="tag ok">✓ ready</span>']]
      .map(([t, sub, b], i) => `<button type="button" class="st-step${S.ui.stStep === i + 1 ? " on" : ""}" data-ststep="${i + 1}" role="tab" aria-selected="${S.ui.stStep === i + 1}">
        <span class="n">${i + 1}</span><span class="tx">${t}<small>${sub}</small></span>${b}</button>`).join("");
    el.innerHTML = pageHead("Energy management", "How the vehicle chooses its energy sources: states, the conditions that change them, and the transitions. Each simulation case chooses one strategy.",
      `<select id="stPick" aria-label="Strategy" class="st-pick">${ss.map((x, i) => `<option value="${i}" ${i === S.ui.stSel ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>
       <button type="button" class="btn" id="stNewBtn">New strategy…</button><button type="button" class="btn" id="stMore" aria-haspopup="menu" aria-label="More actions">⋯</button>`) + `
      <datalist id="stPars">${Object.entries(s.parameters).map(([k, p]) => `<option value="${esc(k)}">${esc(`${fmt(p.value, 0)} ${p.unit || ""} ${p.description || ""}`)}</option>`).join("")}</datalist>
      <div class="st-steps" role="tablist">${stepsHtml}</div>
      ${rev && err && S.ui.stStep !== 4 ? `<div class="banner warn">${err} problem${err > 1 ? "s" : ""}: the cases that use this strategy do not start until they are fixed. <a href="#" data-ststep="4">See them in «Diagram & check»</a></div>` : ""}
      <div id="stBody"></div>
      <details class="card st-pars" ${S.ui.stParOpen ? "open" : ""}><summary class="card-head"><span class="card-title">Parameters (${Object.keys(s.parameters).length})</span><span class="muted">values used by name in states and conditions, calibrated in one place</span></summary>${stParsHtml(s)}</details>
      <div class="muted st-foot">Used by the cases: ${esc(stCases(s.name).map((c) => c.id).join(", ") || "none yet (Performance → Simulation cases, «Energy strategy»)")}</div>`;
    const body = $("stBody");
    [stStatesHtml, stCondsHtml, stTransHtml, stCheckHtml][S.ui.stStep - 1](body, s, rev);
    el.querySelectorAll("[data-ststep]").forEach((b) => b.onclick = (e) => { e.preventDefault(); S.ui.stStep = Number(b.dataset.ststep); refresh(); });
    $("stPick").onchange = () => { S.ui.stSel = Number($("stPick").value); S.ui.stCond = null; S.ui.stTrEdit = null; refresh(); };
    $("stNewBtn").onclick = () => { S.ui.stTpl = true; refresh(); };
    $("stMore").onclick = (e) => stMenu(e.currentTarget, s);
    el.querySelector(".st-pars").addEventListener("toggle", (e) => { S.ui.stParOpen = e.target.open; });
    stParsWire(el, s);
  },
});

/* The check of the strategy, asked to the server when the strategy changed (REQ-VEH-083). */
function stReviewOf(s) {
  const key = JSON.stringify([s, stBatMap()]);
  if (S.ui.stRevKey === key) return S.ui.stRev;
  if (S.ui.stRevAsk !== key) {
    S.ui.stRevAsk = key;
    api("/api/strategy/review", { strategy: s, batteries: stBatMap() }).then((r) => {
      if (S.ui.stRevAsk !== key) return;
      S.ui.stRev = r; S.ui.stRevKey = key;
      if (S.route === "veh.energy") { const sc = ($("page") || {}).scrollTop || 0, y = window.scrollY; refresh(); if ($("page")) $("page").scrollTop = sc; window.scrollTo(0, y); }
    }).catch((e) => { S.ui.stRev = { errors: [e.message], warnings: [], infos: [], sentences: {} }; S.ui.stRevKey = key; });
  }
  return S.ui.stRev || null;                  // the last check while the new one is on its way
}

function stMenu(btn, s) {
  document.querySelectorAll(".st-menu").forEach((m) => m.remove());
  const items = [["Rename…", "ren"], ["Duplicate", "dup"], ["Delete", "del"], null, ["Import .simsys…", "imp"], ["Export .simsys", "exp"], ["View as file", "file"], null,
    ["Export requirements (.md)", "rmd"], ["Export requirements (.csv)", "rcsv"]];
  const m = document.createElement("div");
  m.className = "st-menu"; m.setAttribute("role", "menu");
  m.innerHTML = items.map((x) => x ? `<button type="button" role="menuitem" data-stm="${x[1]}">${x[0]}</button>` : "<hr>").join("");
  document.body.appendChild(m);
  const r = btn.getBoundingClientRect();
  m.style.top = `${r.bottom + 4 + window.scrollY}px`; m.style.left = `${Math.max(8, r.right - 240)}px`;
  const close = () => { m.remove(); document.removeEventListener("click", outside, true); };
  const outside = (e) => { if (!m.contains(e.target)) close(); };
  setTimeout(() => document.addEventListener("click", outside, true), 0);
  m.querySelectorAll("[data-stm]").forEach((b) => b.onclick = () => { close(); stMenuAct(b.dataset.stm, s); });
}

async function stMenuAct(k, s) {
  const ss = vehStrategies(), i = S.ui.stSel;
  const dl = async (path, ext, what) => { const b = await busy(`Writing ${what}…`, () => api(path, { strategy: s })); if (b) download(b, stFile(s, ext)); };
  if (k === "ren") {
    const nm = (prompt("Name of the strategy", s.name) || "").trim();
    if (!nm || nm === s.name) return;
    if (ss.some((x) => x !== s && x.name === nm)) { toast(`Another strategy is called «${nm}»`, "warn"); return; }
    stChange(`rename strategy ${s.name}`, () => { for (const c of stCases(s.name)) c.energy_strategy = nm; s.name = nm; });
  } else if (k === "dup") {
    const c = clone(s); let n = 2; const base = `${s.name} (copy)`; c.name = base;
    while (ss.some((x) => x.name === c.name)) c.name = `${base} ${n++}`;
    stChange(`duplicate strategy ${s.name}`, () => { ss.splice(i + 1, 0, c); S.ui.stSel = i + 1; });
  } else if (k === "del") {
    const used = stCases(s.name);
    if (!confirm(`Delete the strategy «${s.name}»?${used.length ? ` The cases ${used.map((c) => c.id).join(", ")} will use none.` : ""}`)) return;
    stChange(`delete strategy ${s.name}`, () => { for (const c of used) c.energy_strategy = ""; ss.splice(i, 1); S.ui.stSel = Math.min(i, ss.length - 1); });
  } else if (k === "imp") {
    const f = await pickFile(ftAccept("strategy"), true);
    if (!f) return;
    const r = await busy("Checking the file…", () => api("/api/strategy/import", { data: f.data }));
    if (r) stAdd(r);
  } else if (k === "exp") {
    if (S.ui.stRev && S.ui.stRev.errors.length) { toast("Fix the problems of the strategy first (Diagram & check)", "warn"); return; }
    dl("/api/strategy/export", ".simsys", "the file");
  } else if (k === "file") {
    const b = await api("/api/strategy/export", { strategy: s }).catch((e) => { toast(e.message, "warn"); return null; });
    if (!b) return;
    const txt = await b.text();
    stDialog(`${esc(s.name)} · as a file (simtool-strategy-1)`, `<p class="hint">Read-only: the strategy is edited with the forms of this page. Copy it or export it with «Export .simsys».</p><textarea readonly rows="24" spellcheck="false" class="mono" style="width:100%">${esc(txt)}</textarea>`);
  } else if (k === "rmd") dl("/api/strategy/requirements_md", "_requirements.md", "the requirements");
  else if (k === "rcsv") dl("/api/strategy/requirements_csv", "_requirements.csv", "the requirements");
}

function stDialog(title, html) {
  const back = document.createElement("div");
  back.className = "modal-back";
  back.innerHTML = `<div class="modal" role="dialog" aria-label="${title}" style="width:min(900px,94vw)"><div class="row"><b>${title}</b><span class="grow"></span><button type="button" class="btn small" data-x>Close</button></div>${html}</div>`;
  document.body.appendChild(back);
  const close = () => back.remove();
  back.querySelector("[data-x]").onclick = close;
  back.addEventListener("click", (e) => { if (e.target === back) close(); });
}

function stAdd(r) {
  if (!r) return;
  if (r.problems) { toast(`The file has ${r.problems.length} problem(s): nothing was added. ${r.problems.slice(0, 3).join("; ")}`, "warn", 9000); return; }
  const ss = vehStrategies();
  let s = r.strategy, n = 2; const base = s.name;
  while (ss.some((x) => x.name === s.name)) s.name = `${base} (${n++})`;
  stChange(`add strategy ${s.name}`, () => { ss.push(s); S.ui.stSel = ss.length - 1; S.ui.stTpl = false; S.ui.stStep = 1; });
  toast(`Strategy «${s.name}» added`, "ok");
}

/* --------------------------------------------------------------------------- templates (REQ-VEH-084) */
function stTemplatesPage(el) {
  const src = stSources(), bats = stBats();
  const has = (on, cls, txt) => `<span class="st-pill ${cls}${on ? "" : " off"}">${txt}</span>`;
  el.innerHTML = pageHead(vehStrategies().length ? "New energy strategy" : "Energy management",
    "Start from a typical strategy for your vehicle and adjust it, or from an empty one. Everything can be changed later.",
    vehStrategies().length ? '<button type="button" class="btn" id="stTplBack">Back to the strategies</button>' : `<button type="button" class="btn" id="stTplImp">Import .simsys…</button>`) + `
    <div class="card st-have"><div class="row"><b>Your vehicle has:</b>
      ${has(src.line, "line", `⚡ ${src.line ? "Pantograph" : "No pantograph"}`)}
      ${bats.length ? bats.map((b) => has(true, "bat", `🔋 ${esc(b.name)}`)).join("") : has(false, "bat", "🔋 No traction battery")}
      ${has(src.diesel, "die", `⛽ ${src.diesel ? "Diesel genset" : "No diesel genset"}`)}
      <span class="grow"></span><span class="muted">The templates that fit these sources come first.</span></div></div>
    <div id="stTplGrid" class="st-tpl-grid"><p class="muted">Loading the templates…</p></div>
    <div id="stTplVals"></div>`;
  if ($("stTplBack")) $("stTplBack").onclick = () => { S.ui.stTpl = false; refresh(); };
  if ($("stTplImp")) $("stTplImp").onclick = () => stMenuAct("imp", null);
  api("/api/strategy/templates", { sources: src }).then((r) => {
    if (!$("stTplGrid")) return;
    const ts = r.templates;
    S.ui.stTplSel = S.ui.stTplSel && ts.some((t) => t.id === S.ui.stTplSel) ? S.ui.stTplSel : ts[0].id;
    const icon = { line: "⚡", battery: "🔋", diesel: "⛽" };
    $("stTplGrid").innerHTML = ts.map((t) => `<button type="button" class="st-tpl${t.id === S.ui.stTplSel ? " on" : ""}${t.fits ? "" : " nofit"}" data-tpl="${t.id}">
      <span class="ic">${t.needs.length ? t.needs.map((n) => icon[n]).join("") : "＋"}</span><b>${esc(t.title)}</b><span class="muted">${esc(t.description)}</span>
      ${t.fits ? "" : `<span class="tag warn">needs ${t.needs.filter((n) => !src[n]).join(" and ")}</span>`}</button>`).join("");
    const draw = () => {
      const t = ts.find((x) => x.id === S.ui.stTplSel);
      $("stTplVals").innerHTML = `<div class="card"><div class="card-head"><span class="card-title">Adjust before creating</span><span class="muted">the main values of «${esc(t.title)}» (they become parameters of the strategy)</span></div>
        <div class="card-body st-tpl-vals">${t.values.map((v) => `<label>${esc(v.label)} <input type="number" step="any" data-tplv="${v.key}" value="${v.value}" style="width:90px"> <span class="muted">${esc(v.unit)}</span></label>`).join("") || '<span class="muted">Nothing to adjust.</span>'}
        <span class="grow"></span><label>Name <input type="text" id="stTplName" value="${esc(t.title)}" style="width:220px"></label><button type="button" class="btn primary" id="stTplGo">Create strategy</button></div></div>`;
      $("stTplGo").onclick = async () => {
        const values = {};
        document.querySelectorAll("[data-tplv]").forEach((i) => { values[i.dataset.tplv] = Number(i.value); });
        const r2 = await busy("Creating the strategy…", () => api("/api/strategy/template", { id: t.id, values, name: $("stTplName").value.trim() || t.title }));
        if (r2) stAdd(r2);
      };
    };
    $("stTplGrid").querySelectorAll("[data-tpl]").forEach((b) => b.onclick = () => {
      S.ui.stTplSel = b.dataset.tpl;
      $("stTplGrid").querySelectorAll("[data-tpl]").forEach((x) => x.classList.toggle("on", x === b));
      draw();
    });
    draw();
  }).catch((e) => { if ($("stTplGrid")) $("stTplGrid").innerHTML = `<p class="banner warn">${esc(e.message)}</p>`; });
}

/* --------------------------------------------------------------------------- step 1: states (REQ-VEH-080) */
function stFlowSvg(s, st) {
  const src = stSources();
  const usesLine = st.line !== false, bm = st.battery || "idle", dm = st.diesel || "off", af = st.aux_from || "traction";
  const lineTxt = !usesLine ? "not used" : st.line_limit_kW === null || st.line_limit_kW === undefined || st.line_limit_kW === "" ? "no limit" : `≤ ${fmt(stParVal(s, st.line_limit_kW), 0)} kW`;
  const batTxt = { discharge: !usesLine && dm === "off" ? "gives all" : st.priority === "battery" || (st.sources || [])[0] === "battery" ? "gives first" : "helps", charge: "charging", idle: af === "battery" ? "auxiliaries" : "idle" }[bm];
  const dslTxt = { off: "off", idle: "idle", notch: `notch ${stParVal(s, st.diesel_notch) ?? ""}`, follow: "follows" }[dm];
  const rows = [["line", "⚡ Line", usesLine && src.line, lineTxt, src.line], ["die", "⛽ Diesel", dm !== "off", dslTxt, src.diesel || dm !== "off"],
    ["bat", "🔋 Battery", bm !== "idle" || af === "battery", batTxt, src.battery || bm !== "idle"]].filter((r) => r[4]);
  const H = 30, G = 8, y = (i) => i * (H + G) + H / 2, h = Math.max(rows.length * (H + G) - G, 2 * H + 2 * G);
  const feeds = { line: usesLine, die: dm !== "off" && dm !== "idle", bat: bm === "discharge" };
  const auxSrc = af === "traction" ? null : { line: "line", battery: "bat", diesel: "die" }[af];
  const tY = h * 0.28, aY = h * 0.78;
  let svg = "";
  rows.forEach(([k], i) => {
    if (feeds[k] && rows[i][2] !== false) svg += `<path d="M2 ${y(i)} C 34 ${y(i)}, 34 ${tY}, 66 ${tY}" class="st-fl"/>`;
    if (auxSrc ? auxSrc === k : feeds[k]) svg += `<path d="M2 ${y(i)} C 34 ${y(i)}, 34 ${aY}, 66 ${aY}" class="st-fl aux"/>`;
  });
  if (bm === "charge") {
    const from = rows.findIndex((r) => r[0] === ((st.charge_from || "line") === "diesel" ? "die" : "line")), to = rows.findIndex((r) => r[0] === "bat");
    if (from >= 0 && to >= 0) svg = `<path d="M6 ${y(from) + 8} C 26 ${y(from) + 20}, 26 ${y(to) - 20}, 6 ${y(to) - 8}" class="st-fl ch"/>` + svg;
  }
  return `<div class="st-flow"><div class="st-src">${rows.map(([k, l, on, t]) => `<div class="st-pill ${k}${on ? "" : " off"}">${l}<span class="v">${esc(t)}</span></div>`).join("")}</div>
    <svg width="70" height="${h}" viewBox="0 0 70 ${h}" aria-hidden="true"><defs><marker id="stFa" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L10 5L0 10z" fill="#8792A2"/></marker></defs>${svg}</svg>
    <div class="st-dst" style="height:${h}px"><div class="st-pill tr" style="top:${tY - H / 2}px">🚆 Traction</div><div class="st-pill aux" style="top:${aY - H / 2}px">💡 Auxiliaries</div></div></div>`;
}

function stStatesHtml(box, s) {
  const src = stSources();
  const seg = (k, opts, cur) => `<span class="seg">${opts.map(([v, l]) => `<button type="button" data-stseg="${k}" data-v="${v}" class="${v === cur ? "on" : ""}">${l}</button>`).join("")}</span>`;
  const names = Object.keys(s.states);
  box.innerHTML = `<div class="st-cards">${names.map((n, i) => {
    const st = s.states[n], a = `data-st="${esc(n)}"`;
    const bm = st.battery || "idle", dm = st.diesel || "off";
    const order = (st.sources && st.sources.length ? st.sources : (st.priority === "battery" ? ["battery", "line"] : ["line", "battery"]).concat(dm !== "off" ? ["diesel"] : []))
      .filter((x) => x !== "diesel" || dm !== "off");
    const showDiesel = src.diesel || dm !== "off";
    return `<div class="st-card" ${a}><div class="hd"><span class="sw" style="background:${stColor(i)}"></span>
        <input type="text" class="nm" ${a} data-k="name" value="${esc(n)}" aria-label="Name of the state">
        ${n === s.initial ? '<span class="tag ok">initial</span>' : `<button type="button" class="btn small" ${a} data-act="initial">Make initial</button>`}
        <span class="grow"></span><label class="muted mono">SysFD <input type="text" ${a} data-k="sysfd" value="${esc(st.sysfd || "")}" style="width:78px" class="${st.sysfd ? "" : "missing"}" placeholder="§…" aria-label="SysFD reference of ${esc(n)}"></label>
        <button type="button" class="btn small" ${a} data-act="dup" title="Duplicate">⧉</button><button type="button" class="btn small danger" ${a} data-act="del" aria-label="Delete ${esc(n)}">×</button></div>
      <div class="bd"><input type="text" class="desc" ${a} data-k="description" value="${esc(st.description || "")}" placeholder="What happens in this state" aria-label="Description of ${esc(n)}">
        ${stFlowSvg(s, st)}
        <div class="st-row"><label>Line</label>${seg("line", [["1", "Used"], ["0", "Not used"]], st.line === false ? "0" : "1")}${st.line !== false ? `<span class="muted">limit</span>${stValIn(s, `${a} data-k="line_limit_kW"`, st.line_limit_kW, "Line limit (kW)", 110, "kW")}` : ""}</div>
        <div class="st-row"><label>Battery</label>${seg("battery", [["discharge", "Gives"], ["charge", "Charges"], ["idle", "Idle"]], bm)}</div>
        ${bm === "charge" ? `<div class="st-row"><label>Charging power</label>${stValIn(s, `${a} data-k="charge_kW"`, st.charge_kW, "Charging power (kW)", 110, "kW")}<span class="muted">from</span>${seg("charge_from", [["line", "Line"]].concat(showDiesel ? [["diesel", "Diesel"]] : []), st.charge_from || "line")}</div>` : ""}
        ${bm === "discharge" || showDiesel ? `<div class="st-row"><label>Order</label>${order.map((x, j) => `<span class="st-chip">${j + 1} ${{ line: "⚡ Line", battery: "🔋 Battery", diesel: "⛽ Diesel" }[x]}${j ? `<button type="button" class="st-mv" ${a} data-act="up" data-v="${x}" aria-label="Give earlier">◀</button>` : ""}</span>`).join("")}<span class="muted">who gives traction power first</span></div>` : ""}
        ${bm !== "idle" ? `<div class="st-row"><label>Battery limit</label>${stValIn(s, `${a} data-k="battery_limit_kW"`, st.battery_limit_kW, "Battery limit (kW)", 110, "kW")}</div>` : ""}
        ${showDiesel ? `<div class="st-row"><label>Diesel</label><select ${a} data-k="diesel" aria-label="Diesel">${opt([["off", "Off"], ["idle", "Idle"], ["notch", "Fixed notch"], ["follow", "Follows the demand"]], dm)}</select>
          ${dm === "notch" ? `<span class="muted">notch</span>${stValIn(s, `${a} data-k="diesel_notch"`, st.diesel_notch, "Notch", 60)}` : ""}${dm !== "off" ? `<span class="muted">limit</span>${stValIn(s, `${a} data-k="diesel_limit_kW"`, st.diesel_limit_kW, "Diesel limit (kW)", 90, "kW")}` : ""}</div>` : ""}
        <div class="st-row"><label>Auxiliaries</label><select ${a} data-k="aux_from" aria-label="Who feeds the auxiliaries">${opt(ST_AUX.filter(([v]) => v !== "diesel" || showDiesel), st.aux_from || "traction")}</select></div>
        <div class="st-row"><label>Braking energy</label><select ${a} data-k="regen" aria-label="Braking energy">${opt(ST_REGEN, st.regen || "battery_then_line")}</select></div>
      </div></div>`;
  }).join("")}
    <div class="st-card add"><button type="button" class="btn primary" id="stAddState">＋ Add state</button><span class="muted">or copy a typical one:</span>
      <div class="row center">${Object.keys(ST_TYPICAL).filter((k) => ST_TYPICAL[k].need.every((x) => src[x])).map((k) => `<button type="button" class="tag st-typ" data-typ="${esc(k)}">${esc(k)}</button>`).join("")}</div></div></div>`;
  const get = (n) => s.states[n];
  box.querySelectorAll("[data-stseg]").forEach((b) => b.onclick = () => {
    const n = b.closest("[data-st]").dataset.st, k = b.dataset.stseg, v = b.dataset.v, st = get(n);
    stChange(`${n}: ${k}`, () => {
      if (k === "line") st.line = v === "1";
      else if (k === "battery") { st.battery = v; if (v === "charge" && (st.charge_kW === null || st.charge_kW === undefined)) st.charge_kW = 100; }
      else st[k] = v;
    });
  });
  box.querySelectorAll("input[data-k], select[data-k]").forEach((inp) => inp.onchange = () => {
    const n = inp.dataset.st, k = inp.dataset.k, st = get(n);
    if (k === "name") return stRenameState(s, n, inp.value.trim());
    if (["line_limit_kW", "charge_kW", "battery_limit_kW", "diesel_limit_kW", "diesel_notch"].includes(k)) {
      const v = stParse(s, inp.value);
      if (v === undefined) { inp.value = st[k] ?? ""; return; }
      return stChange(`${n}: ${k}`, () => { st[k] = v; });
    }
    stChange(`${n}: ${k}`, () => {
      st[k] = inp.value;
      if (k === "diesel" && inp.value === "notch" && (st.diesel_notch === null || st.diesel_notch === undefined)) st.diesel_notch = 1;
      if (k === "diesel" && inp.value !== "notch") st.diesel_notch = null;
    });
  });
  box.querySelectorAll("[data-act]").forEach((b) => b.onclick = () => {
    const n = b.dataset.st, act = b.dataset.act, st = get(n);
    if (act === "initial") stChange(`initial state ${n}`, () => { s.initial = n; });
    else if (act === "dup") stChange(`duplicate state ${n}`, () => { let m = `${n} (copy)`, i = 2; while (s.states[m]) m = `${n} (copy ${i++})`; s.states[m] = clone(st); });
    else if (act === "del") stDeleteState(s, n);
    else if (act === "up") {
      const dm = st.diesel || "off";
      const order = (st.sources && st.sources.length ? [...st.sources] : (st.priority === "battery" ? ["battery", "line"] : ["line", "battery"]).concat(dm !== "off" ? ["diesel"] : []));
      const j = order.indexOf(b.dataset.v);
      if (j > 0) { [order[j - 1], order[j]] = [order[j], order[j - 1]]; stChange(`${n}: order of the sources`, () => { st.sources = order; }); }
    }
  });
  $("stAddState").onclick = () => stAddState(s, "New state", { description: "", sysfd: "", line: true, line_limit_kW: null, battery: "idle", regen: "line" });
  box.querySelectorAll("[data-typ]").forEach((b) => b.onclick = () => stAddState(s, b.dataset.typ, clone(ST_TYPICAL[b.dataset.typ].st)));
}

const ST_TYPICAL = {
  "Pure electric": { need: ["line"], st: { description: "The line powers the train.", sysfd: "", line: true, line_limit_kW: null, battery: "idle", regen: "line" } },
  "Battery only": { need: ["battery"], st: { description: "The battery alone.", sysfd: "", line: false, battery: "discharge", regen: "battery" } },
  "Line + charging": { need: ["line", "battery"], st: { description: "The line powers the train and charges the battery.", sysfd: "", line: true, line_limit_kW: null, battery: "charge", charge_kW: 100, regen: "battery_then_line" } },
  "Diesel only": { need: ["diesel"], st: { description: "The diesel follows the demand.", sysfd: "", line: false, battery: "idle", diesel: "follow", regen: "none" } },
  "Diesel + charging": { need: ["diesel", "battery"], st: { description: "The diesel feeds the train and charges the battery.", sysfd: "", line: false, battery: "charge", charge_kW: 100, charge_from: "diesel", diesel: "follow", sources: ["diesel"], regen: "battery" } },
  "Stand-by at a station": { need: ["battery"], st: { description: "Stopped: the battery feeds the auxiliaries, the diesel is off.", sysfd: "", line: false, battery: "idle", diesel: "off", aux_from: "battery", regen: "battery" } },
};

function stAddState(s, base, st) {
  let n = base, i = 2;
  while (s.states[n]) n = `${base} ${i++}`;
  stChange(`add state ${n}`, () => { s.states[n] = st; if (!s.initial) s.initial = n; });
}
function stRenameState(s, old, nw) {
  if (!nw || nw === old) { refresh(); return; }
  if (s.states[nw]) { toast(`A state is already called «${nw}»`, "warn"); refresh(); return; }
  stChange(`rename state ${old}`, () => {
    s.states = Object.fromEntries(Object.entries(s.states).map(([k, v]) => [k === old ? nw : k, v]));
    if (s.initial === old) s.initial = nw;
    for (const t of s.transitions) { t.from = t.from.map((f) => f === old ? nw : f); if (t.to === old) t.to = nw; }
    if (s.layout[old]) { s.layout[nw] = s.layout[old]; delete s.layout[old]; }
  });
}
function stDeleteState(s, n) {
  if (Object.keys(s.states).length <= 1) { toast("A strategy needs at least one state", "warn"); return; }
  const tr = s.transitions.filter((t) => t.to === n || (t.from.length === 1 && t.from[0] === n));
  if (!confirm(`Delete the state «${n}»?${tr.length ? ` The transitions ${tr.map((t) => t.id).join(", ")} go with it.` : ""}`)) return;
  stChange(`delete state ${n}`, () => {
    delete s.states[n]; delete s.layout[n];
    s.transitions = s.transitions.filter((t) => !tr.includes(t));
    for (const t of s.transitions) t.from = t.from.filter((f) => f !== n);
    if (s.initial === n) s.initial = Object.keys(s.states)[0];
  });
}

/* --------------------------------------------------------------------------- parameters */
function stParsHtml(s) {
  const used = (k) => {
    const u = [];
    for (const [n, st] of Object.entries(s.states)) if (Object.values(st).includes(k)) u.push(n);
    for (const [c, x] of Object.entries(s.conditions)) if (x.items.some((i) => i.value === k)) u.push(c);
    for (const t of s.transitions) if (String(t.when).split(/[^A-Za-z0-9_]+/).includes(k)) u.push(t.id);
    return u;
  };
  return `<div class="table-wrap"><table class="table"><thead><tr><th>Name</th><th class="num">Value</th><th>Unit</th><th>Description</th><th>Used by</th><th></th></tr></thead><tbody>
    ${Object.entries(s.parameters).map(([k, p]) => `<tr><td class="mono">${esc(k)}</td><td class="num"><input type="number" step="any" data-par="${esc(k)}" data-pk="value" value="${p.value}" style="width:90px" aria-label="Value of ${esc(k)}"></td>
      <td><input type="text" data-par="${esc(k)}" data-pk="unit" value="${esc(p.unit || "")}" style="width:60px" aria-label="Unit of ${esc(k)}"></td><td><input type="text" data-par="${esc(k)}" data-pk="description" value="${esc(p.description || "")}" style="width:100%" aria-label="Description of ${esc(k)}"></td>
      <td class="muted">${esc(used(k).join(", ") || "—")}</td><td><button type="button" class="btn small danger" data-pardel="${esc(k)}" aria-label="Delete ${esc(k)}">×</button></td></tr>`).join("")}
    </tbody></table></div><div class="card-foot"><input type="text" id="stParNew" placeholder="new_parameter" style="width:180px" aria-label="Name of a new parameter"><button type="button" class="btn small" id="stParAdd">Add parameter</button></div>`;
}
function stParsWire(el, s) {
  el.querySelectorAll("[data-par]").forEach((i) => i.onchange = () => {
    const p = s.parameters[i.dataset.par];
    stChange(`parameter ${i.dataset.par}`, () => { p[i.dataset.pk] = i.dataset.pk === "value" ? Number(i.value) : i.value; });
  });
  el.querySelectorAll("[data-pardel]").forEach((b) => b.onclick = () => stChange(`delete parameter ${b.dataset.pardel}`, () => { delete s.parameters[b.dataset.pardel]; }));
  const add = $("stParAdd");
  if (add) add.onclick = () => {
    const k = $("stParNew").value.trim();
    if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(k)) { toast("A parameter name is letters, digits and _ (not starting with a digit)", "warn"); return; }
    if (s.parameters[k] || ST_SIG[k] || s.conditions[k]) { toast(`«${k}» is already used`, "warn"); return; }
    S.ui.stParOpen = true;
    stChange(`add parameter ${k}`, () => { s.parameters[k] = { value: 0, unit: "", description: "" }; });
  };
}

/* --------------------------------------------------------------------------- step 2: conditions (REQ-VEH-081) */
function stUsedBy(s, cid) { return s.transitions.filter((t) => String(t.when).split(/[^A-Za-z0-9_]+/).includes(cid)).map((t) => t.id); }

function stCondsHtml(box, s) {
  const ids = Object.keys(s.conditions);
  if (!S.ui.stCond || !s.conditions[S.ui.stCond]) S.ui.stCond = ids[0] || null;
  const cur = S.ui.stCond ? s.conditions[S.ui.stCond] : null;
  box.innerHTML = `<div class="st-two"><div class="card"><div class="card-head"><span class="card-title">Conditions</span><span class="muted">named checks on the signals of the vehicle, used by the transitions</span><span class="grow"></span><button type="button" class="btn primary small" id="stCondNew">＋ New condition</button></div>
      ${ids.length ? ids.map((k) => { const c = s.conditions[k], u = stUsedBy(s, k); return `<div class="st-cond${k === S.ui.stCond ? " on" : ""}" data-cond="${esc(k)}" tabindex="0">
        <span class="id mono">${esc(k)}</span><span class="cn">${esc(c.name)}</span><span class="st-sent">${stCondText(s, c)}</span>
        <span class="use">${u.length ? `used by ${esc(u.join(", "))}` : '<span class="tag warn">unused</span>'}</span></div>`; }).join("") : '<p class="empty" style="padding:14px">No condition yet. «New condition» builds one from the signals of the vehicle.</p>'}</div>
    <div class="card">${cur ? stCondEditor(s, S.ui.stCond, cur) : '<div class="card-body muted">Choose a condition to edit it.</div>'}</div></div>`;
  box.querySelectorAll("[data-cond]").forEach((r) => r.onclick = () => { S.ui.stCond = r.dataset.cond; refresh(); });
  $("stCondNew").onclick = () => {
    const id = stNewId(Object.keys(s.conditions).concat(Object.keys(s.parameters)), "C");
    const b = stBats()[0];
    stChange(`add condition ${id}`, () => { s.conditions[id] = { name: "New condition", match: "all", items: [{ signal: "soc", ...(b ? { of: b.id } : {}), op: "<", value: 80 }], hold_s: 0 }; S.ui.stCond = id; });
  };
  if (cur) stCondWire(box, s, S.ui.stCond, cur);
}

function stCondEditor(s, id, c) {
  const groups = stSignalGroups();
  const sigSel = (it, j) => `<select data-ci="${j}" data-ck="signal" aria-label="Signal">${groups.map(([g, items]) => `<optgroup label="${esc(g)}">${items.map(([v, l]) => `<option value="${esc(v)}" ${v === (it.of ? `${it.signal}@${it.of}` : it.signal) ? "selected" : ""}>${esc(l)}</option>`).join("")}</optgroup>`).join("")}
    ${it.of && !stBatMap()[it.of] ? `<option selected value="${esc(it.signal)}@${esc(it.of)}">${esc(it.signal)} of ${esc(it.of)} (missing)</option>` : ""}</select>`;
  const u = stUsedBy(s, id);
  return `<div class="card-head"><span class="card-title">Edit condition · ${esc(id)}</span><span class="grow"></span><button type="button" class="btn small danger" id="stCondDel">Delete</button></div>
    <div class="card-body st-ced">
      <div class="st-row"><label>Name</label><input type="text" id="stCondName" value="${esc(c.name)}" style="width:260px" aria-label="Name of the condition"></div>
      <div class="st-row top"><label>When</label><div class="st-items">${c.items.map((it, j) => {
        const isB = ST_BOOL.includes(it.signal), unit = (ST_SIG[it.signal] || ["", ""])[1];
        return `<div class="row">${j ? `<span class="muted st-join">${c.match === "any" ? "or" : "and"}</span>` : ""}${sigSel(it, j)}
          ${isB ? `<select data-ci="${j}" data-ck="yesno" aria-label="Yes or no">${opt([["yes", "is yes"], ["no", "is no"]], (it.value === true) === (it.op === "==") ? "yes" : "no")}</select>`
            : `<select data-ci="${j}" data-ck="op" aria-label="Comparison">${opt(ST_OPS.filter(([o]) => o !== "==" && o !== "!="), it.op)}</select>${stValIn(s, `data-ci="${j}" data-ck="value"`, it.value, "Value", 90, unit)}`}
          ${c.items.length > 1 ? `<button type="button" class="btn small" data-cdel="${j}" aria-label="Remove this check">×</button>` : ""}</div>`;
      }).join("")}
        <div class="row"><button type="button" class="btn small" id="stItemAdd">＋ Add a check</button>${c.items.length > 1 ? `<span class="seg">${[["all", "All must hold (and)"], ["any", "Any holds (or)"]].map(([v, l]) => `<button type="button" data-match="${v}" class="${(c.match || "all") === v ? "on" : ""}">${l}</button>`).join("")}</span>` : ""}</div></div></div>
      <div class="st-row"><label>Held for</label><input type="number" min="0" step="any" id="stCondHold" value="${c.hold_s || 0}" style="width:80px" aria-label="Held for (s)"><span class="muted">s before it counts (filters short peaks)</span></div>
      <div class="st-sent big">Reads: «${stCondText(s, c)}»</div>
      <div class="muted">${u.length ? `Used by ${esc(u.join(", "))}` : "Not used by any transition yet: use it in step 3."}</div></div>`;
}

function stCondWire(box, s, id, c) {
  const ch = (lab, fn) => stChange(`${id}: ${lab}`, fn);
  $("stCondName").onchange = () => ch("name", () => { c.name = $("stCondName").value.trim() || id; });
  $("stCondHold").onchange = () => ch("held for", () => { c.hold_s = Math.max(Number($("stCondHold").value) || 0, 0); });
  $("stCondDel").onclick = () => {
    const u = stUsedBy(s, id);
    if (u.length && !confirm(`The transitions ${u.join(", ")} use ${id}. Delete it anyway? They will have to be changed.`)) return;
    ch("delete", () => { delete s.conditions[id]; S.ui.stCond = null; });
  };
  $("stItemAdd").onclick = () => ch("add a check", () => { c.items.push({ signal: "v_kmh", op: ">", value: 0 }); });
  box.querySelectorAll("[data-match]").forEach((b) => b.onclick = () => ch("all or any", () => { c.match = b.dataset.match; }));
  box.querySelectorAll("[data-cdel]").forEach((b) => b.onclick = () => ch("remove a check", () => { c.items.splice(Number(b.dataset.cdel), 1); }));
  box.querySelectorAll("[data-ci]").forEach((inp) => inp.onchange = () => {
    const it = c.items[Number(inp.dataset.ci)], k = inp.dataset.ck;
    if (k === "signal") {
      const [sig, of] = inp.value.split("@");
      return ch("signal", () => {
        it.signal = sig; if (of) it.of = of; else delete it.of;
        if (ST_BOOL.includes(sig)) { it.op = "=="; it.value = it.value === false ? false : true; }
        else { if (it.op === "==" || it.op === "!=") it.op = "<"; if (typeof it.value === "boolean") it.value = 0; }
      });
    }
    if (k === "yesno") return ch("yes or no", () => { it.op = "=="; it.value = inp.value === "yes"; });
    if (k === "op") return ch("comparison", () => { it.op = inp.value; });
    const v = stParse(s, inp.value);
    if (v === undefined || v === null) { inp.value = it.value ?? ""; return; }
    ch("value", () => { it.value = v; });
  });
}

/* --------------------------------------------------------------------------- step 3: transitions (REQ-VEH-082) */
function stTransHtml(box, s) {
  stRenumber(s);
  const flt = S.ui.stTrFlt || "";
  const rows = s.transitions.filter((t) => !flt || t.from.includes(flt) || t.to === flt || t.from.includes("*"));
  const backOf = (t) => s.transitions.find((x) => x.returns === t.id);
  const stName = (n) => n === "*" ? '<span class="st-st"><i style="background:#8792A2"></i>Any state</span>' : `<span class="st-st"><i style="background:${stStateColor(s, n)}"></i>${esc(n)}</span>`;
  box.innerHTML = `<div class="card"><div class="card-head"><span class="card-title">Transitions</span><span class="muted">checked from top to bottom at every step: the first that holds changes the state · ▲▼ change the priority · protections are always first</span><span class="grow"></span>
      <select id="stTrFlt" aria-label="Show the transitions of">${opt([["", "Show: all states"], ...Object.keys(s.states).map((n) => [n, `Show: ${n}`])], flt)}</select>
      <button type="button" class="btn primary small" id="stTrNew">＋ New transition</button></div>
    <div class="table-wrap"><table class="table st-tr"><thead><tr><th></th><th>Id</th><th>From</th><th></th><th>To</th><th>When</th><th>Return</th><th>Kind</th><th>SysFD</th><th></th></tr></thead><tbody>
    ${rows.map((t) => { const b = backOf(t); return `<tr class="${S.ui.stTrHi === t.id ? "hi" : ""}"><td class="nowrap"><button type="button" class="st-mv" data-trmv="${t.id}" data-d="-1" aria-label="Higher priority">▲</button><button type="button" class="st-mv" data-trmv="${t.id}" data-d="1" aria-label="Lower priority">▼</button></td>
      <td class="mono">${esc(t.id)}</td><td>${t.from.map(stName).join(", ")}</td><td class="muted">→</td><td>${stName(t.to)}</td><td>${stWhenHtml(s, t.when)}</td>
      <td>${b ? `<span class="st-ret">↩ ${esc(b.id)}</span>` : t.returns ? `<span class="muted">return of ${esc(t.returns)}</span>` : ""}</td>
      <td>${stIsProt(t) ? '<span class="tag bad">protection</span>' : '<span class="muted">normal</span>'}</td><td class="mono ${t.sysfd ? "muted" : "missing"}">${esc(t.sysfd || "missing")}</td>
      <td class="nowrap"><button type="button" class="btn small" data-tred="${t.id}">Edit</button><button type="button" class="btn small danger" data-trdel="${t.id}" aria-label="Delete ${t.id}">×</button></td></tr>`; }).join("") || '<tr><td colspan="10" class="empty">No transition yet: the vehicle stays in its initial state. «New transition» adds one.</td></tr>'}
    </tbody></table></div></div><div id="stTrForm"></div>`;
  $("stTrFlt").onchange = () => { S.ui.stTrFlt = $("stTrFlt").value; refresh(); };
  $("stTrNew").onclick = () => { S.ui.stTrEdit = { isNew: true, from: flt ? [flt] : [Object.keys(s.states)[0]], to: Object.keys(s.states)[1] || Object.keys(s.states)[0] }; refresh(); };
  box.querySelectorAll("[data-tred]").forEach((b) => b.onclick = () => { S.ui.stTrEdit = { id: b.dataset.tred }; refresh(); });
  box.querySelectorAll("[data-trdel]").forEach((b) => b.onclick = () => {
    const t = s.transitions.find((x) => x.id === b.dataset.trdel), back = backOf(t) || s.transitions.find((x) => x.id === t.returns);
    const both = back && confirm(`${t.id} goes with its return ${back.id}. Delete ${back.id} too?`);
    if (!back && !confirm(`Delete the transition ${t.id}?`)) return;
    stChange(`delete transition ${t.id}`, () => {
      s.transitions = s.transitions.filter((x) => x !== t && !(both && x === back));
      for (const x of s.transitions) if (x.returns === t.id) x.returns = "";
    });
  });
  box.querySelectorAll("[data-trmv]").forEach((b) => b.onclick = () => {
    const i = s.transitions.findIndex((x) => x.id === b.dataset.trmv), j = i + Number(b.dataset.d);
    if (j < 0 || j >= s.transitions.length) return;
    const a = s.transitions[i], c = s.transitions[j];
    if (stIsProt(a) !== stIsProt(c)) { toast("Protections are always checked before the normal transitions", "info"); return; }
    stChange(`priority of ${a.id}`, () => { [a.priority, c.priority] = [c.priority, a.priority]; });
  });
  if (S.ui.stTrEdit) stTrForm(s, S.ui.stTrEdit);
}

function stTrForm(s, ed) {
  const t = ed.isNew ? null : s.transitions.find((x) => x.id === ed.id);
  if (!ed.isNew && !t) { S.ui.stTrEdit = null; return; }
  const states = Object.keys(s.states), conds = Object.keys(s.conditions);
  const d = S.ui.stTrDraft && S.ui.stTrDraft.key === JSON.stringify(ed) ? S.ui.stTrDraft : {
    key: JSON.stringify(ed), from: t ? [...t.from] : ed.from, to: t ? t.to : ed.to,
    parts: t ? stWhenParts(s, t.when) : [{ c: conds[0] || "", neg: false }], formula: t ? t.when : "",
    prot: t ? stIsProt(t) : false, sysfd: t ? t.sysfd : "", note: t ? t.note || "" : "", ret: false, retVal: null };
  if (!d.parts) d.raw = true;
  S.ui.stTrDraft = d;
  const one = !d.raw && d.parts.length === 1 && !d.parts[0].neg && s.conditions[d.parts[0].c] ? s.conditions[d.parts[0].c] : null;
  const retOk = ed.isNew && one && one.items.length === 1 && !ST_BOOL.includes(one.items[0].signal) && d.from.length === 1 && d.from[0] !== "*";
  const it = retOk ? one.items[0] : null;
  const step = it ? (it.signal === "soc" ? 5 : it.signal === "t_batt" ? 5 : Math.abs(Number(stParVal(s, it.value)) || 10) * 0.1) : 0;
  const up = it && (it.op === ">" || it.op === ">=");
  if (it && d.retVal === null) d.retVal = Math.round(((Number(stParVal(s, it.value)) || 0) + (up ? -step : step)) * 100) / 100;
  const unit = it ? (ST_SIG[it.signal] || ["", ""])[1] : "";
  $("stTrForm").innerHTML = `<div class="card st-trform"><div class="card-head"><span class="card-title">${t ? `Edit transition ${esc(t.id)}` : "New transition"}</span></div><div class="card-body">
    <div class="st-row top"><label>From</label><div class="st-from">${[["*", "Any state"], ...states.map((n) => [n, n])].map(([v, l]) => `<label class="st-ck"><input type="checkbox" data-trfrom="${esc(v)}" ${d.from.includes(v) ? "checked" : ""}> ${v === "*" ? l : `<span class="st-st"><i style="background:${stStateColor(s, v)}"></i>${esc(l)}</span>`}</label>`).join("")}</div></div>
    <div class="st-row"><label>To</label><select id="stTrTo" aria-label="To">${opt(states.map((n) => [n, n]), d.to)}</select></div>
    <div class="st-row top"><label>When</label><div class="st-items">${d.raw ? `<input type="text" id="stTrFormula" class="mono" value="${esc(d.formula)}" style="width:420px" aria-label="Formula"><span class="muted">formula of signals, parameters and conditions</span>
        <button type="button" class="btn small" id="stTrSimple">Use conditions instead</button>`
      : d.parts.map((p, j) => `<div class="row">${j ? '<span class="muted st-join">and</span>' : ""}<select data-trneg="${j}" aria-label="Holds or not">${opt([["", "holds"], ["not", "does not hold"]], p.neg ? "not" : "")}</select>
        <select data-trc="${j}" aria-label="Condition">${opt(conds.map((c) => [c, `${c} · ${s.conditions[c].name}`]), p.c)}</select>${d.parts.length > 1 ? `<button type="button" class="btn small" data-trcdel="${j}" aria-label="Remove">×</button>` : ""}</div>`).join("") +
        `<div class="row"><button type="button" class="btn small" id="stTrAnd">＋ and…</button><button type="button" class="btn small" id="stTrCondNew">＋ new condition</button><button type="button" class="btn small" id="stTrRaw">Write a formula</button></div>`}</div></div>
    <div class="st-row"><label>Kind</label><span class="seg"><button type="button" data-trprot="0" class="${d.prot ? "" : "on"}">Normal</button><button type="button" data-trprot="1" class="${d.prot ? "on" : ""}">Protection (always first)</button></span></div>
    ${retOk ? `<div class="st-row st-retbox"><label><b>↩ Return</b></label><label class="st-ck"><input type="checkbox" id="stTrRet" ${d.ret ? "checked" : ""}> Also go back to <b>${esc(d.from[0])}</b> when ${esc(stBats().length > 1 && !it.of && ST_ALL[it.signal] ? ST_ALL[it.signal] : (ST_SIG[it.signal] || [it.signal])[0])} ${up ? "falls to" : "rises to"}</label>
      <input type="number" step="any" id="stTrRetVal" value="${d.retVal}" style="width:80px" aria-label="Return value"><span class="muted">${esc(unit)} (a gap from ${fmt(stParVal(s, it.value), 2)} ${esc(unit)} avoids switching back and forth)</span></div>` : ""}
    <div class="st-row"><label>SysFD</label><input type="text" id="stTrSys" value="${esc(d.sysfd)}" placeholder="§…" style="width:110px" aria-label="SysFD reference"><label class="muted">Note <input type="text" id="stTrNote" value="${esc(d.note)}" style="width:260px"></label>
      <span class="grow"></span><button type="button" class="btn" id="stTrCancel">Cancel</button><button type="button" class="btn primary" id="stTrSave">${t ? "Apply" : d.ret && retOk ? "Add the transition and its return" : "Add transition"}</button></div></div></div>`;
  const redraw = () => stTrForm(s, ed);
  document.querySelectorAll("[data-trfrom]").forEach((c) => c.onchange = () => {
    const v = c.dataset.trfrom;
    if (v === "*") d.from = c.checked ? ["*"] : [];
    else d.from = c.checked ? d.from.filter((x) => x !== "*").concat(v) : d.from.filter((x) => x !== v);
    redraw();
  });
  $("stTrTo").onchange = () => { d.to = $("stTrTo").value; };
  document.querySelectorAll("[data-trprot]").forEach((b) => b.onclick = () => { d.prot = b.dataset.trprot === "1"; redraw(); });
  $("stTrSys").onchange = () => { d.sysfd = $("stTrSys").value.trim(); };
  $("stTrNote").onchange = () => { d.note = $("stTrNote").value; };
  if ($("stTrRet")) { $("stTrRet").onchange = () => { d.ret = $("stTrRet").checked; redraw(); }; $("stTrRetVal").onchange = () => { d.retVal = Number($("stTrRetVal").value); }; }
  if (d.raw) {
    $("stTrFormula").onchange = () => { d.formula = $("stTrFormula").value; };
    $("stTrSimple").onclick = () => { d.raw = false; d.parts = stWhenParts(s, d.formula) || [{ c: conds[0] || "", neg: false }]; redraw(); };
  } else {
    document.querySelectorAll("[data-trneg]").forEach((x) => x.onchange = () => { d.parts[Number(x.dataset.trneg)].neg = x.value === "not"; });
    document.querySelectorAll("[data-trc]").forEach((x) => x.onchange = () => { d.parts[Number(x.dataset.trc)].c = x.value; redraw(); });
    document.querySelectorAll("[data-trcdel]").forEach((x) => x.onclick = () => { d.parts.splice(Number(x.dataset.trcdel), 1); redraw(); });
    $("stTrAnd").onclick = () => { d.parts.push({ c: conds[0] || "", neg: false }); redraw(); };
    $("stTrRaw").onclick = () => { d.raw = true; d.formula = d.parts.map((p) => `${p.neg ? "not " : ""}${p.c}`).join(" and "); redraw(); };
    $("stTrCondNew").onclick = () => {
      const id = stNewId(Object.keys(s.conditions).concat(Object.keys(s.parameters)), "C"), b = stBats()[0];
      stChange(`add condition ${id}`, () => { s.conditions[id] = { name: "New condition", match: "all", items: [{ signal: "soc", ...(b ? { of: b.id } : {}), op: "<", value: 80 }], hold_s: 0 }; S.ui.stCond = id; S.ui.stStep = 2; });
      toast(`Condition ${id} added: define it, then come back to Transitions`, "info");
    };
  }
  $("stTrCancel").onclick = () => { S.ui.stTrEdit = null; S.ui.stTrDraft = null; refresh(); };
  $("stTrSave").onclick = () => {
    const when = d.raw ? String(d.formula || "").trim() : d.parts.filter((p) => p.c).map((p) => `${p.neg ? "not " : ""}${p.c}`).join(" and ");
    if (!d.from.length) { toast("Choose where the transition starts (From)", "warn"); return; }
    if (!when) { toast("Choose the condition of the transition (When)", "warn"); return; }
    stChange(t ? `edit transition ${t.id}` : "add transition", () => {
      if (t) {
        const wasProt = stIsProt(t);
        Object.assign(t, { from: d.from, to: d.to, when, sysfd: d.sysfd, note: d.note });
        if (wasProt !== d.prot) t.priority = d.prot ? 9.5 : 999;
      } else {
        const id = stNewId(s.transitions.map((x) => x.id), "T");
        const nt = { id, from: d.from, to: d.to, when, sysfd: d.sysfd, priority: d.prot ? 9.5 : 999, note: d.note, returns: "" };
        s.transitions.push(nt);
        if (retOk && d.ret) {
          const flip = { "<": ">=", "<=": ">", ">": "<=", ">=": "<" };
          const cid = stNewId(Object.keys(s.conditions).concat(Object.keys(s.parameters)), "C");
          s.conditions[cid] = { name: `${one.name} (return)`, match: "all", items: [{ ...it, op: flip[it.op], value: d.retVal }], hold_s: one.hold_s || 0 };
          s.transitions.push({ id: stNewId(s.transitions.map((x) => x.id), "T"), from: [d.to], to: d.from[0], when: cid, sysfd: d.sysfd, priority: 1000, note: "", returns: id });
        }
      }
      stRenumber(s);
      S.ui.stTrEdit = null; S.ui.stTrDraft = null;
    });
  };
}

/* --------------------------------------------------------------------------- step 4: diagram, check and «Try it» (REQ-VEH-083) */
function stLayout(s) {
  const names = Object.keys(s.states), n = names.length, W = 190, H = 58;
  const rx = n <= 2 ? 170 : 140 + 48 * n, ry = n <= 2 ? 0 : 70 + 28 * n;
  const cx = rx + W / 2 + 30, cy = ry + H / 2 + 40;
  return Object.fromEntries(names.map((nm, i) => {
    if (s.layout[nm]) return [nm, { x: s.layout[nm][0], y: s.layout[nm][1] }];
    const a = n <= 2 ? Math.PI * (1 - i) : -Math.PI * 0.75 + (2 * Math.PI * i) / n;
    return [nm, { x: cx + rx * Math.cos(a) - W / 2, y: cy + ry * Math.sin(a) - H / 2 }];
  }));
}

function stDiagramSvg(s, hiId) {
  const names = Object.keys(s.states), W = 190, H = 58, pos = stLayout(s);
  const xs = names.map((n) => pos[n].x), ys = names.map((n) => pos[n].y);
  const w = Math.max(...xs, 0) + W + 40, h = Math.max(...ys, 0) + H + 60;
  const c = (n) => ({ x: pos[n].x + W / 2, y: pos[n].y + H / 2 });
  const pairs = {}, any = [];
  for (const t of s.transitions) {
    if (t.from.includes("*")) { any.push(t); continue; }
    for (const f of t.from) if (s.states[f] && s.states[t.to]) (pairs[`${f}>${t.to}`] = pairs[`${f}>${t.to}`] || []).push(t);
  }
  const label = (t) => { const p = stWhenParts(s, t.when); return p ? p.map((x) => `${x.neg ? "not " : ""}${s.conditions[x.c].name}`).join(" & ") : String(t.when).replace(/\b(C\d+)\b/g, (m) => (s.conditions[m] || {}).name || m); };
  const arrows = Object.entries(pairs).map(([k, ts]) => {
    const [a, b] = k.split(">"), A = c(a), B = c(b);
    const dx = B.x - A.x, dy = B.y - A.y, L = Math.hypot(dx, dy) || 1;
    const off = pairs[`${b}>${a}`] ? 7 : 0, ox = -dy / L * off, oy = dx / L * off;
    const kk = Math.min(Math.abs((W / 2) / (dx || 1e-9)), Math.abs((H / 2) / (dy || 1e-9)));
    const p = { x: A.x + dx * kk + ox, y: A.y + dy * kk + oy }, q = { x: B.x - dx * kk + ox, y: B.y - dy * kk + oy };
    const prot = ts.every(stIsProt), hi = ts.some((t) => t.id === hiId);
    const lab = ts.length > 1 ? ts.map((t) => t.id).join(", ") : label(ts[0]), lx = p.x + (q.x - p.x) * 0.3, ly = p.y + (q.y - p.y) * 0.3;
    const tw = Math.min(lab.length, 26) * 6.6 + 16;
    return `<g class="st-arrow${prot ? " prot" : ""}${hi ? " hi" : ""}" data-arrow="${esc(ts[0].id)}"><title>${esc(ts.map((t) => `${t.id}: ${label(t)}`).join("\n"))}</title>
      <line x1="${p.x}" y1="${p.y}" x2="${q.x}" y2="${q.y}" marker-end="url(#stA${hi ? "h" : prot ? "p" : ""})"/><line class="hit" x1="${p.x}" y1="${p.y}" x2="${q.x}" y2="${q.y}"/>
      <rect x="${lx - tw / 2}" y="${ly - 11}" width="${tw}" height="21" rx="10"/><text x="${lx}" y="${ly + 4}" text-anchor="middle">${esc(lab.length > 26 ? lab.slice(0, 25) + "…" : lab)}</text></g>`;
  }).join("");
  const boxes = names.map((n, i) => {
    const st = s.states[n], p = pos[n];
    const sub = [st.line !== false ? "⚡ line" : null, (st.diesel || "off") !== "off" ? "⛽ diesel" : null,
      { discharge: "🔋 gives", charge: "🔋 charges", idle: null }[st.battery || "idle"]].filter(Boolean).join(" · ") || "no source";
    const now = S.ui.stTry && S.ui.stTry.state === n;
    return `<g class="st-box${now ? " now" : ""}" data-box="${esc(n)}"><title>${esc(`${n} (SysFD ${st.sysfd || "missing"})\n${st.description || ""}`)}</title>
      <rect class="bx" x="${p.x}" y="${p.y}" width="${W}" height="${H}" rx="16" style="stroke:${stColor(i)}"/><rect x="${p.x}" y="${p.y}" width="7" height="${H}" rx="3" style="fill:${stColor(i)}"/>
      ${n === s.initial ? `<circle cx="${p.x}" cy="${p.y}" r="6" style="fill:${stColor(i)}"/>` : ""}
      <text class="t1" x="${p.x + 18}" y="${p.y + 24}">${esc(n.length > 22 ? n.slice(0, 21) + "…" : n)}</text><text class="t2" x="${p.x + 18}" y="${p.y + 43}">${esc(sub)}</text>
      ${now ? `<text class="st-now" x="${p.x + W - 8}" y="${p.y - 7}" text-anchor="end">● now</text>` : ""}
      <circle class="st-handle" data-handle="${esc(n)}" cx="${p.x + W}" cy="${p.y + H / 2}" r="7"><title>Drag to another state to add a transition</title></circle></g>`;
  }).join("");
  const anyTxt = any.length ? `<g class="st-anyg"><text x="16" y="22">From any state: ${esc(any.map((t) => `${label(t)} → ${t.to}`).join(" · "))}</text></g>` : "";
  return `<svg class="st-diagram ed" id="stSvg" viewBox="0 0 ${w} ${h}" width="100%" style="max-height:${Math.max(320, Math.min(h, 640))}px" role="img" aria-label="State diagram of ${esc(s.name)}">
    <defs><marker id="stA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#6B7685"/></marker>
    <marker id="stAp" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#B3392F"/></marker>
    <marker id="stAh" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="var(--primary)"/></marker></defs>
    ${anyTxt}${arrows}${boxes}<line id="stRubber" class="st-rubber" x1="0" y1="0" x2="0" y2="0" style="display:none"/></svg>`;
}

function stCheckHtml(box, s, rev) {
  const bats = stBats();
  const T = S.ui.stTry = S.ui.stTry && S.ui.stTry.for === s.name ? S.ui.stTry : { for: s.name, state: s.initial, soc: Object.fromEntries(bats.map((b) => [b.id, 60])), t_batt: 30, p_demand: 300, line_available: true, u_line: 750, v_kmh: 40, res: null };
  if (!s.states[T.state]) T.state = s.initial;
  const used = JSON.stringify([s.transitions.map((t) => t.when), s.conditions]);
  const has = (k) => used.includes(`"${k}"`) || used.includes(k);
  const slider = (k, label, min, max, stepv, v, unit) => `<div class="st-slider"><span>${esc(label)}</span><input type="range" min="${min}" max="${max}" step="${stepv}" value="${v}" data-try="${esc(k)}" aria-label="${esc(label)}"><b>${fmt(v, 0)} ${unit}</b></div>`;
  const R = T.res;
  box.innerHTML = `<div class="st-two diag"><div class="card"><div class="card-head"><span class="card-title">State diagram</span><span class="muted">drag the states · drag the dot on the right of a state to another state to add a transition · click an arrow to edit it</span><span class="grow"></span>
      <button type="button" class="btn small" id="stArrange">Arrange</button><button type="button" class="btn small" id="stCopyImg">Copy image</button></div>
      <div class="card-body">${stDiagramSvg(s, R && R.transition)}</div></div>
    <div class="st-side"><div class="card"><div class="card-head"><span class="card-title">Check</span>${!rev ? '<span class="muted">checking…</span>' : `${rev.errors.length ? `<span class="tag bad">${rev.errors.length} problem${rev.errors.length > 1 ? "s" : ""}</span>` : '<span class="tag ok">no problems</span>'}${rev.warnings.length ? `<span class="tag warn">${rev.warnings.length} warning${rev.warnings.length > 1 ? "s" : ""}</span>` : ""}`}</div>
      <div class="card-body">${!rev ? "" : rev.errors.map((e) => `<div class="st-msg bad"><span>✕</span><div>${esc(e)}</div></div>`).join("") +
        rev.warnings.map((w, i) => `<div class="st-msg warn"><span>⚠</span><div>${esc(w.text)}</div>${w.fix ? `<button type="button" class="btn small fx" data-fix="${i}">${w.fix.kind === "hysteresis" ? "Add hysteresis" : "Delete it"}</button>` : ""}</div>`).join("") +
        (!rev.errors.length && !rev.warnings.length ? '<div class="st-msg ok"><span>✓</span><div><b>Every state can be reached and left</b>, every state and transition has its SysFD reference and no transitions switch back and forth.</div></div>' : "") +
        ((rev.infos || []).length ? `<details class="st-infos"><summary class="muted">Notes (${rev.infos.length}): order when several transitions hold, unused parameters</summary>${rev.infos.map((x) => `<div class="st-msg info"><span>ⓘ</span><div>${esc(x.text)}</div></div>`).join("")}</details>` : "")}</div></div>
    <div class="card"><div class="card-head"><span class="card-title">Try it</span><span class="muted">move the signals and see which state the vehicle goes to</span></div><div class="card-body st-try">
      <div class="st-row"><label>Present state</label><select data-try="state" aria-label="Present state">${opt(Object.keys(s.states).map((n) => [n, n]), T.state)}</select></div>
      ${bats.length ? bats.map((b) => slider(`soc@${b.id}`, bats.length > 1 ? `SOC · ${b.name}` : "SOC", 0, 100, 1, T.soc[b.id] ?? 60, "%")).join("") + slider("t_batt", "Cell temperature", -20, 70, 1, T.t_batt, "°C") : ""}
      ${slider("p_demand", "Power demand", -1500, 2500, 10, T.p_demand, "kW")}
      ${slider("v_kmh", "Speed", 0, 200, 1, T.v_kmh, "km/h")}
      ${has("u_line") ? slider("u_line", "Line voltage", 0, 4000, 10, T.u_line, "V") : ""}
      <div class="st-row"><label>Catenary available</label><span class="seg"><button type="button" data-tryline="1" class="${T.line_available ? "on" : ""}">Yes</button><button type="button" data-tryline="0" class="${T.line_available ? "" : "on"}">No</button></span></div>
      <div class="st-sent big" id="stTryRes">${!R ? "…" : R.error ? esc(R.error) : R.transition ? `From <b>${esc(R.from)}</b>: <b>${esc(R.transition)}</b> holds → goes to <span class="st-st"><i style="background:${stStateColor(s, R.to)}"></i><b>${esc(R.to)}</b></span>` : `From <b>${esc(R.from)}</b>: no transition holds, the vehicle stays in this state`}</div>
      ${R && R.conditions ? `<div class="st-trycond">${Object.entries(R.conditions).map(([k, v]) => `<span class="st-chip ${v ? "yes" : "no"}" title="${esc(s.conditions[k] ? s.conditions[k].name : k)}">${v ? "✓" : "✕"} ${esc(s.conditions[k] ? s.conditions[k].name : k)}</span>`).join("")}</div>` : ""}
      ${R && R.transition && R.to !== T.state ? `<button type="button" class="btn small" id="stTryGo">Go to «${esc(R.to)}»</button>` : ""}
    </div></div></div></div>`;
  stDiagramWire(s);
  $("stArrange").onclick = () => stChange("arrange the diagram", () => { s.layout = {}; });
  $("stCopyImg").onclick = () => copyImage(stSvgPng($("stSvg")), "state diagram");
  box.querySelectorAll("[data-fix]").forEach((b) => b.onclick = () => stFix(s, rev.warnings[Number(b.dataset.fix)].fix));
  const ask = () => {
    if (rev && rev.errors.length) { T.res = { error: "Fix the problems of the check first" }; return; }
    const signals = { soc: T.soc, t_batt: T.t_batt, p_demand: T.p_demand, v_kmh: T.v_kmh, u_line: T.u_line, line_available: T.line_available };
    api("/api/strategy/try", { strategy: s, state: T.state, signals, batteries: bats.map((b) => b.id) }).then((r) => {
      T.res = r; if (S.route === "veh.energy" && S.ui.stStep === 4) { const y = window.scrollY; refresh(); window.scrollTo(0, y); }
    }).catch((e) => { T.res = { error: e.message }; });
  };
  box.querySelectorAll("input[data-try]").forEach((i) => {
    i.oninput = () => { i.nextElementSibling.textContent = `${fmt(Number(i.value), 0)} ${i.nextElementSibling.textContent.split(" ").slice(1).join(" ")}`; };
    i.onchange = () => { const k = i.dataset.try, v = Number(i.value); if (k.startsWith("soc@")) T.soc[k.slice(4)] = v; else T[k] = v; ask(); };
  });
  box.querySelector("select[data-try]").onchange = (e) => { T.state = e.target.value; ask(); };
  box.querySelectorAll("[data-tryline]").forEach((b) => b.onclick = () => { T.line_available = b.dataset.tryline === "1"; ask(); });
  if ($("stTryGo")) $("stTryGo").onclick = () => { T.state = R.to; ask(); };
  const key = JSON.stringify([s, T.state, T.soc, T.t_batt, T.p_demand, T.v_kmh, T.u_line, T.line_available]);
  if (T.key !== key && rev) { T.key = key; ask(); }
}

function stFix(s, fix) {
  if (fix.kind === "delete_condition") return stChange(`delete condition ${fix.condition}`, () => { delete s.conditions[fix.condition]; });
  if (fix.kind === "hysteresis") {
    const c = s.conditions[fix.condition], it = c && c.items[0];
    if (!it) return;
    const step = fix.step || Math.abs(Number(stParVal(s, it.value)) || 10) * 0.05;
    const neg = String((s.transitions.find((t) => t.id === fix.transition) || {}).when || "").trim().startsWith("not");
    const up = (it.op === ">" || it.op === ">=") !== neg;
    stChange(`hysteresis on ${fix.condition}`, () => { it.value = Math.round(((Number(stParVal(s, it.value)) || 0) + (up ? step : -step)) * 100) / 100; });
    toast(`${fix.condition} «${c.name}» now at ${fmt(it.value, 2)}: change it in Conditions if needed`, "ok");
  }
}

function stSvgPng(svg) {
  return new Promise((res) => {
    const vb = svg.viewBox.baseVal, k = 2, cv = document.createElement("canvas");
    cv.width = vb.width * k; cv.height = vb.height * k;
    const css = [...document.styleSheets].map((sh) => { try { return [...sh.cssRules].map((r) => r.cssText).filter((t) => t.includes(".st-")).join("\n"); } catch (_) { return ""; } }).join("\n");
    const x = svg.cloneNode(true); x.setAttribute("xmlns", "http://www.w3.org/2000/svg"); x.setAttribute("width", vb.width); x.setAttribute("height", vb.height);
    x.insertAdjacentHTML("afterbegin", `<style>${css} text{font-family:sans-serif}</style>`);
    const img = new Image();
    img.onload = () => { const g = cv.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, cv.width, cv.height); g.drawImage(img, 0, 0, cv.width, cv.height); cv.toBlob(res, "image/png"); };
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(x));
  });
}

function stDiagramWire(s) {
  const svg = $("stSvg");
  if (!svg) return;
  const pt = (e) => { const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY; return p.matrixTransform(svg.getScreenCTM().inverse()); };
  const pos = stLayout(s);
  let drag = null;
  svg.querySelectorAll("[data-arrow]").forEach((g) => g.onclick = () => { S.ui.stStep = 3; S.ui.stTrEdit = { id: g.dataset.arrow }; S.ui.stTrHi = g.dataset.arrow; refresh(); });
  svg.querySelectorAll("[data-box]").forEach((g) => g.addEventListener("pointerdown", (e) => {
    const n = g.dataset.box, p = pt(e);
    if (e.target.dataset.handle) {
      drag = { link: n, p0: { x: pos[n].x + 190, y: pos[n].y + 29 } };
      const r = $("stRubber"); r.style.display = ""; r.setAttribute("x1", drag.p0.x); r.setAttribute("y1", drag.p0.y); r.setAttribute("x2", p.x); r.setAttribute("y2", p.y);
    } else drag = { n, dx: p.x - pos[n].x, dy: p.y - pos[n].y, g, moved: false };
    svg.setPointerCapture(e.pointerId);
    e.preventDefault();
  }));
  svg.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const p = pt(e);
    if (drag.link) { const r = $("stRubber"); r.setAttribute("x2", p.x); r.setAttribute("y2", p.y); return; }
    drag.moved = true;
    drag.x = Math.max(0, p.x - drag.dx); drag.y = Math.max(0, p.y - drag.dy);
    drag.g.setAttribute("transform", `translate(${drag.x - pos[drag.n].x},${drag.y - pos[drag.n].y})`);
  });
  svg.addEventListener("pointerup", (e) => {
    if (!drag) return;
    const d = drag; drag = null;
    if (d.link) {
      $("stRubber").style.display = "none";
      const p = pt(e);
      const to = Object.keys(pos).find((n) => p.x >= pos[n].x && p.x <= pos[n].x + 190 && p.y >= pos[n].y && p.y <= pos[n].y + 58);
      if (to && to !== d.link) { S.ui.stStep = 3; S.ui.stTrEdit = { isNew: true, from: [d.link], to }; S.ui.stTrDraft = null; refresh(); }
      return;
    }
    if (!d.moved) return;
    stChange(`move ${d.n} in the diagram`, () => {
      for (const n of Object.keys(pos)) if (!s.layout[n]) s.layout[n] = [Math.round(pos[n].x), Math.round(pos[n].y)];
      s.layout[d.n] = [Math.round(d.x), Math.round(d.y)];
    });
  });
}

/* ------------------------------------------------------------------ results of a case (REQ-VEH-052) */
function stCaseHtml(b, k) {
  const st = b.strategy;
  if (!st) return "";
  const t = b.series.t, idx = b.series.state || [];
  const T0 = t[0] || 0, T1 = t[t.length - 1] || 1, W = 1000;
  const X = (v) => ((v - T0) / ((T1 - T0) || 1)) * W;
  let segs = "", a = 0;
  for (let i = 1; i <= idx.length; i++) {
    if (i === idx.length || idx[i] !== idx[a]) {
      const x0 = X(t[a]), x1 = X(i === idx.length ? T1 : t[i]);
      segs += `<rect x="${x0}" y="0" width="${Math.max(x1 - x0, 0.5)}" height="26" style="fill:${stColor(idx[a])}" opacity="0.85"><title>${esc(st.states[idx[a]])}: ${fmt(t[a], 0)}–${fmt(i === idx.length ? T1 : t[i], 0)} s</title></rect>`;
      a = i;
    }
  }
  const P = st.per_state;
  return `<div class="st-res"><div class="row"><b>Energy strategy · ${esc(st.name)}</b><span class="muted">${st.n_transitions} transition${st.n_transitions === 1 ? "" : "s"}${st.sysfd && st.sysfd.document ? ` · SysFD: ${esc(st.sysfd.document)}` : ""}</span></div>
    <svg viewBox="0 0 ${W} 26" width="100%" height="26" preserveAspectRatio="none" class="st-band" role="img" aria-label="State along the run">${segs}</svg>
    <div class="st-legend">${st.states.map((n, i) => `<span><span class="st-dot" style="background:${stColor(i)}"></span>${esc(n)}</span>`).join("")}</div>
    <div class="table-wrap"><table class="table"><thead><tr><th>State</th><th>SysFD</th><th class="num">Time (s)</th><th class="num">Line (kWh)</th>${P.some((p) => p.E_diesel_kWh) ? '<th class="num">Diesel (kWh) / fuel (L)</th>' : ""}<th class="num">Battery out / in (kWh)</th><th class="num">Not supplied (kWh)</th><th class="num">Rheostat (kWh)</th></tr></thead><tbody>
    ${P.map((p, i) => `<tr><td><span class="st-dot" style="background:${stColor(i)}"></span>${esc(p.state)}</td><td class="mono">${esc(p.sysfd)}</td><td class="num">${fmt(p.time_s, 0)}</td><td class="num">${fmt(p.E_line_kWh, 2)}</td>
      ${P.some((q) => q.E_diesel_kWh) ? `<td class="num">${fmt(p.E_diesel_kWh, 2)} / ${fmt(p.fuel_L, 2)}</td>` : ""}<td class="num">${fmt(p.E_battery_out_kWh, 2)} / ${fmt(p.E_battery_in_kWh, 2)}</td><td class="num">${fmt(p.E_not_supplied_kWh, 2)}</td><td class="num">${fmt(p.E_rheostat_kWh, 2)}</td></tr>`).join("")}</tbody></table></div>
    ${st.transitions.length ? `<details><summary>Transitions (${st.n_transitions}${st.n_transitions > st.transitions.length ? `, first ${st.transitions.length} shown` : ""})</summary><div class="table-wrap"><table class="table"><thead><tr><th class="num">Time (s)</th><th class="num">km</th><th>Id</th><th>From → to</th><th>SysFD</th><th class="num">SOC (%)</th></tr></thead><tbody>
      ${st.transitions.map((x) => `<tr><td class="num">${fmt(x.t_s, 1)}</td><td class="num">${fmt(x.x_km, 2)}</td><td>${esc(x.id)}</td><td>${esc(x.from)} → ${esc(x.to)}</td><td class="mono">${esc(x.sysfd)}</td><td class="num">${fmt(x.soc_pct, 1)}</td></tr>`).join("")}</tbody></table></div></details>` : '<p class="hint">No transition: the run stays in the initial state.</p>'}</div>`;
}
