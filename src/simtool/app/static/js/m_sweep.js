/* Parameter sweeps (REQ-PERF-074): one parameter between two values, the chosen cases run at every value, and how
   the running time, the energy, the line current and the motor and battery temperatures change. The project is not changed. */
"use strict";

function swState() {
  return S.ui.sweep || (S.ui.sweep = { param: "mass_pct", start: 80, stop: 120, n: 5, ids: null, thermal: true, battery: true });
}

function swDefaults(p, st) {
  if (!p) return;
  if (p.id === "mass_pct" || p.id === "davis_pct") Object.assign(st, { start: 80, stop: 120, n: 5 });
  else if (p.id === "case:vehicles") Object.assign(st, { start: 1, stop: 3, n: 3 });
  else if (p.base) Object.assign(st, { start: +(p.base * 0.8).toPrecision(3), stop: +(p.base * 1.2).toPrecision(3), n: 5 });
  else Object.assign(st, { start: 0, stop: 1, n: 5 });
}

/* Why a case parameter does nothing in a case (its driving does not use it), or "" (REQ-PERF-094): such a case is
   greyed out and cannot be chosen for that sweep. */
const SW_DRIVING_ONLY = { "case:time_supplement_pct": ["supplement", "Running-time supplement"], "case:coast_to_kmh": ["all_out_coast", "All-out, coasting before braking"] };
function swNotUsed(p, c) {
  const need = p && SW_DRIVING_ONLY[p.id];
  if (!need) return "";
  const drv = c.driving ?? S.lib.case_default.driving;
  if (drv === need[0]) return "";
  const lab = ((S.lib.case_choices.driving || []).find(([k]) => k === drv) || [drv, drv])[1];
  return `Driving «${lab}»: this parameter is only used with «${need[1]}»`;
}

const SW_COLS = [["time_running_s", "Running time", (v) => v == null ? "—" : clockOf(v)], ["E_line_net_kWh", "Energy (kWh)", (v) => v == null ? "—" : fmt(v, 1)],
  ["I_line_max_A", "Max current (A)", (v) => v == null ? "—" : fmt(v, 0)], ["v_max_kmh", "Max speed (km/h)", (v) => v == null ? "—" : fmt(v, 1)], ["winding_max_C", "Winding max (°C)", (v) => v == null ? "—" : fmt(v, 1)], ["rotor_avg_max_C", "Rotor max (°C)", (v) => v == null ? "—" : fmt(v, 1)],
  ["cell_max_C", "Cell max (°C)", (v) => v == null ? "—" : fmt(v, 1)], ["coolant_max_C", "Coolant max (°C)", (v) => v == null ? "—" : fmt(v, 1)]];
function clockOf(s) { s = Math.round(s); return `${String(Math.floor(s / 3600)).padStart(2, "0")}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; }

function swTable(d) {
  const cols = SW_COLS.filter(([k]) => d.metrics[k]);
  const head1 = `<tr><th rowspan="2">${esc(d.param.short)}</th>${d.cases.map((c) => `<th colspan="${cols.length}" class="sw-case">${esc(c.id)}${c.name ? ` <span class="muted">${esc(c.name)}</span>` : ""}</th>`).join("")}</tr>`;
  const head2 = `<tr>${d.cases.map(() => cols.map(([, l]) => `<th class="num">${esc(l)}</th>`).join("")).join("")}</tr>`;
  const rows = d.values.map((v, i) => `<tr class="${d.param.base != null && Math.abs(v - d.param.base) < 1e-9 ? "sel" : ""}"><td class="num mono">${fmt(v, 3)}</td>${d.cases.map((c) => cols.map(([k, , f]) =>
    `<td class="num mono" ${c.errors[i] ? `title="${esc(c.errors[i])}"` : ""}>${c.errors[i] ? '<span style="color:var(--bad-ink)">error</span>' : f(c.metrics[k][i])}</td>`).join("")).join("")}</tr>`).join("");
  return `<div class="table-wrap"><table class="table compact sw-table"><thead>${head1}${head2}</thead><tbody>${rows}</tbody></table></div>`;
}

page("perf.sweep", {
  async render(el) {
    const st = swState();
    const cases = perfActive();                                   // REQ-PERF-082
    if (!S.ui.swParams || S.ui.swParamsRev !== S.rev) {
      try { S.ui.swParams = (await api("/api/perf/sweep_params", { project: S.project })).params; S.ui.swParamsRev = S.rev; } catch (e) { S.ui.swParams = []; toast(e.message, true); }
    }
    const ps = S.ui.swParams;
    const p = ps.find((x) => x.id === st.param) || ps[0];
    if (p && p.id !== st.param) { st.param = p.id; swDefaults(p, st); }
    const ids = st.ids || cases.slice(0, 3).map((c) => c.id);
    const grp = (pre, lab) => { const xs = ps.filter((x) => pre(x.id)); return xs.length ? `<optgroup label="${esc(lab)}">${xs.map((x) => `<option value="${esc(x.id)}" ${x.id === st.param ? "selected" : ""}>${esc(x.label.replace(/^(Cases|Modes): /, ""))}</option>`).join("")}</optgroup>` : ""; };
    const c = S.cache["perf.sweep"];
    el.innerHTML = pageHead("Parameter sweeps", "How the results change when one parameter changes: sensitivity studies. The project itself is not changed.") + `
      <div class="card sw-form"><div class="card-head"><span class="card-title">Sweep</span>${helpBtn("Each value is applied to a copy of the project and the chosen cases are run with it. Cases already run with the same data are reused, so going back to a value is quick.")}</div>
        <div class="sw-grid">
          <label class="field col sw-param"><span>Parameter</span><select id="swParam">${grp((i) => !i.includes(":"), "Vehicle")}${grp((i) => i.startsWith("case:"), "Simulation cases (all the chosen cases)")}${grp((i) => i.startsWith("mode:"), "Modes (the limit of that mode)")}${grp((i) => i.startsWith("component:"), "Components (every component of the type)")}</select>
            <em class="muted">${p && p.base != null ? `Current value: ${+Number(p.base).toPrecision(6)}${p.unit && p.unit !== "%" ? " " + esc(p.unit) : p.unit === "%" ? " %" : ""}` : "Current value: differs between cases"}</em></label>
          <label class="field col"><span>From</span><input type="text" id="swFrom" value="${esc(st.start)}" data-check="sweep"></label>
          <label class="field col"><span>To</span><input type="text" id="swTo" value="${esc(st.stop)}" data-check="sweep"></label>
          <label class="field col"><span>Values ${helpBtn("How many values between «From» and «To», both included (2 to 15).")}</span><input type="number" id="swN" min="2" max="15" value="${esc(st.n)}"></label>
        </div>
        <div class="sw-cases"><span class="muted">Cases</span>${cases.map((x) => { const no = swNotUsed(p, x); return `<label class="qb-check${no ? " off" : ""}" ${no ? `title="${esc(no)}"` : ""}><input type="checkbox" data-swcase="${esc(x.id)}" ${ids.includes(x.id) && !no ? "checked" : ""} ${no ? "disabled" : ""}> ${esc(x.id)}</label>`; }).join("") || '<span class="muted">No simulation cases yet</span>'}
          <span class="grow"></span><label class="qb-check" title="Runs the thermal model of the traction motor after every case (slower): maximum winding and rotor temperatures"><input type="checkbox" id="swTh" ${st.thermal ? "checked" : ""}> Motor temperatures</label>
          ${S.project.architecture.nodes.some((n) => n.type === "traction_battery") ? `<label class="qb-check" title="Runs the thermal model of the traction battery after every case (slower): maximum cell temperature and, with liquid cooling, coolant temperature (REQ-PERF-098)"><input type="checkbox" id="swBat" ${st.battery !== false ? "checked" : ""}> Battery temperatures</label>` : ""}
          <button type="button" class="btn primary" id="swRun" ${cases.length ? "" : "disabled"}>Run the sweep</button></div></div>
      <div id="swOut">${c && c.data ? `${c.stale ? '<div class="banner warn">The data changed since this sweep: run it again to update it.</div>' : ""}
        <div class="card"><div class="card-head"><span class="card-title">Results against the parameter</span><span class="muted">${c.data.values.length} values × ${c.data.cases.length} case${c.data.cases.length > 1 ? "s" : ""}${c.data.cancelled ? " · cancelled: the values finished are shown" : ""}; the dashed line is the current value</span></div>
        ${c.data.figure ? `<div class="fig-grid sw-fig">${(FIG_POOL[c.data.figure.id] = c.data.figure, figHtml(c.data.figure))}</div>` : ""}</div>
        <div class="card"><div class="card-head"><span class="card-title">Values</span><span class="muted">the row of the current value is highlighted</span></div>${swTable(c.data)}</div>` : emptyState("No sweep yet", "Choose a parameter, its range and the cases, then «Run the sweep».")}</div>`;
    const keep = () => { st.start = $("swFrom").value; st.stop = $("swTo").value; st.n = Number($("swN").value) || 5; st.thermal = $("swTh").checked; st.battery = $("swBat") ? $("swBat").checked : false;
      st.ids = [...el.querySelectorAll("[data-swcase]")].filter((x) => x.checked && !x.disabled).map((x) => x.dataset.swcase); };
    $("swParam").onchange = (ev) => { keep(); st.param = ev.target.value; swDefaults(ps.find((x) => x.id === st.param), st); refresh(); };
    el.querySelectorAll("#swFrom, #swTo, #swN, #swTh, #swBat, [data-swcase]").forEach((x) => x.onchange = keep);
    $("swRun").onclick = async () => {
      keep();
      if (!st.ids.length) { toast("Choose at least one case", "warn"); return; }
      const rev = S.rev;
      const r = await job(`Sweep: ${st.n} values × ${st.ids.length} case${st.ids.length > 1 ? "s" : ""}…`, "/api/perf/sweep",
        { project: S.project, param: st.param, start: st.start, stop: st.stop, n: st.n, ids: st.ids, thermal: st.thermal, battery: st.battery !== false }, { route: "perf.sweep" });
      if (!r) return;
      S.cache["perf.sweep"] = { data: r, stale: S.rev !== rev };
      if (S.route === "perf.sweep") refresh();
    };
  },
});
