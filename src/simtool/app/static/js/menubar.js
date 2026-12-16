/* Classic menu bar at the top left (REQ-GEN-058): File, Edit, View, Run and Help, like the desktop applications the
   users know. The items are built when a menu opens, so they always show the current state (undo labels, recent
   projects, what can be run). Keyboard: Alt+F/E/V/R/H opens a menu, arrows move, Enter runs, Escape closes. */
"use strict";

const MB = { open: null, recent: [] };
// [id, label, access key] per language of the interface (REQ-GEN-089 (5): no two menus with the same key).
const MB_MENUS_BY_LANG = {
  en: [["file", "File", "f"], ["edit", "Edit", "e"], ["view", "View", "v"], ["run", "Run", "r"], ["help", "Help", "h"]],
  es: [["file", "Archivo", "a"], ["edit", "Editar", "e"], ["view", "Ver", "v"], ["run", "Ejecutar", "j"], ["help", "Ayuda", "y"]],
  va: [["file", "Fitxer", "f"], ["edit", "Edita", "e"], ["view", "Visualitza", "v"], ["run", "Executa", "x"], ["help", "Ajuda", "j"]],
};
let MB_MENUS = MB_MENUS_BY_LANG.en;
function mbMenus() { MB_MENUS = MB_MENUS_BY_LANG[(typeof I18N !== "undefined" && I18N.ui) || "en"] || MB_MENUS_BY_LANG.en; return MB_MENUS; }

const mbItem = (label, run, opts = {}) => ({ label, run, ...opts });
const MB_SEP = { sep: true };

function mbRunButton() { return RUN_BUTTONS.map((id) => $(id)).find((x) => x && !x.disabled) || null; }

function mbItems(name) {
  const P = !!S.project;
  if (name === "file") {
    const rec = MB.recent.slice(0, 5).map((x, i) => mbItem(`${i + 1}  ${x.name}`, () => mbOpenRecent(x.file), { hint: x.summary || "" }));
    return [
      mbItem("New project", () => newProject()),
      mbItem("Open…", () => openFile(), { key: "Ctrl O" }),
      mbItem("Open example project", () => openExample()),
      ...(rec.length ? [MB_SEP, { header: "Recent projects" }, ...rec] : []),
      MB_SEP,
      mbItem("Save", () => saveProject(), { key: "Ctrl S", disabled: !P }),
      mbItem("Save as…", () => saveProject(true), { key: "Ctrl Shift S", disabled: !P }),
      MB_SEP,
      mbItem("Project history…", () => historyOpen(), { hint: "who changed what and when", disabled: !P }),
      MB_SEP,
      mbItem("Close project", () => closeProject(), { disabled: !P }),
    ];
  }
  if (name === "edit") {
    const u = HIST.past[HIST.past.length - 1], r = HIST.future[HIST.future.length - 1];
    return [
      mbItem(u ? `Undo ${u.label}` : "Undo", () => undo(), { key: "Ctrl Z", disabled: !P || !u }),
      mbItem(r ? `Redo ${r.label}` : "Redo", () => redo(), { key: "Ctrl Y", disabled: !P || !r }),
      MB_SEP,
      mbItem("Find…", () => paletteOpen(), { key: "Ctrl K", disabled: !P }),
      MB_SEP,
      mbItem("Preferences…", () => go("settings"), { hint: "company theme, logo, start screen", disabled: !P }),
    ];
  }
  if (name === "view") {
    const g = typeof GUIDES !== "undefined" && GUIDES[S.route];
    return [
      mbItem("Start screen", () => go("home"), { disabled: !P, on: S.route === "home" }),
      MB_SEP,
      ...MODULES.filter((m) => !m.hidden && moduleOpen(m)).map((m) =>
        mbItem(m.long, () => go(m.pages[0][0]), { disabled: !P, on: moduleOf(S.route) === m })),
      MB_SEP,
      mbItem("Team chat", () => chatToggle(), { key: "Ctrl M", on: CHAT.open, hint: "bugs, improvements and new functionality, shared with the team" }),
      mbItem("Split view", () => splitToggle(), { key: "Ctrl \\", disabled: !P, on: splitPrefs().open, hint: "the vehicle, the results or the static requirements next to any page" }),
      mbItem(g && guideOpen() ? "Hide the guide" : "Show the guide", () => { setGuide(!guideOpen()); renderGuide(); renderHeader(); }, { disabled: !P || !g }),
      MB_SEP,
      { header: "Theme" },
      mbItem("Light", () => setViewTheme("light"), { on: viewPrefs().theme === "light" }),
      mbItem("Dark", () => setViewTheme("dark"), { on: viewPrefs().theme === "dark" }),
      mbItem("As Windows", () => setViewTheme("system"), { on: viewPrefs().theme === "system", hint: "follows the system setting" }),
      MB_SEP,
      { header: `Zoom · ${Math.round((viewPrefs().zoom || 1) * 100)} %` },
      mbItem("Zoom in", () => zoomStep(1), { key: "Ctrl +", disabled: (viewPrefs().zoom || 1) >= 2 }),
      mbItem("Zoom out", () => zoomStep(-1), { key: "Ctrl −", disabled: (viewPrefs().zoom || 1) <= 0.8 }),
      mbItem("Actual size", () => zoomStep(0), { key: "Ctrl 0", disabled: (viewPrefs().zoom || 1) === 1 }),
    ];
  }
  if (name === "run") {
    const b = mbRunButton();
    const perf = MODULES.find((m) => m.id === "perf");
    return [
      mbItem(b ? b.textContent.trim() : "Run this page", () => b && b.click(), { key: "Ctrl Enter", disabled: !P || !b }),
      MB_SEP,
      mbItem("Evaluate static requirements", async () => { go("perf.static"); await perfStaticEval(true); }, { disabled: !P || !moduleOpen(perf) }),
      mbItem("Run all simulation cases", async () => { if (await perfRun()) go("perf.results"); },
        { disabled: !P || !moduleOpen(perf) || !(S.project.performance.cases || []).length, hint: "only the cases that changed" }),
      mbItem("Run all cases again", async () => { if (await perfRun(undefined, true)) go("perf.results"); },
        { disabled: !P || !moduleOpen(perf) || !(S.project.performance.cases || []).length, hint: "every case, even the unchanged ones" }),
      MB_SEP,
      mbItem("Preview the simulation report", () => perfPreviewReport(), { disabled: !P || !moduleOpen(perf) || !(S.project.performance.cases || []).length }),
      mbItem("Summary in PowerPoint…", () => perfPowerPoint(), { disabled: !P || !moduleOpen(perf) || !(S.project.performance.cases || []).length }),
      mbItem("Compare cases…", () => { go("perf.results"); perfCompareOpen(); }, { disabled: !P || !moduleOpen(perf) || (S.project.performance.cases || []).length < 2 }),
    ];
  }
  if (name === "help") {
    const g = typeof GUIDES !== "undefined" && GUIDES[S.route];
    return [
      mbItem("Guide of this page", () => { setGuide(true); renderGuide(); renderHeader(); }, { disabled: !P || !g }),
      mbItem("Keyboard shortcuts", () => shortcutsShow(), { key: "?" }),
      mbItem("Welcome tour", () => tourStart(), { hint: "five steps on the example project" }),
      MB_SEP,
      mbItem("Connect to Claude…", () => claudeDialog(), { disabled: typeof claudeDialog !== "function" || !S.claude }),
      MB_SEP,
      mbItem(`About ${(S.theme && S.theme.product_name) || "simtool"}`, () => go("about"), { disabled: !P }),
    ];
  }
  return [];
}

async function mbOpenRecent(file) {
  if (!confirmDiscard()) return;
  const o = await busy("Opening…", () => api("/api/recent/open", { file }));
  if (o) { setProject(o.project, o.filename, o.path); showNotes(o.notes, o.path ? `Opened ${o.path}` : ""); }
}

function renderMenubar() {
  const bar = $("menubar");
  if (!bar || !S.info) return;
  const prod = (S.theme && S.theme.product_name) || "simtool";
  bar.innerHTML = `<span class="mb-mark" aria-hidden="true">${ICON_MARK}</span>
    <div class="mb-menus" role="menubar" aria-label="Main menu">${mbMenus().map(([id, label, k]) => {
      const i = Math.max(0, label.toLowerCase().indexOf(k));
      return `<div class="mb-wrap" data-notr><button type="button" class="mb-btn" role="menuitem" aria-haspopup="menu" aria-expanded="false" data-mb="${id}" title="${esc(label)} (Alt+${k.toUpperCase()})">${esc(label.slice(0, i))}<u>${esc(label[i])}</u>${esc(label.slice(i + 1))}</button></div>`;
    }).join("")}</div>
    <span class="grow"></span>
    <button type="button" class="mb-search" data-act="palette" ${S.project ? "" : "disabled"} title="Find a page, an object or an action (Ctrl+K)">
      <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/></svg>
      <span>Search pages, components, cases…</span><kbd>Ctrl K</kbd></button>
    <span class="grow"></span>
    <span class="mb-prod">${esc(prod)} <span class="mono">${esc(S.info.version)}</span></span>`;
  if (MB.open) mbOpen(MB.open, false);
}

function mbClose() {
  const bar = $("menubar");
  if (!bar) return;
  bar.querySelectorAll(".mb-pop").forEach((p) => p.remove());
  bar.querySelectorAll(".mb-btn").forEach((b) => { b.classList.remove("on"); b.setAttribute("aria-expanded", "false"); });
  MB.open = null;
}

function mbOpen(name, focusFirst = true) {
  const bar = $("menubar");
  const btn = bar && bar.querySelector(`[data-mb="${name}"]`);
  if (!btn) return;
  mbClose();
  MB.open = name;
  btn.classList.add("on");
  btn.setAttribute("aria-expanded", "true");
  const items = mbItems(name);
  const pop = document.createElement("div");
  pop.className = "mb-pop";
  pop.setAttribute("role", "menu");
  pop.innerHTML = items.map((it, i) => it.sep ? '<hr role="separator">' : it.header ? `<div class="mb-head">${esc(it.header)}</div>`
    : `<button type="button" role="menuitem" data-mbi="${i}" ${it.disabled ? "disabled" : ""} class="${it.on ? "on" : ""}" ${it.hint ? `title="${esc(it.hint)}"` : ""}>
        <span class="mb-check" aria-hidden="true">${it.on ? "●" : ""}</span><span class="mb-label">${esc(it.label)}</span>${it.key ? `<kbd>${esc(it.key)}</kbd>` : ""}</button>`).join("");
  btn.parentElement.appendChild(pop);
  pop.querySelectorAll("[data-mbi]").forEach((b) => b.addEventListener("click", (ev) => {
    ev.stopPropagation();
    const it = items[Number(b.dataset.mbi)];
    mbClose();
    if (it && !it.disabled) it.run();
  }));
  if (focusFirst) { const f = pop.querySelector("button:not(:disabled)"); if (f) f.focus(); }
  if (name === "file") {                                   // recent projects arrive after the menu is drawn
    api("/api/recent").then((r) => {
      const before = MB.recent.map((x) => x.file).join("|");
      MB.recent = r.recent || [];
      if (MB.open === "file" && MB.recent.map((x) => x.file).join("|") !== before) mbOpen("file", focusFirst);
    }).catch(() => {});
  }
}

function mbMove(dir) {                                       // left / right: the next menu
  const ids = MB_MENUS.map((m) => m[0]);
  const i = ids.indexOf(MB.open);
  mbOpen(ids[(i + dir + ids.length) % ids.length]);
}

function mbFocusStep(dir) {                                  // up / down: the next item that can be used
  const pop = document.querySelector("#menubar .mb-pop");
  if (!pop) return;
  const list = [...pop.querySelectorAll("button:not(:disabled)")];
  if (!list.length) return;
  const i = list.indexOf(document.activeElement);
  list[(i + dir + list.length) % list.length].focus();
}

function initMenubar() {
  const bar = $("menubar");
  if (!bar) return;
  bar.addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-mb]");
    if (!b) return;
    ev.stopPropagation();
    if (MB.open === b.dataset.mb) mbClose(); else mbOpen(b.dataset.mb);
  });
  bar.addEventListener("mouseover", (ev) => {                // a menu is open: hovering another one opens it
    const b = ev.target.closest("[data-mb]");
    if (b && MB.open && MB.open !== b.dataset.mb) mbOpen(b.dataset.mb, false);
  });
  document.addEventListener("click", (ev) => { if (MB.open && !ev.target.closest("#menubar")) mbClose(); });
  document.addEventListener("keydown", (ev) => { if (ev.key === "Alt") document.body.classList.add("alt-keys"); });   // underline the access keys
  document.addEventListener("keyup", (ev) => { if (ev.key === "Alt") document.body.classList.remove("alt-keys"); });
  window.addEventListener("blur", () => document.body.classList.remove("alt-keys"));
  document.addEventListener("keydown", (ev) => {
    if (ev.altKey && !ev.ctrlKey && !ev.metaKey) {
      const m = MB_MENUS.find(([, , k]) => k === ev.key.toLowerCase());
      if (m) { ev.preventDefault(); ev.stopPropagation(); mbOpen(m[0]); return; }
    }
    if (!MB.open) return;
    if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); const n = MB.open; mbClose(); const b = bar.querySelector(`[data-mb="${n}"]`); if (b) b.focus(); }
    else if (ev.key === "ArrowDown") { ev.preventDefault(); mbFocusStep(1); }
    else if (ev.key === "ArrowUp") { ev.preventDefault(); mbFocusStep(-1); }
    else if (ev.key === "ArrowRight") { ev.preventDefault(); mbMove(1); }
    else if (ev.key === "ArrowLeft") { ev.preventDefault(); mbMove(-1); }
    else if (ev.key === "Tab") mbClose();
  }, true);
}
