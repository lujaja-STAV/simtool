/* Traction battery (REQ-VEH-040…044): the form of the component in the architecture (Load .simbat model, user inputs,
   cooling) and its results under every Performance case. The model is copied into the component (params.model). */

const BAT_SECTIONS = ["Battery", "Duty", "Connection", "Cooling", "Temperature limits"];
const BAT_COOLING_FIELDS = { none: [], ambient: ["G_amb_W_per_K_cell"],
  liquid: ["P_cool_kW", "T_set_C", "eta_extract_pct", "G_cool_W_per_K_cell", "C_coolant_kJ_per_K"] };
const BAT_HELP = {
  n_packs: "Batteries of this model in parallel on the same ESC (voltage unchanged, capacity and current × n). The icon shows it.",
  n_series: "Batteries of this model in series (voltage × n, same current). Sometimes used; 1 = none. Check the voltage window of the ESC.",
  state: "Ageing state of the file (BOL = new cell). A state changes the resistances, the capacity and, if the file says so, the OCV.",
  soc0_pct: "State of charge at the start of every Performance case.",
  T0_C: "Cell temperature at the start of every case.",
  T_amb_C: "Ambient temperature: the coolant of the ambient cooling.",
  share_pct: "Share of the train power taken by this battery (100 % = all of it; use less when there are several batteries).",
  R_cable_mohm: "Resistance of the cables outside the packs (total, at the battery). It is added to the connections inside the packs of the file, divided by the packs in parallel.",
  G_amb_W_per_K_cell: "Heat conductance from every cell to the ambient. No default: it depends on the vehicle.",
  P_cool_kW: "Power really extracted from the whole battery by the cooling unit. 0 kW is valid; an empty field is not.",
  T_set_C: "Set temperature of the coolant: it never goes below it.",
  eta_extract_pct: "Use it when only the nominal power of the unit is known: extracted power = nominal × efficiency.",
  G_cool_W_per_K_cell: "Heat conductance from every cell to the coolant. Empty = the value of the model file.",
  C_coolant_kJ_per_K: "Heat capacity of the whole coolant. Empty = the value of the file × packs in parallel.",
  T_cell_max_C: "Maximum admissible cell temperature for the thermal validation (Thermal → Traction battery). Empty: the upper bound of the validated temperature range of the model. Values above in red in the tables and the report.",
  T_coolant_max_C: "Maximum admissible coolant temperature (liquid cooling only). Empty: no check.",
};

function batModel(n) { return (n.params || {}).model || null; }

/* REQ-VEH-061: a library list shows the model loaded in the component (the first entry of that name), «—» otherwise. */
function libChosen(lib, i, name) { return !!name && !lib[i].error && lib.findIndex((x) => !x.error && x.name === name) === i; }

function batField(t, n, key) {
  const p = t.params.find((x) => x.key === key);
  const v = n.params[key] ?? "";
  const edited = ["G_cool_W_per_K_cell", "C_coolant_kJ_per_K"].includes(key) && v !== "" ? ' <span class="tag warn">edited</span>' : "";
  return `<label class="field"><span>${esc(p.label)}${p.unit ? ` <em>${esc(p.unit)}</em>` : ""}${edited}${BAT_HELP[key] ? " " + helpBtn(BAT_HELP[key]) : ""}</span>
    <input type="text" data-arch-param="${key}" value="${esc(v)}" ${["G_cool_W_per_K_cell", "C_coolant_kJ_per_K", "T_cell_max_C"].includes(key) ? 'placeholder="from the model"' : key === "T_coolant_max_C" ? 'placeholder="no limit"' : ""}></label>`;
}

function batFormHtml(n, t) {
  const m = batModel(n), P = n.params, lib = (S.cache["bat.library"] || {}).data || [];
  const states = m ? ["BOL", ...Object.keys(m.states || {})] : ["BOL"];
  const modelBox = `<fieldset><legend>Model ${helpBtn("The model file (.simbat: cell or pack, format simtool-battery-1; .yaml files of earlier versions are accepted) is copied into this component, so the project opens on any computer without the file. It is checked completely before anything changes; a file with any problem changes nothing.")}</legend>
    ${m ? `<div class="kv-list"><div class="kv"><span>Name</span><b>${esc(m.name)}</b></div><div class="kv"><span>Kind</span><b>${esc(m.kind)}</b></div>
        <div class="kv"><span>Ageing states</span><b>${esc(states.join(", "))}</b></div><div id="batSize"></div></div>`
      : '<p class="hint bad">No model loaded: the Performance cases will report it.</p>'}
    <div class="row"><button type="button" class="btn small primary" data-bat="load">Load .simbat model</button>
      ${m ? '<button type="button" class="btn small" data-bat="export">Export…</button><button type="button" class="btn small danger" data-bat="remove">Remove</button>' : ""}</div>
    ${lib.length ? `<label class="field"><span>From the library of this computer</span><select data-bat="lib"><option value="">—</option>${lib.map((x, i) =>
      `<option value="${esc(x.name)}" ${x.error ? "disabled" : ""} ${libChosen(lib, i, m && m.name) ? "selected" : ""}>${esc(x.name)}${x.kind ? ` (${esc(x.kind)})` : ""}${x.error ? " — unreadable" : ""}</option>`).join("")}</select></label>` : ""}</fieldset>`;
  const fields = (sec) => t.params.filter((p) => p.section === sec).map((p) => p.key).filter((k) => {
    if (sec === "Battery") return !["ns", "np", "state"].includes(k) || (m && m.kind === "cell" && k !== "state");
    if (sec === "Cooling") return k === "cooling" || (BAT_COOLING_FIELDS[P.cooling || "none"] || []).includes(k);
    return true;
  });
  const sections = BAT_SECTIONS.map((sec) => `<fieldset><legend>${sec === "Duty" ? "Duty of the Performance cases" : sec}</legend>
      ${sec === "Battery" && m ? `<label class="field"><span>Ageing state ${helpBtn(BAT_HELP.state)}</span><select data-arch-param="state" data-kind="choice">${states.map((s) =>
        `<option value="${esc(JSON.stringify(s))}" ${(P.state || "BOL") === s ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>` : ""}
      ${fields(sec).map((k) => k === "cooling" ? archParamField(t.params.find((p) => p.key === k), n) : batField(t, n, k)).join("")}
      ${sec === "Cooling" ? '<p class="hint">The cooling is an input of the vehicle, never of the model file. There is no default value.</p>' : ""}
    </fieldset>`).join("");
  return `${modelBox}${sections}<fieldset><legend>Check</legend><div id="batCheck"><p class="hint">Checking…</p></div></fieldset>
    <p class="hint">The battery connects to the DC link through an ESC block (chopper or connection box): put it between them, its data and efficiency are used here.</p>
    <p class="hint">After every Performance case the battery is calculated with the power of the train. It does not limit the tractive effort in this version.</p>`;
}

async function batRefresh(n, d, types) {
  const box = $("batCheck");
  if (!box) return;
  const m = batModel(n);
  try {
    const r = await api("/api/battery/check", { model: m, params: n.params });
    if (!$("batCheck")) return;
    if ($("batSize") && r.info && r.info.U_nom_V) {
      const i = r.info;
      $("batSize").innerHTML = `<div class="kv"><span>One pack</span><b>${i.ns} s × ${i.np} p · ${fmt(i.U_nom_V, 0)} V · ${fmt(i.capacity_Ah, 1)} Ah · ${fmt(i.E_total_kWh, 1)} kWh</b></div>`;
    } else if ($("batSize") && m && m.kind === "cell") {
      $("batSize").innerHTML = '<div class="kv"><span>Size</span><b class="muted">enter Ns and Np</b></div>';
    }
    box.innerHTML = r.problems.length ? `<ul class="bad-list">${r.problems.map((x) => `<li class="bad-text">${esc(x)}</li>`).join("")}</ul>`
      : `<p class="hint">Ready. Cooling: ${esc(r.cooling_used || "")}</p>`;
  } catch (e) { box.innerHTML = `<p class="bad-text">${esc(e.message)}</p>`; }
}

function batBind(box, n, t, d, types) {
  const done = (msg) => { sameSpread(n, t, "model"); d.changed(); if (msg) toast(msg); };
  const take = (r) => {
    n.params.model = r.model;
    const states = ["BOL", ...Object.keys(r.model.states || {})];
    if (!states.includes(n.params.state)) n.params.state = "BOL";
    if (r.model.kind === "pack") { n.params.ns = null; n.params.np = null; }
    S.cache["bat.library"] = { data: r.library };
    done(`Model «${r.model.name}» loaded into ${n.name}`);
  };
  const problem = (e) => modal("The model was not loaded", `<p>Nothing was changed. Problems found:</p><pre class="mono" style="white-space:pre-wrap;max-height:50vh;overflow:auto">${esc(e.message)}</pre>`, [["cancel", "Close", "primary"]]);
  const load = async (name, data) => {
    $("busyText").textContent = "Checking the model…"; $("busy").hidden = false;
    try {
      let r = await api("/api/battery/import", { name, data, params: n.params });
      if (r.exists) {
        $("busy").hidden = true;
        if (!confirm(`A model called «${r.name}» is already in the library of this computer. Replace it?`)) {
          r = await api("/api/battery/library_get", { name: r.name, params: n.params });
        } else { $("busy").hidden = false; r = await api("/api/battery/import", { name, data, replace: true, params: n.params }); }
      }
      $("busy").hidden = true;
      take(r);
    } catch (e) { $("busy").hidden = true; await problem(e); }
  };
  box.querySelector('[data-bat="load"]').onclick = async () => { const f = await pickFile(ftAccept("battery"), true); if (f) load(f.name, f.data); };
  const ex = box.querySelector('[data-bat="export"]');
  if (ex) ex.onclick = async () => { const b = await busy("Writing the model…", () => api("/api/battery/export", { model: batModel(n) })); if (b) download(b, ftName((batModel(n).name || "battery").replace(/[^A-Za-z0-9_.-]+/g, "_"), "battery")); };
  const rm = box.querySelector('[data-bat="remove"]');
  if (rm) rm.onclick = () => { if (!confirm(`Remove the model from ${n.name}? The library of this computer keeps it.`)) return; n.params.model = null; n.params.state = "BOL"; done("Model removed"); };
  const sel = box.querySelector('select[data-bat="lib"]');
  if (sel) sel.onchange = async () => {
    if (!sel.value) return;
    const r = await busy("Reading the model…", () => api("/api/battery/library_get", { name: sel.value, params: n.params }));
    if (r) take(r);
  };
  batRefresh(n, d, types);
}

async function batLibrary() {         // true when the library had to be read (the form is drawn again with it)
  if ((S.cache["bat.library"] || {}).data) return false;
  try { S.cache["bat.library"] = { data: (await api("/api/battery/library")).library }; } catch (_) { S.cache["bat.library"] = { data: [] }; }
  return true;
}

/* Results of the batteries of one case (REQ-VEH-044) */
const BAT_Y = [["P", "Battery power"], ["soc", "SOC"], ["U", "Battery voltage"], ["I", "Battery current"], ["T", "Cell temperature"],
  ["T_coolant", "Coolant temperature"], ["P_loss", "Losses"], ["P_unserved", "Power not served"], ["P_rejected", "Power rejected"]];

function batCaseHtml(d) {
  const bs = d.batteries || [];
  if (!bs.length) return "";
  const Y = S.ui.batY || "soc";
  return bs.map((b, k) => {
    if (b.error) return `<div class="card"><div class="card-head"><span class="card-title">Traction battery · ${esc(b.name)}</span></div><p class="hint bad">${esc(b.error)}</p></div>`;
    const s = b.summary, z = b.size;
    const fact = (a, v) => `<div><span class="k">${esc(a)}</span><span class="v">${v}</span></div>`;
    return `<div class="card"><div class="card-head"><span class="card-title">Traction battery · ${esc(b.name)}</span>
      <span class="muted">${esc(b.model)} · ${esc(b.state)} · ${z.n_packs}p × ${z.n_series || 1}s batteries (${z.ns} s × ${z.np} p cells) · ${fmt(z.E_total_kWh, 1)} kWh · ${fmt(b.share_pct, 0)} % of the train power · cooling: ${esc(b.cooling)}</span></div>
      <div class="facts">${fact("SOC", `${fmt(s.soc_start * 100, 1)} → ${fmt(s.soc_end * 100, 1)} % (min ${fmt(s.soc_min * 100, 1)})`)}${fact("Voltage", `${fmt(s.U_min_V, 0)} to ${fmt(s.U_max_V, 0)} V`)}
        ${fact("Current", `${fmt(s.I_min_A, 0)} to ${fmt(s.I_max_A, 0)} A`)}${fact("RMS current", fmt(s.I_rms_A, 0) + " A")}${fact("Energy given", fmt(s.E_discharged_kWh, 2) + " kWh")}
        ${fact("Energy taken", fmt(s.E_charged_kWh, 2) + " kWh")}${fact("Losses", fmt(s.E_loss_kWh, 2) + " kWh")}${fact("Cell temperature", `${fmt(s.T_end_C, 1)} °C (max ${fmt(s.T_max_C, 1)})`)}
        ${fact("Coolant at the end", fmt(s.T_coolant_end_C, 1) + " °C")}${fact("Rate 30 s / RMS", `${fmt(s.C_peak_30s, 2)} C / ${fmt(s.C_rms, 2)} C`)}
        ${fact("Not served", fmt(s.E_unserved_kWh, 3) + " kWh")}${fact("Not taken", fmt(s.E_rejected_kWh, 3) + " kWh")}</div>
      ${b.notes.length ? `<ul class="bad-list">${b.notes.map((x) => `<li class="bad-text">⚠ ${esc(x)}</li>`).join("")}</ul>` : '<p class="hint">No warnings.</p>'}
      <p class="hint">${esc(b.limits_note)}</p>
      ${stCaseHtml(b, k)}
      <div class="plot-ctl"><label class="field"><span>Quantity (against time)</span><select data-batY="1">${BAT_Y.map(([a, l]) => `<option value="${a}" ${a === Y ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
      <div class="card-body">${iplotHtml(batPlotSpec(d, b, k, Y))}</div></div>`;
  }).join("");
}

function batPlotSpec(d, b, k, Y) {
  const s = b.series, lab = b.labels[Y];
  const series = [{ name: lab.label, x: s.t, y: s[Y], width: 1.8 }];
  if (Y === "P") series.push({ name: "Power demanded", x: s.t, y: s.P_demand, color: "#8C959F", dash: "6 4", width: 1.4 });
  if (Y === "P" && s.P_line_strategy) series.push({ name: "Line power (energy strategy)", x: s.t, y: s.P_line_strategy, color: "#0B5CAD", width: 1.4 });
  if (Y === "T") series.push({ name: "Coolant", x: s.t, y: s.T_coolant, color: "#8C959F", dash: "6 4", width: 1.4 });
  return { id: `bat${k}`, title: `${d.case.id} ${b.name} ${lab.label}`, series, xlabel: "Time (s)", ylabel: `${lab.label} (${lab.unit})`,
    zeroY: false, legend: series.length > 1, height: 320 };
}

function batCaseBind(d, redraw) {
  document.querySelectorAll("[data-batY]").forEach((s) => s.onchange = () => { S.ui.batY = s.value; redraw(); });
  (d.batteries || []).forEach((b, k) => { if (!b.error && $(`ip_bat${k}`)) iplotMount(`bat${k}`); });
}

/* Results of the diesel gensets of one case (REQ-VEH-058, REQ-PERF-065): notch, power and fuel along the run */
const GEN_Y = [["notch", "Notch", ""], ["P_dc", "Power at the DC link", "kW"], ["fuel_L_h", "Fuel flow", "L/h"], ["fuel_L", "Fuel used", "L"]];

function genCaseHtml(d) {
  const g = d.gensets;
  if (!g) return "";
  const head = '<div class="card-head"><span class="card-title">Diesel gensets</span>';
  if (g.error) return `<div class="card">${head}</div><p class="hint bad">${esc(g.error)}</p></div>`;
  const s = g.summary, Y = S.ui.genY || "P_dc";
  const fact = (a, v) => `<div><span class="k">${esc(a)}</span><span class="v">${v}</span></div>`;
  const lab = GEN_Y.find((x) => x[0] === Y) || GEN_Y[1];
  return `<div class="card">${head}<span class="muted">${esc(g.names.join(", "))} · ${esc(g.how)}${g.vehicles > 1 ? ` · one vehicle of ${g.vehicles}` : ""}</span></div>
    <div class="facts">${fact("Fuel used", fmt(s.fuel_L, 1) + " L" + (g.vehicles > 1 ? ` (train ${fmt(s.fuel_train_L, 1)} L)` : ""))}${fact("Energy at the DC link", fmt(s.E_dc_kWh, 1) + " kWh")}
      ${fact("Specific fuel", s.L_per_kWh != null ? fmt(s.L_per_kWh, 3) + " L/kWh" : "—")}${fact("Highest notch used", String(s.notch_max))}
      ${fact("Maximum power", fmt(s.P_max_kW, 0) + " kW")}${fact("Rated (highest notch)", fmt(s.P_rated_kW, 0) + " kW")}${fact("Not supplied", fmt(s.E_not_supplied_kWh, 2) + " kWh")}</div>
    ${g.notes.length ? `<ul class="bad-list">${g.notes.map((x) => `<li class="bad-text">⚠ ${esc(x)}</li>`).join("")}</ul>` : '<p class="hint">No warnings.</p>'}
    <div class="table-wrap"><table class="table compact"><thead><tr><th>Notch</th>${g.per_notch.map((x) => `<th class="num">${x.notch}</th>`).join("")}</tr></thead><tbody>
      <tr><td>Time (s)</td>${g.per_notch.map((x) => `<td class="num">${fmt(x.time_s, 0)}</td>`).join("")}</tr>
      <tr><td>Fuel (L)</td>${g.per_notch.map((x) => `<td class="num">${fmt(x.fuel_L, 2)}</td>`).join("")}</tr></tbody></table></div>
    ${g.strategy && g.series.state ? stCaseHtml(g, "g") : ""}
    <div class="plot-ctl"><label class="field"><span>Quantity (against time)</span><select data-genY="1">${GEN_Y.map(([a, l]) => `<option value="${a}" ${a === Y ? "selected" : ""}>${l}</option>`).join("")}</select></label></div>
    <div class="card-body">${iplotHtml({ id: "gen", title: `${d.case.id} gensets ${lab[1]}`, series: [{ name: lab[1], x: g.series.t, y: g.series[Y], width: 1.8 }],
      xlabel: "Time (s)", ylabel: `${lab[1]}${lab[2] ? ` (${lab[2]})` : ""}`, zeroY: true, legend: false, height: 300 })}</div></div>`;
}

function genCaseBind(d, redraw) {
  document.querySelectorAll("[data-genY]").forEach((s) => s.onchange = () => { S.ui.genY = s.value; redraw(); });
  if (d.gensets && !d.gensets.error && $("ip_gen")) iplotMount("gen");
}
