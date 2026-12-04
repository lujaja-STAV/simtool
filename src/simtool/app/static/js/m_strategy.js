/* Energy management strategies (REQ-VEH-052…054): state machines of the vehicle control unit, kept in the project
   (vehicle.energy_strategies), edited as YAML text, checked before they change, chosen per Performance case. */

const ST_COLORS = ["#12866B", "#C77D12", "#0B5CAD", "#8250DF", "#B3392F", "#1B7C83", "#9A6700", "#BF3989"];

function vehStrategies() {
  const v = S.project.vehicle;
  if (!Array.isArray(v.energy_strategies)) v.energy_strategies = [];
  return v.energy_strategies;
}
const stColor = (i) => ST_COLORS[i % ST_COLORS.length];
const stCases = (name) => (S.project.performance.cases || []).filter((c) => (c.energy_strategy || "") === name);
const stFile = (s, ext) => `${(s.name || "strategy").replace(/[^A-Za-z0-9_.-]+/g, "_")}${ext}`;

/* State diagram drawn from the strategy: states on a grid, one arrow per pair of states with the ids of its transitions. */
const stVal = (s, v) => typeof v === "string" ? `${v} (${fmt(s.parameters[v].value, 0)} kW)` : `${fmt(v, 0)} kW`;

function stDiagram(s) {
  const names = Object.keys(s.states), n = names.length, W = 176, H = 54;
  // states on an ellipse (initial state at the top left): straight arrows between them rarely cross another state
  const rx = n <= 2 ? 130 : 90 + 32 * n, ry = n <= 2 ? 0 : 46 + 17 * n;
  const cx = rx + W / 2 + 20, cy = ry + H / 2 + 24;
  const pos = Object.fromEntries(names.map((nm, i) => {
    const a = n <= 2 ? Math.PI * (1 - i) : -Math.PI * 0.75 + (2 * Math.PI * i) / n;
    return [nm, { x: cx + rx * Math.cos(a) - W / 2, y: cy + ry * Math.sin(a) - H / 2 }];
  }));
  const w = 2 * cx, h = 2 * cy + 18;
  const edge = (a, b) => {           // from the centre of a to the border of b, and back
    const ca = { x: pos[a].x + W / 2, y: pos[a].y + H / 2 }, cb = { x: pos[b].x + W / 2, y: pos[b].y + H / 2 };
    const clip = (c, o) => { const dx = o.x - c.x, dy = o.y - c.y; const k = Math.min(Math.abs((W / 2) / (dx || 1e-9)), Math.abs((H / 2) / (dy || 1e-9))); return { x: c.x + dx * k, y: c.y + dy * k }; };
    return [clip(ca, cb), clip(cb, ca)];
  };
  const pairs = {}, any = [];
  for (const t of s.transitions) {
    if (t.from.includes("*")) { any.push(t); continue; }
    for (const f of t.from) { const k = `${f}>${t.to}`; (pairs[k] = pairs[k] || []).push(t); }
  }
  const arrows = Object.entries(pairs).map(([k, ts]) => {
    const [a, b] = k.split(">");
    let [p, q] = edge(a, b);
    const back = pairs[`${b}>${a}`];
    if (back) { const dx = q.x - p.x, dy = q.y - p.y, L = Math.hypot(dx, dy) || 1, ox = -dy / L * 6, oy = dx / L * 6; p = { x: p.x + ox, y: p.y + oy }; q = { x: q.x + ox, y: q.y + oy }; }
    const prot = ts.every((t) => t.priority < 10);
    const mx = p.x + (q.x - p.x) * 0.42, my = p.y + (q.y - p.y) * 0.42;
    const tip = ts.map((t) => `${t.id}: ${t.when} (SysFD ${t.sysfd})`).join("\n");
    return `<g class="st-arrow${prot ? " prot" : ""}"><title>${esc(tip)}</title><line x1="${p.x}" y1="${p.y}" x2="${q.x}" y2="${q.y}" marker-end="url(#stA${prot ? "p" : ""})"/>
      <text x="${mx}" y="${my - 3}" text-anchor="middle">${esc(ts.map((t) => t.id).join(", "))}</text></g>`;
  }).join("");
  const boxes = names.map((n, i) => {
    const st = s.states[n], p = pos[n];
    const line = !st.line ? "no line" : st.line_limit_kW === null ? "line" : `line ≤ ${typeof st.line_limit_kW === "string" ? fmt(s.parameters[st.line_limit_kW].value, 0) : fmt(st.line_limit_kW, 0)} kW`;
    const bat = { discharge: st.priority === "battery" ? "battery first" : "battery helps", charge: "battery charges", idle: "battery idle" }[st.battery];
    return `<g class="st-box"><title>${esc(`${n} (SysFD ${st.sysfd})\n${st.description}`)}</title>
      <rect class="bx" x="${p.x}" y="${p.y}" width="${W}" height="${H}" rx="12" style="stroke:${stColor(i)}"/><rect x="${p.x}" y="${p.y}" width="6" height="${H}" rx="3" style="fill:${stColor(i)}"/>
      ${n === s.initial ? `<circle cx="${p.x}" cy="${p.y}" r="5" style="fill:${stColor(i)}"/>` : ""}
      <text class="t1" x="${p.x + 14}" y="${p.y + 21}">${esc(n.length > 20 ? n.slice(0, 19) + "…" : n)}</text>
      <text class="t2" x="${p.x + 14}" y="${p.y + 39}">${esc(`${line} · ${bat}`)}</text></g>`;
  }).join("");
  const anyTxt = any.length ? `<text class="st-any" x="20" y="${h - 8}">From any state: ${esc(any.map((t) => `${t.id} → ${t.to}`).join(" · "))}</text>` : "";
  return `<svg class="st-diagram" viewBox="0 0 ${w} ${h}" width="100%" style="max-height:${Math.max(260, h)}px" role="img" aria-label="State diagram of ${esc(s.name)}">
    <defs><marker id="stA" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#6B7685"/></marker>
    <marker id="stAp" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10z" fill="#B3392F"/></marker></defs>
    ${arrows}${boxes}${anyTxt}</svg>`;
}

page("veh.energy", {
  render(el) {
    const ss = vehStrategies();
    if (S.ui.stSel === undefined || S.ui.stSel >= ss.length) S.ui.stSel = ss.length ? 0 : -1;
    const sel = ss[S.ui.stSel];
    el.innerHTML = pageHead("Energy management", "State machines of the vehicle control unit: how the line and the battery share the demand. Each simulation case chooses one.",
      `<button type="button" class="btn" id="stNew">New from the example</button><button type="button" class="btn" id="stImp">Import .simsys</button>`) +
      (ss.length ? "" : '<div class="banner">No strategy yet. Start from the example or import a file (format simtool-strategy-1, see the guide).</div>') + `
      <div class="card"><div class="table-wrap"><table class="table"><thead><tr><th>Strategy</th><th class="num">States</th><th class="num">Transitions</th><th>SysFD document</th><th>Used by the cases</th><th></th></tr></thead><tbody>
      ${ss.map((s, i) => `<tr class="${i === S.ui.stSel ? "sel" : ""}" data-strow="${i}"><td><b>${esc(s.name)}</b></td><td class="num">${Object.keys(s.states || {}).length}</td><td class="num">${(s.transitions || []).length}</td>
        <td>${esc([(s.sysfd || {}).document, (s.sysfd || {}).version].filter(Boolean).join(", ") || "—")}</td><td>${esc(stCases(s.name).map((c) => c.id).join(", ") || "—")}</td>
        <td class="nowrap"><button type="button" class="btn small" data-stdup="${i}">Duplicate</button><button type="button" class="btn small danger" data-stdel="${i}" aria-label="Delete ${esc(s.name)}">×</button></td></tr>`).join("")}
      </tbody></table></div><div class="card-foot muted">Click a row to see and edit the strategy. A case chooses its strategy in Performance → Simulation cases.</div></div>
      <div id="stDetail"></div>`;
    if (sel) stDetail(sel);
    el.querySelectorAll("[data-strow]").forEach((r) => r.addEventListener("click", (ev) => {
      if (ev.target.closest("button")) return;
      S.ui.stSel = Number(r.dataset.strow); S.ui.stText = null; S.ui.stProblems = null; refresh();
    }));
    const add = (r) => {
      if (!r) return;
      if (r.problems) { S.ui.stProblems = r.problems; toast("The file has problems: nothing was added (see the list)", true); refresh(); return; }
      let s = r.strategy, n = 2;
      const base = s.name;
      while (ss.some((x) => x.name === s.name)) s.name = `${base} (${n++})`;
      ss.push(s); S.ui.stSel = ss.length - 1; S.ui.stText = null; S.ui.stProblems = null;
      markDirty("perf"); refresh(); toast(`Strategy «${s.name}» added`);
    };
    $("stNew").onclick = async () => add(await busy("Reading the example…", () => api("/api/strategy/example")));
    $("stImp").onclick = async () => { const f = await pickFile(ftAccept("strategy"), true); if (f) add(await busy("Checking the file…", () => api("/api/strategy/import", { data: f.data }))); };
    el.querySelectorAll("[data-stdup]").forEach((b) => b.onclick = () => {
      const s = clone(ss[Number(b.dataset.stdup)]);
      let n = 2; const base = s.name + " (copy)"; s.name = base;
      while (ss.some((x) => x.name === s.name)) s.name = `${base} ${n++}`;
      ss.splice(Number(b.dataset.stdup) + 1, 0, s); S.ui.stSel = Number(b.dataset.stdup) + 1; S.ui.stText = null;
      markDirty("perf"); refresh();
    });
    el.querySelectorAll("[data-stdel]").forEach((b) => b.onclick = () => {
      const s = ss[Number(b.dataset.stdel)], used = stCases(s.name);
      if (!confirm(`Delete the strategy «${s.name}»?${used.length ? ` The cases ${used.map((c) => c.id).join(", ")} will use none.` : ""}`)) return;
      for (const c of used) c.energy_strategy = "";
      ss.splice(Number(b.dataset.stdel), 1); S.ui.stText = null; S.ui.stProblems = null;
      markDirty("perf"); refresh();
    });
  },
});

async function stDetail(s) {
    const box = $("stDetail");
    if (S.ui.stFor !== s) { S.ui.stFor = s; S.ui.stText = null; S.ui.stProblems = null; }    // another strategy or project
    if (S.ui.stText == null) {
      const r = await api("/api/strategy/check", { text: await stYaml(s) }).catch((e) => ({ problems: [e.message] }));
      S.ui.stText = r.yaml || S.ui.stText || ""; S.ui.stReqs = r.requirements || [];
    }
    if (!$("stDetail")) return;
    const pr = S.ui.stProblems;
    const doc = s.sysfd || {};
    box.innerHTML = `<div class="st-grid">
      <div class="card"><div class="card-head"><span class="card-title">${esc(s.name)}</span><span class="muted">${esc(s.description || "")}</span></div>
        <div class="card-body">${stDiagram(s)}<p class="hint">● initial state · red arrows: transitions with priority (protections) · hover a state or an arrow for its SysFD reference and condition.</p></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Definition (YAML)</span><span class="grow"></span>
          <button type="button" class="btn small" id="stExp">Export .simsys</button></div>
        <div class="card-body"><textarea id="stText" rows="22" spellcheck="false" aria-label="Strategy as YAML">${esc(S.ui.stText)}</textarea>
          <div class="row"><button type="button" class="btn primary small" id="stApply">Check and apply</button><button type="button" class="btn small" id="stUndo">Discard the changes</button>
          <span class="hint">Nothing changes until the whole text is valid.</span></div>
          ${pr ? `<ul class="bad-list">${pr.map((x) => `<li class="bad-text">⚠ ${esc(x)}</li>`).join("")}</ul>` : ""}</div></div></div>
      <div class="card"><div class="card-head"><span class="card-title">States and transitions</span><span class="muted">${esc(doc.document ? `SysFD: ${doc.document}${doc.version ? ", version " + doc.version : ""}` : "No SysFD document named")}</span></div>
        <div class="table-wrap"><table class="table"><thead><tr><th>State</th><th>SysFD</th><th>Line</th><th>Battery</th><th>Braking energy</th><th>Description</th></tr></thead><tbody>
        ${Object.entries(s.states).map(([n, st], i) => `<tr><td><span class="st-dot" style="background:${stColor(i)}"></span><b>${esc(n)}</b>${n === s.initial ? ' <span class="tag">initial</span>' : ""}</td><td class="mono">${esc(st.sysfd)}</td>
          <td>${esc(!st.line ? "no" : st.line_limit_kW === null ? "no limit" : `up to ${stVal(s, st.line_limit_kW)}`)}</td>
          <td>${esc(st.battery + (st.battery === "discharge" ? ` (${st.priority} first)` : st.battery === "charge" ? ` with ${stVal(s, st.charge_kW)}` : "") + (st.battery_limit_kW !== null ? `, ≤ ${stVal(s, st.battery_limit_kW)}` : ""))}</td>
          <td>${esc(st.regen.replace(/_/g, " "))}</td><td>${esc(st.description)}</td></tr>`).join("")}</tbody></table>
        <table class="table"><thead><tr><th>Id</th><th>From → to</th><th>Condition</th><th>SysFD</th><th class="num">Priority</th><th>Note</th></tr></thead><tbody>
        ${[...s.transitions].sort((a, b) => a.priority - b.priority).map((t) => `<tr><td>${esc(t.id)}</td><td>${esc(t.from.join(" / ").replace("*", "any"))} → ${esc(t.to)}</td><td class="mono">${esc(t.when)}</td><td class="mono">${esc(t.sysfd)}</td><td class="num">${t.priority}</td><td>${esc(t.note || "")}</td></tr>`).join("")}
        </tbody></table></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Functional requirements</span><span class="muted">${(S.ui.stReqs || []).length} generated from this strategy (one per initial state, state and transition)</span><span class="grow"></span>
        <button type="button" class="btn small" id="stReqMd">Export requirements (.md)</button><button type="button" class="btn small" id="stReqCsv">Export requirements (.csv)</button></div>
        <div class="table-wrap"><table class="table"><thead><tr><th>Id</th><th>Type</th><th>Requirement</th><th>SysFD</th></tr></thead><tbody>
        ${(S.ui.stReqs || []).map((r) => `<tr><td class="mono">${esc(r.id)}</td><td>${esc(r.type)}</td><td>${esc(r.text)}</td><td class="mono">${esc(r.sysfd)}</td></tr>`).join("")}</tbody></table></div></div>`;
    $("stText").oninput = () => { S.ui.stText = $("stText").value; };
    $("stUndo").onclick = () => { S.ui.stText = null; S.ui.stProblems = null; refresh(); };
    $("stApply").onclick = async () => {
      const r = await busy("Checking the strategy…", () => api("/api/strategy/check", { text: $("stText").value }));
      if (!r) return;
      if (r.problems) { S.ui.stText = $("stText").value; S.ui.stProblems = r.problems; refresh(); toast(`${r.problems.length} problem(s): nothing changed`, true); return; }
      const ss = vehStrategies(), old = s.name, nw = r.strategy;
      if (nw.name !== old && ss.some((x) => x !== s && x.name === nw.name)) { S.ui.stProblems = [`Another strategy is called «${nw.name}»: choose another name`]; S.ui.stText = $("stText").value; refresh(); return; }
      if (nw.name !== old) for (const c of stCases(old)) c.energy_strategy = nw.name;    // the cases follow the rename
      ss[S.ui.stSel] = nw; S.ui.stFor = nw; S.ui.stText = r.yaml; S.ui.stReqs = r.requirements; S.ui.stProblems = null;
      markDirty("perf"); refresh(); toast("Strategy checked and applied");
    };
    const dl = async (path, ext, what) => { const b = await busy(`Writing ${what}…`, () => api(path, { strategy: s })); if (b) download(b, stFile(s, ext)); };
    $("stExp").onclick = () => dl("/api/strategy/export", ".simsys", "the file");
    $("stReqMd").onclick = () => dl("/api/strategy/requirements_md", "_requirements.md", "the requirements");
    $("stReqCsv").onclick = () => dl("/api/strategy/requirements_csv", "_requirements.csv", "the requirements");
}

async function stYaml(s) {        // text of a stored strategy (written by the server, the same as «Export .simsys»)
  const b = await api("/api/strategy/export", { strategy: s });
  return b.text();
}

/* ------------------------------------------------------------------ results of a case (REQ-VEH-052) */
function stCaseHtml(b, k) {
  const st = b.strategy;
  if (!st) return "";
  const t = b.series.t, idx = b.series.state || [];
  const T0 = t[0] || 0, T1 = t[t.length - 1] || 1, W = 1000;
  const X = (v) => ((v - T0) / ((T1 - T0) || 1)) * W;
  let segs = "", a = 0;
  for (let i = 1; i <= idx.length; i++) {
    if (i === idx.length || idx[i] !== idx[a]) {
      const x0 = X(t[a]), x1 = X(i === idx.length ? T1 : t[i]);
      segs += `<rect x="${x0}" y="0" width="${Math.max(x1 - x0, 0.5)}" height="26" style="fill:${stColor(idx[a])}" opacity="0.85"><title>${esc(st.states[idx[a]])}: ${fmt(t[a], 0)}–${fmt(i === idx.length ? T1 : t[i], 0)} s</title></rect>`;
      a = i;
    }
  }
  const P = st.per_state;
  return `<div class="st-res"><div class="row"><b>Energy strategy · ${esc(st.name)}</b><span class="muted">${st.n_transitions} transition${st.n_transitions === 1 ? "" : "s"}${st.sysfd && st.sysfd.document ? ` · SysFD: ${esc(st.sysfd.document)}` : ""}</span></div>
    <svg viewBox="0 0 ${W} 26" width="100%" height="26" preserveAspectRatio="none" class="st-band" role="img" aria-label="State along the run">${segs}</svg>
    <div class="st-legend">${st.states.map((n, i) => `<span><span class="st-dot" style="background:${stColor(i)}"></span>${esc(n)}</span>`).join("")}</div>
    <div class="table-wrap"><table class="table"><thead><tr><th>State</th><th>SysFD</th><th class="num">Time (s)</th><th class="num">Line (kWh)</th>${P.some((p) => p.E_diesel_kWh) ? '<th class="num">Diesel (kWh) / fuel (L)</th>' : ""}<th class="num">Battery out / in (kWh)</th><th class="num">Not supplied (kWh)</th><th class="num">Rheostat (kWh)</th></tr></thead><tbody>
    ${P.map((p, i) => `<tr><td><span class="st-dot" style="background:${stColor(i)}"></span>${esc(p.state)}</td><td class="mono">${esc(p.sysfd)}</td><td class="num">${fmt(p.time_s, 0)}</td><td class="num">${fmt(p.E_line_kWh, 2)}</td>
      ${P.some((q) => q.E_diesel_kWh) ? `<td class="num">${fmt(p.E_diesel_kWh, 2)} / ${fmt(p.fuel_L, 2)}</td>` : ""}<td class="num">${fmt(p.E_battery_out_kWh, 2)} / ${fmt(p.E_battery_in_kWh, 2)}</td><td class="num">${fmt(p.E_not_supplied_kWh, 2)}</td><td class="num">${fmt(p.E_rheostat_kWh, 2)}</td></tr>`).join("")}</tbody></table></div>
    ${st.transitions.length ? `<details><summary>Transitions (${st.n_transitions}${st.n_transitions > st.transitions.length ? `, first ${st.transitions.length} shown` : ""})</summary><div class="table-wrap"><table class="table"><thead><tr><th class="num">Time (s)</th><th class="num">km</th><th>Id</th><th>From → to</th><th>SysFD</th><th class="num">SOC (%)</th></tr></thead><tbody>
      ${st.transitions.map((x) => `<tr><td class="num">${fmt(x.t_s, 1)}</td><td class="num">${fmt(x.x_km, 2)}</td><td>${esc(x.id)}</td><td>${esc(x.from)} → ${esc(x.to)}</td><td class="mono">${esc(x.sysfd)}</td><td class="num">${fmt(x.soc_pct, 1)}</td></tr>`).join("")}</tbody></table></div></details>` : '<p class="hint">No transition: the run stays in the initial state.</p>'}</div>`;
}
