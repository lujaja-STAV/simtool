/* General pages: project and vehicle layout, power architecture, reserved modules and about. */
"use strict";

/* Vehicle information from the server (layout drawing, motors, failure choices), cached per change. */
async function vehicleInfo(force = false) {
  const c = S.cache["veh.info"];
  if (c && !c.stale && !force) return c.data;
  try {
    const r = await api("/api/vehicle/info", { project: S.project });
    S.cache["veh.info"] = { data: r, stale: false };
    return r;
  } catch (e) { toast(e.message, true); return null; }
}

/* ================================================================== side view of the vehicle */
function trainSvg(info, opts = {}) {
  // the first row on the right (REQ-VEH-099): the vehicle is drawn mirrored, last car, bogie and axle first
  const cars = [...(info.cars || [])].reverse().map((c) => ({ ...c, bogies: [...c.bogies].reverse().map((b) => ({ ...b, axles: [...b.axles].reverse() })) }));
  const axW = 34, bogGap = 70, H = 170;
  let x = 10, s = "";
  const W = cars.reduce((w, c) => w + Math.max(150, c.bogies.length * (c.bogies[0] ? c.bogies[0].axles.length : 2) * axW + (c.bogies.length + 1) * bogGap) + 8, 20);
  cars.forEach((c, ci) => {
    const nb = c.bogies.length;
    const naxMax = Math.max(1, ...c.bogies.map((b) => b.axles.length));
    const w = Math.max(150, nb * naxMax * axW + (nb + 1) * bogGap);
    const y0 = 36;
    const hasPant = (c.components || []).some((n) => /pantograph/i.test(n));
    s += `<rect x="${x}" y="${y0}" width="${w}" height="62" rx="${ci === 0 || ci === cars.length - 1 ? 18 : 6}" fill="var(--surface)" stroke="#3B4250" stroke-width="1.6"/>`;
    for (let k = 0; k < Math.floor((w - 40) / 34); k++) s += `<rect x="${x + 20 + k * 34}" y="${y0 + 12}" width="24" height="20" rx="3" fill="#DCE6F5"/>`;
    s += `<text x="${x + w / 2}" y="${y0 + 52}" text-anchor="middle" font-size="12" font-weight="600" fill="var(--ink)">${esc(c.name)}</text>`;
    if (hasPant) s += `<path d="M${x + w / 2 - 22},${y0} l14,-20 l16,0 l-14,20 M${x + w / 2 - 14},${y0 - 22} h40" fill="none" stroke="#3B4250" stroke-width="2"/>`;
    const auxN = (c.components || []).filter((n) => !/pantograph/i.test(n));
    if (auxN.length) s += `<text x="${x + 10}" y="${y0 - 6}" font-size="10" fill="#6150D6">${esc(auxN.join(" · "))}</text>`;
    c.bogies.forEach((b, bi) => {
      const span = b.axles.length * axW;
      const bx = x + bogGap + bi * ((w - 2 * bogGap - span) / Math.max(1, nb - 1) || 0) + (nb === 1 ? (w - 2 * bogGap - span) / 2 : 0);
      s += `<rect x="${bx - 6}" y="${y0 + 66}" width="${span + 12}" height="12" rx="4" fill="#5A6270"/>`;
      if (b.friction) s += `<text x="${bx + span / 2}" y="${y0 + 108}" text-anchor="middle" font-size="9" fill="#B42318">● friction</text>`;
      b.axles.forEach((a, ai) => {
        const cx = bx + axW / 2 + ai * axW;
        const mot = !!a.motor;
        s += `<circle cx="${cx}" cy="${y0 + 84}" r="12" fill="${mot ? "var(--primary)" : "#fff"}" stroke="${mot ? "var(--primary)" : "#5A6270"}" stroke-width="2"><title>${esc(a.id)}${mot ? " · " + esc(a.motor) : " · trailer axle"}</title></circle>`;
        if (opts.labels !== false) s += `<text x="${cx}" y="${y0 + 120}" text-anchor="middle" font-size="9" font-family="var(--mono)" fill="#5A6270">${esc(a.id)}</text>`;
      });
    });
    x += w + 8;
  });
  s += `<line x1="0" y1="${36 + 96}" x2="${W}" y2="${36 + 96}" stroke="#8A929E" stroke-width="2"/>`;
  if (opts.legend === false) return `<svg class="train" viewBox="0 0 ${W} ${H}" role="img" aria-label="Vehicle layout">${s}</svg>`;
  return `<svg class="train" viewBox="0 0 ${W} ${H}" role="img" aria-label="Vehicle layout">${s}</svg>
    <div class="legend"><span><i style="background:var(--primary);border-radius:50%"></i>Motored axle</span><span><i style="background:#fff;border:2px solid #5A6270;border-radius:50%"></i>Trailer axle</span>
    <span class="muted">Motored axles come from the wheelsets driven by a motor in the architecture.</span></div>`;
}

/* ================================================================== start screen (REQ-GEN-009, GEN-013) */
const MOD_ICONS = {
  vehicle: '<path d="M4 15V8a3 3 0 013-3h10a3 3 0 013 3v7M4 15h16M4 15l-1 3M20 15l1 3M8 9h3M13 9h3"/><circle cx="8" cy="19" r="1.6"/><circle cx="16" cy="19" r="1.6"/>',
  perf: '<path d="M3 20h18M5 16l4-5 4 3 6-8"/><circle cx="19" cy="6" r="1.6"/>',
  aux: '<path d="M12 3v5M5 8h14M7 8v5M12 8v5M17 8v5M5 13h4M10 13h4M15 13h4M7 13v4M12 13v4M17 13v4"/>',
  harm: '<path d="M2 12c2-6 4-6 6 0s4 6 6 0 4-6 6 0"/><path d="M2 20h20"/>',
  thermal: '<path d="M12 3a2 2 0 012 2v9a4 4 0 11-4 0V5a2 2 0 012-2zM12 10v7"/>',
  battery: '<rect x="3" y="7" width="16" height="11" rx="2"/><path d="M21 10v5M7 12.5h4M9 10.5v4"/>',
  sch: '<path d="M4 6h5v4H4zM15 14h5v4h-5zM9 8h3v8h3M4 16h5M6.5 10v6"/>',
};
const modIcon = (id, size = 22) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${MOD_ICONS[id] || ""}</svg>`;

function moduleStats(id) {
  const P = S.project, v = P.vehicle, perf = P.performance, aux = P.auxiliaries || {}, h = P.harmonics;
  const nodes = P.architecture.nodes;
  switch (id) {
    case "vehicle": return `${v.layout.cars.length} cars · ${nodes.length} components · ${(v.modes || []).length} modes`;
    case "perf": return `${(perf.tracks || []).length} routes · ${(perf.cases || []).length} cases · ${(perf.requirements || []).length} static requirements`;
    case "aux": return `${nodes.filter((n) => n.type === "aux_converter").length} converters · ${(aux.loads || []).filter((l) => !l.parent).length} loads · ${(aux.modes || []).length} modes × ${(aux.cases || []).length} cases`;
    case "harm": return h ? `${(h.elements || []).length} network elements · ${(P.emc.requirements || []).length} EMC requirements` : "no network defined yet";
    case "sch": { const s = P.schematics || {}, r = (s.revisions || []).slice(-1)[0]; return r ? `revision ${r.label} · ${new Set(r.files.map((f) => f.car)).size} cars · ${(s.loads || []).length} loads` : "no lists imported yet"; }
    default: return "";
  }
}

/* Getting started: each step is checked from the project itself. */
function gettingStarted() {
  const P = S.project, nodes = P.architecture.nodes;
  const axles = Object.values(P.vehicle.axles || {});
  return [
    ["Describe the cars, bogies and axles", P.vehicle.layout.cars.length > 0 && axles.length > 0, "veh.layout"],
    ["Draw the power architecture with its motors", nodes.some((n) => n.type === "traction_motor"), "arch"],
    ["Enter the axle masses", axles.some((a) => Object.values(a.mass_t || {}).some((m) => Number(m) > 0)), "veh.masses"],
    ["Load the routes (track data Excel)", (P.performance.tracks || []).length > 0, "perf.lines"],
    ["Define and run simulation cases", (P.performance.cases || []).length > 0, "perf.cases"],
    ["Enter the motor loss data and check its temperatures", nodes.some((n) => n.type === "traction_motor" && ((n.params || {}).loss_data || {}).motor), "perf.case"],
    ...(devModules() ? [["Fill in the auxiliary loads", ((P.auxiliaries || {}).loads || []).length > 0, "aux.table"]] : []),
    ["Add your company logo and colours", !!S.hasLogo, "settings"],
    ["Connect simtool to Claude (optional)", !!(S.claude && S.claude.connected), "claude"],
  ];
}

function relTime(t) {
  const d = (Date.now() / 1000 - t);
  if (d < 90) return "just now";
  if (d < 3600) return `${Math.round(d / 60)} min ago`;
  if (d < 86400) return `${Math.round(d / 3600)} h ago`;
  return new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/* ================================================================== welcome screen (REQ-GEN-039, REQ-GEN-082) */
/* A band across the whole width: the welcome images fill it edge to edge, blended into the primary colour from the
   left where the name sits (one after another with a cross-fade when there are several); without images, the 3D
   picture of the last recent project's vehicle. The three actions overlap its lower edge; the recent projects follow
   as cards. */
const WELCOME_ICONS = {
  open: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  example: '<path d="M12 3l2.6 5.6 6 .7-4.5 4.1 1.2 6L12 16.5 6.7 19.4l1.2-6L3.4 9.3l6-.7z"/>',
  new: '<path d="M12 5v14M5 12h14"/>',
};
function welcomeAct(act, title, text, primary) {
  return `<button type="button" class="wl-act${primary ? " primary" : ""}" data-act="${act}">
    <span class="wl-ic" aria-hidden="true"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${WELCOME_ICONS[act]}</svg></span>
    <b>${title}</b><span>${text}</span></button>`;
}
page("welcome", {
  render(el) {
    const t = S.theme || {}, name = t.product_name || "SimTool";
    const imgs = S.welcome || [];
    clearInterval(S.welcomeT);
    el.innerHTML = `<section class="wl-hero no-invert${imgs.length ? " has-photo" : ""}" aria-label="Welcome">
        <div class="wl-media" id="wlMedia">${imgs.map((n, i) => `<img class="wl-photo${i === 0 ? " on" : ""}" src="/branding/welcome/${encodeURIComponent(n)}?v=${S.logoV || 0}" alt="">`).join("")}</div>
        <div class="wl-shade" aria-hidden="true"></div>
        <div class="wl-text">
          <h1>${esc(name)}</h1>
          <p class="wl-sub">Electrical modelling of railway vehicles: one vehicle model, every analysis.</p>
          <span class="wl-ver">Version ${esc(S.info.version)}</span>
        </div>
        ${S.hasLogo ? `<div class="wl-logo">${logoHtml()}</div>` : ""}
      </section>
      <div class="wl-body">
        <div class="wl-acts">
          ${welcomeAct("open", "Open existing project", "A project file (.simtool, or .yaml of earlier versions) on this computer", true)}
          ${welcomeAct("example", "Open example project", "A complete invented vehicle to try every module")}
          ${welcomeAct("new", "Create new project", "Choose the vehicle type and start from it")}
        </div>
        ${typeof tourOffered === "function" && tourOffered() ? `<div class="welcome-tour"><span><b>New to simtool?</b> A five-step tour on the example project shows the essentials.</span>
          <button type="button" class="btn primary" data-act="tour">Take the tour</button><button type="button" class="btn ghost" data-act="tour-no">No, thanks</button></div>` : ""}
        <div class="welcome-recent"><h2 class="wl-h2">Recent projects</h2><div id="recentBox"><p class="hint">Loading…</p></div></div>
      </div>`;
    if (imgs.length > 1 && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      let k = 0;
      S.welcomeT = setInterval(() => {
        const ph = document.querySelectorAll("#wlMedia .wl-photo");
        if (!ph.length) { clearInterval(S.welcomeT); return; }
        ph[k % ph.length].classList.remove("on"); k++; ph[k % ph.length].classList.add("on");
      }, 8000);
    }
    recentList().then((list) => {
      if (imgs.length || !$("wlMedia")) return;
      if (typeof welcomeTrain3d === "function") welcomeTrain3d($("wlMedia"), list || []);
    });
  },
});

/* Thumbnail of a vehicle (REQ-GEN-070): per car, per bogie, 1 = motored axle. */
function trainThumb(th) {
  if (th && !Array.isArray(th)) th = th.axles;                     // REQ-GEN-078: {axles, type, livery, …}
  if (!Array.isArray(th) || !th.length) return `<span class="r-thumb none" aria-hidden="true">${modIcon("vehicle", 18)}</span>`;
  th = [...th].reverse().map((c) => [...c].reverse().map((b) => [...b].reverse()));   // first row on the right (REQ-VEH-099)
  const cw = (c) => Math.max(34, c.reduce((n, b) => n + b.length, 0) * 9 + (c.length + 1) * 6);
  const W = th.reduce((w, c) => w + cw(c) + 3, 1), H = 30;
  let x = 1, s = "";
  th.forEach((c, i) => {
    const w = cw(c), last = i === th.length - 1;
    s += `<rect x="${x}" y="3" width="${w}" height="15" rx="${i === 0 || last ? 6 : 2}" class="t-car"/>`;
    const nb = c.length, span = (b) => b.length * 9;
    c.forEach((b, bi) => {
      const bx = nb === 1 ? x + (w - span(b)) / 2 : x + 5 + bi * ((w - 10 - span(b)) / Math.max(1, nb - 1));
      b.forEach((m, ai) => { s += `<circle cx="${(bx + 4.5 + ai * 9).toFixed(1)}" cy="23" r="3.6" class="${m ? "t-mot" : "t-tr"}"/>`; });
    });
    x += w + 3;
  });
  return `<svg class="r-thumb" viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMinYMid meet" aria-hidden="true"><line x1="0" y1="27.5" x2="${W}" y2="27.5" class="t-rail"/>${s}</svg>`;
}

/* List of recent projects: opens the one clicked (start and welcome screens). */
function recentFolder(path) {
  if (!path) return "";
  const i = Math.max(path.lastIndexOf("/"), path.lastIndexOf("\\"));
  return i > 0 ? path.slice(0, i) : path;
}
function recentList() {
  return api("/api/recent").then((r) => { recentRender(r.recent); return r.recent; })
    .catch(() => { const box = $("recentBox"); if (box) box.innerHTML = '<p class="hint">Not available.</p>'; return []; });
}
/* Recent projects (REQ-GEN-036/070/075): thumbnail, name, folder of the file, summary, when; «×» removes it from the
   list (the file itself is never deleted) with «Undo». */
function recentRender(list) {
  const box = $("recentBox");
  if (!box) return;
  const short = (p) => (p.length > 64 ? "…" + p.slice(-63) : p);
  box.innerHTML = list.length ? `<ul class="recent">${list.map((x) => {
    const dir = recentFolder(x.path);
    return `<li><button type="button" class="has-thumb" data-recent="${esc(x.file)}">${trainThumb(x.thumb)}
      <span class="r-name">${esc(x.name)}</span>
      <span class="r-path${dir ? "" : " none"}" ${dir ? `title="${esc(x.path)}"` : ""}>${dir ? esc(short(dir)) : "not saved to a file"}</span>
      <span class="r-sub">${esc(x.summary || "")}</span><span class="r-time">${relTime(x.time)}</span></button>
      <button type="button" class="r-x" data-recent-x="${esc(x.file)}" title="Remove from the list (the file is not deleted)" aria-label="Remove ${esc(x.name)} from the recent projects">×</button></li>`;
  }).join("")}</ul>`
    : '<p class="hint">Projects you open or save appear here.</p>';
  if (list.length && typeof recentThumbs3d === "function") recentThumbs3d(box, list);
  box.querySelectorAll("[data-recent]").forEach((b) => b.onclick = async () => {
    if (!confirmDiscard()) return;
    const o = await busy("Opening…", () => api("/api/recent/open", { file: b.dataset.recent }));
    if (o) { setProject(o.project, o.filename, o.path); showNotes(o.notes, o.path ? `Opened ${o.path}` : ""); }
  });
  box.querySelectorAll("[data-recent-x]").forEach((b) => b.onclick = async () => {
    try {
      const r = await api("/api/recent/forget", { file: b.dataset.recentX });
      recentRender(r.recent);
      toast(`«${r.removed}» removed from the recent projects (the file is not deleted)`, "info", 7000,
        { label: "Undo", fn: async () => { try { recentRender((await api("/api/recent/undo", {})).recent); } catch (e) { toast(e.message, true); } } });
    } catch (e) { toast(e.message, true); }
  });
}

/* ================================================================== start screen of a project (REQ-GEN-068) */
/* The project at a glance: a banner with the vehicle, one card per module with its state and key results, then the
   getting-started list, the Claude assistant, the recent projects and the project data. */
const HOME_TINT = { vehicle: "var(--primary)", perf: "var(--bond, #12866B)" };

function homeBars(vals, hi) {
  const w = 240, h = 42, m = Math.max(...vals, 1e-9), bw = w / vals.length;
  return `<svg class="hm-bars" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">${vals.map((v, i) => {
    const bh = Math.max(2, h * Math.max(0, v) / m);
    return `<rect x="${(i * bw + 1).toFixed(1)}" y="${(h - bh).toFixed(1)}" width="${Math.max(1, bw - 2).toFixed(1)}" height="${bh.toFixed(1)}" rx="2" class="${i === hi ? "hi" : ""}"/>`;
  }).join("")}</svg>`;
}

/* State of a module in words: [kind, text] with kind ok / warn / bad / na. */
function homeState(m, steps) {
  const st = moduleState(m);
  if (m.id === "vehicle") {
    const ok = steps.slice(0, 3).every((x) => x[1]);
    return ok ? ["ok", "Complete"] : ["warn", "To complete"];
  }
  if (!st) return ["na", "Not run yet"];
  if (st.k === "error") return ["bad", "Results with errors"];
  if (st.k === "stale") return ["warn", "Out of date: the data changed"];
  return ["ok", "Results up to date"];
}

/* Key figures of a module: [[value, label]…] and an optional extra line (small chart or a note). */
function homeFigures(id) {
  const P = S.project, nodes = P.architecture.nodes, perf = P.performance;
  const motors = nodes.filter((n) => n.type === "traction_motor");
  if (id === "vehicle") {
    return { nums: [[P.vehicle.layout.cars.length, "cars"], [nodes.length, "components"], [(P.vehicle.modes || []).length, "modes"]] };
  }
  if (id === "perf") {
    const st = S.cache["perf.static"], rs = S.cache["perf.results"];
    const req = st && st.data ? [`${st.data.n_pass}/${st.data.n_total}`, "requirements met", st.data.n_pass < st.data.n_total ? "bad" : ""] : [(perf.requirements || []).length, "static requirements"];
    const ok = rs && rs.data ? rs.data.cases.filter((c) => !c.error) : [];
    if (!ok.length) return { nums: [req, [(perf.cases || []).length, "cases"], [(perf.tracks || []).length, "routes"]], note: "Run the cases to see the energy and the line current here." };
    const E = ok.map((c) => c.E_line_net_kWh || 0), I = ok.map((c) => c.I_line_max_A || 0);
    const iE = E.indexOf(Math.max(...E)), iI = I.indexOf(Math.max(...I)), lim = ok[iI].I_limit_A;
    const pct = lim ? Math.round(100 * I[iI] / lim) : null;
    /* REQ-PERF-088: the highest winding temperature, once the temperatures of all cases have been calculated */
    const temp = homeTempFigure();
    const energy = temp.length ? [] : [[fmt(E[iE], 0), `kWh highest (${ok[iE].id})`]];      // one row of three (REQ-GEN-056): the chart keeps the energy
    return { nums: [req, ...energy, [fmt(I[iI], 0), pct != null ? `A highest, ${pct} % of the limit` : "A highest line current", pct != null && pct > 100 ? "bad" : ""], ...temp],
      chart: `<div class="hm-chart"><span>Net line energy per case</span>${homeBars(E, iE)}</div>` };
  }
  return { nums: [] };
}

/* REQ-PERF-088/098: the highest motor winding or battery cell temperature of all cases, whichever is closer to its limit */
function homeTempFigure() {
  const live = (k) => { const c = S.cache[k]; return c && c.data && !c.stale ? c.data : null; };
  const m = live("thermal.run"), b = live("thermal.battery"), cand = [];
  const mc = m ? (m.cases || []).filter((c) => !c.error && c.winding_max_C != null) : [];
  if (mc.length) {
    const c = mc.reduce((a, x) => x.winding_max_C > a.winding_max_C ? x : a), lim = (m.limits || {}).winding;
    cand.push({ T: c.winding_max_C, lim, what: "winding", id: c.id });
  }
  const bc = b ? (b.cases || []).filter((c) => !c.error && c.cell_max_C != null) : [];
  if (bc.length) {
    const c = bc.reduce((a, x) => x.cell_max_C > a.cell_max_C ? x : a), lim = (c.limits || {}).cell;
    cand.push({ T: c.cell_max_C, lim, what: "battery cell", id: c.id });
  }
  if (!cand.length) return [];
  const margin = (x) => x.lim != null ? x.lim - x.T : Infinity;
  const t = cand.reduce((a, x) => margin(x) < margin(a) ? x : a);
  return [[fmt(t.T, 0), `°C highest ${t.what} (${t.id})${t.lim != null ? `, limit ${fmt(t.lim, 0)}` : ""}`, t.lim != null && t.T > t.lim ? "bad" : ""]];
}

function homeContinue() {
  let r = null;
  try { r = localStorage.getItem("simtool.last"); } catch (_) { /* no storage */ }
  const m = r && MODULES.find((x) => !x.hidden && moduleOpen(x) && x.pages.some((p) => p[0] === r));
  const pg = m && m.pages.find((p) => p[0] === r);
  return pg ? { route: r, label: pg[1] } : { route: "veh.layout", label: "Vehicle layout" };
}

page("home", {
  render(el) {
    const P = S.project, t = S.theme || {};
    const steps = gettingStarted();
    const done = steps.filter((x) => x[1]).length, next = steps.find((x) => !x[1]);
    const nodes = P.architecture.nodes, perf = P.performance;
    const rev = (perf.revisions || []).slice(-1)[0];
    const chips = [[P.vehicle.layout.cars.length, "cars"], [Object.keys(P.vehicle.axles || {}).length, "axles"],
      [nodes.filter((n) => n.type === "traction_motor").length, "traction motors"], [(perf.tracks || []).length, "routes"], [(perf.cases || []).length, "simulation cases"]];
    const cont = homeContinue();
    const mods = MODULES.filter((m) => !m.hidden && moduleOpen(m) && !m.hold);
    const later = MODULES.filter((m) => !m.hidden && (!moduleOpen(m) || m.hold));
    const card = (m) => {
      const [k, txt] = homeState(m, steps), f = homeFigures(m.id);
      return `<article class="hm-mod" style="--tint:${HOME_TINT[m.id] || "var(--primary)"}">
        <button type="button" class="hm-mod-top" data-route="${m.pages[0][0]}" aria-label="Open ${esc(m.long)}">
          <span class="hm-ic">${modIcon(m.id, 28)}</span>
          <span class="hm-mod-tt"><b>${esc(m.long)}</b><span>${esc(m.text)}</span><span class="hm-state ${k}"><i></i>${esc(txt)}</span></span></button>
        <div class="hm-nums">${f.nums.map(([v, l, c]) => `<div class="${c || ""}"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("")}</div>
        ${f.chart || ""}${f.note ? `<p class="hm-note">${esc(f.note)}</p>` : ""}
        <nav class="hm-links" aria-label="Pages of ${esc(m.name)}">${moduleTabs(m).filter((t) => t.pages.some((p) => !p[2])).map((t) => `<button type="button" data-route="${tabRoute(m, t)}">${esc(t.name)}${stateDot(worstState(t.pages.map(([r]) => r)))}</button>`).join("")}</nav></article>`;
    };
    el.innerHTML = `<section class="hm-hero" aria-label="Project">
        <div class="hm-hero-main">
          <span class="hm-eyebrow">Project${t.company ? " · " + esc(t.company) : ""}${rev ? ` · revision ${esc(rev.code)}` : ""}${S.dirty ? " · changes not saved" : ""}</span>
          <h1 id="projName">${esc(P.project.name || "Untitled project")}</h1>
          <p class="hm-veh">${modIcon("vehicle", 17)}<span>${esc(P.vehicle.name || "Vehicle without a name")}</span></p>
          <p class="hm-desc" id="projDesc" ${P.project.description ? "" : "hidden"}>${esc(P.project.description || "")}</p>
          <div class="hm-chips">${chips.map(([v, l]) => `<span><b>${esc(v)}</b> ${esc(l)}</span>`).join("")}</div>
          <div class="hm-acts"><button type="button" class="hm-btn solid" data-route="${cont.route}">Continue: ${esc(cont.label)} →</button>
            ${(perf.cases || []).length ? `<button type="button" class="hm-btn ghost" id="hmRun">Run all cases</button>` : ""}</div>
        </div>
        <div class="hm-train">${S.hasLogo ? `<div class="hm-logo">${logoHtml()}</div>` : ""}<div id="hmTrain"><p class="hint">Drawing…</p></div></div>
      </section>
      <div class="hm-sec"><h2>Modules</h2><span>Every module works on the same vehicle model</span></div>
      <div class="hm-mods">${mods.map(card).join("")}</div>
      ${later.length ? `<div class="hm-sec small"><h2>Coming in later versions</h2></div>
        <div class="hm-later">${later.map((m) => `<div title="${esc(m.text)} · not in this version">${modIcon(m.id, 20)}<span><b>${esc(m.long)}</b><small>${esc(m.hold || m.text)}</small></span></div>`).join("")}</div>` : ""}
      <div class="hm-bottom">
        <div class="card"><div class="card-head"><span class="card-title">Getting started</span><span class="grow"></span><span class="mono muted">${done} / ${steps.length}</span></div>
          <div class="progress"><i style="width:${(100 * done / steps.length).toFixed(0)}%"></i></div>
          ${next ? `<div class="hm-next"><span>Next step</span><button type="button" class="btn primary small" data-route="${next[2]}">${esc(next[0])} →</button></div>` : ""}
          <ol class="checklist">${steps.map(([txt, ok, r]) => `<li class="${ok ? "done" : ""}"><button type="button" data-route="${r}"><span class="tick" aria-hidden="true">${ok ? '<svg width="10" height="10" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5 9-10"/></svg>' : ""}</span>${esc(txt)}<span class="sr-only">${ok ? " (done)" : ""}</span></button></li>`).join("")}</ol></div>
        <div class="hm-col">${typeof claudeCard === "function" ? claudeCard() : ""}
          <div class="card"><div class="card-head"><span class="card-title">Recent projects</span></div><div id="recentBox"><p class="hint">Loading…</p></div></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Project</span></div>
          <div class="form">${bound("project", "name", "Name")}${bound("project", "author", "Author")}
          <label class="field col"><span>Description</span><textarea class="ui" data-bind="project|description" rows="3">${esc(P.project.description || "")}</textarea></label>
          <p class="hint">${S.path || S.handle ? `File: <span class="mono">${esc(S.path || S.filename)}</span>. Save (Ctrl+S) writes back to it; autosave does it a few seconds after each change.` : "Not saved to a file yet: Save (Ctrl+S) asks once where to keep it, and from then on writes back to that file. Until then a recovery copy is kept on this computer."}</p></div></div>
      </div>`;
    recentList();
    vehicleInfo().then(async (info) => {
      const box = $("hmTrain");
      if (!info || !box) return;
      if (!(await homeTrain3d(box, info)) && box.isConnected) box.innerHTML = trainSvg(info, { legend: false });   // REQ-GEN-078
    }).catch(() => { if ($("hmTrain")) $("hmTrain").innerHTML = ""; });
    if ($("hmRun")) $("hmRun").onclick = async () => { await perfRun(); if (S.route === "home") refresh(); };
    // the static requirements are quick: evaluate them once, quietly, so the card shows how many are met
    if (S.cache["perf.static"] === undefined && (perf.requirements || []).length && !S.ui.homeStatic) {
      S.ui.homeStatic = true;
      perfStaticEval(false, true).then(() => { if (S.route === "home" && S.cache["perf.static"]) refresh(); });
    }
  },
});

/* ================================================================== vehicle layout */
page("veh.layout", {
  render(el) {
    const v = S.project.vehicle;
    const cars = v.layout.cars;
    el.innerHTML = pageHead("Vehicle layout", "One vehicle per project, defined once and used by every module") + `
      ${v.type ? "" : `<div class="banner info" id="typeAsk"><span>This project has no vehicle type yet. The type gives the 3D shape of the vehicle and what the pages offer first; your data is not changed.</span>
        <button type="button" class="btn small primary" id="typeAskBtn">Choose the type…</button></div>`}
      <div class="card"><div class="card-head"><span class="card-title">Side view</span><span class="muted" id="trainSub"></span></div>
        <div class="card-body"><div id="trainBar"></div><div id="trainBox"><p class="empty">Drawing…</p></div></div></div>
      <div class="grid-2">
        <div class="card"><div class="card-head"><span class="card-title">Cars</span><span class="grow"></span>
            ${cars.length > 1 ? `<button type="button" class="btn small" id="carRev" title="Turn the whole vehicle round: the last row becomes the first (drawn on the right)">⇄ Reverse order</button>` : ""}
            <button type="button" class="btn small" id="carAdd">Add car</button></div>
          <div class="form">${bound("veh", "name", "Vehicle name")}
          <div class="table-wrap"><table class="table edit"><thead><tr><th class="nowrap"># ${helpBtn("The first row is the car drawn on the right in every drawing (side view, 3D, power architecture, auxiliaries, reports); the last row is on the left. Move a car with ↑ ↓ (or Alt+↑ / Alt+↓ in a field of its row), or turn the whole vehicle round with «Reverse order». Axle identifiers (car.bogie.axle) and every reference to them follow the new rows.")}</th><th>Car name</th><th>Letter ${helpBtn("Schematic car letter (A, B, C…): the letter that starts the zone codes of the schematic lists, so the cars of the power diagram and of Schematics are the same. Unique in the vehicle.")}</th><th>Bogies</th><th>Axles per bogie ${helpBtn("Axles of each bogie as a list: «2, 2» is two bogies of two axles; «2, 0, 2» is not valid, remove the bogie instead. A module without running gear (suspended between its neighbours) has 0 bogies.")}</th><th>Shared ${helpBtn("Articulated joint: the last bogie of this car carries the end of the next car too (one bogie shared by two cars). Its mass counts half in each car's total.")}</th><th></th></tr></thead><tbody>
          ${cars.map((c, i) => `<tr><td class="nowrap car-move"><span class="mono">${i + 1}</span>${carMoveBtns(cars, i)}</td><td><input type="text" data-car="${i}|name" value="${esc(c.name)}" aria-label="Name of car ${i + 1}"></td>
            <td><input type="text" data-car="${i}|letter" value="${esc(c.letter || "")}" maxlength="3" style="width:52px;text-transform:uppercase" aria-label="Schematic letter of car ${i + 1}"></td>
            <td><input type="number" min="0" max="6" data-car="${i}|nb" value="${c.bogies.length}" style="width:64px" aria-label="Bogies of car ${i + 1}"></td>
            <td><input type="text" data-car="${i}|ax" value="${esc(c.bogies.join(", "))}" style="width:110px" aria-label="Axles of each bogie of car ${i + 1}"></td>
            <td class="center"><input type="checkbox" data-car="${i}|sh" ${c.shared_next ? "checked" : ""} ${i === cars.length - 1 || !c.bogies.length ? "disabled" : ""} title="The last bogie of this car is shared with the next car" aria-label="Car ${i + 1} shares its last bogie with the next car"></td>
            <td class="nowrap"><button type="button" class="btn small" data-cardup="${i}" title="Add a copy of this car at the end" aria-label="Duplicate car ${i + 1}">Duplicate</button>
              <button type="button" class="btn small danger" data-cardel="${i}" aria-label="Remove car ${i + 1}" ${cars.length < 2 ? "disabled" : ""}>×</button></td></tr>`).join("")}
          </tbody></table></div></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Masses per load case</span></div><div class="card-body" id="massBox"><p class="empty">…</p></div></div>
      </div>
      ${liveryCard()}`;
    liveryWire();
    if ($("typeAskBtn")) $("typeAskBtn").onclick = async () => {
      const g = (await vehicleTypes()).guess;
      changeVehicleType(g ? `The layout of this project looks like <b>${esc(typeName(g))}</b>. Choose that one or another; your layout is kept unless you ask for the typical one.` : "");
    };
    el.querySelectorAll("[data-car]").forEach((inp) => inp.addEventListener("focus", () => {
      const i = Number(inp.dataset.car.split("|")[0]);
      if (S.ui.layoutCar !== i) { S.ui.layoutCar = i; if (TWIN.view && !TWIN.view.disposed) TWIN.view.select(i); }
    }));
    const changed = () => { syncAxles(v); markDirty(""); refresh(); };
    el.querySelectorAll("[data-car]").forEach((inp) => inp.addEventListener("change", () => {
      const [i, k] = inp.dataset.car.split("|");
      const c = cars[Number(i)];
      if (k === "name") c.name = inp.value.trim() || c.name;
      if (k === "letter") {
        const L = inp.value.trim().toUpperCase();
        if (!L) { toast("Every car needs a letter", true); inp.value = c.letter || ""; return; }
        if (cars.some((x, j) => j !== Number(i) && (x.letter || "").toUpperCase() === L)) { toast(`Letter ${L} is already used by another car`, true); inp.value = c.letter || ""; return; }
        c.letter = L;
      }
      if (k === "nb") {
        const n = Math.max(0, Math.min(6, Number(inp.value) || 0));
        const a = c.bogies[0] || 2;
        c.bogies = Array.from({ length: n }, (_, j) => c.bogies[j] || a);
      }
      if (k === "ax") c.bogies = inp.value.split(/[,;\s]+/).filter(Boolean).map((x) => Math.max(1, Math.min(6, Number(x) || 2)));
      if (k === "sh") { if (inp.checked) c.shared_next = true; else delete c.shared_next; }
      if (!c.bogies.length) delete c.shared_next;
      changed();
    }));
    el.querySelectorAll("[data-cardel]").forEach((b) => b.onclick = () => carRemove(Number(b.dataset.cardel)));
    el.querySelectorAll("[data-carmv]").forEach((b) => b.onclick = () => { const [i, d] = b.dataset.carmv.split("|").map(Number); carMove(i, d); });
    if ($("carRev")) $("carRev").onclick = () => carReorder(cars.map((_, i) => i).reverse(), "reverse the order of the cars");
    el.querySelectorAll("[data-car]").forEach((inp) => inp.addEventListener("keydown", (e) => {   // Alt+↑ / Alt+↓ moves the car
      if (!e.altKey || (e.key !== "ArrowUp" && e.key !== "ArrowDown")) return;
      e.preventDefault();
      const i = Number(inp.dataset.car.split("|")[0]);
      inp.dispatchEvent(new Event("change"));
      carMove(i, e.key === "ArrowUp" ? -1 : 1, inp.dataset.car.split("|")[1]);
    }));
    el.querySelectorAll("[data-cardup]").forEach((b) => b.onclick = () => {
      const i = Number(b.dataset.cardup), c = cars[i], L = nextCarLetter(cars);
      histNext(`duplicate ${c.name}`);
      cars.push({ ...clone(c), name: `${c.name} (copy)`, letter: L });
      const k = cars.length;
      syncAxles(v);
      for (const [id, a] of Object.entries(clone(v.axles))) {        // the copy takes the masses of the original
        const [ci, bi, ai] = id.split(".");
        if (Number(ci) === i + 1 && v.axles[`${k}.${bi}.${ai}`]) v.axles[`${k}.${bi}.${ai}`] = a;
      }
      changed();
      toast(`${c.name} duplicated as car ${k} (${L})`);
    });
    $("carAdd").onclick = () => {
      const L = nextCarLetter(cars);
      cars.push({ name: `Car ${L}`, letter: L, bogies: [2, 2] }); changed();
    };
    vehicleInfo(true).then((info) => {
      if (!info || !$("trainBox")) return;
      $("trainSub").textContent = `${cars.length} cars · ${info.axles.length} axles · ${info.motors.length} motored${cars.length > 1 ? ` · first row (${cars[0].letter || cars[0].name}) on the right` : ""}`;
      // REQ-VEH-091: live 3D twin (the 2D drawing with the axle identifiers in the second tab)
      $("trainBar").innerHTML = layoutBar(info);
      layoutBarWire(info);
      const err = info.errors.length ? `<div class="banner error">${info.errors.map(esc).join("<br>")}</div>` : "";
      if ((S.ui.layoutView || "3d") === "3d") {
        layoutTwin($("trainBox"), info, { onPick: (i) => {
          S.ui.layoutCar = i;
          TWIN.view && TWIN.view.select(i);
          document.querySelectorAll("tr.sel-car").forEach((r) => r.classList.remove("sel-car"));
          const inp = document.querySelector(`[data-car="${i}|name"]`);
          if (inp) { inp.closest("tr").classList.add("sel-car"); inp.focus(); inp.select(); }
        } });
        if (err) $("trainBox").insertAdjacentHTML("beforeend", err);
      } else $("trainBox").innerHTML = trainSvg(info) + err;
      $("massBox").innerHTML = `<div class="table-wrap"><table class="table"><thead><tr><th>Load case</th><th class="num">Mass (t)</th><th class="num">Equivalent mass (t)</th><th class="num">On motored axles (t)</th></tr></thead>
        <tbody>${info.masses.map((m) => `<tr><td><b>${esc(m.load)}</b></td><td class="num">${fmt(m.mass_t, 1)}</td><td class="num">${fmt(m.mass_eq_t, 1)}</td><td class="num">${fmt(m.motored_t, 1)}</td></tr>`).join("")}</tbody></table></div>
        <p class="hint">Axle masses are edited in <a href="#" data-route="veh.masses">Axles and masses</a>.</p>`;
    });
  },
});

/* Move buttons of a row of Cars (REQ-VEH-099): disabled at the ends, and in an articulated vehicle, where a car
   cannot leave its neighbours (only «Reverse order» is possible). */
function carMoveBtns(cars, i) {
  const art = cars.slice(0, -1).some((c) => c.shared_next);
  const why = art ? "The cars share bogies (articulated): one car cannot be moved alone; use «Reverse order»" : "";
  const nm = esc(cars[i].name || `car ${i + 1}`);
  return `<button type="button" class="btn small icon" data-carmv="${i}|-1" ${art || i === 0 ? "disabled" : ""} title="${why || "Move up: one place to the right in the drawings"}" aria-label="Move ${nm} up">↑</button><button type="button" class="btn small icon" data-carmv="${i}|1" ${art || i === cars.length - 1 ? "disabled" : ""} title="${why || "Move down: one place to the left in the drawings"}" aria-label="Move ${nm} down">↓</button>`;
}

function carMove(i, d, focusKey) {
  const cars = S.project.vehicle.layout.cars, j = i + d;
  if (j < 0 || j >= cars.length) return;
  if (cars.slice(0, -1).some((c) => c.shared_next)) { toast("The cars share bogies (articulated): one car cannot be moved alone; use «Reverse order»", "warn"); return; }
  const order = cars.map((_, k) => k);
  [order[i], order[j]] = [order[j], order[i]];
  carReorder(order, `move ${cars[i].name} ${d < 0 ? "up" : "down"}`, focusKey ? `[data-car="${j}|${focusKey}"]` : `[data-carmv="${j}|${d}"]`);
}

/* New order of the cars (old rows in their new order): the server rewrites every reference (axles, bogies,
   components, architecture columns, auxiliaries); one step of undo. */
async function carReorder(order, label, focusSel) {
  let r;
  try { r = await api("/api/vehicle/reorder", { project: S.project, order }); } catch (e) { toast(e.message, "error"); return; }
  histNext(label);
  S.project = r.project;
  markDirty("");
  refresh();
  const cars = S.project.vehicle.layout.cars;
  toast(`From left to right: ${cars.map((c) => c.letter || c.name).reverse().join(" · ")} (${cars[0].letter || cars[0].name} on the right)`, "ok");
  if (focusSel) setTimeout(() => { const f = document.querySelector(focusSel); if (f && !f.disabled) f.focus(); }, 0);
}

function nextCarLetter(cars) {
  const used = new Set(cars.map((x) => (x.letter || "").toUpperCase()));
  let L = "A";
  for (let k = 0; k < 26 && used.has(L); k++) L = String.fromCharCode(66 + k);
  return L;
}

/* Axle table in step with the layout and the load cases (same rules as vehicle/layout.py sync_axles): new axles
   take the average of the others, removed ones are dropped. */
function syncAxles(v) {
  const axles = v.axles = v.axles || {};
  const loads = (v.load_cases && v.load_cases.length) ? v.load_cases : ["AW0"];
  const ids = [];
  (v.layout.cars || []).forEach((c, ci) => (c.bogies || []).forEach((n, bi) => { for (let a = 1; a <= Number(n); a++) ids.push(`${ci + 1}.${bi + 1}.${a}`); }));
  const known = ids.filter((i) => axles[i]).map((i) => axles[i]);
  const avg = (f) => known.length ? Math.round(known.reduce((s, k) => s + Number(f(k) || 0), 0) / known.length * 1000) / 1000 : null;
  for (const i of ids) {
    if (!axles[i]) axles[i] = { mass_t: Object.fromEntries(loads.map((L) => [L, avg((k) => (k.mass_t || {})[L]) ?? 5])), rotating_mass_t: avg((k) => k.rotating_mass_t) ?? 0.3 };
    const m = axles[i].mass_t = axles[i].mass_t || {};
    for (const L of loads) if (m[L] === undefined) m[L] = 0;
    for (const L of Object.keys(m)) if (!loads.includes(L)) delete m[L];
    if (axles[i].rotating_mass_t === undefined) axles[i].rotating_mass_t = 0;
  }
  for (const k of Object.keys(axles)) if (!ids.includes(k)) delete axles[k];
}

/* Remove a car without breaking the vehicle (REQ-VEH-066): references to later cars are renumbered, the components
   of the removed car are left without car, and the masses stay with their axles. */
async function carRemove(i) {
  const P = S.project, v = P.vehicle, cars = v.layout.cars, c = cars[i], k = i + 1;
  const types = Object.fromEntries(S.lib.architecture.map((t) => [t.type, t]));
  const refKeys = (n) => ((types[n.type] || {}).params || []).filter((p) => ["car", "axle", "bogie"].includes(p.kind));
  const carOfRef = (p, val) => val === "" || val == null ? null : Number(String(val).split(".")[0]);
  const inCar = P.architecture.nodes.filter((n) => refKeys(n).some((p) => carOfRef(p, (n.params || {})[p.key]) === k));
  const nAx = (c.bogies || []).reduce((s, x) => s + Number(x), 0);
  const ans = await modal(`Remove ${c.name}?`, `<p><b>${esc(c.name)}</b> has ${c.bogies.length} bogie${c.bogies.length === 1 ? "" : "s"} and ${nAx} axle${nAx === 1 ? "" : "s"}${inCar.length ? `, and ${inCar.length} component${inCar.length === 1 ? " is" : "s are"} installed in it: ${inCar.slice(0, 8).map((n) => `<b>${esc(n.name)}</b>`).join(", ")}${inCar.length > 8 ? "…" : ""}` : ""}.</p>
    ${inCar.length ? "<p>Those components stay in the power architecture without car (column «No car»), so you can move them to another car.</p>" : ""}
    <p class="hint">The cars after it are renumbered and every reference to them follows. Ctrl+Z undoes it.</p>`, [["cancel", "Cancel", "ghost"], ["ok", "Remove the car", "danger"]]);
  if (ans !== "ok") return;
  histNext(`remove ${c.name}`);
  for (const n of P.architecture.nodes) for (const p of refKeys(n)) {
    const val = (n.params || {})[p.key], ci = carOfRef(p, val);
    if (ci === null || !Number.isFinite(ci)) continue;
    let nv = null;
    if (ci === k) nv = "";
    else if (ci > k) nv = p.kind === "car" ? ci - 1 : [ci - 1, ...String(val).split(".").slice(1)].join(".");
    if (nv === null) continue;
    n.params[p.key] = nv;
    if (p.kind !== "car" && nv !== "" && n.name.endsWith(" " + val)) n.name = n.name.slice(0, -String(val).length) + nv;   // «Axle 3.1.1» → «Axle 2.1.1»
  }
  const ax = {};
  for (const [id, a] of Object.entries(v.axles || {})) {
    const [ci, ...rest] = id.split(".");
    if (Number(ci) < k) ax[id] = a; else if (Number(ci) > k) ax[[Number(ci) - 1, ...rest].join(".")] = a;
  }
  v.axles = ax;
  cars.splice(i, 1);
  syncAxles(v);
  markDirty("");
  refresh();
  toast(`${c.name} removed${inCar.length ? `; ${inCar.length} component${inCar.length === 1 ? "" : "s"} left without car` : ""}`);
}

/* ================================================================== power architecture */
page("arch", {
  layout: "full",
  render(el) {
    const types = Object.fromEntries(S.lib.architecture.map((t) => [t.type, t]));
    const cats = [...new Set(S.lib.architecture.map((t) => t.category))];
    const arch = S.project.architecture;
    el.innerHTML = `<div class="editor">
      <aside class="panel left"><h2 class="label">Components</h2>
        <input type="search" id="palFind" class="pal-find" placeholder="Find a component" aria-label="Find a component" autocomplete="off">
        <p class="hint" id="palHint">Drag onto the diagram or click to add.</p>
        ${cats.map((c) => `<details class="pal-fam" open><summary class="group">${esc(c)}</summary>` + S.lib.architecture.filter((t) => t.category === c).map((t) =>
          `<button type="button" class="comp-pal" draggable="true" data-type="${t.type}" data-find="${esc((t.label + " " + c + " " + t.type.replace(/_/g, " ")).toLowerCase())}"><span class="pal-ic" style="background:${t.color}1F">${archIconSvg(t.type, t.color, 18)}</span>${esc(t.label)}</button>`).join("") + "</details>").join("")}
      </aside>
      <div class="editor-main">
        <div class="toolbar"><span class="muted" id="archCount"></span><span class="grow"></span>
          <button type="button" class="btn small ${arch.nodes.length ? "" : "primary"}" id="qbOpen" title="Draw a complete, typical architecture from the layout">Quick build</button>
          <button type="button" class="btn small" id="dzArrange" title="Draw top to bottom, one column per car">Auto-arrange</button>
          <button type="button" class="btn small" id="dzOut" aria-label="Zoom out">−</button><button type="button" class="btn small" id="dzIn" aria-label="Zoom in">+</button>
          <button type="button" class="btn small" id="dzFit">Fit</button><button type="button" class="btn small danger" id="dzDel">Delete selection</button></div>
        <div class="diagram-wrap"><div id="diagramHost" class="diagram-host"></div>
          <div class="arch-empty" id="archEmpty" ${arch.nodes.length ? "hidden" : ""}><b>Start the power architecture</b>
            <p>Draw a complete, connected traction chain from the layout in one step, then adjust it. Or drag components from the left and connect their ports.</p>
            <button type="button" class="btn primary" id="qbOpen2">Quick build from the layout</button></div></div>
        <div class="legend">${["hv", "dc", "ac", "ac3", "mech", "lv"].map((k) => `<span><i class="k-${k}"></i>${{ hv: "Line", dc: "DC link", ac: "Single-phase AC", ac3: "Three-phase AC", mech: "Mechanical", lv: "Low voltage" }[k]}</span>`).join("")}
          <span class="muted">Drag from one port to another to connect · Shift + drag or Ctrl + click to select several · Del to delete · wheel to zoom</span></div>
      </div>
      <aside class="panel right" id="archProps"></aside></div>`;
    const d = new Diagram($("diagramHost"), {
      types, model: arch, compatible: S.lib.compatible, vertical: true,
      onChange: () => { markDirty(""); archProps(d, types); if ($("archEmpty")) $("archEmpty").hidden = arch.nodes.length > 0; },
      onSelect: () => archProps(d, types),
    });
    S.ui.diagram = d;
    el.querySelectorAll(".comp-pal").forEach((b) => {
      b.addEventListener("dragstart", (ev) => { ev.dataTransfer.setData("text/plain", b.dataset.type); ev.dataTransfer.effectAllowed = "copy"; });
      b.addEventListener("click", () => d.addAtCenter(b.dataset.type));
    });
    const arrangeNow = async (quiet = false) => {
      const r = quiet ? await api("/api/arch/arrange", { project: S.project }).catch(() => null)
        : await busy("Arranging…", () => api("/api/arch/arrange", { project: S.project }));
      if (!r) return;
      Object.assign(arch, r.architecture);
      d.model = arch;
      d.vertical = true;
      d.select(null);
      d.fit();
      markDirty("");
      if (quiet) toast("Diagram drawn in one column per car (the cars of the layout changed)");
    };
    $("dzArrange").onclick = () => arrangeNow();
    $("qbOpen").onclick = $("qbOpen2").onclick = () => quickBuild(d);
    palFind(el, d);
    // Car columns always follow the layout (REQ-VEH-037): new or changed cars → arranged again; renamed → new names
    const layCars = S.project.vehicle.layout.cars, cols = (arch.cars || []).filter((c) => c.car);
    if (arch.nodes.length && cols.length !== layCars.length) arrangeNow(true);
    else cols.forEach((c) => { const L = layCars[c.car - 1]; if (L && L.name && c.name !== L.name) c.name = L.name; });
    $("dzIn").onclick = () => d.zoom(1.2);
    $("dzOut").onclick = () => d.zoom(1 / 1.2);
    $("dzFit").onclick = () => d.fit();
    $("dzDel").onclick = () => d.deleteSelection();
    requestAnimationFrame(() => d.fit());
    propsPanel("archProps", $("diagramHost"));
    vehicleInfo().then(() => archProps(d, types));
    archProps(d, types);
  },
});

/* Palette search (REQ-VEH-064): filters by name and family as you type; Enter adds the first match. */
function palFind(el, d) {
  const box = $("palFind");
  if (!box) return;
  const apply = () => {
    const q = box.value.trim().toLowerCase();
    let shown = 0;
    el.querySelectorAll(".pal-fam").forEach((f) => {
      let k = 0;
      f.querySelectorAll(".comp-pal").forEach((b) => { const ok = !q || q.split(/\s+/).every((w) => b.dataset.find.includes(w)); b.hidden = !ok; if (ok) k++; });
      f.hidden = !k;
      if (q && k) f.open = true;
      shown += k;
    });
    $("palHint").textContent = q ? (shown ? `${shown} found · Enter adds the first` : "Nothing found") : "Drag onto the diagram or click to add.";
  };
  box.addEventListener("input", apply);
  box.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter") { const b = el.querySelector(".comp-pal:not([hidden])"); if (b && box.value.trim()) { d.addAtCenter(b.dataset.type); box.value = ""; apply(); } }
    if (ev.key === "Escape") { box.value = ""; apply(); }
  });
}

/* Quick build (REQ-VEH-063): a typical, connected architecture from the layout in one step. */
async function quickBuild(d) {
  const info = await vehicleInfo();
  if (!info) return;
  if (!info.bogies.length) { toast("Describe the cars, bogies and axles in Layout first", true); go("veh.layout"); return; }
  const P = S.project, cars = P.vehicle.layout.cars, n = cars.length;
  const ends = new Set([1, n]);
  const prev = S.ui.qb || {};
  const motored = new Set(prev.motored || info.bogies.filter((b) => ends.has(Number(b.split(".")[0]))));
  const sel = (id, opts, v) => `<select id="${id}">${opts.map(([k, l]) => `<option value="${k}" ${k === v ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`;
  const had = P.architecture.nodes.length;
  const body = `<div class="qb">
    <p class="hint">Draws a complete, connected architecture with the generic values of each component, every component in its car, and the motors, gearboxes, wheelsets and converters made identical so that their data are entered once.</p>
    <div class="qb-grid">
      <label class="field"><span>Supply</span>${sel("qbSupply", [["dc", "DC line: pantograph → line filter → DC link"], ["ac", "AC line: pantograph → transformer → line converter → DC link"]], prev.supply || "dc")}</label>
      <label class="field"><span>Line voltage <em>V</em></span><input type="text" id="qbU" value="${esc(prev.U_line_V ?? 750)}"></label>
      <label class="field"><span>Motor converters</span>${sel("qbConv", [["per_bogie", "One per motored bogie"], ["per_motor", "One per motor"], ["per_car", "One per motored car"]], prev.converters || "per_bogie")}</label>
      <label class="field"><span>Traction units ${helpBtn("A traction unit is the line filter (or the transformer and line converter) with its DC link. One for the whole vehicle, or one in each motored car. The pantograph is one for the vehicle.")}</span>${sel("qbUnits", [["vehicle", "One for the vehicle"], ["per_car", "One per motored car"]], prev.units || "vehicle")}</label>
      <label class="field"><span>Auxiliary converters</span>${sel("qbAux", [["vehicle", "One for the vehicle"], ["per_unit", "One per traction unit"], ["none", "None"]], prev.aux || "vehicle")}</label>
      <div class="field"><span>Brakes</span><span class="col-checks"><label class="qb-check"><input type="checkbox" id="qbChop" ${prev.brake_chopper === false ? "" : "checked"}> Brake chopper and resistor in each traction unit</label>
        <label class="qb-check"><input type="checkbox" id="qbFric" ${prev.friction === false ? "" : "checked"}> Friction brake on every bogie</label></span></div>
    </div>
    <div class="label" style="margin-top:10px">Motored bogies</div>
    <div class="qb-cars">${info.cars.map((c) => `<div class="qb-car"><b>${esc(c.name)}</b>${c.bogies.map((b) => `<label class="chip-check${motored.has(b.id) ? " on" : ""}"><input type="checkbox" id="qbB_${b.id.replace(".", "_")}" data-bogie="${b.id}" ${motored.has(b.id) ? "checked" : ""}>Bogie ${esc(b.id)} · ${b.axles.length} axles</label>`).join("") || '<span class="muted">no bogies</span>'}</div>`).join("")}</div>
    <p class="qb-sum" id="qbSum" aria-live="polite">…</p>
    ${had ? `<div class="banner">The current architecture (${had} components) will be replaced. Ctrl+Z brings it back.</div>` : ""}</div>`;
  const opts = () => ({
    supply: $("qbSupply").value, U_line_V: scalar($("qbU").value, null), converters: $("qbConv").value, units: $("qbUnits").value,
    aux: $("qbAux").value, brake_chopper: $("qbChop").checked, friction: $("qbFric").checked,
    motored_bogies: [...document.querySelectorAll("[data-bogie]")].filter((x) => x.checked).map((x) => x.dataset.bogie),
  });
  const wait = modal("Quick build of the power architecture", body, [["cancel", "Cancel", "ghost"], ["ok", had ? "Replace the architecture" : "Build", "primary"]]);
  const dlg = document.querySelector(".modal-back:last-child .modal");
  if (dlg) dlg.classList.add("wide");
  let t = null;
  const preview = () => {
    clearTimeout(t);
    t = setTimeout(async () => {
      if (!$("qbSum")) return;
      const o = opts();
      try {
        const r = await api("/api/arch/quick_preview", { project: S.project, options: o });
        if (!$("qbSum")) return;
        $("qbSum").innerHTML = r.error ? `<span class="err">${esc(r.error)}</span>` : `Will draw: <b>${esc(r.summary)}</b>`;
        const ok = document.querySelector('.modal [data-v="ok"]');
        if (ok) ok.disabled = !!r.error;
      } catch (e) { $("qbSum").textContent = e.message; }
    }, 120);
  };
  document.querySelectorAll(".qb select, .qb input").forEach((x) => x.addEventListener(x.type === "text" ? "input" : "change", () => {
    if (x.dataset.bogie) x.closest(".chip-check").classList.toggle("on", x.checked);
    if (x.id === "qbSupply") $("qbU").value = x.value === "ac" ? 25000 : 750;
    o = opts();
    preview();
  }));
  let o = opts();
  preview();
  const v = await wait;
  if (v !== "ok") return;
  S.ui.qb = { ...o, motored: o.motored_bogies };
  const r = await busy("Drawing the architecture…", () => api("/api/arch/quick_build", { project: S.project, options: o }));
  if (!r) return;
  histNext("quick build of the power architecture");
  const arch = S.project.architecture;
  for (const k of Object.keys(arch)) delete arch[k];
  Object.assign(arch, r.architecture);
  S.project.vehicle.modes = r.modes;
  markDirty("");
  refresh();
  toast(`Drawn: ${r.summary}. Now enter the data of one motor, one gearbox and one converter: the identical ones follow.`);
}

/* A parameter with «show_if» (e.g. the data of an ESC chopper) is shown only while the others have that value. */
function archShown(p, n) {
  return !p.show_if || Object.entries(p.show_if).every(([k, v]) => ((n.params || {})[k] ?? ((arch_t(n) || {}).params || []).find((x) => x.key === k)?.default) === v);
}
const arch_t = (n) => (S.lib.architecture || []).find((t) => t.type === n.type);

function archParamField(p, n) {
  const v = n.params[p.key] ?? p.default;
  const info = (S.cache["veh.info"] || {}).data || { axles: [], bogies: [], car_names: [] };
  const lab = `<span>${esc(p.label)}${p.unit ? ` <em>${esc(p.unit)}</em>` : ""}${p.help ? " " + helpBtn(p.help) : ""}</span>`;
  if (p.kind === "notches") return notchTableField(p, n, v);
  if (["axle", "bogie", "car"].includes(p.kind)) {
    const opts = p.kind === "axle" ? info.axles.map((a) => [a, a]) : p.kind === "bogie" ? info.bogies.map((b) => [b, b])
      : info.car_names.map((c, i) => [String(i + 1), `${i + 1} · ${c}`]);
    return `<label class="field">${lab}<select data-arch-param="${p.key}" data-kind="${p.kind}"><option value="">—</option>${opts.map(([k, l]) =>
      `<option value="${esc(k)}" ${String(v) === String(k) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  }
  if (p.kind === "choice") {
    return `<label class="field">${lab}<select data-arch-param="${p.key}" data-kind="choice">${(p.options || []).map(([k, l]) =>
      `<option value="${esc(JSON.stringify(k))}" ${JSON.stringify(k) === JSON.stringify(v) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
  }
  if (p.kind === "modtable") return modTableField(p, n, v);
  if (p.kind === "table") {
    const txt = (Array.isArray(v) ? v : []).map((r) => r.join(", ")).join("\n");
    return `<label class="field col">${lab}<textarea data-arch-param="${p.key}" data-kind="table" rows="4" spellcheck="false" placeholder="${esc((p.columns || []).join(", "))} — one point per line">${esc(txt)}</textarea></label>`;
  }
  return `<label class="field">${lab}<input type="text" data-arch-param="${p.key}" value="${esc(v)}"></label>`;
}

/* Identical components (REQ-VEH-036): a group name in node.same; the data are edited once for the group, the data of
   each installation stay per component. */
const SAME_OWN = ["car", "carrier_phase_deg", "speed_factor"];
function sameOwnKeys(t) { return new Set([...SAME_OWN, ...t.params.filter((p) => ["car", "axle", "bogie"].includes(p.kind)).map((p) => p.key)]); }
function sameMembers(n) { return n.same ? S.project.architecture.nodes.filter((x) => x.same === n.same && x.type === n.type) : [n]; }
function sameSpread(n, t, key) {
  if (!n.same || sameOwnKeys(t).has(key)) return;
  for (const x of sameMembers(n)) if (x !== n) (x.params = x.params || {})[key] = clone(n.params[key]);
}
function sameShared(n, t) {
  const own = sameOwnKeys(t);
  return Object.fromEntries(Object.entries(n.params || {}).filter(([k]) => !own.has(k)));
}
function sameCopy(from, to, t) {
  const own = sameOwnKeys(t);
  const keep = Object.fromEntries(Object.entries(to.params || {}).filter(([k]) => own.has(k)));
  to.params = { ...clone(sameShared(from, t)), ...keep };
}
function sameField(n, t) {
  const others = S.project.architecture.nodes.filter((x) => x.type === n.type && x.id !== n.id);
  if (!others.length) return "";
  const help = helpBtn("Identical components share their data: a change in any of them is applied to all of the group. Name, car, axle or bogie, schematic device tags and the position stay per component (for motor converters also the carrier phase and the speed factor, which belong to the installation).");
  if (n.same) {
    const mates = sameMembers(n).filter((x) => x !== n);
    return `<fieldset><legend>Identical components ${help}</legend><p class="hint" title="Group «${esc(n.same)}»">Identical to ${mates.map((x) => `<b>${esc(x.name)}</b>`).join(", ")}: every change here applies to all of them.</p>
      <div class="row"><button type="button" class="btn small" id="sameLeave">Not identical any more</button></div></fieldset>`;
  }
  return `<fieldset><legend>Identical components ${help}</legend>
    ${others.map((x) => `<label class="check"><input type="checkbox" data-same="${esc(x.id)}"> ${esc(x.name)}${x.same ? ` <span class="muted">(group «${esc(x.same)}»)</span>` : ""}</label>`).join("")}
    <div class="row"><button type="button" class="btn small" id="sameJoin">Identical to the ones ticked</button><button type="button" class="btn small" id="sameAll">Make all of this type identical</button></div></fieldset>`;
}
function sameDiffers(a, b, t) { return JSON.stringify(sameShared(a, t)) !== JSON.stringify(sameShared(b, t)); }
function bindSame(d, types, n, t) {
  const done = () => { d.changed(); d.render ? d.render() : null; archProps(d, types); };
  if ($("sameLeave")) $("sameLeave").onclick = () => {
    const g = n.same;
    delete n.same;
    const rest = S.project.architecture.nodes.filter((x) => x.same === g);
    if (rest.length === 1) delete rest[0].same;
    done();
  };
  const join = async (ids) => {
    const picked = S.project.architecture.nodes.filter((x) => ids.includes(x.id));
    if (!picked.length) { toast("Tick the components that are identical to this one", true); return; }
    const existing = picked.find((x) => x.same);
    let group = existing && existing.same;
    if (!group) {                                   // a readable name: «Motor converter type 1», «… type 2»
      const used = new Set(S.project.architecture.nodes.map((x) => x.same).filter(Boolean));
      let k = 1;
      while (used.has(`${t.label} type ${k}`)) k++;
      group = `${t.label} type ${k}`;
    }
    const ref = existing || n;                     // joining a group: take its values; a new group: the values of this one
    const members = [...new Set([n, ...picked, ...(existing ? sameMembers(existing) : [])])];
    const differ = members.filter((x) => x !== ref && sameDiffers(ref, x, t));
    if (differ.length) {
      const v = await modal("Identical components", `<p>${differ.map((x) => `<b>${esc(x.name)}</b>`).join(", ")} ${differ.length > 1 ? "have" : "has"} data different from <b>${esc(ref.name)}</b>.</p>
        <p>They will take the data of ${esc(ref.name)}; name, car, axle or bogie, tags and position stay as they are.</p>`, [["cancel", "Cancel", "ghost"], ["ok", "Make them identical", "primary"]]);
      if (v !== "ok") return;
    }
    for (const x of members) { x.same = group; if (x !== ref) sameCopy(ref, x, t); }
    toast(`${members.length} components are now identical: edit any of them`);
    done();
  };
  if ($("sameJoin")) $("sameJoin").onclick = () => join([...document.querySelectorAll("[data-same]:checked")].map((x) => x.dataset.same));
  if ($("sameAll")) $("sameAll").onclick = () => join(S.project.architecture.nodes.filter((x) => x.type === n.type && x.id !== n.id).map((x) => x.id));
}

/* «Same as schematic cable…» (REQ-SCH-022): search the physical cables (ID.CABLE, all cores) or wires (NAME) of the
   wire list, in the car of the connection, and link the cable to the ones chosen. */
async function cablePicker(l, d, types) {
  const letters = typeof schLetters === "function" ? schLetters() : [];
  let by = "cable", text = "", car = "";
  const load = async () => (await api("/api/sch/power_cables", { project: S.project, text, car, by, min_section: 0 })).items;
  let items;
  try { items = await load(); } catch (e) { toast(e.message || "Import the Schematics lists first", true); return; }
  const body = () => `<div class="row"><select id="cpBy"><option value="cable" ${by === "cable" ? "selected" : ""}>By physical cable (ID.CABLE)</option><option value="wire" ${by === "wire" ? "selected" : ""}>By wire (NAME)</option></select>
      <select id="cpCar"><option value="">All cars</option>${letters.map((x) => `<option ${x === car ? "selected" : ""}>${esc(x)}</option>`).join("")}</select>
      <input type="text" id="cpText" value="${esc(text)}" placeholder="search: name, type, device"></div>
    <div class="table-wrap" style="max-height:360px"><table class="table"><thead><tr><th></th><th>Car · id</th><th class="num">mm²</th><th>Type</th><th>Between</th></tr></thead><tbody>
    ${items.map((x, i) => `<tr><td><input type="checkbox" id="cp${i}"></td><td>${esc(x.car)} · <b>${esc(x.id)}</b>${x.cores > 1 ? ` <span class="muted">(${x.cores} cores)</span>` : ""}</td><td class="num">${x.section != null ? fmt(x.section, 1) : "—"}</td><td>${esc(x.type || "")}</td><td class="muted">${esc(x.between)}</td></tr>`).join("") || '<tr><td colspan="5" class="muted">Nothing found.</td></tr>'}</tbody></table></div>`;
  for (;;) {
    const v = await modal("Same as schematic cable", body(), [["cancel", "Cancel", "ghost"], ["search", "Search"], ["ok", "Link", "primary"]]);
    if (v === "cancel") return;
    by = modal.values.cpBy; car = modal.values.cpCar; text = modal.values.cpText;
    if (v === "search") { items = await load(); continue; }
    const refs = items.filter((_, i) => modal.values[`cp${i}`]).map((x) => ({ car: x.car, id: x.id, by: x.by }));
    if (!refs.length) { toast("Tick at least one cable or wire", true); continue; }
    const res = await busy("Linking…", () => api("/api/sch/cables_sync", { project: S.project, link: l.id, refs }));
    if (res) { l.cable = res.cables[l.id]; d.changed(); archProps(d, types); toast(`Cable linked: ${res.changes.map((q) => q.change).join("; ")}`); }
    return;
  }
}

/* Modulation table of a motor converter by fundamental frequency (REQ-HARM-028): one row per range. */
const MODS = [["svpwm", "Asynchronous SVPWM"], ["spwm", "Sinusoidal PWM"], ["spwm3", "Sinusoidal PWM + 3rd harmonic"],
  ["dpwm0", "DPWM0"], ["dpwm1", "DPWM1"], ["dpwm2", "DPWM2"], ["dpwmmax", "DPWMMAX"], ["sync", "Synchronous PWM"],
  ["pattern", "Pulse pattern (table of angles)"], ["she", "Fixed angles"], ["sixstep", "Six-step"]];
function modTableField(p, n, v) {
  const rows = Array.isArray(v) ? v : [], pats = Object.keys(n.params.pulse_patterns || {});
  const cell = (i, f, val, lab, unit, ph = "") => `<label class="field"><span>${lab}${unit ? ` <em>${unit}</em>` : ""}</span><input type="text" data-arch-param="modulation_table" data-kind="modrow" data-modrow="${i}|${f}" value="${esc(Array.isArray(val) ? val.join(", ") : val ?? "")}" placeholder="${esc(ph)}"></label>`;
  return `<div class="modtable"><div class="field col"><span>${esc(p.label)} ${helpBtn("One block per range of fundamental (stator) frequency, never vehicle speed: up to f0 (empty in the last one = up to the maximum), the modulation, its switching frequency (asynchronous) or pulses per period (synchronous), the switching angles of the first quarter (programmed patterns, degrees) and the hysteresis of the change. Without ranges: asynchronous SVPWM at the switching frequency above.")}</span></div>
    ${rows.map((r, i) => `<div class="modrow"><div class="modrow-head"><b>Range ${i + 1}</b><span class="grow"></span><button type="button" class="btn small danger" data-moddel="${i}" aria-label="Remove range ${i + 1}">×</button></div>
      ${cell(i, "f0_to_Hz", r.f0_to_Hz, "Up to f0", "Hz", "maximum")}
      <label class="field"><span>Modulation</span><select data-arch-param="modulation_table" data-kind="modrow" data-modrow="${i}|modulation">${MODS.map(([k, l]) => `<option value="${k}" ${k === (r.modulation || "svpwm") ? "selected" : ""}>${l}</option>`).join("")}</select></label>
      ${["sync", "pattern", "she", "sixstep"].includes(r.modulation) ? "" : cell(i, "f_sw_Hz", r.f_sw_Hz, "Switching frequency", "Hz")}
      ${r.modulation === "sync" ? cell(i, "pulses", r.pulses, "Pulses per period", "") : ""}
      ${r.modulation === "pattern" ? `<label class="field"><span>Pulse pattern</span><select data-arch-param="modulation_table" data-kind="modrow" data-modrow="${i}|pattern"><option value="">${pats.length ? "—" : "none yet: section «Pulse patterns»"}</option>${pats.map((k) => `<option ${k === r.pattern ? "selected" : ""}>${esc(k)}</option>`).join("")}</select></label>` : ""}
      ${r.modulation === "she" ? cell(i, "angles_deg", r.angles_deg, "Switching angles", "°", "e.g. 12, 21, 30") : ""}
      ${cell(i, "hyst_Hz", r.hyst_Hz, "Hysteresis of the change", "Hz", "0")}</div>`).join("") || '<p class="hint">Asynchronous SVPWM at the switching frequency of the converter.</p>'}
    <button type="button" class="btn small" data-modadd="1">Add range</button></div>`;
}

/* Notch table of a diesel engine (REQ-VEH-055): one row per notch, checked as it is typed (the same checks as the
   calculation, simtool/vehicle/genset.py). */
const NOTCH_COLS = [["Notch", ""], ["Speed", "rpm"], ["Power", "kW"], ["Fuel", "L/h"]];
function notchProblems(rows) {
  const P = [];
  if (!Array.isArray(rows) || rows.length < 2) P.push("At least idle (notch 0) and one notch are needed.");
  (rows || []).forEach((r, i) => {
    if (!Array.isArray(r) || r.length !== 4 || r.some((x) => typeof x !== "number" || !isFinite(x))) P.push(`Row ${i + 1}: four numbers are needed.`);
    else if (r.some((x) => x < 0)) P.push(`Row ${i + 1}: no value can be negative.`);
  });
  const ok = (rows || []).filter((r) => Array.isArray(r) && r.length === 4 && r.every((x) => typeof x === "number" && isFinite(x)));
  const s = [...ok].sort((a, b) => a[0] - b[0]);
  if (s.some((r, i) => r[0] !== i)) P.push("The notches must be numbered 0, 1, 2… without gaps.");
  if (s.length && s[0][2] !== 0) P.push("Notch 0 is idle: its power must be 0 kW.");
  for (let i = 1; i < s.length; i++) if (s[i][1] < s[i - 1][1] || s[i][2] < s[i - 1][2]) P.push(`Notch ${s[i][0]}: speed and power cannot be lower than in notch ${s[i - 1][0]}.`);
  return P;
}
function notchTableField(p, n, v) {
  const rows = Array.isArray(v) ? v : [];
  const bad = notchProblems(rows);
  return `<div class="notchtable"><div class="field col"><span>${esc(p.label)} ${helpBtn(p.help || "")}</span></div>
    <div class="table-wrap"><table class="table compact inputs-table"><thead><tr>${NOTCH_COLS.map(([l, u]) => `<th class="num">${l}${u ? ` <em>${u}</em>` : ""}</th>`).join("")}<th class="del"></th></tr></thead><tbody>
    ${rows.map((r, i) => `<tr>${NOTCH_COLS.map((_, c) => `<td><input type="text" class="num" data-arch-param="notches" data-kind="notchrow" data-notch="${i}|${c}" value="${esc(Array.isArray(r) ? r[c] ?? "" : "")}" aria-label="${NOTCH_COLS[c][0]} of row ${i + 1}"></td>`).join("")}
      <td class="del"><button type="button" class="btn small danger" data-notchdel="${i}" aria-label="Remove row ${i + 1}">×</button></td></tr>`).join("")}</tbody></table></div>
    <div class="row"><button type="button" class="btn small" data-notchadd="1">Add notch</button></div>
    ${bad.length ? `<ul class="bad-list">${bad.map((x) => `<li class="bad-text">${esc(x)}</li>`).join("")}</ul>` : '<p class="hint">Notch 0 is idle. In a notch the engine gives up to its power; the fuel is linear in the power between idle and the notch.</p>'}</div>`;
}

/* Name, rotation and schematic tags of a component (shared by every form). */
function archComponentFields(n, d) {
  return `<label class="field"><span>Name</span><input type="text" data-arch="name" value="${esc(n.name)}"></label>
        <div class="field"><span>Rotation ${helpBtn("Rotate the component in steps of 90° to connect it top to bottom (0°), right to left (90°), bottom to top (180°, e.g. a source under the DC link) or left to right (270°). The ports show IN and OUT in the direction of the power in traction. Shortcut: select it and press R (Shift+R turns the other way).")}</span>
          <span class="row"><b>${d.rot(n)}°</b> <span class="muted">${{ 0: "top to bottom", 90: "right to left", 180: "bottom to top", 270: "left to right" }[d.rot(n)]}</span><button type="button" class="btn small" id="archRot">Rotate 90°</button></span></div>
        <label class="field"><span>Schematic device tags ${helpBtn("Optional: the tags of this component in the electrical schematic (e.g. of the battery, of the LVPS or of a cabinet), separated by commas. Never required; shown on the diagram as a small dot with the tags in its tooltip.")}</span><input type="text" data-arch="tags" value="${esc((n.tags || []).join(', '))}" placeholder="optional"></label>`;
}

/* Panel of several selected components (REQ-VEH-093): what they are, move them to a car at once, rotate, delete. */
function archGroupProps(box, d, types, ns) {
  const carParam = (n) => ((types[n.type] || {}).params || []).find((p) => p.kind === "car");
  const withCar = ns.filter(carParam), cars = (S.project.vehicle.layout.cars || []).map((c, i) => [i + 1, c.name || `Car ${i + 1}`]);
  const byType = {};
  ns.forEach((n) => { const l = (types[n.type] || {}).label || n.type; byType[l] = (byType[l] || 0) + 1; });
  const cur = new Set(withCar.map((n) => Number(n.params[carParam(n).key]) || 0));
  box.innerHTML = `<div class="props-head"><span class="badge">Selection</span><h2>${ns.length} components</h2>
      <span class="muted">${Object.entries(byType).map(([l, k]) => `${k} × ${esc(l)}`).join(" · ")}</span></div>
    <fieldset><legend>Selected</legend><ul class="sel-list">${ns.slice(0, 14).map((n) => `<li>${esc(n.name)}</li>`).join("")}${ns.length > 14 ? `<li class="muted">and ${ns.length - 14} more</li>` : ""}</ul></fieldset>
    ${withCar.length ? `<fieldset><legend>Car</legend><label class="field"><span>Move to</span><select id="grpCar"><option value="" ${cur.size === 1 ? "" : "selected"} disabled>${cur.size === 1 ? "" : "several cars"}</option>
      ${cars.map(([k, l]) => `<option value="${k}" ${cur.size === 1 && cur.has(k) ? "selected" : ""}>${esc(l)}</option>`).join("")}<option value="0" ${cur.size === 1 && cur.has(0) ? "selected" : ""}>No car</option></select></label>
      ${withCar.length < ns.length ? `<p class="hint">${ns.length - withCar.length} of them take their car from their axle or bogie and stay where they are.</p>` : ""}</fieldset>` : ""}
    <p class="hint">Drag any of them to move them together. Ctrl or Shift + click adds or removes one; Shift + drag on the background selects with a box; Ctrl+A selects all; Esc clears.</p>
    <div class="row"><button type="button" class="btn" id="grpRot">Rotate 90°</button><button type="button" class="btn danger" id="grpDel">Delete ${ns.length} components</button></div>`;
  if ($("grpCar")) $("grpCar").onchange = () => {
    const k = Number($("grpCar").value) || 0;
    histNext(`move ${withCar.length} components to ${k ? cars[k - 1][1] : "no car"}`);
    for (const n of withCar) n.params[carParam(n).key] = k || "";
    d.changed();                                        // the car boxes follow (REQ-VEH-094)
    archProps(d, types);
  };
  $("grpRot").onclick = () => d.rotateSelection(90);
  $("grpDel").onclick = () => d.deleteSelection();
}

function archProps(d, types) {
  const box = $("archProps");
  if (!box) return;
  const m = S.project.architecture;
  $("archCount").textContent = `${m.nodes.length} components · ${m.links.length} connections`;
  const sel = d.sel;
  const many = sel && sel.kind === "node" ? [...d.picked()].map((id) => d.node(id)).filter(Boolean) : [];
  if (many.length > 1) { archGroupProps(box, d, types, many); return; }       // REQ-VEH-093
  if (sel && sel.kind === "node") {
    const n = d.node(sel.id);
    const t = types[n.type];
    const secs = [...new Set(t.params.map((p) => p.section || "Parameters"))];
    if (n.type === "traction_motor") box.innerHTML = motorForm(n, t, d);              // REQ-VEH-072: its own layout
    else if (n.type === "traction_inverter") box.innerHTML = converterForm(n, t, d);   // REQ-HARM-040
    else box.innerHTML = `<div class="props-head"><span class="badge" style="color:${t.color}">${esc(t.label)}</span><h2>${esc(n.name)}</h2>
        <span class="muted">${esc(t.category)}${t.ports.length ? " · " + t.ports.map((p) => `${p.id} (${p.kind})`).join(", ") : ""}</span></div>
      <fieldset><legend>Component</legend>${archComponentFields(n, d)}</fieldset>
      ${sameField(n, t)}
      ${n.type === "traction_battery" ? batFormHtml(n, t)
        + `<fieldset><legend>Installation</legend>${t.params.filter((p) => p.kind === "car").map((p) => archParamField(p, n)).join("")}</fieldset>`
        : secs.map((s) => `<fieldset><legend>${esc(s)}</legend>${t.params.filter((p) => (p.section || "Parameters") === s && archShown(p, n)).map((p) => archParamField(p, n)).join("")}</fieldset>`
          ).join("")}
      ${n.type === "wheelset" ? '<p class="hint">The axle chosen here becomes a motored axle when a motor drives this wheelset.</p>' : ""}
      ${t.effect === "ideal" ? '<p class="hint">In the calculations it is an ideal connection (zero impedance): drawn as in the schematic, no electrical effect.</p>' : ""}
      <div class="row"><button type="button" class="btn danger" id="archDel">Delete component</button></div>`;
    box.querySelectorAll("[data-arch],[data-arch-param]").forEach((inp) => inp.addEventListener("change", () => {
      if (inp.dataset.arch === "tags") n.tags = inp.value.split(/[,;]+/).map((x) => x.trim()).filter(Boolean);
      else if (inp.dataset.arch) n.name = inp.value.trim() || n.name;
      else if (inp.dataset.kind === "choice") n.params[inp.dataset.archParam] = JSON.parse(inp.value);
      else if (inp.dataset.kind === "modrow") {
        const [i, f] = inp.dataset.modrow.split("|");
        const rows = n.params.modulation_table = n.params.modulation_table || [];
        rows[Number(i)][f] = ["modulation", "angles_deg", "pattern"].includes(f) ? inp.value : (inp.value.trim() === "" ? "" : Number(inp.value.replace(",", ".")));
        if (f === "modulation" && inp.value === "pattern" && !rows[Number(i)].pattern) rows[Number(i)].pattern = Object.keys(n.params.pulse_patterns || {})[0] || "";
        if (f === "modulation") { sameSpread(n, t, "modulation_table"); d.changed(); archProps(d, types); return; }
      } else if (inp.dataset.kind === "notchrow") {
        const [i, c] = inp.dataset.notch.split("|").map(Number);
        const rows = n.params.notches = clone(Array.isArray(n.params.notches) ? n.params.notches : t.params.find((p) => p.key === "notches").default);
        const x = inp.value.trim().replace(",", ".");
        rows[i][c] = x === "" || !isFinite(Number(x)) ? x : Number(x);
        sameSpread(n, t, "notches"); d.changed(); archProps(d, types); return;
      } else if (inp.dataset.kind === "table") {
        n.params[inp.dataset.archParam] = inp.value.split("\n").map((l) => l.split(/[,;\s]+/).filter(Boolean).map(Number))
          .filter((r) => r.length >= 2 && r.every(Number.isFinite));
      } else if (inp.dataset.kind) n.params[inp.dataset.archParam] = inp.dataset.kind === "car" ? Number(inp.value) || "" : inp.value;
      else n.params[inp.dataset.archParam] = scalar(inp.value, n.params[inp.dataset.archParam]);
      if (inp.dataset.archParam) sameSpread(n, t, inp.dataset.archParam);   // REQ-VEH-036: edited once for the group
      d.changed();
    }));
    bindSame(d, types, n, t);
    if (n.type === "traction_motor") { motCurves(n); motEffMap(n); }
    if (n.type === "traction_motor") { motLibrary().then((fresh) => { if (fresh && d.sel && d.sel.id === n.id) archProps(d, types); }); motBind(box, n, t, d, types); }
    if (n.type === "traction_inverter") { cvLibrary().then((fresh) => { if (fresh && d.sel && d.sel.id === n.id) archProps(d, types); }); cvBind(box, n, t, d, types); }
    if (n.type === "traction_battery") { batLibrary().then((fresh) => { if (fresh && d.sel && d.sel.id === n.id) archProps(d, types); }); batBind(box, n, t, d, types); }
    box.querySelectorAll("[data-modadd]").forEach((b) => b.onclick = () => {
      const rows = n.params.modulation_table = n.params.modulation_table || [];
      if (rows.length && rows[rows.length - 1].f0_to_Hz === "") rows[rows.length - 1].f0_to_Hz = 60;
      rows.push({ f0_to_Hz: "", modulation: "svpwm", f_sw_Hz: n.params.f_sw_Hz || 1000, pulses: "", angles_deg: "", hyst_Hz: 2 });
      sameSpread(n, t, "modulation_table");
      d.changed(); archProps(d, types);
    });
    box.querySelectorAll("[data-moddel]").forEach((b) => b.onclick = () => {
      n.params.modulation_table.splice(Number(b.dataset.moddel), 1);
      sameSpread(n, t, "modulation_table");
      d.changed(); archProps(d, types);
    });
    box.querySelectorAll("[data-notchadd]").forEach((b) => b.onclick = () => {
      const rows = n.params.notches = clone(Array.isArray(n.params.notches) ? n.params.notches : []);
      const last = rows[rows.length - 1] || [-1, 0, 0, 0];
      rows.push([Number(last[0]) + 1, last[1], last[2], last[3]]);
      sameSpread(n, t, "notches"); d.changed(); archProps(d, types);
    });
    box.querySelectorAll("[data-notchdel]").forEach((b) => b.onclick = () => {
      n.params.notches.splice(Number(b.dataset.notchdel), 1);
      sameSpread(n, t, "notches"); d.changed(); archProps(d, types);
    });
    if ($("archRot")) $("archRot").onclick = () => d.rotateSelection(90);
    $("archDel").onclick = () => d.deleteSelection();
    return;
  }
  if (sel && sel.kind === "link") {
    const l = m.links.find((x) => x.id === sel.id);
    const a = d.node(l.from.node), b = d.node(l.to.node);
    const kind = d.kindOf(l.from);
    const c = l.cable;
    const lib = S.lib.cables || [];
    const types = [...lib.map((t) => t.name), ...(c && c.type && !lib.some((t) => t.name === c.type) ? [c.type] : [])];
    const linkedMode = c && c.mode === "schematic";
    const cableForm = !c ? "" : `<fieldset><legend>Cable ${helpBtn("Two ways, chosen per cable: manual (type from the library, length, conductors) or linked to the Schematics wire list (it takes length, cross-section, type and conductors from the physical cable or wires chosen, and follows the new revisions). Switching to manual keeps the last values taken from the schematic.")}</legend>
        <label class="field"><span>Definition</span><select data-cab="mode"><option value="manual" ${linkedMode ? "" : "selected"}>Manual</option><option value="schematic" ${linkedMode ? "selected" : ""}>Linked to the schematic</option></select></label>
        ${linkedMode ? `<div class="kv-list"><div class="kv"><span>Schematic</span><b>${(c.schematic || []).map((x) => `${esc(x.car)} · ${esc(x.id)}`).join(", ") || "not chosen yet"}</b></div><div class="kv"><span>Origin</span><b>${esc(c.origin || "—")}</b></div></div>
          ${c.broken ? `<p class="hint bad-text">${esc(c.broken)}: re-link it (proposals in Schematics → Vehicle links) or switch it to manual.</p>` : ""}
          <div class="row"><button type="button" class="btn small" id="cabPick">Same as schematic cable…</button></div>` : ""}
        <label class="field"><span>Name</span><input type="text" data-cab="name" value="${esc(c.name || "")}"></label>
        <label class="field"><span>Cable type</span><select data-cab="type">${types.map((t) => `<option ${t === c.type ? "selected" : ""}>${esc(t)}</option>`).join("")}</select></label>
        <label class="field"><span>Length <em>m</em></span><input type="text" data-cab="length_m" value="${esc(c.length_m ?? "")}"></label>
        <label class="field"><span>Phases or poles</span><input type="number" min="1" max="3" data-cab="poles" value="${esc(c.poles ?? 1)}"></label>
        <label class="field"><span>Conductors in parallel per pole</span><input type="number" min="1" max="12" data-cab="parallel" value="${esc(c.parallel ?? 1)}"></label>
        <label class="check"><input type="checkbox" data-cab="return" ${c.return ? "checked" : ""}> Return conductor of the same type ${helpBtn("For a DC or single-phase connection: the return cable (e.g. from the converter down to the rail) is counted in the loop R and L.")}</label>
        <label class="field"><span>L' of this cable <em>µH/m</em> ${helpBtn("Leave it empty to use the average L' of the project (Architecture summary), or the value of the cable type.")}</span><input type="text" data-cab="L_uH_per_m" value="${esc(c.L_uH_per_m ?? "")}" placeholder="average"></label>
        <div id="cabEq" class="kv-list"><p class="hint">Calculating…</p></div></fieldset>`;
    box.innerHTML = `<div class="props-head"><span class="badge">Connection</span><h2>${esc(a.name)} → ${esc(b.name)}</h2>
      <span class="muted">${esc(l.from.port)} → ${esc(l.to.port)} · ${esc(kind)}</span></div>
      ${kind !== "mech" ? `<fieldset><legend>Power cable</legend><label class="check"><input type="checkbox" id="cabOn" ${c ? "checked" : ""}> This connection is a cable ${helpBtn("A connection that is not a cable is ideal (zero impedance). A cable adds its R, L and C to the vehicle model; the line-side cables enter the vehicle input impedance of the harmonics module.")}</label></fieldset>` : ""}
      ${cableForm}
      ${kind !== "mech" && !c ? `<fieldset><legend>Wiring resistance ${helpBtn("Loop resistance of the wiring of this connection (at least for low-voltage connections). Its origin is shown: estimated (default, so the early phase works without schematics), manual, or schematic rev. X (from Schematics → Vehicle links). A manual value is never replaced without confirming.")}</legend>
        <label class="field"><span>Loop resistance <em>mΩ</em></span><input type="text" id="wirR" value="${esc((l.wiring || {}).R_mohm ?? "")}" placeholder="${kind === "lv" ? "10 (estimated)" : "—"}"></label>
        <p class="hint">Origin: ${esc((l.wiring || {}).origin || (kind === "lv" ? "estimated" : "—"))}</p></fieldset>` : ""}
      <div class="row"><button type="button" class="btn danger" id="archDel">Delete connection</button></div>`;
    $("archDel").onclick = () => d.deleteSelection();
    if ($("cabOn")) $("cabOn").onchange = (ev) => {
      if (ev.target.checked) {
        const n = m.links.filter((x) => x.cable).length + 1;
        l.cable = { name: `W${n}`, type: (lib[0] || {}).name || "", length_m: 10, parallel: 1, poles: kind === "ac3" ? 3 : 1, return: kind === "hv" || kind === "dc" };
      } else delete l.cable;
      d.changed();
    };
    if ($("wirR")) $("wirR").onchange = (ev) => {
      const v = ev.target.value.trim();
      if (v === "") delete l.wiring; else l.wiring = { R_mohm: Number(v.replace(",", ".")), origin: "manual" };
      d.changed(); archProps(d, types);
    };
    if ($("cabPick")) $("cabPick").onclick = () => cablePicker(l, d, types);
    box.querySelectorAll("[data-cab]").forEach((inp) => inp.addEventListener("change", () => {
      const k = inp.dataset.cab;
      if (k === "mode") {
        if (inp.value === "manual") { c.mode = "manual"; c.origin = c.origin ? `manual (last values from ${c.origin})` : "manual"; delete c.broken; }
        else c.mode = "schematic";
        d.changed(); archProps(d, types); return;
      }
      if (k === "return") c.return = inp.checked;
      else if (k === "name" || k === "type") c[k] = inp.value;
      else if (inp.value.trim() === "") delete c[k];
      else c[k] = Number(inp.value.replace(",", ".")) || c[k];
      d.changed();
    }));
    if (c) api("/api/vehicle/cables", { project: S.project }).then((r) => {
      const e = r.cables.find((x) => x.link === l.id);
      if (!e || !$("cabEq")) return;
      $("cabEq").innerHTML = `${e.warnings.map((w) => `<p class="hint bad-text">${esc(w)}</p>`).join("")}
        <div class="kv"><span>Cross-section</span><b>${e.section_mm2 ? fmt(e.section_mm2, 0) + " mm²" : "—"}${e.shielded ? " · shielded" : ""}</b></div>
        <div class="kv"><span>R per pole at ${fmt(e.temperature_C, 0)} °C</span><b>${fmt(e.R_ohm * 1e3, 2)} mΩ</b></div>
        <div class="kv"><span>L per pole</span><b>${fmt(e.L_uH, 1)} µH</b></div>
        <div class="kv"><span>C per pole</span><b>${fmt(e.C_nF, 1)} nF</b></div>
        ${c.return ? `<div class="kv"><span>Loop R · L</span><b>${fmt(e.R_loop_ohm * 1e3, 2)} mΩ · ${fmt(e.L_loop_uH, 1)} µH</b></div>` : ""}
        <p class="hint">Origin: ${esc(e.origin)}</p>`;
    }).catch((e2) => { if ($("cabEq")) $("cabEq").innerHTML = `<p class="hint bad-text">${esc(e2.message)}</p>`; });
    return;
  }
  const byCat = {};
  for (const n of m.nodes) { const c = (types[n.type] || {}).category || "Other"; byCat[c] = (byCat[c] || 0) + 1; }
  const linked = new Set(m.links.flatMap((l) => [`${l.from.node}.${l.from.port}`, `${l.to.node}.${l.to.port}`]));
  const free = m.nodes.flatMap((n) => (types[n.type] ? types[n.type].ports : []).filter((p) => !p.optional && !linked.has(`${n.id}.${p.id}`)).map((p) => `${n.name} · ${p.id}`));
  const info = (S.cache["veh.info"] || {}).data;
  box.innerHTML = `<div class="props-head"><span class="badge">Summary</span><h2>Architecture</h2><span class="muted">Select a component or a connection to edit it.</span></div>
    <fieldset><legend>Components</legend>${Object.entries(byCat).map(([c, k]) => `<div class="kv"><span>${esc(c)}</span><b>${k}</b></div>`).join("") || '<p class="hint">Empty: drag components from the left.</p>'}</fieldset>
    ${info ? `<fieldset><legend>Motors (${info.motors.length})</legend>${info.motors.map((x) => `<div class="kv"><span>${esc(x.name)} · axle ${esc(x.axle)}</span><b>${esc(x.inverter || "no converter")}</b></div>`).join("") || '<p class="hint">No motor with gearbox and wheelset yet.</p>'}
      ${info.errors.length ? `<ul class="warn-list">${info.errors.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>` : ""}</fieldset>` : ""}
    <fieldset><legend>Cables ${helpBtn("Settings of every power cable of the vehicle: R' is corrected to the operating temperature (copper +0.39 %/K); L' is one average value for every cable, since it depends on the routing.")}</legend>
      <div class="kv"><span>Power cables</span><b>${m.links.filter((x) => x.cable).length}</b></div>
      <label class="field"><span>Operating temperature <em>°C</em></span><input type="text" id="cabT" value="${esc((m.cable_settings || {}).temperature_C ?? 20)}"></label>
      <label class="field"><span>Average L' <em>µH/m</em></span><input type="text" id="cabL" value="${esc((m.cable_settings || {}).L_uH_per_m ?? 1)}"></label></fieldset>
    <fieldset><legend>Unconnected ports (${free.length})</legend>${free.length ? `<ul class="warn-list">${free.slice(0, 12).map((f) => `<li>${esc(f)}</li>`).join("")}${free.length > 12 ? `<li>… and ${free.length - 12} more</li>` : ""}</ul>` : '<p class="hint">Everything is connected.</p>'}</fieldset>`;
  const cs = () => { m.cable_settings = { temperature_C: Number(($("cabT").value || "20").replace(",", ".")) || 20, L_uH_per_m: Number(($("cabL").value || "1").replace(",", ".")) || 1 }; markDirty(""); };
  $("cabT").onchange = cs;
  $("cabL").onchange = cs;
}

function cabLibDraw() {
  const lib = S.lib.cables || [];
  if (!S.ui.cabOwn) S.ui.cabOwn = lib.filter((t) => t.source === "user").map((t) => ({ ...t }));
  const own = S.ui.cabOwn;
  const ex = lib.filter((t) => t.source === "example" && !own.some((o) => o.name === t.name));
  const cell = (i, k, v, w = 80) => `<td><input type="text" data-cl="${i}|${k}" value="${esc(v ?? "")}" style="width:${w}px"></td>`;
  $("cabLib").innerHTML = `<table class="table edit"><thead><tr><th>Name</th><th class="num">Section (mm²)</th><th>Material</th><th>Rated voltage</th><th>Shielded</th><th class="num">R' 20 °C (Ω/km)</th><th class="num">C' (nF/km)</th><th class="num">L' (µH/m)</th><th></th></tr></thead><tbody>
    ${own.map((t, i) => `<tr>${cell(i, "name", t.name, 220)}${cell(i, "section_mm2", t.section_mm2, 64)}<td><select data-cl="${i}|material"><option ${t.material === "Cu" ? "selected" : ""}>Cu</option><option ${t.material === "Al" ? "selected" : ""}>Al</option></select></td>
      ${cell(i, "U_rated", t.U_rated, 76)}<td class="ctr"><input type="checkbox" data-cl="${i}|shielded" ${t.shielded ? "checked" : ""}></td>${cell(i, "R20_ohm_per_km", t.R20_ohm_per_km, 70)}${cell(i, "C_nF_per_km", t.C_nF_per_km, 64)}${cell(i, "L_uH_per_m", t.L_uH_per_m, 56)}
      <td><button type="button" class="btn small danger" data-cldel="${i}" aria-label="Remove type">×</button></td></tr>`).join("")}
    ${ex.map((t) => `<tr class="muted-row"><td>${esc(t.name)} <span class="tag">example</span></td><td class="num">${fmt(t.section_mm2, 0)}</td><td>${esc(t.material)}</td><td>${esc(t.U_rated || "")}</td><td class="ctr">${t.shielded ? "yes" : ""}</td><td class="num">${fmt(t.R20_ohm_per_km, 3)}</td><td class="num">${t.C_nF_per_km ?? ""}</td><td class="num">${t.L_uH_per_m ?? ""}</td><td></td></tr>`).join("")}</tbody></table>`;
  document.querySelectorAll("[data-cl]").forEach((inp) => inp.onchange = () => {
    const [i, k] = inp.dataset.cl.split("|");
    own[Number(i)][k] = inp.type === "checkbox" ? inp.checked : inp.value;
  });
  document.querySelectorAll("[data-cldel]").forEach((b) => b.onclick = () => { own.splice(Number(b.dataset.cldel), 1); cabLibDraw(); });
}

/* Short label of a power cable on the diagram: name · length · cross-section · M (manual) (REQ-VEH-028). */
function cableLabel(c) {
  const t = (S.lib.cables || []).find((x) => x.name === c.type);
  const n = Number(c.parallel) > 1 ? `${c.parallel}×` : "";
  return [c.name || "cable", c.length_m !== undefined && c.length_m !== "" ? `${fmt(Number(c.length_m), 0)} m` : "", t ? `${n}${fmt(t.section_mm2, 0)} mm²` : "", "M"].filter(Boolean).join(" · ");
}

/* ================================================================== reserved modules */
page("battery", { render(el) {
  el.innerHTML = pageHead("Battery balance", "On hold: requirements in definition") + onHoldCard("Battery balance", [
    "Whole low-voltage DC network: LVPS, batteries and DC loads", "P / Z / I load types at minimum, nominal and maximum voltage",
    "Installed power of the LVPS", "Autonomy profiles with the LVPS out of service"]);
} });

function kpi(v, k, cls = "") { return `<div class="kpi ${cls}"><span class="v">${v}</span><span class="k">${esc(k)}</span></div>`; }

/* ================================================================== settings: company theme (REQ-GEN-011, GEN-012) */
function svgToPng(svgText, height = 480) {
  return new Promise((res, rej) => {
    const img = new Image();
    img.onload = () => {
      const k = height / (img.naturalHeight || height);
      const w = Math.max(1, Math.round((img.naturalWidth || height) * k));
      const c = document.createElement("canvas");
      c.width = w; c.height = height;
      c.getContext("2d").drawImage(img, 0, 0, w, height);
      res(c.toDataURL("image/png"));
    };
    img.onerror = () => rej(new Error("The SVG could not be read"));
    img.src = "data:image/svg+xml;base64," + btoa(unescape(encodeURIComponent(svgText)));
  });
}

const COLOR_LABELS = {
  primary: ["Primary", "Main buttons, logo mark, table headers of the Excel exports and the cover of the PDF."],
  accent: ["Highlight", "Lines, bars and fills only: selected tab, progress, selected rows, totals of the Excel exports. Never used for text."],
  background: ["Background", "Background of the application window."],
};

// Language of the interface and of the reports and plots (REQ-GEN-089). The names of the languages and the samples
// are written in each language and never translated (data-notr).
const LANG_SAMPLES = {
  en: { button: "Run all cases", plot: ["Vehicle speed", "Time (s)", "Speed (km/h)", "Speed limit", "Speed"] },
  es: { button: "Ejecutar todos los casos", plot: ["Velocidad del vehículo", "Tiempo (s)", "Velocidad (km/h)", "Límite de velocidad", "Velocidad"] },
  va: { button: "Executa tots els casos", plot: ["Velocitat del vehicle", "Temps (s)", "Velocitat (km/h)", "Límit de velocitat", "Velocitat"] },
};

function langTiles(group, chosen, off) {
  return `<div class="lg-tiles" role="radiogroup">${Object.entries(I18N.langs).map(([k, name]) => `<button type="button" role="radio" aria-checked="${k === chosen}"
      class="lg-tile${k === chosen ? " on" : ""}" data-lg-${group}="${k}" ${off ? "disabled" : ""}>
      <span class="lg-code" data-notr>${k.toUpperCase()}</span>${k === "en" ? '<span class="lg-tag">default</span>' : ""}<b data-notr>${esc(name)}</b>
      <span class="lg-smp" data-notr>${group === "ui" ? `<span class="lg-btn">${esc(LANG_SAMPLES[k].button)}</span>` : esc(LANG_SAMPLES[k].plot[0])}</span></button>`).join("")}</div>`;
}

function langPlot(k) {
  const p = LANG_SAMPLES[k].plot, ser = (S.theme && S.theme.series) || S.defaultSeries || ["#0B3F75", "#A8AD00"];
  return `<svg viewBox="0 0 520 190" class="lg-plot" role="img" aria-label="${esc(p[0])}" data-notr>
    <text x="275" y="16" text-anchor="middle" font-size="12" font-weight="700">${esc(p[0])}</text>
    ${[0, 1, 2, 3, 4].map((i) => `<line x1="50" x2="505" y1="${26 + i * 32}" y2="${26 + i * 32}" stroke="#ddd" stroke-width=".6"/>`).join("")}
    <rect x="50" y="26" width="455" height="128" fill="none" stroke="#333" stroke-width=".8"/>
    <path d="M50 154 L62 118 L80 118 L92 54 L130 54 L150 154 L170 154 L188 54 L215 54 L232 154 L250 154 L262 70 L330 70 L350 154 L370 154 L384 62 L470 62 L490 154" fill="none" stroke="${esc(ser[0])}" stroke-width="1.1"/>
    <path d="M50 110 L95 110 L95 46 L320 46 L320 120 L360 120 L360 56 L505 56" fill="none" stroke="${esc(ser[1] || ser[0])}" stroke-width="1" stroke-dasharray="4 3"/>
    <text x="275" y="182" text-anchor="middle" font-size="11">${esc(p[1])}</text>
    <text x="16" y="90" text-anchor="middle" font-size="11" transform="rotate(-90 16 90)">${esc(p[2])}</text>
    <rect x="360" y="118" width="140" height="30" fill="#fff" stroke="#999" stroke-width=".6"/>
    <line x1="366" x2="386" y1="127" y2="127" stroke="${esc(ser[1] || ser[0])}" stroke-dasharray="4 3"/><text x="390" y="130" font-size="9">${esc(p[3])}</text>
    <line x1="366" x2="386" y1="140" y2="140" stroke="${esc(ser[0])}"/><text x="390" y="143" font-size="9">${esc(p[4])}</text></svg>`;
}

page("settings.lang", { title: "Language", render(el) {
  const same = I18N.reports === "same", rep = I18N.plots;
  el.innerHTML = pageHead("Language", "Stored on this computer: each user chooses their own. The project files do not change and open the same in any language.") + `
    <div class="grid-2">
      <div class="card"><div class="card-head"><span class="card-title">Interface</span>${helpBtn("Menus, pages, forms, messages, toasts, dialogs, help cards, guides and the tour.")}</div><div class="card-body">
        <p class="hint" style="margin-top:0">Menus, pages, forms, messages, help cards and guides.</p>
        ${langTiles("ui", I18N.ui)}
        <p class="hint">Changes at once, no restart. Undo history and unsaved work are kept.</p></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Reports and plots</span>${helpBtn("Every PDF report, Excel export and PowerPoint summary, and every plot: in the application, in the reports and when copied or saved as PNG or SVG. Templates that simtool reads back (track data, load profiles, motor loss data, EMC requirements) stay in English.")}</div><div class="card-body">
        <label class="check"><input type="checkbox" id="lgSame" ${same ? "checked" : ""}> Same as the interface</label>
        ${langTiles("rep", rep, same)}
        <div class="lg-applies"><span>PDF reports</span><span>Excel exports</span><span>PowerPoint summary</span><span>Plots in the app</span><span>Plots copied as PNG/SVG</span></div>
        <div class="lg-prev">${langPlot(rep)}</div></div></div>
    </div>
    <div class="card"><div class="card-head"><span class="card-title">What is never translated</span></div><div class="card-body">
      <ul class="lg-keep hint">
        <li>What you type: names of cases, routes, stations, components, modes and notes.</li>
        <li>Units and symbols (km/h, kN, μ, AW2) and numbers: always with a decimal point.</li>
        <li>The project file (.simtool) and the model files: their contents stay in English, so a project made in one language opens the same in the others.</li>
      </ul></div></div>`;
  el.querySelectorAll("[data-lg-ui]").forEach((b) => b.onclick = () => i18nSet(b.dataset.lgUi, I18N.reports));
  el.querySelectorAll("[data-lg-rep]").forEach((b) => b.onclick = () => i18nSet(I18N.ui, b.dataset.lgRep));
  $("lgSame").onchange = (e) => i18nSet(I18N.ui, e.target.checked ? "same" : I18N.plots);
} });

page("settings", {
  render(el) {
    const t = S.theme, c = t.colors;
    const series = (t.series || S.defaultSeries || []).slice(0, 8);
    while (series.length < 8) series.push((S.defaultSeries || ["#888888"])[series.length % (S.defaultSeries || [1]).length] || "#888888");
    const size = t.logo_size || "medium";
    const lg = S.hasLogo ? logoHtml() : '<span class="muted">No logo</span>';
    el.innerHTML = pageHead("Company theme", "Stored on this computer, not in the project files: every project opens with your theme.") + `
      <div class="grid-2">
        <div class="card"><div class="card-head"><span class="card-title">Logo</span></div><div class="card-body">
          <div class="row"><button type="button" class="btn primary" id="logoUp">Upload logo…</button>${S.hasLogo ? '<button type="button" class="btn danger" id="logoDel">Remove</button>' : ""}
            <span class="grow"></span><label class="field inline-sel"><span>Size on the start screen and reports ${helpBtn("The logo always fits inside a fixed box; this chooses the box on the start screen, the PDF cover and the Excel cover. In the top bar and on the plots it is always small.")}</span>
            <select id="logoSize">${["small", "medium", "large"].map((k) => `<option value="${k}" ${k === size ? "selected" : ""}>${k[0].toUpperCase() + k.slice(1)}</option>`).join("")}</select></label></div>
          <div class="logo-previews">
            <figure><div class="pv"><div class="pv-bar">${S.hasLogo ? logoHtml("small") : lg}</div></div><figcaption>Top bar</figcaption></figure>
            <figure><div class="pv"><div class="proj-logo size-${esc(size)}" style="border:0;padding:0">${lg}</div></div><figcaption>Start screen</figcaption></figure>
            <figure><div class="pv pv-plot"><svg viewBox="0 0 160 70" aria-hidden="true"><path d="M8 60 L40 20 L80 28 L120 12 L152 30" fill="none" stroke="${esc(series[0])}" stroke-width="2"/><path d="M8 62 L40 44 L80 50 L120 36 L152 46" fill="none" stroke="${esc(series[1])}" stroke-width="2"/></svg>${S.hasLogo ? `<span class="pv-wm">${logoHtml()}</span>` : ""}</div><figcaption>Plots: watermark</figcaption></figure>
            <figure><div class="pv"><div class="pv-cover size-${esc(size)}">${lg}</div></div><figcaption>PDF and Excel cover</figcaption></figure>
          </div>
          <p class="hint">PNG or SVG. Empty margins around the logo are removed automatically when it is uploaded.</p></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Your name</span>${helpBtn("Written in the history of the changes of every project you save (File → Project history). Empty = the user of this computer.")}</div><div class="form">
          <label class="field"><span>Name in the project history</span><input type="text" id="userName" value="${esc(S.userName || "")}" placeholder="${esc(S.computerUser || "")}" maxlength="80"></label></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Modules in development</span>${helpBtn("Auxiliaries, Battery, Schematics and Harmonics & EMC are not part of this version: they are hidden from the menus. Turn this on, on this computer only, to use them as a preview.")}</div><div class="card-body">
          <label class="check"><input type="checkbox" id="devMods" ${devModules() ? "checked" : ""}> Show modules in development (preview)</label></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Welcome screen images</span>${helpBtn("Images that fill the band at the top of the welcome screen, blended into the primary colour, one after another when there are several (e.g. vehicles of the company). A wide landscape photo, at least 1600 px wide, looks best; PNG, JPEG or WebP up to 8 MB. They stay on this computer (or in the company brand folder «branding/welcome» next to the executable), never in the repository.")}</div><div class="card-body">
          <div class="welcome-thumbs">${(S.welcome || []).map((n, i) => `<figure><img src="/branding/welcome/${encodeURIComponent(n)}?v=${S.logoV || 0}" alt=""><figcaption><span class="ell">${esc(n)}</span>
            <button type="button" class="btn small icon" data-wmove="${i}:-1" ${i === 0 ? "disabled" : ""} aria-label="Move ${esc(n)} left">◀</button><button type="button" class="btn small icon" data-wmove="${i}:1" ${i === S.welcome.length - 1 ? "disabled" : ""} aria-label="Move ${esc(n)} right">▶</button>
            <button type="button" class="btn small danger" data-wdel="${esc(n)}" aria-label="Remove ${esc(n)}">×</button></figcaption></figure>`).join("") || '<p class="hint">No images: the welcome screen shows the 3D picture of the vehicle of the last project.</p>'}</div>
          <div class="row"><button type="button" class="btn" id="welUp">Add image…</button></div></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Font of reports and plots</span>${helpBtn("The company typeface for every PDF report (headings, text, tables) and every plot (titles, axes, legends). Upload its .ttf or .otf files (regular, bold, italic…). They stay on this computer (or in the company brand folder «branding/fonts» next to the executable), never in the repository. Make sure the licence of the font allows embedding it in PDF files. Numeric columns of the tables keep the monospace typeface.")}</div><div class="card-body">
          ${S.font && S.font.family ? `<div class="kv"><span>Font in use</span><b>${esc(S.font.family)}</b></div>
            ${S.font.sample ? `<img class="font-sample" src="${S.font.sample}" alt="Sample of ${esc(S.font.family)}" style="max-width:100%;border:1px solid var(--line);border-radius:6px;margin:6px 0">` : ""}
            <p class="hint">${(S.font.files || []).map(esc).join(" · ")}</p>` : '<p class="hint">No company font: the bundled font is used.</p>'}
          <div class="row"><button type="button" class="btn${S.font && S.font.family ? "" : " primary"}" id="fontUp">${S.font && S.font.family ? "Add font files…" : "Upload font…"}</button>${S.font && S.font.family ? '<button type="button" class="btn danger" id="fontDel">Remove</button>' : ""}</div></div></div>
        <div class="card"><div class="card-head"><span class="card-title">Company and colours</span></div><div class="form">
          <label class="field"><span>Company name ${helpBtn("Shown on the start screen, the PDF cover and the page footers of the reports.")}</span><input type="text" id="coName" value="${esc(t.company || "")}"></label>
          ${Object.entries(COLOR_LABELS).map(([k, [lab, help]]) => `<label class="field"><span>${lab} ${helpBtn(help)}</span>
            <span class="color-in"><input type="color" data-col="${k}" value="${esc(c[k])}" aria-label="${lab} colour"><input type="text" data-colt="${k}" value="${esc(c[k])}" class="mono" style="width:96px" aria-label="${lab} hex code"></span></label>`).join("")}
          <fieldset><legend>Plot series ${helpBtn("Colours of the curves of every plot, in this order: first case, second case… Keep them distinguishable from each other and readable on white.")}</legend>
            <div class="palette-grid">${series.map((v, i) => `<label><input type="color" data-ser="${i}" value="${esc(v)}" aria-label="Series ${i + 1}"><span class="mono">${i + 1}</span></label>`).join("")}</div></fieldset>
          <div class="swatches"><span class="sw-ok" title="Pass">Pass</span><span class="sw-bad" title="Fail">Fail</span><span class="muted" style="border:0">fixed, readable with any theme</span></div>
          <div class="row"><button type="button" class="btn primary" id="thSave">Save</button><button type="button" class="btn" id="thReset">Default colours</button></div></div></div>
      </div>
      <div class="card"><div class="card-head"><span class="card-title">Share the theme</span></div><div class="card-body">
        <div class="row"><button type="button" class="btn" id="thExport">Export theme…</button><button type="button" class="btn" id="thImport">Import theme…</button></div>
        <p class="hint">A small YAML file with the company name, colours, series palette and logo size, to set up another computer the same way. The logo is uploaded separately.</p></div></div>
      <div class="card"><div class="card-head"><span class="card-title">Cable library</span><span class="muted">Types of the power cables of the vehicle (REQ-VEH-030); your own types are kept on this computer</span><span class="grow"></span>
        <button type="button" class="btn small" id="cabAdd">Add type</button><button type="button" class="btn small primary" id="cabSave">Save</button></div>
        <div class="table-wrap" id="cabLib"></div>
        <p class="hint">R' at 20 °C; C' only for shielded cables (conductor to shield, from the data sheet); L' empty uses the average of the project. The example types are generic: add your own (a type with the name of an example replaces it).</p></div>`;
    cabLibDraw();
    $("cabAdd").onclick = () => { S.ui.cabOwn.push({ name: "", section_mm2: "", material: "Cu", U_rated: "", shielded: false, R20_ohm_per_km: "" }); cabLibDraw(); };
    $("cabSave").onclick = async () => {
      const r = await busy("Saving…", () => api("/api/cables/save", { types: S.ui.cabOwn.filter((t) => String(t.name).trim()) }));
      if (r) { S.lib.cables = r.cables; S.ui.cabOwn = null; cabLibDraw(); toast("Cable library saved"); }
    };
    const sync = (k, v) => {
      el.querySelector(`[data-col="${k}"]`).value = v;
      el.querySelector(`[data-colt="${k}"]`).value = v;
      document.documentElement.style.setProperty("--" + k, v);
    };
    el.querySelectorAll("[data-col]").forEach((i) => i.oninput = () => sync(i.dataset.col, i.value.toUpperCase()));
    el.querySelectorAll("[data-colt]").forEach((i) => i.onchange = () => { if (/^#[0-9a-f]{6}$/i.test(i.value)) sync(i.dataset.colt, i.value.toUpperCase()); else toast("Use a #RRGGBB colour", true); });
    const after = async (r) => { if (!r) return; await loadSettings(); renderHeader(); refresh(); toast("Theme saved"); };
    $("thSave").onclick = async () => {
      const colors = Object.fromEntries(Object.keys(COLOR_LABELS).map((k) => [k, el.querySelector(`[data-colt="${k}"]`).value]));
      const series = [...el.querySelectorAll("[data-ser]")].map((i) => i.value.toUpperCase());
      after(await busy("Saving…", () => api("/api/settings/save", { company: $("coName").value, colors, series, logo_size: $("logoSize").value })));
    };
    $("logoSize").onchange = async () => after(await busy("Saving…", () => api("/api/settings/save", { logo_size: $("logoSize").value })));
    $("thReset").onclick = async () => after(await busy("Saving…", () => api("/api/settings/reset", { logo: false, colors: true })));
    // PNG files are read as data URLs (base64), SVG files as text.
    $("userName").onchange = async (ev) => {
      const r = await busy("Saving…", () => api("/api/settings/user", { name: ev.target.value }));
      if (r) { S.userName = r.user_name || ""; toast(S.userName ? `The history of the projects will say «${S.userName}»` : `The history of the projects will say «${S.computerUser}» (the user of this computer)`, "ok"); }
    };
    $("devMods").onchange = (ev) => { try { localStorage.setItem("simtool.devModules", ev.target.checked ? "on" : "off"); } catch (_) {} renderHeader(); toast(ev.target.checked ? "Modules in development shown (preview)" : "Modules in development hidden"); };
    const welAfter = async (r) => { if (r) { S.welcome = r.welcome || []; S.logoV = Date.now(); refresh(); } };
    $("welUp").onclick = () => {
      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = ".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp";
      inp.multiple = true;
      inp.onchange = async () => {
        let r = null;
        for (const file of inp.files) {
          const data = await readFile(file, true);
          r = await busy("Saving image…", () => api("/api/settings/welcome", { action: "add", data, name: file.name })) || r;
        }
        welAfter(r);
      };
      inp.click();
    };
    el.querySelectorAll("[data-wdel]").forEach((b) => b.onclick = async () => welAfter(await api("/api/settings/welcome", { action: "remove", name: b.dataset.wdel })));
    el.querySelectorAll("[data-wmove]").forEach((b) => b.onclick = async () => {
      const [i, d] = b.dataset.wmove.split(":").map(Number), o = S.welcome.slice();
      [o[i], o[i + d]] = [o[i + d], o[i]];
      welAfter(await api("/api/settings/welcome", { action: "order", order: o }));
    });
    const fontAfter = async (r) => { if (r) { S.font = r.font || {}; refresh(); toast(S.font.family ? `Reports and plots use ${S.font.family}` : "Reports and plots use the bundled font", "ok"); } };
    $("fontUp").onclick = () => {
      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = ".ttf,.otf,font/ttf,font/otf";
      inp.multiple = true;
      inp.onchange = async () => {
        let r = null;
        for (const file of inp.files) {
          const data = await readFile(file, true);
          r = await busy(`Saving ${file.name}…`, () => api("/api/settings/font", { action: "add", data, name: file.name })) || r;
        }
        fontAfter(r);
      };
      inp.click();
    };
    if ($("fontDel")) $("fontDel").onclick = async () => fontAfter(await busy("Removing…", () => api("/api/settings/font", { action: "remove" })));
    $("logoUp").onclick = async () => {
      const inp = document.createElement("input");
      inp.type = "file";
      inp.accept = ".png,.svg,image/png,image/svg+xml";
      inp.onchange = async () => {
        const file = inp.files[0];
        if (!file) return;
        if (/\.svg$/i.test(file.name) || file.type === "image/svg+xml") {
          const text = await readFile(file, false);
          let png;
          try { png = await svgToPng(text); } catch (e) { toast(e.message, true); return; }
          after(await busy("Saving logo…", () => api("/api/settings/logo", { png, svg: text })));
        } else {
          const png = await readFile(file, true);
          after(await busy("Saving logo…", () => api("/api/settings/logo", { png })));
        }
      };
      inp.click();
    };
    if ($("logoDel")) $("logoDel").onclick = async () => after(await busy("Removing…", () => api("/api/settings/reset", { logo: true, colors: false })));
    $("thExport").onclick = async () => { const b = await busy("Exporting…", () => api("/api/settings/export")); if (b) download(b, "simtool_theme.yaml"); };
    $("thImport").onclick = async () => {
      const f = await pickFile(".yaml,.yml", false);
      if (f) after(await busy("Importing…", () => api("/api/settings/import", { text: f.data })));
    };
  },
});

/* ================================================================== about */
page("about", { render(el) {
  const i = S.info, t = S.theme;
  el.innerHTML = pageHead(`${t.product_name} v${i.version}`, esc(t.tagline || "") + (t.company ? " · " + esc(t.company) : "")) + `
    <div class="grid-2"><div class="card"><div class="card-head"><span class="card-title">Modules</span></div><div class="card-body">
      ${i.modules.map((m) => `<div class="kv"><span>${esc(m.name)}</span>${m.status === "available" ? '<span class="tag ok">Available</span>' : `<span class="hold">${esc(m.status)}</span>`}</div>`).join("")}
      <div class="kv"><span>Project file format</span><b>${i.format_version}</b></div>
      <p class="hint">Projects saved with earlier versions are converted automatically when they are opened.</p></div></div>
    <div class="card"><div class="card-head"><span class="card-title">Fonts</span></div><div class="card-body"><p class="hint">
      Plus Jakarta Sans and JetBrains Mono, under the SIL Open Font License, bundled with the application.</p></div></div></div>`;
} });
