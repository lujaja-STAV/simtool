/* Motor converter (REQ-HARM-040…042): the form of the component in the architecture. Its model (.simconv) at the top with
   the modulation ranges against the fundamental frequency, then folding sections like the motor form (motSec). With a model
   its values are read-only; without one they are typed here and «Save as .simconv…» makes the file. */
"use strict";

const CV_POWER = ["topology", "dead_time_us", "min_pulse_us", "V_ce0_V", "r_ce_mohm", "V_f0_V", "r_f_mohm", "C_dc_mF", "ESR_mohm", "ESL_nH"];
const CV_CONTROL = ["sampling", "sampling_delay", "dc_compensation", "control_bw_Hz", "current_bw_Hz", "damping_S"];
const CV_UNIT = ["carrier_group", "carrier_phase_deg", "speed_factor", "cable_R_mohm", "cable_L_uH"];
const CV_MODEL_KEYS = [...CV_POWER, ...CV_CONTROL, "modulation_table", "pulse_patterns"];
const CV_SAMPLING = { natural: "Natural", symmetrical: "Regular symmetrical", asymmetrical: "Regular asymmetrical" };
const CV_HELP = {
  sampling: "How the control updates the references. Natural: continuously (nothing known of the control). Regular symmetrical: once per carrier period, at its peak. Regular asymmetrical: twice, at the peak and the valley, the usual one in digital controls.",
  sampling_delay: "Updates between the measurement and the new reference: 1 in most digital controls. The mean lag is compensated at the fundamental, as real controls do. Not used with natural sampling.",
  carrier_group: "Converters whose carriers are synchronised share a name and add as phasors (interleaving). Empty: independent carrier.",
};
const CV_ASSUMED = [["dead_time_us,min_pulse_us", "Dead time and minimum pulse"], ["V_ce0_V,r_ce_mohm,V_f0_V,r_f_mohm", "Semiconductor drops"],
  ["modulation", "Modulation ranges"], ["patterns", "Pulse patterns"], ["sampling", "Sampling"], ["control_bw_Hz,current_bw_Hz,damping_S,dc_compensation", "Control"]];

function cvModel(n) { return (n.params || {}).converter_model || null; }
function cvPatterns(n) { const m = cvModel(n); return (m ? m.patterns : (n.params || {}).pulse_patterns) || {}; }
function cvTopology(n) { const m = cvModel(n); return m ? m.power.topology : (n.params || {}).topology || "2L"; }
function cvSpread(n, t, keys) { for (const k of keys) sameSpread(n, t, k); }

function converterForm(n, t, d) {
  const m = cvModel(n), P = n.params, lib = (S.cache["cv.library"] || {}).data || [];
  const field = (k) => { const p = t.params.find((x) => x.key === k); return p ? archParamField({ ...p, help: CV_HELP[k] || p.help }, n) : ""; };
  const ro = (keys) => `<div class="kv-list">${keys.map((k) => {
    const p = t.params.find((x) => x.key === k), v = { ...m.power, ...(m.control || {}), sampling: (m.sampling || {}).method, sampling_delay: (m.sampling || {}).delay }[k];
    const o = (p.options || []).find(([a]) => a === v);
    return `<div class="kv"><span>${esc(p.label)}${p.unit ? ` <em>${esc(p.unit)}</em>` : ""}</span><b class="mono">${v == null ? '<span class="muted">generic</span>' : esc(o ? o[1] : String(v))}</b></div>`;
  }).join("")}</div>`;
  const from = m ? "from the model · read-only" : "";
  const src = (m && m.source) || {};
  const pats = Object.entries(cvPatterns(n));
  const car = t.params.find((p) => p.kind === "car");
  const smp = m ? m.sampling || { method: "natural" } : { method: P.sampling || "natural", delay: P.sampling_delay ?? 1 };
  return `<div class="props-head"><span class="badge" style="color:${t.color}">${esc(t.label)}</span><h2>${esc(n.name)}</h2>
      <span class="muted">${esc(t.category)} · dc (dc), ac (ac3)${n.same ? ` · identical group «${esc(n.same)}»` : ""}</span></div>
    <fieldset class="cv-model"><legend>Converter model ${helpBtn("The .simconv file holds what belongs to the converter type: power stage, modulation by fundamental frequency, pulse patterns, sampling, control and the source of the data. It is checked completely and copied into this component, so the project opens on any computer. The line filter, the DC link and the motor are other components of the architecture.")}</legend>
      ${m ? `<div class="cv-name">${m.supplier ? `<span class="muted" data-notr>${esc(m.supplier)}</span>` : ""}<b data-notr>${esc(m.name)}</b>${src.revision ? ` <span class="tag" data-notr>rev. ${esc(src.revision)}</span>` : ""}</div>`
        : '<p class="hint">No model loaded: the values below are used, and what is empty takes a generic value.</p>'}
      <div class="row wrap"><button type="button" class="btn small primary" data-cv="load">Load .simconv model</button>
        ${m ? '<button type="button" class="btn small" data-cv="export">Export…</button><button type="button" class="btn small" data-cv="detach">Edit as own data</button><button type="button" class="btn small danger" data-cv="remove">Remove</button>'
          : '<button type="button" class="btn small" data-cv="make">Save as .simconv…</button>'}</div>
      ${lib.length ? libPickHtml("converter", lib, m && m.name) : ""}
      <div id="cvStrip"></div><div id="cvCheck"></div></fieldset>
    ${motSec("cvComp", "Component", `${esc(n.name)} · ${esc(String(P.P_kW ?? ""))} kW${n.same ? " · identical" : ""}`,
      archComponentFields(n, d) + ["P_kW", ...(m ? [] : ["f_sw_Hz"]), "efficiency"].map(field).join("") + (car ? archParamField(car, n) : "") + sameField(n, t))}
    ${m ? "" : motSec("cvMod", "Modulation", "by fundamental frequency", field("modulation_table"))}
    ${motSec("cvPat", "Pulse patterns", pats.length ? pats.map(([k, p]) => `${esc(k)}${p.origin === "calculated" ? " (calculated)" : ""}`).join(" · ") : "none", cvPatHtml(n, !m))}
    ${motSec("cvPower", "Power stage", from || `dead time ${esc(String(P.dead_time_us ?? 3))} µs`, m ? ro(CV_POWER) : `<div class="mgrid cv-fields">${CV_POWER.map(field).join("")}</div>`)}
    ${motSec("cvCtl", "Sampling and control", `${CV_SAMPLING[smp.method] || ""}${smp.method !== "natural" ? ` · delay ${esc(String(smp.delay ?? 1))}` : ""}`, m ? ro(CV_CONTROL) : `<div class="mgrid cv-fields">${CV_CONTROL.map(field).join("")}</div>`)}
    ${m ? motSec("cvSrc", "Origin of the data", (src.assumed || []).length ? `${src.assumed.length} assumed values` : esc(src.document || "not given"),
      `<div class="kv-list">${[["document", "Document"], ["revision", "Revision"], ["date", "Date"], ["notes", "Notes"]].filter(([k]) => src[k]).map(([k, l]) => `<div class="kv"><span>${l}</span><b data-notr>${esc(src[k])}</b></div>`).join("")}
        <div class="kv"><span>Assumed values (not from the supplier)</span><b data-notr>${esc((src.assumed || []).join(", ") || "—")}</b></div></div>`) : ""}
    ${motSec("cvUnit", "This converter", "what changes from one unit to another", CV_UNIT.map(field).join(""))}
    <p class="hint">The line filter and the DC link are not part of the model: they are components of the architecture, because several converters can share them.</p>
    <div class="row"><button type="button" class="btn danger" id="archDel">Delete component</button></div>`;
}

/* ---------------------------------------------------------------- modulation strip */
const CV_COLOR = (i) => plotSeries()[i % plotSeries().length];

function cvStripSvg(ranges) {
  const W = 760, H = 90, last = ranges[ranges.length - 1];
  const fMax = Math.max(last.from_Hz * 1.3, last.from_Hz + 20, 60), X = (f) => 6 + f / fMax * (W - 12);
  const box = ranges.map((r, i) => {
    const a = X(r.from_Hz), b = X(r.to_Hz ?? fMax), w = b - a - 2, c = CV_COLOR(i), mid = (a + b) / 2;
    const name = r.modulation === "pattern" ? r.pattern : { svpwm: "SVPWM", spwm: "SPWM", spwm3: "SPWM + 3rd", sync: "Synchronous", sixstep: "Six-step", she: "Fixed angles" }[r.modulation] || r.modulation.toUpperCase();
    const sub = r.pulses ? tr(`${r.pulses} pulses`) : r.f_sw_Hz ? `${fmt(r.f_sw_Hz, 0)} Hz` : "";
    const fit = (s) => (s.length * 6.8 < w - 6 ? s : (w > 60 ? s.slice(0, Math.floor((w - 12) / 6.8)) + "…" : ""));
    return `<g><title>${esc(r.label)}: ${fmt(r.from_Hz, 0)} – ${r.to_Hz == null ? "max" : fmt(r.to_Hz, 0)} Hz</title><rect x="${a + 1}" y="6" width="${Math.max(w, 1)}" height="46" rx="4" fill="${c}" opacity=".16"/><rect x="${a + 1}" y="6" width="${Math.max(w, 1)}" height="4" rx="2" fill="${c}"/>
      <text class="k" x="${mid}" y="29" text-anchor="middle">${esc(fit(name))}</text><text x="${mid}" y="45" text-anchor="middle">${esc(fit(sub))}</text></g>`;
  }).join("");
  let xp = -99;
  const ticks = ranges.map((r) => { const x = Math.max(X(r.from_Hz), 8); if (x - xp < 26) return ""; xp = x; return `<text x="${x}" y="69" text-anchor="middle">${fmt(r.from_Hz, 0)}</text>`; }).join("");
  return `<svg class="cv-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Modulation against the fundamental frequency" data-notr>${box}${ticks}<text x="${W - 6}" y="${H - 5}" text-anchor="end">${esc(tr("Fundamental frequency (Hz)"))}</text></svg>`;
}

async function cvRefresh(n) {
  if (!$("cvStrip")) return;
  const seq = cvRefresh.seq = (cvRefresh.seq || 0) + 1;
  let r;
  try { r = await api("/api/convmodel/check", { params: n.params }); } catch (e) { r = { problems: [e.message], ranges: [], values: {} }; }
  if (seq !== cvRefresh.seq || !$("cvStrip")) return;
  const v = r.values, f = r.ranges.map((x) => x.f_sw_Hz).filter(Boolean), k = Object.keys(r.patterns || {}).length;
  const fact = (b, s) => `<div><b>${b}</b><span>${s}</span></div>`;
  $("cvStrip").innerHTML = r.ranges.length ? `<div class="cv-kf">${fact(v.topology === "2L" ? "Two-level" : "Three-level NPC", "topology")}
      ${fact(f.length ? `<span data-notr>${[...new Set([Math.min(...f), Math.max(...f)])].map((x) => fmt(x, 0)).join("–")} Hz</span>` : "—", "switching frequency")}
      ${fact(String(k), "pulse patterns")}${fact(`<span data-notr>${esc(String(v.dead_time_us))} µs</span>`, "dead time")}</div>${cvStripSvg(r.ranges)}` : "";
  $("cvCheck").innerHTML = r.problems.length ? `<ul class="bad-list">${r.problems.map((x) => `<li class="bad-text">${esc(x)}</li>`).join("")}</ul>` : "";
}

/* ---------------------------------------------------------------- pulse patterns (REQ-HARM-041) */
function cvPatHtml(n, edit) {
  const pats = cvPatterns(n), names = Object.keys(pats);
  const btns = edit ? `<div class="row wrap"><button type="button" class="btn small" data-cvp="paste">Paste supplier table…</button><button type="button" class="btn small" data-cvp="calc">Calculate pattern…</button></div>` : "";
  if (!names.length) return `<p class="hint">A pulse pattern is a table of switching angles against the modulation index (OPP, SHE). Paste the table of the supplier, or let simtool calculate the pattern with the least current distortion.</p>${btns}`;
  const cur = names.includes(S.ui.cvPat) ? S.ui.cvPat : names[0], p = pats[cur];
  const N = p.rows[0].length - 1;
  return `<div class="row wrap">${names.map((x) => `<button type="button" class="chip-check${x === cur ? " on" : ""}" data-cvpat="${esc(x)}" data-notr>${esc(x)}</button>`).join("")}<span class="grow"></span></div>${btns}
    ${p.origin === "calculated" ? '<div class="banner info">Calculated by simtool: least current distortion with the voltage that the motor needs. It is not data of the supplier.</div>' : ""}
    <div class="cv-pat"><div class="table-wrap cv-rows"><table class="table compact"><thead><tr><th class="num">M</th>${Array.from({ length: N }, (_, i) => `<th class="num" data-notr>α${i + 1} (°)</th>`).join("")}</tr></thead>
      <tbody>${p.rows.map((r, i) => `<tr data-cvrow="${i}" tabindex="0">${r.map((x, j) => `<td class="num">${Number(x).toFixed(j ? 2 : 3)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
      <div id="cvPatView"><p class="hint">Drawing…</p></div></div>
    ${edit && !(n.params.modulation_table || []).some((r) => r.modulation === "pattern" && r.pattern === cur) ? '<p class="hint">Not used yet: choose «Pulse pattern» in one of the ranges of the modulation.</p>' : ""}
    ${edit ? `<div class="row"><button type="button" class="btn small" data-cvp="rename">Rename…</button><button type="button" class="btn small danger" data-cvp="del">Delete pattern</button></div>` : ""}`;
}

function cvWaveSvg(a, start) {
  const W = 400, H = 150, X = (x) => 32 + x / 360 * (W - 48), Y = (y) => 72 - y * 46;
  const e = [...a, ...[...a].reverse().map((x) => 180 - x)];
  const pts = [];                                       // level after each edge, first half period; the second is its opposite
  let v = start === "zero" ? 0 : start === "low" ? -1 : 1;
  const half = [[0, v]];
  for (const x of e) { v = start === "zero" ? (v ? 0 : 1) : -v; half.push([x, v]); }
  for (const s of [1, -1]) half.forEach(([x, y], i) => { const to = i + 1 < half.length ? half[i + 1][0] : 180, o = s > 0 ? 0 : 180; pts.push([x + o, y * s], [to + o, y * s]); });
  return `<svg viewBox="0 0 ${W} ${H}" class="cv-svg" role="img" aria-label="Voltage of one phase"><line x1="32" x2="${W - 16}" y1="72" y2="72" stroke="#D7DBE1"/>
    <polyline points="${pts.map(([x, y]) => `${X(x).toFixed(1)},${Y(y)}`).join(" ")}" fill="none" stroke="${CV_COLOR(0)}" stroke-width="2"/>
    ${[0, 90, 180, 270, 360].map((x) => `<text x="${X(x)}" y="${H - 6}" text-anchor="middle">${x}°</text>`).join("")}<text x="26" y="30" text-anchor="end">+1</text><text x="26" y="122" text-anchor="end">−1</text></svg>`;
}

function cvSpectrumSvg(orders, pct) {
  const W = 400, H = 178, top = Math.max(10, Math.ceil(Math.max(...pct) / 10) * 10), X = (k) => 32 + k / 50 * (W - 44), Y = (y) => 142 - y / top * 126;
  const ticks = [0, 1, 2].map((i) => top * i / 2);
  return `<svg viewBox="0 0 ${W} ${H}" class="cv-svg" role="img" aria-label="Voltage harmonics">${ticks.map((y) => `<line x1="32" x2="${W - 12}" y1="${Y(y)}" y2="${Y(y)}" stroke="#E6E9EE"/><text x="27" y="${Y(y) + 4}" text-anchor="end">${y}</text>`).join("")}
    ${orders.map((k, i) => `<g><title>${k}: ${pct[i].toFixed(1)} %</title><rect x="${X(k) - 3}" y="${Y(pct[i])}" width="6" height="${Math.max(142 - Y(pct[i]), 0)}" rx="2" fill="${CV_COLOR(0)}"/></g>`).join("")}
    ${orders.filter((k) => k % 6 === 5).map((k) => `<text x="${X(k)}" y="158" text-anchor="middle">${k}</text>`).join("")}<text x="${W - 12}" y="174" text-anchor="end">${esc(tr("Harmonic order"))}</text></svg>`;
}

async function cvPatDraw(n) {
  const box = $("cvPatView");
  if (!box) return;
  const pats = cvPatterns(n), names = Object.keys(pats), cur = names.includes(S.ui.cvPat) ? S.ui.cvPat : names[0], p = pats[cur];
  const i = Math.min(S.ui.cvRow ?? Math.floor(p.rows.length / 2), p.rows.length - 1);
  document.querySelectorAll("[data-cvrow]").forEach((r) => r.classList.toggle("sel", Number(r.dataset.cvrow) === i));
  let r;
  try { r = await api("/api/pattern/info", { pattern: p, M: p.rows[i][0] }); } catch (e) { box.innerHTML = `<p class="bad-text">${esc(e.message)}</p>`; return; }
  if ($("cvPatView") !== box) return;
  r.jump_rows.forEach((k) => document.querySelector(`[data-cvrow="${k + 1}"]`)?.classList.add("jump"));
  box.innerHTML = `<div class="mini-head">Voltage of one phase · <span data-notr>M = ${fmt(r.M, 3)}</span></div>${cvWaveSvg(r.angles, p.start || "high")}
    <div class="mini-head">Voltage harmonics (% of the fundamental)</div>${cvSpectrumSvg(r.orders, r.pct)}
    <div class="cv-kf three"><div><b>${fmt(r.distortion_pct, 1)} %</b><span>weighted distortion</span></div><div><b>${r.pulses}</b><span>pulses per period</span></div><div><b data-notr>${fmt(r.M_min, 2)}–${fmt(r.M_max, 2)}</b><span>range of M</span></div></div>
    ${r.jumps.length ? `<p class="hint">The angles jump at M = ${r.jumps.map((x) => fmt(x, 2)).join(", ")}: they are never interpolated across a jump.</p>` : ""}`;
}

async function cvPatAct(kind, n, t, d, types) {
  const pats = n.params.pulse_patterns = { ...(n.params.pulse_patterns || {}) };
  const cur = Object.keys(pats).includes(S.ui.cvPat) ? S.ui.cvPat : Object.keys(pats)[0];
  const done = (msg, keys = ["pulse_patterns"]) => { cvSpread(n, t, keys); d.changed(); archProps(d, types); if (msg) toast(msg); };
  const put = (name, r) => {
    histNext(`pulse pattern ${name} of ${n.name}`);
    pats[name] = r.pattern;
    S.ui.cvPat = name; S.ui.cvRow = null;
    done(`Pulse pattern «${name}»: ${r.pattern.rows.length} rows`);
    if (r.messages.length) modal(`Pulse pattern «${name}»`, `<ul>${r.messages.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>`, [["cancel", "Close", "primary"]]);
  };
  const free = (name) => !pats[name] || confirm(`There is already a pulse pattern «${name}». Replace it?`);
  const top = cvTopology(n);
  if (kind === "del") {
    const used = (n.params.modulation_table || []).some((r) => r.modulation === "pattern" && r.pattern === cur);
    if (!confirm(used ? `The modulation uses the pulse pattern «${cur}». Delete it anyway?` : `Delete the pulse pattern «${cur}»?`)) return;
    histNext(`delete pulse pattern ${cur}`);
    delete pats[cur];
    done();
  } else if (kind === "rename") {
    if (await modal("Rename pulse pattern", `<label class="field"><span>Name</span><input type="text" id="cvName" value="${esc(cur)}"></label>`, [["cancel", "Cancel", "ghost"], ["ok", "Rename", "primary"]]) !== "ok") return;
    const name = modal.values.cvName.trim();
    if (!name || name === cur || !free(name)) return;
    histNext(`rename pulse pattern ${cur}`);
    n.params.pulse_patterns = Object.fromEntries(Object.entries(pats).filter(([k]) => k !== name).map(([k, v]) => [k === cur ? name : k, v]));
    for (const r of n.params.modulation_table || []) if (r.pattern === cur) r.pattern = name;
    S.ui.cvPat = name;
    done("", ["pulse_patterns", "modulation_table"]);
  } else if (kind === "paste") {
    let text = "", name = "", err = "";
    for (;;) {
      const v = await modal("Paste supplier table", `<p>One row per modulation index: first M, then the switching angles of the first quarter of the period. Copy the cells from Excel or the text of a document.</p>
        <label class="field"><span>Name</span><input type="text" id="cvName" value="${esc(name || `OPP ${Object.keys(pats).length + 1}`)}"></label>
        <textarea id="cvText" class="mono cv-paste" rows="10" spellcheck="false" placeholder="1.00  6.01  10.52  76.28  81.89">${esc(text)}</textarea>
        <p class="hint">Degrees or radians, and M referred to half the DC voltage, to six-step or to the end of linear SVPWM: simtool finds it, because the angles must give the voltage of their row.</p>${err ? `<p class="bad-text">${esc(err)}</p>` : ""}`,
      [["cancel", "Cancel", "ghost"], ["ok", "Read the table", "primary"]]);
      if (v !== "ok") return;
      ({ cvText: text, cvName: name } = modal.values);
      name = name.trim() || "OPP";
      try { const r = await api("/api/pattern/paste", { text, topology: top }); if (free(name)) put(name, r); return; } catch (e) { err = e.message; }
    }
  } else if (kind === "calc") {
    const three = top !== "2L";
    const v = await modal("Calculate pattern", `<p>simtool looks for the angles with the least current distortion that give each modulation index.</p>
      <label class="field"><span>Pulses per period</span><select id="cvN">${(three ? [1, 2, 3, 4, 5, 6] : [3, 5, 7, 9, 11, 13, 15]).map((k) => `<option ${k === (three ? 3 : 9) ? "selected" : ""}>${k}</option>`).join("")}</select></label>
      <label class="field"><span>Modulation index from ${helpBtn("M is the peak phase voltage over half the DC voltage: 1.155 is the end of linear SVPWM, 1.273 is six-step. Take the range of the motor in the frequencies where the pattern is used.")}</span><input type="text" id="cvFrom" value="0.90"></label>
      <label class="field"><span>Modulation index to</span><input type="text" id="cvTo" value="1.24"></label><label class="field"><span>Step</span><input type="text" id="cvStep" value="0.02"></label>
      <label class="field"><span>Highest fundamental frequency <em>Hz</em> ${helpBtn("With the minimum pulse of the converter it gives the smallest angle between two edges, so no pulse of the pattern is dropped.")}</span><input type="text" id="cvF" value="150"></label>`,
    [["cancel", "Cancel", "ghost"], ["ok", "Calculate", "primary"]]);
    if (v !== "ok") return;
    const q = Object.fromEntries(["cvN", "cvFrom", "cvTo", "cvStep", "cvF"].map((k) => [k, Number(String(modal.values[k]).replace(",", "."))]));
    if (Object.values(q).some((x) => !(x > 0))) { toast("Every value must be a number above 0", "error"); return; }
    const gap = Math.max(0.5, Number(n.params.min_pulse_us ?? 10) * 1e-6 * q.cvF * 360);
    const r = await job(`Pulse pattern of ${q.cvN} pulses…`, "/api/pattern/calculate", { pulses: q.cvN, M_from: q.cvFrom, M_to: q.cvTo, step: q.cvStep, topology: top, gap_deg: gap });
    if (r && free(`OPP ${q.cvN}`)) put(`OPP ${q.cvN}`, r);
  }
}

/* ---------------------------------------------------------------- the model */
function cvBind(box, n, t, d, types) {
  const done = (keys, msg) => { cvSpread(n, t, keys); d.changed(); archProps(d, types); if (msg) toast(msg); };
  const take = (r) => {
    histNext(`model of ${n.name}`);
    n.params.converter_model = r.model;
    S.cache["cv.library"] = { data: r.library };
    done(["converter_model"], `Model «${r.model.name}» loaded into ${n.name}`);
  };
  const problem = (e) => modal("The model was not loaded", `<p>Nothing was changed. Problems found:</p><pre class="mono" style="white-space:pre-wrap;max-height:50vh;overflow:auto">${esc(e.message)}</pre>`, [["cancel", "Close", "primary"]]);
  const save = async (path, body) => {                   // into the library; asks before replacing a model of the same name
    let r = await api(path, body);
    if (r.exists) {
      if (!confirm(`A model called «${r.name}» is already in the library of this computer. Replace it?`)) return null;
      r = await api(path, { ...body, replace: true });
    }
    return r;
  };
  const file = async (m) => { const b = await busy("Writing the model…", () => api("/api/convmodel/export", { model: m })); if (b) download(b, ftName(m.name.replace(/[^A-Za-z0-9_.-]+/g, "_"), "converter")); };
  const on = (k, fn) => { const b = box.querySelector(`[data-cv="${k}"]`); if (b) b.onclick = fn; };
  on("load", async () => {
    const f = await pickFile(ftAccept("converter"), true);
    if (!f) return;
    try { const r = await save("/api/convmodel/import", { name: f.name, data: f.data }); if (r) take(r); } catch (e) { problem(e); }
  });
  on("export", () => file(cvModel(n)));
  on("remove", () => {
    if (!confirm(`Remove the model from ${n.name}? The library of this computer keeps it.`)) return;
    histNext(`remove the model of ${n.name}`);
    n.params.converter_model = null;
    done(["converter_model"], "Model removed");
  });
  on("detach", async () => {
    const r = await busy("Copying the values…", () => api("/api/convmodel/detach", { model: cvModel(n) }));
    if (!r) return;
    histNext(`edit the EMC data of ${n.name}`);
    for (const k of [...CV_MODEL_KEYS, "f_sw_Hz"]) if (r.params[k] !== undefined) n.params[k] = r.params[k];
    n.params.converter_model = null;
    done([...CV_MODEL_KEYS, "f_sw_Hz", "converter_model"], "The values of the model are now data of this converter: edit them below");
  });
  on("make", async () => {
    let v = { cvName: "", cvSup: "", cvDoc: "", cvRev: "", cvUse: true }, err = "";
    for (;;) {
      const a = await modal("Save as .simconv", `<p>The values of this converter become a model: a file and an entry of the library of this computer.</p>
        <label class="field"><span>Name</span><input type="text" id="cvName" value="${esc(v.cvName)}"></label><label class="field"><span>Supplier</span><input type="text" id="cvSup" value="${esc(v.cvSup)}"></label>
        <label class="field"><span>Document of the data</span><input type="text" id="cvDoc" value="${esc(v.cvDoc)}"></label><label class="field"><span>Revision</span><input type="text" id="cvRev" value="${esc(v.cvRev)}"></label>
        <p>Assumed values (not from the supplier):</p>${CV_ASSUMED.map(([, l], i) => `<label class="check"><input type="checkbox" id="cvAs${i}" ${v[`cvAs${i}`] ? "checked" : ""}> ${l}</label>`).join("")}
        <p></p><label class="check"><input type="checkbox" id="cvUse" ${v.cvUse ? "checked" : ""}> Use the model in this converter</label>${err ? `<pre class="bad-text" style="white-space:pre-wrap">${esc(err)}</pre>` : ""}`,
      [["cancel", "Cancel", "ghost"], ["ok", "Save", "primary"]]);
      if (a !== "ok") return;
      v = modal.values;
      const source = { document: v.cvDoc.trim(), revision: v.cvRev.trim(), date: new Date().toISOString().slice(0, 10),
        assumed: CV_ASSUMED.flatMap(([k], i) => (v[`cvAs${i}`] ? k.split(",") : [])) };
      try {
        const m = (await api("/api/convmodel/make", { params: n.params, name: v.cvName, supplier: v.cvSup, source })).model;
        const r = await save("/api/convmodel/save", { model: m });
        if (!r) continue;
        await file(m);
        S.cache["cv.library"] = { data: r.library };
        if (v.cvUse) take(r); else archProps(d, types);
        return;
      } catch (e) { err = e.message; }
    }
  });
  libPickBind(box, "converter", (S.cache["cv.library"] || {}).data || [], (cvModel(n) || {}).name, async (name) => {
    const r = await busy("Reading the model…", () => api("/api/convmodel/library_get", { name }));
    if (r) take(r);
  });
  box.querySelectorAll("[data-cvpat]").forEach((b) => b.onclick = () => { S.ui.cvPat = b.dataset.cvpat; S.ui.cvRow = null; archProps(d, types); });
  box.querySelectorAll("[data-cvrow]").forEach((r) => { r.onclick = () => { S.ui.cvRow = Number(r.dataset.cvrow); cvPatDraw(n); }; r.onkeydown = (e) => { if (e.key === "Enter") r.click(); }; });
  box.querySelectorAll("[data-cvp]").forEach((b) => b.onclick = () => cvPatAct(b.dataset.cvp, n, t, d, types));
  box.querySelectorAll("[data-arch-param]").forEach((i) => i.addEventListener("change", () => cvRefresh(n)));
  cvRefresh(n);
  cvPatDraw(n);
}

async function cvLibrary() {          // true when the library had to be read (the form is drawn again with it)
  if ((S.cache["cv.library"] || {}).data) return false;
  try { S.cache["cv.library"] = { data: (await api("/api/convmodel/library")).library }; } catch (_) { S.cache["cv.library"] = { data: [] }; }
  return true;
}
