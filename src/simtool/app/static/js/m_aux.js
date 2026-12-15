/* Auxiliary balance (REQ-AUX-*): single-line diagram, load table, modes and cases, results. */
"use strict";

ROOTS.aux = () => S.project.auxiliaries;

const AUX = () => S.project.auxiliaries;
const kW = (w, d = 1) => fmt((Number(w) || 0) / 1e3, d);

function auxSel() {
  const a = AUX();
  S.ui.aux = S.ui.aux || {};
  const u = S.ui.aux;
  if (!a.modes.some((m) => m.id === u.mode)) u.mode = (a.modes[0] || {}).id;
  if (!a.cases.some((c) => c.id === u.case)) u.case = (a.cases[0] || {}).id;
  return u;
}

async function auxInfo() {
  const u = auxSel();
  try {
    const r = await api("/api/aux/info", { project: S.project, mode: u.mode, case: u.case });
    Object.assign(S.project.auxiliaries, r.auxiliaries);       // buses created for new converters
    S.ui.auxInfo = r;
    return r;
  } catch (e) { toast(e.message, true); return null; }
}

function auxChanged() { markDirty("aux"); }

function auxNewId(prefix) {
  const a = AUX();
  const used = new Set([...a.loads, ...a.buses, ...a.couplers, ...a.modes, ...a.cases].map((x) => x.id));
  let i = 1;
  while (used.has(prefix + i)) i++;
  return prefix + i;
}

function comboPicker() {
  const a = AUX(), u = auxSel();
  return `<div class="combo"><label class="field inline"><span>Mode</span><select data-auxsel="mode">${a.modes.map((m) => `<option value="${esc(m.id)}" ${m.id === u.mode ? "selected" : ""}>${esc(m.name)}</option>`).join("")}</select></label>
    <span class="times">×</span><label class="field inline"><span>Case</span><select data-auxsel="case">${a.cases.map((c) => `<option value="${esc(c.id)}" ${c.id === u.case ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></label></div>`;
}
document.addEventListener("change", (ev) => {
  const k = ev.target.dataset && ev.target.dataset.auxsel;
  if (!k) return;
  auxSel()[k] = ev.target.value;
  refresh();
});

function carNames() { return (S.ui.auxInfo && S.ui.auxInfo.car_names) || S.project.vehicle.layout.cars.map((c, i) => c.name || `Car ${i + 1}`); }
function mainBuses() { return AUX().buses.filter((b) => b.converter); }
/* K_AUX anywhere (REQ-AUX-021): kind and state in a mode (a coupler between buses is open unless set, others closed). */
function kKind(k) { return k.kind || (k.a && k.b ? "couple" : "bus"); }
function kClosed(m, k) { const v = ((m || {}).couplers || {})[k.id]; return v ? v === "closed" : kKind(k) !== "couple"; }
const K_KINDS = [["couple", "Between two main buses"], ["bus", "On a main bus, between two cars"], ["feeder", "On the feeder of a sub-bus"], ["load", "On the feeder of a load or group"]];
function subBuses() { return AUX().buses.filter((b) => !b.converter); }
function defaultBusOf(car) { const b = mainBuses().find((x) => (x.cars || []).map(Number).includes(car)); return b ? b.id : null; }
function loadById(id) { return AUX().loads.find((l) => l.id === id); }
function subsOf(gid) { return AUX().loads.filter((l) => l.parent === gid); }
function unitsIn(l, car) { return Number((l.units || {})[String(car)]) || 0; }
function busOfLoad(l, car) {
  if (l.internal && l.converter) return null;
  return ((l.bus || {})[String(car)]) || defaultBusOf(car);
}
function rootOf(busId) {
  const idx = Object.fromEntries(AUX().buses.map((b) => [b.id, b]));
  let b = idx[busId], n = 0;
  while (b && b.parent && n++ < 20) b = idx[b.parent];
  return b ? b.id : null;
}
function unitPower(l) {
  const P = Number(l.P_W) || 0, c = Math.min(Math.max(Number(l.cos_phi) || 1, 1e-3), 1);
  const Sv = P / c;
  return { P, c, S: Sv, Q: Math.sqrt(Math.max(Sv * Sv - P * P, 0)) };
}
function factorOf(loadId, car, u = auxSel()) {
  const f = AUX().factors || {};
  for (const key of [`${u.mode}|${u.case}`, `${(AUX().modes[0] || {}).id}|${u.case}`]) {
    const v = ((f[key] || {})[loadId] || {})[String(car)];
    if (v !== undefined && v !== null && v !== "") return { v: Number(v), own: key === `${u.mode}|${u.case}` };
  }
  return { v: 1, own: false };
}

/* ================================================================== single-line diagram (REQ-AUX-004…012) */
const AX = { CW: 280, GAP: 18, X0: 16, LH: 50, SUB: 19, CONV: 84 };
// the first car on the right, like every drawing of the vehicle (REQ-VEH-099)
const colX = (car) => AX.X0 + (carNames().length - car) * (AX.CW + AX.GAP);
const carAtX = (x) => carNames().length - Math.floor((x - AX.X0) / (AX.CW + AX.GAP));

function auxDiagramSvg(info) {
  const a = AUX(), u = auxSel();
  const names = carNames(), n = names.length;
  const ev = info.evaluation;
  const convs = info.converters;
  const convEv = Object.fromEntries(ev.converters.map((c) => [c.id, c]));
  const mode = a.modes.find((m) => m.id === u.mode) || { converters_out: [], couplers: {} };
  const sel = S.ui.auxSelEl || {};
  const isSel = (kind, id, car) => sel.kind === kind && sel.id === id && (car === undefined || sel.car === undefined || sel.car === car);
  const W = AX.X0 * 2 + n * AX.CW + (n - 1) * AX.GAP;
  let s = "";

  /* ---- converters (top) with their internal loads */
  const byCar = {};
  for (const c of convs) (byCar[c.car || 1] = byCar[c.car || 1] || []).push(c);
  const internals = (cid) => a.loads.filter((l) => l.internal && l.converter === cid && !l.group);
  let convBottom = 40;
  const convPort = {};
  for (const [car, list] of Object.entries(byCar)) {
    const w = (AX.CW - 24 - (list.length - 1) * 10) / list.length;
    list.forEach((c, i) => {
      const x = colX(Number(car)) + 12 + i * (w + 10), y = 40;
      const ints = internals(c.id);
      const h = AX.CONV + ints.length * 17 + (c.chargers.length ? 20 : 0);
      convBottom = Math.max(convBottom, y + h);
      const e = convEv[c.id] || {};
      const out = (mode.converters_out || []).includes(c.id);
      const pct = Math.round((e.utilisation || 0) * 100);
      const cls = out ? "out" : pct > 100 ? "bad" : pct > 90 ? "warn" : "ok";
      convPort[c.id] = { x: x + w - 34, y: y + h };
      s += `<g class="ax-conv ${out ? "is-out" : ""} ${isSel("conv", c.id) ? "sel" : ""}" data-sel="conv|${esc(c.id)}">
        <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="16" class="box"/>
        <g transform="translate(${x + 12},${y + 12})">${archIcon("aux_converter", out ? "#8A929E" : "#6150D6", 22)}</g>
        <text class="t1" x="${x + 42}" y="${y + 22}">${esc(clipText(c.name, w > 200 ? 26 : 16))}</text>
        <text class="t2" x="${x + 42}" y="${y + 38}">${fmt(c.S_VA / 1e3, 0)} kVA · ${fmt(c.P_W / 1e3, 0)} kW · ${fmt(c.U_V, 0)} V</text>
        ${out ? `<text class="t-out" x="${x + 12}" y="${y + 64}">Out of service</text>`
          : `<rect x="${x + 12}" y="${y + 52}" width="${w - 24}" height="8" rx="4" class="bar-bg"/><rect x="${x + 12}" y="${y + 52}" width="${Math.min(1, pct / 100) * (w - 24)}" height="8" rx="4" class="bar ${cls}"/>
             <text class="t2" x="${x + 12}" y="${y + 76}">${pct} % · ${kW(e.S_VA, 1)} kVA · ${kW(e.P_W, 1)} kW</text>`}
        ${ints.map((l, k) => `<text class="t-int${isSel("load", l.id) ? " sel" : ""}" data-sel="load|${esc(l.id)}" x="${x + 12}" y="${y + AX.CONV + 6 + k * 17}">⌁ ${esc(clipText(l.name, 30))} · ${kW(l.P_W, 1)} kW</text>`).join("")}
        ${c.chargers.map((ch) => `<text class="t-lv" x="${x + 12}" y="${y + h - 10}">→ LV · ${esc(ch.name)} ${kW(ch.P_W, 0)} kW</text>`).join("")}
      </g>`;
    });
  }

  /* ---- loads per car: above the bus (roof) and below */
  const lay = {};      // car → {above:[], below:[]} items: {kind, load|bus, depth}
  for (let car = 1; car <= n; car++) lay[car] = { above: [], below: [] };
  const topLoads = a.loads.filter((l) => !l.parent && !(l.internal && l.converter));
  const subList = subBuses();
  const children = (busId, car) => subList.filter((b) => b.parent === busId && Number(b.car || 0) === car);
  function stack(car, busId, depth, side) {
    for (const l of topLoads) {
      if (unitsIn(l, car) <= 0 || busOfLoad(l, car) !== busId) continue;
      if (depth === 0 && !!l.above !== (side === "above")) continue;
      lay[car][side].push({ kind: l.group ? "group" : "load", l, depth });
    }
    if (side === "below") for (const b of children(busId, car)) { lay[car].below.push({ kind: "sub", b, depth }); stack(car, b.id, depth + 1, side); }
  }
  for (let car = 1; car <= n; car++) {
    const mb = defaultBusOf(car);
    if (mb) { stack(car, mb, 0, "above"); stack(car, mb, 0, "below"); }
    // loads assigned to a main bus that does not run through their car (still drawn in their car)
    for (const l of topLoads) {
      const b = busOfLoad(l, car);
      if (unitsIn(l, car) > 0 && b && b !== mb && !subList.some((x) => x.id === b)) lay[car].below.push({ kind: l.group ? "group" : "load", l, depth: 0, foreign: b });
    }
  }
  const hOf = (it) => it.kind === "group" ? AX.LH + subsOf(it.l.id).length * AX.SUB + 4 : it.kind === "sub" ? 40 : AX.LH;
  /* fed / disconnected (open K_AUX, on purpose) / unfed (only converters out), from the evaluation (REQ-AUX-024) */
  const rowById = Object.fromEntries(ev.rows.map((r) => [r.id, r]));
  const netOf = (id, car) => ((((rowById[id] || {}).cars || [])[car - 1]) || {}).network;
  const statusOf = (l, car) => {
    const nets = (l.group ? subsOf(l.id).map((x) => netOf(x.id, car)) : [netOf(l.id, car)]).filter(Boolean);
    if (nets.length && nets.every((x) => x === "disconnected")) return "disc";
    return nets.includes("unfed") ? "unfed" : "";
  };
  const kFeeder = (busId) => a.couplers.find((k) => kKind(k) === "feeder" && k.bus === busId);
  const kLoad = (lid, car) => a.couplers.find((k) => kKind(k) === "load" && k.load === lid && (k.car === undefined || k.car === "" || Number(k.car) === car));
  const KS = 30;                       // room for a K_AUX symbol on a feeder stub
  const kStub = (k, x1, x2, y) => {    // feeder stub from x1 to x2 at height y, with the contactor in the middle
    const xm = (x1 + x2) / 2, closed = kClosed(mode, k);
    return `<path class="ax-feed" d="M${x1},${y} H${xm - 7}"/><path class="ax-feed" d="M${xm + 7},${y} H${x2}"/>
      <g class="ax-k ${closed ? "closed" : "open"} ${isSel("coupler", k.id) ? "sel" : ""}" data-sel="coupler|${esc(k.id)}"><title>${esc(k.name || k.id)} · ${closed ? "closed" : "open"}</title>
      <rect x="${xm - 14}" y="${y - 16}" width="28" height="32" fill="transparent"/>
      <circle cx="${xm - 7}" cy="${y}" r="2.5"/><circle cx="${xm + 7}" cy="${y}" r="2.5"/>
      ${closed ? `<line x1="${xm - 7}" y1="${y}" x2="${xm + 7}" y2="${y}" class="line"/>` : `<line x1="${xm - 7}" y1="${y}" x2="${xm + 5}" y2="${y - 9}" class="line"/>`}
      <text class="t-k3" x="${xm}" y="${y + 14}" text-anchor="middle">${esc(clipText(k.name || k.id, 8))}</text></g>`;
  };
  const aboveH = Math.max(0, ...Object.values(lay).map((c) => c.above.reduce((h, it) => h + hOf(it) + 10, 0)));
  const busY = convBottom + 46 + aboveH;
  const feeding = ev.feeding || {};

  /* ---- car bands (drawn first) */
  let bands = "";
  const unfedBus = (bid) => { const r = rootOf(bid); return r && feeding[r] && !feeding[r].length; };
  const loadBox = (it, x, y, w, car) => {
    const l = it.l, up = unitPower(l), un = unitsIn(l, car);
    const st = statusOf(l, car);
    const f = l.group ? null : factorOf(l.id, car);
    const h = hOf(it);
    let inner = "";
    if (l.group) {
      inner = subsOf(l.id).map((sl, k) => {
        const fs = factorOf(sl.id, car);
        return `<text class="t-sub${isSel("load", sl.id) ? " sel" : ""}" x="${x + 14}" y="${y + AX.LH + 2 + k * AX.SUB}" data-sel="load|${esc(sl.id)}|${car}">${esc(sl.qty ?? 1)} × ${esc(clipText(sl.name, 22))} · ${kW(sl.P_W, 1)} kW${fs.v === 0 ? " · off" : fs.v !== 1 ? ` · f ${fmt(fs.v, 2)}` : ""}</text>`;
      }).join("");
    }
    return `<g class="ax-load ${l.group ? "group" : ""} ${st} ${isSel("load", l.id, car) ? "sel" : ""}" data-sel="load|${esc(l.id)}|${car}" data-drag="${esc(l.id)}|${car}">
      <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="13" class="box"/>
      <text class="t1" x="${x + 14}" y="${y + 20}">${esc(clipText(l.name, Math.floor(w / 7.4) - 4))}</text>
      <text class="t2" x="${x + 14}" y="${y + 37}">${l.group ? `${fmt(un, 0)} × group · ${subsOf(l.id).length} sub-loads` : `${fmt(un, 0)} × ${kW(up.P, 1)} kW · cos φ ${fmt(up.c, 2)}`}${l.location ? ` · ${esc(l.location)}` : ""}${it.foreign ? ` · on ${esc(it.foreign)}` : ""}</text>
      ${st === "disc" ? `<title>Disconnected by an open K_AUX in this mode</title>` : f && f.v !== 1 ? `<text class="chip-t" x="${x + w - 12}" y="${y + 20}" text-anchor="end">${f.v === 0 ? "off" : "f " + fmt(f.v, 2)}</text>` : ""}
      ${l.to_battery ? `<text class="t-lv" x="${x + w - 12}" y="${y + 37}" text-anchor="end">→ LV</text>` : ""}
      ${inner}</g>`;
  };

  let body = "";
  let maxY = busY + 40;
  for (let car = 1; car <= n; car++) {
    const x0 = colX(car), fx = x0 + 22;
    // above: stacked upwards from the bus
    let y = busY - 12;
    for (const it of lay[car].above) {
      const h = hOf(it);
      y -= h;
      const ka = kLoad(it.l.id, car), sh = ka ? KS : 0;
      body += (ka ? `<path class="ax-feed" d="M${fx},${busY} V${y + 22}"/>` + kStub(ka, fx, x0 + 38 + sh, y + 22)
        : `<path class="ax-feed" d="M${fx},${busY} V${y + 22} H${x0 + 38}"/>`) + loadBox(it, x0 + 38 + sh, y, AX.CW - 50 - sh, car);
      y -= 10;
    }
    // below
    y = busY + 24;
    const feeders = {};      // depth → {x, from}
    feeders[0] = { x: fx, y0: busY };
    for (const it of lay[car].below) {
      const d = it.depth, ind = d * 22;
      const h = hOf(it);
      const fxd = fx + ind;
      if (!feeders[d]) feeders[d] = { x: fxd, y0: y - 6 };
      if (it.kind === "sub") {
        const b = it.b, kf = kFeeder(b.id), sh = kf ? KS : 0;
        const xb = x0 + 38 + ind + sh, wb = AX.CW - 50 - ind - sh;
        const cut = kf && !kClosed(mode, kf);
        body += kf ? `<path class="ax-feed" d="M${feeders[d].x},${feeders[d].y0} V${y + 20}"/>` + kStub(kf, feeders[d].x, xb, y + 20)
          : `<path class="ax-feed" d="M${feeders[d].x},${feeders[d].y0} V${y + 20} H${xb}"/>`;
        body += `<g class="ax-subbus ${isSel("bus", b.id) ? "sel" : ""} ${cut ? "disc" : unfedBus(b.id) ? "unfed" : ""}" data-sel="bus|${esc(b.id)}" data-subbus="${esc(b.id)}">
          <rect x="${xb}" y="${y}" width="${wb}" height="40" rx="12" class="box"/>
          ${b.transformer ? `<circle cx="${xb + 18}" cy="${y + 20}" r="7" class="tr"/><circle cx="${xb + 27}" cy="${y + 20}" r="7" class="tr"/>` : `<path d="M${xb + 10},${y + 20} h26" class="tr"/>`}
          <text class="t1" x="${xb + 44}" y="${y + 18}">${esc(clipText(b.name, 24))}</text>
          <text class="t2" x="${xb + 44}" y="${y + 33}">${b.phases === 1 ? "1~" : "3~"} ${fmt(b.voltage_V, 0)} V${b.transformer ? " · transformer" : ""}</text></g>`;
        feeders[d + 1] = { x: fxd + 22, y0: y + 40 };
        for (const k of Object.keys(feeders)) if (Number(k) > d + 1) delete feeders[k];
      } else {
        const kl = kLoad(it.l.id, car), sh = kl ? KS : 0;
        const xl = x0 + 38 + ind + sh, wl = AX.CW - 50 - ind - sh;
        body += (kl ? `<path class="ax-feed" d="M${feeders[d].x},${feeders[d].y0} V${y + 22}"/>` + kStub(kl, feeders[d].x, xl, y + 22)
          : `<path class="ax-feed" d="M${feeders[d].x},${feeders[d].y0} V${y + 22} H${xl}"/>`) + loadBox(it, xl, y, wl, car);
      }
      y += h + 10;
    }
    if (!lay[car].below.length) body += `<text class="t-empty" x="${x0 + 38}" y="${busY + 48}">No loads in this car</text>`;
    maxY = Math.max(maxY, y + 10);
  }

  for (let car = 1; car <= n; car++) {
    bands += `<g class="ax-band${S.ui.auxCar === car ? " on" : ""}" data-car="${car}"><rect x="${colX(car)}" y="8" width="${AX.CW}" height="__H__" rx="24"/>
      <text x="${colX(car) + 18}" y="30">${esc(names[car - 1])}</text></g>`;
  }

  /* ---- main buses, couplers, converter drops */
  let buses = "";
  const ends = {};
  for (const k of a.couplers) {
    if (kKind(k) !== "couple") continue;
    const A = a.buses.find((b) => b.id === k.a), B = a.buses.find((b) => b.id === k.b);
    if (!A || !B) continue;
    const amax = Math.max(...(A.cars || [1]).map(Number)), bmin = Math.min(...(B.cars || [1]).map(Number));
    const left = amax < bmin ? B : A;                     // higher car numbers are on the left
    ends[left.id] = { ...(ends[left.id] || {}), r: true };
    ends[(left === A ? B : A).id] = { ...(ends[(left === A ? B : A).id] || {}), l: true };
  }
  for (const b of mainBuses()) {
    const cars = (b.cars || []).map(Number).filter((c) => c >= 1 && c <= n);
    if (!cars.length) continue;
    const x1 = colX(Math.max(...cars)) + 6 + ((ends[b.id] || {}).l ? 14 : 0);
    const x2 = colX(Math.min(...cars)) + AX.CW - 6 - ((ends[b.id] || {}).r ? 14 : 0);
    const unfed = feeding[b.id] && !feeding[b.id].length;
    buses += `<g class="ax-bus ${unfed ? "unfed" : ""} ${isSel("bus", b.id) ? "sel" : ""}" data-sel="bus|${esc(b.id)}">
      <line x1="${x1}" y1="${busY}" x2="${x2}" y2="${busY}" class="hit"/><line x1="${x1}" y1="${busY}" x2="${x2}" y2="${busY}" class="line"/>
      ${[0, 1, 2].slice(0, b.phases === 1 ? 1 : 3).map((i) => `<line x1="${x1 + 30 + i * 6}" y1="${busY + 7}" x2="${x1 + 38 + i * 6}" y2="${busY - 7}" class="tick"/>`).join("")}
      <text class="t-bus" x="${x1 + 56}" y="${busY - 10}">${esc(b.name)}${unfed ? " · not fed" : ""}</text></g>`;
    const c = convPort[b.converter];
    if (c) buses += `<path class="ax-drop ${(mode.converters_out || []).includes(b.converter) ? "out" : ""}" d="M${c.x},${c.y} V${busY}"/>`;
  }
  for (const k of a.couplers) {
    if (kKind(k) === "bus") {                 // on a main bus, at the boundary between two cars
      const pair = (k.between || []).map(Number).sort((x, y) => x - y);
      if (pair.length < 2 || pair[1] > n) continue;
      const xm = colX(pair[0]) - AX.GAP / 2, closed = kClosed(mode, k);
      buses += `<g class="ax-k ${closed ? "closed" : "open"} ${isSel("coupler", k.id) ? "sel" : ""}" data-sel="coupler|${esc(k.id)}">
        <rect x="${xm - 30}" y="${busY - 40}" width="60" height="56" fill="transparent"/>
        <rect x="${xm - 13}" y="${busY - 4}" width="26" height="8" fill="#fff"/>
        <circle cx="${xm - 9}" cy="${busY}" r="3"/><circle cx="${xm + 9}" cy="${busY}" r="3"/>
        ${closed ? `<line x1="${xm - 9}" y1="${busY}" x2="${xm + 9}" y2="${busY}" class="line"/>` : `<line x1="${xm - 9}" y1="${busY}" x2="${xm + 7}" y2="${busY - 11}" class="line"/>`}
        <text class="t-k" x="${xm}" y="${busY - 22}" text-anchor="middle">${esc(k.name || k.id)}</text>
        <text class="t-k2" x="${xm}" y="${busY + 26}" text-anchor="middle">${closed ? "closed" : "open"}</text></g>`;
      continue;
    }
    if (kKind(k) !== "couple") continue;
    const A = a.buses.find((b) => b.id === k.a), B = a.buses.find((b) => b.id === k.b);
    if (!A || !B) continue;
    const amax = Math.max(...(A.cars || [1]).map(Number)), bmin = Math.min(...(B.cars || [1]).map(Number));
    const bmax = Math.max(...(B.cars || [1]).map(Number)), amin = Math.min(...(A.cars || [1]).map(Number));
    const xr = amax < bmin ? colX(bmin) + AX.CW : colX(amin) + AX.CW;   // right edge of the bus on the left
    const xl = amax < bmin ? colX(amax) : colX(bmax);                   // left edge of the bus on the right
    const xm = (xr + xl) / 2;
    const closed = kClosed(mode, k);
    buses += `<g class="ax-k ${closed ? "closed" : "open"} ${isSel("coupler", k.id) ? "sel" : ""}" data-sel="coupler|${esc(k.id)}">
      <rect x="${xm - 30}" y="${busY - 40}" width="60" height="56" fill="transparent"/>
      <line x1="${xr - 20}" y1="${busY}" x2="${xm - 9}" y2="${busY}" class="line"/><line x1="${xm + 9}" y1="${busY}" x2="${xl + 20}" y2="${busY}" class="line"/>
      <circle cx="${xm - 9}" cy="${busY}" r="3"/><circle cx="${xm + 9}" cy="${busY}" r="3"/>
      ${closed ? `<line x1="${xm - 9}" y1="${busY}" x2="${xm + 9}" y2="${busY}" class="line"/>` : `<line x1="${xm - 9}" y1="${busY}" x2="${xm + 7}" y2="${busY - 11}" class="line"/>`}
      <text class="t-k" x="${xm}" y="${busY - 22}" text-anchor="middle">${esc(k.name || k.id)}</text>
      <text class="t-k2" x="${xm}" y="${busY + 26}" text-anchor="middle">${closed ? "closed" : "open"}</text></g>`;
  }

  const H = maxY + 20;
  bands = bands.replace(/__H__/g, String(H - 16));
  return `<svg class="ax-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Single-line diagram of the auxiliary network">
    <g class="bands">${bands}</g>${buses}${s}${body}</svg>`;
}

function clipText(t, n) { t = String(t ?? ""); return t.length > n ? t.slice(0, Math.max(1, n - 1)) + "…" : t; }

page("aux.diagram", {
  layout: "wide",
  render(el) {
    auxSel();
    el.innerHTML = `<div class="aux-wrap"><div class="aux-main">
        <div class="toolbar">${comboPicker()}<span class="grow"></span>
          <button type="button" class="btn small" id="axAddLoad">Add load</button><button type="button" class="btn small" id="axAddGroup">Add group</button>
          <button type="button" class="btn small" id="axAddSub">Add sub-bus</button><button type="button" class="btn small" id="axAddK">Add coupler</button></div>
        <div class="ax-host" id="axHost"><p class="empty">Drawing…</p></div>
        <div class="legend"><span><i class="lg-bus"></i>Main bus</span><span><i class="lg-feed"></i>Feeder</span><span><i class="lg-unfed"></i>Not fed in this mode</span><span><i class="lg-disc"></i>Disconnected by an open K_AUX</span>
          <span class="muted">Click to select · double-click to edit · drag a load to another car or onto a sub-bus</span></div></div>
      <aside class="panel right aux-props" id="axProps"></aside></div>`;
    $("axAddLoad").onclick = () => auxAdd("load");
    $("axAddGroup").onclick = () => auxAdd("group");
    $("axAddSub").onclick = () => auxAdd("sub");
    $("axAddK").onclick = () => auxAdd("coupler");
    propsPanel("axProps", $("axHost"));
    drawAux();
  },
});

async function drawAux() {
  const info = await auxInfo();
  const host = $("axHost");
  if (!info || !host) return;
  if (!info.converters.length) {
    host.innerHTML = emptyState("No auxiliary converters yet", "The auxiliary balance starts from the auxiliary converters of the power architecture. Add them there, connected to the DC link, and come back.",
      '<button type="button" class="btn primary" data-route="arch">Open the power architecture</button>');
    auxProps(info);
    return;
  }
  const keep = host.scrollLeft;
  host.innerHTML = auxDiagramSvg(info);
  host.scrollLeft = keep;
  auxProps(info);
  auxDiagramEvents(host);
}

function auxDiagramEvents(host) {
  const svg = host.querySelector("svg");
  let drag = null;
  svg.addEventListener("pointerdown", (ev) => {
    const g = ev.target.closest("[data-drag]");
    if (!g || ev.button !== 0) return;
    drag = { g, sx: ev.clientX, sy: ev.clientY, moved: false, id: g.dataset.drag };
  });
  svg.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const dx = ev.clientX - drag.sx, dy = ev.clientY - drag.sy;
    if (!drag.moved && Math.abs(dx) + Math.abs(dy) < 6) return;
    if (!drag.moved) { drag.moved = true; svg.setPointerCapture(ev.pointerId); drag.g.classList.add("dragging"); }
    drag.g.setAttribute("transform", `translate(${dx},${dy})`);
    const pt = svgPoint(svg, ev);
    const car = carAtX(pt.x);
    svg.querySelectorAll(".ax-band").forEach((b) => b.classList.toggle("drop", Number(b.dataset.car) === car));
    drag.g.style.pointerEvents = "none";
    const under = document.elementFromPoint(ev.clientX, ev.clientY);
    svg.querySelectorAll(".ax-subbus").forEach((b) => b.classList.remove("drop"));
    const sb = under && under.closest && under.closest("[data-subbus]");
    if (sb) sb.classList.add("drop");
    drag.g.style.pointerEvents = "";
  });
  svg.addEventListener("pointerup", (ev) => {
    if (!drag) return;
    const d = drag;
    drag = null;
    if (!d.moved) return;          // a click: handled by the click listener
    d.g.style.pointerEvents = "none";
    const under = document.elementFromPoint(ev.clientX, ev.clientY);
    const sb = under && under.closest && under.closest("[data-subbus]");
    const pt = svgPoint(svg, ev);
    const n = carNames().length;
    const car = Math.max(1, Math.min(n, carAtX(pt.x)));
    const [id, from] = d.id.split("|");
    moveLoad(loadById(id), Number(from), sb ? Number(AUX().buses.find((b) => b.id === sb.dataset.subbus).car || car) : car, sb ? sb.dataset.subbus : null);
    S.ui.suppressClick = true;
    setTimeout(() => { S.ui.suppressClick = false; }, 50);
  });
  svg.addEventListener("click", (ev) => {
    if (S.ui.suppressClick) return;
    const t = ev.target.closest("[data-sel]");
    const band = ev.target.closest(".ax-band");
    if (t) {
      const [kind, id, car] = t.dataset.sel.split("|");
      S.ui.auxSelEl = { kind, id, car: car ? Number(car) : undefined };
      if (car) S.ui.auxCar = Number(car);
    } else {
      S.ui.auxSelEl = null;
      if (band) S.ui.auxCar = Number(band.dataset.car);
    }
    drawAux();
  });
}

function svgPoint(svg, ev) {
  const p = svg.createSVGPoint();
  p.x = ev.clientX; p.y = ev.clientY;
  return p.matrixTransform(svg.getScreenCTM().inverse());
}

/* Moving a load from one car to another moves its units there; dropping it on a sub-bus also assigns that bus. */
function moveLoad(l, from, to, bus) {
  if (!l) return;
  l.units = l.units || {};
  l.bus = l.bus || {};
  const nFrom = unitsIn(l, from);
  if (to !== from) {
    l.units[String(to)] = (Number(l.units[String(to)]) || 0) + nFrom;
    delete l.units[String(from)];
    delete l.bus[String(from)];
    for (const f of Object.values(AUX().factors || {})) if (f[l.id] && f[l.id][String(from)] !== undefined && f[l.id][String(to)] === undefined) f[l.id][String(to)] = f[l.id][String(from)];
  }
  if (bus) l.bus[String(to)] = bus; else if (to !== from) delete l.bus[String(to)];
  if (!Object.keys(l.bus).length) delete l.bus;
  S.ui.auxSelEl = { kind: "load", id: l.id, car: to };
  S.ui.auxCar = to;
  auxChanged();
  drawAux();
  toast(`${l.name}: moved to ${carNames()[to - 1]}${bus ? " · " + bus : ""}`);
}

function auxAdd(kind) {
  const a = AUX();
  const car = S.ui.auxCar || 1;
  const sys = a.systems[0] || "General";
  if (!a.systems.length) a.systems.push(sys);
  let sel;
  if (kind === "load") {
    const l = { id: auxNewId("L"), name: "New load", system: sys, units: { [car]: 1 }, P_W: 1000, cos_phi: 0.9, source: "" };
    a.loads.push(l); sel = { kind: "load", id: l.id, car };
  } else if (kind === "group") {
    const g = { id: auxNewId("G"), name: "New group", system: sys, group: true, units: { [car]: 1 } };
    a.loads.push(g, { id: auxNewId("L"), name: "Sub-load", parent: g.id, qty: 1, P_W: 1000, cos_phi: 0.9, source: "" });
    sel = { kind: "load", id: g.id, car };
  } else if (kind === "sub") {
    const parent = defaultBusOf(car) || (mainBuses()[0] || {}).id;
    if (!parent) { toast("Add an auxiliary converter in the architecture first", true); return; }
    const b = { id: auxNewId("SB"), name: "230 VAC sub-bus", parent, transformer: true, voltage_V: 230, phases: 1, car };
    a.buses.push(b); sel = { kind: "bus", id: b.id };
  } else {
    // a K_AUX where the selection is: on a sub-bus or load feeder, on a main bus between cars, or between two buses
    const se = S.ui.auxSelEl || {}, m = mainBuses();
    const k = { id: auxNewId("K"), name: `K_AUX ${a.couplers.length + 1}` };
    const selLoad = se.kind === "load" && loadById(se.id);
    const selMain = se.kind === "bus" && m.find((b) => b.id === se.id && (b.cars || []).length >= 2);
    if (se.kind === "bus" && subBuses().some((b) => b.id === se.id)) Object.assign(k, { kind: "feeder", bus: se.id });
    else if (selLoad && !selLoad.parent && !selLoad.internal) Object.assign(k, { kind: "load", load: selLoad.id, car: se.car ?? car });
    else if (selMain) { const cs = selMain.cars.map(Number).sort((x, y) => x - y); Object.assign(k, { kind: "bus", bus: selMain.id, between: [cs[0], cs[1]] }); }
    else if (m.length >= 2) Object.assign(k, { a: m[0].id, b: m[1].id, car });
    else {
      const mb = m.find((b) => (b.cars || []).length >= 2);
      if (!mb) { toast("Select a sub-bus or a load to switch its feeder, or add a second auxiliary converter to couple two buses", true); return; }
      const cs = mb.cars.map(Number).sort((x, y) => x - y);
      Object.assign(k, { kind: "bus", bus: mb.id, between: [cs[0], cs[1]] });
    }
    a.couplers.push(k); sel = { kind: "coupler", id: k.id };
  }
  S.ui.auxSelEl = sel;
  auxChanged();
  drawAux();
}

/* ------------------------------------------------------------------ property panel of the diagram */
function carsInputs(obj, key, label, help) {
  const names = carNames();
  return `<fieldset><legend>${esc(label)} ${helpBtn(help)}</legend><div class="cars-grid">${names.map((nm, i) =>
    `<label class="field mini"><span>${esc(nm)}</span><input type="number" min="0" step="1" data-ax="${key}|${i + 1}" value="${esc(((obj[key] || {})[String(i + 1)]) ?? "")}" placeholder="0"></label>`).join("")}</div></fieldset>`;
}
function busChoices(car, current) {
  const def = defaultBusOf(car);
  return `<option value="">Default (${esc(def || "none")})</option>` + AUX().buses.filter((b) => b.id !== def).map((b) =>
    `<option value="${esc(b.id)}" ${b.id === current ? "selected" : ""}>${esc(b.name)}</option>`).join("");
}
function sysOptions(cur) {
  const sys = AUX().systems;
  return [...sys, ...(cur && !sys.includes(cur) ? [cur] : [])].map((x) => `<option ${x === cur ? "selected" : ""}>${esc(x)}</option>`).join("");
}
function fieldTxt(key, label, val, opts = {}) {
  return `<label class="field${opts.col ? " col" : ""}"><span>${esc(label)}${opts.unit ? ` <em>${esc(opts.unit)}</em>` : ""}${helpBtn(opts.help)}</span><input type="text" data-ax="${key}" value="${esc(val ?? "")}"></label>`;
}
function fieldChk(key, label, val, help) {
  return `<label class="check"><input type="checkbox" data-ax="${key}" ${val ? "checked" : ""}> ${esc(label)}${helpBtn(help)}</label>`;
}

function auxProps(info) {
  const box = $("axProps");
  if (!box) return;
  const a = AUX(), sel = S.ui.auxSelEl;
  const warn = info.warnings.length ? `<ul class="warn-list">${info.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : "";
  if (!sel) {
    const ev = info.evaluation;
    box.innerHTML = `<div class="props-head"><span class="badge">Balance</span><h2>${esc((a.modes.find((m) => m.id === info.mode) || {}).name)} × ${esc((a.cases.find((c) => c.id === info.case) || {}).name)}</h2>
        <span class="muted">Click a converter, bus, coupler or load to edit it.</span></div>
      <fieldset><legend>Converters</legend>${ev.converters.map((c) => `<div class="kv"><span>${esc(c.name)}</span><b class="${c.out ? "muted" : c.pass ? "" : "bad-t"}">${c.out ? "out" : Math.round(c.utilisation * 100) + " %"}</b></div>`).join("")}</fieldset>
      ${ev.unfed.length ? `<fieldset><legend>Not fed (${ev.unfed.length})</legend><ul class="warn-list">${ev.unfed.slice(0, 10).map((x) => `<li>${esc(x.load)} · ${esc(carNames()[(x.car || 1) - 1] || "")} — ${esc(x.reason || "")}</li>`).join("")}</ul></fieldset>` : ""}
      ${warn ? `<fieldset><legend>Check</legend>${warn}</fieldset>` : ""}
      <p class="hint">Selected car for new items: <b>${esc(carNames()[(S.ui.auxCar || 1) - 1])}</b> (click a car to change it).</p>`;
    return;
  }
  if (sel.kind === "conv") {
    const c = info.converters.find((x) => x.id === sel.id), e = info.evaluation.converters.find((x) => x.id === sel.id) || {};
    box.innerHTML = `<div class="props-head"><span class="badge" style="color:#6150D6">Auxiliary converter</span><h2>${esc(c.name)}</h2><span class="muted">From the power architecture · ${esc(carNames()[(c.car || 1) - 1])}</span></div>
      <fieldset><legend>Rating</legend><div class="kv"><span>S</span><b>${kW(c.S_VA, 0)} kVA</b></div><div class="kv"><span>P</span><b>${kW(c.P_W, 0)} kW</b></div><div class="kv"><span>cos φ</span><b>${fmt(c.cos_phi, 2)}</b></div><div class="kv"><span>Output</span><b>${fmt(c.U_V, 0)} V</b></div></fieldset>
      <fieldset><legend>Load in this combination</legend>${e.out ? '<p class="hint">Out of service in this mode.</p>' : `<div class="kv"><span>S</span><b>${kW(e.S_VA)} kVA</b></div><div class="kv"><span>P</span><b>${kW(e.P_W)} kW</b></div><div class="kv"><span>Q</span><b>${kW(e.Q_var)} kvar</b></div><div class="kv"><span>Utilisation</span><b>${Math.round(e.utilisation * 100)} %</b></div>`}
        ${(e.warnings || []).length ? `<ul class="warn-list">${e.warnings.map((w) => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}</fieldset>
      <div class="row"><button type="button" class="btn" data-route="arch">Edit in the power architecture</button></div>`;
    return;
  }
  if (sel.kind === "bus") {
    const b = a.buses.find((x) => x.id === sel.id);
    if (!b) { S.ui.auxSelEl = null; return auxProps(info); }
    const main = !!b.converter;
    box.innerHTML = `<div class="props-head"><span class="badge">${main ? "Main bus" : "Sub-bus"}</span><h2>${esc(b.name)}</h2><span class="muted">${esc(b.id)}${main ? " · fed by " + esc(b.converter) : ""}</span></div>
      <fieldset><legend>Bus</legend>${fieldTxt("name", "Name", b.name)}${fieldTxt("voltage_V", "Voltage", b.voltage_V, { unit: "V" })}
        <label class="field"><span>Phases</span><select data-ax="phases"><option value="3" ${b.phases !== 1 ? "selected" : ""}>Three-phase</option><option value="1" ${b.phases === 1 ? "selected" : ""}>Single-phase</option></select></label>
        ${main ? "" : `<label class="field"><span>Fed from</span><select data-ax="parent">${a.buses.filter((x) => x.id !== b.id).map((x) => `<option value="${esc(x.id)}" ${x.id === b.parent ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
          <label class="field"><span>Car</span><select data-ax="car">${carNames().map((nm, i) => `<option value="${i + 1}" ${Number(b.car) === i + 1 ? "selected" : ""}>${esc(nm)}</option>`).join("")}</select></label>
          ${fieldChk("transformer", "Through a transformer", b.transformer, "With a transformer the sub-bus may have another voltage; without it is a feeder of the same network.")}`}</fieldset>
      ${main ? `<fieldset><legend>Cars it runs through ${helpBtn("Every load of these cars hangs from this bus unless a load says otherwise. Each car should be in exactly one main bus.")}</legend>${carNames().map((nm, i) =>
        `<label class="check"><input type="checkbox" data-axcar="${i + 1}" ${(b.cars || []).map(Number).includes(i + 1) ? "checked" : ""}> ${esc(nm)}</label>`).join("")}</fieldset>` : ""}
      <div class="row">${main ? '<button type="button" class="btn" id="axSubHere">Add sub-bus</button>' : '<button type="button" class="btn danger" id="axDel">Delete sub-bus</button>'}</div>`;
    bindAxProps(box, b, info);
    box.querySelectorAll("[data-axcar]").forEach((c) => c.onchange = () => {
      const k = Number(c.dataset.axcar);
      for (const o of mainBuses()) o.cars = (o.cars || []).map(Number).filter((x) => x !== k);
      if (c.checked) b.cars = [...b.cars, k].sort((x, y) => x - y);
      auxChanged(); drawAux();
    });
    if ($("axSubHere")) $("axSubHere").onclick = () => { S.ui.auxCar = Number((b.cars || [1])[0]); auxAdd("sub"); };
    if ($("axDel")) $("axDel").onclick = () => {
      a.buses = a.buses.filter((x) => x.id !== b.id);
      for (const x of a.buses) if (x.parent === b.id) x.parent = b.parent;
      for (const l of a.loads) for (const [k, v] of Object.entries(l.bus || {})) if (v === b.id) delete l.bus[k];
      S.ui.auxSelEl = null; auxChanged(); drawAux();
    };
    return;
  }
  if (sel.kind === "coupler") {
    const k = a.couplers.find((x) => x.id === sel.id);
    if (!k) { S.ui.auxSelEl = null; return auxProps(info); }
    const kind = kKind(k);
    const opt = (list, cur) => list.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(cur ?? "") ? "selected" : ""}>${esc(t)}</option>`).join("");
    const mains = mainBuses().map((b) => [b.id, b.name]);
    const names = carNames();
    let where = "";
    if (kind === "couple") where = `<label class="field"><span>Bus A</span><select data-ax="a">${opt(mains, k.a)}</select></label><label class="field"><span>Bus B</span><select data-ax="b">${opt(mains, k.b)}</select></label>`;
    else if (kind === "bus") {
      const b = mainBuses().find((x) => x.id === k.bus) || {};
      const cs = (b.cars || []).map(Number).sort((x, y) => x - y);
      const pairs = cs.slice(1).map((c, i) => [`${cs[i]}|${c}`, `${names[cs[i] - 1] || cs[i]} – ${names[c - 1] || c}`]);
      where = `<label class="field"><span>Main bus</span><select id="axKBus">${opt(mains, k.bus)}</select></label>
        <label class="field"><span>Between the cars</span><select id="axKPair">${opt(pairs, (k.between || []).join("|"))}</select></label>`;
    } else if (kind === "feeder") where = `<label class="field"><span>Sub-bus</span><select data-ax="bus">${opt(subBuses().map((b) => [b.id, b.name]), k.bus)}</select></label>`;
    else where = `<label class="field"><span>Load or group</span><select data-ax="load">${opt(a.loads.filter((l) => !l.parent && !l.internal).map((l) => [l.id, l.name]), k.load)}</select></label>
        <label class="field"><span>Car</span><select id="axKCar">${opt([["", "All cars"], ...names.map((n, i) => [i + 1, n])], k.car)}</select></label>`;
    const helpTxt = kind === "couple" ? "Closed joins both buses: their loads are shared by the converters in service of both. Open unless set."
      : "Open cuts what is downstream: those loads are disconnected on purpose (shown greyed out, not a warning). Closed unless set.";
    box.innerHTML = `<div class="props-head"><span class="badge">K_AUX</span><h2>${esc(k.name)}</h2><span class="muted">${esc(K_KINDS.find((x) => x[0] === kind)[1])}</span></div>
      <fieldset><legend>Contactor</legend>${fieldTxt("name", "Name", k.name)}
        <label class="field"><span>Position ${helpBtn("A K_AUX can couple two main buses, split a main bus between two cars, or switch the feeder of a sub-bus, a load or a group (REQ-AUX-021).")}</span><select id="axKKind">${opt(K_KINDS, kind)}</select></label>
        ${where}</fieldset>
      <fieldset><legend>State per mode ${helpBtn(helpTxt)}</legend>${a.modes.map((m) =>
        `<label class="field"><span>${esc(m.name)}</span><select data-axmode="${esc(m.id)}"><option value="open">Open</option><option value="closed" ${kClosed(m, k) ? "selected" : ""}>Closed</option></select></label>`).join("")}</fieldset>
      <div class="row"><button type="button" class="btn danger" id="axDel">Delete K_AUX</button></div>`;
    bindAxProps(box, k, info);
    $("axKKind").onchange = (ev) => {
      for (const f of ["kind", "a", "b", "bus", "between", "load", "car"]) delete k[f];
      const v = ev.target.value, m = mainBuses();
      if (v === "couple") Object.assign(k, { a: (m[0] || {}).id, b: (m[1] || m[0] || {}).id, car: S.ui.auxCar || 1 });
      else if (v === "bus") { const b = m.find((x) => (x.cars || []).length >= 2) || m[0] || {}; const cs = (b.cars || []).map(Number).sort((x, y) => x - y); Object.assign(k, { kind: "bus", bus: b.id, between: cs.slice(0, 2) }); }
      else if (v === "feeder") Object.assign(k, { kind: "feeder", bus: (subBuses()[0] || {}).id });
      else Object.assign(k, { kind: "load", load: (a.loads.find((l) => !l.parent && !l.internal) || {}).id });
      auxChanged(); drawAux();
    };
    if ($("axKBus")) $("axKBus").onchange = (ev) => { const b = mainBuses().find((x) => x.id === ev.target.value) || {}; k.bus = b.id; k.between = (b.cars || []).map(Number).sort((x, y) => x - y).slice(0, 2); auxChanged(); drawAux(); };
    if ($("axKPair")) $("axKPair").onchange = (ev) => { k.between = ev.target.value.split("|").map(Number); auxChanged(); drawAux(); };
    if ($("axKCar")) $("axKCar").onchange = (ev) => { if (ev.target.value) k.car = Number(ev.target.value); else delete k.car; auxChanged(); drawAux(); };
    box.querySelectorAll("[data-axmode]").forEach((s) => s.onchange = () => {
      const m = a.modes.find((x) => x.id === s.dataset.axmode);
      m.couplers = m.couplers || {};
      m.couplers[k.id] = s.value;
      auxChanged(); drawAux();
    });
    $("axDel").onclick = () => { a.couplers = a.couplers.filter((x) => x !== k); for (const m of a.modes) if (m.couplers) delete m.couplers[k.id]; S.ui.auxSelEl = null; auxChanged(); drawAux(); };
    return;
  }
  // loads
  let l = loadById(sel.id);
  if (!l) { S.ui.auxSelEl = null; return auxProps(info); }
  const subSel = l.parent ? l : null;
  if (l.parent) l = loadById(l.parent) || l;
  const car = sel.car || Number(Object.keys(l.units || {})[0]) || 1;
  const up = unitPower(l);
  const convOpts = info.converters.map((c) => `<option value="${esc(c.id)}" ${c.id === l.converter ? "selected" : ""}>${esc(c.name)}</option>`).join("");
  box.innerHTML = `<div class="props-head"><span class="badge">${l.group ? "Group" : l.internal ? "Internal load" : "Load"}</span><h2>${esc(l.name)}</h2><span class="muted">${esc(l.id)} · ${esc(l.system || "")}</span></div>
    <fieldset><legend>${l.group ? "Group" : "Load"}</legend>${fieldTxt("name", "Name", l.name)}
      <label class="field"><span>System</span><select data-ax="system">${sysOptions(l.system)}</select></label>
      ${l.group ? "" : `${fieldTxt("P_W", "Power per unit", l.P_W, { unit: "W" })}${fieldTxt("P_peak_W", "Peak power per unit", l.P_peak_W, { unit: "W", help: "Optional: starting or peak power. Recorded with the load; the balance uses the nominal power." })}${fieldTxt("cos_phi", "cos φ", l.cos_phi, { help: "Power factor at nominal voltage. S = P / cos φ and Q = √(S² − P²) are derived." })}
        <div class="kv"><span>S · Q per unit</span><b>${fmt(up.S / 1e3, 2)} kVA · ${fmt(up.Q / 1e3, 2)} kvar</b></div>`}
      ${fieldTxt("location", "Location", l.location, { help: "Free text: roof, under-frame, saloon, cab…" })}
      ${l.group ? "" : fieldTxt("source", "Source", l.source, { help: "Where the value comes from: datasheet, estimate, measurement…" })}</fieldset>
    ${l.internal ? "" : carsInputs(l, "units", l.group ? "Groups per car" : "Units per car", "How many are installed in each car. Empty or 0 means none.")}
    ${l.internal ? "" : `<fieldset><legend>Bus in each car ${helpBtn("By default a load hangs from the main bus that runs through its car. Choose a sub-bus here, or drag the load onto it in the diagram.")}</legend>${carNames().map((nm, i) => unitsIn(l, i + 1) > 0 ?
      `<label class="field"><span>${esc(nm)}</span><select data-axbus="${i + 1}">${busChoices(i + 1, (l.bus || {})[String(i + 1)])}</select></label>` : "").join("") || '<p class="hint">Not installed in any car.</p>'}</fieldset>`}
    ${l.group ? `<fieldset><legend>Sub-loads ${helpBtn("Units in a car = quantity × groups in that car.")}</legend>
        <table class="table edit mini"><thead><tr><th>Name</th><th>Qty</th><th>P (W)</th><th>cos φ</th><th></th></tr></thead><tbody>${subsOf(l.id).map((x) =>
          `<tr class="${subSel && subSel.id === x.id ? "sel" : ""}"><td><input type="text" data-axs="${esc(x.id)}|name" value="${esc(x.name)}" aria-label="Sub-load name"></td><td><input type="number" min="0" data-axs="${esc(x.id)}|qty" value="${esc(x.qty ?? 1)}" style="width:52px" aria-label="Quantity"></td>
          <td><input type="text" data-axs="${esc(x.id)}|P_W" value="${esc(x.P_W)}" style="width:72px" aria-label="Power"></td><td><input type="text" data-axs="${esc(x.id)}|cos_phi" value="${esc(x.cos_phi)}" style="width:56px" aria-label="cos φ"></td>
          <td><button type="button" class="btn small danger" data-axsdel="${esc(x.id)}" aria-label="Remove ${esc(x.name)}">×</button></td></tr>`).join("")}</tbody></table>
        <button type="button" class="btn small" id="axSubAdd">Add sub-load</button></fieldset>` : ""}
    <fieldset><legend>Options</legend>
      ${l.group ? "" : fieldChk("internal", "Internal to a converter", l.internal, "Its own fans or cooling: it is drawn inside the converter and drops out with it.")}
      ${l.internal ? `<label class="field"><span>Converter</span><select data-ax="converter">${convOpts}</select></label>` : ""}
      ${fieldChk("above", "Draw above the bus", l.above, "Roof equipment is usually drawn above the bus. Only the drawing changes.")}
      ${l.group ? "" : fieldChk("to_battery", "Feeds the battery charger", l.to_battery, "Marked with an arrow to the low-voltage network.")}</fieldset>
    <div class="row"><button type="button" class="btn danger" id="axDel">Delete ${l.group ? "group" : "load"}</button></div>`;
  bindAxProps(box, l, info);
  box.querySelectorAll("[data-axbus]").forEach((s) => s.onchange = () => {
    l.bus = l.bus || {};
    if (s.value) l.bus[s.dataset.axbus] = s.value; else delete l.bus[s.dataset.axbus];
    if (!Object.keys(l.bus).length) delete l.bus;
    auxChanged(); drawAux();
  });
  box.querySelectorAll("[data-axs]").forEach((i) => i.onchange = () => {
    const [id, k] = i.dataset.axs.split("|");
    const x = loadById(id);
    x[k] = k === "name" ? (i.value.trim() || x.name) : scalar(i.value, x[k]);
    auxChanged(); drawAux();
  });
  box.querySelectorAll("[data-axsdel]").forEach((b) => b.onclick = () => { a.loads = a.loads.filter((x) => x.id !== b.dataset.axsdel); auxChanged(); drawAux(); });
  if ($("axSubAdd")) $("axSubAdd").onclick = () => { a.loads.push({ id: auxNewId("L"), name: "Sub-load", parent: l.id, qty: 1, P_W: 1000, cos_phi: 0.9, source: "" }); auxChanged(); drawAux(); };
  $("axDel").onclick = () => {
    if (!confirm(`Delete ${l.name}${l.group ? " and its sub-loads" : ""}?`)) return;
    const gone = new Set([l.id, ...subsOf(l.id).map((x) => x.id)]);
    a.loads = a.loads.filter((x) => !gone.has(x.id));
    for (const f of Object.values(a.factors || {})) for (const id of gone) delete f[id];
    S.ui.auxSelEl = null; auxChanged(); drawAux();
  };
  void car;
}

function bindAxProps(box, obj) {
  box.querySelectorAll("[data-ax]").forEach((inp) => inp.addEventListener("change", () => {
    const [k, car] = inp.dataset.ax.split("|");
    if (car) {
      obj[k] = obj[k] || {};
      const v = Number(inp.value);
      if (inp.value === "" || !(v > 0)) delete obj[k][car]; else obj[k][car] = v;
    } else if (inp.type === "checkbox") {
      if (inp.checked) obj[k] = true; else delete obj[k];
      if (k === "internal" && inp.checked && !obj.converter) obj.converter = ((S.ui.auxInfo || {}).converters || [{}])[0].id;
    } else if (k === "name") obj.name = inp.value.trim() || obj.name;
    else if (["phases", "car"].includes(k)) obj[k] = Number(inp.value);
    else obj[k] = scalar(inp.value, obj[k]);
    auxChanged(); drawAux();
  }));
}

/* ================================================================== load table (REQ-AUX-013…019) */
page("aux.table", {
  layout: "wide",
  render(el) {
    auxSel();
    el.innerHTML = pageHead("Load table", "One row per load: units per car, power, cos φ and the utilisation factor of each car in the selected mode × case",
      `${comboPicker()}<button type="button" class="btn" id="atSys">Add system</button><button type="button" class="btn primary" id="atExport">Excel…</button>`) +
      '<div id="atBox"><p class="empty">Loading…</p></div>';
    $("atSys").onclick = () => {
      const nm = prompt("Name of the new system (a section of the table)", "New system");
      if (!nm || AUX().systems.includes(nm.trim())) return;
      AUX().systems.push(nm.trim()); auxChanged(); drawTable();
    };
    $("atExport").onclick = auxExport;
    drawTable();
  },
});

async function auxExport() {
  const b = await job("Building the Excel…", "/api/aux/export", { project: S.project });
  if (b) download(b, `${(S.project.project.name || "project").replace(/[^\w.-]+/g, "_")}_auxiliary_balance.xlsx`);
}

/* The single-line diagram of the first mode and case, drawn off-screen for the report (REQ-AUX-031). */
async function auxDiagramPng() {
  const a = AUX();
  const info = await api("/api/aux/info", { project: S.project, mode: (a.modes[0] || {}).id, case: (a.cases[0] || {}).id });
  if (!info.converters.length) return null;
  const host = document.createElement("div");
  host.style.cssText = "position:absolute;left:-20000px;top:0;width:3000px;height:2000px;";
  document.body.appendChild(host);
  try {
    host.innerHTML = auxDiagramSvg(info);
    host.querySelectorAll(".sel").forEach((e) => e.classList.remove("sel"));
    return await reportPngDataUrl(await reportSvg(host.querySelector("svg")));
  } finally { host.remove(); }
}

async function auxPdf() {
  const b = await busy("Writing the report…", async () => {
    let png = null;
    try { png = await auxDiagramPng(); } catch (e) { toast(`The diagram could not be drawn: ${e.message}`, true); }
    return api("/api/aux/pdf", { project: S.project, diagram_png: png });
  });
  if (b) download(b, `${(S.project.project.name || "project").replace(/[^\w.-]+/g, "_")}_auxiliary_balance_report.pdf`);
}

async function drawTable() {
  const info = await auxInfo();
  const box = $("atBox");
  if (!info || !box) return;
  const a = AUX(), u = auxSel(), names = carNames(), n = names.length;
  const rows = Object.fromEntries(info.evaluation.rows.map((r) => [r.id, r]));
  const key = `${u.mode}|${u.case}`;
  const own = (a.factors || {})[key] || {};
  const focus = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.k;
  const systems = [...a.systems, ...new Set(a.loads.filter((l) => !l.parent && !a.systems.includes(l.system)).map((l) => l.system || "Other"))];
  const totalOf = (l) => l.group ? subsOf(l.id).reduce((s, x) => s + ((rows[x.id] || {}).P_total_W || 0), 0) : ((rows[l.id] || {}).P_total_W || 0);
  const numIn = (k, v, w = 64, extra = "") => `<input type="text" class="${/^[ns]\|/.test(k) ? "txt" : ""}" data-k="${esc(k)}" value="${esc(v ?? "")}" style="width:${w}px" ${extra}>`;
  const unitsCells = (l) => names.map((_, i) => `<td class="c-units">${numIn(`u|${l.id}|${i + 1}`, (l.units || {})[String(i + 1)], 44, `aria-label="${esc(l.name)} units in ${esc(names[i])}" placeholder="·"`)}</td>`).join("");
  const factorCells = (l) => {
    const r = rows[l.id];
    return names.map((nm, i) => {
      const c = r && r.cars[i];
      if (!c || !(c.units > 0)) return '<td class="c-f na">—</td>';
      const mine = (own[l.id] || {})[String(i + 1)];
      const f = factorOf(l.id, i + 1);
      return `<td class="c-f${c.network === "disconnected" ? " disc" : c.network && c.network !== "unfed" ? "" : " unfed"}">${numIn(`f|${l.id}|${i + 1}`, mine ?? "", 46, `placeholder="${fmt(f.v, 2)}" aria-label="${esc(l.name)} factor in ${esc(nm)}"`)}<small>${esc(c.network && c.network !== "unfed" ? c.network : "not fed")}</small></td>`;
    }).join("");
  };
  let body = "";
  let grand = 0;
  for (const sys of systems) {
    const ls = a.loads.filter((l) => !l.parent && (l.system || "Other") === sys);
    let sub = 0;
    body += `<tr class="sys"><th colspan="${7 + 2 * n}"><span>${esc(sys)}</span><button type="button" class="btn small ghost" data-addload="${esc(sys)}">+ Load</button><button type="button" class="btn small ghost" data-addgroup="${esc(sys)}">+ Group</button>
      ${ls.length ? "" : `<button type="button" class="btn small ghost danger" data-delsys="${esc(sys)}">Remove system</button>`}</th></tr>`;
    for (const l of ls) {
      const tot = totalOf(l);
      sub += tot;
      if (l.group) {
        body += `<tr class="grp"><td><span class="id">${esc(l.id)}</span>${numIn(`n|${l.id}`, l.name, 180)}</td>${unitsCells(l)}<td colspan="4" class="muted">Group · ${subsOf(l.id).length} sub-loads</td>
          <td class="num">${kW(tot)}</td>${names.map(() => "<td></td>").join("")}<td></td></tr>`;
        for (const x of subsOf(l.id)) {
          const up = unitPower(x);
          body += `<tr class="subl"><td><span class="id">${esc(x.id)}</span>↳ ${numIn(`n|${x.id}`, x.name, 130)} × ${numIn(`q|${x.id}`, x.qty ?? 1, 36, 'aria-label="Quantity per group"')}</td>
            ${names.map((_, i) => `<td class="c-units ro">${fmt((Number(x.qty ?? 1)) * unitsIn(l, i + 1), 0)}</td>`).join("")}
            <td>${numIn(`p|${x.id}`, x.P_W, 70)}</td><td>${numIn(`c|${x.id}`, x.cos_phi, 50)}</td><td class="num">${fmt(up.S / 1e3, 2)}</td><td class="num">${fmt(up.Q / 1e3, 2)}</td>
            <td class="num">${kW((rows[x.id] || {}).P_total_W)}</td>${factorCells(x)}<td>${numIn(`s|${x.id}`, x.source, 110)}</td></tr>`;
        }
      } else {
        const up = unitPower(l);
        body += `<tr><td><span class="id">${esc(l.id)}</span>${numIn(`n|${l.id}`, l.name, 180)}${l.internal ? ' <span class="pill">internal</span>' : ""}</td>${unitsCells(l)}
          <td>${numIn(`p|${l.id}`, l.P_W, 70)}</td><td>${numIn(`c|${l.id}`, l.cos_phi, 50)}</td><td class="num">${fmt(up.S / 1e3, 2)}</td><td class="num">${fmt(up.Q / 1e3, 2)}</td>
          <td class="num">${kW(tot)}</td>${factorCells(l)}<td>${numIn(`s|${l.id}`, l.source, 110)}</td></tr>`;
      }
    }
    grand += sub;
    if (ls.length) body += `<tr class="tot"><td>Total ${esc(sys)}</td><td colspan="${n + 4}"></td><td class="num">${kW(sub)}</td><td colspan="${n + 1}"></td></tr>`;
  }
  const mName = (a.modes.find((m) => m.id === u.mode) || {}).name, cName = (a.cases.find((c) => c.id === u.case) || {}).name;
  box.innerHTML = `<div class="card flush"><div class="table-wrap"><table class="table edit aux-table">
    <thead><tr class="h1"><th rowspan="2">Load</th><th colspan="${n}" class="grp-h">Units per car</th><th rowspan="2">P (W) ${helpBtn("Power of one unit at nominal voltage.")}</th><th rowspan="2">cos φ</th><th rowspan="2" class="num">S (kVA)</th><th rowspan="2" class="num">Q (kvar)</th>
      <th rowspan="2" class="num">P total (kW) ${helpBtn("Σ units × P × factor over the cars, in the selected mode × case.")}</th><th colspan="${n}" class="grp-h accent">Factor · ${esc(mName)} × ${esc(cName)} ${helpBtn("Utilisation factor 0–1. An empty cell takes the value of the normal mode for this case (shown in grey), else 1. Under each factor: the converter feeding that car.")}</th><th rowspan="2">Source</th></tr>
    <tr class="h2">${names.map((nm) => `<th>${esc(nm)}</th>`).join("")}${names.map((nm) => `<th>${esc(nm)}</th>`).join("")}</tr></thead>
    <tbody>${body}<tr class="tot grand"><td>Total</td><td colspan="${n + 4}"></td><td class="num">${kW(grand)}</td><td colspan="${n + 1}"></td></tr></tbody></table></div></div>
    ${info.warnings.length ? `<div class="banner">${info.warnings.map(esc).join("<br>")}</div>` : ""}`;
  if (focus) { const f = box.querySelector(`[data-k="${CSS.escape(focus)}"]`); if (f) f.focus(); }
  box.querySelectorAll("[data-k]").forEach((inp) => inp.addEventListener("change", () => {
    const [t, id, car] = inp.dataset.k.split("|");
    const l = loadById(id);
    const v = inp.value.trim();
    if (t === "n") l.name = v || l.name;
    if (t === "u") { l.units = l.units || {}; if (!(Number(v) > 0)) delete l.units[car]; else l.units[car] = Number(v); }
    if (t === "q") l.qty = Number(v) || 0;
    if (t === "p") l.P_W = scalar(v, l.P_W);
    if (t === "c") l.cos_phi = scalar(v, l.cos_phi);
    if (t === "s") l.source = v;
    if (t === "f") {
      a.factors = a.factors || {};
      const fk = (a.factors[key] = a.factors[key] || {});
      fk[id] = fk[id] || {};
      const x = Number(v);
      if (v === "") delete fk[id][car];
      else if (!(x >= 0 && x <= 1)) { toast("The factor must be between 0 and 1", true); inp.value = ""; return; }
      else fk[id][car] = x;
      if (!Object.keys(fk[id]).length) delete fk[id];
    }
    auxChanged();
    drawTable();
  }));
  box.querySelectorAll("[data-addload],[data-addgroup]").forEach((b) => b.onclick = () => {
    const sys = b.dataset.addload || b.dataset.addgroup;
    if (!a.systems.includes(sys)) a.systems.push(sys);
    if (b.dataset.addload) a.loads.push({ id: auxNewId("L"), name: "New load", system: sys, units: { 1: 1 }, P_W: 1000, cos_phi: 0.9, source: "" });
    else { const g = auxNewId("G"); a.loads.push({ id: g, name: "New group", system: sys, group: true, units: { 1: 1 } }, { id: auxNewId("L"), name: "Sub-load", parent: g, qty: 1, P_W: 1000, cos_phi: 0.9, source: "" }); }
    auxChanged(); drawTable();
  });
  box.querySelectorAll("[data-delsys]").forEach((b) => b.onclick = () => { a.systems = a.systems.filter((x) => x !== b.dataset.delsys); auxChanged(); drawTable(); });
}

/* ================================================================== modes and cases (REQ-AUX-020…023) */
page("aux.modes", {
  render(el) {
    const a = AUX();
    const convs = S.project.architecture.nodes.filter((x) => x.type === "aux_converter");
    el.innerHTML = pageHead("Modes and cases", "Every mode × case is one combination of the balance") + `
      <div class="card"><div class="card-head"><span class="card-title">Modes</span><span class="muted">Converters out of service and K_AUX couplers</span><span class="grow"></span>
          <button type="button" class="btn small" id="amAuto" ${convs.length < 2 ? "disabled" : ""}>One mode per converter out</button><button type="button" class="btn small" id="amAdd">Add mode</button></div>
        <div class="table-wrap"><table class="table edit"><thead><tr><th>Mode</th>${convs.map((c) => `<th class="ctr">${esc(c.name)} out</th>`).join("")}
          ${a.couplers.map((k) => `<th class="ctr">${esc(k.name || k.id)}</th>`).join("")}<th></th></tr></thead><tbody>
          ${a.modes.map((m, i) => `<tr><td><span class="id">${esc(m.id)}</span><input type="text" data-am="${i}|name" value="${esc(m.name)}" aria-label="Mode name"></td>
            ${convs.map((c) => `<td class="ctr"><input type="checkbox" data-amc="${i}|${esc(c.id)}" ${(m.converters_out || []).includes(c.id) ? "checked" : ""} aria-label="${esc(c.name)} out in ${esc(m.name)}"></td>`).join("")}
            ${a.couplers.map((k) => `<td class="ctr"><select data-amk="${i}|${esc(k.id)}" aria-label="${esc(k.name)} in ${esc(m.name)}"><option value="open">Open</option><option value="closed" ${kClosed(m, k) ? "selected" : ""}>Closed</option></select></td>`).join("")}
            <td><button type="button" class="btn small danger" data-amdel="${i}" ${a.modes.length < 2 ? "disabled" : ""} aria-label="Remove mode ${esc(m.name)}">×</button></td></tr>`).join("")}
        </tbody></table></div>
        <p class="hint">The first mode is the reference: factors left empty in another mode take its value for the same case.${a.couplers.length ? "" : " K_AUX contactors are added in the diagram."}</p></div>
      <div class="grid-2">
        <div class="card"><div class="card-head"><span class="card-title">Cases</span><span class="grow"></span><button type="button" class="btn small" id="acAdd">Add case</button></div>
          <div class="table-wrap"><table class="table edit"><thead><tr><th>Case</th><th>Description</th><th></th></tr></thead><tbody>
          ${a.cases.map((c, i) => `<tr><td><span class="id">${esc(c.id)}</span><input type="text" data-ac="${i}|name" value="${esc(c.name)}" aria-label="Case name"></td>
            <td><input type="text" data-ac="${i}|description" value="${esc(c.description || "")}" aria-label="Description"></td>
            <td><button type="button" class="btn small danger" data-acdel="${i}" ${a.cases.length < 2 ? "disabled" : ""} aria-label="Remove case">×</button></td></tr>`).join("")}</tbody></table></div>
          <p class="hint">Typical cases: summer, winter, pre-heating, stabling.</p></div>
        <div class="card"><div class="card-head"><span class="card-title">Systems</span><span class="muted">Sections of the load table, in order</span></div>
          <ul class="sys-list">${a.systems.map((s, i) => `<li><input type="text" data-sys="${i}" value="${esc(s)}" aria-label="System name"><button type="button" class="btn small ghost" data-sysup="${i}" ${i ? "" : "disabled"} aria-label="Move up">↑</button>
            <span class="muted">${a.loads.filter((l) => !l.parent && l.system === s).length} loads</span></li>`).join("")}</ul>
          <div class="row"><button type="button" class="btn small" id="asAdd">Add system</button></div></div>
      </div>`;
    const done = () => { auxChanged(); refresh(); };
    el.querySelectorAll("[data-am]").forEach((i) => i.onchange = () => { const [k, f] = i.dataset.am.split("|"); a.modes[k][f] = i.value.trim() || a.modes[k][f]; done(); });
    el.querySelectorAll("[data-amc]").forEach((i) => i.onchange = () => {
      const [k, c] = i.dataset.amc.split("|");
      const m = a.modes[k];
      m.converters_out = (m.converters_out || []).filter((x) => x !== c);
      if (i.checked) m.converters_out.push(c);
      done();
    });
    el.querySelectorAll("[data-amk]").forEach((i) => i.onchange = () => { const [k, c] = i.dataset.amk.split("|"); a.modes[k].couplers = { ...(a.modes[k].couplers || {}), [c]: i.value }; done(); });
    el.querySelectorAll("[data-amdel]").forEach((b) => b.onclick = () => {
      const m = a.modes.splice(Number(b.dataset.amdel), 1)[0];
      for (const k of Object.keys(a.factors || {})) if (k.startsWith(m.id + "|")) delete a.factors[k];
      done();
    });
    $("amAdd").onclick = () => { a.modes.push({ id: auxNewId("M"), name: "New mode", converters_out: [], couplers: {} }); done(); };
    if ($("amAuto")) $("amAuto").onclick = () => {
      for (const c of convs) {
        if (a.modes.some((m) => (m.converters_out || []).length === 1 && m.converters_out[0] === c.id)) continue;
        a.modes.push({ id: `${c.id}_out`.replace(/[^\w]/g, "_"), name: `${c.name} out`, converters_out: [c.id],
          couplers: Object.fromEntries(a.couplers.map((k) => [k.id, "closed"])) });
      }
      done();
    };
    el.querySelectorAll("[data-ac]").forEach((i) => i.onchange = () => { const [k, f] = i.dataset.ac.split("|"); a.cases[k][f] = f === "name" ? (i.value.trim() || a.cases[k][f]) : i.value; done(); });
    el.querySelectorAll("[data-acdel]").forEach((b) => b.onclick = () => {
      const c = a.cases.splice(Number(b.dataset.acdel), 1)[0];
      for (const k of Object.keys(a.factors || {})) if (k.endsWith("|" + c.id)) delete a.factors[k];
      done();
    });
    $("acAdd").onclick = () => { a.cases.push({ id: auxNewId("C"), name: "New case" }); done(); };
    el.querySelectorAll("[data-sys]").forEach((i) => i.onchange = () => {
      const old = a.systems[i.dataset.sys], nw = i.value.trim();
      if (!nw) return;
      a.systems[i.dataset.sys] = nw;
      for (const l of a.loads) if (l.system === old) l.system = nw;
      done();
    });
    el.querySelectorAll("[data-sysup]").forEach((b) => b.onclick = () => { const i = Number(b.dataset.sysup); [a.systems[i - 1], a.systems[i]] = [a.systems[i], a.systems[i - 1]]; done(); });
    $("asAdd").onclick = () => { a.systems.push(`System ${a.systems.length + 1}`); done(); };
  },
});

/* ================================================================== results (REQ-AUX-024…029) */
page("aux.results", {
  layout: "wide",
  render(el) {
    auxSel();
    el.innerHTML = pageHead("Results", "Load of every auxiliary converter against its rating, for each mode × case",
      '<button type="button" class="btn" id="arExport">Excel…</button><button type="button" class="btn primary" id="arPdf">Report (PDF)…</button>') + '<div id="arBox"><p class="empty">Calculating…</p></div>';
    $("arExport").onclick = auxExport;
    $("arPdf").onclick = auxPdf;
    drawResults();
  },
});

function utilCell(c) {
  if (c.out) return '<td class="u-cell out">out</td>';
  const p = c.util_pct ?? Math.round((c.utilisation || 0) * 100);
  const cls = !c.pass || p > 100 ? "bad" : p > 90 ? "warn" : "ok";
  return `<td class="u-cell ${cls}"><span class="u-bar"><i style="width:${Math.min(100, p)}%"></i></span><b>${p} %</b><small>${fmt(c.S_kVA ?? (c.S_VA / 1e3), 1)} kVA</small></td>`;
}

async function drawResults() {
  const info = await auxInfo();
  const box = $("arBox");
  if (!info || !box) return;
  const a = AUX(), u = auxSel();
  if (!info.converters.length) {
    box.innerHTML = emptyState("Nothing to balance yet", "Add auxiliary converters in the power architecture and loads in the diagram or the load table.",
      '<button type="button" class="btn primary" data-route="arch">Open the power architecture</button>');
    return;
  }
  const convs = info.converters;
  const mN = (id) => (a.modes.find((m) => m.id === id) || {}).name || id, cN = (id) => (a.cases.find((c) => c.id === id) || {}).name || id;
  const worst = Math.max(0, ...info.summary.flatMap((r) => r.converters.filter((c) => !c.out).map((c) => c.util_pct)));
  const fails = info.summary.filter((r) => r.converters.some((c) => !c.pass) || r.unfed).length;
  const ev = info.evaluation;
  box.innerHTML = `<div class="kpis">${kpi(info.summary.length, "combinations")}${kpi(worst + " %", "worst utilisation", worst > 100 ? "bad" : worst > 90 ? "warn" : "ok")}
      ${kpi(fails, "combinations with warnings", fails ? "bad" : "ok")}${kpi(convs.length, "converters")}</div>
    <div class="card flush"><div class="card-head pad"><span class="card-title">Utilisation per combination</span><span class="muted">Click a row for its detail</span></div>
      <div class="table-wrap"><table class="table matrix"><thead><tr><th>Mode</th><th>Case</th>${convs.map((c) => `<th>${esc(c.name)}<small>${kW(c.S_VA, 0)} kVA</small></th>`).join("")}<th class="num">Not fed</th></tr></thead>
      <tbody>${info.summary.map((r) => `<tr class="${r.mode === u.mode && r.case === u.case ? "on" : ""}" data-combo="${esc(r.mode)}|${esc(r.case)}" tabindex="0">
        <td><b>${esc(mN(r.mode))}</b></td><td>${esc(cN(r.case))}</td>${r.converters.map(utilCell).join("")}<td class="num ${r.unfed ? "bad-t" : ""}">${r.unfed || "—"}</td></tr>`).join("")}</tbody></table></div></div>
    <h2 class="group-title">${esc(mN(u.mode))} × ${esc(cN(u.case))}</h2>
    <div class="grid-2">
      <div class="card"><div class="card-head"><span class="card-title">Converters</span></div><div class="table-wrap"><table class="table">
        <thead><tr><th>Converter</th><th class="num">P (kW)</th><th class="num">Q (kvar)</th><th class="num">S (kVA)</th><th class="num">cos φ</th><th class="num">Rating (kVA)</th><th class="num">Margin</th><th></th></tr></thead>
        <tbody>${ev.converters.map((c) => `<tr><td><b>${esc(c.name)}</b>${(c.warnings || []).length ? `<br><small class="muted">${c.warnings.map(esc).join(" · ")}</small>` : ""}</td>
          <td class="num">${kW(c.P_W)}</td><td class="num">${kW(c.Q_var)}</td><td class="num">${kW(c.S_VA)}</td><td class="num">${fmt(c.cos_phi, 2)}</td><td class="num">${kW(c.S_rated_VA, 0)}</td>
          <td class="num">${c.out ? "—" : fmt(c.margin_pct, 0) + " %"}</td><td>${c.out ? '<span class="tag">Out</span>' : badge(c.pass)}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Buses</span></div><div class="table-wrap"><table class="table">
        <thead><tr><th>Bus</th><th class="num">P (kW)</th><th class="num">Q (kvar)</th><th class="num">S (kVA)</th><th>Fed by</th></tr></thead>
        <tbody>${ev.buses.map((b) => { const f = ev.feeding[b.id]; return `<tr><td>${esc(b.name)}</td><td class="num">${kW(b.P_W)}</td><td class="num">${kW(b.Q_var)}</td><td class="num">${kW(b.S_VA)}</td>
          <td>${f === undefined ? '<span class="muted">sub-bus</span>' : f.length ? esc(f.map((id) => (convs.find((c) => c.id === id) || { name: id }).name).join(", ")) : '<span class="bad-t">not fed</span>'}</td></tr>`; }).join("")}</tbody></table></div></div>
    </div>
    ${ev.unfed.length ? `<div class="card"><div class="card-head"><span class="card-title">Loads not fed in this mode (${ev.unfed.length})</span></div><ul class="warn-list">${ev.unfed.map((x) => `<li>${esc(typeof x === "string" ? x : `${x.load} · ${carNames()[(x.car || 1) - 1] || ""} — ${x.reason || ""}`)}</li>`).join("")}</ul></div>` : ""}
    ${(ev.parallel || []).length ? `<div class="banner">Converters in parallel in this mode (closed K_AUX): ${ev.parallel.map((g) => esc(g.join(" + "))).join("; ")}. Allowed and evaluated; check that the converters can work in parallel.</div>` : ""}
    ${info.warnings.length ? `<div class="banner">${info.warnings.map(esc).join("<br>")}</div>` : ""}`;
  box.querySelectorAll("[data-combo]").forEach((tr) => {
    const pick = () => { const [m, c] = tr.dataset.combo.split("|"); u.mode = m; u.case = c; drawResults(); };
    tr.onclick = pick;
    tr.onkeydown = (e) => { if (e.key === "Enter") pick(); };
  });
}
