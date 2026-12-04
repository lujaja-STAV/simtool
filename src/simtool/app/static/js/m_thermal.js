/* ================================================================== Thermal validation (REQ-THERM-001…022)
   Traction motor only in 0.3: loss data of the motor component (Excel template of the application), thermal runs of
   every Performance case or of an external time–speed–torque profile, and the hidden advanced settings of the
   thermal network. */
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
    el.innerHTML = pageHead("Thermal: motor data", "Loss data of the traction motor, imported from the Excel template of the application",
      `<button type="button" class="btn" id="tmTpl">Download the template</button><button type="button" class="btn primary" id="tmImp">Import loss data…</button>`) + '<div id="tmBox"><p class="empty">Reading…</p></div>';
    thInfo().then((info) => {
      const box = $("tmBox");
      if (!box || !info) return;
      if (!info.motors.length) { thNoMotor(box); $("tmTpl").disabled = $("tmImp").disabled = true; return; }
      const m = info.motor;
      S.ui.thMotor = m.id;
      const ok = !m.problems.length;
      const c = m.params;
      const lib = info.library || [];
      box.innerHTML = `<div class="grid-side"><div class="stack">
          <div class="card"><div class="card-head primary"><span class="card-title">Motor thermal model</span>${helpBtn("A motor thermal model is a YAML file with the whole model of one traction motor: thermal network and motor data with the harmonic curves. Import it once: it stays in the library of this computer (user folder, never in the repository). Choose it for the motor: its data are copied into the project, so the project opens with them anywhere.")}</div><div class="form">
            <label class="field"><span>Model of this motor</span><select id="tmLib"><option value="">${m.model ? "" : "— (defaults or imported Excel)"}</option>${lib.filter((x) => !x.error).map((x) => `<option value="${esc(x.name)}" ${x.name === m.model ? "selected" : ""}>${esc(x.name)}${x.builtin ? " · built-in" : ""}</option>`).join("")}${m.model && !lib.some((x) => x.name === m.model) ? `<option value="${esc(m.model)}" selected>${esc(m.model)} (in the project only)</option>` : ""}</select></label>
            ${lib.filter((x) => x.error).map((x) => `<div class="banner error">${esc(x.file)}: ${esc(x.error)}</div>`).join("")}
            <div class="row"><button type="button" class="btn small primary" id="tmLibImp">Import model (.simmot)…</button><button type="button" class="btn small" id="tmLibExp">Export this motor's model</button>
              ${lib.some((x) => x.name === m.model && !x.builtin) ? '<button type="button" class="btn small danger" id="tmLibDel">Remove from the library</button>' : ""}</div>
            <p class="hint">${lib.length} model${lib.length === 1 ? "" : "s"} in the library of this computer.</p></div></div>
          <div class="card"><div class="card-head"><span class="card-title">Motor</span></div><div class="form">
            <label class="field"><span>Component</span><select id="tmSel">${info.motors.map((x) => `<option value="${esc(x.id)}" ${x.id === m.id ? "selected" : ""}>${esc(x.name)}${x.has_data ? " · data" : ""}</option>`).join("")}</select></label>
            <div class="kv"><span>Loss data</span><b>${ok ? (m.own_data ? "of the motor component" : "defaults") : '<span class="bad-text">incomplete</span>'}</b></div>
            ${m.source ? `<div class="kv"><span>From</span><b>${esc(m.source)}</b></div>` : ""}
            ${m.problems.length ? `<div class="banner error">${esc(m.problems.join("; "))}</div>` : ""}
            <div class="kv"><span>Pulse patterns</span><b>${esc(m.patterns.join(", ") || "—")}</b></div>
            <label class="chk"><input type="checkbox" id="tmSame" ${S.ui.thSame !== false ? "checked" : ""}> also the ${m.same.length} other motor${m.same.length === 1 ? "" : "s"} with the same parameters</label>
            <p class="hint">Fill the template with the data of the manufacturer (or a converted copy of its workbook) and import it: the data go into the motor component and are saved with the project.</p>
            <button type="button" class="btn small" id="tmEx">Use the default data</button>
            ${m.own_data ? '<button type="button" class="btn small danger" id="tmDel">Remove the loss data of the component</button>' : ""}</div></div>
          <div class="card"><div class="card-head"><span class="card-title">Temperature limits</span>${helpBtn("Maximum admissible temperatures of this motor (e.g. from its insulation class), °C. Every maximum of the simulations is checked against them: values above in red in the tables and the report, limits as dashed lines in the plots. Empty: no check.")}</div>
            <div class="form">${[["winding", "Winding"], ["rotor_avg", "Rotor"], ["yoke_avg", "Stator yoke (optional)"], ["outlet_air", "Outlet air (optional)"]].map(([k, l]) =>
              `<label class="field"><span>${esc(l)} <em>°C</em></span><input type="text" class="num" data-tlim="${k}" value="${esc((m.temp_limits || {})[k] ?? "")}" placeholder="no limit"></label>`).join("")}</div></div>
          ${ok ? `<div class="card"><div class="card-head"><span class="card-title">Motor data</span>${helpBtn("Parameters of the loss model of the motor (field-oriented induction motor); the whole set is in the template.")}</div>
            <div class="table-wrap"><table class="table compact"><tbody>${TH_MOTOR.map(([k, l, u]) => `<tr><td>${esc(l)} <span class="muted mono">${esc(k)}</span></td><td class="num mono">${c[k] ?? "—"}</td><td class="muted">${esc(u)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
          <p class="hint"><button type="button" class="linkish" id="tmAdv">Advanced thermal-network settings…</button></p></div>
        <div class="stack">${ok ? `<div class="card"><div class="card-head primary"><span class="card-title">Check of the loss data</span><span class="muted">efficiency along the torque envelope, copper at 120 °C</span><span class="grow"></span>
            <select id="tmPat" aria-label="Pulse pattern">${m.patterns.map((p) => `<option ${p === S.ui.thPat ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></div>
            <div class="card-body" id="tmCheck"><p class="empty">Calculating…</p></div></div>`
          : emptyState("Incomplete loss data", "Download the template, fill it with the data of the motor and import it.", "")}</div></div>`;
      $("tmSel").onchange = (ev) => { S.ui.thMotor = ev.target.value; refresh(); };
      box.querySelectorAll("[data-tlim]").forEach((i) => i.onchange = () => {   // REQ-THERM-026: stored with the motor
        const v = i.value.trim().replace(",", ".");
        if (v && !Number.isFinite(Number(v))) { toast("A temperature in °C, or empty", true); return; }
        const targets = [m.id, ...(S.ui.thSame !== false ? m.same : [])].map(thNode).filter(Boolean);
        for (const n of targets) {
          n.params = n.params || {};
          const L = n.params.temp_limits = { ...(n.params.temp_limits || {}) };
          if (v) L[i.dataset.tlim] = Number(v); else delete L[i.dataset.tlim];
          if (!Object.keys(L).length) delete n.params.temp_limits;
        }
        markDirty("thermal");
      });
      $("tmSame").onchange = (ev) => { S.ui.thSame = ev.target.checked; };
      $("tmAdv").onclick = async () => {
        const v = await modal("Advanced thermal-network settings", `<p>The parameters of the thermal network come preconfigured for the motor and are normally not changed.
          Changing them changes every thermal result of this motor.</p><p class="hint">Defaults: ${esc(info.defaults_origin)}.</p>`, [["cancel", "Cancel", "ghost"], ["go", "Open the advanced settings", "primary"]]);
        if (v === "go") go("thermal.advanced");
      };
      const ids = () => [m.id, ...(($("tmSame") || {}).checked ? m.same : [])];
      const store = (data) => {
        const ids_ = ids();
        ids_.forEach((id) => { const n = thNode(id); if (n) { n.params.loss_data = data; if (data && data.network) n.params.thermal_network = {}; } });
        markDirty("thermal");
        toast(data && data.motor ? `Loss data stored in ${ids_.length} motor${ids_.length === 1 ? "" : "s"}` : "Loss data removed");
        refresh();
      };
      $("tmLib").onchange = async (ev) => {
        const name = ev.target.value;
        if (!name) { store({}); return; }
        const r = await busy("Reading the model…", () => api("/api/thermal/library_get", { name }));
        if (r) store(r.loss_data);
      };
      $("tmLibImp").onclick = async () => {
        const f = await pickFile(ftAccept("motor"), true);
        if (!f) return;
        let r = await busy("Importing the model…", () => api("/api/thermal/library_import", { name: f.name, data: f.data }));
        if (r && r.exists) {                                  // REQ-VEH-046: ask before replacing a model of the library
          if (!confirm(`A model called «${r.name}» is already in the library of this computer. Replace it?`)) return;
          r = await busy("Importing the model…", () => api("/api/thermal/library_import", { name: f.name, data: f.data, replace: true }));
        }
        if (!r) return;
        if (confirm(`Model «${r.name}» added to the library. Use it for ${m.name}${($("tmSame") || {}).checked && m.same.length ? ` and the ${m.same.length} identical motors` : ""}?`)) {
          store(r.loss_data);
        } else refresh();
      };
      $("tmLibExp").onclick = async () => { const b = await busy("Writing the model…", () => api("/api/thermal/model_export", { project: S.project, motor: m.id })); if (b) download(b, ftName((m.model || m.name).replace(/[^A-Za-z0-9_.-]+/g, "_"), "motor")); };
      if ($("tmLibDel")) $("tmLibDel").onclick = async () => {
        if (!confirm(`Remove «${m.model}» from the library of this computer? The projects that use it keep their copy.`)) return;
        if (await busy("Removing…", () => api("/api/thermal/library_delete", { name: m.model }))) refresh();
      };
      if ($("tmEx")) $("tmEx").onclick = async () => {
        const r = await busy("Loading the example…", () => api("/api/thermal/example_data"));
        if (r) store(r.loss_data);
      };
      if ($("tmDel")) $("tmDel").onclick = () => { if (confirm("Remove the loss data of this motor?")) store({}); };
      $("tmImp").onclick = async () => {
        const f = await pickFile(".xlsx", true);
        if (!f) return;
        const r = await busy("Reading the loss data…", () => api("/api/thermal/motor_import", { name: f.name, data: f.data }));
        if (r) store(r.loss_data);
      };
      if ($("tmPat")) $("tmPat").onchange = (ev) => { S.ui.thPat = ev.target.value; thCheck(m.id); };
      if (ok) thCheck(m.id);
    });
    $("tmTpl").onclick = async () => { const b = await busy("Writing the template…", () => api("/api/thermal/motor_template", { project: S.project, motor: S.ui.thMotor })); if (b) download(b, "motor_loss_data.xlsx"); };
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
    const t = TH();
    const c = S.cache["thermal.run"];
    el.innerHTML = pageHead("Thermal: simulations", "Every Performance case drives the thermal network of the traction motor",
      `<button type="button" class="btn" id="trXlsx">Export Excel</button><button type="button" class="btn primary" id="trRun">Run all cases</button>`) + staleBanner("thermal.run", "Run again") +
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
      const r = await busy("Running the cases and the motor thermal network…", () => api("/api/thermal/run", { project: S.project, focus }));
      if (r) { S.cache["thermal.run"] = { data: r, stale: false }; refresh(); }
    };
    $("trRun").onclick = () => run(null);
    $("trXlsx").onclick = async () => { const b = await busy("Writing the Excel…", () => api("/api/thermal/export", { project: S.project })); if (b) download(b, "thermal_validation.xlsx"); };
    el.addEventListener("click", async (ev) => {
      if (ev.target.dataset.recalc === "thermal.run") return run(c && c.data.detail ? c.data.detail.id : null);
      const row = ev.target.closest("[data-thcase]");
      if (!row) return;
      const r = await busy("Running the case…", () => api("/api/thermal/run", { project: S.project, ids: [row.dataset.thcase], focus: row.dataset.thcase }));
      if (r && S.cache["thermal.run"]) { S.cache["thermal.run"].data.detail = r.detail; $("trOut").innerHTML = thRunHtml(S.cache["thermal.run"].data); thMountPlots(); }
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
    const o = S.ui.thProf || (S.ui.thProf = { ambient_C: "", pulse_pattern: "" });
    const c = S.cache["thermal.profile"];
    el.innerHTML = pageHead("Thermal: external profile", "Time, speed and torque of one motor from another program",
      `<button type="button" class="btn" id="tpTpl">Download the template</button><button type="button" class="btn primary" id="tpRun">Run a profile…</button>`) +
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
      const r = await busy("Running the motor thermal network…", () => api("/api/thermal/profile_run", { project: S.project, name: f.name, data: f.data, opts }));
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
