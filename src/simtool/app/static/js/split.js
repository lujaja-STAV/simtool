/* Split view (REQ-GEN-066): a pane on the right of any page with a live, read-only view of another part of the
   project: the vehicle at a glance, the key results of the cases or the static requirements. It follows every change
   (results out of date are marked and «Run» there only simulates what changed, REQ-PERF-072). Ctrl+\ opens and closes
   it; its width is dragged from its edge; both are kept on this computer. */
"use strict";

const SPLIT_KEY = "simtool.split";
function splitPrefs() { try { return { open: false, view: "results", w: 440, ...JSON.parse(localStorage.getItem(SPLIT_KEY) || "{}") }; } catch (_) { return { open: false, view: "results", w: 440 }; } }
function splitSave(p) { try { localStorage.setItem(SPLIT_KEY, JSON.stringify(p)); } catch (_) { /* no storage */ } }

const SPLIT_VIEWS = [["vehicle", "Vehicle at a glance"], ["results", "Results of the cases"], ["static", "Static requirements"]];

function splitToggle(open) {
  const p = splitPrefs();
  p.open = open === undefined ? !p.open : !!open;
  splitSave(p);
  splitRender();
  if (typeof renderGuide === "function") renderGuide();
  window.dispatchEvent(new Event("resize"));
}

function splitVehicle() {
  const P = S.project, v = P.vehicle || {};
  const loads = v.load_cases || [];
  const axles = Object.values(v.axles || {});
  const mass = (lc) => axles.reduce((s, a) => s + Number(((a || {}).mass_t || {})[lc] || 0), 0);
  const nodes = (P.architecture || {}).nodes || [];
  const count = (t) => nodes.filter((n) => n.type === t).length;
  const first = (t, k) => { const n = nodes.find((x) => x.type === t); return n && n.params ? n.params[k] : undefined; };
  const d = v.davis || {}, ad = v.adhesion || {};
  const row = (k, val) => `<tr><td>${esc(k)}</td><td class="num mono">${val}</td></tr>`;
  return `<table class="table compact split-kv"><tbody>
      ${row("Vehicle", esc(v.name || "—"))}
      ${row("Cars · axles", `${((v.layout || {}).cars || []).length} · ${axles.length}`)}
      ${loads.map((lc) => row(`Mass ${lc}`, `${fmt(mass(lc), 2)} t`)).join("")}
      ${row("Traction motors", count("traction_motor"))}
      ${count("traction_inverter") ? row("Motor converters", `${count("traction_inverter")} × ${fmt(Number(first("traction_inverter", "P_kW") || 0), 0)} kW`) : ""}
      ${count("gearbox") ? row("Gear ratio", fmt(Number(first("gearbox", "ratio") || 0), 2)) : ""}
      ${count("wheelset") ? row("Wheel diameter", `${fmt(Number(first("wheelset", "D_wheel_mm") || 0), 0)} mm`) : ""}
      ${(v.running_resistance || {}).formula && v.running_resistance.formula !== "davis"
        ? row("Running resistance", esc(((((S.lib || {}).resistance_formulas || []).find((f) => f.id === v.running_resistance.formula)) || {}).label || v.running_resistance.formula))
        : row("Running resistance", `${fmt(Number(d.A_kN || 0), 2)} + ${fmt(Number(d.B_kN_per_kmh || 0), 4)}·v + ${fmt(Number(d.C_kN_per_kmh2 || 0), 5)}·v²`)}
      ${row("Adhesion traction / brake", `${esc(ad.traction ?? "—")} / ${esc(ad.brake ?? "—")}`)}
      ${row("Adhesion calculated on", ad.mass === "dynamic" ? "dynamic mass" : "static mass")}
    </tbody></table>
    <h4 class="split-sub">Modes</h4><table class="table compact split-kv"><tbody>${(v.modes || []).map((m) => row(m.name || m.id, m.v_max_kmh ? `${esc(m.v_max_kmh)} km/h` : "—")).join("")}</tbody></table>
    <p class="hint">Edit the vehicle on the left: this view and the out-of-date marks follow every change.</p>`;
}

function splitResults() {
  const c = S.cache["perf.results"];
  const clock = (s) => { if (s == null) return "—"; s = Math.round(s); return `${String(Math.floor(s / 3600)).padStart(2, "0")}:${String(Math.floor(s / 60) % 60).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };
  const runBtn = `<button type="button" class="btn small ${c && !c.stale ? "" : "primary"}" data-splitrun>${c ? "Run again" : "Run the cases"}</button>`;
  if (!c || !c.data) return `<div class="split-bar"><span class="muted">Not run yet in this session</span><span class="grow"></span>${runBtn}</div>`;
  return `<div class="split-bar">${c.stale ? '<span class="split-stale">Out of date: the data changed</span>' : '<span class="split-ok">Up to date</span>'}<span class="grow"></span>${runBtn}</div>
    <table class="table compact"><thead><tr><th>Case</th><th class="num">Running time</th><th class="num">Energy kWh</th><th class="num">I max A</th><th class="num">Late</th></tr></thead><tbody>
    ${(c.data.cases || []).map((x) => x.error ? `<tr><td class="mono">${esc(x.id)}</td><td colspan="4" style="color:var(--bad-ink)">${esc(x.error)}</td></tr>`
      : `<tr><td class="mono" title="${esc(x.name || "")}">${esc(x.id)}</td><td class="num mono">${clock(x.time_running_s)}</td><td class="num mono">${fmt(x.E_line_net_kWh, 1)}</td><td class="num mono">${fmt(x.I_line_max_A, 0)}</td><td class="num mono">${x.late_sections || 0}</td></tr>`).join("")}</tbody></table>`;
}

function splitStatic() {
  const c = S.cache["perf.static"];
  const reqs = (S.project.performance || {}).requirements || [];
  const T = (S.lib || {}).perf_requirement_types || {};
  const btn = `<button type="button" class="btn small ${c && !c.stale ? "" : "primary"}" data-splitstatic>Evaluate</button>`;
  if (!c || !c.data) return `<div class="split-bar"><span class="muted">Not evaluated yet</span><span class="grow"></span>${btn}</div>`;
  const by = Object.fromEntries((c.data.results || []).map((r) => [r.id, r]));
  return `<div class="split-bar">${c.stale ? '<span class="split-stale">Out of date: the data changed</span>' : '<span class="split-ok">Up to date</span>'}<span class="grow"></span>${btn}</div>
    <table class="table compact"><thead><tr><th>Id</th><th class="num">Required</th><th class="num">Value</th><th class="num">Margin</th><th>Result</th></tr></thead><tbody>
    ${reqs.map((q) => { const r = by[q.id] || {}, t = T[q.type] || {}; return `<tr><td class="mono" title="${esc(q.name || "")}">${esc(q.id)}</td><td class="num mono">${t.op === ">=" ? "≥" : "≤"} ${esc(q.limit)}</td>
      <td class="num mono">${r.value == null ? "—" : fmt(r.value, 2)} ${esc(t.unit || "")}</td><td class="num mono">${r.margin_pct == null ? "—" : (r.margin_pct > 0 ? "+" : "") + fmt(r.margin_pct, 1) + " %"}</td>
      <td>${r.error ? '<span class="pill bad">Error</span>' : r.pass ? '<span class="pill ok">Pass</span>' : r.pass === false ? '<span class="pill bad">Fail</span>' : "—"}</td></tr>`; }).join("")}</tbody></table>`;
}

function splitRender() {
  let box = $("split");
  const p = splitPrefs();
  const on = !!(p.open && S.project && S.route !== "welcome");
  document.body.classList.toggle("split-on", on);
  if (!on) { if (box) box.hidden = true; return; }
  if (!box) {
    box = document.createElement("aside");
    box.id = "split"; box.className = "split"; box.setAttribute("aria-label", "Split view");
    const shell = document.querySelector(".shell");
    if (!shell) return;
    shell.appendChild(box);
    box.addEventListener("change", (ev) => { if (ev.target.id === "splitView") { const q = splitPrefs(); q.view = ev.target.value; splitSave(q); splitRender(); } });
    box.addEventListener("click", async (ev) => {
      if (ev.target.closest("[data-splitclose]")) { splitToggle(false); return; }
      if (ev.target.closest("[data-splitrun]")) { await perfRun(); splitRender(); if (S.route === "perf.results") refresh(); return; }
      if (ev.target.closest("[data-splitstatic]")) { await perfStaticEval(true); splitRender(); }
    });
    box.addEventListener("pointerdown", (ev) => {
      if (!ev.target.closest(".split-grip")) return;
      ev.preventDefault();
      const x0 = ev.clientX, w0 = box.offsetWidth;
      const move = (e) => { const w = Math.max(320, Math.min(window.innerWidth * 0.6, w0 + (x0 - e.clientX))); box.style.width = w + "px"; };
      const up = () => { document.removeEventListener("pointermove", move); document.removeEventListener("pointerup", up);
        const q = splitPrefs(); q.w = box.offsetWidth; splitSave(q); window.dispatchEvent(new Event("resize")); };
      document.addEventListener("pointermove", move); document.addEventListener("pointerup", up);
    });
  }
  box.hidden = false;
  box.style.width = (p.w || 440) + "px";
  const body = p.view === "vehicle" ? splitVehicle() : p.view === "static" ? splitStatic() : splitResults();
  const sc = (box.querySelector(".split-body") || {}).scrollTop || 0;
  box.innerHTML = `<div class="split-grip" title="Drag to change the width" aria-hidden="true"></div>
    <div class="split-head"><select id="splitView" aria-label="What the split view shows">${SPLIT_VIEWS.map(([k, l]) => `<option value="${k}" ${k === p.view ? "selected" : ""}>${l}</option>`).join("")}</select>
      <span class="grow"></span><button type="button" class="icon-btn" data-splitclose aria-label="Close the split view" title="Close (Ctrl+\\)">×</button></div>
    <div class="split-body">${body}</div>`;
  box.querySelector(".split-body").scrollTop = sc;
}

document.addEventListener("keydown", (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && ev.key === "\\") { ev.preventDefault(); if (S.project) splitToggle(); }
});
