/* ================================================================== compare with another software (REQ-PERF-095)
   Simulations › Compare › «With another software»: columns copied in Excel are pasted with Ctrl+V; the tool proposes
   what each column is and its unit, and plots the cycle on top of a SimTool case. A motor cycle (time · rpm · torque)
   is turned into vehicle speed and effort with the gear ratio, gear efficiency, wheel diameter and motors of the
   other software; a vehicle-level cycle (time · km/h · effort) is compared as it is. The cycles stay in the project. */

const EXT_ROLE = [["time", "Time"], ["speed", "Speed"], ["torque", "Torque per motor"], ["effort", "Tractive effort"],
  ["power", "Battery power"], ["cell", "Cell temperature"], ["soc", "SOC"], ["ignore", "— not used —"]];
const EXT_UNITS = { time: ["s", "ms", "min", "h"], speed_motor: ["rpm", "rad/s"], speed_vehicle: ["km/h", "m/s"], torque: ["N·m", "kN·m"], effort: ["kN", "N"],
  power: ["kW", "W", "MW"], cell: ["°C", "K"], soc: ["%", "p.u."] };
const EXT_KIND = { motor: "Motor cycle", vehicle: "Vehicle level", battery: "Traction battery" };
/* the roles each kind offers (REQ-PERF-102: the traction battery has its own) */
const EXT_KIND_ROLES = { motor: ["time", "speed", "torque", "ignore"], vehicle: ["time", "speed", "effort", "ignore"], battery: ["time", "power", "cell", "soc", "ignore"] };
const EXT_KIND_HINT = { motor: "time · motor speed · torque of one motor (+ traction, − braking)", vehicle: "time · vehicle speed · tractive effort of the vehicle (+ traction, − braking)",
  battery: "time · power at the battery terminals (+ discharge, − charge) · cell temperature · SOC; time and at least one of the others" };

function extCycles() {
  const p = S.project.performance;
  return p.external_cycles || (p.external_cycles = []);
}
function extUi() { return S.ui.ext || (S.ui.ext = { paste: null, sel: null, res: {} }); }
function extColor() { const p = plotSeries(); return { sim: p[0], other: p[1 % p.length] }; }

function extUnitList(role, kind) {
  if (role === "speed") return EXT_UNITS[kind === "motor" ? "speed_motor" : "speed_vehicle"];
  return role === "ignore" ? [] : EXT_UNITS[role] || [];
}

/* Whole «With another software» view inside the Compare card. */
function extHtml() {
  const u = extUi(), cyc = extCycles();
  if (!u.sel || !cyc.some((c) => c.id === u.sel)) u.sel = cyc.length ? cyc[cyc.length - 1].id : null;
  const showPaste = u.paste || !cyc.length || u.adding;
  const list = cyc.length ? `<div class="card-body ext-list"><div class="label">Cycles of other software in this project</div><div class="chips-check">
      ${cyc.map((c) => `<button type="button" class="chip-check${!showPaste && c.id === u.sel ? " on" : ""}" data-extsel="${esc(c.id)}"><i class="cmp-sw" style="background:${extColor().other}"></i>${esc(c.name)} <span class="muted">· ${esc(EXT_KIND[c.kind] || "")} · vs ${esc(c.case || "—")}</span></button>`).join("")}
      <button type="button" class="btn small ${showPaste ? "" : "primary"}" data-extnew ${showPaste ? "disabled" : ""}>＋ Paste another cycle</button></div></div>` : "";
  return list + (showPaste ? extPasteHtml() : extViewHtml(cyc.find((c) => c.id === u.sel)));
}

function extPasteHtml() {
  const u = extUi(), p = u.paste;
  const zone = `<div class="ext-drop${p ? " small" : ""}" id="extZone" tabindex="0" role="button" aria-label="Paste the columns copied in Excel here">
      <div class="ext-drop-ic" aria-hidden="true"><svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="2" width="8" height="4" rx="1"/><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/><path d="M9 12h6M9 16h6"/></svg></div>
      <div><div class="ext-drop-t">${p ? "Paste again to replace these columns" : "Copy the columns in Excel and press <kbd>Ctrl</kbd>+<kbd>V</kbd>"}</div>
      ${p ? "" : `<div class="ext-drop-s"><b>Motor cycle</b>: time · motor speed · torque per motor &nbsp;or&nbsp; <b>Vehicle level</b>: time · speed · tractive effort &nbsp;or&nbsp; <b>Traction battery</b>: time · power · cell temperature · SOC.<br>With or without headers, decimal point or comma, any column order: the tool finds what each column is and you can change it.</div>
        <div class="ext-sample" aria-hidden="true"><table><tr><th>Time [s]</th><th>Speed [rpm]</th><th>Torque [Nm]</th></tr><tr><td>0</td><td>0</td><td>2450</td></tr><tr><td>0,5</td><td>38</td><td>2450</td></tr><tr><td>1</td><td>77</td><td>2448</td></tr><tr><td>…</td><td>…</td><td>…</td></tr></table></div>`}</div>
      <textarea id="extTa" class="ext-ta" aria-hidden="true" tabindex="-1"></textarea></div>`;
  if (!p) return `<div class="card-body">${zone}${extCycles().length ? '<div class="row" style="margin-top:8px"><button type="button" class="btn small" data-extcancel>Cancel</button></div>' : ""}</div>`;
  const r = p.res, kind = r.kind;
  const ok = (S.cache["perf.results"] ? S.cache["perf.results"].data.cases.filter((x) => !x.error) : []);
  const cases = ok.length ? ok : perfActive();
  const caseSel = p.case || S.ui.prFocus || (cases[0] || {}).id || "";
  const cols = r.columns.map((c, j) => {
    const role = r.roles[j], units = extUnitList(role, kind);
    return `<th><div class="ext-col-h" title="${esc(c.header || "")}">${esc(c.header || `Column ${j + 1}`)}</div>
      <select data-extrole="${j}" aria-label="What column ${j + 1} is">${EXT_ROLE.filter(([k]) => (EXT_KIND_ROLES[kind] || EXT_KIND_ROLES.motor).includes(k)).map(([k, l]) => `<option value="${k}" ${k === role ? "selected" : ""}>${l}</option>`).join("")}</select>
      ${units.length ? `<select data-extunit="${role}" aria-label="Unit of the ${role}">${units.map((x) => `<option ${x === r.units[role] ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>` : '<span class="muted small">not used</span>'}</th>`;
  }).join("");
  const rows = [0, 1, 2, 3, 4].filter((i) => r.columns[0].first[i] != null).map((i) => `<tr>${r.columns.map((c, j) => `<td class="num${r.roles[j] === "ignore" ? " muted" : ""}">${fmt(c.first[i], 3)}</td>`).join("")}</tr>`).join("");
  const range = `<tr class="ext-range">${r.columns.map((c) => `<td class="num muted small">${fmt(c.min, 2)} … ${fmt(c.max, 2)}</td>`).join("")}</tr>`;
  return `<div class="card-body">${zone}
    <div class="ext-read"><span class="tag ok">${r.rows} rows read</span>${r.skipped ? `<span class="tag warn">${r.skipped} rows left out (not numbers or empty cells)</span>` : ""}${r.header_rows ? `<span class="muted">${r.header_rows} header row${r.header_rows > 1 ? "s" : ""} used to find the columns</span>` : '<span class="muted">no headers: columns found from their order and values</span>'}</div>
    <div class="row ext-kind"><span class="label" style="margin:0">These columns are</span><div class="seg">${Object.entries(EXT_KIND).map(([k, l]) => `<button type="button" data-extkind="${k}" class="${kind === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <span class="hint" style="margin:0">${EXT_KIND_HINT[kind] || ""}</span></div>
    <div class="table-wrap"><table class="table compact ext-cols"><thead><tr>${cols}</tr></thead><tbody>${rows}${range}</tbody></table></div>
    ${r.error ? `<div class="banner warn">${esc(r.error)}</div>` : ""}
    <div class="form two-col ext-form"><label class="field"><span>Name</span><input type="text" id="extName" value="${esc(p.name || "Other software")}" placeholder="e.g. Supplier X, cycle C-01"></label>
      <label class="field"><span>Compare with the SimTool case</span><select id="extCase">${cases.map((c) => `<option value="${esc(c.id)}" ${c.id === caseSel ? "selected" : ""}>${esc(c.id)} · ${esc(c.name || "")}</option>`).join("")}</select></label></div>
    <div class="row"><button type="button" class="btn primary" data-extadd ${r.error || !cases.length ? "disabled" : ""}>Add and compare</button><button type="button" class="btn" data-extcancel>Cancel</button>
      ${!cases.length ? '<span class="hint">Add a simulation case first.</span>' : ""}</div></div>`;
}

function extParamsHtml(c, fb) {
  const pr = c.params || {};
  const f = (k, lab, help, d) => `<label class="field"><span>${esc(lab)} ${helpBtn(help)}</span><input type="text" inputmode="decimal" data-extp="${k}" value="${esc(pr[k] ?? "")}" placeholder="${fb && fb[k] != null ? `${fmt(fb[k], d)} (SimTool)` : ""}"></label>`;
  return `<div class="card-body ext-params"><div class="label">Data of the other software for this motor cycle <span class="muted">· empty = the value of the SimTool vehicle</span></div>
    <div class="form four-col">${f("ratio", "Gear ratio", "Gear ratio used by the other software (motor speed / wheel speed).", 3)}
      ${f("eta_gear", "Gear efficiency", "Gearbox efficiency used by the other software, 0 to 1 (e.g. 0.975). Effort = torque × ratio × motors / radius × efficiency in traction, ÷ efficiency in braking.", 3)}
      ${f("wheel_mm", "Wheel diameter (mm)", "Wheel diameter used by the other software, in mm.", 0)}
      ${f("motors", "Motors in traction", "Number of motors the torque of the cycle applies to (motors pulling in that case).", 0)}</div></div>`;
}

function extViewHtml(c) {
  if (!c) return "";
  const u = extUi(), res = u.res[c.id];
  const ok = (S.cache["perf.results"] ? S.cache["perf.results"].data.cases.filter((x) => !x.error) : []);
  const cases = ok.length ? ok : perfActive();
  const col = extColor();
  const head = `<div class="card-body ext-head"><div class="form four-col">
      <label class="field"><span>Name</span><input type="text" data-extf="name" value="${esc(c.name)}"></label>
      <label class="field"><span>Compare with the SimTool case</span><select data-extf="case">${cases.map((x) => `<option value="${esc(x.id)}" ${x.id === c.case ? "selected" : ""}>${esc(x.id)} · ${esc(x.name || "")}</option>`).join("")}</select></label>
      <label class="field"><span>Time shift (s) ${helpBtn("Added to the time of the pasted cycle, to align its start with the SimTool case. Negative moves it to the left.")}</span><input type="text" inputmode="decimal" data-extf="shift_s" value="${esc(c.shift_s ?? 0)}"></label>
      <div class="field"><span>&nbsp;</span><div class="row" style="margin:0"><span class="tag">${esc(EXT_KIND[c.kind])} · ${c.rows || c.t.length} rows</span><button type="button" class="btn small danger" data-extdel>Delete</button></div></div></div></div>
    ${c.kind === "motor" ? extParamsHtml(c, res && res.params) : ""}${c.kind === "battery" ? extBatteryHtml(c, res) : ""}`;
  if (!res) return head + '<div class="card-body"><p class="empty">Comparing…</p></div>';
  if (res.error) return head + `<div class="card-body"><div class="banner error">${esc(res.error)}</div></div>`;
  const v = (x, d, unit) => x == null ? "—" : unit === "s" ? mmss(x) : fmt(x, d);
  const table = `<div class="table-wrap"><table class="table cmp-table ext-fig"><thead><tr><th>Result</th><th class="num"><i class="cmp-sw" style="background:${col.sim}"></i>SimTool<br><span class="muted">${esc(res.case.id)}</span></th><th class="num"><i class="cmp-sw" style="background:${col.other}"></i>${esc(c.name)}<br><span class="muted">${esc(EXT_KIND[c.kind])}</span></th><th class="num">Difference<br><span class="muted">other − SimTool</span></th></tr></thead><tbody>
    ${res.rows.map((x) => `<tr><td>${esc(x.label)}${x.unit === "s" ? "" : ` (${esc(x.unit)})`}</td><td class="num">${v(x.simtool, x.dec, x.unit)}</td><td class="num">${v(x.other, x.dec, x.unit)}</td>
      <td class="num">${x.diff == null ? "—" : Math.abs(x.diff) < 1e-9 ? '<span class="muted">=</span>' : `<span class="cmp-d ${x.pct != null && Math.abs(x.pct) > 5 ? "ext-big" : ""}">${x.diff > 0 ? "+" : "−"}${x.unit === "s" ? mmss(Math.abs(x.diff)) : fmt(Math.abs(x.diff), x.dec)}${x.pct != null ? ` · ${x.pct > 0 ? "+" : ""}${fmt(x.pct, 1)} %` : ""}</span>`}</td></tr>`).join("")}</tbody></table></div>
    <p class="hint" style="padding:0 14px">${c.kind === "battery" ? `SimTool = thermal run of ${esc((res.battery || {}).name || "the traction battery")} in ${esc(res.case.id)} (settings of Performance › Thermal and of the case; load cycle: ${esc(res.repeat || "one time")}). Power at the battery terminals, + discharge.` : `SimTool effort = effort of the motors at the wheel (traction − electric brake), without the friction brake.${c.kind === "motor" ? " The other software's vehicle speed and effort come from its motor cycle with the data above." : ""}`} Differences above 5 % are marked.</p>`;
  return head + table + `<div class="card-body"><div id="extPlots" class="cmp-plots"></div></div>`;
}

/* REQ-PERF-102: which traction battery of the vehicle is compared (only when there are several) */
function extBatteryHtml(c, res) {
  const bs = (res && res.batteries) || [];
  if (bs.length < 2) return "";
  return `<div class="card-body ext-params"><div class="form four-col"><label class="field"><span>Traction battery of SimTool</span><select data-extf="battery">${bs.map((b) => `<option value="${esc(b.id)}" ${b.id === (res.battery || {}).id ? "selected" : ""}>${esc(b.name)}</option>`).join("")}</select></label></div></div>`;
}

function extPlotSpecs(c, res) {
  const col = extColor(), S1 = res.simtool, S2 = res.other;
  const pair = (id, title, ylabel, k, xk = "t", xlabel = "Time (s)", dots = false) => ({
    id: `ext_${id}`, title, xlabel, ylabel, height: 260, legend: true,
    series: [{ name: `SimTool ${res.case.id}`, x: S1[xk], y: S1[k], color: col.sim, width: 1.6, dots },
      { name: c.name, x: S2[xk], y: S2[k], color: col.other, width: 1.6, dash: "6 3", dots }],
  });
  if (c.kind === "battery") {
    const two = (id, title, ylabel, k) => { const sp = pair(id, title, ylabel, k); sp.series = sp.series.filter((x) => x.y); return sp; };
    return [two("P", "Power at the battery terminals (+ discharge)", "Power (kW)", "P"), two("T", "Cell temperature", "Temperature (°C)", "T"),
      two("soc", "State of charge", "SOC (%)", "soc")].filter((sp) => sp.series.length > 1);
  }
  const out = [pair("v", "Vehicle speed", "Speed (km/h)", "v"), pair("F", "Effort of the motors at the wheel", "Effort (kN)", "F"),
    pair("Fv", "Effort against speed (operating points)", "Effort (kN)", "F", "v", "Speed (km/h)", true)];
  if (res.motor) out.push(pair("n", "Motor speed", "Motor speed (rpm)", "n"), pair("T", "Torque per motor", "Torque (N·m)", "T"));
  return out;
}

async function extCompare(c, quiet) {
  const u = extUi();
  try { u.res[c.id] = await api("/api/perf/external_compare", { project: S.project, cycle: c }); }
  catch (e) { u.res[c.id] = { error: e.message }; if (!quiet) toast(e.message, "error"); }
}

async function extDraw() {
  const box = $("extBox");
  if (!box) return;
  const u = extUi();
  box.innerHTML = extHtml();
  extBind(box);
  const c = !u.paste && !u.adding ? extCycles().find((x) => x.id === u.sel) : null;
  if (c && !u.res[c.id]) { await extCompare(c, true); if ($("extBox") === box && u.sel === c.id) { box.innerHTML = extHtml(); extBind(box); } else return; }
  const res = c && u.res[c.id];
  if (res && !res.error && $("extPlots")) {
    const specs = extPlotSpecs(c, res);
    $("extPlots").innerHTML = specs.map((sp) => `<div class="fig"><div class="fig-head"><span>${esc(sp.title)}</span></div>${iplotHtml(sp)}</div>`).join("");
    specs.forEach((sp) => iplotMount(sp.id));
  }
}

async function extRead(text, opts = {}) {
  const u = extUi();
  const prev = u.paste || {};
  try {
    const res = await api("/api/perf/external_read", { text, kind: opts.kind, roles: opts.roles, units: opts.units });
    u.paste = { text, res, name: opts.keep ? prev.name : null, case: opts.keep ? prev.case : null };
    u.adding = true;
  } catch (e) { toast(e.message, "error"); return; }
  extDraw();
}

function extNewId() {
  const used = new Set(extCycles().map((c) => c.id));
  let i = 1; while (used.has(`ext${i}`)) i++;
  return `ext${i}`;
}

function extBind(box) {
  const u = extUi();
  box.querySelectorAll("[data-extsel]").forEach((b) => b.onclick = () => { u.sel = b.dataset.extsel; u.paste = null; u.adding = false; extDraw(); });
  const nb = box.querySelector("[data-extnew]"); if (nb) nb.onclick = () => { u.adding = true; u.paste = null; extDraw(); };
  box.querySelectorAll("[data-extcancel]").forEach((b) => b.onclick = () => { u.paste = null; u.adding = false; extDraw(); });
  const zone = $("extZone"), ta = $("extTa");
  if (zone) {
    zone.onclick = () => { ta.focus(); toast("Now press Ctrl+V to paste the columns copied in Excel", "info"); };
    zone.onkeydown = (ev) => { if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "v") ta.focus(); };
    if (!u.paste) setTimeout(() => { if (document.activeElement === document.body) zone.focus(); }, 0);
  }
  const p = u.paste;
  if (p) {
    const cur = () => ({ kind: p.res.kind, roles: p.res.roles.slice(), units: { ...p.res.units }, keep: true });
    const keepForm = () => { if ($("extName")) p.name = $("extName").value; if ($("extCase")) p.case = $("extCase").value; };
    box.querySelectorAll("[data-extkind]").forEach((b) => b.onclick = () => { keepForm(); extRead(p.text, { kind: b.dataset.extkind, keep: true }); });
    box.querySelectorAll("[data-extrole]").forEach((s) => s.onchange = () => {
      keepForm();
      const o = cur(), j = Number(s.dataset.extrole), r = s.value;
      if (r !== "ignore") o.roles = o.roles.map((x, i) => (i !== j && x === r ? "ignore" : x));   // one column per role
      o.roles[j] = r;
      delete o.units[r];                                          // the unit of the header of the new column wins
      extRead(p.text, o);
    });
    box.querySelectorAll("[data-extunit]").forEach((s) => s.onchange = () => { keepForm(); const o = cur(); o.units[s.dataset.extunit] = s.value; extRead(p.text, o); });
    const add = box.querySelector("[data-extadd]");
    if (add) add.onclick = () => {
      const cy = p.res.cycle;
      if (!cy) return;
      const c = { id: extNewId(), name: ($("extName").value || "Other software").trim(), kind: cy.kind, case: $("extCase").value, shift_s: 0,
        params: {}, units: cy.units, rows: cy.rows, t: cy.t };
      if (cy.kind === "battery") ["power", "cell", "soc"].forEach((k) => { if (cy[k]) c[k] = cy[k]; });
      else Object.assign(c, { speed: cy.speed, load: cy.load });
      histNext(`paste the cycle «${c.name}»`);
      extCycles().push(c);
      markDirty("perf.external");
      u.sel = c.id; u.paste = null; u.adding = false;
      extDraw();
    };
  }
  const c = extCycles().find((x) => x.id === u.sel);
  if (!c || u.paste || u.adding) return;
  box.querySelectorAll("[data-extf]").forEach((inp) => inp.onchange = () => {
    const k = inp.dataset.extf;
    let val = inp.value;
    if (k === "shift_s") { val = Number(String(val).replace(",", ".")); if (!Number.isFinite(val)) { toast("Time shift: give a number of seconds", "warn"); return; } }
    if (k === "name") val = val.trim() || "Other software";
    histNext(`change the cycle «${c.name}»`);
    c[k] = val;
    markDirty("perf.external");
    delete u.res[c.id];
    extDraw();
  });
  box.querySelectorAll("[data-extp]").forEach((inp) => inp.onchange = () => {
    const k = inp.dataset.extp, raw = String(inp.value).trim().replace(",", ".");
    c.params = c.params || {};
    histNext(`change the data of «${c.name}»`);
    if (raw === "") delete c.params[k];
    else { const v = Number(raw); if (!Number.isFinite(v)) { toast("Give a number", "warn"); return; } c.params[k] = v; }
    markDirty("perf.external");
    delete u.res[c.id];
    extDraw();
  });
  const del = box.querySelector("[data-extdel]");
  if (del) del.onclick = () => {
    histNext(`delete the cycle «${c.name}»`);
    S.project.performance.external_cycles = extCycles().filter((x) => x.id !== c.id);
    markDirty("perf.external");
    delete u.res[c.id];
    u.sel = null;
    toast(`Cycle «${c.name}» deleted`, "info", 0, { label: "Undo", fn: undo });
    extDraw();
  };
}

/* Ctrl+V anywhere on the page (outside a field) pastes the columns, whatever has the focus. */
document.addEventListener("paste", (ev) => {
  if (S.route !== "perf.compare" || !S.ui.cmp || S.ui.cmp.mode !== "ext" || !$("extBox")) return;
  const t = ev.target;
  const inField = t && t.closest && t.closest("input, select, textarea:not(.ext-ta), [contenteditable]");
  if (inField) return;
  const u = extUi();
  if (!(u.adding || u.paste || !extCycles().length)) { u.adding = true; }
  const text = (ev.clipboardData || window.clipboardData).getData("text");
  ev.preventDefault();
  extRead(text, {});
});
