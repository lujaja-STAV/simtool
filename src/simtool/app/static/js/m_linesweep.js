/* Line Harmonics Report over the whole envelope (REQ-HARM-043): key figures, every line of every operating point as an
   interactive cloud coloured by modulation range, and the worst case of every band with the point where it happens. */
"use strict";

const SW_VIEW = { off: new Set() };                    // modulation ranges hidden in the legend

function swPoint(p) { return `${fmt(p.v, 1)} km/h · ${fmt(p.e, 0)} %`; }

/** Fieldset «Operating points» of the form (high fidelity and fast methods). */
function swForm(L, ph) {
  const env = (L.scope || "envelope") === "envelope";
  const own = (L.op_input || "vehicle") === "vehicle";
  return `<fieldset><legend>Operating points ${helpBtn("Whole envelope: every speed up to the maximum, at each effort, on both sides of every change of modulation; the most critical point is then shown in detail. Single point: one speed and effort, or one motor speed and torque.")}</legend>
    ${bound("line", "scope", "Calculate", "", { options: [["envelope", "Whole envelope"], ["point", "Single point"]] })}
    ${env ? bound("line", "sweep_speeds", "Number of speeds", "", { placeholder: "32", help: "Evenly spaced up to the maximum speed; both sides of every change of modulation are added." })
        + bound("line", "sweep_efforts", "Efforts", "% of the envelope", { placeholder: "100, 50, -100, -50", help: "Shares of the traction envelope; negative: braking. Separated by commas." })
      : bound("line", "op_input", "Given by", "", { options: [["vehicle", "Vehicle speed + effort"], ["motor", "Motor speed + torque"]] })
        + (own ? bound("line", "speed_kmh", "Vehicle speed", "km/h", { placeholder: "30" }) + bound("line", "effort_pct", "Effort", "% of the envelope", { placeholder: "100", help: "Share of the traction envelope at that speed; negative: braking (share of the brake envelope)." })
          : bound("line", "n_rpm", "Motor speed", "rpm") + bound("line", "T_Nm", "Torque per motor", "N·m", { help: "Negative: braking." }))}
    ${bound("line", "U_line_V", "Line voltage", "V", { ...ph("U_line_V"), help: "Voltage at the pantograph; the DC link of each converter is lower by the DC drop of the currents." })}
    ${env ? bound("line", "C_tol_pct", "Capacitance tolerance", "%", { placeholder: "-10", help: "The envelope is calculated with the nominal input circuit and with its capacitances changed by this value; the worst of both is kept. 0: nominal only." })
      + bound("line", "L_tol_pct", "Filter inductance tolerance", "%", { placeholder: "0", help: "The same for the inductance of the line filters. 0: nominal only." }) : ""}
  </fieldset>`;
}

/** Cards of the sweep, above the detail of the most critical point. */
function swHtml(r) {
  const w = r.sweep, bad = w.points.filter((p) => p.error), fails = w.rows.filter((x) => x[6] === "Fail").length;
  const c = w.points[w.critical], cb = w.critical_band, unstable = w.points.filter((p) => p.stable === false).length;
  const ki = /^(.*), k_i = (.*)$/.exec(w.k_i || "");
  const near = cb && cb.margin_dB != null;
  let h = `<div class="kpis sw-kpis">${kpi(fmt(w.n_ok, 0), w.corners.length > 1 ? tr(`Operating points × ${w.corners.length} input circuits`) : "Operating points")}
    ${kpi(near ? `${fmt(cb.margin_dB, 1)} dB` : "—", near ? tr(`Lowest margin, at ${fmt(cb.f_c_Hz, 0)} Hz`) : "Lowest margin", near ? (cb.margin_dB >= 0 ? "ok" : "bad") : "")}
    ${kpi(w.rows.length ? `${w.rows.length - fails} / ${w.rows.length}` : "—", "Bands within the limit", w.rows.length ? (fails ? "bad" : "ok") : "")}
    ${ki ? kpi(ki[2], `${tr("Summation factor k_i")} · ${ki[1]}`) : ""}
    ${unstable ? kpi(String(unstable), "Operating points with an unstable filter", "bad") : ""}</div>`;
  if (bad.length) h += `<div class="banner">${tr(`${bad.length} operating points could not be calculated`)}<details><summary>Show them</summary><ul>${bad.slice(0, 40).map((p) => `<li><span data-notr>${swPoint(p)}</span>: ${esc(p.error)}</li>`).join("")}</ul></details></div>`;
  const used = [...new Set(w.points.filter((p) => !p.error).map((p) => p.r))].sort((a, b) => a - b);
  h += `<div class="card"><div class="card-head"><span class="card-title">Line current at every operating point</span>${helpBtn("Each dot is one line of the spectrum at one operating point, the worst of the input circuits. Pass the pointer over a dot to see where it happens; click it to open that operating point in detail. Click a name of the legend to hide or show it.")}</div>
    <div class="card-body stack"><div class="cloud-legend">${used.map((k) => `<button type="button" data-swr="${k}" class="${SW_VIEW.off.has(k) ? "off" : ""}" aria-pressed="${!SW_VIEW.off.has(k)}"><i style="background:${swColor(k)}"></i>${esc(w.ranges[k].label)}</button>`).join("")}
      ${w.limits.length ? `<span><i class="lim" style="background:var(--bad)"></i> ${tr("Limit")} <span data-notr>${esc(w.limit_id || "")}</span></span>` : ""}</div>
      <div class="cloud" id="swCloud"><canvas role="img" aria-label="Line current at every operating point against frequency"></canvas><div class="cloud-tip" hidden></div></div></div></div>`;
  if (w.rows.length) h += `<div class="card"><div class="card-head"><span class="card-title">Worst case of every band</span></div><div class="table-wrap"><table class="table">
      <thead><tr><th>Requirement</th><th class="num">Band (Hz)</th><th class="num">Limit</th><th class="num">Worst case</th><th class="num">Margin</th><th>Result</th><th class="num">Speed (km/h)</th><th class="num">Effort (%)</th><th>Modulation</th><th>Input circuit</th></tr></thead>
      <tbody>${w.rows.map((x) => `<tr><td><b data-notr>${esc(x[0])}</b></td><td class="num">${esc(x[1])}</td><td class="num">${sig(x[2])} ${esc(x[4])}</td><td class="num"><b>${sig(x[3])}</b></td><td class="num">${x[5] == null ? "—" : `${fmt(x[5], 1)} dB`}</td><td>${badge(x[6] === "Pass")}</td>
        <td class="num">${fmt(x[7], 1)}</td><td class="num">${fmt(x[8], 0)}</td><td>${esc(x[9])}</td><td>${esc(x[10])}</td></tr>`).join("")}</tbody></table></div></div>`;
  h += `<details class="card card-body"><summary>${tr(`All the operating points (${w.points.length})`)}</summary><div class="table-wrap" style="max-height:420px"><table class="table compact"><thead><tr><th class="num">Speed (km/h)</th><th class="num">Effort (%)</th><th class="num">f0 (Hz)</th><th class="num">M</th><th>Modulation</th><th class="num">Line current (A RMS)</th><th>Note</th></tr></thead><tbody>
    ${w.points.map((p) => `<tr><td class="num">${fmt(p.v, 1)}</td><td class="num">${fmt(p.e, 0)}</td>${p.error ? `<td colspan="5" class="bad-text">${esc(p.error)}</td>` : `<td class="num">${fmt(p.f1, 1)}</td><td class="num">${p.M == null ? "—" : fmt(p.M, 3)}</td><td>${esc(p.mode)}</td><td class="num">${sig(p.I)}</td><td class="muted">${esc([p.stable === false ? tr("unstable filter") : "", tr(p.note || "")].filter(Boolean).join("; "))}</td>`}</tr>`).join("")}</tbody></table></div></details>`;
  return h + `<h2 class="sw-detail">${tr("Most critical point in detail")}: <span data-notr>${c ? swPoint(c) : ""}</span></h2><p class="hint">${tr("Input circuit")}: ${esc(tr(String(w.corners[w.corner] ?? w.corner ?? "")))}</p>`;
}

function swColor(k) { const s = plotSeries(); return s[k % s.length]; }

function swTicks(lo, hi) {                            // 1-2-5 marks of a logarithmic axis
  const out = [];
  for (let d = Math.floor(Math.log10(lo)); d <= Math.ceil(Math.log10(hi)); d++) for (const m of [1, 2, 5]) { const v = m * 10 ** d; if (v >= lo * 0.999 && v <= hi * 1.001) out.push(v); }
  return out;
}

/** Draws the cloud and binds the pointer. */
function swBind(root, w, open) {
  const box = root.querySelector("#swCloud");
  if (!box) return;
  const cv = box.querySelector("canvas"), tip = box.querySelector(".cloud-tip"), css = getComputedStyle(document.documentElement);
  const good = w.points.map((p, i) => ({ p, i })).filter(({ p }) => !p.error);
  let hi = -Infinity, fLo = Infinity, fHi = 0;
  for (const { p } of good) p.f.forEach((f, k) => { if (f > 0) { fLo = Math.min(fLo, f); fHi = Math.max(fHi, f); hi = Math.max(hi, p.x[k]); } });
  if (!(fHi > 0)) return;
  hi = Math.max(hi, ...w.limits.map((l) => l.limit));
  const [y0, y1] = w.db ? [hi - 100, hi + 6] : [hi * 1e-5, hi * 2];
  fLo = Math.max(fLo, 5);
  let dots = [];
  const draw = (at) => {
    const W = box.clientWidth, H = cv.clientHeight, R = Math.max(window.devicePixelRatio || 1, 1), L = 62, T = 10, B = 40;
    if (!W) return;
    cv.width = W * R; cv.height = H * R;
    const g = cv.getContext("2d");
    g.setTransform(R, 0, 0, R, 0, 0);
    const lx = Math.log(fLo), X = (f) => L + (Math.log(f) - lx) / (Math.log(fHi) - lx) * (W - L - 12);
    const yn = w.db ? (v) => (v - y0) / (y1 - y0) : (v) => Math.log(v / y0) / Math.log(y1 / y0), Y = (v) => H - B - yn(v) * (H - B - T);
    g.font = `12px ${css.getPropertyValue("--sans") || "sans-serif"}`;
    g.fillStyle = css.getPropertyValue("--muted"); g.strokeStyle = css.getPropertyValue("--line-soft"); g.lineWidth = 1;
    const mark = (x1, a, x2, b) => { g.beginPath(); g.moveTo(x1, a); g.lineTo(x2, b); g.stroke(); };
    g.textAlign = "center";
    let xp = -99;
    for (const f of swTicks(fLo, fHi)) { const x = X(f); mark(x, T, x, H - B); if (x - xp > 34) { g.fillText(f >= 1000 ? `${f / 1000}k` : String(f), x, H - B + 16); xp = x; } }
    g.fillText(tr("Frequency (Hz)"), (W + L) / 2, H - 6);
    g.textAlign = "right";
    for (const v of w.db ? Array.from({ length: 6 }, (_, i) => Math.ceil(y0 / 20) * 20 + 20 * i).filter((q) => q <= y1) : swTicks(y0, y1).filter((q) => Math.abs(Math.log10(q) % 1) < 1e-6)) {
      mark(L, Y(v), W - 12, Y(v)); g.fillText(w.db ? String(v) : v >= 0.001 ? String(+v.toPrecision(2)) : v.toExponential(0), L - 7, Y(v) + 4);
    }
    g.save(); g.translate(13, (H - B + T) / 2); g.rotate(-Math.PI / 2); g.textAlign = "center"; g.fillText(`${tr("Line current RMS")} (${w.unit})`, 0, 0); g.restore();
    dots = [];
    g.globalAlpha = 0.55;
    for (const { p, i } of good) {
      if (SW_VIEW.off.has(p.r)) continue;
      g.fillStyle = swColor(p.r);
      p.f.forEach((f, k) => { if (!(f >= fLo) || p.x[k] < y0) return; const x = X(f), y = Y(p.x[k]); g.beginPath(); g.arc(x, y, 1.9, 0, 6.2832); g.fill(); dots.push([x, y, i, k]); });
    }
    g.globalAlpha = 1;
    g.strokeStyle = css.getPropertyValue("--bad"); g.lineWidth = 3;
    for (const l of w.limits) { const a = Math.max(l.f_c_Hz - l.bw_Hz / 2, fLo), b = Math.min(l.f_c_Hz + l.bw_Hz / 2, fHi); if (b > a) { const m = Math.max(3 - (X(b) - X(a)) / 2, 0); mark(X(a) - m, Y(l.limit), X(b) + m, Y(l.limit)); } }
    const c = w.critical_band;
    g.strokeStyle = css.getPropertyValue("--ink"); g.lineWidth = 1.6;
    if (c && c.req === w.limit_id && c.value > 0) { g.beginPath(); g.arc(X(c.f_c_Hz), Y(c.value), 8, 0, 6.2832); g.stroke(); }
    if (at) { g.beginPath(); g.arc(at[0], at[1], 5, 0, 6.2832); g.stroke(); }
  };
  const near = (ev) => {
    const q = cv.getBoundingClientRect(), z = q.width / cv.clientWidth || 1, x = (ev.clientX - q.left) / z, y = (ev.clientY - q.top) / z;
    let best = null, d = 144;
    for (const o of dots) { const e = (o[0] - x) ** 2 + (o[1] - y) ** 2; if (e < d) { d = e; best = o; } }
    return best;
  };
  let last = null;
  cv.onmousemove = (ev) => {
    const o = near(ev);
    if (o === last) return;
    last = o;
    draw(o);
    tip.hidden = !o;
    if (!o) return;
    const p = w.points[o[2]];
    tip.innerHTML = `<b data-notr>${fmt(p.f[o[3]], 1)} Hz · ${sig(p.x[o[3]])} ${esc(w.unit)}</b><br><span data-notr>${swPoint(p)} · f0 ${fmt(p.f1, 1)} Hz</span><br>${esc(p.mode)}`;
    tip.style.left = `${Math.max(0, Math.min(o[0] + 12, box.clientWidth - tip.offsetWidth - 4))}px`;
    tip.style.top = `${o[1] > 90 ? o[1] - tip.offsetHeight - 10 : o[1] + 12}px`;
  };
  cv.onmouseleave = () => { last = null; tip.hidden = true; draw(); };
  cv.onclick = (ev) => { const o = near(ev); if (o) open(w.points[o[2]]); };
  root.querySelectorAll("[data-swr]").forEach((b) => b.onclick = () => {
    const k = Number(b.dataset.swr), off = !SW_VIEW.off.has(k);
    if (off) SW_VIEW.off.add(k); else SW_VIEW.off.delete(k);
    b.classList.toggle("off", off); b.setAttribute("aria-pressed", String(!off));
    draw();
  });
  new ResizeObserver(() => draw()).observe(box);
}
