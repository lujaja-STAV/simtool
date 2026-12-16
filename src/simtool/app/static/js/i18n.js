"use strict";
// Language of the interface and of the plots (REQ-GEN-089). Every text of the interface is written in English in the
// code; this file translates what the page shows, as it is shown: text nodes and the readable attributes (title,
// placeholder, aria-label, alt) of everything added to the page, through the catalogue of the language (the same
// files and rules as simtool/i18n in Python). Inside a plot (.iplot-area, and the SVG/PNG exported from it) the
// catalogue of the language of the reports and plots is used. A text missing from a catalogue stays in English.
// Elements marked data-notr (and inputs, text areas, code) are never translated.

const I18N = { ui: "en", reports: "same", plots: "en", langs: { en: "English", es: "Español", va: "Valencià" }, cat: null, pcat: null, busy: false };
const I18N_ATTRS = ["title", "placeholder", "aria-label", "alt"];
const I18N_SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "INPUT", "CODE", "PRE", "KBD"]);

function i18nCompile(obj) {
  if (!obj || !Object.keys(obj).length) return null;
  const exact = new Map(), tpl = [];
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  for (const [k0, v] of Object.entries(obj)) {
    if (typeof v !== "string" || !v) continue;
    const k = i18nNorm(k0);
    if (k.includes("{}")) {
      const parts = k.split("{}");
      const lit = parts.reduce((a, b) => (b.length > a.length ? b : a), "");
      const rx = new RegExp("^" + parts.map(esc).join("(.+?)") + "$", "s");
      tpl.push({ n: k.length - 2 * (parts.length - 1), lit, rx, v, adj: k.includes("{}{}") });
    } else exact.set(k, v);
  }
  tpl.sort((a, b) => b.n - a.n);
  return { exact, tpl, cache: new Map() };
}

function i18nNorm(s) { return String(s).replace(/\s+/g, " ").trim(); }

/** The first template that fits; `dotted` tries only those whose text holds «·» (else «a · b» is split first). */
function i18nTpl(cat, core, depth, dotted) {
  if (dotted && !core.includes("·")) return undefined;
  for (const t of cat.tpl) {
    if (t.lit.includes("·") !== dotted || (dotted && t.adj) || (t.lit && !core.includes(t.lit))) continue;
    const m = t.rx.exec(core);
    if (!m) continue;
    const g = m.slice(1).map((x) => i18nT(cat, x, depth + 1));
    let i = 0;
    return t.v.replace(/\{(\d*)\}/g, (_, n) => (n === "" ? (g[i++] ?? "") : (g[+n] ?? "")));
  }
  return undefined;
}

function i18nT(cat, s, depth = 0) {
  if (!cat || typeof s !== "string" || !/[A-Za-z]{2}/.test(s)) return s;
  const hit = cat.cache.get(s);
  if (hit !== undefined) return hit;
  let out = s;
  if (s.includes("\n") && s.trim().includes("\n")) out = s.split("\n").map((l) => i18nT(cat, l, depth)).join("\n");
  else {
    const core = i18nNorm(s);
    let v = cat.exact.get(core);
    if (v === undefined && depth < 4) v = i18nTpl(cat, core, depth, true);
    if (v === undefined && core.includes(" · ")) v = core.split(" · ").map((p) => i18nT(cat, p, depth)).join(" · ");
    if (v === undefined && depth < 4) v = i18nTpl(cat, core, depth, false);
    if (v !== undefined) {
      const lead = s.match(/^\s*/)[0], trail = s.match(/\s*$/)[0];
      out = lead + v + trail;
    }
  }
  if (cat.cache.size < 50000) cat.cache.set(s, out);
  return out;
}

/** A text of the interface in its language (for texts that never reach the page: dialogs, canvas, files). */
function tr(s) { return i18nT(I18N.cat, s); }
/** A text of a plot in the language of the reports and plots. */
function trPlot(s) { return i18nT(I18N.pcat, s); }

function i18nCatFor(node) {
  const el = node.nodeType === 1 ? node : node.parentElement;
  return el && el.closest && el.closest(".iplot-area, [data-i18n=plot]") ? I18N.pcat : I18N.cat;
}

function i18nText(n) {
  const p = n.parentElement;
  if (!p || I18N_SKIP.has(p.tagName) || p.isContentEditable || p.closest("[data-notr]")) return;
  const cat = i18nCatFor(n);
  if (!cat) return;
  const src = n.__en !== undefined && n.nodeValue === n.__tr ? n.__en : n.nodeValue;
  const t = i18nT(cat, src);
  if (t !== n.nodeValue) { n.__en = src; n.__tr = t; n.nodeValue = t; }
}

function i18nAttrs(el) {
  if (el.closest("[data-notr]")) return;
  const cat = i18nCatFor(el);
  if (!cat) return;
  for (const a of I18N_ATTRS) {
    const v = el.getAttribute(a);
    if (!v) continue;
    const o = el.__enA || (el.__enA = {});
    const src = o[a] !== undefined && v === o["_" + a] ? o[a] : v;
    const t = i18nT(cat, src);
    if (t !== v) { o[a] = src; o["_" + a] = t; el.setAttribute(a, t); }
  }
}

function i18nApply(root) {
  if (!root || (!I18N.cat && !I18N.pcat)) return;
  I18N.busy = true;
  try {
    if (root.nodeType === 3) { i18nText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
      if (I18N_SKIP.has(root.tagName) && root.tagName !== "INPUT") return;
      i18nAttrs(root);
    }
    const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let n;
    while ((n = w.nextNode())) {
      if (n.nodeType === 3) i18nText(n);
      else i18nAttrs(n);
    }
  } finally { I18N.busy = false; }
}

/** Puts back the English of everything translated on the page (before changing the language). */
function i18nRestore(root = document.body) {
  const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
  let n;
  while ((n = w.nextNode())) {
    if (n.nodeType === 3) { if (n.__en !== undefined && n.nodeValue === n.__tr) n.nodeValue = n.__en; delete n.__en; delete n.__tr; }
    else if (n.__enA) { for (const a of I18N_ATTRS) if (n.__enA[a] !== undefined && n.getAttribute(a) === n.__enA["_" + a]) n.setAttribute(a, n.__enA[a]); delete n.__enA; }
  }
}

function i18nObserve() {
  if (I18N.obs) return;
  I18N.obs = new MutationObserver((list) => {
    if (I18N.busy || (!I18N.cat && !I18N.pcat)) return;
    for (const m of list) {
      if (m.type === "childList") m.addedNodes.forEach((x) => i18nApply(x));
      else if (m.type === "characterData") i18nApply(m.target);
      else if (m.type === "attributes") i18nAttrs(m.target);
    }
  });
  I18N.obs.observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: I18N_ATTRS });
}

function i18nLoad() {
  try {
    const x = new XMLHttpRequest();
    x.open("GET", "/api/i18n", false);            // before the first page is drawn
    x.send();
    if (x.status !== 200) return;
    const d = JSON.parse(x.responseText);
    Object.assign(I18N, { ui: d.ui, reports: d.reports, plots: d.plots, langs: d.langs || I18N.langs });
    I18N.cat = i18nCompile(d.ui_catalog);
    I18N.pcat = d.plots === d.ui ? I18N.cat : i18nCompile(d.plot_catalog);
    document.documentElement.lang = I18N.ui === "va" ? "ca-valencia" : I18N.ui;
  } catch (_) { /* English */ }
}

/** Changes the languages at once (REQ-GEN-089 (2)): the page goes back to English, then is translated again. */
async function i18nSet(ui, reports) {
  const r = await api("/api/settings/language", { ui, reports });
  if (!r) return;
  i18nRestore();
  i18nLoad();
  if (typeof renderMenubar === "function") renderMenubar();
  i18nApply(document.body);
  if (typeof S !== "undefined" && S.cache) for (const c of Object.values(S.cache)) c.stale = true;
  if (typeof renderHeader === "function") renderHeader();
  if (typeof refresh === "function") refresh();
}

// Texts that never reach the page through the DOM.
(() => {
  const c = window.confirm.bind(window), a = window.alert.bind(window), p = window.prompt.bind(window);
  window.confirm = (m) => c(tr(String(m ?? "")));
  window.alert = (m) => a(tr(String(m ?? "")));
  window.prompt = (m, d) => p(tr(String(m ?? "")), d);
})();

/** An SVG text (a plot exported as SVG or PNG) in the language of the plots. */
function i18nSvg(svg) {
  if (!I18N.pcat || typeof svg !== "string") return svg;
  try {
    const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
    if (doc.querySelector("parsererror")) return svg;
    const w = doc.createTreeWalker(doc.documentElement, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) { const t = trPlot(n.nodeValue); if (t !== n.nodeValue) n.nodeValue = t; }
    return new XMLSerializer().serializeToString(doc);
  } catch (_) { return svg; }
}

i18nLoad();
document.addEventListener("DOMContentLoaded", () => {
  if (typeof iplotSvg === "function") {
    const orig = iplotSvg;
    window.iplotSvg = iplotSvg = (...a) => i18nSvg(orig(...a));   // eslint-disable-line no-global-assign
  }
  i18nApply(document.body);
  i18nObserve();
});
