/* Every field checks its value while it is typed (REQ-GEN-062). The rules come from the meaning of the field, read
   from its name and unit suffix (mass_t, P_kW, efficiency, v1_kmh…), so a new field with a unit is checked without
   extra work. A wrong value is marked red, an unusual one amber, with one line saying what is expected; the value is
   kept as typed. The same rules run over the whole project for the «values to check» of the status bar. */
"use strict";

const FV_NUM = /^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$/i;

/* Keys where a negative value has a meaning (braking torque, downhill, positions). */
const FV_SIGNED = new Set(["T_Nm", "gradient_permil", "extent_m", "offset_m", "x", "y", "dx", "dy", "position_m"]);

/* Quantities by unit suffix: what is checked and how it is named in the message. */
const FV_UNITS = [
  [/_(t|kg)$/, "a mass"], [/_kmh$/, "a speed"], [/_(m|km|mm)$/, "a length"], [/_(V|kV)$/, "a voltage"],
  [/_(A|kA)$/, "a current"], [/_(W|kW|MW|kVA)$/, "a power"], [/_(J|kJ|MJ|kWh|Wh)$/, "an energy"], [/_Ah$/, "a capacity"],
  [/_(Hz|kHz)$/, "a frequency"], [/_(H|mH|uH|nH)$/, "an inductance"], [/_(F|mF|uF|nF)$/, "a capacitance"],
  [/_(ohm|mohm)$/, "a resistance"], [/_rpm$/, "a speed"], [/_(s|h|min|ms|us)$/, "a time"], [/_(N|kN)$/, "a force"],
  [/_Nm$/, "a torque"], [/_per_/, "a coefficient"], [/_(kN|N)_/, "a coefficient"],
];

/* The rule of a field: { int, min, max, warn(v) → text, what }; null = not a numeric field we know. */
function fvRule(key, ctx = {}) {
  if (!key) return null;
  const k = String(key);
  const r = (o) => ({ num: true, ...o });
  if (/^(efficiency|eta|eta_\w+|\w+_efficiency)$/.test(k) && !/_pct$/.test(k)) return r({ what: "Efficiency", unit: "p.u.", min: 0, minOpen: true, max: 1, perUnit: true, warn: (v) => v < 0.5 ? "Unusually low efficiency" : "" });
  if (/^(cos_phi|power_factor)$/.test(k)) return r({ what: "Power factor", min: 0, max: 1, perUnit: true });
  if (/(^|_)fraction$|^share$/.test(k)) return r({ what: "A fraction", min: 0, max: 1, perUnit: true });
  if (/^adhesion(_traction|_brake)?$/.test(k) || (ctx.adhesion && /^(traction|brake)$/.test(k))) {
    return r({ what: "Adhesion", min: 0, minOpen: true, max: 1, warn: (v) => v > 0.45 ? "Unusually high adhesion (dry rail is about 0.30–0.35)" : v < 0.05 ? "Unusually low adhesion" : "" });
  }
  if (k === "ratio") return r({ what: "A gear ratio", min: 0, minOpen: true, warn: (v) => v > 20 ? "Unusually high gear ratio" : "" });
  if (/^(vehicles|count|qty|np|ns|pole_pairs)$|(^|_)cycles$|^n_[a-z]+$|_count$/.test(k)) {
    const what = k === "qty" || k === "count" ? "The quantity" : k === "np" ? "Cells in parallel" : k === "ns" ? "Cells in series" : `The number of ${k.replace(/^n_|_count$|^thermal_/g, "").replace(/_/g, " ")}`;
    return r({ what, int: true, min: 1 });
  }
  if (/_per_/.test(k)) return r({ what: "A coefficient", min: 0 });
  if (/_pct$/.test(k)) return /^(soc|eta)/.test(k) ? r({ what: "A percentage", unit: "%", min: 0, max: 100 }) : r({ what: "A percentage", unit: "%", min: 0, warn: (v) => v > 100 ? "Above 100 %" : "" });
  if (/_mps2$/.test(k)) return r({ what: /decel/.test(k) ? "A deceleration" : "An acceleration", unit: "m/s²", min: 0, minOpen: true, warn: (v) => v > 1.5 ? "Unusually high for passengers (above 1.5 m/s²)" : "" });
  if (/_mps3$/.test(k)) return r({ what: "A jerk", unit: "m/s³", min: 0, minOpen: true });
  if (k === "dx_m") return r({ what: "The step", unit: "m", min: 0, minOpen: true, warn: (v) => v > 50 ? "A coarse step (above 50 m)" : "" });
  if (/_permil$/.test(k)) return r({ what: "A gradient", unit: "‰", signed: true, warn: (v) => Math.abs(v) > 70 ? "Unusually steep (above 70 ‰)" : "" });
  if (/_C$/.test(k)) return r({ what: "A temperature", unit: "°C", signed: true, min: -273.15, warn: (v) => v < -50 ? "Unusually low temperature" : v > 250 ? "Unusually high temperature" : "" });
  if (/^D_(wheel|new|worn)_mm$/.test(k)) return r({ what: "A wheel diameter", unit: "mm", min: 0, minOpen: true, warn: (v) => v < 300 || v > 1300 ? "Unusual wheel diameter (usually 300–1300 mm)" : "" });
  if (k === "mass_t" && ctx.axle) return r({ what: "A mass", unit: "t", min: 0, warn: (v) => v > 30 ? "Unusually heavy axle (above 30 t)" : "" });
  if (/_kmh$/.test(k)) return r({ what: "A speed", unit: "km/h", min: 0, warn: (v) => v > 400 ? "Unusually high speed (above 400 km/h)" : "" });
  if (k === "limit") return r({ what: "The required value", signed: true });
  for (const [re, what] of FV_UNITS) {
    if (re.test(k)) return r({ what: what[0].toUpperCase() + what.slice(1), unit: (k.match(/_([A-Za-z]+)$/) || [])[1] || "", signed: FV_SIGNED.has(k) || ctx.signed, min: 0 });
  }
  return null;
}

const fvFmt = (x) => (Math.abs(x) >= 1e4 || (x !== 0 && Math.abs(x) < 1e-3)) ? x.toExponential(2) : String(+x.toPrecision(6));

/* Check one value: null (fine) or { level: "bad" | "warn", msg }. */
function fvCheck(key, raw, ctx = {}) {
  const rule = fvRule(key, ctx);
  if (!rule || raw === undefined || raw === null) return null;
  if (typeof raw === "boolean") return null;
  const s = String(raw).trim();
  if (!s) return null;
  if (!FV_NUM.test(s)) {
    if (/^[-+]?\d+,\d+$/.test(s)) return { level: "bad", msg: `Use a point as decimal separator: ${s.replace(",", ".")}` };
    if (/^[-+]?[\d.,]+\s*\S+$/.test(s)) return { level: "bad", msg: `Only the number${rule.unit ? `, in ${rule.unit}` : ""}: ${s.replace(/[^\d.,+-]+$/, "").trim().replace(",", ".")}` };
    return { level: "bad", msg: `Not a number${rule.unit ? ` (in ${rule.unit})` : ""}` };
  }
  const v = Number(s);
  if (rule.int && !Number.isInteger(v)) return { level: "bad", msg: `${rule.what} must be a whole number` };
  if (rule.perUnit && v >= 5 && v <= 100) return { level: "bad", msg: `${rule.what} is per unit, 0–1: did you mean ${fvFmt(v / 100)}?` };
  if (!rule.signed && rule.min === 0 && v < 0) return { level: "bad", msg: `${rule.what} cannot be negative` };
  if (rule.min !== undefined && (rule.minOpen ? v <= rule.min : v < rule.min) && !(rule.min === 0 && rule.signed)) {
    return { level: "bad", msg: rule.min === -273.15 ? "Below absolute zero" : `${rule.what} must be ${rule.minOpen ? "above" : "at least"} ${fvFmt(rule.min)}` };
  }
  if (rule.max !== undefined && v > rule.max) return { level: "bad", msg: `${rule.what} must be at most ${fvFmt(rule.max)}` };
  // checks against other fields of the same row
  if (ctx.row && key === "v2_kmh" && FV_NUM.test(String(ctx.row.v1_kmh ?? "").trim()) && v <= Number(ctx.row.v1_kmh)) {
    return { level: "bad", msg: `The final speed must be above the initial speed (${ctx.row.v1_kmh} km/h)` };
  }
  if (ctx.row && /^D_(wheel|new|worn)_mm$/.test(key)) {                // REQ-VEH-097: new ≥ half worn ≥ fully worn
    const d = (x) => FV_NUM.test(String(ctx.row[x] ?? "").trim()) ? Number(ctx.row[x]) : null;
    const nw = key === "D_new_mm" ? v : d("D_new_mm"), hf = key === "D_wheel_mm" ? v : d("D_wheel_mm"), wo = key === "D_worn_mm" ? v : d("D_worn_mm");
    if ((nw !== null && hf !== null && nw < hf) || (hf !== null && wo !== null && hf < wo) || (nw !== null && wo !== null && nw < wo)) {
      return { level: "warn", msg: "Diameters should be new ≥ half worn ≥ fully worn" };
    }
    if (key === "D_wheel_mm" && nw === null) return { level: "warn", msg: "Enter the new wheel diameter too: the motor data are those of the new wheel" };
  }
  if (key === "coast_to_kmh" && v <= 0) return { level: "bad", msg: "Must be above 0 km/h" };   // REQ-PERF-091
  if (ctx.row && /_min(_|$)/.test(key)) {
    const other = ctx.row[key.replace(/_min(_|$)/, "_max$1")];
    if (other !== undefined && other !== "" && FV_NUM.test(String(other).trim()) && v > Number(other)) return { level: "bad", msg: `Above the maximum (${other})` };
  }
  const w = rule.warn ? rule.warn(v) : "";
  return w ? { level: "warn", msg: w } : null;
}

/* ------------------------------------------------------------------ fields on the page */
/* The key, row and context of an input, from its data-* attribute (data-bind="veh|davis.A_kN", data-ps="3|v1_kmh",
   data-arch-param="P_kW", data-am="1.1.1|AW0" = mass of an axle…). data-check="key" overrides it. */
function fvField(el) {
  const d = el.dataset || {};
  if (d.check) return { key: d.check, ctx: {} };
  if (d.am) return { key: "mass_t", ctx: { axle: true } };
  if (d.ar) return { key: "rotating_mass_t", ctx: {} };
  if (d.archParam) return d.kind && d.kind !== "choice" ? null : { key: d.archParam, ctx: {} };
  if (d.notch) return null;
  const P = S.project || {};
  const perf = P.performance || {};
  if (d.ps) { const [i, k] = d.ps.split("|"); return { key: k, ctx: { row: (perf.requirements || [])[i] } }; }
  if (d.cs) { const [i, k] = d.cs.split("|"); return { key: k, ctx: { row: (perf.cases || [])[i] } }; }
  if (d.bind) {
    const [prefix, path] = d.bind.split("|");
    const parts = path.split(".").filter((x) => !/^\d+$/.test(x));
    return { key: parts[parts.length - 1], ctx: { adhesion: parts.includes("adhesion"), signed: prefix === "line" && /^(P_kW|T_Nm)$/.test(parts[parts.length - 1]) } };
  }
  for (const [a, v] of Object.entries(d)) {
    if (typeof v !== "string" || !v.includes("|") || a === "help") continue;
    const seg = v.split("|").pop().split(".").filter((x) => !/^\d+$/.test(x));
    return { key: seg[seg.length - 1], ctx: {} };
  }
  return null;
}

function fvMark(el) {
  if (!el || el.type === "checkbox" || el.tagName === "SELECT" || el.tagName === "TEXTAREA") return;
  const f = fvField(el);
  const res = f ? fvCheck(f.key, el.value, f.ctx) : null;
  el.classList.toggle("fv-bad", !!res && res.level === "bad");
  el.classList.toggle("fv-warn", !!res && res.level === "warn");
  if (res) el.setAttribute("aria-invalid", res.level === "bad" ? "true" : "false"); else el.removeAttribute("aria-invalid");
  el.dataset.fvMsg = res ? res.msg : "";
  const lab = el.closest("label.field");
  let m = lab ? lab.querySelector(":scope > .fv-msg") : null;
  if (lab && res) {
    if (!m) { m = document.createElement("span"); m.className = "fv-msg"; m.setAttribute("role", "status"); lab.appendChild(m); }
    m.className = `fv-msg ${res.level}`;
    m.textContent = res.msg;
  } else if (m) m.remove();
  if (!lab) { if (res) el.title = res.msg; else if (el.title && el.dataset.fvTitle) el.title = ""; if (res) el.dataset.fvTitle = "1"; }
  if (document.activeElement === el) fvPop(el);
}

/* Message of a field outside a labelled form (a table cell): a small bubble under it while it has the focus. */
function fvPop(el) {
  let p = $("fvPop");
  const msg = el && el.dataset.fvMsg;
  if (!msg || el.closest("label.field")) { if (p) p.hidden = true; return; }
  if (!p) { p = document.createElement("div"); p.id = "fvPop"; p.className = "fv-pop"; p.setAttribute("role", "status"); document.body.appendChild(p); }
  const r = el.getBoundingClientRect();
  p.className = `fv-pop ${el.classList.contains("fv-bad") ? "bad" : "warn"}`;
  p.textContent = msg;
  p.hidden = false;
  p.style.left = Math.max(8, Math.min(window.innerWidth - 300, r.left)) + "px";
  p.style.top = (r.bottom + 6) + "px";
}

function fvScanPage(root = document) {
  root.querySelectorAll("input[type=text], input[type=number], input:not([type])").forEach(fvMark);
}

document.addEventListener("input", (ev) => { if (ev.target.matches && ev.target.matches("input")) fvMark(ev.target); }, true);
document.addEventListener("focusin", (ev) => { if (ev.target.matches && ev.target.matches("input")) fvPop(ev.target); });
document.addEventListener("focusout", () => { const p = $("fvPop"); if (p) p.hidden = true; });

/* Inputs drawn later (a page, an editor row, a window) are checked once they are on the page. */
let FV_PENDING = false;
new MutationObserver(() => {
  if (FV_PENDING) return;
  FV_PENDING = true;
  requestAnimationFrame(() => { FV_PENDING = false; fvScanPage(); });
}).observe(document.documentElement, { childList: true, subtree: true });

/* ------------------------------------------------------------------ the whole project */
/* Every value of the project that is wrong or unusual: [{ level, msg, where, field, route, select }]. */
function fvProject(P = S.project) {
  const out = [];
  if (!P) return out;
  const add = (key, val, ctx, where, field, route, css, select) => {
    const r = fvCheck(key, val, ctx);
    if (r) out.push({ ...r, where, field, route, css, select });
  };
  const veh = P.vehicle || {};
  const VL = { "davis.A_kN": "Running resistance A", "davis.B_kN_per_kmh": "Running resistance B", "davis.C_kN_per_kmh2": "Running resistance C",
    "adhesion.traction": "Traction adhesion", "adhesion.brake": "Braking adhesion" };
  const rr = veh.running_resistance || {}, rrf = rr.formula && rr.formula !== "davis" ? rr.formula : null;   // REQ-VEH-098
  const rrIn = rrf ? Object.fromEntries(Object.entries(rr[rrf] || {}).filter(([k]) => k !== "curve")) : {};
  for (const [k, v] of Object.entries(rrIn)) add(k, v, {}, "Vehicle → Axles and masses", `Running resistance ${k.split("_")[0]}`, "veh.masses", `[data-bind="veh|running_resistance.${rrf}.${k}"]`);
  for (const [g, o] of [[rrf ? "" : "davis", rrf ? null : veh.davis], ["adhesion", veh.adhesion], ["towed_davis", veh.towed_davis]]) {
    for (const [k, v] of Object.entries(o || {})) if (!(g === "adhesion" && k === "mass")) add(k, v, { adhesion: g === "adhesion" }, "Vehicle → Axles and masses", VL[`${g}.${k}`] || `${g} ${k}`, "veh.masses", `[data-bind="veh|${g}.${k}"]`);
  }
  for (const [a, x] of Object.entries(veh.axles || {})) {
    for (const [lc, m] of Object.entries((x || {}).mass_t || {})) add("mass_t", m, { axle: true }, "Vehicle → Axles and masses", `Mass of axle ${a} in ${lc}`, "veh.masses", `[data-am="${a}|${lc}"]`);
    add("rotating_mass_t", (x || {}).rotating_mass_t, {}, "Vehicle → Axles and masses", `Dynamic mass of axle ${a}`, "veh.masses", `[data-ar="${a}"]`);
  }
  (veh.modes || []).forEach((m, i) => add("v_max_kmh", m.v_max_kmh, {}, "Vehicle → Modes", `Maximum speed of ${m.name || m.id}`, "veh.modes", `[data-md="${i}|v_max_kmh"]`));
  const types = Object.fromEntries(((S.lib || {}).architecture || []).map((t) => [t.type, t]));
  for (const n of ((P.architecture || {}).nodes || [])) {
    const t = types[n.type] || { params: [] };
    for (const [k, v] of Object.entries(n.params || {})) {
      const p = (t.params || []).find((x) => x.key === k);
      if (p && p.kind && p.kind !== "number" && p.kind !== "float" && p.kind !== "int") continue;
      if (v !== null && typeof v === "object") continue;
      add(k, v, { row: n.params }, `Power architecture → ${n.name || n.id}`, p ? `${p.label}${p.unit ? ` (${p.unit})` : ""}` : k, "arch", null, { node: n.id });
    }
  }
  const perf = P.performance || {};
  const PL = (S.lib || {}).perf_field_labels || {}, CL = (S.lib || {}).case_fields || {};
  (perf.requirements || []).forEach((q, i) => {
    for (const [k, v] of Object.entries(q)) if (!["id", "name", "notes", "type", "load", "mode", "power_source"].includes(k)) {
      add(k, v, { row: q }, `Static requirements → ${q.id || i + 1}`, PL[k] || (k === "limit" ? "Required value" : k), "perf.static", `[data-ps="${i}|${k}"]`, { ps: i });
    }
  });
  (perf.cases || []).forEach((c, i) => {
    for (const [k, v] of Object.entries(c)) if (!["id", "name", "notes"].includes(k) && (v === null || typeof v !== "object")) {
      add(k, v, { row: c }, `Simulation cases → ${c.id || i + 1}`, CL[k] || k, "perf.cases", `[data-cs="${i}|${k}"]`, { cs: i });
    }
  });
  for (const [k, v] of Object.entries(P.thermal || {})) {
    if (v === null || typeof v !== "object") add(k, v, {}, "Thermal → Simulations", k, "thermal.run", `[data-bind="thermal|${k}"]`);
  }
  return out;
}

/* Go to a value to check: its page, its row or component selected, the field focused. */
function fvGo(it) {
  const s = it.select || {};
  if (s.ps !== undefined) S.ui.psOpen = s.ps;
  if (s.cs !== undefined) S.ui.csSel = s.cs;
  go(it.route);
  setTimeout(() => {
    if (s.node) { const d = S.ui.diagram; if (d && d.node && d.node(s.node)) d.select({ kind: "node", id: s.node }); }
    const f = it.css && document.querySelector(it.css);
    if (f) { f.scrollIntoView({ block: "center", behavior: "smooth" }); f.focus({ preventScroll: true }); fvMark(f); }
  }, 90);
}

/* «N values to check» in the status bar; its list goes to each one. */
function fvStatus() {
  const all = fvProject();
  if (!all.length) return "";
  const bad = all.filter((x) => x.level === "bad").length;
  const txt = bad ? `${bad} ${bad > 1 ? "wrong values" : "wrong value"}${all.length > bad ? ` · ${all.length - bad} unusual` : ""}` : `${all.length} ${all.length > 1 ? "unusual values" : "unusual value"}`;
  return `<button type="button" class="sb-check ${bad ? "bad" : "warn"}" id="fvBtn" title="Values of the project to check: click to see the list">${esc(txt)}</button>`;
}

function fvList() {
  const all = fvProject();
  if (typeof mbClose === "function") mbClose();
  const old = $("fvList"); if (old) { old.remove(); return; }
  const box = document.createElement("div");
  box.id = "fvList";
  box.className = "fv-list";
  box.setAttribute("role", "dialog");
  box.setAttribute("aria-label", "Values to check");
  box.innerHTML = `<div class="fv-list-head"><b>Values to check</b><span class="muted">${all.length ? "Click one to go to it" : "Every value looks right"}</span><button type="button" class="btn small ghost" data-fvclose aria-label="Close">✕</button></div>
    <div class="fv-list-body">${all.map((x, i) => `<button type="button" class="fv-item ${x.level}" data-fvi="${i}"><i aria-hidden="true"></i><span><b>${esc(x.field)}</b> <span class="muted">· ${esc(x.where)}</span><br>${esc(x.msg)}</span></button>`).join("")}</div>`;
  document.body.appendChild(box);
  box.addEventListener("click", (ev) => {
    if (ev.target.closest("[data-fvclose]")) { box.remove(); return; }
    const b = ev.target.closest("[data-fvi]");
    if (b) { box.remove(); fvGo(all[Number(b.dataset.fvi)]); }
  });
  setTimeout(() => document.addEventListener("mousedown", function off(ev) {
    if (!box.contains(ev.target) && !ev.target.closest("#fvBtn")) { box.remove(); document.removeEventListener("mousedown", off); }
  }), 0);
}

/* Before a calculation: say so when a value is wrong (the calculation still runs, REQ-GEN-062). */
function fvBeforeRun(path) {
  if (!/^\/api\/(perf|thermal|veh|vehicle)\//.test(path || "")) return;
  const bad = fvProject().filter((x) => x.level === "bad");
  if (bad.length) toast(`${bad.length} value${bad.length > 1 ? "s are" : " is"} wrong (${bad[0].field}: ${bad[0].msg}${bad.length > 1 ? "; see the status bar" : ""}): the results may be wrong`, "warn");
}
