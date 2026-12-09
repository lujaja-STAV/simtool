/* ================================================================== Thermal validation (REQ-THERM-001…037)
   Traction motor for now (REQ-THERM-037: later traction batteries and converters). The model of each motor and its
   temperature limits are defined only in its form in the power architecture (REQ-THERM-035, 036): here they are shown
   read-only with the check of the loss data, and the thermal runs of every Performance case or of an external
   time–speed–torque profile are set up; the hidden advanced settings of the thermal network stay here. */
const TH = () => S.project.thermal || (S.project.thermal = {});
const TH_PARAMS = [
  ["Thermal capacities (J/K)", [["C_WS", "Stator copper in slots"], ["C_WE", "End windings"], ["C_TT", "Stator teeth"], ["C_TY", "Stator yoke"], ["C_TF", "Frame and end shields"], ["C_RB", "Rotor bars"], ["C_RR", "Short-circuit rings"], ["C_RC", "Rotor core and shaft"]]],
  ["Conduction (W/K)", [["G_WSE", "Slot copper ↔ end windings"], ["G_WST", "Slot copper ↔ teeth"], ["G_TTY", "Teeth ↔ yoke"], ["G_TYF", "Yoke ↔ frame"], ["G_RBR", "Bars ↔ rings"], ["G_RBC", "Bars ↔ rotor core"], ["G_RCF", "Rotor core ↔ frame"]]],
  ["Convection G0 + G1·u (W/K), u = (|n|/n_max)^U_EXP", [["G_YE0", "Yoke ↔ outer air: G0"], ["G_YE1", "Yoke ↔ outer air: G1"], ["G_FE0", "Frame ↔ outer air: G0"], ["G_FE1", "Frame ↔ outer air: G1"], ["G_FI0", "Frame ↔ inner air: G0"], ["G_FI1", "Frame ↔ inner air: G1"], ["G_WI0", "End windings ↔ inner air: G0"], ["G_WI1", "End windings ↔ inner air: G1"], ["G_RI0", "Rings ↔ inner air: G0"], ["G_RI1", "Rings ↔ inner air: G1"], ["G_CI0", "Rotor core ↔ inner air: G0"], ["G_CI1", "Rotor core ↔ inner air: G1"], ["G_AG0", "Air gap (rotor core ↔ teeth): G0"], ["G_AG1", "Air gap: G1"], ["G_IE0", "Inner air ↔ outer air: G0"], ["G_IE1", "Inner air ↔ outer air: G1"]]],
  ["Ventilation and speed", [["n_max", "n_max (rpm): speed normalisation"], ["U_EXP", "Exponent U_EXP of the convection"], ["W0", "Ventilation W0 (W/K)"], ["W1", "Ventilation W1 (W/K at n_max)"]]],
  ["Split of the losses (p.u.)", [["PHI", "Stator copper: in the slots"], ["KB", "Rotor copper: in the bars"], ["K_HR", "Harmonic losses: in the rotor bars"], ["K_FT", "Iron losses: in the teeth"], ["K_FI", "Friction: to the inner air"], ["KSAT", "Overload factor of the harmonic losses"]]],
  ["Initial temperatures (p.u.)", [["L_T", "Teeth between yoke and slot copper"], ["L_F", "Frame below the yoke"], ["L_C", "Rotor core between yoke and rotor"], ["L_E", "End windings between yoke and slot copper"], ["L_R", "Rings between rotor core and bars"]]],
];
const TH_MOTOR = [["ZP", "Pole pairs", ""], ["RS_150", "Stator resistance at 150 °C", "Ω"], ["RR_150", "Rotor resistance at 150 °C", "Ω"], ["TC_CU", "Copper coefficient", "1/K"], ["LH", "Magnetising inductance", "H"], ["LSIG_R", "Rotor leakage inductance", "H"],
  ["PSIH_REF", "Reference flux", "V·s"], ["PSIH_WP", "Flux at the working point", "V·s"], ["F_REF", "Base frequency", "Hz"], ["I_WP", "Current of the working point", "A"], ["U_TRAC", "Voltage of traction", "V"],
  ["P_FEC", "Iron losses, constant part", "W"], ["P_FEE", "Iron losses, flux part", "W"], ["P_FRIC0", "Friction and windage", "W"], ["N_REF", "Reference speed", "rpm"], ["P_ADD", "Additional losses", "W/W"]];

async function thInfo(motor) {
  try { return await api("/api/thermal/info", { project: S.project, motor: motor || S.ui.thMotor || null }); } catch (e) { toast(e.message, true); return null; }
}
const thNode = (id) => S.project.architecture.nodes.find((n) => n.id === id);
function thNoMotor(box) {
  box.innerHTML = emptyState("No traction motor", "Draw the power architecture with its traction motors first.", '<button type="button" class="btn primary" data-route="arch">Power architecture</button>');
}

/* ---------------------------------------------------------------- motor data (REQ-THERM-004, 017, VEH-035) */
page("thermal.motor", {
  render(el) {
    if (thFam() === "battery") return tbDataRender(el);       // REQ-THERM-044: same tabs for every family
    el.innerHTML = pageHead("Thermal: component data", "The model of every traction motor as defined in the power architecture (read-only) and the check of its loss data",
      `<button type="button" class="btn" id="tmArchTop">Edit in the power architecture</button>`) + thFamilyBar() + '<div id="tmBox"><p class="empty">Reading…</p></div>';
    thInfo().then((info) => {
      const box = $("tmBox");
      if (!box || !info) return;
      if (!info.motors.length) { thNoMotor(box); $("tmArchTop").disabled = true; return; }
      const m = info.motor;
      S.ui.thMotor = m.id;
      const ok = !m.problems.length;
      const c = m.params;
      box.innerHTML = `<div class="grid-side"><div class="stack">
          <div class="card"><div class="card-head primary"><span class="card-title">Motor thermal model</span>${helpBtn("The model of every traction motor (thermal network, motor data and harmonic curves) is chosen, loaded and exported in its component form in the power architecture, never here (REQ-THERM-035). This page uses it to run the thermal simulations.")}</div><div class="form">
            <div class="kv"><span>Model of this motor</span><b>${m.model ? esc(m.model) : '<span class="muted">no model: generic data</span>'}</b></div>
            <div class="row"><button type="button" class="btn small" id="tmArch">Edit in the power architecture</button></div>
            <p class="hint">The model is defined in the form of the motor in Vehicle → Power architecture («Load .simmot model» or the library of this computer).</p></div></div>
          <div class="card"><div class="card-head"><span class="card-title">Motor</span></div><div class="form">
            <label class="field"><span>Component</span><select id="tmSel">${info.motors.map((x) => `<option value="${esc(x.id)}" ${x.id === m.id ? "selected" : ""}>${esc(x.name)}${x.has_data ? " · data" : ""}</option>`).join("")}</select></label>
            <div class="kv"><span>Loss data</span><b>${ok ? (m.own_data ? "of the motor component" : "defaults") : '<span class="bad-text">incomplete</span>'}</b></div>
            ${m.source ? `<div class="kv"><span>From</span><b>${esc(m.source)}</b></div>` : ""}
            ${m.problems.length ? `<div class="banner error">${esc(m.problems.join("; "))}</div>` : ""}
            <div class="kv"><span>Pulse patterns</span><b>${esc(m.patterns.join(", ") || "—")}</b></div>
            ${m.same.length ? `<div class="kv"><span>Other motors with the same data</span><b>${m.same.length}</b></div>` : ""}</div></div>
          <div class="card"><div class="card-head"><span class="card-title">Temperature limits</span>${helpBtn("Maximum admissible temperatures of this motor, entered in its form in the power architecture (REQ-THERM-036). Every maximum of the simulations is checked against them: values above in red in the tables and the report, limits as dashed lines in the plots.")}</div>
            <div class="form">${[["winding", "Winding"], ["rotor_avg", "Rotor"], ["yoke_avg", "Stator yoke"], ["outlet_air", "Outlet air"]].map(([k, l]) =>
              `<div class="kv"><span>${esc(l)}</span><b>${(m.temp_limits || {})[k] != null ? `${esc(String(m.temp_limits[k]))} °C` : '<span class="muted">no limit</span>'}</b></div>`).join("")}</div></div>
          ${ok ? `<div class="card"><div class="card-head"><span class="card-title">Motor data</span>${helpBtn("Parameters of the loss model of the motor (field-oriented induction motor); the whole set is in the template.")}</div>
            <div class="table-wrap"><table class="table compact"><tbody>${TH_MOTOR.map(([k, l, u]) => `<tr><td>${esc(l)} <span class="muted mono">${esc(k)}</span></td><td class="num mono">${c[k] ?? "—"}</td><td class="muted">${esc(u)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
          <p class="hint"><button type="button" class="linkish" id="tmAdv">Advanced thermal-network settings…</button></p></div>
        <div class="stack">${ok ? `<div class="card"><div class="card-head primary"><span class="card-title">Check of the loss data</span><span class="muted">efficiency along the torque envelope, copper at 120 °C</span><span class="grow"></span>
            <select id="tmPat" aria-label="Pulse pattern">${m.patterns.map((p) => `<option ${p === S.ui.thPat ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></div>
            <div class="card-body" id="tmCheck"><p class="empty">Calculating…</p></div></div>`
          : emptyState("Incomplete loss data", "Load the model of the motor (.simmot) in its form in the power architecture.", '<button type="button" class="btn primary" data-route="arch">Power architecture</button>')}</div></div>`;
      $("tmSel").onchange = (ev) => { S.ui.thMotor = ev.target.value; refresh(); };
      $("tmAdv").onclick = async () => {
        const v = await modal("Advanced thermal-network settings", `<p>The parameters of the thermal network come preconfigured for the motor and are normally not changed.
          Changing them changes every thermal result of this motor.</p><p class="hint">Defaults: ${esc(info.defaults_origin)}.</p>`, [["cancel", "Cancel", "ghost"], ["go", "Open the advanced settings", "primary"]]);
        if (v === "go") go("thermal.advanced");
      };
      $("tmArch").onclick = $("tmArchTop").onclick = () => {   // REQ-THERM-035/036: the motor is defined in the architecture
        go("arch");
        setTimeout(() => { const d = S.ui.diagram; if (d && d.node(m.id)) d.select({ kind: "node", id: m.id }); }, 50);
      };
      if ($("tmPat")) $("tmPat").onchange = (ev) => { S.ui.thPat = ev.target.value; thCheck(m.id); };
      if (ok) thCheck(m.id);
    });
  },
});

async function thCheck(id) {
  const box = $("tmCheck");
  if (!box) return;
  box.innerHTML = '<p class="empty">Calculating…</p>';
  let r;
  try { r = await api("/api/thermal/motor_check", { project: S.project, motor: id, pattern: ($("tmPat") || {}).value || null }); } catch (e) { box.innerHTML = `<div class="banner error">${esc(e.message)}</div>`; return; }
  if (!$("tmCheck")) return;
  box.innerHTML = figHtml(r.figure) + `<div class="table-wrap"><table class="table compact"><thead><tr><th>Mode</th><th class="num">Speed (rpm)</th><th class="num">Torque of the envelope (N·m)</th><th class="num">Stator current (A)</th><th class="num">Mechanical (kW)</th><th class="num">Losses (kW)</th><th class="num">Efficiency</th></tr></thead><tbody>
    ${r.envelope.map((x) => `<tr><td>${esc(x.mode)}</td><td class="num">${fmt(x.n, 0)}</td><td class="num">${fmt(x.T, 0)}</td><td class="num">${fmt(x.I1, 0)}</td><td class="num">${fmt(x.P_mech_kW, 1)}</td><td class="num">${fmt(x.P_loss_kW, 2)}</td><td class="num">${x.eta == null ? "—" : fmt(x.eta, 3)}</td></tr>`).join("")}</tbody></table></div>`;
}

/* ---------------------------------------------------------------- simulations (REQ-THERM-010, 011, 015, 020) */
page("thermal.run", {
  layout: "wide",
  render(el) {
    if (thFam() === "battery") return tbRunRender(el);       // REQ-THERM-044: same tabs for every family
    const t = TH();
    const c = S.cache["thermal.run"];
    el.innerHTML = pageHead("Thermal: simulations", "Every Performance case drives the thermal network of the traction motor",
      `<button type="button" class="btn" id="trXlsx">Export Excel</button><button type="button" class="btn primary" id="trRun" title="Shortcut: Ctrl+Enter">Run all cases</button>`) + thFamilyBar() + staleBanner("thermal.run", "Run again") +
      `<div class="th-top"><div class="card"><div class="card-head"><span class="card-title">Settings</span></div><div class="form" id="trForm"></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Per simulation</span>${helpBtn("Ambient (inlet air) temperature, braking voltage and pulse pattern of the motor converter for each case; empty: the defaults above.")}</div><div class="table-wrap" id="trCases"></div></div></div>
        <div class="stack" id="trOut">${c ? thRunHtml(c.data) : '<p class="empty">Run the cases to see the motor temperatures.</p>'}</div>`;
    thInfo().then((info) => {
      if (!info || !$("trForm")) return;
      const m = info.motor || {};
      const pats = m.patterns || [];
      $("trForm").innerHTML = `${info.motors.length ? `<label class="field"><span>Motor</span><select data-bind="thermal|motor"><option value="">first motor</option>${info.motors.map((x) => `<option value="${esc(x.id)}" ${x.id === t.motor ? "selected" : ""}>${esc(x.name)}${x.has_data ? "" : " (no data)"}</option>`).join("")}</select></label>` : ""}
        ${bound("thermal", "ambient_C", "Ambient temperature", "°C", { help: "Temperature of the inlet air; a case can have its own." })}
        ${bound("thermal", "pulse_pattern", "Pulse pattern", "", { options: [["", pats[0] ? `${pats[0]} (first)` : "—"], ...pats.map((p) => [p, p])], help: "Pulse pattern of the motor converter: the harmonic losses depend on it. A case can have its own." })}
        ${bound("thermal", "initial", "Start", "", { options: [["ambient", "cold, at the ambient"], ["given", "given winding, yoke and rotor"], ["nodes", "the eight nodes given"]] })}
        ${t.initial === "given" ? `${bound("thermal", "initial_C.winding", "Winding at the start", "°C")}${bound("thermal", "initial_C.yoke", "Yoke at the start", "°C")}${bound("thermal", "initial_C.rotor", "Rotor at the start", "°C", { help: "The other nodes are derived from these three." })}` : ""}
        ${t.initial === "nodes" ? ["WS", "WE", "TT", "TY", "TF", "RB", "RR", "RC"].map((k) => bound("thermal", "initial_nodes." + k, (info.nodes.labels[k] || k) + " at the start", "°C")).join("") : ""}
        ${bound("thermal", "u_brake_V", "Braking voltage", "V", { help: "AC voltage of the motor in braking (field weakening in braking). 0: the voltage of traction of the motor data (U_TRAC). A case can have its own." })}
        ${bound("thermal", "repeat", "Load cycle", "", { options: [["cycles", "repeated N times"], ["duration", "repeated for a duration"]] })}
        ${t.repeat === "duration" ? bound("thermal", "duration_h", "Duration", "h", { help: "Continuous operation: the cycle is repeated until this duration." }) : bound("thermal", "cycles", "Number of cycles", "")}
        ${bound("thermal", "step_s", "Integration step", "s", { help: "Integration step dt (default 2 s). The losses are computed every 0.25 s and averaged over the step; implicit Euler, stable for any step." })}
        ${m.problems && m.problems.length ? `<div class="banner error">${esc(m.problems.join("; "))} <button type="button" class="btn small" data-route="thermal.motor">Motor data</button></div>` : ""}`;
      const cs = info.cases;
      const iniSel = (id, o) => `<select data-thc="${esc(id)}|initial"><option value="">default</option>${[["ambient", "cold"], ["given", "given W·Y·R"], ["nodes", "8 nodes"]].map(([v, l]) => `<option value="${v}" ${o.initial === v ? "selected" : ""}>${l}</option>`).join("")}</select>
          ${o.initial === "given" ? ["winding", "yoke", "rotor"].map((k) => `<input type="text" class="num" style="width:46px" data-thci="${esc(id)}|initial_C|${k}" value="${esc((o.initial_C || {})[k] ?? "")}" placeholder="${k[0].toUpperCase()}" title="${k} at the start (°C)">`).join("") : ""}
          ${o.initial === "nodes" ? `<input type="text" style="width:170px" data-thcn="${esc(id)}" value="${esc(["WS", "WE", "TT", "TY", "TF", "RB", "RR", "RC"].map((k) => (o.initial_nodes || {})[k] ?? "").join(", ").replace(/^(, )+$/, ""))}" placeholder="WS, WE, TT, TY, TF, RB, RR, RC" title="Start temperatures of the 8 nodes (°C), in this order">` : ""}`;
      $("trCases").innerHTML = cs.length ? `<table class="table edit compact"><thead><tr><th>Case</th><th class="num">Ambient (°C)</th><th class="num">Braking V</th><th>Pulse pattern</th><th>Repetition ${helpBtn("Repetition of the load cycle of each case: set in Performance → Simulation cases (group «Thermal»); default: the setting above.")}</th><th>Initial state ${helpBtn("Start temperatures of this case: cold (every node at the ambient of the case), given winding, yoke and rotor (the other nodes derived), or the 8 nodes given. Default: the setting above.")}</th></tr></thead><tbody>${cs.map((x) => {
        const o = (t.cases || {})[x.id] || {};
        return `<tr><td title="${esc(x.name || "")}"><b>${esc(x.id)}</b> <span class="muted">${esc((x.name || "").slice(0, 22))}</span></td><td class="num"><input type="text" class="num" data-thc="${esc(x.id)}|ambient_C" value="${esc(o.ambient_C ?? "")}" placeholder="${esc(t.ambient_C ?? 25)}"></td>
          <td class="num"><input type="text" class="num" data-thc="${esc(x.id)}|u_brake_V" value="${esc(o.u_brake_V ?? "")}" placeholder="${esc(t.u_brake_V || "U_TRAC")}"></td>
          <td><select data-thc="${esc(x.id)}|pulse_pattern"><option value="">default</option>${pats.map((p) => `<option ${p === o.pulse_pattern ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></td>
          <td>${routeRepText(x)}</td><td class="nowrap">${iniSel(x.id, o)}</td></tr>`; }).join("")}</tbody></table>` : '<p class="hint card-body">No cases: define them in Performance → Cases.</p>';
      $("trCases").querySelectorAll("[data-thc]").forEach((i) => i.onchange = () => {
        const [id, k] = i.dataset.thc.split("|");
        t.cases = t.cases || {};
        const o = t.cases[id] = { ...(t.cases[id] || {}) };
        if (i.value === "") delete o[k]; else o[k] = !["pulse_pattern", "repeat", "initial"].includes(k) ? Number(i.value.replace(",", ".")) : i.value;
        if (!Object.keys(o).length) delete t.cases[id];
        markDirty("thermal");
        if (k === "repeat" || k === "initial") refresh();
      });
      $("trCases").querySelectorAll("[data-thci]").forEach((i) => i.onchange = () => {     // given W·Y·R of a case
        const [id, grp, k] = i.dataset.thci.split("|");
        const o = t.cases[id] = { ...(t.cases[id] || {}) }, g = o[grp] = { ...(o[grp] || {}) };
        if (i.value.trim() === "") delete g[k]; else g[k] = Number(i.value.replace(",", "."));
        markDirty("thermal");
      });
      $("trCases").querySelectorAll("[data-thcn]").forEach((i) => i.onchange = () => {     // the 8 nodes of a case
        const id = i.dataset.thcn, o = t.cases[id] = { ...(t.cases[id] || {}) };
        const v = i.value.split(/[,;\s]+/).filter((x) => x !== "");
        o.initial_nodes = Object.fromEntries(["WS", "WE", "TT", "TY", "TF", "RB", "RR", "RC"].map((k, j) => [k, v[j]]).filter(([, x]) => x !== undefined).map(([k, x]) => [k, Number(x.replace(",", "."))]));
        markDirty("thermal");
      });
    });
    ON_BIND.thermal = (path) => { if (["initial", "repeat"].includes(path)) refresh(); };
    const run = async (focus) => {
      const rev = S.rev, here = S.route;
      const r = await job("Running the cases and the motor thermal network…", "/api/thermal/run", { project: S.project, focus }, { route: here });
      if (r) { S.cache["thermal.run"] = { data: r, stale: S.rev !== rev || !!r.cancelled }; if (S.route === here) refresh(); }
    };
    $("trRun").onclick = () => run(null);
    $("trXlsx").onclick = async () => { const b = await job("Writing the Excel…", "/api/thermal/export", { project: S.project }); if (b) download(b, "thermal_validation.xlsx"); };
    el.addEventListener("click", async (ev) => {
      if (ev.target.dataset.recalc === "thermal.run") return run(c && c.data.detail ? c.data.detail.id : null);
      const row = ev.target.closest("[data-thcase]");
      if (!row) return;
      const r = await job("Running the case…", "/api/thermal/run", { project: S.project, ids: [row.dataset.thcase], focus: row.dataset.thcase });
      if (r && S.cache["thermal.run"]) { S.cache["thermal.run"].data.detail = r.detail; if ($("trOut")) { $("trOut").innerHTML = thRunHtml(S.cache["thermal.run"].data); thMountPlots(); } }
    });
    if (c) thMountPlots();
  },
});

function thRunHtml(d) {
  const cs = d.cases, L = d.limits || {};
  const sel = d.detail ? d.detail.id : null;
  const cell = (x, k, b) => { const v = x[k + "_max_C"], over = (x.over || []).includes(k); return `<td class="num${over ? " bad-text" : ""}" ${over ? `title="Above the limit of ${L[k]} °C"` : ""}>${b || over ? "<b>" : ""}${fmt(v, 1)}${b || over ? "</b>" : ""}</td>`; };
  const lim = (k) => `<td class="num muted">${L[k] !== undefined ? fmt(L[k], 0) : "—"}</td>`;
  return `<div class="card"><div class="card-head primary"><span class="card-title">Maximum temperatures</span><span class="muted">click a case for its curves</span></div>
    ${d.limits_check ? `<div class="card-body"><p class="${cs.some((x) => (x.over || []).length) ? "bad-text" : "good-text"}" style="margin:0">${esc(d.limits_check)}</p></div>` : ""}
    <div class="table-wrap"><table class="table"><thead><tr><th>Case</th><th>Mode</th><th>Pattern</th><th class="num">Ambient (°C)</th><th>Repetition</th><th>Initial state</th><th class="num">Winding (°C)</th><th class="num">Rotor (°C)</th><th class="num">Yoke (°C)</th><th class="num">Outlet air (°C)</th><th class="num">Mean losses (kW)</th></tr></thead><tbody>
    ${Object.keys(L).length ? `<tr><td><b>Limit</b></td><td colspan="5" class="muted">stored with the motor (Motor data)</td>${lim("winding")}${lim("rotor_avg")}${lim("yoke_avg")}${lim("outlet_air")}<td></td></tr>` : ""}
    ${cs.map((x) => x.error ? `<tr><td><b>${esc(x.id)}</b></td><td colspan="10" class="bad-text">${esc(x.error)}</td></tr>`
      : `<tr class="click ${x.id === sel ? "sel" : ""}" data-thcase="${esc(x.id)}"><td><b>${esc(x.id)}</b> <span class="muted">${esc(x.name || "")}</span></td><td>${esc(x.mode || "")}</td><td>${esc(x.pattern || "—")}</td><td class="num">${fmt(x.ambient_C, 1)}</td>
        <td>${esc(x.repeat || "")}</td><td>${esc(x.initial || "")}</td>
        ${cell(x, "winding", true)}${cell(x, "rotor_avg")}${cell(x, "yoke_avg")}${cell(x, "outlet_air")}<td class="num">${fmt(x.P_mean_kW, 2)}</td></tr>
        ${x.limited_share > 0.001 ? `<tr><td></td><td colspan="10" class="hint">${fmt(100 * x.limited_share, 1)} % of the points asked for more torque than the loss data can give (reduced).</td></tr>` : ""}`).join("")}</tbody></table></div></div>
    ${d.detail ? thDetailHtml(d.detail, L) : ""}`;
}

function thDetailHtml(d, lim = {}) {
  const s = d.series, L = d.labels, pal = plotSeries();
  const t0 = s.t_min[0], t1 = s.t_min[s.t_min.length - 1];
  const limLines = Object.keys(s.results).map((k, i) => lim[k] === undefined ? null : ({ name: `${L[k]} limit`, x: [t0, t1], y: [lim[k], lim[k]], color: pal[i % pal.length], dash: "6 4", width: 1.2 })).filter(Boolean);
  S.ui.thSpecs = [
    { id: "thres", series: [...Object.keys(s.results).map((k, i) => ({ name: L[k], x: s.t_min, y: s.results[k], color: pal[i % pal.length], width: 1.8 })), ...limLines], xlabel: "Time (min)", ylabel: "Temperature (°C)", legend: true, height: 320 },
    { id: "thnodes", series: d.nodes.map((k, i) => ({ name: L[k], x: s.t_min, y: s.nodes[k], color: pal[i % pal.length], dash: i >= pal.length ? "6 4" : null, width: 1.3 })), xlabel: "Time (min)", ylabel: "Temperature (°C)", legend: true, height: 320 },
    { id: "thloss", series: Object.entries({ P_cu1: "Stator copper", P_cu2: "Rotor copper", P_fe: "Iron", P_h: "Harmonic", P_add: "Additional", P_fw: "Friction and windage" }).map(([k, lab], i) => ({ name: lab, x: s.t_loss_min, y: s.losses[k], color: pal[i % pal.length], width: 1.2 })), xlabel: "Time (min)", ylabel: "Losses of one motor (kW)", legend: true, height: 260, zeroY: true },
    { id: "thload", series: [{ name: "Torque (N·m)", x: s.t_loss_min, y: s.torque, color: pal[0], width: 1.2 }, { name: "Speed (rpm)", x: s.t_loss_min, y: s.speed, color: pal[1], width: 1.2 }], xlabel: "Time (min)", ylabel: "Torque (N·m) · speed (rpm)", legend: true, height: 240 },
  ];
  const sm = d.summary;
  return `<div class="card"><div class="card-head primary"><span class="card-title">${esc(sm.name || d.id)} · ${esc(sm.motor)}</span><span class="muted">${esc(sm.pattern || "—")} · ambient ${fmt(sm.ambient_C, 1)} °C · ${esc(sm.repeat || `${sm.cycles} cycles`)} · ${esc(sm.initial || "")} · ${fmt(sm.duration_s / 60, 1)} min</span></div>
      <div class="card-body"><h3 class="sub">Result temperatures</h3>${iplotHtml(S.ui.thSpecs[0])}</div></div>
    <div class="card"><div class="card-head"><span class="card-title">Every node</span></div><div class="card-body">${iplotHtml(S.ui.thSpecs[1])}
      <div class="table-wrap"><table class="table compact"><thead><tr><th>Node</th><th class="num">Maximum (°C)</th><th class="num">At (min)</th><th class="num">End (°C)</th></tr></thead><tbody>
      ${d.max.map((x) => `<tr><td>${esc(x.label)}</td><td class="num">${fmt(x.max_C, 1)}</td><td class="num">${fmt(x.t_s / 60, 1)}</td><td class="num">${fmt(x.end_C, 1)}</td></tr>`).join("")}</tbody></table></div></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Losses and load of one motor</span><span class="muted">energy: ${Object.entries(d.E_loss_kWh).map(([k, v]) => `${k.replace("P_", "")} ${fmt(v, 2)}`).join(" · ")} kWh</span></div>
      <div class="card-body">${iplotHtml(S.ui.thSpecs[2])}${iplotHtml(S.ui.thSpecs[3])}</div></div>
    ${d.cycle_ends.length > 1 ? `<div class="card"><div class="card-head"><span class="card-title">End of every cycle</span></div><div class="table-wrap"><table class="table compact"><thead><tr><th class="num">Cycle</th><th class="num">Winding (°C)</th><th class="num">Rotor (°C)</th><th class="num">Yoke (°C)</th><th class="num">Outlet air (°C)</th></tr></thead><tbody>
      ${d.cycle_ends.map((e) => `<tr><td class="num">${e.cycle}</td><td class="num">${fmt(e.winding, 1)}</td><td class="num">${fmt(e.rotor_avg, 1)}</td><td class="num">${fmt(e.yoke_avg, 1)}</td><td class="num">${fmt(e.outlet_air, 1)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}`;
}
function thMountPlots() { (S.ui.thSpecs || []).forEach((sp) => { if ($("ip_" + sp.id)) iplotMount(sp.id); }); }

/* ---------------------------------------------------------------- external profile (REQ-THERM-019) */
page("thermal.profile", {
  layout: "wide",
  render(el) {
    if (thFam() === "battery") return tbProfileRender(el);       // REQ-THERM-044: same tabs for every family
    const o = S.ui.thProf || (S.ui.thProf = { ambient_C: "", pulse_pattern: "" });
    const c = S.cache["thermal.profile"];
    el.innerHTML = pageHead("Thermal: external profile", "Time, speed and torque of one motor from another program",
      `<button type="button" class="btn" id="tpTpl">Download the template</button><button type="button" class="btn primary" id="tpRun">Run a profile…</button>`) + thFamilyBar() +
      `<div class="grid-side"><div class="card"><div class="card-head"><span class="card-title">Profile</span></div><div class="form">
        <p class="hint">Excel with the columns <b>time_s</b>, <b>speed_rpm</b> and <b>torque_Nm</b> (+ traction, − braking) of one motor; optional <b>ambient_C</b>. The settings of Simulations (start, cycles, step) apply.</p>
        <label class="field"><span>Ambient <em>°C</em></span><input type="text" id="tpAmb" value="${esc(o.ambient_C)}" placeholder="${esc(TH().ambient_C ?? 25)}"></label>
        <label class="field"><span>Pulse pattern</span><input type="text" id="tpPat" value="${esc(o.pulse_pattern)}" placeholder="default"></label>
        ${c ? `<div class="kv"><span>Last file</span><b>${esc(c.data.id)} · ${c.data.points} rows</b></div>` : ""}</div></div>
      <div class="stack" id="tpOut">${c ? thDetailHtml(c.data) : '<p class="empty">Run a profile to see the motor temperatures.</p>'}</div></div>`;
    $("tpAmb").onchange = (ev) => { o.ambient_C = ev.target.value; };
    $("tpPat").onchange = (ev) => { o.pulse_pattern = ev.target.value; };
    $("tpTpl").onclick = async () => { const b = await busy("Writing the template…", () => api("/api/thermal/profile_template", { project: S.project })); if (b) download(b, "thermal_load_profile.xlsx"); };
    $("tpRun").onclick = async () => {
      const f = await pickFile(".xlsx", true);
      if (!f) return;
      const opts = {};
      if (o.ambient_C !== "") opts.ambient_C = Number(String(o.ambient_C).replace(",", "."));
      if (o.pulse_pattern) opts.pulse_pattern = o.pulse_pattern;
      const r = await job("Running the motor thermal network…", "/api/thermal/profile_run", { project: S.project, name: f.name, data: f.data, opts });
      if (r) { S.cache["thermal.profile"] = { data: r, stale: false }; refresh(); }
    };
    if (c) thMountPlots();
  },
});

/* ---------------------------------------------------------------- advanced settings (REQ-THERM-018, 021) */
page("thermal.advanced", {
  render(el) {
    el.innerHTML = pageHead("Thermal: advanced settings", "Parameters of the thermal network of the motor") + '<div id="taBox"><p class="empty">Reading…</p></div>';
    thInfo().then((info) => {
      const box = $("taBox");
      if (!box || !info) return;
      if (!info.motors.length) return thNoMotor(box);
      const m = info.motor;
      const node = thNode(m.id);
      const ov = node.params.thermal_network = node.params.thermal_network || {};
      const n = Object.keys(ov).length;
      box.innerHTML = `<div class="banner error">These parameters come preconfigured and are normally not changed: they change every thermal result of ${esc(m.name)}. Defaults: ${esc(info.defaults_origin)}.</div>
        <div class="row"><b>${esc(m.name)}</b><span class="muted">${n} parameter${n === 1 ? "" : "s"} changed</span><span class="grow"></span><button type="button" class="btn small danger" id="taReset" ${n ? "" : "disabled"}>Restore defaults</button><button type="button" class="btn small" data-route="thermal.motor">Back to motor data</button></div>
        <div class="grid-2">${TH_PARAMS.map(([title, ps]) => `<div class="card"><div class="card-head"><span class="card-title">${esc(title)}</span></div>
          <div class="table-wrap"><table class="table edit compact"><thead><tr><th>Parameter</th><th class="num">Default</th><th class="num">Value</th></tr></thead><tbody>
          ${ps.map(([k, lab]) => `<tr class="${k in ov ? "warnrow" : ""}"><td>${esc(lab)} <span class="muted mono">${esc(k)}</span></td><td class="num mono">${esc(info.defaults[k])}</td>
            <td class="num"><input type="text" class="num" data-ta="${esc(k)}" value="${esc(ov[k] ?? "")}" placeholder="${esc(info.defaults[k])}"></td></tr>`).join("")}</tbody></table></div></div>`).join("")}</div>`;
      box.querySelectorAll("[data-ta]").forEach((i) => i.onchange = () => {
        const k = i.dataset.ta, v = i.value.trim().replace(",", ".");
        if (v === "") delete ov[k];
        else if (!Number.isFinite(Number(v))) { toast(`${k}: «${i.value}» is not a number`, true); return; }
        else ov[k] = Number(v);
        markDirty("thermal");
        refresh();
      });
      $("taReset").onclick = () => { if (confirm("Restore every parameter of the thermal network to its default?")) { node.params.thermal_network = {}; markDirty("thermal"); refresh(); } };
    });
  },
});

/* Repetition of a case: set in Performance → Simulation cases (REQ-PERF-057), read-only here. */
function routeRepText(c) {
  const full = perfCases().find((x) => x.id === c.id) || c, old = (TH().cases || {})[c.id] || {};
  const rep = full.thermal_repeat || old.repeat || "";
  const n = full.thermal_repeat ? full.thermal_cycles : old.cycles, h = full.thermal_repeat ? full.thermal_duration_h : old.duration_h;
  const txt = rep === "once" ? "one time" : rep === "cycles" ? `${n || TH().cycles || 1} cycles` : rep === "duration" ? `up to ${h || TH().duration_h || 1} h` : "default";
  return `<a href="#" data-route="perf.cases" title="Set in Performance → Simulation cases" class="${rep ? "" : "muted"}">${txt}</a>`;
}

/* ---------------------------------------------------------------- family switch (REQ-THERM-037, REQ-THERM-044)
   One set of tabs for every family: each tab has the switch Traction motor · Traction battery at the top and the same
   layout for both. The battery (model, size, ESC, cooling, limits) is defined only in its form in the power
   architecture (REQ-THERM-038). */
const thFam = () => S.ui.thFam || "motor";
function thFamilyBar() {
  return `<div class="row" style="margin:-4px 0 12px"><div class="seg" role="tablist" aria-label="Component family">${[["motor", "Traction motor"], ["battery", "Traction battery"]].map(([k, l]) =>
    `<button type="button" role="tab" aria-selected="${thFam() === k}" data-thfam="${k}" class="${thFam() === k ? "on" : ""}">${l}</button>`).join("")}</div></div>`;
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-thfam]");
  if (!b || b.dataset.thfam === thFam()) return;
  S.ui.thFam = b.dataset.thfam;
  refresh();
});
/* older links to the separate battery page open the battery family */
page("thermal.battery", { render() { S.ui.thFam = "battery"; setTimeout(() => go("thermal.run"), 0); } });

async function tbInfo() {
  try { return await api("/api/thermal/battery_info", { project: S.project }); } catch (e) { toast(e.message, "error"); return null; }
}
function tbPick(info) {
  const sel = S.ui.tbBattery && info.batteries.some((b) => b.id === S.ui.tbBattery) ? S.ui.tbBattery : info.batteries[0].id;
  S.ui.tbBattery = sel;
  return info.batteries.find((x) => x.id === sel);
}
function tbNoBattery(box) {
  box.innerHTML = emptyState("No traction battery", "Put a traction battery with its ESC in the power architecture first.", '<button type="button" class="btn primary" data-route="arch">Power architecture</button>');
}
const tbSelect = (info, b) => info.batteries.length > 1 ? `<label class="field"><span>Component</span><select data-tbsel>${info.batteries.map((x) => `<option value="${esc(x.id)}" ${x.id === b.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>` : `<div class="kv"><span>Component</span><b>${esc(b.name)}</b></div>`;
function tbBindCommon(box, b) {
  box.querySelectorAll("[data-tbsel]").forEach((x) => x.onchange = (ev) => { S.ui.tbBattery = ev.target.value; delete S.cache["thermal.battery"]; refresh(); });
  box.querySelectorAll("[data-tbarch]").forEach((x) => x.onclick = () => { go("arch"); setTimeout(() => { const d = S.ui.diagram; if (d && d.node(b.id)) d.select({ kind: "node", id: b.id }); }, 50); });
}

/* ---------------------------------------------------------------- battery: component data */
function tbDataRender(el) {
  el.innerHTML = pageHead("Thermal: component data", "The model of every traction battery as defined in the power architecture (read-only) and its thermal data",
    `<button type="button" class="btn" data-tbarch>Edit in the power architecture</button>`) + thFamilyBar() + '<div id="tbBox"><p class="empty">Reading…</p></div>';
  tbInfo().then((info) => {
    const box = $("tbBox");
    if (!box || !info) return;
    if (!info.batteries.length) return tbNoBattery(box);
    const b = tbPick(info), L = b.limits || {}, th = b.thermal || {};
    const kv = (k, v) => `<div class="kv"><span>${esc(k)}</span><b>${v}</b></div>`;
    box.innerHTML = `<div class="grid-side"><div class="stack">
        <div class="card"><div class="card-head primary"><span class="card-title">Battery thermal model</span>${helpBtn("The model of every traction battery (cell, thermal node, cooling data of the file) is loaded and chosen in its component form in the power architecture, never here (REQ-THERM-038). This page uses it to run the thermal simulations.")}</div><div class="form">
          ${kv("Model of this battery", b.model ? esc(b.model) + (b.state ? ` · ${esc(b.state)}` : "") : '<span class="bad-text">no model</span>')}
          <div class="row"><button type="button" class="btn small" data-tbarch>Edit in the power architecture</button></div>
          <p class="hint">The model is defined in the form of the battery in Vehicle → Power architecture («Load .simbat model» or the library of this computer).</p></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Battery</span></div><div class="form">
          ${tbSelect(info, b)}
          ${b.size ? kv("Size", `${fmt(b.size.U_nom_V, 0)} V · ${fmt(b.size.E_total_kWh, 1)} kWh`) : ""}
          ${b.esc ? kv("ESC", esc(b.esc)) : ""}
          ${b.cooling ? kv("Cooling", esc(b.cooling)) : ""}
          ${b.T0_C != null ? kv("Start", `cell ${fmt(b.T0_C, 1)} °C · SOC ${fmt(b.soc0_pct, 0)} % · ambient ${fmt(b.T_amb_C, 1)} °C`) : ""}
          ${b.problems.length ? `<div class="banner error">${esc(b.problems.join("; "))}</div>` : ""}</div></div>
        <div class="card"><div class="card-head"><span class="card-title">Temperature limits</span>${helpBtn("Maximum admissible temperatures of this battery, entered in its form in the power architecture, section «Temperature limits» (REQ-THERM-041). Without a cell limit, the upper bound of the validated range of the model is used.")}</div><div class="form">
          ${kv("Cell", L.cell != null ? `${fmt(L.cell, 1)} °C <span class="muted">(${esc(L.cell_origin || "")})</span>` : '<span class="muted">no limit</span>')}
          ${kv("Coolant", L.coolant != null ? `${fmt(L.coolant, 1)} °C` : '<span class="muted">no limit</span>')}</div></div></div>
      <div class="stack"><div class="card"><div class="card-head primary"><span class="card-title">Thermal data of the model</span><span class="muted">cell node and cooling (Appendix A of the vehicle requirements)</span></div>
        ${b.model ? `<div class="table-wrap"><table class="table compact"><tbody>
          <tr><td>Heat capacity of one cell <span class="muted mono">C_J_per_K</span></td><td class="num mono">${th.C_J_per_K ?? "—"}</td><td class="muted">J/K</td></tr>
          <tr><td>Conductance of the fit of the cell <span class="muted mono">G_W_per_K</span></td><td class="num mono">${th.G_W_per_K ?? "—"}</td><td class="muted">W/K</td></tr>
          <tr><td>Cells of the battery</td><td class="num mono">${th.cells ?? "—"}</td><td></td></tr>
          <tr><td>Validated temperature range</td><td class="num mono">${b.T_validated_C ? `${fmt(b.T_validated_C[0], 0)} to ${fmt(b.T_validated_C[1], 0)}` : "—"}</td><td class="muted">°C</td></tr>
          <tr><td>Cooling used</td><td colspan="2">${esc(b.cooling || "—")}</td></tr>
          ${th.G_cool_W_per_K_cell != null ? `<tr><td>Conductance cell–coolant <span class="muted mono">G_W_per_K_cell</span></td><td class="num mono">${th.G_cool_W_per_K_cell}</td><td class="muted">W/K per cell</td></tr>` : ""}
          ${th.C_coolant_J_per_K != null ? `<tr><td>Heat capacity of the coolant</td><td class="num mono">${fmt(th.C_coolant_J_per_K / 1e3, 1)}</td><td class="muted">kJ/K</td></tr>` : ""}
          </tbody></table></div>` : emptyState("No model", "Load the model of the battery (.simbat) in its form in the power architecture.", '<button type="button" class="btn primary" data-route="arch">Power architecture</button>')}</div></div></div>`;
    tbBindCommon(el, b);
  });
  tbBindCommon(el, { id: S.ui.tbBattery });
}

/* ---------------------------------------------------------------- battery: simulations */
function tbRunRender(el) {
  const t = TH();
  const c = S.cache["thermal.battery"];
  el.innerHTML = pageHead("Thermal: simulations", "Every Performance case drives the thermal node of the traction battery",
    `<button type="button" class="btn" id="tbXlsx">Export Excel</button><button type="button" class="btn primary" id="tbRun" title="Shortcut: Ctrl+Enter">Run all cases</button>`) + thFamilyBar() + staleBanner("thermal.battery", "Run again") +
    `<div class="th-top"><div class="card"><div class="card-head"><span class="card-title">Settings</span>${helpBtn("The battery is defined only in its form in the power architecture: model, ageing state, size, ESC, cooling and temperature limits (REQ-THERM-038). Here: which battery, and the per-case ambient and initial cell temperature.")}</div><div class="form" id="tbInfo"><p class="empty">Reading…</p></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Per simulation</span>${helpBtn("Ambient temperature of each case (the same as for the motor) and the initial cell temperature of the battery; empty: the values of the battery form. The repetition of the load cycle is set in Performance → Simulation cases.")}</div><div class="table-wrap" id="tbCases"></div></div></div>
      <div class="stack" id="tbOut">${c ? tbRunHtml(c.data) : '<p class="empty">Run the cases to see the battery temperatures.</p>'}</div>`;
  tbInfo().then((info) => {
    if (!$("tbInfo") || !info) return;
    if (!info.batteries.length) { tbNoBattery($("tbInfo")); ["tbRun", "tbXlsx"].forEach((id) => { $(id).disabled = true; }); return; }
    const b = tbPick(info), L = b.limits || {};
    $("tbInfo").innerHTML = `${tbSelect(info, b)}
      <div class="kv"><span>Model</span><b>${b.model ? esc(b.model) + (b.state ? ` · ${esc(b.state)}` : "") : '<span class="bad-text">no model</span>'}</b></div>
      ${b.cooling ? `<div class="kv"><span>Cooling</span><b>${esc(b.cooling)}</b></div>` : ""}
      ${b.T0_C != null ? `<div class="kv"><span>Start</span><b>cell ${fmt(b.T0_C, 1)} °C · SOC ${fmt(b.soc0_pct, 0)} % · ambient ${fmt(b.T_amb_C, 1)} °C</b></div>` : ""}
      <div class="kv"><span>Limits</span><b>${L.cell != null ? `cell ${fmt(L.cell, 1)} °C` : "no cell limit"}${L.coolant != null ? ` · coolant ${fmt(L.coolant, 1)} °C` : ""}</b></div>
      ${b.problems.length ? `<div class="banner error">${esc(b.problems.join("; "))} <button type="button" class="btn small" data-route="thermal.motor">Component data</button></div>` : ""}`;
    tbBindCommon(el, b);
    $("tbCases").innerHTML = info.cases.length ? `<table class="table edit compact"><thead><tr><th>Case</th><th class="num">Ambient (°C)</th><th class="num">Initial cell (°C)</th><th>Repetition ${helpBtn("Repetition of the load cycle of each case: set in Performance → Simulation cases (group «Thermal»); default: the Thermal setting.")}</th></tr></thead><tbody>${info.cases.map((x) => {
      const oc = (t.cases || {})[x.id] || {};
      return `<tr><td title="${esc(x.name || "")}"><b>${esc(x.id)}</b> <span class="muted">${esc((x.name || "").slice(0, 22))}</span></td>
        <td class="num"><input type="text" class="num" name="ambient_C" data-tbc="${esc(x.id)}|ambient_C" value="${esc(oc.ambient_C ?? "")}" placeholder="${esc(b.T_amb_C ?? "")}"></td>
        <td class="num"><input type="text" class="num" name="bat_T0_C" data-tbc="${esc(x.id)}|bat_T0_C" value="${esc(oc.bat_T0_C ?? "")}" placeholder="${esc(b.T0_C ?? "")}"></td>
        <td>${routeRepText(x)}</td></tr>`; }).join("")}</tbody></table>` : '<p class="hint card-body">No cases: define them in Performance → Cases.</p>';
    $("tbCases").querySelectorAll("[data-tbc]").forEach((i) => i.onchange = () => {
      const [id, k] = i.dataset.tbc.split("|");
      t.cases = t.cases || {};
      const oc = t.cases[id] = { ...(t.cases[id] || {}) };
      if (i.value.trim() === "") delete oc[k]; else oc[k] = Number(i.value.replace(",", "."));
      if (!Object.keys(oc).length) delete t.cases[id];
      markDirty("thermal");
    });
  });
  const run = async (focus, ids) => {
    const rev = S.rev, here = S.route;
    const r = await job("Running the cases and the battery thermal model…", "/api/thermal/battery_run", { project: S.project, focus, ids, battery: S.ui.tbBattery || null }, { route: here });
    if (!r) return;
    if (ids && S.cache["thermal.battery"]) S.cache["thermal.battery"].data.detail = r.detail;
    else S.cache["thermal.battery"] = { data: r, stale: S.rev !== rev || !!r.cancelled };
    if (S.route === here) refresh();
  };
  $("tbRun").onclick = () => run(null);
  $("tbXlsx").onclick = async () => { const bb = await job("Writing the Excel…", "/api/thermal/export", { project: S.project }); if (bb) download(bb, "thermal_validation.xlsx"); };
  el.addEventListener("click", (ev) => {
    if (ev.target.dataset.recalc === "thermal.battery") return run(null);
    const row = ev.target.closest("[data-tbcase]");
    if (row) run(row.dataset.tbcase, [row.dataset.tbcase]);
  });
  tbMountPlots();
}

/* ---------------------------------------------------------------- battery: external profile */
function tbProfileRender(el) {
  const o = S.ui.tbProf || (S.ui.tbProf = { ambient_C: "", repeat: "", cycles: "", duration_h: "" });
  const cp = S.cache["thermal.battery.profile"];
  el.innerHTML = pageHead("Thermal: external profile", "Time and power of one traction battery from another program",
    `<button type="button" class="btn" id="tbTpl">Download the template</button><button type="button" class="btn primary" id="tbProf">Run a profile…</button>`) + thFamilyBar() +
    `<div class="grid-side"><div class="card"><div class="card-head"><span class="card-title">Profile</span></div><div class="form">
      <p class="hint">Excel with the columns <b>time_s</b> and <b>power_kW</b> (power of the whole battery at its terminals, + discharge, − charge); optional <b>ambient_C</b>. No ESC and no DC/DC efficiency are applied: to compare with the software of the battery supplier.</p>
      <div id="tbPSel"></div>
      <label class="field"><span>Ambient <em>°C</em></span><input type="text" id="tbpAmb" value="${esc(o.ambient_C)}" placeholder="of the battery form"></label>
      <label class="field"><span>Load cycle</span><select id="tbpRep">${[["", "one time"], ["cycles", "N cycles"], ["duration", "up to a duration"], ["steady", "up to steady state"]].map(([v, l]) => `<option value="${v}" ${o.repeat === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      ${o.repeat === "cycles" ? `<label class="field"><span>Cycles</span><input type="text" id="tbpN" value="${esc(o.cycles)}" placeholder="1"></label>` : ""}
      ${o.repeat === "duration" ? `<label class="field"><span>Duration <em>h</em></span><input type="text" id="tbpH" value="${esc(o.duration_h)}" placeholder="1"></label>` : ""}
      ${cp ? `<div class="kv"><span>Last file</span><b>${esc(cp.data.id)} · ${cp.data.points} rows</b></div>` : ""}</div></div>
    <div class="stack" id="tbPOut">${cp ? tbDetailHtml(cp.data, "p") : '<p class="empty">Run a profile to see the battery temperatures.</p>'}</div></div>`;
  tbInfo().then((info) => {
    if (!$("tbPSel") || !info) return;
    if (!info.batteries.length) { $("tbProf").disabled = true; $("tbPSel").innerHTML = '<p class="bad-text">No traction battery in the power architecture.</p>'; return; }
    const b = tbPick(info);
    $("tbPSel").innerHTML = tbSelect(info, b);
    tbBindCommon(el, b);
  });
  $("tbTpl").onclick = async () => { const bb = await busy("Writing the template…", () => api("/api/thermal/battery_profile_template", { project: S.project })); if (bb) download(bb, "battery_thermal_profile.xlsx"); };
  $("tbpAmb").onchange = (ev) => { o.ambient_C = ev.target.value; };
  $("tbpRep").onchange = (ev) => { o.repeat = ev.target.value; refresh(); };
  if ($("tbpN")) $("tbpN").onchange = (ev) => { o.cycles = ev.target.value; };
  if ($("tbpH")) $("tbpH").onchange = (ev) => { o.duration_h = ev.target.value; };
  $("tbProf").onclick = async () => {
    const f = await pickFile(".xlsx", true);
    if (!f) return;
    const num = (v) => Number(String(v).replace(",", "."));
    const opts = {};
    if (o.ambient_C !== "") opts.ambient_C = num(o.ambient_C);
    if (o.repeat) opts.repeat = o.repeat;
    if (o.repeat === "cycles" && o.cycles !== "") opts.cycles = num(o.cycles);
    if (o.repeat === "duration" && o.duration_h !== "") opts.duration_h = num(o.duration_h);
    const r = await job("Running the battery thermal model…", "/api/thermal/battery_profile_run", { project: S.project, name: f.name, data: f.data, opts, battery: S.ui.tbBattery || null });
    if (r) { S.cache["thermal.battery.profile"] = { data: r, stale: false }; refresh(); }
  };
  tbMountPlots();
}

function tbRunHtml(d) {
  const cs = d.cases, sel = d.detail ? d.detail.id : null, L = d.limits || {};
  const red = (x, k) => (x.over || []).includes(k);
  const td = (x, k, v) => `<td class="num${red(x, k) ? " bad-text" : ""}">${red(x, k) ? "<b>" : ""}${v == null ? "—" : fmt(v, 1)}${red(x, k) ? "</b>" : ""}</td>`;
  return `<div class="card"><div class="card-head primary"><span class="card-title">Maximum temperatures · ${esc(d.battery)}</span><span class="muted">click a case for its curves</span></div>
    ${d.limits_check ? `<div class="card-body"><p class="${cs.some((x) => (x.over || []).length) ? "bad-text" : "good-text"}" style="margin:0">${esc(d.limits_check)}</p></div>` : ""}
    <div class="table-wrap"><table class="table"><thead><tr><th>Case</th><th>Mode</th><th class="num">Ambient (°C)</th><th>Repetition</th><th class="num">Cell max (°C)</th><th class="num">Coolant max (°C)</th><th class="num">Cell at the end (°C)</th><th class="num">Mean losses (kW)</th><th class="num">SOC min (%)</th><th>Notes</th></tr></thead><tbody>
    ${L.cell != null || L.coolant != null ? `<tr><td><b>Limit</b></td><td colspan="3" class="muted">${esc(L.cell_origin ? "cell: " + L.cell_origin : "battery form")}</td><td class="num muted">${L.cell != null ? fmt(L.cell, 1) : "—"}</td><td class="num muted">${L.coolant != null ? fmt(L.coolant, 1) : "—"}</td><td colspan="4"></td></tr>` : ""}
    ${cs.map((x) => x.error ? `<tr><td><b>${esc(x.id)}</b></td><td colspan="9" class="bad-text">${esc(x.error)}</td></tr>`
      : `<tr class="click ${x.id === sel ? "sel" : ""}" data-tbcase="${esc(x.id)}"><td><b>${esc(x.id)}</b> <span class="muted">${esc(x.name || "")}</span></td><td>${esc(x.mode || "")}</td>
        <td class="num">${fmt(x.ambient_C, 1)}</td><td>${esc(x.repeat_label || "")}</td>${td(x, "cell", x.cell_max_C)}${td(x, "coolant", x.coolant_max_C)}
        <td class="num">${fmt(x.cell_end_C, 1)}</td><td class="num">${fmt(x.P_mean_kW, 2)}</td><td class="num">${fmt(x.soc_min_pct, 1)}</td>
        <td class="hint">${esc((x.notes || []).join("; "))}</td></tr>`).join("")}</tbody></table></div></div>
    ${d.detail ? tbDetailHtml(d.detail, "c") : ""}`;
}

function tbDetailHtml(d, tag) {
  const s = d.series, sm = d.summary, pal = plotSeries(), L = sm.limits || {};
  const t0 = s.t_min[0], t1 = s.t_min[s.t_min.length - 1];
  const temp = [{ name: "Cell", x: s.t_min, y: s.T, color: pal[0], width: 1.8 }];
  if (s.T_coolant) temp.push({ name: "Coolant", x: s.t_min, y: s.T_coolant, color: pal[1], width: 1.4 });
  if (L.cell != null) temp.push({ name: "Cell limit", x: [t0, t1], y: [L.cell, L.cell], color: pal[0], dash: "6 4", width: 1.2 });
  if (L.coolant != null && s.T_coolant) temp.push({ name: "Coolant limit", x: [t0, t1], y: [L.coolant, L.coolant], color: pal[1], dash: "6 4", width: 1.2 });
  const specs = [
    { id: `tb${tag}T`, series: temp, xlabel: "Time (min)", ylabel: "Temperature (°C)", legend: true, height: 300 },
    { id: `tb${tag}S`, series: [{ name: "SOC (%)", x: s.t_min, y: s.soc, color: pal[2], width: 1.4 }], xlabel: "Time (min)", ylabel: "SOC (%)", legend: true, height: 200 },
    { id: `tb${tag}P`, series: [{ name: "Power at the DC bus (kW)", x: s.t_min, y: s.P_kW, color: pal[3], width: 1 }, { name: "Losses (kW)", x: s.t_min, y: s.P_loss_kW, color: pal[4 % pal.length], width: 1.2 }], xlabel: "Time (min)", ylabel: "Power (kW)", legend: true, height: 220, zeroY: true },
  ];
  S.ui.tbSpecs = [...(S.ui.tbSpecs || []).filter((x) => !x.id.startsWith(`tb${tag}`)), ...specs];
  const ends = d.cycle_ends || [];
  return `<div class="card"><div class="card-head primary"><span class="card-title">${esc(sm.id)} · ${esc(sm.battery)}</span><span class="muted">ambient ${fmt(sm.ambient_C, 1)} °C · ${esc(sm.repeat_label || "")} · ${esc(sm.initial_label || "")} · ${fmt(sm.duration_s / 60, 1)} min</span></div>
      <div class="card-body"><p class="hint">${esc(sm.cooling || "")}${(sm.notes || []).length ? " · " + esc(sm.notes.join("; ")) : ""}</p>${specs.map(iplotHtml).join("")}</div></div>
    ${ends.length > 1 ? `<div class="card"><div class="card-head"><span class="card-title">End of every cycle</span></div><div class="table-wrap"><table class="table compact"><thead><tr><th class="num">Cycle</th><th class="num">Cell (°C)</th><th class="num">Coolant (°C)</th><th class="num">SOC (%)</th></tr></thead><tbody>
      ${ends.map((e) => `<tr><td class="num">${e.cycle}</td><td class="num">${fmt(e.cell_C, 1)}</td><td class="num">${e.coolant_C == null ? "—" : fmt(e.coolant_C, 1)}</td><td class="num">${fmt(e.soc_pct, 1)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}`;
}
function tbMountPlots() { (S.ui.tbSpecs || []).forEach((sp) => { if ($("ip_" + sp.id)) iplotMount(sp.id); }); }
