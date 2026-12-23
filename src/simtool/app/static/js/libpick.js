/* Model library picker (REQ-VEH-102): the field «From the library of this computer» of the traction battery and the
   traction motor forms. A closed box shows the chosen model; it opens a panel with a search box, filter chips
   (batteries: packs / cells), the models in foldable sections per supplier (packs and cells apart), natural order, key
   figures and a built-in / own tag. ↑ ↓ move, Enter chooses, Esc closes. */

const LP_FOLD = {};                                  // «family|supplier» → folded (kept during the session)
const LP_NAT = (a, b) => String(a).localeCompare(String(b), undefined, { numeric: true, sensitivity: "base" });
const LP_KIND = { pack: "Packs", cell: "Cells" };

/** Key figures of a library entry, as one line. */
function lpFigures(fam, x) {
  const f = x.figures || {};
  if (fam === "battery") {
    if (x.kind === "pack") return [f.U_nom_V != null ? `${fmt(f.U_nom_V, 0)} V` : "", f.E_kWh != null ? `${fmt(f.E_kWh, 1)} kWh` : "",
      f.c_peak_30s ? `${fmt(f.c_peak_30s, 0)}C` : ""].filter(Boolean).join(" · ");
    return [f.U_nom_V != null ? `${fmt(f.U_nom_V, 2)} V` : "", f.capacity_Ah != null ? `${fmt(f.capacity_Ah, 1)} Ah` : ""].filter(Boolean).join(" · ");
  }
  if (fam === "converter") return [f.topology === "2L" ? tr("Two-level") : f.topology ? tr("Three-level NPC") : "", f.f_sw_max_Hz ? `${[...new Set([f.f_sw_min_Hz, f.f_sw_max_Hz])].map((x) => fmt(x, 0)).join("–")} Hz` : "",
    f.patterns ? tr(`${f.patterns} pulse pattern${f.patterns === 1 ? "" : "s"}`) : ""].filter(Boolean).join(" · ");
  return [f.ZP != null ? tr(`${f.ZP} pole pairs`) : "", f.U_TRAC_V != null ? `${fmt(f.U_TRAC_V, 0)} V` : "",
    f.patterns != null ? tr(`${f.patterns} pulse pattern${f.patterns === 1 ? "" : "s"}`) : ""].filter(Boolean).join(" · ");
}

/** Index of the entry chosen in the component: the first readable entry of that name (REQ-VEH-061), else -1. */
function lpChosen(lib, name) { return name ? lib.findIndex((x) => !x.error && x.name === name) : -1; }

/** The closed box (a button across the width of the form). */
function libPickHtml(fam, lib, curName) {
  const i = lpChosen(lib, curName), x = lib[i];
  const head = `<span class="lp-label">From the library of this computer <span class="muted">· ${lib.length} model${lib.length === 1 ? "" : "s"}</span></span>`;
  const inner = x ? `<span class="lp-main"><span class="lp-sup">${x.supplier ? `<span data-notr>${esc(x.supplier)}</span> · ` : ""}<span>${x.kind ? esc(x.kind) : fam}</span></span>
        <span><b data-notr>${esc(x.name)}</b> <span class="lp-fig">${esc(lpFigures(fam, x))}</span></span></span>
      <span class="tag${x.builtin ? "" : " ok"}">${x.builtin ? "built-in" : "own"}</span>`
    : `<span class="lp-main lp-empty">Choose a model of the library… <span class="muted">(type to search)</span></span>`;
  return `<div class="field lp-field">${head}<button type="button" class="lp-box" data-libpick="${fam}" aria-haspopup="listbox">${inner}<span class="lp-caret">▾</span></button></div>`;
}

/** Opens the panel under the box; ``choose(name)`` is called with the name of the model picked. */
function libPickBind(box, fam, lib, curName, choose) {
  const btn = box.querySelector(`[data-libpick="${fam}"]`);
  if (!btn) return;
  btn.onclick = () => lpOpen(btn, fam, lib, curName, choose, "");
  btn.onkeydown = (e) => {
    if (e.key === "ArrowDown" || e.key === "Enter" || e.key === " ") { e.preventDefault(); lpOpen(btn, fam, lib, curName, choose, ""); }
    else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); lpOpen(btn, fam, lib, curName, choose, e.key); }
  };
}

function lpClose() {
  const p = document.querySelector(".lp-panel");
  if (p) { p._off(); p.remove(); }
}

function lpOpen(btn, fam, lib, curName, choose, q0) {
  lpClose();
  const cur = lpChosen(lib, curName);
  const st = { q: q0, kind: "all", hl: cur };
  const p = document.createElement("div");
  p.className = "lp-panel";
  p.setAttribute("role", "listbox");
  const kinds = fam === "battery";
  p.innerHTML = `<div class="lp-top"><div class="lp-search"><svg class="lp-glass" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" stroke-width="2"/><path d="M15.5 15.5 21 21" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg><input type="text" placeholder="Search name, supplier, key figures…" value="${esc(q0)}" aria-label="Search the library"></div>
    ${kinds ? '<div class="lp-chips"></div>' : ""}</div><div class="lp-list"></div><div class="lp-foot"><span class="lp-count"></span><span>↑ ↓ to move · Enter to choose · Esc to close</span></div>`;
  document.body.appendChild(p);
  const inp = p.querySelector("input"), list = p.querySelector(".lp-list");

  const hay = (x) => `${x.name} ${x.supplier || ""} ${lpFigures(fam, x)} ${x.kind || ""}`.toLowerCase();
  const mark = (s) => {
    const t = esc(s);
    if (!st.q.trim()) return t;
    const re = new RegExp(st.q.trim().replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "ig");
    return t.replace(re, (m) => `<mark>${m}</mark>`);
  };
  let order = [];                                    // indexes of the rows shown, in order (for the keyboard)

  function draw() {
    const q = st.q.trim().toLowerCase();
    const shown = lib.map((x, i) => i).filter((i) => (!kinds || st.kind === "all" || lib[i].kind === st.kind || lib[i].error) && (!q || hay(lib[i]).includes(q)));
    if (kinds) {
      const n = (k) => lib.filter((x) => k === "all" || x.kind === k).length;
      p.querySelector(".lp-chips").innerHTML = ["all", "pack", "cell"].map((k) =>
        `<button type="button" class="chip-check${st.kind === k ? " on" : ""}" data-k="${k}">${k === "all" ? "All" : LP_KIND[k]} · ${n(k)}</button>`).join("");
      p.querySelectorAll(".lp-chips [data-k]").forEach((b) => { b.onclick = () => { st.kind = b.dataset.k; draw(); inp.focus(); }; });
    }
    const sups = [...new Set(shown.map((i) => lib[i].supplier || ""))].sort((a, b) => (!a) - (!b) || LP_NAT(a, b));
    let html = "";
    order = [];
    for (const s of sups) {
      const xs = shown.filter((i) => (lib[i].supplier || "") === s);
      const folded = !q && LP_FOLD[`${fam}|${s}`];
      html += `<button type="button" class="lp-sec" data-sup="${esc(s)}" aria-expanded="${!folded}"><span class="lp-car">${folded ? "▸" : "▾"}</span>${s ? `<span data-notr>${esc(s)}</span>` : "Without supplier"} <span class="lp-n">${xs.length} model${xs.length === 1 ? "" : "s"}</span></button>`;
      if (folded) continue;
      const groups = kinds ? [["pack", LP_KIND.pack], ["cell", LP_KIND.cell], [null, "Unreadable"]] : [[undefined, ""], [null, "Unreadable"]];
      for (const [k, label] of groups) {
        const g = xs.filter((i) => k === null ? lib[i].error : !lib[i].error && (k === undefined || lib[i].kind === k)).sort((a, b) => LP_NAT(lib[a].name, lib[b].name));
        if (!g.length) continue;
        if (label) html += `<div class="lp-sub">${label}</div>`;
        for (const i of g) {
          const x = lib[i];
          if (!x.error) order.push(i);
          html += `<div class="lp-row${x.error ? " off" : ""}${i === cur ? " cur" : ""}" data-i="${i}" role="option" aria-selected="${i === cur}" ${x.error ? `title="${esc(x.error)}"` : ""}>
            <span class="lp-nm" data-notr>${i === cur ? "✓ " : ""}${mark(x.name)}</span><span class="lp-fig">${x.error ? "" : mark(lpFigures(fam, x))}</span>
            ${x.error ? '<span class="tag bad">unreadable</span>' : `<span class="tag${x.builtin ? "" : " ok"}">${x.builtin ? "built-in" : "own"}</span>`}</div>`;
        }
      }
    }
    list.innerHTML = html || '<p class="hint lp-none">No model matches.</p>';
    if (!order.includes(st.hl)) st.hl = order[0] ?? -1;
    p.querySelector(".lp-count").textContent = `${shown.length} of ${lib.length} models`;
    list.querySelectorAll(".lp-sec").forEach((b) => { b.onclick = () => { const k = `${fam}|${b.dataset.sup}`; LP_FOLD[k] = !LP_FOLD[k]; draw(); inp.focus(); }; });
    list.querySelectorAll(".lp-row:not(.off)").forEach((r) => {
      r.onclick = () => pick(+r.dataset.i);
      r.onmousemove = () => { if (st.hl !== +r.dataset.i) { st.hl = +r.dataset.i; light(false); } };
    });
    light(true);
  }
  function light(scroll) {
    list.querySelectorAll(".lp-row.hl").forEach((r) => r.classList.remove("hl"));
    const r = list.querySelector(`.lp-row[data-i="${st.hl}"]`);
    if (r) { r.classList.add("hl"); if (scroll) r.scrollIntoView({ block: "nearest" }); }
  }
  function pick(i) { lpClose(); btn.focus(); if (i >= 0 && lib[i] && !lib[i].error) choose(lib[i].name); }
  function place() {
    const r = btn.getBoundingClientRect(), vh = window.innerHeight;
    const below = vh - r.bottom - 12, above = r.top - 12, up = below < 260 && above > below;
    p.style.left = `${Math.max(8, r.left)}px`;
    p.style.width = `${Math.max(r.width, 420)}px`;
    list.style.maxHeight = `${Math.max(140, Math.min(440, (up ? above : below) - 130))}px`;
    if (up) { p.style.top = ""; p.style.bottom = `${vh - r.top + 4}px`; } else { p.style.bottom = ""; p.style.top = `${r.bottom + 4}px`; }
  }

  inp.oninput = () => { st.q = inp.value; draw(); };
  inp.onkeydown = (e) => {
    const k = order.indexOf(st.hl);
    if (e.key === "ArrowDown") { e.preventDefault(); st.hl = order[Math.min(order.length - 1, k + 1)] ?? st.hl; light(true); }
    else if (e.key === "ArrowUp") { e.preventDefault(); st.hl = order[Math.max(0, k - 1)] ?? st.hl; light(true); }
    else if (e.key === "Enter") { e.preventDefault(); pick(st.hl); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); lpClose(); btn.focus(); }
  };
  const outside = (e) => { if (!p.contains(e.target) && e.target !== btn && !btn.contains(e.target)) lpClose(); };
  const scrolled = (e) => { if (!p.contains(e.target)) lpClose(); };
  document.addEventListener("mousedown", outside, true);
  document.addEventListener("scroll", scrolled, true);
  window.addEventListener("resize", lpClose);
  p._off = () => { document.removeEventListener("mousedown", outside, true); document.removeEventListener("scroll", scrolled, true); window.removeEventListener("resize", lpClose); };
  place();                                           // the height of the list first, so the chosen model scrolls into view
  draw();
  inp.focus();
  inp.setSelectionRange(inp.value.length, inp.value.length);
}
