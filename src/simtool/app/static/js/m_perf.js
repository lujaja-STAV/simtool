/* Performance module: static requirements, routes, simulation cases (batch) and results. */
"use strict";

const perfTracks = () => S.project.performance.tracks || (S.project.performance.tracks = []);
const perfCases = () => S.project.performance.cases || (S.project.performance.cases = []);
/* the cases that are simulated (REQ-PERF-082): a case with enabled: false is kept but left out of every run */
const perfActive = () => perfCases().filter((c) => c.enabled !== false);
const modeOpts = () => vehModes().map((m) => [m.id, m.name]);
const opt = (list, v) => list.map((o) => { const [k, l] = Array.isArray(o) ? o : [o, o];
  return `<option value="${esc(k)}" ${String(k) === String(v) ? "selected" : ""}>${esc(l)}</option>`; }).join("");
/* Times always as hh:mm:ss, two digits each (REQ-PERF-036). */
const mmss = (x) => { if (x == null) return "—"; const r = Math.round(x), h = Math.floor(Math.abs(r) / 3600), m = Math.floor(Math.abs(r) % 3600 / 60), s = Math.abs(r) % 60;
  return `${r < 0 ? "-" : ""}${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`; };

/* ================================================================== static requirements */
page("perf.static", {
  render(el) {
    el.innerHTML = pageHead("Static requirements", "Validation without a route: accelerations, times, balancing speeds and electric brake, in any mode and at any line voltage",
      `<div class="seg" role="group" aria-label="View"><button type="button" class="${S.ui.psMatrix ? "" : "on"}" data-psview="one">One voltage each</button><button type="button" class="${S.ui.psMatrix ? "on" : ""}" data-psview="all">At every voltage</button></div>
       <button type="button" class="btn" id="psAdd">Add requirement</button><button type="button" class="btn" id="psExport">Export Excel</button>
       <button type="button" class="btn primary" id="psEval">Evaluate</button>`) + `<div class="card"><div class="table-wrap"><table class="table edit" id="psTable"></table></div></div>
      <p class="hint">Click a requirement to edit it; the «?» next to each field explains it. Adhesion and the running resistance of towed loads: Vehicle → Axles and masses.</p>`;
    $("psAdd").onclick = () => {
      const reqs = S.project.performance.requirements;
      reqs.push({ id: `P-${String(reqs.length + 1).padStart(2, "0")}`, type: "acc_initial", name: "New requirement", limit: 1.0,
        load: vehLoads()[0], mode: (vehModes()[0] || {}).id, gradient_permil: 0, traction_fraction: 1.0, vehicles: 1 });
      histNext("add a static requirement");
      markDirty("perf");
      S.ui.psOpen = reqs.length - 1;
      perfStaticTable();
      perfStaticEval();
    };
    $("psEval").onclick = () => S.ui.psMatrix ? perfStaticMatrixEval(true) : perfStaticEval(true);
    $("psExport").onclick = perfExcel;
    el.querySelectorAll("[data-psview]").forEach((b) => b.onclick = () => { S.ui.psMatrix = b.dataset.psview === "all"; refresh(); });
    lvEnsure(() => { if (S.route === "perf.static") S.ui.psMatrix ? perfStaticMatrix() : perfStaticTable(); });   // REQ-PERF-105
    if (S.ui.psMatrix) { perfStaticMatrix(); perfStaticMatrixEval(); return; }
    perfStaticTable();
    perfStaticEval();
  },
});

/* Sub-tabs of Static requirements (REQ-PERF-087) */
page("perf.curves", {
  render(el) {
    el.innerHTML = pageHead("Effort curves", "Tractive and braking efforts of the train and accelerations of one vehicle, for a load case and a mode") + '<div id="pcBox"></div>';
    perfCurvesBox();
  },
});
page("perf.stopping", {
  render(el) {
    el.innerHTML = pageHead("Stopping distances", "Stopping distance of every mode from each speed (EN 14531-1)") + '<div id="sdBox"></div>';
    perfStoppingBox();
  },
});

/* ------------------------------------------- stopping distances of every mode (REQ-PERF-077, EN 14531-1) */
function perfStoppingBox() {
  const P = S.project.performance;
  const cfg = P.stopping || {};
  const loads = vehLoads();
  const val = (k, d = "") => esc(cfg[k] ?? d);
  const res = S.cache["perf.stopping"] && S.cache["perf.stopping"].data;
  const inp = (k, lab, help, ph = "") => `<label class="field"><span>${esc(lab)} ${helpBtn(help)}</span><input type="text" name="${k}" data-sd="${k}" value="${val(k)}" placeholder="${esc(ph)}"></label>`;
  $("sdBox").innerHTML = `<div class="card"><div class="card-head"><span class="card-title">Settings</span><span class="muted">stopping distance of every mode at each speed, EN 14531-1 response</span><span class="grow"></span>
      <button type="button" class="btn small" id="sdCopy" ${res ? "" : "disabled"}>Copy table</button><button type="button" class="btn small primary" id="sdRun">Calculate</button></div>
    <div class="form two-col pc-form">
      <label class="field"><span>Load case</span><select data-sd="load">${loads.map((l) => `<option ${l === (cfg.load || loads[loads.length - 1]) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <label class="field"><span>Brake ${helpBtn(PS_HELP.brake)}</span><select data-sd="brake">${opt(S.lib.perf_brakes, cfg.brake || "emergency")}</select></label>
      ${inp("gradient_permil", "Gradient (‰)", "Negative = downhill: the worst case for braking.", "0")}
      ${inp("speeds", "Initial speeds (km/h)", "Separated by commas, e.g. 40, 60, 80, 100.", "e.g. 40, 60, 80")}
      ${inp("t_a_s", "Delay time t_a (s)", PS_HELP.t_a_s, "0")}
      ${inp("t_b_s", "Build-up time t_b (s)", PS_HELP.t_b_s, "0")}
      ${(cfg.brake || "emergency") === "service" ? inp("decel_mps2", "Service deceleration (m/s²)", PS_HELP.decel_mps2, "1.0") : ""}
      ${inp("limits", "Limits (m), one per speed", "Optional, separated by commas in the order of the speeds; empty or «-» = no limit. Distances above the limit are shown in red.", "e.g. 50, 110, 190")}
    </div></div><div id="sdOut">${res ? perfStoppingHtml(res) : '<p class="hint">Enter the speeds and press «Calculate». The table is also in the PDF report.</p>'}</div>`;
  $("sdBox").querySelectorAll("[data-sd]").forEach((i) => i.onchange = () => {
    P.stopping = { ...(P.stopping || {}) };
    const k = i.dataset.sd;
    if (i.value.trim() === "") delete P.stopping[k];
    else P.stopping[k] = ["load", "brake", "speeds", "limits"].includes(k) ? i.value : Number(i.value.replace(",", "."));
    histNext("change the stopping distances");
    markDirty("perf");
    if (k === "brake") perfStoppingBox();
  });
  $("sdRun").onclick = async () => {
    try {
      const r = await busy("Calculating the stopping distances…", () => api("/api/perf/stopping", { project: S.project }));
      if (r) { S.cache["perf.stopping"] = { data: r, stale: false }; perfStoppingBox(); }
    } catch (e) { toast(e.message, "error"); }
  };
  $("sdCopy").onclick = () => { const t = $("sdTable"); if (t) copyTable(t); };
}

function perfStoppingHtml(d) {
  const lim = d.limits || [];
  return `<div class="card"><div class="card-head primary"><span class="card-title">Stopping distances (m)</span><span class="muted">${esc(d.brake_label)} · ${esc(d.load)} · ${fmt(d.gradient_permil, 0)} ‰ · t_e ${fmt(d.t_a_s + d.t_b_s / 2, 2)} s</span></div>
    <div class="table-wrap"><table class="table" id="sdTable"><thead><tr><th>Mode</th>${d.speeds.map((v) => `<th class="num">${fmt(v, 0)} km/h</th>`).join("")}</tr></thead><tbody>
    ${lim.some((x) => x != null) ? `<tr><td><b>Limit</b></td>${d.speeds.map((v, j) => `<td class="num muted">${lim[j] == null ? "—" : fmt(lim[j], 0)}</td>`).join("")}</tr>` : ""}
    ${d.rows.map((r) => r.error ? `<tr><td><b>${esc(r.name)}</b></td><td colspan="${d.speeds.length}" class="bad-text">${esc(r.error)}</td></tr>`
      : `<tr><td><b>${esc(r.name)}</b></td>${r.cells.map((c) => c.error ? `<td class="num muted" title="${esc(c.error)}">—</td>`
        : `<td class="num${c.over ? " bad-text" : ""}" title="${fmt(c.time_s, 1)} s · mean deceleration ${fmt(c.mean_decel_mps2, 2)} m/s²">${c.over ? "<b>" : ""}${fmt(c.distance_m, 0)}${c.over ? "</b>" : ""}</td>`).join("")}</tr>`).join("")}
    </tbody></table></div></div>`;
}

/* ------------------------------------------- effort curves of the vehicle (REQ-PERF-061/062, multiple traction 056) */
function perfCurvesSet() {
  const P = S.project.performance;
  return P.curves || (P.curves = { ...S.lib.perf_curves_default });
}

function perfCurvesBox() {
  const u = S.ui.vc || (S.ui.vc = { load: vehLoads()[Math.min(2, vehLoads().length - 1)], mode: (vehModes()[0] || {}).id });
  if (!vehLoads().includes(u.load)) u.load = vehLoads()[0];
  if (!vehModes().some((m) => m.id === u.mode)) u.mode = (vehModes()[0] || {}).id;
  const cs = perfCurvesSet(), L = S.lib.perf_curves_labels;
  const inp = (k, help) => `<label class="field"><span>${esc(L[k] || k)} ${helpBtn(help)}</span><input type="text" data-pc="${k}" value="${esc(cs[k] ?? "")}"${k === "voltages" ? ' placeholder="e.g. 1050, 1350, 1500, 1800"' : ""}></label>`;
  const aLim = !!cs.a_limit;
  const aBox = `<label class="field"><span>${esc(L.a_limit || "Limit by the maximum acceleration")} ${helpBtn("The traction effort is cut so that the acceleration of the vehicle on level track never exceeds the maximum acceleration below, as the driver or ATO limits it in service. Off = full effort of the motors.")}</span><input type="checkbox" data-pcc="a_limit"${aLim ? " checked" : ""}></label>
      <label class="field"><span>${esc(L.a_max_mps2 || "Maximum acceleration (m/s²)")} ${helpBtn("Acceleration above which the traction effort is cut (level track). Only used when the limit by the maximum acceleration is ticked.")}</span><input type="text" data-pc="a_max_mps2" value="${esc(cs.a_max_mps2 ?? 1.2)}"${aLim ? "" : " disabled"}></label>`;
  $("pcBox").innerHTML = `<div class="card"><div class="card-head"><span class="card-title">Settings of the curves</span><span class="muted">efforts of the train, accelerations of one vehicle</span></div>
    <div class="form two-col pc-form">
      <label class="field"><span>Load case</span><select id="vcLoad">${vehLoads().map((l) => `<option ${l === u.load ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>
      <label class="field"><span>Mode</span><select id="vcMode">${vehModes().map((m) => `<option value="${esc(m.id)}" ${m.id === u.mode ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select></label>
      ${inp("vehicles", "Vehicles coupled in multiple traction: effort, mass, running resistance and auxiliaries are n times those of one vehicle. The plots show the efforts of the whole train; the accelerations are those of one vehicle.")}
      ${inp("towed_static_t", "Mass of the towed load of the whole train (wagons without traction), used for the gradient and curve forces. 0 = no towed load. Its running resistance is defined in Vehicle.")}
      ${inp("towed_dynamic_t", "Towed mass including the equivalent mass of the rotating inertia of the wheelsets, used for the acceleration. Empty = the static mass.")}
      ${inp("aux_P_kW", "Auxiliary power of each vehicle taken from the line, which reduces the power left for traction under the current limit.")}
      ${inp("I_catenary_max_A", "Fixed catenary current used for the analysis: the line current that the catenary can give to the whole train. The traction effort is limited so that P_wheel/η + P_aux ≤ I·U, as in the simulation. The pantograph limit of each vehicle (pantograph component) also applies. 0 = no catenary limit, only the pantograph limit.")}
      ${inp("voltages", "One curve per line voltage, e.g. 1050, 1350, 1500, 1800: the current limit gives less power at lower voltage and the table «Traction against line voltage» of the vehicle reduces the motor power and effort. Separate the values with commas. Empty = the line voltage of the pantograph.")}
      ${aBox}
    </div></div><div id="vcOut"><p class="empty">Calculating…</p></div>`;
  $("vcLoad").onchange = () => { u.load = $("vcLoad").value; vehCurves(); };
  $("vcMode").onchange = () => { u.mode = $("vcMode").value; vehCurves(); };
  $("pcBox").querySelectorAll("[data-pcc]").forEach((el) => el.addEventListener("change", () => {
    cs[el.dataset.pcc] = el.checked;
    const t = $("pcBox").querySelector('[data-pc="a_max_mps2"]');
    if (t) t.disabled = !el.checked;
    markDirty("perf");
    vehCurves();
  }));
  $("pcBox").querySelectorAll("[data-pc]").forEach((el) => el.addEventListener("change", () => {
    const k = el.dataset.pc;
    cs[k] = k === "voltages" ? el.value.trim() : scalar(el.value, cs[k]);
    markDirty("perf");
    vehCurves();
  }));
  vehCurves();
}

async function vehCurves() {
  const u = S.ui.vc, out = $("vcOut");
  if (!out) return;
  let r;
  try { r = await api("/api/perf/curves", { project: S.project, load: u.load, mode: u.mode }); }
  catch (e) { out.innerHTML = `<div class="banner error">${esc(e.message)}</div>`; return; }
  const s = r.summary;
  const lim = s.I_lim_vehicle_A > 0;
  const who = s.vehicles > 1 ? `the ${s.vehicles} vehicles` : "the vehicle";
  const notes = [];
  if (lim) notes.push(`current limit per vehicle ${fmt(s.I_lim_vehicle_A, 0)} A (${s.n_pant} pantograph(s)${s.I_pant_A ? ` of ${fmt(s.I_pant_A, 0)} A` : ""})`);
  if (r.settings.I_catenary_max_A > 0) notes.push(`catenary ${fmt(r.settings.I_catenary_max_A, 0)} A for the train`);
  if (s.line_voltage_table) notes.push("table «Traction against line voltage» of the vehicle applied");
  if (s.a_limit) notes.push(`acceleration limited to ${fmt(s.a_max_mps2, 2)} m/s²`);
  const factors = (w) => (Math.abs(w.k_power - 1) < 1e-9 && Math.abs(w.k_effort - 1) < 1e-9) ? `<span class="muted">—</span>` : `${fmt(w.k_power, 2)} / ${fmt(w.k_effort, 2)}`;
  const table = r.rows.length ? `<div class="card"><div class="card-head"><span class="card-title">Effort and line current at each line voltage</span></div>
      <div class="card-body"><p class="hint">${notes.length ? esc(notes.join("; ").replace(/^./, (c) => c.toUpperCase())) + ". " : ""}Effort of ${who}, acceleration on level track with all the traction and line current of the train, at each speed.</p>
      <div class="table-wrap"><table class="table pc-table"><thead>
        <tr><th rowspan="2">Line voltage</th><th rowspan="2" class="num">Power / effort<br>factor</th><th rowspan="2" class="num">Limited from</th><th rowspan="2" class="num">Max power<br>at the wheel</th><th rowspan="2" class="num">Max line<br>current</th><th colspan="${r.speeds.length}" class="ctr">Effort · acceleration · line current at</th></tr>
        <tr>${r.speeds.map((v) => `<th class="num">${v} km/h</th>`).join("")}</tr></thead><tbody>
      ${r.rows.map((w) => `<tr><td>${fmt(w.U_V, 0)} V</td><td class="num">${factors(w)}</td><td class="num">${w.limit_from_kmh == null ? `<span class="muted">not limited</span>` : fmt(w.limit_from_kmh, 0) + " km/h"}</td><td class="num">${fmt(w.P_wheel_max_kW, 0)} kW</td><td class="num">${fmt(w.I_line_max_A, 0)} A</td>
        ${w.effort_kN.map((f, i) => `<td class="num">${fmt(f, 0)} kN<br><span class="muted">${fmt(w.acc[i], 2)} m/s²</span><br><span class="muted">${fmt((w.I_line_A || [])[i], 0)} A</span></td>`).join("")}</tr>`).join("")}</tbody></table></div></div></div>`
    : `<div class="card"><div class="card-body"><p class="hint">No line voltage to show: set the line voltages in the settings or the line voltage of the pantograph component.</p></div></div>`;
  out.innerHTML = `<div class="kpis">${kpi(fmt(s.F_start_kN, 1) + " kN", `Starting effort · ${s.n_traction} of ${s.n_motors} motors`)}
      ${kpi(fmt(s.a0, 2) + " m/s²", `Starting acceleration on level track · ${fmt(s.mass_t, 1)} t`)}
      ${kpi(fmt(s.v_max_kmh, 0) + " km/h", "Maximum speed (motors and mode)")}
      ${kpi(fmt(s.friction_kN, 0) + " kN", `Friction brake · electric brake on ${Math.max(s.n_regen, s.n_rheo)} motors`)}</div>` + table + figuresHtml(r.figures, true);
}

async function perfExcel() {
  const b = await job("Running the cases and exporting…", "/api/perf/export", { project: S.project });
  if (b) download(b, "performance.xlsx");
}

/* Power source condition of a static requirement (REQ-PERF-066) */
const PS_SOURCES = [["electric", "Electric"], ["ess", "ESS"], ["diesel", "Diesel"], ["hybrid", "Hybrid"]];
/* Wheel state of a check or case (REQ-PERF-096) */
const PS_WHEELS = [["half", "Half worn"], ["new", "New"], ["worn", "Fully worn"]];

/* Table of static requirements (REQ-PERF-068): one line per requirement, read and not edited (full name, conditions
   in one text, criterion, value, margin and result always visible); a click on a line opens its editor just below. */
const PS_HELP = {
  traction_fraction: "Traction available (0–1): 1 = all the traction of the mode; e.g. 0.5 = half of it.",
  vehicles: "Vehicles coupled in multiple traction: effort, mass and running resistance n times, so the accelerations are those of one vehicle.",
  towed_static_t: "Wagons hauled by all the vehicles, used on gradients and curves. Its running resistance is in Vehicle → Axles and masses.",
  towed_dynamic_t: "Towed mass including the rotating inertia, used for the acceleration. Empty = the static mass.",
  gradient_permil: "Positive gradient = uphill.",
  brake: "Emergency: the friction brake only (the electric brake is not counted), limited by the adhesion in braking. Service: the electric brake blended with the friction brake, as in the runs, limited to the service deceleration.",
  t_a_s: "Delay time t_a of EN 14531-1: from the brake command until the brake effort starts to build up.",
  t_b_s: "Build-up time t_b of EN 14531-1: from the start of the build-up to the full effort. The equivalent response time is t_a + t_b/2.",
  decel_mps2: "Service brake only: deceleration the service brake is set to (m/s²).",
  wheels: "Wheel diameter of every wheelset used in this check: new, half worn (the usual design value) or fully worn. The motor data are those of the new wheel: with worn wheels the torque is limited so that the maximum effort at the wheel stays that of the new wheel, and the motors reach their maximum speed at a lower vehicle speed.",
  line_voltage_V: "Line voltage of the check (V). Empty = nominal: no reduction. At another voltage the traction follows the traction curve of Vehicle → Line voltage, and the electric brake of the brake checks the curves of the brake to the line and of the chopper. The buttons give the voltages of the vehicle.",
  power_source: "Sources that feed the train in this check: Electric (line only), ESS (traction batteries only), Diesel (gensets only) or Hybrid (all). In ESS and Diesel the effort is limited by the power of those sources at the DC link.",
};

/* Mark of a note (REQ-PERF-070): the text on hover. */
const noteMark = (n) => n && String(n).trim() ? ` <span class="note-mark" title="${esc(String(n).trim())}" aria-label="Notes: ${esc(String(n).trim())}"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4h16v12H8l-4 4z"/></svg></span>` : "";

function psConditions(r, t) {
  const f = (k) => t.fields.includes(k) && r[k] !== undefined && r[k] !== "" && r[k] !== null;
  const mode = (vehModes().find((m) => m.id === r.mode) || {}).name || r.mode;
  const src = (PS_SOURCES.find(([k]) => k === (r.power_source || "electric")) || [, ""])[1];
  const out = [];
  if (f("load")) out.push(r.load);
  if (f("mode")) out.push(mode);
  if (t.fields.includes("power_source")) out.push(src);
  if (t.fields.includes("wheels") && r.wheels && r.wheels !== "half") out.push(`${(PS_WHEELS.find(([k]) => k === r.wheels) || [, r.wheels])[1].toLowerCase()} wheels`);
  if (f("gradient_permil") && Number(r.gradient_permil)) out.push(`${fmt(Number(r.gradient_permil), 0)} ‰`);
  if (t.fields.includes("brake")) out.push(`${r.brake || "emergency"} brake from ${r.v_kmh} km/h · t_a ${r.t_a_s || 0} s · t_b ${r.t_b_s || 0} s`);
  else if (f("v_kmh")) out.push(`at ${r.v_kmh} km/h`);
  if (f("v1_kmh") && f("v2_kmh")) out.push(`${r.v1_kmh}→${r.v2_kmh} km/h`);
  else if (f("v1_kmh") && Number(r.v1_kmh)) out.push(`from ${r.v1_kmh} km/h`);
  if (f("distance_m")) out.push(`${r.distance_m} m`);
  if (f("traction_fraction") && Number(r.traction_fraction) !== 1) out.push(`traction ${r.traction_fraction}`);
  if (f("vehicles") && Number(r.vehicles) > 1) out.push(`${r.vehicles} vehicles`);
  if (f("towed_static_t") && Number(r.towed_static_t)) out.push(`towed ${r.towed_static_t} t`);
  return out.join(" · ");
}

function perfStaticTable() {
  const T = S.lib.perf_requirement_types, L = S.lib.perf_field_labels || {};
  const reqs = S.project.performance.requirements;
  const res = (S.cache["perf.static"] && S.cache["perf.static"].data) || {};
  const byId = Object.fromEntries((res.results || []).map((r) => [r.id, r]));
  if (S.ui.psOpen != null && !reqs[S.ui.psOpen]) S.ui.psOpen = null;
  const act = document.activeElement, keep = act && act.dataset && act.dataset.ps;   // focus survives a new evaluation
  const field = (r, i, key) => {
    const lab = `<span>${esc(L[key] || key)}${helpBtn(PS_HELP[key])}</span>`;
    if (key === "load") return `<label class="field">${lab}<select data-ps="${i}|load">${opt(vehLoads(), r.load)}</select></label>`;
    if (key === "mode") return `<label class="field">${lab}<select data-ps="${i}|mode">${opt(modeOpts(), r.mode)}</select></label>`;
    if (key === "power_source") return `<label class="field">${lab}<select data-ps="${i}|power_source">${opt(PS_SOURCES, r.power_source || "electric")}</select></label>`;
    if (key === "wheels") return `<label class="field">${lab}<select data-ps="${i}|wheels">${opt(PS_WHEELS, r.wheels || "half")}</select></label>`;
    if (key === "brake") return `<label class="field">${lab}<select data-ps="${i}|brake">${opt(S.lib.perf_brakes, r.brake || "emergency")}</select></label>`;
    if (key === "line_voltage_V") {                                    // REQ-PERF-105: voltages of the vehicle as buttons
      const th = lvThresholds(), U = r.line_voltage_V;
      const btns = lvNamedVoltages(th).map(([n, u]) => `<button type="button" class="btn small ${Number(U) === u ? "primary" : ""}" data-pslv="${i}|${u}">${esc(n)} ${fmt(u, 0)}</button>`).join("");
      return `<div class="field ps-lvf">${lab}<div class="ps-lv"><input type="text" data-ps="${i}|line_voltage_V" value="${esc(U ?? "")}" placeholder="${esc(tr("nominal"))}" aria-label="${esc(L[key] || key)}"> V ${btns}</div>
        ${U !== "" && U !== undefined && U !== null ? `<div class="hint">${fmtT("At {} V", fmt(Number(U), 0))}: ${lvBadges(U, LV_CURVES) || esc(tr("no line voltage diagram in the vehicle"))}</div>` : ""}</div>`;
    }
    return `<label class="field">${lab}<input type="text" data-ps="${i}|${key}" value="${esc(r[key] ?? "")}"></label>`;
  };
  const editor = (r, i) => {
    const t = T[r.type] || { unit: "", op: "", fields: [] };
    return `<tr class="ps-edit"><td colspan="9"><div class="ps-form">
      <label class="field ps-id"><span>Id</span><input type="text" data-ps="${i}|id" value="${esc(r.id)}"></label>
      <label class="field ps-name"><span>Requirement</span><input type="text" data-ps="${i}|name" value="${esc(r.name)}"></label>
      <label class="field ps-type"><span>Type</span><select data-ps="${i}|type">${opt(Object.entries(T).map(([k, x]) => [k, x.label]), r.type)}</select></label>
      <label class="field ps-lim"><span>Required value (${t.op === ">=" ? "at least" : "at most"}, ${esc(t.unit)})</span><input type="text" data-ps="${i}|limit" value="${esc(r.limit)}"></label>
      ${t.fields.map((k) => field(r, i, k)).join("")}
      <label class="field ps-notes"><span>Notes ${helpBtn("Where the requirement comes from (document, customer, date…) or anything worth remembering. Shown on hover in the table and listed in the PDF report and the Excel export.")}</span><textarea data-ps="${i}|notes" rows="2" class="ui" placeholder="e.g. Customer specification, rev. B, §4.2">${esc(r.notes || "")}</textarea></label>
      <div class="ps-actions"><button type="button" class="btn small" data-psclose>Done</button><button type="button" class="btn small danger" data-psdel="${i}">Delete requirement</button></div>
    </div></td></tr>`;
  };
  const ICON_EDIT = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16z"/></svg>';
  $("psTable").innerHTML = `<thead><tr><th>Id</th><th>Requirement</th><th>Conditions</th><th>Line voltage</th><th>Criterion</th><th class="num">Value</th><th class="num">Margin</th><th>Result</th><th></th></tr></thead><tbody>` +
    (reqs.length ? "" : `<tr><td colspan="9"><p class="empty">No static requirements yet. <button type="button" class="btn small primary" data-psadd>Add requirement</button></p></td></tr>`) +
    reqs.map((r, i) => {
      const t = T[r.type] || { unit: "", op: "", fields: [], label: r.type };
      const e = byId[r.id], open = S.ui.psOpen === i;
      const res = e ? (e.error ? `<span class="tag bad" title="${esc(e.error)}">Error</span>` : badge(e.pass)) : badge(null);
      return `<tr class="ps-row${open ? " open" : ""}" data-psrow="${i}" tabindex="0" title="Click to edit">
        <td class="mono nowrap">${esc(r.id)}</td>
        <td class="ps-req"><b>${esc(r.name)}${noteMark(r.notes)}</b><span class="muted">${esc(t.label)}</span></td>
        <td class="ps-cond">${esc(psConditions(r, t))}</td>
        <td class="nowrap">${t.fields.includes("line_voltage_V") ? lvTag(r.line_voltage_V) : ""}</td>
        <td class="nowrap">${t.op === ">=" ? "≥" : "≤"} ${esc(r.limit)} ${esc(t.unit)}</td>
        <td class="num">${e && !e.error ? fmt(e.value, t.unit === "s" || t.unit === "m" ? 1 : 2) + " " + esc(t.unit) : "—"}</td>
        <td class="num">${e && e.margin_pct != null ? (e.margin_pct > 0 ? "+" : "") + fmt(e.margin_pct, 1) + " %" : "—"}</td>
        <td class="nowrap">${res}${e && !e.error && e.P_sources_kW != null ? ` <span class="muted" title="Power of the sources of the condition at the DC link that limits the effort">${fmt(e.P_sources_kW, 0)} kW</span>` : ""}</td>
        <td class="nowrap"><button type="button" class="btn small ghost icon" data-psedit="${i}" aria-label="Edit ${esc(r.id)}" title="Edit">${ICON_EDIT}</button></td></tr>` + (open ? editor(r, i) : "");
    }).join("") + "</tbody>";
  const tbl = $("psTable");
  tbl.querySelectorAll("[data-psrow]").forEach((tr) => {
    const toggle = () => { const i = Number(tr.dataset.psrow); S.ui.psOpen = S.ui.psOpen === i ? null : i; perfStaticTable();
      const f = S.ui.psOpen != null && tbl.querySelector(`[data-ps="${i}|name"]`); if (f) f.focus(); };
    tr.addEventListener("click", (ev) => { if (!ev.target.closest(".help")) toggle(); });
    tr.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggle(); } });
  });
  tbl.querySelectorAll("[data-psclose]").forEach((b) => b.onclick = () => { S.ui.psOpen = null; perfStaticTable(); });
  tbl.querySelectorAll("[data-psadd]").forEach((b) => b.onclick = () => $("psAdd").click());
  tbl.querySelectorAll("[data-ps]").forEach((inp) => inp.addEventListener("change", () => {
    const [i, k] = inp.dataset.ps.split("|");
    const r = reqs[Number(i)];
    r[k] = k === "line_voltage_V" && inp.value.trim() === "" ? "" : ["id", "name", "type", "load", "mode", "power_source", "wheels", "notes", "brake"].includes(k) ? inp.value : scalar(inp.value, r[k]);
    if (k === "notes") { if (!r.notes.trim()) delete r.notes; histNext(`change ${r.id} · notes`); markDirty("notes"); perfStaticTable(); return; }   // REQ-PERF-070: results stay valid
    if (k === "type") for (const f of T[r.type].fields) if (r[f] === undefined) r[f] = f === "traction_fraction" || f === "vehicles" ? 1 : f === "towed_dynamic_t" ? "" : f === "load" ? vehLoads()[0] : f === "mode" ? (vehModes()[0] || {}).id : f === "power_source" ? "electric" : f === "wheels" ? "half" : f === "brake" ? "emergency" : f === "t_a_s" ? 0.5 : f === "t_b_s" ? 1.5 : f === "decel_mps2" ? 1.0 : f === "v_kmh" ? 80 : 0;
    histNext(`change ${r.id} · ${L[k] || { limit: "required value", id: "id", name: "name", type: "type" }[k] || k}`);
    markDirty("perf");
    if (k === "type" || k === "id" || k === "name" || k === "line_voltage_V") perfStaticTable();
    perfStaticEval();
  }));
  tbl.querySelectorAll("[data-pslv]").forEach((b) => b.addEventListener("click", () => {     // REQ-PERF-105
    const [i, u] = b.dataset.pslv.split("|");
    const r = reqs[Number(i)];
    histNext(`change ${r.id} · line voltage`);
    r.line_voltage_V = r.line_voltage_V !== "" && Number(r.line_voltage_V) === Number(u) ? "" : Number(u);
    markDirty("perf");
    perfStaticTable();
    perfStaticEval();
  }));
  tbl.querySelectorAll("[data-psdel]").forEach((b) => b.addEventListener("click", () => {
    const i = Number(b.dataset.psdel);
    histNext(`delete ${reqs[i].id}`);
    reqs.splice(i, 1);
    S.ui.psOpen = null;
    markDirty("perf");
    perfStaticTable();
    perfStaticEval();
  }));
  if (keep) { const f = tbl.querySelector(`[data-ps="${keep}"]`); if (f) f.focus(); }
}

/* Line voltages of the vehicle with their names (Umin1 = Umin2 when they are the same) and the tag of a requirement */
function lvNamedVoltages(th) {
  const by = {};
  for (const k of LV_TH) if (Number.isFinite(th[k])) (by[th[k]] = by[th[k]] || []).push(k);
  return Object.entries(by).map(([u, ks]) => [ks.join(" = "), Number(u)]).sort((a, b) => a[1] - b[1]);
}
function lvTag(U) {
  const th = lvThresholds();
  if (U === "" || U === undefined || U === null) return `<span class="tag" title="${esc(tr("Empty: no reduction by the line voltage"))}">${esc(tr("nominal"))}</span>`;
  const n = lvNamedVoltages(th).find(([, u]) => u === Number(U));
  return `<span class="tag info">${n ? esc(n[0]) + " " : ""}${fmt(Number(U), 0)} V</span>`;
}

/* At every voltage (REQ-PERF-105): every requirement evaluated at each voltage of the vehicle */
function perfStaticMatrix() {
  const T = S.lib.perf_requirement_types;
  const P = S.project.performance;
  const m = S.cache["perf.static.matrix"] && S.cache["perf.static.matrix"].data;
  const reqs = P.requirements || [];
  const th = lvThresholds();
  const names = Object.fromEntries(lvNamedVoltages(th).map(([n, u]) => [u, n]));
  const Us = (m && m.voltages) || [];
  const byId = Object.fromEntries(((m && m.matrix) || []).map((x) => [x.id, x]));
  const tbl = $("psTable");
  if (!tbl) return;
  tbl.classList.add("ps-matrix");
  tbl.innerHTML = `<thead><tr><th>Id</th><th>Requirement</th><th>Criterion</th>${Us.map((u) => `<th class="num">${names[u] ? esc(names[u]) + " " : ""}${fmt(u, 0)} V</th>`).join("")}</tr></thead><tbody>` +
    (reqs.length ? reqs.map((r) => {
      const t = T[r.type] || { unit: "", op: "", label: r.type };
      const row = byId[r.id];
      const nd = t.unit === "s" || t.unit === "m" ? 1 : 2;
      return `<tr><td class="mono nowrap">${esc(r.id)}</td><td class="ps-req"><b>${esc(r.name)}</b><span class="muted">${esc(psConditions(r, t))}</span></td>
        <td class="nowrap">${t.op === ">=" ? "≥" : "≤"} ${esc(r.limit)} ${esc(t.unit)}</td>
        ${Us.map((u, j) => { const c = row && row.cells[j]; return `<td class="num">${!c ? "—" : c.error ? `<span class="tag bad" title="${esc(c.error)}">Error</span>` : `<span class="tag ${c.pass ? "ok" : "bad"}" title="${c.margin_pct != null ? (c.margin_pct > 0 ? "+" : "") + fmt(c.margin_pct, 1) + " %" : ""}">${fmt(c.value, nd)}</span>`}</td>`; }).join("")}</tr>`;
    }).join("") : `<tr><td colspan="3"><p class="empty">No static requirements yet.</p></td></tr>`) + "</tbody>";
  let foot = $("psMatrixFoot");
  if (!foot) { tbl.closest(".card").insertAdjacentHTML("beforeend", '<div class="card-foot" id="psMatrixFoot"></div>'); foot = $("psMatrixFoot"); }
  foot.innerHTML = `<label class="field ps-lvextra"><span>Extra voltages (V) ${helpBtn("Voltages added to those of Vehicle → Line voltage, separated by commas, e.g. 600, 650.")}</span><input type="text" id="psExtraU" value="${esc(P.static_voltages || "")}" placeholder="600, 650"></label>
    <p class="hint">${esc(tr("Each requirement evaluated at every voltage of Vehicle → Line voltage and the extra ones. Traction and electric brake follow the diagram at each voltage; the voltage set in each requirement is not used here."))}${lvHasCurves() ? "" : ` <span class="tag warn">${esc(tr("The vehicle has no line voltage diagram: every voltage gives the same result."))}</span>`}</p>`;
  $("psExtraU").onchange = (ev) => { histNext("extra voltages of the static requirements"); P.static_voltages = ev.target.value.trim(); markDirty("perf"); perfStaticMatrixEval(); };
}

async function perfStaticMatrixEval(loud = false) {
  try {
    const rev = S.rev;
    const r = await job("Evaluating the static requirements at every voltage…", "/api/perf/static", { project: S.project, matrix: true }, { quiet: loud !== true });
    if (r) S.cache["perf.static.matrix"] = { data: r, stale: S.rev !== rev || !!r.cancelled };
  } catch (e) { toast(e.message, true); }
  if ($("psTable") && S.ui.psMatrix) perfStaticMatrix();
}

/* Where the braking energy went (REQ-PERF-104): line, chopper and friction brake, one bar */
function perfBrakeSplitHtml(c) {
  const parts = [["Line", c.E_regenerated_kWh, "brake"], ["Chopper", c.E_rheostatic_kWh, "chopper"], ["Friction", c.E_friction_kWh, null]];
  const tot = parts.reduce((a, [, x]) => a + (Number(x) || 0), 0);
  if (!(tot > 0.01)) return "";
  const col = lvColors();
  return `<div class="brake-split-box"><div class="muted">${esc(tr("Where the braking energy went"))}</div><div class="brake-split" role="img" aria-label="${esc(tr("Where the braking energy went"))}">${parts.filter(([, x]) => x > 0).map(([n, x, k]) => {
    const pc = 100 * x / tot;
    return `<div style="width:${pc}%;background:${k ? col[k] : "#8A94A6"}" title="${esc(tr(n))} ${fmt(x, 1)} kWh">${pc >= 6 ? `${esc(tr(n))} ${fmt(pc, 0)} %` : ""}</div>`; }).join("")}</div></div>`;
}

async function perfStaticEval(loud = false, silent = false) {
  try {
    const rev = S.rev;
    const r = await job("Evaluating the static requirements…", "/api/perf/static", { project: S.project }, { quiet: loud !== true });
    if (r) S.cache["perf.static"] = { data: r, stale: S.rev !== rev || !!r.cancelled };
  } catch (e) { if (!silent) toast(e.message, true); }
  if ($("psTable")) perfStaticTable();
}

/* ================================================================== routes */
/* Key figures of a route at a glance (REQ-PERF-023). */
function routeFacts(t) {
  const st = t.stops || [], len = st.length ? st[st.length - 1][0] - st[0][0] : 0;
  const nLight = st.filter((s) => s[2] === "traffic_light").length, nCross = st.filter((s) => s[2] === "crossing").length;
  const g = (t.gradients || []).map((x) => x[2]), vl = (t.speed_limits || []).map((x) => x[2]);
  const sched = st.reduce((a, s) => (s[4] != null ? Math.max(a, s[4]) : a), 0);
  const fact = (k, v) => `<div><span class="k">${esc(k)}</span><span class="v">${v}</span></div>`;
  return `<div class="card"><div class="card-head primary"><span class="card-title">${esc(t.name)}</span><span class="muted">${esc(t.id)}</span></div><div class="facts">
    ${fact("Length", fmt(len / 1000, 2) + "\u00a0km")}${fact("Stations", String(st.length - nLight - nCross))}${fact("Traffic lights", String(nLight))}${fact("Crossings", String(nCross))}
    ${fact("Steepest up / down", g.length ? `${fmt(Math.max(0, ...g), 1)}\u00a0/\u00a0${fmt(Math.min(0, ...g), 1).replace("-", "−")}\u00a0‰` : "—")}
    ${fact("Speed limits", vl.length ? `${fmt(Math.min(...vl), 0)}–${fmt(Math.max(...vl), 0)}\u00a0km/h` : "—")}${fact("Curves", String((t.curves || []).length))}
    ${fact("Timetable (from start)", sched ? mmss(sched) : "—")}
    ${fact("Without catenary", (t.no_catenary || []).length ? t.no_catenary.map(([a, b]) => `${fmt(a / 1000, 2)}–${fmt(b / 1000, 2)}\u00a0km`).join(", ") : "none")}</div></div>`;
}

page("perf.lines", {
  render(el) {
    const ts = perfTracks();
    if (!ts.some((t) => t.id === S.ui.trSel)) S.ui.trSel = ts.length ? ts[0].id : null;
    const t = ts.find((x) => x.id === S.ui.trSel);
    el.innerHTML = pageHead("Routes (track data)", "One sheet per route in the Excel workbook: profile, curves, speed limits, stations, traffic lights and customer times",
      `<a class="btn" href="/api/perf/track_template" download="track_data_template.xlsx">Download Excel template</a>
       <button type="button" class="btn primary" id="trUpload">Upload track data (.xlsx)</button>`) + `
      <div class="grid-side">
        <div class="stack"><div class="card"><div class="card-head"><span class="card-title">Routes (${ts.length})</span></div>
          <div class="element-list pad">${ts.map((x) => `<button type="button" data-tr="${esc(x.id)}" class="${x.id === S.ui.trSel ? "sel" : ""}"><span class="dot" style="background:var(--primary)"></span>
            <span><b>${esc(x.name)}</b><br><span class="muted">${fmt((x.stops[x.stops.length - 1][0] - x.stops[0][0]) / 1000, 2)} km · ${x.stops.length} stops</span></span></button>`).join("") || '<p class="hint">Download the template, fill it with the data of the line and upload it.</p>'}</div></div>
          ${t ? `<div class="card"><div class="card-head"><span class="card-title">Dwell times</span></div><div class="form">
            ${["station_dwell_s", "traffic_light_dwell_s", "crossing_dwell_s", "terminal_dwell_s"].map((k) => `<label class="field"><span>${{ station_dwell_s: "Stations", traffic_light_dwell_s: "Traffic lights", crossing_dwell_s: "Crossings", terminal_dwell_s: "End of the route" }[k]} <em>s</em></span>
              <input type="text" data-trs="${k}" value="${esc(k === "crossing_dwell_s" ? (t.settings[k] ?? t.settings.traffic_light_dwell_s) : t.settings[k])}"></label>`).join("")}
            <button type="button" class="btn danger block" id="trDel">Remove this route</button></div></div>` : ""}</div>
        <div class="stack" id="trOut">${t ? `${routeFacts(t)}<div class="card"><div class="card-head"><span class="card-title">Stops of ${esc(t.name)}</span></div><div class="table-wrap"><table class="table">
          <thead><tr><th class="num">Distance (m)</th><th>Stop</th><th>Type</th><th class="num">Dwell (s)</th><th class="num">Scheduled arrival from start (s)</th></tr></thead><tbody>
          ${t.stops.map((s, i) => `<tr><td class="num mono">${fmt(s[0], 0)}</td><td><b>${esc(s[1])}</b></td><td>${stopBadge(String(s[2] || "station").replace("_", " "))}</td>
            <td class="num">${i === 0 ? "—" : i === t.stops.length - 1 ? `${fmt(t.settings.terminal_dwell_s, 0)} (end)` : s[3] != null ? fmt(s[3], 0) : `${fmt(s[2] === "traffic_light" ? t.settings.traffic_light_dwell_s : s[2] === "crossing" ? (t.settings.crossing_dwell_s ?? t.settings.traffic_light_dwell_s) : t.settings.station_dwell_s, 0)} (default)`}</td>
            <td class="num">${s[4] != null ? `${fmt(s[4], 0)} <span class="muted">(${mmss(s[4])})</span>` : "—"}</td></tr>`).join("")}</tbody></table></div></div><div id="trFig"><p class="empty">Drawing…</p></div>` : ""}</div>
      </div>`;
    el.querySelectorAll("[data-tr]").forEach((b) => b.onclick = () => { S.ui.trSel = b.dataset.tr; refresh(); });
    $("trUpload").onclick = async () => {
      const f = await pickFile(".xlsx", true);
      if (!f) return;
      const r = await busy("Reading track data…", () => api("/api/perf/track", { data: f.data }));
      if (!r) return;
      let added = 0, replaced = 0;
      for (const nt of r.tracks) {
        const i = ts.findIndex((x) => x.id === nt.id);
        if (i >= 0) { ts[i] = nt; replaced++; } else { ts.push(nt); added++; }
      }
      for (const c of perfCases()) if (!c.track) c.track = ts[0].id;
      S.ui.trSel = r.tracks[0].id;
      markDirty("perf");
      toast(`${added} routes added, ${replaced} replaced` + ((r.notes || []).length ? ` · ${r.notes.join(" ")}` : ""));
      refresh();
    };
    if (t) {
      el.querySelectorAll("[data-trs]").forEach((inp) => inp.addEventListener("change", () => { t.settings[inp.dataset.trs] = scalar(inp.value, 0) ?? 0; markDirty("perf"); refresh(); }));
      $("trDel").onclick = () => {
        const used = perfCases().filter((c) => c.track === t.id).map((c) => c.id);
        if (used.length && !confirm(`Cases ${used.join(", ")} use this route. Remove it anyway?`)) return;
        ts.splice(ts.indexOf(t), 1);
        markDirty("perf");
        refresh();
      };
      api("/api/perf/track_figure", { project: S.project, track: t.id }).then((r) => { if ($("trFig")) $("trFig").innerHTML = figuresHtml([r.figure], false); })
        .catch((e) => { if ($("trFig")) $("trFig").innerHTML = `<div class="banner error">${esc(e.message)}</div>`; });
    }
  },
});

/* ================================================================== simulation cases */
const CASE_MAIN = ["track", "from_station", "to_station", "load", "mode", "power_source", "driving", "braking", "stop_traffic_lights", "stop_crossings"];
const CASE_BOOL = ["stop_traffic_lights", "stop_crossings"];
const CASE_SHORT = { stop_traffic_lights: "Stops at lights", stop_crossings: "Stops at crossings", from_station: "From", to_station: "To", power_source: "Source" };
const CASE_GROUPS = [
  ["Operation", ["track", "from_station", "to_station", "load", "mode", "power_source", "wheels", "vehicles", "towed_static_t", "towed_dynamic_t", "adhesion_traction", "adhesion_brake", "stop_traffic_lights", "stop_crossings"]],
  ["Driving", ["driving", "scheduled_strategy", "time_supplement_pct", "coast_to_kmh", "a_max_mps2", "decel_mps2", "jerk_mps3"]],
  ["Braking", ["braking", "regen_fraction", "blending"]],
  ["Line", ["U_traction_V", "U_regen_V", "U_rheostatic_V", "I_catenary_max_A", "I_pantograph_max_A"]],
  ["Auxiliaries and calculation", ["aux_mode", "aux_P_kW", "aux_k", "dx_m"]],
  ["Thermal", ["thermal_repeat", "thermal_cycles", "thermal_duration_h"]],
  ["Energy management (Hybrid)", ["energy_strategy", "no_catenary_km", "line_voltage_km"]],      // REQ-VEH-053, REQ-PERF-065
];

/* Fields that only mean something with one driving choice: the case form shows them only with it (REQ-PERF-091). */
const DRIVING_ONLY = { scheduled_strategy: "scheduled", time_supplement_pct: "supplement", coast_to_kmh: "all_out_coast" };

/* A setting that means nothing with the other choices of the case (shown greyed out, or hidden for DRIVING_ONLY). */
function caseFieldOff(c, k) {
  const D = S.lib.case_default;
  return (k === "scheduled_strategy" && (c.driving ?? D.driving) !== "scheduled") || (k === "time_supplement_pct" && (c.driving ?? D.driving) !== "supplement")
    || (k === "coast_to_kmh" && (c.driving ?? D.driving) !== "all_out_coast") || (k === "regen_fraction" && (c.braking ?? D.braking) !== "regenerative")
    || (k === "aux_k" && (c.aux_mode ?? D.aux_mode) !== "variable")
    || (k === "thermal_cycles" && c.thermal_repeat !== "cycles") || (k === "thermal_duration_h" && c.thermal_repeat !== "duration")
    || (k === "energy_strategy" && (c.power_source ?? D.power_source) !== "hybrid");
}

function caseInput(c, i, k, compact = false) {
  const D = S.lib.case_default, Ch = S.lib.case_choices;
  const v = c[k] ?? D[k];
  if (CASE_BOOL.includes(k)) return `<input type="checkbox" data-cs="${i}|${k}" ${v === false || v === "false" ? "" : "checked"} aria-label="${esc(S.lib.case_fields[k])}">`;
  const dis = caseFieldOff(c, k) ? "disabled" : "";
  const stationsOf = () => {                  // stations of the case's route, in order (REQ-PERF-044)
    const t = perfTracks().find((x) => x.id === (c.track || "")) || perfTracks()[0];
    const names = t ? (t.stops || []).filter((x) => x[2] === "station").map((x) => String(x[1])) : [];
    const ends = compact ? ["First", "Last"] : [`First${names.length ? " (" + names[0] + ")" : ""}`, `Last${names.length ? " (" + names[names.length - 1] + ")" : ""}`];
    return [["", k === "from_station" ? ends[0] : ends[1]], ...names.map((n) => [n, n])];
  };
  const list = k === "from_station" || k === "to_station" ? stationsOf() : k === "track" ? perfTracks().map((t) => [t.id, t.name]) : k === "load" ? vehLoads() : k === "mode" ? modeOpts()
    : k === "energy_strategy" ? [["", "None (battery follows its share)"], ...vehStrategies().map((x) => [x.name, x.name]),
      ...(v && !vehStrategies().some((x) => x.name === v) ? [[v, `${v} (not in the project)`]] : [])]
    : k === "power_source" && compact ? Ch[k].map(([a, l]) => [a, l.replace(/ \(.*\)$/, "")]) : Ch[k];
  const st = compact ? (list ? "max-width:190px" : "width:56px") : "";
  if (list) return `<select data-cs="${i}|${k}" style="${st}" ${dis}>${opt(list, v)}</select>`;
  return `<input type="text" data-cs="${i}|${k}" value="${esc(v ?? "")}" style="${st}" ${dis}>`;
}

/* Text of a case setting for the read-only table (REQ-PERF-068): the label of the chosen option, ✓ / — for check boxes. */
function caseText(c, i, k) {
  const d = document.createElement("div");
  d.innerHTML = caseInput(c, i, k, true);
  const sel = d.querySelector("select");
  if (sel) return sel.selectedIndex >= 0 ? sel.options[sel.selectedIndex].text : "";
  const x = d.querySelector("input");
  if (!x) return d.textContent.trim();
  if (x.type === "checkbox") return x.checked ? "✓" : "—";
  return x.value === "" ? "—" : x.value;
}

page("perf.cases", {
  render(el) {
    const cs = perfCases();
    if (S.ui.csSel === undefined || S.ui.csSel >= cs.length) S.ui.csSel = cs.length ? 0 : -1;
    const F = S.lib.case_fields;
    const multi = csMulti();                                   // REQ-PERF-097: two or more selected cases
    el.innerHTML = pageHead("Simulation cases", "Each row is one simulation: route, load, mode, adhesion and driving and braking strategies. They all run in one batch.",
      `<button type="button" class="btn" id="csAdd">Add case</button><button type="button" class="btn primary" id="csRun" title="Shortcut: Ctrl+Enter" ${perfActive().length ? "" : "disabled"}>Run all cases</button>`) +
      (perfTracks().length ? "" : '<div class="banner">Upload the track data first (Performance → Routes).</div>') + `
      <div class="card"><div class="table-wrap"><table class="table edit cases-table"><thead><tr><th class="ctr" title="Simulate this case (REQ-PERF-082)">Simulate</th><th>Id</th><th>Name</th>${CASE_MAIN.map((k) => `<th${CASE_BOOL.includes(k) ? ' class="ctr"' : ""}>${esc(CASE_SHORT[k] || F[k].replace(/ \(.*\)$/, ""))}</th>`).join("")}<th></th></tr></thead><tbody>
        ${cs.length ? "" : `<tr><td colspan="${CASE_MAIN.length + 4}"><p class="empty">No simulation cases yet. <button type="button" class="btn small primary" data-csadd>Add case</button></p></td></tr>`}
        ${cs.map((c, i) => `<tr class="cs-row${i === S.ui.csSel || (multi.length && multi.includes(c.id)) ? " sel" : ""}${c.enabled === false ? " cs-off" : ""}" data-csrow="${i}" tabindex="0" title="Click to edit it below"><td class="ctr"><input type="checkbox" data-csen="${i}" ${c.enabled === false ? "" : "checked"} aria-label="Simulate ${esc(c.id)}" title="Simulate this case: switched off, it is kept but left out of every run, report, sweep and thermal validation"></td><td class="mono nowrap">${esc(c.id)}</td>
          <td class="cs-name">${esc(c.name || "")}${c.enabled === false ? ' <span class="tag">not simulated</span>' : ""}${noteMark(c.notes)}</td>
          ${CASE_MAIN.map((k) => `<td class="${CASE_BOOL.includes(k) ? "ctr" : k === "mode" ? "" : "nowrap"}">${esc(caseText(c, i, k))}</td>`).join("")}
          <td class="nowrap"><button type="button" class="btn small ghost icon" data-csmove="${i}:-1" title="Move up" aria-label="Move ${esc(c.id)} up" ${i === 0 ? "disabled" : ""}>▲</button><button type="button" class="btn small ghost icon" data-csmove="${i}:1" title="Move down" aria-label="Move ${esc(c.id)} down" ${i === cs.length - 1 ? "disabled" : ""}>▼</button><button type="button" class="btn small" data-csdup="${i}">Duplicate</button><button type="button" class="btn small danger" data-csdel="${i}" aria-label="Delete ${esc(c.id)}">×</button></td></tr>`).join("")}
      </tbody></table></div><div class="card-foot muted"><span>${cs.length ? `<b>${perfActive().length} of ${cs.length} simulated.</b> ` : ""}Untick «Simulate» to keep a case without running it. Click a case to edit all its settings below; <b>Ctrl+click</b>, <b>Shift+click</b> or <b>Ctrl+A</b> select several cases to change them at once. «Duplicate» copies a case so that only one parameter needs changing; ▲ ▼ change the order of the cases everywhere (runs, results and report).</span></div></div>
      <div id="csDetail"></div>`;
    const sel = cs[S.ui.csSel];
    if (multi.length) csBulkRender($("csDetail"), cs.filter((c) => multi.includes(c.id)));
    else if (sel) {
      $("csDetail").innerHTML = `<div class="card"><div class="card-head"><span class="card-title">${esc(sel.id)} · ${esc(sel.name || "")}</span><span class="muted">All settings of the case</span></div>
        <div class="cs-ident"><label class="field"><span>Id</span><input type="text" data-cs="${S.ui.csSel}|id" value="${esc(sel.id)}"></label><label class="field cs-ident-name"><span>Name</span><input type="text" data-cs="${S.ui.csSel}|name" value="${esc(sel.name || "")}"></label>
          <label class="field cs-ident-notes"><span>Notes ${helpBtn("Why this case exists, where its data come from (document, customer, date…). Shown on hover in the table and listed in the PDF report and the Excel export.")}</span><textarea data-cs="${S.ui.csSel}|notes" rows="2" class="ui" placeholder="e.g. Worst case asked by the customer, meeting of 3 Dec">${esc(sel.notes || "")}</textarea></label></div>
        <div class="case-groups">${CASE_GROUPS.map(([g, ks]) => `<fieldset${g === "Thermal" ? ' id="csThermal"' : ""}><legend>${esc(g)}</legend>${ks.filter((k) => !DRIVING_ONLY[k] || DRIVING_ONLY[k] === (sel.driving ?? S.lib.case_default.driving)).map((k) => `<label class="field"><span>${esc(F[k])}</span>${caseInput(sel, S.ui.csSel, k)}${LV_CASE_KINDS[k] ? lvBadges(sel[k] ?? S.lib.case_default[k], LV_CASE_KINDS[k]) : ""}</label>`).join("")}${g === "Thermal" ? thCaseFields(sel.id) : ""}${g === "Driving" ? coastBandSketch(sel) : ""}</fieldset>`).join("")}</div>
        <div class="card-foot muted">Scheduled: the vehicle follows the timetable (Excel column scheduled_time_from_start_s: arrival at each stop from the start of the route, dwells included); a delay is recovered by the next sections, by coasting or with reduced effort to use any margin. Current limit = min(catenary limit, pantographs × pantograph limit). Power source: Hybrid combines the line, the diesel and the batteries with the energy strategy; Electric, ESS and Diesel use only that source, which also limits the tractive effort.</div></div>`;
    }
    if (sel && !multi.length && $("csThermal")) thCaseBind($("csThermal"), sel.id);      // REQ-PERF-089
    el.querySelectorAll("[data-csrow]").forEach((r) => {
      const pick = (ev) => {
        const i = Number(r.dataset.csrow);
        if (ev && (ev.ctrlKey || ev.metaKey)) {                // REQ-PERF-097: add or remove one case
          const ids = new Set(multi.length ? multi : cs[S.ui.csSel] ? [cs[S.ui.csSel].id] : []);
          if (ids.has(cs[i].id)) ids.delete(cs[i].id); else ids.add(cs[i].id);
          S.ui.csMulti = [...ids];
          if (ids.has(cs[i].id)) S.ui.csSel = i;
          else if (ids.size) S.ui.csSel = cs.findIndex((x) => ids.has(x.id));
        } else if (ev && ev.shiftKey && S.ui.csSel >= 0) {      // the range from the last clicked case
          const a = Math.min(S.ui.csSel, i), b = Math.max(S.ui.csSel, i);
          S.ui.csMulti = cs.slice(a, b + 1).map((x) => x.id);
          if (ev.shiftKey) window.getSelection().removeAllRanges();
        } else { S.ui.csMulti = []; S.ui.csSel = i; }
        refresh();
        const d = $("csDetail"); if (d && !(ev && (ev.ctrlKey || ev.metaKey || ev.shiftKey))) d.scrollIntoView({ block: "nearest", behavior: "smooth" });
      };
      r.addEventListener("mousedown", (ev) => { if (ev.shiftKey) ev.preventDefault(); });      // no text selection
      r.addEventListener("click", (ev) => { if (!ev.target.closest("input,select,button")) pick(ev); });
      r.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(ev); } });
    });
    el.querySelectorAll("[data-csadd]").forEach((b) => b.onclick = () => $("csAdd").click());
    el.querySelectorAll("[data-csen]").forEach((b) => b.onchange = () => {   // REQ-PERF-082
      const c = cs[Number(b.dataset.csen)];
      histNext(`${b.checked ? "simulate" : "do not simulate"} ${c.id}`);
      if (b.checked) delete c.enabled; else c.enabled = false;
      markDirty("perf");
      refresh();
    });
    el.querySelectorAll("[data-cs]").forEach((inp) => inp.addEventListener("change", () => {
      const [i, k] = inp.dataset.cs.split("|");
      const c = cs[Number(i)];
      if (k === "id") {
        const v = inp.value.trim();
        if (!v || cs.some((x) => x !== c && x.id === v)) { toast("Empty or repeated id", true); inp.value = c.id; return; }
        thCaseRename(c.id, v);
        c.id = v;
      } else if (k === "notes") {                                    // REQ-PERF-070: a note does not change the results
        if (inp.value.trim()) c.notes = inp.value; else delete c.notes;
        histNext(`change ${c.id} · notes`); markDirty("notes"); refresh(); return;
      } else c[k] = inp.type === "checkbox" ? inp.checked : inp.tagName === "SELECT" || k === "name" ? inp.value : scalar(inp.value, c[k]);
      if (k === "track") { delete c.from_station; delete c.to_station; }      // stations of another route
      if (k === "from_station" || k === "to_station") {                      // «From» before «To» (REQ-PERF-044)
        const t = perfTracks().find((x) => x.id === (c.track || "")) || perfTracks()[0];
        const names = t ? (t.stops || []).filter((x) => x[2] === "station").map((x) => String(x[1])) : [];
        const a = c.from_station ? names.indexOf(c.from_station) : 0, b = c.to_station ? names.indexOf(c.to_station) : names.length - 1;
        if (a >= b) toast("«From» must come before «To»: this case is not valid and will not run", true);
      }
      markDirty("perf");
      if (k === "coast_to_kmh" && Number(i) === S.ui.csSel) {       // REQ-PERF-091: redraw the band only
        const old = el.querySelector(".coast-sketch, .coast-note"), tmp = document.createElement("div");
        tmp.innerHTML = coastBandSketch(c);
        if (old && tmp.firstElementChild) old.replaceWith(tmp.firstElementChild);
        return;
      }
      if (["driving", "braking", "aux_mode", "id", "name", "track", "thermal_repeat", "power_source", "wheels"].includes(k) || Number(i) !== S.ui.csSel) { S.ui.csSel = Number(i); refresh(); }
    }));
    el.querySelectorAll("[data-csmove]").forEach((b) => b.onclick = (ev) => {   // REQ-PERF-043
      ev.stopPropagation();
      const [i, d] = b.dataset.csmove.split(":").map(Number), j = i + d;
      if (j < 0 || j >= cs.length) return;
      [cs[i], cs[j]] = [cs[j], cs[i]];
      S.ui.csSel = j;
      markDirty("perf");
      refresh();
    });
    el.querySelectorAll("[data-csdup]").forEach((b) => b.onclick = () => {
      const i = Number(b.dataset.csdup), c = clone(cs[i]);
      let n = cs.length + 1;
      while (cs.some((x) => x.id === `C-${String(n).padStart(2, "0")}`)) n++;
      c.id = `C-${String(n).padStart(2, "0")}`;
      c.name = (c.name || "") + " (copy)";
      thCaseCopy(cs[i].id, c.id);
      cs.splice(i + 1, 0, c);
      S.ui.csSel = i + 1;
      markDirty("perf");
      refresh();
    });
    el.querySelectorAll("[data-csdel]").forEach((b) => b.onclick = () => { S.ui.csMulti = (S.ui.csMulti || []).filter((x) => x !== cs[Number(b.dataset.csdel)].id); cs.splice(Number(b.dataset.csdel), 1); markDirty("perf"); refresh(); });
    $("csAdd").onclick = () => {
      let n = cs.length + 1;
      while (cs.some((x) => x.id === `C-${String(n).padStart(2, "0")}`)) n++;
      cs.push({ id: `C-${String(n).padStart(2, "0")}`, name: "New case", track: (perfTracks()[0] || {}).id, load: vehLoads()[vehLoads().length - 1],
        mode: (vehModes()[0] || {}).id });
      S.ui.csSel = cs.length - 1;
      markDirty("perf");
      refresh();
    };
    $("csRun").onclick = async () => { if (await perfRun() && S.route === "perf.cases") go("perf.results"); };
  },
});

/* ================================================================== several cases at once (REQ-PERF-097) */
/* The ids of the selected cases when two or more are selected, else []. */
function csMulti() {
  const ids = new Set(perfCases().map((c) => c.id));
  const m = (S.ui.csMulti || []).filter((x) => ids.has(x));
  S.ui.csMulti = m;
  return m.length >= 2 ? m : [];
}
function csSelectAll() {
  const cs = perfCases();
  if (cs.length < 2) return;
  S.ui.csMulti = cs.map((c) => c.id);
  refresh();
}
function csMultiClear() {
  if (!csMulti().length) return;
  const cs = perfCases(), keep = cs[S.ui.csSel] ? S.ui.csSel : cs.findIndex((c) => c.id === S.ui.csMulti[0]);
  S.ui.csMulti = []; S.ui.csSel = keep;
  refresh();
}
const CS_SAME = (vs) => vs.every((v) => String(v ?? "") === String(vs[0] ?? ""));
/* the thermal settings of a case that can be set for many at once (REQ-PERF-089) */
const CS_BULK_TH = [["ambient_C", "Ambient temperature (°C)"], ["bat_T0_C", "Initial cell temperature (°C)"]];

function csBulkField(sel, k) {
  const D = S.lib.case_default, F = S.lib.case_fields;
  const rel = sel.filter((c) => !caseFieldOff(c, k));
  if (!rel.length) return "";
  const part = rel.length < sel.length ? ` <span class="tag" title="Written only into the cases where this setting applies">${rel.length} of ${sel.length}</span>` : "";
  if ((k === "from_station" || k === "to_station") && !CS_SAME(sel.map((c) => c.track || ""))) {
    return `<label class="field"><span>${esc(F[k])}</span><select disabled title="Only when every selected case has the same route"><option>(different routes)</option></select></label>`;
  }
  const vals = rel.map((c) => c[k] ?? D[k]), same = CS_SAME(vals);
  let h = caseInput(rel[0], "B", k).replace(/data-cs="B\|/g, 'data-csb="').replace(/ disabled(?=[ >])/, "");
  if (!same) {
    if (h.startsWith("<select")) h = h.replace(/ selected(?=[ >])/g, "").replace(/>(<option)/, '><option value="__multi__" selected>(multiple)</option>$1');
    else if (CASE_BOOL.includes(k)) h = h.replace("<input", '<input data-mixed="1"');
    else h = h.replace(/value="[^"]*"/, 'value="" placeholder="(multiple)"');
  }
  return `<label class="field${same ? "" : " cs-mixed"}"><span>${esc(F[k])}${part}</span>${h}</label>`;
}

function csBulkRender(box, sel) {
  const F = S.lib.case_fields, th = TH().cases || {};
  const thField = ([k, lab]) => {
    if (k === "bat_T0_C" && !thHasBattery()) return "";
    const vs = sel.map((c) => (th[c.id] || {})[k]), same = CS_SAME(vs);
    return `<label class="field${same ? "" : " cs-mixed"}"><span>${esc(lab)}</span><input type="text" class="num" data-csbth="${k}" name="${k}" value="${same ? esc(vs[0] ?? "") : ""}" placeholder="${same ? "default" : "(multiple)"}"></label>`;
  };
  const on = sel.filter((c) => c.enabled !== false).length;
  box.innerHTML = `<div class="card cs-bulk"><div class="card-head primary"><span class="card-title">${sel.length} cases selected</span><span class="muted">A change here is written into every selected case · Esc: back to one case</span></div>
    <div class="cs-bulk-bar"><div class="cs-bulk-ids">${sel.map((c) => `<span class="tag" title="${esc(c.name || "")}">${esc(c.id)}</span>`).join("")}</div>
      <div class="cs-bulk-acts"><button type="button" class="btn small" data-csbact="on" ${on === sel.length ? "disabled" : ""}>Simulate all</button><button type="button" class="btn small" data-csbact="off" ${on ? "" : "disabled"}>Do not simulate</button><button type="button" class="btn small danger" data-csbact="del">Delete ${sel.length} cases</button></div></div>
    <div class="case-groups">${CASE_GROUPS.map(([g, ks]) => {
      const inner = ks.map((k) => csBulkField(sel, k)).join("") + (g === "Thermal" ? CS_BULK_TH.map(thField).join("") : "");
      return inner ? `<fieldset><legend>${esc(g)}</legend>${inner}</fieldset>` : "";
    }).join("")}</div>
    <div class="card-foot muted">«(multiple)»: the selected cases have different values; it stays so until you choose one. A tag «n of m» marks a setting that only some of the selected cases use (e.g. the running-time supplement only with that driving): it is written only into those. One change is one step of Undo (Ctrl+Z).</div></div>`;
  box.querySelectorAll("[data-mixed]").forEach((x) => { x.indeterminate = true; });
  const done = (lab, what = "perf") => { histNext(`change ${sel.length} cases · ${lab}`); markDirty(what); refresh(); };
  box.querySelectorAll("[data-csb]").forEach((inp) => inp.addEventListener("change", () => {
    const k = inp.dataset.csb;
    if (inp.value === "__multi__") return;
    const rel = sel.filter((c) => !caseFieldOff(c, k));
    if (inp.type !== "checkbox" && inp.tagName !== "SELECT" && inp.value.trim() === "" && inp.placeholder === "(multiple)") return;
    for (const c of rel) {
      c[k] = inp.type === "checkbox" ? inp.checked : inp.tagName === "SELECT" ? inp.value : scalar(inp.value.trim(), c[k]);
      if (k === "track") { delete c.from_station; delete c.to_station; }
    }
    done(F[k].replace(/ \(.*\)$/, ""));
  }));
  box.querySelectorAll("[data-csbth]").forEach((inp) => inp.addEventListener("change", () => {
    const k = inp.dataset.csbth, v = inp.value.trim().replace(",", ".");
    if (v === "" && inp.placeholder === "(multiple)") return;
    if (v !== "" && !Number.isFinite(Number(v))) { toast("Enter a number", "warn"); return; }
    const t = TH(); t.cases = t.cases || {};
    for (const c of sel) {
      const o = { ...(t.cases[c.id] || {}) };
      if (v === "") delete o[k]; else o[k] = Number(v);
      if (Object.keys(o).length) t.cases[c.id] = o; else delete t.cases[c.id];
    }
    done(CS_BULK_TH.find((x) => x[0] === k)[1].replace(/ \(.*\)$/, ""), "thermal");
  }));
  box.querySelectorAll("[data-csbact]").forEach((b) => b.onclick = () => {
    const a = b.dataset.csbact, cs = perfCases();
    if (a === "del") {
      if (!confirm(`Delete the ${sel.length} selected cases (${sel.map((c) => c.id).join(", ")})?`)) return;
      histNext(`delete ${sel.length} cases`);
      for (const c of sel) cs.splice(cs.indexOf(c), 1);
      S.ui.csMulti = []; S.ui.csSel = cs.length ? 0 : -1;
      markDirty("perf"); refresh(); return;
    }
    histNext(`${a === "on" ? "simulate" : "do not simulate"} ${sel.length} cases`);
    for (const c of sel) { if (a === "on") delete c.enabled; else c.enabled = false; }
    markDirty("perf"); refresh();
  });
}

async function perfRun(focus, fresh = false) {
  const rev = S.rev;
  const r = await job(`Running ${perfActive().length} cases${fresh ? " again" : ""}…`, "/api/perf/run", { project: S.project, focus, fresh }, { route: "perf.results" });
  if (!r) return null;
  S.cache["perf.results"] = { data: r, stale: S.rev !== rev || !!r.cancelled };   // changed meanwhile: out of date
  if (S.ui.cmp) S.ui.cmp.det = {};                                              // the runs of the comparison are new
  const bad = r.cases.filter((c) => c.error);
  if (bad.length) toast(`${bad.length} cases with errors: ${bad.map((c) => c.id).join(", ")}`, true);
  return r;
}

/* Selecting a case only shows its plot and data (REQ-PERF-025): nothing is run or announced. The data come from the
   last run kept by the server; only if the data changed is that single case simulated again. */
async function perfSelect(id) {
  const c = S.cache["perf.results"];
  if (!c) return;
  S.ui.prFocus = id;
  try {
    const r = await api("/api/perf/case", { project: S.project, id });
    c.data = { ...c.data, focus: id, detail: r.detail };
    if ($("prCase")) { $("prCase").innerHTML = perfCaseHtml(c.data); perfCaseBind(); }
    document.querySelectorAll("[data-prfocus]").forEach((tr) => tr.classList.toggle("sel", tr.dataset.prfocus === id));
  } catch (e) { toast(e.message, true); }
}

/* ================================================================== results (REQ-PERF-022) */
/* ================================================================== results, inside Simulations (REQ-PERF-087)
   Summary · Case analysis · Compare · Report: one page each, the same results of the last run. */
const PR_RUN_BTN = '<button type="button" class="btn primary" id="prRun" title="Shortcut: Ctrl+Enter">Run all cases</button>';
function perfResultsBind(el) {
  $("prRun").onclick = async () => { if (await perfRun(S.ui.prFocus)) refresh(); };
  el.addEventListener("click", async (ev) => {
    if (ev.target.dataset.recalc === "perf.results") { if (await perfRun(S.ui.prFocus)) refresh(); }
  });
}

page("perf.results", {
  render(el) {
    const c = S.cache["perf.results"];
    el.innerHTML = pageHead("Summary", "All the simulation cases at a glance; click a case to analyse it",
      `<button type="button" class="btn" id="prXlsx">Export summary (Excel)</button><button type="button" class="btn" id="prAll" title="Every numerical result of every case versus time, one sheet per case (REQ-PERF-049)">Export results (Excel)</button>
       <button type="button" class="btn" id="prCyc" title="Time, speed and torque of one motor for every case (REQ-PERF-047)">Export motor cycles</button>
       <button type="button" class="btn" id="prTemp" title="Maximum motor and battery temperatures of every case (REQ-PERF-090)">Temperatures of all cases</button>${PR_RUN_BTN}`)
      + staleBanner("perf.results", "Run again") + `<div id="prOut">${c ? perfSummaryHtml(c.data) + perfProfileHtml(c.data) : '<p class="empty">Run the cases to see the results.</p>'}</div>`;
    perfResultsBind(el);
    el.addEventListener("click", (ev) => {
      const row = ev.target.closest("[data-prfocus]");
      if (row) { S.ui.prFocus = row.dataset.prfocus; go("perf.case"); }
    });
    $("prXlsx").onclick = perfExcel;
    $("prCyc").onclick = () => perfExportTraced("cycles");
    $("prAll").onclick = () => perfExportTraced("results");
    $("prTemp").onclick = () => perfTempAll();
    el.querySelectorAll("[data-tempxlsx]").forEach((b) => b.onclick = perfTempExcel);
    if (c) perfProfileBind();
  },
});

function perfSummaryHtml(r) {
  const ok = r.cases.filter((c) => !c.error);
  const f = ok.find((c) => c.id === (S.ui.prFocus || r.focus)) || ok[0];
  const th = perfTempRows();
  let h = `<div class="card"><div class="card-head primary"><span class="card-title">Summary of all cases</span><span class="muted">${ok.length} of ${r.cases.length} run without errors · click a row to analyse it</span>${th.check ? `<span class="muted">· ${esc(th.check)}</span>` : ""}</div><div class="table-wrap"><table class="table">
    <thead><tr><th>Case</th><th>Route</th><th>Load</th><th>Mode</th><th>Source</th><th class="num">Running time</th><th class="num">Total time</th><th class="num">Commercial speed</th>
      <th class="num">Timetable</th><th class="num">Net energy (kWh)</th><th class="num">kWh/km</th><th class="num">Regenerated</th><th class="num">Friction</th><th class="num">I max (A)</th><th class="num">RMS effort (kN)</th>${perfTempHeads(th)}</tr></thead><tbody>
    ${r.cases.map((c) => c.error ? `<tr><td><b>${esc(c.id)}</b> ${esc(c.name || "")}</td><td colspan="${14 + (th.motor ? 2 : 0) + (th.battery ? 1 : 0)}" class="bad-text">${esc(c.error)}</td></tr>`
      : `<tr class="click ${f && c.id === f.id ? "sel" : ""}" data-prfocus="${esc(c.id)}"><td class="nowrap"><b>${esc(c.id)}</b> <span class="ell muted" title="${esc(c.name || "")}">${esc(c.name || "")}</span></td><td class="nowrap">${esc(c.track_name)}</td><td>${esc(c.load)}</td><td><span class="ell" style="max-width:150px" title="${esc(c.mode)}">${esc(c.mode)}</span></td>
        <td class="nowrap" title="${esc(c.power_source_label || "")}">${esc((c.power_source_label || "Hybrid").replace(/ \(.*\)$/, ""))}</td>
        <td class="num">${mmss(c.time_running_s)}</td><td class="num">${mmss(c.time_total_s)}</td><td class="num">${fmt(c.v_commercial_kmh, 1)} km/h</td>
        <td class="num">${c.scheduled_sections ? (c.late_sections ? `<span class="tag bad">${c.late_sections} late · +${fmt(c.max_delay_s, 0)} s</span>` : '<span class="tag ok">on time</span>') : "—"}</td>
        <td class="num">${fmt(c.E_line_net_kWh, 1)}</td><td class="num">${fmt(c.kWh_per_km, 2)}</td><td class="num">${fmt(c.E_regenerated_kWh, 1)}</td><td class="num">${fmt(c.E_friction_kWh, 1)}</td>
        <td class="num">${fmt(c.I_line_max_A, 0)}</td><td class="num">${fmt(c.F_rms_kN, 1)}</td>${perfTempCells(th, c.id)}</tr>`).join("")}</tbody></table></div>
    ${th.motor ? '<div class="card-foot"><button type="button" class="btn small" data-tempxlsx>Export the temperatures (Excel)</button></div>' : ""}</div>`;
  return h;
}

page("perf.case", {
  render(el) {
    const c = S.cache["perf.results"];
    el.innerHTML = pageHead("Case analysis", "One case in detail: figures, 3D playback, plots, energy, stations and temperatures", PR_RUN_BTN)
      + staleBanner("perf.results", "Run again") + `<div id="prOut">${c ? perfCaseSelHtml(c.data) : '<p class="empty">Run the cases to analyse them one by one.</p>'}</div>`;
    perfResultsBind(el);
    if (!c) return;
    const ok = c.data.cases.filter((x) => !x.error);
    const want = ok.some((x) => x.id === S.ui.prFocus) ? S.ui.prFocus : (ok[0] || {}).id;
    if (want && (!c.data.detail || c.data.detail.case.id !== want)) perfSelect(want);
    else perfCaseBind();
  },
});

function perfCaseSelHtml(r) {
  const ok = r.cases.filter((c) => !c.error);
  const f = ok.find((c) => c.id === (S.ui.prFocus || r.focus)) || ok[0];
  let h = "";
  if (ok.length) h += `<div class="case-sel" style="margin-top:16px"><label class="field" style="margin:0"><span>Case to analyse</span><select id="prSel">${ok.map((c) => `<option value="${esc(c.id)}" ${f && c.id === f.id ? "selected" : ""}>${esc(c.id)} · ${esc(c.name || "")}</option>`).join("")}</select></label></div>`;
  return h + `<div id="prCase">${r.detail && f && r.detail.case.id === f.id ? perfCaseHtml(r) : ""}</div>`;
}

page("perf.compare", {
  render(el) {
    el.innerHTML = pageHead("Compare", "Cases side by side, the results now against a stored revision, or a cycle of another software pasted from Excel") + '<div id="prCmp"></div>';
    if (!S.ui.cmp) perfCompareInit();
    perfCompareDraw();
  },
});

/* REQ-PERF-098: the battery section of the PDF has its own check box, like the motor; disabled (and left out) without a battery model */
function perfPdfBatteryCheck(pdf) {
  const bats = S.project.architecture.nodes.filter((n) => n.type === "traction_battery");
  const why = !bats.length ? "the power architecture has no traction battery" : !bats.some((n) => (n.params || {}).model) ? "no traction battery has a model loaded" : "";
  return `<label class="check${why ? " off" : ""}"${why ? ` title="Not available: ${esc(why)}"` : ""}><input type="checkbox" id="prPdfBat" ${!why && pdf.thermal_battery !== false ? "checked" : ""} ${why ? "disabled" : ""}> Thermal validation of the traction battery ${helpBtn("Cell and coolant temperatures, SOC and losses of every traction battery in every case (settings of Performance › Thermal and of each case, limits of the battery form).")}${why ? ` <span class="muted">(${esc(why)})</span>` : ""}</label>`;
}

page("perf.report", {
  render(el) {
    const pdf = S.ui.pdf || (S.ui.pdf = { ids: null, diagram: true, thermal: true });
    el.innerHTML = pageHead("Report", "The PDF report of the simulations as numbered revisions, and a short PowerPoint for a meeting",
      `<button type="button" class="btn" id="prPptx" title="A short PowerPoint for a meeting: key results, static requirements and the main plots (REQ-PERF-073)">PowerPoint…</button>`) + `
      <div id="prPdf" class="card"><div class="card-head"><span class="card-title">Simulation report (PDF)</span><span class="muted">Fixed contents: overview, vehicle, vehicle performance, static requirements, track data, simulation overview and the results of each case</span></div><div class="card-body">
        <div class="label">Cases in the report</div><div class="chips-check">${perfActive().map((x) => `<label class="chip-check${!pdf.ids || pdf.ids.includes(x.id) ? " on" : ""}"><input type="checkbox" data-pdfi="${esc(x.id)}" ${!pdf.ids || pdf.ids.includes(x.id) ? "checked" : ""}>${esc(x.id)} · ${esc(x.name || "")}</label>`).join("")}</div>
        <label class="check"><input type="checkbox" id="prPdfDiag" ${pdf.diagram !== false ? "checked" : ""}> Power architecture diagram ${helpBtn("The diagram of the vehicle as drawn in Vehicle → Power architecture, on its own landscape page after the overview, with the full names of the components.")}</label>
        <label class="check"><input type="checkbox" id="prPdfTherm" ${pdf.thermal !== false ? "checked" : ""}> Thermal validation of the traction motor ${helpBtn("Motor temperatures of every case (settings of Performance › Thermal and of each case), when the motor has loss data.")}</label>
        ${perfPdfBatteryCheck(pdf)}
        <p class="hint">Every report is a new revision (--, A0, B0…), stored (with the motor cycles and full results if you choose them) in the folder «&lt;project&gt;_revisions» next to the project file (in the browser, in the user folder: report_revisions).</p>
        <div class="row"><button type="button" class="btn" id="prPdfPrev" title="The same PDF marked DRAFT, opened here; nothing is stored">Preview</button><button type="button" class="btn primary" id="prPdf2">Generate revision…</button></div></div></div>
      ${perfRevisionsHtml()}`;
    $("prPptx").onclick = () => perfPowerPoint();
    el.querySelectorAll("[data-pdfi]").forEach((b) => b.onchange = () => {
      pdf.ids = [...el.querySelectorAll("[data-pdfi]:checked")].map((x) => x.dataset.pdfi);
      b.closest(".chip-check").classList.toggle("on", b.checked);
    });
    const pdfOpts = () => {
      if (pdf.ids && !pdf.ids.length) { toast("Choose at least one case", true); return false; }
      pdf.diagram = $("prPdfDiag").checked;
      pdf.thermal = $("prPdfTherm").checked;
      if (!$("prPdfBat").disabled) pdf.thermal_battery = $("prPdfBat").checked;
      return true;
    };
    $("prPdf2").onclick = () => { if (pdfOpts()) perfNewRevision(pdf); };
    $("prPdfPrev").onclick = () => { if (pdfOpts()) perfPreviewReport(pdf); };
    perfRevisionsBind(el);
  },
});

/* ------------------------------------------- all-out, coasting before braking (REQ-PERF-091) */
/* Sketch of speed against distance between two stops: full effort, the limit held, coasting down to the speed typed,
   braking to the stop; with the value typed, so the setting reads at a glance. */
function coastBandSketch(c) {
  const D = S.lib.case_default;
  if ((c.driving ?? D.driving) !== "all_out_coast") return "";
  const vc = Number(c.coast_to_kmh ?? D.coast_to_kmh);
  if (!(vc > 0)) return `<p class="coast-note bad-text">The speed to coast down to must be above 0 km/h.</p>`;
  const W = 300, H = 100, x0 = 30, y0 = 84, yLim = 16, yC = 50;
  const P = { start: [x0, y0], acc: [x0 + 58, yLim], cut: [x0 + 128, yLim], brk: [x0 + 222, yC], stop: [W - 14, y0] };
  const ln = (a, b, cls) => `<line x1="${a[0]}" y1="${a[1]}" x2="${b[0]}" y2="${b[1]}" class="${cls}"/>`;
  const acc = `<path d="M${P.start[0]},${P.start[1]} Q${x0 + 14},${yLim + 4} ${P.acc[0]},${P.acc[1]}" class="cb-trac" fill="none"/>`;
  const coast = `<path d="M${P.cut[0]},${P.cut[1]} Q${x0 + 180},${yLim + 6} ${P.brk[0]},${P.brk[1]}" class="cb-coast" fill="none"/>`;
  const brake = `<path d="M${P.brk[0]},${P.brk[1]} Q${W - 20},${yC + 12} ${P.stop[0]},${P.stop[1]}" class="cb-brake" fill="none"/>`;
  return `<div class="coast-sketch" aria-label="Speed against distance: all-out, coasting before braking">
    <svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">
      <line x1="${x0}" y1="${yLim}" x2="${W - 8}" y2="${yLim}" class="cb-ref"/><line x1="${x0}" y1="${yC}" x2="${W - 8}" y2="${yC}" class="cb-ref"/>
      <text x="${x0 - 4}" y="${yLim + 4}" text-anchor="end">limit</text><text x="${x0 - 4}" y="${yC + 4}" text-anchor="end">${fmt(vc, 0)}</text>
      <line x1="${x0}" y1="${y0}" x2="${W - 8}" y2="${y0}" class="cb-axis"/><text x="${W - 8}" y="${H - 2}" text-anchor="end">distance to the stop</text>
      ${acc}${ln(P.acc, P.cut, "cb-trac")}${coast}${brake}
      <circle cx="${P.cut[0]}" cy="${P.cut[1]}" r="3.2" class="cb-dot"/><text x="${P.cut[0]}" y="${P.cut[1] - 6}" text-anchor="middle">traction off</text></svg>
    <p class="hint">All-out up to the limit; before each stop or lower limit the tool cuts the traction where the vehicle can <b>coast</b> (no traction) down to <b>${fmt(vc, 0)} km/h</b>, then it <b>brakes</b> normally. Below ${fmt(vc, 0)} km/h, or downhill where coasting does not slow it, it brakes as in all-out.
      <span class="cb-key"><i class="cb-trac"></i>traction <i class="cb-coast"></i>coasting <i class="cb-brake"></i>braking</span></p></div>`;
}

/* Result line of a case driven all-out, coasting before braking: distance coasted, time and energy against all-out. */
function perfCoastHtml(c) {
  if (c.coast_to_kmh == null) return "";
  const dt = (c.time_running_s || 0) - (c.time_all_out_s || 0), pct = c.time_all_out_s ? 100 * dt / c.time_all_out_s : 0;
  const never = !(c.coast_share > 0.001);
  return `<div class="card-body"><p class="hint" style="margin:0">All-out, coasting before braking down to ${fmt(c.coast_to_kmh, 0)} km/h:
    ${never ? `<span class="warn-text">no coasting on this route (the vehicle stays at or below ${fmt(c.coast_to_kmh, 0)} km/h before braking, or brakes downhill), so it ran as all-out; raise the limit of the route or lower the speed.</span>`
      : `${fmt(100 * c.coast_share, 0)} % of the distance coasted · running time ${dt >= 0 ? "+" : ""}${fmt(dt, 0)} s (${pct >= 0 ? "+" : ""}${fmt(pct, 1)} %) · about <b>${fmt(c.E_coast_saved_kWh, 1)} kWh</b> saved against all-out.`}</p></div>`;
}

/* ------------------------------------------- energy-efficient driving with a supplement (REQ-PERF-078/079) */
function perfSupplementHtml(c) {
  const pc = perfCases().find((x) => x.id === c.id) || {};
  const secs = c.sections || [];
  const eco = pc.driving === "supplement" || (pc.driving === "scheduled" && pc.scheduled_strategy === "energy_optimal");
  if (!eco || !secs.length) return "";
  const allout = secs.reduce((a, x) => a + (x.all_out_s || 0), 0), run = secs.reduce((a, x) => a + (x.time_s || 0), 0);
  return `<div class="card-body"><p class="hint" style="margin:0">Energy-efficient driving: running time ${allout ? fmt(100 * (run / allout - 1), 1) : "—"} % over all-out, spent where it saves most energy.
    ${secs.map((x) => `${esc(x.to)}: +${fmt((x.time_s || 0) - (x.all_out_s || 0), 1)} s${x.v_cap_kmh ? `, cruise ${fmt(x.v_cap_kmh, 0)} km/h` : ""}${x.coast_from_m != null ? `, coast from ${fmt(x.coast_from_m / 1000, 2)} km` : ""}`).join(" · ")}
    ${pc.driving === "supplement" ? ` <button type="button" class="linkish" data-swpreset="${esc(c.id)}">Energy against supplement…</button>` : ""}</p></div>`;
}

/* ------------------------------------------- energy balance per component (REQ-PERF-080) */
const EB_ROWS = [["line_in", "Line (taken)", "in"], ["other_in", "Batteries and diesel (given)", "in"], ["line_out", "Line (regenerated)", "out"],
  ["other_out", "Batteries (charged)", "out"], ["aux", "Auxiliaries", "out"], ["loss_converter", "Losses: motor converters", "out"],
  ["loss_motor", "Losses: traction motors", "out"], ["loss_gearbox", "Losses: gearboxes", "out"], ["rheostat", "Brake resistors", "out"],
  ["friction", "Friction brake", "out"], ["resistance", "Running resistance", "out"], ["gradient", "Gradients and curves (net)", "out"]];

function perfSankeySvg(bal) {
  const pal = plotSeries(), L = [], R = [];
  EB_ROWS.forEach(([k, lab, side]) => { const v = Number(bal[k] || 0); if (Math.abs(v) < 1e-3) return; ((side === "in") === (v > 0) ? L : R).push([lab, Math.abs(v)]); });
  const tot = Math.max(L.reduce((a, x) => a + x[1], 0), R.reduce((a, x) => a + x[1], 0), 1e-9);
  const W = 1000, H = 300, gap = 6, top = 20, bw = 14, xl = 290, xm = W / 2 - bw / 2, xr = W - 290 - bw;
  const scale = (H - top - gap * Math.max(L.length, R.length)) / tot;
  let svg = `<svg viewBox="0 0 ${W} ${H + 10}" class="sankey" role="img" aria-label="Energy flow of the case" style="width:100%;max-width:${W}px;color:var(--text, currentColor)">`;
  svg += `<rect x="${xm}" y="${top}" width="${bw}" height="${tot * scale}" fill="#8C959F"/><text x="${W / 2}" y="${top - 6}" text-anchor="middle" font-size="12" font-weight="600" fill="currentColor">Train</text>`;
  const side = (items, x, off, right) => {
    let y = top, ym = top;
    items.forEach(([lab, v], i) => {
      const h = v * scale, c = pal[(i + off) % pal.length];
      const x0 = right ? xm + bw : x + bw, x1 = right ? x : xm, a0 = right ? ym : y, b0 = right ? y : ym, mid = (x0 + x1) / 2;
      svg += `<path d="M${x0},${a0} C${mid},${a0} ${mid},${b0} ${x1},${b0} L${x1},${b0 + h} C${mid},${b0 + h} ${mid},${a0 + h} ${x0},${a0 + h} Z" fill="${c}" opacity="0.35"/>`;
      svg += `<rect x="${x}" y="${y}" width="${bw}" height="${Math.max(h, 1)}" fill="${c}"/>`;
      svg += `<text x="${right ? x + bw + 6 : x - 6}" y="${y + Math.max(h, 1) / 2 + 4}" text-anchor="${right ? "start" : "end"}" font-size="11.5" fill="currentColor">${esc(lab)} · ${fmt(v, 1)} kWh</text>`;
      y += h + gap; ym += h;
    });
  };
  side(L, xl, 0, false);
  side(R, xr, L.length, true);
  return svg + "</svg>";
}

function perfBalanceHtml(c) {
  const b = c.energy_balance;
  if (!b) return "";
  const tin = (b.line_in || 0) + (b.other_in || 0);
  const rows = EB_ROWS.filter(([k]) => Math.abs(b[k] || 0) >= 5e-4 || !["other_in", "other_out", "rheostat", "line_out"].includes(k));
  const res = b.residual || 0;
  return `<div class="card"><div class="card-head"><span class="card-title">Energy balance</span>${helpBtn("Energy from the sources and where it goes in this case: auxiliaries, losses of the motor converters, motors and gearboxes (from the efficiencies of the components in the architecture), brake resistors, friction brake, running resistance and the net potential energy of the gradients. Between stops the kinetic energy is the same, so the balance closes: the residual should be close to 0.")}<span class="muted">residual ${fmt(res, 2)} kWh (${tin ? fmt(100 * res / tin, 2) : "—"} %)</span></div>
    <div class="card-body" style="display:flex;justify-content:center">${perfSankeySvg(b)}</div><div class="table-wrap"><table class="table compact"><thead><tr><th></th><th>Energy</th><th class="num">kWh</th><th class="num">% of the energy in</th></tr></thead><tbody>
    ${rows.map(([k, lab, side]) => `<tr><td class="muted">${side === "in" ? "In" : "Out"}</td><td>${esc(lab)}</td><td class="num">${fmt(b[k] || 0, 2)}</td><td class="num">${tin ? fmt(100 * (b[k] || 0) / tin, 1) : "—"}</td></tr>`).join("")}
    <tr><td></td><td><b>Residual (in − out)</b></td><td class="num"><b>${fmt(res, 2)}</b></td><td class="num">${tin ? fmt(100 * res / tin, 2) : "—"}</td></tr></tbody></table></div></div>`;
}

/* ------------------------------------------- energy of a service profile (REQ-PERF-081, approach of EN 50591) */
function perfProfileHtml(r) {
  const sp = S.project.performance.service_profile || {};
  const w = sp.weights || {};
  const ok = r.cases.filter((c) => !c.error);
  const res = S.cache["perf.profile"] && S.cache["perf.profile"].data;
  const inp = (k, lab, help, ph) => `<label class="field"><span>${esc(lab)} ${helpBtn(help)}</span><input type="text" name="${k}" data-sp="${k}" value="${esc(sp[k] ?? "")}" placeholder="${esc(ph)}"></label>`;
  const byId = res ? Object.fromEntries(res.cases.map((x) => [x.id, x])) : {};
  return `<details class="card" style="margin-top:16px" ${S.ui.spOpen ? "open" : ""} id="spCard"><summary class="card-head"><span class="card-title">Service profile</span><span class="muted">weighted energy of the cases, stabling and yearly energy (approach of EN 50591)</span></summary>
    <div class="form two-col pc-form">${inp("stabling_h", "Stabling time (h/day)", "Hours per day the vehicle is stabled with its auxiliaries on (pre-heating, ventilation…).", "e.g. 6")}
      ${inp("stabling_kW", "Auxiliary power while stabled (kW)", "Mean auxiliary power while stabled.", "e.g. 15")}
      ${inp("yearly_km", "Yearly kilometres (km)", "Kilometres per year of one vehicle, to give the yearly energy.", "e.g. 120000")}</div>
    <div class="table-wrap"><table class="table compact"><thead><tr><th>Case</th><th class="num">Weight ${helpBtn("Share of the yearly kilometres run like this case (any unit: they are normalised). Empty = not in the profile.")}</th><th class="num">km</th><th class="num">Net energy (kWh)</th><th class="num">kWh/km</th><th class="num">Wh/(t·km)</th><th class="num">Auxiliaries (%)</th><th class="num">Chain losses (%)</th></tr></thead><tbody>
    ${ok.map((c) => { const x = byId[c.id] || {}; return `<tr><td><b>${esc(c.id)}</b> <span class="muted">${esc(c.name || "")}</span></td><td class="num"><input type="text" class="num" data-spw="${esc(c.id)}" value="${esc(w[c.id] ?? "")}" placeholder="—" style="width:70px"></td>
      <td class="num">${x.km != null ? fmt(x.km, 2) : "—"}</td><td class="num">${x.E_net_kWh != null ? fmt(x.E_net_kWh, 1) : "—"}</td><td class="num">${x.kWh_per_km != null ? fmt(x.kWh_per_km, 2) : "—"}</td><td class="num">${x.Wh_per_tkm != null ? fmt(x.Wh_per_tkm, 1) : "—"}</td><td class="num">${x.aux_pct != null ? fmt(x.aux_pct, 1) : "—"}</td><td class="num">${x.losses_pct != null ? fmt(x.losses_pct, 1) : "—"}</td></tr>`; }).join("")}</tbody></table></div>
    <div class="card-body"><div class="row"><button type="button" class="btn small primary" id="spRun">Calculate</button></div>
    ${res ? `<div class="facts">${res.kWh_per_km != null ? `<div><span class="k">Weighted energy</span><span class="v">${fmt(res.kWh_per_km, 3)} kWh/km</span></div>` : ""}${res.Wh_per_tkm != null ? `<div><span class="k">Per tonne-km</span><span class="v">${fmt(res.Wh_per_tkm, 1)} Wh/(t·km)</span></div>` : ""}
      ${res.stabling_kWh_day != null ? `<div><span class="k">Stabling</span><span class="v">${fmt(res.stabling_kWh_day, 1)} kWh/day</span></div>` : ""}${res.total_MWh_year != null ? `<div><span class="k">Yearly energy</span><span class="v">${fmt(res.total_MWh_year, 1)} MWh (${fmt(res.running_MWh_year, 1)} running + ${fmt(res.stabling_MWh_year || 0, 1)} stabling)</span></div>` : ""}</div>
      ${!res.n_used ? '<p class="hint">Give a weight to at least one case.</p>' : ""}` : ""}</div></details>`;
}

function perfProfileBind() {
  const card = $("spCard");
  if (!card) return;
  card.addEventListener("toggle", () => { S.ui.spOpen = card.open; });
  const sp = () => S.project.performance.service_profile || (S.project.performance.service_profile = {});
  card.querySelectorAll("[data-sp]").forEach((i) => i.onchange = () => { const k = i.dataset.sp; if (i.value.trim() === "") delete sp()[k]; else sp()[k] = Number(i.value.replace(",", ".")); histNext("change the service profile"); markDirty("notes"); });
  card.querySelectorAll("[data-spw]").forEach((i) => i.onchange = () => { const w = sp().weights = { ...(sp().weights || {}) }; if (i.value.trim() === "") delete w[i.dataset.spw]; else w[i.dataset.spw] = Number(i.value.replace(",", ".")); histNext("change the service profile"); markDirty("notes"); });
  $("spRun").onclick = async () => {
    try {
      const r = await busy("Calculating the service profile…", () => api("/api/perf/profile", { project: S.project }));
      if (r) { S.cache["perf.profile"] = { data: r, stale: false }; S.ui.spOpen = true; const c = S.cache["perf.results"]; if (c) { const box = $("spCard"); box.outerHTML = perfProfileHtml(c.data); perfProfileBind(); } }
    } catch (e) { toast(e.message, "error"); }
  };
}

const PR_Y = [["v", "Speed and speed limit"], ["a", "Acceleration"], ["F", "Total effort"], ["F_trac", "Traction effort"], ["F_el", "Electric brake effort"],
  ["F_fric", "Friction brake effort"], ["P_line", "Line power"], ["I_line", "Line current"], ["E", "Net energy from the line"],
  ["P_sources", "Power asked from the sources"], ["grad", "Gradient"], ["t", "Time"], ["x", "Distance"]];
const PR_X = [["t", "Time"], ["x", "Distance"], ["v", "Speed"]];

function perfCaseHtml(r) {
  const d = r.detail, c = d.case;
  const X = S.ui.prX || "t", Y = S.ui.prY || "v";
  const fact = (k, v) => `<div><span class="k">${esc(k)}</span><span class="v">${v}</span></div>`;
  return `<div class="case-title"><h2>${esc(c.id)} · ${esc(c.name || "")}</h2><span class="muted">${esc(c.track_name)} · ${esc(c.load)} · ${esc(c.mode)} · ${esc(c.power_source_label || "Hybrid")}${c.wheels && c.wheels !== "half" ? ` · ${esc(c.wheels_label || c.wheels).toLowerCase()} wheels` : ""}${(c.vehicles || 1) > 1 ? ` · ${c.vehicles} vehicles coupled` : ""} · ${fmt(c.mass_t, 1)} t · ${c.n_motors_traction} of ${c.n_motors} motors pulling</span></div>
    <div class="card"><div class="facts">${fact("Running time", mmss(c.time_running_s))}${fact("Total time (with dwells)", mmss(c.time_total_s))}${fact("Commercial speed", fmt(c.v_commercial_kmh, 1) + " km/h")}
      ${fact("Maximum speed", fmt(c.v_max_kmh, 1) + " km/h")}${fact("Net energy", fmt(c.E_line_net_kWh, 1) + " kWh")}${fact("Specific energy", fmt(c.kWh_per_km, 2) + " kWh/km")}
      ${fact("Regenerated to the line", fmt(c.E_regenerated_kWh, 1) + " kWh")}${fact("Rheostatic", fmt(c.E_rheostatic_kWh, 1) + " kWh")}${fact("Friction brake", fmt(c.E_friction_kWh, 1) + " kWh")}
      ${fact("Auxiliaries", fmt(c.E_aux_kWh, 1) + " kWh")}${fact("Max line current", fmt(c.I_line_max_A, 0) + " A")}${fact("Max pantograph current", fmt(c.I_pantograph_max_A, 0) + " A" + (c.I_limit_A ? ` / ${fmt(c.I_limit_A, 0)}` : ""))}
      ${fact("RMS effort", fmt(c.F_rms_kN, 1) + " kN")}${fact("Timetable", c.scheduled_sections ? (c.late_sections ? `${c.late_sections} late` : "on time") : "—")}
      ${fact("Power source", esc((c.power_source_label || "Hybrid").replace(/ \(.*\)$/, "")))}${fact("Energy from the sources", fmt(c.E_sources_in_kWh, 1) + " kWh")}
      ${c.P_sources_kW != null ? fact("Power of the sources", fmt(c.P_sources_kW, 0) + " kW") : ""}
      ${(d.no_catenary_km || []).length ? fact("Without catenary", d.no_catenary_km.map(([a, b]) => `${fmt(a, 2)}–${fmt(b, 2)} km`).join(", ")) : ""}</div>
      ${perfSupplementHtml(c)}${perfCoastHtml(c)}${perfBrakeSplitHtml(c)}
      ${(d.notes || []).length ? `<ul class="bad-list">${d.notes.map((x) => `<li class="bad-text">⚠ ${esc(x)}</li>`).join("")}</ul>` : ""}</div>
    ${typeof perfPlaybackHtml === "function" ? perfPlaybackHtml(r) : ""}
    <div class="card"><div class="card-head"><span class="card-title">Plot</span><span class="muted">Choose the quantity on each axis</span></div>
      <div class="plot-ctl"><label class="field"><span>X axis</span><select id="prX">${PR_X.map(([k, l]) => `<option value="${k}" ${k === X ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        <label class="field"><span>Y axis</span><select id="prY">${PR_Y.filter(([k]) => k !== X).map(([k, l]) => `<option value="${k}" ${k === Y ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
      <div class="card-body">${iplotHtml(perfPlotSpec(d, X, Y))}</div></div>
    ${perfBalanceHtml(c)}${batCaseHtml(d)}${genCaseHtml(d)}
    <div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Arrival at each station</span><span class="muted">Timetable and actual, from the departure at the first station</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Stop</th><th class="num">Scheduled</th><th class="num">Arrival</th><th class="num">Difference</th><th class="num">Departure</th><th class="num">Dwell (s)</th></tr></thead><tbody>
      ${d.arrivals.map((a) => `<tr><td><b>${esc(a[0])}</b></td><td class="num">${esc(a[1])}</td><td class="num">${esc(a[2])}</td>
        <td class="num"><span class="${String(a[3]).startsWith("+") ? "diff-pos" : String(a[3]).startsWith("-") ? "diff-neg" : ""}">${esc(a[3])}</span></td><td class="num">${esc(a[4])}</td><td class="num">${a[5] ?? "—"}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Running time between stations</span><span class="muted">Target (timetable), actual and difference</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>From</th><th>To</th><th class="num">Distance (m)</th><th class="num">Target</th><th class="num">Actual</th><th class="num">Difference</th></tr></thead><tbody>
      ${d.sections.map((x) => `<tr><td>${esc(x[0])}</td><td>${esc(x[1])}</td><td class="num">${fmt(x[2], 0)}</td><td class="num">${esc(x[3])}</td><td class="num">${esc(x[4])}</td>
        <td class="num"><span class="${String(x[5]).startsWith("+") ? "diff-pos" : String(x[5]).startsWith("-") ? "diff-neg" : ""}">${esc(x[5])}</span></td></tr>`).join("")}</tbody></table></div></div></div>
    ${typeof perfTempCaseHtml === "function" ? perfTempCaseHtml(c.id) : ""}`;
}

function stopBadge(type) {
  const t = String(type || "station");
  const cls = t === "station" ? "stop-station" : t.includes("traffic") ? "stop-light" : t === "crossing" ? "stop-crossing" : "stop-other";
  return `<span class="tag ${cls}">${esc(t)}</span>`;
}

function perfPlotSpec(d, X, Y) {
  const s = d.series, lab = (k) => `${d.labels[k].label} (${d.labels[k].unit})`;
  const series = [{ name: d.labels[Y].label, x: s[X], y: s[Y], width: 1.8 }];
  if (Y === "v" && X !== "v") series.push({ name: "Speed limit", x: s[X], y: s.vlim, color: "#8C959F", dash: "6 4", width: 1.4 });
  return { id: "perfcase", title: `${d.case.id} ${d.labels[Y].label} against ${d.labels[X].label}`, series, xlabel: lab(X), ylabel: lab(Y),
    zeroY: ["v", "E", "t", "x"].includes(Y), legend: true, height: 400 };
}

function perfCaseBind() {
  perfProfileBind();
  document.querySelectorAll("[data-swpreset]").forEach((b) => b.onclick = () => {     // REQ-PERF-079
    S.ui.sweep = { param: "case:time_supplement_pct", start: 0, stop: 10, n: 6, ids: [b.dataset.swpreset], thermal: false };
    go("perf.sweep");
  });
  if ($("prSel")) $("prSel").onchange = (ev) => perfSelect(ev.target.value);
  const upd = () => { S.ui.prX = $("prX").value; S.ui.prY = $("prY").value; if (S.ui.prY === S.ui.prX) S.ui.prY = S.ui.prX === "v" ? "t" : "v";
    const c = S.cache["perf.results"]; $("prCase").innerHTML = perfCaseHtml(c.data); perfCaseBind(); };
  if ($("prX")) { $("prX").onchange = upd; $("prY").onchange = upd; }
  if ($("ip_perfcase")) iplotMount("perfcase");
  const c = S.cache["perf.results"];
  if (c && c.data && c.data.detail) {
    const redraw = () => { $("prCase").innerHTML = perfCaseHtml(c.data); perfCaseBind(); };
    if (typeof perfPlaybackBind === "function") perfPlaybackBind(c.data);      // REQ-PERF-084
    batCaseBind(c.data.detail, redraw);
    genCaseBind(c.data.detail, redraw);
    if (typeof perfTempCaseBind === "function") perfTempCaseBind(c.data.detail.case.id);    // REQ-PERF-090
  }
}

/* ================================================================== report revisions (REQ-PERF-048) */
function perfRevisionsHtml() {
  const revs = (S.project.performance.revisions || []).slice().reverse();
  if (!revs.length) return "";
  return `<div class="card"><div class="card-head"><span class="card-title">Report revisions</span><span class="muted">${revs.length} · newest first · ${S.path ? `files in «${esc((S.filename || "project").replace(/\.ya?ml$/i, ""))}_revisions» next to the project file` : "files in the user folder (report_revisions)"}</span></div>
    <div class="table-wrap"><table class="table"><thead><tr><th>Rev</th><th>Date</th><th>Description</th><th>Summary of changes</th><th>Files</th><th></th></tr></thead><tbody>
    ${revs.map((r) => `<tr><td><b class="mono">${esc(r.code)}</b></td><td class="nowrap">${esc(r.date || "")}</td><td>${esc(r.description || "")}</td>
      <td>${esc(r.summary || "")}${r.compared_with ? ` <span class="muted">(vs ${esc(r.compared_with)})</span>` : ""}</td>
      <td class="nowrap"><button type="button" class="btn small" data-revf="${esc(r.code)}|pdf">PDF</button>${!r.files || r.files.cycles ? `<button type="button" class="btn small" data-revf="${esc(r.code)}|cycles">Motor cycles</button>` : ""}${!r.files || r.files.results ? `<button type="button" class="btn small" data-revf="${esc(r.code)}|results" data-revres="${esc(r.code)}">Results</button>` : ""}</td>
      <td><button type="button" class="btn small danger" data-revdel="${esc(r.code)}" aria-label="Delete revision ${esc(r.code)}">Delete</button></td></tr>`).join("")}</tbody></table></div></div>`;
}

const REV_NAMES = { pdf: "SimulationReport_{}.pdf", cycles: "MotorCycles_{}.xlsx", results: "SimulationResults_{}.xlsx" };

/* Full results written in the background (REQ-PERF-051): «Results: writing…» until the file is there. */
async function perfRevisionPoll() {
  const btns = [...document.querySelectorAll("[data-revres]")];
  if (!btns.length) return;
  let st;
  try { st = (await api("/api/perf/revision_state", { path: revPath(), codes: btns.map((b) => b.dataset.revres) })).results; } catch (_) { return; }
  let pending = false;
  for (const b of btns) {
    const s = st[b.dataset.revres];
    b.disabled = s !== "ready";
    b.textContent = s === "writing" ? "Results: writing…" : s === "error" ? "Results: failed" : s === "missing" ? "Results: missing" : "Results";
    if (s === "writing") pending = true;
  }
  clearTimeout(S.ui.revPollT);
  if (pending) S.ui.revPollT = setTimeout(perfRevisionPoll, 4000);
}

function perfRevisionsBind(el) {
  perfRevisionPoll();
  el.querySelectorAll("[data-revf]").forEach((b) => b.onclick = async () => {
    const [code, kind] = b.dataset.revf.split("|");
    const f = await busy("Reading…", () => api("/api/perf/revision_file", { project: S.project, path: revPath(), code, kind }));
    if (f) download(f, REV_NAMES[kind].replace("{}", code));
  });
  el.querySelectorAll("[data-revdel]").forEach((b) => b.onclick = async () => {
    const code = b.dataset.revdel, revs = S.project.performance.revisions || [];
    const last = revs.length && revs[revs.length - 1].code === code;
    const v = await modal(`Delete revision ${code}?`, `<p>Its PDF, motor cycles, results and snapshot are deleted from the revisions folder.</p>
      <p class="hint">${last ? "It is the latest revision: the next revision will reuse its code." : "The codes keep the gap; the revision after it is compared again with the previous remaining one. PDFs already generated are not rewritten."}</p>`,
      [["cancel", "Cancel", "ghost"], ["del", "Delete", "danger"]]);
    if (v !== "del") return;
    const r = await busy("Deleting…", () => api("/api/perf/revision_delete", { project: S.project, path: revPath(), code }));
    if (!r) return;
    S.project.performance.revisions = r.revisions;
    markDirty("");
    await saveProject();
    refresh();
  });
}

/* Where the revisions are kept (REQ-PERF-050): next to the project file when its path is known (own window), else
   in the user folder under the name of the project file (browser: only a file handle). */
function revPath() { return S.path || (S.handle || S.savedAt ? `user:${S.filename || "project.simtool"}` : null); }

/* Excel files added to a revision (REQ-PERF-053): none by default, the last choice remembered on this computer. */
function revFiles() { try { return JSON.parse(localStorage.getItem("simtool.revFiles") || "[]"); } catch (_) { return []; } }

/* Preview of the report (REQ-PERF-069): the same PDF marked «DRAFT», shown here; nothing is stored. */
/* Summary in PowerPoint (REQ-PERF-073): title, key results, static requirements, speed, energy and effort plots. */
async function perfPowerPoint() {
  const b = await job("Writing the PowerPoint summary…", "/api/perf/pptx", { project: S.project });
  if (!b) return;
  const name = `${String((S.project.project || {}).name || "Project").replace(/[^\w.-]+/g, "_")}_summary.pptx`;
  download(b, name);
}

async function perfPreviewReport(pdf = S.ui.pdf || { ids: null, diagram: true, thermal: true }) {
  let png = null;
  if (pdf.diagram) {
    try { png = await archReportPng(); } catch (e) { toast(`The diagram could not be drawn: ${e.message}`, "warn"); }
  }
  const b = await job("Building the draft of the report…", "/api/perf/pdf", { project: S.project, ids: pdf.ids, content: { diagram: pdf.diagram, thermal: pdf.thermal, thermal_battery: pdf.thermal_battery !== false }, diagram_png: png, draft: true });
  if (!b) return;
  pdfViewer(b, "Simulation report · draft", "SimulationReport_DRAFT.pdf", [["rev", "Generate revision…", "primary", () => perfNewRevision(pdf)]]);
}

/* Check before issuing a revision (REQ-PERF-075): what is wrong, missing, out of date or without notes; each item
   with «Go to». Returns true to go on with the revision. */
function perfPreIssueItems() {
  const P = S.project, perf = P.performance || {}, out = [];
  const add = (level, text, go) => out.push({ level, text, go });
  for (const x of (typeof fvProject === "function" ? fvProject() : [])) {
    add(x.level === "bad" ? "bad" : "warn", `${x.field} (${x.where}): ${x.msg}`, () => fvGo(x));
  }
  const tracks = perf.tracks || [];
  (perf.cases || []).forEach((c, i) => {
    const goCase = () => palGo("perf.cases", () => { S.ui.csSel = i; });
    if (!tracks.length) add("bad", `Case ${c.id}: there is no route (load the track data in Routes)`, () => go("perf.lines"));
    else if (c.track && !tracks.some((t) => t.id === c.track)) add("bad", `Case ${c.id}: its route no longer exists`, goCase);
    if (c.load === undefined || c.load === null || c.load === "") add("bad", `Case ${c.id}: no load case`, goCase);
  });
  (perf.requirements || []).forEach((q, i) => {
    if (q.limit === undefined || q.limit === null || String(q.limit).trim() === "") add("bad", `Static requirement ${q.id}: no required value`, () => { S.ui.psOpen = i; go("perf.static"); });
  });
  const res = S.cache["perf.results"];
  const bad = res && res.data ? (res.data.cases || []).filter((c) => c.error) : [];
  for (const c of bad) add("bad", `Case ${c.id} cannot be run: ${c.error}`, () => go("perf.results"));
  if (!res || !res.data) add("warn", "The cases have not been run in this session: they are run now for the revision", () => go("perf.results"));
  else if (res.stale) add("warn", "The results on screen are out of date: the cases that changed are run again for the revision", () => go("perf.results"));
  const st = S.cache["perf.static"];
  const fails = st && st.data ? (st.data.results || []).filter((r) => r.pass === false && !r.error) : [];
  if (fails.length) add("warn", `${fails.length} static requirement${fails.length > 1 ? "s fail" : " fails"}: ${fails.map((r) => r.id).join(", ")}`, () => go("perf.static"));
  const noNotesC = (perf.cases || []).filter((c) => !String(c.notes || "").trim()).length;
  const noNotesR = (perf.requirements || []).filter((q) => !String(q.notes || "").trim()).length;
  if (noNotesR) add("info", `${noNotesR} static requirement${noNotesR > 1 ? "s" : ""} without notes (where the value comes from)`, () => go("perf.static"));
  if (noNotesC) add("info", `${noNotesC} simulation case${noNotesC > 1 ? "s" : ""} without notes`, () => go("perf.cases"));
  if (S.dirty) add("info", "Unsaved changes: the project is saved with the revision", null);
  const order = { bad: 0, warn: 1, info: 2 };
  return out.sort((a, b) => order[a.level] - order[b.level]);
}

async function perfPreIssue() {
  if (S.cache["perf.static"] === undefined || (S.cache["perf.static"] || {}).stale) await perfStaticEval(false, true);
  const items = perfPreIssueItems();
  if (!items.length) return true;
  const nBad = items.filter((x) => x.level === "bad").length, nWarn = items.filter((x) => x.level === "warn").length;
  const head = nBad ? `<div class="banner error">${nBad} problem${nBad > 1 ? "s" : ""} to fix before issuing</div>` : nWarn ? `<p>Everything needed is there; check these points before issuing:</p>` : `<p>Ready to issue. Some details could be completed:</p>`;
  const v = await modal("Check before issuing a revision", `${head}<ul class="pre-list">${items.map((x, i) => `<li class="${x.level}"><i aria-hidden="true"></i><span>${esc(x.text)}</span>${x.go ? `<button type="button" class="btn small ghost" data-v="go:${i}">Go to</button>` : ""}</li>`).join("")}</ul>`,
    [["cancel", "Back", "ghost"], ["ok", nBad ? "Issue anyway" : "Continue", nBad ? "" : "primary"]]);
  if (v && v.startsWith("go:")) { const it = items[Number(v.slice(3))]; if (it && it.go) it.go(); return false; }
  return v === "ok";
}

async function perfNewRevision(pdf) {
  if (!(await perfPreIssue())) return;                     // REQ-PERF-075
  if (!revPath()) { await saveProject(); if (!revPath()) return; }
  const pv = await job("Running the cases and comparing with the previous revision…", "/api/perf/revision_preview", { project: S.project, path: revPath(), ids: pdf.ids });
  if (!pv) return;
  const list = pv.changes.map((g) => `<li><b>${esc(g.group)}</b>${g.items.length ? `<ul>${g.items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}</li>`).join("");
  const v = await modal(`New revision ${pv.code}`, `<p>The report of this run is stored as revision <b class="mono">${esc(pv.code)}</b>${pv.previous ? `; changes with respect to <b class="mono">${esc(pv.previous)}</b>:` : " (first issue)."}</p>
    <ul class="rev-changes">${list}</ul>${pv.errors.length ? `<div class="banner error">Not run: ${esc(pv.errors.join("; "))}</div>` : ""}
    <label class="field col"><span>Description (optional)</span><textarea id="revDesc" rows="2" class="ui"></textarea></label>
    <p class="hint" style="margin:10px 0 4px">Files of the revision: the PDF is always written; add</p>
    <label class="check"><input type="checkbox" id="revCyc" ${revFiles().includes("cycles") ? "checked" : ""}> Motor cycles (Excel, every 2 s)</label>
    <label class="check"><input type="checkbox" id="revRes" ${revFiles().includes("results") ? "checked" : ""}> Full results (Excel, every 4 s, written in the background)</label>`,
  [["cancel", "Cancel", "ghost"], ["ok", `Generate ${pv.code}`, "primary"]]);
  if (v !== "ok") return;
  const desc = modal.values.revDesc || "";
  const files = [modal.values.revCyc && "cycles", modal.values.revRes && "results"].filter(Boolean);
  try { localStorage.setItem("simtool.revFiles", JSON.stringify(files)); } catch (_) {}
  let png = null;
  if (pdf.diagram) {
    try { png = await archReportPng(); } catch (e) { toast(`The diagram could not be drawn: ${e.message}`, true); }
  }
  const r = await job(`Writing revision ${pv.code}: report, motor cycles and results…`, "/api/perf/revision_create", { project: S.project, path: revPath(), ids: pdf.ids, content: { diagram: pdf.diagram, thermal: pdf.thermal, thermal_battery: pdf.thermal_battery !== false }, diagram_png: png, description: desc, files });
  if (!r) return;
  S.project.performance.revisions = r.revisions;
  markDirty("");
  await saveProject();                       // the list of revisions lives in the project file
  toast(`Revision ${r.code} stored in ${r.folder}`);
  refresh();
  const f = await api("/api/perf/revision_file", { project: S.project, path: revPath(), code: r.code, kind: "pdf" }).catch(() => null);
  if (f) download(f, REV_NAMES.pdf.replace("{}", r.code));
}

/* Motor cycles / full results on their own (REQ-PERF-047/049): the code of the latest revision only if the results
   have not changed since it; otherwise a new revision is offered. */
async function perfExportTraced(kind) {
  const name = kind === "cycles" ? "MotorCycles" : "SimulationResults";
  const chk = revPath() ? await busy("Comparing with the latest revision…", () => api("/api/perf/export_check", { project: S.project, path: revPath() })) : { code: null, latest: null };
  if (!chk) return;
  if (!chk.code && chk.latest) {
    const v = await modal("Results changed", `<p>The results are not the same as in revision <b class="mono">${esc(chk.latest)}</b>, so this file cannot carry its code.</p>`,
      [["cancel", "Cancel", "ghost"], ["plain", "Export without a code", ""], ["rev", "Generate a new revision", "primary"]]);
    if (v === "rev") { const pdf = S.ui.pdf || { ids: null, diagram: true, thermal: true }; return perfNewRevision(pdf); }
    if (v !== "plain") return;
  }
  const f = await job("Running the cases and writing the Excel…", kind === "cycles" ? "/api/perf/cycles" : "/api/perf/results_xlsx", { project: S.project, path: revPath() });
  if (f) download(f, `${name}${chk.code ? "_" + chk.code : ""}.xlsx`);
}


/* ================================================================== compare (REQ-PERF-071)
   «Cases»: two to four cases of the last run side by side (key results with the difference to the first one, and the
   speed, effort, line power and energy on the same axes). «With a revision»: the key results now against a stored
   revision, with what changed in the data between them. */
const CMP_KPI = [["time_running_s", "Running time", "s", "t"], ["time_total_s", "Total time", "s", "t"], ["v_commercial_kmh", "Commercial speed", "km/h", 1],
  ["E_line_net_kWh", "Net line energy", "kWh", 1], ["kWh_per_km", "Energy per km", "kWh/km", 2], ["E_regenerated_kWh", "Regenerated energy", "kWh", 1],
  ["E_friction_kWh", "Friction brake energy", "kWh", 1], ["I_line_max_A", "Maximum line current", "A", 0], ["F_rms_kN", "RMS effort", "kN", 1]];
const CMP_PLOTS = [["v", "Speed"], ["F", "Total effort"], ["P_line", "Line power"], ["E", "Net energy from the line"]];

function perfCompareInit() {
  const c = S.cache["perf.results"];
  const ok = c ? c.data.cases.filter((x) => !x.error).map((x) => x.id) : [];
  const f = S.ui.prFocus && ok.includes(S.ui.prFocus) ? S.ui.prFocus : ok[0];
  S.ui.cmp = { mode: ok.length >= 2 ? "cases" : "rev", ids: f ? [f, ...ok.filter((x) => x !== f).slice(0, 1)] : [], x: "x", rev: null, revRes: null, det: {} };
}
function perfCompareOpen() {                       // Compare is a sub-tab of Simulations (REQ-PERF-087)
  if (!S.ui.cmp) perfCompareInit();
  if (S.route !== "perf.compare") go("perf.compare"); else perfCompareDraw();
}

function perfCompareDraw() {
  const box = $("prCmp");
  if (!box) return;
  const u = S.ui.cmp;
  if (!u) { perfCompareInit(); return perfCompareDraw(); }
  const c = S.cache["perf.results"];
  const ok = c ? c.data.cases.filter((x) => !x.error) : [];
  const revs = (S.project.performance.revisions || []);
  const head = `<div class="card-head"><span class="card-title">Compare</span>
      <div class="seg" role="tablist"><button type="button" role="tab" data-cmpmode="cases" class="${u.mode === "cases" ? "on" : ""}">Cases</button><button type="button" role="tab" data-cmpmode="rev" class="${u.mode === "rev" ? "on" : ""}">With a revision</button><button type="button" role="tab" data-cmpmode="ext" class="${u.mode === "ext" ? "on" : ""}" title="Paste (Ctrl+V) the columns of a motor cycle or vehicle cycle of another software and plot it on top of a case (REQ-PERF-095)">With another software</button></div>
      <span class="grow"></span></div>`;
  let body;
  if (u.mode === "ext") body = '<div id="extBox"></div>';
  else if (u.mode === "cases") {
    if (!c) body = `<p class="empty">Run the cases first. <button type="button" class="btn small primary" data-cmprun>Run all cases</button></p>`;
    else {
      const chips = ok.map((x) => { const i = u.ids.indexOf(x.id); return `<label class="chip-check${i >= 0 ? " on" : ""}"><input type="checkbox" data-cmpi="${esc(x.id)}" ${i >= 0 ? "checked" : ""}>${i >= 0 ? `<i class="cmp-sw" style="background:${plotSeries()[i % plotSeries().length]}"></i>` : ""}${esc(x.id)} · ${esc(x.name || "")}</label>`; }).join("");
      const sel = u.ids.map((id) => ok.find((x) => x.id === id)).filter(Boolean);
      const val = (x, k, d) => x[k] == null ? "—" : d === "t" ? mmss(x[k]) : fmt(x[k], d);
      const dif = (a, b, k, d) => {
        if (a[k] == null || b[k] == null) return "";
        const v = b[k] - a[k]; if (Math.abs(v) < 1e-9) return '<span class="muted">=</span>';
        const pct = a[k] ? ` · ${v > 0 ? "+" : ""}${fmt(100 * v / a[k], 1)} %` : "";
        return `<span class="cmp-d">${v > 0 ? "+" : "−"}${d === "t" ? mmss(Math.abs(v)) : fmt(Math.abs(v), d)}${pct}</span>`;
      };
      const table = sel.length ? `<div class="table-wrap"><table class="table cmp-table"><thead><tr><th>Result</th>${sel.map((x, i) => `<th class="num"><i class="cmp-sw" style="background:${plotSeries()[i % plotSeries().length]}"></i>${esc(x.id)}<br><span class="muted">${esc(x.name || "")}</span></th>`).join("")}</tr></thead><tbody>
          <tr><td>Route · load · mode</td>${sel.map((x) => `<td class="num">${esc(x.track_name)} · ${esc(x.load)} · ${esc(x.mode)}</td>`).join("")}</tr>
          ${CMP_KPI.map(([k, l, unit, d]) => `<tr><td>${esc(l)}${d === "t" ? "" : ` (${esc(unit)})`}</td>${sel.map((x, i) => `<td class="num">${val(x, k, d)}${i ? `<br>${dif(sel[0], x, k, d)}` : ""}</td>`).join("")}</tr>`).join("")}
        </tbody></table></div><p class="hint" style="padding:0 14px">Differences are against the first case chosen (${esc(sel[0].id)}).</p>` : "";
      body = `<div class="card-body"><div class="label">Cases to compare (2 to 4)</div><div class="chips-check">${chips}</div></div>${table}
        ${sel.length >= 2 ? `<div class="card-body"><div class="row"><span class="muted">X axis</span><div class="seg">${[["x", "Distance"], ["t", "Time"]].map(([k, l]) => `<button type="button" data-cmpx="${k}" class="${u.x === k ? "on" : ""}">${l}</button>`).join("")}</div></div><div id="cmpPlots" class="cmp-plots"><p class="empty">Loading the runs…</p></div></div>` : `<p class="hint" style="padding:0 14px 14px">Choose at least two cases.</p>`}`;
    }
  } else {
    body = `<div class="card-body">${revs.length ? `<div class="row"><label class="field inline-sel"><span>Revision</span><select id="cmpRev"><option value="">Choose…</option>${revs.slice().reverse().map((r) => `<option value="${esc(r.code)}" ${u.rev === r.code ? "selected" : ""}>${esc(r.code)} · ${esc(r.date || "")}${r.description ? " · " + esc(r.description) : ""}</option>`).join("")}</select></label>
        <button type="button" class="btn primary" data-cmprev ${u.rev ? "" : "disabled"}>Compare with now</button></div>
        <p class="hint">Runs the cases of that revision with the data of now and shows the key results then and now, and what changed in the data. Use it to compare variants: generate a revision, change the vehicle, compare.</p>` : `<p class="hint">There are no revisions yet. Generate one with «Report (PDF)…» → «Generate revision…», change the data, then compare.</p>`}</div>
      <div id="cmpRevOut">${u.revRes ? perfCompareRevHtml(u.revRes) : ""}</div>`;
  }
  box.innerHTML = `<div class="card cmp-card">${head}${body}</div>`;
  box.querySelectorAll("[data-cmpmode]").forEach((b) => b.onclick = () => { u.mode = b.dataset.cmpmode; perfCompareDraw(); });
  const run = box.querySelector("[data-cmprun]"); if (run) run.onclick = async () => { if (await perfRun()) refresh(); };
  box.querySelectorAll("[data-cmpi]").forEach((b) => b.onchange = () => {
    const id = b.dataset.cmpi;
    if (b.checked) { if (u.ids.length >= 4) { b.checked = false; toast("Up to four cases at a time", "warn"); return; } u.ids.push(id); }
    else u.ids = u.ids.filter((x) => x !== id);
    perfCompareDraw();
  });
  box.querySelectorAll("[data-cmpx]").forEach((b) => b.onclick = () => { u.x = b.dataset.cmpx; perfCompareDraw(); });
  const rs = $("cmpRev"); if (rs) rs.onchange = () => { u.rev = rs.value || null; u.revRes = null; perfCompareDraw(); };
  const rb = box.querySelector("[data-cmprev]");
  if (rb) rb.onclick = async () => {
    if (!revPath()) { toast("Save the project first: the revisions are stored next to its file", "warn"); return; }
    const r = await job(`Comparing with revision ${u.rev}…`, "/api/perf/compare_revision", { project: S.project, path: revPath(), code: u.rev }, { quiet: true });
    if (r) { u.revRes = r; perfCompareDraw(); }
  };
  if (u.mode === "cases" && $("cmpPlots")) perfComparePlots();
  if (u.mode === "ext") extDraw();                    // REQ-PERF-095
}

async function perfComparePlots() {
  const u = S.ui.cmp, ids = u.ids.slice();
  for (const id of ids) {
    if (u.det[id]) continue;
    try { u.det[id] = (await api("/api/perf/case", { project: S.project, id })).detail; }
    catch (e) { const b = $("cmpPlots"); if (b) b.innerHTML = `<div class="banner error">${esc(id)}: ${esc(e.message)}</div>`; return; }
  }
  const box = $("cmpPlots");
  if (!box || S.ui.cmp !== u || u.ids.join() !== ids.join()) return;
  const col = plotSeries();
  const lab = (k) => (u.det[ids[0]].labels[k] || { label: k, unit: "" });
  const specs = CMP_PLOTS.map(([k, title]) => ({
    id: `cmp_${k}`, title: `${title} · ${ids.join(", ")}`, xlabel: `${lab(u.x).label} (${lab(u.x).unit})`, ylabel: `${lab(k).label} (${lab(k).unit})`, height: 260,
    series: ids.map((id, i) => ({ name: id, x: u.det[id].series[u.x], y: u.det[id].series[k], color: col[i % col.length] })),
  }));
  box.innerHTML = specs.map((sp) => `<div class="fig"><div class="fig-head"><span>${esc(sp.title.split(" · ")[0])}</span></div>${iplotHtml(sp)}</div>`).join("");
  specs.forEach((sp) => iplotDraw(sp.id));
}

function perfCompareRevHtml(r) {
  const byCase = {};
  for (const x of r.rows) (byCase[x.case] = byCase[x.case] || []).push(x);
  const v = (x, val) => val == null ? "—" : x.unit === "s" ? mmss(val) : fmt(val, x.unit === "A" ? 0 : x.unit ? 1 : 0);
  const d = (x) => x.diff == null ? "" : Math.abs(x.diff) < 1e-9 ? '<span class="muted">=</span>'
    : `<span class="cmp-d">${x.diff > 0 ? "+" : "−"}${x.unit === "s" ? mmss(Math.abs(x.diff)) : fmt(Math.abs(x.diff), x.unit === "A" ? 0 : 1)}${x.diff_pct != null ? ` · ${x.diff_pct > 0 ? "+" : ""}${fmt(x.diff_pct, 1)} %` : ""}</span>`;
  const labels = r.rows.length ? [...new Set(r.rows.map((x) => x.key))].map((k) => r.rows.find((x) => x.key === k)) : [];
  const list = r.changes.map((g) => `<li><b>${esc(g.group)}</b>${g.items.length ? `<ul>${g.items.map((i) => `<li>${esc(i)}</li>`).join("")}</ul>` : ""}</li>`).join("");
  return `${r.cases.length ? `<div class="table-wrap"><table class="table cmp-table"><thead><tr><th>Case</th>${labels.map((x) => `<th class="num">${esc(x.label)}${x.unit && x.unit !== "s" ? ` (${esc(x.unit)})` : ""}<br><span class="muted">${esc(r.code)} → now</span></th>`).join("")}</tr></thead><tbody>
      ${r.cases.map((cid) => `<tr><td class="nowrap"><b>${esc(cid)}</b></td>${labels.map((l) => { const x = byCase[cid].find((y) => y.key === l.key); return `<td class="num">${v(x, x.then)} → ${v(x, x.now)}<br>${d(x)}</td>`; }).join("")}</tr>`).join("")}
    </tbody></table></div>` : `<p class="hint" style="padding:0 14px">No case of revision ${esc(r.code)} exists now.</p>`}
    ${r.only_then.length ? `<p class="hint" style="padding:0 14px">Only in ${esc(r.code)}: ${esc(r.only_then.join(", "))}.</p>` : ""}
    <div class="card-body"><div class="label">What changed in the data since ${esc(r.code)}</div>${list ? `<ul class="rev-changes">${list}</ul>` : '<p class="hint">Nothing: same data.</p>'}</div>`;
}
