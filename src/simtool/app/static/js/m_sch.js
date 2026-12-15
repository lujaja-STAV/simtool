/* ================================================================== Schematics (REQ-SCH-001…044)
   Import → see the network → correct the data → calculate → see the results. Lists imported per car (device list and
   wire list, Excel), network view train → car → group → device, grouped warnings, corrections, cable types, sources
   and loads chosen by device with their pins proposed, low-voltage DC network with all contacts closed. */
const SCH = () => S.project.schematics || (S.project.schematics = {});
const schLetters = () => S.project.vehicle.layout.cars.map((c) => c.letter);
const LEVELS = [["min", "Minimum"], ["nom", "Nominal"], ["max", "Maximum"]];
const WHERE = { simtool: ["in simtool", "ok"], schematic: ["in the schematic", "warn"], both: ["in the schematic, or corrected here", "muted"] };
const FIELD_LABEL = { length_mm: "Length (mm)", cable_type: "Cable type", section_mm2: "Cross-section (mm²)", type: "Device class" };

async function schInfo(force = false) {
  const c = S.cache["sch.info"];
  if (c && !c.stale && !force) return c.data;
  try {
    const r = await api("/api/sch/info", { project: S.project });
    S.cache["sch.info"] = { data: r, stale: false };
    return r;
  } catch (e) { toast(e.message, true); return null; }
}
function schChanged(recalc = true) {
  markDirty("sch");
  if (recalc) { S.cache["sch.info"] = null; S.cache["sch.network"] = null; for (const k of Object.keys(S.cache)) if (k.startsWith("sch.view")) delete S.cache[k]; }
}
function uploadSch(f) {
  return uploadFile("/api/sch/upload", f, (p) => { $("busyText").textContent = p < 1 ? `Loading ${f.name}… ${Math.round(p * 100)} %` : `Reading ${f.name}…`; });
}
function schNoData(box, info) {
  box.innerHTML = info && info.error ? `<div class="banner error">${esc(info.error)} <button type="button" class="btn small" data-route="sch.import">Import</button></div>`
    : emptyState("No lists yet", "Import the wiring model of the vehicle first.", '<button type="button" class="btn primary" data-route="sch.import">Import</button>');
}
function schSignalColour(code, codes) {
  const pal = plotSeries();
  const i = Math.max(0, (codes || []).indexOf(code));
  return pal[i % pal.length];
}

/* ---------------------------------------------------------------- corrections (REQ-SCH-039) */
async function schCorrect(item, car, name, field, current) {
  const lab = FIELD_LABEL[field] || field;
  const v = await modal(`Correct ${item} ${name}`, `<p class="hint">Car ${esc(car)} · ${esc(lab)}. The imported list is not changed: the correction is kept in the project
    while the Excel has no value for it; when a new revision brings a value, the Excel wins.</p>
    <label class="field col"><span>${esc(lab)}</span><input type="text" id="corrVal" value="${esc(current ?? "")}"></label>
    <label class="field col"><span>Note (optional)</span><input type="text" id="corrNote"></label>`,
  [["cancel", "Cancel", "ghost"], ["remove", "Remove the correction", "ghost"], ["ok", "Save", "primary"]]);
  if (v === "cancel") return false;
  return schSaveCorrection(item, car, name, field, v === "remove" ? "" : modal.values.corrVal.trim(), modal.values.corrNote || "");
}
async function schSaveCorrection(item, car, name, field, value, note) {
  const r = await busy("Saving the correction…", () => api("/api/sch/correct", { project: S.project, item, car, name, field, value, note }));
  if (!r) return false;
  SCH().corrections = r.corrections;
  schChanged();
  toast(value === "" ? "Correction removed" : "Correction saved");
  refresh();
  return true;
}
function schCorrectBtn(item, car, name, field, current, label = "Correct") {
  return `<button type="button" class="btn small" title="Correct ${esc(FIELD_LABEL[field] || field)} of ${esc(name)}" data-corr="${esc(JSON.stringify([item, car, name, field, current ?? ""]))}">${esc(label)}</button>`;
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-corr]");
  if (!b) return;
  const [item, car, name, field, cur] = JSON.parse(b.dataset.corr);
  schCorrect(item, car, name, field, cur);
});

/* ---------------------------------------------------------------- import */
/* ================================================================== guided workflow and network completion (REQ-SCH-047…052) */
const SCH_STEP_PAGE = { "sch.lists": "sch.import", "sch.sources": "sch.loads", "sch.network": "sch.complete", "sch.results": "sch.results" };
function schStepsHtml(n) {
  if (!n) return "";
  return `<div class="card"><div class="card-head"><span class="card-title">Steps</span>${helpBtn("The work in order, with what is missing at each step. The pages can still be used freely.")}</div><ol class="steps">
    ${n.steps.map((x, i) => `<li class="${x.done ? "done" : ""}"><span class="dot">${x.done ? "✓" : i + 1}</span><div><b>${esc(x.label)}</b><br><span class="muted">${esc(x.detail)}</span></div>
      <button type="button" class="btn small ghost" data-goto="${SCH_STEP_PAGE[x.page] || x.page}">Open</button></li>`).join("")}</ol></div>`;
}
async function schNetwork(force = false) {
  const c = S.cache["sch.network"];
  if (c && !c.stale && !force && c.simplified === S.ui.schSimple) return c.data;
  try {
    const r = await api("/api/sch/network", { project: S.project, simplified: S.ui.schSimple !== false });
    S.cache["sch.network"] = { data: r, stale: false, simplified: S.ui.schSimple };
    return r;
  } catch (e) { return { error: e.message }; }
}
function circuitHtml(nodes, depth = 0) {
  if (!nodes || !nodes.length) return "";
  return `<ul class="circ">${nodes.map((k) => `<li class="${k.blocking ? "blocking" : ""} r-${esc(k.role)}"><span class="dev"><b>${esc(k.device)}</b> <span class="muted">${esc(k.description)}</span>
    <span class="tag">${esc(k.role === "none" ? "no role" : k.role)}</span>${k.load ? ' <span class="tag ok">load</span>' : ""}${k.blocking ? ' <span class="tag bad">blocking</span>' : ""}</span>
    <span class="muted seg">${esc(k.wires.join(" → "))}${k.hidden.length ? ` · through ${esc(k.hidden.join(", "))}` : ""}</span>${circuitHtml(k.children, depth + 1)}</li>`).join("")}</ul>`;
}

page("sch.complete", {
  render(el) {
    const n = S.cache["sch.network"] && S.cache["sch.network"].data;
    const simple = S.ui.schSimple !== false;
    el.innerHTML = pageHead("Schematics: complete the network", "From every source: where the network stops, and what each device does inside",
      `<label class="check"><input type="checkbox" id="scSimple" ${simple ? "checked" : ""}> Simplified view ${helpBtn("Hides the transparent devices (terminals, connectors): a chain source → terminal → connector → device is one segment that lists them.")}</label>`) + `<div class="stack" id="scNet">${n ? "" : '<p class="empty">Reading the network…</p>'}</div>`;
    $("scSimple").onchange = (ev) => { S.ui.schSimple = ev.target.checked; refresh(); };
    schNetwork().then((r) => {
      if (!$("scNet")) return;
      if (!r || r.error) { $("scNet").innerHTML = `<p class="empty">${esc((r && r.error) || "No wiring model imported yet: import it first.")}</p>`; return; }
      const roleOpts = Object.entries(r.roles).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("");
      const und = r.undefined || [];
      $("scNet").innerHTML = schStepsHtml(r) + (r.reached ? "" : `<div class="banner">No source reaches any device yet: define a source first (<a href="#" data-route="sch.loads">Sources and loads</a>), or teach the devices below.</div>`) + `
        <div class="kpis">${kpi(`${Math.round(r.coverage * 100)} %`, `Devices reachable from a source (${r.reached} of ${r.devices})`, r.coverage > 0.95 ? "ok" : "")}${kpi(String(r.blocking.length), "Blocking devices", r.blocking.length ? "bad" : "ok")}${kpi(String(r.proposed_loads.length), "Loads proposed")}</div>
        <div class="card"><div class="card-head"><span class="card-title">Blocking devices</span>${helpBtn("Devices where the walk from the sources stops although they have wires on more than one pin: their pins match no rule or they have no role. Ranked by how many devices are cut off behind them. Say what each one does: pass-through with its pin pairs, load, black box or ignore; for this device, all devices with its part number, or its whole class. It is kept in the component library of your computer and applies to every project.")}</div>
          ${r.blocking.length ? `<div class="table-wrap"><table class="table edit"><thead><tr><th>Device</th><th>Class · part number</th><th>Circuit</th><th class="num">Cut off</th><th>Pins (reached)</th><th>It is…</th><th>Pin pairs a-b</th><th>For</th><th></th></tr></thead><tbody>
          ${r.blocking.map((b, i) => `<tr><td><b>${esc(b.car)} · ${esc(b.tag)}</b><br><span class="muted">${esc(b.description)}</span></td><td>${esc(b.type || "—")}<br><span class="muted">${esc(b.reference || "")}</span></td><td>${esc(b.circuit)}</td>
            <td class="num">${b.cut_off}</td><td>${b.pins.map((p) => b.reached_pins.includes(p) ? `<b>${esc(p)}</b>` : esc(p)).join(", ")}</td>
            <td><select data-tr="${i}|role">${roleOpts}</select></td><td><input type="text" data-tr="${i}|pairs" placeholder="e.g. 11-14, 21-24"></td>
            <td><select data-tr="${i}|scope"><option value="device">this device</option><option value="reference" ${b.reference ? "" : "disabled"}>its part number</option><option value="class" ${b.type ? "" : "disabled"}>its class</option></select></td>
            <td><button type="button" class="btn small primary" data-teach="${i}">Apply</button></td></tr>`).join("")}</tbody></table></div>` : '<p class="card-body muted">None: every device reached from a source passes current through as expected.</p>'}</div>
        <div class="card"><div class="card-head"><span class="card-title">Devices without internal connections</span>${helpBtn("Independent of the sources: every part number (or class) whose devices have two or more wired pins and no rule or entry of the network model, largest first. Teach one device and choose «its part number» or «its class» to cover all of them in one step, or load a network model file (Network model).")}<span class="muted">${und.length} part numbers</span></div>
          ${und.length ? `<div class="table-wrap"><table class="table"><thead><tr><th>Part number / class</th><th>Class</th><th class="num">Devices</th><th class="num">Wires</th><th>Examples</th><th></th></tr></thead><tbody>
          ${und.slice(0, 200).map((u, i) => `<tr><td><b>${esc(u.key)}</b></td><td>${esc(u.type || "—")}</td><td class="num">${u.devices}</td><td class="num">${u.wires}</td><td class="muted">${esc(u.tags.join(", "))}</td>
            <td><button type="button" class="btn small" data-und="${i}">Pins / internal connections…</button></td></tr>`).join("")}</tbody></table></div>` : '<p class="card-body muted">None: every device with two or more wired pins has a rule or an entry.</p>'}</div>
        <div class="card"><div class="card-head"><span class="card-title">Loads proposed</span>${helpBtn("Devices with role load or black box reached from a source, with a supply pin and a return pin: accept them in bulk and type the consumption afterwards on Sources and loads, or leave them at 0 W to see only the network.")}<span class="grow"></span>${r.proposed_loads.length ? '<button type="button" class="btn small" id="scLoadsAll">Accept the ones ticked</button>' : ""}</div>
          ${r.proposed_loads.length ? `<div class="table-wrap"><table class="table"><thead><tr><th></th><th>Device</th><th>Name</th><th>+ pin</th><th>− pin</th><th>Role</th></tr></thead><tbody>
          ${r.proposed_loads.map((l, i) => `<tr><td><input type="checkbox" data-pl="${i}" checked aria-label="Accept"></td><td><b>${esc(l.car)} · ${esc(l.device)}</b></td><td>${esc(l.name)}</td><td>${esc(l.pin_pos)}</td><td>${esc(l.pin_neg)}</td><td>${esc(l.role)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="card-body muted">No more loads to propose.</p>'}</div>
        <div class="card"><div class="card-head"><span class="card-title">Circuits from the sources</span></div><div class="card-body">
          ${r.circuits.map((c) => `<details open><summary><b>${esc(c.source)}</b> <span class="muted">${esc(c.car)} · ${esc(c.device)} · ${c.devices} devices${c.truncated ? " (shown up to 600)" : ""}</span></summary>${circuitHtml(c.children)}</details>`).join("") || '<p class="muted">No source yet.</p>'}</div></div>`;
      $("scNet").querySelectorAll("[data-goto]").forEach((b) => b.onclick = () => go(b.dataset.goto));
      $("scNet").querySelectorAll("[data-und]").forEach((b) => b.onclick = async () => {
        const u = und[Number(b.dataset.und)], [car, tag] = (u.first || u.tags[0] || "").split("·");
        if (await schTeachForm(car, tag, { type: u.type, reference: u.reference, pins: u.pins || [] })) refresh();
      });
      $("scNet").querySelectorAll("[data-teach]").forEach((b) => b.onclick = async () => {
        const i = Number(b.dataset.teach), x = r.blocking[i];
        const val = (f) => $("scNet").querySelector(`[data-tr="${i}|${f}"]`).value;
        const pairs = val("pairs").split(/[,;]+/).map((t) => t.trim()).filter(Boolean).map((t) => t.split(/\s*[-↔]\s*/));
        const nr = await busy("Recomputing the network…", () => api("/api/sch/teach", { project: S.project, car: x.car, device: x.tag, scope: val("scope"), role: val("role"), pairs }));
        if (nr) { S.cache["sch.network"] = { data: nr, stale: false, simplified: S.ui.schSimple }; delete S.cache["sch.info"]; toast(`${x.tag}: taught (${val("scope") === "device" ? "this device" : val("scope") === "reference" ? "its part number" : "its class"})`); refresh(); }
      });
      if ($("scLoadsAll")) $("scLoadsAll").onclick = () => {
        const st = SCH();
        st.loads = st.loads || [];
        const pick = r.proposed_loads.filter((_, i) => $("scNet").querySelector(`[data-pl="${i}"]`).checked);
        for (const l of pick) st.loads.push({ id: `L${Date.now() % 100000}${st.loads.length}`, name: l.name, car: l.car, device: l.device, pin_pos: l.pin_pos, pin_neg: l.pin_neg, P_W: 0, type: "P", U_min_V: "" });
        schChanged(true);
        S.cache["sch.network"] = null;
        toast(`${pick.length} loads added at 0 W: type their consumption on Sources and loads`);
        refresh();
      };
    });
  },
});

/* ================================================================== links with the vehicle model (REQ-SCH-016…023, VEH-026/027, AUX-033) */
page("sch.links", {
  render(el) {
    el.innerHTML = pageHead("Schematics: vehicle links", "Links between the schematic and the vehicle model, and the values the schematic publishes") + '<div class="stack" id="slOut"><p class="empty">Reading…</p></div>';
    api("/api/sch/links", { project: S.project }).then((r) => {
      if (!$("slOut")) return;
      const nodes = S.project.architecture.nodes, links = S.project.architecture.links;
      const node = (id) => nodes.find((n) => n.id === id);
      const c = r.consistency;
      const tbl = (head, rows) => `<div class="table-wrap"><table class="table"><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.join("") || `<tr><td colspan="${head.length}" class="muted">None.</td></tr>`}</tbody></table></div>`;
      $("slOut").innerHTML = `<div class="banner info">Revision ${esc(r.rev)}. Nothing is changed in the vehicle model unless you accept it here; values taken from the schematic carry «schematic rev. ${esc(r.rev)}» as origin.</div>
        <div class="card"><div class="card-head"><span class="card-title">Links proposed</span>${helpBtn("Proposed from the device type or description against the component type, and the car of the device against the car of the component. Accepting adds the device tag to the component; a device belongs to at most one component.")}<span class="grow"></span>${r.proposals.length ? '<button type="button" class="btn small" id="slAccAll">Accept all</button>' : ""}</div>
          ${tbl(["Component", "Car", "Device", "Why", ""], r.proposals.map((x, i) => `<tr><td><b>${esc(x.name)}</b></td><td>${esc(x.car || "—")}</td><td>${esc(x.device_car)} · ${esc(x.device)}<br><span class="muted">${esc(x.description)}</span></td><td class="muted">${esc(x.reason)}${x.same_car ? "" : ' <span class="tag">other car</span>'}</td>
            <td class="nowrap"><button type="button" class="btn small primary" data-acc="${i}">Accept</button><button type="button" class="btn small ghost" data-rej="${i}">Reject</button></td></tr>`))}</div>
        <div class="card"><div class="card-head"><span class="card-title">Consistency with the vehicle model</span>${helpBtn("Information only: it never blocks the other modules. A device of a relevant type without a component can be added to the vehicle model in one step.")}</div><div class="card-body">
          <h4>Devices without a component in the vehicle model</h4>${tbl(["Device", "Description", "Would be", ""], c.missing.map((x, i) => `<tr><td>${esc(x.car)} · <b>${esc(x.device)}</b></td><td>${esc(x.description)}</td><td>${esc(x.type_label)}</td><td><button type="button" class="btn small" data-add="${i}">Add to the vehicle model</button></td></tr>`))}
          <h4>Components without a device</h4><p class="muted">${c.no_device.map((x) => esc(x.name)).join(", ") || "None."}</p>
          <h4>Components in another car than their devices</h4>${tbl(["Component", "Its car", "Device", "Device car"], c.wrong_car.map((x) => `<tr><td>${esc(x.name)}</td><td>${esc(x.node_car)}</td><td>${esc(x.device)}</td><td>${esc(x.device_car)}</td></tr>`))}
          <h4>Different count per type</h4>${tbl(["Type", "Schematic", "Vehicle model"], c.counts.map((x) => `<tr><td>${esc(x.label)}</td><td class="num">${x.schematic}</td><td class="num">${x.vehicle}</td></tr>`))}</div></div>
        <div class="card"><div class="card-head"><span class="card-title">Wiring resistance of the connections</span>${helpBtn("Loop resistance of the lowest-resistance path of wires between the devices of the two components of a connection. Taking it replaces the estimated value; a manual value is replaced only after confirming.")}</div>
          ${tbl(["Connection", "Between", "From the schematic", "Now", ""], r.resistances.map((x, i) => `<tr><td>${esc(x.link)}</td><td>${esc(x.from)} → ${esc(x.to)}</td><td class="num">${fmt(x.R_mohm, 2)} mΩ</td><td>${x.current != null ? `${fmt(x.current, 2)} mΩ (${esc(x.current_origin)})` : "—"}</td><td><button type="button" class="btn small" data-res="${i}">Take it</button></td></tr>`))}</div>
        <div class="card"><div class="card-head"><span class="card-title">AC loads for the auxiliary balance</span>${helpBtn("Devices of the device list that are AC loads (fans, heaters, compressors, pumps…), grouped by description with their units per car. Added to the load table of Auxiliaries with their origin and device tags; type their power there.")}</div>
          ${tbl(["Load", "Units per car", "Devices", ""], r.ac_loads.map((x, i) => `<tr><td>${esc(x.name)}</td><td>${Object.entries(x.units).map(([k, v]) => `car ${esc(k)}: ${v}`).join(", ")}</td><td class="muted">${esc(x.tags.join(", "))}</td><td><button type="button" class="btn small" data-ac="${i}">Add to Auxiliaries</button></td></tr>`))}</div>
        <div class="card"><div class="card-head"><span class="card-title">Power cables</span>${helpBtn("Cables of the power diagram: physical cables of the wire list that run between the devices of their components. Linking takes their length, cross-section, type and conductors (Vehicle → Power architecture, form of the connection).")}<span class="grow"></span><button type="button" class="btn small" id="slSync">Update the linked cables</button></div>
          ${r.broken.length ? `<div class="banner">${r.broken.map((x) => `${esc(x.cable)}: ${esc(x.detail)}`).join("<br>")}</div>` : ""}
          ${r.unknown_cable_types.length ? `<div class="banner info">Cable types of linked cables not in the cable library: ${esc(r.unknown_cable_types.join(", "))}.</div>` : ""}
          ${tbl(["Cable of the diagram", "Schematic", "Cross-section", "Type", ""], r.cable_proposals.map((x, i) => `<tr><td>${esc(x.cable)}</td><td>${esc(x.car)} · ${esc(x.id)} <span class="muted">(${x.by === "cable" ? "ID.CABLE" : "wire"})</span></td><td class="num">${x.section != null ? fmt(x.section, 1) + " mm²" : "—"}</td><td>${esc(x.type || "")}</td><td><button type="button" class="btn small" data-cab="${i}">Link</button></td></tr>`))}</div>`;
      const acc = (x) => { const n = node(x.node); if (!n) return; n.tags = [...new Set([...(n.tags || []), x.device_car !== x.car ? `${x.device_car}:${x.device}` : x.device])]; };
      const done = (msg) => { markDirty("vehicle"); toast(msg); refresh(); };
      $("slOut").querySelectorAll("[data-acc]").forEach((b) => b.onclick = () => { acc(r.proposals[Number(b.dataset.acc)]); done("Link accepted"); });
      if ($("slAccAll")) $("slAccAll").onclick = () => { r.proposals.forEach(acc); done(`${r.proposals.length} links accepted`); };
      $("slOut").querySelectorAll("[data-rej]").forEach((b) => b.onclick = () => {
        const x = r.proposals[Number(b.dataset.rej)], st = SCH();
        st.rejected_links = [...new Set([...(st.rejected_links || []), `${x.node}|${x.device_car}|${x.device}`])];
        done("Proposal rejected");
      });
      $("slOut").querySelectorAll("[data-add]").forEach((b) => b.onclick = () => {     // REQ-VEH-027: one step, never automatic
        const x = c.missing[Number(b.dataset.add)];
        const t = S.lib.architecture.find((q) => q.type === x.type);
        const letters = schLetters();
        const carIdx = letters.indexOf(x.car) + 1;
        const id = `${x.type}_${Date.now() % 100000}`;
        nodes.push({ id, type: x.type, name: x.description || x.device, x: 40, y: 40, tags: [x.device],
          params: { ...Object.fromEntries((t.params || []).map((q) => [q.key, clone(q.default)])), ...(carIdx > 0 ? { car: carIdx } : {}) } });
        done(`${x.description || x.device} added to the power architecture: connect it there`);
      });
      $("slOut").querySelectorAll("[data-res]").forEach((b) => b.onclick = async () => {
        const x = r.resistances[Number(b.dataset.res)], l = links.find((q) => q.id === x.link);
        if (!l) return;
        if (l.wiring && l.wiring.origin === "manual") {
          const v = await modal("Replace a manual value?", `<p>${esc(x.link)} has a manual wiring resistance of ${fmt(l.wiring.R_mohm, 2)} mΩ. Replace it with ${fmt(x.R_mohm, 2)} mΩ from the schematic?</p>`, [["cancel", "Keep the manual value", "ghost"], ["ok", "Replace", "primary"]]);
          if (v !== "ok") return;
        }
        l.wiring = { R_mohm: x.R_mohm, origin: x.origin };
        done("Wiring resistance taken from the schematic");
      });
      $("slOut").querySelectorAll("[data-ac]").forEach((b) => b.onclick = () => {
        const x = r.ac_loads[Number(b.dataset.ac)], aux = S.project.auxiliaries;
        aux.loads = aux.loads || [];
        aux.loads.push({ id: `L${Date.now() % 100000}`, name: x.name, system: "From the schematic", units: x.units, P_W: 0, cos_phi: 0.85, source: x.origin, origin: x.origin, tags: x.tags });
        markDirty("aux"); toast(`${x.name} added to the auxiliary load table at 0 W: type its power there`); refresh();
      });
      const applyCables = (res) => { for (const l of links) if (res.cables[l.id]) l.cable = res.cables[l.id]; };
      $("slOut").querySelectorAll("[data-cab]").forEach((b) => b.onclick = async () => {
        const x = r.cable_proposals[Number(b.dataset.cab)];
        const res = await busy("Linking…", () => api("/api/sch/cables_sync", { project: S.project, link: x.link, refs: [{ car: x.car, id: x.id, by: x.by }] }));
        if (res) { applyCables(res); done(`${x.cable} linked to ${x.id}`); }
      });
      $("slSync").onclick = async () => {
        const res = await busy("Updating the linked cables…", () => api("/api/sch/cables_sync", { project: S.project }));
        if (res) { applyCables(res); done(res.changes.length ? res.changes.map((q) => `${q.cable}: ${q.change}`).join("; ") : "The linked cables are up to date"); }
      };
    }).catch((e) => { if ($("slOut")) $("slOut").innerHTML = `<p class="empty">${esc(e.message || "Import the wiring model first.")}</p>`; });
  },
});

page("sch.import", {
  render(el) {
    const files = S.ui.schFiles || (S.ui.schFiles = []);
    const letters = schLetters();
    el.innerHTML = pageHead("Schematics: import", "The wiring model of the vehicle: cars, devices, wires and the internal connections of the devices, in one file produced from the schematics and the lists",
      `<button type="button" class="btn" id="scExample">Example wiring model</button><button type="button" class="btn primary" id="scOpen">Import wiring model…</button>`) + `
      <div class="stack">
        ${files.length ? `<div class="card"><div class="card-head primary"><span class="card-title">Files to import</span><span class="muted">Check the car of each file, then create the revision</span></div>
          <div class="table-wrap"><table class="table"><thead><tr><th>File</th><th>List</th><th class="num">Rows</th><th>Car ${helpBtn("Proposed from the first letter of most of its zone codes; the letters are the ones of Vehicle → Layout.")}</th><th>Problems</th><th></th></tr></thead><tbody>
          ${files.map((f, i) => {
            const r = f.report;
            const probs = [r.empty.length && `${r.empty.length} with empty fields`, r.bad.length && `${r.bad.length} not readable`, r.duplicates.length && `${r.duplicates.length} duplicated`, r.info.length && `${r.info.length} notes`].filter(Boolean);
            return `<tr><td>${esc(f.name)}</td><td>${f.kind === "wires" ? "Wire list" : "Device list"}</td><td class="num">${f.rows}</td>
              <td><select data-scar="${i}">${letters.map((l) => `<option ${l === f.car ? "selected" : ""}>${esc(l)}</option>`).join("")}${f.car && !letters.includes(f.car) ? `<option selected>${esc(f.car)}</option>` : ""}</select></td>
              <td>${probs.length ? `<span class="bad-text">${esc(probs.join(" · "))}</span>` : '<span class="ok-text">none</span>'}</td>
              <td><button type="button" class="btn small danger" data-sdel="${i}" aria-label="Remove">×</button></td></tr>`;
          }).join("")}</tbody></table></div>
          <div class="card-body row"><label class="field"><span>Revision label ${helpBtn("Proposed from the file names (e.g. B0); stored with the date and the file names.")}</span><input type="text" id="scLabel" value="${esc(S.ui.schLabel || (files.find((f) => f.revision) || {}).revision || "")}"></label>
            <span class="grow"></span><button type="button" class="btn primary" id="scImport">Create revision</button></div>
          ${schReportHtml(files)}</div>` : ""}
        <div id="scCov"><p class="empty">…</p></div>
        <div id="scChanges"></div>
        <p class="hint">The wiring model is one YAML file (format of REQ-SCH-069) produced from the schematics and the device and wire lists of every car, outside simtool: cars, devices, wires and the internal connections of the devices. It is checked before anything is stored; importing it creates a revision of the lists (the changes against the previous one are listed) and merges its internal connections into the network model. The lists stay on this computer (user folder), never in the project file: on another computer import the model again.</p></div>`;
    el.querySelectorAll("[data-scar]").forEach((s) => s.onchange = () => { files[Number(s.dataset.scar)].car = s.value; });
    el.querySelectorAll("[data-sdel]").forEach((b) => b.onclick = () => { files.splice(Number(b.dataset.sdel), 1); refresh(); });
    if ($("scLabel")) $("scLabel").onchange = (ev) => { S.ui.schLabel = ev.target.value; };
    if ($("scImport")) $("scImport").onclick = async () => {
      const r = await job("Joining the cars and comparing with the previous revision…", "/api/sch/import", { project: S.project, files: files.map((f) => ({ hash: f.hash, name: f.name, car: f.car })), label: $("scLabel").value });
      if (!r) return;
      await schAfterRevision(r);
    };
    $("scOpen").onclick = async () => {
      const f = await pickRawFile(".yaml,.yml");
      if (!f) return;
      await schWiringImport(await readFile(f, false), f.name);
    };
    $("scExample").onclick = async () => {
      const r = await busy("Generating the example wiring model…", () => api("/api/sch/example"));
      if (!r) return;
      const s = SCH();
      // REQ-SCH-045: the example sources, loads and scenarios are always offered; with own data, the user chooses.
      let how = "replace";
      if ((s.sources || []).length || (s.loads || []).length) {
        how = await modal("Example sources and loads", `<p>This project already has ${(s.sources || []).length} sources and ${(s.loads || []).length} loads.
          The example lists come with their own battery, loads and scenarios.</p><p class="hint">Sources and loads whose device is not in the imported lists are marked in their tables.</p>`,
        [["cancel", "Cancel", "ghost"], ["keep", "Keep mine"], ["add", "Add the example ones"], ["replace", "Replace with the example ones", "primary"]]);
        if (how === "cancel") return;
      }
      if (how === "replace") { s.sources = clone(r.sources); s.loads = clone(r.loads); s.scenarios = clone(r.scenarios); }
      else if (how === "add") {
        const ids = (arr) => new Set((arr || []).map((x) => x.id || x.name));
        for (const [k, src] of [["sources", r.sources], ["loads", r.loads], ["scenarios", r.scenarios]]) {
          s[k] = s[k] || [];
          const have = ids(s[k]);
          for (const x of src || []) if (!have.has(x.id || x.name)) s[k].push(clone(x));
        }
      }
      s.zones = { ...(r.zones || {}), ...(s.zones || {}) };
      s.cable_types = { ...(r.cable_types || {}), ...(s.cable_types || {}) };
      markDirty("sch");
      await schWiringImport(r.wiring, "example wiring model", "B0");
    };
    schNetwork().then((n) => {                      // REQ-SCH-051: the steps of the work, at the top of the module
      if (!n || n.error || !el.isConnected || $("scSteps")) return;
      el.querySelector(".page-head").insertAdjacentHTML("afterend", `<div id="scSteps">${schStepsHtml(n)}</div>`);
      $("scSteps").querySelectorAll("[data-goto]").forEach((b) => b.onclick = () => go(b.dataset.goto));
    });
    schInfo().then((info) => {
      if (!info || !$("scCov")) return;
      $("scCov").innerHTML = schCoverageHtml(info);
      $("scChanges").innerHTML = schChangesHtml(info.changes);
    });
  },
});

function schReportHtml(files) {
  const rows = files.flatMap((f) => [...f.report.empty.map((x) => [f.name, x.row, x.name, `empty: ${x.fields.join(", ")}`]),
    ...f.report.bad.map((x) => [f.name, x.row, x.name, x.detail]), ...f.report.duplicates.map((x) => [f.name, "", x.name, `${x.count} rows`]),
    ...f.report.info.slice(0, 40).map((x) => [f.name, x.row, x.name, x.detail])]);
  if (!rows.length) return "";
  return `<details class="card-body"><summary><b>Import report</b> · ${rows.length} rows to check</summary><div class="table-wrap"><table class="table"><thead><tr><th>File</th><th class="num">Row</th><th>Name</th><th>Detail</th></tr></thead><tbody>
    ${rows.slice(0, 300).map((r) => `<tr><td>${esc(r[0])}</td><td class="num">${esc(r[1])}</td><td>${esc(r[2])}</td><td>${esc(r[3])}</td></tr>`).join("")}</tbody></table></div></details>`;
}

function schCoverageHtml(info) {
  const c = info.coverage, letters = schLetters();
  const revs = (SCH().revisions || []).slice().reverse();
  return `<div class="card"><div class="card-head"><span class="card-title">Project phase</span><span class="muted">${esc(c.phase)}</span></div><div class="card-body">
    ${info.error ? `<div class="banner error">${esc(info.error)}</div>` : ""}
    <div class="facts"><div><span>Cars imported</span><b>${letters.map((l) => `<span class="tag ${(c.cars || []).includes(l) ? "ok" : "muted"}">${esc(l)}</span>`).join(" ")}</b></div>
      <div><span>Revision</span><b>${esc(c.revision || "—")}</b></div><div><span>Devices</span><b>${c.devices ?? "—"}</b></div><div><span>Wires</span><b>${c.wires ?? "—"}</b></div><div><span>Read by</span><b>${esc(info.source || "—")}</b></div></div>
    ${revs.length ? `<div class="table-wrap"><table class="table"><thead><tr><th>Revision</th><th>Date</th><th>Files</th><th>Changes</th></tr></thead><tbody>${revs.map((r, i) => `<tr><td><b>${esc(r.label)}</b>${i === 0 ? ' <span class="tag ok">current</span>' : ""}</td><td>${esc(r.date)}</td><td>${r.files.map((f) => `${esc(f.car)} · ${f.kind === "wires" ? "wires" : "devices"}`).join(", ")}</td>
      <td>${r.previous ? esc(Object.entries((r.changes || {}).counts || {}).map(([k, n]) => `${n} ${k}`).join(" · ") || "no changes") : "first import"}</td></tr>`).join("")}</tbody></table></div>`
      : '<p class="hint">Without schematics every module works with estimated or manual values. Import the wiring model to start.</p>'}</div></div>`;
}

function schChangesHtml(ch) {
  if (!ch || !ch.previous) return "";
  const c = ch.changes || {};
  const items = c.items || [];
  const gone = ch.discarded || [];
  const what = S.ui.schChWhat || "";
  const shown = items.filter((i) => !what || i.what === what);
  return `<div class="card"><div class="card-head primary"><span class="card-title">Changes of ${esc(ch.label)} against ${esc(ch.previous)}</span><span class="muted">cars ${esc((ch.cars || []).join(", "))}</span><span class="grow"></span>
      ${items.length ? "" : "<!--"}<select id="scChWhat" aria-label="Kind of change"><option value="">All (${items.length})</option>${Object.entries(c.counts || {}).map(([k, n]) => `<option value="${esc(k)}" ${k === what ? "selected" : ""}>${esc(k)} (${n})</option>`).join("")}</select>${items.length ? "" : "-->"}</div>
    ${gone.length ? `<div class="banner">${gone.length} correction${gone.length === 1 ? "" : "s"} discarded: ${gone.map((g) => `<b>${esc(g.name)}</b> ${esc(FIELD_LABEL[g.field] || g.field)} (${esc(g.reason)})`).join("; ")}.</div>` : ""}
    ${items.length ? `<div class="table-wrap" style="max-height:360px"><table class="table"><thead><tr><th>Change</th><th>Car</th><th>Item</th><th>Detail</th></tr></thead><tbody>
      ${shown.slice(0, 500).map((i) => `<tr><td><span class="tag ${i.what.includes("removed") ? "bad" : i.what.includes("added") ? "ok" : "warn"}">${esc(i.what)}</span></td><td>${esc(i.car)}</td><td class="mono">${esc(i.ref)}</td><td>${esc(i.detail)}</td></tr>`).join("")}</tbody></table></div>` : '<p class="hint card-body">No changes in the lists of the re-imported cars.</p>'}
    <p class="hint card-body">Results that used the old lists are marked as out of date until they are calculated again.</p></div>`;
}
document.addEventListener("change", (ev) => { if (ev.target.id === "scChWhat") { S.ui.schChWhat = ev.target.value; refresh(); } });

/* ---------------------------------------------------------------- network view (REQ-SCH-038) */
const SV = () => S.ui.schView || (S.ui.schView = { car: null, by: "zone", open: [], device: null, hl: null, hidden: [], tf: null });

async function schViewData(car) {
  const key = "sch.view." + (car || "train");
  const c = S.cache[key];
  if (c && !c.stale) return c.data;
  const r = await api("/api/sch/view", { project: S.project, car });
  S.cache[key] = { data: car ? r.car : r.train, stale: false };
  return S.cache[key].data;
}

page("sch.view", {
  layout: "full",
  render(el) {
    const v = SV();
    el.innerHTML = `<div class="sv-shell"><div class="sv-bar">
        <nav class="sv-crumbs" aria-label="Level" id="svCrumbs"></nav><span class="grow"></span>
        <label class="field inline"><span>Group by</span><select id="svBy"><option value="zone" ${v.by === "zone" ? "selected" : ""}>Zone</option><option value="signal" ${v.by === "signal" ? "selected" : ""}>SIGNAL group</option></select></label>
        <div class="sv-search"><input type="search" id="svFind" placeholder="Find a device or a wire…" aria-label="Find a device or a wire"><div id="svFound" class="sv-found" hidden></div></div>
        <button type="button" class="btn small" id="svFit">Fit</button></div>
      <div class="sv-main"><div class="sv-canvas" id="svCanvas"><p class="empty">Reading the network…</p></div><aside class="sv-side" id="svSide"></aside></div>
      <div class="sv-legend" id="svLegend"></div></div>`;
    $("svBy").onchange = (ev) => { v.by = ev.target.value; v.open = []; v.tf = null; schDrawView(); };
    $("svFit").onclick = () => { v.tf = null; schDrawView(); };
    let t = null;
    $("svFind").oninput = (ev) => { clearTimeout(t); t = setTimeout(() => schFind(ev.target.value), 250); };
    schDrawView();
  },
});

async function schFind(text) {
  const box = $("svFound");
  if (!box) return;
  if (!text.trim()) { box.hidden = true; return; }
  let r;
  try { r = await api("/api/sch/find", { project: S.project, text }); } catch (e) { toast(e.message, true); return; }
  box.hidden = false;
  box.innerHTML = r.found.length ? r.found.map((f) => `<button type="button" data-reveal="${esc(JSON.stringify([f.app_car || f.car, f.app, f.kind === "wire" ? f.ref : null]))}"><b class="mono">${esc(f.ref)}</b> <span class="muted">${esc(f.kind)} · car ${esc(f.car)} · ${esc(f.detail)}</span></button>`).join("") : '<p class="hint">Nothing found.</p>';
}
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-reveal]");
  if (!b) return;
  const [car, app, wire] = JSON.parse(b.dataset.reveal);
  schReveal(car, app, wire);
});

/* Opens the view at a device of a car (a tag, a wire name or a node «car|tag|pin»), highlighted. */
async function schReveal(car, ref, wire) {
  const v = SV();
  if (ref && ref.includes("|")) { const p = ref.split("|"); car = p[0]; ref = p[1]; }
  if (!ref && wire) ref = wire;
  let app = ref;
  if (S.route !== "sch.view") go("sch.view");
  try {
    if (ref) {
      const f = (await api("/api/sch/find", { project: S.project, text: ref })).found;
      const hit = f.find((x) => x.ref === ref && (!car || x.car === car || x.app_car === car)) || f[0];
      if (hit) { car = hit.app_car || hit.car; app = hit.app; }
    }
  } catch (_) { /* reveal what can be found */ }
  v.car = car || v.car;
  v.device = app ? `${v.car}|${app}` : null;
  v.hl = v.device;
  v.wire = wire || null;
  v.tf = null;
  if ($("svFound")) $("svFound").hidden = true;
  schDrawView();
}

function schCrumbs() {
  const v = SV();
  const parts = [`<button type="button" data-sv="train" class="${!v.car ? "on" : ""}">Train</button>`];
  if (v.car) parts.push(`<button type="button" data-sv="car" class="${!v.device ? "on" : ""}">Car ${esc(v.car)}</button>`);
  if (v.device) parts.push(`<button type="button" class="on">${esc(v.device.split("|")[1])}</button>`);
  $("svCrumbs").innerHTML = parts.join('<span class="sep">›</span>');
  $("svCrumbs").querySelectorAll("[data-sv]").forEach((b) => b.onclick = () => {
    if (b.dataset.sv === "train") { v.car = null; v.device = null; } else { v.device = null; }
    v.tf = null;
    schDrawView();
  });
}

async function schDrawView() {
  const v = SV();
  const cv = $("svCanvas");
  if (!cv) return;
  const token = (schDrawView.n = (schDrawView.n || 0) + 1);   // a newer call wins over one still waiting
  const car = v.car;
  schCrumbs();
  let info;
  try { info = await schInfo(); } catch (_) { info = null; }
  if (!info || info.error || !info.coverage || !info.coverage.cars || !info.coverage.cars.length) { schNoData(cv, info); $("svSide").innerHTML = ""; return; }
  let data;
  try { data = await schViewData(car); } catch (e) { cv.innerHTML = `<div class="banner error">${esc(e.message)}</div>`; return; }
  if (!$("svCanvas") || token !== schDrawView.n || car !== v.car) return;
  const res = S.cache["sch.results"] && !S.cache["sch.results"].stale ? S.cache["sch.results"].data : null;
  const codes = info.signals.map((s) => s.code);
  if (!car) return schDrawTrain(data, info, codes);
  if (v.device && data.nodes.some((n) => n.id === v.device)) return schDrawDevice(data, info, codes, res);
  v.device = null;
  return schDrawCar(data, info, codes, res);
}

function schLegend(codes, info, used) {
  const v = SV();
  const sig = Object.fromEntries(info.signals.map((s) => [s.code, s]));
  $("svLegend").innerHTML = `<span class="muted">SIGNAL groups</span>${codes.filter((c) => !used || used.has(c)).map((c) => `<label class="sv-key"><input type="checkbox" data-svsig="${esc(c)}" ${v.hidden.includes(c) ? "" : "checked"}>
      <i style="background:${schSignalColour(c, codes)}"></i>${esc(c || "—")} ${esc((sig[c] || {}).name || "")}${(sig[c] || {}).calc ? ' <span class="tag ok">calculated</span>' : ""}</label>`).join("")}
    <span class="grow"></span><span class="sv-key"><i class="isl"></i>island (no source)</span><span class="sv-key"><i class="open"></i>open end</span>`;
  $("svLegend").querySelectorAll("[data-svsig]").forEach((c) => c.onchange = () => {
    const k = c.dataset.svsig;
    v.hidden = c.checked ? v.hidden.filter((x) => x !== k) : [...v.hidden, k];
    schDrawView();
  });
}

/* SVG with zoom (wheel) and pan (drag); the view transform is kept while the user stays at this level */
function schSvg(w, h, inner) {
  const v = SV();
  const cv = $("svCanvas");
  cv.innerHTML = `<svg id="svSvg" class="sv-svg" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Network view"><g id="svRoot">${inner}</g></svg>`;
  const svg = $("svSvg"), root = $("svRoot");
  const W = cv.clientWidth || 1000, H = cv.clientHeight || 600;
  if (!v.tf) { const k = Math.min(1.4, Math.max(0.15, Math.min((W - 40) / w, (H - 40) / h))); v.tf = { k, x: (W - w * k) / 2, y: Math.max(20, (H - h * k) / 2) }; }
  const apply = () => root.setAttribute("transform", `translate(${v.tf.x},${v.tf.y}) scale(${v.tf.k})`);
  apply();
  svg.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    const r = svg.getBoundingClientRect();
    const mx = ev.clientX - r.left, my = ev.clientY - r.top;
    const f = Math.exp(-ev.deltaY * 0.0015);
    const k = Math.min(4, Math.max(0.08, v.tf.k * f));
    v.tf.x = mx - (mx - v.tf.x) * (k / v.tf.k);
    v.tf.y = my - (my - v.tf.y) * (k / v.tf.k);
    v.tf.k = k;
    apply();
  }, { passive: false });
  let drag = null;
  svg.addEventListener("pointerdown", (ev) => { if (ev.target.closest("[data-svclick]")) return; drag = { x: ev.clientX, y: ev.clientY, tx: v.tf.x, ty: v.tf.y }; svg.setPointerCapture(ev.pointerId); svg.classList.add("grab"); });
  svg.addEventListener("pointermove", (ev) => { if (!drag) return; v.tf.x = drag.tx + ev.clientX - drag.x; v.tf.y = drag.ty + ev.clientY - drag.y; apply(); });
  svg.addEventListener("pointerup", () => { drag = null; svg.classList.remove("grab"); });
  return svg;
}

function schDrawTrain(data, info, codes) {
  const v = SV();
  const cars = data.cars;
  const bw = 230, bh = 120, gap = 150;
  // the first car of the layout on the right, like every drawing of the vehicle (REQ-VEH-099)
  const pos = Object.fromEntries(cars.map((c, i) => [c.car, { x: (cars.length - 1 - i) * (bw + gap), y: 60 }]));
  const vis = data.links.filter((l) => !v.hidden.includes(l.signal));
  const pairs = {};
  vis.forEach((l) => { (pairs[l.a + l.b] = pairs[l.a + l.b] || []).push(l); });
  let lines = "";
  for (const ls of Object.values(pairs)) {
    ls.forEach((l, k) => {
      const a = pos[l.a], b = pos[l.b];
      if (!a || !b) return;
      const y = 60 + 30 + k * 22, x1 = Math.min(a.x, b.x) + bw, x2 = Math.max(a.x, b.x);
      const far = Math.abs(cars.findIndex((c) => c.car === l.a) - cars.findIndex((c) => c.car === l.b)) > 1;
      const path = far ? `M${a.x + bw / 2},${a.y + bh} C${a.x + bw / 2},${a.y + bh + 90} ${b.x + bw / 2},${b.y + bh + 90} ${b.x + bw / 2},${b.y + bh}` : `M${x1},${y} L${x2},${y}`;
      lines += `<path d="${path}" stroke="${schSignalColour(l.signal, codes)}" stroke-width="${(1.5 + Math.log2(l.wires + 1) * 1.6).toFixed(1)}" fill="none"><title>${l.wires} wires of group ${esc(l.signal)} between ${esc(l.a)} and ${esc(l.b)}</title></path>
        <text x="${far ? (a.x + b.x + bw) / 2 : (x1 + x2) / 2}" y="${far ? a.y + bh + 76 : y - 5}" text-anchor="middle" class="sv-lab">${l.wires} · ${esc(l.signal)}</text>`;
    });
  }
  const boxes = cars.map((c) => {
    const p = pos[c.car];
    return `<g class="sv-car ${c.imported ? "" : "missing"}" data-svclick="car" data-car="${esc(c.car)}" tabindex="0">
      <rect x="${p.x}" y="${p.y}" width="${bw}" height="${bh}" rx="10"/><text x="${p.x + 16}" y="${p.y + 34}" class="sv-title">Car ${esc(c.car)}</text>
      <text x="${p.x + 16}" y="${p.y + 60}" class="sv-sub">${c.imported ? `${c.devices} devices · ${c.wires} wires` : "lists not imported"}</text>
      ${c.warnings ? `<text x="${p.x + 16}" y="${p.y + 84}" class="sv-warn">⚠ ${c.warnings} warnings</text>` : ""}
      <text x="${p.x + bw - 14}" y="${p.y + bh - 12}" text-anchor="end" class="sv-sub">${c.imported ? "open ›" : ""}</text></g>`;
  }).join("");
  const svg = schSvg(cars.length * (bw + gap) - gap, 320, lines + boxes);
  svg.querySelectorAll("[data-svclick=car]").forEach((g) => g.onclick = () => { if (g.classList.contains("missing")) { toast(`Car ${g.dataset.car}: import its lists first`); return; } v.car = g.dataset.car; v.tf = null; v.open = []; schDrawView(); });
  schLegend(codes, info, new Set(data.links.map((l) => l.signal)));
  $("svSide").innerHTML = `<div class="sv-panel"><h3>Train</h3><p class="hint">One box per car, in the order of Vehicle → Layout (first row on the right), with the inter-car wires per SIGNAL group. Click a car to open its network.</p>
    ${info.groups.length ? `<p><b>${(info.levels.error || 0)}</b> errors · <b>${(info.levels.warning || 0)}</b> warnings <button type="button" class="btn small" data-route="sch.warnings">Warnings</button></p>` : ""}</div>`;
}

function schGroupOf(n, by) { return by === "signal" ? (n.signal || "—") : (n.zkey || "—"); }
function schGroupName(key, by, data) {
  if (by === "signal") return `${key} ${(data.signals[key] || {}).name || ""}`;
  return `Zone ${key}${(data.zones || {})[key] ? " · " + data.zones[key] : ""}`;
}
function schDevV(n, res) {
  if (!res) return null;
  let u = null;
  for (const p of n.pins) { const x = res.nodes[`${n.car}|${p.tag}|${p.pin}`]; if (x !== undefined && (u === null || x > u)) u = x; }
  return u;
}

function schDrawCar(data, info, codes, res) {
  const v = SV();
  const by = v.by;
  const own = data.nodes.filter((n) => !n.external);
  const groups = {};
  own.forEach((n) => { const k = schGroupOf(n, by); (groups[k] = groups[k] || []).push(n); });
  const ext = data.nodes.filter((n) => n.external);
  const keys = Object.keys(groups).sort((a, b) => a.localeCompare(b, "en", { numeric: true }));
  if (v.device) { const n = data.nodes.find((x) => x.id === v.device); if (n && !n.external) { const k = schGroupOf(n, by); if (!v.open.includes(k)) v.open.push(k); } }
  // layout: rows of boxes; an open group shows its devices in a grid
  const DW = 150, DH = 40, maxW = 1500;
  const box = {}, dpos = {};
  let x = 0, y = 0, rowH = 0;
  for (const k of keys) {
    const ns = groups[k].sort((a, b) => a.tag.localeCompare(b.tag, "en", { numeric: true }));
    const open = v.open.includes(k);
    const cols = open ? Math.max(1, Math.ceil(Math.sqrt(ns.length * 1.6))) : 1;
    const w = open ? cols * (DW + 12) + 16 : 190, h = open ? Math.ceil(ns.length / cols) * (DH + 12) + 46 : 78;
    if (x > 0 && x + w > maxW) { x = 0; y += rowH + 60; rowH = 0; }
    box[k] = { x, y, w, h, open, n: ns.length };
    if (open) ns.forEach((n, i) => { dpos[n.id] = { x: x + 8 + (i % cols) * (DW + 12), y: y + 38 + Math.floor(i / cols) * (DH + 12) }; });
    ns.forEach((n) => { n._g = k; });
    x += w + 60;
    rowH = Math.max(rowH, h);
  }
  const totalW = Math.max(...Object.values(box).map((b) => b.x + b.w), 400);
  // devices of other cars: one box per car on the right
  const extCars = [...new Set(ext.map((n) => n.car))].sort();
  extCars.forEach((c, i) => { box["car:" + c] = { x: totalW + 120, y: i * 110, w: 170, h: 78, ext: true, n: ext.filter((n) => n.car === c).length }; });
  ext.forEach((n) => { n._g = "car:" + n.car; });
  const nodeById = Object.fromEntries(data.nodes.map((n) => [n.id, n]));
  const centre = (id) => {
    if (dpos[id]) return [dpos[id].x + DW / 2, dpos[id].y + DH / 2];
    const b = box[nodeById[id]._g];
    return [b.x + b.w / 2, b.y + b.h / 2];
  };
  const agg = {};
  const inner = {};
  for (const w of data.wires) {
    if (v.hidden.includes(w.signal)) continue;
    const ga = nodeById[w.a]._g, gb = nodeById[w.b]._g;
    const ea = dpos[w.a] ? w.a : "g:" + ga, eb = dpos[w.b] ? w.b : "g:" + gb;
    if (ea === eb) { inner[ga] = (inner[ga] || 0) + 1; continue; }
    const key = [ea, eb].sort().join("~") + "~" + w.signal;
    const a = agg[key] || (agg[key] = { a: w.a, b: w.b, signal: w.signal, n: 0, names: [], I: 0 });
    a.n++;
    if (a.names.length < 6) a.names.push(w.name);
    if (res) { const I = res.currents[w.id]; if (I !== undefined) a.I = Math.max(a.I, Math.abs(I)); }
  }
  let lines = "";
  for (const a of Object.values(agg)) {
    const [x1, y1] = centre(a.a), [x2, y2] = centre(a.b);
    const hl = v.hl && (a.a === v.hl || a.b === v.hl);
    lines += `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${schSignalColour(a.signal, codes)}" stroke-width="${(1 + Math.log2(a.n + 1) * 1.3).toFixed(1)}" opacity="${v.hl && !hl ? 0.18 : 0.75}"><title>${a.n} wire${a.n === 1 ? "" : "s"} (${esc(a.signal)}): ${esc(a.names.join(", "))}${a.n > 6 ? "…" : ""}${res && a.I ? ` · up to ${fmt(a.I, 2)} A` : ""}</title></line>`;
  }
  let boxes = "", bg = "";
  for (const [k, b] of Object.entries(box)) {
    const ns = b.ext ? ext.filter((n) => "car:" + n.car === k) : groups[k];
    const isl = ns.some((n) => n.island), open = ns.some((n) => n.open.length);
    if (b.ext) {
      const c = k.slice(4);
      boxes += `<g class="sv-grp ext" data-svclick="extcar" data-car="${esc(c)}"><rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="8"/><text x="${b.x + 12}" y="${b.y + 28}" class="sv-title">Car ${esc(c)} ›</text><text x="${b.x + 12}" y="${b.y + 52}" class="sv-sub">${b.n} device${b.n === 1 ? "" : "s"} at the other end</text></g>`;
      continue;
    }
    const name = schGroupName(k, by, data);
    if (!b.open) {
      boxes += `<g class="sv-grp${isl ? " isl" : ""}" data-svclick="grp" data-g="${esc(k)}" tabindex="0"><rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="8"/>
        <text x="${b.x + 12}" y="${b.y + 26}" class="sv-title">${esc(name.length > 24 ? name.slice(0, 23) + "…" : name)}</text>
        <text x="${b.x + 12}" y="${b.y + 48}" class="sv-sub">${b.n} device${b.n === 1 ? "" : "s"}${inner[k] ? ` · ${inner[k]} wire${inner[k] === 1 ? "" : "s"} inside` : ""}</text>
        <text x="${b.x + 12}" y="${b.y + 66}" class="sv-sub">${isl ? '<tspan class="sv-isl">● island </tspan>' : ""}${open ? '<tspan class="sv-open">○ open ends</tspan>' : ""}</text><title>${esc(name)}: click to unfold</title></g>`;
    } else {
      bg += `<g class="sv-grp opened"><rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="8"/></g>`;
      boxes += `<text x="${b.x + 12}" y="${b.y + 24}" class="sv-title" data-svclick="grp" data-g="${esc(k)}" style="cursor:pointer">▾ ${esc(name)}</text>
        <text x="${b.x + b.w - 10}" y="${b.y + 24}" text-anchor="end" class="sv-sub">${b.n} device${b.n === 1 ? "" : "s"}</text>`;
      for (const n of ns) {
        const p = dpos[n.id];
        const u = schDevV(n, res);
        const role = (n.roles || []).map((r) => r.kind === "source" ? "⊕" : "◉").join("");
        boxes += `<g class="sv-dev${n.island ? " isl" : ""}${n.open.length ? " open" : ""}${v.hl === n.id ? " hl" : ""}" data-svclick="dev" data-id="${esc(n.id)}" tabindex="0">
          <rect x="${p.x}" y="${p.y}" width="${DW}" height="${DH}" rx="5"/><text x="${p.x + 8}" y="${p.y + 16}" class="sv-tag">${esc(role)}${role ? " " : ""}${esc(n.tag.length > 19 ? n.tag.slice(0, 18) + "…" : n.tag)}</text>
          <text x="${p.x + 8}" y="${p.y + 32}" class="sv-sub">${u !== null ? `${fmt(u, 1)} V` : esc((n.description || n.type || "").slice(0, 22))}</text>
          <title>${esc(n.tag)} · ${esc(n.description || "")} · ${n.pins.length} pins${n.island ? " · island: not connected to any source" : ""}${n.open.length ? " · open: " + esc(n.open.join("; ")) : ""}</title></g>`;
      }
    }
  }
  const H = Math.max(y + rowH, extCars.length * 110);
  const svg = schSvg(totalW + (extCars.length ? 320 : 0), H, bg + lines + boxes);
  svg.querySelectorAll("[data-svclick=grp]").forEach((g) => g.onclick = () => { const k = g.dataset.g; v.open = v.open.includes(k) ? v.open.filter((x) => x !== k) : [...v.open, k]; schDrawView(); });
  svg.querySelectorAll("[data-svclick=dev]").forEach((g) => g.onclick = () => { v.device = g.dataset.id; v.hl = v.device; v.tf = null; schDrawView(); });
  svg.querySelectorAll("[data-svclick=extcar]").forEach((g) => g.onclick = () => { v.car = g.dataset.car; v.open = []; v.tf = null; schDrawView(); });
  schLegend(codes, info, new Set(data.wires.map((w) => w.signal)));
  const isl = own.filter((n) => n.island), opn = own.filter((n) => n.open.length);
  $("svSide").innerHTML = `<div class="sv-panel"><h3>Car ${esc(v.car)}</h3><p class="hint">Groups stay folded until you click them; click a device for its pins and wires. Lines are coloured by SIGNAL group; their width grows with the number of wires.</p>
    <div class="facts"><div><span>Devices</span><b>${own.length}</b></div><div><span>Wires</span><b>${data.wires.length}</b></div></div>
    <div class="row"><button type="button" class="btn small" id="svOpenAll">Unfold all</button><button type="button" class="btn small" id="svCloseAll">Fold all</button></div>
    ${isl.length ? `<h4><span class="sv-isl">●</span> Islands (${isl.length})</h4><p class="hint">Not connected to any source.</p><ul class="sv-list">${isl.slice(0, 40).map((n) => `<li><button type="button" class="linkish" data-svdev="${esc(n.id)}">${esc(n.tag)}</button></li>`).join("")}</ul>` : ""}
    ${opn.length ? `<h4><span class="sv-open">○</span> Open ends (${opn.length})</h4><ul class="sv-list">${opn.slice(0, 60).map((n) => `<li><button type="button" class="linkish" data-svdev="${esc(n.id)}">${esc(n.tag)}</button> <span class="muted">${esc(n.open[0])}</span></li>`).join("")}</ul>` : ""}
    ${res ? `<p class="hint">Voltages of scenario «${esc(res.scenario)}».</p>` : '<p class="hint">Calculate on Results to see the voltage of every device here.</p>'}</div>`;
  $("svOpenAll").onclick = () => { v.open = keys.slice(); v.tf = null; schDrawView(); };
  $("svCloseAll").onclick = () => { v.open = []; v.tf = null; schDrawView(); };
  $("svSide").querySelectorAll("[data-svdev]").forEach((b) => b.onclick = () => { v.device = b.dataset.svdev; v.hl = v.device; v.tf = null; schDrawView(); });
}

function schDrawDevice(data, info, codes, res) {
  const v = SV();
  const n = data.nodes.find((x) => x.id === v.device);
  const byId = Object.fromEntries(data.nodes.map((x) => [x.id, x]));
  const wires = data.wires.filter((w) => w.a === n.id || w.b === n.id);
  const pins = n.pins;
  const rowH = 30;
  // neighbours on the right, in the order of the pins
  const nb = [];
  pins.forEach((p) => wires.filter((w) => p.wires.includes(w.name)).forEach((w) => { const o = w.a === n.id ? w.b : w.a; if (o !== n.id && !nb.includes(o)) nb.push(o); }));
  const H = Math.max(pins.length, nb.length) * rowH + 60;
  const dx = 40, dw = 220, ox = 620, ow = 230;
  const py = (i) => 50 + i * rowH;
  const ny = (i) => 50 + i * rowH * Math.max(1, pins.length / Math.max(1, nb.length));
  let s = `<g class="sv-dev big${n.island ? " isl" : ""}${n.open.length ? " open" : ""}"><rect x="${dx}" y="10" width="${dw}" height="${H}" rx="8"/><text x="${dx + 12}" y="32" class="sv-title">${esc(n.tag)}</text></g>`;
  pins.forEach((p, i) => {
    const y = py(i);
    const u = res ? res.nodes[`${n.car}|${p.tag}|${p.pin}`] : undefined;
    s += `<text x="${dx + dw - 10}" y="${y + 4}" text-anchor="end" class="sv-pin">${esc(p.label)}${u !== undefined ? ` · ${fmt(u, 2)} V` : ""}</text><circle cx="${dx + dw}" cy="${y}" r="4" class="sv-pindot"/>`;
  });
  nb.forEach((id, i) => {
    const o = byId[id];
    const y = ny(i);
    s += `<g class="sv-dev${o.island ? " isl" : ""}${o.open.length ? " open" : ""}" data-svclick="dev" data-id="${esc(id)}"><rect x="${ox}" y="${y - 13}" width="${ow}" height="26" rx="5"/><text x="${ox + 8}" y="${y + 4}" class="sv-tag">${o.external ? `[${esc(o.car)}] ` : ""}${esc(o.tag.length > 26 ? o.tag.slice(0, 25) + "…" : o.tag)}</text><title>${esc(o.tag)} · ${esc(o.description || "")}</title></g>`;
  });
  pins.forEach((p, i) => wires.filter((w) => p.wires.includes(w.name)).forEach((w) => {
    if (v.hidden.includes(w.signal)) return;
    const o = w.a === n.id ? w.b : w.a;
    const j = nb.indexOf(o);
    if (j < 0) return;
    const y1 = py(i), y2 = ny(j);
    const I = res ? res.currents[w.id] : undefined;
    s += `<path d="M${dx + dw},${y1} C${dx + dw + 160},${y1} ${ox - 160},${y2} ${ox},${y2}" stroke="${schSignalColour(w.signal, codes)}" stroke-width="${v.wire === w.name ? 4 : 2}" fill="none"><title>${esc(w.name)} · ${esc(w.signal)} · ${esc(w.pa)} → ${esc(w.pb)}${I !== undefined ? ` · ${fmt(Math.abs(I), 3)} A` : ""}</title></path>
      <text x="${(dx + dw + ox) / 2}" y="${(y1 + y2) / 2 - 4}" text-anchor="middle" class="sv-lab">${esc(w.name)}${I !== undefined ? ` · ${fmt(Math.abs(I), 2)} A` : ""}</text>`;
  }));
  const svg = schSvg(ox + ow + 20, H + 20, s);
  svg.querySelectorAll("[data-svclick=dev]").forEach((g) => g.onclick = () => {
    const o = byId[g.dataset.id];
    if (o.external) { v.car = o.car; v.device = o.id; v.hl = o.id; v.open = []; } else { v.device = o.id; v.hl = o.id; }
    v.tf = null; schDrawView();
  });
  schLegend(codes, info, new Set(wires.map((w) => w.signal)));
  const listed = n.listed ? `${esc(n.description || "")} · ${esc(n.type || "no class")}` : '<span class="bad-text">not in the device list</span>';
  $("svSide").innerHTML = `<div class="sv-panel"><h3>${esc(n.tag)}</h3><p>${listed} · zone ${esc(n.zone || "—")}</p>
    ${n.island ? '<div class="banner">Island: not connected to any source.</div>' : ""}${n.open.length ? `<div class="banner">Open: ${esc(n.open.join("; "))}</div>` : ""}
    ${(n.roles || []).length ? `<p>${n.roles.map((r) => `<span class="tag ok">${esc(r.kind)} · ${esc(r.name)}</span>`).join(" ")}</p>` : ""}
    <div class="row"><button type="button" class="btn small" data-svadd="load">Add as load</button><button type="button" class="btn small" data-svadd="source">Add as source</button><button type="button" class="btn small" data-svteach="1">Pins / internal connections…</button>${n.listed ? schCorrectBtn("device", n.car, n.tag, "type", n.type, "Correct class") : ""}</div>
    <div class="table-wrap"><table class="table compact"><thead><tr><th>Pin</th><th>Wire</th><th>To</th><th class="num">L (m)</th><th class="num">S (mm²)</th>${res ? '<th class="num">I (A)</th>' : ""}<th></th></tr></thead><tbody>
    ${pins.flatMap((p) => wires.filter((w) => p.wires.includes(w.name)).map((w) => {
      const to = w.a === n.id ? w.pb : w.pa;
      const I = res ? res.currents[w.id] : undefined;
      return `<tr><td class="mono">${esc(p.label)}</td><td class="mono"><i class="sv-dot" style="background:${schSignalColour(w.signal, codes)}"></i>${esc(w.name)}${w.corrected ? ' <span class="tag warn" title="Corrected in simtool">corr.</span>' : ""}</td><td class="mono nowrap">${esc(to)}</td>
        <td class="num">${w.length_mm != null ? fmt(w.length_mm / 1000, 2) : '<span class="bad-text">—</span>'}</td><td class="num">${w.section ? fmt(w.section, 2) : '<span class="bad-text">—</span>'}</td>${res ? `<td class="num">${I !== undefined ? fmt(Math.abs(I), 3) : "—"}</td>` : ""}
        <td>${schCorrectBtn("wire", w.car, w.name, w.length_mm == null ? "length_mm" : "section_mm2", w.length_mm == null ? "" : w.section, "✎")}</td></tr>`;
    })).join("")}</tbody></table></div>
    <p class="hint">Pins: the terminal names of the device as written in PIN ORIG / PIN DEST of the wire list; a connector or part of the device shows as «X1:3».</p></div>`;
  $("svSide").querySelectorAll("[data-svadd]").forEach((b) => b.onclick = () => schAddItem(b.dataset.svadd, n.car, n.pins[0] ? n.pins[0].tag : n.tag, n));
  $("svSide").querySelectorAll("[data-svteach]").forEach((b) => b.onclick = () => schTeachForm(n.car, n.tag, { type: n.type, reference: n.reference, pins: [...new Set((n.pins || []).map((p) => p.pin))] }));
}

/* Adds the device as a load or a source with its pins proposed (REQ-SCH-043). For an apparatus whose pins are on a
   connector, the connector that carries most of the wires is used. */
async function schAddItem(kind, car, tag, node) {
  if (node) {
    const cnt = {};
    node.pins.forEach((p) => { cnt[p.tag] = (cnt[p.tag] || 0) + p.wires.length; });
    tag = Object.entries(cnt).sort((a, b) => b[1] - a[1])[0][0];
  }
  let d;
  try { d = await api("/api/sch/device", { project: S.project, car, device: tag }); } catch (e) { toast(e.message, true); return; }
  const st = SCH();
  const base = { car, device: tag, pin_pos: d.proposed.pin_pos || "", pin_neg: d.proposed.pin_neg || "" };
  if (kind === "source") (st.sources = st.sources || []).push({ id: `S${Date.now() % 100000}`, name: d.description || tag, ...base, U_min_V: 77, U_nom_V: 110, U_max_V: 137.5, R_int_mohm: 20 });
  else (st.loads = st.loads || []).push({ id: `D${Date.now() % 100000}`, name: d.description || tag, ...base, P_W: 100, type: "P", U_min_V: 77 });
  (S.ui.schPins = S.ui.schPins || {})[`${car}|${tag}`] = d;
  schChanged();
  toast(`${tag} added as ${kind}${d.proposed.pin_pos && d.proposed.pin_neg ? `: + ${d.proposed.pin_pos}, − ${d.proposed.pin_neg} proposed` : ": choose its pins"}`);
  go("sch.loads");
}

/* ---------------------------------------------------------------- warnings (REQ-SCH-034) */
page("sch.warnings", {
  render(el) {
    el.innerHTML = pageHead("Schematics: warnings", "Grouped by kind, with where each one is fixed",
      `<label class="chk"><input type="checkbox" id="swAll" ${S.ui.schAllNet ? "checked" : ""}> all networks</label><label class="chk"><input type="checkbox" id="swAck" ${S.ui.schShowAck ? "checked" : ""}> show accepted</label>
       <button type="button" class="btn" id="swXlsx">Export for the schematic team</button>`) + '<div id="swBox"><p class="empty">Reading the lists…</p></div>';
    $("swAll").onchange = (ev) => { S.ui.schAllNet = ev.target.checked; refresh(); };
    $("swAck").onchange = (ev) => { S.ui.schShowAck = ev.target.checked; refresh(); };
    $("swXlsx").onclick = async () => { const b = await job("Writing the Excel…", "/api/sch/warnings_export", { project: S.project }); if (b) download(b, "schematics_warnings.xlsx"); };
    schInfo().then((info) => {
      const box = $("swBox");
      if (!box || !info) return;
      if (info.error || !info.validation) return schNoData(box, info);
      const all = !!S.ui.schAllNet, showAck = !!S.ui.schShowAck;
      const open = S.ui.schOpenKinds || (S.ui.schOpenKinds = []);
      const groups = info.groups.map((g) => {
        const items = info.validation.filter((v) => v.kind === g.kind && (all || v.calc));
        return { ...g, items, shown: items.filter((v) => showAck || !v.ack), acked: items.filter((v) => v.ack).length };
      }).filter((g) => g.items.length);
      const hiddenNet = info.validation.filter((v) => !v.calc).length;
      box.innerHTML = `<div class="kpis">${kpi(String(info.levels.error || 0), "Errors (stop the calculation)", (info.levels.error || 0) ? "bad" : "ok")}${kpi(String(info.levels.warning || 0), "Warnings")}${kpi(String(info.levels.info || 0), "Information")}${kpi(String((SCH().acknowledged || []).length), "Accepted")}</div>
        ${!all && hiddenNet ? `<p class="hint">${hiddenNet} items of the networks that are not calculated (high voltage, data…) are hidden: tick «all networks» to see them.</p>` : ""}
        <div class="stack">${groups.map((g) => {
          const [wtxt, wcls] = WHERE[g.fix.where] || [g.fix.where, "muted"];
          const isOpen = open.includes(g.kind);
          const kindAck = (SCH().acknowledged || []).find((a) => a.all && a.kind === g.kind);
          return `<div class="card sw-group"><button type="button" class="sw-head" data-swkind="${esc(g.kind)}" aria-expanded="${isOpen}">
              <span class="tag ${g.level === "error" ? "bad" : g.level === "warning" ? "warn" : "muted"}">${esc(g.level)}</span><b>${esc(g.kind)}</b>
              <span class="muted">${g.shown.length} shown${g.acked ? ` · ${g.acked} accepted` : ""}</span><span class="grow"></span>
              <span class="tag ${wcls}">fixed ${esc(wtxt)}</span><span class="chev">${isOpen ? "▾" : "▸"}</span></button>
            ${isOpen ? `<div class="card-body"><div class="row">${g.fix.page ? `<button type="button" class="btn small primary" data-route="${esc(g.fix.page)}">Open ${esc(g.fix.label)}</button>` : ""}
                ${kindAck ? `<button type="button" class="btn small" data-swunackall="${esc(g.kind)}">Undo «accept all»</button>` : `<button type="button" class="btn small" data-swackall="${esc(g.kind)}">Accept all of this kind…</button>`}</div>
              <div class="table-wrap" style="max-height:420px"><table class="table compact"><thead><tr><th>Car</th><th>Item</th><th>Detail</th><th class="num">Row</th><th></th></tr></thead><tbody>
              ${g.shown.slice(0, 400).map((v) => `<tr class="${v.ack ? "acked" : ""}"><td>${esc(v.car || "")}</td><td class="mono">${esc(v.ref || "")}</td><td>${esc(v.detail)}${v.ack ? `<br><span class="muted">accepted${v.ack.note ? ": " + esc(v.ack.note) : ""}</span>` : ""}</td><td class="num">${esc(v.row || "")}</td>
                <td class="row nowrap">${schWarnActions(v)}</td></tr>`).join("")}</tbody></table></div>
              ${g.shown.length > 400 ? `<p class="hint">First 400 of ${g.shown.length}; the Excel export has all of them.</p>` : ""}</div>` : ""}</div>`;
        }).join("") || '<p class="empty">Nothing to show.</p>'}</div>`;
      box.querySelectorAll("[data-swkind]").forEach((b) => b.onclick = () => { const k = b.dataset.swkind; S.ui.schOpenKinds = open.includes(k) ? open.filter((x) => x !== k) : [...open, k]; refresh(); });
      box.querySelectorAll("[data-swack]").forEach((b) => b.onclick = async () => {
        const v = info.validation[Number(b.dataset.swack)];
        const note = await schAskNote(`Accept «${v.kind}» ${v.ref}`);
        if (note === null) return;
        const st = SCH();
        st.acknowledged = [...(st.acknowledged || []), { kind: v.kind, car: v.car || "", ref: v.ref || "", sig: v.sig, note, revision: (st.revisions || []).slice(-1)[0].label, date: new Date().toISOString().slice(0, 16).replace("T", " ") }];
        schChanged(); refresh();
      });
      box.querySelectorAll("[data-swunack]").forEach((b) => b.onclick = () => {
        const v = info.validation[Number(b.dataset.swunack)];
        const st = SCH();
        st.acknowledged = (st.acknowledged || []).filter((a) => !(a.kind === v.kind && (a.car || "") === (v.car || "") && (a.ref || "") === (v.ref || "")));
        schChanged(); refresh();
      });
      box.querySelectorAll("[data-swackall]").forEach((b) => b.onclick = async () => {
        const note = await schAskNote(`Accept every «${b.dataset.swackall}»`);
        if (note === null) return;
        const st = SCH();
        st.acknowledged = [...(st.acknowledged || []), { kind: b.dataset.swackall, all: true, note, date: new Date().toISOString().slice(0, 16).replace("T", " ") }];
        schChanged(); refresh();
      });
      box.querySelectorAll("[data-swunackall]").forEach((b) => b.onclick = () => { const st = SCH(); st.acknowledged = (st.acknowledged || []).filter((a) => !(a.all && a.kind === b.dataset.swunackall)); schChanged(); refresh(); });
      S.ui.schVal = info.validation;
    });
  },
});

function schWarnActions(v) {
  const i = (S.cache["sch.info"].data.validation || []).indexOf(v);
  const out = [];
  const wireKinds = ["length", "cross-section", "length 0", "duplicated wire name", "inter-car difference"];
  if (v.ref && !["zone", "no source", "source", "load", "cable cores"].includes(v.kind)) {
    const target = wireKinds.includes(v.kind) ? [v.car, null, v.ref] : v.kind === "car not imported" ? [v.car, null, null] : [v.car, v.ref, null];
    out.push(`<button type="button" class="btn small" data-reveal="${esc(JSON.stringify(target))}">Show</button>`);
  }
  if (v.kind === "length") out.push(schCorrectBtn("wire", v.car, v.ref, "length_mm", ""));
  if (v.kind === "cross-section") out.push(schCorrectBtn("wire", v.car, v.ref, "section_mm2", "", "Correct wire"));
  if (v.kind === "no library entry" && v.class) out.push(schCorrectBtn("device", v.car, v.ref, "type", v.class, "Correct class"));
  if (!v.ack) out.push(`<button type="button" class="btn small ghost" data-swack="${i}">Accept…</button>`);
  else if (!v.ack.all) out.push(`<button type="button" class="btn small ghost" data-swunack="${i}">Undo</button>`);
  return out.join("");
}
async function schAskNote(title) {
  const r = await modal(title, `<p class="hint">Accepted items are hidden by default and kept in the project; an item comes back if its data change in a new revision.</p>
    <label class="field col"><span>Note (optional)</span><input type="text" id="ackNote"></label>`, [["cancel", "Cancel", "ghost"], ["ok", "Accept", "primary"]]);
  return r === "ok" ? (modal.values.ackNote || "") : null;
}

/* ---------------------------------------------------------------- data: cable types and corrections (SCH-039, 040) */
page("sch.data", {
  render(el) {
    el.innerHTML = pageHead("Schematics: data", "Cable types (once per CABLE TYPE text) and the corrections of single wires and devices") + '<div id="sdBox"><p class="empty">Reading the lists…</p></div>';
    schInfo().then((info) => {
      const box = $("sdBox");
      if (!box || !info) return;
      if (info.error || !info.cable_types) return schNoData(box, info);
      const edits = S.ui.schCab || (S.ui.schCab = {});
      const types = info.cable_types;
      const missing = types.filter((t) => t.missing).length;
      const disc = (info.changes || {}).discarded || [];
      box.innerHTML = `<div class="card"><div class="card-head primary"><span class="card-title">Cable types</span>${helpBtn("Many wires share the same CABLE TYPE: its cross-section, shield and material are given once here and apply to every wire of that type. The value read from the type text is proposed. Saved in the shared cable library of this computer (the same one as Settings → Cable types of the vehicle model) and copied into the project.")}
          <span class="muted">${types.length} types · ${missing ? `<b class="bad-text">${missing} without cross-section</b>` : "all with cross-section"}</span><span class="grow"></span><button type="button" class="btn small primary" id="sdSave" ${Object.keys(edits).length ? "" : "disabled"}>Save cable types</button></div>
        <div class="table-wrap" style="max-height:460px"><table class="table edit"><thead><tr><th>CABLE TYPE</th><th class="num">Wires</th><th>SIGNAL</th><th class="num">From the text (mm²)</th><th class="num">Cross-section (mm²)</th><th>Shielded</th><th>Material</th><th>Source</th></tr></thead><tbody>
        ${types.map((t, i) => { const e = edits[t.type] || {}; const sec = e.section_mm2 ?? t.section_mm2 ?? ""; return `<tr class="${t.missing && !sec ? "warnrow" : ""}"><td class="mono">${esc(t.type || "(empty)")}</td><td class="num">${t.wires}</td><td>${esc(Object.keys(t.signals).join(", "))}</td>
          <td class="num">${t.from_text ? fmt(t.from_text, 3) : "—"}</td><td class="num"><input type="text" class="num" data-cab="${i}|section_mm2" value="${esc(sec)}" placeholder="${t.from_text ? esc(t.from_text) : "missing"}" ${t.type ? "" : "disabled"}></td>
          <td class="ctr"><input type="checkbox" data-cab="${i}|shielded" ${(e.shielded ?? t.shielded ?? t.shielded_text) ? "checked" : ""} ${t.type ? "" : "disabled"}></td>
          <td><select data-cab="${i}|material" ${t.type ? "" : "disabled"}>${["Cu", "Al"].map((m) => `<option ${m === (e.material ?? t.material ?? "Cu") ? "selected" : ""}>${m}</option>`).join("")}</select></td><td>${esc(t.source || (t.from_text ? "type text" : "—"))}</td></tr>`; }).join("")}</tbody></table></div>
        <p class="hint card-body">Precedence of a wire value: the correction of that wire, then this library, then the value read from the list.</p></div>
      <div class="card"><div class="card-head"><span class="card-title">Corrections</span>${helpBtn("Values corrected in simtool, never in the imported file. A correction is kept while a new revision of the lists still has no value for it (or the same one); when the Excel brings a value, the Excel wins and the correction is discarded.")}<span class="muted">${info.corrections.length}</span></div>
        <div class="table-wrap"><table class="table"><thead><tr><th>Item</th><th>Car</th><th>Name</th><th>Field</th><th>In the list</th><th>Corrected</th><th>Date</th><th>Note</th><th></th></tr></thead><tbody>
        ${info.corrections.map((c) => `<tr><td>${esc(c.item)}</td><td>${esc(c.car)}</td><td class="mono">${esc(c.name)}</td><td>${esc(FIELD_LABEL[c.field] || c.field)}</td><td>${esc(c.now_in_list ?? "—")}</td><td><b>${esc(c.value)}</b></td><td>${esc(c.date)}</td><td>${esc(c.note || "")}</td>
          <td class="row nowrap">${schCorrectBtn(c.item, c.car, c.name, c.field, c.value, "Edit")}<button type="button" class="btn small danger" data-undo="${esc(JSON.stringify([c.item, c.car, c.name, c.field]))}">Undo</button></td></tr>`).join("") || '<tr><td colspan="9" class="muted">No corrections. Correct a value from the warnings, the network view or the wire search below.</td></tr>'}</tbody></table></div>
        ${disc.length ? `<details class="card-body"><summary>${disc.length} discarded at the last import</summary><ul>${disc.map((g) => `<li>${esc(g.car)} ${esc(g.name)} · ${esc(FIELD_LABEL[g.field] || g.field)} ${esc(g.value)}: ${esc(g.reason)}</li>`).join("")}</ul></details>` : ""}
        <div class="card-body sd-correct"><b>Correct a wire</b><input type="text" id="sdWire" placeholder="car and name, e.g. A W011" aria-label="Car and wire name">
          <select id="sdField" aria-label="Field">${["length_mm", "section_mm2", "cable_type"].map((f) => `<option value="${f}">${esc(FIELD_LABEL[f])}</option>`).join("")}</select><button type="button" class="btn small" id="sdGo">Correct…</button></div></div>`;
      box.querySelectorAll("[data-cab]").forEach((x) => x.onchange = () => {
        const [i, f] = x.dataset.cab.split("|");
        const t = types[Number(i)];
        const e = edits[t.type] || (edits[t.type] = { section_mm2: t.section_mm2 ?? t.from_text ?? "", shielded: !!(t.shielded ?? t.shielded_text), material: t.material || "Cu" });
        e[f] = f === "shielded" ? x.checked : x.value;
        $("sdSave").disabled = false;
      });
      $("sdSave").onclick = async () => {
        const r = await busy("Saving the cable types…", () => api("/api/sch/cable_types", { project: S.project, entries: Object.entries(edits).map(([type, e]) => ({ type, ...e })) }));
        if (!r) return;
        SCH().cable_types = r.cable_types;
        S.ui.schCab = {};
        schChanged();
        toast("Cable types saved");
        refresh();
      };
      box.querySelectorAll("[data-undo]").forEach((b) => b.onclick = () => { const [item, car, name, field] = JSON.parse(b.dataset.undo); schSaveCorrection(item, car, name, field, "", ""); });
      $("sdGo").onclick = () => {
        const [car, name] = $("sdWire").value.trim().split(/[\s|:]+/);
        if (!car || !name) { toast("Give the car letter and the wire name, e.g. «A W011»", true); return; }
        schCorrect("wire", car.toUpperCase(), name, $("sdField").value, "");
      };
    });
  },
});

/* ---------------------------------------------------------------- settings: classes, zones, library */
page("sch.settings", {
  render(el) {
    el.innerHTML = pageHead("Schematics: settings", "SIGNAL classes, zones, network settings and the component library") + '<div id="snBox"><p class="empty">Reading the lists…</p></div>';
    schInfo().then((info) => {
      const box = $("snBox");
      if (!box || !info) return;
      if (info.error || !info.signals) return schNoData(box, info);
      const st = SCH();
      const noEntry = info.classes.filter((c) => !c.has_entry);
      box.innerHTML = `<div class="grid-2">
          <div class="card"><div class="card-head"><span class="card-title">SIGNAL classes</span>${helpBtn("Wires are grouped by their SIGNAL code as found in the files. Only the classes marked «calculated» form the low-voltage DC network.")}</div>
            <div class="table-wrap"><table class="table edit"><thead><tr><th>Code</th><th class="num">Wires</th><th>Name</th><th>Calculated</th></tr></thead><tbody>
            ${info.signals.map((s) => `<tr><td class="mono">${esc(s.code || "—")}</td><td class="num">${s.wires}</td><td><input type="text" data-sig="${esc(s.code)}|name" value="${esc(s.name || "")}"></td><td class="ctr"><input type="checkbox" data-sig="${esc(s.code)}|calc" ${s.calc ? "checked" : ""}></td></tr>`).join("")}</tbody></table></div></div>
          <div class="card"><div class="card-head"><span class="card-title">Zones</span>${helpBtn("Zone codes without the car letter; give each one a location name (roof, underframe, cab…). Used to group the network view.")}</div>
            <div class="table-wrap" style="max-height:320px"><table class="table edit"><thead><tr><th>Zone</th><th class="num">Wire ends</th><th>Location</th></tr></thead><tbody>
            ${info.zones.map((z) => `<tr><td class="mono">${esc(z.code)}</td><td class="num">${z.wires}</td><td><input type="text" data-zone="${esc(z.code)}" value="${esc(z.name || "")}"></td></tr>`).join("")}</tbody></table></div></div>
          <div class="card"><div class="card-head"><span class="card-title">Network</span></div><div class="form">
            <label class="field"><span>Resistivity ρ <em>Ω·mm²/m</em> ${helpBtn("Copper at 20 °C: 0.0175 (aluminium cables of the cable library: 0.0282). No temperature correction.")}</span><input type="text" class="num" id="snRho" value="${esc(st.rho_ohm_mm2_per_m ?? 0.0175)}"></label>
            <label class="field"><span>Nominal voltage of the network <em>V</em> ${helpBtn("Reference of the P, Z and I loads.")}</span><input type="text" class="num" id="snUnom" value="${esc(st.U_nom_V ?? 110)}"></label>
            <p class="hint">Every contact, relay, contactor, switch and fuse is treated as closed (no states per scenario). There is no fuse or ampacity check: the current of every wire is shown for information.</p></div></div>
          <div class="card"><div class="card-head"><span class="card-title">Device classes</span>${helpBtn("Classes (TYPE) found in the device lists. A class without an entry in the component library has no internal connections: a terminal board without entry is not bridged and breaks the network. Add the missing ones in one step.")}<span class="muted">${noEntry.length ? `<b class="bad-text">${noEntry.length} without entry</b>` : "all in the library"}</span></div>
            <div class="table-wrap" style="max-height:320px"><table class="table edit"><thead><tr><th>Class</th><th class="num">Devices</th><th>Library</th><th>Internal connections</th></tr></thead><tbody>
            ${info.classes.map((c, i) => `<tr><td>${esc(c.type || "(empty)")}</td><td class="num">${c.devices}</td><td>${c.has_entry ? '<span class="tag ok">entry</span>' : '<span class="tag warn">none</span>'}</td>
              <td>${c.has_entry || !c.type ? "" : `<select data-cls="${i}"><option value="">—</option><option value="terminal">pins of the same terminal joined (terminal boards: 1A–1B)</option><option value="none">none (apparatus, connectors)</option><option value="contact">contact 1–2 (closed)</option><option value="fuse">fuse 1–2</option></select>`}</td></tr>`).join("")}</tbody></table></div>
            ${noEntry.length ? '<div class="card-body row"><span class="grow"></span><button type="button" class="btn small primary" id="snAddCls">Add the chosen classes to the library</button></div>' : ""}</div>
          <div class="card" style="grid-column:1/-1"><div class="card-head"><span class="card-title">Component library</span>${helpBtn("Internal connections of the devices: matched by part number (reference) or by device class (TYPE; case, spaces and a final plural S ignored). Kinds: bridge, fuse, contact (always closed), resistor (R_ohm). Kept on this computer.")}<span class="grow"></span><button type="button" class="btn small primary" id="snLib">Save</button></div>
            <div class="card-body"><textarea id="snLibText" rows="12" class="mono" spellcheck="false" style="width:100%">${esc(info.library || "")}</textarea></div></div>
        </div>`;
      box.querySelectorAll("[data-sig]").forEach((i) => i.onchange = () => {
        const [code, k] = i.dataset.sig.split("|");
        st.signals = st.signals || {};
        const cur = info.signals.find((s) => s.code === code) || {};
        st.signals[code] = { name: cur.name || "", calc: !!cur.calc, ...(st.signals[code] || {}), [k]: k === "calc" ? i.checked : i.value };
        schChanged(); refresh();
      });
      box.querySelectorAll("[data-zone]").forEach((i) => i.onchange = () => { st.zones = { ...(st.zones || {}), [i.dataset.zone]: i.value }; schChanged(); });
      $("snRho").onchange = (ev) => { st.rho_ohm_mm2_per_m = Number(ev.target.value.replace(",", ".")) || 0.0175; schChanged(false); };
      $("snUnom").onchange = (ev) => { st.U_nom_V = Number(ev.target.value.replace(",", ".")) || 110; schChanged(false); };
      if ($("snAddCls")) $("snAddCls").onclick = async () => {
        const entries = [...box.querySelectorAll("[data-cls]")].filter((s) => s.value).map((s) => ({ type: info.classes[Number(s.dataset.cls)].type, kind: s.value }));
        if (!entries.length) { toast("Choose the internal connections of at least one class", true); return; }
        const r = await busy("Adding to the library…", () => api("/api/sch/library/add", { entries }));
        if (r) { schChanged(); toast(`${entries.length} classes added`); refresh(); }
      };
      $("snLib").onclick = async () => {
        const r = await busy("Saving…", () => api("/api/sch/library", { text: $("snLibText").value }));
        if (r) { schChanged(); toast("Component library saved"); refresh(); }
      };
    });
  },
});

/* ---------------------------------------------------------------- sources, loads, scenarios (SCH-011, 043) */
async function schPinsOf(car, dev) {
  const k = `${car}|${dev}`;
  const c = S.ui.schPins || (S.ui.schPins = {});
  if (c[k] !== undefined) return c[k];
  try { c[k] = await api("/api/sch/device", { project: S.project, car, device: dev }); } catch (_) { c[k] = null; }
  return c[k];
}

page("sch.loads", {
  render(el) {
    const st = SCH();
    st.sources = st.sources || []; st.loads = st.loads || [];
    st.scenarios = st.scenarios && st.scenarios.length ? st.scenarios : [{ id: "nom", name: "Nominal", level: "nom", load_factor: 1 }];
    const letters = schLetters();
    const pinHelp = "The pin is the terminal of the device where a wire is connected, as written in PIN ORIG / PIN DEST of the wire list. Choose the device and the + and − pins are proposed from its wires: + on a supply (low-voltage) wire, − on the return or earth wire (pins such as -, 0V, GND, PE, M).";
    const carSel = (k, i, v) => `<select data-${k}="${i}|car" aria-label="Car">${letters.map((l) => `<option ${l === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
    const inp = (k, i, f, v, cls = "") => `<input type="text" class="${cls}" data-${k}="${i}|${f}" value="${esc(v ?? "")}">`;
    const pinSel = (k, i, f, it) => `<select data-${k}="${i}|${f}" data-pins="${esc(it.car)}|${esc(it.device || "")}" aria-label="${f === "pin_pos" ? "+ pin" : "− pin"}"><option value="${esc(it[f] || "")}">${esc(it[f] || "—")}</option></select>`;
    el.innerHTML = pageHead("Schematics: sources and loads", "Chosen by device; their + and − pins are proposed from the wire list") + `
      <datalist id="scDevs"></datalist>
      <div class="card"><div class="card-head"><span class="card-title">Sources</span>${helpBtn("Batteries and low-voltage power supply outputs. Voltage per level (minimum / nominal / maximum) and internal resistance.")}<span class="grow"></span><button type="button" class="btn small" id="ssAdd">Add source</button></div>
        <div class="table-wrap"><table class="table edit sl"><colgroup><col style="width:16%"><col style="width:6%"><col style="width:16%"><col style="width:13%"><col style="width:13%"><col span="4" style="width:8%"><col style="width:4%"></colgroup>
        <thead><tr><th>Name</th><th>Car</th><th>Device</th><th>+ pin ${helpBtn(pinHelp)}</th><th>− pin</th><th class="num">U min (V)</th><th class="num">U nom (V)</th><th class="num">U max (V)</th><th class="num">R int (mΩ)</th><th></th></tr></thead><tbody>
        ${st.sources.map((s, i) => `<tr><td>${inp("ss", i, "name", s.name)}</td><td>${carSel("ss", i, s.car)}</td><td><input type="text" list="scDevs" data-ss="${i}|device" value="${esc(s.device || "")}"></td><td>${pinSel("ss", i, "pin_pos", s)}</td><td>${pinSel("ss", i, "pin_neg", s)}</td>
          <td class="num">${inp("ss", i, "U_min_V", s.U_min_V, "num")}</td><td class="num">${inp("ss", i, "U_nom_V", s.U_nom_V, "num")}</td><td class="num">${inp("ss", i, "U_max_V", s.U_max_V, "num")}</td><td class="num">${inp("ss", i, "R_int_mohm", s.R_int_mohm, "num")}</td>
          <td><button type="button" class="btn small danger" data-ssdel="${i}" aria-label="Remove">×</button></td></tr>`).join("") || '<tr><td colspan="10" class="muted">No source: the calculation needs at least one.</td></tr>'}</tbody></table></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Loads</span>${helpBtn("Consumption at the nominal voltage of the network; P: constant power, Z: constant impedance, I: constant current. Minimum voltage for the check. A device can also be added from the network view.")}<span class="grow"></span><button type="button" class="btn small" id="slAdd">Add load</button></div>
        <div class="table-wrap"><table class="table edit sl"><colgroup><col style="width:16%"><col style="width:6%"><col style="width:16%"><col style="width:13%"><col style="width:13%"><col style="width:9%"><col style="width:9%"><col style="width:9%"><col style="width:4%"></colgroup>
        <thead><tr><th>Name</th><th>Car</th><th>Device</th><th>+ pin ${helpBtn(pinHelp)}</th><th>− pin</th><th class="num">P (W)</th><th>Type</th><th class="num">U min (V)</th><th></th></tr></thead><tbody>
        ${st.loads.map((l, i) => `<tr><td>${inp("sl", i, "name", l.name)}</td><td>${carSel("sl", i, l.car)}</td><td><input type="text" list="scDevs" data-sl="${i}|device" value="${esc(l.device || "")}"></td><td>${pinSel("sl", i, "pin_pos", l)}</td><td>${pinSel("sl", i, "pin_neg", l)}</td>
          <td class="num">${inp("sl", i, "P_W", l.P_W, "num")}</td><td><select data-sl="${i}|type" aria-label="Type">${["P", "Z", "I"].map((t) => `<option ${t === (l.type || "P") ? "selected" : ""}>${t}</option>`).join("")}</select></td><td class="num">${inp("sl", i, "U_min_V", l.U_min_V, "num")}</td>
          <td><button type="button" class="btn small danger" data-sldel="${i}" aria-label="Remove">×</button></td></tr>`).join("") || '<tr><td colspan="9" class="muted">No loads yet.</td></tr>'}</tbody></table></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Scenarios</span>${helpBtn("A scenario sets the source voltage level and a factor on every load. Every contact is closed.")}<span class="grow"></span><button type="button" class="btn small" id="scnAdd">Add scenario</button></div>
        <div class="table-wrap"><table class="table edit"><thead><tr><th>Name</th><th>Source voltage</th><th class="num">Load factor</th><th></th></tr></thead><tbody>
        ${st.scenarios.map((s, i) => `<tr><td><input type="text" data-scn="${i}|name" value="${esc(s.name)}" aria-label="Scenario name"></td><td><select data-scn="${i}|level">${LEVELS.map(([k, t]) => `<option value="${k}" ${k === s.level ? "selected" : ""}>${t}</option>`).join("")}</select></td>
          <td class="num"><input type="text" class="num" data-scn="${i}|load_factor" value="${esc(s.load_factor ?? 1)}"></td><td>${st.scenarios.length > 1 ? `<button type="button" class="btn small danger" data-scndel="${i}" aria-label="Remove">×</button>` : ""}</td></tr>`).join("")}</tbody></table></div></div>`;
    const num = (v) => (v.trim() === "" ? "" : Number(v.replace(",", ".")));
    const bindRows = (k, arr) => el.querySelectorAll(`[data-${k}]`).forEach((i) => i.onchange = async () => {
      const [n, f] = i.dataset[k].split("|");
      const it = arr[Number(n)];
      it[f] = /^(U_|R_|P_W)/.test(f) ? num(i.value) : i.value.trim();
      schChanged(f === "device" || f === "car" || f.startsWith("pin"));
      if (f === "device" || f === "car") {
        const d = it.device ? await schPinsOf(it.car, it.device) : null;
        if (d) { it.pin_pos = d.proposed.pin_pos || ""; it.pin_neg = d.proposed.pin_neg || ""; if (it.device && (!it.name || /^(Load|Battery)$/.test(it.name))) it.name = d.description || it.device; }
        else if (it.device) toast(`${it.device} has no wired pins in car ${it.car}: it cannot be a source or a load`, true);
        refresh();
      }
    });
    bindRows("ss", st.sources); bindRows("sl", st.loads);
    el.querySelectorAll("[data-ssdel]").forEach((b) => b.onclick = () => { st.sources.splice(Number(b.dataset.ssdel), 1); schChanged(); refresh(); });
    el.querySelectorAll("[data-sldel]").forEach((b) => b.onclick = () => { st.loads.splice(Number(b.dataset.sldel), 1); schChanged(); refresh(); });
    $("ssAdd").onclick = () => { st.sources.push({ id: `S${Date.now() % 100000}`, name: "Battery", car: letters[0], device: "", pin_pos: "", pin_neg: "", U_min_V: 77, U_nom_V: 110, U_max_V: 137.5, R_int_mohm: 20 }); schChanged(); refresh(); };
    $("slAdd").onclick = () => { st.loads.push({ id: `D${Date.now() % 100000}`, name: "Load", car: letters[0], device: "", pin_pos: "", pin_neg: "", P_W: 100, type: "P", U_min_V: 77 }); schChanged(); refresh(); };
    $("scnAdd").onclick = () => { st.scenarios.push({ id: `SC${Date.now() % 100000}`, name: "New scenario", level: "nom", load_factor: 1 }); schChanged(false); refresh(); };
    el.querySelectorAll("[data-scn]").forEach((i) => i.onchange = () => { const [n, f] = i.dataset.scn.split("|"); st.scenarios[Number(n)][f] = f === "load_factor" ? Number(i.value.replace(",", ".")) || 1 : i.value; schChanged(false); });
    el.querySelectorAll("[data-scndel]").forEach((b) => b.onclick = () => { st.scenarios.splice(Number(b.dataset.scndel), 1); schChanged(false); refresh(); });
    // pins of every chosen device: drop-down lists with the wire and the device at the other end
    el.querySelectorAll("[data-pins]").forEach(async (s) => {
      const [car, dev] = s.dataset.pins.split("|");
      if (!dev) { s.disabled = true; return; }
      const d = await schPinsOf(car, dev);
      if (!d || !s.isConnected) return;
      const cur = s.value;
      const known = d.pins.some((p) => p.pin === cur);
      s.innerHTML = (cur && !known ? `<option value="${esc(cur)}" selected>${esc(cur)} (not wired)</option>` : !cur ? '<option value="" selected>— choose —</option>' : "") +
        d.pins.map((p) => `<option value="${esc(p.pin)}" ${p.pin === cur ? "selected" : ""} title="${esc(p.wires.map((w) => `${w.wire}: ${w.to} · SIGNAL ${w.signal} ${w.group}`).join("; "))}">${esc(p.pin)} → ${esc(p.wires.map((w) => w.to).slice(0, 2).join(", "))} (${esc([...new Set(p.wires.map((w) => w.signal))].join(","))})</option>`).join("");
      if (cur && !known) s.classList.add("bad");
    });
    schInfo().then((info) => {
      if (info && info.devices && $("scDevs")) $("scDevs").innerHTML = info.devices.map((d) => `<option value="${esc(d.tag)}">${esc(d.car)}</option>`).join("");
      if (info && info.devices && el.isConnected) {             // REQ-SCH-045: mark devices missing from the lists
        const have = new Set(info.devices.map((d) => `${d.car}|${d.tag}`));
        for (const [k, arr] of [["ss", st.sources], ["sl", st.loads]]) arr.forEach((it, i) => {
          const inp_ = el.querySelector(`[data-${k}="${i}|device"]`);
          if (!inp_ || !it.device || have.has(`${it.car}|${it.device}`)) return;
          inp_.closest("tr").classList.add("warnrow");
          inp_.title = `${it.device} is not in the imported lists of car ${it.car}`;
        });
      }
      const errs = info && info.validation ? info.validation.filter((v) => v.level === "error" && ["source", "load", "no source"].includes(v.kind)) : [];
      if (errs.length && el.isConnected) el.querySelector(".page-head").insertAdjacentHTML("afterend", `<div class="banner error">${errs.map((e) => esc(e.detail)).join("<br>")}</div>`);
    });
  },
});

/* ---------------------------------------------------------------- results: voltage at every device, path (SCH-042) */
page("sch.results", {
  render(el) {
    const st = SCH();
    const scs = st.scenarios || [];
    const sid = S.ui.schScen || (scs[0] || {}).id;
    const c = S.cache["sch.results"];
    el.innerHTML = pageHead("Schematics: results", "Low-voltage DC network: voltage at every device; current in every wire for information",
      `<select id="srScen" aria-label="Scenario">${scs.map((s) => `<option value="${esc(s.id)}" ${s.id === sid ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select>
       <button type="button" class="btn" id="srView">Show in the network</button><button type="button" class="btn" id="srXlsx">Export Excel</button><button type="button" class="btn" id="srPdf">PDF report</button><button type="button" class="btn primary" id="srRun" title="Shortcut: Ctrl+Enter">Calculate</button>`) + staleBanner("sch.results") +
      `<div id="srOut">${c ? schResultsHtml(c.data) : '<p class="empty">Choose a scenario and calculate.</p>'}</div>`;
    const run = async () => {
      const rev = S.rev, here = S.route;
      const r = await job("Solving the network…", "/api/sch/calc", { project: S.project, scenario: S.ui.schScen || sid }, { route: here });
      if (r) {
        const prev = SCH().model;
        S.cache["sch.results"] = { data: r, stale: S.rev !== rev }; S.ui.schPath = null;
        if (r.model && (!prev || prev.hash !== r.model.hash)) { SCH().model = r.model; markDirty("x"); }   // REQ-SCH-063
        if (S.route === here) refresh();
      }
    };
    $("srRun").onclick = run;
    $("srView").onclick = () => go("sch.view");
    $("srScen").onchange = (ev) => { S.ui.schScen = ev.target.value; run(); };
    $("srPdf").onclick = async () => { const b = await job("Writing the PDF report…", "/api/sch/pdf", { project: S.project }); if (b) download(b, "schematics_report.pdf"); };
    $("srXlsx").onclick = async () => { const b = await job("Writing the Excel…", "/api/sch/export", { project: S.project }); if (b) download(b, "schematics.xlsx"); };
    el.addEventListener("click", async (ev) => {
      if (ev.target.dataset.recalc === "sch.results") return run();
      const row = ev.target.closest("[data-spath]");
      if (!row) return;
      const r = await busy("Finding the path…", () => api("/api/sch/path", { project: S.project, scenario: S.ui.schScen || sid, load: row.dataset.spath }));
      if (r) { S.ui.schPath = r; $("srPath").innerHTML = schPathHtml(r); $("srPath").scrollIntoView({ behavior: "smooth", block: "start" }); }
    });
  },
});

function schResultsHtml(r) {
  const fed = r.loads.filter((l) => l.fed);
  const mdl = r.model ? `<p class="hint">Network model: <b>${esc(r.model.name)}</b>${r.model.date ? " · " + esc(r.model.date) : ""}${r.model.lists_revision ? " · lists " + esc(r.model.lists_revision) : ""}${r.model.unconfirmed ? ` · <span class="bad-text">${r.model.unconfirmed} unconfirmed entries: results marked «unconfirmed model»</span> <a href="#" data-route="sch.model">Network model</a>` : " · every entry confirmed"}</p>` : "";
  const devs = r.devices || [];
  return `${mdl}${r.warnings.length ? `<div class="card"><div class="card-head"><span class="card-title">Warnings</span><span class="muted">${r.warnings.length}</span></div><ul class="warn-list card-body">${r.warnings.map((w) => `<li><b>${esc(w.kind)}</b> · ${esc(w.car || "")} ${esc(w.ref)}: ${esc(w.detail)}</li>`).join("")}</ul></div>` : ""}
    <div class="card"><div class="card-head primary"><span class="card-title">Loads by voltage drop</span><span class="muted">Scenario ${esc(r.scenario)} · ${r.sources.map((s) => `${esc(s.name)} ${fmt(s.U_V, 1)} V`).join(" · ")} · click a row for its path to the source</span></div>
      <div class="table-wrap"><table class="table"><thead><tr><th>Load</th><th>Car</th><th>Device</th><th>Type</th><th class="num">P (W)</th><th class="num">Voltage (V)</th><th class="num">Drop (V)</th><th class="num">Drop (%)</th><th class="num">Current (A)</th></tr></thead><tbody>
      ${r.loads.map((l) => l.fed ? `<tr class="click" data-spath="${esc(l.id)}"><td><b>${esc(l.name || l.device)}</b></td><td>${esc(l.car)}</td><td class="mono">${esc(l.device)}</td><td>${esc(l.type)}</td><td class="num">${fmt(l.P, 0)}</td><td class="num">${fmt(l.U_V, 2)}</td><td class="num">${fmt(l.drop_V, 3)}</td><td class="num">${fmt(100 * l.drop_V / (l.U_source_V || 1), 2)}</td><td class="num">${fmt(l.I_A, 2)}</td></tr>`
        : `<tr><td><b>${esc(l.name || l.device)}</b></td><td>${esc(l.car)}</td><td class="mono">${esc(l.device)}</td><td>${esc(l.type)}</td><td class="num">${fmt(l.P, 0)}</td><td colspan="4" class="bad-text">not fed: no path to a source <button type="button" class="btn small" data-reveal="${esc(JSON.stringify([l.car, l.device, null]))}">Show</button></td></tr>`).join("")}</tbody></table></div>
      ${fed.length ? "" : '<p class="hint card-body">No load is fed: check the sources and the warnings.</p>'}</div>
    <div id="srPath">${S.ui.schPath ? schPathHtml(S.ui.schPath) : ""}</div>
    <div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Voltage at every device</span>${helpBtn("Potential of the pins of every device of the calculated network against the − terminal of the source: the highest pin is the supply side, the lowest the return side. The difference is the voltage across the device.")}<span class="muted">${devs.length} devices</span></div>
      <div class="table-wrap" style="max-height:420px"><table class="table compact"><thead><tr><th>Car</th><th>Device</th><th class="num">Highest pin (V)</th><th class="num">Lowest pin (V)</th><th class="num">Across (V)</th><th></th></tr></thead><tbody>
      ${devs.slice(0, 1000).map((d) => `<tr><td>${esc(d.car)}</td><td class="mono">${esc(d.device)}</td><td class="num">${fmt(d.U_V, 2)}</td><td class="num">${fmt(d.U_low_V, 2)}</td><td class="num">${fmt(d.U_V - d.U_low_V, 2)}</td><td><button type="button" class="btn small ghost" data-reveal="${esc(JSON.stringify([d.car, d.device, null]))}">Show</button></td></tr>`).join("")}</tbody></table></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Wires by current</span><span class="muted">for information · first ${r.wires.length}</span></div>
      <div class="table-wrap" style="max-height:420px"><table class="table compact"><thead><tr><th>Wire</th><th>Car</th><th>From</th><th>To</th><th class="num">S (mm²)</th><th class="num">L (m)</th><th class="num">I (A)</th><th class="num">Drop (V)</th></tr></thead><tbody>
      ${r.wires.map((w) => `<tr><td class="mono">${esc(w.name)}</td><td>${esc(w.car || "")}</td><td class="mono">${esc(w.a.split("|").slice(1).join(":"))}</td><td class="mono">${esc(w.b.split("|").slice(1).join(":"))}</td><td class="num">${w.section ? fmt(w.section, 2) : "—"}</td><td class="num">${w.length_mm != null ? fmt(w.length_mm / 1000, 2) : "—"}</td><td class="num">${fmt(Math.abs(w.I_A), 2)}</td><td class="num">${fmt(Math.abs(w.dV_V), 3)}</td></tr>`).join("")}</tbody></table></div></div></div>`;
}

function schPathHtml(p) {
  const max = Math.max(...p.segments.map((s) => s.drop_V), 1e-9);
  const w = p.worst;
  return `<div class="card"><div class="card-head primary"><span class="card-title">Path to the source · ${esc(p.load.name || p.load.device)}</span>
      <span class="muted">${esc(p.load.car)} · ${esc(p.load.device)} · ${fmt(p.load.U_V, 2)} V · total drop ${fmt(p.total_drop_V, 3)} V from ${esc(p.load.source || "the source")}</span></div>
    ${w ? `<div class="banner">Most of the drop is in <b>${esc(w.name)}</b> (${fmt(100 * w.share, 0)} %, ${fmt(w.drop_V, 3)} V${w.section ? `, ${fmt(w.section, 2)} mm²` : ""}${w.length_mm != null ? `, ${fmt(w.length_mm / 1000, 1)} m` : ""}${w.row ? `, row ${esc(w.row)} of ${esc(w.file || "the list")}` : ""}).</div>` : ""}
    <div class="table-wrap"><table class="table"><thead><tr><th>Path</th><th>Segment</th><th>Kind</th><th>From</th><th>To</th><th class="num">Section (mm²)</th><th class="num">Length (m)</th><th class="num">Current (A)</th><th class="num">Drop (V)</th><th>Share</th><th class="num">Row</th></tr></thead><tbody>
    ${p.segments.map((s) => `<tr><td>${s.direction === "out" ? "outgoing" : "return"}</td><td class="mono"><b>${esc(s.name)}</b></td><td>${esc(s.kind)}</td><td class="mono">${esc(s.from.split("|").slice(1).join(":"))}</td><td class="mono">${esc(s.to.split("|").slice(1).join(":"))}</td>
      <td class="num">${s.section ? fmt(s.section, 2) : "—"}</td><td class="num">${s.length_mm != null ? fmt(s.length_mm / 1000, 2) : "—"}</td><td class="num">${fmt(s.I_A, 2)}</td><td class="num">${fmt(s.drop_V, 3)}</td>
      <td><span class="share"><i style="width:${(100 * s.drop_V / max).toFixed(0)}%;background:${schDropColour(s.drop_V / max)}"></i></span> ${fmt(100 * s.share, 0)} %</td><td class="num">${esc(s.row || "")}</td></tr>`).join("")}</tbody></table></div></div>`;
}
function schDropColour(x) { return x > 0.66 ? "var(--bad)" : x > 0.33 ? "#E0A100" : "var(--primary)"; }

/* ================================================================== network model (REQ-SCH-054…063, 067) */
page("sch.model", {
  render(el) {
    el.innerHTML = pageHead("Schematics: network model", "What is connected inside each device, per part number, class or single device: the file produced from the schematics and reviewed by you",
      `<button type="button" class="btn" id="nmReview">Review workbook (Excel)</button><button type="button" class="btn" id="nmExport">Export model…</button><button type="button" class="btn primary" id="nmImport">Import model…</button>`) +
      '<div class="stack" id="nmBox"><p class="empty">Reading the model…</p></div>';
    const draw = (m) => {
      const box = $("nmBox");
      if (!box || !m) return;
      S.ui.nm = m;
      const c = m.coverage, f = S.ui.nmFilter || "all", h = m.header || {};
      const rows = m.entries.filter((r) => f === "all" || (f === "check" ? r.status === "check" : r.origin === f));
      const used = SCH().model;
      box.innerHTML = `${m.stale ? `<div class="banner">The network model changed after the last calculation recorded in this project (${esc(used.name || "")}): the results are out of date. <button type="button" class="btn small" data-route="sch.results">Calculate again</button></div>` : ""}
        <div class="kpis">${kpi(esc(h.name || "—"), `Model · ${h.generated_on ? "generated " + esc(h.generated_on) : "no date"}${h.lists_revision ? " · lists " + esc(h.lists_revision) : ""}`)}
          ${kpi(String(m.entries.length), "Entries")}${kpi(String(m.unconfirmed), "Unconfirmed", m.unconfirmed ? "bad" : "ok")}
          ${c ? kpi(`${Math.round(c.share * 100)} %`, `Devices covered (${c.covered} of ${c.devices})`, c.share > 0.95 ? "ok" : "") + kpi(`${c.references_covered} / ${c.references}`, "Part numbers covered") + kpi(`${Math.round(c.wires_share * 100)} %`, "Wires covered") : ""}</div>
        ${m.validation.errors.length || m.validation.warnings.length ? `<div class="card"><div class="card-head"><span class="card-title">Checks of the model</span></div><div class="card-body">${m.validation.errors.map((x) => `<p class="bad-text">${esc(x)}</p>`).join("")}${m.validation.warnings.slice(0, 40).map((x) => `<p class="hint">${esc(x)}</p>`).join("")}</div></div>` : ""}
        ${c ? `<div class="card"><div class="card-head"><span class="card-title">Devices without internal connections</span>${helpBtn("Part numbers (or classes without part number) whose devices have two or more wired pins and no entry of the model, largest first; independent of the sources. Add them to the model file, or teach one here: the whole part number or class is taught in one step. Devices with one wired pin are never listed.")}<span class="muted">${c.undefined.length} part numbers</span></div>
          ${c.undefined.length ? `<div class="table-wrap"><table class="table"><thead><tr><th>Part number / class</th><th>Class</th><th class="num">Devices</th><th class="num">Wires</th><th>Examples</th></tr></thead><tbody>
          ${c.undefined.slice(0, 300).map((u) => `<tr><td><b>${esc(u.key)}</b></td><td>${esc(u.type || "—")}</td><td class="num">${u.devices}</td><td class="num">${u.wires}</td><td class="muted">${esc(u.tags.join(", "))}</td></tr>`).join("")}</tbody></table></div>` : '<p class="card-body good-text">Every device with two or more wired pins is covered by the model or a class rule.</p>'}
          ${c.obsolete.length ? `<div class="card-foot muted">Entries that match no device of the lists: ${esc(c.obsolete.slice(0, 30).join(", "))}${c.obsolete.length > 30 ? "…" : ""}</div>` : ""}</div>` : '<div class="banner">Import the device and wire lists to see the coverage of the model.</div>'}
        <div class="card"><div class="card-head"><span class="card-title">Entries</span>${helpBtn("Every entry of the model: what it matches (one device, a part number or a class), its role and pin pairs, where it comes from (imported file, taught in the app, company model) and its status. «check» entries come from a generated file and are not yet confirmed: results that use them are marked «unconfirmed model».")}
          <span class="grow"></span><label class="field inline"><span>Show</span><select id="nmFilter">${[["all", "all"], ["check", "unconfirmed"], ["imported", "imported"], ["taught", "taught"], ["company", "company"]].map(([v, l]) => `<option value="${v}" ${v === f ? "selected" : ""}>${l}</option>`).join("")}</select></label>
          <button type="button" class="btn small" id="nmConfirmAll" ${m.unconfirmed ? "" : "disabled"}>Confirm all</button></div>
          <div class="table-wrap"><table class="table"><thead><tr><th>Match</th><th>Role</th><th>Pin pairs / rule</th><th>Origin</th><th>Status</th><th>Note · source</th><th></th></tr></thead><tbody>
          ${rows.slice(0, 1500).map((r) => `<tr><td><b>${esc(r.match)}</b></td><td>${esc(r.role || "—")}</td><td class="mono">${esc(r.pins || "—")}</td><td>${esc(r.origin || "")}</td>
            <td>${r.status === "check" ? '<span class="tag bad">check</span>' : '<span class="tag ok">confirmed</span>'}</td><td class="muted">${esc([r.note, r.source].filter(Boolean).join(" · "))}</td>
            <td class="nowrap">${r.status === "check" ? `<button type="button" class="btn small" data-nmok="${esc(r.key)}">Confirm</button>` : ""}${r.class && r.status === "check" ? `<button type="button" class="btn small" data-nmcls="${esc(r.class)}">Confirm class</button>` : ""}
              ${r.origin !== "company" ? `<button type="button" class="btn small" data-nmedit="${esc(r.key)}">Edit</button><button type="button" class="btn small danger" data-nmdel="${esc(r.key)}" aria-label="Delete">×</button>` : ""}</td></tr>`).join("") || '<tr><td colspan="7" class="muted">No entry.</td></tr>'}</tbody></table></div></div>
        <details class="card"><summary class="card-head"><span class="card-title">Advanced: the model as text</span></summary><div class="card-body">
          <p class="hint">File ${esc(m.file)}${m.company_file ? ` · company model ${esc(m.company_file)}` : ""}. Format of REQ-SCH-056 (format, header, entries).</p>
          <textarea id="nmText" class="mono" rows="16" style="width:100%">${esc(m.text)}</textarea>
          <div class="row"><button type="button" class="btn" id="nmTextSave">Save the text</button></div></div></details>`;
      $("nmFilter").onchange = (ev) => { S.ui.nmFilter = ev.target.value; draw(S.ui.nm); };
      const after = (r) => { if (r) { schChanged(true); draw(r); } };
      $("nmConfirmAll").onclick = async () => after(await busy("Confirming…", () => api("/api/sch/model_confirm", { project: S.project })));
      box.querySelectorAll("[data-nmok]").forEach((b) => b.onclick = async () => after(await api("/api/sch/model_confirm", { project: S.project, keys: [b.dataset.nmok] })));
      box.querySelectorAll("[data-nmcls]").forEach((b) => b.onclick = async () => after(await api("/api/sch/model_confirm", { project: S.project, keys: m.entries.filter((r) => r.class === b.dataset.nmcls || r.entry.match.type === b.dataset.nmcls).map((r) => r.key) })));
      box.querySelectorAll("[data-nmdel]").forEach((b) => b.onclick = async () => { if (confirm("Delete this entry of the model?")) after(await api("/api/sch/model_entry", { project: S.project, key: b.dataset.nmdel, entry: null })); });
      box.querySelectorAll("[data-nmedit]").forEach((b) => b.onclick = async () => {
        const r = m.entries.find((x) => x.key === b.dataset.nmedit);
        const e = { ...r.entry }; delete e.origin;
        const v = await modal(`Edit ${r.match}`, `<p class="hint">The entry as YAML/JSON; saving it makes it confirmed (origin: you).</p><textarea id="nmEntry" class="mono" rows="10" style="width:100%">${esc(JSON.stringify(e, null, 1))}</textarea>`, [["cancel", "Cancel", "ghost"], ["ok", "Save", "primary"]]);
        if (v !== "ok") return;
        let ne;
        try { ne = JSON.parse(modal.values.nmEntry); } catch (err) { toast("Not valid JSON: " + err.message, true); return; }
        after(await busy("Saving…", () => api("/api/sch/model_entry", { project: S.project, key: r.key, entry: ne })));
      });
      $("nmTextSave").onclick = async () => {
        const r = await busy("Checking and saving…", () => api("/api/sch/library", { text: $("nmText").value }));
        if (r) { schChanged(true); draw(await api("/api/sch/model", { project: S.project })); toast("Network model saved"); }
      };
    };
    api("/api/sch/model", { project: S.project }).then(draw).catch((e) => { const b = $("nmBox"); if (b) b.innerHTML = `<p class="empty bad-text">${esc(e.message)}</p>`; });
    $("nmExport").onclick = async () => { const b = await api("/api/sch/model_export", {}); download(b, "network_model.yaml"); };
    $("nmReview").onclick = async () => { const b = await job("Writing the review workbook…", "/api/sch/model_review", { project: S.project }); if (b) download(b, "network_model_review.xlsx"); };
    $("nmImport").onclick = async () => {
      const file = await pickRawFile(".yaml,.yml");
      if (!file) return;
      const text = await readFile(file, false);
      const pv = await busy("Checking the model…", () => api("/api/sch/model_preview", { project: S.project, text }));
      if (!pv) return;
      const v = pv.validation, n = pv.merge.counts;
      const ans = await modal(`Import ${file.name}`, `<p><b>${esc(pv.header.name || file.name)}</b> · ${v.entries} entries${pv.header.lists_revision ? ` · lists ${esc(pv.header.lists_revision)}` : ""}</p>
        ${v.errors.length ? `<div class="banner error">${v.errors.length} errors: the file cannot be imported.<ul>${v.errors.slice(0, 20).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${v.warnings.length ? `<details><summary>${v.warnings.length} warnings (imported anyway)</summary><ul class="rev-changes">${v.warnings.slice(0, 80).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}
        <p>Against your model: <b>${n.new || 0}</b> new · <b>${n.changed || 0}</b> changed · ${n.unchanged || 0} unchanged · ${n.kept || 0} of yours not in the file.</p>
        <label class="check"><input type="checkbox" id="nmReplace"> Replace my model instead of merging (the ${n.kept || 0} entries not in the file are removed)</label>`,
        v.errors.length ? [["cancel", "Close", "primary"]] : [["cancel", "Cancel", "ghost"], ["ok", "Import", "primary"]]);
      if (ans !== "ok") return;
      const r = await busy("Importing the model…", () => api("/api/sch/model_import", { project: S.project, text, replace: !!modal.values.nmReplace }));
      if (!r) return;
      SCH().model = r.model;                           // the model the results use (REQ-SCH-063)
      schChanged(true);
      toast(`Model imported: ${r.counts.new || 0} new, ${r.counts.changed || 0} changed`);
      refresh();
    };
  },
});

/* «Pins / internal connections…» on any device (REQ-SCH-053 (3)): role, pin pairs from its wired pins, and the
   scope (this device, its part number, its class); stored in the network model as a confirmed entry. */
async function schTeachForm(car, tag, info = {}) {
  const roles = [["pass", "pass-through"], ["load", "load"], ["source", "source"], ["blackbox", "black box"], ["ignore", "ignore"]];
  const pins = (info.pins || []).filter(Boolean);
  const v = await modal(`Pins of ${car} · ${tag}`, `<p class="hint">${esc(info.type || "no class")}${info.reference ? " · " + esc(info.reference) : ""}${pins.length ? " · wired pins: " + pins.map(esc).join(", ") : ""}</p>
    <label class="field"><span>It is</span><select id="ttRole">${roles.map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select></label>
    <label class="field col"><span>Pin pairs a-b (pass-through)</span><input type="text" id="ttPairs" placeholder="${pins.length > 1 ? esc(pins[0] + "-" + pins[1]) : "e.g. 1-2, 3-4"}"></label>
    <label class="field"><span>For</span><select id="ttScope"><option value="device">this device</option><option value="reference" ${info.reference ? "" : "disabled"}>its part number</option><option value="class" ${info.type ? "" : "disabled"}>its class</option></select></label>`,
    [["cancel", "Cancel", "ghost"], ["ok", "Teach", "primary"]]);
  if (v !== "ok") return null;
  const val = modal.values;
  const pairs = String(val.ttPairs || "").split(/[,;]+/).map((t) => t.trim()).filter(Boolean).map((t) => t.split(/\s*[-↔]\s*/));
  const nr = await busy("Recomputing the network…", () => api("/api/sch/teach", { project: S.project, car, device: tag, scope: val.ttScope, role: val.ttRole, pairs }));
  if (nr) { S.cache["sch.network"] = { data: nr, stale: false, simplified: S.ui.schSimple }; schChanged(false); delete S.cache["sch.info"]; toast(`${tag}: taught`); }
  return nr;
}

/* After a new revision of the lists (Excel or wiring model): store it, refresh the linked cables, show the changes. */
async function schAfterRevision(r) {
      Object.assign(SCH(), r.schematics);
  S.ui.schFiles = [];
  schChanged();
  delete S.cache["sch.results"];
  const rev = r.schematics.revisions.slice(-1)[0];
  const n = Object.values((rev.changes || {}).counts || {}).reduce((a, b) => a + b, 0);
  toast(rev.previous ? `Revision ${rev.label} created: ${n} changes against ${rev.previous}${(rev.discarded || []).length ? `, ${rev.discarded.length} corrections discarded` : ""}` : "Revision created");
  if (S.project.architecture.links.some((l) => l.cable && l.cable.mode === "schematic")) {     // REQ-VEH-032
    try {
      const cs = await api("/api/sch/cables_sync", { project: S.project });
      for (const l of S.project.architecture.links) if (cs.cables[l.id]) l.cable = cs.cables[l.id];
      if (cs.changes.length) { markDirty("vehicle"); toast(`Linked cables: ${cs.changes.map((q) => `${q.cable} ${q.change}`).join("; ")}`, false, 9000); }
    } catch (_) { /* the cables keep their values */ }
  }
  if (rev.previous) refresh(); else go("sch.view");
}

/* Wiring model (REQ-SCH-069): checks first, then a revision of the lists and the entries into the network model. */
async function schWiringImport(text, name, label = "") {
  const pv = await busy("Checking the wiring model…", () => api("/api/sch/wiring_preview", { project: S.project, text }));
  if (!pv) return;
  const v = pv.validation, n = pv.merge.counts, missing = pv.cars.filter((c) => !pv.letters.includes(c));
  const errs = [...v.errors, ...(missing.length ? [`Cars ${missing.join(", ")} are not cars of the vehicle layout (Vehicle → Layout, schematic letter)`] : [])];
  const ans = await modal(`Import ${name}`, `<p><b>${esc(pv.header.name || name)}</b>${pv.header.generated_on ? " · " + esc(pv.header.generated_on) : ""}${pv.header.lists_revision ? " · lists " + esc(pv.header.lists_revision) : ""}</p>
    <p>Cars ${esc(pv.cars.join(", ") || "—")} · ${pv.devices} devices · ${pv.wires} wires · ${v.entries} entries of internal connections (${n.new || 0} new, ${n.changed || 0} changed against your network model).</p>
    ${errs.length ? `<div class="banner error">${errs.length} errors: the file cannot be imported.<ul>${errs.slice(0, 20).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
    ${pv.problems.length || v.warnings.length ? `<details><summary>${pv.problems.length + v.warnings.length} warnings (imported anyway)</summary><ul class="rev-changes">${[...pv.problems, ...v.warnings].slice(0, 80).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : ""}
    <label class="field"><span>Revision label</span><input type="text" id="wmLabel" value="${esc(label || pv.header.lists_revision || "")}"></label>`,
    errs.length ? [["cancel", "Close", "primary"]] : [["cancel", "Cancel", "ghost"], ["ok", "Create revision", "primary"]]);
  if (ans !== "ok") return;
  const r = await job("Creating the revision from the wiring model…", "/api/sch/wiring_import", { project: S.project, text, label: modal.values.wmLabel || "" });
  if (!r) return;
  SCH().model = r.model;
  if (r.schematics) await schAfterRevision(r); else { schChanged(true); refresh(); }
}
