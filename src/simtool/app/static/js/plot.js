/* Interactive plots (REQ-PERF-024): dependency-free SVG plotter with the plot style «C» of the reports
   (box, ticks inside, soft grid, theme palette, legend inside, logo watermark in the centre).
   Drag: zoom to the box · Shift + drag: pan · wheel: zoom the X axis · double click or «Reset»: whole range ·
   hover: values of every series at the cursor. «SVG» and «PNG» download what is on screen. */

const IP = {};          // id → plot state

function plotSeries() { return (S.theme && S.theme.series && S.theme.series.length ? S.theme.series : S.defaultSeries) || ["#0B3F75", "#D95319", "#7A9A22", "#6B7785"]; }

let LOGO_DATA = null;   // the company logo as data URI, so that downloaded SVG files carry it
async function logoData() {
  if (!S.hasLogo) return null;
  if (LOGO_DATA && LOGO_DATA.v === S.logoV) return LOGO_DATA;
  try {
    const b = await (await fetch(`/branding/logo?v=${S.logoV || 0}`)).blob();
    const url = await new Promise((res) => { const r = new FileReader(); r.onload = () => res(r.result); r.readAsDataURL(b); });
    const img = new Image();
    await new Promise((res) => { img.onload = res; img.onerror = res; img.src = url; });
    LOGO_DATA = { v: S.logoV, url, w: img.naturalWidth || 4, h: img.naturalHeight || 1 };
  } catch (_) { LOGO_DATA = null; }
  return LOGO_DATA;
}

function niceTicks(lo, hi, n = 6) {
  if (!(hi > lo)) { hi = lo + 1; lo -= 1; }
  const raw = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((k) => k * mag).find((s) => s >= raw) || 10 * mag;
  const out = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-9; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : v);
  return { ticks: out, step };
}
const tickFmt = (v, step) => { const d = Math.max(0, -Math.floor(Math.log10(step) + 1e-9)); return Number(v).toLocaleString("en-US", { minimumFractionDigits: Math.min(d, 6), maximumFractionDigits: Math.min(d, 6) }); };

function extent(arrs, from = null, to = null, xs = null) {
  let lo = Infinity, hi = -Infinity;
  arrs.forEach((a, k) => a.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) return;
    if (xs && from != null && (xs[k][i] < from || xs[k][i] > to)) return;
    if (v < lo) lo = v; if (v > hi) hi = v;
  }));
  return lo === Infinity ? [0, 1] : [lo, hi];
}

/* spec: {id, series: [{name, x, y, color?, dash?, width?, dots?}], xlabel, ylabel, height?, zeroY?} (dots: scatter) */
function iplotHtml(spec) {
  IP[spec.id] = { spec, view: null };
  return `<div class="iplot" id="ip_${esc(spec.id)}"><div class="iplot-bar"><span class="muted small">Drag to zoom · Shift+drag to pan · wheel zooms X · double click resets</span>
    <span class="dl"><button type="button" class="btn small" data-ipreset="${esc(spec.id)}">Reset</button><button type="button" class="btn small" data-ipsvg="${esc(spec.id)}">SVG</button><button type="button" class="btn small" data-ippng="${esc(spec.id)}">PNG</button><button type="button" class="btn small" data-ipcopy="${esc(spec.id)}" title="Copy the plot as it is on screen, to paste into Word or PowerPoint">Copy</button></span></div>
    <div class="iplot-area"></div><div class="iplot-tip" hidden></div></div>`;
}

function iplotFullView(spec) {
  const [x0, x1] = extent(spec.series.map((s) => s.x));
  let [y0, y1] = extent(spec.series.map((s) => s.y));
  if (spec.zeroY && y0 > 0) y0 = 0;
  const pad = (y1 - y0 || 1) * 0.06;
  return { x0, x1, y0: y0 - (spec.zeroY && y0 === 0 ? 0 : pad), y1: y1 + pad };
}

function iplotSvg(id, W, H, forExport = false) {
  const st = IP[id], spec = st.spec, v = st.view || (st.view = iplotFullView(spec));
  const pal = plotSeries();
  const L = 64, R = 16, T = 14, B = 46, pw = W - L - R, ph = H - T - B;
  const sx = (x) => L + (x - v.x0) / (v.x1 - v.x0) * pw, sy = (y) => T + (1 - (y - v.y0) / (v.y1 - v.y0)) * ph;
  st.geom = { L, R, T, B, pw, ph, W, H };
  const xt = niceTicks(v.x0, v.x1, Math.max(3, Math.round(pw / 110))), yt = niceTicks(v.y0, v.y1, Math.max(3, Math.round(ph / 55)));
  const ff = "IBM Plex Sans, DejaVu Sans, Arial, sans-serif";
  let g = `<rect x="0" y="0" width="${W}" height="${H}" fill="#fff"/>`;
  g += `<g stroke="#E3E6EA" stroke-width="1">${xt.ticks.map((x) => `<line x1="${sx(x).toFixed(1)}" x2="${sx(x).toFixed(1)}" y1="${T}" y2="${T + ph}"/>`).join("")}${yt.ticks.map((y) => `<line y1="${sy(y).toFixed(1)}" y2="${sy(y).toFixed(1)}" x1="${L}" x2="${L + pw}"/>`).join("")}</g>`;
  const lg = LOGO_DATA;
  if (lg) {
    const k = Math.min(pw * 0.42 / lg.w, ph * 0.34 / lg.h);
    g += `<image href="${lg.url}" x="${(L + pw / 2 - lg.w * k / 2).toFixed(1)}" y="${(T + ph / 2 - lg.h * k / 2).toFixed(1)}" width="${(lg.w * k).toFixed(1)}" height="${(lg.h * k).toFixed(1)}" opacity="0.10" preserveAspectRatio="xMidYMid meet"/>`;
  }
  g += `<clipPath id="cp_${id}"><rect x="${L}" y="${T}" width="${pw}" height="${ph}"/></clipPath><g clip-path="url(#cp_${id})" fill="none" stroke-linejoin="round">`;
  spec.series.forEach((s, k) => {
    const col = s.color || pal[k % pal.length];
    if (s.dots) {                                    // scatter: one small square per pixel with a point (REQ-PERF-095)
      const seen = new Set();
      let d = "";
      for (let i = 0; i < s.x.length; i++) {
        const xv = s.x[i], yv = s.y[i];
        if (xv == null || yv == null || !Number.isFinite(xv) || !Number.isFinite(yv) || xv < v.x0 || xv > v.x1 || yv < v.y0 || yv > v.y1) continue;
        const px = Math.round(sx(xv)), py = Math.round(sy(yv)), key = px * 10000 + py;
        if (seen.has(key)) continue;
        seen.add(key);
        d += `M${px - 1.2},${py - 1.2}h2.4v2.4h-2.4z`;
      }
      g += `<path d="${d}" fill="${col}" fill-opacity="0.75" stroke="none"/>`;
      return;
    }
    // thin to about two points per pixel column (min and max of each column keep the peaks)
    let d = "", lastCol = null, mn = null, mx = null, pen = false;
    const flush = () => { if (lastCol == null) return; d += `${pen ? "L" : "M"}${lastCol},${mn.toFixed(1)}L${lastCol},${mx.toFixed(1)}`; pen = true; };
    for (let i = 0; i < s.x.length; i++) {
      const xv = s.x[i], yv = s.y[i];
      if (yv == null || !Number.isFinite(yv)) { flush(); lastCol = null; pen = false; continue; }
      if (xv < v.x0 - (v.x1 - v.x0) * 0.02 || xv > v.x1 + (v.x1 - v.x0) * 0.02) { flush(); lastCol = null; pen = pen && false; continue; }
      const c = Math.round(sx(xv) * 2) / 2, y = sy(yv);
      if (c !== lastCol) { flush(); lastCol = c; mn = y; mx = y; } else { mn = Math.min(mn, y); mx = Math.max(mx, y); }
    }
    flush();
    g += `<path d="${d}" stroke="${col}" stroke-width="${s.width || 1.6}" ${s.dash ? `stroke-dasharray="${s.dash}"` : ""}/>`;
  });
  g += "</g>";
  // box with ticks inside (MATLAB look)
  g += `<rect x="${L}" y="${T}" width="${pw}" height="${ph}" fill="none" stroke="#2B2F36" stroke-width="0.9"/>`;
  g += `<g stroke="#2B2F36" stroke-width="0.9">${xt.ticks.map((x) => `<line x1="${sx(x).toFixed(1)}" x2="${sx(x).toFixed(1)}" y1="${T + ph}" y2="${T + ph - 5}"/><line x1="${sx(x).toFixed(1)}" x2="${sx(x).toFixed(1)}" y1="${T}" y2="${T + 5}"/>`).join("")}
    ${yt.ticks.map((y) => `<line y1="${sy(y).toFixed(1)}" y2="${sy(y).toFixed(1)}" x1="${L}" x2="${L + 5}"/><line y1="${sy(y).toFixed(1)}" y2="${sy(y).toFixed(1)}" x1="${L + pw}" x2="${L + pw - 5}"/>`).join("")}</g>`;
  g += `<g font-family="${ff}" font-size="11" fill="#444C56">${xt.ticks.map((x) => `<text x="${sx(x).toFixed(1)}" y="${T + ph + 16}" text-anchor="middle">${tickFmt(x, xt.step)}</text>`).join("")}
    ${yt.ticks.map((y) => `<text x="${L - 6}" y="${(sy(y) + 4).toFixed(1)}" text-anchor="end">${tickFmt(y, yt.step)}</text>`).join("")}
    <text x="${L + pw / 2}" y="${H - 8}" text-anchor="middle" font-size="12">${esc(spec.xlabel)}</text>
    <text transform="translate(14 ${T + ph / 2}) rotate(-90)" text-anchor="middle" font-size="12">${esc(spec.ylabel)}</text></g>`;
  // legend inside, top right
  if (spec.series.length > 1 || spec.legend) {
    const items = spec.series.map((s, k) => ({ name: s.name, col: s.color || pal[k % pal.length], dash: s.dash }));
    const lw = Math.max(...items.map((i) => i.name.length)) * 6.4 + 40, lh = items.length * 17 + 8;
    const lx = L + pw - lw - 8, ly = T + 8;
    g += `<g font-family="${ff}" font-size="11" fill="#161B22"><rect x="${lx}" y="${ly}" width="${lw}" height="${lh}" fill="#fff" fill-opacity="0.92" stroke="#C9CFD8"/>
      ${items.map((it, k) => `<line x1="${lx + 8}" x2="${lx + 30}" y1="${ly + 13 + k * 17}" y2="${ly + 13 + k * 17}" stroke="${it.col}" stroke-width="2" ${it.dash ? `stroke-dasharray="${it.dash}"` : ""}/><text x="${lx + 36}" y="${ly + 17 + k * 17}">${esc(it.name)}</text>`).join("")}</g>`;
  }
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${g}<rect class="ip-sel" x="0" y="0" width="0" height="0" fill="${pal[0]}" fill-opacity="0.08" stroke="${pal[0]}" stroke-dasharray="4 3" visibility="hidden"/><line class="ip-cross" x1="0" x2="0" y1="${T}" y2="${T + ph}" stroke="#57606A" stroke-dasharray="3 3" visibility="hidden"/></svg>`;
}

function iplotDraw(id) {
  const box = document.getElementById(`ip_${id}`);
  if (!box || !IP[id]) return;
  const area = box.querySelector(".iplot-area");
  const W = Math.max(320, area.clientWidth || 800), H = IP[id].spec.height || 380;
  area.innerHTML = iplotSvg(id, W, H);
  iplotBind(id, box);
}

function iplotMount(id) { logoData().then(() => iplotDraw(id)); }

function iplotBind(id, box) {
  const st = IP[id], svg = box.querySelector("svg"), tip = box.querySelector(".iplot-tip");
  const sel = svg.querySelector(".ip-sel"), cross = svg.querySelector(".ip-cross");
  const G = st.geom;
  const pt = (ev) => { const r = svg.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  const toX = (px) => st.view.x0 + (px - G.L) / G.pw * (st.view.x1 - st.view.x0);
  const toY = (py) => st.view.y1 - (py - G.T) / G.ph * (st.view.y1 - st.view.y0);
  let drag = null;
  svg.onmousedown = (ev) => {
    const [x, y] = pt(ev);
    if (x < G.L || x > G.L + G.pw || y < G.T || y > G.T + G.ph) return;
    drag = { x, y, pan: ev.shiftKey, v: { ...st.view } };
    ev.preventDefault();
  };
  svg.onmousemove = (ev) => {
    const [x, y] = pt(ev);
    if (drag && drag.pan) {
      const dx = (x - drag.x) / G.pw * (drag.v.x1 - drag.v.x0), dy = (y - drag.y) / G.ph * (drag.v.y1 - drag.v.y0);
      st.view = { x0: drag.v.x0 - dx, x1: drag.v.x1 - dx, y0: drag.v.y0 + dy, y1: drag.v.y1 + dy };
      iplotDraw(id);
      return;
    }
    if (drag) {
      sel.setAttribute("x", Math.min(x, drag.x)); sel.setAttribute("y", Math.min(y, drag.y));
      sel.setAttribute("width", Math.abs(x - drag.x)); sel.setAttribute("height", Math.abs(y - drag.y));
      sel.setAttribute("visibility", "visible");
    }
    if (x < G.L || x > G.L + G.pw) { cross.setAttribute("visibility", "hidden"); tip.hidden = true; return; }
    cross.setAttribute("x1", x); cross.setAttribute("x2", x); cross.setAttribute("visibility", "visible");
    const xv = toX(x), pal = plotSeries();
    const rows = st.spec.series.map((s, k) => {
      let best = -1, bd = Infinity;
      for (let i = 0; i < s.x.length; i++) { const d = Math.abs(s.x[i] - xv); if (d < bd && s.y[i] != null) { bd = d; best = i; } }
      return best < 0 ? "" : `<div><i style="background:${s.color || pal[k % pal.length]}"></i>${esc(s.name)} <b>${fmt(s.y[best], 2)}</b></div>`;
    }).join("");
    tip.innerHTML = `<div class="muted">${esc(st.spec.xlabel)} <b>${fmt(xv, 2)}</b></div>${rows}`;
    tip.hidden = false;
    const left = x + 14 + 220 > G.W ? x - 230 : x + 14;
    tip.style.left = `${left}px`; tip.style.top = `${Math.max(G.T, y - 20) + 34}px`;
  };
  svg.onmouseleave = () => { cross.setAttribute("visibility", "hidden"); tip.hidden = true; };
  window.addEventListener("mouseup", function up(ev) {
    window.removeEventListener("mouseup", up);
    if (!drag) return;
    const d = drag; drag = null;
    if (d.pan) return;
    const [x, y] = pt(ev);
    sel.setAttribute("visibility", "hidden");
    if (Math.abs(x - d.x) < 6) return;
    const xs = [toX(Math.min(x, d.x)), toX(Math.max(x, d.x))];
    const ys = Math.abs(y - d.y) < 6 ? [st.view.y0, st.view.y1] : [toY(Math.max(y, d.y)), toY(Math.min(y, d.y))];
    st.view = { x0: xs[0], x1: xs[1], y0: ys[0], y1: ys[1] };
    iplotDraw(id);
  });
  svg.onwheel = (ev) => {
    const [x] = pt(ev);
    if (x < G.L || x > G.L + G.pw) return;
    ev.preventDefault();
    const k = ev.deltaY > 0 ? 1.2 : 1 / 1.2, c = toX(x);
    st.view = { ...st.view, x0: c - (c - st.view.x0) * k, x1: c + (st.view.x1 - c) * k };
    iplotDraw(id);
  };
  svg.ondblclick = () => { st.view = null; iplotDraw(id); };
}

document.addEventListener("click", (ev) => {
  const cp = ev.target.closest("[data-ipcopy]");
  if (cp && IP[cp.dataset.ipcopy]) {                      // REQ-GEN-059: the plot as on screen (zoom included)
    const id = cp.dataset.ipcopy, text = iplotSvg(id, 1000, 520, true);
    iplotDraw(id);
    copyImage(svgToPngBlob(text), IP[id].spec.title || "");
    return;
  }
  const r = ev.target.closest("[data-ipreset]");
  if (r && IP[r.dataset.ipreset]) { IP[r.dataset.ipreset].view = null; iplotDraw(r.dataset.ipreset); }
  const sv = ev.target.closest("[data-ipsvg]"), pn = ev.target.closest("[data-ippng]");
  const id = (sv || pn) && (sv || pn).dataset[sv ? "ipsvg" : "ippng"];
  if (!id || !IP[id]) return;
  const text = iplotSvg(id, 1000, 520, true);
  iplotDraw(id);
  const name = figName({ title: IP[id].spec.title || id, id }, sv ? "svg" : "png");
  if (sv) download(new Blob([text], { type: "image/svg+xml" }), name);
  else svgToPngBlob(text).then((b) => download(b, name)).catch((e) => toast(e.message, true));
});
window.addEventListener("resize", () => { for (const id of Object.keys(IP)) if (document.getElementById(`ip_${id}`)) iplotDraw(id); });
