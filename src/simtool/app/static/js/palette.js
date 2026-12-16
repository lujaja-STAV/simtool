/* Command palette (REQ-GEN-048): Ctrl+K searches the whole application — pages, objects of the project (components,
   cases, routes, strategies, static requirements) and actions — and goes straight to what is chosen. Ordered by how
   well the text matches and by recent use; arrows and Enter choose, Esc closes. */
"use strict";

const PAL = { el: null, items: [], shown: [], i: 0 };
const PAL_RECENT = "simtool.palette.recent";

function palRecent() { try { return JSON.parse(localStorage.getItem(PAL_RECENT) || "[]"); } catch (_) { return []; } }
function palRemember(key) {
  try { localStorage.setItem(PAL_RECENT, JSON.stringify([key, ...palRecent().filter((k) => k !== key)].slice(0, 30))); } catch (_) { /* no storage */ }
}

/* Go to a page and select something on it once it is drawn. */
function palGo(route, select) {
  if (select) select();
  go(route);
}

function palItems() {
  const out = [];
  const add = (kind, label, detail, run, key) => out.push({ kind, label, detail: detail || "", run, key: key || `${kind}:${label}` });
  const P = S.project;
  // actions
  add("Action", "Save", "Ctrl+S", () => saveProject());
  add("Action", "Save as…", "Ctrl+Shift+S", () => saveProject(true));
  add("Action", "Open a project…", "Ctrl+O", () => openFile());
  add("Action", "Team chat", "bugs, improvements, new functionality · Ctrl+M", () => chatOpen());
  if (P) {
    const u = HIST.past[HIST.past.length - 1], r = HIST.future[HIST.future.length - 1];
    if (u) add("Action", "Undo", `${u.label} · Ctrl+Z`, undo, "Action:Undo");
    if (r) add("Action", "Redo", `${r.label} · Ctrl+Y`, redo, "Action:Redo");
    add("Action", "Close the project", "back to the start screen", closeProject);
    add("Action", "Project history", "who changed what and when", historyOpen);
    if (moduleOpen(MODULES.find((m) => m.id === "perf"))) {
      add("Action", "Run all cases", "Performance", async () => { go("perf.results"); await perfRun(); if (S.route === "perf.results") refresh(); });
      add("Action", "Export the PDF report of the cases", "Performance → Simulations › Report", () => go("perf.report"));
      add("Action", "Summary in PowerPoint", "Performance → Results", () => perfPowerPoint());
      add("Action", "Export the results to Excel", "Performance → Simulations › Summary", () => { go("perf.results"); setTimeout(() => $("prAll") && $("prAll").click(), 80); });
      add("Action", "Evaluate the static requirements", "Performance", () => go("perf.static"));
    }
    add("Action", "Temperatures of all cases", "Performance → Simulations › Summary", async () => { go("perf.results"); await perfTempAll(); });
    if (S.route === "arch" && S.ui.diagram && S.ui.diagram.sel && S.ui.diagram.sel.kind === "node") {
      add("Action", "Rotate 90°", "the selected component · R", () => S.ui.diagram.rotateSelection(90));
    }
    add("Action", "Arrange the power architecture", "Vehicle", () => { go("arch"); setTimeout(() => { const b = [...document.querySelectorAll("button")].find((x) => /Auto-arrange/.test(x.textContent)); if (b) b.click(); }, 80); });
  }
  add("Action", "Keyboard shortcuts", "? · Ctrl+/", shortcutsShow);
  add("Action", "Welcome tour", "Help · five steps on the example project", tourStart);
  if (P) add("Action", "Split view", "View · Ctrl+\\", () => splitToggle());
  if (P) add("Action", "Parameter sweep", "Performance → Sweeps", () => go("perf.sweep"));
  add("Action", viewDark() ? "Light theme" : "Dark theme", "View", () => setViewTheme(viewDark() ? "light" : "dark"), "Action:theme");
  add("Action", "Zoom in", "View · Ctrl +", () => zoomStep(1));
  add("Action", "Zoom out", "View · Ctrl −", () => zoomStep(-1));
  add("Action", "Settings", "company theme, logo, start screen", () => go("settings"));
  // pages
  for (const m of MODULES) {
    if (m.hidden && m.id !== "settings") continue;
    if (!moduleOpen(m)) continue;
    for (const [r, l, hidden, tab] of m.pages) if (!hidden) add("Page", tab ? `${tab} › ${l}` : l, m.name, () => go(r), `Page:${r}`);
  }
  if (!P) return out;
  // objects of the project
  const types = Object.fromEntries((S.lib.architecture || []).map((t) => [t.type, t.label]));
  for (const n of (P.architecture || {}).nodes || []) {
    add("Component", n.name || n.id, types[n.type] || n.type, () => {
      go("arch");
      setTimeout(() => { const d = S.ui.diagram; if (d && d.node(n.id)) d.select({ kind: "node", id: n.id }); }, 60);
    }, `Component:${n.id}`);
  }
  const perf = P.performance || {};
  (perf.cases || []).forEach((c, i) => add("Case", `${c.id}${c.name ? " · " + c.name : ""}`, "Performance → Simulation cases", () => palGo("perf.cases", () => { S.ui.csSel = i; }), `Case:${c.id}`));
  (perf.tracks || []).forEach((t) => add("Route", t.name || t.id, "Performance → Routes", () => palGo("perf.lines", () => { S.ui.trSel = t.id; }), `Route:${t.id}`));
  (perf.requirements || []).forEach((q) => add("Requirement", `${q.id}${q.name ? " · " + q.name : ""}`, "Performance → Static requirements", () => go("perf.static"), `Req:${q.id}`));
  ((P.vehicle || {}).energy_strategies || []).forEach((s, i) => add("Strategy", s.name, "Vehicle → Energy management", () => palGo("veh.energy", () => { S.ui.stSel = i; }), `Strategy:${s.name}`));
  return out;
}

/* How well a text matches the query: every character in order; more for consecutive ones and word starts. */
function palScore(q, text) {
  if (!q) return 1;
  const t = text.toLowerCase();
  const idx = t.indexOf(q);
  if (idx >= 0) return 100 - idx + (idx === 0 || /\W/.test(t[idx - 1]) ? 30 : 0);
  let j = 0, score = 0, run = 0;
  for (let k = 0; k < t.length && j < q.length; k++) {
    if (t[k] === q[j]) { j++; run++; score += run * 2 + (k === 0 || /\W/.test(t[k - 1]) ? 5 : 0); } else run = 0;
  }
  return j === q.length ? score : 0;
}

function palFilter(q) {
  q = q.trim().toLowerCase();
  const rec = palRecent();
  const scored = PAL.items.map((it) => {
    const s = Math.max(palScore(q, it.label), palScore(q, `${it.kind} ${it.label} ${it.detail}`) * 0.6);
    const r = rec.indexOf(it.key);
    return { it, s: s + (s > 0 && r >= 0 ? 20 - Math.min(r, 19) : 0) };
  }).filter((x) => x.s > 0);
  if (!q) scored.sort((a, b) => (rec.indexOf(a.it.key) < 0 ? 99 : rec.indexOf(a.it.key)) - (rec.indexOf(b.it.key) < 0 ? 99 : rec.indexOf(b.it.key)));
  else scored.sort((a, b) => b.s - a.s);
  PAL.shown = scored.slice(0, 40).map((x) => x.it);
  PAL.i = 0;
  palDraw();
}

function palDraw() {
  const list = PAL.el.querySelector(".pal-list");
  list.innerHTML = PAL.shown.length ? PAL.shown.map((it, k) => `<li role="option" id="pal${k}" class="${k === PAL.i ? "on" : ""}" aria-selected="${k === PAL.i}" data-pal="${k}">
      <span class="pal-kind">${esc(it.kind)}</span><span class="pal-label">${esc(it.label)}</span><span class="pal-detail">${esc(it.detail)}</span></li>`).join("")
    : '<li class="pal-empty">Nothing found</li>';
  PAL.el.querySelector("input").setAttribute("aria-activedescendant", PAL.shown.length ? `pal${PAL.i}` : "");
  const on = list.querySelector("li.on");
  if (on) on.scrollIntoView({ block: "nearest" });
}

function palChoose(k) {
  const it = PAL.shown[k];
  if (!it) return;
  palRemember(it.key);
  paletteClose();
  it.run();
}

function paletteOpen() {
  if (PAL.el) { PAL.el.querySelector("input").focus(); return; }
  PAL.items = palItems();
  const b = document.createElement("div");
  b.className = "pal-back";
  b.innerHTML = `<div class="pal" role="dialog" aria-modal="true" aria-label="Search">
    <input type="text" placeholder="Search pages, components, cases, routes, actions…" aria-label="Search" role="combobox" aria-expanded="true" aria-controls="palList" autocomplete="off" spellcheck="false">
    <ul class="pal-list" id="palList" role="listbox"></ul>
    <div class="pal-foot muted"><kbd>↑</kbd><kbd>↓</kbd> choose · <kbd>Enter</kbd> go · <kbd>Esc</kbd> close · <kbd>?</kbd> shortcuts</div></div>`;
  document.body.appendChild(b);
  PAL.el = b;
  const inp = b.querySelector("input");
  inp.addEventListener("input", () => palFilter(inp.value));
  inp.addEventListener("keydown", (ev) => {
    if (ev.key === "ArrowDown") { ev.preventDefault(); PAL.i = Math.min(PAL.i + 1, PAL.shown.length - 1); palDraw(); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); PAL.i = Math.max(PAL.i - 1, 0); palDraw(); }
    else if (ev.key === "Enter") { ev.preventDefault(); palChoose(PAL.i); }
    else if (ev.key === "Escape") { ev.preventDefault(); paletteClose(); }
  });
  b.addEventListener("mousedown", (ev) => { if (ev.target === b) paletteClose(); });
  b.querySelector(".pal-list").addEventListener("click", (ev) => { const li = ev.target.closest("[data-pal]"); if (li) palChoose(Number(li.dataset.pal)); });
  palFilter("");
  inp.focus();
}

function paletteClose() {
  if (!PAL.el) return;
  PAL.el.remove();
  PAL.el = null;
}
