/* Harmonics and EMC module: network, vehicle impedance, EMC requirements, measurements and results. */
"use strict";

const NET_TYPES = {
  substation:       { label: "Substation", group: "Supply", color: "var(--primary)", prefix: "SS" },
  insulated_joint:  { label: "Insulated joint", group: "Track", color: "#3B4250", prefix: "J" },
  impedance_bond:   { label: "Impedance bond", group: "Track", color: "var(--bond)", prefix: "B" },
  cross_bond:       { label: "Cross bond", group: "Track", color: "#6B7280", prefix: "X" },
  earth_connection: { label: "Earth connection", group: "Track", color: "#3E7D21", prefix: "E" },
  track_circuit_tx: { label: "Track-circuit transmitter", group: "Track circuit", color: "var(--tc)", prefix: "TX" },
  track_circuit_rx: { label: "Track-circuit receiver", group: "Track circuit", color: "var(--tc)", prefix: "RX" },
  branch:           { label: "Branch / impedance", group: "Generic", color: "#6B7280", prefix: "Z" },
};
const NET_GROUPS = ["Supply", "Track", "Track circuit", "Generic"];
const NET_TEMPLATES = {
  substation: () => ({ rectifier: { connection: "parallel", bridges: [
      { U_ll_V: 607, phase_shift_deg: 0, X_c_ohm: 0.015, R_ac_ohm: 0.002 },
      { U_ll_V: 607, phase_shift_deg: 30, X_c_ohm: 0.015, R_ac_ohm: 0.002 }] },
    feeders: [{ to: "ocl" }], returns: [{ to: "rail1" }, { to: "rail2" }] }),
  insulated_joint: () => ({ conductors: ["rail1", "rail2"] }),
  impedance_bond: () => ({ a: "rail1", b: "rail2", L_half_H: 0.0005, k: 0.98, R_half_ohm: 0.0005 }),
  cross_bond: () => ({ a: "rail1", b: "rail2", impedance: "0.1 mOhm" }),
  earth_connection: () => ({ a: "rail1", impedance: "1 Ohm" }),
  track_circuit_tx: () => ({ a: "rail1", b: "rail2", impedance: "0.5 Ohm" }),
  track_circuit_rx: () => ({ a: "rail1", b: "rail2", impedance: { R: 1, L: "0.2 mH" } }),
  branch: () => ({ a: "rail1", b: "rail2", impedance: "1 Ohm" }),
};

function harmEnsure(el) {
  if (S.project.harmonics) return true;
  el.innerHTML = pageHead("Harmonics and EMC", "The project has no network defined") + `<div class="card"><div class="card-body">
    <p>Create a network from the example (750 V, three substations, a track circuit) and adapt it. The vehicles on it use the architecture of this project.</p>
    <button type="button" class="btn primary" id="harmFromExample">Create network from the example</button></div></div>`;
  $("harmFromExample").onclick = async () => {
    const r = await busy("Loading…", () => api("/api/example", { file: "example_project.yaml" }));
    if (!r) return;
    S.project.harmonics = r.project.harmonics;
    markDirty("harm");
    refresh();
  };
  return false;
}
const netEls = () => S.project.harmonics.elements || (S.project.harmonics.elements = []);
const netVehs = () => S.project.harmonics.vehicles || (S.project.harmonics.vehicles = []);

function netSummary(e) {
  switch (e.type) {
    case "substation": {
      const b = (e.rectifier && e.rectifier.bridges) || [];
      return b.length ? `${b.length * 6} pulses · ${b.map((x) => x.phase_shift_deg ?? 0).join("/")}°` : `U0 ${e.U0_V ?? "?"} V`;
    }
    case "impedance_bond": return `${e.a} – ${e.b} · L/2 ${fmt(qty(e.L_half_H) * 1e3, 2)} mH${e.asymmetry ? " · asym. " + e.asymmetry : ""}`;
    case "insulated_joint": return (e.conductors || []).join(", ");
    default: return `${e.a ?? ""}${e.b ? " – " + e.b : ""}`;
  }
}

/* ================================================================== network */
page("harm.network", {
  layout: "full",
  render(el) {
    if (!harmEnsure(el)) return;
    if (S.ui.netSel === undefined) S.ui.netSel = "network";
    el.innerHTML = `<div class="editor">
      <aside class="panel left"><h2 class="label">Elements</h2><div id="netList" class="element-list"></div>
        <form id="netAdd" class="add-form"><h2 class="label">Add element</h2>
          <label class="col">Type<select id="netAddType"><option value="vehicle">Vehicle (project architecture)</option>${Object.entries(NET_TYPES).map(([k, t]) => `<option value="${k}">${esc(t.label)}</option>`).join("")}</select></label>
          <label class="col">Distance (m)<input id="netAddX" type="number" step="10" value="1000"></label>
          <button type="submit" class="btn primary block">Add</button></form></aside>
      <div class="editor-main scroll">
        <div class="card"><div class="card-head"><span id="netTitle" class="card-title"></span><span id="netSub" class="muted mono"></span></div>
          <div class="schematic-wrap"><svg id="schematic" role="img" aria-label="Line diagram of the network"></svg></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Elements by distance</span></div><div class="table-wrap"><table id="netTable" class="table"></table></div></div>
      </div>
      <aside class="panel right" id="netProps"></aside></div>`;
    $("netAdd").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const type = $("netAddType").value, x = Number($("netAddX").value);
      const p = type === "vehicle" ? "V" : NET_TYPES[type].prefix;
      let i = 1;
      const names = new Set(netEls().map((e) => e.name).concat(netVehs().map((v) => v.name)));
      while (names.has(p + i)) i++;
      if (type === "vehicle") { netVehs().push({ name: p + i, x_m: x, P_kW: 500 }); S.ui.netSel = "v" + (netVehs().length - 1); }
      else { netEls().push({ type, name: p + i, x_m: x, ...NET_TEMPLATES[type]() }); S.ui.netSel = netEls().length - 1; }
      toast(`Added ${p + i} at ${fmt(x, 0)} m`);
      netChanged(true);
    });
    el.querySelector(".editor").addEventListener("click", (ev) => {
      const s = ev.target.closest("[data-nsel]");
      if (s && !ev.target.closest("#netProps")) { const v = s.dataset.nsel; S.ui.netSel = v === "network" || v.startsWith("v") ? v : Number(v); netDraw(); netProps(); }
    });
    propsPanel("netProps", $("schematic"));
    netDraw();
    netProps();
  },
});

function netChanged(props = false) { markDirty("harm"); netDraw(); if (props) netProps(); }

function netDraw() {
  const h = S.project.harmonics, n = h.network || (h.network = {});
  const cs = (h.conductors && h.conductors.names) || [];
  const ext = (n.extent_m || [0, 10000]).map(qty);
  $("netTitle").textContent = n.name || "Network";
  $("netSub").textContent = `${fmt(ext[0] / 1000, 1)}–${fmt(ext[1] / 1000, 1)} km · ${cs.join(" · ")} · earth`;
  const sel = S.ui.netSel;
  let lh = `<button type="button" data-nsel="network" class="${sel === "network" ? "sel" : ""}"><span class="dot" style="background:#14171C"></span>Network and line</button>`;
  if (netVehs().length) lh += `<div class="group">Vehicles</div>` + netVehs().map((v, i) => [v, i]).sort((a, b) => a[0].x_m - b[0].x_m).map(([v, i]) => `<button type="button" data-nsel="v${i}" class="${sel === "v" + i ? "sel" : ""}">
      <span class="dot" style="background:var(--accent)"></span>${esc(v.name)}<span class="pk">${fmt(qty(v.x_m), 0)} m</span></button>`).join("");
  for (const g of NET_GROUPS) {
    const items = netEls().map((e, i) => [e, i]).filter(([e]) => (NET_TYPES[e.type] || NET_TYPES.branch).group === g).sort((a, b) => (qty(a[0].x_m) || 0) - (qty(b[0].x_m) || 0));
    if (!items.length) continue;
    lh += `<div class="group">${esc(g)}</div>` + items.map(([e, i]) => `<button type="button" data-nsel="${i}" class="${sel === i ? "sel" : ""}">
      <span class="dot" style="background:${(NET_TYPES[e.type] || NET_TYPES.branch).color}"></span>${esc(e.name)}<span class="pk">${e.x_m !== undefined ? fmt(qty(e.x_m), 0) + " m" : ""}</span></button>`).join("");
  }
  $("netList").innerHTML = lh;
  netSchematic(cs, ext, sel);
  const dc = S.cache["harm.results"] && S.cache["harm.results"].data && S.cache["harm.results"].data.dc;
  const last = (e) => {
    if (!dc) return "";
    const s = dc.substations.find((r) => r.name === e.name); if (s) return s.on ? `${fmt(s.I)} A` : "blocked";
    const v = dc.vehicles.find((r) => r.name === e.name); return v ? `${fmt(v.U)} V` : "";
  };
  const rows = netEls().map((e, i) => ({ e, key: i, x: qty(e.x_m), label: (NET_TYPES[e.type] || { label: e.type }).label, sum: netSummary(e) }))
    .concat(netVehs().map((v, i) => ({ e: v, key: "v" + i, x: qty(v.x_m), label: "Vehicle", sum: `${fmt(v.P_kW, 0)} kW (project architecture)` })))
    .sort((a, b) => (a.x || 0) - (b.x || 0));
  $("netTable").innerHTML = `<thead><tr><th class="num">Distance (m)</th><th>Name</th><th>Type</th><th>Parameters</th><th class="num">Last calculation</th></tr></thead><tbody>` +
    rows.map((r) => `<tr class="click ${sel === r.key ? "sel" : ""}" data-nsel="${r.key}"><td class="num">${Number.isFinite(r.x) ? fmt(r.x, 0) : "—"}</td><td><b>${esc(r.e.name)}</b></td>
       <td>${esc(r.label)}</td><td class="muted">${esc(r.sum)}</td><td class="num">${esc(last(r.e))}</td></tr>`).join("") + "</tbody>";
}

function netSchematic(names, ext, sel) {
  const svg = $("schematic");
  const W = Math.max(680, svg.getBoundingClientRect().width || 900);
  const L = 64, R = 28, x = (m) => L + (m - ext[0]) / Math.max(1, ext[1] - ext[0]) * (W - L - R);
  const y0 = 96, dy = 40, yc = {};
  names.forEach((c, i) => { yc[c] = y0 + i * dy + (i > 0 ? 24 : 0); });
  const rails = names.slice(1);
  const yRail = Math.max(...names.map((c) => yc[c]), y0), yVeh = yRail + 36, H = yVeh + 74;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.style.height = H + "px";
  let s = "";
  const km = Math.max(1, Math.ceil((ext[1] - ext[0]) / 1000)), step = km > 16 ? 2 : 1;
  for (let k = 0; k <= km; k += step) {
    const xm = ext[0] + k * 1000;
    if (xm > ext[1] + 1) break;
    s += `<line x1="${x(xm)}" y1="20" x2="${x(xm)}" y2="${H - 26}" stroke="#E6E8EC" stroke-dasharray="3 4"/><text x="${x(xm)}" y="${H - 8}" text-anchor="middle" font-size="11" font-family="var(--mono)" fill="#5A6270">${k} km</text>`;
  }
  const joints = netEls().filter((e) => e.type === "insulated_joint");
  for (const c of names) {
    const cuts = joints.filter((j) => (j.conductors || ["rail1", "rail2"]).includes(c)).map((j) => x(qty(j.x_m))).sort((a, b) => a - b);
    const xs = [x(ext[0])];
    cuts.forEach((cx) => xs.push(cx - 4, cx + 4));
    xs.push(x(ext[1]));
    for (let i = 0; i < xs.length; i += 2) s += `<line x1="${xs[i]}" y1="${yc[c]}" x2="${xs[i + 1]}" y2="${yc[c]}" stroke="${c === names[0] ? "#14171C" : "#6B7280"}" stroke-width="3"/>`;
    s += `<text x="${L - 10}" y="${yc[c] + 4}" text-anchor="end" font-size="11" font-family="var(--mono)" fill="#5A6270">${esc(c)}</text>`;
    cuts.forEach((cx) => { s += `<line x1="${cx}" y1="${yc[c] - 9}" x2="${cx}" y2="${yc[c] + 9}" stroke="#14171C" stroke-width="2"/>`; });
  }
  const ring = (i) => sel === i ? `stroke="#14171C" stroke-width="2.5"` : `stroke="none"`;
  netVehs().forEach((v, i) => {
    const X = x(qty(v.x_m)), key = "v" + i;
    s += `<line x1="${X}" y1="${y0 + 3}" x2="${X}" y2="${yVeh}" stroke="var(--accent)" stroke-width="1.5" stroke-dasharray="4 3"/><g class="hit" data-nsel="${key}"><rect x="${X - 34}" y="${yVeh}" width="68" height="30" rx="6" fill="var(--accent)" ${ring(key)}/>
      <text x="${X}" y="${yVeh + 19}" text-anchor="middle" font-size="12" font-weight="600" fill="#fff">${esc(v.name)}</text></g><text x="${X}" y="${yVeh + 46}" text-anchor="middle" font-size="11" font-family="var(--mono)" fill="#5A6270">${fmt(v.P_kW, 0)} kW</text>`;
  });
  netEls().forEach((e, i) => {
    const xm = qty(e.x_m);
    if (!Number.isFinite(xm)) return;
    const X = x(xm), hit = `class="hit" data-nsel="${i}"`;
    if (e.type === "substation") {
      s += `<line x1="${X}" y1="58" x2="${X}" y2="${y0}" stroke="var(--primary)" stroke-width="2"/><g ${hit}><rect x="${X - 32}" y="16" width="64" height="42" rx="6" fill="var(--primary)" ${ring(i)}/>
        <text x="${X}" y="34" text-anchor="middle" font-size="12" font-weight="600" fill="#fff">${esc(e.name)}</text><text x="${X}" y="49" text-anchor="middle" font-size="10" fill="#fff" opacity=".85">${esc(netSummary(e).split(" ·")[0])}</text></g>`;
    } else if (e.type === "vehicle") {
      s += `<line x1="${X}" y1="${y0 + 3}" x2="${X}" y2="${yVeh}" stroke="var(--accent)" stroke-width="1.5" stroke-dasharray="4 3"/><g ${hit}><rect x="${X - 34}" y="${yVeh}" width="68" height="30" rx="6" fill="var(--accent)" ${ring(i)}/>
        <text x="${X}" y="${yVeh + 19}" text-anchor="middle" font-size="12" font-weight="600" fill="#fff">${esc(e.name)}</text></g><text x="${X}" y="${yVeh + 46}" text-anchor="middle" font-size="11" font-family="var(--mono)" fill="#5A6270">${esc(e.P_W ?? "")}</text>`;
    } else if (e.type === "impedance_bond" && rails.length >= 2) {
      const ym = (yc[rails[0]] + yc[rails[1]]) / 2, side = String(e.a || "").endsWith(":L") ? -12 : String(e.a || "").endsWith(":R") ? 12 : 0;
      s += `<g ${hit}><circle cx="${X + side}" cy="${ym}" r="9" fill="#fff" stroke="var(--bond)" stroke-width="2"/>${sel === i ? `<circle cx="${X + side}" cy="${ym}" r="13" fill="none" stroke="#14171C" stroke-width="2"/>` : ""}</g>`;
    } else if (e.type === "insulated_joint") {
      s += `<g ${hit}><rect x="${X - 7}" y="${y0 - 14}" width="14" height="${yRail - y0 + 28}" fill="transparent" ${sel === i ? 'stroke="#14171C" stroke-width="2" rx="4"' : ""}/></g>`;
    } else if (e.type === "track_circuit_rx" || e.type === "track_circuit_tx") {
      s += `<g ${hit}><rect x="${X - 22}" y="${yRail + 12}" width="44" height="18" rx="9" fill="#F1EFFD" stroke="var(--tc)" ${sel === i ? 'stroke-width="2.5"' : ""}/><text x="${X}" y="${yRail + 25}" text-anchor="middle" font-size="10" font-weight="600" fill="#4836B8">${esc(e.name)}</text></g>`;
    } else {
      s += `<g ${hit}><rect x="${X - 5}" y="${yRail + 14}" width="10" height="10" rx="2" fill="#6B7280" ${ring(i)}/></g>`;
    }
  });
  svg.innerHTML = s;
}

function netField(label, key, value, path) {
  if (value !== null && typeof value === "object") return `<div class="field"><span>${esc(label)}</span><span class="obj">${Array.isArray(value) ? `list (${value.length})` : "object"} · see YAML</span></div>`;
  return `<label class="field"><span>${esc(label)}</span><input type="text" data-npath="${esc(path)}" data-nkey="${esc(key)}" value="${esc(value ?? "")}"></label>`;
}

function netProps() {
  const p = $("netProps");
  const h = S.project.harmonics;
  if (S.ui.netSel === "network") {
    const n = h.network, a = h.analysis || (h.analysis = {});
    h.line = h.line || {};
    p.innerHTML = `<div class="props-head"><span class="badge">Network</span><h2>${esc(n.name || "Network")}</h2><span class="muted">General parameters, line, conductors and analysis</span></div>
      <fieldset><legend>Network</legend>${bound("harm", "network.name", "Name")}${bound("harm", "network.extent_m.0", "Start", "m")}${bound("harm", "network.extent_m.1", "End", "m")}
        ${bound("harm", "network.mesh_step_m", "Mesh for profiles", "m")}${bound("harm", "network.line_model", "Line model", "", { options: [["exact", "exact"], ["pi", "π cells"]] })}</fieldset>
      <fieldset><legend>Line (simple fields)</legend>${bound("harm", "line.catenary.R_ohm_per_km", "Catenary specific resistance", "Ω/km", { placeholder: "from the matrix" })}
        ${bound("harm", "line.catenary.L_mH_per_km", "Catenary specific inductance", "mH/km", { placeholder: "from the matrix" })}
        ${bound("harm", "line.catenary.C_nF_per_km", "Catenary capacitance to earth", "nF/km", { placeholder: "from the matrix", help: "Capacitance of the catenary to earth per km, as usually quoted (it already covers rails and earth, since the rails lie at ground level). It is distributed along the line, never lumped at the ends: it creates the line resonances that shape the harmonic and EMC results. With several catenary conductors it is shared equally." })}
        ${bound("harm", "line.rails.R_ohm_per_km", "Rail specific resistance (each rail)", "Ω/km", { placeholder: "from the matrix" })}
        ${bound("harm", "line.rails.L_mH_per_km", "Rail specific inductance (each rail)", "mH/km", { placeholder: "from the matrix" })}
        <p class="hint">They replace the self values of the conductor matrices; mutual inductances and leakages stay as in «conductors».</p></fieldset>
      <fieldset><legend>Analysis</legend>${bound("harm", "analysis.f_max_Hz", "Maximum frequency", "Hz")}${bound("harm", "analysis.dc_load_flow", "DC load flow", "", { options: [["true", "yes"], ["false", "no"]] })}</fieldset>
      <fieldset><legend>Conductors, AC grid and scans (YAML)</legend>
        <select id="yamlSection" aria-label="Section"><option value="conductors">conductors</option><option value="grid">grid</option><option value="analysis">analysis</option></select>
        <textarea id="yamlText" spellcheck="false" aria-label="Section in YAML"></textarea><div class="row"><button type="button" class="btn" id="yamlApply">Apply YAML</button></div></fieldset>`;
    const load = async () => { const r = await api("/api/dump", { obj: h[$("yamlSection").value] ?? {} }); $("yamlText").value = r.text; };
    $("yamlSection").onchange = load;
    load();
    $("yamlApply").onclick = async () => {
      const r = await busy("Checking YAML…", () => api("/api/parse", { text: $("yamlText").value }));
      if (!r) return;
      h[$("yamlSection").value] = r.value;
      toast("YAML applied");
      netChanged(true);
    };
    return;
  }
  if (typeof S.ui.netSel === "string" && S.ui.netSel.startsWith("v")) {
    const i = Number(S.ui.netSel.slice(1)), v = netVehs()[i];
    if (!v) { S.ui.netSel = "network"; return netProps(); }
    p.innerHTML = `<div class="props-head"><span class="badge" style="color:var(--accent)">Vehicle</span><h2>${esc(v.name)}</h2><span class="muted">Same architecture as the project vehicle</span></div>
      <fieldset><legend>Parameters</legend>
        <label class="field"><span>Name</span><input type="text" data-nv="name" value="${esc(v.name)}"></label>
        <label class="field"><span>Distance <em>m</em></span><input type="text" data-nv="x_m" value="${esc(v.x_m)}"></label>
        <label class="field"><span>Power drawn (+) or regenerated (−) <em>kW</em></span><input type="text" data-nv="P_kW" value="${esc(v.P_kW)}"></label>
        <label class="check"><input type="checkbox" data-nv="emission" ${v.emission ? "checked" : ""}> Harmonic emission of its motor converters ${helpBtn("The vehicle also injects the line current of its motor converters, each one through its own path, at the operating point of the Line Harmonics Report (high-fidelity model, pantograph short-circuited: its Norton equivalent). Without it, the vehicle is only its input admittance.")}</label></fieldset>
      <p class="hint">The input impedance comes from the line filter and DC link of the architecture (see Vehicle impedance).</p>
      <div class="row"><button type="button" class="btn danger" id="netDel">Delete</button></div>`;
    p.querySelectorAll("[data-nv]").forEach((inp) => inp.addEventListener("change", () => {
      const k = inp.dataset.nv;
      if (k === "name") {
        const nv = inp.value.trim();
        if (!nv || netVehs().some((x, j) => j !== i && x.name === nv) || netEls().some((x) => x.name === nv)) { toast("Empty or repeated name", true); inp.value = v.name; return; }
        netRefs(v.name, nv);
        v.name = nv;
      } else if (k === "emission") v.emission = inp.checked;
      else v[k] = scalar(inp.value, v[k]);
      netChanged(true);
    }));
    $("netDel").onclick = () => { const x = netVehs().splice(i, 1)[0]; netRefs(x.name, null); S.ui.netSel = "network"; netChanged(true); };
    return;
  }
  const e = netEls()[S.ui.netSel];
  if (!e) { S.ui.netSel = "network"; return netProps(); }
  const t = NET_TYPES[e.type] || { label: e.type, color: "#6B7280" };
  let html = `<div class="props-head"><span class="badge" style="color:${t.color}">${esc(t.label)}</span><h2>${esc(e.name)}</h2><span class="muted">${esc(netSummary(e))}</span></div>
    <fieldset><legend>Parameters</legend>${netField("Name", "name", e.name, "")}${e.x_m !== undefined ? netField("Distance (m)", "x_m", e.x_m, "") : ""}
      ${Object.entries(e).filter(([k]) => !["type", "name", "x_m"].includes(k)).map(([k, v]) => netField(k, k, v, "")).join("")}</fieldset>`;
  if (e.type === "substation" && e.rectifier && Array.isArray(e.rectifier.bridges)) {
    html += `<fieldset><legend>Rectifier · ${esc(e.rectifier.connection || "parallel")}</legend>` + e.rectifier.bridges.map((b, bi) =>
      Object.entries(b).map(([k, v]) => netField(`Bridge ${bi + 1} · ${k}`, k, v, `rectifier.bridges.${bi}`)).join("")).join("") + "</fieldset>";
  }
  html += `<fieldset><legend>Whole element (YAML)</legend><textarea id="yamlText" spellcheck="false" aria-label="Element in YAML"></textarea>
    <div class="row"><button type="button" class="btn" id="yamlApply">Apply YAML</button><button type="button" class="btn danger" id="netDel">Delete</button></div>
    <p class="hint">Node references: ocl, rail1:L / rail1:R next to a joint, rail1@2800, B1L.c, earth.</p></fieldset>`;
  p.innerHTML = html;
  api("/api/dump", { obj: e }).then((r) => { if ($("yamlText")) $("yamlText").value = r.text; }).catch(() => {});
  p.querySelectorAll("[data-nkey]").forEach((inp) => inp.addEventListener("change", () => {
    let obj = e;
    if (inp.dataset.npath) for (const k of inp.dataset.npath.split(".")) obj = obj[k];
    const k = inp.dataset.nkey;
    if (k === "name") {
      const v = inp.value.trim();
      if (!v || netEls().some((x, i) => i !== S.ui.netSel && x.name === v)) { toast("Empty or repeated name", true); inp.value = e.name; return; }
      netRefs(e.name, v);
      e.name = v; return netChanged(true);
    }
    const val = scalar(inp.value, obj[k]);
    if (val === undefined || val === "") delete obj[k]; else obj[k] = val;
    netChanged(k === "x_m");
  }));
  $("yamlApply").onclick = async () => {
    const r = await busy("Checking YAML…", () => api("/api/parse", { text: $("yamlText").value }));
    if (!r) return;
    if (!r.value || !r.value.type || !r.value.name) { toast("The element needs at least type and name", true); return; }
    netEls()[S.ui.netSel] = r.value;
    toast("YAML applied");
    netChanged(true);
  };
  $("netDel").onclick = () => { const x = netEls().splice(S.ui.netSel, 1)[0]; S.ui.netSel = "network"; toast(`Deleted ${x.name}`); netRefs(x.name, null); netChanged(true); };
}
/* References to network elements follow a rename and are removed with a deletion (REQ-HARM-010). */
function netRefs(oldName, newName) {
  const h = S.project.harmonics || {};
  const a = h.analysis || {};
  const hits = (ref) => typeof ref === "string" && (ref === oldName || ref.startsWith(oldName + ":"));
  const ren = (ref) => (newName ? newName + ref.slice(oldName.length) : ref);
  let changed = 0;
  if (Array.isArray(a.impedance_scans)) {
    a.impedance_scans = a.impedance_scans.filter((sc) => {
      const ports = Array.isArray(sc.port) ? sc.port : [sc.port];
      if (!ports.some(hits)) return true;
      changed++;
      if (!newName) return false;
      sc.port = Array.isArray(sc.port) ? sc.port.map((r) => (hits(r) ? ren(r) : r)) : ren(sc.port);
      return true;
    });
  }
  for (const r of (S.project.emc || {}).requirements || []) {
    if (!r.target || r.target === "*") continue;
    const list = String(r.target).split(",").map((x) => x.trim()).filter(Boolean);
    if (!list.includes(oldName)) continue;
    changed++;
    const nl = newName ? list.map((x) => (x === oldName ? newName : x)) : list.filter((x) => x !== oldName);
    r.target = nl.length ? nl.join(", ") : "*";
  }
  if (changed) toast(`${changed} reference${changed > 1 ? "s" : ""} to ${oldName} ${newName ? "renamed" : "removed"} (scans, EMC targets)`);
}

ON_BIND.harm = () => { if (S.route === "harm.network") netDraw(); };

/* ================================================================== vehicle impedance */
page("harm.vehicle", {
  render(el) {
    if (!harmEnsure(el)) return;
    const vehs = netVehs();
    el.innerHTML = pageHead("Vehicle impedance", "Input impedance of the project vehicle (from the architecture) and the network seen from its pantograph",
      vehs.length ? `<div class="pills">${vehs.map((x) => `<button type="button" data-hvsel="${esc(x.name)}" class="${x.name === S.ui.hv ? "sel" : ""}">${esc(x.name)}</button>`).join("")}</div>` : "") +
      `<div class="grid-side"><div class="card"><div class="card-head"><span class="card-title">From the architecture</span></div><div class="card-body" id="hvIn"><p class="empty">Loading…</p></div></div>
       <div class="stack" id="hvOut"></div></div>`;
    if (!vehs.length) { $("hvOut").innerHTML = '<p class="empty">Add a vehicle to the network (Network → Add element → Vehicle).</p>'; }
    if (vehs.length && !vehs.find((v) => v.name === S.ui.hv)) S.ui.hv = vehs[0].name;
    el.querySelectorAll("[data-hvsel]").forEach((b) => b.onclick = () => { S.ui.hv = b.dataset.hvsel; refresh(); });
    api("/api/harm/vehicle_input", { project: S.project }).then((vi) => {
      $("hvIn").innerHTML = `${(vi.warnings || []).map((w) => `<div class="banner">${esc(w)}</div>`).join("")}
        <div class="kv"><span>Equivalent resistance ${helpBtn("Series resistance between the pantograph and the DC bus, from the connections drawn in the power architecture (filters in parallel divide it, filters and cables in series add).")}</span><b>${fmt(vi.R_ohm * 1e3, 1)} mΩ</b></div>
        <div class="kv"><span>Equivalent inductance</span><b>${fmt(vi.L_mH, 3)} mH</b></div><div class="kv"><span>Capacitance (filter + DC link)</span><b>${fmt(vi.C_mF, 2)} mF</b></div>
        <div class="kv"><span>Resonance of the input circuit</span><b>${vi.resonance_Hz ? fmt(vi.resonance_Hz, 1) + " Hz" : "—"}</b></div>
        <div class="kv"><span>Nominal line voltage</span><b>${fmt(vi.U_nom_V, 0)} V</b></div>
        <div class="kv"><span>Equivalent values</span><b>${vi.reducible ? "exact" : "indicative"}</b></div>
        <details class="eqsteps" open><summary>How the equivalent was obtained</summary><ol>${(vi.steps || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ol></details>
        <p class="hint">The circuit follows the connections drawn in the power architecture (line filters, DC links and line-side cables, in series or in parallel); edit the values and the connections there. Every vehicle on the network uses it.</p>
        <fieldset><legend>Plots ${helpBtn("Admittance Y = 1/Z shows the resonances of the input filter as peaks. The choice also applies to the impedance scans of the results and to the exports.")}</legend>
          <label class="field"><span>Quantity</span><select id="hvQ"><option value="impedance">Impedance Z</option><option value="admittance" ${hvView().quantity === "admittance" ? "selected" : ""}>Admittance Y = 1/Z</option></select></label>
          <label class="field"><span>Magnitude</span><select id="hvS"><option value="linear">${hvView().quantity === "admittance" ? "S" : "Ω"} (log-log)</option><option value="dB" ${hvView().scale === "dB" ? "selected" : ""}>${hvView().quantity === "admittance" ? "dBS" : "dBΩ"}</option></select></label></fieldset>
        ${vehs.length ? '<button type="button" class="btn primary block" id="hvCalc">Calculate impedances</button>' : ""}`;
      if ($("hvCalc")) $("hvCalc").onclick = harmVehCalc;
      const upd = () => {
        const a = S.project.harmonics.analysis || (S.project.harmonics.analysis = {});
        a.impedance_view = { quantity: $("hvQ").value, scale: $("hvS").value };
        markDirty("harm");
        if (S.cache["harm.vehicle"]) harmVehCalc(); else refresh();
      };
      $("hvQ").onchange = upd;
      $("hvS").onchange = upd;
    }).catch((e) => { $("hvIn").innerHTML = `<div class="banner error">${esc(e.message)}</div>`; });
    const c = S.cache["harm.vehicle"];
    const res = c && c.data && c.data.name === S.ui.hv ? c.data : null;
    if (vehs.length) $("hvOut").innerHTML = res ? (res.resonance_Hz ? `<div class="banner info">Series resonance of the input filter ≈ ${fmt(res.resonance_Hz, 1)} Hz</div>` : "") + figuresHtml(res.figures, false)
      : '<p class="empty">Press «Calculate impedances».</p>';
  },
});

function hvView() { return ((S.project.harmonics || {}).analysis || {}).impedance_view || { quantity: "impedance", scale: "linear" }; }

async function harmVehCalc() {
  const v = hvView();
  const r = await job("Calculating impedances…", "/api/harm/vehicle", { project: S.project, name: S.ui.hv, quantity: v.quantity, scale: v.scale });
  if (r) { S.cache["harm.vehicle"] = { data: r, stale: false }; refresh(); }
}

/* ================================================================== EMC requirements */
/* Elements a requirement can be evaluated on, and the names in its target that are not in the network (REQ-EMC-009). */
function emcTargetNames(quantity) {
  const q = (S.lib.emc_quantities || {})[quantity] || {};
  const h = S.project.harmonics || {};
  if (q.element === "vehicle") return (h.vehicles || []).map((v) => v.name).concat((h.elements || []).filter((e) => e.type === "vehicle").map((e) => e.name));
  return (h.elements || []).filter((e) => e.type === q.element).map((e) => e.name);
}
function emcInvalid(r) {
  if (!r.target || r.target === "*") return [];
  const names = emcTargetNames(r.quantity);
  return String(r.target).split(",").map((x) => x.trim()).filter((x) => x && !names.includes(x));
}

page("harm.emc", {
  render(el) {
    const reqs = S.project.emc.requirements;
    if (S.ui.emcSel === undefined || S.ui.emcSel >= reqs.length) S.ui.emcSel = reqs.length ? 0 : -1;
    const Q = S.lib.emc_quantities;
    const sets = [...new Set(reqs.map((r) => r.set || ""))];
    el.innerHTML = pageHead("EMC requirements", "Limits by frequency band, grouped in requirement sets (library files shared between projects)",
      `<button type="button" class="btn" id="emcImport">Load requirement set…</button><button type="button" class="btn" id="emcExport">Export requirements and evaluation</button>
       <button type="button" class="btn primary" id="emcNew">New requirement</button>`) + `
      <div class="grid-side wide"><div class="stack">${sets.map((st) => `<div class="card"><div class="card-head"><span class="card-title">${esc(st || "Project requirements")}</span><span class="grow"></span>
          <button type="button" class="btn small" data-setx="${esc(st)}" title="Save this set as a library file">Save set</button>
          ${st ? `<button type="button" class="btn small danger" data-setdel="${esc(st)}" aria-label="Remove set ${esc(st)}">×</button>` : ""}</div>
        <div class="element-list pad">${reqs.map((r, i) => [r, i]).filter(([r]) => (r.set || "") === st).map(([r, i]) => `<button type="button" data-emc="${i}" class="${i === S.ui.emcSel ? "sel" : ""}"><span class="dot" style="background:var(--primary)"></span>
          <span><b>${esc(r.id)}</b> ${esc(r.name)}${emcInvalid(r).length ? ' <span class="tag bad" title="Its target names elements that are not in the network">target not found</span>' : ""}<br><span class="muted">${esc((Q[r.quantity] || {}).label || r.quantity)} · ${(r.bands || []).length} bands</span></span></button>`).join("")}</div></div>`).join("") || '<p class="empty">No requirements yet: load a requirement set or create one.</p>'}
        <p class="hint">A set is a YAML or Excel file (e.g. one per standard or track-circuit type). Load the ones that apply to this project; they are not redefined in each project.</p></div>
        <div id="emcEdit"></div></div>`;
    el.querySelectorAll("[data-emc]").forEach((b) => b.onclick = () => { S.ui.emcSel = Number(b.dataset.emc); refresh(); });
    el.querySelectorAll("[data-setx]").forEach((b) => b.onclick = async () => {
      const blob = await busy("Saving set…", () => api("/api/emc/set_file", { project: S.project, set: b.dataset.setx }));
      if (blob) download(blob, `${(b.dataset.setx || "project_requirements").replace(/\W+/g, "_")}.yaml`);
    });
    el.querySelectorAll("[data-setdel]").forEach((b) => b.onclick = () => {
      if (!confirm(`Remove the requirements of the set «${b.dataset.setdel}» from this project?`)) return;
      S.project.emc.requirements = reqs.filter((r) => (r.set || "") !== b.dataset.setdel);
      markDirty("harm");
      refresh();
    });
    $("emcNew").onclick = () => {
      reqs.push({ id: `EMC-${String(reqs.length + 1).padStart(2, "0")}`, name: "New requirement", reference: "", quantity: "line_current", target: "*",
        unit: "A", integration_ms: 500, notes: "", set: "", bands: [{ f_c_Hz: 100, bw_Hz: 20, filter: "rect", order: 1, limit: 1 }] });
      S.ui.emcSel = reqs.length - 1;
      markDirty("harm");
      refresh();
    };
    $("emcImport").onclick = async () => {
      const f = await pickFile(".yaml,.yml,.xlsx", true);
      if (!f) return;
      const r = await busy("Loading set…", () => api("/api/emc/import", { name: f.name, data: f.data }));
      if (!r) return;
      const had = reqs.filter((q) => (q.set || "") === r.set).length;
      if (had && !confirm(`The set «${r.set}» is already loaded (${had} requirements). Replace it?`)) return;
      S.project.emc.requirements = reqs.filter((q) => (q.set || "") !== r.set).concat(r.requirements);
      S.ui.emcSel = S.project.emc.requirements.length - r.requirements.length;
      markDirty("harm");
      toast(`Loaded «${r.set}»: ${r.requirements.length} requirements`);
      refresh();
    };
    $("emcExport").onclick = emcExport;
    emcEditor();
  },
});

async function emcExport() {
  const m = S.ui.meas && S.ui.meas.handle ? S.ui.meas : null;
  const b = await job("Evaluating and exporting…", "/api/emc/export", { project: S.project, measurement: m });
  if (b) download(b, "emc_requirements.xlsx");
}

function emcEditor() {
  const box = $("emcEdit");
  const reqs = S.project.emc.requirements;
  const r = reqs[S.ui.emcSel];
  if (!r) { box.innerHTML = '<p class="empty">Create or load a requirement.</p>'; return; }
  const Q = S.lib.emc_quantities, F = S.lib.emc_filters;
  box.innerHTML = `<div class="card"><div class="card-head"><span class="card-title">${esc(r.id)}</span><span class="grow"></span>
      <button type="button" class="btn small" id="emcDup">Duplicate</button><button type="button" class="btn small danger" id="emcDel">Delete</button></div>
    <div class="card-body form two-col">
      <label class="field"><span>Id</span><input type="text" data-er="id" value="${esc(r.id)}"></label>
      <label class="field"><span>Name</span><input type="text" data-er="name" value="${esc(r.name)}"></label>
      <label class="field"><span>Reference (standard, specification)</span><input type="text" data-er="reference" value="${esc(r.reference || "")}"></label>
      <label class="field"><span>Requirement set</span><input type="text" data-er="set" value="${esc(r.set || "")}" placeholder="project requirements"></label>
      <label class="field"><span>Evaluated quantity</span><select data-er="quantity">${opt(Object.entries(Q).map(([k, q]) => [k, q.label]), r.quantity)}</select></label>
      <div class="field col"><span>Elements ${helpBtn("Only the elements of the current network that this quantity applies to are offered. «All» follows the network as it changes.")}</span>
        <div class="chips-check">${(() => {
          const names = emcTargetNames(r.quantity), all = !r.target || r.target === "*";
          const sel = all ? [] : String(r.target).split(",").map((x) => x.trim()).filter(Boolean);
          return `<label class="chip-check${all ? " on" : ""}"><input type="checkbox" data-etall ${all ? "checked" : ""}>All</label>`
            + names.map((n) => `<label class="chip-check${!all && sel.includes(n) ? " on" : ""}"><input type="checkbox" data-et="${esc(n)}" ${!all && sel.includes(n) ? "checked" : ""}>${esc(n)}</label>`).join("")
            + sel.filter((n) => !names.includes(n)).map((n) => `<button type="button" class="chip-check bad" data-etx="${esc(n)}" title="Not in the network: remove">${esc(n)} · not in the network ×</button>`).join("")
            + (names.length ? "" : '<span class="hint">No element of this kind in the network yet.</span>');
        })()}</div></div>
      <label class="field"><span>Unit of the limit</span><select data-er="unit">${opt(S.lib.emc_units.map((u) => [u, u === "dBuA" ? "dBµA" : u]), r.unit)}</select></label>
      <label class="field"><span>Integration time <em>ms</em></span><input type="text" data-er="integration_ms" value="${esc(r.integration_ms ?? 500)}"></label>
      <label class="field"><span>Notes</span><input type="text" data-er="notes" value="${esc(r.notes || "")}"></label>
    </div>
    <div class="card-foot muted">${r.quantity === "rx_current" ? "Evaluated at the track-circuit receivers placed in the network by distance." : "Evaluated at the vehicles or substations: the position of the track circuits does not matter."}</div>
    <div class="card-head"><span class="card-title">Bands</span><span class="muted">Evaluated value = RMS value at the output of the band filter</span><span class="grow"></span>
      <button type="button" class="btn small" id="emcBand">Add band</button></div>
    <div class="table-wrap"><table class="table edit"><thead><tr><th>Centre f (Hz)</th><th>Width (Hz)</th><th>Filter</th><th>Order</th><th>Limit (${esc(r.unit)})</th><th></th></tr></thead><tbody>
      ${(r.bands || []).map((b, i) => `<tr><td><input type="text" data-eb="${i}|f_c_Hz" value="${esc(b.f_c_Hz)}"></td><td><input type="text" data-eb="${i}|bw_Hz" value="${esc(b.bw_Hz)}"></td>
        <td><select data-eb="${i}|filter">${opt(Object.entries(F), b.filter)}</select></td><td><input type="text" data-eb="${i}|order" value="${esc(b.order ?? 1)}" ${b.filter === "butterworth" ? "" : "disabled"}></td>
        <td><input type="text" data-eb="${i}|limit" value="${esc(b.limit)}"></td><td><button type="button" class="btn small danger" data-ebdel="${i}" aria-label="Delete band">×</button></td></tr>`).join("")}
    </tbody></table></div>
    <div class="card-foot muted">The integration time sets the FFT window when measurements are evaluated. It plays no role in the model (steady state).</div></div>`;
  box.querySelectorAll("[data-er]").forEach((inp) => inp.addEventListener("change", () => {
    const k = inp.dataset.er;
    r[k] = k === "integration_ms" ? scalar(inp.value, r[k]) : inp.value;
    markDirty("harm");
    if (["id", "name", "quantity", "unit", "set"].includes(k)) refresh();
  }));
  const setTarget = (list) => { r.target = list.length ? list.join(", ") : "*"; markDirty("harm"); refresh(); };
  const cur = () => (!r.target || r.target === "*" ? [] : String(r.target).split(",").map((x) => x.trim()).filter(Boolean));
  const all = box.querySelector("[data-etall]");
  if (all) all.onchange = () => setTarget(all.checked ? [] : emcTargetNames(r.quantity).slice(0, 1));
  box.querySelectorAll("[data-et]").forEach((c) => c.onchange = () => {
    const l = cur().filter((x) => x !== c.dataset.et);
    if (c.checked) l.push(c.dataset.et);
    setTarget(l);
  });
  box.querySelectorAll("[data-etx]").forEach((b) => b.onclick = () => setTarget(cur().filter((x) => x !== b.dataset.etx)));
  box.querySelectorAll("[data-eb]").forEach((inp) => inp.addEventListener("change", () => {
    const [i, k] = inp.dataset.eb.split("|");
    r.bands[Number(i)][k] = k === "filter" ? inp.value : scalar(inp.value, r.bands[Number(i)][k]);
    markDirty("harm");
    if (k === "filter") emcEditor();
  }));
  box.querySelectorAll("[data-ebdel]").forEach((b) => b.onclick = () => { r.bands.splice(Number(b.dataset.ebdel), 1); markDirty("harm"); emcEditor(); });
  $("emcBand").onclick = () => { const l = r.bands[r.bands.length - 1] || { f_c_Hz: 100, bw_Hz: 20, filter: "rect", order: 1, limit: 1 };
    r.bands.push({ ...l, f_c_Hz: Number(l.f_c_Hz) * 2 }); markDirty("harm"); emcEditor(); };
  $("emcDup").onclick = () => { reqs.splice(S.ui.emcSel + 1, 0, { ...clone(r), id: r.id + "-copy" }); S.ui.emcSel++; markDirty("harm"); refresh(); };
  $("emcDel").onclick = () => { reqs.splice(S.ui.emcSel, 1); S.ui.emcSel = Math.min(S.ui.emcSel, reqs.length - 1); markDirty("harm"); refresh(); };
}

/* ================================================================== measurements (FFT) */
page("harm.meas", {
  render(el) {
    const m = S.ui.meas || (S.ui.meas = { handle: null, name: null, size: 0, time: null, fs: null, channel: null, vars: [], scale: 1, unit: "A", window: "hann", window_s: 0.5, overlap: 0.5, requirement: "", quantity: "line_current" });
    const hasFile = !!m.handle;
    const reqs = S.project.emc.requirements.filter((q) => q.quantity === m.quantity);
    const Q = S.lib.emc_quantities;
    const c = S.cache["harm.meas"];
    const r = c && c.data;
    const vars = m.vars || [];
    el.innerHTML = pageHead("Measurements: FFT and evaluation", "CSV, MATLAB .mat (any version, also v7.3) or .fig file: choose the time vector and the channel",
      `<button type="button" class="btn" id="msExample">Example measurement</button><button type="button" class="btn" id="msOpen">Open CSV, .mat or .fig…</button>`) + `
      <div class="grid-side"><div class="card"><div class="card-body form">
        <div class="kv"><span>File</span><b>${esc(m.name || "—")}</b></div>${m.handle ? `<div class="kv"><span>Size</span><b>${fmtBytes(m.size)} · ${vars.length} variables</b></div>` : ""}
        <label class="field"><span>Time vector ${helpBtn("The variable with the time in seconds. If the file has none, choose «Sampling frequency» and give it.")}</span><select id="msTime">${vars.map((v) => `<option value="${esc(v.name)}" ${v.name === m.time ? "selected" : ""}>${esc(v.name)} · ${v.length}</option>`).join("")}<option value="" ${!m.time ? "selected" : ""}>Sampling frequency…</option></select></label>
        ${!m.time ? `<label class="field"><span>Sampling frequency <em>Hz</em></span><input type="text" id="msFs" value="${esc(m.fs ?? "")}"></label>` : ""}
        <label class="field"><span>Channel</span><select id="msChannel">${vars.filter((v) => v.name !== m.time).map((v) => `<option value="${esc(v.name)}" ${v.name === m.channel ? "selected" : ""}>${esc(v.name)} · ${v.length}</option>`).join("")}</select></label>
        <label class="field"><span>Scale factor</span><input type="text" id="msScale" value="${esc(m.scale)}"></label>
        <label class="field"><span>Unit of the signal</span><input type="text" id="msUnit" value="${esc(m.unit)}"></label>
        <label class="field"><span>Window</span><select id="msWindow"><option value="hann" ${m.window === "hann" ? "selected" : ""}>Hann</option><option value="rect" ${m.window === "rect" ? "selected" : ""}>Rectangular</option></select></label>
        <label class="field"><span>Window length <em>s</em></span><input type="text" id="msWin" value="${esc(m.window_s)}"></label>
        <label class="field"><span>Overlap <em>p.u.</em></span><input type="text" id="msOv" value="${esc(m.overlap)}"></label>
        <label class="field"><span>Spectrum plot up to <em>Hz</em> ${helpBtn("Maximum frequency shown in the spectrum plot. Empty: the full range, up to half the sampling frequency. Only the plot changes: the evaluation against the requirements always uses the full spectrum.")}</span><input type="text" id="msFmax" placeholder="automatic" value="${esc(m.f_max_Hz ?? "")}"></label>
        <label class="field"><span>Measured quantity</span><select id="msQty">${Object.entries(Q).map(([k, q]) => `<option value="${k}" ${k === m.quantity ? "selected" : ""}>${esc(q.label)}</option>`).join("")}</select></label>
        <label class="field"><span>Evaluate against</span><select id="msReq"><option value="">All the requirements of this quantity</option>${reqs.map((q) => `<option value="${esc(q.id)}" ${q.id === m.requirement ? "selected" : ""}>${esc(q.id)} · ${esc(q.name)}</option>`).join("")}</select></label>
        <button type="button" class="btn primary block" id="msRun" title="Shortcut: Ctrl+Enter" ${hasFile ? "" : "disabled"}>Analyse</button>
        <button type="button" class="btn block" id="msExport" ${hasFile ? "" : "disabled"}>Export evaluation (Excel)</button>
        <p class="hint">Amplitudes as RMS values with coherent gain correction; the bands correct the equivalent noise bandwidth of the window (ENBW). Each requirement is evaluated with its integration time as window and the worst window is given.</p></div></div>
      <div class="stack">${r ? measOut(r) : '<p class="empty">Open a CSV, .mat or .fig file, or load the example measurement.</p>'}</div></div>`;
    const sync = () => { m.channel = $("msChannel").value || null; m.time = $("msTime").value || null; if ($("msFs")) m.fs = Number($("msFs").value) || null; m.scale = Number($("msScale").value) || 1; m.unit = $("msUnit").value;
      m.window = $("msWindow").value; m.window_s = Number($("msWin").value) || 0.5; m.overlap = Number($("msOv").value) || 0; m.requirement = $("msReq").value; m.quantity = $("msQty").value;
      m.f_max_Hz = Number($("msFmax").value) > 0 ? Number($("msFmax").value) : null; };
    const run = async () => {
      sync();
      const out = await job("Calculating FFT…", "/api/meas/analyse", { project: S.project, measurement: m });
      if (out) { S.cache["harm.meas"] = { data: out, stale: false }; refresh(); }
    };
    $("msRun").onclick = run;
    $("msQty").onchange = () => { sync(); m.requirement = ""; refresh(); };
    $("msExport").onclick = () => { sync(); emcExport(); };
    $("msTime").onchange = () => { sync(); refresh(); };
    // The file is registered once on the local server (REQ-EMC-010); later calls refer to it by its handle.
    const loaded = (out, patch = {}) => {
      if (!out) return;
      const cols = out.columns;
      Object.assign(m, patch, { handle: out.measurement.handle, name: out.measurement.name, size: out.measurement.size,
        vars: cols.variables, time: cols.time, channel: cols.channel, fs: cols.fs });
      S.cache["harm.meas"] = null;
      if (S.cache["harm.line"]) S.cache["harm.line"].stale = true;
      refresh();                                     // draws the new time and channel lists first
      if (cols.skipped && cols.skipped.length)       // MATLAB objects are named, not offered (REQ-EMC-012)
        toast(tr(`Some variables are MATLAB objects and were not read: ${cols.skipped.map((v) => `${v.name} (${v.class})`).join(", ")}. ${cols.skipped_hint}`), "warn", 15000);
      if (m.time || m.fs) $("msRun").click();
    };
    $("msOpen").onclick = async () => {
      const desk = window.pywebview && window.pywebview.api && window.pywebview.api.pick_measurement;
      if (desk) {                                   // desktop: opened in place by its path, no upload
        const path = await window.pywebview.api.pick_measurement();
        if (path) loaded(await busy("Reading the file…", () => api("/api/meas/open", { path })));
        return;
      }
      const f = await pickRawFile(".csv,.txt,.mat,.fig,.h5,.hdf5");
      if (!f) return;
      loaded(await busy(`Loading ${f.name}…`, () => uploadFile("/api/meas/upload", f, (p) => {
        $("busyText").textContent = p < 1 ? `Loading ${f.name}… ${Math.round(p * 100)} % of ${fmtBytes(f.size)}` : "Reading the file…";
      })));
    };
    $("msExample").onclick = async () => loaded(await busy("Generating…", () => api("/api/meas/example")), { unit: "A" });
  },
});

function measOut(r) {
  const rows = r.evaluation.flatMap((e) => e.error ? [`<tr><td><b>${esc(e.id)}</b></td><td colspan="7" class="bad-text">${esc(e.error)}</td></tr>`]
    : e.bands.map((b) => `<tr><td><b>${esc(e.id)}</b></td><td class="num">${fmt(b.f_c_Hz, 0)}</td><td class="num">${fmt(b.bw_Hz, 0)}</td><td>${esc(b.filter)}</td>
      <td class="num">${fmt(b.value, 3)} ${esc(b.unit)}</td><td class="num">${fmt(b.limit, 3)}</td><td class="num">${b.margin_dB != null ? fmt(b.margin_dB, 1) + " dB" : "—"}</td>
      <td class="nowrap">${badge(b.pass)} <span class="muted">t = ${fmt(b.t_worst_s, 2)} s</span></td></tr>`));
  return `<div class="kpis">${kpi(fmt(r.fs, 0) + " Hz", "Sampling frequency")}${kpi(fmt(r.duration_s, 2) + " s", "Duration")}
      ${kpi(String(r.n_windows), `Windows · resolution ${fmt(r.df_Hz, 2)} Hz`)}${kpi(fmt(r.dc, 2), "Mean value (DC)")}</div>
    <div class="card"><div class="card-head"><span class="card-title">Evaluation against the requirements</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Requirement</th><th class="num">Centre f (Hz)</th><th class="num">Width (Hz)</th><th>Filter</th><th class="num">Value</th><th class="num">Limit</th><th class="num">Margin</th><th>Result</th></tr></thead>
      <tbody>${rows.join("") || '<tr><td colspan="8" class="muted">There are no requirements for this quantity.</td></tr>'}</tbody></table></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Main peaks (maximum over windows)</span></div><div class="table-wrap"><table class="table"><tbody><tr>
      ${r.peaks.map(([f, a]) => `<td class="num">${fmt(f, 1)} Hz<br><b>${fmt(a, 3)}</b></td>`).join("")}</tr></tbody></table></div></div>
    ${figuresHtml(r.figures, false)}`;
}

/* ================================================================== results */
page("harm.results", {
  render(el) {
    if (!harmEnsure(el)) return;
    const c = S.cache["harm.results"];
    el.innerHTML = pageHead("Harmonics results", "DC load flow, spectra, impedances and evaluation of the EMC requirements",
      `<button type="button" class="btn" id="hrZip">Export results (ZIP)</button><button type="button" class="btn" id="hrEmc">Export EMC evaluation (Excel)</button>
       <button type="button" class="btn primary" id="hrRun" title="Shortcut: Ctrl+Enter">Run case</button>`) + staleBanner("harm.results", "Run again") +
      `<div id="hrOut">${c ? harmOut(c.data) : '<p class="empty">Run the case to see the results.</p>'}</div>`;
    $("hrRun").onclick = harmRun;
    el.addEventListener("click", (ev) => { if (ev.target.dataset.recalc === "harm.results") harmRun(); });
    $("hrZip").onclick = async () => { const b = await job("Calculating and exporting…", "/api/harm/export", { project: S.project }); if (b) download(b, "harmonics_results.zip"); };
    $("hrEmc").onclick = emcExport;
  },
});

async function harmRun() {
  const rev = S.rev;
  const r = await job("Calculating DC load flow, harmonics and EMC requirements…", "/api/harm/run", { project: S.project }, { route: "harm.results" });
  if (!r) return;
  S.cache["harm.results"] = { data: r, stale: S.rev !== rev };
  if (S.route === "harm.results") refresh();
  toast(`Calculation finished: ${r.n_freqs} frequencies`);
}

function harmOut(r) {
  const dc = r.dc;
  const maxRx = Math.max(0, ...(r.receivers || []).map((x) => x.max_mA || 0));
  const nEmc = r.emc.length, okEmc = r.emc.filter((e) => e.pass).length;
  let h = `<div class="kpis">${kpi(dc ? (dc.converged ? "Converged" : "Not converged") : "—", `DC load flow${dc ? ` · ${dc.iterations} iterations` : ""}`, dc && dc.converged ? "ok" : "bad")}
    ${kpi(String(r.n_freqs), `Frequencies up to ${fmt(r.f_max, 0)} Hz`)}${kpi((r.receivers || []).length ? fmt(maxRx, 2) + " mA" : "—", "Maximum current in receivers")}
    ${kpi(nEmc ? `${okEmc} / ${nEmc}` : "—", "EMC requirements met", nEmc ? (okEmc === nEmc ? "ok" : "bad") : "")}</div>`;
  if ((r.warnings || []).length) h += `<div class="banner"><div><b>Some items were skipped; everything else was calculated.</b><ul class="warn-list">${r.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul></div></div>`;
  if (nEmc) {
    const rows = r.emc.flatMap((e) => e.error ? [`<tr><td><b>${esc(e.id)}</b></td><td colspan="6" class="muted">${esc(e.error)}</td><td><span class="tag">Not evaluated</span></td></tr>`]
      : e.targets.flatMap((t) => t.bands.map((b) => `<tr><td><b>${esc(e.id)}</b></td><td>${esc(t.target)}</td><td class="num">${fmt(b.f_c_Hz, 0)}</td><td class="num">${fmt(b.bw_Hz, 0)}</td>
        <td class="num">${fmt(b.value, 3)} ${esc(b.unit)}</td><td class="num">${fmt(b.limit, 3)}</td><td class="num">${b.margin_dB != null ? fmt(b.margin_dB, 1) + " dB" : "—"}</td><td>${badge(b.pass)}</td></tr>`)));
    h += `<div class="card"><div class="card-head"><span class="card-title">Evaluation of the EMC requirements (model)</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Requirement</th><th>Element</th><th class="num">Centre f (Hz)</th><th class="num">Width (Hz)</th><th class="num">Value</th><th class="num">Limit</th><th class="num">Margin</th><th>Result</th></tr></thead>
      <tbody>${rows.join("")}</tbody></table></div></div>`;
  }
  if (dc) {
    h += `<div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Substations</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Name</th><th class="num">Distance (m)</th><th class="num">I (A)</th><th class="num">U out (V)</th><th class="num">U negative (V)</th><th>State</th></tr></thead><tbody>
      ${dc.substations.map((s) => `<tr><td><b>${esc(s.name)}</b></td><td class="num">${fmt(s.x, 0)}</td><td class="num">${fmt(s.I)}</td><td class="num">${fmt(s.U)}</td><td class="num">${fmt(s.U_neg, 2)}</td><td>${s.on ? '<span class="tag ok">conducting</span>' : '<span class="tag bad">blocked</span>'}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Vehicles</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Name</th><th class="num">Distance (m)</th><th class="num">P (kW)</th><th class="num">U pant. (V)</th><th class="num">I (A)</th><th class="num">Rail–earth (V)</th></tr></thead><tbody>
      ${dc.vehicles.map((v) => `<tr><td><b>${esc(v.name)}</b></td><td class="num">${fmt(v.x, 0)}</td><td class="num">${fmt(v.P_kW)}</td><td class="num">${fmt(v.U)}</td><td class="num">${fmt(v.I)}</td><td class="num">${fmt(v.U_rail, 2)}</td></tr>`).join("")}</tbody></table></div></div></div>`;
  }
  return h + figuresHtml(r.figures, true);
}

/* ================================================================== Line Harmonics Report (REQ-HARM-014…021) */
/* Harmonic currents the vehicle injects into the line: SVPWM spectrum of the propulsion inverters, H(f) of the input
   circuit, line current against the line-current requirements, with an optional measurement overlaid. */
ON_BIND.line = () => refresh();

page("harm.line", {
  render(el) {
    const L = ROOTS.line();
    const c = S.cache["harm.line"];
    const r = c && c.data;
    const d = (r && r.defaults) || {};
    const ph = (k, dec = 0) => (d[k] != null ? { placeholder: `${fmt(d[k], dec)} (architecture)` } : {});
    const m = S.ui.meas;
    const hasMeas = !!(m && m.handle);
    const reqs = S.project.emc.requirements.filter((q) => q.quantity === "line_current");
    const torque = L.input === "torque";
    const method = L.method || "hifi";
    const convs = S.project.architecture.nodes.filter((x) => x.type === "traction_inverter");
    const oos = new Set(L.out_of_service || []);
    const cases = (S.project.performance && S.project.performance.cases) || [];
    const hifiForm = `<fieldset><legend>Operating point ${helpBtn("Each motor converter gets its own operating point from its motors: the speed of the vehicle with the gear ratio and wheel of each motor (and its speed factor), and the torque as a share of the envelope (negative = braking). Or a motor speed and torque for all of them.")}</legend>
          ${bound("line", "op_input", "Given by", "", { options: [["vehicle", "Vehicle speed + effort"], ["motor", "Motor speed + torque"]] })}
          ${(L.op_input || "vehicle") === "vehicle" ? bound("line", "speed_kmh", "Vehicle speed", "km/h", { placeholder: "30" }) + bound("line", "effort_pct", "Effort", "% of the envelope", { placeholder: "100", help: "Share of the traction envelope at that speed; negative: braking (share of the brake envelope)." })
            : bound("line", "n_rpm", "Motor speed", "rpm") + bound("line", "T_Nm", "Torque per motor", "N·m", { help: "Negative: braking." })}
          ${bound("line", "U_line_V", "Line voltage", "V", { ...ph("U_line_V"), help: "Voltage at the pantograph; the DC link of each converter is lower by the DC drop of the currents." })}
        </fieldset>
        <fieldset><legend>Motor converters ${helpBtn("Each motor converter of the architecture is a source of its own, through its own path. Their data (modulation by fundamental frequency, dead time, semiconductors, own capacitor, carrier group, control) are in the power architecture, in the form of each converter, section «Harmonics: converter».")}</legend>
          ${convs.map((x) => `<label class="check"><input type="checkbox" data-oos="${esc(x.id)}" ${oos.has(x.id) ? "" : "checked"}> ${esc(x.name)} in service</label>`).join("") || '<p class="hint">No motor converter in the architecture.</p>'}
          ${bound("line", "sum", "Combination at the pantograph", "", { options: [["independent", "Carrier rules (√N)"], ["ki95", "Summation factor k_i, 95 %"], ["ki995", "Summation factor k_i, 99.5 %"], ["worst", "Worst case (N)"]], help: "Independent carriers add their powers. Converters that share a carrier group (synchronised carriers, with their phase shift) add as phasors, so interleaving cancels what it cancels in reality. Factor k_i: amplitude that the sum of N independent units does not exceed with that confidence (four units at 95 %: 3.38 times one unit). Worst case: magnitudes add." })}
          <label class="check"><input type="checkbox" id="lnAdm" ${L.converter_admittance === false ? "" : "checked"}> Converters as constant-power loads ${helpBtn("Small-signal admittance of each converter at its DC terminals. The ripple that the modulator cancels leaves a constant-power load (negative resistance, it reduces the damping of the filter); the rest reaches the motors, which damp it.")}</label>
          <label class="check"><input type="checkbox" id="lnHb" ${L.interaction ? "checked" : ""} ${method === "hifi" ? "" : "disabled"}> Converter–DC-link interaction ${helpBtn("The ripple of each DC link (from all the converters through the circuit) is fed back to the modulators until the spectrum converges. Slower; high fidelity only.")}</label>
          ${bound("line", "representation", "Source shown as", "", { options: [["current", "Current source"], ["voltage", "Voltage source"]], help: "Both give the same line current: the voltage source is the open-circuit ripple of the DC link of the converter behind its impedance." })}
        </fieldset>`;
    const manualForm = `<fieldset><legend>Operating point ${helpBtn("One operating point of the propulsion. Empty fields take the value of the power architecture, shown in grey.")}</legend>
          ${bound("line", "U_line_V", "Line voltage", "V", { ...ph("U_line_V"), help: "DC-link voltage of the inverters; by default the nominal voltage of the pantograph." })}
          ${bound("line", "input", "Input", "", { options: [["power", "Power"], ["torque", "Torque and speed"]] })}
          ${torque ? bound("line", "T_Nm", "Torque per motor", "N·m") + bound("line", "n_rpm", "Motor speed", "rpm")
            + bound("line", "n_motors", "Motors", "", { ...ph("n_motors"), help: "Traction motors fed by all the inverters together." })
            + bound("line", "efficiency", "Efficiency motor + inverter", "p.u.", ph("efficiency", 3))
            : bound("line", "P_kW", "DC power, all inverters", "kW", { ...ph("P_kW"), help: "Power taken from the DC link by all the propulsion inverters together; by default the sum of their rated powers." })}
          ${bound("line", "U_motor_V", "Motor line voltage", "V RMS", { placeholder: "full modulation", help: "Gives the modulation index M = 2√2·U / (√3·U_line). Empty: M = 1. Linear SVPWM reaches M = 1.155." })}
          ${bound("line", "M", "Modulation index (override)", "", { placeholder: r && r.op && r.op.M != null ? fmt(r.op.M, 3) : "", help: "Overrides the value derived from the motor voltage." })}
          ${bound("line", "cos_phi", "Motor power factor", "", { placeholder: "0.85" })}
          ${bound("line", "f0_Hz", "Fundamental frequency", "Hz", { placeholder: "50", help: "Stator frequency of the motors at this operating point." })}
        </fieldset>
        <fieldset><legend>Propulsion inverters</legend>
          ${bound("line", "n_converters", "Number of inverters", "", { ...ph("n_converters"), help: "Propulsion inverters on the same line: by default those of the architecture." })}
          ${bound("line", "f_sw_Hz", "Switching frequency", "Hz", ph("f_sw_Hz"))}
          ${bound("line", "sum", "Sum of inverters", "", { options: [["rms", "RMS sum √N (carriers not synchronised)"], ["coherent", "Coherent N (worst case)"]] })}
        </fieldset>`;
    el.innerHTML = pageHead("Line Harmonics Report", "Harmonic currents that the vehicle injects into the line: every motor converter with its own source and its own path",
      `<button type="button" class="btn" id="lnXlsx">Excel</button><button type="button" class="btn" id="lnPdf">PDF report</button>
       <button type="button" class="btn primary" id="lnRun" title="Shortcut: Ctrl+Enter">Calculate</button>`) + staleBanner("harm.line") + `
      <div class="grid-side"><div class="card"><div class="card-body form">
        <fieldset><legend>Method ${helpBtn("High fidelity: time-domain synthesis of every converter with its modulation, dead time, semiconductor drops and the real motor currents with their ripple. Fast: analytic lines with sinusoidal motor currents. Manual: the earlier single-converter model with the operating point typed by hand.")}</legend>
          ${bound("line", "method", "Model", "", { options: [["hifi", "High fidelity"], ["fast", "Fast (analytic)"], ["manual", "Manual point"]] })}</fieldset>
        ${method === "manual" ? manualForm : hifiForm}
        <fieldset><legend>Network side ${helpBtn("H(f) = I_line / I_inverter of the line filter (R, L) and the DC-link capacitance of the architecture.")}</legend>
          ${bound("line", "termination", "Pantograph", "", { options: [["short", "Short-circuited (ideal network)"], ["rl", "Reference line impedance R + jωL"]] })}
          ${L.termination === "rl" ? bound("line", "R_term_ohm", "Line resistance", "Ω", { placeholder: "0.05" }) + bound("line", "L_term_mH", "Line inductance", "mH", { placeholder: "0.5" }) : ""}
          ${bound("line", "f_max_Hz", "Maximum frequency", "Hz", { placeholder: "10000" })}
          ${method !== "manual" ? bound("line", "cables", "Cables", "", { options: [["ideal", "Ideal (no R, L, C)"], ["modelled", "As in the architecture"]], help: "Ideal: every power cable of the vehicle and the motor cables are perfect connections, so only the line filters, the DC links and the converters count. As in the architecture: with their resistance, inductance and capacitance." }) : ""}
        </fieldset>
        <fieldset><legend>Evaluation</legend>
          ${bound("line", "requirement", "Requirement", "", { options: [["", reqs.length ? "All line-current requirements" : "No line-current requirements"], ...reqs.map((q) => [q.id, `${q.id} · ${q.name}`])], help: "Requirements of the quantity «Pantograph current» (EMC requirements page). The plot shows the limits of the first one." })}
          <label class="check"><input type="checkbox" id="lnMeas" ${S.ui.lineMeas && hasMeas ? "checked" : ""} ${hasMeas ? "" : "disabled"}> Overlay the measurement ${helpBtn("The file loaded on the Measurements page, with its channel, scale and window. Its band values appear next to the model.")}</label>
          ${hasMeas ? `<p class="hint">${esc(m.name)} · ${esc(m.channel || "")}</p>` + bound("line", "overlay", "Measured spectrum", "", { options: [["max", "Maximum over windows"], ["mean", "Mean over windows"]] }) : '<p class="hint">Load a file on the Measurements page to overlay it.</p>'}
        </fieldset>
      </div></div>
      <div class="stack">${r ? lineOut(r) : '<p class="empty">Press «Calculate».</p>'}
        ${method !== "manual" ? `<div class="card"><div class="card-head"><span class="card-title">Worst case, run and validation</span>${helpBtn("Worst case per frequency over the traction and braking envelope (every speed, full and half effort, both sides of every modulation change); the line current along a Performance case (spectrogram); and the adjustment of uncertain parameters to the measurement overlaid.")}</div><div class="card-body form">
          <div class="row"><button type="button" class="btn" id="lnEnv">Worst case over the envelope</button>
          <select id="lnCase" aria-label="Performance case">${cases.map((c) => `<option value="${esc(c.id)}">${esc(c.id)} · ${esc(c.name || "")}</option>`).join("")}</select><button type="button" class="btn" id="lnRunCase" ${cases.length ? "" : "disabled"}>Along this case</button></div>
          ${hasMeas && S.ui.lineMeas ? `<div class="row wrap">${[["dead_time", "Dead time"], ["leakage", "Motor leakage"], ["esl", "DC-link ESL"], ["esr", "DC-link ESR"], ["control_bw", "Control bandwidth"]].map(([k, l]) => `<label class="check"><input type="checkbox" data-fit="${k}" ${["dead_time", "leakage"].includes(k) ? "checked" : ""}> ${l}</label>`).join("")}<button type="button" class="btn" id="lnFit">Fit to the measurement</button></div>` : '<p class="hint">Overlay a measurement to validate the model and adjust its uncertain parameters.</p>'}
        </div></div>` : ""}
        ${lineExtras()}</div></div>`;
    const body = () => ({ project: S.project, measurement: S.ui.lineMeas && hasMeas ? m : null });
    $("lnRun").onclick = lineRun;
    el.addEventListener("click", (ev) => { if (ev.target.dataset.recalc === "harm.line") lineRun(); });
    $("lnMeas").onchange = (ev) => { S.ui.lineMeas = ev.target.checked; if (S.cache["harm.line"]) S.cache["harm.line"].stale = true; refresh(); };
    const lineChanged = () => { markDirty("harm"); if (S.cache["harm.line"]) S.cache["harm.line"].stale = true; refresh(); };
    el.querySelectorAll("[data-oos]").forEach((x) => x.onchange = () => {
      const set = new Set(L.out_of_service || []);
      if (x.checked) set.delete(x.dataset.oos); else set.add(x.dataset.oos);
      L.out_of_service = [...set];
      lineChanged();
    });
    if ($("lnAdm")) $("lnAdm").onchange = (ev) => { L.converter_admittance = ev.target.checked; lineChanged(); };
    if ($("lnHb")) $("lnHb").onchange = (ev) => { L.interaction = ev.target.checked; lineChanged(); };
    if ($("lnEnv")) $("lnEnv").onclick = async () => {
      const x = await job("Worst case over the envelope: every speed, full and half effort, traction and braking…", "/api/line/envelope", { project: S.project });
      if (x) { S.ui.lineEnv = x; refresh(); }
    };
    if ($("lnRunCase")) $("lnRunCase").onclick = async () => {
      const cs = $("lnCase").value;
      const x = await busy(`Line current along ${cs}…`, () => api("/api/line/run", { project: S.project, case: cs }));
      if (x) { S.ui.lineRunRes = { ...x, case: cs }; refresh(); }
    };
    if ($("lnFit")) $("lnFit").onclick = async () => {
      const params = [...el.querySelectorAll("[data-fit]:checked")].map((x) => x.dataset.fit);
      const x = await busy("Adjusting the parameters to the measurement…", () => api("/api/line/fit", { ...body(), params }));
      if (x) { S.ui.lineFit = x; refresh(); }
    };
    if ($("lnFitApply")) $("lnFitApply").onclick = () => {
      const fit = S.ui.lineFit;
      for (const c of fit.changes) { const nd = S.project.architecture.nodes.find((x) => x.id === c.node); if (nd) (nd.params = nd.params || {})[c.key] = c.value; }
      const L2 = ROOTS.line();
      (L2.fits = L2.fits || []).push({ date: new Date().toISOString().slice(0, 10), parameters: fit.names, changes: fit.changes, bands: fit.bands,
        error_before_dB: fit.error_before_dB, error_after_dB: fit.error_after_dB, measurement: (S.ui.meas && S.ui.meas.name) || "" });
      S.ui.lineFit = null;
      markDirty("vehicle");
      toast(`Fitted values applied to ${fit.changes.length} parameters and kept as a named set in the project`);
      lineRun();
    };
    $("lnPdf").onclick = async () => { const b = await job("Writing the PDF report…", "/api/line/pdf", body()); if (b) download(b, "line_harmonics_report.pdf"); };
    $("lnXlsx").onclick = async () => { const b = await job("Exporting…", "/api/line/export", body()); if (b) download(b, "line_harmonics_report.xlsx"); };
    if (!c) lineRun(true);
  },
});

/* Only the latest calculation is shown (REQ-GEN-028); a quiet one is not started while another is running. */
let LINE_SEQ = 0, LINE_BUSY = false;
async function lineRun(quiet = false) {
  if (quiet && LINE_BUSY) return;
  const m = S.ui.meas;
  const body = { project: S.project, measurement: S.ui.lineMeas && m && m.handle ? m : null };
  const seq = ++LINE_SEQ;
  LINE_BUSY = true;
  let r;
  try {
    if (quiet) {
      try { r = await api("/api/line/report", body); } catch (e) { if (seq === LINE_SEQ) S.cache["harm.line"] = { data: null, stale: false, error: e.message }; r = null; }
    } else r = await job("Calculating the line harmonics…", "/api/line/report", body);
  } finally { if (seq === LINE_SEQ) LINE_BUSY = false; }
  if (seq !== LINE_SEQ) return;
  if (r) S.cache["harm.line"] = { data: r, stale: false };
  if (S.route === "harm.line") refresh();
}

function lineOutHifi(r) {
  const ev = r.evaluation;
  const n = ev.reduce((a, e) => a + e.bands.length, 0), ok = ev.reduce((a, e) => a + e.bands.filter((b) => b.pass).length, 0);
  const live = r.converters.filter((c) => c[2] != null || c[3] != null);
  let h = `<div class="kpis">${kpi(String(live.length), `Motor converters in service of ${r.converters.length}`)}${kpi(r.op.M != null ? fmt(r.op.M, 3) : "—", "Modulation index (first converter)")}
    ${kpi(r.op.I_dc_A != null ? fmt(r.op.I_dc_A, 0) + " A" : "—", "DC current, all converters")}${kpi(r.f_res ? fmt(r.f_res, 1) + " Hz" : "—", "Resonance of the passive input circuit")}
    ${kpi(r.stability.stable ? "Stable" : "Unstable", "Filter with the converters", r.stability.stable ? "ok" : "bad")}
    ${kpi(n ? `${ok} / ${n}` : "—", "Bands within the limit", n ? (ok === n ? "ok" : "bad") : "")}</div>`;
  if (!r.stability.stable) h += `<div class="banner error">${esc(r.stability.detail)}. The harmonic results of an unstable circuit are not meaningful: raise the active damping of the converters or the damping of the filter.</div>`;
  if (r.interaction && r.settings.interaction && !r.interaction.converged) h += `<div class="banner">The converter–DC-link interaction did not converge in ${r.interaction.iterations} iterations: the result is the last iteration.</div>`;
  if ((r.limited || []).length) h += `<div class="banner info">The envelope torque is beyond the motor model of ${esc(r.limited.join(", "))} at this speed: the most it can give is used. Check the equivalent circuit of the motor.</div>`;
  if (r.eval_rows.length) {
    h += `<div class="card"><div class="card-head"><span class="card-title">Evaluation against the line-current requirements</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Requirement</th><th class="num">Centre f (Hz)</th><th class="num">Width (Hz)</th><th class="num">Limit</th><th class="num">Model</th><th class="num">Margin</th><th>Result</th>${r.measured ? '<th class="num">Measured</th><th>Measured result</th>' : ""}</tr></thead>
      <tbody>${r.eval_rows.map((x) => `<tr><td><b>${esc(x[0])}</b></td><td class="num">${fmt(x[2], 0)}</td><td class="num">${fmt(x[3], 0)}</td><td class="num">${fmt(x[5], 3)} ${esc(x[7])}</td>
        <td class="num">${sig(x[6])}</td><td class="num">${x[8] != null ? fmt(x[8], 1) + " dB" : "—"}</td><td>${badge(x[9] === "Pass")}</td>
        ${r.measured ? `<td class="num">${sig(x[10])}</td><td>${x[11] ? badge(x[11] === "Pass") : "—"}</td>` : ""}</tr>`).join("")}</tbody></table></div></div>`;
  } else h += '<div class="banner info">No line-current requirements: add one with the quantity «Pantograph current» on the EMC requirements page to evaluate the bands.</div>';
  h += `<div class="card"><div class="card-head"><span class="card-title">Motor converters</span></div><div class="table-wrap"><table class="table"><thead><tr>${r.conv_head.map((x, i) => `<th class="${i > 1 && i < 11 ? "num" : ""}">${esc(x)}</th>`).join("")}</tr></thead><tbody>
    ${r.converters.map((c) => `<tr>${c.map((x, i) => `<td class="${i > 1 && i < 11 ? "num" : ""}">${i === 0 ? `<b>${esc(x)}</b>` : x == null ? "—" : typeof x === "number" ? nice(x) : esc(x)}</td>`).join("")}</tr>`).join("")}</tbody></table></div></div>`;
  if ((r.validation || []).length) h += `<div class="card"><div class="card-head"><span class="card-title">Model against the measurement per band</span></div><div class="table-wrap"><table class="table"><thead><tr><th>Band</th><th class="num">Model (A)</th><th class="num">Measured (A)</th><th class="num">Error (dB)</th></tr></thead><tbody>
    ${r.validation.map((x) => `<tr><td>${esc(x[0])}</td><td class="num">${sig(x[1])}</td><td class="num">${sig(x[2])}</td><td class="num">${x[3] != null ? fmt(x[3], 2) : "—"}</td></tr>`).join("")}</tbody></table></div></div>`;
  h += figuresHtml(r.figures, false);
  h += `<div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Operating point and method</span></div><div class="table-wrap"><table class="table"><tbody>
      ${r.operating.map(([a, b, u]) => `<tr><td>${esc(a)}</td><td class="num">${typeof b === "number" ? nice(b) : esc(b)} ${esc(u)}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Strongest lines of the line current</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th class="num">f (Hz)</th><th class="num">f / f0</th><th class="num">Line (A)</th><th class="num">dBµA</th><th>Dominant converter</th></tr></thead><tbody>
      ${r.lines.map((x) => `<tr><td class="num">${fmt(x[0], 1)}</td><td class="num">${fmt(x[1], 2)}</td><td class="num"><b>${sig(x[2])}</b></td><td class="num">${fmt(x[3], 1)}</td><td>${esc(x[4])}</td></tr>`).join("")}</tbody></table></div></div></div>`;
  return h;
}

/* Small currents keep three significant digits. */
function sig(v) { return v == null ? "—" : Math.abs(v) > 0 && Math.abs(v) < 0.01 ? Number(v).toExponential(2) : fmt(v, 4); }

function nice(v) { return Number.isInteger(v) ? fmt(v, 0) : Math.abs(v) >= 100 ? fmt(v, 1) : fmt(v, 3); }

function lineExtras() {
  let h = "";
  const e = S.ui.lineEnv;
  if (e) h += `<div class="card"><div class="card-head"><span class="card-title">Worst case over the envelope</span><span class="grow"></span><button type="button" class="btn small" onclick="S.ui.lineEnv=null;refresh()">Close</button></div>
    ${e.evaluation.length ? `<div class="card-body">${e.evaluation.map((x) => `<b>${esc(x.id)}</b> ${badge(x.pass)}`).join(" · ")}</div>` : ""}${figuresHtml(e.figures, false)}
    <details class="card-body"><summary>${e.points.length} operating points</summary><div class="table-wrap"><table class="table"><thead><tr><th class="num">Speed (km/h)</th><th class="num">Effort (%)</th><th class="num">Line current (A RMS)</th><th>Stability</th><th>Note</th></tr></thead><tbody>
    ${e.points.map((p) => `<tr><td class="num">${fmt(p[0], 1)}</td><td class="num">${fmt(p[1], 0)}</td><td class="num">${p[2] != null ? sig(p[2]) : "—"}</td><td>${esc(p[3])}</td><td class="muted">${esc(p[4])}</td></tr>`).join("")}</tbody></table></div></details></div>`;
  const rr = S.ui.lineRunRes;
  if (rr) h += `<div class="card"><div class="card-head"><span class="card-title">Line current along ${esc(rr.case)} · ${rr.n_points} instants</span><span class="grow"></span><button type="button" class="btn small" onclick="S.ui.lineRunRes=null;refresh()">Close</button></div>${figuresHtml(rr.figures, false)}
    <div class="table-wrap"><table class="table"><thead><tr><th class="num">Band (Hz)</th><th class="num">Maximum (A)</th><th class="num">At (s)</th></tr></thead><tbody>${rr.rows.map((x) => `<tr><td class="num">${fmt(x[0], 0)}</td><td class="num">${sig(x[1])}</td><td class="num">${fmt(x[2], 1)}</td></tr>`).join("")}</tbody></table></div></div>`;
  const f = S.ui.lineFit;
  if (f) h += `<div class="card"><div class="card-head"><span class="card-title">Fit to the measurement</span></div><div class="card-body">
    <p>RMS error over the bands (${esc(f.bands.join(", "))}): <b>${fmt(f.error_before_dB, 2)} dB</b> → <b>${fmt(f.error_after_dB, 2)} dB</b></p>
    <div class="table-wrap"><table class="table"><thead><tr><th>Component</th><th>Parameter</th><th class="num">Fitted value</th></tr></thead><tbody>${f.changes.map((c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.key)}</td><td class="num">${fmt(c.value, 4)}</td></tr>`).join("") || '<tr><td colspan="3" class="muted">No change.</td></tr>'}</tbody></table></div>
    <div class="row"><button type="button" class="btn primary" id="lnFitApply" ${f.changes.length ? "" : "disabled"}>Apply the fitted values</button><button type="button" class="btn ghost" onclick="S.ui.lineFit=null;refresh()">Discard</button></div></div></div>`;
  return h;
}

function lineOut(r) {
  if (r.method && r.method !== "manual") return lineOutHifi(r);
  const op = r.op;
  const ev = r.evaluation;
  const n = ev.reduce((a, e) => a + e.bands.length, 0), ok = ev.reduce((a, e) => a + e.bands.filter((b) => b.pass).length, 0);
  let h = `<div class="kpis">${kpi(fmt(op.M, 3), `Modulation index · pulse ratio ${fmt(op.ratio, 1)}`)}${kpi(fmt(op.I_phase_rms_A, 0) + " A", "Motor phase current (RMS) per inverter")}
    ${kpi(fmt(op.I_dc_A, 0) + " A", "DC current, all inverters")}${kpi(r.f_res ? fmt(r.f_res, 1) + " Hz" : "—", "LC resonance of the input circuit")}
    ${kpi(n ? `${ok} / ${n}` : "—", "Bands within the limit", n ? (ok === n ? "ok" : "bad") : "")}</div>`;
  if (r.f_res && r.settings && r.settings.f0_Hz && Math.abs(r.settings.f0_Hz * 6 - r.f_res) < 0.1 * r.f_res)
    h += '<div class="banner">The LC resonance of the input circuit is close to 6·f0: low-order lines are amplified.</div>';
  if (r.eval_rows.length) {
    h += `<div class="card"><div class="card-head"><span class="card-title">Evaluation against the line-current requirements</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Requirement</th><th class="num">Centre f (Hz)</th><th class="num">Width (Hz)</th><th class="num">Limit</th><th class="num">Model</th><th class="num">Margin</th><th>Result</th>${r.measured ? '<th class="num">Measured</th><th>Measured result</th>' : ""}</tr></thead>
      <tbody>${r.eval_rows.map((x) => `<tr><td><b>${esc(x[0])}</b></td><td class="num">${fmt(x[2], 0)}</td><td class="num">${fmt(x[3], 0)}</td><td class="num">${fmt(x[5], 3)} ${esc(x[7])}</td>
        <td class="num">${sig(x[6])}</td><td class="num">${x[8] != null ? fmt(x[8], 1) + " dB" : "—"}</td><td>${badge(x[9] === "Pass")}</td>
        ${r.measured ? `<td class="num">${sig(x[10])}</td><td>${x[11] ? badge(x[11] === "Pass") : "—"}</td>` : ""}</tr>`).join("")}</tbody></table></div></div>`;
  } else h += '<div class="banner info">No line-current requirements: add one with the quantity «Pantograph current» on the EMC requirements page to evaluate the bands.</div>';
  h += figuresHtml(r.figures, false);
  h += `<div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Operating point and input circuit</span></div><div class="table-wrap"><table class="table"><tbody>
      ${r.operating.map(([a, b, u]) => `<tr><td>${esc(a)}</td><td class="num">${typeof b === "number" ? nice(b) : esc(b)} ${esc(u)}</td></tr>`).join("")}</tbody></table></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Strongest lines of the line current</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th class="num">f (Hz)</th><th class="num">f / f0</th><th class="num">Inverters (A)</th><th class="num">|H|</th><th class="num">Line (A)</th></tr></thead><tbody>
      ${r.lines.map((x) => `<tr><td class="num">${fmt(x[0], 1)}</td><td class="num">${fmt(x[1], 2)}</td><td class="num">${sig(x[2])}</td><td class="num">${sig(x[3])}</td><td class="num"><b>${sig(x[4])}</b></td></tr>`).join("")}</tbody></table></div></div></div>`;
  return h;
}
