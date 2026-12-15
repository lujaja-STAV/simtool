/* Vehicle pages: axle masses, modes (normal, degraded, boost) and the resulting effort curves. */
"use strict";

const vehLoads = () => S.project.vehicle.load_cases || [];
const vehModes = () => S.project.vehicle.modes || (S.project.vehicle.modes = []);

/* ================================================================== running resistance (REQ-VEH-098) */
const rrFormulas = () => (S.lib || {}).resistance_formulas || [];
const rrFormulaId = (v) => (v.running_resistance || {}).formula || "davis";
/* The formula in use starts with its generic defaults the first time it is chosen (Davis keeps vehicle.davis). */
function vehResistanceDefaults(v) {
  const f = rrFormulas().find((x) => x.id === rrFormulaId(v));
  if (!f || f.store) return;
  const p = ((v.running_resistance || (v.running_resistance = { formula: f.id }))[f.id] ||= {});
  for (const x of f.fields) if (p[x.key] === undefined) p[x.key] = x.default;
  for (const [k, opts] of Object.entries(f.choices || {})) if (p[k] === undefined) p[k] = opts[0][0];
}
function vehResistanceCard(v, info) {
  const F = rrFormulas(), fid = rrFormulaId(v);
  const f = F.find((x) => x.id === fid) || F[0];
  if (!f) return "";
  vehResistanceDefaults(v);
  const base = f.store ? f.store : `running_resistance.${f.id}`;
  const HELP = { curve: "Which curve resistance the simulation adds: the Kb/r term of this formula or the standard-gauge Röckl formula of the tool (then Kb is not used). Never both." };
  const fields = f.fields.map((x) => bound("veh", `${base}.${x.key}`, x.label, x.unit === "–" ? "" : x.unit, { help: HELP[x.key] })).join("") +
    Object.entries(f.choices || {}).map(([k, opts]) => bound("veh", `${base}.${k}`, "Curve resistance", "", { options: opts, help: HELP[k] })).join("");
  const R = (info && info.resistance) || {};
  const curve = R.error ? "" : R.curve === "kb"
    ? (Number(R.Kb_m) ? `Curves: (K<sub>b</sub>/r)·m·g with K<sub>b</sub> = ${fmt(R.Kb_m, 3)} m, instead of the Röckl formula.`
      : `<span class="tag warn">K<sub>b</sub> = 0</span> Curves add no resistance with this formula. Enter K<sub>b</sub>, or choose «Röckl» in Curve resistance to keep the standard one.`)
    : "Curves: Röckl formula (standard gauge), as always.";
  const L = Object.keys(R.loads || {});
  const eq = R.error ? `<p class="hint bad">${esc(R.error)}</p>` : L.length ? `<div class="table-wrap"><table class="table compact rr-eq"><thead><tr><th>Load case</th><th class="num">A <em>kN</em></th><th class="num">B <em>kN/(km/h)</em></th><th class="num">C <em>kN/(km/h)²</em></th><th class="num">R at ${fmt(R.v_ref_kmh, 0)} km/h <em>kN</em></th></tr></thead><tbody>
      ${L.map((l) => { const x = R.loads[l]; return `<tr><td>${esc(l)}</td><td class="num mono">${fmt(x.A_kN, 3)}</td><td class="num mono">${x.B_kN_per_kmh.toPrecision(4)}</td><td class="num mono">${x.C_kN_per_kmh2.toPrecision(4)}</td><td class="num mono"><b>${fmt(x.R_ref_kN, 2)}</b></td></tr>`; }).join("")}</tbody></table></div>` : "";
  return `<div class="card" id="rrCard"><div class="card-head"><span class="card-title">Running resistance</span>${helpBtn("Resistance to motion of the vehicle on straight, level track. Choose the formula; the values of the other formula are kept. The tool adds the gradient force and the curve resistance on top; with a formula that has its own curve term it replaces the Röckl formula, never both.")}</div><div class="form">
      ${bound("veh", "running_resistance.formula", "Formula", "", { options: F.map((x) => [x.id, x.label]) })}
      <div class="rr-formula" aria-label="${esc(f.text)}">${f.html}</div><p class="hint">${esc(f.where)}</p>
      ${fields}
      <p class="hint">${curve}</p></div>
      ${L.length ? `<div class="rr-eq-head muted">Equivalent A + B·v + C·v² per load case (what the simulation uses)</div>${eq}` : eq}</div>`;
}

/* Traction against line voltage: points [U_V, power factor, effort factor] in project.vehicle.line_voltage */
function vehLineVoltagePoints(v) {
  const lv = v.line_voltage || (v.line_voltage = {});
  return lv.points || (lv.points = []);
}
function vehLineVoltageCard(v) {
  const pts = (v.line_voltage && v.line_voltage.points) || [];
  const cell = (i, j) => `<td><input type="text" class="num" data-lv="${i}|${j}" value="${esc(pts[i][j] ?? "")}" aria-label="${["Line voltage (V)", "Power factor (p.u.)", "Effort factor (p.u.)"][j]}"></td>`;
  return `<div class="card" id="lvCard"><div class="card-head"><span class="card-title">Traction against line voltage</span>${helpBtn("Below the nominal line voltage the propulsion gives less. At a line voltage U the maximum power of every traction motor is multiplied by the power factor and its maximum torque by the effort factor, interpolated linearly between rows (outside the table the nearest row is used). Empty table = traction independent of the voltage. It applies to the effort curves of Static requirements and to the simulation cases (at the line voltage in traction of each case); static requirements use the nominal voltage. The electric brake is not changed.")}</div>
    <div class="card-body">${pts.length ? `<div class="table-wrap"><table class="table"><thead><tr><th class="num">Line voltage (V)</th><th class="num">Power factor (p.u.)</th><th class="num">Effort factor (p.u.)</th><th></th></tr></thead><tbody>
      ${pts.map((p, i) => `<tr>${cell(i, 0)}${cell(i, 1)}${cell(i, 2)}<td><button type="button" class="btn small ghost danger" data-lvdel="${i}" aria-label="Delete row ${i + 1}" title="Delete row">×</button></td></tr>`).join("")}</tbody></table></div>`
      : '<p class="empty">No rows: the traction does not depend on the line voltage.</p>'}
      <p><button type="button" class="btn small" id="lvAdd">Add row</button></p></div></div>`;
}
function vehLineVoltageBind(body, v) {
  body.querySelectorAll("[data-lv]").forEach((inp) => inp.addEventListener("change", () => {
    const [i, j] = inp.dataset.lv.split("|").map(Number);
    const p = vehLineVoltagePoints(v)[i];
    if (!p) return;
    const x = scalar(inp.value.trim().replace(",", "."), p[j]);
    histNext("edit traction against line voltage");
    p[j] = x === "" || x === undefined ? 0 : x;
    markDirty("");
  }));
  body.querySelectorAll("[data-lvdel]").forEach((b) => b.onclick = () => {
    histNext("delete line voltage row");
    vehLineVoltagePoints(v).splice(Number(b.dataset.lvdel), 1);
    markDirty("");
    refreshKeep();
  });
  const add = body.querySelector("#lvAdd");
  if (add) add.onclick = () => {
    const pts = vehLineVoltagePoints(v), last = pts[pts.length - 1];
    histNext("add line voltage row");
    pts.push(last ? [last[0], last[1], last[2]] : [1500, 1, 1]);
    markDirty("");
    refreshKeep();
  };
}

/* ================================================================== axles and masses */
page("veh.masses", {
  render(el) {
    const v = S.project.vehicle;
    el.innerHTML = pageHead("Axles and masses", "Static mass per axle and load case, dynamic mass (rotating inertia) per axle, running resistance and adhesion") +
      `<div id="vmBody"><p class="empty">Loading…</p></div>`;
    vehicleInfo().then((info) => {
      if (!info || !$("vmBody")) return;
      const motored = Object.fromEntries(info.cars.flatMap((c) => c.bogies.flatMap((b) => b.axles.map((a) => [a.id, a.motor]))));
      const carOf = (id) => info.car_names[Number(id.split(".")[0]) - 1] || "";
      const L = vehLoads();
      syncAxles(v);
      const tot = Object.fromEntries(L.map((l) => [l, info.axles.reduce((s, a) => s + Number(((v.axles[a] || {}).mass_t || {})[l] || 0), 0)]));
      const axOfCar = (ci) => info.axles.filter((a) => Number(a.split(".")[0]) === ci);
      // REQ-VEH-089: the axles of a bogie shared by two cars count half in each car's total
      const shareOf = (ci) => { const c = info.cars[ci - 1]; return c && c.shared_next && c.bogies.length ? new Set(c.bogies.at(-1).axles.map((a) => a.id)) : new Set(); };
      const carW = (ci) => [...axOfCar(ci).map((a) => [a, shareOf(ci).has(a) ? 0.5 : 1]), ...[...shareOf(ci - 1)].map((a) => [a, 0.5])];
      const carSum = (ci, f) => carW(ci).reduce((s, [a, w]) => s + w * Number(f(v.axles[a] || {}) || 0), 0);
      const lastOfCar = new Set(info.cars.map((c) => axOfCar(c.index).slice(-1)[0]).filter(Boolean));
      const subtotal = (a) => {
        const ci = Number(a.split(".")[0]);
        return `<tr class="subtotal"><td colspan="3" class="muted">${esc(info.car_names[ci - 1] || "")} total</td>${L.map((l) => `<td class="num">${fmt(carSum(ci, (x) => (x.mass_t || {})[l]), 2)}</td>`).join("")}<td class="num">${fmt(carSum(ci, (x) => x.rotating_mass_t), 2)}</td><td class="fill"></td></tr>`;
      };
      $("vmBody").innerHTML = `<div class="card"><div class="card-head"><span class="card-title">Masses per car (t)</span><span class="tag" title="Calculated from the masses per axle">calculated</span>${helpBtn("The total mass of each car for each load case, calculated from the masses per axle below (read-only). To change it, edit the axles of the car.")}</div>
        <div class="table-wrap"><table class="table edit"><thead><tr><th>Car</th><th class="num">Axles</th>${L.map((l) => `<th class="num">${esc(l)}</th>`).join("")}<th class="fill"></th></tr></thead><tbody>
          ${info.cars.map((c) => `<tr><td class="nowrap"><b>${esc(c.name)}</b></td><td class="num">${axOfCar(c.index).length}</td>
            ${L.map((l) => `<td class="num calc" aria-label="Mass of ${esc(c.name)} in ${esc(l)}">${fmt(carSum(c.index, (x) => (x.mass_t || {})[l]), 2)}</td>`).join("")}<td class="fill"></td></tr>`).join("")}
          <tr class="total"><td colspan="2"><b>Vehicle</b></td>${L.map((l) => `<td class="num"><b>${fmt(tot[l], 2)}</b></td>`).join("")}<td class="fill"></td></tr>
        </tbody></table></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Masses per axle (t)</span><span class="grow"></span>
          <input type="text" id="newLoad" placeholder="e.g. AW4" aria-label="New load case" style="width:110px"><button type="button" class="btn small" id="addLoad" title="The new load case starts with the masses of ${esc(L[L.length - 1] || "")}">Add load case${L.length ? ` <span class="muted">(copies ${esc(L[L.length - 1])})</span>` : ""}</button></div>
        <div class="table-wrap"><table class="table edit"><thead><tr><th>Axle</th><th>Car</th><th>Type</th>
          ${L.map((l) => `<th class="num"><span class="th-num">${esc(l)} <button type="button" class="btn small danger icon" data-lddel="${esc(l)}" aria-label="Remove ${esc(l)}" ${L.length < 2 ? "disabled" : ""}>×</button></span></th>`).join("")}
          <th class="num">Dynamic mass (t)</th><th class="fill"></th></tr></thead><tbody>
          ${info.axles.map((a) => `<tr><td class="mono"><b>${esc(a)}</b></td><td class="nowrap">${esc(carOf(a))}</td><td>${motored[a] ? `<span class="tag ok">motored · ${esc(motored[a])}</span>` : '<span class="tag">trailer</span>'}</td>
            ${L.map((l) => `<td class="num"><input type="text" data-am="${a}|${esc(l)}" value="${esc(((v.axles[a] || {}).mass_t || {})[l] ?? "")}" aria-label="Mass of axle ${esc(a)} in ${esc(l)}"></td>`).join("")}
            <td class="num"><input type="text" data-ar="${a}" value="${esc((v.axles[a] || {}).rotating_mass_t ?? 0)}" aria-label="Dynamic mass of axle ${esc(a)}"></td><td class="fill"></td></tr>${lastOfCar.has(a) && info.cars.length > 1 ? subtotal(a) : ""}`).join("")}
          <tr class="total"><td colspan="3"><b>Total</b></td>${L.map((l) => `<td class="num"><b>${fmt(tot[l], 2)}</b></td>`).join("")}<td class="num"><b>${fmt(info.axles.reduce((s, a) => s + Number((v.axles[a] || {}).rotating_mass_t || 0), 0), 2)}</b></td><td class="fill"></td></tr>
          <tr><td colspan="3" class="muted">Spread a total mass equally over all axles</td>${L.map((l) => `<td class="num"><input type="text" data-spread="${esc(l)}" placeholder="total t" aria-label="Total mass to spread in ${esc(l)}"></td>`).join("")}<td></td><td class="fill"></td></tr>
        </tbody></table></div>
        <div class="card-foot muted"><span>The adhesion of each motored axle limits its tractive and electric brake effort; the friction brake of each bogie uses the adhesion left on its axles. Adhesion is calculated on the ${(v.adhesion || {}).mass === "dynamic" ? "dynamic mass (static + rotating)" : "static mass"} of each axle (see Adhesion below).</span></div></div>
        <div class="grid-2">${vehResistanceCard(v, info)}
        <div class="card"><div class="card-head"><span class="card-title">Adhesion</span></div><div class="form">
          ${bound("veh", "adhesion.mass", "Calculated on", "", { options: [["static", "Static mass"], ["dynamic", "Dynamic mass"]],
            help: "Mass of each axle in the adhesion limit μ·m·g, for the whole project: tractive and electric brake effort of the motored axles, friction brake of each bogie, in the simulation cases, static requirements, stopping distances and sweeps. Static: the mass of the axle in the load case. Dynamic: that mass plus the dynamic (rotating) mass of the axle in the table above. Inertia, gradient and curve forces are not affected." })}
          ${bound("veh", "adhesion.traction", "Default traction μ", "")}${bound("veh", "adhesion.brake", "Default braking μ", "")}
          <p class="hint">The default μ is used by the static requirements; each simulation case has its own μ. The mass chosen above applies to all of them.</p></div></div>
        ${vehLineVoltageCard(v)}
        <div class="card"><div class="card-head"><span class="card-title">Running resistance of the towed load</span>${helpBtn("Wagons hauled by the vehicle (towed load of the simulation cases and static requirements). Constants of the load, multiplied by its weight: R = m·g·(A + B·v + C·v²), v in km/h; the same whatever the number of wagons or the tonnes. It is added to the resistance of the vehicle above.")}</div><div class="form">
          ${bound("veh", "towed_davis.A_N_per_kN", "A", "N/kN")}${bound("veh", "towed_davis.B_N_per_kN_per_kmh", "B", "N/kN per km/h")}${bound("veh", "towed_davis.C_N_per_kN_per_kmh2", "C", "N/kN per (km/h)²")}</div></div></div>`;
      const body = $("vmBody");
      body.querySelectorAll("[data-am]").forEach((inp) => inp.addEventListener("change", () => {
        const [a, l] = inp.dataset.am.split("|");
        v.axles[a].mass_t[l] = scalar(inp.value, 0) ?? 0;
        markDirty("");
        refresh();
      }));
      const rr = body.querySelector("#rrCard");                                // REQ-VEH-098: equivalents and note follow
      if (rr) rr.addEventListener("change", () => setTimeout(() => { vehResistanceDefaults(v); refreshKeep(); }));
      const basis = body.querySelector('[data-bind="veh|adhesion.mass"]');      // REQ-VEH-096: the note above follows
      if (basis) basis.addEventListener("change", () => setTimeout(refresh));
      vehLineVoltageBind(body, v);
      body.querySelectorAll("[data-ar]").forEach((inp) => inp.addEventListener("change", () => {
        v.axles[inp.dataset.ar].rotating_mass_t = scalar(inp.value, 0) ?? 0;
        markDirty("");
        refresh();
      }));
      body.querySelectorAll("[data-spread]").forEach((inp) => inp.addEventListener("change", () => {
        const t = Number(inp.value);
        if (!(t > 0)) return;
        for (const a of info.axles) v.axles[a].mass_t[inp.dataset.spread] = Math.round(t / info.axles.length * 1000) / 1000;
        markDirty("");
        refresh();
      }));
      body.querySelectorAll("[data-lddel]").forEach((b) => b.onclick = () => {
        const l = b.dataset.lddel;
        v.load_cases = L.filter((x) => x !== l);
        for (const a of Object.values(v.axles)) delete a.mass_t[l];
        markDirty("");
        refresh();
      });
      $("addLoad").onclick = () => {
        const k = $("newLoad").value.trim();
        if (!k || L.includes(k)) { toast("Empty or repeated name", true); return; }
        v.load_cases.push(k);
        const last = L[L.length - 1];
        for (const a of Object.values(v.axles)) a.mass_t[k] = a.mass_t[last] ?? 0;
        markDirty("");
        refresh();
      };
    });
  },
});

/* ================================================================== modes (REQ-VEH-068, REQ-VEH-069) */
function refreshKeep() { const sc = ($("page") || {}).scrollTop || 0; refresh(); if ($("page")) $("page").scrollTop = sc; }

function modeStat(label, n, of, help) {
  const cls = of === 0 ? "" : n === of ? "ok" : n === 0 ? "bad" : "warn";
  return `<span class="mstat ${cls}" title="${esc(help)}"><span>${esc(label)}</span><b>${of === 0 ? "—" : `${n} of ${of}`}</b></span>`;
}

page("veh.modes", {
  render(el) {
    el.innerHTML = pageHead("Modes", "Normal, degraded (failed components) and boost modes; each simulation case and static requirement uses one",
      `<button type="button" class="btn" id="modeTypical" title="One mode per single failure of each motor converter, brake chopper, line converter and pantograph">Add typical degraded modes</button>
       <button type="button" class="btn primary" id="modeAdd">Add mode</button>`) + `<div id="mdBody"><p class="empty">Loading…</p></div>`;
    $("modeAdd").onclick = () => {
      const ms = vehModes();
      let i = ms.length + 1;
      while (ms.some((m) => m.id === `mode${i}`)) i++;
      histNext("add mode");
      ms.push({ id: `mode${i}`, name: `Mode ${i}`, failed: [], traction_boost: false, brake_boost: false, v_max_kmh: null });
      S.ui.modeOpen = `mode${i}`;
      markDirty("");
      refresh();
      requestAnimationFrame(() => { const r = document.querySelector(".mode-row.open"); if (r) r.scrollIntoView({ block: "center" }); });
    };
    $("modeTypical").onclick = async () => {
      const r = await busy("Looking for typical failures…", () => api("/api/vehicle/typical_modes", { project: S.project }));
      if (!r) return;
      if (!r.modes.length) { toast("Every typical single failure already has its mode"); return; }
      histNext(`add ${r.modes.length} typical degraded modes`);
      vehModes().push(...r.modes);
      markDirty("");
      refresh();
      toast(`${r.modes.length} degraded mode${r.modes.length === 1 ? "" : "s"} added: ${r.modes.map((m) => m.name).join(", ")}`);
    };
    Promise.all([vehicleInfo(), api("/api/vehicle/modes", { project: S.project }).catch(() => ({ modes: [] }))]).then(([info, ov]) => {
      if (!info || !$("mdBody")) return;
      const stat = Object.fromEntries(ov.modes.map((x) => [x.id, x]));
      const comps = info.components;
      const byType = {};
      for (const c of comps) (byType[c.type] = byType[c.type] || []).push(c);
      const tlabel = Object.fromEntries(S.lib.architecture.map((t) => [t.type, t.label]));
      const cname = Object.fromEntries(comps.map((c) => [c.id, c.name]));
      const open = S.ui.modeOpen;
      $("mdBody").innerHTML = `<div class="mode-list">${vehModes().map((m, i) => {
        const st = stat[m.id] || {};
        const failed = (m.failed || []).map((id) => cname[id] || id);
        const isOpen = open === m.id;
        return `<div class="mode-row${isOpen ? " open" : ""}">
          <button type="button" class="mode-sum" data-mdopen="${esc(m.id)}" aria-expanded="${isOpen}">
            <span class="mode-name"><b>${esc(m.name)}</b><span class="mono muted">${esc(m.id)}</span></span>
            <span class="mode-what">${failed.length ? `<span class="muted">Fails:</span> ${failed.map((x) => `<span class="tag">${esc(x)}</span>`).join(" ")}` : '<span class="muted">Nothing fails</span>'}
              ${m.traction_boost ? '<span class="tag">Traction boost</span>' : ""}${m.brake_boost ? '<span class="tag">Brake boost</span>' : ""}${m.v_max_kmh ? `<span class="tag">≤ ${esc(m.v_max_kmh)} km/h</span>` : ""}</span>
            <span class="mode-stats">${st.motors !== undefined ? modeStat("Traction", st.traction, st.motors, "Motors that can pull in this mode") + modeStat("Regen.", st.regen, st.motors, "Motors that can brake regeneratively (to the line or a battery)")
              + modeStat("Rheost.", st.rheostatic, st.motors, "Motors that can brake to a brake resistor") + modeStat("Friction", st.friction, st.friction_total, "Friction brakes in service") : ""}</span>
            <span class="chev" aria-hidden="true"></span></button>
          ${isOpen ? `<div class="mode-edit"><div class="mode-edit-head">
              <label class="field"><span>Name</span><input type="text" data-md="${i}|name" value="${esc(m.name)}" aria-label="Mode name"></label>
              <label class="field"><span>Id ${helpBtn("Short name used by the simulation cases and static requirements. Renaming it updates them.")}</span><input type="text" data-md="${i}|id" value="${esc(m.id)}" aria-label="Mode id" ${i === 0 ? "disabled" : ""}></label>
              <label class="field"><span>Maximum speed <em>km/h</em></span><input type="text" data-md="${i}|v_max_kmh" value="${esc(m.v_max_kmh ?? "")}" placeholder="no limit"></label>
              <span class="col-checks"><label class="qb-check"><input type="checkbox" data-mdc="${i}|traction_boost" ${m.traction_boost ? "checked" : ""}> Traction boost</label>
                <label class="qb-check"><input type="checkbox" data-mdc="${i}|brake_boost" ${m.brake_boost ? "checked" : ""}> Brake boost</label></span>
              <span class="grow"></span><span class="row"><button type="button" class="btn small" data-mddup="${i}">Duplicate</button>
              <button type="button" class="btn small danger" data-mddel="${i}" ${i === 0 ? "disabled title=\"The first mode is the normal mode\"" : ""}>Delete</button></span></div>
            <div class="label">Failed components</div><div>${Object.entries(byType).map(([t, cs]) => `<div class="cc-row"><span class="group label">${esc(tlabel[t] || t)}</span><span class="cc-chips">` +
              cs.map((c) => `<label class="chip-check${(m.failed || []).includes(c.id) ? " on" : ""}"><input type="checkbox" data-mdf="${i}|${esc(c.id)}" ${(m.failed || []).includes(c.id) ? "checked" : ""}>${esc(c.name)}</label>`).join("") + "</span></div>").join("") || '<p class="hint">The power architecture has no component that can fail yet.</p>'}</div>
          </div>` : ""}</div>`;
      }).join("")}</div>
        <p class="hint">What still works in each mode is derived from the architecture, with the same rules as the calculations: a motor pulls if a working source reaches it, brakes regeneratively if it reaches the line or a battery and rheostatically if it reaches a working brake chopper. Click a mode to edit it.</p>`;
      const body = $("mdBody");
      body.querySelectorAll("[data-mdopen]").forEach((b) => b.onclick = () => { S.ui.modeOpen = S.ui.modeOpen === b.dataset.mdopen ? null : b.dataset.mdopen; refreshKeep(); });
      body.querySelectorAll("[data-md]").forEach((inp) => inp.addEventListener("change", () => {
        const [i, k] = inp.dataset.md.split("|");
        const m = vehModes()[Number(i)];
        if (k === "id") {
          const nv = inp.value.trim();
          if (!nv || vehModes().some((x) => x !== m && x.id === nv)) { toast("Empty or repeated id", true); inp.value = m.id; return; }
          for (const c of S.project.performance.cases || []) if (c.mode === m.id) c.mode = nv;
          for (const r of S.project.performance.requirements || []) if (r.mode === m.id) r.mode = nv;
          m.id = nv;
          S.ui.modeOpen = nv;
        } else if (k === "v_max_kmh") m.v_max_kmh = inp.value.trim() === "" ? null : Number(inp.value.replace(",", "."));
        else m[k] = inp.value;
        markDirty("perf");
        refreshKeep();
      }));
      body.querySelectorAll("[data-mdc]").forEach((inp) => inp.addEventListener("change", () => {
        const [i, k] = inp.dataset.mdc.split("|");
        vehModes()[Number(i)][k] = inp.checked;
        markDirty("perf");
        refreshKeep();
      }));
      body.querySelectorAll("[data-mdf]").forEach((inp) => inp.addEventListener("change", () => {
        const [i, id] = inp.dataset.mdf.split("|");
        const m = vehModes()[Number(i)];
        const f = new Set(m.failed || []);
        if (inp.checked) f.add(id); else f.delete(id);
        m.failed = [...f];
        markDirty("perf");
        refreshKeep();
      }));
      body.querySelectorAll("[data-mddup]").forEach((b) => b.onclick = () => {
        const m = clone(vehModes()[Number(b.dataset.mddup)]);
        const ids = new Set(vehModes().map((x) => x.id));
        let id = m.id + "_copy", k = 2;
        while (ids.has(id)) id = `${m.id}_copy${k++}`;
        m.id = id; m.name += " (copy)";
        histNext(`duplicate mode ${m.name}`);
        vehModes().splice(Number(b.dataset.mddup) + 1, 0, m);
        S.ui.modeOpen = m.id;
        markDirty("");
        refreshKeep();
      });
      body.querySelectorAll("[data-mddel]").forEach((b) => b.onclick = () => {
        const m = vehModes()[Number(b.dataset.mddel)];
        histNext(`delete mode ${m.name}`);
        vehModes().splice(Number(b.dataset.mddel), 1);
        markDirty(""); refreshKeep(); toast(`Mode «${m.name}» deleted · Ctrl+Z brings it back`);
      });
    });
  },
});
