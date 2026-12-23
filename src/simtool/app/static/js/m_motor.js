/* Traction motor model (REQ-VEH-046, REQ-VEH-047): «Load .simmot model» in the form of the motor component, like the traction
   battery (m_battery.js). The model (thermal network A.5, motor data and harmonic curves A.6) is copied into the component
   (params.loss_data, params.thermal_network = overrides), so the project opens on any computer without the file. */

function motData(n) { const d = (n.params || {}).loss_data; return d && d.motor ? d : null; }

/* Supplier of the model of a component (REQ-VEH-102): its key, else that of the library entry of the same name. */
function motSupplier(m, lib) { return m.supplier || ((lib[lpChosen(lib, m.model || m.source)] || {}).supplier) || ""; }

function motFormHtml(n) {
  const m = motData(n), lib = (S.cache["mot.library"] || {}).data || [];
  return `<fieldset><legend>Model ${helpBtn("The motor model file (thermal network, motor data and harmonic loss curves; the format of Thermal → Appendix A) is copied into this component, so the project opens on any computer without the file. It is checked completely before anything changes; a file with any problem changes nothing. Models stay in the library of this computer and the built-in one of the application.")}</legend>
    ${m ? `<div class="kv-list"><div class="kv"><span>Name</span><b data-notr>${esc(m.model || m.source || "(no name)")}</b></div>${motSupplier(m, lib) ? `<div class="kv"><span>Supplier</span><b data-notr>${esc(motSupplier(m, lib))}</b></div>` : ""}
        <div class="kv"><span>Pulse patterns</span><b>${esc(Object.keys(m.harmonic || {}).join(", ") || "—")}</b></div>
        <div class="kv"><span>Pole pairs</span><b>${esc(String((m.motor || {}).ZP ?? "—"))}</b></div></div>`
      : '<p class="hint bad">No model loaded: the thermal validation uses the generic data until one is loaded.</p>'}
    <div class="row"><button type="button" class="btn small primary" data-mot="load">Load .simmot model</button>
      ${m ? '<button type="button" class="btn small" data-mot="export">Export…</button><button type="button" class="btn small danger" data-mot="remove">Remove</button>' : ""}</div>
    ${lib.length ? libPickHtml("motor", lib, m && (m.model || m.source)) : ""}
    <div id="motCheck"></div></fieldset>`;
}

function motLimitsHtml(n) {
  return `<div class="msec-help">Temperature limits ${helpBtn("Maximum admissible temperatures of this motor (e.g. from its insulation class), °C. Every maximum of the thermal simulations is checked against them: values above in red in the tables and the report, limits as dashed lines in the plots. Empty: no check. Shared by the identical motors.")}</div>
    ${MOT_LIMITS.map(([k, l]) => `<label class="field"><span>${esc(l)} <em>°C</em></span><input type="text" class="num" data-motlim="${k}" value="${esc(((n.params || {}).temp_limits || {})[k] ?? "")}" placeholder="no limit"></label>`).join("")}`;
}

/* Pulse pattern of the motor converter and braking voltage of the motor (REQ-VEH-076, REQ-THERM-047): data of the
   motor, used by the thermal validation and the efficiency map; shared by the identical motors. */
function motOpHtml(n) {
  const P = n.params || {}, pats = Object.keys((motData(n) || {}).harmonic || {});
  return `<label class="field"><span>Pulse pattern ${helpBtn("Pulse pattern of the motor converter that feeds this motor: the harmonic losses of the thermal validation depend on it. One of the patterns of the model; empty: the first one.")}</span>
      <select data-motop="pulse_pattern"><option value="">${pats[0] ? `${esc(pats[0])} (first)` : "the first of the generic data"}</option>${pats.map((x) => `<option ${x === P.pulse_pattern ? "selected" : ""}>${esc(x)}</option>`).join("")}
      ${P.pulse_pattern && !pats.includes(P.pulse_pattern) ? `<option selected>${esc(P.pulse_pattern)} (not in the model)</option>` : ""}</select></label>
    <label class="field"><span>Braking voltage <em>V</em> ${helpBtn("AC voltage of the motor in braking (field weakening in braking), V. Empty: the voltage of traction of the model (U_TRAC).")}</span>
      <input type="text" class="num" name="u_brake_V" data-motop="u_brake_V" value="${esc(P.u_brake_V ?? "")}" placeholder="U_TRAC of the model"></label>`;
}
function motOpSummary(n) {
  const P = n.params || {}, pats = Object.keys((motData(n) || {}).harmonic || {});
  return `${esc(P.pulse_pattern || (pats[0] ? pats[0] : "no model"))} · braking ${P.u_brake_V ? `${esc(String(P.u_brake_V))} V` : "at U_TRAC"}`;
}

/* Temperature limits of the motor (REQ-THERM-026), entered in its component form (REQ-THERM-036) */
const MOT_LIMITS = [["winding", "Winding"], ["rotor_avg", "Rotor"], ["yoke_avg", "Stator yoke (optional)"], ["outlet_air", "Outlet air (optional)"]];

async function motRefresh(n) {
  const box = $("motCheck");
  if (!box) return;
  try {
    const r = await api("/api/motor/check", { loss_data: (n.params || {}).loss_data || null });
    if (!$("motCheck")) return;
    box.innerHTML = r.info && !r.problems.length ? '<p class="hint">Model checked: ready for the thermal validation.</p>'
      : r.info ? `<ul class="bad-list">${r.problems.map((x) => `<li class="bad-text">${esc(x)}</li>`).join("")}</ul>` : "";
  } catch (e) { box.innerHTML = `<p class="bad-text">${esc(e.message)}</p>`; }
}

function motBind(box, n, t, d, types) {
  const done = (msg) => { sameSpread(n, t, "loss_data"); sameSpread(n, t, "thermal_network"); d.changed(); if (msg) toast(msg); archProps(d, types); };
  const take = (r) => {
    n.params.loss_data = r.loss_data;
    n.params.thermal_network = {};                       // the model brings its own network: no overrides on top
    if (r.library) S.cache["mot.library"] = { data: r.library };
    done(`Model «${r.loss_data.model}» loaded into ${n.name}`);
    if (r.network_defaulted && r.network_defaulted.length) {
      modal("Network parameters not in the file", `<p>The file does not give ${r.network_defaulted.length} thermal-network parameter${r.network_defaulted.length === 1 ? "" : "s"}; they take the generic values:</p>
        <p class="mono" style="white-space:pre-wrap">${esc(r.network_defaulted.join(", "))}</p>`, [["cancel", "Close", "primary"]]);
    }
  };
  const problem = (e) => modal("The model was not loaded", `<p>Nothing was changed. Problems found:</p><pre class="mono" style="white-space:pre-wrap;max-height:50vh;overflow:auto">${esc(e.message)}</pre>`, [["cancel", "Close", "primary"]]);
  const load = async (name, data) => {
    $("busyText").textContent = "Checking the model…"; $("busy").hidden = false;
    try {
      let r = await api("/api/thermal/library_import", { name, data });
      if (r.exists) {
        $("busy").hidden = true;
        if (!confirm(`A model called «${r.name}» is already in the library of this computer. Replace it?`)) {
          r = await api("/api/thermal/library_get", { name: r.name });
        } else { $("busy").hidden = false; r = await api("/api/thermal/library_import", { name, data, replace: true }); }
      }
      $("busy").hidden = true;
      take(r);
    } catch (e) { $("busy").hidden = true; await problem(e); }
  };
  box.querySelectorAll("[data-motlim]").forEach((i) => i.addEventListener("change", (ev) => {
    ev.stopPropagation();
    const v = i.value.trim().replace(",", ".");
    if (v && !Number.isFinite(Number(v))) { toast("A temperature in °C, or empty", true); return; }
    const L = n.params.temp_limits = { ...(n.params.temp_limits || {}) };
    if (v) L[i.dataset.motlim] = Number(v); else delete L[i.dataset.motlim];
    if (!Object.keys(L).length) delete n.params.temp_limits;
    if (n.params.temp_limits) sameSpread(n, t, "temp_limits");      // REQ-VEH-036: the same for the identical motors
    else if (n.same) sameMembers(n).forEach((x) => { if (x.params) delete x.params.temp_limits; });
    d.changed();
  }));
  box.querySelectorAll("[data-motop]").forEach((i) => i.addEventListener("change", (ev) => {   // REQ-VEH-076
    ev.stopPropagation();
    const k = i.dataset.motop, v = i.value.trim().replace(" (not in the model)", "");
    if (k === "u_brake_V" && v && !(Number(v.replace(",", ".")) > 0)) { toast("A voltage in V above 0, or empty", true); return; }
    histNext(`change ${n.name} · ${k === "u_brake_V" ? "braking voltage" : "pulse pattern"}`);
    if (!v) delete n.params[k]; else n.params[k] = k === "u_brake_V" ? Number(v.replace(",", ".")) : v;
    if (n.same) sameMembers(n).forEach((x) => { if (x === n) return; x.params = x.params || {}; if (v) x.params[k] = n.params[k]; else delete x.params[k]; });
    d.changed();
  }));
  box.querySelector('[data-mot="load"]').onclick = async () => { const f = await pickFile(ftAccept("motor"), true); if (f) load(f.name, f.data); };
  const ex = box.querySelector('[data-mot="export"]');
  if (ex) ex.onclick = async () => {
    const b = await busy("Writing the model…", () => api("/api/thermal/model_export", { project: S.project, motor: n.id }));
    if (b) download(b, ftName((motData(n).model || n.name || "motor").replace(/[^A-Za-z0-9_.-]+/g, "_"), "motor"));
  };
  const rm = box.querySelector('[data-mot="remove"]');
  if (rm) rm.onclick = () => {
    if (!confirm(`Remove the model from ${n.name}? The library of this computer keeps it.`)) return;
    n.params.loss_data = {}; n.params.thermal_network = {};
    done("Model removed");
  };
  const md = motData(n) || {};
  libPickBind(box, "motor", (S.cache["mot.library"] || {}).data || [], md.model || md.source, async (name) => {   // REQ-VEH-102
    const r = await busy("Reading the model…", () => api("/api/thermal/library_get", { name }));
    if (r) take(r);
  });
  motRefresh(n);
}

async function motLibrary() {         // true when the library had to be read (the form is drawn again with it)
  if ((S.cache["mot.library"] || {}).data) return false;
  try { S.cache["mot.library"] = { data: (await api("/api/thermal/library")).library }; } catch (_) { S.cache["mot.library"] = { data: [] }; }
  return true;
}

/* Curves of the motor in its form (REQ-VEH-070): torque against motor speed and effort at the wheel against vehicle
   speed, from the server (same model as the calculations), drawn as small static plots. */
function motCurvesHtml() {
  return `<fieldset><legend>Curves ${helpBtn("Computed with the same model as the calculations from the values above: constant torque, constant power, then the breakdown region. The wheel effort uses the gearbox ratio and efficiency and the wheel diameter of the wheelset this motor drives. Redrawn after each change.")}</legend>
    <div id="motCurves" class="mot-curves"><p class="hint">Drawing…</p></div></fieldset>`;
}

const MOT_KIND = { traction: ["Traction", 0], brake: ["Electric brake", 1], traction_boost: ["Traction boost", 2], brake_boost: ["Brake boost", 3] };

function miniPlot(series, xlabel, ylabel) {
  const W = 320, H = 170, L = 44, R = 8, T = 8, B = 30;
  const xs = series.flatMap((s) => s.x), ys = series.flatMap((s) => s.y);
  const x1 = Math.max(...xs, 1), y1 = Math.max(...ys, 1) * 1.08;
  const tx = niceTicks(0, x1, 4), ty = niceTicks(0, y1, 4);
  const X = (v) => L + (W - L - R) * v / x1, Y = (v) => H - B - (H - T - B) * v / y1;
  let g = "";
  for (const v of ty.ticks) if (v <= y1) g += `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" stroke="#E6E9EE"/><text x="${L - 5}" y="${Y(v) + 3}" text-anchor="end">${tickFmt(v, ty.step)}</text>`;
  for (const v of tx.ticks) if (v <= x1) g += `<text x="${X(v)}" y="${H - B + 13}" text-anchor="middle">${tickFmt(v, tx.step)}</text>`;
  const pal = plotSeries();
  const lines = series.map((s, i) => `<polyline fill="none" stroke="${pal[s.c ?? i] || "#333"}" stroke-width="1.8" ${s.dash ? 'stroke-dasharray="4 3"' : ""} points="${s.x.map((x, k) => `${X(x).toFixed(1)},${Y(s.y[k]).toFixed(1)}`).join(" ")}"/>`).join("");
  return `<svg class="mini-plot" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(ylabel)} against ${esc(xlabel)}">
      <g font-size="9.5" fill="#5A6270">${g}<text x="${(L + W - R) / 2}" y="${H - 3}" text-anchor="middle">${esc(xlabel)}</text>
      <text x="10" y="${(T + H - B) / 2}" text-anchor="middle" transform="rotate(-90 10 ${(T + H - B) / 2})">${esc(ylabel)}</text></g>
      <line x1="${L}" x2="${L}" y1="${T}" y2="${H - B}" stroke="#8A929E"/><line x1="${L}" x2="${W - R}" y1="${H - B}" y2="${H - B}" stroke="#8A929E"/>${lines}</svg>
    <div class="mini-legend">${series.map((s, i) => `<span><i style="background:${pal[s.c ?? i]}"></i>${esc(s.name)}</span>`).join("")}</div>`;
}

let motCurvesT = null;
function motCurves(n) {
  clearTimeout(motCurvesT);
  motCurvesT = setTimeout(async () => {
    const box = $("motCurves");
    if (!box) return;
    let r;
    try { r = await api("/api/vehicle/motor_curves", { project: S.project, node: n.id }); }
    catch (e) { box.innerHTML = `<p class="bad-text">${esc(e.message)}</p>`; return; }
    if (!$("motCurves")) return;
    const kinds = Object.keys(r.torque_Nm);
    const tq = kinds.map((k) => ({ name: MOT_KIND[k][0], c: MOT_KIND[k][1], dash: k.endsWith("boost"), x: r.n_rpm, y: r.torque_Nm[k] }));
    const Tmax = Math.max(...r.torque_Nm.traction), Pk = Math.max(...r.torque_Nm.traction.map((T, i) => T * r.n_rpm[i] * Math.PI / 30)) / 1e3;
    let html = `<div class="mini-head">Torque at the shaft · max ${fmt(Tmax, 0)} N·m, ${fmt(Pk, 0)} kW</div>` + miniPlot(tq, "Motor speed (rpm)", "Torque (N·m)");
    if (r.wheel) {
      const w = r.wheel;
      // REQ-VEH-097: traction with the new and the fully worn wheel next to the half-worn curves
      const ws = w.wheels || {}, other = ["new", "worn"].filter((k) => ws[k] && Math.abs(ws[k].D_mm - w.D_mm) > 0.5);
      const diam = ["new", "half", "worn"].filter((k) => ws[k]).map((k) => `${ws[k].label.toLowerCase()} ${fmt(ws[k].D_mm, 0)} mm`).join(" · ");
      const vmx = ["new", "half", "worn"].filter((k) => ws[k]).map((k) => fmt(ws[k].v_max_kmh, 0)).join(" / ");
      html += `<div class="mini-head">Effort at the wheel · ${esc(r.gearbox)}, ratio ${fmt(w.ratio, 2)} · wheel ${esc(diam || fmt(w.D_mm, 0) + " mm")} · up to ${vmx || fmt(w.v_max_kmh, 0)} km/h</div>`
        + miniPlot([...kinds.map((k) => ({ name: MOT_KIND[k][0] + (other.length ? " (half worn)" : ""), c: MOT_KIND[k][1], dash: k.endsWith("boost"), x: w.v_kmh, y: w.effort_kN[k] })),
          ...other.map((k) => ({ name: `Traction, ${ws[k].label.toLowerCase()} wheel`, c: k === "worn" ? 3 : 6, dash: true, x: w.v_kmh, y: ws[k].traction_kN }))], "Vehicle speed (km/h)", "Effort (kN)")
        + (ws.new && Math.abs(ws.new.D_mm - w.D_mm) > 0.5 ? '<p class="hint">The motor data are those of the new wheel: with a worn wheel the torque is limited so the maximum effort stays that of the new wheel, and the maximum speed falls.</p>'
          : '<p class="hint">Enter the new and fully worn wheel diameters in the wheelset to see the effect of wheel wear.</p>');
    } else html += '<p class="hint">Connect this motor to a gearbox and a wheelset to see its effort at the wheel.</p>';
    box.innerHTML = html;
  }, 150);
}

/* ================================================================== form of the traction motor (REQ-VEH-072, 073)
   Model at the top, then folding sections with a one-line summary; the envelope in two columns (traction | brake,
   traction boost | brake boost), each group lightly framed. The state of every section is kept between motors. */
const MOT_SECS = { component: false, envelope: true, operation: false, effmap: false, limits: false, circuit: false, cvMod: true, cvUnit: true };
function motSecOpen(k) { const o = S.ui.motSec = S.ui.motSec || { ...MOT_SECS }; return o[k] ?? MOT_SECS[k]; }

function motSec(key, title, summary, body) {
  return `<details class="msec" data-msec="${key}" ${motSecOpen(key) ? "open" : ""}><summary><span class="msec-t">${esc(title)}</span><span class="msec-s">${summary}</span></summary>
    <div class="msec-body">${body}</div></details>`;
}

const MOT_GROUPS = [
  ["Traction", [["T_max_Nm", "Maximum torque"], ["P_max_kW", "Maximum power"], ["n_bd_rpm", "Start of the 1/v² region"]]],
  ["Electric brake", [["T_brake_max_Nm", "Maximum torque"], ["P_brake_max_kW", "Maximum power"], ["n_bd_brake_rpm", "Start of the 1/v² region"]]],
  ["Traction boost", [["T_boost_Nm", "Torque"], ["P_boost_kW", "Power"], ["n_bd_boost_rpm", "Start of the 1/v² region"]], "0 = no boost; empty start = as traction"],
  ["Brake boost", [["T_brake_boost_Nm", "Torque"], ["P_brake_boost_kW", "Power"], ["n_bd_brake_boost_rpm", "Start of the 1/v² region"]], "0 = no boost; empty start = as brake"],
];
const MOT_GENERAL = [["n_max_rpm", "Maximum speed"], ["I_rated_A", "Rated current"], ["efficiency", "Efficiency"]];
const MOT_CIRCUIT_FROM_MODEL = { Rs_mohm: ["RS_150", 1e3], Rr_mohm: ["RR_150", 1e3], Lm_mH: ["LH", 1e3], Lsig_r_mH: ["LSIG_R", 1e3], Lsig_s_mH: ["LSIG_R", 1e3], pole_pairs: ["ZP", 1], f_base_Hz: ["F_REF", 1] };

function motField(t, n, key, label) {
  const p = t.params.find((x) => x.key === key);
  return p ? archParamField({ ...p, label, help: p.help }, n) : "";
}

function motorForm(n, t, d) {
  const P = n.params || {}, m = motData(n);
  const v = (k) => P[k] ?? (t.params.find((x) => x.key === k) || {}).default;
  const boostOn = (k1, k2) => Number(v(k1)) > 0 || Number(v(k2)) > 0;
  const envSum = `${esc(fmt(v("T_max_Nm"), 0))} N·m · ${esc(fmt(v("P_max_kW"), 0))} kW · brake ${esc(fmt(v("T_brake_max_Nm"), 0))} N·m · ${esc(fmt(v("P_brake_max_kW"), 0))} kW`
    + (boostOn("T_boost_Nm", "P_boost_kW") || boostOn("T_brake_boost_Nm", "P_brake_boost_kW") ? " · boost" : "");
  const groups = `<div class="mgrid">${MOT_GROUPS.map(([g, fs, hint]) => `<div class="mgroup"><div class="mgroup-t">${esc(g)}${hint ? `<span class="muted"> · ${esc(hint)}</span>` : ""}</div>
      ${fs.map(([k, l]) => motField(t, n, k, l)).join("")}</div>`).join("")}</div>
    <div class="mgroup"><div class="mgroup-t">Motor</div><div class="mgrid3">${MOT_GENERAL.map(([k, l]) => motField(t, n, k, l)).join("")}</div></div>
    ${motCurvesHtml()}
    <p class="hint">Constant torque up to the base speed, constant power up to the start of the 1/v² region, then power ∝ 1/n. The effort at the wheel comes from the gearbox and the wheelset this motor drives.</p>`;
  const lim = P.temp_limits || {};
  const limSum = Object.keys(lim).length ? MOT_LIMITS.filter(([k]) => lim[k] != null).map(([k, l]) => `${esc(l.replace(" (optional)", ""))} ${esc(String(lim[k]))} °C`).join(" · ") : "no limit";
  const circ = t.params.filter((p) => p.section === "Harmonics: equivalent circuit");
  const th = m ? (m.motor || {}) : null;
  const circBody = th
    ? `<p class="hint">From the loaded model «${esc(m.model || m.source || "")}»: read-only. Remove the model to enter them by hand.</p><div class="kv-list">${circ.map((p) => {
        const src = MOT_CIRCUIT_FROM_MODEL[p.key];
        const mv = src && th[src[0]] != null && th[src[0]] !== "" ? Number(th[src[0]]) * src[1] : null;
        const val = mv != null ? fmt(mv, mv >= 100 ? 1 : 4).replace(/\.?0+$/, "") : (P[p.key] !== "" && P[p.key] != null ? P[p.key] : "—");
        return `<div class="kv"><span>${esc(p.label)}${p.unit ? ` <em>${esc(p.unit)}</em>` : ""}</span><b class="mono">${esc(String(val))}</b></div>`;
      }).join("")}</div>`
    : `<p class="hint">Empty fields take generic values. Loading a model fills them from the model.</p>${circ.map((p) => archParamField(p, n)).join("")}`;
  return `<div class="props-head"><span class="badge" style="color:${t.color}">${esc(t.label)}</span><h2>${esc(n.name)}</h2>
      <span class="muted">${esc(t.category)} · ac (ac3), shaft (mech)${n.same ? ` · identical group «${esc(n.same)}»` : ""}</span></div>
    ${motFormHtml(n)}
    ${motSec("component", "Component", `${esc(n.name)} · ${d.rot(n)}°${n.same ? " · identical" : ""}`, archComponentFields(n, d) + sameField(n, t))}
    ${motSec("envelope", "Torque envelope", envSum, groups)}
    ${motSec("operation", "Converter and braking", motOpSummary(n), motOpHtml(n))}
    ${motSec("effmap", "Efficiency map", m ? "check of the loss data of the model" : "needs a model", m ? `<div id="motEff"><p class="hint">Calculated when this section is opened.</p></div>`
      : '<p class="hint">Load the model of the motor above to see its efficiency map and the losses along the torque envelope.</p>')}
    ${motSec("limits", "Temperature limits", limSum, motLimitsHtml(n))}
    ${motSec("circuit", "Equivalent circuit (harmonics)", th ? "from the model · read-only" : "editable · empty = generic", circBody)}
    <div class="row"><button type="button" class="btn danger" id="archDel">Delete component</button></div>`;
}

/* Efficiency map in the form (REQ-THERM-045, REQ-VEH-011), calculated when its section is open. */
async function motEffMap(n) {
  const box = $("motEff");
  if (!box || !motSecOpen("effmap") || box.dataset.done === n.id + "|" + (S.ui.thPat || "")) return;
  box.dataset.done = n.id + "|" + (S.ui.thPat || "");
  box.innerHTML = '<p class="hint">Calculating…</p>';
  let r;
  try { r = await api("/api/thermal/motor_check", { project: S.project, motor: n.id, pattern: S.ui.thPat || null }); }
  catch (e) { if ($("motEff")) $("motEff").innerHTML = `<div class="banner error">${esc(e.message)}</div>`; return; }
  const b = $("motEff");
  if (!b) return;
  const pats = Object.keys((motData(n) || {}).harmonic || {});
  const cur = S.ui.thPat || (n.params || {}).pulse_pattern || pats[0];
  b.innerHTML = (pats.length > 1 ? `<label class="field"><span>Pulse pattern</span><select data-motpat>${pats.map((p) => `<option ${p === cur ? "selected" : ""}>${esc(p)}</option>`).join("")}</select></label>` : "")
    + figHtml(r.figure) + `<div class="table-wrap"><table class="table compact"><thead><tr><th>Mode</th><th class="num">rpm</th><th class="num">N·m</th><th class="num">A</th><th class="num">kW</th><th class="num">Losses kW</th><th class="num">η</th></tr></thead><tbody>
    ${r.envelope.map((x) => `<tr><td>${esc(x.mode)}</td><td class="num">${fmt(x.n, 0)}</td><td class="num">${fmt(x.T, 0)}</td><td class="num">${fmt(x.I1, 0)}</td><td class="num">${fmt(x.P_mech_kW, 1)}</td><td class="num">${fmt(x.P_loss_kW, 2)}</td><td class="num">${x.eta == null ? "—" : fmt(x.eta, 3)}</td></tr>`).join("")}</tbody></table></div>`;
  b.dataset.done = n.id + "|" + (S.ui.thPat || "");
  const sel = b.querySelector("[data-motpat]");
  if (sel) sel.addEventListener("change", (ev) => { ev.stopPropagation(); S.ui.thPat = sel.value; motEffMap(n); });
}

/* A section opened or closed, in the form or in its read-only view: remembered, and the source form follows. */
document.addEventListener("toggle", (ev) => {
  const el = ev.target;
  if (!(el instanceof HTMLElement) || !el.matches("details.msec")) return;
  const k = el.dataset.msec;
  (S.ui.motSec = S.ui.motSec || { ...MOT_SECS })[k] = el.open;
  const src = document.querySelector(`#archProps details.msec[data-msec="${k}"]`);
  if (src && src !== el && src.open !== el.open) src.open = el.open;
  if (k === "effmap" && el.open) {
    const d = S.ui.diagram, n = d && d.sel && d.sel.kind === "node" ? d.node(d.sel.id) : null;
    if (n && n.type === "traction_motor") motEffMap(n);
  }
}, true);
