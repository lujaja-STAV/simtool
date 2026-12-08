/* Welcome tour (REQ-GEN-067): five steps on the example project, each one highlighting the part of the screen it
   explains. Offered on the welcome screen until it has been taken once on this computer; Help → «Welcome tour». */
"use strict";

const TOUR_KEY = "simtool.tour";
const TOUR = { i: 0, on: false };
const TOUR_STEPS = [
  { route: "home", sel: "#menubar", title: "The menu bar and the start screen",
    text: "File opens, saves and lists the recent projects; Edit undoes; View changes the theme, the zoom and opens the split view; Run starts the calculations. The start screen below shows the project and its modules, with a coloured dot for the state of their calculations." },
  { route: "arch", sel: ".diagram-wrap, #diagram, .arch-canvas, #page", title: "The vehicle and its power architecture",
    text: "The vehicle is defined once and used everywhere: its cars and axles (Layout), the components from the pantograph to the wheels (here), the masses and the modes. «Quick build» draws a typical architecture in one step; select a component and press «Edit» to enter its data." },
  { route: "perf.cases", sel: "#csRun", title: "The simulation cases",
    text: "Each case is one run on a route: load, mode, driving, line voltage… «Run all cases» (or Ctrl+Enter) simulates them; running again only repeats the cases whose data changed." },
  { route: "perf.results", sel: ".page-head .row", title: "Results, report and PowerPoint",
    text: "Results shows every case and the plots of the one you choose. From here: the PDF report (preview it as a draft first, then issue a revision after an automatic check), the Excel exports, a PowerPoint summary and «Compare…» for cases or revisions." },
  { route: "perf.results", sel: ".mb-search", title: "Tools for every day",
    text: "Ctrl+K finds any page, component or case. Ctrl+Z undoes. Fields are checked as you type and the status bar counts the values to check. File → «Project history» shows who changed what. «? Guide» explains every page. Enjoy simtool!" },
];

function tourOffered() { try { return localStorage.getItem(TOUR_KEY) !== "done"; } catch (_) { return false; } }
function tourDone() { try { localStorage.setItem(TOUR_KEY, "done"); } catch (_) { /* no storage */ } }

async function tourStart() {
  if (typeof mbClose === "function") mbClose();
  if (!confirmDiscard()) return;
  const r = await busy("Opening the example project…", () => api("/api/example", { file: "example_project.yaml" }));
  if (!r) return;
  setProject(r.project, r.filename);
  TOUR.i = 0; TOUR.on = true;
  tourShow();
}

function tourEnd() {
  TOUR.on = false;
  tourDone();
  const o = $("tourLayer"); if (o) o.remove();
  window.removeEventListener("resize", tourPlace);
}

function tourTarget(st) {
  for (const s of st.sel.split(",").map((x) => x.trim())) {
    const el = document.querySelector(s);
    if (el && el.getBoundingClientRect().width > 0) return el;
  }
  return null;
}

function tourShow() {
  const st = TOUR_STEPS[TOUR.i];
  if (S.route !== st.route) go(st.route);
  let layer = $("tourLayer");
  if (!layer) {
    layer = document.createElement("div");
    layer.id = "tourLayer";
    layer.className = "tour-layer";
    layer.innerHTML = '<div class="tour-hole"></div><div class="tour-card" role="dialog" aria-modal="true" aria-labelledby="tourTitle"></div>';
    document.body.appendChild(layer);
    layer.addEventListener("click", (ev) => {
      const b = ev.target.closest("[data-tour]");
      if (!b) return;
      const a = b.dataset.tour;
      if (a === "skip" || (a === "next" && TOUR.i === TOUR_STEPS.length - 1)) { tourEnd(); return; }
      TOUR.i += a === "next" ? 1 : -1;
      tourShow();
    });
    layer.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") tourEnd();
      if (ev.key === "ArrowRight") layer.querySelector('[data-tour="next"]').click();
      if (ev.key === "ArrowLeft" && TOUR.i > 0) layer.querySelector('[data-tour="back"]').click();
    });
    window.addEventListener("resize", tourPlace);
  }
  const card = layer.querySelector(".tour-card");
  card.innerHTML = `<div class="tour-step">Step ${TOUR.i + 1} of ${TOUR_STEPS.length}</div><h2 id="tourTitle">${esc(st.title)}</h2><p>${esc(st.text)}</p>
    <div class="tour-dots">${TOUR_STEPS.map((_, k) => `<i class="${k === TOUR.i ? "on" : ""}"></i>`).join("")}</div>
    <div class="row end"><button type="button" class="btn ghost" data-tour="skip">Skip the tour</button><span class="grow"></span>
      ${TOUR.i ? '<button type="button" class="btn" data-tour="back">Back</button>' : ""}<button type="button" class="btn primary" data-tour="next">${TOUR.i === TOUR_STEPS.length - 1 ? "Finish" : "Next"}</button></div>`;
  setTimeout(() => { tourPlace(); const n = card.querySelector('[data-tour="next"]'); if (n) n.focus(); }, 260);
}

function tourPlace() {
  const layer = $("tourLayer");
  if (!layer || !TOUR.on) return;
  const st = TOUR_STEPS[TOUR.i];
  const el = tourTarget(st);
  const hole = layer.querySelector(".tour-hole"), card = layer.querySelector(".tour-card");
  const pad = 6;
  let r = el ? el.getBoundingClientRect() : { left: window.innerWidth / 2, top: window.innerHeight / 2, width: 0, height: 0 };
  if (el && r.height > window.innerHeight * 0.7) r = { left: r.left, top: r.top, width: r.width, height: window.innerHeight * 0.7 - r.top + 40 };
  Object.assign(hole.style, { left: r.left - pad + "px", top: r.top - pad + "px", width: r.width + 2 * pad + "px", height: r.height + 2 * pad + "px" });
  const cw = card.offsetWidth, ch = card.offsetHeight;
  let x = r.left, y = r.top + r.height + pad + 14;
  if (y + ch > window.innerHeight - 12) y = Math.max(12, r.top - pad - 14 - ch);
  if (y < 12 || (r.height > window.innerHeight * 0.5)) { y = Math.max(12, Math.min(window.innerHeight - ch - 12, r.top + 40)); x = r.left + r.width - cw - 30; }
  x = Math.max(12, Math.min(window.innerWidth - cw - 12, x));
  Object.assign(card.style, { left: x + "px", top: y + "px" });
}
