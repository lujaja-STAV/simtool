/* Vehicle pages: axle masses, modes (normal, degraded, boost) and the resulting effort curves. */
"use strict";

const vehLoads = () => S.project.vehicle.load_cases || [];
const vehModes = () => S.project.vehicle.modes || (S.project.vehicle.modes = []);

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
      const tot = Object.fromEntries(L.map((l) => [l, info.axles.reduce((s, a) => s + Number(((v.axles[a] || {}).mass_t || {})[l] || 0), 0)]));
      $("vmBody").innerHTML = `<div class="card"><div class="card-head"><span class="card-title">Masses per axle (t)</span><span class="grow"></span>
          <input type="text" id="newLoad" placeholder="e.g. AW4" aria-label="New load case" style="width:110px"><button type="button" class="btn small" id="addLoad">Add load case</button></div>
        <div class="table-wrap"><table class="table edit"><thead><tr><th>Axle</th><th>Car</th><th>Type</th>
          ${L.map((l) => `<th class="num"><span class="th-num">${esc(l)} <button type="button" class="btn small danger icon" data-lddel="${esc(l)}" aria-label="Remove ${esc(l)}" ${L.length < 2 ? "disabled" : ""}>×</button></span></th>`).join("")}
          <th class="num">Dynamic mass (t)</th><th class="fill"></th></tr></thead><tbody>
          ${info.axles.map((a) => `<tr><td class="mono"><b>${esc(a)}</b></td><td class="nowrap">${esc(carOf(a))}</td><td>${motored[a] ? `<span class="tag ok">motored · ${esc(motored[a])}</span>` : '<span class="tag">trailer</span>'}</td>
            ${L.map((l) => `<td class="num"><input type="text" data-am="${a}|${esc(l)}" value="${esc(((v.axles[a] || {}).mass_t || {})[l] ?? "")}" aria-label="Mass of axle ${esc(a)} in ${esc(l)}"></td>`).join("")}
            <td class="num"><input type="text" data-ar="${a}" value="${esc((v.axles[a] || {}).rotating_mass_t ?? 0)}" aria-label="Dynamic mass of axle ${esc(a)}"></td><td class="fill"></td></tr>`).join("")}
          <tr class="total"><td colspan="3"><b>Total</b></td>${L.map((l) => `<td class="num"><b>${fmt(tot[l], 2)}</b></td>`).join("")}<td class="num"><b>${fmt(info.axles.reduce((s, a) => s + Number((v.axles[a] || {}).rotating_mass_t || 0), 0), 2)}</b></td><td class="fill"></td></tr>
          <tr><td colspan="3" class="muted">Spread a total mass equally over all axles</td>${L.map((l) => `<td class="num"><input type="text" data-spread="${esc(l)}" placeholder="total t" aria-label="Total mass to spread in ${esc(l)}"></td>`).join("")}<td></td><td class="fill"></td></tr>
        </tbody></table></div>
        <div class="card-foot muted">The adhesion of each motored axle limits its tractive and electric brake effort; the friction brake of each bogie uses the adhesion left on its axles.</div></div>
        <div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Running resistance (Davis: A + B·v + C·v²)</span></div><div class="form">
          ${bound("veh", "davis.A_kN", "A", "kN")}${bound("veh", "davis.B_kN_per_kmh", "B", "kN/(km/h)")}${bound("veh", "davis.C_kN_per_kmh2", "C", "kN/(km/h)²")}</div></div>
        <div class="card"><div class="card-head"><span class="card-title">Default adhesion</span></div><div class="form">
          ${bound("veh", "adhesion.traction", "Traction μ", "")}${bound("veh", "adhesion.brake", "Braking μ", "")}
          <p class="hint">Used by the static requirements; each simulation case has its own adhesion.</p></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Running resistance of the towed load</span>${helpBtn("Wagons hauled by the vehicle (towed load of the simulation cases and static requirements). Constants of the load, multiplied by its weight: R = m·g·(A + B·v + C·v²), v in km/h; the same whatever the number of wagons or the tonnes. It is added to the resistance of the vehicle above.")}</div><div class="form">
          ${bound("veh", "towed_davis.A_N_per_kN", "A", "N/kN")}${bound("veh", "towed_davis.B_N_per_kN_per_kmh", "B", "N/kN per km/h")}${bound("veh", "towed_davis.C_N_per_kN_per_kmh2", "C", "N/kN per (km/h)²")}</div></div></div>`;
      const body = $("vmBody");
      body.querySelectorAll("[data-am]").forEach((inp) => inp.addEventListener("change", () => {
        const [a, l] = inp.dataset.am.split("|");
        v.axles[a].mass_t[l] = scalar(inp.value, 0) ?? 0;
        markDirty("");
        refresh();
      }));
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

/* ================================================================== modes */
page("veh.modes", {
  render(el) {
    el.innerHTML = pageHead("Modes", "Normal, degraded (failed components) and boost modes; each simulation case and static requirement uses one",
      `<button type="button" class="btn primary" id="modeAdd">Add mode</button>`) + `<div id="mdBody"><p class="empty">Loading…</p></div>`;
    $("modeAdd").onclick = () => {
      const ms = vehModes();
      let i = ms.length + 1;
      while (ms.some((m) => m.id === `mode${i}`)) i++;
      ms.push({ id: `mode${i}`, name: `Mode ${i}`, failed: [], traction_boost: false, brake_boost: false, v_max_kmh: null });
      markDirty("");
      refresh();
    };
    vehicleInfo().then((info) => {
      if (!info || !$("mdBody")) return;
      const comps = info.components;
      const byType = {};
      for (const c of comps) (byType[c.type] = byType[c.type] || []).push(c);
      const tlabel = Object.fromEntries(S.lib.architecture.map((t) => [t.type, t.label]));
      $("mdBody").innerHTML = vehModes().map((m, i) => `<div class="card"><div class="card-head">
          <input type="text" data-md="${i}|name" value="${esc(m.name)}" class="title-input" aria-label="Mode name">
          <span class="muted mono">id</span><input type="text" data-md="${i}|id" value="${esc(m.id)}" style="width:130px" aria-label="Mode id" ${i === 0 ? "disabled" : ""}>
          <span class="grow"></span><button type="button" class="btn small" data-mddup="${i}">Duplicate</button>
          <button type="button" class="btn small danger" data-mddel="${i}" ${i === 0 ? "disabled" : ""}>Delete</button></div>
        <div class="card-body mode-body"><div class="form">
          <label class="check"><input type="checkbox" data-mdc="${i}|traction_boost" ${m.traction_boost ? "checked" : ""}> Traction boost</label>
          <label class="check"><input type="checkbox" data-mdc="${i}|brake_boost" ${m.brake_boost ? "checked" : ""}> Brake boost</label>
          <label class="field"><span>Maximum speed of the mode <em>km/h</em></span><input type="text" data-md="${i}|v_max_kmh" value="${esc(m.v_max_kmh ?? "")}" placeholder="no limit"></label></div>
          <div><div class="label">Failed components</div><div>${Object.entries(byType).map(([t, cs]) => `<div class="cc-row"><span class="group label">${esc(tlabel[t] || t)}</span><span class="cc-chips">` +
            cs.map((c) => `<label class="chip-check${(m.failed || []).includes(c.id) ? " on" : ""}"><input type="checkbox" data-mdf="${i}|${esc(c.id)}" ${(m.failed || []).includes(c.id) ? "checked" : ""}>${esc(c.name)}</label>`).join("") + "</span></div>").join("")}</div></div>
        </div></div>`).join("") + '<p class="hint">What still works in a degraded mode is derived from the architecture: a motor pulls if a working pantograph reaches it, brakes regeneratively if it reaches the line and rheostatically if it reaches a working brake chopper.</p>';
      const body = $("mdBody");
      body.querySelectorAll("[data-md]").forEach((inp) => inp.addEventListener("change", () => {
        const [i, k] = inp.dataset.md.split("|");
        const m = vehModes()[Number(i)];
        if (k === "id") {
          const nv = inp.value.trim();
          if (!nv || vehModes().some((x) => x !== m && x.id === nv)) { toast("Empty or repeated id", true); inp.value = m.id; return; }
          for (const c of S.project.performance.cases || []) if (c.mode === m.id) c.mode = nv;
          for (const r of S.project.performance.requirements || []) if (r.mode === m.id) r.mode = nv;
          m.id = nv;
        } else if (k === "v_max_kmh") m.v_max_kmh = inp.value.trim() === "" ? null : Number(inp.value);
        else m[k] = inp.value;
        markDirty("perf");
      }));
      body.querySelectorAll("[data-mdc]").forEach((inp) => inp.addEventListener("change", () => {
        const [i, k] = inp.dataset.mdc.split("|");
        vehModes()[Number(i)][k] = inp.checked;
        markDirty("perf");
      }));
      body.querySelectorAll("[data-mdf]").forEach((inp) => inp.addEventListener("change", () => {
        const [i, id] = inp.dataset.mdf.split("|");
        const m = vehModes()[Number(i)];
        const f = new Set(m.failed || []);
        if (inp.checked) f.add(id); else f.delete(id);
        m.failed = [...f];
        inp.closest(".chip-check").classList.toggle("on", inp.checked);
        markDirty("perf");
      }));
      body.querySelectorAll("[data-mddup]").forEach((b) => b.onclick = () => {
        const m = clone(vehModes()[Number(b.dataset.mddup)]);
        m.id += "_copy"; m.name += " (copy)";
        vehModes().splice(Number(b.dataset.mddup) + 1, 0, m);
        markDirty("");
        refresh();
      });
      body.querySelectorAll("[data-mddel]").forEach((b) => b.onclick = () => { vehModes().splice(Number(b.dataset.mddel), 1); markDirty(""); refresh(); });
    });
  },
});

