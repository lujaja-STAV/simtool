/* Traction motor model (REQ-VEH-046, REQ-VEH-047): «Load .simmot model» in the form of the motor component, like the traction
   battery (m_battery.js). The model (thermal network A.5, motor data and harmonic curves A.6) is copied into the component
   (params.loss_data, params.thermal_network = overrides), so the project opens on any computer without the file. */

function motData(n) { const d = (n.params || {}).loss_data; return d && d.motor ? d : null; }

function motFormHtml(n) {
  const m = motData(n), lib = (S.cache["mot.library"] || {}).data || [];
  return `<fieldset><legend>Model ${helpBtn("The motor model file (thermal network, motor data and harmonic loss curves; the format of Thermal → Appendix A) is copied into this component, so the project opens on any computer without the file. It is checked completely before anything changes; a file with any problem changes nothing. Models stay in the library of this computer and the built-in one of the application.")}</legend>
    ${m ? `<div class="kv-list"><div class="kv"><span>Name</span><b>${esc(m.model || m.source || "(no name)")}</b></div>
        <div class="kv"><span>Pulse patterns</span><b>${esc(Object.keys(m.harmonic || {}).join(", ") || "—")}</b></div>
        <div class="kv"><span>Pole pairs</span><b>${esc(String((m.motor || {}).ZP ?? "—"))}</b></div></div>`
      : '<p class="hint bad">No model loaded: the thermal validation uses the generic data until one is loaded.</p>'}
    <div class="row"><button type="button" class="btn small primary" data-mot="load">Load .simmot model</button>
      ${m ? '<button type="button" class="btn small" data-mot="export">Export…</button><button type="button" class="btn small danger" data-mot="remove">Remove</button>' : ""}</div>
    ${lib.length ? `<label class="field"><span>From the library of this computer</span><select data-mot="lib"><option value="">—</option>${lib.map((x, i) =>
      `<option value="${esc(x.name)}" ${x.error ? "disabled" : ""} ${libChosen(lib, i, m && (m.model || m.source)) ? "selected" : ""}>${esc(x.name)}${x.builtin ? " · built-in" : ""}${x.error ? " — unreadable" : ""}</option>`).join("")}</select></label>` : ""}
    <div id="motCheck"></div></fieldset>
  <fieldset><legend>Temperature limits ${helpBtn("Maximum admissible temperatures of this motor (e.g. from its insulation class), °C. Every maximum of the thermal simulations is checked against them: values above in red in the tables and the report, limits as dashed lines in the plots. Empty: no check. Shared by the identical motors.")}</legend>
    ${MOT_LIMITS.map(([k, l]) => `<label class="field"><span>${esc(l)} <em>°C</em></span><input type="text" class="num" data-motlim="${k}" value="${esc(((n.params || {}).temp_limits || {})[k] ?? "")}" placeholder="no limit"></label>`).join("")}</fieldset>`;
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
  const sel = box.querySelector('select[data-mot="lib"]');
  if (sel) sel.onchange = async () => {
    if (!sel.value) return;
    const r = await busy("Reading the model…", () => api("/api/thermal/library_get", { name: sel.value }));
    if (r) take(r);
  };
  motRefresh(n);
}

async function motLibrary() {         // true when the library had to be read (the form is drawn again with it)
  if ((S.cache["mot.library"] || {}).data) return false;
  try { S.cache["mot.library"] = { data: (await api("/api/thermal/library")).library }; } catch (_) { S.cache["mot.library"] = { data: [] }; }
  return true;
}
