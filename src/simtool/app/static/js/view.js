/* Dark mode and zoom of the interface (REQ-GEN-064). View → Theme: Light, Dark or As Windows; View → Zoom: 80–200 %
   (Ctrl+= / Ctrl+− / Ctrl+0). Kept on this computer. Loaded in <head> so that the page never flashes light first. */
"use strict";

const VIEW_KEY = "simtool.view";
const ZOOMS = [0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];

function viewPrefs() {
  try { return { theme: "light", zoom: 1, ...JSON.parse(localStorage.getItem(VIEW_KEY) || "{}") }; } catch (_) { return { theme: "light", zoom: 1 }; }
}
function viewSave(p) { try { localStorage.setItem(VIEW_KEY, JSON.stringify(p)); } catch (_) { /* no storage */ } }

const VIEW_MQ = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
function viewDark(p = viewPrefs()) { return p.theme === "dark" || (p.theme === "system" && !!(VIEW_MQ && VIEW_MQ.matches)); }

function viewApply() {
  const p = viewPrefs();
  const html = document.documentElement;
  html.dataset.theme = viewDark(p) ? "dark" : "light";
  html.style.zoom = String(p.zoom || 1);
  if (typeof S !== "undefined" && S.theme && typeof applyTheme === "function") applyTheme(S.theme);
}

function setViewTheme(theme) {
  viewSave({ ...viewPrefs(), theme });
  viewApply();
  if (typeof toast === "function") toast(theme === "dark" ? "Dark theme" : theme === "system" ? "Theme as Windows" : "Light theme");
  if (typeof renderHeader === "function") renderHeader();
}

function setZoom(z) {
  const zoom = Math.min(2, Math.max(0.8, Math.round(z * 100) / 100));
  viewSave({ ...viewPrefs(), zoom });
  viewApply();
  if (typeof toast === "function") toast(`Zoom ${Math.round(zoom * 100)} %`);
  window.dispatchEvent(new Event("resize"));             // plots and diagrams fit their new size
}
function zoomStep(dir) {
  const z = viewPrefs().zoom || 1;
  const next = dir > 0 ? ZOOMS.find((x) => x > z + 1e-6) : [...ZOOMS].reverse().find((x) => x < z - 1e-6);
  setZoom(dir === 0 ? 1 : next || z);
}

if (VIEW_MQ && VIEW_MQ.addEventListener) VIEW_MQ.addEventListener("change", () => { if (viewPrefs().theme === "system") viewApply(); });

/* Ctrl+= / Ctrl++ zoom in, Ctrl+− zoom out, Ctrl+0 actual size (instead of the zoom of the browser). */
document.addEventListener("keydown", (ev) => {
  if (!(ev.ctrlKey || ev.metaKey) || ev.altKey) return;
  if (ev.key === "=" || ev.key === "+") { ev.preventDefault(); zoomStep(1); }
  else if (ev.key === "-" || ev.key === "_") { ev.preventDefault(); zoomStep(-1); }
  else if (ev.key === "0") { ev.preventDefault(); zoomStep(0); }
}, true);
/* Ctrl + mouse wheel: the same steps. */
window.addEventListener("wheel", (ev) => { if (ev.ctrlKey) { ev.preventDefault(); zoomStep(ev.deltaY < 0 ? 1 : -1); } }, { passive: false });

viewApply();
