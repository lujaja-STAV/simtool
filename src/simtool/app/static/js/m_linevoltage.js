/* Vehicle → Line voltage (REQ-VEH-101): what the vehicle may take from and give back to the line at each line voltage.
   Four curves in % of the reference (peak traction power at the wheel): traction, electric brake to the line, brake
   chopper and auxiliaries; thresholds of EN 50163. Also the badges of the case form and of the static requirements
   (REQ-PERF-104/105) read from the same curves. */

const LV_CURVES = ["traction", "brake", "chopper", "aux"];
const LV_LABELS = { traction: "Traction", brake: "Electric brake to the line", chopper: "Brake chopper", aux: "Auxiliaries" };
const LV_TH = ["Umin2", "Umin1", "Un", "Umax1", "Umax2"];
const LV_TH_LABELS = { Umin2: "Umin2 (V)", Umin1: "Umin1 (V)", Un: "Un nominal (V)", Umax1: "Umax1 (V)", Umax2: "Umax2 (V)" };
const LV_SIGN = { traction: 1, brake: -1, chopper: -1, aux: 1 };

function lvColors() {
  const s = plotSeries();
  return { traction: s[0] || "#0B3F75", brake: s[1] || "#00B5E2", chopper: s[3] || "#7C2855", aux: s[6] || "#7D9AAA" };
}

/* the diagram of the vehicle, created when missing */
function lvData(v = S.project.vehicle) {
  const lv = v.line_voltage && typeof v.line_voltage === "object" ? v.line_voltage : (v.line_voltage = {});
  lv.U = lv.U || {};
  lv.curves = lv.curves || {};
  for (const k of LV_CURVES) lv.curves[k] = lv.curves[k] || [];
  return lv;
}

/* valid points of a curve, sorted by voltage; the order of two points at one voltage is kept (a step) */
function lvPoints(name, v = S.project.vehicle) {
  const raw = ((((v || {}).line_voltage || {}).curves || {})[name]) || [];
  return raw.map((p, i) => [Number(p[0]), Number(p[1]), i]).filter((p) => Number.isFinite(p[0]) && p[0] > 0 && Number.isFinite(p[1]))
    .sort((a, b) => a[0] - b[0] || a[2] - b[2]).map((p) => [p[0], p[1]]);
}

/* value of a curve at U: linear between points, the nearest end outside, the higher value at a step; null = empty */
function lvAt(pts, U) {
  if (!pts.length || U === null || U === undefined || U === "" || !Number.isFinite(Number(U))) return null;
  U = Number(U);
  const same = pts.filter((p) => p[0] === U).map((p) => p[1]);
  if (same.length) return Math.max(...same);
  if (U < pts[0][0]) return pts[0][1];
  if (U > pts[pts.length - 1][0]) return pts[pts.length - 1][1];
  for (let i = 1; i < pts.length; i++) {
    const [a, pa] = pts[i - 1], [b, pb] = pts[i];
    if (a < U && U < b) return pa + (pb - pa) * (U - a) / (b - a);
  }
  return pts[pts.length - 1][1];
}

/* thresholds of the vehicle (from the server data when it is there) */
function lvThresholds() {
  const lv = (S.project.vehicle || {}).line_voltage || {};
  const base = (S.cache["veh.lv"] && S.cache["veh.lv"].U) || {};
  const out = {};
  for (const k of LV_TH) out[k] = lv.U && lv.U[k] !== undefined && lv.U[k] !== "" && lv.U[k] !== null ? Number(lv.U[k]) : base[k];
  return out;
}

function lvHasCurves(v = S.project.vehicle) { return LV_CURVES.some((k) => lvPoints(k, v).length); }

/* «Traction 69 %» badges for a line voltage; kinds: which curves (REQ-PERF-104/105) */
function lvBadges(U, kinds) {
  if (U === "" || U === null || U === undefined || !lvHasCurves()) return "";
  const col = lvColors();
  const parts = kinds.map((k) => { const p = lvAt(lvPoints(k), U); return p === null ? "" :
    `<span class="lv-badge"><i style="background:${col[k]}"></i>${esc(LV_LABELS[k])} <b>${fmt(p, 0)} %</b></span>`; }).filter(Boolean);
  return parts.length ? `<span class="lv-badges">${parts.join("")}</span>` : "";
}
const LV_CASE_KINDS = { U_traction_V: ["traction", "aux"], U_regen_V: ["brake", "chopper"] };

/* the case form follows the line voltages as they are typed */
document.addEventListener("input", (ev) => {
  const t = ev.target;
  if (!t || !t.dataset || !t.dataset.cs) return;
  const k = t.dataset.cs.split("|")[1];
  if (!LV_CASE_KINDS[k]) return;
  const lab = t.closest("label");
  const old = lab && lab.querySelector(".lv-badges");
  const html = lvBadges(t.value.trim(), LV_CASE_KINDS[k]);
  if (old) old.outerHTML = html || '<span class="lv-badges"></span>';
  else if (lab && html) lab.insertAdjacentHTML("beforeend", html);
});

/* ------------------------------------------------------------------ diagram (SVG) */
function lvAxes() {
  const th = lvThresholds();
  const us = [...Object.values(th).filter((x) => Number.isFinite(x)), ...LV_CURVES.flatMap((k) => lvPoints(k).map((p) => p[0]))];
  const lo = Math.min(...us), hi = Math.max(...us);
  const span = Math.max(hi - lo, 100);
  const step = [10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => span / s <= 14) || 1000;
  const x0 = Math.floor((lo - span * 0.12) / step) * step, x1 = Math.ceil((hi + span * 0.06) / step) * step;
  const pos = Math.max(100, ...["traction", "aux"].flatMap((k) => lvPoints(k).map((p) => p[1])));
  const neg = Math.max(0, ...["brake", "chopper"].flatMap((k) => lvPoints(k).map((p) => p[1])));
  const ys = pos + neg > 300 ? 50 : 20;
  return { x0: Math.max(0, x0), x1, step, y0: -Math.ceil((neg + 10) / ys) * ys, y1: Math.ceil((pos + 10) / ys) * ys, ys, th };
}

function lvChartSvg(w, h, ax) {
  const L = 62, R = 18, T = 34, B = 44;
  const X = (u) => L + (u - ax.x0) / (ax.x1 - ax.x0) * (w - L - R), Y = (p) => T + (ax.y1 - p) / (ax.y1 - ax.y0) * (h - T - B);
  const th = ax.th, col = lvColors(), ok = (x) => Number.isFinite(x);
  let s = `<svg class="lv-chart" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(tr("Line voltage diagram"))}">
    <rect x="0" y="0" width="${w}" height="${h}" fill="#fff"/>`;
  const band = (a, b, fill, op) => ok(a) && ok(b) && b > a ? `<rect x="${X(Math.max(a, ax.x0))}" y="${T}" width="${X(Math.min(b, ax.x1)) - X(Math.max(a, ax.x0))}" height="${h - T - B}" fill="${fill}" opacity="${op}"/>` : "";
  s += band(ax.x0, th.Umin2, "#FDECEA", 0.7) + band(th.Umin2, th.Umin1, "#FFF5DB", 0.9) + band(th.Umax1, th.Umax2, "#FFF5DB", 0.9) + band(th.Umax2, ax.x1, "#FDECEA", 0.7);
  for (let p = ax.y0; p <= ax.y1 + 1e-9; p += ax.ys) s += `<line x1="${L}" x2="${w - R}" y1="${Y(p)}" y2="${Y(p)}" stroke="${p === 0 ? "#8A94A6" : "#E3E7ED"}"/><text x="${L - 6}" y="${Y(p) + 4}" text-anchor="end" class="lv-ax">${p} %</text>`;
  for (let u = ax.x0; u <= ax.x1 + 1e-9; u += ax.step) s += `<line y1="${T}" y2="${h - B}" x1="${X(u)}" x2="${X(u)}" stroke="#EEF1F5"/><text x="${X(u)}" y="${h - B + 16}" text-anchor="middle" class="lv-ax">${u}</text>`;
  s += `<text x="${(L + w - R) / 2}" y="${h - 8}" text-anchor="middle" class="lv-title">${esc(tr("Line voltage (V)"))}</text>`;
  s += `<text transform="translate(15 ${(T + h - B) / 2}) rotate(-90)" text-anchor="middle" class="lv-title">${esc(tr("Power (% of the reference)"))}</text>`;
  const marks = {};                                                   // thresholds at one voltage share a label
  for (const k of LV_TH) if (ok(th[k])) (marks[th[k]] = marks[th[k]] || []).push(k);
  Object.entries(marks).forEach(([u, ks]) => {
    s += `<line x1="${X(u)}" x2="${X(u)}" y1="${T}" y2="${h - B}" stroke="#5B6472" stroke-dasharray="5 4"/><text x="${X(u)}" y="${T - 9}" text-anchor="middle" class="lv-title">${esc(ks.join(" = "))} ${fmt(Number(u), 0)} V</text>`;
  });
  const path = (k) => {
    const pts = lvPoints(k);
    if (!pts.length) return "";
    const ext = [[ax.x0, pts[0][1]], ...pts, [ax.x1, pts[pts.length - 1][1]]];
    const d = ext.map(([u, p], i) => `${i ? "L" : "M"}${X(u).toFixed(1)},${Y(LV_SIGN[k] * p).toFixed(1)}`).join("");
    return `<path d="${d}" fill="none" stroke="${col[k]}" stroke-width="${k === "aux" ? 2.4 : 2.8}" ${k === "aux" ? 'stroke-dasharray="7 4"' : ""} stroke-linejoin="round"/>` +
      pts.map(([u, p]) => `<circle cx="${X(u)}" cy="${Y(LV_SIGN[k] * p)}" r="3.6" fill="#fff" stroke="${col[k]}" stroke-width="2"/>`).join("");
  };
  for (const k of ["aux", "traction", "brake", "chopper"]) s += path(k);
  s += `<g class="lv-hover"></g><rect class="lv-hit" x="${L}" y="${T}" width="${w - L - R}" height="${h - T - B}" fill="transparent"/></svg>`;
  return { svg: s, X, Y, L, R, T, B, w, h };
}

function lvHover(box, geo, ax, ref) {
  const svg = box.querySelector("svg"), g = svg.querySelector(".lv-hover"), hit = svg.querySelector(".lv-hit"), col = lvColors();
  hit.addEventListener("mouseleave", () => { g.innerHTML = ""; });
  hit.addEventListener("mousemove", (ev) => {
    const r = svg.getBoundingClientRect();
    const x = (ev.clientX - r.left) * geo.w / r.width;
    let U = ax.x0 + (x - geo.L) / (geo.w - geo.L - geo.R) * (ax.x1 - ax.x0);
    U = Math.round(U / 5) * 5;
    const hx = geo.X(U), rows = LV_CURVES.map((k) => [k, lvAt(lvPoints(k), U)]).filter(([, p]) => p !== null);
    if (!rows.length) { g.innerHTML = ""; return; }
    const bw = 300, bh = 30 + rows.length * 19, bx = hx + bw + 20 > geo.w ? hx - bw - 14 : hx + 14, by = geo.T + 10;
    g.innerHTML = `<line x1="${hx}" x2="${hx}" y1="${geo.T}" y2="${geo.h - geo.B}" stroke="#161B22" stroke-width="1.2"/>` +
      rows.map(([k, p]) => `<circle cx="${hx}" cy="${geo.Y(LV_SIGN[k] * p)}" r="5" fill="${col[k]}"/>`).join("") +
      `<rect x="${bx}" y="${by}" width="${bw}" height="${bh}" rx="8" fill="#fff" stroke="#C9CFD8"/>
       <text x="${bx + 12}" y="${by + 20}" class="lv-title">${U} V</text>` +
      rows.map(([k, p], i) => `<rect x="${bx + 12}" y="${by + 30 + i * 19}" width="10" height="10" rx="2" fill="${col[k]}"/>
        <text x="${bx + 28}" y="${by + 39 + i * 19}" class="lv-tip">${esc(tr(LV_LABELS[k]))}</text>
        <text x="${bx + bw - 12}" y="${by + 39 + i * 19}" text-anchor="end" class="lv-tip mono">${fmt(p, 0)} %${k !== "aux" && ref ? ` · ${fmt(p * ref / 100, 0)} kW` : ""}</text>`).join("");
  });
}

/* checks written under the diagram (REQ-VEH-101 (5)) */
function lvChecks(ax) {
  const out = [], th = ax.th;
  const a = Number.isFinite(th.Umin2) ? th.Umin2 : ax.x0, b = Number.isFinite(th.Umax2) ? th.Umax2 : ax.x1;
  const grid = []; for (let u = a; u <= b + 1e-9; u += 1) grid.push(u);
  const T = lvPoints("traction"), Br = lvPoints("brake"), Ch = lvPoints("chopper");
  if (!lvHasCurves()) return [["info", "No curves yet: the vehicle takes and gives the same power at every line voltage. Start from the typical diagram or type the points."]];
  if (T.length) {
    const full = grid.filter((u) => lvAt(T, u) >= 99.95);
    if (full.length) out.push(["ok", fmtT("Full traction from {} to {} V", fmt(full[0], 0), fmt(full[full.length - 1], 0))]);
    const low = grid.filter((u) => lvAt(T, u) > 0 && lvAt(T, u) < 80);
    if (low.length) out.push(["warn", fmtT("Traction under 80 % from {} to {} V", fmt(low[0], 0), fmt(low[low.length - 1], 0))]);
    const none = grid.filter((u) => lvAt(T, u) <= 0);
    if (none.length) out.push(["bad", fmtT("No traction at {} V", lvRanges(none))]);
  } else out.push(["info", "Traction: no curve, not limited by the line voltage"]);
  if (Br.length && Ch.length) {
    const sh = grid.filter((u) => lvAt(Ch, u) > 0 && lvAt(Br, u) < Math.max(...Br.map((p) => p[1])));
    if (sh.length) out.push(["warn", fmtT("{} V: the brake moves from the line to the chopper", lvRanges(sh))]);
  }
  if (Br.length || Ch.length) {
    const none = grid.filter((u) => (Br.length ? lvAt(Br, u) : 1) <= 0 && (Ch.length ? lvAt(Ch, u) : 0) <= 0);
    if (none.length) out.push(["bad", fmtT("No electric brake at {} V", lvRanges(none))]);
  }
  return out;
}
function lvRanges(us) {                        // [500, 501, … 520, 900, …] → «500–520, 900–950»
  const r = [];
  let s = us[0], p = us[0];
  for (const u of us.slice(1).concat([Infinity])) {
    if (u - p > 1.5) { r.push(s === p ? fmt(s, 0) : `${fmt(s, 0)}–${fmt(p, 0)}`); s = u; }
    p = u;
  }
  return r.join(", ");
}
function fmtT(tpl, ...a) { let i = 0; return tr(tpl).replace(/\{\}/g, () => a[i++]); }

/* ------------------------------------------------------------------ page */
page("veh.linevoltage", {
  render(el) {
    el.innerHTML = pageHead("Line voltage", "What the vehicle may take from and give back to the line at each line voltage: traction, electric brake, brake chopper and auxiliaries") +
      '<div id="lvBody"><p class="empty">Loading…</p></div>';
    lvLoad();
  },
});

async function lvLoad() {
  try {
    S.cache["veh.lv"] = await api("/api/vehicle/line_voltage", { project: S.project });
  } catch (e) { S.cache["veh.lv"] = { errors: [e.message], systems: {}, U: {} }; }
  lvRender();
}

function lvRender() {
  const body = $("lvBody");
  if (!body) return;
  const v = S.project.vehicle, lv = lvData(v), info = S.cache["veh.lv"] || {};
  const th = lvThresholds(), ax = lvAxes();
  const manual = lv.reference_kW !== undefined && lv.reference_kW !== null && lv.reference_kW !== "";
  const ref = manual ? Number(lv.reference_kW) : info.P_calc_kW;
  const cur = S.ui.lvCurve || "traction";
  const col = lvColors();
  const systems = Object.keys(info.systems || {});
  const sysVal = lv.system && (systems.includes(lv.system) || lv.system === "other") ? lv.system : "";
  const thField = (k) => `<label class="lv-th"><span>${esc(LV_TH_LABELS[k])}</span><input type="text" class="num" data-lvu="${k}" value="${esc(lv.U[k] ?? "")}" placeholder="${esc(th[k] ?? "")}"></label>`;
  const raw = lv.curves[cur];
  const withEffort = cur === "traction" && raw.some((p) => p.length > 2 && p[2] !== "" && p[2] !== null);
  const head = { traction: "Traction power (%)", brake: "Brake power to the line (%)", chopper: "Chopper power (%)", aux: "Auxiliary power (%)" }[cur];
  const rows = raw.map((p, i) => `<tr><td class="num"><input type="text" class="num" data-lvp="${i}|0" value="${esc(p[0] ?? "")}" aria-label="${esc(tr("Line voltage (V)"))} ${i + 1}"></td>
      <td class="num"><input type="text" class="num" data-lvp="${i}|1" value="${esc(p[1] ?? "")}" aria-label="${esc(tr(head))} ${i + 1}"></td>
      ${withEffort ? `<td class="num"><input type="text" class="num" data-lvp="${i}|2" value="${esc(p[2] ?? "")}"></td>` : ""}
      <td class="num mono muted">${cur !== "aux" && ref && Number.isFinite(Number(p[1])) ? fmt(Number(p[1]) * ref / 100, 0) : ""}</td>
      <td><button type="button" class="btn small ghost danger" data-lvdel="${i}" aria-label="Delete point ${i + 1}" title="Delete point">×</button></td></tr>`).join("");
  const chartW = Math.max(640, Math.min(1180, (($("page") || {}).clientWidth || 1200) - 420));
  const geo = lvChartSvg(chartW, 420, ax);
  const errs = (info.errors || []).concat(lvLocalErrors());
  body.innerHTML = `<div class="lv-grid">
    <div class="lv-side">
      <div class="card"><div class="card-head"><span class="card-title">Line voltages</span>${helpBtn("Thresholds of the supply system as in EN 50163: Un nominal, Umin1/Umax1 the lowest and highest permanent voltages, Umin2/Umax2 the lowest and highest non-permanent ones. Choosing a system fills them; change them if the specification asks for other values. They are drawn on the diagram and offered as voltages in Static requirements.")}</div><div class="card-body">
        <label class="lv-th lv-sys"><span>Supply system (EN 50163)</span><select id="lvSys"><option value="" ${sysVal ? "" : "selected"}>${esc(tr("Nearest to the pantograph"))}</option>${systems.map((s) => `<option value="${esc(s)}" ${s === sysVal ? "selected" : ""}>${esc(s)}</option>`).join("")}<option value="other" ${sysVal === "other" ? "selected" : ""}>${esc(tr("Other"))}</option></select></label>
        ${LV_TH.map(thField).join("")}
        <p class="hint">Empty fields take the value of the standard (shown in grey).</p></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Reference (100 %)</span><span class="tag">${manual ? esc(tr("entered")) : esc(tr("calculated"))}</span>${helpBtn("All the curves are in % of this power. Calculated: the peak traction power at the wheel of every traction motor of the vehicle (motor curves, inverter ratings, no adhesion limit). Enter it by hand when the specification gives another reference.")}</div><div class="card-body">
        <div class="lv-ref mono">${ref ? fmt(ref, 0) + " kW" : "—"}</div>
        <p class="muted">${manual ? esc(tr("Entered by hand.")) : info.P_calc_kW ? esc(fmtT("Peak traction power at the wheel of the vehicle, from the motor curves ({} motors).", info.n_motors)) : esc(tr("The motors of the architecture are needed to calculate it."))}</p>
        <div class="lv-check"><input type="checkbox" id="lvManual" ${manual ? "checked" : ""}><label for="lvManual">Enter it by hand</label></div>
        ${manual ? `<label class="lv-th"><span>Reference (kW)</span><input type="text" class="num" id="lvRefKw" value="${esc(lv.reference_kW)}"></label>` : ""}</div></div>
      <div class="card"><div class="card-head"><span class="card-title">Start from</span></div><div class="card-body lv-start">
        <button type="button" class="btn small" id="lvTypical" title="${esc(tr("Replaces the four curves with a typical diagram for the line voltages above"))}">Typical diagram for these voltages</button>
        <button type="button" class="btn small" id="lvPasteBtn">Paste from Excel (U, %)</button>
        <div id="lvPaste" hidden><textarea rows="5" class="ui" id="lvPasteText" placeholder="500\t25\n625\t80\n750\t100"></textarea>
          <p class="row"><button type="button" class="btn small primary" id="lvPasteGo">${esc(fmtT("Replace the points of «{}»", tr(LV_LABELS[cur])))}</button><button type="button" class="btn small ghost" id="lvPasteNo">Cancel</button></p></div>
      </div></div>
    </div>
    <div class="lv-main">
      <div class="card"><div class="card-head"><span class="card-title">Line voltage diagram</span><span class="grow"></span><button type="button" class="btn small ghost" id="lvCopy">Copy image</button></div><div class="card-body">
        <div class="lv-legend">${LV_CURVES.map((k) => `<span><i style="border-top:3px ${k === "aux" ? "dashed" : "solid"} ${col[k]}"></i>${esc(tr(LV_LABELS[k]))}${lvPoints(k).length ? "" : ` <em class="muted">(${esc(tr("no curve"))})</em>`}</span>`).join("")}</div>
        <div id="lvChart">${geo.svg}</div>
        ${errs.length ? errs.map((e) => `<p class="hint bad">${esc(e)}</p>`).join("") : ""}
        <div class="lv-checks">${lvChecks(ax).map(([k, t]) => `<span class="tag ${k === "info" ? "" : k}">${k === "ok" ? "✓ " : ""}${esc(tr(t))}</span>`).join("")}</div>
      </div></div>
      <div class="card"><div class="card-head"><span class="card-title">Points of the curves</span>${helpBtn("Traction and electric brake are powers at the wheel, chopper and auxiliaries electrical powers, all in % of the reference. Between points the value is linear; outside the first and last point the value of the end is kept, so put a point at 0 % to cut. Two points at the same voltage make a step; at that voltage the higher value applies. An empty curve does not limit anything. Traction: the maximum traction power of the motors. Electric brake to the line: what the line can take back; the rest goes to the chopper, then to the friction brake. Auxiliaries: share of the auxiliary power still fed.")}</div><div class="card-body">
        <nav class="tabs-pill lv-tabs">${LV_CURVES.map((k) => `<button type="button" data-lvtab="${k}" class="${k === cur ? "on" : ""}"><i style="background:${col[k]}"></i>${esc(tr(LV_LABELS[k]))}</button>`).join("")}</nav>
        ${raw.length ? `<div class="table-wrap"><table class="table edit lv-pts"><thead><tr><th class="num">Line voltage (V)</th><th class="num">${esc(tr(head))}</th>${withEffort ? `<th class="num">Effort factor (p.u.)</th>` : ""}<th class="num">${cur === "aux" ? "" : "= kW"}</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
          : `<p class="empty">${esc(tr("No points: this curve does not limit anything."))}</p>`}
        <p class="row lv-add"><button type="button" class="btn small" id="lvAdd">Add point</button><span class="muted">Two points at the same voltage make a step.</span></p>
      </div></div>
    </div></div>`;
  lvHover($("lvChart"), geo, ax, ref);
  lvBind(lv, th, info);
}

function lvLocalErrors() {
  const out = [];
  const lv = (S.project.vehicle || {}).line_voltage || {};
  for (const k of LV_CURVES) {
    const raw = ((lv.curves || {})[k]) || [];
    raw.forEach((p, i) => {
      const u = Number(p[0]), q = Number(p[1]);
      if ((p[0] === "" || p[0] === null) && (p[1] === "" || p[1] === null)) return;
      if (!Number.isFinite(u) || u <= 0) out.push(fmtT("{}, row {}: the voltage must be above 0 V", tr(LV_LABELS[k]), i + 1));
      else if (!Number.isFinite(q) || q < 0 || q > 400) out.push(fmtT("{}, row {}: the % must be between 0 and 400", tr(LV_LABELS[k]), i + 1));
    });
  }
  return out;
}

function lvChanged(what) {
  markDirty("");
  S.cache["veh.lv"] && lvRender();
  if (what === "ref" || what === "sys") lvLoad();
}

function lvBind(lv, th, info) {
  const body = $("lvBody");
  $("lvSys").onchange = (ev) => {
    const s = ev.target.value;
    histNext("choose the supply system");
    lv.system = s || null;
    if (s && s !== "other" && info.systems[s]) for (const k of LV_TH) lv.U[k] = info.systems[s][k];
    if (!s) lv.U = {};
    lvChanged("sys");
  };
  body.querySelectorAll("[data-lvu]").forEach((inp) => inp.addEventListener("change", () => {
    histNext("edit the line voltages");
    const x = scalar(inp.value.trim().replace(",", "."), "");
    if (x === "" || x === undefined) delete lv.U[inp.dataset.lvu]; else lv.U[inp.dataset.lvu] = x;
    if (lv.system && lv.system !== "other") lv.system = "other";
    lvChanged("sys");
  }));
  $("lvManual").onchange = (ev) => {
    histNext("reference of the line voltage diagram");
    if (ev.target.checked) lv.reference_kW = Math.round(info.P_calc_kW || 1000); else delete lv.reference_kW;
    lvChanged("ref");
  };
  const rk = $("lvRefKw");
  if (rk) rk.onchange = () => { histNext("reference of the line voltage diagram"); lv.reference_kW = scalar(rk.value.trim().replace(",", "."), lv.reference_kW); lvChanged("ref"); };
  $("lvTypical").onclick = () => {
    if (!info.typical) return;
    const t = JSON.parse(JSON.stringify(info.typical));
    histNext("typical line voltage diagram");
    lv.curves = t;
    lvChanged();
    toast(tr("Typical diagram filled in. Adjust the points to the specification."), "ok");
  };
  $("lvPasteBtn").onclick = () => { $("lvPaste").hidden = false; $("lvPasteText").focus(); };
  $("lvPasteNo").onclick = () => { $("lvPaste").hidden = true; };
  $("lvPasteGo").onclick = () => {
    const cur = S.ui.lvCurve || "traction";
    const pts = $("lvPasteText").value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
      .map((l) => l.split(/[\t;]+|\s{2,}|,(?=\s*\d)/).map((x) => Number(String(x).trim().replace(",", ".").replace("%", ""))))
      .filter((r) => r.length >= 2 && Number.isFinite(r[0]) && Number.isFinite(r[1])).map((r) => [r[0], r[1]]);
    if (!pts.length) { toast(tr("No pairs of numbers found: paste two columns, voltage and %."), "warn"); return; }
    histNext("paste line voltage points");
    lv.curves[cur] = pts;
    lvChanged();
    toast(fmtT("{} points pasted into «{}»", pts.length, tr(LV_LABELS[cur])), "ok");
  };
  $("lvCopy").onclick = () => copyImage(lvPng(), tr("Line voltage diagram"));
  body.querySelectorAll("[data-lvtab]").forEach((b) => b.onclick = () => { S.ui.lvCurve = b.dataset.lvtab; lvRender(); });
  body.querySelectorAll("[data-lvp]").forEach((inp) => inp.addEventListener("change", () => {
    const [i, j] = inp.dataset.lvp.split("|").map(Number);
    const p = lv.curves[S.ui.lvCurve || "traction"][i];
    if (!p) return;
    histNext("edit the line voltage diagram");
    const x = scalar(inp.value.trim().replace(",", "."), p[j]);
    p[j] = x === undefined ? "" : x;
    lvChanged();
  }));
  body.querySelectorAll("[data-lvdel]").forEach((b) => b.onclick = () => {
    histNext("delete a point of the line voltage diagram");
    lv.curves[S.ui.lvCurve || "traction"].splice(Number(b.dataset.lvdel), 1);
    lvChanged();
  });
  $("lvAdd").onclick = () => {
    const c = lv.curves[S.ui.lvCurve || "traction"], last = c[c.length - 1];
    histNext("add a point to the line voltage diagram");
    c.push(last ? [Number(last[0]) + 50, last[1]] : [th.Un || 750, 100]);
    lvChanged();
  };
}

/* the diagram as a PNG (2×) for «Copy image» */
function lvPng() {
  return new Promise((resolve) => {
    const svg = $("lvChart").querySelector("svg").cloneNode(true);
    svg.querySelector(".lv-hover").innerHTML = "";
    svg.querySelectorAll("text").forEach((t) => t.setAttribute("style", `font:${t.classList.contains("lv-title") ? "600 " : ""}12px 'IBM Plex Sans',sans-serif;fill:#161B22`));
    const w = Number(svg.getAttribute("width")), h = Number(svg.getAttribute("height"));
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      c.width = w * 2; c.height = h * 2;
      const g = c.getContext("2d");
      g.scale(2, 2); g.fillStyle = "#fff"; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0);
      c.toBlob(resolve, "image/png");
    };
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(svg));
  });
}

/* thresholds and reference for pages other than Vehicle → Line voltage */
async function lvEnsure(then) {
  if (S.cache["veh.lv"] && S.cache["veh.lv"].rev === S.rev) return;
  try { S.cache["veh.lv"] = { ...(await api("/api/vehicle/line_voltage", { project: S.project })), rev: S.rev }; } catch (e) { return; }
  if (then) then();
}
