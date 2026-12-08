/* History of the changes of the project (REQ-GEN-063): File → «Project history…». Entries newest first, with the
   revisions of the simulation report between them; «Changes since revision …» keeps only what came after one.
   A short note can be added to any entry. The history is written by the server at each save (core/history.py). */
"use strict";

const HIS = { since: "", open: {} };

function hisDate(d) {
  const t = new Date(String(d || "").replace(" ", "T"));
  if (isNaN(t)) return String(d || "");
  return t.toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
const hisKey = (d) => String(d || "").replace(" ", "T");

function hisTimeline(P = S.project) {
  const out = ((P && P.history) || []).map((e, i) => ({ kind: "change", i, ...e }));
  for (const r of ((P && P.performance) || {}).revisions || []) out.push({ kind: "revision", date: r.date, code: r.code, description: r.description || "", summary: r.summary || "" });
  return out.sort((a, b) => hisKey(b.date).localeCompare(hisKey(a.date)));
}

function historyHtml() {
  const P = S.project;
  const all = hisTimeline(P);
  const revs = all.filter((e) => e.kind === "revision");
  let list = all;
  const since = revs.find((r) => r.code === HIS.since);
  if (since) list = all.filter((e) => hisKey(e.date) > hisKey(since.date));
  const who = S.userName || S.computerUser || "";
  const pending = S.dirty ? `<li class="his-item pending"><i class="his-dot" aria-hidden="true"></i><div class="his-main"><div class="his-top"><b>Unsaved changes</b><span class="muted">now</span></div>
    <div class="his-sum muted">They go into the history when the project is saved.</div></div></li>` : "";
  const item = (e) => {
    if (e.kind === "revision") {
      return `<li class="his-item rev"><i class="his-dot" aria-hidden="true"></i><div class="his-main"><div class="his-top"><b>Revision <span class="his-code">${esc(e.code)}</span> of the simulation report</b><span class="muted">${esc(hisDate(e.date))}</span></div>
        <div class="his-sum">${esc(e.description || e.summary || "")}</div>
        ${HIS.since === e.code ? "" : `<button type="button" class="sb-link" data-hsince="${esc(e.code)}">Changes since this revision</button>`}</div></li>`;
    }
    const open = !!HIS.open[e.id];
    const n = (e.changes || []).reduce((s, g) => s + Math.max(1, (g.items || []).length), 0);
    const det = (e.changes || []).some((g) => (g.items || []).length) || (e.changes || []).length > 1;
    return `<li class="his-item"><i class="his-dot" aria-hidden="true"></i><div class="his-main">
      <div class="his-top"><b>${esc(e.author || "Unknown user")}</b><span class="muted">${esc(hisDate(e.date))}</span></div>
      <div class="his-sum">${esc(e.summary || "")}</div>
      <div class="his-actions">${det ? `<button type="button" class="sb-link" data-hopen="${esc(e.id)}" aria-expanded="${open}">${open ? "Hide the details" : `Details (${n})`}</button>` : ""}
        <label class="his-note"><span class="sr-only">Note</span><input type="text" class="ui" data-hnote="${e.i}" value="${esc(e.note || "")}" placeholder="Add a note…" maxlength="200"></label></div>
      ${open ? `<div class="his-det">${(e.changes || []).map((g) => `<div class="his-grp"><b>${esc(g.group)}</b>${(g.items || []).length ? `<ul>${g.items.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</div>`).join("")}</div>` : ""}
    </div></li>`;
  };
  return `<div class="his-bar">
      <label class="field inline-sel"><span>Show</span><select id="hisSince"><option value="">All the history</option>${revs.map((r) => `<option value="${esc(r.code)}" ${HIS.since === r.code ? "selected" : ""}>Changes since revision ${esc(r.code)}</option>`).join("")}</select></label>
      <span class="grow"></span><span class="muted his-who">Saved as <b>${esc(who || "—")}</b> · <button type="button" class="sb-link" data-hname>change</button></span></div>
    ${since ? `<p class="hint">${list.length ? `${list.filter((e) => e.kind === "change").length} saved change${list.filter((e) => e.kind === "change").length === 1 ? "" : "s"} after revision ${esc(since.code)} (${esc(hisDate(since.date))}).` : `Nothing changed after revision ${esc(since.code)}.`}</p>` : ""}
    <ol class="his-list">${pending}${list.map(item).join("") || (pending ? "" : `<li class="his-empty muted">No history yet: each save of the project adds what changed, when and who made it.</li>`)}</ol>`;
}

function historyOpen() {
  if (!S.project) return;
  if (typeof mbClose === "function") mbClose();
  let m = $("hisBack");
  if (!m) {
    m = document.createElement("div");
    m.id = "hisBack";
    m.className = "modal-back";
    m.innerHTML = `<div class="modal his-modal" role="dialog" aria-modal="true" aria-labelledby="hisTitle">
      <div class="his-head"><h2 id="hisTitle">Project history</h2><span class="muted">${esc((S.project.project || {}).name || "")}</span><span class="grow"></span>
      <button type="button" class="btn small ghost" data-hclose aria-label="Close">✕</button></div><div class="his-body" id="hisBody"></div></div>`;
    document.body.appendChild(m);
    m.addEventListener("click", (ev) => {
      if (ev.target === m || ev.target.closest("[data-hclose]")) { m.remove(); return; }
      const o = ev.target.closest("[data-hopen]");
      if (o) { HIS.open[o.dataset.hopen] = !HIS.open[o.dataset.hopen]; historyDraw(); return; }
      const s = ev.target.closest("[data-hsince]");
      if (s) { HIS.since = s.dataset.hsince; historyDraw(); return; }
      if (ev.target.closest("[data-hname]")) { m.remove(); go("settings"); setTimeout(() => $("userName") && $("userName").focus(), 120); }
    });
    m.addEventListener("change", (ev) => {
      if (ev.target.id === "hisSince") { HIS.since = ev.target.value; historyDraw(); return; }
      const n = ev.target.dataset.hnote;
      if (n !== undefined) {
        const e = (S.project.history || [])[Number(n)];
        if (!e) return;
        histNext("note in the project history");
        if (ev.target.value.trim()) e.note = ev.target.value.trim(); else delete e.note;
        markDirty("history");                       // a note never makes the results out of date
      }
    });
    m.addEventListener("keydown", (ev) => { if (ev.key === "Escape") m.remove(); });
  }
  historyDraw();
  const c = m.querySelector("[data-hclose]");
  if (c) c.focus();
}

function historyDraw() {
  const b = $("hisBody");
  if (!b) return;
  const st = b.scrollTop;
  b.innerHTML = historyHtml();
  b.scrollTop = st;
}
