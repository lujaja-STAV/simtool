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

async function thInfo(motor) {
  try {
    const info = await api("/api/thermal/info", { project: S.project, motor: motor || S.ui.thMotor || null });
    if (info && info.nodes && info.nodes.mass) TH_NODES = info.nodes.mass;   // nodes of the network of the motor model (REQ-THERM-051)
    return info;
  } catch (e) { toast(e.message, true); return null; }
}
const thNode = (id) => S.project.architecture.nodes.find((n) => n.id === id);
function thNoMotor(box) {
  box.innerHTML = emptyState("No traction motor", "Draw the power architecture with its traction motors first.", '<button type="button" class="btn primary" data-route="arch">Power architecture</button>');
}

/* ---------------------------------------------------------------- no Component data tab (REQ-THERM-047)
   The motor and the battery are defined only in the power architecture; their data are shown read-only in the
   Settings card of Simulations. Older links open Simulations. */
page("thermal.motor", { render() { setTimeout(() => go("thermal.run"), 0); } });
function thEditInArch(id) {
  go("arch");
  setTimeout(() => { const d = S.ui.diagram; if (d && d.node(id)) d.select({ kind: "node", id }); }, 50);
}
async function thAdvanced(info) {
  const v = await modal("Advanced thermal-network settings", `<p>The parameters of the thermal network come preconfigured for the motor and are normally not changed.
    Changing them changes every thermal result of this motor.</p><p class="hint">Defaults: ${esc(info.defaults_origin)}.</p>`, [["cancel", "Cancel", "ghost"], ["go", "Open the advanced settings", "primary"]]);
  if (v === "go") go("thermal.advanced");
}

/* ---------------------------------------------------------------- simulations (REQ-THERM-010, 011, 015, 020) */
page("thermal.run", {
  layout: "wide",
  render(el) {
    const t = TH();
    el.innerHTML = pageHead("Thermal: settings", "Defaults of the thermal validation of every simulation case: the traction motor and the traction battery. The settings of each case are in the case; the temperatures, in Simulations › Case analysis.",
      '<button type="button" class="btn" data-route="perf.case">See the temperatures of a case</button>') +
      `<div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Traction motor</span></div><div class="form" id="trForm"><p class="empty">Reading…</p></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Traction battery</span>${helpBtn("The battery is defined only in its form in the power architecture: model, ageing state, size, ESC, cooling and temperature limits (REQ-THERM-038). The ambient and the initial cell temperature of each case are in the case.")}</div><div class="form" id="tbInfo"><p class="empty">Reading…</p></div></div></div>`;
    thInfo().then((info) => {
      if (!info || !$("trForm")) return;
      if (!info.motors.length) return thNoMotor($("trForm"));
      const m = info.motor || {};
      const pats = m.patterns || [];
      $("trForm").innerHTML = `${info.motors.length ? `<label class="field"><span>Motor</span><select data-bind="thermal|motor"><option value="">first motor</option>${info.motors.map((x) => `<option value="${esc(x.id)}" ${x.id === t.motor ? "selected" : ""}>${esc(x.name)}${x.has_data ? "" : " (no data)"}</option>`).join("")}</select></label>` : ""}
        ${bound("thermal", "ambient_C", "Ambient temperature", "°C", { help: "Temperature of the inlet air; a case can have its own." })}
        ${bound("thermal", "initial", "Start", "", { options: [["ambient", "cold, at the ambient"], ["given", "given winding, yoke and rotor"], ["nodes", "every node given"]] })}
        ${t.initial === "given" ? `${bound("thermal", "initial_C.winding", "Winding at the start", "°C")}${bound("thermal", "initial_C.yoke", "Yoke at the start", "°C")}${bound("thermal", "initial_C.rotor", "Rotor at the start", "°C", { help: "The other nodes are derived from these three." })}` : ""}
        ${t.initial === "nodes" ? info.nodes.mass.map((k) => bound("thermal", "initial_nodes." + k, (info.nodes.labels[k] || k) + " at the start", "°C")).join("") : ""}
        ${bound("thermal", "step_s", "Integration step", "s", { help: "Integration step dt (default 2 s). The losses are computed every 0.25 s and averaged over the step; implicit Euler, stable for any step." })}
        ${m.id ? `<div class="th-motor">
          <div class="kv"><span>Model</span><b>${m.model ? esc(m.model) : '<span class="muted">no model: generic data</span>'}</b></div>
          <div class="kv"><span>Pulse pattern</span><b>${esc(m.pulse_pattern || (pats[0] ? `${pats[0]} (first)` : "—"))}</b></div>
          <div class="kv"><span>Braking voltage</span><b>${m.u_brake_V ? `${esc(String(m.u_brake_V))} V` : "U_TRAC of the model"}</b></div>
          <div class="kv"><span>Limits</span><b>${[["winding", "winding"], ["rotor_avg", "rotor"], ["yoke_avg", "yoke"], ["outlet_air", "outlet air"]].filter(([k]) => (m.temp_limits || {})[k] != null).map(([k, l]) => `${l} ${esc(String(m.temp_limits[k]))} °C`).join(" · ") || '<span class="muted">no limit</span>'}</b></div>
          <div class="row"><button type="button" class="btn small" id="trArch" title="The model, the pulse pattern, the braking voltage and the limits are data of the motor (REQ-THERM-047)">Edit in the power architecture</button><span class="grow"></span><button type="button" class="linkish" id="trAdv">Advanced thermal-network settings…</button></div></div>` : ""}
        ${m.problems && m.problems.length ? `<div class="banner error">${esc(m.problems.join("; "))}</div>` : ""}`;
      if ($("trArch")) $("trArch").onclick = () => thEditInArch(m.id);
      if ($("trAdv")) $("trAdv").onclick = () => thAdvanced(info);
    });
    tbInfo().then((info) => {
      if (!$("tbInfo") || !info) return;
      if (!info.batteries.length) return tbNoBattery($("tbInfo"));
      const b = tbPick(info), L = b.limits || {};
      $("tbInfo").innerHTML = `${tbSelect(info, b)}
        <div class="kv"><span>Model</span><b>${b.model ? esc(b.model) + (b.state ? ` · ${esc(b.state)}` : "") : '<span class="bad-text">no model</span>'}</b></div>
        ${b.cooling ? `<div class="kv"><span>Cooling</span><b>${esc(b.cooling)}</b></div>` : ""}
        ${b.T0_C != null ? `<div class="kv"><span>Start</span><b>cell ${fmt(b.T0_C, 1)} °C · SOC ${fmt(b.soc0_pct, 0)} % · ambient ${fmt(b.T_amb_C, 1)} °C</b></div>` : ""}
        <div class="kv"><span>Limits</span><b>${L.cell != null ? `cell ${fmt(L.cell, 1)} °C` : "no cell limit"}${L.coolant != null ? ` · coolant ${fmt(L.coolant, 1)} °C` : ""}</b></div>
        ${b.problems.length ? `<div class="banner error">${esc(b.problems.join("; "))} </div>` : ""}
        <div class="row"><button type="button" class="btn small" data-tbarch>Edit in the power architecture</button></div>`;
      tbBindCommon(el, b);
    });
    ON_BIND.thermal = (path) => { if (["initial"].includes(path)) refresh(); };
  },
});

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
    const o = S.ui.thProf || (S.ui.thProf = { ambient_C: "" });
    o.repeat = o.repeat ?? ""; o.cycles = o.cycles ?? ""; o.duration_h = o.duration_h ?? "";
    const c = S.cache["thermal.profile"];
    el.innerHTML = pageHead("Thermal: external profile", "Time, speed and torque of one motor from another program",
      `<button type="button" class="btn" id="tpTpl">Download the template</button><button type="button" class="btn primary" id="tpRun">Run a profile…</button>`) + thFamilyBar() +
      `<div class="grid-side"><div class="card"><div class="card-head"><span class="card-title">Profile</span></div><div class="form">
        <p class="hint">Excel with the columns <b>time_s</b>, <b>speed_rpm</b> and <b>torque_Nm</b> (+ traction, − braking) of one motor; optional <b>ambient_C</b>. The settings of Simulations (start, step) and the pulse pattern and braking voltage of the motor apply.</p>
        <label class="field"><span>Ambient <em>°C</em></span><input type="text" id="tpAmb" value="${esc(o.ambient_C)}" placeholder="${esc(TH().ambient_C ?? 25)}"></label>
        <label class="field"><span>Load cycle</span><select id="tpRep">${[["", "one time"], ["cycles", "N cycles"], ["duration", "up to a duration"], ["steady", "up to steady state"]].map(([v, l]) => `<option value="${v}" ${o.repeat === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        ${o.repeat === "cycles" ? `<label class="field"><span>Cycles</span><input type="text" id="tpN" value="${esc(o.cycles)}" placeholder="1"></label>` : ""}
        ${o.repeat === "duration" ? `<label class="field"><span>Duration <em>h</em></span><input type="text" id="tpH" value="${esc(o.duration_h)}" placeholder="1"></label>` : ""}
        ${c ? `<div class="kv"><span>Last file</span><b>${esc(c.data.id)} · ${c.data.points} rows</b></div>` : ""}</div></div>
      <div class="stack" id="tpOut">${c ? thDetailHtml(c.data) : '<p class="empty">Run a profile to see the motor temperatures.</p>'}</div></div>`;
    $("tpAmb").onchange = (ev) => { o.ambient_C = ev.target.value; };
    $("tpRep").onchange = (ev) => { o.repeat = ev.target.value; refresh(); };
    if ($("tpN")) $("tpN").onchange = (ev) => { o.cycles = ev.target.value; };
    if ($("tpH")) $("tpH").onchange = (ev) => { o.duration_h = ev.target.value; };
    $("tpTpl").onclick = async () => { const b = await busy("Writing the template…", () => api("/api/thermal/profile_template", { project: S.project })); if (b) download(b, "thermal_load_profile.xlsx"); };
    $("tpRun").onclick = async () => {
      const f = await pickFile(".xlsx", true);
      if (!f) return;
      const opts = {};
      if (o.ambient_C !== "") opts.ambient_C = Number(String(o.ambient_C).replace(",", "."));
      opts.repeat = o.repeat || "once";                                    // REQ-THERM-049: chosen here, as for the battery
      if (o.repeat === "cycles" && o.cycles !== "") opts.cycles = Number(String(o.cycles).replace(",", "."));
      if (o.repeat === "duration" && o.duration_h !== "") opts.duration_h = Number(String(o.duration_h).replace(",", "."));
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
        <div class="grid-2">${(info.param_groups || TH_PARAMS).map(([title, ps]) => `<div class="card"><div class="card-head"><span class="card-title">${esc(title)}</span></div>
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
  const txt = rep === "cycles" ? `${n || 1} cycles` : rep === "duration" ? `up to ${h || 1} h` : rep === "steady" ? "up to steady state" : "one time";
  return `<a href="#" data-route="perf.cases" title="Set in Performance → Simulation cases" >${txt}</a>`;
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

/* ================================================================== thermal settings of a case, in the case (REQ-PERF-089)
   Kept where they always were (project.thermal.cases[id]); edited in the group «Thermal» of the simulation case. */
let TH_NODES = ["WS", "WE", "TT", "TY", "TF", "RB", "RR", "RC"];   // replaced by the nodes of the motor model (thInfo)
function thCaseFields(id) {
  const o = (TH().cases || {})[id] || {}, amb = TH().ambient_C ?? 25;
  const num = (k, lab, val, ph, help) => `<label class="field"><span>${esc(lab)}${help ? " " + helpBtn(help) : ""}</span><input type="text" class="num" data-thk="${k}" name="${k.split("|").pop()}" value="${esc(val ?? "")}" placeholder="${esc(ph ?? "")}"></label>`;
  return num("ambient_C", "Ambient temperature (°C)", o.ambient_C, amb, "Inlet air of the motor and ambient of the battery in this case; empty: the default of Performance › Thermal › Settings.")
    + `<label class="field"><span>Start of the motor</span><select data-thk="initial">${[["", "default"], ["ambient", "cold, at the ambient"], ["given", "given winding, yoke and rotor"], ["nodes", "every node given"]].map(([v, l]) => `<option value="${v}" ${(o.initial || "") === v ? "selected" : ""}>${l}</option>`).join("")}</select></label>`
    + (o.initial === "given" ? ["winding", "yoke", "rotor"].map((k) => num(`initial_C|${k}`, `${k[0].toUpperCase() + k.slice(1)} at the start (°C)`, (o.initial_C || {})[k], "")).join("") : "")
    + (o.initial === "nodes" ? `<label class="field"><span>Nodes at the start (°C) ${helpBtn(`${TH_NODES.join(", ")} separated by commas: the nodes with mass of the thermal network of the motor.`)}</span><input type="text" data-thk="nodes" value="${esc(TH_NODES.map((k) => (o.initial_nodes || {})[k] ?? "").join(", ").replace(/^(, )+$/, ""))}" placeholder="${esc(TH_NODES.join(", "))}"></label>` : "")
    + (thHasBattery() || o.bat_T0_C != null ? num("bat_T0_C", "Initial cell temperature (°C)", o.bat_T0_C, "battery form", "Traction battery only; empty: the value of the battery form.") : "");
}
function thCaseBind(box, id) {
  const t = TH();
  box.querySelectorAll("[data-thk]").forEach((i) => i.addEventListener("change", (ev) => {
    ev.stopPropagation();
    t.cases = t.cases || {};
    const o = t.cases[id] = { ...(t.cases[id] || {}) }, k = i.dataset.thk, v = i.value.trim();
    const n = (x) => Number(String(x).replace(",", "."));
    if (k === "initial") { if (v) o.initial = v; else delete o.initial; }
    else if (k === "nodes") {
      const xs = v.split(/[,;\s]+/).filter((x) => x !== "");
      o.initial_nodes = Object.fromEntries(TH_NODES.map((kk, j) => [kk, xs[j]]).filter(([, x]) => x !== undefined).map(([kk, x]) => [kk, n(x)]));
      if (!Object.keys(o.initial_nodes).length) delete o.initial_nodes;
    } else if (k.startsWith("initial_C|")) {
      const g = o.initial_C = { ...(o.initial_C || {}) }, kk = k.split("|")[1];
      if (v === "") delete g[kk]; else g[kk] = n(v);
      if (!Object.keys(g).length) delete o.initial_C;
    } else if (v === "") delete o[k]; else o[k] = n(v);
    if (!Object.keys(o).length) delete t.cases[id];
    histNext(`change ${id} · thermal`);
    markDirty("thermal");
    if (k === "initial") refresh();
  }));
}
/* the thermal settings follow a renamed or duplicated case */
function thCaseRename(from, to) { const c = TH().cases; if (c && c[from] && from !== to) { c[to] = c[from]; delete c[from]; } }
function thCaseCopy(from, to) { const c = TH().cases; if (c && c[from]) c[to] = clone(c[from]); }

/* ================================================================== temperatures in the results (REQ-PERF-090) */
/* a traction motor is enough: without its own loss data the generic data are used, as before (REQ-THERM-047) */
const thHasLossData = () => S.project.architecture.nodes.some((n) => n.type === "traction_motor");
const thHasBattery = () => S.project.architecture.nodes.some((n) => n.type === "traction_battery");

/* the maximum temperatures of every case, after «Temperatures of all cases» */
function perfTempRows() {
  const m = S.cache["thermal.run"], b = S.cache["thermal.battery"];
  const by = (c) => c && c.data && !c.stale ? Object.fromEntries((c.data.cases || []).filter((x) => !x.error).map((x) => [x.id, x])) : null;
  const check = [m && !m.stale && m.data.limits_check ? `motor: ${m.data.limits_check}` : "", b && !b.stale && b.data.limits_check ? `battery: ${b.data.limits_check}` : ""].filter(Boolean).join(" · ");
  return { motor: by(m), battery: by(b), mlim: m && m.data ? m.data.limits || {} : {}, check };
}
function perfTempCells(th, id) {
  if (!th.motor && !th.battery) return "";
  const td = (x, k, key, lim) => { if (!x || x[key] == null) return '<td class="num muted">—</td>'; const over = (x.over || []).includes(k);
    return `<td class="num${over ? " bad-text" : ""}"${over && lim != null ? ` title="Above the limit of ${lim} °C"` : ""}>${over ? "<b>" : ""}${fmt(x[key], 1)}${over ? "</b>" : ""}</td>`; };
  const m = th.motor && th.motor[id], b = th.battery && th.battery[id];
  const bl = (b && b.limits) || {};                                   // REQ-PERF-098: the battery like the motor
  return (th.motor ? td(m, "winding", "winding_max_C", th.mlim.winding) + td(m, "rotor_avg", "rotor_avg_max_C", th.mlim.rotor_avg) : "")
    + (th.battery ? td(b, "cell", "cell_max_C", bl.cell) + (perfTempCoolant(th) ? td(b, "coolant", "coolant_max_C", bl.coolant) : "") : "");
}
const perfTempCoolant = (th) => !!th.battery && Object.values(th.battery).some((x) => x.coolant_max_C != null);
function perfTempHeads(th) {
  return (th.motor ? '<th class="num" title="Highest winding temperature of the traction motor">Winding (°C)</th><th class="num" title="Highest mean rotor temperature">Rotor (°C)</th>' : "")
    + (th.battery ? '<th class="num" title="Highest cell temperature of the traction battery">Cell (°C)</th>' : "")
    + (perfTempCoolant(th) ? '<th class="num" title="Highest coolant temperature of the traction battery">Coolant (°C)</th>' : "");
}
async function perfTempAll() {
  if (!thHasLossData() && !thHasBattery()) { toast("Add a traction motor or a traction battery to the power architecture to calculate temperatures", "warn"); return; }
  const rev = S.rev;
  if (thHasLossData()) {
    const r = await job("Running the cases and the motor thermal network…", "/api/thermal/run", { project: S.project }, { route: "perf.results" });
    if (r) S.cache["thermal.run"] = { data: r, stale: S.rev !== rev || !!r.cancelled };
  }
  if (thHasBattery()) {
    const r = await job("Running the cases and the battery thermal model…", "/api/thermal/battery_run", { project: S.project, battery: S.ui.tbBattery || null }, { route: "perf.results" });
    if (r) S.cache["thermal.battery"] = { data: r, stale: S.rev !== rev || !!r.cancelled };
  }
  if (S.route === "perf.results") refresh();
}
async function perfTempExcel() { const b = await job("Writing the Excel…", "/api/thermal/export", { project: S.project }); if (b) download(b, "thermal_validation.xlsx"); }

/* the temperatures of the case of Case analysis: calculated by themselves, only that case, quietly */
const TEMP_CASE = {};                 // case id → { rev, motor, battery, errors }
function perfTempCaseHtml(id) {
  const has = thHasLossData(), bat = thHasBattery();
  if (!has && !bat) return `<div class="card" id="prTemp"><div class="card-head"><span class="card-title">Temperatures</span></div><div class="card-body"><p class="hint" style="margin:0">Draw the power architecture with its traction motors to see their temperatures here. <button type="button" class="btn small" data-route="arch">Power architecture</button></p></div></div>`;
  const x = TEMP_CASE[id];
  if (!x || x.rev !== S.rev) return `<div class="card" id="prTemp"><div class="card-head"><span class="card-title">Temperatures</span><span class="muted">calculating ${esc(id)}…</span></div></div>`;
  const err = x.errors.length ? `<div class="banner error">${esc(x.errors.join("; "))}</div>` : "";
  return `<div id="prTemp" class="stack"><h2 class="sub-h">Temperatures <span class="muted" style="font-size:13px;font-weight:400">settings: the group «Thermal» of the case and <a href="#" data-route="thermal.run">Thermal › Settings</a></span></h2>${err}
    ${x.motor ? thDetailHtml(x.motor, x.mlim || {}) : ""}${x.battery ? tbDetailHtml(x.battery, "c") : ""}</div>`;
}
async function perfTempCaseLoad(id) {
  const rev = S.rev, x = { rev, motor: null, battery: null, errors: [] };
  if (thHasLossData()) {
    try { const r = await api("/api/thermal/run", { project: S.project, ids: [id], focus: id }); x.motor = r.detail; x.mlim = r.limits; if (!r.detail && r.cases[0] && r.cases[0].error) x.errors.push(`Motor: ${r.cases[0].error}`); }
    catch (e) { x.errors.push(`Motor: ${e.message}`); }
  }
  if (thHasBattery()) {
    try { const r = await api("/api/thermal/battery_run", { project: S.project, ids: [id], focus: id, battery: S.ui.tbBattery || null }); x.battery = r.detail; if (!r.detail && r.cases[0] && r.cases[0].error) x.errors.push(`Battery: ${r.cases[0].error}`); }
    catch (e) { x.errors.push(`Battery: ${e.message}`); }
  }
  if (S.rev !== rev) return;
  TEMP_CASE[id] = x;
  const box = $("prTemp");
  const det = S.cache["perf.results"] && S.cache["perf.results"].data.detail;
  if (!box || !det || det.case.id !== id) return;
  box.outerHTML = perfTempCaseHtml(id);
  thMountPlots(); tbMountPlots();
}
function perfTempCaseBind(id) {
  const x = TEMP_CASE[id];
  if (x && x.rev === S.rev) { thMountPlots(); tbMountPlots(); return; }
  if (thHasLossData() || thHasBattery()) perfTempCaseLoad(id);
}
